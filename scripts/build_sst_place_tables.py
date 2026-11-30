"""Build a place-rate state's local rate and ZIP-to-area tables (decision 33)
from the state's Streamlined Sales Tax (SST) rate and boundary files.

Every SST member state publishes, each quarter, a rate file and a
boundary file in one format through the Streamlined Sales Tax Governing
Board: https://www.streamlinedsalestax.org/ratesandboundry/ . The
boundary file maps every address range, ZIP+4 and five-digit ZIP to the
county, place (city) and special districts that tax there; the rate file
gives each jurisdiction's rate by date.

Usage (a developer step, run when the state publishes a new quarter):

    python scripts/build_sst_place_tables.py KS \
        --boundary KSB2026Q4AUG19.csv --rates KSR2026Q4AUG19.csv \
        --places st20_ks_place2020.txt --counties st20_ks_cou2020.txt \
        --from 2026-10-01 --through 2026-12-31 --types 00,01 \
        --rates-source "..." --boundary-source "..."

``--types`` names the SST jurisdiction types whose rates a vehicle sale
pays locally: 00 is a county, 01 a place (city); a state's vehicle rule
decides whether special districts (other codes) count. ``--city-cap``
and similar vehicle rules live in the state's table, not here.

A local tax area is one mix of county, place and counted districts. Its
rate is the sum of their rates on the quarter's first day; the script
stops if any counted rate changes inside the quarter, so an edition never
carries a rate that is wrong for part of its dates. Each ZIP lists every
area any of its address, ZIP+4 or ZIP records touch in the quarter, so a
ZIP crossing a city line makes the clerk pick (decision 32's rule). The
areas are listed by how many of the ZIP's records fall in each, most
first, so the clerk sees the likeliest area at the top; the app still
never picks for them.

Names come from the Census Bureau's 2020 FIPS place and county code
files (https://www2.census.gov/geo/docs/reference/codes2020/). A place
code the 2020 file does not list ships as ``Place <FIPS>``. A name
holding a private word (the public-tree scan) ships as its code.

Standard library only. The SST files are CSV with no header: boundary
fields 0 record type (A address, 4 ZIP+4, Z ZIP), 1-2 begin and end
dates, 15 the ZIP of an address record, 17 and 19 the low and high ZIP
of a ZIP+4 or ZIP record, 24 county FIPS, 25 place FIPS, then from 29
twenty triples of (district code source, district code, district type).
Rate fields: 0 state FIPS, 1 jurisdiction type, 2 jurisdiction code,
3 general intrastate rate (a fraction), 7-8 begin and end dates.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

TABLES = Path(__file__).resolve().parents[1] / "src/dealerpaperwork/tables"


def _day(text: str) -> date:
    text = text.strip()
    if text.startswith("9999") or text.startswith("2999") or text.startswith("2099"):
        return date.max
    return date(int(text[:4]), int(text[4:6]), int(text[6:8]))


def _private_check():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import scan_public_tree as scan
    hashes = scan.load_term_hashes(Path(__file__).resolve().parent / "private-terms.sha256")
    return lambda name: any(scan.term_hash(tok) in hashes
                            for tok in scan.TOKEN.findall(name.lower()))


def _census_names(path: Path, code_field: str, name_field: str) -> dict:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row[code_field]: row[name_field]
                for row in csv.DictReader(handle, delimiter="|")}


_PLACE_SUFFIXES = (" city", " town", " village", " borough", " municipality",
                   " city and borough", " (balance)")


def place_name(full: str) -> str:
    """"Bentonville city" -> "Bentonville"."""
    for suffix in sorted(_PLACE_SUFFIXES, key=len, reverse=True):
        if full.endswith(suffix):
            return full[:-len(suffix)]
    return full


def load_rates(path: Path, start: date, end: date) -> dict:
    """(type, code) -> rate as a percent Decimal for the window. Stops if a
    rate changes inside the window."""
    found: dict = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) < 9 or not row[0].strip():
                continue
            begin, finish = _day(row[7]), _day(row[8])
            if finish < start or begin > end:
                continue
            key = (row[1].strip(), row[2].strip())
            if begin > start or finish < end:
                raise SystemExit(f"Rate for {key} changes inside {start}..{end}; "
                                 "split the edition.")
            rate = (Decimal(row[3].strip()) * 100).normalize()
            if key in found and found[key] != rate:
                raise SystemExit(f"Two rates for {key} in the window.")
            found[key] = rate
    return found


def build(args) -> tuple:
    start, end = date.fromisoformat(args.date_from), date.fromisoformat(args.through)
    types = set(args.types.split(","))
    rates = load_rates(Path(args.rates), start, end)
    places = _census_names(Path(args.places), "PLACEFP", "PLACENAME")
    counties = _census_names(Path(args.counties), "COUNTYFP", "COUNTYNAME")
    is_private = _private_check()
    areas: dict[str, Decimal] = {}
    zips: dict = defaultdict(lambda: defaultdict(int))
    missing: set = set()

    def area_for(county: str, place: str, districts: tuple) -> str:
        cname = counties.get(county, f"County {county}") if county else ""
        if is_private(cname):
            cname = f"County {county}"
        parts = []
        rate = Decimal("0")
        if "00" in types and county:
            if ("00", county) not in rates:
                missing.add(("00", county))
            rate += rates.get(("00", county), Decimal("0"))
        if place and "01" in types:
            pname = place_name(places.get(place, f"Place {place}"))
            if is_private(pname):
                pname = f"Place {place}"
            parts.append(f"{pname}, {cname}" if cname else pname)
            if ("01", place) not in rates:
                missing.add(("01", place))
            rate += rates.get(("01", place), Decimal("0"))
        else:
            parts.append(f"{cname}, outside city limits" if cname
                         else "Outside city limits")
        for dtype, code in districts:
            if dtype in types:
                parts.append(f"district {code}")
                if (dtype, code) not in rates:
                    missing.add((dtype, code))
                rate += rates.get((dtype, code), Decimal("0"))
        name = " + ".join(parts)
        if name in areas and areas[name] != rate:
            raise SystemExit(f"Area {name!r} has two rates.")
        areas[name] = rate
        return name

    with Path(args.boundary).open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        for row in csv.reader(handle):
            if not row or row[0] not in ("A", "4", "Z"):
                continue
            if _day(row[2]) < start or _day(row[1]) > end:
                continue
            if row[0] == "A":
                lo = hi = row[15].strip()
            else:
                lo, hi = row[17].strip(), row[19].strip()
            if not (lo.isdigit() and hi.isdigit()):
                continue
            districts = tuple(
                (row[i + 2].strip(), row[i + 1].strip())
                for i in range(29, min(len(row) - 2, 89), 3) if row[i + 1].strip())
            name = area_for(row[24].strip(), row[25].strip(), districts)
            for z in range(int(lo), int(hi) + 1):
                zips[f"{z:05d}"][name] += 1
    if missing:
        # A boundary names a jurisdiction the rate file has no row for in
        # the window: it taxes at 0 (an unincorporated place with no city
        # tax). Reported so the developer can check.
        print(f"{len(missing)} jurisdictions with no rate row (taxed at 0):",
              sorted(missing)[:20], file=sys.stderr)
    rates_out = {"editions": [{
        "good_from": start.isoformat(), "good_through": end.isoformat(),
        "source": args.rates_source,
        "rates_percent": {k: format(v.normalize(), "f") for k, v in sorted(areas.items())},
    }]}
    zips_out = {"source": args.boundary_source,
                "zips": {z: [n for n, _c in sorted(v.items(), key=lambda i: (-i[1], i[0]))]
                         for z, v in sorted(zips.items())}}
    return rates_out, zips_out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("state")
    p.add_argument("--boundary", required=True)
    p.add_argument("--rates", required=True)
    p.add_argument("--places", required=True)
    p.add_argument("--counties", required=True)
    p.add_argument("--from", dest="date_from", required=True)
    p.add_argument("--through", required=True)
    p.add_argument("--types", default="00,01")
    p.add_argument("--rates-source", required=True)
    p.add_argument("--boundary-source", required=True)
    args = p.parse_args(argv)
    st = args.state.lower()
    rates_out, zips_out = build(args)
    (TABLES / f"{st}_local_rates.json").write_text(
        json.dumps(rates_out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (TABLES / f"{st}_zip_areas.json").write_text(
        json.dumps(zips_out, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    zips = zips_out["zips"]
    crossing = sum(1 for v in zips.values() if len(v) > 1)
    print(f"{args.state}: {len(rates_out['editions'][0]['rates_percent'])} areas, "
          f"{len(zips)} ZIPs, {crossing} cross an area line.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
