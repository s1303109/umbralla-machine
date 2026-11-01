#!/usr/bin/env python3
"""Run conditional ngspice demos from the carrier's named electrical netlist.

This script opens no serial device. Separate real breadboard tests in this
session are documented in ../hardware_test.md; the physical PCB is not built.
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
    deck = DECKS / (name + '.cir')
    native_plots = {
        'echo_pulse_candidate':['v(echo)','v(gpio)'],
        'q2_pulse':['v(gpio)','v(collector)'],
        'motor_flyback':['i(Lmotor)','@d1[id]'],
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
    native_export = BOARD/'fabrication/prototype_r3_2026-10-31_final'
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
        'esp32s3_24v_carrier.kicad_pcb','esp32s3_24v_carrier.kicad_sch','design_contract.json']}
    values, endpoints = actual_netlist(args.netlist)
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
        'physical_usb_or_serial_device_accessed':False,
        'scope':'R3 conditional ngspice models only; not complete MCU/module firmware or hardware certification',
        'hardware_test_false_scope':'This simulation script only. Other tools in this session performed real breadboard tests; see ../hardware_test.md.',
        'session_actual_breadboard_tests':True,
        'session_hardware_evidence':'../hardware_test.md',
        'session_integrated_runtime_evidence':'../integrated_runtime_result.json',
        'physical_new_pcb_fabricated_or_powered':False,
        'native_export_audit_sha256':sha(audit_path),
        'native_export_cad_source_match':True,
        'r3_external_interfaces':{
            'J10':'3V3 / DHT11_DAT GPIO42 / GND',
            'J11':'WATER_ADC GPIO1 ADC1_CH0 / 3V3 / GND',
            'J12':'3V3 / GND / TOF1_SCL GPIO9 / TOF1_SDA GPIO8 / INT NC / HC_TRIG GPIO5',
            'J12_INT_pad5_intentionally_unconnected':True,
            'HC_and_ToF3':'GPIO5 shared; retain HC now. ToF3 requires HC removal and future firmware; not simultaneously populated.',
            'scope':'Named terminals only. No DHT11 internals, ADC transfer/calibration/input model, water electrode model, ToF3 model or third-ToF communication is simulated.'}}
    contract=json.loads((BOARD/'design_contract.json').read_text())
    for ref in ['JP2','JP3']:
        assert 'SHUNT 1-2' in contract['components'][ref]['assembly_default'],ref
    results['tof_assembly_context']={
        'user_confirmation':'Both external ToF module VIN supplies are 3.3V, confirmed 2026-10-31',
        'ToF1_VIN_v':3.3, 'ToF2_VIN_v':3.3,
        'JP2_assembly':'Fit shunt between pins 1 and 2',
        'JP3_assembly':'Fit shunt between pins 1 and 2',
        'contract_assembly_defaults':{ref:contract['components'][ref]['assembly_default'] for ref in ['JP2','JP3']},
        'evidence_scope':'User-confirmed assembly context plus named netlist terminal checks only. No internal ToF circuit, I2C pull-up, XSHUT voltage, GPIO waveform or actual hardware validation is claimed.'}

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
    for name, expected_hash in source_hashes.items():
        assert sha(BOARD/name) == expected_hash, f'Source changed during simulation: {name}'
    results['checks']={'actual_netlist_named_connections':True,
        'r3_all_34_named_terminal_checks':True,
        'r3_J12_pad5_intentionally_NC':True,
        'source_artifacts_unchanged_during_simulation':True,
        'ngspice_echo_DC_matches_independent_resistor_formula':True,
        'echo_legacy_unsafe_corner_exposed':True,
        'echo_15k_candidate_passes_stated_DC_bounds':True,
        'generic_Q2_ON_OFF_and_BF_envelope':True,
        'generic_flyback_current_and_decay':True,
        'ideal_1A_supply_insufficient_for_8ohm_stall_example':True}
    (HERE/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
    write_report(results)
    if shutil.which('rsvg-convert'):
        for chart in CHARTS.glob('[0-9][0-9]_*.svg'):
            subprocess.run(['rsvg-convert','-o',str(chart.with_suffix('.png')),str(chart)],check=True)
    assets={str(p.relative_to(HERE)):sha(p) for p in sorted(HERE.rglob('*'))
            if p.is_file() and p.name!='evidence_manifest.json' and '__pycache__' not in p.parts}
    (HERE/'evidence_manifest.json').write_text(json.dumps({'source_netlist_sha256':results['netlist_sha256'],
        'source_artifacts_sha256':results['source_artifacts_sha256'],'file_sha256':assets},indent=2)+'\n')
    print(json.dumps({'status':results['status'],'netlist':results['netlist'],
        'resistance_ohms':values,'echo':results['echo'], 'checks':results['checks']},ensure_ascii=False,indent=2))


def write_report(results):
    echo=results['echo']
    content=f'''# R3 低電壓電路送電示範：ngspice 條件式模擬

本腳本已實際執行 ngspice 42；**這個模擬腳本沒有開啟 USB／序列埠，也沒有操作實體硬體。** 同一工作階段已另以實機燒錄及串列讀取完成 DHT11／水位板的麵包板測試，見 [實物測試報告](../hardware_test.md) 及 [正式韌體整合運行紀錄](../integrated_runtime_result.json)。兩者證據分開：新 R3 PCB 尚未製作／送電，這裡是電路模型的供電、開關與續流示範，不是 ESP32、感測器韌體或整套設備的完整模擬。

輸入網表：`{results['netlist']}`；SHA-256：`{results['netlist_sha256']}`。腳本先驗證 R1～R5、Q2 E/B/C、D1 A/K、JP2／JP3，以及新增 J10／J11／J12 和 A1 GPIO1／42 的 {results['netlist_endpoint_checks']} 個具名接線端點，再產生 SPICE 電路。所讀電阻值為 `{results['actual_netlist_resistance_ohms']}`。目前 PCB、原理圖及設計契約的 SHA-256 另記在 `results.json` 的 `source_artifacts_sha256`；本目錄的逐檔雜湊見 [evidence_manifest.json](evidence_manifest.json)。

新增接口：J10＝3V3／DHT11 DAT42／GND；J11＝水位 S1／3V3／GND；J12 預留 ToF3 的 3V3／GND／SCL9／SDA8／INT NC／XSHUT5。GPIO5 目前仍供 HC TRIG，**保留超聲波；第三 ToF 僅預留，兩者不能同時使用 GPIO5**。上述34項是具名端點核對，不是 DHT11、ADC、探針或第三 ToF 的內部電路模擬。

兩顆原有外接 ToF 的 VIN 均已由使用者確認為 **3.3V**；裝配時 **JP2、JP3 都裝 1–2 腳跳線帽**。這是使用者確認的裝配設定與網表端點核對，沒有宣稱模擬 ToF 內部電路，也沒有據此證明 I²C 上拉、XSHUT 或 GPIO 的實際電位及通訊已正常。

## 結果

| 檢查 | 模擬結果 | 能證明的範圍 |
|---|---|---|
| HC ECHO 舊 10k／20k 分壓 | ECHO 高電位 4.75～5.25V、兩顆電阻各 ±5% 時，GPIO6 為 {echo['old_R4_10k_R5_20k_range_v'][0]:.4f}～{echo['old_R4_10k_R5_20k_range_v'][1]:.4f}V；高角落超過 3.6V | 找出原值的直流電壓餘裕缺口 |
| 修正方案 10k／15k 分壓 | 相同條件為 {echo['candidate_R4_10k_R5_15k_range_v'][0]:.4f}～{echo['candidate_R4_10k_R5_15k_range_v'][1]:.4f}V | 若 3V3 域為 3.2～3.4V，對 VIH 的最壞裕量 {echo['candidate_DC_logic_high_margin_v']:.4f}V，對 VDD+0.3V 上界的最壞裕量 {echo['candidate_DC_input_ceiling_margin_v']:.4f}V |
| 分壓脈波 | 5V 變為約 3V，加入示範用 30pF 節點電容 | 可看 RC 邊緣；30pF 不是已量測的線材／輸入電容 |
| Q2 控制 K2 輸入 | 通用 NPN、BF=60/200/600、輸入等效負載 500Ω～5kΩ：GPIO2=2.64V 時輸出低於 {results['q2']['maximum_modelled_ON_collector_v_at_2p64V']:.4f}V | 支持這些模型條件下的反相拉低拓撲；不代表實際 S9014 或 HW-307 門檻保證 |
| 馬達斷電續流 | 理想 24V、8Ω／5mH 靜止電樞示範，斷開前 {results['motor_flyback']['winding_current_before_open_A']:.3f}A；D1 導通後端點約最低 {results['motor_flyback']['minimum_motor_switch_node_v']:.3f}V，電流衰減 | 驗證 A 接 GND、K 接 MOTOR_SW24 的方向符合此高側開關模型；無法證明實物脈衝／溫升能力 |
| 理想 24V／1A 限流示範 | 8Ω 負載約只能得到 8V／1A | 說明不能用 24V／1A 額定宣稱可供應 3A 堵轉需求；不是 D-50B 實際保護控制模型 |

R3 接 `+5V_IN`，K2 VCC 接 `+5V_ESP`。另掃描兩個 5V 網路其中一路無電、JP1 分離的條件；輸入節點不一定保持 5V。**因此一般供電下的 Q2 模擬，不能證明 USB 單獨供電、掉電或電源順序時繼電器一定不誤觸發。** 真實模組可能含 LED、光耦、上拉及保護路徑，仍待取得原理圖或量測。

這些電源角落把「無電」一路建成理想 0V 吸電流節點，表示被外部負載拉低的邊界情境；真正斷開的電源線也可能浮動，不能把表中電位當成實板實測。4.75～5.25V 及 3.2～3.4V 都是驗收／模型條件，**不是已證明現有 D-50B 在任何輕負載或交叉負載下都能維持的規格**。3V3=3.4V 時，R5=15k±5% 的 ECHO 高電位至少需 {echo['minimum_required_echo_high_for_VIH_at_3p4V_v']:.5f}V 才滿足直流 VIH。

## 圖表與原始資料

- [可離線開啟的互動圖表](demo.html)：勾選曲線、縮放時窗；也能直接開 SVG。
- [ECHO 直流角落](charts/01_echo_dc.svg)、[ECHO 脈波](charts/02_echo_pulse.svg)。
- [Q2 直流掃描](charts/03_q2_dc.svg)、[Q2 控制脈波](charts/04_q2_pulse.svg)。
- [馬達端點電壓](charts/05_motor_terminal.svg)、[馬達／D1 續流](charts/06_motor_current.svg)。
- ngspice 原生科學繪圖輸出：[ECHO](charts/ngspice_echo_pulse_candidate.svg)、[Q2](charts/ngspice_q2_pulse.svg)、[馬達續流](charts/ngspice_motor_flyback.svg)。上述整理版 SVG 與互動圖使用相同數值資料。
- [結果 JSON](results.json)、`raw/*.csv`、`raw/*.dat`、`raw/*.log`、`circuits/*.cir`。

## 模型及限制

1. Q2 的 SPICE 參數是明示的通用 NPN 情境，沒有取得可綁定「S9014 C331」實物製造商的原廠 SPICE 模型；BF 掃描也不是容差或可靠度保證。GPIO2 的 2.64V 是測試情境，不是將原廠高阻 VOH 規格套到任意負載。
2. K2 只模擬其「控制輸入」等效阻抗；**沒有把繼電器線圈電流當成 Q2 的負載**。實際 IN 電流、閾值、保護及電源順序依模組驗證。
   500Ω 的輸入包絡加 R3 電流約為 10.97mA，是高於原契約「總集電極電流 ≤10mA」的壓力情境；不能將它當作已確認模組的正常工作電流。
3. D1 用通用整流二極體情境，未取得 GW627 1N5408 可追溯的原廠模型。電感 5mH、接線電容 100pF 為示範假設；8Ω 由 24V／3A 堵轉商品值反算，不是繞組實測。
   理想接點瞬間導通與寄生電容會產生短暫的數值位移電流尖峰；續流峰值只取斷開後 20～24ms 時窗，不能拿理想模型的導通尖峰作為實物額定值。
4. 模擬不含馬達機械慣量、背電勢動態、接點電弧／彈跳、供電器閉環、焊接品質、排母接觸電阻與溫升、PCB 寄生或 EMI。無法以這些波形認定整套設備已正常運作。
5. DHT11、水位電極、ESP32 ADC、ToF（包含預留的第三片）、LCD、K1、ESP32 內部沒有足夠可追溯模型，未宣稱其內部已模擬。麵包板實測是分開保存的實物證據，不能用本圖表替代或擴大其範圍。兩顆 ToF 的 3.3V VIN 及 JP2／JP3 1–2 跳帽設定已由使用者確認；I²C 上拉、XSHUT 電位、K1 3.3V 觸發及新製 PCB 的實體接線不由本模擬證明。現有麵包板的兩顆 ToF／超聲波通訊讀值另見正式韌體整合運行紀錄。

## 重跑

安裝 ngspice 42 或較新版本，在本目錄執行：

```bash
python3 run_simulation.py --ngspice /path/to/ngspice --netlist ../../../fabrication/prototype_r3_2026-10-31_final/reports/netlist.xml
```

本次隔離執行檔是 `/tmp/pcb-ngspice-runtime/extracted/usr/bin/ngspice`，由 Ubuntu Noble 官方套件 `ngspice 42+ds-3build1` 解包，未安裝到系統。這個暫存工具不隨報告交付；所有網表、數值資料與 SVG 不依賴它即可閱讀。重跑時以 `--netlist` 明確指定最終網表，結果會記錄該檔案雜湊，避免把舊版數值當成新板證據。

## 原始資料依據

- [Espressif ESP32-S3-WROOM-1／1U 原廠資料表](https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)，本地 v1.8 表 6-3：VIH 下界 0.75VDD、輸入上界 VDD+0.3V、CIN 典型 2pF；不是 5V 容忍宣告。
- [JSCJ S9014 TO-92 V1.1 原廠資料表](https://www.jscj-elec.com/gallery/file/S9014%20TO-92%20V1.1.pdf)，僅參考電晶體類型與特性範圍，不把此廠牌綁定實物。
- [ngspice 原廠文件](https://ngspice.sourceforge.io/docs.html)：SPICE 電路、DC／transient／operating-point 分析及資料輸出。

上述參考資料與電路模型沿用專案保留的 R2 查核資料；本次 R3 重跑未新增網頁檢索，也未取得可綁定手上實物的原廠 SPICE 模型。
'''
    (HERE/'README.md').write_text(content)
    # Interactive HTML uses only embedded simulation data, no CDN or network.
    charts=[('ECHO pulse', 'Time (ms)','Voltage (V)',
             'echo_pulse_candidate',[(1,'ECHO','#6c7a89'),(2,'GPIO6','#087f8c')],1000),
            ('Q2 input switching','Time (ms)','Voltage (V)',
             'q2_pulse',[(1,'GPIO2','#db8c24'),(2,'K2 IN','#087f8c')],1000),
            ('Motor turn-off at 20 ms','Time (ms)','Current (A)',
             'motor_flyback',[(2,'Motor winding','#087f8c'),(3,'D1','#db8c24')],1000)]
    data=[]
    for title,xlabel,ylabel,filename,series,scale in charts:
        with (RAW/(filename+'.csv')).open() as f:
            rows=list(csv.reader(f))[1:]
        numeric=[[float(x) for x in row] for row in rows]
        if filename=='motor_flyback':numeric=[row for row in numeric if .019<=row[0]<=.024]
        data.append({'title':title,'xlabel':xlabel,'ylabel':ylabel,'series':series,
                     'rows':[[r[0]*scale]+r[1:] for r in sample(numeric,1800)]})
    doc='''<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>R3 PCB 條件式送電模擬</title>
<style>body{font:16px system-ui;max-width:1120px;margin:24px auto;padding:0 18px;color:#203847;background:#f1f4f6}article{background:white;border-radius:12px;padding:18px;margin:24px 0}svg{width:100%;height:auto}label{margin-right:20px}p{line-height:1.7}.notice{background:#fff3d8;padding:18px}input[type=range]{width:100%}</style>
<h1>R3 PCB 低電壓電路送電示範</h1><p class="notice">本腳本已執行 ngspice，沒有操作 USB／序列埠或硬體。同一階段另有 <a href="../hardware_test.md">DHT11／水位麵包板實測</a>；新 R3 PCB 尚未製作或送電。Q2、K2 輸入與馬達模型含明示假設，DHT11／ADC／水位電極／第三 ToF 內部未模擬，不能據此認定整套設備已正常運作。<a href="README.md">完整條件與限制</a>。</p>
<p>勾選曲線可分別觀察電壓或電流；拖曳「時間範圍」可縮短時窗。波形來自本目錄可重跑的 SPICE 網表。</p><main></main><script>
const datasets=DATA;
datasets.forEach(d=>{const art=document.createElement('article');art.innerHTML=`<h2>${d.title}</h2><div class="toggles"></div><p>時間範圍 <input type="range" min="10" max="100" value="100"></p><svg viewBox="0 0 1000 420" role="img" aria-label="${d.title}"></svg>`;document.querySelector('main').append(art);
const toggles=art.querySelector('.toggles'); d.series.forEach((s,i)=>{const label=document.createElement('label');label.innerHTML=`<input type="checkbox" checked data-i="${i}"><span style="color:${s[2]}">${s[1]}</span>`;toggles.append(label)});
const draw=()=>{const checked=[...toggles.querySelectorAll('input')].map(e=>e.checked);let rows=d.rows;const frac=+art.querySelector('[type=range]').value/100;const span=rows.at(-1)[0]-rows[0][0];const end=rows[0][0]+span*frac;rows=rows.filter(r=>r[0]<=end);const visible=d.series.filter((s,i)=>checked[i]);if(rows.length<2||!visible.length){art.querySelector('svg').innerHTML='';return};let ys=rows.flatMap(r=>visible.map(s=>r[s[0]]));let lo=Math.min(...ys),hi=Math.max(...ys);const dy=Math.max(.01,hi-lo);lo-=dy*.08;hi+=dy*.1;const x0=rows[0][0],x1=rows.at(-1)[0];const xy=(x,y)=>[75+(x-x0)/(x1-x0)*890,350-(y-lo)/(hi-lo)*300];let shapes='<rect width="1000" height="420" fill="white"/>';for(let i=0;i<=5;i++){const y=lo+(hi-lo)*i/5,py=xy(x0,y)[1];shapes+=`<path d="M75 ${py}H965" stroke="#dce4e9"/><text x="65" y="${py+5}" text-anchor="end" font-size="13">${y.toFixed(2)}</text>`;const x=x0+(x1-x0)*i/5,px=xy(x,lo)[0];shapes+=`<text x="${px}" y="375" text-anchor="middle" font-size="13">${x.toFixed(2)}</text>`;}visible.forEach(s=>{shapes+=`<polyline points="${rows.map(r=>xy(r[0],r[s[0]]).join(',')).join(' ')}" fill="none" stroke="${s[2]}" stroke-width="2.4"/>`});shapes+=`<text x="520" y="410" text-anchor="middle">${d.xlabel}</text><text x="18" y="200" transform="rotate(-90 18 200)" text-anchor="middle">${d.ylabel}</text>`;art.querySelector('svg').innerHTML=shapes;}; art.addEventListener('input',draw);draw();});
</script></html>'''.replace('DATA',json.dumps(data,separators=(',',':')))
    provenance = ('<p>已核對的最終網表：<code>' + html.escape(results['netlist'])
        + '</code>；R4＝' + str(int(results['actual_netlist_resistance_ohms']['R4']))
        + 'Ω、R5＝' + str(int(results['actual_netlist_resistance_ohms']['R5']))
        + 'Ω。<br>本示範直流驗收條件：ECHO 高電位 4.75～5.25V、電阻各 ±5%、ESP32 供電域 3.2～3.4V；未宣稱實際電源已達成這些條件。'
        + '<br>ToF 裝配設定：兩顆 VIN＝3.3V 已由使用者確認；JP2、JP3 都裝 1–2 腳跳線帽。此處沒有模擬 ToF 內部，也未實測 I²C、XSHUT 或 GPIO 電位。'
        + '<br>新增 J10／J11／J12 與 A1 輸入已核對，合計34個具名端點；J12 INT 腳保持 NC。GPIO5 仍是 HC TRIG，未來第三 ToF 的 XSHUT 必須擇一使用。這是接線檢查，不是新增模組或 ADC 內部模擬。'
        + '<br>網表 SHA-256：<code style="word-break:break-all">'
        + results['netlist_sha256'] + '</code>。</p>')
    doc = doc.replace('<main></main>',provenance + '<main></main>')
    (HERE/'demo.html').write_text(doc)


if __name__ == '__main__':
    main()
