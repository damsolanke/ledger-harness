"""Deliverable discovery, skeletons and status on synthetic instructions."""

import asyncio
import io
import zipfile

import deliverables
import docx

# The two task prompts `kit check` sends (kit/check.py, google-research/ple).
KIT_SMOKE = (
    "Create a file named `hello.txt` in the current working directory (`/app`)"
    " whose entire content is the single line:\n\nHELLO\n\nDo not create any"
    " other files. When the file exists, reply with the word done and stop."
)
KIT_MCP = (
    "The task's MCP server `apps` has a tool named `secret_word`. Call it, then"
    " create a file named `mcp.txt` in the current working directory (`/app`)"
    " whose entire content is the single word the tool returns. Do not create"
    " any other files. When the file exists, reply with the word done and stop."
)


def found(instruction, workdir="/app"):
  return {
      c.path: c for c in deliverables.extract(instruction, workdir)
  }


def test_output_path_is_a_deliverable_and_input_path_is_not():
  got = found(
      "Read the column loads in /app/files/inputs/loads.xlsx and the soil"
      " report /app/files/data/borings.pdf. Write the design memo to"
      " /app/files/output/memo.docx."
  )
  assert got["/app/files/output/memo.docx"].is_deliverable
  assert not got["/app/files/inputs/loads.xlsx"].is_deliverable
  assert not got["/app/files/data/borings.pdf"].is_deliverable


def test_kit_prompts_name_their_output_files():
  smoke, mcp = found(KIT_SMOKE), found(KIT_MCP)
  assert list(smoke) == ["/app/hello.txt"]
  assert smoke["/app/hello.txt"].is_deliverable
  assert list(mcp) == ["/app/mcp.txt"]
  assert mcp["/app/mcp.txt"].is_deliverable


def test_urls_directories_and_unknown_extensions_are_skipped():
  got = found(
      "The MCP server at http://127.0.0.1:8000/mcp/ serves the documents."
      " Version /app/tools/v1.2 is installed. Work in /app/files/."
  )
  assert got == {}


def test_trailing_punctuation_and_relative_paths():
  got = found(
      "Package the drawings and save them to output/submission.zip. Also"
      " save the schedule to /app/results/schedule.csv."
  )
  assert got["/app/output/submission.zip"].is_deliverable
  assert got["/app/results/schedule.csv"].kind == "csv"
  assert got["/app/results/schedule.csv"].is_deliverable


def test_each_path_is_reported_once_with_its_first_context():
  got = deliverables.extract(
      "Write /app/out/a.md. Then check /app/out/a.md again.", "/app"
  )
  assert [c.path for c in got] == ["/app/out/a.md"]


def test_skeletons_are_valid_files():
  md = deliverables.skeleton("/app/out/design_basis.md", "md")
  assert md.startswith(b"# Design Basis")
  data = deliverables.skeleton("/app/out/settlement-memo.docx", "docx")
  assert data[:4] == b"PK\x03\x04"
  doc = docx.Document(io.BytesIO(data))
  assert doc.paragraphs[0].text == "Settlement Memo"
  assert deliverables.skeleton("/app/out/table.csv", "csv") is None
  assert deliverables.skeleton("/app/out/sub.zip", "zip") is None


def test_parse_status_and_format_rules():
  out = (
      "F\t5\tabc\t504b030414000000\t/app/a.docx\n"
      "F\t9\tdef\t3c68746d6c3e0a00\t/app/b.pdf\n"
      "D\t0\t-\t-\t/app/c\n"
      "M\t0\t-\t-\t/app/d.md\n"
      "noise line\n"
  )
  st = deliverables.parse_status(out)
  assert st["/app/a.docx"].format_ok("docx") is True
  assert st["/app/b.pdf"].format_ok("pdf") is False
  assert st["/app/c"].is_dir and st["/app/c"].format_ok("md") is False
  assert not st["/app/d.md"].exists
  assert st["/app/a.docx"].format_ok("md") is None


def test_tracker_writes_skeletons_only_where_nothing_exists(task):
  session = task("unused")
  app = session.workdir
  template = f"{app}/files/output/existing.docx"
  asyncio.run(session.write_file(template, b"PK\x03\x04 template"))
  instruction = (
      f"Write the memo to {app}/files/output/memo.docx and update the"
      f" template {app}/files/output/existing.docx. Save the table to"
      f" {app}/files/output/table.csv."
  )
  tracker = deliverables.Tracker()
  written = asyncio.run(
      tracker.prepare(session, deliverables.extract(instruction, app))
  )
  assert written == [f"{app}/files/output/memo.docx"]
  blocking, warnings = tracker.problems()
  assert f"{app}/files/output/memo.docx: still the placeholder skeleton" in (
      blocking
  )
  assert f"{app}/files/output/table.csv: missing" in blocking
  assert any("existing.docx: unchanged since the start" in b for b in blocking)
  assert warnings == []
  memo = docx.Document(f"{app}/files/output/memo.docx")
  memo.add_paragraph("Settlement 18 mm, within the 25 mm limit.")
  memo.save(f"{app}/files/output/memo.docx")
  asyncio.run(session.write_file(f"{app}/files/output/table.csv", "a,b\n1,2\n"))
  asyncio.run(session.write_file(template, b"PK\x03\x04 filled in"))
  asyncio.run(tracker.refresh(session))
  blocking, _ = tracker.problems()
  assert blocking == []


def test_tracker_flags_wrong_format_and_empty_files(task):
  session = task("unused")
  app = session.workdir
  instruction = (
      f"Save the package to {app}/output/submission.zip and the notes to"
      f" {app}/output/notes.md."
  )
  tracker = deliverables.Tracker(skeleton_kinds=frozenset())
  asyncio.run(tracker.prepare(session, deliverables.extract(instruction, app)))
  asyncio.run(session.write_file(f"{app}/output/submission.zip", "not a zip"))
  asyncio.run(session.write_file(f"{app}/output/notes.md", ""))
  asyncio.run(tracker.refresh(session))
  blocking, _ = tracker.problems()
  assert f"{app}/output/submission.zip: not a valid .zip file" in blocking
  assert f"{app}/output/notes.md: empty" in blocking
  buf = io.BytesIO()
  with zipfile.ZipFile(buf, "w") as zf:
    zf.writestr("calc.txt", "ok")
  asyncio.run(session.write_file(f"{app}/output/submission.zip", buf.getvalue()))
  asyncio.run(session.write_file(f"{app}/output/notes.md", "# Notes\n"))
  asyncio.run(tracker.refresh(session))
  assert tracker.problems() == ([], [])


def test_model_can_correct_the_list():
  tracker = deliverables.Tracker()
  assert tracker.add("/app/out/a.md", "md", "instruction")
  assert not tracker.add("/app/out/a.md", "md", "model")
  assert tracker.remove("/app/out/a.md", "an input the task only references")
  assert tracker.removed == {"/app/out/a.md": "an input the task only references"}
  assert not tracker.remove("/app/out/a.md", "again")


def test_tracker_flags_a_header_only_table(task):
  session = task("unused")
  app = session.workdir
  instruction = f"Write the device takeoff to {app}/output/takeoff.csv."
  tracker = deliverables.Tracker(skeleton_kinds=frozenset())
  asyncio.run(tracker.prepare(session, deliverables.extract(instruction, app)))
  asyncio.run(session.write_file(f"{app}/output/takeoff.csv",
                                 "device,count,sheet\n"))
  asyncio.run(tracker.refresh(session))
  blocking, _ = tracker.problems()
  assert any("no data rows" in b for b in blocking)
  asyncio.run(session.write_file(f"{app}/output/takeoff.csv",
                                 "device,count,sheet\nduplex,12,E-101\n"))
  asyncio.run(tracker.refresh(session))
  blocking, _ = tracker.problems()
  assert not any("takeoff.csv" in b for b in blocking)
