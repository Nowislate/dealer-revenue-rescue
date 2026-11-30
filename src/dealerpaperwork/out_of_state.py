"""Out-of-state retail deals (decision 33, register cleared by Lane
2026-11-30).

When the buyer registers the car in another state, the store's state
(the selling state) decides what tax the store collects, and the answer
turns on how the car leaves: a carrier with a bill of lading, the buyer
driving out, someone picking it up for the buyer, or the dealer
delivering it. ``tables/out_of_state.json`` holds each selling state's
answer, built from the register by ``scripts/build_out_of_state_table.py``.

Lane: "any nuance in this rule is an alert for the certifier to confirm
or override ... We're not the referee." So every open item in the
register, the selling state's document, and any treatment the register
does not prove is an alert. The only stops are missing facts: how the
car leaves, and the home-state rate where the selling state collects it.

The home state's own title, registration and tax are the buyer's to pay
at home; the clerk types any government fees the store collects for it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from decimal import Decimal
from functools import lru_cache
from typing import Optional

from . import state_rules
from .us_tables import DATA_DIR, JURISDICTIONS, Alert

CARRIER = "carrier"
DRIVE_OUT = "drive_out"
AGENT = "agent"
DEALER_DELIVERY = "dealer_delivery"
METHODS = (CARRIER, DRIVE_OUT, AGENT, DEALER_DELIVERY)
METHOD_WORDS = {
    CARRIER: "shipped by a carrier with a bill of lading",
    DRIVE_OUT: "driven out by the buyer",
    AGENT: "picked up for the buyer by someone else",
    DEALER_DELIVERY: "delivered out of state by the dealer",
}

TAX_NONE = "none"
TAX_SELLING = "selling"
TAX_FIXED = "fixed"
TAX_HOME = "home"
KINDS = (TAX_NONE, TAX_SELLING, TAX_FIXED, TAX_HOME)

STATE_NAMES = {
    "AK": "Alaska", "AL": "Alabama", "AR": "Arkansas", "AZ": "Arizona",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut",
    "DC": "the District of Columbia", "DE": "Delaware", "FL": "Florida",
    "GA": "Georgia", "HI": "Hawaii", "IA": "Iowa", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "MA": "Massachusetts", "MD": "Maryland", "ME": "Maine",
    "MI": "Michigan", "MN": "Minnesota", "MO": "Missouri", "MS": "Mississippi",
    "MT": "Montana", "NC": "North Carolina", "ND": "North Dakota",
    "NE": "Nebraska", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NV": "Nevada", "NY": "New York", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VA": "Virginia",
    "VT": "Vermont", "WA": "Washington", "WI": "Wisconsin",
    "WV": "West Virginia", "WY": "Wyoming",
}


class TableError(ValueError):
    pass


@lru_cache(maxsize=None)
def table() -> dict:
    data = json.loads((DATA_DIR / "out_of_state.json").read_text(encoding="utf-8"))
    for state, entry in data.items():
        if state not in JURISDICTIONS:
            raise TableError(f"out_of_state.json: {state!r} is not a jurisdiction.")
        if set(entry["methods"]) != set(METHODS):
            raise TableError(f"out_of_state.json: {state} needs all four ways out.")
        for method, cell in entry["methods"].items():
            _check(cell, f"{state}.{method}")
    return data


def _check(cell: dict, where: str) -> None:
    if cell.get("tax") not in KINDS:
        raise TableError(f"out_of_state.json {where}: unknown tax {cell.get('tax')!r}.")
    if cell["tax"] == TAX_FIXED and not (cell.get("rate") or cell.get("rates")):
        raise TableError(f"out_of_state.json {where}: a fixed rate needs rate or rates.")
    if cell["tax"] == TAX_HOME and not cell.get("cap"):
        raise TableError(f"out_of_state.json {where}: a home-state rate needs its cap.")
    if cell.get("only_for") and "otherwise" not in cell:
        raise TableError(f"out_of_state.json {where}: only_for needs otherwise.")
    if "otherwise" in cell:
        _check(cell["otherwise"], where + ".otherwise")


def states() -> tuple:
    return tuple(sorted(table()))


@dataclass(frozen=True)
class OutOfStatePreset:
    """What the selling state charges on one out-of-state deal."""

    selling: str
    home: str
    method: str
    kind: Optional[str] = None  # TAX_* once the method is known
    rate: Optional[Decimal] = None  # the state rate for TAX_FIXED / TAX_HOME
    max_tax: Optional[Decimal] = None
    says: str = ""
    alerts: tuple = ()
    problems: tuple = ()


def _pct(rate: Decimal) -> str:
    return format((rate * 100).normalize(), "f") + "%"


def _name(state: str) -> str:
    return STATE_NAMES.get(state, state)


def _resolve(cell: dict, home: str) -> dict:
    """The treatment for this home state: ``only_for`` and ``none_for``."""
    if home in (cell.get("none_for") or ()):
        return {"tax": TAX_NONE}
    if cell.get("only_for") and home not in cell["only_for"]:
        return _resolve(cell["otherwise"], home)
    return cell


def preset_for(selling: str, home: str, method: str,
               home_rate: Optional[Decimal] = None) -> OutOfStatePreset:
    """The selling state's rule for a buyer from ``home`` whose car
    leaves by ``method``. ``home_rate`` is the home state's sales tax
    rate as a fraction, typed on the deal where the selling state
    collects at that rate."""
    selling, home = (selling or "").strip().upper(), (home or "").strip().upper()
    entry = table().get(selling)
    if entry is None:
        return OutOfStatePreset(selling, home, method, problems=(
            f"The out-of-state rules for {_name(selling)} are not built in. "
            "Type the tax and fees from the state's rules.",))
    if method not in METHODS:
        return OutOfStatePreset(selling, home, method, problems=(
            f"Say how the car leaves {_name(selling)}: shipped by a carrier with a "
            "bill of lading, driven out by the buyer, picked up for the buyer, or "
            "delivered out of state by the dealer.",))
    cell = entry["methods"][method]
    use = _resolve(cell, home)
    kind = use["tax"]
    rate = max_tax = None
    problems = []
    if kind == TAX_FIXED:
        rate = Decimal(use.get("rates", {}).get(home) or use["rate"])
    elif kind == TAX_HOME:
        cap = Decimal(use["cap"])
        if home_rate is None:
            problems.append(
                f"Type {_name(home)}'s state sales tax rate. {_name(selling)} collects "
                f"the buyer's home-state rate, at most {_pct(cap)}, on a car "
                f"{METHOD_WORDS[method]}. Use the rate chart {_name(selling)} publishes.")
        else:
            rate = min(home_rate, cap)
    if kind in (TAX_FIXED, TAX_HOME):
        cap_text = (use.get("max_tax_for") or {}).get(home) or use.get("max_tax")
        max_tax = Decimal(cap_text) if cap_text else None

    words = METHOD_WORDS[method]
    alerts = [Alert(
        f"OOS.{selling}.{method}",
        f"{_name(selling)} sale to a {_name(home)} buyer, car {words}: "
        f"{cell['says']}." + (" The register does not prove this; the filled tax is "
                              "the closest named case." if cell.get("alert") else "")
        + f" Document: {entry['document']}.")]
    if kind == TAX_SELLING:
        alerts.append(Alert(
            f"OOS.{selling}.local",
            f"{_name(selling)} taxes this sale at its state rate. Local tax on a "
            "sale to a nonresident is not built; the worksheet carries none."))
    for item in entry["open_items"]:
        alerts.append(Alert(f"OOS.{item['key']}", f"Open item {item['key']}: {item['text']}"))
    return OutOfStatePreset(selling, home, method, kind, rate, max_tax, cell["says"],
                            tuple(alerts), tuple(problems))


def tax_preset(store_preset, oos: OutOfStatePreset):
    """The store's preset with the out-of-state rule applied, for the
    worksheet. No tax: the sheet taxes nothing. The selling state's own
    tax: the store's rate and sheet. A fixed or home-state rate: that
    rate on the store's taxable base and trade rule, with no brackets,
    classes, extra taxes or least tax, and the deal's most-tax limit.
    The sheet is never the built-in Florida worksheet here, so its lines
    say which rate applied."""
    rules = replace(store_preset.rules, built_in=False, local_cap=None,
                    local_by=state_rules.LOCAL_NONE)
    if oos.kind == TAX_NONE:
        rules = replace(rules, tax_kind=state_rules.TAX_NONE, bands=(), brackets=(),
                        classes=(), min_tax=None, max_tax=None,
                        value_rule=state_rules.VALUE_PRICE, trade_credit_rate=None)
        return replace(store_preset, rules=rules)
    if oos.kind == TAX_SELLING:
        return replace(store_preset, rules=rules)
    rules = replace(rules, bands=(), brackets=(), classes=(), min_tax=None,
                    max_tax=oos.max_tax, value_rule=state_rules.VALUE_PRICE,
                    trade_credit_rate=None)
    return replace(store_preset, rules=rules, state_tax_rate=oos.rate)
