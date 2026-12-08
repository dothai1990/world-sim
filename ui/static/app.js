/* Định tuyến và trạng thái chung. Mỗi màn là một hàm view*(main) trong các file view_*.js. */
'use strict';

const S = {
  snaps: null, catalog: null,
  bai: null, baiList: [],            // Bài đang mở (mã) và danh sách Bài
  showArch: false,                   // hiện các Bài đã cất (Bài kiểm chứng)
  fork: null,                        // {branch, name, run, step, label, minYear, minMonth, rows, runs, dropped, history, until_year} khi "Rẽ nhánh từ đây"
  region: null, year: null,          // điểm bắt đầu đang chọn
  form: null,                        // biểu mẫu nhập
  cont: null,                        // {run, label, minYear, minMonth, bai, branch, runs, dropped} khi nhập thêm vào một nhánh
  last: null,                        // {base, branch} kết quả mở gần nhất
  jobs: [],                          // mã lần chạy gần đây
  cleanup: null,
  config: { dev: false },            // từ /api/config: máy chủ có chạy với --dev không
  dev: false,                        // công tắc "Chế độ phát triển" của trình duyệt này (chỉ có tác dụng khi máy chủ có --dev)
  passBlock: false,                  // mô hình của Bài đang mở chưa pass (từ /api/bai/<id>)
};
const PASS_MSG = 'Mô hình chưa pass.';
const MAIN_NAME = 'Lịch sử', HISTORY_NAME = 'Tái hiện';
const lastSeg = (name) => String(name || '').split(' › ').pop();       // tên nhánh lồng nhau "<cha> › <thay đổi> · từ <năm>": dòng thời gian chỉ hiện đoạn cuối
const devOn = () => !!(S.config && S.config.dev && S.dev);
/* dấu "mô hình chưa pass" đặt cạnh mọi chỗ hiện số của mô hình khi bật chế độ phát triển; null nếu không cần */
function devMark() {
  return devOn() && S.passBlock ? h('span', { class: 'devmark', title: 'Mô hình chưa pass, số này chỉ để xây và thử' }, 'mô hình chưa pass') : null;
}
/* mô hình chưa pass: rẽ nhánh bị chặn, trừ khi bật chế độ phát triển (máy chủ vẫn kiểm lại) */
const passBlocks = () => S.passBlock && !devOn();

function saveState() {
  try { localStorage.setItem('wsim.state', JSON.stringify({ region: S.region, year: S.year, form: S.form, last: S.last, submit: S.submit, cont: S.cont })); } catch (e) { /* bỏ qua */ }
}
const BAI_KEY = 'wsim.bai', ARCH_KEY = 'wsim.showarch', DEV_KEY = 'wsim.dev';
function loadBai() {
  try { S.bai = localStorage.getItem(BAI_KEY) || null; S.showArch = localStorage.getItem(ARCH_KEY) === '1'; S.dev = localStorage.getItem(DEV_KEY) === '1'; } catch (e) { /* bỏ qua */ }
}
function saveBai() {
  try { if (S.bai) localStorage.setItem(BAI_KEY, S.bai); else localStorage.removeItem(BAI_KEY); localStorage.setItem(ARCH_KEY, S.showArch ? '1' : '0'); localStorage.setItem(DEV_KEY, S.dev ? '1' : '0'); } catch (e) { /* bỏ qua */ }
}
/* địa chỉ trong Bài đang mở, ví dụ bhash('/nhap') */
function bhash(rest) { return S.bai ? '#/bai/' + S.bai + rest : '#/ban-do'; }
function curBai() { return S.baiList.find((b) => b.id === S.bai) || null; }
/* mở một Bài: bỏ trạng thái nhập của Bài trước */
function setBai(id) {
  if (S.bai !== id) { S.bai = id; S.form = null; S.cont = null; S.fork = null; S.last = null; S.submit = null; saveState(); }
  saveBai();
}
async function loadBaiList() {
  const d = await api('/api/bai');
  S.baiList = d.bai;
  if (S.bai && !curBai()) S.bai = null;
  if (!S.bai) { const f = S.baiList.find((b) => !b.archived); if (f) S.bai = f.id; }
  saveBai();
}
function loadState() {
  try {
    const d = JSON.parse(localStorage.getItem('wsim.state') || 'null');
    if (d) { S.region = d.region; S.year = d.year; S.form = d.form; S.last = d.last; S.submit = d.submit; S.cont = d.cont; }
  } catch (e) { /* bỏ qua */ }
}

/* Nhập thêm vào một nhánh: một đường duy nhất cho menu "Nhánh" ở màn Nhập và nút "Nhập thêm" ở màn Tạm dừng, nên hai nơi cùng luật.
   Máy chủ trả các dòng đã lưu của đầu nhánh (kèm nhãn nguồn), số lần chạy và năm chạy tới; lỗi (thiếu dữ liệu nhập...) ném ra để nơi gọi báo. */
async function continueFrom(branchId) {
  const fi = await api(`/api/bai/${encodeURIComponent(S.bai)}/fork?branch=${encodeURIComponent(branchId)}` + (devOn() ? '&dev=1' : ''));
  S.region = fi.region; S.year = fi.year;
  const F = S.form || (S.form = { mode: 'verify', rows: [], runs: 30, untilYear: null });
  S.fork = null; F.forkKey = null;
  S.cont = { run: fi.fork_run, label: fi.label, minYear: fi.min_year, minMonth: fi.min_month, bai: S.bai, branch: branchId, runs: fi.runs, dropped: fi.dropped };
  F.rows = fi.rows.map((r) => ({ ...r, locked: true }));
  F.mode = fi.mode || F.mode; F.history = fi.history || null; F.histKey = `${fi.region}@${fi.year}`; F.missing = null; F.branchName = '';
  if (fi.runs) F.runs = fi.runs;
  F.untilYear = Math.min(S.catalog.max_year, Math.max(fi.until_year, fi.min_year + (fi.stop_step >= fi.until ? 3 : 0)));
  saveState();
}

/* "Rẽ nhánh từ đây": máy chủ trả các dòng thừa hưởng; lỗi (chưa pass, không rẽ được từ nhánh này...) ném ra để nơi gọi báo */
async function openFork(branchId, step) {
  const fi = await api(`/api/bai/${encodeURIComponent(S.bai)}/fork?branch=${encodeURIComponent(branchId)}` + (step === null || step === undefined ? '' : `&step=${step}`) + (devOn() ? '&dev=1' : ''));
  S.region = fi.region; S.year = fi.year;
  S.fork = { bai: S.bai, branch: fi.branch, name: fi.name, run: fi.fork_run, step: fi.fork_step, label: fi.label, minYear: fi.min_year, minMonth: fi.min_month,
    rows: fi.rows, mode: fi.mode, runs: fi.runs, dropped: fi.dropped, history: fi.history, until_year: fi.until_year };
  S.cont = null;
  return fi;
}

function toast(msg, ms = 2600) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('on');
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove('on'), ms);
}

async function ensureRefs() {
  if (!S.snaps) S.snaps = await api('/api/snapshots');
  if (!S.catalog) S.catalog = await api('/api/catalog');
  if (!S.region && S.snaps.regions.length) {
    const r = S.snaps.regions[0];
    S.region = r.id;
  }
  const reg = S.snaps.regions.find((r) => r.id === S.region) || S.snaps.regions[0];
  if (reg && (!S.year || !reg.years.includes(S.year))) S.year = reg.years.includes(1991) ? 1991 : reg.years[0];
}

function regionName(id) {
  const r = S.snaps && S.snaps.regions.find((x) => x.id === id);
  return r ? r.name : id;
}

const NAV = [
  ['#/ban-do', 'Bản đồ', 'ban-do'],
  ['#/nhap', 'Nhập', 'nhap'],
  ['#/ket-qua', 'Kết quả', 'ket-qua'],
  ['#/nhanh', 'Nhánh', 'nhanh'],
];

function drawNav(route) {
  const nav = clear(document.getElementById('nav'));
  NAV.forEach(([href, text, key]) => {
    let to = key === 'ban-do' ? href : bhash('/' + key);
    let off = key !== 'ban-do' && !S.bai;
    if (key === 'ket-qua') {
      if (S.bai && S.last && S.last.bai === S.bai && S.last.base && S.last.branch) to = bhash(`/ket-qua/${S.last.base}/${S.last.branch}`); else off = true;
    }
    const on = route === key || (route === 'chay' && key === 'nhap');
    nav.appendChild(h('a', { href: to, class: (on ? 'on' : '') + (off ? ' off' : ''), 'aria-current': on ? 'page' : null }, text));
  });
  const ctx = document.getElementById('ctx');
  ctx.textContent = route === 'ban-do' && S.region && S.year ? `${regionName(S.region)} · ${S.year}` : '';
  drawBaiBtn();
}

/* ---------- Bài: nút ở thanh trên, menu chọn Bài, hộp tạo Bài ---------- */
let baiMenu = null;
function closeBaiMenu() { if (baiMenu) { baiMenu.remove(); baiMenu = null; } }
function drawBaiBtn() {
  closeBaiMenu();
  const box = clear(document.getElementById('baibox'));
  const b = curBai();
  const btn = h('button', { class: 'bai-btn', type: 'button', 'aria-haspopup': 'true', 'aria-expanded': 'false', onclick: (e) => { e.stopPropagation(); toggleBaiMenu(box); } },
    h('span', { class: 'bai-name' }, b ? b.name : 'Chọn Bài'), h('span', { class: 'caret', 'aria-hidden': 'true' }, '▾'));
  box.appendChild(btn);
}
function toggleBaiMenu(box) {
  if (baiMenu) { closeBaiMenu(); drawBaiBtn(); return; }
  const menu = h('div', { class: 'bai-menu', role: 'menu' });
  baiMenu = menu;
  const list = S.baiList.filter((b) => S.showArch || !b.archived);
  list.forEach((b) => menu.appendChild(h('button', { class: 'bai-item' + (b.id === S.bai ? ' on' : ''), type: 'button', role: 'menuitem',
    onclick: () => { closeBaiMenu(); switchBai(b.id); } },
    h('span', { class: 'bai-it-name' }, b.name), h('span', { class: 'muted' }, `${b.branches} nhánh`))));
  if (S.baiList.some((b) => b.archived)) {
    menu.appendChild(h('label', { class: 'bai-toggle' }, h('input', { type: 'checkbox', checked: S.showArch,
      onchange: (e) => { S.showArch = e.target.checked; saveBai(); closeBaiMenu(); toggleBaiMenu(box); } }), 'Hiện bài đã cất'));
  }
  if (S.config && S.config.dev) {                              // chỉ có khi máy chủ chạy với --dev: máy chủ vẫn kiểm lại mọi yêu cầu
    menu.appendChild(h('label', { class: 'bai-toggle' }, h('input', { type: 'checkbox', checked: S.dev,
      onchange: (e) => { S.dev = e.target.checked; saveBai(); closeBaiMenu(); drawBaiBtn(); render(); } }), 'Chế độ phát triển'));
  }
  menu.appendChild(h('button', { class: 'bai-item bai-new', type: 'button', role: 'menuitem', onclick: () => { closeBaiMenu(); drawBaiBtn(); newBaiDialog(); } }, 'Bài mới'));
  box.appendChild(menu);
  const btn = box.querySelector('.bai-btn');
  if (btn) btn.setAttribute('aria-expanded', 'true');
}
document.addEventListener('click', (e) => { if (baiMenu && !baiMenu.contains(e.target)) { closeBaiMenu(); drawBaiBtn(); } });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && baiMenu) { closeBaiMenu(); drawBaiBtn(); } });

function switchBai(id) {
  setBai(id);
  const keep = /^#\/bai\/[^/]+\/nhap/.test(location.hash) ? '/nhap' : '/nhanh';
  location.hash = bhash(keep);
  if (location.hash === bhash(keep)) render();
}

/* Hộp "Bài mới". opts.region, opts.year: điểm bắt đầu cố định (từ bản đồ); không có thì cho chọn vùng và năm. */
function newBaiDialog(opts = {}) {
  const fixed = !!(opts.region && opts.year);
  let region = opts.region || (S.snaps.regions[0] || {}).id;
  let year = opts.year || null;
  const regOf = () => S.snaps.regions.find((r) => r.id === region) || S.snaps.regions[0];
  const okYears = () => regOf().years.filter((y) => y <= S.catalog.max_year);
  if (!year) year = okYears().includes(1991) ? 1991 : okYears()[0];
  let edited = false;
  const nameIn = h('input', { type: 'text', value: '', maxlength: 80, 'aria-label': 'Tên', autocomplete: 'off' });
  const auto = () => { if (!edited) nameIn.value = `${regionName(region)} · bắt đầu ${year}`; };
  nameIn.addEventListener('input', () => { edited = true; });
  const regSel = h('select', { 'aria-label': 'Vùng', onchange: () => { region = regSel.value; fillYears(); auto(); } },
    S.snaps.regions.map((r) => h('option', { value: r.id, selected: r.id === region }, r.name)));
  const yearSel = h('select', { 'aria-label': 'Năm bắt đầu', onchange: () => { year = Number(yearSel.value); auto(); } });
  function fillYears() {
    clear(yearSel);
    okYears().forEach((y) => yearSel.appendChild(h('option', { value: y, selected: y === year }, y)));
    if (!okYears().includes(year)) { year = okYears()[0]; yearSel.value = year; }
  }
  fillYears(); auto();
  const err = h('div', { class: 'err', role: 'alert' });
  const go = h('button', { class: 'btn primary', type: 'button' }, 'Tạo');
  const back = h('div', { class: 'dlg-back' });
  const close = () => { back.remove(); document.removeEventListener('keydown', onKey); };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  go.onclick = async () => {
    go.disabled = true; clear(err);
    try {
      const r = await api('/api/bai', { name: nameIn.value, region, year });
      close();
      setBai(r.bai);
      S.jobs.push(r.job);
      await loadBaiList();
      location.hash = bhash('/chay/' + r.job);
    } catch (e) { err.textContent = e.message; go.disabled = false; }
  };
  nameIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
  const dlg = h('div', { class: 'dlg', role: 'dialog', 'aria-label': 'Bài mới' },
    h('h2', {}, 'Bài mới'),
    h('label', { class: 'fld' }, 'Tên', nameIn),
    fixed ? null : h('div', { class: 'dlg-row' }, h('label', { class: 'fld' }, 'Vùng', regSel), h('label', { class: 'fld' }, 'Năm bắt đầu', yearSel)),
    err, h('div', { class: 'actions' }, go, h('button', { class: 'btn ghost', type: 'button', onclick: close }, 'Huỷ')));
  back.appendChild(dlg);
  back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
  document.body.appendChild(back);
  nameIn.focus(); nameIn.select();
}

async function render() {
  if (S.cleanup) { try { S.cleanup(); } catch (e) { /* bỏ qua */ } S.cleanup = null; }
  const main = clear(document.getElementById('main'));
  main.className = '';
  let parts = (location.hash || '#/ban-do').replace(/^#\/?/, '').split('/');
  try {
    await ensureRefs();
    if (!S.configLoaded) { try { S.config = await api('/api/config'); } catch (e) { S.config = { dev: false }; } S.configLoaded = true; }
    await loadBaiList();
    if (parts[0] === 'bai') {                                  // #/bai/<mã>/<màn>/...
      const id = parts[1];
      if (!S.baiList.some((b) => b.id === id)) { location.replace(S.bai ? bhash('/nhanh') : '#/ban-do'); return; }
      setBai(id);
      parts = parts.slice(2);
    } else if (['nhap', 'chay', 'ket-qua', 'nhanh'].includes(parts[0]) && S.bai) {   // địa chỉ cũ: chuyển vào Bài đang mở
      location.replace(bhash('/' + parts.join('/')));
      return;
    }
    const route = parts[0] || 'ban-do';
    drawNav(route);
    if (route === 'ban-do') await viewMap(main);
    else if (['nhap', 'chay', 'ket-qua', 'nhanh'].includes(route) && !S.bai) viewNoBai(main);
    else if (route === 'nhap') await viewForm(main);
    else if (route === 'chay') await viewRun(main, parts[1]);
    else if (route === 'ket-qua') await viewResults(main, parts[1], parts[2]);
    else if (route === 'nhanh') await viewTree(main);
    else location.hash = '#/ban-do';
  } catch (e) {
    clear(main).appendChild(h('div', { class: 'page' }, h('div', { class: 'msg error' }, e.message || 'Máy gặp lỗi, hãy thử lại.')));
  }
}

function viewNoBai(main) {
  main.className = '';
  main.appendChild(h('div', { class: 'page' }, h('div', { class: 'card empty-bai' }, h('div', {}, 'Chưa có Bài.'),
    h('div', { class: 'actions' }, h('button', { class: 'btn primary', type: 'button', onclick: () => newBaiDialog() }, 'Bài mới'),
      h('a', { class: 'btn', href: '#/ban-do' }, 'Mở bản đồ')))));
}

window.addEventListener('hashchange', render);
loadState();
loadBai();
render();
