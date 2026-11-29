"""Install the pinned OSG reader into a local folder without a global npm install."""
import argparse
import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path, PurePosixPath

URL = "https://registry.npmjs.org/osg-serializer-js/-/osg-serializer-js-0.0.1.tgz"
SHA256 = "37e93fb190036b40234135952ab70f596728597b40484822e0aca25ca6541dc6"
DESTINATION = Path(__file__).resolve().parent / ".dependencies" / "osg-serializer-js"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Use an already downloaded npm archive")
    args = parser.parse_args()
    if args.archive:
        data = args.archive.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=90) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("The OSG dependency archive failed its SHA-256 check")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            relative = PurePosixPath(member.name)
            if not member.isfile() or relative.parts[:2] != ("package", "Source"):
                continue
            if ".." in relative.parts:
                raise ValueError(f"Unsafe archive path: {member.name}")
            target = DESTINATION.joinpath(*relative.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as stream:
                target.write_bytes(stream.read())
    geometry = DESTINATION / "Source/TypeSerializers/Geometry.js"
    source = geometry.read_text(encoding="utf-8")
    original = "geometry.setProperty(property, ArrayList);\n        inputStream.readEndBracket();"
    if source.count(original) != 1:
        raise ValueError("Could not apply the pinned Geometry serializer correction")
    geometry.write_text(source.replace(original, "geometry.setProperty(property, ArrayList);"), encoding="utf-8")
    print(f"Installed osg-serializer-js 0.0.1 with its Geometry bracket correction at {DESTINATION}")


if __name__ == "__main__":
    main()
