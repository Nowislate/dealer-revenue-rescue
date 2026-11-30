"""The ZIP preset on a retail deal (decision 33).

The buyer's registration ZIP fills the government fees from the built-in
state table (``us_tables``). The person who certifies the deal approves
the filled figures in the certify step (Lane, 2026-11-30, on the card):
every nuance is an alert the certifier confirms or overrides by name,
and the app never asks why ("We're not the referee").

Scope: a buyer who registers in the store's own state fills from the
built-in state table. A buyer who registers in another state runs on
the out-of-state layer (``out_of_state``): the selling state's rule for
the way the car leaves sets the tax, its open items are alerts, and the
clerk types any government fees the store collects.

The tax rates still come from the store's approved preset (decisions 2,
21, 32). The ZIP preset's rate is compared with it: a difference is an
alert for the certifier, never a silent change.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Optional

from . import out_of_state, state_rules, us_tables
from .models import D

EVENT_ZIP_PRESET_APPLIED = "zip_preset_applied"
EVENT_ZIP_ALERT_ANSWERED = "zip_alert_answered"


@dataclass
class RegistrationFacts:
    """Facts a state's fee schedule may need, typed on the deal. ``None``
    is "not said yet"; a fee that needs one asks for it."""

    body: Optional[str] = None  # us_tables.BODY_AUTO or BODY_TRUCK
    weight_lbs: Optional[Decimal] = None
    msrp: Optional[Decimal] = None
    plate_transfer: Optional[bool] = None
    first_registration: Optional[bool] = None


@dataclass
class ZipState:
    """What the deal keeps about its ZIP preset."""

    facts: RegistrationFacts = field(default_factory=RegistrationFacts)
    answers: dict = field(default_factory=dict)  # alert key -> AlertAnswer
    area: str = ""  # the clerk's local-area pick, place-rate states
    # Out-of-state deals: how the car leaves (out_of_state.METHODS), and
    # the home state's sales tax rate (a fraction) where the selling
    # state collects at that rate.
    delivery: str = ""
    home_rate: Optional[Decimal] = None


def facts_to_dict(f: RegistrationFacts) -> dict:
    return {"body": f.body,
            "weight_lbs": None if f.weight_lbs is None else str(f.weight_lbs),
            "msrp": None if f.msrp is None else str(f.msrp),
            "plate_transfer": f.plate_transfer,
            "first_registration": f.first_registration}


def facts_from_dict(data: dict) -> RegistrationFacts:
    data = data or {}

    def money(key):
        return None if data.get(key) in (None, "") else D(data[key])
    return RegistrationFacts(body=data.get("body"), weight_lbs=money("weight_lbs"),
                             msrp=money("msrp"), plate_transfer=data.get("plate_transfer"),
                             first_registration=data.get("first_registration"))


def state_to_dict(s: ZipState) -> dict:
    out = {"facts": facts_to_dict(s.facts), "area": s.area,
           "answers": [{"key": a.key, "action": a.action, "certifier": a.certifier,
                        "amount": None if a.amount is None else str(a.amount),
                        "note": a.note} for a in s.answers.values()]}
    if s.delivery:
        out["delivery"] = s.delivery
    if s.home_rate is not None:
        out["home_rate"] = str(s.home_rate)
    return out


def state_from_dict(data: Optional[dict]) -> ZipState:
    data = data or {}
    answers = {}
    for a in data.get("answers") or ():
        answers[a["key"]] = us_tables.AlertAnswer(
            a["key"], a["action"], a["certifier"],
            None if a.get("amount") in (None, "") else D(a["amount"]), a.get("note", ""))
    home_rate = data.get("home_rate")
    return ZipState(facts_from_dict(data.get("facts")), answers, data.get("area", ""),
                    data.get("delivery", ""),
                    None if home_rate in (None, "") else D(home_rate))


def store_state(preset) -> str:
    """The store's state from its rule sheet; Florida for a preset from
    before decision 22."""
    rules = getattr(preset, "rules", None)
    return ((rules.state if rules is not None else "") or "FL").strip().upper()


def out_of_state_for(store_state: str, buyer, zstate: ZipState,
                     lease: bool = False) -> Optional[out_of_state.OutOfStatePreset]:
    """The out-of-state rule when the buyer registers in another state
    than the store's; None for an in-state buyer. A lease to an
    out-of-state buyer is not built: it carries one alert and keeps the
    store's rates."""
    store = (store_state or "").strip().upper()
    home = (getattr(buyer, "state", "") or "").strip().upper()
    if not store or not home or home == store:
        return None
    if store not in out_of_state.table():
        return None  # a typed rule sheet outside the 51: runs as before
    if lease:
        return out_of_state.OutOfStatePreset(store, home, "", alerts=(us_tables.Alert(
            f"OOS.{store}.lease",
            f"The buyer registers in {home}. Out-of-state lease rules are not built; "
            "the worksheet uses the store's own rates."),))
    return out_of_state.preset_for(store, home, zstate.delivery, zstate.home_rate)


def applies(store_state: str, preset: us_tables.ZipPreset) -> bool:
    """True when the ZIP preset governs this deal: the ZIP is in the
    built-in ZIP list, the buyer registers in the store's own state, and
    that state has a built-in table. A ZIP not in the list (a PO-box ZIP
    or a typo) falls back to typed fees, as decision 32 does for the
    county."""
    return bool(preset.places and preset.state and preset.state == store_state
                and preset.state in us_tables.tables())


def preset_for_buyer(buyer, vehicle, price, financed: bool, lease: bool,
                     zstate: ZipState, deal_day: date,
                     store_area: str = "", has_trade: Optional[bool] = None) -> us_tables.ZipPreset:
    car = us_tables.Vehicle(
        is_new=vehicle.is_new, body=zstate.facts.body, weight_lbs=zstate.facts.weight_lbs,
        price=price, msrp=zstate.facts.msrp, model_year=vehicle.year, financed=financed,
        plate_transfer=zstate.facts.plate_transfer,
        first_registration=zstate.facts.first_registration, lease=lease,
        has_trade=has_trade)
    return us_tables.preset_for_zip(
        buyer.zip_code, car, deal_day, county=buyer.residence_county.strip(),
        state=(buyer.state or "").strip().upper(), area=zstate.area,
        store_area=store_area)


TRADE_WORDS = {
    state_rules.TRADE_FULL: "full trade-in credit",
    state_rules.TRADE_NONE: "no trade-in credit",
    state_rules.TRADE_CAPPED: "trade-in credit up to a dollar limit",
    state_rules.TRADE_NEW_ONLY: "trade-in credit on a new vehicle only",
}


def _trade_words(rules) -> str:
    words = TRADE_WORDS.get(rules.trade_credit, rules.trade_credit)
    if rules.trade_credit == state_rules.TRADE_CAPPED and rules.trade_credit_cap is not None:
        words = f"trade-in credit up to ${rules.trade_credit_cap:,.2f}"
    if getattr(rules, "trade_credit_rate", None) is not None:
        words += f" on the {format((rules.trade_credit_rate * 100).normalize(), 'f')}% part of the rate only"
    return words


def rule_sheet_alerts(preset: us_tables.ZipPreset, store_rules, has_trade: bool) -> tuple:
    """Where the store's approved rule sheet differs from the built-in
    table on the trade-in credit: an alert for the certifier, never a
    silent change (decision 33; Lane: be careful on trade-in credit).
    Shown only when the deal has a trade."""
    table = us_tables.tables().get(preset.state or "")
    if table is None or store_rules is None or not has_trade:
        return ()
    built, store = table.rules, store_rules
    def trade_rule(r):
        return (r.trade_credit, r.trade_credit_cap, getattr(r, "trade_credit_rate", None))
    if trade_rule(built) == trade_rule(store):
        return ()
    return (us_tables.Alert(
        f"{preset.state}.trade_credit",
        f"The store's rule sheet gives {_trade_words(store)}; the built-in "
        f"{table.name} table gives {_trade_words(built)}."),)


def deal_alerts(preset: us_tables.ZipPreset, fees: Decimal, store_rate: Optional[Decimal],
                store_local_rate: Optional[Decimal], answers=(), store_rules=None,
                has_trade: bool = False) -> tuple:
    """The preset's alerts plus the deal's own: a government-fee total
    that differs from the preset, a store rate that differs from the
    built-in rate, or a trade-in rule that differs from the built-in
    one. Each is the certifier's to confirm or override."""
    out = list(preset.alerts)
    out.extend(rule_sheet_alerts(preset, store_rules, has_trade))
    kept = preset_total(preset, answers)
    if kept is not None and fees != kept:
        out.append(us_tables.Alert(
            f"{preset.state}.government_fees",
            f"Government fees on the deal (${fees:,.2f}) differ from "
            f"the ZIP preset (${kept:,.2f}).", "government_fees", fees))
    if store_rate is not None and preset.state_rate is not None and store_rate != preset.state_rate:
        out.append(us_tables.Alert(
            f"{preset.state}.state_rate",
            f"The store's approved state rate ({store_rate * 100:.4g}%) differs from the "
            f"built-in rate ({preset.state_rate * 100:.4g}%)."))
    if (store_local_rate is not None and preset.local_rate is not None
            and store_local_rate != preset.local_rate):
        out.append(us_tables.Alert(
            f"{preset.state}.local_rate",
            f"The store's approved local rate for {preset.local_area} "
            f"({store_local_rate * 100:.4g}%) differs from the built-in rate "
            f"({preset.local_rate * 100:.4g}%)."))
    return tuple(out)


def preset_total(preset: us_tables.ZipPreset, answers) -> Optional[Decimal]:
    """The government-fee total after the certifier's answers, or None
    while any fee cannot be figured."""
    amounts = us_tables.kept_amounts(preset, list(answers))
    if any(v is None for v in amounts.values()):
        return None
    return sum(amounts.values(), Decimal("0"))


def certify_problems(preset: us_tables.ZipPreset, alerts: tuple, answers: dict,
                     certifier: str) -> list:
    """Why the deal cannot be certified on its ZIP preset yet. Answers
    count only when the certifier gave them: the certifier approves."""
    problems = list(preset.problems)
    mine = [a for a in answers.values() if a.certifier == certifier]
    probe = replace(preset, alerts=alerts)
    problems.extend(us_tables.open_alerts(probe, mine))
    return problems


class ZipPresetMixin:
    """The ZIP preset on a deal session (retail or lease). A session
    supplies ``self.zip`` (ZipState), ``self.preset``, ``self.deal_id``,
    ``self.current_user``, ``_audit``, ``_after_edit``, ``save``, and:

    * ``_zip_money()`` -> (buyer, vehicle, price, financed, lease)
    * ``_zip_has_trade()``: True when the deal carries a trade-in.
    * ``_zip_fees()`` / ``_set_zip_fees(total)``: the deal's government-fee
      field (retail ``government_fees``, lease ``license_fee``).
    """


    def _zip_has_trade(self) -> bool:
        """True when the deal carries a trade-in. Each session says."""
        raise NotImplementedError

    def set_registration_facts(self, **facts) -> None:
        """Set the facts a state's fee schedule may need: body, weight_lbs,
        msrp, plate_transfer, first_registration."""
        new = replace(self.zip.facts, **facts)
        if new != self.zip.facts:
            self.zip.facts = new
            self._after_edit("registration_facts")

    def set_local_area(self, area: str) -> None:
        """The clerk's pick of local tax area when the ZIP crosses one."""
        area = (area or "").strip()
        if area != self.zip.area:
            self.zip.area = area
            self._after_edit("local_area")

    def set_delivery(self, method: str) -> None:
        """How the car leaves on an out-of-state deal (out_of_state.METHODS)."""
        method = (method or "").strip()
        if method and method not in out_of_state.METHODS:
            raise ValueError(f"Unknown way out {method!r}.")
        if method != self.zip.delivery:
            self.zip.delivery = method
            self._after_edit("delivery")

    def set_home_rate(self, rate) -> None:
        """The buyer's home-state sales tax rate, a fraction (0.06), where
        the selling state collects at that rate."""
        rate = None if rate in (None, "") else D(rate)
        if rate is not None and not (Decimal("0") <= rate < Decimal("1")):
            raise ValueError("The home-state rate is a fraction from 0 to under 1.")
        if rate != self.zip.home_rate:
            self.zip.home_rate = rate
            self._after_edit("home_rate")

    def out_of_state(self) -> Optional[out_of_state.OutOfStatePreset]:
        buyer, _vehicle, _price, _financed, lease = self._zip_money()
        return out_of_state_for(self.preset.rules.state if self.preset else "",
                                buyer, self.zip, lease)

    def zip_preset(self, deal_day=None) -> us_tables.ZipPreset:
        buyer, vehicle, price, financed, lease = self._zip_money()
        return preset_for_buyer(buyer, vehicle, price, financed, lease, self.zip,
                                deal_day or date.today(),
                                store_area=self.preset.rules.dealer_place or "",
                                has_trade=self._zip_has_trade())

    def zip_preset_applies(self, preset: Optional[us_tables.ZipPreset] = None) -> bool:
        preset = preset or self.zip_preset()
        return applies(self.preset.rules.state, preset)

    def zip_alerts(self, preset: Optional[us_tables.ZipPreset] = None) -> tuple:
        preset = preset or self.zip_preset()
        try:
            store_local = self.preset.local_rate_for(self._zip_money()[0].residence_county.strip())
        except KeyError:
            store_local = None
        return deal_alerts(preset, self._zip_fees(), self.preset.state_tax_rate, store_local,
                           list(self.zip.answers.values()), self.preset.rules,
                           self._zip_has_trade())

    def apply_zip_preset(self, deal_day=None) -> us_tables.ZipPreset:
        """Fill the government fees from the buyer's ZIP. Does nothing to
        a deal the preset does not govern (out of state, or no table)."""
        preset = self.zip_preset(deal_day)
        if not self.zip_preset_applies(preset):
            return preset
        total = preset_total(preset, self.zip.answers.values())
        # The certifier's override of a typed total that differed from
        # the preset is the total they keep (decision 33).
        kept = self.zip.answers.get(f"{preset.state}.government_fees")
        if kept is not None and kept.action == us_tables.OVERRIDE and kept.amount is not None:
            total = kept.amount
        if total is not None and total != self._zip_fees():
            self._set_zip_fees(total)
            self._audit(EVENT_ZIP_PRESET_APPLIED, {
                "deal_id": self.deal_id, "state": preset.state,
                "government_fees": str(total),
                "fees": {line.key: str(line.amount) for line in preset.fees}})
            self._after_edit("zip_preset")
        return preset

    def answer_zip_alert(self, key: str, action: str, *, amount=None, note: str = "",
                         user: Optional[object] = None) -> None:
        """The certifier confirms or overrides one alert, by name. The app
        never asks why (decision 33); the note is optional."""
        if action not in (us_tables.CONFIRM, us_tables.OVERRIDE):
            raise ValueError("Answer an alert with confirm or override.")
        actor = user or self.current_user
        answer = us_tables.AlertAnswer(key, action, actor.username,
                                       None if amount in (None, "") else D(amount), note)
        changed = self.zip.answers.get(key) != answer
        self.zip.answers[key] = answer
        self._audit(EVENT_ZIP_ALERT_ANSWERED, {
            "deal_id": self.deal_id, "alert": key, "action": action,
            "amount": None if answer.amount is None else str(answer.amount),
            "note": note})
        if action == us_tables.OVERRIDE:
            self.apply_zip_preset()
        if changed and getattr(self, "certification", None) is not None:
            # A changed answer is an edit: it voids the certification.
            self._after_edit("zip_alert")
        self.save()

    def _zip_problems(self, certifier: str) -> list:
        oos = self.out_of_state()
        if oos is not None:
            mine = [a for a in self.zip.answers.values() if a.certifier == certifier]
            return list(oos.problems) + us_tables.open_alerts(oos, mine)
        preset = self.zip_preset()
        if not self.zip_preset_applies(preset):
            return []
        return certify_problems(preset, self.zip_alerts(preset), self.zip.answers,
                                   certifier)

