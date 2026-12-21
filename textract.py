"""Text from task files, run inside the task container with its own python3.

The harness copies this file into the task container and runs it there, since
the task's files live in that container and the harness's libraries do not.
It therefore uses only the Python standard library (3.6 or later) and, when
present, tools the container already has: pdftotext, PyMuPDF (fitz),
pdfplumber or pypdf for PDF files. Without any of them, a small PDF reader
below handles common PDFs (compressed streams, object streams, ToUnicode
font maps).

Usage:
  python3 textract.py extract [--max-chars N] [--max-files N] [--stdlib-only]
      [--deadline SEC] -- PATH...
  python3 textract.py index --out DIR [--max-files N] [--max-total CHARS]
      [--list N] [--deadline SEC] [--stdlib-only] -- ROOT...
  python3 textract.py search --index DIR [--k N] [--path TEXT] -- QUERY...
  python3 textract.py read --index DIR --path PATH [--part LABEL]
      [--start LINE] [--lines N]

extract prints one JSON object per file: path, size, kind, method, parts,
chars, truncated, note and text. Text is split into parts (pages, sheets,
slides) marked by lines of the form "[[page 3]]".

index lists every file under the roots with its size (an image with its
pixel size, read from the file header), extracts the text of
the readable ones into DIR/text/, and builds a BM25 index of text chunks in
DIR/index.pkl; it prints one JSON summary. search prints the best chunks for
a query as JSON lines; read prints a page, sheet or line range of one file's
text as JSON.
"""

import argparse
import html
import io
import json
import math
import os
import pickle
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile
import zlib
from xml.etree import ElementTree

TEXT_KINDS = frozenset((
    "txt", "md", "csv", "tsv", "json", "geojson", "xml", "yaml", "yml",
    "toml", "py", "tex", "kml", "log", "ini", "cfg", "conf", "sh", "js",
    "ts", "sql", "bib", "rst", "m", "r", "inp", "dat", "out", "lsp", "scr",
))
MARKUP_KINDS = frozenset(("html", "htm", "svg", "xhtml"))
ZIP_KINDS = frozenset(("docx", "docm", "xlsx", "xlsm", "pptx", "odt", "ods",
                       "odp", "zip", "fcstd"))
IMAGE_KINDS = frozenset(("png", "jpg", "jpeg", "gif", "webp", "bmp", "tif",
                         "tiff"))
MAX_READ_BYTES = 200 << 20
DEADLINE = [None]  # time.monotonic() after which extraction stops early


class OutOfTime(Exception):
  pass


def tick():
  if DEADLINE[0] is not None and time.monotonic() > DEADLINE[0]:
    raise OutOfTime()


def kind_of(path):
  base = os.path.basename(path)
  if "." not in base.strip("."):
    return ""
  return base.rsplit(".", 1)[1].lower()


def image_size(path):
  """Returns (width, height) read from an image file's header, or None."""
  try:
    with open(path, "rb") as fh:
      head = fh.read(32)
      if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
        return struct.unpack(">II", head[16:24])
      if head[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", head[6:10])
      if head[:2] == b"BM":
        width, height = struct.unpack("<ii", head[18:26])
        return width, abs(height)
      if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        if head[12:16] == b"VP8X":
          return (int.from_bytes(head[24:27], "little") + 1,
                  int.from_bytes(head[27:30], "little") + 1)
        if head[12:16] == b"VP8 ":
          width, height = struct.unpack("<HH", head[26:30])
          return width & 0x3FFF, height & 0x3FFF
        if head[12:16] == b"VP8L":
          bits = int.from_bytes(head[21:25], "little")
          return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        return None
      if head[:2] == b"\xff\xd8":
        fh.seek(2)
        while True:
          marker = fh.read(4)
          if len(marker) < 4 or marker[0] != 0xFF:
            return None
          code, length = marker[1], struct.unpack(">H", marker[2:4])[0]
          if 0xC0 <= code <= 0xCF and code not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", fh.read(5)[1:5])
            return width, height
          fh.seek(length - 2, 1)
      if head[:4] in (b"II*\x00", b"MM\x00*"):
        order = "<" if head[:2] == b"II" else ">"
        fh.seek(struct.unpack(order + "I", head[4:8])[0])
        count = struct.unpack(order + "H", fh.read(2))[0]
        size = {}
        for _ in range(min(count, 200)):
          tag, kind, _, value = struct.unpack(order + "HHI4s", fh.read(12))
          if tag in (256, 257):
            fmt = "H" if kind == 3 else "I"
            size[tag] = struct.unpack(order + fmt, value[:struct.calcsize(fmt)])[0]
        if len(size) == 2:
          return size[256], size[257]
  except (OSError, struct.error, ValueError):
    pass
  return None


def local(tag):
  return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def number_text(value):
  try:
    f = float(value)
  except (TypeError, ValueError):
    return value
  if f == int(f) and abs(f) < 1e15:
    return str(int(f))
  return "%.10g" % f


def tidy(text):
  text = text.replace("\r\n", "\n").replace("\r", "\n")
  text = re.sub(r"[ \t\x0b\x0c]+\n", "\n", text)
  return re.sub(r"\n{4,}", "\n\n\n", text).strip()


def looks_textual(data):
  head = data[:8192]
  if b"\0" in head:
    return False
  try:
    head.decode("utf-8")
    return True
  except UnicodeDecodeError:
    bad = sum(1 for b in head if b < 9 or 13 < b < 32)
    return bad < len(head) * 0.02


def decode_text(data):
  for enc in ("utf-8-sig", "cp1252", "latin-1"):
    try:
      return data.decode(enc)
    except UnicodeDecodeError:
      continue
  return data.decode("latin-1", "replace")


# Plain and markup text -------------------------------------------------------

def strip_markup(text):
  text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
  text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6]|table)>", "\n", text)
  text = re.sub(r"(?i)</t[dh]>", " | ", text)
  text = html.unescape(re.sub(r"<[^>]+>", " ", text))
  return "\n".join(re.sub(r"[ \t]+", " ", line).strip()
                   for line in text.splitlines())


def strip_rtf(text):
  text = re.sub(r"\\par[d]?\b", "\n", text)
  text = re.sub(r"\{\\\*[^{}]*\}", " ", text)
  text = re.sub(r"\\'[0-9a-fA-F]{2}", " ", text)
  text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
  return text.replace("{", "").replace("}", "")


def notebook_text(data):
  nb = json.loads(decode_text(data))
  parts = []
  for n, cell in enumerate(nb.get("cells") or [], 1):
    src = cell.get("source") or ""
    src = "".join(src) if isinstance(src, list) else str(src)
    parts.append("[[cell %d %s]]\n%s" % (n, cell.get("cell_type", ""), src))
  return "\n".join(parts), len(parts)


def dxf_text(data):
  """DXF: entity counts, layers and the strings of text entities."""
  lines = decode_text(data).splitlines()
  counts, layers, texts = {}, {}, []
  i = 0
  while i + 1 < len(lines):
    code, value = lines[i].strip(), lines[i + 1].strip()
    if code == "0":
      counts[value] = counts.get(value, 0) + 1
    elif code == "8":
      layers[value] = layers.get(value, 0) + 1
    elif code in ("1", "3") and value:
      texts.append(value)
    i += 2
  out = ["DXF entities: " + ", ".join(
      "%s %d" % kv for kv in sorted(counts.items(), key=lambda kv: -kv[1])[:40])]
  out.append("layers: " + ", ".join(sorted(layers)[:200]))
  out.append("[[text entities]]")
  out.extend(texts)
  return "\n".join(out), 1


def ifc_text(data):
  """IFC (STEP): entity counts, then the file's lines."""
  text = decode_text(data)
  counts = {}
  for m in re.finditer(r"^#\d+\s*=\s*(IFC[A-Z0-9_]+)\s*\(", text, re.M):
    counts[m.group(1)] = counts.get(m.group(1), 0) + 1
  head = "IFC entities: " + ", ".join(
      "%s %d" % kv for kv in sorted(counts.items(), key=lambda kv: -kv[1])[:60])
  return head + "\n[[data]]\n" + text, 1


# Office Open XML and OpenDocument ---------------------------------------------

def docx_paragraph(p):
  out = []
  for el in p.iter():
    tag = local(el.tag)
    if tag == "t" and el.text:
      out.append(el.text)
    elif tag == "tab":
      out.append("\t")
    elif tag in ("br", "cr"):
      out.append("\n")
  text = "".join(out)
  style = ""
  for el in p.iter():
    if local(el.tag) == "pStyle":
      style = "".join(v for k, v in el.attrib.items() if local(k) == "val")
      break
  level = re.match(r"(?i)heading\s*(\d)", style or "")
  if level and text.strip():
    return "#" * int(level.group(1)) + " " + text
  if style.lower() == "title" and text.strip():
    return "# " + text
  if any(local(el.tag) == "numPr" for el in p.iter()) and text.strip():
    return "- " + text
  return text


def docx_block(el, out):
  tag = local(el.tag)
  if tag == "p":
    out.append(docx_paragraph(el))
  elif tag == "tbl":
    for row in el:
      if local(row.tag) != "tr":
        continue
      cells = []
      for cell in row:
        if local(cell.tag) == "tc":
          cells.append(" / ".join(
              docx_paragraph(p) for p in cell.iter() if local(p.tag) == "p"
          ).strip())
      out.append("| " + " | ".join(cells) + " |")
    out.append("")
  elif tag in ("sdt", "sdtContent", "body", "customXml"):
    for child in el:
      docx_block(child, out)


def docx_text(zf):
  names = set(zf.namelist())
  out = []
  root = ElementTree.fromstring(zf.read("word/document.xml"))
  for body in root:
    if local(body.tag) == "body":
      for el in body:
        tick()
        docx_block(el, out)
  extra = sorted(n for n in names if re.match(
      r"word/(header|footer)\d*\.xml$|word/(footnotes|endnotes)\.xml$", n))
  for name in extra:
    part = ElementTree.fromstring(zf.read(name))
    paras = (docx_paragraph(p) for p in part.iter() if local(p.tag) == "p")
    body = "\n".join(t for t in paras if t.strip())
    if body:
      out.append("[[%s]]\n%s" % (name.split("/")[-1][:-4], body))
  return "\n".join(out), 1


def col_index(ref):
  n = 0
  for ch in re.match(r"[A-Z]*", ref).group(0):
    n = n * 26 + ord(ch) - 64
  return n


def xlsx_text(zf, max_chars):
  names = set(zf.namelist())
  shared = []
  if "xl/sharedStrings.xml" in names:
    for si in ElementTree.fromstring(zf.read("xl/sharedStrings.xml")):
      shared.append("".join(t.text or "" for t in si.iter()
                            if local(t.tag) == "t"))
  rels = {}
  if "xl/_rels/workbook.xml.rels" in names:
    for rel in ElementTree.fromstring(zf.read("xl/_rels/workbook.xml.rels")):
      target = rel.attrib.get("Target", "")
      target = target.lstrip("/") if target.startswith("/") else "xl/" + target
      rels[rel.attrib.get("Id")] = os.path.normpath(target).replace("\\", "/")
  sheets = []
  book = ElementTree.fromstring(zf.read("xl/workbook.xml"))
  for el in book.iter():
    if local(el.tag) == "sheet":
      rid = "".join(v for k, v in el.attrib.items() if local(k) == "id")
      sheets.append((el.attrib.get("name", "?"), rels.get(rid)))
  out, used = [], 0
  for name, target in sheets:
    out.append("[[sheet %s]]" % name)
    if not target or target not in names:
      out.append("(sheet data not found)")
      continue
    rows = 0
    with zf.open(target) as fh:
      for event, el in ElementTree.iterparse(fh):
        if local(el.tag) != "row":
          continue
        tick()
        cells = []
        for c in el:
          if local(c.tag) != "c":
            continue
          ref, kind = c.attrib.get("r", ""), c.attrib.get("t", "n")
          value, formula = None, None
          for part in c:
            tag = local(part.tag)
            if tag == "v":
              value = part.text
            elif tag == "f":
              formula = part.text
            elif tag == "is":
              value = "".join(t.text or "" for t in part.iter()
                              if local(t.tag) == "t")
          if kind == "s" and value is not None:
            try:
              value = shared[int(value)]
            except (ValueError, IndexError):
              pass
          elif kind == "b" and value is not None:
            value = "TRUE" if value == "1" else "FALSE"
          elif kind in ("n", "") and value is not None:
            value = number_text(value)
          if value is None and formula is None:
            continue
          cell = "%s=%s" % (ref, "" if value is None else value)
          if formula:
            cell += " (=%s)" % formula
          cells.append(cell)
        el.clear()
        if cells:
          line = " | ".join(cells)
          out.append(line)
          used += len(line)
          rows += 1
        if used > max_chars * 2:
          out.append("(more rows not read)")
          break
  return "\n".join(out), len(sheets)


def pptx_text(zf):
  slides = []
  for name in zf.namelist():
    m = re.match(r"ppt/slides/slide(\d+)\.xml$", name)
    if m:
      slides.append((int(m.group(1)), name))
  out = []
  for n, name in sorted(slides):
    tick()
    root = ElementTree.fromstring(zf.read(name))
    paras = []
    for p in root.iter():
      if local(p.tag) == "p":
        text = "".join(t.text or "" for t in p.iter() if local(t.tag) == "t")
        if text.strip():
          paras.append(text)
    out.append("[[slide %d]]\n%s" % (n, "\n".join(paras)))
    notes = "ppt/notesSlides/notesSlide%d.xml" % n
    if notes in zf.namelist():
      root = ElementTree.fromstring(zf.read(notes))
      text = " ".join(t.text or "" for t in root.iter() if local(t.tag) == "t")
      if text.strip():
        out.append("notes: " + text.strip())
  return "\n".join(out), len(slides)


def odf_text(zf, kind):
  root = ElementTree.fromstring(zf.read("content.xml"))
  out, parts = [], 0
  if kind == "ods":
    for table in root.iter():
      if local(table.tag) != "table":
        continue
      parts += 1
      name = "".join(v for k, v in table.attrib.items() if local(k) == "name")
      out.append("[[sheet %s]]" % name)
      for row in table.iter():
        if local(row.tag) != "table-row":
          continue
        cells = []
        for cell in row:
          if local(cell.tag) != "table-cell":
            continue
          text = " ".join(p.text or "" for p in cell.iter()
                          if local(p.tag) == "p").strip()
          if not text:
            text = "".join(v for k, v in cell.attrib.items()
                           if local(k) == "value")
          if text:
            cells.append(text)
        if cells:
          out.append(" | ".join(cells))
    return "\n".join(out), parts
  for el in root.iter():
    tag = local(el.tag)
    if tag in ("h", "p"):
      text = "".join(el.itertext()).strip()
      if text:
        out.append(("## " if tag == "h" else "") + text)
  return "\n".join(out), 1


def fcstd_text(zf):
  out = ["FreeCAD document; members: " + ", ".join(zf.namelist()[:80])]
  if "Document.xml" not in zf.namelist():
    return out[0], 1
  root = ElementTree.fromstring(zf.read("Document.xml"))
  types = {}
  for el in root.iter():
    if local(el.tag) == "Object" and "type" in el.attrib:
      types[el.attrib.get("name")] = el.attrib.get("type")
  for data in root.iter():
    if local(data.tag) != "ObjectData":
      continue
    for obj in data:
      name = obj.attrib.get("name", "?")
      props = []
      for prop in obj.iter():
        if local(prop.tag) != "Property":
          continue
        for v in prop:
          val = v.attrib.get("value")
          if val is not None and local(v.tag) in ("String", "Float", "Integer",
                                                  "Bool", "Uuid"):
            if local(v.tag) != "Uuid":
              props.append("%s=%s" % (prop.attrib.get("name"), val[:80]))
      out.append("%s (%s): %s" % (name, types.get(name, "?"),
                                  ", ".join(props[:30])))
  return "\n".join(out), 1


def zip_text(data, path, kind, args, depth):
  zf = zipfile.ZipFile(io.BytesIO(data))
  if kind in ("docx", "docm"):
    return docx_text(zf) + ("ooxml",)
  if kind in ("xlsx", "xlsm"):
    return xlsx_text(zf, args.max_chars) + ("ooxml",)
  if kind == "pptx":
    return pptx_text(zf) + ("ooxml",)
  if kind in ("odt", "ods", "odp"):
    return odf_text(zf, kind) + ("odf",)
  if kind == "fcstd":
    return fcstd_text(zf) + ("fcstd",)
  out = ["zip archive, %d members:" % len(zf.infolist())]
  for info in zf.infolist()[:300]:
    out.append("  %s (%d bytes)" % (info.filename, info.file_size))
  parts = 0
  if depth < 2:
    for info in zf.infolist()[:60]:
      tick()
      member_kind = kind_of(info.filename)
      if info.is_dir() or info.file_size > 50 << 20:
        continue
      if member_kind not in TEXT_KINDS | MARKUP_KINDS | ZIP_KINDS | {
          "pdf", "dxf", "ifc", "ipynb", "rtf"}:
        continue
      try:
        text = file_text(zf.read(info.filename), info.filename, member_kind,
                         args, depth + 1)[0]
      except OutOfTime:
        raise
      except Exception as exc:  # pylint: disable=broad-except
        text = "(not read: %s)" % type(exc).__name__
      parts += 1
      out.append("[[member %s]]\n%s" % (info.filename, text[:args.max_chars]))
  return "\n".join(out), max(parts, 1), "zip"


# PDF -------------------------------------------------------------------------

def pdf_text(data, path, args):
  """Returns (text, pages, method), trying the container's tools first."""
  if not args.stdlib_only:
    exe = shutil.which("pdftotext")
    if exe and path and os.path.isfile(path):
      try:
        proc = subprocess.run([exe, "-layout", "-enc", "UTF-8", path, "-"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=120)
        pages = proc.stdout.decode("utf-8", "replace").split("\f")
        if pages and not pages[-1].strip():
          pages = pages[:-1]
        if proc.returncode == 0 and any(p.strip() for p in pages):
          return join_pages(pages), len(pages), "pdftotext"
      except (OSError, subprocess.SubprocessError):
        pass
    for name in ("fitz", "pdfplumber", "pypdf"):
      try:
        pages = module_pages(name, data)
      except OutOfTime:
        raise
      except Exception:  # pylint: disable=broad-except
        continue
      if pages and any(p.strip() for p in pages):
        return join_pages(pages), len(pages), name
  pages = MiniPdf(data).pages_text()
  return join_pages(pages), len(pages), "stdlib"


def module_pages(name, data):
  if name == "fitz":
    import fitz  # pylint: disable=import-outside-toplevel
    doc = fitz.open(stream=data, filetype="pdf")
    return [page.get_text() for page in doc]
  if name == "pdfplumber":
    import pdfplumber  # pylint: disable=import-outside-toplevel
    with pdfplumber.open(io.BytesIO(data)) as pdf:
      return [page.extract_text() or "" for page in pdf.pages]
  import pypdf  # pylint: disable=import-outside-toplevel
  return [page.extract_text() or "" for page in pypdf.PdfReader(
      io.BytesIO(data)).pages]


def join_pages(pages):
  return "\n".join("[[page %d]]\n%s" % (n, tidy(p))
                   for n, p in enumerate(pages, 1))


class Ref(object):
  __slots__ = ("num",)

  def __init__(self, num):
    self.num = num


class Name(str):
  pass


WHITE = b" \t\r\n\x0c\x00"
DELIMS = b"()<>[]{}/%"
NUM_RE = re.compile(rb"[+-]?(\d+\.?\d*|\.\d+)")
REF_RE = re.compile(rb"\s+(\d+)\s+R(?![A-Za-z])")
OCT_RE = re.compile(rb"[0-7]{1,3}")
OBJ_RE = re.compile(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b")
EI_RE = re.compile(rb"\sEI(?=\s|$)")
WIN_ANSI_EXTRA = {"bullet": "\u2022", "quoteright": "\u2019",
                  "quoteleft": "\u2018", "quotedblleft": "\u201c",
                  "quotedblright": "\u201d", "endash": "\u2013",
                  "emdash": "\u2014", "fi": "fi", "fl": "fl",
                  "degree": "\u00b0", "plusminus": "\u00b1", "mu": "\u00b5",
                  "multiply": "\u00d7", "space": " ", "hyphen": "-",
                  "period": ".", "comma": ",", "colon": ":",
                  "semicolon": ";", "parenleft": "(", "parenright": ")",
                  "slash": "/", "percent": "%", "zero": "0", "one": "1",
                  "two": "2", "three": "3", "four": "4", "five": "5",
                  "six": "6", "seven": "7", "eight": "8", "nine": "9",
                  "equal": "=", "plus": "+", "minus": "\u2212",
                  "underscore": "_", "ampersand": "&"}


class MiniPdf(object):
  """A small PDF text reader for containers without any PDF library."""

  def __init__(self, data):
    self.data = data
    self.objs = {}
    self.undecoded = 0
    self.load()

  # Lexing and parsing ---------------------------------------------------------

  @staticmethod
  def skip(data, pos):
    n = len(data)
    while pos < n:
      c = data[pos:pos + 1]
      if c in (b" ", b"\t", b"\r", b"\n", b"\x0c", b"\x00"):
        pos += 1
      elif c == b"%":
        while pos < n and data[pos:pos + 1] not in (b"\r", b"\n"):
          pos += 1
      else:
        break
    return pos

  def value(self, data, pos, refs=True):
    """Parses one PDF object at `pos`; returns (value, new position)."""
    pos = self.skip(data, pos)
    c = data[pos:pos + 1]
    if not c:
      return None, pos
    if c == b"<" and data[pos + 1:pos + 2] == b"<":
      out, pos = {}, pos + 2
      while True:
        pos = self.skip(data, pos)
        if data[pos:pos + 2] == b">>" or pos >= len(data):
          return out, pos + 2
        key, pos = self.value(data, pos, refs)
        val, pos = self.value(data, pos, refs)
        if isinstance(key, Name):
          out[str(key)] = val
        elif key is None:
          return out, pos
    if c == b"<":
      end = data.find(b">", pos)
      if end < 0:
        end = len(data)
      hexes = re.sub(rb"[^0-9A-Fa-f]", b"", data[pos + 1:end])
      if len(hexes) % 2:
        hexes += b"0"
      return bytes(bytearray.fromhex(hexes.decode("ascii"))), end + 1
    if c == b"[":
      out, pos = [], pos + 1
      while True:
        pos = self.skip(data, pos)
        if data[pos:pos + 1] == b"]" or pos >= len(data):
          return out, pos + 1
        val, pos = self.value(data, pos, refs)
        out.append(val)
    if c == b"(":
      return self.literal(data, pos + 1)
    if c == b"/":
      end = pos + 1
      while end < len(data) and data[end:end + 1] not in WHITE and \
          data[end:end + 1] not in DELIMS:
        end += 1
      raw = data[pos + 1:end]
      raw = re.sub(rb"#([0-9A-Fa-f]{2})",
                   lambda m: bytes(bytearray([int(m.group(1), 16)])), raw)
      return Name(raw.decode("latin-1")), end
    m = NUM_RE.match(data, pos)
    if m:
      text = m.group(0)
      end = m.end()
      if refs and b"." not in text:
        r = REF_RE.match(data, end)
        if r:
          return Ref(int(text)), r.end()
      return (float(text) if b"." in text else int(text)), end
    end = pos
    while end < len(data) and data[end:end + 1] not in WHITE and \
        data[end:end + 1] not in DELIMS:
      end += 1
    if end == pos:
      return None, pos + 1
    word = data[pos:end]
    if word == b"true":
      return True, end
    if word == b"false":
      return False, end
    if word == b"null":
      return None, end
    return ("op", word.decode("latin-1")), end

  @staticmethod
  def literal(data, pos):
    out, depth, n = bytearray(), 1, len(data)
    escapes = {b"n": 10, b"r": 13, b"t": 9, b"b": 8, b"f": 12, b"(": 40,
               b")": 41, b"\\": 92}
    while pos < n:
      c = data[pos:pos + 1]
      if c == b"\\":
        nxt = data[pos + 1:pos + 2]
        if nxt in escapes:
          out.append(escapes[nxt])
          pos += 2
        elif nxt.isdigit():
          m = OCT_RE.match(data, pos + 1)
          out.append(int(m.group(0), 8) & 255)
          pos = m.end()
        elif nxt in (b"\r", b"\n"):
          pos += 2
          if nxt == b"\r" and data[pos:pos + 1] == b"\n":
            pos += 1
        else:
          pos += 1
        continue
      if c == b"(":
        depth += 1
      elif c == b")":
        depth -= 1
        if depth == 0:
          return bytes(out), pos + 1
      out += c
      pos += 1
    return bytes(out), pos

  # Objects and streams --------------------------------------------------------

  def load(self):
    data = self.data
    inside = 0  # end of the last stream: "N 0 obj" inside one is not an object
    for m in OBJ_RE.finditer(data):
      if m.start() < inside:
        continue
      try:
        val, pos = self.value(data, m.end())
      except (ValueError, IndexError, RecursionError):
        continue
      stream = None
      pos = self.skip(data, pos)
      if data[pos:pos + 6] == b"stream":
        start = pos + 6
        if data[start:start + 2] == b"\r\n":
          start += 2
        elif data[start:start + 1] in (b"\n", b"\r"):
          start += 1
        length = val.get("Length") if isinstance(val, dict) else None
        if isinstance(length, int) and data[start + length:start + length + 30
                                           ].lstrip().startswith(b"endstream"):
          stream = data[start:start + length]
          inside = start + length
        else:
          end = data.find(b"endstream", start)
          end = end if end >= 0 else len(data)
          stream = data[start:end].rstrip(b"\r\n")
          inside = end
      self.objs[int(m.group(1))] = (val, stream)
    for num, (val, stream) in list(self.objs.items()):
      if isinstance(val, dict) and val.get("Type") == "ObjStm" and stream:
        self.load_objstm(val, stream)

  def load_objstm(self, head, stream):
    data = self.decode(head, stream)
    if not data:
      return
    try:
      count, first = int(head.get("N", 0)), int(head.get("First", 0))
      nums = [int(x) for x in data[:first].split()]
    except (TypeError, ValueError):
      return
    for i in range(min(count, len(nums) // 2)):
      num, off = nums[2 * i], nums[2 * i + 1]
      if num in self.objs:
        continue
      try:
        val, _ = self.value(data, first + off)
      except (ValueError, IndexError, RecursionError):
        continue
      self.objs[num] = (val, None)

  def get(self, value, depth=0):
    while isinstance(value, Ref) and depth < 32:
      value = self.objs.get(value.num, (None, None))[0]
      depth += 1
    return value

  def stream_of(self, value):
    if isinstance(value, Ref):
      head, stream = self.objs.get(value.num, (None, None))
      if stream is not None:
        return self.decode(head, stream)
    return None

  def decode(self, head, stream):
    if not isinstance(head, dict):
      return stream
    filters = self.get(head.get("Filter"))
    filters = filters if isinstance(filters, list) else (
        [filters] if filters else [])
    data = stream
    for f in filters:
      f = str(self.get(f) or "")
      try:
        if f in ("FlateDecode", "Fl"):
          try:
            data = zlib.decompress(data)
          except zlib.error:
            data = zlib.decompressobj().decompress(data)
        elif f in ("ASCIIHexDecode", "AHx"):
          hexes = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
          data = bytes(bytearray.fromhex(
              (hexes + (b"0" if len(hexes) % 2 else b"")).decode("ascii")))
        elif f in ("ASCII85Decode", "A85"):
          import base64  # pylint: disable=import-outside-toplevel
          body = data.strip()
          body = body[2:] if body.startswith(b"<~") else body
          data = base64.a85decode(body.split(b"~>")[0], adobe=False)
        else:
          return None
      except Exception:  # pylint: disable=broad-except
        return None
    return data

  # Pages, fonts and text ------------------------------------------------------

  def pages(self):
    catalog = None
    for num in sorted(self.objs):
      val = self.objs[num][0]
      if isinstance(val, dict) and val.get("Type") == "Catalog":
        catalog = val
    found, seen = [], set()

    def walk(node, resources, depth):
      key = node.num if isinstance(node, Ref) else id(node)
      node = self.get(node)
      if not isinstance(node, dict) or depth > 64 or key in seen:
        return
      seen.add(key)
      resources = node.get("Resources", resources)
      kids = self.get(node.get("Kids"))
      if isinstance(kids, list) and node.get("Type") != "Page":
        for kid in kids:
          walk(kid, resources, depth + 1)
      elif node.get("Type") == "Page" or "Contents" in node:
        found.append((node, resources))

    if catalog is not None:
      walk(catalog.get("Pages"), None, 0)
    if not found:
      for num in sorted(self.objs):
        val = self.objs[num][0]
        if isinstance(val, dict) and val.get("Type") == "Page":
          found.append((val, val.get("Resources")))
    return found

  def pages_text(self):
    out = []
    for page, resources in self.pages():
      tick()
      contents = self.get(page.get("Contents"))
      refs = contents if isinstance(contents, list) else [page.get("Contents")]
      data = b"\n".join(filter(None, (self.stream_of(r) for r in refs)))
      out.append(self.content_text(data, resources, 0))
    return out

  def fonts(self, resources):
    resources = self.get(resources)
    fonts = self.get(resources.get("Font")) if isinstance(resources, dict) \
        else None
    out = {}
    if isinstance(fonts, dict):
      for name, ref in fonts.items():
        out[name] = Font(self, self.get(ref))
    return out

  def content_text(self, data, resources, depth, ctm=None):
    """Text of a content stream, with spaces and line breaks from positions.

    The text matrix is tracked, and each shown string advances it by its
    glyph widths. A separator goes in front of a string only when it starts
    on another line (a line break) or after a horizontal gap of more than
    0.15 of the font size (a space), so words split into several runs for
    kerning stay whole.
    """
    fonts = self.fonts(resources)
    res = self.get(resources)
    xobjects = self.get(res.get("XObject")) if isinstance(res, dict) else None
    out, stack, saved = [], [], []
    st = {"font": None, "size": 0.0, "tc": 0.0, "tw": 0.0, "tz": 100.0,
          "tl": 0.0, "tm": [1.0, 0, 0, 1.0, 0, 0], "lm": [1.0, 0, 0, 1.0, 0, 0],
          "end": None, "ctm": list(ctm or [1.0, 0, 0, 1.0, 0, 0])}

    def num(v, default=0.0):
      return float(v) if isinstance(v, (int, float)) else default

    def move(tx, ty):
      a, b, c, d, e, f = st["lm"]
      st["lm"] = [a, b, c, d, e + tx * a + ty * c, f + tx * b + ty * d]
      st["tm"] = list(st["lm"])

    def where():
      """The text position on the page, and the font size there."""
      m = matmul(st["tm"], st["ctm"])
      scale = abs(m[0] * m[3] - m[1] * m[2]) ** 0.5 or 1.0
      return m[4], m[5], (st["size"] or 1.0) * scale

    def show(raw):
      if not isinstance(raw, bytes):
        return
      x, y, size = where()
      if st["end"] is not None:
        ex, ey = st["end"]
        if abs(y - ey) > 0.5 * size:
          out.append("\n")
        elif x - ex > 0.15 * size or x - ex < -2 * size:
          out.append(" ")
      out.append(self.show(st["font"], raw))
      size = st["size"] or 1.0
      advance(st["font"].advance(raw, size, st["tc"], st["tw"])
              if st["font"] else 0.5 * size * len(raw))

    def advance(units, ink=True):
      """Moves the text position; `ink` marks where the last glyph ended."""
      units *= st["tz"] / 100.0
      st["tm"][4] += units * st["tm"][0]
      st["tm"][5] += units * st["tm"][1]
      if ink:
        x, y, _ = where()
        st["end"] = (x, y)

    pos, n = 0, len(data)
    while pos < n:
      pos = self.skip(data, pos)
      if pos >= n:
        break
      try:
        val, pos = self.value(data, pos, refs=False)
      except (ValueError, IndexError, RecursionError):
        break
      if not (isinstance(val, tuple) and val[:1] == ("op",)):
        stack.append(val)
        continue
      op = val[1]
      if op == "ID":
        end = EI_RE.search(data, pos)
        pos = end.end() if end else n
      elif op == "BT":
        st["tm"], st["lm"] = [1.0, 0, 0, 1.0, 0, 0], [1.0, 0, 0, 1.0, 0, 0]
      elif op == "q":
        saved.append(list(st["ctm"]))
      elif op == "Q" and saved:
        st["ctm"] = saved.pop()
      elif op == "cm" and len(stack) >= 6:
        st["ctm"] = matmul([num(v) for v in stack[-6:]], st["ctm"])
      elif op == "Tf" and len(stack) >= 2:
        st["font"] = fonts.get(str(stack[-2]))
        st["size"] = num(stack[-1], 1.0)
      elif op == "Tc" and stack:
        st["tc"] = num(stack[-1])
      elif op == "Tw" and stack:
        st["tw"] = num(stack[-1])
      elif op == "Tz" and stack:
        st["tz"] = num(stack[-1], 100.0)
      elif op == "TL" and stack:
        st["tl"] = num(stack[-1])
      elif op in ("Td", "TD") and len(stack) >= 2:
        if op == "TD":
          st["tl"] = -num(stack[-1])
        move(num(stack[-2]), num(stack[-1]))
      elif op == "Tm" and len(stack) >= 6:
        st["lm"] = [num(v) for v in stack[-6:]]
        st["tm"] = list(st["lm"])
      elif op == "T*":
        move(0, -st["tl"])
      elif op == "Tj" and stack:
        show(stack[-1])
      elif op == "'" and stack:
        move(0, -st["tl"])
        show(stack[-1])
      elif op == '"' and len(stack) >= 3:
        st["tw"], st["tc"] = num(stack[-3]), num(stack[-2])
        move(0, -st["tl"])
        show(stack[-1])
      elif op == "TJ" and stack and isinstance(stack[-1], list):
        for el in stack[-1]:
          if isinstance(el, bytes):
            show(el)
          elif isinstance(el, (int, float)):
            advance(-el / 1000.0 * (st["size"] or 1.0), ink=False)
      elif op == "Do" and stack and depth < 3 and isinstance(xobjects, dict):
        ref = xobjects.get(str(stack[-1]))
        head = self.get(ref)
        if isinstance(head, dict) and head.get("Subtype") == "Form":
          inner = self.stream_of(ref)
          matrix = self.get(head.get("Matrix"))
          if not (isinstance(matrix, list) and len(matrix) == 6):
            matrix = [1.0, 0, 0, 1.0, 0, 0]
          if inner:
            form_ctm = matmul([num(self.get(v)) for v in matrix], st["ctm"])
            out.append("\n" + self.content_text(
                inner, head.get("Resources", resources), depth + 1,
                form_ctm) + "\n")
            st["end"] = None
      stack = []
    text = "".join(out)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r" ?\n ?", "\n", text)

  def show(self, font, raw):
    if not isinstance(raw, bytes):
      return ""
    if font is None:
      return raw.decode("latin-1")
    text = font.decode(raw)
    if font.lost:
      self.undecoded += 1
    return text


class Font(object):
  """Maps a font's character codes to text."""

  def __init__(self, pdf, font):
    self.lost = False
    self.map = {}
    self.lengths = [1]
    self.two_byte = isinstance(font, dict) and font.get("Subtype") == "Type0"
    if self.two_byte:
      self.lengths = [2]
    self.base = "cp1252"
    self.differences = {}
    if not isinstance(font, dict):
      return
    enc = pdf.get(font.get("Encoding"))
    if isinstance(enc, Name):
      self.base = {"MacRomanEncoding": "mac_roman"}.get(str(enc), "cp1252")
    elif isinstance(enc, dict):
      base = enc.get("BaseEncoding")
      if base == "MacRomanEncoding":
        self.base = "mac_roman"
      code = 0
      for item in pdf.get(enc.get("Differences")) or []:
        if isinstance(item, int):
          code = item
        elif isinstance(item, Name):
          self.differences[code] = glyph_text(str(item))
          code += 1
    cmap = pdf.stream_of(font.get("ToUnicode"))
    if cmap:
      self.parse_cmap(cmap)
    self.load_widths(pdf, font)

  def load_widths(self, pdf, font):
    """Reads glyph widths: /Widths for simple fonts, /W for CID fonts."""
    self.widths, self.default_width, self.scale = {}, 500.0, 0.001
    matrix = pdf.get(font.get("FontMatrix"))
    if font.get("Subtype") == "Type3" and isinstance(matrix, list) and matrix:
      self.scale = float(pdf.get(matrix[0]) or 0.001)
    if self.two_byte:
      kids = pdf.get(font.get("DescendantFonts"))
      cid = pdf.get(kids[0]) if isinstance(kids, list) and kids else None
      if not isinstance(cid, dict):
        return
      self.default_width = float(pdf.get(cid.get("DW")) or 1000)
      items = pdf.get(cid.get("W")) or []
      i = 0
      while i < len(items):
        first = pdf.get(items[i])
        nxt = pdf.get(items[i + 1]) if i + 1 < len(items) else None
        if isinstance(nxt, list):
          for k, w in enumerate(nxt):
            w = pdf.get(w)
            if isinstance(w, (int, float)):
              self.widths[int(first) + k] = float(w)
          i += 2
        elif i + 2 < len(items):
          last, w = nxt, pdf.get(items[i + 2])
          if isinstance(first, int) and isinstance(last, int) and \
              isinstance(w, (int, float)) and 0 <= last - first < 65536:
            for code in range(first, last + 1):
              self.widths[code] = float(w)
          i += 3
        else:
          break
      return
    first = pdf.get(font.get("FirstChar"))
    widths = pdf.get(font.get("Widths"))
    if isinstance(first, int) and isinstance(widths, list):
      for k, w in enumerate(widths):
        w = pdf.get(w)
        if isinstance(w, (int, float)):
          self.widths[first + k] = float(w)
    desc = pdf.get(font.get("FontDescriptor"))
    if isinstance(desc, dict) and isinstance(pdf.get(desc.get("MissingWidth")),
                                             (int, float)):
      self.default_width = float(pdf.get(desc.get("MissingWidth")))

  def advance(self, raw, size, tc, tw):
    """The distance a shown string moves the text position, in text space."""
    step = 2 if self.two_byte else 1
    total = 0.0
    for i in range(0, len(raw) - step + 1, step):
      code = int.from_bytes(raw[i:i + step], "big")
      w = self.widths.get(code, self.default_width)
      total += w * self.scale * size + tc
      if step == 1 and code == 32:
        total += tw
    return total

  def parse_cmap(self, data):
    lengths = set()
    for block in re.findall(rb"begincodespacerange(.*?)endcodespacerange",
                            data, re.S):
      for lo in re.findall(rb"<([0-9A-Fa-f]+)>\s*<[0-9A-Fa-f]+>", block):
        lengths.add(len(lo) // 2)
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
      for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>",
                                 block):
        self.map[unhex(src)] = utf16(unhex(dst))
        lengths.add(len(src) // 2)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
      for m in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*"
                           rb"(<[0-9A-Fa-f]*>|\[[^\]]*\])", block):
        lo, hi = int(m.group(1), 16), int(m.group(2), 16)
        size = len(m.group(1)) // 2
        lengths.add(size)
        if hi < lo or hi - lo > 65535:
          continue
        dst = m.group(3)
        if dst.startswith(b"<"):
          base = unhex(dst[1:-1])
          start = int.from_bytes(base, "big") if base else 0
          for i in range(hi - lo + 1):
            code = (lo + i).to_bytes(size, "big")
            self.map[code] = utf16(int_bytes(start + i, len(base)))
        else:
          for i, item in enumerate(re.findall(rb"<([0-9A-Fa-f]*)>", dst)):
            if lo + i > hi:
              break
            self.map[(lo + i).to_bytes(size, "big")] = utf16(unhex(item))
    if lengths:
      self.lengths = sorted(lengths, reverse=True)

  def decode(self, raw):
    self.lost = False
    if self.map:
      out, pos = [], 0
      while pos < len(raw):
        for size in self.lengths:
          code = raw[pos:pos + size]
          if code in self.map:
            out.append(self.map[code])
            pos += size
            break
        else:
          size = self.lengths[-1]
          if not self.two_byte:
            out.append(self.simple(raw[pos:pos + size]))
          else:
            self.lost = True
          pos += size
      return "".join(out)
    if self.two_byte:
      self.lost = True
      return ""
    return self.simple(raw)

  def simple(self, raw):
    out = []
    for b in bytearray(raw):
      if b in self.differences:
        out.append(self.differences[b])
      else:
        out.append(bytes(bytearray([b])).decode(self.base, "replace"))
    return "".join(out)


def matmul(m1, m2):
  """The product of two PDF matrices [a b c d e f] (m1 applied first)."""
  a1, b1, c1, d1, e1, f1 = m1
  a2, b2, c2, d2, e2, f2 = m2
  return [a1 * a2 + b1 * c2, a1 * b2 + b1 * d2, c1 * a2 + d1 * c2,
          c1 * b2 + d1 * d2, e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2]


def int_bytes(value, size):
  """`value` as big-endian bytes, at least `size` and an even count of them."""
  size = max(size, 2, (value.bit_length() + 7) // 8)
  return value.to_bytes(size + size % 2, "big")


def unhex(text):
  text = text if isinstance(text, bytes) else text.encode("ascii")
  text = re.sub(rb"[^0-9A-Fa-f]", b"", text)
  if len(text) % 2:
    text += b"0"
  return bytes(bytearray.fromhex(text.decode("ascii")))


def utf16(raw):
  if len(raw) == 1:
    return raw.decode("latin-1")
  return raw.decode("utf-16-be", "ignore")


def glyph_text(name):
  if name in WIN_ANSI_EXTRA:
    return WIN_ANSI_EXTRA[name]
  m = re.match(r"uni([0-9A-Fa-f]{4})$", name)
  if m:
    return chr(int(m.group(1), 16))
  if len(name) == 1:
    return name
  return ""


# Dispatch --------------------------------------------------------------------

def file_text(data, path, kind, args, depth=0):
  """Returns (text, parts, method) for one file's bytes."""
  if kind == "pdf" or data[:5] == b"%PDF-":
    return pdf_text(data, path if depth == 0 else "", args)
  if kind in ZIP_KINDS or (data[:4] == b"PK\x03\x04" and kind not in
                           TEXT_KINDS):
    return zip_text(data, path, kind, args, depth)
  if kind == "dxf":
    return dxf_text(data) + ("dxf",)
  if kind == "ifc":
    return ifc_text(data) + ("ifc",)
  if kind == "ipynb":
    return notebook_text(data) + ("ipynb",)
  if kind in MARKUP_KINDS:
    return tidy(strip_markup(decode_text(data))), 1, "markup"
  if kind == "rtf":
    return tidy(strip_rtf(decode_text(data))), 1, "rtf"
  if kind in TEXT_KINDS or looks_textual(data):
    return decode_text(data), 1, "text"
  return "", 0, "none"


def extract_one(path, args):
  rec = {"path": path, "size": 0, "kind": kind_of(path), "method": "none",
         "parts": 0, "chars": 0, "truncated": False, "note": "", "text": ""}
  try:
    rec["size"] = os.path.getsize(path)
    if rec["size"] > MAX_READ_BYTES:
      rec["note"] = "too large to read"
      return rec
    with open(path, "rb") as fh:
      data = fh.read()
    text, parts, method = file_text(data, path, rec["kind"], args)
    if method == "none":
      rec["note"] = "binary file, no text"
    if method == "stdlib" and not re.sub(r"\[\[page \d+\]\]", "",
                                          text).strip():
      rec["note"] = "no text found (scanned or unusual PDF)"
  except OutOfTime:
    rec["note"] = "not read: out of time"
    return rec
  except Exception as exc:  # pylint: disable=broad-except
    rec["note"] = "not read: %s: %s" % (type(exc).__name__, str(exc)[:200])
    return rec
  text = tidy(text)
  rec.update(method=method, parts=parts, chars=len(text))
  if len(text) > args.max_chars:
    text, rec["truncated"] = text[:args.max_chars], True
  rec["text"] = text
  return rec


def walk_files(roots, max_files):
  """Yields files under `roots` (files themselves, folders recursively)."""
  count = 0
  skip = {"node_modules", "__pycache__", "site-packages", "dist-packages",
          "venv"}
  for root in roots:
    if os.path.isfile(root):
      count += 1
      yield root
    elif os.path.isdir(root):
      for top, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and
                         d not in skip)
        for name in sorted(files):
          if count >= max_files:
            return
          count += 1
          yield os.path.join(top, name)
    if count >= max_files:
      return


# Index and search -------------------------------------------------------------

STOP = frozenset((
    "a an and are as at be by for from has have in is it its of on or that"
    " the this to was were will with shall should may must not no than then"
    " these those there their which who what when where can into also"
).split())
TOKEN_RE = re.compile(r"[a-z0-9]+(?:[./-][a-z0-9]+)*")
DOTTED_RE = re.compile(r"\d+(?:\.\d+){2,}$")
PART_RE = re.compile(r"\[\[(.+?)\]\]$")
CHUNK_CHARS = 1200
OVERLAP_CHARS = 200
SKIP_DIRS = frozenset(("node_modules", "__pycache__", "site-packages",
                       "dist-packages", "venv"))
INDEXED_KINDS = TEXT_KINDS | MARKUP_KINDS | ZIP_KINDS | frozenset((
    "pdf", "dxf", "ifc", "ipynb", "rtf"))


def tokens(text):
  """Search terms of `text`: lower-case words and numbers, stop words out.

  "RW-2" also gives "rw" and "2", "kN/m" gives "kn" and "m", and a clause
  number such as 11.6.3.3 also gives 11.6.3 (and 11.6 is kept as a whole).
  """
  out = []
  for m in TOKEN_RE.finditer(text.lower()):
    t = m.group(0)
    if t in STOP:
      continue
    out.append(t)
    if "-" in t or "/" in t:
      out.extend(p for p in re.split(r"[-/]", t) if p and p not in STOP)
    elif DOTTED_RE.match(t):
      parts = t.split(".")
      out.extend(".".join(parts[:k]) for k in range(2, len(parts)))
  return out


def chunks_of(text):
  """Splits a file's text into (part, first line, last line, text) chunks."""
  out, part = [], ""
  buf, start, size = [], 0, 0

  def flush(end):
    body = "\n".join(buf).strip()
    if body:
      out.append((part, start, end, body))

  for n, line in enumerate(text.split("\n")):
    m = PART_RE.match(line.strip())
    if m:
      flush(n - 1)
      buf, size, part, start = [], 0, m.group(1), n + 1
      continue
    if not buf:
      start = n
    buf.append(line)
    size += len(line) + 1
    if size >= CHUNK_CHARS:
      flush(n)
      keep, kept = [], 0
      for back in reversed(buf):
        if kept + len(back) > OVERLAP_CHARS:
          break
        keep.insert(0, back)
        kept += len(back) + 1
      buf, size, start = keep, kept, n + 1 - len(keep)
  flush(len(text.split("\n")) - 1)
  return out


def human(size):
  for unit in ("bytes", "KB", "MB", "GB"):
    if size < 1024 or unit == "GB":
      return ("%d %s" % (size, unit)) if unit == "bytes" else (
          "%.1f %s" % (size, unit))
    size /= 1024.0


def roots_of(candidates, out_dir):
  """The folders to index: existing ones, a file's folder, nested ones once."""
  found = []
  for c in candidates:
    path = os.path.abspath(c)
    if os.path.isfile(path):
      path = os.path.dirname(path)
    if not os.path.isdir(path) or path == "/":
      continue
    if any(path == s or path.startswith(s + "/") for s in (
        "/proc", "/sys", "/dev", "/usr", "/bin", "/sbin", "/lib", "/etc",
        "/boot", "/run", "/var/lib", out_dir)):
      continue
    found.append(path.rstrip("/") or "/")
  roots = []
  for path in sorted(set(found), key=len):
    if not any(path == r or path.startswith(r + "/") for r in roots):
      roots.append(path)
  return roots


def build_index(args):
  started = time.monotonic()
  stop_extract = started + 0.7 * args.deadline if args.deadline else None
  out_dir = os.path.abspath(args.out)
  text_dir = os.path.join(out_dir, "text")
  if not os.path.isdir(text_dir):
    os.makedirs(text_dir)
  roots = roots_of(args.roots, out_dir)
  files, listed, skipped = [], 0, 0
  for root in roots:
    for top, dirs, names in os.walk(root):
      if top == out_dir or top.startswith(out_dir + "/"):
        dirs[:] = []
        continue
      dirs[:] = sorted(d for d in dirs if not d.startswith(".") and
                       d not in SKIP_DIRS)
      for name in sorted(names):
        if listed >= args.max_files:
          skipped += 1
          continue
        path = os.path.join(top, name)
        try:
          size = os.path.getsize(path)
        except OSError:
          continue
        listed += 1
        files.append({"path": path, "size": size, "kind": kind_of(path),
                      "method": "", "parts": 0, "chars": 0, "note": "",
                      "labels": []})
  total, chunks, postings, lengths = 0, [], {}, []
  ex_args = argparse.Namespace(max_chars=args.max_total,
                               stdlib_only=args.stdlib_only)
  for fi, rec in enumerate(files):
    if rec["kind"] in IMAGE_KINDS:
      size = image_size(rec["path"])
      rec["note"] = "image, %d x %d px" % size if size else "image"
      continue
    if stop_extract is not None and time.monotonic() > stop_extract:
      rec["note"] = "not indexed: out of time"
      continue
    if total >= args.max_total:
      rec["note"] = "not indexed: the index is full"
      continue
    if rec["size"] > MAX_READ_BYTES:
      rec["note"] = "not indexed: too large"
      continue
    if rec["kind"] not in INDEXED_KINDS:
      try:
        with open(rec["path"], "rb") as fh:
          head = fh.read(8192)
      except OSError:
        continue
      if not head or not looks_textual(head):
        continue
    try:
      DEADLINE[0] = stop_extract
      with open(rec["path"], "rb") as fh:
        data = fh.read()
      text, parts, method = file_text(data, rec["path"], rec["kind"], ex_args)
    except OutOfTime:
      rec["note"] = "not indexed: out of time"
      continue
    except Exception as exc:  # pylint: disable=broad-except
      rec["note"] = "not read: %s" % type(exc).__name__
      continue
    finally:
      DEADLINE[0] = None
    text = tidy(text)[:max(0, args.max_total - total)]
    if not text.strip():
      rec["note"] = rec["note"] or "no text"
      continue
    total += len(text)
    rec.update(method=method, parts=parts, chars=len(text))
    rec["labels"] = [m.group(1) for m in (
        PART_RE.match(l.strip()) for l in text.split("\n")) if m][:500]
    rec["text_file"] = os.path.join(text_dir, "%d.txt" % fi)
    with open(rec["text_file"], "w", encoding="utf-8") as fh:
      fh.write(text)
    for part, first, last, body in chunks_of(text):
      ci = len(chunks)
      chunks.append((fi, part, first, last, body))
      terms = tokens(body)
      lengths.append(len(terms))
      counts = {}
      for t in terms:
        counts[t] = counts.get(t, 0) + 1
      for t, n in counts.items():
        postings.setdefault(t, []).append((ci, n))
  index = {"version": 1, "roots": roots, "files": files, "chunks": chunks,
           "postings": postings, "lengths": lengths,
           "avgdl": (sum(lengths) / float(len(lengths))) if lengths else 1.0}
  with open(os.path.join(out_dir, "index.pkl"), "wb") as fh:
    pickle.dump(index, fh, protocol=2)
  with open(os.path.join(out_dir, "manifest.tsv"), "w",
            encoding="utf-8") as fh:
    fh.write("size\tkind\tparts\tchars\tnote\tpath\n")
    for rec in files:
      fh.write("%d\t%s\t%d\t%d\t%s\t%s\n" % (
          rec["size"], rec["kind"], rec["parts"], rec["chars"], rec["note"],
          rec["path"]))
  listing = [describe(rec) for rec in files[:args.list]]
  summary = {"roots": roots, "files": len(files), "more_files": skipped,
             "indexed": sum(1 for r in files if r["chars"]),
             "chars": total, "chunks": len(chunks),
             "bytes": sum(r["size"] for r in files),
             "images": sum(1 for r in files if r["kind"] in IMAGE_KINDS),
             "seconds": round(time.monotonic() - started, 1),
             "listing": listing}
  sys.stdout.write(json.dumps(summary) + "\n")
  return 0


def describe(rec):
  bits = [human(rec["size"])]
  if rec["kind"]:
    bits.append(rec["kind"])
  label = rec["labels"][0].split(" ")[0] if rec.get("labels") else ""
  if rec["parts"] > 1 and label in ("page", "sheet", "slide", "member"):
    bits.append("%d %ss" % (rec["parts"], label))
  if label == "sheet":
    bits.append(", ".join(l[6:] for l in rec["labels"][:8]))
  bits.append("text indexed" if rec["chars"] else (rec["note"] or
                                                   "not indexed"))
  return "%s (%s)" % (rec["path"], ", ".join(bits))


def load_index(directory):
  with open(os.path.join(directory, "index.pkl"), "rb") as fh:
    return pickle.load(fh)


def search(args):
  index = load_index(args.index)
  query = " ".join(args.query)
  terms = list(dict.fromkeys(tokens(query)))
  chunks, lengths = index["chunks"], index["lengths"]
  count, avgdl = len(chunks), index["avgdl"] or 1.0
  want = (args.path or "").lower()
  scores, matched = {}, {}
  weight = {}
  for t in terms:
    plist = index["postings"].get(t)
    if not plist:
      continue
    idf = math.log(1 + (count - len(plist) + 0.5) / (len(plist) + 0.5))
    weight[t] = idf
    for ci, tf in plist:
      if want and want not in index["files"][chunks[ci][0]]["path"].lower():
        continue
      dl = lengths[ci]
      scores[ci] = scores.get(ci, 0.0) + idf * tf * 2.2 / (
          tf + 1.2 * (0.25 + 0.75 * dl / avgdl))
      matched.setdefault(ci, set()).add(t)
  phrase = " ".join(query.lower().split())
  ranked = []
  for ci, score in scores.items():
    score *= 0.5 + 0.5 * len(matched[ci]) / float(len(weight) or 1)
    if len(phrase) > 3 and " " in phrase and phrase in chunks[ci][4].lower():
      score *= 1.5
    ranked.append((score, ci))
  ranked.sort(key=lambda sc: (-sc[0], sc[1]))
  for score, ci in ranked[:args.k]:
    fi, part, first, last, body = chunks[ci]
    best = max(matched[ci], key=lambda t: weight.get(t, 0))
    sys.stdout.write(json.dumps({
        "path": index["files"][fi]["path"], "part": part,
        "lines": [first + 1, last + 1], "score": round(score, 2),
        "snippet": snippet(body, best, phrase),
    }) + "\n")
  return 0


def snippet(body, term, phrase, width=700):
  if len(body) <= width:
    return body
  low = body.lower()
  pos = low.find(phrase) if " " in phrase else -1
  if pos < 0:
    pos = max(low.find(term), 0)
  start = max(0, pos - width // 3)
  start = body.rfind("\n", 0, start) + 1 if start else 0
  text = body[start:start + width]
  return ("..." if start else "") + text + ("..." if start + width <
                                            len(body) else "")


def read(args):
  index = load_index(args.index)
  files = [f for f in index["files"] if f.get("text_file")]
  rec = next((f for f in files if f["path"] == args.path), None)
  if rec is None:
    tail = [f for f in files if f["path"].endswith("/" + args.path.lstrip(
        "/")) or f["path"].endswith(args.path)]
    rec = tail[0] if len(tail) == 1 else None
  if rec is None:
    known = next((f for f in index["files"] if f["path"] == args.path), None)
    sys.stdout.write(json.dumps({"error": (
        "%s has no indexed text (%s)" % (args.path, known["note"] or
                                         "not a readable file")
        if known else "%s is not in the index" % args.path)}) + "\n")
    return 0
  with open(rec["text_file"], encoding="utf-8") as fh:
    lines = fh.read().split("\n")
  start = max(1, args.start)
  if args.part:
    want = args.part.strip().lower()
    marks = [(n, PART_RE.match(l.strip()).group(1)) for n, l in
             enumerate(lines) if PART_RE.match(l.strip())]
    hit = [m for m in marks if m[1].lower() == want or
           m[1].lower().split(" ", 1)[-1] == want]
    if not hit:
      sys.stdout.write(json.dumps({"error": "no part %r in %s; parts: %s" % (
          args.part, rec["path"], ", ".join(m[1] for m in marks[:60]))}) + "\n")
      return 0
    n = hit[0][0]
    nxt = [m[0] for m in marks if m[0] > n]
    start, stop = n + 2, (nxt[0] if nxt else len(lines))
    stop = min(stop, start - 1 + args.lines)
  else:
    stop = min(len(lines), start - 1 + args.lines)
  sys.stdout.write(json.dumps({
      "path": rec["path"], "start": start, "end": stop,
      "total_lines": len(lines), "parts": rec.get("labels", [])[:200],
      "text": "\n".join(lines[start - 1:stop]),
  }) + "\n")
  return 0


def main(argv=None):
  ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
  sub = ap.add_subparsers(dest="mode")
  ex = sub.add_parser("extract")
  ex.add_argument("--max-chars", type=int, default=20000)
  ex.add_argument("--max-files", type=int, default=40)
  ex.add_argument("--stdlib-only", action="store_true")
  ex.add_argument("--deadline", type=float, default=0)
  ex.add_argument("paths", nargs="*")
  ix = sub.add_parser("index")
  ix.add_argument("--out", required=True)
  ix.add_argument("--max-files", type=int, default=5000)
  ix.add_argument("--max-total", type=int, default=30000000)
  ix.add_argument("--list", type=int, default=80)
  ix.add_argument("--deadline", type=float, default=0)
  ix.add_argument("--stdlib-only", action="store_true")
  ix.add_argument("roots", nargs="*")
  se = sub.add_parser("search")
  se.add_argument("--index", required=True)
  se.add_argument("--k", type=int, default=8)
  se.add_argument("--path", default="")
  se.add_argument("query", nargs="*")
  rd = sub.add_parser("read")
  rd.add_argument("--index", required=True)
  rd.add_argument("--path", required=True)
  rd.add_argument("--part", default="")
  rd.add_argument("--start", type=int, default=1)
  rd.add_argument("--lines", type=int, default=200)
  args = ap.parse_args(argv)
  if args.mode == "index":
    return build_index(args)
  if args.mode == "search":
    return search(args)
  if args.mode == "read":
    return read(args)
  if args.mode != "extract":
    ap.print_help()
    return 2
  if args.deadline:
    DEADLINE[0] = time.monotonic() + args.deadline
  for path in walk_files(args.paths, args.max_files):
    if DEADLINE[0] is not None and time.monotonic() > DEADLINE[0]:
      break
    rec = extract_one(path, args)
    sys.stdout.write(json.dumps(rec) + "\n")
    sys.stdout.flush()
  return 0


if __name__ == "__main__":
  sys.exit(main())
