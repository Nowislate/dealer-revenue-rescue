"""Decision 33: out-of-state retail deals, from the register Lane
cleared on 2026-11-30. Expected figures are worked by hand from the
register files named in each comment.

Run from the repo root:
    python3 -m unittest discover -s tests
"""

import dataclasses
import importlib.util
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dealerpaperwork import out_of_state as oos, state_rules as sr, us_tables as u
from dealerpaperwork.deal_flow import CertificationError, DealFlowError
from dealerpaperwork.models import Buyer, DealInputs, TradeIn, Vehicle
from dealerpaperwork.presets import Preset
from dealerpaperwork.tax_engine import calculate_retail_deal, cents

from test_zip_preset_deal import ZipPresetBase

D = Decimal


class TableTest(unittest.TestCase):
    def test_every_jurisdiction_has_four_ways_out(self):
        self.assertEqual(set(oos.states()), set(u.JURISDICTIONS))

    @unittest.skipUnless((ROOT / "scripts" / "build_out_of_state_table.py").is_file()
                         and (ROOT / "docs" / "out-of-state-register").is_dir(),
                         "the release folder ships without the build script or register")
    def test_open_items_match_the_register(self):
        spec = importlib.util.spec_from_file_location(
            "build_oos", ROOT / "scripts" / "build_out_of_state_table.py")
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        table = oos.table()
        for state in table:
            self.assertEqual(table[state]["open_items"], build.open_items(state), state)
            self.assertEqual(table[state]["methods"], json.loads(json.dumps(
                build.TREATMENTS[state])), state)
        self.assertEqual(sum(len(e["open_items"]) for e in table.values()), 222)


class RuleTest(unittest.TestCase):
    def test_alabama_listed_states(self):
        # AL.md: drive-out to a listed state pays 2% state tax; SC capped at $500.
        ca = oos.preset_for("AL", "CA", oos.DRIVE_OUT)
        self.assertEqual((ca.kind, ca.rate, ca.max_tax), (oos.TAX_FIXED, D("0.02"), None))
        sc = oos.preset_for("AL", "SC", oos.AGENT)
        self.assertEqual((sc.rate, sc.max_tax), (D("0.02"), D("500")))
        self.assertEqual(oos.preset_for("AL", "TX", oos.DRIVE_OUT).kind, oos.TAX_NONE)
        self.assertEqual(oos.preset_for("AL", "CA", oos.CARRIER).kind, oos.TAX_NONE)

    def test_illinois_chart(self):
        # IL.md: ST-58 rates for non-reciprocal states; SC 5% up to $500.
        p = oos.preset_for("IL", "SC", oos.DRIVE_OUT)
        self.assertEqual((p.rate, p.max_tax), (D("0.05"), D("500")))
        self.assertEqual(oos.preset_for("IL", "AZ", oos.DRIVE_OUT).rate, D("0.056"))
        self.assertEqual(oos.preset_for("IL", "WI", oos.DRIVE_OUT).kind, oos.TAX_NONE)

    def test_michigan_exempt_and_reciprocal(self):
        # MI.md: Oregon (exempt state) pays none; a reciprocal state pays the lesser.
        self.assertEqual(oos.preset_for("MI", "OR", oos.DRIVE_OUT).kind, oos.TAX_NONE)
        p = oos.preset_for("MI", "OH", oos.DRIVE_OUT, D("0.0575"))
        self.assertEqual((p.kind, p.rate), (oos.TAX_HOME, D("0.0575")))
        self.assertEqual(oos.preset_for("MI", "IL", oos.DRIVE_OUT, D("0.0625")).rate, D("0.06"))

    def test_kentucky_eight_states(self):
        self.assertEqual(oos.preset_for("KY", "WA", oos.DEALER_DELIVERY).rate, D("0.06"))
        self.assertEqual(oos.preset_for("KY", "TN", oos.DRIVE_OUT).kind, oos.TAX_NONE)

    def test_home_rate_is_a_missing_fact(self):
        p = oos.preset_for("FL", "GA", oos.DRIVE_OUT)
        self.assertTrue(p.problems)
        self.assertIn("Georgia's state sales tax rate", p.problems[0])

    def test_unproven_treatment_says_so(self):
        p = oos.preset_for("CA", "NV", oos.AGENT)
        self.assertEqual(p.kind, oos.TAX_SELLING)
        first = p.alerts[0].text
        self.assertIn("The register does not prove this", first)
        self.assertIn("OOS.CA.local", [a.key for a in p.alerts])
        self.assertIn("OOS.CA-1", [a.key for a in p.alerts])

    def test_no_method_stops(self):
        self.assertIn("Say how the car leaves", oos.preset_for("TX", "OK", "").problems[0])


class TaxPresetTest(unittest.TestCase):
    """Synthetic deal: $30,000 price, $10,000 trade, Florida store."""

    def tax(self, p):
        preset = oos.tax_preset(Preset(county_surtax_rates={}), p)
        return calculate_retail_deal(DealInputs(
            vehicle=Vehicle(year=2026, make="Sample", model="Vehicle",
                            vin="1SAMPLEVIN0000000", is_new=True),
            selling_price=D("30000"), county_surtax_rate=D("0"),
            trade=TradeIn(allowance=D("10000"))), preset=preset)

    def test_no_tax(self):
        self.assertEqual(self.tax(oos.preset_for("TX", "OK", oos.DRIVE_OUT)).total_tax, D("0"))

    def test_home_rate_on_the_reduced_base(self):
        # FL.md section 4: the trade comes off first. (30,000 - 10,000) x 4% = 800.00
        r = self.tax(oos.preset_for("FL", "NY", oos.DRIVE_OUT, D("0.04")))
        self.assertEqual(r.total_tax, D("800.00"))

    def test_most_tax_limit(self):
        # IL.md: SC buyer, 5% up to $500. 20,000 x 5% = 1,000.00, held to 500.00.
        self.assertEqual(self.tax(oos.preset_for("IL", "SC", oos.DRIVE_OUT)).total_tax,
                         D("500.00"))


class OutOfStateDealTest(ZipPresetBase):
    def walk_md(self, s):
        self.walk(s, zip_code="20878", county="Montgomery")
        s.set_buyer(dataclasses.replace(s.inputs.buyer, state="MD"))

    def test_deal_stops_until_the_facts_are_given(self):
        s = self.session()
        self.walk_md(s)
        with self.assertRaises(DealFlowError) as caught:
            s.compute_worksheet()
        self.assertIn("Say how the car leaves", str(caught.exception))
        s.set_delivery(oos.DRIVE_OUT)
        with self.assertRaises(DealFlowError) as caught:
            s.compute_worksheet()
        self.assertIn("Maryland's state sales tax rate", str(caught.exception))

    def test_home_rate_capped_and_no_local_tax(self):
        s = self.session()
        self.walk_md(s)
        s.set_delivery(oos.DRIVE_OUT)
        s.set_home_rate("0.08")  # FL.md: at most 6%
        r = s.compute_worksheet()
        self.assertEqual(r.county_surtax, D("0.00"))
        self.assertEqual(r.state_tax, cents(r.taxable_base * D("0.06")))
        self.assertEqual(r.total_tax, r.state_tax)
        s.set_home_rate("0.04")
        self.assertFalse(s.worksheet_is_current)
        r = s.compute_worksheet()
        self.assertEqual(r.state_tax, cents(r.taxable_base * D("0.04")))

    def test_certifier_answers_every_open_item(self):
        s = self.session()
        self.walk_md(s)
        s.set_delivery(oos.DRIVE_OUT)
        s.set_home_rate("0.06")
        s.advance()
        s.advance()
        with self.assertRaises(CertificationError) as caught:
            s.certify()
        self.assertIn("Open item FL-4", str(caught.exception))
        for alert in s.out_of_state().alerts:
            s.answer_zip_alert(alert.key, u.CONFIRM)
        self.assertEqual(s.certify().certifier_username, "fay")

    def test_delivery_survives_save_and_load(self):
        s = self.session()
        self.walk_md(s)
        s.set_delivery(oos.CARRIER)
        s.set_home_rate("0.06")
        s.save()
        loaded = type(s).load(s.deal_id, user=self.fi, preset=self.preset,
                              deals_dir=self.deals_dir, audit_log=self.audit)
        self.assertEqual((loaded.zip.delivery, loaded.zip.home_rate), (oos.CARRIER, D("0.06")))


class ScreenTest(ZipPresetBase):
    def test_vehicle_step_fields_and_worksheet_lines(self):
        from dealerpaperwork import zip_preset_ui as ui
        s = self.session()
        self.walk(s, zip_code="20878", county="Montgomery")
        s.set_buyer(dataclasses.replace(s.inputs.buyer, state="MD"))
        self.assertTrue(ui.is_out_of_state_retail(s))
        fields = {"reg_body": "Car", "reg_weight": "3600", "reg_msrp": "",
                  "reg_transfer": "No", "reg_has_plate": "No",
                  "oos_delivery": "Buyer drives it out", "oos_home_rate": "6"}
        ui.collect_facts(s, fields.get)
        self.assertEqual((s.zip.delivery, s.zip.home_rate), (oos.DRIVE_OUT, D("0.06")))
        lines = ui.oos_lines_text(s)
        self.assertIn("buyer registers in MD", lines[0])
        self.assertIn("collected at 6%", lines[1])

    def test_lease_carries_one_alert(self):
        from dealerpaperwork import zip_preset_deal as zp
        p = zp.out_of_state_for("FL", Buyer(state="GA"), zp.ZipState(), lease=True)
        self.assertEqual([a.key for a in p.alerts], ["OOS.FL.lease"])


class DefaultBuyerStateTest(ZipPresetBase):
    def test_new_deal_buyer_registers_in_the_store_state(self):
        # A Texas store's new deal must not default to a Florida buyer:
        # that would silently make every deal out of state.
        tx = dataclasses.replace(self.preset, rules=sr.StateRules(state="TX"))
        from dealerpaperwork.deal_flow import DealSession
        s = DealSession(user=self.fi, preset=tx, setup_path=self.setup_path,
                        deals_dir=self.deals_dir, audit_log=self.audit)
        self.assertEqual(s.inputs.buyer.state, "TX")
        self.assertIsNone(s.out_of_state())
        self.assertEqual(self.session().inputs.buyer.state, "FL")
