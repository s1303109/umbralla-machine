#!/usr/bin/env python3
"""Write the authorized isolated R4 app, guarding the chip identity before writes."""
from pathlib import Path
import hashlib
import json
import subprocess
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
PROJECT = REPO / 'firmware/r4_controller'
BUILD = PROJECT / 'build'
MAC = '98:88:e0:14:74:78'
PYTHON = '/opt/esp/python_env/idf5.5_py3.12_env/bin/python'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    out = HERE / 'r4_flash_execution.json'
    if out.exists():
        raise RuntimeError('Refusing automatic repeat of R4 flash')
    manifest = json.loads((PROJECT / 'build_manifest.json').read_text())
    assert manifest['firmware_build_returncode'] == 0
    for name, expected in manifest['files_sha256'].items():
        assert sha(PROJECT / name) == expected, name
    review = json.loads((PROJECT / 'reports/independent_review.json').read_text())
    assert not review['blocking_findings'] and all(item['pass'] for item in review['checks'])
    for name, expected in review['source_sha256'].items():
        assert sha(PROJECT / name) == expected, name
    baseline = json.loads((PROJECT / 'legacy_source_baseline.json').read_text())
    for name, expected in baseline['files_sha256'].items():
        assert sha(REPO / name) == expected, name
    runtime = json.loads((HERE / 'runtime_result.json').read_text())
    assert runtime['status'] == 'PASS_STANDALONE_ESP32_DIAGNOSTICS'
    assert runtime['device_mac'] == MAC
    native = json.loads((HERE.parent / 'native/result.json').read_text())
    assert all(native['checks'].values())
    assert sha(REPO / 'pcb/24v_motor_carrier/esp32s3_24v_carrier.kicad_pcb') == native['source_pcb_sha256']
    args = json.loads((BUILD / 'flasher_args.json').read_text())
    assert args['flash_settings'] == {'flash_mode': 'dio', 'flash_size': '16MB', 'flash_freq': '40m'}
    pairs = [item for offset, name in sorted(args['flash_files'].items(), key=lambda x: int(x[0], 0))
             for item in (offset, str(BUILD / name))]
    record = {'device_mac': MAC, 'user_authorized_R4_control_firmware': True,
              'old_working_ESP32_not_connected_or_written': True,
              'original_full_backup_and_erase': 'flash_execution.json',
              'additional_full_chip_erase': False,
              'firmware_version': manifest['version'],
              'build_manifest_sha256': sha(PROJECT / 'build_manifest.json'),
              'independent_review_sha256': sha(PROJECT / 'reports/independent_review.json'),
              'firmware_files_sha256': manifest['flash_files_sha256'], 'commands': []}
    for name, tail in [('r4_identity_before_write', ['chip_id']),
                       ('r4_write', ['write_flash'] + args['write_flash_args'] + pairs),
                       ('r4_verify', ['verify_flash'] + pairs)]:
        command = [PYTHON, '-m', 'esptool', '--chip', 'esp32s3', '--port', '/dev/ttyACM0',
                   '--baud', '2000000', '--after', 'no_reset'] + tail
        started = time.monotonic()
        log = HERE / (name + '.log')
        with log.open('w') as stream:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=180)
        record['commands'].append({'command': command, 'returncode': result.returncode,
                                   'log': log.name, 'elapsed_seconds': time.monotonic() - started})
        out.write_text(json.dumps(record, indent=2) + '\n')
        if result.returncode or MAC not in log.read_text():
            raise RuntimeError('Command failed or identity mismatch: ' + name)
        print(name + ': complete', flush=True)
    record['all_written_images_verified_against_device'] = True
    record['status'] = 'R4_FLASH_VERIFIED_AWAITING_RUNTIME'
    out.write_text(json.dumps(record, indent=2) + '\n')

if __name__ == '__main__':
    main()
