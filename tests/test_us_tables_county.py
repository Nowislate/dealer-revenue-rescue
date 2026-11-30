"""Decision 33, county group: built-in tables for states whose local
rate follows the buyer's county (PA, NY, OH, WI, WY) and two states with no
local tax on a vehicle (MN, ID).

Every expected figure below is worked by hand from the official source
named in the comment, not from running the code.

Run from the repo root:
    python3 -m unittest discover -s tests
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dealerpaperwork import us_tables as u
from dealerpaperwork.models import DealInputs, TradeIn, Vehicle
from dealerpaperwork.presets import Preset
from dealerpaperwork.tax_engine import calculate_retail_deal

D = Decimal
DEAL_DAY = date(2026, 12, 1)
# A new car, 3,600 lb, financed, new plates, first registration here.
NEW_FINANCED = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                         msrp=D("32000"), model_year=2026, financed=True,
                         plate_transfer=False, first_registration=True)


class CountyStateCase(unittest.TestCase):
    """Shared helpers: run a deal on the state's sheet and the local rate
    the buyer's ZIP filled."""

    state = ""
    zip5 = ""

    def setUp(self):
        self.table = u.tables()[self.state]
        self.preset = Preset(rules=self.table.rules,
                             state_tax_rate=self.table.state_rate,
                             county_surtax_rates={})
        self.zip_preset = u.preset_for_zip(self.zip5, NEW_FINANCED, DEAL_DAY)

    def deal(self, price, fee="0", trade="0", rebate="0", products="0"):
        rate = self.zip_preset.local_rate
        self.assertIsNotNone(rate, self.zip_preset.problems)
        return calculate_retail_deal(DealInputs(
            selling_price=D(price), dealer_fee=D(fee),
            manufacturer_rebate=D(rebate), optional_products=D(products),
            county_surtax_rate=rate,
            trade=TradeIn(allowance=D(trade)) if D(trade) else None),
            preset=self.preset)

    def answer_every_alert(self, preset):
        answers = [u.AlertAnswer(a.key, u.CONFIRM, "Pat Lee", a.amount)
                   for a in preset.alerts]
        self.assertEqual(u.open_alerts(preset, answers), [])


class PennsylvaniaTest(CountyStateCase):
    """PA DOR: 6% state, 1% Allegheny, 2% Philadelphia, by the buyer's
    residence (PennDOT Bulletin 09-10); trade-in taken at the same time
    comes off the price (SUT-16-003)."""

    state, zip5 = "PA", "15222"  # downtown Pittsburgh, Allegheny County

    def test_zip_fills_allegheny(self):
        p = self.zip_preset
        self.assertEqual((p.state, p.county, p.local_rate), ("PA", "Allegheny", D("0.01")))
        self.assertEqual(p.problems, ())

    def test_with_trade(self):
        # (30,000 + 500 doc fee - 10,000 trade) = 20,500
        # state 20,500 x 6% = 1,230.00; Allegheny 20,500 x 1% = 205.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1435.00"))

    def test_without_trade(self):
        # 30,500 x 6% = 1,830.00; 30,500 x 1% = 305.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("2135.00"))

    def test_philadelphia_and_no_local_county(self):
        self.assertEqual(u.preset_for_zip("19103", NEW_FINANCED, DEAL_DAY).local_rate, D("0.02"))
        self.assertEqual(u.preset_for_zip("17101", NEW_FINANCED, DEAL_DAY).local_rate, D("0"))

    def test_fees(self):
        # PennDOT: title 72 + lien 36 + passenger registration 48 = 156.00
        # + Allegheny's $5 Fee for Local Use (fact sheet, August 2026) = 161.00
        self.assertEqual(self.zip_preset.fee_total, D("161.00"))
        transfer = u.preset_for_zip("15222", u.Vehicle(
            is_new=False, financed=False, plate_transfer=True), DEAL_DAY)
        # title 72 + transfer of registration 11 = 83.00 (no local use fee on a transfer)
        self.assertEqual(transfer.fee_total, D("83.00"))
        keys = [a.key for a in self.zip_preset.alerts]
        self.assertIn("PA.trade_conditions", keys)
        self.answer_every_alert(self.zip_preset)


class NewYorkTest(CountyStateCase):
    """NYS Publication 718 (eff. 3/1/2025): Albany County 8% combined, 4%
    state; the purchaser's residence sets the rate (TB-ST-590). Pub 838:
    trade-in off, documentation fee not taxed, warranties taxed."""

    state, zip5 = "NY", "12207"  # Albany

    def test_zip_fills_albany(self):
        p = self.zip_preset
        self.assertEqual((p.county, p.local_rate), ("Albany", D("0.04")))

    def test_with_trade(self):
        # 30,000 - 10,000 = 20,000 (the 500 doc fee is not taxed)
        # state 4% = 800.00; Albany local 4% = 800.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1600.00"))

    def test_without_trade(self):
        # 30,000 x 4% = 1,200.00 twice
        self.assertEqual(self.deal("30000", "500").total_tax, D("2400.00"))

    def test_service_contract_is_taxed(self):
        # (30,000 + 2,000 service contract) x 8% = 2,560.00
        self.assertEqual(self.deal("30000", products="2000").total_tax, D("2560.00"))

    def test_fees(self):
        # DMV: title 50 + plates 25 + two-year fee for 3,551-3,650 lb 59.00
        # + Albany use tax, 3,501 lb or more, $20 for two years (no MCTD) = 154.00
        self.assertEqual(self.zip_preset.fee_total, D("154.00"))
        light = u.Vehicle(is_new=True, weight_lbs=D("1650"), financed=False,
                          plate_transfer=False)
        reg = next(l for l in u.preset_for_zip("12207", light, DEAL_DAY).fees
                   if l.key == "registration")
        self.assertEqual(reg.amount, D("26.00"))
        self.answer_every_alert(self.zip_preset)

    def test_westchester_waits_for_the_rate(self):
        p = u.preset_for_zip("10701", NEW_FINANCED, DEAL_DAY)  # Yonkers
        self.assertIsNone(p.local_rate)
        self.assertTrue(any("Westchester is not in the built-in" in x for x in p.problems))
        self.assertIn("NY.westchester", [a.key for a in p.alerts])


class OhioTest(CountyStateCase):
    """Ohio Finder county table: Cuyahoga 8% combined, 5.75% state.
    OAC 5703-9-36: a new vehicle's trade-in comes off the price."""

    state, zip5 = "OH", "44113"  # Cleveland, Cuyahoga County

    def test_zip_fills_cuyahoga(self):
        self.assertEqual(self.zip_preset.local_rate, D("0.0225"))

    def test_with_trade_new_vehicle(self):
        # 30,000 + 500 - 10,000 = 20,500
        # state 20,500 x 5.75% = 1,178.75; local 20,500 x 2.25% = 461.25
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1640.00"))

    def test_without_trade(self):
        # 30,500 x 5.75% = 1,753.75; 30,500 x 2.25% = 686.25
        self.assertEqual(self.deal("30000", "500").total_tax, D("2440.00"))

    def test_used_vehicle_gets_no_trade_credit(self):
        # OAC 5703-9-36: no credit on a used vehicle. 30,500 x 5.75% = 1,753.75;
        # 30,500 x 2.25% = 686.25; the 10,000 trade does not reduce it.
        used = calculate_retail_deal(DealInputs(
            vehicle=Vehicle(year=2022, make="Sample", model="Vehicle",
                            vin="1SAMPLEVIN0000000", is_new=False),
            selling_price=D("30000"), dealer_fee=D("500"),
            county_surtax_rate=self.zip_preset.local_rate,
            trade=TradeIn(allowance=D("10000"))), preset=self.preset)
        self.assertEqual(used.total_tax, D("2440.00"))

    def test_transit_split_county_waits_for_the_rate(self):
        p = u.preset_for_zip("43035", NEW_FINANCED, DEAL_DAY)  # Lewis Center, Delaware
        self.assertIsNone(p.local_rate)
        self.assertTrue(any("Delaware is not in the built-in" in x for x in p.problems))

    def test_fees(self):
        # BMV: title 18 + lien notation 18 + passenger registration 36 = 72.00
        self.assertEqual(self.zip_preset.fee_total, D("72.00"))
        self.answer_every_alert(self.zip_preset)


class WisconsinTest(CountyStateCase):
    """WI DOR: 5% state, Dane County 0.5%. Pub 202: trade-in off; dealer
    service fees and service contracts taxed; rebate does not reduce."""

    state, zip5 = "WI", "53703"  # Madison, Dane County

    def test_with_trade(self):
        # 20,500 x 5% = 1,025.00; 20,500 x 0.5% = 102.50
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1127.50"))

    def test_without_trade(self):
        # 30,500 x 5% = 1,525.00; 30,500 x 0.5% = 152.50
        self.assertEqual(self.deal("30000", "500").total_tax, D("1677.50"))

    def test_rebate_does_not_reduce(self):
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("1677.50"))

    def test_milwaukee_waits_for_the_rate(self):
        p = u.preset_for_zip("53202", NEW_FINANCED, DEAL_DAY)
        self.assertIsNone(p.local_rate)
        self.assertIn("WI.milwaukee", [a.key for a in p.alerts])

    def test_fees(self):
        # WisDOT: title 214.50 + lien 10 + automobile 85 + two plates at 6 = 321.50
        # + Dane County wheel tax 40 = 361.50 (Madison's city wheel tax is an alert)
        self.assertEqual(self.zip_preset.fee_total, D("361.50"))
        self.answer_every_alert(self.zip_preset)


class MinnesotaTest(CountyStateCase):
    """MN DOR: 6.875% motor vehicle sales tax; no local sales tax on a
    vehicle; rebates and the trade-in come off the price."""

    state, zip5 = "MN", "55101"  # St. Paul, Ramsey County

    def test_no_local_rate(self):
        self.assertEqual((self.zip_preset.county, self.zip_preset.local_rate),
                         ("Ramsey", D("0")))

    def test_with_trade(self):
        # 30,000 - 10,000 = 20,000 x 6.875% = 1,375.00 (doc fee untaxed here)
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1375.00"))

    def test_without_trade(self):
        # 30,000 x 6.875% = 2,062.50
        self.assertEqual(self.deal("30000", "500").total_tax, D("2062.50"))

    def test_rebate_comes_off(self):
        # (30,000 - 1,000) x 6.875% = 1,993.75
        self.assertEqual(self.deal("30000", rebate="1000").total_tax, D("1993.75"))

    def test_fees(self):
        # DVS: filing 12 + technology 2.25 + title 8.25 + PSV 3.50
        # + transfer tax 10 = 36.00; lien 2; plates 15.50;
        # Minn. Stat. 168.013: $10 + 1.575% x 32,000 MSRP (504.00)
        # 36.00 + 2.00 + 15.50 + 10.00 + 504.00 = 567.50
        # + Ramsey County wheelage tax 20 (DVS list, January 1, 2026) = 587.50
        self.assertEqual(self.zip_preset.fee_total, D("587.50"))
        self.answer_every_alert(self.zip_preset)


class IdahoTest(CountyStateCase):
    """Idaho EPB00060: 6%; trade-in off; documentation fees taxed; a
    rebate used as a down payment comes off. No county tax."""

    state, zip5 = "ID", "83704"  # Boise, Ada County

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 6% = 1,230.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1230.00"))

    def test_without_trade(self):
        # 30,500 x 6% = 1,830.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1830.00"))

    def test_rebate_as_down_payment_comes_off(self):
        # (30,500 - 1,000) x 6% = 1,770.00
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("1770.00"))

    def test_fees_by_age(self):
        # ITD: title 14 + passenger 1 or 2 years old 69 = 83.00
        # + Ada title admin 7.00 + registration admin 9.50 = 99.50
        self.assertEqual(self.zip_preset.fee_total, D("99.50"))
        for year, amount in [(2020, "57.00"), (2019, "45.00")]:
            car = u.Vehicle(is_new=False, model_year=year, financed=False,
                            plate_transfer=False)
            reg = next(l for l in u.preset_for_zip("83704", car, DEAL_DAY).fees
                       if l.key == "registration")
            self.assertEqual(reg.amount, D(amount), year)
        self.answer_every_alert(self.zip_preset)


class WyomingTest(CountyStateCase):
    """WY: 4% state (W.S. 39-15-104) plus the county option rate of the
    buyer's principal residence (DOR rate chart; Form 107). Form 107: the
    trade-in and a manufacturer's rebate assigned to the dealer come off;
    documentary fees are in the sales price."""

    state, zip5 = "WY", "82001"  # Cheyenne, Laramie County, 1% in Q4 2026

    def test_zip_fills_laramie(self):
        self.assertEqual((self.zip_preset.county, self.zip_preset.local_rate),
                         ("Laramie", D("0.01")))

    def test_with_trade(self):
        # 30,000 + 500 - 10,000 = 20,500 x 4% = 820.00; x 1% = 205.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1025.00"))

    def test_without_trade(self):
        # 30,500 x 4% = 1,220.00; 30,500 x 1% = 305.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1525.00"))

    def test_rebate_comes_off(self):
        # (30,500 - 1,000) x 5% = 1,475.00
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("1475.00"))

    def test_january_2027_chart(self):
        # The 01/01/2027 chart raises Laramie to 6% total: 2% county option.
        p = u.preset_for_zip("82001", NEW_FINANCED, date(2027, 1, 4))
        self.assertEqual(p.local_rate, D("0.02"))

    def test_teton_and_resort_alert(self):
        # Jackson, Teton County: 7% total, 3% county option.
        p = u.preset_for_zip("83001", NEW_FINANCED, DEAL_DAY)
        self.assertEqual((p.county, p.local_rate), ("Teton", D("0.03")))
        self.assertIn("WY.resort_district", [a.key for a in p.alerts])

    def test_fees(self):
        # W.S. 31-3-102 title 15 + 31-3-101 state passenger car 30
        # + county fee 3% x 60% x 32,000 MSRP (576.00) = 621.00
        self.assertEqual(self.zip_preset.fee_total, D("621.00"))
        self.answer_every_alert(self.zip_preset)


class CountyFilesTest(unittest.TestCase):
    def test_every_rate_key_is_a_census_county(self):
        """A rate keyed by a name the ZIP lookup never gives would never
        be used: every key must be a county of that state."""
        counties = {}
        for entries in u._zips().values():
            for entry in entries:
                st, county = entry.split("|", 1)
                counties.setdefault(st, set()).add(county)
        for st in ("PA", "NY", "OH", "WI", "WY"):
            table = u.tables()[st]
            for edition in u._local_editions(table.local_rates_file):
                self.assertTrue(set(edition.rates_percent) <= counties[st], st)


if __name__ == "__main__":
    unittest.main()
