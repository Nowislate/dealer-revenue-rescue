"""Build Washington's local vehicle rate table (decision 33).

Washington sources a dealer's in-state vehicle sale to the dealership,
"the location at or from which delivery is made" (WAC 458-20-145(301),
Example 21: a Federal Way buyer's car is sourced to the Fife dealer
even when delivered to Federal Way). So the store names its own area at
setup, and the buyer's ZIP does not pick the local rate.

Vehicles use their own local rates: RCW 82.14.450(4) exempts motor
vehicle sales from a city's or county's public safety tax, and DOR
publishes the vehicle rates each quarter as "Car Dealers and Leasing
Companies Local Sales & Use Tax Rates"
(https://dor.wa.gov/taxes-rates/sales-use-tax-rates/local-sales-use-tax/local-sales-use-tax-rate-history-motor-vehicle-sales-or-leases).
Each row carries a location code in one of two columns (the special
vehicle code, or the regular code where the rates match); the area name
here carries whichever code the row has.

Usage (a developer step, once per quarter). DOR's flyer is a PDF; turn
it into text with poppler's ``pdftotext -layout`` first, then:

    python scripts/build_wa_place_tables.py --text Q426.txt \
        --pdf-url https://dor.wa.gov/sites/default/files/2026-08/Q426_MVET-flyer-by-county.pdf \
        --from 2026-10-01 --through 2026-12-31

The script stops unless every row's combined rate equals its local rate
plus the 6.5% state rate, so a misread column cannot ship.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _private_check  # noqa: E402

COUNTIES = (
    "Adams", "Asotin", "Benton", "Chelan", "Clallam", "Clark", "Columbia", "Cowlitz",
    "Douglas", "Ferry", "Franklin", "Garfield", "Grant", "Grays Harbor", "Island",
    "Jefferson", "King", "Kitsap", "Kittitas", "Klickitat", "Lewis", "Lincoln", "Mason",
    "Okanogan", "Pacific", "Pend Oreille", "Pierce", "San Juan", "Skagit", "Skamania",
    "Snohomish", "Spokane", "Stevens", "Thurston", "Wahkiakum", "Walla Walla", "Whatcom",
    "Whitman", "Yakima")
# A row: county, location name, one or two code cells (a code or "no data";
# a few rows print one code and leave the other cell blank), then the
# local, state and combined rates.
ROW = re.compile(r"^(?P<county>" + "|".join(COUNTIES) + r")\s+(?P<name>\S.*?)\s+"
                 r"(?P<mv>\d{3,4}|no data)(?:\s+(?P<reg>\d{3,4}|no data))?\s+"
                 r"(?P<local>\.\d{4})\s+(?P<state>\.\d{4})\s+(?P<combined>\.\d{4})\s*$")
STATE = Decimal(".0650")
STATE_TEXT = ".0650"


def read_rows(text: str) -> dict:
    rates = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if not m:
            if STATE_TEXT in line:
                raise SystemExit(f"Row not read: {line.strip()}")
            continue
        local, state, combined = (Decimal(m[k]) for k in ("local", "state", "combined"))
        if state != STATE or local + state != combined:
            raise SystemExit(f"Row does not add up: {line.strip()}")
        code = m["mv"] if m["mv"] != "no data" else m["reg"]
        if not code or code == "no data":
            raise SystemExit(f"Row has no location code: {line.strip()}")
        name = f"{m['name'].strip()}, {m['county'].strip()} County ({code})"
        if name in rates:
            raise SystemExit(f"Two rows named {name}.")
        rates[name] = str((local * 100).normalize())
    return rates


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--text", required=True)
    ap.add_argument("--pdf-url", required=True)
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    args = ap.parse_args(argv)
    text = Path(args.text).read_text(encoding="utf-8")
    m = re.search(r"Effective (\w+ \d+ - \w+ \d+, \d{4})", text)
    if not m:
        raise SystemExit("The flyer's effective dates were not found.")
    rates = read_rows(text)
    is_private = _private_check()
    for area in rates:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")
    edition = {
        "good_from": args.good_from, "good_through": args.good_through,
        "source": (f"Washington DOR, Car Dealers and Leasing Companies Local Sales & Use "
                   f"Tax Rates, effective {m.group(1)} ({args.pdf_url}): the local rate "
                   "column, which leaves out the public safety tax vehicles are exempt "
                   "from (RCW 82.14.450(4))"),
        "rates_percent": dict(sorted(rates.items())),
    }
    out = TABLES / "wa_local_rates.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"editions": []}
    kept = [e for e in old["editions"] if e.get("good_from") != args.good_from]
    kept.append(edition)
    kept.sort(key=lambda e: e["good_from"])
    out.write_text(json.dumps({"editions": kept}, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    zip_out = TABLES / "wa_zip_areas.json"
    if not zip_out.is_file():
        zip_out.write_text(json.dumps({
            "source": ("None: WAC 458-20-145(301) sources a Washington dealer's vehicle "
                       "sale to the dealership, so the store names its own area at setup "
                       "and the buyer's ZIP never picks the local rate"),
            "zips": {}}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas, effective {m.group(1)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
