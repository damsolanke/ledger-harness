"""Small synthetic IFC4 models for the clash tests, built with IfcOpenShell.

`Model` writes a project, a site and a storey, and adds elements as extruded
rectangles (boxes) or circles (pipes) placed in the site's coordinates.
"""

from __future__ import annotations

import ifcopenshell
import ifcopenshell.guid


class Model:
  """An IFC4 file with a spatial structure and helpers to add elements."""

  def __init__(self, unit: str = "m"):
    self.f = f = ifcopenshell.file(schema="IFC4")
    self.scale = 1000.0 if unit == "mm" else 1.0
    self.origin = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    self.z = f.createIfcDirection((0.0, 0.0, 1.0))
    self.x = f.createIfcDirection((1.0, 0.0, 0.0))
    self.axes = f.createIfcAxis2Placement3D(self.origin, self.z, self.x)
    context = f.createIfcGeometricRepresentationContext(
        None, "Model", 3, 1e-5, self.axes, None)
    self.body = f.createIfcGeometricRepresentationSubContext(
        "Body", "Model", None, None, None, None, context, None, "MODEL_VIEW",
        None)
    length = f.createIfcSIUnit(
        None, "LENGTHUNIT", "MILLI" if unit == "mm" else None, "METRE")
    project = f.createIfcProject(
        self.guid(), None, "Project", None, None, None, None, [context],
        f.createIfcUnitAssignment([length]))
    self.site_placement = f.createIfcLocalPlacement(None, self.axes)
    site = f.createIfcSite(self.guid(), None, "Site", None, None,
                           self.site_placement, None, None, "ELEMENT", None,
                           None, None, None, None)
    storey = f.createIfcBuildingStorey(
        self.guid(), None, "Level 1", None, None,
        f.createIfcLocalPlacement(self.site_placement, self.axes), None,
        None, "ELEMENT", 0.0)
    f.createIfcRelAggregates(self.guid(), None, None, None, project, [site])
    f.createIfcRelAggregates(self.guid(), None, None, None, site, [storey])
    self.storey = storey
    self.elements = []

  @classmethod
  def load(cls, path) -> "Model":
    """Opens a file this class wrote, to add elements to it."""
    m = cls.__new__(cls)
    m.f = f = ifcopenshell.open(str(path))
    unit = f.by_type("IfcSIUnit")[0]
    m.scale = 1000.0 if unit.Prefix == "MILLI" else 1.0
    m.site_placement = f.by_type("IfcSite")[0].ObjectPlacement
    m.axes = m.site_placement.RelativePlacement
    m.origin, m.z, m.x = m.axes.Location, m.axes.Axis, m.axes.RefDirection
    m.body = f.by_type("IfcGeometricRepresentationSubContext")[0]
    m.storey = f.by_type("IfcBuildingStorey")[0]
    m.elements = []
    return m

  @staticmethod
  def guid() -> str:
    return ifcopenshell.guid.new()

  def _place(self, at, direction=None):
    f, s = self.f, self.scale
    point = f.createIfcCartesianPoint(tuple(float(c) * s for c in at))
    if direction is None:
      axes = f.createIfcAxis2Placement3D(point, self.z, self.x)
    else:
      ref = (0.0, 0.0, 1.0) if abs(direction[2]) < 0.9 else (1.0, 0.0, 0.0)
      axes = f.createIfcAxis2Placement3D(
          point, f.createIfcDirection(tuple(float(c) for c in direction)),
          f.createIfcDirection(ref))
    return f.createIfcLocalPlacement(self.site_placement, axes)

  def _shape(self, profile, depth):
    f = self.f
    solid = f.createIfcExtrudedAreaSolid(profile, self.axes, self.z,
                                         float(depth) * self.scale)
    rep = f.createIfcShapeRepresentation(self.body, "Body", "SweptSolid",
                                         [solid])
    return f.createIfcProductDefinitionShape(None, None, [rep])

  def add(self, cls, name, placement, shape):
    element = self.f.create_entity(
        cls, GlobalId=self.guid(), Name=name, ObjectPlacement=placement,
        Representation=shape)
    self.elements.append(element)
    return element

  def box(self, cls, name, at, size):
    """An element filling the box from `at` with sides `size` (x, y, z)."""
    f, s = self.f, self.scale
    dx, dy, dz = (float(c) for c in size)
    profile = f.createIfcRectangleProfileDef(
        "AREA", None, f.createIfcAxis2Placement2D(
            f.createIfcCartesianPoint((dx * s / 2, dy * s / 2)), None),
        dx * s, dy * s)
    return self.add(cls, name, self._place(at), self._shape(profile, dz))

  def pipe(self, cls, name, start, direction, radius, length):
    """A cylinder from `start` along `direction`."""
    profile = self.f.createIfcCircleProfileDef(
        "AREA", None, None, float(radius) * self.scale)
    return self.add(cls, name, self._place(start, direction),
                    self._shape(profile, length))

  def broken(self, cls, name, at):
    """An element whose body cannot be built (a profile with no area)."""
    f = self.f
    profile = f.createIfcRectangleProfileDef("AREA", None, None, 0.0, 0.0)
    return self.add(cls, name, self._place(at), self._shape(profile, 1.0))

  def connect_ports(self, a, b):
    """Joins `a` and `b` through a port on each and IfcRelConnectsPorts."""
    f = self.f
    ports = []
    for element in (a, b):
      port = f.createIfcDistributionPort(
          self.guid(), None, "Port", None, None,
          element.ObjectPlacement, None, None, None, None)
      f.createIfcRelNests(self.guid(), None, None, None, element, [port])
      ports.append(port)
    f.createIfcRelConnectsPorts(self.guid(), None, None, None, *ports, None)

  def system(self, name, members):
    f = self.f
    group = f.createIfcDistributionSystem(self.guid(), None, name, None,
                                          None, None, None)
    f.createIfcRelAssignsToGroup(self.guid(), None, None, None, members,
                                 None, group)
    return group

  def write(self, path):
    self.f.createIfcRelContainedInSpatialStructure(
        self.guid(), None, None, None, list(self.elements), self.storey)
    self.f.write(str(path))
    return str(path)
