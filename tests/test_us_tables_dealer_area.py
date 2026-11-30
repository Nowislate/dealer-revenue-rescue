"""Decision 33, county group: states whose local rate follows the
dealership, not the buyer (NV, TN, UT). Each store names its own county at
setup (``store_area``); until then the local rate is a stop.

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
from dealerpaperwork.models import DealInputs, TradeIn
from dealerpaperwork.presets import Preset
from dealerpaperwork.tax_engine import calculate_retail_deal

D = Decimal
DEAL_DAY = date(2026, 12, 1)
NEW_FINANCED = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                         msrp=D("32000"), model_year=2026, financed=True,
                         plate_transfer=False, first_registration=True)


class DealerAreaCase(unittest.TestCase):
    state = ""
    zip5 = ""
    store_area = ""

    def setUp(self):
        if not self.state:
            self.skipTest("shared helpers only")
        self.table = u.tables()[self.state]
        self.preset = Preset(rules=self.table.rules,
                             state_tax_rate=self.table.state_rate,
                             county_surtax_rates={})
        self.zip_preset = u.preset_for_zip(self.zip5, NEW_FINANCED, DEAL_DAY,
                                           store_area=self.store_area)

    def deal(self, price, fee="0", trade="0", rebate="0"):
        rate = self.zip_preset.local_rate
        self.assertIsNotNone(rate, self.zip_preset.problems)
        return calculate_retail_deal(DealInputs(
            selling_price=D(price), dealer_fee=D(fee),
            manufacturer_rebate=D(rebate), optional_products=D("0"),
            county_surtax_rate=rate,
            trade=TradeIn(allowance=D(trade)) if D(trade) else None),
            preset=self.preset)

    def test_no_store_area_is_a_stop(self):
        p = u.preset_for_zip(self.zip5, NEW_FINANCED, DEAL_DAY)
        self.assertIsNone(p.local_rate)
        self.assertTrue(p.dealer_area)

    def answer_every_alert(self, preset):
        answers = [u.AlertAnswer(a.key, u.CONFIRM, "Pat Lee", a.amount)
                   for a in preset.alerts]
        self.assertEqual(u.open_alerts(preset, answers), [])


class NevadaTest(DealerAreaCase):
    """NV Taxation: 6.85% base; Clark County 8.375% total; the rate of the
    county where the sale occurs; trade-in off; doc fees taxed; a
    manufacturer's rebate does not reduce the tax (Automotive guide)."""

    state, zip5, store_area = "NV", "89501", "Clark"  # Reno buyer, Las Vegas store

    def test_store_county_not_buyer_county(self):
        # The buyer lives in Washoe (8.265%); the Clark store's 1.525% applies.
        self.assertEqual((self.zip_preset.local_area, self.zip_preset.local_rate),
                         ("Clark", D("0.01525")))

    def test_with_trade(self):
        # 30,000 + 500 - 10,000 = 20,500 x 6.85% = 1,404.25; x 1.525% = 312.625 -> 312.63
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1716.88"))

    def test_without_trade(self):
        # 30,500 x 6.85% = 2,089.25; 30,500 x 1.525% = 465.125 -> 465.13
        self.assertEqual(self.deal("30000", "500").total_tax, D("2554.38"))

    def test_rebate_does_not_reduce(self):
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("2554.38"))

    def test_fees(self):
        # DMV: first title 28.25 + passenger registration 33
        # + GST 4% x 35% x 32,000 MSRP (448.00) = 509.25
        self.assertEqual(self.zip_preset.fee_total, D("509.25"))
        self.answer_every_alert(self.zip_preset)


class TennesseeTest(DealerAreaCase):
    """TN Dealership Manual: 7% on the whole price; the local rate of the
    jurisdiction where the car is bought on the first $1,600; the 2.75%
    state single article tax from $1,600 to $3,200. Trade-in off; doc fees
    taxed; tax on the price before a manufacturer's rebate."""

    state, zip5, store_area = "TN", "37919", "Knox"  # Knoxville, Knox 2.25%

    def test_with_trade(self):
        # 30,000 + 500 - 10,000 = 20,500 x 7% = 1,435.00
        # single article 1,600 x 2.75% = 44.00; local 1,600 x 2.25% = 36.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1515.00"))

    def test_without_trade(self):
        # 30,500 x 7% = 2,135.00 + 44.00 + 36.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("2215.00"))

    def test_rebate_does_not_reduce(self):
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("2215.00"))

    def test_manual_example_two(self):
        # Manual Example 2, Jackson (Madison County, 2.75%): $20,000 less a
        # $10,000 trade plus $450 document fees (accessories and labor left
        # out here): 10,450 x 7% = 731.50 + 44.00 + 1,600 x 2.75% = 44.00
        p = u.preset_for_zip("38301", NEW_FINANCED, DEAL_DAY, store_area="Madison")
        self.assertEqual(p.local_rate, D("0.0275"))
        r = calculate_retail_deal(DealInputs(
            selling_price=D("20000"), dealer_fee=D("450"), manufacturer_rebate=D("0"),
            optional_products=D("0"), county_surtax_rate=p.local_rate,
            trade=TradeIn(allowance=D("10000"))), preset=self.preset)
        self.assertEqual(r.total_tax, D("819.50"))

    def test_hamblen_store_types_its_local_tax(self):
        # Hamblen's local tax covers only the first $300: no built-in rate.
        p = u.preset_for_zip("37813", NEW_FINANCED, DEAL_DAY, store_area="Hamblen")
        self.assertIsNone(p.local_rate)

    def test_fees(self):
        # TN DOR: title 11 + regular car plate 26.50 = 37.50
        self.assertEqual(self.zip_preset.fee_total, D("37.50"))
        self.answer_every_alert(self.zip_preset)


class UtahTest(DealerAreaCase):
    """UT Publication 5 (Rev. 7/26): the rate of the dealer's location;
    taxable price "after subtracting any trade-in or rebate credit";
    document fees, service plans and extended warranties taxed. State
    rate 4.85% (Utah Code 59-12-103: 4.70% + 0.15%). Salt Lake City:
    combined 8.45%, Resort Exempt 7.45% (Oct 1, 2026 chart); vehicles are
    exempt from the resort tax, so the local share is 7.45 - 4.85 = 2.60%."""

    state, zip5, store_area = "UT", "84601", "Salt Lake City"  # Provo buyer

    def test_store_location_not_buyer_location(self):
        self.assertEqual((self.zip_preset.local_area, self.zip_preset.local_rate),
                         ("Salt Lake City", D("0.026")))

    def test_with_trade(self):
        # 30,000 + 500 - 10,000 = 20,500 x 4.85% = 994.25; x 2.60% = 533.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1527.25"))

    def test_without_trade(self):
        # 30,500 x 4.85% = 1,479.25; 30,500 x 2.60% = 793.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("2272.25"))

    def test_rebate_reduces_the_price(self):
        # 30,500 - 1,000 = 29,500 x 4.85% = 1,430.75; x 2.60% = 767.00
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("2197.75"))

    def test_non_resort_store(self):
        # Provo: combined 7.45%, no Resort Exempt rate: 7.45 - 4.85 = 2.60%.
        # St George: combined 6.75% -> 1.90%.
        p = u.preset_for_zip("84601", NEW_FINANCED, DEAL_DAY, store_area="St George")
        self.assertEqual(p.local_rate, D("0.019"))

    def test_fees_new(self):
        # Title 6.00 + registration 44.00 + uniform fee (2026 model, 2024-2026
        # band) 150.00 + driver education 2.50 + uninsured motorist 1.00
        self.assertEqual(self.zip_preset.fee_total, D("203.50"))
        self.answer_every_alert(self.zip_preset)

    def test_fees_used(self):
        # A 2019 model is in the 2018-2020 band: uniform fee 80.00
        used = u.Vehicle(is_new=False, body=u.BODY_AUTO, weight_lbs=D("3600"),
                         msrp=D("32000"), model_year=2019, financed=True,
                         plate_transfer=False, first_registration=True)
        p = u.preset_for_zip(self.zip5, used, DEAL_DAY, store_area=self.store_area)
        self.assertEqual(p.fee_total, D("133.50"))


if __name__ == "__main__":
    unittest.main()
