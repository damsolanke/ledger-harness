"""Images for the model: decode, crop, downscale and wrap as message content.

The task container need not have an imaging library, so the harness reads an
image's bytes through the bridge and prepares them here with Pillow. A view is
a crop of the original (the whole image by default) scaled down so that its
longer side fits a limit, encoded as PNG, or as JPEG when the PNG would be
large. It reaches the model as a user message in Chat Completions format: a
text part describing the view and an `image_url` part with a `data:` URI.
"""

from __future__ import annotations

import base64
import dataclasses
import io
from typing import Any

from PIL import Image
from PIL import ImageChops
from PIL import ImageOps

# Drawing sheets scanned at 600 dpi reach a few hundred megapixels; anything
# larger is refused rather than decoded.
MAX_PIXELS = 400_000_000
MIN_SIDE = 64
# A PNG larger than this is sent as JPEG instead.
PNG_MAX_BYTES = 1_500_000
JPEG_QUALITY = 85
REMOVED = "[the image was removed to save context; call view_image again to see it]"

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


@dataclasses.dataclass
class View:
  """An image prepared for the model."""

  data: bytes
  mime: str
  original: tuple[int, int]  # width, height of the source image
  box: tuple[int, int, int, int]  # the region shown, in source pixels
  sent: tuple[int, int]  # width, height of the image sent

  @property
  def scale(self) -> float:
    return self.sent[0] / max(1, self.box[2] - self.box[0])

  @property
  def whole(self) -> bool:
    return self.box == (0, 0, *self.original)

  def describe(self, name: str) -> str:
    """Returns the line that tells the model what it is looking at."""
    x0, y0, x1, y1 = self.box
    region = "the whole image" if self.whole else (
        f"the region x {x0} to {x1}, y {y0} to {y1}"
    )
    text = (
        f"{name}: original {self.original[0]} x {self.original[1]} px;"
        f" showing {region} at scale {self.scale:.3g}"
        f" ({self.sent[0]} x {self.sent[1]} px sent)."
    )
    if self.scale < 0.999:
      text += (
          " One pixel here covers"
          f" {1 / self.scale:.3g} original pixels; to read small text, view a"
          " smaller crop box (x0, y0, x1, y1 in original pixels)."
      )
    return text


def _flatten(img: Image.Image) -> Image.Image:
  """Returns `img` as 8-bit RGB, with transparency over white.

  Grey images go out as RGB too (see _not_grey for why).
  """
  if img.mode in ("I", "F") or img.mode.startswith("I;16"):
    low, high = img.getextrema()
    span = float(high - low) or 1.0
    img = img.point(lambda v: (v - low) * 255.0 / span).convert("L")
  if img.mode == "P" and "transparency" in img.info:
    img = img.convert("RGBA")
  if img.mode in ("RGBA", "LA", "PA"):
    img = img.convert("RGBA")
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    return Image.alpha_composite(white, img).convert("RGB")
  return img if img.mode == "RGB" else img.convert("RGB")


def _not_grey(img: Image.Image) -> Image.Image:
  """Returns `img` with its bottom-right corner block nudged off grey if every
  pixel is grey.

  Gemma on Vertex refuses an image whose pixels all have R = G = B, whatever
  its format ("Grayscale images are not supported for this model"). Moving
  the blue channel of an 8 x 8 corner block by two levels is invisible and,
  saved without chroma subsampling, survives JPEG as well as PNG.
  """
  r, g, b = img.split()
  if ImageChops.difference(r, g).getbbox() or ImageChops.difference(g, b).getbbox():
    return img
  img = img.copy()
  for x in range(max(0, img.width - 8), img.width):
    for y in range(max(0, img.height - 8), img.height):
      red, green, blue = img.getpixel((x, y))
      img.putpixel((x, y), (red, green, blue - 2 if blue >= 2 else blue + 2))
  return img


def render(
    data: bytes,
    max_side: int,
    box: tuple[int | None, int | None, int | None, int | None] | None = None,
) -> View:
  """Prepares the image in `data` for the model.

  Args:
    data: The image file's bytes (any format Pillow reads; the first frame of
      a file with several).
    max_side: The longest side of the image sent, in pixels.
    box: The crop (x0, y0, x1, y1) in the image's pixels; a None coordinate
      stands for that edge of the image.

  Returns:
    The view.

  Raises:
    ValueError: If the bytes are not a readable image, the image is too large
      to decode, or the crop box is empty.
  """
  try:
    img = Image.open(io.BytesIO(data))
    img.seek(0)
    img = ImageOps.exif_transpose(img)
    width, height = img.size
    x0, y0, x1, y1 = box or (None, None, None, None)
    x0 = 0 if x0 is None else max(0, min(int(x0), width))
    y0 = 0 if y0 is None else max(0, min(int(y0), height))
    x1 = width if x1 is None else max(0, min(int(x1), width))
    y1 = height if y1 is None else max(0, min(int(y1), height))
    if x1 <= x0 or y1 <= y0:
      raise ValueError(
          f"the crop box is empty: the image is {width} x {height} px and the"
          " box needs x0 < x1 and y0 < y1 inside it"
      )
    region = (x0, y0, x1, y1)
    if region != (0, 0, width, height):
      img = img.crop(region)
    img = _flatten(img)
    max_side = max(MIN_SIDE, int(max_side))
    longest = max(img.size)
    if longest > max_side:
      ratio = max_side / longest
      size = (max(1, round(img.width * ratio)), max(1, round(img.height * ratio)))
      img = img.resize(size, Image.Resampling.LANCZOS, reducing_gap=2.0)
    img = _not_grey(img)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    mime = "image/png"
    if out.tell() > PNG_MAX_BYTES:
      out = io.BytesIO()
      img.save(out, "JPEG", quality=JPEG_QUALITY, subsampling=0)
      mime = "image/jpeg"
  except Image.DecompressionBombError as exc:
    raise ValueError(
        f"the image is too large to decode (over {MAX_PIXELS} pixels)"
    ) from exc
  except (OSError, SyntaxError, EOFError, MemoryError) as exc:
    # Pillow raises OSError subclasses for unknown and broken files
    raise ValueError(f"not a readable image ({exc})"[:300]) from exc
  return View(out.getvalue(), mime, (width, height), region, img.size)


def message(view: View, text: str) -> dict[str, Any]:
  """Returns the user message that shows `view` to the model."""
  url = f"data:{view.mime};base64,{base64.b64encode(view.data).decode()}"
  return {
      "role": "user",
      "content": [
          {"type": "text", "text": text},
          {"type": "image_url", "image_url": {"url": url}},
      ],
  }


def count(m: dict[str, Any]) -> int:
  """Returns how many images message `m` carries."""
  content = m.get("content")
  if not isinstance(content, list):
    return 0
  return sum(
      isinstance(p, dict) and p.get("type") == "image_url" for p in content
  )


def text_of(m: dict[str, Any]) -> str:
  """Returns the text parts of message `m` joined."""
  content = m.get("content")
  if not isinstance(content, list):
    return content or ""
  return "\n".join(
      p.get("text", "") for p in content
      if isinstance(p, dict) and p.get("type") == "text"
  )


def strip(m: dict[str, Any], note: str = REMOVED) -> None:
  """Replaces the images of message `m` with a one-line note, in place."""
  m["content"] = f"{text_of(m)} {note}".strip()


def for_responses(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Returns `messages` with image messages in the Responses API's part types."""
  out = []
  for m in messages:
    if count(m):
      parts = []
      for p in m["content"]:
        if p.get("type") == "image_url":
          parts.append({"type": "input_image",
                        "image_url": p["image_url"]["url"]})
        else:
          parts.append({"type": "input_text", "text": p.get("text", "")})
      m = {**m, "content": parts}
    out.append(m)
  return out

