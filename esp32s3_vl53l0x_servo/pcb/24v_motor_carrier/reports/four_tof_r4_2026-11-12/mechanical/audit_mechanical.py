"""Read-only R4 native geometry audit and source-bound 1:1 hole drawing.

All outputs stay in this directory. Generic envelopes are not real-part measurements.
"""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import csv, hashlib, html, itertools, json, math, re, subprocess, sys, zipfile, zlib
import pcbnew as P
sys.path.insert(0,'/tmp/pcb-geometry-20261031/deps')
from shapely.geometry import Polygon, Point, box

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
REPORT=HERE.parent
PCB=PROJECT/'esp32s3_24v_carrier.kicad_pcb'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def xy(v):return [round(P.ToMM(v.x),6),round(P.ToMM(v.y),6)]
def geometry(board):
    parts={}
    for f in board.GetFootprints():
        bounds={}
        for layer in [P.F_Fab,P.F_CrtYd]:
            rects=[]
            for g in f.GraphicalItems():
                if g.GetLayer()==layer and hasattr(g,'GetShape') and g.GetShape()==P.SHAPE_T_RECT:
                    a,b=xy(g.GetStart()),xy(g.GetEnd())
                    rects.append([min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])])
            if rects:bounds['F.Fab' if layer==P.F_Fab else 'F.CrtYd']=[min(r[0] for r in rects),min(r[1] for r in rects),max(r[2] for r in rects),max(r[3] for r in rects)]
        pads={}
        for p in f.Pads():
            pads[p.GetNumber()]={'position_mm':xy(p.GetPosition()),'size_mm':xy(p.GetSize()),'drill_mm':xy(p.GetDrillSize()),
                'kind':'pth' if p.GetAttribute()==P.PAD_ATTRIB_PTH else 'npth','shape':'circle' if p.GetShape()==P.PAD_SHAPE_CIRCLE else 'rect',
                'orientation_deg':p.GetOrientationDegrees(),'net':p.GetNetname() or None}
        parts[f.GetReference()]={'position_mm':xy(f.GetPosition()),'rotation_deg':f.GetOrientationDegrees(),'footprint':f.GetFPIDAsString(),'bounds_by_layer_mm':bounds,'pads':pads}
    edges=[]
    for g in board.GetDrawings():
        if g.GetLayer()==P.Edge_Cuts:
            assert g.GetShape()==P.SHAPE_T_SEGMENT
            edges.append([xy(g.GetStart()),xy(g.GetEnd())])
    return parts,edges

def profile(edges):
    points=[edges[0][0],edges[0][1]];remaining=edges[1:]
    while remaining:
        for i,(a,b) in enumerate(remaining):
            if a==points[-1]:points.append(b)
            elif b==points[-1]:points.append(a)
            else:continue
            remaining.pop(i);break
        else:raise ValueError('Board profile is not a single closed loop')
    assert points[0]==points[-1];poly=Polygon(points);assert poly.is_valid
    return points,poly

def svg_render(parts,vertices,source_hash,one_to_one=True):
    if one_to_one:
        width,height=297,210;ox,oy=25,62
    else:width,height=116,103;ox,oy=12,13
    xmin,ymin=min(v[0] for v in vertices),min(v[1] for v in vertices)
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}">',f'<rect width="{width}" height="{height}" fill="white"/>','<style>text{font-family:DejaVu Sans,sans-serif;fill:#17324a}</style>']
    def text(x,y,s,size=2.2,color='#17324a'):
        svg.append(f'<text x="{x:.4f}" y="{y:.4f}" font-size="{size}" fill="{color}">{html.escape(str(s))}</text>')
    def line(x1,y1,x2,y2,width=.15,color='#304b5b'):
        svg.append(f'<path d="M{x1:.4f},{y1:.4f} L{x2:.4f},{y2:.4f}" fill="none" stroke="{color}" stroke-width="{width}"/>')
    def pos(x,y):return ox+x-xmin,oy+y-ymin
    if one_to_one:
        text(15,15,'R4 FOUR-ToF PCB - ACTUAL-SIZE HOLE / ASSEMBLY REVIEW',4.3)
        text(15,23,'Top view. Print A4 landscape at 100% / Actual size. Disable Fit / Shrink.',3)
        text(15,30,'Measure the 100 mm calibration line before checking physical parts.',2.8)
        text(15,37,'PCB SHA-256: '+source_hash,2.15)
        text(15,44,'3V3 / GND / SCL / SDA / NC / XSHUT: new J13 ToF4; J12 now ToF3.',2.6)
    else:text(6,6,'R4 FOUR ToF - TOP / ASSEMBLY',3.2)
    pts=' '.join(f'{pos(x,y)[0]:.4f},{pos(x,y)[1]:.4f}' for x,y in vertices)
    svg.append(f'<polygon points="{pts}" fill="#f2f9f5" stroke="#276d4b" stroke-width=".2"/>')
    for ref,f in parts.items():
        b=f['bounds_by_layer_mm'].get('F.Fab')
        if b:
            x,y=pos(b[0],b[1]); color='#006caa' if ref=='J13' else '#1b7a54' if ref=='J12' else '#6a7e8c'
            fill='#d7efff' if ref=='J13' else '#d9f4e5' if ref=='J12' else 'none'
            svg.append(f'<rect x="{x:.4f}" y="{y:.4f}" width="{b[2]-b[0]:.4f}" height="{b[3]-b[1]:.4f}" fill="{fill}" stroke="{color}" stroke-width=".15"/>')
            if ref=='R3':text(x+b[2]-b[0]+1.6,y+1.8,ref,1.8,color)
            else:text(x,y-.65,ref,1.8,color)
        for pin,p in f['pads'].items():
            x,y=pos(*p['position_mm']);w,h=p['size_mm'];d=p['drill_mm'][0]
            if p['kind']=='pth':
                if p['shape']=='rect':svg.append(f'<rect x="{x-w/2:.4f}" y="{y-h/2:.4f}" width="{w:.4f}" height="{h:.4f}" fill="#edcc78" stroke="#946e18" stroke-width=".08"/>')
                else:svg.append(f'<ellipse cx="{x:.4f}" cy="{y:.4f}" rx="{w/2:.4f}" ry="{h/2:.4f}" fill="#edcc78" stroke="#946e18" stroke-width=".08"/>')
            svg.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="{d/2:.4f}" fill="white" stroke="#39464c" stroke-width=".07"/>')
            if ref in ['J12','J13','J10','J11','J1','J8','J9','Q2']:text(x-.48,y+2.8,pin,1.45)
    for ref in ['JP2','JP3']:
        a,b=[pos(*parts[ref]['pads'][str(i)]['position_mm']) for i in [1,2]];line(*a,*b,.45,'#2672b8')
    if one_to_one:
        bw=max(v[0] for v in vertices)-xmin;bh=max(v[1] for v in vertices)-ymin
        line(ox,oy-8,ox+bw,oy-8)
        for x in [ox,ox+bw]:line(x,oy-10,x,oy-2)
        text(ox+35,oy-9.5,f'{bw:.2f} mm',2.8)
        line(ox-6,oy,ox-6,oy+bh)
        for y in [oy,oy+bh]:line(ox-8,y,ox-2,y)
        text(ox-18,oy+bh/2,f'{bh:.2f}',2.5);text(ox-17,oy+bh/2+4,'mm',2.4)
        text(143,57,'CURRENT CAD (mm) / PIN ORDER',3)
        notes=['J13 ToF4: pin1=3V3; pin2=GND','pin3=SCL12; pin4=SDA11','pin5=NC; pin6=XSHUT GPIO6',
            'J12 ToF3: pin1=3V3; pin2=GND','pin3=SCL9; pin4=SDA8','pin5=NC; pin6=XSHUT GPIO5',
            'J12/J13 pitch 2.54; holes 1.10','J12/J13 pad 2.00; pin1 square',
            'A1: 22+22; pitch 2.54; rows 25.40','J10: 3V3 / DAT42 / GND','J11: S1 / 3V3 / GND',
            'JP2 + JP3: shunt 1-2 for 3.3V','J5 and ECHO divider R4/R5 removed',
            'D1 band K -> MOTOR+; A -> GND','123 component/mounting holes shown','3 NPTH mounting holes: diameter 2.70',
            'Housing / lead dimensions need dry fit','Current firmware retained; R4 pending']
        for i,s in enumerate(notes):text(143,64+i*5.4,s,2.55)
        text(25,151,'Generic body envelopes only. Hole centers come from the current native PCB.',2.5)
        text(25,158,'100 mm calibration:',2.8);line(25,166,125,166,.2,'#111111')
        for i in range(11):
            line(25+i*10,163 if i in [0,5,10] else 164,25+i*10,169,.2,'#111111');text(24+i*10,173,i*10,2.2)
        text(15,188,'Unbranded socket body, lead fit, power-contact rating and physical four-sensor operation remain unverified.',2.6)
        text(15,195,'2026-11-12 UTC - source CAD and current device firmware were not modified by this audit.',2.5)
    else:text(6,99,'J13 ToF4 (blue) / J12 ToF3 (green); pin1 is square.',2.1)
    svg.append('</svg>');return '\n'.join(svg)

def main():
    before_hash=sha(PCB)
    with zipfile.ZipFile(REPORT/'source_before_r4.zip') as z:
        original=HERE/'baseline_readonly.kicad_pcb'
        original.write_bytes(z.read('pcb/24v_motor_carrier/esp32s3_24v_carrier.kicad_pcb'))
    old_board=P.LoadBoard(str(original));board=P.LoadBoard(str(PCB))
    old,old_edges=geometry(old_board);parts,edges=geometry(board);vertices,poly=profile(edges)
    checks=[]
    def check(n,ok,detail=None):checks.append({'name':n,'pass':bool(ok),**({'detail':detail} if detail is not None else {})})
    check('Only J5/R4/R5 removed, only J13 added',set(old)-set(parts)=={'J5','R4','R5'} and set(parts)-set(old)=={'J13'})
    differences=[];matching_pads=0
    for ref in set(old)&set(parts):
        for field in ['position_mm','rotation_deg','footprint','bounds_by_layer_mm']:
            if old[ref][field]!=parts[ref][field]:differences.append([ref,field])
        if set(old[ref]['pads'])!=set(parts[ref]['pads']):differences.append([ref,'pad numbers'])
        for pin,a in old[ref]['pads'].items():
            b=parts[ref]['pads'].get(pin,{})
            da={k:v for k,v in a.items() if k!='net'};db={k:v for k,v in b.items() if k!='net'}
            if da!=db:differences.append([ref,pin,'pad geometry'])
            else:matching_pads+=1
    check('All 117 retained pad geometries and all retained footprint positions/envelopes unchanged',not differences and matching_pads==117,differences)
    normalized=lambda es:sorted(sorted(tuple(p) for p in e) for e in es)
    check('Board outline exactly unchanged',normalized(edges)==normalized(old_edges))
    check('Board thickness unchanged at 1.6 mm',P.ToMM(board.GetDesignSettings().GetBoardThickness())==P.ToMM(old_board.GetDesignSettings().GetBoardThickness())==1.6)
    a1rows=[[parts['A1']['pads'][f'{row}.{i}']['position_mm'] for i in range(1,23)] for row in ['J1','J2']]
    rowpitch=[[round(math.dist(a,b),6) for a,b in zip(row,row[1:])] for row in a1rows]
    rowgaps=[round(math.dist(a,b),6) for a,b in zip(*a1rows)]
    check('A1 independently measures 22+22 holes, 2.54 pitch and 25.40 row spacing',all(p==2.54 for row in rowpitch for p in row) and rowgaps==[25.4]*22)
    connectors={}
    for ref,f in parts.items():
        if ref.startswith('J'):
            ps=[p['position_mm'] for _,p in sorted(f['pads'].items(),key=lambda x:int(x[0]))]
            connectors[ref]={'pin_count':len(ps),'pitch_mm':[round(math.dist(a,b),6) for a,b in zip(ps,ps[1:])]}
    check('All cable sockets/headers/jumpers independently measure 2.54mm pitch',all(d==2.54 for v in connectors.values() for d in v['pitch_mm']))
    j13=parts['J13'];j12=parts['J12'];newpads=[j13['pads'][str(i)] for i in range(1,7)]
    pitch=[round(math.dist(a['position_mm'],b['position_mm']),6) for a,b in zip(newpads,newpads[1:])]
    check('J13 placed at former J5 anchor (155.254,68.735), rotation 0',j13['position_mm']==old['J5']['position_mm']==[155.254,68.735] and j13['rotation_deg']==0)
    check('J13 six holes 2.54 pitch, drill1.10, pad2.00, square pin1',len(j13['pads'])==6 and pitch==[2.54]*5 and all(p['drill_mm']==[1.1,1.1] and p['size_mm']==[2.,2.] for p in newpads) and newpads[0]['shape']=='rect')
    check('J13 pin order left-to-right 3V3/GND/SCL12/SDA11/NC/XS6',all(a['position_mm'][0]<b['position_mm'][0] and a['position_mm'][1]==b['position_mm'][1] for a,b in zip(newpads,newpads[1:])) and [p['net'] for p in newpads[:4]]==['3V3','GND','TOF2_SCL','TOF2_SDA'] and newpads[4]['net'].startswith('unconnected-') and newpads[5]['net']=='TOF4_XSHUT')
    overlaps={};newgaps={}
    for layer in ['F.Fab','F.CrtYd']:
        shapes={r:box(*f['bounds_by_layer_mm'][layer]) for r,f in parts.items() if layer in f['bounds_by_layer_mm']}
        overlaps[layer]=[{'a':a,'b':b,'area_mm2':round(sa.intersection(sb).area,6)} for (a,sa),(b,sb) in itertools.combinations(shapes.items(),2) if sa.intersection(sb).area>1e-8]
        newgaps[layer]=sorted([{'other':r,'gap_mm':round(shapes['J13'].distance(s),6)} for r,s in shapes.items() if r!='J13'],key=lambda x:x['gap_mm'])
    check('J13 generic body/courtyard do not overlap any retained envelope',not any(o['a']=='J13' or o['b']=='J13' for v in overlaps.values() for o in v))
    check('J13 generic body and courtyard fully inside board',all(box(*j13['bounds_by_layer_mm'][layer]).difference(poly).area<1e-8 for layer in ['F.Fab','F.CrtYd']))
    outside=[{'ref':r,'area_outside_mm2':round(box(*f['bounds_by_layer_mm']['F.Fab']).difference(poly).area,6)} for r,f in parts.items() if 'F.Fab' in f['bounds_by_layer_mm'] and box(*f['bounds_by_layer_mm']['F.Fab']).difference(poly).area>1e-8]
    holes=[]
    for r,f in parts.items():
        for pin,p in f['pads'].items():holes.append({'id':r+'.'+pin,'kind':p['kind'],'position_mm':p['position_mm'],'diameter_mm':p['drill_mm'][0]})
    component_holes=len(holes)
    for t in board.GetTracks():
        if isinstance(t,P.PCB_VIA):holes.append({'id':'via:'+t.m_Uuid.AsString(),'kind':'via','position_mm':xy(t.GetStart()),'diameter_mm':P.ToMM(t.GetDrillValue())})
    nearest=sorted([{'a':a['id'],'b':b['id'],'edge_gap_mm':round(math.dist(a['position_mm'],b['position_mm'])-(a['diameter_mm']+b['diameter_mm'])/2,6)} for a,b in itertools.combinations(holes,2)],key=lambda d:d['edge_gap_mm'])
    j13hole_gaps=sorted([r for r in nearest if r['a'].startswith('J13.') or r['b'].startswith('J13.')],key=lambda d:d['edge_gap_mm'])
    check('All holes within profile and J13 drill clearance >=0.45mm',all(poly.contains(Point(h['position_mm'])) and Point(h['position_mm']).distance(poly.boundary)>=h['diameter_mm']/2 for h in holes) and j13hole_gaps[0]['edge_gap_mm']>=.45)
    # Reference TO-92 body projection only; does not identify the actual C331 part.
    qx,qy=parts['Q2']['pads']['B']['position_mm'];qb=box(qx-2.35,qy-2.6,qx+2.35,qy+2.6)
    qclear=[{'resistor':r,'gap_mm':round(qb.distance(box(*parts[r]['bounds_by_layer_mm']['F.Fab'])),6),'overlap':qb.intersection(box(*parts[r]['bounds_by_layer_mm']['F.Fab'])).area>1e-8} for r in ['R1','R2','R3']]
    check('Conditional Q2 4.7mm x5.2mm XY union disjoint from R1/R2/R3',not any(x['overlap'] for x in qclear))
    with (HERE/'component_holes_r4.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['Reference','Pad','X_mm','Y_mm','Drill_mm','Pad_width_mm','Pad_height_mm','Kind','Net'])
        for ref,part in sorted(parts.items()):
            for pin,p in part['pads'].items():w.writerow([ref,pin,*p['position_mm'],p['drill_mm'][0],*p['size_mm'],p['kind'],p['net'] or 'NC'])
    for name,one in [('dimension_check_r4_1to1',True),('pcb_front_r4',False)]:
        svg=HERE/(name+'.svg');svg.write_text(svg_render(parts,vertices,before_hash,one))
        subprocess.run(['rsvg-convert','-w','1782' if one else '1392','-o',str(HERE/(name+'.png')),str(svg)],check=True)
        if one:subprocess.run(['rsvg-convert','-f','pdf','-o',str(HERE/(name+'.pdf')),str(svg)],check=True)
    pdf=(HERE/'dimension_check_r4_1to1.pdf').read_bytes();streams=[]
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream',pdf,re.S):
        try:streams.append(zlib.decompress(m.group(1)))
        except zlib.error:pass
    media=re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]',b'\n'.join([pdf]+streams));page=[float(v)*25.4/72 for v in media.groups()]
    ruler=[]
    for s in streams:
        for m in re.finditer(r'([\d.-]+) ([\d.-]+) m ([\d.-]+) ([\d.-]+) l S',s.decode('latin1')):
            a,b,c,d=map(float,m.groups())
            if abs(b-d)<.001 and abs(a-25*72/25.4)<.01 and abs(b-166*72/25.4)<.01:ruler.append(abs(c-a)*25.4/72)
    check('PDF A4 landscape physical page and exact 100mm ruler verified',math.dist(page,[297,210])<.001 and len(ruler)==1 and abs(ruler[0]-100)<.001,{'page_mm':page,'ruler_mm':ruler})
    check('Source PCB unchanged during read-only audit',sha(PCB)==before_hash)
    result={'status':'PASS' if all(c['pass'] for c in checks) else 'FAIL','generated_utc':datetime.now(timezone.utc).isoformat(),'source_pcb_sha256':before_hash,
        'baseline_zip_sha256':sha(REPORT/'source_before_r4.zip'),'baseline_pcb_sha256':sha(original),'checks':checks,
        'scope':'Native CAD hole centers, nominal pad/drill dimensions and generic envelopes only. No real socket/body measurement or powered assembly test.',
        'profile':{'bounds_mm':list(poly.bounds),'size_mm':[round(poly.bounds[2]-poly.bounds[0],6),round(poly.bounds[3]-poly.bounds[1],6)],'area_mm2':poly.area,'vertices_mm':vertices,'thickness_mm':1.6},
        'counts':{'footprints':len(parts),'component_and_mounting_pads':component_holes,'drills_by_kind':dict(Counter(h['kind'] for h in holes)),'total_drill_holes':len(holes)},
        'A1_rows':{'pitch_mm':rowpitch,'row_spacing_mm':rowgaps},'connectors':connectors,
        'retained_pad_geometries':matching_pads,'J13':j13,'J12':j12,'all_parts':parts,'generic_envelope_overlaps':overlaps,'J13_nearest_envelope_gaps':newgaps,
        'F_Fab_outside_board':outside,'inherited_A1_note':'Generic A1 body extends into USB-access notch; unchanged from baseline and subject to actual dev-board/plug dry fit.',
        'minimum_hole_edge_to_profile_mm':min(Point(h['position_mm']).distance(poly.boundary)-h['diameter_mm']/2 for h in holes),
        'closest_hole_pairs':nearest[:12],'J13_closest_hole_pairs':j13hole_gaps[:12],
        'conditional_Q2_reference_union_bbox_mm':list(qb.bounds),'conditional_Q2_to_resistors':qclear,
        'print_evidence':{'PDF_page_mm':page,'calibration_line_mm':ruler,'drawing_units':'SVG mm; source positions translated only, scale=1'},
        'artifacts':{p.name:sha(p) for p in HERE.iterdir() if p.suffix in ['.svg','.png','.pdf']}}
    (HERE/'mechanical_audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'counts':result['counts'],'failures':[c for c in checks if not c['pass']],'J13_nearest':newgaps,'print_evidence':result['print_evidence']},indent=2))
    raise SystemExit(0 if result['status']=='PASS' else 1)

if __name__=='__main__':main()
