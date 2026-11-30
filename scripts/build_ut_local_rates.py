"""Build tables/ut_local_rates.json from the Utah State Tax Commission's
quarterly "simple" rate charts (Decision 33).

Download each chart and turn it into text with pdftotext -layout (the
script itself reads only the text, standard library only):

    curl -O https://files.tax.utah.gov/tax/salestax/rate/26q4simple.pdf
    pdftotext -layout 26q4simple.pdf
    python3 scripts/build_ut_local_rates.py 26q4simple.txt:2026-10-01:2026-12-31 \
        27q1simple.txt:2027-01-01:2027-03-31

Each chart row is one location (county, city, town or district) with its
combined sales and use rate and, in a resort community, a "Resort Exempt"
rate. Motor vehicles are exempt from the resort communities tax (chart
footnote; Publication 5), so a row's vehicle rate is the Resort Exempt
rate where the row has one and the combined rate otherwise. The local
share is that rate less the 4.85% state rate (Utah Code 59-12-103(2)(a):
4.70% plus the 0.15% in Subsection (6)).
"""

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

STATE_RATE = Decimal("4.85")
OUT = Path(__file__).resolve().parents[1] / "src" / "dealerpaperwork" / "tables" / "ut_local_rates.json"
ROW = re.compile(r"^\s*(.+?)\s+(?:\([a-c]\)\s+)?(\d\d-\d\d\d)\s+((?:\d+\.\d+%\s*){6,7})$")


def parse(text: str) -> dict:
    rates = {}
    for line in text.splitlines():
        m = ROW.match(line.rstrip())
        if not m:
            continue
        name = re.sub(r"\s+", " ", m.group(1)).strip()
        percents = [Decimal(p[:-1]) for p in m.group(3).split()]
        vehicle = percents[6] if len(percents) == 7 else percents[0]
        if name in rates:
            raise SystemExit(f"{name} appears twice in the chart.")
        local = vehicle - STATE_RATE
        if local < 0:
            raise SystemExit(f"{name}: vehicle rate {vehicle} is below the state rate.")
        rates[name] = format(local.normalize(), "f")
    if not rates:
        raise SystemExit("No chart rows found. Was the PDF converted with -layout?")
    return dict(sorted(rates.items()))


def main(args: list) -> None:
    editions = []
    for arg in args:
        path, good_from, good_through = arg.split(":")
        text = Path(path).read_text(encoding="utf-8")
        effective = re.search(r"Rates In effect as of ([A-Z][a-z]+ \d+, \d{4})", text).group(1)
        rates = parse(text)
        editions.append({
            "checked": "2026-11-30",
            "good_from": good_from,
            "good_through": good_through,
            "source": ("Utah State Tax Commission, Rates Applied to Certain Transactions, "
                       f"\"Rates In effect as of {effective}\" "
                       f"(https://files.tax.utah.gov/tax/salestax/rate/{Path(path).stem}.pdf), "
                       "read 2026-11-30: the Combined Sales and Use rate, or the Resort Exempt "
                       "rate where the location has one (\"Sales of motor vehicles ... are "
                       "exempt from the resort communities tax\"), less the 4.85% state rate; "
                       f"{len(rates)} locations"),
            "rates_percent": rates,
        })
    OUT.write_text(json.dumps({
        "state": "UT",
        "note": ("Local sales tax in percent above the 4.85% state rate, keyed by the "
                 "location name in the Tax Commission's rate chart (county, city, town or "
                 "district). A Utah dealer charges the rate of its own business location "
                 "(Publication 5), so the store names its location at setup. Built by "
                 "scripts/build_ut_local_rates.py."),
        "editions": editions,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} ({', '.join(str(len(e['rates_percent'])) for e in editions)} locations)")


if __name__ == "__main__":
    main(sys.argv[1:])
