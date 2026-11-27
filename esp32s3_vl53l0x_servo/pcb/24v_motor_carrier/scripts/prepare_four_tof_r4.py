#!/usr/bin/env python3
"""Incrementally replace the R3 ultrasonic interface with four-ToF R4 CAD.

Run with native KiCad 10 pcbnew. Requires the immutable source_before_r4.zip.
No firmware, historical release, report, or manufacturing archive is modified.
The existing R3 firmware remains incompatible with this R4 connector contract.
"""
from pathlib import Path
from collections import Counter
import argparse
import copy
import csv
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import uuid
import zipfile

import pcbnew as P

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sexpr import Quoted as Q, child, children, dumps, parse, properties, set_property, walk
from grid_router import route_board

ROOT = Path(__file__).resolve().parents[1]
NAME = 'esp32s3_24v_carrier'
REPORT = ROOT / 'reports/four_tof_r4_2026-11-12/cad'
LIB = ROOT / 'CarrierDraft.pretty'
REMOVED = {'J5', 'R4', 'R5'}
RENAMES = {'HC_TRIG': 'TOF3_XSHUT', 'HC_ECHO_DIV': 'TOF4_XSHUT'}
SOCKET = 'CarrierDraft:Socket_1x6_P2.54_Signal_VERIFY'
TOFS = {
    'J12': dict(kind='ToF3 external 3V3 female socket', value='TOF3 EXT 3V3',
                pins={'1':'3V3','2':'GND','3':'TOF1_SCL','4':'TOF1_SDA','5':None,'6':'TOF3_XSHUT'},
                pin_labels={'1':'VIN_3V3','2':'GND','3':'SCL_GPIO9','4':'SDA_GPIO8','5':'INT_NC','6':'XSHUT_GPIO5'},
                position=(94.294,123.345), schematic=(265.43,195.58), footprint=SOCKET),
    'J13': dict(kind='ToF4 external 3V3 female socket', value='TOF4 EXT 3V3',
                pins={'1':'3V3','2':'GND','3':'TOF2_SCL','4':'TOF2_SDA','5':None,'6':'TOF4_XSHUT'},
                pin_labels={'1':'VIN_3V3','2':'GND','3':'SCL_GPIO12','4':'SDA_GPIO11','5':'INT_NC','6':'XSHUT_GPIO6'},
                position=(155.254,68.735), schematic=(265.43,160.02), footprint=SOCKET),
}
XSHUT_NOTE = ('XSHUT connects directly to ESP32 GPIO; firmware must drive LOW or release as open-drain '
              'with internal pull-ups disabled. Use the module native safe-voltage pull-up; no carrier 3V3 pull-up. '
              'Same 6-pin XSHUT module confirmed by user; verify actual voltage before powering.')


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'esp32-carrier-four-tof-r4/'+key))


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
    top=6.35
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


def add_stub(sch, ref, pin, x, y, net):
    if net is None:
        sch.append(['no_connect',['at',str(x),str(y)],['uuid',uid('nc/'+ref+'/'+pin)]])
        return
    ex=round(x-7.62,6)
    sch.append(['wire',['pts',['xy',str(x),str(y)],['xy',str(ex),str(y)]],
                ['stroke',['width','0'],['type','default']],['uuid',uid('wire/'+ref+'/'+pin)]])
    ef=effects(.9);ef.append(['justify','right'])
    sch.append(['global_label',Q(net),['shape','input'],['at',str(ex),str(y),'0'],ef,
                ['uuid',uid('label/'+ref+'/'+pin)]])


def remove_symbol_and_stubs(sch, symbol):
    lib=child(sch,'lib_symbols')
    sy=next(s for s in children(lib,'symbol') if s[1]==child(symbol,'lib_id')[1])
    ax,ay=map(float,child(symbol,'at')[1:3])
    points=[]
    for pin in walk(sy,'pin'):
        at=child(pin,'at');points.append((ax+float(at[1]),ay-float(at[2])))
    near=lambda a,b: math.dist(a,b)<.001
    endpoints=list(points)
    for wire in children(sch,'wire'):
        coords=[tuple(map(float,c[1:3])) for c in children(child(wire,'pts'),'xy')]
        if any(near(a,b) for a in coords for b in points):
            endpoints.extend(coords);sch.remove(wire)
    for tag in ('global_label','no_connect','junction'):
        for item in children(sch,tag):
            if any(near(tuple(map(float,child(item,'at')[1:3])),p) for p in endpoints):sch.remove(item)
    sch.remove(symbol)


def schematic():
    path=ROOT/(NAME+'.kicad_sch');sch=parse(path.read_text())
    sheet_uuid=child(sch,'uuid')[1];lib=child(sch,'lib_symbols')
    external=parse((ROOT/'CarrierDraft.kicad_sym').read_text())
    existing={properties(s).get('Reference'):s for s in children(sch,'symbol')}
    assert 'J5' in existing and 'J13' not in existing, 'Apply only once to the R3 baseline'
    removed_libs={str(child(existing[r],'lib_id')[1]) for r in REMOVED}
    for ref in REMOVED:remove_symbol_and_stubs(sch,existing[ref])
    # Remove obsolete cached connector/resistor definitions only when unreferenced.
    used={str(child(s,'lib_id')[1]) for s in children(sch,'symbol')}
    for s in children(lib,'symbol'):
        if s[1] in removed_libs and s[1] not in used:lib.remove(s)
    for s in children(external,'symbol'):
        if 'CarrierDraft:'+str(s[1]) in removed_libs and 'CarrierDraft:'+str(s[1]) not in used:external.remove(s)
    for label in children(sch,'global_label'):
        if label[1] in RENAMES:label[1]=Q(RENAMES[label[1]])
    for ref,data in TOFS.items():
        sy=connector_symbol(ref,data)
        external[:]=[v for v in external if not (isinstance(v,list) and v and v[0]=='symbol' and v[1]==sy[1])]
        external.append(copy.deepcopy(sy))
        embedded=copy.deepcopy(sy);embedded[1]=Q('CarrierDraft:'+sy[1])
        lib[:]=[v for v in lib if not (isinstance(v,list) and v and v[0]=='symbol' and v[1]==embedded[1])]
        lib.append(embedded)
        if ref in existing:
            set_property(existing[ref],'Value',data['value']);continue
        x,y=data['schematic']
        inst=['symbol',['lib_id',Q('CarrierDraft:Connector_'+ref)],['at',str(x),str(y),'0'],
              ['unit','1'],['in_bom','yes'],['on_board','yes'],['dnp','no'],['uuid',uid('symbol/'+ref)],
              prop('Reference',ref,x,y-13.97),prop('Value',data['value'],x,y-11.43),
              prop('Footprint',data['footprint'],x,y,True)]
        for pin in walk(sy,'pin'):
            number=str(child(pin,'number')[1]);at=child(pin,'at')
            px,py=round(x+float(at[1]),6),round(y-float(at[2]),6)
            inst.append(['pin',Q(number),['uuid',uid('pin/'+ref+'/'+number)]])
            add_stub(sch,ref,number,px,py,data['pins'][number])
        inst.append(['instances',['project',Q(NAME),['path',Q('/'+sheet_uuid),['reference',Q(ref)],['unit','1']]]])
        sch.append(inst)
    a1_id=child(existing['A1'],'lib_id')[1]
    for container,sym_id in ((lib,a1_id),(external,str(a1_id).split(':',1)[1])):
        symbol=next(s for s in children(container,'symbol') if s[1]==sym_id)
        pin=next(p for p in walk(symbol,'pin') if child(p,'number')[1]=='J1.1')
        pin[1]='power_out'
    # One explicit source label represents the ESP32 development board regulator.
    source_label=next(l for l in children(sch,'global_label') if l[1]=='3V3' and abs(float(child(l,'at')[2])-83.82)<.001)
    child(source_label,'shape')[1]='output'
    for note in children(sch,'text'):
        text=str(note[1])
        if text.startswith('LOW-VOLTAGE PROTOTYPE'):note[1]=Q('LOW-VOLTAGE PROTOTYPE R4 - FOUR ToF CAD; HARDWARE / FIRMWARE BRING-UP PENDING')
        elif text.startswith('A1:'):note[1]=Q('A1: GPIO1=WATER_ADC; GPIO42=DHT11_DAT; GPIO5/6=ToF3/4 XSHUT. R3 HC firmware is INCOMPATIBLE.')
        elif text.startswith('R3:'):note[1]=Q('J10/J11=3V3 external DHT11/water. Previous R3 breadboard inputs tested; new R4 carrier unpowered.')
        elif text.startswith('J12 FUTURE'):note[1]=Q('R4: J12 ToF3 bus0 GPIO8/9 XSHUT5; J13 ToF4 bus1 GPIO11/12 XSHUT6. J5/R4/R5 HC removed.')
        for prefix,y in [('JP1:',252),('K1 and K2',258),('Q2:',264),('J10/J11=',270),('R4: J12',276)]:
            if str(note[1]).startswith(prefix):child(note,'at')[2]=str(y)
    notes=[('XSHUT10/5/6: LOW or open-drain release only; internal pull-ups OFF.\nModule safe-voltage pull-up required; no carrier 3V3 pull-up.',15,160),
           ('Boot bus0: ToF1=0x30, ToF3=0x31.\nBus1: hold ToF4 LOW; readdress unswitched ToF2 to0x30;\nthen release and readdress ToF4 to0x31.',15,172)]
    for i,(text,x,y) in enumerate(notes):
        sch.append(['text',Q(text),['at',str(x),str(y),'0'],['effects',['font',['size','1','1']],['justify','left']],['uuid',uid('note/'+str(i))]])
    save_tree(path,sch);save_tree(ROOT/'CarrierDraft.kicad_sym',external)


def contract():
    path=ROOT/'design_contract.json';d=json.loads(path.read_text())
    d['status']='R4_FOUR_TOF_PCB_NATIVE_VALIDATION_PENDING_EXISTING_R3_FIRMWARE_INCOMPATIBLE'
    d['scope']='Four external ToF replace ultrasonic sensor; LCD, DHT11, water ADC, two external relays and external JGB37-555 motor retained. PCB and simulation only; no R4 firmware built/flashed or hardware validation claimed.'
    for ref in REMOVED:d['components'].pop(ref,None)
    for ref,data in TOFS.items():
        d['components'][ref]={k:copy.deepcopy(data[k]) for k in ('kind','value','pins','pin_labels','footprint')}
        d['components'][ref]['verification']=('User confirmed same six-pin XSHUT module; 2.54mm female socket pitch confirmed. '+XSHUT_NOTE+' New R4 physical board, cable fit, regulator capacity and four-sensor operation untested.')
    for pin in d['esp32']['pins']:
        if pin['net'] in RENAMES:
            pin['net']=RENAMES[pin['net']];pin['use']=pin['net']+'; LOW/open-drain release only; no internal pull-up'
            d['components']['A1']['pins'][pin['pad']]=pin['net']
        if pin['pad']=='J1.1':pin['library_pin_type']='power_out'
        if pin['gpio'] in (8,9):pin['use']='Shared ToF1/ToF3 I2C0 '+('SDA' if pin['gpio']==8 else 'SCL')
        if pin['gpio'] in (11,12):pin['use']='Shared ToF2/ToF4 I2C1 '+('SDA' if pin['gpio']==11 else 'SCL')
    d['esp32']['firmware_carrier_compatibility']='INCOMPATIBLE: current application is historical R3 with HC GPIO5/6. R4 requires new four-ToF addressing, XSHUT open-drain sequencing and validity-gated control firmware. No firmware build/flash is authorized or claimed in R4.'
    d['nets']={}
    for ref,data in d['components'].items():
        for pin,net in data['pins'].items():
            if net:d['nets'].setdefault(net,[]).append([ref,pin])
    d['behavior']['enable']='R4 intended target: four valid ToF readings satisfy the reviewed control conditions. Current R3 firmware is incompatible; thresholds/logic require R4 firmware implementation and hardware test.'
    d['behavior']['disable']='R4 target: any missing, stale, invalid, or out-of-condition ToF forces both external relays OFF. No implemented R4 runtime claim.'
    d['behavior']['tof_buses']='I2C0 SDA8/SCL9: ToF1(J3) XSHUT10 ->0x30, ToF3(J12) XSHUT5 ->0x31. I2C1 SDA11/SCL12: ToF2(J4) no XSHUT ->0x30 while ToF4 held LOW, then release ToF4(J13) XSHUT6 ->0x31.'
    d['behavior']['xshut_electrical_contract']=XSHUT_NOTE
    d['behavior']['expansion_monitoring']='LCD, DHT11 GPIO42 and water ADC GPIO1 mapping retained. Historical R3 breadboard input validation does not validate new R4 operation; current R3 firmware must not operate R4 XSHUT wiring.'
    d['behavior'].pop('future_tof3',None)
    d['power_topology']['esp32_5v_tap']=[v for v in d['power_topology']['esp32_5v_tap'] if 'HC' not in v]
    d['power_topology']['new_3v3_branches']=['J10 DHT11 VCC','J11 water +','J12 ToF3 VIN','J13 ToF4 VIN']
    d['power_topology']['tof_supply']='All four modules operate at 3V3. Existing J3/J4 require JP2/JP3 shunts1-2; J12/J13 pin1 is fixed3V3. J13 occupies former J5 area but carries NO5V.'
    d['pending_before_fabrication']=[v for v in d['pending_before_fabrication'] if not any(s in v for s in ('J12 future','Added third-ToF','R3 diagnostic firmware'))]
    d['pending_before_fabrication'] += [
        'R4 firmware is not implemented or flashed. Current R3 HC firmware is incompatible with GPIO5/6 XSHUT wiring; four-ToF addressing/control must be implemented and tested before operation.',
        'Four-ToF 3V3 regulator capacity, actual I2C pull-up and XSHUT voltage, bus rise time, optical interaction, cable mapping and sensor geometry require physical validation.',
        'New J13 six-pin female socket uses old J5 area but pin1 is fixed3V3; never reuse an HC cable by position. Actual module/socket body and enclosure fit require physical check.'
    ]
    rev=d['fabrication_revision'];rev.update(id='R4',date='2026-11-12',added_external_sockets=['J13'],promoted_external_sockets=['J12'],removed_components=sorted(REMOVED),existing_HC_preserved=False,future_ToF3_implemented=True,four_tof_pcb_implemented=True,
        production_firmware_integration='NOT_IMPLEMENTED_NOT_BUILT_NOT_FLASHED_EXISTING_R3_INCOMPATIBLE',
        native_cad_validation='reports/four_tof_r4_2026-11-12/cad/native_cad_validation.json',manufactured_carrier_tested=False)
    rev['prior_r3_evidence']={k:rev.pop(k) for k in ('breadboard_hardware_gate','firmware_source_comparison_sha256','integrated_runtime_evidence') if k in rev}
    rev.pop('echo_divider_ohms',None)
    rev['tof_VIN_user_confirmed_V']={f'ToF{i}':3.3 for i in (1,2,3,4)}
    d['sources_role']='Historical R3 firmware source hashes preserved for provenance only; they do not implement the R4 connector or four-ToF behavior.'
    dump(path,d)


def board():
    path=ROOT/(NAME+'.kicad_pcb');b=P.LoadBoard(str(path))
    fps={f.GetReference():f for f in b.GetFootprints()};assert 'J5' in fps and 'J13' not in fps
    nets={str(n.GetNetname()):n for n in b.GetNetsByNetcode().values()}
    removed_tracks=[];removed_objects=[]
    # Exact reviewed old J5/R5 power branches. Shared trunk nodes stay in place.
    obsolete_segments={
        ('+5V_ESP',(155.254,68.735),(155.254,78.387)),
        ('+5V_ESP',(121.98,78.387),(155.254,78.387)),
        ('GND',(162.874,67.973),(162.874,68.735)),
        ('GND',(162.874,65.179),(162.874,67.973)),
        ('GND',(152.714,65.179),(152.714,75.085)),
    }
    obsolete_vias={('+5V_ESP',(155.254,78.387)),('GND',(152.714,65.179))}
    for t in list(b.GetTracks()):
        net=t.GetNetname();a,c=sorted((tuple(xy(t.GetStart())),tuple(xy(t.GetEnd()))))
        via=isinstance(t,P.PCB_VIA)
        if net.startswith('HC_') or (not via and (net,a,c) in obsolete_segments) or (via and (net,a) in obsolete_vias):
            removed_tracks.append({'net':net,'from':a,'to':c,'via':via});b.Delete(t);removed_objects.append(t)
    for ref in REMOVED:b.Delete(fps[ref]);removed_objects.append(fps[ref])
    for name in ('TOF3_XSHUT','TOF4_XSHUT','unconnected-(J13-INT_NC-Pad5)'):
        if name not in nets:
            n=P.NETINFO_ITEM(b,name);b.Add(n);nets[name]=n
    for p in fps['A1'].Pads():
        if p.GetNumber()=='J1.5':p.SetNet(nets['TOF3_XSHUT'])
        if p.GetNumber()=='J1.6':p.SetNet(nets['TOF4_XSHUT'])
    sheet=child(parse((ROOT/(NAME+'.kicad_sch')).read_text()),'uuid')[1]
    for ref,data in TOFS.items():
        if ref in fps:f=fps[ref]
        else:
            f=P.FootprintLoad(str(LIB),data['footprint'].split(':',1)[1]);assert f
            f.SetReference(ref);f.SetFPIDAsString(data['footprint'])
            path_id=P.KIID_PATH();path_id.push_back(P.KIID(sheet));path_id.push_back(P.KIID(uid('symbol/'+ref)));f.SetPath(path_id);b.Add(f)
        f.SetValue(data['value']);x,y=data['position'];f.SetPosition(pt(x,y));f.SetOrientationDegrees(0)
        f.Reference().SetTextSize(pt(1,1));f.Reference().SetTextThickness(P.FromMM(.15));f.Reference().SetPosition(pt(x,y-2.7));f.Value().SetVisible(False)
        for pad in f.Pads():
            net=data['pins'][pad.GetNumber()];pad.SetNet(nets[net or f'unconnected-({ref}-INT_NC-Pad5)'])
    obsolete_texts={'GPIO5 SHARED','J5 OR J12','HC OR TOF3'}
    for t in list(b.GetDrawings()):
        if isinstance(t,P.PCB_TEXT):
            if t.GetText() in obsolete_texts:b.Delete(t);removed_objects.append(t)
            elif t.GetText()=='DC ONLY - PROTOTYPE R3':t.SetText('DC ONLY - PROTOTYPE R4')
    for text,x,y in [('TOF4 3V3',161.604,72.235),('V G C D - X',161.604,74.035),('XSHUT5',101.914,128.055)]:
        t=P.PCB_TEXT(b);t.SetText(text);t.SetPosition(pt(x,y));t.SetLayer(P.F_SilkS);t.SetTextSize(pt(1,1));t.SetTextThickness(P.FromMM(.15));b.Add(t)
    for name in ('HC_TRIG','HC_ECHO_DIV','HC_ECHO_5V'):
        if name in nets:b.Delete(nets[name])
    b.BuildConnectivity();P.SaveBoard(str(path),b)
    dump(REPORT/'removed_copper.json',removed_tracks)
    sync_outputs(b)


def routing_spec(b):
    pads=[];fixed=[];vias=[]
    for fp in b.GetFootprints():
        for p in fp.Pads():
            x,y=xy(p.GetPosition());size=xy(p.GetSize())
            data={'id':fp.GetReference()+'.'+p.GetNumber(),'x':x,'y':y,'net':p.GetNetname() or None,'diameter':max(size)}
            if p.GetShape()==P.PAD_SHAPE_RECT:
                if abs(p.GetOrientationDegrees()%180-90)<.01:size=size[::-1]
                data.update(shape='rect',width=size[0],height=size[1])
            pads.append(data)
    for t in b.GetTracks():
        if isinstance(t,P.PCB_VIA):
            x,y=xy(t.GetPosition());vias.append({'x':x,'y':y,'net':t.GetNetname(),'diameter':P.ToMM(t.GetWidth(P.F_Cu)),'drill':P.ToMM(t.GetDrillValue())})
        else:
            x1,y1=xy(t.GetStart());x2,y2=xy(t.GetEnd());fixed.append({'x1':x1,'y1':y1,'x2':x2,'y2':y2,'net':t.GetNetname(),'width':P.ToMM(t.GetWidth()),'layer':0 if t.GetLayer()==P.F_Cu else 1})
    outline=[]
    for s in b.GetDrawings():
        if isinstance(s,P.PCB_SHAPE) and s.GetLayer()==P.Edge_Cuts:outline.extend([xy(s.GetStart()),xy(s.GetEnd())])
    xs,ys=zip(*outline)
    return {'bounds':[min(xs),min(ys),max(xs),max(ys)],'grid':.254,'pads':pads,'fixed_tracks':fixed,'fixed_vias':vias,
            'clearance':.2,'edge_clearance':.25,'via_diameter':.7,'via_drill':.3,
            'net_widths':{'GND':.508,'3V3':.254,'+24V':2.032,'MOTOR_SW24':2.032,'+5V_IN':.508,'+5V_ESP':.508},
            'keepouts':[{'xmin':174.304,'ymin':81.435,'xmax':178.5,'ymax':104.295,'layers':[0,1]}],
            'net_order':['TOF4_XSHUT','TOF3_XSHUT','TOF2_SDA','TOF2_SCL','3V3','GND'],
            'time_limit_s':240,'max_expansions':900000}


def repair_j13_supply_clearance(b):
    """Reroute only the J1 +5V feed that crosses the added fifth J13 hole."""
    remove_ids={'45a23ac6-a2f3-46a3-9436-48b5aca2a758','c24b2080-9b35-4a7c-a20d-dd563ba3cf8a'}
    held=[]
    for t in list(b.GetTracks()):
        if t.m_Uuid.AsString() in remove_ids:b.Delete(t);held.append(t)
    assert len(held)==2, 'Expected the reviewed R3 J1 feed segment pair'
    spec=routing_spec(b)
    # Keep all obstacles, but expose only the J1 pad and the existing branch via
    # as terminals. This avoids rerouting unrelated legacy pad-contact geometry.
    for p in spec['pads']:
        if p['id']!='J1.1':p['net']=None
    spec['pads'].append({'id':'existing_5V_branch_via','x':164.398,'y':70.259,'net':'+5V_IN','diameter':.7})
    spec['net_order']=['+5V_IN']
    result=route_board(spec)
    assert not result['unrouted'],result['unrouted']
    net=b.FindNet('+5V_IN')
    for tr in result['tracks']:
        assert tr['net']=='+5V_IN'
        t=P.PCB_TRACK(b);t.SetStart(pt(tr['x1'],tr['y1']));t.SetEnd(pt(tr['x2'],tr['y2']));t.SetWidth(P.FromMM(tr['width']));t.SetLayer(P.F_Cu if tr['layer']==0 else P.B_Cu);t.SetNet(net);b.Add(t)
    for item in result['vias']:
        v=P.PCB_VIA(b);v.SetPosition(pt(item['x'],item['y']));v.SetWidth(P.FromMM(item['diameter']));v.SetDrill(P.FromMM(item['drill']));v.SetViaType(P.VIATYPE_THROUGH);v.SetLayerPair(P.F_Cu,P.B_Cu);v.SetNet(net);b.Add(v)
    anchor=(164.398,70.259)
    anchor_layers={t.GetLayer() for t in b.GetTracks() if not isinstance(t,P.PCB_VIA) and t.GetNetname()=='+5V_IN' and anchor in (tuple(xy(t.GetStart())),tuple(xy(t.GetEnd())))}
    if len(anchor_layers)==1:
        for t in list(b.GetTracks()):
            if isinstance(t,P.PCB_VIA) and t.m_Uuid.AsString()=='cc53f2e2-2e88-4ed7-bea2-b9143a82a1ad':b.Delete(t);held.append(t)
        result['removed_obsolete_one_layer_via']=list(anchor)
    dump(REPORT/'j13_5v_feed_clearance_routing.json',result)


def route():
    path=ROOT/(NAME+'.kicad_pcb');b=P.LoadBoard(str(path));spec=routing_spec(b)
    dump(REPORT/'incremental_routing_spec.json',spec);result=route_board(spec)
    dump(REPORT/'incremental_routing_raw_result.json',result)
    allowed={'TOF3_XSHUT','TOF4_XSHUT','TOF2_SDA','TOF2_SCL','3V3','GND'}
    excluded=[t for t in result['tracks'] if t['net'] not in allowed]
    result['tracks']=[t for t in result['tracks'] if t['net'] in allowed];result['vias']=[v for v in result['vias'] if v['net'] in allowed]
    result['scope_filter']={'allowed_nets':sorted(allowed),'excluded_unrelated_segments':len(excluded)}
    dump(REPORT/'incremental_routing_result.json',result)
    nets={str(n.GetNetname()):n for n in b.GetNetsByNetcode().values()}
    for tr in result['tracks']:
        t=P.PCB_TRACK(b);t.SetStart(pt(tr['x1'],tr['y1']));t.SetEnd(pt(tr['x2'],tr['y2']));t.SetWidth(P.FromMM(tr['width']));t.SetLayer(P.F_Cu if tr['layer']==0 else P.B_Cu);t.SetNet(nets[tr['net']]);b.Add(t)
    for item in result['vias']:
        v=P.PCB_VIA(b);v.SetPosition(pt(item['x'],item['y']));v.SetWidth(P.FromMM(item['diameter']));v.SetDrill(P.FromMM(item['drill']));v.SetViaType(P.VIATYPE_THROUGH);v.SetLayerPair(P.F_Cu,P.B_Cu);v.SetNet(nets[item['net']]);b.Add(v)
    repair_j13_supply_clearance(b)
    b.BuildConnectivity();P.ZONE_FILLER(b).Fill(b.Zones());P.SaveBoard(str(path),b);sync_outputs(b)
    print(json.dumps({'added_segments':len(result['tracks']),'added_vias':len(result['vias']),'unrouted':result['unrouted'],'stats':result['stats']},ensure_ascii=False),flush=True)


def sync_outputs(b=None):
    b=b or P.LoadBoard(str(ROOT/(NAME+'.kicad_pcb')))
    d=json.loads((ROOT/'design_contract.json').read_text());layout=json.loads((ROOT/'component_layout.json').read_text())
    for ref in REMOVED:layout['components'].pop(ref,None)
    for f in b.GetFootprints():
        ref=f.GetReference();data=layout['components'].setdefault(ref,{})
        data.update(position_mm=xy(f.GetPosition()),rotation=f.GetOrientationDegrees(),footprint=f.GetFPIDAsString(),value=f.GetValue())
        if ref in d['components']:data.update(kind=d['components'][ref]['kind'],pins=d['components'][ref]['pins'])
    layout.update(source_pcb_sha256=sha(ROOT/(NAME+'.kicad_pcb')),revision='R4');dump(ROOT/'component_layout.json',layout)
    dump(ROOT/'routing_spec.json',routing_spec(b))
    with (ROOT/'bom.csv').open('w',newline='',encoding='utf-8-sig') as out:
        w=csv.writer(out);w.writerow(['Reference','Value','Kind','Footprint','Verification'])
        for f in sorted(b.GetFootprints(),key=lambda f:f.GetReference()):
            ref=f.GetReference();c=d['components'].get(ref,{})
            w.writerow([ref,f.GetValue(),c.get('kind','mount'),f.GetFPIDAsString(),c.get('verification','Generic candidate; verify hardware/mechanics')])
    with (ROOT/'connector_pinout.csv').open('w',newline='',encoding='utf-8-sig') as out:
        w=csv.writer(out);w.writerow(['Reference','Pad','Signal','ModuleLabel','HardwareStatus'])
        for ref,c in d['components'].items():
            if not ref.startswith('J'):continue
            for pin,net in c['pins'].items():w.writerow([ref,pin,net or 'NC',c.get('pin_labels',{}).get(pin,''),c.get('verification','')])
    with (ROOT/'wiring_matrix.csv').open('w',newline='',encoding='utf-8-sig') as out:
        w=csv.writer(out);w.writerow(['Net','Reference','Pad'])
        for net,entries in sorted(d['nets'].items()):
            for ref,pin in sorted(entries):w.writerow([net,ref,pin])


def validate(cli):
    """Run native validation and report the CAD-only geometry evidence."""
    commands=[]
    def run(args,name):
        result=subprocess.run([cli]+args,cwd=ROOT,text=True,capture_output=True)
        (REPORT/(name+'.log')).write_text(result.stdout+result.stderr)
        commands.append({'command':[cli]+args,'returncode':result.returncode})
        return result
    erc=run(['sch','erc','--format','json','--severity-all','--exit-code-violations','-o',str(REPORT/'erc.json'),str(ROOT/(NAME+'.kicad_sch'))],'erc')
    netlist=run(['sch','export','netlist','--format','kicadxml','-o',str(REPORT/'netlist.xml'),str(ROOT/(NAME+'.kicad_sch'))],'netlist')
    drc=run(['pcb','drc','--refill-zones','--save-board','--schematic-parity','--all-track-errors','--format','json','--severity-all','--exit-code-violations','-o',str(REPORT/'drc.json'),str(ROOT/(NAME+'.kicad_pcb'))],'drc')
    b=P.LoadBoard(str(ROOT/(NAME+'.kicad_pcb')));sync_outputs(b)
    ei=[v for s in json.loads((REPORT/'erc.json').read_text()).get('sheets',[]) for v in s.get('violations',[])]
    di=json.loads((REPORT/'drc.json').read_text());project=json.loads((ROOT/(NAME+'.kicad_pro')).read_text())
    native_pass=not any((erc.returncode,drc.returncode,netlist.returncode,len(ei),len(di.get('violations',[])),len(di.get('unconnected_items',[])),len(di.get('schematic_parity',[]))))
    contract_path=ROOT/'design_contract.json';design=json.loads(contract_path.read_text())
    design['status']='R4_FOUR_TOF_PCB_NATIVE_VALIDATION_PASS_EXISTING_R3_FIRMWARE_INCOMPATIBLE' if native_pass else 'R4_NATIVE_VALIDATION_FAILED'
    design['fabrication_revision']['native_cad_status']='PASS_ZERO_ERC_DRC_UNCONNECTED_PARITY' if native_pass else 'FAIL'
    dump(contract_path,design)
    fps={f.GetReference():f for f in b.GetFootprints()}
    with tempfile.TemporaryDirectory(prefix='four-tof-r4-cad-baseline-') as temp:
        old_path=Path(temp)/(NAME+'.kicad_pcb')
        with zipfile.ZipFile(REPORT.parent/'source_before_r4.zip') as z:
            old_path.write_bytes(z.read('pcb/24v_motor_carrier/'+NAME+'.kicad_pcb'))
        old=P.LoadBoard(str(old_path));old_fps={f.GetReference():f for f in old.GetFootprints()}
        unchanged=[]
        for ref,f in old_fps.items():
            if ref in REMOVED:continue
            now=fps[ref]
            assert xy(f.GetPosition())==xy(now.GetPosition()) and f.GetOrientationDegrees()==now.GetOrientationDegrees(),ref
            assert sorted((p.GetNumber(),xy(p.GetPosition()),xy(p.GetDrillSize()),xy(p.GetSize())) for p in f.Pads())==sorted((p.GetNumber(),xy(p.GetPosition()),xy(p.GetDrillSize()),xy(p.GetSize())) for p in now.Pads()),ref
            unchanged.append(ref)
        def outlines(board):
            return sorted((xy(g.GetStart()),xy(g.GetEnd()),int(g.GetShape())) for g in board.GetDrawings() if isinstance(g,P.PCB_SHAPE) and g.GetLayer()==P.Edge_Cuts)
        assert outlines(b)==outlines(old),'Board outline changed'
    def courtyard(f):
        boxes=[g.GetBoundingBox() for g in f.GraphicalItems() if g.GetLayer()==P.F_CrtYd]
        return [round(P.ToMM(min(v.GetX() for v in boxes)),6),round(P.ToMM(min(v.GetY() for v in boxes)),6),round(P.ToMM(max(v.GetRight() for v in boxes)),6),round(P.ToMM(max(v.GetBottom() for v in boxes)),6)] if boxes else None
    def gap(a,c):
        return round(math.hypot(max(a[0]-c[2],c[0]-a[2],0),max(a[1]-c[3],c[1]-a[3],0)),6)
    bounds=routing_spec(b)['bounds'];box=courtyard(fps['J13'])
    neighbors=sorted(({'reference':ref,'courtyard_gap_mm':gap(box,courtyard(f))} for ref,f in fps.items() if ref!='J13' and courtyard(f)),key=lambda p:p['courtyard_gap_mm'])
    settings=project.get('board',{}).get('design_settings',{})
    report={'status':'PASS_NATIVE_CAD_ONLY' if native_pass else 'FAIL',
            'scope':'PCB connectivity/rules and logical schematic parity only; no four-ToF firmware build, flash, sensor test, current capacity or actual socket/enclosure fit certification.',
            'kicad_version':di['kicad_version'],'commands':commands,'erc_violation_count':len(ei),'drc_violation_count':len(di.get('violations',[])),
            'unconnected_count':len(di.get('unconnected_items',[])),'schematic_parity_count':len(di.get('schematic_parity',[])),
            'configured_drc_exclusions':settings.get('drc_exclusions',[]),'configured_erc_exclusions':project.get('erc',{}).get('erc_exclusions',[]),
            'configured_ignored_drc_rules':[k for k,v in settings.get('rule_severities',{}).items() if v=='ignore'],
            'configured_ignored_erc_rules':[k for k,v in project.get('erc',{}).get('rule_severities',{}).items() if v=='ignore'],
            'native_default_ignored_checks':di.get('ignored_checks',[]),'footprint_count':len(fps),'track_count':sum(not isinstance(t,P.PCB_VIA) for t in b.GetTracks()),'via_count':sum(isinstance(t,P.PCB_VIA) for t in b.GetTracks()),
            'removed_components':sorted(REMOVED),'added_components':['J13'],'retained_component_positions_and_pad_geometry_unchanged':sorted(unchanged),'board_outline_unchanged':True,
            'j13':{'position_mm':xy(fps['J13'].GetPosition()),'courtyard_bbox_mm':box,'nearest_courtyards':neighbors[:6],
                   'rectangular_board_envelope_margin_mm':{'left':round(box[0]-bounds[0],6),'top':round(box[1]-bounds[1],6),'right':round(bounds[2]-box[2],6),'bottom':round(bounds[3]-box[3],6)},
                   'pitch_mm':2.54,'drill_mm':1.1,'pad_diameter_mm':2.0,'physical_fit':'Unbranded socket/cable/enclosure not physically measured; courtyard is candidate geometry only.'},
            'xshut_carrier_pullups_added':False,'a1_3v3_source_pin':'J1.1 power_out; J1.2 passive','existing_firmware':'Historical R3 remains unchanged and is incompatible with R4 XSHUT wiring.',
            'source_sha256':{name:sha(ROOT/name) for name in (NAME+'.kicad_pcb',NAME+'.kicad_sch',NAME+'.kicad_pro','CarrierDraft.kicad_sym','design_contract.json','component_layout.json','bom.csv','connector_pinout.csv','wiring_matrix.csv')},
            'baseline_zip_sha256':sha(REPORT.parent/'source_before_r4.zip')}
    dump(REPORT/'native_cad_validation.json',report)
    assert report['status']=='PASS_NATIVE_CAD_ONLY',report
    print(json.dumps({k:report[k] for k in ('status','erc_violation_count','drc_violation_count','unconnected_count','schematic_parity_count','footprint_count','track_count','via_count')}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply-only',action='store_true');parser.add_argument('--route-only',action='store_true');parser.add_argument('--sync-only',action='store_true')
    parser.add_argument('--validate-only',action='store_true');parser.add_argument('--cli',default='/tmp/kicad10-runtime/kicad-cli')
    a=parser.parse_args();REPORT.mkdir(parents=True,exist_ok=True)
    assert (REPORT.parent/'source_before_r4.zip').exists(),'Immutable R3 baseline required'
    if a.validate_only:validate(a.cli);return
    if a.sync_only:sync_outputs();return
    if not a.route_only:schematic();contract();board()
    if not a.apply_only:route()


if __name__=='__main__':main()
