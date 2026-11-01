"""Validate the finished appearance scene and export a portable mesh-only GLB.

Run with Blender, for example::

    blender -b --python export_and_check.py

The input .blend is read only. Mesh conversion happens in a separate, unsaved
scene and preserves visible wire curves and text as geometry. Export coordinates
are explicitly converted from mm to metres in that scene, avoiding unit ambiguity.
"""
from pathlib import Path
import argparse
import hashlib
import json
import struct
import sys
import time
import traceback

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
EXPECTED_REFS = ['A1','J1','J2','J3','J4','J5','J6','J7','J8','J9',
                 'JP1','JP2','JP3','Q2','R1','R2','R3','R4','R5','D1',
                 'H1','H2','H3']
EXPECTED_EXTERNALS = 9


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n',
                    encoding='utf-8')
    temp.replace(path)


def descendant_of(ob, ancestor):
    parent = ob
    while parent:
        if parent == ancestor:
            return True
        parent = parent.parent
    return False


def reference_root_name(ref):
    if ref == 'A1':
        return 'ESP32_Devboard_LiftRoot'
    if ref.startswith('JP'):
        return 'Carrier_' + ref + '_jumper_pins'
    if ref.startswith('J'):
        return 'Carrier_' + ref + '_female_header'
    if ref.startswith('R'):
        return 'Carrier_' + ref + '_axial_resistor'
    if ref.startswith('H'):
        return 'Carrier_' + ref + '_NPTH_mounting_hole'
    return {'Q2':'Carrier_Q2_S9014_C331',
            'D1':'Carrier_D1_GW_1N5408'}[ref]


def resource_checks():
    images=[]; fonts=[]; missing=[]; unpacked=[]
    for image in bpy.data.images:
        if image.type in {'RENDER_RESULT','COMPOSITING'}:
            continue
        source = image.source
        packed = bool(getattr(image,'packed_file',None))
        packed = packed or bool(getattr(image,'packed_files',[]))
        generated = source in {'GENERATED','VIEWER'}
        path = bpy.path.abspath(image.filepath) if image.filepath else ''
        exists = bool(path and Path(path).is_file())
        needs_file = source in {'FILE','TILED','SEQUENCE','MOVIE'}
        images.append({'name':image.name,'source':source,'packed':packed,
                       'filepath':path,'external_file_exists':exists,
                       'self_contained':packed or generated})
        if needs_file and not packed:
            unpacked.append({'kind':'image','name':image.name,'path':path})
            if not exists:
                missing.append({'kind':'image','name':image.name,'path':path})
    for font in bpy.data.fonts:
        path = getattr(font,'filepath','') or ''
        builtin = path == '<builtin>' or font.name == 'Bfont'
        packed = bool(getattr(font,'packed_file',None))
        resolved = bpy.path.abspath(path) if path and not builtin else path
        exists = bool(resolved and not builtin and Path(resolved).is_file())
        fonts.append({'name':font.name,'builtin':builtin,'packed':packed,
                      'filepath':resolved,'external_file_exists':exists,
                      'self_contained':builtin or packed})
        if not builtin and not packed:
            unpacked.append({'kind':'font','name':font.name,'path':resolved})
            if not exists:
                missing.append({'kind':'font','name':font.name,'path':resolved})
    linked=[]
    for library in bpy.data.libraries:
        path=bpy.path.abspath(library.filepath)
        exists=Path(path).is_file()
        linked.append({'name':library.name,'filepath':path,'exists':exists})
        if not exists:
            missing.append({'kind':'linked_library','name':library.name,'path':path})
    # Blend paths cover other unpacked file references such as a cache/movie.
    try:
        for path in bpy.utils.blend_paths(absolute=True, packed=False):
            if not path or path == '<builtin>' or path.startswith('//'):
                continue
            if not Path(path).exists() and not any(x['path']==path for x in missing):
                missing.append({'kind':'blend_external_path','name':'','path':path})
    except (AttributeError, TypeError):
        pass
    return {'images':images,'fonts':fonts,'unpacked_image_or_font':unpacked,
            'linked_libraries':linked,'missing_external_assets':missing,
            'all_images_and_fonts_self_contained':not unpacked,
            'no_missing_external_assets':not missing}


def hidden_collection_names(scene):
    hidden=set()
    def recurse(collection, ancestor_hidden=False):
        off=ancestor_hidden or collection.hide_render
        if off:
            hidden.add(collection.name)
        for child in collection.children:
            recurse(child,off)
    recurse(scene.collection)
    return hidden


def exportable_objects(scene):
    hidden=hidden_collection_names(scene)
    objects=[]; excluded=[]
    for ob in scene.objects:
        if ob.type not in {'MESH','CURVE','FONT','SURFACE','META'}:
            continue
        collection_names=[c.name for c in ob.users_collection]
        reason=None
        if ob.hide_render:
            reason='hidden_for_render'
        elif collection_names and all(n in hidden for n in collection_names):
            reason='hidden_collection'
        elif any(('original' in n.lower() and 'photo' in n.lower())
                 for n in collection_names):
            reason='original_photo_reference'
        elif ob.name.lower().startswith('studio_floor'):
            reason='oversized_studio_floor'
        elif ob.name.startswith('Reference_'):
            reason='original_photo_reference'
        if reason:
            excluded.append({'name':ob.name,'reason':reason})
        else:
            objects.append(ob)
    return objects,excluded


def inspect_glb(path):
    blob=Path(path).read_bytes()
    if len(blob)<20:
        raise ValueError('GLB file is too short')
    magic,version,total=struct.unpack_from('<4sII',blob,0)
    if magic!=b'glTF' or version!=2 or total!=len(blob):
        raise ValueError('Invalid GLB 2 header or declared size')
    offset=12; document=None
    while offset+8<=len(blob):
        length,chunk_type=struct.unpack_from('<I4s',blob,offset)
        offset+=8
        chunk=blob[offset:offset+length]
        offset+=length
        if chunk_type==b'JSON':
            document=json.loads(chunk.decode('utf-8').rstrip(' \0\t\r\n'))
    if document is None:
        raise ValueError('GLB has no JSON scene chunk')
    extras_types={}
    for node in document.get('nodes',[]):
        kind=node.get('extras',{}).get('source_geometry_type')
        if kind:
            extras_types[kind]=extras_types.get(kind,0)+1
    return {'version':version,'bytes':len(blob),'sha256':sha(path),
            'nodes':len(document.get('nodes',[])),
            'meshes':len(document.get('meshes',[])),
            'materials':len(document.get('materials',[])),
            'images':len(document.get('images',[])),
            'converted_source_types_in_node_extras':extras_types,
            'external_buffer_uris':[b['uri'] for b in document.get('buffers',[])
                                    if b.get('uri')],
            'external_image_uris':[i['uri'] for i in document.get('images',[])
                                   if i.get('uri') and not i['uri'].startswith('data:')]}


def export_mesh_scene(source_scene, objects, filepath):
    source_scene.view_layers.update() if hasattr(source_scene.view_layers,'update') else None
    bpy.context.view_layer.update()
    depsgraph=bpy.context.evaluated_depsgraph_get()
    export_scene=bpy.data.scenes.new('Portable_GLB_Metres')
    export_scene.unit_settings.system='METRIC'
    export_scene.unit_settings.scale_length=1.0
    export_scene.unit_settings.length_unit='METERS'
    copies=[]; failed=[]; bbox=[]; counts={}
    mm_to_metres=Matrix.Scale(.001,4)
    for ob in objects:
        try:
            evaluated=ob.evaluated_get(depsgraph)
            mesh=bpy.data.meshes.new_from_object(
                evaluated,preserve_all_data_layers=True,depsgraph=depsgraph)
            if mesh is None or not mesh.vertices:
                failed.append({'name':ob.name,'reason':'evaluated_mesh_empty'})
                continue
            copy=bpy.data.objects.new('GLB_'+ob.name,mesh)
            export_scene.collection.objects.link(copy)
            # Flatten parenting only in this unsaved scene; bake the complete
            # source world transform and the mm-to-m conversion exactly once.
            copy.matrix_world=mm_to_metres @ ob.matrix_world
            copy['source_object_name']=ob.name
            copy['source_geometry_type']=ob.type
            copy['visualization_only']=True
            copies.append(copy)
            counts[ob.type]=counts.get(ob.type,0)+1
            for corner in ob.bound_box:
                bbox.append(mm_to_metres @ (ob.matrix_world @ Vector(corner)))
        except Exception as exc:
            failed.append({'name':ob.name,'reason':str(exc)})
    if not copies:
        raise RuntimeError('No visible geometry was converted for GLB export')
    if failed:
        raise RuntimeError('Some visible geometry could not be converted: '+json.dumps(failed))
    bpy.context.window.scene=export_scene
    bpy.ops.object.select_all(action='DESELECT')
    for ob in copies:
        ob.select_set(True)
    bpy.context.view_layer.objects.active=copies[0]
    try:
        rna=bpy.ops.export_scene.gltf.get_rna_type()
    except Exception:
        bpy.ops.preferences.addon_enable(module='io_scene_gltf2')
        rna=bpy.ops.export_scene.gltf.get_rna_type()
    requested={
        'filepath':str(filepath),'export_format':'GLB','use_selection':True,
        'export_yup':True,'export_apply':True,'export_animations':False,
        'export_skins':False,'export_morph':False,'export_lights':False,
        'export_cameras':False,'export_materials':'EXPORT',
        'export_image_format':'AUTO','export_extras':True,
        'export_texcoords':True,'export_normals':True,
        'export_draco_mesh_compression_enable':False,
    }
    valid={p.identifier for p in rna.properties}
    options={key:value for key,value in requested.items() if key in valid}
    bpy.ops.export_scene.gltf(**options)
    details=inspect_glb(filepath)
    if details['external_buffer_uris'] or details['external_image_uris']:
        raise RuntimeError('GLB unexpectedly depends on external texture/buffer files')
    exported_types=details['converted_source_types_in_node_extras']
    for kind in ('CURVE','FONT'):
        if exported_types.get(kind,0)!=counts.get(kind,0):
            raise RuntimeError(kind+' count was not preserved through GLB export')
    mins=[min(p[axis] for p in bbox) for axis in range(3)]
    maxs=[max(p[axis] for p in bbox) for axis in range(3)]
    return {'filepath':str(filepath),'scene_unit':'metres',
            'explicit_mm_to_m_factor':.001,'converted_objects':len(copies),
            'source_geometry_type_counts':counts,'world_bbox_m':[mins,maxs],
            'source_scene_was_not_saved':True,'operator_options':options,
            'glb':details}


def main():
    argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blend',default=str(HERE/'esp32s3_complete_assembly.blend'))
    parser.add_argument('--output',default=str(HERE/'esp32s3_complete_assembly.glb'))
    parser.add_argument('--report',default=str(HERE/'model_validation.json'))
    parser.add_argument('--validate-only',action='store_true')
    args=parser.parse_args(argv)
    input_path=Path(args.blend).resolve()
    report={'status':'running','scope':'Appearance completeness and portable asset validation; not manufacturing/electrical validation',
            'blender_version':bpy.app.version_string,'input_blend':str(input_path),
            'started_unix_time':time.time(),'errors':[]}
    try:
        if not input_path.is_file():
            raise FileNotFoundError('Missing input scene: '+str(input_path))
        original_hash=sha(input_path)
        report['input_blend_sha256_before']=original_hash
        bpy.ops.wm.open_mainfile(filepath=str(input_path))
        scene=bpy.context.scene
        carrier=bpy.data.objects.get('CarrierRoot')
        ref_roots={}
        for ref in EXPECTED_REFS:
            ob=bpy.data.objects.get(reference_root_name(ref))
            ref_roots[ref]=bool(carrier and ob and descendant_of(ob,carrier))
        descendants=[ob for ob in scene.objects if carrier and descendant_of(ob,carrier)]
        male_pins=[ob.name for ob in descendants if ob.name.startswith('ESP32_Male_Pin_')]
        external=[c.name for c in bpy.data.collections if c.name.startswith('External_')]
        pcb=HERE.parent/'esp32s3_24v_carrier.kicad_pcb'
        current_sha=sha(pcb) if pcb.exists() else None
        source_sha=carrier.get('source_snapshot_sha256') if carrier else None
        report['carrier']={'root_exists':carrier is not None,
                           'required_reference_count':len(EXPECTED_REFS),
                           'reference_groups_found':ref_roots,
                           'reference_groups_found_count':sum(ref_roots.values()),
                           'esp32_male_pin_count':len(male_pins),
                           'source_pcb_sha256_in_scene':source_sha,
                           'current_source_pcb_sha256':current_sha,
                           'source_matches_current':bool(source_sha and source_sha==current_sha),
                           'requested_2p54_power_headers_only_in_visualization':
                               bool(carrier and carrier.get('power_headers_show_requested_2p54_variant'))}
        report['external_device_collections']={'count':len(external),'names':external,
                                               'expected':EXPECTED_EXTERNALS}
        report['resources']=resource_checks()
        objects,excluded=exportable_objects(scene)
        report['visible_geometry_objects']=len(objects)
        report['excluded_geometry_objects']=excluded
        checks={
            'carrier_root':carrier is not None,
            'all_23_component_groups':all(ref_roots.values()),
            '44_esp32_male_pins':len(male_pins)==44,
            '9_external_device_collections':len(external)==EXPECTED_EXTERNALS,
            'source_hash_matches_current':bool(source_sha and source_sha==current_sha),
            'all_images_and_fonts_packed':report['resources']['all_images_and_fonts_self_contained'],
            'no_missing_external_assets':report['resources']['no_missing_external_assets'],
            'visible_geometry_present':bool(objects),
        }
        report['checks']=checks
        if not all(checks.values()):
            report['errors'].append('Failed checks: '+', '.join(k for k,v in checks.items() if not v))
            raise RuntimeError(report['errors'][-1])
        if not args.validate_only:
            report['export']=export_mesh_scene(scene,objects,Path(args.output).resolve())
        report['input_blend_sha256_after']=sha(input_path)
        report['input_blend_not_modified']=report['input_blend_sha256_after']==original_hash
        if not report['input_blend_not_modified']:
            raise RuntimeError('Input .blend changed during validation/export')
        report['status']='passed'
    except Exception as exc:
        report['status']='failed'
        report['errors'].append(str(exc))
        report['traceback']=traceback.format_exc()
    finally:
        report['finished_unix_time']=time.time()
        report['elapsed_seconds']=report['finished_unix_time']-report['started_unix_time']
        write_json(args.report,report)
        print('MODEL_VALIDATION',report['status'],str(args.report),
              'elapsed',round(report['elapsed_seconds'],2),flush=True)
    if report['status']!='passed':
        raise RuntimeError('Model validation failed; see '+str(args.report))


if __name__=='__main__':
    main()
