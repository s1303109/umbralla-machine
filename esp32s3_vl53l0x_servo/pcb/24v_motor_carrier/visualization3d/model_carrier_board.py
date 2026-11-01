"""Inspectable carrier/ESP32 appearance model. One Blender unit is one mm.

The mechanical anchor positions come from the audited PCB snapshot. The three
power headers optionally show the user's requested 2.54 mm variant; this is a
visual proposal, not a rewrite of the KiCad board or an electrical approval.
"""
from pathlib import Path
import hashlib
import json
import math
import re

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
SNAPSHOT = PROJECT / 'reports/pre_fabrication_2026-10-31/geometry_snapshot.json'


def _material(key, color, metallic=0.0, roughness=0.42, materials=None):
    if materials and key in materials:
        return materials[key]
    name = 'CarrierMaterial_' + key
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*color, 1)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get('Principled BSDF')
        bsdf.inputs['Base Color'].default_value = (*color, 1)
        bsdf.inputs['Metallic'].default_value = metallic
        bsdf.inputs['Roughness'].default_value = roughness
    return mat


class Builder:
    def __init__(self, collection, root, materials):
        self.collection = collection
        self.root = root
        self.m = materials

    def object(self, name, mesh, mat=None, parent=None):
        ob = bpy.data.objects.new(name, mesh)
        self.collection.objects.link(ob)
        ob.parent = parent or self.root
        if mat:
            ob.data.materials.append(mat)
        return ob

    def empty(self, name, parent=None):
        return self.object(name, None, parent=parent)

    def mesh(self, name, vertices, faces, mat, parent=None):
        mesh = bpy.data.meshes.new(name + '_mesh')
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        return self.object(name, mesh, mat, parent)

    def box(self, name, center, size, mat, parent=None, bevel=0):
        x, y, z = center
        a, b, c = [s / 2 for s in size]
        vs = [(x+u*a, y+v*b, z+w*c) for u,v,w in
              [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
               (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]]
        fs = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),
              (2,3,7,6),(3,0,4,7)]
        ob = self.mesh(name, vs, fs, mat, parent)
        if bevel:
            mod = ob.modifiers.new('Small real-world edge radius', 'BEVEL')
            mod.width = bevel
            mod.segments = 2
        return ob

    def cyl(self, name, center, radius, depth, mat, axis=(0,0,1), parent=None,
            vertices=24, radius2=None):
        direction = Vector(axis).normalized()
        quat = Vector((0,0,1)).rotation_difference(direction)
        radius2 = radius if radius2 is None else radius2
        vs=[]
        for zz, rr in [(-depth/2, radius),(depth/2,radius2)]:
            for i in range(vertices):
                a=2*math.pi*i/vertices
                p=quat @ Vector((rr*math.cos(a),rr*math.sin(a),zz))
                vs.append(tuple(Vector(center)+p))
        fs=[tuple(reversed(range(vertices))),tuple(range(vertices,vertices*2))]
        fs += [(i,(i+1)%vertices,(i+1)%vertices+vertices,i+vertices)
               for i in range(vertices)]
        ob=self.mesh(name,vs,fs,mat,parent)
        for face in ob.data.polygons[2:]:
            face.use_smooth=True
        return ob

    def ring(self,name,center,outer,inner,thick,mat,parent=None,n=24):
        x,y,z=center
        vs=[]
        for dz,rad in [(-thick/2,outer),(-thick/2,inner),
                       (thick/2,outer),(thick/2,inner)]:
            vs += [(x+rad*math.cos(i*2*math.pi/n),
                    y+rad*math.sin(i*2*math.pi/n),z+dz) for i in range(n)]
        fs=[]
        for i in range(n):
            j=(i+1)%n
            fs += [(i,j,n+j,n+i),(2*n+i,3*n+i,3*n+j,2*n+j),
                   (i,2*n+i,2*n+j,j),(n+i,n+j,3*n+j,3*n+i)]
        return self.mesh(name,vs,fs,mat,parent)

    def wire(self,name,points,radius,mat,parent=None):
        curve=bpy.data.curves.new(name+'_curve','CURVE')
        curve.dimensions='3D'
        curve.resolution_u=2
        curve.bevel_depth=radius
        curve.bevel_resolution=2
        curve.use_fill_caps=True
        spline=curve.splines.new('POLY')
        spline.points.add(len(points)-1)
        for p,co in zip(spline.points,points):
            p.co=(*co,1)
        return self.object(name,curve,mat,parent)

    def text(self,name,label,location,size,mat,parent=None,rotation=0):
        curve=bpy.data.curves.new(name+'_type','FONT')
        curve.body=label
        curve.size=size
        curve.extrude=0.008
        curve.align_x='CENTER'
        curve.align_y='CENTER'
        ob=self.object(name,curve,mat,parent)
        ob.location=location
        ob.rotation_euler[2]=rotation
        return ob

    def prism(self,name,points,zmin,zmax,mat,parent=None):
        # KiCad's downward Y turns its clockwise outline into an inward mesh
        # unless its winding is normalized before the drill boolean.
        signed=sum(points[i][0]*points[(i+1)%len(points)][1]-
                   points[(i+1)%len(points)][0]*points[i][1]
                   for i in range(len(points)))
        if signed<0:
            points=list(reversed(points))
        n=len(points)
        vs=[(x,y,zmin) for x,y in points]+[(x,y,zmax) for x,y in points]
        fs=[tuple(reversed(range(n))),tuple(range(n,2*n))]
        fs += [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
        return self.mesh(name,vs,fs,mat,parent)


def _female_header(b,ref,points,base_z,height=8.5,parent=None):
    """Each recess is open geometry, rather than a black painted square."""
    root=b.empty('Carrier_'+ref+'_female_header',parent)
    # Shared vertices/faces keep the 44-pin socket model light enough to render.
    vertices=[];faces=[]
    def box(center,size):
        x,y,z=center;a,c,e=[s/2 for s in size];start=len(vertices)
        vertices.extend([(x+u*a,y+v*c,z+w*e) for u,v,w in
                         [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
                          (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]])
        faces.extend(tuple(start+i for i in f) for f in
                     [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),
                      (2,3,7,6),(3,0,4,7)])
    cavity=1.16
    rail=(2.54-cavity)/2
    for i,(x,y) in enumerate(points):
        z=base_z+height/2
        box((x-2.54/2+rail/2,y,z),(rail,2.54,height))
        box((x+2.54/2-rail/2,y,z),(rail,2.54,height))
        box((x,y-2.54/2+rail/2,z),(cavity,rail,height))
        box((x,y+2.54/2-rail/2,z),(cavity,rail,height))
        b.box(ref+'_recess_bottom_%02d'%i,(x,y,base_z+height-2.3),
              (cavity,cavity,.14),b.m['cavity'],root)
        for side in (-1,1):
            b.box(ref+'_spring_contact_%02d_%s'%(i,side),
                  (x+side*.39,y,base_z+height-1.05),(.10,.53,1.65),
                  b.m['gold'],root)
        b.box(ref+'_solder_tail_%02d'%i,(x,y,base_z-1.75),
              (.42,.30,3.0),b.m['silver'],root)
        b.cyl(ref+'_solder_fillet_%02d'%i,(x,y,-.09),.58,.22,
              b.m['solder'],parent=root,vertices=12,radius2=.40)
    b.mesh(ref+'_black_socket_housing',vertices,faces,b.m['plastic'],root)
    return root


def _male_header(b,ref,points,base_z,shunt=False,parent=None):
    root=b.empty('Carrier_'+ref+'_jumper_pins',parent)
    for i,(x,y) in enumerate(points):
        b.box(ref+'_insulator_%02d'%i,(x,y,base_z+1.15),
              (2.54,2.54,2.3),b.m['plastic'],root,bevel=.08)
        b.box(ref+'_pin_%02d'%i,(x,y,base_z+1.5),(.64,.64,7.0),
              b.m['gold'],root,bevel=.025)
    if shunt and len(points)==2:
        x=sum(p[0] for p in points)/2;y=sum(p[1] for p in points)/2
        b.box(ref+'_removable_shunt',(x,y,base_z+4.6),
              (5.0,2.4,3.3),b.m['jumper'],root,bevel=.16)
        b.box(ref+'_shunt_top_grip',(x,y,base_z+6.35),
              (4.0,1.3,.25),b.m['plastic'],root,bevel=.06)
    return root


def _resistor(b,ref,points,base_z,colors,label):
    root=b.empty('Carrier_'+ref+'_axial_resistor')
    p0=Vector((*points[0],base_z+2.0));p1=Vector((*points[1],base_z+2.0))
    axis=(p1-p0).normalized();center=(p0+p1)/2
    b.cyl(ref+'_6mm_body',center,1.18,6.0,b.m['resistor_body'],axis,root,
          vertices=24)
    # Distinct four-band values, including a separated tolerance band.
    for i,(offset,color) in enumerate(zip([-2.05,-1.10,-.15,1.85],colors)):
        b.cyl(ref+'_band_'+str(i),center+axis*offset,1.205,.40,
              b.m[color],axis,root,vertices=24)
    for idx,p in enumerate([p0,p1]):
        sign=-1 if idx==0 else 1
        end=center+axis*(sign*3.0)
        knee=p-axis*(sign*.12)
        b.wire(ref+'_formed_lead_'+str(idx),
               [tuple(end),tuple(knee),(p.x,p.y,base_z-.2),
                (p.x,p.y,-1.8)],.25,b.m['silver'],root)
    root['body_mm_approx']=6.0
    root['resistance']=label
    return root


def _diode(b,points,base_z):
    root=b.empty('Carrier_D1_GW_1N5408')
    k=Vector((*points['K'],base_z+3.05));a=Vector((*points['A'],base_z+3.05))
    center=(a+k)/2;axis=(a-k).normalized()
    b.cyl('D1_DO27_body',center,2.65,9.3,b.m['diode'],axis,root,
          vertices=32)
    b.cyl('D1_cathode_band_K',center-axis*3.55,2.67,.90,
          b.m['cathode_band'],axis,root,vertices=32)
    for name,p,sign in [('K',k,-1),('A',a,1)]:
        end=center+axis*(sign*4.65)
        b.wire('D1_'+name+'_thick_lead',
               [tuple(end),tuple(p),(p.x,p.y,base_z-0.4),(p.x,p.y,-2)],
               .62,b.m['silver'],root)
    b.text('D1_body_marking','1N5408',
           (center.x,center.y,center.z+2.69),.88,b.m['white'],root)
    return root


def _transistor(b,points,base_z):
    root=b.empty('Carrier_Q2_S9014_C331')
    p=points['B'];cx,cy=p
    # TO-92 D-shaped body; flat face points toward the front (-Y).
    outline=[(cx-2.25,cy-.70),(cx+2.25,cy-.70)]
    for i in range(17):
        a=math.pi*i/16
        outline.append((cx+2.25*math.cos(a),cy+.70+2.25*math.sin(a)))
    body_bottom=base_z+3.2
    b.prism('Q2_TO92_D_body',outline,body_bottom,body_bottom+4.5,
            b.m['diode'],root)
    for i,name in enumerate(['E','B','C']):
        x,y=points[name]
        topx=cx+(i-1)*1.27
        b.wire('Q2_'+name+'_formed_lead',
               [(topx,cy,body_bottom+.08),(topx,cy,base_z+2.4),
                (x,y,base_z+.9),(x,y,-1.7)],.23,b.m['silver'],root)
    b.text('Q2_body_top_label','S9014',(cx,cy+.6,body_bottom+4.51),
           .70,b.m['white'],root)
    b.text('Q2_body_second_label','C331',(cx,cy+1.4,body_bottom+4.51),
           .62,b.m['white'],root)
    root['pin_order_status']='E/B/C function mapping; actual part must be verified'
    return root


def _usb_c(b,name,x,y,z,parent):
    # Opening at the left PCB edge. Five shell pieces leave an actual recess.
    metal=b.m['silver'];black=b.m['cavity']
    b.box(name+'_roof',(x+3.2,y,z+2.65),(7.0,8.7,.35),metal,parent,.12)
    b.box(name+'_floor',(x+3.2,y,z+.17),(7.0,8.7,.34),metal,parent,.10)
    for side in (-1,1):
        b.box(name+'_side_'+str(side),(x+3.2,y+side*4.18,z+1.40),
              (7.0,.34,2.5),metal,parent,.10)
    b.box(name+'_rear',(x+6.5,y,z+1.4),(.25,8.6,2.5),metal,parent)
    b.box(name+'_deep_opening',(x+.05,y,z+1.4),(.12,7.8,1.85),black,parent)
    b.box(name+'_tongue',(x-.04,y,z+1.18),(.25,6.05,.49),
          b.m['plastic'],parent)
    for i in range(10):
        b.box(name+'_contact_'+str(i),(x-.185,y-2.65+i*.59,z+1.46),
              (.13,.20,.07),b.m['gold'],parent)


def _devboard(b,a1,base_z,xy_transform):
    """YD board with a separate root so the complete board can be lifted."""
    root=b.empty('ESP32_Devboard_LiftRoot')
    props=a1['bounds_by_layer_mm']['F.Fab']
    corners=[xy_transform(props[0],props[1]),xy_transform(props[2],props[3])]
    xmin=min(p[0] for p in corners);xmax=max(p[0] for p in corners)
    ymin=min(p[1] for p in corners);ymax=max(p[1] for p in corners)
    cx=(xmin+xmax)/2;cy=(ymin+ymax)/2
    dev_bottom=base_z+8.5+2.54
    dev_top=dev_bottom+1.6
    b.box('ESP32_Black_Development_PCB',(cx,cy,dev_bottom+.8),
          (57.15,27.94,1.6),b.m['dev_pcb'],root,bevel=.18)
    # The module antenna PCB extends past the black development board.
    shield_length=19.26
    module_start=xmax-shield_length
    module_end=xmax+6.24
    b.box('ESP32_WROOM_Module_Substrate',
          ((module_start+module_end)/2,cy,dev_top+.35),
          (module_end-module_start,18,.7),b.m['module_pcb'],root,.12)
    b.box('ESP32_WROOM_Metal_Shield',
          ((module_start+xmax)/2,cy,dev_top+1.85),
          (shield_length,17.6,2.55),b.m['silver'],root,.35)
    for yy in [-8.8,8.8]:
        b.box('ESP32_Shield_Side_Solder_'+str(yy),
              ((module_start+xmax)/2,cy+yy,dev_top+.35),
              (shield_length,.35,.4),b.m['solder'],root)
    # Gold meander antenna on the projecting module PCB.
    path=[(xmax+.65,cy-6.8,dev_top+.74)]
    for i in range(5):
        xx=xmax+.8+i*1.05
        y1=cy-6.8 if i%2==0 else cy+6.8
        y2=cy+6.8 if i%2==0 else cy-6.8
        path.extend([(xx,y1,dev_top+.74),(xx,y2,dev_top+.74)])
    b.wire('ESP32_Gold_Meander_Antenna',path,.18,b.m['gold'],root)
    b.text('ESP32_RF_shield_label','ESP32-S3',
           ((module_start+xmax)/2,cy+1.8,dev_top+3.15),1.65,b.m['dark_ink'],root)
    b.text('ESP32_RF_shield_model','WROOM-1 N16R8',
           ((module_start+xmax)/2,cy-.5,dev_top+3.15),.85,b.m['dark_ink'],root)
    b.text('ESP32_RF_shield_cert','WiFi  +  BT   FCC',
           ((module_start+xmax)/2,cy-3.0,dev_top+3.15),.72,b.m['dark_ink'],root)
    for idx,pad in enumerate(a1['pads']):
        x,y=xy_transform(*pad['position_mm'])
        b.box('ESP32_Male_Pin_'+str(idx),(x,y,dev_bottom-1.4),
              (.64,.64,8.0),b.m['gold'],root,.025)
        b.box('ESP32_Header_Spacer_'+str(idx),(x,y,dev_bottom-1.27),
              (2.54,2.3,2.54),b.m['plastic'],root,.06)
        b.ring('ESP32_Solder_Pad_'+str(idx),(x,y,dev_top+.03),
               .75,.34,.06,b.m['gold'],root,n=16)
        b.cyl('ESP32_Pin_Solder_'+str(idx),(x,y,dev_top+.13),
              .48,.16,b.m['solder'],parent=root,vertices=12)
    _usb_c(b,'ESP32_USB_UART',xmin-.35,cy-6.0,dev_top,root)
    _usb_c(b,'ESP32_USB_OTG',xmin-.35,cy+6.0,dev_top,root)
    b.text('ESP32_USB_UART_silk','UART',(xmin+8.2,cy-6,dev_top+.035),
           .74,b.m['white'],root,rotation=math.pi/2)
    b.text('ESP32_USB_OTG_silk','USB',(xmin+8.2,cy+6,dev_top+.035),
           .74,b.m['white'],root,rotation=math.pi/2)
    # Reset/boot pushbuttons and their metal lids.
    for label,xx,yy in [('RST',xmin+25,cy-7),('BOOT',xmin+25,cy+7)]:
        b.box('ESP32_'+label+'_switch_base',(xx,yy,dev_top+.5),
              (4.4,3.5,.9),b.m['plastic'],root,.12)
        b.box('ESP32_'+label+'_switch_lid',(xx,yy,dev_top+1.0),
              (3.9,3.1,.25),b.m['silver'],root,.12)
        b.cyl('ESP32_'+label+'_button',(xx,yy,dev_top+1.45),
              1.15,.8,b.m['plastic'],parent=root,vertices=20)
        b.text('ESP32_'+label+'_silk',label,(xx,yy-2.5,dev_top+.04),
               .78,b.m['white'],root)
    b.box('ESP32_CH343_USB_serial_IC',(xmin+14.5,cy+4.8,dev_top+.65),
          (4.0,4.4,1.15),b.m['diode'],root,.12)
    for side in (-1,1):
        for i in range(5):
            b.box('ESP32_CH343_IC_leg_%s_%s'%(side,i),
                  (xmin+14.5+side*2.3,cy+3.2+i*.8,dev_top+.22),
                  (.85,.30,.15),b.m['silver'],root)
    b.box('ESP32_LDO_regulator',(xmin+18.7,cy-4.5,dev_top+.65),
          (4.0,3.0,1.15),b.m['diode'],root,.14)
    b.cyl('ESP32_Electrolytic_cap',(xmin+23,cy,dev_top+1.5),2.0,3,
          b.m['capacitor'],parent=root,vertices=24)
    b.cyl('ESP32_Cap_aluminum_lid',(xmin+23,cy,dev_top+3.03),1.8,.10,
          b.m['silver'],parent=root,vertices=24)
    b.wire('ESP32_cap_vent_a',[(xmin+21.8,cy,dev_top+3.1),
                              (xmin+24.2,cy,dev_top+3.1)],.045,
           b.m['dark_ink'],root)
    b.box('ESP32_WS2812_RGB_LED',(xmin+29,cy,dev_top+.6),
          (2.1,2.1,1.1),b.m['white'],root,.14)
    b.box('ESP32_RGB_LED_lens',(xmin+29,cy,dev_top+1.21),
          (1.35,1.35,.17),b.m['led_green'],root,.14)
    # Discrete SMD bodies/caps, with plated end terminations.
    for i in range(23):
        xx=xmin+10.5+(i%7)*3.2;yy=cy-9.2+(i//7)*5.2
        if 19 < xx-xmin < 27 and abs(yy-cy)<3:
            continue
        b.box('ESP32_SMD_%02d'%i,(xx,yy,dev_top+.29),
              (1.35,.72,.49),b.m['smd_body'] if i%3 else b.m['tan'],root,.04)
        for side in (-1,1):
            b.box('ESP32_SMD_%02d_end_%s'%(i,side),
                  (xx+side*.56,yy,dev_top+.30),(.26,.76,.50),
                  b.m['silver'],root)
    b.text('ESP32_Board_ID','YD-ESP32-S3',
           (xmin+31,cy-10.7,dev_top+.04),1.12,b.m['white'],root)
    b.text('ESP32_Board_revision','TYPE-A V1.5',
           (xmin+31,cy+10.7,dev_top+.04),.95,b.m['white'],root)
    root['dimensions_status']='OEM nominal board dimensions; detailed component shapes are appearance models'
    return root


def build_carrier(materials=None, origin=(0,0,0), requested_power_headers=True):
    """Build and return the carrier, component roots, labels and cable ports.

    All returned ports are world coordinates. The unrotated board is x=0..91.44,
    y=0..76.20 relative to ``origin``; its bottom is z=0 and top is z=1.6.
    ``devboard_root`` can be translated on local Z to render an exploded view.
    """
    materials=materials or {}
    d=json.loads(SNAPSHOT.read_text())
    current=PROJECT/'esp32s3_24v_carrier.kicad_pcb'
    live_sha=hashlib.sha256(current.read_bytes()).hexdigest() if current.exists() else None
    collection=bpy.data.collections.new('Carrier_Assembly')
    bpy.context.scene.collection.children.link(collection)
    root=bpy.data.objects.new('CarrierRoot',None)
    collection.objects.link(root)
    root.location=origin
    colors={
        'pcb_green':((.025,.235,.13),.15,.36),
        'pcb_edge':((.28,.39,.18),.05,.65),
        'white':((.94,.965,.91),0,.48),
        'silver':((.66,.70,.74),.86,.27),
        'solder':((.53,.58,.61),.85,.34),
        'gold':((.83,.55,.12),.82,.28),
        'plastic':((.022,.026,.031),.04,.39),
        'cavity':((.005,.006,.008),0,.70),
        'resistor_body':((.70,.54,.32),0,.58),
        'diode':((.055,.060,.065),.05,.45),
        'cathode_band':((.67,.68,.68),.25,.46),
        'brown':((.25,.085,.025),0,.55),
        'green':((.03,.32,.13),0,.55),
        'red':((.65,.025,.025),0,.5),
        'yellow':((.95,.63,.015),0,.5),
        'violet':((.45,.06,.48),0,.5),
        'orange':((.95,.22,.015),0,.5),
        'black':((.015,.012,.012),0,.6),
        'jumper':((.11,.21,.42),0,.4),
        'dev_pcb':((.035,.045,.047),.10,.44),
        'module_pcb':((.16,.17,.105),.10,.46),
        'dark_ink':((.06,.07,.08),0,.56),
        'capacitor':((.20,.23,.27),.25,.40),
        'led_green':((.04,.75,.32),.10,.27),
        'smd_body':((.04,.04,.04),.05,.52),
        'tan':((.60,.40,.21),0,.52),
        'trace':((.03,.285,.155),.20,.30),
    }
    mats={k:_material(k,*v,materials=materials) for k,v in colors.items()}
    b=Builder(collection,root,mats)
    xmin,ymin,xmax,ymax=d['outline_bbox_mm']
    def xy(x,y):return x-xmin,ymax-y
    base_z=d['thickness_mm']
    parts={c['ref']:c for c in d['components']}
    locations={}
    for ref,c in parts.items():
        pads=c['pads']
        coords=[xy(*p['position_mm']) for p in pads]
        if requested_power_headers and ref in ('J1','J8','J9'):
            center=(sum(p[0] for p in coords)/len(coords),
                    sum(p[1] for p in coords)/len(coords))
            coords=[(center[0]+(i-(len(coords)-1)/2)*2.54,center[1])
                    for i in range(len(coords))]
        locations[ref]=coords
    board=b.prism('Carrier_Green_PCB_91p44x76p20',
                  [xy(x,y) for x,y in d['outline_polygon_mm']],0,base_z,
                  mats['pcb_green'])
    # Drill all PTH/NPTH holes in one boolean. These are visible true openings.
    cutters=[]
    for ref,c in parts.items():
        for i,(pad,point) in enumerate(zip(c['pads'],locations[ref])):
            drill=pad['drill_mm'][0]
            if requested_power_headers and ref in ('J1','J8','J9'):
                drill=1.0
            cutters.append(b.cyl('tmp_carrier_drill_%s_%d'%(ref,i),
                                  (*point,base_z/2),drill/2,base_z+2,
                                  mats['cavity'],vertices=16))
    bpy.ops.object.select_all(action='DESELECT')
    for ob in cutters:ob.select_set(True)
    bpy.context.view_layer.objects.active=cutters[0]
    bpy.ops.object.join()
    cutter=bpy.context.object
    bpy.context.view_layer.objects.active=board
    mod=board.modifiers.new('All physical through holes','BOOLEAN')
    mod.operation='DIFFERENCE';mod.solver='EXACT';mod.object=cutter
    try:
        bpy.ops.object.modifier_apply(modifier=mod.name)
    except RuntimeError:
        # Keep a live modifier if a particular Blender version defers evaluation.
        cutter.hide_render=True;cutter.hide_set(True)
    else:
        bpy.data.objects.remove(cutter,do_unlink=True)
    components={};labels={};ports={};port_labels={};port_nets={}
    header_refs=['J1','J2','J3','J4','J5','J6','J7','J8','J9']
    for ref,c in parts.items():
        points=locations[ref]
        for i,(pad,point) in enumerate(zip(c['pads'],points)):
            if pad['kind']!='thru_hole':continue
            diameter=min(pad['size_mm']);drill=pad['drill_mm'][0]
            if requested_power_headers and ref in ('J1','J8','J9'):
                diameter=1.8;drill=1.0
            for z in (base_z+.025,-.025):
                b.ring('Carrier_%s_pad_%02d_%s'%(ref,i,'top' if z>0 else 'bottom'),
                       (*point,z),diameter/2,drill/2,.05,mats['gold'],n=20)
        center=(sum(p[0] for p in points)/len(points),
                sum(p[1] for p in points)/len(points))
        if ref in header_refs:
            components[ref]=_female_header(b,ref,points,base_z)
            ports[ref]=[(origin[0]+x,origin[1]+y,origin[2]+base_z+8.5)
                        for x,y in points]
            port_labels[ref]=[p['pin'] for p in c['pads']]
            port_nets[ref]=[p.get('net') for p in c['pads']]
            labelxy=(center[0],center[1]-2.4)
        elif ref.startswith('JP'):
            components[ref]=_male_header(b,ref,points,base_z,shunt=(ref=='JP1'))
            labelxy=(center[0],center[1]+2.5)
        elif ref.startswith('R'):
            bands={
                'R1':(['brown','green','red','gold'],'1.5k'),
                'R2':(['yellow','violet','orange','gold'],'47k'),
                'R3':(['yellow','violet','red','gold'],'4.7k'),
                'R4':(['brown','black','orange','gold'],'10k'),
                'R5':(['red','black','orange','gold'],'20k'),
            }
            components[ref]=_resistor(b,ref,points,base_z,*bands[ref])
            labelxy=(center[0],center[1]-2.0)
        elif ref=='D1':
            mapping={p['pin']:pt for p,pt in zip(c['pads'],points)}
            components[ref]=_diode(b,mapping,base_z)
            labelxy=(center[0],center[1]-3.9)
            for name,pt in mapping.items():
                b.text('Carrier_D1_'+name+'_silk',name,
                       (pt[0],pt[1]+2.2,base_z+.055),.9,mats['white'])
        elif ref=='Q2':
            mapping={p['pin']:pt for p,pt in zip(c['pads'],points)}
            components[ref]=_transistor(b,mapping,base_z)
            labelxy=(center[0],center[1]-2.4)
            for name,pt in mapping.items():
                b.text('Carrier_Q2_'+name+'_silk',name,
                       (pt[0],pt[1]-1.25,base_z+.055),.65,mats['white'])
        elif ref.startswith('H'):
            components[ref]=b.empty('Carrier_'+ref+'_NPTH_mounting_hole')
            b.ring('Carrier_'+ref+'_white_mount_outline',
                   (*points[0],base_z+.035),2.15,2.03,.04,mats['white'])
            labelxy=(center[0]+3.0,center[1])
        else:
            labelxy=(center[0],center[1]-2.0)
        if ref!='A1':
            labels[ref]=(origin[0]+labelxy[0],origin[1]+labelxy[1],origin[2]+base_z+.06)
            b.text('Carrier_'+ref+'_reference',ref,
                   (*labelxy,base_z+.055),1.15,mats['white'])
    a1=parts['A1']
    a_points=locations['A1']
    socket_roots=[]
    for row in ('J1.','J2.'):
        pts=[pt for pad,pt in zip(a1['pads'],a_points) if pad['pin'].startswith(row)]
        socket_roots.append(_female_header(b,'A1_'+row.replace('.',''),pts,base_z))
    devroot=_devboard(b,a1,base_z,xy)
    components['A1']=devroot
    b.text('Carrier_A1_reference','A1 / ESP32-S3',
           (55.0,55.5,base_z+.05),1.30,mats['white'])
    labels['A1']=(origin[0]+55.0,origin[1]+55.5,origin[2]+base_z+.06)
    b.text('Carrier_model_ID','ESP32-S3 CARRIER',
           (18.5,5.0,base_z+.055),1.65,mats['white'])
    b.text('Carrier_dimension_silk','91.44 x 76.20 mm',
           (18.5,2.7,base_z+.055),1.0,mats['white'])
    # Function labels stay visible adjacent to their connector.
    descriptions={'J1':'5V  G  24V','J2':'LCD','J3':'TOF1','J4':'TOF2',
                  'J5':'HC-SR04','J6':'K1 CTRL','J7':'K2 CTRL',
                  'J8':'K2 COM / NO','J9':'MOTOR + / -'}
    for ref,label in descriptions.items():
        pts=locations[ref];cx=sum(p[0] for p in pts)/len(pts);cy=sum(p[1] for p in pts)/len(pts)
        yoff=3.25 if ref not in ('J3','J4','J7') else -4.1
        b.text('Carrier_'+ref+'_function',label,(cx,cy+yoff,base_z+.05),
               .83,mats['white'])
    root['source_snapshot_sha256']=d['sha256']
    root['live_pcb_matches_snapshot']=live_sha==d['sha256']
    root['power_headers_show_requested_2p54_variant']=requested_power_headers
    root['manufacturing_validation']='Appearance study only, not fabrication validation'
    root['units']='one Blender coordinate unit = one millimetre'
    return {'collection':collection,'root_object':root,'root':root,
            'devboard_root':devroot,'socket_roots':socket_roots,
            'component_roots':components,'ports':ports,
            'port_labels':port_labels,'port_nets':port_nets,
            'labels':labels,'bbox':((origin[0],origin[1],origin[2]),
                                   (origin[0]+91.44,origin[1]+76.2,origin[2]+22)),
            'board_dimensions_mm':(91.44,76.2,base_z),
            'source_sha':d['sha256'],'live_pcb_sha':live_sha,
            'source_matches_live':live_sha==d['sha256'],
            'requested_power_headers':requested_power_headers,
            'appearance_notes':[
                'Small components and socket heights are appearance estimates, not measured manufacturing dimensions.',
                'Power J1/J8/J9 use requested 2.54 mm geometry without modifying KiCad.',
                'JP2/JP3 remain open. JP1 has a detachable shunt for the external-supply arrangement.',
                'TO-92 E/B/C is functional modeling; actual physical pin order requires confirmation.',
            ]}
