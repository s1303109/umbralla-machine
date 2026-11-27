#!/usr/bin/env python3
"""Apply only the console correction after the recorded full erase/first write."""
from pathlib import Path
import hashlib
import json
import subprocess
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
PROJECT = REPO / 'examples/new_esp32_selftest'
BUILD = PROJECT / 'build'
MAC = '98:88:e0:14:74:78'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    first = json.loads((HERE / 'flash_execution.json').read_text())
    assert first['full_flash_erased_verified'] and first['all_written_images_verified_against_device']
    assert first['device_mac'] == MAC
    manifest = json.loads((PROJECT / 'build_manifest.json').read_text())
    assert manifest['firmware_build_returncode'] == 0
    for name, info in manifest['files'].items():
        assert sha(PROJECT / name) == info['sha256'], name
    config = (PROJECT / 'sdkconfig').read_text()
    assert 'CONFIG_ESP_CONSOLE_UART_DEFAULT=y' in config
    assert 'CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG=y' in config
    args = json.loads((BUILD / 'flasher_args.json').read_text())
    assert args['flash_settings'] == {'flash_mode': 'dio', 'flash_size': '16MB', 'flash_freq': '40m'}
    pairs = [part for offset, name in sorted(args['flash_files'].items(), key=lambda x: int(x[0], 0))
             for part in (offset, str(BUILD / name))]
    record = {'reason': 'UART0 primary and native USB secondary for attached USB-to-UART bridge',
              'device_mac': MAC, 'original_full_backup_and_erase': 'flash_execution.json',
              'additional_full_chip_erase': False,
              'firmware_files_sha256': {n: sha(BUILD / n) for n in args['flash_files'].values()},
              'commands': []}
    out = HERE / 'console_fix_flash_execution.json'
    if out.exists():
        raise RuntimeError('Refusing automatic repeat of console-fix flash')
    for name, tail in [('console_fix_write', ['write_flash'] + args['write_flash_args'] + pairs),
                       ('console_fix_verify', ['verify_flash'] + pairs)]:
        command = ['/opt/esp/python_env/idf5.5_py3.12_env/bin/python', '-m', 'esptool',
                   '--chip', 'esp32s3', '--port', '/dev/ttyACM0', '--baud', '2000000',
                   '--after', 'no_reset'] + tail
        started = time.monotonic()
        log = HERE / (name + '.log')
        with log.open('w') as stream:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=180)
        record['commands'].append({'command': command, 'returncode': result.returncode,
                                   'log': log.name, 'elapsed_seconds': time.monotonic() - started})
        out.write_text(json.dumps(record, indent=2) + '\n')
        if result.returncode or MAC not in log.read_text():
            raise RuntimeError('Failed write/verify or identity mismatch: ' + name)
        print(name + ': complete', flush=True)
    record['all_written_images_verified_against_device'] = True
    record['status'] = 'CONSOLE_FIX_FLASH_VERIFIED_AWAITING_RUNTIME_TEST'
    out.write_text(json.dumps(record, indent=2) + '\n')


if __name__ == '__main__':
    main()
