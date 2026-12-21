"""Constraint ledger entries and check runs in a local stand-in container."""

import asyncio

import ledger
import pytest


def run(session, book, ids=None, timeout_sec=30):
  return asyncio.run(ledger.run_checks(session, book, ids, timeout_sec))


def test_entries_get_ids_and_are_validated():
  book = ledger.Ledger()
  a = book.add("Footing bearing pressure <= 150 kPa", "hard", "geotech 4.2")
  b = book.add("Minimize steel tonnage", "objective")
  assert (a.id, b.id) == ("C1", "C2")
  with pytest.raises(ledger.LedgerError):
    book.add("", "hard")
  with pytest.raises(ledger.LedgerError):
    book.add("Something", "mandatory")
  with pytest.raises(ledger.LedgerError):
    book.get("C9")
  assert [c.id for c in book.blocking()] == ["C1"]


def test_update_clears_results_and_waive_unblocks():
  book = ledger.Ledger()
  c = book.add("Deflection <= L/360", "hard", check="report(True)")
  c.status, c.detail = "pass", "ok"
  book.update("C1", check="report(False, 'too soft')")
  assert c.status == "unchecked" and c.detail == ""
  book.update("C1", waive_reason="The span is cantilevered; L/180 governs.")
  assert c.status == "waived" and not c.blocking
  with pytest.raises(ledger.LedgerError):
    book.remove("C1", "")
  book.remove("C1", "duplicate of C2")
  assert book.items == {} and book.removed == {"C1": "duplicate of C2"}


def test_checks_pass_fail_and_report_values(task, check_dir):
  session = task("unused")
  asyncio.run(session.write_file("calc/beam.json", '{"ratio": 0.82}'))
  book = ledger.Ledger(check_dir)
  ok = book.add(
      "Demand/capacity ratio <= 1.0",
      check=(
          "import json\n"
          "r = json.load(open('calc/beam.json'))['ratio']\n"
          "report(r <= 1.0, f'ratio {r:.2f}', ratio=r)\n"
      ),
  )
  bad = book.add(
      "Demand/capacity ratio <= 0.8",
      check=(
          "import json\n"
          "r = json.load(open('calc/beam.json'))['ratio']\n"
          "report(r <= 0.8, f'ratio {r:.2f} over 0.80', ratio=r)\n"
      ),
  )
  run(session, book)
  assert (ok.status, ok.detail, ok.values) == (
      "pass", "ratio 0.82", {"ratio": "0.82"}
  )
  assert bad.status == "fail" and "over 0.80" in bad.detail
  assert [c.id for c in book.blocking()] == [bad.id]


def test_broken_checks_are_errors_not_passes(task, check_dir):
  session = task("unused")
  book = ledger.Ledger(check_dir)
  raises = book.add("A", check="open('missing.csv')\nreport(True)")
  silent = book.add("B", check="x = 1 + 1")
  syntax = book.add("C", check="report(True")
  slow = book.add("D", check="import time\ntime.sleep(5)\nreport(True)")
  exits = book.add("E", check="import sys\nreport(True, 'fine')\nsys.exit(0)")
  unchecked = book.add("F")
  run(session, book, timeout_sec=2)
  assert raises.status == "error" and "missing.csv" in raises.detail
  assert silent.status == "error" and "never called report" in silent.detail
  assert syntax.status == "error" and "SyntaxError" in syntax.detail
  assert slow.status == "error" and "past 2 s" in slow.detail
  assert exits.status == "pass"
  assert unchecked.status == "unchecked" and unchecked.blocking


def test_selected_ids_only(task, check_dir):
  session = task("unused")
  book = ledger.Ledger(check_dir)
  a = book.add("A", check="report(True)")
  b = book.add("B", check="report(True)")
  ran = run(session, book, ["C2"])
  assert [c.id for c in ran] == ["C2"]
  assert a.status == "unchecked" and b.status == "pass"


def test_parse_result_without_verdict():
  assert ledger.parse_result("bash: python3: command not found")[0] == "error"
  status, detail, _ = ledger.parse_result(
      'noise\n@@LEDGER@@{"pass": false, "detail": "x"}\n'
  )
  assert (status, detail) == ("fail", "x")


def test_table_lists_state():
  book = ledger.Ledger()
  book.add("Clearance >= 600 mm", "hard", "spec 23 05 00", check="report(1)")
  book.add("Prefer one pipe size", "soft")
  text = book.table()
  assert "C1 [hard, unchecked, check set] Clearance >= 600 mm" in text
  assert "(source: spec 23 05 00)" in text
  assert "C2 [soft, unchecked, no check]" in text


def test_objective_values_come_from_the_check(task, check_dir):
  session = task("unused")
  book = ledger.Ledger(check_dir)
  named = book.add("Steel cost", "objective",
                   check="report(True, 'cost 1250', objective=1250, n=3)")
  single = book.add("Mass", "objective", sense="max",
                    check="report(True, 'mass', kg='12.5', ok=True)")
  odd = book.add("Ratio", "objective",
                 check="report(True, 'r', r=float('nan'), label='x')")
  broken = book.add("Broken", "objective", check="1 / 0")
  run(session, book)
  assert named.objective_value == 1250.0 and named.numbers["n"] == 3.0
  assert single.sense == "max" and single.objective_value == 12.5
  assert "ok" not in single.numbers  # booleans are not values
  assert odd.objective_value is None and odd.numbers == {}
  assert broken.status == "error" and broken.objective_value is None
  assert book.objectives() == {named.id: 1250.0, single.id: 12.5}
  assert "= 1250" in book.table() and "objective (max)" in book.table()
  with pytest.raises(ledger.LedgerError):
    book.add("Cost", "objective", sense="lowest")
  assert book.add("Clearance", "hard", sense="max").sense == ""


def test_frozen_ledger_keeps_hard_and_objective_entries_fixed():
  book = ledger.Ledger()
  hard = book.add("Capacity >= demand", "hard", check="report(True)")
  obj = book.add("Cost", "objective", check="report(True, objective=1)")
  soft = book.add("Prefer one size", "soft")
  saved = book.state()
  book.frozen = "an optimization round runs"
  for change in (
      dict(check="report(True)  # weaker"),
      dict(waive_reason="no longer needed"),
      dict(kind="soft"),
      dict(text="Capacity >= 0.9 demand"),
  ):
    with pytest.raises(ledger.LedgerError, match="stay fixed"):
      book.update(hard.id, **change)
  with pytest.raises(ledger.LedgerError):
    book.update(obj.id, sense="max")
  with pytest.raises(ledger.LedgerError):
    book.remove(hard.id, "duplicate")
  book.update(hard.id, source="spec 4.2")  # a source note is not a change
  book.update(hard.id, check="report(True)")  # the same check is no change
  book.update(soft.id, text="Prefer two sizes at most")
  added = book.add("New clearance", "hard")
  assert added.id == "C4"
  book.frozen = ""
  book.restore(saved)
  assert list(book.items) == ["C1", "C2", "C3"]
  assert book.items["C3"].text == "Prefer one size"
  assert book.add("Next", "soft").id == "C4"
