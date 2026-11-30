"""Build Arizona's local vehicle rate table (decision 33).

Arizona sources a retail sale "to the seller's business location if the
seller receives the order at a business location in this state" (A.R.S.
42-5040(A)), county excise tax follows the state's rules (A.R.S.
42-6103), and a city taxes a retail sale "at the tax rate of the city or
town of such seller's location" (Model City Tax Code 460(f)). So the
store names its own area at setup, and the buyer's ZIP never picks the
local rate.

Rates come from ADOR's monthly "All Business Classifications" CSV,
business code 017 (Retail). A county's 017 rate is the state 5.6% plus
the county excise tax; a city's 017 rate is the city tax alone. So each
area's local rate is (county 017 - 5.6) + city 017, and an area outside
any city is the county's part alone. The CSV has no county for a city;
the county comes from Table 5 of ADOR's rate table PDF (``pdftotext
-layout``), which prints it beside each city's region code.

Left out on purpose, so a store there types its own rate (a stop):

* a city with a single-item tier on retail sales (a lower rate on all or
  part of an item over a dollar amount: Phoenix, Glendale, Avondale and
  27 others). The sheet cannot hold a rate that changes with the price
  inside one area.
* Yuma: ADOR's table says "Retail tax on portion of single item over
  $35,000 is taxed at zero", a city limit the sheet cannot hold.
* reservations, special taxing districts and statewide codes (three
  letter codes other than the 15 counties).

``--override CODE=RATE`` sets a city's 017 rate where ADOR's table says
its CSV is out of date (Winslow: "The new rate will be implemented
beginning December 1, 2026. Department is actively updating its
accounting system to apply the 2% rate from July 1, 2026 to November 30,
2026").

Usage (a developer step, once a month):

    python scripts/build_az_place_tables.py --csv TPT_RATETABLE_ALL_11012026.csv \
        --csv-url https://azdor.gov/sites/default/files/document/TPT_RATETABLE_ALL_11012026.csv \
        --pdf-text TPT_RATETABLE_12012026.txt --label "November 2026" \
        --from 2026-11-01 --through 2026-11-30 --override WS=2

Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _private_check  # noqa: E402

STATE = Decimal("5.6")
COUNTIES = {
    "APA": "Apache", "COH": "Cochise", "COC": "Coconino", "GLA": "Gila", "GRA": "Graham",
    "GRN": "Greenlee", "LAP": "La Paz", "MAR": "Maricopa", "MOH": "Mohave", "NAV": "Navajo",
    "PMA": "Pima", "PNL": "Pinal", "STC": "Santa Cruz", "YAV": "Yavapai", "YMA": "Yuma",
}
# Table 5 prints these two cities' counties broken across lines, so the
# header pattern misses them; read by eye from the same table.
WRAPPED = {"PE": ("Peoria", "MAR/YAV"), "WM": ("Winkelman", "GLA/PNL")}
# Yuma: "NOTE: Retail tax on portion of single item over $35,000 is taxed
# at zero" (Table 5); the CSV has no row for it.
LIMITED = {"YM"}
HEADER = re.compile(r"(?:^\s*|\s{2,})([A-Z][A-Za-z.'-]*(?: [A-Za-z.'-]+)*)\s{2,}([A-Z]{2})\s{2,}"
                    r"([A-Z]{3}(?:/[A-Z]{3})*)\b")


def city_counties(pdf_text: str, codes: set) -> dict:
    found = dict(WRAPPED)
    for line in pdf_text.splitlines():
        for m in HEADER.finditer(line):
            if m.group(2) in codes:
                found.setdefault(m.group(2), (m.group(1).strip(), m.group(3)))
    missing = sorted(codes - set(found))
    if missing:
        raise SystemExit(f"No Table 5 county for city codes {missing}.")
    for code, (_, counties) in found.items():
        for c in counties.split("/"):
            if c not in COUNTIES:
                raise SystemExit(f"{code}: unknown county code {c}.")
    return found


def read_rates(csv_path: Path, pdf_text: str, overrides: dict) -> dict:
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    retail = {}
    tiered = set()
    for r in rows:
        name = r["BusinessCodesName"].upper()
        if r["BusinessCode"] == "017":
            if r["TaxRateType"] != "Percent":
                raise SystemExit(f"Retail row not a percent: {r}")
            if r["RegionCode"] in retail:
                raise SystemExit(f"Two retail rows for {r['RegionCode']}.")
            retail[r["RegionCode"]] = Decimal(r["TaxRate"])
        elif "SINGLE ITEM" in name and not name.startswith(("MARKETPLACE", "USE TAX")):
            tiered.add(r["RegionCode"])
    for code in COUNTIES:
        if code not in retail or retail[code] < STATE:
            raise SystemExit(f"County {code} has no retail rate at or above 5.6%.")
    cities = {c for c in retail if len(c) == 2}
    # PZ is Phoenix's special taxing district; it is tiered like Phoenix.
    built = cities - tiered - LIMITED - {"PZ"}
    names = city_counties(pdf_text, built)
    for code, rate in overrides.items():
        if code not in cities:
            raise SystemExit(f"Override for unknown city code {code}.")
        retail[code] = rate
    rates = {}
    for code, county in COUNTIES.items():
        rates[f"{county} County, outside city limits ({code})"] = retail[code] - STATE
    for code in sorted(built):
        city, counties = names[code]
        for c in counties.split("/"):
            rates[f"{city}, {COUNTIES[c]} County ({code}/{c})"] = retail[c] - STATE + retail[code]
    return {k: str(v.normalize()) if v else "0" for k, v in rates.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--csv", required=True)
    ap.add_argument("--csv-url", required=True)
    ap.add_argument("--pdf-text", required=True)
    ap.add_argument("--label", required=True, help='e.g. "November 2026"')
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    ap.add_argument("--override", action="append", default=[])
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)
    overrides = {o.split("=")[0]: Decimal(o.split("=")[1]) for o in args.override}
    rates = read_rates(Path(args.csv), Path(args.pdf_text).read_text(encoding="utf-8"),
                       overrides)
    is_private = _private_check()
    for area in rates:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")
    source = (f"Arizona Department of Revenue, TPT rate table, {args.label} ({args.csv_url}): "
              "business code 017 Retail; local rate = county 017 less the 5.6% state rate, "
              "plus the city's 017 rate; counties of each city from Table 5 of the "
              "December 1, 2026 (Revised) rate table PDF")
    if overrides:
        source += "; " + (args.note or ", ".join(f"{k} set to {v}" for k, v in overrides.items()))
    edition = {"good_from": args.good_from, "good_through": args.good_through,
               "source": source, "rates_percent": dict(sorted(rates.items()))}
    out = TABLES / "az_local_rates.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"editions": []}
    kept = [e for e in old["editions"] if e.get("good_from") != args.good_from]
    kept.append(edition)
    kept.sort(key=lambda e: e["good_from"])
    out.write_text(json.dumps({
        "state": "AZ",
        "note": ("County excise plus city privilege tax on retail sales in percent (the "
                 "state's 5.6% left out), keyed by city, county and ADOR region codes. "
                 "Arizona sources a dealer's retail sale to the seller's business location, "
                 "so the store names its own area at setup. Cities with a single-item tier "
                 "and Yuma are not built in."),
        "editions": kept}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    zip_out = TABLES / "az_zip_areas.json"
    if not zip_out.is_file():
        zip_out.write_text(json.dumps({
            "source": ("None: A.R.S. 42-5040(A) sources an Arizona retail sale to the "
                       "seller's business location, the dealership, so the store names its "
                       "own area at setup and the buyer's ZIP never picks the local rate"),
            "zips": {}}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
