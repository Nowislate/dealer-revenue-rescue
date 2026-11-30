"""Decision 33, place group: states whose city and county rates follow
the dealership, not the buyer (AL, AZ, IL). Each store names its own area
at setup (``store_area``); the buyer's ZIP still presets the fees.

Every expected figure is worked by hand from the state's own source in
the comment above it, never from running the code.

Run from the repo root:
    python3 -m unittest discover -s tests
"""

import json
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
TABLES = Path(__file__).resolve().parents[1] / "src" / "dealerpaperwork" / "tables"


def car(**kw):
    base = dict(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"), financed=True,
                plate_transfer=False, first_registration=True, price=D("30000"),
                msrp=D("31000"), model_year=2026)
    base.update(kw)
    return u.Vehicle(**base)


class DealerPlaceCase(unittest.TestCase):
    """Shared steps for a place-rate state taxed at the dealership."""

    STATE = ""
    DAY = date(2026, 12, 1)
    BUYER_ZIP = ""
    STORE = ""

    def setUp(self):
        if not self.STATE:
            self.skipTest("shared helpers only")
        self.table = u.tables()[self.STATE]

    def preset(self, store=None, zip5=None, day=None, **kw):
        return u.preset_for_zip(zip5 or self.BUYER_ZIP, car(**kw), day or self.DAY,
                                store_area=self.STORE if store is None else store)

    def rate(self, store=None):
        p = self.preset(store)
        self.assertEqual(p.problems, ())
        return p.local_rate

    def deal(self, local_rate, price, fee="0", trade="0", *, accessories="0",
             products="0", rebate="0", is_new=True):
        preset = Preset(rules=self.table.rules, state_tax_rate=self.table.state_rate,
                        county_surtax_rates={})
        return calculate_retail_deal(DealInputs(
            vehicle=Vehicle(is_new=is_new),
            selling_price=D(price), dealer_fee=D(fee), accessories=D(accessories),
            optional_products=D(products), manufacturer_rebate=D(rebate),
            county_surtax_rate=local_rate,
            trade=TradeIn(allowance=D(trade)) if D(trade) else None), preset=preset)

    def test_dealer_mode_files(self):
        self.assertEqual(self.table.rules.local_by, "dealer")
        self.assertEqual(self.table.local_rates, u.LOCAL_RATES_PLACE)
        zips = json.loads((TABLES / self.table.zip_areas_file).read_text(encoding="utf-8"))
        self.assertEqual(zips["zips"], {})
        self.assertIn("dealership", zips["source"])

    def test_no_store_area_is_a_stop(self):
        p = self.preset(store="")
        self.assertTrue(p.dealer_area)
        self.assertIsNone(p.local_rate)
        self.assertTrue(any("dealership's local rate" in x for x in p.problems))

    def test_every_alert_can_be_answered(self):
        p = self.preset()
        answers = [u.AlertAnswer(a.key, u.CONFIRM, "Pat Lee", a.amount) for a in p.alerts]
        self.assertEqual(u.open_alerts(p, answers), [])


class AlabamaTest(DealerPlaceCase):
    """ALDOR dealer guide: 2% state on a vehicle; the city and county tax
    where the dealership is located; trade on the net difference; doc fees
    and dealer-installed accessories taxed; rebates taxed; warranties and
    GAP not taxed. Rates: ALDOR taxrates_current.csv, November 2026."""

    STATE = "AL"
    DAY = date(2026, 11, 30)
    BUYER_ZIP = "36104"  # a Montgomery buyer
    STORE = "Prattville, Autauga County (9365/7001)"

    def test_store_area_not_buyer_area(self):
        # Prattville AUTO 0.5 + Autauga County AUTO 0.6 = 1.1% (the guide's
        # example: a Montgomery resident buying in Prattville pays Prattville
        # and Autauga County tax, never Montgomery's).
        p = self.preset()
        self.assertEqual((p.local_area, p.local_rate), (self.STORE, D("0.011")))

    def test_with_trade_and_rebate(self):
        # 30,000 + 500 doc + 1,000 accessories - 10,000 trade = 21,500; the
        # 2,000 warranty and the 1,000 rebate stay out / do not reduce.
        # state 21,500 x 2% = 430.00; local 21,500 x 1.1% = 236.50
        r = self.deal(self.rate(), "30000", "500", "10000", accessories="1000",
                      products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("666.50"))

    def test_without_trade(self):
        # 31,500 x 2% = 630.00; x 1.1% = 346.50
        r = self.deal(self.rate(), "30000", "500", accessories="1000", products="2000")
        self.assertEqual(r.total_tax, D("976.50"))

    def test_huntsville_store(self):
        # Huntsville AUTO 1.75 + Madison County county-wide (7745) 0.25 = 2%
        store = "Huntsville, Madison County (9145/7745)"
        r = self.deal(self.rate(store), "30000", "500", accessories="1000")
        # 31,500 x 2% = 630.00 state + 630.00 local
        self.assertEqual(r.total_tax, D("1260.00"))

    def test_city_split_across_counties(self):
        # Prattville's Elmore County part: 0.5 + Elmore County CL Prattville 0.5
        self.assertEqual(self.rate("Prattville, Elmore County (9365/7726)"), D("0.01"))

    def test_mobile_store_types_its_rate(self):
        # Mobile's rows name two Mobile County localities (7049 and 7749);
        # the file does not say whether they stack, so no built-in rate.
        p = self.preset(store="Mobile, Mobile County (9149/7049)")
        self.assertIsNone(p.local_rate)

    def test_fees(self):
        # ALDOR: title 15 + passenger registration 23 + issuance 1.25 = 39.25
        self.assertEqual(self.preset().fee_total, D("39.25"))

    def test_truck_and_transfer_fees(self):
        # Truck 8,001-10,000 lb declared gross: 15 + 35 + 1.25 = 51.25
        self.assertEqual(self.preset(body=u.BODY_TRUCK, weight_lbs=D("9000")).fee_total,
                         D("51.25"))
        # Plate transfer: title 15 + state transfer fee 1.25 = 16.25
        self.assertEqual(self.preset(plate_transfer=True).fee_total, D("16.25"))

    def test_december_waits_for_the_next_file(self):
        p = self.preset(day=date(2026, 12, 1))
        self.assertTrue(any("good through 2026-11-30" in x for x in p.problems))

    def test_lease_is_a_stop(self):
        self.assertTrue(any("lease" in x for x in self.preset(lease=True).problems))


class ArizonaTest(DealerPlaceCase):
    """ADOR: 5.6% state TPT; county excise and city tax of the seller's
    business location (A.R.S. 42-5040, Model City Tax Code 460(f)); trade
    off up to the sale (TPR 96-1); a separately stated doc fee untaxed
    (TPR 97-2). Rates: ADOR CSV November 2026, county 017 less 5.6% plus
    the city's 017."""

    STATE = "AZ"
    BUYER_ZIP = "85281"  # a Tempe buyer
    STORE = "Tucson, Pima County (TU/PMA)"

    def test_store_area_not_buyer_area(self):
        # Pima 6.1 - 5.6 = 0.5, plus Tucson 2.6 = 3.1%
        p = self.preset()
        self.assertEqual((p.local_area, p.local_rate), (self.STORE, D("0.031")))

    def test_with_trade_and_rebate(self):
        # 30,000 + 1,000 accessories - 10,000 trade = 21,000; the 500 doc
        # fee and 2,000 warranty stay out; the rebate does not reduce.
        # state 21,000 x 5.6% = 1,176.00; local 21,000 x 3.1% = 651.00
        r = self.deal(self.rate(), "30000", "500", "10000", accessories="1000",
                      products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("1827.00"))

    def test_without_trade(self):
        # 31,000 x 5.6% = 1,736.00; x 3.1% = 961.00
        r = self.deal(self.rate(), "30000", "500", accessories="1000")
        self.assertEqual(r.total_tax, D("2697.00"))

    def test_store_outside_city_limits(self):
        # Maricopa 6.3 - 5.6 = 0.7%: 31,000 x 0.7% = 217.00 + 1,736.00
        store = "Maricopa County, outside city limits (MAR)"
        r = self.deal(self.rate(store), "30000", accessories="1000")
        self.assertEqual(r.total_tax, D("1953.00"))

    def test_winslow_carries_the_sunset_rate(self):
        # Winslow 2.00 (ADOR applies 2% from July 1, 2026) + Navajo 6.43 - 5.6
        p = self.preset(store="Winslow, Navajo County (WS/NAV)", day=date(2026, 11, 30))
        self.assertEqual(p.local_rate, D("0.0283"))

    def test_tiered_city_types_its_rate(self):
        # Phoenix: 2.8%, but 2% on the portion of one item over $14,338.
        p = self.preset(store="Phoenix, Maricopa County (PX/MAR)")
        self.assertIsNone(p.local_rate)

    def test_fees_new(self):
        # title 4 + registration 8 + air quality 1.50
        # + first-year VLT 31,000 MSRP x 60% x 2.80/100 = 520.80 -> 534.30
        self.assertEqual(self.preset().fee_total, D("534.30"))

    def test_fees_used(self):
        # A used car's VLT is not built in: 4 + 8 + 1.50
        self.assertEqual(self.preset(is_new=False).fee_total, D("13.50"))

    def test_january_waits_for_a_newer_table(self):
        p = self.preset(day=date(2027, 1, 2))
        self.assertTrue(any("good through 2026-12-31" in x for x in p.problems))


class IllinoisTest(DealerPlaceCase):
    """IDOR: 6.25% state on a titled vehicle; the RTA or Metro-East tax of
    the dealer's sales location (ST-9); city and county sales taxes do not
    apply; full trade credit with no cap since 2022; doc fees, accessories
    and reimbursed rebates taxed; a separately stated warranty untaxed.
    Rates: IDOR rate files effective 08/01/2026 and 01/01/2027."""

    STATE = "IL"
    DAY = date(2026, 12, 1)
    BUYER_ZIP = "60540"  # a Naperville (DuPage County) buyer
    STORE = "Cook County"

    def test_store_area_not_buyer_area(self):
        # Cook auto low rate 7.50 - 6.25 state = 1.25%; the buyer's DuPage
        # County (1%) does not pick it.
        p = self.preset()
        self.assertEqual((p.local_area, p.local_rate), (self.STORE, D("0.0125")))

    def test_with_trade_and_rebate(self):
        # 30,000 + 500 doc + 1,000 accessories - 10,000 trade = 21,500; the
        # 2,000 warranty stays out, the 1,000 rebate does not reduce.
        # state 21,500 x 6.25% = 1,343.75; local 21,500 x 1.25% = 268.75
        r = self.deal(self.rate(), "30000", "500", "10000", accessories="1000",
                      products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("1612.50"))

    def test_without_trade(self):
        # 31,500 x 6.25% = 1,968.75; x 1.25% = 393.75
        r = self.deal(self.rate(), "30000", "500", accessories="1000", products="2000")
        self.assertEqual(r.total_tax, D("2362.50"))

    def test_collar_and_downstate_stores(self):
        # DuPage auto low rate 7.25 - 6.25 = 1%: 31,500 x 1% = 315.00
        r = self.deal(self.rate("DuPage County"), "30000", "500", accessories="1000")
        self.assertEqual(r.total_tax, D("2283.75"))
        # Champaign County: 6.25% only, 1,968.75
        r = self.deal(self.rate("Champaign County"), "30000", "500", accessories="1000")
        self.assertEqual(r.total_tax, D("1968.75"))

    def test_metro_east_store(self):
        # Madison County MED rows: auto rate 6.50 - 6.25 = 0.25%
        self.assertEqual(self.rate("Madison County, Metro East district"), D("0.0025"))
        self.assertEqual(self.rate("Madison County, outside the Metro East district"),
                         D("0"))

    def test_fees(self):
        # 625 ILCS 5/3-821 title 165 + SOS passenger registration 151 = 316.00
        self.assertEqual(self.preset().fee_total, D("316.00"))

    def test_truck_and_transfer_fees(self):
        # C-truck 8,001-10,000 lb: 165 + 218 = 383.00
        self.assertEqual(self.preset(body=u.BODY_TRUCK, weight_lbs=D("9000")).fee_total,
                         D("383.00"))
        # B-truck 8,000 lb or less pays the passenger fee: 165 + 151 = 316.00
        self.assertEqual(self.preset(body=u.BODY_TRUCK, weight_lbs=D("6000")).fee_total,
                         D("316.00"))
        # Plate transfer: title 165 + transfer of registration 25 = 190.00
        self.assertEqual(self.preset(plate_transfer=True).fee_total, D("190.00"))

    def test_january_2027_file(self):
        p = self.preset(day=date(2027, 1, 15))
        self.assertEqual((p.problems, p.local_rate), ((), D("0.0125")))

    def test_july_2027_waits_for_the_next_file(self):
        p = self.preset(day=date(2027, 7, 1))
        self.assertTrue(any("good through 2027-06-30" in x for x in p.problems))

    def test_lease_is_a_stop(self):
        self.assertTrue(any("lease" in x for x in self.preset(lease=True).problems))


if __name__ == "__main__":
    unittest.main()
