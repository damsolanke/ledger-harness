"""Optimization after feasibility, with a scripted model on a synthetic design task.

The task: choose a beam size, write design.json with its capacity and cost.
Capacity must reach 100 kN (hard); cost is minimized (objective).
"""

import asyncio
import json
import pathlib

import harness
from tests.conftest import Scripted, reply

TASK = "Choose the beam size for a 100 kN demand at least cost; save design.json."
HARD = (
    "import json\n"
    "d = json.load(open('design.json'))\n"
    "report(d['capacity'] >= 100, f\"capacity {d['capacity']} kN\")\n"
)
COST = (
    "import json\n"
    "d = json.load(open('design.json'))\n"
    "report(True, f\"cost {d['cost']}\", objective=d['cost'])\n"
)


def design(capacity, cost):
  return ("write_file", {
      "path": "design.json",
      "content": json.dumps({"capacity": capacity, "cost": cost}),
  })


def setup_steps():
  return [
      reply(calls=(
          design(120, 1000),
          ("ledger_add", {"text": "Capacity >= 100 kN", "kind": "hard",
                          "source": "task", "check": HARD}),
          ("ledger_add", {"text": "Total cost", "kind": "objective",
                          "sense": "min", "source": "task", "check": COST}),
      )),
      reply("Done: W12 beam, capacity 120 kN, cost 1000."),
  ]


def run(agent):
  return asyncio.run(agent.run())


def opt_notes(agent):
  return [
      m["content"] for m in agent.messages
      if m["role"] == "user" and "Optimization round" in str(m["content"])
  ]


def saved(session):
  return json.loads(pathlib.Path(session.workdir, "design.json").read_text())


def test_improvement_is_kept_and_a_round_without_gain_ends_it(task, check_dir):
  session = task(TASK)
  agent = Scripted(
      session,
      setup_steps() + [
          reply(calls=(design(105, 800),)),
          reply("Done: W10 beam, capacity 105 kN, cost 800."),
          reply("No safe improvement left: W10 beam, cost 800."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  notes = opt_notes(agent)
  assert len(notes) == 2
  assert "Optimization round 1 of 2" in notes[0] and "now 1000" in notes[0]
  assert "round 2 of 2" in notes[1] and "C2 1000 -> 800" in notes[1]
  assert [r["outcome"] for r in agent.rounds_log] == ["kept", "kept"]
  assert saved(session) == {"capacity": 105, "cost": 800}
  assert final.startswith("No safe improvement left")
  assert agent.ledger.frozen == "" and agent.round is None


def test_a_change_that_breaks_a_hard_constraint_is_undone(task, check_dir):
  session = task(TASK)
  agent = Scripted(
      session,
      setup_steps() + [
          reply(calls=(design(90, 600),)),
          reply("Done: W8 beam, cost 600."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  log = agent.rounds_log
  assert len(log) == 1 and log[0]["outcome"] == "reverted"
  assert "C1 fail" in log[0]["reason"] and log[0]["restored"] is True
  assert saved(session) == {"capacity": 120, "cost": 1000}
  assert final.startswith("Done: W12 beam, capacity 120 kN, cost 1000.")
  assert session.final_message.startswith("Done: W12 beam")
  assert agent.ledger.get("C1").status == "pass"
  assert len(opt_notes(agent)) == 1  # no second round after an undo


def test_a_worse_objective_is_undone(task, check_dir):
  session = task(TASK)
  agent = Scripted(
      session,
      setup_steps() + [
          reply(calls=(design(150, 1300),)),
          reply("Done: W14 beam, cost 1300."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.rounds_log[0]["outcome"] == "reverted"
  assert "objective worse" in agent.rounds_log[0]["reason"]
  assert saved(session)["cost"] == 1000
  assert final.startswith("Done: W12 beam")


def test_hard_constraints_are_frozen_during_the_round(task, check_dir):
  session = task(TASK)
  agent = Scripted(
      session,
      setup_steps() + [
          reply(calls=(("ledger_update", {
              "id": "C1", "check": "report(True, 'relaxed')"}),)),
          reply("No safe improvement left."),
      ],
      check_dir=check_dir,
  )
  run(agent)
  results = [m["content"] for m in agent.messages if m["role"] == "tool"]
  assert any("stay fixed while an optimization round runs" in r
             for r in results)
  assert agent.ledger.get("C1").check == HARD


def test_round_out_of_time_is_verified_and_undone(task, check_dir):
  session = task(TASK, limit=2000)

  def change_then_stall(messages):
    session.deadline -= 250  # the round's 200 s run out during this step
    return reply(calls=(design(80, 500),))

  agent = Scripted(
      session,
      setup_steps() + [change_then_stall, reply("Still working.")],
      check_dir=check_dir,
  )
  final = run(agent)
  log = agent.rounds_log
  assert log[0]["ended_by"] == "time" and log[0]["outcome"] == "reverted"
  assert saved(session)["cost"] == 1000
  assert final.startswith("Done: W12 beam")
  assert agent.finish_margin == agent.base_margin


def test_round_out_of_time_keeps_a_passing_improvement(task, check_dir):
  session = task(TASK, limit=2000)

  def change_then_stall(messages):
    session.deadline -= 250
    return reply(calls=(design(110, 900),))

  agent = Scripted(
      session,
      setup_steps() + [
          change_then_stall,
          reply("Done: W11 beam, capacity 110 kN, cost 900."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.rounds_log[0]["outcome"] == "kept"
  assert saved(session)["cost"] == 900
  assert "time for this round is up" in agent.prompts[-1][-1]["content"]
  assert final.startswith("Done: W11 beam")


def test_no_round_when_off_unmeasured_or_short_of_time(task, check_dir):
  session = task(TASK)
  agent = Scripted(session, setup_steps(), optimize=False, check_dir=check_dir)
  run(agent)
  assert agent.rounds_log == [] and not opt_notes(agent)

  session = task(TASK)
  steps = setup_steps()
  steps[0].calls[2]["arguments"] = json.dumps({
      "text": "Total cost", "kind": "objective", "check": "report(True, 'ok')"
  })
  agent = Scripted(session, steps, check_dir=check_dir)
  run(agent)
  assert agent.rounds_log == []
  assert any("no objective has a measured value" in log for log in session.logs)

  session = task(TASK, limit=300)

  def late_answer(messages):
    session.deadline = session.deadline - 300 + 100  # 100 s left
    return reply("Done: W12 beam, cost 1000.")

  steps = setup_steps()
  agent = Scripted(session, [steps[0], late_answer], check_dir=check_dir)
  run(agent)
  assert agent.rounds_log == []
  assert any("optimize skipped: too little time" in log for log in session.logs)


def test_checks_do_not_rerun_when_nothing_changed(task, check_dir):
  session = task(TASK)
  agent = Scripted(
      session,
      setup_steps()[:1] + [
          reply(calls=(("ledger_check", {}),)),
          reply("Done: W12 beam, cost 1000."),
      ],
      optimize=False,
      check_dir=check_dir,
  )
  run(agent)
  runs = [c for c in session.commands if c.rstrip().endswith("C1.py")]
  assert len(runs) == 2  # ledger_add, then ledger_check; the gate reuses it
  assert harness.CHECK_TIMEOUT_SEC > 0
