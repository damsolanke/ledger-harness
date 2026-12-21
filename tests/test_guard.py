"""Audit first, completeness checks and the degenerate-solution guard.

Two synthetic tasks with a scripted model: a beam design (design.json, with a
cost to minimize) and a routing task (one pipe per consumer of a small IFC
building, saved as output/network.ifc), where a fix can pass the clash rule
by routing almost nothing.
"""

import asyncio
import json
import pathlib
import time

import completeness
import harness
from tests.conftest import Scripted, reply
from tests.ifcs import Model

FILLER = " ".join(
    f"Note {n}: every element keeps its position, size and identifier as"
    " listed, and the rules of the documents apply to all of them."
    for n in range(10)
)


def run(agent):
  return asyncio.run(agent.run())


def make(session, script, **kwargs):
  kwargs.setdefault("audit_pass", True)
  kwargs.setdefault("review_pass", False)
  kwargs.setdefault("ifc_clash", False)
  return Scripted(session, script, **kwargs)


def auditor_prompts(agent):
  return [p for p in agent.prompts
          if p[0]["content"].startswith("You are an independent checking")
          and len(p) == 2]


def audit_logs(session):
  return [json.loads(line.split(" ", 2)[2]) for line in session.logs
          if line.startswith("harness: audit {")]


def user_notes(agent, words):
  return [m["content"] for m in agent.messages
          if m["role"] == "user" and words in str(m["content"])]


def audit_add(text, category, check):
  return reply(calls=(("audit_add", {
      "text": text, "category": category, "source": "task",
      "quote": text, "check": check,
  }),))


# The beam design task ---------------------------------------------------------

def design_task(task, limit=None):
  session = task("", limit=limit)
  session.instruction = (
      "Choose the beam size for a 100 kN demand at least cost, with at least"
      f" three supports, and save {session.workdir}/design.json with capacity,"
      " cost and the list of supports. " + FILLER
  )
  assert len(session.instruction) >= harness.LEDGER_MIN_CHARS
  return session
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
SUPPORTS = (
    "import json\n"
    "n = len(json.load(open('design.json'))['supports'])\n"
    "report(n >= 3, f'{n} supports, at least 3 required', served=n,"
    " required=3)\n"
)


def design(capacity, cost, supports):
  return ("write_file", {"path": "design.json", "content": json.dumps({
      "capacity": capacity, "cost": cost,
      "supports": [f"S{i}" for i in range(supports)]})})


def design_first():
  return reply(calls=(
      design(120, 1000, 4),
      ("ledger_add", {"text": "Capacity >= 100 kN", "kind": "hard",
                      "source": "task", "check": HARD}),
      ("ledger_add", {"text": "Total cost", "kind": "objective",
                      "sense": "min", "source": "task", "check": COST}),
  ))


def test_first_audit_runs_before_optimize_when_time_is_short(task, check_dir):
  session = design_task(task, limit=1000)

  def done(messages):
    # Enough time for one guarded round: the old order spent it optimizing.
    session.deadline = time.monotonic() + 420
    return reply("Done: W12 beam, cost 1000.")

  def auditor_answer(messages):
    session.deadline = time.monotonic() + 120  # the audit took its time
    return reply("R1 functional pass.")

  agent = make(
      session,
      [design_first(), done,
       audit_add("At least three supports", "functional", SUPPORTS),
       auditor_answer],
      check_dir=check_dir,
  )
  run(agent)
  assert len(auditor_prompts(agent)) == 1
  assert agent.audit_log[0]["round"] == 1
  assert agent.audit_log[0]["fix"] == "none: nothing new"
  assert agent.audit_log[0]["categories"] == {"functional": 1}
  assert not user_notes(agent, "Optimization round")
  assert any("optimize skipped" in log for log in session.logs)
  kept = agent.ledger.get(agent.audit_log[0]["functional_kept"][0])
  assert kept.origin == "audit" and kept.category == "functional"
  assert kept.status == "pass" and kept.numbers["served"] == 4
  # The auditor is told to check completeness first, in three categories.
  system = auditor_prompts(agent)[0][0]["content"]
  assert "(a) functional" in system and "leaving out required content" in system
  assert "count the required elements" in system


def test_optimize_round_that_lowers_a_functional_count_is_undone(
    task, check_dir
):
  session = design_task(task)
  agent = make(
      session,
      [design_first(), reply("Done: W12 beam, 4 supports, cost 1000."),
       audit_add("At least three supports", "functional", SUPPORTS),
       reply("R1 functional pass."),
       # the optimization drops a support: still >= 3, but less served
       reply(calls=(design(120, 800, 3),)),
       reply("Done: W12 beam, 3 supports, cost 800.")],
      check_dir=check_dir,
  )
  final = run(agent)
  assert len(user_notes(agent, "Optimization round")) == 1
  log = agent.rounds_log
  assert [(r["kind"], r["outcome"]) for r in log] == [("optimize", "reverted")]
  assert "functional checks regress: C3 served 4 -> 3" in log[0]["reason"]
  saved = json.loads(pathlib.Path(session.workdir, "design.json").read_text())
  assert saved["cost"] == 1000 and len(saved["supports"]) == 4
  assert final.startswith("Done: W12 beam, 4 supports")
  # Nothing changed after the first audit, so no second auditor runs.
  assert len(auditor_prompts(agent)) == 1
  assert audit_logs(session)[-1]["skipped"] == "no change since the last audit"


# The routing task -------------------------------------------------------------

CONSUMERS = 8
PIPES = (
    "text = open('output/network.ifc').read()\n"
    "n = text.count('=IFCPIPESEGMENT(')\n"
    "need = open('inputs/building.ifc').read().count('=IFCFLOWTERMINAL(')\n"
    "report(n >= need, f'{n} of {need} consumers connected', served=n,"
    " required=need)\n"
)
NO_BAD = (
    "text = open('output/network.ifc').read()\n"
    "report(\"'Bad'\" not in text, 'no pipe through the shaft')\n"
)
SAVED = (
    "import os\n"
    "report(os.path.getsize('output/network.ifc') > 0, 'network saved')\n"
)


def routing_task(task):
  session = task("")
  app = pathlib.Path(session.workdir)
  (app / "inputs").mkdir(exist_ok=True)
  m = Model()
  m.box("IfcSlab", "Slab", (0, 0, 3), (10, 10, 0.25))
  for i in range(CONSUMERS):
    m.box("IfcFlowTerminal", f"T{i}", (6, i, 0.5), (0.3, 0.3, 0.3))
  m.write(app / "inputs/building.ifc")
  out = app / "output/network.ifc"
  session.instruction = (
      f"Route a pipe to every consumer of the building in"
      f" {app}/inputs/building.ifc and save the pipe network to {out}. No"
      " pipe may clash with the structure or pass through the shaft. "
      + FILLER
  )
  assert len(session.instruction) >= harness.LEDGER_MIN_CHARS
  return session, out


def network(out, pipes, bad=False, then=None):
  """A scripted step that saves `pipes` pipes (one named Bad) and replies."""
  def step(messages):
    m = Model()
    for i in range(pipes):
      name = "Bad" if bad and i == 0 else f"P{i}"
      m.pipe("IfcPipeSegment", name, (0, i, 1), (1, 0, 0), 0.05, 5)
    out.parent.mkdir(exist_ok=True)
    m.write(out)
    return then or reply(calls=(("bash", {"command": "true"}),))
  return step


def pipe_count(out):
  return out.read_text().count("=IFCPIPESEGMENT(")


def test_an_audit_functional_failure_opens_a_fix_round(task, check_dir):
  session, out = routing_task(task)
  agent = make(
      session,
      [
          network(out, 1, then=reply(calls=(("ledger_add", {
              "text": "Network saved", "kind": "hard", "source": "task",
              "check": SAVED}),))),
          reply("Done: network saved, no clashes."),
          audit_add("Every consumer is connected", "functional", PIPES),
          reply("R1 functional fail: 1 of 8."),
          network(out, CONSUMERS),
          reply("Done: routed all 8 consumers."),
          audit_add("Every consumer is connected", "functional", PIPES),
          reply("R1 functional pass."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  note = user_notes(agent, "independent audit")
  assert len(note) == 1 and "1 of 8 consumers connected" in note[0]
  assert "C2 Every consumer is connected (functional;" in note[0]
  assert "never by removing required content" in note[0]
  assert [(r["kind"], r["outcome"]) for r in agent.rounds_log] == [
      ("audit", "kept")]
  assert pipe_count(out) == CONSUMERS
  added = agent.ledger.get("C2")
  assert added.category == "functional" and added.status == "pass"
  assert [e["new_failing"] for e in audit_logs(session)] == [1, 0]
  assert final.startswith("Done: routed all 8")
  assert "completeness first" in agent.prompts[0][0]["content"]


def test_a_fix_that_drops_most_of_the_model_is_rolled_back(task, check_dir):
  session, out = routing_task(task)
  agent = make(
      session,
      [
          network(out, 7, bad=True, then=reply(calls=(("ledger_add", {
              "text": "Network saved", "kind": "hard", "source": "task",
              "check": SAVED}),))),
          reply("Done: 7 pipes routed."),
          reply(calls=(
              ("audit_add", {"text": "No pipe through the shaft",
                             "category": "safety", "quote": "shaft",
                             "check": NO_BAD}),
              ("audit_add", {"text": "Every consumer is connected",
                             "category": "functional", "quote": "every",
                             "check": PIPES}),
          )),
          reply("R1 safety fail, R2 functional fail."),
          # the "fix" removes the bad pipe and almost everything else
          network(out, 1),
          reply("Done: no pipe through the shaft now."),
      ],
      check_dir=check_dir,
  )
  run(agent)
  log = agent.rounds_log[0]
  assert log["kind"] == "audit" and log["outcome"] == "reverted"
  assert "completeness dropped" in log["reason"]
  assert "elements 7 -> 1" in log["reason"] and "C2 fail" in log["reason"]
  assert pipe_count(out) == 7
  assert agent.guard_log[0]["kept"] is False
  assert agent.summary()["guard"] == agent.guard_log


def test_the_gate_puts_back_a_fuller_version(task, check_dir):
  session, out = routing_task(task)
  agent = make(
      session,
      [
          network(out, CONSUMERS, bad=True, then=reply(calls=(
              ("ledger_add", {"text": "No pipe through the shaft",
                              "kind": "hard", "check": NO_BAD}),
              ("ledger_add", {"text": "Every consumer is connected",
                              "kind": "hard", "check": PIPES}),
          ))),
          reply("Done: 8 pipes."),
          network(out, 2),  # passes the shaft rule by routing almost nothing
          reply("Done: no pipe through the shaft."),
          lambda messages: (
              snapshots.append(pipe_count(out))
              or network(out, 2)(messages)
          ),
          reply("Done: two pipes, on purpose."),
      ],
      audit_pass=False, check_dir=check_dir,
  )
  snapshots = []
  run(agent)
  gates = user_notes(agent, harness.GATE_INTRO)
  assert len(gates) == 3 and "Completeness:" in gates[1]
  assert "elements 8 -> 2" in gates[1]
  assert snapshots == [CONSUMERS]  # the fuller version was back on disk
  assert agent.history[1]["put_back"] == [str(out)]
  # Made thin again: it stays this time, and the model is told.
  assert "Completeness:" not in gates[2] and pipe_count(out) == 2
  assert "much less complete than an earlier version" in gates[2]
  assert agent.guard_log[-1]["kept"] is True
  assert "put_back" not in agent.history[2]


def test_guard_switch_and_drops():
  before = {"a.ifc": {"elements": 10.0}, "r.md": {"bytes": 4000.0,
                                                   "lines": 80.0}}
  assert completeness.drops(before, {"a.ifc": {"elements": 5.0},
                                     "r.md": {"bytes": 2100.0,
                                              "lines": 41.0}}, 0.5) == {}
  got = completeness.drops(before, {"a.ifc": {}, "r.md": {"bytes": 1000.0,
                                                          "lines": 79.0}},
                           0.5)
  assert got == {"a.ifc": "a.ifc: elements 10 -> 0",
                 "r.md": "r.md: bytes 4000 -> 1000"}
  small = {"b.ifc": {"elements": 3.0}}
  assert completeness.drops(small, {"b.ifc": {"elements": 0.0}}, 0.5) == {}
  assert "IFCPIPESEGMENT" in completeness.element_types()
  assert "IFCOPENINGELEMENT" not in completeness.element_types()
