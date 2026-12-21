"""Text extraction from synthetic task files with textract.py.

The PDFs are built byte by byte in tests/pdfs.py; the Office files with
python-docx and openpyxl, or as raw XML. The stdlib paths are what a task
container without PDF tools runs.
"""

import io
import json
import pathlib
import shutil
import subprocess
import sys
import zipfile

import docx
import openpyxl
import pytest
import textract
from tests import pdfs

SCRIPT = str(pathlib.Path(textract.__file__))


def extract(path, *flags, max_chars=20000):
  args = ["extract", "--max-chars", str(max_chars), *flags, "--", str(path)]
  out = subprocess.run(
      [sys.executable, "-I", SCRIPT, *args], capture_output=True, text=True,
      check=True, stdin=subprocess.DEVNULL,
  ).stdout
  return [json.loads(line) for line in out.splitlines()]


def one(path, *flags, **kw):
  recs = extract(path, *flags, **kw)
  assert len(recs) == 1
  return recs[0]


@pytest.mark.parametrize("name,expected", [
    ("simple_two_pages", [
        "[[page 1]]\nAllowable bearing pressure 150 kPa\n"
        "Clause 4.2.1 (geotechnical)",
        "[[page 2]]\nSettlement 18 mm ° limit 25 ± 2",
    ]),
    ("cid_font_packed", ["Retaining wall RW-2 check\nOverturning factor FS 2.1"]),
    ("form_xobject", ["Title block: drawing S-101 rev C"]),
])
def test_stdlib_pdf_reader(tmp_path, name, expected):
  path = tmp_path / f"{name}.pdf"
  path.write_bytes(getattr(pdfs, name)())
  rec = one(path, "--stdlib-only")
  assert rec["method"] == "stdlib" and rec["note"] == ""
  for part in expected:
    assert part in rec["text"]
  if name == "simple_two_pages":
    assert rec["parts"] == 2


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="no pdftotext")
def test_container_tools_are_preferred_and_agree(tmp_path):
  path = tmp_path / "cid.pdf"
  path.write_bytes(pdfs.cid_font_packed())
  rec = one(path)
  assert rec["method"] == "pdftotext"
  words = " ".join(rec["text"].split())
  assert "Retaining wall RW-2 check" in words
  assert "Overturning factor FS 2.1" in words


def test_docx_paragraphs_headings_tables_and_headers(tmp_path):
  d = docx.Document()
  d.sections[0].header.paragraphs[0].text = "Project 2207 - Pump station"
  d.add_heading("Design basis", level=1)
  d.add_paragraph("Duty flow 85 L/s at 18 m head.")
  table = d.add_table(rows=2, cols=2)
  table.cell(0, 0).text, table.cell(0, 1).text = "Pump", "Flow"
  table.cell(1, 0).text, table.cell(1, 1).text = "P-1", "85"
  path = tmp_path / "basis.docx"
  d.save(path)
  rec = one(path)
  assert rec["method"] == "ooxml"
  text = rec["text"]
  assert "# Design basis" in text and "Duty flow 85 L/s" in text
  assert "| Pump | Flow |" in text and "| P-1 | 85 |" in text
  assert "Project 2207 - Pump station" in text


def test_xlsx_sheets_values_and_formulas(tmp_path):
  wb = openpyxl.Workbook()
  ws = wb.active
  ws.title = "Loads"
  ws.append(["Member", "Load (kN)", "Factored"])
  ws.append(["B1", 12.5, "=B2*1.5"])
  wb.create_sheet("Notes")["A1"] = "ULS per clause 2.4"
  path = tmp_path / "loads.xlsx"
  wb.save(path)
  rec = one(path)
  assert rec["parts"] == 2
  text = rec["text"]
  assert "[[sheet Loads]]" in text and "[[sheet Notes]]" in text
  assert "A2=B1 | B2=12.5 | C2= (=B2*1.5)" in text
  assert "A1=ULS per clause 2.4" in text


def test_zip_lists_members_and_reads_documents_inside(tmp_path):
  d = docx.Document()
  d.add_paragraph("Settlement 18 mm.")
  memo = io.BytesIO()
  d.save(memo)
  path = tmp_path / "submission.zip"
  with zipfile.ZipFile(path, "w") as zf:
    zf.writestr("report/memo.docx", memo.getvalue())
    zf.writestr("calc/schedule.csv", "item,qty\npile,12\n")
    zf.writestr("model/blob.bin", b"\0\1\2")
  text = one(path)["text"]
  assert "zip archive, 3 members:" in text
  assert "[[member report/memo.docx]]\nSettlement 18 mm." in text
  assert "[[member calc/schedule.csv]]\nitem,qty" in text
  assert "model/blob.bin (3 bytes)" in text


def test_pptx_fcstd_dxf_ifc_and_html(tmp_path):
  slide = ('<p:sld xmlns:p="p" xmlns:a="a"><p:cSld><p:spTree><p:sp><p:txBody>'
           "<a:p><a:r><a:t>Phase 2 schedule</a:t></a:r></a:p>"
           "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>")
  with zipfile.ZipFile(tmp_path / "deck.pptx", "w") as zf:
    zf.writestr("ppt/slides/slide1.xml", slide)
  assert "[[slide 1]]\nPhase 2 schedule" in one(tmp_path / "deck.pptx")["text"]

  doc = ('<Document><Objects><Object type="Part::Box" name="Box"/></Objects>'
         '<ObjectData><Object name="Box"><Properties>'
         '<Property name="Label"><String value="Footing F1"/></Property>'
         '<Property name="Length"><Float value="2400"/></Property>'
         "</Properties></Object></ObjectData></Document>")
  with zipfile.ZipFile(tmp_path / "part.FCStd", "w") as zf:
    zf.writestr("Document.xml", doc)
  text = one(tmp_path / "part.FCStd")["text"]
  assert "Box (Part::Box): Label=Footing F1, Length=2400" in text

  (tmp_path / "grid.dxf").write_text(
      "0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\nANNO\n1\nGRID A\n0\nLINE\n8\n"
      "GRID\n0\nENDSEC\n0\nEOF\n")
  text = one(tmp_path / "grid.dxf")["text"]
  assert "TEXT 1" in text and "LINE 1" in text and "GRID A" in text

  (tmp_path / "model.ifc").write_text(
      "ISO-10303-21;\nDATA;\n#1=IFCWALL('2O2Fr$t4X7Zf8NOew3FLOH',$,'W-1',"
      "$,$,$,$,$,$);\n#2=IFCWALL('x',$,'W-2',$,$,$,$,$,$);\nENDSEC;\n")
  assert "IFC entities: IFCWALL 2" in one(tmp_path / "model.ifc")["text"]

  (tmp_path / "page.html").write_text(
      "<html><style>p{}</style><body><h1>Spec</h1><table><tr><td>A</td>"
      "<td>1</td></tr></table></body></html>")
  text = one(tmp_path / "page.html")["text"]
  assert "Spec" in text and "A | 1 |" in text and "p{}" not in text


def test_folders_limits_and_broken_files(tmp_path):
  out = tmp_path / "output"
  (out / ".cache").mkdir(parents=True)
  (out / ".cache" / "skip.txt").write_text("hidden folder")
  (out / "a.md").write_text("# A\n" + "x" * 500)
  (out / "b.csv").write_text("k,v\n1,2\n")
  (out / "broken.docx").write_bytes(b"PK\x03\x04 not really a zip")
  (out / "blob.bin").write_bytes(bytes(range(256)) * 4)
  recs = {pathlib.Path(r["path"]).name: r
          for r in extract(out, max_chars=100)}
  assert set(recs) == {"a.md", "b.csv", "broken.docx", "blob.bin"}
  assert recs["a.md"]["truncated"] and len(recs["a.md"]["text"]) == 100
  assert recs["broken.docx"]["note"].startswith("not read: BadZipFile")
  assert recs["blob.bin"]["note"] == "binary file, no text"
  assert len(extract(out, "--max-files", "2")) == 2


def test_tokens_keep_engineering_terms():
  got = textract.tokens("Wall RW-2: 12 kN/m per Clause 11.6.3.3 of the code")
  assert "rw-2" in got and "rw" in got and "2" in got
  assert "kn/m" in got and "kn" in got
  assert {"11.6.3.3", "11.6.3", "11.6"} <= set(got)
  assert "of" not in got and "the" not in got


def test_chunks_follow_parts_lines_and_overlap():
  lines = [f"line {n} " + "w" * 90 for n in range(40)]
  text = "[[page 1]]\n" + "\n".join(lines[:30]) + "\n[[page 2]]\n" + "\n".join(
      lines[30:])
  chunks = textract.chunks_of(text)
  assert {c[0] for c in chunks} == {"page 1", "page 2"}
  first, second = chunks[0], chunks[1]
  assert first[1] == 1 and first[3].startswith("line 0 ")
  assert second[1] <= first[2]  # the next chunk repeats the last lines
  assert all(len(c[3]) <= textract.CHUNK_CHARS + 200 for c in chunks)
  page2 = [c for c in chunks if c[0] == "page 2"][0]
  assert page2[3].startswith("line 30 ")


def test_index_limits_and_unreadable_files(tmp_path):
  root = tmp_path / "proj"
  root.mkdir()
  for n in range(5):
    (root / f"doc{n}.txt").write_text(f"Section {n}\n" + "text " * 400)
  (root / "drawing.dwg").write_bytes(b"AC1032" + bytes(200))
  out = tmp_path / "index"
  summary = json.loads(subprocess.run(
      [sys.executable, "-I", SCRIPT, "index", "--out", str(out),
       "--max-total", "5000", "--max-files", "5", "--", str(root)],
      capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL,
  ).stdout)
  assert summary["files"] == 5 and summary["more_files"] == 1
  assert summary["chars"] <= 5000 and summary["indexed"] < 5
  rows = (out / "manifest.tsv").read_text().splitlines()
  assert any("not indexed: the index is full" in r for r in rows)
  listing = "\n".join(summary["listing"])
  assert "doc0.txt (" in listing and "text indexed" in listing
