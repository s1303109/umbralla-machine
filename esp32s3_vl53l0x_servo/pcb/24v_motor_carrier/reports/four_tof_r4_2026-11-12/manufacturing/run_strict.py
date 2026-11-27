#!/usr/bin/env python3
"""R4 native audit of an isolated copy with every ignored rule enabled."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
STEM = 'esp32s3_24v_carrier'
CLI = HERE / 'kicad-cli'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    folder = HERE / 'strict_all_ignored_enabled'
    snapshot = folder / 'source_snapshot'
    if snapshot.exists():
        raise RuntimeError('Use a fresh strict audit folder; do not mix previous results')
    snapshot.mkdir(parents=True)
    names = [STEM + ext for ext in ['.kicad_pcb', '.kicad_sch', '.kicad_pro', '.kicad_dru']]
    names += ['CarrierDraft.kicad_sym', 'fp-lib-table', 'sym-lib-table']
    paths = [PROJECT / name for name in names if (PROJECT / name).exists()]
    paths += sorted((PROJECT / 'CarrierDraft.pretty').glob('*.kicad_mod'))
    before = {str(p.relative_to(PROJECT)): sha(p) for p in paths}
    for path in paths:
        destination = snapshot / path.relative_to(PROJECT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    pro = snapshot / (STEM + '.kicad_pro')
    project = json.loads(pro.read_text())
    enabled = {}
    for name, section in [('drc', project['board']['design_settings']), ('erc', project['erc'])]:
        enabled[name] = [key for key, value in section['rule_severities'].items() if value == 'ignore']
        for key in enabled[name]:
            section['rule_severities'][key] = 'error'
    pro.write_text(json.dumps(project, indent=2) + '\n')
    commands = []
    for name, argv in [
        ('erc', ['sch', 'erc', '--format', 'json', '--severity-all', '--exit-code-violations',
                 '-o', str(folder / 'erc.json'), str(snapshot / (STEM + '.kicad_sch'))]),
        ('drc', ['pcb', 'drc', '--refill-zones', '--schematic-parity', '--all-track-errors',
                 '--format', 'json', '--severity-all', '--exit-code-violations',
                 '-o', str(folder / 'drc.json'), str(snapshot / (STEM + '.kicad_pcb'))]),
    ]:
        command = [str(CLI)] + argv
        process = subprocess.run(command, cwd=snapshot, capture_output=True, text=True)
        (folder / (name + '.log')).write_text(process.stdout + process.stderr)
        commands.append({'argv': command, 'returncode': process.returncode})
    erc = json.loads((folder / 'erc.json').read_text())
    drc = json.loads((folder / 'drc.json').read_text())
    report = {
        'mode': 'strict_all_ignored_enabled', 'explicitly_enabled_rules': enabled,
        'source_hashes': before, 'commands': commands,
        'erc_violations': [v for sheet in erc['sheets'] for v in sheet['violations']],
        'drc_violations': drc['violations'], 'unconnected': drc['unconnected_items'],
        'schematic_parity': drc['schematic_parity'],
        'still_ignored_erc': erc.get('ignored_checks', []),
        'still_ignored_drc': drc.get('ignored_checks', []),
        'working_sources_unchanged': before == {str(p.relative_to(PROJECT)): sha(p) for p in paths},
    }
    report['passed'] = all(c['returncode'] == 0 for c in commands) and report['working_sources_unchanged']
    report['passed'] &= all(not report[key] for key in [
        'erc_violations', 'drc_violations', 'unconnected', 'schematic_parity',
        'still_ignored_erc', 'still_ignored_drc'])
    (folder / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({key: report[key] for key in ['passed', 'explicitly_enabled_rules',
                     'erc_violations', 'drc_violations', 'unconnected', 'schematic_parity']}, indent=2))
    if not report['passed']:
        raise RuntimeError('Strict native checks failed; see result.json')


if __name__ == '__main__':
    main()
