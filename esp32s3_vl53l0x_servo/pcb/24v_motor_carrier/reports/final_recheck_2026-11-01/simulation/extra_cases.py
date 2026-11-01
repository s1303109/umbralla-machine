"""Independent passive-interface and reset scenarios, never hardware models."""
import csv
import json
import math


def cross(rows,index,threshold,start,stop,rising=True):
    """Interpolate the first crossing in the requested time interval."""
    for a,b in zip(rows,rows[1:]):
        if b[0]<start or a[0]>stop or b[index]==a[index]:
            continue
        ok=a[index]<=threshold<=b[index] if rising else a[index]>=threshold>=b[index]
        if ok:
            t=a[0]+(b[0]-a[0])*(threshold-a[index])/(b[index]-a[index])
            if start<=t<=stop:
                return t
    return None


def extra_cases(ngspice,results,run,svg,npn,here):
    raw=here/'raw'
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

    dht=[]
    dht_waves={}
    release_times=[100.01e-6,200.01e-6]
    stop_times=[128.01e-6,270.01e-6]
    for r in [4700,10000,45000]:
        for cap_pf in [100,500,1000]:
            cap=cap_pf*1e-12
            rows=run(ngspice,f'dht_r{r}_c{cap_pf}',
                f'VDD supply 0 3.3\nRpu supply bus {r}\nCbus bus 0 {cap}\n'
                'VC ctrl 0 PWL(0 1 100u 1 100.01u 0 128.01u 0 128.02u 1 '
                '200u 1 200.01u 0 270.01u 0 270.02u 1 400u 1)\n'
                'Sdat bus 0 ctrl 0 OD\n.model OD SW(Ron=10 Roff=1e12 Vt=0.5 Vh=0)\n'
                '.options reltol=1e-6',
                'tran 50n 400u',['v(bus)','v(ctrl)'],'time_s')
            dht_waves[(r,cap_pf)]=rows
            for bit,start,stop in zip([0,1],release_times,stop_times):
                up=cross(rows,1,.75*3.3,start,stop)
                down=cross(rows,1,.75*3.3,stop,stop+3e-6,False)
                high_us=None if up is None or down is None else (down-up)*1e6
                vlow=3.3*10/(r+10)
                expected_rise=r*cap*math.log((3.3-vlow)/(3.3-.75*3.3))
                if up is not None:
                    assert abs((up-start)-expected_rise)<max(150e-9,.025*expected_rise),(r,cap_pf,up,expected_rise)
                else:
                    assert expected_rise>stop-start-.1e-6
                windows={0:(15,40),1:(55,95)}
                meets=high_us is not None and windows[bit][0]<=high_us<=windows[bit][1]
                dht.append({'effective_pullup_ohm':r,'assumed_bus_capacitance_pf':cap_pf,
                    'sent_bit':bit,'ideal_release_duration_us':28 if bit==0 else 70,
                    'modeled_rise_to_0p75VDD_us':None if up is None else (up-start)*1e6,
                    'RC_formula_rise_us':expected_rise*1e6,
                    'time_above_0p75VDD_us':high_us,
                    'existing_decoder_high_window_us':windows[bit],
                    'fits_that_decoder_window_at_assumed_threshold':meets})
    assert all(r['fits_that_decoder_window_at_assumed_threshold'] for r in dht if r['effective_pullup_ohm']==4700 and r['assumed_bus_capacitance_pf']==100)
    assert any(not r['fits_that_decoder_window_at_assumed_threshold'] for r in dht if r['effective_pullup_ohm']==45000 and r['assumed_bus_capacitance_pf']==500)
    (raw/'dht_passive_rc_sweep.json').write_text(json.dumps(dht,indent=2)+'\n')
    results['dht_3v3_interface']={'netlist_pin_order':['3V3','GPIO42_DAT','GND'],
        'firmware_mode':'open-drain output/input with internal pull-up after configuration',
        'cases':dht,'assumed_voltage_v':3.3,
        'decoder_source':'main/dht11_decode.c',
        'assessment':'Passive open-drain RC only. Example 28us and 70us released intervals can be shortened at a conservative 0.75VDD threshold until the existing decoder timing windows are missed. A 45k-only pull-up is an illustrative typical weak pull-up scenario, not a guaranteed resistance or a claim that the purchased module lacks an external pull-up.',
        'limits':'No DHT11 device, sensor power requirement, protocol response/checksum, MCU Schmitt hysteresis, task scheduling or actual module resistor is modeled. Comparing a high-threshold duration with decoder windows is a sensitivity example, not execution of the decoder on a full packet.'}
    svg('08_dht_rc','DHT 3.3V passive bus: 28us / 70us release intervals',[
        ('4.7k, 100pF',dht_waves[(4700,100)],1,'#087f8c'),
        ('45k, 500pF',dht_waves[(45000,500)],1,'#bf4937'),
        ('45k, 1nF',dht_waves[(45000,1000)],1,'#db8c24')],
        'Time (us)','DAT voltage (V)',hlines=[('Conservative VIH = 0.75VDD',2.475,'#6c7a89')],xfactor=1e6,xmin=90,xmax=290)

    water=[]
    water_waves={}
    for resistance in [100,10000]:
        rows=run(ngspice,f'water_r{resistance}',
            f'VSENSOR sig 0 0\nRsource sig adc {resistance}\nRleak adc 0 1G\n'
            'Bidealcode idealcode 0 V=4095*max(0,min(1,v(adc)/3.1))',
            'dc VSENSOR 0 3.6 0.01',['v(adc)','v(idealcode)'],'sensor_output_v')
        water_waves[resistance]=rows
        for target in [0,1,3,3.1,3.2,3.3,3.6]:
            row=min(rows,key=lambda t:abs(t[0]-target))
            expected=target*1e9/(1e9+resistance)
            assert abs(row[1]-expected)<1e-6
            expected_code=4095*min(1,max(0,expected/3.1))
            assert abs(row[2]-expected_code)<.01
            water.append({'source_ohm':resistance,'sensor_output_v':target,
                'ADC_pin_v':row[1],'illustrative_ideal_clipped_12bit_code':row[2],
                'within_assumed_0_to_3p3V_signal_domain':0<=row[1]<=3.3,
                'below_illustrative_3p1V_measurement_ceiling':row[1]<3.1})
    (raw/'water_ideal_input_sweep.json').write_text(json.dumps(water,indent=2)+'\n')
    results['water_3v3_interface']={'netlist_pin_order':['GPIO1_ADC1_CH0','3V3','GND'],
        'firmware_ADC':'ADC_UNIT_1, ADC_CHANNEL_0, ADC_ATTEN_DB_12, 12-bit, curve calibration when available',
        'assumed_domain_v':[0,3.3], 'illustrative_ideal_measurement_full_scale_v':3.1,
        'assumed_input_leakage_resistance_ohm':1e9,
        'source_impedance_examples_ohm':[100,10000],'cases':water,
        'assessment':'J11 signal goes directly to GPIO1 without a carrier voltage divider. Supplying the module from 3.3V does not prove every signal transient is safe. Official ESP32-S3 ADC guidance lists up to about 3100mV at maximum attenuation; 3.1..3.3V can lie in the normal signal domain yet exceed that illustrative measurement range. The shown code is an explicitly ideal clipped transfer, not calibrated ESP32 ADC behavior.',
        'limits':'No water electrode physics, actual sensor output/impedance, ADC sample capacitor, INL/DNL, noise, calibration, power-off clamp, disconnect detection or water percentage calibration is simulated.'}
    svg('09_water_input','J11 ideal ADC input transfer: no carrier voltage divider',[
        ('GPIO1 pin: 100 ohm source',water_waves[100],1,'#087f8c')],
        'Sensor output (V)','GPIO1 voltage (V)',
        hlines=[('Assumed normal signal domain upper limit: 3.3V',3.3,'#bf4937'),
                ('Illustrative ADC measurement ceiling: 3.1V',3.1,'#db8c24')])
    svg('10_water_ideal_adc','Illustrative clipped 12-bit ADC transfer (NOT a silicon model)',[
        ('Ideal code: full scale 3.1V',water_waves[100],2,'#087f8c')],
        'Sensor output (V)','Illustrative code',hlines=[('4095',4095,'#6c7a89')])

    i2c=[]
    i2c_waves={}
    for r in [2200,4700,10000,45000]:
        for cap_pf in [50,100,200,400]:
            cap=cap_pf*1e-12
            rows=run(ngspice,f'i2c_r{r}_c{cap_pf}',
                f'VDD supply 0 3.3\nRpu supply bus {r}\nCbus bus 0 {cap}\n'
                'VC ctrl 0 PWL(0 1 1u 1 1.01u 0 100u 0)\n'
                'Sbus bus 0 ctrl 0 OD\n.model OD SW(Ron=10 Roff=1e12 Vt=0.5 Vh=0)\n'
                '.options reltol=1e-6',
                'tran 10n 100u',['v(bus)'],'time_s')
            i2c_waves[(r,cap_pf)]=rows
            t30=cross(rows,1,.3*3.3,1.005e-6,99e-6)
            t70=cross(rows,1,.7*3.3,1.005e-6,99e-6)
            assert t30 is not None and t70 is not None
            rise=t70-t30
            exact=math.log(.7/.3)*r*cap
            assert abs(rise-exact)<max(1.5e-9,.006*exact),(r,cap_pf,rise,exact)
            i2c.append({'effective_pullup_ohm':r,'assumed_bus_capacitance_pf':cap_pf,
                'ngspice_30_to_70_percent_rise_ns':rise*1e9,
                'independent_RC_formula_rise_ns':exact*1e9,
                'meets_Fast_mode_300ns_rise_limit_under_assumptions':rise<=300e-9,
                'maximum_C_for_300ns_at_this_R_pf':300e-9/(math.log(.7/.3)*r)*1e12,
                'approximate_static_pullup_current_when_low_mA':3.3/(r+10)*1000})
    (raw/'i2c_passive_rc_sweep.json').write_text(json.dumps(i2c,indent=2)+'\n')
    results['tof_i2c_passive_rc']={'assumed_bus_voltage_v':3.3,
        'current_firmware_bus_frequency_hz':400000,'Fast_mode_rise_limit_ns':300,
        'rise_definition':'30% to 70% of VDD; NXP UM10204 Fast-mode limit',
        'cases':i2c,
        'assessment':'At 400kHz the pull-up/capacitance combination matters: 4.7k and 100pF gives about 398ns, above the 300ns Fast-mode rise limit. 2.2k and 100pF gives about 186ns. These are assumed examples, not measurements of either ToF module or installed cable. On-module pull-ups can appear in parallel; internal pull-up alone cannot be certified from this model.',
        'limits':'No ToF device internals, clock stretch, address assignment, XSHUT level, actual bus waveform, optical measurement or third-ToF communication is simulated. J12 remains empty; both existing ToF VIN shunts are 1-2 (3.3V). No resistor change is proposed or made without measuring the actual bus and checking sink-current limits.'}
    svg('11_i2c_rc','ToF I2C release: assumed pull-ups and total bus capacitance',[
        ('2.2k, 100pF',i2c_waves[(2200,100)],1,'#087f8c'),
        ('4.7k, 100pF',i2c_waves[(4700,100)],1,'#db8c24'),
        ('45k, 100pF',i2c_waves[(45000,100)],1,'#bf4937')],
        'Time (us)','SDA/SCL voltage (V)',
        hlines=[('70% VDD',.7*3.3,'#6c7a89'),('30% VDD',.3*3.3,'#9ba8b2')],
        xfactor=1e6,xmin=.9,xmax=4)
