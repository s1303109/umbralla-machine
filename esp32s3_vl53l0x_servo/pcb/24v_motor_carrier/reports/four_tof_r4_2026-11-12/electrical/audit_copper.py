"""Independent geometric net separation on the current filled native PCB.

No CAD writes. Native DRC remains authoritative; this separately reconstructs
pad/track/via/filled-zone geometry to catch a 5V trace crossing the new J13 pads.
"""
from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime, timezone
import hashlib, itertools, json, sys
import pcbnew as P
HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
sys.path.insert(0,str(PROJECT/'scripts'))
sys.path.insert(0,'/tmp/pcb-geometry-20261031/deps')
from sexpr import parse, child, children
from shapely.geometry import Point, LineString, Polygon, box
from shapely import affinity, make_valid
from shapely.ops import unary_union, nearest_points

def xy(v):return [P.ToMM(v.x),P.ToMM(v.y)]
def disk(pos,r):return Point(pos).buffer(r,quad_segs=128)
def main():
    path=PROJECT/'esp32s3_24v_carrier.kicad_pcb';digest=hashlib.sha256(path.read_bytes()).hexdigest()
    board=P.LoadBoard(str(path));tree=parse(path.read_text());shapes=[];target_pads=[]
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetAttribute()!=P.PAD_ATTRIB_PTH:continue
            pos=xy(p.GetPosition());w,h=xy(p.GetSize())
            if p.GetShape()==P.PAD_SHAPE_CIRCLE:
                assert abs(w-h)<1e-9;g=disk(pos,w/2)
            elif p.GetShape()==P.PAD_SHAPE_RECT:
                g=affinity.rotate(box(pos[0]-w/2,pos[1]-h/2,pos[0]+w/2,pos[1]+h/2),-p.GetOrientationDegrees(),origin=pos)
            else:raise ValueError('Unsupported pad shape')
            for layer in [P.F_Cu,P.B_Cu]:
                assert p.IsOnLayer(layer)
                item={'id':f.GetReference()+'.'+p.GetNumber(),'net':p.GetNetname(),'layer':board.GetLayerName(layer),'shape':g,'kind':'pad'}
                shapes.append(item)
                if f.GetReference()=='J13' or p.GetNetname() in ['TOF1_XSHUT','TOF3_XSHUT','TOF4_XSHUT']:target_pads.append(item)
    for t in board.GetTracks():
        if isinstance(t,P.PCB_VIA):
            g=disk(xy(t.GetStart()),P.ToMM(t.GetWidth(P.F_Cu))/2)
            for l in [P.F_Cu,P.B_Cu]:shapes.append({'id':t.m_Uuid.AsString(),'net':t.GetNetname(),'layer':board.GetLayerName(l),'shape':g,'kind':'via'})
        else:
            assert t.GetClass()=='PCB_TRACK'
            g=LineString([xy(t.GetStart()),xy(t.GetEnd())]).buffer(P.ToMM(t.GetWidth())/2,quad_segs=128)
            shapes.append({'id':t.m_Uuid.AsString(),'net':t.GetNetname(),'layer':board.GetLayerName(t.GetLayer()),'shape':g,'kind':'track'})
    filled_count=0
    for zone in children(tree,'zone'):
        net=child(zone,'net')[-1]
        for p in children(zone,'filled_polygon'):
            vertices=[list(map(float,v[1:3])) for v in child(p,'pts')[1:]]
            shapes.append({'id':'zone:'+str(filled_count),'net':net,'layer':child(p,'layer')[1],'shape':make_valid(Polygon(vertices)),'kind':'zone'})
            filled_count+=1
    assert filled_count,'No saved filled zones: run after fresh native refill'
    groups=defaultdict(list)
    for s in shapes:groups[(s['layer'],s['net'])].append(s['shape'])
    unions={key:unary_union(geoms) for key,geoms in groups.items()};gaps=[]
    for (a,ga),(b,gb) in itertools.combinations(unions.items(),2):
        if a[0]!=b[0] or a[1]==b[1]:continue
        gaps.append({'layer':a[0],'net_a':a[1],'net_b':b[1],'clearance_mm':round(ga.distance(gb),9),'nearest_points_mm':[list(p.coords)[0] for p in nearest_points(ga,gb)]})
    gaps.sort(key=lambda d:d['clearance_mm'])
    local=[]
    for t in target_pads:
        candidates=[{'other_net':k[1],'clearance_mm':round(t['shape'].distance(g),9)} for k,g in unions.items() if k[0]==t['layer'] and k[1]!=t['net']]
        candidates.sort(key=lambda d:d['clearance_mm'])
        local.append({'pad':t['id'],'net':t['net'],'layer':t['layer'],'nearest_other_nets':candidates[:4]})
    failures=[g for g in gaps if g['clearance_mm']<.199]
    unchanged=hashlib.sha256(path.read_bytes()).hexdigest()==digest
    result={'status':'PASS' if not failures and unchanged else 'FAIL','generated_utc':datetime.now(timezone.utc).isoformat(),'source_pcb_sha256':digest,
        'method':'Independent Shapely reconstruction of native pad/track/via geometry and saved filled-zone polygons, grouped by layer and net. 128 circle segments/quadrant. Native DRC is a separate check.',
        'scope':'Geometric other-net separation, including all J13 pads and every XSHUT pad. Does not measure real connector/cable voltage or verify firmware.',
        'nominal_design_clearance_mm':.2,'comparison_floor_mm':.199,'tolerance_reason':'1um allowance for decimal quantization and polygon approximation; actual minima reported.',
        'counts':dict(Counter(s['kind'] for s in shapes)),'different_net_pairs_tested':len(gaps),'minimum_clearance_mm':gaps[0]['clearance_mm'],
        'closest_different_net_pairs':gaps[:20],'violations_below_0p199mm':failures,'J13_and_XSHUT_pad_clearances':local,
        'source_unchanged':unchanged,'no_HC_copper_net':not any('HC_' in s['net'] for s in shapes)}
    if not result['no_HC_copper_net']:result['status']='FAIL'
    (HERE/'copper_audit.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['status','counts','different_net_pairs_tested','minimum_clearance_mm','violations_below_0p199mm','no_HC_copper_net']},indent=2))
    raise SystemExit(0 if result['status']=='PASS' else 1)

if __name__=='__main__':main()
