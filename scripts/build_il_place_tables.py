"""Build Illinois's local vehicle rate table (decision 33).

Illinois city and county sales taxes do not reach a titled vehicle:
"Locally imposed sales tax does not apply to: ... items that must be
titled or registered by an agency of Illinois State government and
reported on dealer-filed transaction returns" (IDOR bulletin FY 2025-25).
What a dealer collects on Form ST-556 is the state 6.25% plus the
Regional Transportation Authority tax or the Metro-East Mass Transit
District tax of its own sales location ("If your sales location is in
Cook, DuPage, Kane, Lake, McHenry, or Will County, the RTA tax is
already included in your combined tax rate", ST-9). So the store names
its own county at setup, and the buyer's ZIP never picks the local rate.

IDOR's county/municipality machine-readable file carries an "Auto Sales
Low-Rate" and "Auto Sales High-Rate" for every location (layout guide,
fields 16-17). The high rate in the six RTA counties "only applies if the
auto is licensed in the City of Chicago" (the Chicago Home Rule Use Tax,
a buyer-address rule left to the certifier); in Madison and St. Clair
"the high rate would only apply if the taxpayer were liable for Metro
East District rates". Each area's local rate is the auto rate less the
6.25% state rate:

* "<County> County": the county's low auto rate. Every location in a
  county must carry the same auto columns, or the script stops.
* Madison and St. Clair: "..., Metro East district" (the high rate of
  the district locations) and "..., outside the Metro East district".

Usage (a developer step, each January and July):

    python scripts/build_il_place_tables.py --file ordmache-prior.txt \
        --url https://tax.illinois.gov/content/dam/soi/en/web/tax/research/taxrates/documents/salestaxrates/ordmache-prior.txt \
        --label "effective 08/01/2026" --from 2026-08-01 --through 2026-12-31

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _private_check  # noqa: E402

STATE = Decimal("6.25")
MED = {"MADISON", "ST. CLAIR"}


def rate(text: str) -> Decimal:
    if not text.isdigit() or len(text) != 5:
        raise SystemExit(f"Bad rate field {text!r}.")
    return Decimal(text) / 1000  # v99999 as a percent: 06250 -> 6.25


def county_name(raw: str) -> str:
    words = raw.strip().lower().split()
    name = " ".join(w[:1].upper() + w[1:] for w in words)
    return {"Dupage": "DuPage", "Mchenry": "McHenry", "Dekalb": "DeKalb",
            "Dewitt": "De Witt", "Lasalle": "LaSalle", "St. Clair": "St. Clair"}.get(name, name)


def read_rates(path: Path, effective: str) -> dict:
    autos: dict = {}
    for n, line in enumerate(path.read_text(encoding="latin-1").splitlines(), 1):
        if not line.strip():
            continue
        if len(line) < 132:
            raise SystemExit(f"Line {n} is short.")
        county = line[35:60].strip()
        if not county:  # statewide special-rate rows, no auto columns of their own
            continue
        if line[61:69] > effective:
            raise SystemExit(f"Line {n} starts after {effective}.")
        high, low = rate(line[111:116]), rate(line[116:121])
        autos.setdefault(county, set()).add((high, low, line[121:126], line[126:131]))
    rates = {}
    for county, values in sorted(autos.items()):
        name = county_name(county)
        if county in MED:
            inside = {v for v in values if v[0] > v[1]}
            outside = {v for v in values if v[0] == v[1]}
            if len(inside) != 1 or len(outside) != 1:
                raise SystemExit(f"{county}: expected one district and one outside rate.")
            (hi, lo, _, _), = inside
            (o_hi, _, _, _), = outside
            rates[f"{name} County, Metro East district"] = hi - STATE
            rates[f"{name} County, outside the Metro East district"] = o_hi - STATE
            continue
        if len(values) != 1:
            raise SystemExit(f"{county}: locations disagree on the auto rate: {values}")
        (_, lo, fee, _), = values
        if fee.strip("0"):
            raise SystemExit(f"{county}: an auto fee outside Madison and St. Clair.")
        rates[f"{name} County"] = lo - STATE
    for k, v in rates.items():
        if v < 0:
            raise SystemExit(f"{k}: auto rate under the 6.25% state rate.")
    return {k: str(v.normalize()) if v else "0" for k, v in rates.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--file", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    args = ap.parse_args(argv)
    rates = read_rates(Path(args.file), args.good_from.replace("-", ""))
    is_private = _private_check()
    for area in rates:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")
    edition = {
        "good_from": args.good_from, "good_through": args.good_through,
        "source": (f"Illinois Department of Revenue, county/municipality sales tax rate "
                   f"machine-readable file, {args.label} ({args.url}): Auto Sales Low-Rate "
                   "(the high rate for Madison and St. Clair locations in the Metro East "
                   "district) less the 6.25% state rate"),
        "rates_percent": dict(sorted(rates.items())),
    }
    out = TABLES / "il_local_rates.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"editions": []}
    kept = [e for e in old["editions"] if e.get("good_from") != args.good_from]
    kept.append(edition)
    kept.sort(key=lambda e: e["good_from"])
    out.write_text(json.dumps({
        "state": "IL",
        "note": ("Regional Transportation Authority or Metro-East Mass Transit District tax "
                 "on a titled vehicle in percent, keyed by the dealership's county. City "
                 "and county sales taxes do not apply to a titled vehicle. The Chicago Home "
                 "Rule Use Tax (by the buyer's address) and the Cook County use tax are "
                 "not in these rates."),
        "editions": kept}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    zip_out = TABLES / "il_zip_areas.json"
    if not zip_out.is_file():
        zip_out.write_text(json.dumps({
            "source": ("None: an Illinois dealer collects the RTA or Metro-East district tax "
                       "of its own sales location on Form ST-556 (IDOR ST-9), so the store "
                       "names its own county at the dealership's setup and the buyer's ZIP "
                       "never picks the local rate"),
            "zips": {}}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
