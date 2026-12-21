"""Time and token budgeting: checkpoints, finalize, hard stop, last valid copy.

Time passes in these tests by moving the session's deadline inside a
scripted model step; tokens by attaching usage to the scripted replies.
"""

import asyncio
import json
import pathlib
import types

import docx
from tests.conftest import Scripted, reply
from tests import test_optimize as opt


def later(session, seconds, step):
  """A model step that first lets `seconds` of the task's time pass."""
  def run(messages):
    session.deadline -= seconds
    return step
  return run


def used(prompt, completion, cached=0, step=None):
  step = step or reply(calls=(("bash", {"command": "true"}),))
  step.usage = types.SimpleNamespace(
      prompt_tokens=prompt, completion_tokens=completion,
      prompt_tokens_details=types.SimpleNamespace(cached_tokens=cached),
  )
  return step


def harness_notes(agent):
  return [m["content"].split("[harness: ", 1)[1]
          for m in agent.messages
          if m["role"] == "tool" and "[harness: " in m["content"]]


def memo_task(task, limit):
  session = task("", limit=limit)
  session.instruction = f"Write the memo to {session.workdir}/output/memo.md."
  return session


def test_checkpoints_then_finalize(task, check_dir):
  session = memo_task(task, 1000)
  memo = ("write_file", {"path": "output/memo.md", "content": "# Memo\n42\n"})
  noop = ("bash", {"command": "true"})
  agent = Scripted(
      session,
      [
          later(session, 260, reply(calls=(noop,))),
          later(session, 250, reply(calls=(memo,))),
          later(session, 300, reply(calls=(noop,))),
          reply("Done: memo written."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  notes = harness_notes(agent)
  assert len(notes) == 3
  assert notes[0].startswith("26% of the budget is used (time 26%)")
  assert "output/memo.md: still the placeholder skeleton" in notes[0]
  assert notes[1].startswith("51% of the budget is used")
  assert "Every deliverable is in place" in notes[1]
  assert notes[2].startswith("81% of the budget is used")
  assert "Finalize now: stop exploring" in notes[2]
  assert agent.finalizing and final.startswith("Done: memo written.")
  assert "From 80% on, stop exploring" in agent.prompts[0][0]["content"]
  assert [c["at"] for c in agent.summary()["budget"]["checkpoints"]] == [
      0.25, 0.5, 0.8]


def test_hard_stop_ends_the_run_with_a_summary(task, check_dir):
  session = memo_task(task, 10000)
  agent = Scripted(
      session,
      [
          later(session, 9550, reply(calls=(("bash", {"command": "true"}),))),
          reply("Summary at the hard stop: memo not finished."),
      ],
      check_dir=check_dir,
  )
  agent.rescue_left = 0  # the rescue has its own tests
  final = run(agent)
  assert agent.stopped_by == "hard stop"
  assert "The budget for this task is used up." in agent.prompts[-1][-1][
      "content"]
  assert final.startswith("Summary at the hard stop")
  assert any(log.startswith("harness: hard stop") for log in session.logs)


def test_token_budget_drives_the_same_checkpoints(task, check_dir):
  session = memo_task(task, None)
  agent = Scripted(
      session,
      [
          used(200, 10),           # 250 units: 25%
          used(400, 80, cached=300),  # +530: 78%
          used(100, 10),           # +150: 93%
          used(100, 10),           # +150: past the 95% hard stop
          reply("Summary: out of tokens."),
      ],
      token_budget=1000,
      check_dir=check_dir,
  )
  final = run(agent)
  notes = harness_notes(agent)
  assert notes[0].startswith("25% of the budget is used (time 0%, tokens 25%)")
  assert notes[1].startswith("78% of the budget is used")
  assert "Finalize now" in notes[2]
  assert agent.stopped_by == "hard stop" and final.startswith("Summary: out")
  assert agent.tokens == {"input": 800, "cached": 300, "output": 110}
  assert agent.summary()["budget"]["units"] == 1080


def test_no_optimization_round_once_finalizing(task, check_dir):
  session = task(opt.TASK, limit=10000)
  steps = opt.setup_steps()
  agent = Scripted(
      session, [steps[0], later(session, 8200, steps[1])],
      check_dir=check_dir,
  )
  run(agent)
  assert agent.rounds_log == []
  assert any("optimize skipped: finalizing" in log for log in session.logs)


def test_broken_deliverables_go_back_to_their_last_valid_copy(task, check_dir):
  session = task("", limit=1000)
  out = pathlib.Path(session.workdir, "output")
  session.instruction = (
      f"Write {out}/memo.md, save {out}/table.csv and {out}/report.docx."
  )

  def write_good(messages):
    out.mkdir(exist_ok=True)
    (out / "memo.md").write_text("# Memo\nSettlement 18 mm.\n")
    (out / "table.csv").write_text("pile,load\nP1,800\n")
    d = docx.Document()
    d.add_paragraph("Report body")
    d.save(out / "report.docx")
    session.deadline -= 300  # the 25% checkpoint copies them
    return reply(calls=(("bash", {"command": "true"}),))

  def break_them(messages):
    (out / "memo.md").write_text("")
    (out / "table.csv").unlink()
    (out / "report.docx").write_text("not a docx any more")
    return reply(calls=(("bash", {"command": "true"}),))

  agent = Scripted(
      session, [write_good, break_them, reply("Done.")],
      gate=False, use_ledger=False, check_dir=check_dir,
  )
  final = run(agent)
  assert (out / "memo.md").read_text() == "# Memo\nSettlement 18 mm.\n"
  assert (out / "table.csv").read_text() == "pile,load\nP1,800\n"
  assert docx.Document(out / "report.docx").paragraphs[0].text == "Report body"
  assert sorted(pathlib.Path(p).name for p in agent.restored) == [
      "memo.md", "report.docx", "table.csv"]
  assert "table.csv (17 bytes)" in final
  log = next(l for l in session.logs if l.startswith("harness: restore"))
  assert json.loads(log.split(" ", 2)[2]) == {"restored": 3, "failed": 0}


def test_valid_files_are_left_alone_and_the_switch_works(task, check_dir):
  session = memo_task(task, 1000)
  memo = pathlib.Path(session.workdir, "output/memo.md")

  def write(text, advance):
    def run_step(messages):
      memo.parent.mkdir(exist_ok=True)
      memo.write_text(text)
      session.deadline -= advance
      return reply(calls=(("bash", {"command": "true"}),))
    return run_step

  agent = Scripted(
      session, [write("# v1\n", 300), write("# v2, final\n", 0),
                reply("Done.")],
      check_dir=check_dir,
  )
  run(agent)
  assert memo.read_text() == "# v2, final\n" and agent.restored == []

  session = memo_task(task, 1000)
  memo.unlink()
  agent = Scripted(
      session,
      [write("# v1\n", 300), lambda m: (memo.unlink(), reply("Done."))[1]],
      lastgood=False, gate=False, check_dir=check_dir,
  )
  run(agent)
  assert not memo.exists() and agent.lastgood == {}


def test_budgeting_off_keeps_the_plain_checkpoints(task, check_dir):
  session = memo_task(task, 1000)
  agent = Scripted(
      session,
      [later(session, 450, reply(calls=(("bash", {"command": "true"}),))),
       reply("Done.")],
      budget=False, gate=False, check_dir=check_dir,
  )
  run(agent)
  notes = harness_notes(agent)
  assert notes == [
      notes[0]] and notes[0].startswith("45% of the time is used and these")
  assert "stop exploring" not in agent.prompts[0][0]["content"]

  session = memo_task(task, 10000)
  agent = Scripted(
      session,
      [later(session, 9600, reply(calls=(("bash", {"command": "true"}),))),
       reply("Done.")],
      budget=False, gate=False, check_dir=check_dir,
  )
  final = run(agent)
  assert agent.stopped_by == "" and final.startswith("Done.")


def run(agent):
  return asyncio.run(agent.run())


def test_large_deliverables_get_no_copy(task, check_dir, monkeypatch):
  import harness
  monkeypatch.setattr(harness, "LASTGOOD_MAX_BYTES", 100)
  session = task("", limit=1000)
  out = pathlib.Path(session.workdir, "output")
  session.instruction = f"Write {out}/small.md and {out}/big.csv."

  def write(messages):
    out.mkdir(exist_ok=True)
    (out / "small.md").write_text("# Small\n")
    (out / "big.csv").write_text("x,y\n" + "1,2\n" * 100)
    session.deadline -= 300
    return reply(calls=(("bash", {"command": "true"}),))

  agent = Scripted(session, [write, reply("Done.")], gate=False,
                   use_ledger=False, check_dir=check_dir)
  run(agent)
  assert [pathlib.Path(p).name for p in agent.lastgood] == ["small.md"]


def test_a_skeleton_at_the_hard_stop_gets_a_rescue(task, check_dir):
  session = memo_task(task, 10000)
  memo = ("write_file", {"path": "output/memo.md", "content": "# Memo\n42\n"})
  agent = Scripted(
      session,
      [
          later(session, 9550, reply(calls=(("bash", {"command": "true"}),))),
          reply(calls=(memo,)),
          reply("Summary: memo written at the end."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  rescue = [m["content"] for m in agent.messages
            if m["role"] == "user" and "have no content yet" in m["content"]]
  assert len(rescue) == 1 and "output/memo.md" in rescue[0]
  assert any(log.startswith("harness: rescue") for log in session.logs)
  assert agent.stopped_by == "hard stop"
  assert pathlib.Path(session.workdir, "output/memo.md").read_text() == "# Memo\n42\n"
  assert final.startswith("Summary: memo written")


def test_the_rescue_runs_only_calls_that_write_the_missing_file(
    task, check_dir):
  session = memo_task(task, 10000)
  memo = ("write_file", {"path": "output/memo.md", "content": "# Memo\n7\n"})
  read = ("bash", {"command": "touch read_ran"})
  agent = Scripted(
      session,
      [
          later(session, 9550, reply(calls=(("bash", {"command": "true"}),))),
          reply(calls=(read,)),
          reply(calls=(memo,)),
          reply("Summary: memo written in the rescue."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.refused == 1
  assert not pathlib.Path(session.workdir, "read_ran").exists()
  refusals = [m["content"] for m in agent.messages
              if m["role"] == "tool" and m["content"].startswith(
                  "[harness: not run.")]
  assert len(refusals) == 1 and "output/memo.md" in refusals[0]
  assert pathlib.Path(session.workdir, "output/memo.md").read_text() == (
      "# Memo\n7\n")
  assert final.startswith("Summary: memo written in the rescue.")


def test_half_the_budget_with_no_content_starts_a_draft_phase(
    task, check_dir):
  session = memo_task(task, 1000)
  memo = ("write_file", {"path": "output/memo.md", "content": "# Memo\n1\n"})
  read = ("bash", {"command": "touch read_ran"})
  agent = Scripted(
      session,
      [
          later(session, 520, reply(calls=(("bash", {"command": "true"}),))),
          reply(calls=(read,)),
          reply(calls=(memo,)),
          reply(calls=(read,)),
          reply("Done: memo written."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  notes = harness_notes(agent)
  assert any("For up to 8 turns only commands" in n for n in notes)
  assert agent.refused == 1
  # once the memo has content the draft phase ends and reads run again
  assert pathlib.Path(session.workdir, "read_ran").exists()
  assert any(log.startswith("harness: draft done") for log in session.logs)
  assert final.startswith("Done: memo written.")


def test_naming_the_file_in_a_comment_does_not_pass_the_draft_phase(
    task, check_dir):
  session = memo_task(task, 1000)
  gamed = ("bash", {"command": "# target: output/memo.md\ntouch read_ran"})
  writes = ("bash", {"command": "printf '# Memo\\n3\\n' > output/memo.md"})
  agent = Scripted(
      session,
      [
          later(session, 520, reply(calls=(("bash", {"command": "true"}),))),
          reply(calls=(gamed,)),
          reply(calls=(writes,)),
          reply("Done: memo written."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.refused == 1
  assert not pathlib.Path(session.workdir, "read_ran").exists()
  assert pathlib.Path(session.workdir, "output/memo.md").read_text() == (
      "# Memo\n3\n")
  assert final.startswith("Done: memo written.")


def test_no_draft_phase_when_the_deliverable_has_content(task, check_dir):
  session = memo_task(task, 1000)
  memo = ("write_file", {"path": "output/memo.md", "content": "# Memo\n1\n"})
  agent = Scripted(
      session,
      [
          reply(calls=(memo,)),
          later(session, 520, reply(calls=(("bash", {"command": "true"}),))),
          reply("Done: memo written."),
      ],
      check_dir=check_dir,
  )
  run(agent)
  assert agent.draft_left == 0 and agent.refused == 0
  assert not any("For up to" in n for n in harness_notes(agent))


def test_the_rescue_ends_after_its_requests(task, check_dir, monkeypatch):
  import harness
  monkeypatch.setattr(harness, "RESCUE_REQUESTS", 2)
  session = memo_task(task, 10000)
  noop = ("bash", {"command": "true"})
  agent = Scripted(
      session,
      [
          later(session, 9550, reply(calls=(noop,))),
          reply(calls=(noop,)),
          reply(calls=(noop,)),
          reply("Summary: memo not finished."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.rescue_left == 0
  assert agent.stopped_by == "hard stop"
  assert final.startswith("Summary: memo not finished.")


def zip_task(task, limit):
  session = task("", limit=limit)
  session.instruction = (
      f"Put calc.xlsx and memo.md in {session.workdir}/output/submission.zip.")
  return session


def test_a_placeholder_zip_does_not_end_the_draft_phase(task, check_dir):
  session = zip_task(task, 1000)
  placeholder = ("bash", {"command": (
      "mkdir -p output && cd output && printf 'placeholder\\n' > placeholder.txt"
      " && zip -q submission.zip placeholder.txt")})
  read = ("bash", {"command": "touch read_ran"})
  real = ("bash", {"command": (
      "cd output && printf '# Memo\\n3\\n' > memo.md"
      " && zip -q submission.zip memo.md")})
  agent = Scripted(
      session,
      [
          later(session, 520, reply(calls=(("bash", {"command": "true"}),))),
          reply(calls=(placeholder,)),
          reply(calls=(read,)),
          reply(calls=(real,)),
          reply(calls=(read,)),
          reply("Done: zip written."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  # the placeholder zip leaves the phase open, so the read is refused once
  assert agent.refused == 1
  assert pathlib.Path(session.workdir, "read_ran").exists()
  assert any(log.startswith("harness: draft done") for log in session.logs)
  assert final.startswith("Done: zip written.")


def test_a_headers_only_workbook_in_a_zip_does_not_end_the_draft_phase(
    task, check_dir):
  import openpyxl
  session = zip_task(task, 1000)
  for name, rows in (("empty.xlsx", []), ("filled.xlsx", [("A1", 3.5)])):
    book = openpyxl.Workbook()
    book.active.append(("Mark", "Load kN"))
    for row in rows:
      book.active.append(row)
    book.save(pathlib.Path(session.workdir, name))
  headers = ("bash", {"command": (
      "mkdir -p output && cp empty.xlsx output/calc.xlsx"
      " && cd output && zip -q submission.zip calc.xlsx")})
  read = ("bash", {"command": "touch read_ran"})
  filled = ("bash", {"command": (
      "cp filled.xlsx output/calc.xlsx && cd output"
      " && zip -q submission.zip calc.xlsx")})
  agent = Scripted(
      session,
      [
          later(session, 520, reply(calls=(("bash", {"command": "true"}),))),
          reply(calls=(headers,)),
          reply(calls=(read,)),
          reply(calls=(filled,)),
          reply(calls=(read,)),
          reply("Done: zip written."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.refused == 1
  assert pathlib.Path(session.workdir, "read_ran").exists()
  assert any(log.startswith("harness: draft done") for log in session.logs)
  assert final.startswith("Done: zip written.")


def budget_log(session):
  return [json.loads(log.split(" ", 2)[2]) for log in session.logs
          if log.startswith("harness: budget ")]


def test_a_task_with_many_deliverables_gets_the_long_budget(task, check_dir):
  session = task("", limit=None)
  names = ", ".join(f"{session.workdir}/output/part{i}.md" for i in range(6))
  session.instruction = f"Write these six files: {names}."
  agent = Scripted(session, [reply("Done.")], token_budget=1000,
                   token_budget_long=3000, check_dir=check_dir)
  run(agent)
  assert budget_log(session)[0]["deliverables"] == 6
  assert budget_log(session)[0]["long"] is True
  assert agent.token_budget == 3000


def test_a_small_task_keeps_the_base_budget(task, check_dir):
  session = memo_task(task, None)
  agent = Scripted(session, [reply("Done.")], token_budget=1000,
                   token_budget_long=3000, check_dir=check_dir)
  run(agent)
  assert budget_log(session)[0]["long"] is False
  assert agent.token_budget == 1000


def test_no_long_budget_set_logs_nothing(task, check_dir):
  session = memo_task(task, None)
  agent = Scripted(session, [reply("Done.")], token_budget=1000,
                   check_dir=check_dir)
  run(agent)
  assert budget_log(session) == [] and agent.token_budget == 1000


def test_the_total_token_cap_counts_cached_input(task, check_dir, monkeypatch):
  monkeypatch.setattr("harness.TOTAL_TOKENS", 1_000_000)
  agent = Scripted(memo_task(task, 10000), [], check_dir=check_dir,
                   token_budget=1_000_000)
  agent.tokens = {"input": 890_000, "cached": 880_000, "output": 10_000}
  assert agent.token_units() == 148_000
  assert agent.progress()[2] == 0.9


def test_the_default_effort_sends_no_level(task, check_dir, monkeypatch):
  monkeypatch.setattr("base_agent.EFFORT", "default")
  agent = Scripted(memo_task(task, 1000), [], check_dir=check_dir)
  assert agent.effort == {}
