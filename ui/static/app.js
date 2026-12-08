/* Định tuyến và trạng thái chung. Mỗi màn là một hàm view*(main) trong các file view_*.js. */
'use strict';

const S = {
  snaps: null, catalog: null,
  region: null, year: null,          // điểm bắt đầu đang chọn
  form: null,                        // biểu mẫu nhập
  cont: null,                        // {run, label, step, minYear, minMonth} khi nhập thêm vào một nhánh đang dừng
  last: null,                        // {base, branch} kết quả mở gần nhất
  jobs: [],                          // mã lần chạy gần đây
  cleanup: null,
};

function saveState() {
  try { localStorage.setItem('wsim.state', JSON.stringify({ region: S.region, year: S.year, form: S.form, last: S.last, submit: S.submit, cont: S.cont })); } catch (e) { /* bỏ qua */ }
}
function loadState() {
  try {
    const d = JSON.parse(localStorage.getItem('wsim.state') || 'null');
    if (d) { S.region = d.region; S.year = d.year; S.form = d.form; S.last = d.last; S.submit = d.submit; S.cont = d.cont; }
  } catch (e) { /* bỏ qua */ }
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
    let to = href;
    let off = false;
    if (key === 'ket-qua') {
      if (S.last && S.last.base && S.last.branch) to = `#/ket-qua/${S.last.base}/${S.last.branch}`; else off = true;
    }
    const on = route === key || (route === 'chay' && key === 'nhap');
    nav.appendChild(h('a', { href: to, class: (on ? 'on' : '') + (off ? ' off' : ''), 'aria-current': on ? 'page' : null }, text));
  });
  const ctx = document.getElementById('ctx');
  ctx.textContent = S.region && S.year ? `${regionName(S.region)} · ${S.year}` : '';
}

async function render() {
  if (S.cleanup) { try { S.cleanup(); } catch (e) { /* bỏ qua */ } S.cleanup = null; }
  const main = clear(document.getElementById('main'));
  main.className = '';
  const parts = (location.hash || '#/ban-do').replace(/^#\/?/, '').split('/');
  const route = parts[0] || 'ban-do';
  try {
    await ensureRefs();
    drawNav(route);
    if (route === 'ban-do') await viewMap(main);
    else if (route === 'nhap') await viewForm(main);
    else if (route === 'chay') await viewRun(main, parts[1]);
    else if (route === 'ket-qua') await viewResults(main, parts[1], parts[2]);
    else if (route === 'nhanh') await viewTree(main);
    else location.hash = '#/ban-do';
  } catch (e) {
    clear(main).appendChild(h('div', { class: 'page' }, h('div', { class: 'msg error' }, e.message || 'Máy gặp lỗi, hãy thử lại.')));
  }
}

window.addEventListener('hashchange', render);
loadState();
render();
