"""Update an already-built scene after correcting device-end connector styles."""
from pathlib import Path
import json
import bpy

HERE = Path(__file__).resolve().parent
path = HERE / 'esp32s3_complete_assembly.blend'
bpy.ops.wm.open_mainfile(filepath=str(path))
prefixes = ('J6_K1_Control_', 'J1_DC_Input_', 'J8_K2_Contacts_', 'J9_Motor24_')
removed = []
for ob in list(bpy.data.objects):
    if ob.name.startswith(prefixes) and ob.name.endswith(('_device_plug', '_device_contact')):
        removed.append(ob.name)
        bpy.data.objects.remove(ob, do_unlink=True)
if removed:
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
manifest = HERE / 'scene_manifest.json'
data = json.loads(manifest.read_text())
data['object_count'] = len(bpy.data.objects)
data['terminal_connections'] = 'Bare wire appearance at D50B, K1 inputs, K2 contacts and motor solder lugs; Dupont plugs at carrier headers'
manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
print('TERMINAL_END_CORRECTION', len(removed), removed)
