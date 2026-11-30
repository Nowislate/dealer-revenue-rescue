"""Decision 33 format growth: a trade-in credit for new vehicles only
(Ohio), a local rate set by the dealership's own area (TN, UT, NV, AL,
AZ, IL, KS, WA), trade nuances shown only with a trade, and an alert
when the store's rule sheet and the built-in table differ on the trade.

Run from the repo root:
    python3 -m unittest discover -s tests
"""

import dataclasses
import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dealerpaperwork import state_rules as sr, us_tables as u, zip_preset_deal as zp
from dealerpaperwork.models import DealInputs, TradeIn, Vehicle
from dealerpaperwork.presets import Preset
from dealerpaperwork.tax_engine import calculate_retail_deal

D = Decimal
DEAL_DAY = date(2026, 12, 1)
CAR = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"), financed=True,
                plate_transfer=False, first_registration=True)


class NewOnlyTradeCreditTest(unittest.TestCase):
    """Synthetic deals worked by hand: 5.75% state rate, no other charges."""

    def setUp(self):
        rules = sr.StateRules(state="OH", trade_credit=sr.TRADE_NEW_ONLY)
        self.assertEqual(sr.validate_rules(rules), [])
        self.preset = Preset(rules=rules, state_tax_rate=D("0.0575"),
                             county_surtax_rates={})

    def tax(self, is_new, trade="10000"):
        return calculate_retail_deal(DealInputs(
            vehicle=Vehicle(year=2026, make="Sample", model="Vehicle",
                            vin="1SAMPLEVIN0000000", is_new=is_new),
            selling_price=D("30000"),
            trade=TradeIn(allowance=D(trade)) if D(trade) else None),
            preset=self.preset).total_tax

    def test_new_vehicle_gets_the_credit(self):
        # (30,000 - 10,000) x 5.75% = 1,150.00
        self.assertEqual(self.tax(True), D("1150.00"))

    def test_used_vehicle_gets_none(self):
        # 30,000 x 5.75% = 1,725.00: the trade does not reduce it.
        self.assertEqual(self.tax(False), D("1725.00"))

    def test_helper(self):
        rules = sr.StateRules(state="OH", trade_credit=sr.TRADE_NEW_ONLY)
        self.assertEqual(sr.trade_credit(rules, D("500"), True), D("500"))
        self.assertEqual(sr.trade_credit(rules, D("500"), False), D("0"))
        full = sr.StateRules(state="OH")
        self.assertEqual(sr.trade_credit(full, D("500"), False), D("500"))

    def test_round_trips_through_the_saved_sheet(self):
        rules = sr.StateRules(state="OH", trade_credit=sr.TRADE_NEW_ONLY)
        self.assertEqual(sr.rules_from_dict(sr.rules_to_dict(rules)).trade_credit,
                         sr.TRADE_NEW_ONLY)


class DealerAreaTest(unittest.TestCase):
    """A synthetic state whose local rate follows the dealership: the
    Florida file with its rule sheet switched to local_by dealer."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        real = u.DATA_DIR
        fl = json.loads((real / "states" / "FL.json").read_text(encoding="utf-8"))
        fl["rules"] = {"tax_kind": "price", "local_by": "dealer", "trade_credit": "full",
                       "taxed": ["accessories", "dealer_fee"], "lease_tax": "monthly"}
        (tmp / "states").mkdir()
        (tmp / "states" / "FL.json").write_text(json.dumps(fl))
        self.table = u.load_table(tmp / "states" / "FL.json")
        patch = mock.patch.object(u, "tables", return_value={"FL": self.table})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.tmp.cleanup)
        del real

    def test_table_ships_without_a_dealer_place(self):
        self.assertEqual(self.table.rules.local_by, sr.LOCAL_BY_DEALER)
        self.assertIsNone(self.table.rules.dealer_place)

    def test_store_area_sets_the_rate_and_the_buyer_county_does_not(self):
        # 32008 crosses four counties; with a dealer-area state the clerk
        # need not pick one. The store's Pinellas rate (1%) applies.
        p = u.preset_for_zip("32008", CAR, DEAL_DAY, store_area="Pinellas")
        self.assertTrue(p.dealer_area)
        self.assertEqual((p.local_area, p.local_rate), ("Pinellas", D("0.01")))
        self.assertFalse(any("crosses" in x for x in p.problems), p.problems)
        self.assertEqual(p.area_choices, ())

    def test_missing_store_area_is_a_stop(self):
        p = u.preset_for_zip("33765", CAR, DEAL_DAY)
        self.assertIsNone(p.local_rate)
        self.assertTrue(any("dealership's local rate" in x for x in p.problems), p.problems)

    def test_store_area_not_in_the_rate_file_is_a_stop(self):
        p = u.preset_for_zip("33765", CAR, DEAL_DAY, store_area="Atlantis")
        self.assertIsNone(p.local_rate)
        self.assertTrue(any("Atlantis" in x for x in p.problems), p.problems)


class TradeNuanceTest(unittest.TestCase):
    def test_trade_conditions_show_only_with_a_trade(self):
        keys = lambda car: [a.key for a in u.preset_for_zip("20878", car, DEAL_DAY).alerts]
        self.assertIn("MD.trade_conditions", keys(CAR))  # not said yet: shown
        self.assertIn("MD.trade_conditions",
                      keys(dataclasses.replace(CAR, has_trade=True)))
        no_trade = keys(dataclasses.replace(CAR, has_trade=False))
        self.assertNotIn("MD.trade_conditions", no_trade)
        self.assertIn("MD.old_vehicle_minimum", no_trade)

    def test_bad_trade_nuance_is_refused(self):
        md = json.loads((u.STATES_DIR / "MD.json").read_text(encoding="utf-8"))
        for bad in (["nope"], ["old_vehicle_minimum"]):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "MD.json"
                path.write_text(json.dumps(dict(md, trade_nuances=bad)))
                with self.assertRaises(u.TableError):
                    u.load_table(path)


class RuleSheetAlertTest(unittest.TestCase):
    def setUp(self):
        self.p = u.preset_for_zip("20878", CAR, DEAL_DAY)
        self.md = u.tables()["MD"].rules

    def test_same_trade_rule_is_quiet(self):
        self.assertEqual(zp.rule_sheet_alerts(self.p, self.md, True), ())

    def test_different_trade_rule_is_an_alert_with_a_trade(self):
        store = dataclasses.replace(self.md, trade_credit=sr.TRADE_CAPPED,
                                    trade_credit_cap=D("5000"))
        (alert,) = zp.rule_sheet_alerts(self.p, store, True)
        self.assertEqual(alert.key, "MD.trade_credit")
        self.assertIn("up to $5,000.00", alert.text)
        self.assertIn("full trade-in credit", alert.text)
        self.assertEqual(zp.rule_sheet_alerts(self.p, store, False), ())

    def test_alert_reaches_the_deal_alerts(self):
        store = dataclasses.replace(self.md, trade_credit=sr.TRADE_NONE)
        keys = [a.key for a in zp.deal_alerts(self.p, self.p.fee_total, None, None, (),
                                              store, True)]
        self.assertIn("MD.trade_credit", keys)


if __name__ == "__main__":
    unittest.main()


class CountyFeeTest(unittest.TestCase):
    """A fee that differs by county, and a weight tax per pound, on a
    synthetic copy of the Maryland table."""

    def setUp(self):
        md = json.loads((u.STATES_DIR / "MD.json").read_text(encoding="utf-8"))
        src = md["fees"][0]["source"]
        md["fees"] = [
            {"key": "county_fee", "name": "County fee", "kind": "flat", "amount": "10",
             "source": src, "by_county": {"Montgomery": {"amount": "25"}}},
            {"key": "beautify", "name": "Beautification", "kind": "flat", "amount": "0",
             "source": src, "by_county": {"Frederick": {"amount": "7"}}},
            {"key": "weight_tax", "name": "Weight tax", "kind": "per_pound",
             "rate": "0.0175", "source": src,
             "by_county": {"Montgomery": {"rate": "0.035"}}},
        ]
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "MD.json"
        path.write_text(json.dumps(md))
        table = u.load_table(path)
        patch = mock.patch.object(u, "tables", return_value={"MD": table})
        patch.start()
        self.addCleanup(patch.stop)

    def fees(self, zip5, **kw):
        p = u.preset_for_zip(zip5, CAR, DEAL_DAY, **kw)
        return p, {line.key: line.amount for line in p.fees}

    def test_county_amounts(self):
        # Montgomery: 25 + 3,600 lb x $0.035 = 126.00; no beautification line.
        p, fees = self.fees("20878")
        self.assertEqual(fees, {"county_fee": D("25.00"), "weight_tax": D("126.00")})
        self.assertEqual(p.fee_total, D("151.00"))

    def test_unlisted_county_takes_the_base_amount(self):
        # Frederick (21701): 10 + 7 + 3,600 x $0.0175 = 63.00
        p, fees = self.fees("21701")
        self.assertEqual(p.county, "Frederick")
        self.assertEqual(fees, {"county_fee": D("10.00"), "beautify": D("7.00"),
                                "weight_tax": D("63.00")})

    def test_county_unknown_is_a_stop(self):
        # Find a Maryland ZIP crossing two counties: the fee waits for the pick.
        crossing = next(z for z, places in u._zips().items()
                        if len({c for s, c in (e.split("|") for e in places) if s == "MD"}) > 1)
        p, fees = self.fees(crossing)
        self.assertIsNone(fees["county_fee"])
        self.assertTrue(any("depends on the county" in x for x in p.problems))

    def test_weight_is_asked(self):
        car = dataclasses.replace(CAR, weight_lbs=None)
        p = u.preset_for_zip("21701", car, DEAL_DAY)
        self.assertTrue(any("Weight tax: type the vehicle's weight" in x for x in p.problems))


class PartRateTradeCreditTest(unittest.TestCase):
    """Oklahoma: 3.25% excise with no trade credit plus 1.25% sales tax
    after the trade (SB 984). Synthetic deals worked by hand."""

    def setUp(self):
        self.rules = sr.StateRules(state="OK", local_by=sr.LOCAL_NONE,
                                   trade_credit_rate=D("0.0125"))
        self.assertEqual(sr.validate_rules(self.rules), [])
        self.preset = Preset(rules=self.rules, state_tax_rate=D("0.045"),
                             county_surtax_rates={})

    def deal(self, trade="10000", price="30000"):
        return calculate_retail_deal(DealInputs(
            vehicle=Vehicle(year=2026, make="Sample", model="Vehicle",
                            vin="1SAMPLEVIN0000000", is_new=True),
            selling_price=D(price),
            trade=TradeIn(allowance=D(trade)) if D(trade) else None),
            preset=self.preset)

    def test_trade_lowers_only_the_part(self):
        # 30,000 x 3.25% = 975.00 plus (30,000 - 10,000) x 1.25% = 250.00
        r = self.deal()
        self.assertEqual(r.total_tax, D("1225.00"))
        self.assertEqual(r.taxable_base, D("30000.00"))
        self.assertIn(("Trade-in credit $10,000.00 on the 1.25% part only",
                       D("-125.00")), r.lines)

    def test_no_trade(self):
        # 30,000 x 4.5% = 1,350.00
        self.assertEqual(self.deal(trade="0").total_tax, D("1350.00"))

    def test_trade_above_the_price(self):
        # The credit stops at the price: 20,000 x 3.25% = 650.00, sales tax 0.
        self.assertEqual(self.deal(trade="25000", price="20000").total_tax, D("650.00"))

    def test_round_trip_and_old_sheets(self):
        back = sr.rules_from_dict(sr.rules_to_dict(self.rules))
        self.assertEqual(back.trade_credit_rate, D("0.0125"))
        # A sheet with no part saves without the key: fingerprints hold.
        self.assertNotIn("trade_credit_rate", sr.rules_to_dict(sr.StateRules(state="OH")))

    def test_bad_sheets_stop(self):
        for bad in (sr.StateRules(state="OK", local_by=sr.LOCAL_NONE,
                                  trade_credit_rate=D("0")),
                    sr.StateRules(state="OK", local_by=sr.LOCAL_NONE,
                                  trade_credit=sr.TRADE_NONE,
                                  trade_credit_rate=D("0.0125")),
                    sr.StateRules(state="OK", trade_credit_rate=D("0.0125"))):
            self.assertTrue(sr.validate_rules(bad))

    def test_oklahoma_table_uses_it(self):
        table = u.tables()["OK"]
        self.assertEqual(table.rules.trade_credit, sr.TRADE_FULL)
        self.assertEqual(table.rules.trade_credit_rate, D("0.0125"))
        self.assertEqual(table.state_rate, D("0.045"))

    def test_store_sheet_without_the_part_alerts(self):
        table = u.tables()["OK"]
        store = dataclasses.replace(table.rules, trade_credit_rate=None)
        preset = mock.Mock(state="OK")
        alerts = zp.rule_sheet_alerts(preset, store, True)
        self.assertEqual([a.key for a in alerts], ["OK.trade_credit"])
        self.assertIn("on the 1.25% part of the rate only", alerts[0].text)
        self.assertEqual(zp.rule_sheet_alerts(preset, table.rules, True), ())
