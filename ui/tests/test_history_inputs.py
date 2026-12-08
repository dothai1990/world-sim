"""Kiểm tra "Theo lịch sử" và "Thông số nhánh gốc" (docs/HISTORY-INPUTS.md).

    python -m pytest ui/tests/test_history_inputs.py -q
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

UI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(UI))
import helpers as H  # noqa: E402
import server as SV  # noqa: E402
import yaml  # noqa: E402

REGION = "REG.TAY_NGUYEN"


def backtest_series(year):
    doc = yaml.safe_load((H.ROOT / "inputs" / f"backtest-{year}.yaml").read_text(encoding="utf-8"))
    it = [i for i in doc["interventions"] if i["var"] == "price.coffee"][0]
    return {str(k): float(v) for k, v in it["value"].items()}


def parse_text(text):
    return {k: float(v.replace(",", ".")) for k, v in (p.split(": ") for p in text.split("; "))}


class FillTests(unittest.TestCase):
    def test_1991_matches_backtest_yaml(self):
        r = H.history_inputs(REGION, 1991, 1998)
        ops = {o["var"]: o for o in r["operations"]}
        self.assertEqual(list(ops), ["price.coffee"])
        o = ops["price.coffee"]
        self.assertEqual((o["op"], o["interp"], o["target"], o["month"], o["year"]), ("series", "linear", "WORLD", "7", 1991))
        self.assertEqual(parse_text(o["value"]), backtest_series(1991))
        self.assertEqual(o["src"], "Số thật · World Bank")

    def test_every_backtest_yaml_is_consistent_with_generator(self):
        for y in (1991, 1993, 1995, 1999):
            want = backtest_series(y)
            last = max(int(k[:4]) for k in want)
            got = parse_text(H.history_series_text(H.history_points("price.coffee", REGION, y, last)))
            self.assertEqual(got, want, f"backtest-{y}")

    def test_operations_and_missing_cover_all_levers(self):
        r = H.history_inputs(REGION, 1991, 1998)
        got = {o["var"] for o in r["operations"]} | {m["var"] for m in r["missing"]}
        self.assertEqual(got, H.supported_levers())
        self.assertEqual(len(got), 7)
        self.assertNotIn("price.coffee", {m["var"] for m in r["missing"]})

    def test_fill_compiles_to_backtest_intervention(self):
        r = H.history_inputs(REGION, 1991, 1998)
        form = {"mode": "verify", "start": {"region": REGION, "year": 1991}, "rows": r["operations"]}
        v = H.validate_form(form)
        self.assertTrue(v["ok"], v["errors"])
        want = H.read_json(H.ROOT / "inputs" / "backtest-1991.compiled.json")["interventions"]
        self.assertEqual(v["compiled"]["interventions"], want)

    def test_until_clamped_and_start_limits(self):
        r = H.history_inputs(REGION, 2003, 2030)
        self.assertEqual(r["until"], H.MAX_YEAR)
        self.assertEqual(max(int(k[:4]) for k in parse_text(r["operations"][0]["value"])), H.MAX_YEAR)
        with self.assertRaises(H.UiError) as ctx:
            H.history_inputs(REGION, 2010, 2012)
        self.assertEqual(ctx.exception.message, "Chọn năm bắt đầu từ 2005 trở về trước.")      # một câu cho mọi nơi
        self.assertEqual(H.catalog_api()["max_year"], H.MAX_YEAR)
        with self.assertRaises(H.UiError) as ctx2:
            SV.api_run({"bai": "bai-x-123456", "form": {"start": {"region": REGION, "year": 2008}}})
        self.assertEqual(ctx2.exception.message, ctx.exception.message)
        with self.assertRaises(H.UiError) as ctx3:
            H.base_params("REG.TAY_NGUYEN@2010")
        self.assertEqual(ctx3.exception.message, ctx.exception.message)
        with self.assertRaises(H.UiError):
            H.history_inputs(REGION, 1995, 1993)
        with self.assertRaises(H.UiError):
            H.history_inputs("", 1991, 1993)

    def test_one_year_series(self):
        r = H.history_inputs(REGION, 1991, 1991)
        self.assertEqual(parse_text(r["operations"][0]["value"]), {"1991-07": 1.0708})
        self.assertTrue(H.validate_form({"mode": "verify", "start": {"region": REGION, "year": 1991}, "rows": r["operations"]})["ok"])

    def test_route(self):
        r = SV.route_get("/api/history_inputs", {"region": [REGION], "year": ["1991"], "until": ["1993"]})
        self.assertEqual(r["until"], 1993)
        self.assertEqual(sorted(parse_text(r["operations"][0]["value"])), ["1991-07", "1992-07", "1993-07"])
        with self.assertRaises(H.UiError):
            SV.route_get("/api/history_inputs", {"region": [REGION], "year": ["2012"]})


class SealingTests(unittest.TestCase):
    def setUp(self):
        import pandas as pd
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "fake.parquet"
        pd.DataFrame({"unit_id": REGION, "year": list(range(2005, 2020)), "value": [float(y) for y in range(2005, 2020)]}).to_parquet(self.path)
        self.pd = pd

    def source(self, exo):
        return {"loader": "truth_annual", "path": str(self.path), "unit_id": "REGION", "target": "REGION", "op": "series",
                "interp": "linear", "exogenous": exo, "tag": "Số thật · thử"}

    def test_non_exogenous_never_gives_sealed_years(self):
        with mock.patch.dict(H.HISTORY_SOURCES, {"policy.land_rights": self.source(False)}), mock.patch.object(H, "MAX_YEAR", 2019):
            pts = H.history_points("policy.land_rights", REGION, 2005, 2015)
            self.assertEqual([y for y, _ in pts], [2005, 2006, 2007, 2008, 2009])
            self.assertEqual(H.history_points("policy.land_rights", REGION, 2010, 2015), [])

    def test_non_exogenous_does_not_even_read_sealed_rows(self):
        seen = []
        real = self.pd.read_parquet

        def spy(*a, **kw):
            df = real(*a, **kw)
            seen.append(int(df["year"].max()) if len(df) else None)
            return df
        with mock.patch.dict(H.HISTORY_SOURCES, {"policy.land_rights": self.source(False)}), mock.patch.object(H, "MAX_YEAR", 2019), \
                mock.patch("pandas.read_parquet", spy):
            H.history_points("policy.land_rights", REGION, 2005, 2015)
        self.assertEqual(seen, [2009])

    def test_exogenous_may_pass_2009_but_never_max_year(self):
        with mock.patch.dict(H.HISTORY_SOURCES, {"policy.land_rights": self.source(True)}), mock.patch.object(H, "MAX_YEAR", 2012):
            pts = H.history_points("policy.land_rights", REGION, 2005, 2019)
            self.assertEqual(pts[-1][0], 2012)

    def test_real_coffee_never_beyond_max_year(self):
        pts = H.history_points("price.coffee", REGION, 1990, 2019)
        self.assertEqual(pts[-1][0], H.MAX_YEAR)
        self.assertEqual(H.history_points("price.coffee", REGION, 2006, 2019), [])

    def test_unknown_lever_has_no_points(self):
        self.assertEqual(H.history_points("shock.drought", REGION, 1991, 1998), [])


class BaseParamsTests(unittest.TestCase):
    def test_lists_all_levers(self):
        r = H.base_params("REG.TAY_NGUYEN@1991")
        ids = {i["var"] for i in r["items"]}
        self.assertEqual(ids, H.supported_levers())
        self.assertEqual(len(ids), 7)
        by = {i["var"]: i for i in r["items"]}
        self.assertEqual(by["price.coffee"]["value"], 1.1808)
        self.assertEqual(by["price.coffee"]["how"], "Giữ nguyên mức năm 1990")
        self.assertEqual(by["policy.land_rights"]["value"], 0.2)
        self.assertEqual(by["policy.minority_support"]["value_text"], "0")
        for i in r["items"]:
            self.assertTrue(i["label"] and i["unit"] and i["how"])
            self.assertFalse(re.search(r"[a-z]+\.[a-z_]+", i["label"] + i["how"]))     # không lộ mã biến
        self.assertEqual(by["price.coffee"]["history"], True)
        self.assertEqual(by["shock.drought"]["history"], False)

    def test_route_and_sealing(self):
        r = SV.route_get("/api/base_params", {"snapshot": ["REG.TAY_NGUYEN@1993"]})
        self.assertEqual({i["var"]: i["value"] for i in r["items"]}["price.coffee"], 0.94)
        with self.assertRaises(H.UiError):
            H.base_params("REG.TAY_NGUYEN@2010")
        with self.assertRaises(H.UiError):
            H.base_params("khong-co@1991")


class LabelTests(unittest.TestCase):
    def rows(self):
        return H.history_inputs(REGION, 1991, 1993)["operations"]

    def form(self, rows, hist=True):
        return {"mode": "verify", "start": {"region": REGION, "year": 1991}, "rows": rows, "history": {"until": 1993} if hist else None}

    def test_flag_kept_only_when_rows_intact(self):
        rows = self.rows()
        self.assertEqual(H.history_flag(self.form(rows), 1993), {"start": 1991, "until": 1993})
        self.assertIsNone(H.history_flag(self.form(rows, hist=False), 1993))
        edited = [dict(rows[0], value="1991-07: 2")]
        self.assertIsNone(H.history_flag(self.form(edited), 1993))
        self.assertIsNone(H.history_flag(self.form(rows), 1995))          # năm kết thúc đổi thì chuỗi cũ không còn khớp
        self.assertEqual(H.history_flag(self.form(rows + [{}, {"var": "", "op": "scale"}]), 1993)["until"], 1993)     # dòng trống chưa chọn gì không làm mất nhãn
        self.assertIsNone(H.history_flag(self.form(rows + [{"var": "shock.drought", "op": "set", "year": 1992, "value": "3"}]), 1993))  # đòn bẩy số thật không phủ: mất nhãn

    def test_flag_dropped_when_user_row_targets_covered_lever(self):
        rows = self.rows()
        covered = {r["var"] for r in rows}
        self.assertIn("price.coffee", covered)
        mine = {"var": "price.coffee", "op": "scale", "year": 1992, "month": "3", "value": "1,1", "target": "WORLD"}
        self.assertIsNone(H.history_flag(self.form(rows + [mine]), 1993))
        # dòng của đòn bẩy khác (số thật không phủ) cũng làm mất nhãn: không còn là thuần lịch sử
        other = {"var": "shock.drought", "op": "set", "year": 1992, "value": "3"}
        self.assertIsNone(H.history_flag(self.form(rows + [other]), 1993))

    def test_flag_never_fails_the_run(self):
        rows = self.rows()
        with mock.patch.object(H, "history_inputs", side_effect=RuntimeError("hỏng đọc parquet")):
            self.assertIsNone(H.history_flag(self.form(rows), 1993))
        with mock.patch.object(H, "history_inputs", side_effect=OSError("không mở được")):
            self.assertIsNone(H.history_flag(self.form(rows), 1993))
        self.assertIsNone(H.history_flag({"history": {"until": 1993}, "start": None, "rows": None}, 1993))

    def test_missing_items_have_plain_help(self):
        r = H.history_inputs(REGION, 1991, 1993)
        self.assertTrue(r["missing"])
        for m in r["missing"]:
            self.assertTrue(m["help"], m["var"])
            self.assertNotIn(m["unit"], m["help"])
            self.assertFalse(re.search(r"[a-z]+\.[a-z_]+", m["help"]))

    def test_desc_prefix(self):
        r = H.history_inputs(REGION, 1991, 1993)
        v = H.validate_form({"mode": "verify", "start": {"region": REGION, "year": 1991}, "rows": r["operations"]})
        comp = v["compiled"]
        s = {"input_hash": comp["hash"], "snapshot": {"year": 1991}}
        with mock.patch.object(H, "compiled_index", lambda: {comp["hash"]: comp}):
            plain = H.run_desc(s, {"kind": "branch", "form": {}})
            hist = H.run_desc(s, {"kind": "branch", "form": {"history": {"until": 1993}}})
            base = H.run_desc(s, {"kind": "base", "form": {"history": {"until": 1993}}})
        self.assertTrue(hist.startswith("Theo lịch sử"))
        self.assertEqual(hist, "Theo lịch sử: " + plain)
        self.assertEqual(base, plain)


if __name__ == "__main__":
    unittest.main()
