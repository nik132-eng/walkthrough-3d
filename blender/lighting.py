"""Lighting for renders and bakes: sun + sky for day, interior fittings for evening.
The sun direction is chosen by measurement: run `python blender/lighting.py` to ray-test
candidate sun positions through every window and door opening and store the best one."""
import json
import math
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from lib import OUT, PLAN  # noqa: E402

SUN_FILE = OUT / "sun.json"
WARM = (1.0, 0.87, 0.72)
K_SPOT, K_POINT, K_AREA = 16.0, 9.0, 3.0


def sun_vec(az, el):
    """Unit vector pointing to the sun. az = compass degrees clockwise from north, el = elevation."""
    a, e = math.radians(az), math.radians(el)
    return Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))


def room_at(x, y):
    for r in PLAN["rooms"]:
        for q in r["rects"]:
            if q[0] <= x <= q[2] and q[1] <= y <= q[3]:
                return r["id"]
    return None


def sun_study():
    scene = bpy.context.scene
    glass = bpy.data.objects.get("glass")
    if glass:
        glass.hide_viewport = True
    dg = bpy.context.evaluated_depsgraph_get()
    openings = [(w["id"], w["rect"], w["sill"], w["head"]) for w in PLAN["windows"]]
    openings += [(d["id"], d["rect"], 0.05, d["head"]) for d in PLAN["doors"] if d["id"] in ("d_main", "d_wash")]
    samples = []
    for oid, r, z0, z1 in openings:
        horiz = (r[2] - r[0]) > (r[3] - r[1])
        n = Vector((0, 1, 0)) if horiz else Vector((1, 0, 0))
        w = (r[2] - r[0]) if horiz else (r[3] - r[1])
        area = w * (z1 - z0) / 25
        for i in range(5):
            for j in range(5):
                t = (i + 0.5) / 5
                x = r[0] + (r[2] - r[0]) * (t if horiz else 0.5)
                y = r[1] + (r[3] - r[1]) * (0.5 if horiz else t)
                samples.append((oid, Vector((x, -y, z0 + (z1 - z0) * (j + 0.5) / 5)), n, area))
    hb = PLAN["floor_slabs"][0]
    rows = []
    for az in range(75, 286, 15):
        for el in (20, 30, 40, 50, 60):
            s = sun_vec(az, el)
            flux = {}
            for oid, p, n, area in samples:
                hit, *_ = scene.ray_cast(dg, p + s * 0.02, s)
                if hit:
                    continue
                hit, loc, *_ = scene.ray_cast(dg, p - s * 0.02, -s)
                if not hit:
                    continue
                x, y = loc.x, -loc.y
                if not (hb[0] < x < hb[2] and hb[1] < y < hb[3]) or loc.z < -0.01:
                    continue
                rid = room_at(x, y)
                if rid in (None, "verandah", "wash"):
                    continue
                flux[rid] = flux.get(rid, 0.0) + area * abs(s.dot(n))
            score = sum(math.sqrt(v) for v in flux.values())
            rows.append({"az": az, "el": el, "score": round(score, 3), "rooms_lit": len(flux),
                         "flux_m2": {k: round(v, 2) for k, v in sorted(flux.items())}})
    rows.sort(key=lambda r: -r["score"])
    best = rows[0]
    SUN_FILE.write_text(json.dumps({"best": best, "top": rows[:8], "method":
                                    "25 rays per opening; a ray counts when the sun is visible from the opening and the ray "
                                    "lands inside a room; score = sum over rooms of sqrt(sunlit opening area)"}, indent=1))
    if glass:
        glass.hide_viewport = False
    return best, rows


def clear_lights():
    for ob in [o for o in bpy.data.objects if o.type == 'LIGHT']:
        bpy.data.objects.remove(ob, do_unlink=True)


def add_light(name, kind, loc, energy, color=WARM, **kw):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    for k, v in kw.items():
        setattr(ld, k, v)
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    bpy.context.scene.collection.objects.link(ob)
    return ob


def setup(mode="day"):
    """mode: 'day' (sun + sky, fittings dimmed) or 'evening' (dusk sky, fittings on)."""
    scene = bpy.context.scene
    clear_lights()
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    day = mode == "day"
    if day:
        nt = world.node_tree
        if "SKY" not in nt.nodes:     # horizon haze to zenith blue, greenish below the horizon
            tc = nt.nodes.new("ShaderNodeTexCoord")
            sep = nt.nodes.new("ShaderNodeSeparateXYZ")
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.name = "SKY"
            mp = nt.nodes.new("ShaderNodeMapRange")
            mp.inputs[1].default_value, mp.inputs[2].default_value = -1.0, 1.0
            e = ramp.color_ramp.elements
            e[0].position, e[0].color = 0.40, (0.36, 0.42, 0.30, 1)
            e[1].position, e[1].color = 0.50, (0.86, 0.91, 0.98, 1)
            e2 = ramp.color_ramp.elements.new(0.80)
            e2.color = (0.42, 0.62, 0.95, 1)
            nt.links.new(tc.outputs["Generated"], sep.inputs[0])
            nt.links.new(sep.outputs["Z"], mp.inputs[0])
            nt.links.new(mp.outputs[0], ramp.inputs[0])
            nt.links.new(ramp.outputs[0], bg.inputs[0])
            # camera rays see a dimmer sky so windows are not clipped white; light rays keep full strength
            lp = nt.nodes.new("ShaderNodeLightPath")
            bgc = nt.nodes.new("ShaderNodeBackground")
            bgc.inputs[1].default_value = 1.1
            mixs = nt.nodes.new("ShaderNodeMixShader")
            # camera rays get a deeper blue sky with soft clouds (light rays keep the plain ramp, so the lighting is unchanged)
            cam = nt.nodes.new("ShaderNodeValToRGB")
            ce = cam.color_ramp.elements
            ce[0].position, ce[0].color = 0.40, (0.30, 0.36, 0.28, 1)
            ce[1].position, ce[1].color = 0.50, (0.72, 0.85, 0.98, 1)
            c2 = cam.color_ramp.elements.new(0.58); c2.color = (0.25, 0.55, 0.97, 1)
            c3 = cam.color_ramp.elements.new(0.85); c3.color = (0.05, 0.22, 0.85, 1)
            nz = nt.nodes.new("ShaderNodeTexNoise")
            nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value = 3.0, 6.0
            cl = nt.nodes.new("ShaderNodeValToRGB")
            cl.color_ramp.elements[0].position, cl.color_ramp.elements[1].position = 0.55, 0.78
            cm = nt.nodes.new("ShaderNodeMix")
            cm.data_type = 'RGBA'
            cm.inputs[7].default_value = (1.0, 1.0, 1.0, 1)
            nt.links.new(mp.outputs[0], cam.inputs[0])
            nt.links.new(tc.outputs["Generated"], nz.inputs["Vector"])
            nt.links.new(nz.outputs["Fac"], cl.inputs[0])
            nt.links.new(cl.outputs[0], cm.inputs[0])
            nt.links.new(cam.outputs[0], cm.inputs[6])
            nt.links.new(cm.outputs[2], bgc.inputs[0])
            nt.links.new(lp.outputs["Is Camera Ray"], mixs.inputs[0])
            nt.links.new(bg.outputs[0], mixs.inputs[1])
            nt.links.new(bgc.outputs[0], mixs.inputs[2])
            nt.links.new(mixs.outputs[0], nt.nodes["World Output"].inputs[0])
        bg.inputs[1].default_value = 3.2
        best = json.loads(SUN_FILE.read_text())["best"] if SUN_FILE.exists() else {"az": 105, "el": 35}
        s = sun_vec(best["az"], best["el"])
        sun = add_light("sun", 'SUN', (0, 0, 20), 6.5, color=(1.0, 0.95, 0.86), angle=math.radians(1.5))
        sun.rotation_euler = (-s).to_track_quat('-Z', 'Y').to_euler()
    else:
        bg.inputs[0].default_value = (0.10, 0.16, 0.34, 1)
        bg.inputs[1].default_value = 0.10
    f = 0.45 if day else 1.25
    for i, l in enumerate(PLAN["lights"]):
        x, y, z, p = l["x"], -l["y"], l["z"], l["power"] * f
        if l["kind"] == "down":
            add_light(f"L{i}", 'SPOT', (x, y, z - 0.03), p * K_SPOT, spot_size=math.radians(115),
                      spot_blend=0.6, shadow_soft_size=0.05)
        elif l["kind"] == "strip":
            sx, sy = l["size"]
            add_light(f"L{i}", 'AREA', (x, y, z - 0.02), p * K_AREA, shape='RECTANGLE',
                      size=max(sx, 0.03), size_y=max(sy, 0.03))
        else:
            add_light(f"L{i}", 'POINT', (x, y, z), p * K_POINT, shadow_soft_size=0.07)
    # glowing parts are dimmer by day
    for name, e in (("emit_warm", 6.0), ("emit_soft", 2.0), ("emit_flame", 10.0), ("emit_dim", 0.9)):
        m = bpy.data.materials.get(name)
        if m:
            m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = e * (0.6 if day else 1.0)


def cycles(samples=64, gpu=True):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.02
    c.max_bounces = 6
    c.diffuse_bounces = 4
    c.glossy_bounces = 3
    c.sample_clamp_indirect = 8.0
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.use_denoising = True
    if gpu:
        try:
            prefs = bpy.context.preferences.addons['cycles'].preferences
            prefs.compute_device_type = os.environ.get('CYCLES_DEVICE', 'METAL')   # CUDA / OPTIX / HIP on a Linux GPU box
            prefs.get_devices()
            for d in prefs.devices:
                d.use = True
            c.device = 'GPU'
        except Exception as ex:   # fall back to CPU
            print("GPU not available:", ex)
            c.device = 'CPU'


if __name__ == "__main__":
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "scene.blend"))
    best, rows = sun_study()
    print("sun study (top 8):")
    for r in rows[:8]:
        print(r)
    print("chosen:", best)
