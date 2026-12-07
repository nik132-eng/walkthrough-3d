"""One material table for the whole house. The same table drives Blender (renders, bake)
and is written to materials.json for the three.js viewer.

keys: c = colour (hex), t = texture name (blender/out/tex), s = metres per texture tile,
r = roughness, m = metallic, e = emission strength, swap = style-swap group in the viewer,
a = alpha (glass)."""
import pathlib

import bpy

TEX = pathlib.Path(__file__).resolve().parent / "out" / "tex"          # shared by every house (lib.TEX)

WHITE, GREIGE, CHAR, TERRA = "#F1EADF", "#B8AA98", "#38373A", "#B9603A"
OAK, WALNUT, BRASS = "#C49A63", "#6A4A33", "#B58E55"

MATS = {
    # shell
    "wall": dict(c=WHITE, t="plaster_g", s=2.0, r=0.9, swap="wall"),
    "wall_feature": dict(c="#CFC3B2", t="plaster_g", s=2.0, r=0.9),
    "ceiling": dict(c="#F6F3EE", r=0.95),
    "ext_wall": dict(c="#E9E6E0", t="plaster_g", s=2.0, r=0.95),
    "ext_accent": dict(c="#FFFFFF", t="rubble", s=1.1, r=0.95),
    "ext_wood": dict(c="#AE6234", t="grain_g", s=0.5, r=0.6),
    "ext_warm": dict(c="#E3D8C6", t="plaster_g", s=2.0, r=0.95),
    "ext_dado": dict(c="#8A857C", t="tile_wet", s=0.6, r=0.7),
    "floor_main": dict(c="#FFFFFF", t="tile_beige", s=0.6, r=0.28, swap="floor"),
    "floor_bed": dict(c="#FFFFFF", t="wood_oak", s=1.0, r=0.45),
    "floor_wet": dict(c="#C4BDB1", t="tile_wet", s=0.6, r=0.6),
    "floor_pooja": dict(c="#D8CFC0", t="marble", s=1.2, r=0.2),
    "floor_out": dict(c="#FFFFFF", t="paver", s=0.8, r=0.8),
    "tile_wall": dict(c="#FFFFFF", t="tile_wall", s=0.6, r=0.2),
    "backsplash": dict(c="#C98B68", t="tile_wall", s=0.3, r=0.2),
    "tile_feature": dict(c="#A89C8C", t="tile_wall", s=0.6, r=0.25),
    "stone_sill": dict(c="#FFFFFF", t="granite", s=0.5, r=0.3),
    "roof": dict(c="#BEB9B0", r=0.9),
    # basement
    "bsmt_wall": dict(c="#D9D5CC", t="plaster_g", s=2.0, r=0.9),
    "bsmt_floor": dict(c="#A8A6A0", t="plaster_g", s=1.2, r=0.5),
    "tank_cover": dict(c="#BDBAB2", t="plaster_g", s=0.8, r=0.45),
    "paint_white": dict(c="#EDEDE8", r=0.7),
    "paint_yellow": dict(c="#D9B73A", r=0.7),
    "board_grey": dict(c="#C5C7C4", r=0.4, m=0.3),
    "car_paint": dict(c="#C4C9CF", r=0.25, m=0.6),
    "tyre": dict(c="#1B1B1D", r=0.9),
    "car_glass": dict(c="#5E7282", r=0.06, m=0.2),
    "step_black": dict(c="#2B2B2E", r=0.35),
    "glass_blue": dict(c="#9CC7E8", r=0.1),
    # site
    "ground": dict(c="#B7BBC0", t="paver", s=1.2, r=0.9),
    "grass": dict(c="#FFFFFF", t="grass", s=1.5, r=1.0),
    "step_stone": dict(c="#B7A58E", t="paver", s=0.5, r=0.7),
    # woods / metals
    "oak": dict(c=OAK, t="grain_g", s=0.9, r=0.5, swap="wood"),
    "walnut": dict(c=WALNUT, t="grain_g", s=0.9, r=0.45),
    "door_wood": dict(c="#5C3F2B", t="grain_g", s=0.9, r=0.4),
    "brass": dict(c=BRASS, r=0.32, m=1.0),
    "metal_dark": dict(c="#2B2B2D", r=0.45, m=0.8),
    "steel": dict(c="#BFC2C4", r=0.3, m=1.0),
    # soft goods
    "fabric": dict(c=GREIGE, t="weave_g", s=0.25, r=0.95, swap="fabric"),
    "fabric_dark": dict(c="#4A4849", t="weave_g", s=0.25, r=0.95),
    "fabric_accent": dict(c=TERRA, t="weave_g", s=0.25, r=0.95, swap="accent"),
    "linen": dict(c="#EDE6DA", t="weave_g", s=0.25, r=0.95),
    "bedding": dict(c="#F4F0EA", t="weave_g", s=0.3, r=0.95),
    "rug": dict(c="#A99C8B", t="weave_g", s=0.12, r=1.0),
    "rug_dark": dict(c="#5A5553", t="weave_g", s=0.12, r=1.0),
    "rug_accent": dict(c="#A9573A", t="weave_g", s=0.12, r=1.0, swap="accent"),
    "curtain": dict(c="#E8E0D2", t="weave_g", s=0.2, r=1.0),
    # hard finishes
    "cab_lower": dict(c="#6F6A60", r=0.5),
    "cab_white": dict(c="#EFEBE4", r=0.45),
    "granite": dict(c="#FFFFFF", t="granite", s=0.5, r=0.18),
    "marble": dict(c="#FFFFFF", t="marble", s=1.2, r=0.15),
    "ceramic": dict(c="#F7F6F3", r=0.12),
    "charcoal": dict(c=CHAR, r=0.6),
    "terracotta": dict(c="#B5613F", r=0.8),
    "leaf": dict(c="#3F8A3C", r=0.6),
    "leaf_dark": dict(c="#27672D", r=0.6),
    "leaf_light": dict(c="#63A53F", r=0.6),
    "leaf_rust": dict(c="#B2672F", r=0.6),
    "bark": dict(c="#5B4636", r=0.9),
    "palm_trunk": dict(c="#8E7C66", r=0.9),
    "frond": dict(c="#3E7B34", r=0.55),
    "asphalt": dict(c="#2D2D30", t="plaster_g", s=1.5, r=0.9),
    "kerb": dict(c="#D2D0CA", r=0.8),
    "petal": dict(c="#F6F4EE", r=0.7),
    "soil": dict(c="#3B2E25", r=1.0),
    "screen": dict(c="#0B0B0D", r=0.08),
    "mirror": dict(c="#DADFE0", r=0.03, m=1.0),
    "art": dict(c="#FFFFFF", t="art", s=1.0, r=0.8),
    "plastic_blue": dict(c="#5E86A8", r=0.4),
    "idol": dict(c="#C9A24F", r=0.3, m=1.0),
    "saffron": dict(c="#D98A2B", t="weave_g", s=0.2, r=0.95),
    # special
    "glass": dict(c="#CFE3E6", r=0.05, a=0.18),
    "emit_warm": dict(c="#FFE2B0", e=6.0),
    "emit_soft": dict(c="#FFEFD6", e=2.0),
    "emit_dim": dict(c="#FFD9A0", e=0.9),
    "emit_flame": dict(c="#FFB347", e=10.0),
}


def hex_lin(h):
    h = h.lstrip('#')
    v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in v]


def build_materials():
    out = {}
    for name, d in MATS.items():
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        rgb = hex_lin(d["c"])
        b.inputs["Roughness"].default_value = d.get("r", 0.5)
        b.inputs["Metallic"].default_value = d.get("m", 0.0)
        if d.get("t"):
            uvn = nt.nodes.new("ShaderNodeUVMap")
            uvn.uv_map = "uv0"
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.name = "ALBEDO"
            tex.image = bpy.data.images.load(str(TEX / f"{d['t']}.png"), check_existing=True)
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = 'RGBA'
            mix.blend_type = 'MULTIPLY'
            mix.inputs[0].default_value = 1.0
            nt.links.new(uvn.outputs[0], tex.inputs[0])
            nt.links.new(tex.outputs[0], mix.inputs[6])
            mix.inputs[7].default_value = (*rgb, 1)
            nt.links.new(mix.outputs[2], b.inputs["Base Color"])
        else:
            b.inputs["Base Color"].default_value = (*rgb, 1)
        if d.get("e"):
            b.inputs["Emission Color"].default_value = (*rgb, 1)
            b.inputs["Emission Strength"].default_value = d["e"]
        if d.get("a"):
            b.inputs["Alpha"].default_value = d["a"]
        bake = nt.nodes.new("ShaderNodeTexImage")
        bake.name = "BAKE"
        bake.location = (-600, -400)
        out[name] = m
    return out


TEX_SCALE = {k: v.get("s", 1.0) for k, v in MATS.items()}
