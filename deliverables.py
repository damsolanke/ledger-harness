"""Deliverable discovery, skeleton files and status checks.

A task's instruction names the files it wants back. This module finds those
paths, writes a valid skeleton for document-type deliverables before the model
starts (so a gradable file exists from the first minute), and checks each
deliverable's state in the task container with a single shell command.
"""

from __future__ import annotations

import dataclasses
import hashlib
import io
import posixpath
import re
import shlex
import time
from typing import Any

# File types a task may ask for. A path whose extension is not listed is
# treated as prose ("version 1.2"), not as a file.
KNOWN_EXT = frozenset({
    "csv", "dgn", "doc", "docx", "dwg", "dxf", "fcstd", "geojson", "htm",
    "html", "ifc", "ipynb", "jpeg", "jpg", "json", "kml", "md", "ods", "odt",
    "pdf", "png", "pptx", "py", "rtf", "step", "stl", "stp", "svg", "tex",
    "toml", "tsv", "txt", "xls", "xlsm", "xlsx", "xml", "yaml", "yml", "zip",
})
# Tables whose data rows can be counted by lines.
TABLE_KINDS = frozenset({"csv", "tsv"})
ZIP_KINDS = frozenset({"docx", "xlsx", "xlsm", "pptx", "zip", "fcstd", "odt",
                       "ods"})
MAGIC = {"pdf": ("25504446",), "png": ("89504e47",),
         "ifc": ("49534f2d",)}  # "%PDF", PNG signature, "ISO-" (ISO-10303-21)
ZIP_MAGIC = ("504b0304", "504b0506", "504b0708")
# Skeletons are written only for these kinds by default: a placeholder in a
# data file (csv, json, xlsx, zip) could pass for an answer and is left to the
# model.
SKELETON_KINDS = frozenset({"md", "docx"})

_SEG = r"[A-Za-z0-9_.@+=,~-]"
ABS_PATH = re.compile(rf"(?<![\w.:/~-])(/(?:{_SEG}+/)*{_SEG}+)")
REL_PATH = re.compile(rf"(?<![\w.:/~-])((?:{_SEG}+/)+{_SEG}+)")
TICKED = re.compile(r"`([^`\s]+)`")

DELIVER_CUES = (
    "write", "save", "deliver", "produce", "create", "generate", "submit",
    "output", "export", "place", "put ", "prepare", "issue", "provide",
    "draft", "store", "package", "zip", "upload", "record", "fill", "complete",
    "update", "revise", "return", "must contain", "should contain",
)
INPUT_CUES = (
    "read", "see ", "review", "refer", "reference", "given", "provided",
    "attached", "input", "existing", "located", "found in", "use ", "using",
    "based on", "from ", "according to", "consult", "open ", "inspect",
    "listed in", "described in",
)
OUT_SEGMENTS = frozenset({
    "output", "outputs", "out", "submission", "submissions", "deliverable",
    "deliverables", "result", "results", "report", "reports", "export",
    "exports",
})
IN_SEGMENTS = frozenset({
    "input", "inputs", "data", "reference", "references", "docs", "documents",
    "specs", "drawings", "source", "sources", "raw", "tools",
})
OUT_STEMS = ("submission", "report", "memo", "solution", "deliverable")
THRESHOLD = 0.5
# A file the task shipped looks like a placeholder when the start of its
# content or its name has one of these words, or when it is very small.
PLACEHOLDER_WORDS = (
    "stub", "placeholder", "replace this", "replace me", "todo", "template",
    "fill this in", "your answer here", "lorem ipsum",
)
PLACEHOLDER_NAME = re.compile(r"stub|placeholder|template|todo", re.I)
PLACEHOLDER_MAX_BYTES = 256
PLACEHOLDER_HEAD_BYTES = 8192
# Folders too broad to count as a deliverable location: only the deliverables
# named in them are recorded, not every file.
BROAD_FOLDERS = frozenset({"/", "/app", "/filesystem", "/tmp", "/home",
                           "/root", "/workspace"})
BASELINE_MAX_FILES = 400
ADOPT_MAX = 10
WINDOW_BEFORE, WINDOW_AFTER = 160, 60


@dataclasses.dataclass
class Candidate:
  """A path named in the instruction, with how likely it is a deliverable."""

  path: str
  kind: str
  score: float
  evidence: str

  @property
  def is_deliverable(self) -> bool:
    return self.score > THRESHOLD


def kind_of(path: str) -> str:
  """Returns the lower-case extension of `path`, or "" if it has none."""
  base = posixpath.basename(path)
  return base.rsplit(".", 1)[1].lower() if "." in base.strip(".") else ""


def _cue_score(text: str, cues: tuple[str, ...], anchor: int) -> float:
  """Sums cue hits in `text`, each weighted by its distance to `anchor`."""
  score = 0.0
  for cue in cues:
    for m in re.finditer(re.escape(cue), text):
      distance = abs(anchor - m.start())
      score += 1.0 / (1.0 + distance / 40.0)
  return score


def _structure_score(path: str) -> float:
  """Scores the folder and file names of `path` for output-like naming."""
  parts = [p.lower() for p in path.strip("/").split("/")]
  stem = parts[-1].rsplit(".", 1)[0] if parts else ""
  score = 1.5 * sum(p in OUT_SEGMENTS for p in parts[:-1])
  score -= 0.75 * sum(p in IN_SEGMENTS for p in parts[:-1])
  score += 0.5 * any(s in stem for s in OUT_STEMS)
  return score


def resolve(path: str, workdir: str) -> str:
  """Returns `path` made absolute against `workdir` and normalized."""
  joined = path if path.startswith("/") else posixpath.join(workdir, path)
  return posixpath.normpath(joined)


def extract(instruction: str, workdir: str = "/app") -> list[Candidate]:
  """Finds the file paths `instruction` names and scores each as a deliverable.

  Absolute paths, relative paths with a folder, and bare file names in
  backticks are collected; URLs and paths without a known file extension are
  skipped. Each path is scored by the verbs around its first mention ("write",
  "save" against "read", "provided") and by its folder names ("output",
  "submission" against "input", "data").

  Args:
    instruction: The task's instruction text.
    workdir: The task's working directory, for relative paths.

  Returns:
    One `Candidate` per distinct resolved path, in order of first mention.
  """
  text = instruction or ""
  lower = text.lower()
  found: dict[str, Candidate] = {}
  spans: list[tuple[int, int, str]] = []
  for rx in (ABS_PATH, REL_PATH):
    for m in rx.finditer(text):
      spans.append((m.start(1), m.end(1), m.group(1)))
  for m in TICKED.finditer(text):
    inner = m.group(1)
    if not inner.startswith(("/", "http:", "https:")) and "/" not in inner:
      spans.append((m.start(1), m.end(1), inner))
  for start, end, raw in sorted(spans):
    path = raw.rstrip(".,;:")
    kind = kind_of(path)
    if kind not in KNOWN_EXT or "//" in path:
      continue
    resolved = resolve(path, workdir)
    if resolved in found:
      continue
    lo, hi = max(0, start - WINDOW_BEFORE), min(len(text), end + WINDOW_AFTER)
    window, anchor = lower[lo:hi], start - lo
    score = (
        _cue_score(window, DELIVER_CUES, anchor)
        - _cue_score(window, INPUT_CUES, anchor)
        + _structure_score(resolved)
    )
    evidence = " ".join(text[lo:hi].split())
    found[resolved] = Candidate(resolved, kind, round(score, 3), evidence)
  return list(found.values())


def skeleton(path: str, kind: str) -> bytes | None:
  """Returns a valid placeholder file for `path`, or None for other kinds.

  Args:
    path: The deliverable's container path (its name becomes the title).
    kind: The deliverable's file extension.

  Returns:
    The file's bytes for `md` and `docx` (when python-docx is installed),
    else None.
  """
  stem = posixpath.basename(path).rsplit(".", 1)[0]
  title = re.sub(r"[_-]+", " ", stem).strip().title() or "Deliverable"
  note = "Draft in progress: this file is replaced by the finished deliverable."
  if kind == "md":
    return f"# {title}\n\n{note}\n".encode()
  if kind == "docx":
    try:
      import docx  # pylint: disable=g-import-not-at-top
    except ImportError:
      return None
    doc = docx.Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(note)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
  return None


@dataclasses.dataclass
class Status:
  """A deliverable's state in the task container."""

  path: str
  exists: bool = False
  is_dir: bool = False
  size: int = 0
  digest: str = ""
  magic: str = ""
  lines: int = -1  # non-empty lines; -1 when not counted

  def format_ok(self, kind: str) -> bool | None:
    """Returns whether the file's first bytes match `kind` (None: no rule)."""
    if not self.exists or self.is_dir:
      return False
    if kind in ZIP_KINDS:
      return self.magic.startswith(ZIP_MAGIC)
    if kind in MAGIC:
      return self.magic.startswith(MAGIC[kind])
    return None


STATUS_SCRIPT = r"""
for p in {paths}; do
  if [ -f "$p" ]; then
    s=$(wc -c < "$p" | tr -d ' ')
    h=$( (sha256sum "$p" 2>/dev/null || cksum "$p") | cut -d' ' -f1)
    m=$(head -c 8 "$p" | od -An -tx1 | tr -d ' \n')
    r=$(grep -c . "$p" 2>/dev/null); r=${{r:-0}}
    printf 'F\t%s\t%s\t%s\t%s\t%s\n' "$s" "$h" "$m" "$r" "$p"
  elif [ -d "$p" ]; then
    printf 'D\t0\t-\t-\t%s\n' "$p"
  else
    printf 'M\t0\t-\t-\t%s\n' "$p"
  fi
done
"""


BASELINE_SCRIPT = r"""
row() {{
  s=$(wc -c < "$1" | tr -d ' ')
  h=$( (sha256sum "$1" 2>/dev/null || cksum "$1") | cut -d' ' -f1)
  if head -c {head} "$1" | grep -qiaE {words}; then w=1; else w=0; fi
  printf 'B\t%s\t%s\t%s\t%s\n' "$s" "$h" "$w" "$1"
}}
for p in {files}; do
  if [ -f "$p" ]; then row "$p"; fi
done
for d in {folders}; do
  if [ -d "$d" ]; then
    find "$d" -maxdepth 3 -type f ! -path '*/.*' 2>/dev/null | head -n {limit} \
      | while IFS= read -r p; do row "$p"; done
  fi
done
"""


@dataclasses.dataclass
class Shipped:
  """A file that was in a deliverable location before the run started."""

  size: int
  digest: str
  worded: bool  # the start of its content has a placeholder word


def baseline_command(files: list[str], folders: list[str]) -> str:
  """Returns a shell command printing size, hash and wording of shipped files.

  Args:
    files: Paths to record if they exist.
    folders: Folders whose files (three levels deep, hidden ones left out)
      are all recorded.
  """
  q = shlex.quote
  return BASELINE_SCRIPT.format(
      head=PLACEHOLDER_HEAD_BYTES,
      words=q("|".join(PLACEHOLDER_WORDS)),
      files=" ".join(q(p) for p in files) or '""',
      folders=" ".join(q(d) for d in folders) or '""',
      limit=BASELINE_MAX_FILES,
  )


def parse_baseline(output: str) -> dict[str, Shipped]:
  """Parses the output of `baseline_command` by path."""
  out: dict[str, Shipped] = {}
  for line in output.splitlines():
    parts = line.split("\t", 4)
    if len(parts) != 5 or parts[0] != "B" or not parts[1].isdigit():
      continue
    out[parts[4]] = Shipped(int(parts[1]), parts[2], parts[3] == "1")
  return out


def placeholder_sign(path: str, shipped: Shipped) -> str:
  """Returns why a shipped file looks like a placeholder, or ""."""
  if shipped.worded:
    return "its content reads like a stub or template"
  if PLACEHOLDER_NAME.search(posixpath.basename(path)):
    return "its name"
  if shipped.size <= PLACEHOLDER_MAX_BYTES:
    return f"only {shipped.size} bytes"
  return ""


def status_command(paths: list[str]) -> str:
  """Returns a POSIX shell command printing one status line per path."""
  return STATUS_SCRIPT.format(paths=" ".join(shlex.quote(p) for p in paths))


def parse_status(output: str) -> dict[str, Status]:
  """Parses the output of `status_command` into `Status` objects by path."""
  out: dict[str, Status] = {}
  for line in output.splitlines():
    parts = line.split("\t", 5)
    if parts and parts[0] == "F" and len(parts) == 6:
      flag, size, digest, magic, rows, path = parts
    else:
      parts = line.split("\t", 4)
      if len(parts) != 5 or parts[0] not in ("F", "D", "M"):
        continue
      flag, size, digest, magic, path = parts
      rows = "-1"
    out[path] = Status(
        path=path,
        exists=flag != "M",
        is_dir=flag == "D",
        size=int(size) if size.isdigit() else 0,
        digest="" if digest == "-" else digest,
        magic="" if magic == "-" else magic,
        lines=int(rows) if rows.lstrip("-").isdigit() else -1,
    )
  return out


def sha256(data: bytes) -> str:
  return hashlib.sha256(data).hexdigest()


@dataclasses.dataclass
class Deliverable:
  """A file the harness holds the model to, with its starting state."""

  path: str
  kind: str
  origin: str  # "instruction", "model" or "shipped" (a stub found at the start)
  evidence: str = ""
  existed: bool = False  # present before the run started (input or template)
  initial_digest: str = ""
  skeleton_digest: str = ""
  placeholder: str = ""  # why the shipped file looks like a placeholder
  keep_reason: str = ""  # the model's reason to leave it as shipped


class Tracker:
  """Keeps the deliverable list and reports what still blocks finishing."""

  def __init__(self, skeleton_kinds: frozenset[str] = SKELETON_KINDS):
    self.items: dict[str, Deliverable] = {}
    self.removed: dict[str, str] = {}  # path -> the model's reason
    self.skeleton_kinds = skeleton_kinds
    self.last: dict[str, Status] = {}
    self.refreshed_at = 0.0  # time.monotonic() of the last refresh
    # Files present in the deliverable locations before the run, by path.
    self.baseline: dict[str, Shipped] = {}

  def add(self, path: str, kind: str, origin: str, evidence: str = "") -> bool:
    """Adds a deliverable; returns False if it is already listed."""
    if path in self.items:
      return False
    self.removed.pop(path, None)
    item = self.items[path] = Deliverable(path, kind, origin, evidence)
    shipped = self.baseline.get(path)
    if shipped is not None:
      item.existed, item.initial_digest = True, shipped.digest
      item.placeholder = placeholder_sign(path, shipped)
    return True

  def keep(self, path: str, reason: str) -> bool:
    """Records why a shipped deliverable stays as it is; False if not listed."""
    if path not in self.items:
      return False
    self.items[path].keep_reason = reason
    return True

  def is_unchanged(self, item: Deliverable) -> bool:
    """Whether `item` is still byte-identical to the file the task shipped."""
    st = self.last.get(item.path)
    return bool(
        item.existed
        and item.initial_digest
        and st is not None
        and st.exists
        and not st.is_dir
        and st.digest == item.initial_digest
    )

  def unchanged(self, open_only: bool = False) -> list[Deliverable]:
    """Returns the deliverables unchanged since the start (last refresh).

    Args:
      open_only: Leave out the ones the model gave a reason to keep.
    """
    return [
        item for item in self.items.values()
        if self.is_unchanged(item) and not (open_only and item.keep_reason)
    ]

  async def record_baseline(self, session: Any, workdir: str) -> list[str]:
    """Records the files already in the deliverable locations.

    The locations are the folders of the listed deliverables and the task's
    output folders. In a folder too broad to be one (the working directory
    itself, `BROAD_FOLDERS`) only the listed deliverables are recorded. A
    recorded file that reads or is named like a placeholder joins the list, so
    that a stub the instruction does not name is still held to account.

    Returns:
      The paths added to the list.
    """
    broad = BROAD_FOLDERS | {posixpath.normpath(workdir)}
    folders = [posixpath.dirname(p) for p in self.items]
    folders += [posixpath.join(workdir, "output"), "/app/output"]
    folders = [f for f in dict.fromkeys(folders) if f not in broad]
    result = await session.exec(
        baseline_command(list(self.items), folders), 120
    )
    self.baseline = parse_baseline(result.get("output") or "")
    adopted = []
    for path, shipped in self.baseline.items():
      if path in self.items or len(adopted) >= ADOPT_MAX:
        continue
      if shipped.worded or PLACEHOLDER_NAME.search(posixpath.basename(path)):
        self.add(path, kind_of(path), "shipped")
        adopted.append(path)
    return adopted

  def remove(self, path: str, reason: str) -> bool:
    """Drops a deliverable the model says the task does not ask for."""
    if path not in self.items:
      return False
    del self.items[path]
    self.removed[path] = reason
    return True

  async def refresh(self, session: Any) -> dict[str, Status]:
    """Reads every deliverable's state from the task container."""
    if not self.items:
      self.last = {}
      return self.last
    result = await session.exec(status_command(list(self.items)), 60)
    self.last = parse_status(result.get("output") or "")
    self.refreshed_at = time.monotonic()
    return self.last

  async def current(self, session: Any, max_age: float = 10.0) -> dict[str, Status]:
    """Returns the last statuses if newer than `max_age` seconds, else refreshes."""
    if self.items and time.monotonic() - self.refreshed_at <= max_age:
      return self.last
    return await self.refresh(session)

  async def prepare(
      self, session: Any, candidates: list[Candidate], skeletons: bool = True
  ) -> list[str]:
    """Registers the instruction's deliverables and writes their skeletons.

    A skeleton is written only where no file exists yet, so input files and
    templates the task provides are never overwritten.

    Args:
      session: The task session (`exec`, `write_file`).
      candidates: Output of `extract`.
      skeletons: Whether to write skeleton files.

    Returns:
      The paths that received a skeleton.
    """
    for c in candidates:
      if c.is_deliverable:
        self.add(c.path, c.kind, "instruction", c.evidence)
    await self.record_baseline(session, getattr(session, "workdir", "/app"))
    statuses = await self.refresh(session)
    written = []
    for item in self.items.values():
      st = statuses.get(item.path, Status(item.path))
      item.existed, item.initial_digest = st.exists, st.digest
      shipped = self.baseline.get(item.path)
      if shipped is not None:
        item.placeholder = placeholder_sign(item.path, shipped)
      if st.exists or not skeletons or item.kind not in self.skeleton_kinds:
        continue
      data = skeleton(item.path, item.kind)
      if data is None:
        continue
      await session.write_file(item.path, data)
      item.skeleton_digest = sha256(data)
      written.append(item.path)
    if written:
      await self.refresh(session)
    return written

  def problems(self) -> tuple[list[str], list[str]]:
    """Returns (blocking problems, warnings) from the last refresh."""
    blocking, warnings = [], []
    for item in self.items.values():
      st = self.last.get(item.path, Status(item.path))
      if not st.exists:
        blocking.append(f"{item.path}: missing")
      elif st.is_dir:
        blocking.append(f"{item.path}: is a folder, a file is expected")
      elif st.size == 0:
        blocking.append(f"{item.path}: empty")
      elif st.format_ok(item.kind) is False:
        blocking.append(f"{item.path}: not a valid .{item.kind} file")
      elif item.kind in TABLE_KINDS and 0 <= st.lines <= 1:
        blocking.append(
            f"{item.path}: a header at most and no data rows: the table is"
            " empty")
      elif item.skeleton_digest and st.digest == item.skeleton_digest:
        blocking.append(f"{item.path}: still the placeholder skeleton")
      elif self.is_unchanged(item):
        if item.keep_reason:
          warnings.append(
              f"{item.path}: unchanged since the start, kept as shipped"
              f" ({item.keep_reason[:200]})"
          )
        elif item.placeholder:
          blocking.append(
              f"{item.path}: unchanged since the start, and it looks like a"
              f" placeholder ({item.placeholder}): replace the whole file with"
              " your work"
          )
        else:
          blocking.append(
              f"{item.path}: unchanged since the start: it is still the file"
              " the task shipped, not your work"
          )
    return blocking, warnings

  def table(self) -> str:
    """Returns the deliverable list with each file's last known state."""
    if not self.items:
      return "(no deliverable files detected)"
    rows = []
    for item in self.items.values():
      st = self.last.get(item.path, Status(item.path))
      if not st.exists:
        state = "missing"
      elif st.is_dir:
        state = "folder"
      elif item.skeleton_digest and st.digest == item.skeleton_digest:
        state = "placeholder skeleton"
      elif self.is_unchanged(item):
        state = f"unchanged since the start, {st.size} bytes"
        if item.placeholder:
          state += ", looks like a placeholder"
        if item.keep_reason:
          state += ", kept as shipped"
      else:
        state = f"{st.size} bytes"
      rows.append(f"- {item.path} [{state}]")
    return "\n".join(rows)
