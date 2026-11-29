"""Export Table 4 numbers and verify that the crop footprint is contained."""
import argparse
import json
from pathlib import Path

import numpy as np

from photos import write_csv, write_json


def crop_containment(directory, width_mm):
    with np.load(directory / f"full_footprint_{width_mm}mm.npz") as archive:
        full = archive["mask"]
        origin = archive["origin_utm_xy"]
        step = float(archive["step_m"])
    with np.load(directory / f"cropped_footprint_{width_mm}mm.npz") as archive:
        cropped = archive["mask"]
        shift = (archive["origin_utm_xy"] - origin) / step
        if not np.isclose(step, float(archive["step_m"])) or not np.allclose(shift, np.rint(shift), rtol=0, atol=1e-6):
            raise ValueError("Full and cropped grids do not align")
    x, y = np.rint(shift).astype(int)
    fy, fx = full.shape
    cy, cx = cropped.shape
    left, right = max(0, x), min(fx, x + cx)
    bottom, top = max(0, y), min(fy, y + cy)
    overlap = 0
    if right > left:
        for row in range(bottom, top, 128):
            end = min(row + 128, top)
            overlap += np.count_nonzero(full[row:end, left:right] &
                                        cropped[row-y:end-y, left-x:right-x])
    return {"overlap_m2": overlap * step**2,
            "crop_outside_full_m2": (np.count_nonzero(cropped) - overlap) * step**2}


def run(directory):
    results = json.loads((directory / "model_summary.json").read_text(encoding="utf-8"))
    rows, dimensions = [], []
    for name in ("site", "cropped"):
        model = results[name]
        mesh = model["mesh_counts"]
        dims = model["texture_dimensions_finest_lod_counts"]
        rows.append({"model": name, "mesh_vertices": mesh["vertices"], "mesh_triangles": mesh["triangles"],
                     "embedded_texture_maps": model["texture_maps_finest_lod"],
                     "osgb_files": model["osgb_file_count"], "export_bytes": model["export_package"]["bytes"],
                     "export_decimal_GB": model["export_package"]["bytes"] / 1e9})
        for key, count in sorted(dims.items()):
            width, height = map(int, key.split("x"))
            dimensions.append({"model": name, "width_px": width, "height_px": height, "texture_maps": count})
    write_csv(directory / "table4_model_statistics.csv", list(rows[0]), rows)
    write_csv(directory / "texture_size_distribution.csv", list(dimensions[0]), dimensions)
    write_json(directory / "crop_containment.json",
               {str(grid): crop_containment(directory, grid) for grid in (10, 20)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_output", type=Path)
    run(parser.parse_args().model_output)
