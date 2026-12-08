"""Build the small offline display asset from an explicitly supplied local shapefile."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from cartopy.io import shapereader


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shapefile", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    version_file = args.shapefile.with_suffix(".VERSION.txt")
    reader = shapereader.Reader(args.shapefile)
    try:
        lines = []
        for geometry in reader.geometries():
            parts = geometry.geoms if geometry.geom_type == "MultiLineString" else (geometry,)
            for part in parts:
                if part.geom_type != "LineString":
                    raise ValueError("coastlines must contain line geometries")
                lines.append([[round(x, 5), round(y, 5)] for x, y in part.coords])
    finally:
        reader.close()
    asset = {
        "type": "Feature",
        "properties": {
            "source": "Natural Earth 1:110m coastline",
            "source_version": version_file.read_text().strip()
            if version_file.is_file()
            else "unknown",
            "source_url": "https://www.naturalearthdata.com/downloads/110m-physical-vectors/110m-coastline/",
            "license": "Public domain",
            "license_url": "https://www.naturalearthdata.com/about/terms-of-use/",
            "source_files_sha256": {
                suffix: sha256(args.shapefile.with_suffix(suffix).read_bytes()).hexdigest()
                for suffix in (".shp", ".shx", ".dbf")
            },
            "coordinates": "WGS84 longitude/latitude degrees; rounded to 5 decimal places",
            "purpose": "display geography only, not scientific orbit input",
        },
        "geometry": {"type": "MultiLineString", "coordinates": lines},
    }
    args.output.write_text(json.dumps(asset, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(lines)} coastline parts, {args.output.stat().st_size} bytes")


if __name__ == "__main__":
    main()
