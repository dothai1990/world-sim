"""Chụp phần "Lịch sử", nhánh Tái hiện, nhánh rẽ bị mờ vì chưa pass và chế độ phát triển (Edge không giao diện, Playwright).
Chạy: WSIM_PORT=8776 python ui/screenshots/main_shots.py   (máy chủ chạy với --dev ở cổng đó; Bài "... bắt đầu 1991" đã nâng lên bản 0.2)
Ghi: main_sealed.png (đường giữa sáng tới 2009, mờ nét đứt "Đang niêm phong"), main_hover_real.png (thẻ số thật), main_hover_sealed.png (thẻ niêm phong),
history_slice.png (thẻ cắt lát: số thật, Tái hiện, nhánh khác), fork_greyed.png (menu: Rẽ nhánh từ đây mờ kèm lý do),
dev_toggle.png (menu Bài có công tắc Chế độ phát triển), dev_marks.png (thẻ có dấu mô hình chưa pass), dev_results_vs_real.png (kết quả Tái hiện so với số thật),
dev_results.png (kết quả của nhánh so với Tái hiện, có đường số thật). Chỉ đọc: không tạo Bài, không chạy engine."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = os.environ.get("WSIM_PORT", "8776")
URL = f"http://127.0.0.1:{PORT}/"
OUT = Path(__file__).parent


def api(pg, path):
    return pg.evaluate("p => fetch(p).then(r => r.json())", path)


def shoot(pg, name, full=False):
    pg.screenshot(path=str(OUT / name), full_page=full)
    print("ok", name)


def hover_path(pg, sel, frac, dy=0):
    box = pg.locator(sel).first.bounding_box()
    pg.mouse.move(box["x"] + box["width"] * frac, box["y"] + box["height"] / 2 + dy)
    pg.wait_for_timeout(700)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    errs = []
    pg = b.new_page(viewport={"width": 1366, "height": 900})
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL + "#/ban-do")
    lst = api(pg, "/api/bai")["bai"]
    bai = next(x for x in lst if x["name"].endswith("1991") and not x["archived"])
    bd = api(pg, f"/api/bai/{bai['id']}")
    hist = bd["refs"]["history_branch"]
    pg.evaluate("([id, d]) => { localStorage.setItem('wsim.bai', id); localStorage.setItem('wsim.dev', d); }", [bai["id"], "0"])
    pg.goto(URL + f"#/bai/{bai['id']}/nhanh"); pg.reload(); pg.wait_for_selector(".tl-svg", timeout=20000); pg.wait_for_timeout(2500)
    shoot(pg, "main_sealed.png")
    # thẻ của đường giữa: phần mở (có số thật) và phần niêm phong (không số)
    base = pg.locator("path[data-k=base]").first.bounding_box()
    pg.mouse.move(base["x"] + base["width"] * 0.35, base["y"] + base["height"] / 2); pg.wait_for_timeout(1500)
    shoot(pg, "main_hover_real.png")
    pg.mouse.move(base["x"] + base["width"] * 0.85, base["y"] + base["height"] / 2); pg.wait_for_timeout(900)
    shoot(pg, "main_hover_sealed.png")
    # thẻ cắt lát ở năm 1995 (chỗ trống giữa các đường)
    pg.mouse.move(base["x"] + base["width"] * 0.12, base["y"] + 260); pg.wait_for_timeout(1500)
    shoot(pg, "history_slice.png")
    # menu của nhánh Tái hiện: Rẽ nhánh từ đây mờ kèm "Mô hình chưa pass."
    dots = pg.locator("circle[data-k=menu]")
    box = dots.first.bounding_box()
    pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2); pg.wait_for_selector(".tl-menu")
    shoot(pg, "fork_greyed.png")
    pg.keyboard.press("Escape")
    # chế độ phát triển
    pg.evaluate("() => localStorage.setItem('wsim.dev', '1')"); pg.reload(); pg.wait_for_selector(".tl-svg", timeout=20000); pg.wait_for_timeout(2000)
    pg.click(".bai-btn"); pg.wait_for_selector(".bai-menu")
    shoot(pg, "dev_toggle.png")
    pg.keyboard.press("Escape")
    pg.mouse.move(base["x"] + base["width"] * 0.12, base["y"] + 260); pg.wait_for_timeout(1500)
    shoot(pg, "dev_marks.png")
    # kết quả: nhánh Tái hiện so với số thật, và một nhánh so với nhánh Tái hiện
    h = next(x for x in bd["branches"] if x["id"] == hist)
    pg.goto(URL + f"#/bai/{bai['id']}/ket-qua/main/{h['head']}"); pg.wait_for_selector(".chartcard", timeout=20000); pg.wait_for_timeout(2500)
    shoot(pg, "dev_results_vs_real.png")
    cands = [x for x in bd["branches"] if x["role"] is None and x.get("run") and x["compare_base"]]
    other = next((x for x in cands if "error" not in api(pg, f"/api/compare?base={x['compare_base']}&branch={x['head']}")), None)   # chỉ nhánh so được (cùng ảnh chụp và R)
    if other:
        pg.goto(URL + f"#/bai/{bai['id']}/ket-qua/{other['compare_base']}/{other['head']}"); pg.wait_for_selector(".icard", timeout=30000); pg.wait_for_timeout(2500)
        shoot(pg, "dev_results.png")
    b.close()
    print("page errors:", errs or "none")
