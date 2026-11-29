"""Inventory exported models and measure the union of their XY triangle footprints."""
import ctypes as c
import json
import math
import os
import struct
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from pyproj import CRS

from photos import write_csv, write_json

HERE = Path(__file__).resolve().parent
EXPECTED_CRS = CRS.from_epsg(32631)
GRID_STEPS = (0.01, 0.02)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reference_system(root, is_3mx):
    if is_3mx:
        scenes = sorted(root.glob("*.3mx")) + sorted(root.glob("Scene/*.3mx"))
        require(len(scenes) == 1, "Expected one .3mx scene descriptor in the input folder or its Scene subfolder")
        layers = json.loads(scenes[0].read_text(encoding="utf-8-sig"))["layers"]
        meshes = [layer for layer in layers if layer["type"] == "meshPyramid"]
        require(len(meshes) == 1, "Expected one mesh pyramid")
        layer = meshes[0]
        crs, origin = layer["SRS"], layer["SRSOrigin"]
        tree_root = (scenes[0].parent / layer["root"]).resolve()
    else:
        xml = ElementTree.parse(root / "metadata.xml")
        crs, origin = xml.findtext("SRS"), xml.findtext("SRSOrigin").split(",")
        tree_root = None
    require(CRS.from_user_input(crs).equals(EXPECTED_CRS, ignore_axis_order=True), "Expected EPSG:32631")
    require(len(origin) == 3, "Expected three origin coordinates")
    return [float(x) for x in origin], tree_root


def inventory_3mx(root_node):
    resources = []
    visited, pending = set(), [root_node]
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        with path.open("rb") as stream:
            header = stream.read(9)
            require(header[:5] == b"3MXBO", f"Invalid 3MXB header in {path.name}")
            length = struct.unpack_from("<I", header, 5)[0]
            description = json.loads(stream.read(length))
        selected = set()
        for node in description["nodes"]:
            if node["children"]:
                pending.extend((path.parent / child).resolve() for child in node["children"])
            else:
                selected.update(node["resources"])
        offset = 9 + length
        for item in description["resources"]:
            if item["id"] in selected and item["type"] == "geometryBuffer":
                require(item["format"] == "ctm", "Expected a CTM geometry buffer")
                resources.append((path, offset, item["size"], item["bbMin"], item["bbMax"]))
            offset += item["size"]
        require(offset == path.stat().st_size, f"Resource lengths do not match {path.name}")
    require(resources, "No finest-available CTM geometry found")
    low = np.min([resource[3] for resource in resources], axis=0)
    high = np.max([resource[4] for resource in resources], axis=0)
    return resources, np.r_[low, high]


def build_native(output, compiler):
    directory = HERE / "native"
    source = directory / "openctm/lib"
    lzma = source / "liblzma"
    lib = output / ("mesh_area.dll" if os.name == "nt" else
                    "libmesh_area.dylib" if sys.platform == "darwin" else "libmesh_area.so")
    command = [compiler, "-O3", "-DOPENCTM_BUILD", "-DLZMA_PREFIX_CTM",
               "-I", str(source), "-I", str(lzma)]
    if os.name == "nt":
        command += ["-shared", "-static-libgcc"]
    elif sys.platform == "darwin":
        command += ["-dynamiclib", "-fPIC"]
    else:
        command += ["-shared", "-fPIC"]
    command += ["-o", str(lib), str(directory / "raster_mesh.c")]
    command += [str(source / (name + ".c")) for name in
                ("openctm", "stream", "compressRAW", "compressMG1", "compressMG2")]
    command += [str(lzma / (name + ".c")) for name in ("Alloc", "LzFind", "LzmaDec", "LzmaEnc", "LzmaLib")]
    subprocess.run(command + ["-lm"], check=True)
    return lib


def mesh_library(path):
    dll = c.CDLL(str(path))
    dll.load_ctm_memory.argtypes = [c.c_void_p, c.c_size_t]
    dll.load_ctm_memory.restype = c.c_void_p
    dll.ctmGetInteger.argtypes = [c.c_void_p, c.c_uint]
    dll.ctmGetInteger.restype = c.c_uint
    dll.ctmGetFloatArray.argtypes = [c.c_void_p, c.c_uint]
    dll.ctmGetFloatArray.restype = c.POINTER(c.c_float)
    dll.ctmGetIntegerArray.argtypes = [c.c_void_p, c.c_uint]
    dll.ctmGetIntegerArray.restype = c.POINTER(c.c_uint32)
    dll.ctmFreeContext.argtypes = [c.c_void_p]
    dll.ctmFreeContext.restype = None
    dll.raster_mesh_indexed.argtypes = [
        c.c_void_p, c.c_int, c.c_int, c.c_double, c.c_double, c.c_double, c.c_void_p,
        c.c_void_p, c.c_uint32, c.c_int,
    ]
    dll.raster_mesh_indexed.restype = None
    return dll


def read_exact(source, count):
    data = source.read(count)
    require(len(data) == count, "Truncated OSGB geometry stream")
    return data


def scan_osgb(node, group, root, output):
    subprocess.run([node, "--no-deprecation", str(HERE / "scan_models.cjs"),
                    group, str(root), str(output)], check=True)
    return json.loads((output / f"{group}_summary.json").read_text())


def osgb_arguments(node, group, root, output):
    return [node, "--no-deprecation", str(HERE / "export_osgb_meshes.cjs"), group, str(root), str(output)]


def ctm_geometry(library, resources):
    for path, offset, size, _, _ in resources:
        with path.open("rb") as stream:
            stream.seek(offset)
            data = read_exact(stream, size)
        context = library.load_ctm_memory(c.c_char_p(data), len(data))
        require(context, f"CTM decoding failed in {path.name}")
        try:
            nv = library.ctmGetInteger(context, 0x301)
            nt = library.ctmGetInteger(context, 0x302)
            require((nv, nt) == struct.unpack_from("<II", data, 12), "Decoded CTM counts disagree with its header")
            yield (library.ctmGetFloatArray(context, 0x602), library.ctmGetIntegerArray(context, 0x601),
                   nv, nt, 4)
        finally:
            library.ctmFreeContext(context)


def osgb_geometry(command):
    process = subprocess.Popen(command, stdout=subprocess.PIPE)
    try:
        with process.stdout as stream:
            while header := stream.read(12):
                require(len(header) == 12, "Truncated mesh header")
                nv, nt, width = struct.unpack("<III", header)
                require(nv > 0 and nt > 0 and width in (1, 2, 4), "Invalid OSGB mesh buffer dimensions")
                vertices = read_exact(stream, nv * 12)
                indices = read_exact(stream, nt * 3 * width)
                index_array = np.frombuffer(indices, dtype=f"<u{width}")
                require(int(index_array.max()) < nv, "OSGB index is out of range")
                yield c.c_char_p(vertices), c.c_char_p(indices), nv, nt, width
        if process.wait() != 0:
            raise RuntimeError("OSGB geometry extraction failed")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


def rasterize(library, geometry, bounds, output, label, srs_origin):
    low = np.floor(bounds[:2]).astype(int) - 1
    high = np.ceil(bounds[3:5]).astype(int) + 1
    masks = {step: np.zeros(tuple(np.rint((high - low)[::-1] / step).astype(int)), dtype=np.uint8)
             for step in GRID_STEPS}
    actual_min, actual_max = np.full(3, np.inf), np.full(3, -np.inf)
    counts = {"meshes": 0, "vertices": 0, "triangles": 0}
    for vertices, indices, nv, nt, width in geometry:
        points = np.ctypeslib.as_array(c.cast(vertices, c.POINTER(c.c_float)), shape=(nv * 3,)).reshape(nv, 3)
        minimum, maximum = points.min(axis=0), points.max(axis=0)
        require(np.all(minimum[:2] >= low) and np.all(maximum[:2] <= high), "Geometry lies outside the raster grid")
        actual_min, actual_max = np.minimum(actual_min, minimum), np.maximum(actual_max, maximum)
        for step, mask in masks.items():
            library.raster_mesh_indexed(mask.ctypes.data, mask.shape[1], mask.shape[0], *low,
                                        step, vertices, indices, nt, width)
        counts["meshes"] += 1
        counts["vertices"] += nv
        counts["triangles"] += nt
        if counts["meshes"] % 5000 == 0:
            print(f"{label}: projected {counts['meshes']:,} meshes", flush=True)
    require(counts["meshes"] > 0, "No mesh was projected")
    areas = {}
    for step, mask in masks.items():
        areas[str(step)] = float(np.count_nonzero(mask) * step * step)
        np.savez_compressed(output / f"{label}_footprint_{round(step * 1000)}mm.npz",
                            mask=mask, origin_utm_xy=low + srs_origin[:2], step_m=step)
    return {
        "model": label, "crs": "EPSG:32631", "SRSOrigin_m": srs_origin,
        "mesh_counts": counts, "bounds_utm_xyz_m": np.r_[actual_min + srs_origin, actual_max + srs_origin].tolist(),
        "plan_view_extent_m": (actual_max[:2] - actual_min[:2]).tolist(),
        "horizontal_coverage_m2": areas,
        "area_difference_percent": 100 * abs(areas["0.01"] - areas["0.02"]) / areas["0.01"],
    }


def package_volume(root):
    paths = [p for p in root.rglob("*") if p.is_file() and not p.name.startswith("._")]
    return {"file_count": len(paths), "bytes": sum(p.stat().st_size for p in paths)}


def run(site, full, cropped, output, node, compiler):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    library = mesh_library(build_native(output, compiler))
    results = {}
    for label, root, group in (("site", site, "site"), ("full", full, None), ("cropped", cropped, "local")):
        root = root.resolve(strict=True)
        origin, tree_root = reference_system(root, not group)
        if group:
            statistics = scan_osgb(node, group, root, output)
            command = osgb_arguments(node, group, root, output)
            bounds = json.loads(subprocess.check_output(command + ["--bounds"], text=True))["bounds_xyz"]
            geometry = osgb_geometry(command)
        else:
            resources, bounds = inventory_3mx(tree_root)
            geometry = ctm_geometry(library, resources)
        result = rasterize(library, geometry, np.asarray(bounds), output, label, origin)
        result["export_package"] = package_volume(root)
        if group:
            for key in ("vertices", "triangles"):
                require(result["mesh_counts"][key] == statistics["finest"][key], "Mesh counts disagree between passes")
            result["osgb_file_count"] = statistics["osgbCount"]
            result["texture_maps_finest_lod"] = statistics["finest"]["textures"]
            result["texture_dimensions_finest_lod_counts"] = statistics["finestTextureSizes"]
            result["point_primitives"] = statistics["all"]["points"]
        results[label] = result
    for step in GRID_STEPS:
        key = str(step)
        original, retained = (results[group]["horizontal_coverage_m2"][key] for group in ("full", "cropped"))
        results.setdefault("crop", {})[key] = {
            "removed_m2": original - retained, "retained_percent": 100 * retained / original,
            "removed_percent": 100 * (1 - retained / original),
        }
    write_json(output / "model_summary.json", results)
    write_csv(output / "coverage.csv", ["model", "east_west_m", "north_south_m", "area_1cm_m2", "area_2cm_m2"], [
        {"model": label, "east_west_m": results[label]["plan_view_extent_m"][0],
         "north_south_m": results[label]["plan_view_extent_m"][1],
         "area_1cm_m2": results[label]["horizontal_coverage_m2"]["0.01"],
         "area_2cm_m2": results[label]["horizontal_coverage_m2"]["0.02"]}
        for label in ("site", "full", "cropped")
    ])
    return results
