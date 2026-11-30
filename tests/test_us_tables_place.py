"""Decision 33, place group: built-in tables for the states whose local
tax is set by city or district (AL, AR, AZ, CA, CO, IL, KS, LA, MO, NE,
WA). Every expected figure is worked by hand from the state's own source
in the comment above it, never from running the code.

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
DEAL_DAY = date(2026, 12, 1)


def car(**kw):
    base = dict(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"), financed=True,
                plate_transfer=False, first_registration=True, price=D("30000"),
                msrp=D("31000"), model_year=2026)
    base.update(kw)
    return u.Vehicle(**base)


class PlaceStateCase(unittest.TestCase):
    """Shared steps: the ZIP preset gives the local rate, and the deal runs
    through the retail engine on the state's built-in rule sheet."""

    STATE = ""

    def setUp(self):
        self.table = u.tables()[self.STATE]

    def preset(self, zip5, area="", store_area="", **kw):
        day = kw.pop("day", DEAL_DAY)
        return u.preset_for_zip(zip5, car(**kw), day, area=area, store_area=store_area)

    def assert_dealer_area(self, zip5, store_area, rate):
        """A dealer-location state: the store's own area sets the rate,
        the buyer's ZIP picks nothing, and no store area is a stop."""
        p = self.preset(zip5, store_area=store_area)
        self.assertTrue(p.dealer_area)
        self.assertEqual((p.local_area, p.local_rate, p.area_choices), (store_area, rate, ()))
        self.assertFalse(any("local" in x.lower() for x in p.problems), p.problems)
        self.assertTrue(any("dealership's local rate" in x
                            for x in self.preset(zip5).problems))
        return p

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

    def assert_place_files(self):
        self.assertEqual(self.table.local_rates, u.LOCAL_RATES_PLACE)
        self.assertTrue(u._zip_areas(self.table.zip_areas_file) is not None)
        for edition in u._local_editions(self.table.local_rates_file):
            self.assertTrue(edition.source.strip())
            self.assertTrue(all(D("0") <= r < D("10") for r in edition.rates_percent.values()))


class ArkansasTest(PlaceStateCase):
    """DFA: 6.5% state on a new car; used cars $4,000-$9,999 at 3.5%, under
    $4,000 none; city and county tax of the buyer's residence on the first
    $2,500 only (rule GR-91)."""

    STATE = "AR"

    def test_files(self):
        self.assert_place_files()

    def little_rock(self):
        p = self.preset("72201", area="Little Rock, Pulaski County")
        self.assertEqual(p.problems, ())
        # DFA Oct-Dec 2026 table: Little Rock 1.125% + Pulaski 1.000% = 2.125%.
        self.assertEqual(p.local_rate, D("0.02125"))
        return p.local_rate

    def test_new_with_trade(self):
        # Base 30,000 + 129 doc fee - 10,000 trade = 20,129.
        # State 20,129 x 6.5% = 1,308.385 -> 1,308.39.
        # Local on the first 2,500 only: 2,500 x 2.125% = 53.125 -> 53.13.
        # Total 1,361.52.
        r = self.deal(self.little_rock(), "30000", "129", "10000")
        self.assertEqual(r.total_tax, D("1361.52"))

    def test_new_without_trade(self):
        # (30,000 + 129) x 6.5% = 1,958.385 -> 1,958.39; local 53.13; 2,011.52.
        self.assertEqual(self.deal(self.little_rock(), "30000", "129").total_tax,
                         D("2011.52"))

    def test_used_bracket(self):
        # Used at 8,000: 3.5% on the whole price = 280.00; local 53.13; 333.13.
        r = self.deal(self.little_rock(), "8000", is_new=False)
        self.assertEqual(r.total_tax, D("333.13"))

    def test_zip_fee_preset(self):
        # Title 10.00 + lien 0.50 + registration 3,001-4,500 lb 25.00
        # + decal 2.50 + postage 0.50 = 38.50.
        p = self.preset("72201")
        self.assertEqual(p.fee_total, D("38.50"))
        self.assertEqual(set(p.area_choices),
                         {"Little Rock, Pulaski County", "Pulaski County, outside city limits"})
        self.assertTrue(any("Pick the local tax area" in x for x in p.problems))
        self.assertIn("AR.buyer_pays_at_revenue_office", [a.key for a in p.alerts])

    def test_lease_is_a_stop(self):
        p = self.preset("72201", area="Little Rock, Pulaski County", lease=True)
        self.assertTrue(any("lease tax is not built in" in x for x in p.problems))


class NebraskaTest(PlaceStateCase):
    """Neb. Rev. Stat. 77-2701.02: 5.5% state; city tax of the registration
    address (77-2703.01(11)); GAP, service agreements and the documentary
    fee are in the price (Form 6, treasurer guide); a rebate assigned to
    the dealer comes off."""

    STATE = "NE"

    def test_files(self):
        self.assert_place_files()

    def omaha(self):
        p = self.preset("68102")
        # DOR July 2026 rate list: Omaha 1.5%. ZIP 68102 sits in Omaha only.
        self.assertEqual((p.local_area, p.local_rate, p.problems), ("Omaha", D("0.015"), ()))
        return p.local_rate

    def test_with_trade_and_rebate(self):
        # 30,000 + 299 doc fee + 2,000 GAP - 10,000 trade - 1,000 assigned rebate
        # = 21,299. State 5.5% = 1,171.445 -> 1,171.45; Omaha 1.5% = 319.485
        # -> 319.49. Total 1,490.94.
        r = self.deal(self.omaha(), "30000", "299", "10000", products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("1490.94"))

    def test_without_trade(self):
        # 30,000 + 299 + 2,000 = 32,299. 5.5% = 1,776.445 -> 1,776.45;
        # 1.5% = 484.485 -> 484.49. Total 2,260.94.
        self.assertEqual(self.deal(self.omaha(), "30000", "299", products="2000").total_tax,
                         D("2260.94"))

    def test_zip_fee_preset(self):
        # Title 10.00 + lien 7.00 + registration 15.00 + add-ons 5.50
        # (.50 + 2.00 + 1.50 + 1.50) + two plates 8.20 = 45.70.
        p = self.preset("68102")
        self.assertEqual(p.fee_total, D("45.70"))
        self.assertIn("NE.treasurer_collects", [a.key for a in p.alerts])

    def test_dakota_county_outside_cities(self):
        # DOR: Dakota County 0.5% applies only outside a taxing city;
        # South Sioux City is 1.5%.
        rates = u._local_editions("ne_local_rates.json")[0].rates_percent
        self.assertEqual(rates["Dakota County, outside city limits"], D("0.5"))
        self.assertEqual(rates["South Sioux City"], D("1.5"))
        self.assertEqual(rates["Lincoln"], D("1.75"))


class MissouriTest(PlaceStateCase):
    """RSMo 144.069: 4.225% state plus every local sales tax at the buyer's
    address; the trade (one vehicle) and a rebate come off (144.025); the
    documentary fee is taxed and service contracts are not (DOR matrix)."""

    STATE = "MO"
    KC = "Kansas City, Jackson County (38000-095-000)"

    def test_files(self):
        self.assert_place_files()

    def kansas_city(self):
        p = self.preset("64105", area=self.KC)
        # DOR Q4 2026 jurisdiction file: 38000-095-000 sales 8.975% total,
        # less the 4.225% state rate = 4.75% local.
        self.assertEqual((p.local_rate, p.problems), (D("0.0475"), ()))
        return p.local_rate

    def test_with_trade_and_rebate(self):
        # 30,000 + 500 doc fee - 10,000 trade - 1,000 rebate = 19,500;
        # the 2,000 service contract is untaxed.
        # State 4.225% = 823.875 -> 823.88; local 4.75% = 926.25. Total 1,750.13.
        r = self.deal(self.kansas_city(), "30000", "500", "10000", products="2000",
                      rebate="1000")
        self.assertEqual(r.total_tax, D("1750.13"))

    def test_without_trade(self):
        # 30,500 x 4.225% = 1,288.625 -> 1,288.63; x 4.75% = 1,448.75. 2,737.38.
        self.assertEqual(self.deal(self.kansas_city(), "30000", "500").total_tax,
                         D("2737.38"))

    def test_zip_fee_preset(self):
        # Title 8.50 + title processing 9.00 + registration processing 9.00 = 26.50.
        p = self.preset("64105")
        self.assertEqual(p.fee_total, D("26.50"))
        self.assertIn(self.KC, p.area_choices)
        self.assertGreater(len(p.area_choices), 1)
        self.assertIn("MO.registration_by_horsepower", [a.key for a in p.alerts])


class CaliforniaTest(PlaceStateCase):
    """CDTFA Pub 34: 7.25% state plus the district taxes where the buyer
    registers the car; no trade-in credit; an assigned manufacturer
    rebate is still taxed; the doc fee and dealer-installed accessories
    are taxed; optional warranties and DMV fees are not."""

    STATE = "CA"
    LA = "Los Angeles, Los Angeles County"

    def test_files(self):
        self.assert_place_files()

    def los_angeles(self):
        p = self.preset("90012")
        # CDTFA 10-1-26 rate file: Los Angeles 10.25% total, less 7.25% = 3%.
        # ZIP 90012 lies in the city of Los Angeles only.
        self.assertEqual((p.local_area, p.local_rate, p.problems), (self.LA, D("0.03"), ()))
        return p.local_rate

    def test_with_trade_and_rebate(self):
        # No trade credit and the assigned rebate stays in the price:
        # 30,000 + 85 doc fee + 1,000 accessories = 31,085 (the 2,000
        # service contract is untaxed). State 7.25% = 2,253.6625 -> 2,253.66;
        # local 3% = 932.55. Total 3,186.21.
        r = self.deal(self.los_angeles(), "30000", "85", "10000", accessories="1000",
                      products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("3186.21"))

    def test_without_trade(self):
        # 30,085 x 7.25% = 2,181.1625 -> 2,181.16; x 3% = 902.55. Total 3,083.71.
        self.assertEqual(self.deal(self.los_angeles(), "30000", "85").total_tax,
                         D("3083.71"))

    def test_zip_fee_preset(self):
        # New car at 30,000: registration 76 + CHP 34 + VLF 0.65% x 30,000
        # = 195.00 + TIF ($25,000-$34,999) 132 = 437.00.
        p = self.preset("90012")
        self.assertEqual(p.fee_total, D("437.00"))
        # A used car at 8,000 adds the 15.00 transfer fee: 76 + 34 + 52.00
        # + TIF ($5,000-$24,999) 66 + 15 = 243.00.
        used = self.preset("90012", is_new=False, price=D("8000"))
        self.assertEqual(used.fee_total, D("243.00"))
        self.assertIn("CA.vlf", [a.key for a in p.alerts])
        self.assertIn("CA.county_fees", [a.key for a in p.alerts])

    def test_zip_crossing_city_line(self):
        # ZIP 90210 covers parts of Los Angeles, Beverly Hills and
        # unincorporated Los Angeles County, so the clerk picks.
        p = self.preset("90210")
        self.assertTrue({"Beverly Hills, Los Angeles County", self.LA,
                         "Los Angeles County, unincorporated area"} <= set(p.area_choices))
        self.assertTrue(any("Pick the local tax area" in x for x in p.problems))
        # CDTFA 10-1-26 rate file: Beverly Hills 10.25% total -> 3% local.
        bh = self.preset("90210", area="Beverly Hills, Los Angeles County")
        self.assertEqual((bh.local_rate, bh.problems), (D("0.03"), ()))

    def test_unincorporated_row(self):
        # CDTFA lists Kern County's unincorporated rate on its own row: 8.25%.
        rates = u._local_editions("ca_local_rates.json")[0].rates_percent
        self.assertEqual(rates["Kern County, unincorporated area"], D("1"))
        self.assertEqual(rates["San Diego, San Diego County"], D("0.5"))

    def test_lease_is_a_stop(self):
        p = self.preset("90012", lease=True)
        self.assertTrue(any("lease tax is not built in" in x for x in p.problems))


class LouisianaTest(PlaceStateCase):
    """R.S. 47:302, 47:321.1: 5% state through 2029; every local tax of
    the buyer's domicile, paid to OMV at titling (47:303(B)); the trade
    comes off (47:301(13)(a)), and a rebate assigned to the dealer on a
    new vehicle (47:301(13)(b)); accessories on the car are taxed."""

    STATE = "LA"
    BR = "Baton Rouge, East Baton Rouge Parish (1701)"

    def test_files(self):
        self.assert_place_files()

    def baton_rouge(self):
        p = self.preset("70801")
        # OMV tax table, domicile 1701: parish 3.5% (from 2019-04-01) + municipal
        # 2.0% = 5.5%. ZIP 70801 lies in the city of Baton Rouge only.
        self.assertEqual((p.local_area, p.local_rate, p.problems), (self.BR, D("0.055"), ()))
        return p.local_rate

    def test_with_trade_and_rebate(self):
        # 30,000 + 436 doc fee - 10,000 trade - 1,000 assigned rebate = 19,436
        # (the 2,000 service contract is untaxed). State 5% = 971.80;
        # local 5.5% = 1,068.98. Total 2,040.78.
        r = self.deal(self.baton_rouge(), "30000", "436", "10000", products="2000",
                      rebate="1000")
        self.assertEqual(r.total_tax, D("2040.78"))

    def test_without_trade(self):
        # 30,436 x 5% = 1,521.80; x 5.5% = 1,673.98. Total 3,195.78.
        self.assertEqual(self.deal(self.baton_rouge(), "30000", "436").total_tax,
                         D("3195.78"))

    def test_zip_fee_preset(self):
        # Title 68.50 + handling 8.00 + UCC lien 15.00 + plate: value 30,000 is
        # 20,000 over 10,000, so (10 + 20) x 2 years = 60.00. Total 151.50.
        p = self.preset("70801")
        self.assertEqual(p.fee_total, D("151.50"))
        # Transferring a plate: 68.50 + 8.00 + 15.00 + 3.00 = 94.50.
        self.assertEqual(self.preset("70801", plate_transfer=True).fee_total, D("94.50"))
        # R.S. 47:463 rounding: 30,600 is 20,600 over; 600 rounds up to 21,
        # so (10 + 21) x 2 = 62.00. Under 10,000 the minimum is 20.00.
        self.assertEqual(self.plate(D("30600")), D("62.00"))
        self.assertEqual(self.plate(D("8000")), D("20.00"))
        self.assertIn("LA.buyer_pays_omv", [a.key for a in p.alerts])
        self.assertIn("LA.plate", [a.key for a in p.alerts])

    def plate(self, price):
        p = self.preset("70801", price=price)
        return next(line.amount for line in p.fees if line.key == "plate")

    def test_zip_crossing_city_line(self):
        # ZIP 71111 covers Bossier City, Shreveport and unincorporated Bossier Parish.
        p = self.preset("71111")
        self.assertIn("Bossier City, Bossier Parish (0801)", p.area_choices)
        self.assertIn("Bossier Parish (0800)", p.area_choices)
        self.assertTrue(any("Pick the local tax area" in x for x in p.problems))

    def test_left_out_parish(self):
        # OMV's Ascension Parish (0300) row is 0% from 2018, so it is not
        # built in and the clerk types the rate.
        rates = u._local_editions("la_local_rates.json")[0].rates_percent
        self.assertNotIn("Ascension Parish (0300)", rates)
        self.assertEqual(rates["Orleans Parish (3600)"], D("5"))

    def test_lease_is_a_stop(self):
        p = self.preset("70801", lease=True)
        self.assertTrue(any("lease tax is not built in" in x for x in p.problems))


class WashingtonTest(PlaceStateCase):
    """RCW 82.08.020: 6.5% state plus the 0.5% vehicle add-on; the local
    rate of the DEALER's location (WAC 458-20-145, Example 21) from DOR's
    car dealer rate list; the trade comes off; a manufacturer rebate does
    not; the doc fee is untaxed; warranties are taxed."""

    STATE = "WA"
    SEATTLE = "Seattle, King County (1726)"

    def test_files(self):
        self.assert_place_files()

    def seattle(self):
        # DOR car dealer rates, Oct-Dec 2026: Seattle (1726) local .0405.
        # A Spokane buyer's ZIP changes nothing: the store's area applies.
        return self.assert_dealer_area("99201", self.SEATTLE, D("0.0405")).local_rate

    def test_with_trade_and_rebate(self):
        # 30,000 + 1,000 accessories + 2,000 warranty - 10,000 trade = 23,000;
        # the 200 doc fee is untaxed and the 1,000 rebate stays in the price.
        # State 7% = 1,610.00; local 4.05% = 931.50. Total 2,541.50.
        r = self.deal(self.seattle(), "30000", "200", "10000", accessories="1000",
                      products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("2541.50"))

    def test_without_trade(self):
        # 33,000 x 7% = 2,310.00; x 4.05% = 1,336.50. Total 3,646.50.
        r = self.deal(self.seattle(), "30000", "200", accessories="1000", products="2000")
        self.assertEqual(r.total_tax, D("3646.50"))

    def test_next_quarter(self):
        # DOR car dealer rates, Jan-Mar 2027: Seattle (1726) local .0416.
        p = self.preset("98101", store_area=self.SEATTLE, day=date(2027, 1, 15))
        self.assertEqual(p.local_rate, D("0.0416"))

    def test_zip_fee_preset(self):
        # Auto, 3,600 lb, new plates: title 40 + filing 12.50 + service 29
        # + license 30 + weight (to 4,000 lb) 35 + additional weight 10
        # + two plates 104 + technology 0.25 + license service 0.75
        # + EMS 6.50 = 268.00.
        p = self.preset("98101", store_area=self.SEATTLE)
        self.assertEqual(p.fee_total, D("268.00"))
        # Transferring a plate: 104 becomes 10. 174.00.
        self.assertEqual(self.preset("98101", store_area=self.SEATTLE,
                                     plate_transfer=True).fee_total, D("174.00"))
        # A 5,500 lb truck: license 80 (to 6,000 lb) and no 46.17.365 weight
        # fee: 40 + 12.50 + 29 + 80 + 0 + 10 + 104 + 0.25 + 0.75 + 6.50 = 283.00.
        truck = self.preset("98101", store_area=self.SEATTLE, body=u.BODY_TRUCK,
                            weight_lbs=D("5500"))
        self.assertEqual(truck.fee_total, D("283.00"))
        self.assertIn("WA.luxury_tax", [a.key for a in p.alerts])

    def test_lease_is_a_stop(self):
        p = self.preset("98101", store_area=self.SEATTLE, lease=True)
        self.assertTrue(any("lease tax is not built in" in x for x in p.problems))


class KansasTest(PlaceStateCase):
    """K.S.A. 79-3603: 6.5% state; the dealer collects the local rate at the
    DEALERSHIP (Pub. KS-1526), and the buyer pays any higher home rate at
    the treasurer (K.S.A. 12-199). The trade and a new-car rebate paid to
    the dealer come off; doc fee, accessories and warranties are taxed."""

    STATE = "KS"
    WICHITA = "Wichita (WICSG)"

    def test_files(self):
        self.assert_place_files()

    def wichita(self):
        # KS-1700, Oct 2026: Wichita county 1.0% + city 0 + district 0 = 1%.
        # A Topeka buyer's ZIP changes nothing at the dealer.
        return self.assert_dealer_area("66603", self.WICHITA, D("0.01")).local_rate

    def test_with_trade_and_rebate(self):
        # 30,000 + 499 doc fee + 1,000 accessories + 2,000 warranty - 10,000
        # trade - 1,000 rebate paid to the dealer = 22,499.
        # State 6.5% = 1,462.435 -> 1,462.44; local 1% = 224.99. Total 1,687.43.
        r = self.deal(self.wichita(), "30000", "499", "10000", accessories="1000",
                      products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("1687.43"))

    def test_without_trade(self):
        # 30,499 x 6.5% = 1,982.435 -> 1,982.44; x 1% = 304.99. Total 2,287.43.
        self.assertEqual(self.deal(self.wichita(), "30000", "499").total_tax, D("2287.43"))

    def test_zip_fee_preset(self):
        # Car to 4,500 lb, new plate, financed: title 10 + lien 1.50
        # + registration 30 + surcharges 2 + 1.25 = 44.75.
        p = self.preset("67202", store_area=self.WICHITA)
        self.assertEqual(p.fee_total, D("44.75"))
        # Over 4,500 lb: registration 40, so 54.75. A truck to 12,000 lb: 54.75.
        self.assertEqual(self.preset("67202", store_area=self.WICHITA,
                                     weight_lbs=D("4800")).fee_total, D("54.75"))
        self.assertEqual(self.preset("67202", store_area=self.WICHITA, body=u.BODY_TRUCK,
                                     weight_lbs=D("6000")).fee_total, D("54.75"))
        # Plate transfer in place of registration: 10 + 1.50 + 1.50 + 3.25 = 16.25.
        self.assertEqual(self.preset("67202", store_area=self.WICHITA,
                                     plate_transfer=True).fee_total, D("16.25"))
        self.assertIn("KS.buyer_top_up", [a.key for a in p.alerts])

    def test_next_quarter_and_private_name(self):
        rates = u._local_editions("ks_local_rates.json")
        # KS-1700 Jan 2027 is a separate edition; a name holding a private
        # word ships as its jurisdiction code.
        self.assertEqual(rates[1].good_from, date(2027, 1, 1))
        self.assertIn("Jurisdiction CHARC", rates[0].rates_percent)
        self.assertEqual(rates[0].rates_percent["Topeka (TOPSN)"], D("2.85"))

    def test_lease_is_a_stop(self):
        p = self.preset("67202", store_area=self.WICHITA, lease=True)
        self.assertTrue(any("lease tax is not built in" in x for x in p.problems))


if __name__ == "__main__":
    unittest.main()


class ColoradoTest(PlaceStateCase):
    """Colorado DOR, Motor Vehicle Sales: 2.9% state plus the local taxes
    where the buyer registers; mandatory dealer fees and dealer-installed
    equipment taxed; optional service contracts stated separately untaxed;
    a manufacturer rebate does not lower the price; the trade's value comes
    off. Rates: DR 1002 January 2026 with the July 1, 2026 changes."""

    STATE = "CO"
    DENVER = "Denver, Denver County"

    def test_files(self):
        self.assert_place_files()
        self.assertEqual(self.table.rules.local_by, "buyer")

    def denver(self):
        # Denver home-rule use tax 5.15% + RTD 1% + CD 0.1% = 6.25%.
        p = self.preset("80202")
        self.assertEqual((p.local_area, p.local_rate, p.problems),
                         (self.DENVER, D("0.0625"), ()))
        return p.local_rate

    def test_with_trade_and_rebate(self):
        # 30,000 + 500 doc + 1,000 accessories - 10,000 trade = 21,500; the
        # 2,000 service contract stays out, the 1,000 rebate does not reduce.
        # state 21,500 x 2.9% = 623.50; local 21,500 x 6.25% = 1,343.75
        r = self.deal(self.denver(), "30000", "500", "10000", accessories="1000",
                      products="2000", rebate="1000")
        self.assertEqual(r.total_tax, D("1967.25"))

    def test_without_trade(self):
        # 31,500 x 2.9% = 913.50; x 6.25% = 1,968.75
        r = self.deal(self.denver(), "30000", "500", accessories="1000", products="2000")
        self.assertEqual(r.total_tax, D("2882.25"))

    def test_layers_add_up(self):
        rates = u._local_editions("co_local_rates.json")[0].rates_percent
        # Boulder city use 3.86 + Boulder County 1.335 + RTD 1 + CD 0.1
        self.assertEqual(rates["Boulder, Boulder County"], D("6.295"))
        # Colorado Springs use 3.07 + El Paso County 1.23 + Pikes Peak RTA 1
        self.assertEqual(rates["Colorado Springs, El Paso County"], D("5.3"))
        # Monument use 2 + El Paso County 1.23; Monument is outside the RTA
        self.assertEqual(rates["Monument, El Paso County"], D("3.23"))
        # Greenwood Village: motor vehicles exempt (city 0) + Arapahoe 0.25 + CD 0.1
        self.assertEqual(rates["Greenwood Village, Arapahoe County"], D("0.35"))
        # July 2026 change: Estes Park use tax 2 + Larimer County 1.05
        self.assertEqual(rates["Estes Park, Larimer County"], D("3.05"))

    def test_zip_crossing_city_line(self):
        p = self.preset("80903")
        self.assertIn("Colorado Springs, El Paso County", p.area_choices)
        self.assertTrue(any("Pick the local tax area" in x for x in p.problems))
        cs = self.preset("80903", area="Colorado Springs, El Paso County")
        self.assertEqual((cs.local_rate, cs.problems), (D("0.053"), ()))

    def test_fees_new_car(self):
        # Title 7.20; ownership tax 31,000 x 85% x 2.1% = 553.35; registration
        # 3,600 lb: 6 + 0.20 x 16 = 9.20; road safety (2,001-5,000) 19.30;
        # bridge safety 18.00; age under 7 years 12.00; clerk hire 4 + EMS 2
        # + POST 1 + insurance 0.50 + air 0.50 + county area 0.70 = 8.70.
        # 7.20 + 553.35 + 9.20 + 19.30 + 18.00 + 12.00 + 8.70 = 627.75
        self.assertEqual(self.preset("80202").fee_total, D("627.75"))

    def test_fees_used_heavy_car(self):
        # 2014 model in 2026 (12 years): age fee 7.00, no first-year ownership
        # tax. 5,200 lb: registration 12.50 + 0.60 x 7 = 16.70; road safety
        # (5,001-10,000) 24.30; bridge 23.00.
        # 7.20 + 16.70 + 24.30 + 23.00 + 7.00 + 8.70 = 86.90
        p = self.preset("80202", is_new=False, model_year=2014, weight_lbs=D("5200"))
        self.assertEqual(p.fee_total, D("86.90"))

    def test_january_2027_waits_for_the_next_table(self):
        p = self.preset("80202", day=date(2027, 1, 4))
        self.assertTrue(any("good through 2026-12-31" in x for x in p.problems))

    def test_lease_is_a_stop(self):
        p = self.preset("80202", lease=True)
        self.assertTrue(any("lease tax is not built in" in x for x in p.problems))
