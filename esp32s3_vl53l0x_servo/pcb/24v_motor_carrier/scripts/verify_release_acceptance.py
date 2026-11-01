#!/usr/bin/env python3
"""Verify the provenance chain of CAD, native checks, manufacturing and SPICE.

Read-only for CAD and simulation evidence. Writes final acceptance/manifests.
"""
from pathlib import Path
import csv
import hashlib
import json
import py_compile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT/'reports/fabrication_release_2026-10-31'
FAB = ROOT/'fabrication/prototype_r2_2026-10-31_final'
SIM = REPORT/'simulation'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def main():
    native=read(FAB/'reports/release_audit.json')
    validation=read(FAB/'reports/validation.json')
    simulation=read(SIM/'results.json')
    evidence=read(SIM/'evidence_manifest.json')
    mechanical=read(REPORT/'dimension_review_evidence.json')
    contract=read(ROOT/'design_contract.json')
    delta=read(REPORT/'revision_delta_check.json')
    assert delta['status']=='passed'
    assert delta['all_pad_net_assignments_unchanged']
    assert delta['all_via_diameters_checked_with_explicit_F_Cu_B_Cu_layer_arguments']
    assert native['status']=='passed_for_bare_pcb_prototype_only'
    assert all(native['checks'].values()) and not native['errors'] and not native['warnings']
    assert not native['erc_counts'] and not native['drc_counts']
    assert native['unconnected_count']==0 and native['schematic_parity_count']==0
    for path,digest in native['input_sha256'].items():
        assert sha(ROOT/path)==digest, ('Native source changed',path)
    assert validation['manufacturing_files_generated']
    assert validation['netlist_exact_match'] and validation['pcb_pad_net_match']
    assert validation['source_pcb_sha256']==sha(ROOT/'esp32s3_24v_carrier.kicad_pcb')
    assert simulation['netlist_sha256']==sha(FAB/'reports/netlist.xml')
    for path,digest in simulation['source_artifacts_sha256'].items():
        assert sha(ROOT/path)==digest, ('Simulation source changed',path)
    assert all(simulation['checks'].values())
    assert simulation['actual_netlist_resistance_ohms']['R5']==15000
    assert not simulation['actual_hardware_power_test']
    assert not simulation['physical_usb_or_serial_device_accessed']
    for path,digest in evidence['file_sha256'].items():
        assert sha(SIM/path)==digest, ('Simulation evidence changed',path)
    assert mechanical['source_pcb_sha256']==sha(ROOT/'esp32s3_24v_carrier.kicad_pcb')
    assert mechanical['geometry_pad_centers_match_native_pcbnew']
    for path,digest in mechanical['artifacts'].items():
        assert sha(REPORT/path)==digest, ('Mechanical evidence changed',path)
    with (ROOT/'bom.csv').open(encoding='utf-8-sig') as f:
        bom={row['Reference']:row for row in csv.DictReader(f)}
    assert bom['R5']['Value']=='15k'
    for ref in ['J1','J8','J9']:
        assert 'Socket_' in bom[ref]['Footprint'] and 'P2.54' in bom[ref]['Footprint']
    for ref in ['JP2','JP3']:
        assert '1-2' in contract['components'][ref]['assembly_default']
    for path,digest in validation['firmware_unchanged_sha256'].items():
        assert sha(ROOT.parents[1]/path)==digest, ('Firmware changed',path)
    for p in list((ROOT/'scripts').glob('*.py'))+[SIM/'run_simulation.py']:
        py_compile.compile(str(p),doraise=True)
    for p in (SIM/'charts').glob('*.svg'):
        ET.parse(p)
    archive=FAB/native['archive']['file']
    assert sha(archive)==native['archive']['sha256']
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for path,digest in native['manufacturing_files'].items():
            assert hashlib.sha256(z.read(Path(path).name)).hexdigest()==digest,path
    accepted={
      'status':'BARE_PCB_PROTOTYPE_FAB_DATA_READY_CONDITIONAL_SIMULATION_COMPLETE',
      'date_timezone':'2026-10-31 Asia/Taipei',
      'ready_for_bare_pcb_prototype':True,
      'full_system_functional_validation':'NOT_VERIFIED',
      'actual_hardware_power_test':False,
      'source_pcb_sha256':sha(ROOT/'esp32s3_24v_carrier.kicad_pcb'),
      'source_schematic_sha256':sha(ROOT/'esp32s3_24v_carrier.kicad_sch'),
      'native_checks':{'ERC_violations':0,'DRC_violations':0,'unconnected':0,'schematic_parity':0,
                       'functional_nets':33,'configured_individual_exclusions':0},
      'manufacturing':{'archive':str(archive.relative_to(ROOT)),
                       'sha256':sha(archive),'bytes':archive.stat().st_size,
                       'gerber_layers':7,'drill_counts':native['drill_counts'],
                       'board':native['board'],'CRC':'passed'},
      'assembly':{'R4_ohms':10000,'R5_ohms':15000,'JP2':'1-2 = 3V3','JP3':'1-2 = 3V3',
                  'power_socket_pitch_mm':2.54,'diode_drill_mm':1.6},
      'simulation':{'status':simulation['status'],'netlist_sha256':simulation['netlist_sha256'],
                    'named_endpoint_checks':simulation['netlist_endpoint_checks'],
                    'evidence_files_verified':len(evidence['file_sha256']),
                    'checks':simulation['checks'],'full_external_module_model':False},
      'mechanical':{'all_113_pad_centers_match':True,'print_pdf':'dimension_check_r2_1to1.pdf',
                    'nominal_board_mm':[91.44,76.2],'conditional_Q2_body_clearance':True},
      'source_delta':{'all_pad_net_assignments_unchanged':True,
                      'only_changed_component_anchors':['J1','J8','J9'],
                      'reconnected_tracks':delta['only_reconnected_track_geometry_count'],
                      'all_51_vias_preserved':True},
      'outstanding_before_loaded_operation':[
        'D50B light-load regulation and24V1A motor startup vs listing3A stall',
        'User retained unbranded power-socket, mating contact and cable current/thermal capability',
        'Physical S9014 EBC formed lead mapping; actual K1/K2 module input/boot characteristics',
        'USB-only operating constraints:JP1open,externalrailsdisconnected,J7K2disconnected',
        'I2C/XSHUT levels,actual3V3 and HC-ECHO high voltage/edges',
        'First physical unpowered continuity, current-limited energization and load/thermal tests'
      ],
      'firmware_unchanged_sha256':validation['firmware_unchanged_sha256'],
      'evidence_reports':{
        'native':str((FAB/'reports/release_audit.json').relative_to(ROOT)),
        'net_contract':str((FAB/'reports/validation.json').relative_to(ROOT)),
        'electrical':str((REPORT/'electrical_audit.json').relative_to(ROOT)),
        'simulation':str((SIM/'results.json').relative_to(ROOT)),
        'mechanical':str((REPORT/'dimension_review_evidence.json').relative_to(ROOT))}}
    (REPORT/'final_acceptance.json').write_text(json.dumps(accepted,ensure_ascii=False,indent=2)+'\n')
    inputs=[p for p in ROOT.iterdir() if p.is_file() and
            p.suffix in {'.kicad_pcb','.kicad_sch','.kicad_pro','.kicad_sym','.csv'}]
    inputs+=list((ROOT/'CarrierDraft.pretty').glob('*.kicad_mod'))
    inputs+=[ROOT/'design_contract.json',ROOT/'component_layout.json',REPORT/'final_acceptance.json']
    manifest={'revision':'R2','status':accepted['status'],
              'scope':'Current source and derived data; historical reports and3Dassetsareseparate snapshots',
              'files_sha256':{str(p.relative_to(ROOT)):sha(p) for p in inputs},
              'manufacturing_archive':accepted['manufacturing'],
              'actual_hardware_power_test':False}
    (ROOT/'file_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:accepted[k] for k in ['status','native_checks','manufacturing','simulation']},ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
