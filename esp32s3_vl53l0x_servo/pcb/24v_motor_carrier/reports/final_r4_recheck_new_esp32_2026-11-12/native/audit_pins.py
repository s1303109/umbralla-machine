"""Read-only independent native R4 pin audit. Writes only beside this script.

Run with /tmp/kicad10-runtime/python and --netlist FRESH_NATIVE_XML.
No project generation/checker code is imported; expected_r4 is a fixed review table.
"""
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone
import argparse, csv, hashlib, json, xml.etree.ElementTree as ET
import pcbnew as P
from expected_r4 import EXPECTED, GPIO_TO_PAD, APPLICATION_GPIO, GROUPS

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
REPO=PROJECT.parents[1]
REPORT=HERE.parent
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def norm(s): return None if not s or s == 'NC' or s.startswith('unconnected-') else s
def flatten(d): return {(r,str(p)):n for r,c in d.items() for p,n in c.items()}
def nets(d):
    result=defaultdict(set)
    for (r,p),n in d.items():
        if n is not None: result[n].add((r,p))
    return dict(result)
def jsonnets(d):return {n:sorted(list(v)) for n,v in sorted(d.items())}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--netlist',type=Path,required=True);args=ap.parse_args();args.netlist=args.netlist.resolve()
    source_files=[PROJECT/(n) for n in ['esp32s3_24v_carrier.kicad_pcb','esp32s3_24v_carrier.kicad_sch',
        'design_contract.json','connector_pinout.csv','wiring_matrix.csv','bom.csv']]+[args.netlist]
    hashes={str(p.relative_to(PROJECT)):sha(p) for p in source_files}
    checks=[]
    def check(name,ok,detail=None):
        checks.append({'name':name,'pass':bool(ok),**({'detail':detail} if detail is not None else {})})
    board=P.LoadBoard(str(source_files[0])); fps={f.GetReference():f for f in board.GetFootprints()}
    electrical={(r,p.GetNumber()):norm(p.GetNetname()) for r,f in fps.items() for p in f.Pads() if p.GetAttribute()==P.PAD_ATTRIB_PTH}
    raw={(r,p.GetNumber()):p.GetNetname() for r,f in fps.items() for p in f.Pads()}
    fixed=flatten(EXPECTED); expected_nets=nets(fixed)
    check('Fixed table has 120 plated pads, 17 NC pads, 34 functional nets',len(fixed)==120 and sum(v is None for v in fixed.values())==17 and len(expected_nets)==34)
    check('All 120 native plated pad identities and nets equal independent expected map',electrical==fixed,
          [dict(ref=r,pad=p,expected=fixed.get((r,p),'MISSING'),actual=electrical.get((r,p),'MISSING')) for r,p in sorted(set(fixed)|set(electrical)) if fixed.get((r,p),'MISSING')!=electrical.get((r,p),'MISSING')])
    pads=[p for f in fps.values() for p in f.Pads()]
    check('Exactly 24 footprints, 123 pads, 120 PTH, 3 NPTH',len(fps)==24 and len(pads)==123 and sum(p.GetAttribute()==P.PAD_ATTRIB_PTH for p in pads)==120 and sum(p.GetAttribute()==P.PAD_ATTRIB_NPTH for p in pads)==3)
    check('J5, R4 and R5 absent',not {'J5','R4','R5'} & set(fps))
    xml=ET.parse(args.netlist); xmlpins={};xmlraw={}; types={};multiplicity=Counter()
    for n in xml.findall('./nets/net'):
        for node in n.findall('node'):
            key=(node.get('ref'),node.get('pin'));multiplicity[key]+=1
            xmlpins[key]=norm(n.get('name'));xmlraw[key]=n.get('name');types[key]=node.get('pintype','')
    check('Fresh native schematic XML matches all 120 independent expected pads',xmlpins==fixed)
    check('Every native XML pin appears exactly once',all(v==1 for v in multiplicity.values()))
    check('All 17 unused pins explicit native schematic NC and single-pad PCB nets',all(types.get(k,'').endswith('no_connect') and raw.get(k,'').startswith('unconnected-') and xmlraw[k].startswith('unconnected-') for k,v in fixed.items() if v is None) and len({raw[k] for k,v in fixed.items() if v is None})==17)
    contract=json.loads((PROJECT/'design_contract.json').read_text())
    cpins=flatten({r:c['pins'] for r,c in contract['components'].items()})
    check('Contract component pin map equals independent expected map',cpins==fixed)
    cnets={n:set(map(tuple,v)) for n,v in contract['nets'].items()}
    check('Contract complete net memberships equal independent expected map',cnets==expected_nets)
    contract_a1={p['pad']:p['net'] for p in contract['esp32']['pins']}
    check('Contract 44 ESP32 pad entries equal independent expected map',contract_a1==EXPECTED['A1'])
    check('GPIO-to-physical-pad mapping independently matches all 36 GPIOs',contract['esp32']['gpio_to_pad']=={str(k):v for k,v in GPIO_TO_PAD.items()})
    assigned=sorted(g for g,p in GPIO_TO_PAD.items() if fixed[('A1',p)] is not None)
    check('24 unique application GPIO; 13 LCD+2 relay+1 DHT+1 water+7 ToF',assigned==APPLICATION_GPIO and len(assigned)==24 and sorted(g for group in GROUPS.values() for g in group)==assigned)
    check('Reserved35/36/37 and strapping0/3/45/46 all NC',all(fixed[('A1',GPIO_TO_PAD[g])] is None for g in [35,36,37,0,3,45,46]))
    for filename,expect in [('connector_pinout.csv',{k:v for k,v in fixed.items() if k[0].startswith('J')})]:
        with (PROJECT/filename).open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        got={(r['Reference'],r['Pad']):norm(r['Signal']) for r in rows}
        check('Connector CSV all pins including NC match independent expected map',got==expect and len(got)==len(rows))
    with (PROJECT/'wiring_matrix.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    expected_wire={k:v for k,v in fixed.items() if v is not None}
    wire={(r['Reference'],r['Pad']):r['Net'] for r in rows}
    check('Wiring CSV all functional nodes match independent expected map',wire==expected_wire and len(wire)==len(rows))
    with (PROJECT/'bom.csv').open(encoding='utf-8-sig',newline='') as f:bom=list(csv.DictReader(f))
    check('BOM references exactly native footprint set',set(r['Reference'] for r in bom)==set(fps) and len(bom)==len(fps))
    native_nets=nets(electrical)
    check('No HC_TRIG, HC_ECHO_DIV or HC_ECHO_5V in PCB pad or track/via nets',not any('HC_' in p.GetNetname() for p in pads) and not any('HC_' in t.GetNetname() for t in board.GetTracks()))
    xs={'TOF1_XSHUT':{('A1','J1.16'),('J3','6')},'TOF3_XSHUT':{('A1','J1.5'),('J12','6')},'TOF4_XSHUT':{('A1','J1.6'),('J13','6')}}
    check('All XSHUT nets exactly GPIO plus sensor socket: no divider or carrier pull-up',all(native_nets.get(n)==v for n,v in xs.items()))
    check('J12/J13 pin1 3V3 and pin5 NC; no 5V pad on either socket',all(electrical[(r,'1')]=='3V3' and electrical[(r,'5')] is None and all('+5V' not in (electrical[(r,str(i))] or '') for i in range(1,7)) for r in ['J12','J13']))
    check('ToF2 remains 4-pin always-on with no XSHUT',set(p for r,p in electrical if r=='J4')=={'1','2','3','4'} and not any(n=='TOF2_XSHUT' for n in native_nets))
    motor={'MOTOR_SW24':{('J8','2'),('J9','1'),('D1','K')},'+24V':{('J1','3'),('J8','1')}}
    check('Motor positive/negative, diode K/A and relay interfaces preserved',all(native_nets.get(n)==v for n,v in motor.items()) and electrical[('J9','2')]=='GND' and electrical[('D1','A')]=='GND' and electrical[('Q2','C')]=='K2_IN_L' and electrical[('Q2','E')]=='GND' and electrical[('R3','1')]=='+5V_IN')
    base=json.loads((REPORT/'baseline.json').read_text());firmware={}
    for name,original_sha in base['files_sha256'].items():
        if name.startswith('main/') or name in ['CMakeLists.txt','sdkconfig','sdkconfig.defaults']:
            firmware[name]={'sha256':sha(REPO/name),'matches_baseline':sha(REPO/name)==original_sha}
    check('Current firmware/build configuration preserved byte-for-byte',all(v['matches_baseline'] for v in firmware.values()))
    check('Audited source files unchanged during audit',all(sha(p)==hashes[str(p.relative_to(PROJECT))] for p in source_files))
    report={'status':'PASS' if all(c['pass'] for c in checks) else 'FAIL','generated_utc':datetime.now(timezone.utc).isoformat(),
        'scope':'Native logical pin identities and cross-file agreement; no firmware changes, hardware measurements, or claim of full R4 firmware compatibility.',
        'independence':'Expected 120 plated-pad map is hand-specified in expected_r4.py, not copied from generated contract/CSV/netlist.',
        'source_sha256':hashes,'kicad_version':P.GetBuildVersion(),'counts':{'footprints':len(fps),'pads':len(pads),'plated_pads':len(electrical),'NC_pads':17,'functional_nets':len(native_nets),'application_GPIO':len(assigned)},
        'checks':checks,'GPIO_groups':GROUPS,'GPIO_to_pad':GPIO_TO_PAD,'net_memberships':jsonnets(expected_nets),'firmware_source_preservation':firmware,
        'firmware_R4_compatibility':'NOT IMPLEMENTED: preserved main firmware still uses HC GPIO5/6 and two ToFs; four-ToF addressing/open-drain reset policy belongs to future firmware work.'}
    (HERE/'pin_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    with (HERE/'all_120_pins.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['Reference','Pad','Expected','NativePCB','NativeXML','Contract','Pass'])
        for (r,p),v in sorted(fixed.items()):w.writerow([r,p,v or 'NC',electrical.get((r,p)) or 'NC',xmlpins.get((r,p)) or 'NC',cpins.get((r,p)) or 'NC',v==electrical.get((r,p))==xmlpins.get((r,p))==cpins.get((r,p))])
    print(json.dumps({'status':report['status'],'counts':report['counts'],'failures':[c for c in checks if not c['pass']]},ensure_ascii=False,indent=2))
    raise SystemExit(0 if report['status']=='PASS' else 1)

if __name__=='__main__':main()
