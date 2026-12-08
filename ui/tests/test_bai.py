"""Kiểm tra Bài và nhánh theo Git (docs/BAI.md, docs/BAI-UI.md): lưu trữ, chuyển dữ liệu cũ, API, rẽ nhánh lồng nhau.

    python -m pytest ui/tests/test_bai.py -q

Mọi thư mục ghi (bai/, ui/runmeta/) đều trỏ vào thư mục tạm; không động vào runs/ hay dữ liệu thật.
"""
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

UI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(UI))
import bai as B  # noqa: E402
import helpers as H  # noqa: E402
import jobs as J  # noqa: E402
import server as SV  # noqa: E402

REG = "REG.TAY_NGUYEN"


def fake_run(rid, snap="REG.TAY_NGUYEN@1991", base=False, ts=1000, from_run=None, base_run=None, kind=None, ops=None, ih=None, stop=120, date=None,
             pending=None, desc=None, fork_step=None):
    year = int(snap.split("@")[1])
    return {"id": rid, "snapshot": snap, "year": year, "place": "Tây Nguyên", "desc": desc if desc is not None else ("Không nhập gì" if base else f"Thử {rid}"), "bai_pending": pending, "fork_step": fork_step,
            "is_base": base, "from_run": from_run, "base_run": base_run, "kind": kind or ("base" if base else "branch"), "ts": ts,
            "stop_step": stop, "mode": "verify", "input_hash": ih or ("h" + rid), "ops": ops or [], "date": date or "2026-12-07 10:00"}


class TmpRoots(unittest.TestCase):
    """Mỗi ca thử có bai/ và runmeta riêng."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        t = Path(self._tmp.name)
        self._patches = [mock.patch.object(B, "BAI_ROOT", t / "bai"), mock.patch.object(B, "RUNMETA_DIR", t / "meta")]
        for p in self._patches:
            p.start()
        self.tmp = t

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def tree(self):
        """Nội dung mọi file của bai/ và runmeta/ (để so hai lần chạy)."""
        out = {}
        for root in (B.BAI_ROOT, B.RUNMETA_DIR):
            if root.exists():
                for p in sorted(root.rglob("*")):
                    if p.is_file():
                        out[str(p.relative_to(self.tmp))] = p.read_bytes()
        return out


class IdTests(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(B.slugify("Cà phê Tây Nguyên · bắt đầu 1991"), "ca-phe-tay-nguyen-bat-dau-1991")
        self.assertEqual(B.slugify("Đắk Lắk"), "dak-lak")
        self.assertEqual(B.slugify("···"), "bai")

    def test_path_tricks_rejected(self):
        bad = ["..", "../x", "a/b", "a\\b", "", "A", "x y", ".", "a..b", "-a", "a-", "a--b", "x" * 200, None, 5, "c:", "con/..", "%2e%2e"]
        for s in bad:
            with self.assertRaises(H.UiError, msg=repr(s)) as cm:
                B.check_bai_id(s)
            self.assertEqual(cm.exception.status, 404)
            with self.assertRaises(H.UiError, msg=repr(s)):
                B.check_branch_id(s)
        self.assertEqual(B.check_bai_id("ca-phe-1991-3fa9c1"), "ca-phe-1991-3fa9c1")


class StoreTests(TmpRoots):
    def mk(self, name="Tây Nguyên · bắt đầu 1991"):
        return B.create_bai(name, REG, 1991)

    def test_create_bai_files_and_format(self):
        b = self.mk()
        self.assertRegex(b["id"], r"^tay-nguyen-bat-dau-1991-[0-9a-f]{6}$")
        d = B.BAI_ROOT / b["id"]
        self.assertEqual({p.name for p in d.iterdir()}, {"bai.json", "refs.json", "log.jsonl"})
        bj = json.loads((d / "bai.json").read_text(encoding="utf-8"))
        self.assertEqual(bj["schema"], "wsim-bai/0.3")
        self.assertEqual((bj["scope"], bj["start_year"], bj["snapshots"], bj["mode"], bj["archived"]), ([REG], 1991, {REG: f"{REG}@1991"}, "verify", False))
        self.assertEqual(bj["pack"], "tay-nguyen-ca-phe")
        self.assertEqual(bj["targets"], B.default_targets())
        self.assertIn("pop.total", bj["targets"])                                       # lấy từ compare/indicators.yaml, không chép lại
        refs = json.loads((d / "refs.json").read_text(encoding="utf-8"))
        self.assertEqual(refs["main"], "main")
        m = refs["branches"]["main"]
        self.assertEqual((m["name"], m["kind"], m["head"], m["base"], m["fork_run"], m["fork_step"], m["hidden"]), ("Lịch sử", "history", None, None, None, None, False))
        self.assertIsNone(refs["history_branch"])
        self.assertNotIn("baseline", refs)                                               # D18c: bỏ nhánh mốc "Không nhập gì"
        log = B.read_log(b["id"])
        self.assertEqual([e["op"] for e in log], ["create_bai"])
        self.assertFalse(list(d.glob("*.tmp")))

    def test_create_validates(self):
        for args, msg in [(("", REG, 1991), "Đặt tên Bài từ 1 đến 80 ký tự."), (("x" * 81, REG, 1991), "Đặt tên Bài từ 1 đến 80 ký tự."),
                          (("a", REG, 2008), H.start_year_message()), (("a", REG, "abc"), "Chọn năm bắt đầu."),
                          (("a", "../x", 1991), "Chọn nơi bắt đầu."), (("a", "NOWHERE", 1991), "Nơi này chưa chạy được ở năm đã chọn.")]:
            with self.assertRaises(H.UiError) as cm:
                B.create_bai(*args)
            self.assertEqual(cm.exception.message, msg)
        self.assertEqual(B.list_bai()["bai"], [])

    def commit(self, bai_id, run, **kw):
        with mock.patch.object(H, "check_id", lambda s, w="": s):
            return B.commit_run(bai_id, run, **kw)

    def test_branch_commit_rename_hide_delete_and_log_consistency(self):
        b = self.mk()
        i = b["id"]
        with mock.patch.object(B, "_run_exists", lambda r: r):
            with self.assertRaises(H.UiError):                                          # main là số thật: không nhận lần chạy
                self.commit(i, "base1", branch="main")
            self.assertEqual(self.commit(i, "base1", new_branch={"role": "history"}), {"bai": i, "branch": "tai-hien"})
            nb = B.create_branch(i, "Giá cà phê ×1,5", from_run="base1", fork_step=24)
            self.assertEqual((nb["id"], nb["head"], nb["fork_run"], nb["fork_step"], nb["parent"], nb["base"]), ("gia-ca-phe-1-5", "base1", "base1", 24, "tai-hien", "base1"))
            self.commit(i, "run2", base_run="base1", branch=nb["id"])
            with self.assertRaises(H.UiError):
                B.create_branch(i, "x", from_run="khong-thuoc-bai")
        refs = B._load(i)[1]
        self.assertEqual(refs["branches"][nb["id"]]["head"], "run2")
        self.assertEqual(refs["branches"][nb["id"]]["fork_run"], "base1")                 # cha ghi nhận vẫn là commit gốc
        # đổi tên
        B.rename(i, "Cà phê tăng", nb["id"])
        self.assertEqual(B._load(i)[1]["branches"][nb["id"]]["name"], "Cà phê tăng")
        with self.assertRaises(H.UiError) as cm:
            B.rename(i, "LỊCH SỬ", nb["id"])                                       # trùng tên của main
        self.assertIn("Đã có nhánh tên này", cm.exception.message)
        self.assertEqual(B.rename(i, "Bài của tôi")["name"], "Bài của tôi")
        self.assertEqual(B._load(i)[0]["name"], "Bài của tôi")
        # ẩn / hiện
        B.hide(i, nb["id"])
        self.assertTrue(B._load(i)[1]["branches"][nb["id"]]["hidden"])
        self.assertEqual(B.list_bai()["bai"][0]["branches"], 2)                          # chỉ main và Tái hiện còn hiện
        with self.assertRaises(H.UiError):
            B.rename(i, "Tên khác", "tai-hien")                                          # tên Tái hiện cố định
        B.unhide(i, nb["id"])
        self.assertFalse(B._load(i)[1]["branches"][nb["id"]]["hidden"])
        with self.assertRaises(H.UiError):
            B.hide(i, "main")
        # xoá ref: phải xác nhận, không đụng runs/, không xoá nhánh gốc
        runs_dir = H.ROOT / "runs"
        before = sorted(p.name for p in runs_dir.iterdir()) if runs_dir.exists() else []
        for c in (False, None, "true", 1):
            with self.assertRaises(H.UiError):
                B.delete_ref(i, nb["id"], c)
        with self.assertRaises(H.UiError):
            B.delete_ref(i, "main", True)
        B.delete_ref(i, nb["id"], True)
        self.assertNotIn(nb["id"], B._load(i)[1]["branches"])
        self.assertEqual(sorted(p.name for p in runs_dir.iterdir()) if runs_dir.exists() else [], before)
        # nhật ký chỉ ghi thêm, đủ mọi thao tác theo thứ tự
        ops = [e["op"] for e in B.read_log(i)]
        self.assertEqual(ops, ["create_bai", "create_branch", "commit", "create_branch", "commit", "rename", "rename", "hide", "unhide", "delete_ref"])
        # nhật ký khớp ref: commit cuối của mỗi nhánh còn sống bằng head
        refs = B._load(i)[1]
        last = {}
        for e in B.read_log(i):
            if e["op"] == "commit":
                last[e["branch"]] = e["run"]
        for bid, r in refs["branches"].items():
            self.assertEqual(r["head"], last.get(bid))
        # runmeta có bai để tra ngược
        self.assertEqual(json.loads((B.RUNMETA_DIR / "run2.json").read_text(encoding="utf-8"))["bai"], [i])

    def test_pack_and_targets(self):
        b = B.create_bai("Gói khác", REG, 1991, pack="goi-khac", targets=["pop.total"])
        self.assertEqual((b["pack"], b["targets"]), ("goi-khac", ["pop.total"]))
        for kw in ({"pack": "../x"}, {"pack": 5}, {"targets": []}, {"targets": ["a/b"]}, {"targets": "pop.total"}):
            with self.assertRaises(H.UiError):
                B.create_bai("x", REG, 1991, **kw)
        # Bài cũ không có hai trường: đọc ra mặc định
        d = B.BAI_ROOT / b["id"] / "bai.json"
        j = json.loads(d.read_text(encoding="utf-8"))
        del j["pack"], j["targets"]
        d.write_text(json.dumps(j), encoding="utf-8")
        old = B._load(b["id"])[0]
        self.assertEqual((old["pack"], old["targets"]), ("tay-nguyen-ca-phe", B.default_targets()))

    def test_unknown_ids_and_archived(self):
        with self.assertRaises(H.UiError) as cm:
            B.get_bai("khong-co-123456")
        self.assertEqual(cm.exception.status, 404)
        b = self.mk()
        bj = B._load(b["id"])[0]
        bj["archived"] = True
        B._save(b["id"], bai=bj)
        with self.assertRaises(H.UiError):
            B.create_branch(b["id"], "x")
        self.assertTrue(B.list_bai()["bai"][0]["archived"])


def mig(*a, **k):
    """B.migrate không kèm phần v2 (kiểm riêng ở MigrateV2Tests)."""
    s = B.migrate(*a, **k)
    s.pop("v2", None)
    return s


class MigrateTests(TmpRoots):
    def runs(self):
        return [
            fake_run("b-old", base=True, ts=100), fake_run("b-new", base=True, ts=300),
            fake_run("x1", ts=200, base_run="b-old", ops=[{"step": 30, "month_label": "", "text": "a"}]),
            fake_run("x2", ts=250, from_run="x1", base_run="b-old", ops=[{"step": 30, "month_label": "", "text": "a"}, {"step": 50, "month_label": "", "text": "b"}]),
            fake_run("x3", ts=260),                                                    # không có meta: gắn vào main
            fake_run("y1", snap="REG.TAY_NGUYEN@1990", ts=150),                        # ảnh chụp khác, không có gốc
            fake_run("t1", snap="REG.TAY_NGUYEN@1993", ts=170, ih="hbt1"),             # kiểm chứng theo đầu vào
            fake_run("t2", ts=180, kind="backtest"),                                   # kiểm chứng theo kind
        ]

    def test_grouping(self):
        s = mig(self.runs(), backtest_prefixes={"hbt1"})
        self.assertEqual(s, {"bai_created": 3, "bai_updated": 0, "branches_added": 8, "runs_added": 8, "runs_skipped": 0})
        by = {b["name"]: b for b in B.list_bai()["bai"]}
        self.assertEqual(set(by), {"Tây Nguyên · bắt đầu 1991", "Tây Nguyên · bắt đầu 1990", "Kiểm chứng"})
        self.assertEqual([b["archived"] for b in B.list_bai()["bai"]], [False, False, True])      # Kiểm chứng xếp cuối
        self.assertTrue(by["Kiểm chứng"]["archived"])
        d91 = B._load(by["Tây Nguyên · bắt đầu 1991"]["id"])
        refs = d91[1]["branches"]
        self.assertIsNone(refs["main"]["head"])                                      # main là số thật, không có lần chạy
        self.assertNotIn("baseline", d91[1])                                         # D18c: không còn nhánh mốc
        self.assertEqual((refs["r-b-new"]["name"], refs["r-b-new"]["hidden"]), ("Không nhập gì", True))          # lần chạy gốc: nhánh thường đã ẩn
        self.assertEqual((refs["r-b-old"]["name"], refs["r-b-old"]["hidden"], refs["r-b-old"]["parent"]), ("Không nhập gì (lần chạy khác)", True, "r-b-new"))
        self.assertEqual(refs["r-x1"]["parent"], "r-b-new")
        self.assertEqual((refs["r-x1"]["fork_run"], refs["r-x1"]["fork_step"], refs["r-x1"]["base"]), (None, 30, "b-old"))
        self.assertEqual((refs["r-x2"]["fork_run"], refs["r-x2"]["parent"], refs["r-x2"]["fork_step"]), ("x1", "r-x1", 120))
        self.assertIsNone(refs["r-x3"]["base"])                                      # chưa có Tái hiện: chưa có mốc để so
        self.assertEqual(d91[0]["snapshots"], {REG: "REG.TAY_NGUYEN@1991"})
        d90 = B._load(by["Tây Nguyên · bắt đầu 1990"]["id"])
        self.assertIsNone(d90[1]["branches"]["main"]["head"])                        # không có lần chạy gốc: main trống
        self.assertEqual(set(d90[1]["branches"]), {"main", "r-y1"})
        chk = B._load(by["Kiểm chứng"]["id"])
        self.assertEqual(set(chk[1]["branches"]), {"main", "r-t1", "r-t2"})
        self.assertTrue(chk[0]["archived"])
        self.assertEqual(chk[1]["branches"]["r-t1"]["name"], "Kiểm chứng 1993")
        # mỗi lần chạy nằm đúng một Bài
        seen = {}
        for b in B.list_bai()["bai"]:
            for r in B.known_runs(b["id"]):
                seen.setdefault(r, []).append(b["id"])
        self.assertEqual({r for r, v in seen.items() if len(v) != 1}, set())
        self.assertEqual(len(seen), 8)
        # runmeta có bai
        self.assertEqual(json.loads((B.RUNMETA_DIR / "x2.json").read_text(encoding="utf-8"))["bai"], [by["Tây Nguyên · bắt đầu 1991"]["id"]])

    def test_idempotent_and_incremental(self):
        runs = self.runs()
        mig(runs, backtest_prefixes={"hbt1"})
        snap = self.tree()
        s = mig(runs, backtest_prefixes={"hbt1"})
        self.assertEqual(s, {"bai_created": 0, "bai_updated": 0, "branches_added": 0, "runs_added": 0, "runs_skipped": 0})
        self.assertEqual(self.tree(), snap)                                           # không file nào đổi
        # người dùng đổi tên, ẩn: lần chạy lại không đè
        i = next(b["id"] for b in B.list_bai()["bai"] if b["name"].endswith("1991"))
        B.rename(i, "Của tôi", "r-x1")
        B.hide(i, "r-x3")
        snap = self.tree()
        mig(runs, backtest_prefixes={"hbt1"})
        self.assertEqual(self.tree(), snap)
        # chạy mới ngoài Bài: chỉ nó được thêm
        s = mig(runs + [fake_run("x9", ts=900, base_run="b-new")], backtest_prefixes={"hbt1"})
        self.assertEqual((s["bai_updated"], s["branches_added"], s["runs_added"]), (1, 1, 1))
        refs = B._load(i)[1]["branches"]
        self.assertEqual(refs["r-x1"]["name"], "Của tôi")
        self.assertTrue(refs["r-x3"]["hidden"])
        self.assertEqual(refs["r-x9"]["parent"], "r-b-new")
        # gốc mới hơn xuất hiện sau: thành nhánh ẩn "Không nhập gì (lần chạy khác)", nhánh "Không nhập gì" giữ nguyên
        mig(runs + [fake_run("x9", ts=900), fake_run("b-newer", base=True, ts=950)], backtest_prefixes={"hbt1"})
        refs = B._load(i)[1]["branches"]
        self.assertEqual(refs["r-b-new"]["head"], "b-new")
        self.assertIn("r-b-newer", refs)
        self.assertTrue(refs["r-b-newer"]["name"].startswith("Không nhập gì (lần chạy khác)") and refs["r-b-newer"]["hidden"])

    def test_cli_summary_text(self):
        with mock.patch.object(B, "migrate", lambda: {"bai_created": 2, "bai_updated": 0, "branches_added": 5, "runs_added": 6, "runs_skipped": 0}), \
                mock.patch("builtins.print") as pr:
            self.assertEqual(B.main(["migrate"]), 0)
        self.assertIn("Bài mới: 2", pr.call_args[0][0])


class MigrateSafetyTests(TmpRoots):
    """Dừng giữa chừng không làm mất lần chạy; dấu bai_pending đưa lần chạy về đúng Bài; tên và mã nhánh đọc được, không đụng nhau."""

    runs = MigrateTests.runs

    def all_known(self):
        seen = {}
        for b in B.list_bai()["bai"]:
            for r in B.known_runs(b["id"]):
                seen.setdefault(r, []).append(b["id"])
        return seen

    def reset(self):
        import shutil
        for d in (B.BAI_ROOT, B.RUNMETA_DIR):
            if d.exists():
                shutil.rmtree(d)

    def test_crash_mid_migration_then_rerun_gathers_everything(self):
        runs = self.runs()
        ids = {r["id"] for r in runs}
        for target, label in ((B, "_log"), (B, "add_to_runmeta"), (H, "write_json_atomic")):
            for n in range(1, 40):
                self.reset()
                real = getattr(target, label)
                count = {"n": 0}

                def boom(*a, **k):
                    count["n"] += 1
                    if count["n"] == n:
                        raise OSError(f"hỏng giữa chừng ({label} lần {n})")
                    return real(*a, **k)

                with mock.patch.object(target, label, boom):
                    try:
                        B.migrate(runs, backtest_prefixes={"hbt1"})
                        crashed = False
                    except OSError:
                        crashed = True
                if not crashed:
                    break                                                                  # n vượt số lần gọi: đã thử hết các điểm dừng
                B.migrate(runs, backtest_prefixes={"hbt1"})                                # chạy lại không lỗi
                seen = self.all_known()
                self.assertEqual(set(seen), ids, f"{label} lần {n}: thiếu lần chạy")
                self.assertTrue(all(len(v) == 1 for v in seen.values()), f"{label} lần {n}: một lần chạy nằm ở hai Bài")
                self.assertEqual(B.migrate(runs, backtest_prefixes={"hbt1"})["runs_added"], 0)       # và ổn định sau đó
            else:
                self.fail("không có điểm dừng nào vượt qua")

    def test_crash_mid_migration_leaves_a_complete_log_after_rerun(self):
        """Log ghi trước refs (không ghi trùng): dừng ở lần ghi nào rồi chạy lại cũng ra đúng các dòng log của lần chạy liền một mạch,
        để mọi nhánh còn có đủ create_branch và commit (không chỉ head)."""
        runs = self.runs()

        def rows():
            return sorted((b["id"], e["op"], e["branch"], e["run"]) for b in B.list_bai()["bai"] for e in B.read_log(b["id"]))
        self.reset()
        B.migrate(runs, backtest_prefixes={"hbt1"})
        want = rows()
        self.assertTrue(any(r[1] == "commit" for r in want))
        for target, label in ((B, "_log"), (H, "write_json_atomic")):
            for n in range(1, 60):
                self.reset()
                real = getattr(target, label)
                count = {"n": 0}

                def boom(*a, **k):
                    count["n"] += 1
                    if count["n"] == n:
                        raise OSError(f"hỏng giữa chừng ({label} lần {n})")
                    return real(*a, **k)

                with mock.patch.object(target, label, boom):
                    try:
                        B.migrate(runs, backtest_prefixes={"hbt1"})
                        crashed = False
                    except OSError:
                        crashed = True
                if not crashed:
                    break
                B.migrate(runs, backtest_prefixes={"hbt1"})
                self.assertEqual(rows(), want, f"{label} lần {n}: log thiếu hoặc trùng")

    def test_phantom_commit_in_log_is_not_counted(self):
        """Log có commit của một nhánh không có trong refs và chưa từng bị xoá (dấu vết lần chuyển dở dang): vẫn phải gom lần chạy đó."""
        i = B.create_bai("Dở dang", REG, 1991)["id"]
        B._log(i, "commit", "r-x1", "x1", {})
        B._log(i, "commit", "da-xoa", "x2", {})
        B._log(i, "delete_ref", "da-xoa", "x2", {})                                    # xoá cố ý: không gom lại
        self.assertEqual(B.known_runs(i), {"x2"})
        B.migrate([fake_run("x1"), fake_run("x2")], backtest_prefixes=set())
        refs = B._load(i)[1]["branches"]
        self.assertTrue(any(v["head"] == "x1" for v in refs.values()) or any("x1" in B.known_runs(j["id"]) for j in B.list_bai()["bai"]))
        self.assertFalse(any(v["head"] == "x2" for b in B.list_bai()["bai"] for v in B._load(b["id"])[1]["branches"].values()))

    def test_pending_marker_routes_to_the_right_bai_and_branch(self):
        i = B.create_bai("Đích", REG, 1991)["id"]
        B.commit_run(i, "m0", new_branch={"role": "history"})
        with mock.patch.object(B, "_run_exists", lambda r: r):
            nb = B.create_branch(i, "Có sẵn", from_run="m0", fork_step=12)
        runs = [fake_run("m0", ts=10),
                fake_run("p1", snap="REG.TAY_NGUYEN@1990", ts=50, pending={"bai": i, "branch": None}, desc="Nhánh mới chờ ghi"),    # ảnh chụp khác nhưng chờ ghi vào Bài này
                fake_run("p2", ts=60, pending={"bai": i, "branch": nb["id"]}),
                fake_run("p3", ts=70, pending={"bai": "bai-da-mat-123456", "branch": None})]        # Bài không còn: rơi về cách thường
        s = mig(runs, backtest_prefixes=set())
        refs = B._load(i)[1]["branches"]
        self.assertEqual(refs[nb["id"]]["head"], "p2")
        self.assertEqual(refs["r-p1"]["name"], "Nhánh mới chờ ghi")
        self.assertEqual(refs["r-p1"]["head"], "p1")
        self.assertEqual(B.known_runs(i) & {"p1", "p2", "p3"}, {"p1", "p2"})
        self.assertEqual(self.all_known()["p3"], [next(b["id"] for b in B.list_bai()["bai"] if b["name"].endswith("1991") and b["id"] != i)])
        self.assertEqual(s["runs_added"], 3)

    def test_pending_role_marker_recreates_history_branch(self):
        i = B.create_bai("Lịch sử chờ", REG, 1991)["id"]
        runs = [fake_run("h1", ts=10, pending={"bai": i, "branch": None, "role": "history"}),
                fake_run("old", ts=5, pending={"bai": i, "branch": "main"}, base=True)]          # dấu cũ: nhánh gốc từng là main
        mig(runs, backtest_prefixes=set())
        refs = B._load(i)[1]
        self.assertEqual(refs["branches"][refs["history_branch"]]["head"], "h1")
        self.assertEqual(refs["branches"][refs["history_branch"]]["name"], "Tái hiện")
        old = next(v for v in refs["branches"].values() if v["head"] == "old")                   # dấu cũ của nhánh gốc: nhánh thường đã ẩn (D18c)
        self.assertTrue(old["hidden"])
        self.assertIsNone(refs["branches"]["main"]["head"])

    def test_pending_marker_cleared_after_commit(self):
        i = B.create_bai("Xoá dấu", REG, 1991)["id"]
        B.RUNMETA_DIR.mkdir(parents=True, exist_ok=True)
        (B.RUNMETA_DIR / "r9.json").write_text(json.dumps({"bai_pending": {"bai": i, "branch": None, "role": "history"}, "kind": "base"}), encoding="utf-8")
        B.commit_run(i, "r9", new_branch={"role": "history"})
        m = json.loads((B.RUNMETA_DIR / "r9.json").read_text(encoding="utf-8"))
        self.assertEqual((m["bai"], "bai_pending" in m, m["kind"]), ([i], False, "base"))

    def test_unnamed_migrated_branch_gets_readable_name(self):
        with mock.patch.object(H, "read_meta", lambda r: {}), mock.patch.object(H, "read_summary", lambda r: None):
            B.migrate([fake_run("a1", ts=10, desc="—", ops=[{"step": 12, "text": "Giá cà phê thế giới ×1,5", "month_label": "x"}]),
                       fake_run("a2", ts=20, desc="—", date="2026-12-07 13:57"), fake_run("a3", ts=30, desc="")], backtest_prefixes=set())
        names = {v["head"]: v["name"] for b in B.list_bai()["bai"] for v in B._load(b["id"])[1]["branches"].values() if v["head"]}
        self.assertEqual(names["a1"], "Giá cà phê thế giới ×1,5")
        self.assertEqual(names["a2"], "Lần chạy 07/12 13:57")
        self.assertNotIn("—", names.values())
        # tên "—" từ lần chuyển cũ được sửa lại, tên người dùng đặt thì giữ
        i = next(b["id"] for b in B.list_bai()["bai"])
        refs = B._load(i)[1]
        refs["branches"]["r-a2"]["name"] = "—"
        refs["branches"]["r-a3"]["name"] = "Tên của tôi"
        B._save(i, refs=refs)
        B.migrate([fake_run("a1", ts=10), fake_run("a2", ts=20, desc="—", date="2026-12-07 13:57"), fake_run("a3", ts=30)], backtest_prefixes=set())
        refs = B._load(i)[1]["branches"]
        self.assertEqual((refs["r-a2"]["name"], refs["r-a3"]["name"]), ("Lần chạy 07/12 13:57", "Tên của tôi"))

    def test_branch_ids_do_not_collide_when_truncated(self):
        long1, long2 = "x" * 70 + "-aaa", "x" * 70 + "-bbb"
        self.assertEqual(B._branch_id_for_run({"branches": {}}, "6b0e75e32584"), "r-6b0e75e32584")        # mã ngắn giữ nguyên như cũ
        a = B._branch_id_for_run({"branches": {}}, long1)
        b = B._branch_id_for_run({"branches": {}}, long2)
        self.assertNotEqual(a, b)
        self.assertLessEqual(len(a), 60)
        self.assertEqual(a, B._branch_id_for_run({"branches": {}}, long1))                              # cùng mã luôn ra cùng id
        B.migrate([fake_run(long1, ts=1), fake_run(long2, ts=2)], backtest_prefixes=set())
        ids = [k for b_ in B.list_bai()["bai"] for k in B._load(b_["id"])[1]["branches"] if k != "main"]
        self.assertEqual(len(ids), 2)
        B.check_branch_id(ids[0])

    def test_fork_runmeta_fields_used_by_migration(self):
        mig([fake_run("m0", base=True, ts=1), fake_run("c1", ts=5, from_run="m0", fork_step=24)], backtest_prefixes=set())
        i = B.list_bai()["bai"][0]["id"]
        refs = B._load(i)[1]["branches"]
        self.assertEqual((refs["r-c1"]["fork_run"], refs["r-c1"]["fork_step"], refs["r-c1"]["parent"]), ("m0", 24, "r-m0"))   # tháng rẽ lấy từ runmeta, không phải điểm dừng của cha


class StoreSafetyTests(TmpRoots):
    def test_lock_file_created_and_removed_and_reentrant(self):
        B.create_bai("A", REG, 1991)
        self.assertFalse((B.BAI_ROOT / ".lock").exists())
        with B.locked():
            self.assertTrue((B.BAI_ROOT / ".lock").exists())
            with B.locked():
                self.assertTrue((B.BAI_ROOT / ".lock").exists())
            self.assertTrue((B.BAI_ROOT / ".lock").exists())
        self.assertFalse((B.BAI_ROOT / ".lock").exists())
        self.assertEqual([d.name for d in B.BAI_ROOT.iterdir() if d.is_dir()], [B.list_bai()["bai"][0]["id"]])       # .lock không bị tính là Bài

    def test_stale_lock_is_broken_and_fresh_lock_waits(self):
        import os
        B.BAI_ROOT.mkdir(parents=True, exist_ok=True)
        lp = B.BAI_ROOT / ".lock"
        lp.write_text("999 0", encoding="ascii")
        old = time.time() - B.STALE_LOCK - 5
        os.utime(lp, (old, old))
        with B.locked():                                                                  # khoá bỏ quên: phá được
            pass
        lp.write_text("999 0", encoding="ascii")                                          # khoá còn mới của "tiến trình khác"
        with mock.patch.object(B, "LOCK_WAIT", 0.3):
            with self.assertRaises(H.UiError) as cm:
                with B.locked():
                    pass
        self.assertEqual(cm.exception.status, 409)
        self.assertTrue(lp.exists())                                                      # không phá khoá còn hạn
        lp.unlink()

    def test_two_processes_writing_same_bai_do_not_lose_updates(self):
        i = B.create_bai("Chung", REG, 1991)["id"]
        code = ("import sys; sys.path.insert(0, %r); import bai as B\n"
                "for k in range(15): B.create_branch(%r, 'ngoai %%d' %% k)\n") % (str(UI), i)
        env = dict(H.utf8_env(), WSIM_BAI_ROOT=str(B.BAI_ROOT))
        p = subprocess.Popen([sys.executable, "-c", code], env=env, stderr=subprocess.PIPE, text=True)
        for k in range(15):
            B.create_branch(i, f"trong {k}")
        _, err = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, err[-500:])
        refs = B._load(i)[1]["branches"]
        self.assertEqual(len(refs), 1 + 30)                                               # không nhánh nào bị đè mất
        creates = [e for e in B.read_log(i) if e["op"] == "create_branch"]
        self.assertEqual(len(creates), 30)
        self.assertFalse(list((B.BAI_ROOT / i).glob("*.tmp")))

    def test_threads_commit_without_losing_updates(self):
        i = B.create_bai("Luồng", REG, 1991)["id"]
        errs = []

        def work(k):
            try:
                for n in range(10):
                    B.create_branch(i, f"t{k} {n}")
            except Exception as e:  # noqa: BLE001
                errs.append(e)

        ts = [threading.Thread(target=work, args=(k,)) for k in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errs, [])
        self.assertEqual(len(B._load(i)[1]["branches"]), 41)

    def test_atomic_write_unique_tmp_and_retries_permission_error(self):
        import os
        target = self.tmp / "x" / "a.json"
        seen = []
        real = os.replace
        fails = {"n": 2}

        def flaky(src, dst):
            seen.append(Path(src).name)
            if fails["n"]:
                fails["n"] -= 1
                raise PermissionError("đang mở")
            return real(src, dst)

        with mock.patch.object(os, "replace", flaky):
            H.write_json_atomic(target, {"a": 1})
            H.write_json_atomic(target, {"a": 2})
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 2})
        self.assertEqual(len(set(seen)), 2)                                                # mỗi lần ghi một tên tạm riêng
        self.assertTrue(all(n.endswith(".tmp") and n.startswith("a.json.") for n in seen))
        self.assertEqual(len(seen), 4)                                                     # 2 lần lỗi thử lại + 2 lần xong
        # lỗi mãi: báo lỗi và không để file tạm
        with mock.patch.object(os, "replace", lambda s_, d_: (_ for _ in ()).throw(PermissionError("mãi"))), mock.patch.object(H.time, "sleep", lambda x: None):
            with self.assertRaises(PermissionError):
                H.write_json_atomic(target, {"a": 3})
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 2})
        self.assertEqual(list(target.parent.glob("*.tmp")), [])

    def test_main_is_always_named_lich_su_that(self):
        i = B.create_bai("Tên gốc", REG, 1991)["id"]
        refs = B._load(i)[1]
        refs["branches"]["main"]["name"] = "Không nhập gì"                                 # Bài cũ lưu tên cũ
        B._save(i, refs=refs)
        with mock.patch.object(H, "run_row", lambda d: {}):
            d = B.get_bai(i)
        self.assertEqual(d["branches"][0]["name"], "Lịch sử")
        self.assertEqual(d["refs"]["branches"]["main"]["name"], "Lịch sử")


class FormRebuildTests(TmpRoots):
    ROWS = [{"year": 1993, "month": "6", "var": "price.coffee", "op": "scale", "value": "1,3", "target": "WORLD"},
            {"year": 1995, "month": "1", "var": "price.coffee", "op": "series", "target": "WORLD", "value": "1992-07: 1,25; 1996-07: 2,1", "interp": "linear"},
            {"year": 1994, "month": "3", "var": "policy.land_rights", "op": "set", "value": "0,7", "target": REG, "duration": "12"},
            {"year": 1994, "month": "3", "var": "flow.aid", "op": "scale", "value": "2", "edge_from": "Việt Nam", "edge_to": "Nhật Bản"}]

    def test_rebuild_roundtrips_to_same_hash(self):
        c = H.validate_form(form(self.ROWS))["compiled"]
        f = B.form_from_compiled(c)
        self.assertIsNotNone(f)
        self.assertEqual(H.validate_form(f)["compiled"]["hash"], c["hash"])
        self.assertEqual(len(f["rows"]), 4)
        self.assertEqual({r["var"] for r in f["rows"]}, {"price.coffee", "policy.land_rights", "flow.aid"})
        self.assertEqual(B.form_from_compiled(H.validate_form(form([]))["compiled"])["rows"], [])

    def test_unmappable_returns_none(self):
        c = H.validate_form(form(self.ROWS))["compiled"]
        bad = json.loads(json.dumps(c))
        bad["interventions"][-1]["edges"] = [["VN", "JP"], ["VN", "US"]]               # nhiều cặp: không biết người dùng ghi gì
        self.assertIsNone(B.form_from_compiled(bad))
        bad = json.loads(json.dumps(c))
        bad["interventions"][0]["var"] = "khong.co"
        self.assertIsNone(B.form_from_compiled(bad))
        self.assertIsNone(B.form_from_compiled({"hash": "x"}))

    def test_branch_form_uses_saved_form_then_compiled_and_reports_blocked(self):
        c = H.validate_form(form(self.ROWS))["compiled"]
        summ = {"input_hash": c["hash"], "snapshot": {"id": f"{REG}@1991", "year": 1991}, "stop_step": 72, "mode": "verify", "intervened_vars": ["price.coffee"]}
        metas = {}
        with mock.patch.object(H, "read_summary", lambda r: summ if r == "mig" else {"input_hash": "lạ", "stop_step": 72, "snapshot": {"year": 1991}}), \
                mock.patch.object(H, "read_meta", lambda r: metas.get(r, {})), mock.patch.object(H, "compiled_index", lambda: {c["hash"]: c}):
            B._FORM_CACHE.clear()
            f = B.branch_form("mig")                                                       # không có form đã lưu: dựng từ đầu vào đã biên dịch
            self.assertEqual(len(f["rows"]), 4)
            metas["mig"] = {"form": {"rows": [{"var": "x"}]}}
            self.assertEqual(B.branch_form("mig"), {"rows": [{"var": "x"}]})               # có form đã lưu thì dùng nó
            self.assertIsNone(B.branch_form("khong-co"))                                   # không có gì để dựng
            # get_bai: nhánh dựng được thì rẽ/nhập thêm được; không dựng được thì khoá kèm lý do ngắn
            i = B.create_bai("Dựng lại", REG, 1991)["id"]
            refs = B._load(i)[1]
            refs["branches"]["h"] = {"name": "Tái hiện", "head": "mig", "base": None, "fork_run": None, "fork_step": 0, "parent": "main", "created": 0, "hidden": False}
            refs["history_branch"] = "h"                                                   # nhập thêm chỉ được trên nhánh thuộc dòng của Tái hiện
            refs["branches"]["a"] = {"name": "A", "head": "mig", "base": None, "fork_run": None, "fork_step": 0, "parent": "h", "created": 1, "hidden": False}
            refs["branches"]["b"] = {"name": "B", "head": "khong-co", "base": None, "fork_run": None, "fork_step": 0, "parent": "h", "created": 2, "hidden": False}
            refs["branches"]["c"] = {"name": "C", "head": "mig", "base": None, "fork_run": None, "fork_step": 0, "parent": "main", "created": 3, "hidden": False}
            B._save(i, refs=refs)
            metas["mig"] = {}
            with mock.patch.object(H, "run_row", lambda d: {"id": d.name, "stop_step": 72, "year": 1991, "snapshot": f"{REG}@1991"}), \
                    mock.patch.object(B, "_has_checkpoint", lambda r: True):
                br = {x["id"]: x for x in B.get_bai(i)["branches"]}
            self.assertEqual((br["a"]["can_fork"], br["a"]["can_extend"], br["a"]["blocked"]), (True, True, None))
            self.assertEqual((br["b"]["can_fork"], br["b"]["can_extend"], br["b"]["blocked"]), (False, False, "Thiếu dữ liệu nhập"))
            self.assertEqual((br["c"]["can_fork"], br["c"]["can_extend"], br["c"]["extend_blocked"]), (True, False, "Chỉ nhập thêm được trên nhánh rẽ từ Tái hiện"))   # ngoài dòng Tái hiện
            fi = None
            with mock.patch.object(H, "read_summary", lambda r: summ):
                fi = B.fork_info(i, "a", 24)
            self.assertEqual((len(fi["rows"]), fi["dropped"]), (1, 3))                    # chỉ dòng chuỗi (mốc đầu tháng 18) bắt đầu trước tháng 24
            self.assertTrue(fi["rows"][0]["after_fork"])
            with mock.patch.object(H, "read_summary", lambda r: {"input_hash": "lạ", "stop_step": 72, "snapshot": {"year": 1991}}):
                with self.assertRaises(H.UiError) as cm:
                    B.fork_info(i, "b", 24)
            self.assertIn("thiếu dữ liệu nhập", cm.exception.message)


# ---------------------------------------------------------------- rẽ nhánh lồng nhau
def form(rows, year=1991):
    return {"mode": "verify", "start": {"region": REG, "year": year}, "rows": rows}


R_COFFEE = {"year": 1993, "month": "1", "var": "price.coffee", "op": "scale", "value": "1,3", "target": "WORLD"}           # A, tháng 24
R_MIG_LATE = {"year": 1996, "month": "1", "var": "policy.migration_freedom", "op": "set", "value": "0,9", "target": REG}      # A, sau tháng rẽ 48
R_LAND = {"year": 1995, "month": "1", "var": "policy.land_rights", "op": "set", "value": "0,7", "target": REG}                # A1, tháng 48
R_AID_LATE = {"year": 1998, "month": "1", "var": "policy.forest_protection", "op": "set", "value": "0,8", "target": REG}      # A1, sau tháng rẽ 72
R_FOREST = {"year": 1997, "month": "1", "var": "policy.land_rights", "op": "set", "value": "0,5", "target": REG}              # A1a, tháng 72


class NestedTests(TmpRoots):
    """main -> A (rẽ 1993) -> A1 (rẽ 1995, từ A) -> A1a (rẽ 1997, từ A1): cha, thừa hưởng, API."""

    def setUp(self):
        super().setUp()
        self.summ = {"m0": {"stop_step": 120, "snapshot": {"id": f"{REG}@1991", "year": 1991}, "mode": "verify", "runs": 30, "until": 120,
                            "intervened_vars": []}}
        self.meta = {}
        for k in ("A", "A1", "A1a"):
            self.summ[k] = {"stop_step": 120, "snapshot": {"id": f"{REG}@1991", "year": 1991}, "mode": "verify", "runs": 30, "until": 120}
        self.rowsA = [R_COFFEE, R_MIG_LATE]
        self.meta["A"] = {"form": form(self.rowsA)}
        self.pat = [mock.patch.object(H, "read_summary", lambda r: self.summ.get(r)), mock.patch.object(H, "read_meta", lambda r: self.meta.get(r, {})),
                    mock.patch.object(H, "check_id", lambda s, w="": s),
                    mock.patch.object(H, "run_row", lambda d: {"id": d.name, "stop_step": 120, "year": 1991, "desc": d.name, "snapshot": f"{REG}@1991", "ops": []})]
        for p in self.pat:
            p.start()
        self.bai = B.create_bai("Thử lồng nhau", REG, 1991)["id"]
        self.hist = B.commit_run(self.bai, "m0", new_branch={"role": "history"})["branch"]        # nhánh Tái hiện: cha của các nhánh

    def tearDown(self):
        for p in self.pat:
            p.stop()
        super().tearDown()

    def build_chain(self):
        i = self.bai
        B.commit_run(i, "A", base_run="m0", new_branch={"name": "A", "fork_run": "m0", "fork_step": 24})
        fi = B.fork_info(i, "a", 48)
        self.meta["A1"] = {"form": form(fi["rows"] + [R_LAND, R_AID_LATE])}
        B.commit_run(i, "A1", base_run="m0", new_branch={"name": "A1", "fork_run": fi["fork_run"], "fork_step": 48})
        fi2 = B.fork_info(i, "a1", 72)
        self.meta["A1a"] = {"form": form(fi2["rows"] + [R_FOREST])}
        B.commit_run(i, "A1a", base_run="m0", new_branch={"name": "A1a", "fork_run": fi2["fork_run"], "fork_step": 72})
        return fi, fi2

    def test_parent_chain_inherited_ops_and_depth_3(self):
        fi, fi2 = self.build_chain()
        # A1 thừa hưởng dòng cà phê của A (tháng 24 < 48) nhưng KHÔNG thừa hưởng dòng tháng 1/1996 (tháng 60 >= 48)
        self.assertEqual([r["var"] for r in fi["rows"]], ["price.coffee"])
        self.assertEqual(fi["dropped"], 1)
        self.assertEqual((fi["fork_run"], fi["fork_step"], fi["label"], fi["min_year"], fi["min_month"]), ("A", 48, "tháng 1 năm 1995", 1995, 1))
        self.assertEqual(fi["rows"][0]["targetName"], "Thế giới")                     # tên, không phải mã
        # A1a thừa hưởng cà phê + quyền đất của A1 (tháng 24, 48 < 72), không thừa hưởng dòng tháng 1/1998
        self.assertEqual([r["var"] for r in fi2["rows"]], ["price.coffee", "policy.land_rights"])
        self.assertEqual(fi2["dropped"], 1)
        d = B.get_bai(self.bai)
        br = {b["id"]: b for b in d["branches"]}
        self.assertEqual({k: br[k]["parent"] for k in ("a", "a1", "a1a")}, {"a": self.hist, "a1": "a", "a1a": "a1"})
        self.assertEqual(br[self.hist]["parent"], "main")
        self.assertTrue(all(B.history_chain(B._load(self.bai)[1], B.commits_by_branch(self.bai), k) for k in ("a", "a1", "a1a")))
        self.assertIsNone(br["main"]["parent"])
        self.assertEqual((br["a1"]["fork_run"], br["a1"]["fork_step"], br["a1a"]["fork_run"], br["a1a"]["fork_step"]), ("A", 48, "A1", 72))
        self.assertTrue(br["a1a"]["can_fork"])                                         # rẽ tiếp tới độ sâu bất kỳ
        # cha vẫn tìm được khi nhánh cha đã tiến thêm commit mới (Nhập thêm)
        B.commit_run(self.bai, "A-2", base_run="m0", branch="a")
        br = {b["id"]: b for b in B.get_bai(self.bai)["branches"]}
        self.assertEqual(br["a1"]["parent"], "a")
        # nhánh con bị xoá ref thì cháu nối lên ông
        B.delete_ref(self.bai, "a1", True)
        br = {b["id"]: b for b in B.get_bai(self.bai)["branches"]}
        self.assertEqual(br["a1a"]["parent"], "a")

    def test_fork_info_rules(self):
        self.build_chain()
        i = self.bai
        with self.assertRaises(H.UiError):                                              # quá khoảng đã chạy
            B.fork_info(i, "a", 999)
        self.assertEqual(B.fork_info(i, self.hist, 30)["rows"], [])                     # từ nhánh Tái hiện (form rỗng ở đây): không thừa hưởng gì
        with self.assertRaises(H.UiError):                                              # main là số thật: không có lần chạy để rẽ
            B.fork_info(i, "main", 30)
        self.assertEqual(B.fork_info(i, "a", None)["fork_step"], 120)                   # mặc định cuối đoạn đã chạy
        self.assertEqual([r["var"] for r in B.fork_info(i, "a", 24)["rows"]], [])       # dòng ở đúng tháng rẽ không thừa hưởng
        self.assertEqual(len(B.fork_info(i, "a", 25)["rows"]), 1)
        self.meta["A"] = {}
        with self.assertRaises(H.UiError) as cm:
            B.fork_info(i, "a", 30)
        self.assertIn("thiếu dữ liệu nhập", cm.exception.message)

    def test_check_inherit_requires_parent_rows_before_fork(self):
        cp = self.tmp / "a.compiled.json"
        v = H.validate_form(form([R_COFFEE, R_MIG_LATE]))
        self.assertTrue(v["ok"], v)
        cp.write_text(json.dumps(v["compiled"]), encoding="utf-8")
        self.meta["A"] = {"form": form(self.rowsA), "compiled": str(cp)}
        ok = H.validate_form(form([R_COFFEE, R_LAND]))["compiled"]
        B.check_inherit(ok, "A", 48)                                                    # giữ dòng trước tháng 48: được
        missing = H.validate_form(form([R_LAND]))["compiled"]
        with self.assertRaises(H.UiError) as cm:
            B.check_inherit(missing, "A", 48)                                           # bỏ mất dòng cà phê: bị từ chối
        self.assertIn("Giữ nguyên các dòng của nhánh cha trước tháng 1 năm 1995", cm.exception.message)
        B.check_inherit(missing, "A", 24)                                               # rẽ ở tháng 24 thì dòng cà phê chưa thuộc phần thừa hưởng

    def test_row_step(self):
        rs = lambda row: B.row_step(row, REG, 1991)  # noqa: E731
        self.assertEqual(rs({"year": 1993, "month": "6", "var": "price.coffee", "op": "scale", "value": "1,3", "target": "WORLD"}), 29)
        self.assertEqual(rs({"year": 1991, "month": "", "var": "price.coffee", "op": "scale", "value": "1,3", "target": "WORLD"}), 0)
        ser = {"var": "price.coffee", "op": "series", "target": "WORLD", "year": "", "month": "", "value": "1992-07: 1; 1993-07: 2"}
        self.assertEqual(rs(ser), 18)
        self.assertIsNone(rs({"year": "abc", "var": "price.coffee", "op": "scale", "value": "1", "target": "WORLD"}))

    def test_row_step_series_first_point_before_t(self):
        """Dòng chuỗi có t (1995) sau mốc đầu (1992-07): compile.py lấy tháng bắt đầu = mốc đầu (18), không phải t (48)."""
        row = {"year": 1995, "month": "1", "var": "price.coffee", "op": "series", "target": "WORLD", "value": "1992-07: 1; 1996-07: 2"}
        v = H.validate_form(form([row]))
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["compiled"]["interventions"][0]["step"], 18)                  # chứng cứ: bộ biên dịch dùng mốc đầu
        self.assertEqual(B.row_steps(row, REG, 1991), (18, 66))
        keep, dropped = B.inherited_rows([row], 24, 1991, REG)                           # rẽ ở tháng 24: dòng đã bắt đầu từ tháng 18, được giữ
        self.assertEqual((len(keep), dropped), (1, 0))
        self.assertTrue(keep[0]["after_fork"])                                           # còn mốc sau tháng rẽ: chuỗi vẫn chạy theo nhánh cha
        keep, dropped = B.inherited_rows([row], 18, 1991, REG)                           # rẽ đúng tháng 18: dòng bắt đầu từ tháng rẽ, không thừa hưởng
        self.assertEqual((len(keep), dropped), (0, 1))
        keep, dropped = B.inherited_rows([row], 67, 1991, REG)                           # rẽ sau mốc cuối: giữ, không còn mốc nào sau tháng rẽ
        self.assertEqual((len(keep), dropped), (1, 0))
        self.assertNotIn("after_fork", keep[0])
        # kiểm tra cùng quy tắc với check_inherit: con giữ dòng thì phần trước tháng rẽ trùng cha
        child = H.validate_form(form(keep))["compiled"]
        parent = H.validate_form(form([row]))["compiled"]
        self.assertEqual([r for r in child["interventions"] if r["step"] < 24], [r for r in parent["interventions"] if r["step"] < 24])


@unittest.skipUnless((H.ROOT / "data" / "snapshots" / f"{REG}@1991").exists(), "chưa có ảnh chụp")
class CommonRandomNumbersTests(unittest.TestCase):
    """Rẽ nhánh = chạy lại từ đầu với các dòng thừa hưởng; seed không phụ thuộc đầu vào (D16) nên con trùng bit với cha tới tháng rẽ."""

    @classmethod
    def setUpClass(cls):
        import numpy as np
        import pandas as pd
        cls.pd = pd
        cls.tmp = tempfile.TemporaryDirectory()
        t = Path(cls.tmp.name)
        a = [R_COFFEE, R_MIG_LATE]
        a1 = B.inherited_rows(a, 48, 1991, REG)[0] + [R_LAND, R_AID_LATE]
        a1a = B.inherited_rows(a1, 72, 1991, REG)[0] + [R_FOREST]
        cls.forms = {"main": [], "A": a, "A1": a1, "A1a": a1a}
        cls.series, cls.members = {}, {}
        for k, rows in cls.forms.items():
            v = H.validate_form(form(rows))
            assert v["ok"], v
            (t / f"{k}.compiled.json").write_text(json.dumps(v["compiled"]), encoding="utf-8")
            p = subprocess.run([sys.executable, "-m", "engine.run", str(t / f"{k}.compiled.json"), "--snapshots", "data/snapshots", "--runs", "2",
                                "--until", "96", "--no-pause", "--quiet", "--out", str(t / k)], cwd=str(H.ROOT), env=H.utf8_env(), capture_output=True,
                               text=True, encoding="utf-8")
            assert p.returncode == 0, p.stderr[-500:]
            cls.series[k] = pd.read_parquet(t / k / "series.parquet")
            with np.load(t / k / "members.npz", allow_pickle=True) as z:
                cls.members[k] = {n: z[n] for n in z.files if n != "meta"}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def same_before(self, parent, child, fork):
        key = ["var", "level", "unit_id", "step"]
        a = self.series[parent][self.series[parent].step < fork].set_index(key).sort_index()
        b = self.series[child][self.series[child].step < fork].set_index(key).sort_index()
        self.assertGreater(len(a), 0)
        self.assertTrue(a[["p10", "p50", "p90"]].equals(b[["p10", "p50", "p90"]]), f"{child} khác {parent} trước tháng {fork}")

    def same_members_before(self, parent, child, fork):
        """Từng tháng (members.npz: mỗi lần chạy, mọi ô, mọi tỉnh): bản ghi 0..fork-1 (gồm bản ghi tháng rẽ - 1) giống từng bit.
        Bản ghi s là trạng thái sau s bước; thao tác của tháng `fork` mới tác động ở bước đó, nên bản ghi `fork` cũng còn trùng."""
        a, b = self.members[parent], self.members[child]
        self.assertEqual(set(a), set(b))
        checked = 0
        for name in a:
            if a[name].dtype.kind not in "fiu" or a[name].ndim < 2 or a[name].shape[0] <= fork:
                continue
            x, y = a[name][: fork + 1], b[name][: fork + 1]
            self.assertEqual(x.shape, y.shape, name)
            self.assertTrue(x.tobytes() == y.tobytes(), f"{child} khác {parent} ở {name} trước tháng {fork}")
            checked += 1
        self.assertGreater(checked, 20)

    def differs_after(self, parent, child, fork):
        key = ["var", "level", "unit_id", "step"]
        a = self.series[parent][self.series[parent].step >= fork + 12].set_index(key).sort_index()
        b = self.series[child][self.series[child].step >= fork + 12].set_index(key).sort_index()
        self.assertFalse(a[["p50"]].equals(b[["p50"]]), f"{child} không khác {parent} sau tháng {fork}")

    def test_children_identical_to_parent_until_fork(self):
        self.same_before("main", "A", 24)
        self.same_before("A", "A1", 48)
        self.same_before("A1", "A1a", 72)
        self.same_before("main", "A1", 24)                                              # cháu trùng ông tới tháng 24 (trước dòng đầu của A)
        self.same_before("main", "A1a", 24)
        # sau tháng rẽ thì khác (các dòng mới có tác dụng); dòng của cha sau tháng rẽ không có ở con
        self.differs_after("main", "A", 24)
        self.differs_after("A", "A1", 48)
        self.differs_after("A1", "A1a", 72)

    def test_monthly_records_identical_until_fork_including_k_minus_1(self):
        self.same_members_before("main", "A", 24)
        self.same_members_before("A", "A1", 48)
        self.same_members_before("A1", "A1a", 72)
        self.same_members_before("main", "A1a", 24)
        # ngay sau tháng rẽ thì bản ghi đã khác (nên phép so ở trên có nghĩa, không phải so hai thứ luôn giống nhau)
        a, b = self.members["main"]["world|price.coffee"], self.members["A"]["world|price.coffee"]
        self.assertTrue((a[:25] == b[:25]).all())
        self.assertFalse((a[25:] == b[25:]).all())

    def test_late_parent_rows_not_inherited(self):
        self.assertEqual([r["var"] for r in self.forms["A1"]], ["price.coffee", "policy.land_rights", "policy.forest_protection"])
        self.assertNotIn("policy.migration_freedom", [r["var"] for r in self.forms["A1"]])
        self.assertNotIn("policy.forest_protection", [r["var"] for r in self.forms["A1a"]][:2])


# ---------------------------------------------------------------- API và api_run
class FakeEngine:
    def __init__(self):
        self.summaries, self.calls = {}, []

    def __call__(self, args, on_line, job):
        self.calls.append(args)
        compiled = args[args.index("engine.run") + 1]
        until = int(args[args.index("--until") + 1])
        base = "goc-" in compiled
        rid = "base0000001" if base else f"run{len(self.calls):08d}"
        if "--runs" in args:
            n = int(args[args.index("--runs") + 1])
        else:                                                       # chạy tiếp: số lần chạy giữ của điểm dừng
            n = self.summaries[args[args.index("--resume") + 1].split("/")[1]]["runs"]
        self.summaries[rid] = {"stop_step": until, "stop_reason": "until", "until": until, "unused_levers": [], "mode": "verify", "runs": n,
                               "snapshot": {"id": f"{REG}@1991", "year": 1991, "hash": "snaphash"}, "model_fingerprint": "fpT", "params_hash": "ph1"}
        on_line(f"Kết quả ở: runs\\{rid}")
        return 0, []


class ApiFixture(TmpRoots):
    """Máy chủ với engine giả (không có test); mô hình mặc định ĐÃ pass để rẽ nhánh được, ca thử đổi `self.overall` khi cần."""

    overall = "pass"

    def setUp(self):
        super().setUp()
        self.inputs = []                                                 # các biểu mẫu đã ghi thành đầu vào
        self.eng = FakeEngine()
        self.mgr = J.JobManager(execute=self.eng)
        real_read = H.read_json
        self.pat = [mock.patch.object(SV, "MANAGER", self.mgr), mock.patch.object(H, "read_summary", self.eng.summaries.get),
                    mock.patch.object(H, "write_meta", lambda rid, data: None), mock.patch.object(H, "expected_run_id", lambda *a, **k: None),
                    mock.patch.object(H, "get_compare", lambda *a, **k: {}),
                    mock.patch.object(H, "write_inputs", self.fake_inputs), mock.patch.object(H, "write_base_inputs", self.fake_base),
                    mock.patch.object(H, "read_meta", lambda r: {}),
                    mock.patch.object(B, "pass_status", lambda bai: {"overall": self.overall}), mock.patch.object(H, "fingerprint", lambda: "fpT"),
                    mock.patch.object(H, "read_json", lambda p: real_read(p) if str(p).startswith(str(self.tmp)) or "snapshots" in str(p) or "catalog" in str(p) or "gazetteer" in str(p) or "inputs" not in str(p) else {"hash": "x"})]
        for p in self.pat:
            p.start()

    def tearDown(self):
        for p in self.pat:
            p.stop()
        super().tearDown()

    def fake_inputs(self, form_, stamp=None):
        self.inputs.append(form_)
        return H.ROOT / "inputs" / "ui" / "x.yaml", H.ROOT / "inputs" / "ui" / "x.compiled.json", {}

    def fake_base(self, snap, mode="verify"):
        return H.ROOT / "inputs" / "ui" / "goc-x.yaml", H.ROOT / "inputs" / "ui" / "goc-x.compiled.json", {}

    def wait(self):
        for _ in range(300):
            if not self.mgr.busy():
                return
            time.sleep(0.02)
        self.fail("lần chạy không xong")

    def mk_bai(self, runs=2):
        i = SV.api_bai_create({"name": "Thử", "region": REG, "year": 1991, "runs": runs})["bai"]
        self.wait()
        refs = B._load(i)[1]
        return i, refs["history_branch"], refs["branches"][refs["history_branch"]]["head"]

    ROW = {"year": 1993, "month": "6", "var": "price.coffee", "op": "scale", "value": "1,5", "target": "WORLD"}

    def mk_branch(self, name="Cà phê ×1,5", until_year=1996):
        """Nhánh rẽ từ nhánh Tái hiện ở tháng 12. Trả về (Bài, mã nhánh, lần chạy đầu nhánh)."""
        i, hist, hh = self.mk_bai()
        SV.api_run({"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": until_year, "branch_name": name, "fork_run": hh, "fork_step": 12, "from_branch": hist})
        self.wait()
        refs = B._load(i)[1]
        bid = next(k for k in refs["branches"] if k not in ("main", hist))
        return i, bid, refs["branches"][bid]["head"]



class ApiTests(ApiFixture):
    def test_create_bai_creates_history_branch_with_history_inputs(self):
        r = SV.api_bai_create({"name": "Thử", "region": REG, "year": 1991, "runs": 2})
        self.wait()
        j = self.mgr.get(r["job"])
        self.assertEqual(j["state"], "done", j)
        self.assertEqual((j["result"]["bai"], j["result"]["history"], j["phases"]), (r["bai"], True, ["branch"]))
        refs = B._load(r["bai"])[1]
        self.assertIsNone(refs["branches"]["main"]["head"])                              # main là số thật
        hist = refs["branches"][refs["history_branch"]]
        self.assertEqual((hist["name"], hist["head"], hist["parent"], hist["fork_run"], hist["fork_step"]), ("Tái hiện", "run00000001", "main", None, 0))
        self.assertNotIn("baseline", refs)                                               # D18c: không còn "Không nhập gì"
        self.assertEqual(len(self.eng.calls), 1)
        args = self.eng.calls[0]                                                         # R mặc định theo người dùng chọn, chạy tới năm cuối máy chạy được
        self.assertEqual((args[args.index("--runs") + 1], int(args[args.index("--until") + 1])), ("2", (H.MAX_YEAR - 1991 + 1) * 12))
        f = self.inputs[0]                                                               # đầu vào = số thật (giá cà phê thật) từ năm bắt đầu
        self.assertEqual(f["start"], {"region": REG, "year": 1991})
        self.assertIn("price.coffee", [x["var"] for x in f["rows"]])
        self.assertTrue(all(x.get("src") for x in f["rows"]))
        self.assertTrue(f["history"])                                                    # còn nguyên số thật nên giữ nhãn Theo lịch sử
        self.assertEqual([e["op"] for e in B.read_log(r["bai"])], ["create_bai", "create_branch", "commit"])
        self.assertEqual(json.loads((B.RUNMETA_DIR / "run00000001.json").read_text(encoding="utf-8"))["bai"], [r["bai"]])
        self.assertEqual(B._load(r["bai"])[0]["pack"], "tay-nguyen-ca-phe")

    def test_api_run_new_branch_then_commit_on_it(self):
        i, hist, hh = self.mk_bai()
        row = self.ROW
        body = {"bai": i, "form": form([row]), "runs": 2, "until_year": 1996, "branch_name": "Cà phê ×1,5", "fork_run": hh, "fork_step": 12, "from_branch": hist}
        r2 = SV.api_run(body)
        self.wait()
        refs = B._load(i)[1]
        bid = next(k for k in refs["branches"] if k not in ("main", hist))
        self.assertEqual((refs["branches"][bid]["name"], refs["branches"][bid]["parent"], refs["branches"][bid]["base"]), ("Cà phê ×1,5", hist, hh))
        self.assertEqual(len(self.eng.calls), 2)                                         # nhánh Tái hiện + nhánh này: không chạy lại lần chạy gốc
        head1 = refs["branches"][bid]["head"]
        self.assertTrue(head1.startswith("run"))
        self.assertEqual(r2["bai"], i)
        # commit tiếp trên nhánh = nhập thêm từ đầu nhánh: ref dời, nhật ký thêm dòng commit
        n_log = len(B.read_log(i))
        SV.api_run({"bai": i, "branch": bid, "from_run": head1, "form": form([row]), "runs": 2, "until_year": 1997})
        self.wait()
        refs = B._load(i)[1]
        head2 = refs["branches"][bid]["head"]
        self.assertNotEqual(head1, head2)
        self.assertEqual([e["op"] for e in B.read_log(i)][n_log:], ["commit"])
        self.assertEqual(len(B.commits_by_branch(i, refs)[bid]), 2)

    def test_commit_on_branch_requires_branch_head(self):
        i, bid, head1 = self.mk_branch()
        base = {"bai": i, "branch": bid, "form": form([self.ROW]), "runs": 2, "until_year": 1997}
        before = B.read_log(i)
        hh = B.history_head(B._load(i)[1])
        for extra in ({}, {"from_run": hh}, {"from_run": "run99999999"}):                  # không có / lần chạy của nhánh khác / lạ
            with self.assertRaises(H.UiError, msg=str(extra)) as cm:
                SV.api_run(dict(base, **extra))
            self.assertEqual(cm.exception.message, "Nhập thêm cần bắt đầu từ lần chạy mới nhất của nhánh.")
        with self.assertRaises(H.UiError) as cm:
            SV.api_run(dict(base, from_run=head1, runs=3))                                   # nhập thêm giữ nguyên số lần chạy
        self.assertIn("2 lần", cm.exception.message)
        self.assertEqual(B.read_log(i), before)
        # commit_run cũng giữ luật ở phía lưu trữ: head đã đổi thì không ghi đè
        with self.assertRaises(H.UiError):
            B.commit_run(i, "run7", base_run=hh, branch=bid, expect_head="run-cu")
        self.assertEqual(B._load(i)[1]["branches"][bid]["head"], head1)

    def test_fork_must_match_parent_runs_and_range(self):
        i, bid, head1 = self.mk_branch()                    # nhánh cha: 2 lần chạy, chạy tới tháng 72
        hh = B.history_head(B._load(i)[1])
        fork = {"bai": i, "form": form([self.ROW]), "runs": 2, "until_year": 1997, "fork_run": head1, "fork_step": 24, "from_branch": bid,
                "branch_name": "Con"}
        n_log = len(B.read_log(i))
        for kw, frag in [({"runs": 3}, "2 lần"),                                            # R khác cha: không trùng bit tới tháng rẽ
                         ({"runs": 30}, "2 lần"),
                         ({"until_year": 1992}, "Chọn năm kết thúc sau tháng 1 năm 1993"),    # kết thúc ở/ trước tháng rẽ
                         ({"until_year": 1993, "fork_step": 24}, None),                      # 1993 = tháng 36 > 24: hợp lệ về năm kết thúc
                         ({"fork_step": 73}, "khoảng nhánh cha đã chạy"),                   # sau điểm cha dừng (72)
                         ({"from_branch": "main"}, "không chứa lần chạy này"),               # main là số thật, không sở hữu lần chạy của nhánh cha
                         ({"fork_run": "run99999999"}, "Không thấy lần chạy")]:
            if frag is None:
                continue
            with self.assertRaises(H.UiError, msg=str(kw)) as cm:
                SV.api_run(dict(fork, **kw))
            self.assertIn(frag, cm.exception.message, kw)
        self.assertEqual(len(B.read_log(i)), n_log)                                          # bị từ chối thì không ghi gì
        SV.api_run(fork)                                                                    # R bằng cha, trong khoảng đã chạy: được
        self.wait()
        refs = B._load(i)[1]["branches"]
        child = next(v for k, v in refs.items() if v["name"] == "Con")
        self.assertEqual((child["parent"], child["fork_run"], child["fork_step"]), (bid, head1, 24))
        # nhánh rẽ từ nhánh Tái hiện cũng phải đúng R của nó
        with self.assertRaises(H.UiError):
            SV.api_run({"bai": i, "form": form([self.ROW]), "runs": 7, "until_year": 1996, "fork_run": hh, "fork_step": 12})

    def test_fork_info_returns_runs_and_parent_range(self):
        i, bid, head1 = self.mk_branch()
        with mock.patch.object(H, "read_meta", lambda r: {"form": form([self.ROW])} if r == head1 else {}):
            fi = B.fork_info(i, bid, 24)
        self.assertEqual((fi["runs"], fi["stop_step"], fi["until"], fi["until_year"], fi["fork_step"]), (2, 72, 72, 1996, 24))
        self.assertEqual((fi["min_year"], fi["min_month"]), (1993, 1))
        self.assertEqual(len(fi["rows"]), 0)                                                 # dòng cà phê bắt đầu tháng 29 >= 24: không thừa hưởng
        self.assertEqual(fi["dropped"], 1)

    def test_create_bai_validates_before_creating(self):
        busy = threading.Event()
        for body, msg in [({"name": "A", "region": REG, "year": 1991, "until_year": 2030}, f"Năm kết thúc từ 1991 đến {H.MAX_YEAR}."),
                          ({"name": "A", "region": REG, "year": 1991, "until_year": "abc"}, "Năm kết thúc cần là số."),
                          ({"name": "A", "region": REG, "year": 1991, "until_year": 1990}, f"Năm kết thúc từ 1991 đến {H.MAX_YEAR}."),
                          ({"name": "A", "region": REG, "year": 1991, "runs": 1}, "Số lần chạy từ 2 đến 200."),
                          ({"name": "", "region": REG, "year": 1991}, "Đặt tên Bài từ 1 đến 80 ký tự.")]:
            with self.assertRaises(H.UiError, msg=str(body)) as cm:
                SV.api_bai_create(body)
            self.assertEqual(cm.exception.message, msg)
            self.assertEqual(B.list_bai()["bai"], [], body)                                  # không để lại Bài trống
        # chỗ chạy đã bị chiếm: không tạo Bài (kể cả khi bị chiếm đúng lúc tạo)
        j = J.Job("run", "x")
        self.mgr.jobs[j.id] = j
        with self.assertRaises(H.UiError) as cm:
            SV.api_bai_create({"name": "A", "region": REG, "year": 1991})
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual(B.list_bai()["bai"], [])
        with self.assertRaises(H.UiError):
            self.mgr.start({"snapshot_id": "x", "runs": 2, "until": 12}, before=lambda: B.create_bai("B", REG, 1991))
        self.assertEqual(B.list_bai()["bai"], [])
        del self.mgr.jobs[j.id]

    def test_bai_names_unique(self):
        a = SV.api_bai_create({"name": "Cùng tên", "region": REG, "year": 1991, "runs": 2})
        self.wait()
        b = SV.api_bai_create({"name": "cùng TÊN", "region": REG, "year": 1991, "runs": 2})
        self.wait()
        c = B.create_bai("Cùng tên", REG, 1991)
        names = sorted(x["name"].casefold() for x in B.list_bai()["bai"])
        self.assertEqual(names, ["cùng tên", "cùng tên (2)", "cùng tên (3)"])
        self.assertEqual(len({a["bai"], b["bai"], c["id"]}), 3)

    def test_commit_failure_retries_and_reports(self):
        calls = []
        metas = []

        def flaky(base, branch):
            calls.append(1)
            if len(calls) < 3:
                raise OSError("khoá")
            return {"bai": "b", "branch": "x"}

        def always(base, branch):
            raise PermissionError("không ghi được")

        with mock.patch.object(J, "COMMIT_DELAY", 0), mock.patch.object(H, "write_meta", lambda rid, d: metas.append((rid, d))):
            base = {"snapshot_id": f"{REG}@1991", "mode": "verify", "runs": 2, "until": 60, "base_run": "hist0000001",
                    "branch_compiled": "inputs/ui/x.compiled.json", "form": {}, "label": "x", "pending": {"bai": "bai-x-123456", "branch": "main"}}
            self.mgr.start(dict(base, on_commit=flaky), wait=True)
            j = self.mgr.get(list(self.mgr.jobs)[-1])
            self.assertEqual((j["state"], len(calls), j["result"].get("branch")), ("done", 3, "x"))
            self.assertNotIn("commit_error", j["result"])
            self.mgr.start(dict(base, on_commit=always), wait=True)
            j = self.mgr.get(list(self.mgr.jobs)[-1])
            self.assertEqual(j["state"], "done")                                             # lần chạy vẫn xong
            self.assertEqual(j["result"]["commit_error"], J.COMMIT_ERROR)
        self.assertTrue(all(d == {"bai_pending": {"bai": "bai-x-123456", "branch": "main"}} for _, d in metas if "bai_pending" in d))
        self.assertTrue(any("bai_pending" in d for _, d in metas))

    def test_cancel_after_commit_is_ignored(self):
        committed = []
        mgr = self.mgr

        def hook(base, branch):
            committed.append(1)
            mgr.cancel(list(mgr.jobs)[-1])                                                   # người dùng bấm Huỷ ngay sau khi ghi
            return {"bai": "b", "branch": "x"}

        base = {"snapshot_id": f"{REG}@1991", "mode": "verify", "runs": 2, "until": 60, "base_run": "hist0000001",
                "label": "x", "branch_compiled": "inputs/ui/x.compiled.json", "form": {}, "on_commit": hook}
        mgr.start(base, wait=True)
        j = mgr.get(list(mgr.jobs)[-1])
        self.assertEqual((j["state"], j["error"], committed), ("done", None, [1]))           # không "Đã huỷ." cho nhánh đã tạo
        # huỷ trước khi ghi: không ghi gì
        committed.clear()
        done = threading.Event()

        def engine(args, on_line, job):
            job.cancel = True
            return self.eng(args, on_line, job)

        m2 = J.JobManager(execute=engine)
        m2.start(base, wait=True)
        j = m2.get(list(m2.jobs)[-1])
        self.assertEqual((j["state"], j["error"], committed), ("error", "Đã huỷ.", []))
        # cancel() trên lần chạy đã ghi không đổi cờ
        j2 = J.Job("run", "y")
        j2.committed = True
        mgr.jobs[j2.id] = j2
        mgr.cancel(j2.id)
        self.assertFalse(j2.cancel)

    def test_api_run_rules(self):
        i, hist, hh = self.mk_bai()
        row = {"year": 1993, "month": "6", "var": "price.coffee", "op": "scale", "value": "1,5", "target": "WORLD"}
        f = form([row])
        for body, msg in [({"bai": "../x", "form": f}, "Không thấy Bài này."), ({"bai": "khong-co-123456", "form": f}, "Không thấy Bài này."),
                          ({"bai": i, "form": f, "branch": "main"}, "Lịch sử không nhập thêm được."),
                          ({"bai": i, "form": f, "branch": "khong-co"}, "Không thấy nhánh này."),
                          ({"bai": i, "form": f, "fork_step": 12}, "Chọn nhánh để rẽ."),
                          ({"bai": i, "form": form([row], year=1992)}, "Bài này bắt đầu từ nơi hoặc năm khác.")]:
            with self.assertRaises(H.UiError, msg=str(body)) as cm:
                SV.api_run(body)
            self.assertEqual(cm.exception.message, msg)
        self.assertEqual([e["op"] for e in B.read_log(i)], ["create_bai", "create_branch", "commit"])      # không ghi gì thêm khi bị từ chối

    def test_archived_bai_rejects_run(self):
        i, hist, hh = self.mk_bai()
        bj = B._load(i)[0]
        bj["archived"] = True
        B._save(i, bai=bj)
        with self.assertRaises(H.UiError) as cm:
            SV.api_run({"bai": i, "form": form([{"year": 1993, "var": "price.coffee", "op": "scale", "value": "1,5", "target": "WORLD"}])})
        self.assertEqual(cm.exception.message, "Bài này chỉ để xem.")


class HttpTests(TmpRoots):
    def setUp(self):
        super().setUp()
        self.srv = SV.make_server(0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def call(self, method, path, body=None, headers=None):
        h = {"Content-Type": "application/json"} if body is not None else {}
        h.update(headers or {})
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(body).encode("utf-8") if body is not None else None, h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_path_traversal_ids_rejected_everywhere(self):
        for bad in ("..", "%2e%2e", "..%2f..%2fetc", "a%5cb", "A", "x" * 120, "%00"):
            for method, suffix, body in [("GET", "", None), ("GET", "/fork?branch=main", None), ("POST", "/rename", {"name": "x"}),
                                         ("POST", "/hide", {"branch": "main"}), ("POST", "/branch", {"name": "x"}), ("POST", "/delete_ref", {"branch": "x", "confirm": True})]:
                s, d = self.call(method, f"/api/bai/{bad}{suffix}", body)
                self.assertIn(s, (400, 404), (bad, suffix))
                self.assertIn("error", d)
        s, d = self.call("POST", "/api/bai", {"name": "x", "region": "../x", "year": 1991})
        self.assertEqual(s, 400)
        s, d = self.call("GET", "/api/bai/khong-co-123456")
        self.assertEqual((s, d["error"]), (404, "Không thấy Bài này."))
        s, d = self.call("POST", "/api/bai/khong-co-123456/dang-nghi", {})
        self.assertEqual(s, 404)
        self.assertFalse(list(self.tmp.glob("**/etc")))

    def test_list_get_and_branch_actions(self):
        b = B.create_bai("Thử", REG, 1991)
        i = b["id"]
        s, d = self.call("GET", "/api/bai")
        self.assertEqual([x["id"] for x in d["bai"]], [i])
        for k in ("id", "name", "scope", "start_year", "branches", "updated", "archived"):
            self.assertIn(k, d["bai"][0])
        s, d = self.call("GET", f"/api/bai/{i}")
        self.assertEqual((s, d["refs"]["main"], [x["id"] for x in d["branches"]]), (200, "main", ["main"]))
        s, d = self.call("POST", f"/api/bai/{i}/rename", {"name": "Tên mới"})
        self.assertEqual((s, d["name"]), (200, "Tên mới"))
        s, d = self.call("POST", f"/api/bai/{i}/rename", {"name": ""})
        self.assertEqual((s, d["error"]), (400, "Đặt tên Bài từ 1 đến 80 ký tự."))
        s, d = self.call("POST", f"/api/bai/{i}/branch", {"name": "Nhánh một"})
        self.assertEqual((s, d["error"]), (400, "Chỉ rẽ nhánh được từ Tái hiện."))      # chưa có nhánh Tái hiện
        B.commit_run(i, "h0", new_branch={"role": "history"})
        s, d = self.call("POST", f"/api/bai/{i}/branch", {"name": "Nhánh một"})
        self.assertEqual((s, d["error"]), (400, "Mô hình chưa pass, chưa rẽ nhánh được."))      # chưa pass
        with mock.patch.object(B, "pass_status", lambda bai: {"overall": "pass"}):
            s, d = self.call("POST", f"/api/bai/{i}/branch", {"name": "Nhánh một"})
        self.assertEqual((s, d["id"], d["parent"]), (200, "nhanh-mot", "tai-hien"))
        s, d = self.call("POST", f"/api/bai/{i}/hide", {"branch": "nhanh-mot"})
        self.assertEqual((s, d["hidden"]), (200, True))
        s, d = self.call("POST", f"/api/bai/{i}/unhide", {"branch": "nhanh-mot"})
        self.assertEqual((s, d["hidden"]), (200, False))
        s, d = self.call("POST", f"/api/bai/{i}/delete_ref", {"branch": "nhanh-mot"})
        self.assertEqual(s, 400)                                                         # chưa xác nhận
        s, d = self.call("POST", f"/api/bai/{i}/delete_ref", {"branch": "nhanh-mot", "confirm": True})
        self.assertEqual((s, d["deleted"]), (200, True))
        s, d = self.call("POST", f"/api/bai/{i}/hide", {"branch": "main"})
        self.assertEqual((s, d["error"]), (400, "Lịch sử không ẩn được."))

    def test_host_origin_checks_apply(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/bai", None, {"Host": "evil.example:%d" % self.port})
        self.assertEqual(c.getresponse().status, 403)
        c.close()
        s, d = self.call("POST", "/api/bai/x-123456/rename", {"name": "a"}, {"Origin": "http://evil.example"})
        self.assertEqual(s, 403)


if __name__ == "__main__":
    unittest.main()
