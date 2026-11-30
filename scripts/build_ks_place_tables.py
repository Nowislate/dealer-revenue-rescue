"""Build Kansas's local rate table (decision 33).

A Kansas dealer collects "the full rate of state and local sales tax in
effect at the dealer's location" (KDOR Pub. KS-1526). When the buyer's
registration address has a higher local rate, the buyer pays the
difference to the county treasurer at registration (K.S.A. 12-199); a
lower rate earns no refund. So the store names its own area at setup,
and the buyer's ZIP does not pick the local rate the dealer collects.

Rates: KDOR Pub. KS-1700, "All city, county and special jurisdiction tax
rates", one workbook per quarter (https://ksrevenue.gov/salesratechanges.html).
Sheet "Sales Tax Rates": column A the jurisdiction name, C its code
("Business Location and Delivery Sales"), G the effective date (an Excel
day number), H county, I city and J combined special district rates (the
local parts, as fractions). Rows with a blank name are a special
district's address ranges and are skipped. The script stops if a row's
rate takes effect after the edition starts, or if two named rows share a
code with different rates. A name holding a private word (the public-tree
scan) ships as "Jurisdiction <code>".

Usage (a developer step, once per quarter):

    python scripts/build_ks_place_tables.py --rates pub17001026.xlsx \
        --url https://ksrevenue.gov/pdf/pub17001026.xlsx \
        --from 2026-10-01 --through 2026-12-31

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _private_check  # noqa: E402
from xlsx_rows import rows  # noqa: E402

EXCEL_EPOCH = date(1899, 12, 30)


def read_rates(path: str, start: date) -> dict:
    is_private = _private_check()
    rates, by_code = {}, {}
    for row in rows(path, sheet="Sales Tax Rates"):
        row = (list(row) + [""] * 15)[:15]
        name, code, effective = row[0].strip(), row[2].strip(), row[6].strip()
        if not name or not code or name.startswith("Special Jurisdiction"):
            continue
        try:
            parts = [Decimal(row[i] or "0") for i in (7, 8, 9)]
            day = EXCEL_EPOCH + timedelta(days=int(Decimal(effective)))
        except Exception:
            continue  # a cover or heading row
        if day > start:
            raise SystemExit(f"{name} ({code}) takes effect {day}, after {start}.")
        local = (sum(parts) * 100).quantize(Decimal("0.001")).normalize()
        if by_code.get(code, local) != local:
            raise SystemExit(f"Code {code} has two rates.")
        by_code[code] = local
        # A name holding a private word (the public-tree scan) ships as its code.
        rates[f"Jurisdiction {code}" if is_private(name) else f"{name} ({code})"] = str(local)
    return rates


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rates", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    args = ap.parse_args(argv)
    rates = read_rates(args.rates, date.fromisoformat(args.good_from))
    is_private = _private_check()
    for area in rates:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")
    edition = {
        "good_from": args.good_from, "good_through": args.good_through,
        "source": (f"Kansas Department of Revenue, Pub. KS-1700 city, county and special "
                   f"jurisdiction rates ({args.url}): county + city + special district "
                   "columns for each named jurisdiction code"),
        "rates_percent": dict(sorted(rates.items())),
    }
    out = TABLES / "ks_local_rates.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"editions": []}
    kept = [e for e in old["editions"] if e.get("good_from") != args.good_from]
    kept.append(edition)
    kept.sort(key=lambda e: e["good_from"])
    out.write_text(json.dumps({"editions": kept}, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    zip_out = TABLES / "ks_zip_areas.json"
    if not zip_out.is_file():
        zip_out.write_text(json.dumps({
            "source": ("None: a Kansas dealer collects the local rate at the dealership "
                       "(KDOR Pub. KS-1526), so the store names its own area at setup and "
                       "the buyer's ZIP never picks the local rate"),
            "zips": {}}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
