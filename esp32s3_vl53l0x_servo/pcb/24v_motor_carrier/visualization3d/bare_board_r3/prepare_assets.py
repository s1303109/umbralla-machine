"""Prepare exact R3 native PCB geometry and copper relief maps for Blender.

Reads the released PCB/VRML only. Does not generate or modify manufacturing data.
Run with a Python environment containing Pillow.
"""
from pathlib import Path
import hashlib
import json
import math
import re
import sys

HERE = Path(__file__).resolve().parent
PCB = HERE.parents[1]
FAB = PCB / 'fabrication/prototype_r3_2026-10-31_final'
GEOMETRY = PCB / 'reports/expansion_r3_2026-10-31/mechanical/geometry_snapshot.json'
WRL = HERE / 'source/r3_native_board.wrl'
ORIGIN_MM = (132.394, 94.135)
WIDTH_MM, HEIGHT_MM = 91.44, 76.20
EXPECTED_PCB_SHA = 'c90cee3a39f52ff74dbb1e4b639ddb88e017eac410baf414c19773d6ffb56079'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_meshes():
    source = WRL.read_text()
    scales = re.findall(r'\bscale\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)', source)
    assert scales[0] == ('2.54', '2.54', '2.54')
    assert all(x == ('1', '1', '1') for x in scales[1:])
    assert 'Inline' not in source, 'Native export must contain only the PCB.'
    matches = list(re.finditer(r'DEF (SHAPE_\d+) Shape \{', source))
    result = {}
    number = r'-?\d+(?:\.\d+)?(?:e[+-]?\d+)?'
    for i, match in enumerate(matches):
        block = source[match.end():matches[i+1].start() if i+1 < len(matches) else len(source)]
        raw = re.search(r'\bpoint\s*\[([^]]+)\]', block, re.S).group(1)
        values = list(map(float, re.findall(number, raw)))
        verts = [tuple(v * 2.54 for v in values[j:j+3]) for j in range(0, len(values), 3)]
        raw_index = re.search(r'\bcoordIndex\s*\[([^]]+)\]', block, re.S).group(1)
        faces, face = [], []
        for value in map(int, re.findall(r'-?\d+', raw_index)):
            if value == -1:
                if len(face) >= 3:
                    faces.append(tuple(face))
                face = []
            else:
                face.append(value)
        assert not face
        result[match.group(1)] = {'verts_mm': verts, 'faces': faces}
    assert len(result) == 7
    return result


def main():
    from PIL import Image, ImageDraw

    assert sha(PCB / 'esp32s3_24v_carrier.kicad_pcb') == EXPECTED_PCB_SHA
    assert sha(FAB / 'source_snapshot/esp32s3_24v_carrier.kicad_pcb') == EXPECTED_PCB_SHA
    geometry = json.loads(GEOMETRY.read_text())
    assert geometry['sha256'] == EXPECTED_PCB_SHA
    assert geometry['outline_dimensions_mm'] == [WIDTH_MM, HEIGHT_MM]
    sys.path.insert(0, str(PCB / 'scripts'))
    from sexpr import parse, child, children
    board = parse((FAB / 'source_snapshot/esp32s3_24v_carrier.kicad_pcb').read_text())
    holes = []
    for component in geometry['components']:
        for pad in component['pads']:
            drill = pad.get('drill_mm', [])
            if not drill or not drill[0]:
                continue
            assert len(set(drill)) == 1, 'This renderer expects round drill holes.'
            x, y = pad['position_mm']
            holes.append({'reference': component['ref'], 'pin': pad['pin'],
                          'center_mm': [x-ORIGIN_MM[0], ORIGIN_MM[1]-y],
                          'diameter_mm': drill[0], 'kind': pad['kind'],
                          'plated': pad['kind'] == 'thru_hole'})
    vias = []
    for via in children(board, 'via'):
        x, y = map(float, child(via, 'at')[1:3])
        diameter = float(child(via, 'drill')[1])
        item = {'center_mm': [x-ORIGIN_MM[0], ORIGIN_MM[1]-y],
                'diameter_mm': diameter, 'plated': True, 'kind': 'via'}
        holes.append(item)
        vias.append(item)
    assert len(holes) == 182 and len(vias) == 57
    assert sum(h['plated'] for h in holes) == 179
    meshes = read_meshes()
    textures = HERE / 'textures'
    textures.mkdir(exist_ok=True)
    # High-resolution height map derived directly from native copper triangles.
    # White = copper under the conformal mask, black = unplated laminate.
    resolution = (6400, round(6400 * HEIGHT_MM / WIDTH_MM))
    for side, key in [('front', 'SHAPE_3'), ('back', 'SHAPE_5')]:
        im = Image.new('L', resolution, 0)
        draw = ImageDraw.Draw(im)
        mesh = meshes[key]
        def pixel(p):
            return ((p[0]/WIDTH_MM + .5)*(resolution[0]-1),
                    (.5-p[1]/HEIGHT_MM)*(resolution[1]-1))
        verts = [pixel(p) for p in mesh['verts_mm']]
        for face in mesh['faces']:
            draw.polygon([verts[j] for j in face], fill=255)
        im.save(textures / f'{side}_copper_relief.png', optimize=True)
    meta = {
        'source_pcb_sha256': EXPECTED_PCB_SHA,
        'source_archive_sha256': sha(FAB / 'ESP32S3_CARRIER_PROTOTYPE_FAB.zip'),
        'native_vrml_sha256': sha(WRL), 'geometry_snapshot_sha256': sha(GEOMETRY),
        'board_mm': [WIDTH_MM, HEIGHT_MM, 1.6], 'origin_mm': ORIGIN_MM,
        'holes': holes, 'vias': vias,
        'hole_counts': {'component_PTH': 122, 'via_PTH': 57, 'NPTH': 3, 'total': 182},
        'texture_resolution': resolution,
        'meshes': {k: {'vertices': len(v['verts_mm']), 'faces': len(v['faces'])}
                   for k, v in meshes.items()},
        'appearance': {'soldermask': 'green', 'silkscreen': 'white',
                       'finish': 'silver lead-free HASL, visual approximation',
                       'via_treatment': 'tented both sides; visual membrane, not filled holes'},
        'assumptions': ['Material color, solder finish microtexture and lighting are visual approximations.',
                        'No factory-added traceability marks are invented.',
                        'Bare board only: no mounted components, sockets, headers, solder joints or external equipment.'],
        'texture_sha256': {str(p.relative_to(HERE)): sha(p) for p in textures.glob('*.png')},
    }
    (HERE / 'model_input.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({k: meta[k] for k in ['source_pcb_sha256', 'hole_counts', 'meshes']}, indent=2))


if __name__ == '__main__':
    main()
