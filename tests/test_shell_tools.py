"""Harness tools typed into bash are run as the tools."""

import harness

TOOLS = harness.INDEX_TOOLS


def test_the_forms_open_weight_models_type():
  call = harness.shell_tool_call
  assert call("doc_read --path /a/b.docx", TOOLS) == ("doc_read", {"path": "/a/b.docx"})
  assert call("doc_read path=/a/b.docx", TOOLS) == ("doc_read", {"path": "/a/b.docx"})
  assert call("# read the memo\ndoc_read --path '/a/b c.pdf' --start_line 40", TOOLS) == (
      "doc_read", {"path": "/a/b c.pdf", "start_line": 40})
  assert call('doc_search --query "design criteria memo" --k 5', TOOLS) == (
      "doc_search", {"query": "design criteria memo", "k": 5})
  assert call("doc_search query=cooling --path /x/specs", TOOLS) == (
      "doc_search", {"query": "cooling", "path": "/x/specs"})
  assert call("doc_search --path /x/site/ -- tower basin", TOOLS) == (
      "doc_search", {"query": "tower basin", "path": "/x/site/"})


def test_real_shell_commands_are_left_alone():
  call = harness.shell_tool_call
  assert call("ls -R /filesystem", TOOLS) is None
  assert call("doc_read --path /a\nls", TOOLS) is None  # more than the tool
  assert call("doc_read --start_line 3", TOOLS) is None  # no path
  assert call("view_image /a.png", TOOLS) is None  # not offered in TOOLS
  assert call("doc_read --path '/a", TOOLS) is None  # unbalanced quote
