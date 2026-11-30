"""Build Colorado's local rate and ZIP-to-area tables (decision 33).

Colorado's local tax on a vehicle follows the BUYER: "Which local taxes
apply depends on the city, county, and special district(s) in which the
vehicle will be registered" (DOR, Sales & Use Tax Topics: Motor Vehicle
Sales). A local sales tax applies only when the buyer lives in the
jurisdiction where the sale takes place; otherwise "the purchaser must
pay any applicable use tax imposed by the city, county, and/or special
district in which the vehicle is registered", paid to the county clerk
or collected by the dealer on the DR 0024.

The built-in rate for an area is therefore the sum of the USE tax rates
of its city, county and whole-county districts whose use tax applies to
motor vehicles (DR 1002 column "Use Tax ... applies to": "Motor
Vehicles" or "General"; a home-rule city's use tax column). That is what
a buyer registering there owes when the store sits in another
jurisdiction. When the store sits in the buyer's own jurisdiction, the
SALES tax of that layer applies instead: the table's nuance tells the
certifier.

Rates: DR 1002, January 2026 edition (state library copy; tax.colorado.gov
now shows the DR 1002 only as a Looker Studio report), plus DOR's list of
"Sales & Use Tax Rate Changes Effective July 01, 2026". Colorado changes
local rates only on January 1 and July 1, so the edition runs through
December 31, 2026.

ZIPs: DOR publishes no ZIP file (its lookup is by street address). The
ZIP candidates come from the Census Bureau's 2020 ZCTA relationship files,
as for California: a ZIP lists each incorporated city holding at least 1%
of its land or 250,000 square meters, in each county the ZIP touches that
the city lies in, and each county's unincorporated area where land
outside those cities remains.

Usage (a developer step, run when DOR publishes the next half-year):

    pdftotext -layout rev914202601internet.pdf j26.txt
    python scripts/build_co_place_tables.py --dr1002 j26.txt \\
        --zcta-place tab20_zcta520_place20_natl.txt \\
        --zcta-county tab20_zcta520_county20_natl.txt \\
        --from 2026-07-01 --through 2026-12-31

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

STATE_FIPS = "08"
MIN_SHARE = Decimal("0.01")
MIN_LAND = 250_000
DR1002_URL = "https://spl.cde.state.co.us/artemis/revserials/rev914internet/rev914202601internet.pdf"
CHANGES_URL = "https://tax.colorado.gov/sales-tax-rate-changes"
CENSUS_URL = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/"

# DOR, "Sales & Use Tax Rate Changes Effective July 01, 2026" (state-collected
# cities): name -> (county, sales %, use % or None). The use tax "applies to"
# stays as the January row says; Sanford is a new city with no use tax.
JULY_2026 = {
    "Estes Park": (None, "5", "2"),
    "Hugo": (None, "3", "3"),
    "Sanford": ("Conejos", "2", None),
    "San Luis": (None, "4", None),
}

# Special districts whose use tax applies to a vehicle and whose DR 1002
# boundary covers a whole county or named cities. Partial districts (RTD
# outside Denver, Boulder and Jefferson counties; Roaring Fork's El Jebel
# area; Confluence's southwest Eagle County) are a nuance, not a rate.
WHOLE_COUNTY = {
    # RTD 1% and CD (Scientific and Cultural Facilities) 0.1%
    "Denver": ("1.1", "RTD and CD"), "Boulder": ("1.1", "RTD and CD"),
    "Jefferson": ("1.1", "RTD and CD"),
    "Adams": ("0.1", "CD"), "Arapahoe": ("0.1", "CD"), "Broomfield": ("0.1", "CD"),
    "Douglas": ("0.1", "CD"),  # except Castle Rock and Larkspur, below
    "Pitkin": ("0.75", "MTS 0.50% and Confluence ECD 0.25%"),
    "Garfield": ("0.25", "Confluence ECD"),
    "Summit": ("0.125", "MHA (vehicles only)"),
    "Montezuma": ("0.4", "HSD"),
}
# City-level district adjustments: (city, county) -> percent added.
CITY_DISTRICTS = {
    ("Castle Rock", "Douglas"): "-0.1",  # outside CD
    ("Larkspur", "Douglas"): "-0.1",  # outside CD
    ("Lone Tree", "Douglas"): "1",  # RTD names Lone Tree
    ("Parker", "Douglas"): "1",  # RTD names Parker
    ("Aspen", "Pitkin"): "0.4", ("Snowmass Village", "Pitkin"): "0.4",  # Roaring Fork
    ("Carbondale", "Garfield"): "1", ("Glenwood Springs", "Garfield"): "1",
    ("Basalt", "Eagle"): "0.8", ("Basalt", "Pitkin"): "0.8", ("New Castle", "Garfield"): "0.8",
    ("Sterling", "Logan"): "0.1",  # South Platte Valley RTA
    ("Green Mountain Falls", "El Paso"): "1", ("Green Mountain Falls", "Teller"): "1",
}
UNINCORPORATED_DISTRICTS = {"Pitkin": "0.4"}  # Roaring Fork: unincorporated Pitkin
# Pikes Peak RTA 1% use tax: "El Paso County limits except the
# municipalities of Fountain, Monument, Palmer Lake".
PPRTA_OUT = {"Fountain", "Monument", "Palmer Lake"}

# DR 1002 names that wrap onto a second line, and Census spellings.
WRAPPED = {"Green Mountain": "Green Mountain Falls"}
CENSUS_ALIASES = {"cityofcreede": "creede", "mountcrestedbutte": "mtcrestedbutte"}

RATE = r"\*?(\d+(?:\.\d+)?)%"
CITY_ROW = re.compile(r"^\*?\s{1,6}(\S.*?)\s{2,}(\S.*?)\s{2,}(.+?)\s{2,}" + RATE +
                      r"\s+(\*?[\d.]+%|\*?-)\s+(\*?[\d.]+%|-)\s+(\S.*?)(?:\s{2,}(.*))?$")
COUNTY_ROW = re.compile(r"^\*?\s{1,6}([A-Z][A-Za-z .]+?)\s{2,}(.+?)\s{2,}" + RATE +
                        r"\s+(\*?[\d.]+%|\*?-)\s+(\*?[\d.]+%|-)\s+(\S.*?)(?:\s{2,}(.*))?$")
HOME_ROW = re.compile(r"^\*?\s{1,6}(\S.*?)\s{2,}\S.*?\s{2,}\*?\d{3}-[\d-]*\s+(.+?)\s{2,}"
                      + RATE + r"\s+(\*?[\d.]+%|\*?-)\s+(\*?[\d.]+%|-)(?:\s{2,}(.*))?$")


def _pct(text: str):
    text = text.strip().lstrip("*").rstrip("%")
    return None if text in ("", "-") else Decimal(text)


def _section(lines, start: str, end: str):
    i = next(k for k, line in enumerate(lines) if start in line)
    j = next((k for k, line in enumerate(lines) if end and k > i and end in line),
             len(lines))
    return lines[i:j]


def _vehicle(applies: str) -> bool:
    return "Motor Vehicles" in applies or applies.startswith("General")


def read_dr1002(path: str):
    """(cities, counties): (city, county) -> use % on a vehicle;
    county -> use % on a vehicle."""
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    cities, counties = {}, {}
    for line in _section(lines, "State-Collected City Sales Tax", "County Sales Tax"):
        m = CITY_ROW.match(line)
        if m:
            name, county, use, applies = m.group(1), m.group(2), m.group(6), m.group(7)
            rate = _pct(use) if _vehicle(applies) else None
            name = WRAPPED.get(name, name)
            for one in (c.strip() for c in county.split(",") if c.strip()):
                cities[(name, one)] = rate or Decimal("0")
    for line in _section(lines, "Broomfield and Denver are self-collected", "Home Rule Cities"):
        m = COUNTY_ROW.match(line)
        if m:
            rate = _pct(m.group(5)) if _vehicle(m.group(6)) else None
            counties[m.group(1).strip()] = rate or Decimal("0")
    home = _section(lines, "Home Rule Cities For Which", "")
    for k, line in enumerate(home):
        m = HOME_ROW.match(line)
        if not m:
            continue
        where = m.group(2).strip()
        if where.endswith(","):  # the county cell wraps onto the next line
            nxt = home[k + 1][60:100].strip() if k + 1 < len(home) else ""
            where = f"{where} {nxt}"
        use = _pct(m.group(5)) or Decimal("0")
        if "Motor Vehicles are Exempt" in (m.group(6) or ""):
            use = Decimal("0")  # the city's own note; a nuance asks the certifier
        for county in (c.strip() for c in where.split(",") if c.strip()):
            cities[(m.group(1).strip(), county)] = use
    for name, (county, _sales, use) in JULY_2026.items():
        keys = [k for k in cities if k[0] == name] or [(name, county)]
        for key in keys:
            if use is None:
                cities[key] = Decimal("0")
            elif cities.get(key, Decimal("0")) != 0 or name == "Hugo":
                cities[key] = Decimal(use)
    return cities, counties


def city_area(name: str, county: str) -> str:
    return f"{name}, {county} County"


def county_area(county: str) -> str:
    return f"{county} County, unincorporated area"


def area_rates(cities, counties, all_counties):
    out = {}
    for county in sorted(all_counties):
        rate = counties.get(county, Decimal("0"))
        rate += Decimal(WHOLE_COUNTY.get(county, ("0", ""))[0])
        rate += Decimal(UNINCORPORATED_DISTRICTS.get(county, "0"))
        if county == "El Paso":
            rate += 1
        out[county_area(county)] = rate
    for (name, county), use in sorted(cities.items()):
        rate = use + counties.get(county, Decimal("0"))
        rate += Decimal(WHOLE_COUNTY.get(county, ("0", ""))[0])
        rate += Decimal(CITY_DISTRICTS.get((name, county), "0"))
        if county == "El Paso" and name not in PPRTA_OUT:
            rate += 1
        out[city_area(name, county)] = rate
    return {k: str(v.normalize()) if v else "0" for k, v in out.items()}


def _key(name: str) -> str:
    return re.sub(r"[^a-z]+", "", name.lower())


def build(dr1002: str, zcta_place: str, zcta_county: str):
    cities, counties = read_dr1002(dr1002)
    by_key = defaultdict(list)  # folded city name -> [(name, county)]
    for name, county in cities:
        by_key[_key(name)].append((name, county))
    zip_land: dict = {}
    city_parts = defaultdict(lambda: defaultdict(int))
    unmatched = set()
    with open(zcta_place, encoding="utf-8-sig", newline="") as handle:
        for rec in csv.DictReader(handle, delimiter="|"):
            zcta, place = rec["GEOID_ZCTA5_20"], rec["GEOID_PLACE_20"]
            if not zcta or not place.startswith(STATE_FIPS):
                continue
            zip_land[zcta] = int(rec["AREALAND_ZCTA5_20"] or 0)
            name = rec["NAMELSAD_PLACE_20"]
            if name.endswith(" CDP"):
                continue
            key = _key(re.sub(r" (city and county|city|town)$", "", name))
            key = CENSUS_ALIASES.get(key, key)
            if key not in by_key:
                unmatched.add(name)
                continue
            city_parts[zcta][key] += int(rec["AREALAND_PART"] or 0)
    county_parts = defaultdict(dict)
    with open(zcta_county, encoding="utf-8-sig", newline="") as handle:
        for rec in csv.DictReader(handle, delimiter="|"):
            zcta, fips = rec["GEOID_ZCTA5_20"], rec["GEOID_COUNTY_20"]
            if not zcta or not fips.startswith(STATE_FIPS):
                continue
            zip_land[zcta] = int(rec["AREALAND_ZCTA5_20"] or 0)
            county = rec["NAMELSAD_COUNTY_20"].removesuffix(" County")
            county = county.removesuffix(" city and")  # "Denver" / "Broomfield"
            county_parts[zcta][county] = int(rec["AREALAND_PART"] or 0)
    if unmatched:
        print("Census places with no DR 1002 city (left out):", sorted(unmatched),
              file=sys.stderr)
    all_counties = {c for parts in county_parts.values() for c in parts}
    rates = area_rates(cities, counties, all_counties)
    is_private = _private_check()
    for area in rates:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")

    def counts(land: int, total: int) -> bool:
        return land >= MIN_LAND or (total and Decimal(land) / total >= MIN_SHARE)

    zips = {}
    for zcta in sorted(set(city_parts) | set(county_parts)):
        total = zip_land.get(zcta, 0)
        touched = county_parts[zcta]
        found = []
        in_cities = defaultdict(int)
        for key, land in city_parts[zcta].items():
            homes = [(n, c) for n, c in by_key[key] if c in touched] or by_key[key][:1]
            in_cities[homes[0][1]] += land  # land split across counties is not known
            if not counts(land, total):
                continue
            for name, county in homes:
                found.append((land, city_area(name, county)))
        for county, land in touched.items():
            rest = land - in_cities[county]
            if rest > 0 and counts(rest, total):
                found.append((rest, county_area(county)))
        if found:
            zips[zcta] = list(dict.fromkeys(
                a for _, a in sorted(found, key=lambda x: (-x[0], x[1]))))
    return rates, zips


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dr1002", required=True)
    ap.add_argument("--zcta-place", required=True)
    ap.add_argument("--zcta-county", required=True)
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    args = ap.parse_args(argv)
    rates, zips = build(args.dr1002, args.zcta_place, args.zcta_county)
    edition = {
        "good_from": args.good_from, "good_through": args.good_through,
        "source": (f"Colorado DOR, DR 1002 Colorado Sales/Use Tax Rates, January 2026 "
                   f"({DR1002_URL}), with the changes effective July 1, 2026 "
                   f"({CHANGES_URL}): the use tax rates on a vehicle of the city, county "
                   "and whole-county special districts where the buyer registers"),
        "rates_percent": dict(sorted(rates.items())),
    }
    (TABLES / "co_local_rates.json").write_text(
        json.dumps({"editions": [edition]}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8")
    (TABLES / "co_zip_areas.json").write_text(json.dumps({
        "source": ("U.S. Census Bureau 2020 ZCTA-to-place and ZCTA-to-county relationship "
                   f"files ({CENSUS_URL}), matched to DR 1002 city rows. DOR publishes no "
                   "ZIP file; every ZIP lists each incorporated city and unincorporated "
                   "county area holding at least 1% of its land or 250,000 square "
                   "meters, most land first"),
        "zips": zips}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas, {len(zips)} ZIPs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
