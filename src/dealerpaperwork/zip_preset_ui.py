"""Deal-screen pieces for the ZIP preset (decision 33). Shared by the
retail screens; the flow logic lives in ``zip_preset_deal`` and
``DealSession``.

* Vehicle step: the facts a state's fee schedule may need (body type,
  weight, MSRP, plate transfer, first plate in the state).
* Worksheet step: the fees the ZIP filled, line by line, and any stop.
* Review step: each alert, with Confirm and Override for the certifier.
  The app never asks why (Lane: "We're not the referee"); the note is
  optional.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Optional

from . import out_of_state, us_tables

YES_NO = ("", "Yes", "No")
BODY_LABELS = {"": None, "Car": us_tables.BODY_AUTO, "Truck": us_tables.BODY_TRUCK}
DELIVERY_LABELS = {"": "",
                   "Shipped by a carrier (bill of lading)": out_of_state.CARRIER,
                   "Buyer drives it out": out_of_state.DRIVE_OUT,
                   "Someone picks it up for the buyer": out_of_state.AGENT,
                   "Dealer delivers it out of state": out_of_state.DEALER_DELIVERY}


def is_out_of_state_retail(session) -> bool:
    oos = session.out_of_state()
    return oos is not None and not session._zip_money()[4]


def local_area_choices(session) -> tuple:
    """The local tax areas the buyer's ZIP touches, when the clerk must
    pick one (an in-state deal in a place-rate state)."""
    if session.out_of_state() is not None:
        return ()
    try:
        preset = session.zip_preset()
    except Exception:
        return ()
    if not session.zip_preset_applies(preset):
        return ()
    return tuple(preset.area_choices or ())


def oos_lines_text(session) -> list:
    """Plain lines for the worksheet step on an out-of-state deal."""
    oos = session.out_of_state()
    if oos is None or not oos.method:
        return []
    rate = "" if oos.rate is None else (
        f"; collected at {format((oos.rate * 100).normalize(), 'f')}%")
    return [f"Out of state: buyer registers in {oos.home}; car "
            f"{out_of_state.METHOD_WORDS[oos.method]}.",
            f"  {oos.selling} rule: {oos.says}{rate}.",
            "  The buyer's home-state title, registration and tax are not built."]


def store_has_table(preset) -> bool:
    rules = getattr(preset, "rules", None)
    return bool(rules is not None and rules.state in us_tables.tables())


def yes_no(value: Optional[bool]) -> str:
    return "" if value is None else ("Yes" if value else "No")


def parse_yes_no(text: str) -> Optional[bool]:
    return {"Yes": True, "No": False}.get((text or "").strip())


def body_label(body: Optional[str]) -> str:
    return next((k for k, v in BODY_LABELS.items() if v == body), "")


def parse_number(text: str, label: str) -> Optional[Decimal]:
    text = (text or "").replace(",", "").replace("$", "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{label} must be a number.") from None
    if value < 0:
        raise ValueError(f"{label} cannot be negative.")
    return value


def fee_lines_text(preset: us_tables.ZipPreset) -> list:
    """Plain lines for the worksheet step."""
    if not preset.state:
        return []
    lines = [f"Fees from ZIP {preset.zip} ({preset.state}"
             + (f", {preset.local_area}" if preset.local_area else "") + "):"]
    for line in preset.fees:
        amount = "?" if line.amount is None else f"${line.amount:,.2f}"
        lines.append(f"  {line.name:<58} {amount:>10}")
    total = preset.fee_total
    if total is not None:
        lines.append(f"  {'Total government fees':<58} ${total:>9,.2f}")
    return lines


def build_facts(tk, ttk, parent, session, var, label_width: int = 28) -> None:
    """The vehicle-step fields. ``var(name, initial)`` makes a StringVar."""
    facts = session.zip.facts
    tk.Label(parent, anchor="w", justify="left", wraplength=600, fg="#444444",
             text="For the fees the buyer's ZIP fills (title, plate, registration):"
             ).pack(fill="x", pady=(10, 2))

    def combo(label, name, values, initial):
        row = tk.Frame(parent)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, width=label_width, anchor="w").pack(side="left")
        ttk.Combobox(row, textvariable=var(name, initial), values=values,
                     state="readonly", width=12).pack(side="left")

    def entry(label, name, initial):
        row = tk.Frame(parent)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, width=label_width, anchor="w").pack(side="left")
        tk.Entry(row, textvariable=var(name, initial), width=14).pack(side="left")

    combo("Body type", "reg_body", tuple(BODY_LABELS), body_label(facts.body))
    entry("Weight (pounds)", "reg_weight",
          "" if facts.weight_lbs is None else str(facts.weight_lbs))
    entry("MSRP $", "reg_msrp", "" if facts.msrp is None else str(facts.msrp))
    combo("Buyer transfers a plate", "reg_transfer", YES_NO, yes_no(facts.plate_transfer))
    combo("Buyer already has a plate in this state", "reg_has_plate", YES_NO,
          yes_no(None if facts.first_registration is None else not facts.first_registration))
    choices = local_area_choices(session)
    if choices:
        combo("Local tax area", "reg_area", ("",) + choices,
              session.zip.area if session.zip.area in choices else "")
    if is_out_of_state_retail(session):
        tk.Label(parent, anchor="w", justify="left", wraplength=600, fg="#444444",
                 text="The buyer registers in another state. How the car leaves "
                 "sets the tax:").pack(fill="x", pady=(10, 2))
        label = next((k for k, v in DELIVERY_LABELS.items() if v == session.zip.delivery), "")
        row = tk.Frame(parent)
        row.pack(fill="x", pady=2)
        tk.Label(row, text="How the car leaves", width=label_width, anchor="w").pack(side="left")
        ttk.Combobox(row, textvariable=var("oos_delivery", label),
                     values=tuple(DELIVERY_LABELS), state="readonly",
                     width=36).pack(side="left")
        rate = session.zip.home_rate
        entry("Home-state sales tax rate %", "oos_home_rate",
              "" if rate is None else format((rate * 100).normalize(), "f"))


def collect_facts(session, text) -> None:
    """Read the vehicle-step fields. ``text(name)`` returns a field's text."""
    has_plate = parse_yes_no(text("reg_has_plate"))
    session.set_registration_facts(
        body=BODY_LABELS.get(text("reg_body")),
        weight_lbs=parse_number(text("reg_weight"), "Weight"),
        msrp=parse_number(text("reg_msrp"), "MSRP"),
        plate_transfer=parse_yes_no(text("reg_transfer")),
        first_registration=None if has_plate is None else not has_plate,
    )
    if local_area_choices(session):
        session.set_local_area(text("reg_area") or "")
    if is_out_of_state_retail(session):
        session.set_delivery(DELIVERY_LABELS.get(text("oos_delivery"), ""))
        rate = parse_number(text("oos_home_rate"), "Home-state sales tax rate")
        session.set_home_rate(None if rate is None else rate / Decimal(100))


def build_alerts(tk, parent, session, user, on_change) -> None:
    """The review-step alerts, each with Confirm and Override."""
    oos = session.out_of_state()
    if oos is not None:
        problems, alerts = oos.problems, oos.alerts
    else:
        preset = session.zip_preset()
        if not session.zip_preset_applies(preset):
            return
        problems, alerts = preset.problems, session.zip_alerts(preset)
    for problem in problems:
        tk.Label(parent, text="STOP: " + problem, justify="left", anchor="w",
                 wraplength=600, fg="#a00000").pack(fill="x", pady=2)
    if not alerts:
        return
    tk.Label(parent, anchor="w", justify="left", wraplength=600,
             text="Confirm or override each item. Your name is logged with each answer."
             ).pack(fill="x", pady=(10, 2))
    username = user.username if user else ""
    for alert in alerts:
        frame = tk.Frame(parent, bd=1, relief="groove", padx=6, pady=4)
        frame.pack(fill="x", pady=3)
        filled = "" if alert.amount is None else f" Filled: ${alert.amount:,.2f}."
        answer = session.zip.answers.get(alert.key)
        done = ""
        if answer is not None and answer.certifier == username:
            done = (" Confirmed." if answer.action == us_tables.CONFIRM
                    else f" Overridden: ${answer.amount:,.2f}." if answer.amount is not None
                    else " Overridden.")
        tk.Label(frame, text=alert.text + filled + done, justify="left", anchor="w",
                 wraplength=580).pack(fill="x")
        row = tk.Frame(frame)
        row.pack(fill="x")
        amount_var = tk.StringVar(value="" if alert.amount is None else str(alert.amount))

        def confirm(a=alert):
            session.answer_zip_alert(a.key, us_tables.CONFIRM, amount=a.amount, user=user)
            on_change()

        def override(a=alert, v=amount_var):
            try:
                amount = parse_number(v.get(), "Amount") if a.fee_key else None
            except ValueError:
                amount = None
            session.answer_zip_alert(a.key, us_tables.OVERRIDE, amount=amount, user=user)
            on_change()

        tk.Button(row, text="Confirm", command=confirm).pack(side="left")
        if alert.fee_key:
            tk.Entry(row, textvariable=amount_var, width=10).pack(side="left", padx=(12, 2))
        tk.Button(row, text="Override", command=override).pack(side="left")
