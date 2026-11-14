"""Denoise a float lightmap with Blender's OpenImageDenoise compositor node.
Used by bake.py; can be run alone: python blender/denoise.py blender/out/lm/fc_day.npy"""
import pathlib
import sys

import bpy
import numpy as np


def oidn(arr, tmp_dir):
    """arr: (H, W, 3) float32 linear. Returns the denoised array, same shape."""
    h, w, _ = arr.shape
    tmp_dir = pathlib.Path(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    src = bpy.data.images.new("dn_src", w, h, alpha=False, float_buffer=True)
    src.colorspace_settings.name = 'Linear Rec.709'
    rgba = np.concatenate([arr, np.ones((h, w, 1), np.float32)], axis=2).astype(np.float32)
    src.pixels.foreach_set(rgba.ravel())
    src.pack()

    scene = bpy.data.scenes.new("dn")
    tree = bpy.data.node_groups.new("dn_tree", "CompositorNodeTree")
    scene.compositing_node_group = tree
    tree.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    n_img = tree.nodes.new("CompositorNodeImage")
    n_img.image = src
    n_dn = tree.nodes.new("CompositorNodeDenoise")
    n_out = tree.nodes.new("NodeGroupOutput")
    tree.links.new(n_img.outputs[0], n_dn.inputs[0])
    tree.links.new(n_dn.outputs[0], n_out.inputs[0])
    cam = bpy.data.objects.new("dn_cam", bpy.data.cameras.new("dn_cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    r = scene.render
    r.engine = 'BLENDER_WORKBENCH'
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    r.use_compositing = True
    r.image_settings.file_format = 'OPEN_EXR'
    r.image_settings.color_depth = '32'
    r.filepath = str(tmp_dir / "dn_out.exr")
    win = bpy.context.window
    old = win.scene if win else None
    if win:
        win.scene = scene
    bpy.ops.render.render(write_still=True, scene=scene.name)
    if win and old:
        win.scene = old
    res = bpy.data.images.load(r.filepath, check_existing=False)
    res.colorspace_settings.name = 'Linear Rec.709'
    px = np.empty(w * h * 4, np.float32)
    res.pixels.foreach_get(px)
    out = px.reshape(h, w, 4)[..., :3].copy()
    for im in (src, res):
        bpy.data.images.remove(im)
    bpy.data.scenes.remove(scene)
    bpy.data.node_groups.remove(tree)
    return out


if __name__ == "__main__":
    f = pathlib.Path(sys.argv[1])
    a = np.load(f)
    b = oidn(a, f.parent / "tmp")
    print("in mean", float(a.mean()), "out mean", float(b.mean()), "diff", float(np.abs(a - b).mean()))
    np.save(f.with_name(f.stem + "_dn.npy"), b)
