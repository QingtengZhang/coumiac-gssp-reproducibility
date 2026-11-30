# Coumiac GSSP reproducibility code

Version 1.0.0. This code reproduces the photograph metadata checks, acquisition statistics, model footprint areas, Frasnian–Famennian outcrop crop ratio, and OSGB geometry and texture counts reported in the Coumiac GSSP Data Descriptor.

The Python entry point is `run.py`. `photos.py` handles source metadata and acquisition calculations, `models.py` measures mesh footprints, and `report.py` creates the model statistics tables. The Node.js readers and C source support the same model analysis.

## Setup

The reference runs used 64-bit Windows, Python 3.10.9, NumPy 2.2.6, pyproj 3.7.1, Pillow 12.0.0, openpyxl 3.1.5, Node.js 24.22.3 and GCC 16.1.0 (MinGW-w64). The photograph workflow requires Python only. The model workflow also requires Node.js and a GCC-compatible C compiler to build the footprint rasterizer and the bundled OpenCTM reader. The full model workflow reads multiple gigabytes of tiles and uses roughly 1 GB of working memory for the largest footprint arrays, plus ordinary parser and process overhead. Use 64-bit processes. The commands below use placeholder input paths and can be run on one line.

```sh
python -m pip install -r requirements.txt
python setup_osgb.py
```

The setup script downloads the pinned `osg-serializer-js` 0.0.1 archive, verifies its SHA-256 digest, and installs the required source files locally with a documented parser correction. For offline setup supply the same archive with `python setup_osgb.py --archive osg-serializer-js-0.0.1.tgz`. Supply full executable paths through `--node` and `--compiler` if these programs are outside your PATH. GCC-compatible builds on other systems are provided on a best-effort basis.

## Input data

| Input | Expected structure |
|---|---|
| Site-wide photographs | Group folder containing its original JPG files and four XLSX workbooks in their respective batch subfolders. |
| Close-range photographs | Group folder containing its original JPG files and three XLSX workbooks in their respective batch subfolders. |
| Site-wide mesh | Complete OSGB export, including its `metadata.xml` file and nested tiles. |
| Full close-range mesh | Complete 3MX export (`No.1`), including its `.3mx` scene descriptor, `.3mxb` hierarchy and textures. Pass the export folder or its `Scene` folder. |
| Cropped close-range mesh | Complete OSGB export (`No.1-osgb`), including `metadata.xml` and nested tiles. |

The workbook parser accepts both the English-language data archive workbooks and the original Chinese-language workbooks. Columns H, AY, AZ, BA and BB contain capture time, latitude, longitude, GPS altitude and photograph filename, respectively. Each workbook sits next to the photographs it describes. The scripts read source files in place. Supply the imagery, workbooks and model exports from the data archive or the authors' review copy.

## Run

```sh
python run.py photos --site "data/site-photos" --close "data/close-photos" --output "results/photos"
python run.py models --site "data/site-osgb" --full "data/full-3mx" --cropped "data/cropped-osgb" --output "results/models"
python verify_results.py --photos "results/photos" --models "results/models"
```

The photograph workflow produces a relative-path image inventory, per-pair time and horizontal displacement calculations, a workbook mismatch report and a summary for each survey. The model workflow produces OSGB tile audits, embedded JPEG size distributions, Table 4 data, model footprints, coverage areas, crop statistics and a crop-containment check. Place the output directories outside the input trees. JSON and CSV are UTF-8.

Optionally reproduce the footprint comparison plot:

```sh
python -m pip install matplotlib==3.10.7
python plot_footprints.py "results/models" "results/full_vs_cropped.png"
```

## Methods and scope

- Photo coordinates are read from EXIF and transformed from WGS 84 to UTM zone 31N (EPSG:32631). Camera-position spans are coordinate maxima minus minima in metres. Gimbal angles and relative altitude are taken from DJI XMP. Speeds are calculated from GNSS positions for consecutive exposure pairs with time intervals greater than zero and at most 10 s and the same inferred takeoff altitude reference. The inferred reference is the rounded difference between XMP absolute and relative altitude. Time gaps longer than 120 s or changes in that reference identify acquisition sequences, which are only a timestamp-based grouping.
- Match each workbook row to one image using its batch path and filename. Compare decimal coordinates to a tolerance of 1e-10 degrees, GPS altitude to 1e-6 m, and capture time at minute precision. The audit concerns those fields and images rather than full image decoding or repository-wide file integrity.
- For each tiled export, use the finest available mesh in each branch. Read scene offsets from the model metadata. Compute the union of each model's triangle projections onto the horizontal plane by grid-centre sampling at 0.01 m and repeat at 0.02 m. Overlapping projected surfaces contribute once and holes are preserved. The grid interval is a numerical setting. Model bounding dimensions are reported separately.
- For Table 4, report stored mesh array entries and triangles without merging vertices at tile or texture seams. Count embedded JPEG texture objects in retained OSGB tiles. Export sizes include all LODs and metadata, using decimal GB. A zero count of point primitives does not give the point count of a separately exported point cloud.
- The FF crop ratio is the cropped mesh footprint area divided by the full close-range mesh footprint area. It describes the retained model coverage. The camera spans describe positions at exposure times. True image footprints, forward and lateral overlap, and the number of photographs contributing to the cropped ROI require additional camera-to-surface or production records. The workflows require the exported models from ContextCapture. ContextCapture alignment and reconstruction and panorama production remain software workflows outside this package. Model-loading tests, independent geometric validation and release-wide checksums require their respective records.

`expected_results.json` records the reference numerical outputs and `verify_results.py` checks them against a fresh run. When substituting revised inputs, the CLI can still compute results, but the reference comparison applies only to the manuscript's inputs.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the third-party code and [CODE_AVAILABILITY.md](CODE_AVAILABILITY.md) for the manuscript statement. The authors should set the project-level reuse licence and add the author list and persistent repository identifier when depositing this release. Third-party components retain their upstream terms.
