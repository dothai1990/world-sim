"""Chụp các màn của Bài (Edge không giao diện, Playwright).
Chạy: WSIM_PORT=8780 python ui/screenshots/bai_shots.py   (máy chủ chạy với --dev ở cổng đó: Rẽ nhánh từ đây chỉ bật khi mô hình đã pass hoặc ở chế độ phát triển; Bài đã nâng lên bản 0.3)
Ghi: bai_menu.png (menu Bài ở thanh trên), bai_map_new.png (bản đồ có "Bài mới tại đây"), bai_new_dialog.png (hộp tạo Bài),
bai_branches.png (trang Nhánh có menu của nhánh), bai_extend.png (Nhập ở chế độ "Nhập thêm"), bai_fork.png (Nhập sau "Rẽ nhánh từ đây"),
bai_nested.png (cây sâu 3 tầng, dữ liệu giả chỉ chèn vào trình duyệt qua page.route).
Không tạo Bài hay chạy engine: chỉ đọc và mở hộp thoại."""
import json, os, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = os.environ.get("WSIM_PORT", "8774")
URL = f"http://127.0.0.1:{PORT}/"
OUT = Path(__file__).parent


def shoot(pg, name, full=False):
    pg.screenshot(path=str(OUT / name), full_page=full)
    print("ok", name)


def api(pg, path):
    return pg.evaluate("p => fetch(p).then(r => r.json())", path)


def nested_fixture():
    """main -> A (rẽ 1993) -> A1 (rẽ 1995) -> A1a (rẽ 1997), cộng một nhánh bên và một nhánh đã ẩn."""
    snap = "REG.TAY_NGUYEN@1991"

    def run(rid, stop=120, ops=None):
        return {"id": rid, "snapshot": snap, "year": 1991, "runs": 30, "start_step": 0, "stop_step": stop, "stop_reason": "until",
                "stop_label": "tháng 1 năm 2001", "desc": rid, "is_base": False, "from_run": None, "base_run": None, "kind": "branch",
                "compares": [], "intervened": [], "date": "2026-12-08 10:00", "ts": 1.0, "fp_ok": True, "until": stop, "ops": ops or []}

    def op(step, text):
        return {"step": step, "month_label": "", "text": text}

    def br(bid, name, head, parent, fork, ops, hidden=False, main=False):
        return {"id": bid, "name": name, "head": head, "base": None if main else "m0", "fork_run": None, "fork_step": fork, "parent": parent,
                "created": 1, "hidden": hidden, "main": main, "role": "main" if main else None, "fork_block": None, "compare_base": None, "commits": [head], "can_fork": True, "can_extend": not main, "extend_blocked": None, "blocked": None, "has_form": True,
                "run": None if main else run(head, ops=ops)}
    cof, land, forest = op(24, "Giá cà phê thế giới ×1,3"), op(48, "Quyền dùng đất = 0,7"), op(72, "Mức bảo vệ rừng = 0,5")
    bs = [br("main", "Lịch sử", "m0", None, None, [], main=True),
          br("a", "Nếu giá cà phê thế giới ×1,3 · từ 1993", "A", "main", 24, [cof]),
          br("a1", "Nếu giá cà phê thế giới ×1,3 · từ 1993 › Quyền dùng đất = 0,7 · từ 1995", "A1", "a", 48, [cof, land]),
          br("a1a", "Nếu giá cà phê thế giới ×1,3 · từ 1993 › Quyền dùng đất = 0,7 · từ 1995 › Mức bảo vệ rừng = 0,5 · từ 1997", "A1a", "a1", 72, [cof, land, forest]),
          br("b", "Nếu tự do đi lại, định cư = 0,9 · từ 1994", "B", "main", 36, [op(36, "Tự do đi lại, định cư = 0,9")]),
          br("c", "Nếu viện trợ ×0,2 · từ 1996", "C", "main", 60, [op(60, "Viện trợ ×0,2")], hidden=True)]
    bs[0].update({"name": "Lịch sử", "run": None, "head": None, "can_fork": False})      # main là số thật: không có lần chạy
    bai = {"schema": "wsim-bai/0.3", "id": "thu-long-nhau-abcdef", "name": "Thử lồng nhau", "scope": ["REG.TAY_NGUYEN"], "start_year": 1991,
           "snapshots": {"REG.TAY_NGUYEN": snap}, "mode": "verify", "created": 1, "archived": False, "pack": "tay-nguyen-ca-phe", "targets": []}
    lst = {"bai": [{"id": bai["id"], "name": bai["name"], "scope": bai["scope"], "start_year": 1991, "place": "Tây Nguyên", "branches": 5, "updated": 1, "archived": False, "mode": "verify"}]}
    return bai, bs, lst


def fake_series(route):
    from urllib.parse import urlparse, parse_qs
    q = parse_qs(urlparse(route.request.url).query)
    rid, var = q["run"][0], q["var"][0]
    v0, g = {"pop.total": (3262880.0, 0.018), "land.forest_frac": (0.448, -0.012), "land.coffee_ha": (46392.0, 0.09)}[var]
    k = (sum(map(ord, rid)) % 9 - 4) * 0.01
    steps = list(range(0, 121, 12))
    p50 = [v0 * (1 + g * s / 12) * (1 + (0 if rid == "m0" else k * s / 12)) for s in steps]
    route.fulfill(status=200, content_type="application/json", body=json.dumps({"var": var, "label": var, "start_year": 1991, "steps": steps, "p10": p50, "p50": p50, "p90": p50}))


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    errs = []
    pg = b.new_page(viewport={"width": 1366, "height": 900})
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL + "#/ban-do")
    pg.evaluate("() => { localStorage.removeItem('wsim.bai'); localStorage.removeItem('wsim.showarch'); localStorage.setItem('wsim.dev', '1'); }")
    lst = api(pg, "/api/bai")["bai"]
    bai = next(x for x in lst if x["name"].endswith("1991") and not x["archived"])
    pg.evaluate("id => localStorage.setItem('wsim.bai', id)", bai["id"])
    pg.reload(); pg.wait_for_selector(".bai-btn", timeout=15000); pg.wait_for_timeout(1500)
    # 1. menu Bài
    pg.click(".bai-btn"); pg.wait_for_selector(".bai-menu")
    shoot(pg, "bai_menu.png")
    pg.keyboard.press("Escape")
    # 2. bản đồ: "Bài mới tại đây" ở vùng chạy được
    pg.get_by_role("button", name="Tây Nguyên", exact=True).first.click(); pg.wait_for_selector("text=Bài mới tại đây", timeout=15000); pg.wait_for_timeout(2500)
    shoot(pg, "bai_map_new.png")
    pg.get_by_role("button", name="Bài mới tại đây").click(); pg.wait_for_selector(".dlg")
    shoot(pg, "bai_new_dialog.png")
    pg.get_by_role("button", name="Huỷ").click()
    # 3. trang Nhánh của một Bài, mở menu của một nhánh
    pg.goto(URL + f"#/bai/{bai['id']}/nhanh"); pg.wait_for_selector(".tl-svg", timeout=15000); pg.wait_for_timeout(800)
    dots = pg.locator("circle[data-k=menu]")
    print("nút menu:", dots.count())
    for i in range(dots.count()):                          # nhánh đầu tiên có thể rẽ tiếp
        box = dots.nth(i).bounding_box()
        pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2); pg.wait_for_selector(".tl-menu")
        if pg.get_by_role("menuitem", name="Rẽ nhánh từ đây").count():
            break
        pg.keyboard.press("Escape")
    shoot(pg, "bai_branches.png")
    # Rẽ nhánh từ đây: mở Nhập, các dòng của nhánh cha khoá, dòng mới ở tháng rẽ
    pg.get_by_role("menuitem", name="Rẽ nhánh từ đây").click(); pg.wait_for_selector(".frow", timeout=15000); pg.wait_for_timeout(800)
    shoot(pg, "bai_fork.png", full=True)
    # 4. Nhập thêm: chọn một nhánh có thể nhập thêm
    pg.goto(URL + f"#/bai/{bai['id']}/nhap"); pg.reload(); pg.wait_for_selector("select[aria-label=Nhánh]", timeout=15000)
    opts = pg.eval_on_selector_all("select[aria-label=Nhánh] option", "els => els.map(e => [e.value, e.textContent, e.disabled])")
    ok = [o for o in opts if o[0] and not o[2]]
    print("nhánh nhập thêm được:", len(ok), "trên", len(opts) - 1)
    if ok:
        pg.select_option("select[aria-label=Nhánh]", ok[0][0]); pg.wait_for_selector(".frow.locked", timeout=20000); pg.wait_for_timeout(600)
        shoot(pg, "bai_extend.png", full=True)
    # 5. cây sâu 3 tầng (dữ liệu giả)
    pg2 = b.new_page(viewport={"width": 1366, "height": 900})
    pg2.on("pageerror", lambda e: errs.append(str(e)))
    nb, bs, nl = nested_fixture()
    pg2.route("**/api/series*", fake_series)
    pg2.route("**/api/bai", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(nl)))
    pg2.route(f"**/api/bai/{nb['id']}", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"bai": nb, "refs": {"history_branch": None, "main": "main"}, "branches": bs, "runs": [], "pass_block": True, "pass": {"targets": {}}, "history_stale": False})))
    pg2.goto(URL + "#/ban-do"); pg2.evaluate("id => localStorage.setItem('wsim.bai', id)", nb["id"])
    pg2.goto(URL + f"#/bai/{nb['id']}/nhanh"); pg2.reload(); pg2.wait_for_selector(".tl-svg", timeout=15000); pg2.wait_for_timeout(800)
    el = pg2.locator("path[data-k=line]").nth(2).bounding_box()          # nhánh A1 (tầng 2)
    pg2.mouse.move(el["x"] + el["width"] * 0.6, el["y"] + el["height"] / 2); pg2.wait_for_timeout(500)
    shoot(pg2, "bai_nested.png")
    b.close()
    print("page errors:", errs or "none")
