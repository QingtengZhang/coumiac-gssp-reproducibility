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

The photograph workflow produces a relative-path image inventory, per-pair time and horizontal displacement calculations, a workbook mismatch report and a summary for each survey. The model workflow writes OSGB mesh and texture statistics to `model_statistics.csv`. It also produces OSGB tile audits, embedded JPEG size distributions, model footprints, coverage areas, crop statistics and a crop-containment check. Place the output directories outside the input trees. JSON and CSV are UTF-8.

Optionally reproduce the footprint comparison plot:

```sh
python -m pip install matplotlib==3.10.7
python plot_footprints.py "results/models" "results/full_vs_cropped.png"
```

## Methods and scope

- **Photo metadata and survey statistics.** The workflow matches workbook rows to photographs by batch and filename, then compares capture times to the minute, coordinates and GPS altitudes. The east–west and north–south spans describe camera positions in UTM zone 31N. Sampling intervals and horizontal speeds use consecutive photographs taken up to 10 seconds apart with the same DJI absolute-minus-relative altitude offset rounded to 0.1 m. Speeds are horizontal displacements divided by elapsed time.
- **Model coverage and cropping.** The workflow projects triangles from the finest available meshes in the ContextCapture exports onto the horizontal plane. It estimates footprint area by counting covered cell centres on 1 cm and 2 cm grids, counting each cell once. Crop retention is the cropped footprint area divided by the full close-range footprint area on the same grid. The containment check measures how much of the cropped footprint lies outside the full footprint at each resolution.
- **OSGB geometry and textures.** At the finest available level of detail, the workflow counts stored vertices and triangles and reports the number and dimensions of embedded JPEG textures. Vertex counts include entries repeated at tile or texture seams.

`expected_results.json` contains the expected numerical results for the study inputs. Run `verify_results.py` to compare newly generated results with these values.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for third-party components and their licences, and [CODE_AVAILABILITY.md](CODE_AVAILABILITY.md) for the manuscript statement.
