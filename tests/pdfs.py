"""Small synthetic PDF files for the extractor tests (no PDF library needed).

`build` writes objects with a cross-reference stream, so files are valid PDF
1.5, objects inside an object stream included.
"""

from __future__ import annotations

import struct
import zlib


def stream(data: bytes, extra: bytes = b"", compress: bool = False) -> bytes:
  """A stream object body."""
  if compress:
    data = zlib.compress(data)
    extra += b" /Filter /FlateDecode"
  return b"<< /Length %d%s >>\nstream\n" % (len(data), extra) + data + (
      b"\nendstream"
  )


def build(objects: dict[int, bytes], packed: dict[int, bytes] | None = None,
          root: int = 1) -> bytes:
  """Writes a PDF.

  Args:
    objects: Object number to body, written directly.
    packed: Object number to body, written into one object stream.
    root: The catalog's object number.

  Returns:
    The file's bytes.
  """
  packed = packed or {}
  out = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
  where: dict[int, tuple[int, int, int]] = {}
  for num in sorted(objects):
    where[num] = (1, len(out), 0)
    out += b"%d 0 obj\n" % num + objects[num] + b"\nendobj\n"
  top = max(list(objects) + list(packed) + [0])
  if packed:
    stm = top + 1
    head, body = [], b""
    for i, num in enumerate(sorted(packed)):
      head.append(b"%d %d" % (num, len(body)))
      body += packed[num] + b"\n"
      where[num] = (2, stm, i)
    header = b" ".join(head) + b"\n"
    data = header + body
    where[stm] = (1, len(out), 0)
    out += b"%d 0 obj\n" % stm + stream(
        data, b" /Type /ObjStm /N %d /First %d" % (len(packed), len(header)),
        compress=True) + b"\nendobj\n"
    top = stm
  xref = top + 1
  where[xref] = (1, len(out), 0)
  size = xref + 1
  rows = b""
  for num in range(size):
    kind, a, b = where.get(num, (0, 0, 65535 if num == 0 else 0))
    rows += struct.pack(">BIH", kind, a, b)
  out += b"%d 0 obj\n" % xref + stream(
      rows, b" /Type /XRef /Size %d /W [1 4 2] /Root %d 0 R" % (size, root)
  ) + b"\nendobj\n"
  out += b"startxref\n%d\n%%%%EOF\n" % where[xref][1]
  return bytes(out)


def simple_two_pages() -> bytes:
  """Helvetica with WinAnsi and Differences, resources inherited, 2 pages."""
  page1 = (b"BT /F1 12 Tf 72 720 Td (Allowable bearing pressure 150 kPa) Tj"
           b" 0 -14 Td (Clause 4.2.1 \\(geotechnical\\)) Tj ET")
  page2 = b"BT /F1 12 Tf 72 720 Td (Settlement 18 mm \\200 limit 25 \\201 2) Tj ET"
  return build({
      1: b"<< /Type /Catalog /Pages 2 0 R >>",
      2: b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2"
         b" /Resources << /Font << /F1 5 0 R >> >> >>",
      3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
         b" /Contents 6 0 R >>",
      4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
         b" /Contents 7 0 R >>",
      5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding"
         b" << /BaseEncoding /WinAnsiEncoding /Differences [128 /degree"
         b" /plusminus] >> >>",
      6: stream(page1),
      7: stream(page2),
  })


def cid(text: str) -> bytes:
  """Hex string of 2-byte codes: code = ord(char) - 0x1F."""
  return b"<" + b"".join(b"%04X" % (ord(c) - 0x1F) for c in text) + b">"


def cid_font_packed() -> bytes:
  """Type0 Identity-H font with ToUnicode and widths; pages in an object
  stream; words split into runs for kerning, as Skia writes them."""
  w = 500  # every glyph 500/1000 em wide
  run = len("Retaining wall R") * w / 1000 * 10
  content = (
      b"BT /F1 10 Tf 1 0 0 1 72 700 Tm " + cid("Retaining wall R") + b" Tj "
      + b"%g 0 Td " % run + cid("W") + b" Tj "
      + b"%g 0 Td " % (w / 1000 * 10) + cid("-2 check") + b" Tj ET "
      b"BT /F1 10 Tf 1 0 0 1 72 680 Tm [" + cid("Overturning") + b" -300 "
      + cid("factor") + b"] TJ [" + cid(" F") + b" 80 " + cid("S 2.1")
      + b"] TJ ET"
  )
  cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
          b"1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
          b"1 beginbfrange <0001> <005F> <0020> endbfrange\n"
          b"endcmap CMapName currentdict /CMap defineresource pop end end")
  return build(
      {
          1: b"<< /Type /Catalog /Pages 2 0 R >>",
          5: b"<< /Type /Font /Subtype /Type0 /BaseFont /Synth"
             b" /Encoding /Identity-H /DescendantFonts [6 0 R]"
             b" /ToUnicode 7 0 R >>",
          6: b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Synth"
             b" /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity)"
             b" /Supplement 0 >> /DW 1000 /W [1 95 %d] >>" % w,
          7: stream(cmap, compress=True),
          8: stream(content, compress=True),
      },
      packed={
          2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
          3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
             b" /Resources << /Font << /F1 5 0 R >> >> /Contents 8 0 R >>",
      },
  )


def form_xobject() -> bytes:
  """Text inside a form XObject, placed with cm."""
  form = b"BT /F1 9 Tf 0 0 Td (Title block: drawing S-101 rev C) Tj ET"
  return build({
      1: b"<< /Type /Catalog /Pages 2 0 R >>",
      2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
      3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
         b" /Resources << /XObject << /Fm1 5 0 R >> >> /Contents 4 0 R >>",
      4: stream(b"q 1 0 0 1 400 40 cm /Fm1 Do Q"),
      5: stream(form, b" /Type /XObject /Subtype /Form /BBox [0 0 200 20]"
                b" /Resources << /Font << /F1 6 0 R >> >>"),
      6: b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
  })
