"""Photo-informed external-device models for the carrier layout illustration.

One Blender unit equals one millimetre. These are editable appearance models,
not qualified mechanical CAD. The supplied module photos establish colours,
features and terminal names; unmeasured outside dimensions are approximate.
No existing electrical or PCB source is read or modified by this module.
"""
import math
import bpy
from mathutils import Vector

DEVICE_TYPES = ('HC_SR04', 'TOF1', 'TOF2', 'K1', 'K2', 'LCD', 'D50B', 'MOTOR24', 'BLOWER110')

_PALETTE = {
    'pcb_blue': ((0.025, .20, .43, 1), .05, .40),
    'pcb_purple': ((.23, .035, .40, 1), .05, .36),
    'pcb_red': ((.48, .025, .035, 1), .05, .4),
    'relay_blue': ((.025, .24, .68, 1), .05, .28),
    'black': ((.018, .026, .034, 1), .08, .40),
    'silver': ((.57, .63, .68, 1), .75, .28),
    'dark_metal': ((.12, .15, .17, 1), .70, .30),
    'gold': ((.78, .51, .12, 1), .78, .24),
    'white': ((.88, .92, .93, 1), .02, .42),
    'screen': ((.012, .06, .09, 1), .25, .18),
    'cyan': ((.05, .69, .82, 1), .25, .24),
    'yellow': ((.95, .62, .025, 1), .03, .4),
    'red': ((.82, .035, .015, 1), .03, .28),
    'green': ((.015, .62, .11, 1), .03, .28),
}


class _Builder:
    def __init__(self, name, origin, materials):
        self.name, self.origin = name, Vector(origin)
        self.collection = bpy.data.collections.new('External_' + name)
        bpy.context.scene.collection.children.link(self.collection)
        self.root = bpy.data.objects.new(name + '_assembly', None)
        self.collection.objects.link(self.root)
        self.root.empty_display_type = 'PLAIN_AXES'
        self.root.empty_display_size = 4
        self.root['device_type'] = name
        self.root['dimension_source'] = 'approximate; photo-informed appearance only'
        self.materials = materials or {}
        self.objects, self.ports = [], {}

    def mat(self, key):
        if key in self.materials:
            return self.materials[key]
        name = 'External_' + key
        mat = bpy.data.materials.get(name)
        if not mat:
            rgba, metal, rough = _PALETTE[key]
            mat = bpy.data.materials.new(name)
            mat.diffuse_color = rgba
            mat.use_nodes = True
            shader = mat.node_tree.nodes.get('Principled BSDF')
            shader.inputs['Base Color'].default_value = rgba
            shader.inputs['Metallic'].default_value = metal
            shader.inputs['Roughness'].default_value = rough
        return mat

    def own(self, obj, suffix, material):
        obj.name = self.name + '_' + suffix
        for col in tuple(obj.users_collection):
            col.objects.unlink(obj)
        self.collection.objects.link(obj)
        obj.parent = self.root
        if material:
            obj.data.materials.append(self.mat(material))
        self.objects.append(obj)
        return obj

    def cube(self, suffix, location, dimensions, material, bevel=.12):
        bpy.ops.mesh.primitive_cube_add(size=1, location=location)
        obj = self.own(bpy.context.object, suffix, material)
        obj.dimensions = dimensions
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        if bevel:
            mod = obj.modifiers.new('Soft manufactured edges', 'BEVEL')
            mod.width = min(bevel, min(dimensions) * .20)
            mod.segments = 2
        return obj

    def cyl(self, suffix, location, radius, depth, material, axis='Z', vertices=40):
        bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
        obj = self.own(bpy.context.object, suffix, material)
        if axis == 'X': obj.rotation_euler[1] = math.pi / 2
        if axis == 'Y': obj.rotation_euler[0] = math.pi / 2
        for p in obj.data.polygons:
            p.use_smooth = len(p.vertices) == 4
        return obj

    def ring(self, suffix, location, major, minor, material, axis='Z'):
        bpy.ops.mesh.primitive_torus_add(major_segments=40, minor_segments=8,
            major_radius=major, minor_radius=minor, location=location)
        obj = self.own(bpy.context.object, suffix, material)
        if axis == 'X': obj.rotation_euler[1] = math.pi / 2
        if axis == 'Y': obj.rotation_euler[0] = math.pi / 2
        for p in obj.data.polygons: p.use_smooth = True
        return obj

    def rod(self, suffix, a, b, radius, material):
        a, b = Vector(a), Vector(b)
        delta = b-a
        obj = self.cyl(suffix, (a+b)/2, radius, delta.length, material, vertices=12)
        obj.rotation_euler = delta.to_track_quat('Z', 'Y').to_euler()
        return obj

    def text(self, suffix, body, location, size=1.5, material='white', align='CENTER', rotation=0):
        curve = bpy.data.curves.new(self.name + '_text_' + suffix, 'FONT')
        curve.body, curve.size, curve.align_x = body, size, align
        curve.align_y = 'CENTER'
        curve.extrude = .003
        obj = bpy.data.objects.new(self.name + '_text_' + suffix, curve)
        self.collection.objects.link(obj)
        obj.parent = self.root
        obj.location = location
        obj.rotation_euler[2] = rotation
        curve.materials.append(self.mat(material))
        self.objects.append(obj)
        return obj

    def pcb(self, width, depth, colour='pcb_blue', z=.8):
        return self.cube('PCB', (0, 0, z), (width, depth, 1.6), colour, .3)

    def mount(self, x, y, z=1.63, radius=1.25):
        self.cyl('mount_gold', (x,y,z), radius+.5, .08, 'gold', vertices=24)
        self.cyl('mount_hole', (x,y,z+.05), radius, .10, 'black', vertices=24)

    def header(self, suffix, count, start, along='X', pitch=2.54, labels=None, black=True):
        x,y,z = start
        dx,dy = (pitch,0) if along=='X' else (0,-pitch)
        center = (x+dx*(count-1)/2, y+dy*(count-1)/2, z+1.25)
        dims = (pitch*count,2.54,2.5) if along=='X' else (2.54,pitch*count,2.5)
        self.cube(suffix+'_housing', center, dims, 'black' if black else 'yellow', .10)
        result=[]
        for i in range(count):
            p = (x+dx*i, y+dy*i, z+5.5)
            self.cube(suffix+'_pin_%d'%i, (p[0],p[1],z+3.7), (.64,.64,5.0), 'gold', .02)
            result.append(p)
            if labels:
                loc=(p[0]+2.0,p[1],z+.09) if along=='Y' else (p[0],p[1]+2.3,z+.09)
                self.text(suffix+'_label_%d'%i, labels[i], loc, .85, align='LEFT' if along=='Y' else 'CENTER')
        return result

    def terminal(self, suffix, labels, x, y, along='Y', pitch=5.08, material='relay_blue'):
        count = len(labels)
        delta = (pitch,0) if along=='X' else (0,-pitch)
        cx=x+delta[0]*(count-1)/2;cy=y+delta[1]*(count-1)/2
        dims=(count*pitch,8.0,9) if along=='X' else (8.0,count*pitch,9)
        self.cube(suffix+'_block',(cx,cy,6.1),dims,material,.45)
        coords={}
        for i,label in enumerate(labels):
            px=x+i*delta[0];py=y+i*delta[1]
            self.cyl(suffix+'_screw',(px,py,10.7),1.7,.45,'silver',vertices=24)
            self.cube(suffix+'_slot',(px,py,10.96),(2.5,.30,.08),'dark_metal',.01)
            if along=='Y':
                self.cube(suffix+'_wire_opening',(px-4.03,py,5.6),(.10,2.6,2.8),'black',.03)
                self.text(suffix+'_terminal_'+str(i),label,(px+5.0,py,1.7),1.0,align='LEFT')
            else:
                self.cube(suffix+'_wire_opening',(px,py-4.03,5.6),(2.6,.10,2.8),'black',.03)
                self.text(suffix+'_terminal_'+str(i),label,(px,py+5.4,1.7),1.0)
            coords[label]=(px,py,10.95)
        return coords

    def finish(self, bbox, note, extra=None):
        self.root.location = self.origin
        self.root['dimension_note'] = note
        self.root['bbox_width_depth_height_mm'] = list(bbox)
        model={'root':self.root,'collection':self.collection,'objects':self.objects,
               'ports_local':dict(self.ports),'bbox_mm':tuple(bbox),
               'dimension_source':'approx','dimension_note':note}
        if extra: model.update(extra)
        model['ports'] = world_ports(model)
        return model

    def shift(self, delta):
        """Recenter geometry and ports together before setting the assembly origin."""
        delta = Vector(delta)
        for obj in self.objects:
            obj.location += delta
        self.ports = {key:tuple(Vector(point)+delta) for key,point in self.ports.items()}


def world_ports(model):
    """Refresh all port coordinates after moving/rotating the assembly root."""
    bpy.context.view_layer.update()
    return {key:tuple(model['root'].matrix_world @ Vector(point))
            for key,point in model['ports_local'].items()}


def _hc(b):
    b.pcb(45,20)
    for x in (-11.5,11.5):
        b.cyl('ultrasonic_can',(x,1,7.5),8,11.8,'silver')
        b.cyl('transducer_dark_face',(x,1,13.45),6.7,.30,'dark_metal')
        b.ring('rolled_aluminium_rim',(x,1,13.6),7.3,.6,'silver')
        for v in (-4,-2,0,2,4):
            extent=math.sqrt(6.4**2-v*v)
            b.rod('transducer_grille',(x-extent,1+v,13.66),(x+extent,1+v,13.66),.12,'silver')
        b.mount(x*1.75,-7.0,radius=.8)
    b.text('model','HC-SR04',(0,-4.0,1.67),1.5)
    pins=b.header('signal_header',4,(-3.81,-8.0,1.6),labels=['VCC','TRIG','ECHO','GND'])
    for k,p in zip(['VCC','TRIG','ECHO','GND'],pins):b.ports[k]=p
    b.ports.update(signal=(0,-8,7.1),power=pins[0])
    return b.finish((45,20,14.3),'Approximate HC-SR04 appearance; maker/revision not identified.')


def _tof(b,long):
    width,depth=(18,25.4) if long else (13,18)
    b.pcb(width,depth,'pcb_purple')
    if long:
        for y in (-10.4,10.4):b.mount(5.0,y,radius=1.35)
        labels=['VIN','GND','SCL','SDA','GPIO1','XSHUT']
    else:
        b.mount(3.2,5.2,radius=1.25)
        labels=['VIN','GND','SCL','SDA']
        for y in (-1.5,1.2):
            b.cyl('unassigned_side_pad',(5.1,y,1.68),.65,.08,'gold',vertices=20)
    pins=b.header('i2c_header',len(labels),(-width/2+1.65,(len(labels)-1)*1.27,1.6),'Y')
    for key,p in zip(labels,pins):b.ports[key]=p
    sensor_x=4 if long else 2.8
    b.cube('sensor_package',(sensor_x,-.3,2.25),(4.4,2.4,1.1),'black',.14)
    for dx in (-1.15,1.15):
        b.cyl('optical_window',(sensor_x+dx,-.3,2.85),.55,.08,'dark_metal',vertices=24)
        b.cyl('optical_reflection',(sensor_x+dx+.13,-.42,2.90),.14,.04,'cyan',vertices=16)
    b.cube('voltage_regulator',(sensor_x,-4,2),(1.5,2.0,.8),'black',.08)
    for y in (-6.0,3.1):b.cube('chip_resistor',(sensor_x,y,1.9),(1.6,.8,.5),'silver',.06)
    b.text('model','TOF1 / 6P' if long else 'TOF2 / 4P',(1.5,8.2 if long else -6.9,1.68),1.05)
    for label,p in zip(labels,pins):
        b.text('silk_'+label,label,(p[0]+1.6,p[1],1.69),.73,align='LEFT')
    b.ports.update(signal=(-width/2+1.65,0,7.1),power=pins[0])
    return b.finish((width,depth,7.8),'Approximate purple breakout from user photo; populated IC / VIN limits not inferred.')


def _relay(b,large):
    if large:
        b.pcb(50,33,'pcb_red')
        b.cube('relay_main',(1.5,0,12.2),(27,29,21.2),'black',1.0)
        b.cube('relay_step',(15.9,6,12.2),(4.4,17,21.2),'black',.65)
        b.text('relay_brand','SONGLE',(1.3,7.0,22.85),2.8)
        b.text('relay_model','SLA-05VDC-SL-C',(1.4,1.6,22.85),1.45)
        b.text('relay_role','K1 / 5V COIL',(1.4,-4.0,22.85),1.65)
        ctrl=b.terminal('control',['DC+','DC-','IN'],-20,5.08)
        contacts=b.terminal('contacts',['NO','COM','NC'],21,5.08)
        for x,y in [(-22,-13),(-22,13),(22,-13),(22,13)]:b.mount(x,y,radius=1.25)
        for y in (-10,-13):b.cube('supply_shunt',(-18,y,4.2),(6,1.8,4),'relay_blue',.25)
        b.ports.update(ctrl)
        b.ports.update(contacts)
        b.ports.update(signal=(-20,0,11),power=ctrl['DC+'],contacts=(21,0,11),VCC=ctrl['DC+'],GND=ctrl['DC-'])
        return b.finish((50,33,23),'Photo-informed large SLA module, black relay requested; outside size approximate.')
    b.pcb(43,17)
    b.cube('relay_can',(-1.5,0,8.8),(19,15,14.4),'relay_blue',.8)
    b.text('relay_brand','JQC3F-05VDC-C',(-1.8,3,16.07),1.25)
    b.text('relay_role','K2 / HW-307',(-1.8,-2.3,16.07),1.2)
    contacts=b.terminal('contacts',['NO','COM','NC'],-17,5.08)
    pins=b.header('control',3,(18.8,2.54,1.6),'Y')
    for key,p in zip(['IN','GND','VCC'],pins):b.ports[key]=p
    b.ports.update(contacts)
    b.ports.update(signal=(18.8,0,7.1),power=pins[2],contacts=(-17,0,11))
    for y,c in ((6.6,'red'),(-6.6,'green')):
        b.cyl('indicator_led',(18.7,y,3.3),1.3,2.8,c,vertices=24)
    for key,p in zip(['IN','GND','VCC'],pins):
        b.text('control_'+key,key,(14.4,p[1],1.71),.8)
    b.text('module_silk','HW-307',(0,-7.2,1.71),1.0)
    return b.finish((43,17,16.5),'Approximate HW-307 module; IN/GND/VCC order follows user photograph.')


def _lcd(b):
    b.pcb(89,58,z=4.5)
    b.cube('back_metal',(0,0,6.2),(84,54,1.8),'silver',.6)
    b.cube('black_bezel',(0,0,7.4),(83,53,1.8),'black',.6)
    b.cube('glass_base',(0,0,8.37),(76,50.7,.25),'screen',.25)
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0,0,8.53))
    screen = b.own(bpy.context.object,'Screen','screen')
    screen.name = 'LCD_Screen'
    screen.dimensions = (74,49.333333,0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    b.text('front_size','3.5 inch TFT',(0,-26.8,5.36),1.4)
    # Separate native shield header groups, not an invented native 1x16 connector.
    groups = [(-39,12,['LCD_RST','LCD_CS','LCD_RS','LCD_WR','LCD_RD']),
              (-39,-10,['GND','5V','3V3']),
              (39,14,['LCD_D2','LCD_D3','LCD_D4','LCD_D5','LCD_D6','LCD_D7']),
              (39,-9,['LCD_D0','LCD_D1','SD_SS','SD_DI','SD_DO','SD_SCK'])]
    for x,start_y,labels in groups:
        for i,label in enumerate(labels):
            y=start_y-i*2.54
            b.cube(label+'_back_header',(x,y,2.2),(2.54,2.54,2.5),'yellow',.08)
            b.cube(label+'_back_pin',(x,y,1.9),(.64,.64,3.8),'gold',.02)
            b.ports[label]=(x,y,0)
    b.cube('back_SD_socket',(0,-18,2.45),(16,16,1.6),'silver',.3)
    for y in (3.5,12):b.cube('back_74HC245',(0,y,2.45),(6.5,5.5,1.6),'black',.18)
    b.cube('back_AMS1117',(-15,-11,2.5),(6.5,7,1.7),'black',.15)
    b.ports.update(signal=(0,-30,3.0),power=b.ports['5V'],lcd_control=(-39,5,1.0),lcd_data=(39,5,1.0))
    return b.finish((89,60,8.6),'3.5-inch shield photo-informed model; outline and native header locations approximate.',{'bundle_anchor_is_schematic':True,'screen_object':screen})


def _psu(b):
    # Nominal enclosure proportions only; no implication of mounting-hole approval.
    b.cube('base',(0,0,.65),(129,98,1.3),'silver',.55)
    b.cube('main_cover',(0,7.5,20),(129,83,36),'silver',.6)
    for x in (-64,64):b.cube('front_side_wall',(x,-41,7),(1.0,16,13),'silver',.2)
    # Dark vent recesses model the perforated lid without hundreds of boolean cuts.
    for row in range(8):
        for col in range(13):
            x=-57+col*9.3+(4.65 if row%2 else 0)
            if x>59:continue
            y=-11+row*7.8
            b.cyl('vent_opening',(x,y,38.08),2.25,.16,'dark_metal',vertices=20)
    b.cube('rating_plate',(0,-25.2,38.2),(91,16,.16),'white',.2)
    b.cube('brand_red',(-34,-25.2,38.31),(18,13,.05),'red',.1)
    b.text('brand','MW',(-34,-25,38.36),5.4)
    b.text('model','MEAN WELL  D-50B',(9,-21.9,38.36),3.5,'black')
    b.text('outputs','5V 6A  /  24V 1A',(9,-27.9,38.36),2.8,'black')
    labels=['L','N','FG','24V','COM','COM','5V']
    for i,label in enumerate(labels):
        x=-47+i*9.5
        b.cube('terminal_base_'+str(i),(x,-43,5.5),(9.3,10.5,8.6),'black',.3)
        b.cyl('terminal_screw_'+str(i),(x,-43,10.1),2.45,.65,'silver',vertices=24)
        b.cube('terminal_slot_'+str(i),(x,-43,10.47),(3.7,.40,.12),'dark_metal',.01)
        b.text('terminal_label_'+str(i),str(i+1)+' '+label,(x,-35.7,12),1.5,'black')
        key=label if label!='COM' else ('COM1' if i==4 else 'COM2')
        b.ports[key]=(x,-47.5,7.5)
    b.cyl('power_led',(29,-43,4),1.65,3,'green',vertices=24)
    b.cube('adjust_pot',(43,-43,5),(6,6,5),'relay_blue',.3)
    b.cyl('adjust_screw',(43,-43,7.7),1.8,.5,'silver',vertices=24)
    b.ports.update(power=(-9,-47.5,7.5),signal=(-9,-47.5,7.5),GND=b.ports['COM1'],COM=b.ports['COM1'],PE=b.ports['FG'])
    return b.finish((129,98,38.4),'Nominal D-50 enclosure appearance 129 x 98 x 38; terminal appearance/layout simplified; not mounting CAD.')


def _motor(b):
    b.cyl('motor_body',(11,0,18.5),18.5,40,'silver','X',64)
    b.cyl('rear_cap',(34,0,18.5),18.2,6,'black','X',64)
    b.cyl('gearbox',(-21,0,18.5),18.5,24,'gold','X',64)
    b.cyl('gearbox_front',(-34,0,18.5),18.5,2,'silver','X',64)
    b.cyl('output_shaft',(-43.5,0,18.5),3,17,'silver','X',36)
    b.cube('shaft_flat',(-44.5,2.9,18.5),(12,.5,3),'dark_metal',.03)
    for theta in (0,math.pi/2,math.pi,3*math.pi/2):
        y=14*math.cos(theta);z=18.5+14*math.sin(theta)
        b.cyl('gearbox_screw',(-35.2,y,z),1.7,.8,'dark_metal','X',20)
    for y in (-7,7):b.cube('power_tab',(39,y,18.5),(6,2.8,.6),'gold',.08)
    b.text('model','JGB37 / 24V',(6,0,37.2),2.5,'black')
    b.ports.update({'MOTOR+':(42,-7,18.5),'MOTOR-':(42,7,18.5),'power':(42,0,18.5),'motor':(42,0,18.5),'shaft':(-52,0,18.5)})
    b.shift((5,0,0))
    return b.finish((94,37,37.3),'Conceptual 37-mm gearmotor for JGB37-555-2460; no exact purchased mechanical drawing available.')


def _blower(b):
    # Photo-informed volute, outlet, rear motor and front guard, not a cube proxy.
    b.cyl('volute',(-6,0,104),98,94,'black','Y',96)
    b.cyl('front_plate',(-6,-48.5,104),99.5,3,'dark_metal','Y',96)
    b.cube('tangential_outlet',(50,0,178),(90,96,82),'black',2)
    b.cube('outlet_mouth',(50,-49.0,180),(77,1.5,62),'dark_metal',1.0)
    for z in range(154,207,7):b.cube('outlet_louvre',(50,-50.1,z),(74,1.2,1.1),'silver',.1)
    b.cyl('intake_dark',(-6,-50.5,104),71,2,'black','Y',72)
    for radius in (18,29,40,51,62,72):b.ring('intake_guard_ring',(-6,-53,104),radius,.65,'silver','Y')
    for angle in [i*math.pi/4 for i in range(4)]:
        dy=72*math.cos(angle);dz=72*math.sin(angle)
        b.rod('intake_guard_spoke',(-6-dy,-53.1,104-dz),(-6+dy,-53.1,104+dz),.65,'silver')
    b.cyl('rear_motor',(0,96,104),59,98,'black','Y',64)
    b.cyl('rear_end_cap',(0,151,104),60,12,'black','Y',64)
    for angle in [i*math.pi/9 for i in range(18)]:
        x=60*math.cos(angle);z=104+60*math.sin(angle)
        b.cube('motor_cooling_fin',(x,100,z),(2.0,85,2.0),'dark_metal',.3)
    for x in (-55,55):
        b.cube('mounting_foot',(x,14,5),(35,75,8),'dark_metal',1.0)
        for y in (-8,36):
            b.cyl('foot_fixing',(x,y,9.3),3.0,.5,'black',vertices=24)
    b.cube('terminal_box',(61,104,102),(30,40,30),'black',1.5)
    b.text('model','150FLJ7-1W2',(43,0,220.0),7,'white')
    b.text('role','110VAC BLOWER',(43,-16,220.0),5,'white')
    b.ports.update(power=(76,98,94),AC=(76,98,94),signal=(76,98,94))
    b.shift((5.25,-51.5,-1))
    return b.finish((211,213,220),'Photo-informed 150FLJ-series blower; listing drawing only, not measured mounting model.')


def build_external(name, origin=(0,0,0), materials=None):
    """Build one editable device, centred in XY and based at Z=0.

    Parent the whole assembly by using returned ``root``. ``ports`` contains
    world-space values at creation; call ``world_ports`` after a transform.
    ``signal``, ``power`` and ``contacts`` are convenient bundle anchors;
    named pins are also supplied. A bundle anchor is conceptual, not a claim
    that a module has a single combined physical connector.
    """
    if name not in DEVICE_TYPES:
        raise ValueError('Unknown external device %r; choose %r' % (name,DEVICE_TYPES))
    b=_Builder(name,origin,materials)
    if name=='HC_SR04':return _hc(b)
    if name=='TOF1':return _tof(b,True)
    if name=='TOF2':return _tof(b,False)
    if name=='K1':return _relay(b,True)
    if name=='K2':return _relay(b,False)
    if name=='LCD':return _lcd(b)
    if name=='D50B':return _psu(b)
    if name=='MOTOR24':return _motor(b)
    if name=='BLOWER110':return _blower(b)
