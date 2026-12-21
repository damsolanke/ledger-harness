"""Test doubles: a local task session and a scripted model.

`FakeSession` stands in for `taskbridge.Session`: commands run with bash on
this machine from the task's working directory (a pytest temporary folder),
and files are read and written there. `Scripted` replaces the model's streamed
replies with a fixed script, so the harness loop runs without any endpoint.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import pathlib
import time
from typing import Any

import base_agent
import harness
import pytest
import taskbridge


class FakeSession:
  """Implements the parts of `taskbridge.Session` the harness uses."""

  def __init__(
      self,
      instruction: str,
      workdir: pathlib.Path | str,
      limit: float | None = None,
  ):
    self.instruction = instruction
    self.workdir = str(workdir)
    self.limits = {"agent_timeout_sec": limit, "exec_timeout_sec": 600}
    self.mcp_servers: list[dict[str, Any]] = []
    self.final_message = ""
    self.logs: list[str] = []
    self.usages: list[tuple[Any, ...]] = []
    self.commands: list[str] = []
    self.deadline = None if limit is None else time.monotonic() + limit

  def time_left(self) -> float | None:
    return None if self.deadline is None else self.deadline - time.monotonic()

  def _path(self, path: str) -> pathlib.Path:
    return pathlib.Path(
        path if path.startswith("/") else os.path.join(self.workdir, path)
    )

  async def exec(self, command: str, timeout_sec: int = 120) -> dict[str, Any]:
    self.commands.append(command)
    proc = await asyncio.create_subprocess_exec(
        "bash",
        "-c",
        command,
        cwd=self.workdir,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
      out, _ = await asyncio.wait_for(proc.communicate(), timeout_sec)
    except asyncio.TimeoutError:
      proc.kill()
      await proc.wait()
      return {"exit_code": 124, "output": "", "truncated": False,
              "timed_out": True}
    return {
        "exit_code": proc.returncode,
        "output": out.decode("utf-8", "replace"),
        "truncated": False,
        "timed_out": False,
    }

  async def read_file(self, path: str) -> bytes:
    p = self._path(path)
    if not p.is_file():
      raise taskbridge.TaskError(f"{path}: no such file")
    return p.read_bytes()

  async def write_file(
      self, path: str, data: bytes | str, append: bool = False
  ) -> int:
    p = self._path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = data.encode() if isinstance(data, str) else bytes(data)
    with open(p, "ab" if append else "wb") as fh:
      fh.write(data)
    return p.stat().st_size

  async def log(self, text: str) -> None:
    self.logs.append(text)

  async def usage(self, *args: Any, **kwargs: Any) -> None:
    self.usages.append((args, kwargs))


_ids = itertools.count(1)


def reply(
    text: str = "",
    calls: tuple[tuple[str, dict[str, Any]], ...] = (),
    finish: str | None = None,
) -> base_agent.Reply:
  """Builds a finished model reply with the given text and tool calls."""
  r = base_agent.Reply()
  r.text = text
  for n, (name, args) in enumerate(calls):
    r.calls[n] = {
        "id": f"call_{next(_ids)}",
        "name": name,
        "arguments": json.dumps(args),
        "extra": {},
        "function_extra": {},
    }
  r.finish = finish or ("tool_calls" if calls else "stop")
  return r


class Scripted(harness.Harness):
  """The harness with its model calls answered from `script` in order."""

  def __init__(self, session: Any, script: list[Any], **kwargs: Any):
    if "harness_dir" not in kwargs:
      # Keep the harness's own files (snapshots, index, notes) next to the
      # test's check folder, never in this machine's /tmp/harness.
      base = pathlib.Path(kwargs.get("check_dir") or session.workdir).parent
      kwargs["harness_dir"] = str(base / "harness")
    # An audit adds model calls after the last scripted step; only the audit
    # tests script them.
    kwargs.setdefault("audit_pass", False)
    super().__init__(session, **kwargs)
    self.script = list(script)
    self.prompts: list[list[dict[str, Any]]] = []

  async def stream(self, messages, tool_choice, reserve, head=None):
    self.prompts.append([dict(m) for m in messages])
    step = self.script.pop(0) if self.script else reply("Done.")
    return step(messages) if callable(step) else step


@pytest.fixture
def task(tmp_path):
  """Returns a factory for a FakeSession rooted in a temporary folder."""
  app = tmp_path / "app"
  app.mkdir()

  def make(instruction: str, limit: float | None = None) -> FakeSession:
    return FakeSession(instruction, app, limit)

  return make


@pytest.fixture
def check_dir(tmp_path):
  return str(tmp_path / "harness_checks")
