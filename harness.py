"""PLE harness: an engineering workflow around a tool-calling loop.

The tool-calling loop, MCP access, streaming, retries and context compaction
come from `base_agent.Agent` (the competition's `custom-openai` sample with
the changes listed in NOTICE). This module adds:

1. Deliverables first: before the model's first call, the deliverable paths
   named in the instruction are found, document-type ones get a valid skeleton
   file, and the harness tracks every deliverable's state (missing, empty,
   wrong format, still the skeleton) through the run.
2. A constraint ledger: the model records each requirement with its source and
   a Python check; the harness re-runs every check when the model tries to
   finish and sends it back to work while a hard constraint fails, a check
   errors or a deliverable is missing, as long as time allows.
3. Optimization after feasibility: once every hard constraint passes, the model
   gets bounded rounds to improve the measured objective. Each round starts
   from a snapshot of the deliverables; afterwards every check runs again, and
   the files go back to the snapshot if a check fails, the objective gets worse
   or the round runs out of time unverified.
4. A reviewer pass: once the gate passes, one call to the same model in a new
   conversation reads the deliverables' text against the task and the ledger,
   as a licensed engineer would, and lists defects. The model then gets one
   time-boxed round to fix them, undone if it breaks what passed before.
   HARNESS_REVIEW_ROUNDS above 1 repeats this on the fixed files, with a new
   reviewer each time, until one finds nothing.
5. Context management: the task's folders are indexed once, in the task
   container with its own python3 (file list and sizes, text of PDF, Office,
   CAD and plain files), and the model retrieves passages with doc_search and
   doc_read instead of reading whole files into the conversation. A notes
   file outside the deliverable folders keeps what the model records and comes
   back after old turns are trimmed.
6. Time and token budgeting: progress is the larger of the time share and the
   token share used. At fixed checkpoints the model hears where it stands;
   from the finalize point on it is told to stop exploring and no optimization
   round starts; at the hard stop the run ends with a summary. Valid copies of
   the deliverables are kept at checkpoints, and a deliverable that is
   missing, empty or broken at the end is put back from its last valid copy.
7. Image viewing: view_image reads an image file (or a rendered PDF page)
   through the bridge, crops and downscales it in the harness, and shows it to
   the model in a user message after the tool results. A limited number of
   images stay in the conversation; older ones become a one-line note.
8. Shipped files: every file already in a deliverable location is hashed at
   the start. A deliverable still byte-identical to its shipped content is
   reported as unchanged, not as done, and blocks finishing until the model
   replaces it or gives a reason to keep it.
9. Audit rounds: right after the first answer that passes the gate (before
   the review and the optimization rounds, so that it is not crowded out), an
   auditor in a new conversation (the task, the deliverable list, bash and the
   document tools, but not the ledger) lists the requirements in three
   categories, functional and completeness first, then safety and format,
   with their quoted numbers and tolerances, and writes its own strict check
   for each. Failing requirements no earlier audit added join the ledger as
   hard entries the model cannot change or waive, and a guarded fix round
   follows; passing functional ones join it too. Later audits run after the
   review and the optimization rounds, until the rounds are used up, the
   finalize point is near, or one finds nothing new and nothing changes
   after it.
10. IFC clash checks: on tasks with IFC models, ifc_clash reads an IFC file
   through the bridge and tests the elements' real solids in the harness's
   own Python (clash.py): overlaps, clearances and touching pairs, with pairs
   connected by design listed apart. The IFC files present at the start are
   copied first, so that by default the elements added or changed since then
   are tested against every other element. A ledger check that is the line
   `#ifc_clash {"path": ...}` runs the tool, and every audit adds such a
   zero-clash check for each IFC deliverable.
12. Fresh runs: when the task delivers a script the grader runs to produce
   the graded files (output/solution.py writing output/model.ifc, say), the
   harness adds a hard ledger check `#fresh_run {"script": ..., "expects":
   [...]}`. It copies the working directory to a temporary folder in the
   task container, deletes the expected outputs from the copy, runs the
   script there as the instruction says (default `python3 <script>` from the
   copy's root) with a time limit and, where the container allows it, no
   network, and checks that each output exists, is non-empty, has the right
   format and, for IFC, opens and passes the schema check; the produced
   files are compared with the interactive ones. Fresh-run checks run before
   the other checks, and an IFC clash check of an expected output then
   tests the file the script produced.
11. Degenerate-solution guard: each deliverable is measured (the physical
   elements of an IFC model, the size and line count of a text file), and the
   fullest version seen at a gate is copied. A version much less complete than
   the fullest one (a measure down by more than HARNESS_GUARD_DROP) is kept at
   the gate only if every hard entry passes; otherwise the fuller copy is put
   back and the model is told. A guarded round keeps the more complete of its
   two versions unless the less complete one passes every hard entry, and an
   optimization round that makes a deliverable much less complete, or lowers
   what a functional check counts as served, is undone.

Settings (environment, all optional): HARNESS_SKELETONS, HARNESS_LEDGER,
HARNESS_GATE, HARNESS_OPTIMIZE, HARNESS_REVIEW, HARNESS_INDEX, HARNESS_NOTES,
HARNESS_BUDGET, HARNESS_LASTGOOD, HARNESS_VISION, HARNESS_AUDIT,
HARNESS_IFC_CLASH, HARNESS_GUARD and HARNESS_FRESH_RUN (1 or 0, default 1),
HARNESS_FRESH_RUN_SEC (time limit of one fresh run of a script, default 300 s),
HARNESS_FRESH_RUN_MAX_MB (largest working directory a fresh run copies,
default 2048 MB),
HARNESS_GUARD_DROP (the share a completeness measure must fall by to count as
a sharp drop, default 0.5),
HARNESS_IFC_CLASH_SEC (time limit of one clash check, default 120 s),
HARNESS_IFC_TOUCH_MM (overlaps and gaps up to this count as touching, default
0.5 mm),
HARNESS_IMAGE_MAX_SIDE (longest side of an image sent, default 1568 px),
HARNESS_IMAGE_KEEP (images kept in the conversation, default 8),
HARNESS_IMAGE_TOKENS (tokens one image counts for in the prompt estimate,
default 1600),
HARNESS_CHECKPOINTS (default "0.25,0.5,0.8"), HARNESS_FINALIZE_AT (0.8),
HARNESS_HARD_STOP (0.95), HARNESS_TOKEN_BUDGET (input-equivalent tokens:
uncached input + 0.1 x cached input + 5 x output; default 0, no limit),
HARNESS_TOKEN_BUDGET_LONG (budget for a task with at least HARNESS_LONG_FILES
reference files, default 45, or HARNESS_LONG_DELIVERABLES deliverables,
default 6; default 0, off),
HARNESS_TOTAL_TOKENS (tokens of any kind a task may use, cached input
included; default 0, no limit),
HARNESS_RESCUE_REQUESTS (default 12), HARNESS_DRAFT_AT (default 0.5) and
HARNESS_DRAFT_REQUESTS (default 8; 0 turns the draft phase off),
HARNESS_GATE_ROUNDS (default 3), HARNESS_OPT_ROUNDS (default 2),
HARNESS_OPT_SHARE and HARNESS_REVIEW_SHARE (share of the task's time for one
optimization round or the review's fix round, default 0.1),
HARNESS_REVIEW_ROUNDS (default 1),
HARNESS_AUDIT_ROUNDS (default 3), HARNESS_AUDIT_SHARE (share of the task's time
for one auditor, default 0.06) and HARNESS_AUDIT_FIX_SHARE (for the fix round
after it, default 0.1),
HARNESS_FILE_LIST (1 or 0, default 1), plus the base agent's
MAX_OUTPUT_TOKENS, COMPACT_AT_TOKENS and REASONING_EFFORT.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import math
import os
import pathlib
import posixpath
import re
import shlex
import sys
import tempfile
import time
from typing import Any

import audit
import base_agent
import clash
import completeness
import deliverables
import formats
import freshrun
import ledger as ledger_lib
import openai
import review
import rounds
import taskbridge
import vision


def _flag(name: str, default: str = "1") -> bool:
  return os.environ.get(name, default).strip().lower() not in (
      "", "0", "false", "no", "off",
  )


SKELETONS = _flag("HARNESS_SKELETONS")
LEDGER = _flag("HARNESS_LEDGER")
GATE = _flag("HARNESS_GATE")
OPTIMIZE = _flag("HARNESS_OPTIMIZE")
REVIEW = _flag("HARNESS_REVIEW")
REVIEW_AT_FINALIZE = _flag("HARNESS_REVIEW_AT_FINALIZE")
INDEX = _flag("HARNESS_INDEX")
NOTES = _flag("HARNESS_NOTES")
BUDGET = _flag("HARNESS_BUDGET")
LASTGOOD = _flag("HARNESS_LASTGOOD")
FILE_LIST = _flag("HARNESS_FILE_LIST")
VISION = _flag("HARNESS_VISION")
AUDIT = _flag("HARNESS_AUDIT")
IFC_CLASH = _flag("HARNESS_IFC_CLASH")
GUARD = _flag("HARNESS_GUARD")
GUARD_DROP = float(os.environ.get("HARNESS_GUARD_DROP", "0.5"))
IFC_CLASH_SEC = float(os.environ.get("HARNESS_IFC_CLASH_SEC", "120"))
IFC_TOUCH_MM = float(os.environ.get("HARNESS_IFC_TOUCH_MM", "0.5"))
FRESH_RUN = _flag("HARNESS_FRESH_RUN")
FRESH_RUN_SEC = float(os.environ.get("HARNESS_FRESH_RUN_SEC", "300"))
FRESH_RUN_MAX_MB = float(os.environ.get("HARNESS_FRESH_RUN_MAX_MB", "2048"))
# A fresh run gets this long on top of the script's limit to copy the folder,
# and needs at least FRESH_MIN_SEC for the script itself.
FRESH_COPY_SEC = 120
FRESH_MIN_SEC = 10
FRESH_SOURCE = "harness: the grader runs the submitted script in a clean copy"
IMAGE_MAX_SIDE = int(os.environ.get("HARNESS_IMAGE_MAX_SIDE", "1568"))
IMAGE_KEEP = int(os.environ.get("HARNESS_IMAGE_KEEP", "8"))
# What one image counts for where the harness estimates the prompt's size.
# The token budget itself counts the usage the endpoint reports, which
# includes the images.
IMAGE_TOKENS = int(os.environ.get("HARNESS_IMAGE_TOKENS", "1600"))
# Images that survive a compaction besides the ones the model has not seen.
IMAGE_KEEP_COMPACTED = 2
# The bridge returns at most 10 MB per read; larger images are read in parts
# of IMAGE_PART_BYTES, up to IMAGE_MAX_BYTES.
IMAGE_PART_BYTES = 8 << 20
IMAGE_MAX_BYTES = 200 << 20
PDF_DPI = 150
# IFC files present at the start (inputs and shipped deliverables) are copied
# for the clash tool's comparison: at most IFC_START_FILES, each under
# IFC_MAX_BYTES, which is also the largest file the tool reads.
IFC_START_FILES = 10
IFC_MAX_BYTES = 200 << 20
# A task involves IFC when its instruction names IFC or an IFC file exists.
IFC_WORD = re.compile(r"\bifc\b", re.I)
# A clash check needs at least this many seconds besides the finish margin.
IFC_MIN_SEC = 10
MAX_GATE_ROUNDS = int(os.environ.get("HARNESS_GATE_ROUNDS", "3"))
# Times a run of empty replies goes to the gate instead of ending the task.
MAX_SILENT_RESTARTS = int(os.environ.get("HARNESS_SILENT_RESTARTS", "3"))
# Gemini counts its reasoning against the output limit, so a reply can think
# up to the limit and say nothing. Each such reply doubles the limit up to
# this ceiling; at most THOUGHT_OUT_TRIES in a row are retried.
THOUGHT_CEILING = int(os.environ.get("HARNESS_THOUGHT_CEILING", "32000"))
THOUGHT_OUT_TRIES = 4
# Templates the gate compares deliverables with: at most this many, this large.
TEMPLATE_FILES = 40
TEMPLATE_MAX_BYTES = 5 << 20
# Products with a Body the IFC gate tessellates, at most.
IFC_TESSELLATE_MAX = 200
# While a deliverable is still missing or untouched, the gate keeps refusing
# for up to this many rounds as long as this share of the time is left.
MAX_GATE_ROUNDS_MISSING = int(
    os.environ.get("HARNESS_GATE_ROUNDS_MISSING", "8"))
GATE_MISSING_TIME_SHARE = float(
    os.environ.get("HARNESS_GATE_MISSING_SHARE", "0.4"))
OPT_ROUNDS = int(os.environ.get("HARNESS_OPT_ROUNDS", "2"))
OPT_SHARE = float(os.environ.get("HARNESS_OPT_SHARE", "0.1"))
REVIEW_SHARE = float(os.environ.get("HARNESS_REVIEW_SHARE", "0.1"))
REVIEW_ROUNDS = int(os.environ.get("HARNESS_REVIEW_ROUNDS", "1"))
AUDIT_ROUNDS = int(os.environ.get("HARNESS_AUDIT_ROUNDS", "3"))
AUDIT_SHARE = float(os.environ.get("HARNESS_AUDIT_SHARE", "0.06"))
AUDIT_FIX_SHARE = float(os.environ.get("HARNESS_AUDIT_FIX_SHARE", "0.1"))
# An auditor gets at most AUDIT_TURNS model calls, and at most AUDIT_MAX_ADD of
# its failing requirements (and AUDIT_MAX_KEEP of its passing functional ones)
# join the ledger per audit.
AUDIT_TURNS = 40
AUDIT_MAX_ADD = 12
AUDIT_MAX_KEEP = 12
# The reviewer reads tasks with at least this long an instruction (not the
# one-line smoke tasks), gets at most REVIEW_CALL_SEC (5% of a short task's
# time) for its call, and sees up to REVIEW_DOC_CHARS of deliverable text.
REVIEW_MIN_CHARS = 800
REVIEW_CALL_SEC = 600
REVIEW_DOC_CHARS = 80_000
REVIEW_MAX_DEFECTS = 8
TEXTRACT = (pathlib.Path(__file__).parent / "textract.py").read_bytes()
# Indexing gets at most INDEX_SEC (3% of a short task's time, 20 s at least);
# the system prompt lists up to INDEX_LIST of the files.
INDEX_SEC = 240
INDEX_LIST = 60
# Folders world tasks deliver or read besides the working directory.
EXTRA_ROOTS = ("/filesystem",)
# Deliverables read with head when the container has no python3.
TEXT_KINDS = ("md", "txt", "csv", "tsv", "json", "py", "xml", "yaml", "yml",
              "html", "tex", "dxf", "ifc", "log")
# A guarded round (optimization, review fixes) needs at least MIN_ROUND_SEC of
# work, and leaves VERIFY_SEC after it to re-run the checks and restore files;
# both shrink to 5% of a short task's time.
MIN_ROUND_SEC = 240
VERIFY_SEC = 150
HARNESS_DIR = "/tmp/harness"
# A gate round starts only with this much time to work before the final
# summary: a share of the task's time, and at least MIN_GATE_SEC.
GATE_SHARE = 0.04
MIN_GATE_SEC = 180
# Shares of the task's time at which missing deliverables are pointed out
# when budgeting is off.
CHECKPOINTS = (0.4, 0.75)
# With budgeting on: shares of the budget (time or tokens, whichever is used
# up faster) at which the model hears where it stands; from FINALIZE_AT on it
# is told to finalize, and at HARD_STOP the run ends.
PHASES = tuple(
    float(x)
    for x in os.environ.get("HARNESS_CHECKPOINTS", "0.25,0.5,0.8").split(",")
    if x.strip()
)
FINALIZE_AT = float(os.environ.get("HARNESS_FINALIZE_AT", "0.8"))
HARD_STOP = float(os.environ.get("HARNESS_HARD_STOP", "0.95"))
# At the hard stop a deliverable with no content yet gets this many more requests,
# told to write it from what is known, while the budget used stays under
# RESCUE_LIMIT: a scored first version is worth more than the tokens.
RESCUE_REQUESTS = int(os.environ.get("HARNESS_RESCUE_REQUESTS", "12"))
RESCUE_LIMIT = 1.05
# Once DRAFT_AT of the budget is used, a deliverable with no content gets a draft
# phase of up to DRAFT_REQUESTS requests. In it, and in the rescue, only calls
# that name a missing deliverable run: told to write, Flash kept reading for
# hundreds of requests and never wrote its zip.
DRAFT_AT = float(os.environ.get("HARNESS_DRAFT_AT", "0.5"))
DRAFT_REQUESTS = int(os.environ.get("HARNESS_DRAFT_REQUESTS", "8"))
TOKEN_BUDGET = int(float(os.environ.get("HARNESS_TOKEN_BUDGET", "0")))
# A task with many reference files or many deliverables gets the larger
# budget: on Flash at 4M the four families with 50 or more files or 6
# deliverables ran out before filling them, while the other four scored as
# they did at 8M (runs 1115f-g). 0 keeps one budget for every task.
TOKEN_BUDGET_LONG = int(float(os.environ.get("HARNESS_TOKEN_BUDGET_LONG", "0")))
# The evaluation stops a task at 100M tokens, cached input included, so a long
# cached conversation can reach that cap well before the weighted budget.
TOTAL_TOKENS = int(float(os.environ.get("HARNESS_TOTAL_TOKENS", "0")))
LONG_FILES = int(os.environ.get("HARNESS_LONG_FILES", "45"))
LONG_DELIVERABLES = int(os.environ.get("HARNESS_LONG_DELIVERABLES", "6"))
# Weights of cached input and output tokens against uncached input tokens in
# the token budget, about their price ratios on the sponsored models.
CACHED_WEIGHT, OUTPUT_WEIGHT = 0.1, 5.0
# A deliverable larger than this gets no last-valid copy (deliverables may be
# up to 1 GiB; the copies live in the task container's /tmp).
LASTGOOD_MAX_BYTES = 200 << 20
# An instruction shorter than this (a smoke task, a one-line request) is not
# asked for a ledger.
LEDGER_MIN_CHARS = 800
CHECK_TIMEOUT_SEC = 120
SCRATCH = "/tmp/work"

CENSUS = r"""
echo "python3: $(python3 --version 2>&1 || echo missing)"
python3 - <<'PY' 2>/dev/null
import importlib.util as u
mods = ["numpy", "scipy", "pandas", "sympy", "pint", "shapely", "openpyxl",
        "docx", "pptx", "fitz", "pdfplumber", "pypdf", "reportlab", "ezdxf",
        "ifcopenshell", "matplotlib", "networkx", "yaml", "lxml", "xlsxwriter"]
have = [m for m in mods if u.find_spec(m)]
print("python modules: " + (" ".join(have) or "none of the common ones"))
print("not installed: " + " ".join(m for m in mods if m not in have))
PY
echo "tools: $(for t in soffice libreoffice pandoc pdftotext unzip zip convert; do command -v $t >/dev/null 2>&1 && printf '%s ' $t; done)"
"""

RENDER_PDF = r"""
f={path}; o={out}; n={page}; r={dpi}
mkdir -p "$(dirname "$o")" && rm -f "$o"
if [ ! -f "$f" ]; then echo "NOFILE"; exit 0; fi
if command -v pdftoppm >/dev/null 2>&1; then
  pdftoppm -png -r $r -f $n -l $n -singlefile "$f" "${{o%.png}}" 2>&1
elif python3 -c "import fitz" >/dev/null 2>&1; then
  python3 -c "
import sys, fitz
doc = fitz.open(sys.argv[1])
doc[int(sys.argv[3]) - 1].get_pixmap(dpi=int(sys.argv[4])).save(sys.argv[2])
" "$f" "$o" $n $r 2>&1
elif command -v mutool >/dev/null 2>&1; then
  mutool draw -r $r -o "$o" "$f" $n 2>&1
elif command -v gs >/dev/null 2>&1; then
  gs -q -dNOPAUSE -dBATCH -sDEVICE=png16m -r$r -dFirstPage=$n -dLastPage=$n \
    -sOutputFile="$o" "$f" 2>&1
elif command -v magick >/dev/null 2>&1; then
  magick -density $r "$f[$((n - 1))]" "$o" 2>&1
elif command -v convert >/dev/null 2>&1; then
  convert -density $r "$f[$((n - 1))]" "$o" 2>&1
else
  echo "NORENDERER"; exit 0
fi
if [ -s "$o" ]; then echo "RENDERED"; fi
"""

SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file and edit_file, and the harness tools described below. The container has \
no internet access.{mcp}

How to work:
- Read the whole task, then look at the files you were given before choosing an approach.
- Every tool call re-sends the whole conversation, so make each one count: chain related commands in one bash \
call, or write a short script that reads the files, computes and prints only the lines you need, instead of \
many small reads. Check each result before you build on it. Compute numbers with code rather than by hand, and \
check units.
- Check the premise before the arithmetic. For every input you rely on, and every document you are asked to check \
or answer for, trace what it assumes (source, sample, location, elevation, revision, material, approval) to the file \
that settles it. Where two files disagree, say so, quote both and say which governs. Where the files do not contain \
something, say that it is missing: do not fill the gap with a typical value. Where a decision belongs to someone \
else, say whose it is: do not confirm, close or promise it yourself.
- When your own model sets a demand, check it by a second method and keep some margin. Before you finish, read every \
column name and unit in your results again and confirm that the number under it is that quantity. Call a design the \
cheapest only after you have computed the cost of several.
- Keep scratch scripts and files in {scratch}, never in the folders where deliverables go.
- Write each deliverable exactly where, under the name and in the format the task asks for. Write a first complete \
version early, then improve it.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, so they are real files of that format.
- Before you finish, open every deliverable again and check that it is complete and readable.
- You have about {minutes} minutes in total; the time left is shown after the results of your tools.{budget}
{environment}{files}{vision}{ifc}{fresh}
Deliverables. The harness found these deliverable files in the task and tracks their state:
{deliverables}
A file marked "placeholder skeleton" was created by the harness so that a valid file exists from the start: replace \
its content with the real deliverable. A file marked "unchanged since the start" came with the task and nothing \
you did is in it yet: a stub, template or placeholder among them must be replaced with your work at the same path, \
and the harness does not accept your final answer while one is unchanged. Use the deliverables tool to see the \
current state, to add a file the task asks for that the list misses, to remove a path that is not a deliverable \
(give the reason), or to keep a shipped file exactly as it is (give the reason it should stay unchanged).
{ledger}{notes}
When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file) \
and the key results. That answer is graded together with your files."""

LEDGER_PROMPT = """
Constraint ledger. Record every requirement the deliverables must meet with ledger_add: hard constraints (safety, \
code clauses, capacities, clearances, limits, required content and format), soft requirements, and the objective \
(for example the cost to minimize), each with its source (file and section, or the task text). For each hard \
constraint, write a short Python check that reads your deliverable or calculation files and calls \
report(passed, detail, **values), for example: report(max_ratio <= 1.0, f"max demand/capacity {max_ratio:.2f}", \
max_ratio=max_ratio). Run the checks with ledger_check and fix what fails. When you answer without calling a tool, \
the harness re-runs every check: a hard constraint that fails or has no working check sends you back to work while \
time remains. If a hard constraint cannot be met, or was recorded by mistake, say so with ledger_update and \
waive_reason. Record the design objective (the cost, weight or quantity the task asks to minimize or maximize) as \
kind objective with sense min or max, and a check that reports its value, for example report(True, \
f"total cost {cost:.0f}", objective=cost). Once every hard constraint passes, the harness may give you a bounded \
round to improve that objective; a change that breaks a check is undone.
"""

FILES_PROMPT = """
Files. The harness indexed the task's files under {roots}: {count} files ({size}), {coverage}.{more} Find values, \
clauses, tables and names with doc_search (a few specific words), then read only the page, sheet or lines you need \
with doc_read, rather than reading whole documents into the conversation. The full list is {manifest}.
{listing}
"""
VISION_PROMPT = """
Images. You can look at drawings, scans, photos and figures yourself: view_image shows you an image file (PNG, JPEG, \
GIF, WEBP, BMP, TIFF) or one page of a PDF. A large sheet is scaled down to {side} px on its longer side, so look at \
the whole sheet first, then view it again with a crop box (x0, y0, x1, y1 in the original image's pixels) to read \
small text and dimensions at full resolution. Do this instead of decoding image bytes or recognizing characters with \
your own code. The conversation holds the last {keep} images, so write down what you read from an image{notes}.
"""
IFC_PROMPT = """
IFC clash check. ifc_clash tests an IFC model for real geometric clashes, as a clash detection program does: it builds \
the solid of every element and reports each pair whose solids overlap, or come closer than the clearance you give, \
with both elements' class, name and GlobalId, the overlap depth or gap and the location. By default it tests the \
elements added or changed since the start against every other element, the existing structure and equipment \
included. Checks on centerlines, axes or simplified boxes miss clashes that this tool finds, so run it on every IFC \
deliverable after each change, and do not finish until it reports zero hard clashes at the clearance the task or its \
documents require. Overlaps and gaps up to {touch} mm count as touching, not as clashes. Pairs joined on purpose \
(elements connected through ports or an IFC connection, fittings and segments of one system joined at their ends) \
are listed apart and not counted. To keep this in the ledger, record a hard constraint whose check is the single \
line #ifc_clash {{"path": "<the IFC file>", "clearance_mm": 0}}; the harness runs the tool for it.{start}
"""
FRESH_PROMPT = """
Submitted scripts. The task asks for a script that the grader runs to produce graded files:
{scripts}
The grader runs the submitted script by itself in a clean copy of the task folder. Every graded file must be \
produced by the script when it runs, not left over from your interactive work, and the script must not rely on files \
that only your session created. Build its paths from the working directory or from the script's own location, not \
from absolute paths. The harness runs each such script the same way before it accepts your answer: it copies the \
task folder, deletes the expected outputs from the copy, runs the script there with a time limit of {seconds} s and \
no network, and checks that each output exists, is not empty, has the right format and, for IFC, opens and passes \
the schema check. A failing run holds back your answer and shows the script's error output. For a script the list \
misses, record a hard constraint whose check is the single line #fresh_run {{"script": "<the script>", "expects": \
["<each file it must produce>"]}}.
"""
NOTES_PROMPT = """
Notes. Record what you will need later with the notes tool: each value you take from a file with its source (file, \
page or clause), assumptions, decisions and open points. The harness keeps them in {path}, outside the deliverable \
folders, and gives them back to you when old turns are trimmed to save context.
"""
BUDGET_LINE = """
- The harness tells you at {marks} of your budget where things stand. From {finalize} on, stop exploring and \
finalize: complete and check every deliverable instead of starting new analyses."""
FINALIZE_NOTE = (
    "\n[harness: {used} of the budget is used ({detail}). Finalize now: stop"
    " exploring and start no new analysis or approach. Complete every"
    " deliverable and make sure each one opens and is valid{open}, run"
    " ledger_check, then answer with your summary.]"
)
PROGRESS_NOTE = "\n[harness: {used} of the budget is used ({detail}). {state}]"
RESCUE_NOTE = (
    "[harness: the budget is used up and these deliverables have no content"
    " yet (no file, an empty file or the placeholder skeleton):"
    " {missing}. Write them now from what you already know, with your best"
    " values where something is still open: no more reading or analysis. A"
    " complete first version is worth far more than none. You have {n} more"
    " turns, and only commands or write_file calls that name one of these"
    " files will run.]"
)
DRAFT_NOTE = (
    "\n[harness: {used} of the budget is used and these deliverables have no"
    " content yet: {missing}. For up to {n} turns only commands or write_file"
    " calls that name one of these files will run. Write a complete first"
    " version now from what you already know, with your best values where"
    " something is still open; if a file is built from others (a zip, say),"
    " build them in the same command; a zip with only a placeholder or"
    " readme, or a workbook with headers and no rows, does not count. Later"
    " turns can improve it.]"
)
WRITE_ONLY_NOTE = (
    "[harness: not run. Until {missing} has content, only a command or"
    " write_file call that writes it runs (naming it in a comment does not"
    " count). Write it now from what you know.]"
)
# Signs that a command writes a file: redirection, copies, archive and
# document writers.
WRITE_PATTERN = re.compile(
    r">|\b(?:cp|mv|tee|zip|install)\b|ZipFile|make_archive|writestr|"
    r"\.save\(|\.write|to_excel|to_csv|savez|dump\(|open\([^)]*['\"][wax]"
)
GATE_INTRO = (
    "Before you finish, the harness checked your work and found open items."
)
UNCHANGED_NOTE = (
    "Files unchanged since the start are byte-identical to what the task"
    " shipped, so none of your work is in them and they will be graded as"
    " shipped. Write your deliverable over each one, at the same path. If one"
    " of them really should stay exactly as shipped, say so with the"
    " deliverables tool: action keep, its path, and the reason."
)
IMAGE_REFUSED = (
    "[the model endpoint did not accept the image, so view_image is switched"
    " off; read the file with the container's tools instead]"
)
GATE_OUTRO = (
    "Fix them, run ledger_check, then answer again with your summary. If a"
    " listed path is not a deliverable, remove it with the deliverables tool"
    " and the reason; if a hard constraint cannot be met, waive it with"
    " ledger_update and say why."
)
OPT_PROMPT = """Every hard constraint passes and every deliverable is in place. Optimization round {n} of {total}: \
improve the objective without breaking any constraint.{last}
{objectives}
Change the design and regenerate every deliverable the change affects, then run ledger_check. You have about \
{minutes} minutes. When you answer with your summary, the harness re-runs every check: the changes are kept only \
if every hard constraint still passes and the objective is no worse; otherwise every file goes back to the version \
that passed. During the round the hard constraints and the objective are fixed: you can add entries but not change, \
waive or remove these. If you see no safe improvement, answer with your summary right away."""
GUARD_NOTE = (
    "Completeness: these deliverables became much less complete than an"
    " earlier version of yours, and the less complete version {why}, so the"
    " harness put the fuller version back:\n{drops}\nWork from this fuller"
    " version and never remove required content to make a check pass: route,"
    " place or add what is missing and move what clashes."
)
GUARD_FLAG = (
    "Note: these deliverables are much less complete than an earlier version"
    " of yours:\n{drops}\nThe harness keeps this version, but make sure it"
    " still provides, connects and covers everything the task requires; a"
    " design that avoids violations by leaving out required content fails."
)
EMPTY_LEDGER = (
    "The constraint ledger is empty. Record the task's hard constraints with"
    " ledger_add, each with a Python check, run ledger_check, and then finish."
    " If the task has no checkable requirement, record that as one soft entry."
)

T = base_agent.tool
INDEX_TOOLS = [
    T(
        "doc_search",
        "Search the text the harness extracted from the task's files (PDF,"
        " Office, CAD text and plain files) and return the best passages, each"
        " with its file, page or sheet, and line numbers.",
        ["query"],
        query={
            "type": "string",
            "description": (
                "A few specific words: a clause number, a parameter, a value"
                " or a name."
            ),
        },
        k={"type": "integer", "description": "How many passages (default 8)."},
        path={
            "type": "string",
            "description": "Only files whose path contains this text.",
        },
    ),
    T(
        "doc_read",
        "Read the extracted text of one indexed file: one page or sheet"
        " (part), or a range of lines.",
        ["path"],
        path={"type": "string"},
        part={
            "type": "string",
            "description": "For example 'page 12' or 'sheet Loads'.",
        },
        start_line={"type": "integer"},
        max_lines={"type": "integer", "description": "Default 200."},
    ),
]
NOTES_TOOLS = [
    T(
        "notes",
        "Add to or show your working notes, which the harness keeps outside"
        " the deliverable folders and restores when old turns are trimmed.",
        ["action"],
        action={"type": "string", "enum": ["add", "show"]},
        text={"type": "string", "description": "What to add."},
    ),
]
VISION_TOOLS = [
    T(
        "view_image",
        "Look at an image file from the task container (PNG, JPEG, GIF, WEBP,"
        " BMP, TIFF) or at one page of a PDF. The image arrives in the message"
        " after the tool results, scaled down to fit max_side. Give a crop box"
        " to see a region at higher resolution.",
        ["path"],
        path={"type": "string", "description": "Container path of the file."},
        x0={"type": "integer", "description": "Crop box: left edge, in pixels"
            " of the original image (default 0)."},
        y0={"type": "integer", "description": "Crop box: top edge."},
        x1={"type": "integer", "description": "Crop box: right edge (default:"
            " the image's width)."},
        y1={"type": "integer", "description": "Crop box: bottom edge."},
        max_side={"type": "integer", "description": "Longest side of the image"
                  " you receive, in pixels (default and maximum"
                  f" {IMAGE_MAX_SIDE})."},
        page={"type": "integer", "description": "For a PDF: the page to"
              f" render at {PDF_DPI} dpi (default 1)."},
    ),
]
IFC_TOOLS = [
    T(
        "ifc_clash",
        "Test an IFC model in the task container for real geometric clashes"
        " between the elements' solids: overlaps, and gaps smaller than a"
        " clearance. Reports the number of hard clashes and the worst pairs"
        " with both elements' class, name and GlobalId, the overlap depth or"
        " gap, and the location.",
        ["path"],
        path={"type": "string", "description": "Container path of the IFC"
              " file."},
        test={"type": "string", "description": "Which elements to test:"
              " 'changed' (default: the ones added or changed since the"
              " start), 'all', or GlobalIds and IFC class names separated by"
              " spaces."},
        against={"type": "string", "description": "What to test them"
                 " against: 'all' (default: every other element with"
                 " geometry), or GlobalIds and IFC class names."},
        clearance_mm={"type": "number", "description": "Required clearance in"
                      " mm; closer pairs count as hard clashes (default 0)."},
        touch_mm={"type": "number", "description": "Overlaps and gaps up to"
                  " this many mm count as touching, not as clashes (default"
                  f" {IFC_TOUCH_MM:g})."},
        include_connected={"type": "boolean", "description": "Count pairs"
                           " connected by design as clashes too (default"
                           " false)."},
        include_spatial={"type": "boolean", "description": "Also test sites,"
                         " buildings, storeys and spaces (default false)."},
        max_pairs={"type": "integer", "description": "How many of the worst"
                   " pairs to list (default 20)."},
        time_limit_sec={"type": "integer", "description": "Time limit of the"
                        f" check (default {IFC_CLASH_SEC:g} s); a model too"
                        " large for it is sampled and the report says so."},
    ),
]
HARNESS_TOOLS = [
    T(
        "deliverables",
        "Show the deliverable files the harness tracks and their state, add a"
        " file the task asks for that is missing from the list, remove a"
        " path that is not a deliverable, or keep a file the task shipped"
        " exactly as it is.",
        ["action"],
        action={"type": "string", "enum": ["status", "add", "remove", "keep"]},
        path={"type": "string", "description": "Container path of the file."},
        reason={
            "type": "string",
            "description": "Why a path is removed, or why a shipped file"
                           " should stay unchanged.",
        },
    ),
]
LEDGER_TOOLS = [
    T(
        "ledger_add",
        "Record a requirement in the constraint ledger. check is Python code,"
        " run with python3 from the task's working directory, that calls"
        " report(passed, detail, **values).",
        ["text", "kind"],
        text={"type": "string", "description": "The requirement itself."},
        kind={"type": "string", "enum": list(ledger_lib.KINDS)},
        source={"type": "string", "description": "File and section, or task."},
        check={"type": "string", "description": "Python check code."},
        sense={
            "type": "string",
            "enum": list(ledger_lib.SENSES),
            "description": "For an objective: minimize or maximize it.",
        },
    ),
    T(
        "ledger_update",
        "Change a ledger entry (text, kind, source or check), or waive a hard"
        " constraint with the reason.",
        ["id"],
        id={"type": "string"},
        text={"type": "string"},
        kind={"type": "string", "enum": list(ledger_lib.KINDS)},
        source={"type": "string"},
        check={"type": "string"},
        waive_reason={"type": "string"},
        sense={"type": "string", "enum": list(ledger_lib.SENSES)},
    ),
    T(
        "ledger_check",
        "Run the checks of the given ledger entries, or of all entries when"
        " ids is empty, and show the results.",
        [],
        ids={"type": "array", "items": {"type": "string"}},
    ),
    T("ledger_show", "Show the whole ledger with each entry's result.", []),
]


class Harness(base_agent.Agent):
  """`base_agent.Agent` with the features listed in the module docstring."""

  def __init__(
      self,
      session: Any,
      *,
      skeletons: bool = SKELETONS,
      use_ledger: bool = LEDGER,
      gate: bool = GATE,
      optimize: bool = OPTIMIZE,
      opt_rounds: int = OPT_ROUNDS,
      opt_share: float = OPT_SHARE,
      review_pass: bool = REVIEW,
      review_share: float = REVIEW_SHARE,
      audit_pass: bool = AUDIT,
      audit_rounds: int = AUDIT_ROUNDS,
      audit_share: float = AUDIT_SHARE,
      audit_fix_share: float = AUDIT_FIX_SHARE,
      index: bool = INDEX,
      notes: bool = NOTES,
      budget: bool = BUDGET,
      lastgood: bool = LASTGOOD,
      use_vision: bool = VISION,
      ifc_clash: bool = IFC_CLASH,
      ifc_clash_sec: float = IFC_CLASH_SEC,
      ifc_touch_mm: float = IFC_TOUCH_MM,
      guard: bool = GUARD,
      fresh_run: bool = FRESH_RUN,
      fresh_run_sec: float = FRESH_RUN_SEC,
      fresh_run_max_mb: float = FRESH_RUN_MAX_MB,
      guard_drop: float = GUARD_DROP,
      image_max_side: int = IMAGE_MAX_SIDE,
      image_keep: int = IMAGE_KEEP,
      image_tokens: int = IMAGE_TOKENS,
      phases: tuple[float, ...] = PHASES,
      finalize_at: float = FINALIZE_AT,
      hard_stop: float = HARD_STOP,
      token_budget: int = TOKEN_BUDGET,
      token_budget_long: int = TOKEN_BUDGET_LONG,
      harness_dir: str = HARNESS_DIR,
      check_dir: str | None = None,
  ):
    super().__init__(session)
    self.skeletons, self.use_ledger, self.use_gate = skeletons, use_ledger, gate
    self.use_optimize, self.opt_rounds = optimize, opt_rounds
    self.opt_share = opt_share
    self.use_review, self.review_share = review_pass, review_share
    self.use_audit, self.audit_rounds = audit_pass, audit_rounds
    self.audit_share, self.audit_fix_share = audit_share, audit_fix_share
    self.use_index, self.use_notes = index, notes
    self.use_budget, self.use_lastgood = budget, lastgood
    self.phases = tuple(sorted(phases))
    self.finalize_at, self.hard_stop = finalize_at, hard_stop
    self.token_budget = max(0, int(token_budget))
    self.token_budget_long = max(0, int(token_budget_long))
    self.harness_dir = harness_dir.rstrip("/") or "/"
    self.tracker = deliverables.Tracker()
    self.ledger = ledger_lib.Ledger(check_dir or f"{self.harness_dir}/checks")
    self.tools += HARNESS_TOOLS + (LEDGER_TOOLS if use_ledger else [])
    self.use_vision = use_vision
    self.image_max_side = max(vision.MIN_SIDE, int(image_max_side))
    self.image_keep = max(1, int(image_keep))
    self.image_tokens = max(0, int(image_tokens))
    if use_vision:
      self.tools += VISION_TOOLS
    # Image messages waiting to follow the current batch of tool results.
    self.pending_images: list[dict[str, Any]] = []
    self.images_shown = 0
    self.total: float | None = None
    self.gate_rounds = 0
    self.silent_restarts = 0
    self.thought_out = 0
    self.zip_members: dict[str, set[str]] = {}
    self.templates: dict[str, tuple[str, bytes]] | None = None
    self.ledger_nudged = False
    self.next_checkpoint = 0
    self.history: list[dict[str, Any]] = []
    # The summary that describes the files as they are (a reverted round puts
    # back the one written before it).
    self.answer = ""
    self.base_margin = self.finish_margin
    self.verify_sec, self.min_round_sec = VERIFY_SEC, MIN_ROUND_SEC
    self.round: rounds.Round | None = None
    self.rounds_log: list[dict[str, Any]] = []
    self.opt_round = 0
    self.opt_stopped = False
    self.opt_noted = False
    # Tool calls run so far, and the count when every check last ran: checks
    # need not run again while nothing has happened since.
    self.tool_count = 0
    self.verified_at = -1
    self.review_done = False
    self.review_count = 0
    self.review_log: dict[str, Any] = {}
    self.audit_round = 0
    self.audit_stopped = False
    self.audit_log: list[dict[str, Any]] = []
    # The deliverables' digests when the last audit found nothing new.
    self.audit_clean: dict[str, str] | None = None
    # Degenerate-solution guard: the fullest version of each deliverable seen
    # at a gate (its measures and the copy), and a note waiting for the model.
    self.use_guard = guard
    self.guard_drop = min(0.99, max(0.01, float(guard_drop)))
    self.fullest: dict[str, tuple[dict[str, float], rounds.Snapshot]] = {}
    self.put_back: set[str] = set()  # paths whose fullest copy went back
    self.flagged: set[str] = set()  # drops the model was told of
    self.guard_log: list[dict[str, Any]] = []
    self.guard_flag = ""
    self.has_python = True
    self.textract_ready = False
    self.index_dir = f"{self.harness_dir}/index"
    self.index_info: dict[str, Any] = {}
    self.index_roots: list[str] = []
    self.notes_path = f"{self.harness_dir}/notes.md"
    self.notes_written = False
    self.started = time.monotonic()
    self.tokens = {"input": 0, "cached": 0, "output": 0}
    self.finalizing = False
    self.stopped_by = ""
    self.rescue_left: int | None = None
    self.draft_left: int | None = None
    self.write_only: list[str] = []
    self.refused = 0
    self.checkpoint_log: list[dict[str, Any]] = []
    # Last valid copy of each deliverable: path -> (digest, copy's path).
    self.lastgood: dict[str, tuple[str, str]] = {}
    self.restored: list[str] = []
    self.last_tool_at = 0.0  # time.monotonic() after the last tool batch
    # IFC clash checks: on once setup finds IFC in the task.
    self.want_ifc = ifc_clash
    self.use_ifc = False
    self.ifc_clash_sec = max(float(IFC_MIN_SEC), float(ifc_clash_sec))
    self.ifc_touch_mm = max(0.0, float(ifc_touch_mm))
    self.ifc_start_files: dict[str, str] = {}  # copy -> original path
    # (path, digest) -> the IFC deliverable's blocking problem, or ""
    self.ifc_gate_cache: dict[tuple[str, str], str] = {}
    # (path, digest) -> why a deliverable does not open in its reader, or ""
    self.format_gate_cache: dict[tuple[str, str], str] = {}
    self.placeholder_cache: dict[tuple[str, str], bool] = {}
    self.ifc_start: dict[str, set[str]] | None = None
    self.ifc_cache = clash.Cache()
    self.ifc_lock = asyncio.Lock()
    self.ifc_calls: list[dict[str, Any]] = []
    # Fresh runs of submitted scripts: the plans by script, and the copies of
    # the files the last fresh run produced, by the deliverable's path.
    self.use_fresh = fresh_run and use_ledger
    self.fresh_sec = max(float(FRESH_MIN_SEC), float(fresh_run_sec))
    self.fresh_cap_kb = max(1, int(float(fresh_run_max_mb) * 1024))
    self.fresh_plans: dict[str, freshrun.Plan] = {}
    self.fresh_outputs: dict[str, str] = {}
    self.fresh_calls: list[dict[str, Any]] = []
    self.fresh_lock = asyncio.Lock()
    self.fresh_ifc: str | None = None  # clash.available(), read once

  # Setup -------------------------------------------------------------------

  async def census(self) -> str:
    """Lists the task container's Python, common modules and office tools."""
    try:
      result = await self.session.exec(CENSUS, 60)
    except taskbridge.TaskError as exc:
      return f"(could not inspect the container: {exc})"
    return (result.get("output") or "").strip()[:2000]

  async def setup(self) -> str:
    """Connects MCP servers, inspects the container and lists deliverables.

    Returns:
      The system prompt.
    """
    mcp = await self.connect_mcp()
    left = self.session.time_left()
    self.total = left
    self.finish_margin = (
        base_agent.FINISH_MARGIN_SEC
        if left is None
        else min(base_agent.FINISH_MARGIN_SEC, max(left, 0) / 4)
    )
    self.base_margin = self.finish_margin
    if left is not None:
      self.verify_sec = min(VERIFY_SEC, max(5.0, 0.05 * left))
      self.min_round_sec = min(MIN_ROUND_SEC, max(5.0, 0.05 * left))
    census = await self.census()
    self.has_python = "missing" not in census.split("\n", 1)[0]
    files = await self.build_index() if self.use_index else ""
    if self.use_notes and not self.notes_allowed():
      self.use_notes = False
      await self.session.log("harness: notes off: the path is in a task folder")
    if self.use_notes:
      self.tools += NOTES_TOOLS
    candidates = deliverables.extract(
        self.session.instruction, self.session.workdir
    )
    try:
      written = await self.tracker.prepare(
          self.session, candidates, skeletons=self.skeletons
      )
    except taskbridge.TaskError as exc:
      written = []
      await self.session.log(f"harness: deliverable setup failed: {exc}")
    await self.session.log(
        "harness: deliverables "
        + json.dumps({
            "found": [c.path for c in candidates if c.is_deliverable],
            "ignored": [c.path for c in candidates if not c.is_deliverable],
            "skeletons": written,
            "shipped": {
                i.path: i.placeholder or "no placeholder sign"
                for i in self.tracker.items.values() if i.existed
            },
            "baseline_files": len(self.tracker.baseline),
        })[:3000]
    )
    await self.size_budget(candidates)
    environment = f"\nThe task container: {census}\n" if census else ""
    ifc = await self.setup_ifc() if self.want_ifc else ""
    fresh = await self.setup_fresh() if self.use_fresh else ""
    return SYSTEM.format(
        workdir=self.session.workdir,
        mcp=mcp,
        scratch=SCRATCH,
        minutes=int(left / 60) if left else "unlimited",
        environment=environment,
        files=files,
        vision=VISION_PROMPT.format(
            side=self.image_max_side,
            keep=self.image_keep,
            notes=" with the notes tool" if self.use_notes else "",
        ) if self.use_vision else "",
        ifc=ifc,
        fresh=fresh,
        deliverables=self.tracker.table(),
        ledger=(LEDGER_PROMPT + (audit.PROMPT if self.audits_apply() else ""))
        if self.use_ledger else "",
        notes=NOTES_PROMPT.format(path=self.notes_path)
        if self.use_notes else "",
        budget=BUDGET_LINE.format(
            marks=", ".join(f"{m:.0%}" for m in self.phases),
            finalize=f"{self.finalize_at:.0%}",
        ) if self.use_budget and (
            self.total or self.token_budget or TOTAL_TOKENS) else "",
    )

  def task_roots(self) -> list[str]:
    """The task's folders: the working directory, the folders world tasks
    use and every absolute path in the instruction (a file for its folder)."""
    candidates = [self.session.workdir, *EXTRA_ROOTS] + [
        m.group(1).rstrip(".,;:")
        for m in deliverables.ABS_PATH.finditer(self.session.instruction)
    ]
    return [c for c in dict.fromkeys(candidates) if rounds.allowed(c)]

  def ifc_deliverables(self) -> list[str]:
    return [p for p, i in self.tracker.items.items() if i.kind == "ifc"]

  async def setup_ifc(self) -> str:
    """Turns the clash tool on for a task with IFC, after copying the IFC
    files present at the start; returns the system prompt's section."""
    reason = clash.available()
    if reason:
      await self.session.log(f"harness: ifc_clash off: {reason}")
      return ""
    folder = f"{self.harness_dir}/ifc_start"
    q = shlex.quote
    roots = " ".join(q(r) for r in self.task_roots())
    listed = " ".join(q(p) for p in self.ifc_deliverables())
    listed = f" for f in {listed}; do echo \"$f\"; done;" if listed else ""
    command = (
        f"d={q(folder)}; rm -rf \"$d\" && mkdir -p \"$d\" || exit 0;"
        f" {{ for r in {roots}; do [ -d \"$r\" ] && find \"$r\" -type f"
        f" -iname '*.ifc' -size -{IFC_MAX_BYTES // 512} 2>/dev/null; done;"
        f"{listed} }}"
        f" | grep -vF {q(self.harness_dir + '/')} | awk '!seen[$0]++'"
        f" | head -n {IFC_START_FILES} | {{ n=0; while IFS= read -r f; do"
        ' [ -f "$f" ] || continue; n=$((n+1));'
        ' cp "$f" "$d/$n.ifc" && printf "IFCSTART %s\t%s\n" "$d/$n.ifc" "$f";'
        " done; }"
    )
    try:
      result = await self.session.exec(command, 120)
    except taskbridge.TaskError as exc:
      result = {"output": ""}
      await self.session.log(f"harness: ifc snapshot failed: {exc}")
    for line in (result.get("output") or "").splitlines():
      if line.startswith("IFCSTART ") and "\t" in line:
        copy, original = line[len("IFCSTART "):].split("\t", 1)
        self.ifc_start_files[copy] = original
    involved = (
        self.ifc_start_files or self.ifc_deliverables()
        or IFC_WORD.search(self.session.instruction)
    )
    await self.session.log("harness: ifc " + json.dumps({
        "on": bool(involved),
        "start_files": sorted(self.ifc_start_files.values()),
    })[:2000])
    if not involved:
      return ""
    self.use_ifc = True
    self.tools += IFC_TOOLS
    self.ledger.runners["ifc_clash"] = self.ifc_check
    start = ""
    if self.ifc_start_files:
      start = (
          " The harness copied the IFC files present at the start ("
          + ", ".join(sorted(self.ifc_start_files.values())[:5])
          + (", ..." if len(self.ifc_start_files) > 5 else "")
          + ") to tell your new and changed elements from the existing ones."
      )
    return IFC_PROMPT.format(touch=f"{self.ifc_touch_mm:g}", start=start)

  # The loop ----------------------------------------------------------------

  async def run(self) -> str:
    """Runs the task until the model's answer passes the gate or time is up."""
    system = await self.setup()
    self.messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": self.session.instruction},
    ]
    nudges, head = 0, ""
    while True:
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        return await self.out_of_time("Time is almost up.")
      self.write_only = await self.draft_turn()
      if (self.use_budget and self.progress()[0] >= self.hard_stop
          and not await self.rescue()):
        self.stopped_by = "hard stop"
        await self.session.log(
            "harness: hard stop " + json.dumps(self.budget_state())
        )
        return await self.out_of_time(
            "The budget for this task is used up."
        )
      try:
        reply = await self.complete(head=head)
      except base_agent.OutOfTime:
        return await self.out_of_time(
            "Time is almost up, and the model is not answering."
        )
      except base_agent.CutOff:
        return await self.out_of_time("Time is almost up.")
      arguments = [
          base_agent.parse_arguments(call) for call in reply.calls.values()
      ]
      if reply.text or reply.calls:
        self.messages.append(reply.message())
      text = base_agent.visible(head + reply.text)
      if text and self.round is None:
        # During a round the summary from before it stands until the round
        # is kept.
        self.session.final_message = text
      if not reply.calls:
        if base_agent.visible(reply.text) and reply.finish == "length":
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        if base_agent.visible(reply.text):
          note = await self.on_answer(text)
          if note is None:
            return await self.final_text(self.answer)
          self.messages.append({"role": "user", "content": note})
          head = ""
          continue
        if (reply.finish == "length"
            and self.thought_out < THOUGHT_OUT_TRIES):
          self.thought_out += 1
          before = self.output_ceiling
          self.output_ceiling = max(
              before, min(THOUGHT_CEILING, before * 2))
          await self.session.log(
              "harness: empty reply cut at the output limit"
              f" ({self.max_output} tokens), limit now {self.output_ceiling}"
          )
          self.messages.append({
              "role": "user",
              "content": (
                  "Your last reply spent the whole output limit on reasoning"
                  " and said nothing. Take the next concrete step now with a"
                  " tool call; write long content to files in parts."
              ),
          })
          continue
        if nudges >= 2:
          if self.round is not None:
            return await self.out_of_time("The model stopped answering.")
          if self.silent_restarts < MAX_SILENT_RESTARTS:
            # Silence is not a finished task: the gate decides, as it would
            # for an answer, and its note restarts the work.
            self.silent_restarts += 1
            note = await self.on_answer(text or self.session.final_message)
            if note is not None:
              await self.session.log(
                  f"harness: silent turns, gate restarted ({self.silent_restarts})"
              )
              nudges, head = 0, ""
              self.messages.append({"role": "user", "content": note})
              continue
            return await self.final_text(self.answer)
          return await self.final_text(text or self.session.final_message)
        nudges += 1
        self.messages.append({
            "role": "user",
            "content": (
                "Continue the task; when it is done, answer with "
                "your summary of the deliverables."
            ),
        })
        continue
      nudges, head = 0, ""
      self.thought_out = 0
      for call, args in zip(reply.calls.values(), arguments):
        self.tool_count += 1
        if (self.write_only and isinstance(args, dict)
            and not self.names_missing(args)):
          self.refused += 1
          result = WRITE_ONLY_NOTE.format(missing="; ".join(self.write_only))
        else:
          result = (
              await self.run_tool(call["name"], args)
              if isinstance(args, dict)
              else args
          )
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit;"
              " write large files in parts."
          )
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      self.last_tool_at = time.monotonic()
      left = self.session.time_left()
      if left is not None:
        self.messages[-1]["content"] += f"\n[{int(left // 60)} minutes left]"
      self.messages[-1]["content"] += await self.checkpoint()
      self.messages[-1]["content"] += await self.maybe_draft()
      self.attach_images()
      if self.prompt_tokens > self.compact_at():
        await self.compact()

  async def finish(self, why: str) -> str:
    """Asks for the final summary without tools, then adds the file list."""
    return await self.final_text(await super().finish(why))

  async def rescue(self) -> bool:
    """Whether the run goes on past the hard stop to write a missing file.

    The first call past the hard stop starts the rescue if a deliverable has
    no file, an empty one or still the placeholder skeleton; each later call
    spends one of RESCUE_REQUESTS.
    The rescue ends once every deliverable has a file, the requests are spent
    or the budget used reaches RESCUE_LIMIT.
    """
    if self.rescue_left == 0 or self.progress()[0] >= RESCUE_LIMIT:
      return False
    missing = await self.missing_content()
    if not missing:
      return False
    self.write_only = missing
    if self.rescue_left is None:
      self.rescue_left = RESCUE_REQUESTS
      await self.session.log(
          "harness: rescue " + json.dumps(
              {"missing": missing, **self.budget_state()})
      )
      self.messages.append({"role": "user", "content": RESCUE_NOTE.format(
          missing="; ".join(missing), n=RESCUE_REQUESTS)})
    self.rescue_left -= 1
    return True

  async def missing_content(self) -> list[str] | None:
    """Deliverables with no file, an empty one or the placeholder skeleton.

    None when the task container could not be read.
    """
    try:
      statuses = await self.tracker.refresh(self.session)
    except taskbridge.TaskError:
      return None
    out = []
    for path, item in self.tracker.items.items():
      st = statuses.get(path)
      if (not st or not st.exists or st.size == 0
          or (item.skeleton_digest and st.digest == item.skeleton_digest)
          or await self.placeholder_file(path, st)):
        out.append(path)
    return out

  async def placeholder_file(self, path: str, st: Any) -> bool:
    """Whether a zip or workbook deliverable holds nothing the task asks for.

    Flash met the draft phase with a zip of one 18-byte placeholder.txt, and
    later with a zip whose workbook had column headers on every sheet and no
    rows (the grader rejects it as empty schedules). A zip counts as content
    once it holds a member the instruction names, or, when the instruction
    names none, at least ZIP_MIN_BYTES of data, and no workbook in it is
    headers only; a workbook counts once a sheet has a row. Kept per file
    content."""
    k = formats.kind(path)
    if k not in ("zip", "xlsx") or st.is_dir:
      return False
    key = (path, st.digest)
    if key not in self.placeholder_cache:
      try:
        data = await self.read_bytes(path, IFC_MAX_BYTES, "check")
      except taskbridge.TaskError:
        return False
      if k == "zip":
        empty = (formats.zip_placeholder(data, self.session.instruction)
                 or formats.zip_unfilled_workbooks(data))
      else:
        empty = formats.unfilled_workbook(data)
      self.placeholder_cache[key] = bool(empty)
    return self.placeholder_cache[key]

  async def maybe_draft(self) -> str:
    """Starts the draft phase the first time DRAFT_AT of the budget is used.

    It starts only before the finalize point and only if a deliverable has no
    content; either way it is checked once.
    """
    if (not self.use_budget or self.draft_left is not None
        or DRAFT_REQUESTS <= 0):
      return ""
    used = self.progress()[0]
    if used < DRAFT_AT:
      return ""
    self.draft_left = 0
    if used >= self.finalize_at:
      return ""
    missing = await self.missing_content()
    if not missing:
      return ""
    self.draft_left = DRAFT_REQUESTS
    await self.session.log(
        "harness: draft " + json.dumps({"missing": missing,
                                        **self.budget_state()}))
    return DRAFT_NOTE.format(used=f"{used:.0%}", missing="; ".join(missing),
                             n=DRAFT_REQUESTS)

  async def draft_turn(self) -> list[str]:
    """The deliverables a draft-phase turn must write, or [] outside it."""
    if not self.draft_left:
      return []
    missing = await self.missing_content()
    if not missing:
      self.draft_left = 0
      await self.session.log(
          f"harness: draft done ({self.refused} calls refused)")
      return []
    self.draft_left -= 1
    if not self.draft_left:
      await self.session.log(
          f"harness: draft phase over without content ({self.refused} calls"
          " refused)")
    return missing

  def names_missing(self, args: dict[str, Any]) -> bool:
    """Whether a tool call writes one of the deliverables still to write.

    A write_file call must target one; a command must name one outside
    comments and contain a write. Told that only calls naming the file would
    run, Flash put the path in a comment atop its read scripts.
    """
    names = [p for path in self.write_only
             for p in (path, os.path.basename(path))]
    if "content" in args and "path" in args:
      return any(str(args["path"]).endswith(p) for p in names)
    # whole-line comments only: a "#" inside a string may be file content
    command = re.sub(r"(?m)^\s*#[^\n]*", "", str(args.get("command", "")))
    return (any(p in command for p in names)
            and WRITE_PATTERN.search(command) is not None)

  async def out_of_time(self, why: str) -> str:
    """Ends the run when time is up, closing a round that is still open.

    A round cut short is verified (and undone if it does not pass) before the
    final summary. A reverted round ends the run with the summary written
    before it, since that is the version now on disk.
    """
    if self.round is not None:
      kept, _ = await self.end_round("time")
      if not kept:
        return await self.final_text(self.answer)
      why = (
          "The time for this round is up; your changes passed every check"
          " and are kept."
      )
    return await self.finish(why)

  async def on_answer(self, text: str) -> str | None:
    """Decides what follows an answer: None to finish, else the next note.

    In order: an open round is closed (kept or undone), the gate checks the
    deliverables and the ledger, then the first audit (once), the review, an
    optimization round or a later audit may start.
    """
    self.answer = text
    if self.round is not None:
      kept, _ = await self.end_round("answer")
      if kept:
        self.session.final_message = text
    ok, note = await self.gate()
    if not ok:
      return note
    note = None
    if self.audit_round == 0:
      note = await self.maybe_audit()
    if note is None:
      note = await self.maybe_review()
    if note is None:
      note = await self.maybe_optimize()
    if note is None:
      note = await self.maybe_audit()
    if self.guard_flag:
      flag, self.guard_flag = self.guard_flag, ""
      if note is not None:
        note = f"{flag}\n\n{note}"
    return note

  async def run_all_checks(self, force: bool = False) -> None:
    """Runs every ledger check, unless they ran after the last tool call."""
    if not (self.use_ledger and self.ledger.items):
      return
    if not force and self.verified_at == self.tool_count:
      return
    await self.run_ledger(self.ledger)
    self.verified_at = self.tool_count

  async def run_ledger(
      self, book: ledger_lib.Ledger, ids: list[str] | None = None
  ) -> list[ledger_lib.Constraint]:
    """Runs a ledger's checks, the fresh runs of submitted scripts first.

    A clash check of a script's output then tests the file the fresh run
    produced, not the one left from interactive work.
    """
    items = [book.get(i) for i in ids] if ids else list(book.items.values())
    first = [c.id for c in items if is_fresh(c)]
    rest = [c.id for c in items if c.id not in first]
    ran = []
    for group in (first, rest):
      if group:
        ran += await ledger_lib.run_checks(
            self.session, book, group, timeout_sec=CHECK_TIMEOUT_SEC
        )
    return ran

  # Guarded rounds ----------------------------------------------------------

  def round_budget(self, share: float) -> float | None:
    """Returns the seconds a new round may take, or None if too little is left.

    A round gets `share` of the task's time at most, and ends early enough to
    leave `verify_sec` for its checks and the usual finish margin.
    """
    left = self.session.time_left()
    if left is None or not self.total:
      return math.inf
    room = left - self.base_margin - self.verify_sec
    budget = min(share * self.total, room)
    return budget if budget >= self.min_round_sec else None

  async def start_round(
      self, kind: str, budget: float, baseline: dict[str, float]
  ) -> rounds.Round | None:
    """Snapshots the files a round may change and opens the round.

    Returns:
      The round, or None if the snapshot failed (the round does not start).
    """
    number = sum(r["kind"] == kind for r in self.rounds_log) + 1
    paths = list(self.tracker.items) + rounds.check_paths(
        self.ledger, self.session.workdir
    )
    snap = await rounds.take(
        self.session, paths, f"{self.harness_dir}/snapshots/{kind}{number}"
    )
    if not snap.ok:
      await self.session.log(
          f"harness: {kind} round not started: snapshot failed ({snap.note})"
      )
      return None
    problems, _ = self.tracker.problems()
    left = self.session.time_left()
    end_left = (
        None if left is None or math.isinf(budget) else left - budget
    )
    self.round = rounds.Round(
        kind=kind,
        number=number,
        snapshot=snap,
        ledger_state=self.ledger.state(),
        summary_before=self.answer,
        end_left=end_left,
        problems_before=problems,
        passing_before=[
            c.id for c in self.ledger.items.values()
            if c.kind == "hard" and c.status == "pass"
        ],
        baseline=dict(baseline),
        started=time.monotonic(),
        measures=await self.measure() if self.use_guard else None,
        served={
            c.id: c.numbers["served"] for c in self.ledger.items.values()
            if c.kind == "hard" and c.status == "pass"
            and "served" in c.numbers
        },
    )
    if end_left is not None:
      self.finish_margin = max(self.base_margin, end_left)
    if kind == "optimize":
      self.ledger.frozen = "an optimization round runs"
    await self.session.log(
        f"harness: {kind} round {number} started"
        + (f" ({budget:.0f} s)" if not math.isinf(budget) else "")
    )
    return self.round

  async def end_round(self, reason: str) -> tuple[bool, str]:
    """Closes the open round: verifies it, and undoes it if it does not pass.

    Args:
      reason: Why it ends: "answer" or "time".

    Returns:
      (kept, the reason for the decision).
    """
    rnd, self.round = self.round, None
    self.finish_margin = self.base_margin
    self.ledger.frozen = ""
    left = self.session.time_left()
    improved = False
    if left is not None and left < self.base_margin + 10:
      keep, why = False, "no time left to verify the changes"
    else:
      await self.tracker.refresh(self.session)
      problems, _ = self.tracker.problems()
      await self.run_all_checks(force=True)
      keep, why, improved = rounds.judge(
          rnd, problems, self.ledger, self.ledger.objectives()
      )
      if self.use_guard:
        before = keep
        after = await self.measure()
        keep, why = rounds.completeness_rule(
            rnd, keep, why, problems, self.ledger, after, self.guard_drop
        )
        thinner = completeness.drops(rnd.measures or {}, after,
                                     self.guard_drop)
        if keep != before or (keep and thinner):
          self.guard_log.append({"round": f"{rnd.kind} {rnd.number}",
                                 "kept": keep, "reason": why[:400]})
        if keep and thinner:
          self.guard_flag = GUARD_FLAG.format(
              drops="\n".join(f"- {d}" for d in thinner.values())
          )
        if keep and not before:
          improved = False
    restored, bad = None, []
    if not keep:
      restored, bad = await rounds.restore(self.session, rnd.snapshot)
      self.ledger.restore(rnd.ledger_state)
      self.answer = rnd.summary_before
      self.session.final_message = rnd.summary_before
      if restored:
        self.verified_at = self.tool_count
      await self.tracker.refresh(self.session)
    if rnd.kind == "optimize":
      self.opt_round = rnd.number
      if not keep or not improved:
        self.opt_stopped = True
    entry = {
        "kind": rnd.kind,
        "round": rnd.number,
        "ended_by": reason,
        "outcome": "kept" if keep else "reverted",
        "reason": why[:600],
        "seconds": round(time.monotonic() - rnd.started, 1),
    }
    if restored is not None:
      entry["restored"] = restored
      if bad:
        entry["restore_problems"] = bad[:10]
    self.rounds_log.append(entry)
    await self.session.log("harness: round " + json.dumps(entry))
    if rnd.kind == "audit" and self.audit_log:
      done = self.audit_log[-1]
      done["fix"] = entry["outcome"]
      done["fix_reason"] = entry["reason"][:300]
      done["still_failing"] = [
          c.id for c in self.ledger.blocking() if c.origin == "audit"
      ]
      await self.session.log("harness: audit " + json.dumps(done))
    return keep, why

  # Reviewer pass ------------------------------------------------------------

  async def ensure_textract(self) -> str:
    """Copies textract.py into the task container once; returns its path."""
    path = f"{self.harness_dir}/textract.py"
    if not self.textract_ready:
      await self.session.write_file(path, TEXTRACT)
      self.textract_ready = True
    return path

  async def deliverable_texts(
      self, max_chars: int, seconds: float
  ) -> list[dict[str, Any]]:
    """Extracts the text of every deliverable that exists, in the container.

    Uses textract.py with the container's python3; without python3, text-like
    files are read with head and other files are listed without text.
    """
    statuses = await self.tracker.refresh(self.session)
    paths = [p for p, st in statuses.items() if st.exists]
    if not paths:
      return []
    if not self.has_python:
      docs = []
      for path in paths:
        st = statuses[path]
        doc = {"path": path, "size": st.size, "kind": deliverables.kind_of(path),
               "text": "", "note": ""}
        if doc["kind"] in TEXT_KINDS:
          result = await self.session.exec(
              f"head -c {max_chars} {shlex.quote(path)}", 30
          )
          doc["text"] = result.get("output") or ""
        else:
          doc["note"] = "not readable here: the container has no python3"
        docs.append(doc)
      return docs
    script = await self.ensure_textract()
    deadline = max(5, int(seconds) - 5)
    command = (
        f"python3 {shlex.quote(script)} extract --max-chars {max_chars}"
        f" --max-files 40 --deadline {deadline} -- "
        + " ".join(shlex.quote(p) for p in paths)
    )
    result = await self.session.exec(command, max(10, int(seconds)))
    docs = []
    for line in (result.get("output") or "").splitlines():
      try:
        doc = json.loads(line)
      except ValueError:
        continue
      if isinstance(doc, dict) and "path" in doc:
        docs.append(doc)
    return docs

  async def side_call(
      self,
      messages: list[dict[str, Any]],
      seconds: float,
      tools: list[dict[str, Any]] | None = None,
  ) -> base_agent.Reply | None:
    """One model call outside the main conversation, within `seconds`.

    Retries once after a transient failure, and once when the reply holds only
    a tool call (some endpoints ignore tool_choice "none"), as long as the
    time allows. Usage is reported like every other call. With `tools`, the
    call offers those tools instead of the main loop's, and a reply with tool
    calls is returned as it is.

    Returns:
      The reply, or None if the call failed or ran out of time.
    """
    deadline = time.monotonic() + seconds
    retried_error = retried_tools = False
    while True:
      budget = deadline - time.monotonic()
      if budget < 5:
        return None
      left = self.session.time_left()
      # cut off at the deadline, and never inside the final summary's margin
      reserve = 0.0 if left is None else max(self.base_margin, left - budget)
      main_tools = self.tools
      if tools is not None:
        self.tools = tools
      try:
        reply = await self.stream(
            messages, "none" if tools is None else "auto", reserve
        )
      except (base_agent.CutOff, asyncio.TimeoutError) as exc:
        await self.session.log(f"harness: side call cut off ({exc!r})"[:300])
        return None
      except openai.APIStatusError as exc:
        transient = exc.status_code in (408, 409, 429) or exc.status_code >= 500
        if not transient or retried_error or deadline - time.monotonic() < 40:
          await self.session.log(f"harness: side call failed ({exc})"[:300])
          return None
        retried_error = True
        await asyncio.sleep(10)
        continue
      except openai.OpenAIError as exc:
        await self.session.log(f"harness: side call failed ({exc})"[:300])
        return None
      finally:
        self.tools = main_tools
      if reply.finish is None:
        return None
      await self.report(reply)
      if tools is not None:
        return reply
      if reply.calls and not base_agent.visible(reply.text) and not retried_tools:
        retried_tools = True
        await self.session.log("harness: side call answered with a tool call")
        messages = messages[:-1] + [{
            **messages[-1],
            "content": messages[-1]["content"] + review.NO_TOOLS,
        }]
        continue
      return reply

  def review_call_sec(self) -> float:
    if not self.total:
      return REVIEW_CALL_SEC
    return min(REVIEW_CALL_SEC, max(10.0, 0.05 * self.total))

  async def run_reviewer(self, call_sec: float) -> list[str] | None:
    """One reviewer call over the deliverables; None if it failed.

    Fills review_log (files, chars, seconds, defects, severity, outcome).
    """
    started = time.monotonic()
    docs = await self.deliverable_texts(
        REVIEW_DOC_CHARS, min(120.0, max(10.0, call_sec))
    )
    message = review.request(
        self.session.instruction,
        self.ledger.table(detail_chars=600) if self.use_ledger else
        "(no ledger)",
        self.answer,
        docs,
        notes=await self.notes_text(),
        budget=REVIEW_DOC_CHARS,
    )
    reply = await self.side_call(
        [
            {"role": "system",
             "content": review.REVIEWER.format(limit=REVIEW_MAX_DEFECTS)},
            {"role": "user", "content": message},
        ],
        call_sec,
    )
    self.review_log = {
        "files": len(docs),
        "chars": len(message),
        "seconds": round(time.monotonic() - started, 1),
    }
    if reply is None:
      self.review_log["outcome"] = "failed"
      return None
    text = base_agent.visible(reply.text)
    defects = review.parse(text, REVIEW_MAX_DEFECTS)
    self.review_log.update(
        defects=len(defects), severity=review.severities(defects)
    )
    if not text:
      self.review_log["outcome"] = "empty reply"
    elif not defects:
      self.review_log["outcome"] = "no defects"
    return defects

  async def review_at_finalize(self) -> str:
    """Runs the reviewer once at the finalize point, before any answer.

    Returns:
      Text for the finalize note that lists the defects, or "".
    """
    if not self.use_review or self.review_done:
      return ""
    if len(self.session.instruction) < REVIEW_MIN_CHARS:
      return ""
    self.review_done = True
    call_sec = self.review_call_sec()
    left = self.session.time_left()
    if left is not None and (
        left - self.base_margin - self.verify_sec - call_sec
        < self.min_round_sec
    ):
      self.review_log = {"outcome": "skipped at finalize: too little time",
                         "at": "finalize"}
      await self.session.log("harness: review " + json.dumps(self.review_log))
      return ""
    defects = await self.run_reviewer(call_sec)
    self.review_log["at"] = "finalize"
    if defects:
      self.review_log["outcome"] = "defects, listed in the finalize note"
    await self.session.log("harness: review " + json.dumps(self.review_log))
    if not defects:
      return ""
    return review.FINALIZE_DEFECTS.format(
        defects="\n".join(f"{n}. {d}" for n, d in enumerate(defects, 1))
    )

  async def maybe_review(self) -> str | None:
    """Runs the reviewer, and opens a fix round if it found defects.

    After a fix round a new reviewer reads the files again, up to
    REVIEW_ROUNDS times and not past the finalize point.

    Returns:
      The note that opens the fix round, or None (no round).
    """
    if not self.use_review or self.review_done:
      return None
    if self.review_count and self.finalizing:
      return None
    if len(self.session.instruction) < REVIEW_MIN_CHARS:
      return None
    self.review_done = True
    self.review_count += 1
    call_sec = self.review_call_sec()
    left = self.session.time_left()
    if left is not None and (
        left - self.base_margin - self.verify_sec - call_sec
        < self.min_round_sec
    ):
      self.review_log = {"outcome": "skipped: too little time"}
      await self.session.log("harness: review " + json.dumps(self.review_log))
      return None
    defects = await self.run_reviewer(call_sec)
    if defects is None:
      await self.session.log("harness: review " + json.dumps(self.review_log))
      return None
    if defects:
      budget = self.round_budget(self.review_share)
      if budget is None:
        self.review_log["outcome"] = "defects, too little time to fix"
      elif await self.start_round("review", budget, {}) is None:
        self.review_log["outcome"] = "defects, round not started"
      else:
        self.review_log["outcome"] = "fix round"
        self.review_log["round"] = self.review_count
        self.review_done = self.review_count >= REVIEW_ROUNDS
        minutes = (
            "unlimited" if math.isinf(budget) else max(1, int(budget // 60))
        )
        await self.session.log(
            "harness: review " + json.dumps(self.review_log)
        )
        return review.NOTE.format(
            defects="\n".join(
                f"{n}. {d}" for n, d in enumerate(defects, 1)
            ),
            minutes=minutes,
        )
    await self.session.log("harness: review " + json.dumps(self.review_log))
    return None

  # Audit rounds ---------------------------------------------------------------

  def audits_apply(self) -> bool:
    return (
        self.use_audit
        and self.use_ledger
        and self.audit_rounds > 0
        and len(self.session.instruction) >= LEDGER_MIN_CHARS
    )

  def audit_room(self) -> float | None:
    """Seconds an audit round (the auditor and its fix round) may still use.

    With budgeting on, the round must be over by the finalize point; in any
    case it leaves the time to verify a fix round and the finish margin.
    None when the task has no time limit.
    """
    left = self.session.time_left()
    if left is None or not self.total:
      return None
    end = (1 - self.finalize_at) * self.total if self.use_budget else 0.0
    return left - max(end, self.base_margin) - self.verify_sec

  def past_finalize(self) -> bool:
    return self.use_budget and (
        self.finalizing or self.progress()[0] >= self.finalize_at
    )

  async def audit_done(self, entry: dict[str, Any], stop: bool = True) -> None:
    """Records an audit round that opens no fix round; `stop` ends the audits."""
    self.audit_stopped = self.audit_stopped or stop
    self.audit_log.append(entry)
    await self.session.log("harness: audit " + json.dumps(entry))

  async def maybe_audit(self) -> str | None:
    """Runs an auditor, and opens a fix round if it found new failures.

    Returns:
      The note that opens the fix round, or None (no round).
    """
    if not self.audits_apply() or self.audit_stopped:
      return None
    if self.audit_round >= self.audit_rounds:
      return None
    number = self.audit_round + 1
    if self.past_finalize():
      await self.audit_done({"round": number, "skipped": "finalizing"})
      return None
    if self.audit_clean is not None:
      now = await self.tracker.refresh(self.session)
      if not any(st.is_dir for st in now.values()) and self.audit_clean == {
          p: st.digest for p, st in now.items()
      }:
        await self.audit_done(
            {"round": number, "skipped": "no change since the last audit"}
        )
        return None
    room = self.audit_room()
    seconds = math.inf
    if room is not None:
      seconds = min(self.audit_share * self.total, room - self.min_round_sec)
      if seconds < self.min_round_sec:
        await self.audit_done({"round": number, "skipped": "too little time"})
        return None
    await self.tracker.refresh(self.session)
    problems, _ = self.tracker.problems()
    if problems:
      await self.audit_done(
          {"round": number, "skipped": "deliverable problems"}
      )
      return None
    guard = await rounds.take(
        self.session, list(self.tracker.items),
        f"{self.harness_dir}/snapshots/audit{number}-guard",
    )
    if not guard.ok:
      await self.audit_done(
          {"round": number, "skipped": f"snapshot failed ({guard.note})"}
      )
      return None
    self.audit_round = number
    started, units = time.monotonic(), self.token_units()
    before = {p: (st.exists, st.digest) for p, st in self.tracker.last.items()}
    found, info = await self.run_auditor(number, seconds)
    entry: dict[str, Any] = {"round": number, **info}
    after = await self.tracker.refresh(self.session)
    if any(st.is_dir for st in after.values()) or before != {
        p: (st.exists, st.digest) for p, st in after.items()
    }:
      # Folders cannot be compared cheaply, so they always go back.
      restored, _ = await rounds.restore(self.session, guard)
      entry["deliverables_restored"] = restored
      await self.tracker.refresh(self.session)
    if self.use_ifc:
      present = [p for p in self.ifc_deliverables()
                 if self.tracker.last.get(p) is not None
                 and self.tracker.last[p].exists]
      for path in present:
        found.add(audit.IFC_REQUIREMENT.format(path=path), "hard",
                  audit.IFC_SOURCE, audit.ifc_check(path)).category = "safety"
      entry["ifc_checks"] = len(present)
    if self.use_fresh and self.fresh_plans:
      for plan in self.fresh_plans.values():
        found.add(plan.requirement(self.session.workdir), "hard",
                  FRESH_SOURCE, plan.check()).category = "format"
      entry["fresh_runs"] = len(self.fresh_plans)
    if found.items:
      await self.run_ledger(found)
    new = audit.new_failures(found, self.ledger, AUDIT_MAX_ADD)
    kept = [
        self.add_audit_entry(c, number)
        for c in audit.functional_passing(found, self.ledger, AUDIT_MAX_KEEP)
    ]
    categories: dict[str, int] = {}
    for c in found.items.values():
      categories[c.category or "none"] = categories.get(c.category or "none",
                                                        0) + 1
    entry.update(
        requirements=len(found.items),
        categories=categories,
        failing=sum(c.status == "fail" for c in found.items.values()),
        errors=sum(c.status == "error" for c in found.items.values()),
        new_failing=len(new),
        functional_kept=[c.id for c in kept],
        seconds=round(time.monotonic() - started, 1),
        tokens=round(self.token_units() - units),
    )
    if not new:
      entry["fix"] = (
          "none: nothing new" if found.items else "none: no requirement found"
      )
      self.audit_clean = (
          None if any(st.is_dir for st in self.tracker.last.values())
          else {p: st.digest for p, st in self.tracker.last.items()}
      )
      await self.audit_done(entry, stop=False)
      return None
    budget = self.round_budget(self.audit_fix_share)
    room = self.audit_room()
    if budget is not None and room is not None:
      budget = min(budget, room)
    if self.past_finalize() or budget is None or budget < self.min_round_sec:
      entry["fix"] = "none: too little time or budget"
      await self.audit_done(entry)
      return None
    state = self.ledger.state()
    added = [self.add_audit_entry(c, number) for c in new]
    if await self.start_round("audit", budget, {}) is None:
      self.ledger.restore(state)
      entry["fix"] = "none: round not started"
      await self.audit_done(entry)
      return None
    entry["added"] = [c.id for c in added]
    entry["fix"] = "round"
    self.audit_log.append(entry)  # logged when the round ends
    minutes = "unlimited" if math.isinf(budget) else max(1, int(budget // 60))
    return audit.NOTE.format(
        failures=audit.failure_lines(added), minutes=minutes
    )

  def add_audit_entry(
      self, c: ledger_lib.Constraint, number: int
  ) -> ledger_lib.Constraint:
    """Puts an auditor's entry, with its last result, in the main ledger."""
    item = self.ledger.add(
        c.text, "hard", f"audit {number}, {c.source}", c.check,
        origin="audit",
    )
    item.category = c.category
    item.status, item.detail = c.status, c.detail
    item.values, item.numbers = dict(c.values), dict(c.numbers)
    item.checked_at = c.checked_at
    return item

  async def run_auditor(
      self, number: int, seconds: float
  ) -> tuple[ledger_lib.Ledger, dict[str, Any]]:
    """Runs one auditor conversation, from scratch, within `seconds`.

    Returns:
      The auditor's requirements with their checks, and how it ended.
    """
    found = ledger_lib.Ledger(f"{self.harness_dir}/audit{number}")
    found.runners = self.ledger.runners
    deadline = time.monotonic() + seconds
    tools = [
        t for t in self.tools if t["function"]["name"] in audit.SHARED
    ] + audit.TOOLS
    indexed = bool(self.index_info.get("files"))
    docs = (
        " Find clauses, tables and values in the task's documents with"
        " doc_search and read passages with doc_read."
        if indexed else ""
    )
    files = ""
    if indexed:
      files = (
          f"\n## Input files\nIndexed under {', '.join(self.index_roots)};"
          f" the full list is in {self.index_dir}/manifest.tsv."
          if self.has_python else
          f"\n## Input files\nUnder {', '.join(self.index_roots)}."
      )
    minutes = (
        "unlimited" if math.isinf(seconds) else max(1, int(seconds // 60))
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": audit.AUDITOR.format(
            workdir=self.session.workdir, docs=docs,
            ifc=audit.IFC if self.use_ifc else "",
            scratch=f"{SCRATCH}/audit{number}", minutes=minutes,
            turns=AUDIT_TURNS)},
        {"role": "user", "content": audit.REQUEST.format(
            instruction=self.session.instruction.strip(),
            deliverables=self.tracker.table(), files=files)},
    ]
    turns, ended = 0, "answer"
    main_tokens = self.prompt_tokens
    try:
      while True:
        if turns >= AUDIT_TURNS:
          ended = "turn limit"
          break
        if self.past_finalize():
          ended = "budget"
          break
        budget = deadline - time.monotonic()
        if budget < 5:
          ended = "time"
          break
        # sizes the output limit for this conversation, not the main one
        self.prompt_tokens = len(json.dumps(messages)) // 4
        if self.prompt_tokens > self.compact_at():
          ended = "context full"
          break
        reply = await self.side_call(messages, budget, tools=tools)
        turns += 1
        if reply is None:
          ended = "call failed"
          break
        if reply.text or reply.calls:
          messages.append(reply.message())
        if not reply.calls:
          ended = "answer" if base_agent.visible(reply.text) else "empty reply"
          break
        for call in reply.calls.values():
          args = base_agent.parse_arguments(call)
          result = (
              await self.audit_tool(found, call["name"], args, deadline)
              if isinstance(args, dict) else args
          )
          messages.append(
              {"role": "tool", "tool_call_id": call["id"], "content": result}
          )
        if not math.isinf(seconds):
          left = max(0, int((deadline - time.monotonic()) // 60))
          messages[-1]["content"] += f"\n[{left} minutes left for the audit]"
    finally:
      self.prompt_tokens = main_tokens
    return found, {"turns": turns, "ended": ended}

  async def audit_tool(
      self,
      found: ledger_lib.Ledger,
      name: str,
      args: dict[str, Any],
      deadline: float,
  ) -> str:
    """Runs one of the auditor's tool calls; returns its result text."""
    seconds = deadline - time.monotonic()
    limit = CHECK_TIMEOUT_SEC if math.isinf(seconds) else max(5, int(seconds))
    try:
      if name in ("audit_add", "audit_update"):
        await self.session.log(f"audit {name} {json.dumps(args)[:400]}")
        if name == "audit_add":
          item = found.add(
              args.get("text", ""), "hard",
              audit.source(args.get("source", ""), args.get("quote", "")),
              str(args.get("check") or ""),
          )
          item.category = audit.category(args.get("category"))
        else:
          item = found.update(
              args.get("id", ""), text=args.get("text"), check=args.get("check")
          )
          if audit.category(args.get("category")):
            item.category = audit.category(args.get("category"))
        if not item.check.strip():
          return f"{item.id} has no check; add one with audit_update"
        await ledger_lib.run_checks(
            self.session, found, [item.id],
            timeout_sec=min(CHECK_TIMEOUT_SEC, limit),
        )
        return f"{item.id}: {item.status}" + (
            f" ({item.detail[:800]})" if item.detail else ""
        )
      if name == "bash":
        await self.session.log(f"audit bash {json.dumps(args)[:400]}")
        timeout = taskbridge.positive_int(args.get("timeout_sec"), 120, limit)
        return base_agent.clip(
            await self.bash(str(args.get("command", "")), timeout)
        )
      if name in audit.SHARED:
        return await self.run_tool(name, args)
      return f"error: there is no tool named {name}"
    except ledger_lib.LedgerError as exc:
      return f"error: {exc}"
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (TypeError, ValueError, KeyError) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  async def size_budget(self, candidates: list) -> None:
    """Raises the token budget to the long one for a large task: at least
    LONG_FILES reference files in the index or LONG_DELIVERABLES
    deliverables."""
    if not self.token_budget or self.token_budget_long <= self.token_budget:
      return
    files = int(self.index_info.get("files", 0) or 0) + int(
        self.index_info.get("more_files", 0) or 0)
    found = sum(1 for c in candidates if c.is_deliverable)
    long_task = files >= LONG_FILES or found >= LONG_DELIVERABLES
    if long_task:
      self.token_budget = self.token_budget_long
    await self.session.log("harness: budget " + json.dumps({
        "files": files, "deliverables": found, "long": long_task,
        "tokens": self.token_budget}))

  # Context: the file index and the notes ------------------------------------

  def index_seconds(self) -> float:
    if not self.total:
      return INDEX_SEC
    return min(INDEX_SEC, max(20.0, 0.03 * self.total))

  async def build_index(self) -> str:
    """Indexes the task's folders once; returns the system prompt's section.

    The working directory, folders world tasks use and every absolute path in
    the instruction (a file stands for its folder) are the candidate roots;
    textract.py keeps the ones that exist, each once. Without python3 in the
    container, a shell listing stands in and search falls back to grep.
    """
    candidates = self.task_roots()
    seconds = self.index_seconds()
    started = time.monotonic()
    try:
      if self.has_python:
        info = await self.python_index(candidates, seconds)
      else:
        info = await self.shell_index(candidates, seconds)
    except taskbridge.TaskError as exc:
      info = {"error": str(exc)[:300]}
    info["seconds"] = round(time.monotonic() - started, 1)
    listing = info.pop("listing", [])
    self.index_info = info
    await self.session.log("harness: index " + json.dumps(
        {k: v for k, v in info.items() if k != "roots"}
    ))
    if not info.get("files"):
      return ""
    self.index_roots = list(info.get("roots") or [])
    self.tools += INDEX_TOOLS
    more = info.get("files", 0) - len(listing) + info.get("more_files", 0)
    return FILES_PROMPT.format(
        roots=", ".join(self.index_roots) or self.session.workdir,
        count=info.get("files", 0) + info.get("more_files", 0),
        size=_human(info.get("bytes", 0)),
        coverage=f"{info.get('indexed', 0)} with text it could extract"
        if self.has_python else
        "searchable as plain text only, since the container has no python3",
        more=(f" The first {len(listing)} are listed below." if more > 0
              else "")
        + (f" {info['images']} of them are images, listed with their pixel"
           " size." if info.get("images") else ""),
        manifest=f"{self.index_dir}/manifest.tsv"
        if self.has_python else "not kept (no python3 in the container)",
        listing="\n".join(f"- {row}" for row in listing),
    )

  async def python_index(
      self, candidates: list[str], seconds: float
  ) -> dict[str, Any]:
    script = await self.ensure_textract()
    command = (
        f"python3 {shlex.quote(script)} index --out"
        f" {shlex.quote(self.index_dir)} --list {INDEX_LIST} --deadline"
        f" {max(5, round(seconds) - 5)} -- "
        + " ".join(shlex.quote(c) for c in candidates)
    )
    result = await self.session.exec(command, round(seconds) + 10)
    for line in reversed((result.get("output") or "").splitlines()):
      try:
        info = json.loads(line)
      except ValueError:
        continue
      if isinstance(info, dict) and "files" in info:
        info["mode"] = "python"
        return info
    return {"error": "the index did not finish", "mode": "python"}

  async def shell_index(
      self, candidates: list[str], seconds: float
  ) -> dict[str, Any]:
    """Lists the files with find when the container has no python3."""
    quoted = " ".join(shlex.quote(c) for c in candidates)
    command = (
        f"for c in {quoted}; do [ -d \"$c\" ] && echo \"R $c\"; done;"
        f" for c in {quoted}; do [ -d \"$c\" ] && find \"$c\" -type f"
        " ! -path '*/.*' 2>/dev/null; done | head -n 2000 | while IFS= read"
        ' -r f; do printf "F %s\\t%s\\n" "$(wc -c < "$f" | tr -d " ")"'
        ' "$f"; done'
    )
    result = await self.session.exec(command, int(seconds) + 10)
    roots, files = [], []
    for line in (result.get("output") or "").splitlines():
      if line.startswith("R "):
        roots.append(line[2:])
      elif line.startswith("F ") and "\t" in line:
        size, path = line[2:].split("\t", 1)
        files.append((int(size) if size.isdigit() else 0, path))
    roots = [r for r in roots if not any(
        r != o and r.startswith(o.rstrip("/") + "/") for o in roots)]
    return {
        "mode": "shell",
        "roots": list(dict.fromkeys(roots)),
        "files": len(files),
        "indexed": 0,
        "bytes": sum(size for size, _ in files),
        "listing": [f"{p} ({_human(size)})" for size, p in files[:INDEX_LIST]],
    }

  def notes_allowed(self) -> bool:
    """The notes file must lie outside every folder the task may grade."""
    path = self.notes_path
    graded = [self.session.workdir, *EXTRA_ROOTS, "/app/output"]
    return path.startswith("/") and not any(
        path == g or path.startswith(g.rstrip("/") + "/") for g in graded
    )

  async def notes_text(self, limit: int = 6000) -> str:
    """The end of the model's notes file, or "" without notes."""
    if not (self.use_notes and self.notes_written):
      return ""
    try:
      data = await self.session.read_file(self.notes_path)
    except taskbridge.TaskError:
      return ""
    text = data.decode("utf-8", "replace")
    return text if len(text) <= limit else "[...]\n" + text[-limit:]

  async def tool_notes(self, action: str = "show", text: str = "") -> str:
    if action == "show":
      return await self.notes_text(limit=base_agent.TOOL_RESULT_CHARS) or (
          "(no notes yet)"
      )
    if action != "add":
      return "error: action is add or show"
    text = str(text or "").strip()
    if not text:
      return "error: give the text to add"
    minutes = int((time.monotonic() - self.started) // 60)
    entry = f"- [{minutes} min] {text}\n"
    if not self.notes_written:
      entry = "# Working notes\n\n" + entry
    size = await self.session.write_file(self.notes_path, entry, append=True)
    self.notes_written = True
    return f"noted ({size} bytes of notes in {self.notes_path})"

  async def tool_doc_search(
      self, query: str, k: int = 8, path: str = ""
  ) -> str:
    query = " ".join(str(query or "").split())
    if not query:
      return "error: give a few words to search for"
    k = max(1, min(int(k or 8), 20))
    if not self.has_python:
      return await self.grep_search(query, k, path)
    script = await self.ensure_textract()
    result = await self.session.exec(
        f"python3 {shlex.quote(script)} search --index"
        f" {shlex.quote(self.index_dir)} --k {k} --path {shlex.quote(path)} -- "
        + " ".join(shlex.quote(w) for w in query.split()),
        60,
    )
    hits = []
    for line in (result.get("output") or "").splitlines():
      try:
        hit = json.loads(line)
      except ValueError:
        continue
      if isinstance(hit, dict) and "path" in hit:
        hits.append(hit)
    if not hits:
      output = (result.get("output") or "").strip()
      return f"no passage matches {query!r}" + (
          f" ({output[-300:]})" if output and result.get("exit_code") else ""
      )
    rows = [f"{len(hits)} passages for {query!r}:"]
    for n, hit in enumerate(hits, 1):
      where = f" [{hit['part']}]" if hit.get("part") else ""
      first, last = hit.get("lines") or [0, 0]
      rows.append(
          f"{n}. {hit['path']}{where} lines {first}-{last} (score"
          f" {hit.get('score')}):\n{hit.get('snippet', '')}"
      )
    return "\n\n".join(rows)

  async def grep_search(self, query: str, k: int, path: str) -> str:
    """Line search with grep, for containers without python3."""
    words = [w for w in query.lower().split() if len(w) > 1][:8]
    pattern = "|".join(
        "".join(ch if ch.isalnum() else "." for ch in w) for w in words
    )
    roots = [r for r in self.index_roots if path in r] or self.index_roots
    result = await self.session.exec(
        f"grep -rniIE -m 20 {shlex.quote(pattern)} "
        + " ".join(shlex.quote(r) for r in roots)
        + " 2>/dev/null | head -n 2000",
        60,
    )
    scored = []
    for line in (result.get("output") or "").splitlines():
      if path and path not in line.split(":", 1)[0]:
        continue
      low = line.lower()
      scored.append((-sum(w in low for w in words), line[:500]))
    scored.sort()
    if not scored:
      return f"no line matches {query!r}"
    return "\n".join(line for _, line in scored[:k * 3])

  async def tool_doc_read(
      self,
      path: str,
      part: str = "",
      start_line: int = 1,
      max_lines: int = 200,
  ) -> str:
    start = taskbridge.positive_int(start_line, 1)
    lines = taskbridge.positive_int(max_lines, 200, 2000)
    if not self.has_python:
      result = await self.session.exec(
          f"sed -n '{start},{start + lines - 1}p' {shlex.quote(self.path(path))}",
          60,
      )
      return result.get("output") or "(no text)"
    script = await self.ensure_textract()
    result = await self.session.exec(
        f"python3 {shlex.quote(script)} read --index"
        f" {shlex.quote(self.index_dir)} --path {shlex.quote(str(path))}"
        f" --part {shlex.quote(str(part or ''))} --start {start} --lines"
        f" {lines}",
        60,
    )
    try:
      got = json.loads((result.get("output") or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
      return f"error: could not read {path} ({(result.get('output') or '')[-300:]})"
    if "error" in got:
      return f"error: {got['error']}"
    head = (
        f"{got['path']} lines {got['start']}-{got['end']} of"
        f" {got['total_lines']}"
    )
    if got.get("parts"):
      head += f"; parts: {', '.join(got['parts'][:40])}"
      if len(got["parts"]) > 40:
        head += f" and {len(got['parts']) - 40} more"
    return f"{head}\n{got.get('text') or '(empty)'}"

  async def read_file(self, path: str) -> str:
    """Reads a file; for a binary one the harness indexed, points to doc_read."""
    text = await super().read_file(path)
    if (
        self.index_info.get("indexed")
        and self.has_python
        and " is a binary file (" in text[:300]
    ):
      found = await self.tool_doc_read(path, max_lines=1)
      if not found.startswith("error"):
        text += (
            "\nThe harness extracted its text: read a page or sheet with"
            f" doc_read path={self.path(path)} part=..., or search it with"
            " doc_search."
        )
    return text

  async def maybe_optimize(self) -> str | None:
    """Starts an optimization round when the work is feasible and time allows.

    Returns:
      The note that opens the round, or None (no round).
    """
    if not (self.use_optimize and self.use_ledger) or self.opt_stopped:
      return None
    if self.opt_round >= self.opt_rounds:
      return None
    objectives = self.ledger.objectives()
    if not objectives:
      if not self.opt_noted and any(
          c.kind == "objective" for c in self.ledger.items.values()
      ):
        self.opt_noted = True
        await self.session.log(
            "harness: optimize skipped: no objective has a measured value"
        )
      return None
    await self.tracker.refresh(self.session)
    await self.run_all_checks()
    problems, _ = self.tracker.problems()
    if problems or self.ledger.blocking():
      return None
    if self.use_budget and (
        self.finalizing or self.progress()[0] >= self.finalize_at
    ):
      self.opt_stopped = True
      await self.session.log("harness: optimize skipped: finalizing")
      return None
    budget = self.round_budget(self.opt_share)
    if budget is None:
      self.opt_stopped = True
      await self.session.log("harness: optimize skipped: too little time")
      return None
    if await self.start_round("optimize", budget, objectives) is None:
      self.opt_stopped = True
      return None
    last = ""
    if self.rounds_log and self.rounds_log[-1]["kind"] == "optimize":
      last = f" The last round was kept ({self.rounds_log[-1]['reason']})."
    rows = []
    for cid, value in objectives.items():
      item = self.ledger.items[cid]
      goal = "minimize" if item.sense == "min" else "maximize"
      rows.append(f"- {cid} ({goal}): now {value:g}. {item.text}")
    minutes = "unlimited" if math.isinf(budget) else max(1, int(budget // 60))
    return OPT_PROMPT.format(
        n=self.opt_round + 1,
        total=self.opt_rounds,
        last=last,
        objectives="\n".join(rows),
        minutes=minutes,
    )

  async def final_text(self, text: str) -> str:
    """Returns `text` with the list of deliverable files that exist."""
    text = text or self.session.final_message
    try:
      await self.restore_lastgood()
    except taskbridge.TaskError as exc:
      await self.session.log(f"harness: restore failed: {exc}"[:300])
    statuses = {}
    if self.tracker.items:
      try:
        statuses = await self.fresh_statuses()
      except (taskbridge.TaskError, KeyError, ValueError):
        statuses = {}
    await self.session.log("harness: summary " + json.dumps(self.summary()))
    if not FILE_LIST or not statuses:
      return text
    same = {item.path for item in self.tracker.unchanged()}
    rows = [
        f"- {p} ({st.size} bytes"
        + (", unchanged since the start" if p in same else "") + ")"
        for p, st in statuses.items()
        if st.exists and not st.is_dir
    ]
    if not rows:
      return text
    final = f"{text}\n\nDeliverable files:\n" + "\n".join(rows)
    self.session.final_message = final
    return final

  # The gate ----------------------------------------------------------------

  def gate_reserve(self) -> float:
    total = self.total or 0
    return max(MIN_GATE_SEC, GATE_SHARE * total)

  async def gate_persists(self) -> bool:
    """Whether the gate keeps refusing past its usual rounds.

    It does while a deliverable is missing, unreadable to its grader's reader
    or still byte-identical to the shipped file, the extra rounds are not used up, and enough time is left
    to write it: finishing then scores nothing anyway.
    """
    if self.gate_rounds >= MAX_GATE_ROUNDS_MISSING:
      return False
    left = self.session.time_left()
    if left is not None and self.total and left < GATE_MISSING_TIME_SHARE * self.total:
      return False
    await self.tracker.refresh(self.session)
    missing, _ = self.tracker.problems()
    missing += await self.ifc_problems() + await self.format_problems()
    return bool(missing or self.tracker.unchanged(open_only=True))

  def time_for_gate(self) -> bool:
    left = self.session.time_left()
    return left is None or left - self.finish_margin >= self.gate_reserve()

  async def gate(self) -> tuple[bool, str]:
    """Checks deliverables and ledger before the model may finish.

    Returns:
      (True, "") when the answer is accepted, else (False, the note listing
      what to fix). The answer is also accepted when the gate is off, its
      rounds are used up, or too little time is left to fix anything.
    """
    if not self.use_gate:
      return True, ""
    if (self.gate_rounds >= MAX_GATE_ROUNDS
        and not await self.gate_persists()) or not self.time_for_gate():
      await self.session.log(
          f"harness: gate skipped (round {self.gate_rounds}, time"
          f" {self.session.time_left()})"
      )
      return True, ""
    await self.tracker.refresh(self.session)
    missing, warnings = self.tracker.problems()
    missing += await self.ifc_problems() + await self.format_problems()
    added = await self.add_fresh_entries() if self.use_fresh else []
    await self.run_all_checks(force=bool(added))
    hard = self.ledger.blocking() if self.use_ledger else []
    put_back = await self.guard_gate(bool(missing or hard))
    if put_back:
      await self.tracker.refresh(self.session)
      missing, warnings = self.tracker.problems()
      missing += await self.ifc_problems() + await self.format_problems()
      await self.run_all_checks(force=True)
      hard = self.ledger.blocking() if self.use_ledger else []
    empty = (
        self.use_ledger
        and not self.ledger.items
        and not self.ledger_nudged
        and len(self.session.instruction) >= LEDGER_MIN_CHARS
    )
    unchanged = [i.path for i in self.tracker.unchanged(open_only=True)]
    self.history.append({
        "round": self.gate_rounds + 1,
        "left": self.session.time_left(),
        "deliverables": missing,
        "unchanged": unchanged,
        "hard": [f"{c.id}:{c.status}" for c in hard],
        "empty_ledger": empty,
    })
    if put_back:
      self.history[-1]["put_back"] = list(put_back)
    await self.session.log("harness: gate " + json.dumps(self.history[-1]))
    drops = "\n".join(f"- {d}" for d in put_back.values())
    if not missing and not hard and not empty:
      await self.save_lastgood()
      if put_back:
        self.guard_flag = GUARD_NOTE.format(why="failed a hard check",
                                            drops=drops)
      return True, ""
    self.gate_rounds += 1
    parts = [GATE_INTRO]
    if missing:
      parts.append("Deliverables:\n" + "\n".join(f"- {m}" for m in missing))
    if unchanged:
      parts.append(UNCHANGED_NOTE)
    if hard:
      parts.append(
          "Hard constraints that do not pass:\n"
          + "\n".join(
              f"- {c.id} [{c.status}] {c.text}"
              + (" (from an independent audit; it stays fixed)"
                 if c.origin == "audit" else "")
              + (f"\n    {c.detail[:1200 if is_fresh(c) else 400]}"
                 if c.detail else "")
              + ("" if c.check.strip() else "\n    no check yet")
              for c in hard
          )
      )
    if empty:
      self.ledger_nudged = True
      parts.append(EMPTY_LEDGER)
    if put_back:
      parts.append(GUARD_NOTE.format(why="fails the checks above",
                                     drops=drops))
    if self.guard_flag:
      parts.append(self.guard_flag)
      self.guard_flag = ""
    if warnings:
      parts.append("Notes:\n" + "\n".join(f"- {w}" for w in warnings))
    parts.append(GATE_OUTRO)
    return False, "\n\n".join(parts)

  async def measure(self) -> dict[str, dict[str, float]]:
    """The completeness measures of the deliverables that are files.

    Folders are not measured; on a bridge error the result is empty, which
    the guard treats as no information.
    """
    last = self.tracker.last
    paths = [p for p in self.tracker.items
             if not (p in last and last[p].is_dir)]
    if not paths:
      return {}
    try:
      result = await self.session.exec(completeness.measure_command(paths), 120)
    except taskbridge.TaskError as exc:
      await self.session.log(f"harness: measure failed: {exc}"[:300])
      return {}
    if result.get("timed_out"):
      return {}
    return completeness.parse(result.get("output") or "", paths)

  async def guard_gate(self, failing: bool) -> dict[str, str]:
    """The gate's degenerate-solution guard.

    Compares each deliverable with the fullest version seen at a gate. Where
    one is much less complete and `failing` (a hard entry fails or a
    deliverable has a problem), the fuller copy is put back, once per copy:
    if the model makes it much less complete again, that version stays.
    Where the less complete version stays, the model hears of it. A version
    more complete than the fullest one so far becomes the new copy.

    Short instructions (smoke tasks, one-line requests) get no copies.

    Returns:
      The drops whose fuller copy was put back, by path.
    """
    if not self.use_guard or len(self.session.instruction) < LEDGER_MIN_CHARS:
      return {}
    now = await self.measure()
    best = {p: m for p, (m, _) in self.fullest.items()}
    dropped = completeness.drops(best, now, self.guard_drop)
    put_back: dict[str, str] = {}
    kept: dict[str, str] = {}
    for path, line in dropped.items():
      if not failing or path in self.put_back:
        kept[path] = line
        continue
      ok, bad = await rounds.restore(self.session, self.fullest[path][1])
      self.put_back.add(path)
      self.guard_log.append({"gate": self.gate_rounds + 1, "path": path,
                             "drop": line, "put_back": ok,
                             **({"problems": bad[:5]} if bad else {})})
      if ok:
        put_back[path] = line
    fresh = [line for line in kept.values() if line not in self.flagged]
    if fresh:
      self.flagged.update(fresh)
      self.guard_log.append({"gate": self.gate_rounds + 1, "kept": True,
                             "drops": fresh})
      self.guard_flag = GUARD_FLAG.format(
          drops="\n".join(f"- {d}" for d in fresh)
      )
    for path, values in now.items():
      if path in dropped or not values:
        continue
      if path in self.fullest and completeness.size(
          path, values) <= completeness.size(path, self.fullest[path][0]):
        continue
      slot = list(self.tracker.items).index(path)
      snap = await rounds.take(
          self.session, [path], f"{self.harness_dir}/fullest/{slot}"
      )
      if snap.ok:
        self.fullest[path] = (values, snap)
        self.put_back.discard(path)
    if put_back:
      await self.session.log("harness: guard " + json.dumps(put_back)[:2000])
    return put_back

  async def checkpoint(self) -> str:
    """Returns the note for a checkpoint just reached, or "".

    With budgeting on, the checkpoints are PHASES of the budget (time or
    tokens) and the note gives the state of the work, or the finalize
    instruction from FINALIZE_AT on. With it off, the CHECKPOINTS shares of
    the time only name missing deliverables. Each checkpoint also keeps a copy
    of every valid deliverable.
    """
    marks = self.phases if self.use_budget else CHECKPOINTS
    if self.next_checkpoint >= len(marks):
      return ""
    used, share_time, share_tokens = self.progress()
    if not self.use_budget:
      used = share_time
    if used < marks[self.next_checkpoint]:
      return ""
    while (
        self.next_checkpoint < len(marks)
        and used >= marks[self.next_checkpoint]
    ):
      self.next_checkpoint += 1
    try:
      await self.tracker.refresh(self.session)
    except taskbridge.TaskError:
      return ""
    missing, _ = self.tracker.problems()
    await self.save_lastgood()
    if not self.use_budget:
      if not missing:
        return ""
      return (
          f"\n[harness: {used:.0%} of the time is used and these deliverables"
          " still need a first complete version: " + "; ".join(missing) + "]"
      )
    hard = [c.id for c in self.ledger.blocking()] if self.use_ledger else []
    detail = f"time {share_time:.0%}" + (
        f", tokens {share_tokens:.0%}"
        if self.token_budget or TOTAL_TOKENS else ""
    )
    entry = {"at": marks[self.next_checkpoint - 1], **self.budget_state(),
             "missing": len(missing), "hard_open": len(hard),
             "unchanged": len(self.tracker.unchanged(open_only=True))}
    if used >= self.finalize_at:
      self.finalizing = True
      entry["finalize"] = True
    self.checkpoint_log.append(entry)
    await self.session.log("harness: checkpoint " + json.dumps(entry))
    if self.finalizing:
      open_items = [*missing, *(f"{cid} does not pass" for cid in hard)]
      note = FINALIZE_NOTE.format(
          used=f"{used:.0%}",
          detail=detail,
          open=f" (open: {'; '.join(open_items)})" if open_items else "",
      )
      if REVIEW_AT_FINALIZE and not self.answer:
        # A run that spends its budget before its first answer never reaches
        # the gate's review, so the reviewer reads the deliverables here.
        note += await self.review_at_finalize()
      return note
    if missing or hard:
      state = "Still open: " + "; ".join(
          [*missing, *(f"{cid} does not pass" for cid in hard)]
      ) + "."
    else:
      state = "Every deliverable is in place and no hard constraint fails."
    return PROGRESS_NOTE.format(used=f"{used:.0%}", detail=detail, state=state)

  # Budget --------------------------------------------------------------------

  async def fresh_statuses(self) -> dict[str, deliverables.Status]:
    """The deliverables' state, read again if a tool ran since the last read."""
    if not self.tracker.items:
      return {}
    if self.tracker.refreshed_at < self.last_tool_at:
      return await self.tracker.refresh(self.session)
    return self.tracker.last

  def token_units(self) -> float:
    """Tokens used so far, weighted like their prices (input-equivalent)."""
    t = self.tokens
    return (
        max(0, t["input"] - t["cached"])
        + CACHED_WEIGHT * t["cached"]
        + OUTPUT_WEIGHT * t["output"]
    )

  def progress(self) -> tuple[float, float, float]:
    """Returns (budget used, time share used, token share used)."""
    share_time = 0.0
    if self.total:
      left = self.session.time_left()
      share_time = 1 - max(left or 0.0, 0.0) / self.total
    share_tokens = (
        self.token_units() / self.token_budget if self.token_budget else 0.0
    )
    if TOTAL_TOKENS:
      total = self.tokens["input"] + self.tokens["output"]
      share_tokens = max(share_tokens, total / TOTAL_TOKENS)
    return max(share_time, share_tokens), share_time, share_tokens

  def budget_state(self) -> dict[str, Any]:
    used, share_time, share_tokens = self.progress()
    return {
        "used": round(used, 3),
        "time": round(share_time, 3),
        "tokens": round(share_tokens, 3),
        "units": round(self.token_units()),
    }

  async def report(self, reply: base_agent.Reply) -> None:
    """Reports usage as the base agent does, and counts it for the budget."""
    usage = reply.usage
    if usage is not None:
      self.tokens["input"] += usage.prompt_tokens or 0
      self.tokens["output"] += usage.completion_tokens or 0
      self.tokens["cached"] += (
          getattr(
              getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
          )
          or 0
      )
    await super().report(reply)

  def valid(self, path: str, st: deliverables.Status | None) -> bool:
    """Whether a deliverable's file is a usable, non-placeholder file."""
    item = self.tracker.items.get(path)
    return bool(
        item is not None
        and st is not None
        and st.exists
        and not st.is_dir
        and st.size > 0
        and st.format_ok(item.kind) is not False
        and not (item.skeleton_digest and st.digest == item.skeleton_digest)
    )

  async def save_lastgood(self) -> None:
    """Copies each valid deliverable that changed since its last copy."""
    if not self.use_lastgood:
      return
    todo = []
    for n, path in enumerate(self.tracker.items):
      st = self.tracker.last.get(path)
      if (
          self.valid(path, st)
          and st.size <= LASTGOOD_MAX_BYTES
          and self.lastgood.get(path, ("",))[0] != st.digest
      ):
        todo.append((path, st.digest, f"{self.harness_dir}/lastgood/{n}"))
    if not todo:
      return
    q = shlex.quote
    command = "; ".join(
        f"mkdir -p {q(posix_dir(copy))} && cp -a {q(path)} {q(copy)}.tmp"
        f" && mv -f {q(copy)}.tmp {q(copy)} && echo OK {n}"
        for n, (path, _, copy) in enumerate(todo)
    )
    result = await self.session.exec(command, 120)
    done = {
        int(line.split()[1])
        for line in (result.get("output") or "").splitlines()
        if line.startswith("OK ") and line.split()[1].isdigit()
    }
    for n, (path, digest, copy) in enumerate(todo):
      if n in done:
        self.lastgood[path] = (digest, copy)

  async def restore_lastgood(self) -> list[str]:
    """Puts back the last valid copy of every deliverable that is not valid.

    Returns:
      The restored paths.
    """
    if not (self.use_lastgood and self.lastgood):
      return []
    statuses = await self.fresh_statuses()
    bad = [
        p for p in self.lastgood
        if p in self.tracker.items and not self.valid(p, statuses.get(p))
    ]
    if not bad:
      return []
    q = shlex.quote
    command = "; ".join(
        f"rm -rf {q(p)}; mkdir -p {q(posix_dir(p))} && cp -a"
        f" {q(self.lastgood[p][1])} {q(p)}"
        for p in bad
    )
    await self.session.exec(command, 120)
    statuses = await self.tracker.refresh(self.session)
    back = [p for p in bad if self.valid(p, statuses.get(p))]
    self.restored += back
    await self.session.log(
        "harness: restore " + json.dumps({"restored": len(back),
                                          "failed": len(bad) - len(back)})
    )
    return back

  def summary(self) -> dict[str, Any]:
    """Returns the run's harness statistics for the log."""
    blocking, _ = self.tracker.problems()
    return {
        "deliverables": len(self.tracker.items),
        "deliverable_problems": blocking,
        "removed": self.tracker.removed,
        "unchanged": [i.path for i in self.tracker.unchanged(open_only=True)],
        "kept_as_shipped": {
            i.path: i.keep_reason[:200]
            for i in self.tracker.items.values() if i.keep_reason
        },
        "images_shown": self.images_shown,
        "ifc_clash": {
            "calls": len(self.ifc_calls),
            "seconds": round(sum(c.get("total_seconds", 0.0)
                                 for c in self.ifc_calls), 1),
        },
        "fresh_run": {
            "scripts": list(self.fresh_plans),
            "calls": len(self.fresh_calls),
            "seconds": round(sum(c.get("total_seconds", 0.0)
                                 for c in self.fresh_calls), 1),
        },
        "ledger": self.ledger.counts(),
        "gate_rounds": self.gate_rounds,
        "gate": self.history,
        "rounds": self.rounds_log,
        "review": self.review_log,
        "audits": self.audit_log,
        "guard": self.guard_log,
        "index": {k: v for k, v in self.index_info.items() if k != "roots"},
        "notes": self.notes_written,
        "budget": {
            **self.budget_state(),
            "token_counts": self.tokens,
            "finalized": self.finalizing,
            "stopped_by": self.stopped_by,
            "checkpoints": self.checkpoint_log,
            "restored": len(self.restored),
        },
    }

  # Tools -------------------------------------------------------------------

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    if name == "bash" and isinstance(args, dict):
      routed = shell_tool_call(str(args.get("command") or ""), self.tools)
      if routed is not None:
        tool, tool_args = routed
        await self.session.log(
            f"harness: shell call routed to {tool} {json.dumps(tool_args)[:300]}")
        return SHELL_TOOL_NOTE.format(tool=tool) + await self.run_tool(
            tool, tool_args)
    handler = {
        "deliverables": self.tool_deliverables,
        "ledger_add": self.tool_ledger_add,
        "ledger_update": self.tool_ledger_update,
        "ledger_check": self.tool_ledger_check,
        "ledger_show": self.tool_ledger_show,
        "doc_search": self.tool_doc_search,
        "doc_read": self.tool_doc_read,
        "notes": self.tool_notes,
        "view_image": self.tool_view_image,
        "ifc_clash": self.tool_ifc_clash,
    }.get(name)
    if (
        handler is None
        or (name.startswith("ledger") and not self.use_ledger)
        or (name.startswith("doc_") and not self.index_info.get("files"))
        or (name == "notes" and not self.use_notes)
        or (name == "view_image" and not self.use_vision)
        or (name == "ifc_clash" and not self.use_ifc)
    ):
      return await super().run_tool(name, args)
    if name != "ifc_clash":  # it logs one line of its own per call
      await self.session.log(f"{name} {json.dumps(args)[:400]}")
    try:
      return base_agent.clip(await handler(**args))
    except ledger_lib.LedgerError as exc:
      return f"error: {exc}"
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (TypeError, ValueError, KeyError) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  async def tool_deliverables(
      self, action: str = "status", path: str = "", reason: str = ""
  ) -> str:
    if action == "add":
      if not path:
        return "error: give the path of the file to add"
      resolved = deliverables.resolve(path, self.session.workdir)
      added = self.tracker.add(resolved, deliverables.kind_of(resolved), "model")
      if not added:
        return f"{resolved} is already listed"
    elif action == "remove":
      resolved = deliverables.resolve(path, self.session.workdir)
      if not str(reason).strip():
        return "error: give the reason this path is not a deliverable"
      if resolved in self.tracker.items and len(self.tracker.items) == 1:
        return (f"error: {resolved} is the last deliverable left. Finishing"
                " without any output file scores zero, while a partial or"
                " approximate file can still earn points, so write your best"
                " attempt at it with what you can read. If a different file"
                " is the real deliverable, add it first.")
      if not self.tracker.remove(resolved, str(reason)):
        return f"error: {resolved} is not in the list"
      await self.session.log(f"harness: removed {resolved}: {reason}")
    elif action == "keep":
      resolved = deliverables.resolve(path, self.session.workdir)
      if not str(reason).strip():
        return "error: give the reason this file should stay as shipped"
      item = self.tracker.items.get(resolved)
      if item is None:
        return f"error: {resolved} is not in the list"
      if not item.existed:
        return f"error: {resolved} did not come with the task; write it"
      self.tracker.keep(resolved, str(reason).strip())
      await self.session.log(f"harness: kept as shipped {resolved}: {reason}")
    elif action != "status":
      return "error: action is status, add, remove or keep"
    await self.tracker.refresh(self.session)
    blocking, warnings = self.tracker.problems()
    out = self.tracker.table()
    if blocking:
      out += "\nStill open:\n" + "\n".join(f"- {b}" for b in blocking)
    if warnings:
      out += "\nNotes:\n" + "\n".join(f"- {w}" for w in warnings)
    return out

  async def tool_ledger_add(
      self,
      text: str,
      kind: str = "hard",
      source: str = "",
      check: str = "",
      sense: str = "",
  ) -> str:
    item = self.ledger.add(text, kind, source, check, sense)
    tail = ""
    if item.check.strip():
      await self.run_ledger(self.ledger, [item.id])
      tail = f"; check {item.status}" + (
          f": {item.detail[:500]}" if item.detail else ""
      )
    elif item.kind == "hard":
      tail = "; add a check with ledger_update"
    return f"recorded {item.id} ({item.kind}){tail}"

  async def tool_ledger_update(self, id: str, **fields: Any) -> str:  # pylint: disable=redefined-builtin
    allowed = {"text", "kind", "source", "check", "waive_reason", "sense"}
    unknown = set(fields) - allowed
    if unknown:
      return f"error: unknown field(s) {', '.join(sorted(unknown))}"
    item = self.ledger.update(id, **fields)
    if fields.get("check") is not None and item.check.strip():
      await self.run_ledger(self.ledger, [item.id])
    return f"{item.id}: {item.status}" + (
        f" ({item.detail[:500]})" if item.detail else ""
    )

  async def tool_ledger_check(self, ids: list[str] | None = None) -> str:
    ran = await self.run_ledger(self.ledger, ids or None)
    if not ids:
      self.verified_at = self.tool_count
    unchecked = [
        c.id for c in self.ledger.items.values()
        if c.kind == "hard" and not c.check.strip() and c.status != "waived"
    ]
    out = f"ran {len(ran)} check(s)\n" + self.ledger.table(detail_chars=600)
    if unchecked:
      out += "\nHard constraints without a check: " + ", ".join(unchecked)
    return out

  async def tool_ledger_show(self) -> str:
    return self.ledger.table(detail_chars=600)

  # Images ------------------------------------------------------------------

  async def read_bytes(
      self, path: str, limit: int = IMAGE_MAX_BYTES, what: str = "view"
  ) -> bytes:
    """Reads a file through the bridge, in parts if it is over one read."""
    try:
      return await self.session.read_file(path)
    except taskbridge.TaskError as exc:
      if "read it in parts" not in str(exc):
        raise
    q = shlex.quote
    part = f"{self.harness_dir}/view/part"
    data = bytearray()
    for n in range(limit // IMAGE_PART_BYTES + 1):
      if len(data) >= limit:
        raise taskbridge.TaskError(
            f"{path} is over {limit >> 20} MB, too large to {what}"
        )
      await self.session.exec(
          f"mkdir -p {q(posix_dir(part))} && dd if={q(path)} of={q(part)}"
          f" bs={IMAGE_PART_BYTES} skip={n} count=1 2>/dev/null",
          120,
      )
      chunk = await self.session.read_file(part)
      data += chunk
      if len(chunk) < IMAGE_PART_BYTES:
        break
    await self.session.exec(f"rm -f {q(part)}", 30)
    return bytes(data)

  async def pdf_page(self, path: str, page: int) -> bytes | str:
    """Renders one PDF page to PNG in the container; returns bytes or an error."""
    out = f"{self.harness_dir}/view/page.png"
    result = await self.session.exec(
        RENDER_PDF.format(
            path=shlex.quote(path), out=shlex.quote(out), page=page, dpi=PDF_DPI
        ),
        180,
    )
    output = (result.get("output") or "").strip()
    if "NOFILE" in output:
      return f"error: {path}: no such file"
    if "NORENDERER" in output:
      return (
          "error: the container has no PDF renderer (pdftoppm, PyMuPDF,"
          " mutool, Ghostscript or ImageMagick), so this page cannot be"
          " shown. Read its text with doc_read or with the container's"
          " tools."
      )
    if "RENDERED" not in output:
      return f"error: could not render page {page} of {path}: {output[-300:]}"
    return await self.read_bytes(out)

  async def tool_view_image(
      self,
      path: str,
      x0: int | None = None,
      y0: int | None = None,
      x1: int | None = None,
      y1: int | None = None,
      max_side: int | None = None,
      page: int | None = None,
  ) -> str:
    """Queues an image for the model; returns the text of the tool result."""
    resolved = self.path(str(path))
    name = resolved.rsplit("/", 1)[-1]
    if deliverables.kind_of(resolved) == "pdf":
      number = taskbridge.positive_int(page, 1)
      data = await self.pdf_page(resolved, number)
      if isinstance(data, str):
        return data
      name += f" page {number} (rendered at {PDF_DPI} dpi)"
    else:
      data = await self.read_bytes(resolved)
    side = taskbridge.positive_int(
        max_side, self.image_max_side, self.image_max_side
    )
    try:
      view = await asyncio.to_thread(
          vision.render, data, side, (x0, y0, x1, y1)
      )
    except ValueError as exc:
      return f"error: {path}: {exc}"
    text = view.describe(name)
    self.pending_images.append(
        vision.message(view, f"[harness: the image you asked for] {text}")
    )
    self.images_shown += 1
    return f"{text} The image is in the next message."

  # IFC clash checks ----------------------------------------------------------

  async def ifc_start_prints(self) -> dict[str, set[str]]:
    """Fingerprints of the IFC files copied at the start, read once."""
    if self.ifc_start is not None:
      return self.ifc_start
    merged: dict[str, set[str]] = {}
    for copy, original in self.ifc_start_files.items():
      try:
        local = await self.ifc_local(copy)
        try:
          prints = await asyncio.to_thread(clash.file_fingerprints, local)
        finally:
          os.remove(local)
      except (taskbridge.TaskError, clash.ClashError) as exc:
        await self.session.log(
            f"harness: ifc start file {original} not read: {exc}"[:400]
        )
        continue
      for guid, found in prints.items():
        merged.setdefault(guid, set()).update(found)
    self.ifc_start = merged
    return merged

  async def ifc_local(self, path: str) -> str:
    """Copies a container file to a local temporary file; returns its path."""
    data = await self.read_bytes(path, IFC_MAX_BYTES, "check")
    handle, local = tempfile.mkstemp(prefix="ifc_clash_", suffix=".ifc")
    with os.fdopen(handle, "wb") as fh:
      fh.write(data)
    return local

  async def ifc_run(
      self, path: str, seconds: float | None = None, by: str = "model",
      **options: Any,
  ) -> clash.Result:
    """Runs one clash check of the container file `path`, and logs it.

    Raises:
      clash.ClashError: For a file that cannot be read or too little time.
      taskbridge.TaskError: If the bridge cannot read the file.
    """
    async with self.ifc_lock:
      started = time.monotonic()
      resolved = self.path(str(path))
      entry: dict[str, Any] = {"by": by, "path": resolved, **{
          k: v for k, v in options.items() if v is not None}}
      try:
        limit = float(seconds or self.ifc_clash_sec)
        left = self.session.time_left()
        if left is not None:
          limit = min(limit, left - self.finish_margin - IFC_MIN_SEC)
        if limit < IFC_MIN_SEC:
          raise clash.ClashError("too little time is left for a clash check")
        start = await self.ifc_start_prints()
        local = await self.ifc_local(resolved)
        try:
          spent = time.monotonic() - started
          result = await asyncio.to_thread(
              clash.check, local, shown_path=resolved,
              seconds=max(IFC_MIN_SEC / 2, limit - spent), start=start,
              cache=self.ifc_cache, **options,
          )
        finally:
          os.remove(local)
        entry.update(result.record())
        return result
      except (clash.ClashError, taskbridge.TaskError) as exc:
        entry["error"] = str(exc)[:300]
        raise
      finally:
        entry["total_seconds"] = round(time.monotonic() - started, 2)
        self.ifc_calls.append(entry)
        await self.session.log("harness: ifc_clash " + json.dumps(entry))

  async def tool_ifc_clash(
      self,
      path: str,
      test: Any = "changed",
      against: Any = "all",
      clearance_mm: float = 0.0,
      touch_mm: float | None = None,
      include_connected: bool = True,
      include_spatial: bool = False,
      max_pairs: int = 20,
      time_limit_sec: float | None = None,
  ) -> str:
    try:
      result = await self.ifc_run(
          path, seconds=time_limit_sec, test=test, against=against,
          clearance_mm=float(clearance_mm or 0),
          touch_mm=self.ifc_touch_mm if touch_mm is None else float(touch_mm),
          include_connected=bool(include_connected),
          include_spatial=bool(include_spatial),
      )
    except clash.ClashError as exc:
      return f"error: {path}: {exc}"
    return result.report(taskbridge.positive_int(max_pairs, 20, 200))

  async def ifc_check(
      self, args: dict[str, Any], timeout_sec: int
  ) -> tuple[bool | None, str, dict[str, float]]:
    """Runs a ledger check `#ifc_clash {...}`.

    Passes with zero hard clashes from a complete run, fails with any hard
    clash, and is an error when the file cannot be checked or a clean run
    could not test every element and pair in time.
    """
    path = args.get("path")
    if not isinstance(path, str) or not path.strip():
      return None, '#ifc_clash needs "path", the IFC file to check', {}
    options = {
        k: args[k] for k in ("test", "against", "clearance_mm", "touch_mm",
                             "include_connected", "include_spatial")
        if k in args
    }
    options.setdefault("touch_mm", self.ifc_touch_mm)
    fresh = self.fresh_outputs.get(self.path(path)) if self.use_fresh else None
    try:
      result = await self.ifc_run(
          fresh or path, seconds=max(timeout_sec, self.ifc_clash_sec),
          by="check", **options,
      )
    except (clash.ClashError, taskbridge.TaskError, TypeError,
            ValueError) as exc:
      return None, f"the clash check could not run: {exc}", {}
    if not result.elements:
      return None, f"{result.path} has no element with geometry", {}
    detail = result.brief()
    if fresh:
      detail = (f"(tested the {path} the submitted script produced in a clean"
                f" run) {detail}")
    values = {
        "hard_clashes": result.hard,
        "overlaps": len(result.clashes),
        "clearance_breaches": len(result.clearance),
        "touching": result.touching,
        "connected": len(result.connected),
        "schema_violations": result.schema_violations,
    }
    if result.schema_violations > 0:
      return False, detail, values
    if result.hard == 0 and not result.complete:
      # a clean but partial run proves nothing; a later run reuses the
      # geometry built so far and gets further
      return None, detail, values
    return result.hard == 0, detail, values

  # Fresh runs of submitted scripts ------------------------------------------

  async def setup_fresh(self) -> str:
    """Registers the fresh-run checks; returns the system prompt's section."""
    self.ledger.runners[freshrun.DIRECTIVE] = self.fresh_check
    plans = await self.add_fresh_entries()
    if not plans:
      return ""
    wd = self.session.workdir
    lines = "\n".join(
        f"- {freshrun.rel(p.script, wd)} (run as `"
        + (p.command or freshrun.default_command(p.script, wd, p.cwd))
        + "`" + (f" from {p.cwd}" if p.cwd not in ("", ".") else "")
        + ") must produce "
        + ", ".join(freshrun.rel(e, wd) for e in p.expects)
        for p in plans
    )
    return FRESH_PROMPT.format(scripts=lines, seconds=f"{self.fresh_sec:g}")

  async def add_fresh_entries(self) -> list[freshrun.Plan]:
    """Adds a fresh-run check for each submitted script not yet covered.

    A script counts once: an entry the model later changes or waives is not
    added again.

    Returns:
      The new plans.
    """
    workdir = posixpath.normpath(self.session.workdir)
    if workdir == "/":
      return []
    plans = [
        p for p in freshrun.detect(
            self.session.instruction, list(self.tracker.items), workdir)
        if p.script not in self.fresh_plans
    ]
    for plan in plans:
      self.fresh_plans[plan.script] = plan
      self.ledger.add(plan.requirement(workdir), "hard", FRESH_SOURCE,
                      plan.check(), origin="harness").category = "format"
    if plans:
      await self.session.log("harness: fresh_run plans " + json.dumps([
          dataclasses.asdict(p) for p in plans])[:3000])
    return plans

  async def fresh_check(
      self, args: dict[str, Any], timeout_sec: int
  ) -> tuple[bool | None, str, dict[str, float]]:
    """Runs a ledger check `#fresh_run {"script": ..., "expects": [...]}`.

    Passes when the script, run in a clean copy of the working directory,
    exits with 0 and writes every expected output as a valid, non-empty file
    (an IFC file must open and pass the schema check). Fails otherwise, with
    the missing outputs and the end of the script's error output; is an error
    when the harness cannot make the copy or has too little time.
    """
    del timeout_sec  # a fresh run has its own limit
    script, expects = args.get("script"), args.get("expects")
    if not isinstance(script, str) or not script.strip():
      return None, '#fresh_run needs "script", the script to run', {}
    if isinstance(expects, str):
      expects = [expects]
    if (not isinstance(expects, list) or not expects
        or not all(isinstance(e, str) and e.strip() for e in expects)):
      return None, ('#fresh_run needs "expects", the list of files the script'
                    " must produce"), {}
    workdir = posixpath.normpath(self.session.workdir)
    if workdir == "/":
      return None, "the working directory is /, too broad to copy", {}
    script = posixpath.normpath(self.path(script.strip()))
    paths = list(dict.fromkeys(
        posixpath.normpath(self.path(e.strip())) for e in expects))
    inside = [p for p in paths if freshrun.under(p, workdir)]
    if not inside:
      return None, ("none of the expected outputs is under the working"
                    f" directory {workdir}, so a copy of it cannot show them"), {}
    plan = freshrun.Plan(script, inside, str(args.get("command") or ""),
                         str(args.get("cwd") or "."))
    seconds = self.fresh_sec
    if isinstance(args.get("time_limit_sec"), (int, float)):
      seconds = max(FRESH_MIN_SEC, min(seconds, float(args["time_limit_sec"])))
    left = self.session.time_left()
    if left is not None:
      seconds = min(seconds, left - self.finish_margin - 30)
    if seconds < FRESH_MIN_SEC:
      return None, "too little time is left for a fresh run of the script", {}
    slot = deliverables.sha256(script.encode())[:10]
    base = f"{self.harness_dir}/fresh/{slot}"
    async with self.fresh_lock:
      for p in plan.expects:
        self.fresh_outputs.pop(p, None)
      started = time.monotonic()
      entry: dict[str, Any] = {
          "script": script, "expects": [freshrun.rel(p, workdir)
                                        for p in plan.expects],
          "command": plan.command or freshrun.default_command(
              script, workdir, plan.cwd),
          "cwd": plan.cwd, "limit": round(seconds),
      }
      try:
        verdict = await self.fresh_run(plan, workdir, base, seconds, entry)
      except taskbridge.TaskError as exc:
        entry["error"] = str(exc)[:300]
        verdict = (None, f"the fresh run could not start: {exc}", {})
      entry["passed"] = verdict[0]
      entry["total_seconds"] = round(time.monotonic() - started, 2)
      self.fresh_calls.append(entry)
      await self.session.log("harness: fresh_run " + json.dumps(entry)[:3000])
    return verdict

  async def fresh_run(
      self, plan: freshrun.Plan, workdir: str, base: str, seconds: float,
      entry: dict[str, Any],
  ) -> tuple[bool | None, str, dict[str, float]]:
    """One fresh run of `plan`; fills the log `entry` and returns the verdict."""
    wd = workdir
    script_rel = freshrun.rel(plan.script, wd)
    command = freshrun.run_command(plan, wd, base, int(seconds),
                                   self.fresh_cap_kb)
    result = await self.session.exec(command, int(seconds) + FRESH_COPY_SEC)
    head = f"Fresh run of {script_rel} (`{entry['command']}`"
    head += f" from {plan.cwd})" if plan.cwd not in ("", ".") else ")"
    head += " in a clean copy of the task folder"
    if result.get("timed_out"):
      entry["timed_out"] = True
      try:
        await self.session.exec(f"rm -rf {shlex.quote(base)}/run.*", 60)
      except taskbridge.TaskError:
        pass
      return False, (f"{head}: it did not finish within {seconds:.0f} s; the"
                     " grader may stop it too, so make it faster"), {}
    res = freshrun.parse(result.get("output") or "")
    entry.update(rc=res.rc, run_seconds=res.seconds, copy_kb=res.copy_kb,
                 isolated=res.isolated,
                 outputs={o.rel: [o.state, o.size, o.real_size]
                          for o in res.outputs},
                 outside=res.outside)
    if res.error:
      entry["error"] = res.error[:300]
      return None, (f"{head}: the harness could not run it: {res.error}. If"
                    " this cannot change, waive this entry with ledger_update"
                    " and the reason."), {}
    if res.rc is None:
      tail = (result.get("output") or "").strip()[-600:] or "(no output)"
      return None, f"{head}: no result from the run: {tail}", {}
    problems: list[str] = []
    notes: list[str] = []
    if res.rc != 0:
      timed = " (stopped at the time limit)" if res.rc in (124, 137) else ""
      problems.append(f"the script exited with code {res.rc}{timed}")
    produced = 0
    for n, out in enumerate(res.outputs, 1):
      path = posixpath.join(wd, out.rel)
      kind = deliverables.kind_of(out.rel)
      if out.state == "M":
        problems.append(f"{out.rel}: the script wrote no file at this path")
        continue
      if out.state == "D":
        problems.append(f"{out.rel}: a folder, a file is expected")
        continue
      if out.size == 0:
        problems.append(f"{out.rel}: the script wrote an empty file")
        continue
      st = deliverables.Status(out.rel, exists=True, size=out.size,
                               magic=out.magic)
      if st.format_ok(kind) is False:
        problems.append(f"{out.rel}: not a valid .{kind} file")
        continue
      copy = f"{base}/out/{n}"
      if kind == "ifc":
        bad, note = await self.fresh_ifc_check(copy, path, out)
        if bad:
          problems.append(f"{out.rel}: {bad}")
          continue
        if note:
          notes.append(f"{out.rel}: {note}")
      elif out.real_size is not None and out.real_size != out.size:
        notes.append(f"{out.rel}: {out.size} bytes from the script,"
                     f" {out.real_size} bytes in your working copy")
      produced += 1
      self.fresh_outputs[path] = copy
    for r in res.outside:
      problems.append(
          f"{r}: the script wrote it in the real working directory, not in"
          " the folder it ran in (build paths from the working directory or"
          " the script's location, not absolute paths); the harness put your"
          " earlier file back")
    values = {"exit_code": res.rc, "produced": produced,
              "expected": len(plan.expects), "seconds": res.seconds}
    entry["problems"] = problems
    if not problems:
      detail = (f"{head}: exit code 0, every expected output produced and"
                " valid")
      if notes:
        detail += "; differences from your working copy: " + "; ".join(notes)
      return True, detail[:ledger_lib.DETAIL_CHARS], values
    detail = f"{head}: " + "; ".join(problems)
    detail = detail[:800]
    tail = res.stderr or res.stdout
    if tail:
      label = "stderr" if res.stderr else "stdout"
      room = max(200, ledger_lib.DETAIL_CHARS - len(detail) - 40)
      detail += f"\nThe script's {label} ends with:\n{tail[-room:]}"
    return False, detail[:ledger_lib.DETAIL_CHARS], values

  async def ifc_problems(self) -> list[str]:
    """Blocking problems of the IFC deliverables the model changed.

    A file that fails the schema check is rejected outright by a strict
    grader, and one whose elements carry no 3D body leaves a grader that
    measures geometry with nothing to measure, so the gate treats both like
    a missing deliverable. Results are kept per file content.
    """
    if not self.use_ifc:
      return []
    if self.fresh_ifc is None:
      self.fresh_ifc = clash.available()
    if self.fresh_ifc:
      return []
    shipped = {item.path for item in self.tracker.unchanged()}
    out = []
    for path, st in self.tracker.last.items():
      if (not st.exists or st.is_dir or path in shipped
          or deliverables.kind_of(path) != "ifc"):
        continue
      key = (path, st.digest)
      if key not in self.ifc_gate_cache:
        try:
          local = await self.ifc_local(path)
        except taskbridge.TaskError as exc:
          self.ifc_gate_cache[key] = f"{path}: could not be read back ({exc})"
        else:
          try:
            self.ifc_gate_cache[key] = await asyncio.to_thread(
                _ifc_gate_problem, local, path)
          finally:
            os.remove(local)
      if self.ifc_gate_cache[key]:
        out.append(self.ifc_gate_cache[key])
    return out

  async def task_templates(self) -> dict[str, tuple[str, bytes]]:
    """The task's JSON and workbook templates (any such file with 'template'
    in its path), by formats.template_key; found once per run."""
    if self.templates is not None:
      return self.templates
    self.templates = {}
    q = shlex.quote
    roots = " ".join(q(r) for r in self.task_roots())
    command = (
        f"for r in {roots}; do [ -d \"$r\" ] && find \"$r\" -type f"
        " \\( -iname '*.json' -o -iname '*.xlsx' \\) -ipath '*template*'"
        f" -size -{TEMPLATE_MAX_BYTES // 512} 2>/dev/null; done"
        f" | grep -vF {q(self.harness_dir + '/')} | awk '!seen[$0]++'"
        f" | head -n {TEMPLATE_FILES}"
    )
    try:
      result = await self.session.exec(command, 60)
    except taskbridge.TaskError as exc:
      await self.session.log(f"harness: template search failed: {exc}")
      return self.templates
    for path in (result.get("output") or "").splitlines():
      path = path.strip()
      if not path or path in self.tracker.last:
        continue
      try:
        data = await self.read_bytes(path, TEMPLATE_MAX_BYTES, "check")
      except taskbridge.TaskError:
        continue
      self.templates.setdefault(formats.template_key(path), (path, data))
    await self.session.log("harness: templates " + json.dumps(
        sorted(p for p, _ in self.templates.values()))[:1000])
    return self.templates

  async def format_problems(self) -> list[str]:
    """Changed deliverables (or members of a submitted zip) that their
    standard reader rejects: a drawing or workbook that does not open scores
    nothing. Results are kept per file content."""
    shipped = {item.path for item in self.tracker.unchanged()}
    out = []
    for path, st in self.tracker.last.items():
      k = formats.kind(path)
      if (not st.exists or st.is_dir or path in shipped
          or (k not in formats.CHECKED and k != "zip")):
        continue
      key = (path, st.digest)
      if key not in self.format_gate_cache:
        try:
          data = await self.read_bytes(path, IFC_MAX_BYTES, "check")
        except taskbridge.TaskError as exc:
          why = f"could not be read back ({exc})"
        else:
          why = await asyncio.to_thread(
              formats.problem, path, data, await self.task_templates())
          if k == "zip":
            # data files only, by file name (a folder change is not a loss);
            # only names the task asks for, so a stray file is not held
            names = {posixpath.basename(n) for n in formats.zip_names(data)
                     if formats.kind(n) in formats.CHECKED}
            seen = self.zip_members.setdefault(path, set())
            dropped = sorted(
                n for n in seen - names if n in self.session.instruction
            ) if formats.zip_names(data) else []
            seen |= names
            if dropped:
              gone = (f"{', '.join(dropped)} was in an earlier version of this"
                      " zip and is missing now; put it back")
              why = f"{why}; {gone}" if why else gone
        if why and "does not open" in why:
          why += ("; rewrite it with a library that writes the format"
                  " (ezdxf, openpyxl, python-docx, json) rather than by hand")
        self.format_gate_cache[key] = f"{path}: {why}" if why else ""
      if self.format_gate_cache[key]:
        out.append(self.format_gate_cache[key])
    return out

  async def fresh_ifc_check(
      self, copy: str, path: str, out: freshrun.Output
  ) -> tuple[str, str]:
    """Opens a fresh IFC output and checks its schema; compares it with the
    working copy. Returns (the problem or "", a note on the differences)."""
    if self.fresh_ifc is None:
      self.fresh_ifc = clash.available()
    if self.fresh_ifc:
      return "", "not validated (the IFC library is not available)"
    counts = []
    for which in (copy, path if out.real_size else None):
      if which is None:
        counts.append(None)
        continue
      try:
        local = await self.ifc_local(which)
      except taskbridge.TaskError as exc:
        if which == copy:
          return f"could not be read back ({exc})", ""
        counts.append(None)
        continue
      try:
        counts.append(await asyncio.to_thread(_ifc_facts, local,
                                              which == copy))
      finally:
        os.remove(local)
    fresh, real = counts
    if isinstance(fresh, str):
      return f"the IFC file the script wrote does not open: {fresh}", ""
    products, violations, first = fresh
    if violations > 0:
      return (f"the IFC file the script wrote fails the schema check:"
              f" {violations} violation(s), first: {first}"), ""
    note = f"{products} elements, {out.size} bytes"
    if isinstance(real, tuple):
      if products == 0 and real[0] > 0:
        return (f"the IFC file the script wrote has no element with geometry,"
                f" while your working copy has {real[0]}"), ""
      if real[0] != products or out.real_size != out.size:
        note += (f" from the script; your working copy has {real[0]}"
                 f" elements, {out.real_size} bytes")
        return "", note
    return "", ""

  def attach_images(self) -> None:
    """Adds the queued images after the tool results; drops the oldest held.

    A tool result stays text, which every endpoint accepts; each image
    follows in a user message once all results of the turn are in. Over
    `image_keep` images, the oldest go down to half of that, so the cached
    start of the conversation changes once in a while, not on every view.
    """
    if not self.pending_images:
      return
    self.messages += self.pending_images
    self.pending_images = []
    held = [m for m in self.messages if vision.count(m)]
    if len(held) > self.image_keep:
      for m in held[: len(held) - max(1, self.image_keep // 2)]:
        vision.strip(m)

  def strip_images(self, keep: int, note: str = vision.REMOVED) -> int:
    """Replaces images with a note, except the newest `keep`.

    Images the model has not seen yet (after its last turn) stay unless
    `keep` is negative. Returns how many messages changed.
    """
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    held = [(n, m) for n, m in enumerate(self.messages) if vision.count(m)]
    old = held if keep < 0 else [
        (n, m) for n, m in held[: len(held) - keep] if n < last
    ]
    for _, m in old:
      vision.strip(m, note)
    return len(old)

  def estimate_prompt_tokens(self) -> int:
    """Estimates the prompt as the base agent does, an image at a fixed size."""
    chars = images = 0
    for m in self.messages:
      n = vision.count(m)
      if n:
        images += n
        m = {**m, "content": vision.text_of(m)}
      chars += len(
          json.dumps({k: v for k, v in m.items() if k != "output_items"})
      )
    return chars // 4 + images * self.image_tokens

  async def stream(self, messages, tool_choice, reserve, head=None):
    if self.responses:
      messages = vision.for_responses(messages)
    return await super().stream(messages, tool_choice, reserve, head)

  async def remedy(self, error: str) -> bool:
    """Also retries without images when a request that holds some is refused."""
    if await super().remedy(error):
      return True
    if not self.strip_images(-1, IMAGE_REFUSED):
      return False
    self.use_vision = False
    self.tools = [
        t for t in self.tools if t["function"]["name"] != "view_image"
    ]
    await self.session.log(
        f"harness: images refused, vision off ({error[:200]})"
    )
    return True

  async def compact(self, force: bool = False) -> bool:
    """Compacts as the base agent does, keeping the harness's state in it."""
    stripped = self.strip_images(0 if force else IMAGE_KEEP_COMPACTED)
    if stripped:
      await self.session.log(
          f"context: replaced {stripped} old images with a note"
      )
      self.prompt_tokens = max(
          0, self.prompt_tokens - stripped * self.image_tokens
      )
    done = await super().compact(force) or bool(stripped)
    notes = None
    for m in self.messages:
      content = m.get("content")
      if (
          m.get("role") == "user"
          and isinstance(content, str)
          and content.startswith("Your notes on the work so far")
          and "Harness state" not in content
      ):
        if notes is None:
          notes = await self.notes_text(limit=8000)
        m["content"] = (
            f"{content}\n\nHarness state (kept by the harness):\n"
            f"Deliverables:\n{self.tracker.table()}\n"
            f"Ledger:\n{self.ledger.table()}"
            + (
                f"\nAn {self.round.kind} round is open."
                if self.round is not None
                else ""
            )
            + (
                f"\nYour notes file ({self.notes_path}):\n{notes}"
                if notes
                else ""
            )
        )
    return done


def _ifc_facts(local: str, validate: bool) -> tuple[int, int, str] | str:
  """(elements, schema violations, the first one) of an IFC file, or why it
  does not open. Without `validate` the violations are not counted (0)."""
  try:
    model = clash.open_model(local)
  except clash.ClashError as exc:
    return str(exc)
  violations, first = clash.schema_check(model) if validate else (0, "")
  return len(clash.products(model)), violations, first


SHELL_TOOL_NOTE = (
    "[{tool} is a harness tool, not a shell command, so the harness ran it as"
    " a tool call this time. Call {tool} as a tool, not through bash.]\n"
)
# The argument a bare word stands for when a tool is typed into the shell.
SHELL_POSITIONAL = {"doc_search": "query", "doc_read": "path",
                    "view_image": "path", "ifc_clash": "path",
                    "deliverables": "action", "ledger_show": "",
                    "ledger_check": "ids", "notes": "action"}


def shell_tool_call(
    command: str, tools: list[dict[str, Any]]
) -> tuple[str, dict[str, Any]] | None:
  """(tool, arguments) when a bash command is just a harness tool typed as a
  shell command (`doc_read --path X`, `doc_search query=Y`), else None.

  Open-weight models often do this; in the shell it only fails with
  "command not found", and some repeat it for hours.
  """
  lines = [ln.strip() for ln in command.splitlines()
           if ln.strip() and not ln.strip().startswith("#")]
  if len(lines) != 1:
    return None
  try:
    words = shlex.split(lines[0])
  except ValueError:
    return None
  schemas = {t["function"]["name"]: t["function"].get("parameters") or {}
             for t in tools if t.get("type") == "function"}
  if not words or words[0] not in SHELL_POSITIONAL or words[0] not in schemas:
    return None
  name, rest = words[0], words[1:]
  props = (schemas[name].get("properties") or {})
  args: dict[str, Any] = {}
  loose: list[str] = []
  i = 0
  while i < len(rest):
    word = rest[i]
    if word == "--":
      loose += rest[i + 1:]
      break
    if word.startswith("--") and len(word) > 2:
      key = word[2:].replace("-", "_")
      if "=" in key:
        key, value = key.split("=", 1)
        args[key] = value
      elif i + 1 < len(rest) and not rest[i + 1].startswith("--"):
        args[key] = rest[i + 1]
        i += 1
      else:
        args[key] = True
    elif "=" in word and word.split("=", 1)[0].isidentifier():
      key, value = word.split("=", 1)
      args[key] = value
    else:
      loose.append(word)
    i += 1
  first = SHELL_POSITIONAL[name]
  if loose and first and first in props and first not in args:
    args[first] = " ".join(loose)
  args = {k: v for k, v in args.items() if k in props}
  for key, spec in props.items():
    if key in args and spec.get("type") in ("integer", "number"):
      try:
        args[key] = int(args[key]) if spec["type"] == "integer" else float(args[key])
      except (TypeError, ValueError):
        del args[key]
  missing = [k for k in schemas[name].get("required") or () if k not in args]
  if missing:
    return None
  return name, args


def _ifc_gate_problem(local: str, path: str) -> str:
  """Why the IFC file at `local` (shown as `path`) would fail a grader, or ""."""
  try:
    model = clash.open_model(local)
  except clash.ClashError as exc:
    return f"{path}: {exc}"
  violations, first = clash.schema_check(model)
  if violations > 0:
    hint = ""
    if "GloballyUniqueId" in first:
      hint = (" A GlobalId must be exactly 22 characters from IFC's base64"
              " alphabet (0-9, A-Z, a-z, _ and $); generate each with"
              " ifcopenshell.guid.new() rather than inventing it.")
    return (f"{path}: fails the IFC schema check with {violations}"
            f" violation(s), first: {first}.{hint} A grader rejects an invalid"
            " file outright; build the file with ifcopenshell (ifcopenshell.file,"
            " create_entity) rather than writing STEP text by hand, then run"
            " ifc_clash on it.")
  elements = clash.products(model)
  if elements and not any(clash.has_body(p) for p in elements):
    return (f"{path}: none of its {len(elements)} element(s) has a 3D body."
            " Each element's Representation must be an"
            " IfcProductDefinitionShape holding a 'Body' shape representation;"
            " without one a grader that measures geometry finds nothing.")
  failed = clash.untessellated(model, IFC_TESSELLATE_MAX)
  if failed:
    shown = "; ".join(failed[:5]) + ("; ..." if len(failed) > 5 else "")
    return (f"{path}: {len(failed)} product(s) have a Body that ifcopenshell"
            f" cannot tessellate in world coordinates, as a grader does: {shown}."
            " Fix each body's profile and solid (and give every product a"
            " placement), then check the file again.")
  return ""


def is_fresh(item: ledger_lib.Constraint) -> bool:
  """Whether a ledger entry's check is a fresh run of a submitted script."""
  found = ledger_lib.directive(item.check)
  return (found is not None and found[0] == freshrun.DIRECTIVE
          and item.status != "waived")


def posix_dir(path: str) -> str:
  return path.rsplit("/", 1)[0] or "/"


def _human(size: float) -> str:
  for unit in ("bytes", "KB", "MB", "GB"):
    if size < 1024 or unit == "GB":
      return f"{int(size)} bytes" if unit == "bytes" else f"{size:.1f} {unit}"
    size /= 1024
  return ""


async def solve(session: taskbridge.Session) -> str:
  """Runs the harness on one task and returns the final message."""
  print(
      f"task: workdir {session.workdir}, model {base_agent.MODEL},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
  )
  return await Harness(session).run()

