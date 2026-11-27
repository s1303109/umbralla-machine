#!/usr/bin/env python3
"""Write the user-authorized standalone diagnostic to the identified new board.

Requires the complete verified pre-write backup and fresh PCB checks to exist.
No eFuse writes, and no changes to the original application project.
"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
REPORT = HERE.parent
BACKUP = REPO / 'firmware_backups/2026-11-12-new-esp32-before-selftest'
BUILD = REPO / 'examples/new_esp32_selftest/build'
MAC = '98:88:e0:14:74:78'
PYTHON = '/opt/esp/python_env/idf5.5_py3.12_env/bin/python'
BASE = [PYTHON, '-m', 'esptool', '--chip', 'esp32s3', '--port', '/dev/ttyACM0',
        '--baud', '2000000', '--after', 'no_reset']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    output = HERE / 'flash_execution.json'
    if output.exists():
        raise RuntimeError('Refusing automatic repeat of a recorded flash operation')
    record = {'device_mac': MAC, 'commands': [], 'erase_performed': False,
              'firmware': 'standalone diagnostic only; not R4 production application',
              'physical_PCB_or_peripheral_test': False}

    def run(name, args):
        command = BASE + args
        log = HERE / (name + '.log')
        started = time.monotonic()
        with log.open('w') as stream:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=240)
        record['commands'].append({'command': command, 'returncode': result.returncode,
                                   'log': log.name, 'elapsed_s': time.monotonic() - started})
        output.write_text(json.dumps(record, indent=2) + '\n')
        if result.returncode or MAC not in log.read_text():
            raise RuntimeError('Command failed or device identity changed: ' + name)
        print(name + ': complete', flush=True)
        return log.read_text()

    backup = json.loads((BACKUP / 'manifest.json').read_text())
    assert backup['device_mac'] == MAC and backup['backup_verified_against_device']
    assert backup['flash_bytes'] == 0x1000000
    assert sha(BACKUP / backup['backup_file']) == backup['sha256']
    native = json.loads((REPORT / 'native/result.json').read_text())
    copper = json.loads((REPORT / 'copper/review_summary.json').read_text())
    assert all(native['checks'].values()) and all(copper['checks'].values())
    assert sha(REPO / 'pcb/24v_motor_carrier/esp32s3_24v_carrier.kicad_pcb') == native['source_pcb_sha256']
    args = json.loads((BUILD / 'flasher_args.json').read_text())
    assert args['flash_settings'] == {'flash_mode': 'dio', 'flash_size': '16MB', 'flash_freq': '40m'}
    image = BUILD / 'esp32s3_new_board_selftest.bin'
    assert sha(image) == '1ea2782cff945bedf69167c1bbab47d9769558eb4e7b7d3262cb8020c1933fc0'
    assert set(args['flash_files']) == {'0x0', '0x8000', '0x10000'}
    record['backup_sha256'] = backup['sha256']
    record['firmware_files_sha256'] = {n: sha(BUILD / n) for n in args['flash_files'].values()}
    security = run('prewrite_security', ['get_security_info'])
    assert 'Secure Boot: Disabled' in security and 'Flash Encryption: Disabled' in security
    if not backup['all_bytes_erased_FF']:
        run('erase_flash', ['erase_flash'])
        record['erase_performed'] = True
        output.write_text(json.dumps(record, indent=2) + '\n')
        blank = HERE / 'expected-erased-16MiB.bin'
        blank.write_bytes(b'\xff' * 0x1000000)
        run('verify_full_erase', ['verify_flash', '0x0', str(blank)])
        record['full_flash_erased_verified'] = True
    else:
        record['full_flash_erased_verified'] = True
        record['erase_skipped_reason'] = 'Complete verified backup was already all 0xFF'
    pairs = [part for offset, name in sorted(args['flash_files'].items(), key=lambda x: int(x[0], 0))
             for part in (offset, str(BUILD / name))]
    run('write_selftest', ['write_flash'] + args['write_flash_args'] + pairs)
    run('verify_written_selftest', ['verify_flash'] + pairs)
    record['all_written_images_verified_against_device'] = True
    record['status'] = 'FLASH_VERIFIED_AWAITING_RUNTIME_TEST'
    output.write_text(json.dumps(record, indent=2) + '\n')
    print(record['status'], flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('STOP: ' + repr(exc), file=sys.stderr)
        raise
