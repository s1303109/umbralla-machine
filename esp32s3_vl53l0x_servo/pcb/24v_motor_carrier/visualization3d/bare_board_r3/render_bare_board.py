"""Render the released, unpopulated R3 carrier in Blender Cycles.

Example: blender -b --python render_bare_board.py -- --preview
No CAD/firmware/manufacturing files are edited. One Blender unit is one metre.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys
import time

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare_assets import read_meshes, sha, WIDTH_MM, HEIGHT_MM, PCB, EXPECTED_PCB_SHA

Z_SCALE = 1.6 / 1.625  # Native mask-to-mask stack -> nominal finished thickness.


def mat(name, color, metal=0., rough=.3):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    shader = m.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Roughness'].default_value = rough
    return m, shader


def mask_material(name, image_path):
    m, bs = mat(name, (.006, .082, .024), rough=.32)
    bs.inputs['Coat Weight'].default_value = .12
    bs.inputs['Coat Roughness'].default_value = .3
    nodes, links = m.node_tree.nodes, m.node_tree.links
    tex = nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(str(image_path))
    tex.image.colorspace_settings.name = 'Non-Color'
    tex.image.pack()
    tex.interpolation = 'Linear'
    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (.005, .067, .018, 1)
    ramp.color_ramp.elements[1].color = (.007, .087, .025, 1)
    links.new(tex.outputs['Color'], ramp.inputs['Fac'])
    links.new(ramp.outputs['Color'], bs.inputs['Base Color'])
    # The relief is micrometres high, not exposed copper drawn on top of mask.
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .55
    bump.inputs['Distance'].default_value = .000018
    links.new(tex.outputs['Color'], bump.inputs['Height'])
    noise = nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 1800
    noise.inputs['Detail'].default_value = 2
    micro = nodes.new('ShaderNodeBump')
    micro.inputs['Strength'].default_value = .12
    micro.inputs['Distance'].default_value = .0000006
    links.new(noise.outputs['Fac'], micro.inputs['Height'])
    links.new(bump.outputs['Normal'], micro.inputs['Normal'])
    links.new(micro.outputs['Normal'], bs.inputs['Normal'])
    return m


def make_mesh(name, native, material, collection, silk=False):
    vertices = [(x*.001, y*.001, (.815 if silk else z*Z_SCALE)*.001)
                for x, y, z in native['verts_mm']]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], native['faces'])
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    collection.objects.link(ob)
    mesh.materials.append(material)
    uv = mesh.uv_layers.new(name='PCB_mm_aligned_UV')
    for loop in mesh.loops:
        p = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (p.x/(WIDTH_MM*.001)+.5, p.y/(HEIGHT_MM*.001)+.5)
    return ob


def assign_hole_walls(ob, holes, silver):
    ob.data.materials.append(silver)
    centers = [(h['center_mm'][0]*.001, h['center_mm'][1]*.001,
                h['diameter_mm']*.0005, h['plated']) for h in holes]
    seen_metal, seen_npth = set(), set()
    custom_normals = [(0, 0, 1)] * len(ob.data.loops)
    for face in ob.data.polygons:
        points = [ob.data.vertices[i].co for i in face.vertices]
        # Use rim vertices: a faceted large NPTH's chord midpoint is further
        # inward than the small drill allowance and is not on its true radius.
        def radial_error(hole):
            hx, hy, radius, _ = hole
            return max(abs(math.hypot(p.x-hx, p.y-hy)-radius) for p in points)
        index, hole = min(enumerate(centers), key=lambda pair: radial_error(pair[1]))
        hx, hy, radius, plated = hole
        distance_error = radial_error(hole)
        is_hole = distance_error < .000020
        if is_hole:
            (seen_metal if plated else seen_npth).add(index)
            face.material_index = 1 if plated else 0
            face.use_smooth = True
        for loop_index in face.loop_indices:
            p = ob.data.vertices[ob.data.loops[loop_index].vertex_index].co
            if is_hole:
                n = Vector((hx-p.x, hy-p.y, 0)).normalized()
            else:
                n = face.normal
            custom_normals[loop_index] = tuple(n)
    ob.data.normals_split_custom_set(custom_normals)
    assert len(seen_metal) == 179, ('Plated hole walls', len(seen_metal))
    assert len(seen_npth) == 3, ('NPTH walls', len(seen_npth))
    return {'plated_hole_wall_groups': len(seen_metal), 'NPTH_wall_groups': len(seen_npth)}


def add_via_tents(vias, front_mat, back_mat, collection):
    # Native VRML cuts ALL holes through its soldermask. Add thin conformal
    # membranes only for the 57 vias, retaining the unfilled barrel underneath.
    verts, faces = [], []
    side_ids = []
    for side in (1, -1):
        for via in vias:
            x, y = [v*.001 for v in via['center_mm']]
            radius = via['diameter_mm']*.0005 + .000027
            z = side * .0008001
            first = len(verts)
            verts.append((x, y, z-side*.000004))
            for j in range(32):
                a = 2*math.pi*j/32
                verts.append((x+radius*math.cos(a), y+radius*math.sin(a), z))
            for j in range(32):
                f = (first, first+1+j, first+1+(j+1)%32)
                faces.append(f if side == 1 else tuple(reversed(f)))
                side_ids.append(0 if side == 1 else 1)
    mesh = bpy.data.meshes.new('Via_tenting_membranes_mesh')
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    ob = bpy.data.objects.new('57_vias_tented_both_sides_NOT_filled', mesh)
    collection.objects.link(ob)
    mesh.materials.append(front_mat)
    mesh.materials.append(back_mat)
    uv = mesh.uv_layers.new(name='PCB_mm_aligned_UV')
    for face, side_id in zip(mesh.polygons, side_ids):
        face.material_index = side_id
        face.use_smooth = True
    for loop in mesh.loops:
        p = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (p.x/(WIDTH_MM*.001)+.5, p.y/(HEIGHT_MM*.001)+.5)
    return ob


def light(name, location, energy, size, target=(0, 0, 0), shape='DISK', size_y=None):
    data = bpy.data.lights.new(name, 'AREA')
    data.energy = energy
    data.shape = shape
    data.size = size
    if size_y is not None:
        data.size_y = size_y
    ob = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = location
    ob.rotation_euler = (Vector(target)-ob.location).to_track_quat('-Z', 'Y').to_euler()
    return ob


def build(preview=False):
    start = time.time()
    meta = json.loads((HERE / 'model_input.json').read_text())
    assert sha(PCB / 'esp32s3_24v_carrier.kicad_pcb') == meta['source_pcb_sha256'] == EXPECTED_PCB_SHA
    assert sha(HERE / 'source/r3_native_board.wrl') == meta['native_vrml_sha256']
    for path, digest in meta['texture_sha256'].items():
        assert sha(HERE / path) == digest
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.length_unit = 'MILLIMETERS'
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 32 if preview else 128
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 10
    scene.render.resolution_x = 1440 if preview else 3200
    scene.render.resolution_y = 1080 if preview else 2400
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.film_transparent = False
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = 0
    scene.world.use_nodes = True
    scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (.78, .83, .88, 1)
    scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value = .12
    board_col = bpy.data.collections.new('R3_FACTORY_BARE_PCB_NO_COMPONENTS')
    scene.collection.children.link(board_col)

    laminate, bs = mat('Routed_FR4_glass_fibre_edge', (.27, .22, .10), rough=.6)
    noise = laminate.node_tree.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 700
    bump = laminate.node_tree.nodes.new('ShaderNodeBump')
    bump.inputs['Distance'].default_value = .000004
    bump.inputs['Strength'].default_value = .22
    laminate.node_tree.links.new(noise.outputs['Fac'], bump.inputs['Height'])
    laminate.node_tree.links.new(bump.outputs['Normal'], bs.inputs['Normal'])
    silver, bs = mat('Lead_free_HASL_silver_tin', (.66, .70, .73), metal=1, rough=.29)
    noise = silver.node_tree.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 520
    noise.inputs['Detail'].default_value = 3
    bump = silver.node_tree.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .15
    bump.inputs['Distance'].default_value = .0000008
    silver.node_tree.links.new(noise.outputs['Fac'], bump.inputs['Height'])
    silver.node_tree.links.new(bump.outputs['Normal'], bs.inputs['Normal'])
    barrel, bs = mat('PTH_unpolished_tin_plated_barrel', (.42, .43, .42), metal=1, rough=.45)
    silk, bs = mat('White_screen_printed_ink', (.83, .84, .79), rough=.55)
    front = mask_material('Green_LPI_soldermask_front', HERE / 'textures/front_copper_relief.png')
    back = mask_material('Green_LPI_soldermask_back', HERE / 'textures/back_copper_relief.png')
    meshes = read_meshes()
    assignment = {'SHAPE_1': ('FR4_faces', laminate), 'SHAPE_2': ('Routed_edges_and_drill_walls', laminate),
                  'SHAPE_3': ('Front_copper_and_exposed_HASL_pads', silver),
                  'SHAPE_4': ('Front_green_mask_actual_openings', front),
                  'SHAPE_5': ('Back_copper_and_exposed_HASL_pads', silver),
                  'SHAPE_6': ('Back_green_mask_actual_openings', back),
                  'SHAPE_7': ('Actual_R3_manufactured_white_silkscreen', silk)}
    objects = {}
    for key, (name, material) in assignment.items():
        objects[key] = make_mesh(name, meshes[key], material, board_col, silk=(key == 'SHAPE_7'))
    wall_check = assign_hole_walls(objects['SHAPE_2'], meta['holes'], barrel)
    add_via_tents(meta['vias'], front, back, board_col)

    floor, bs = mat('Neutral_photography_table', (.6, .62, .615), rough=.72)
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -.000806))
    bpy.context.object.name = 'Studio_table_NOT_part_of_PCB'
    bpy.context.object.data.materials.append(floor)
    light('Large_softbox_left', (-.13, -.11, .22), .7, .17)
    light('Soft_fill_right', (.18, -.02, .18), .25, .15)
    light('Long_edge_reflection', (.02, .15, .19), .48, .18, shape='RECTANGLE', size_y=.035)
    light('Front_contact_fill', (-.02, -.20, .08), .12, .12)
    camera_data = bpy.data.cameras.new('Product_photo_camera_70mm')
    camera_data.type = 'PERSP'
    camera_data.lens = 70
    camera_data.sensor_width = 36
    camera_data.clip_start = .001
    camera_data.clip_end = 10
    camera = bpy.data.objects.new('Product_photo_camera_70mm', camera_data)
    scene.collection.objects.link(camera)
    camera.location = (.125, -.165, .223)
    target = Vector((0, -.001, 0))
    camera.rotation_euler = (target-camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera_data.dof.use_dof = True
    camera_data.dof.focus_distance = (target-camera.location).length
    camera_data.dof.aperture_fstop = 40  # Near/far silkscreen stays readable.
    scene.camera = camera
    scene['source_pcb_sha256'] = EXPECTED_PCB_SHA
    scene['appearance_scope'] = 'Bare R3 PCB. Green mask, white native silk, silver HASL. No components or external equipment.'
    scene['nominal_size_mm'] = [WIDTH_MM, HEIGHT_MM, 1.6]
    scene['via_membranes'] = '57 vias tented on both sides, barrels remain unfilled'
    scene['finish_assumption'] = 'Lead-free HASL selected for this visualization; not ENIG.'
    # Save an inspectable and portable scene with packed height-map textures.
    scene.render.filepath = str(HERE / ('r3_bare_board_preview.png' if preview else 'r3_bare_board_photoreal.png'))
    if not preview:
        bpy.ops.wm.save_as_mainfile(filepath=str(HERE / 'r3_bare_board.blend'))
    bpy.ops.render.render(write_still=True)
    report = {
        'status': 'BLENDER_CYCLES_BARE_R3_RENDER_COMPLETE', 'preview': preview,
        'blender_version': bpy.app.version_string,
        'source_pcb_sha256': EXPECTED_PCB_SHA,
        'source_archive_sha256': meta['source_archive_sha256'],
        'nominal_board_mm': [WIDTH_MM, HEIGHT_MM, 1.6],
        'source_geometry_meshes': len(meshes), 'hole_counts': meta['hole_counts'],
        'wall_material_verification': wall_check,
        'via_tent_membranes': 114, 'mounted_components': 0, 'external_equipment': 0,
        'native_silk_faces': len(meshes['SHAPE_7']['faces']),
        'resolution_px': [scene.render.resolution_x, scene.render.resolution_y],
        'samples': scene.cycles.samples, 'elapsed_seconds': round(time.time()-start, 1),
        'render_file': Path(scene.render.filepath).name,
        'render_sha256': sha(Path(scene.render.filepath)),
        'manufacturing_source_unchanged': sha(PCB / 'esp32s3_24v_carrier.kicad_pcb') == EXPECTED_PCB_SHA,
    }
    if not preview:
        report['blend_sha256'] = sha(HERE / 'r3_bare_board.blend')
    (HERE / ('preview_check.json' if preview else 'render_check.json')).write_text(
        json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print('R3_BARE_RENDER_RESULT', json.dumps(report))


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    build(parser.parse_args(args).preview)
