"""Kiểm tra phần máy chủ của giao diện: tìm địa danh, dựng YAML từ biểu mẫu, vòng đời một lần chạy (engine giả), API.

    python -m unittest discover -s ui/tests -v
"""
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

UI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(UI))
import helpers as H  # noqa: E402
import jobs as J  # noqa: E402
import server as SV  # noqa: E402
import yaml  # noqa: E402


def form(rows, mode="verify", year=1991):
    return {"mode": mode, "start": {"region": "REG.TAY_NGUYEN", "year": year}, "rows": rows}


ROW_COFFEE = {"year": 1993, "month": "6", "var": "price.coffee", "op": "scale", "value": "1,5", "target": "WORLD"}


class SearchTests(unittest.TestCase):
    def ids(self, q, **kw):
        return [x["id"] for x in H.search_places(q, **kw)]

    def test_diacritics_insensitive(self):
        self.assertEqual(self.ids("tay nguyen")[0], "REG.TAY_NGUYEN")
        self.assertEqual(self.ids("Tây Nguyên")[0], "REG.TAY_NGUYEN")
        self.assertIn("ETH.EDE", self.ids("e de"))
        self.assertIn("ETH.EDE", self.ids("Ê Đê"))

    def test_kinds_and_year(self):
        r = H.search_places("gia lai", kinds=["PROVINCE"], year=1991)
        self.assertEqual([x["id"] for x in r], ["VN.GIA_LAI_KON_TUM"])
        r = H.search_places("gia lai", year=1991)
        valid = {x["id"]: x["valid"] for x in r}
        self.assertTrue(valid["VN.GIA_LAI_KON_TUM"])
        self.assertFalse(valid["VN.GIA_LAI"])

    def test_empty_query_without_kinds(self):
        self.assertEqual(H.search_places(""), [])

    def test_map_info(self):
        r = {x["id"]: x for x in H.search_places("tay nguyen")}
        self.assertIsNotNone(r["REG.TAY_NGUYEN"]["map"])
        self.assertIsNone(H.search_places("nhat ban")[0]["map"])


class DescribeTests(unittest.TestCase):
    def test_describe_compiled(self):
        c = {"interventions": [{"step": 36, "var": "price.coffee", "op": "scale", "value": 1.5}]}
        self.assertEqual(H.describe_compiled(c, 1991), "Giá cà phê thế giới ×1,5 từ 1/1994")
        c["interventions"].append({"step": 12, "var": "policy.land_rights", "op": "set", "value": 0.7})
        c["interventions"].append({"step": 13, "var": "policy.land_rights", "op": "set", "value": 0.8})
        self.assertTrue(H.describe_compiled(c, 1991).endswith("và 1 thay đổi khác"))
        self.assertEqual(H.describe_compiled({"interventions": []}, 1991), "Không nhập gì")

    def test_ops_of_lists_every_operation(self):
        c = {"interventions": [{"step": 40, "var": "policy.land_rights", "op": "set", "value": 0.7},
                               {"step": 36, "var": "price.coffee", "op": "scale", "value": 1.5},
                               {"step": 37, "var": "price.coffee", "op": "add", "value": -2},
                               {"step": 50, "var": "price.coffee", "op": "series"}]}
        ops = H.ops_of(c, 1991)
        self.assertEqual([o["step"] for o in ops], [36, 37, 40, 50])      # theo tháng, đủ mọi thao tác
        self.assertEqual(ops[0], {"step": 36, "month_label": "tháng 1 năm 1994", "text": "Giá cà phê thế giới ×1,5"})
        self.assertEqual(ops[1]["text"], "Giá cà phê thế giới −2")
        self.assertTrue(ops[3]["text"].endswith("theo chuỗi"))
        self.assertEqual(H.ops_of({"interventions": []}, 1991), [])
        # câu mô tả vẫn khớp từng thao tác và không còn ở trong text
        self.assertTrue(H.describe_compiled(c, 1991, limit=9).startswith("Giá cà phê thế giới ×1,5 từ 1/1994"))
        for o in ops:
            self.assertNotIn(" từ ", o["text"])

    def test_run_rows_carry_ops(self):
        for r in H.list_runs():
            self.assertIsInstance(r["ops"], list)
            for o in r["ops"]:
                self.assertEqual(set(o), {"step", "month_label", "text"})
            if r["is_base"]:
                self.assertEqual(r["ops"], [])
            steps = [o["step"] for o in r["ops"]]
            self.assertEqual(steps, sorted(steps))

    def test_run_rows_have_plain_description(self):
        for r in H.list_runs():
            self.assertTrue(r["desc"])
            self.assertNotEqual(r["from_run"], r["id"])

    def test_meta_keeps_lineage(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t, mock.patch.object(H, "UI", Path(t)):
            H.write_meta("abc", {"kind": "branch", "from_run": "parent", "base_run": "b"})
            H.write_meta("abc", {"kind": "branch", "from_run": None, "base_run": None})
            m = H.read_meta("abc")
            self.assertEqual((m["from_run"], m["base_run"]), ("parent", "b"))
            H.write_meta("self", {"from_run": "self"})
            self.assertIsNone(H.read_meta("self").get("from_run"))
            (Path(t) / "runmeta" / "loop.json").write_text(json.dumps({"from_run": "loop"}), encoding="utf-8")
            self.assertIsNone(H.read_meta("loop")["from_run"])


class ScoreWordingTests(unittest.TestCase):
    def test_units_and_labels(self):
        self.assertEqual(H._pp("0,005"), "0,5 điểm %")
        self.assertEqual(H._pp("dưới 0,001"), "dưới 0,1 điểm %")
        self.assertEqual(H._pp("16,1%"), "16,1%")
        secs = [{"title": "x", "text": [], "tables": [
            {"caption": "", "head": ["Biến", "Cấp", "Sai số", "Trong khoảng 80%", "So với giữ nguyên"], "rows": [["Rừng", "Tỉnh", "0,006", "50%", "không có"]]},
            {"caption": "Sai số", "head": ["Biến", "Cấp", "Năm 1"], "rows": [["Rừng", "Tỉnh", "dưới 0,001"]]}]}]
        out = H.polish_score(secs)[0]["tables"]
        self.assertEqual(out[0]["head"][3:], ["Số thật nằm trong dải", "So với đoán giữ nguyên"])
        self.assertEqual(out[0]["rows"][0], ["Rừng", "Tỉnh", "0,6 điểm %", "50%", "—"])
        self.assertEqual(out[1]["rows"][0][2], "dưới 0,1 điểm %")


class NumberTests(unittest.TestCase):
    def test_parse_number(self):
        self.assertEqual(H.parse_number("1,5"), 1.5)
        self.assertEqual(H.parse_number("1.500"), 1500)
        self.assertEqual(H.parse_number("0.2"), 0.2)
        self.assertEqual(H.parse_number("2"), 2)
        self.assertEqual(H.parse_number("1.234,5"), 1234.5)
        for bad in ("abc", "1_000", "1_0,5", "nan", "inf", "1e5", ""):
            with self.assertRaises(ValueError, msg=bad):
                H.parse_number(bad)

    def test_parse_series(self):
        self.assertEqual(H.parse_series("1991: 1,5; 1994-06: 3", "Dòng 1"), [("1991", 1.5), ("1994-06", 3)])
        with self.assertRaises(H.UiError):
            H.parse_series("một hai", "Dòng 1")


class YamlTests(unittest.TestCase):
    def test_build_yaml_roundtrip(self):
        rows = [ROW_COFFEE,
                {"year": 1992, "month": "", "var": "policy.land_rights", "op": "set", "value": "0,7", "target": "REG.TAY_NGUYEN", "duration": "6"},
                {"year": 1991, "var": "price.coffee", "op": "series", "value": "1991: 1,5; 1994: 3", "interp": "linear", "target": "WORLD"},
                {"year": 1991, "var": "flow.aid", "op": "scale", "value": "0,2", "edge_from": "GRP.CMEA", "edge_to": "VN"}]
        text, rowmap, errs = H.build_yaml(form(rows))
        self.assertEqual(errs, [])
        self.assertEqual(rowmap, [1, 2, 3, 4])
        doc = yaml.safe_load(text)
        self.assertEqual(doc["schema"], "wsim-input/0.1")
        self.assertEqual(doc["mode"], "verify")
        self.assertEqual(doc["start"], {"region": "Tây Nguyên", "year": 1991})
        it = doc["interventions"]
        self.assertEqual(it[0]["t"], "1993-06")
        self.assertEqual(it[0]["value"], 1.5)
        self.assertEqual(it[1]["t"], 1992)
        self.assertEqual(it[1]["duration"], 6)
        self.assertEqual(it[2]["value"], {1991: 1.5, 1994: 3})
        self.assertEqual(it[2]["interp"], "linear")
        self.assertEqual(it[3]["edge"], {"from": "Khối SEV", "to": "Việt Nam"})

    def test_missing_fields_are_short_sentences(self):
        text, _, errs = H.build_yaml(form([{"year": 1993, "var": "price.coffee", "op": "scale", "target": "WORLD"}]))
        self.assertEqual(errs, ["Dòng 1: nhập giá trị."])
        _, _, errs = H.build_yaml(form([{"year": 1993, "var": "", "op": "scale"}, dict(ROW_COFFEE, value="x")]))
        self.assertEqual(errs[0], "Dòng 1: chọn biến.")
        self.assertIn("chưa phải số", errs[1])

    def test_blank_rows_are_skipped(self):
        text, rowmap, errs = H.build_yaml(form([{}, ROW_COFFEE]))
        self.assertEqual((rowmap, errs), ([2], []))

    def test_validate_ok_and_compile_error_wording(self):
        v = H.validate_form(form([ROW_COFFEE]))
        self.assertTrue(v["ok"], v["errors"])
        self.assertTrue(v["hash"])
        # chưa nhập giá cà phê thì máy giữ nguyên mức năm trước: nhắc trong "Cần biết"
        v2 = H.validate_form(form([{"year": 1992, "var": "policy.land_rights", "op": "set", "value": "0,7", "target": "Tây Nguyên"}]))
        self.assertTrue(v2["ok"])
        self.assertTrue(any(w.startswith("Giá cà phê") for w in v2["warnings"]))
        # giá trị ngoài khoảng: lỗi bằng tiếng Việt, theo số dòng của biểu mẫu, không lộ mã
        v3 = H.validate_form(form([{}, dict(ROW_COFFEE, op="set", value="900")]))
        self.assertFalse(v3["ok"])
        self.assertTrue(v3["errors"][0].startswith("Dòng 2"), v3["errors"])
        self.assertEqual(v3["errors"][0], "Dòng 2 (Giá cà phê thế giới): chỉ nhận từ 0 đến 50 (USD/kg).")
        for e in v3["errors"]:
            self.assertNotIn("price.coffee", e)
            self.assertNotIn("compile.py", e)
        # thời điểm trước năm bắt đầu
        v4 = H.validate_form(form([dict(ROW_COFFEE, year=1990)]))
        self.assertFalse(v4["ok"])

    def test_no_truth_access(self):
        for name in ("helpers.py", "jobs.py", "server.py"):
            src = (UI / name).read_text(encoding="utf-8")
            self.assertNotIn("/ \"truth\"", src)
            self.assertNotIn("'truth'", src)


class FakeEngine:
    """Thay engine.run: ghi summary giả và in tiến độ như engine thật."""

    def __init__(self, pause_at=None, fail=None, base_pause=None):
        self.summaries, self.calls, self.pause_at, self.fail, self.base_pause = {}, [], pause_at, fail, base_pause

    def read_summary(self, rid):
        return self.summaries.get(rid)

    def __call__(self, args, on_line, job):
        self.calls.append(args)
        if args[1] == "engine.run" or args[1:3] == ["-m", "engine.run"] or "engine.run" in args:
            if self.fail:
                return 1, self.fail
            compiled = args[args.index("engine.run") + 1]
            until = int(args[args.index("--until") + 1])
            rid = "base0000001" if "goc-" in compiled else "branch00001"
            if "goc-" in compiled:
                stop = until if self.base_pause is None else self.base_pause
            else:
                stop = until if self.pause_at is None else self.pause_at
            for m in range(12, stop + 1, 12):
                on_line(f"  Đã chạy tới tháng {m} (tháng 1 năm {1991 + m // 12}).")
            self.summaries[rid] = {"stop_step": stop, "stop_reason": "until" if stop == until else "branch", "until": until,
                                   "snapshot": {"id": "REG.TAY_NGUYEN@1991", "year": 1991}, "unused_levers": [{"var": "flow.aid"}],
                                   "stop_details": {"provinces": ["VN.DAK_LAK"], "p12": [0.26]}}
            line = f"Kết quả ở: runs\\{rid}"
            on_line(line)
            return 0, [line]
        return 0, []


class JobTests(unittest.TestCase):
    def run_job(self, eng, **extra):
        self.metas = []
        mgr = J.JobManager(execute=eng)
        params = {"snapshot_id": "REG.TAY_NGUYEN@1991", "mode": "verify", "runs": 10, "until": 48,
                  "branch_compiled": "inputs/ui/x.compiled.json", "base_run": "hist0000001",
                  "form": {}, "yaml_path": "inputs/ui/x.yaml"}
        params.update(extra)
        with mock.patch.object(H, "read_summary", eng.read_summary), \
                mock.patch.object(H, "write_meta", lambda rid, data: self.metas.append((rid, dict(data)))), \
                mock.patch.object(H, "expected_run_id", lambda *a, **k: None), \
                mock.patch.object(H, "read_json", lambda p: {"hash": "x"}), \
                mock.patch.object(H, "get_compare", lambda *a, **k: {}):
            jid = mgr.start(params, wait=True)
        return mgr.get(jid)

    def test_done(self):
        eng = FakeEngine()
        j = self.run_job(eng)
        self.assertEqual(j["state"], "done", j)
        self.assertEqual(j["result"]["base_run"], "hist0000001")        # so với đầu Tái hiện có sẵn, không chạy lại gì để so
        self.assertEqual(j["result"]["branch_run"], "branch00001")
        self.assertEqual(j["result"]["unused"], ["Viện trợ và vay ưu đãi"])
        self.assertEqual(j["progress"], 1.0)
        self.assertEqual(len(eng.calls), 1)          # chỉ chạy nhánh

    def test_no_base_run_is_refused(self):
        j = self.run_job(FakeEngine(), base_run=None)
        self.assertEqual((j["state"], j["error"]), ("error", "Chưa có Tái hiện để so, hãy chạy Tái hiện trước."))

    def test_pause_at_branch_point(self):
        j = self.run_job(FakeEngine(pause_at=36))
        self.assertEqual(j["state"], "paused")
        p = j["result"]["paused"]
        self.assertEqual(p["step"], 36)
        self.assertEqual((p["min_year"], p["min_month"]), (1994, 1))
        self.assertIn("Đắk Lắk", p["text"])
        self.assertIn("26%", p["text"])
        self.assertNotIn("Anh", p["text"])

    def test_continue_uses_resume(self):
        eng = FakeEngine()
        self.run_job(eng, from_run="branch00001")
        resumed = [a for a in eng.calls if "--resume" in a]
        self.assertEqual(len(resumed), 1)
        self.assertEqual(resumed[0][resumed[0].index("--resume") + 1], "runs/branch00001/checkpoint.npz")

    def test_engine_message_shown_when_plain(self):
        j = self.run_job(FakeEngine(fail=["Số lần chạy phải từ 1 trở lên."]))
        self.assertEqual(j["state"], "error")
        self.assertEqual(j["error"], "Số lần chạy phải từ 1 trở lên.")

    def test_traceback_never_reaches_ui(self):
        j = self.run_job(FakeEngine(fail=["Traceback (most recent call last):", '  File "x.py", line 1', "KeyError: 'a'"]))
        self.assertEqual(j["state"], "error")
        self.assertEqual(j["error"], J.GENERIC_RUN_ERROR)

    def test_resume_into_same_run_is_not_its_own_parent(self):
        self.run_job(FakeEngine(), from_run="branch00001")
        meta = dict(self.metas)["branch00001"]
        self.assertIsNone(meta["from_run"])
        self.run_job(FakeEngine(), from_run="other0000001")
        self.assertEqual(dict(self.metas)["branch00001"]["from_run"], "other0000001")

    def test_auto_resume_limit_says_where_it_stopped(self):
        with mock.patch.object(J, "MAX_AUTO_RESUME", 2):
            j = self.run_job(FakeEngine(pause_at=24), no_base=True)        # Tái hiện chạy liền một mạch, tự qua điểm dừng tới hạn
        self.assertEqual(j["state"], "error")
        self.assertIn("Tái hiện chỉ chạy được tới tháng 1 năm 1993", j["error"])

    def test_only_one_running_job(self):
        mgr = J.JobManager(execute=FakeEngine())
        running = J.Job("run", "x")
        mgr.jobs[running.id] = running
        self.assertTrue(mgr.busy())
        with self.assertRaises(H.UiError) as cm:
            mgr.start({"snapshot_id": "x", "runs": 1, "until": 12})
        self.assertEqual(cm.exception.status, 409)
        running.state = "done"
        self.assertFalse(mgr.busy())

    def test_progress_line_parsing(self):
        self.assertEqual(J._PROGRESS.search("  Đã chạy tới tháng 24 (tháng 1 năm 1993).").group(1), "24")
        self.assertIsNone(J._PROGRESS.search("Đã chạy tới tháng 1 năm 1995 (bước 48) như yêu cầu."))


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = SV.make_server(0)
        cls.port = cls.srv.server_address[1]
        cls.t = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.t.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def post(self, path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_catalog_and_search(self):
        s, d = self.get("/api/catalog")
        self.assertEqual(s, 200)
        ids = {v["id"] for g in d["groups"] for v in g["vars"]}
        self.assertIn("price.coffee", ids)
        s, d = self.get("/api/search?q=tay%20nguyen")
        self.assertEqual(d["items"][0]["id"], "REG.TAY_NGUYEN")

    def test_validate_endpoint(self):
        s, d = self.post("/api/validate", {"form": form([ROW_COFFEE])})
        self.assertTrue(d["ok"])
        self.assertIn("interventions:", d["yaml"])
        s, d = self.post("/api/validate", {"form": form([dict(ROW_COFFEE, value="")])})
        self.assertFalse(d["ok"])
        self.assertEqual(d["errors"], ["Dòng 1: nhập giá trị."])

    def test_errors_are_one_short_sentence(self):
        s, d = self.get("/api/compare?base=../x&branch=y")
        self.assertEqual(s, 404)
        self.assertEqual(d["error"], "Không thấy lần chạy này.")
        s, d = self.get("/api/nope")
        self.assertEqual(s, 404)
        self.assertNotIn("Traceback", json.dumps(d))
        s, d = self.get("/api/job?id=khong-co")
        self.assertEqual(s, 404)

    def test_bad_query_values_give_short_error(self):
        for q in ("/api/search?q=a&limit=x", "/api/search?q=a&year=abc", "/api/status?snapshot=REG.TAY_NGUYEN@1991&runs=x"):
            s, d = self.get(q)
            self.assertEqual(s, 400, q)
            self.assertEqual(d["error"], "Giá trị gửi lên cần là số nguyên.")

    def raw(self, method, path, body=None, headers=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        c.request(method, path, body, headers or {})
        r = c.getresponse()
        data = json.loads(r.read().decode("utf-8"))
        c.close()
        return r.status, data

    def test_post_needs_json_content_type(self):
        s, d = self.raw("POST", "/api/validate", json.dumps({"form": {}}), {"Content-Type": "text/plain"})
        self.assertEqual(s, 415)
        self.assertEqual(d["error"], "Dữ liệu gửi lên cần ở dạng JSON.")
        s, d = self.raw("POST", "/api/validate", json.dumps({"form": form([ROW_COFFEE])}), {"Content-Type": "application/json"})
        self.assertEqual(s, 200)

    def test_host_and_origin_are_checked(self):
        s, d = self.raw("GET", "/api/catalog", None, {"Host": "evil.example:%d" % self.port})
        self.assertEqual(s, 403)
        s, d = self.raw("GET", "/api/catalog", None, {"Host": "127.0.0.1:1"})
        self.assertEqual(s, 403)
        s, d = self.raw("GET", "/api/catalog", None, {"Host": f"localhost:{self.port}"})
        self.assertEqual(s, 200)
        body = json.dumps({"form": form([ROW_COFFEE])})
        s, d = self.raw("POST", "/api/validate", body, {"Content-Type": "application/json", "Origin": "http://evil.example"})
        self.assertEqual(s, 403)
        s, d = self.raw("POST", "/api/validate", body, {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(s, 200)

    def test_static_is_confined(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/..%2fserver.py")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(cm.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
