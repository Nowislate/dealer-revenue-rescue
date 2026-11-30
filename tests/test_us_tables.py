"""Decision 33: built-in tax and registration tables for every state and
DC, preset from the buyer's registration ZIP.

Run from the repo root:
    python3 -m unittest discover -s tests
"""

import json
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dealerpaperwork import fl_tables, us_tables as u
from dealerpaperwork.state_rules import FLORIDA

D = Decimal
DEAL_DAY = date(2026, 12, 1)
NEW_FINANCED = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"),
                         financed=True, plate_transfer=False,
                         first_registration=True)


class ZipLookupTest(unittest.TestCase):
    def test_every_jurisdiction_has_zips(self):
        states = {s for entries in u._zips().values()
                  for s, _c in (e.split("|", 1) for e in entries)}
        self.assertEqual(states, set(u.JURISDICTIONS))
        self.assertEqual(len(u.JURISDICTIONS), 51)

    def test_florida_matches_decision_32_lookup(self):
        """Both tables come from the Census file; Florida's counties must
        agree ZIP by ZIP, so decision 32's behavior cannot drift."""
        for zip5, counties in fl_tables._zips().items():
            got = tuple(c for s, c in u.places_for_zip(zip5) if s == "FL")
            self.assertEqual(got, counties, zip5)

    def test_zip_formats(self):
        self.assertEqual(u.normalize_zip(" 33765-1234 "), "33765")
        self.assertEqual(u.normalize_zip("3376"), "")
        self.assertEqual(u.places_for_zip("00000"), ())

    def test_independent_city_is_not_a_county(self):
        # Spot check typed by hand: downtown Baltimore is Baltimore city.
        self.assertIn(("MD", "Baltimore city"), u.places_for_zip("21202"))


class FloridaTableTest(unittest.TestCase):
    def setUp(self):
        self.fl = u.tables()["FL"]

    def test_uses_the_built_in_sheet_and_rate(self):
        self.assertIs(self.fl.rules, FLORIDA)
        self.assertEqual(self.fl.state_rate, D("0.06"))
        self.assertEqual(self.fl.local_rates_file, "fl_surtax_rates.json")

    def test_new_financed_first_plate_fees(self):
        # Figures typed from the FLHSMV fee page, independently of the file:
        # title 77.25 + lien 2.00 + initial registration 225.00
        # + plate 28.00 + auto 3,500 lb and over 32.50 = 364.75, plus the
        # statutory fees and service charge on HSMV 83140 (Rev. 08/26):
        # 0.10 + 0.50 + 0.50 + 1.00 + 1.00 + 1.00 + 1.00 + 1.50 + 1.20 + 2.80
        # + 2.50 = 13.10 (32.50 + 13.10 = the chart's 45.60) = 377.85.
        p = u.preset_for_zip("33765", NEW_FINANCED, DEAL_DAY)
        self.assertEqual((p.state, p.county), ("FL", "Pinellas"))
        self.assertEqual(p.fee_total, D("377.85"))
        self.assertTrue(all(not line.taxed for line in p.fees))

    def test_unverified_items_are_alerts_not_stops(self):
        p = u.preset_for_zip("33765", NEW_FINANCED, DEAL_DAY)
        self.assertEqual(p.problems, ())
        self.assertIn(self.fl.unverified["statutory_addons"], [a.text for a in p.alerts])
        transfer = u.preset_for_zip("33765", u.Vehicle(
            is_new=True, body=u.BODY_AUTO, weight_lbs=D("3600"), financed=False,
            plate_transfer=True, first_registration=False), DEAL_DAY)
        self.assertIn("FL.plate_transfer", [a.key for a in transfer.alerts])
        self.assertNotIn("initial_registration", [l.key for l in transfer.fees])

    def test_certifier_confirms_or_overrides_each_alert(self):
        p = u.preset_for_zip("33765", NEW_FINANCED, DEAL_DAY)
        self.assertEqual(len(u.open_alerts(p, [])), len(p.alerts))
        reg = next(a for a in p.alerts if a.key == "FL.registration")
        others = [u.AlertAnswer(a.key, u.CONFIRM, "Pat Lee", a.amount)
                  for a in p.alerts if a.key != reg.key]
        confirm = u.AlertAnswer("FL.registration", u.CONFIRM, "Pat Lee", D("32.50"))
        override = u.AlertAnswer("FL.registration", u.OVERRIDE, "Pat Lee", D("46.15"))
        self.assertEqual(u.open_alerts(p, [confirm] + others), [])
        self.assertEqual(u.open_alerts(p, [override] + others), [])
        self.assertEqual(u.kept_amounts(p, [override])["registration"], D("46.15"))
        self.assertEqual(u.kept_amounts(p, [confirm])["registration"], D("32.50"))
        # Wrong answers stay open.
        for bad in [u.AlertAnswer(reg.key, u.CONFIRM, " "),
                    u.AlertAnswer(reg.key, u.CONFIRM, "Pat Lee", D("30.00")),
                    u.AlertAnswer(reg.key, u.OVERRIDE, " ", D("46.15")),
                    u.AlertAnswer(reg.key, u.OVERRIDE, "Pat Lee", None),
                    u.AlertAnswer(reg.key, "maybe", "Pat Lee")]:
            self.assertEqual(len(u.open_alerts(p, [bad] + others)), 1, bad)

    def test_weight_steps(self):
        for weight, body, amount in [("2499", "auto", "14.50"), ("2500", "auto", "22.50"),
                                     ("3499", "auto", "22.50"), ("3500", "auto", "32.50"),
                                     ("3000", "truck", "22.50"), ("3001", "truck", "32.50")]:
            car = u.Vehicle(is_new=True, body=body, weight_lbs=D(weight), financed=False,
                            plate_transfer=False, first_registration=False)
            reg = [l for l in u.preset_for_zip("33765", car, DEAL_DAY).fees
                   if l.key == "registration"][0]
            self.assertEqual(reg.amount, D(amount), (weight, body))

    def test_missing_facts_are_asked_not_assumed(self):
        p = u.preset_for_zip("33765", u.Vehicle(), DEAL_DAY)
        self.assertIsNone(p.fee_total)
        self.assertTrue(any("weight" in x for x in p.problems))
        self.assertTrue(any("new or used" in x for x in p.problems))

    def test_crossing_zip_waits_for_the_clerk(self):
        p = u.preset_for_zip("32008", NEW_FINANCED, DEAL_DAY)
        self.assertIsNone(p.county)
        self.assertTrue(any("Pick the county" in x for x in p.problems))
        picked = u.preset_for_zip("32008", NEW_FINANCED, DEAL_DAY, county="Suwannee")
        self.assertEqual(picked.county, "Suwannee")
        self.assertFalse(any("Pick the county" in x for x in picked.problems))

    def test_period_blocks_outside_dates(self):
        p = u.preset_for_zip("33765", NEW_FINANCED, date(2027, 1, 2))
        self.assertTrue(any("good through 2026-12-31" in x for x in p.problems))


class OtherStatesTest(unittest.TestCase):
    def test_state_without_a_table_says_so(self):
        missing = u.missing_states()
        self.assertNotIn("FL", missing)
        if "MD" in missing:
            p = u.preset_for_zip("21202", NEW_FINANCED, DEAL_DAY)
            self.assertEqual(p.state, "MD")
            self.assertTrue(any("no built-in" in x for x in p.problems))

    def test_state_line_zip_waits_for_the_clerk(self):
        crossing = next(z for z, e in u._zips().items()
                        if len({x.split("|")[0] for x in e}) > 1)
        p = u.preset_for_zip(crossing, NEW_FINANCED, DEAL_DAY)
        self.assertIsNone(p.state)
        self.assertTrue(any("state line" in x for x in p.problems))

    def test_every_shipped_table_loads_and_cites_sources(self):
        for st, table in u.tables().items():
            used = {f.source for f in table.fees}
            self.assertTrue(used <= set(table.sources), st)
            for source in table.sources.values():
                self.assertTrue(source.url.startswith("https://"), st)


class FeeKindsTest(unittest.TestCase):
    """The schedule kinds later states use, on a synthetic table."""

    def table(self, fees):
        return u.StateTable("ZZ", "Test", date(2026, 1, 1), date(2026, 12, 31), {},
                            FLORIDA, D("0.06"), u.LOCAL_RATES_NONE, None, (), {})

    def test_value_percent_and_age(self):
        t = self.table(())
        pct = u.FeeRule("vlf", "Value fee", u.FEE_VALUE, "s", percent=D("0.65"),
                        value_of=u.VALUE_OF_MSRP)
        car = u.Vehicle(msrp=D("31999"), model_year=2024)
        self.assertEqual(u.fee_line(pct, car, DEAL_DAY, t).amount, D("207.99"))
        age = u.FeeRule("age", "Age fee", u.FEE_AGE, "s", schedule={"any": (
            u.Step(D("0"), D("2"), D("150")), u.Step(D("3"), None, D("50")))})
        self.assertEqual(u.fee_line(age, car, DEAL_DAY, t).amount, D("150.00"))
        old = u.Vehicle(model_year=2019)
        self.assertEqual(u.fee_line(age, old, DEAL_DAY, t).amount, D("50.00"))
        self.assertIn("model year", u.fee_line(age, u.Vehicle(), DEAL_DAY, t).problem)

    def test_bad_files_are_refused(self):
        good = json.loads((u.STATES_DIR / "FL.json").read_text(encoding="utf-8"))
        cases = {
            "no source": lambda d: d.update(sources=[]),
            "http link": lambda d: d["sources"][0].update(url="http://x"),
            "overlap": lambda d: d["fees"][-1]["schedule"]["auto"][1].update(low="2400"),
            "unknown unverified": lambda d: d["fees"][0].update(unverified="nope"),
            "bad kind": lambda d: d["fees"][0].update(kind="guess"),
        }
        for label, change in cases.items():
            data = json.loads(json.dumps(good))
            change(data)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "FL.json"
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(u.TableError, msg=label):
                    u.load_table(path)


if __name__ == "__main__":
    unittest.main()


class MarylandTest(unittest.TestCase):
    """Synthetic deals worked by hand from the MVA dealer manual:
    6.5% of the certified price plus the taxable processing fee, less
    the trade-in allowance; the manufacturer's rebate does not reduce it."""

    def setUp(self):
        from dealerpaperwork.models import DealInputs, TradeIn
        from dealerpaperwork.presets import Preset
        from dealerpaperwork.tax_engine import calculate_retail_deal
        self.md = u.tables()["MD"]
        self.preset = Preset(rules=self.md.rules, state_tax_rate=self.md.state_rate,
                             county_surtax_rates={})
        self.calc = calculate_retail_deal
        self.DealInputs, self.TradeIn = DealInputs, TradeIn

    def deal(self, price, fee="0", trade="0"):
        return self.calc(self.DealInputs(
            selling_price=D(price), dealer_fee=D(fee),
            trade=self.TradeIn(allowance=D(trade)) if D(trade) else None),
            preset=self.preset)

    def test_with_trade(self):
        # (30,000 + 500 processing fee - 10,000 trade) x 6.5% = 1,332.50
        self.assertEqual(self.deal("30000", "500", "10000").total_tax, D("1332.50"))

    def test_without_trade(self):
        # (30,000 + 500) x 6.5% = 1,982.50
        self.assertEqual(self.deal("30000", "500").total_tax, D("1982.50"))

    def test_trade_covering_the_price_is_zero(self):
        self.assertEqual(self.deal("8000", "0", "9000").total_tax, D("0.00"))

    def test_fees_and_alerts(self):
        # Title 200 + lien 40 + two-year Class A 3,501-3,700 lb (2 x 125.50) = 491.00
        p = u.preset_for_zip("20878", NEW_FINANCED, DEAL_DAY)
        self.assertEqual((p.state, p.county, p.state_rate), ("MD", "Montgomery", D("0.065")))
        self.assertEqual(p.fee_total, D("491.00"))
        keys = [a.key for a in p.alerts]
        self.assertIn("MD.trade_conditions", keys)
        self.assertIn("MD.registration", keys)
        answers = [u.AlertAnswer(k, u.CONFIRM, "Pat Lee",
                                 next(a.amount for a in p.alerts if a.key == k))
                   for k in keys]
        self.assertEqual(u.open_alerts(p, answers), [])

    def test_lease_is_a_stop(self):
        car = u.Vehicle(is_new=True, body=u.BODY_AUTO, weight_lbs=D("3000"),
                        financed=False, plate_transfer=False, lease=True)
        self.assertTrue(any("lease tax is not built in" in x
                            for x in u.preset_for_zip("20878", car, DEAL_DAY).problems))


class LocalRatesTest(unittest.TestCase):
    def test_florida_county_rate_from_the_decision_32_file(self):
        p = u.preset_for_zip("33765", NEW_FINANCED, DEAL_DAY)
        # Pinellas, calendar 2026 DR-15DSS: 1%.
        self.assertEqual((p.local_area, p.local_rate), ("Pinellas", D("0.01")))
        crossing = u.preset_for_zip("32008", NEW_FINANCED, DEAL_DAY)
        self.assertIsNone(crossing.local_rate)
        self.assertEqual(set(crossing.area_choices),
                         {"Lafayette", "Gilchrist", "Suwannee", "Dixie"})

    def test_state_without_local_tax_is_zero(self):
        p = u.preset_for_zip("20878", NEW_FINANCED, DEAL_DAY)
        self.assertEqual(p.local_rate, D("0"))

    def test_place_rates(self):
        """A synthetic place-rate state, so the format is proven before
        the first real one ships."""
        import shutil
        real = u.DATA_DIR
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "zz_rates.json").write_text(json.dumps({"editions": [
                {"good_from": "2026-10-01", "good_through": "2026-12-31",
                 "source": "Synthetic", "rates_percent": {"Alpha": "2.9", "Beta": "4"}}]}))
            (tmp / "zz_zips.json").write_text(json.dumps(
                {"source": "Synthetic", "zips": {"33765": ["Alpha"], "32008": ["Alpha", "Beta"]}}))
            fl = json.loads((real / "states" / "FL.json").read_text(encoding="utf-8"))
            fl.update(local_rates="place", local_rates_file="zz_rates.json",
                      zip_areas_file="zz_zips.json")
            (tmp / "states").mkdir()
            (tmp / "states" / "FL.json").write_text(json.dumps(fl))
            shutil.copy(real / "us_zip_counties.json", tmp / "us_zip_counties.json")
            shutil.copy(real / "fl_surtax_rates.json", tmp / "fl_surtax_rates.json")
            u.DATA_DIR = tmp
            try:
                table = u.load_table(tmp / "states" / "FL.json")
                one = u.local_rate(table, "Alpha", DEAL_DAY)
                self.assertEqual(one, (D("0.029"), ""))
                self.assertIsNone(u.local_rate(table, "Gamma", DEAL_DAY)[0])
                self.assertIn("No built-in", u.local_rate(table, "Alpha", date(2027, 1, 1))[1])
                self.assertEqual(u._zip_areas("zz_zips.json")["32008"], ("Alpha", "Beta"))
            finally:
                u.DATA_DIR = real
                u._local_editions.cache_clear()
                u._zip_areas.cache_clear()
