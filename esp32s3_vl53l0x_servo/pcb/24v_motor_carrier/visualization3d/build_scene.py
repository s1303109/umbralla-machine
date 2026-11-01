"""Build and render an inspectable Blender assembly; never writes CAD or firmware."""
from pathlib import Path
import sys, json, math, argparse, hashlib
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = HERE / 'renders'
BLEND = HERE / 'esp32s3_complete_assembly.blend'
FONT_PATH = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT = None

def material(name, rgb, metal=0.0, rough=.5):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = (*rgb, 1)
    m.use_nodes = True
    bs = m.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value = (*rgb, 1)
    bs.inputs['Metallic'].default_value = metal
    bs.inputs['Roughness'].default_value = rough
    if name in {'Diagram_Navy','Diagram_Grey'}:
        emission=m.node_tree.nodes.new('ShaderNodeEmission')
        emission.inputs['Color'].default_value=(*rgb,1)
        emission.inputs['Strength'].default_value=.65
        m.node_tree.links.new(emission.outputs[0],m.node_tree.nodes.get('Material Output').inputs['Surface'])
    return m

def collection(name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c

def move_to(obj, col):
    for c in list(obj.users_collection): c.objects.unlink(obj)
    col.objects.link(obj)
    return obj

def cube(name, loc, dims, mat, col, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object; o.name = name
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(mat)
    if bevel:
        mod = o.modifiers.new('Soft edges','BEVEL'); mod.width=bevel; mod.segments=3
        o.modifiers.new('Face normals','WEIGHTED_NORMAL')
    return move_to(o,col)

def text(name, body, loc, size, mat, col, align='CENTER'):
    cu=bpy.data.curves.new(name,'FONT'); cu.body=body; cu.size=size*2.8
    cu['diagram_font_scale']=2.8
    cu.align_x=align; cu.align_y='CENTER'; cu.extrude=.025; cu.resolution_u=5
    if FONT: cu.font=FONT
    o=bpy.data.objects.new(name,cu); col.objects.link(o); o.location=loc
    cu.materials.append(mat)
    return o

def cable(name, points, mat, col, radius=.45):
    cu=bpy.data.curves.new(name,'CURVE'); cu.dimensions='3D'
    cu.resolution_u=12; cu.bevel_depth=radius; cu.bevel_resolution=3
    sp=cu.splines.new('BEZIER'); sp.bezier_points.add(len(points)-1)
    for bp,p in zip(sp.bezier_points,points):
        bp.co=p; bp.handle_left_type='AUTO'; bp.handle_right_type='AUTO'
    o=bpy.data.objects.new(name,cu); col.objects.link(o);cu.materials.append(mat)
    return o

def point(p): return tuple(float(v) for v in p)

def port(model, *keys):
    p=model['ports']
    for k in keys:
        if k in p:
            v=p[k]
            if len(v)==3 and isinstance(v[0],(float,int)):return point(v)
            if isinstance(v,(list,tuple)) and v:return point(v[0])
    raise KeyError(f'No port {keys} in {list(p)}')

def route_bundle(name, starts, ends, waypoints, colors, col, radius=.42, end_direction=1, device_plug=True):
    for i,(s,e) in enumerate(zip(starts,ends)):
        lane=(i-(len(starts)-1)/2)*1.05
        pts=[s,(s[0],s[1],s[2]+5)]
        pts += [(x+lane,y,z+abs(lane)*.05) for x,y,z in waypoints]
        pts += [(e[0],e[1],e[2]+end_direction*5),e]
        cable(f'{name}_{i+1:02}',pts,colors[i%len(colors)],col,radius)
        if radius<.8:
            housing=material('Dupont_Plug_Housing',(.018,.023,.028),rough=.38)
            pinmat=material('Dupont_Contact',(.68,.43,.09),metal=.75,rough=.3)
            for tag,p,direction in [('carrier',s,1),('device',e,end_direction)]:
                if tag=='device' and not device_plug:
                    continue
                cube(f'{name}_{i+1:02}_{tag}_plug',(p[0],p[1],p[2]+direction*2.6),(2.05,2.05,4.2),housing,col,.15)
                cube(f'{name}_{i+1:02}_{tag}_contact',(p[0],p[1],p[2]-.4*direction),(.6,.6,2.4),pinmat,col,.025)

def plate(name, center, dims, title, mats, stage, labels):
    x,y=center; w,d=dims
    cube(name+'_plinth',(x,y,-2),(w+12,d+12,4),mats['plinth'],stage,2)
    text(name+'_caption',title,(x,y-d/2-15,.15),4.6,mats['ink'],labels)

def camera(name, loc, target, scale):
    data=bpy.data.cameras.new(name);data.type='ORTHO';data.ortho_scale=scale
    data.clip_start=.01;data.clip_end=5000
    ob=bpy.data.objects.new(name,data);bpy.context.scene.collection.objects.link(ob)
    ob.location=loc; ob.rotation_euler=(Vector(target)-ob.location).to_track_quat('-Z','Y').to_euler()
    return ob

def light(name, loc, energy, size):
    data=bpy.data.lights.new(name,'AREA');data.energy=energy;data.shape='DISK';data.size=size
    ob=bpy.data.objects.new(name,data);bpy.context.scene.collection.objects.link(ob)
    ob.location=loc;ob.rotation_euler=(Vector((0,0,10))-ob.location).to_track_quat('-Z','Y').to_euler()

def configure():
    s=bpy.context.scene
    s.unit_settings.system='METRIC';s.unit_settings.scale_length=.001;s.unit_settings.length_unit='MILLIMETERS'
    s.render.engine='CYCLES';s.cycles.device='CPU';s.cycles.use_denoising=True
    s.cycles.samples=32;s.cycles.max_bounces=6;s.cycles.diffuse_bounces=3;s.cycles.glossy_bounces=3
    s.render.resolution_x=2400;s.render.resolution_y=1600;s.render.resolution_percentage=100
    s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGB'
    s.render.threads_mode='FIXED';s.render.threads=10
    s.world.use_nodes=True;s.world.node_tree.nodes['Background'].inputs[0].default_value=(.73,.79,.87,1)
    s.world.node_tree.nodes['Background'].inputs[1].default_value=.65
    s.view_settings.view_transform='AgX'
    s.view_settings.look='AgX - Medium High Contrast'
    s.view_settings.exposure=.65
    s.render.film_transparent=False

def load_font():
    global FONT
    if Path(FONT_PATH).exists():
        try:
            FONT=bpy.data.fonts.load(FONT_PATH)
            FONT.pack()
        except Exception as exc: print('FONT_NOTE',str(exc))

def build():
    from model_carrier_board import build_carrier
    from model_external_modules import build_external
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    configure();load_font()
    mats={
      'ink':material('Diagram_Navy',(.025,.07,.11),rough=.7),
      'muted':material('Diagram_Grey',(.26,.33,.40),rough=.7),
      'plinth':material('Device_Platform',(.87,.91,.94),rough=.6),
      'floor':material('Studio_White',(.93,.945,.96),rough=.72),
      'red':material('Wire_5V',(.70,.025,.04),rough=.35),
      'black':material('Wire_GND',(.018,.025,.033),rough=.45),
      'orange':material('Wire_24V',(.95,.24,.02),rough=.38),
      'blue':material('Wire_I2C',(.025,.26,.69),rough=.38),
      'cyan':material('Wire_Signal',(.02,.55,.55),rough=.38),
      'yellow':material('Wire_LCD',(.91,.66,.055),rough=.42),
      'greywire':material('AC_Schematic_Cable',(.24,.27,.31),rough=.6),
    }
    stage=collection('00_Studio_Platforms')
    labels=collection('20_System_Labels')
    detail=collection('21_Board_Callouts')
    wires=collection('30_External_Harnesses')
    guides=collection('31_Exploded_Guides')
    cube('Studio_floor',(0,10,-7),(1100,750,5),mats['floor'],stage,8)
    carrier=build_carrier({},origin=(-45.72,-38.1,6),requested_power_headers=True)
    print('CARRIER_API',list(carrier))
    modules={}
    layout={
      'LCD':((5,150,8),'LCD｜3.5 吋顯示器'),
      'D50B':((-235,150,0),'D-50B｜5V／24V 電源'),
      'K1':((-170,15,0),'K1｜鼓風機繼電器'),
      'K2':((170,15,0),'K2｜直流馬達繼電器'),
      'TOF1':((-48,-130,0),'ToF1｜六腳長板'),
      'TOF2':((24,-130,0),'ToF2｜四腳小板'),
      'HC_SR04':((135,-130,0),'HC-SR04｜超聲波'),
      'MOTOR24':((285,-80,0),'JGB37-555｜24V 齒輪馬達'),
      'BLOWER110':((-270,-125,0),'150FLJ7-1W2｜110V 鼓風機'),
    }
    for key,(origin,title) in layout.items():
        model=build_external(key,origin=origin,materials={});modules[key]=model
        dims=model['bbox_mm']
        plate(key,origin[:2],dims[:2],title,mats,stage,labels)
        print('MODULE_API',key,model['bbox_mm'],list(model['ports']))
    plate('Carrier',(0,0),(99,82),'主載板｜ESP32-S3 插接式載板',mats,stage,labels)
    # The carrier rests on three visible hexagonal nylon spacers.
    for x,y in [(-43.18,35.56),(-43.18,-35.56),(43.18,-35.56)]:
        bpy.ops.mesh.primitive_cylinder_add(vertices=6,radius=2.3,depth=6,location=(x,y,3))
        ob=bpy.context.object;ob.name='Nylon_Standoff';ob.data.materials.append(mats['plinth']);move_to(ob,stage)

    # Use the user's existing LCD firmware preview as a packed screen texture.
    screen=modules['LCD'].get('screen_object')
    if screen is None:
        screen=next((o for o in modules['LCD']['objects'] if o.name.startswith('LCD_Screen')),None)
    screen_path=HERE.parents[2]/'docs/lcd/menu-gpio7-off-preview.png'
    # HERE is pcb/24v_motor_carrier/visualization3d: repository is parents[2].
    if screen is not None and screen_path.exists():
        sm=material('Actual_Firmware_LCD_Screen',(.03,.05,.08),rough=.22)
        nodes=sm.node_tree.nodes;tex=nodes.new('ShaderNodeTexImage')
        tex.image=bpy.data.images.load(str(screen_path));tex.image.pack()
        bs=nodes.get('Principled BSDF')
        sm.node_tree.links.new(tex.outputs['Color'],bs.inputs['Base Color'])
        sm.node_tree.links.new(tex.outputs['Color'],bs.inputs['Emission Color'])
        bs.inputs['Emission Strength'].default_value=.45
        screen.data.materials.clear();screen.data.materials.append(sm)

    cp=carrier['ports']
    signals=[mats['red'],mats['black'],mats['blue'],mats['cyan'],mats['yellow']]
    def pins(ref,indices=None):
        ps=cp[ref]
        if isinstance(ps,dict):ps=[ps[k] for k in sorted(ps,key=lambda k:int(str(k)))]
        return [point(ps[i]) for i in (indices if indices is not None else range(len(ps)))]
    # Every modeled electrical harness follows the existing named logical ports.
    route_bundle('J3_ToF1',pins('J3',[0,1,2,3,5]),
      [port(modules['TOF1'],k) for k in ['VIN','GND','SCL','SDA','XSHUT']],
      [(-39,-65,4),(-53,-92,4)],signals,wires)
    route_bundle('J4_ToF2',pins('J4'),
      [port(modules['TOF2'],k) for k in ['VIN','GND','SCL','SDA']],
      [(11,-64,4),(23,-95,4)],signals,wires)
    route_bundle('J5_Ultrasonic',pins('J5'),
      [port(modules['HC_SR04'],k) for k in ['VCC','TRIG','ECHO','GND']],
      [(70,40,4),(105,-50,4),(130,-92,4)],
      [mats['red'],mats['cyan'],mats['blue'],mats['black']],wires)
    route_bundle('J6_K1_Control',pins('J6'),
      [port(modules['K1'],'VCC','DC+','5V'),port(modules['K1'],'GND','DC-'),port(modules['K1'],'IN')],
      [(-73,11,4),(-118,19,4)],
      [mats['red'],mats['black'],mats['cyan']],wires,device_plug=False)
    route_bundle('J7_K2_Control',pins('J7'),
      [port(modules['K2'],'VCC'),port(modules['K2'],'GND'),port(modules['K2'],'IN')],
      [(75,-44,5),(117,-18,5)],
      [mats['red'],mats['black'],mats['cyan']],wires)
    route_bundle('J1_DC_Input',pins('J1'),
      [port(modules['D50B'],'5V','+5V'),port(modules['D50B'],'GND','COM'),port(modules['D50B'],'24V','+24V')],
      [(79,88,5),(-105,88,5),(-175,80,5)],
      [mats['red'],mats['black'],mats['orange']],wires,.6,device_plug=False)
    route_bundle('J8_K2_Contacts',pins('J8'),
      [port(modules['K2'],'COM'),port(modules['K2'],'NO')],
      [(91,87,5),(144,74,5)],
      [mats['orange'],mats['orange']],wires,.6,device_plug=False)
    route_bundle('J9_Motor24',pins('J9'),
      [port(modules['MOTOR24'],'MOTOR+','VCC','power'),port(modules['MOTOR24'],'MOTOR-','GND')],
      [(112,108,6),(249,80,6),(301,-10,6)],
      [mats['orange'],mats['black']],wires,.65,device_plug=False)
    # The LCD shield has a different native header order; show a named cable harness.
    lcd_keys=['GND','5V','LCD_RST','LCD_CS','LCD_RS','LCD_WR','LCD_RD']+['LCD_D'+str(i) for i in range(8)]
    lcd_ends=[port(modules['LCD'],key) for key in lcd_keys]
    route_bundle('J2_LCD_Harness',pins('J2')[:15],lcd_ends,
      [(-42,65,5),(-47,98,5)],
      [mats['black'],mats['red']]+[mats['yellow']]*13,wires,.32,end_direction=-1)
    # This bundle identifies the external AC load zone; it is not an L/N/PE wiring plan.
    route_bundle('K1_External_Blower_Load',
      [port(modules['K1'],'NO','contacts')],
      [port(modules['BLOWER110'],'power')],
      [(-219,-8,5),(-226,-42,5)], [mats['greywire']],wires,1.7)

    text('System_Title','整體 3D 配置｜板上實物＋外接設備',(0,274,.2),10,mats['ink'],labels)
    text('System_Subtitle','元件外觀依現有照片建模；板外位置為展開配置示意',(0,257,.2),4.6,mats['muted'],labels)
    text('Requested_Interface_Note','J1／J8／J9 以需求中的 2.54 mm 排母呈現；原 PCB 尚未修改',(0,-224,.2),4.1,mats['muted'],labels)
    text('Layout_Scope_Note','線束表示連接關係；外接設備尺寸與機殼配置尚未實測',(0,-238,.2),4.1,mats['muted'],labels)
    for i,(name,mat) in enumerate([('5V',mats['red']),('GND',mats['black']),('24V／馬達',mats['orange']),('訊號／I2C',mats['cyan']),('LCD 線束',mats['yellow'])]):
        x=-200+i*100;cube('Legend_'+name,(x-18,239,.4),(13,1.5,.8),mat,labels,.4)
        text('Legend_Text_'+name,name,(x+8,239,.4),3.7,mats['ink'],labels)

    # Board-detail labels are separate, so the complete system view remains readable.
    callouts=[('J1','5V／GND／24V',(-40,57)),('J2','LCD 16P',(-13,57)),
      ('J5','超聲波 4P',(42,57)),('J6','K1 控制',(-67,15)),
      ('J3','ToF1 6P',(-31,-53)),('J4','ToF2 4P',(6,-53)),
      ('J7','K2 控制',(47,-53)),('J8','K2 接點',(8,69)),('J9','馬達輸出',(-28,69))]
    for ref,title,xy in callouts:
        target=pins(ref)[0];x,y=xy
        text('Detail_'+ref,ref+'｜'+title,(x,y,2),3.1,mats['ink'],detail)
        cable('Leader_'+ref,[(x,y+(2 if y<0 else -2),1.4),(x,(y+target[1])/2,1.4),(target[0],target[1],target[2]+1)],mats['muted'],detail,.16)
    text('Detail_Header','板上元件與外接插座',(0,83,2),5,mats['ink'],detail)
    text('Detail_Foot','R1–R5 約 6mm｜Q2 S9014｜D1 1N5408',(0,-65,2),3.0,mats['muted'],detail)
    text('Detail_Caption','2.54mm 電力排母為外觀提案，額定電流待確認',(0,-73,2),2.7,mats['muted'],detail)
    detail.hide_render=True;guides.hide_render=True

    camera('Camera_Overall',(440,-690,870),(0,15,12),815)
    camera('Camera_Top',(0,10,1100),(0,10,0),815)
    camera('Camera_Board',(130,-165,260),(0,2,13),182)
    camera('Camera_Exploded',(145,-190,265),(0,4,28),198)
    camera('Camera_Sensors',(165,-265,250),(39,-130,4),232)
    light('Key_Softbox',(80,-170,580),680000,450)
    light('Fill_Softbox',(-370,90,360),440000,360)
    light('Rim_Softbox',(270,320,420),680000,300)
    scene=bpy.context.scene;scene.camera=bpy.data.objects['Camera_Overall']
    scene['assembly_visualization']='Requested 2.54 mm power-header visualization, not modified PCB or manufacturing validation'
    scene['carrier_root']=carrier.get('root_object',carrier.get('root')).name
    scene['carrier_collection']=carrier['collection'].name
    scene['devboard_root']=carrier['devboard_root'].name
    scene['external_collections']=json.dumps([m['collection'].name for m in modules.values()])
    scene['module_roots']=json.dumps({k:m['root'].name for k,m in modules.items()})
    scene['carrier_metadata']=json.dumps({k:v for k,v in carrier.items() if isinstance(v,(str,int,float,bool,list,tuple,dict)) and k not in ['component_roots']},default=str)
    # Keep original user photos inside the .blend for inspection, hidden from final renders.
    refs=collection('90_Original_Photo_References');refs.hide_render=True;refs.hide_viewport=True
    for filename in ['esp32.jpg','TOF.jpg','RELAY SMALL 05VDC.jpg','relay.png','pin of lcd.jpg','transformer ammp.jpg','wind.png']:
        p=Path('/workspace')/filename
        if not p.exists():continue
        img=bpy.data.images.load(str(p),check_existing=True);img.pack()
        ob=bpy.data.objects.new('Reference_'+p.stem,None);ob.empty_display_type='IMAGE';ob.data=img
        ob.empty_display_size=100;refs.objects.link(ob)
    # Open the saved project directly in the useful overall camera view.
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_perspective='CAMERA'
                area.spaces.active.clip_end=5000
                area.spaces.active.shading.type='SOLID'
                area.spaces.active.shading.color_type='MATERIAL'
                area.spaces.active.shading.show_shadows=True
                area.spaces.active.shading.show_cavity=True
    HERE.mkdir(parents=True,exist_ok=True);OUT.mkdir(exist_ok=True)
    fit_camera(scene)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND),compress=True)
    metadata={
      'blender_version':bpy.app.version_string,
      'source_pcb_sha256':hashlib.sha256((HERE.parent/'esp32s3_24v_carrier.kicad_pcb').read_bytes()).hexdigest(),
      'requested_power_headers_2p54_only_in_visualization':True,
      'external_positions':'presentation layout, not measured enclosure layout',
      'power_header_current_rating':'pending by user choice',
      'modules':{k:{'position_mm':layout[k][0],'bbox_mm':m['bbox_mm'],'dimension_source':m['dimension_source'],'ports':m['ports']} for k,m in modules.items()},
      'carrier_refs':list(carrier.get('component_roots',{})),
      'object_count':len(bpy.data.objects),
    }
    (HERE/'scene_manifest.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2,default=str)+'\n')
    print('BUILD_COMPLETE',BLEND,'objects',len(bpy.data.objects))

def fit_camera(scene, margin=1.11):
    """Frame visible physical objects and labels, excluding the infinite studio floor."""
    bpy.context.view_layer.update()
    cam=scene.camera;inv=cam.matrix_world.inverted()
    pts=[]
    for ob in scene.objects:
        if ob.type not in {'MESH','CURVE','FONT'} or ob.hide_render or ob.name.startswith('Studio_floor'):continue
        if any(c.hide_render for c in ob.users_collection):continue
        for corner in ob.bound_box:pts.append(inv @ (ob.matrix_world @ Vector(corner)))
    if not pts:return
    lo=[min(p[i] for p in pts) for i in (0,1)];hi=[max(p[i] for p in pts) for i in (0,1)]
    center=Vector(((lo[0]+hi[0])/2,(lo[1]+hi[1])/2,0))
    cam.location += cam.rotation_euler.to_matrix() @ center
    aspect=scene.render.resolution_x/scene.render.resolution_y
    cam.data.ortho_scale=max(hi[0]-lo[0],(hi[1]-lo[1])*aspect)*margin

def render(view, quality):
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    scene=bpy.context.scene
    detail=bpy.data.collections['21_Board_Callouts'];syslabels=bpy.data.collections['20_System_Labels']
    wires=bpy.data.collections['30_External_Harnesses'];stage=bpy.data.collections['00_Studio_Platforms']
    extnames=json.loads(scene['external_collections'])
    is_detail=view in ['detail','exploded']
    for n in extnames:bpy.data.collections[n].hide_render=is_detail
    wires.hide_render=is_detail;syslabels.hide_render=is_detail;detail.hide_render=not is_detail
    if is_detail:
        for ob in stage.objects:
            ob.hide_render=not (ob.name.startswith('Carrier_') or ob.name.startswith('Studio_') or ob.name.startswith('Nylon_'))
    if view=='sensors':
        sensor_names={'TOF1','TOF2','HC_SR04'}
        roots=json.loads(scene['module_roots'])
        for n in extnames:
            bpy.data.collections[n].hide_render=not any(roots[k] in bpy.data.collections[n].objects for k in sensor_names)
        bpy.data.collections[scene['carrier_collection']].hide_render=True
        wires.hide_render=True;syslabels.hide_render=False
        for ob in syslabels.objects:ob.hide_render=not any(ob.name.startswith(k+'_caption') for k in sensor_names)
        for ob in stage.objects:ob.hide_render=not (ob.name.startswith('Studio_') or any(ob.name.startswith(k+'_plinth') for k in sensor_names))
    if view=='exploded':
        bpy.data.objects[scene['devboard_root']].location.z+=43
        guides=bpy.data.collections['31_Exploded_Guides'];guides.hide_render=False
        gm=bpy.data.materials['Diagram_Grey']
        for x in [-42,12]:
            for y in [-13,13]:
                for z in range(19,58,5):cable('Exploded_alignment',[(x,y,z),(x,y,z+2)],gm,guides,.15)
    names={'overall':'Camera_Overall','top':'Camera_Top','detail':'Camera_Board','exploded':'Camera_Exploded','sensors':'Camera_Sensors'}
    scene.camera=bpy.data.objects[names[view]]
    if quality=='preview':
        scene.render.resolution_x=1440;scene.render.resolution_y=960;scene.cycles.samples=12
    else:
        scene.render.resolution_x=2400;scene.render.resolution_y=1600;scene.cycles.samples=40
    if view in ['detail','exploded']:
        scene.render.resolution_x=2100 if quality=='final' else 1380
        scene.render.resolution_y=1800 if quality=='final' else 1200
    fit_camera(scene)
    filenames={'overall':'01_overall_3d','top':'02_top_layout','detail':'03_carrier_closeup','exploded':'04_esp32_exploded','sensors':'05_external_sensors'}
    path=OUT/(filenames[view]+('_preview' if quality=='preview' else '')+'.png')
    scene.render.filepath=str(path);bpy.ops.render.render(write_still=True)
    print('RENDER_COMPLETE',path)

if __name__=='__main__':
    argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    parser=argparse.ArgumentParser();parser.add_argument('--phase',choices=['build','render','all'],default='all')
    parser.add_argument('--view',choices=['overall','top','detail','exploded','sensors'],default='overall')
    parser.add_argument('--quality',choices=['preview','final'],default='final')
    args=parser.parse_args(argv)
    if args.phase in ['build','all']:build()
    if args.phase in ['render','all']:render(args.view,args.quality)
