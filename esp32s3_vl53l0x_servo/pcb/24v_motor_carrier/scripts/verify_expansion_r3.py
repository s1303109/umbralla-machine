#!/usr/bin/env python3
"""Verify frozen R3 native CAD against its immutable R2 baseline and contract.

Does not modify CAD or export fabrication files. Run after native ERC/DRC and
netlist export, using the same native pcbnew 10 runtime as the R3 editor.
"""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import tempfile
import xml.etree.ElementTree as ET
import zipfile

import pcbnew as P

from prepare_expansion_r3 import ROOT, NAME, REPORT, NEW, sync_layout
from sexpr import parse, child, children


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def vec(v):
    return [v.x, v.y]


def identity(item):
    return item.m_Uuid.AsString()


def copper(item):
    data = dict(net=item.GetNetname(), layer=item.GetLayer(),
                start=vec(item.GetStart()), end=vec(item.GetEnd()),
                width=item.GetWidth(P.F_Cu) if isinstance(item,P.PCB_VIA) else item.GetWidth())
    if isinstance(item, P.PCB_VIA):
        data.update(kind='via', drill=item.GetDrillValue(),
                    top=item.TopLayer(), bottom=item.BottomLayer())
    else:
        data['kind'] = 'track'
    return data


def pad_data(pad):
    return dict(number=pad.GetNumber(), position=vec(pad.GetPosition()),
                size=vec(pad.GetSize()), drill=vec(pad.GetDrillSize()),
                shape=pad.GetShape(), orientation=pad.GetOrientationDegrees(),
                attribute=pad.GetAttribute(), layers=list(pad.GetLayerSet().Seq()),
                net=pad.GetNetname())


def main():
    backup = REPORT / 'source_before_r3.zip'
    gate = json.loads((REPORT/'hardware_gate.json').read_text())
    assert gate['status'].startswith('PASS_')
    assert sha(backup) == gate['backup_sha256']
    current_path = ROOT/(NAME+'.kicad_pcb')
    current = P.LoadBoard(str(current_path))
    contract_path = ROOT/'design_contract.json'
    contract = json.loads(contract_path.read_text())
    with zipfile.ZipFile(backup) as archive, tempfile.TemporaryDirectory(prefix='r3-cad-verify-') as temp:
        baseline_path = Path(temp)/(NAME+'.kicad_pcb')
        baseline_path.write_bytes(archive.read(NAME+'.kicad_pcb'))
        before = P.LoadBoard(str(baseline_path))
        before_tree = parse(baseline_path.read_text())
        after_tree = parse(current_path.read_text())
        before_project = json.loads(archive.read(NAME+'.kicad_pro'))
        after_project = json.loads((ROOT/(NAME+'.kicad_pro')).read_text())

        old_fps = {f.GetReference(): f for f in before.GetFootprints()}
        new_fps = {f.GetReference(): f for f in current.GetFootprints()}
        assert set(new_fps)-set(old_fps) == {'J10','J11','J12'}
        assert len(old_fps) == 23 and len(new_fps) == 26
        changed_pads = []
        for ref, old in old_fps.items():
            new = new_fps[ref]
            assert vec(old.GetPosition()) == vec(new.GetPosition()), ref
            assert old.GetOrientationDegrees() == new.GetOrientationDegrees(), ref
            assert old.GetFPIDAsString() == new.GetFPIDAsString(), ref
            assert old.GetValue() == new.GetValue(), ref
            old_pads = {identity(p): p for p in old.Pads()}
            new_pads = {identity(p): p for p in new.Pads()}
            assert set(old_pads) == set(new_pads), ref
            for uid, old_pad in old_pads.items():
                a, b = pad_data(old_pad), pad_data(new_pads[uid])
                if (ref, a['number']) in {('A1','J2.4'),('A1','J2.6')}:
                    expected = 'WATER_ADC' if a['number']=='J2.4' else 'DHT11_DAT'
                    assert b['net'] == expected
                    changed_pads.append(dict(reference=ref, pad=a['number'],
                                             old_net=a['net'], new_net=b['net']))
                    a['net'] = b['net']
                assert a == b, (ref, old_pad.GetNumber(), a, b)
        assert len(changed_pads) == 2

        original = {identity(t): copper(t) for t in before.GetTracks()}
        final = {identity(t): copper(t) for t in current.GetTracks()}
        assert len(original) == 387
        assert original.items() <= final.items(), 'Original copper changed or removed'
        added = {uid: data for uid, data in final.items() if uid not in original}
        kinds = Counter(data['kind'] for data in added.values())
        assert kinds == {'track':74, 'via':6}, kinds
        allowed = {'DHT11_DAT','WATER_ADC','3V3','HC_TRIG','TOF1_SDA','TOF1_SCL','GND'}
        assert all(t['net'] in allowed for t in added.values())
        added_by_net = Counter(t['net'] for t in added.values())

        for section in ('general','layers','setup'):
            assert child(before_tree, section) == child(after_tree, section), section
        old_edges = [e for e in children(before_tree,'gr_line') if child(e,'layer')[1]=='Edge.Cuts']
        new_edges = [e for e in children(after_tree,'gr_line') if child(e,'layer')[1]=='Edge.Cuts']
        assert old_edges == new_edges and len(old_edges) == 8
        old_rules = before_project['board']['design_settings']
        new_rules = after_project['board']['design_settings']
        assert old_rules['rules'] == new_rules['rules'], 'R2 DRC minima changed'
        assert old_rules['rule_severities'] == new_rules['rule_severities'], 'R2 rule severity changed'
        # KiCad 10 normalizes absent disabled-teardrop metadata on save.
        for entry in old_rules['teardrop_parameters']:
            entry.setdefault('td_enabled',False)
        assert old_rules == new_rules, 'R2 design settings changed beyond metadata normalization'
        assert not new_rules['drc_exclusions']
        assert before_project['erc'] == after_project['erc']
        assert not after_project['erc']['erc_exclusions']

    d = json.loads((REPORT/'final_drc.json').read_text())
    e = json.loads((REPORT/'final_erc.json').read_text())
    assert not d['violations'] and not d['unconnected_items'] and not d['schematic_parity']
    assert all(not sheet['violations'] for sheet in e['sheets'])
    assert d['kicad_version'] == '10.0.8' and e['kicad_version'] == '10.0.8'
    tree = ET.parse(REPORT/'final_netlist.xml')
    expected = {name: set(map(tuple,pins)) for name,pins in contract['nets'].items()}
    actual = {}
    for net in tree.findall('./nets/net'):
        name = net.attrib['name']
        nodes = {(n.attrib['ref'], n.attrib['pin']) for n in net.findall('node')}
        if not name.startswith('unconnected-'):
            actual[name] = nodes
    assert actual == expected, ('Native netlist differs from contract',actual.keys() ^ expected.keys())
    assert len(actual) == 35
    pads = [p for f in current.GetFootprints() for p in f.Pads()]
    for ref, data in contract['components'].items():
        fp = new_fps[ref]
        by_number = {p.GetNumber():p for p in fp.Pads() if p.GetNumber()}
        for number, net in data['pins'].items():
            actual_net = by_number[number].GetNetname()
            assert actual_net == net if net else actual_net.startswith('unconnected-'), (ref,number,actual_net,net)
    socket_report = {}
    for ref, data in NEW.items():
        fp = new_fps[ref]
        ordered = sorted(fp.Pads(), key=lambda p:int(p.GetNumber()))
        assert fp.GetOrientationDegrees() == 0
        for i,p in enumerate(ordered):
            assert vec(p.GetSize()) == [2000000,2000000]
            assert vec(p.GetDrillSize()) == [1100000,1100000]
            if i:
                prev = ordered[i-1]
                assert p.GetPosition().x-prev.GetPosition().x == 2540000
                assert p.GetPosition().y == prev.GetPosition().y
        socket_report[ref] = dict(position_mm=[P.ToMM(fp.GetPosition().x),P.ToMM(fp.GetPosition().y)],
                                rotation_degrees=0, pitch_mm=2.54, drill_mm=1.10,
                                pad_mm=[2,2], pins=contract['components'][ref]['pins'])
    assert len(pads) == 125
    via_count = sum(isinstance(t,P.PCB_VIA) for t in current.GetTracks())
    assert via_count == 57
    plated_pads = sum(p.GetAttribute()==P.PAD_ATTRIB_PTH for p in pads)
    npth_pads = sum(p.GetAttribute()==P.PAD_ATTRIB_NPTH for p in pads)
    assert plated_pads == 122 and npth_pads == 3
    assert new_fps['R5'].GetValue() == '15k'
    assert all(vec(p.GetDrillSize())==[1600000,1600000] for p in new_fps['D1'].Pads())
    assert contract['fabrication_revision']['existing_HC_preserved']
    assert not contract['fabrication_revision']['future_ToF3_implemented']
    assert contract['fabrication_revision']['production_firmware_integration'].startswith('DHT_WATER_MONITORING_BUILD_PASSED')

    sync_layout(current)
    contract['status'] = 'R3_BARE_PCB_NATIVE_CHECKS_PASSED_DHT_WATER_DEMO_TESTED_FULL_SYSTEM_UNVERIFIED'
    contract['fabrication_revision']['native_cad_validation'] = 'reports/expansion_r3_2026-10-31/native_cad_validation.json'
    contract_path.write_text(json.dumps(contract,ensure_ascii=False,indent=2)+'\n')
    sources = [NAME+'.kicad_pcb',NAME+'.kicad_sch',NAME+'.kicad_pro',
               'CarrierDraft.kicad_sym','design_contract.json','component_layout.json',
               'scripts/prepare_expansion_r3.py','scripts/verify_expansion_r3.py',
               'CarrierDraft.pretty/Socket_1x3_P2.54_Signal_VERIFY.kicad_mod',
               'CarrierDraft.pretty/Socket_1x6_P2.54_Signal_VERIFY.kicad_mod']
    report = dict(
        status='PASS_NATIVE_CAD_AND_CONTRACT_CHECKS',
        generated_utc=datetime.now(timezone.utc).isoformat(), kicad_version=P.Version(),
        baseline_zip_sha256=sha(backup),
        files={name:{'sha256':sha(ROOT/name),'bytes':(ROOT/name).stat().st_size} for name in sources},
        native_checks=dict(erc_violations=0,drc_violations=0,warnings=0,unconnected=0,
                           schematic_parity=0,individual_drc_exclusions=0,individual_erc_exclusions=0,
                           rule_configuration_unchanged_from_r2=True,
                           inherited_drc_ignored_checks=d['ignored_checks'],
                           inherited_erc_ignored_checks=e['ignored_checks']),
        netlist_contract=dict(functional_nets=35,components=26,all_pin_nets_match=True,
                              source='final_netlist.xml',sha256=sha(REPORT/'final_netlist.xml')),
        preserved_from_r2=dict(footprints=23,all_existing_positions_and_rotations=True,
                              all_existing_footprints_values_and_pad_geometry=True,
                              original_tracks_and_vias_unchanged=387,
                              original_power_copper_unchanged=True,
                              outline_layers_board_thickness_and_setup_unchanged=True,
                              intentional_nc_pad_changes=changed_pads),
        added_copper=dict(track_segments=74,vias=6,by_net=dict(added_by_net),
                          unrelated_5v_24v_motor_segments=0),
        counts=dict(component_pads=125,plated_component_holes=122,npth=3,
                    track_segments=410,vias=57,total_plated_holes=179,total_drill_holes=182),
        sockets=socket_report,
        firmware=dict(source_comparison_sha256=sha(REPORT/'firmware/source_comparison.json'),
                      built=True,hc_retained=True,third_tof_software_implemented=False),
        scope='DHT11/water independent breadboard demo passed. Native CAD checks and compiled R3 mapping verified; no new physical PCB exists for energization. Third ToF is an untested mutually exclusive hardware reservation.',
        remaining_assumptions=contract['pending_before_fabrication'])
    path = REPORT/'native_cad_validation.json'
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'report':str(path),
                      'pcb_sha256':sha(current_path),'contract_sha256':sha(contract_path)},indent=2))


if __name__ == '__main__':
    main()
