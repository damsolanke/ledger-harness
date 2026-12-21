"""Audit rounds: independent checks of the task's requirements.

As soon as the model's first finished version passes the gate (before the
review and the optimization rounds), and again after those rounds, an auditor
(the same model, in a new conversation) gets the task, the list of
deliverables and tools to run code in the task container and search the
task's documents, but not the ledger or its results. It lists the
requirements it can find in three categories, functional and completeness
(everything the deliverables must provide, connect or cover), safety and hard
constraints, and format and validity, with the words, numbers and tolerances
quoted, writes its own strict check for each, and the harness runs them on the
deliverables. A requirement that fails there and is not already in the ledger
from an earlier audit joins the ledger as a hard entry the model cannot change
or waive, and the model gets a guarded round to fix it. Functional
requirements that pass join the ledger too, so that no later round can drop
what they cover.

For each IFC deliverable the harness adds one requirement of its own to every
audit, no hard clash between the real solids of the elements added or changed
since the start and every other element, backed by a check that runs the IFC
clash tool; the auditor also gets the tool for clearances the documents state.
"""

from __future__ import annotations

import json
import re

import base_agent
import ledger as ledger_lib

AUDITOR = """You are an independent checking engineer. A designer has produced the deliverables of the task below and \
believes every requirement is met. You have not seen the designer's own checks, and you must not rely on the \
designer's word: re-derive the requirements and test them yourself. Your tools act in the task's Linux container \
(bash starts in {workdir}).{docs}{ifc}

1. Find every requirement in the task text and in the task's input documents, in three categories, and quote the \
exact words with their numbers, units and tolerances:
   (a) functional: everything the deliverables must provide, connect or cover. Every required item is present, \
every consumer, room, location or row is served, coverage fractions and quantities reach their thresholds, counts \
match, every required output and file exists with its content.
   (b) safety: safety limits, code clauses, clearances, separations, capacities, no-clash and no-overlap rules, \
limits on lengths and sizes.
   (c) format: schema validity, required fields, units, file names and formats.
Start with (a). A design that avoids violations by leaving out required content fails: a model with nothing routed \
has no clash and still fails the task. Check completeness against the inputs: count the required elements (the \
consumers, outlets, rooms, rows or load cases the task names) in the input files and in the deliverables and \
compare the two counts, and test each coverage fraction or quantity against the threshold the documents state.
2. For each requirement, write your own check in Python and record it with audit_add and its category. Be strict: \
no tolerance unless a document states one; convert units explicitly; compare every pair of elements, including the \
fixed and existing objects given in the inputs, not only the new ones; cover every element, segment and load case, \
not a sample. The check reads the deliverables (and the input files it needs) and calls report(passed, detail, \
**values). A safety check reports the number of violations, for example: report(n == 0, f"{{n}} clashes, worst \
overlap {{worst:.4f}} m", violations=n). A functional check reports how many required items the deliverables serve \
and how many are required, for example: report(served >= required, f"{{served}} of {{required}} consumers \
connected", served=served, required=required). A check must test the requirement itself, not only that a file \
exists.
3. audit_add runs the check at once. If it errors, fix it with audit_update. If it fails, make sure the failure is \
real and not a bug in your check.
Do not modify, move or create files in the deliverable folders; write scratch files only under {scratch}. You have \
about {minutes} minutes and at most {turns} turns. When every requirement you found has a working check, answer in \
text without calling a tool: one line per requirement with its id, category and result."""

REQUEST = """## Task as issued to the designer
{instruction}

## Deliverables
{deliverables}
{files}"""

NOTE = """An independent audit re-derived the hard requirements from the task and its documents and checked your \
deliverables with its own strict checks. These failed, and each is now a hard entry in your ledger:
{failures}
Fix the deliverables so that each passes; these entries cannot be changed or waived. Meet a functional requirement \
by adding what is missing, and a safety requirement by changing the design, never by removing required content: a \
deliverable much less complete than before is undone unless it passes every hard entry. If one tests something the \
task does not require, say why in one line of your summary. You have about {minutes} minutes. The harness then re-runs \
every check and keeps your changes only if no deliverable or hard constraint that passed before breaks. Answer with \
your updated summary when done."""

IFC = """ For an IFC model, ifc_clash tests the elements' real solids for \
overlaps and clearances, the existing elements included, as a clash detection program does: use it instead of \
your own geometry code. To record a clash or clearance requirement, give audit_add a check that is the single line \
#ifc_clash {"path": "<the IFC file>", "clearance_mm": <the required clearance, 0 for none>}. The harness adds a \
zero-clash check of every IFC deliverable itself; that check does not test completeness, which is yours to check."""
# The requirement the harness adds to each audit for an IFC deliverable.
IFC_REQUIREMENT = (
    "No hard clash between the solids of {path}: the elements added or"
    " changed since the start against every other element"
)
IFC_SOURCE = "harness clash test of the real solid geometry"

PROMPT = """
Independent audits. As soon as your work passes the ledger, independent audits re-derive the requirements from the \
task and its documents and test the deliverables with their own strict checks: completeness first (every required \
item present, every consumer or location served, every coverage fraction and quantity met), then safety and \
format, with no tolerance unless a document states one, every pair of elements compared, existing objects included. \
Record checks of completeness as well as of violations, write them at least as strictly, and never loosen a \
tolerance or narrow what a check compares to make it pass. A requirement an audit finds failing joins the ledger as \
a hard entry that you cannot change or waive. Never make a check pass by removing required content: the harness \
measures each deliverable (the elements of an IFC model, the size of a text file) and puts back a fuller earlier \
version when a much less complete one fails a hard check.
"""

T = base_agent.tool
TOOLS = [
    T(
        "audit_add",
        "Record a hard requirement with your own check, and run the check on"
        " the current deliverables. check is Python, run with python3 from"
        " the task's working directory, that calls report(passed, detail,"
        " **values).",
        ["text", "category", "quote", "check"],
        text={"type": "string", "description": "The requirement itself."},
        category={"type": "string", "enum": ["functional", "safety", "format"],
                  "description": "functional (provide, connect, cover),"
                                 " safety (hard limits) or format."},
        source={"type": "string",
                "description": "File and section, or the task text."},
        quote={"type": "string",
               "description": "The exact words, with numbers, units and"
                              " tolerances."},
        check={"type": "string", "description": "Python check code."},
    ),
    T(
        "audit_update",
        "Change a recorded requirement's check (or text) and run it again.",
        ["id"],
        id={"type": "string"},
        text={"type": "string"},
        check={"type": "string"},
    ),
]
# Tools of the main loop the auditor also gets.
SHARED = ("bash", "read_file", "doc_search", "doc_read", "ifc_clash")

WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
# Requirements whose word sets overlap at least this much count as one.
SAME = 0.5
CATEGORIES = ("functional", "safety", "format")


def source(entry_source: str, quote: str) -> str:
  """The source of an auditor entry: where it came from and the quoted words."""
  quote = " ".join(str(quote or "").split())
  where = str(entry_source or "").strip() or "task"
  return f'{where}: "{quote[:400]}"' if quote else where


def category(value: str) -> str:
  """The auditor's category for an entry, or "" if it gave none it knows."""
  value = str(value or "").strip().lower()
  return value if value in CATEGORIES else ""


def rank(item: ledger_lib.Constraint) -> int:
  """Functional entries first, then safety, format, and uncategorized."""
  return CATEGORIES.index(item.category) if item.category else len(CATEGORIES)


def words(text: str) -> set[str]:
  return set(WORD.findall(str(text).lower()))


def same_requirement(a: str, b: str) -> bool:
  """Whether two requirement texts state the same thing (word overlap)."""
  wa, wb = words(a), words(b)
  if not wa or not wb:
    return False
  return len(wa & wb) / len(wa | wb) >= SAME


def new_failures(
    found: ledger_lib.Ledger, book: ledger_lib.Ledger, limit: int
) -> list[ledger_lib.Constraint]:
  """The auditor's failing requirements an earlier audit did not add.

  Args:
    found: The auditor's own ledger, with its checks run.
    book: The main ledger.
    limit: The most entries returned.

  Returns:
    Failing auditor entries, at most `limit` and functional ones first, each
    unlike every entry an earlier audit put in the main ledger and unlike each
    other.
  """
  return _unlike(found, book, limit, lambda c: c.status == "fail")


def functional_passing(
    found: ledger_lib.Ledger, book: ledger_lib.Ledger, limit: int
) -> list[ledger_lib.Constraint]:
  """The auditor's passing functional requirements not yet in the ledger.

  They join the ledger so that a later round cannot drop what they cover.
  """
  return _unlike(
      found, book, limit,
      lambda c: c.status == "pass" and c.category == "functional",
  )


def _unlike(found, book, limit, wanted) -> list[ledger_lib.Constraint]:
  known = [c.text for c in book.items.values() if c.origin == "audit"]
  out: list[ledger_lib.Constraint] = []
  for c in sorted(found.items.values(), key=rank):
    if not wanted(c):
      continue
    if any(same_requirement(c.text, k) for k in known):
      continue
    known.append(c.text)
    out.append(c)
  return out[:limit]


def ifc_check(path: str) -> str:
  """The directive check that runs the clash tool on `path`."""
  return "#ifc_clash " + json.dumps({"path": path})


def failure_lines(items: list[ledger_lib.Constraint]) -> str:
  return "\n".join(
      f"- {c.id} {c.text} ("
      + (f"{c.category}; " if c.category else "")
      + f"source: {c.source})"
      + (f"\n    {c.detail[:400]}" if c.detail else "")
      for c in items
  )
