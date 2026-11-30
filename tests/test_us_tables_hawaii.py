"""Decision 33: Hawaii's general excise tax table.

Hawaii has no sales tax. The general excise tax (GET) falls on the
dealer; a dealer that passes it on may charge at most 4.712%, the same in
every county while each county levies the 0.5% surcharge (Department of
Taxation, County Surcharge page, read 2026-11-30). A trade-in is a price
adjustment (Forms G-45/G-49 instructions, Rev. 2025).

Every expected figure is worked by hand from those sources.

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


class HawaiiTest(unittest.TestCase):

    def setUp(self):
        self.table = u.tables()["HI"]
        self.preset = Preset(rules=self.table.rules,
                             state_tax_rate=self.table.state_rate,
                             county_surtax_rates={})
        self.zip_preset = u.preset_for_zip("96813", NEW_FINANCED, DEAL_DAY)  # Honolulu

    def deal(self, price, fee="0", trade="0", rebate="0"):
        return calculate_retail_deal(DealInputs(
            selling_price=D(price), dealer_fee=D(fee),
            manufacturer_rebate=D(rebate), optional_products=D("0"),
            county_surtax_rate=self.zip_preset.local_rate,
            trade=TradeIn(allowance=D(trade)) if D(trade) else None),
            preset=self.preset)

    def test_rate_is_the_maximum_pass_on(self):
        self.assertEqual(self.zip_preset.state_rate, D("0.04712"))
        self.assertEqual(self.zip_preset.local_rate, D("0"))
        self.assertEqual(self.zip_preset.problems, ())

    def test_same_rate_in_every_county(self):
        # Hilo (Hawaii County), Lihue (Kauai), Kahului (Maui): 4.712% each.
        for zip5 in ("96720", "96766", "96732"):
            p = u.preset_for_zip(zip5, NEW_FINANCED, DEAL_DAY)
            self.assertEqual((p.state_rate, p.local_rate), (D("0.04712"), D("0")), zip5)

    def test_with_trade(self):
        # 30,000 + 500 - 10,000 = 20,500 x 4.712% = 965.96
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("965.96"))

    def test_without_trade(self):
        # 30,500 x 4.712% = 1,437.16
        self.assertEqual(self.deal("30000", "500").total_tax, D("1437.16"))

    def test_rebate_does_not_reduce(self):
        self.assertEqual(self.deal("30000", "500", rebate="1000").total_tax, D("1437.16"))

    def test_state_fees_built_in_and_every_alert_answers(self):
        # HRS 249-31 $46 + HRS 249-33 3,600 lb x 1.75 cents (63.00)
        # + Honolulu beautification 10.00 = 119.00; county fees are an alert.
        self.assertEqual(self.zip_preset.fee_total, D("119.00"))
        keys = {a.key for a in self.zip_preset.alerts}
        self.assertIn("HI.county_fees", keys)
        self.assertIn("HI.get_not_sales_tax", keys)
        answers = [u.AlertAnswer(a.key, u.CONFIRM, "Pat Lee", a.amount)
                   for a in self.zip_preset.alerts]
        self.assertEqual(u.open_alerts(self.zip_preset, answers), [])


if __name__ == "__main__":
    unittest.main()
