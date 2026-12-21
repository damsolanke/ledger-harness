"""Fresh runs: run a submitted script the way the grader does.

Some tasks deliver a script (output/solution.py, say) that the grader runs in
a clean copy of the task folder to produce the graded files. A file the model
built by hand during the run is then not there, and a script that only worked
next to leftover files writes nothing. This module finds such scripts and the
files they must produce, and builds the shell command that copies the working
directory to a temporary folder, deletes the expected outputs from the copy,
runs the script there with a time limit and reports what it produced.

Detection is deliberately narrow, so that an ordinary deliverable never
becomes a script to run:

- A script is a tracked deliverable ending in .py or .sh that the instruction
  describes as run: a command names it (`python output/solution.py`), or a
  sentence that names it also says run, execute or invoke.
- Its expected outputs are the other deliverables named in the sentences about
  running it: a sentence that names the script or its command, refers to it
  ("the script", "your solution", a sentence starting with "It"), and says
  run, execute, invoke, produce, generate, write or create; a sentence ending
  in a colon takes the list lines that follow it.
- A script with no expected output under the working directory gets no check.
"""

from __future__ import annotations

import dataclasses
import json
import posixpath
import re
import shlex
from typing import Any

import deliverables

SCRIPT_KINDS = ("py", "sh")
DIRECTIVE = "fresh_run"
RUN_CUE = re.compile(
    r"\b(run|runs|running|rerun|re-run|execut\w*|invok\w*|entry ?point)\b",
    re.I)
MAKE_CUE = re.compile(
    r"\b(produc\w*|generat\w*|writ\w*|wrote|creat\w*|output\w*|sav\w*|emit\w*|"
    r"build\w*|export\w*)\b", re.I)
REFERS = re.compile(
    r"\b(the|your|this|that|submitted|submission) (script|program|solution|"
    r"code|entry ?point)\b|^\s*(it|when run|when executed|running it)\b|"
    r"\b(runs?|executes?|invokes?|calls?) it\b", re.I)
COMMAND = re.compile(
    r"(?<![\w/.-])(python3?|bash|sh)\s+((?:-\S+\s+)*)([^\s`'\"]+\.(?:py|sh))\b")
TICKED = re.compile(r"`([^`\n]+)`")
FOLDER_HINT = re.compile(
    r"\b(?:from|in|inside|within)\s+(?:the\s+)?`?([\w./-]+?)/?`?\s+"
    r"(?:folder|directory|dir)\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n")
LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
# Folders and files a fresh copy leaves out: caches and version control.
EXCLUDE = (".git", "__pycache__", ".cache", ".venv", "venv", "node_modules",
           ".mypy_cache", ".pytest_cache", ".ipynb_checkpoints")
MARK = "@@FRESH@@"
TAIL_BYTES = 1500
STDOUT_BYTES = 600


@dataclasses.dataclass
class Plan:
  """A script to run fresh and the files it must produce."""

  script: str  # absolute container path
  expects: list[str]  # absolute container paths under the working directory
  command: str = ""  # the instruction's command, "" for the default
  cwd: str = "."  # where the command runs, relative to the copy's root
  reason: str = ""
  outside: list[str] = dataclasses.field(default_factory=list)

  def check(self) -> str:
    """The ledger check line that runs this plan."""
    args: dict[str, Any] = {"script": self.script, "expects": self.expects}
    if self.command:
      args["command"] = self.command
    if self.cwd not in ("", "."):
      args["cwd"] = self.cwd
    return f"#{DIRECTIVE} " + json.dumps(args)

  def requirement(self, workdir: str) -> str:
    names = ", ".join(rel(p, workdir) for p in self.expects)
    return (
        f"The submitted script {rel(self.script, workdir)}, run by itself in a"
        f" clean copy of the task folder as the grader runs it, produces"
        f" {names}"
    )


def rel(path: str, workdir: str) -> str:
  """`path` relative to `workdir` if it is under it, else unchanged."""
  root = posixpath.normpath(workdir).rstrip("/") + "/"
  return path[len(root):] if path.startswith(root) else path


def under(path: str, workdir: str) -> bool:
  root = posixpath.normpath(workdir).rstrip("/")
  return bool(root) and path.startswith(root + "/")


def sentences(text: str) -> list[str]:
  """Splits `text` into sentences; a line ending in ":" keeps its list."""
  lines = SENTENCE.split(text or "")
  out: list[str] = []
  keep_list = False
  for line in lines:
    if not line.strip():
      keep_list = False
      continue
    if keep_list and LIST_LINE.match(line) and out:
      out[-1] += "\n" + line
      continue
    out.append(line)
    keep_list = line.rstrip().endswith(":")
  return out


def _mentions(sentence: str, path: str, workdir: str) -> bool:
  """Whether `sentence` names `path` (absolute, relative or bare name)."""
  relative = rel(path, workdir)
  for form in {path, relative, "./" + relative}:
    if re.search(rf"(?<![\w/.-]){re.escape(form)}(?![\w/-])", sentence):
      return True
  base = posixpath.basename(path)
  return bool(re.search(rf"(?<![\w/.-]){re.escape(base)}(?![\w/-])",
                        sentence))


def find_command(instruction: str, script: str, workdir: str) -> tuple[str, str]:
  """The instruction's command for `script` and the folder it runs from.

  Returns:
    (command, cwd relative to the working directory), or ("", ".") when the
    instruction names no command. A command naming the script by its bare
    name, or a phrase like "from the output folder", runs from the script's
    folder.
  """
  folder = posixpath.dirname(rel(script, workdir)) or "."
  found = ""
  for m in TICKED.finditer(instruction):
    inner = m.group(1).strip()
    if COMMAND.search(inner) and _mentions(inner, script, workdir):
      found = inner
      break
  if not found:
    for m in COMMAND.finditer(instruction):
      if _mentions(m.group(3), script, workdir):
        found = f"{m.group(1)} {m.group(2)}{m.group(3)}".strip()
        break
  cwd = "."
  if found and not found.lstrip().startswith("cd "):
    named = [m.group(3) for m in COMMAND.finditer(found)]
    if named and "/" not in named[0] and folder != ".":
      cwd = folder
  elif not found and folder != ".":
    for m in FOLDER_HINT.finditer(instruction):
      hint = m.group(1).strip("./")
      if hint and deliverables.resolve(hint, workdir) == posixpath.join(
          posixpath.normpath(workdir), folder):
        cwd = folder
        break
  return found, cwd


def detect(
    instruction: str, paths: list[str], workdir: str
) -> list[Plan]:
  """Finds the deliverable scripts the grader runs and what they produce.

  Args:
    instruction: The task's instruction.
    paths: The tracked deliverables (absolute paths).
    workdir: The task's working directory.

  Returns:
    One plan per script with at least one expected output under `workdir`.
  """
  text = instruction or ""
  scripts = [p for p in paths if deliverables.kind_of(p) in SCRIPT_KINDS]
  plans = []
  for script in scripts:
    command, cwd = find_command(text, script, workdir)
    parts = sentences(text)
    about = []  # sentences about running the script
    run_described = bool(command)
    for n, s in enumerate(parts):
      named = _mentions(s, script, workdir) or bool(command and command in s)
      # "the script" may be introduced a sentence or two before or after
      refers = bool(REFERS.search(s)) and any(
          _mentions(p, script, workdir) for p in parts[max(0, n - 2):n + 4])
      if (named or refers) and RUN_CUE.search(s):
        run_described = True
      if (named or refers) and (RUN_CUE.search(s) or MAKE_CUE.search(s)):
        about.append(s)
    if not run_described:
      continue
    others = [p for p in paths if p != script
              and deliverables.kind_of(p) not in SCRIPT_KINDS]
    named_out = [p for p in others
                 if any(_mentions(s, p, workdir) for s in about)]
    reason = "named command" if command else "run sentence"
    if not named_out:
      # what the script writes is often stated in the sentences right
      # after the one that names it
      after = [t for n in range(len(parts)) if _mentions(parts[n], script, workdir)
               for t in parts[n + 1:n + 4] if MAKE_CUE.search(t)]
      named_out = [p for p in others
                   if any(_mentions(s, p, workdir) for s in after)]
      if named_out:
        reason += ", outputs named after the script"
    expects = [p for p in named_out if under(p, workdir)]
    if not expects:
      # a run script with no named outputs: expect the other deliverables
      # in its own folder
      folder = posixpath.dirname(script)
      expects = [p for p in others if posixpath.dirname(p) == folder
                 and under(p, workdir)]
      reason += ", outputs from the script's folder"
    if not expects:
      continue
    plans.append(Plan(
        script=script, expects=expects, command=command, cwd=cwd,
        reason=reason,
        outside=[p for p in named_out if p not in expects],
    ))
  return plans


RUN_SCRIPT = r"""
src={src}; base={base}; cwd_rel={cwd}; secs={secs}; cap_kb={cap_kb}
mark={mark}
rm -rf "$base"/run.* "$base/out" 2>/dev/null
mkdir -p "$base" || {{ echo "${{mark}}error cannot create $base"; exit 0; }}
tmp=$(mktemp -d "$base/run.XXXXXX") || {{ echo "${{mark}}error mktemp failed"; exit 0; }}
copy="$tmp/work"; mkdir -p "$copy" "$tmp/orig" "$base/out"
total=$(du -sk "$src" 2>/dev/null | awk '{{print $1+0}}')
skip=$(find "$src" \( {prune} \) -prune -print 2>/dev/null | while IFS= read -r d; do du -sk "$d" 2>/dev/null; done | awk '{{s+=$1}} END {{print s+0}}')
kb=$(( ${{total:-0}} - ${{skip:-0}} ))
echo "${{mark}}copy_kb $kb"
if [ "$kb" -gt "$cap_kb" ]; then echo "${{mark}}error the working directory is ${{kb}} KB, over the ${{cap_kb}} KB cap of a fresh copy"; rm -rf "$tmp"; exit 0; fi
if command -v tar >/dev/null 2>&1 && ( cd "$src" && tar -cf - {tar_ex} . ) | ( cd "$copy" && tar -xf - ) 2>/dev/null; then :; else
  rm -rf "$copy"; mkdir -p "$copy"
  cp -a "$src/." "$copy/" 2>/dev/null || {{ echo "${{mark}}error the copy failed"; rm -rf "$tmp"; exit 0; }}
  find "$copy" \( {prune} \) -prune -exec rm -rf {{}} + 2>/dev/null
fi
n=0
for r in {expects}; do
  n=$((n+1))
  rm -rf "$copy/$r"
  if [ -e "$src/$r" ]; then cp -a "$src/$r" "$tmp/orig/$n" 2>/dev/null; fi
done
before=$(for r in {expects}; do [ -f "$src/$r" ] && cksum "$src/$r"; done 2>/dev/null)
net=""
if command -v unshare >/dev/null 2>&1 && unshare -n true 2>/dev/null; then net="unshare -n"; fi
lim=""
if timeout -k 1 5 true 2>/dev/null; then lim="timeout -k 5 $secs"
elif timeout 5 true 2>/dev/null; then lim="timeout $secs"; fi
echo "${{mark}}isolated ${{net:+1}}"
start=$(date +%s)
( cd "$copy/$cwd_rel" && export PYTHONDONTWRITEBYTECODE=1 FRESH_ROOT="$copy" && $net $lim bash -c {run} ) >"$tmp/stdout" 2>"$tmp/stderr" </dev/null
rc=$?
echo "${{mark}}rc $rc"
echo "${{mark}}seconds $(( $(date +%s) - start ))"
n=0
for r in {expects}; do
  n=$((n+1)); f="$copy/$r"
  if [ -f "$f" ]; then
    s=$(wc -c < "$f" | tr -d ' '); m=$(head -c 8 "$f" | od -An -tx1 | tr -d ' \n')
    cp -a "$f" "$base/out/$n" 2>/dev/null
    printf '%sout F\t%s\t%s\t%s\n' "$mark" "$s" "${{m:--}}" "$r"
  elif [ -d "$f" ]; then printf '%sout D\t0\t-\t%s\n' "$mark" "$r"
  else printf '%sout M\t0\t-\t%s\n' "$mark" "$r"; fi
  if [ -f "$src/$r" ]; then printf '%sreal\t%s\t%s\n' "$mark" "$(wc -c < "$src/$r" | tr -d ' ')" "$r"; fi
done
after=$(for r in {expects}; do [ -f "$src/$r" ] && cksum "$src/$r"; done 2>/dev/null)
if [ "$before" != "$after" ]; then
  n=0
  for r in {expects}; do
    n=$((n+1))
    if [ -e "$tmp/orig/$n" ]; then
      if ! cmp -s "$tmp/orig/$n" "$src/$r" 2>/dev/null; then
        echo "${{mark}}outside $r"; rm -rf "$src/$r"; cp -a "$tmp/orig/$n" "$src/$r"
      fi
    elif [ -e "$src/$r" ]; then echo "${{mark}}outside $r"; rm -rf "$src/$r"
    fi
  done
fi
echo "${{mark}}stdout"; tail -c {out_bytes} "$tmp/stdout"; echo
echo "${{mark}}stderr"; tail -c {tail_bytes} "$tmp/stderr"; echo
echo "${{mark}}end"
rm -rf "$tmp"
"""


def default_command(script: str, workdir: str, cwd: str) -> str:
  """`python3 <script>` (or `bash` for .sh), relative to where it runs."""
  path = rel(script, workdir)
  if cwd not in ("", "."):
    path = posixpath.relpath(path, cwd)
  interp = "bash" if deliverables.kind_of(script) == "sh" else "python3"
  return f"{interp} {shlex.quote(path)}"


def run_command(
    plan: Plan, workdir: str, base: str, seconds: int, cap_kb: int
) -> str:
  """The shell command for one fresh run of `plan`.

  The copy goes to a new folder under `base` and is deleted at the end; the
  produced outputs stay in `base`/out/<n> (n counting the expected outputs
  from 1) for the harness to read. An expected output the run changed in the
  real working directory (a script writing to absolute paths) is put back.
  """
  q = shlex.quote
  src = posixpath.normpath(workdir)
  command = plan.command or default_command(plan.script, workdir, plan.cwd)
  # an absolute path into the working directory points into the copy instead
  command = command.replace(src.rstrip("/") + "/", '"$FRESH_ROOT"/')
  command = (
      'command -v python >/dev/null 2>&1 || python() { python3 "$@"; }; '
      + command
  )
  prune = " -o ".join(f"-name {q(n)}" for n in EXCLUDE)
  tar_ex = " ".join(f"--exclude={q(n)}" for n in EXCLUDE)
  expects = " ".join(q(rel(p, workdir)) for p in plan.expects)
  return RUN_SCRIPT.format(
      src=q(src), base=q(base), cwd=q(plan.cwd or "."), secs=int(seconds),
      cap_kb=int(cap_kb), mark=q(MARK), prune=prune, tar_ex=tar_ex,
      expects=expects,
      run=q(command), out_bytes=STDOUT_BYTES, tail_bytes=TAIL_BYTES,
  )


@dataclasses.dataclass
class Output:
  rel: str
  state: str  # F (file), D (folder) or M (missing)
  size: int = 0
  magic: str = ""
  real_size: int | None = None  # the interactive copy's size, if any


@dataclasses.dataclass
class RunResult:
  """What one fresh run printed."""

  error: str = ""  # the harness could not run it (copy failed, too large)
  rc: int | None = None
  seconds: float = 0.0
  copy_kb: int = 0
  isolated: bool = False
  outputs: list[Output] = dataclasses.field(default_factory=list)
  outside: list[str] = dataclasses.field(default_factory=list)
  stdout: str = ""
  stderr: str = ""


def parse(output: str) -> RunResult:
  """Reads the marked lines of a `run_command` run."""
  res = RunResult()
  real: dict[str, int] = {}
  section, chunks = "", {"stdout": [], "stderr": []}
  for line in (output or "").splitlines():
    if not line.startswith(MARK):
      if section in chunks:
        chunks[section].append(line)
      continue
    body = line[len(MARK):]
    word, _, rest = body.partition(" ")
    if body in ("stdout", "stderr"):
      section = body
      continue
    if body == "end":
      section = ""
      continue
    section = ""
    if word == "error":
      res.error = rest.strip()
    elif word == "rc" and rest.strip().lstrip("-").isdigit():
      res.rc = int(rest)
    elif word == "seconds" and rest.strip().isdigit():
      res.seconds = float(rest)
    elif word == "copy_kb" and rest.strip().lstrip("-").isdigit():
      res.copy_kb = int(rest)
    elif word == "isolated":
      res.isolated = rest.strip() == "1"
    elif word == "outside":
      res.outside.append(rest.strip())
    elif word == "out":
      parts = rest.split("\t")
      if len(parts) == 4:
        res.outputs.append(Output(
            parts[3], parts[0], int(parts[1]) if parts[1].isdigit() else 0,
            "" if parts[2] == "-" else parts[2]))
    elif body.startswith("real\t"):
      parts = body.split("\t")
      if len(parts) == 3 and parts[1].isdigit():
        real[parts[2]] = int(parts[1])
  for out in res.outputs:
    out.real_size = real.get(out.rel)
  res.stdout = "\n".join(chunks["stdout"]).strip()
  res.stderr = "\n".join(chunks["stderr"]).strip()
  return res
