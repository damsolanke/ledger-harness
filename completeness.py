"""Completeness of the deliverables, and the guard against degenerate fixes.

A fix can make every violation check pass by leaving out what the task asks
for: no pipe, no clash. To see this, the harness measures each deliverable in
the task container with plain shell tools: the number of physical elements in
an IFC model (instances of IfcElement and its subtypes, read from the STEP
text), and the size and line count of a text file. A measure that falls below
`1 - drop` of an earlier version's counts as a sharp drop, once the earlier
value is large enough (FLOORS) to tell a drop from noise.
"""

from __future__ import annotations

import functools
import shlex

import deliverables

# A measure is compared only when the earlier value reaches its floor.
FLOORS = {"elements": 4.0, "bytes": 1024.0, "lines": 10.0}
# The measure that decides which of two versions is the fuller one.
PRIMARY = {"ifc": "elements"}
TEXT_KINDS = frozenset({"md", "txt", "csv", "tsv", "json", "py", "xml",
                        "yaml", "yml", "html", "tex", "dxf", "log", "geojson",
                        "svg", "inp", "dat"})

MEASURE_SCRIPT = r"""
measure() {{
  p=$1; slot=$2; kind=$3
  if [ ! -f "$p" ]; then echo "M $slot missing"; return; fi
  echo "M $slot bytes $(wc -c < "$p" | tr -d ' ') lines $(wc -l < "$p" | tr -d ' ')"
  if [ "$kind" = ifc ]; then
    grep -oE '= *IFC[A-Z0-9_]+ *\(' "$p" 2>/dev/null | tr -d ' (=' | sort \
      | uniq -c | while read -r n t; do echo "T $slot $t $n"; done
  fi
}}
{calls}
"""


@functools.lru_cache(maxsize=1)
def element_types() -> frozenset[str]:
  """Upper-case names of IfcElement and its subtypes in every known schema."""
  try:
    import ifcopenshell.ifcopenshell_wrapper as wrapper  # pylint: disable=import-outside-toplevel
  except ImportError:
    return frozenset()

  def below(decl) -> set[str]:
    out = {decl.name().upper()}
    for sub in decl.subtypes():
      out |= below(sub)
    return out

  names: set[str] = set()
  skip: set[str] = set()
  for schema in wrapper.schema_names():
    try:
      decls = wrapper.schema_by_name(schema)
      names |= below(decls.declaration_by_name("IfcElement"))
    except RuntimeError:
      continue
    for cls in ("IfcFeatureElementSubtraction", "IfcVirtualElement"):
      try:
        skip |= below(decls.declaration_by_name(cls))
      except RuntimeError:
        continue
  return frozenset(names - skip)


def measure_command(paths: list[str]) -> str:
  """A shell command that prints the measures of `paths` (see `parse`)."""
  q = shlex.quote
  calls = "\n".join(
      f"measure {q(p)} {slot} {q(deliverables.kind_of(p) or '-')}"
      for slot, p in enumerate(paths)
  )
  return MEASURE_SCRIPT.format(calls=calls)


def parse(output: str, paths: list[str]) -> dict[str, dict[str, float]]:
  """The measures of each path from `measure_command`'s output.

  Returns:
    For each path that was measured, its measures by name: "elements" for an
    IFC model, "bytes" and "lines" for a text file, and {} for a missing file
    (every measure 0) or a file of another kind.
  """
  raw: dict[int, dict[str, float]] = {}
  counts: dict[int, float] = {}
  types = element_types()
  for line in output.splitlines():
    parts = line.split()
    if len(parts) < 3 or not parts[1].isdigit():
      continue
    slot = int(parts[1])
    if not 0 <= slot < len(paths):
      continue
    if parts[0] == "M":
      raw[slot] = {}
      for name, value in zip(parts[2::2], parts[3::2]):
        if value.isdigit():
          raw[slot][name] = float(value)
    elif parts[0] == "T" and len(parts) == 4 and parts[3].isdigit():
      if parts[2] in types:
        counts[slot] = counts.get(slot, 0.0) + float(parts[3])
  out: dict[str, dict[str, float]] = {}
  for slot, found in raw.items():
    path = paths[slot]
    kind = deliverables.kind_of(path)
    if kind == "ifc":
      out[path] = {"elements": counts.get(slot, 0.0)} if found else {}
    elif kind in TEXT_KINDS:
      out[path] = {k: found[k] for k in ("bytes", "lines") if k in found}
    else:
      out[path] = {}
  return out


def drops(
    before: dict[str, dict[str, float]],
    after: dict[str, dict[str, float]],
    drop: float,
) -> dict[str, str]:
  """The sharp drops from `before` to `after`, a line for each deliverable.

  A measure drops sharply when its value after is below `1 - drop` times its
  value before and the value before reaches its floor. A path measured before
  and missing after has every measure 0; a path not measured after (not
  tracked any more) is skipped.

  Returns:
    For each deliverable with a sharp drop, a line naming the measures that
    fell, by path.
  """
  out = {}
  for path, old in before.items():
    if path not in after:
      continue
    new = after[path]
    fell = []
    for name, value in old.items():
      now = new.get(name, 0.0)
      if value >= FLOORS.get(name, 1.0) and now < (1 - drop) * value:
        fell.append(f"{name} {value:g} -> {now:g}")
    if fell:
      out[path] = f"{path}: " + ", ".join(fell)
  return out


def size(path: str, values: dict[str, float]) -> float:
  """The measure that ranks versions of `path` by completeness."""
  return values.get(PRIMARY.get(deliverables.kind_of(path), "bytes"), 0.0)
