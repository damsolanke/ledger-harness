"""IFC clash checks: the geometry, the harness tool, ledger checks and audits.

Every IFC file here is built in the test (tests/ifcs.py).
"""

import asyncio
import json
import os
import pathlib
import subprocess
import sys

import clash
import harness
import ifcopenshell
import ledger as ledger_lib
import rounds
from tests.conftest import Scripted, reply
from tests.ifcs import Model

FILLER = " ".join(
    f"Note {n}: the new services keep clear of the structure, the existing"
    " equipment and each other, as the coordination rules require."
    for n in range(10)
)


def check(path, **kwargs):
  return clash.check(str(path), **kwargs)


def run(agent):
  return asyncio.run(agent.run())


def test_overlapping_boxes(tmp_path):
  m = Model()
  m.box("IfcWall", "A", (0, 0, 0), (1, 1, 1))
  m.box("IfcWall", "B", (0.5, 0.5, 0.5), (1, 1, 1))
  m.box("IfcWall", "Far", (5, 0, 0), (1, 1, 1))
  r = check(m.write(tmp_path / "m.ifc"))
  assert r.hard == 1 and len(r.clashes) == 1 and r.touching == 0
  hit = r.clashes[0]
  assert abs(hit.depth - 0.5) < 1e-6 and abs(hit.volume - 0.125) < 1e-6
  assert [round(c, 3) for c in hit.where] == [0.75, 0.75, 0.75]
  assert r.pairs_total == 1 and r.complete and not r.failed
  text = r.report()
  assert "1 hard clash(es)" in text and "overlap depth 500.0 mm" in text
  assert "IfcWall 'A' (" in text and hit.a.guid in text and hit.b.guid in text


def test_pipe_through_a_slab_in_millimetres(tmp_path):
  m = Model(unit="mm")
  m.box("IfcSlab", "Slab", (0, 0, 3), (6, 6, 0.25))
  m.pipe("IfcPipeSegment", "CHW", (3, 3, 2), (0, 0, 1), 0.05, 2)
  m.pipe("IfcPipeSegment", "Below", (1, 1, 0), (1, 0, 0), 0.05, 2)
  r = check(m.write(tmp_path / "m.ifc"))
  assert r.hard == 1
  hit = r.clashes[0]
  assert {hit.a.name, hit.b.name} == {"Slab", "CHW"}
  assert 0.09 < hit.depth < 0.101  # the faceted pipe's width, under 100 mm
  x, y, z = hit.where
  assert abs(x - 3) < 0.01 and abs(y - 3) < 0.01 and abs(z - 3.125) < 0.01


def test_clearance_and_touching(tmp_path):
  m = Model()
  m.box("IfcBeam", "B1", (0, 0, 0), (1, 1, 1))
  m.box("IfcDuctSegment", "D1", (1.005, 0, 0), (1, 1, 1))  # 5 mm gap
  m.box("IfcColumn", "C1", (5, 0, 0), (1, 1, 1))
  m.box("IfcColumn", "C2", (6, 0, 0), (1, 1, 1))  # shares a face
  path = m.write(tmp_path / "m.ifc")
  r = check(path, clearance_mm=10)
  assert r.hard == 1 and len(r.clearance) == 1 and not r.clashes
  assert abs(r.clearance[0].distance - 0.005) < 1e-6
  assert r.touching == 1
  assert "gap 5.0 mm" in r.report() and "closer than 10 mm" in r.report()
  r = check(path, clearance_mm=0)
  assert r.hard == 0 and r.touching == 1 and r.pairs_total == 1
  r = check(path, clearance_mm=4)
  assert r.hard == 0


def test_shallow_overlap_counts_as_touching_up_to_the_tolerance(tmp_path):
  m = Model()
  m.box("IfcBeam", "B1", (0, 0, 0), (1, 1, 1))
  m.box("IfcPlate", "P1", (0.9997, 0, 0), (1, 1, 1))  # 0.3 mm overlap
  path = m.write(tmp_path / "m.ifc")
  assert check(path).hard == 0 and check(path).touching == 1
  r = check(path, touch_mm=0.1)
  assert r.hard == 1 and abs(r.clashes[0].depth - 0.0003) < 1e-5


def test_connected_by_design_pairs_are_listed_apart(tmp_path):
  m = Model()
  a = m.pipe("IfcPipeSegment", "P1", (0, 0, 0), (1, 0, 0), 0.05, 1)
  b = m.pipe("IfcPipeSegment", "P2", (0.99, 0, 0), (1, 0, 0), 0.05, 1)
  m.connect_ports(a, b)
  # one system: joined at their ends, and crossing in the middle
  c = m.pipe("IfcPipeSegment", "Q1", (5, 0, 0), (1, 0, 0), 0.05, 2)
  d = m.pipe("IfcPipeSegment", "Q2", (6.98, 0, 0), (1, 0, 0), 0.05, 1)
  e = m.pipe("IfcPipeSegment", "Q3", (6, -1, 0), (0, 1, 0), 0.05, 2)
  m.system("CHW", [c, d, e])
  path = m.write(tmp_path / "m.ifc")
  r = check(path, include_connected=False)
  assert r.hard == 1
  assert {r.clashes[0].a.name, r.clashes[0].b.name} == {"Q1", "Q3"}
  joined = {frozenset((h.a.name, h.b.name)): h.joined for h in r.connected}
  assert joined == {frozenset(("P1", "P2")): "IfcRelConnectsPorts",
                    frozenset(("Q1", "Q2")): "same system, joined at an end"}
  assert "Connected by design, not counted (2" in r.report()
  r = check(path)
  assert r.hard == 3  # counted by default, as the grader counts them


def test_schema_violations_fail_the_check(tmp_path):
  m = Model()
  m.pipe("IfcPipeSegment", "P1", (0, 0, 0), (1, 0, 0), 0.05, 1)
  path = m.write(tmp_path / "ok.ifc")
  assert check(path).schema_violations == 0
  import ifcopenshell
  f = ifcopenshell.open(path)
  for place in f.by_type("IfcAxis2Placement3D"):
    if place.RefDirection is not None:
      place.Axis = None  # RefDirection without Axis breaks an EXPRESS rule
  bad = str(tmp_path / "bad.ifc")
  f.write(bad)
  r = check(bad)
  assert r.schema_violations > 0
  assert "INVALID IFC" in r.brief() and "schema/EXPRESS" in r.summary()
  assert check(bad, validate=False).schema_violations == -1


def test_a_schema_check_that_cannot_run_is_reported(tmp_path, monkeypatch):
  m = Model()
  m.pipe("IfcPipeSegment", "P1", (0, 0, 0), (1, 0, 0), 0.05, 1)
  path = m.write(tmp_path / "ok.ifc")
  import ifcopenshell.validate

  def broken(*args, **kwargs):
    raise ModuleNotFoundError("No module named '_pytest'")

  monkeypatch.setattr(ifcopenshell.validate, "validate", broken)
  r = check(path)
  assert r.schema_violations == -1
  assert "schema check did not run" in r.brief() and "_pytest" in r.brief()


def test_the_runtime_requirements_cover_the_express_rule_checker():
  reqs = pathlib.Path(__file__).parent.parent / "requirements.txt"
  names = {line.split("==")[0].strip().lower()
           for line in reqs.read_text().splitlines()
           if line.strip() and not line.startswith("#")}
  assert "pytest" in names


def test_an_element_without_geometry_is_reported(tmp_path):
  m = Model()
  m.box("IfcWall", "A", (0, 0, 0), (1, 1, 1))
  m.box("IfcWall", "B", (0.5, 0, 0), (1, 1, 1))
  bad = m.broken("IfcWall", "Broken", (10, 0, 0))
  r = check(m.write(tmp_path / "m.ifc"))
  assert r.hard == 1
  assert r.failed == [("IfcWall", "Broken", bad.GlobalId,
                       "the geometry kernel produced no mesh")]
  assert "1 element(s) produced no geometry" in r.report()


def test_open_meshes(tmp_path):
  m = Model()

  def sheet(name, z):
    f = m.f
    points = f.createIfcCartesianPointList3D(
        [(-0.5, -0.5, z), (1.5, -0.5, z), (1.5, 1.5, z), (-0.5, 1.5, z)])
    faces = f.createIfcTriangulatedFaceSet(
        points, None, False, [(1, 2, 3), (1, 3, 4)], None)
    rep = f.createIfcShapeRepresentation(m.body, "Body", "Tessellation",
                                         [faces])
    return m.add("IfcPlate", name, m._place((0, 0, 0)),
                 f.createIfcProductDefinitionShape(None, None, [rep]))

  m.box("IfcWall", "Box", (0, 0, 0), (1, 1, 1))
  sheet("cut", 0.5)
  sheet("on top", 1.0)
  r = check(m.write(tmp_path / "m.ifc"))
  assert r.open_meshes == 2 and r.touching == 1
  assert [(h.b.name if h.a.name == "Box" else h.a.name) for h in r.clashes] == [
      "cut"]
  assert abs(r.clashes[0].depth - 0.5) < 1e-6
  assert "depth estimated" in r.report()


def test_only_new_and_changed_elements_are_tested_by_default(tmp_path):
  m = Model()
  m.box("IfcBeam", "Old1", (0, 0, 0), (1, 1, 1))
  m.box("IfcBeam", "Old2", (0.5, 0, 0), (1, 1, 1))  # an existing clash
  moved = m.box("IfcColumn", "Moved", (5, 0, 0), (1, 1, 1))
  m.box("IfcColumn", "Fixed", (7, 0, 0), (1, 1, 1))
  start = clash.fingerprints(ifcopenshell.open(m.write(tmp_path / "a.ifc")))
  moved.ObjectPlacement.RelativePlacement.Location.Coordinates = (6.5, 0.0,
                                                                  0.0)
  m.pipe("IfcPipeSegment", "New", (-1, 0.5, 0.5), (1, 0, 0), 0.05, 1.2)
  path = m.write(tmp_path / "b.ifc")
  r = check(path, start=start)
  assert r.mode == "added or changed since the start" and r.tested == 2
  names = sorted(sorted((h.a.name, h.b.name)) for h in r.clashes)
  assert names == [["Fixed", "Moved"], ["New", "Old1"]]
  assert len(check(path, test="all").clashes) == 3
  r = check(path, test="IfcPipeSegment", against="IfcBeam")
  assert r.tested == 1 and r.against == 2 and len(r.clashes) == 1
  # a file written again from scratch keeps no element unchanged
  cache = clash.Cache()
  assert check(path, start={}, cache=cache).mode.startswith("all: no IFC")
  assert len(cache.bodies) == 5
  again = check(path, start=start, cache=cache)
  assert len(again.clashes) == 2 and len(cache.bodies) == 5


def test_time_runs_out_and_the_report_says_so(tmp_path, monkeypatch):
  m = Model()
  for n in range(30):
    m.box("IfcWall", f"W{n}", (n * 0.5, 0, 0), (1, 1, 1))
  monkeypatch.setattr(clash, "TESSELLATE_SHARE", 0.0)
  r = check(m.write(tmp_path / "m.ifc"))
  assert 0 < r.not_tessellated < 30 and not r.failed and not r.complete
  assert "time ran out while building the geometry" in r.report()
  assert "INCOMPLETE" in r.report() and "incomplete" in r.brief()


def ifc_task(task):
  """A routing task: the model adds a duct to a copy of the building.

  Returns the session, the deliverable's path and write(z, then), a scripted
  step that saves the model with the duct's underside at height z (2.6 m runs
  it through the beam, 2.0 m is clear) and then replies with `then`.
  """
  session = task("")
  app = pathlib.Path(session.workdir)
  (app / "inputs").mkdir(exist_ok=True)
  m = Model()
  m.box("IfcSlab", "Slab", (0, 0, 3), (6, 6, 0.25))
  m.box("IfcBeam", "Beam", (2.5, 0, 2.5), (0.3, 6, 0.5))
  m.write(app / "inputs/building.ifc")
  out = app / "output/coordinated.ifc"
  session.instruction = (
      f"Add a 300 mm square duct along x below the slab to the building in"
      f" {app}/inputs/building.ifc and save the model to {out}. Nothing may"
      " clash with the structure. " + FILLER
  )
  assert len(session.instruction) >= harness.LEDGER_MIN_CHARS

  def write(z, then):
    def step(messages):
      extra = Model.load(app / "inputs/building.ifc")
      extra.box("IfcDuctSegment", "Duct", (0, 1, z), (6, 0.3, 0.3))
      out.parent.mkdir(exist_ok=True)
      extra.write(out)
      return then
    return step

  return session, out, write


def test_the_tool_in_the_harness(task, check_dir):
  session, out, write = ifc_task(task)
  agent = Scripted(
      session,
      [
          write(2.6, reply(calls=(("ifc_clash", {"path": str(out)}),))),
          reply(calls=(("ifc_clash", {"path": str(out), "test": "all",
                                      "clearance_mm": 50}),)),
          reply("Done."),
      ],
      review_pass=False, gate=False, check_dir=check_dir,
  )
  run(agent)
  system = agent.prompts[0][0]["content"]
  assert "IFC clash check. ifc_clash tests an IFC model" in system
  assert '#ifc_clash {"path": "<the IFC file>", "clearance_mm": 0}' in system
  assert "inputs/building.ifc) to tell your new and changed" in system
  assert "ifc_clash" in [t["function"]["name"] for t in agent.tools]
  results = [m["content"] for m in agent.messages if m["role"] == "tool"]
  assert "1 hard clash(es)" in results[0]
  assert "Tested 1 element(s) (added or changed since the start)" in results[0]
  assert "IfcDuctSegment 'Duct'" in results[0] and "IfcBeam 'Beam'" in results[0]
  assert "Tested 3 element(s) (all)" in results[1]
  assert "closer than 50 mm" in results[1]
  logs = [json.loads(line.split(" ", 2)[2]) for line in session.logs
          if line.startswith("harness: ifc_clash ")]
  assert len(logs) == 2 and logs[0]["hard"] == 1 and logs[0]["tested"] == 1
  assert logs[0]["by"] == "model" and logs[0]["total_seconds"] > 0
  assert not [line for line in session.logs if line.startswith("ifc_clash ")]
  assert agent.summary()["ifc_clash"]["calls"] == 2


def test_the_switch_removes_the_tool(task, check_dir):
  session, _, _ = ifc_task(task)
  agent = Scripted(session, [reply("Done.")], ifc_clash=False, gate=False,
                   review_pass=False, check_dir=check_dir)
  run(agent)
  assert "ifc_clash" not in [t["function"]["name"] for t in agent.tools]
  assert "IFC clash check" not in agent.prompts[0][0]["content"]
  assert "ifc_clash" in asyncio.run(
      agent.run_tool("ifc_clash", {"path": "x.ifc"}))  # no such tool

  code = "import harness; print(harness.IFC_CLASH, harness.IFC_CLASH_SEC)"
  for env, want in (({"HARNESS_IFC_CLASH": "0"}, "False 120.0"),
                    ({"HARNESS_IFC_CLASH_SEC": "30"}, "True 30.0")):
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True,
        cwd=pathlib.Path(harness.__file__).parent,
        env={**{k: v for k, v in os.environ.items()
                if not k.startswith("HARNESS_IFC")}, **env},
        check=True,
    ).stdout.strip()
    assert out == want


def test_no_tool_on_a_task_without_ifc(task, check_dir):
  session = task("Write output/answer.txt with the beam size.")
  agent = Scripted(session, [reply("Done.")], gate=False, check_dir=check_dir)
  run(agent)
  assert "ifc_clash" not in [t["function"]["name"] for t in agent.tools]


def test_a_ledger_check_runs_the_tool(task, check_dir):
  session, out, write = ifc_task(task)
  directive = "#ifc_clash " + json.dumps({"path": str(out)})

  agent = Scripted(
      session,
      [
          write(2.6, reply(calls=(("ledger_add", {
              "text": "No clash with structure", "kind": "hard",
              "check": directive}),))),
          reply("Done."),
          write(2.0, reply(calls=(("bash", {"command": "true"}),))),
          reply("Moved the duct below the beam."),
      ],
      review_pass=False, check_dir=check_dir,
  )
  run(agent)
  results = [m["content"] for m in agent.messages if m["role"] == "tool"]
  assert "check fail: " in results[0] and "1 hard clash(es)" in results[0]
  item = agent.ledger.get("C1")
  assert item.status == "pass" and item.numbers["hard_clashes"] == 0
  assert agent.gate_rounds == 1
  assert rounds.check_paths(agent.ledger, session.workdir) == [str(out)]
  assert ledger_lib.directive("#ifc_clash [1]") is None
  book = ledger_lib.Ledger()
  bad = book.add("x", check='#ifc_clash {"path": "a.ifc"}')
  asyncio.run(ledger_lib.run_checks(None, book))
  assert bad.status == "error" and "not available" in bad.detail


def test_an_audit_adds_the_clash_check(task, check_dir):
  session, out, write = ifc_task(task)
  seen = {}

  def auditor(messages):
    seen["system"] = messages[0]["content"]
    seen["tools"] = [t["function"]["name"] for t in agent.tools]
    return reply("No requirement beyond the clash rule.")

  agent = Scripted(
      session,
      [
          write(2.6, reply(calls=(("ledger_add", {
              "text": "Duct saved", "kind": "hard",
              "check": f"import os\nreport(os.path.exists({str(out)!r}),"
                       " 'saved')"}),))),
          reply("Done."),
          auditor,
          write(2.0, reply(calls=(("bash", {"command": "true"}),))),
          reply("Done: lowered the duct."),
          reply("Nothing new."),
      ],
      audit_pass=True, review_pass=False, check_dir=check_dir,
  )
  final = run(agent)
  assert "ifc_clash tests the elements' real solids" in seen["system"]
  added = agent.ledger.get("C2")
  assert added.origin == "audit" and added.check.startswith("#ifc_clash ")
  assert added.status == "pass" and str(out) in added.text
  note = [m["content"] for m in agent.messages
          if m["role"] == "user" and "independent audit" in str(m["content"])]
  assert note and "1 hard clash(es)" in note[0] and "IfcBeam 'Beam'" in note[0]
  audits = [json.loads(line.split(" ", 2)[2]) for line in session.logs
            if line.startswith("harness: audit {")]
  assert audits[0]["ifc_checks"] == 1 and audits[0]["fix"] == "kept"
  assert audits[1]["new_failing"] == 0
  assert final.startswith("Done: lowered the duct.")


def test_the_gate_blocks_an_ifc_deliverable_without_bodies(task, check_dir):
  session, out, write = ifc_task(task)
  app = pathlib.Path(session.workdir)

  def bodiless(then):
    def step(messages):
      m = Model.load(app / "inputs/building.ifc")
      m.box("IfcDuctSegment", "Duct", (0, 1, 2.0), (6, 0.3, 0.3))
      for rep in m.f.by_type("IfcShapeRepresentation"):
        rep.RepresentationIdentifier = "Annotation"
      out.parent.mkdir(exist_ok=True)
      m.write(out)
      return then
    return step

  agent = Scripted(
      session,
      [
          bodiless(reply("Done.")),
          write(2.0, reply("Saved the model with real bodies.")),
      ],
      review_pass=False, use_ledger=False, check_dir=check_dir,
  )
  run(agent)
  assert agent.gate_rounds == 1
  first = agent.history[0]["deliverables"]
  assert any(str(out) in d and ("3D body" in d or "schema check" in d)
             for d in first)
  assert agent.history[-1]["deliverables"] == []


def test_bodies_that_do_not_tessellate_are_named(tmp_path):
  m = Model()
  m.box("IfcWall", "good", (0, 0, 0), (1, 1, 1))
  wall = m.box("IfcWall", "bad index", (3, 0, 0), (1, 1, 1))
  f = m.f
  points = f.createIfcCartesianPointList2D([(0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0)])
  curve = f.createIfcIndexedPolyCurve(points, [f.create_entity("IfcLineIndex", (1, 2, 3, 4, 5, 1))], None)
  solid = wall.Representation.Representations[0].Items[0]
  solid.SweptArea = f.createIfcArbitraryClosedProfileDef("AREA", None, curve)
  m.broken("IfcWall", "flat", (6, 0, 0))
  path = tmp_path / "m.ifc"
  m.write(path)
  failed = clash.untessellated(clash.open_model(str(path)), 200)
  assert any(f.startswith("bad index (IfcWall): its IfcIndexedPolyCurve") and "refers to point 5" in f for f in failed), failed
  assert any(f.startswith("flat (IfcWall)") for f in failed)
  assert not any(f.startswith("good") for f in failed)
  assert len(clash.untessellated(clash.open_model(str(path)), 1)) <= 1


def test_a_made_up_global_id_gets_the_generator_hint(tmp_path):
  m = Model()
  wall = m.box("IfcWall", "w", (0, 0, 0), (1, 1, 1))
  wall.GlobalId = "rel_sub"
  path = tmp_path / "m.ifc"
  m.write(path)
  why = harness._ifc_gate_problem(str(path), "model.ifc")
  assert "fails the IFC schema check" in why
  assert "ifcopenshell.guid.new()" in why
