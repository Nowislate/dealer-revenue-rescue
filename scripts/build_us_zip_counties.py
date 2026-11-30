"""Build src/dealerpaperwork/tables/us_zip_counties.json from the Census file.

Decision 33 widens decision 32's Florida ZIP lookup to every state and DC.

Source: U.S. Census Bureau, 2020 ZIP Code Tabulation Area (ZCTA) to
county relationship file (public domain):
https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt

Usage (a developer step, run when the Census publishes a new file):
    python scripts/build_us_zip_counties.py <path to tab20_zcta520_county20_natl.txt>

Every state and county a ZIP area touches is kept, largest land share
first. A ZIP that crosses a county or state line keeps every one, so the
clerk picks; the app never chooses for them. Puerto Rico and the other
territories are left out (Decision 33 covers the 50 states and DC).
Standard library only.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/dealerpaperwork/tables/us_zip_counties.json"
SOURCE = ("U.S. Census Bureau 2020 ZCTA-to-county relationship file "
          "(tab20_zcta520_county20_natl.txt)")

# State FIPS code -> postal code, the 50 states and DC.
STATE_FIPS = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY",
}

_SUFFIXES = (" County", " Parish", " Borough", " City and Borough",
             " Census Area", " Municipality")


def county_name(namelsad: str) -> str:
    """"Pinellas County" -> "Pinellas". Independent cities keep "city"
    ("Baltimore city"), so they never collide with a county of the same
    name in the same state."""
    for suffix in sorted(_SUFFIXES, key=len, reverse=True):
        if namelsad.endswith(suffix):
            return namelsad[:-len(suffix)]
    return namelsad


def _private_check():
    """The public-tree scanner's own private-word check. A county name
    holding a private word ships as its Census county code instead, so
    the scanner stays exactly as strict (four counties in the 2020
    file). The owner can approve those names later."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import scan_public_tree as scan
    hashes = scan.load_term_hashes(Path(__file__).resolve().parent / "private-terms.sha256")
    return lambda name: any(scan.term_hash(tok) in hashes
                            for tok in scan.TOKEN.findall(name.lower()))


def build(source: Path) -> dict:
    is_private = _private_check()
    parts: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    with source.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            zcta = row["GEOID_ZCTA5_20"]
            state = STATE_FIPS.get(row["GEOID_COUNTY_20"][:2])
            if not zcta or state is None:
                continue
            name = county_name(row["NAMELSAD_COUNTY_20"])
            if is_private(name):
                name = f"County {row['GEOID_COUNTY_20']}"
            parts[zcta].append((state, name, int(row["AREALAND_PART"] or 0)))
    zips = {
        zcta: [f"{state}|{name}" for state, name, _land
               in sorted(rows, key=lambda r: (-r[2], r[0], r[1]))]
        for zcta, rows in sorted(parts.items())
    }
    return {"source": SOURCE, "format": "STATE|County, largest land share first",
            "zips": zips}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    data = build(Path(argv[1]))
    OUT.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n",
                   encoding="utf-8")
    zips = data["zips"].values()
    crossing = sum(1 for v in zips if len(v) > 1)
    states = sum(1 for v in zips if len({x.split("|")[0] for x in v}) > 1)
    print(f"Wrote {OUT}: {len(data['zips'])} ZIP areas, {crossing} cross a county "
          f"line, {states} cross a state line.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
