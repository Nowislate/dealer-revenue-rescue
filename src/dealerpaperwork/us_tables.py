"""Built-in tax and registration tables for every state and DC (decision 33).

Lane, 2026-11-30: the buyer's registration ZIP presets the sales tax and
the registration fees on every retail and lease deal, subject to the
user's approval. This module is the data layer for that ruling. It
reads plain data files shipped inside the app, never fetched:

* ``tables/us_zip_counties.json``: every state and county each ZIP area
  touches, from the Census Bureau's ZIP-to-county relationship file
  (``scripts/build_us_zip_counties.py``). Florida's lookup (decision 32)
  reads the same Census file and gives the same counties.
* ``tables/states/<ST>.json``: one file per state. It names the state's
  rule sheet (decision 22), its state rate, where local rates come from,
  the title, registration and plate fees a dealer collects at the sale,
  and an official source for every figure. Each file carries the dates
  it is good for.

Nothing here is guessed. Two kinds of message come back:

* A stop (``ZipPreset.problems``): the app cannot figure the amount, so
  the deal cannot be certified until it is fixed. A fee needing a fact
  the deal does not have (weight, price, model year, plate transfer)
  asks for it instead of assuming one; a ZIP crossing a line waits for
  the clerk's pick; an out-of-date table waits for a newer one.
* An alert (``ZipPreset.alerts``): any nuance in the rule, such as a
  figure no source proves yet (the file's ``unverified`` items). Lane,
  2026-11-30: "any nuance in this rule is an alert for the certifier to
  confirm or override", and "We're not the referee." The certifier
  confirms the figure or overrides it with their own amount
  (``open_alerts``). The app does not ask or judge why; it records who
  answered, what they kept, and that they saw the alert. A note is
  optional.

Nothing here reaches a deal before a manager approves it (decision 2).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import state_rules

DATA_DIR = Path(__file__).resolve().parent / "tables"
STATES_DIR = DATA_DIR / "states"
ZIP_FILE = DATA_DIR / "us_zip_counties.json"

# The 50 states and DC, by postal code.
JURISDICTIONS = (
    "AK", "AL", "AR", "AZ", "CA", "CO", "CT", "DC", "DE", "FL", "GA", "HI",
    "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MA", "MD", "ME", "MI", "MN",
    "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH",
    "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA",
    "WI", "WV", "WY",
)

CENT = Decimal("0.01")

# How a fee's amount is set.
FEE_FLAT = "flat"  # one amount
FEE_WEIGHT = "weight"  # an amount by the vehicle's weight in pounds
FEE_VALUE = "value"  # a percent of a value (price or MSRP), or brackets of it
FEE_AGE = "age"  # an amount by the vehicle's age in model years
FEE_PER_POUND = "per_pound"  # dollars per pound of weight (a weight tax), one rate or by weight band
FEE_KINDS = (FEE_FLAT, FEE_WEIGHT, FEE_VALUE, FEE_AGE, FEE_PER_POUND)

# When a fee applies. A fee lists the conditions it needs; all must hold.
WHEN_NEW = "new"
WHEN_USED = "used"
WHEN_FINANCED = "financed"  # a lien is recorded
WHEN_NEW_PLATE = "new_plate"  # the buyer is not transferring a plate
WHEN_PLATE_TRANSFER = "plate_transfer"
WHEN_FIRST_REGISTRATION = "first_registration"  # the buyer has no plate in this state
WHEN_RETAIL = "retail"
WHEN_LEASE = "lease"
WHEN_CONDITIONS = (WHEN_NEW, WHEN_USED, WHEN_FINANCED, WHEN_NEW_PLATE,
                   WHEN_PLATE_TRANSFER, WHEN_FIRST_REGISTRATION, WHEN_RETAIL,
                   WHEN_LEASE)

# Vehicle body classes a weight schedule can name.
BODY_AUTO = "auto"
BODY_TRUCK = "truck"
BODIES = (BODY_AUTO, BODY_TRUCK)

# What value a value-based fee is figured on.
VALUE_OF_PRICE = "price"
VALUE_OF_MSRP = "msrp"
VALUE_BASES = (VALUE_OF_PRICE, VALUE_OF_MSRP)

# Where a state's local rates come from.
LOCAL_RATES_NONE = "none"  # no local tax on a vehicle
LOCAL_RATES_COUNTY = "county"  # one rate per county; the ZIP finds the county
# One rate per local tax area (a city, district or combined code). The
# state's own ZIP-to-area file says which areas each ZIP touches.
LOCAL_RATES_PLACE = "place"


class TableError(ValueError):
    """A shipped table file is malformed. Never shown to a clerk: the
    test suite loads every file, so a bad file cannot ship."""


@dataclass(frozen=True)
class Source:
    """An official state source a figure was copied from."""

    key: str
    title: str
    url: str
    checked: date


@dataclass(frozen=True)
class Step:
    """One row of a schedule: ``amount`` applies from ``low`` up to and
    including ``high`` (no ``high`` means no top)."""

    low: Decimal
    high: Optional[Decimal]
    amount: Decimal

    def holds(self, value: Decimal) -> bool:
        return value >= self.low and (self.high is None or value <= self.high)


@dataclass(frozen=True)
class FeeRule:
    """One government fee a dealer collects at the sale."""

    key: str
    name: str
    kind: str
    source: str
    when: frozenset = frozenset()
    amount: Optional[Decimal] = None  # FEE_FLAT
    schedule: dict = field(default_factory=dict)  # body -> tuple[Step]; FEE_WEIGHT / FEE_AGE use "any"
    percent: Optional[Decimal] = None  # FEE_VALUE as a percent
    value_of: str = VALUE_OF_PRICE
    taxed: bool = False
    # An item key from the table's ``unverified`` list this fee depends on.
    unverified: Optional[str] = None
    rate: Optional[Decimal] = None  # FEE_PER_POUND: dollars per pound
    # County -> FeeRule: a county whose own amount differs. A county not
    # listed takes this rule's amount; a $0 base amount means the fee is
    # charged only in the listed counties.
    by_county: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Vehicle:
    """The facts a fee may need. ``None`` means the deal has not said."""

    is_new: Optional[bool] = None
    body: Optional[str] = None
    weight_lbs: Optional[Decimal] = None
    price: Optional[Decimal] = None
    msrp: Optional[Decimal] = None
    model_year: Optional[int] = None
    financed: Optional[bool] = None
    plate_transfer: Optional[bool] = None
    first_registration: Optional[bool] = None
    lease: bool = False
    has_trade: Optional[bool] = None  # False hides the table's trade nuances


@dataclass(frozen=True)
class StateTable:
    state: str
    name: str
    good_from: date
    good_through: date
    sources: dict  # key -> Source
    rules: state_rules.StateRules
    state_rate: Decimal  # a fraction: 6% -> 0.06
    local_rates: str
    local_rates_file: Optional[str]
    fees: tuple  # FeeRule
    unverified: dict  # key -> plain sentence
    nuances: tuple = ()  # unverified keys shown on every deal, not tied to a fee
    trade_nuances: tuple = ()  # unverified keys shown only when the deal has a trade
    zip_areas_file: Optional[str] = None  # LOCAL_RATES_PLACE only
    lease_built: bool = True  # False: a lease deal in this state is a stop

    def period_problem(self, deal_day: date) -> str:
        if deal_day < self.good_from:
            return (f"The built-in {self.name} table starts on "
                    f"{self.good_from.isoformat()}. A manager loads the table for "
                    "this deal's date in setup.")
        if deal_day > self.good_through:
            return (f"The built-in {self.name} table is good through "
                    f"{self.good_through.isoformat()}. A manager loads the current "
                    "table from a newer release before this deal can be certified.")
        return ""


@dataclass(frozen=True)
class FeeLine:
    key: str
    name: str
    amount: Optional[Decimal]  # None when the fee cannot be figured yet
    taxed: bool
    source: str
    problem: str = ""  # a stop: why it cannot be figured, or ""
    alert: str = ""  # a nuance the certifier confirms or overrides, or ""


@dataclass(frozen=True)
class ZipPreset:
    """What a buyer's ZIP fills on a deal. Every figure still goes to the
    certifier for approval; ``problems`` are stops and ``alerts`` are
    nuances the certifier confirms or overrides."""

    zip: str
    places: tuple  # (state, county) pairs the ZIP touches
    state: Optional[str]
    county: Optional[str]  # filled only when the ZIP sits in one county
    state_rate: Optional[Decimal]
    fees: tuple  # FeeLine
    problems: tuple  # plain sentences: stops
    alerts: tuple = ()  # Alert
    local_area: Optional[str] = None  # the county or place whose rate applies
    local_rate: Optional[Decimal] = None  # a fraction; 0 when the state has none
    area_choices: tuple = ()  # the areas the ZIP touches, for the clerk's pick

    dealer_area: bool = False  # True: the local rate is the store's own area

    @property
    def fee_total(self) -> Optional[Decimal]:
        if any(line.amount is None for line in self.fees):
            return None
        return sum((line.amount for line in self.fees), Decimal("0"))


# ---------------------------------------------------------------- ZIP lookup


def normalize_zip(text: str) -> str:
    """The five-digit ZIP from "33765" or "33765-1234"; "" otherwise."""
    match = re.fullmatch(r"\s*(\d{5})(?:-\d{4})?\s*", text or "")
    return match.group(1) if match else ""


@lru_cache(maxsize=1)
def _zips() -> dict:
    raw = json.loads(ZIP_FILE.read_text(encoding="utf-8"))
    return raw["zips"]


def places_for_zip(text: str) -> tuple:
    """Every (state, county) a ZIP touches, largest share first. Empty for
    a ZIP the Census file does not list (a PO-box-only ZIP, a territory,
    or a typo): the clerk types the state and county."""
    entries = _zips().get(normalize_zip(text), ())
    return tuple(tuple(entry.split("|", 1)) for entry in entries)


# ---------------------------------------------------------------- tables


def _date(text, where: str) -> date:
    try:
        return date.fromisoformat(str(text))
    except ValueError as exc:
        raise TableError(f"{where}: {text!r} is not a date (YYYY-MM-DD).") from exc


def _money(text, where: str) -> Decimal:
    try:
        value = Decimal(str(text))
    except Exception as exc:  # decimal.InvalidOperation
        raise TableError(f"{where}: {text!r} is not an amount.") from exc
    if value < 0:
        raise TableError(f"{where}: {text!r} is negative.")
    return value


def _steps(rows, where: str) -> tuple:
    steps = []
    for i, row in enumerate(rows):
        high = row.get("high")
        steps.append(Step(_money(row["low"], f"{where}[{i}].low"),
                          None if high is None else _money(high, f"{where}[{i}].high"),
                          _money(row["amount"], f"{where}[{i}].amount")))
    for a, b in zip(steps, steps[1:]):
        if a.high is None or b.low <= a.high:
            raise TableError(f"{where}: rows overlap or are out of order.")
    if not steps:
        raise TableError(f"{where}: a schedule needs at least one row.")
    return tuple(steps)


def _fee(raw: dict, sources: dict, unverified: dict, where: str) -> FeeRule:
    by_county = {}
    for county, override in (raw.get("by_county") or {}).items():
        if not isinstance(override, dict) or "by_county" in override:
            raise TableError(f"{where}.by_county.{county}: give the county's own fields.")
        merged = {k: v for k, v in raw.items() if k != "by_county"}
        for field_name in ("amount", "schedule", "percent", "rate"):
            if field_name in override:
                merged.pop("amount", None), merged.pop("schedule", None)
                merged.pop("percent", None), merged.pop("rate", None)
                break
        merged.update(override)
        by_county[str(county)] = _fee(merged, sources, unverified,
                                      f"{where}.by_county.{county}")
    kind = raw.get("kind")
    if kind not in FEE_KINDS:
        raise TableError(f"{where}: kind {kind!r} is not one of {FEE_KINDS}.")
    if raw.get("source") not in sources:
        raise TableError(f"{where}: source {raw.get('source')!r} is not listed.")
    when = frozenset(raw.get("when", ()))
    if not when <= set(WHEN_CONDITIONS):
        raise TableError(f"{where}: unknown condition in {sorted(when)}.")
    if raw.get("unverified") is not None and raw["unverified"] not in unverified:
        raise TableError(f"{where}: unverified item {raw['unverified']!r} is not listed.")
    rule = dict(key=str(raw["key"]), name=str(raw["name"]), kind=kind,
                source=raw["source"], when=when, taxed=bool(raw.get("taxed", False)),
                unverified=raw.get("unverified"))
    rule["by_county"] = by_county
    if kind == FEE_FLAT:
        rule["amount"] = _money(raw["amount"], f"{where}.amount")
    elif kind == FEE_PER_POUND and raw.get("schedule"):
        # Rates per pound that step up with the weight: each row's amount
        # is the rate for a vehicle in that weight band (HRS 249-33).
        rule["schedule"] = {"any": _steps(raw["schedule"], f"{where}.schedule")}
    elif kind == FEE_PER_POUND:
        rule["rate"] = _money(raw["rate"], f"{where}.rate")
    elif kind in (FEE_WEIGHT, FEE_AGE):
        schedule = raw.get("schedule") or {}
        if kind == FEE_WEIGHT and not set(schedule) <= set(BODIES) | {"any"}:
            raise TableError(f"{where}: schedule bodies must be from {BODIES} or 'any'.")
        rule["schedule"] = {body: _steps(rows, f"{where}.schedule.{body}")
                            for body, rows in schedule.items()}
        if not rule["schedule"]:
            raise TableError(f"{where}: a {kind} fee needs a schedule.")
    else:  # FEE_VALUE
        value_of = raw.get("value_of", VALUE_OF_PRICE)
        if value_of not in VALUE_BASES:
            raise TableError(f"{where}: value_of must be one of {VALUE_BASES}.")
        rule["value_of"] = value_of
        if raw.get("percent") is not None:
            rule["percent"] = _money(raw["percent"], f"{where}.percent")
        else:
            rule["schedule"] = {"any": _steps(raw.get("schedule", ()), f"{where}.schedule")}
    return FeeRule(**rule)


def load_table(path: Path) -> StateTable:
    raw = json.loads(path.read_text(encoding="utf-8"))
    where = path.name
    state = raw.get("state")
    if state not in JURISDICTIONS or path.stem != state:
        raise TableError(f"{where}: state {state!r} must match the file name.")
    sources = {}
    for item in raw.get("sources", ()):
        url = str(item["url"])
        if not url.startswith("https://"):
            raise TableError(f"{where}: source {item['key']!r} needs an https link.")
        sources[item["key"]] = Source(item["key"], str(item["title"]), url,
                                      _date(item["checked"], f"{where}.{item['key']}"))
    if not sources:
        raise TableError(f"{where}: a table needs at least one official source.")
    unverified = {str(k): str(v) for k, v in (raw.get("unverified") or {}).items()}
    rules_raw = dict(raw["rules"])
    rules_raw.setdefault("state", state)
    if rules_raw.get("built_in") and state in state_rules.BUILT_IN:
        rules = state_rules.BUILT_IN[state]
    else:
        rules = state_rules.rules_from_dict({**rules_raw, "built_in": False})
    # A state whose local rate follows the dealership (TN, UT, NV, AL, ...)
    # ships with no dealer place: each store names its own area at setup.
    probe = rules
    if rules.local_by == state_rules.LOCAL_BY_DEALER and not (rules.dealer_place or "").strip():
        probe = replace(rules, dealer_place="(set by the store at setup)")
    errors = state_rules.validate_rules(probe)
    if errors:
        raise TableError(f"{where}: rule sheet problems: {errors}")
    local_rates = raw.get("local_rates", LOCAL_RATES_NONE)
    if local_rates not in (LOCAL_RATES_NONE, LOCAL_RATES_COUNTY, LOCAL_RATES_PLACE):
        raise TableError(f"{where}: local_rates {local_rates!r} is not supported.")
    local_file = raw.get("local_rates_file")
    zip_areas_file = raw.get("zip_areas_file")
    if local_rates != LOCAL_RATES_NONE:
        if not (local_file and (DATA_DIR / local_file).is_file()):
            raise TableError(f"{where}: local rates need a local_rates_file in tables/.")
        _local_editions(local_file)  # parse now, so a bad file cannot ship
    if local_rates == LOCAL_RATES_PLACE:
        if not (zip_areas_file and (DATA_DIR / zip_areas_file).is_file()):
            raise TableError(f"{where}: place rates need a zip_areas_file in tables/.")
        _zip_areas(zip_areas_file)
    fees = tuple(_fee(f, sources, unverified, f"{where}.fees[{i}]")
                 for i, f in enumerate(raw.get("fees", ())))
    if len({f.key for f in fees}) != len(fees):
        raise TableError(f"{where}: two fees share a key.")
    good_from = _date(raw["good_from"], f"{where}.good_from")
    good_through = _date(raw["good_through"], f"{where}.good_through")
    if good_through < good_from:
        raise TableError(f"{where}: good_through is before good_from.")
    nuances = tuple(raw.get("nuances", ()))
    for key in nuances:
        if key not in unverified:
            raise TableError(f"{where}: nuance {key!r} is not in unverified.")
    trade_nuances = tuple(raw.get("trade_nuances", ()))
    for key in trade_nuances:
        if key not in unverified:
            raise TableError(f"{where}: trade nuance {key!r} is not in unverified.")
        if key in nuances:
            raise TableError(f"{where}: {key!r} is listed as a nuance and a trade nuance.")
    lease_built = raw.get("lease", "built") == "built"
    if raw.get("lease", "built") not in ("built", "not_built"):
        raise TableError(f"{where}: lease must be 'built' or 'not_built'.")
    if raw.get("state_rate_source") not in sources:
        raise TableError(f"{where}: state_rate_source must name a listed source.")
    return StateTable(
        state=state, name=str(raw["name"]), good_from=good_from,
        good_through=good_through, sources=sources, rules=rules,
        state_rate=_money(raw["state_rate_percent"], f"{where}.state_rate_percent") / 100,
        local_rates=local_rates, local_rates_file=local_file,
        zip_areas_file=zip_areas_file, fees=fees,
        unverified=unverified, nuances=nuances, trade_nuances=trade_nuances,
        lease_built=lease_built,
    )


@dataclass(frozen=True)
class LocalEdition:
    """One dated table of local rates (percent), with its source. The
    Florida county file (decision 32) is the pattern: one edition per
    calendar ``year``, or an explicit ``good_from``/``good_through`` for a
    state whose local rates change each quarter."""

    good_from: date
    good_through: date
    source: str
    rates_percent: dict


@lru_cache(maxsize=None)
def _local_editions(name: str) -> tuple:
    raw = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    out = []
    for i, item in enumerate(raw.get("editions", ())):
        where = f"{name}.editions[{i}]"
        if "year" in item:
            year = int(item["year"])
            start, end = date(year, 1, 1), date(year, 12, 31)
        else:
            start = _date(item["good_from"], f"{where}.good_from")
            end = _date(item["good_through"], f"{where}.good_through")
        if not str(item.get("source", "")).strip():
            raise TableError(f"{where}: an edition needs its source.")
        rates = {str(k): _money(v, f"{where}.{k}") for k, v in item["rates_percent"].items()}
        out.append(LocalEdition(start, end, str(item["source"]), rates))
    out.sort(key=lambda e: e.good_from)
    for a, b in zip(out, out[1:]):
        if b.good_from <= a.good_through:
            raise TableError(f"{name}: editions overlap.")
    if not out:
        raise TableError(f"{name}: no editions.")
    return tuple(out)


@lru_cache(maxsize=None)
def _zip_areas(name: str) -> dict:
    """A state's ZIP -> local tax areas file: {"zips": {"80202": ["Denver"]}}."""
    raw = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    if not str(raw.get("source", "")).strip():
        raise TableError(f"{name}: a ZIP-to-area file needs its source.")
    return {z: tuple(areas) for z, areas in raw["zips"].items()}


def local_rate(table: "StateTable", area: str, deal_day: date) -> tuple:
    """(rate as a fraction or None, problem). No local tax is (0, "")."""
    if table.local_rates == LOCAL_RATES_NONE:
        return Decimal("0"), ""
    edition = next((e for e in _local_editions(table.local_rates_file)
                    if e.good_from <= deal_day <= e.good_through), None)
    if edition is None:
        return None, (f"No built-in {table.name} local rates cover "
                      f"{deal_day.isoformat()}. A manager loads current rates.")
    if area not in edition.rates_percent:
        return None, (f"{area} is not in the built-in {table.name} local rate "
                      "table. Type its rate from the state's rate list.")
    return edition.rates_percent[area] / 100, ""


@lru_cache(maxsize=1)
def tables() -> dict:
    """Every shipped state table, by postal code."""
    return {path.stem: load_table(path) for path in sorted(STATES_DIR.glob("*.json"))}


def missing_states() -> tuple:
    """The jurisdictions with no built-in table yet. Release waits until
    this is empty (decision 33)."""
    have = tables()
    return tuple(st for st in JURISDICTIONS if st not in have)


# ---------------------------------------------------------------- fees


def _applies(rule: FeeRule, car: Vehicle) -> Optional[bool]:
    """True, False, or None when the deal has not said a fact it needs."""
    checks = {
        WHEN_NEW: car.is_new,
        WHEN_USED: None if car.is_new is None else not car.is_new,
        WHEN_FINANCED: car.financed,
        WHEN_PLATE_TRANSFER: car.plate_transfer,
        WHEN_NEW_PLATE: None if car.plate_transfer is None else not car.plate_transfer,
        WHEN_FIRST_REGISTRATION: car.first_registration,
        WHEN_RETAIL: not car.lease,
        WHEN_LEASE: car.lease,
    }
    unknown = False
    for condition in rule.when:
        value = checks[condition]
        if value is False:
            return False
        if value is None:
            unknown = True
    return None if unknown else True


_ASK = {
    WHEN_NEW: "whether the vehicle is new or used",
    WHEN_USED: "whether the vehicle is new or used",
    WHEN_FINANCED: "whether the deal is financed",
    WHEN_PLATE_TRANSFER: "whether the buyer transfers a plate",
    WHEN_NEW_PLATE: "whether the buyer transfers a plate",
    WHEN_FIRST_REGISTRATION: "whether the buyer already has a plate in this state",
}


def _pick(steps: tuple, value: Decimal) -> Optional[Decimal]:
    for step in steps:
        if step.holds(value):
            return step.amount
    return None


def fee_line(rule: FeeRule, car: Vehicle, deal_day: date, table: StateTable,
             county: Optional[str] = None) -> Optional[FeeLine]:
    """The fee as a line on the deal, or None when it does not apply.
    ``county`` is the buyer's county, for a fee that differs by county;
    None when the ZIP crosses counties and the clerk has not picked."""
    if rule.by_county:
        if county is None:
            if _applies(rule, car) is False:
                return None
            alert = table.unverified[rule.unverified] if rule.unverified else ""
            return FeeLine(rule.key, rule.name, None, rule.taxed, rule.source,
                           f"{rule.name}: the amount depends on the county. Pick the "
                           "county where the buyer registers the vehicle.", alert)
        chosen = rule.by_county.get(county, replace(rule, by_county={}))
        out = fee_line(chosen, car, deal_day, table)
        if out is not None and out.amount == 0 and county not in rule.by_county:
            return None  # charged only in the listed counties
        return out
    applies = _applies(rule, car)
    if applies is False:
        return None

    def line(amount: Optional[Decimal], problem: str = "") -> FeeLine:
        if amount is not None:
            amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)
        alert = table.unverified[rule.unverified] if rule.unverified else ""
        return FeeLine(rule.key, rule.name, amount, rule.taxed, rule.source,
                       problem, alert)

    if applies is None:
        missing = sorted({_ASK[c] for c in rule.when if c in _ASK})
        return line(None, "The deal must say " + " and ".join(missing) + ".")
    if rule.kind == FEE_FLAT:
        return line(rule.amount)
    if rule.kind == FEE_PER_POUND:
        if car.weight_lbs is None:
            return line(None, f"{rule.name}: type the vehicle's weight in pounds.")
        rate = rule.rate
        if rate is None:
            rate = _pick(rule.schedule["any"], car.weight_lbs)
            if rate is None:
                return line(None, f"{rule.name}: {car.weight_lbs} pounds is outside the "
                                  "built-in schedule. Type the fee from the state's chart.")
        return line(car.weight_lbs * rate)
    if rule.kind == FEE_WEIGHT:
        if car.weight_lbs is None:
            return line(None, f"{rule.name}: type the vehicle's weight in pounds.")
        steps = rule.schedule.get("any")
        if steps is None:
            if car.body not in rule.schedule:
                return line(None, f"{rule.name}: pick the body type "
                                  f"({' or '.join(sorted(rule.schedule))}).")
            steps = rule.schedule[car.body]
        amount = _pick(steps, car.weight_lbs)
        if amount is None:
            return line(None, f"{rule.name}: {car.weight_lbs} pounds is outside the "
                              "built-in schedule. Type the fee from the state's chart.")
        return line(amount)
    if rule.kind == FEE_AGE:
        if car.model_year is None:
            return line(None, f"{rule.name}: type the vehicle's model year.")
        age = Decimal(max(0, deal_day.year - car.model_year))
        amount = _pick(rule.schedule["any"], age)
        if amount is None:
            return line(None, f"{rule.name}: no built-in amount for a vehicle {age} years old.")
        return line(amount)
    value = car.price if rule.value_of == VALUE_OF_PRICE else car.msrp
    if value is None:
        what = "selling price" if rule.value_of == VALUE_OF_PRICE else "MSRP"
        return line(None, f"{rule.name}: type the vehicle's {what}.")
    if rule.percent is not None:
        return line(value * rule.percent / 100)
    amount = _pick(rule.schedule["any"], value)
    if amount is None:
        return line(None, f"{rule.name}: no built-in amount for a value of {value}.")
    return line(amount)


# ---------------------------------------------------------------- the preset


def preset_for_zip(zip_text: str, car: Vehicle, deal_day: date,
                   *, county: str = "", state: str = "", area: str = "",
                   store_area: str = "") -> ZipPreset:
    """What the buyer's registration ZIP fills on a deal.

    ``county`` and ``state`` are the clerk's pick when the ZIP crosses a
    line, and ``area`` is the clerk's pick of local tax area in a state
    with place rates; the app never picks between places. ``store_area``
    is the store's own county or area from setup (the rule sheet's
    dealer place): in a state whose local rate follows the dealership,
    it sets the local rate and the buyer's county does not. The certifier
    approves every filled figure (decision 33).
    """
    zip5 = normalize_zip(zip_text)
    places = places_for_zip(zip5)
    problems: list[str] = []
    if not zip5:
        return ZipPreset(zip_text, (), None, None, None, (),
                         ("Type the buyer's five-digit registration ZIP.",))
    states = tuple(dict.fromkeys(p[0] for p in places))
    if state and state not in states and states:
        problems.append(f"ZIP {zip5} is not in {state}. Check the buyer's address.")
    chosen_state = state or (states[0] if len(states) == 1 else None)
    if not places:
        problems.append(f"ZIP {zip5} is not in the built-in ZIP list. Pick the state "
                        "and county where the buyer registers the vehicle.")
    elif chosen_state is None:
        problems.append(f"ZIP {zip5} crosses a state line ({' and '.join(states)}). "
                        "Pick the state where the buyer registers the vehicle.")
    counties = tuple(c for s, c in places if s == chosen_state)
    chosen_county = county or (counties[0] if len(counties) == 1 else None)
    by_dealer = bool(chosen_state in tables()
                     and tables()[chosen_state].rules.local_by == state_rules.LOCAL_BY_DEALER)
    if chosen_state and not chosen_county and len(counties) > 1 and not by_dealer:
        problems.append(f"ZIP {zip5} crosses {', '.join(counties)}. Pick the county "
                        "where the buyer registers the vehicle.")
    table = tables().get(chosen_state) if chosen_state else None
    if chosen_state and table is None:
        problems.append(f"{chosen_state} has no built-in tax and fee table yet. "
                        "Type the tax and fees, and a manager approves them.")
        return ZipPreset(zip5, places, chosen_state, chosen_county, None, (), tuple(problems))
    if table is None:
        return ZipPreset(zip5, places, None, chosen_county, None, (), tuple(problems))
    period = table.period_problem(deal_day)
    if period:
        problems.append(period)
    if car.lease and not table.lease_built:
        problems.append(f"{table.name} lease tax is not built in yet. Type the lease "
                        "tax and fees from the state's rules.")
    lines = tuple(line for rule in table.fees
                  if (line := fee_line(rule, car, deal_day, table, chosen_county))
                  is not None)
    problems.extend(line.problem for line in lines if line.problem)
    local_area, rate, choices = None, None, ()
    if table.local_rates == LOCAL_RATES_NONE:
        rate = Decimal("0")
    elif by_dealer:
        local_area = (store_area or "").strip() or None
        if not local_area:
            problems.append(
                f"{table.name} taxes a dealer's sale at the dealership's local rate. "
                "A manager names the store's own county or area on the rule sheet "
                "in setup.")
    elif table.local_rates == LOCAL_RATES_COUNTY:
        choices = counties
        local_area = chosen_county
    else:
        choices = _zip_areas(table.zip_areas_file).get(zip5, ())
        local_area = area or (choices[0] if len(choices) == 1 else None)
        if area and choices and area not in choices:
            problems.append(f"ZIP {zip5} is not in {area}. Check the buyer's address.")
        if not local_area:
            problems.append(
                f"ZIP {zip5} crosses {', '.join(choices)}. Pick the local tax area "
                "where the buyer registers the vehicle." if choices else
                f"ZIP {zip5} is not in the built-in {table.name} local area list. "
                "Pick the local tax area from the state's rate list.")
    if local_area:
        rate, problem = local_rate(table, local_area, deal_day)
        if problem:
            problems.append(problem)
    shown = table.nuances + (table.trade_nuances if car.has_trade is not False else ())
    alerts = tuple(Alert(f"{table.state}.{key}", table.unverified[key])
                   for key in shown)
    alerts += tuple(Alert(f"{table.state}.{line.key}", line.alert, line.key, line.amount)
                    for line in lines if line.alert)
    return ZipPreset(zip5, places, chosen_state, chosen_county, table.state_rate,
                     lines, tuple(dict.fromkeys(problems)), alerts,
                     local_area, rate, choices, by_dealer)


# ---------------------------------------------------------------- alerts

CONFIRM = "confirm"
OVERRIDE = "override"


@dataclass(frozen=True)
class Alert:
    """A nuance the certifier confirms or overrides (decision 33)."""

    key: str  # "FL.registration": stable, so an answer ties to it
    text: str
    fee_key: Optional[str] = None
    amount: Optional[Decimal] = None  # the figure the app filled


@dataclass(frozen=True)
class AlertAnswer:
    """The certifier's answer to one alert."""

    key: str
    action: str  # CONFIRM or OVERRIDE
    certifier: str
    amount: Optional[Decimal] = None  # the figure the certifier keeps
    note: str = ""  # optional; the app never asks or judges why


def open_alerts(preset: ZipPreset, answers) -> list:
    """The alerts still unanswered, or answered wrongly, as plain
    sentences. Empty means the certifier has dealt with every nuance.

    Every answer names the certifier, so the log shows who saw the
    alert and certified. A confirm keeps the filled figure; an override
    keeps the certifier's own amount. The app never asks why (Lane:
    "We're not the referee"). A confirm tied to a different filled
    figure does not count: when the figure changes, the alert opens
    again.
    """
    by_key = {a.key: a for a in answers}
    out = []
    for alert in preset.alerts:
        answer = by_key.get(alert.key)
        if answer is None:
            out.append(f"Confirm or override: {alert.text}")
            continue
        if not (answer.certifier or "").strip():
            out.append(f"Name the certifier who answers: {alert.text}")
        elif answer.action == CONFIRM:
            if alert.fee_key and alert.amount is None:
                out.append(f"Nothing to confirm yet: {alert.text}")
            elif answer.amount is not None and answer.amount != alert.amount:
                out.append(f"The filled figure changed. Confirm it again: {alert.text}")
        elif answer.action == OVERRIDE:
            if alert.fee_key and (answer.amount is None or answer.amount < 0):
                out.append(f"Type the amount you keep: {alert.text}")
        else:
            out.append(f"Confirm or override: {alert.text}")
    return out


def kept_amounts(preset: ZipPreset, answers) -> dict:
    """The fee amounts the deal carries after the certifier's answers:
    the filled figure, or the override where one was given."""
    amounts = {line.key: line.amount for line in preset.fees}
    by_key = {a.key: a for a in answers}
    for alert in preset.alerts:
        answer = by_key.get(alert.key)
        if answer and answer.action == OVERRIDE and alert.fee_key:
            amounts[alert.fee_key] = answer.amount
    return amounts
