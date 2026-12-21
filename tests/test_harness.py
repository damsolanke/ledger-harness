"""The harness loop with a scripted model on synthetic tasks."""

import asyncio
import json
import sys

import docx
import harness
from tests.conftest import Scripted, reply

LONG_TAIL = " ".join(
    f"Requirement {n}: state the governing load combination and its source."
    for n in range(1, 16)
)


def run(agent):
  return asyncio.run(agent.run())


def gate_notes(agent):
  return [
      m["content"]
      for m in agent.messages
      if m["role"] == "user" and str(m["content"]).startswith(harness.GATE_INTRO)
  ]


def test_smoke_prompt_finishes_without_gate_rounds(task, check_dir):
  session = task(
      "Create a file named `hello.txt` in the current working directory"
      " (`/app`) whose entire content is the single line:\n\nHELLO\n\nDo not"
      " create any other files. When the file exists, reply with the word"
      " done and stop."
  )
  agent = Scripted(
      session,
      [
          reply(calls=(("write_file", {"path": "hello.txt",
                                       "content": "HELLO\n"}),)),
          reply("done"),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  system = agent.prompts[0][0]["content"]
  assert 'f"max demand/capacity {max_ratio:.2f}"' in system
  assert "{{" not in system and "}}" not in system
  assert (session._path("hello.txt").read_text()) == "HELLO\n"
  assert agent.gate_rounds == 0
  status_reads = [c for c in session.commands if c.lstrip().startswith("for p in")]
  assert len(status_reads) == 2  # setup and gate; the summary reuses the gate's
  assert final.startswith("done")
  assert "Deliverable files:" in final and "hello.txt (6 bytes)" in final


def test_missing_deliverable_sends_the_model_back(task, check_dir):
  session = task("")
  memo = f"{session.workdir}/output/memo.txt"
  session.instruction = (
      f"Write the summary memo to {memo}. It must state the total load."
  )
  agent = Scripted(
      session,
      [
          reply("All done."),
          reply(calls=(("write_file", {"path": memo,
                                       "content": "Total load: 42 kN\n"}),)),
          reply("Wrote the memo with the total load (42 kN)."),
      ],
      use_ledger=False,
      check_dir=check_dir,
  )
  final = run(agent)
  notes = gate_notes(agent)
  assert agent.gate_rounds == 1 and len(notes) == 1
  assert f"{memo}: missing" in notes[0]
  assert final.startswith("Wrote the memo")
  assert len(agent.prompts) == 3


def test_failing_hard_constraint_blocks_until_fixed(task, check_dir):
  session = task("Size the beam and save calc/beam.json with the ratio.")
  check = (
      "import json\n"
      "r = json.load(open('calc/beam.json'))['ratio']\n"
      "report(r <= 1.0, f'ratio {r}', ratio=r)\n"
  )
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("write_file", {"path": "calc/beam.json",
                              "content": '{"ratio": 1.3}'}),
              ("ledger_add", {"text": "Demand/capacity ratio <= 1.0",
                              "kind": "hard", "source": "task",
                              "check": check}),
          )),
          reply("Done."),
          reply(calls=(("write_file", {"path": "calc/beam.json",
                                       "content": '{"ratio": 0.8}'}),)),
          reply("Done: ratio 0.8 after upsizing the section."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  tool_results = [
      m["content"] for m in agent.prompts[1] if m["role"] == "tool"
  ]
  assert any("recorded C1 (hard); check fail: ratio 1.3" in t
             for t in tool_results)
  notes = gate_notes(agent)
  assert len(notes) == 1 and "C1 [fail] Demand/capacity ratio <= 1.0" in notes[0]
  assert agent.ledger.get("C1").status == "pass"
  assert final.startswith("Done: ratio 0.8")


def test_waived_constraint_does_not_block(task, check_dir):
  session = task("Check the clearance and report it.")
  agent = Scripted(
      session,
      [
          reply(calls=(("ledger_add", {"text": "Clearance >= 600 mm",
                                       "kind": "hard",
                                       "check": "report(False, '450 mm')"}),)),
          reply(calls=(("ledger_update", {
              "id": "C1",
              "waive_reason": "The task sets 450 mm for this corridor.",
          }),)),
          reply("Clearance is 450 mm, the corridor value the task sets."),
      ],
      check_dir=check_dir,
  )
  run(agent)
  assert agent.gate_rounds == 0
  assert agent.ledger.get("C1").status == "waived"


def test_gate_gives_way_when_time_is_short(task, check_dir):
  session = task("", limit=100)
  session.instruction = f"Write {session.workdir}/output/memo.md."
  agent = Scripted(session, [reply("Done.")], check_dir=check_dir)
  run(agent)
  assert agent.gate_rounds == 0
  assert any(log.startswith("harness: gate skipped") for log in session.logs)


def test_gate_rounds_are_capped(task, check_dir):
  session = task("")
  session.instruction = f"Write {session.workdir}/output/table.csv."
  agent = Scripted(
      session, [reply("Done.")] * (harness.MAX_GATE_ROUNDS_MISSING + 1),
      use_ledger=False, check_dir=check_dir
  )
  run(agent)
  # the deliverable never appears, so the gate keeps refusing past its usual
  # rounds, up to the limit for missing deliverables
  assert agent.gate_rounds == harness.MAX_GATE_ROUNDS_MISSING
  assert len(agent.prompts) == harness.MAX_GATE_ROUNDS_MISSING + 1


def test_gate_rounds_are_capped_when_nothing_is_missing(task, check_dir, monkeypatch):
  session = task("")
  session.instruction = f"Write {session.workdir}/output/table.csv."
  monkeypatch.setattr(harness, "MAX_GATE_ROUNDS_MISSING", harness.MAX_GATE_ROUNDS)
  agent = Scripted(
      session, [reply("Done.")] * 6, use_ledger=False, check_dir=check_dir
  )
  run(agent)
  assert agent.gate_rounds == harness.MAX_GATE_ROUNDS


def test_long_task_with_empty_ledger_is_asked_once(task, check_dir):
  session = task("")
  out = f"{session.workdir}/output/basis.txt"
  session.instruction = f"Write the design basis to {out}. " + LONG_TAIL
  assert len(session.instruction) >= harness.LEDGER_MIN_CHARS
  agent = Scripted(
      session,
      [
          reply(calls=(("write_file", {"path": out, "content": "Basis\n"}),)),
          reply("Done."),
          reply("Done again."),
      ],
      review_pass=False,
      check_dir=check_dir,
  )
  final = run(agent)
  notes = gate_notes(agent)
  assert len(notes) == 1 and harness.EMPTY_LEDGER in notes[0]
  assert final.startswith("Done again.")


def test_docx_skeleton_must_be_replaced(task, check_dir):
  session = task("")
  report = f"{session.workdir}/output/report.docx"
  session.instruction = f"Save the settlement report as {report}."
  write_docx = (
      f"{sys.executable} -c \"import docx; d = docx.Document();"
      f" d.add_paragraph('Settlement 18 mm'); d.save('{report}')\""
  )
  agent = Scripted(
      session,
      [
          reply("Done."),
          reply(calls=(("bash", {"command": write_docx}),)),
          reply("Saved the report."),
      ],
      use_ledger=False,
      check_dir=check_dir,
  )
  run(agent)
  system = agent.prompts[0][0]["content"]
  assert f"- {report} [placeholder skeleton]" in system
  assert 'f"max demand/capacity {max_ratio:.2f}"' not in system  # ledger off
  notes = gate_notes(agent)
  assert len(notes) == 1 and "still the placeholder skeleton" in notes[0]
  assert docx.Document(report).paragraphs[0].text == "Settlement 18 mm"


def test_the_last_deliverable_cannot_be_removed(task, check_dir):
  session = task("")
  target = f"{session.workdir}/output/takeoff.csv"
  session.instruction = f"Write the device counts to {target}."
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("deliverables", {"action": "remove", "path": target,
                                "reason": "cannot read the drawings"}),
          )),
          reply(calls=(("write_file", {"path": "output/takeoff.csv",
                                       "content": "device,count\nsmoke,4\n"}),)),
          reply("Done."),
      ],
      use_ledger=False,
      check_dir=check_dir,
  )
  run(agent)
  assert target in agent.tracker.items and target not in agent.tracker.removed
  assert any("last deliverable left" in str(m.get("content", ""))
             for m in agent.prompts[1] if m.get("role") == "tool")


def test_deliverables_tool_adds_and_removes(task, check_dir):
  session = task("")
  wrong = f"{session.workdir}/output/ref.pdf"
  session.instruction = f"Write the review to {wrong}."
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("deliverables", {"action": "add", "path": "output/review.md"}),
              ("deliverables", {"action": "remove", "path": wrong,
                                "reason": "the task references this file"}),
          )),
          reply(calls=(("write_file", {"path": "output/review.md",
                                       "content": "# Review\n"}),)),
          reply("Done."),
      ],
      use_ledger=False,
      check_dir=check_dir,
  )
  run(agent)
  assert wrong in agent.tracker.removed
  assert f"{session.workdir}/output/review.md" in agent.tracker.items
  assert agent.gate_rounds == 0
  summary = [log for log in session.logs if log.startswith("harness: summary")]
  assert summary and json.loads(summary[-1].split(" ", 2)[2])["removed"]
