"""Chụp màn Nhánh bằng Edge không giao diện (Playwright), cả dữ liệu thật lẫn dữ liệu giả để thử nhiều nhánh.
Màn Nhánh đọc một Bài (GET /api/bai/<mã>), không còn đọc /api/runs: dữ liệu thật lấy từ Bài "... bắt đầu 1991" có sẵn của máy chủ;
dữ liệu giả là một Bài giả (bai_fixture) chèn qua page.route cho /api/bai và /api/bai/<mã>.
Chạy: WSIM_PORT=<cổng> python ui/screenshots/timeline_shots.py   (máy chủ đã chạy ở cổng đó)
Dữ liệu giả chỉ được chèn vào trình duyệt qua page.route, không ghi vào kho mã, bai/ hay thư mục runs."""
import json, os, random, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = f"http://127.0.0.1:{os.environ.get('WSIM_PORT', '8768')}/"
FIX_ID = "thu-nhieu-nhanh-abcdef"
OUT = Path(__file__).parent


def mk_ops(year, items):
    return [{"step": st, "month_label": f"tháng {st % 12 + 1} năm {year + st // 12}", "text": tx} for st, tx in sorted(items)]


def run(id_, sid, start, stop, desc, base=False, parent=None, base_run=None, ts=0, reason="until", ops=None):
    year = int(sid.split("@")[1])
    m = (stop % 12) + 1
    return {"id": id_, "snapshot": sid, "year": year, "runs": 40, "start_step": start, "stop_step": stop,
            "stop_reason": reason, "stop_label": f"tháng {m} năm {year + stop // 12}", "desc": desc,
            "is_base": base, "from_run": parent, "base_run": base_run, "kind": "base" if base else "branch",
            "compares": [base_run] if base_run and not base else [], "intervened": [], "date": "2026-12-0%d 10:00" % (1 + ts % 8),
            "ts": 1000 + ts, "fp_ok": True, "until": stop, "ops": ops or []}


def fixture_many(n=26, seed=7):
    rnd = random.Random(seed)
    sid = "REG.TAY_NGUYEN@1991"
    runs = [run("base1", sid, 0, 180, "Không nhập gì", base=True)]
    names = ["Giá cà phê thế giới", "Mức bảo vệ rừng", "Viện trợ và vay ưu đãi", "Tự do đi lại, định cư", "Quyền dùng đất của hộ"]
    ops = [("×1,4", 1), ("= 0,8", 2), ("+0,1", 3), ("×0,5", 4), ("theo chuỗi", 5)]
    items = []
    for i in range(n):
        fork = rnd.randint(2, 110)
        end = min(180, fork + rnd.randint(14, 90))
        sub = items and rnd.random() < 0.35
        par = rnd.choice(items) if sub else None
        if par:
            fork = max(fork, par["fork"] + 3)
            end = min(par["end"], max(end, fork + 8))
            if end <= fork + 2:
                par = None
        k = rnd.randint(1, 3)
        parts, oplist = [], []
        for j in range(k):
            st = fork + j * rnd.randint(2, 10)
            nm = rnd.choice(names)
            tx = f"{nm} {rnd.choice(ops)[0]}"
            oplist.append((st, tx))
            parts.append(f"{tx} từ {st % 12 + 1}/{1991 + st // 12}")
        if i == 3:                     # một nhánh có hơn 8 thao tác: thẻ chỉ hiện 8 dòng rồi "và N thay đổi khác"
            oplist = [(fork + 2 * j, f"{names[j % 5]} ×1,{j + 1}") for j in range(11)]
            end = max(end, fork + 30)
            parts = [f"{t} từ {s % 12 + 1}/{1991 + s // 12}" for s, t in oplist[:2]] + ["và 9 thay đổi khác"]
        desc = "; ".join(parts[:2]) + (f" và {len(parts) - 2} thay đổi khác" if len(parts) > 2 and i != 3 else "")
        rid = f"b{i}"
        runs.append(run(rid, sid, fork if par else 0, end, desc, parent=par["id"] if par else None, base_run="base1", ts=i + 1,
                        reason="until" if end >= 180 else "branch", ops=mk_ops(1991, oplist)))
        items.append({"id": rid, "fork": fork, "end": end})
    runs.append(run("lost", sid, 0, 60, "Mức bảo vệ rừng = 0,9 từ 1/1995", parent="missing-id", base_run="base1", ts=42,
                    ops=mk_ops(1991, [(48, "Mức bảo vệ rừng = 0,9")])))   # cha mất: Bài nối nhánh này vào nhánh gốc
    return runs


def bai_fixture(runs):
    """Một Bài giả từ danh sách lần chạy: "Lịch sử" (main) không có lần chạy; lần chạy gốc (is_base) là nhánh "Tái hiện"; mỗi lần chạy còn lại
    một nhánh "Nếu…" (mã nhánh = mã lần chạy) rẽ từ Tái hiện, so với Tái hiện. Mô hình chưa pass."""
    ids = {r["id"] for r in runs}
    base = next((r for r in runs if r["is_base"]), None)
    common = {"base": None, "fork_run": None, "created": 1, "hidden": False, "can_extend": False, "extend_blocked": None, "has_form": True, "blocked": None,
              "fork_block": None, "compare_base": None, "compare_reason": None}
    branches = [dict(common, id="main", name="Lịch sử", head=None, fork_step=None, parent=None, main=True, role="main", commits=[], can_fork=False,
                     has_form=False, run=None)]
    for r in runs:
        isb = r is base
        par = "main" if isb else ("history" if r["from_run"] not in ids or r["from_run"] == base["id"] else r["from_run"])
        branches.append(dict(common, id="history" if isb else r["id"], name="Tái hiện" if isb else r["desc"], head=r["id"],
                             base=None if isb else r["base_run"], fork_step=0 if isb else r["start_step"], parent=par, main=False,
                             role="history" if isb else None, commits=[r["id"]], can_fork=True, can_extend=not isb,
                             compare_base=None if isb else base["id"], run=dict(r, branch="history" if isb else r["id"])))
    bai = {"schema": "wsim-bai/0.3", "id": FIX_ID, "name": "Thử nhiều nhánh", "scope": ["REG.TAY_NGUYEN"], "start_year": 1991,
           "snapshots": {"REG.TAY_NGUYEN": "REG.TAY_NGUYEN@1991"}, "mode": "verify", "created": 1, "archived": False, "pack": "tay-nguyen-ca-phe", "targets": []}
    summ = {"id": FIX_ID, "name": bai["name"], "scope": bai["scope"], "start_year": 1991, "place": "Tây Nguyên", "branches": len(branches), "updated": 1,
            "archived": False, "mode": "verify"}
    return bai, branches, {"bai": [summ]}


def fake_main(_runs=None):
    """Số thật giả cho "Lịch sử" của Bài giả: tới hết 2009 có số, 2010-2019 đang niêm phong (không số)."""
    vars_ = {"pop.total": (3262880.0, 0.018), "land.forest_frac": (0.448, -0.012), "land.coffee_ha": (46392.0, 0.09)}
    tg = []
    for v, (v0, g) in vars_.items():
        pts = [{"year": y, "value": v0 * (1 + g * (y - 1990)), "conf": "green", "holdout": False} for y in range(1990, 2010)]
        pts += [{"year": y, "value": None, "holdout": True} for y in range(2010, 2020)]
        tg.append({"var": v, "label": v, "unit": "", "conf": "green", "source": "giả", "scaled": False, "has_data": True, "points": pts})
    return {"bai": FIX_ID, "region": "REG.TAY_NGUYEN", "start_year": 1991, "sealed_from": 2010, "sealed_to": 2019, "last_year": 2019, "targets": tg}


def fake_series(runs):
    """Chuỗi giả cho dữ liệu giả (chỉ trong trình duyệt thử): mỗi nhánh lệch khỏi gốc dần sau tháng rẽ."""
    by = {r["id"]: r for r in runs}
    vars_ = {"pop.total": (3262880.0, 0.018), "land.forest_frac": (0.448, -0.012), "land.coffee_ha": (46392.0, 0.09)}

    def handler(route):
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(route.request.url).query)
        rid, var = q["run"][0], q["var"][0]
        r = by.get(rid)
        if not r or var not in vars_:
            return route.fulfill(status=404, content_type="application/json", body=json.dumps({"error": "Chưa có chuỗi này."}))
        v0, g = vars_[var]
        first = min([o["step"] for o in r["ops"]] or [0])
        k = (sum(map(ord, rid)) % 9 - 4) * 0.012
        steps = list(range(0, r["stop_step"] + 1, 12))
        p50 = [v0 * (1 + g * st / 12) * (1 + (0 if r["is_base"] else k * max(0, st - first) / 12)) for st in steps]
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"var": var, "label": var, "start_year": r["year"], "steps": steps, "p10": p50, "p50": p50, "p90": p50}))
    return handler


def shoot(pg, name):
    pg.screenshot(path=str(OUT / name))
    print("ok", name)


def load(pg, runs=None):
    if runs is not None:
        bai, branches, lst = bai_fixture(runs)
        pg.route("**/api/series*", fake_series(runs))
        pg.route("**/api/bai", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(lst)))
        pg.route(f"**/api/bai/{FIX_ID}", lambda r: r.fulfill(status=200, content_type="application/json",
                                                              body=json.dumps({"bai": bai, "refs": {"history_branch": "history", "main": "main"}, "branches": branches,
                                                                               "runs": [], "pass_block": True, "pass": {"targets": {}}, "history_stale": False})))
        pg.route(f"**/api/bai/{FIX_ID}/main", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(fake_main())))
        bid = FIX_ID
    else:                                                   # dữ liệu thật: Bài "... bắt đầu 1991" của máy chủ
        pg.goto(URL + "#/ban-do")
        pg.wait_for_timeout(500)
        lst = pg.evaluate("() => fetch('/api/bai').then(r => r.json())")["bai"]
        bid = next(x for x in lst if x["start_year"] == 1991 and not x["archived"])["id"]
    pg.goto(URL + "#/ban-do")
    pg.evaluate("id => { localStorage.setItem('wsim.bai', id); localStorage.removeItem('wsim.state'); }", bid)
    pg.goto(URL + f"#/bai/{bid}/nhanh")
    pg.reload()
    pg.wait_for_selector(".tl-svg, .tl-empty", timeout=15000)
    pg.wait_for_timeout(300)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    errs = []

    def page():
        pg = b.new_page(viewport={"width": 1366, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        return pg

    pg = page()                                   # dữ liệu thật
    load(pg)
    shoot(pg, "timeline.png")
    # trỏ vào một điểm nút
    box = pg.evaluate("(() => { const c=[...document.querySelectorAll('circle[data-k=node]')][3].getBoundingClientRect(); return [c.x+c.width/2, c.y+c.height/2]; })()")
    pg.mouse.move(box[0], box[1])
    pg.wait_for_timeout(150)
    shoot(pg, "timeline_hover.png")
    # phóng to quanh con trỏ rồi kéo trượt
    pg.mouse.move(200, 560)
    for _ in range(6):
        pg.mouse.wheel(0, -300)
    pg.wait_for_timeout(200)
    pg.mouse.move(700, 560); pg.mouse.down(); pg.mouse.move(500, 520, steps=6); pg.mouse.up()
    pg.wait_for_timeout(200)
    shoot(pg, "timeline_zoom.png")
    pg.mouse.dblclick(900, 600)
    pg.wait_for_timeout(200)
    shoot(pg, "timeline_reset.png")
    pg.close()

    pg = page()                                   # cắt lát theo năm: vạch dọc, thẻ cắt lát, thẻ của đường
    load(pg)
    pg.mouse.move(600, 300); pg.wait_for_timeout(2500)
    shoot(pg, "timeline_slice.png")
    ly = pg.evaluate("(() => { const p=[...document.querySelectorAll('path[data-k=line]')].find(e => e.getBoundingClientRect().width > 300 && e.getBoundingClientRect().top > 300); const q=p.getPointAtLength(p.getTotalLength() * 0.8), m=p.getScreenCTM(); return [q.x * m.a + m.e, q.y * m.d + m.f]; })()")
    pg.mouse.move(*ly); pg.wait_for_timeout(2500)
    shoot(pg, "timeline_linecard.png")
    # phát: giữa chừng và cuối
    pg.mouse.move(5, 5)
    pg.click(".tl-play .btn"); pg.wait_for_timeout(4200)
    shoot(pg, "timeline_play_mid.png")
    pg.wait_for_function("document.querySelector('.tl-play .btn').textContent === 'Phát'", timeout=25000)
    pg.wait_for_timeout(300)
    shoot(pg, "timeline_play_end.png")
    # kéo thanh thời gian về một năm
    box = pg.eval_on_selector(".tl-play input", "e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }")
    pg.mouse.click(box[0] + box[2] * 0.45, box[1] + box[3] / 2); pg.wait_for_timeout(500)
    shoot(pg, "timeline_scrub.png")
    pg.close()

    pg = page()                                   # nhiều nhánh
    load(pg, fixture_many())
    shoot(pg, "timeline_many.png")
    pg.mouse.move(640, 420); pg.wait_for_timeout(500)
    shoot(pg, "timeline_many_linecard.png")
    pg.mouse.move(900, 300); pg.wait_for_timeout(500)
    shoot(pg, "timeline_many_slice.png")
    pg.mouse.move(5, 5)
    ids = pg.evaluate("[...document.querySelectorAll('circle[data-k=end]')].slice(0, 6).map(c => { const r = c.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })")
    pg.keyboard.down("Shift"); pg.mouse.click(*ids[0]); pg.wait_for_timeout(150)
    shoot(pg, "timeline_compare1.png")
    pg.mouse.click(*ids[2]); pg.keyboard.up("Shift"); pg.wait_for_timeout(200)
    shoot(pg, "timeline_compare.png")
    pg.mouse.move(5, 300); pg.wait_for_timeout(100)
    # thẻ của nhánh có 11 thao tác: trỏ lần lượt lên các đường tới khi thẻ có dòng "và N thay đổi khác"
    pg.evaluate("document.querySelector('.tl-scroll').scrollTop = 520"); pg.wait_for_timeout(150)
    pg.mouse.move(480, 667); pg.wait_for_timeout(150)      # đường của nhánh có 11 thao tác trong dữ liệu giả (cuộn 520 px)
    shoot(pg, "timeline_longcard.png")
    pg.evaluate("document.querySelector('.tl-scroll').scrollTop = 520")
    pg.wait_for_timeout(200)
    shoot(pg, "timeline_many2.png")
    pg.close()

    # thẻ không chui xuống thanh phát và thanh so sánh: trỏ gần đáy (thanh so sánh đang hiện), thẻ phải nằm trên thanh
    pg = page()
    load(pg, fixture_many())
    pg.evaluate("document.querySelector('.tl-scroll').scrollTop = 520"); pg.wait_for_timeout(200)
    ids = pg.evaluate("[...document.querySelectorAll('circle[data-k=end]')].slice(0, 6).map(c => { const r = c.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })")
    pg.keyboard.down("Shift"); pg.mouse.click(*ids[0]); pg.wait_for_timeout(150)
    pg.mouse.click(*ids[2]); pg.keyboard.up("Shift"); pg.wait_for_timeout(200)
    pg.mouse.move(5, 300); pg.wait_for_timeout(100)
    pg.mouse.move(353, 595); pg.wait_for_timeout(2300)      # một đường của dữ liệu giả; thẻ mặc định sẽ nằm dưới con trỏ
    over = pg.evaluate("""(() => { const a = document.querySelector('.tl-card').getBoundingClientRect(); return ['.tl-play', '.tl-bar'].filter((s) => { const e = document.querySelector(s); if (!e || e.hidden) return false; const b = e.getBoundingClientRect(); return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top; }); })()""")
    print("thẻ chồng lên thanh:", over or "không")
    if over:
        errs.append("thẻ chồng lên thanh phát/so sánh")
    shoot(pg, "timeline_card_bottom.png")
    pg.close()

    pg = b.new_page(viewport={"width": 1366, "height": 900}, reduced_motion="reduce")      # giảm chuyển động: Phát nhảy tới cuối
    pg.on("pageerror", lambda e: errs.append(str(e)))
    load(pg)
    pg.click(".tl-play .btn"); pg.wait_for_timeout(300)
    full = pg.evaluate("[document.querySelector('.tl-play .btn').textContent, document.querySelectorAll('g[clip-path]').length]")
    print("reduced motion (nút, số lớp bị cắt):", full)
    if full != ["Phát", 0]:
        errs.append("reduced motion: Phát không nhảy tới cuối")
    pg.close()

    pg = page(); load(pg, []); shoot(pg, "timeline_empty.png"); pg.close()
    pg = page(); load(pg, [fixture_many()[0]]); shoot(pg, "timeline_base_only.png"); pg.close()
    b.close()
    print("page errors:", errs or "none")
    sys.exit(1 if errs else 0)
