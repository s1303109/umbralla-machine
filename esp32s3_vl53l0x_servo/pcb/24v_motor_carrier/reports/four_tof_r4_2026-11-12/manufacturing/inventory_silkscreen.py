"""Inventory actual visible native silk text and probe current JLC limits on a copy."""
from pathlib import Path
from collections import Counter
import csv,json,hashlib,shutil,subprocess
import pcbnew

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
STEM='esp32s3_24v_carrier'
PCB=PROJECT/(STEM+'.kicad_pcb')

def main():
    before=hashlib.sha256(PCB.read_bytes()).hexdigest();b=pcbnew.LoadBoard(str(PCB));items=[];seen=set()
    def append(item,owner,kind):
        if not hasattr(item,'GetText') or item.GetLayer() not in [pcbnew.F_SilkS,pcbnew.B_SilkS]:return
        key=item.m_Uuid.AsString()
        if key in seen:return
        seen.add(key)
        try:shown=item.GetShownText(False)
        except TypeError:shown=item.GetText()
        thick=pcbnew.ToMM(item.GetTextThickness())
        try:effective=pcbnew.ToMM(item.GetEffectiveTextPenWidth());source='native effective pen width'
        except TypeError:effective=thick;source='stored thickness fallback'
        p=item.GetPosition()
        r={'owner':owner,'kind':kind,'uuid':key,'source_text':item.GetText(),'shown_text':shown,'layer':b.GetLayerName(item.GetLayer()),'visible':bool(item.IsVisible()),'height_mm':pcbnew.ToMM(item.GetTextHeight()),'width_mm':pcbnew.ToMM(item.GetTextWidth()),'stored_thickness_mm':thick,'effective_thickness_mm':effective,'stroke_measurement':source,'x_mm':pcbnew.ToMM(p.x),'y_mm':pcbnew.ToMM(p.y)}
        r['below_JLC_1mm_height']=r['visible'] and r['height_mm']<1-1e-9
        r['below_JLC_0p1mm_thickness']=r['visible'] and effective<.1-1e-9
        items.append(r)
    for fp in b.GetFootprints():
        for field in fp.GetFields():append(field,fp.GetReference(),'footprint field')
        for item in fp.GraphicalItems():append(item,fp.GetReference(),'footprint graphic text')
    for item in b.GetDrawings():append(item,'BOARD','board graphic text')
    active=[r for r in items if r['visible'] and r['shown_text']]
    report={'source_pcb_sha256':before,'manufacturer_reference':'../../final_recheck_2026-11-01/independent/jlc_capabilities_text.txt; retained manufacturer limits','limits':{'minimum_text_height_mm':1.0,'minimum_stroke_mm':.1,'minimum_text_to_exposed_pad_mm':.15},'all_silk_text_entries':items,'visible_text_count':len(active),'height_distribution_mm':dict(Counter(str(round(r['height_mm'],6)) for r in active)),'effective_stroke_distribution_mm':dict(Counter(str(round(r['effective_thickness_mm'],6)) for r in active)),'below_height_count':sum(r['below_JLC_1mm_height'] for r in active),'below_stroke_count':sum(r['below_JLC_0p1mm_thickness'] for r in active),'below_height_entries':[r for r in active if r['below_JLC_1mm_height']],'below_stroke_entries':[r for r in active if r['below_JLC_0p1mm_thickness']]}
    (HERE/'silkscreen_inventory.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    with (HERE/'silkscreen_inventory.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=list(items[0]));writer.writeheader();writer.writerows(items)
    probe=HERE/'jlc_silkscreen_probe';probe.mkdir(exist_ok=True)
    snapshot=probe/'source_snapshot'
    shutil.copytree(HERE/'strict_all_ignored_enabled/source_snapshot',snapshot,dirs_exist_ok=True)
    pro=snapshot/(STEM+'.kicad_pro');d=json.loads(pro.read_text());rules=d['board']['design_settings']['rules'];old=dict(rules)
    rules.update(min_text_height=1.0,min_text_thickness=.1,min_silk_clearance=.15)
    pro.write_text(json.dumps(d,indent=2)+'\n')
    cmd=[str(HERE/'kicad-cli'),'pcb','drc','--refill-zones','--schematic-parity','--all-track-errors','--format','json','--severity-all','--exit-code-violations','-o',str(probe/'drc.json'),str(snapshot/(STEM+'.kicad_pcb'))]
    result=subprocess.run(cmd,cwd=snapshot,text=True,capture_output=True);(probe/'drc.log').write_text(result.stdout+result.stderr)
    native=json.loads((probe/'drc.json').read_text())
    report['native_probe']={'command':cmd,'returncode':result.returncode,'original_rules':old,'overridden_rules':{k:rules[k] for k in ['min_text_height','min_text_thickness','min_silk_clearance']},'violation_type_counts':dict(Counter(v['type'] for v in native['violations'])),'violation_count':len(native['violations']),'unconnected':len(native['unconnected_items']),'schematic_parity':len(native['schematic_parity']),'ignored_checks':native.get('ignored_checks',[])}
    report['source_unchanged']=before==hashlib.sha256(PCB.read_bytes()).hexdigest()
    (HERE/'silkscreen_inventory.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['source_pcb_sha256','visible_text_count','height_distribution_mm','effective_stroke_distribution_mm','below_height_count','below_stroke_count','native_probe','source_unchanged']},indent=2))

if __name__=='__main__':main()
