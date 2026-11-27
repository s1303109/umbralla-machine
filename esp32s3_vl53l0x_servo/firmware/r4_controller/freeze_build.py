#!/usr/bin/env python3
"""Bind the reviewed isolated sources, successful build, and flash images."""
from pathlib import Path
import hashlib
import json
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    legacy = json.loads((ROOT / 'legacy_source_baseline.json').read_text())
    for name, expected in legacy['files_sha256'].items():
        assert sha(REPO / name) == expected, 'Original source changed: ' + name
    assert 'Project build complete.' in (ROOT / 'build_r4_final.log').read_text()
    config = (ROOT / 'sdkconfig').read_text()
    for setting in ('CONFIG_IDF_TARGET="esp32s3"', 'CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y',
                    'CONFIG_ESPTOOLPY_FLASHMODE_DIO=y', 'CONFIG_ESPTOOLPY_FLASHFREQ_40M=y',
                    'CONFIG_SPIRAM_MODE_OCT=y', 'CONFIG_ESP_CONSOLE_UART_DEFAULT=y'):
        assert setting in config, setting
    assert '657 assertions' in (ROOT / 'reports/control_policy_tests.log').read_text()
    assert 'PASS 19' in (ROOT / 'tests/tof_bank_test.log').read_text()
    assert 'PASS 12' in (ROOT / 'tests/driver_resources_test.log').read_text()
    paths = []
    for folder in ('main', 'components/vl53l0x_idf', 'tests'):
        paths += [p for p in (ROOT / folder).rglob('*') if p.is_file()
                  and '__pycache__' not in p.parts and p.suffix != '.pyc']
    paths += [ROOT / n for n in ('CMakeLists.txt', 'sdkconfig', 'sdkconfig.defaults',
              'partitions.csv', 'legacy_source_baseline.json', 'freeze_build.py',
              'build_r4_final.log', 'build/flasher_args.json', 'build/project_description.json',
              'reports/control_policy_tests.log', 'reports/control_implementation_review.json')]
    args = json.loads((ROOT / 'build/flasher_args.json').read_text())
    paths += [ROOT / 'build' / name for name in args['flash_files'].values()]
    app = ROOT / 'build' / args['app']['file']
    assert app.stat().st_size < 0x800000
    manifest = {
        'generated_utc': datetime.now(timezone.utc).isoformat(),
        'firmware_build_returncode': 0,
        'version': '4.0.0-test100', 'target': 'ESP32-S3', 'idf_version': 'v5.5.1',
        'original_sources_unchanged': True, 'legacy_file_count': len(legacy['files_sha256']),
        'control_policy_assertions': 657, 'bank_mock_scenarios': 19, 'driver_resource_scenarios': 12,
        'app_bytes': app.stat().st_size, 'app_partition_bytes': 0x800000,
        'app_sha256': sha(app), 'app_appended_image_hash': app.read_bytes()[-32:].hex(),
        'flash_files_sha256': {name: sha(ROOT / 'build' / name) for name in args['flash_files'].values()},
        'files_sha256': {str(p.relative_to(ROOT)): sha(p) for p in sorted(set(paths))},
        'lvgl_source': str(REPO / 'build/_deps/lvgl'),
        'lvgl_version': '8.4.0',
        'limits': ['Host tests mock sensor backend; no physical four-sensor integration',
                   'Build success is not proof of actual PCB, relay, optical or load operation']}
    (ROOT / 'build_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: v for k, v in manifest.items() if k != 'files_sha256'}, indent=2))

if __name__ == '__main__':
    main()
