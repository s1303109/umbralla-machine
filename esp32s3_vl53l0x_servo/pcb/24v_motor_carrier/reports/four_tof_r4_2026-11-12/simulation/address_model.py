"""Abstract address/state model. Not firmware execution, I2C packets or a VL53L0X model."""
from dataclasses import dataclass

@dataclass
class Sensor:
    name: str
    bus: int
    xshut_gpio: int | None
    address: int = 0x29
    awake: bool = True
    identified: bool = True

class Topology:
    def __init__(self, retained_tof2=0x29, identified=True, retained_controls=False):
        self.parts = [Sensor('ToF1',0,10), Sensor('ToF3',0,5),
                      Sensor('ToF2',1,None,retained_tof2,True,identified), Sensor('ToF4',1,6)]
        if retained_controls:
            for sensor in self.parts:
                if sensor.name in ["ToF1","ToF3","ToF4"]:sensor.address=0x30 if sensor.name=="ToF1" else 0x31
        self.events=[]
    def record(self, action, **extra):
        self.events.append({'action':action, **extra, 'state':{
            s.name:{'bus':s.bus,'xshut_gpio':s.xshut_gpio,
                    'awake':s.awake,'address':hex(s.address)} for s in self.parts}})
    def set_xshut(self,name,release):
        s=next(x for x in self.parts if x.name==name)
        assert s.xshut_gpio is not None
        if not release:s.awake=False;s.address=0x29
        else:s.awake=True # boot wait is assumed by this abstract model, not measured
        self.record('release_and_assume_boot_wait' if release else 'assert_xshut_low',sensor=name)
    def responders(self,bus,address):
        return [s for s in self.parts if s.bus==bus and s.awake and s.address==address]
    def write_address(self,bus,old,new):
        targets=self.responders(bus,old)
        self.record('attempt_address_write',bus=bus,old=hex(old),new=hex(new),responders=[s.name for s in targets])
        if len(targets)!=1:
            raise ValueError('address collision' if len(targets)>1 else 'no responder')
        targets[0].address=new
        self.record('unique_address_write_complete',sensor=targets[0].name,new=hex(new))
    def collision_free(self):
        keys=[(s.bus,s.address) for s in self.parts if s.awake]
        return len(keys)==len(set(keys))
    def recover(self):
        # No transactions are allowed until all controllable devices are held down.
        for name in ['ToF1','ToF3','ToF4']:self.set_xshut(name,False)
        matches=[s for a in (0x29,0x30) for s in self.responders(1,a)]
        self.record('probe_expected_ToF2_addresses_and_require_identity',matches=[s.name for s in matches])
        if len(matches)!=1 or not matches[0].identified:
            raise ValueError('ToF2 absent, unknown address or identity mismatch: require diagnosis/power cycle')
        old=matches[0].address
        if old!=0x30:self.write_address(1,old,0x30)
        else:self.record('ToF2_retained_0x30_reinitialize_in_place',sensor='ToF2')
        for name,bus,addr in [('ToF1',0,0x30),('ToF3',0,0x31),('ToF4',1,0x31)]:
            self.set_xshut(name,True)
            self.write_address(bus,0x29,addr)
        assert self.collision_free()
        assert [(s.name,s.address) for s in self.parts]==[('ToF1',0x30),('ToF3',0x31),('ToF2',0x30),('ToF4',0x31)]
        self.record('four_addresses_ready_require_sensor_reinitialization')

def run_cases():
    cases=[]
    def attempt(name,initial,action,expected_success):
        t=Topology(**initial)
        t.record('initial_state')
        error=None
        try:action(t)
        except ValueError as e:error=str(e)
        ok=error is None
        assert ok==expected_success,(name,error)
        cases.append({'name':name,'expected_success':expected_success,'model_success':ok,
                      'error':error,'final_unique_active_addresses':t.collision_free(),'events':t.events})
    attempt('cold_power_on_sequential_addresses',{},lambda t:t.recover(),True)
    attempt('MCU_only_reset_ToF2_retains_0x30',{'retained_tof2':0x30,'retained_controls':True},lambda t:t.recover(),True)
    attempt('MCU_reset_during_init_ToF2_still_0x29',{'retained_tof2':0x29},lambda t:t.recover(),True)
    attempt('negative_both_bus0_awake_at_default_0x29',{},lambda t:t.write_address(0,0x29,0x30),False)
    attempt('negative_both_bus1_awake_at_default_0x29',{},lambda t:t.write_address(1,0x29,0x30),False)
    def blind(t):
        t.set_xshut('ToF4',False)
        t.write_address(1,0x29,0x30)
    attempt('negative_blind_0x29_after_MCU_only_reset',{'retained_tof2':0x30},blind,False)
    attempt('negative_ToF2_unknown_retained_address',{'retained_tof2':0x32},lambda t:t.recover(),False)
    attempt('negative_ToF2_identity_mismatch',{'identified':False},lambda t:t.recover(),False)
    return {'kind':'ABSTRACT_STATE_MACHINE_NOT_SENSOR_OR_FIRMWARE_SIMULATION',
            'all_cases_match_expected_outcomes':True,'cases':cases,
            'proposed_7bit_addresses':{'bus0':{'ToF1':'0x30','ToF3':'0x31'},'bus1':{'ToF2':'0x30','ToF4':'0x31'}},
            'startup_rule':'No I2C transaction before ToF1/3/4 XSHUT asserted low; then release one device per bus at a time and change its unique default 7-bit 0x29 address.',
            'reset_rule':'ToF2 has no XSHUT. With ToF4 held low, probe only expected ToF2 addresses 0x29/0x30 and verify identity; retained 0x30 requires reinitialization in place. Unknown/missing/mismatched identity must stop and require diagnosis or a full sensor power cycle.',
            'limitations':['No actual I2C packet or ACK simulation.','No sensor internal reset timing or analog boot behavior.','No firmware was built, changed or executed.','Model assumes XSHUT low resets address and an adequate boot wait after release.','Recovery at retained 0x30 assumes future driver support for attaching an existing address; current vl53l0x_create() fixes 0x29 and cannot do this recovery merely by probing.', 'Identity verification is an asserted model property, not a fabricated chip-ID transaction.','Real bus lockup, stretch, NACK, partial writes and reset during active ranging require future firmware handling and hardware tests.']}

if __name__=='__main__':
    import json
    print(json.dumps(run_cases(),indent=2))
