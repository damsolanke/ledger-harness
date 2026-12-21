"""Guarded rounds: work that is kept only if it passes, else rolled back.

A round (an optimization round, or the fix round after a review) may change
any deliverable. Before it starts, the harness copies every file the round may
touch to a snapshot folder in the task container. When the round ends, the
harness re-reads the deliverables and re-runs the ledger's checks; if the
round's rule is not met, every snapshotted path goes back to its state before
the round (files created during the round are deleted).

Snapshots use `cp -a` and `rm -rf` on absolute paths only, which plain bash,
coreutils and busybox all provide.
"""

from __future__ import annotations

import ast
import dataclasses
import posixpath
import shlex
from typing import Any

import completeness
import deliverables
import ledger as ledger_lib

# A snapshot larger than this is not taken, and the round does not start.
SNAP_MAX_BYTES = 256 << 20
# Paths a snapshot never covers: the system, the harness's own files.
SYSTEM_DIRS = ("/proc", "/sys", "/dev", "/bin", "/sbin", "/lib", "/usr",
               "/etc", "/boot", "/run", "/var/lib", "/tmp/harness")


@dataclasses.dataclass
class Snapshot:
  """Copies of paths taken before a round, and how to put them back."""

  folder: str
  entries: list[tuple[str, str, int]]  # (path, F/D/M, slot)
  ok: bool
  note: str = ""
  digests: dict[str, str] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class Round:
  """A round in progress."""

  kind: str  # "optimize", "review" or "audit"
  number: int
  snapshot: Snapshot
  ledger_state: Any
  summary_before: str
  end_left: float | None  # time_left() at which the round must end
  problems_before: list[str]
  passing_before: list[str]  # ids of hard entries passing at the start
  baseline: dict[str, float]  # objective values at the start, by id
  started: float = 0.0
  # The deliverables' completeness measures at the start (None: not measured)
  # and the "served" counts functional checks reported, by id.
  measures: dict[str, dict[str, float]] | None = None
  served: dict[str, float] = dataclasses.field(default_factory=dict)


def check_paths(book: ledger_lib.Ledger, workdir: str) -> list[str]:
  """Returns the file paths the ledger's checks name, made absolute.

  A check names a file with a string literal (`open('calc/beam.json')`); the
  literals that contain a folder or end in a known file extension are taken.
  A harness directive check names its file in its "path" argument. Checks
  that do not parse are skipped.

  Args:
    book: The ledger.
    workdir: The task's working directory, for relative paths.

  Returns:
    The paths, each once, in order of first mention.
  """
  out: list[str] = []
  for item in book.items.values():
    if not item.check.strip():
      continue
    found = ledger_lib.directive(item.check)
    if found is not None:
      named = found[1].get("path")
      if isinstance(named, str) and named.strip():
        path = deliverables.resolve(named.strip(), workdir)
        if path not in out and allowed(path):
          out.append(path)
      continue
    try:
      tree = ast.parse(item.check)
    except (SyntaxError, ValueError):
      continue
    for node in ast.walk(tree):
      if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
        continue
      text = node.value.strip()
      if not text or "\n" in text or "://" in text or len(text) > 400:
        continue
      if any(ch in text for ch in "*?{}<>|\"'"):
        continue
      named = deliverables.kind_of(text) in deliverables.KNOWN_EXT
      if not named and "/" not in text:
        continue
      path = deliverables.resolve(text, workdir)
      if path not in out and allowed(path):
        out.append(path)
  return out


def allowed(path: str) -> bool:
  """Whether a snapshot may cover `path` (absolute, not a system folder)."""
  if not path.startswith("/") or path == "/":
    return False
  return not any(
      path == d or path.startswith(d.rstrip("/") + "/") for d in SYSTEM_DIRS
  )


def snapshot_command(paths: list[str], folder: str, max_bytes: int) -> str:
  """Returns a bash command that copies `paths` into `folder`.

  Prints `S <F|D|M> <slot>` per path (file, folder, missing), `SNAPFAIL ...`
  on any failure, and `SNAPSIZE <kilobytes>` once.
  """
  q = shlex.quote
  quoted = " ".join(q(p) for p in paths)
  lines = [
      f"d={q(folder)}",
      'rm -rf "$d" && mkdir -p "$d" || { echo "SNAPFAIL mkdir"; exit 0; }',
      f"t=$(du -sk {quoted} 2>/dev/null | awk '{{s+=$1}} END {{print s+0}}')",
      't=${t:-0}',
      'echo "SNAPSIZE $t"',
      f'if [ "$t" -gt {max_bytes // 1024} ]; then echo "SNAPFAIL size"; exit 0;'
      " fi",
  ]
  for slot, path in enumerate(paths):
    p = q(path)
    lines.append(
        f'if [ -d {p} ]; then cp -a {p} "$d/{slot}" && echo "S D {slot}"'
        f' || echo "SNAPFAIL copy {slot}"; elif [ -e {p} ] || [ -L {p} ];'
        f' then cp -a {p} "$d/{slot}" && echo "S F {slot}" || echo'
        f' "SNAPFAIL copy {slot}"; else echo "S M {slot}"; fi'
    )
  return "\n".join(lines)


def restore_command(snap: Snapshot) -> str:
  """Returns a bash command that puts every path of `snap` back.

  A file is replaced by its copy; a folder is emptied and refilled from its
  copy (so a mount point stays in place); a path that did not exist before
  the round is deleted. Prints `RESTORED` at the end, `RESTOREFAIL <slot>` for
  a path that could not be put back.
  """
  q = shlex.quote
  lines = [f"d={q(snap.folder)}"]
  for path, kind, slot in snap.entries:
    p = q(path)
    parent = q(posixpath.dirname(path) or "/")
    if kind == "F":
      lines.append(
          f'rm -rf {p}; mkdir -p {parent} && cp -a "$d/{slot}" {p}'
          f' || echo "RESTOREFAIL {slot}"'
      )
    elif kind == "D":
      lines.append(
          f"if [ -e {p} ] && [ ! -d {p} ]; then rm -f {p}; fi; mkdir -p {p}"
          f" && rm -rf {p}/* {p}/.[!.]* {p}/..?* 2>/dev/null;"
          f' cp -a "$d/{slot}/." {p}/ || echo "RESTOREFAIL {slot}"'
      )
    else:
      lines.append(f'rm -rf {p} || echo "RESTOREFAIL {slot}"')
  lines.append('echo "RESTORED"')
  return "\n".join(lines)


async def take(
    session: Any, paths: list[str], folder: str,
    max_bytes: int = SNAP_MAX_BYTES,
) -> Snapshot:
  """Copies `paths` to `folder` in the task container.

  Args:
    session: The task session.
    paths: Absolute paths (files, folders, or paths that do not exist yet).
    folder: Where the copies go (emptied first).
    max_bytes: The largest snapshot taken.

  Returns:
    The snapshot; `ok` is False if any copy failed or the paths are too big.
  """
  paths = [p for p in dict.fromkeys(paths) if allowed(p)]
  if not paths:
    return Snapshot(folder, [], False, "nothing to snapshot")
  result = await session.exec(snapshot_command(paths, folder, max_bytes), 300)
  output = result.get("output") or ""
  entries, fails, size_kb = [], [], 0
  for line in output.splitlines():
    parts = line.split()
    if len(parts) == 3 and parts[0] == "S" and parts[2].isdigit():
      slot = int(parts[2])
      if 0 <= slot < len(paths):
        entries.append((paths[slot], parts[1], slot))
    elif parts[:1] == ["SNAPFAIL"]:
      fails.append(" ".join(parts[1:]))
    elif parts[:1] == ["SNAPSIZE"] and len(parts) == 2 and parts[1].isdigit():
      size_kb = int(parts[1])
  ok = not fails and len(entries) == len(paths) and not result.get("timed_out")
  note = f"{size_kb} KB" if ok else "; ".join(fails) or "incomplete copy"
  snap = Snapshot(folder, entries, ok, note)
  if ok:
    files = [p for p, kind, _ in entries if kind == "F"]
    if files:
      status = await session.exec(deliverables.status_command(files), 60)
      snap.digests = {
          p: st.digest
          for p, st in deliverables.parse_status(status.get("output") or "").items()
      }
  return snap


async def restore(session: Any, snap: Snapshot) -> tuple[bool, list[str]]:
  """Puts the paths of `snap` back.

  Returns:
    (True, []) when every path is back as it was, else (False, the paths that
    differ from their snapshot or could not be restored).
  """
  if not snap.ok:
    return False, ["no usable snapshot"]
  result = await session.exec(restore_command(snap), 300)
  output = result.get("output") or ""
  bad = []
  for line in output.splitlines():
    parts = line.split()
    if parts[:1] == ["RESTOREFAIL"] and len(parts) == 2 and parts[1].isdigit():
      slot = int(parts[1])
      bad += [p for p, _, s in snap.entries if s == slot]
  if "RESTORED" not in output:
    bad.append("the restore did not finish")
  if snap.digests:
    status = await session.exec(
        deliverables.status_command(list(snap.digests)), 60
    )
    now = deliverables.parse_status(status.get("output") or "")
    bad += [
        p for p, digest in snap.digests.items()
        if p in now and now[p].digest != digest and p not in bad
    ]
  return not bad, bad


def judge(
    rnd: Round,
    problems: list[str],
    book: ledger_lib.Ledger,
    objectives: dict[str, float],
) -> tuple[bool, str, bool]:
  """Decides whether a finished round's changes are kept.

  An optimization round is kept when every deliverable is in place, every hard
  constraint passes (or was waived before the round) and no objective measured
  at the start got worse or lost its value. A review or audit fix round is kept
  when it adds no deliverable problem and every hard constraint that passed at
  the start still passes.

  Args:
    rnd: The round.
    problems: The deliverable problems after the round.
    book: The ledger, with checks re-run after the round.
    objectives: The objective values after the round, by id.

  Returns:
    (keep, reason, improved): improved is True when an objective got better
    and none got worse.
  """
  if rnd.kind == "optimize":
    if problems:
      return False, "deliverable problems: " + "; ".join(problems), False
    failing = [f"{c.id} {c.status}" for c in book.blocking()]
    if failing:
      return False, "hard constraints fail: " + ", ".join(failing), False
    fell = []
    for cid, before in rnd.served.items():
      after = book.items[cid].numbers.get("served") if cid in book.items else None
      if after is None or after < before:
        fell.append(f"{cid} served {before:g} -> "
                    + ("no value" if after is None else f"{after:g}"))
    if fell:
      return False, "functional checks regress: " + ", ".join(fell), False
  else:
    new = [p for p in problems if p not in rnd.problems_before]
    if new:
      return False, "new deliverable problems: " + "; ".join(new), False
    broke = [
        f"{cid} {book.items[cid].status}"
        for cid in rnd.passing_before
        if cid in book.items and book.items[cid].status not in ("pass", "waived")
    ]
    if broke:
      return False, "hard constraints that passed now fail: " + ", ".join(
          broke
      ), False
  improved, worse = [], []
  for cid, before in rnd.baseline.items():
    item = book.items.get(cid)
    after = objectives.get(cid)
    if item is None or after is None:
      worse.append(f"{cid} has no value")
      continue
    verdict = ledger_lib.better(after, before, item.sense or "min")
    if verdict > 0:
      improved.append(f"{cid} {before:g} -> {after:g}")
    elif verdict < 0:
      worse.append(f"{cid} {before:g} -> {after:g}")
  if rnd.kind == "optimize" and worse:
    return False, "objective worse: " + ", ".join(worse), False
  if improved:
    return True, "improved: " + ", ".join(improved), not worse
  return True, "no change in the objective" if rnd.baseline else "passed", False


def completeness_rule(
    rnd: Round,
    keep: bool,
    why: str,
    problems: list[str],
    book: ledger_lib.Ledger,
    after: dict[str, dict[str, float]],
    drop: float,
) -> tuple[bool, str]:
  """Applies the degenerate-solution guard to a round's verdict.

  The more complete of the two versions (before and after the round) is
  kept unless the less complete one passes every hard check. An optimization
  round never keeps a much less complete version. A review or audit round
  that leaves a deliverable much less complete is kept only if every hard
  entry passes; one that `judge` would undo is kept anyway when it made a
  deliverable much more complete, adds no deliverable problem, and the
  version before it failed a hard entry.

  Args:
    rnd: The round, with the measures taken at its start.
    keep: `judge`'s verdict.
    why: `judge`'s reason.
    problems: The deliverable problems after the round.
    book: The ledger, with checks re-run after the round.
    after: The measures after the round.
    drop: The share a measure must fall by to count as a sharp drop.

  Returns:
    (keep, reason).
  """
  if rnd.measures is None:
    return keep, why
  thinner = completeness.drops(rnd.measures, after, drop)
  if keep and thinner:
    fell = "; ".join(thinner.values())
    if rnd.kind == "optimize":
      return False, f"completeness dropped: {fell}"
    failing = [f"{c.id} {c.status}" for c in book.blocking()]
    if failing:
      return False, (
          f"completeness dropped ({fell}) and hard entries fail: "
          + ", ".join(failing)
      )
    return True, f"{why}; completeness dropped ({fell}), every hard entry passes"
  fuller = completeness.drops(after, rnd.measures, drop)
  if not keep and fuller and rnd.kind != "optimize":
    before = [c.id for c in rnd.ledger_state[0].values() if c.blocking]
    new = [p for p in problems if p not in rnd.problems_before]
    if before and not new:
      return True, (
          f"kept the more complete version ({'; '.join(fuller.values())})"
          f" although {why}; before the round {', '.join(before)} failed"
      )
  return keep, why
