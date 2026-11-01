#!/usr/bin/env python3
"""Read-only evidence verification; --freeze explicitly records the final snapshot.

This verifies existing results and hashes. It does not rerun KiCad, SPICE,
the copper reconstruction, or any physical test.
"""
import argparse
import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
PCB = HERE.parents[1]
REPO = HERE.parents[3]
ZIP = PCB / "fabrication/prototype_r3_2026-10-31_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip"
ZIP_SHA = "1ff28e6a22b1b49a8b7753f4cbb53d0f3d8db0df7ebf2a5d9425397c80059663"


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, description):
    if not condition:
        raise ValueError(description)


def all_true(values):
    return bool(values) and all(value is True for value in values)


def check_hashes(base, records):
    for name, record in records.items():
        path = base / name
        expected = record if isinstance(record, str) else record["sha256"]
        require(path.is_file(), f"Missing evidence: {path}")
        require(sha(path) == expected, f"Changed evidence: {path}")
        if isinstance(record, dict) and "bytes" in record:
            require(path.stat().st_size == record["bytes"], f"Size changed: {path}")
    return len(records)


def check_local_links():
    # Only our reports, not downloaded third-party pages or copied source code.
    count = 0
    paths = list(HERE.rglob("*.md")) + [HERE / "simulation/demo.html"]
    for path in paths:
        if any(part in {"source_snapshot", "sources"} for part in path.relative_to(HERE).parts):
            continue
        content = path.read_text(encoding="utf-8")
        if path.suffix == ".md":
            links = re.findall(r"\]\(([^)\n]+)\)", content)
        else:
            links = re.findall(r'(?:href|src)=["\']([^"\']+)["\']', content)
        for link in links:
            link = link.strip().strip("<>")
            parsed = urlsplit(link)
            if parsed.scheme or not parsed.path or "${" in link:
                continue
            target = Path(unquote(parsed.path))
            if not target.is_absolute():
                target = path.parent / target
            require(target.exists(), f"Broken local link in {path}: {link}")
            count += 1
    return count


def collect():
    baseline = read("baseline.json")
    protected = check_hashes(REPO, baseline["files"])
    require(protected == 36, "Expected 36 protected original files")
    require(sha(ZIP) == ZIP_SHA, "Original factory ZIP changed")
    with ZipFile(ZIP) as archive:
        require(archive.testzip() is None, "Factory ZIP CRC failure")
        require(len(archive.namelist()) == 13, "Unexpected factory ZIP members")

    normal = read("manufacturing/normal/reports/release_audit.json")
    require(normal["status"] == "passed_for_bare_pcb_prototype_only", "Native audit failed")
    require(not normal["warnings"] and not normal["errors"], "Native audit warnings/errors")
    require(not normal["erc_counts"] and not normal["drc_counts"], "Native ERC/DRC findings")
    require(normal["unconnected_count"] == normal["schematic_parity_count"] == 0,
            "Native unconnected/parity findings")
    require(all_true(normal["checks"].values()), "Native manufacturing assertions")
    require(all(c["returncode"] == 0 for c in normal["commands"]), "Native command failed")
    strict = read("manufacturing/strict_and_frozen_summary.json")
    require({m["mode"] for m in strict} == {"strict_all_ignored_enabled", "frozen_pro_current_board"},
            "Missing strict or frozen-PRO check")
    for mode in strict:
        require(all(mode[k] == 0 for k in
                    ["erc_violations", "drc_violations", "unconnected", "schematic_parity"]),
                f"Native mode failed: {mode['mode']}")
        require(mode["working_sources_unchanged"] is True, "Original native inputs changed")
        if mode["mode"] == "strict_all_ignored_enabled":
            require(not mode["still_ignored_drc"] and not mode["still_ignored_erc"],
                    "Strict audit still ignores rules")
    exports = read("manufacturing/export_comparison.json")
    require(exports["frozen_zip_sha256"] == ZIP_SHA, "Wrong ZIP in export comparison")
    for key in ["working_pro_exports_vs_frozen_zip", "frozen_pro_exports_vs_frozen_zip"]:
        data = exports[key]
        require(all(data[k] is True for k in
                    ["all_gerber_drill_geometry_equal", "all_pdf_renderings_equal", "zip_crc_passed"]),
                f"Export mismatch: {key}")
        require(not data["unexpected_members"] and
                not data["missing_frozen_manufacturing_files_in_fresh"] and
                not data["extra_manufacturing_files_not_in_frozen"], "Export member mismatch")

    geometry = read("manufacturing/geometry_verification.json")
    require(all_true(geometry["threshold_checks"].values()), "Factory geometry limit failed")
    require(geometry["source_snapshot_unchanged"] is True, "Geometry input changed")
    mechanical = read("manufacturing/mechanical_summary.json")
    require(mechanical["native_pads"] == mechanical["matched_historical_pads"] == 125,
            "Mechanical pad count mismatch")
    require(not mechanical["differences"] and
            mechanical["all_125_pad_centers_sizes_holes_and_nets_match"] is True and
            mechanical["all_footprint_positions_and_F_Fab_F_CrtYd_bounds_match"] is True,
            "Mechanical snapshot mismatch")
    require(not mechanical["F_Fab_bbox_overlaps"] and not mechanical["F_CrtYd_bbox_overlaps"],
            "CAD envelope overlap")
    silk = read("manufacturing/silkscreen_inventory.json")
    require(silk["below_height_count"] == silk["below_stroke_count"] == 0 and
            silk["native_probe"]["returncode"] == 0 and
            silk["native_probe"]["violation_count"] == 0 and silk["source_unchanged"] is True,
            "Silkscreen check failed")
    pcb_sha = sha(PCB / "esp32s3_24v_carrier.kicad_pcb")
    require(all(data["source_pcb_sha256"] == pcb_sha for data in [geometry, mechanical, silk]),
            "Manufacturing reports are not bound to the current PCB")

    electrical = read("electrical/electrical_audit.json")
    require(electrical["all_125_pad_results_pass"] is True and not electrical["errors"],
            "Electrical pin audit failed")
    require(len(electrical["checks"]) == 158 and
            all(c["pass"] is True for c in electrical["checks"]), "Electrical assertions failed")
    require(electrical["measured_on_new_R3_PCB"] is False and
            electrical["USB_serial_or_flashing_performed"] is False, "Physical-test scope mismatch")
    with (HERE / "electrical/pin_by_pin_125.csv").open(encoding="utf-8-sig") as stream:
        pins = list(csv.DictReader(stream))
    require(len(pins) == 125 and all(row["named_connectivity_check"] == "PASS" for row in pins),
            "Per-pad CSV mismatch")
    electrical_files = check_hashes(HERE / "electrical", read("electrical/file_manifest.json")["files"])

    copper = read("independent/factory_copper_check.json")
    require(copper["status"] == "PASS_FACTORY_ARTWORK_CONNECTIVITY" and
            all_true(copper["checks"].values()) and not copper["opens"] and not copper["shorts"],
            "Released artwork connectivity failed")
    require(copper["source_zip_sha256"] == ZIP_SHA and copper["functional_nets"] == 35 and
            copper["plated_pads"] == 122 and copper["plated_barrels"] == 179,
            "Artwork input/count mismatch")
    faults = read("independent/fault_detection_check.json")
    require(faults["status"] == "PASS_SYNTHETIC_FAULT_REJECTION" and len(faults["cases"]) == 2 and
            all(case["expected_fault_detected"] is True for case in faults["cases"]) and
            faults["physical_or_manufacturing_files_modified"] is False,
            "Synthetic fault rejection failed")

    simulation = read("simulation/results.json")
    require(all_true(simulation["checks"].values()), "Simulation assertions failed")
    require(simulation["status"] == "CONDITIONAL_SOFTWARE_DEMO_COMPLETE", "Simulation incomplete")
    require(simulation["actual_hardware_power_test"] is False and
            simulation["physical_usb_or_serial_device_accessed"] is False and
            simulation["physical_new_pcb_fabricated_or_powered"] is False, "Simulation scope mismatch")
    require(simulation["native_export_cad_source_match"] is True and
            simulation["fresh_frozen_netlist_normalized_electrical_match"] is True,
            "Simulation netlist mismatch")
    netlist_sha = sha(HERE / "manufacturing/normal/reports/netlist.xml")
    sim_manifest = read("simulation/evidence_manifest.json")
    require(simulation["netlist_sha256"] == sim_manifest["source_netlist_sha256"] ==
            copper["fresh_netlist_sha256"] == netlist_sha, "Netlist evidence binding mismatch")
    check_hashes(PCB, sim_manifest["source_artifacts_sha256"])
    sim_files = check_hashes(HERE / "simulation", sim_manifest["file_sha256"])
    circuits = len(list((HERE / "simulation/circuits").glob("*.cir")))
    require(circuits == 85, "Unexpected number of saved SPICE circuits")
    link_count = check_local_links()

    return {
        "status": "PASS_FOR_CONDITIONAL_BARE_PCB_PROTOTYPE_ONLY",
        "scope": "Existing CAD/factory-artwork checks and conditional electrical models only",
        "ready_for_small_bare_pcb_prototype": True,
        "guaranteed_full_assembly_or_loaded_operation": False,
        "actual_new_pcb_power_test": False,
        "physical_usb_or_serial_action_this_recheck": False,
        "original_sources_unchanged": True,
        "factory_zip": str(ZIP.relative_to(REPO)),
        "factory_zip_sha256": ZIP_SHA,
        "source_pcb_sha256": pcb_sha,
        "source_schematic_sha256": sha(PCB / "esp32s3_24v_carrier.kicad_sch"),
        "fresh_netlist_sha256": netlist_sha,
        "counts": {
            "protected_originals_verified": protected,
            "native_ERC_findings": 0, "native_DRC_findings": 0,
            "strict_ERC_findings": 0, "strict_DRC_findings": 0,
            "unconnected_findings": 0, "schematic_parity_findings": 0,
            "footprints": 26, "all_pads_checked": 125, "plated_pads": 122,
            "intentional_NC_pads": 16, "mounting_NPTH": 3, "via_holes": 57,
            "total_holes": 182, "functional_nets_checked_in_released_artwork": 35,
            "released_artwork_opens": 0, "released_artwork_shorts": 0,
            "static_electrical_assertions": 158, "synthetic_faults_detected": 2,
            "SPICE_circuits_run": circuits, "simulation_assertions": len(simulation["checks"]),
            "electrical_manifest_files_verified": electrical_files,
            "simulation_manifest_files_verified": sim_files, "valid_local_report_links": link_count,
        },
        "remaining_physical_conditions": [
            "Actual unbranded socket dimensions, lead fit, and power-current rating",
            "Actual S9014 E/B/C and YD V1.5 44-pin dimensions/pinout",
            "Relay trigger thresholds, input current, reset/brownout and split-5V behavior",
            "USB/header-5V supply direction and external-supply isolation",
            "D-50B 24V/1A versus motor startup/stall demand and thermal performance",
            "Actual ToF/XSHUT, DHT/I2C pullups, cable capacitance and total module load",
        ],
        "evidence_entry_points": [
            "README.md", "manufacturing/README.md", "electrical/electrical_audit.md",
            "electrical/pin_by_pin_125.csv", "independent/factory_copper_check.json",
            "simulation/README.md", "simulation/demo.html", "electrical/first_powerup_checklist.md",
        ],
    }


def files_to_freeze():
    return sorted(path for path in HERE.rglob("*") if path.is_file()
                  and path != HERE / "evidence_manifest.json"
                  and "__pycache__" not in path.parts
                  and path.suffix not in {".pyc", ".lck"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true", help="write final summary and evidence manifest")
    args = parser.parse_args()
    if args.freeze:
        # Create link targets before validating local report links.
        for name in ["final_review.json", "evidence_manifest.json"]:
            path = HERE / name
            if not path.exists():
                path.write_text("{}\n", encoding="utf-8")
        review = collect()
        review["checked_utc"] = datetime.now(timezone.utc).isoformat()
        (HERE / "final_review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n")
        records = {str(path.relative_to(HERE)): {"bytes": path.stat().st_size, "sha256": sha(path)}
                   for path in files_to_freeze()}
        manifest = {"created_utc": datetime.now(timezone.utc).isoformat(),
                    "scope": "New review evidence only; excludes this manifest and Python caches",
                    "files": records}
        (HERE / "evidence_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    manifest = read("evidence_manifest.json")
    count = check_hashes(HERE, manifest["files"])
    require({str(path.relative_to(HERE)) for path in files_to_freeze()} == set(manifest["files"]),
            "Evidence files added/removed after freeze")
    review = collect()
    saved = read("final_review.json")
    require({k: v for k, v in saved.items() if k != "checked_utc"} == review,
            "Final summary differs from current evidence")
    print(json.dumps({"result": "PASS", "status": review["status"],
                      "review_evidence_files_verified": count, "counts": review["counts"],
                      "actual_new_pcb_power_test": False, "factory_zip_sha256": ZIP_SHA}, indent=2))


if __name__ == "__main__":
    main()
