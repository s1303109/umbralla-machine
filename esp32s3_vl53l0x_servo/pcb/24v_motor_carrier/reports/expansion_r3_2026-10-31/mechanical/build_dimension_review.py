"""Build a source-bound, actual-scale mechanical review; never edit source CAD."""
from pathlib import Path
import csv
import hashlib
import html
import json
import math
import re
import runpy
import subprocess
import zlib

import pcbnew

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
PCB = PROJECT / 'esp32s3_24v_carrier.kicad_pcb'


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def main():
    before = hashlib.sha256(PCB.read_bytes()).hexdigest()
    runpy.run_path(str(HERE/'geometry_extract.py'))
    data = json.loads((HERE/'geometry_snapshot.json').read_text())
    assert data['sha256'] == before
    parts = {c['ref']:c for c in data['components']}
    assert all(ref in parts for ref in ['J10','J11','J12']), 'Wait for final R3 CAD with new sockets'
    assert len([p for c in data['components'] for p in c['pads']]) >= 125
    board = pcbnew.LoadBoard(str(PCB))
    native = {(fp.GetReference(),p.GetNumber()):p for fp in board.GetFootprints() for p in fp.Pads()}
    for component in data['components']:
        for pad in component['pads']:
            current = native[(component['ref'],pad['pin'])]
            p = current.GetPosition()
            assert math.dist(pad['position_mm'], [pcbnew.ToMM(p.x),pcbnew.ToMM(p.y)]) < .000002
    socket_checks = []
    for ref, count in [('J10',3),('J11',3),('J12',6)]:
        pads = sorted(parts[ref]['pads'], key=lambda p:int(p['pin']))
        assert len(pads) == count
        assert all(p['size_mm'] == [2.,2.] and p['drill_mm'] == [1.1] for p in pads)
        pitch = [round(math.dist(a['position_mm'],b['position_mm']),6) for a,b in zip(pads,pads[1:])]
        assert all(v == 2.54 for v in pitch)
        assert all(p['center_inside_board'] for p in pads)
        socket_checks.append({'ref':ref,'pad_count':count,'pitch_mm':pitch,
                              'pad_mm':[2.,2.],'drill_mm':1.1,
                              'nominal_annular_ring_mm':0.45,
                              'body_box_mm':parts[ref]['bounds_by_layer_mm'].get('F.Fab'),
                              'physical_housing_status':'Conditional generic envelope; actual unknown-brand housing, height and leads need dry fit'})
    new_ref_set = {'J10','J11','J12'}
    new_fab_overlaps = [pair for pair in data['fab_overlap_bbox'] if new_ref_set.intersection(pair[:2])]
    assert not new_fab_overlaps, new_fab_overlaps
    with (HERE/'component_dimensions_r3.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['Reference','Value','Footprint','X_mm','Y_mm','Rotation_deg','Pad_count','Drill_mm','Pad_mm','F_Fab_bbox_mm','Physical_fit_status'])
        for component in sorted(data['components'],key=lambda c:c['ref']):
            writer.writerow([component['ref'],component['value'],component['footprint'],*component['position_mm'],component['rotation_deg'],len(component['pads']),
                             '/'.join(sorted({str(p['drill_mm']) for p in component['pads']})),
                             '/'.join(sorted({str(p['size_mm']) for p in component['pads']})),
                             component['bounds_by_layer_mm'].get('F.Fab'), 'CAD coordinates verified; actual supplied component dimensions conditional'])

    # Max-body reference is not identification of the user's S9014 manufacturer.
    # A1 is the flat-face to lead-plane distance, 1.1..1.4mm in the JSCJ drawing.
    qx,qy = parts['Q2']['position_mm']
    poses = {
        'simplified_body_centered_on_B':[qx-2.35,qy-1.85,qx+2.35,qy+1.85],
        'flat_face_minus_y_A1_range_union':[qx-2.35,qy-1.4,qx+2.35,qy+2.6],
        'flat_face_plus_y_A1_range_union':[qx-2.35,qy-2.6,qx+2.35,qy+1.4],
        'both_orientation_ranges_union':[qx-2.35,qy-2.6,qx+2.35,qy+2.6],
    }
    resistor_boxes = {ref:parts[ref]['bounds_by_layer_mm']['F.Fab'] for ref in ['R1','R3','R3','R4','R5']}
    checks = []
    for pose,box in poses.items():
        for ref in ['R1','R3','R3']:
            other = resistor_boxes[ref]
            dx = max(0,other[0]-box[2],box[0]-other[2])
            dy = max(0,other[1]-box[3],box[1]-other[3])
            checks.append({'Q2_pose':pose,'resistor':ref,'xy_body_envelope_overlap':dx==0 and dy==0,
                           'minimum_xy_distance_mm':round(math.hypot(dx,dy),6),
                           'axis_separation_mm':[round(dx,6),round(dy,6)]})
    conditional = {
        'source_pcb_sha256':before,
        'scope':'Conditional body-envelope review; not physical component identification or formed-lead approval',
        'source_reference':'https://www.jscj-elec.com/gallery/file/S9014%20TO-92%20V1.1.pdf',
        'Q2_user_marking':'S9014 C331; manufacturer remains unconfirmed',
        'reference_body_max_dimensions_mm':{'width_D':4.7,'depth_A':3.7,'height_E':4.7},
        'reference_flat_face_to_lead_plane_A1_mm':[1.1,1.4],
        'Q2_body_pose_assumptions':'Body horizontal midpoint follows the B lead/pad X center; lead-plane Y follows B pad. Two possible flat-face directions and reference A1 range are checked. Real lead forming may offset/tilt this pose and must be dry fitted.',
        'Q2_legacy_F_Fab_bbox_mm':parts['Q2']['bounds_by_layer_mm']['F.Fab'],
        'legacy_F_Fab_warning':'7.1 x 2.54 mm is a generic formed-lead footprint drawing, not a correct physical TO-92 body envelope',
        'reference_body_pose_xy_boxes_mm':poses,
        'resistor_body_envelopes_mm':[6.8,2.6],
        'resistor_boxes_mm':resistor_boxes,
        'volumetric_interpretation':'Disjoint XY body envelopes cannot intersect in 3D at any mounting heights. No actual mounting-height, pin-order, plastic tolerance, solder joint, or bent-lead clearance is established.',
        'checks':checks,
        'all_conditional_body_envelopes_nonoverlapping':not any(c['xy_body_envelope_overlap'] for c in checks),
        'minimum_conditional_body_gap_mm':min(c['minimum_xy_distance_mm'] for c in checks),
        'header_body_status':'Unknown brand housing and lead cross-section not measured. User confirmed 2.54mm pitch only; fit, tolerance and current rating remain conditional.',
    }
    dump(HERE/'q2_resistor_conditional_clearance.json',conditional)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" viewBox="0 0 297 210">',
           '<rect width="297" height="210" fill="white"/>',
           '<style>text{font-family:DejaVu Sans,sans-serif;fill:#19334a}</style>']
    def text(x,y,body,size=3,color='#19334a'):
        svg.append(f'<text x="{x:.4f}" y="{y:.4f}" font-size="{size}" style="fill:{color}">{html.escape(str(body))}</text>')
    def line(x1,y1,x2,y2,color='#264961',width=.18):
        svg.append(f'<path d="M{x1:.4f},{y1:.4f} L{x2:.4f},{y2:.4f}" stroke="{color}" stroke-width="{width}" fill="none"/>')
    def rect(x,y,w,h,stroke,fill='none',width=.15,dash=None):
        svg.append(f'<rect x="{x:.4f}" y="{y:.4f}" width="{w:.4f}" height="{h:.4f}" stroke="{stroke}" fill="{fill}" stroke-width="{width}"'+(f' stroke-dasharray="{dash}"' if dash else '')+'/>')
    text(15,15,'R3 PCB ASSEMBLY / DIMENSION REVIEW - 1:1 TOP VIEW',4.6)
    text(15,23,'DHT11 + water inputs; reserved ToF3 socket. Physical component fit remains conditional.',2.9)
    text(15,30,'Print A4 landscape at Actual size / 100%. Disable Fit / Shrink. Measure the 100 mm ruler first.',2.7)
    text(15,36,'PCB SHA-256: '+before,2.1)
    text(15,42,'J10 DHT11 / J11 WATER / J12 ToF3: new 2.54 mm female sockets. HC and ToF3 are alternatives.',2.7,'#16644b')
    xmin,ymin,xmax,ymax = data['outline_bbox_mm']; ox,oy=29,58
    def pos(x,y):
        return ox+x-xmin,oy+y-ymin
    points=' '.join(f'{pos(x,y)[0]:.4f},{pos(x,y)[1]:.4f}' for x,y in data['outline_polygon_mm'])
    svg.append(f'<polygon points="{points}" fill="#f8fbf8" stroke="#1f6c50" stroke-width="0.2"/>')
    for component in data['components']:
        box=component['bounds_by_layer_mm'].get('F.Fab')
        if box:
            color = '#06764f' if component['ref'] in new_ref_set else '#58738a'
            fill = '#d9f5e9' if component['ref'] in new_ref_set else 'none'
            x,y=pos(box[0],box[1]); rect(x,y,box[2]-box[0],box[3]-box[1],color,fill)
            text(x,y-.65,component['ref']+(' 15k' if component['ref']=='R5' else ''),2.05,color)
        for pad in component['pads']:
            x,y=pos(*pad['position_mm']);pw,ph=pad['size_mm'];diameter=pad['drill_mm'][0]
            if pad['shape']=='rect':
                rect(x-pw/2,y-ph/2,pw,ph,'#ab7c1b','#f3d58a',.1)
            else:
                svg.append(f'<ellipse cx="{x:.4f}" cy="{y:.4f}" rx="{pw/2:.4f}" ry="{ph/2:.4f}" fill="#f3d58a" stroke="#ab7c1b" stroke-width=".1"/>')
            svg.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="{diameter/2:.4f}" fill="white" stroke="#333" stroke-width=".08"/>')
            if component['ref'] in ['J1','J8','J9','Q2','J10','J11','J12']:
                text(x-.5,y+2.35,pad['pin'],1.5)
    for ref in ['JP2','JP3']:
        pads=sorted(parts[ref]['pads'],key=lambda p:int(p['pin']))
        a,b=[pos(*p['position_mm']) for p in pads[:2]]
        line(*a,*b,'#146bc0',.65)
    nominal=poses['simplified_body_centered_on_B'];x,y=pos(nominal[0],nominal[1])
    rect(x,y,4.7,3.7,'#a34584',width=.17,dash='.7 .4')
    a=parts['A1'];ax,ay=a['position_mm']
    x,y=pos(ax+1.91,ay-9);rect(x,y,6.24,18,'#a34584','#faeaf5',.15,'1 .6');text(x+.2,y-1,'ANT',2.3,'#a34584')
    ux,uy=pos(ax-55.24,ay);line(ux-1,uy,ux-12,uy,'#4d6699',.4);text(ux-25,uy-2,'USB access',2.4)
    width=xmax-xmin;height=ymax-ymin
    line(ox,oy-7,ox+width,oy-7)
    for x in [ox,ox+width]:line(x,oy-9,x,oy-1)
    text(ox+36,oy-8.5,f'{width:.2f} mm',3)
    line(ox-8,oy,ox-8,oy+height)
    for y in [oy,oy+height]:line(ox-10,y,ox-1,y)
    text(ox-20,oy+39,f'{height:.2f}',2.7);text(ox-20,oy+43,'mm',2.5)
    text(25,145,'Blue link: install JP2 + JP3 jumpers on pins 1-2 for the confirmed 3.3V ToF modules.',2.5)
    text(25,151,'New socket bodies are conditional. Q2 purple box is a reference; gray Fab is not a body guarantee.',2.35)
    text(25,158,'100 mm calibration - verify with a ruler after printing:',2.8)
    line(25,166,125,166,'#111',.2)
    for i in range(11):
        line(25+10*i,163 if i in (0,5,10) else 164,25+10*i,169,'#111',.2)
        text(24+10*i,173,i*10,2.2)
    text(157,54,'CURRENT CAD / ASSEMBLY (mm)',3.3)
    notes=[
        'A1: 2 x 22; pitch 2.54; rows 25.40',
        'A1 / J1 / J8 / J9: holes 1.10',
        'J1 / J8 / J9: pads 2.00; pitch 2.54',
        'J10-J12: pads 2.00; holes 1.10',
        'J10 DHT: 3V3 / DAT42 / GND',
        'J11 WATER: S1 / 3V3 / GND',
        'J12 ToF3: 3V3 / G / SCL8 / SDA9',
        'J12 pins 5 / 6: NC / XSHUT5',
        'Unplug HC before connecting ToF3',
        'J2-J7 / JP1-JP3: holes 1.00',
        'R1-R5: lead pitch 7.62; holes 0.80',
        'R bodies: conditional envelope 6.8 x 2.6',
        'R4 = 10k; R5 = 15k (ECHO divider)',
        'Q2: adjacent pitch 2.54; holes 1.00',
        'Q2: verify E/B/C and gently form leads',
        'D1: lead pitch 15.24; holes 1.60',
        'D1: banded K -> MOTOR+; A -> GND',
        'JP2 / JP3: install 1-2 = 3V3 (both ToFs)',
        'JP1: external 5V link; remove for USB',
        '3 x NPTH 2.70; board thickness 1.60',
        'Housing / tail fit + power current pending',
        'No 110VAC copper; dry fit real parts',
    ]
    for i,note in enumerate(notes):text(157,61+i*5.1,note,2.3)
    text(15,188,'The drawing shows actual CAD hole centers. It is not Gerber and does not establish powered operation.',2.65)
    text(15,195,'2026-10-31 Asia/Taipei - source PCB, schematic and firmware are read only in this review.',2.5)
    svg.append('</svg>')
    svg_path=HERE/'dimension_check_r3_1to1.svg';svg_path.write_text('\n'.join(svg))
    subprocess.run(['rsvg-convert','-f','pdf','-o',str(HERE/'dimension_check_r3_1to1.pdf'),str(svg_path)],check=True)
    subprocess.run(['rsvg-convert','-w','1782','-h','1260','-o',str(HERE/'dimension_check_r3_1to1_preview.png'),str(svg_path)],check=True)
    pdf_bytes = (HERE/'dimension_check_r3_1to1.pdf').read_bytes()
    decoded_streams = []
    for stream in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream',pdf_bytes,re.S):
        try:
            decoded_streams.append(zlib.decompress(stream.group(1)))
        except (ValueError,zlib.error):
            continue
    # Cairo may place page dictionaries in a compressed object stream.
    searchable_pdf = b'\n'.join([pdf_bytes]+decoded_streams)
    media = re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]', searchable_pdf)
    assert media, 'PDF physical MediaBox missing'
    page_mm = [float(v)*25.4/72 for v in media.groups()]
    assert math.dist(page_mm,[297,210]) < .001, page_mm
    ruler_lengths = []
    for stream in decoded_streams:
        content = stream.decode('latin1')
        for path in re.finditer(r'([\d.-]+) ([\d.-]+) m ([\d.-]+) ([\d.-]+) l S',content):
            x1,y1,x2,y2 = [float(v) for v in path.groups()]
            if abs(y1-y2)<.001 and abs(x1-25*72/25.4)<.01 and abs(y1-166*72/25.4)<.01:
                ruler_lengths.append(abs(x2-x1)*25.4/72)
    assert len(ruler_lengths) == 1 and abs(ruler_lengths[0]-100)<.001, ruler_lengths
    after=hashlib.sha256(PCB.read_bytes()).hexdigest()
    assert before==after
    evidence={'source_pcb_sha256':before,'source_unchanged':True,'geometry_pad_centers_match_native_pcbnew':True,
              'page_mm':[297,210],'drawing_board_mm':[width,height],'calibration_ruler_mm':100,
              'native_pcb_pad_count':len(native),'conditional_Q2_clearance':conditional['all_conditional_body_envelopes_nonoverlapping'],
              'minimum_conditional_Q2_body_gap_mm':conditional['minimum_conditional_body_gap_mm'],
              'pdf_verified_page_mm':page_mm,'pdf_verified_100mm_ruler_lengths_mm':ruler_lengths,
              'new_socket_checks':socket_checks,'new_socket_F_Fab_overlap_pairs':new_fab_overlaps,
              'new_socket_refs':['J10','J11','J12'],'new_socket_geometry':{ref:{'position_mm':parts[ref]['position_mm'],'rotation_deg':parts[ref]['rotation_deg'],'pad_count':len(parts[ref]['pads']),'pads':parts[ref]['pads'],'body_bbox_mm':parts[ref]['bounds_by_layer_mm'].get('F.Fab')} for ref in ['J10','J11','J12']},
              'artifacts':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [HERE/'geometry_snapshot.json',HERE/'component_dimensions_r3.csv',HERE/'q2_resistor_conditional_clearance.json',svg_path,HERE/'dimension_check_r3_1to1.pdf',HERE/'dimension_check_r3_1to1_preview.png']}}
    dump(HERE/'dimension_review_evidence.json',evidence)
    print(json.dumps(evidence,indent=2))


if __name__=='__main__':
    main()
