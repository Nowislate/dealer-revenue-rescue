"""Decision 33 on a retail deal: the buyer's ZIP fills the government
fees, and the certifier confirms or overrides each nuance by name.

Run from the repo root:
    python3 -m unittest discover -s tests
"""

import dataclasses
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dealerpaperwork import us_tables as u
from dealerpaperwork.deal_flow import CertificationError, DealSession
from dealerpaperwork.models import Buyer, TradeIn, Vehicle

from test_deal_flow import DealFlowTestCase

D = Decimal


class ZipPresetBase(DealFlowTestCase):
    def setUp(self):
        super().setUp()
        rates = dict(self.preset.county_surtax_rates, Pinellas=D("0.01"))
        self.preset = dataclasses.replace(self.preset, county_surtax_rates=rates)

    def session(self):
        return DealSession(user=self.fi, preset=self.preset, setup_path=self.setup_path,
                           deals_dir=self.deals_dir, audit_log=self.audit)

    def walk(self, s, zip_code="33765", county="Pinellas", money=None):
        s.set_buyer(Buyer(full_name="Sample Buyer", state="FL", zip_code=zip_code,
                          residence_county=county))
        s.advance()
        s.set_vehicle(Vehicle(year=2026, make="Sample", model="Vehicle",
                              vin="1SAMPLEVIN0000000", is_new=True))
        s.advance()
        s.set_trade(TradeIn(description="Sample trade", allowance=D("10000")))
        s.set_money(**(money or {"selling_price": D("35000")}))
        s.set_payment_terms(term_months=60, annual_rate=D("0.0699"))
        s.set_registration_facts(body=u.BODY_AUTO, weight_lbs=D("3600"),
                                 plate_transfer=False, first_registration=True)



class ZipPresetDealTest(ZipPresetBase):
    def test_zip_fills_government_fees(self):
        s = self.session()
        self.walk(s)
        p = s.apply_zip_preset(date(2026, 12, 1))
        self.assertTrue(s.zip_preset_applies(p))
        # Title 77.25 + lien 2.00 + initial registration 225.00
        # + plate 28.00 + registration 32.50 = 364.75 (FLHSMV fee page)
        # + statutory fees and service charge 13.10 (HSMV 83140) = 377.85.
        self.assertEqual(s.inputs.government_fees, D("377.85"))
        self.assertIn("zip_preset_applied", self.audit_types())

    def test_certifier_must_answer_every_alert(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        s.advance()
        s.advance()
        with self.assertRaises(CertificationError) as caught:
            s.certify()
        self.assertIn("Confirm or override", str(caught.exception))
        for alert in s.zip_alerts():
            s.answer_zip_alert(alert.key, u.CONFIRM, amount=alert.amount)
        record = s.certify()
        self.assertEqual(record.certifier_username, "fay")
        self.assertIn("zip_alert_answered", self.audit_types())
        certified = [e for e in self.audit.read_events() if e.event_type == "deal_certified"][-1]
        self.assertTrue(certified.details["zip_alerts"])

    def test_override_carries_the_certifiers_amount(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        s.answer_zip_alert("FL.registration", u.OVERRIDE, amount="46.15")
        # 377.85 - 32.50 + 46.15 = 391.50
        self.assertEqual(s.inputs.government_fees, D("391.50"))

    def test_answers_from_someone_else_do_not_count(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        for alert in s.zip_alerts():
            s.answer_zip_alert(alert.key, u.CONFIRM, amount=alert.amount, user=self.manager)
        s.advance()
        s.advance()
        with self.assertRaises(CertificationError):
            s.certify(self.fi)
        self.assertEqual(s.certify(self.manager).certifier_username, "manny")

    def test_override_of_a_typed_total_keeps_the_certifiers_amount(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        s.set_money(government_fees=D("400.00"))
        s.answer_zip_alert("FL.government_fees", u.OVERRIDE, amount="450.00")
        self.assertEqual(s.inputs.government_fees, D("450.00"))

    def test_changed_answer_voids_the_certification(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        for alert in s.zip_alerts():
            s.answer_zip_alert(alert.key, u.CONFIRM, amount=alert.amount)
        s.advance()
        s.advance()
        s.certify()
        self.assertIsNotNone(s.certification)
        # Same amount, new note: only the answer changed, no money moved.
        first = s.zip_alerts()[0]
        s.answer_zip_alert(first.key, u.CONFIRM, amount=first.amount, note="Rechecked")
        self.assertIsNone(s.certification)

    def test_typed_fee_change_is_an_alert(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        s.set_money(government_fees=D("400.00"))
        keys = [a.key for a in s.zip_alerts()]
        self.assertIn("FL.government_fees", keys)

    def test_no_buyer_state_and_unknown_zip_run_as_before(self):
        # A buyer with no state typed is not treated as out of state; the
        # out-of-state layer is in test_out_of_state.py.
        for zip_code, county in (("20878", "Montgomery"), ("00000", "Sample County")):
            s = self.session()
            self.walk(s, zip_code=zip_code, county=county)
            s.set_buyer(dataclasses.replace(s.inputs.buyer, state=""))
            self.assertFalse(s.zip_preset_applies())
            self.assertEqual(s._zip_problems("fay"), [])

    def test_answers_survive_save_and_load(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        s.answer_zip_alert("FL.registration", u.OVERRIDE, amount="46.15", note="County chart")
        s.save()
        again = DealSession.load(s.deal_id, user=self.fi, preset=self.preset,
                                 deals_dir=self.deals_dir, audit_log=self.audit)
        self.assertEqual(again.zip.answers["FL.registration"].amount, D("46.15"))
        self.assertEqual(again.zip.facts.weight_lbs, D("3600"))


if __name__ == "__main__":
    unittest.main()


from dealerpaperwork import zip_preset_ui as zui

try:
    import tkinter as _tk
    from tkinter import ttk as _ttk
    _root = _tk.Tk()
    _root.withdraw()
    TK_WINDOW = True
except Exception:  # no Tk, or no display
    TK_WINDOW = False


class ZipPresetScreenTest(ZipPresetBase):
    def test_text_helpers(self):
        self.assertEqual(zui.parse_yes_no("Yes"), True)
        self.assertIsNone(zui.parse_yes_no(""))
        self.assertEqual(zui.parse_number("3,600", "Weight"), D("3600"))
        with self.assertRaises(ValueError):
            zui.parse_number("heavy", "Weight")
        s = self.session()
        self.walk(s)
        lines = zui.fee_lines_text(s.zip_preset(date(2026, 12, 1)))
        self.assertIn("Pinellas", lines[0])
        self.assertTrue(lines[-1].endswith("$   377.85"))

    def test_collect_facts_round_trip(self):
        s = self.session()
        self.walk(s)
        values = {"reg_body": "Truck", "reg_weight": "4,800", "reg_msrp": "",
                  "reg_transfer": "Yes", "reg_has_plate": "Yes"}
        zui.collect_facts(s, lambda name: values.get(name, ""))
        f = s.zip.facts
        self.assertEqual((f.body, f.weight_lbs, f.msrp, f.plate_transfer, f.first_registration),
                         (u.BODY_TRUCK, D("4800"), None, True, False))

    def test_local_area_pick_reaches_the_deal(self):
        s = self.session()
        self.walk(s)
        real = s.zip_preset
        s.zip_preset = lambda *a, **k: dataclasses.replace(
            real(*a, **k), area_choices=("Area One", "Area Two"))
        self.assertEqual(zui.local_area_choices(s), ("Area One", "Area Two"))
        zui.collect_facts(s, lambda name: {"reg_area": "Area Two"}.get(name, ""))
        self.assertEqual(s.zip.area, "Area Two")

    @unittest.skipUnless(TK_WINDOW, "needs Tk and a display")
    def test_alert_buttons_record_the_certifier(self):
        s = self.session()
        self.walk(s)
        s.apply_zip_preset()
        frame = _tk.Frame(_root)
        changed = []
        zui.build_alerts(_tk, frame, s, self.fi, lambda: changed.append(1))
        buttons = [w for box in frame.winfo_children() for row in box.winfo_children()
                   for w in row.winfo_children()
                   if isinstance(w, _tk.Button) and w.cget("text") == "Confirm"]
        self.assertEqual(len(buttons), len(s.zip_alerts()))
        for button in buttons:
            button.invoke()
        self.assertEqual(len(changed), len(buttons))
        self.assertTrue(all(a.certifier == "fay" for a in s.zip.answers.values()))
        facts = _tk.Frame(_root)
        made = {}
        zui.build_facts(_tk, _ttk, facts, s, lambda n, v="": made.setdefault(n, _tk.StringVar(value=v)))
        self.assertEqual(made["reg_weight"].get(), "3600")
        self.assertEqual(made["reg_has_plate"].get(), "No")


from dealerpaperwork.lease_flow import LeaseDealSession, LeaseStep
from test_lease_flow import LeaseFlowTestCase


class ZipPresetLeaseTest(LeaseFlowTestCase):
    def session(self):
        rates = dict(self.preset.county_surtax_rates, Pinellas=D("0.01"))
        preset = dataclasses.replace(self.preset, county_surtax_rates=rates)
        return LeaseDealSession(user=self.fi, preset=preset, setup_path=self.setup_path,
                                deals_dir=self.deals_dir, audit_log=self.audit)

    def test_lease_fills_the_license_fee_and_needs_the_certifier(self):
        s = self.session()
        s.set_buyer(Buyer(full_name="Sample Buyer", state="FL", zip_code="33765",
                          residence_county="Pinellas"))
        s.advance()
        s.set_vehicle(Vehicle(year=2026, make="Sample", model="Vehicle",
                              vin="1SAMPLEVIN0000000", is_new=True))
        s.advance()
        s.set_registration_facts(body=u.BODY_AUTO, weight_lbs=D("3600"),
                                 plate_transfer=False, first_registration=True)
        s.set_lease(msrp="30000", dealer_discount="1500", residual_base_msrp="30000",
                    residual_percent="0.62", term_months=36, money_factor="0.00150")
        s.apply_zip_preset()
        # The lessor titles the car, so no lien: title 77.25 + initial
        # registration 225.00 + plate 28.00 + registration 32.50 = 362.75,
        # + statutory fees and service charge 13.10 (HSMV 83140) = 375.85.
        self.assertEqual(s.lease.license_fee, D("375.85"))
        self.assertEqual(s.advance(), [])
        with self.assertRaises(CertificationError):
            s.certify()
        for alert in s.zip_alerts():
            s.answer_zip_alert(alert.key, u.CONFIRM, amount=alert.amount)
        self.assertEqual(s.certify().certifier_username, "fay")
