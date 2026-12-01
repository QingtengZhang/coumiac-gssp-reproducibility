"""Run the Coumiac GSSP Data Descriptor reproducibility workflow."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    photos = commands.add_parser("photos", help="Extract EXIF/XMP, audit XLSX, and compute camera statistics")
    photos.add_argument("--site", type=Path, required=True, help="Site-wide photo and workbook directory")
    photos.add_argument("--close", type=Path, required=True, help="Close-range photo and workbook directory")
    photos.add_argument("--output", type=Path, required=True)
    photos.add_argument("--skip-workbooks", action="store_true")
    models = commands.add_parser("models", help="Compute projection coverage, crop ratio, and OSGB model statistics")
    models.add_argument("--site", type=Path, required=True, help="Site-wide OSGB export directory")
    models.add_argument("--full", type=Path, required=True, help="Full close-range 3MX export directory")
    models.add_argument("--cropped", type=Path, required=True, help="Cropped close-range OSGB export directory")
    models.add_argument("--output", type=Path, required=True)
    models.add_argument("--node", default="node", help="Node.js executable")
    models.add_argument("--compiler", default="gcc", help="GCC-compatible C compiler")
    args = parser.parse_args()
    if args.command == "photos":
        import photos as workflow
        for source in (args.site, args.close):
            if args.output.resolve().is_relative_to(source.resolve()):
                parser.error("Place the output directory outside the source photographs")
        for label, root in (("site", args.site), ("close", args.close)):
            summary = workflow.run(root, args.output / label, args.skip_workbooks)
            print(f"{label}: {summary['photo_count']:,} images")
    else:
        import models as workflow
        for model in (args.site, args.full, args.cropped):
            if args.output.resolve().is_relative_to(model.resolve()):
                parser.error("Place the output directory outside the source models")
        workflow.run(args.site, args.full, args.cropped, args.output, args.node, args.compiler)
        from report import run as report
        report(args.output)


if __name__ == "__main__":
    main()
