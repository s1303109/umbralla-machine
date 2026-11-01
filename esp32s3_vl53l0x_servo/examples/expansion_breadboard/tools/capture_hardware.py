#!/usr/bin/env python3
"""Capture real serial measurements without toggling reset or control lines."""
import argparse
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import csv
import hashlib
import json
import re
import statistics
import time

import serial


def now():
    return datetime.now(ZoneInfo("Asia/Taipei")).isoformat(timespec="milliseconds")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--seconds", type=float, default=35)
    parser.add_argument("--label", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--condition-confirmed", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    dht_pattern = re.compile(r"DHT11 VALID: temperature=(\d+\.\d+) C humidity=(\d+\.\d+) %RH")
    water_pattern = re.compile(r"WATER: raw_mean=(\d+)/4095 range=(\d+)\.\.(\d+)(?: calibrated=(\d+) mV)?")
    ansi = re.compile(r"\x1b\[[0-9;]*m")
    measurements, errors, boot_events = [], [], []
    started = now()
    connection = serial.Serial(port=None, baudrate=115200, timeout=0.2,
                               exclusive=True)
    connection.dtr = False
    connection.rts = False
    connection.port = args.port
    connection.open()
    # Discard buffered output from the preceding physical condition; this
    # phase is labelled only after the user confirms the new condition.
    connection.reset_input_buffer()
    print(f"CAPTURE {args.label} start {started}, {args.seconds}s", flush=True)
    pending = b""
    try:
        with (args.output / "raw.bin").open("wb") as raw, \
             (args.output / "serial.log").open("w") as log:
            deadline = time.monotonic() + args.seconds
            while time.monotonic() < deadline:
                data = connection.read(max(1, connection.in_waiting))
                if not data:
                    continue
                raw.write(data)
                raw.flush()
                pending += data
                while b"\n" in pending:
                    line_bytes, pending = pending.split(b"\n", 1)
                    line = ansi.sub("", line_bytes.decode("utf-8", errors="replace")).strip()
                    timestamp = now()
                    log.write(f"{timestamp} {line}\n")
                    log.flush()
                    print(line, flush=True)
                    if match := dht_pattern.search(line):
                        measurements.append({"time": timestamp, "kind": "DHT11",
                                             "temperature_c": float(match[1]),
                                             "humidity_percent": float(match[2])})
                    if match := water_pattern.search(line):
                        measurements.append({"time": timestamp, "kind": "WATER",
                                             "raw_mean": int(match[1]),
                                             "raw_min": int(match[2]),
                                             "raw_max": int(match[3]),
                                             "adc_mv": int(match[4]) if match[4] else None,
                                             "near_full_scale": "ADC_NEAR_FULL_SCALE" in line})
                    if any(s in line for s in ("DHT11 INVALID", "WATER INVALID", "Guru Meditation", "abort()", "assert failed", "Brownout")):
                        errors.append({"time": timestamp, "line": line})
                    if "ESP-ROM:" in line or "rst:0x" in line:
                        boot_events.append({"time": timestamp, "line": line})
            if pending:
                log.write(f"{now()} [partial] {pending.decode('utf-8', errors='replace')}\n")
    finally:
        connection.close()
    with (args.output / "measurements.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["time", "kind", "temperature_c",
                                "humidity_percent", "raw_mean", "raw_min",
                                "raw_max", "adc_mv", "near_full_scale"])
        writer.writeheader()
        writer.writerows(measurements)
    dht = [m for m in measurements if m["kind"] == "DHT11"]
    water = [m for m in measurements if m["kind"] == "WATER"]
    def span(values):
        return {"min": min(values), "max": max(values), "median": statistics.median(values)} if values else None
    summary = {"status": "REAL_SERIAL_CAPTURE_COMPLETE_REQUIRES_REVIEW",
               "label": args.label, "physical_condition_confirmed_by_user": args.condition_confirmed,
               "started": started, "finished": now(), "port": args.port,
               "dht_valid_count": len(dht), "water_count": len(water),
               "temperature_c": span([m["temperature_c"] for m in dht]),
               "humidity_percent": span([m["humidity_percent"] for m in dht]),
               "water_raw": span([m["raw_mean"] for m in water]),
               "water_mv": span([m["adc_mv"] for m in water if m["adc_mv"] is not None]),
               "water_near_full_scale_count": sum(m["near_full_scale"] for m in water),
               "errors": errors, "boot_events_during_capture": boot_events,
               "files": {p.name: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
                         for p in args.output.iterdir() if p.is_file()}}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
