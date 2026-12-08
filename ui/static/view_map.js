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

const MV = { cells: {}, layer: 'prov', hl: null, grid: false, tiles: false };

function nearestYear(years, y) {
  return years.reduce((a, b) => (Math.abs(b - y) < Math.abs(a - y) ? b : a), years[0]);
}

async function viewMap(main) {
  main.className = 'fill';
  const reg = S.snaps.regions.find((r) => r.id === S.region) || S.snaps.regions[0];
  const years = reg.years;
  const root = h('div', { class: 'mapview' });
  const side = h('div', { class: 'side' });
  const wrap = h('div', { class: 'mapwrap' });
  const mapEl = h('div', { id: 'map' });
  wrap.appendChild(mapEl);
  root.append(side, wrap);
  main.appendChild(root);

  // ---------- ô tìm kiếm ----------
  const input = h('input', { type: 'text', placeholder: 'Tìm nơi, tỉnh, dân tộc', 'aria-label': 'Tìm nơi, tỉnh, dân tộc', autocomplete: 'off' });
  const searchBox = h('div', { class: 'search' },
    svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, svg('circle', { cx: 11, cy: 11, r: 7 }), svg('path', { d: 'M20 20l-4-4' })), input);
  attachSuggest(input, async (q) => {
    if (!q.trim()) return [];
    const r = await api('/api/search?q=' + encodeURIComponent(q) + '&year=' + S.year);
    return r.items.map((it) => ({ ...it, name: it.name, note: it.map ? it.kind_label : it.kind_label + ' · Sắp có', dim: !it.map }));
  }, (it) => { input.value = ''; pick(it); });
  const hlChip = h('div', { class: 'head-row', hidden: true });

  const yearNum = h('b', {});
  const slider = h('input', { type: 'range', min: years[0], max: years[years.length - 1], step: 1, value: S.year, 'aria-label': 'Năm' });
  const yearBox = h('div', { class: 'yearbox' },
    h('div', { class: 'yr' }, h('span', { class: 'muted' }, 'Năm'), yearNum),
    slider,
    h('div', { class: 'ticks' }, years.filter((_, i) => i % 3 === 0 || i === years.length - 1).map((y) => h('span', {}, y))));
  const goBtn = h('button', { class: 'btn primary', onclick: () => { S.cont = null; saveState(); location.hash = '#/nhap'; } }, 'Nhập tác động');
  const statusBox = h('div', {});
  side.append(searchBox, h('div', { class: 'where' }, h('span', { class: 'name' }, reg.name)), hlChip, yearBox, goBtn, statusBox);

  // ---------- công cụ trên bản đồ ----------
  const layerSel = h('select', { 'aria-label': 'Tô màu theo' });
  const gridChk = h('input', { type: 'checkbox' });
  const tilesChk = h('input', { type: 'checkbox' });
  const tools = h('div', { class: 'maptools' },
    h('label', { class: 'fld' }, 'Tô màu theo', layerSel),
    h('label', { class: 'chk' }, gridChk, 'Đường lưới'),
    h('label', { class: 'chk' }, tilesChk, 'Nền bản đồ'));
  wrap.appendChild(tools);
  const legendHost = h('div', {});
  wrap.appendChild(legendHost);

  const cm = new CellMap(mapEl, { tiles: MV.tiles });
  let alive = true;
  S.cleanup = () => { alive = false; cm.map.remove(); };
  gridChk.checked = MV.grid; cm.setGrid(MV.grid);
  tilesChk.checked = MV.tiles; cm.setTiles(MV.tiles);
  gridChk.onchange = () => { MV.grid = gridChk.checked; cm.setGrid(MV.grid); };
  tilesChk.onchange = () => { MV.tiles = tilesChk.checked; cm.setTiles(MV.tiles); };

  let data = null;
  let fitted = false;

  function layerOptions() {
    clear(layerSel);
    layerSel.appendChild(h('option', { value: 'prov' }, 'Tỉnh'));
    const g1 = h('optgroup', { label: 'Chỉ số' });
    data.layers.forEach((l) => g1.appendChild(h('option', { value: 'var:' + l.var }, l.label)));
    layerSel.appendChild(g1);
    const g2 = h('optgroup', { label: 'Dân tộc' });
    data.ethnic.forEach((e) => g2.appendChild(h('option', { value: 'eth:' + e.id }, e.name)));
    layerSel.appendChild(g2);
    if (![...layerSel.options].some((o) => o.value === MV.layer)) MV.layer = 'prov';
    layerSel.value = MV.layer;
  }

  function paintMap() {
    if (!data) return;
    const hl = MV.hl;
    const dim = (i) => hl !== null && data.cells.prov[i] !== hl;
    let colorOf, tip, legend;
    const prov = (i) => data.provinces[data.cells.prov[i]].name;
    if (MV.layer === 'prov') {
      colorOf = (i) => COL.cat[data.cells.prov[i] % 8];
      tip = (i) => [prov(i)];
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
      tip = (i) => [prov(i), label + ': ' + fmt(vals[i]), conf ? 'Độ tin cậy: ' + (CONF_WORDS[conf[i]] || '—') : null];
      legend = h('div', { class: 'legend' }, h('div', { class: 'lg-title' }, label),
        h('div', { class: 'lg-bar' }, COL.seq.map((c) => h('span', { style: { background: c } }))),
        h('div', { class: 'lg-ends' }, h('span', {}, fmt(lo)), h('span', {}, fmt(hi))));
    }
    cm.paint((i) => ({ fill: colorOf(i), opacity: dim(i) ? 0.12 : (MV.layer === 'prov' ? 0.5 : 0.85) }));
    cm.setTip((i) => { const d = document.createElement('div'); tip(i).filter(Boolean).forEach((t, k) => { const x = document.createElement(k ? 'div' : 'strong'); x.textContent = t; d.appendChild(x); }); return d; });
    clear(legendHost).appendChild(legend);
    cm.showLabels(true);
  }

  function drawHl() {
    clear(hlChip);
    if (MV.hl === null || !data) { hlChip.hidden = true; return; }
    hlChip.hidden = false;
    hlChip.append(h('span', { class: 'tag' }, data.provinces[MV.hl].name), h('button', { class: 'btn ghost', onclick: () => { MV.hl = null; MV.hlId = null; drawHl(); paintMap(); cm.fit(); } }, 'Bỏ chọn'));
  }

  async function loadYear(y, opts = {}) {
    S.year = y; saveState();
    yearNum.textContent = y;
    slider.value = y;
    document.getElementById('ctx').textContent = `${reg.name} · ${y}`;
    const id = `${S.region}@${y}`;
    clear(statusBox).appendChild(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), ' Đang tải'));
    try {
      data = MV.cells[id] || (MV.cells[id] = await api('/api/cells?snapshot=' + encodeURIComponent(id)));
    } catch (e) { clear(statusBox).appendChild(h('div', { class: 'msg error' }, e.message)); return; }
    if (!alive) return;
    cm.setCells(data.cells, data.provinces, data.grid);
    layerOptions();
    // tỉnh đang chọn có thể đổi chỉ số theo năm
    if (MV.hlId) { const k = data.provinces.findIndex((p) => p.id === MV.hlId); MV.hl = k >= 0 ? k : null; }
    drawHl(); paintMap();
    if (!fitted || opts.fit) { cm.fit(MV.hl !== null ? data.cells.prov.map((p, i) => (p === MV.hl ? i : -1)).filter((i) => i >= 0) : null); fitted = true; }
    try {
      const st = await api('/api/status?snapshot=' + encodeURIComponent(id) + '&runs=' + ((S.form && S.form.runs) || 30));
      if (alive && S.year === y) renderStatus(statusBox, st, y);
    } catch (e) { if (S.year === y) clear(statusBox).appendChild(h('div', { class: 'msg error' }, e.message)); }
  }

  function pick(it) {
    if (!it.map) { toast('Sắp có'); return; }
    const m = it.map;
    if (it.kind === 'REGION') {
      S.region = it.id; MV.hl = null; MV.hlId = null;
      S.year = m.years.includes(S.year) ? S.year : (m.years.includes(1991) ? 1991 : m.years[0]);
      if (m.region !== reg.id) { saveState(); render(); return; }
      loadYear(S.year, { fit: true });
    } else if (it.kind === 'PROVINCE') {
      if (m.region !== S.region) S.region = m.region;
      const y = m.years.includes(S.year) ? S.year : nearestYear(m.years, S.year);
      MV.hlId = it.id; MV.layer = 'prov';
      loadYear(y, { fit: true });
    } else if (it.kind === 'ETHNIC') {
      MV.layer = 'eth:' + it.id; MV.hl = null; MV.hlId = null;
      loadYear(m.years.includes(S.year) ? S.year : nearestYear(m.years, S.year), { fit: true });
    }
  }

  layerSel.onchange = () => { MV.layer = layerSel.value; paintMap(); };
  slider.oninput = () => { yearNum.textContent = slider.value; };
  slider.onchange = () => loadYear(Number(slider.value));
  await loadYear(S.year, { fit: true });
  setTimeout(() => { if (alive) cm.refresh(); }, 50);
}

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
