#!/usr/bin/env python3
"""Observe the real new ESP32 with no peripherals, after two commanded resets."""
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
    reset = subprocess.run([PYTHON, '-m', 'esptool', '--chip', 'esp32s3', '--port', '/dev/ttyACM0',
                            '--after', 'hard_reset', 'chip_id'], capture_output=True, text=True, timeout=45)
    (HERE / f'r4_boot{index}-reset.log').write_text(reset.stdout + reset.stderr)
    if reset.returncode or MAC not in reset.stdout:
        raise RuntimeError('Device reset/identity check failed')
    port = serial.Serial()
    port.port = '/dev/ttyACM0'
    port.baudrate = 115200
    port.timeout = 0.2
    port.dtr = False
    port.rts = False
    port.open()
    started = time.monotonic()
    last_update = started
    raw = HERE / f'r4_boot{index}-serial.log'
    with port, raw.open('wb') as stream:
        while time.monotonic() - started < seconds:
            data = port.read(port.in_waiting or 1)
            if data:
                stream.write(data)
                stream.flush()
            if time.monotonic() - last_update >= 20:
                print(f'R4 capture {index}: {int(time.monotonic()-started)}/{seconds}s', flush=True)
                last_update = time.monotonic()
    text = re.sub(r'\x1b\[[0-9;]*m', '', raw.read_text(errors='replace'))
    beats = re.findall(r'HEARTBEAT n=(\d+) uptime_ms=(\d+) complete_cycles=(\d+) relays=(\w+) fault_mask=0x([\da-f]+) gpio_fault=(\d+) free_heap=(\d+)', text)
    tof = re.findall(r'TOF([1-4]) valid=(\d+) distance_mm=(\d+) age_ms=(\d+) threshold_mm=(\d+)', text)
    # The first heartbeat precedes allocation of both I2C buses and LVGL's
    # first refresh. Assess repeated retries after a documented 15s warm-up,
    # not those legitimate one-time startup allocations.
    steady = [b for b in beats if int(b[1]) >= 15000]
    errors = re.findall(r'Guru Meditation|Brownout detector|abort\(\)|panic|Stack smashing|CORRUPT HEAP|watchdog got triggered', text, re.I)
    checks = {
        'exactly_one_R4_boot': text.count('R4_BOOT four_ToF') == 1,
        'ready_without_peripherals': text.count('R4_BOOT_READY') == 1,
        'correct_version': '4.0.0-test100' in text,
        'no_obsolete_ultrasonic_message': 'Existing HC-SR04' not in text,
        'correct_policy': 'distance_mm>0 && distance_mm<100 start_cycles=3 max_age_ms=500 supervisor_ms=10' in text,
        'heartbeats_continuous': len(beats) >= seconds - 15 and all(int(b[0]) == int(a[0])+1 and int(b[1]) > int(a[1]) for a,b in zip(beats, beats[1:])),
        'all_heartbeats_OFF_no_GPIO_fault': bool(beats) and all(b[3] == 'OFF' and b[5] == '0' for b in beats),
        'no_ON_control_log': 'relays=ON' not in text,
        'no_complete_sensor_cycles': bool(beats) and all(b[2] == '0' for b in beats),
        'all_four_missing_and_invalid': len(tof) == 4*len(beats) and {x[0] for x in tof} == set('1234') and all(x[1]=='0' and x[2]=='0' and x[4]=='100' for x in tof),
        'no_reset_or_crash_markers': not errors,
        'heap_stable_after_15s_warmup': len(steady) >= 20 and max(int(b[6]) for b in steady) - min(int(b[6]) for b in steady) <= 512,
    }
    result = {'index': index, 'capture_seconds': seconds, 'serial_log': raw.name,
              'commanded_MCU_reset': True, 'physical_power_cycle': False,
              'checks': checks, 'passed': all(checks.values()), 'heartbeat_count': len(beats),
              'heap_min_max': [min(int(b[6]) for b in beats), max(int(b[6]) for b in beats)] if beats else None,
              'steady_heap_min_max': [min(int(b[6]) for b in steady), max(int(b[6]) for b in steady)] if steady else None,
              'runtime_error_markers': errors}
    (HERE / f'r4_boot{index}-result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2), flush=True)
    return result

def main():
    flashed = json.loads((HERE / 'r4_flash_execution.json').read_text())
    assert flashed['all_written_images_verified_against_device']
    results = [capture(1, 120), capture(2, 60)]
    final = {'status': 'PASS_R4_BARE_ESP32_MISSING_PERIPHERALS_FAIL_CLOSED' if all(r['passed'] for r in results) else 'FAIL',
             'device_mac': MAC, 'firmware_version': '4.0.0-test100',
             'firmware_files_sha256': flashed['firmware_files_sha256'],
             'R4_controller_left_on_new_device': True, 'peripherals_connected': False,
             'physical_carrier_test': False, 'GPIO_voltage_measured': False, 'boots': results,
             'limits': ['Software relay state and GPIO API only; no physical relay/contact voltage measurement',
                        'No actual ToF/LCD/DHT/water/power/motor performance test',
                        'Missing DHT timeout and floating water ADC are expected, not passing sensor tests',
                        'Two MCU resets; no physical USB power cycle']}
    (HERE / 'r4_runtime_result.json').write_text(json.dumps(final, indent=2)+'\n')
    if final['status'] == 'FAIL':
        raise RuntimeError('R4 runtime checks failed; inspect raw logs')

if __name__ == '__main__':
    main()
