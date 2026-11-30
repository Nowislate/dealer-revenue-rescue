"""Build Missouri's local rate and ZIP-to-area tables (decision 33) from
the Missouri Department of Revenue's quarterly rate files.

Missouri taxes a vehicle at every local sales tax of the buyer's address
(RSMo 144.069). DOR publishes, each quarter
(https://dor.mo.gov/taxation/business/tax-types/sales-use/):

* the jurisdiction file, ``dor-jurisdiction-total-rate-q4-2026.xlsx``:
  one row per mix of county, city and districts, keyed by a jurisdiction
  code (city FIPS - county FIPS - sequence), with its total sales rate
  including the 4.225% state rate;
* the boundary database, ``dor-boundary-database-q4-2026.csv``: every
  address range, ZIP+4 and ZIP to its jurisdiction code.

Usage (a developer step, run when DOR publishes a new quarter):

    python scripts/build_mo_place_tables.py \
        --jurisdictions dor-jurisdiction-total-rate-q4-2026.xlsx \
        --boundary dor-boundary-database-q4-2026.csv \
        --places st29_mo_place2020.txt --counties st29_mo_cou2020.txt \
        --from 2026-10-01 --through 2026-12-31 --label "Q4 2026"

Each area is one jurisdiction code; its local rate is the file's sales
rate less the state's 4.225%. A ZIP lists every jurisdiction its records
touch, most records first, and the clerk picks (decision 32's rule).
Area names come from the Census 2020 FIPS place and county files, with
the jurisdiction code, because one city holds several district mixes.
Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _census_names, _day, _private_check, place_name  # noqa: E402
from xlsx_rows import rows  # noqa: E402

STATE_RATE = Decimal("4.225")
CODE = re.compile(r"^\d{5}-\d{3}-\d{3}$")


def build(args):
    start, end = date.fromisoformat(args.date_from), date.fromisoformat(args.through)
    places = _census_names(Path(args.places), "PLACEFP", "PLACENAME")
    counties = _census_names(Path(args.counties), "COUNTYFP", "COUNTYNAME")
    is_private = _private_check()
    names, rates = {}, {}
    for row in rows(args.jurisdictions):
        if len(row) < 10 or not CODE.match(row[8]):
            continue
        code = row[8]
        total = (Decimal(row[9]) * 100).quantize(Decimal("0.0001"))
        local = (total - STATE_RATE).normalize()
        if local < 0:
            raise SystemExit(f"{code}: total {total} is under the state rate.")
        county = counties.get(row[1], f"County {row[1]}")
        place = place_name(places.get(row[2], "")) if row[2] != "00000" else ""
        if is_private(county):
            county = f"County {row[1]}"
        if place and is_private(place):
            place = f"Place {row[2]}"
        where = f"{place}, {county}" if place else f"{county}, outside city limits"
        names[code] = f"{where} ({code})"
        rates[names[code]] = local
    zips: dict = defaultdict(lambda: defaultdict(int))
    unmatched = 0
    with Path(args.boundary).open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        next(reader)
        for row in reader:
            if not row or row[0] not in ("A", "4", "Z"):
                continue
            if _day(row[2]) < start or _day(row[1]) > end:
                continue
            code = next((v for v in row[29:] if CODE.match(v.strip())), None)
            if code is None or code not in names:
                unmatched += 1
                continue
            lo, hi = (row[15], row[15]) if row[0] == "A" else (row[17], row[19])
            if not (lo.strip().isdigit() and hi.strip().isdigit()):
                continue
            for z in range(int(lo), int(hi) + 1):
                zips[f"{z:05d}"][names[code]] += 1
    if unmatched:
        print(f"{unmatched} boundary rows with no jurisdiction in the rate file.",
              file=sys.stderr)
    rates_out = {"editions": [{
        "good_from": start.isoformat(), "good_through": end.isoformat(),
        "source": (f"Missouri DOR jurisdiction and total rate file, {args.label} "
                   "(https://dor.mo.gov/taxation/business/tax-types/sales-use/), "
                   "sales rate less the 4.225% state rate"),
        "rates_percent": {k: format(v, "f") for k, v in sorted(rates.items())},
    }]}
    zips_out = {"source": (f"Missouri DOR boundary database, {args.label} "
                           "(https://dor.mo.gov/taxation/business/tax-types/sales-use/), "
                           "names from Census 2020 FIPS codes"),
                "zips": {z: [n for n, _c in sorted(v.items(), key=lambda i: (-i[1], i[0]))]
                         for z, v in sorted(zips.items())}}
    return rates_out, zips_out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in ("--jurisdictions", "--boundary", "--places", "--counties",
                 "--through", "--label"):
        p.add_argument(name, required=True)
    p.add_argument("--from", dest="date_from", required=True)
    args = p.parse_args(argv)
    rates_out, zips_out = build(args)
    (TABLES / "mo_local_rates.json").write_text(
        json.dumps(rates_out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (TABLES / "mo_zip_areas.json").write_text(
        json.dumps(zips_out, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    z = zips_out["zips"]
    print(f"MO: {len(rates_out['editions'][0]['rates_percent'])} areas, {len(z)} ZIPs, "
          f"{sum(1 for v in z.values() if len(v) > 1)} cross an area line.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
