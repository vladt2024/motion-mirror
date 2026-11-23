"""Maintainer tool: merge contributed report files into one CSV for the dataset.

Usage:
    python tools/merge_reports.py dataset.csv report1.json report2.json ...
    python tools/merge_reports.py dataset.csv reports/*.json

One CSV row per report and phase. Reports that do not match the schema, and
duplicates (same report_id), are skipped with a message on stderr.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from motion_mirror.report import REPORT_METRICS, STAT_KEYS, validate_report


def rows_from_report(report: dict) -> list[dict]:
    rows = []
    for phase, data in report["phases"].items():
        row = {
            "report_id": report["report_id"],
            "app_version": report["app_version"],
            "os": report["os"],
            "glasses": report["context"]["glasses"],
            "camera": report["context"]["camera"],
            "light": report["context"]["light"],
            "baseline_neck_ratio": report["baseline"]["neck_ratio"],
            "baseline_shoulder_tilt": report["baseline"]["shoulder_tilt"],
            "baseline_face_width": report["baseline"]["face_width"],
            "phase": phase,
            "frames": data["frames"],
            "frames_present": data["frames_present"],
        }
        for metric in REPORT_METRICS:
            stats = data["metrics"][metric]
            row[f"{metric}_n"] = stats["n"]
            for key in STAT_KEYS:
                row[f"{metric}_{key}"] = stats[key]
        for rule_id, fraction in data["rule_hits"].items():
            row[f"hit_{rule_id}"] = fraction
        rows.append(row)
    return rows


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    out_path, files = Path(argv[1]), [Path(a) for a in argv[2:]]

    seen: set[str] = set()
    rows: list[dict] = []
    for path in files:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"skip {path}: {exc}", file=sys.stderr)
            continue
        problems = validate_report(report)
        if problems:
            print(f"skip {path}: {'; '.join(problems[:3])}", file=sys.stderr)
            continue
        if report["report_id"] in seen:
            print(f"skip {path}: duplicate report_id", file=sys.stderr)
            continue
        seen.add(report["report_id"])
        rows.extend(rows_from_report(report))

    if not rows:
        print("No valid reports found. Nothing written.", file=sys.stderr)
        return 1
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, restval="")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows from {len(seen)} reports to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
