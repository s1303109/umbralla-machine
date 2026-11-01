#!/usr/bin/env python3
"""Apply the reviewed prototype fixes in place, preserving the user's routing.

Requires pcbnew 10. Makes an immutable source backup before the first edit.
Does not operate serial devices or energize hardware.
"""
from pathlib import Path
import copy
import hashlib
import json
import math
import sys
import zipfile
import pcbnew as P

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sexpr import parse, dumps, child, children, properties, set_property, Quoted as Q

ROOT = Path(__file__).resolve().parents[1]
NAME = 'esp32s3_24v_carrier'
REPORT = ROOT / 'reports/fabrication_release_2026-10-31'
LIB = ROOT / 'CarrierDraft.pretty'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pos(x, y):
    return P.VECTOR2I(P.FromMM(x), P.FromMM(y))


def xy(v):
    return (P.ToMM(v.x), P.ToMM(v.y))


def save_tree(path, tree):
    path.write_text(dumps(tree) + '\n')


def backup():
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / 'source_before_revision.zip'
    if path.exists():
        return
    files = [p for p in ROOT.iterdir() if p.is_file() and
             p.suffix in {'.kicad_pcb', '.kicad_sch', '.kicad_pro', '.kicad_sym', '.json', '.csv'}]
    files += [p for p in LIB.iterdir() if p.is_file()]
    files += [p for p in (ROOT/'scripts').iterdir() if p.is_file()]
    manifest = {str(p.relative_to(ROOT)):sha(p) for p in files}
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as out:
        for p in files:
            out.write(p, str(p.relative_to(ROOT)))
        out.writestr('backup_manifest.json', json.dumps(manifest, indent=2))
    (REPORT/'source_before_revision_hashes.json').write_text(json.dumps(manifest, indent=2)+'\n')


def update_library():
    for n in (2, 3):
        f = parse((LIB/f'Header_1x{n}_P2.54.kicad_mod').read_text())
        name = f'Socket_1x{n}_P2.54_Power_VERIFY'
        f[1] = Q(name)
        child(f, 'descr')[1] = Q('User-confirmed 2.54mm socket pitch; 1.10mm hole / 2.00mm pad; contact rating must be qualified')
        for p in children(f, 'pad'):
            child(p,'size')[1:] = ['2','2']
            child(p,'drill')[1:] = ['1.1']
        for g in children(f, 'fp_rect'):
            if child(g,'layer')[1] == 'F.CrtYd':
                child(g,'start')[1:] = ['-1.7','-1.7']
                child(g,'end')[1:] = [str((n-1)*2.54+1.7),'1.7']
        for t in children(f,'fp_text'):
            if t[1]=='value':t[2]=Q(name)
        save_tree(LIB/(name+'.kicad_mod'), f)
    for name, body, court in [
        ('R_Axial_P7.62',(.41,-1.3,7.21,1.3),(-1.2,-1.55,8.82,1.55)),
        ('D_DO201_P15.24',(2.87,-2.8,12.37,2.8),(-1.85,-3.05,17.09,3.05)),
    ]:
        f=parse((LIB/(name+'.kicad_mod')).read_text())
        for g in children(f,'fp_rect'):
            bounds=body if child(g,'layer')[1]=='F.Fab' else court
            child(g,'start')[1:]=list(map(str,bounds[:2]))
            child(g,'end')[1:]=list(map(str,bounds[2:]))
        if name.startswith('D_'):
            for p in children(f,'pad'):
                child(p,'drill')[1:]=['1.6']
                child(p,'size')[1:]=['3.2','3.2']
        save_tree(LIB/(name+'.kicad_mod'),f)


def update_schematic_and_contract():
    path=ROOT/(NAME+'.kicad_sch');sch=parse(path.read_text())
    fpchanges={ref:f'CarrierDraft:Socket_1x{n}_P2.54_Power_VERIFY' for ref,n in [('J1',3),('J8',2),('J9',2)]}
    for s in children(sch,'symbol'):
        ref=properties(s).get('Reference')
        if ref in fpchanges:set_property(s,'Footprint',fpchanges[ref])
        if ref=='R5':set_property(s,'Value','15k')
        if ref=='Q2':set_property(s,'Value','S9014 C331 / EBC VERIFY')
    for s in children(child(sch,'lib_symbols'),'symbol'):
        ref=str(s[1]).split('Connector_')[-1]
        if ref in fpchanges:set_property(s,'Footprint',fpchanges[ref])
    for t in children(sch,'text'):
        if 'DRAFT - LOW VOLTAGE DC ONLY' in t[1]:
            t[1]=Q('LOW-VOLTAGE PROTOTYPE R2 - EXTERNAL MODULE QUALIFICATION REQUIRED')
        if 'JP1: remove external 5V link for USB power.' in t[1]:
            t[1]=Q('JP1: remove external 5V link for USB. JP2/JP3: SHUNT 1-2 = 3V3 per user; verify I2C levels.')
    save_tree(path,sch)
    libpath=ROOT/'CarrierDraft.kicad_sym';lib=parse(libpath.read_text())
    for s in children(lib,'symbol'):
        ref=str(s[1]).split('Connector_')[-1]
        if ref in fpchanges:set_property(s,'Footprint',fpchanges[ref])
    save_tree(libpath,lib)
    path=ROOT/'design_contract.json';d=json.loads(path.read_text())
    d['components']['R5']['value']='15k'
    d['components']['R5']['verification']='0.25W axial, +/-5% or better; replaces previous 20k for ECHO input margin'
    d['components']['Q2']['value']='S9014 C331 / EBC VERIFY'
    for ref in ['JP2','JP3']:
        d['components'][ref]['assembly_default']='SHUNT 1-2: 3V3; both ToF VIN=3.3V confirmed by user 2026-10-31; verify I2C levels'
        d['components'][ref]['verification']='Both ToF VIN=3.3V confirmed by user; install1-2. Actual I2C pull-up and XSHUT levels remain to be measured.'
    for ref in fpchanges:
        d['components'][ref]['verification']='2.54mm pitch confirmed by user; contact/tail dimensions and current rating unverified'
        d['components'][ref]['footprint']=fpchanges[ref]
    d['status']='PROTOTYPE_REVISION_NATIVE_VALIDATION_PENDING'
    d['fabrication_revision']={'id':'R2','date':'2026-10-31','power_header_pitch_mm':2.54,
      'echo_divider_ohms':{'R4':10000,'R5':15000},'operating_5V_condition':[4.75,5.25],
      'operating_3V3_condition':[3.2,3.4],'electrical_assumptions_require_measurement':True}
    d['fabrication_revision']['tof_VIN_user_confirmed_V']={'ToF1':3.3,'ToF2':3.3}
    path.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')


def update_board():
    b=P.LoadBoard(str(ROOT/(NAME+'.kicad_pcb')))
    changes=[]
    for f in b.GetFootprints():
        ref=f.GetReference()
        if ref in {'J1','J8','J9'} and 'Socket_' not in f.GetFPIDAsString():
            n=3 if ref=='J1' else 2
            x,y=xy(f.GetPosition());shift=(n-1)*1.27
            f.SetPosition(pos(x+shift,y))
            for p in f.Pads():
                p.SetFPRelativePosition(pos((int(p.GetNumber())-1)*2.54,0))
                p.SetSize(pos(2,2));p.SetDrillSize(pos(1.1,1.1))
            f.SetFPIDAsString(f'CarrierDraft:Socket_1x{n}_P2.54_Power_VERIFY')
            for g in f.GraphicalItems():
                if isinstance(g,P.PCB_SHAPE):
                    half=1.7 if g.GetLayer()==P.F_CrtYd else 1.27
                    g.SetStart(pos(x+shift-half,y-half))
                    g.SetEnd(pos(x+shift+(n-1)*2.54+half,y+half))
            f.Reference().SetPosition(pos(x+(n-1)*2.54,y-2.7))
            # Only copper branches at the changed pads move; all other routing stays.
            oldpads={1:(x,y),n:(x+(n-1)*5.08,y)}
            newpads={i:(x+shift+(i-1)*2.54,y) for i in oldpads}
            for t in b.GetTracks():
                if isinstance(t,P.PCB_VIA):continue
                for getter,setter in [(t.GetStart,t.SetStart),(t.GetEnd,t.SetEnd)]:
                    p=xy(getter())
                    for i,old in oldpads.items():
                        if math.dist(p,old)<.002:setter(pos(*newpads[i]))
                # The two dedicated 24V feed branches also move at their top corners.
                if t.GetNetname()=='+24V':
                    target_old=oldpads[n] if ref=='J1' else oldpads[1] if ref=='J8' else None
                    if target_old:
                        target_new=newpads[n] if ref=='J1' else newpads[1]
                        for getter,setter in [(t.GetStart,t.SetStart),(t.GetEnd,t.SetEnd)]:
                            px,py=xy(getter())
                            if abs(px-target_old[0])<.002 and abs(py-(y-3.302))<.002:
                                setter(pos(target_new[0],py))
            if ref=='J1':
                # The former wide rectangular pad caught this route at its corner.
                for t in b.GetTracks():
                    if t.GetNetname()!='+5V_IN':continue
                    for getter,setter in [(t.GetStart,t.SetStart),(t.GetEnd,t.SetEnd)]:
                        if math.dist(xy(getter()),(x+1.27,y+1.27))<.002:
                            setter(pos(x+shift,y))
            changes.append({'reference':ref,'pitch_mm':2.54,'pad_mm':2,'drill_mm':1.1})
        if ref.startswith('R') or ref=='D1':
            x,y=xy(f.GetPosition());ang=math.radians(f.GetOrientationDegrees())
            def at(a,c):return pos(x+a*math.cos(ang)+c*math.sin(ang),y-a*math.sin(ang)+c*math.cos(ang))
            for g in f.GraphicalItems():
                if not isinstance(g,P.PCB_SHAPE):continue
                if ref=='D1':bounds=(2.87,-2.8,12.37,2.8) if g.GetLayer()==P.F_Fab else (-1.85,-3.05,17.09,3.05)
                else:bounds=(.41,-1.3,7.21,1.3) if g.GetLayer()==P.F_Fab else (-1.2,-1.55,8.82,1.55)
                g.SetStart(at(*bounds[:2]));g.SetEnd(at(*bounds[2:]))
            if ref=='D1':
                for p in f.Pads():p.SetDrillSize(pos(1.6,1.6));p.SetSize(pos(3.2,3.2))
        if ref=='R5':f.SetValue('15k')
        if ref=='Q2':f.SetValue('S9014 C331 / EBC VERIFY')
        for g in list(f.GraphicalItems())+[f.Reference(),f.Value()]:
            if hasattr(g,'GetText') and g.GetLayer() in {P.F_SilkS,P.B_SilkS}:
                g.SetTextSize(pos(1,1));g.SetTextThickness(P.FromMM(.15))
    texts={g.GetText():g for g in b.GetDrawings() if isinstance(g,P.PCB_TEXT)}
    for text in texts.values():
        if text.GetLayer() in {P.F_SilkS,P.B_SilkS}:
            text.SetTextSize(pos(1,1));text.SetTextThickness(P.FromMM(.15))
        if text.GetText()=='DRAFT - NO MAINS - VERIFY PARTS':text.SetText('DC ONLY - PROTOTYPE R2')
        if text.GetText()=='ToF VIN: CHECK / JP OPEN':
            text.SetText('ToF 3V3: JP2/3 PINS 1-2')
            text.SetPosition(pos(P.ToMM(text.GetPosition().x),109.8))
        if text.GetText()=='ToF VIN JUMPERS OPEN':text.SetText('ToF VIN 3V3: JP2/3 PINS 1-2')
    fps={f.GetReference():f for f in b.GetFootprints()}
    for ref,labels in [('J1','5V   G   24V'),('J8','COM  NO'),('J9','M+  G')]:
        name=labels
        if name not in texts:
            t=P.PCB_TEXT(b);b.Add(t);t.SetText(name);t.SetLayer(P.F_SilkS)
            x,y=xy(fps[ref].GetPosition());n=3 if ref=='J1' else 2
            t.SetPosition(pos(x+(n-1)*1.27,y+2.5));t.SetTextSize(pos(1,1));t.SetTextThickness(P.FromMM(.15))
    b.BuildConnectivity()
    P.ZONE_FILLER(b).Fill(b.Zones())
    P.SaveBoard(str(ROOT/(NAME+'.kicad_pcb')),b)
    layout=json.loads((ROOT/'component_layout.json').read_text())
    for ref,f in fps.items():
        c=layout['components'][ref];c['position_mm']=list(xy(f.GetPosition()))
        c['rotation']=f.GetOrientationDegrees();c['footprint']=f.GetFPIDAsString();c['value']=f.GetValue()
    # The source was translated by the user; derive current outline instead of replaying old coordinates.
    outline=[]
    for g in b.GetDrawings():
        if isinstance(g,P.PCB_SHAPE) and g.GetLayer()==P.Edge_Cuts:
            outline.append({'start_mm':xy(g.GetStart()),'end_mm':xy(g.GetEnd())})
    layout['outline_segments_mm']=outline
    edges=[(tuple(g['start_mm']),tuple(g['end_mm'])) for g in outline]
    first=min(v for edge in edges for v in edge)
    chain=[first];previous=None;current=first
    while len(chain)<=len(edges):
        adjacent=[v if u==current else u for u,v in edges if current in (u,v)]
        nxt=next(v for v in adjacent if v!=previous)
        if nxt==first:break
        chain.append(nxt);previous,current=current,nxt
    assert len(chain)==len(edges)
    layout['outline_mm']=chain
    layout['source_pcb_sha256']=sha(ROOT/(NAME+'.kicad_pcb'))
    (ROOT/'component_layout.json').write_text(json.dumps(layout,ensure_ascii=False,indent=2)+'\n')
    if not changes and (REPORT/'revision_changes.json').exists():
        changes=json.loads((REPORT/'revision_changes.json').read_text()).get('changes',[])
    if not changes:
        changes=[{'reference':r,'pitch_mm':2.54,'pad_mm':2,'drill_mm':1.1} for r in ['J1','J8','J9']]
    (REPORT/'revision_changes.json').write_text(json.dumps({'revision':'R2','changes':changes,
      'R5':'20k -> 15k; acquire 0.25W +/-5% or better',
      'D1':'1.60mm finished drill target, 3.20mm pad; conditional GW reference lead max1.3mm',
      'resistors':'6.8 x 2.6mm maximum appearance/body envelope, unchanged7.62mm pitch',
      'silkscreen':'1.0mm font / 0.15mm stroke',
      'R3_supply':'Retained +5V_IN by prior user topology; USB-only K2-input sequence remains conditional',
      'no_real_hardware_power_test':True},ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':
    backup()
    update_library()
    update_schematic_and_contract()
    update_board()
    path=ROOT/(NAME+'.kicad_pro');project=json.loads(path.read_text())
    project['board']['design_settings']['rules'].update(
        min_text_height=1.0,min_text_thickness=.15,min_silk_clearance=.15)
    path.write_text(json.dumps(project,ensure_ascii=False,indent=2)+'\n')
    print('PROTOTYPE_REVISION_APPLIED; native validation still required')
