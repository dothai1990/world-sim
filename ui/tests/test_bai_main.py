"""Kiểm tra `main` = Lịch sử, nhánh Tái hiện, nhánh "Không nhập gì", file pass và luật chặn rẽ nhánh (SPEC D18a, D18b, D21;
docs/BAI.md §6-§8).

    python -m pytest ui/tests/test_bai_main.py -q

Số thật đọc từ data/truth thật (chỉ các năm trước `sealed_from`); mọi thư mục ghi (bai/, ui/runmeta/, calibration/pass) trỏ vào thư mục tạm.
Một ca thử theo dõi MỌI lần mở file để chắc kho số thật niêm phong không bao giờ bị mở.
"""
import builtins
import io
import json
import os
import shutil
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from test_bai import ApiFixture, REG, TmpRoots, form  # noqa: E402
import bai as B  # noqa: E402
import helpers as H  # noqa: E402
import realdata as RD  # noqa: E402
import server as SV  # noqa: E402

SEAL_FROM, SEAL_TO = 2010, 2019


def good_target(**kw):
    t = {"train": "pass", "joint": "pass", "holdout": "pass", "threshold": 0.05, "metric": "sai số mức", "baselines_beaten": True, "attempts": 1, "ts": 1796700000}
    t.update(kw)
    return t


def all_targets(**kw):
    """File pass phải liệt kê MỌI mục tiêu của Bài (docs/CALIBRATION.md §11a)."""
    return {v: good_target(**kw) for v in B.default_targets()}


def pass_doc(**kw):
    doc = {"pack": "tay-nguyen-ca-phe", "region": REG, "model_fingerprint": "fp1", "targets": all_targets(), "overall": "pass"}
    doc.update(kw)
    return doc


class Spy:
    """Ghi lại mọi đường dẫn mà mã mở hoặc đọc (open, Path.open/read_text/read_bytes, pandas.read_*, pyarrow.parquet.read_table/ParquetFile/read_metadata,
    scandir, listdir)."""

    def __init__(self):
        self.paths = []
        self._ps = []

    def _wrap(self, real):
        def f(path=None, *a, **k):
            self.paths.append(os.fspath(path) if isinstance(path, (str, bytes, os.PathLike)) else str(path))
            return real(path, *a, **k)
        return f

    def __enter__(self):
        import pandas as pd
        import pyarrow.parquet as pq
        spy = self

        def meth(real):
            def f(self_, *a, **k):
                spy.paths.append(str(self_))
                return real(self_, *a, **k)
            return f
        for obj, name in ((builtins, "open"), (io, "open"), (pd, "read_parquet"), (pd, "read_csv"), (pd, "read_json"), (os, "scandir"), (os, "listdir"),
                         (pq, "read_table"), (pq, "read_metadata"), (pq, "read_schema")):             # mở thẳng bằng pyarrow cũng bị ghi lại
            self._ps.append(mock.patch.object(obj, name, self._wrap(getattr(obj, name))))
        real_pf = pq.ParquetFile

        def pf(source, *a, **k):
            spy.paths.append(os.fspath(source) if isinstance(source, (str, bytes, os.PathLike)) else str(source))
            return real_pf(source, *a, **k)
        self._ps.append(mock.patch.object(pq, "ParquetFile", pf))
        for name in ("open", "read_text", "read_bytes"):
            self._ps.append(mock.patch.object(Path, name, meth(getattr(Path, name))))
        for p in self._ps:
            p.start()
        return self

    def __exit__(self, *a):
        for p in self._ps:
            p.stop()

    def sealed_opened(self):
        """Đường dẫn đã mở mà có chữ niêm phong của kho (trừ file cấu hình năm calibration/sealed.yaml)."""
        out = []
        for p in self.paths:
            q = p.replace("\\", "/").lower()
            if "sealed" in q and not q.endswith("sealed.yaml"):
                out.append(p)
        return out


class MainApiTests(TmpRoots):
    """GET /api/bai/<id>/main: số thật trước sealed_from có số, các năm niêm phong chỉ có {year, sealed: true} và không có số."""

    def setUp(self):
        super().setUp()
        self.bai = B.create_bai("Thử số thật", REG, 1991)["id"]

    def target(self, d, var):
        return next(t for t in d["targets"] if t["var"] == var)

    def test_truth_before_seal_has_values_and_sealed_years_have_none(self):
        d = B.main_data(self.bai)
        self.assertEqual((d["sealed_from"], d["sealed_to"], d["last_year"], d["region"], d["start_year"]), (SEAL_FROM, SEAL_TO, SEAL_TO, REG, 1991))
        self.assertEqual([t["var"] for t in d["targets"]], B.default_targets())
        t = self.target(d, "pop.total")
        self.assertEqual({k for k in t}, {"var", "label", "unit", "conf", "source", "scaled", "has_data", "points"})
        self.assertEqual((t["label"], t["has_data"], t["conf"]), ("Số dân", True, "yellow"))
        open_pts = [p for p in t["points"] if not p["holdout"]]
        seal_pts = [p for p in t["points"] if p["holdout"]]
        self.assertTrue(open_pts and all(isinstance(p["value"], float) and p["year"] < SEAL_FROM for p in open_pts))
        self.assertEqual([p["year"] for p in seal_pts], list(range(SEAL_FROM, SEAL_TO + 1)))
        for p in seal_pts:
            self.assertEqual(set(p), {"year", "value", "holdout"})
            self.assertIsNone(p["value"])
        self.assertEqual(max(p["year"] for p in open_pts), SEAL_FROM - 1)
        # cấp vùng, một nguồn; số dân theo HYDE; số chỉ có cấp cả nước được quy về vùng và đánh dấu
        self.assertEqual(t["source"], "HYDE 3.2.1 popc")
        cof = self.target(d, "land.coffee_ha")
        self.assertTrue(cof["scaled"] and cof["conf"] == "grey" and cof["has_data"])
        # chỉ số chưa có số thật: không có điểm, không bịa năm niêm phong
        for var in ("pop.kinh_share", "hidden.tension", "econ.coffee_income"):
            t = self.target(d, var)
            self.assertEqual((t["has_data"], t["points"], t["conf"]), (False, [], None))

    def test_no_value_leaks_for_sealed_years_in_the_json_text(self):
        d = B.main_data(self.bai)
        for t in d["targets"]:
            for p in t["points"]:
                if p["year"] >= SEAL_FROM:
                    self.assertTrue(p["holdout"] and p["value"] is None, (t["var"], p))
        text = json.dumps(d)
        self.assertNotIn("NaN", text)

    def test_respects_sealed_from_in_config(self):
        from scoring import data as D
        cfg = self.tmp / "sealed.yaml"
        cfg.write_text("sealed_from: 2005\nsealed_to: 2012\n", encoding="utf-8")
        with mock.patch.object(D, "HOLDOUT_CONFIG", cfg):
            d = B.main_data(self.bai)
        t = self.target(d, "land.forest_frac")
        self.assertEqual((d["sealed_from"], d["last_year"]), (2005, 2012))
        self.assertEqual(max(p["year"] for p in t["points"] if not p["holdout"]), 2004)
        self.assertTrue(all(p["value"] is None for p in t["points"] if p["year"] >= 2005))
        self.assertEqual([p["year"] for p in t["points"] if p["holdout"]], list(range(2005, 2013)))
        # thiếu cấu hình thì báo lỗi, không đoán
        with mock.patch.object(D, "HOLDOUT_CONFIG", self.tmp / "khong-co.yaml"):
            with self.assertRaises(H.UiError):
                B.main_data(self.bai)

    def test_sealed_store_is_never_opened(self):
        with Spy() as spy:
            d = B.main_data(self.bai)
            SV.route_get(f"/api/bai/{self.bai}/main", {})
        self.assertTrue(any(p.replace("\\", "/").endswith("data/truth/pop.total.parquet") for p in spy.paths), "spy không thấy việc đọc số thật")
        self.assertTrue(any(p.replace("\\", "/").endswith("calibration/sealed.yaml") for p in spy.paths))
        self.assertEqual(spy.sealed_opened(), [])
        self.assertTrue(d["targets"])

    def test_spy_catches_direct_pyarrow_and_pandas_opens(self):
        """Chính con theo dõi phải thấy việc đọc thẳng bằng pyarrow và pandas, nếu không test "không mở kho niêm phong" chỉ là hình thức."""
        import pandas as pd
        import pyarrow.parquet as pq
        f = self.tmp / "sealed" / "truth" / "x.parquet"
        f.parent.mkdir(parents=True)
        pd.DataFrame({"a": [1]}).to_parquet(f)
        for call in (lambda: pq.read_table(f), lambda: pd.read_parquet(f), lambda: pq.ParquetFile(f), lambda: pq.read_metadata(f)):
            with Spy() as spy:
                call()
            self.assertTrue(spy.sealed_opened())

    def test_http_endpoint(self):
        srv = SV.make_server(0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/bai/{self.bai}/main", timeout=30) as r:
                d = json.loads(r.read().decode("utf-8"))
            self.assertEqual(d["sealed_from"], SEAL_FROM)
            self.assertEqual(self.target(d, "pop.total")["points"][-1], {"year": SEAL_TO, "value": None, "holdout": True})
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/bai/khong-co-123456/main", timeout=30)
            self.assertEqual(cm.exception.code, 404)
        finally:
            srv.shutdown()
            srv.server_close()


class NeverOpensSealedStoreTests(ApiFixture):
    """Mọi đường GET dưới /api/bai/* và /api/pass (không chỉ main_line) không bao giờ mở kho số thật niêm phong, kể cả bằng pyarrow."""

    def test_every_get_route_never_opens_the_sealed_store(self):
        i, hist, hh = self.mk_bai()
        routes = [("/api/bai", {}), (f"/api/bai/{i}", {}), (f"/api/bai/{i}/main", {}), (f"/api/bai/{i}/fork", {"branch": [hist], "step": ["12"]}),
                  (f"/api/bai/{i}/fork", {"branch": [hist]}), (f"/api/bai/{i}/fork", {"branch": [hist], "step": ["12"], "dev": ["1"]}),
                  ("/api/pass", {"pack": ["tay-nguyen-ca-phe"], "region": [REG]})]
        with mock.patch.object(B, "DEV", True):
            for path, q in routes:
                with Spy() as spy:
                    try:
                        SV.route_get(path, q)
                    except H.UiError:
                        pass                                                         # từ chối (chưa pass...) cũng không được mở kho
                self.assertEqual(spy.sealed_opened(), [], path)
                self.assertTrue(spy.paths, f"spy không thấy việc đọc nào ở {path}")


class PassFileTests(TmpRoots):
    """calibration/pass/<gói>/<vùng>.json: chỉ bước chấm kiểm tra giữ lại ghi; ở đây kiểm tra định dạng và đọc."""

    def setUp(self):
        super().setUp()
        self.root = self.tmp / "pass"
        self.pp = mock.patch.object(RD, "PASS_ROOT", self.root)
        self.pp.start()
        self.fp = mock.patch.object(H, "fingerprint", lambda: "fp1")
        self.fp.start()

    def tearDown(self):
        self.fp.stop()
        self.pp.stop()
        super().tearDown()

    def write(self, doc, pack="tay-nguyen-ca-phe", region=REG):
        p = self.root / pack / f"{region}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc), encoding="utf-8")

    def test_missing_file_is_all_pending(self):
        r = RD.read_pass("tay-nguyen-ca-phe", REG, B.default_targets())
        self.assertEqual((r["overall"], r["exists"], r["invalid"]), ("pending", False, []))
        self.assertEqual(set(r["targets"]), set(B.default_targets()))
        for t in r["targets"].values():
            self.assertEqual((t["train"], t["joint"], t["holdout"], t["baselines_beaten"], t["attempts"]), (None, None, None, False, 0))

    def test_today_nothing_has_passed(self):
        """Thư mục thật calibration/pass chưa có file nào (chỉ bước chấm kiểm tra mới ghi): mọi (gói, vùng) đang chờ."""
        self.pp.stop()
        try:
            self.assertFalse(any((H.ROOT / "calibration" / "pass").glob("**/*.json")) if (H.ROOT / "calibration" / "pass").exists() else False)
            self.assertEqual(RD.read_pass("tay-nguyen-ca-phe", REG, B.default_targets())["overall"], "pending")
        finally:
            self.pp.start()

    def test_valid_file_roundtrip(self):
        self.write(pass_doc())
        self.assertEqual(RD.validate_pass_doc(pass_doc(), "tay-nguyen-ca-phe", REG), [])
        r = RD.read_pass("tay-nguyen-ca-phe", REG, B.default_targets())
        self.assertEqual((r["overall"], r["exists"], r["stale"], r["reason"], r["targets"]["pop.total"]["holdout"]), ("pass", True, False, None, "pass"))
        self.assertEqual((r["targets"]["pop.total"]["mark"], r["targets"]["pop.total"]["label"]), ("đạt", "Số dân"))

    def test_overall_is_computed_over_the_bai_targets_and_every_one_must_pass(self):
        ids = B.default_targets()
        # file chỉ liệt kê hai mục tiêu (dù cả hai pass và file tự ghi overall pass): Bài còn mục tiêu khác chưa chấm -> pending
        two = {"pop.total": good_target(), "land.forest_frac": good_target()}
        self.write(pass_doc(targets=two))
        r = RD.read_pass("tay-nguyen-ca-phe", REG, ids)
        self.assertEqual((r["overall"], r["stale"], r["exists"]), ("pending", False, True))
        self.assertEqual([v for v in ids if r["targets"][v]["mark"] == "đạt"], ["pop.total", "land.forest_frac"])
        self.assertEqual(r["targets"]["pop.kinh_share"]["mark"], "chưa")                # thiếu mục tiêu = chưa chấm
        self.assertEqual(RD.read_pass("tay-nguyen-ca-phe", REG, ["pop.total", "land.forest_frac"])["overall"], "pass")      # Bài chỉ theo dõi hai chỉ số đó
        # một mục tiêu chưa qua giữ lại: pending; trượt ở giữ lại: fail
        t = all_targets()
        t["pop.total"] = good_target(holdout=None)
        self.write(pass_doc(targets=t, overall="pending"))
        self.assertEqual(RD.read_pass("tay-nguyen-ca-phe", REG, ids)["overall"], "pending")
        t["pop.total"] = good_target(holdout="fail")
        self.write(pass_doc(targets=t, overall="fail"))
        r = RD.read_pass("tay-nguyen-ca-phe", REG, ids)
        self.assertEqual((r["overall"], r["targets"]["pop.total"]["mark"]), ("fail", "trượt"))
        self.assertEqual(RD.compute_overall({"a": good_target()}, ["a", "b"]), "pending")          # mục tiêu của Bài thiếu trong file
        self.assertEqual(RD.compute_overall({"a": good_target(), "b": good_target(holdout="fail")}, ["a"]), "pass")
        self.assertEqual(RD.compute_overall({"a": good_target()}, ["a"]), "pass")

    def test_pass_needs_both_fingerprints_present_and_equal(self):
        ids = B.default_targets()
        for file_fp, cur in (("fp1", "fp1"),):
            self.write(pass_doc(model_fingerprint=file_fp))
            self.assertEqual(RD.read_pass("tay-nguyen-ca-phe", REG, ids)["overall"], "pass")
        for file_fp, cur in (("fp1", "fp2"), (None, "fp1"), ("fp1", None), (None, None), ("", "fp1")):
            self.write(pass_doc(model_fingerprint=file_fp))
            with mock.patch.object(H, "fingerprint", lambda cur=cur: cur):
                r = RD.read_pass("tay-nguyen-ca-phe", REG, ids)
            self.assertEqual((r["overall"], r["stale"], r["reason"]), ("pending", True, "Mô hình đã đổi, cần chấm lại."), (file_fp, cur))
        doc = pass_doc()
        del doc["model_fingerprint"]
        self.write(doc)
        self.assertTrue(RD.read_pass("tay-nguyen-ca-phe", REG, ids)["stale"])               # thiếu khoá cũng là lệch

    def test_schema_validation_rejects_bad_files(self):
        def errs(**kw):
            return RD.validate_pass_doc(pass_doc(**kw), "tay-nguyen-ca-phe", REG)
        bad_t = lambda **kw: {"targets": {"pop.total": good_target(**kw)}, "overall": "pending"}  # noqa: E731
        self.assertEqual(RD.validate_pass_doc([], None, None), ["File pass không phải một đối tượng JSON."])
        self.assertTrue(errs(pack="goi-khac"))                                          # pack không khớp đường dẫn
        self.assertTrue(errs(region="REG.KHAC"))
        self.assertTrue(errs(targets="x"))
        self.assertTrue(errs(overall="xong"))
        self.assertTrue(errs(model_fingerprint=5))
        self.assertTrue(errs(**bad_t(train="ok")))                                      # giai đoạn chỉ pass/fail/null
        self.assertTrue(errs(**bad_t(threshold=-1)))
        self.assertTrue(errs(**bad_t(threshold=True)))
        self.assertTrue(errs(**bad_t(attempts=-1)))
        self.assertTrue(errs(**bad_t(attempts=1.5)))
        self.assertTrue(errs(**bad_t(baselines_beaten="có")))
        self.assertTrue(errs(**bad_t(metric=3)))
        self.assertTrue(errs(**bad_t(train=None)))                                      # chấm giữ lại chỉ khi huấn luyện đã pass
        self.assertTrue(errs(**bad_t(baselines_beaten=False)))                          # pass phải thắng hai cách đoán ngây thơ
        incomplete = good_target()
        del incomplete["joint"]
        self.assertTrue(errs(targets={"pop.total": incomplete}, overall="pending"))
        # overall phải khớp: một mục tiêu chưa chấm thì không thể là pass; trượt ở phần giữ lại là fail
        self.assertTrue(errs(targets={"pop.total": good_target(holdout=None)}))
        self.assertEqual(errs(targets={"pop.total": good_target(holdout=None)}, overall="pending"), [])
        self.assertEqual(errs(targets={"pop.total": good_target(holdout="fail")}, overall="fail"), [])
        self.assertTrue(errs(targets={"pop.total": good_target(holdout="fail")}, overall="pass"))

    def test_compute_overall(self):
        self.assertEqual(RD.compute_overall({}), "pending")
        self.assertEqual(RD.compute_overall({"a": good_target()}), "pass")
        self.assertEqual(RD.compute_overall({"a": good_target(), "b": good_target(holdout=None)}), "pending")
        self.assertEqual(RD.compute_overall({"a": good_target(), "b": good_target(holdout="fail")}), "fail")
        self.assertEqual(RD.compute_overall({"a": good_target(joint="fail", holdout=None)}), "pending")      # trượt ở giai đoạn train/joint: còn train tiếp
        self.assertEqual(RD.target_mark(good_target()), "đạt")
        self.assertEqual((RD.target_mark(good_target(holdout="fail")), RD.target_mark(good_target(holdout=None)), RD.target_mark(RD.blank_target())), ("trượt", "chưa", "chưa"))

    def test_invalid_stale_and_unreadable_files_are_pending(self):
        self.write(pass_doc(overall="pending"))                                         # overall không khớp mục tiêu
        r = RD.read_pass("tay-nguyen-ca-phe", REG)
        self.assertEqual((r["overall"], bool(r["invalid"])), ("pending", True))
        self.write(pass_doc(model_fingerprint="fp-cu"))                                 # mô hình đã đổi sau lần chấm
        r = RD.read_pass("tay-nguyen-ca-phe", REG, B.default_targets())
        self.assertEqual((r["overall"], r["stale"]), ("pending", True))
        (self.root / "tay-nguyen-ca-phe" / f"{REG}.json").write_text("{hỏng", encoding="utf-8")
        self.assertEqual(RD.read_pass("tay-nguyen-ca-phe", REG)["overall"], "pending")

    def test_names_cannot_escape_the_pass_folder(self):
        for pack, region in [("..", REG), ("tay-nguyen-ca-phe", "../x"), ("a/b", REG), ("x", "a\\b"), ("", REG), ("x", ""), (".x", REG), ("x", "..")]:
            with self.assertRaises(H.UiError, msg=(pack, region)):
                RD.read_pass(pack, region)

    def test_api_pass_route(self):
        self.write(pass_doc())
        d = SV.route_get("/api/pass", {"pack": ["tay-nguyen-ca-phe"], "region": [REG]})
        self.assertEqual(d["overall"], "pass")
        d = SV.route_get("/api/pass", {"pack": ["tay-nguyen-ca-phe"], "region": ["REG.KHAC"]})                # thiếu file: chờ
        self.assertEqual((d["overall"], d["exists"]), ("pending", False))
        with self.assertRaises(H.UiError):
            SV.route_get("/api/pass", {"pack": ["../x"], "region": [REG]})
        self.assertEqual(B.pass_status({"pack": "tay-nguyen-ca-phe", "scope": [REG], "targets": ["pop.total"]})["overall"], "pass")
        self.write(pass_doc(targets={"pop.total": good_target()}))                      # file thiếu mục tiêu của Bài: pending
        self.assertEqual(SV.route_get("/api/pass", {"pack": ["tay-nguyen-ca-phe"], "region": [REG]})["overall"], "pending")


def v1_bai(root, bai_id="tay-nguyen-bat-dau-1991-aaaaaa", main_head="b0", extra=None):
    """Một Bài bản 0.1 trên đĩa: main có lần chạy gốc, hai nhánh thường và (tuỳ chọn) các nhánh "Theo lịch sử"."""
    d = root / bai_id
    d.mkdir(parents=True)
    bai = {"schema": "wsim-bai/0.1", "id": bai_id, "name": "Tây Nguyên · bắt đầu 1991", "scope": [REG], "start_year": 1991, "snapshots": {REG: f"{REG}@1991"},
           "mode": "verify", "created": 100.0, "archived": False, "pack": "tay-nguyen-ca-phe", "targets": ["pop.total"]}

    def br(name, head, fork_step=0, parent="main"):
        return {"name": name, "head": head, "base": main_head, "fork_run": None, "fork_step": fork_step, "parent": parent, "created": 110.0, "hidden": False}
    branches = {"main": {"name": "Không nhập gì", "head": main_head, "base": None, "fork_run": None, "fork_step": None, "parent": None, "created": 100.0, "hidden": False},
                "r-x1": br("Cà phê ×1,3", "x1", 24), "r-x2": br("Tự do đi lại", "x2", 36)}
    branches.update(extra or {})
    (d / "bai.json").write_text(json.dumps(bai), encoding="utf-8")
    (d / "refs.json").write_text(json.dumps({"branches": branches, "main": "main"}), encoding="utf-8")
    (d / "log.jsonl").write_text(json.dumps({"ts": 100.0, "op": "create_bai", "branch": None, "run": None, "detail": {}}) + "\n", encoding="utf-8")
    return bai_id


def v2_bai(root, bai_id="tay-nguyen-bat-dau-1991-bbbbbb"):
    """Một Bài bản 0.2 trên đĩa (trước D18c): main tên "Lịch sử thật", nhánh mốc "Không nhập gì" (refs.baseline), "Mô phỏng lịch sử", một nhánh
    "Gốc (lần chạy khác)", một nhánh của người dùng và một nhánh rẽ từ nhánh mô phỏng lịch sử."""
    d = root / bai_id
    d.mkdir(parents=True)
    bai = {"schema": "wsim-bai/0.2", "id": bai_id, "name": "Tây Nguyên · bắt đầu 1991", "scope": [REG], "start_year": 1991, "snapshots": {REG: f"{REG}@1991"},
           "mode": "verify", "created": 100.0, "archived": False, "pack": "tay-nguyen-ca-phe", "targets": ["pop.total"]}

    def br(name, head, parent="main", hidden=False):
        return {"name": name, "head": head, "base": None, "fork_run": None, "fork_step": 0, "parent": parent, "created": 110.0, "hidden": hidden}
    branches = {"main": {"name": "Lịch sử thật", "kind": "history", "head": None, "base": None, "fork_run": None, "fork_step": None, "parent": None, "created": 100.0, "hidden": False},
                "khong-nhap-gi": br("Không nhập gì", "b0"), "r-h": br("Mô phỏng lịch sử", "h1"), "r-g": br("Gốc (lần chạy khác)", "g1", "khong-nhap-gi"),
                "r-mine": br("Của tôi", "m1", "khong-nhap-gi"), "r-kid": br("Nếu giá cà phê ×1,5 · từ 1993", "k1", "r-h")}
    (d / "bai.json").write_text(json.dumps(bai), encoding="utf-8")
    (d / "refs.json").write_text(json.dumps({"branches": branches, "main": "main", "history_branch": "r-h", "baseline": "khong-nhap-gi"}), encoding="utf-8")
    (d / "log.jsonl").write_text(json.dumps({"ts": 100.0, "op": "create_bai", "branch": None, "run": None, "detail": {}}) + "\n", encoding="utf-8")
    return bai_id


class MigrateV2Tests(TmpRoots):
    """Nâng Bài cũ (0.1, 0.2) lên bản hiện hành: main "Lịch sử", Tái hiện, không còn nhánh mốc; "Không nhập gì" thành nhánh thường đã ẩn (SPEC D18c)."""

    ROWS = {"h-old": {"stop_step": 120, "ts": 500, "runs": 30}, "h-long": {"stop_step": 180, "ts": 400, "runs": 30}, "h-new": {"stop_step": 180, "ts": 600, "runs": 10},
            "h-newer": {"stop_step": 180, "ts": 700, "runs": 30},
            "h-fork": {"stop_step": 200, "ts": 900, "runs": 30}, "h-extra": {"stop_step": 200, "ts": 900, "runs": 30}, "h-part": {"stop_step": 200, "ts": 900, "runs": 30}}

    def setUp(self):
        super().setUp()
        rows = self.ROWS
        self.pr = mock.patch.object(H, "run_row", lambda d: dict({"id": d.name, "desc": "Thử", "stop_step": 60, "ts": 1, "year": 1991, "snapshot": f"{REG}@1991", "ops": [],
                                                                  "runs": 30, "until": 36}, **rows.get(d.name, {})))
        self.pr.start()
        real = B.history_form(REG, 1991, 1993)["rows"]
        self.assertTrue(real)                                                           # số thật cho vùng này có thật
        extra = {"var": "shock.drought", "op": "set", "year": 1992, "month": "1", "value": "3", "target": REG}
        forms = {h: {"mode": "verify", "rows": real} for h in self.ROWS}
        forms["h-extra"] = {"mode": "verify", "rows": real + [extra]}                  # có thêm một đòn bẩy ngoài số thật
        forms["h-part"] = {"mode": "verify", "rows": real[:-1]}                        # thiếu một dòng số thật
        self.pf = mock.patch.object(B, "branch_form", lambda r: forms.get(r))
        self.pf.start()

    def tearDown(self):
        self.pf.stop()
        self.pr.stop()
        super().tearDown()

    def baks(self):
        return sorted(p for p in self.tmp.iterdir() if p.name.startswith("bai.bak-"))

    def state(self, bai_id):
        d = B.BAI_ROOT / bai_id
        return json.loads((d / "bai.json").read_text(encoding="utf-8")), json.loads((d / "refs.json").read_text(encoding="utf-8"))

    def hist(self, name, head, fork_step=0, fork_run=None):
        return {"name": name, "head": head, "base": "b0", "fork_run": fork_run, "fork_step": fork_step, "parent": "main", "created": 120.0, "hidden": False}

    def log_rows(self, i):
        return sorted((e["op"], e["branch"], e["run"]) for e in B.read_log(i) if e["op"] != "migrate_v2")

    def test_old_main_becomes_a_hidden_ordinary_branch_and_data_main_is_added(self):
        i = v1_bai(B.BAI_ROOT)
        before = {p.name: p.read_bytes() for p in (B.BAI_ROOT / i).iterdir()}
        s = B.migrate_v2()
        self.assertEqual((s["bai_migrated"], s["legacy_hidden"], s["history_found"]), (1, 1, 0))
        bai, refs = self.state(i)
        self.assertEqual(bai["schema"], "wsim-bai/0.3")
        m = refs["branches"]["main"]
        self.assertEqual((m["name"], m["kind"], m["head"], m["base"]), ("Lịch sử", "history", None, None))     # main là số thật: không còn lần chạy
        self.assertNotIn("baseline", refs)                                              # D18c: không còn nhánh mốc
        old = refs["branches"]["khong-nhap-gi"]
        self.assertEqual((old["name"], old["head"], old["parent"], old["hidden"]), ("Không nhập gì", "b0", "main", True))      # nhánh thường đã ẩn, không xoá
        self.assertIsNone(refs["history_branch"])                                       # không có nhánh Tái hiện cũ: để trống, menu cho chạy
        self.assertEqual({k: refs["branches"][k]["parent"] for k in ("r-x1", "r-x2")}, {"r-x1": "khong-nhap-gi", "r-x2": "khong-nhap-gi"})   # nhánh cũ rẽ từ lần chạy gốc
        self.assertEqual(B.known_runs(i), {"b0", "x1", "x2"})                           # không lần chạy nào mất
        (bak,) = self.baks()                                                            # sao lưu trước khi sửa: bản sao giống hệt bản cũ
        self.assertEqual({p.name: p.read_bytes() for p in (bak / i).iterdir()}, before)
        ops = [e["op"] for e in B.read_log(i)]
        self.assertEqual((ops[0], ops[-1]), ("create_bai", "migrate_v2"))
        self.assertIn("hide", ops)
        g = B.get_bai(i)
        self.assertEqual({b["id"]: b["role"] for b in g["branches"]}, {"main": "main", "khong-nhap-gi": None, "r-x1": None, "r-x2": None})
        self.assertEqual({b["id"]: b["compare_reason"] for b in g["branches"] if b["id"] != "main"}, {k: B.LEGACY_COMPARE_MSG for k in ("khong-nhap-gi", "r-x1", "r-x2")})

    def test_history_branch_must_be_pure_real_data_from_the_start_then_longest_then_larger_R_then_newest(self):
        extra = {"r-h-old": self.hist("a", "h-old"), "r-h-long": self.hist("b", "h-long"), "r-h-new": self.hist("c", "h-new"), "r-h-newer": self.hist("d", "h-newer"),
                 "r-h-fork": self.hist("e", "h-fork", fork_step=6),                    # rẽ ở tháng 6: không phải chạy từ đầu
                 "r-h-forkrun": self.hist("f", "h-fork", fork_run="b0"),               # rẽ từ một lần chạy
                 "r-h-extra": self.hist("g", "h-extra"),                               # thêm đòn bẩy ngoài số thật
                 "r-h-part": self.hist("h", "h-part")}                                 # thiếu dòng số thật
        i = v1_bai(B.BAI_ROOT, extra=extra)
        s = B.migrate_v2()
        self.assertEqual(s["history_found"], 1)
        bai, refs = self.state(i)
        self.assertEqual(refs["history_branch"], "r-h-newer")                           # xa nhất (180), hoà thì R lớn hơn (30, loại h-new có R 10), hoà nữa thì mới nhất
        h = refs["branches"]["r-h-newer"]
        self.assertEqual((h["name"], h["parent"], h["fork_run"], h["fork_step"]), ("Tái hiện", "main", None, 0))
        self.assertEqual(refs["branches"]["r-h-long"]["name"], "b")                    # các nhánh còn lại là nhánh thường
        self.assertEqual(B.get_bai(i)["history_head"], "h-newer")
        for k in ("r-h-fork", "r-h-forkrun", "r-h-extra", "r-h-part"):                  # dù chạy xa hơn (200), không đủ điều kiện
            self.assertNotEqual(refs["history_branch"], k)

    def test_no_qualifying_branch_means_no_history_branch(self):
        i = v1_bai(B.BAI_ROOT, extra={"r-h-extra": self.hist("g", "h-extra"), "r-h-fork": self.hist("e", "h-fork", fork_step=6)})
        self.assertEqual(B.migrate_v2()["history_found"], 0)
        self.assertIsNone(self.state(i)[1]["history_branch"])

    def test_bai_with_run_less_main_gets_no_legacy_branch_and_no_history(self):
        i = v1_bai(B.BAI_ROOT, main_head=None)                                          # Bài 1990: main chưa từng có lần chạy
        B.migrate_v2()
        bai, refs = self.state(i)
        self.assertEqual((bai["schema"], refs["history_branch"], refs["branches"]["main"]["head"]), ("wsim-bai/0.3", None, None))
        self.assertNotIn("baseline", refs)
        self.assertEqual(refs["branches"]["r-x1"]["parent"], "main")                    # không có nhánh gốc cũ: rẽ từ main ở đầu

    def test_v2_data_loses_baseline_and_legacy_names_are_hidden_not_deleted(self):
        i = v2_bai(B.BAI_ROOT)
        s = B.migrate_v2()
        self.assertEqual((s["bai_migrated"], s["legacy_hidden"]), (1, 2))
        bai, refs = self.state(i)
        br = refs["branches"]
        self.assertEqual((bai["schema"], "baseline" in refs, refs["history_branch"]), ("wsim-bai/0.3", False, "r-h"))
        self.assertEqual((br["main"]["name"], br["r-h"]["name"]), ("Lịch sử", "Tái hiện"))
        self.assertEqual((br["khong-nhap-gi"]["hidden"], br["r-g"]["hidden"]), (True, True))        # ẩn, không xoá
        self.assertEqual((br["r-mine"]["hidden"], br["r-kid"]["hidden"], br["r-kid"]["name"]), (False, False, "Nếu giá cà phê ×1,5 · từ 1993"))      # nhánh của người dùng giữ nguyên
        self.assertEqual({k: v["head"] for k, v in br.items() if k != "main"}, {"khong-nhap-gi": "b0", "r-h": "h1", "r-g": "g1", "r-mine": "m1", "r-kid": "k1"})   # không mất lần chạy
        g = B.get_bai(i)
        cb = {b["id"]: (b["compare_base"], b["compare_reason"]) for b in g["branches"]}
        self.assertEqual(cb["r-mine"], (None, B.LEGACY_COMPARE_MSG))                    # nhánh cũ ngoài dòng Tái hiện: không so được
        self.assertEqual(cb["r-h"], (None, None))
        # người dùng hiện lại một nhánh rồi chạy lại: không bị ẩn lần nữa, không sao lưu thêm
        B.unhide(i, "r-g")
        tree = {str(p.relative_to(B.BAI_ROOT)): p.read_bytes() for p in B.BAI_ROOT.rglob("*") if p.is_file()}
        self.assertEqual(B.migrate_v2(), {"bai_migrated": 0, "legacy_hidden": 0, "history_found": 0, "backup": None})
        self.assertEqual({str(p.relative_to(B.BAI_ROOT)): p.read_bytes() for p in B.BAI_ROOT.rglob("*") if p.is_file()}, tree)
        self.assertFalse(self.state(i)[1]["branches"]["r-g"]["hidden"])

    def test_idempotent(self):
        i = v1_bai(B.BAI_ROOT, extra={"r-h-new": self.hist("c", "h-new")})
        B.migrate_v2()
        tree = {str(p.relative_to(B.BAI_ROOT)): p.read_bytes() for p in B.BAI_ROOT.rglob("*") if p.is_file()}
        s = B.migrate_v2()
        self.assertEqual(s, {"bai_migrated": 0, "legacy_hidden": 0, "history_found": 0, "backup": None})
        self.assertEqual({str(p.relative_to(B.BAI_ROOT)): p.read_bytes() for p in B.BAI_ROOT.rglob("*") if p.is_file()}, tree)
        self.assertEqual(len(self.baks()), 1)                                           # không sao lưu thêm khi không có gì để làm
        B.rename(i, "Của tôi", "r-x1")                                                  # người dùng đã đổi tên nhánh thường: lần chạy lại không đè
        B.migrate_v2()
        self.assertEqual(self.state(i)[1]["branches"]["r-x1"]["name"], "Của tôi")

    def test_crash_at_any_write_then_rerun_gives_same_refs_and_the_same_log(self):
        """Dừng ở bất kỳ lần ghi nào (refs, bai.json, từng dòng log) rồi chạy lại: refs giống hệt, và log đủ đúng các dòng (log dựng lại được, không trùng)."""
        for make in (lambda r: v1_bai(r, extra={"r-h-new": self.hist("c", "h-new")}), v2_bai):
            if B.BAI_ROOT.exists():
                shutil.rmtree(B.BAI_ROOT)
            i = make(B.BAI_ROOT)
            B.migrate_v2()
            want, want_log = self.state(i), self.log_rows(i)
            self.assertTrue(want_log)
            for target, label in ((H, "write_json_atomic"), (B, "_log")):
                for n in range(1, 12):
                    for d in (B.BAI_ROOT, *self.baks()):
                        shutil.rmtree(d)
                    make(B.BAI_ROOT)
                    real = getattr(target, label)
                    count = {"n": 0}

                    def boom(*a, **k):
                        count["n"] += 1
                        if count["n"] == n:
                            raise OSError(f"hỏng giữa chừng ({label} lần {n})")
                        return real(*a, **k)

                    with mock.patch.object(target, label, boom):
                        try:
                            B.migrate_v2()
                        except OSError:
                            pass
                    B.migrate_v2()                                                       # chạy lại: làm nốt
                    self.assertEqual(self.state(i), want, (label, n))
                    self.assertEqual(self.log_rows(i), want_log, (label, n))
                    self.assertEqual(B.migrate_v2()["bai_migrated"], 0)
                    self.assertEqual([e["op"] for e in B.read_log(i)].count("migrate_v2"), 1, (label, n))

    def test_migrate_runs_v2_first_and_reports_it(self):
        i = v1_bai(B.BAI_ROOT)
        with mock.patch.object(H, "list_runs", lambda: []):
            s = B.migrate()
        self.assertEqual(s["v2"]["bai_migrated"], 1)
        self.assertEqual(self.state(i)[0]["schema"], "wsim-bai/0.3")


class GatingTests(ApiFixture):
    """Rẽ nhánh chỉ từ nhánh Tái hiện và chỉ khi mô hình pass; chế độ phát triển (--dev + dev=true) chỉ bỏ điều kiện pass."""

    NOT_PASS = "Mô hình chưa pass, chưa rẽ nhánh được."

    def body(self, i, hist, hh, **kw):
        b = {"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1996, "branch_name": "Thử rẽ", "fork_run": hh, "fork_step": 12, "from_branch": hist}
        b.update(kw)
        return b

    def refused(self, body, msg):
        n_log, n_calls = None, len(self.eng.calls)
        before = B.read_log(body["bai"])
        with self.assertRaises(H.UiError) as cm:
            SV.api_run(body)
        self.assertEqual(cm.exception.message, msg)
        self.assertEqual(B.read_log(body["bai"]), before)                               # từ chối thì không ghi gì
        self.assertEqual(len(self.eng.calls), n_calls)                                  # và không chạy engine
        self.assertFalse(self.mgr.busy())

    def test_fork_allowed_from_history_when_passed(self):
        i, hist, hh = self.mk_bai()
        SV.api_run(self.body(i, hist, hh))
        self.wait()
        self.assertEqual(len(B._load(i)[1]["branches"]), 3)

    def test_refused_when_not_passed(self):
        i, hist, hh = self.mk_bai()
        self.overall = "pending"
        self.refused(self.body(i, hist, hh), self.NOT_PASS)
        self.overall = "fail"
        self.refused(self.body(i, hist, hh), self.NOT_PASS)

    def test_dev_flag_rejected_unless_server_started_with_dev(self):
        i, hist, hh = self.mk_bai()
        self.overall = "pending"
        self.assertFalse(B.DEV)
        self.refused(self.body(i, hist, hh, dev=True), "Chế độ phát triển chưa bật trên máy chủ, hãy chạy máy chủ với --dev.")
        self.overall = "pass"                                                           # đã pass cũng không nhận dev=true khi máy chủ không có --dev
        self.refused(self.body(i, hist, hh, dev=True), "Chế độ phát triển chưa bật trên máy chủ, hãy chạy máy chủ với --dev.")
        with self.assertRaises(H.UiError):
            B.fork_info(i, hist, 12, dev=True)
        with self.assertRaises(H.UiError):
            SV.route_get("/api/bai/" + i + "/fork", {"branch": [hist], "step": ["12"], "dev": ["1"]})
        with self.assertRaises(H.UiError):
            SV.api_bai_post([i, "branch"], {"name": "x", "dev": True})

    def test_dev_allows_fork_while_not_passed_only_with_flag(self):
        i, hist, hh = self.mk_bai()
        self.overall = "pending"
        with mock.patch.object(B, "DEV", True), mock.patch.object(B, "branch_form", lambda r: {"mode": "verify", "rows": []}):
            self.refused(self.body(i, hist, hh), self.NOT_PASS)                         # --dev nhưng yêu cầu không xin dev: vẫn chặn
            self.refused(self.body(i, hist, hh, dev=False), self.NOT_PASS)
            self.refused(self.body(i, hist, hh, dev="true"), self.NOT_PASS)             # chỉ nhận đúng true
            SV.api_run(self.body(i, hist, hh, dev=True))
            self.wait()
            self.assertEqual(B.fork_info(i, hist, 12, dev=True)["fork_step"], 12)
            with self.assertRaises(H.UiError) as cm:
                B.fork_info(i, hist, 12, dev=False)
            self.assertEqual(cm.exception.message, self.NOT_PASS)
        self.assertEqual(len(B._load(i)[1]["branches"]), 3)

    def mk_legacy(self, i, rid="legacy1"):
        """Nhánh cũ rẽ từ main, ngoài dòng của Tái hiện (như nhánh chuyển từ bản trước). Trả về (mã nhánh, lần chạy)."""
        self.eng.summaries[rid] = dict(self.eng.summaries[B.history_head(B._load(i)[1])])
        return B.commit_run(i, rid, new_branch={"name": "Cũ", "parent": "main"})["branch"], rid

    def test_only_from_history_chain_even_in_dev(self):
        i, hist, hh = self.mk_bai()
        legacy, lh = self.mk_legacy(i)
        with mock.patch.object(B, "DEV", True):
            for dev in (False, True):
                self.refused({"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1996, "fork_run": lh, "fork_step": 12, "from_branch": legacy,
                              "dev": dev}, B.NO_FORK_MSG)                               # nhánh cũ ngoài dòng Tái hiện không phải nhánh để rẽ
            self.refused({"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1996, "dev": True}, B.NO_FORK_MSG)    # nhánh mới không rẽ từ đâu
            with self.assertRaises(H.UiError) as cm:
                B.fork_info(i, legacy, 12, dev=True)
            self.assertEqual(cm.exception.message, B.NO_FORK_MSG)
        # nhánh lồng nhau từ nhánh con của nhánh Tái hiện vẫn được
        j, bid, head1 = self.mk_branch()
        self.assertTrue(B.history_chain(B._load(j)[1], B.commits_by_branch(j), bid))

    def test_extending_history_branch_is_refused_and_others_follow_the_pass_gate(self):
        i, bid, head1 = self.mk_branch()
        refs = B._load(i)[1]
        hist = refs["history_branch"]
        hh = refs["branches"][hist]["head"]
        self.refused({"bai": i, "branch": hist, "from_run": hh, "form": form([self.ROW]), "runs": 2, "until_year": 2000}, "Tái hiện không nhập thêm được.")
        self.overall = "pending"
        self.refused({"bai": i, "branch": bid, "from_run": head1, "form": form([self.ROW]), "runs": 2, "until_year": 1997}, self.NOT_PASS)

    def test_extend_uses_the_same_history_chain_gate_as_fork(self):
        """Nhập thêm: chỉ trên nhánh thuộc dòng của Tái hiện; nhánh cũ ngoài dòng bị từ chối kể cả khi đã pass và kể cả dev; get_bai.can_extend phản ánh đúng."""
        i, bid, head1 = self.mk_branch()
        legacy, lh = self.mk_legacy(i)
        body = lambda br, h, **kw: dict({"bai": i, "branch": br, "from_run": h, "form": form([self.ROW]), "runs": 2, "until_year": 1997}, **kw)  # noqa: E731
        self.refused(body(legacy, lh), B.NO_EXTEND_MSG)
        with mock.patch.object(B, "DEV", True):
            self.refused(body(legacy, lh, dev=True), B.NO_EXTEND_MSG)                   # dev chỉ bỏ điều kiện pass, không bỏ luật dòng Tái hiện
            self.overall = "pending"
            self.refused(body(bid, head1), self.NOT_PASS)
            SV.api_run(body(bid, head1, dev=True))                                      # trong dòng Tái hiện, chưa pass: dev được
            self.wait()
        self.overall = "pass"
        h2 = B._load(i)[1]["branches"][bid]["head"]
        self.assertNotEqual(h2, head1)
        with mock.patch.object(H, "run_row", lambda d: {"id": d.name, "stop_step": 72, "year": 1991, "desc": d.name, "snapshot": f"{REG}@1991", "ops": []}),                 mock.patch.object(B, "branch_form", lambda r: {"mode": "verify", "rows": []}), mock.patch.object(B, "_has_checkpoint", lambda r: True):
            br = {b["id"]: b for b in B.get_bai(i)["branches"]}
        self.assertEqual((br[bid]["can_extend"], br[bid]["extend_blocked"]), (True, None))
        self.assertEqual((br[legacy]["can_extend"], br[legacy]["extend_blocked"]), (False, B.NO_EXTEND_MSG.rstrip(".")))
        self.assertFalse(br[B._load(i)[1]["history_branch"]]["can_extend"])

    def test_get_bai_reports_pass_and_blocks(self):
        i, hist, hh = self.mk_bai()
        legacy, lh = self.mk_legacy(i)
        self.overall = "pending"
        with mock.patch.object(H, "run_row", lambda d: {"id": d.name, "stop_step": 180, "year": 1991, "desc": d.name, "snapshot": f"{REG}@1991", "ops": []}), \
                mock.patch.object(B, "branch_form", lambda r: {"mode": "verify", "rows": []}):
            g = B.get_bai(i)
            self.assertEqual((g["pass_block"], g["dev_enabled"], g["pass"]["overall"], g["history_head"]), (True, False, "pending", hh))
            br = {b["id"]: b for b in g["branches"]}
            self.assertEqual((br[hist]["role"], br[hist]["fork_block"], br[hist]["compare_base"]), ("history", None, None))
            self.assertEqual((br[legacy]["role"], br[legacy]["fork_block"]), (None, B.NO_FORK_MSG.rstrip(".")))
            self.assertEqual(br["main"]["role"], "main")
            self.assertFalse(br[hist]["can_extend"])
            self.overall = "pass"
            self.assertFalse(B.get_bai(i)["pass_block"])

    def test_config_route_follows_server_flag(self):
        self.assertEqual(SV.route_get("/api/config", {}), {"dev": False})
        with mock.patch.object(B, "DEV", True):
            self.assertEqual(SV.route_get("/api/config", {}), {"dev": True})

    def test_server_dev_flag_is_a_command_line_option(self):
        import argparse
        with mock.patch.object(SV, "make_server", side_effect=OSError), mock.patch.object(B, "migrate", lambda: {}), mock.patch.object(SV, "setup_logging"), \
                mock.patch.object(B, "DEV", False), mock.patch("builtins.print"):
            SV.main(["--port", "0", "--dev"])
            self.assertTrue(B.DEV)
            B.DEV = False
            SV.main(["--port", "0"])
            self.assertFalse(B.DEV)


class RoleBranchTests(ApiFixture):
    """Tái hiện: chạy cho Bài chưa có, chạy lại thay thế (nhánh cũ thành "Tái hiện (cũ)"); không còn nhánh "Không nhập gì" (SPEC D18c)."""

    def test_no_baseline_action_or_role_remains(self):
        self.assertFalse(hasattr(SV, "api_bai_baseline"))
        i, hist, hh = self.mk_bai()
        self.assertNotIn("baseline", B._load(i)[1])
        with self.assertRaises(H.UiError) as cm:
            SV.api_bai_post([i, "baseline"], {})
        self.assertEqual(cm.exception.status, 404)
        with self.assertRaises(H.UiError):
            B.commit_run(i, "rx", new_branch={"role": "baseline"})                       # vai trò không còn
        self.assertEqual(self.eng.calls and len(self.eng.calls), 1)                      # và không chạy gì thêm

    def test_history_action_for_bai_without_one(self):
        i = B.create_bai("Chưa có lịch sử", REG, 1991)["id"]
        self.assertIsNone(B.history_head(B._load(i)[1]))
        r = SV.api_bai_history(i, {"runs": 2})
        self.wait()
        self.assertEqual(self.mgr.get(r["job"])["state"], "done")
        refs = B._load(i)[1]
        self.assertEqual(refs["branches"][refs["history_branch"]]["name"], "Tái hiện")
        with self.assertRaises(H.UiError) as cm:
            SV.api_bai_history(i, {"runs": 2})
        self.assertEqual(cm.exception.message, "Bài này đã có Tái hiện.")
        with self.assertRaises(H.UiError):
            SV.api_bai_history(i, {"runs": 1})                                          # R từ 2 đến 200

    def test_replace_runs_fresh_with_ui_default_and_keeps_old_as_ordinary_branch(self):
        i, hist, hh = self.mk_bai(runs=2)
        for body in ({}, {"replace": "true"}, {"replace": 1}):                          # chỉ nhận đúng true
            with self.assertRaises(H.UiError):
                SV.api_bai_history(i, body)
        r = SV.api_bai_history(i, {"replace": True})
        self.wait()
        self.assertEqual(self.mgr.get(r["job"])["state"], "done")
        args = self.eng.calls[-1]                                                        # R mặc định của giao diện (30), tới năm cuối máy chạy được (2005)
        self.assertEqual((args[args.index("--runs") + 1], int(args[args.index("--until") + 1])), ("30", (H.MAX_YEAR - 1991 + 1) * 12))
        refs = B._load(i)[1]
        new = refs["history_branch"]
        self.assertNotEqual(new, hist)
        nb, ob = refs["branches"][new], refs["branches"][hist]
        self.assertEqual((nb["name"], nb["parent"], nb["fork_step"], nb["head"] == hh), ("Tái hiện", "main", 0, False))
        self.assertEqual((ob["name"], ob["head"], ob["hidden"], B.role_of(refs, hist)), ("Tái hiện (cũ)", hh, False, None))   # nhánh thường, giữ nguyên lần chạy
        self.assertEqual(B.history_head(refs), nb["head"])
        self.assertEqual(B.read_log(i)[-3]["op"], "rename")
        # chạy lại lần nữa: nhánh cũ nữa không trùng tên
        SV.api_bai_history(i, {"replace": True})
        self.wait()
        names = sorted(b["name"] for b in B._load(i)[1]["branches"].values())
        self.assertEqual(names, ["Lịch sử", "Tái hiện", "Tái hiện (cũ)", "Tái hiện (cũ) (2)"])
        # nhánh rẽ từ Tái hiện cũ không còn rẽ tiếp được (ngoài dòng của Tái hiện mới), rẽ từ Tái hiện mới thì được
        refs = B._load(i)[1]
        self.assertFalse(B.history_chain(refs, B.commits_by_branch(i, refs), hist))
        self.assertTrue(B.history_chain(refs, B.commits_by_branch(i, refs), refs["history_branch"]))
        # chạy lại ra đúng lần chạy đang là Tái hiện: không đổi gì
        before = B.read_log(i)
        h = B._load(i)[1]
        self.assertEqual(B.commit_run(i, B.history_head(h), new_branch={"role": "history", "replace": True})["branch"], h["history_branch"])
        self.assertEqual(B.read_log(i), before)
        # không có replace thì vẫn báo đã có
        with self.assertRaises(H.UiError):
            B.commit_run(i, "xx", new_branch={"role": "history"})

    def test_replace_when_none_exists_just_creates(self):
        i = B.create_bai("Chưa có", REG, 1991)["id"]
        SV.api_bai_history(i, {"replace": True, "runs": 2})
        self.wait()
        refs = B._load(i)[1]
        self.assertEqual(refs["branches"][refs["history_branch"]]["name"], "Tái hiện")
        self.assertEqual(len(refs["branches"]), 2)

    def test_tai_hien_cannot_be_renamed_hidden_or_deleted_and_main_neither(self):
        i, hist, hh = self.mk_bai()
        for fn, args in ((B.rename, ("Tên khác", hist)), (B.hide, (hist,)), (B.delete_ref, (hist, True)), (B.rename, ("Tên khác", "main")),
                         (B.hide, ("main",)), (B.delete_ref, ("main", True))):
            with self.assertRaises(H.UiError):
                fn(i, *args)

    def test_impact_defaults_to_history_branch(self):
        i, hist, hh = self.mk_bai()
        compared = []
        with mock.patch.object(H, "get_compare", lambda a, b, force=False: compared.append((a, b)) or {}):
            SV.api_run({"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1996, "fork_run": hh, "fork_step": 12, "from_branch": hist, "branch_name": "Tác động"})
            self.wait()
        refs = B._load(i)[1]
        bid = next(k for k in refs["branches"] if k not in ("main", hist))
        head = refs["branches"][bid]["head"]
        self.assertEqual(compared, [(hh, head)])                                        # so với đầu Tái hiện, cùng mô hình và chuỗi ngẫu nhiên
        self.assertEqual(refs["branches"][bid]["base"], hh)
        self.assertEqual(len(self.eng.calls), 2)                                        # không chạy gì để so ngoài Tái hiện
        g = self.get_bai_fake(i)
        cb = {b["id"]: b["compare_base"] for b in g["branches"]}
        self.assertEqual((cb["main"], cb[hist], cb[bid]), (None, None, hh))             # Tái hiện so với số thật; nhánh Nếu... so với Tái hiện

    def get_bai_fake(self, i):
        with mock.patch.object(H, "run_row", lambda d: {"id": d.name, "stop_step": 72, "year": 1991, "desc": d.name, "snapshot": f"{REG}@1991", "ops": []}), \
                mock.patch.object(B, "branch_form", lambda r: {"mode": "verify", "rows": []}):
            return B.get_bai(i)


class CompareBaseTests(ApiFixture):
    """Mốc so mặc định: nhánh trong dòng Tái hiện so với đầu Tái hiện nếu cùng ảnh chụp, R, mô hình và bộ tham số; không thì null kèm lý do một câu."""

    def gb(self, i):
        with mock.patch.object(H, "run_row", lambda d: {"id": d.name, "stop_step": 72, "year": 1991, "desc": d.name, "snapshot": f"{REG}@1991", "ops": []}), \
                mock.patch.object(B, "branch_form", lambda r: {"mode": "verify", "rows": []}):
            return {b["id"]: b for b in B.get_bai(i)["branches"]}

    def test_compatible_runs_compare_with_history_head(self):
        i, bid, head1 = self.mk_branch()
        refs = B._load(i)[1]
        br = self.gb(i)
        self.assertEqual((br[bid]["compare_base"], br[bid]["compare_reason"]), (B.history_head(refs), None))

    def test_each_difference_gives_null_and_its_own_one_line_reason(self):
        i, bid, head1 = self.mk_branch()
        hh = B.history_head(B._load(i)[1])
        for key, val, msg in (("runs", 7, "Không so được: khác số lần chạy."), ("model_fingerprint", "fpOld", "Không so được: mô hình đã đổi."),
                              ("params_hash", "ph2", "Không so được: khác bộ tham số."), ("snapshot", {"id": f"{REG}@1991", "year": 1991, "hash": "khac"},
                                                                                         "Không so được: khác điểm bắt đầu.")):
            saved = self.eng.summaries[head1][key] if key in self.eng.summaries[head1] else None
            self.eng.summaries[head1][key] = val
            br = self.gb(i)
            self.assertEqual((br[bid]["compare_base"], br[bid]["compare_reason"]), (None, msg), key)
            self.assertNotIn("\n", msg)
            self.eng.summaries[head1][key] = saved
        self.assertEqual(self.gb(i)[bid]["compare_base"], hh)

    def test_legacy_branch_outside_the_chain_gets_the_legacy_reason(self):
        i, hist, hh = self.mk_bai()
        self.eng.summaries["legacy1"] = dict(self.eng.summaries[hh])
        B.commit_run(i, "legacy1", new_branch={"name": "Cũ", "parent": "main"}, base_run=hh)       # kể cả khi có mốc ghi sẵn
        br = self.gb(i)
        self.assertEqual((br["cu"]["compare_base"], br["cu"]["compare_reason"]), (None, B.LEGACY_COMPARE_MSG))
        self.assertEqual((br[hist]["compare_base"], br[hist]["compare_reason"]), (None, None))
        self.assertEqual((br["main"]["compare_base"], br["main"]["compare_reason"]), (None, None))

    def test_history_stale_flag_follows_the_model(self):
        i, hist, hh = self.mk_bai()
        self.assertFalse(self.gb_full(i)["history_stale"])
        self.eng.summaries[hh]["model_fingerprint"] = "fpOld"
        self.assertTrue(self.gb_full(i)["history_stale"])

    def gb_full(self, i):
        with mock.patch.object(H, "run_row", lambda d: {"id": d.name, "stop_step": 72, "year": 1991, "desc": d.name, "snapshot": f"{REG}@1991", "ops": []}), \
                mock.patch.object(B, "branch_form", lambda r: {"mode": "verify", "rows": []}):
            return B.get_bai(i)


class ParentRunRulesTests(ApiFixture):
    """from_run phải là commit của nhánh cha đã chọn (api branch, run_target, create_branch); nhánh mới phải cùng R và mô hình với Tái hiện; /api/run cần Bài."""

    def test_api_branch_rejects_a_run_from_another_branch(self):
        i, bid, head1 = self.mk_branch()
        refs = B._load(i)[1]
        hist = refs["history_branch"]
        hh = B.history_head(refs)
        n_log = len(B.read_log(i))
        for body in ({"name": "x", "from_branch": hist, "from_run": head1}, {"name": "x", "from_branch": bid, "from_run": hh}):
            with self.assertRaises(H.UiError, msg=str(body)) as cm:
                SV.api_bai_post([i, "branch"], body)
            self.assertEqual(cm.exception.message, B.NOT_IN_BRANCH_MSG)
        with self.assertRaises(H.UiError) as cm:
            B.create_branch(i, "x", from_run=head1, from_branch=hist)                    # lớp lưu trữ cũng giữ luật
        self.assertEqual(cm.exception.message, B.NOT_IN_BRANCH_MSG)
        self.assertEqual(len(B.read_log(i)), n_log)
        ok = SV.api_bai_post([i, "branch"], {"name": "Từ nhánh", "from_branch": bid, "from_run": head1, "fork_step": 12})
        self.assertEqual((ok["parent"], ok["fork_run"]), (bid, head1))
        # không nêu lần chạy: rẽ từ đầu của nhánh cha đã chọn (không phải từ nhánh khác)
        ok2 = SV.api_bai_post([i, "branch"], {"name": "Từ đầu nhánh", "from_branch": bid})
        self.assertEqual((ok2["parent"], ok2["fork_run"]), (bid, head1))
        ok3 = SV.api_bai_post([i, "branch"], {"name": "Từ Tái hiện"})
        self.assertEqual((ok3["parent"], ok3["fork_run"]), (hist, hh))

    def test_run_target_rejects_from_run_outside_the_parent_branch(self):
        i, bid, head1 = self.mk_branch()
        hist = B._load(i)[1]["history_branch"]
        body = {"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1997, "from_branch": hist, "from_run": head1}      # chạy tiếp một lần chạy của nhánh khác
        n = len(self.eng.calls)
        with self.assertRaises(H.UiError) as cm:
            SV.api_run(body)
        self.assertEqual(cm.exception.message, B.NOT_IN_BRANCH_MSG)
        self.assertEqual(len(self.eng.calls), n)
        self.assertFalse(self.mgr.busy())

    def test_new_branch_must_match_history_R_and_model_up_front(self):
        i, bid, head1 = self.mk_branch()
        hist = B._load(i)[1]["history_branch"]
        hh = B.history_head(B._load(i)[1])
        fork = {"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1997, "fork_run": head1, "fork_step": 24, "from_branch": bid, "branch_name": "Con"}
        n = len(self.eng.calls)
        self.eng.summaries[head1]["runs"] = 3                                            # cha có R khác Tái hiện: con giữ R của cha (3) nhưng không so được với Tái hiện
        with self.assertRaises(H.UiError) as cm:
            SV.api_run(dict(fork, runs=3))
        self.assertEqual(cm.exception.message, "Nhánh mới giữ nguyên số lần chạy của Tái hiện (2 lần).")
        self.eng.summaries[head1]["runs"] = 2
        self.eng.summaries[hh]["model_fingerprint"] = "fpOld"                            # mô hình đã đổi từ lúc chạy Tái hiện
        with self.assertRaises(H.UiError) as cm:
            SV.api_run(fork)
        self.assertEqual(cm.exception.message, B.STALE_HISTORY_MSG)
        with self.assertRaises(H.UiError) as cm:
            SV.api_run({"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1996, "fork_run": hh, "fork_step": 12, "from_branch": hist})
        self.assertEqual(cm.exception.message, B.STALE_HISTORY_MSG)
        self.assertEqual(len(self.eng.calls), n)                                         # từ chối ngay, chưa chạy engine
        self.assertFalse(self.mgr.busy())
        self.eng.summaries[hh]["model_fingerprint"] = "fpT"
        SV.api_run(fork)
        self.wait()

    def test_api_run_requires_a_bai(self):
        n = len(self.eng.calls)
        for body in ({"form": form([self.ROW])}, {"bai": "", "form": form([self.ROW])}, {"bai": None, "form": form([self.ROW])}):
            with self.assertRaises(H.UiError) as cm:
                SV.api_run(body)
            self.assertEqual(cm.exception.message, "Hãy mở một Bài trước khi chạy.")
        self.assertEqual(len(self.eng.calls), n)
        self.assertFalse(self.mgr.busy())

    def test_random_continue_in_the_ui_sends_dev_like_other_run_posts(self):
        js = (H.UI / "static" / "view_run.js").read_text(encoding="utf-8")
        line = next(x for x in js.splitlines() if "/api/run" in x)
        self.assertIn("dev: devOn()", line)
        for f in (H.UI / "static").glob("view_*.js"):                                    # mọi nơi gửi /api/run đều có dev
            for x in f.read_text(encoding="utf-8").splitlines():
                if "'/api/run'" in x and "body" not in x:
                    self.assertIn("dev: devOn()", x, f.name)


class NamesTests(unittest.TestCase):
    def test_old_names_and_the_baseline_concept_are_gone_from_the_code(self):
        """SPEC D18c: không còn chữ "Lịch sử thật", "Mô phỏng lịch sử", "Không nhập gì" hay nhánh mốc ở giao diện và máy chủ (chỉ migrate trong bai.py còn nhắc tên cũ)."""
        files = [*(H.UI / "static").glob("*.js"), H.UI / "static" / "index.html", H.UI / "server.py", H.UI / "jobs.py", H.UI / "realdata.py"]
        for f in files:
            text = f.read_text(encoding="utf-8")
            for bad in ("Lịch sử thật", "Mô phỏng lịch sử", "Không nhập gì", "Tạo nhánh không nhập gì", "api_bai_baseline", "base_only"):
                self.assertNotIn(bad, text, f"{f.name}: {bad}")
        tree = (H.UI / "static" / "view_tree.js").read_text(encoding="utf-8")
        self.assertIn("Chạy lại Tái hiện", tree)
        self.assertIn("replace: true", tree)
        self.assertEqual((B.MAIN_NAME, B.HISTORY_NAME), ("Lịch sử", "Tái hiện"))


class AutoNameTests(ApiFixture):
    """Tên nhánh tự đặt (SPEC D18c): "Nếu <thay đổi đầu tiên> · từ <năm>", nhiều thay đổi, rẽ tiếp "<cha> › <thay đổi> · từ <năm>"; dòng thời gian hiện đoạn cuối."""

    ROW2 = {"year": 1995, "month": "1", "var": "policy.land_rights", "op": "set", "value": "0,8", "target": "REG.TAY_NGUYEN"}

    def comp(self, rows):
        return H.validate_form(form(rows))["compiled"]

    def test_name_formats(self):
        c1 = self.comp([self.ROW])
        self.assertEqual(B.auto_branch_name(c1, 1991, 12), "Nếu giá cà phê thế giới ×1,5 · từ 1993")
        c2 = self.comp([self.ROW, self.ROW2])
        self.assertEqual(B.auto_branch_name(c2, 1991, 12), "Nếu giá cà phê thế giới ×1,5 và 1 thay đổi khác · từ 1993")
        self.assertEqual(B.auto_branch_name(c1, 1991, 12, "Nếu giá cà phê thế giới ×1,5 · từ 1993"),
                         "Nếu giá cà phê thế giới ×1,5 · từ 1993 › Giá cà phê thế giới ×1,5 · từ 1993")
        # dòng thừa hưởng (trước tháng rẽ) không tính vào tên: chỉ dòng từ tháng rẽ trở đi
        self.assertEqual(B.auto_branch_name(c2, 1991, 48, "Cha"), "Cha › " + B.auto_branch_name(self.comp([self.ROW2]), 1991, 48).replace("Nếu ", "", 1)[:1].upper()
                         + B.auto_branch_name(self.comp([self.ROW2]), 1991, 48).replace("Nếu ", "", 1)[1:])
        self.assertEqual(B.auto_branch_name({"interventions": []}, 1991, 12), "Nếu không đổi gì · từ 1992")
        self.assertEqual(B.last_segment("A › B · từ 1996"), "B · từ 1996")
        self.assertEqual(B.last_segment("Nếu x · từ 1993"), "Nếu x · từ 1993")
        long_parent = " › ".join(["Nếu giá cà phê thế giới ×1,5 · từ 1993"] * 4)
        n = B.auto_branch_name(c1, 1991, 12, long_parent)
        self.assertLessEqual(len(n), 80)
        self.assertTrue(n.endswith("· từ 1993") and n.startswith("…"))
        self.assertLessEqual(len(B.auto_branch_name(self.comp([self.ROW]), 1991, 12, "x" * 200)), 80)

    def test_unnamed_fork_gets_auto_name_and_nested_follows_parent(self):
        i, hist, hh = self.mk_bai()
        SV.api_run({"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1996, "fork_run": hh, "fork_step": 12, "from_branch": hist})
        self.wait()
        refs = B._load(i)[1]
        bid = next(k for k in refs["branches"] if k not in ("main", hist))
        self.assertEqual(refs["branches"][bid]["name"], "Nếu giá cà phê thế giới ×1,5 · từ 1993")
        head1 = refs["branches"][bid]["head"]
        SV.api_run({"bai": i, "form": form([self.ROW, self.ROW2]), "runs": 2, "until_year": 1997, "fork_run": head1, "fork_step": 48, "from_branch": bid})
        self.wait()
        refs = B._load(i)[1]
        kid = next(k for k in refs["branches"] if k not in ("main", hist, bid))
        self.assertEqual(refs["branches"][kid]["name"], "Nếu giá cà phê thế giới ×1,5 · từ 1993 › Quyền dùng đất của hộ = 0,8 · từ 1995")
        self.assertEqual(B.last_segment(refs["branches"][kid]["name"]), "Quyền dùng đất của hộ = 0,8 · từ 1995")
        # tên người dùng đặt thì giữ nguyên
        SV.api_run({"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1996, "fork_run": B.history_head(refs), "fork_step": 12, "from_branch": hist,
                    "branch_name": "Tên của tôi"})
        self.wait()
        self.assertIn("Tên của tôi", [b["name"] for b in B._load(i)[1]["branches"].values()])




class CommitRulesTests(TmpRoots):
    def test_main_takes_no_runs_and_roles_are_unique(self):
        i = B.create_bai("Vai trò", REG, 1991)["id"]
        with self.assertRaises(H.UiError):
            B.commit_run(i, "r1", branch="main")
        B.commit_run(i, "r1", new_branch={"role": "history"})
        with self.assertRaises(H.UiError) as cm:
            B.commit_run(i, "r2", new_branch={"role": "history"})
        self.assertEqual(cm.exception.message, "Bài này đã có nhánh Tái hiện.")
        with self.assertRaises(H.UiError):
            B.commit_run(i, "r3", new_branch={"role": "la"})
        refs = B._load(i)[1]
        self.assertEqual((refs["history_branch"], refs["branches"]["tai-hien"]["head"]), ("tai-hien", "r1"))
        # nhánh thường mới (không nêu cha) rẽ từ nhánh Tái hiện
        B.commit_run(i, "r4", new_branch={"name": "Thường", "fork_run": "r1", "fork_step": 12})
        self.assertEqual(B._load(i)[1]["branches"]["thuong"]["parent"], "tai-hien")


if __name__ == "__main__":
    unittest.main()
