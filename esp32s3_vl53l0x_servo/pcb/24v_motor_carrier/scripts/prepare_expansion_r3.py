#!/usr/bin/env python3
"""Add the reviewed R3 external sensor sockets to the current routed PCB.

Uses native pcbnew 10. Edits in place without replaying the historical draft
placement. Requires the immutable R2 baseline and the physical demo test gate.
Never flashes firmware, opens serial devices, or exports a fabrication ZIP.
"""
from pathlib import Path
from collections import Counter
import argparse
import copy
import hashlib
import json
import math
import subprocess
import sys
import uuid

import pcbnew as P

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sexpr import Quoted as Q, child, children, dumps, parse, properties, walk
from grid_router import route_board

ROOT = Path(__file__).resolve().parents[1]
NAME = 'esp32s3_24v_carrier'
REPORT = ROOT / 'reports/expansion_r3_2026-10-31'
LIB = ROOT / 'CarrierDraft.pretty'
NEW = {
    'J10': dict(kind='DHT11 external 3V3 female socket', value='DHT11 EXT 3V3',
                pins={'1':'3V3','2':'DHT11_DAT','3':'GND'},
                pin_labels={'1':'VCC_3V3','2':'DAT_GPIO42','3':'GND'},
                position=(145.602,110.645), schematic=(195.58,195.58)),
    'J11': dict(kind='Water sensor external 3V3 female socket', value='WATER EXT 3V3',
                pins={'1':'WATER_ADC','2':'3V3','3':'GND'},
                pin_labels={'1':'S_GPIO1_ADC1_CH0','2':'+_3V3','3':'-_GND'},
                position=(145.602,119.535), schematic=(195.58,229.87)),
    'J12': dict(kind='Future ToF3 external female socket; HC mutually exclusive',
                value='TOF3 FUTURE / NOT WITH HC',
                pins={'1':'3V3','2':'GND','3':'TOF1_SCL','4':'TOF1_SDA','5':None,'6':'HC_TRIG'},
                pin_labels={'1':'VIN_3V3','2':'GND','3':'SCL_GPIO9','4':'SDA_GPIO8','5':'INT_NC','6':'XSHUT_GPIO5_HC_EXCLUSIVE'},
                position=(94.294,123.345), schematic=(265.43,195.58)),
}
ADC_NET = 'WATER_ADC'
DHT_NET = 'DHT11_DAT'


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'esp32-carrier-expansion-r3/'+key))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n')


def save_tree(path, tree):
    Path(path).write_text(dumps(tree)+'\n')


def pt(x, y):
    return P.VECTOR2I(P.FromMM(x), P.FromMM(y))


def xy(point):
    return [round(P.ToMM(point.x),6), round(P.ToMM(point.y),6)]


def effects(size=1, hidden=False):
    return ['effects', ['font', ['size',str(size),str(size)]]] + ([['hide','yes']] if hidden else [])


def prop(key, value, x=0, y=0, hidden=False):
    return ['property',Q(key),Q(value),['at',str(x),str(y),'0'],effects(1,hidden)]


def connector_symbol(ref, data):
    name='Connector_'+ref
    n=len(data['pins']); top=(n-1)*1.27
    symbol=['symbol',Q(name),['pin_names',['offset','1.016']],['in_bom','yes'],['on_board','yes'],
            prop('Reference','J',0,top+5.08),prop('Value',data['value'],0,top+2.54),
            prop('Footprint',data['footprint'],0,0,True)]
    symbol.append(['symbol',Q(name+'_0_1'),['rectangle',['start','0',str(top+2.54)],
                  ['end','15.24',str(-top-2.54)],['stroke',['width','.254'],['type','default']],
                  ['fill',['type','background']]]])
    pins=['symbol',Q(name+'_1_1')]
    for i,(number,label) in enumerate(data['pin_labels'].items()):
        pins.append(['pin','passive','line',['at','-5.08',str(top-2.54*i),'0'],
                     ['length','5.08'],['name',Q(label),effects(.9)],['number',Q(number),effects(.9)]])
    symbol.append(pins)
    return symbol


def footprints():
    for n in (3,6):
        name=f'Socket_1x{n}_P2.54_Signal_VERIFY'
        f=parse((LIB/f'Header_1x{n}_P2.54.kicad_mod').read_text())
        f[1]=Q(name)
        child(f,'descr')[1]=Q('R3 user-confirmed 2.54mm female socket; 1.10mm drill, 2.00mm pad; qualify actual tail/body fit')
        for pad in children(f,'pad'):
            child(pad,'size')[1:]=['2.0','2.0'];child(pad,'drill')[1:]=['1.10']
        for g in children(f,'fp_rect'):
            if child(g,'layer')[1]=='F.CrtYd':
                child(g,'start')[1:]=['-1.7','-1.7']
                child(g,'end')[1:]=[str((n-1)*2.54+1.7),'1.7']
        for text in children(f,'fp_text'):
            if text[1]=='value':text[2]=Q(name)
            child(child(text,'effects'),'font')[1]=['size','1','1']
        save_tree(LIB/(name+'.kicad_mod'),f)
    for data in NEW.values():
        data['footprint']=f'CarrierDraft:Socket_1x{len(data["pins"])}_P2.54_Signal_VERIFY'


def add_stub(sch, ref, pin, x, y, angle, net):
    if net is None:
        sch.append(['no_connect',['at',str(x),str(y)],['uuid',uid('nc/'+ref+'/'+pin)]])
        return
    dx,dy={0:(-7.62,0),180:(7.62,0),90:(0,7.62),270:(0,-7.62)}[angle]
    ex,ey=round(x+dx,6),round(y+dy,6)
    sch.append(['wire',['pts',['xy',str(x),str(y)],['xy',str(ex),str(ey)]],
                ['stroke',['width','0'],['type','default']],['uuid',uid('wire/'+ref+'/'+pin)]])
    ef=effects(.9);ef.append(['justify','right' if dx<0 else 'left'])
    sch.append(['global_label',Q(net),['shape','input'],['at',str(ex),str(ey),'0'],ef,
                ['uuid',uid('label/'+ref+'/'+pin)]])


def schematic():
    path=ROOT/(NAME+'.kicad_sch');sch=parse(path.read_text())
    sheet_uuid=child(sch,'uuid')[1]
    lib=child(sch,'lib_symbols')
    external=parse((ROOT/'CarrierDraft.kicad_sym').read_text())
    existing={properties(s).get('Reference'):s for s in children(sch,'symbol')}
    a1=existing['A1'];ax,ay=map(float,child(a1,'at')[1:3])
    a1_lib=next(s for s in children(lib,'symbol') if str(s[1])==child(a1,'lib_id')[1])
    for pad,net in [('J2.4',ADC_NET),('J2.6',DHT_NET)]:
        symbol_pin=next(p for p in walk(a1_lib,'pin') if str(child(p,'number')[1])==pad)
        at=child(symbol_pin,'at');px,py=round(ax+float(at[1]),6),round(ay-float(at[2]),6)
        old_nc=next((n for n in children(sch,'no_connect')
                     if math.dist([float(v) for v in child(n,'at')[1:3]],[px,py])<.001),None)
        if old_nc:
            sch.remove(old_nc)
            add_stub(sch,'A1',pad,px,py,int(at[3]),net)
    for ref,data in NEW.items():
        sy=connector_symbol(ref,data)
        external[:]=[v for v in external if not (isinstance(v,list) and v and v[0]=='symbol' and v[1]==sy[1])]
        external.append(copy.deepcopy(sy))
        embedded=copy.deepcopy(sy);embedded[1]=Q('CarrierDraft:'+sy[1])
        lib[:]=[v for v in lib if not (isinstance(v,list) and v and v[0]=='symbol' and v[1]==embedded[1])]
        lib.append(embedded)
        if ref in existing:
            continue
        x,y=data['schematic'];top=(len(data['pins'])-1)*1.27
        inst=['symbol',['lib_id',Q('CarrierDraft:Connector_'+ref)],['at',str(x),str(y),'0'],
              ['unit','1'],['in_bom','yes'],['on_board','yes'],['dnp','no'],['uuid',uid('symbol/'+ref)],
              prop('Reference',ref,x,y-top-7.62),prop('Value',data['value'],x,y-top-5.08),
              prop('Footprint',data['footprint'],x,y,True)]
        for pin in walk(sy,'pin'):
            number=str(child(pin,'number')[1]);at=child(pin,'at')
            px,py=round(x+float(at[1]),6),round(y-float(at[2]),6)
            inst.append(['pin',Q(number),['uuid',uid('pin/'+ref+'/'+number)]])
            add_stub(sch,ref,number,px,py,int(at[3]),data['pins'][number])
        inst.append(['instances',['project',Q(NAME),['path',Q('/'+sheet_uuid),
                    ['reference',Q(ref)],['unit','1']]]])
        sch.append(inst)
    for note in children(sch,'text'):
        if 'LOW-VOLTAGE PROTOTYPE R2' in note[1]:
            note[1]=Q('LOW-VOLTAGE PROTOTYPE R3 - DHT/WATER DEMO TESTED; FULL SYSTEM UNVERIFIED')
        if 'GPIO1 and PSRAM-reserved' in note[1]:
            note[1]=Q('A1: GPIO1=WATER_ADC; GPIO42=DHT11_DAT. Use R3 ADC-compatible firmware; legacy servo PWM firmware is incompatible.')
    notes=[('R3: J10/J11=3V3 external DHT11/water sockets. Independent breadboard demo passed; bare PCB not energized.',15,281),
           ('J12 FUTURE ToF3: GPIO8/9 shared I2C, GPIO5 XSHUT. Connect J5 HC OR J12 ToF3, NEVER BOTH. HC remains current firmware.',15,287)]
    uuids={str(child(n,'uuid')[1]) for n in children(sch,'text')}
    for i,(text,x,y) in enumerate(notes):
        if uid('note/'+str(i)) not in uuids:
            sch.append(['text',Q(text),['at',str(x),str(y),'0'],
                        ['effects',['font',['size','1.1','1.1']],['justify','left']],['uuid',uid('note/'+str(i))]])
    save_tree(path,sch);save_tree(ROOT/'CarrierDraft.kicad_sym',external)


def contract():
    path=ROOT/'design_contract.json';d=json.loads(path.read_text())
    for pin,net in [('J2.4',ADC_NET),('J2.6',DHT_NET)]:
        d['components']['A1']['pins'][pin]=net
        for p in d['esp32']['pins']:
            if p['pad']==pin:
                p['net']=net
                p['use']=('Water analog S, ADC1_CH0; R3 firmware removes legacy servo PWM'
                          if pin=='J2.4' else 'DHT11 DAT; R3 monitoring task, not part of relay activation conditions')
    d['esp32']['servo_gpio_1']='R3 uses WATER_ADC. Legacy R2 PWM firmware is incompatible while water S connected; use ADC-compatible R3 firmware or independent demo.'
    d['esp32']['firmware_used_gpio']=sorted(set(d['esp32']['firmware_used_gpio'])|{1})
    d['esp32']['carrier_signal_gpio']=sorted(set(d['esp32']['firmware_used_gpio'])|{42})
    d['esp32']['firmware_used_gpio']=sorted(set(d['esp32']['firmware_used_gpio'])|{42})
    d['esp32']['firmware_carrier_compatibility']='R3 DHT/water monitoring integration and compile pending; HC retained; future ToF3 replacement deferred by user'
    for ref,data in NEW.items():
        d['components'][ref]={k:copy.deepcopy(data[k]) for k in ('kind','value','pins','pin_labels','footprint')}
        d['components'][ref]['verification']=(
          '3.3V independent breadboard demo physically passed. 2.54mm female header pitch confirmed; tail/body fit and final PCB unpowered. R3 monitoring integration compile pending.'
          if ref!='J12' else
          'Future untested reservation only. 3V3/GND/SCL9/SDA8/INT_NC/XSHUT5; J5 HC and J12 ToF3 mutually exclusive; do not connect together. Firmware still uses HC-SR04.')
    d['nets']={}
    for ref,data in d['components'].items():
        for pin,net in data['pins'].items():
            if net:d['nets'].setdefault(net,[]).append([ref,pin])
    d['status']='R3_SENSOR_EXPANSION_NATIVE_VALIDATION_PENDING'
    d['behavior']['disable']='Inactive/invalid ToF1/ToF2/HC readings force both relays off; HC threshold and control retained in R3.'
    d['behavior']['expansion_monitoring']='Independent DHT11/water ADC demo physically passed. R3 firmware monitoring task integration/compile pending; no changes to HC/ToF relay activation conditions.'
    d['behavior']['future_tof3']='UNIMPLEMENTED reservation. After user requests HC replacement: share ToF1 bus0 GPIO8/9, separate XSHUT GPIO10/5, sequential boot readdress to0x30/0x31; ToF2 bus1 remains0x29.'
    d['power_topology']['new_3v3_branches']=['J10 DHT11 VCC','J11 water +','J12 future ToF3 VIN (not physically tested)']
    extra=[
      'Final R3 firmware integration/build and full-system hardware test required; legacy R2 GPIO1 PWM firmware is incompatible with water S connected.',
      'J12 future ToF3 is untested; HC J5 OR ToF3 J12 only, shared GPIO5. User must request future HC replacement and compile.',
      'Added third-ToF 3V3 regulator capacity, actual I2C pull-up/XSHUT voltage, sensor addressing, optical interaction and physical module still need test.']
    for item in extra:
        if item not in d['pending_before_fabrication']:d['pending_before_fabrication'].append(item)
    d['fabrication_revision']['id']='R3'
    d['fabrication_revision']['added_external_sockets']=['J10','J11','J12']
    d['fabrication_revision']['existing_HC_preserved']=True
    d['fabrication_revision']['future_ToF3_implemented']=False
    d['fabrication_revision']['breadboard_hardware_gate']='reports/expansion_r3_2026-10-31/hardware_gate.json'
    d['fabrication_revision']['production_firmware_integration']='DHT_WATER_MONITORING_BUILD_PENDING; HC_RETAINED; FUTURE_TOF3_DEFERRED_BY_USER'
    dump(path,d)


def sync_firmware_contract():
    """Bind only the already-built, hash-verified R3 application sources."""
    comparison=REPORT/'firmware/source_comparison.json'
    assert comparison.exists(),'Firmware agent build comparison is required'
    proof=json.loads(comparison.read_text());fw=ROOT.parents[1]
    assert proof['gpio1_pwm_removed'] and proof['thresholds_and_hc_relay_pins_unchanged']
    assert proof['lcd_source_unchanged'] and not proof['compiler_warning_error_lines']
    path=ROOT/'design_contract.json';d=json.loads(path.read_text())
    for name,metadata in proof['files'].items():
        if name.startswith('build/'):
            continue
        assert sha(fw/name)==metadata['sha256'],('Firmware changed after build',name)
        d['sources'][name]={'sha256':metadata['sha256'],'verification':'R3 source_comparison: compile passed, HC/LCD control preserved; new inputs monitor only'}
    d['esp32']['firmware_carrier_compatibility']='R3 GPIO1 ADC / GPIO42 DHT mapping and application build verified. Full-system physical test pending. Future ToF3 software deferred; HC remains active.'
    for ref in ('J10','J11'):
        d['components'][ref]['verification']='3.3V independent breadboard demo physically passed; R3 monitoring firmware compiles with legacy GPIO1 PWM removed. 2.54mm female pitch confirmed; actual tail/body fit and new PCB not energized.'
    d['behavior']['expansion_monitoring']='DHT11 GPIO42 and water ADC1_CH0 GPIO1 run in a separate R3 diagnostic task; no changes to ToF1/ToF2/HC relay activation conditions or LCD. R3 build passed; independent demo physically tested; full application bring-up pending.'
    d['fabrication_revision']['production_firmware_integration']='DHT_WATER_MONITORING_BUILD_PASSED_HC_RETAINED_FUTURE_TOF3_DEFERRED_BY_USER'
    d['fabrication_revision']['firmware_source_comparison_sha256']=sha(comparison)
    d['pending_before_fabrication']=[p for p in d['pending_before_fabrication'] if not p.startswith('Final R3 firmware integration/build')]
    item='R3 diagnostic firmware compiles, but full application and the new physical carrier still need bring-up. Legacy R2 GPIO1 PWM firmware is incompatible with water S attached.'
    if item not in d['pending_before_fabrication']:d['pending_before_fabrication'].append(item)
    dump(path,d)


def put_text(board, text, x, y, name):
    found=next((g for g in board.GetDrawings() if isinstance(g,P.PCB_TEXT) and g.GetText()==text),None)
    if found:
        found.SetPosition(pt(x,y));return
    t=P.PCB_TEXT(board);t.SetText(text);t.SetPosition(pt(x,y));t.SetLayer(P.F_SilkS)
    t.SetTextSize(pt(1,1));t.SetTextThickness(P.FromMM(.15));board.Add(t)


def board():
    path=ROOT/(NAME+'.kicad_pcb');b=P.LoadBoard(str(path))
    d=json.loads((ROOT/'design_contract.json').read_text())
    nets={str(n.GetNetname()):n for n in b.GetNetsByNetcode().values()}
    for name in [ADC_NET,DHT_NET,'unconnected-(J12-INT_NC-Pad5)']:
        if name not in nets:
            n=P.NETINFO_ITEM(b,name);b.Add(n);nets[name]=n
    fps={f.GetReference():f for f in b.GetFootprints()}
    for p in fps['A1'].Pads():
        if p.GetNumber()=='J2.4':p.SetNet(nets[ADC_NET])
        elif p.GetNumber()=='J2.6':p.SetNet(nets[DHT_NET])
    sheet=child(parse((ROOT/(NAME+'.kicad_sch')).read_text()),'uuid')[1]
    for ref,data in NEW.items():
        name=data['footprint'].split(':',1)[1]
        if ref in fps:
            f=fps[ref]
        else:
            f=P.FootprintLoad(str(LIB),name);assert f,ref
            f.SetReference(ref);f.SetValue(data['value']);f.SetFPIDAsString(data['footprint'])
            path_id=P.KIID_PATH();path_id.push_back(P.KIID(sheet));path_id.push_back(P.KIID(uid('symbol/'+ref)));f.SetPath(path_id)
            b.Add(f)
        x,y=data['position'];f.SetPosition(pt(x,y));f.SetOrientationDegrees(0)
        f.Reference().SetTextSize(pt(1,1));f.Reference().SetTextThickness(P.FromMM(.15))
        f.Reference().SetPosition(pt(x-3.3,y) if ref in ('J10','J11') else pt(x,y-2.7));f.Value().SetVisible(False)
        for pad in f.Pads():
            net=data['pins'][pad.GetNumber()]
            pad.SetNet(nets[net or 'unconnected-(J12-INT_NC-Pad5)'])
        fps[ref]=f
    for t in b.GetDrawings():
        if isinstance(t,P.PCB_TEXT) and t.GetText()=='DC ONLY - PROTOTYPE R2':t.SetText('DC ONLY - PROTOTYPE R3')
    put_text(b,'DHT11 3V3',148.142,107.945,'dht_title')
    put_text(b,'V   D   G',148.142,113.145,'dht_pins')
    put_text(b,'WATER 3V3',148.142,116.835,'water_title')
    put_text(b,'S   V   G',148.142,122.035,'water_pins')
    put_text(b,'TOF3 3V3',101.914,118.265,'tof_title')
    put_text(b,'V G C D - X',100.644,125.845,'tof_pins')
    put_text(b,'J5 OR J12',102.0,129.055,'hc_exclusive')
    put_text(b,'GPIO5 SHARED',102.0,127.455,'hc_shared')
    put_text(b,'HC OR TOF3',158.5,70.8,'hc_title')
    b.BuildConnectivity();P.SaveBoard(str(path),b)
    sync_layout(b)


def sync_layout(b):
    path=ROOT/'component_layout.json';layout=json.loads(path.read_text())
    for f in b.GetFootprints():
        ref=f.GetReference()
        data=layout['components'].setdefault(ref,{})
        data.update(position_mm=xy(f.GetPosition()),rotation=f.GetOrientationDegrees(),
                    footprint=f.GetFPIDAsString(),value=f.GetValue())
        if ref in NEW:
            data.update(kind=NEW[ref]['kind'],pins=NEW[ref]['pins'])
        elif ref=='A1':
            data['pins']['J2.4']=ADC_NET;data['pins']['J2.6']=DHT_NET
    layout['source_pcb_sha256']=sha(ROOT/(NAME+'.kicad_pcb'))
    layout['revision']='R3'
    dump(path,layout)


def routing_spec(b):
    pads=[];fixed=[];vias=[]
    for fp in b.GetFootprints():
        for p in fp.Pads():
            x,y=xy(p.GetPosition());size=xy(p.GetSize())
            data={'id':fp.GetReference()+'.'+p.GetNumber(),'x':x,'y':y,
                  'net':p.GetNetname() or None,'diameter':max(size)}
            if p.GetShape()==P.PAD_SHAPE_RECT:
                angle=p.GetOrientationDegrees()%180
                if abs(angle-90)<.01:size=size[::-1]
                data.update(shape='rect',width=size[0],height=size[1])
            pads.append(data)
    for t in b.GetTracks():
        if isinstance(t,P.PCB_VIA):
            x,y=xy(t.GetPosition())
            vias.append({'x':x,'y':y,'net':t.GetNetname(),'diameter':P.ToMM(t.GetWidth(P.F_Cu)),
                         'drill':P.ToMM(t.GetDrillValue())})
        else:
            x1,y1=xy(t.GetStart());x2,y2=xy(t.GetEnd())
            fixed.append({'x1':x1,'y1':y1,'x2':x2,'y2':y2,'net':t.GetNetname(),
                          'width':P.ToMM(t.GetWidth()),'layer':0 if t.GetLayer()==P.F_Cu else 1})
    outline=[]
    for s in b.GetDrawings():
        if isinstance(s,P.PCB_SHAPE) and s.GetLayer()==P.Edge_Cuts:outline.extend([xy(s.GetStart()),xy(s.GetEnd())])
    xs,ys=zip(*outline)
    return {'bounds':[min(xs),min(ys),max(xs),max(ys)],'grid':.254,'pads':pads,
            'fixed_tracks':fixed,'fixed_vias':vias,
            'clearance':.2,'edge_clearance':.25,'via_diameter':.7,'via_drill':.3,
            'net_widths':{'GND':.508,'3V3':.254,'+24V':2.032,'MOTOR_SW24':2.032,'+5V_IN':.508,'+5V_ESP':.508},
            'keepouts':[{'xmin':174.304,'ymin':81.435,'xmax':178.5,'ymax':104.295,'layers':[0,1]}],
            'net_order':[DHT_NET,ADC_NET,'3V3','HC_TRIG','TOF1_SDA','TOF1_SCL','GND'],
            'time_limit_s':240,'max_expansions':900000}


def route():
    path=ROOT/(NAME+'.kicad_pcb');b=P.LoadBoard(str(path))
    spec=routing_spec(b);dump(REPORT/'incremental_routing_spec.json',spec)
    result=route_board(spec);dump(REPORT/'incremental_routing_raw_result.json',result)
    # The grid aid does not model filled-zone connectivity or every legacy
    # geometric pad contact. Native R2 DRC already proves those unrelated
    # networks connected; never add redundant motor/5V branches here.
    allowed={DHT_NET,ADC_NET,'3V3','HC_TRIG','TOF1_SDA','TOF1_SCL','GND'}
    excluded=[t for t in result['tracks'] if t['net'] not in allowed]
    result['tracks']=[t for t in result['tracks'] if t['net'] in allowed]
    result['vias']=[v for v in result['vias'] if v['net'] in allowed]
    result['scope_filter']={'only_expansion_branch_nets':sorted(allowed),
                            'excluded_unrelated_power_segments':len(excluded)}
    dump(REPORT/'incremental_routing_result.json',result)
    nets={str(n.GetNetname()):n for n in b.GetNetsByNetcode().values()}
    for i,tr in enumerate(result['tracks']):
        t=P.PCB_TRACK(b);t.SetStart(pt(tr['x1'],tr['y1']));t.SetEnd(pt(tr['x2'],tr['y2']))
        t.SetWidth(P.FromMM(tr['width']));t.SetLayer(P.F_Cu if tr['layer']==0 else P.B_Cu)
        t.SetNet(nets[tr['net']]);b.Add(t)
    for i,item in enumerate(result['vias']):
        v=P.PCB_VIA(b);v.SetPosition(pt(item['x'],item['y']));v.SetWidth(P.FromMM(item['diameter']))
        v.SetDrill(P.FromMM(item['drill']));v.SetViaType(P.VIATYPE_THROUGH);v.SetLayerPair(P.F_Cu,P.B_Cu)
        v.SetNet(nets[item['net']]);b.Add(v)
    b.BuildConnectivity();P.ZONE_FILLER(b).Fill(b.Zones());P.SaveBoard(str(path),b);sync_layout(b)
    print(json.dumps({'added_segments':len(result['tracks']),'added_vias':len(result['vias']),
                      'unrouted':result['unrouted'],'stats':result['stats']},ensure_ascii=False),flush=True)


def main():
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('--apply-only',action='store_true')
    args.add_argument('--route-only',action='store_true')
    args.add_argument('--sync-firmware',action='store_true')
    a=args.parse_args()
    REPORT.mkdir(parents=True,exist_ok=True)
    assert (REPORT/'source_before_r3.zip').exists(),'Immutable R2 baseline required'
    assert (REPORT/'hardware_gate.json').exists(),'Physical demo hardware gate required'
    gate=json.loads((REPORT/'hardware_gate.json').read_text())
    assert gate['status'].startswith('PASS_'),'Physical sensor test must pass first'
    assert gate['backup_sha256']==sha(REPORT/'source_before_r3.zip'),'Baseline backup changed'
    if a.sync_firmware:
        sync_firmware_contract();return
    if not a.route_only:
        footprints();schematic();contract();board()
    if not a.apply_only:route()


if __name__=='__main__':main()
