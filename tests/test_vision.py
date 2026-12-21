"""Image viewing: the views, the message the model gets, and the limits.

Every image here is generated in the test.
"""

import asyncio
import base64
import io
import json
import pathlib
import random
import subprocess
import sys

import harness
from PIL import Image
import pytest
import taskbridge
import textract
from tests.conftest import Scripted, reply
import vision


def picture(width, height, fmt="PNG", mode="RGB", mark=None):
  """Returns the bytes of a white image with one black pixel block at `mark`."""
  img = Image.new(mode, (width, height), "white")
  if mark:
    x, y = mark
    for dx in range(4):
      for dy in range(4):
        img.putpixel((x + dx, y + dy), 0 if mode in ("L", "1") else (0, 0, 0))
  out = io.BytesIO()
  img.save(out, fmt)
  return out.getvalue()


def decoded(message):
  """Returns (text, PIL image) of an image message."""
  text, image = message["content"]
  assert text["type"] == "text" and image["type"] == "image_url"
  head, payload = image["image_url"]["url"].split(",", 1)
  assert head.startswith("data:image/") and head.endswith(";base64")
  return text["text"], Image.open(io.BytesIO(base64.b64decode(payload)))


def run(agent):
  return asyncio.run(agent.run())


def view(path, **args):
  return reply(calls=(("view_image", {"path": path, **args}),))


def test_render_scales_crops_and_reports():
  data = picture(3000, 1000)
  whole = vision.render(data, 1568)
  assert whole.original == (3000, 1000) and whole.sent == (1568, 523)
  assert whole.whole and whole.mime == "image/png"
  assert "showing the whole image at scale 0.523" in whole.describe("a.png")
  crop = vision.render(data, 1568, (100, 200, 600, 700))
  assert crop.sent == (500, 500) and crop.scale == 1.0
  text = crop.describe("a.png")
  assert "the region x 100 to 600, y 200 to 700 at scale 1 " in text
  assert "smaller crop box" not in text
  clamped = vision.render(data, 64, (2900, None, 99999, None))
  assert clamped.box == (2900, 0, 3000, 1000) and clamped.sent == (6, 64)
  with pytest.raises(ValueError, match="crop box is empty"):
    vision.render(data, 1568, (500, 0, 400, 10))
  with pytest.raises(ValueError, match="not a readable image"):
    vision.render(b"%PDF-1.7 not an image", 1568)


@pytest.mark.parametrize("fmt,mode", [
    ("JPEG", "RGB"), ("GIF", "L"), ("WEBP", "RGB"), ("BMP", "RGB"),
    ("TIFF", "1"), ("PNG", "RGBA"), ("TIFF", "I;16"),
])
def test_render_reads_the_common_formats(fmt, mode):
  got = vision.render(picture(200, 120, fmt, mode), 100)
  assert got.original == (200, 120) and got.sent == (100, 60)
  assert Image.open(io.BytesIO(got.data)).mode == "RGB"  # Vertex Gemma refuses grey


def test_a_large_noisy_image_goes_out_as_jpeg():
  noise = Image.frombytes(
      "RGB", (1200, 1200), random.Random(0).randbytes(1200 * 1200 * 3)
  )
  out = io.BytesIO()
  noise.save(out, "PNG")
  got = vision.render(out.getvalue(), 1568)
  assert got.mime == "image/jpeg" and got.sent == (1200, 1200)


def test_the_image_follows_the_tool_results_in_a_user_message(task, check_dir):
  session = task("Read the drawing and write output/answer.txt.")
  pathlib.Path(session.workdir, "sheet.png").write_bytes(
      picture(4000, 2000, mark=(3000, 1500))
  )
  agent = Scripted(
      session,
      [
          reply(calls=(
              ("view_image", {"path": "sheet.png"}),
              ("bash", {"command": "echo hi"}),
          )),
          view("sheet.png", x0=2900, y0=1400, x1=3100, y1=1600),
          reply(calls=(("write_file", {"path": "output/answer.txt",
                                       "content": "42\n"}),)),
          reply("Done."),
      ],
      check_dir=check_dir,
  )
  run(agent)
  system = agent.prompts[0][0]["content"]
  assert "view_image shows you an image file" in system
  assert "instead of decoding image bytes" in system
  assert "view_image" in [t["function"]["name"] for t in agent.tools]
  second = agent.prompts[1]
  roles = [m["role"] for m in second[2:]]
  assert roles == ["assistant", "tool", "tool", "user"]
  assert isinstance(second[3]["content"], str)
  assert "original 4000 x 2000 px" in second[3]["content"]
  assert "The image is in the next message." in second[3]["content"]
  assert "minutes left" not in second[3]["content"]
  text, image = decoded(second[5])
  assert "sheet.png: original 4000 x 2000 px" in text
  assert "the whole image at scale 0.392" in text
  assert image.size == (1568, 784)
  text, image = decoded(agent.prompts[2][-1])
  assert "the region x 2900 to 3100, y 1400 to 1600 at scale 1 " in text
  assert image.size == (200, 200)
  assert image.convert("L").getpixel((101, 101)) == 0  # the mark, unscaled
  assert agent.summary()["images_shown"] == 2
  json.dumps(agent.messages)  # the conversation stays plain JSON


def test_errors_stay_text(task, check_dir):
  session = task("unused")
  app = pathlib.Path(session.workdir)
  (app / "notes.png").write_bytes(b"not an image at all")
  (app / "plan.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
  agent = Scripted(session, [], check_dir=check_dir)
  real = session.exec

  async def no_renderer(command, timeout_sec=120):
    if "pdftoppm" in command:
      return {"exit_code": 0, "output": "NORENDERER\n", "truncated": False,
              "timed_out": False}
    return await real(command, timeout_sec)

  session.exec = no_renderer
  bad = asyncio.run(agent.run_tool("view_image", {"path": "notes.png"}))
  assert bad.startswith("error:") and "not a readable image" in bad
  gone = asyncio.run(agent.run_tool("view_image", {"path": "nope.png"}))
  assert gone.startswith("error:") and "no such file" in gone
  pdf = asyncio.run(agent.run_tool("view_image", {"path": "plan.pdf"}))
  assert pdf.startswith("error: the container has no PDF renderer")
  assert agent.pending_images == []


def test_a_pdf_page_is_rendered_in_the_container(task, check_dir):
  session = task("unused")
  app = pathlib.Path(session.workdir)
  (app / "plan.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
  page = picture(1700, 2200, mark=(10, 10))
  agent = Scripted(session, [], check_dir=check_dir)
  real = session.exec
  seen = []

  async def renderer(command, timeout_sec=120):
    if "pdftoppm" in command:
      seen.append(command)
      out = pathlib.Path(agent.harness_dir, "view/page.png")
      out.parent.mkdir(parents=True, exist_ok=True)
      out.write_bytes(page)
      return {"exit_code": 0, "output": "RENDERED\n", "truncated": False,
              "timed_out": False}
    return await real(command, timeout_sec)

  session.exec = renderer
  got = asyncio.run(
      agent.run_tool("view_image", {"path": "plan.pdf", "page": 3})
  )
  assert "plan.pdf page 3 (rendered at 150 dpi): original 1700 x 2200" in got
  assert "n=3; r=150" in seen[0]
  _, image = decoded(agent.pending_images[0])
  assert image.size == (1212, 1568)


def test_a_file_over_one_read_comes_in_parts(task, check_dir, monkeypatch):
  session = task("unused")
  data = picture(900, 700, "BMP")
  pathlib.Path(session.workdir, "big.bmp").write_bytes(data)
  monkeypatch.setattr(harness, "IMAGE_PART_BYTES", 1 << 20)
  real = session.read_file

  async def limited(path):
    if path.endswith("big.bmp"):
      raise taskbridge.TaskError(
          f"{path} is {len(data)} bytes, over the 10 MB a read returns; read"
          " it in parts"
      )
    return await real(path)

  session.read_file = limited
  agent = Scripted(session, [], check_dir=check_dir)
  assert len(data) > 1 << 20
  assert asyncio.run(agent.read_bytes(f"{session.workdir}/big.bmp")) == data
  got = asyncio.run(agent.run_tool("view_image", {"path": "big.bmp"}))
  assert "original 900 x 700 px" in got


def test_old_images_become_notes(task, check_dir):
  session = task("Look at the sheets, then write output/answer.txt.")
  for n in range(6):
    pathlib.Path(session.workdir, f"s{n}.png").write_bytes(picture(80, 60))
  agent = Scripted(
      session,
      [view(f"s{n}.png") for n in range(6)] + [reply("Done.")],
      image_keep=4, gate=False, check_dir=check_dir,
  )
  run(agent)
  held = [m for m in agent.messages if vision.count(m)]
  notes = [m for m in agent.messages
           if isinstance(m["content"], str) and vision.REMOVED in m["content"]]
  # the fifth view took the count over 4, which left the newest 2; then one more
  assert len(held) == 3 and len(notes) == 3
  assert notes[0]["content"].startswith(
      "[harness: the image you asked for] s0.png: original 80 x 60 px"
  )
  assert "\n" not in notes[0]["content"]


def test_compaction_and_the_prompt_estimate_treat_images_as_fixed_size(
    task, check_dir):
  session = task("unused")
  agent = Scripted(session, [], image_tokens=1000, check_dir=check_dir)
  big = vision.message(vision.render(picture(1500, 1500), 1568), "sheet")
  agent.messages = [
      {"role": "system", "content": "s" * 400},
      {"role": "user", "content": "u" * 400},
  ]
  base = agent.estimate_prompt_tokens()
  for n in range(3):
    agent.messages += [
        {"role": "assistant", "content": "", "tool_calls": []},
        {"role": "tool", "tool_call_id": str(n), "content": "ok"},
        json.loads(json.dumps(big)),
    ]
  estimate = agent.estimate_prompt_tokens()
  assert 3000 < estimate - base < 3200
  agent.messages.append({"role": "assistant", "content": "seen"})
  agent.messages.append(json.loads(json.dumps(big)))  # not seen yet
  assert asyncio.run(agent.compact()) is True
  held = [n for n, m in enumerate(agent.messages) if vision.count(m)]
  assert len(held) == 2  # the newest two, the unseen one among them
  assert held[-1] == len(agent.messages) - 1
  assert any("replaced 2 old images" in log for log in session.logs)
  asyncio.run(agent.compact(force=True))
  held = [n for n, m in enumerate(agent.messages) if vision.count(m)]
  assert held == [len(agent.messages) - 1]


def test_a_refused_image_switches_vision_off(task, check_dir):
  session = task("unused")
  agent = Scripted(session, [], check_dir=check_dir)
  agent.messages = [
      {"role": "system", "content": "s"},
      {"role": "user", "content": "u"},
      vision.message(vision.render(picture(50, 50), 1568), "sheet"),
  ]
  assert asyncio.run(agent.remedy("Invalid content type: image_url")) is True
  assert not any(vision.count(m) for m in agent.messages)
  assert "did not accept the image" in agent.messages[-1]["content"]
  assert "view_image" not in [t["function"]["name"] for t in agent.tools]
  assert asyncio.run(agent.remedy("Invalid content type: image_url")) is False
  off = asyncio.run(agent.run_tool("view_image", {"path": "a.png"}))
  assert off == "error: there is no tool named view_image"


def test_the_switch_removes_the_tool_and_the_prompt(task, check_dir):
  session = task("Write output/answer.txt.")
  agent = Scripted(session, [], use_vision=False, check_dir=check_dir)
  system = asyncio.run(agent.setup())
  assert "view_image" not in system
  assert "view_image" not in [t["function"]["name"] for t in agent.tools]


def test_responses_api_gets_its_own_part_types():
  m = vision.message(vision.render(picture(20, 20), 64), "sheet")
  out = vision.for_responses([{"role": "user", "content": "plain"}, m])
  assert out[0] == {"role": "user", "content": "plain"}
  assert [p["type"] for p in out[1]["content"]] == ["input_text", "input_image"]
  assert out[1]["content"][1]["image_url"].startswith("data:image/png;base64,")
  assert m["content"][1]["type"] == "image_url"  # the stored message is intact


def test_header_sizes_and_the_index_listing(task, check_dir, tmp_path):
  cases = [("a.png", "PNG", "RGB"), ("b.jpg", "JPEG", "RGB"),
           ("c.gif", "GIF", "L"), ("d.webp", "WEBP", "RGB"),
           ("e.bmp", "BMP", "RGB"), ("f.tif", "TIFF", "L")]
  for name, fmt, mode in cases:
    path = tmp_path / name
    path.write_bytes(picture(321, 123, fmt, mode))
    assert textract.image_size(str(path)) == (321, 123), name
  (tmp_path / "g.png").write_bytes(b"\x89PNG broken")
  assert textract.image_size(str(tmp_path / "g.png")) is None

  session = task("Read the drawings in drawings/ and write output/answer.txt.")
  drawings = pathlib.Path(session.workdir, "drawings")
  drawings.mkdir()
  (drawings / "S-101.png").write_bytes(picture(2400, 1600))
  (drawings / "spec.txt").write_text("Concrete grade C30.\n")
  agent = Scripted(session, [], check_dir=check_dir)
  system = asyncio.run(agent.setup())
  assert "S-101.png (" in system and "png, image, 2400 x 1600 px)" in system
  assert "1 of them are images, listed with their pixel size." in system
  assert agent.index_info["images"] == 1
  manifest = pathlib.Path(agent.index_dir, "manifest.tsv").read_text()
  assert "image, 2400 x 1600 px" in manifest


def test_textract_still_runs_on_the_standard_library_alone():
  code = "import sys; sys.modules['PIL'] = None; import textract"
  subprocess.run([sys.executable, "-c", code], check=True,
                 cwd=pathlib.Path(textract.__file__).parent)


@pytest.mark.parametrize("mode", ["L", "1", "RGB"])
def test_a_grey_image_goes_out_with_one_pixel_off_grey(mode):
  # Gemma on Vertex refuses images whose pixels are all grey
  got = vision.render(picture(200, 120, "PNG", mode), 100)
  img = Image.open(io.BytesIO(got.data)).convert("RGB")
  r, g, b = img.split()
  from PIL import ImageChops
  assert ImageChops.difference(r, g).getbbox() or ImageChops.difference(g, b).getbbox()
  px = img.getpixel((img.width - 1, img.height - 1))
  assert max(px) - min(px) == 2
