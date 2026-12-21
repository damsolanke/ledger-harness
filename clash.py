"""Geometric clash checks of IFC models, in the harness's own Python.

A model's own checks on IFC deliverables tend to reason about centerlines or
simplified boxes, while a clash detection program tests the elements' real
solids. This module does the latter: it parses the file with IfcOpenShell,
tessellates every element with geometry in world coordinates, finds candidate
pairs by axis-aligned boxes inflated by the clearance, and tests each pair:

- Both meshes closed (manifold): the exact boolean intersection (manifold3d)
  gives the overlap volume; the smallest side of its bounding box is reported
  as the overlap depth, and its centre as the location. One solid inside
  another counts as an overlap.
- A mesh that is open: triangle contacts and distances from FCL, plus a ray
  test for an open mesh lying inside a closed one. The depth is an estimate.
- No overlap: the minimum surface distance (FCL), against the clearance.

An overlap no deeper than the touch tolerance, or a gap no wider than it,
counts as touching, not as a clash. Pairs joined on purpose are listed apart:
elements related by an IFC connection (ports, element connections, fillings,
coverings, declared interferences, one assembly), and elements of one system
where one is a fitting or the overlap lies at the end of one of them.

By default the elements tested are those added or changed since the task
started: each element's geometry is fingerprinted by a hash of its placement,
representation, openings and projections that ignores step ids, and compared
with the fingerprints of the IFC files present at the start.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
import os
import random
import time
from typing import Any, Iterable

import numpy as np

# Classes that are never tested: they have geometry but no physical body.
NON_PHYSICAL = ("IfcFeatureElementSubtraction", "IfcVirtualElement",
                "IfcAnnotation", "IfcGrid", "IfcPort", "IfcStructuralItem")
# Spatial structure, tested only when asked (IFC4 and IFC2X3 names).
SPATIAL = ("IfcSpatialElement", "IfcSpatialStructureElement")
FITTINGS = ("IfcFlowFitting",)
# Representation identifiers of an element's 3D body.
BODY_IDS = ("Body", "Facetation", "Mesh", "Brep", "SurfaceModel")
# Overlap volumes below this (m3) are numerical noise of the boolean.
VOL_EPS = 1e-12
# An overlap within this distance of an element's end (along its main axis)
# joins two elements of one system end to end; at least twice the depth.
END_ZONE_M = 0.1
# Tessellation stops at this share of the time limit, leaving the rest to the
# pair tests.
TESSELLATE_SHARE = 0.6
# The cache of tessellated elements holds at most this many triangles.
CACHE_TRIANGLES = 6_000_000
# A model whose centre moves farther than this from the cache's origin (m)
# starts a new cache, so float32 solids keep millimetre precision.
SHIFT_RESET_M = 5000.0
# FCL reports at most this many triangle contacts per pair.
MAX_CONTACTS = 5000


class ClashError(ValueError):
  """Raised for a file that cannot be checked; the message goes to the model."""


def available() -> str:
  """Returns "" if the geometry libraries import, else the reason they do not."""
  try:
    import fcl  # pylint: disable=import-outside-toplevel,unused-import
    import ifcopenshell  # pylint: disable=import-outside-toplevel,unused-import
    import ifcopenshell.geom  # pylint: disable=import-outside-toplevel,unused-import
    import manifold3d  # pylint: disable=import-outside-toplevel,unused-import
  except Exception as exc:  # pylint: disable=broad-except
    return f"{type(exc).__name__}: {exc}"[:300]
  return ""


def open_model(path: str) -> Any:
  import ifcopenshell  # pylint: disable=import-outside-toplevel
  try:
    return ifcopenshell.open(path)
  except Exception as exc:  # pylint: disable=broad-except
    raise ClashError(f"not a readable IFC file ({exc})"[:300]) from exc


def _by_type(model: Any, name: str) -> list[Any]:
  try:
    return list(model.by_type(name))
  except (RuntimeError, ValueError):  # the class is not in this schema
    return []


def _is(entity: Any, names: Iterable[str]) -> bool:
  for name in names:
    try:
      if entity.is_a(name):
        return True
    except (RuntimeError, ValueError):
      continue
  return False


def schema_check(model: Any) -> tuple[int, str]:
  """Counts IFC schema and EXPRESS rule violations, as a strict validator does."""
  import ifcopenshell.validate  # pylint: disable=import-outside-toplevel
  logger = ifcopenshell.validate.json_logger()
  try:
    ifcopenshell.validate.validate(model, logger, express_rules=True)
  except Exception as exc:  # pylint: disable=broad-except
    return -1, f"validation could not run: {exc}"
  first = ""
  if logger.statements:
    st = logger.statements[0]
    first = " ".join(str(st.get("message", "")).split())[:300]
    inst = st.get("instance")
    if inst is not None:
      first += f" (on {str(inst)[:120]})"
  return len(logger.statements), first


def products(model: Any, include_spatial: bool = False) -> list[Any]:
  """The model's elements with a representation that may have a body."""
  out = []
  for p in _by_type(model, "IfcProduct"):
    if getattr(p, "Representation", None) is None:
      continue
    if _is(p, NON_PHYSICAL) or (not include_spatial and _is(p, SPATIAL)):
      continue
    out.append(p)
  return out


def has_body(product: Any) -> bool:
  """Whether the product has a 3D body representation to tessellate."""
  for rep in getattr(product.Representation, "Representations", None) or ():
    ident = getattr(rep, "RepresentationIdentifier", None)
    if ident in BODY_IDS:
      return True
    if ident is None and getattr(rep, "RepresentationType", None) in (
        "SweptSolid", "AdvancedSweptSolid", "Brep", "AdvancedBrep", "CSG",
        "Clipping", "SolidModel", "Tessellation", "MappedRepresentation",
        "SurfaceModel", "BoundingBox"):
      return True
  return False


def untessellated(model: Any, limit: int) -> list[str]:
  """Products (spatial ones included) whose Body representation fails to
  tessellate in world coordinates, each as 'Name (Class): reason'; at most
  `limit` products with a body are tried."""
  import ifcopenshell.geom  # pylint: disable=import-outside-toplevel
  settings = ifcopenshell.geom.settings()
  settings.set("use-world-coords", True)
  out, tried = [], 0
  for p in products(model, include_spatial=True):
    if not has_body(p):
      continue
    tried += 1
    if tried > limit:
      break
    try:
      ifcopenshell.geom.create_shape(settings, p)
    except Exception as exc:  # pylint: disable=broad-except
      why = bad_curve_index(p) or " ".join(str(exc).split())[:120]
      out.append(f"{p.Name or p.GlobalId} ({p.is_a()}): {why}")
  return out


def bad_curve_index(product: Any) -> str:
  """A segment of an IfcIndexedPolyCurve in the product's body that points
  past the curve's point list, described; "" if there is none."""
  for rep in getattr(product.Representation, "Representations", None) or ():
    stack = list(rep.Items or ())
    while stack:
      item = stack.pop()
      if item.is_a("IfcIndexedPolyCurve"):
        count = len(item.Points.CoordList or ())
        for seg in item.Segments or ():
          idx = seg.wrappedValue if hasattr(seg, "wrappedValue") else seg
          high = max(idx) if idx else 0
          if high > count:
            return (f"its IfcIndexedPolyCurve #{item.id()} has {count} points"
                    f" but a segment refers to point {high}; to close a"
                    " profile, end the segment on index 1, not on an extra one")
        continue
      for attr in ("SweptArea", "OuterCurve", "FirstOperand", "SecondOperand",
                   "MappingSource", "MappedRepresentation"):
        child = getattr(item, attr, None) if hasattr(item, attr) else None
        if child is not None:
          stack.extend(child.Items if attr == "MappedRepresentation" else [child])
      for inner in getattr(item, "InnerCurves", None) or ():
        stack.append(inner)
  return ""


class Hasher:
  """Content hashes of entities that ignore step ids (shared parts memoized)."""

  def __init__(self) -> None:
    self.memo: dict[int, bytes] = {}

  def entity(self, e: Any) -> bytes:
    key = e.id()
    if key and key in self.memo:
      return self.memo[key]
    h = hashlib.blake2b(digest_size=16)
    h.update(e.is_a().encode())
    for n in range(len(e)):
      h.update(b"|")
      self._value(h, e[n])
    digest = h.digest()
    if key:
      self.memo[key] = digest
    return digest

  def _value(self, h: Any, v: Any) -> None:
    if v is None:
      h.update(b"$")
    elif isinstance(v, (tuple, list)):
      h.update(b"(")
      for x in v:
        self._value(h, x)
        h.update(b",")
      h.update(b")")
    elif hasattr(v, "is_a") and hasattr(v, "id"):
      h.update(self.entity(v))
    elif isinstance(v, float):
      h.update(repr(round(v, 9)).encode())
    else:
      h.update(repr(v).encode())

  def element(self, p: Any) -> str:
    """The geometry fingerprint of a product: placement, body, openings."""
    h = hashlib.blake2b(digest_size=16)
    h.update(p.is_a().encode())
    for part in (getattr(p, "ObjectPlacement", None), p.Representation):
      h.update(self.entity(part) if part is not None else b"$")
    for inverse, attr in (("HasOpenings", "RelatedOpeningElement"),
                          ("HasProjections", "RelatedFeatureElement")):
      found = []
      for rel in getattr(p, inverse, None) or ():
        sub = getattr(rel, attr, None)
        if sub is None:
          continue
        s = hashlib.blake2b(digest_size=16)
        for part in (getattr(sub, "ObjectPlacement", None),
                     getattr(sub, "Representation", None)):
          s.update(self.entity(part) if part is not None else b"$")
        found.append(s.digest())
      for d in sorted(found):
        h.update(d)
    return h.hexdigest()


def fingerprints(model: Any) -> dict[str, set[str]]:
  """GlobalId -> geometry fingerprints of every product in `model`."""
  hasher, out = Hasher(), {}
  for p in products(model, include_spatial=True):
    guid = getattr(p, "GlobalId", None)
    if guid:
      out.setdefault(guid, set()).add(hasher.element(p))
  return out


def file_fingerprints(path: str) -> dict[str, set[str]]:
  """`fingerprints` of the IFC file at `path`."""
  return fingerprints(open_model(path))


@dataclasses.dataclass(eq=False)
class Body:
  """One element's tessellated geometry, in world coordinates (metres)."""

  id: int
  guid: str
  type: str
  name: str
  verts: np.ndarray  # (n, 3) float64
  faces: np.ndarray  # (m, 3) int64
  fitting: bool = False  # a fitting joins the elements of its system
  lo: np.ndarray = dataclasses.field(init=False)
  hi: np.ndarray = dataclasses.field(init=False)
  _solid: Any = dataclasses.field(default=None, init=False, repr=False)
  _solid_done: bool = dataclasses.field(default=False, init=False, repr=False)
  _fcl: Any = dataclasses.field(default=None, init=False, repr=False)
  _axis: Any = dataclasses.field(default=None, init=False, repr=False)

  def __post_init__(self) -> None:
    self.lo, self.hi = self.verts.min(axis=0), self.verts.max(axis=0)

  def label(self) -> str:
    name = f" '{self.name}'" if self.name else ""
    return f"{self.type}{name} ({self.guid})"

  def solid(self, shift: np.ndarray) -> Any:
    """The closed solid (manifold3d), or None for an open or broken mesh."""
    if self._solid_done:
      return self._solid
    self._solid_done = True
    import manifold3d  # pylint: disable=import-outside-toplevel
    verts = np.ascontiguousarray(self.verts - shift, dtype=np.float32)
    faces = np.ascontiguousarray(self.faces, dtype=np.uint32)
    for tri in (faces, faces[:, ::-1]):
      try:
        mesh = manifold3d.Mesh(vert_properties=verts,
                               tri_verts=np.ascontiguousarray(tri))
        mesh.merge()
        solid = manifold3d.Manifold(mesh)
      except Exception:  # pylint: disable=broad-except
        return None
      if solid.status() != manifold3d.Error.NoError or solid.is_empty():
        return None
      if solid.volume() > 0:
        self._solid = solid
        return solid
    return None

  def collision(self, shift: np.ndarray) -> Any:
    """The FCL collision object of the mesh, built once."""
    if self._fcl is None:
      import fcl  # pylint: disable=import-outside-toplevel
      model = fcl.BVHModel()
      model.beginModel(len(self.verts), len(self.faces))
      model.addSubModel(np.ascontiguousarray(self.verts - shift),
                        np.ascontiguousarray(self.faces, dtype=np.int32))
      model.endModel()
      self._fcl = fcl.CollisionObject(model, fcl.Transform())
    return self._fcl

  def axis(self) -> tuple[np.ndarray, np.ndarray, float, float]:
    """(centre, main axis, lowest and highest position on it)."""
    if self._axis is None:
      centre = self.verts.mean(axis=0)
      offsets = self.verts - centre
      if len(offsets) < 2:
        direction = np.array([1.0, 0.0, 0.0])
      else:
        _, vectors = np.linalg.eigh(offsets.T @ offsets)
        direction = vectors[:, -1]
      t = offsets @ direction
      self._axis = (centre, direction, float(t.min()), float(t.max()))
    return self._axis

  def at_end(self, point: np.ndarray, zone: float) -> bool:
    centre, direction, t0, t1 = self.axis()
    t = float((point - centre) @ direction)
    return min(t - t0, t1 - t) <= zone


@dataclasses.dataclass
class Hit:
  """A tested pair that clashes, breaks the clearance or touches."""

  a: Body
  b: Body
  kind: str  # "clash", "clearance" or "touch"
  where: np.ndarray  # world coordinates, metres
  depth: float | None = None  # overlap depth, metres
  volume: float | None = None  # overlap volume, m3
  distance: float | None = None  # surface gap, metres
  note: str = ""
  joined: str = ""  # why the pair counts as connected by design

  def line(self) -> str:
    x, y, z = (float(c) for c in self.where)
    if self.kind == "clash":
      size = (f"overlap depth {self.depth * 1000:.1f} mm"
              if self.depth is not None else "overlap (depth not measured)")
      if self.volume:
        size += f", volume {self.volume:.3g} m3"
    elif self.kind == "clearance":
      size = f"gap {self.distance * 1000:.1f} mm"
    else:
      size = "touching"
    text = (f"{self.a.label()} vs {self.b.label()}: {size}, at"
            f" ({x:.3f}, {y:.3f}, {z:.3f}) m")
    if self.note:
      text += f" [{self.note}]"
    if self.joined:
      text += f" [connected: {self.joined}]"
    return text

  def record(self) -> dict[str, Any]:
    return {
        "kind": self.kind,
        "a": [self.a.type, self.a.name, self.a.guid],
        "b": [self.b.type, self.b.name, self.b.guid],
        "depth_mm": None if self.depth is None else round(self.depth * 1e3, 2),
        "gap_mm": None if self.distance is None else round(
            self.distance * 1e3, 2),
        "where": [round(float(c), 3) for c in self.where],
        "joined": self.joined,
    }


class Cache:
  """Tessellated elements by (GlobalId, fingerprint), kept across calls."""

  def __init__(self, max_triangles: int = CACHE_TRIANGLES):
    self.bodies: dict[tuple[str, str], Body] = {}
    self.shift: np.ndarray | None = None
    self.max_triangles = max_triangles
    self.triangles = 0

  def origin(self, centre: np.ndarray) -> np.ndarray:
    """The coordinate shift of the solids; resets the cache if far off."""
    if self.shift is None or np.abs(centre - self.shift).max() > SHIFT_RESET_M:
      self.clear()
      self.shift = np.round(centre)
    return self.shift

  def clear(self) -> None:
    self.bodies, self.triangles = {}, 0

  def put(self, key: tuple[str, str], body: Body) -> None:
    if self.triangles + len(body.faces) > self.max_triangles:
      return
    self.bodies[key] = body
    self.triangles += len(body.faces)


@dataclasses.dataclass
class Result:
  """The outcome of one clash check."""

  path: str
  mode: str
  elements: int = 0
  tested: int = 0
  against: int = 0
  clearance_mm: float = 0.0
  touch_mm: float = 0.5
  include_connected: bool = True
  clashes: list[Hit] = dataclasses.field(default_factory=list)
  clearance: list[Hit] = dataclasses.field(default_factory=list)
  touching: int = 0
  connected: list[Hit] = dataclasses.field(default_factory=list)
  failed: list[tuple[str, str, str, str]] = dataclasses.field(
      default_factory=list)
  pairs_total: int = 0
  pairs_done: int = 0
  not_tessellated: int = 0
  duplicates: int = 0
  open_meshes: int = 0
  notes: list[str] = dataclasses.field(default_factory=list)
  seconds: float = 0.0
  # -1: not validated; else the count of IFC schema and EXPRESS rule violations
  schema_violations: int = -1
  schema_first: str = ""

  @property
  def hard(self) -> int:
    """Hard clashes: overlaps plus clearance breaches (joined pairs if asked)."""
    joined = len(self.connected) if self.include_connected else 0
    return len(self.clashes) + len(self.clearance) + joined

  @property
  def complete(self) -> bool:
    return self.pairs_done == self.pairs_total and not self.not_tessellated

  def summary(self) -> str:
    parts = []
    if self.schema_violations > 0:
      parts.append(f"{self.schema_violations} IFC schema/EXPRESS rule"
                   f" violation(s) (the file is invalid), first: {self.schema_first}")
    parts += [f"{self.hard} hard clash(es)" + (
        "" if self.complete else " found by an INCOMPLETE check (see the"
        " notes)")]
    if self.clearance_mm > 0:
      parts.append(f"{len(self.clashes)} overlapping and {len(self.clearance)}"
                   f" closer than {self.clearance_mm:g} mm")
    parts.append(f"{self.touching} touching within {self.touch_mm:g} mm (not"
                 " counted)")
    parts.append(f"{len(self.connected)} connected by design"
                 + (" (counted)" if self.include_connected else
                    " (not counted)"))
    return "; ".join(parts)

  def worst(self) -> list[Hit]:
    """The counted pairs, deepest overlaps first, then the smallest gaps."""
    hard = sorted(self.clashes, key=lambda h: -(h.depth or math.inf))
    hard += sorted(self.clearance, key=lambda h: h.distance or 0.0)
    return hard + (self.connected if self.include_connected else [])

  def brief(self, max_pairs: int = 3) -> str:
    """A short verdict for a ledger entry: the count, then the worst pairs."""
    hard = self.worst()
    text = ""
    if self.schema_violations > 0:
      text = (f"INVALID IFC: {self.schema_violations} schema/EXPRESS rule"
              f" violation(s), first: {self.schema_first}. ")
    text += f"{self.hard} hard clash(es)" + (
        "" if self.complete else " found by an incomplete check")
    if hard:
      text += ": " + "; ".join(h.line() for h in hard[:max_pairs])
      if len(hard) > max_pairs:
        text += f"; and {len(hard) - max_pairs} more"
    joined = ("counted" if self.include_connected else "not counted")
    text += (f". {self.tested} element(s) tested ({self.mode}); "
             f"{self.touching} touching not counted; {len(self.connected)}"
             f" connected by design {joined}.")
    if self.notes:
      text += " " + " ".join(self.notes)
    if self.failed:
      text += f" {len(self.failed)} element(s) produced no geometry."
    return text

  def report(self, max_pairs: int = 20) -> str:
    """The text the model gets."""
    lines = [
        f"{self.path}: {self.summary()}.",
        f"Tested {self.tested} element(s) ({self.mode}) against"
        f" {self.against} of the {self.elements} element(s) with geometry;"
        f" {self.pairs_done} of {self.pairs_total} candidate pair(s) tested"
        f" in {self.seconds:.1f} s. Coordinates are world coordinates in"
        " metres.",
    ]
    lines += [f"Note: {n}" for n in self.notes]
    hard = self.worst()
    if hard:
      lines.append(f"Worst {min(max_pairs, len(hard))} of {len(hard)}:")
      lines += [f"- {h.line()}" for h in hard[:max_pairs]]
    if self.connected and not self.include_connected:
      shown = self.connected[:max(3, max_pairs // 2)]
      lines.append(
          f"Connected by design, not counted ({len(self.connected)}; set"
          " include_connected to count them):")
      lines += [f"- {h.line()}" for h in shown]
    if self.failed:
      lines.append(f"{len(self.failed)} element(s) produced no geometry and"
                   " were not tested:")
      lines += [f"- {t} '{n}' ({g}): {why}" for t, n, g, why in
                self.failed[:10]]
    return "\n".join(lines)

  def record(self) -> dict[str, Any]:
    """The log entry."""
    return {
        "path": self.path,
        "mode": self.mode,
        "elements": self.elements,
        "tested": self.tested,
        "against": self.against,
        "clearance_mm": self.clearance_mm,
        "touch_mm": self.touch_mm,
        "hard": self.hard,
        "schema_violations": self.schema_violations,
        "clashes": len(self.clashes),
        "clearance_breaches": len(self.clearance),
        "touching": self.touching,
        "connected": len(self.connected),
        "failed": len(self.failed),
        "not_tessellated": self.not_tessellated,
        "open_meshes": self.open_meshes,
        "pairs_total": self.pairs_total,
        "pairs_done": self.pairs_done,
        "seconds": round(self.seconds, 2),
        "worst": [h.record() for h in self.worst()[:5]],
    }


def tessellate(
    model: Any, elements: list[Any], deadline: float, threads: int = 0
) -> tuple[dict[int, tuple[np.ndarray, np.ndarray]], bool]:
  """World-space meshes of `elements` by step id; False if time ran out."""
  import ifcopenshell.geom  # pylint: disable=import-outside-toplevel
  out: dict[int, tuple[np.ndarray, np.ndarray]] = {}
  if not elements:
    return out, True
  settings = ifcopenshell.geom.settings()
  settings.set("use-world-coords", True)
  settings.set("weld-vertices", True)
  threads = threads or max(1, min(8, os.cpu_count() or 1))
  try:
    iterator = ifcopenshell.geom.iterator(
        settings, model, threads, include=elements
    )
    ready = iterator.initialize()
  except Exception:  # pylint: disable=broad-except
    return out, True
  if not ready:
    return out, True
  while True:
    shape = iterator.get()
    geometry = shape.geometry
    verts = np.asarray(geometry.verts, dtype=np.float64).reshape(-1, 3)
    faces = np.asarray(geometry.faces, dtype=np.int64).reshape(-1, 3)
    if len(faces) and np.isfinite(verts).all():
      out[shape.id] = (verts, faces)
    if time.monotonic() > deadline:
      return out, not iterator.next()
    if not iterator.next():
      return out, True


def _inside(point: np.ndarray, verts: np.ndarray, faces: np.ndarray) -> bool:
  """Whether `point` lies inside the closed mesh (ray parity)."""
  direction = np.array([0.5773, 0.5774, 0.5776])
  v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
  e1, e2 = v1 - v0, v2 - v0
  p = np.cross(direction, e2)
  det = np.einsum("ij,ij->i", e1, p)
  ok = np.abs(det) > 1e-12
  inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
  s = point - v0
  u = np.einsum("ij,ij->i", s, p) * inv
  q = np.cross(s, e1)
  v = (q @ direction) * inv
  t = np.einsum("ij,ij->i", e2, q) * inv
  hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9)
  return bool(hit.sum() % 2)


def crossing_depth(
    a: Body, b: Body, pairs: np.ndarray
) -> tuple[float, np.ndarray]:
  """How deep crossing triangles reach through each other, and where.

  For each pair of crossing triangles, each triangle's reach through the
  other's plane is the smaller of its two sides' distances from that plane;
  the pair's depth is the smaller reach of the two (0 for faces that touch or
  lie in one plane). Returns the largest depth and the mean centre of the
  pairs that reach it, in world coordinates.
  """
  if not len(pairs):
    return 0.0, (np.maximum(a.lo, b.lo) + np.minimum(a.hi, b.hi)) / 2
  t1 = a.verts[a.faces[pairs[:, 0]]]
  t2 = b.verts[b.faces[pairs[:, 1]]]

  def reach(tri: np.ndarray, other: np.ndarray) -> np.ndarray:
    normal = np.cross(other[:, 1] - other[:, 0], other[:, 2] - other[:, 0])
    size = np.linalg.norm(normal, axis=1)
    ok = size > 1e-15
    normal = normal / np.where(ok, size, 1.0)[:, None]
    dist = np.einsum("kij,kj->ki", tri - other[:, :1], normal)
    out = np.minimum(dist.max(axis=1).clip(0), (-dist).max(axis=1).clip(0))
    return np.where(ok, out, 0.0)

  depth = np.minimum(reach(t1, t2), reach(t2, t1))
  top = float(depth.max())
  near = depth >= top * 0.999
  centres = (t1[near].mean(axis=1) + t2[near].mean(axis=1)) / 2
  return top, centres.mean(axis=0)


def compare(
    a: Body, b: Body, shift: np.ndarray, clearance: float, touch: float
) -> Hit | None:
  """Tests one pair; distances in metres. None when the pair is clear."""
  import fcl  # pylint: disable=import-outside-toplevel
  sa, sb = a.solid(shift), b.solid(shift)
  if sa is not None and sb is not None:
    overlap = sa ^ sb
    volume = overlap.volume()
    if volume > VOL_EPS:
      box = np.array(overlap.bounding_box(), dtype=np.float64)
      lo, hi = box[:3], box[3:]
      depth = float((hi - lo).min())
      where = (lo + hi) / 2 + shift
      kind = "clash" if depth > touch else "touch"
      return Hit(a, b, kind, where, depth=depth, volume=float(volume))
  else:
    request = fcl.CollisionRequest(num_max_contacts=MAX_CONTACTS,
                                   enable_contact=True)
    result = fcl.CollisionResult()
    if fcl.collide(a.collision(shift), b.collision(shift), request, result):
      pairs = np.array([(c.b1, c.b2) for c in result.contacts], dtype=np.int64)
      depth, where = crossing_depth(a, b, pairs)
      return Hit(a, b, "clash" if depth > touch else "touch", where,
                 depth=depth, note="open mesh: depth estimated from the"
                 " crossing triangles")
    for inner, outer, solid in ((a, b, sb), (b, a, sa)):
      if solid is not None and _inside(inner.verts[0], outer.verts,
                                       outer.faces):
        return Hit(a, b, "clash", inner.verts.mean(axis=0),
                   note=f"{inner.guid} lies inside {outer.guid}")
  request = fcl.DistanceRequest(enable_nearest_points=True)
  result = fcl.DistanceResult()
  gap = fcl.distance(a.collision(shift), b.collision(shift), request, result)
  gap = max(0.0, float(gap))
  if gap > touch and gap >= clearance:
    return None
  points = np.asarray(result.nearest_points, dtype=np.float64)
  where = points.mean(axis=0) + shift if points.size == 6 else (
      np.maximum(a.lo, b.lo) + np.minimum(a.hi, b.hi)) / 2
  if gap <= touch:
    return Hit(a, b, "touch", where, distance=gap)
  return Hit(a, b, "clearance", where, distance=gap)


class Links:
  """The model's connections by design between elements."""

  def __init__(self, model: Any):
    self.pairs: dict[frozenset[int], str] = {}
    self.parents: dict[int, set[int]] = {}
    self.systems: dict[int, set[int]] = {}

    def pair(x: Any, y: Any, why: str) -> None:
      if x is not None and y is not None and x.id() != y.id():
        self.pairs.setdefault(frozenset((x.id(), y.id())), why)

    for rel in _by_type(model, "IfcRelConnectsElements"):
      a, b = rel.RelatingElement, rel.RelatedElement
      pair(a, b, rel.is_a())
      for r in getattr(rel, "RealizingElements", None) or ():
        pair(r, a, rel.is_a())
        pair(r, b, rel.is_a())
    for rel in _by_type(model, "IfcRelConnectsPorts"):
      a, b = _port_owner(rel.RelatingPort), _port_owner(rel.RelatedPort)
      pair(a, b, "IfcRelConnectsPorts")
      realizing = getattr(rel, "RealizingElement", None)
      pair(realizing, a, "IfcRelConnectsPorts")
      pair(realizing, b, "IfcRelConnectsPorts")
    for rel in _by_type(model, "IfcRelFillsElement"):
      for voids in getattr(rel.RelatingOpeningElement, "VoidsElements",
                           None) or ():
        pair(voids.RelatingBuildingElement, rel.RelatedBuildingElement,
             "fills an opening")
    for rel in _by_type(model, "IfcRelCoversBldgElements"):
      for c in rel.RelatedCoverings or ():
        pair(rel.RelatingBuildingElement, c, "covering")
    for rel in _by_type(model, "IfcRelInterferesElements"):
      pair(rel.RelatingElement, rel.RelatedElement, "declared interference")
    for name in ("IfcRelAggregates", "IfcRelNests"):
      for rel in _by_type(model, name):
        parent = rel.RelatingObject
        if not parent.is_a("IfcProduct") or _is(parent, SPATIAL):
          continue
        for child in rel.RelatedObjects or ():
          self.parents.setdefault(child.id(), set()).add(parent.id())
    for rel in _by_type(model, "IfcRelAssignsToGroup"):
      group = rel.RelatingGroup
      if group is None or not group.is_a("IfcSystem") or _is(
          group, ("IfcZone",)):
        continue
      for member in rel.RelatedObjects or ():
        self.systems.setdefault(member.id(), set()).add(group.id())

  def joined(self, hit: Hit) -> str:
    """Why the pair of `hit` is connected by design, or ""."""
    a, b = hit.a, hit.b
    why = self.pairs.get(frozenset((a.id, b.id)))
    if why:
      return why
    pa, pb = self.parents.get(a.id, set()), self.parents.get(b.id, set())
    if pa & pb or a.id in pb or b.id in pa:
      return "parts of one assembly"
    if self.systems.get(a.id, set()) & self.systems.get(b.id, set()):
      if a.fitting or b.fitting:
        return "same system, fitting"
      zone = max(END_ZONE_M, 2 * (hit.depth or 0.0))
      if a.at_end(hit.where, zone) or b.at_end(hit.where, zone):
        return "same system, joined at an end"
    return ""


def _port_owner(port: Any) -> Any:
  """The element a port belongs to (IFC4 nesting or IFC2X3 relation)."""
  if port is None:
    return None
  for rel in getattr(port, "Nests", None) or ():
    return rel.RelatingObject
  for rel in getattr(port, "ContainedIn", None) or ():
    return rel.RelatedElement
  return None


def _select(items: list[Any], spec: Any) -> list[Any]:
  """Elements matching GlobalIds or class names in `spec` (list or string)."""
  if isinstance(spec, str):
    spec = [s for s in spec.replace(",", " ").split() if s]
  wanted = {str(s).strip() for s in spec or () if str(s).strip()}
  return [p for p in items
          if p.GlobalId in wanted or any(
              w.lower().startswith("ifc") and _is(p, (w,)) for w in wanted)]


def check(
    path: str,
    *,
    shown_path: str = "",
    test: Any = "changed",
    against: Any = "all",
    include_spatial: bool = False,
    clearance_mm: float = 0.0,
    touch_mm: float = 0.5,
    include_connected: bool = True,
    validate: bool = True,
    seconds: float = 120.0,
    start: dict[str, set[str]] | None = None,
    cache: Cache | None = None,
    seed: int = 0,
) -> Result:
  """Checks the IFC file at `path` for clashes.

  Args:
    path: The local file to read.
    shown_path: The file's name in the report (the container path).
    test: "changed" (elements added or changed since the start, by `start`;
      all elements without a snapshot), "all", or GlobalIds and class names.
    against: "all" or GlobalIds and class names.
    include_spatial: Also test sites, buildings, storeys and spaces.
    clearance_mm: Pairs closer than this are clearance breaches.
    touch_mm: Overlaps no deeper and gaps no wider than this are touching.
    include_connected: Count pairs connected by design as clashes.
    seconds: The time limit; tessellation and pair tests stop at it, and the
      report says what was left out.
    start: GlobalId -> fingerprints of the IFC files present at the start.
    cache: Tessellated elements kept across calls.
    seed: The order in which candidate pairs are sampled.

  Returns:
    The result.

  Raises:
    ClashError: If the file cannot be read.
  """
  started = time.monotonic()
  deadline = started + max(1.0, seconds)
  cache = cache if cache is not None else Cache()
  clearance = max(0.0, float(clearance_mm or 0)) / 1000.0
  touch = max(0.0, float(touch_mm if touch_mm is not None else 0.5)) / 1000.0
  model = open_model(path)
  everything = products(model, include_spatial)
  bodied = [p for p in everything if has_body(p)]
  result = Result(shown_path or path, "", clearance_mm=clearance * 1000,
                  touch_mm=touch * 1000, include_connected=include_connected)
  guids: dict[str, int] = {}
  for p in bodied:
    guids[p.GlobalId] = guids.get(p.GlobalId, 0) + 1
  result.duplicates = sum(1 for n in guids.values() if n > 1)
  if validate:
    result.schema_violations, result.schema_first = schema_check(model)
    if result.schema_violations < 0:
      result.notes.append("The IFC schema check did not run ("
                          f"{result.schema_first}); validity is unproven.")
  if result.duplicates:
    result.notes.append(f"{result.duplicates} GlobalId(s) are used by more"
                        " than one element; every GlobalId must be unique.")

  hasher = Hasher()
  prints = {p.id(): hasher.element(p) for p in bodied}
  if test in (None, "", "changed"):
    if start:
      tested = [p for p in bodied
                if prints[p.id()] not in start.get(p.GlobalId, ())]
      result.mode = "added or changed since the start"
      if not tested:
        tested = bodied
        result.mode = "all: no element was added or changed since the start"
    else:
      tested = bodied
      result.mode = "all: no IFC snapshot from the start to compare with"
  elif test == "all":
    tested, result.mode = bodied, "all"
  else:
    tested, result.mode = _select(bodied, test), "selected"
  others = bodied if against in (None, "", "all") else _select(bodied, against)
  result.elements, result.tested = len(bodied), len(tested)
  if not tested:
    result.notes.append("no element matches the elements to test")

  need = {p.id(): p for p in tested + others}
  bodies: dict[int, Body] = {}
  todo = []
  for pid, p in need.items():
    body = cache.bodies.get((p.GlobalId, prints[pid]))
    if body is not None and body.id == pid:
      bodies[pid] = body
    else:
      todo.append(p)
  # tested elements first, so a cut-off still covers them
  tested_ids = {p.id() for p in tested}
  todo.sort(key=lambda p: p.id() not in tested_ids)
  meshes, finished = tessellate(
      model, todo, started + TESSELLATE_SHARE * (deadline - started)
  )
  fresh = []
  for p in todo:
    mesh = meshes.get(p.id())
    if mesh is None:
      continue
    body = Body(p.id(), p.GlobalId, p.is_a(), str(p.Name or ""), *mesh,
                fitting=_is(p, FITTINGS))
    bodies[p.id()] = body
    fresh.append((p, body))
  for p in todo:
    if p.id() not in meshes:
      if finished:
        result.failed.append((p.is_a(), str(p.Name or ""), p.GlobalId,
                              "the geometry kernel produced no mesh"))
      else:
        result.not_tessellated += 1
  if result.not_tessellated:
    result.notes.append(
        f"time ran out while building the geometry: {result.not_tessellated}"
        " element(s) were not tessellated or tested; give a longer"
        " time_limit_sec or test fewer elements"
    )
  if not bodies:
    result.seconds = time.monotonic() - started
    return result
  centre = np.median(np.array([(b.lo + b.hi) / 2 for b in bodies.values()]),
                     axis=0)
  shift = cache.origin(centre)
  for p, body in fresh:
    cache.put((p.GlobalId, prints[p.id()]), body)

  left = [bodies[p.id()] for p in tested if p.id() in bodies]
  right = [bodies[p.id()] for p in others if p.id() in bodies]
  result.against = len(right)
  margin = max(clearance, touch)
  pairs = _candidates(left, right, margin)
  result.pairs_total = len(pairs)
  random.Random(seed).shuffle(pairs)
  links = Links(model)
  opened = set()
  for n, (a, b) in enumerate(pairs):
    if time.monotonic() > deadline:
      break
    hit = compare(a, b, shift, clearance, touch)
    result.pairs_done = n + 1
    for x in (a, b):
      if x.solid(shift) is None:
        opened.add(x.id)
    if hit is None:
      continue
    if hit.kind == "touch":
      result.touching += 1
      continue
    hit.joined = links.joined(hit)
    if hit.joined:
      result.connected.append(hit)
    elif hit.kind == "clash":
      result.clashes.append(hit)
    else:
      result.clearance.append(hit)
  result.open_meshes = len(opened)
  if result.pairs_done < result.pairs_total:
    result.notes.append(
        f"time ran out: {result.pairs_done} of {result.pairs_total} candidate"
        " pairs were tested (a random sample), so the counts are a lower"
        " bound; give a longer time_limit_sec or test fewer elements"
    )
  if opened:
    result.notes.append(
        f"{len(opened)} element(s) have open or non-manifold meshes; their"
        " overlap depths are estimates"
    )
  result.seconds = time.monotonic() - started
  return result


def _candidates(
    left: list[Body], right: list[Body], margin: float
) -> list[tuple[Body, Body]]:
  """Pairs whose boxes, inflated by `margin`, overlap; each pair once."""
  if not left or not right:
    return []
  lo = np.array([b.lo for b in right]) - margin
  hi = np.array([b.hi for b in right]) + margin
  ids = np.array([b.id for b in right])
  seen: set[tuple[int, int]] = set()
  out = []
  for a in left:
    near = np.nonzero(
        (lo <= a.hi).all(axis=1) & (hi >= a.lo).all(axis=1) & (ids != a.id)
    )[0]
    for j in near:
      b = right[j]
      key = (min(a.id, b.id), max(a.id, b.id))
      if key not in seen:
        seen.add(key)
        out.append((a, b))
  return out
