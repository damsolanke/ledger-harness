"""The reviewer pass: parsing, the reviewer's message, and the fix round."""

import asyncio
import pathlib

import docx
import openai
import review
from tests.conftest import Scripted, reply

BRIEF = " ".join(
    f"Item {n}: the report states the governing load case, its source clause"
    " and the resulting demand." for n in range(1, 13)
)
HARD = (
    "text = open('output/report.md').read()\n"
    "report('Capacity' in text, 'capacity stated')\n"
)


def long_task(session):
  # a new task starts without the report an earlier run left in the folder
  pathlib.Path(session.workdir, "output/report.md").unlink(missing_ok=True)
  session.instruction = (
      f"Write the design report to {session.workdir}/output/report.md. "
      + BRIEF
  )
  assert len(session.instruction) >= 800
  return session


def first_version():
  return reply(calls=(
      ("write_file", {"path": "output/report.md",
                      "content": "# Report\nCapacity 120 kN.\n"}),
      ("ledger_add", {"text": "Report states the capacity", "kind": "hard",
                      "source": "task", "check": HARD}),
  ))


def run(agent):
  return asyncio.run(agent.run())


def review_notes(agent):
  return [m["content"] for m in agent.messages
          if m["role"] == "user" and "independent reviewer" in str(m["content"])]


def reviewer_prompts(agent):
  return [p for p in agent.prompts
          if p[0]["content"].startswith("You are a licensed professional")]


def test_parse_lists_and_none():
  assert review.parse("NO DEFECTS") == []
  assert review.parse("**No defects.**") == []
  assert review.parse("") == []
  assert review.parse("The submission looks complete.") == []
  got = review.parse(
      "Findings:\n1. [major] report.md: no load case (requirement: task)\n"
      "2) [minor] calc.xlsx: units missing\n- [critical] pile cap omitted\n",
      limit=2,
  )
  assert got == ["[major] report.md: no load case (requirement: task)",
                 "[minor] calc.xlsx: units missing"]
  assert review.severities(got + ["no tag"]) == {
      "major": 1, "minor": 1, "untagged": 1}


def test_request_keeps_short_files_whole_and_cuts_long_ones():
  docs = [
      {"path": "/app/out/a.md", "size": 10, "kind": "md", "text": "short"},
      {"path": "/app/out/b.csv", "size": 9000, "kind": "csv",
       "text": "x" * 9000, "chars": 9000},
      {"path": "/app/out/c.pdf", "size": 5, "kind": "pdf", "text": "",
       "note": "no text found"},
  ]
  assert review.allocate([5, 9000, 0], 1000) == [5, 995, 0]
  msg = review.request("Task text", "- C1 [hard, pass] x", "Summary", docs,
                       notes="assumed exposure C", budget=1000)
  assert msg.index("## Task") < msg.index("## Constraint ledger")
  assert "## Engineer's notes\nassumed exposure C" in msg
  assert "### /app/out/a.md (10 bytes, md)\nshort" in msg
  assert "x" * 995 in msg and "x" * 996 not in msg
  assert "[... cut: 9000 characters in all]" in msg
  assert "[no text found]" in msg


def test_defects_open_a_fix_round_that_is_kept(task, check_dir):
  session = long_task(task(""))
  agent = Scripted(
      session,
      [
          first_version(),
          reply("Done: report written."),
          reply("1. [major] output/report.md: no load combination is stated"
                " (requirement: task item 1)\n2. [minor] output/report.md:"
                " the capacity has no source (requirement: task)"),
          reply(calls=(("write_file", {
              "path": "output/report.md",
              "content": "# Report\nCapacity 120 kN (table 4).\n"
                         "Governing case 1.2D + 1.6L.\n"}),)),
          reply("Done: report with the load case and sources."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  prompts = reviewer_prompts(agent)
  assert len(prompts) == 1 and len(prompts[0]) == 2  # a fresh conversation
  sent = prompts[0][1]["content"]
  assert "## Task" in sent and "Report states the capacity" in sent
  assert "Capacity 120 kN." in sent  # the deliverable, read in the container
  assert "## Engineer's summary\nDone: report written." in sent
  notes = review_notes(agent)
  assert len(notes) == 1
  assert "1. [major] output/report.md: no load combination" in notes[0]
  assert [r["kind"] for r in agent.rounds_log] == ["review"]
  assert agent.rounds_log[0]["outcome"] == "kept"
  assert agent.review_log["severity"] == {"major": 1, "minor": 1}
  assert final.startswith("Done: report with the load case")


def test_a_fix_that_breaks_a_passing_check_is_undone(task, check_dir):
  session = long_task(task(""))
  agent = Scripted(
      session,
      [
          first_version(),
          reply("Done: report written."),
          reply("1. [major] output/report.md: wording is unclear"),
          reply(calls=(("write_file", {
              "path": "output/report.md", "content": "# Report\nRewritten.\n"
          }),)),
          reply("Done: rewrote the report."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.rounds_log[0]["outcome"] == "reverted"
  assert "C1" in agent.rounds_log[0]["reason"]
  report = pathlib.Path(session.workdir, "output/report.md").read_text()
  assert report == "# Report\nCapacity 120 kN.\n"
  assert final.startswith("Done: report written.")


def test_no_defects_short_tasks_and_the_switch(task, check_dir):
  session = long_task(task(""))
  agent = Scripted(
      session,
      [first_version(), reply("Done: report written."), reply("NO DEFECTS")],
      check_dir=check_dir,
  )
  final = run(agent)
  assert len(reviewer_prompts(agent)) == 1 and not review_notes(agent)
  assert agent.review_log["outcome"] == "no defects"
  assert agent.rounds_log == [] and final.startswith("Done: report written.")

  short = task("Write output/report.md with the capacity.")
  agent = Scripted(short, [first_version(), reply("Done.")],
                   check_dir=check_dir)
  run(agent)
  assert reviewer_prompts(agent) == [] and agent.review_log == {}

  session = long_task(task(""))
  agent = Scripted(session, [first_version(), reply("Done.")],
                   review_pass=False, check_dir=check_dir)
  run(agent)
  assert reviewer_prompts(agent) == [] and len(agent.prompts) == 2


def test_a_failed_review_call_does_not_stop_the_run(task, check_dir):
  session = long_task(task(""))

  def broken(messages):
    raise openai.OpenAIError("the endpoint refused the request")

  agent = Scripted(
      session, [first_version(), reply("Done: report written."), broken],
      check_dir=check_dir,
  )
  final = run(agent)
  assert agent.review_log["outcome"] == "failed"
  assert final.startswith("Done: report written.")
  assert any("side call failed" in log for log in session.logs)


def test_review_is_skipped_without_time_to_fix(task, check_dir):
  session = long_task(task("", limit=1000))

  def late(messages):
    session.deadline = session.deadline - 1000 + 300  # 300 s left
    return reply("Done: report written.")

  agent = Scripted(session, [first_version(), late], check_dir=check_dir)
  run(agent)
  assert agent.review_log["outcome"] == "skipped: too little time"
  assert reviewer_prompts(agent) == []


def test_deliverable_texts_with_and_without_python(task, check_dir):
  session = task("")
  app = session.workdir
  session.instruction = (f"Save the memo to {app}/output/memo.docx and the"
                         f" table to {app}/output/table.csv.")
  agent = Scripted(session, [], check_dir=check_dir)
  asyncio.run(agent.setup())
  d = docx.Document()
  d.add_paragraph("Bearing pressure 140 kPa, within 150 kPa.")
  d.save(f"{app}/output/memo.docx")
  pathlib.Path(app, "output/table.csv").write_text("pile,load\nP1,800\n")
  docs = {pathlib.Path(d["path"]).name: d
          for d in asyncio.run(agent.deliverable_texts(5000, 60))}
  assert "Bearing pressure 140 kPa" in docs["memo.docx"]["text"]
  assert docs["table.csv"]["text"].startswith("pile,load")
  agent.has_python = False
  docs = {pathlib.Path(d["path"]).name: d
          for d in asyncio.run(agent.deliverable_texts(5000, 60))}
  assert docs["table.csv"]["text"].startswith("pile,load")
  assert "no python3" in docs["memo.docx"]["note"]


def test_a_tool_call_instead_of_a_review_gets_one_retry(task, check_dir):
  session = long_task(task(""))
  stray = reply(calls=(("bash", {"command": "cat output/report.md"}),))
  agent = Scripted(
      session,
      [
          first_version(),
          reply("Done: report written."),
          stray,
          reply("1. [major] output/report.md: no load case is stated"),
          reply("Done: added the load case."),
      ],
      check_dir=check_dir,
  )
  run(agent)
  prompts = reviewer_prompts(agent)
  assert len(prompts) == 2
  assert not prompts[0][1]["content"].endswith(review.NO_TOOLS)
  assert prompts[1][1]["content"].endswith(review.NO_TOOLS)
  assert "You have no tools" in prompts[0][0]["content"]
  assert agent.review_log["outcome"] == "fix round"
  assert any("answered with a tool call" in log for log in session.logs)

  session = long_task(task(""))
  agent = Scripted(
      session,
      [first_version(), reply("Done: report written."), stray, stray],
      check_dir=check_dir,
  )
  final = run(agent)
  assert len(reviewer_prompts(agent)) == 2
  assert agent.review_log["outcome"] == "empty reply"
  assert final.startswith("Done: report written.")


def finalize_steps(reviewer_reply=None):
  from tests.test_budget import used
  noop = ("bash", {"command": "true"})
  steps = [
      used(200, 10, step=first_version()),      # 250 units: 25%
      used(400, 80, cached=300, step=reply(calls=(noop,))),  # 780: 78%
      used(100, 10, step=reply(calls=(noop,))),  # 930: 93%, finalize
  ]
  if reviewer_reply is not None:
    steps.append(reply(reviewer_reply))
  return steps


def test_the_reviewer_runs_at_finalize_when_no_answer_came_yet(task, check_dir):
  from tests.test_budget import harness_notes
  session = long_task(task(""))
  agent = Scripted(
      session,
      finalize_steps(
          "1. [major] output/report.md: model CTX-1 is used but the catalogue"
          " does not list it (requirement: task item 2)"
      ) + [
          reply(calls=(("write_file", {
              "path": "output/report.md",
              "content": "# Report\nCapacity 120 kN (table 4).\nModel CTX-2.\n"}),)),
          reply("Done: report fixed."),
      ],
      token_budget=1000,
      check_dir=check_dir,
  )
  final = run(agent)
  notes = harness_notes(agent)
  finalize = [n for n in notes if "Finalize now" in n]
  assert len(finalize) == 1
  assert "independent reviewer" in finalize[0]
  assert "1. [major] output/report.md: model CTX-1 is used" in finalize[0]
  assert len(reviewer_prompts(agent)) == 1  # not again after the answer
  assert agent.review_log["at"] == "finalize"
  assert agent.review_log["outcome"] == "defects, listed in the finalize note"
  assert final.startswith("Done: report fixed.")


def test_the_finalize_review_can_be_switched_off(task, check_dir, monkeypatch):
  import harness
  from tests.test_budget import harness_notes
  monkeypatch.setattr(harness, "REVIEW_AT_FINALIZE", False)
  session = long_task(task(""))
  agent = Scripted(
      session,
      finalize_steps() + [reply("Done: report written."), reply("NO DEFECTS")],
      token_budget=1000,
      check_dir=check_dir,
  )
  run(agent)
  notes = harness_notes(agent)
  assert not any("independent reviewer" in n for n in notes)
  assert len(reviewer_prompts(agent)) == 1  # the usual review after the answer
  assert "at" not in agent.review_log
  assert agent.review_log["outcome"] == "no defects"


def test_the_reviewer_prompt_asks_for_undefined_identifiers():
  assert "does not contain, or spells differently" in review.REVIEWER


def fix(text):
  return reply(calls=(("write_file", {
      "path": "output/report.md",
      "content": f"# Report\nCapacity 120 kN (table 4).\n{text}\n"}),))


def test_a_second_review_reads_the_fixed_files(task, check_dir, monkeypatch):
  monkeypatch.setattr("harness.REVIEW_ROUNDS", 2)
  agent = Scripted(
      long_task(task("")),
      [
          first_version(),
          reply("Done: report written."),
          reply("1. [major] output/report.md: no load combination is stated"),
          fix("Governing case 1.2D + 1.6L."),
          reply("Done: load case added."),
          reply("1. [minor] output/report.md: the demand has no unit"),
          fix("Governing case 1.2D + 1.6L, demand 96 kN."),
          reply("Done: units added."),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  prompts = reviewer_prompts(agent)
  assert len(prompts) == 2  # a new conversation each time, and no third one
  assert "Governing case 1.2D + 1.6L." in prompts[1][1]["content"]
  assert len(review_notes(agent)) == 2
  assert [r["kind"] for r in agent.rounds_log] == ["review", "review"]
  assert agent.review_log["round"] == 2
  assert final.startswith("Done: units added.")


def test_a_clean_second_review_ends_the_reviews(task, check_dir, monkeypatch):
  monkeypatch.setattr("harness.REVIEW_ROUNDS", 3)
  agent = Scripted(
      long_task(task("")),
      [
          first_version(),
          reply("Done: report written."),
          reply("1. [major] output/report.md: no load combination is stated"),
          fix("Governing case 1.2D + 1.6L."),
          reply("Done: load case added."),
          reply("NO DEFECTS"),
      ],
      check_dir=check_dir,
  )
  final = run(agent)
  assert len(reviewer_prompts(agent)) == 2
  assert agent.review_log["outcome"] == "no defects"
  assert final.startswith("Done: load case added.")
