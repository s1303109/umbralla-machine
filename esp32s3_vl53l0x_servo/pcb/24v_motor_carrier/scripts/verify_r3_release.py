#!/usr/bin/env python3
"""Join frozen R3 manufacturing, firmware and hardware evidence.

Does not edit CAD, compile/flash firmware or access a serial port. Writes only
the final acceptance report and root manifest after every check passes.
"""
from datetime import datetime, timezone
from pathlib import Path
import csv
import hashlib
import json
import py_compile
import re
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
REPORT = ROOT / 'reports/expansion_r3_2026-10-31'
FAB = ROOT / 'fabrication/prototype_r3_2026-10-31_final'
SIM = REPORT / 'simulation'
MECH = REPORT / 'mechanical'
FINAL = REPORT / 'final_acceptance.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def check_hashes(base, entries):
    for name, info in entries.items():
        digest = info['sha256'] if isinstance(info, dict) else info
        assert sha(base / name) == digest, f'Changed evidence: {base / name}'


def local_links(path):
    text = path.read_text()
    if path.suffix == '.html':
        links = re.findall(r'(?:href|src)=[\"\']([^\"\']+)', text)
    else:
        links = re.findall(r'(?<!!)\[[^\]]*\]\(([^)]+)\)', text)
    checked = 0
    for raw in links:
        raw = raw.strip('<>')
        url = urlsplit(raw)
        if url.scheme or url.netloc or not url.path:
            continue
        target = unquote(url.path)
        target = re.sub(r':\d+$', '', target)
        resolved = (path.parent / target).resolve()
        # The report may link to this command's output on its first invocation.
        assert resolved == FINAL or resolved.exists(), (path, raw)
        checked += 1
    return checked


def main():
    native = read(FAB / 'reports/release_audit.json')
    validation = read(FAB / 'reports/validation.json')
    delta = read(REPORT / 'native_cad_validation.json')
    contract = read(ROOT / 'design_contract.json')
    frozen = read(REPORT / 'contract_frozen.json')
    firmware = read(REPORT / 'firmware/source_comparison.json')
    runtime = read(REPORT / 'integrated_runtime_result.json')
    hardware = read(REPORT / 'hardware_test_result.json')
    mechanical = read(MECH / 'dimension_review_evidence.json')
    simulation = read(SIM / 'results.json')
    evidence = read(SIM / 'evidence_manifest.json')

    assert sha(ROOT / 'design_contract.json') == frozen['contract_sha256']
    assert sha(ROOT / 'esp32s3_24v_carrier.kicad_pcb') == frozen['pcb_sha256']
    assert sha(ROOT / 'esp32s3_24v_carrier.kicad_sch') == frozen['schematic_sha256']
    assert native['status'] == 'passed_for_bare_pcb_prototype_only'
    assert all(native['checks'].values())
    assert not native['errors'] and not native['warnings']
    assert not native['erc_counts'] and not native['drc_counts']
    assert all(command['returncode'] == 0 for command in native['commands'])
    assert not native['configured_drc_exclusions'] and not native['configured_erc_exclusions']
    assert native['unconnected_count'] == native['schematic_parity_count'] == 0
    check_hashes(ROOT, native['input_sha256'])
    check_hashes(FAB / 'source_snapshot', native['input_sha256'])
    erc = read(FAB / 'reports/erc.json')
    drc = read(FAB / 'reports/drc.json')
    assert all(not sheet['violations'] for sheet in erc['sheets'])
    assert not drc['violations'] and not drc['unconnected_items'] and not drc['schematic_parity']
    assert validation['netlist_exact_match'] and validation['pcb_pad_net_match']
    assert validation['manufacturing_files_generated']
    assert validation['source_pcb_sha256'] == frozen['pcb_sha256']
    assert validation['source_schematic_sha256'] == frozen['schematic_sha256']
    assert validation['functional_nets'] == len(contract['nets']) == 35
    assert validation['footprints'] == 26

    netlist = ET.parse(FAB / 'reports/netlist.xml').getroot()
    actual_nets = {
        node.attrib['name']: sorted((n.attrib['ref'], n.attrib['pin']) for n in node.findall('node'))
        for node in netlist.findall('./nets/net')
        if not node.attrib['name'].startswith('unconnected-')
    }
    expected_nets = {name: sorted(map(tuple, pins)) for name, pins in contract['nets'].items()}
    assert actual_nets == expected_nets
    pins = {'J10': ['3V3', 'DHT11_DAT', 'GND'],
            'J11': ['WATER_ADC', '3V3', 'GND'],
            'J12': ['3V3', 'GND', 'TOF1_SCL', 'TOF1_SDA', None, 'HC_TRIG']}
    for ref, signals in pins.items():
        assert contract['components'][ref]['pins'] == {str(i): n for i, n in enumerate(signals, 1)}
    with (ROOT / 'connector_pinout.csv').open(encoding='utf-8-sig') as f:
        csv_pins = {(r['Reference'], r['Pad']): r['Signal'] for r in csv.DictReader(f)}
    for ref, signals in pins.items():
        for i, signal in enumerate(signals, 1):
            assert csv_pins[(ref, str(i))] == (signal or 'NC')
    with (ROOT / 'bom.csv').open(encoding='utf-8-sig') as f:
        bom = {r['Reference']: r for r in csv.DictReader(f)}
    assert bom['R4']['Value'] == '10k' and bom['R5']['Value'] == '15k'
    for ref in ['J1', 'J8', 'J9', 'J10', 'J11', 'J12']:
        assert 'Socket_' in bom[ref]['Footprint'] and 'P2.54' in bom[ref]['Footprint']
    for ref in ['JP2', 'JP3']:
        assert '1-2' in contract['components'][ref]['assembly_default']

    check_hashes(ROOT, {k: v for k, v in delta['files'].items() if k != 'design_contract.json'})
    assert delta['status'] == 'PASS_NATIVE_CAD_AND_CONTRACT_CHECKS'
    preserved = delta['preserved_from_r2']
    assert preserved['footprints'] == 23 and preserved['original_tracks_and_vias_unchanged'] == 387
    for key in ['all_existing_positions_and_rotations', 'all_existing_footprints_values_and_pad_geometry',
                'original_power_copper_unchanged', 'outline_layers_board_thickness_and_setup_unchanged']:
        assert preserved[key]
    assert delta['added_copper']['track_segments'] == 74 and delta['added_copper']['vias'] == 6
    assert delta['added_copper']['unrelated_5v_24v_motor_segments'] == 0
    assert sha(REPORT / 'source_before_r3.zip') == delta['baseline_zip_sha256']
    assert delta['firmware']['source_comparison_sha256'] == sha(REPORT / 'firmware/source_comparison.json')

    for name, info in contract['sources'].items():
        if isinstance(info, dict) and 'sha256' in info:
            assert sha(PROJECT / name) == info['sha256'], name
    check_hashes(PROJECT, firmware['files'])
    check_hashes(PROJECT, validation['firmware_source_sha256'])
    assert firmware['gpio1_pwm_removed'] and firmware['thresholds_and_hc_relay_pins_unchanged']
    assert firmware['lcd_source_unchanged'] and not firmware['compiler_warning_error_lines']
    assert runtime['formal_firmware_flashed']
    assert runtime['app_sha256'] == sha(PROJECT / 'build/esp32s3_vl53l0x_servo.bin')
    assert runtime['hc_sr04_retained'] and not runtime['future_tof3_software_enabled']
    assert runtime['lcd_initialized_from_log'] and runtime['lcd_visual_and_live_values_confirmed_by_user']
    assert runtime['valid_three_distance_cycles'] == 251
    assert runtime['dht_valid_count'] == runtime['water_valid_count'] == 16
    assert not runtime['errors'] and runtime['relay_state_observed'] == ['OFF']
    assert not runtime['physical_motor_relay_or_mains_load_tested'] and not runtime['pcb_physical_power_test']
    check_hashes(PROJECT, runtime['capture_sha256'])
    assert sha(REPORT / 'firmware/hardware_flash.log') == runtime['flash_log_sha256']
    assert (REPORT / 'firmware/hardware_flash.log').read_text().count('Hash of data verified.') == 3

    assert hardware['actual_serial_device_accessed'] and hardware['actual_demo_flashed']
    assert hardware['dht_total_valid'] == 68 and hardware['dht_error_count'] == 0
    assert not hardware['pcb_energized'] and not hardware['motor_or_mains_tested']
    assert not hardware['future_tof3_tested']
    assert set(hardware['phases']) == {'dry', 'half_immersed', 'deeper_immersed', 'wiped_dry_return'}
    hw_base = PROJECT / 'examples/expansion_breadboard/reports/hardware_2026-10-31'
    for name, phase in hardware['phases'].items():
        assert phase['physical_condition_confirmed_by_user'] and not phase['errors']
        assert phase['dht_valid_count'] == phase['water_count'] == 17
        check_hashes(hw_base / name, phase['files'])
    phases = hardware['phases']
    assert phases['dry']['water_raw']['max'] == phases['wiped_dry_return']['water_raw']['max'] == 0
    assert phases['half_immersed']['water_raw']['min'] > 0
    assert phases['deeper_immersed']['water_raw']['min'] > phases['half_immersed']['water_raw']['max']
    wiring_verification = read(PROJECT / 'docs/wiring/expansion_breadboard/verification.json')
    check_hashes(PROJECT, wiring_verification['evidence'])
    check_hashes(PROJECT, wiring_verification['files'])
    backup = PROJECT / 'firmware_backups/2026-10-31-expansion-demo-182147'
    backup_info = read(backup / 'manifest.json')
    check_hashes(backup, backup_info['files'])
    assert backup_info['restore_requires_water_S_disconnected']
    assert backup_info['extended_for_formal_image']['restores_all_regions_overwritten_in_this_session']
    assert (backup / 'original-before-demo-entire-overwrite-region.bin').read_bytes() == (
        (backup / 'flash-before-demo-0x00000-0x10ffff.bin').read_bytes() +
        (backup / 'original-tail-preserved-before-formal.bin').read_bytes())

    assert mechanical['source_pcb_sha256'] == frozen['pcb_sha256']
    assert mechanical['geometry_pad_centers_match_native_pcbnew'] and mechanical['native_pcb_pad_count'] == 125
    assert mechanical['new_socket_refs'] == ['J10', 'J11', 'J12']
    assert not mechanical['new_socket_F_Fab_overlap_pairs']
    for socket in mechanical['new_socket_checks']:
        assert all(p == 2.54 for p in socket['pitch_mm'])
        assert socket['pad_mm'] == [2, 2] and socket['drill_mm'] == 1.1
    assert all(abs(a-b) < .001 for a, b in zip(mechanical['pdf_verified_page_mm'], [297, 210]))
    assert all(abs(v-100) < .001 for v in mechanical['pdf_verified_100mm_ruler_lengths_mm'])
    check_hashes(MECH, mechanical['artifacts'])
    assert simulation['netlist_sha256'] == evidence['source_netlist_sha256'] == sha(FAB / 'reports/netlist.xml')
    assert simulation['native_export_audit_sha256'] == sha(FAB / 'reports/release_audit.json')
    assert simulation['native_export_cad_source_match'] and all(simulation['checks'].values())
    assert simulation['netlist_endpoint_checks'] == 34
    assert simulation['r3_external_interfaces']['J12_INT_pad5_intentionally_unconnected']
    assert simulation['actual_netlist_resistance_ohms']['R5'] == 15000
    assert not simulation['physical_new_pcb_fabricated_or_powered']
    check_hashes(ROOT, simulation['source_artifacts_sha256'])
    check_hashes(ROOT, evidence['source_artifacts_sha256'])
    check_hashes(SIM, evidence['file_sha256'])

    archive = FAB / native['archive']['file']
    assert sha(archive) == native['archive']['sha256']
    assert archive.stat().st_size == native['archive']['bytes']
    assert native['drill_counts'] == {'plated': 179, 'nonplated': 3, 'total': 182}
    assert len(native['gerbers']) == 7
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for name, digest in native['manufacturing_files'].items():
            assert sha(FAB / name) == digest
            assert hashlib.sha256(z.read(Path(name).name)).hexdigest() == digest
    r2_archive = ROOT / 'fabrication/prototype_r2_2026-10-31_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip'
    assert sha(r2_archive) == 'd569c772b5388361ad2c222b362f364cf1097b6f1efaeaba1fdf1e62254a78ea'

    documents = [ROOT / 'README.md', REPORT / 'README.md', REPORT / 'first_powerup_checklist.md',
                 MECH / 'README.md', SIM / 'README.md', ROOT / 'visualization3d/gallery.html',
                 PROJECT / 'docs/wiring/expansion_breadboard/README.md',
                 PROJECT / 'examples/expansion_breadboard/hardware_tests_README.md']
    link_count = sum(local_links(p) for p in documents)
    for p in list((SIM / 'charts').glob('*.svg')) + list(MECH.glob('*.svg')):
        ET.parse(p)
    for p in [Path(__file__), ROOT / 'scripts/check_project.py', ROOT / 'scripts/release_prototype.py',
              SIM / 'run_simulation.py', PROJECT / 'examples/expansion_breadboard/tools/capture_hardware.py']:
        py_compile.compile(str(p), doraise=True)

    accepted = {
        'status': 'R3_BARE_PCB_PROTOTYPE_READY_BREADBOARD_INPUTS_AND_LCD_CONFIRMED',
        'generated_utc': datetime.now(timezone.utc).isoformat(),
        'ready_for_bare_pcb_prototype': True,
        'physical_new_pcb_fabricated_or_powered': False,
        'full_system_loaded_validation': 'NOT_VERIFIED',
        'actual_breadboard_inputs_tested': True,
        'integrated_firmware_flashed': True,
        'lcd_and_live_values_confirmed_by_user': True,
        'source_pcb_sha256': frozen['pcb_sha256'],
        'source_schematic_sha256': frozen['schematic_sha256'],
        'design_contract_sha256': frozen['contract_sha256'],
        'native_checks': {'ERC_violations': 0, 'DRC_violations': 0, 'warnings': 0,
                          'unconnected': 0, 'schematic_parity': 0, 'functional_nets': 35,
                          'configured_individual_exclusions': 0,
                          'inherited_ignored_rules': native['configured_ignored_drc_rules']},
        'manufacturing': {'archive': str(archive.relative_to(ROOT)), 'sha256': sha(archive),
                          'bytes': archive.stat().st_size, 'gerber_layers': 7,
                          'drill_counts': native['drill_counts'], 'board': native['board'], 'CRC': 'passed'},
        'interfaces': {ref: {'pins_1_to_n': signals, 'pitch_mm': 2.54, 'drill_mm': 1.1}
                       for ref, signals in pins.items()},
        'current_firmware': {'app_sha256': runtime['app_sha256'], 'HC_SR04_retained': True,
                             'DHT11_GPIO': 42, 'water_ADC_GPIO': 1, 'GPIO1_PWM_removed': True,
                             'DHT_water_used_for_relay_control': False, 'future_ToF3_enabled': False,
                             'valid_three_distance_cycles': 251, 'valid_DHT_and_water_samples_each': 16,
                             'observed_relay_states': ['OFF'], 'physical_load_actuation_tested': False},
        'hardware': {'four_phases': ['dry', 'half_immersed', 'deeper_immersed', 'wiped_dry_return'],
                     'valid_DHT_samples': 68, 'errors': 0,
                     'scope': 'User-confirmed breadboard input states, not the manufactured carrier or loads'},
        'source_delta': preserved,
        'contract_metadata_followup': {
            'earlier_native_audit_contract_sha256': delta['files']['design_contract.json']['sha256'],
            'final_contract_sha256': frozen['contract_sha256'],
            'explanation': 'Runtime acceptance/status metadata was finalized after the native CAD audit. CAD hashes and all named net endpoints remain identical; current contract was independently matched to the final native netlist above.'},
        'simulation': {'named_endpoint_checks': 34, 'assertions_passed': len(simulation['checks']),
                       'evidence_files_verified': len(evidence['file_sha256']), 'conditional_models_only': True,
                       'netlist_sha256': simulation['netlist_sha256']},
        'mechanical': {'pad_centers_verified': 125, 'new_socket_nominal_envelopes_clear': True,
                       'actual_unbranded_socket_housing_fit': 'PENDING_PHYSICAL_DRY_FIT',
                       'print_pdf': 'mechanical/dimension_check_r3_1to1.pdf'},
        'documents_local_links_checked': link_count,
        'remaining_before_loaded_operation': [
            'Manufactured PCB unpowered continuity, current-limited first power and actual rail measurements',
            'Retained unknown-brand power sockets, mating contacts, cables current/temperature capability',
            'Physical S9014 EBC mapping and actual K1/K2 module input/current/boot behavior',
            'D50B light-load regulation and 24V1A supply vs motor startup/stall demand',
            'Relay DC load rating, flyback transient/thermal and protection under actual load',
            'Third ToF is only a reservation; leave J12 empty with current HC firmware. HC and ToF3 share GPIO5 and are mutually exclusive.',
            'Water readings are ADC counts, not calibrated liquid height; long-term electrode behavior is unqualified'],
        'evidence_reports_sha256': {
            str(p.relative_to(ROOT)): sha(p) for p in [
                FAB / 'reports/release_audit.json', FAB / 'reports/validation.json',
                REPORT / 'native_cad_validation.json', REPORT / 'hardware_test_result.json',
                REPORT / 'integrated_runtime_result.json', REPORT / 'firmware/source_comparison.json',
                MECH / 'dimension_review_evidence.json', SIM / 'results.json', SIM / 'evidence_manifest.json']}}
    FINAL.write_text(json.dumps(accepted, ensure_ascii=False, indent=2) + '\n')
    inputs = [p for p in ROOT.iterdir() if p.is_file() and p.suffix in
              {'.kicad_pcb', '.kicad_sch', '.kicad_pro', '.kicad_sym', '.csv'}]
    inputs += list((ROOT / 'CarrierDraft.pretty').glob('*.kicad_mod'))
    inputs += [ROOT / 'design_contract.json', ROOT / 'component_layout.json', FINAL, Path(__file__)]
    inputs += [p for p in documents if p.is_relative_to(ROOT)]
    manifest = {'revision': 'R3', 'status': accepted['status'],
                'scope': 'Current R3 inputs, manufacturing and evidence; older R2 and 3D files are historical snapshots.',
                'files_sha256': {str(p.relative_to(ROOT)): sha(p) for p in sorted(set(inputs))},
                'project_files_sha256': {name: info['sha256'] for name, info in firmware['files'].items()},
                'project_documents_sha256': {str(p.relative_to(PROJECT)): sha(p)
                                             for p in documents if not p.is_relative_to(ROOT)},
                'manufacturing_archive': accepted['manufacturing'],
                'actual_breadboard_inputs_tested': True, 'lcd_recovery_confirmed_by_user': True,
                'physical_new_pcb_fabricated_or_powered': False, 'physical_load_tested': False}
    (ROOT / 'file_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: accepted[k] for k in ['status', 'native_checks', 'manufacturing', 'simulation']},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
