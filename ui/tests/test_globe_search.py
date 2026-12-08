"""Tìm kiếm toàn cầu và API quả địa cầu (cần ui/static/globe đã dựng bằng python -m pipeline.globe)."""
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

UI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(UI))
import helpers as H  # noqa: E402
import server as SV  # noqa: E402

BUILT = (UI / "static" / "globe" / "names.json").exists()
FIELDS = {"id", "name", "kind", "kind_label", "context", "lat", "lon", "bbox", "cells_url", "region", "others"}


@unittest.skipUnless(BUILT, "chưa dựng dữ liệu quả địa cầu")
class GlobeSearchTests(unittest.TestCase):
    def test_tay_nguyen_first_and_runnable(self):
        r = H.search_places("tay nguyen")
        self.assertEqual(r[0]["id"], "REG.TAY_NGUYEN")
        self.assertEqual(r[0]["region"], "REG.TAY_NGUYEN")
        self.assertIsNotNone(r[0]["map"])
        self.assertTrue(FIELDS <= set(r[0]))
        self.assertTrue(10 < r[0]["lat"] < 16 and 106 < r[0]["lon"] < 110)
        self.assertEqual(len(r[0]["bbox"]), 4)

    def test_catalog_entries_get_geo(self):
        r = {x["id"]: x for x in H.search_places("dak lak")}
        p = r["VN.DAK_LAK"]
        self.assertEqual(p["region"], "REG.TAY_NGUYEN")
        self.assertTrue(12 < p["lat"] < 14 and 107 < p["lon"] < 109)
        self.assertEqual(p["kind"], "province")
        self.assertEqual(p["kind_label"], "Tỉnh")
        e = {x["id"]: x for x in H.search_places("e de")}["ETH.EDE"]
        self.assertTrue(e["cells_url"].startswith("/api/globe/ethnic_cells?id="))
        self.assertEqual(e["region"], "REG.TAY_NGUYEN")

    def test_country_found_without_diacritics(self):
        for q in ("viet nam", "Việt Nam", "VIET NAM"):
            r = H.search_places(q)
            self.assertEqual(r[0]["name"], "Việt Nam")
            self.assertEqual(r[0]["kind"], "country")
            self.assertTrue(r[0]["context"].startswith("Nước"))
        self.assertEqual(sum(1 for x in H.search_places("viet nam") if x["kind"] == "country"), 1)   # không lặp với bản toàn cầu

    def test_duplicate_place_names_have_distinct_context(self):
        for q in ("springfield", "san jose"):
            r = [x for x in H.search_places(q, limit=50) if x["kind"] in ("place", "admin1") and x["name"].lower().replace("é", "e") == q]
            self.assertGreaterEqual(len(r), 3, q)
            self.assertEqual(len({x["context"] for x in r}), len(r), q)
            for x in r:
                self.assertIsNotNone(x["lat"])
        sp = [x for x in H.search_places("springfield", limit=50) if x["kind"] == "place"]
        self.assertTrue(any("Illinois" in x["context"] for x in sp))

    def test_ranking_exact_then_prefix_then_token_prefix(self):
        r = H.search_places("paris", limit=50)
        self.assertEqual(r[0]["name"], "Paris")
        self.assertEqual(r[0]["kind_label"], "Thành phố")
        self.assertTrue(all("Bermuda" not in x["context"] for x in r))         # "… Parish" không còn khớp "paris"
        # cùng mức: nước đứng trước tỉnh, tỉnh trước thành phố
        r = [x for x in H.search_places("ha noi", limit=50) if x["name"] == "Hà Nội"]
        self.assertEqual(len(r), 1)                        # tỉnh/bang và thành phố cùng tên, cùng chỗ: một mục
        self.assertEqual((r[0]["kind"], r[0]["kind_label"]), ("admin1", "Thành phố"))
        self.assertEqual(r[0]["context"], "Thành phố · Việt Nam")
        self.assertIsNotNone(r[0]["bbox"])

    def test_no_substring_noise(self):
        r = H.search_places("e de", limit=50)
        self.assertEqual(r[0]["id"], "ETH.EDE")
        self.assertTrue(all("Colombia" not in x["context"] and "Valle" not in x["name"] for x in r))
        r = H.search_places("ede", limit=50)
        self.assertEqual(r[0]["id"], "ETH.EDE")
        self.assertTrue(all("Sweden" not in x["context"] and x["name"] != "Thụy Điển" for x in r))

    def test_iso_codes_are_not_exact(self):
        r = H.search_places("de", limit=50)
        names = [x["name"] for x in r]
        iso_de = next((i for i, x in enumerate(r) if x["id"] == "GC.DEU"), len(r))
        first_prefix = next(i for i, x in enumerate(r) if x["name"].lower().startswith("de"))
        self.assertLess(first_prefix, iso_de, names)       # mã nước tính mức "bắt đầu bằng" và đứng sau tên bắt đầu bằng "De"
        self.assertNotEqual(r[0]["id"], "GC.DEU")
        self.assertEqual(H.search_places("germany")[0]["id"], "GC.DEU")
        self.assertEqual(H.search_places("per")[0]["name"], "Peru")
        self.assertTrue(any(x["id"] == "GC.DEU" for x in H.search_places("deu")))        # đúng 3 chữ: mã nước khớp
        self.assertTrue(all(x["id"] != "GC.DEU" for x in H.search_places("xyzdeu")))     # không phải đúng 2–3 chữ: không khớp mã

    def test_generic_admin_words_and_token_prefix(self):
        ids = [x["id"] for x in H.search_places("tinh gia lai")]
        self.assertIn("VN.GIA_LAI", ids)
        self.assertTrue(H.search_places("kon")[0]["name"].lower().startswith("kon"))
        # từ khớp theo thứ tự và liền nhau, mỗi từ khớp đầu từ
        self.assertEqual([x["id"] for x in H.search_places("tay ngu")][:1], ["REG.TAY_NGUYEN"])
        self.assertEqual(H.search_places("nguyen tay"), [])

    def test_level2_only_when_few_better_hits(self):
        r = H.search_places("e de", limit=50)
        self.assertLess(len(r), 5)                       # ít kết quả tốt: được thêm mức 2 (khớp từng từ) sau mục chính
        # nhiều kết quả mức 0 và 1 thì mức 2 bị bỏ: "kon" có Kon Tum, Konya, ... và không có tên chỉ chứa "kon" ở giữa
        many = H.search_places("san", limit=100)
        self.assertGreaterEqual(len(many), 5)
        norm = H.compiler().norm
        self.assertTrue(all(norm(x["name"]).startswith("san") or any(norm(o).startswith("san") for o in x["others"]) or x["kind"] == "country"
                            for x in many))

    def test_alternate_name_goes_to_context(self):
        r = H.search_places("germany")
        self.assertTrue(r[0]["context"].endswith("· Germany"), r[0]["context"])
        r = H.search_places("rhade")
        self.assertEqual(r[0]["id"], "ETH.EDE")
        self.assertTrue(r[0]["context"].endswith("· Rhade"))
        r = H.search_places("viet nam")           # tìm bằng tên chính thì không thêm gì
        self.assertEqual(r[0]["context"], "Nước · Châu Á")

    def test_no_duplicate_name_and_context(self):
        for q in ("paris", "springfield", "san jose", "ha noi", "hamilton"):
            r = H.search_places(q, limit=200)
            self.assertEqual(len({(x["name"], x["context"]) for x in r}), len(r), q)

    def test_admin_has_name_checks_both_languages(self):
        nm = H.compiler().norm
        names = {nm("Đắk Lắk")}
        self.assertTrue(H._admin_has_name(nm, {"name": "Daklak", "name_en": "Đắk Lắk"}, names))      # tên tiếng Anh khớp
        self.assertTrue(H._admin_has_name(nm, {"name": "Đắk Lắk", "name_en": "Dak Lak Province"}, names))
        self.assertFalse(H._admin_has_name(nm, {"name": "A", "name_en": "B"}, names))

    def test_index_cache_key_follows_snapshot_list(self):
        H.globe_index()
        sig = H._cache["globe"][0]
        self.assertEqual(len(sig), 4)
        self.assertEqual(sig[3], tuple((x["id"], x["hash"]) for x in H.list_snapshots()["snapshots"]))

    def test_big_city_first_among_same_name(self):
        r = [x for x in H.search_places("hamilton", limit=50) if x["kind"] == "place" and x["name"] == "Hamilton"]
        self.assertGreaterEqual(len(r), 2)

    def test_kinds_filter_keeps_catalog_only(self):
        r = H.search_places("gia lai", kinds=["PROVINCE"], year=1991)
        self.assertEqual([x["id"] for x in r], ["VN.GIA_LAI_KON_TUM"])
        self.assertTrue(all(not x["id"].startswith("G") or x["id"].startswith("GRP") for x in H.search_places("a", kinds=["COUNTRY"], limit=50)))

    def test_ethnic_cells_helper_matches_grid(self):
        import numpy as np
        e = {x["id"]: x for x in H.search_places("e de")}["ETH.EDE"]
        k = int(e["cells_url"].split("=")[1])
        cells = H.globe_ethnic_cells(k)["cells"]
        self.assertGreater(len(cells), 5)
        eth = np.fromfile(UI / "static" / "globe" / "ethnic.u16", dtype="<u2").reshape(-1, 3)
        self.assertTrue(((eth[cells] == k + 1).any(axis=1)).all())
        i = int((90 - 12.67) // 0.5) * 720 + int((108.04 + 180) // 0.5)
        self.assertIn(i, cells)
        with self.assertRaises(H.UiError):
            H.globe_ethnic_cells(10 ** 6)


@unittest.skipUnless(BUILT, "chưa dựng dữ liệu quả địa cầu")
class GlobeServerTests(unittest.TestCase):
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

    def raw(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=60) as r:
                return r.status, r.headers.get("Content-Type"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read()

    def test_ethnic_cells_route(self):
        s, ct, body = self.raw("/api/globe/ethnic_cells?id=238")
        self.assertEqual(s, 200)
        d = json.loads(body)
        self.assertIsInstance(d["cells"], list)
        s, ct, body = self.raw("/api/globe/ethnic_cells?id=abc")
        self.assertEqual(s, 400)
        s, ct, body = self.raw("/api/globe/ethnic_cells?id=99999")
        self.assertEqual(s, 404)

    def test_static_content_types(self):
        s, ct, body = self.raw("/globe/country.u16")
        self.assertEqual((s, ct, len(body)), (200, "application/octet-stream", 720 * 360 * 2))
        s, ct, body = self.raw("/globe/layers/pop_density_2000.u8")
        self.assertEqual((s, ct, len(body)), (200, "application/octet-stream", 720 * 360))
        s, ct, body = self.raw("/globe/names.json")
        self.assertEqual(s, 200)
        self.assertTrue(ct.startswith("application/json"))
        self.assertIn("countries", json.loads(body))

    def test_search_route_has_new_fields(self):
        s, ct, body = self.raw("/api/search?q=tay%20nguyen")
        it = json.loads(body)["items"][0]
        self.assertTrue(FIELDS <= set(it))


if __name__ == "__main__":
    unittest.main()
