"""Snapshots, restores and the keep-or-undo rule of guarded rounds."""

import asyncio
import os
import pathlib

import ledger
import rounds


def test_restore_puts_files_folders_and_new_paths_back(task, tmp_path):
  session = task("unused")
  app = session.workdir
  calc = f"{app}/calc/beam.json"
  out = f"{app}/output"
  later = f"{app}/output2/new.csv"
  asyncio.run(session.write_file(calc, '{"cost": 1000}'))
  asyncio.run(session.write_file(f"{out}/a.md", "# A\n"))
  asyncio.run(session.write_file(f"{out}/.hidden", "h"))
  snap = asyncio.run(
      rounds.take(session, [calc, out, later], str(tmp_path / "snap"))
  )
  assert snap.ok, snap.note
  assert [(os.path.basename(p), k) for p, k, _ in snap.entries] == [
      ("beam.json", "F"), ("output", "D"), ("new.csv", "M")
  ]
  asyncio.run(session.write_file(calc, '{"cost": 600}'))
  asyncio.run(session.write_file(f"{out}/a.md", "# changed\n"))
  asyncio.run(session.write_file(f"{out}/extra.md", "made in the round"))
  os.remove(f"{out}/.hidden")
  asyncio.run(session.write_file(later, "x,y\n"))
  ok, bad = asyncio.run(rounds.restore(session, snap))
  assert ok and bad == []
  assert pathlib.Path(calc).read_text() == '{"cost": 1000}'
  assert sorted(os.listdir(out)) == [".hidden", "a.md"]
  assert pathlib.Path(f"{out}/a.md").read_text() == "# A\n"
  assert not os.path.exists(later)


def test_snapshot_refuses_large_paths_and_system_folders(task, tmp_path):
  session = task("unused")
  big = f"{session.workdir}/big.bin"
  asyncio.run(session.write_file(big, b"\0" * 300_000))
  snap = asyncio.run(
      rounds.take(session, [big], str(tmp_path / "snap"), max_bytes=100_000)
  )
  assert not snap.ok and "size" in snap.note
  assert not asyncio.run(
      rounds.take(session, ["/etc/hosts", "/usr/bin"], str(tmp_path / "s2"))
  ).ok
  assert not rounds.allowed("/tmp/harness/checks/C1.py")
  assert rounds.allowed("/app/output/report.docx")


def test_check_paths_finds_the_files_checks_read():
  book = ledger.Ledger()
  book.add("A", check="import json\nd = json.load(open('calc/beam.json'))\n"
                      "report(d['r'] < 1)")
  book.add("B", check="import pandas as pd\n"
                      "t = pd.read_excel('/app/output/schedule.xlsx')\n"
                      "report(len(t) > 0, 'rows')")
  book.add("C", check="report(True, 'units: kN/m')")  # a slash, not a path
  book.add("D", check="report(True")  # does not parse
  book.add("E", check="open('/etc/passwd'); report(True)")
  paths = rounds.check_paths(book, "/app")
  assert paths[:2] == ["/app/calc/beam.json", "/app/output/schedule.xlsx"]
  assert "/etc/passwd" not in paths
  assert all(p.startswith("/") for p in paths)


def opt_round(baseline, kind="optimize", passing=("C1",), problems=()):
  return rounds.Round(
      kind=kind, number=1, snapshot=rounds.Snapshot("/x", [], True),
      ledger_state=None, summary_before="before", end_left=None,
      problems_before=list(problems), passing_before=list(passing),
      baseline=dict(baseline),
  )


def book_with(hard_status="pass", cost=800.0, sense="min"):
  book = ledger.Ledger()
  hard = book.add("capacity >= demand", "hard", check="x")
  hard.status = hard_status
  obj = book.add("cost", "objective", check="x", sense=sense)
  obj.status, obj.numbers = "pass", {"objective": cost}
  return book


def test_judge_optimize_rounds():
  rnd = opt_round({"C2": 1000.0})
  book = book_with(cost=800.0)
  keep, why, improved = rounds.judge(rnd, [], book, book.objectives())
  assert keep and improved and "C2 1000 -> 800" in why
  book = book_with(cost=1200.0)
  keep, why, _ = rounds.judge(rnd, [], book, book.objectives())
  assert not keep and "objective worse" in why
  book = book_with(hard_status="fail", cost=500.0)
  keep, why, _ = rounds.judge(rnd, [], book, book.objectives())
  assert not keep and "C1 fail" in why
  book = book_with(cost=800.0)
  keep, why, _ = rounds.judge(rnd, ["/app/r.docx: missing"], book, {})
  assert not keep and "deliverable problems" in why
  keep, why, _ = rounds.judge(rnd, [], book, {})
  assert not keep and "C2 has no value" in why
  book = book_with(cost=1200.0, sense="max")
  keep, _, improved = rounds.judge(rnd, [], book, book.objectives())
  assert keep and improved
  book = book_with(cost=1000.0)
  keep, why, improved = rounds.judge(rnd, [], book, book.objectives())
  assert keep and not improved and "no change" in why


def test_judge_review_rounds_reject_only_regressions():
  rnd = opt_round({}, kind="review", problems=["/app/b.csv: missing"])
  book = book_with()
  book.add("new requirement from the review", "hard", check="x").status = "fail"
  keep, _, _ = rounds.judge(rnd, ["/app/b.csv: missing"], book, {})
  assert keep  # a new failing entry is left to the gate
  keep, why, _ = rounds.judge(rnd, ["/app/a.md: empty"], book, {})
  assert not keep and "new deliverable problems" in why
  book = book_with(hard_status="error")
  keep, why, _ = rounds.judge(rnd, [], book, {})
  assert not keep and "C1 error" in why
