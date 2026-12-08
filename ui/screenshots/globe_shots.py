"""Chụp màn Bản đồ (quả địa cầu) bằng Edge không giao diện (Playwright): tìm springfield, Ê Đê, paris, chukotka, Tây Nguyên, hai lớp màu,
rồi chế độ bản đồ phẳng (globe_flat_*.png): trải quả cầu, lưu chế độ, zoom Việt Nam, tooltip, Tây Nguyên, kéo, neo zoom, kinh tuyến 180, quay lại quả cầu.
Chạy: đặt PYTHONIOENCODING=utf-8 và WSIM_PORT=<cổng> rồi `python ui/screenshots/globe_shots.py` (máy chủ đã chạy ở cổng đó).
In các dòng kiểm tra (bảng trái, danh sách tìm kiếm, nguồn lớp màu) và ghi ảnh vào thư mục này."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = os.environ.get("WSIM_PORT", "8767")
OUT = str(Path(__file__).parent) + os.sep
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
    pg = b.new_page(viewport={'width': 1366, 'height': 900})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(f'http://127.0.0.1:{PORT}/#/ban-do'); pg.wait_for_timeout(3000)
    inp = pg.locator('.search input')
    # nhiều nơi trùng tên: danh sách, Enter không tự chọn
    inp.click(); inp.fill('springfield'); pg.wait_for_timeout(800)
    print('springfield:', pg.locator('.sg-item').all_inner_texts())
    pg.screenshot(path=OUT + 'globe_search_duplicates.png')
    inp.press('Enter'); pg.wait_for_timeout(500)
    print('danh sách còn mở sau Enter:', pg.locator('.sg-item').count())
    # dân tộc Ê Đê (có cả cells_url và region): mở bảng Tây Nguyên, lớp Ê Đê, tô các ô
    inp.fill('Ê Đê'); pg.wait_for_timeout(800)
    pg.screenshot(path=OUT + 'globe_search_ede.png')
    inp.press('Enter'); pg.wait_for_timeout(6000)
    print('bảng trái:', pg.locator('.side-body').inner_text()[:120].replace('\n', ' | '))
    print('lớp ô chi tiết:', pg.evaluate("[...document.querySelectorAll('select')].map(s => s.value)"))
    pg.screenshot(path=OUT + 'globe_ethnic.png')
    # paris: một dòng, Enter bay tới
    inp.click(); inp.fill('paris'); pg.wait_for_timeout(800)
    print('paris:', pg.locator('.sg-item').all_inner_texts())
    pg.screenshot(path=OUT + 'globe_search_paris.png')
    inp.press('Enter'); pg.wait_for_timeout(4000)
    pg.screenshot(path=OUT + 'globe_paris.png')
    # bbox băng qua kinh tuyến 180
    inp.fill('chukotka'); pg.wait_for_timeout(800); inp.press('Enter'); pg.wait_for_timeout(5000)
    pg.screenshot(path=OUT + 'globe_chukotka.png')
    # Tây Nguyên và hai lớp màu
    inp.click(); inp.fill('Tây Nguyên'); pg.wait_for_timeout(700); inp.press('Enter'); pg.wait_for_timeout(6000)
    pg.mouse.move(900, 430); pg.wait_for_timeout(500)
    pg.screenshot(path=OUT + 'globe_tay_nguyen.png')
    pg.select_option('.maptools select[aria-label="Tô màu theo"]', 'pop_density'); pg.wait_for_timeout(2000)
    print('nguồn:', pg.locator('.lg-src').all_inner_texts())
    pg.screenshot(path=OUT + 'globe_layer_pop.png')
    pg.select_option('.maptools select[aria-label="Tô màu theo"]', 'precip_mm'); pg.wait_for_timeout(2000)
    print('nguồn:', pg.locator('.lg-src').all_inner_texts())
    # ---------------------------------------------------------------- bản đồ phẳng
    G = "document.querySelector('.globe-stage').__globe"
    pg.add_init_script("window.__raf = 0; const _r = window.requestAnimationFrame.bind(window); window.requestAnimationFrame = (f) => { window.__raf++; return _r(f); };")
    pg.goto(f'http://127.0.0.1:{PORT}/#/ban-do'); pg.evaluate("localStorage.removeItem('worldsim.mapmode')")
    pg.reload(); pg.wait_for_timeout(3500)
    btn = pg.locator('.globe-zoom .btn').first
    print('khởi đầu: phẳng =', pg.evaluate(G + '.flat'), '| nút:', btn.inner_text())
    # giữa chừng: giữ cảnh ở 50% để chụp ổn định (đồng hồ thật chạy quá nhanh so với Edge chạy phần mềm)
    btn.click(); pg.evaluate(f"{G}.freezeMorph(0.5)"); pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + 'globe_flat_mid.png')
    pg.evaluate(f"{G}.resumeMorph()"); pg.wait_for_timeout(2500)
    print('sau khi trải: phẳng =', pg.evaluate(G + '.flat'), '| nút:', btn.inner_text(), '| lưu:', pg.evaluate("localStorage.getItem('worldsim.mapmode')"), '| cam:', pg.evaluate(G + '.cam'))
    pg.screenshot(path=OUT + 'globe_flat_whole.png')
    pg.evaluate("window.__raf = 0"); pg.wait_for_timeout(1500)
    print('lệnh rAF khi đứng yên (phẳng):', pg.evaluate("window.__raf"))
    pg.reload(); pg.wait_for_timeout(3500)
    print('sau khi tải lại: phẳng =', pg.evaluate(G + '.flat'), '| nút:', pg.locator('.globe-zoom .btn').first.inner_text())
    # đổi qua lại hai lần nhanh: ra đúng trạng thái cuối
    pg.evaluate(f"{G}.setMode('globe'); {G}.setMode('flat')"); pg.wait_for_timeout(2500)
    print('đổi ý giữa chừng: phẳng =', pg.evaluate(G + '.flat'), 't =', pg.evaluate(G + '.t'))
    # đi qua lại đúng từng điểm: điểm ảnh -> (vĩ độ, kinh độ) phải khớp với chiếu ngược
    RT = "(pts)=>{const g=%s; return pts.map(([la,lo])=>{const v=g._w(la,lo,1).project(g.camera); const h=g._pick((v.x*0.5+0.5)*g.w,(-v.y*0.5+0.5)*g.h); return h?[+h.lat.toFixed(2),+h.lon.toFixed(2)]:null;});}" % G
    print('chiếu ngược (phẳng, cả thế giới):', pg.evaluate(RT, [[14, 108], [60, -10], [-30, 150], [45, -179]]))
    # zoom Việt Nam, tooltip
    pg.select_option('.maptools select[aria-label="Tô màu theo"]', 'pop_density'); pg.wait_for_timeout(1500)
    pg.evaluate(f"{G}.flyTo({{lat:16,lon:107.5,alt:0.12,instant:true}})"); pg.wait_for_timeout(800)
    xy = pg.evaluate("(()=>{const g=%s; const v=g._w(15.9,108.1,1).project(g.camera); return [(v.x*0.5+0.5)*g.w,(-v.y*0.5+0.5)*g.h];})()" % G)
    box = pg.locator('.globe-stage').bounding_box()
    pg.mouse.move(box['x'] + xy[0], box['y'] + xy[1]); pg.wait_for_timeout(600)
    print('tooltip (phẳng, Việt Nam):', pg.locator('.globe-tip').inner_text().replace('\n', ' | ') if pg.locator('.globe-tip').is_visible() else 'không hiện')
    pg.screenshot(path=OUT + 'globe_flat_vietnam.png')
    pg.select_option('.maptools select[aria-label="Tô màu theo"]', '')
    # zoom bằng bánh xe: điểm dưới con trỏ đứng yên
    pg.evaluate(f"{G}.flyTo({{lat:16,lon:107.5,alt:0.6,instant:true}})"); pg.wait_for_timeout(500)
    pt = [box['x'] + 300, box['y'] + 250]
    PK = "([x,y])=>{const h=%s._pick(x,y); return h&&[+h.lat.toFixed(3),+h.lon.toFixed(3)];}" % G
    before = pg.evaluate(PK, [300, 250]); pg.mouse.move(*pt)
    for _ in range(6): pg.mouse.wheel(0, -400); pg.wait_for_timeout(60)
    pg.wait_for_timeout(1500)
    print('neo zoom: dưới con trỏ trước', before, 'sau', pg.evaluate(PK, [300, 250]), '| alt', round(pg.evaluate(G + '.cam.alt'), 4))
    for _ in range(14): pg.mouse.wheel(0, -500); pg.wait_for_timeout(40)
    pg.wait_for_timeout(1500)
    print('zoom sát nhất: alt', pg.evaluate(G + '.cam.alt'), '(giới hạn', round(30 / 6371, 5), ')')
    for _ in range(30): pg.mouse.wheel(0, 700); pg.wait_for_timeout(40)
    pg.wait_for_timeout(2000)
    print('zoom xa nhất: alt', round(pg.evaluate(G + '.cam.alt'), 3), '(vừa khít', round(pg.evaluate(G + '.flatFit()'), 3), ')')
    # kéo: ngang quấn vòng, dọc bị kẹp
    pg.evaluate(f"{G}.flyTo({{lat:20,lon:170,alt:1.5,instant:true}})"); pg.wait_for_timeout(500)
    c0 = pg.evaluate(G + '.cam')
    pg.mouse.move(box['x'] + 500, box['y'] + 400); pg.mouse.down()
    for k in range(1, 9): pg.mouse.move(box['x'] + 500 - 60 * k, box['y'] + 400 - 20 * k); pg.wait_for_timeout(30)
    pg.mouse.up(); pg.wait_for_timeout(1500)
    print('kéo sang trái 480 px, lên 160 px: từ', c0, 'tới', pg.evaluate(G + '.cam'))
    pg.mouse.move(box['x'] + 500, box['y'] + 200); pg.mouse.down()
    for k in range(1, 16): pg.mouse.move(box['x'] + 500, box['y'] + 200 + 60 * k); pg.wait_for_timeout(20)
    pg.mouse.up(); pg.wait_for_timeout(1500)
    print('kéo xuống thật mạnh (kẹp ở cực): lat =', round(pg.evaluate(G + '.cam.lat'), 2), '| giới hạn', round(pg.evaluate(G + '._latLim()'), 2))
    # tìm kiếm khi đang ở bản đồ phẳng
    inp = pg.locator('.search input')
    inp.click(); inp.fill('springfield'); pg.wait_for_timeout(800)
    print('springfield (phẳng):', pg.locator('.sg-item').all_inner_texts())
    inp.press('Enter'); pg.wait_for_timeout(500)
    print('danh sách còn mở sau Enter:', pg.locator('.sg-item').count())
    inp.fill('chukotka'); pg.wait_for_timeout(800); inp.press('Enter'); pg.wait_for_timeout(5000)
    print('chukotka (phẳng): cam', pg.evaluate(G + '.cam'))
    pg.screenshot(path=OUT + 'globe_flat_chukotka.png')
    inp.click(); inp.fill('Tây Nguyên'); pg.wait_for_timeout(700); inp.press('Enter'); pg.wait_for_timeout(6000)
    xy = pg.evaluate("(()=>{const g=%s; const v=g._w(12.6,108.0,1).project(g.camera); return [(v.x*0.5+0.5)*g.w,(-v.y*0.5+0.5)*g.h];})()" % G)
    pg.mouse.move(box['x'] + xy[0], box['y'] + xy[1]); pg.wait_for_timeout(600)
    print('bảng trái (phẳng):', pg.locator('.side-body').inner_text()[:100].replace('\n', ' | '))
    print('tooltip Tây Nguyên (phẳng):', pg.locator('.globe-tip').inner_text().replace('\n', ' | ') if pg.locator('.globe-tip').is_visible() else 'không hiện')
    pg.screenshot(path=OUT + 'globe_flat_tay_nguyen.png')
    inp.click(); inp.fill('Ê Đê'); pg.wait_for_timeout(800); inp.press('Enter'); pg.wait_for_timeout(6000)
    pg.screenshot(path=OUT + 'globe_flat_ethnic.png')
    # quay lại quả cầu
    pg.locator('.globe-zoom .btn').first.click(); pg.wait_for_timeout(3000)
    print('quay lại: phẳng =', pg.evaluate(G + '.flat'), '| nút:', pg.locator('.globe-zoom .btn').first.inner_text(), '| lưu:', pg.evaluate("localStorage.getItem('worldsim.mapmode')"), '| cam', pg.evaluate(G + '.cam'))
    pg.screenshot(path=OUT + 'globe_flat_back.png')
    # phẳng -> quả cầu sau khi kéo đi rất xa: giữa chừng không được có dải trống (kinh tuyến gốc phải theo nơi đang nhìn)
    pg.evaluate(f"{G}.setMode('flat', {{instant:true}}); {G}.flyTo({{lat:25,lon:-100,alt:1.2,instant:true}})"); pg.wait_for_timeout(800)
    pg.mouse.move(box['x'] + 900, box['y'] + 400); pg.mouse.down()
    for k in range(1, 9): pg.mouse.move(box['x'] + 900 - 70 * k, box['y'] + 400); pg.wait_for_timeout(30)
    pg.mouse.up(); pg.wait_for_timeout(1500)
    pg.evaluate(f"{G}.setMode('globe'); {G}.freezeMorph(0.5)"); pg.wait_for_timeout(800)
    print('phẳng -> cầu giữa chừng: kinh tuyến gốc', round(pg.evaluate(G + '.U.uLon0.value'), 2), '| kinh độ đang nhìn', round(pg.evaluate(G + '.cam.lon'), 2))
    pg.screenshot(path=OUT + 'globe_flat_to_globe_mid.png')
    pg.evaluate(f"{G}.resumeMorph()"); pg.wait_for_timeout(2000)
    b.close()
    print('page errors:', errs or 'none')
