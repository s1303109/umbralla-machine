"""Generate and run the four R4 assembly-level DC equivalents from a KiCad XML netlist."""
from collections import Counter
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent
XML=Path(sys.argv[1]) if len(sys.argv)>1 else (ROOT/'fresh_netlist.xml')
RUNTIME=Path('/tmp/pcb-ngspice-runtime/extracted/usr')
NSP=os.environ.get('NGSPICE') or shutil.which('ngspice') or str(RUNTIME/'bin/ngspice')
env=os.environ.copy()
env['LD_LIBRARY_PATH']=str(RUNTIME/'lib/x86_64-linux-gnu')+':'+env.get('LD_LIBRARY_PATH','')
if Path(NSP)==RUNTIME/'bin/ngspice':
    env['SPICE_LIB_DIR']=str(RUNTIME/'share/ngspice')
# Standard analog parts only. Use an isolated startup file instead of requesting
# optional digital code-model plugins from the distribution's system path.
initdir=ROOT/'spice_init'
initdir.mkdir(exist_ok=True)
(initdir/'spinit').write_text('* R4 standalone analog DC equivalent; standard built-in devices only.\n')
env['SPICE_SCRIPTS']=str(initdir)
DECK=ROOT/'decks'
OUT=ROOT/'results'
for directory in (DECK,OUT):
    directory.mkdir(exist_ok=True)
tree=ET.parse(XML)
pins={(p.get('ref'),p.get('pin')):n.get('name') for n in tree.findall('./nets/net') for p in n.findall('node')}
values={c.get('ref'):c.findtext('value') for c in tree.findall('./components/comp')}
mapping={'GND':'0','+5V_IN':'n5v_in','+5V_ESP':'n5v_esp','+24V':'n24v','3V3':'n3v3'}
used={}
def pin(ref,num):
    key=(ref,str(num))
    net=pins[key]
    assert not net.startswith('unconnected')
    spice=mapping.get(net,net.lower())
    used[key]=(net,spice)
    return spice

def g(ref,num): # assert ground but still derive from the XML
    n=pin(ref,num); assert n=='0'; return n

for r,value in [('R1','1.5k'),('R2','47k'),('R3','4.7k')]:
    assert values[r].lower().startswith(value.lower()),values[r]
assert values['D1']=='1N5408'
def rd(ref):
    return ' '.join((ref,pin(ref,1),pin(ref,2),values[ref].split()[0]))
def create(name,on,stall,limited):
    n5=pin('J1',1); v24=pin('J1',3); g('J1',2)
    assert pin('J8',1)==v24
    assert pin('A1','J2.4')==pin('J11',1) and pin('A1','J2.6')==pin('J10',2)
    assert pin('A1','J1.7')==pin('J6',3) and pin('A1','J2.5')==pin('R1',1)
    three=pin('A1','J1.1')
    sh5=pin('A1','J1.21')
    qout=pin('J7',3); motor=pin('J9',1)
    assert pin('J8',2)==motor
    # Ideal 5V and LDO target, finite source/jumper resistance. F_LDO makes
    # the identical 3V3 output current appear at the actual 5V input.
    lines=[
       f'R4 assembly-level DC model {name}; all load values below are assumptions unless marked schematic',
       f'* XML SHA-256 {hashlib.sha256(XML.read_bytes()).hexdigest()}',
       '* Controlled scenario = static GPIO states and contact closure, no relay coil/armature dynamics.',
       '.option reltol=1e-8 abstol=1e-11 vntol=1e-8',
       'V5 v5ref 0 5','Vs5 v5ref v5out 0',f'Rs5 v5out {n5} 0.05',
       f'Rjp1 {pin("JP1",1)} {pin("JP1",2)} 0.02',f'Rjp2 {pin("JP2",1)} {pin("JP2",2)} 0.02',
       f'Rjp3 {pin("JP3",1)} {pin("JP3",2)} 0.02','* JP2/JP3 pin 3 unbridged; external dual output only; USB disconnected.',
       'V3ref v3ref 0 3.3','Vs3 v3ref v3out 0',f'Rldo v3out {three} 0.2',f'F_ldo_draw {sh5} 0 Vs3 1',
       f'Resp {three} {g("A1","J2.1")} 22', # 150mA/3.3V
       f'Rdht {pin("J10",1)} {g("J10",3)} 1650',f'Rwater {pin("J11",2)} {g("J11",3)} 330',
       f'Rlcd {pin("J2",2)} {g("J2",1)} 50']
    for ref in ['J3','J4','J12','J13']:
       lines.append(f'Rtof{ref[1:]} {pin(ref,1)} {g(ref,2)} 82.5')   # 40mA/3.3V
    lines.extend([f'Rg2drive {three if on else "0"} {pin("R1",1)} 20',
        f'Rg7drive {three if on else "0"} {pin("J6",3)} 20',
        f'Rk1logic {pin("J6",3)} {g("J6",2)} 10k',
        f'Rk1power {pin("J6",1)} {g("J6",2)} {5/(0.090 if on else .002):.9f}',
        f'Rk2power {pin("J7",1)} {g("J7",2)} {5/(0.070 if on else .002):.9f}',
        f'Rk2input {pin("J7",1)} {qout} 1k',rd('R1'),rd('R2'),rd('R3'),
        f'Q2 {pin("Q2","C")} {pin("Q2","B")} {g("Q2","E")} NGEN',
        '.model NGEN NPN(Is=1e-14 Bf=100 Br=2 Vaf=80)',
        f'D1 {g("D1","A")} {pin("D1","K")} DGEN','.model DGEN D(Is=10n N=1.8 Rs=0.05)',
        'B24src 0 v24ref I=min(1,(24-V(v24ref))/0.01)' if limited else 'V24src v24ref 0 24',
        f'Vs24 v24ref {v24} 0',
        f'Rcontact {pin("J8",1)} {pin("J8",2)} '+('.05' if on else '1e9'),
        f'VsMotor {motor} motor_winding 0','Rarm motor_winding emf 8',
        f'Vemf emf {g("J9",2)} '+('18.8' if on and not stall else '0'),
        '.control','set noaskquit','set wr_singlescale','set wr_vecnames','set numdgt=12','op',
        f'wrdata ../results/{name}.dat v({n5}) v({sh5}) v({three}) v({pin("J3",1)}) v({pin("J4",1)}) v({v24}) v({motor}) v({pin("J6",3)}) v({pin("R1",1)}) v({pin("Q2","B")}) v({qout}) i(vs5) i(vs3) i(vs24) i(vsmotor)',
        'quit','.endc','.end'])
    p=DECK/(name+'.cir');p.write_text('\n'.join(lines)+'\n')
    (OUT/(name+'.dat')).unlink(missing_ok=True)
    proc=subprocess.run([NSP,'-b',p.name],cwd=DECK,env=env,capture_output=True,text=True)
    (OUT/(name+'.log')).write_text(proc.stdout+proc.stderr)
    assert proc.returncode==0 and 'error' not in (proc.stdout+proc.stderr).lower(),(name,proc.stdout,proc.stderr)
    data=(OUT/(name+'.dat')).read_text().strip().splitlines()
    assert len(data)==2,(name,data)
    row=dict(zip(['J1_5V_V','J2_LCD_J7_K2_5V_V','J12_J13_J10_J11_3V3_V','J3_ToF1_V','J4_ToF2_V','J1_24V_V','J9_motor_V','J6_K1_IN_V','GPIO2_V','Q2_B_V','J7_K2_IN_V','source5V_A','LDO_output_A','source24V_A','motor_A'],map(float,data[1].split()[1:])))
    assert len(row)==15
    n5,out5,out3,tof1,tof2,n24,motork,k1,drive,qbase,k2,i5,i3,i24,im=row.values()
    sum5=i3+out5/50+n5*(.090 if on else .002)/5+out5*(.070 if on else .002)/5+(out5-k2)/1000+(n5-k2)/4700
    sum3=out3*(1/22+1/1650+1/330+2/82.5)+(tof1+tof2)/82.5+((out3-drive)/20+(out3-k1)/20 if on else 0)
    isense_pending=(n24-motork)/(.05 if on else 1e9)
    assert i5>0 and i3>0 and max(abs(i5-sum5),abs(i3-sum3),abs(i24-isense_pending))<1e-7
    assert abs(i24-im)<1e-6
    assert 4.7<out5<=n5<=5 and 3.1<tof1<=out3<3.3 and 3.1<tof2<=out3
    assert (k1>2 and k2<.4) if on else (k1<.1 and k2>4)
    if not on:
        assert motork<1e-5 and im<1e-6
    elif limited:
        assert math.isclose(im,1,abs_tol=1e-5) and 7.99<motork<8.01
    elif stall:
        assert 2.95<im<3 and motork>23.8
    else:
        assert .64<im<.65 and motork>23.8
    return {'case':name,**row,'KCL_5V_residual_A':abs(i5-sum5),'KCL_3V3_residual_A':abs(i3-sum3),'KCL_24V_residual_A':abs(i24-isense_pending)}
cases=[('off',False,False,False),('on_rated_point',True,False,False),('stall_hypothetical_1A',True,True,True),('stall_ideal_24V_source',True,True,False)]
results=[create(*case) for case in cases]
with (ROOT/'dc_results.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
with (ROOT/'schematic_nets_used.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f);w.writerow(['reference','pin','fresh_schematic_net','SPICE_node'])
    for (ref,p),(net,node) in sorted(used.items()):w.writerow([ref,p,net,node])
print('PASS',len(cases),'assembled DC cases, validated 5V, 3V3, 24V current sums and scenario inequalities.',len(used),'component terminals cross-referenced.')
