"""Parses deliverables the way a grader's reader would, to catch broken files.

A drawing, workbook or document that its standard reader rejects scores
nothing however good the work behind it is, so the gate checks each changed
deliverable of these kinds, and the same kinds inside a submitted zip.
"""

from __future__ import annotations

import io
import json
import posixpath
import re
import zipfile

# Kinds with a reader here; anything else is not checked.
CHECKED = ("dxf", "xlsx", "docx", "json")
# Members of a zip larger than this are not unpacked for the check.
MEMBER_MAX_BYTES = 100 << 20


def kind(name: str) -> str:
  return posixpath.splitext(name)[1].lower().lstrip(".")


def problem(name: str, data: bytes, templates: dict | None = None) -> str:
  """Why `data`, a file called `name`, would not open in its reader or falls
  short of the task's template of the same name, or ""."""
  k = kind(name)
  why = readable(name, data, templates)
  if why or not templates:
    return why
  match = templates.get(template_key(name))
  return template_gaps(k, data, match) if match else ""


def readable(name: str, data: bytes, templates: dict | None = None) -> str:
  """Why `data`, a file called `name`, would not open in its reader, or ""."""
  k = kind(name)
  try:
    if k == "dxf":
      import ezdxf  # pylint: disable=import-outside-toplevel
      ezdxf.read(io.StringIO(data.decode("utf-8", "ignore")))
    elif k == "xlsx":
      import openpyxl  # pylint: disable=import-outside-toplevel
      book = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
      try:
        empty = header_only_sheets(book)
      finally:
        book.close()
      if empty:
        return (f"has sheet(s) with column headers but no rows: {', '.join(empty)}"
                "; a grader reads every sheet, so fill each one (if a sheet"
                " truly has no entries, write a row saying so)")
    elif k == "docx":
      import docx  # pylint: disable=import-outside-toplevel
      try:
        docx.Document(io.BytesIO(data))
      except Exception:  # pylint: disable=broad-except
        if not text_part_parses(data):
          raise
        return ("does not open as DOCX in python-docx, though its"
                " word/document.xml parses: the package is missing parts a"
                " Word reader needs ([Content_Types].xml entries or"
                " relationships); build it with python-docx (docx.Document(),"
                " add_paragraph, save) instead of zipping XML by hand")
    elif k == "json":
      json.loads(data.decode("utf-8-sig"))
    elif k == "zip":
      return zip_problems(data, templates)
  except ImportError:
    return ""
  except Exception as exc:  # pylint: disable=broad-except
    text = " ".join(f"{type(exc).__name__}: {exc}".split())[:300]
    return f"does not open as {k.upper()} ({text})"
  return ""


def text_part_parses(data: bytes) -> bool:
  """Whether a .docx holds a word/document.xml that parses as XML."""
  from xml.etree import ElementTree  # pylint: disable=import-outside-toplevel
  try:
    with zipfile.ZipFile(io.BytesIO(data)) as package:
      ElementTree.fromstring(package.read("word/document.xml"))
  except Exception:  # pylint: disable=broad-except
    return False
  return True


def header_only_sheets(book) -> list[str]:
  """Sheets whose first row holds values and no later row does: a template
  sheet left unfilled."""
  empty = []
  for sheet in book.worksheets:
    rows = sheet.iter_rows(values_only=True)
    header = next(rows, None)
    if not header or not any(v not in (None, "") for v in header):
      continue
    if not any(any(v not in (None, "") for v in row) for row in rows):
      empty.append(sheet.title)
  return empty


def zip_names(data: bytes) -> set[str]:
  """The file names inside a zip, or an empty set if it does not open."""
  try:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
      return {i.filename for i in archive.infolist() if not i.is_dir()}
  except Exception:  # pylint: disable=broad-except
    return set()


# A zip whose task names none of its members needs this much data to count.
ZIP_MIN_BYTES = 1024


def zip_placeholder(data: bytes, instruction: str) -> bool:
  """Whether a zip holds nothing a grader could use: no member the
  instruction names (or under ZIP_MIN_BYTES in all when it names none of
  them). A zip that does not open is left to the format check."""
  try:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
      members = [i for i in archive.infolist() if not i.is_dir()]
  except Exception:  # pylint: disable=broad-except
    return False
  if not members:
    return True
  if any(posixpath.basename(i.filename) in instruction
         for i in members if i.file_size > 0):
    return False
  return sum(i.file_size for i in members) < ZIP_MIN_BYTES


def unfilled_workbook(data: bytes) -> bool:
  """Whether a workbook has column headers and no rows on every sheet that
  has headers: a schedule left unfilled. A workbook that does not open is
  left to the format check."""
  try:
    import openpyxl  # pylint: disable=import-outside-toplevel
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
  except Exception:  # pylint: disable=broad-except
    return False
  try:
    headed = 0
    for sheet in book.worksheets:
      rows = sheet.iter_rows(values_only=True)
      header = next(rows, None)
      if not header or not any(v not in (None, "") for v in header):
        continue
      headed += 1
      if any(any(v not in (None, "") for v in row) for row in rows):
        return False
    return headed > 0
  finally:
    book.close()


def zip_unfilled_workbooks(data: bytes) -> list[str]:
  """The workbooks in a zip that are headers only."""
  try:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
      return [i.filename for i in archive.infolist()
              if not i.is_dir() and kind(i.filename) == "xlsx"
              and i.file_size <= MEMBER_MAX_BYTES
              and unfilled_workbook(archive.read(i))]
  except Exception:  # pylint: disable=broad-except
    return []


def zip_problems(data: bytes, templates: dict | None = None) -> str:
  """The broken members of a zip, or why the zip itself does not open."""
  try:
    archive = zipfile.ZipFile(io.BytesIO(data))
  except zipfile.BadZipFile as exc:
    return f"does not open as ZIP ({exc})"
  broken = []
  with archive:
    for info in archive.infolist():
      if info.is_dir() or kind(info.filename) not in CHECKED:
        continue
      if info.file_size > MEMBER_MAX_BYTES:
        continue
      why = problem(info.filename, archive.read(info), templates)
      if why:
        broken.append(f"{info.filename} {why}")
  return "; ".join(broken)


TEMPLATE_WORD = re.compile(r"[ _.-]?template[ _.-]?", re.IGNORECASE)


def template_key(name: str) -> str:
  """A file's name with any 'template' token dropped, lower case: a
  deliverable and its template share it."""
  base = posixpath.basename(name).lower()
  stem, ext = posixpath.splitext(base)
  return TEMPLATE_WORD.sub("_", stem).strip("_") + ext


def headers(row) -> list[str]:
  return [str(v).strip() for v in row or () if v not in (None, "")]


def template_gaps(k: str, data: bytes, template: tuple[str, bytes]) -> str:
  """What `data` lacks that its template holds: top-level JSON keys, or
  workbook sheets and header columns. "" when nothing is missing or the
  comparison does not apply."""
  path, tdata = template
  gaps = []
  try:
    if k == "json":
      want, have = json.loads(tdata.decode("utf-8-sig")), json.loads(data.decode("utf-8-sig"))
      if isinstance(want, dict) and isinstance(have, dict):
        gaps = [f"key {key!r}" for key in want if key not in have]
    elif k == "xlsx":
      import openpyxl  # pylint: disable=import-outside-toplevel
      want = openpyxl.load_workbook(io.BytesIO(tdata), read_only=True)
      have = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
      try:
        names = {sheet.title: sheet for sheet in have.worksheets}
        for sheet in want.worksheets:
          head = headers(next(sheet.iter_rows(values_only=True), None))
          if len(head) < 2:
            continue
          if sheet.title not in names:
            gaps.append(f"sheet {sheet.title!r}")
            continue
          got = set(headers(next(names[sheet.title].iter_rows(values_only=True), None)))
          lost = [h for h in head if h not in got]
          if lost:
            gaps.append(f"sheet {sheet.title!r} columns {', '.join(lost)}")
      finally:
        want.close()
        have.close()
  except Exception:  # pylint: disable=broad-except
    return ""
  if not gaps:
    return ""
  shown = "; ".join(gaps[:12]) + ("; ..." if len(gaps) > 12 else "")
  return (f"lacks what its template {path} has: {shown}. Graders read the"
          " template's exact names, so keep every key, sheet and column header"
          " as the template spells them")
