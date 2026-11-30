"""Decision 33: fees that differ by county, and weight taxes per pound,
closed in the state tables (fee-gap pass, read 2026-11-30).

Every expected figure is worked by hand from the source named in the
comment, never from running the code.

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

from dealerpaperwork import us_tables as u

D = Decimal
DEAL_DAY = date(2026, 12, 1)
NEW = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                msrp=D("32000"), model_year=2026, financed=False,
                plate_transfer=False, first_registration=True)
USED = dataclasses.replace(NEW, is_new=False, model_year=2022)


def fees(zip5, car=NEW, **kw):
    p = u.preset_for_zip(zip5, car, DEAL_DAY, **kw)
    return p, {line.key: line.amount for line in p.fees}


class HawaiiFeesTest(unittest.TestCase):
    """HRS 249-31 ($46), HRS 249-33 (1.75, 2.00, 2.25 cents a pound by net
    weight band), Honolulu beautification fee $10.00 from June 1, 2026."""

    def test_honolulu(self):
        # 46.00 + 3,600 lb x 0.0175 (63.00) + beautification 10.00 = 119.00
        p, f = fees("96813")
        self.assertEqual(f, {"state_registration": D("46.00"),
                             "state_weight_tax": D("63.00"), "beautification": D("10.00")})
        self.assertEqual(p.fee_total, D("119.00"))
        self.assertIn("HI.county_fees", [a.key for a in p.alerts])

    def test_hilo_has_no_beautification_line(self):
        # Hawaii County: 46.00 + 63.00 = 109.00
        p, f = fees("96720")
        self.assertNotIn("beautification", f)
        self.assertEqual(p.fee_total, D("109.00"))

    def test_weight_bands(self):
        # 4,000 lb x 0.0175 = 70.00; 5,000 lb x 0.02 = 100.00; 8,000 lb x 0.0225 = 180.00
        for weight, amount in [("4000", "70.00"), ("5000", "100.00"), ("8000", "180.00")]:
            _, f = fees("96720", dataclasses.replace(NEW, weight_lbs=D(weight)))
            self.assertEqual(f["state_weight_tax"], D(amount), weight)

    def test_over_ten_thousand_pounds_is_typed(self):
        p, f = fees("96720", dataclasses.replace(NEW, weight_lbs=D("12000")))
        self.assertIsNone(f["state_weight_tax"])
        self.assertTrue(any("outside the built-in schedule" in x for x in p.problems))

    def test_current_registration_carries_over(self):
        _, f = fees("96813", dataclasses.replace(USED, plate_transfer=True))
        self.assertEqual(f, {})


class NewYorkCountyFeesTest(unittest.TestCase):
    """NY DMV passenger chart: county use tax and the $50 MCTD fee."""

    def test_manhattan(self):
        # NYC: use tax 30 + MCTD 50, any weight
        _, f = fees("10001")
        self.assertEqual((f["use_tax"], f["mctd"]), (D("30.00"), D("50.00")))

    def test_suffolk_by_weight(self):
        # 3,500 lb or less $30; 3,501 lb or more $60; MCTD 50 either way
        _, light = fees("11743", dataclasses.replace(NEW, weight_lbs=D("3500")))
        _, heavy = fees("11743")
        self.assertEqual((light["use_tax"], heavy["use_tax"]), (D("30.00"), D("60.00")))
        self.assertEqual(heavy["mctd"], D("50.00"))

    def test_orange_mctd_only_and_st_lawrence_neither(self):
        _, orange = fees("10950")
        self.assertEqual(orange["mctd"], D("50.00"))
        self.assertNotIn("use_tax", orange)
        _, north = fees("13617")
        self.assertNotIn("use_tax", north)
        self.assertNotIn("mctd", north)

    def test_transfer_pays_no_mctd(self):
        _, f = fees("10001", dataclasses.replace(NEW, plate_transfer=True))
        self.assertNotIn("mctd", f)


class OhioTitleByCountyTest(unittest.TestCase):

    def test_lake_county_charges_23(self):
        # BMV title fees by county: Lake $23 title, $23 lien with transfer
        _, f = fees("44060", dataclasses.replace(NEW, financed=True), county="Lake")
        self.assertEqual((f["title"], f["lien"]), (D("23.00"), D("23.00")))
        _, geauga = fees("44060", dataclasses.replace(NEW, financed=True), county="Geauga")
        self.assertEqual(geauga["title"], D("18.00"))


class PennsylvaniaLocalUseTest(unittest.TestCase):

    def test_participating_county_only(self):
        _, bedford = fees("15522")  # Bedford, effective August 12, 2026
        self.assertEqual(bedford["local_use_fee"], D("5.00"))
        _, lancaster = fees("17602")  # not on the fact sheet
        self.assertNotIn("local_use_fee", lancaster)


class TexasCountyFeesTest(unittest.TestCase):

    def test_harris_and_bexar(self):
        # Title Manual table 3-1: Harris and Bexar $33; Fee Chart 1C: Harris 11.50, Bexar 21.50
        _, harris = fees("77002")
        self.assertEqual((harris["title"], harris["local_fee"]), (D("33.00"), D("11.50")))
        _, bexar = fees("78205")
        self.assertEqual((bexar["title"], bexar["local_fee"]), (D("33.00"), D("21.50")))

    def test_lubbock_takes_the_base_amounts(self):
        _, f = fees("79401")
        self.assertEqual((f["title"], f["local_fee"]), (D("28.00"), D("10.00")))


class OregonCountyFeeTest(unittest.TestCase):

    def test_multnomah_new_and_used(self):
        # $112 for two years; doubled for a new vehicle's four years: 224
        _, new = fees("97204")
        self.assertEqual(new["county_fee_new"], D("224.00"))
        _, used = fees("97204", USED)
        self.assertEqual(used["county_fee_used"], D("112.00"))

    def test_marion_has_none(self):
        _, f = fees("97301")
        self.assertNotIn("county_fee_new", f)


class WheelTaxTest(unittest.TestCase):

    def test_wisconsin_milwaukee_county(self):
        _, f = fees("53202")
        self.assertEqual(f["county_wheel_tax"], D("30.00"))

    def test_minnesota_hennepin_and_polk(self):
        _, f = fees("55401")
        self.assertEqual(f["wheelage"], D("20.00"))
        _, polk = fees("56716", county="Polk")  # not on the DVS list
        self.assertNotIn("wheelage", polk)

    def test_idaho_kootenai_admin_fees(self):
        # ITD: Kootenai registration admin 14.00, title admin 10.00
        _, f = fees("83814")
        self.assertEqual((f["registration_admin"], f["title_admin"]), (D("14.00"), D("10.00")))

    def test_south_dakota_per_wheel_with_cap(self):
        # Pennington $5 a wheel x 4 = 20; Beadle $2 x 4 = 8 (cap 8);
        # Brookings over 6,000 lb $5 x 4 = 20 (cap 20)
        _, pen = fees("57701", county="Pennington")
        self.assertEqual(pen["wheel_tax"], D("20.00"))
        _, bea = fees("57350", county="Beadle")
        self.assertEqual(bea["wheel_tax"], D("8.00"))
        _, bro = fees("57006", dataclasses.replace(NEW, weight_lbs=D("7000")), county="Brookings")
        self.assertEqual(bro["wheel_tax"], D("20.00"))

    def test_crossing_zip_waits_for_the_county(self):
        p, f = fees("57701")
        self.assertIsNone(f["wheel_tax"])
        self.assertTrue(any("depends on the county" in x for x in p.problems))


class MarylandTruckTest(unittest.TestCase):

    def test_class_e_truck(self):
        # MVA: Class E 3,501-5,000 lb GVW $138.75 a year; two years 277.50
        _, f = fees("21701", dataclasses.replace(NEW, body=u.BODY_TRUCK, weight_lbs=D("4500")))
        self.assertEqual(f["registration"], D("277.50"))


class FloridaAddOnsTest(unittest.TestCase):

    def test_heavy_truck_add_ons(self):
        # HSMV 83140: GVW 6,000-7,999 $99.35 = base 87.75 + 11.60
        _, f = fees("33765", dataclasses.replace(NEW, body=u.BODY_TRUCK, weight_lbs=D("6000")))
        self.assertEqual(f["registration"] + f["registration_fees"], D("99.35"))

    def test_light_auto_matches_the_chart(self):
        # HSMV 83140: automobile thru 2,499 lb $27.60 = 14.50 + 13.10
        _, f = fees("33765", dataclasses.replace(NEW, weight_lbs=D("2400")))
        self.assertEqual(f["registration"] + f["registration_fees"], D("27.60"))


if __name__ == "__main__":
    unittest.main()
