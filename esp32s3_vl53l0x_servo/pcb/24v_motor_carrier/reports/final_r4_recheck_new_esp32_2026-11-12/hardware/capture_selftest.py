#!/usr/bin/env python3
"""Capture actual diagnostic output after two commanded MCU resets (no power cycle)."""
from pathlib import Path
import json
import re
import subprocess
import time

import serial

HERE = Path(__file__).resolve().parent
PYTHON = '/opt/esp/python_env/idf5.5_py3.12_env/bin/python'
MAC = '98:88:e0:14:74:78'


def capture(index, seconds):
    log = HERE / f'boot{index}-reset.log'
    command = [PYTHON, '-m', 'esptool', '--chip', 'esp32s3', '--port', '/dev/ttyACM0',
               '--after', 'hard_reset', 'chip_id']
    reset = subprocess.run(command, capture_output=True, text=True, timeout=45)
    log.write_text(reset.stdout + reset.stderr)
    if reset.returncode or MAC not in reset.stdout:
        raise RuntimeError('MCU reset/identity check failed')
    port = serial.Serial()
    port.port = '/dev/ttyACM0'
    port.baudrate = 115200
    port.timeout = 0.2
    port.dtr = False
    port.rts = False
    deadline = time.monotonic() + 10
    while True:
        try:
            port.open()
            break
        except serial.SerialException:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)
    started = time.monotonic()
    last_update = started
    raw = HERE / f'boot{index}-serial.log'
    with port, raw.open('wb') as stream:
        while time.monotonic() - started < seconds:
            data = port.read(port.in_waiting or 1)
            if data:
                stream.write(data)
                stream.flush()
            if time.monotonic() - last_update >= 20:
                print(f'Runtime capture {index}: {int(time.monotonic()-started)}/{seconds}s', flush=True)
                last_update = time.monotonic()
    text = re.sub(r'\x1b\[[0-9;]*m', '', raw.read_text(errors='replace'))
    summaries = re.findall(r'SELFTEST SUMMARY passed=(\d+) failed=(\d+) overall=(\w+)', text)
    tests = re.findall(r'SELFTEST (PASS|FAIL) (\w+)', text)
    heartbeats = [tuple(map(int, v)) for v in re.findall(
        r'HEARTBEAT n=(\d+) uptime_ms=(\d+) internal_free=(\d+) psram_free=(\d+)', text)]
    monotonic = bool(heartbeats) and all(b[0] == a[0] + 1 and b[1] > a[1]
                                        for a, b in zip(heartbeats, heartbeats[1:]))
    errors = re.findall(r'Guru Meditation|Brownout detector|abort\(\)|panic|Stack smashing|CORRUPT HEAP', text, re.I)
    passed = (summaries == [('11', '0', 'PASS')] and len(tests) == 11
              and all(t[0] == 'PASS' for t in tests) and monotonic
              and len(heartbeats) >= seconds - 15 and not errors)
    result = {'index': index, 'commanded_mcu_reset': True, 'physical_power_cycle': False,
              'capture_seconds': seconds, 'serial_log': raw.name, 'summaries': summaries,
              'tests': tests, 'heartbeat_count': len(heartbeats), 'heartbeats_monotonic': monotonic,
              'first_heartbeat': heartbeats[0] if heartbeats else None,
              'last_heartbeat': heartbeats[-1] if heartbeats else None,
              'runtime_error_markers': errors, 'passed': passed}
    (HERE / f'boot{index}-result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2), flush=True)
    return result


def main():
    flashed = json.loads((HERE / 'console_fix_flash_execution.json').read_text())
    assert flashed['all_written_images_verified_against_device']
    results = [capture(1, 150), capture(2, 60)]
    final = {'status': 'PASS_STANDALONE_ESP32_DIAGNOSTICS' if all(r['passed'] for r in results) else 'FAIL',
             'device_mac': MAC, 'physical_esp32_test': True, 'physical_PCB_test': False,
             'firmware_files_sha256': flashed['firmware_files_sha256'],
             'console': 'UART0 primary via USB-to-UART bridge; native USB secondary',
             'peripherals_connected': False, 'production_firmware_flashed': False,
             'test_firmware_left_on_device': True, 'boots': results,
             'limits': ['64KiB SRAM and 4MiB PSRAM pattern tests are partial memory coverage',
                        'No external GPIO continuity/loopback, sensors, LCD, relays, loads, WiFi/BLE tests',
                        'Two MCU resets, not actual USB disconnect/reconnect cold power cycles']}
    (HERE / 'runtime_result.json').write_text(json.dumps(final, indent=2) + '\n')
    if final['status'] == 'FAIL':
        raise RuntimeError('Runtime selftest failed; review actual serial output')


if __name__ == '__main__':
    main()
