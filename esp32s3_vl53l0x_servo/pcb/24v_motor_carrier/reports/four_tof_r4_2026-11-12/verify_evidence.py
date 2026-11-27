#!/usr/bin/env python3
"""Read-only R4 artifact verification. --freeze writes only the final review/manifest.

This verifies completed evidence; it does not rerun KiCad/ngspice or operate USB.
"""
import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

REPORT = Path(__file__).resolve().parent
PCB = REPORT.parent.parent
REPO = PCB.parent.parent
FAB = PCB / 'fabrication/prototype_r4_2026-11-12_final'
STATUS = 'PASS_R4_BARE_PCB_PROTOTYPE_CONDITIONAL_MODELS_FIRMWARE_PENDING'
ERRORS = []
CHECKS = []


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def check(name, condition):
    CHECKS.append({'name': name, 'pass': bool(condition)})
    if not condition:
        ERRORS.append(name)


def hashes(root, mapping):
    bad = []
    for name, value in mapping.items():
        expected = value['sha256'] if isinstance(value, dict) else value
        path = root / name
        if not path.is_file() or sha(path) != expected:
            bad.append(name)
    check('File hashes match: ' + str(root) + ' (' + str(len(mapping)) + ')', not bad)
    ERRORS.extend(bad)


def files(root):
    return {str(p.relative_to(root)): sha(p) for p in sorted(root.rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts
            and p.suffix not in ('.pyc', '.lck')}


def all_pass(items):
    return bool(items) and (all(v is True for v in items.values()) if isinstance(items, dict)
                            else all(v['pass'] is True for v in items))


def verify(freeze=False):
    baseline = read(REPORT / 'baseline.json')['files']
    allowed = {'CarrierDraft.kicad_sym', 'README.md', 'bom.csv', 'component_layout.json',
               'connector_pinout.csv', 'contract_review.md', 'design_contract.json',
               'esp32s3_24v_carrier.kicad_pcb', 'esp32s3_24v_carrier.kicad_pro',
               'esp32s3_24v_carrier.kicad_sch', 'routing_spec.json', 'wiring_matrix.csv',
               'file_manifest.json'}
    allowed = {'pcb/24v_motor_carrier/' + n for n in allowed}
    changes = [n for n, v in baseline.items() if sha(REPO / n) != v['sha256']]
    check('Only authorized current PCB/document inputs changed; old releases/firmware preserved',
          set(changes) <= allowed)
    with zipfile.ZipFile(REPORT / 'source_before_r4.zip') as z:
        check('Original 62-file backup CRC and membership', z.testzip() is None
              and set(z.namelist()) == set(baseline) and len(baseline) == 62)
        check('Backup content equals pre-edit baseline', all(
            hashlib.sha256(z.read(n)).hexdigest() == v['sha256'] for n, v in baseline.items()))

    native = read(REPORT / 'cad/native_cad_validation.json')
    hashes(PCB, native['source_sha256'])
    check('Native ERC/DRC/unconnected/parity zero and commands succeeded',
          all(native[k] == 0 for k in ('erc_violation_count', 'drc_violation_count',
                                      'unconnected_count', 'schematic_parity_count'))
          and all(c['returncode'] == 0 for c in native['commands'])
          and not native['configured_drc_exclusions'] and not native['configured_erc_exclusions'])
    strict = read(REPORT / 'manufacturing/strict_all_ignored_enabled/result.json')
    hashes(PCB, strict['source_hashes'])
    check('All originally ignored ERC/DRC rules enabled, no findings', strict['passed']
          and strict['working_sources_unchanged'] and all(not strict[k] for k in (
              'erc_violations', 'drc_violations', 'unconnected', 'schematic_parity',
              'still_ignored_erc', 'still_ignored_drc')))
    replay = read(REPORT / 'cad/generator_replay_validation.json')
    check('R4 generator reproduced delivered CAD', replay['status'] == 'PASS'
          and replay['same_board_geometry_as_delivered'] and replay['same_schematic_as_delivered']
          and replay['native_drc_returncode'] == 0
          and replay['script_sha256'] == sha(PCB / 'scripts/prepare_four_tof_r4.py'))

    for name in ('electrical', 'mechanical'):
        manifest = read(REPORT / name / 'artifact_manifest.json')
        hashes(REPORT / name, manifest['files'])
        actual = set(files(REPORT / name)) - {'artifact_manifest.json'}
        check(name + ' artifact manifest exact coverage', actual == set(manifest['files']))
    pins = read(REPORT / 'electrical/pin_audit.json')
    hashes(PCB, pins['source_sha256'])
    hashes(REPO, pins['firmware_source_preservation'])
    check('All 23 independent pin checks pass', pins['status'] == 'PASS'
          and len(pins['checks']) == 23 and all_pass(pins['checks']))
    check('Expected 120 PTH, 3 NPTH, 17 NC, 34 functional nets, 24 GPIO',
          pins['counts'] == dict(footprints=24, pads=123, plated_pads=120,
                                NC_pads=17, functional_nets=34, application_GPIO=24))
    pcb_hash = sha(PCB / 'esp32s3_24v_carrier.kicad_pcb')
    for name in ('electrical/copper_audit.json', 'mechanical/mechanical_audit.json'):
        d = read(REPORT / name)
        check(name + ' passes on final PCB', d['status'] == 'PASS'
              and d['source_pcb_sha256'] == pcb_hash
              and (all_pass(d['checks']) if 'checks' in d else
                   d['source_unchanged'] and not d['violations_below_0p199mm']))
    geom = read(REPORT / 'manufacturing/geometry_verification.json')
    check('Manufacturing geometry thresholds pass on final PCB',
          all_pass(geom['threshold_checks']) and geom['source_snapshot_unchanged']
          and geom['source_pcb_sha256'] == pcb_hash)
    silk = read(REPORT / 'manufacturing/silkscreen_inventory.json')
    check('Silkscreen dimensions and native probe pass on final PCB', silk['source_unchanged']
          and silk['source_pcb_sha256'] == pcb_hash
          and silk['below_height_count'] == silk['below_stroke_count'] == 0
          and silk['native_probe']['violation_count'] == 0
          and silk['native_probe']['returncode'] == 0)

    release = read(FAB / 'reports/release_audit.json')
    hashes(PCB, release['input_sha256'])
    hashes(FAB / 'source_snapshot', release['input_sha256'])
    hashes(FAB, release['manufacturing_files'])
    archive = FAB / release['archive']['file']
    check('Final manufacturing release checks pass', all_pass(release['checks'])
          and release['status'] == 'passed_for_bare_pcb_prototype_only'
          and not release['errors'] and not release['erc_counts'] and not release['drc_counts']
          and release['unconnected_count'] == release['schematic_parity_count'] == 0
          and release['drill_counts'] == dict(plated=177, nonplated=3, total=180)
          and all(c['returncode'] == 0 for c in release['commands']))
    check('Final ZIP hash and size match export audit', sha(archive) == release['archive']['sha256']
          and archive.stat().st_size == release['archive']['bytes'])
    copper = read(REPORT / 'independent/factory_copper_check.json')
    with zipfile.ZipFile(archive) as z:
        check('Final ZIP CRC and all audited members match', z.testzip() is None
              and set(z.namelist()) == set(copper['zip_member_sha256'])
              and all(hashlib.sha256(z.read(n)).hexdigest() == h
                      for n, h in copper['zip_member_sha256'].items()))
    netlist_hash = sha(FAB / 'reports/netlist.xml')
    check('Actual released Gerber connectivity, masks and clearances pass',
          copper['status'] == 'PASS_FACTORY_ARTWORK_CONNECTIVITY' and all_pass(copper['checks'])
          and not copper['opens'] and not copper['shorts']
          and copper['source_zip_sha256'] == sha(archive)
          and copper['fresh_netlist_sha256'] == netlist_hash)

    sim = read(REPORT / 'simulation/results.json')
    sm = read(REPORT / 'simulation/evidence_manifest.json')
    hashes(REPORT / 'simulation', sm['file_sha256'])
    hashes(PCB, sim['source_artifacts_sha256'])
    hashes(REPO, sim['frozen_non_pcb_files_sha256'])
    check('Simulation evidence manifest exact coverage',
          set(files(REPORT / 'simulation')) - {'evidence_manifest.json'} == set(sm['file_sha256']))
    check('188 circuit models and eight abstract address cases bound to final netlist',
          sim['ngspice_circuit_count'] == 188 and all_pass(sim['checks'])
          and len(sim['address_state_model']['cases']) == 8
          and sim['address_state_model']['all_cases_match_expected_outcomes']
          and sim['netlist_sha256'] == sm['source_netlist_sha256'] == netlist_hash
          and sim['native_audit_sha256'] == sha(FAB / 'reports/release_audit.json'))
    check('Simulation limits explicit and firmware preserved', sim['models_are_conditional']
          and sim['current_firmware_unchanged'] and all(sim[k] is False for k in (
              'physical_test', 'actual_hardware_power_test', 'physical_usb_or_serial_device_accessed',
              'current_firmware_compatible_with_R4', 'firmware_build_or_flash_performed',
              'full_sensor_or_firmware_simulation')))

    project = read(PCB / 'file_manifest.json')
    check('Project manifest identifies R4', project['revision'] == 'R4')
    hashes(PCB, project['files_sha256'])
    hashes(REPO, project['project_files_sha256'])
    # Check authored Markdown links; external sources are not fetched by this verifier.
    broken = []
    docs = [PCB / 'README.md', PCB / 'contract_review.md'] + list(REPORT.rglob('*.md'))
    deferred = {REPORT / 'final_review.json', REPORT / 'evidence_manifest.json'} if freeze else set()
    for doc in docs:
        for target in re.findall(r'\]\(([^)]+)\)', doc.read_text()):
            target = target.strip().strip('<>')
            parsed = urlsplit(target)
            if parsed.scheme or not parsed.path:
                continue
            resolved = (doc.parent / unquote(parsed.path)).resolve()
            if not resolved.exists() and resolved not in deferred:
                broken.append(str(doc.relative_to(REPO)) + ': ' + target)
    check('Authored Markdown local links resolve', not broken)
    ERRORS.extend(broken)
    if ERRORS:
        raise RuntimeError('\n'.join(ERRORS))

    review = {'status': STATUS, 'revision': 'R4', 'scope': 'PCB and conditional offline models only',
              'checks': CHECKS, 'changed_baseline_files': changes,
              'firmware_modified_built_or_flashed': False, 'physical_board_power_test': False,
              'current_firmware_R4_compatible': False, 'full_functionality_proven': False,
              'source_pcb_sha256': pcb_hash, 'source_netlist_sha256': netlist_hash,
              'manufacturing_zip': str(archive.relative_to(PCB)),
              'manufacturing_zip_sha256': sha(archive), 'pin_counts': pins['counts'],
              'ngspice_circuits': 188, 'abstract_address_cases': 8,
              'pending': ['R4 firmware and actual four-module boot/reset/ranging test',
                          'Actual 3V3 regulator capacity, pullups and cable electrical measurements',
                          'Unbranded socket fit/current rating and real motor/load checks']}
    if freeze:
        (REPORT / 'final_review.json').write_text(json.dumps(review, ensure_ascii=False, indent=2) + '\n')
        covered = files(REPORT)
        covered.pop('evidence_manifest.json', None)
        manifest = {'scope': 'Frozen R4 reports plus manufacturing tree; no physical test',
                    'report_files_sha256': covered, 'fabrication_files_sha256': files(FAB),
                    'project_file_manifest_sha256': sha(PCB / 'file_manifest.json')}
        (REPORT / 'evidence_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    else:
        frozen = read(REPORT / 'final_review.json')
        check('Stored final review agrees with recomputed review', frozen == review)
        manifest = read(REPORT / 'evidence_manifest.json')
        hashes(REPORT, manifest['report_files_sha256'])
        hashes(FAB, manifest['fabrication_files_sha256'])
        check('Root manifests cover all report and fabrication files',
              set(files(REPORT)) - {'evidence_manifest.json'} == set(manifest['report_files_sha256'])
              and set(files(FAB)) == set(manifest['fabrication_files_sha256'])
              and sha(PCB / 'file_manifest.json') == manifest['project_file_manifest_sha256'])
        if ERRORS:
            raise RuntimeError('\n'.join(ERRORS))
    print(json.dumps({'status': STATUS, 'checks': len(CHECKS), 'ZIP_SHA256': sha(archive),
                      'physical_test': False, 'firmware_unchanged': True}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze', action='store_true', help='Write final review and hashes after verification')
    args = parser.parse_args()
    try:
        verify(args.freeze)
    except (KeyError, ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
        print('FAIL: ' + str(exc), file=sys.stderr)
        sys.exit(1)
