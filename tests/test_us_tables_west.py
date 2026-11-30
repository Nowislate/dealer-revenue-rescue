"""Decision 33, group west: built-in tables for AK, IA, IN, MI, MS, MT,
ND, NH, NM, OK, OR, SD and TX.

Every expected figure is worked by hand from the state's own source (the
comments show the arithmetic), never taken from running the code.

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
# The fee-preset vehicle every state's test uses.
NEW_FINANCED = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                         financed=True, plate_transfer=False,
                         first_registration=True, price=D("30000"),
                         msrp=D("32000"), model_year=2026)


class WestState(unittest.TestCase):
    """Shared helpers. Each subclass names its state."""

    STATE = ""

    def setUp(self):
        self.table = u.tables()[self.STATE]
        self.preset = Preset(rules=self.table.rules,
                             state_tax_rate=self.table.state_rate,
                             county_surtax_rates={})

    def deal(self, price, fee="0", trade="0", rebate="0", **vehicle):
        inputs = DealInputs(
            selling_price=D(price), dealer_fee=D(fee),
            manufacturer_rebate=D(rebate),
            trade=TradeIn(allowance=D(trade)) if D(trade) else None)
        if vehicle:
            from dataclasses import replace
            inputs = replace(inputs, vehicle=replace(inputs.vehicle, **vehicle))
        return calculate_retail_deal(inputs, preset=self.preset)

    def fees(self, zip5, car=NEW_FINANCED):
        p = u.preset_for_zip(zip5, car, DEAL_DAY)
        self.assertEqual(p.state, self.STATE)
        return p

    def amounts(self, preset):
        return {line.key: line.amount for line in preset.fees}

    def assert_alerts_answerable(self, p):
        answers = [u.AlertAnswer(a.key, u.CONFIRM, "Pat Lee", a.amount) for a in p.alerts]
        self.assertEqual(u.open_alerts(p, answers), [])

    def assert_lease_stop(self, zip5):
        car = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                        financed=False, plate_transfer=False,
                        first_registration=True, price=D("30000"),
                        msrp=D("32000"), model_year=2026, lease=True)
        self.assertTrue(any("lease tax is not built in" in x
                            for x in u.preset_for_zip(zip5, car, DEAL_DAY).problems))


class TexasTest(WestState):
    """Comptroller: 6.25% of the sales price minus the trade-in allowance.
    Separately stated rebates, documentary fees and service contracts are
    not taxed; accessories affixed at the sale are."""

    STATE = "TX"

    def test_with_trade(self):
        # (30,000 - 10,000 trade) x 6.25% = 1,250.00; the 500 doc fee is untaxed.
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1250.00"))

    def test_without_trade(self):
        # 30,000 x 6.25% = 1,875.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1875.00"))

    def test_rebate_comes_off_before_tax(self):
        # (30,000 - 2,000 manufacturer rebate) x 6.25% = 1,750.00
        self.assertEqual(self.deal("30000", "500", rebate="2000").total_tax, D("1750.00"))

    def test_fees_lubbock(self):
        # Lubbock county (local fee $10 on Fee Chart 1C; not on the Title
        # Manual's $33 list, so title 28.00): title 28.00
        # + registration 50.75 + TexasSure 1.00 + local 10.00
        # + processing 4.75 + new-vehicle inspection replacement 16.75 = 111.25
        p = self.fees("79401")
        self.assertEqual((p.county, p.state_rate, p.local_rate), ("Lubbock", D("0.0625"), D("0")))
        self.assertEqual(p.fee_total, D("111.25"))
        self.assertEqual(p.problems, ())
        self.assert_alerts_answerable(p)

    def test_heavy_pickup_and_used(self):
        # 6,001-10,000 lb: 54.00 + 1.00 = 55.00; a used vehicle's inspection fee is 7.50.
        car = u.Vehicle(is_new=False, weight_lbs=D("7000"), financed=False,
                        plate_transfer=False, first_registration=False)
        a = self.amounts(self.fees("79401", car))
        self.assertEqual((a["registration"], a["inspection_used"]), (D("55.00"), D("7.50")))
        self.assertNotIn("inspection_new", a)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("79401")


class IowaTest(WestState):
    """Iowa Code 321.105A: a 5% fee for new registration on the purchase
    price; a manufacturer cash rebate applied to the price and the
    trade-in value both come off. 321.109: annual fee is 1% of the value
    plus 40 cents per 100 lb or fraction."""

    STATE = "IA"

    def test_with_trade(self):
        # (30,000 + 500 taxed doc fee - 10,000 trade) x 5% = 1,025.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1025.00"))

    def test_without_trade(self):
        # (30,000 + 500) x 5% = 1,525.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1525.00"))

    def test_rebate_comes_off_before_tax(self):
        # (30,000 + 500 - 1,000 rebate) x 5% = 1,475.00
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("1475.00"))

    def test_fees_des_moines(self):
        # Polk: title 30.00 + lien 20.00 + the $10 of the fee for new
        # registration + 1% x 32,000 MSRP = 320.00 + 36 x 0.40 = 14.40
        # (3,600 lb) = 394.40
        p = self.fees("50309")
        self.assertEqual((p.county, p.state_rate), ("Polk", D("0.05")))
        self.assertEqual(p.fee_total, D("394.40"))
        self.assert_alerts_answerable(p)

    def test_weight_fraction_rounds_up(self):
        # 3,601 lb is 37 hundreds or fraction: 37 x 0.40 = 14.80
        car = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3601"),
                        financed=False, plate_transfer=False,
                        first_registration=True, msrp=D("32000"), model_year=2026)
        self.assertEqual(self.amounts(self.fees("50309", car))["registration_weight"], D("14.80"))

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("50309")


class IndianaTest(WestState):
    """DOR Information Bulletin #28S: 7% on the price; a like-kind trade
    titled to the customer comes off; a manufacturer rebate does not; a
    documentation fee is taxed."""

    STATE = "IN"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 7% = 1,435.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1435.00"))

    def test_without_trade(self):
        # (30,000 + 500) x 7% = 2,135.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("2135.00"))

    def test_rebate_does_not_reduce_tax(self):
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("2135.00"))

    def test_fees_indianapolis(self):
        # BMV Fee Chart: title 15.00 + passenger registration 21.35
        # + transportation infrastructure improvement fee 15.00 = 51.35
        p = self.fees("46204")
        self.assertEqual((p.county, p.state_rate), ("Marion", D("0.07")))
        self.assertEqual(p.fee_total, D("51.35"))
        self.assertIn("IN.excise_tax", [a.key for a in p.alerts])
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("46204")


class MichiganTest(WestState):
    """MCL 205.92(1)(f): 6%, with the trade-in credit capped at $12,000
    for 2026 (Treasury RAB 2026-11)."""

    STATE = "MI"

    def test_with_trade(self):
        # credit = min(10,000, 12,000) = 10,000; (30,500 - 10,000) x 6% = 1,230.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1230.00"))

    def test_without_trade(self):
        # 30,500 x 6% = 1,830.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1830.00"))

    def test_trade_credit_is_capped(self):
        # 15,000 trade, 12,000 credit: (30,500 - 12,000) x 6% = 1,110.00
        self.assertEqual(self.deal("30000", "500", "15000").total_tax, D("1110.00"))

    def test_table_ends_when_the_cap_changes(self):
        self.assertEqual(self.table.good_through, date(2026, 12, 31))

    def test_fees_detroit(self):
        # Title 15.00 + lien 1.00 + registration by list price
        # (32,000: 178.00 + 2 x 6.00 = 190.00) = 206.00
        p = self.fees("48226")
        self.assertEqual((p.county, p.state_rate), ("Wayne", D("0.06")))
        self.assertEqual(p.fee_total, D("206.00"))
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("48226")


class NoSalesTaxTest(unittest.TestCase):
    """Montana, New Hampshire and Oregon tax no vehicle sale."""

    def test_no_sales_tax(self):
        for st in ("MT", "NH", "OR"):
            t = u.tables()[st]
            preset = Preset(rules=t.rules, state_tax_rate=t.state_rate, county_surtax_rates={})
            r = calculate_retail_deal(DealInputs(selling_price=D("30000"), dealer_fee=D("500"),
                                                 trade=TradeIn(allowance=D("10000"))),
                                      preset=preset)
            self.assertEqual(r.total_tax, D("0.00"), st)
            r = calculate_retail_deal(DealInputs(selling_price=D("30000"), dealer_fee=D("500")),
                                      preset=preset)
            self.assertEqual(r.total_tax, D("0.00"), st)


class MontanaTest(WestState):
    STATE = "MT"

    def test_fees_missoula(self):
        # MCA: title 12.00 + lien 8.00 + registration, vehicle 0-4 years
        # old 217.00 + 10.00 additional fee + 9.00 state parks fee
        # + plates 12.00 = 268.00
        p = self.fees("59801")
        self.assertEqual(p.county, "Missoula")
        self.assertEqual(p.fee_total, D("268.00"))
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("59801")


class NewHampshireTest(WestState):
    STATE = "NH"

    def test_fees_concord(self):
        # RSA 261:20 title 35.00 + lien 20.00 + RSA 261:141 III(g)
        # registration, 3,001-5,000 lb, 48.00 = 103.00. The town permit is
        # a municipal tax and is left out.
        p = self.fees("03301")
        self.assertEqual(p.county, "Merrimack")
        self.assertEqual(p.fee_total, D("103.00"))
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("03301")


class OregonTest(WestState):
    STATE = "OR"

    def test_fees_eugene(self):
        # ORS 320.405 privilege tax 0.5% x 30,000 = 150.00 + title 106.00
        # + new-vehicle four-year registration 272.00 + plates 26.00 = 554.00
        p = self.fees("97401")
        self.assertEqual(p.county, "Lane")
        self.assertEqual(p.fee_total, D("554.00"))
        self.assertEqual(self.amounts(p)["privilege_tax"], D("150.00"))
        self.assert_alerts_answerable(p)

    def test_privilege_tax_is_new_only(self):
        car = u.Vehicle(is_new=False, financed=False, plate_transfer=False,
                        first_registration=True, price=D("30000"))
        self.assertNotIn("privilege_tax", self.amounts(self.fees("97401", car)))

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("97401")


class MississippiTest(WestState):
    """DOR and 35 Miss. Admin. Code Pt IV 11.02: 5% (3% for a truck over
    10,000 lb gross weight), less a like-kind trade; a manufacturer rebate
    assigned to the dealer is taxed."""

    STATE = "MS"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 5% = 1,025.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1025.00"))

    def test_without_trade(self):
        # 30,500 x 5% = 1,525.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1525.00"))

    def test_heavy_truck_class(self):
        # 30,500 x 3% = 915.00
        self.assertEqual(self.deal("30000", "500", tax_class=self.table.rules.classes[0].name)
                         .total_tax, D("915.00"))

    def test_fees_jackson(self):
        # Hinds: title 9.00 + registration 14.00 + privilege tax 15.00 = 38.00
        p = self.fees("39201")
        self.assertEqual((p.county, p.state_rate), ("Hinds", D("0.05")))
        self.assertEqual(p.fee_total, D("38.00"))
        self.assertIn("MS.ad_valorem", [a.key for a in p.alerts])
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("39201")


class NorthDakotaTest(WestState):
    """NDCC 57-40.3: 5% motor vehicle excise tax, less the trade-in; a
    manufacturer rebate comes off; document fees are not taxed."""

    STATE = "ND"

    def test_with_trade(self):
        # (30,000 - 10,000) x 5% = 1,000.00; the 500 document fee is untaxed.
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1000.00"))

    def test_without_trade(self):
        # 30,000 x 5% = 1,500.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1500.00"))

    def test_rebate_comes_off_before_tax(self):
        # (30,000 - 1,000) x 5% = 1,450.00
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("1450.00"))

    def test_fees_bismarck(self):
        # Burleigh: title 5.00 + abandoned vehicle disposal 1.50
        # + registration 3,200-4,499 lb, first six years, 93.00 = 99.50
        p = self.fees("58501")
        self.assertEqual((p.county, p.state_rate), ("Burleigh", D("0.05")))
        self.assertEqual(p.fee_total, D("99.50"))
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("58501")


class SouthDakotaTest(WestState):
    """SDCL 32-5B: 4% motor vehicle excise tax, less the trade-in; rebates
    are taxed; the dealer fee is taxed."""

    STATE = "SD"

    def test_with_trade(self):
        # (30,000 + 500 - 10,000) x 4% = 820.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("820.00"))

    def test_without_trade(self):
        # 30,500 x 4% = 1,220.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1220.00"))

    def test_fees_sioux_falls(self):
        # Minnehaha: title 10.00 + lien 10.00 + title technology fee 2.00
        # + registration 12 months 72.00 + registration technology fee 2.00
        # + solid waste 1.00 + Highway Patrol 1.00 = 98.00
        # + Minnehaha wheel tax, 2,001-4,000 lb: $4 a wheel x 4 = 16.00 (cap 60) = 114.00
        p = self.fees("57103")
        self.assertEqual((p.county, p.state_rate), ("Minnehaha", D("0.04")))
        self.assertEqual(p.fee_total, D("114.00"))
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("57103")


class NewMexicoTest(WestState):
    """NMSA 7-14 and 3.11.4.13 NMAC: 4% motor vehicle excise tax on the
    price paid, less the trade-in; rebates come off; the doc fee is not
    under the excise tax."""

    STATE = "NM"

    def test_with_trade(self):
        # (30,000 - 10,000) x 4% = 800.00
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("800.00"))

    def test_without_trade(self):
        # 30,000 x 4% = 1,200.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1200.00"))

    def test_fees_albuquerque(self):
        # Bernalillo: title 5.00 ($2 admin + $3 transaction) + registration,
        # passenger 3,001 lb and over, one year, 76.00 = 81.00
        p = self.fees("87101")
        self.assertEqual((p.county, p.state_rate), ("Bernalillo", D("0.04")))
        self.assertEqual(p.fee_total, D("81.00"))
        self.assertIn("NM.rate_conflict", [a.key for a in p.alerts])
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("87101")


class OklahomaTest(WestState):
    """3.25% excise with no trade-in credit plus 1.25% sales tax on the
    price less the trade (SB 984). The table runs 4.5% and takes the
    trade-in credit off the 1.25% part only."""

    STATE = "OK"

    def test_without_trade(self):
        # excise 3.25% x 30,000 = 975.00 + sales 1.25% x 30,000 = 375.00 = 1,350.00
        self.assertEqual(self.deal("30000", "500").total_tax, D("1350.00"))

    def test_with_trade_credit_on_the_sales_tax_only(self):
        # excise 3.25% x 30,000 = 975.00 + sales 1.25% x (30,000 - 10,000)
        # = 250.00 = 1,225.00. The trade alert still names the two taxes.
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1225.00"))
        self.assertIn("OK.trade_two_taxes", [a.key for a in self.fees("73102").alerts])

    def test_fees_oklahoma_city(self):
        # Oklahoma County, new: title 11.00 + transfer 17.00 + lien 10.00
        # + registration years 1-4 96.00 + insurance verification 1.50
        # + HB 1357 3.00 + four tires x 2.90 = 11.60; total 150.10
        p = self.fees("73102")
        self.assertEqual((p.county, p.state_rate), ("Oklahoma", D("0.045")))
        self.assertEqual(p.fee_total, D("150.10"))
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("73102")


class AlaskaTest(WestState):
    STATE = "AK"

    def test_no_state_tax(self):
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("0.00"))
        self.assertEqual(self.deal("30000", "500").total_tax, D("0.00"))

    def test_fees_anchorage(self):
        # DMV 2026 fee chart: title 15.00 + lien 15.00 + biennial
        # registration 100.00 + in-person fee 10.00 = 140.00. Local sales
        # tax and the municipal registration tax are alerts.
        p = self.fees("99501")
        self.assertEqual(p.county, "Anchorage")
        self.assertEqual(p.fee_total, D("140.00"))
        keys = [a.key for a in p.alerts]
        self.assertIn("AK.local_sales_tax", keys)
        self.assertIn("AK.mvrt", keys)
        self.assert_alerts_answerable(p)

    def test_lease_is_a_stop(self):
        self.assert_lease_stop("99501")


class WestCoverageTest(unittest.TestCase):
    def test_every_west_state_ships(self):
        west = {"AK", "IA", "IN", "MI", "MS", "MT", "ND", "NH", "NM", "OK", "OR", "SD", "TX"}
        self.assertEqual(west - set(u.tables()), set())


class WestTablesShapeTest(unittest.TestCase):
    def test_nuance_keys_never_shadow_a_fee_alert(self):
        """An alert key is "<ST>.<key>"; a nuance named like an alerting
        fee would make two alerts share one key, so one answer could not
        settle both."""
        for st, t in u.tables().items():
            fee_keys = {f.key for f in t.fees if f.unverified}
            self.assertEqual(set(t.nuances + t.trade_nuances) & fee_keys, set(), st)

    def test_every_nuance_reaches_the_certifier(self):
        """An unverified item no fee or nuance names would never be shown.
        Only a lease note may sit unused: a lease deal is already a stop."""
        west = ("AK", "IA", "IN", "MI", "MS", "MT", "ND", "NH", "NM", "OK", "OR", "SD", "TX")
        for st in west:
            t = u.tables()[st]
            shown = set(t.nuances + t.trade_nuances) | {f.unverified for f in t.fees}
            idle = {k for k in t.unverified if k not in shown and not k.startswith("lease")}
            self.assertEqual(idle, set(), st)


if __name__ == "__main__":
    unittest.main()
