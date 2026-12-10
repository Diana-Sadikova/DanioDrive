# SPDX-FileCopyrightText: 2026 Diana G. Sadikova
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce the ring and square examples in the English or Russian edition."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    cases = json.loads((ROOT / "Videos/settings.json").read_text(encoding="utf8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[case["case"] for case in cases], help="Run one example configuration")
    parser.add_argument("--output", type=Path, required=True, help="Writable destination for new results")
    parser.add_argument("--language", choices=("EN","RU"), default="EN", help="Output language (default: EN)")
    args = parser.parse_args()
    selected = [case for case in cases if not args.case or case["case"] == args.case]
    dest = args.output.resolve()
    for case in selected:
        if (dest / case["case"]).exists():
            parser.error(f"Result already exists: {dest / case['case']}. Choose another --output folder.")

    english = args.language == "EN"
    sys.path.insert(0, str(ROOT / ("EN/Components" if english else "RU/Компоненты")))
    from rectangle import Rectangle
    from release import VERSION
    from ring_controls import tracking_circle
    from tracking import analyse
    from waterline import Waterline

    if VERSION != "1.7.0":
        raise ValueError(f"Expected DanioDrive 1.7.0, found {VERSION}")
    for case in selected:
        case_id = case["case"]
        source = ROOT / "Videos" / case["folder"] / case["video"]
        if digest(source) != case["sha256"]:
            raise ValueError(f"Unexpected video content: {source}")
        print(f"Processing {case_id} ...", flush=True)
        if case["arena"] == "annular":
            arena = tracking_circle(case["inner"], case["width"])
            folder = analyse(source, dest, arena, result_name=case_id,
                             contour2=Waterline.restore(case["outer"]), ring_silhouette=case["dark"])
        else:
            arena = Rectangle.create(case["corners"], case["width"], case["height"],
                                     case["band_percent"], case["polarity"],
                                     fixed_camera=case["fixed_camera"], search_margin_px=case["search_margin_px"],
                                     dark_silhouette=case["dark_silhouette"])
            folder = analyse(source, dest, arena, result_name=case_id)
        trajectory = folder / ("Trajectory.csv" if english else "Траектория.csv")
        expected = case["reference_sha256_by_language"][args.language]
        if digest(trajectory) != expected:
            raise ValueError(f"{case_id}: trajectory differs from the reference. See {folder}")
        with trajectory.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter=";"))
        found = sum(bool(row["segment"]) for row in rows)
        print(f"{case_id}: {found}/{len(rows)} frames with a position. SHA-256 matched.", flush=True)


if __name__ == "__main__":
    main()
