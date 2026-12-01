"""Verify a rerun of the study inputs against the reference numerical outputs."""
import argparse
import json
import math
from pathlib import Path


def compare(actual, expected, label):
    if isinstance(expected, dict):
        for key, value in expected.items():
            if key not in actual:
                raise ValueError(f"{label}.{key} is missing")
            compare(actual[key], value, f"{label}.{key}")
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f"{label} has the wrong length")
        for index, (observed, reference) in enumerate(zip(actual, expected)):
            compare(observed, reference, f"{label}[{index}]")
    elif isinstance(expected, float):
        if not math.isclose(actual, expected, rel_tol=0, abs_tol=1e-6):
            raise ValueError(f"{label}: observed {actual}, expected {expected}")
    elif actual != expected:
        raise ValueError(f"{label}: observed {actual}, expected {expected}")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path)
    parser.add_argument("--models", type=Path)
    args = parser.parse_args()
    if not args.photos and not args.models:
        parser.error("Supply --photos, --models, or both")
    expected = read(Path(__file__).with_name("expected_results.json"))
    if args.photos:
        for label in ("site", "close"):
            compare(read(args.photos / label / "photo_summary.json"),
                    expected["photos"][label], "photos." + label)
        print("Both photo groups match the reference outputs")
    if args.models:
        compare(read(args.models / "model_summary.json"), expected["models"], "models")
        containment = read(args.models / "crop_containment.json")
        for width_mm in (10, 20):
            step = str(width_mm / 1000)
            compare(containment, {str(width_mm): {
                "overlap_m2": expected["models"]["cropped"]["horizontal_coverage_m2"][step],
                "crop_outside_full_m2": 0.0,
            }}, "crop")
        print("All three model footprints and OSGB counts match the reference outputs")


if __name__ == "__main__":
    main()
