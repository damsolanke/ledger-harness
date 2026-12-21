"""The file index, retrieval tools and the notes file, on synthetic folders."""

import asyncio
import json
import pathlib

import docx
import harness
import openpyxl
from tests import pdfs
from tests.conftest import FakeSession, Scripted, reply


def project(session, tmp_path):
  """A task folder with a spec PDF, a schedule, a hidden folder, and a
  reference document outside the working directory."""
  app = pathlib.Path(session.workdir)
  (app / "files" / "geo").mkdir(parents=True)
  (app / "files" / "geo" / "report.pdf").write_bytes(pdfs.simple_two_pages())
  wb = openpyxl.Workbook()
  wb.active.title = "Piles"
  wb.active.append(["Pile", "Load (kN)"])
  wb.active.append(["P1", 800])
  wb.save(app / "files" / "schedule.xlsx")
  (app / ".git").mkdir()
  (app / ".git" / "config").write_text("bearing pressure 999 kPa")
  ref = tmp_path / "ref"
  ref.mkdir()
  d = docx.Document()
  d.add_paragraph("Exposure class C2, cover 40 mm.")
  d.save(ref / "durability.docx")
  session.instruction = (
      f"Design the piles. The spec is in {app}/files/, the durability note"
      f" is {ref}/durability.docx. Write {app}/output/design.md."
  )
  return app, ref


def tool_results(agent):
  return [m["content"] for m in agent.messages if m["role"] == "tool"]


def test_index_lists_files_and_offers_search_tools(task, check_dir, tmp_path):
  session = task("")
  app, ref = project(session, tmp_path)
  agent = Scripted(session, [reply("Done.")], check_dir=check_dir)
  system = asyncio.run(agent.setup())
  assert "Files. The harness indexed the task's files under" in system
  assert f"{app}/files/geo/report.pdf (" in system and "2 pages" in system
  assert "schedule.xlsx (" in system and "Piles" in system
  assert f"{ref}/durability.docx (" in system
  assert ".git" not in system
  names = [t["function"]["name"] for t in agent.tools]
  assert {"doc_search", "doc_read", "notes"} <= set(names)
  assert agent.index_info["files"] == 3 and agent.index_info["indexed"] == 3
  log = next(l for l in session.logs if l.startswith("harness: index"))
  assert str(app) not in log  # counts only, no paths
  index_dir = pathlib.Path(agent.index_dir)
  assert (index_dir / "manifest.tsv").exists()
  assert not index_dir.is_relative_to(app)


def test_search_and_read_through_the_tools(task, check_dir, tmp_path):
  session = task("")
  app, _ = project(session, tmp_path)
  report = f"{app}/files/geo/report.pdf"
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("doc_search", {"query": "allowable bearing pressure"}),
              ("doc_search", {"query": "exposure cover", "path": "durab"}),
              ("doc_search", {"query": "zzqx unknownword"}),
              ("doc_read", {"path": report, "part": "2"}),
              ("doc_read", {"path": "files/schedule.xlsx",
                            "part": "sheet Piles"}),
              ("doc_read", {"path": "files/none.pdf"}),
              ("read_file", {"path": report}),
          )),
          reply("Done."),
      ],
      check_dir=check_dir,
  )
  asyncio.run(agent.run())
  found, filtered, none, page2, sheet, missing, binary = tool_results(agent)
  first = found.split("\n\n")[1]
  assert first.startswith(f"1. {report} [page 1]")
  assert "Allowable bearing pressure 150 kPa" in first
  assert "999" not in found  # the hidden folder is not indexed
  assert "durability.docx" in filtered and "cover 40 mm" in filtered
  assert none.startswith("no passage matches")
  assert "Settlement 18 mm" in page2 and "parts: page 1, page 2" in page2
  assert "A2=P1 | B2=800" in sheet
  assert missing.startswith("error:") and "not in the index" in missing
  assert "is a binary file" in binary and "doc_read path=" in binary


def test_notes_are_kept_outside_task_folders_and_restored(task, check_dir):
  session = task("Size the pump.")
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("notes", {"action": "add",
                         "text": "Duty flow 85 L/s (spec 2.1)"}),
              ("notes", {"action": "add", "text": "Assumed C = 120"}),
              ("notes", {"action": "show"}),
          )),
          reply("Done."),
      ],
      check_dir=check_dir,
  )
  asyncio.run(agent.run())
  path = pathlib.Path(agent.notes_path)
  assert not path.is_relative_to(session.workdir)
  text = path.read_text()
  assert text.startswith("# Working notes\n\n- [0 min] Duty flow 85 L/s")
  assert "Assumed C = 120" in tool_results(agent)[2]
  assert "Notes. Record what you will need later" in agent.prompts[0][0][
      "content"]

  # After compaction the notes come back with the harness state.
  agent.messages = agent.messages[:2] + [
      {"role": "user", "content": f"step {n}"} for n in range(14)
  ]
  agent.script = [reply("Notes on the work so far: pump sized.")]
  asyncio.run(agent.compact(force=True))
  restored = next(m["content"] for m in agent.messages
                  if str(m["content"]).startswith("Your notes on the work"))
  assert "Harness state" in restored
  assert f"Your notes file ({agent.notes_path}):" in restored
  assert "Duty flow 85 L/s (spec 2.1)" in restored


def test_reviewer_sees_the_notes(task, check_dir):
  session = task("")
  session.instruction = f"Write {session.workdir}/output/a.md. " + "x " * 450
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("write_file", {"path": "output/a.md", "content": "# A\n"}),
              ("notes", {"action": "add", "text": "Assumed soil class D"}),
          )),
          reply("Done."),
          reply("NO DEFECTS"),
      ],
      use_ledger=False,
      check_dir=check_dir,
  )
  asyncio.run(agent.run())
  sent = [p for p in agent.prompts
          if p[0]["content"].startswith("You are a licensed")][0][1]["content"]
  assert "## Engineer's notes\n# Working notes" in sent
  assert "Assumed soil class D" in sent


def test_switches_empty_folders_and_notes_inside_task_folders(
    task, check_dir, tmp_path):
  session = task("")
  project(session, tmp_path)
  agent = Scripted(session, [], index=False, notes=False, check_dir=check_dir)
  system = asyncio.run(agent.setup())
  names = {t["function"]["name"] for t in agent.tools}
  assert "Files." not in system and "Notes. Record" not in system
  assert not {"doc_search", "doc_read", "notes"} & names

  (tmp_path / "empty").mkdir()
  empty = FakeSession("Write hello.txt.", tmp_path / "empty")
  agent = Scripted(empty, [], check_dir=check_dir)
  system = asyncio.run(agent.setup())
  assert "Files." not in system
  assert "doc_search" not in {t["function"]["name"] for t in agent.tools}

  inside = task("Write hello.txt.")
  agent = Scripted(inside, [], check_dir=check_dir,
                   harness_dir=f"{inside.workdir}/.harness")
  asyncio.run(agent.setup())
  assert not agent.use_notes
  assert any("notes off" in log for log in inside.logs)


def test_index_time_follows_the_task_limit(task, check_dir):
  session = task("Write hello.txt.", limit=1000)
  agent = Scripted(session, [], check_dir=check_dir)
  asyncio.run(agent.setup())
  command = next(c for c in session.commands if " index --out " in c)
  assert "--deadline 25 " in command  # 3% of 1000 s, less 5 s
  assert harness.INDEX_SEC == 240


def test_shell_fallback_without_python(task, check_dir, tmp_path):
  session = task("")
  app, _ = project(session, tmp_path)
  (app / "files" / "notes.txt").write_text("Clause 7.3: pile spacing 3 D\n")
  agent = Scripted(session, [], check_dir=check_dir)
  agent.has_python = False
  section = asyncio.run(agent.build_index())
  assert "searchable as plain text only" in section
  assert agent.index_info["mode"] == "shell"
  assert f"{app}/files/notes.txt (" in section
  hits = asyncio.run(agent.tool_doc_search("pile spacing"))
  assert "notes.txt:1:Clause 7.3: pile spacing 3 D" in hits
  text = asyncio.run(agent.tool_doc_read(f"{app}/files/notes.txt"))
  assert text.startswith("Clause 7.3")
  assert json.dumps(agent.summary())  # the summary stays serializable


def test_a_doc_tool_typed_into_bash_runs_as_the_tool(task, check_dir, tmp_path):
  session = task("")
  app, ref = project(session, tmp_path)
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("bash", {"command": f"# the note first\ndoc_read --path {ref}/durability.docx"}),
              ("bash", {"command": "doc_search query='exposure cover'"}),
          )),
          reply("Done."),
      ],
      check_dir=check_dir,
  )
  asyncio.run(agent.run())
  read, search = tool_results(agent)[:2]
  assert read.startswith("[doc_read is a harness tool, not a shell command")
  assert "cover 40 mm" in read
  assert search.startswith("[doc_search is a harness tool") and "durability.docx" in search
  assert any(l.startswith("harness: shell call routed to doc_read") for l in session.logs)


def test_the_notes_request_is_a_transcript_not_a_tool_loop(task, check_dir):
  session = task("")
  session.instruction = f"Write {session.workdir}/output/a.md."
  agent = Scripted(session, [], check_dir=check_dir)
  agent.messages = [{"role": "system", "content": "system"},
                    {"role": "user", "content": session.instruction}]
  for n in range(8):
    agent.messages += [
        {"role": "assistant", "content": "",
         "tool_calls": [{"id": f"c{n}", "type": "function",
                         "function": {"name": "bash",
                                      "arguments": f'{{"command": "ls {n}"}}'}}]},
        {"role": "tool", "tool_call_id": f"c{n}", "content": f"listing {n}"},
    ]
  agent.messages += [{"role": "user", "content": f"step {n}"} for n in range(6)]
  agent.script = [reply("Notes: listed eight folders.")]
  asyncio.run(agent.compact(force=True))
  sent = agent.prompts[-1]
  assert [m["role"] for m in sent] == ["system", "user"]
  assert '[you called bash] {"command": "ls 7"}' in sent[1]["content"]
  assert "[tool result]\nlisting 7" in sent[1]["content"]
  assert any(str(m["content"]).startswith("Your notes on the work")
             for m in agent.messages)


def long_loop(session, check_dir, results=20):
  agent = Scripted(session, [], check_dir=check_dir)
  agent.messages = [{"role": "system", "content": "system"},
                    {"role": "user", "content": session.instruction}]
  for n in range(results):
    agent.messages += [
        {"role": "assistant", "content": "",
         "tool_calls": [{"id": f"c{n}", "type": "function",
                         "function": {"name": "bash",
                                      "arguments": f'{{"command": "cat {n}"}}'}}]},
        {"role": "tool", "tool_call_id": f"c{n}", "content": f"result {n}\n" + "x" * 4000},
    ]
  return agent


def test_compaction_goes_to_notes_when_cuts_stay_above_the_low_water_mark(
    task, check_dir, monkeypatch):
  import base_agent
  monkeypatch.setattr(base_agent, "COMPACT_AT_TOKENS", 20000)
  monkeypatch.setattr(base_agent, "COMPACT_LOW_WATER", 0.5)
  session = task("")
  session.instruction = f"Write {session.workdir}/output/a.md."
  agent = long_loop(session, check_dir)
  agent.script = [reply("Notes: read twenty files.")]
  assert asyncio.run(agent.compact())
  assert len(agent.prompts) == 1
  assert any(str(m["content"]).startswith("Your notes on the work")
             for m in agent.messages)
  assert agent.estimate_prompt_tokens() < 10000


def test_compaction_stops_at_the_cuts_when_they_reach_the_low_water_mark(
    task, check_dir, monkeypatch):
  import base_agent
  monkeypatch.setattr(base_agent, "COMPACT_AT_TOKENS", 20000)
  monkeypatch.setattr(base_agent, "COMPACT_LOW_WATER", 0.9)
  session = task("")
  session.instruction = f"Write {session.workdir}/output/a.md."
  agent = long_loop(session, check_dir)
  assert asyncio.run(agent.compact())
  assert agent.prompts == []
  assert not any(str(m["content"]).startswith("Your notes on the work")
                 for m in agent.messages)
