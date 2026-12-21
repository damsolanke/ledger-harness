"""Fresh runs: a submitted script is run in a clean copy, as the grader does."""

import asyncio
import json
import os
import pathlib
import subprocess
import sys

import freshrun
import harness
import ifcopenshell
from tests.conftest import Scripted, reply
from tests.ifcs import Model

INSTRUCTION = (
    "Write a script output/solution.py that builds the model. We will run"
    " `python3 output/solution.py` from the task folder; it must write"
    " output/model.ifc and output/reconciliation.json. The building is in"
    " input/clean.ifc."
)
WRITES_BOTH = (
    "import json, shutil\n"
    "shutil.copy('input/clean.ifc', 'output/model.ifc')\n"
    "json.dump({'ok': True}, open('output/reconciliation.json', 'w'))\n"
)
JSON_ONLY = (
    "import json\n"
    "json.dump({'ok': True}, open('output/reconciliation.json', 'w'))\n"
)


def run(agent):
  return asyncio.run(agent.run())


def gate_notes(agent):
  return [m["content"] for m in agent.messages
          if m["role"] == "user" and str(m["content"]).startswith(
              harness.GATE_INTRO)]


def fresh_logs(session):
  return [json.loads(line.split(" ", 2)[2]) for line in session.logs
          if line.startswith("harness: fresh_run {")]


def script_task(task, script):
  """A task whose deliverable is output/solution.py.

  Returns the session, its folder and build(then), a scripted step that
  writes the outputs by hand and the script `script`, as a session that
  built the files interactively does, and then replies with `then`.
  """
  session = task(INSTRUCTION)
  app = pathlib.Path(session.workdir)
  (app / "input").mkdir()
  m = Model()
  m.box("IfcSlab", "Slab", (0, 0, 3), (6, 6, 0.25))
  m.write(app / "input/clean.ifc")

  def build(then, model=None, code=None):
    def step(messages):
      (app / "output").mkdir(exist_ok=True)
      (app / "output/model.ifc").write_bytes(
          model or (app / "input/clean.ifc").read_bytes())
      (app / "output/reconciliation.json").write_text('{"ok": true}')
      (app / "output/solution.py").write_text(code or script)
      return then
    return step

  return session, app, build


def put(app, name, text, then):
  def step(messages):
    (app / name).write_text(text)
    return then
  return step


def test_detects_scripts_the_grader_runs():
  wd = "/app"
  paths = ["/app/output/solution.py", "/app/output/model.ifc",
           "/app/output/reconciliation.json", "/app/output/report.md"]
  text = INSTRUCTION.replace("input/clean.ifc.", "input/clean.ifc. Also"
                             " write output/report.md with your notes.")
  [plan] = freshrun.detect(text, paths, wd)
  assert plan.script == "/app/output/solution.py"
  assert plan.expects == ["/app/output/model.ifc",
                          "/app/output/reconciliation.json"]
  assert plan.command == "python3 output/solution.py" and plan.cwd == "."
  assert plan.check().startswith('#fresh_run {"script": "/app/output/')

  listed = ("Create solution.py in the output folder. The grader executes it"
            " from the output directory:\n- writes output/a.json\n- writes"
            " output/b.csv\n")
  [plan] = freshrun.detect(listed, ["/app/output/solution.py",
                                    "/app/output/a.json",
                                    "/app/output/b.csv"], wd)
  assert plan.expects == ["/app/output/a.json", "/app/output/b.csv"]
  assert plan.cwd == "output" and not plan.command
  assert freshrun.default_command(plan.script, wd, plan.cwd) == (
      "python3 solution.py")

  # outputs stated in the sentences after the one naming the script, and the
  # script's own folder when nothing names an output
  after = ("Your submission is output/solution.py. The grader runs the script"
           " in a clean copy. It writes output/model.ifc.")
  [plan] = freshrun.detect(after, ["/app/output/solution.py",
                                   "/app/output/model.ifc"], wd)
  assert plan.expects == ["/app/output/model.ifc"]
  bare = "Put your script in output/solution.py. We run the script to grade."
  [plan] = freshrun.detect(bare, ["/app/output/solution.py",
                                  "/app/output/table.csv"], wd)
  assert plan.expects == ["/app/output/table.csv"]
  assert "script's folder" in plan.reason

  # a script that is a deliverable but is not described as run is not one
  plain = ("Write your solver to /app/output/submission.py and update the"
           " load table /app/output/loads.csv. Write the summary to"
           " /app/output/summary.txt.")
  assert not freshrun.detect(plain, ["/app/output/submission.py",
                                     "/app/output/loads.csv",
                                     "/app/output/summary.txt"], wd)


def test_a_script_that_writes_its_outputs_passes(task, check_dir):
  session, app, build = script_task(task, WRITES_BOTH)
  agent = Scripted(session, [build(reply("Done."))], check_dir=check_dir)
  run(agent)
  system = agent.prompts[0][0]["content"]
  assert "Submitted scripts." in system
  assert ("output/solution.py (run as `python3 output/solution.py`) must"
          " produce output/model.ifc, output/reconciliation.json") in system
  item = agent.ledger.get("C1")
  assert item.check.startswith("#fresh_run ") and item.origin == "harness"
  assert item.status == "pass", item.detail
  assert "every expected output produced and valid" in item.detail
  assert item.numbers["produced"] == 2 and item.numbers["exit_code"] == 0
  assert agent.gate_rounds == 0
  [log] = fresh_logs(session)
  assert log["passed"] is True and log["rc"] == 0 and log["total_seconds"] > 0
  assert log["outputs"]["output/model.ifc"][0] == "F"
  assert agent.summary()["fresh_run"]["calls"] == 1
  # the copy is gone; only the produced outputs stay for the clash check
  base = pathlib.Path(agent.harness_dir, "fresh")
  assert not list(base.glob("*/run.*"))
  copy = agent.fresh_outputs[str(app / "output/model.ifc")]
  assert pathlib.Path(copy).read_bytes() == (app / "input/clean.ifc").read_bytes()
  # the working copy is untouched
  assert (app / "output/reconciliation.json").read_text() == '{"ok": true}'


def test_a_script_relying_on_a_leftover_file_fails(task, check_dir):
  session, app, build = script_task(task, JSON_ONLY)
  agent = Scripted(
      session,
      [build(reply("Done.")),
       put(app, "output/solution.py", WRITES_BOTH,
           reply(calls=(("bash", {"command": "true"}),))),
       reply("Fixed the script.")],
      check_dir=check_dir,
  )
  final = run(agent)
  [note] = gate_notes(agent)
  assert "output/model.ifc: the script wrote no file at this path" in note
  assert "Fresh run of output/solution.py" in note
  assert agent.ledger.get("C1").status == "pass"
  assert final.startswith("Fixed the script.")
  logs = fresh_logs(session)
  assert [log["passed"] for log in logs] == [False, True]
  assert logs[0]["outputs"]["output/model.ifc"][0] == "M"


def test_a_crashing_script_fails_with_its_stderr(task, check_dir):
  crash = WRITES_BOTH + "raise RuntimeError('beam table not found')\n"
  session, _, build = script_task(task, crash)
  agent = Scripted(session, [build(reply("Done.")), reply("Done again.")],
                   check_dir=check_dir)
  run(agent)
  notes = gate_notes(agent)
  assert notes
  assert "the script exited with code 1" in notes[0]
  assert "The script's stderr ends with:" in notes[0]
  assert "RuntimeError: beam table not found" in notes[0]
  item = agent.ledger.get("C1")
  assert item.status == "fail" and item.numbers["exit_code"] == 1


def test_an_invalid_ifc_from_the_script_fails(task, check_dir):
  session, app, build = script_task(task, WRITES_BOTH)
  f = ifcopenshell.open(str(app / "input/clean.ifc"))
  for place in f.by_type("IfcAxis2Placement3D"):
    if place.RefDirection is not None:
      place.Axis = None  # RefDirection without Axis breaks an EXPRESS rule
  f.write(str(app / "input/clean.ifc"))
  agent = Scripted(session, [build(reply("Done.")), reply("Done again.")],
                   check_dir=check_dir)
  run(agent)
  item = agent.ledger.get("C1")
  assert item.status == "fail"
  assert "output/model.ifc: the IFC file the script wrote fails the schema" \
      " check" in item.detail
  assert str(app / "output/model.ifc") not in agent.fresh_outputs


def test_absolute_paths_into_the_real_folder_are_caught(task, check_dir):
  session, app, build = script_task(task, WRITES_BOTH)
  absolute = WRITES_BOTH.replace("'output/model.ifc'",
                                 repr(str(app / "output/model.ifc")))
  agent = Scripted(
      session,
      [build(reply("Done."), model=b"ISO-10303-21; interactive",
             code=absolute),
       reply("Done again.")],
      check_dir=check_dir)
  run(agent)
  item = agent.ledger.get("C1")
  assert item.status == "fail"
  assert "output/model.ifc: the script wrote no file at this path" in item.detail
  assert "wrote it in the real working directory" in item.detail
  # the interactive file was put back
  assert (app / "output/model.ifc").read_text() == "ISO-10303-21; interactive"


def test_a_clash_check_tests_the_fresh_output(task, check_dir):
  session, app, build = script_task(task, WRITES_BOTH)
  m = Model.load(app / "input/clean.ifc")
  m.box("IfcBeam", "Beam", (0, 0, 2.9), (0.3, 6, 0.5))  # through the slab
  m.write(app / "clashing.ifc")
  clashing = (app / "clashing.ifc").read_bytes()
  (app / "clashing.ifc").unlink()
  directive = "#ifc_clash " + json.dumps(
      {"path": str(app / "output/model.ifc"), "test": "all"})
  agent = Scripted(
      session,
      [build(reply(calls=(("ledger_add", {"text": "No clash", "kind": "hard",
                                          "check": directive}),)),
             model=clashing),
       reply("Done.")],
      check_dir=check_dir,
  )
  run(agent)
  item = agent.ledger.get("C2")
  assert item.status == "pass", item.detail
  assert "the submitted script produced in a clean run" in item.detail
  assert agent.ledger.get("C1").detail.count("differences from your working") == 1


def test_the_switch_turns_fresh_runs_off(task, check_dir):
  session, _, build = script_task(task, JSON_ONLY)
  agent = Scripted(session, [build(reply("Done."))], fresh_run=False,
                   check_dir=check_dir)
  run(agent)
  assert not agent.ledger.items and agent.gate_rounds == 0
  assert "Submitted scripts." not in agent.prompts[0][0]["content"]
  assert not fresh_logs(session)

  code = "import harness; print(harness.FRESH_RUN, harness.FRESH_RUN_SEC)"
  for env, want in (({"HARNESS_FRESH_RUN": "0"}, "False 300.0"),
                    ({"HARNESS_FRESH_RUN_SEC": "60"}, "True 60.0")):
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True,
        cwd=pathlib.Path(harness.__file__).parent,
        env={**{k: v for k, v in os.environ.items()
                if not k.startswith("HARNESS_FRESH")}, **env},
        check=True,
    ).stdout.strip()
    assert out == want


def test_an_audit_runs_the_script_fresh_too(task, check_dir):
  session, _, build = script_task(task, WRITES_BOTH)
  session.instruction += " " + " ".join(
      f"Note {n}: the script reads only the files the task provides."
      for n in range(20))
  assert len(session.instruction) >= harness.LEDGER_MIN_CHARS
  agent = Scripted(
      session,
      [build(reply("Done.")), reply("No requirement beyond the script.")],
      audit_pass=True, review_pass=False, check_dir=check_dir,
  )
  run(agent)
  audits = [json.loads(line.split(" ", 2)[2]) for line in session.logs
            if line.startswith("harness: audit {")]
  assert audits[0]["fresh_runs"] == 1 and audits[0]["new_failing"] == 0
  assert [log["passed"] for log in fresh_logs(session)] == [True, True]
