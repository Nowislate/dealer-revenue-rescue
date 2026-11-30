"""Build Alabama's local vehicle rate table (decision 33).

Alabama dealers "must collect the city and county taxes where the
dealership is located" (ALDOR and ADAA, Guidelines for Automobile
Dealers, December 2026). So the store names its own area at setup, and
the buyer's ZIP never picks the local rate.

Vehicles have their own local rate: ALDOR's rate file lists it as
TaxType ``ST`` with Rate Type ``AUTO``, apart from the general rate.
Both a city tax and a county tax apply (Rule 810-6-5-.04.01(4)). A city
row's ``County Code`` names the county locality whose rate applies
inside that city ("used as a cross reference in determining the
associated county tax rates applicable to a municipality", ALDOR's file
help). So each area here is one city in one county: the city's AUTO
rate plus the AUTO rate of the county locality its row names.

Left out on purpose, so a store there types its own rate (a stop):
police jurisdictions (outside city limits, where the county rate that
applies is not named by the file), unincorporated areas, a city whose
rows name two county localities in the same county (the file does not
say whether they stack or split city limits from police jurisdiction:
Mobile, Tuscaloosa, Madison City and 46 others), the
"unabated" rows (78xx and 79xx, for abated taxpayers), and a city with
no AUTO row of its own.

Usage (a developer step, once a month; ALDOR overwrites the file):

    curl -O https://www.revenue.alabama.gov/wp-content/uploads/2024/03/taxrates_current.csv
    python scripts/build_al_place_tables.py --csv taxrates_current.csv \
        --month "November 2026" --from 2026-11-01 --through 2026-11-30

Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _private_check  # noqa: E402

CSV_URL = "https://www.revenue.alabama.gov/wp-content/uploads/2024/03/taxrates_current.csv"


def title(name: str) -> str:
    small = {"and", "of"}
    words = name.strip().lower().split()
    return " ".join(w if w in small else w[:1].upper() + w[1:] for w in words)


def read_rates(path: Path, latest: date) -> dict:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.DictReader(fh)
                if r["TaxType"] == "ST" and r["Rate Type"] == "AUTO"]
    if not rows:
        raise SystemExit("No ST/AUTO rows: is this ALDOR's taxrates_current.csv?")
    for r in rows:
        if r["Inactive Date"].strip():
            raise SystemExit(f"Row has an inactive date: {r}")
        active = r["Active Date"].strip()
        if date(int(active[:4]), int(active[4:6]), int(active[6:])) > latest:
            raise SystemExit(f"Row starts after the edition: {r}")
    county = {r["Locality Code"]: r for r in rows if r["Locality Code"].startswith("7")}
    base = {r["County Number"].zfill(2): r for r in county.values()
            if int(r["Locality Code"]) <= 7067}
    county = {k: v for k, v in county.items() if not v["Locality Name"].startswith("UNABA")}
    rates = {}
    # A city with two rows in the same county names two county localities
    # (one for its city limits, one for its police jurisdiction, or two
    # that stack). The file does not say which, so that city is left out.
    seen: dict = {}
    for r in rows:
        if r["Locality Code"].startswith("9") and r["County Code"].strip() in county:
            key = (r["Locality Code"], county[r["County Code"].strip()]["County Number"].zfill(2))
            seen[key] = seen.get(key, 0) + 1
    for r in rows:
        if not r["Locality Code"].startswith("9") or r["Locality Name"].startswith("UNABA"):
            continue
        code = r["County Code"].strip()
        if code not in county:
            raise SystemExit(f"City row names no county locality with an AUTO rate: {r}")
        c = county[code]
        if seen[(r["Locality Code"], c["County Number"].zfill(2))] > 1:
            continue
        home = base.get(c["County Number"].zfill(2))
        if home is None:
            raise SystemExit(f"No county row for county number {c['County Number']}: {r}")
        county_name = title(home["Locality Name"].split(" CO")[0])
        name = f"{title(r['Locality Name'])}, {county_name} County ({r['Locality Code']}/{code})"
        if name in rates:
            raise SystemExit(f"Two rows named {name}.")
        total = Decimal(r["Rate"]) + Decimal(c["Rate"])
        rates[name] = str(total.normalize()) if total else "0"
    return rates


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--csv", required=True)
    ap.add_argument("--month", required=True, help='as ALDOR labels the file, e.g. "November 2026"')
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    args = ap.parse_args(argv)
    rates = read_rates(Path(args.csv), date.fromisoformat(args.good_through))
    is_private = _private_check()
    for area in rates:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")
    edition = {
        "good_from": args.good_from, "good_through": args.good_through,
        "source": (f"Alabama Department of Revenue, local tax rates file "
                   f"taxrates_current.csv (\"Updated for {args.month}\", {CSV_URL}): "
                   "TaxType ST, Rate Type AUTO; each area is a city's AUTO rate plus the "
                   "AUTO rate of the county locality its row names in County Code"),
        "rates_percent": dict(sorted(rates.items())),
    }
    out = TABLES / "al_local_rates.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"editions": []}
    kept = [e for e in old["editions"] if e.get("good_from") != args.good_from]
    kept.append(edition)
    kept.sort(key=lambda e: e["good_from"])
    out.write_text(json.dumps({
        "state": "AL",
        "note": ("Combined city and county automotive sales tax in percent, keyed by "
                 "city, county and ALDOR locality codes (city/county). An Alabama dealer "
                 "collects the city and county tax where the dealership is located, so "
                 "the store names its own area at setup. Police jurisdictions, "
                 "unincorporated areas and cities whose rows name two county "
                 "localities in one county are not built in."),
        "editions": kept}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    zip_out = TABLES / "al_zip_areas.json"
    if not zip_out.is_file():
        zip_out.write_text(json.dumps({
            "source": ("None: an Alabama dealer collects the city and county tax where the "
                       "dealership is located (ALDOR Guidelines for Automobile Dealers), so "
                       "the store names its own area at setup and the buyer's ZIP never "
                       "picks the local rate"),
            "zips": {}}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
