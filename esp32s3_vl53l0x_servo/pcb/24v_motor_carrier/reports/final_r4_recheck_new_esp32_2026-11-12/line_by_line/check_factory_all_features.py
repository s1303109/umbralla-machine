#!/usr/bin/env python3
"""Reconstruct THIS released ZIP's positive Gerber copper, not PCB net labels.

Supports and validates the simple metric RS-274X subset actually used here:
circle/rectangle apertures, linear strokes, even/odd regions and X2 tags.
Unsupported geometry fails explicitly. Shapely circles use 96 segments/quadrant;
0.0005 mm contact tolerance accommodates circle approximation and coordinate
rounding, far below this board's 0.20 mm design clearance. This is a geometry audit,
not an IPC-certified CAM engine or physical electrical test.
"""
from pathlib import Path
from collections import defaultdict, Counter
import csv
import hashlib
import itertools
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile

import shapely
from shapely.geometry import Point, Polygon, LineString, box, GeometryCollection
from shapely.ops import unary_union, polygonize
from shapely import make_valid

HERE = Path(__file__).resolve().parent
PCB = HERE.parents[2]
ARCHIVE = PCB/'fabrication/prototype_r4_2026-11-12_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip'
NETLIST = HERE.parent/'native/netlist.xml'
STEM = 'esp32s3_24v_carrier'
TOL = .0005
QUAD = 96


def sha(data):
    return hashlib.sha256(data).hexdigest()


def area_parts(g):
    if g.geom_type == 'Polygon':
        return [g]
    return [p for child in getattr(g, 'geoms', []) for p in area_parts(child)]


def gerber(data):
    text = data.decode()
    assert '%MOMM*%' in text and '%FSLAX46Y46*%' in text and 'M02*' in text
    apertures, objects, flashes, lines = {}, [], [], []
    aperture = None
    function = None
    net = None
    pin = None
    pos = None
    contours = None
    contour = None
    repaired_regions = 0
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(('%AM', '%LPC', '%SR', '%LM', '%LR', '%LS', 'G02', 'G03')):
            raise ValueError('Unsupported Gerber operation: '+line)
        m = re.fullmatch(r'%TA.AperFunction,([^*]+)\*%', line)
        if m:
            function = m.group(1); continue
        m = re.fullmatch(r'%ADD(\d+)([CR]),([\d.]+)(?:X([\d.]+))?\*%', line)
        if m:
            apertures[int(m.group(1))] = (m.group(2),float(m.group(3)),float(m.group(4) or m.group(3)),function)
            continue
        if line.startswith('%ADD'):
            raise ValueError('Unsupported aperture: '+line)
        m = re.fullmatch(r'%TO.P,([^,]+),([^,*]+)(?:,[^*]*)?\*%',line)
        if m:
            pin=(m.group(1),m.group(2)); continue
        m = re.fullmatch(r'%TO.N,([^*]+)\*%',line)
        if m:
            # KiCad serializes slash-bearing NC pin names as {slash} in its
            # PCB/Gerber net labels; schematic XML retains literal slashes.
            net=m.group(1).replace('{slash}','/'); continue
        if line == '%TD*%':
            function=net=pin=None; continue
        m = re.fullmatch(r'D(\d+)\*', line)
        if m:
            aperture=int(m.group(1)); assert aperture in apertures; continue
        if line == 'G36*':
            assert contours is None
            contours=[]; contour=None; continue
        if line == 'G37*':
            assert contours is not None
            if contour: contours.append(contour)
            shape=GeometryCollection()
            for ring in contours:
                assert len(ring)>=4 and ring[0]==ring[-1]
                p=Polygon(ring)
                if not p.is_valid:
                    repaired_regions+=1
                    p=unary_union(area_parts(make_valid(p)))
                shape=shape.symmetric_difference(p)
            assert shape.is_valid
            objects.append({'geometry':shape,'net':net,'pin':None,'kind':'region'})
            contours=contour=None; continue
        m = re.fullmatch(r'X(-?\d+)Y(-?\d+)D0([123])\*',line)
        if m:
            p=(int(m.group(1))*1e-6,int(m.group(2))*1e-6)
            op=int(m.group(3))
            if contours is not None:
                if op==2:
                    if contour: contours.append(contour)
                    contour=[p]
                elif op==1:
                    assert contour is not None; contour.append(p)
                else: raise ValueError('Flash inside region')
            elif op==1:
                assert pos is not None
                typ,w,h,fun=apertures[aperture]
                assert typ=='C', 'Noncircular stroke not supported'
                g=LineString([pos,p]).buffer(w/2,quad_segs=QUAD)
                objects.append({'geometry':g,'net':net,'pin':None,'kind':'stroke'})
                lines.append((pos,p))
            elif op==3:
                typ,w,h,fun=apertures[aperture]
                g=Point(p).buffer(w/2,quad_segs=QUAD) if typ=='C' else box(p[0]-w/2,p[1]-h/2,p[0]+w/2,p[1]+h/2)
                obj={'geometry':g,'net':net,'pin':pin,'kind':'flash','position_mm':p,'aperture_mm':[w,h],'function':fun}
                objects.append(obj); flashes.append(obj)
            pos=p; continue
        if line.startswith(('X','Y')):
            raise ValueError('Unsupported coordinate record: '+line)
        # Remaining records are comments, supported global declarations or X2 metadata.
        if not (line.startswith(('G04','%TF.','%TO.C,','%TA.','%TD.')) or line in
                ('%FSLAX46Y46*%','%MOMM*%','%LPD*%','G01*','G75*','M02*','')):
            raise ValueError('Unrecognized Gerber record: '+line)
    assert contours is None
    return {'objects':objects,'flashes':flashes,'lines':lines,'repaired_keyhole_regions':repaired_regions}


def drills(data, plated):
    text=data.decode(); assert 'METRIC' in text and 'M30' in text
    tools={}; current=None; result=[]
    for line in text.splitlines():
        m=re.fullmatch(r'T(\d+)C([\d.]+)',line)
        if m: tools[int(m.group(1))]=float(m.group(2)); continue
        m=re.fullmatch(r'T(\d+)',line)
        if m: current=int(m.group(1)); continue
        m=re.fullmatch(r'X(-?[\d.]+)Y(-?[\d.]+)',line)
        if m: result.append({'x':float(m.group(1)),'y':float(m.group(2)),'diameter':tools[current],'plated':plated})
    return result


class UnionFind:
    def __init__(self,n): self.parent=list(range(n))
    def find(self,n):
        while self.parent[n]!=n:
            self.parent[n]=self.parent[self.parent[n]]; n=self.parent[n]
        return n
    def join(self,a,b): self.parent[self.find(b)]=self.find(a)


def run():
    package=ARCHIVE.read_bytes()
    native = json.loads((ARCHIVE.parent/'reports/release_audit.json').read_text())
    assert native['status']=='passed_for_bare_pcb_prototype_only'
    assert sha(package)==native['archive']['sha256']
    expected_pads=120  # R4: 125 - J5(4) - R4/R5(4) + J13(6) - NPTH(3)
    expected_barrels=native['drill_counts']['plated']
    expected_vias=expected_barrels-expected_pads
    assert expected_vias>=0
    with zipfile.ZipFile(ARCHIVE) as z:
        assert z.testzip() is None
        data={name:z.read(name) for name in z.namelist()}
    front=gerber(data[STEM+'-F_Cu.gtl']); back=gerber(data[STEM+'-B_Cu.gbl'])
    masks=[gerber(data[STEM+'-F_Mask.gts']),gerber(data[STEM+'-B_Mask.gbs'])]
    profile=gerber(data[STEM+'-Edge_Cuts.gm1'])
    outline=list(polygonize(unary_union([LineString(seg) for seg in profile['lines']])))
    assert len(outline)==1
    outline=outline[0]
    holes=drills(data[STEM+'-PTH.drl'],True)+drills(data[STEM+'-NPTH.drl'],False)
    assert len(holes)==native['drill_counts']['total'] and sum(h['plated'] for h in holes)==expected_barrels
    hole_union=unary_union([Point(h['x'],h['y']).buffer(h['diameter']/2,quad_segs=QUAD) for h in holes])
    layers=[front,back]
    components=[]; components_by_layer=[]; total_copper=[]
    for layer in layers:
        copper=unary_union([o['geometry'] for o in layer['objects']]).difference(hole_union)
        assert copper.is_valid
        parts=area_parts(copper)
        ids=[]
        for p in parts:ids.append(len(components));components.append(p)
        components_by_layer.append(ids); total_copper.append(copper)
    uf=UnionFind(len(components))
    # Merge numerical boundary coincidences within the documented 0.5 um bound.
    for ids in components_by_layer:
        for a,b in itertools.combinations(ids,2):
            if components[a].distance(components[b])<=TOL: uf.join(a,b)
    def hits(layer, geometry):
        found=[i for i in components_by_layer[layer] if components[i].intersection(geometry).area>1e-10]
        assert found, 'Artwork missing copper beneath feature'
        roots={uf.find(i) for i in found}
        assert len(roots)==1, ('Feature touches distinct copper components',len(roots))
        return found[0]
    bridges=[]
    for obj in front['flashes']:
        assert obj['pin'] is not None or obj['function']=='ViaPad'
        a=hits(0,obj['geometry']); b=hits(1,obj['geometry'])
        uf.join(a,b);bridges.append(obj)
    assert len(bridges)==expected_barrels
    physical=defaultdict(set); endpoints={}; rows=[]
    for obj in front['flashes']:
        root=uf.find(hits(0,obj['geometry']))
        if obj['pin']:
            assert obj['pin'] not in endpoints
            endpoints[obj['pin']]=obj['net']; physical[obj['net']].add(root)
            rows.append({'reference':obj['pin'][0],'pin':obj['pin'][1],'net':obj['net'],
                         'gerber_x_mm':obj['position_mm'][0],'gerber_y_mm':obj['position_mm'][1],
                         'copper_component':root,'plated_front_to_back':True})
    assert len(rows)==expected_pads
    assert {(o['pin'],o['net'],o['position_mm']) for o in front['flashes'] if o['pin']}=={
        (o['pin'],o['net'],o['position_mm']) for o in back['flashes'] if o['pin']}
    expected={}
    xml=ET.fromstring(NETLIST.read_bytes())
    for net in xml.findall('./nets/net'):
        for node in net.findall('node'):
            expected[(node.attrib['ref'],node.attrib['pin'])]=net.attrib['name']
    assert endpoints==expected, 'Factory artwork pad/net labels differ from fresh schematic netlist'
    opens={net:sorted(roots) for net,roots in physical.items() if len(roots)!=1}
    grouped=defaultdict(set)
    for net,roots in physical.items():
        for root in roots:grouped[root].add(net)
    shorts={str(root):sorted(nets) for root,nets in grouped.items() if len(nets)>1}
    # Every tagged copper feature must join its own net's pad-connected component.
    feature_rows=[]
    for li,layer in enumerate(layers):
        for obj in layer['objects']:
            if obj['net']:
                feature_root=uf.find(hits(li,obj['geometry']))
                grouped[feature_root].add(obj['net'])
                feature_rows.append({'layer':['F.Cu','B.Cu'][li],'kind':obj['kind'],'net':obj['net'],
                    'pin':'.'.join(obj['pin']) if obj['pin'] else '', 'copper_component':feature_root,
                    'bounds_mm':str(list(obj['geometry'].bounds)),
                    'joins_own_net_pad_component':physical[obj['net']]=={feature_root}})
    shorts.update({str(root):sorted(nets) for root,nets in grouped.items() if len(nets)>1})
    layer_checks=[]
    for layer,cu in zip(layers,total_copper):
        bynet=defaultdict(list)
        for obj in layer['objects']:
            assert obj['net'] is not None
            bynet[obj['net']].append(obj['geometry'])
        bynet={n:unary_union(g) for n,g in bynet.items()}
        nearest=min((bynet[a].distance(bynet[b]),a,b) for a,b in itertools.combinations(bynet,2))
        layer_checks.append({'physical_polygons':len(area_parts(cu)),
            'minimum_different_net_gap_mm':nearest[0],'nearest_net_pair':list(nearest[1:]),
            'minimum_copper_to_routed_edge_mm':cu.distance(outline.exterior),
            'copper_outside_profile_area_mm2':cu.difference(outline).area,
            'keyhole_regions_interpreted':layer['repaired_keyhole_regions']})
    mask_union=[unary_union([o['geometry'] for o in mask['objects']]) for mask in masks]
    pad_open=all(all(mask.covers(Point(obj['position_mm'])) for mask in mask_union)
                 for obj in front['flashes'] if obj['pin'])
    vias_tented=all(all(mask.intersection(obj['geometry']).area<1e-10 for mask in mask_union)
                    for obj in front['flashes'] if obj['function']=='ViaPad')
    min_ring=100.
    pth_ring=100.
    for obj in front['flashes']:
        x,y=obj['position_mm']
        near=min(holes,key=lambda h:math.hypot(h['x']-x,h['y']-y))
        assert math.hypot(near['x']-x,near['y']-y)<.001
        ring=(min(obj['aperture_mm'])-near['diameter'])/2
        min_ring=min(min_ring,ring)
        if obj['pin']:pth_ring=min(pth_ring,ring)
    min_hole_gap=min(math.hypot(a['x']-b['x'],a['y']-b['y'])-(a['diameter']+b['diameter'])/2
                     for a,b in itertools.combinations(holes,2))
    checks={'every_tagged_copper_feature_joins_own_net_pad_component':all(r['joins_own_net_pad_component'] for r in feature_rows),
            'all_plated_pad_tags_match_fresh_netlist':endpoints==expected,
            'all_plated_barrels_join_front_and_back':len(bridges)==expected_barrels,
            'no_open_expected_nets_in_factory_copper':not opens,
            'no_different_nets_connected_in_factory_copper':not shorts,
            'all_component_pads_have_two_sided_soldermask_openings':pad_open,
            'all_vias_tented_both_sides':vias_tented,
            'no_copper_outside_board_profile':all(c['copper_outside_profile_area_mm2']<1e-8 for c in layer_checks),
            'minimum_020mm_different_net_gap':all(c['minimum_different_net_gap_mm']>=.2-TOL for c in layer_checks),
            'minimum_020mm_JLC_routed_edge_clearance':all(c['minimum_copper_to_routed_edge_mm']>=.2-TOL for c in layer_checks)}
    report={'status':'PASS_FACTORY_ARTWORK_CONNECTIVITY' if all(checks.values()) else 'FAIL',
            'method':'Direct released ZIP positive Gerber planar union, drill subtraction, plated-barrel union and fresh-netlist comparison',
            'shapely_version':shapely.__version__,'contact_tolerance_mm':TOL,'circle_segments_per_quadrant':QUAD,
            'net_name_normalization':'KiCad {slash} token decoded to /; NC labels may contain encoded slashes',
            'source_zip_sha256':sha(package),'fresh_netlist_sha256':sha(NETLIST.read_bytes()),
            'zip_member_sha256':{n:sha(v) for n,v in data.items()},'checks':checks,
            'plated_pads':len(rows),'plated_barrels':len(bridges),'vias':expected_vias,'NPTH':native['drill_counts']['nonplated'],
            'functional_nets':sum(not n.startswith('unconnected-') for n in physical),
            'intentional_NC_nets':sum(n.startswith('unconnected-') for n in physical),
            'opens':opens,'shorts':shorts,'tagged_copper_feature_count':len(feature_rows),
            'orphan_or_wrong_net_features':[r for r in feature_rows if not r['joins_own_net_pad_component']],
            'layers':dict(zip(['front','back'],layer_checks)),
            'minimum_annular_ring_mm':min_ring,'minimum_component_PTH_annular_ring_mm':pth_ring,
            'minimum_drill_edge_to_drill_edge_mm':min_hole_gap,
            'limitations':['Geometric test uses intended plating, drill positions and no fabrication defects.',
                           'Does not measure a fabricated board, sockets, external modules, currents or temperatures.',
                           'Does not certify external module cable order or transistor physical pin sequence.']}
    with (HERE/'factory_copper_features.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(feature_rows[0]));w.writeheader();w.writerows(feature_rows)
    with (HERE/'factory_copper_per_pin.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(sorted(rows,key=lambda r:(r['reference'],r['pin'])))
    (HERE/'factory_copper_check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='zip_member_sha256'},indent=2))
    assert all(checks.values()), 'Factory artwork connectivity check failed; see JSON'


if __name__=='__main__':
    run()
