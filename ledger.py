"""Constraint ledger: the task's requirements as checkable entries.

The model records each hard constraint (safety, feasibility, code clause,
capacity, clash), each soft requirement and the design objective, with the
document it came from. A hard constraint carries a short Python check that runs
in the task container and calls `report(passed, detail, **values)`. The harness
re-runs every check before it lets the model finish, and a hard constraint that
fails, errors or has no check holds the finish back while time allows.

An objective entry carries a sense (min or max) and a check that reports the
objective's value (`report(True, "cost 1250", objective=1250.0)`), so that an
optimization round can be judged by a number. While a round runs, the ledger can
be frozen: hard and objective entries can then not be changed, waived or
removed, so a round cannot pass by weakening its own checks. Entries an
independent audit added (origin "audit") stay fixed at all times.

A check whose first line is a harness directive, `#ifc_clash {"path": ...}` or
`#fresh_run {"script": ...}`, does not run as a Python check: the ledger hands
its JSON arguments to the runner the harness registered under that name (the
IFC clash tool, or a fresh run of a submitted script), which returns the
verdict.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import json
import math
import posixpath
import re
import shlex
import time
from typing import Any

KINDS = ("hard", "soft", "objective")
SENSES = ("min", "max")
CHECK_DIR = "/tmp/harness/checks"
MARK = "@@LEDGER@@"
DETAIL_CHARS = 1500
# A check that names a harness runner: "#ifc_clash {...json arguments...}"
# (the IFC clash tool) or "#fresh_run {...}" (a submitted script run fresh).
DIRECTIVE = re.compile(r"#\s*(ifc_clash|fresh_run)\s+(\{.*\})\s*$")
# A check script: the model's code runs inside `exec` with `report` in scope,
# and the runner prints one marked JSON line with the combined verdict.
RUNNER = """import json as _json, math as _math, traceback as _tb
_CODE = {code}
_REPORTS = []
def _num(v):
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except Exception:
        return None
    return f if _math.isfinite(f) else None
def report(passed, detail="", **values):
    _REPORTS.append({{"pass": bool(passed), "detail": str(detail)[:{chars}],
                     "values": {{k: repr(v)[:200] for k, v in values.items()}},
                     "nums": {{k: _num(v) for k, v in values.items() if _num(v) is not None}}}})
def _finish(error=None):
    if error is not None:
        out = {{"pass": None, "detail": error[-{chars}:]}}
    elif not _REPORTS:
        out = {{"pass": None, "detail": "the check never called report()"}}
    else:
        out = {{"pass": all(r["pass"] for r in _REPORTS),
               "detail": "; ".join(r["detail"] for r in _REPORTS if r["detail"])[:{chars}],
               "values": {{k: v for r in _REPORTS for k, v in r["values"].items()}},
               "nums": {{k: v for r in _REPORTS for k, v in r["nums"].items()}}}}
    print("\\n{mark}" + _json.dumps(out), flush=True)
try:
    exec(compile(_CODE, "check", "exec"), {{"report": report, "__name__": "__check__"}})
except SystemExit:
    _finish()
except BaseException:
    _finish(_tb.format_exc())
else:
    _finish()
"""


@dataclasses.dataclass
class Constraint:
  """One ledger entry."""

  id: str
  text: str
  kind: str = "hard"
  source: str = ""
  check: str = ""
  status: str = "unchecked"  # unchecked, pass, fail, error, waived
  detail: str = ""
  values: dict[str, str] = dataclasses.field(default_factory=dict)
  numbers: dict[str, float] = dataclasses.field(default_factory=dict)
  waive_reason: str = ""
  checked_at: float | None = None
  sense: str = ""  # objective entries: min or max
  origin: str = ""  # "audit" for an entry an independent audit added
  category: str = ""  # an audit entry's: functional, safety or format

  @property
  def blocking(self) -> bool:
    """Whether this entry holds back the finish."""
    return self.kind == "hard" and self.status not in ("pass", "waived")

  @property
  def objective_value(self) -> float | None:
    """The objective's value from its last check run, or None.

    The value the check reported as `objective=...`, else its only numeric
    value. A check that raised or has not run gives no value.
    """
    if self.kind != "objective" or self.status not in ("pass", "fail"):
      return None
    if "objective" in self.numbers:
      return self.numbers["objective"]
    if len(self.numbers) == 1:
      return next(iter(self.numbers.values()))
    return None


class LedgerError(ValueError):
  """Raised for an invalid ledger request; the message goes to the model."""


class Ledger:
  """The task's constraints, their checks and their latest results."""

  def __init__(self, check_dir: str = CHECK_DIR):
    self.items: dict[str, Constraint] = {}
    self.removed: dict[str, str] = {}
    self.check_dir = check_dir
    self._next = 1
    # Harness-side check runners by directive name: async (arguments,
    # timeout_sec) -> (passed or None for an error, detail, numeric values).
    self.runners: dict[str, Any] = {}
    # While set (to what is running, e.g. "an optimization round runs"), hard
    # and objective entries cannot be changed, waived or removed.
    self.frozen = ""

  def add(
      self,
      text: str,
      kind: str = "hard",
      source: str = "",
      check: str = "",
      sense: str = "",
      origin: str = "",
  ) -> Constraint:
    """Adds an entry and returns it, with a new id (C1, C2, ...)."""
    text = str(text or "").strip()
    if not text:
      raise LedgerError("text is required: state the constraint itself")
    if kind not in KINDS:
      raise LedgerError(f"kind is one of {', '.join(KINDS)}, not {kind!r}")
    item = Constraint(
        id=f"C{self._next}",
        text=text,
        kind=kind,
        source=str(source or "").strip(),
        check=str(check or ""),
        sense=_sense(sense, kind),
        origin=origin,
    )
    self._next += 1
    self.items[item.id] = item
    return item

  def get(self, cid: str) -> Constraint:
    item = self.items.get(str(cid).strip())
    if item is None:
      known = ", ".join(self.items) or "none yet"
      raise LedgerError(f"no entry {cid!r} (entries: {known})")
    return item

  def update(
      self,
      cid: str,
      text: str | None = None,
      kind: str | None = None,
      source: str | None = None,
      check: str | None = None,
      waive_reason: str | None = None,
      sense: str | None = None,
  ) -> Constraint:
    """Changes an entry; a new check or text clears its last result."""
    item = self.get(cid)
    changes = (
        (kind is not None and kind != item.kind)
        or (text is not None and str(text).strip() not in ("", item.text))
        or (check is not None and str(check) != item.check)
        or (waive_reason is not None and bool(str(waive_reason).strip()))
        or (sense is not None and str(sense).strip().lower() != item.sense)
    )
    if changes:
      self._guard(item)
    if kind is not None:
      if kind not in KINDS:
        raise LedgerError(f"kind is one of {', '.join(KINDS)}, not {kind!r}")
      item.kind = kind
    if sense is not None or kind is not None:
      item.sense = _sense(item.sense if sense is None else sense, item.kind)
    if source is not None:
      item.source = str(source).strip()
    changed = False
    if text is not None and str(text).strip():
      item.text, changed = str(text).strip(), True
    if check is not None:
      item.check, changed = str(check), True
    if changed:
      item.status, item.detail, item.values = "unchecked", "", {}
      item.numbers, item.waive_reason = {}, ""
    if waive_reason is not None and str(waive_reason).strip():
      item.status, item.waive_reason = "waived", str(waive_reason).strip()
    return item

  def remove(self, cid: str, reason: str) -> None:
    """Drops an entry the model recorded by mistake (a duplicate, say)."""
    item = self.get(cid)
    if not str(reason or "").strip():
      raise LedgerError("give a reason for removing an entry")
    self._guard(item)
    del self.items[item.id]
    self.removed[item.id] = str(reason).strip()

  def _guard(self, item: Constraint) -> None:
    """Refuses changing an audit's entry, or a hard or objective one if frozen."""
    if item.origin == "audit":
      raise LedgerError(
          f"{item.id} was added by an independent audit and stays fixed: make"
          " the deliverables pass it, or say in your summary why it does not"
          " apply"
      )
    if self.frozen and item.kind in ("hard", "objective"):
      raise LedgerError(
          f"{item.id} is a {item.kind} entry, and those stay fixed while"
          f" {self.frozen}; record a new entry instead if one is missing"
      )

  def objectives(self) -> dict[str, float]:
    """Returns each objective entry's measured value by id (measured only)."""
    out = {}
    for c in self.items.values():
      value = c.objective_value
      if value is not None:
        out[c.id] = value
    return out

  def state(self) -> Any:
    """Returns a copy of the entries, to put back with `restore`."""
    return copy.deepcopy((self.items, self.removed, self._next))

  def restore(self, state: Any) -> None:
    """Puts back the entries saved by `state`."""
    self.items, self.removed, self._next = copy.deepcopy(state)

  def blocking(self) -> list[Constraint]:
    return [c for c in self.items.values() if c.blocking]

  def counts(self) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in self.items.values():
      out[c.status] = out.get(c.status, 0) + 1
    return out

  def table(self, detail_chars: int = 300) -> str:
    """Returns the ledger as lines the model can read."""
    if not self.items:
      return "(the ledger is empty)"
    rows = []
    for c in self.items.values():
      check = "check set" if c.check.strip() else "no check"
      kind = f"{c.kind} ({c.sense})" if c.kind == "objective" else c.kind
      if c.origin:
        kind += f", from {c.origin}"
      if c.category:
        kind += f", {c.category}"
      line = f"- {c.id} [{kind}, {c.status}, {check}] {c.text}"
      if c.objective_value is not None:
        line += f" = {c.objective_value:g}"
      if c.source:
        line += f" (source: {c.source})"
      if c.status == "waived":
        line += f"\n    waived: {c.waive_reason}"
      elif c.detail:
        line += f"\n    {c.detail[:detail_chars]}"
      rows.append(line)
    return "\n".join(rows)

  def script_path(self, cid: str) -> str:
    return posixpath.join(self.check_dir, f"{cid}.py")

  def script(self, item: Constraint) -> str:
    """Returns the runnable check file for `item`."""
    return RUNNER.format(
        code=json.dumps(item.check), chars=DETAIL_CHARS, mark=MARK
    )


def _sense(sense: str, kind: str) -> str:
  """Returns the sense of an entry: min or max for objectives, else ""."""
  if kind != "objective":
    return ""
  sense = str(sense or "min").strip().lower()
  if sense not in SENSES:
    raise LedgerError(f"sense is min or max, not {sense!r}")
  return sense


def better(new: float, old: float, sense: str, rel_tol: float = 1e-9) -> int:
  """Compares two objective values: 1 if `new` is better, -1 if worse, 0 if equal.

  Args:
    new: The value after a change.
    old: The value before it.
    sense: min or max.
    rel_tol: Differences within this share of the larger magnitude count as 0.

  Returns:
    1, 0 or -1.
  """
  if math.isclose(new, old, rel_tol=rel_tol, abs_tol=1e-12):
    return 0
  return 1 if (new < old) == (sense == "min") else -1


def directive(check: str) -> tuple[str, dict[str, Any]] | None:
  """The harness directive a check consists of, as (name, arguments), or None.

  The directive must be the check's first non-blank line; its arguments are a
  JSON object. A first line that names a directive with arguments that are not
  a JSON object gives (name, {"_error": why}).
  """
  for line in str(check or "").splitlines():
    if not line.strip():
      continue
    m = DIRECTIVE.match(line.strip())
    if not m:
      return None
    try:
      args = json.loads(m.group(2))
    except ValueError as exc:
      return m.group(1), {"_error": f"the arguments are not JSON ({exc})"}
    if not isinstance(args, dict):
      return m.group(1), {"_error": "the arguments are not a JSON object"}
    return m.group(1), args
  return None


async def _run_directive(
    ledger: Ledger, item: Constraint, found: tuple[str, dict[str, Any]],
    timeout_sec: int,
) -> None:
  """Runs a directive check through the harness runner registered for it."""
  name, args = found
  runner = ledger.runners.get(name)
  item.values, item.numbers = {}, {}
  if "_error" in args:
    item.status, item.detail = "error", f"#{name}: {args['_error']}"
  elif runner is None:
    item.status, item.detail = "error", (
        f"#{name} checks run in the harness's {name} tool, which is not"
        " available in this run"
    )
  else:
    passed, detail, values = await runner(args, timeout_sec)
    item.status = "error" if passed is None else ("pass" if passed else "fail")
    item.detail = str(detail)[:DETAIL_CHARS]
    item.values = {k: repr(v)[:200] for k, v in values.items()}
    item.numbers = {
        k: float(v) for k, v in values.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
        and math.isfinite(v)
    }
  item.checked_at = time.time()


def _verdict(output: str) -> dict[str, Any] | None:
  """Returns the last marked verdict a check run printed, or None."""
  verdict = None
  for line in output.splitlines():
    if line.startswith(MARK):
      try:
        verdict = json.loads(line[len(MARK):])
      except ValueError:
        verdict = None
  return verdict if isinstance(verdict, dict) else None


def parse_numbers(output: str) -> dict[str, float]:
  """Returns the finite numeric values a check run reported, by name."""
  verdict = _verdict(output) or {}
  nums = verdict.get("nums") if verdict.get("pass") is not None else None
  if not isinstance(nums, dict):
    return {}
  out = {}
  for k, v in nums.items():
    if isinstance(v, (int, float)) and not isinstance(v, bool):
      if math.isfinite(v):
        out[str(k)] = float(v)
  return out


def parse_result(output: str) -> tuple[str, str, dict[str, str]]:
  """Reads a check run's output: (status, detail, values).

  Args:
    output: The combined output of the check command.

  Returns:
    `pass` or `fail` with the check's detail, or `error` when the check raised,
    never called `report()`, or printed no verdict (for example when python3
    is missing).
  """
  verdict = _verdict(output)
  if not isinstance(verdict, dict):
    tail = output.strip()[-DETAIL_CHARS:] or "(no output)"
    return "error", f"no verdict from the check: {tail}", {}
  values = verdict.get("values") if isinstance(verdict.get("values"), dict) else {}
  detail = str(verdict.get("detail") or "")
  passed = verdict.get("pass")
  if passed is None:
    return "error", detail or "the check did not finish", values
  return ("pass" if passed else "fail"), detail, values


async def run_checks(
    session: Any,
    ledger: Ledger,
    ids: list[str] | None = None,
    timeout_sec: int = 120,
    parallel: int = 4,
) -> list[Constraint]:
  """Runs the checks of `ids` (default: every entry with a check).

  Each check is written to `ledger.check_dir` in the task container and run
  with python3 from the task's working directory; a directive check goes to
  its harness runner instead. An entry without a check stays `unchecked`.

  Args:
    session: The task session (`exec`, `write_file`, `workdir`).
    ledger: The ledger whose entries are checked.
    ids: Entry ids to check, or None for all.
    timeout_sec: Time limit of one check.
    parallel: How many checks run at once (the protocol allows 8 requests).

  Returns:
    The entries that were run, with their new status.
  """
  items = (
      [ledger.get(i) for i in ids] if ids else list(ledger.items.values())
  )
  items = [c for c in items if c.check.strip() and c.status != "waived"]
  gate = asyncio.Semaphore(max(1, parallel))

  async def one(item: Constraint) -> None:
    found = directive(item.check)
    if found is not None:
      await _run_directive(ledger, item, found, timeout_sec)
      return
    async with gate:
      path = ledger.script_path(item.id)
      await session.write_file(path, ledger.script(item))
      workdir = getattr(session, "workdir", "/") or "/"
      result = await session.exec(
          f"cd {shlex.quote(workdir)} && python3 {shlex.quote(path)}",
          timeout_sec,
      )
      output = result.get("output") or ""
      if result.get("timed_out"):
        item.status, item.detail, item.values = (
            "error",
            f"the check ran past {timeout_sec} s",
            {},
        )
        item.numbers = {}
      else:
        item.status, item.detail, item.values = parse_result(output)
        item.numbers = parse_numbers(output)
      item.checked_at = time.time()

  await asyncio.gather(*(one(c) for c in items))
  return items
