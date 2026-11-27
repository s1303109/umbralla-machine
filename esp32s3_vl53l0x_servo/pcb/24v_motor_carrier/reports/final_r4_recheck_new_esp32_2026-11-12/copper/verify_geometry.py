"""Read-only independent geometric audit of the current R4 PCB with exported-mask comparison.

Native KiCad remains the authoritative connectivity/DRC check. This independently
measures the actual shapes and verifies the exported mask apertures against pads.
Only writes beside this script; never saves a BOARD or changes the project.
"""
from pathlib import Path
from collections import Counter, defaultdict
import hashlib, itertools, json, math, re, sys
import pcbnew

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
STEM = 'esp32s3_24v_carrier'
RELEASE = PROJECT / 'fabrication/prototype_r4_2026-11-12_final'
PCB = PROJECT / (STEM + '.kicad_pcb')
sys.path.insert(0, str(PROJECT / 'scripts'))
sys.path.insert(0, '/tmp/pcb-geometry-20261031/deps')
from sexpr import parse, child, children
from shapely.geometry import Point, LineString, Polygon, box
from shapely import affinity, make_valid
from shapely.ops import unary_union, nearest_points


def mm(value):
    return pcbnew.ToMM(value)


def xy(value):
    return (mm(value.x), mm(value.y))


def source_xy(node, name='at'):
    return tuple(map(float, child(node, name)[1:3]))


def circle(center, radius):
    # 128 segments per quadrant: maximum deficit <0.000031 mm at r=1.6 mm.
    return Point(center).buffer(radius, quad_segs=128)


def record_hole(identity, pos, diameter, kind):
    return {'id': identity, 'position_mm': pos, 'diameter_mm': diameter,
            'kind': kind, 'radius': diameter / 2}


def pad_shape(pad):
    pos = xy(pad.GetPosition())
    size = xy(pad.GetSize())
    if pad.GetShape() == pcbnew.PAD_SHAPE_CIRCLE:
        assert abs(size[0] - size[1]) < 1e-9
        return circle(pos, size[0] / 2), 'C', size
    if pad.GetShape() == pcbnew.PAD_SHAPE_RECT:
        geom = box(pos[0]-size[0]/2, pos[1]-size[1]/2,
                   pos[0]+size[0]/2, pos[1]+size[1]/2)
        # KiCad board coordinates have a downwards positive y axis.
        return affinity.rotate(geom, -pad.GetOrientationDegrees(), origin=pos), 'R', size
    raise ValueError('Unexpected pad shape: ' + str(pad.GetShape()))


def sorted_pairs(items, subset=None):
    pairs = []
    for a, b in itertools.combinations(items, 2):
        if subset and not subset(a, b):
            continue
        d = math.dist(a['position_mm'], b['position_mm']) - a['radius'] - b['radius']
        pairs.append({'clearance_mm': round(d, 9), 'a': a['id'], 'b': b['id'],
                      'kind_a': a['kind'], 'kind_b': b['kind']})
    return sorted(pairs, key=lambda r: r['clearance_mm'])


def mask_apertures(path):
    """Parse this export's C/R D03 mask flashes. Reject any drawing/region data."""
    apertures = {}; selected = None; flashes = []; pos = [0, 0]
    for line in path.read_text().splitlines():
        if line.startswith('%ADD'):
            m = re.fullmatch(r'%ADD(\d+)([CR]),([\d.]+)(?:X([\d.]+))?\*%', line)
            if not m:
                raise ValueError('Unexpected mask aperture: ' + line)
            shape = m[2]; sizes = [float(m[3])]
            if shape == 'R': sizes.append(float(m[4]))
            apertures[int(m[1])] = (shape, tuple(sizes))
        elif re.fullmatch(r'D\d+\*', line):
            selected = int(line[1:-1])
        elif re.match(r'[XY]', line):
            m = re.fullmatch(r'(?:X(-?\d+))?(?:Y(-?\d+))?D(\d+)\*', line)
            if not m or m[3] != '03':
                raise ValueError('Unexpected mask drawing: ' + line)
            if m[1]: pos[0] = int(m[1]) / 1_000_000
            if m[2]: pos[1] = -int(m[2]) / 1_000_000
            shape, sizes = apertures[selected]
            flashes.append((round(pos[0],6), round(pos[1],6), shape, tuple(round(v,6) for v in sizes)))
        elif line.startswith('G36'):
            raise ValueError('Unexpected mask region')
    return Counter(flashes)


def main():
    source_hash = hashlib.sha256(PCB.read_bytes()).hexdigest()
    board = pcbnew.LoadBoard(str(PCB)); tree = parse(PCB.read_text())
    copper = []; holes = []; rings = []; pads = []; masks = defaultdict(list)
    edges = []
    for item in board.GetDrawings():
        if item.GetLayer() != pcbnew.Edge_Cuts:
            continue
        assert item.GetShape() == pcbnew.SHAPE_T_SEGMENT
        edges.append((xy(item.GetStart()), xy(item.GetEnd())))
    points = [edges[0][0], edges[0][1]]; remaining = edges[1:]
    while remaining:
        found = False
        for index, (a,b) in enumerate(remaining):
            if a == points[-1]: points.append(b)
            elif b == points[-1]: points.append(a)
            else: continue
            remaining.pop(index); found = True; break
        assert found, 'Outline not one connected loop'
    assert points[0] == points[-1]
    profile = Polygon(points); assert profile.is_valid

    for index, item in enumerate(board.GetTracks()):
        pos = xy(item.GetStart())
        if isinstance(item, pcbnew.PCB_VIA):
            identity = 'via:' + item.m_Uuid.AsString()
            diameter = mm(item.GetWidth(pcbnew.F_Cu)); drill = mm(item.GetDrillValue())
            geom = circle(pos, diameter/2)
            holes.append(record_hole(identity,pos,drill,'via'))
            rings.append({'id':identity,'kind':'via','annular_ring_mm':(diameter-drill)/2})
            for layer in [pcbnew.F_Cu,pcbnew.B_Cu]:
                copper.append({'id':identity,'net':item.GetNetname(),'layer':board.GetLayerName(layer),'shape':geom})
            assert not item.HasSolderMask(), 'Unexpected open via: inspect mask separately'
            assert item.IsTented(pcbnew.F_Mask) and item.IsTented(pcbnew.B_Mask)
        else:
            assert item.GetClass() == 'PCB_TRACK', 'Unexpected arc/track primitive'
            width = mm(item.GetWidth())
            geom = LineString([pos,xy(item.GetEnd())]).buffer(width/2,quad_segs=128)
            copper.append({'id':'track:'+item.m_Uuid.AsString(),'net':item.GetNetname(),
                           'layer':board.GetLayerName(item.GetLayer()),'shape':geom,'width_mm':width})
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            identity = fp.GetReference()+'.'+pad.GetNumber()
            geom, shape, sizes = pad_shape(pad); pos=xy(pad.GetPosition())
            drill_size = xy(pad.GetDrillSize()); assert abs(drill_size[0]-drill_size[1])<1e-9
            plated = pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
            assert plated or pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
            kind = 'component_pth' if plated else 'mounting_npth'
            holes.append(record_hole(identity,pos,drill_size[0],kind))
            pads.append({'id':identity,'position_mm':pos,'kind':kind,'pad_shape':shape,
                         'pad_size_mm':sizes,'drill_mm':drill_size[0]})
            if plated:
                rings.append({'id':identity,'kind':kind,'annular_ring_mm':(min(sizes)-drill_size[0])/2})
                for layer in [pcbnew.F_Cu,pcbnew.B_Cu]:
                    assert pad.IsOnLayer(layer)
                    copper.append({'id':identity,'net':pad.GetNetname(),'layer':board.GetLayerName(layer),'shape':geom})
            for layer in [pcbnew.F_Mask,pcbnew.B_Mask]:
                assert pad.IsOnLayer(layer)
                expansion = mm(pad.GetSolderMaskExpansion(layer))
                assert expansion == 0, 'Nonzero expansion: enhance analytical shape model'
                masks[board.GetLayerName(layer)].append({'id':identity,'shape':geom,'position_mm':pos,
                    'gerber_record':(round(pos[0],6),round(pos[1],6),shape,
                        tuple(round(v,6) for v in (sizes[:1] if shape=='C' else sizes)))})
    zone_count = 0
    for zone in children(tree,'zone'):
        net = child(zone,'net')[-1]
        for polygon in children(zone,'filled_polygon'):
            vertices = [tuple(map(float,p[1:3])) for p in child(polygon,'pts')[1:]]
            copper.append({'id':'zone:'+str(zone_count),'net':net,'layer':child(polygon,'layer')[1],
                           'shape':make_valid(Polygon(vertices))})
            zone_count += 1
    groups = defaultdict(list)
    for item in copper: groups[(item['layer'],item['net'])].append(item['shape'])
    unions = {key:unary_union(shapes) for key,shapes in groups.items()}
    gaps = []
    for (key,geom),(key2,geom2) in itertools.combinations(unions.items(),2):
        if key[0] != key2[0] or key[1] == key2[1]: continue
        dist = geom.distance(geom2)
        gaps.append({'layer':key[0],'net_a':key[1],'net_b':key2[1],
                     'clearance_mm':round(dist,9),
                     'nearest_points_mm':[list(p.coords)[0] for p in nearest_points(geom,geom2)]})
    gaps.sort(key=lambda r:r['clearance_mm'])
    edge_gaps = sorted([{'id':c['id'],'layer':c['layer'],'net':c['net'],
                        'clearance_mm':round(c['shape'].distance(profile.boundary),9)} for c in copper],
                       key=lambda r:r['clearance_mm'])
    outside = [{'id':c['id'],'layer':c['layer'],'area_mm2':c['shape'].difference(profile).area}
               for c in copper if c['shape'].difference(profile).area>1e-8]
    all_hole_pairs = sorted_pairs(holes)
    component_pairs = sorted_pairs(holes,lambda a,b:a['kind']=='component_pth' and b['kind']=='component_pth')
    via_pairs = sorted_pairs(holes,lambda a,b:a['kind']=='via' and b['kind']=='via')
    mixed_pairs = sorted_pairs(holes,lambda a,b:set([a['kind'],b['kind']])=={'via','component_pth'})
    mask_report = {}
    for layer,items in masks.items():
        extension = 'gts' if layer=='F.Mask' else 'gbs'
        emitted=mask_apertures(RELEASE/'gerber_drill'/(STEM+'-'+layer.replace('.','_')+'.'+extension))
        expected=Counter(p['gerber_record'] for p in items)
        assert emitted == expected, 'Mask exported flashes mismatch native pads'
        distances = sorted([{'a':a['id'],'b':b['id'],'gap_mm':round(a['shape'].distance(b['shape']),9)}
                            for a,b in itertools.combinations(items,2)],key=lambda r:r['gap_mm'])
        mask_report[layer]={'native_pad_openings':len(items),'exported_flashes':sum(emitted.values()),
                            'exact_shape_size_position_match':True,'via_openings':0,
                            'closest_opening_gaps':distances[:10]}
    widths = [c['width_mm'] for c in copper if 'width_mm' in c]
    report = {'scope':'Independent geometric measurements; native ERC/DRC/parity are separate checks. No assembly or functional test.',
        'source_pcb_sha256':source_hash,
        'method':{'copper':'Shapely pad/track/via and fresh native filled-zone polygons, net union distance per layer',
                  'curve_approximation':'128 segments/quadrant; deficit <0.000031 mm at max radius 1.6 mm',
                  'holes':'Exact analytical round-hole center distance minus radii',
                  'mask':'Native pad effective expansion plus independently parsed Gerber C/R D03 apertures; rejects unsupported drawing/region data'},
        'profile':{'single_closed_loop':True,'edge_count':len(edges),'vertices_mm':points,'bounds_mm':profile.bounds,
                   'area_mm2':profile.area,'size_mm':[profile.bounds[2]-profile.bounds[0],profile.bounds[3]-profile.bounds[1]],
                   'notch_mm':[3.81,22.86]},
        'counts':{'footprints':len(list(board.GetFootprints())),'pads':len(pads),'via_holes':sum(h['kind']=='via' for h in holes),
                  'component_plated_holes':sum(h['kind']=='component_pth' for h in holes),
                  'mounting_nonplated_holes':sum(h['kind']=='mounting_npth' for h in holes),
                  'total_holes':len(holes),'filled_zone_polygons':zone_count,'copper_shapes':len(copper)},
        'track_width_distribution_mm':dict(Counter(str(round(v,6)) for v in widths)),
        'minimum_track_width_mm':min(widths),'different_net_clearance_closest':gaps[:12],
        'different_net_clearance_below_0p199mm':[r for r in gaps if r['clearance_mm']<.199],
        'copper_edge_closest':edge_gaps[:10],'copper_outside_profile':outside,
        'holes_closest_all':all_hole_pairs[:10],'holes_closest_component_pth_pairs':component_pairs[:10],
        'holes_closest_via_pairs':via_pairs[:10],'holes_closest_mixed_via_component':mixed_pairs[:10],
        'minimum_hole_to_profile_edge_mm':min(Point(h['position_mm']).distance(profile.boundary)-h['radius'] for h in holes),
        'annular_ring_minima_mm':{kind:min(r['annular_ring_mm'] for r in rings if r['kind']==kind)
                                  for kind in ['component_pth','via']},
        'annular_ring_distribution':dict(Counter(r['kind']+':'+str(round(r['annular_ring_mm'],6)) for r in rings)),
        'mask':mask_report,'pads':pads,
        'threshold_reference':'../../final_recheck_2026-11-01/independent/jlc_capabilities_text.txt; prior cached manufacturer criteria, not a new download; FR4 double-sided 1 oz nominal copper',
        'threshold_checks':{
            'track_minimum_0p10mm':min(widths)>=.1,
            'different_net_copper_minimum_0p10mm':gaps[0]['clearance_mm']>=.1,
            'routed_copper_edge_minimum_0p20mm':edge_gaps[0]['clearance_mm']>=.2,
            'component_pth_annular_recommended_0p25mm':min(r['annular_ring_mm'] for r in rings if r['kind']=='component_pth')>=.25,
            'component_pth_hole_gap_minimum_0p45mm':component_pairs[0]['clearance_mm']>=.45,
            'via_hole_gap_minimum_0p20mm':via_pairs[0]['clearance_mm']>=.2,
            'conservative_mixed_via_component_hole_gap_0p45mm':mixed_pairs[0]['clearance_mm']>=.45,
            'mask_bridge_1oz_all_colors_0p13mm':all(v['closest_opening_gaps'][0]['gap_mm']>=.13 for v in mask_report.values())},
        'source_snapshot_unchanged':source_hash==hashlib.sha256(PCB.read_bytes()).hexdigest()}
    (HERE/'geometry_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['pads','profile']},ensure_ascii=False,indent=2))


if __name__=='__main__': main()
