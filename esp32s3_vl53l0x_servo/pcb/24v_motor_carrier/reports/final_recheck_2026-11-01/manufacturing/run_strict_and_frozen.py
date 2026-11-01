"""Independent native checks with only isolated project-copy mutations."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import shutil
import subprocess

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
STEM='esp32s3_24v_carrier'
CLI=HERE/'kicad-cli'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')

def inputs():
    names=[STEM+'.kicad_pcb',STEM+'.kicad_sch',STEM+'.kicad_pro',STEM+'.kicad_dru','CarrierDraft.kicad_sym','fp-lib-table','sym-lib-table']
    paths=[PROJECT/name for name in names if (PROJECT/name).exists()]
    return paths+sorted((PROJECT/'CarrierDraft.pretty').glob('*.kicad_mod'))

def execute(mode):
    folder=HERE/mode;folder.mkdir(exist_ok=True)
    snapshot=folder/'source_snapshot';snapshot.mkdir(exist_ok=True)
    before={str(p.relative_to(PROJECT)):sha(p) for p in inputs()}
    for p in inputs():
        target=snapshot/p.relative_to(PROJECT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
    pro=snapshot/(STEM+'.kicad_pro')
    report={'mode':mode,'source_hashes':before,'commands':[]}
    if mode=='strict_all_ignored_enabled':
        data=json.loads(pro.read_text());enabled={}
        for section,path in [('drc',data['board']['design_settings']),('erc',data['erc'])]:
            enabled[section]=[k for k,v in path['rule_severities'].items() if v=='ignore']
            for key in enabled[section]:path['rule_severities'][key]='error'
        dump(pro,data);report['explicitly_enabled_rules']=enabled
    else:
        frozen=PROJECT/'fabrication/prototype_r3_2026-10-31_final/source_snapshot'/(STEM+'.kicad_pro')
        shutil.copy2(frozen,pro);report['frozen_pro_sha256']=sha(frozen)
    report['configured_pro_sha256_before_native']=sha(pro)
    dump(folder/'configuration_before_native.json',json.loads(pro.read_text()))
    def run(argv,name):
        result=subprocess.run([str(CLI)]+argv,cwd=snapshot,capture_output=True,text=True)
        (folder/(name+'.log')).write_text(result.stdout+result.stderr)
        report['commands'].append({'argv':[str(CLI)]+argv,'cwd':str(snapshot),'returncode':result.returncode,'log':name+'.log'})
        return result
    run(['sch','erc','--format','json','--severity-all','--exit-code-violations','-o',str(folder/'erc.json'),str(snapshot/(STEM+'.kicad_sch'))],'erc')
    run(['pcb','drc','--refill-zones','--schematic-parity','--all-track-errors','--format','json','--severity-all','--exit-code-violations','-o',str(folder/'drc.json'),str(snapshot/(STEM+'.kicad_pcb'))],'drc')
    if mode=='frozen_pro_current_board':
        fab=folder/'gerber_drill';fab.mkdir(exist_ok=True)
        run(['pcb','export','gerbers','--layers','F.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,Edge.Cuts','--subtract-soldermask','--check-zones','-o',str(fab)+'/',str(snapshot/(STEM+'.kicad_pcb'))],'gerbers')
        run(['pcb','export','drill','--format','excellon','--excellon-units','mm','--excellon-zeros-format','decimal','--excellon-separate-th','--generate-map','--map-format','pdf','--generate-report','--report-path',str(folder/'drill_report.txt'),'-o',str(fab)+'/',str(snapshot/(STEM+'.kicad_pcb'))],'drill')
    erc=json.loads((folder/'erc.json').read_text());drc=json.loads((folder/'drc.json').read_text())
    report['erc_violations']=[v for s in erc['sheets'] for v in s['violations']]
    report['drc_violations']=drc['violations'];report['unconnected']=drc['unconnected_items'];report['schematic_parity']=drc['schematic_parity']
    report['still_ignored_erc']=erc.get('ignored_checks',[]);report['still_ignored_drc']=drc.get('ignored_checks',[])
    report['working_sources_unchanged']=before=={str(p.relative_to(PROJECT)):sha(p) for p in inputs()}
    report['configured_pro_sha256_after_native']=sha(pro)
    report['native_rewrote_project_copy']=report['configured_pro_sha256_before_native']!=report['configured_pro_sha256_after_native']
    dump(folder/'result.json',report)
    return {'mode':mode,'erc_violations':len(report['erc_violations']),'drc_violations':len(report['drc_violations']),'unconnected':len(report['unconnected']),'schematic_parity':len(report['schematic_parity']),'still_ignored_drc':report['still_ignored_drc'],'still_ignored_erc':report['still_ignored_erc'],'working_sources_unchanged':report['working_sources_unchanged']}

if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=2) as pool:
        values=list(pool.map(execute,['strict_all_ignored_enabled','frozen_pro_current_board']))
    dump(HERE/'strict_and_frozen_summary.json',values);print(json.dumps(values,indent=2))
