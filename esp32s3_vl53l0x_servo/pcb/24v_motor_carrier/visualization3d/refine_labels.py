from pathlib import Path
import sys
import bpy
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from build_scene import BLEND,render,fit_camera
bpy.ops.wm.open_mainfile(filepath=str(BLEND))
for name in ['20_System_Labels','21_Board_Callouts']:
    for ob in bpy.data.collections[name].objects:
        if ob.type=='FONT' and not ob.data.get('diagram_font_scale'):
            ob.data.size*=2.8
            ob.data['diagram_font_scale']=2.8
bpy.context.scene.view_settings.exposure=.65
bpy.context.scene.view_settings.look='AgX - Medium High Contrast'
fit_camera(bpy.context.scene)
bpy.ops.wm.save_as_mainfile(filepath=str(BLEND),compress=True)
render('overall','preview')
