"""Chụp màn Nhập sau "Theo lịch sử" và bảng "Thông số nhánh gốc" (Edge không giao diện, Playwright).
Màn Nhập luôn thuộc một Bài: nơi và năm bắt đầu lấy từ Bài (docs/BAI-UI.md), nên script mở Bài "... bắt đầu 1991" có sẵn của máy chủ.
Chạy: WSIM_PORT=<cổng> python ui/screenshots/form_shots.py   (máy chủ đã chạy ở cổng đó; Bài lấy từ bai/, script không tạo Bài, không chạy engine).
Ghi form_history.png, form_base_params.png, form_start_2008.png (Bài giả năm 2008 chèn qua page.route: giữ chốt chặn năm quá 2005),
form_fork.png ("Rẽ nhánh từ đây": số lần chạy khoá, dòng khoá, dòng chuỗi tiếp tục sau tháng rẽ)."""
import json, os, re
from pathlib import Path
from playwright.sync_api import sync_playwright

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = os.environ.get("WSIM_PORT", "8772")
URL = f"http://127.0.0.1:{PORT}/"
OUT = str(Path(__file__).parent) + os.sep
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(URL + '#/ban-do'); pg.wait_for_timeout(1500)
    lst = pg.evaluate("() => fetch('/api/bai').then(r => r.json())")['bai']
    bai = next(x for x in lst if x['start_year'] == 1991 and not x['archived'])

    def open_form(state_year=1991):
        pg.evaluate("([id, s]) => { localStorage.setItem('wsim.bai', id); localStorage.setItem('wsim.state', s); }",
                    [bai['id'], json.dumps({"region": "REG.TAY_NGUYEN", "year": state_year, "form": None, "last": None, "submit": None, "cont": None})])
        pg.goto(URL + f"#/bai/{bai['id']}/nhap"); pg.reload(); pg.wait_for_selector('.frow', timeout=15000); pg.wait_for_timeout(800)

    open_form()
    pg.get_by_role('button', name='Theo lịch sử').click(); pg.wait_for_timeout(1500)
    print('dòng:', pg.locator('.frow').count(), '| nhãn:', pg.locator('.src-tag').all_inner_texts(), '| chưa có số thật:', pg.locator('.miss-item').all_inner_texts())
    pg.screenshot(path=OUT + 'form_history.png', full_page=True)
    pg.get_by_role('button', name='Thông số nhánh gốc').first.click(); pg.wait_for_timeout(1200)
    print('bảng:', [r.replace('\n', ' | ') for r in pg.locator('table.bp tr').all_inner_texts()])
    pg.screenshot(path=OUT + 'form_base_params.png', full_page=True)
    # sửa số thật thì nhãn mất
    pg.locator('.frow input[aria-label="Giá trị"]').first.fill('1991-07: 2'); pg.wait_for_timeout(300)
    print('nhãn sau khi sửa:', pg.locator('.src-tag').count())
    # đổi "Chạy đến năm": chỉ thay các dòng số thật (có nhãn nguồn), dòng người dùng tự thêm giữ nguyên
    pg.locator('.frow input[aria-label="Giá trị"]').first.fill('1991-07: 1,1')                 # sửa một dòng số thật: mất nhãn của dòng đó
    pg.get_by_role('button', name='Theo lịch sử').click(); pg.wait_for_timeout(1200)
    pg.get_by_role('button', name='Thêm dòng').click(); pg.wait_for_timeout(200)
    pg.locator('.frow').last.locator('select[aria-label="Biến"]').select_option('shock.drought'); pg.wait_for_timeout(300)
    n0, t0 = pg.locator('.frow').count(), pg.locator('.src-tag').count()
    pg.select_option('select[aria-label="Chạy đến năm"]', '1995'); pg.wait_for_timeout(1500)
    n1, t1 = pg.locator('.frow').count(), pg.locator('.src-tag').count()
    kept = pg.locator('.frow select[aria-label="Biến"]').evaluate_all("els => els.map(e => e.value)")
    print('đổi năm kết thúc: dòng', n0, '->', n1, '| nhãn', t0, '->', t1, '| còn dòng hạn hán:', 'shock.drought' in kept)
    if 'shock.drought' not in kept or t1 != t0:
        errs.append('làm mới theo lịch sử làm mất dòng người dùng hoặc không thay đủ dòng số thật')

    # "Rẽ nhánh từ đây" từ một nhánh có dòng chuỗi: số lần chạy khoá theo cha, dòng khoá, dòng chuỗi tiếp tục theo nhánh cha
    d = pg.evaluate("id => fetch('/api/bai/' + id).then(r => r.json())", bai['id'])
    cand = [x for x in d['branches'] if not x['main'] and x['can_fork']]
    fk = None
    for x in cand:
        fi = pg.evaluate("([id, br]) => fetch(`/api/bai/${id}/fork?branch=${br}&step=24`).then(r => r.json())", [bai['id'], x['id']])
        if fi.get('rows') and any(r.get('after_fork') for r in fi['rows']):
            fk = (x, fi)
            break
    if fk:
        x, fi = fk
        pg.evaluate("([s]) => localStorage.setItem('wsim.state', s)", [json.dumps({"region": fi['region'], "year": fi['year'], "form": None, "last": None, "submit": None, "cont": None})])
        pg.goto(URL + f"#/bai/{bai['id']}/nhanh"); pg.reload(); pg.wait_for_selector('.tl-svg', timeout=15000); pg.wait_for_timeout(800)
        pg.evaluate("""([bid, f]) => { S.fork = { bai: bid, branch: f.branch, name: f.name, run: f.fork_run, step: f.fork_step, label: f.label, minYear: f.min_year, minMonth: f.min_month,
            rows: f.rows, mode: f.mode, runs: f.runs, dropped: f.dropped, history: f.history, until_year: f.until_year }; S.cont = null; location.hash = bhash('/nhap'); }""", [bai['id'], fi])
        pg.wait_for_selector('.frow.locked', timeout=15000); pg.wait_for_timeout(800)
        runs_locked = pg.locator('input[aria-label="Số lần chạy"]').is_disabled()
        note = pg.locator('.frow .hint', has_text='tiếp tục theo nhánh cha').count()
        print('rẽ nhánh: số lần chạy khoá:', runs_locked, '| dòng "tiếp tục theo nhánh cha":', note, '| thông báo:', pg.locator('.msg.info').all_inner_texts())
        if not runs_locked or not note:
            errs.append('rẽ nhánh: số lần chạy chưa khoá hoặc thiếu dòng báo chuỗi tiếp tục')
        pg.screenshot(path=OUT + 'form_fork.png', full_page=True)
    else:
        print('không có nhánh nào có dòng chuỗi để chụp form_fork.png')

    # năm bắt đầu quá 2005: Bài thật không thể có, nên chèn một Bài giả qua page.route; một dòng báo, khoá Chạy, Theo lịch sử, Thông số nhánh gốc
    def fake_bai(route):
        r = route.fetch()
        j = r.json()
        j['bai']['start_year'] = 2008
        route.fulfill(response=r, body=json.dumps(j), content_type='application/json')
    pg.route(re.compile(r'/api/bai/' + re.escape(bai['id']) + r'$'), fake_bai)
    pg.evaluate("s => localStorage.setItem('wsim.state', s)", json.dumps({"region": "REG.TAY_NGUYEN", "year": 2008, "form": None, "last": None, "submit": None, "cont": None}))
    pg.goto(URL + f"#/bai/{bai['id']}/nhap"); pg.reload(); pg.wait_for_selector('.frow', timeout=15000); pg.wait_for_timeout(800)
    dis = [pg.get_by_role('button', name=n, exact=True).is_disabled() for n in ('Chạy', 'Theo lịch sử', 'Thông số nhánh gốc')]
    print('năm 2008: báo:', pg.locator('.msg.error').all_inner_texts(), '| khoá Chạy / Theo lịch sử / Thông số nhánh gốc:', dis)
    if not all(dis):
        errs.append('năm bắt đầu 2008: còn nút chưa khoá')
    pg.screenshot(path=OUT + 'form_start_2008.png', full_page=True)
    b.close()
    print('page errors:', errs or 'none')
