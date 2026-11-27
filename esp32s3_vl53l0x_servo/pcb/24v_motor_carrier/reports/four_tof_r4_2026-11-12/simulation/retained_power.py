"""Retained R4 Q2, K2, D1 and motor example circuits; generic parameters only."""
import json, math
from plotting import nearest, svg

def retained_power(ngspice, results, run, here):
    class Args:pass
    args=Args(); args.ngspice=ngspice
    RAW=here/"raw"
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
    raw=RAW
    reset=[]
    reset_waves={}
    for bias in ['floating','weak_PD_45k','weak_PU_45k','leak_source_1uA','leak_source_5uA']:
        for bf in [60,600]:
            added={'floating':'', 'weak_PD_45k':'Rweak gpio 0 45k',
                'weak_PU_45k':'Rweak vdd gpio 45k',
                'leak_source_1uA':'Ileak 0 gpio 1u',
                'leak_source_5uA':'Ileak 0 gpio 5u'}[bias]
            rows=run(ngspice,f'reset_{bias}_bf{bf}',
                'V5 rail 0 PWL(0 0 100u 0 1m 5 8m 5)\n'
                'V3 vdd 0 PWL(0 0 100u 0 800u 3.3 8m 3.3)\n'
                'R1 gpio base 1.5k\nR2 base 0 47k\nR3 rail col 4.7k\n'
                'Rmodule rail col 1k\nCgpio gpio 0 10p\n'
                'Vcs col c 0\nQ2 c base 0 QGEN\n'+added+'\n'+npn.format(bf=bf),
                'tran 500n 8m',['v(rail)','v(gpio)','v(base)','v(col)','i(Vcs)'],'time_s')
            end=rows[-1]
            stable=[r for r in rows if r[0]>.0011]
            reset.append({'bias_scenario':bias,'generic_BF':bf,
                'settled_gpio2_v':end[2],'settled_base_v':end[3],
                'settled_K2_IN_v':end[4],'settled_collector_mA':end[5]*1000,
                'minimum_K2_IN_after_5V_stabilizes_v':min(r[4] for r in stable)})
            if bf==600:reset_waves[bias]=rows
            if bias=='floating':
                assert end[4]>4.99 and abs(end[2])<.001
    weak=[r for r in reset if r['bias_scenario']=='weak_PU_45k']
    assert min(r['settled_K2_IN_v'] for r in weak)<.3,weak
    (raw/'q2_reset_bias.json').write_text(json.dumps(reset,indent=2)+'\n')
    results['reset_and_float']={'cases':reset,
        'model_assumptions':{'5V_ramp_ms':[.1,1], '3V3_ramp_ms':[.1,.8],
            'module_input_equivalent_ohm':1000,'GPIO_capacitance_pf':10,
            'weak_bias_resistance_ohm':45000,'generic_NPN_BF':[60,600]},
        'assessment':'R2 47k holds an otherwise floating ideal GPIO2/Q2 base off under these assumptions. A hypothetical 45k GPIO pull-up can turn Q2 partly or fully on. The pull-up scenario is deliberately negative; it does not assert that the ESP32-S3 reset default enables that pull-up. Firmware pull-down after initialization cannot prove earlier reset/boot behavior.',
        'unknown':'Actual reset GPIO state, module input threshold/LED/opto topology, 5V/3V3 ramp sequencing, noise and leakage are not certified.'}
    svg('07_q2_reset','Power-on reset: hypothetical GPIO2 bias, generic BF=600',[
        ('K2 IN: floating GPIO',reset_waves['floating'],4,'#087f8c'),
        ('K2 IN: assumed 45k pull-up',reset_waves['weak_PU_45k'],4,'#bf4937'),
        ('5V rail',reset_waves['floating'],1,'#6c7a89')],
        'Time (ms)','Voltage (V)',xfactor=1000,xmin=0,xmax=3)

