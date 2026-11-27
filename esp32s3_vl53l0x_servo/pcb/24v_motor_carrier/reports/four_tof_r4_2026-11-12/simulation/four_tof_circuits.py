"""Conditional four-module interface circuits, without sensor or LDO internals."""
import math
from plotting import nearest, svg

def cross(rows,index,threshold,start,stop,rising=True):
    for a,b in zip(rows,rows[1:]):
        if b[0]<start or a[0]>stop or b[index]==a[index]:continue
        ok=a[index]<=threshold<=b[index] if rising else a[index]>=threshold>=b[index]
        if ok:
            t=a[0]+(b[0]-a[0])*(threshold-a[index])/(b[index]-a[index])
            if start<=t<=stop:return t
    return None

def i2c_cases(ngspice,run):
    cases=[];waves={}
    # Each tuple represents the TWO hypothetical pull-ups on each shared bus.
    # No carrier pull-up is asserted. All inputs come from explicit assumptions.
    configs={'two_4k7':(4700,4700),'two_2k2':(2200,2200),'two_10k':(10000,10000),
             'single_4k7':(4700,1e12),'weak_45k_only':(45000,1e12),
             'negative_two_1k':(1000,1000)}
    for label,(ra,rb) in configs.items():
        req=1/(1/ra+1/rb)
        for cap in [50,100,200,400,1000]:
            for wire in [.1,10]:
                body='.model OD SW(Ron=10 Roff=1e12 Vt=0.5 Vh=0)\n.options reltol=1e-7\n'
                # Release bus0 at 1 us and bus1 at 3 us: neither bus controls the other.
                for bus,release in [(0,1),(1,3)]:
                    body+=(f'VDD{bus} supply{bus} 0 3.3\n'
                           f'VC{bus} ctrl{bus} 0 PWL(0 1 {release}u 1 {release+.001}u 0)\n'
                           f'Sbus{bus} bus{bus} 0 ctrl{bus} 0 OD\nCmaster{bus} bus{bus} 0 20p\n')
                    for stub,res in [('a',ra),('b',rb)]:
                        body+=(f'Rwire{bus}{stub} bus{bus} end{bus}{stub} {wire}\n'
                               f'Rpu{bus}{stub} supply{bus} end{bus}{stub} {res}\n'
                               f'Cstub{bus}{stub} end{bus}{stub} 0 {(cap-20)/2}p\n')
                tau=req*cap*1e-12
                stop=3e-6+8*tau
                maxstep=min(20e-9,max(.5e-9,tau/70))
                name=f'i2c_{label}_c{cap}_wire{str(wire).replace(".","p")}'
                rows=run(ngspice,name,body,f'tran {maxstep} {stop}',
                         ['v(bus0)','v(end0a)','v(end0b)','v(bus1)','v(end1a)','v(end1b)','i(VDD0)','i(VDD1)'],'time_s')
                perbus=[]
                for bus,index,release,currentindex in [(0,1,1,7),(1,4,3,8)]:
                    start=(release+.001)*1e-6
                    t30=cross(rows,index,.99,start,stop)
                    t70=cross(rows,index,2.31,start,stop)
                    assert t30 is not None and t70 is not None
                    rise=(t70-t30)*1e9
                    low=nearest(rows,.5e-6)
                    sink=-low[currentindex]*1e3
                    expected=math.log(7/3)*req*cap*1e-3
                    # A distributed RC model includes wire loss, so exact RC agreement is only expected at near-zero wire R.
                    if wire==.1:assert abs(rise-expected)<max(1.0,expected*.008),(name,rise,expected)
                    vol=max(low[index:index+3])
                    perbus.append({'bus':bus,'rise_30_70_ns':rise,'lumped_RC_reference_ns':expected,
                                   'low_master_v':low[index],'worst_low_at_three_nodes_v':vol,
                                   'sink_current_mA':sink,'rise_meets_400kHz_300ns':rise<=300,
                                   'rise_meets_100kHz_1000ns':rise<=1000,
                                   'within_3mA_and_0p4V_example_sink_envelope':sink<=3 and vol<=.4,
                                   'conditional_400kHz_electrical_pass':rise<=300 and sink<=3 and vol<=.4 and cap<=400})
                assert abs(perbus[0]['rise_30_70_ns']-perbus[1]['rise_30_70_ns'])<max(2,expected*.01)
                cases.append({'name':name,'two_module_pullups_ohm':[ra,rb],
                              'effective_pullup_ohm':req,'total_bus_capacitance_pf':cap,
                              'each_stub_wire_resistance_ohm':wire,'per_bus':perbus})
                if wire==.1 and (label,cap) in [('two_4k7',100),('single_4k7',100),('two_4k7',400),('negative_two_1k',100)]:
                    waves[(label,cap)]=rows
    assert any(c['per_bus'][0]['conditional_400kHz_electrical_pass'] for c in cases)
    assert any(not c['per_bus'][0]['rise_meets_400kHz_300ns'] for c in cases)
    assert any(not c['per_bus'][0]['within_3mA_and_0p4V_example_sink_envelope'] for c in cases)
    svg('10_i2c_rise','Two ToF per bus: parallel pull-ups and cable capacitance',[
        ('two 4.7k, 100pF',waves[('two_4k7',100)],1,'#087f8c'),
        ('one 4.7k, 100pF',waves[('single_4k7',100)],1,'#c04a35'),
        ('two 4.7k, 400pF',waves[('two_4k7',400)],1,'#db8c24')],
        'Time (us)','SDA or SCL (V)',xfactor=1e6,xmin=.9,xmax=4,
        hlines=[('30% VDD',.99,'#899999'),('70% VDD',2.31,'#899999')])
    svg('11_two_bus_isolation','Independent two-sensor buses: separate release instants',[
        ('bus0 GPIO8/9',waves[('two_4k7',100)],1,'#087f8c'),
        ('bus1 GPIO11/12',waves[('two_4k7',100)],4,'#db8c24')],
        'Time (us)','Bus voltage (V)',xfactor=1e6)
    return {'kind':'NGSPICE_DISTRIBUTED_PASSIVE_RC_AND_IDEAL_OPEN_DRAIN',
            'cases':cases,'assumed_bus_supply_v':3.3,'rise_limit_fast_mode_ns':300,
            'rise_limit_standard_mode_ns':1000,'assumed_sink_envelope_mA':3,
            'assumed_sink_VOL_v':.4,'datasheet_table_source':'sources/UM10204_i2c.pdf Table 10/11',
            'assumptions':['Both modules on each bus may contribute pull-ups in parallel; values are hypothetical.',
                           'The 3.3 V host-side bus assumes suitable module I/O translation/native pull-ups. VIN=3.3 V alone does not prove this; bare-sensor AVDD and the module host interface must not be conflated.',
                           'Each SDA or SCL wire is represented separately by the same generic circuit; no byte protocol is simulated.',
                           '20 pF at MCU plus remaining capacitance shared between two cable/module stubs.',
                           'Ideal 10-ohm sink switches are not vendor I/O models; 3 mA/0.4 V is a conservative comparison envelope.',
                           'Capacitance includes connector, module, PCB and cable; no assumed pF-to-cable-length conversion.',
                           '1000 pF is a deliberate negative case beyond the standard 400 pF example bus envelope.'],
            'limits':'No installed pull-up measurement, actual open-drain driver guarantee, clock stretching, address/protocol execution, crosstalk, inductance, EMI, overshoot or module voltage translation validation.'}

def xshut_cases(ngspice,run):
    body='Vnative native 0 PWL(0 0 100u 0 800u 2.8 24m 2.8)\n.model OD SW(Ron=20 Roff=1e12 Vt=.5 Vh=0)\n'
    for gpio,release,rerelease in [(10,3,16),(5,5,18),(6,7,20)]:
        # High-Z before MCU config, during reset at 12..14ms, and after release.
        body+=(f'VC{gpio} ctrl{gpio} 0 PWL(0 0 1m 0 1.001m 1 {release}m 1 {release+.001}m 0 '
               f'14m 0 14.001m 1 {rerelease}m 1 {rerelease+.001}m 0)\n'
               f'Rmodule{gpio} native xs{gpio} 10k\nCxs{gpio} xs{gpio} 0 100p\n'
               f'Sgpio{gpio} xs{gpio} 0 ctrl{gpio} 0 OD\n')
    body+='Vreset reset 0 PWL(0 0 1m 0 1.001m 1 12m 1 12.001m 0 14m 0 14.001m 1)\n'
    rows=run(ngspice,'xshut_startup_reset_open_drain',body,'tran 2u 24m',
             ['v(native)','v(xs10)','v(xs5)','v(xs6)','v(reset)'],'time_s')
    assert all(abs(nearest(rows,.0009)[i]-2.8)<.001 for i in [2,3,4])
    assert all(nearest(rows,.002)[i]<.01 for i in [2,3,4])
    assert all(abs(nearest(rows,.013)[i]-2.8)<.001 for i in [2,3,4])
    assert all(nearest(rows,.015)[i]<.01 for i in [2,3,4])
    safe=[]
    for native in [2.6,2.8,3.0]:
        for rpu in [4700,10000,47000]:
            for cap in [50,1000]:
                name=f'xshut_native{native}_r{rpu}_c{cap}'.replace('.','p')
                r=run(ngspice,name,
                      f'VN native 0 {native}\nRpu native xs {rpu}\nCxs xs 0 {cap}p\n'
                      'VC ctrl 0 PWL(0 1 2u 1 2.001u 0)\nSgpio xs 0 ctrl 0 OD\n'
                      '.model OD SW(Ron=20 Roff=1e12 Vt=.5 Vh=0)',
                      'tran 200n 400u',['v(xs)','i(VN)'],'time_s')
                rise=cross(r,1,.7*native,2.001e-6,400e-6)
                assert rise is not None
                safe.append({'assumed_native_pullup_v':native,'pullup_ohm':rpu,'capacitance_pf':cap,
                             'low_v':nearest(r,1e-6)[1],'released_high_v':r[-1][1],
                             'release_to_70percent_native_us':(rise-2.001e-6)*1e6,
                             'high_drive_from_MCU':False})
    negative=[]
    faults={
        'missing_module_pullup':('VN native 0 2.8\nRabsent native xs 1T\nRleak xs 0 1G',
                                'No valid HIGH: carrier has no XSHUT pull-up; module pull-up must exist and be suitable.'),
        'incorrect_5V_pullup':('VN native 0 5\nRpu native xs 10k\nRleak xs 0 1G',
                               'Hypothetical wiring fault: released XSHUT approaches 5 V, outside ESP32 3.3 V input domain.'),
        'MCU_push_pull_high_against_native_2p8_pullup':('VN native 0 2.8\nVG drive 0 3.3\nRdrive drive xs 25\nRpu native xs 10k',
                               '3.3 V active HIGH opposes the assumed 2.8 V module pull-up and returns current through that resistor. This is not a VL53L0X protection-diode model; its datasheet states its I/Os are failsafe without a diode to AVDD.'),
        'sensor_powered_MCU_unpowered':('VN native 0 2.8\nVMCU mcu 0 0\nRpu native xs 10k\nBclamp xs mcu I=max((v(xs)-v(mcu)-0.3)/20,0)',
                               'Generic power-off clamp sensitivity: sensor pull-up can inject into an unpowered MCU; not a measured ESP32 clamp.')}
    for name,(circuit,meaning) in faults.items():
        r=run(ngspice,'xshut_negative_'+name,circuit,'op',['v(xs)','i(VN)'],'point')
        negative.append({'name':name,'node_v':r[0][1],'native_source_current_mA':-r[0][2]*1000,'interpretation':meaning})
    assert negative[0]['node_v']<.1 and negative[1]['node_v']>4.9
    assert negative[2]['native_source_current_mA']<0 and negative[3]['native_source_current_mA']>0
    svg('12_xshut_startup_reset','XSHUT GPIO10/5/6: LOW or release to native module pull-up',[
        ('GPIO10 / ToF1',rows,2,'#087f8c'),('GPIO5 / ToF3',rows,3,'#db8c24'),
        ('GPIO6 / ToF4',rows,4,'#c04a35')], 'Time (ms)','XSHUT voltage (V)',xfactor=1000)
    return {'kind':'NGSPICE_IDEAL_OPEN_DRAIN_AND_MODULE_PULLUP_ENVELOPE',
            'startup_and_reset_waveform':'raw/xshut_startup_reset_open_drain.csv',
            'gpio_mapping':{'10':'ToF1','5':'ToF3','6':'ToF4'},
            'ToF2_has_no_XSHUT':True,'sweep':safe,'negative_cases':negative,
            'safe_interface_policy':'MCU only asserts LOW or releases high impedance. Do not assume 3.3 V VIN equals the module XSHUT native voltage; do not add a pull-up to 5 V or drive HIGH at 3.3 V without verified module ratings.',
            'startup_observation':'Assumed module pull-ups release all controllable sensors before MCU GPIO setup; the analog circuit does not determine whether their boot has completed; no bus transactions may occur until the three XSHUT lines have been forced low. MCU reset releases XSHUT but does not reset always-on ToF2.',
            'hypothetical_parameters':{'native_pullup_voltage_v':[2.6,2.8,3.0],
                'ST_bare_sensor_2V8_mode_high_levels_equal_AVDD':True,'ST_bare_sensor_absolute_pin_limit_v':3.6,'main_waveform_native_v':2.8,'main_waveform_pullup_ohm':10000,'main_waveform_capacitance_pf':100,
                'generic_MCU_sink_ohm':20,'generic_MCU_power_off_clamp_offset_v':.3},
            'limits':'No module schematic, XSHUT VIH/VIL thresholds, silicon clamp, MCU boot configuration or exact sensor boot time is validated. The 70% crossing is a measurement marker, not a VL53L0X logic threshold. LOW/HIGH timings are hypothetical future sequencing, not current firmware behavior.'}

def rail_cases(ngspice,run):
    cases=[];waves={}
    # A Thevenin supply and explicitly assumed headroom model: NOT a regulator model.
    for rout in [.1,.5,1.0]:
        for capacitance in [10,47,220]:
            for module_ma in [20,40,60]:
                for base_ma in [100,250]:
                    name=f'rail_r{rout}_c{capacitance}_tof{module_ma}_base{base_ma}'.replace('.','p')
                    # Four sensors: 2 already active, 2 added at 2 ms and all +50% pulse at 5..7 ms.
                    body=(f'Videal ideal 0 3.3\nRsource ideal rail {rout}\nCrail rail 0 {capacitance}u\n'
                          f'Ibase rail 0 {base_ma}m\nIexisting rail 0 {2*module_ma}m\n'
                          f'Inew rail 0 PWL(0 0 2m 0 2.01m {2*module_ma}m)\n'
                          f'Iburst rail 0 PWL(0 0 5m 0 5.01m {2*module_ma}m 7m {2*module_ma}m 7.01m 0)\n')
                    rows=run(ngspice,name,body,'tran 2u 10m',['v(rail)','i(Videal)'],'time_s')
                    total=(base_ma+4*module_ma)/1000
                    expected=3.3-rout*total
                    assert abs(rows[-1][1]-expected)<.002,(name,rows[-1],expected)
                    minimum=min(r[1] for r in rows)
                    cases.append({'source_resistance_ohm':rout,'effective_capacitance_uF':capacitance,
                                  'each_module_assumed_mA':module_ma,'other_3v3_load_assumed_mA':base_ma,
                                  'steady_total_mA':base_ma+4*module_ma,
                                  'burst_total_mA':base_ma+6*module_ma,
                                  'extra_two_sensor_steady_mA':2*module_ma,
                                  'steady_voltage_v':rows[-1][1],'minimum_voltage_v':minimum,
                                  'stays_above_illustrative_3V_threshold':minimum>=3})
                    if capacitance==47 and module_ma==40 and base_ma==250 and rout in [.1,1]:waves[rout]=rows
    headroom=[]
    for limit_ma in [250,350,500,700]:
        for module_ma in [20,40,60]:
            # Smooth voltage-limited current source into an equivalent steady load.
            total_ma=250+4*module_ma
            load=3.3/(total_ma/1000)
            name=f'rail_current_limit_{limit_ma}_load{total_ma}'
            body=(f'Bsource 0 rail I={limit_ma/1000}*(3.3-v(rail))/sqrt(0.0025+(3.3-v(rail))^2)\n'
                  f'Rload rail 0 {load}\n.nodeset V(rail)=3.29\n.options itl1=1000 reltol=1e-8 vntol=1e-10 abstol=1e-12')
            r=run(ngspice,name,body,'op',['v(rail)'],'point')
            volts=r[0][1]
            source_current=(limit_ma/1000)*(3.3-volts)/math.sqrt(.0025+(3.3-volts)**2)
            assert abs(source_current-volts/load)<1e-6,(name,volts,source_current)
            assert 0<=source_current<=limit_ma/1000+1e-6
            headroom.append({'hypothetical_current_limit_mA':limit_ma,'load_requested_at_3p3V_mA':total_ma,
                             'equivalent_load_ohm':load,'modeled_rail_v':r[0][1],
                             'independent_KCL_residual_A':source_current-volts/load,'current_limit_smoothing_voltage_v':.05,
                             'stays_above_illustrative_3V_threshold':r[0][1]>=3})
    assert any(not c['stays_above_illustrative_3V_threshold'] for c in cases)
    assert any(c['stays_above_illustrative_3V_threshold'] for c in cases)
    assert any(not c['stays_above_illustrative_3V_threshold'] for c in headroom)
    svg('13_3v3_load_sensitivity','Four ToF 3V3 load: assumed 40mA each + 250mA other load',[
        ('source R 0.1 ohm, 47uF',waves[.1],1,'#087f8c'),
        ('source R 1.0 ohm, 47uF',waves[1.0],1,'#c04a35')],
        'Time (ms)','3V3 rail voltage (V)',xfactor=1000,hlines=[('Illustrative 3.0 V marker',3,'#db8c24')])
    return {'kind':'NGSPICE_HYPOTHETICAL_SUPPLY_ENVELOPES_NOT_LDO_VALIDATION',
            'thevenin_transient_cases':cases,'hypothetical_current_limit_cases':headroom,
            'actual_development_board_LDO_type_and_capacity_known':False,
            'four_ToF_power_budget_guaranteed':False,
            'module_load_values_are_assumptions_not_measured_or_guaranteed':True,
            'thermal_model_present':False,'rail_threshold_v':3,
            'threshold_scope':'Illustrative system margin marker; not a modeled brownout detector or a validated module undervoltage threshold.',
            'limits':'No real LDO loop, current limit, dropout, thermal dissipation, ESP32 Wi-Fi peaks, LCD load, module regulator efficiency or actual capacitance/ESR is known. A passing hypothetical case cannot prove the board can power four modules. A dedicated measured 3.3 V power budget remains required.'}
