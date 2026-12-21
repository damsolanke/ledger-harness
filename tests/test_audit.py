"""Audit rounds, with a scripted model on a synthetic layout task.

The task: place two boxes on a line (layout.json) so that nothing overlaps,
the existing duct in inputs/obstacles.json included. The model's own check
compares only the new boxes; the auditor's compares every pair.
"""

import asyncio
import json
import os
import pathlib
import subprocess
import sys
import types

import audit
import harness
import ledger as ledger_lib
from tests.conftest import Scripted, reply

FILLER = " ".join(
    f"Note {n}: every element keeps its position, width and identifier as"
    " listed, and the clearance rules apply to all of them." for n in range(10)
)
OVERLAPS = (
    "def overlaps(b):\n"
    "    return sum(1 for i in range(len(b)) for j in range(i + 1, len(b))\n"
    "               if b[i]['x'] < b[j]['x'] + b[j]['w']\n"
    "               and b[j]['x'] < b[i]['x'] + b[i]['w'])\n"
)
WEAK = (
    "import json\n" + OVERLAPS
    + "b = json.load(open('layout.json'))['boxes']\n"
    "n = overlaps(b)\n"
    "report(n == 0, f'{n} clashes among the new boxes', violations=n)\n"
)
IDS = (
    "import json\n"
    "b = json.load(open('layout.json'))['boxes']\n"
    "report(all('id' in x for x in b), 'every box has an id')\n"
)
STRICT = (
    "import json\n" + OVERLAPS
    + "b = json.load(open('layout.json'))['boxes']\n"
    "b += json.load(open('inputs/obstacles.json'))\n"
    "n = overlaps(b)\n"
    "report(n == 0, f'{n} clashes, existing duct included', violations=n)\n"
)
AUDIT_TEXT = "No box overlaps another box or the existing duct"


def layout_task(task, limit=None):
  session = task("", limit=limit)
  app = pathlib.Path(session.workdir)
  (app / "inputs").mkdir(exist_ok=True)
  (app / "inputs/obstacles.json").write_text(
      json.dumps([{"id": "duct", "x": 0.5, "w": 1}])
  )
  (app / "layout.json").unlink(missing_ok=True)
  session.instruction = (
      f"Place boxes A and B, each 1 m wide, and save the layout to"
      f" {app}/layout.json as {{\"boxes\": [...]}}. No box may overlap"
      " another box or any existing object; the existing objects are listed"
      " in the inputs folder. " + FILLER
  )
  assert len(session.instruction) >= harness.LEDGER_MIN_CHARS
  return session


def layout(a_x, ids=True):
  boxes = [{"id": "A", "x": a_x, "w": 1}, {"id": "B", "x": 3, "w": 1}]
  if not ids:
    boxes = [{k: v for k, v in b.items() if k != "id"} for b in boxes]
  return ("write_file", {"path": "layout.json",
                         "content": json.dumps({"boxes": boxes})})


def first_version():
  return [
      reply(calls=(
          layout(0),  # A overlaps the duct, which the model's check ignores
          ("ledger_add", {"text": "No overlaps", "kind": "hard",
                          "source": "task", "check": WEAK}),
          ("ledger_add", {"text": "Every box has an id", "kind": "hard",
                          "source": "task", "check": IDS}),
      )),
      reply("Done: layout saved, no overlaps."),
  ]


def auditor_finds(check=STRICT, text=AUDIT_TEXT):
  return reply(calls=(("audit_add", {
      "text": text, "source": "task",
      "quote": "No box may overlap another box or any existing object",
      "check": check,
  }),))


def with_usage(step, prompt, completion):
  step.usage = types.SimpleNamespace(
      prompt_tokens=prompt, completion_tokens=completion,
      prompt_tokens_details=types.SimpleNamespace(cached_tokens=0),
  )
  return step


def run(agent):
  return asyncio.run(agent.run())


def auditor_prompts(agent):
  """The prompt of each auditor's first call (one per audit)."""
  return [p for p in agent.prompts
          if p[0]["content"].startswith("You are an independent checking")
          and len(p) == 2]


def audit_logs(session):
  return [json.loads(line.split(" ", 2)[2]) for line in session.logs
          if line.startswith("harness: audit {")]


def make(session, script, **kwargs):
  kwargs.setdefault("audit_pass", True)
  kwargs.setdefault("review_pass", False)
  return Scripted(session, script, **kwargs)


def test_same_requirement_and_new_failures():
  assert audit.same_requirement(
      "No box overlaps another box or the existing duct",
      "no box may overlap another box or the duct",
  )
  assert not audit.same_requirement("Clearance 0.1 m to walls", "Max 4 boxes")
  found, book = ledger_lib.Ledger(), ledger_lib.Ledger()
  for text, status in [(AUDIT_TEXT, "fail"), ("At most 4 boxes", "fail"),
                       ("Ids are unique", "pass"), ("Width 1 m", "error")]:
    found.add(text, check="report(True)").status = status
  assert [c.text for c in audit.new_failures(found, book, 5)] == [
      AUDIT_TEXT, "At most 4 boxes"]
  book.add("No box overlaps another box or the duct", origin="audit")
  book.add("At most 4 boxes", origin="")  # the model's own entry
  assert [c.text for c in audit.new_failures(found, book, 5)] == [
      "At most 4 boxes"]
  assert audit.new_failures(found, ledger_lib.Ledger(), 1)[0].text == AUDIT_TEXT


def test_audit_entries_stay_fixed():
  book = ledger_lib.Ledger()
  item = book.add("No clash", check="report(False)", origin="audit")
  for change in ({"check": "report(True)"}, {"waive_reason": "too strict"},
                 {"kind": "soft"}):
    try:
      book.update(item.id, **change)
    except ledger_lib.LedgerError as exc:
      assert "independent audit" in str(exc)
    else:
      raise AssertionError(f"{change} was allowed")
  assert book.update(item.id, source="task, section 2").source
  assert "[hard, from audit, unchecked" in book.table()


def test_audit_finds_what_the_ledger_missed_and_the_fix_is_kept(
    task, check_dir
):
  session = layout_task(task)
  seen = {}

  def first_audit(messages):
    seen["tools"] = [t["function"]["name"] for t in agent.tools]
    return with_usage(auditor_finds(), 1000, 100)

  agent = make(
      session,
      first_version() + [
          first_audit,
          reply("R1 fails: A overlaps the duct by 0.5 m."),
          reply(calls=(layout(2),)),
          reply("Done: moved A to x = 2 m, clear of the duct."),
          auditor_finds(),  # the second auditor re-checks: passes now
          reply("R1 passes."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  prompts = auditor_prompts(agent)
  assert len(prompts) == 2  # each audit starts a fresh conversation
  sent = json.dumps(prompts[0])
  assert "layout.json" in sent and "No box may overlap" in sent
  assert WEAK.splitlines()[-1] not in sent and "ledger" not in sent.lower()
  assert "audit_add" in seen["tools"] and "ledger_add" not in seen["tools"]
  assert "write_file" not in seen["tools"]
  assert "ledger_add" in [t["function"]["name"] for t in agent.tools]

  added = agent.ledger.get("C3")
  assert added.origin == "audit" and added.kind == "hard"
  assert added.check == STRICT and added.status == "pass"
  assert "existing object" in added.source
  note = [m["content"] for m in agent.messages
          if m["role"] == "user" and "independent audit" in str(m["content"])]
  assert len(note) == 1 and "C3 " + AUDIT_TEXT in note[0]
  assert "1 clashes, existing duct included" in note[0]
  assert [(r["kind"], r["outcome"]) for r in agent.rounds_log] == [
      ("audit", "kept")]
  assert json.loads(pathlib.Path(session.workdir, "layout.json").read_text())[
      "boxes"][0]["x"] == 2

  logs = audit_logs(session)
  assert [(e["round"], e["new_failing"], e["fix"]) for e in logs] == [
      (1, 1, "kept"), (2, 0, "none: nothing new")]
  assert logs[0]["requirements"] == 1 and logs[0]["added"] == ["C3"]
  assert logs[0]["still_failing"] == [] and logs[0]["tokens"] == 1500
  assert agent.tokens["input"] >= 1000 and agent.tokens["output"] >= 100
  assert agent.summary()["audits"] == logs
  assert "independent audits re-derive" in agent.prompts[0][0]["content"]
  assert final.startswith("Done: moved A to x = 2 m")


def test_a_fix_that_breaks_another_check_is_rolled_back(task, check_dir):
  session = layout_task(task)
  agent = make(
      session,
      first_version() + [
          auditor_finds(),
          reply("R1 fails."),
          reply(calls=(layout(2, ids=False),)),  # clears the duct, drops ids
          reply("Done: moved A."),
          reply(calls=(("ledger_update", {"id": "C3",
                                          "waive_reason": "too strict"}),)),
          reply("Done."),
      ],
      check_dir=check_dir,
  )
  run(agent)
  log = agent.rounds_log
  assert log[0]["kind"] == "audit" and log[0]["outcome"] == "reverted"
  assert "C2" in log[0]["reason"]
  saved = json.loads(pathlib.Path(session.workdir, "layout.json").read_text())
  assert saved["boxes"][0] == {"id": "A", "x": 0, "w": 1}
  assert agent.ledger.get("C3").status == "fail"  # kept, still enforced
  gate = [m["content"] for m in agent.messages if m["role"] == "user"
          and str(m["content"]).startswith(harness.GATE_INTRO)]
  assert gate and "C3 [fail]" in gate[0]
  assert "from an independent audit" in gate[0]
  tool_results = [m["content"] for m in agent.messages if m["role"] == "tool"]
  assert any("added by an independent audit" in r for r in tool_results)
  assert agent.gate_rounds == harness.MAX_GATE_ROUNDS
  entry = audit_logs(session)[0]
  assert entry["fix"] == "reverted" and entry["still_failing"] == ["C3"]


def test_an_audit_with_nothing_new_stops_and_cannot_change_files(
    task, check_dir
):
  session = layout_task(task)
  app = pathlib.Path(session.workdir)
  steps = first_version()
  steps[0].calls[0]["arguments"] = json.dumps(layout(2)[1])  # already clear
  agent = make(
      session,
      steps + [
          reply(calls=(
              ("bash", {"command": "echo broken > layout.json"}),
              ("audit_add", {"text": "Every box has an id", "quote": "ids",
                             "check": IDS}),
          )),
          reply("R1 passes."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert len(auditor_prompts(agent)) == 1 and agent.audit_round == 1
  entry = audit_logs(session)[0]
  assert entry["new_failing"] == 0 and entry["fix"] == "none: nothing new"
  assert entry["deliverables_restored"] is True
  assert json.loads((app / "layout.json").read_text())["boxes"][0]["x"] == 2
  assert agent.rounds_log == [] and agent.audit_stopped
  assert all(c.origin == "" for c in agent.ledger.items.values())
  assert final.startswith("Done: layout saved")


def test_audit_skipped_without_time_or_budget(task, check_dir):
  session = layout_task(task, limit=1000)
  steps = first_version()

  def late(messages):
    session.deadline = session.deadline - 1000 + 300  # 300 s left
    return steps[1]

  agent = make(session, [steps[0], late], check_dir=check_dir)
  run(agent)
  assert auditor_prompts(agent) == []
  assert audit_logs(session) == [{"round": 1, "skipped": "too little time"}]

  session = layout_task(task)
  steps = first_version()
  agent = make(
      session,
      [with_usage(steps[0], 700, 20), steps[1]],
      token_budget=1000,
      check_dir=check_dir,
  )
  run(agent)
  assert auditor_prompts(agent) == []
  assert audit_logs(session) == [{"round": 1, "skipped": "finalizing"}]


def test_audit_switch(task, check_dir):
  session = layout_task(task)
  agent = make(session, first_version(), audit_pass=False,
               check_dir=check_dir)
  run(agent)
  assert auditor_prompts(agent) == [] and audit_logs(session) == []
  assert "independent audits" not in agent.prompts[0][0]["content"]
  assert len(agent.prompts) == 2

  code = "import harness; print(harness.AUDIT, harness.AUDIT_ROUNDS)"
  for env, want in (({"HARNESS_AUDIT": "0"}, "False 3"),
                    ({"HARNESS_AUDIT_ROUNDS": "1"}, "True 1")):
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True,
        cwd=pathlib.Path(harness.__file__).parent,
        env={**{k: v for k, v in os.environ.items()
                if not k.startswith("HARNESS_AUDIT")}, **env},
        check=True,
    ).stdout.strip()
    assert out == want
