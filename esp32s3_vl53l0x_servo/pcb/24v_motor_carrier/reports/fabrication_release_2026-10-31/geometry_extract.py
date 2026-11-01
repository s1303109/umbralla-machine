from pathlib import Path
import sys, math, json, hashlib, datetime, collections
sys.path.insert(0, '/workspace/esp32s3_vl53l0x_servo/pcb/24v_motor_carrier/scripts')
from sexpr import parse,child,children,properties,walk
root=Path(__file__).resolve().parents[2]
out=Path(__file__).resolve().parent
src=root/'esp32s3_24v_carrier.kicad_pcb'
b=parse(src.read_text())
def xy(n,k='at'):
    v=child(n,k)
    return [float(z) for z in v[1:3]] if v else None
def angle(n):
    v=child(n,'at',[])
    return float(v[3]) if len(v)>3 else 0.
def trans(p, origin, deg):
    a=math.radians(deg)
    return [round(origin[0]+p[0]*math.cos(a)+p[1]*math.sin(a),6),round(origin[1]-p[0]*math.sin(a)+p[1]*math.cos(a),6)]
def bbox(pts):
    return [min(p[0] for p in pts),min(p[1] for p in pts),max(p[0] for p in pts),max(p[1] for p in pts)]
def dims(bb):return [round(bb[2]-bb[0],6),round(bb[3]-bb[1],6)]
def shape_pts(s):
    if s[0].endswith('_rect'):
        a=xy(s,'start');z=xy(s,'end')
        return [a,[a[0],z[1]],z,[z[0],a[1]]]
    if s[0].endswith('_line'):return [xy(s,'start'),xy(s,'end')]
    if s[0].endswith('_poly'):return [list(map(float,x[1:])) for x in child(s,'pts')[1:]]
    if s[0].endswith('_circle'):
        a=xy(s,'center');z=xy(s,'end');r=math.dist(a,z)
        return [[a[0]-r,a[1]-r],[a[0]+r,a[1]+r]]
    return []
edges=[s for s in b if isinstance(s,list) and s and s[0].startswith('gr_') and child(s,'layer',[None,None])[1]=='Edge.Cuts']
edgepoints=[p for s in edges for p in shape_pts(s)]
edge_segs=[{'start':xy(s,'start'),'end':xy(s,'end')} for s in edges]
edge_poly=[xy(edges[0],'start')]
for i in range(len(edges)):
    for s in edges:
        p=xy(s,'start'); q=xy(s,'end')
        if p==edge_poly[-1] and q not in edge_poly:edge_poly.append(q);break
        if q==edge_poly[-1] and p not in edge_poly:edge_poly.append(p);break
def inside(p):
    x,y=p;result=False
    for i,a in enumerate(edge_poly):
        c=edge_poly[(i+1)%len(edge_poly)]
        if (a[1]>y)!=(c[1]>y) and x<(c[0]-a[0])*(y-a[1])/(c[1]-a[1])+a[0]:result=not result
    return result
def pdist(p,a,z):
    t=max(0,min(1,((p[0]-a[0])*(z[0]-a[0])+(p[1]-a[1])*(z[1]-a[1]))/(math.dist(a,z)**2)))
    return math.dist(p,[a[0]+t*(z[0]-a[0]),a[1]+t*(z[1]-a[1])])
def edgedist(p):return min(pdist(p,s['start'],s['end']) for s in edge_segs)
fps=[]; pads=[]
for fp in children(b,'footprint'):
    prop=properties(fp);ref=prop['Reference'];origin=xy(fp);rot=angle(fp)
    layer_shapes={}
    for s in fp:
        if isinstance(s,list) and s and s[0].startswith('fp_'):
            layer=child(s,'layer',[None,None])[1]
            pts=shape_pts(s)
            if pts:layer_shapes.setdefault(layer,[]).extend(trans(p,origin,rot) for p in pts)
    localpads=[]
    for p in children(fp,'pad'):
        drill=child(p,'drill',[]); drillnums=[float(x) for x in drill[1:] if not isinstance(x,list) and x!='oval']
        size=xy(p,'size');local=xy(p);pos=trans(local,origin,rot)
        d={'ref':ref,'pin':p[1],'kind':p[2],'shape':p[3],'local_mm':local,'position_mm':pos,'size_mm':size,'drill_mm':drillnums,'net':child(p,'net',[None,None,None])[-1],'center_to_edge_mm':round(edgedist(pos),6),'center_inside_board':inside(pos)}
        if p[2]=='thru_hole' and drillnums:d['annular_ring_nominal_mm']=round((min(size)-max(drillnums))/2,6)
        pads.append(d);localpads.append(d)
    libfile=root/'CarrierDraft.pretty'/(str(fp[1]).split(':')[-1]+'.kicad_mod')
    lib=parse(libfile.read_text()) if libfile.exists() else None
    libpads={str(p[1]):p for p in children(lib,'pad')} if lib else {}
    differences=[]
    for d in localpads:
        p=libpads.get(d['pin'])
        if p is not None:
            if d['local_mm']!=xy(p):differences.append({'pin':d['pin'],'field':'local_mm','board':d['local_mm'],'library':xy(p)})
            if d['size_mm']!=xy(p,'size'):differences.append({'pin':d['pin'],'field':'size_mm','board':d['size_mm'],'library':xy(p,'size')})
    fps.append({'ref':ref,'value':prop.get('Value'),'footprint':fp[1],'position_mm':origin,'rotation_deg':rot,'bounds_by_layer_mm':{l:bbox(ps) for l,ps in layer_shapes.items()},'pads':localpads,'pad_vs_library_differences':differences})
result={'board_source':str(src),'sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'mtime_utc':datetime.datetime.fromtimestamp(src.stat().st_mtime,datetime.timezone.utc).isoformat(),'format_version':child(b,'version')[1],'generator_version':child(b,'generator_version')[1],'thickness_mm':float(child(child(b,'general'),'thickness')[1]),'outline_bbox_mm':bbox(edgepoints),'outline_dimensions_mm':dims(bbox(edgepoints)),'outline_polygon_mm':edge_poly,'outline_segments':edge_segs,'components':fps,'tracks_count':len(children(b,'segment')),'vias_count':len(children(b,'via')),'zones_count':len(children(b,'zone'))}
result['track_width_counts']=dict(collections.Counter(float(child(x,'width')[1]) for x in children(b,'segment')))
result['via_size_drill_counts']=dict(collections.Counter(str([float(child(x,'size')[1]),float(child(x,'drill')[1])]) for x in children(b,'via')))
result['pads_outside_board']=[p for p in pads if not p['center_inside_board']]
result['courtyard_overlap_bbox']=[]
for i,f in enumerate(fps):
    aa=f['bounds_by_layer_mm'].get('F.CrtYd')
    if not aa:continue
    for g in fps[i+1:]:
        bb=g['bounds_by_layer_mm'].get('F.CrtYd')
        if bb and min(aa[2],bb[2])>max(aa[0],bb[0]) and min(aa[3],bb[3])>max(aa[1],bb[1]):result['courtyard_overlap_bbox'].append([f['ref'],g['ref'],[max(aa[0],bb[0]),max(aa[1],bb[1]),min(aa[2],bb[2]),min(aa[3],bb[3])]])
result['fab_overlap_bbox']=[]
for i,f in enumerate(fps):
    aa=f['bounds_by_layer_mm'].get('F.Fab')
    if not aa:continue
    for g in fps[i+1:]:
        bb=g['bounds_by_layer_mm'].get('F.Fab')
        if bb and min(aa[2],bb[2])>max(aa[0],bb[0]) and min(aa[3],bb[3])>max(aa[1],bb[1]):result['fab_overlap_bbox'].append([f['ref'],g['ref'],[max(aa[0],bb[0]),max(aa[1],bb[1]),min(aa[2],bb[2]),min(aa[3],bb[3])]])
out.joinpath('geometry_snapshot.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print('GEOMETRY_SNAPSHOT', out/'geometry_snapshot.json', result['sha256'])
