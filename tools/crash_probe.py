import bpy, sys
sys.path.insert(0,'blender')
from lib import OUT
keep = sys.argv[1].split(',')
bpy.ops.wm.open_mainfile(filepath=str(OUT/"scene.blend"))
s=bpy.context.scene
for o in list(bpy.data.objects):
    if o.name not in keep: bpy.data.objects.remove(o, do_unlink=True)
s.render.engine='CYCLES'; s.cycles.samples=2; s.cycles.use_denoising=False
s.render.resolution_x, s.render.resolution_y = 120,80
cam=bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); s.collection.objects.link(cam); s.camera=cam
cam.location=(5,-5,1.5)
s.render.filepath="renders/tmp/probe.png"
bpy.ops.render.render(write_still=True)
print("OK")
