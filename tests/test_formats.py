"""Deliverables are parsed the way a grader's reader would."""

import io
import json
import pathlib
import zipfile

import ezdxf
import openpyxl

import formats
from tests.conftest import Scripted, reply

BROKEN_DXF = b"0\nSECTION\n0\nENTITIES\n0\nENDSEC\n0\nEOF\n"  # no NAME tag


def good_dxf() -> bytes:
  doc = ezdxf.new()
  doc.modelspace().add_line((0, 0), (10, 0))
  out = io.StringIO()
  doc.write(out)
  return out.getvalue().encode()


def test_readers():
  assert formats.problem("plan.dxf", good_dxf()) == ""
  assert "does not open as DXF" in formats.problem("plan.dxf", BROKEN_DXF)
  buf = io.BytesIO()
  openpyxl.Workbook().save(buf)
  assert formats.problem("calc.xlsx", buf.getvalue()) == ""
  assert "XLSX" in formats.problem("calc.xlsx", b"not a workbook")
  assert formats.problem("r.json", b'{"a": 1}') == ""
  assert "JSON" in formats.problem("r.json", b"{a: 1}")
  assert formats.problem("notes.txt", b"\x00anything") == ""


def test_zip_members_are_checked():
  buf = io.BytesIO()
  with zipfile.ZipFile(buf, "w") as z:
    z.writestr("diaphragm_plan.dxf", BROKEN_DXF)
    z.writestr("design_record.json", json.dumps({"ok": True}))
    z.writestr("readme.md", "# fine")
  why = formats.problem("output/submission.zip", buf.getvalue())
  assert why.startswith("diaphragm_plan.dxf does not open as DXF")
  assert "design_record" not in why
  assert "ZIP" in formats.problem("s.zip", b"PK broken")


def workbook(sheets: dict) -> bytes:
  book = openpyxl.Workbook()
  book.remove(book.active)
  for title, rows in sheets.items():
    sheet = book.create_sheet(title)
    for row in rows:
      sheet.append(row)
  buf = io.BytesIO()
  book.save(buf)
  return buf.getvalue()


def test_a_template_sheet_left_with_only_headers_is_reported():
  data = workbook({
      "Walls": [["id", "length"], ["W1", 30]],
      "Chords": [["line", "force"]],
      "Notes": [],
  })
  why = formats.problem("lateral_schedule.xlsx", data)
  assert "no rows: Chords" in why and "Walls" not in why and "Notes" not in why
  assert "does not open" not in why
  filled = workbook({"Walls": [["id"], ["W1"]], "Chords": [["line"], ["none in this design"]]})
  assert formats.problem("lateral_schedule.xlsx", filled) == ""
  buf = io.BytesIO()
  with zipfile.ZipFile(buf, "w") as z:
    z.writestr("constraint_register.xlsx", workbook({"Register": [["id", "text"]]}))
  assert formats.problem("submission.zip", buf.getvalue()).startswith(
      "constraint_register.xlsx has sheet(s) with column headers but no rows: Register")


def test_the_gate_blocks_a_drawing_that_does_not_parse(task, check_dir):
  session = task("")
  app = pathlib.Path(session.workdir)
  out = app / "output" / "plan.dxf"
  session.instruction = f"Draw the diaphragm plan and save it to {out}."

  def save(data, then):
    def step(messages):
      out.parent.mkdir(exist_ok=True)
      out.write_bytes(data)
      return then
    return step

  agent = Scripted(
      session,
      [save(BROKEN_DXF, reply("Done.")), save(good_dxf(), reply("Fixed it."))],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  import asyncio
  asyncio.run(agent.run())
  assert agent.gate_rounds == 1
  assert any(str(out) in d and "does not open as DXF" in d
             for d in agent.history[0]["deliverables"])
  assert agent.history[-1]["deliverables"] == []


def test_the_gate_keeps_refusing_a_broken_drawing_past_its_usual_rounds(task, check_dir):
  session = task("")
  app = pathlib.Path(session.workdir)
  out = app / "output" / "plan.dxf"
  session.instruction = f"Draw the diaphragm plan and save it to {out}."

  def save(data, then):
    def step(messages):
      out.parent.mkdir(exist_ok=True)
      out.write_bytes(data)
      return then
    return step

  broken = [save(BROKEN_DXF, reply(f"Done {n}.")) for n in range(5)]
  agent = Scripted(
      session, broken + [save(good_dxf(), reply("Fixed it."))],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  import asyncio
  asyncio.run(agent.run())
  # five refusals (two past the usual three), then the fixed file is accepted
  assert agent.gate_rounds == 5
  assert all(h["deliverables"] for h in agent.history)
  assert formats.problem(str(out), out.read_bytes()) == ""


def test_empty_replies_go_to_the_gate_instead_of_ending_the_task(task, check_dir):
  session = task("")
  app = pathlib.Path(session.workdir)
  out = app / "output" / "plan.dxf"
  session.instruction = f"Draw the diaphragm plan and save it to {out}."

  def save(then):
    def step(messages):
      out.parent.mkdir(exist_ok=True)
      out.write_bytes(good_dxf())
      return then
    return step

  # three empty turns before anything is written, then the work resumes
  agent = Scripted(
      session, [reply(""), reply(""), reply(""), save(reply("Drawn."))],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  import asyncio
  asyncio.run(agent.run())
  assert agent.silent_restarts == 1
  assert any(str(out) in d and "missing" in d for d in agent.history[0]["deliverables"])
  assert formats.problem(str(out), out.read_bytes()) == ""
  assert any("silent turns, gate restarted (1)" in line for line in session.logs)


def test_a_reply_cut_at_the_limit_while_reasoning_raises_the_limit(task, check_dir):
  session = task("")
  app = pathlib.Path(session.workdir)
  out = app / "output" / "plan.dxf"
  session.instruction = f"Draw the diaphragm plan and save it to {out}."

  def save(then):
    def step(messages):
      out.parent.mkdir(exist_ok=True)
      out.write_bytes(good_dxf())
      return then
    return step

  # two replies that only reasoned up to the limit, then the work resumes
  agent = Scripted(
      session,
      [reply("", finish="length"), reply("", finish="length"),
       save(reply("Drawn."))],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  agent.output_ceiling = 8192
  import asyncio
  asyncio.run(agent.run())
  assert agent.silent_restarts == 0
  assert agent.output_ceiling == 32000
  assert sum("empty reply cut at the output limit" in line
             for line in session.logs) == 2
  assert formats.problem(str(out), out.read_bytes()) == ""


def test_a_hand_zipped_word_file_gets_a_specific_fix():
  buf = io.BytesIO()
  with zipfile.ZipFile(buf, "w") as z:
    z.writestr("word/document.xml",
               '<w:document xmlns:w="http://schemas.openxmlformats.org/'
               'wordprocessingml/2006/main"><w:body><w:p/></w:body></w:document>')
  why = formats.problem("specs/26_24_13.docx", buf.getvalue())
  assert why.startswith("does not open as DOCX in python-docx, though its word/document.xml parses")
  assert "docx.Document()" in why
  assert formats.problem("bad.docx", b"not a zip").startswith("does not open as DOCX (")
  import docx
  good = io.BytesIO()
  docx.Document().save(good)
  assert formats.problem("ok.docx", good.getvalue()) == ""


def test_a_required_file_dropped_from_the_zip_is_reported(task, check_dir):
  session = task("")
  app = pathlib.Path(session.workdir)
  out = app / "output" / "submission.zip"
  session.instruction = (
      f"Read task.md. Zip lateral_schedule.xlsx and constraint_register.xlsx"
      f" into {out}.")
  filled = workbook({"Walls": [["id"], ["W1"]]})
  empty = workbook({"Walls": [["id"]]})

  def save(members, then, sheet=filled):
    def step(messages):
      out.parent.mkdir(exist_ok=True)
      with zipfile.ZipFile(out, "w") as z:
        for name in members:
          z.writestr(name, sheet)
      return then
    return step

  both = ["lateral_schedule.xlsx", "constraint_register.xlsx"]
  # the first zip has empty sheets, the fix fills them but drops a file
  agent = Scripted(
      session,
      [save(both + ["scratch.txt", "task.md", "output/submission.zip"], reply("Done."), sheet=empty),
       save(["lateral_schedule.xlsx"], reply("Filled the sheets.")),
       save(both, reply("Put it back."))],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  import asyncio
  asyncio.run(agent.run())
  notes = [d for h in agent.history for d in h["deliverables"]]
  assert any("constraint_register.xlsx was in an earlier version" in d for d in notes)
  assert not any("scratch.txt" in d or "task.md" in d or "submission.zip was" in d for d in notes)
  assert agent.history[-1]["deliverables"] == []


def test_a_deliverable_is_compared_with_its_template():
  assert formats.template_key("t/templates/conveyance_study_TEMPLATE.xlsx") == "conveyance_study.xlsx"
  assert formats.template_key("out/Conveyance_Study.xlsx") == "conveyance_study.xlsx"
  assert formats.template_key("templates/design_record.json") == "design_record.json"
  sheet_t = workbook({"Segments": [["item_id", "seg_no", "route"]], "Notes": [["read me"]]})
  templates = {
      "conveyance_study.xlsx": ("templates/conveyance_study_TEMPLATE.xlsx", sheet_t),
      "design_record.json": ("templates/design_record.json", b'{"sfrs": null, "deck_zones": []}'),
  }
  renamed = workbook({"Segments": [["Item", "seg_no", "route"], ["A", 1, "x"]]})
  why = formats.problem("conveyance_study.xlsx", renamed, templates)
  assert "columns item_id" in why and "seg_no" not in why and "Notes" not in why
  kept = workbook({"Segments": [["item_id", "seg_no", "route", "extra"], ["A", 1, "x", 2]]})
  assert formats.problem("conveyance_study.xlsx", kept, templates) == ""
  missing_sheet = workbook({"Other": [["a", "b"], [1, 2]]})
  assert "sheet 'Segments'" in formats.problem("conveyance_study.xlsx", missing_sheet, templates)
  why = formats.problem("design_record.json", b'{"sfrs": "SMF"}', templates)
  assert "key 'deck_zones'" in why and "'sfrs'" not in why
  buf = io.BytesIO()
  with zipfile.ZipFile(buf, "w") as z:
    z.writestr("design_record.json", '{"deck_zones": []}')
  assert "design_record.json lacks what its template" in formats.problem("s.zip", buf.getvalue(), templates)
  assert formats.problem("design_record.json", b'{"sfrs": 1}') == ""


def test_the_gate_finds_the_task_templates(task, check_dir):
  session = task("")
  app = pathlib.Path(session.workdir)
  (app / "templates").mkdir()
  (app / "templates" / "design_record.json").write_text('{"sfrs": null, "wall_lines": []}')
  out = app / "output" / "design_record.json"
  session.instruction = f"Fill in the design record and save it to {out}."

  def save(text, then):
    def step(messages):
      out.parent.mkdir(exist_ok=True)
      out.write_text(text)
      return then
    return step

  agent = Scripted(
      session,
      [save('{"sfrs": "SMF"}', reply("Done.")),
       save('{"sfrs": "SMF", "wall_lines": ["A"]}', reply("Added the walls."))],
      use_ledger=False, review_pass=False, check_dir=check_dir,
  )
  import asyncio
  asyncio.run(agent.run())
  assert any("key 'wall_lines'" in d for d in agent.history[0]["deliverables"])
  assert agent.history[-1]["deliverables"] == []
