#!/usr/bin/env python3
"""R4 offline circuit evidence. No device access, firmware modification/build/flash."""
from pathlib import Path
import argparse,csv,hashlib,json,os,shutil,subprocess,sys,xml.etree.ElementTree as ET
from datetime import datetime,timezone
from retained_power import retained_power
from four_tof_circuits import i2c_cases,xshut_cases,rail_cases
from address_model import run_cases
HERE=Path(__file__).resolve().parent
BOARD=HERE.parents[2]
PROJECT=BOARD.parents[1]
RAW=HERE/'raw'; DECKS=HERE/'circuits'; CHARTS=HERE/'charts'

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def ngenv(binary):
    env=os.environ.copy();lib=Path(binary).resolve().parents[1]/'lib/x86_64-linux-gnu'
    if lib.is_dir():env['LD_LIBRARY_PATH']=str(lib)+':'+env.get('LD_LIBRARY_PATH','')
    return env

def run(ngspice,name,body,analysis,vectors,axis):
    dest=RAW/(name+'.dat');deck=DECKS/(name+'.cir')
    dest.unlink(missing_ok=True)
    # Absolute destination lets a user rerun a deck directly with ngspice -b.
    deck.write_text(name+'\n'+body+'\n.control\nset noaskquit\nset wr_singlescale\nset wr_vecnames\n'+analysis+'\nwrdata '+str(dest)+' '+' '.join(vectors)+'\nquit\n.endc\n.end\n')
    p=subprocess.run([ngspice,'-b',str(deck)],cwd=HERE,env=ngenv(ngspice),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
    (RAW/(name+'.log')).write_text(p.stdout)
    assert p.returncode==0 and dest.is_file(),(name,p.stdout)
    rows=[[float(x) for x in l.split()] for l in dest.read_text().splitlines()[1:] if l.strip()]
    assert rows and all(len(r)==len(vectors)+1 for r in rows),(name,len(rows))
    with (RAW/(name+'.csv')).open('w') as f:
        w=csv.writer(f);w.writerow([axis]+vectors);w.writerows(rows)
    return rows

def validate_netlist(path):
    tree=ET.parse(path)
    components={c.attrib['ref']:c.findtext('value') for c in tree.findall('./components/comp')}
    endpoints={(n.attrib['ref'],n.attrib['pin']):net.attrib['name'].lstrip('/')
               for net in tree.findall('./nets/net') for n in net.findall('node')}
    assert not ({'J5','R4','R5'} & components.keys()),'R4 must remove HC connector and divider'
    assert not any(v.startswith('HC_') for v in endpoints.values()),'No R3 HC nets in R4'
    expected={('R1','1'):'GPIO2_K2_DRIVE',('R1','2'):'Q2_BASE',('R2','1'):'Q2_BASE',('R2','2'):'GND',
              ('R3','1'):'+5V_IN',('R3','2'):'K2_IN_L',('Q2','B'):'Q2_BASE',('Q2','E'):'GND',('Q2','C'):'K2_IN_L',
              ('D1','A'):'GND',('D1','K'):'MOTOR_SW24',('J1','1'):'+5V_IN',('J1','2'):'GND',('J1','3'):'+24V',
              ('J7','1'):'+5V_ESP',('J7','2'):'GND',('J7','3'):'K2_IN_L',
              ('J8','1'):'+24V',('J8','2'):'MOTOR_SW24',('J9','1'):'MOTOR_SW24',('J9','2'):'GND',
              ('JP2','1'):'3V3',('JP2','2'):'TOF1_VIN',('JP2','3'):'+5V_ESP',
              ('JP3','1'):'3V3',('JP3','2'):'TOF2_VIN',('JP3','3'):'+5V_ESP',
              ('J3','1'):'TOF1_VIN',('J3','2'):'GND',('J3','3'):'TOF1_SCL',('J3','4'):'TOF1_SDA',('J3','6'):'TOF1_XSHUT',
              ('J4','1'):'TOF2_VIN',('J4','2'):'GND',('J4','3'):'TOF2_SCL',('J4','4'):'TOF2_SDA',
              ('J12','1'):'3V3',('J12','2'):'GND',('J12','3'):'TOF1_SCL',('J12','4'):'TOF1_SDA',('J12','6'):'TOF3_XSHUT',
              ('J13','1'):'3V3',('J13','2'):'GND',('J13','3'):'TOF2_SCL',('J13','4'):'TOF2_SDA',('J13','6'):'TOF4_XSHUT',
              ('A1','J1.12'):'TOF1_SDA',('A1','J1.15'):'TOF1_SCL',('A1','J1.16'):'TOF1_XSHUT',
              ('A1','J1.17'):'TOF2_SDA',('A1','J1.18'):'TOF2_SCL',('A1','J1.5'):'TOF3_XSHUT',('A1','J1.6'):'TOF4_XSHUT',
              ('A1','J2.5'):'GPIO2_K2_DRIVE',('A1','J1.1'):'3V3',('A1','J1.2'):'3V3',
              ('J10','1'):'3V3',('J10','2'):'DHT11_DAT',('J10','3'):'GND',
              ('J11','1'):'WATER_ADC',('J11','2'):'3V3',('J11','3'):'GND'}
    for key,net in expected.items():assert endpoints.get(key)==net,(key,endpoints.get(key),net)
    for ref in ['J3','J12','J13']:assert endpoints[(ref,'5')].startswith('unconnected-'),ref+' INT must be NC'
    assert ('J4','6') not in endpoints,'ToF2 existing 4-pin connector has no XSHUT'
    def ohms(t):return float(t[:-1])*1000 if t.lower().endswith('k') else float(t)
    values={r:ohms(components[r]) for r in ['R1','R2','R3']}
    assert values=={'R1':1500,'R2':47000,'R3':4700},values
    contract=json.loads((BOARD/'design_contract.json').read_text())
    for ref in ['JP2','JP3']:assert 'SHUNT 1-2' in contract['components'][ref]['assembly_default'],ref
    return {'named_endpoint_count':len(expected),'named_endpoints':{f'{r}.{p}':n for (r,p),n in expected.items()},
            'resistances_ohm':values,'HC_connector_divider_and_nets_absent':True,'ToF_INT_pins_NC':True,
            'existing_ToF2_has_no_XSHUT':True,'JP2_JP3_assembly':'SHUNT 1-2 (3V3); pin3 remains alternate +5V_ESP and must not be selected',
            'component_count':len(components),'net_count':len(tree.findall('./nets/net'))}

def frozen_firmware():
    baseline=json.loads((HERE.parent/'baseline.json').read_text())
    selected={k:v for k,v in baseline['files'].items() if not k.startswith('pcb/')}
    for name,item in selected.items():assert sha(PROJECT/name)==item['sha256'],f'Frozen non-PCB input changed: {name}'
    return {k:v['sha256'] for k,v in selected.items()}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ngspice',default=shutil.which('ngspice') or '/tmp/pcb-ngspice-runtime/extracted/usr/bin/ngspice')
    p.add_argument('--netlist',type=Path,required=True)
    p.add_argument('--expected-netlist-sha256',required=True)
    p.add_argument('--audit',type=Path,help='Final native manufacturing release_audit.json')
    args=p.parse_args();args.netlist=args.netlist.resolve()
    assert sha(args.netlist)==args.expected_netlist_sha256,'Netlist hash differs from caller approved fresh R4 export'
    binding=validate_netlist(args.netlist)
    source_names=['esp32s3_24v_carrier.kicad_pcb','esp32s3_24v_carrier.kicad_sch','esp32s3_24v_carrier.kicad_pro','design_contract.json']
    source_hashes={n:sha(BOARD/n) for n in source_names}
    audit_hash=None
    if args.audit:
        audit=json.loads(args.audit.read_text());audit_hash=sha(args.audit)
        for name in ['esp32s3_24v_carrier.kicad_pcb','esp32s3_24v_carrier.kicad_sch']:
            assert source_hashes[name]==audit['input_sha256'][name],f'Audit/current CAD mismatch: {name}'
    firmware=frozen_firmware()
    for d in [RAW,DECKS,CHARTS]:d.mkdir(exist_ok=True)
    version=subprocess.run([args.ngspice,'--version'],env=ngenv(args.ngspice),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True).stdout
    (RAW/'ngspice_version.txt').write_text(version)
    result={'status':'R4_CONDITIONAL_OFFLINE_MODELS_COMPLETE','date_utc':datetime.now(timezone.utc).isoformat(),
            'physical_test':False,'actual_hardware_power_test':False,'physical_usb_or_serial_device_accessed':False,
            'current_firmware_unchanged':True,'current_firmware_compatible_with_R4':False,
            'firmware_build_or_flash_performed':False,'full_sensor_or_firmware_simulation':False,
            'netlist':str(args.netlist.relative_to(BOARD)),'netlist_sha256':sha(args.netlist),
            'source_artifacts_sha256':source_hashes,'native_audit_sha256':audit_hash,
            'native_cad_binding':binding,'frozen_non_pcb_files_sha256':firmware,
            'ngspice_version':version,'ngspice_binary_sha256':sha(args.ngspice),
            'scope':'Four VL53L0X connector topology, retained Q2/K2/motor examples, hypothetical I2C/XSHUT/3V3 analog circuits, and separately labeled abstract address-state model. No HC-SR04/ECHO circuit exists in R4.',
            'models_are_conditional':True,'all_four_modules_assumed_VIN_v':3.3,
            'module_identity_evidence':'User confirmed both added modules are the same 6-pin VL53L0X type with XSHUT. Module internal schematic, pull-up values/native rails, cable capacitance and dev-board LDO capacity remain unmeasured.',
            'reproduction_command':['python3','run_simulation.py','--ngspice',args.ngspice,'--netlist',str(args.netlist),'--expected-netlist-sha256',args.expected_netlist_sha256]+(['--audit',str(args.audit.resolve())] if args.audit else [])}
    retained_power(args.ngspice,result,run,HERE)
    result['four_ToF_I2C']=i2c_cases(args.ngspice,run)
    result['XSHUT']=xshut_cases(args.ngspice,run)
    result['three_volt_three_load']=rail_cases(args.ngspice,run)
    result['address_state_model']=run_cases()
    (RAW/'address_state_model.json').write_text(json.dumps(result['address_state_model'],ensure_ascii=False,indent=2)+'\n')
    assert source_hashes=={n:sha(BOARD/n) for n in source_names},'Source changed while simulating'
    assert firmware==frozen_firmware()
    assert sha(args.netlist)==args.expected_netlist_sha256
    result['ngspice_circuit_count']=len(list(DECKS.glob('*.cir')))
    result['checks']={'fresh_R4_netlist_bound_to_explicit_sha256':True,'R4_named_connectivity_verified':True,
                      'R3_HC_ECHO_absent_and_not_simulated':True,'retained_Q2_motor_generic_models_checked':True,
                      'two_buses_four_ToF_RC_sweep_completed':True,'XSHUT_LOW_or_HiZ_model_completed':True,
                      'expected_analog_failure_conditions_preserved':True,'abstract_address_cases_match_expected':True,
                      '3V3_results_do_not_guarantee_unknown_LDO':True,'source_and_firmware_hashes_unchanged_during_run':True}
    (HERE/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    from reporting import write_report
    write_report(result,HERE)
    # Self-excluding manifest covers all generated circuits, raw data, references and scripts.
    artifacts={str(q.relative_to(HERE)):sha(q) for q in sorted(HERE.rglob('*')) if q.is_file() and q.name!='evidence_manifest.json' and '__pycache__' not in q.parts}
    manifest={'source_netlist_sha256':result['netlist_sha256'],'source_artifacts_sha256':source_hashes,
              'firmware_unchanged':True,'physical_test':False,'file_sha256':artifacts}
    (HERE/'evidence_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'ngspice_circuit_count':result['ngspice_circuit_count'],'netlist_sha256':result['netlist_sha256'],'checks':result['checks']},indent=2))
if __name__=='__main__':main()
