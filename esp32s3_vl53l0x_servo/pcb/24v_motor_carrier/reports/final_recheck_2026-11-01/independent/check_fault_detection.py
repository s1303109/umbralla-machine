#!/usr/bin/env python3
"""Prove the artwork audit rejects deliberate synthetic open/short faults.

Mutates parsed artwork in memory only. The released ZIP and CAD stay untouched.
Each failing analysis writes into its own explicitly labelled fault folder.
"""
from pathlib import Path
import contextlib
import io
import json

from shapely.geometry import LineString
import check_factory_copper as audit

BASE = Path(__file__).resolve().parent
original_parser = audit.gerber


def missing_hc_tracks(data):
    layer = original_parser(data)
    if b'%TF.FileFunction,Copper,' in data:
        layer['objects'] = [o for o in layer['objects']
                            if not (o['net']=='HC_TRIG' and o['kind']!='flash')]
    return layer


def short_power_pins(data):
    layer = original_parser(data)
    if b'%TF.FileFunction,Copper,L1,Top' in data:
        pins = {o['pin']:o['position_mm'] for o in layer['flashes'] if o['pin']}
        bridge = LineString([pins[('J1','1')],pins[('J1','3')]]).buffer(.15,quad_segs=audit.QUAD)
        layer['objects'].append({'geometry':bridge,'net':'+5V_IN','pin':None,'kind':'synthetic_fault_bridge'})
    return layer


def main():
    results = []
    for name,parser,check,description in [
        ('synthetic_open_HC_TRIG',missing_hc_tracks,'no_open_expected_nets_in_factory_copper',
         'Deleted HC_TRIG non-flash copper on both layers in memory.'),
        ('synthetic_short_J1_power',short_power_pins,'no_different_nets_connected_in_factory_copper',
         'Added a 0.30 mm copper bridge from J1 pin1 to pin3 in memory.')]:
        out = BASE/'fault_injection'/name
        out.mkdir(parents=True,exist_ok=True)
        audit.HERE = out
        audit.gerber = parser
        rejected = False
        try:
            with contextlib.redirect_stdout(io.StringIO()): audit.run()
        except AssertionError:
            rejected = True
        finally:
            audit.HERE = BASE
            audit.gerber = original_parser
        report = json.loads((out/'factory_copper_check.json').read_text())
        assert rejected and report['status']=='FAIL' and not report['checks'][check], name
        report['synthetic_fault_only'] = True
        report['synthetic_fault_description'] = description
        report['released_artwork_was_not_modified'] = True
        (out/'factory_copper_check.json').write_text(json.dumps(report,indent=2)+'\n')
        results.append({'case':name,'expected_fault_detected':True,'description':description,
                        'opens':report['opens'],'shorts':report['shorts']})
    result={'status':'PASS_SYNTHETIC_FAULT_REJECTION','cases':results,
            'physical_or_manufacturing_files_modified':False}
    (BASE/'fault_detection_check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
