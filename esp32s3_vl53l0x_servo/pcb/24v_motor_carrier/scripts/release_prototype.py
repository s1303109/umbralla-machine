#!/usr/bin/env python3
"""Export an audited bare-PCB prototype package using KiCad 10.

Run with a Python that can import pcbnew. Works on an isolated source snapshot;
never changes the working PCB. Native errors/unconnected/parity or output
geometry mismatches prevent creation of a manufacturing ZIP. This does not
establish electrical function, connector current rating, or physical fit.
"""
from pathlib import Path
from collections import Counter, defaultdict
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
import zipfile

import pcbnew

PROJECT = Path(__file__).resolve().parents[1]
STEM = 'esp32s3_24v_carrier'
LAYERS = ['F.Cu', 'B.Cu', 'F.Mask', 'B.Mask', 'F.Silkscreen', 'B.Silkscreen', 'Edge.Cuts']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def mm(value):
    return round(pcbnew.ToMM(value), 6)


def xy(point):
    return (mm(point.x), mm(point.y))


def source_files():
    paths = []
    for name in [STEM+'.kicad_pcb', STEM+'.kicad_sch', STEM+'.kicad_pro',
                 STEM+'.kicad_dru', 'fp-lib-table', 'sym-lib-table', 'CarrierDraft.kicad_sym']:
        path = PROJECT / name
        if path.exists():
            paths.append(path)
    paths.extend(sorted((PROJECT / 'CarrierDraft.pretty').glob('*.kicad_mod')))
    return paths


def board_geometry(board):
    pads = []; tracks = []; outline = []; holes = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            drill = pad.GetDrillSize()
            pads.append((fp.GetReference(), pad.GetNumber(), xy(pad.GetPosition()),
                         xy(pad.GetSize()), xy(drill), pad.GetNetname(), int(pad.GetAttribute())))
            if drill.x > 0:
                if drill.x != drill.y:
                    raise ValueError('Oval drill requires explicit slot audit: '+fp.GetReference())
                plated = pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH
                px, py = xy(pad.GetPosition())
                holes.append((px, round(-py,6), mm(drill.x), plated))
    for item in board.GetTracks():
        via = isinstance(item, pcbnew.PCB_VIA)
        tracks.append((type(item).__name__, xy(item.GetStart()), xy(item.GetEnd()),
                       mm(item.GetWidth(pcbnew.F_Cu) if via else item.GetWidth()), item.GetNetname(), int(item.GetLayer()),
                       mm(item.GetDrillValue()) if via else 0))
        if via:
            px, py = xy(item.GetPosition())
            holes.append((px, round(-py,6), mm(item.GetDrillValue()), True))
    for drawing in board.GetDrawings():
        if drawing.GetLayer() == pcbnew.Edge_Cuts:
            if drawing.GetShape() != pcbnew.SHAPE_T_SEGMENT:
                raise ValueError('Non-linear outline requires explicit arc audit')
            outline.append(tuple(sorted((xy(drawing.GetStart()), xy(drawing.GetEnd())))))
    return {'pads':sorted(pads), 'tracks':sorted(tracks), 'outline':sorted(outline),
            'holes':sorted(holes), 'copper_layers':board.GetCopperLayerCount(),
            'thickness_mm':mm(board.GetDesignSettings().GetBoardThickness())}


def gerber(path):
    source = path.read_text()
    if '%MOMM*%' not in source or 'M02*' not in source:
        raise ValueError('Gerber lacks metric units or EOF: '+path.name)
    fmt = re.search(r'%FSLAX(\d)(\d)Y(\d)(\d)\*%', source)
    if not fmt or fmt.group(2) != fmt.group(4):
        raise ValueError('Unsupported Gerber coordinate format: '+path.name)
    factor = 10 ** -int(fmt.group(2))
    points = []; segments = []; pos = None; flashes = []
    for line in source.splitlines():
        match = re.fullmatch(r'X(-?\d+)Y(-?\d+)D0([123])\*', line.strip())
        if not match:
            if line.startswith(('G02', 'G03')):
                raise ValueError('Gerber arc audit is not implemented: '+path.name)
            continue
        point = (round(int(match.group(1))*factor,6), round(int(match.group(2))*factor,6))
        code = int(match.group(3)); points.append(point)
        if code == 1 and pos is not None:
            segments.append(tuple(sorted((pos,point))))
        if code == 3:
            flashes.append(point)
        pos = point
    bbox = [min(p[0] for p in points),min(p[1] for p in points),
            max(p[0] for p in points),max(p[1] for p in points)] if points else None
    return {'bbox_mm':bbox, 'coordinate_records':len(points), 'flashes':len(flashes),
            'segments':segments, 'bytes':path.stat().st_size}


def closed_outline(segments):
    adj = defaultdict(list)
    for a,b in segments:
        adj[a].append(b); adj[b].append(a)
    if not adj or any(len(v) != 2 for v in adj.values()):
        return False
    seen = set(); queue = [next(iter(adj))]
    while queue:
        node = queue.pop()
        if node in seen:
            continue
        seen.add(node); queue.extend(adj[node])
    return len(seen) == len(adj)


def excellon(path, plated):
    source = path.read_text()
    if 'METRIC' not in source or 'M30' not in source:
        raise ValueError('Drill lacks metric units or EOF: '+path.name)
    tools = {}; current = None; holes = []
    for line in source.splitlines():
        line = line.strip()
        if line.startswith(('G00', 'G01','G85','M15')):
            raise ValueError('Slotted/routed drill requires explicit audit: '+path.name)
        m = re.fullmatch(r'T(\d+)C([\d.]+)', line)
        if m:
            tools[int(m.group(1))] = round(float(m.group(2)),6)
            continue
        m = re.fullmatch(r'T(\d+)', line)
        if m:
            current = int(m.group(1)); continue
        m = re.fullmatch(r'X(-?[\d.]+)Y(-?[\d.]+)', line)
        if m:
            if current not in tools:
                raise ValueError('Unknown drill tool in '+path.name)
            holes.append((round(float(m.group(1)),6),round(float(m.group(2)),6),tools[current],plated))
    return {'file':path.name, 'tools_mm':tools, 'hit_count':len(holes), 'holes':holes}


def violation_counts(items):
    return dict(Counter(item.get('severity','unknown') for item in items))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New empty release directory')
    parser.add_argument('--cli', default=os.environ.get('KICAD_CLI','kicad-cli'))
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        parser.error('Output must be a new or empty directory, preventing stale file mixtures')
    output.mkdir(parents=True,exist_ok=True)
    reports = output/'reports'; reports.mkdir()
    snapshot = output/'source_snapshot'; snapshot.mkdir()
    fab = output/'gerber_drill'; fab.mkdir()
    report = {'status':'in_progress', 'scope':'Bare-PCB prototype manufacturing data only; not functionally tested',
              'commands':[], 'warnings':[], 'errors':[], 'checks':{}}

    def run(argv, name, allow_violations=False):
        result = subprocess.run([args.cli]+argv,cwd=snapshot,text=True,capture_output=True)
        (reports/(name+'.log')).write_text(result.stdout+result.stderr)
        report['commands'].append({'command':[args.cli]+argv,'returncode':result.returncode,'log':name+'.log'})
        if result.returncode and not allow_violations:
            raise RuntimeError(name+' failed, see its log')
        return result

    try:
        files = source_files()
        before = {str(p.relative_to(PROJECT)):sha(p) for p in files}
        report['input_sha256'] = before
        for p in files:
            dest = snapshot/p.relative_to(PROJECT); dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(p,dest)
        board_path = snapshot/(STEM+'.kicad_pcb')
        board = pcbnew.LoadBoard(str(board_path)); before_geometry = board_geometry(board)
        report['kicad_cli_version'] = run(['version'],'version').stdout.strip()
        if not report['kicad_cli_version'].startswith('10.'):
            raise RuntimeError('This source requires KiCad10-compatible verification')
        project = json.loads((snapshot/(STEM+'.kicad_pro')).read_text())
        settings = project.get('board',{}).get('design_settings',{})
        report['configured_drc_exclusions'] = settings.get('drc_exclusions',[])
        report['configured_erc_exclusions'] = project.get('erc',{}).get('erc_exclusions',[])
        report['configured_ignored_drc_rules'] = [k for k,v in settings.get('rule_severities',{}).items() if v=='ignore']
        report['configured_ignored_erc_rules'] = [k for k,v in project.get('erc',{}).get('rule_severities',{}).items() if v=='ignore']
        erc_path = reports/'erc.json'; drc_path = reports/'drc.json'
        run(['sch','erc','--format','json','--severity-all','--exit-code-violations','-o',str(erc_path),str(snapshot/(STEM+'.kicad_sch'))], 'erc',True)
        run(['sch','export','netlist','--format','kicadxml','-o',str(reports/'netlist.xml'),str(snapshot/(STEM+'.kicad_sch'))], 'netlist')
        run(['pcb','drc','--refill-zones','--save-board','--schematic-parity','--all-track-errors','--format','json','--severity-all','--exit-code-violations','-o',str(drc_path),str(board_path)], 'drc',True)
        erc = json.loads(erc_path.read_text()); drc = json.loads(drc_path.read_text())
        erc_items = [v for sheet in erc.get('sheets',[]) for v in sheet.get('violations',[])]
        drc_items = drc.get('violations',[])
        report['erc_counts'] = violation_counts(erc_items)
        report['drc_counts'] = violation_counts(drc_items)
        report['unconnected_count'] = len(drc.get('unconnected_items',[]))
        report['schematic_parity_count'] = len(drc.get('schematic_parity',[]))
        for scope,items in [('erc',erc_items),('drc',drc_items)]:
            report['errors'].extend({'scope':scope,**v} for v in items if v.get('severity')=='error')
            report['warnings'].extend({'scope':scope,**v} for v in items if v.get('severity')!='error')
        if report['unconnected_count'] or report['schematic_parity_count']:
            raise RuntimeError('Unconnected items or schematic parity violations remain')
        if report['errors'] or report['warnings']:
            raise RuntimeError('Native ERC/DRC errors or warnings remain; no fabrication ZIP created')
        if report['configured_drc_exclusions'] or report['configured_erc_exclusions']:
            raise RuntimeError('Explicit project exclusions need review before manufacturing ZIP')
        filled = pcbnew.LoadBoard(str(board_path)); after_geometry = board_geometry(filled)
        if before_geometry != after_geometry:
            raise RuntimeError('Zone refill changed non-zone board geometry')
        report['checks']['refill_preserved_copper_tracks_pads_holes_outline'] = True
        report['filled_source_pcb_sha256'] = sha(board_path)
        run(['pcb','export','gerbers','--layers',','.join(LAYERS),'--subtract-soldermask','--check-zones','-o',str(fab)+'/',str(board_path)], 'gerbers')
        run(['pcb','export','drill','--format','excellon','--excellon-units','mm','--excellon-zeros-format','decimal','--excellon-separate-th','--generate-map','--map-format','pdf','--generate-report','--report-path',str(reports/'drill_report.txt'),'-o',str(fab)+'/',str(board_path)], 'drill')
        extensions = {'F.Cu':'.gtl','B.Cu':'.gbl','F.Mask':'.gts','B.Mask':'.gbs','F.Silkscreen':'.gto','B.Silkscreen':'.gbo','Edge.Cuts':'.gm1'}
        gerbers = {}
        for layer in LAYERS:
            candidates = list(fab.glob('*'+extensions[layer]))
            if len(candidates)!=1:
                raise ValueError('Expected one Gerber for '+layer)
            item = gerber(candidates[0]); item['file']=candidates[0].name; gerbers[layer]=item
        profile = gerbers['Edge.Cuts']
        expected_profile = [tuple(sorted(((a[0],round(-a[1],6)),(b[0],round(-b[1],6))))) for a,b in after_geometry['outline']]
        if Counter(profile['segments']) != Counter(expected_profile) or not closed_outline(profile['segments']):
            raise ValueError('Gerber outline does not exactly match one closed PCB contour')
        bbox = profile['bbox_mm']
        for layer in ['F.Cu','B.Cu']:
            bounds = gerbers[layer]['bbox_mm']
            if bounds is None or bounds[0]<bbox[0]-.001 or bounds[1]<bbox[1]-.001 or bounds[2]>bbox[2]+.001 or bounds[3]>bbox[3]+.001:
                raise ValueError('Copper Gerber coordinate extents outside board outline: '+layer)
        for item in gerbers.values():
            item.pop('segments')
        report['gerbers']=gerbers
        report['checks']['seven_required_gerber_layers'] = True
        report['checks']['outline_single_closed_loop_matches_pcb'] = True
        report['checks']['copper_coordinate_extents_within_board'] = True
        drill_files = sorted(fab.glob('*.drl'))
        if len(drill_files)!=2:
            raise ValueError('Expected independent PTH and NPTH drill files')
        drill_results=[]; actual=[]
        for path in drill_files:
            plated = '-NPTH' not in path.stem
            result = excellon(path,plated); actual.extend(result.pop('holes')); drill_results.append(result)
        # KiCad Excellon decimal output uses 0.001 mm coordinate/tool precision;
        # source integer coordinates may differ by nanometres after old conversions.
        # Compare the requested export precision and report the quantization bound.
        def drill_key(hole):
            return tuple(round(value,3) for value in hole[:3])+(hole[3],)
        expected = Counter(drill_key(h) for h in after_geometry['holes'])
        actual_keys = Counter(drill_key(h) for h in actual)
        if actual_keys != expected:
            report['drill_difference']={'missing':list((expected-actual_keys).items()),'extra':list((actual_keys-expected).items())}
            raise ValueError('Excellon positions, tool diameters, or plating differ from PCB')
        report['drill_coordinate_precision_mm']=0.001
        report['maximum_source_quantization_mm']=max(abs(v-round(v,3)) for hole in after_geometry['holes'] for v in hole[:3])
        report['drill_files']=drill_results
        report['drill_counts']={'plated':sum(h[3] for h in actual),'nonplated':sum(not h[3] for h in actual),'total':len(actual)}
        report['checks']['all_drill_coordinates_diameters_and_plating_match_pcb'] = True
        report['checks']['separate_pth_npth_no_npth_in_plated_file'] = True
        after = {str(p.relative_to(PROJECT)):sha(p) for p in files}
        if before != after:
            raise RuntimeError('Working input changed during release; discard outputs and rerun')
        report['checks']['working_source_unchanged_during_release'] = True
        report['board']={'size_mm':[round(bbox[2]-bbox[0],6),round(bbox[3]-bbox[1],6)],'layers':after_geometry['copper_layers'],'thickness_mm':after_geometry['thickness_mm']}
        report['status']='passed_for_bare_pcb_prototype_only'
        note = ('ESP32-S3 carrier: bare PCB prototype manufacturing data\n'
                'This package is NOT a statement of functional or power-on testing.\n'
                'Load-current/contact ratings, real component fit, and bring-up require separate verification.\n'
                f'Board: {report["board"]}\n'
                'Gerber units: mm; drilling: absolute origin, metric decimal, PTH/NPTH separate.\n'
                f'Original input PCB SHA256: {before[STEM+".kicad_pcb"]}\n'
                f'Zone-refilled export PCB SHA256: {report["filled_source_pcb_sha256"]}\n'
                f'Native ERC warnings: {report["erc_counts"]}; DRC warnings: {report["drc_counts"]}.\n')
        (output/'MANUFACTURING_NOTE.txt').write_text(note)
        report['manufacturing_files']={str(p.relative_to(output)):sha(p) for p in sorted(fab.iterdir()) if p.is_file()}
        dump(reports/'release_audit.json',report)
        archive=output/'ESP32S3_CARRIER_PROTOTYPE_FAB.zip'
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for path in sorted(fab.iterdir()):
                if path.is_file():
                    z.write(path,path.name)
            z.write(output/'MANUFACTURING_NOTE.txt','MANUFACTURING_NOTE.txt')
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError('ZIP CRC check failed')
        report['archive']={'file':archive.name,'bytes':archive.stat().st_size,'sha256':sha(archive),'crc_check':'passed'}
        dump(reports/'release_audit.json',report)
        print(json.dumps({'status':report['status'],'archive':report['archive'],'erc_counts':report['erc_counts'],'drc_counts':report['drc_counts'],'drill_counts':report['drill_counts']},indent=2))
        return 0
    except Exception as error:
        report['status']='blocked_no_fabrication_zip'
        report['failure']=str(error); report['traceback']=traceback.format_exc()
        (output/'ESP32S3_CARRIER_PROTOTYPE_FAB.zip').unlink(missing_ok=True)
        dump(reports/'release_audit.json',report)
        print('RELEASE_BLOCKED:',error,file=sys.stderr)
        return 2


if __name__=='__main__':
    sys.exit(main())
