/* Màn 1 và 2: bản đồ có ô tìm kiếm, chọn năm, bảng hiện trạng. */
'use strict';

const CONF_ICON = {
  green: () => svg('svg', { viewBox: '0 0 12 12', width: 12, height: 12, 'aria-hidden': 'true' }, svg('circle', { cx: 6, cy: 6, r: 5, fill: COL.ink2 })),
  yellow: () => svg('svg', { viewBox: '0 0 12 12', width: 12, height: 12, 'aria-hidden': 'true' },
    svg('circle', { cx: 6, cy: 6, r: 4.5, fill: 'none', stroke: COL.ink2, 'stroke-width': 1.5 }), svg('path', { d: 'M6 1.5a4.5 4.5 0 0 0 0 9z', fill: COL.ink2 })),
  grey: () => svg('svg', { viewBox: '0 0 12 12', width: 12, height: 12, 'aria-hidden': 'true' }, svg('circle', { cx: 6, cy: 6, r: 4.5, fill: 'none', stroke: COL.ink2, 'stroke-width': 1.5 })),
};
const CONF_WORDS = { green: 'đo được', yellow: 'gián tiếp', grey: 'suy luận' };

function confTag(conf) {
  if (!conf) return h('span', { class: 'conf' }, '—');
  return h('span', { class: 'conf', title: CONF_WORDS[conf] }, (CONF_ICON[conf] || CONF_ICON.grey)(), CONF_WORDS[conf] || '—');
}


/* Trạng thái giữ lại khi đổi trang: ô chi tiết đã tải, lớp đang chọn, nơi đang chọn. */
const MV = { cells: {}, layer: 'prov', hl: null, hlId: null, grid: false, sel: null, gvar: null, gyear: {}, mode: null };
const MODE_KEY = 'worldsim.mapmode';
function savedMode() { try { return localStorage.getItem(MODE_KEY) === 'flat' ? 'flat' : 'globe'; } catch (e) { return 'globe'; } }
const GL_LABEL = { pop_density: 'Dân số', cropland_frac: 'Đất canh tác', precip_mm: 'Mưa' };
const GL_ORDER = ['pop_density', 'cropland_frac', 'precip_mm'];
const VIEW_ALT = 3;
const HOME_VIEW = { lat: 14, lon: 108, alt: VIEW_ALT };

function nearestYear(years, y) {
  return years.reduce((a, b) => (Math.abs(b - y) < Math.abs(a - y) ? b : a), years[0]);
}
function plain(s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'd').toLowerCase().trim(); }

async function viewMap(main) {
  main.className = 'fill';
  const root = h('div', { class: 'mapview' });
  const side = h('div', { class: 'side' });
  const wrap = h('div', { class: 'mapwrap' });
  const stage = h('div', { class: 'globe-stage' });
  wrap.appendChild(stage);
  root.append(side, wrap);
  main.appendChild(root);

  let alive = true, engine = null, rampOf = () => [];
  S.cleanup = () => { alive = false; if (engine) engine.dispose(); };
  try {
    const mod = await import('./globe.js');
    rampOf = mod.rampColors;
    engine = new mod.Globe(stage, { base: new URLSearchParams(location.search).get('globebase') || 'globe/' });
  } catch (e) {
    wrap.appendChild(h('div', { class: 'msg error globe-err' }, 'Không mở được quả địa cầu. Hãy bật tăng tốc đồ hoạ của trình duyệt.'));
  }
  const body = h('div', { class: 'side-body' });

  // ---------- ô tìm kiếm ----------
  const input = h('input', { type: 'text', placeholder: 'Tìm nơi, tỉnh, dân tộc', 'aria-label': 'Tìm nơi, tỉnh, dân tộc', autocomplete: 'off' });
  const searchBox = h('div', { class: 'search' },
    svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, svg('circle', { cx: 11, cy: 11, r: 7 }), svg('path', { d: 'M20 20l-4-4' })), input);
  const dd = h('div', { class: 'suggest', role: 'listbox', hidden: true });
  searchBox.appendChild(dd);
  side.append(searchBox, body);

  // ---------- hộp lớp tô màu và nút zoom trên quả cầu ----------
  const gSel = h('select', { 'aria-label': 'Tô màu theo' });
  const gYearNum = h('b', {});
  const gSlider = h('input', { type: 'range', min: 0, max: 0, step: 1, value: 0, 'aria-label': 'Năm' });
  const gYearBox = h('div', { class: 'yearbox compact', hidden: true }, h('div', { class: 'yr' }, h('span', { class: 'muted' }, 'Năm'), gYearNum), gSlider);
  const gGroup = h('div', { class: 'grp' }, h('label', { class: 'fld' }, 'Tô màu theo', gSel), gYearBox);
  const fSel = h('select', { 'aria-label': 'Ô chi tiết' });
  const gridChk = h('input', { type: 'checkbox' });
  const fGroup = h('div', { class: 'grp', hidden: true }, h('label', { class: 'fld' }, 'Ô chi tiết', fSel), h('label', { class: 'chk' }, gridChk, 'Đường lưới'));
  const tools = h('div', { class: 'maptools' }, gGroup, fGroup);
  const legendHost = h('div', { class: 'legends' });
  const tip = h('div', { class: 'globe-tip', hidden: true });
  if (!MV.mode) MV.mode = savedMode();         // giữ chế độ trong lúc trang còn mở, và ở localStorage cho lần sau
  const modeBtn = h('button', { class: 'btn', type: 'button' });
  const syncModeBtn = () => {        // nhãn là chế độ sẽ chuyển sang; aria-pressed = đang ở bản đồ phẳng
    modeBtn.textContent = MV.mode === 'flat' ? 'Quả cầu' : 'Bản đồ phẳng';
    modeBtn.setAttribute('aria-pressed', MV.mode === 'flat' ? 'true' : 'false');
  };
  syncModeBtn();
  modeBtn.onclick = () => {
    if (!engine) return;
    MV.mode = engine.flat ? 'globe' : 'flat';
    try { localStorage.setItem(MODE_KEY, MV.mode); } catch (e) { /* không lưu được thì thôi */ }
    syncModeBtn();
    engine.setMode(MV.mode);
  };
  const zoom = h('div', { class: 'globe-zoom' }, modeBtn,
    h('button', { class: 'btn', 'aria-label': 'Phóng to', onclick: () => engine && engine.zoomBy(0.5) }, '+'),
    h('button', { class: 'btn', 'aria-label': 'Thu nhỏ', onclick: () => engine && engine.zoomBy(2) }, '−'),
    h('button', { class: 'btn', onclick: () => engine && engine.flyTo({ alt: 'world' }) }, 'Toàn cầu'));
  if (engine) wrap.append(tools, legendHost, tip, zoom);

  let data = null;            // ô chi tiết của vùng chạy được
  let ui = null;              // phần tử của bảng vùng khi đang mở
  let fineTip = null, fineLegend = null;

  // ---------- lớp toàn cầu ----------
  function layerList() {
    const L = (engine && engine.meta && engine.meta.layers) || {};
    const ks = Object.keys(L);
    return [...GL_ORDER.filter((k) => L[k]), ...ks.filter((k) => !GL_ORDER.includes(k))];
  }
  const lname = (v) => GL_LABEL[v] || (engine.layerInfo(v) || {}).label || v;
  function gfmt(info, v, withUnit = true) {
    if (v === null || v === undefined) return '—';
    if (info.scale !== 'log' && info.max <= 1) return pct(v, 0);
    return sig(Number(v.toPrecision(2)), 3) + (withUnit && info.unit ? ' ' + info.unit : '');
  }
  function drawGlobalOptions() {
    const vars = layerList();
    gGroup.hidden = !vars.length;
    clear(gSel).appendChild(h('option', { value: '' }, 'Không'));
    vars.forEach((v) => gSel.appendChild(h('option', { value: v }, lname(v))));
    if (!vars.includes(MV.gvar)) MV.gvar = null;
    gSel.value = MV.gvar || '';
  }
  async function setGlobal(v, year) {
    if (!engine) return;
    const prev = { v: MV.gvar };
    if (!v) {
      MV.gvar = null; gYearBox.hidden = true; await engine.setLayer(null); drawLegend(); return;
    }
    const info = engine.layerInfo(v);
    const years = (info && info.years) || [];
    const y = year || MV.gyear[v] || nearestYear(years, S.year || 1991);
    try {
      await engine.setLayer(v, y);
    } catch (e) {
      toast('Không tải được số liệu. Hãy thử lại.');
      gSel.value = prev.v || ''; return;
    }
    if (!alive) return;
    MV.gvar = v; MV.gyear[v] = y;
    gYearBox.hidden = false;
    gSlider.max = years.length - 1; gSlider.value = Math.max(0, years.indexOf(y)); gYearNum.textContent = y;
    drawLegend();
  }
  gSel.onchange = () => setGlobal(gSel.value || null);
  gSlider.oninput = () => { const info = engine.layerInfo(MV.gvar); gYearNum.textContent = info.years[Number(gSlider.value)]; };
  gSlider.onchange = () => { const info = engine.layerInfo(MV.gvar); setGlobal(MV.gvar, info.years[Number(gSlider.value)]); };

  function drawLegend() {
    clear(legendHost);
    if (!engine) return;
    if (MV.gvar) {
      const info = engine.layerInfo(MV.gvar);
      const lo = info.scale === 'log' ? Math.pow(10, info.min) : info.min, hi = info.scale === 'log' ? Math.pow(10, info.max) : info.max;
      legendHost.appendChild(h('div', { class: 'legend' }, h('div', { class: 'lg-title' }, lname(MV.gvar) + (info.unit && !(info.scale !== 'log' && info.max <= 1) ? ' (' + info.unit + ')' : '')),
        h('div', { class: 'lg-bar', style: { background: 'linear-gradient(to right,' + rampOf(MV.gvar).join(',') + ')' } }),
        h('div', { class: 'lg-ends' }, h('span', {}, gfmt(info, lo, false)), h('span', {}, gfmt(info, hi, false))),
        info.source ? h('div', { class: 'lg-src' }, 'Nguồn: ' + info.source) : null));
    }
    if (fineLegend && engine.fineVisible) legendHost.appendChild(fineLegend);
  }
  // ---------- ô chi tiết (Tây Nguyên) ----------
  function layerOptions() {
    clear(fSel);
    fSel.appendChild(h('option', { value: 'prov' }, 'Tỉnh'));
    const g1 = h('optgroup', { label: 'Chỉ số' });
    data.layers.forEach((l) => g1.appendChild(h('option', { value: 'var:' + l.var }, l.label)));
    fSel.appendChild(g1);
    const g2 = h('optgroup', { label: 'Dân tộc' });
    data.ethnic.forEach((e) => g2.appendChild(h('option', { value: 'eth:' + e.id }, e.name)));
    fSel.appendChild(g2);
    if (![...fSel.options].some((o) => o.value === MV.layer)) MV.layer = 'prov';
    fSel.value = MV.layer;
    fGroup.hidden = false;
  }

  function paintMap() {
    if (!data || !engine) return;
    const hl = MV.hl;
    const dim = (i) => hl !== null && data.cells.prov[i] !== hl;
    let colorOf, tip_, legend;
    const prov = (i) => data.provinces[data.cells.prov[i]].name;
    if (MV.layer === 'prov') {
      colorOf = (i) => COL.cat[data.cells.prov[i] % 8];
      tip_ = (i) => [prov(i)];
      legend = h('div', { class: 'legend' }, data.provinces.map((p, k) => h('div', { class: 'lg-row' }, h('span', { class: 'lg-sw', style: { background: COL.cat[k % 8] } }), p.name)));
    } else {
      let vals, label, kind, conf = null, fmt;
      if (MV.layer.startsWith('var:')) {
        const l = data.layers.find((x) => 'var:' + x.var === MV.layer);
        vals = l.values; label = l.label; kind = l.kind; conf = l.conf;
        fmt = (v) => fval(v, { kind: l.kind, internal: false }) + (l.kind === 'count' && l.unit ? ' ' + l.unit : '');
      } else {
        const e = data.ethnic.find((x) => 'eth:' + x.id === MV.layer);
        vals = e.shares; label = 'Tỷ lệ ' + e.name; kind = 'fraction';
        fmt = (v) => pct(v, 0);
      }
      const lo = Math.min(...vals), hi = Math.max(...vals);
      const tr = (v) => (kind === 'count' ? Math.sqrt(Math.max(0, v - lo)) / Math.sqrt(Math.max(1e-12, hi - lo)) : (v - lo) / Math.max(1e-12, hi - lo));
      colorOf = (i) => seqColor(Math.min(0.999, tr(vals[i])));
      tip_ = (i) => [prov(i), label + ': ' + fmt(vals[i]), conf ? 'Độ tin cậy: ' + (CONF_WORDS[conf[i]] || '—') : null];
      legend = h('div', { class: 'legend' }, h('div', { class: 'lg-title' }, label),
        h('div', { class: 'lg-bar' }, COL.seq.map((c) => h('span', { style: { background: c } }))),
        h('div', { class: 'lg-ends' }, h('span', {}, fmt(lo)), h('span', {}, fmt(hi))));
    }
    fineTip = tip_; fineLegend = legend;
    engine.paintRegion((i) => ({ fill: colorOf(i), opacity: dim(i) ? 0.12 : (MV.layer === 'prov' ? 0.5 : 0.85) }));
    drawLegend();
  }
  fSel.onchange = () => { MV.layer = fSel.value; paintMap(); };
  gridChk.checked = MV.grid;
  gridChk.onchange = () => { MV.grid = gridChk.checked; if (engine) engine.setRegionGrid(MV.grid); paintMap(); };

  async function loadData(y) {
    const id = `${S.region}@${y}`;
    data = MV.cells[id] || (MV.cells[id] = await api('/api/cells?snapshot=' + encodeURIComponent(id)));
    if (!alive || !engine) return;
    engine.setRegion(data);
    engine.setRegionGrid(MV.grid);
    layerOptions();
    // tỉnh đang chọn có thể đổi chỉ số theo năm
    if (MV.hlId) { const k = data.provinces.findIndex((p) => p.id === MV.hlId); MV.hl = k >= 0 ? k : null; }
    drawHl(); paintMap();
  }
  const hlCells = () => (MV.hl !== null && data ? data.cells.prov.map((p, i) => (p === MV.hl ? i : -1)).filter((i) => i >= 0) : null);
  function regionBBox() { return engine && data ? engine.regionBBox(hlCells()) : null; }

  // ---------- bảng bên trái ----------
  function showHome() {
    MV.sel = null; ui = null;
    clear(body).appendChild(h('div', { class: 'head-row' }, S.snaps.regions.map((r) => h('button', { class: 'btn', onclick: () => openRegion(r.id) }, r.name))));
  }

  function showPlace(p) {
    ui = null;
    MV.sel = { type: 'place', p };
    clear(body).append(...[
      h('div', { class: 'where' }, h('span', { class: 'name' }, p.name || '—')),
      p.line2 ? h('div', { class: 'muted' }, p.line2) : null,
      p.ethnic && p.ethnic.length ? h('div', {}, 'Dân tộc: ' + p.ethnic.join(', ')) : null,
      p.clearable ? h('div', {}, h('button', { class: 'btn ghost', onclick: () => { if (engine) engine.setHighlight(null); showHome(); } }, 'Bỏ chọn')) : null].filter(Boolean));
  }

  function drawHl() {
    if (!ui) return;
    clear(ui.hlChip);
    if (MV.hl === null || !data) { ui.hlChip.hidden = true; return; }
    ui.hlChip.hidden = false;
    ui.hlChip.append(h('span', { class: 'tag' }, data.provinces[MV.hl].name),
      h('button', { class: 'btn ghost', onclick: () => { MV.hl = null; MV.hlId = null; drawHl(); paintMap(); fly(regionBBox()); } }, 'Bỏ chọn'));
  }

  function fly(bbox, instant) { if (engine && bbox) engine.flyTo({ bbox, instant }); }

  async function showRegion(opts = {}) {
    const reg = S.snaps.regions.find((r) => r.id === S.region) || S.snaps.regions[0];
    const years = reg.years;
    MV.sel = { type: 'region' };
    const yearNum = h('b', {});
    const slider = h('input', { type: 'range', min: years[0], max: years[years.length - 1], step: 1, value: S.year, 'aria-label': 'Năm' });
    const yearBox = h('div', { class: 'yearbox' },
      h('div', { class: 'yr' }, h('span', { class: 'muted' }, 'Năm'), yearNum),
      slider,
      h('div', { class: 'ticks' }, years.filter((_, i) => i % 3 === 0 || i === years.length - 1).map((y) => h('span', {}, y))));
    const late = S.year > S.catalog.max_year;
    const goBtn = h('button', { class: 'btn primary', disabled: late, onclick: () => newBaiDialog({ region: S.region, year: S.year }) }, 'Bài mới tại đây');
    const lateMsg = h('div', { class: 'muted', hidden: !late }, startYearMsg());
    const statusBox = h('div', {});
    const hlChip = h('div', { class: 'head-row', hidden: true });
    ui = { hlChip };
    clear(body).append(
      h('div', { class: 'where' }, h('span', { class: 'name' }, reg.name),
        h('button', { class: 'btn ghost', onclick: () => { MV.hl = null; MV.hlId = null; if (engine) engine.setHighlight(null); paintMap(); showHome(); } }, 'Đóng')),
      hlChip, yearBox, goBtn, lateMsg, statusBox);

    async function loadYear(y, o = {}) {
      S.year = y; saveState();
      yearNum.textContent = y;
      slider.value = y;
      const nowLate = y > S.catalog.max_year;
      goBtn.disabled = nowLate;
      lateMsg.hidden = !nowLate;
      document.getElementById('ctx').textContent = `${reg.name} · ${y}`;
      clear(statusBox).appendChild(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), ' Đang tải'));
      try { await loadData(y); } catch (e) { clear(statusBox).appendChild(h('div', { class: 'msg error' }, e.message)); return; }
      if (!alive || ui === null || ui.hlChip !== hlChip) return;
      if (o.fly) fly(regionBBox(), o.fly === 'instant');
      try {
        const st = await api('/api/status?snapshot=' + encodeURIComponent(`${S.region}@${y}`) + '&runs=' + ((S.form && S.form.runs) || 30));
        if (alive && S.year === y && ui && ui.hlChip === hlChip) renderStatus(statusBox, st, y);
      } catch (e) { if (S.year === y) clear(statusBox).appendChild(h('div', { class: 'msg error' }, e.message)); }
    }
    slider.oninput = () => { yearNum.textContent = slider.value; };
    slider.onchange = () => loadYear(Number(slider.value));
    await loadYear(S.year, { fly: opts.fly === undefined ? 'smooth' : opts.fly });
  }

  async function openRegion(id, opts = {}) {
    if (id && id !== S.region && S.snaps.regions.some((r) => r.id === id)) { S.region = id; saveState(); }
    const reg = S.snaps.regions.find((r) => r.id === S.region) || S.snaps.regions[0];
    if (!reg.years.includes(S.year)) S.year = nearestYear(reg.years, S.year);
    if (opts.layer) MV.layer = opts.layer;
    await showRegion(opts);
  }

  // ---------- tìm kiếm ----------
  let items = [], idx = -1, seq = 0;
  const closeDd = () => { dd.hidden = true; idx = -1; };
  function drawDd() {
    clear(dd);
    items.forEach((it, i) => dd.appendChild(h('div', { class: 'sg-item' + (i === idx ? ' on' : ''), role: 'option', onmousedown: (e) => { e.preventDefault(); pick(it); } },
      h('span', { class: 'sg-name' }, it.name), h('span', { class: 'sg-kind' }, it.ctx))));
    dd.hidden = !items.length;
  }
  async function search(q) {
    if (!q.trim()) return [];
    const r = await api('/api/search?q=' + encodeURIComponent(q) + '&limit=20');
    return r.items.map((it) => ({ ...it, kind: String(it.kind || '').toLowerCase(), region: it.region || (it.map && it.map.region) || null, ctx: it.context || it.kind_label || '' }));
  }
  const runSearch = debounce(async () => {
    const my = ++seq;
    let r = [];
    try { r = await search(input.value); } catch (e) { r = []; }
    if (my !== seq || !alive) return;
    items = r; idx = -1; drawDd();
  }, 150);
  input.addEventListener('input', runSearch);
  input.addEventListener('focus', runSearch);
  input.addEventListener('blur', () => setTimeout(closeDd, 150));
  input.addEventListener('keydown', async (e) => {
    if (e.key === 'Escape') { closeDd(); return; }
    if (e.key === 'ArrowDown' && items.length) { idx = Math.min(items.length - 1, idx + 1); drawDd(); e.preventDefault(); return; }
    if (e.key === 'ArrowUp' && items.length) { idx = Math.max(0, idx - 1); drawDd(); e.preventDefault(); return; }
    if (e.key !== 'Enter') return;
    e.preventDefault();
    if (idx >= 0) { pick(items[idx]); return; }
    const my = ++seq;
    let r = [];
    try { r = await search(input.value); } catch (er) { r = []; }
    if (my !== seq || !alive) return;
    items = r; drawDd();
    if (!r.length) return;
    const nq = plain(input.value);
    const exact = r.filter((it) => plain(it.name) === nq || (it.others || []).some((o) => plain(o) === nq));
    // nhiều nơi trùng tên: để người dùng chọn một trong danh sách
    if (exact.length > 1) return;
    pick(r[0]);
  });

  async function pick(it) {
    closeDd(); input.value = '';
    if (!engine) return;
    engine.setHighlight(null);
    let cells = null;
    if (it.cells_url) {                       // dân tộc: các ô có nhóm này
      try { cells = ((await api(it.cells_url)) || {}).cells || []; } catch (e) { toast(e.message); return; }
    }
    if (it.region) {                          // thuộc vùng chạy được: mở bảng vùng như trang Bản đồ cũ
      if (cells && cells.length) engine.setHighlight(cells);      // đặt trước: mở bảng chờ tải hiện trạng khá lâu
      MV.hl = null; MV.hlId = null;
      const opts = { fly: 'smooth' };
      if (it.kind === 'province' || it.kind === 'admin1') MV.hlId = it.id;
      if (it.kind === 'ethnic') opts.layer = 'eth:' + it.id;
      if (it.kind === 'province' || it.kind === 'ethnic' || it.kind === 'region') {
        await openRegion(it.region, opts);
      } else {
        await openRegion(it.region, { ...opts, fly: false });
        if (it.bbox || it.lat !== undefined) engine.flyTo(it.bbox ? { bbox: it.bbox } : { lat: it.lat, lon: it.lon, alt: 0.1 });
      }
      return;
    }
    if (cells) {
      if (cells.length) {
        engine.setHighlight(cells);
        engine.flyTo({ bbox: engine.bboxOfCells(cells) });
      }
      showPlace({ name: it.name, line2: it.kind_label || '', ethnic: [], clearable: true });
      return;
    }
    if (!it.bbox && (it.lat === undefined || it.lat === null)) { toast('Chưa có vị trí.'); return; }
    if (it.bbox) engine.flyTo({ bbox: it.bbox });
    else engine.flyTo({ lat: it.lat, lon: it.lon, alt: it.kind === 'place' ? 0.02 : 0.1 });
    const info = it.lat !== undefined && it.lat !== null ? engine.nearestLand(it.lat, it.lon) : null;
    let eth = info ? info.ethnic : [];
    if (it.kind === 'country') {
      const c = engine.findCountry(it.name) || (info && info.c);
      if (c) eth = engine.ethnicAggregate('country', c);
    } else if (it.kind === 'admin1') {
      const a = engine.findAdmin1(it.name, it.lat, it.lon) || (info && info.a);
      if (a) eth = engine.ethnicAggregate('admin1', a);
    }
    showPlace({ name: it.name, line2: it.kind === 'country' ? '' : ((info && info.country) || it.ctx), ethnic: eth });
  }

  // ---------- trỏ và bấm trên quả cầu ----------
  function tipOf(hit) {
    const lines = [];
    const info = hit.i >= 0 ? engine.lookupCell(hit.i) : null;
    if (hit.fine >= 0 && fineTip) fineTip(hit.fine).filter(Boolean).forEach((t) => lines.push(t));
    else if (info) { lines.push(info.admin1 || info.country); if (info.admin1 && info.country) lines.push(info.country); }
    if (!lines.length) return null;
    if (info && info.ethnic.length) lines.push('Dân tộc: ' + info.ethnic.join(', '));
    if (MV.gvar && hit.i >= 0) {
      const v = engine.layerValueAt(hit.i), li = engine.layerInfo(MV.gvar);
      if (v !== null && li) lines.push(lname(MV.gvar) + ': ' + gfmt(li, v));
    }
    return lines.filter(Boolean);
  }
  let tipKey = '';
  function showTip(hit) {
    if (!hit) { tip.hidden = true; tipKey = ''; return; }
    const key = hit.i + ':' + hit.fine + ':' + MV.gvar;
    if (key !== tipKey) {
      const lines = tipOf(hit);
      if (!lines) { tip.hidden = true; tipKey = ''; return; }
      clear(tip);
      lines.forEach((t, k) => tip.appendChild(h(k ? 'div' : 'strong', {}, t)));
      tipKey = key;
    }
    tip.hidden = false;
    const w = wrap.clientWidth, hh = wrap.clientHeight;
    tip.style.left = Math.min(hit.x + 14, w - tip.offsetWidth - 6) + 'px';
    tip.style.top = Math.min(hit.y + 16, hh - tip.offsetHeight - 6) + 'px';
  }

  if (engine) {
    engine.on('hover', showTip);
    let lastFine = null;
    engine.on('view', (v) => { if (v.fine !== lastFine) { lastFine = v.fine; drawLegend(); } });
    engine.on('click', (hit) => {
      if (!hit) return;
      if (engine.regionCellAt(hit.lat, hit.lon) >= 0) { openRegion(S.region, { fly: 'smooth' }); return; }
      const info = hit.i >= 0 ? engine.lookupCell(hit.i) : null;
      if (!info) return;
      engine.setHighlight(null);
      showPlace({ name: info.admin1 || info.country, line2: info.admin1 ? info.country : '', ethnic: info.ethnic });
    });
    engine.flyTo({ ...HOME_VIEW, instant: true });
    if (MV.mode === 'flat') engine.setMode('flat', { instant: true });
    await engine.load();
    if (!alive) return;
    drawGlobalOptions();
    if (MV.gvar) await setGlobal(MV.gvar, MV.gyear[MV.gvar]);
    drawLegend();
  }

  // ---------- khởi động ----------
  if (MV.sel && MV.sel.type === 'region') {
    await openRegion(S.region, { fly: 'instant' });
  } else {
    if (MV.sel && MV.sel.type === 'place') showPlace(MV.sel.p); else showHome();
    if (engine) {
      try { await loadData(S.year); } catch (e) { /* vùng chạy được chưa có ô chi tiết: bỏ qua */ }
    }
  }
}

function startYearMsg() { return `Chọn năm bắt đầu từ ${S.catalog.max_year} trở về trước.`; }

function renderStatus(box, st, year) {
  clear(box);
  const hasBase = !!st.base;
  const wbv = (st.base && st.base.widened_by_var) || {};
  // dải của biến chưa hiệu chỉnh thường hẹp hơn thực tế
  const rawTag = (v) => (hasBase && wbv[v] === false ? h('span', { class: 'tag raw', title: 'Khoảng này thường hẹp hơn thực tế' }, 'dải chưa hiệu chỉnh') : null);
  box.appendChild(h('div', { class: 'stat-h' }, h('h3', {}, 'Hiện trạng đầu năm ' + year)));
  st.indicators.forEach((ind) => {
    const f = { kind: ind.kind, internal: false };
    const bandText = (b) => (b ? `${fval(b[1], f)} (${fval(b[0], f)} đến ${fval(b[2], f)})` : '—');
    const reg = ind.region;
    const rows = Object.keys(ind.provinces).sort().map((p) => {
      const e = ind.provinces[p];
      return [h('span', { class: 'pn' }, st.province_names[p] || p),
        h('span', { class: 'pv' }, fval(e.value, f), ' ', confTag(e.conf),
          hasBase && e.base_band ? h('span', { class: 'muted' }, ' · cuối ' + st.base.year_end + ': ' + bandText(e.base_band)) : null,
          hasBase && e.base_band ? [' ', rawTag(ind.var)] : null)];
    });
    box.appendChild(h('div', { class: 'ind' },
      h('div', { class: 'ind-h' }, h('span', { class: 'ind-name' }, ind.label), confTag(reg.conf)),
      h('div', { class: 'ind-v' },
        h('span', { class: 'big' }, fval(reg.value, f)), ind.kind === 'count' ? h('span', { class: 'muted' }, ind.unit) : null,
        hasBase ? h('span', { class: 'base' }, `Cuối ${st.base.year_end} nếu không ai làm gì: ${bandText(reg.base_band)}`, ' ', rawTag(ind.var)) : null),
      h('details', {}, h('summary', {}, 'Từng tỉnh'),
        h('div', { class: 'prov-rows' }, rows))));
  });
}
