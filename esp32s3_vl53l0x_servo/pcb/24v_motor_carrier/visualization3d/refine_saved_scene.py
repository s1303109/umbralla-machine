"""Refine studio lighting without rebuilding the source-derived assembly."""
from pathlib import Path
import sys
import bpy
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from build_scene import BLEND,render
bpy.ops.wm.open_mainfile(filepath=str(BLEND))
for name,energy in [('Key_Softbox',680000),('Fill_Softbox',440000),('Rim_Softbox',680000)]:
    bpy.data.objects[name].data.energy=energy
for name in ['Diagram_Navy','Diagram_Grey']:
    m=bpy.data.materials[name]
    emission=m.node_tree.nodes.new('ShaderNodeEmission')
    emission.inputs['Color'].default_value=m.diffuse_color
    emission.inputs['Strength'].default_value=.65
    m.node_tree.links.new(emission.outputs[0],m.node_tree.nodes.get('Material Output').inputs['Surface'])
bpy.ops.wm.save_as_mainfile(filepath=str(BLEND),compress=True)
render('overall','preview')
