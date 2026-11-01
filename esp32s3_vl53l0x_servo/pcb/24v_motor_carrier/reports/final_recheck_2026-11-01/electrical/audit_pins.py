#!/usr/bin/env python3
"""Read-only R3 pin audit. Writes reports only beside this script.

The expected wiring below is independently transcribed from the OEM YD pin
map and the requested interfaces, rather than generated from design_contract.
It compares both the archived and independently regenerated native netlists.
This verifies named connectivity, not PCB trace continuity or physical parts.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent
CARRIER = Path(__file__).resolve().parents[3]
REPO = CARRIER.parents[1]
sys.path.insert(0, str(CARRIER / "scripts"))
from sexpr import child, children, parse, properties  # noqa: E402

PCB = CARRIER / "esp32s3_24v_carrier.kicad_pcb"
OLD_XML = CARRIER / "fabrication/prototype_r3_2026-10-31_final/reports/netlist.xml"
NEW_XML = OUT.parent / "manufacturing/normal/reports/netlist.xml"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(net):
    return None if net is None or net == "NC" or net.startswith("unconnected-(") else net


def ordered(items):
    return sorted(items, key=lambda s: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)])


LEFT_OEM = ["3V3", "3V3", "EN", "GPIO4", "GPIO5", "GPIO6", "GPIO7", "GPIO15", "GPIO16", "GPIO17", "GPIO18", "GPIO8", "GPIO3", "GPIO46", "GPIO9", "GPIO10", "GPIO11", "GPIO12", "GPIO13", "GPIO14", "5V", "GND"]
RIGHT_OEM = ["GND", "GPIO43/TX", "GPIO44/RX", "GPIO1", "GPIO2", "GPIO42", "GPIO41", "GPIO40", "GPIO39", "GPIO38", "GPIO37/RESERVED", "GPIO36/RESERVED", "GPIO35/RESERVED", "GPIO0", "GPIO45", "GPIO48/RGB", "GPIO47", "GPIO21", "GPIO20/USB_D+", "GPIO19/USB_D-", "GND", "GND"]
OEM = {f"J{side}.{pin}": name for side, names in ((1, LEFT_OEM), (2, RIGHT_OEM)) for pin, name in enumerate(names, 1)}

# Independent expected application mapping; also checked against current C files.
GPIO_NET = {
    1: "WATER_ADC", 2: "GPIO2_K2_DRIVE", 4: "LCD_RST", 5: "HC_TRIG",
    6: "HC_ECHO_DIV", 7: "K1_IN_H", 8: "TOF1_SDA", 9: "TOF1_SCL",
    10: "TOF1_XSHUT", 11: "TOF2_SDA", 12: "TOF2_SCL",
    13: "LCD_D0", 14: "LCD_D1", 15: "LCD_D2", 16: "LCD_D3",
    17: "LCD_D4", 18: "LCD_D5", 21: "LCD_D6", 38: "LCD_CS",
    39: "LCD_RS", 40: "LCD_WR", 41: "LCD_RD", 42: "DHT11_DAT", 47: "LCD_D7",
}
NET_GPIO = {v: k for k, v in GPIO_NET.items()}
EXPECTED = {"A1": {}}
for pin, name in OEM.items():
    gpio = re.match(r"GPIO(\d+)", name)
    EXPECTED["A1"][pin] = GPIO_NET.get(int(gpio[1])) if gpio else {"3V3": "3V3", "5V": "+5V_ESP", "GND": "GND"}.get(name)

HEADER_EXPECTED = {
    "J1": ["+5V_IN", "GND", "+24V"],
    "J2": ["GND", "+5V_ESP", "LCD_RST", "LCD_CS", "LCD_RS", "LCD_WR", "LCD_RD", *[f"LCD_D{i}" for i in range(8)], None],
    "J3": ["TOF1_VIN", "GND", "TOF1_SCL", "TOF1_SDA", None, "TOF1_XSHUT"],
    "J4": ["TOF2_VIN", "GND", "TOF2_SCL", "TOF2_SDA"],
    "J5": ["+5V_ESP", "HC_TRIG", "HC_ECHO_5V", "GND"],
    "J6": ["+5V_IN", "GND", "K1_IN_H"],
    "J7": ["+5V_ESP", "GND", "K2_IN_L"],
    "J8": ["+24V", "MOTOR_SW24"], "J9": ["MOTOR_SW24", "GND"],
    "J10": ["3V3", "DHT11_DAT", "GND"],
    "J11": ["WATER_ADC", "3V3", "GND"],
    "J12": ["3V3", "GND", "TOF1_SCL", "TOF1_SDA", None, "HC_TRIG"],
    "JP1": ["+5V_IN", "+5V_ESP"],
    "JP2": ["3V3", "TOF1_VIN", "+5V_ESP"],
    "JP3": ["3V3", "TOF2_VIN", "+5V_ESP"],
}
for ref, pins in HEADER_EXPECTED.items():
    EXPECTED[ref] = {str(i): net for i, net in enumerate(pins, 1)}
EXPECTED.update({
    "Q2": {"E": "GND", "B": "Q2_BASE", "C": "K2_IN_L"},
    "R1": {"1": "GPIO2_K2_DRIVE", "2": "Q2_BASE"},
    "R2": {"1": "Q2_BASE", "2": "GND"},
    "R3": {"1": "+5V_IN", "2": "K2_IN_L"},
    "R4": {"1": "HC_ECHO_5V", "2": "HC_ECHO_DIV"},
    "R5": {"1": "HC_ECHO_DIV", "2": "GND"},
    "D1": {"K": "MOTOR_SW24", "A": "GND"},
})
EXPECTED_VALUES = {"R1": "1.5k", "R2": "47k", "R3": "4.7k", "R4": "10k", "R5": "15k", "D1": "1N5408"}


def read_xml(path):
    root = ET.parse(path).getroot()
    endpoints, nets, values = {}, {}, {}
    libparts = {(l.attrib["lib"], l.attrib["part"]): {p.attrib["num"]: p.attrib for p in l.findall("pins/pin")} for l in root.findall("libparts/libpart")}
    lib_pins = {}
    for comp in root.findall("components/comp"):
        ref = comp.attrib["ref"]
        values[ref] = comp.findtext("value")
        lib = comp.find("libsource").attrib
        lib_pins[ref] = libparts[(lib["lib"], lib["part"])]
    for net in root.findall("nets/net"):
        name = net.attrib["name"]
        nets[name] = []
        for n in net.findall("node"):
            key = (n.attrib["ref"], n.attrib["pin"])
            if key in endpoints:
                raise AssertionError(f"Duplicate XML endpoint {key}")
            endpoints[key] = {"net": name, **n.attrib}
            nets[name].append(key)
    return endpoints, nets, values, lib_pins


def net_role(net):
    if net is None:
        return "NC on carrier; no routed electrical connection; module may use this pin internally", "carrier-NC"
    if net == "GND":
        return "0V DC common; DC motor return is also here", "power-return"
    if net == "3V3":
        return "3.3V nominal from A1 regulator; analysis condition 3.2..3.4V, actual load budget unmeasured", "power-output-from-A1"
    if net in ("+5V_IN", "+5V_ESP"):
        return "5V nominal; analysis condition 4.75..5.25V; JP1 connects domains only in external-only mode", "power"
    if net in ("+24V", "MOTOR_SW24"):
        return "24V nominal; no 24V source/actuation in this audit; motor and supply qualification pending", "motor-power"
    if net in ("TOF1_VIN", "TOF2_VIN"):
        return "3.3V through JP2/JP3 pins1-2 for the user's modules; never bridge1-2 and2-3 together", "power-to-module"
    if net == "HC_ECHO_5V":
        return "ECHO pulse >=4.43V high required for stated worst-case VIH; <=5.25V analysis envelope", "module-output"
    if net == "HC_ECHO_DIV":
        return "GPIO6 input; 5.00V ECHO gives3.00V nominal; modeled high2.73485..3.27475V", "MCU-input"
    if net == "WATER_ADC":
        return "GPIO1/ADC1_CH0 analog input only; 0..3V3 domain, ADC full scale may occur below3V3", "MCU-analog-input"
    if net == "DHT11_DAT":
        return "GPIO42 open-drain/input, idle near3V3; pull-up must not go to5V", "MCU-bidirectional-open-drain"
    if net in ("TOF1_SCL", "TOF1_SDA", "TOF2_SCL", "TOF2_SDA"):
        return "I2C open-drain; pull-ups in3.3V logic domain; actual module/rise-time unmeasured", "MCU-bidirectional-open-drain"
    if net == "TOF1_XSHUT":
        return "GPIO10 push-pull low/high; module XSHUT domain still requires verification", "MCU-output"
    if net == "K1_IN_H":
        return "GPIO7 low=OFF/high=ON request; module threshold/backdrive/reset response unverified", "MCU-output"
    if net == "GPIO2_K2_DRIVE":
        return "GPIO2 low=Q2 OFF/high=Q2 ON through1.5k; R2 pulls base toGND", "MCU-output"
    if net == "Q2_BASE":
        return "Q2 base; model junction voltage only, no measured S9014 unit result", "transistor-base"
    if net == "K2_IN_L":
        return "Q2 collector; low=K2 ON, R3 pulls to+5V_IN; power-sequencing restrictions apply", "module-low-trigger-input"
    if net.startswith("LCD_"):
        return "GPIO 3.3V digital output; RD held HIGH in firmware; external shield compatibility remains conditional", "MCU-output"
    if net == "HC_TRIG":
        return "GPIO5 10us pulse for HC; J12 future XSHUT shares net and must remain unplugged", "MCU-output"
    raise AssertionError(f"Unclassified net {net}")


def pin_note(ref, pad):
    if ref == "A1":
        return "Top view antenna up/USB down; J1 left/J2 right; each row counts antenna toUSB. OEM V1.4 mapped; actual V1.5 full44-pin verification pending."
    if ref in ("J1", "J8", "J9"):
        return "User retains unbranded2.54mm female sockets; pitch confirmed, body/tail/current rating not verified."
    if ref == "J2":
        return "Custom cable order, not native LCD shield footprint order; wire by signal name."
    if ref == "J3" and pad == "5":
        return "Module GPIO1/INT unused. This is NOT the MCU GPIO1 water ADC net."
    if ref == "J7":
        return "Carrier VCC/GND/IN order differs from module photo IN/GND/VCC: make named-wire harness, never blind straight plug. Disconnect J7 in USB-only mode."
    if ref == "J10":
        return "Only the previously tested blue3.3V DHT module/correct harness is referenced; exact manufacturer unavailable."
    if ref == "J11":
        return "S/+/− = pins1/2/3; R3 ADC-compatible firmware required; old GPIO1 PWM firmware forbidden while connected."
    if ref == "J12":
        return "FUTURE ONLY, leave empty now. GPIO5 conflicts with HC and firmware has no third-ToF readdress/init."
    if ref == "JP1":
        return "USB-only: OPEN, external5V/24V disconnected, J7 disconnected. External-only: USB physically removed before shunting."
    if ref in ("JP2", "JP3"):
        return "Assembly1-2=3V3 confirmed by user. No jumper during first bare-carrier checks; never short all3 pins."
    if ref == "Q2":
        return "S9014 C331 manufacturer unknown. Confirm actual E/B/C; board uses formed2.54mm pitch, not natural1.27mm TO-92 pitch."
    if ref == "D1":
        return "Ring/cathode K toMOTOR_SW24, anode A toGND; flyback loop via external motor. GW627 exact data/thermal qualification pending."
    if ref == "R5":
        return "Install15k +/-5% or better, not old20k; user must have correct replacement part."
    return "1/4W axial resistor; nominal value checked in PCB/XML/BOM/contract; actual part tolerance/assembly unmeasured."


def main():
    inputs = [PCB, CARRIER / "esp32s3_24v_carrier.kicad_sch", CARRIER / "esp32s3_24v_carrier.kicad_pro", CARRIER / "design_contract.json", CARRIER / "connector_pinout.csv", CARRIER / "bom.csv", OLD_XML, NEW_XML, REPO / "main/main.c", REPO / "main/lcd_display.c", REPO / "main/expansion_sensors.c", REPO / "main/expansion_sensors.h"]
    before = {str(p.relative_to(REPO)): {"sha256": sha(p), "bytes": p.stat().st_size} for p in inputs}
    board = parse(PCB.read_text())
    contract = json.loads((CARRIER / "design_contract.json").read_text())
    pinout = {(r["Reference"], r["Pad"]): r for r in csv.DictReader((CARRIER / "connector_pinout.csv").open(encoding="utf-8-sig", newline=""))}
    bom = {r["Reference"]: r for r in csv.DictReader((CARRIER / "bom.csv").open(encoding="utf-8-sig", newline=""))}
    old_nodes, old_nets, old_values, old_lib = read_xml(OLD_XML)
    new_nodes, new_nets, new_values, new_lib = read_xml(NEW_XML)
    checks, errors = [], []

    def check(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})
        if not ok:
            errors.append({"check": name, "detail": detail})

    expected_endpoints = {(ref, pin) for ref, pins in EXPECTED.items() for pin in pins}
    check("archived_native_endpoint_set", set(old_nodes) == expected_endpoints)
    check("fresh_native_endpoint_set", set(new_nodes) == expected_endpoints)
    check("old_fresh_endpoint_nets_equal", {k: v["net"] for k, v in old_nodes.items()} == {k: v["net"] for k, v in new_nodes.items()})
    check("old_fresh_component_values_equal", old_values == new_values)
    check("all_63_connector_csv_endpoints_exactly_expected", set(pinout) == {(r, p) for r in HEADER_EXPECTED for p in EXPECTED[r]})

    main_c = (REPO / "main/main.c").read_text()
    lcd_c = (REPO / "main/lcd_display.c").read_text()
    exp_c = (REPO / "main/expansion_sensors.c").read_text()
    exp_h = (REPO / "main/expansion_sensors.h").read_text()
    main_constants = {k: int(v) for k, v in re.findall(r"#define\s+(\w+)\s+GPIO_NUM_(\d+)", main_c)}
    lcd_constants = {k: int(v) for k, v in re.findall(r"#define\s+(\w+)\s+GPIO_NUM_(\d+)", lcd_c)}
    exp_constants = {k: int(v) for k, v in re.findall(r"#define\s+(\w+)\s+GPIO_NUM_(\d+)", exp_h)}
    required_main = {"TOF_1_SDA_PIN": 8, "TOF_1_SCL_PIN": 9, "TOF_1_XSHUT_PIN": 10, "TOF_2_SDA_PIN": 11, "TOF_2_SCL_PIN": 12, "HC_SR04_TRIG_PIN": 5, "HC_SR04_ECHO_PIN": 6, "RELAY_PIN": 7, "MOTOR_RELAY_PIN": 2}
    required_lcd = {"LCD_RST_PIN": 4, "LCD_CS_PIN": 38, "LCD_RS_PIN": 39, "LCD_WR_PIN": 40, "LCD_RD_PIN": 41}
    check("firmware_main_GPIO_constants", main_constants == required_main, str(main_constants))
    check("firmware_LCD_control_GPIO_constants", lcd_constants == required_lcd, str(lcd_constants))
    lcd_array = re.search(r"LCD_DATA_PINS\[8\]\s*=\s*\{([^}]+)\}", lcd_c)[1]
    lcd_data = [int(x) for x in re.findall(r"GPIO_NUM_(\d+)", lcd_array)]
    check("firmware_LCD_D0_to_D7", lcd_data == [13, 14, 15, 16, 17, 18, 21, 47], str(lcd_data))
    check("firmware_expansion_GPIO_constants", exp_constants == {"EXPANSION_WATER_GPIO": 1, "EXPANSION_DHT11_GPIO": 42})
    check("firmware_water_ADC1_CH0_12bit_12dB", all(x in exp_c for x in ["#define WATER_ADC_UNIT ADC_UNIT_1", "#define WATER_ADC_CHANNEL ADC_CHANNEL_0", ".atten = ADC_ATTEN_DB_12", ".bitwidth = ADC_BITWIDTH_12"]))
    check("firmware_no_legacy_GPIO1_PWM_calls", not re.search(r"ledc_(timer_config|channel_config|update_duty|set_duty)\s*\(", main_c + exp_c))
    check("firmware_DHT_open_drain_with_3V3_weak_pullup", "GPIO_MODE_INPUT_OUTPUT_OD" in exp_c and "GPIO_PULLUP_ONLY" in exp_c)
    check("firmware_relay_OFF_0_and_ON_1", "#define RELAY_OFF_LEVEL 0" in main_c and "#define RELAY_ON_LEVEL 1" in main_c)
    check("firmware_thresholds_101_65_and_3cycles", all(x in main_c for x in ["#define TOF_TRIGGER_DISTANCE_MM 101U", "#define HC_SR04_TRIGGER_DISTANCE_MM 65U", "#define REQUIRED_START_CYCLES 3U"]))
    used_gpio = set(main_constants.values()) | set(lcd_constants.values()) | set(lcd_data) | set(exp_constants.values())
    check("all_24_firmware_GPIOs_have_carrier_nets", used_gpio == set(GPIO_NET), str(sorted(used_gpio)))
    check("N16R8_PSRAM_USB_and_strapping_pins_unused_by_carrier", not (used_gpio & {0, 3, 19, 20, 35, 36, 37, 45, 46}))

    rows, board_values, board_endpoints = [], {}, set()
    for footprint in children(board, "footprint"):
        prop = properties(footprint)
        ref = prop["Reference"]
        board_values[ref] = prop["Value"]
        pads = children(footprint, "pad")
        for pad in pads:
            pin, pad_type = str(pad[1]), str(pad[2])
            key = ref, pin
            is_mount = pad_type == "np_thru_hole"
            net_entry = child(pad, "net")
            raw_net = str(net_entry[-1]) if net_entry else None
            net = canonical(raw_net)
            if is_mount:
                local_ok = ref in {"H1", "H2", "H3"} and pin == "" and net is None and key not in new_nodes
                expected = None
                role, direction = "Non-plated mechanical mounting hole; electrically isolated", "mechanical"
                note = "2.7mm hole; no GND/net assignment, not an electrical pin."
            else:
                board_endpoints.add(key)
                expected = EXPECTED.get(ref, {}).get(pin, "UNKNOWN_ENDPOINT")
                local_checks = [net == expected, key in old_nodes, key in new_nodes, canonical(old_nodes.get(key, {}).get("net")) == expected, canonical(new_nodes.get(key, {}).get("net")) == expected, contract["components"].get(ref, {}).get("pins", {}).get(pin, "MISSING") == expected]
                if ref in HEADER_EXPECTED:
                    local_checks.append(canonical(pinout.get(key, {}).get("Signal")) == expected)
                if expected is None:
                    # Board files escape literal slash as {slash}; XML uses /.
                    local_checks.extend([raw_net is not None and raw_net.startswith("unconnected-("), len(old_nets.get(old_nodes.get(key, {}).get("net"), [])) == 1, len(new_nets.get(new_nodes.get(key, {}).get("net"), [])) == 1, (raw_net or "").replace("{slash}", "/") == old_nodes.get(key, {}).get("net") == new_nodes.get(key, {}).get("net")])
                if ref == "A1":
                    local_checks.append(old_lib[ref][pin]["name"] == OEM[pin] == new_lib[ref][pin]["name"])
                local_ok = all(local_checks)
                role, direction = net_role(expected if expected != "UNKNOWN_ENDPOINT" else None)
                note = pin_note(ref, pin)
            check(f"pad:{ref}:{pin or 'NPTH'}", local_ok, f"pcb={raw_net!r};expected={expected!r}")
            drill = child(pad, "drill")
            size = child(pad, "size")
            at = child(pad, "at")
            rows.append({
                "reference": ref, "pad": pin or "NPTH", "component_value": prop["Value"],
                "kind": "NPTH_MOUNT" if is_mount else ("A1_UNUSED_NC" if ref == "A1" and expected is None else ("HEADER_NC" if expected is None else "CONNECTED")),
                "pcb_net_raw": raw_net or "", "expected_net": expected or "NC", "pcb_net_normalized": net or "NC",
                "archived_native_net": old_nodes.get(key, {}).get("net", "N/A_MOUNT"),
                "fresh_native_net": new_nodes.get(key, {}).get("net", "N/A_MOUNT"),
                "contract_net": "N/A_MOUNT" if is_mount else contract["components"][ref]["pins"].get(pin) or "NC",
                "connector_csv_signal": pinout.get(key, {}).get("Signal", "N/A_NOT_CONNECTOR"),
                "A1_physical_pin_function": OEM.get(pin, "") if ref == "A1" else "",
                "GPIO": NET_GPIO.get(expected, ""), "signal_direction": direction,
                "expected_voltage_and_function": role, "assembly_and_test_condition": note,
                "finished_drill_mm": float(drill[-1]) if drill else None,
                "pad_size_x_mm": float(size[1]), "pad_size_y_mm": float(size[2]),
                "pad_local_x_mm": float(at[1]), "pad_local_y_mm": float(at[2]),
                "named_connectivity_check": "PASS" if local_ok else "FAIL",
                "physical_pin_voltage_or_continuity_measured_in_this_recheck": False,
            })
    check("live_PCB_endpoint_set", board_endpoints == expected_endpoints)
    check("exactly125_physical_pads_including3_NPTH", len(rows) == 125 and sum(r["kind"] == "NPTH_MOUNT" for r in rows) == 3)
    check("A1_has44_pads_13_unused_NC", sum(r["reference"] == "A1" for r in rows) == 44 and sum(r["kind"] == "A1_UNUSED_NC" for r in rows) == 13)
    check("16_NC_total_including3_header_NC", sum(r["kind"] in {"A1_UNUSED_NC", "HEADER_NC"} for r in rows) == 16)
    for ref, value in EXPECTED_VALUES.items():
        check(f"value:{ref}:PCB_XML_BOM_contract", board_values.get(ref) == old_values.get(ref) == new_values.get(ref) == bom[ref]["Value"] == contract["components"][ref]["value"] == value)
    for ref in ["J1", "J8", "J9", "J10", "J11", "J12"]:
        fp = next(x for x in children(board, "footprint") if properties(x)["Reference"] == ref)
        pads_by_num = sorted(children(fp, "pad"), key=lambda p: int(p[1]))
        distances = [math.dist([float(v) for v in child(a, "at")[1:3]], [float(v) for v in child(b, "at")[1:3]]) for a, b in zip(pads_by_num, pads_by_num[1:])]
        check(f"socket_pitch:{ref}:2p54mm", all(abs(d - 2.54) < 1e-6 for d in distances), f"Adjacent pad-center distances={distances}; actual housing/tails unmeasured")
    check("audit_did_not_modify_inputs", all(sha(REPO / p) == v["sha256"] for p, v in before.items()))

    rows.sort(key=lambda r: ([int(x) if x.isdigit() else x for x in re.split(r"(\d+)", r["reference"])], [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", r["pad"])]))
    with (OUT / "pin_by_pin_125.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (OUT / "pin_by_pin_125.json").write_text(json.dumps({"scope": "Named-net static audit, NOT physical measurements", "source_files": before, "pads": rows}, ensure_ascii=False, indent=2) + "\n")
    # These are independent arithmetic cross-checks, not simulator results.
    top_min, top_max, bottom_min, bottom_max = 10000 * .95, 10000 * 1.05, 15000 * .95, 15000 * 1.05
    vmin = 4.75 * bottom_min / (top_max + bottom_min)
    vmax = 5.25 * bottom_max / (top_min + bottom_max)
    required_echo = .75 * 3.4 * (top_max + bottom_min) / bottom_min
    arithmetic = {
        "scope": "Independent DC arithmetic only; no actual hardware measurements",
        "R4_ohm": 10000, "R5_ohm": 15000, "resistor_tolerance": .05,
        "assumed_ECHO_high_range_V": [4.75, 5.25], "assumed_3V3_domain_range_V": [3.2, 3.4],
        "nominal_GPIO6_at_5V_ECHO_V": 3.0, "worstcase_GPIO6_high_min_V": vmin, "worstcase_GPIO6_high_max_V": vmax,
        "maximum_VIH_min_V": .75 * 3.4, "minimum_VDD_plus0p3_V": 3.2 + .3,
        "conditional_VIH_margin_V": vmin - .75 * 3.4, "conditional_upper_margin_V": 3.2 + .3 - vmax,
        "minimum_required_ECHO_VOH_for_VDD3p4_V": required_echo,
        "R3_worstcase_pullup_sink_at5p25_mA": 5.25 / (4700 * .95) * 1000,
        "Q2_base_current_at_loaded_GPIO2p64_VBE1_R1hi_R2lo_mA": ((2.64 - 1) / (1500 * 1.05) - 1 / (47000 * .95)) * 1000,
        "Q2_base_current_at_loaded_GPIO2p56_VBE1_R1hi_R2lo_mA": ((2.56 - 1) / (1500 * 1.05) - 1 / (47000 * .95)) * 1000,
        "old20k_GPIO6_high_at5p25_R4lo_R5hi_V": 5.25 * 20000 * 1.05 / (10000 * .95 + 20000 * 1.05),
        "resistor_power_scenarios_W_not_measured": {"R1_at3p4_VBE0p55_R1lo": (3.4-.55)**2/(1500*.95), "R2_atVBE1_R2lo": 1/(47000*.95), "R3_at5p25_collector0_R3lo": 5.25**2/(4700*.95), "R4_ECHO5p25_R4hi_R5lo": 5.25**2*top_max/(top_max+bottom_min)**2, "R5_ECHO5p25_R4lo_R5lo": 5.25**2*bottom_min/(top_min+bottom_min)**2},
        "limits": "Loaded GPIO VOH and VBE inputs are explicit scenarios, not guaranteed by S9014/ESP high-impedance specifications. Actual K1/K2/PSU/header/ADC/module/diode models and measurements remain missing."
    }
    (OUT / "dc_crosscheck.json").write_text(json.dumps(arithmetic, ensure_ascii=False, indent=2) + "\n")
    result = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "status": "PASS_STATIC_PIN_CONNECTIVITY_ONLY" if not errors else "FAIL_STATIC_PIN_CONNECTIVITY",
        "release_scope": "Conditional bare-PCB prototype only; assembled system and loaded motor/mains operation NOT_VERIFIED",
        "counts": {"footprints": len(board_values), "physical_pads": len(rows), "plated_pads": len(board_endpoints), "NC_pads": 16, "A1_unused_NC_pads": 13, "mount_NPTH": 3, "connected_pads": 106, "functional_nets": sum(not n.startswith("unconnected-(") for n in new_nets), "named_connector_pins": len(pinout), "firmware_used_GPIOs": len(used_gpio), "automated_checks": len(checks), "failed_checks": len(errors)},
        "all_125_pad_results_pass": all(r["named_connectivity_check"] == "PASS" for r in rows),
        "checks": checks, "errors": errors, "source_files": before,
        "measured_on_new_R3_PCB": False, "USB_serial_or_flashing_performed": False,
        "fresh_manufacturing_report_directory": "../manufacturing/normal/reports/",
        "A1_physical_evidence_limit": "OEM V1.4 schematic matches all44 library pin names; model photograph is V1.5 but obscures pin labels. Actual V1.5 full44-pin identity/continuity not measured.",
        "release_conditions": json.loads((OUT / "release_conditions.json").read_text()) if (OUT / "release_conditions.json").exists() else "See electrical_audit.md; structured conditions not yet written",
    }
    (OUT / "electrical_audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ["status", "counts", "errors"]}, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
