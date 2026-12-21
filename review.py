"""Reviewer pass: a fresh reading of the deliverables against the ledger.

Before the model may finish, one call to the same model, in a new
conversation, reads the task, the ledger, the model's summary and the text of
every deliverable (extracted in the task container by textract.py), as a
licensed engineer reviewing a submission would, and lists defects. The main
loop then gets one time-boxed round to fix them.
"""

from __future__ import annotations

import re
from typing import Any

REVIEWER = """You are a licensed professional engineer doing an independent review of a submission before it is \
issued. You get the task as issued to the engineer, the constraint ledger the engineer kept (each requirement, its \
source and the latest result of its check), the engineer's notes and summary, and the text of each deliverable as \
extracted from the files. Review the deliverables against the task and the ledger as you would before signing them:
- a deliverable, section, table or item the task asks for that is missing or incomplete;
- a number that is wrong, in the wrong units, or inconsistent between files or with the summary;
- a premise accepted as fact that a document contradicts, that belongs to another source, location, revision or \
material, or that no file is cited for;
- a decision, approval or closure that belongs to someone else and is taken or promised;
- a column or field whose numbers are not the quantity its name says, or two different quantities with the same \
value in every row;
- an identifier, model, tag or name used in one file that the file meant to define it (a catalogue, list, \
register or table) does not contain, or spells differently;
- a code clause, limit, load case or method that is misapplied or left out;
- a hard constraint that is not met, or whose check does not actually test it;
- a requirement in the task that the ledger misses;
- a format problem that would stop a reader from opening or using a file.
Do not comment on style or wording. List at most {limit} defects, most serious first, one per line:
N. [critical|major|minor] <file and location>: <what is wrong> (requirement: <its source>)
List only defects you can point to in the material. If you find none, reply exactly: NO DEFECTS
You have no tools: the message holds all the material. Answer in text only."""
# Added to the message when a reply holds only a tool call, as it does on
# endpoints that ignore tool_choice "none".
NO_TOOLS = "\n\nDo not call any tool: answer in text now, from the material above."

FINALIZE_DEFECTS = (
    "\n[harness: an independent reviewer (a fresh reading by the same model) read the deliverables at the"
    " finalize point and reported:\n{defects}\nFix each real defect while you finalize; if a point is wrong, say"
    " why in one line of your summary.]"
)

NOTE = """An independent reviewer (a fresh reading by the same model, acting as a licensed engineer) checked your \
deliverables against the task and the ledger and reported:
{defects}
Fix each real defect in the deliverables; where one is a hard requirement, record it in the ledger with a check. If \
a point is wrong, say why in one line of your summary. You have about {minutes} minutes for this. The harness then \
re-runs every check and keeps your changes only if no deliverable or hard constraint that passed before breaks. \
Answer with your updated summary when done."""

SEVERITIES = ("critical", "major", "minor")
ITEM = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+(.+?)\s*$")


def parse(text: str, limit: int = 8) -> list[str]:
  """Returns the defects in a reviewer's reply (empty for NO DEFECTS).

  Numbered or bulleted lines are the defects. A reply with neither counts as
  one defect (its first 2,000 characters) only if it carries a severity tag
  such as [major]; other prose names no defect the loop could act on.
  """
  text = (text or "").strip()
  if not text:
    return []
  if re.sub(r"[^A-Za-z]", "", text).upper().startswith("NODEFECTS"):
    return []
  items = [m.group(1) for m in ITEM.finditer(text)]
  if not items and re.search(r"\[(critical|major|minor)\]", text, re.I):
    items = [text[:2000]]
  return items[:limit]


def severities(defects: list[str]) -> dict[str, int]:
  """Counts the defects by the severity they are tagged with."""
  out = {s: 0 for s in SEVERITIES}
  for d in defects:
    m = re.search(r"\[(critical|major|minor)\]", d, re.I)
    key = m.group(1).lower() if m else "untagged"
    out[key] = out.get(key, 0) + 1
  return {k: v for k, v in out.items() if v}


def allocate(lengths: list[int], budget: int) -> list[int]:
  """Splits `budget` characters across texts, short ones first in full.

  Args:
    lengths: The length of each text.
    budget: The characters available in all.

  Returns:
    How many characters of each text to keep, in the same order.
  """
  keep = [0] * len(lengths)
  left, todo = budget, sorted(range(len(lengths)), key=lambda i: lengths[i])
  for n, i in enumerate(todo):
    share = left // (len(todo) - n)
    keep[i] = min(lengths[i], max(share, 0))
    left -= keep[i]
  return keep


def request(
    instruction: str,
    ledger_table: str,
    summary: str,
    docs: list[dict[str, Any]],
    notes: str = "",
    budget: int = 80_000,
) -> str:
  """Builds the reviewer's message.

  Args:
    instruction: The task's instruction.
    ledger_table: The ledger as the model sees it.
    summary: The model's latest summary.
    docs: textract.py records of the deliverables (path, size, kind, parts,
      text, truncated, note).
    notes: The model's working notes, if any.
    budget: Characters of deliverable text the message may hold.

  Returns:
    The message text.
  """
  parts = [f"## Task\n{instruction.strip()}",
           f"## Constraint ledger\n{ledger_table}"]
  if notes.strip():
    parts.append(f"## Engineer's notes\n{notes.strip()[:6000]}")
  parts.append(f"## Engineer's summary\n{summary.strip() or '(none)'}")
  if not docs:
    parts.append("## Deliverables\n(no deliverable file was found)")
    return "\n\n".join(parts)
  keep = allocate([len(d.get("text") or "") for d in docs], budget)
  rows = ["## Deliverables (text extracted from the files)"]
  for doc, n in zip(docs, keep):
    text = doc.get("text") or ""
    head = f"### {doc.get('path')} ({doc.get('size', 0)} bytes"
    if doc.get("kind"):
      head += f", {doc['kind']}"
    if doc.get("parts", 0) > 1:
      head += f", {doc['parts']} parts"
    head += ")"
    rows.append(head)
    if doc.get("note"):
      rows.append(f"[{doc['note']}]")
    rows.append(text[:n] if text else "(no text)")
    if n < len(text) or doc.get("truncated"):
      rows.append(f"[... cut: {doc.get('chars', len(text))} characters in"
                  " all]")
  parts.append("\n".join(rows))
  return "\n\n".join(parts)
