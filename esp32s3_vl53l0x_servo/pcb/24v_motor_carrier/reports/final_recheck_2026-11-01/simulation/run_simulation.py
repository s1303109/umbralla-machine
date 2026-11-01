#!/usr/bin/env python3
"""Run conditional ngspice demos from the carrier's named electrical netlist.

This independent 2026-11-01 recheck opens no serial or USB device and does not
energize hardware. Historical breadboard evidence is not a test of this PCB.
This script tests conditional circuit models, not complete module internals.
Only Python's standard library and ngspice >= 42 are required.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import html
import itertools
import json
import math
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
BOARD = HERE.parents[2]
RAW = HERE / 'raw'
DECKS = HERE / 'circuits'
CHARTS = HERE / 'charts'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rvalue(value):
    text = value.strip().lower().replace('ohm', '').replace('Ω', '')
    factor = 1
    if text.endswith('k'):
        factor = 1000
        text = text[:-1]
    return float(text) * factor


def actual_netlist(path):
    tree = ET.parse(path)
    refs = {c.attrib['ref']: c.findtext('value') for c in tree.findall('./components/comp')}
    endpoints = {}
    for net in tree.findall('./nets/net'):
        for node in net.findall('node'):
            endpoints[(node.attrib['ref'], node.attrib['pin'])] = net.attrib['name'].lstrip('/')
    expected = {
        ('R1','1'):'GPIO2_K2_DRIVE', ('R1','2'):'Q2_BASE',
        ('R2','1'):'Q2_BASE', ('R2','2'):'GND',
        ('R3','1'):'+5V_IN', ('R3','2'):'K2_IN_L',
        ('R4','1'):'HC_ECHO_5V', ('R4','2'):'HC_ECHO_DIV',
        ('R5','1'):'HC_ECHO_DIV', ('R5','2'):'GND',
        ('Q2','E'):'GND', ('Q2','B'):'Q2_BASE', ('Q2','C'):'K2_IN_L',
        ('D1','A'):'GND', ('D1','K'):'MOTOR_SW24',
        ('JP2','1'):'3V3', ('JP2','2'):'TOF1_VIN', ('JP2','3'):'+5V_ESP',
        ('JP3','1'):'3V3', ('JP3','2'):'TOF2_VIN', ('JP3','3'):'+5V_ESP',
        ('J10','1'):'3V3', ('J10','2'):'DHT11_DAT', ('J10','3'):'GND',
        ('J11','1'):'WATER_ADC', ('J11','2'):'3V3', ('J11','3'):'GND',
        ('A1','J2.4'):'WATER_ADC', ('A1','J2.6'):'DHT11_DAT',
        ('J12','1'):'3V3', ('J12','2'):'GND',
        ('J12','3'):'TOF1_SCL', ('J12','4'):'TOF1_SDA', ('J12','6'):'HC_TRIG',
    }
    assert len(expected) == 34, 'R3 must have 34 named terminal checks'
    assert endpoints.get(('J12','5'), '').startswith('unconnected-'), 'J12 INT must remain NC'
    for key, net in expected.items():
        assert endpoints.get(key) == net, (key, endpoints.get(key), net)
    values = {ref:rvalue(refs[ref]) for ref in ['R1','R2','R3','R4','R5']}
    assert values['R1'] == 1500 and values['R2'] == 47000 and values['R3'] == 4700
    assert values['R4'] == 10000 and values['R5'] == 15000, values
    return values, expected


def run(ngspice, name, body, analysis, vectors, axis):
    destination = RAW / (name + '.dat')
    destination.unlink(missing_ok=True)
    deck = DECKS / (name + '.cir')
    native_plots = {
        'echo_pulse_candidate':['v(echo)','v(gpio)'],
        'q2_pulse':['v(gpio)','v(collector)'],
        'motor_flyback':['i(Lmotor)','@d1[id]'],
        'dht_r45000_c500':['v(bus)'],
        'water_r100':['v(adc)'],
        'i2c_r4700_c100':['v(bus)'],
        'reset_floating_bf60':['v(rail)','v(gpio)','v(col)'],
    }
    native = ''
    if name in native_plots:
        native = ('\nset hcopydevtype=svg\nset color0=white\nset color1=black\nhardcopy '
                  + str(CHARTS / ('ngspice_' + name + '.svg')) + ' '
                  + ' '.join(native_plots[name]))
    deck.write_text(name + '\n' + body + '\n.control\n'
        'set noaskquit\nset wr_singlescale\nset wr_vecnames\n'
        + analysis + native + '\nwrdata ' + str(destination) + ' ' + ' '.join(vectors)
        + '\nquit\n.endc\n.end\n')
    env = os.environ.copy()
    runtime = Path(ngspice).resolve().parents[1] / 'lib/x86_64-linux-gnu'
    if runtime.is_dir():
        env['LD_LIBRARY_PATH'] = str(runtime) + ':' + env.get('LD_LIBRARY_PATH','')
    process = subprocess.run([ngspice, '-b', str(deck)], cwd=HERE, env=env,
                             text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=90)
    (RAW / (name + '.log')).write_text(process.stdout)
    assert process.returncode == 0 and destination.exists(), (name, process.stdout)
    lines = destination.read_text().splitlines()
    rows = [[float(x) for x in line.split()] for line in lines[1:] if line.strip()]
    assert rows and all(len(row) == len(vectors) + 1 for row in rows), name
    with (RAW / (name + '.csv')).open('w') as handle:
        writer = csv.writer(handle)
        writer.writerow([axis] + vectors)
        writer.writerows(rows)
    return rows


def nearest(rows, x):
    return min(rows, key=lambda row:abs(row[0]-x))


def sample(rows, maximum=1100):
    step = max(1, math.ceil(len(rows)/maximum))
    return rows[::step] + ([rows[-1]] if len(rows) > 1 else [])


def svg(name, title, series, xlabel, ylabel, hlines=(), xfactor=1, xmin=None, xmax=None):
    """Small standalone SVG plot; text and data remain portable and editable."""
    width, height = 1000, 530
    left, top, right, bottom = 90, 70, 35, 95
    points = [(row[0]*xfactor, row[index]) for _,rows,index,_ in series for row in rows]
    xlo = min(x for x,y in points) if xmin is None else xmin
    xhi = max(x for x,y in points) if xmax is None else xmax
    ys = [y for x,y in points if xlo <= x <= xhi] + [v for _,v,_ in hlines]
    ylo, yhi = min(ys), max(ys)
    span = max(1e-9, yhi-ylo)
    ylo -= span*.09
    yhi += span*.12
    def xy(x,y):
        return (left+(x-xlo)/(xhi-xlo)*(width-left-right),
                height-bottom-(y-ylo)/(yhi-ylo)*(height-top-bottom))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        '<g font-family="Arial,sans-serif" fill="#203847">',
        f'<text x="{left}" y="32" font-size="21">{html.escape(title)}</text>']
    for i in range(6):
        x = xlo+(xhi-xlo)*i/5
        px,py = xy(x,ylo)
        parts += [f'<line x1="{px:.2f}" x2="{px:.2f}" y1="{top}" y2="{height-bottom}" stroke="#e1e8ec"/>',
                  f'<text x="{px:.2f}" y="{height-bottom+24}" text-anchor="middle" font-size="13">{x:.3g}</text>']
        y = ylo+(yhi-ylo)*i/5
        px,py = xy(xlo,y)
        parts += [f'<line x1="{left}" x2="{width-right}" y1="{py:.2f}" y2="{py:.2f}" stroke="#e1e8ec"/>',
                  f'<text x="{left-10}" y="{py+5:.2f}" text-anchor="end" font-size="13">{y:.4g}</text>']
    for label,value,color in hlines:
        p1,p2 = xy(xlo,value),xy(xhi,value)
        parts += [f'<path d="M{p1[0]:.2f},{p1[1]:.2f} L{p2[0]:.2f},{p2[1]:.2f}" stroke="{color}" stroke-dasharray="7 5" fill="none"/>',
                  f'<text x="{width-right-4}" y="{p2[1]-5:.2f}" text-anchor="end" font-size="12" fill="{color}">{html.escape(label)}</text>']
    for label,rows,index,color in series:
        path = ' '.join(f'{xy(row[0]*xfactor,row[index])[0]:.2f},{xy(row[0]*xfactor,row[index])[1]:.2f}'
                        for row in sample(rows) if xlo <= row[0]*xfactor <= xhi)
        parts += [f'<polyline points="{path}" stroke="{color}" stroke-width="2.4" fill="none"/>']
    parts += [f'<text x="{(left+width-right)/2}" y="{height-36}" text-anchor="middle" font-size="15">{html.escape(xlabel)}</text>',
              f'<text x="22" y="{height/2}" transform="rotate(-90 22 {height/2})" text-anchor="middle" font-size="15">{html.escape(ylabel)}</text>']
    for i,(label,rows,index,color) in enumerate(series):
        xpos=left+(i%3)*290
        ypos=height-12+(i//3)*18
        parts += [f'<line x1="{xpos}" x2="{xpos+23}" y1="{ypos-4}" y2="{ypos-4}" stroke="{color}" stroke-width="3"/>',
                  f'<text x="{xpos+30}" y="{ypos}" font-size="12">{html.escape(label)}</text>']
    parts.append('</g></svg>')
    (CHARTS / (name + '.svg')).write_text('\n'.join(parts))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ngspice', default=os.environ.get('NGSPICE_BIN') or shutil.which('ngspice') or '/tmp/pcb-ngspice-runtime/extracted/usr/bin/ngspice')
    native_export = HERE.parent/'manufacturing/normal'
    parser.add_argument('--netlist', type=Path,
                        default=native_export/'reports/netlist.xml')
    args = parser.parse_args()
    for directory in [RAW,DECKS,CHARTS]:
        directory.mkdir(parents=True,exist_ok=True)
    assert args.netlist.is_file(), f'Final native R3 netlist missing: {args.netlist}'
    audit_path = native_export/'reports/release_audit.json'
    audit = json.loads(audit_path.read_text())
    assert audit['status'] == 'passed_for_bare_pcb_prototype_only', audit['status']
    assert sha(args.netlist) == sha(native_export/'reports/netlist.xml'), 'Use the final native R3 netlist'
    for name in ['esp32s3_24v_carrier.kicad_pcb','esp32s3_24v_carrier.kicad_sch']:
        assert sha(BOARD/name) == audit['input_sha256'][name], f'Native export differs from current {name}'
    source_hashes = {name:sha(BOARD/name) for name in [
        'esp32s3_24v_carrier.kicad_pcb','esp32s3_24v_carrier.kicad_sch',
        'esp32s3_24v_carrier.kicad_pro','design_contract.json']}
    baseline_path=HERE.parent/'baseline.json'
    baseline=json.loads(baseline_path.read_text())
    project=BOARD.parents[1]
    for name,evidence in baseline['files'].items():
        assert sha(project/name)==evidence['sha256'],f'Frozen input changed: {name}'
    frozen_netlist=BOARD/'fabrication/prototype_r3_2026-10-31_final/reports/netlist.xml'
    frozen_values,frozen_endpoints=actual_netlist(frozen_netlist)
    values, endpoints = actual_netlist(args.netlist)
    assert values==frozen_values and endpoints==frozen_endpoints
    supply_pins={
        ('J1','1'):'+5V_IN',('J1','2'):'GND',('J1','3'):'+24V',
        ('JP1','1'):'+5V_IN',('JP1','2'):'+5V_ESP',
        ('A1','J1.21'):'+5V_ESP',('A1','J1.22'):'GND',
        ('A1','J1.1'):'3V3',('A1','J1.2'):'3V3',
        ('A1','J2.5'):'GPIO2_K2_DRIVE',('A1','J1.6'):'HC_ECHO_DIV',
        ('J7','1'):'+5V_ESP',('J7','2'):'GND',('J7','3'):'K2_IN_L',
        ('J8','1'):'+24V',('J8','2'):'MOTOR_SW24',
        ('J9','1'):'MOTOR_SW24',('J9','2'):'GND',
        ('J5','1'):'+5V_ESP',('J5','2'):'HC_TRIG',('J5','3'):'HC_ECHO_5V',('J5','4'):'GND',
        ('J6','1'):'+5V_IN',('J6','2'):'GND',('J6','3'):'K1_IN_H',
        ('J3','1'):'TOF1_VIN',('J3','2'):'GND',('J3','3'):'TOF1_SCL',('J3','4'):'TOF1_SDA',
        ('J4','1'):'TOF2_VIN',('J4','2'):'GND',('J4','3'):'TOF2_SCL',('J4','4'):'TOF2_SDA',
    }
    all_pin_nets={(node.attrib['ref'],node.attrib['pin']):net.attrib['name'].lstrip('/')
        for net in ET.parse(args.netlist).findall('./nets/net') for node in net.findall('node')}
    for key,net in supply_pins.items():
        assert all_pin_nets.get(key)==net,(key,all_pin_nets.get(key),net)
    def normalized(path):
        root=ET.parse(path)
        return {'components':sorted((x.attrib['ref'],x.findtext('value'),x.findtext('footprint'))
                     for x in root.findall('./components/comp')),
                'nets':sorted((x.attrib['name'],tuple(sorted((n.attrib['ref'],n.attrib['pin'])
                     for n in x.findall('node')))) for x in root.findall('./nets/net'))}
    assert normalized(args.netlist)==normalized(frozen_netlist),'Fresh and frozen netlist differ electrically'
    portable_lib = Path(args.ngspice).resolve().parents[1]/'lib/x86_64-linux-gnu'
    env = os.environ.copy()
    if portable_lib.is_dir():env['LD_LIBRARY_PATH'] = str(portable_lib) + ':' + env.get('LD_LIBRARY_PATH','')
    version = subprocess.run([args.ngspice,'--version'],env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True).stdout
    (RAW/'ngspice_version.txt').write_text(version)
    results = {'status':'CONDITIONAL_SOFTWARE_DEMO_COMPLETE', 'actual_hardware_power_test':False,
        'netlist':str(args.netlist.relative_to(BOARD)) if args.netlist.is_relative_to(BOARD) else str(args.netlist),
        'netlist_sha256':sha(args.netlist), 'actual_netlist_resistance_ohms':values,
        'source_artifacts_sha256':source_hashes,
        'netlist_endpoint_checks':len(endpoints), 'ngspice_version':version,
        'additional_supply_motor_sensor_named_checks':len(supply_pins),
        'additional_named_pin_evidence':{f'{ref}.{pin}':net for (ref,pin),net in supply_pins.items()},
        'physical_usb_or_serial_device_accessed':False,
        'scope':'R3 conditional ngspice models only; not complete MCU/module firmware or hardware certification',
        'hardware_test_false_scope':'No USB, serial or physical hardware action in this independent recheck. Historical breadboard tests are separate evidence and do not test the fabricated R3 PCB.',
        'session_actual_breadboard_tests':False,
        'historical_hardware_evidence':'../../expansion_r3_2026-10-31/hardware_test.md',
        'historical_integrated_runtime_evidence':'../../expansion_r3_2026-10-31/integrated_runtime_result.json',
        'physical_new_pcb_fabricated_or_powered':False,
        'native_export_audit_sha256':sha(audit_path),
        'native_export_cad_source_match':True,
        'ngspice_binary_sha256':sha(args.ngspice),
        'baseline_sha256':sha(baseline_path),
        'frozen_baseline_files_verified':len(baseline['files']),
        'frozen_original_netlist_sha256':sha(frozen_netlist),
        'fresh_frozen_netlist_normalized_electrical_match':True,
        'fresh_normalized_component_count':len(normalized(args.netlist)['components']),
        'fresh_normalized_net_count':len(normalized(args.netlist)['nets']),
        'r3_external_interfaces':{
            'J10':'3V3 / DHT11_DAT GPIO42 / GND',
            'J11':'WATER_ADC GPIO1 ADC1_CH0 / 3V3 / GND',
            'J12':'3V3 / GND / TOF1_SCL GPIO9 / TOF1_SDA GPIO8 / INT NC / HC_TRIG GPIO5',
            'J12_INT_pad5_intentionally_unconnected':True,
            'HC_and_ToF3':'GPIO5 shared; retain HC now. ToF3 requires HC removal and future firmware; not simultaneously populated.',
            'scope':'Named terminals plus explicitly ideal passive/ADC transfer examples added below. No DHT11 internals, silicon ADC calibration/model, water electrode model, ToF device internals or communication is simulated.'}}
    contract=json.loads((BOARD/'design_contract.json').read_text())
    for ref in ['JP2','JP3']:
        assert 'SHUNT 1-2' in contract['components'][ref]['assembly_default'],ref
    results['tof_assembly_context']={
        'user_confirmation':'Both external ToF module VIN supplies are 3.3V, confirmed 2026-10-31',
        'ToF1_VIN_v':3.3, 'ToF2_VIN_v':3.3,
        'JP2_assembly':'Fit shunt between pins 1 and 2',
        'JP3_assembly':'Fit shunt between pins 1 and 2',
        'contract_assembly_defaults':{ref:contract['components'][ref]['assembly_default'] for ref in ['JP2','JP3']},
        'evidence_scope':'User-confirmed assembly context plus named netlist terminal checks. Separate hypothetical I2C passive-RC cases do not validate actual module pull-ups. No ToF device internals, XSHUT voltage, actual GPIO waveform or physical hardware validation is claimed.'}
    model_sources=[project/'main/expansion_sensors.c',project/'main/expansion_sensors.h',
        project/'main/dht11_decode.c',project/'main/main.c',
        project/'components/vl53l0x_idf/include/vl53l0x_def.h']
    results['firmware_model_reference_sha256']={str(p.relative_to(project)):sha(p) for p in model_sources}

    # Real circuit DC sweeps for all resistor tolerance corners, not just formulas.
    corners=[]
    echo_rows={}
    for bottom in [20000,15000]:
        for top_factor,bottom_factor in itertools.product([.95,1,1.05], repeat=2):
            tag=f'echo_{bottom}_{top_factor:.2f}_{bottom_factor:.2f}'.replace('.','p')
            rows=run(args.ngspice,tag,
                f'VECHO echo 0 0\nR4 echo gpio {10000*top_factor}\nR5 gpio 0 {bottom*bottom_factor}',
                'dc VECHO 0 5.5 0.01', ['v(gpio)'], 'echo_high_v')
            echo_rows[(bottom,top_factor,bottom_factor)]=rows
            for input_v in [4.75,5,5.25]:
                measured=nearest(rows,input_v)[1]
                exact=input_v*bottom*bottom_factor/(10000*top_factor+bottom*bottom_factor)
                assert abs(measured-exact)<1e-6,(tag,input_v,measured,exact)
                corners.append({'R4_ohm':10000*top_factor,'R5_ohm':bottom*bottom_factor,
                    'nominal_R5_ohm':bottom,'input_high_v':input_v,'gpio_high_v':measured})
    (RAW/'echo_tolerance_corners.json').write_text(json.dumps(corners,indent=2)+'\n')
    legacy=[r['gpio_high_v'] for r in corners if r['nominal_R5_ohm']==20000]
    candidate=[r['gpio_high_v'] for r in corners if r['nominal_R5_ohm']==15000]
    results['echo']={'old_R4_10k_R5_20k_range_v':[min(legacy),max(legacy)],
        'candidate_R4_10k_R5_15k_range_v':[min(candidate),max(candidate)],
        'assumed_echo_high_range_v':[4.75,5.25], 'resistor_tolerance_fraction':.05,
        'assumed_3v3_domain_range_v':[3.2,3.4],
        'worst_VIH_min_for_that_domain_v':.75*3.4,
        'smallest_VDD_plus_0p3_for_that_domain_v':3.2+.3,
        'candidate_DC_logic_high_margin_v':min(candidate)-.75*3.4,
        'candidate_DC_input_ceiling_margin_v':3.2+.3-max(candidate),
        'minimum_required_echo_high_for_VIH_at_3p4V_v':.75*3.4*(10500+14250)/14250,
        'old_value_exceeds_3p6_at_5p25_corner':max(legacy)>3.6,
        'candidate_passes_stated_DC_domain_assumptions':min(candidate)>.75*3.4 and max(candidate)<3.2+.3,
        'limits':'Steady-state only. Does not validate HC-SR04 clone VOH at load, regulator tolerance, power-off injection, cable EMI or overshoot.'}
    assert results['echo']['old_value_exceeds_3p6_at_5p25_corner']
    assert results['echo']['candidate_passes_stated_DC_domain_assumptions']
    svg('01_echo_dc','ECHO divider: high-voltage corner (R4 -5%, R5 +5%)',[
        ('old R5 20k',echo_rows[(20000,.95,1.05)],1,'#c04a35'),
        ('candidate R5 15k',echo_rows[(15000,.95,1.05)],1,'#087f8c')],
        'HC-SR04 ECHO voltage (V)','GPIO6 voltage (V)',hlines=[('3.6 V at VDD=3.3 V',3.6,'#a02f37')])
    pulse=run(args.ngspice,'echo_pulse_candidate',
        'VECHO echo 0 PULSE(0 5 1m 20n 20n 2m 5m)\nR4 echo gpio 10k\nR5 gpio 0 15k\nCnode gpio 0 30p',
        'tran 1u 6m', ['v(echo)','v(gpio)'], 'time_s')
    assert abs(nearest(pulse,.002)[2]-3)<1e-5
    results['echo']['pulse_assumed_total_node_capacitance_pf']=30
    svg('02_echo_pulse','ECHO pulse: candidate 10k/15k, assumed 30 pF node',[
        ('ECHO',pulse,1,'#6c7a89'),('GPIO6',pulse,2,'#087f8c')],
        'Time (ms)','Voltage (V)',xfactor=1000)

    # Deliberately generic model. BF is swept; these are not vendor S9014 models.
    npn='.model QGEN NPN(IS=1e-14 BF={bf} VAF=80 IKF=0.05 ISE=1e-13 NE=1.5 BR=3 CJE=10p CJC=4p TF=0.6n TR=80n)'
    q2_cases=[]
    q2_nominal=None
    for gain in [60,200,600]:
        for load in [500,1000,5000,1e12]:
            body=(f'V5 v5 0 5\nVGPIO gpio 0 0\nR1 gpio base 1500\nR2 base 0 47000\n'
                f'R3 v5 collector 4700\nRmodule v5 collector {load}\n'
                'Vcs collector c 0\nQ2 c base 0 QGEN\n'+npn.format(bf=gain))
            rows=run(args.ngspice,f'q2_gain{gain}_load{int(load)}',body,
                'dc VGPIO 0 3.3 0.01', ['v(base)','v(collector)','i(Vcs)'], 'gpio2_drive_v')
            for drive in [0,2.64,3.3]:
                row=nearest(rows,drive)
                ib=(drive-row[1])/1500-row[1]/47000
                q2_cases.append({'BF_assumed':gain,'module_equivalent_input_ohm':load,
                    'drive_v':drive,'base_v':row[1],'collector_v':row[2],
                    'collector_a':row[3],'calculated_base_a':ib,
                    'calculated_R1_gpio_source_a':(drive-row[1])/1500})
                if drive==0:assert row[2]>4.99
                if drive==2.64 and load>=500:assert row[2]<.3
            if gain==60 and load==500:q2_nominal=rows
    (RAW/'q2_model_sweep.json').write_text(json.dumps(q2_cases,indent=2)+'\n')
    on_cases=[r for r in q2_cases if r['drive_v']==2.64]
    results['q2']={'generic_model_BF_sweep':[60,200,600],
        'module_equivalent_resistance_ohm':[500,1000,5000,1e12],
        'maximum_modelled_ON_collector_v_at_2p64V':max(r['collector_v'] for r in on_cases),
        'maximum_modelled_ON_collector_mA_at_2p64V':max(r['collector_a'] for r in on_cases)*1000,
        'minimum_modelled_base_mA_at_2p64V':min(r['calculated_base_a'] for r in on_cases)*1000,
        'contract_intended_total_collector_current_mA':10,
        '500ohm_input_is_a_stress_case_above_contract_target':True,
        'limits':'Generic transistor parameters and resistive input envelopes. Not a guaranteed S9014 C331 device, nor a measured HW-307 input current/threshold. Rmodule is a module INPUT equivalent, not its relay coil.'}
    svg('03_q2_dc','Q2 input interface: generic BF=60, 500 ohm module-input envelope',[
        ('K2 IN voltage',q2_nominal,2,'#087f8c'),('Base voltage',q2_nominal,1,'#db8c24')],
        'GPIO2 drive voltage (V)','Voltage (V)')
    q2pulse=run(args.ngspice,'q2_pulse',
        'V5 v5 0 5\nVGPIO gpio 0 PULSE(0 3.3 1m 100n 100n 3m 8m)\n'
        'R1 gpio base 1.5k\nR2 base 0 47k\nR3 v5 collector 4.7k\nRmodule v5 collector 1k\n'
        'Vcs collector c 0\nQ2 c base 0 QGEN\n'+npn.format(bf=60),
        'tran 1u 8m',['v(gpio)','v(collector)','i(Vcs)'],'time_s')
    assert nearest(q2pulse,.002)[2]<.3 and nearest(q2pulse,.006)[2]>4.99
    svg('04_q2_pulse','GPIO2 HIGH pulls the K2 module input LOW (conditional model)',[
        ('GPIO2',q2pulse,1,'#db8c24'),('K2 IN',q2pulse,2,'#087f8c')],
        'Time (ms)','Voltage (V)',xfactor=1000)

    # Independent rails expose power-sequence concerns rather than hiding them.
    sequence=[]
    for external_v,esp_v in [(5,5),(0,5),(5,0)]:
        for load in [500,1000,5000]:
            rows=run(args.ngspice,f'power_sequence_{external_v}_{esp_v}_{load}',
                f'VIN ext 0 {external_v}\nVESP esp 0 {esp_v}\nR3 ext col 4.7k\nRmodule esp col {load}\nRbase base 0 47k\nQ2 col base 0 QGEN\n'+npn.format(bf=60),
                'op',['v(col)'],'point')
            sequence.append({'external_5V_IN_v':external_v,'K2_5V_ESP_v':esp_v,
                'module_equivalent_input_ohm':load,'Q2_off_K2_IN_v':rows[0][1]})
    results['power_sequence']={'cases':sequence,
        'unpowered_rail_assumption':'Inactive rail is modeled as an ideal 0V sink. A physically disconnected rail may float or be loaded by other modules; these are bounding examples, not a verified off-rail voltage.',
        'assessment':'R3 is referenced to +5V_IN while K2 input source is +5V_ESP. With JP1 open and one supply absent, IN need not be HIGH; inactive or unpowered module behavior is unresolved. Do not claim boot/power-sequence OFF from normal dual-5V results.'}

    # High-side relay contacts: +24V -> COM/NO -> MOTOR_SW24, A=GND,K=SW.
    # 8 ohm comes from 24V/3A listing; L=5mH is an illustrative unknown.
    motor=run(args.ngspice,'motor_flyback',
        'V24 supply 0 24\nVC control 0 PULSE(0 1 1m 10n 10n 19m 100m)\n'
        'Srelay supply mot control 0 CONTACT\n.model CONTACT SW(Ron=0.01 Roff=1e12 Vt=0.5 Vh=0.05)\n'
        'Rmotor mot winding 8\nLmotor winding 0 5m\nD1 0 mot DGEN\n'
        '.model DGEN D(IS=10n N=1.7 RS=0.04 CJO=40p TT=2u BV=1000 IBV=10u)\n'
        'Cwire mot 0 100p\n.options reltol=1e-5',
        'save all @d1[id]\ntran 1u 25m',['v(mot)','i(Lmotor)','@d1[id]','i(V24)'],'time_s')
    before=nearest(motor,.0199)
    after=nearest(motor,.020002)
    assert 2.95<before[2]<3.01,before
    assert -1.5<min(row[1] for row in motor)<-.4
    assert after[3]>before[2]*.8,(before,after)
    assert abs(nearest(motor,.024)[2])<.001
    diode_energy=sum((max(0,-motor[i][1])*max(0,motor[i][3])+
                      max(0,-motor[i-1][1])*max(0,motor[i-1][3]))*.5*(motor[i][0]-motor[i-1][0])
                     for i in range(1,len(motor)))
    results['motor_flyback']={'ideal_supply_v':24,'source_current_limit_in_this_model':None,
        'assumed_motor_winding_ohm':8,'assumed_motor_inductance_mH':5,
        'back_emf_in_this_stall_example_v':0,'winding_current_before_open_A':before[2],
        'initial_inductive_energy_mJ':.5*.005*before[2]**2*1000,
        'minimum_motor_switch_node_v':min(row[1] for row in motor),
        'maximum_freewheel_diode_current_after_open_A':max(row[3] for row in motor if .02<=row[0]<=.024),
        'ideal_turn_on_displacement_current_peak_A_not_a_device_rating':max(row[3] for row in motor if row[0]<.002),
        'model_diode_energy_mJ':diode_energy*1000,
        'remaining_current_at_24ms_A':nearest(motor,.024)[2],
        'limits':'Generic diode is not a Goodwork-qualified SPICE model. Illustrative L and back-EMF, ideal 24V source and ideal contact without bounce/arcing/cable parasitics. Instantaneous ideal contact turn-on plus capacitance generates numerical displacement-current spikes; reported freewheel peak is restricted to the turn-off window. No diode temperature, recovery guarantee, EMI or mechanical-start validation.'}
    svg('05_motor_terminal','High-side relay opens at 20 ms; D1 clamps negative motor node',[
        ('MOTOR_SW24 voltage',motor,1,'#087f8c')],
        'Time (ms)','Voltage (V)',xfactor=1000,xmin=19,xmax=24)
    svg('06_motor_current','Freewheel current after relay contact opens (illustrative 8 ohm / 5 mH)',[
        ('Motor winding current',motor,2,'#087f8c'),('D1 current',motor,3,'#db8c24')],
        'Time (ms)','Current (A)',xfactor=1000,xmin=19,xmax=24)

    # Ideal current-limit demonstration is explicitly NOT a D-50B controller model.
    loads=[]
    for load in [8,12,24,36.9230769,48,171.4285714]:
        rows=run(args.ngspice,f'ideal_current_limit_{load:.2f}'.replace('.','p'),
            f'Blimit 0 rail I=(24-v(rail))/sqrt(0.0025+(24-v(rail))^2)\nRload rail 0 {load}\n.nodeset V(rail)=23.95\n.options reltol=1e-8 vntol=1e-10 abstol=1e-12 itl1=500',
            'op',['v(rail)'],'point')
        volts=rows[0][1]
        load_amps=volts/load
        source_amps=(24-volts)/math.sqrt(.0025+(24-volts)**2)
        assert abs(load_amps-source_amps)<1e-5,(load,volts,load_amps,source_amps)
        assert 0<=load_amps<=1.00001,(load,load_amps)
        loads.append({'load_ohm':load,'load_v':volts,'load_A':load_amps,
                      'independent_KCL_residual_A':load_amps-source_amps})
    assert abs(loads[0]['load_v']-8)<1e-4
    results['supply_demo']={'ideal_voltage_v':24,'ideal_current_limit_A':1,
        'loads':loads,'assessment':'A hypothetical 1A-limited source supplies only ~8V to an 8-ohm stalled winding. Real D-50B may limit, hiccup, shut down, or transiently supply a different current. Its actual startup/overload waveform is NOT modeled.'}
    from extra_cases import extra_cases
    extra_cases(args.ngspice,results,run,svg,npn,HERE)
    for name, expected_hash in source_hashes.items():
        assert sha(BOARD/name) == expected_hash, f'Source changed during simulation: {name}'
    for name,evidence in baseline['files'].items():
        assert sha(project/name)==evidence['sha256'],f'Frozen input changed during simulation: {name}'
    for name,expected_hash in results['firmware_model_reference_sha256'].items():
        assert sha(project/name)==expected_hash,f'Model reference changed during simulation: {name}'
    results['checks']={'actual_netlist_named_connections':True,
        'r3_all_34_named_terminal_checks':True,
        'additional_33_supply_motor_sensor_terminal_checks':True,
        'r3_J12_pad5_intentionally_NC':True,
        'source_artifacts_unchanged_during_simulation':True,
        'ngspice_echo_DC_matches_independent_resistor_formula':True,
        'echo_legacy_unsafe_corner_exposed':True,
        'echo_15k_candidate_passes_stated_DC_bounds':True,
        'generic_Q2_ON_OFF_and_BF_envelope':True,
        'generic_flyback_current_and_decay':True,
        'ideal_1A_supply_insufficient_for_8ohm_stall_example':True,
        'baseline_and_fresh_netlists_electrically_identical':True,
        'reset_float_and_weak_bias_negative_corners_preserved':True,
        'DHT_passive_RC_and_decoder_timing_negative_corners_preserved':True,
        'water_GPIO_electrical_range_and_ideal_ADC_clipping_separated':True,
        'I2C_RC_against_independent_formula_and_300ns_limit':True}
    (HERE/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
    from reporting import write_report
    write_report(results,HERE)
    if shutil.which('rsvg-convert'):
        for chart in CHARTS.glob('[0-9][0-9]_*.svg'):
            subprocess.run(['rsvg-convert','-o',str(chart.with_suffix('.png')),str(chart)],check=True)
    assets={str(p.relative_to(HERE)):sha(p) for p in sorted(HERE.rglob('*'))
            if p.is_file() and p.name!='evidence_manifest.json' and '__pycache__' not in p.parts}
    (HERE/'evidence_manifest.json').write_text(json.dumps({'source_netlist_sha256':results['netlist_sha256'],
        'source_artifacts_sha256':results['source_artifacts_sha256'],'file_sha256':assets},indent=2)+'\n')
    print(json.dumps({'status':results['status'],'netlist':results['netlist'],
        'resistance_ohms':values,'echo':results['echo'], 'checks':results['checks']},ensure_ascii=False,indent=2))



if __name__ == '__main__':
    main()
