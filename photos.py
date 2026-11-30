"""Extract and compare source image metadata and calculate acquisition statistics."""
import csv
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Transformer

CRS = 32631
XMP_FIELDS = (
    "GimbalPitchDegree", "GimbalRollDegree", "GimbalYawDegree",
    "FlightPitchDegree", "FlightRollDegree", "FlightYawDegree",
    "RelativeAltitude", "AbsoluteAltitude",
)
XMP_PATTERNS = {key: re.compile(rb'drone-dji:' + key.encode() + rb'="([^"]+)"') for key in XMP_FIELDS}
WORKBOOK_HEADERS = (
    ("纬度", "经度", "高度", "名称"),
    ("Latitude", "Longitude", "GPS altitude", "Photo filename"),
)


def files_with_suffix(root, suffixes):
    return sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in suffixes and not p.name.startswith("._")
    )


def dms(value, reference=None):
    if isinstance(value, str) and ";" in value:
        value = value.split(";")
    if isinstance(value, (list, tuple)):
        degrees, minutes, seconds = map(float, value)
        number = abs(degrees) + minutes / 60 + seconds / 3600
        return -number if degrees < 0 or reference in ("S", "W", b"S", b"W") else number
    return float(value)


def time_value(value):
    if isinstance(value, datetime):
        return value
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(value).strip(), fmt)
        except ValueError:
            continue
    raise ValueError(f"Unsupported capture timestamp: {value!r}")


def read_photo(path, root, project):
    with Image.open(path) as image:
        exif = image.getexif()
        info, gps = exif.get_ifd(34665), exif.get_ifd(34853)
        latitude, longitude = dms(gps[2], gps[1]), dms(gps[4], gps[3])
        altitude_ref = gps.get(5, 0)
        altitude = float(gps[6]) * (-1 if altitude_ref in (1, b"\x01") else 1)
        easting, northing = project.transform(longitude, latitude)
        record = {
            "file": path.relative_to(root).as_posix(), "capture_time": time_value(info[36867]),
            "latitude_deg": latitude, "longitude_deg": longitude, "gps_altitude_m": altitude,
            "easting_m": easting, "northing_m": northing,
            "width_px": image.width, "height_px": image.height,
            "camera": str(exif.get(272, "")).rstrip("\0"),
            "size_bytes": path.stat().st_size,
        }
        for name, tag in (("exposure_s", 33434), ("f_number", 33437), ("iso", 34855),
                          ("focal_length_mm", 37386), ("focal_length_35mm", 41989),
                          ("white_balance", 41987)):
            record[name] = float(info[tag]) if tag in info else None
    with path.open("rb") as stream:
        header = stream.read(262144)
    record["jpeg_signature_valid"] = header.startswith(b"\xff\xd8\xff")
    for name, pattern in XMP_PATTERNS.items():
        match = pattern.search(header)
        record[name] = float(match.group(1)) if match else None
    return record


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def audit_workbooks(root, paths, records, output):
    from openpyxl import load_workbook

    photo_by_path = {r["file"].casefold(): r for r in records}
    if len(photo_by_path) != len(records):
        raise ValueError("Ambiguous case-insensitive photograph paths")
    matches = set()
    issues = []
    rows = timestamp_mismatches = 0
    maxima = {"latitude_deg": 0.0, "longitude_deg": 0.0, "gps_altitude_m": 0.0}
    for path in paths:
        workbook = load_workbook(path, data_only=True, read_only=True)
        try:
            for sheet in workbook:
                entries = iter(sheet.values)
                header = next(entries, ())
                if header[50:54] not in WORKBOOK_HEADERS:
                    raise ValueError(f"Unexpected headers in columns AY–BB of {path.name}:{sheet.title}")
                for number, row in enumerate(entries, 2):
                    if not any(value is not None for value in row):
                        continue
                    rows += 1
                    name = str(row[53]).strip()
                    key = (path.parent.relative_to(root) / name).as_posix().casefold()
                    source = f"{path.relative_to(root).as_posix()}:{sheet.title}:{number}"
                    if key not in photo_by_path or key in matches:
                        issues.append({"source": source, "photo": name, "issue": "unmatched or duplicate row"})
                        continue
                    matches.add(key)
                    photo = photo_by_path[key]
                    values = {"latitude_deg": dms(row[50]), "longitude_deg": dms(row[51]),
                              "gps_altitude_m": float(row[52])}
                    if photo["capture_time"].replace(second=0, microsecond=0) != time_value(row[7]).replace(second=0, microsecond=0):
                        timestamp_mismatches += 1
                        issues.append({"source": source, "photo": name, "issue": "minute timestamp mismatch"})
                    for field, value in values.items():
                        difference = abs(photo[field] - value)
                        maxima[field] = max(maxima[field], difference)
                        if difference >= (1e-6 if field.endswith("_m") else 1e-10):
                            issues.append({"source": source, "photo": name, "issue": f"{field} mismatch"})
        finally:
            workbook.close()
    for key in sorted(photo_by_path.keys() - matches):
        issues.append({"source": "", "photo": photo_by_path[key]["file"], "issue": "no workbook match"})
    write_csv(output / "metadata_discrepancies.csv", ["source", "photo", "issue"], issues)
    return {"workbooks": len(paths), "rows": rows, "matched": len(matches), "discrepancies": len(issues),
            "minute_timestamp_mismatches": timestamp_mismatches, "maximum_absolute_difference": maxima}


def numeric_summary(values):
    return dict(zip(("min", "p05", "p25", "median", "p75", "p95", "max"),
                    map(float, np.quantile(values, [0, .05, .25, .5, .75, .95, 1])))) if len(values) else None


def acquisition(records, output):
    ordered = sorted(records, key=lambda record: record["capture_time"])
    pairs = []
    sequences = [1]
    def altitude_origin(record):
        absolute, relative = record["AbsoluteAltitude"], record["RelativeAltitude"]
        return None if absolute is None or relative is None else round(absolute - relative, 1)

    for previous, current in zip(ordered, ordered[1:]):
        dt = (current["capture_time"] - previous["capture_time"]).total_seconds()
        previous_origin, current_origin = altitude_origin(previous), altitude_origin(current)
        same_origin = previous_origin is not None and previous_origin == current_origin
        if dt > 120 or previous_origin != current_origin:
            sequences.append(0)
        sequences[-1] += 1
        if 0 < dt <= 10 and same_origin:
            distance = float(np.hypot(current["easting_m"] - previous["easting_m"],
                                      current["northing_m"] - previous["northing_m"]))
            pairs.append({"previous": previous["file"], "next": current["file"], "dt_s": dt,
                          "horizontal_displacement_m": distance, "horizontal_speed_m_s": distance / dt})
    fields = ["previous", "next", "dt_s", "horizontal_displacement_m", "horizontal_speed_m_s"]
    write_csv(output / "consecutive_photo_pairs.csv", fields, pairs)
    bounds = {}
    for field in ("easting_m", "northing_m", "latitude_deg", "longitude_deg", "gps_altitude_m", *XMP_FIELDS):
        values = [p[field] for p in records if p[field] is not None]
        bounds[field] = [min(values), max(values)] if values else None
    return {
        "photo_count": len(records), "bytes": sum(p["size_bytes"] for p in records), "crs": f"EPSG:{CRS}",
        "recorded_bounds": bounds,
        "camera_position_extent_m": {
            "east_west": bounds["easting_m"][1] - bounds["easting_m"][0],
            "north_south": bounds["northing_m"][1] - bounds["northing_m"][0],
        },
        "valid_consecutive_pairs": len(pairs),
        "interval_counts": dict(Counter(row["dt_s"] for row in pairs)),
        "interval_s": numeric_summary([row["dt_s"] for row in pairs]),
        "horizontal_speed_m_s": numeric_summary([row["horizontal_speed_m_s"] for row in pairs]),
        "sequence_image_counts": sequences,
        "dimensions_counts": dict(Counter(f'{p["width_px"]}x{p["height_px"]}' for p in records)),
        "relative_altitude_m": numeric_summary([p["RelativeAltitude"] for p in records if p["RelativeAltitude"] is not None]),
        "exposure_settings_counts": {field: dict(Counter(str(p[field]) for p in records))
                                     for field in ("exposure_s", "f_number", "iso", "white_balance", "focal_length_mm", "camera")},
    }


def run(root, output, skip_workbooks=False):
    root = root.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=True)
    project = Transformer.from_crs(4326, CRS, always_xy=True)
    records = [read_photo(path, root, project) for path in files_with_suffix(root, {".jpg", ".jpeg"})]
    if not records:
        raise ValueError("No JPG images found")
    write_csv(output / "photo_inventory.csv", list(records[0]), records)
    result = acquisition(records, output)
    if not skip_workbooks:
        paths = files_with_suffix(root, {".xlsx"})
        if not paths:
            raise ValueError("No XLSX workbooks found. Use --skip-workbooks for image-only data.")
        result["workbook_audit"] = audit_workbooks(root, paths, records, output)
    write_json(output / "photo_summary.json", result)
    return result
