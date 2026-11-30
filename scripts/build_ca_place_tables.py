"""Build California's local rate and ZIP-to-area tables (decision 33).

California taxes a vehicle at 7.25% plus every district tax in force at
the address where the buyer REGISTERS it (CDTFA Publication 34: "Whether
or not you are liable for a special district tax rate will depend on
where the vehicle is registered"). A city's district tax applies only
inside its incorporated limits; the county's row covers its
unincorporated area.

Rates: CDTFA's quarterly "California City & County Sales & Use Tax
Rates" workbook (https://www.cdtfa.ca.gov/taxes-and-fees/sales-use-tax-rates.htm).
Each row's Rate is the TOTAL combined rate, so the local rate shipped
here is that rate less the 7.25% statewide rate. Five counties (Del
Norte, Kern, Monterey, Santa Cruz, Yuba) carry a blank county row and a
separate "<County> Unincorporated Area" row; the second is the
unincorporated rate.

ZIPs: CDTFA publishes no ZIP file and says "It is not always possible to
determine the correct tax rate based solely on a mailing address or zip
code." The ZIP candidates therefore come from the Census Bureau's 2020
ZCTA relationship files (ZCTA to place, ZCTA to county): a ZIP lists
every incorporated city whose land overlaps it, and the unincorporated
area of each county where land outside those cities remains. An overlap
counts when it is at least 1% of the ZIP's land or 250,000 square
meters, which drops boundary slivers. Areas are listed by land share,
most first. The clerk still picks for every ZIP with more than one
area; the app never picks between places.

Usage (a developer step, run when CDTFA publishes a new quarter):

    python scripts/build_ca_place_tables.py \
        --rates SalesTaxRates10-1-26.xlsx \
        --zcta-place tab20_zcta520_place20_natl.txt \
        --zcta-county tab20_zcta520_county20_natl.txt \
        --from 2026-10-01 --through 2026-12-31

Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _private_check  # noqa: E402
from xlsx_rows import rows  # noqa: E402

STATE_FIPS = "06"
STATE_RATE = Decimal("7.25")
MIN_SHARE = Decimal("0.01")
MIN_LAND = 250_000
RATES_URL = "https://www.cdtfa.ca.gov/taxes-and-fees/sales-use-tax-rates.htm"
CENSUS_URL = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/"
# Census place names whose CDTFA row is spelled differently (folded keys).
ALIASES = {"angels": "angelscamp", "commerce": "cityofcommerce",
           "industry": "cityofindustry", "elpasoderobles": "pasorobles",
           "sanbuenaventura": "ventura"}


def _key(name: str) -> str:
    """A city name folded for matching CDTFA to Census spellings."""
    name = re.sub(r"\(.*?\)", " ", name.lower())
    return re.sub(r"[^a-z]+", "", name)


def read_rates(path: str):
    """(cities, counties): city key -> (name, county, local %);
    county -> local % for its unincorporated area."""
    cities, counties = {}, {}
    for row in rows(path, sheet=1):
        row = (list(row) + [""] * 5)[:5]
        location, rate, county, kind, _notes = (str(c).strip() for c in row)
        if kind not in ("City", "County") or not rate:
            continue
        total = (Decimal(rate) * 100).quantize(Decimal("0.001"))
        local = (total - STATE_RATE).normalize()
        if local < 0:
            raise SystemExit(f"{location}: total {total}% is below the state rate.")
        if kind == "City":
            cities[_key(location)] = (location, county, local)
        else:
            counties[county] = local
    return cities, counties


def city_area(name: str, county: str) -> str:
    return f"{name}, {county} County"


def county_area(county: str) -> str:
    return f"{county} County, unincorporated area"


def build(rates: str, zcta_place: str, zcta_county: str):
    cities, counties = read_rates(rates)
    is_private = _private_check()
    zip_land: dict = {}
    city_parts = defaultdict(lambda: defaultdict(int))  # zip -> city key -> land
    unmatched = set()
    with open(zcta_place, encoding="utf-8-sig", newline="") as handle:
        for rec in csv.DictReader(handle, delimiter="|"):
            zcta, place = rec["GEOID_ZCTA5_20"], rec["GEOID_PLACE_20"]
            if not zcta or not place.startswith(STATE_FIPS):
                continue
            zip_land[zcta] = int(rec["AREALAND_ZCTA5_20"] or 0)
            name = rec["NAMELSAD_PLACE_20"]
            if name.endswith(" CDP"):
                continue  # unincorporated: the county row covers it
            key = _key(re.sub(r" (city|town)$", "", name))
            key = ALIASES.get(key, key)
            if key not in cities:
                unmatched.add(name)
                continue
            city_parts[zcta][key] += int(rec["AREALAND_PART"] or 0)
    county_parts = defaultdict(dict)  # zip -> county -> land
    with open(zcta_county, encoding="utf-8-sig", newline="") as handle:
        for rec in csv.DictReader(handle, delimiter="|"):
            zcta, fips = rec["GEOID_ZCTA5_20"], rec["GEOID_COUNTY_20"]
            if not zcta or not fips.startswith(STATE_FIPS):
                continue
            zip_land[zcta] = int(rec["AREALAND_ZCTA5_20"] or 0)
            county = rec["NAMELSAD_COUNTY_20"].removesuffix(" County")
            county_parts[zcta][county] = int(rec["AREALAND_PART"] or 0)
    if unmatched:
        print("Census places with no CDTFA row (left out):", sorted(unmatched), file=sys.stderr)
    for county in {c for parts in county_parts.values() for c in parts}:
        if county not in counties:
            raise SystemExit(f"CDTFA has no unincorporated rate for {county} County.")

    def counts(land: int, total: int) -> bool:
        return land >= MIN_LAND or (total and Decimal(land) / total >= MIN_SHARE)

    rates_out = {}
    for key, (name, county, local) in cities.items():
        rates_out[city_area(name, county)] = str(local)
    for county, local in counties.items():
        rates_out[county_area(county)] = str(local)
    for area in rates_out:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")
    zips = {}
    for zcta in sorted(set(city_parts) | set(county_parts)):
        total = zip_land.get(zcta, 0)
        found = []
        in_cities = defaultdict(int)
        for key, land in city_parts[zcta].items():
            name, county, _ = cities[key]
            in_cities[county] += land
            if counts(land, total):
                found.append((land, city_area(name, county)))
        for county, land in county_parts[zcta].items():
            rest = land - in_cities[county]
            if rest > 0 and counts(rest, total):
                found.append((rest, county_area(county)))
        if found:
            zips[zcta] = [area for _, area in sorted(found, key=lambda x: (-x[0], x[1]))]
    return rates_out, zips


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rates", required=True)
    ap.add_argument("--zcta-place", required=True)
    ap.add_argument("--zcta-county", required=True)
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    args = ap.parse_args(argv)
    rates, zips = build(args.rates, args.zcta_place, args.zcta_county)
    name = Path(args.rates).name
    edition = {
        "good_from": args.good_from, "good_through": args.good_through,
        "source": (f"CDTFA, California City & County Sales & Use Tax Rates ({name}), "
                   f"{RATES_URL}: each total rate less the 7.25% statewide rate; a county "
                   "row is its unincorporated area"),
        "rates_percent": dict(sorted(rates.items())),
    }
    out = TABLES / "ca_local_rates.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"editions": []}
    kept = [e for e in old["editions"] if e.get("good_from") != args.good_from]
    kept.append(edition)
    kept.sort(key=lambda e: e["good_from"])
    out.write_text(json.dumps({"editions": kept}, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    zip_out = TABLES / "ca_zip_areas.json"
    zip_out.write_text(json.dumps({
        "source": ("U.S. Census Bureau 2020 ZCTA-to-place and ZCTA-to-county relationship "
                   f"files ({CENSUS_URL}), matched to CDTFA's city and county rows. CDTFA "
                   "publishes no ZIP file; every ZIP lists each incorporated city and "
                   "unincorporated county area holding at least 1% of its land or "
                   "250,000 square meters, most land first"),
        "zips": zips}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas, {len(zips)} ZIPs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
