"""Files the task shipped in the deliverable locations: unchanged ones block."""

import asyncio
import json
import pathlib

import deliverables
import harness
from tests.conftest import Scripted, reply
from tests.test_budget import harness_notes, later

STUB = "# submission stub - replace this whole file\nraise SystemExit(1)\n"
REAL = "def solve():\n  return 42\n\nprint(solve())\n"
DATA = "station,load_kn\n" + "".join(f"S{n},{100 + n}\n" for n in range(60))


def run(agent):
  return asyncio.run(agent.run())


def gate_notes(agent):
  return [m["content"] for m in agent.messages
          if m["role"] == "user" and str(m["content"]).startswith(
              harness.GATE_INTRO)]


def shipped_task(task, limit=None):
  """A task whose output folder ships a stub, a data file and a template."""
  session = task("", limit=limit)
  out = pathlib.Path(session.workdir, "output")
  out.mkdir()
  (out / "submission.py").write_text(STUB)
  (out / "loads.csv").write_text(DATA)
  (out / "cover_template.md").write_text("# Cover\n\n" + "Company text. " * 40)
  session.instruction = (
      f"Write your solver to {out}/submission.py and update the load table"
      f" {out}/loads.csv. Write the summary to {out}/summary.txt."
  )
  return session


def write(path, content):
  return ("write_file", {"path": path, "content": content})


def test_baseline_records_wording_size_and_adopts_stubs(task):
  session = shipped_task(task)
  out = f"{session.workdir}/output"
  pathlib.Path(out, ".hidden").write_text("stub")
  pathlib.Path(out, "tiny.cfg").write_text("a=1\n")
  tracker = deliverables.Tracker(skeleton_kinds=frozenset())
  asyncio.run(tracker.prepare(
      session, deliverables.extract(session.instruction, session.workdir)
  ))
  assert set(tracker.baseline) == {
      f"{out}/submission.py", f"{out}/loads.csv", f"{out}/cover_template.md",
      f"{out}/tiny.cfg",
  }
  assert tracker.baseline[f"{out}/submission.py"].worded
  assert not tracker.baseline[f"{out}/loads.csv"].worded
  stub = tracker.items[f"{out}/submission.py"]
  assert stub.existed and "stub or template" in stub.placeholder
  assert tracker.items[f"{out}/loads.csv"].placeholder == ""
  # named like a template: listed although the instruction does not name it
  assert tracker.items[f"{out}/cover_template.md"].origin == "shipped"
  assert f"{out}/tiny.cfg" not in tracker.items
  assert not tracker.items[f"{out}/summary.txt"].existed

  blocking, warnings = tracker.problems()
  assert warnings == []
  assert any(
      b.startswith(f"{out}/submission.py: unchanged since the start, and it"
                   " looks like a placeholder")
      for b in blocking
  )
  assert f"{out}/loads.csv: unchanged since the start: it is still the file" \
      " the task shipped, not your work" in blocking
  table = tracker.table()
  assert f"{out}/submission.py [unchanged since the start, {len(STUB)} bytes," \
      " looks like a placeholder]" in table
  assert f"{out}/loads.csv [unchanged since the start, {len(DATA)} bytes]" \
      in table

  # a file added later takes its starting state from the baseline
  assert tracker.add(f"{out}/tiny.cfg", "cfg", "model")
  assert tracker.items[f"{out}/tiny.cfg"].placeholder == "only 4 bytes"


def test_a_broad_folder_is_not_scanned(task):
  session = task("")
  app = pathlib.Path(session.workdir)
  (app / "template_inputs.txt").write_text("TODO list of the client\n")
  (app / "answer.txt").write_text("placeholder\n")
  session.instruction = f"Write the result to {app}/answer.txt."
  tracker = deliverables.Tracker()
  asyncio.run(tracker.prepare(
      session, deliverables.extract(session.instruction, str(app))
  ))
  assert set(tracker.baseline) == {f"{app}/answer.txt"}
  assert list(tracker.items) == [f"{app}/answer.txt"]
  assert tracker.items[f"{app}/answer.txt"].placeholder


def test_the_gate_refuses_done_while_a_stub_is_unchanged(task, check_dir):
  session = shipped_task(task)
  out = f"{session.workdir}/output"
  agent = Scripted(
      session,
      [
          reply(calls=(write("output/summary.txt", "Result 42.\n"),
                       ("deliverables", {"action": "status"}))),
          reply("Done: summary written."),
          reply(calls=(
              write("output/submission.py", REAL),
              ("deliverables", {"action": "keep", "path": "output/loads.csv",
                                "reason": "the loads did not change"}),
              ("deliverables", {"action": "keep",
                                "path": "output/cover_template.md"}),
              ("deliverables", {"action": "keep",
                                "path": "output/cover_template.md",
                                "reason": "the task supplies the cover page"}),
          )),
          reply("Done: solver and summary written."),
      ],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  final = run(agent)
  system = agent.prompts[0][0]["content"]
  assert 'A file marked "unchanged since the start" came with the task' in system
  assert "submission.py [unchanged since the start" in system

  status = agent.prompts[1][-1]["content"]
  assert "Still open:" in status and "looks like a placeholder" in status

  notes = gate_notes(agent)
  assert len(notes) == 1 and agent.gate_rounds == 1
  assert f"- {out}/submission.py: unchanged since the start, and it looks" \
      " like a placeholder" in notes[0]
  assert f"- {out}/loads.csv: unchanged since the start" in notes[0]
  assert f"- {out}/cover_template.md: unchanged since the start" in notes[0]
  assert "action keep, its path, and the reason" in notes[0]
  assert "summary.txt" not in notes[0]
  assert agent.history[0]["unchanged"] == [
      f"{out}/submission.py", f"{out}/loads.csv", f"{out}/cover_template.md"]

  tools = [m["content"] for m in agent.prompts[3] if m["role"] == "tool"]
  assert any(t.startswith("error: give the reason this file should stay")
             for t in tools)
  assert "kept as shipped (the loads did not change)" in tools[-1]
  assert agent.history[-1]["unchanged"] == []
  assert final.startswith("Done: solver and summary written.")
  assert f"- {out}/submission.py ({len(REAL)} bytes)" in final
  assert f"- {out}/loads.csv ({len(DATA)} bytes, unchanged since the start)" \
      in final
  summary = agent.summary()
  assert summary["unchanged"] == []
  assert summary["kept_as_shipped"] == {
      f"{out}/loads.csv": "the loads did not change",
      f"{out}/cover_template.md": "the task supplies the cover page",
  }
  log = next(l for l in session.logs if l.startswith("harness: deliverables"))
  shipped = json.loads(log.split("deliverables ", 1)[1])["shipped"]
  assert "stub or template" in shipped[f"{out}/submission.py"]


def test_keep_needs_a_shipped_file(task, check_dir):
  session = shipped_task(task)
  agent = Scripted(session, [], use_ledger=False, check_dir=check_dir)
  asyncio.run(agent.setup())
  new = asyncio.run(agent.run_tool("deliverables", {
      "action": "keep", "path": "output/summary.txt", "reason": "not needed"}))
  assert new.startswith("error:") and "did not come with the task" in new
  other = asyncio.run(agent.run_tool("deliverables", {
      "action": "keep", "path": "output/nope.txt", "reason": "x"}))
  assert other.startswith("error:") and "is not in the list" in other


def test_the_gate_round_limit_still_ends_the_run(task, check_dir):
  session = shipped_task(task)
  out = f"{session.workdir}/output"
  agent = Scripted(
      session,
      [reply(calls=(write("output/summary.txt", "Result 42.\n"),))]
      + [reply("Done.")] * (harness.MAX_GATE_ROUNDS_MISSING + 1),
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  final = run(agent)
  assert agent.gate_rounds == harness.MAX_GATE_ROUNDS_MISSING
  assert len(gate_notes(agent)) == harness.MAX_GATE_ROUNDS_MISSING
  assert f"{out}/submission.py ({len(STUB)} bytes, unchanged since the start)" \
      in final
  assert agent.summary()["unchanged"][0] == f"{out}/submission.py"


def test_checkpoints_name_the_unchanged_stub(task, check_dir):
  session = shipped_task(task, limit=1000)
  out = f"{session.workdir}/output"
  noop = ("bash", {"command": "true"})
  agent = Scripted(
      session,
      [
          later(session, 260, reply(calls=(
              write("output/summary.txt", "Result 42.\n"),
              write("output/loads.csv", DATA + "S60,160\n"),
              ("deliverables", {"action": "remove",
                                "path": "output/cover_template.md",
                                "reason": "an input"}),
          ))),
          later(session, 250, reply(calls=(noop,))),
          later(session, 300, reply(calls=(write("output/submission.py", REAL),))),
          reply("Done."),
      ],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  run(agent)
  notes = harness_notes(agent)
  assert len(notes) == 3
  for note in notes[:2]:
    assert f"Still open: {out}/submission.py: unchanged since the start, and" \
        " it looks like a placeholder" in note
    assert "loads.csv" not in note
  assert "Finalize now" in notes[2] and "open:" not in notes[2]
  assert [c["unchanged"] for c in agent.checkpoint_log] == [1, 1, 0]
  assert agent.gate_rounds == 0


def test_the_last_valid_copy_still_comes_back(task, check_dir):
  session = shipped_task(task, limit=1000)
  out = f"{session.workdir}/output"
  agent = Scripted(
      session,
      [
          later(session, 260, reply(calls=(
              write("output/submission.py", REAL),
              write("output/summary.txt", "Result 42.\n"),
              write("output/loads.csv", DATA + "S60,160\n"),
              write("output/cover_template.md", "# Cover\nProject 7.\n"),
          ))),
          reply(calls=(("bash", {"command": ": > output/submission.py"}),)),
          later(session, 700, reply("Done.")),
      ],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  final = run(agent)
  assert pathlib.Path(out, "submission.py").read_text() == REAL
  assert agent.restored == [f"{out}/submission.py"]
  assert f"{out}/submission.py ({len(REAL)} bytes)" in final
