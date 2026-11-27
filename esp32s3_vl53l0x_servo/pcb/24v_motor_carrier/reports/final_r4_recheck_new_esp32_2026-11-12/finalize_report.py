#!/usr/bin/env python3
"""Verify fresh CAD checks and actual new-board logs; freeze this report's evidence."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import re

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
PROJECT = REPO / 'examples/new_esp32_selftest'
R4 = REPO / 'firmware/r4_controller'
BACKUP = REPO / 'firmware_backups/2026-11-12-new-esp32-before-selftest'


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_hashes(root, mapping):
    for name, value in mapping.items():
        expected = value['sha256'] if isinstance(value, dict) else value
        if sha(root / name) != expected:
            raise RuntimeError('Hash mismatch: ' + str(root / name))


def main():
    baseline = read(HERE / 'baseline.json')
    # A later KiCad save changed only five JSON serialization values. Preserve
    # that user's current project file; require its separate fresh strict audit.
    pro_name = 'pcb/24v_motor_carrier/esp32s3_24v_carrier.kicad_pro'
    verify_hashes(REPO, {n: h for n, h in baseline['files_sha256'].items() if n != pro_name})
    serialization = read(HERE / 'project_serialization_recheck/result.json')
    assert all(serialization['checks'].values())
    assert sha(REPO / pro_name) == serialization['current_project_sha256']
    verify_hashes(HERE / 'project_serialization_recheck',
                  read(HERE / 'project_serialization_recheck/artifact_manifest.json')['files'])
    native = read(HERE / 'native/result.json')
    copper = read(HERE / 'copper/review_summary.json')
    for folder in ('native', 'copper', 'line_by_line'):
        artifact = read(HERE / folder / 'artifact_manifest.json')
        verify_hashes(HERE / folder, artifact.get('files', artifact.get('files_sha256', {})))
    if not all(native['checks'].values()) or not all(copper['checks'].values()):
        raise RuntimeError('Fresh PCB checks did not all pass')
    assert native['source_pcb_sha256'] == copper['current_pcb_sha256']
    assert native['fresh_netlist_sha256'] == copper['fresh_native_netlist_sha256']
    lines = read(HERE / 'line_by_line/line_audit.json')
    assert lines['status'] == 'PASS_ALL_NATIVE_CONDUCTORS_AND_51_NETS_CAD_ONLY'
    assert all(lines['coverage'].values())
    assert not lines['conductor_geometry_failures'] and not lines['orphan_or_wrong_net_Gerber_features']
    assert (lines['native_tracks'], lines['native_vias'], lines['functional_nets'], lines['intentional_NC']) == (430, 57, 34, 17)
    build = read(PROJECT / 'build_manifest.json')
    verify_hashes(PROJECT, build['files'])
    assert build['firmware_build_returncode'] == 0
    backup = read(BACKUP / 'manifest.json')
    assert backup['backup_verified_against_device'] and not backup['all_bytes_erased_FF']
    assert backup['flash_bytes'] == 0x1000000
    assert sha(BACKUP / backup['backup_file']) == backup['sha256']
    verify_hashes(BACKUP, backup['chunk_sha256'])
    erase = read(HERE / 'hardware/flash_execution.json')
    fix = read(HERE / 'hardware/console_fix_flash_execution.json')
    runtime = read(HERE / 'hardware/runtime_result.json')
    assert erase['erase_performed'] and erase['full_flash_erased_verified']
    assert erase['all_written_images_verified_against_device'] and fix['all_written_images_verified_against_device']
    assert all(c['returncode'] == 0 for c in erase['commands'] + fix['commands'])
    assert backup['device_mac'] == erase['device_mac'] == fix['device_mac'] == runtime['device_mac']
    assert erase['backup_sha256'] == backup['sha256']
    verify_hashes(PROJECT / 'build', fix['firmware_files_sha256'])
    assert runtime['firmware_files_sha256'] == fix['firmware_files_sha256']
    assert runtime['status'] == 'PASS_STANDALONE_ESP32_DIAGNOSTICS'
    app = PROJECT / 'build/esp32s3_new_board_selftest.bin'
    appended_image_hash = app.read_bytes()[-32:].hex()
    details = []
    for boot in runtime['boots']:
        assert boot['passed'] and boot['heartbeats_monotonic']
        text = (HERE / 'hardware' / boot['serial_log']).read_text(errors='replace')
        text = re.sub(r'\x1b\[[0-9;]*m', '', text)
        assert len(re.findall('SELFTEST SUMMARY passed=11 failed=0 overall=PASS', text)) == 1
        assert len(re.findall(r'SELFTEST PASS \w+', text)) == 11
        assert 'SELFTEST FAIL' not in text
        assert 'image_sha256=' + appended_image_hash + ' status=ESP_OK' in text
        assert 'logical=16777216 physical=16777216' in text
        assert 'PSRAM initialized=1 detected_bytes=8388608' in text
        beats = re.findall(r'HEARTBEAT n=(\d+) uptime_ms=(\d+) internal_free=(\d+) psram_free=(\d+)', text)
        assert len(beats) == boot['heartbeat_count']
        details.append({'boot': boot['index'], 'test_passes': 11, 'test_failures': 0,
                        'capture_seconds': boot['capture_seconds'], 'heartbeats': len(beats),
                        'internal_heap_min_max': [min(int(b[2]) for b in beats), max(int(b[2]) for b in beats)],
                        'psram_heap_min_max': [min(int(b[3]) for b in beats), max(int(b[3]) for b in beats)]})
    assert len(details) == 2
    r4build = read(R4 / 'build_manifest.json')
    verify_hashes(R4, r4build['files_sha256'])
    independent = read(R4 / 'reports/independent_review.json')
    verify_hashes(R4, independent['source_sha256'])
    assert not independent['blocking_findings'] and all(c['pass'] for c in independent['checks'])
    verify_hashes(REPO, read(R4 / 'legacy_source_baseline.json')['files_sha256'])
    assert r4build['firmware_build_returncode'] == 0
    r4flash = read(HERE / 'hardware/r4_flash_execution.json')
    r4runtime = read(HERE / 'hardware/r4_runtime_result.json')
    assert r4flash['all_written_images_verified_against_device']
    assert all(c['returncode'] == 0 for c in r4flash['commands'])
    assert r4flash['commands'][0]['log'] == 'r4_identity_before_write.log'
    assert r4flash['build_manifest_sha256'] == sha(R4 / 'build_manifest.json')
    assert r4flash['independent_review_sha256'] == sha(R4 / 'reports/independent_review.json')
    assert r4flash['firmware_files_sha256'] == r4build['flash_files_sha256'] == r4runtime['firmware_files_sha256']
    assert r4flash['device_mac'] == r4runtime['device_mac'] == runtime['device_mac']
    assert r4runtime['status'] == 'PASS_R4_BARE_ESP32_MISSING_PERIPHERALS_FAIL_CLOSED'
    assert len(r4runtime['boots']) == 2 and all(b['passed'] and all(b['checks'].values()) for b in r4runtime['boots'])
    for boot in r4runtime['boots']:
        log = (HERE / 'hardware' / boot['serial_log']).read_text(errors='replace')
        assert 'relays=ON' not in log and log.count('R4_BOOT_READY') == 1
        assert len(re.findall(r'HEARTBEAT n=', log)) == boot['heartbeat_count']
    release = R4 / 'release/4.0.0-test100'
    verify_hashes(release, read(release / 'manifest.json')['files_sha256'])
    verify_hashes(release, r4build['flash_files_sha256'])
    result = {'status': 'PASS_FRESH_PCB_LINE_CHECKS_AND_R4_FIRMWARE_BARE_ESP32_TEST_ONLY',
              'completed_utc': datetime.now(timezone.utc).isoformat(),
              'source_PCB_and_original_application_unchanged': True,
              'project_file_only_serialization_changed_and_rechecked': serialization['exact_json_differences'],
              'PCB_design_checks': native['native_counts'], 'pin_counts': native['counts'],
              'no_factory_copper_opens_or_shorts': copper['checks']['no_opens_or_shorts'],
              'line_by_line': {'tracks': 430, 'vias': 57, 'functional_nets': 34, 'NC_nets': 17,
                               'Gerber_features': 792, 'all_passed': True},
              'physical_ESP32_test': True, 'physical_carrier_PCB_test': False,
              'external_modules_tested': False, 'whole_system_ready_claim': False,
              'device': {'chip': 'ESP32-S3 rev0.2', 'flash_bytes': 16777216,
                         'PSRAM_bytes': 8388608, 'mac': runtime['device_mac'],
                         'same_44_pin_development_board_as_original': 'user confirmed, not physically measured'},
              'original_flash_backup_sha256': backup['sha256'],
              'old_flash_non_erased_bytes': backup['non_erased_bytes'],
              'full_flash_erased_and_verified': True, 'diagnostic_firmware_written_and_verified': True,
              'diagnostic_app_sha256': sha(app), 'runtime_image_hash': appended_image_hash,
              'firmware_left_on_device': 'esp32s3_r4_four_tof_controller 4.0.0-test100',
              'R4_build_and_flash_verified': True,
              'R4_app_sha256': r4build['app_sha256'],
              'R4_host_tests': {'control_assertions': 657, 'bank_mock_scenarios': 19, 'driver_resource_scenarios': 12},
              'R4_bare_ESP32_runtime': r4runtime,
              'R4_policy': {'all_four_valid': True, 'distance_mm': '0 < distance < 100 for all four',
                            'start_complete_cycles': 3, 'stale_after_ms': 500, 'supervisor_interval_ms': 10},
              'boots': details, 'physical_power_cycle_test': False,
              'previous_188_circuit_simulations': 'Frozen evidence hashes checked; not rerun because CAD unchanged',
              'remaining': ['Physical four-sensor integration and actual LCD/DHT/water operation',
                            'Actual PCB assembly/continuity/rails and GPIO loopback',
                            '3V3 load margin, I2C/XSHUT actual pullups and cable effects',
                            'Relay input levels/reset behavior and transistor real pin order',
                            '24V1A supply vs motor startup/stall, socket/contact/cable current and thermal limits']}
    (HERE / 'final_result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    covered = {str(p.relative_to(HERE)): sha(p) for p in sorted(HERE.rglob('*'))
               if p.is_file() and '__pycache__' not in p.parts and p.name != 'evidence_manifest.json'
               and p.suffix not in ('.pyc', '.lck')}
    manifest = {'files_sha256': covered, 'diagnostic_build_manifest_sha256': sha(PROJECT / 'build_manifest.json'),
                'R4_build_manifest_sha256': sha(R4 / 'build_manifest.json'),
                'R4_independent_review_sha256': sha(R4 / 'reports/independent_review.json'),
                'R4_release_manifest_sha256': sha(release / 'manifest.json'),
                'R4_deployment_readme_sha256': sha(R4 / 'DEPLOYMENT.md'),
                'original_flash_backup_manifest_sha256': sha(BACKUP / 'manifest.json'),
                'original_flash_backup_sha256': backup['sha256']}
    (HERE / 'evidence_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    verify_hashes(HERE, covered)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
