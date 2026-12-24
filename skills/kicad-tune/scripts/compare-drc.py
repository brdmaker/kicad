#!/usr/bin/env python3
"""Compare two full KiCad board DRC JSON reports, including parity and opens."""
import argparse
from collections import Counter
import json
from pathlib import Path

SECTIONS = ("violations", "unconnected_items", "schematic_parity")


def read_report(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        raise ValueError(f"{path}: expected a JSON object")
    meta = tuple(report[k] for k in ("kicad_version", "coordinate_units"))
    if not all(isinstance(v, str) and v for v in meta):
        raise ValueError(f"{path}: missing version or units")
    findings = Counter()
    for section in SECTIONS:
        if not isinstance(report[section], list):
            raise ValueError(f"{path}: expected a list for {section}")
        for row in report[section]:
            fields = tuple(row[k] for k in ("severity", "type", "description"))
            if not all(isinstance(v, str) and v for v in fields):
                raise ValueError(f"{path}: invalid finding in {section}")
            items = row["items"]
            if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
                raise ValueError(f"{path}: invalid items in {section}")
            # Item order can vary between identical runs. Keep UUIDs and locations.
            identity = tuple(sorted(json.dumps(i, sort_keys=True) for i in items))
            findings[(section, *fields, identity)] += 1
    return meta, findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        meta, before = read_report(args.before)
        other, after = read_report(args.after)
        if meta != other:
            raise ValueError(f"version or units differ: {meta} vs {other}")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(f"Cannot compare full DRC reports: {exc}")

    added = after - before
    for label, delta in (("Added", added), ("Removed", before - after)):
        print(f"{label}: {sum(delta.values())}")
        for (section, severity, kind, message, items), count in sorted(delta.items()):
            print(f"  {count} x {section} {severity} [{kind}] {message}")
            for item in items:
                print(f"    {item}")
    opens = sum(n for k, n in after.items() if k[0] == "unconnected_items")
    errors = sum(n for k, n in after.items()
                 if k[0] != "unconnected_items" and k[1] != "warning")
    print(f"Candidate: {opens} opens, {errors} other non-warning findings, "
          f"{sum(after.values()) - opens - errors} other warnings")
    return int(bool(added or opens or errors))


if __name__ == "__main__":
    raise SystemExit(main())
