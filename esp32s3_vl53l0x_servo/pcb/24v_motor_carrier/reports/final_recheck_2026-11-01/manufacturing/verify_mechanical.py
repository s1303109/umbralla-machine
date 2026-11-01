"""Fresh native mechanical comparison; generic envelopes remain conditional."""
from pathlib import Path
import hashlib, itertools, json, math, sys
import pcbnew
HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
sys.path.insert(0,'/tmp/pcb-geometry-20261031/deps')
from shapely.geometry import box, Polygon, Point


def xy(value):return [round(pcbnew.ToMM(value.x),6),round(pcbnew.ToMM(value.y),6)]
def same(a,b,tol=.0000011):return len(a)==len(b) and all(abs(x-y)<=tol for x,y in zip(a,b))
def rectangle(item):
    assert item.GetShape()==pcbnew.SHAPE_T_RECT
    a=xy(item.GetStart());b=xy(item.GetEnd())
    return [min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])]
def pitch(positions):return [round(math.dist(a,b),6) for a,b in zip(positions,positions[1:])]


def main():
    pcb=HERE/'normal/source_snapshot/esp32s3_24v_carrier.kicad_pcb'
    historical=PROJECT/'reports/expansion_r3_2026-10-31/mechanical/geometry_snapshot.json'
    prior=json.loads(historical.read_text());old={f['ref']:f for f in prior['components']}
    board=pcbnew.LoadBoard(str(pcb));fresh={};differences=[];pad_matches=0
    for f in board.GetFootprints():
        ref=f.GetReference();pads=[]
        for p in f.Pads():
            kind='thru_hole' if p.GetAttribute()==pcbnew.PAD_ATTRIB_PTH else 'np_thru_hole'
            pads.append({'pin':p.GetNumber(),'position_mm':xy(p.GetPosition()),
                         'size_mm':xy(p.GetSize()),'drill_mm':xy(p.GetDrillSize()),'kind':kind,
                         'shape':'circle' if p.GetShape()==pcbnew.PAD_SHAPE_CIRCLE else 'rect','net':p.GetNetname()})
        bounds={}
        for layer in [pcbnew.F_Fab,pcbnew.F_CrtYd]:
            rectangles=[rectangle(q) for q in f.GraphicalItems() if q.GetLayer()==layer and hasattr(q,'GetShape')]
            if rectangles:
                layer_name='F.CrtYd' if layer==pcbnew.F_CrtYd else 'F.Fab'
                bounds[layer_name]=[min(r[0] for r in rectangles),min(r[1] for r in rectangles),
                                                 max(r[2] for r in rectangles),max(r[3] for r in rectangles)]
        fresh[ref]={'position_mm':xy(f.GetPosition()),'rotation_deg':f.GetOrientationDegrees(),
                    'bounds_by_layer_mm':bounds,'pads':pads}
        assert ref in old
        before=old[ref]
        if not same(fresh[ref]['position_mm'],before['position_mm']):differences.append([ref,'footprint center'])
        if abs(fresh[ref]['rotation_deg']-before['rotation_deg'])>1e-9:differences.append([ref,'footprint rotation'])
        for layer,bound in bounds.items():
            if not same(bound,before['bounds_by_layer_mm'][layer]):differences.append([ref,layer,'envelope'])
        oldpads={p['pin']:p for p in before['pads']};assert len(oldpads)==len(pads)
        for p in pads:
            previous=oldpads[p['pin']];bad=[]
            for field in ['position_mm','size_mm']:
                if not same(p[field],previous[field]):bad.append(field)
            expected_drill=previous['drill_mm']*2 if len(previous['drill_mm'])==1 else previous['drill_mm']
            if not same(p['drill_mm'],expected_drill):bad.append('drill_mm')
            for field in ['kind','shape']:
                if p[field]!=previous[field]:bad.append(field)
            if p['net']!=(previous['net'] or ''):bad.append('net')
            if bad:differences.append([ref,p['pin'],bad])
            else:pad_matches+=1
    assert set(fresh)==set(old)
    rows=[]
    for row in ['J1','J2']:
        positions=[next(p['position_mm'] for p in fresh['A1']['pads'] if p['pin']==row+'.'+str(n)) for n in range(1,23)]
        rows.append({'row':row,'positions_mm':positions,'pin_count':len(positions),'pitch_mm':pitch(positions),
                     'all_pitch_2p54mm':all(abs(v-2.54)<1e-6 for v in pitch(positions))})
    row_distances=[round(math.dist(a,b),6) for a,b in zip(rows[0]['positions_mm'],rows[1]['positions_mm'])]
    connectors={}
    for ref in ['J'+str(n) for n in range(1,13)]+['JP'+str(n) for n in range(1,4)]:
        pads=sorted(fresh[ref]['pads'],key=lambda p:int(p['pin']))
        steps=pitch([p['position_mm'] for p in pads])
        connectors[ref]={'pin_count':len(pads),'pitch_mm':steps,'all_pitch_2p54mm':all(abs(x-2.54)<1e-6 for x in steps),
                         'drill_mm':sorted(set(p['drill_mm'][0] for p in pads))}
    axial={}
    for ref in ['R'+str(n) for n in range(1,6)]+['D1']:
        pads=fresh[ref]['pads'];assert len(pads)==2
        distance=round(math.dist(pads[0]['position_mm'],pads[1]['position_mm']),6)
        axial[ref]={'pitch_mm':distance,'drill_mm':sorted(set(p['drill_mm'][0] for p in pads)),
                    'expected_pitch_matches':abs(distance-(15.24 if ref=='D1' else 7.62))<1e-6,
                    'F_Fab_body_bbox_mm':fresh[ref]['bounds_by_layer_mm']['F.Fab']}
    geometry=json.loads((HERE/'geometry_verification.json').read_text())
    profile=Polygon(geometry['profile']['vertices_mm']);fab_overlaps=[];courtyard_overlaps=[];outside=[]
    for layer,output in [('F.Fab',fab_overlaps),('F.CrtYd',courtyard_overlaps)]:
        shapes={ref:box(*f['bounds_by_layer_mm'][layer]) for ref,f in fresh.items() if layer in f['bounds_by_layer_mm']}
        for (ref,shape),(ref2,shape2) in itertools.combinations(shapes.items(),2):
            intersection=shape.intersection(shape2)
            if intersection.area>1e-8:output.append({'a':ref,'b':ref2,'overlap_mm2':intersection.area})
        if layer=='F.Fab':
            outside=[{'ref':ref,'outside_profile_area_mm2':shape.difference(profile).area,
                      'bbox_mm':list(shape.bounds)} for ref,shape in shapes.items() if shape.difference(profile).area>1e-8]
    # Rebuild the conditional 4.7 x 3.7 mm reference TO-92 projection from current
    # B-lead coordinates, checking R1, R2 AND R3 independently.
    base=next(p for p in fresh['Q2']['pads'] if p['pin']=='B')['position_mm'];x,y=base
    qposes={'centered':[x-2.35,y-1.85,x+2.35,y+1.85],
            'flat_face_minus_y_A1_range_union':[x-2.35,y-1.4,x+2.35,y-1.1+3.7],
            'flat_face_plus_y_A1_range_union':[x-2.35,y+1.1-3.7,x+2.35,y+1.4],
            'both_flat_face_ranges_union':[x-2.35,y+1.1-3.7,x+2.35,y-1.1+3.7]}
    qchecks=[]
    for pose,bounds in qposes.items():
        for ref in ['R1','R2','R3']:
            resistor=box(*fresh[ref]['bounds_by_layer_mm']['F.Fab']);qbody=box(*bounds)
            qchecks.append({'pose':pose,'resistor':ref,'gap_mm':round(qbody.distance(resistor),6),
                            'xy_body_overlap':qbody.intersection(resistor).area>1e-8})
    report={'source_pcb_sha256':hashlib.sha256(pcb.read_bytes()).hexdigest(),
        'prior_R3_snapshot_sha256':hashlib.sha256(historical.read_bytes()).hexdigest(),
        'prior_R3_snapshot_source_pcb_sha256':prior['sha256'],
        'method':'Native KiCad 10 pcbnew coordinates, pad geometry and un-stroked rectangular F.Fab/F.CrtYd envelopes; old snapshot read-only',
        'native_footprints':len(fresh),'native_pads':sum(len(f['pads']) for f in fresh.values()),
        'matched_historical_pads':pad_matches,'differences':differences,
        'all_125_pad_centers_sizes_holes_and_nets_match':pad_matches==125 and not differences,
        'all_footprint_positions_and_F_Fab_F_CrtYd_bounds_match':not differences,
        'A1':{'rows':rows,'row_center_distances_mm':row_distances,'all_row_spacing_25p40mm':all(abs(d-25.4)<1e-6 for d in row_distances),
              'body_F_Fab_bbox_mm':fresh['A1']['bounds_by_layer_mm']['F.Fab'],
              'actual_board_version_dimensions_status':'YD-ESP32-S3 V1.5 body/header dimensions remain unmeasured; 22+22 holes at 2.54 mm pitch / 25.40 mm rows are verified CAD geometry only'},
        'connectors':connectors,'axial_components':axial,'profile':geometry['profile'],
        'minimum_hole_to_profile_edge_mm':geometry['minimum_hole_to_profile_edge_mm'],
        'hole_counts':geometry['counts'],'F_Fab_bbox_overlaps':fab_overlaps,'F_CrtYd_bbox_overlaps':courtyard_overlaps,
        'F_Fab_envelope_outside_pcb_profile':outside,
        'A1_notch_condition':'A1 generic body envelope protrudes 0.640 mm into the right USB-access notch; intended module overhang, not missing PCB outline. Actual connector/cable clearance and enclosure remain conditional.',
        'conditional_Q2':{'actual_marking':'S9014 C331; manufacturer/pinout/lead-form/body dimensions unverified',
            'reference':'JSCJ S9014 TO-92 V1.1 conditional dimensions only, not identification of the actual part',
            'reference_body_max_xyz_mm':[4.7,3.7,4.7],'lead_plane_A1_range_mm':[1.1,1.4],
            'pose_boxes_mm':qposes,'resistor_body_boxes_mm':{ref:fresh[ref]['bounds_by_layer_mm']['F.Fab'] for ref in ['R1','R2','R3']},
            'checks':qchecks,'all_reference_body_envelopes_nonoverlapping':not any(c['xy_body_overlap'] for c in qchecks),
            'minimum_conditional_xy_body_gap_mm':min(c['gap_mm'] for c in qchecks),
            'scope':'Disjoint XY bodies cannot collide at any height for the assumed pose; no assertion for actual lead forming, pin order, solder joints, mounting height or manufacturer dimensions'},
        'conditional_unbranded_headers':'User confirmed 2.54 mm pitch. Housing width/height, lead cross-section, hole insertion clearance and current rating remain unverified; pitch compliance does not establish actual fit.',
        'not_physically_assembled_or_functionally_powered':True}
    (HERE/'mechanical_summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['source_pcb_sha256','native_footprints','native_pads','matched_historical_pads','differences','all_125_pad_centers_sizes_holes_and_nets_match','all_footprint_positions_and_F_Fab_F_CrtYd_bounds_match','F_Fab_bbox_overlaps','F_CrtYd_bbox_overlaps','F_Fab_envelope_outside_pcb_profile','conditional_Q2']},indent=2))


if __name__=='__main__':main()
