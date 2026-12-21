"""DC Model - Hall Seed 005 D100 - MEP Routing Coordinator
Generates IFC4 model for the coordinated data hall and routed overhead MEP.
"""
import sys
import os
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.validate

OUT_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "model.ifc")

def build_model(out_path):
    f = ifcopenshell.file(schema="IFC4")
    
    # Project and Units
    proj = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcProject", name="DataCenterProject")
    unit_mm = ifcopenshell.api.run("unit.add_si_unit", f, unit_type="LENGTHUNIT", prefix="MILLI")
    ifcopenshell.api.run("unit.assign_unit", f, units=[unit_mm])
    
    # Spatial hierarchy
    site = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    bldg = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Building")
    storey = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Level 0")
    space = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSpace", name="DataHall-1")
    
    ifcopenshell.api.run("aggregate.assign_object", f, relating_object=proj, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", f, relating_object=site, products=[bldg])
    ifcopenshell.api.run("aggregate.assign_object", f, relating_object=bldg, products=[storey])
    ifcopenshell.api.run("aggregate.assign_object", f, relating_object=storey, products=[space])
    
    # Contexts
    context = ifcopenshell.api.run("context.add_context", f, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=context)
    
    # Access Floor Slab
    floor_prof = f.createIfcRectangleProfileDef("AREA", "FLOOR_PROF", None, 27000.0, 24000.0)
    floor_rep = ifcopenshell.api.run("geometry.add_profile_representation", f, context=body, profile=floor_prof, depth=35.0)
    floor = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSlab", predefined_type="FLOOR", name="ACCESS_FLOOR")
    ifcopenshell.api.run("geometry.assign_representation", f, product=floor, representation=floor_rep)
    mat_floor = np.eye(4)
    mat_floor[0, 3] = 13.5
    mat_floor[1, 3] = 12.0
    mat_floor[2, 3] = -0.035
    ifcopenshell.api.run("geometry.edit_object_placement", f, product=floor, matrix=mat_floor)
    ifcopenshell.api.run("spatial.assign_container", f, relating_structure=space, products=[floor])
    
    # Ensure directory exists
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    f.write(out_path)
    print(f"Model written to {out_path}")

if __name__ == "__main__":
    build_model(OUT_PATH)
