import sys
import os
import math
import json
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.validate

def build_model(out_path="output/model.ifc"):
    print("Initializing IFC4 model...")
    model = ifcopenshell.file(schema="IFC4")
    
    # 1. Project & Units
    project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name="DataHall")
    ifcopenshell.api.run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETRE"})
    
    # 2. Contexts
    context = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", model, context_type="Model", 
                                context_identifier="Body", target_view="MODEL_VIEW", parent=context)
    
    # 3. Spatial Hierarchy
    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="DataCenterSite")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="DataCenterBuilding")
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="DataHall-1")
    
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[building])
    ifcopenshell.api.run("aggregate.assign_object", model, relating_object=building, products=[storey])
    
    # Helper to add property sets
    def add_pset(product, pset_name, properties):
        pset = model.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name=pset_name)
        props = []
        for k, v in properties.items():
            if isinstance(v, bool):
                val = model.create_entity("IfcBoolean", v)
            elif isinstance(v, int):
                val = model.create_entity("IfcInteger", v)
            elif isinstance(v, float):
                val = model.create_entity("IfcReal", v)
            else:
                val = model.create_entity("IfcText", str(v))
            prop = model.create_entity("IfcPropertySingleValue", Name=k, NominalValue=val)
            props.append(prop)
        pset.HasProperties = props
        model.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(),
                            RelatingPropertyDefinition=pset, RelatedObjects=[product])

    # Helper for Box geometry
    def add_box_product(ifc_class, predefined_type, name, object_type, dx, dy, dz, x_c, y_c, z_c, rot_deg=0):
        pts_2d = [
            (-dx / 2.0, -dy / 2.0),
            ( dx / 2.0, -dy / 2.0),
            ( dx / 2.0,  dy / 2.0),
            (-dx / 2.0,  dy / 2.0),
            (-dx / 2.0, -dy / 2.0)
        ]
        cart_pts = [model.create_entity("IfcCartesianPoint", Coordinates=pt) for pt in pts_2d]
        poly = model.create_entity("IfcPolyline", Points=cart_pts)
        profile = model.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=poly)
        
        pos_pt = model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, -dz / 2.0))
        pos_axis = model.create_entity("IfcAxis2Placement3D", Location=pos_pt)
        dir_z = model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
        solid = model.create_entity("IfcExtrudedAreaSolid", SweptArea=profile, Position=pos_axis, ExtrudedDirection=dir_z, Depth=float(dz))
        rep = model.create_entity("IfcShapeRepresentation", ContextOfItems=body, RepresentationIdentifier="Body", RepresentationType="SweptSolid", Items=[solid])
        
        prod = ifcopenshell.api.run("root.create_entity", model, ifc_class=ifc_class, predefined_type=predefined_type, name=name)
        if object_type:
            prod.ObjectType = object_type
        prod.Representation = model.create_entity("IfcProductDefinitionShape", Representations=[rep])
        
        rad = math.radians(rot_deg)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)
        matrix = np.array([
            [ cos_r, -sin_r, 0.0, x_c / 1000.0],
            [ sin_r,  cos_r, 0.0, y_c / 1000.0],
            [   0.0,    0.0, 1.0, z_c / 1000.0],
            [   0.0,    0.0, 0.0, 1.0]
        ])
        ifcopenshell.api.run("geometry.edit_object_placement", model, product=prod, matrix=matrix)
        ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[prod])
        return prod

    # Helper for Pipe segment
    def add_pipe_segment(name, p1, p2, radius=84.15, object_type="ChilledWaterPipe"):
        p1 = np.array(p1, dtype=float)
        p2 = np.array(p2, dtype=float)
        vec = p2 - p1
        length = np.linalg.norm(vec)
        if length < 1e-3:
            return None
        dir_z = vec / length
        if abs(dir_z[2]) > 0.9:
            ref = np.array([1.0, 0.0, 0.0])
        else:
            ref = np.array([0.0, 0.0, 1.0])
        dir_x = np.cross(ref, dir_z)
        dir_x /= np.linalg.norm(dir_x)
        dir_y = np.cross(dir_z, dir_x)
        
        prof = model.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=float(radius))
        pos_pt = model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0))
        pos_axis = model.create_entity("IfcAxis2Placement3D", Location=pos_pt)
        ext_dir = model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
        solid = model.create_entity("IfcExtrudedAreaSolid", SweptArea=prof, Position=pos_axis, ExtrudedDirection=ext_dir, Depth=float(length))
        rep = model.create_entity("IfcShapeRepresentation", ContextOfItems=body, RepresentationIdentifier="Body", RepresentationType="SweptSolid", Items=[solid])
        
        pipe = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcPipeSegment", predefined_type="RIGIDSEGMENT", name=name)
        if object_type:
            pipe.ObjectType = object_type
        pipe.Representation = model.create_entity("IfcProductDefinitionShape", Representations=[rep])
        
        mat = np.eye(4)
        mat[:3, 0] = dir_x
        mat[:3, 1] = dir_y
        mat[:3, 2] = dir_z
        mat[:3, 3] = p1 / 1000.0
        
        ifcopenshell.api.run("geometry.edit_object_placement", model, product=pipe, matrix=mat)
        ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[pipe])
        return pipe

    print("Building Room background...")
    # Access floor slab: 35 mm panel, top at 0, bottom at -35
    floor = add_box_product("IfcSlab", "FLOOR", "AccessFloor", "FloorPanel", 27000, 21000, 35, 13500, 10500, -17.5)
    add_pset(floor, "Pset_DCM_Construction", {"PanelThickness": 35.0, "TileSize": 600.0})

    # Structural Columns: 6 columns 500x500 from 0 to +3600 (clear height 3600, center at 1800)
    col_coords = [
        (8400, 8400), (16800, 8400), (25200, 8400),
        (8400, 16800), (16800, 16800), (25200, 16800)
    ]
    for idx, (cx, cy) in enumerate(col_coords):
        col = add_box_product("IfcColumn", "COLUMN", f"COL-{idx+1:02d}", "StructuralColumn", 500, 500, 3600, cx, cy, 1800)
        add_pset(col, "Pset_DCM_Structure", {"Section": "500x500", "ClearHeight": 3600.0})

    print("Building Cabinets and In-Row CRAHs...")
    bay_sequences = {
        'A': ("4C1 · CU · 3C1 · N1 · 3C1 · CU · CA · 6C1 · SP · CU · 5C1", 3000, "SOUTH", "AJ05"),
        'B': ("4C1 · CU · 5C1 · 2N1 · CU · CA · 7C1 · SP · CU · 5C1", 6000, "NORTH", "AK10"),
        'C': ("3C1 · CU · 6C1 · 2-600 · CU · CA · N1 · 4C1 · CU · SP · C1 · 2-600 · 3C1", 8400, "SOUTH", "AJ14"),
        'D': ("4C1 · CU · 3C1 · 2N1 · 2C1 · CU · CA · 7C1 · SP · CU · 5C1", 11400, "NORTH", "AK19"),
        'E': ("4C1 · CU · 5C1 · N1 · C1 · CU · CA · 6C1 · SP · CU · 5C1", 13800, "SOUTH", "AJ23"),
        'F': ("4C1 · CU · 5C1 · 2-600 · CU · CA · 2N1 · 5C1 · SP · -600 · CU · 4C1", 16800, "NORTH", "AK28")
    }
    widths = {'C1': 600, 'N1': 800, 'CU': 600, 'SP': 600, '-600': 600, '2-600': 1200}
    
    def expand_tokens(seq):
        tokens = [t.strip() for t in seq.split('·')]
        expanded = []
        for t in tokens:
            if t == 'CA':
                expanded.append('CA')
            elif t.startswith('2-') or t.startswith('-'):
                expanded.append(t)
            elif t[0].isdigit():
                count = int(t[0])
                item = t[1:]
                for _ in range(count):
                    expanded.append(item)
            else:
                expanded.append(t)
        return expanded

    x_ca_east = 11400
    all_racks = []
    in_row_crahs = []

    for r_name, (seq, y_c, facing, pdu_tile) in bay_sequences.items():
        exp = expand_tokens(seq)
        ca_idx = exp.index('CA')
        pre_ca = exp[:ca_idx]
        post_ca = exp[ca_idx+1:]
        
        rot_deg = 180 if facing == "NORTH" else 0
        rack_num = 1
        crah_num = 1
        
        # Pre-CA
        cur_x = 1800
        for item in pre_ca:
            w = widths[item]
            item_xc = cur_x + w / 2.0
            if item in ('C1', 'N1'):
                tag = f"RACK-{r_name}{rack_num:02d}"
                rack = add_box_product("IfcFurniture", "USERDEFINED", tag, "Rack", w, 1200, 2000, item_xc, y_c, 1000, rot_deg)
                add_pset(rack, "Pset_DCM_Rack", {
                    "Tag": tag, "Type": item, "Row": r_name, "Facing": facing,
                    "Width": float(w), "Depth": 1200.0, "Height": 2000.0, "RU": 42,
                    "PowerKW": 8.0, "WeightKg": 1363.0
                })
                add_pset(rack, "Pset_DCM_Cabinet", {"Tag": tag, "Type": item, "Facing": facing})
                all_racks.append(rack)
                rack_num += 1
            elif item == 'CU':
                tag = f"CRAH-{r_name}{crah_num:02d}"
                crah = add_box_product("IfcUnitaryEquipment", "USERDEFINED", tag, "CRAH", w, 1200, 2000, item_xc, y_c, 1000, rot_deg)
                add_pset(crah, "Pset_DCM_CRAH", {
                    "Tag": tag, "Row": r_name, "Facing": facing, "CapacityKW": 50.0,
                    "AirflowM3h": 9000.0, "Service": "CHILLED WATER, DN50"
                })
                in_row_crahs.append((tag, item_xc, y_c))
                crah_num += 1
            cur_x += w
            
        # Post-CA
        cur_x = x_ca_east
        for item in post_ca:
            w = widths[item]
            item_xc = cur_x + w / 2.0
            if item in ('C1', 'N1'):
                tag = f"RACK-{r_name}{rack_num:02d}"
                rack = add_box_product("IfcFurniture", "USERDEFINED", tag, "Rack", w, 1200, 2000, item_xc, y_c, 1000, rot_deg)
                add_pset(rack, "Pset_DCM_Rack", {
                    "Tag": tag, "Type": item, "Row": r_name, "Facing": facing,
                    "Width": float(w), "Depth": 1200.0, "Height": 2000.0, "RU": 42,
                    "PowerKW": 8.0, "WeightKg": 1363.0
                })
                add_pset(rack, "Pset_DCM_Cabinet", {"Tag": tag, "Type": item, "Facing": facing})
                all_racks.append(rack)
                rack_num += 1
            elif item == 'CU':
                tag = f"CRAH-{r_name}{crah_num:02d}"
                crah = add_box_product("IfcUnitaryEquipment", "USERDEFINED", tag, "CRAH", w, 1200, 2000, item_xc, y_c, 1000, rot_deg)
                add_pset(crah, "Pset_DCM_CRAH", {
                    "Tag": tag, "Row": r_name, "Facing": facing, "CapacityKW": 50.0,
                    "AirflowM3h": 9000.0, "Service": "CHILLED WATER, DN50"
                })
                in_row_crahs.append((tag, item_xc, y_c))
                crah_num += 1
            cur_x += w

    print(f"Created {len(all_racks)} racks, {len(in_row_crahs)} in-row CRAHs")

    # Perimeter CRAHs: 4 units along South wall (Y in [0, 900], depth 900, width 1200, height 2000)
    perim_crahs = [
        ("CRAH-01", 600, 0),
        ("CRAH-02", 9000, 0),
        ("CRAH-03", 16800, 0),
        ("CRAH-04", 25200, 0)
    ]
    for tag, sw_x, sw_y in perim_crahs:
        xc = sw_x + 1200 / 2.0
        yc = sw_y + 900 / 2.0
        crah = add_box_product("IfcUnitaryEquipment", "USERDEFINED", tag, "CRAH", 1200, 900, 2000, xc, yc, 1000, 180)
        add_pset(crah, "Pset_DCM_CRAH", {
            "Tag": tag, "Type": "PERIMETER", "CapacityKW": 100.0,
            "AirflowM3h": 20000.0, "Service": "CHILLED WATER, DN100"
        })

    # PDUs: 6 units (762 x 813 x 1959 mm)
    pdu_data = [
        ("PDU-01", "A", 21000, 2400, "SOUTH"),
        ("PDU-02", "B", 21600, 5787, "NORTH"),
        ("PDU-03", "C", 21000, 7800, "SOUTH"),
        ("PDU-04", "D", 21600, 11187, "NORTH"),
        ("PDU-05", "E", 21000, 13200, "SOUTH"),
        ("PDU-06", "F", 21600, 16587, "NORTH")
    ]
    for tag, row_served, sw_x, sw_y, facing in pdu_data:
        xc = sw_x + 762 / 2.0
        yc = sw_y + 813 / 2.0
        rot = 180 if facing == "NORTH" else 0
        pdu = add_box_product("IfcElectricDistributionBoard", "DISTRIBUTIONBOARD", tag, "PDU", 762, 813, 1959, xc, yc, 1959 / 2.0, rot)
        add_pset(pdu, "Pset_DCM_PDU", {
            "Tag": tag, "ServesRow": row_served, "Facing": facing,
            "RatingKVA": 225.0, "Height": 1959.0
        })

    # Containment Roofs:
    for name, yc_cac, w_end in [("CAC-BC", 7200, 10000), ("CAC-DE", 12600, 10000)]:
        dx_w = w_end - 1800
        xc_w = 1800 + dx_w / 2.0
        roof_w = add_box_product("IfcCovering", "ROOFING", f"{name}-Roof-West", "ContainmentRoof", dx_w, 1400, 55.5, xc_w, yc_cac, 2027.75)
        add_pset(roof_w, "Pset_DCM_Containment", {"System": name, "Width": 1400.0, "Thickness": 55.5})
        
        dx_e = 19200 - 11400
        xc_e = 11400 + dx_e / 2.0
        roof_e = add_box_product("IfcCovering", "ROOFING", f"{name}-Roof-East", "ContainmentRoof", dx_e, 1400, 55.5, xc_e, yc_cac, 2027.75)
        add_pset(roof_e, "Pset_DCM_Containment", {"System": name, "Width": 1400.0, "Thickness": 55.5})

    print("Building Sprinklers...")
    xs_ceil = [1500 + 3000 * i for i in range(9)]
    ys_ceil = [1500 + 3000 * j for j in range(7)]
    head_idx = 1
    for yc in ys_ceil:
        for xc in xs_ceil:
            sp = add_box_product("IfcFireSuppressionTerminal", "SPRINKLER", f"SPRINKLER-C{head_idx:02d}", "SprinklerHead", 50, 50, 50, xc, yc, 3574.6)
            add_pset(sp, "Pset_DCM_FireProtection", {"Type": "CEILING_PENDENT", "DeflectorElevation": 3574.6})
            head_idx += 1

    aisle_xs = [2400, 4800, 7200, 9600, 12000, 14400, 16800, 19200]
    head_a_idx = 1
    for yc in [7200, 12600]:
        for xc in aisle_xs:
            sp = add_box_product("IfcFireSuppressionTerminal", "SPRINKLER", f"SPRINKLER-A{head_a_idx:02d}", "InAisleSprinkler", 50, 50, 50, xc, yc, 1890.0)
            add_pset(sp, "Pset_DCM_FireProtection", {"Type": "IN_AISLE_PENDENT", "DeflectorElevation": 1890.0})
            head_a_idx += 1

    print("Building MEP Overhead & Under-floor Routes...")
    row_ys = [3000, 6000, 8400, 11400, 13800, 16800]
    
    # -------------------------------------------------------------
    # 1. POWER BUSWAY (Overhead, Z = 2700 mm)
    # -------------------------------------------------------------
    bw_w, bw_h = 128, 147
    bw_z = 2700.0
    
    bw_in = add_box_product("IfcCableCarrierSegment", "USERDEFINED", "BW-ENTRY", "Busway", 1200 - bw_w/2.0, bw_w, bw_h, (1200 - bw_w/2.0)/2.0, 9900, bw_z)
    add_pset(bw_in, "Pset_DCM_Electrical", {"System": "Busway", "Rating": "225A", "Elevation": bw_z})
    
    bw_trunk = add_box_product("IfcCableCarrierSegment", "USERDEFINED", "BW-TRUNK", "Busway", bw_w, 17000 - 2800, bw_h, 1200, (2800 + 17000)/2.0, bw_z)
    add_pset(bw_trunk, "Pset_DCM_Electrical", {"System": "Busway", "Elevation": bw_z})
    
    for r_idx, y_base in enumerate(row_ys):
        y_branch = y_base - 380 if y_base in (8400, 16800) else y_base - 250
        x_start = 1200 + bw_w / 2.0
        x_end = 19200
        dx_b = x_end - x_start
        xc_b = x_start + dx_b / 2.0
        bw_b = add_box_product("IfcCableCarrierSegment", "USERDEFINED", f"BW-ROW-{chr(65+r_idx)}", "Busway", dx_b, bw_w, bw_h, xc_b, y_branch, bw_z)
        add_pset(bw_b, "Pset_DCM_Electrical", {"System": "Busway", "Row": chr(65+r_idx), "Elevation": bw_z})

    # -------------------------------------------------------------
    # 2. TELECOM CABLE TRAY (Overhead, Z = 2950 mm)
    # -------------------------------------------------------------
    ct_w, ct_h = 683, 127
    ct_z = 2950.0
    
    ct_in = add_box_product("IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CT-ENTRY", "CableTray", 500 - ct_w/2.0, ct_w, ct_h, (500 - ct_w/2.0)/2.0, 9900, ct_z)
    add_pset(ct_in, "Pset_DCM_Telecom", {"System": "CableTray", "Elevation": ct_z})
    
    ct_trunk = add_box_product("IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CT-TRUNK", "CableTray", ct_w, 17800 - 2800, ct_h, 500, (2800 + 17800)/2.0, ct_z)
    add_pset(ct_trunk, "Pset_DCM_Telecom", {"System": "CableTray", "Elevation": ct_z})
    
    for r_idx, y_base in enumerate(row_ys):
        # Column clear: for Row C (8400) and Row F (16800), column Y extent is [8150, 8650] and [16550, 17050]
        # Tray at y_base + 650 places tray bottom at 8400 + 650 - 341.5 = 8708.5 > 8650 (clear by 58.5 mm!)
        y_branch = y_base + 650 if y_base in (8400, 16800) else y_base + 300
        x_start = 500 + ct_w / 2.0
        x_end = 19200
        dx_b = x_end - x_start
        xc_b = x_start + dx_b / 2.0
        ct_b = add_box_product("IfcCableCarrierSegment", "CABLETRAYSEGMENT", f"CT-ROW-{chr(65+r_idx)}", "CableTray", dx_b, ct_w, ct_h, xc_b, y_branch, ct_z)
        add_pset(ct_b, "Pset_DCM_Telecom", {"System": "CableTray", "Row": chr(65+r_idx), "Elevation": ct_z})

    # -------------------------------------------------------------
    # 3. CHILLED WATER PIPE (Under-floor plenum)
    # Two tiers: Supply at Z = -400 mm, Return at Z = -650 mm
    # -------------------------------------------------------------
    R = 84.15
    zs = -400.0
    zr = -650.0
    
    # Supply Entry & Trunk (X = 1350, Y from 300 to 17200, Z = -400)
    add_pipe_segment("CHW-S-ENTRY", (0, 9800, zs), (1350 - R, 9800, zs), R)
    add_pipe_segment("CHW-S-TRUNK", (1350, 300 + R, zs), (1350, 17200, zs), R)
    add_pipe_segment("CHW-S-PERIM", (600, 300, zs), (25800, 300, zs), R)
    
    # Return Entry & Trunk (X = 1600, Y from 550 to 17200, Z = -650)
    add_pipe_segment("CHW-R-ENTRY", (0, 10000, zr), (1600 - R, 10000, zr), R)
    add_pipe_segment("CHW-R-TRUNK", (1600, 550 + R, zr), (1600, 17200, zr), R)
    add_pipe_segment("CHW-R-PERIM", (600, 550, zr), (25800, 550, zr), R)
    
    for r_idx, y_base in enumerate(row_ys):
        ys_b = y_base - 400 if y_base in (8400, 16800) else y_base - 150
        yr_b = y_base + 400 if y_base in (8400, 16800) else y_base + 150
        add_pipe_segment(f"CHW-S-ROW-{chr(65+r_idx)}", (1350 + R, ys_b, zs), (19200, ys_b, zs), R)
        add_pipe_segment(f"CHW-R-ROW-{chr(65+r_idx)}", (1600 + R, yr_b, zr), (19200, yr_b, zr), R)

    print("Writing model to file...")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    model.write(out_path)
    print(f"Model saved successfully to {out_path}")
    return model

if __name__ == "__main__":
    out_file = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    build_model(out_file)
