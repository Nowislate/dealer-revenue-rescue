"""Decision 33, east group: built-in tables for CT, DC, DE, GA, KY, MA, ME,
NC, NJ, RI, SC, VA, VT and WV.

Every expected figure is worked by hand in the comment beside it, from the
official source the state's table cites (rate, trade rule, fee page),
never from running the code. Run from the repo root:
    python3 -m unittest discover -s tests
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dealerpaperwork import us_tables as u
from dealerpaperwork.models import DealInputs, TradeIn, Vehicle as DealVehicle
from dealerpaperwork.presets import Preset
from dealerpaperwork.tax_engine import TaxInputError, calculate_retail_deal

D = Decimal
DEAL_DAY = date(2026, 12, 1)
EAST = ("CT", "DC", "DE", "GA", "KY", "MA", "ME", "NC", "NJ", "RI", "SC",
        "VA", "VT", "WV")
# A new 2026 car of 3,600 lb, financed, on a new plate.
NEW_CAR = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                    model_year=2026, financed=True, plate_transfer=False,
                    first_registration=True)


class EastStateCase(unittest.TestCase):
    STATE = ""
    ZIP = ""

    def setUp(self):
        self.table = u.tables()[self.STATE]
        self.preset = Preset(rules=self.table.rules,
                             state_tax_rate=self.table.state_rate,
                             county_surtax_rates={})

    def tax(self, price, fee="0", trade="0", rebate="0", products="0",
            is_new=True, tax_class="", state_value=None):
        inputs = DealInputs(
            vehicle=DealVehicle(is_new=is_new, tax_class=tax_class,
                                state_value=None if state_value is None else D(state_value)),
            selling_price=D(price), dealer_fee=D(fee),
            manufacturer_rebate=D(rebate), optional_products=D(products),
            trade=TradeIn(allowance=D(trade)) if D(trade) else None)
        return calculate_retail_deal(inputs, preset=self.preset).total_tax

    def preset_for(self, car=NEW_CAR):
        return u.preset_for_zip(self.ZIP, car, DEAL_DAY)

    def assert_fees(self, total):
        p = self.preset_for()
        self.assertEqual(p.state, self.STATE)
        self.assertEqual(p.problems, (), p.problems)
        self.assertEqual(p.fee_total, D(total))
        # Every alert is answerable: the certifier confirms each one.
        answers = [u.AlertAnswer(a.key, u.CONFIRM, "Pat Lee", a.amount) for a in p.alerts]
        self.assertEqual(u.open_alerts(p, answers), [])
        return p


class EastGroupTest(unittest.TestCase):
    def test_all_fourteen_load_with_sources_and_no_lease(self):
        tables = u.tables()
        for st in EAST:
            t = tables[st]
            self.assertEqual(t.local_rates, u.LOCAL_RATES_NONE, st)
            self.assertFalse(t.lease_built, st)
            self.assertLessEqual(t.good_from, DEAL_DAY, st)
            self.assertGreaterEqual(t.good_through, DEAL_DAY, st)
            for source in t.sources.values():
                self.assertTrue(source.url.startswith("https://"), st)
                self.assertEqual(source.checked, date(2026, 11, 30), st)

    def test_lease_is_a_stop_in_every_east_state(self):
        zips = {"CT": "06103", "DC": "20001", "DE": "19901", "GA": "30303",
                "KY": "40202", "MA": "02108", "ME": "04330", "NC": "27601",
                "NJ": "08608", "RI": "02903", "SC": "29201", "VA": "23219",
                "VT": "05602", "WV": "25301"}
        car = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                        model_year=2026, financed=False, plate_transfer=False,
                        lease=True)
        for st, zip5 in zips.items():
            p = u.preset_for_zip(zip5, car, DEAL_DAY)
            self.assertEqual(p.state, st)
            self.assertTrue(any("lease tax is not built in" in x for x in p.problems), st)


class ConnecticutTest(EastStateCase):
    STATE, ZIP = "CT", "06103"

    def test_with_trade(self):
        # (30,000 + 500 doc fee - 10,000 trade) x 6.35% = 1,301.75
        self.assertEqual(self.tax("30000", "500", "10000"), D("1301.75"))

    def test_without_trade(self):
        # 30,500 x 6.35% = 1,936.75
        self.assertEqual(self.tax("30000", "500"), D("1936.75"))

    def test_over_50000_takes_775_on_the_whole_price(self):
        # Price over $50,000 before trade: (60,000 + 500 - 10,000) x 7.75% = 3,913.75
        self.assertEqual(self.tax("60000", "500", "10000"), D("3913.75"))

    def test_rebate_is_taxed(self):
        # "Manufacture Rebate is taxable in CT": 30,500 x 6.35% = 1,936.75
        self.assertEqual(self.tax("30000", "500", rebate="1000"), D("1936.75"))

    def test_fees(self):
        # DMV fee page, passenger regular, new car with a certificate of
        # origin: title 25 + lien 10 + registration 120 + plate 5 + admin 10
        # + Clean Air 15 + Passport to the Parks 24 + greenhouse gas 15
        # + emissions exemption 40 = 264.00
        p = self.assert_fees("264.00")
        self.assertIn("CT.trade_dealer_only", [a.key for a in p.alerts])


class DistrictOfColumbiaTest(EastStateCase):
    STATE, ZIP = "DC", "20001"
    CLASS = "3,500 to 4,999 lb, 21 to 25 MPG"

    def test_fair_market_value_with_trade_gives_no_credit(self):
        # FMV 32,000 x 6.0% (3,500-4,999 lb, 21-25 MPG); the trade and the
        # price do not change it: 1,920.00
        self.assertEqual(self.tax("30000", "500", "10000", tax_class=self.CLASS,
                                  state_value="32000"), D("1920.00"))

    def test_fair_market_value_without_trade(self):
        self.assertEqual(self.tax("30000", "500", tax_class=self.CLASS,
                                  state_value="32000"), D("1920.00"))

    def test_value_is_required(self):
        with self.assertRaises(TaxInputError):
            self.tax("30000", tax_class=self.CLASS)

    def test_blank_class_uses_the_highest_rate(self):
        # 32,000 x 11% = 3,520.00, and the pick-a-class alert is on the deal
        self.assertEqual(self.tax("30000", state_value="32000"), D("3520.00"))

    def test_fees(self):
        # Title 30 + lien 20 + Class II passenger (3,500-4,999 lb) 175 = 225.00
        p = self.assert_fees("225.00")
        self.assertIn("DC.pick_class", [a.key for a in p.alerts])


class DelawareTest(EastStateCase):
    STATE, ZIP = "DE", "19901"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 5.25% = 1,076.25
        self.assertEqual(self.tax("30000", "500", "10000"), D("1076.25"))

    def test_without_trade(self):
        # 30,500 x 5.25% = 1,601.25
        self.assertEqual(self.tax("30000", "500"), D("1601.25"))

    def test_dmv_example(self):
        # DMV fee page: $10,000 -> $525.00
        self.assertEqual(self.tax("10000"), D("525.00"))

    def test_fees(self):
        # Title without lien 35 + (title with lien 55 - 35 = 20) + registration 40 = 95.00
        self.assert_fees("95.00")


class GeorgiaTest(EastStateCase):
    STATE, ZIP = "GA", "30303"

    def test_new_with_trade_and_rebate(self):
        # New: (30,000 + 500 doc fee - 10,000 trade - 1,000 rebate) x 7% = 1,365.00
        self.assertEqual(self.tax("30000", "500", "10000", rebate="1000"), D("1365.00"))

    def test_new_without_trade(self):
        # 30,500 x 7% = 2,135.00
        self.assertEqual(self.tax("30000", "500"), D("2135.00"))

    def test_used_is_taxed_on_the_manual_value(self):
        # Used: manual value 25,000 + 500 doc fee - 5,000 trade = 20,500 x 7%
        # = 1,435.00 (the doc fee on a used deal is an alert, used_manual_value)
        self.assertEqual(self.tax("27000", "500", "5000", is_new=False,
                                  state_value="25000"), D("1435.00"))

    def test_fees(self):
        # Title 18 + registration 20 = 38.00
        self.assert_fees("38.00")


class KentuckyTest(EastStateCase):
    STATE, ZIP = "KY", "40202"

    def test_guide_example(self):
        # DOR guide, Example 2: $20,000 new vehicle, $5,000 trade, tax $900
        self.assertEqual(self.tax("20000", "0", "5000"), D("900.00"))

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 6% = 1,230.00
        self.assertEqual(self.tax("30000", "500", "10000"), D("1230.00"))

    def test_without_trade(self):
        # 30,500 x 6% = 1,830.00
        self.assertEqual(self.tax("30000", "500"), D("1830.00"))

    def test_fees(self):
        # Title 9 + lien 22 + plate 21 = 52.00
        self.assert_fees("52.00")


class MassachusettsTest(EastStateCase):
    STATE, ZIP = "MA", "02108"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 6.25% = 1,281.25
        self.assertEqual(self.tax("30000", "500", "10000"), D("1281.25"))

    def test_without_trade(self):
        # 30,500 x 6.25% = 1,906.25
        self.assertEqual(self.tax("30000", "500"), D("1906.25"))

    def test_fees(self):
        # Title 75 + passenger registration 60 = 135.00
        self.assert_fees("135.00")


class MaineTest(EastStateCase):
    STATE, ZIP = "ME", "04330"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 5.5% = 1,127.50
        self.assertEqual(self.tax("30000", "500", "10000"), D("1127.50"))

    def test_without_trade(self):
        # 30,500 x 5.5% = 1,677.50
        self.assertEqual(self.tax("30000", "500"), D("1677.50"))

    def test_fees(self):
        # Title 33 (model under 25 years old) + PC registration 35 = 68.00
        self.assert_fees("68.00")


class NorthCarolinaTest(EastStateCase):
    STATE, ZIP = "NC", "27601"

    def test_with_trade(self):
        # (30,000 + 500 doc fee - 10,000) x 3% = 615.00
        self.assertEqual(self.tax("30000", "500", "10000"), D("615.00"))

    def test_without_trade(self):
        # 30,500 x 3% = 915.00
        self.assertEqual(self.tax("30000", "500"), D("915.00"))

    def test_service_contract_is_not_taxed(self):
        # 30,500 x 3% = 915.00; the 2,000 service contract stays out
        self.assertEqual(self.tax("30000", "500", products="2000"), D("915.00"))

    def test_fees(self):
        # Title 66.75 + private passenger 46.25 = 113.00
        self.assert_fees("113.00")


class NewJerseyTest(EastStateCase):
    STATE, ZIP = "NJ", "08608"

    def test_with_trade(self):
        # (30,000 + 500 doc fee + 2,000 extended warranty - 10,000 trade)
        # x 6.625% = 1,490.625 -> 1,490.63; the 1,000 rebate is still taxed
        self.assertEqual(self.tax("30000", "500", "10000", rebate="1000",
                                  products="2000"), D("1490.63"))

    def test_without_trade(self):
        # 32,500 x 6.625% = 2,153.125 -> 2,153.13
        self.assertEqual(self.tax("30000", "500", products="2000"), D("2153.13"))

    def test_fees(self):
        # Title with lien 85 (60 + 25) + class 8 over 3,500 lb within 2 years 84 = 169.00
        p = self.assert_fees("169.00")
        self.assertIn("NJ.lfis", [a.key for a in p.alerts])

    def test_used_registration(self):
        # A used 3,600 lb car: title 60 + class 8 older than 2 years 71.50 = 131.50
        car = u.Vehicle(is_new=False, body=u.BODY_AUTO, weight_lbs=D("3600"),
                        model_year=2020, financed=False, plate_transfer=False)
        self.assertEqual(self.preset_for(car).fee_total, D("131.50"))


class RhodeIslandTest(EastStateCase):
    STATE, ZIP = "RI", "02903"

    def test_with_trade_and_rebate(self):
        # Manufacturer rebates are not in the sales price:
        # (30,000 + 500 - 10,000 - 1,000) x 7% = 1,365.00
        self.assertEqual(self.tax("30000", "500", "10000", rebate="1000"), D("1365.00"))

    def test_without_trade(self):
        # 30,500 x 7% = 2,135.00
        self.assertEqual(self.tax("30000", "500"), D("2135.00"))

    def test_fees(self):
        # Title 53.50 + lien statement 53.50 + automobile up to 4,000 lb 30
        # + DOT surcharge 20 + technology surcharge 3.50 = 160.50
        self.assert_fees("160.50")


class SouthCarolinaTest(EastStateCase):
    STATE, ZIP = "SC", "29201"

    def test_with_trade_hits_the_500_cap(self):
        # (30,000 + 500 - 10,000) x 5% = 1,025.00, capped at 500.00
        self.assertEqual(self.tax("30000", "500", "10000"), D("500.00"))

    def test_without_trade_under_the_cap(self):
        # (8,000 - 2,000 trade) x 5% = 300.00; with no trade 8,000 x 5% = 400.00
        self.assertEqual(self.tax("8000", "0", "2000"), D("300.00"))
        self.assertEqual(self.tax("8000"), D("400.00"))

    def test_fees(self):
        # Title 15 + passenger registration 40 = 55.00
        self.assert_fees("55.00")


class VirginiaTest(EastStateCase):
    STATE, ZIP = "VA", "23219"

    def test_dmv_example_trade_gives_no_credit(self):
        # DMV: $40,000 car with a $5,000 trade is taxed on $40,000: 1,660.00
        self.assertEqual(self.tax("40000", "0", "5000"), D("1660.00"))

    def test_without_trade_rebate_comes_off(self):
        # (30,000 + 500 processing fee - 1,000 rebate) x 4.15% = 1,224.25
        self.assertEqual(self.tax("30000", "500", rebate="1000"), D("1224.25"))

    def test_minimum_75(self):
        # 1,000 x 4.15% = 41.50, raised to the $75 minimum
        self.assertEqual(self.tax("1000"), D("75.00"))

    def test_fees(self):
        # Original title 15 + passenger 4,000 lb or less 30.75 = 45.75
        self.assert_fees("45.75")


class VermontTest(EastStateCase):
    STATE, ZIP = "VT", "05602"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 6% = 1,230.00
        self.assertEqual(self.tax("30000", "500", "10000"), D("1230.00"))

    def test_without_trade(self):
        # 30,500 x 6% = 1,830.00
        self.assertEqual(self.tax("30000", "500"), D("1830.00"))

    def test_fees(self):
        # Title 42 + security interest 14 + one-year gas car 91 + new
        # vehicle warranty fee 8 = 155.00
        self.assert_fees("155.00")


class WestVirginiaTest(EastStateCase):
    STATE, ZIP = "WV", "25301"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 6% = 1,230.00
        self.assertEqual(self.tax("30000", "500", "10000"), D("1230.00"))

    def test_without_trade(self):
        # 30,500 x 6% = 1,830.00
        self.assertEqual(self.tax("30000", "500"), D("1830.00"))

    def test_net_under_500_is_a_flat_30(self):
        # 8,000 - 9,000 trade: net under $500, flat $30.00
        self.assertEqual(self.tax("8000", "0", "9000"), D("30.00"))

    def test_fees(self):
        # Title 15 + lien 10 + regular registration 51.50 = 76.50
        self.assert_fees("76.50")


if __name__ == "__main__":
    unittest.main()
