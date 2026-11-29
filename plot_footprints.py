"""Plot the complete and cropped FF mesh footprints on the same UTM axes."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch


def display_mask(axes, path, color):
    with np.load(path) as archive:
        mask, origin, step = archive["mask"], archive["origin_utm_xy"], float(archive["step_m"])
    # Combine each block for display. Area results use the original grids.
    factor = 5
    height, width = mask.shape
    rows, columns = np.arange(0, height, factor), np.arange(0, width, factor)
    display = np.maximum.reduceat(np.maximum.reduceat(mask, rows, axis=0), columns, axis=1)
    x, y = origin
    axes.imshow(np.ma.masked_equal(display, 0), cmap=ListedColormap([color]), interpolation="nearest",
                origin="lower", extent=[x, x + width * step, y, y + height * step], vmin=0, vmax=1)


def plot(directory, destination):
    results = json.loads((directory / "model_summary.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(figsize=(8, 7.4), layout="constrained")
    colors = {"full": "#aeb7ba", "cropped": "#126cb0"}
    labels = {"full": "Full FF model", "cropped": "Cropped FF model"}
    handles = []
    for group, color in colors.items():
        display_mask(axes, directory / f"{group}_footprint_20mm.npz", color)
        area = results[group]["horizontal_coverage_m2"]["0.01"]
        handles.append(Patch(color=color, label=f"{labels[group]} ({area:,.0f} m²)"))
    bounds = results["full"]["bounds_utm_xyz_m"]
    axes.set(xlim=(bounds[0]-2, bounds[3]+2), ylim=(bounds[1]-2, bounds[4]+2), aspect="equal",
             xlabel="Easting (m), UTM zone 31N", ylabel="Northing (m), UTM zone 31N")
    axes.ticklabel_format(style="plain", useOffset=False)
    axes.legend(handles=handles, loc="upper left")
    axes.set_title(f'FF GSSP reconstruction footprints · {results["crop"]["0.01"]["retained_percent"]:.2f}% retained')
    fig.savefig(destination, dpi=250)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_output", type=Path)
    parser.add_argument("figure", type=Path)
    args = parser.parse_args()
    plot(args.model_output, args.figure)
