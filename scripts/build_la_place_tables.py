"""Build Louisiana's local rate and ZIP-to-area tables (decision 33).

Louisiana's state and local sales tax on a vehicle is paid to the Office
of Motor Vehicles at titling, at the rate of the buyer's domicile, not
the dealer's location (R.S. 47:303(B)(3)(b)(ii)(bb); OMV: "Sales use tax
will be based on the domicile of the vehicle").

Rates: OMV's Parish & Municipality Tax Table (https://taxes.mfn.dps.la.gov/),
whose web page loads one file, https://taxes.mfn.dps.la.gov/data.json.
Each domicile (a four-digit code: parish code + domicile code) carries a
dated history of parish (type 1) and municipal (type 2) rates. A
domicile's local rate on a day is its latest parish row plus its latest
municipal row dated on or before that day. The script stops if any row
falls inside the edition's dates, so an edition never carries a rate that
is wrong for part of them. A domicile with no rows, or one whose rows add
to 0%, is left out: the clerk types its rate from OMV's table.

ZIPs: OMV publishes no ZIP or boundary file. ZIP candidates come from the
Census Bureau's 2020 ZCTA relationship files: each incorporated place
whose land overlaps the ZIP (at least 1% of the ZIP's land or 250,000
square meters) maps to the OMV domiciles of the same name in the
parishes the ZIP touches; a place with no domicile of its own maps to
its parish's domicile; land outside every place maps to the parish
domicile. Economic development and other special districts have no
Census boundary, so they are in the rate table but never in a ZIP's list.

Usage (a developer step, run when OMV's table changes):

    python scripts/build_la_place_tables.py --rates data.json \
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
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sst_place_tables import TABLES, _private_check  # noqa: E402

STATE_FIPS = "22"
MIN_SHARE = Decimal("0.01")
MIN_LAND = 250_000
RATES_URL = "https://taxes.mfn.dps.la.gov/data.json"
CENSUS_URL = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/"


def _key(name: str) -> str:
    """An OMV domicile name folded for matching."""
    name = name.lower()
    name = re.sub(r"^(town|village|vlg|city) of ", "", name)
    name = re.sub(r"-?corporate area only$", "", name)
    name = name.replace("saint ", "st ").replace("st. ", "st ")
    key = re.sub(r"[^a-z]+", "", name)
    return DOMICILE_ALIASES.get(key, key)


def _census_key(name: str) -> str:
    """A Census place name ("Bossier City city") folded the same way."""
    key = _key(re.sub(r" (city|town|village)$", "", name))
    return CENSUS_ALIASES.get(key, key)


# Spellings that differ between OMV and the Census Bureau (folded keys).
DOMICILE_ALIASES = {"lafayettecity": "lafayette", "pineprarie": "pineprairie",
                    "wiser": "wisner"}
CENSUS_ALIASES = {"amitecity": "amite", "easthodge": "hodgeeast",
                  "northhodge": "hodgenorth"}


def _parish_key(name: str) -> str:
    key = _key(name.removesuffix(" Parish").replace("Prsh", ""))
    return {"stjohnthebaptist": "stjohnbaptist"}.get(key, key)


def area_name(parish: str, domicile: str, code: str) -> str:
    if code.endswith("00"):
        return f"{parish} Parish ({code})"
    return f"{domicile.strip()}, {parish} Parish ({code})"


def read_rates(path: str, start: date, end: date):
    """{(parish key): [(code, area, place key, local %)]}, plus left-out names."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out, left_out = defaultdict(list), []
    for parish in data["Taxes"]:
        pname = parish["ParishName"]
        out[_parish_key(pname)]  # a parish with no shipped domicile still matches
        for dom in parish["Domiciles"]:
            code = parish["ParishCode"] + dom["DomicileCode"]
            area = area_name(pname, dom["DomicileName"], code)
            latest = {}
            for row in dom["TaxRates"]:
                day = date.fromisoformat(row["TaxDate"][:10])
                if start < day <= end:
                    raise SystemExit(f"{area}: a rate changes on {day}, inside the edition.")
                kind = row["JurisdictionTypeId"]
                if day <= start and (kind not in latest or day >= latest[kind][0]):
                    latest[kind] = (day, Decimal(str(row["TaxRate"])))
            local = sum((r for _, r in latest.values()), Decimal("0")) * 100
            if local <= 0:
                left_out.append(area)
                continue
            out[_parish_key(pname)].append((code, area, _key(dom["DomicileName"]),
                                            local.normalize()))
    return out, left_out


def build(rates: str, zcta_place: str, zcta_county: str, start: date, end: date):
    by_parish, left_out = read_rates(rates, start, end)
    is_private = _private_check()
    zip_land: dict = {}
    county_parts = defaultdict(dict)  # zip -> parish key -> land
    with open(zcta_county, encoding="utf-8-sig", newline="") as handle:
        for rec in csv.DictReader(handle, delimiter="|"):
            zcta, fips = rec["GEOID_ZCTA5_20"], rec["GEOID_COUNTY_20"]
            if zcta and fips.startswith(STATE_FIPS):
                zip_land[zcta] = int(rec["AREALAND_ZCTA5_20"] or 0)
                county_parts[zcta][_parish_key(rec["NAMELSAD_COUNTY_20"])] = int(
                    rec["AREALAND_PART"] or 0)
    for parishes in county_parts.values():
        for p in parishes:
            if p not in by_parish:
                raise SystemExit(f"OMV's table has no parish matching {p!r}.")
    place_parts = defaultdict(dict)  # zip -> place key -> land
    with open(zcta_place, encoding="utf-8-sig", newline="") as handle:
        for rec in csv.DictReader(handle, delimiter="|"):
            zcta, place = rec["GEOID_ZCTA5_20"], rec["GEOID_PLACE_20"]
            name = rec["NAMELSAD_PLACE_20"]
            if zcta and place.startswith(STATE_FIPS) and not name.endswith(" CDP"):
                key = _census_key(name)
                place_parts[zcta][key] = place_parts[zcta].get(key, 0) + int(
                    rec["AREALAND_PART"] or 0)

    def counts(land: int, total: int) -> bool:
        return land >= MIN_LAND or (total and Decimal(land) / total >= MIN_SHARE)

    zips = {}
    for zcta in sorted(county_parts):
        total = zip_land.get(zcta, 0)
        parishes = county_parts[zcta]
        weight = defaultdict(int)
        in_places = 0
        for key, land in place_parts.get(zcta, {}).items():
            in_places += land
            hits = [area for p in parishes for _, area, k, _ in by_parish[p] if k == key]
            if not hits:
                # No domicile of its own: its parish's rate applies.
                hits = [area for p in parishes for code, area, _, _ in by_parish[p]
                        if code.endswith("00")]
            if counts(land, total):
                for area in hits:
                    weight[area] = max(weight[area], land)
        for p, land in parishes.items():
            rest = land - in_places if len(parishes) == 1 else land
            parish_area = next((a for code, a, _, _ in by_parish[p] if code.endswith("00")),
                               None)
            if parish_area and rest > 0 and counts(rest, total):
                weight[parish_area] = max(weight[parish_area], rest)
        if weight:
            zips[zcta] = [a for a, _ in sorted(weight.items(), key=lambda x: (-x[1], x[0]))]
    rates_out = {area: str(local) for rows in by_parish.values()
                 for _, area, _, local in rows}
    for area in rates_out:
        if is_private(area):
            raise SystemExit(f"{area} holds a private word; give it a code name.")
    return rates_out, zips, left_out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rates", required=True)
    ap.add_argument("--zcta-place", required=True)
    ap.add_argument("--zcta-county", required=True)
    ap.add_argument("--from", dest="good_from", required=True)
    ap.add_argument("--through", dest="good_through", required=True)
    args = ap.parse_args(argv)
    start, end = date.fromisoformat(args.good_from), date.fromisoformat(args.good_through)
    rates, zips, left_out = build(args.rates, args.zcta_place, args.zcta_county, start, end)
    edition = {
        "good_from": args.good_from, "good_through": args.good_through,
        "source": (f"Louisiana OMV Parish & Municipality Tax Table ({RATES_URL}): each "
                   "domicile's latest parish rate plus its latest municipal rate on "
                   f"{args.good_from}; domiciles adding to 0% left out: {', '.join(left_out)}"),
        "rates_percent": dict(sorted(rates.items())),
    }
    out = TABLES / "la_local_rates.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"editions": []}
    kept = [e for e in old["editions"] if e.get("good_from") != args.good_from]
    kept.append(edition)
    kept.sort(key=lambda e: e["good_from"])
    out.write_text(json.dumps({"editions": kept}, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    (TABLES / "la_zip_areas.json").write_text(json.dumps({
        "source": ("U.S. Census Bureau 2020 ZCTA-to-place and ZCTA-to-county relationship "
                   f"files ({CENSUS_URL}), matched by name to OMV domiciles. OMV publishes "
                   "no ZIP file; special districts have no Census boundary and never "
                   "appear here"),
        "zips": zips}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(rates)} areas, {len(zips)} ZIPs, left out: {left_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
