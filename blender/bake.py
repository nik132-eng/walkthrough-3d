"""Lightmap pipeline.

  python blender/bake.py unwrap            # lightmap UVs for every baked group, then export house.glb
  python blender/bake.py bake day          # Cycles bake of direct + indirect light (no surface colour)
  python blender/bake.py bake evening

The bake stores light only, so the browser multiplies it with the surface colour and can
swap floor, wall and fabric finishes instantly. Lightmaps are written as 8-bit sRGB PNG
holding light / RANGE; RANGE per mode goes to lightmaps.json.
"""
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy  # noqa: E402
import numpy as np  # noqa: E402

import denoise  # noqa: E402
import lighting  # noqa: E402
from lib import OUT, require_signoff  # noqa: E402

GROUPS = {"fc": 2048, "walls": 2048, "bsmt": 2048, "furn": 2048, "site": 2048}
EXPORT = ["fc", "walls", "bsmt", "furn", "site", "flora", "land", "emit", "glass"]   # flora and land are not baked
LM = OUT / "lm"


def only(ob):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def unwrap():
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "scene.blend"))
    for name in GROUPS:
        ob = bpy.data.objects[name]
        me = ob.data
        me.uv_layers.active = me.uv_layers["lm"]
        only(ob)
        t = time.time()
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.0, area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
        bpy.ops.uv.select_all(action='SELECT')
        bpy.ops.uv.pack_islands(margin=0.004 if name != "furn" else 0.0012, rotate=True)
        bpy.ops.object.mode_set(mode='OBJECT')
        me.uv_layers["uv0"].active_render = True
        print(f"unwrapped {name} in {time.time() - t:.1f}s")
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "scene.blend"))
    import addon_utils
    addon_utils.enable("io_scene_gltf2")
    for o in bpy.context.view_layer.objects:
        o.select_set(o.name in EXPORT)
    bpy.data.objects["glass"].hide_render = False
    bpy.ops.export_scene.gltf(filepath=str(OUT / "house_raw.glb"), export_format='GLB', use_selection=True,
                              export_image_format='NONE', export_texcoords=True, export_normals=True,
                              export_apply=True, export_yup=True, export_cameras=False, export_lights=False,
                              export_extras=False, export_animations=False, export_vertex_color='ACTIVE')
    print("exported", OUT / "house_raw.glb", (OUT / "house_raw.glb").stat().st_size // 1024, "KB")


def bake(mode, names, samples, gpu=True):
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "scene.blend"))
    scene = bpy.context.scene
    lighting.setup(mode)
    lighting.cycles(samples, gpu=gpu)
    scene.cycles.adaptive_threshold = 0.01
    scene.cycles.sample_clamp_indirect = 6.0
    b = scene.render.bake
    b.use_pass_direct, b.use_pass_indirect, b.use_pass_color = True, True, False
    b.margin = 6
    b.use_clear = True
    b.target = 'IMAGE_TEXTURES'
    # the bake stores diffuse light only; metals have no diffuse, so bake them as non-metal
    for mat in bpy.data.materials:
        if mat.use_nodes and "Principled BSDF" in mat.node_tree.nodes:
            mat.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.0
    LM.mkdir(parents=True, exist_ok=True)
    for name in names:
        ob = bpy.data.objects[name]
        res = GROUPS[name]
        img = bpy.data.images.new(f"lm_{name}", res, res, alpha=False, float_buffer=True)
        me = ob.data
        me.uv_layers.active = me.uv_layers["lm"]
        for mat in me.materials:
            nt = mat.node_tree
            node = nt.nodes["BAKE"]
            node.image = img
            for n in nt.nodes:
                n.select = False
            node.select = True
            nt.nodes.active = node
        only(ob)
        b.margin = 2 if name == "furn" else 6
        t = time.time()
        bpy.ops.object.bake(type='DIFFUSE')
        px = np.empty(res * res * 4, np.float32)
        img.pixels.foreach_get(px)
        np.save(LM / f"{name}_{mode}.npy", px.reshape(res, res, 4)[..., :3])
        print(f"baked {name} {mode} {res}px in {time.time() - t:.0f}s  mean {px.mean():.3f}", flush=True)
        bpy.data.images.remove(img)


def bilateral(a, passes=2, radius=2, sigma_s=1.4, sigma_r=0.22):
    """Edge-keeping smoothing of bake noise: neighbours count only when their brightness is close."""
    for _ in range(passes):
        lum = np.log1p(a.max(axis=2) * 8.0)
        acc = np.zeros_like(a)
        wsum = np.zeros(a.shape[:2], np.float32)
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                sh = np.roll(a, (dy, dx), axis=(0, 1))
                dl = np.roll(lum, (dy, dx), axis=(0, 1)) - lum
                w = np.exp(-(dx * dx + dy * dy) / (2 * sigma_s ** 2) - (dl * dl) / (2 * sigma_r ** 2)).astype(np.float32)
                acc += sh * w[..., None]
                wsum += w
        a = acc / wsum[..., None]
    return a


def encode():
    """float lightmaps -> 8-bit sRGB PNG holding light / RANGE."""
    info = json.loads((OUT / "lightmaps.json").read_text()) if (OUT / "lightmaps.json").exists() else {}
    for mode in ("day", "evening"):
        arrs = {n: np.load(LM / f"{n}_{mode}.npy") for n in GROUPS if (LM / f"{n}_{mode}.npy").exists()}
        if not arrs:
            continue
        lum = np.concatenate([a[::4, ::4].reshape(-1, 3).max(axis=1) for n, a in arrs.items() if n in ("fc", "furn", "bsmt")])
        lum = lum[lum > 1e-4]
        # range follows the interiors; sunlit exterior faces clip, which the tone curve would do anyway
        rng = float(np.clip(np.percentile(lum, 99.5) * 1.15, 1.2, 3.0))
        info[mode] = {"range": round(rng, 3), "maps": {}}
        for n, a in arrs.items():
            try:
                a = denoise.oidn(a, LM / "tmp")
            except Exception as ex:   # fall back to the simple edge-keeping blur
                print("OIDN failed, using bilateral:", ex)
                a = bilateral(a)
            v = np.clip(a / rng, 0, 1)
            res = v.shape[0]
            img = bpy.data.images.new(f"enc_{n}", res, res, alpha=False)
            img.colorspace_settings.name = 'sRGB'
            rgba = np.concatenate([v, np.ones((res, res, 1), np.float32)], axis=2)
            img.pixels.foreach_set(rgba.astype(np.float32).ravel())
            img.filepath_raw = str(LM / f"{n}_{mode}.png")
            img.file_format = 'PNG'
            img.save()
            bpy.data.images.remove(img)
            info[mode]["maps"][n] = f"{n}_{mode}"
        print(mode, "range", rng)
    (OUT / "lightmaps.json").write_text(json.dumps(info, indent=1))


if __name__ == "__main__":
    require_signoff()
    cmd = sys.argv[1]
    if cmd == "unwrap":
        unwrap()
    elif cmd == "bake":
        mode = sys.argv[2]
        samples = 96
        names, gpu = [], True
        for a in sys.argv[3:]:
            if a == "--cpu":   # Metal shader cache can crash in restricted shells
                gpu = False
            elif a.startswith("--samples="):
                samples = int(a.split("=")[1])
            else:
                names.append(a)
        bake(mode, names or list(GROUPS), samples, gpu)
        encode()
    elif cmd == "encode":
        encode()
