"""Build the out-of-state table from the register (decision 33).

Lane cleared the out-of-state register on 2026-11-30. This script turns
it into ``src/dealerpaperwork/tables/out_of_state.json``: for each
selling state (the store's state) and each way the car leaves, what the
selling state charges a buyer who registers elsewhere, plus every open
item in that state's register file as a certifier alert.

The treatments below are read from ``docs/out-of-state-register/<ST>.md``
(the summary table in Lane's register doc and each file's section 1).
The open items are taken from the same files, word for word. Run it
after a register file changes:

    python scripts/build_out_of_state_table.py

Kinds (``tax``):
  none     the selling state charges no tax.
  selling  the selling state's full tax at the store's approved state
           rate; the local tax is not built (an alert).
  fixed    a fixed state rate (``rate``), optionally by home state
           (``rates``).
  home     the buyer's home-state rate, typed on the deal, capped at
           ``cap``.
Optional on any kind: ``only_for`` (home states the kind applies to;
others get ``otherwise``), ``none_for`` (home states with no tax),
``max_tax`` (the most tax per deal), ``max_tax_for`` (by home state).
``alert`` marks a treatment the register does not prove: the filled
figure is the closest named case, and the certifier confirms or
overrides it. Every cell carries ``says``: the register's own words.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs" / "out-of-state-register"
OUT = ROOT / "src" / "dealerpaperwork" / "tables" / "out_of_state.json"

METHODS = ("carrier", "drive_out", "agent", "dealer_delivery")
SEVEN = ["AZ", "CA", "FL", "IN", "MA", "MI", "SC"]

N = {"tax": "none"}
S = {"tax": "selling"}


def cell(base, says, alert=False, **more):
    out = dict(base, says=says, **more)
    if alert:
        out["alert"] = True
    return out


def same(base, says, alert=False, **more):
    c = cell(base, says, alert, **more)
    return {m: c for m in METHODS}


def four(carrier, drive_out, agent, dealer):
    return dict(zip(METHODS, (carrier, drive_out, agent, dealer)))


AL_LISTED = {"tax": "fixed", "rate": "0.02", "only_for": SEVEN, "otherwise": N,
             "max_tax_for": {"SC": "500"}}
OH_LISTED = {"tax": "home", "cap": "0.06", "only_for": SEVEN, "otherwise": N}
KY_LISTED = {"tax": "fixed", "rate": "0.06", "only_for": SEVEN + ["WA"], "otherwise": N}
IL_CHART = {"tax": "fixed", "rates": {"AZ": "0.056", "CA": "0.0625", "FL": "0.06",
                                      "HI": "0.04", "IN": "0.0625", "MA": "0.0625",
                                      "MI": "0.06", "SC": "0.05"},
            "only_for": ["AZ", "CA", "FL", "HI", "IN", "MA", "MI", "SC"],
            "otherwise": N, "max_tax_for": {"SC": "500"}}
MI_HOME = {"tax": "home", "cap": "0.06",
           "none_for": ["AK", "DE", "MT", "NH", "NM", "OR",
                        "AR", "DC", "GA", "MD", "MS", "NE", "NC", "OK", "SC", "SD", "WV"]}
FL_HOME = {"tax": "home", "cap": "0.06"}
IN_HOME = {"tax": "home", "cap": "0.07"}
SC_HOME = {"tax": "home", "cap": "0.05", "max_tax": "500"}
AZ_HOME = {"tax": "home", "cap": "0.056"}

TREATMENTS = {
    "AK": same(N, "None"),
    "AL": four(cell(N, "None (dealer delivers by common carrier)"),
               cell(AL_LISTED, "None, or 2% state tax for 7 listed states; out in 72 hours"),
               cell(AL_LISTED, "Same as drives out (purchaser's agent)"),
               cell(N, "None, with the out-of-state delivery certificate")),
    "AR": same(N, "None"),
    "AZ": four(cell(N, "None if the dealer ships; a carrier the buyer hires is not named", True),
               cell(AZ_HOME, "None, or cut to the home state's tax, with the 90-day permit", True),
               cell(AZ_HOME, "Not addressed (filled as drives out)", True),
               cell(N, "None (dealer delivers out of state)")),
    "CA": four(cell(N, "None"), cell(S, "Full California rate"),
               cell(S, "Not addressed (filled as drives out)", True), cell(N, "None")),
    "CO": four(cell(N, "None (nonresident, use outside Colorado)"),
               cell(N, "None (nonresident, use outside Colorado)"),
               cell(N, "None; an agent's pickup is not named", True),
               cell(N, "None (sale takes place outside Colorado)")),
    "CT": same(N, "None with CERT-125"),
    "DC": same(N, "None"),
    "DE": same(N, "None (not proven)", True),
    "FL": four(cell(FL_HOME, "Home-state rate, at most 6%, with DR-123", True),
               cell(FL_HOME, "Home-state rate, at most 6%, with DR-123"),
               cell(FL_HOME, "Home-state rate, at most 6%, with DR-123"),
               cell(FL_HOME, "Home-state rate, at most 6%, with DR-123", True)),
    "GA": four(cell(N, "None"), cell(N, "None"),
               cell(N, "Not addressed (filled as drives out)", True), cell(N, "None")),
    "HI": four(cell(N, "None if the dealer ships to the home state"),
               cell(S, "Taxed, up to 4.712% (the buyer cannot drive out)"),
               cell(S, "Taxed", True), cell(N, "None")),
    "IA": four(cell(N, "None (not proven)", True), cell(N, "None, with a transit plate"),
               cell(N, "Not addressed (filled as drives out)", True),
               cell(N, "Not addressed (filled as no tax)", True)),
    "ID": same(N, "None with ST-104NR"),
    "IL": four(cell(N, "None (delivered out of state, ST-556 box F)"),
               cell(IL_CHART, "None, or the ST-58 rate for 8 non-reciprocal states"),
               cell(IL_CHART, "Not addressed (filled as drives out)", True),
               cell(N, "None (delivered out of state, ST-556 box F)")),
    "IN": four(cell(N, "None if the dealer hires the carrier; a buyer-hired carrier pays the home-state rate", True),
               cell(IN_HOME, "Home-state rate, at most 7%, with ST-108NR"),
               cell(IN_HOME, "Home-state rate (not proven)", True),
               cell(N, "None")),
    "KS": same(N, "None, out of Kansas in 10 days, with ST-8B"),
    "KY": same(KY_LISTED, "6% for 8 listed states; none for others"),
    "LA": same(N, "None"),
    "MA": four(cell(N, "None if the dealer is obliged to deliver"), cell(S, "6.25%"),
               cell(S, "6.25%"), cell(N, "None")),
    "MD": same(N, "None (not proven)", True),
    "ME": four(cell(N, "None"), cell(N, "None with ST-A-106"),
               cell(N, "Not addressed (filled as drives out)", True),
               cell(N, "None with ST-A-107")),
    "MI": four(cell(N, "None by a common carrier; a carrier the buyer hires is not proven", True),
               cell(MI_HOME, "Lesser of home tax or 6% for reciprocal states; none for others"),
               cell(MI_HOME, "Same as drives out"),
               cell(N, "None")),
    "MN": four(cell(N, "None (a local $20 fee is not proven)", True),
               cell(N, "None, plus a local $20 in some areas", True),
               cell(N, "None, plus a local $20 in some areas", True),
               cell(N, "None (a local $20 fee is not proven)", True)),
    "MO": same(N, "None"),
    "MS": four(cell(N, "None if the contract makes the dealer ship"),
               cell(N, "None if out of Mississippi in 48 hours", True),
               cell(N, "Same as drives out", True), cell(N, "None")),
    "MT": same(N, "None"),
    "NC": same(N, "None"),
    "ND": same(N, "None"),
    "NE": four(cell(N, "None (not proven)", True), cell(N, "None, with a 30-day plate"),
               cell(N, "None, with a 30-day plate"), cell(N, "None (not proven)", True)),
    "NH": same(N, "None"),
    "NJ": same(N, "None with ST-10"),
    "NM": same(N, "None (not proven)", True),
    "NV": four(cell(N, "Not addressed (filled as drives out)", True),
               cell(N, "None, out of Nevada in 15 days"),
               cell(N, "Not addressed (filled as drives out)", True),
               cell(N, "Not addressed (filled as drives out)", True)),
    "NY": same(N, "None with DTF-820"),
    "OH": four(cell(OH_LISTED, "None, or lesser of 6% or home tax for 7 states", True),
               cell(OH_LISTED, "None, or lesser of 6% or home tax for 7 states"),
               cell(OH_LISTED, "Same as drives out"),
               cell(OH_LISTED, "None, or lesser of 6% or home tax for 7 states", True)),
    "OK": four(cell(N, "None if the contract makes the dealer ship"),
               cell(S, "Taxed (the rate is not proven)", True),
               cell(S, "Taxed (the rate is not proven)", True),
               cell(N, "None if the contract makes the dealer deliver")),
    "OR": same(N, "None"),
    "PA": four(cell(N, "None"), cell(N, "None if registered elsewhere within 20 days"),
               cell(N, "Same as drives out (open item PA-1)", True), cell(N, "None")),
    "RI": same(N, "None, or the home-state rate up to 7% for a state with no like exemption (list not found)", True),
    "SC": four(cell(N, "None"), cell(SC_HOME, "Lesser of home tax or 5%, at most $500"),
               cell(SC_HOME, "Same as drives out", True), cell(N, "None")),
    "SD": four(cell(N, "None"), cell(N, "Not stated (filled as no tax)", True),
               cell(N, "Not stated (filled as no tax)", True), cell(N, "None")),
    "TN": four(cell(N, "Not proven (3-day rule; filled as drives out)", True),
               cell(N, "None, out of Tennessee in 3 days"),
               cell(N, "Not addressed (filled as drives out)", True), cell(N, "None")),
    "TX": four(cell(N, "None with 14-312"), cell(N, "None with 14-312"),
               cell(N, "Not addressed (filled as drives out)", True), cell(N, "None with 14-312")),
    "UT": four(cell(N, "None if the dealer delivers; a carrier the buyer hires is not proven", True),
               cell(N, "None with TC-721A"),
               cell(N, "Not addressed (filled as drives out)", True), cell(N, "None with TC-757")),
    "VA": same(N, "None"),
    "VT": same(N, "None (not proven)", True),
    "WA": four(cell(N, "None if the dealer is the consignor; otherwise not proven", True),
               cell(N, "None, with a trip permit or home registration"),
               cell(N, "Not addressed (filled as drives out)", True), cell(N, "None")),
    "WI": four(cell(N, "None"), cell(N, "None if the only use in Wisconsin is removal"),
               cell(N, "None if the only use in Wisconsin is removal"), cell(N, "None")),
    "WV": same(N, "None"),
    "WY": same(N, "None, out of Wyoming in 30 days"),
}

DOCUMENTS = {
    "AK": "None named", "AL": "Form DOC-1; out-of-state delivery certificate",
    "AR": "None named", "AZ": "Dealer certificates; $15 90-day nonresident permit",
    "CA": "Bill of lading; CDTFA-448", "CO": "DR 0024 (how it marks the exemption is an open item)",
    "CT": "CERT-125", "DC": "Not named (open item)", "DE": "Not named (open item)",
    "FL": "DR-123", "GA": "ST-8", "HI": "Not named (open item)",
    "IA": "Signed invoice only", "ID": "ST-104NR", "IL": "ST-588; ST-556",
    "IN": "ST-108NR", "KS": "ST-8B", "KY": "51A270 when taxed",
    "LA": "Not named (open item)", "MA": "Delivery proof; ST-7R if taxed",
    "MD": "Not named (open item)", "ME": "ST-A-106 or ST-A-107",
    "MI": "RD-108; $10 60-day in-transit permit", "MN": "Not named (open item)",
    "MO": "Not named (open item)", "MS": "Delivery proof (open item)",
    "MT": "None named", "NC": "Not named (open item)", "ND": "None named",
    "NE": "Form 6, category 12", "NH": "DSMV 938 if no temporary plate",
    "NJ": "ST-10", "NM": "Title-only transaction", "NV": "Notarized affidavit; $8.50 drive-away permit",
    "NY": "DTF-820", "OH": "STEC-NR", "OK": "None named", "OR": "Proof of residence",
    "PA": "Delivery records", "RI": "Dealer affidavit", "SC": "ST-385 (notarized)",
    "SD": "Delivery address record", "TN": "3-Day Affidavit; Interstate Delivery certificate",
    "TX": "Form 14-312", "UT": "TC-721A or TC-757", "VA": "None named",
    "VT": "Not named (open item)", "WA": "Buyer declaration; seller certificate",
    "WI": "S-211 or e-MV11 section E", "WV": "Not named (open item)",
    "WY": "Residency declaration (which form is an open item)",
}


def _plain(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("**", "").replace("*", "").replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def open_items(state: str) -> list:
    """Each open item in the state's register file, by id, with the
    paragraph or list item that states it."""
    body = (REGISTER / f"{state}.md").read_text(encoding="utf-8")
    blocks = re.split(r"\n\s*\n|\n(?=\s*[-|] )", body)
    items = {}
    # The block that names the item ("Open item PA-1") states it; a table
    # row that only points at it ("see PA-1") is used when no block does.
    ordered = sorted(blocks, key=lambda b: 0 if re.search(
        rf"[Oo]pen item\W+{state}-\d", b) else 1)
    for block in ordered:
        for m in re.finditer(rf"\b{state}-(\d{{1,2}})\b", block):
            key = f"{state}-{m.group(1)}"
            if key in items or not re.search(rf"[Oo]pen item\W+{key}\b", block) and any(
                    re.search(rf"[Oo]pen item\W+{key}\b", b) for b in blocks):
                continue
            text = _plain(block.lstrip("- |"))
            if len(text) > 700:
                start = max(0, text.find(key) - 200)
                text = ("..." if start else "") + text[start:start + 600] + "..."
            items[key] = text
    # A block that only lists ids ("PA-1 to PA-5 above") is not the item.
    return [{"key": k, "text": v} for k, v in
            sorted(items.items(), key=lambda kv: int(kv[0].split("-")[1]))]


def main() -> None:
    out = {}
    for state in sorted(TREATMENTS):
        out[state] = {"register": f"docs/out-of-state-register/{state}.md",
                      "document": DOCUMENTS[state], "methods": TREATMENTS[state],
                      "open_items": open_items(state)}
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(out)} states, {sum(len(v['open_items']) for v in out.values())} open items")


if __name__ == "__main__":
    main()
