/* Màn 5: kết quả (D16) theo thứ tự: thẻ tác động, biểu đồ theo thời gian, bản đồ chênh, chuỗi lan truyền, theo dân tộc, rủi ro bất ổn. */
'use strict';

function stopText(r) {
  if (r.stop_reason === 'until') return 'Chạy hết';
  return 'Dừng ở ' + r.stop_label;
}

function secTitle(text, sub) {
  return h('div', {}, h('h2', {}, text, devMark()), sub ? h('div', { class: 'muted' }, sub) : null);
}

/* Bảng điểm "So với thực tế" của một lần chạy (score.json qua /api/score) vào một khung */
function renderScore(body, runId) {
  clear(body).appendChild(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), ' Đang tải'));
  return api('/api/score?run=' + encodeURIComponent(runId)).then((s) => {
    clear(body);
    s.sections.forEach((sec) => {
      const box = h('section', { class: 'sec score-sec' }, h('h2', {}, sec.title, devMark()));
      sec.tables.forEach((t) => {
        if (t.caption) box.appendChild(h('h3', {}, t.caption));
        box.appendChild(h('div', { class: 'tbl-wrap card' }, h('table', { class: 'tbl' },
          h('thead', {}, h('tr', {}, t.head.map((x) => h('th', {}, x)))),
          h('tbody', {}, t.rows.map((r) => h('tr', {}, r.map((x, k) => h('td', { class: k > 1 ? 'num' : '' }, x))))))));
      });
      if (!sec.tables.length) box.appendChild(h('div', { class: 'muted' }, s.events || '—'));
      body.appendChild(box);
    });
    if (!s.sections.length) body.appendChild(h('div', { class: 'muted' }, '—'));
  }).catch((e) => { clear(body).appendChild(h('div', { class: 'msg error' }, e.message)); });
}

/* Số thật của một chỉ số thành [{step, value}] (bước = cuối năm, như bộ chấm); năm đang niêm phong không có số nên bị bỏ */
function realPoints(md, v, startYear) {
  const t = md && md.targets.find((x) => x.var === v);
  return t && t.has_data ? t.points.filter((p) => !p.holdout && p.value !== null).map((p) => ({ step: (p.year - startYear + 1) * 12, value: p.value })) : [];
}

/* Kết quả của nhánh Tái hiện: so với số thật (D18b). Không có lần chạy để so nên không đi qua /api/compare. */
async function viewVsReal(page, bd, md, branchId) {
  const brn = bd && bd.branches.find((b) => b.head === branchId);
  const run = brn && brn.run;
  const startYear = run ? run.year : (bd ? bd.bai.start_year : 0);
  page.appendChild(h('div', { class: 'head-row' }, h('div', {}, h('h1', { style: { fontSize: '20px' } }, 'Kết quả'),
    h('div', {}, h('strong', {}, 'Nhánh: '), brn ? brn.name : HISTORY_NAME), h('div', { class: 'muted' }, 'So với: ' + MAIN_NAME))));
  if (devOn() && S.passBlock) page.appendChild(h('div', { class: 'msg warn' }, 'Mô hình chưa pass. Số của mô hình chỉ để xây và thử.'));
  const grid = h('div', { class: 'charts' });
  const secs = h('section', { class: 'sec' }, secTitle('Theo thời gian', 'Mô hình so với số thật'),
    h('div', { class: 'lgd' }, h('span', {}, h('i', { style: { background: COL.blue } }), HISTORY_NAME), h('span', {}, h('i', { style: { background: COL.baseGrey } }), 'Số thật')), grid);
  page.appendChild(secs);
  const scoreBox = h('div', {});
  page.appendChild(scoreBox);
  const todo = [];
  (md ? md.targets : []).filter((t) => t.has_data).forEach((t) => {
    const host = h('div', { class: 'host' });
    grid.appendChild(h('div', { class: 'chartcard' }, h('h3', {}, t.label + (t.unit && !/^0[–-]1/.test(t.unit) ? ` (${t.unit})` : ''), devMark()), host));
    todo.push([t, host]);
  });
  if (!todo.length) grid.appendChild(h('div', { class: 'muted' }, '—'));
  for (const [t, host] of todo) {
    try {
      const d = await api(`/api/series?run=${encodeURIComponent(branchId)}&var=${encodeURIComponent(t.var)}&level=region`);
      const real = realPoints(md, t.var, startYear).filter((r) => d.steps.includes(r.step));
      if (!real.length) { host.appendChild(h('div', { class: 'muted' }, '—')); continue; }
      const at = (arr, st) => arr[d.steps.indexOf(st)];
      const steps = real.map((r) => r.step);
      const frac = /^0[–-]1/.test(t.unit || '');
      const col = (arr) => steps.map((st) => at(arr, st));
      const flat = steps.map((st) => real.find((r) => r.step === st).value);
      requestAnimationFrame(() => timelineChart(host, { steps, base: { p10: flat, p50: flat, p90: flat }, branch: { p10: col(d.p10), p50: col(d.p50), p90: col(d.p90) },
        startYear, ind: { kind: frac ? 'fraction' : 'count', internal: false }, label: t.label, baseName: 'Số thật', branchName: HISTORY_NAME, height: 210,
        mark: devOn() && S.passBlock ? 'mô hình chưa pass' : '' }));
    } catch (e) { host.appendChild(h('div', { class: 'muted' }, e.message)); }
  }
  scoreBox.appendChild(h('h2', {}, 'So với thực tế'));
  const inner = h('div', {});
  scoreBox.appendChild(inner);
  renderScore(inner, branchId);
}

function nodeLabel(n) {
  if (/^[a-z_]+\.[a-z_]+$/.test(n.label || '')) { const v = catVar(n.var); if (v) return v.label; }
  return n.label;
}

function chip(text, yes) { return h('span', { class: 'chip' + (yes ? ' yes' : '') }, text); }

async function viewResults(main, baseId, branchId) {
  if (!baseId || !branchId) {
    if (S.last && S.last.bai === S.bai && S.last.base) { location.hash = bhash(`/ket-qua/${S.last.base}/${S.last.branch}`); return; }
    location.hash = bhash('/nhanh'); return;
  }
  S.last = { bai: S.bai, base: baseId, branch: branchId }; saveState(); drawNav('ket-qua');
  const page = h('div', { class: 'page' });
  main.appendChild(page);
  page.appendChild(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), ' Đang tải'));
  const vsReal = baseId === 'main';                                        // nhánh Tái hiện so với số thật
  const [c, bd, md] = await Promise.all([vsReal ? Promise.resolve(null) : api(`/api/compare?base=${encodeURIComponent(baseId)}&branch=${encodeURIComponent(branchId)}`),
    api('/api/bai/' + encodeURIComponent(S.bai)).catch(() => null), api('/api/bai/' + encodeURIComponent(S.bai) + '/main').catch(() => null)]);
  if (bd) S.passBlock = !!bd.pass_block;
  clear(page);
  if (vsReal) { await viewVsReal(page, bd, md, branchId); return; }
  const brn = bd && bd.branches.find((b) => b.head === branchId);          // tên nhánh trong Bài đang mở
  const bsn = bd && bd.branches.find((b) => b.head === baseId);
  const BL = bsn ? bsn.name : 'Mốc so';

  const U = c.ui;
  const units = c.unrest.units;
  const scopes = [{ id: 'region', label: 'Cả vùng' }, ...units.map((u) => ({ id: u, label: c.province_names[u] || u }))];
  let scope = 'region';
  let tab = 'impact';

  const info = h('div', {},
    h('div', { class: 'muted' }, [`${U.branch.place} · bắt đầu ${U.start_year}`, `${U.branch.runs} lần chạy`, `so tới cuối năm ${c.last_year}`,
      U.branch.stop_reason !== 'until' ? 'Nhánh ' + stopText(U.branch).toLowerCase() : null].filter(Boolean).join(' · ')),
    h('div', {}, h('strong', {}, 'Nhánh: '), brn ? brn.name : U.branch.desc),
    h('div', { class: 'muted' }, 'So với: ' + BL));
  const tabs = h('div', { class: 'seg', role: 'group', 'aria-label': 'Phần' });
  const body = h('div', { style: { display: 'flex', flexDirection: 'column', gap: '22px' } });
  const drawTabs = () => {
    clear(tabs);
    [['impact', 'Tác động'], ['score', 'So với thực tế']].forEach(([k, t]) => tabs.appendChild(
      h('button', { type: 'button', 'aria-pressed': tab === k ? 'true' : 'false', onclick: () => { tab = k; drawTabs(); drawBody(); } }, t)));
  };
  page.appendChild(h('div', { class: 'head-row' }, h('div', {}, h('h1', { style: { fontSize: '20px' } }, 'Kết quả'), info), h('div', { class: 'grow' }), tabs));
  if (devOn() && S.passBlock) page.appendChild(h('div', { class: 'msg warn' }, 'Mô hình chưa pass. Mọi số trên trang này chỉ để xây và thử.'));
  if (U.unused && U.unused.length) page.appendChild(h('div', { class: 'msg warn' }, 'Máy chưa tính được: ' + U.unused.join(', ') + '.'));
  page.appendChild(body);

  // dữ liệu dùng chung
  const indMap = {};
  c.indicators.forEach((i) => { indMap[i.var] = i; });
  const marks = (c.ui.marks || []).filter((m) => m.used);
  let mapSec = null;

  function scopeData(ind) { return scope === 'region' ? ind.region : ind.provinces[scope]; }
  function lbl(ind) { return scope === 'region' ? ind.label : ind.label_province; }

  const secs = {};
  function secImpact() {
    const last = c.last_year;
    const grid = h('div', { class: 'cards' });
    c.indicators.forEach((ind) => {
      const d = scopeData(ind);
      if (!d) return;
      const L = d.last, f = { kind: ind.kind, internal: ind.internal };
      const weak = !(L.consistent && L.significant);
      grid.appendChild(h('div', { class: 'icard' + (weak ? ' weak' : '') },
        h('div', { class: 't' }, h('b', {}, lbl(ind)), ind.internal ? h('span', { class: 'tag internal' }, 'Nội bộ') : null, devMark()),
        h('div', { class: 'delta' }, fdelta(L.d_p50, f), ind.kind === 'count' ? h('small', {}, ind.unit) : null),
        h('div', { class: 'row' }, h('span', {}, `${BL} ${fval(L.base_p50, f)}`), h('span', {}, `Nhánh ${fval(L.branch_p50, f)}`)),
        h('div', { class: 'row' }, h('span', {}, 'Khoảng 10–90%'), h('span', {}, `${fdelta(L.d_p10, f)} đến ${fdelta(L.d_p90, f)}`)),
        h('div', { class: 'chips' }, chip(`Cùng chiều ${L.same}/${L.n}`, L.consistent), chip(L.significant ? 'Đáng kể' : 'Không đáng kể', L.significant))));
    });
    return h('section', { class: 'sec', id: 'sec-tacdong' }, secTitle('Tác động', `Cuối năm ${last}, nhánh so với ${BL}`), grid);
  }

  function yearTable(ind) {
    const d = scopeData(ind);
    const f = { kind: ind.kind, internal: ind.internal };
    return h('details', { class: 'fold' }, h('summary', {}, 'Bảng theo năm'),
      h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
        h('thead', {}, h('tr', {}, ['Năm', BL, 'Nhánh', 'Chênh lệch', 'Cùng chiều', 'Đáng kể'].map((t) => h('th', {}, t)))),
        h('tbody', {}, d.years.map((y) => h('tr', {},
          h('td', {}, String(c.start_year + y.year_index - 1)),
          h('td', { class: 'num' }, fval(y.base_p50, f)), h('td', { class: 'num' }, fval(y.branch_p50, f)),
          h('td', { class: 'num' }, fdelta(y.d_p50, f)), h('td', { class: 'num' }, `${y.same}/${y.n}`), h('td', {}, y.significant ? 'Có' : '—')))))));
  }

  function secTimeline() {
    const grid = h('div', { class: 'charts' });
    const legend = h('div', { class: 'lgd' },
      h('span', {}, h('i', { style: { background: COL.blue } }), 'Nhánh'), h('span', {}, h('i', { style: { background: COL.baseGrey } }), BL),
      h('span', {}, h('i', { style: { background: COL.ink } }), 'Số thật'),
      h('span', {}, h('i', { class: 'band', style: { background: COL.ink2 } }), 'Dải 10–90%'),
      marks.length ? h('span', {}, '▾ Lúc nhập: ' + marks.map((m) => `${m.var_label}, ${monthShort(m.step, c.start_year)}`).join(' · ')) : null);
    const hosts = [];
    c.timeline.forEach((tl) => {
      const ind = indMap[tl.var];
      const data = scope === 'region' ? tl.region : tl.provinces[scope];
      if (!data || !ind) return;
      const host = h('div', { class: 'host' });
      grid.appendChild(h('div', { class: 'chartcard' }, h('h3', {}, lbl(ind) + (ind.kind === 'count' && ind.unit ? ` (${ind.unit})` : ''), devMark(),
        c.widened_bands === false ? [' ', h('span', { class: 'tag raw', title: 'Khoảng này thường hẹp hơn thực tế' }, 'dải chưa hiệu chỉnh')] : null), host, yearTable(ind)));
      hosts.push([host, tl, data, ind]);
    });
    const sec = h('section', { class: 'sec', id: 'sec-thoigian' }, secTitle('Theo thời gian'), legend, grid);
    requestAnimationFrame(() => hosts.forEach(([host, tl, data, ind]) => timelineChart(host, {
      steps: tl.steps, base: data.base, branch: data.branch, startYear: c.start_year, ind, label: lbl(ind), baseName: BL, branchName: 'Nhánh',
      real: scope === 'region' ? realPoints(md, tl.var, c.start_year) : [], mark: devOn() && S.passBlock ? 'mô hình chưa pass' : '',
      marks: marks.map((m) => ({ step: m.step, label: `${m.var_label}: ${m.op} (${monthLabel(m.step, c.start_year)})` })), maxStep: c.common_step, height: 210,
    })));
    return sec;
  }

  function secMap() {
    const box = h('div', { class: 'mapbox' }, h('div', { id: 'diffmap' }));
    const tilesChk = h('input', { type: 'checkbox' });
    const varSel = h('select', { 'aria-label': 'Biến' });
    const slider = h('input', { type: 'range', min: 0, max: 0, step: 1, value: 0, 'aria-label': 'Năm', style: { width: '220px' } });
    const yr = h('b', {});
    const tools = h('div', { class: 'maptools inrow' },
      h('label', { class: 'fld' }, 'Biến', varSel), h('label', { class: 'fld' }, 'Năm', h('div', { class: 'head-row' }, slider, yr)),
      h('label', { class: 'chk', style: { display: 'flex', gap: '6px', alignItems: 'center' } }, tilesChk, 'Nền bản đồ'));
    const sec = h('section', { class: 'sec', id: 'sec-bando' }, secTitle('Bản đồ chênh lệch', 'Mỗi ô tô theo chênh lệch trung vị giữa nhánh và gốc'), tools, box);
    let cm = null, data = null;
    const legendHost = h('div', {});
    box.appendChild(legendHost);
    function paint() {
      const st = String(data.steps[Number(slider.value)]);
      yr.textContent = 'Cuối năm ' + (c.start_year + Number(st) / 12 - 1);
      const d = data.diff[st], s = data.same[st];
      const am = data.absmax;
      const prov = (i) => data.provinces[data.cells.prov[i]].name;
      const f = { kind: /^0[–-]1/.test(data.unit || '') ? 'fraction' : 'count', internal: false };
      const fm = (v) => (f.kind === 'count' ? sgn(v) + fcount(Math.abs(v)) + (data.unit ? ' ' + data.unit : '') : sgn(v) + nf(1, 2).format(Math.abs(v) * 100) + ' điểm %');
      cm.paint((i) => {
        const col = divColor(d[i], am);
        if (col === null) return { fill: '#dddddd', opacity: 0.3 };
        return { fill: col, opacity: s[i] !== null && s[i] < 0.8 ? 0.4 : 0.92 };
      });
      cm.setTip((i) => {
        const el = document.createElement('div');
        const a = document.createElement('strong'); a.textContent = prov(i);
        const b = document.createElement('div'); b.textContent = d[i] === null ? '—' : 'Chênh lệch ' + fm(d[i]);
        const cc = document.createElement('div'); cc.textContent = s[i] === null ? '' : `Cùng chiều ${Math.round(s[i] * 100)}%`;
        el.append(a, b, cc); return el;
      });
      clear(legendHost).appendChild(h('div', { class: 'legend' },
        h('div', { class: 'lg-title' }, data.label),
        h('div', { class: 'lg-bar' }, divLegendColors().map((cc) => h('span', { style: { background: cc } }))),
        h('div', { class: 'lg-ends' }, h('span', {}, fm(-am)), h('span', {}, '0'), h('span', {}, fm(am))),
        h('div', { class: 'lg-row' }, h('span', { class: 'lg-sw', style: { background: COL.blueDeep, opacity: 0.4 } }), 'Nhạt: chưa đồng nhất')));
    }
    async function load(v) {
      data = await api(`/api/map?base=${encodeURIComponent(baseId)}&branch=${encodeURIComponent(branchId)}` + (v ? '&var=' + encodeURIComponent(v) : ''));
      clear(varSel);
      data.vars.forEach((x) => varSel.appendChild(h('option', { value: x.var, selected: x.var === data.var }, x.label)));
      const keep = Number(slider.value);
      slider.max = data.steps.length - 1;
      slider.value = Math.min(keep, data.steps.length - 1) || data.steps.length - 1;
      if (!cm) {
        cm = new CellMap(box.querySelector('#diffmap'), { tiles: false });
        tilesChk.onchange = () => cm.setTiles(tilesChk.checked);
        const prevClean = S.cleanup;
        S.cleanup = () => { if (prevClean) prevClean(); try { cm.map.remove(); } catch (e) { /* bỏ qua */ } };
        cm.setCells(data.cells, data.provinces);
        cm.fit();
      }
      paint();
    }
    sec.refresh = () => { if (cm && cm.map._loaded) { cm.refresh(); } };
    sec.loadMap = async () => {
      try { await load(null); } catch (e) { clear(box).appendChild(h('div', { class: 'loading err' }, e.message)); }
    };
    varSel.onchange = async () => { try { await load(varSel.value); } catch (e) { toast(e.message); } };
    slider.oninput = () => paint();
    return sec;
  }

  function secChain() {
    const ch = scope === 'region' ? c.chain : c.chain_provinces[scope];
    const sec = h('section', { class: 'sec', id: 'sec-lantruyen' }, secTitle('Chuỗi lan truyền', 'Các biến lệch rõ theo thứ tự tháng, nối theo quan hệ trong mô hình'));
    const order = ch ? ch.order : [];
    if (!order.length) { sec.appendChild(h('div', { class: 'muted' }, '—')); return sec; }
    const byVar = {};
    order.forEach((n) => { byVar[n.var] = n; });
    const kids = {};
    const loose = [];
    order.forEach((n) => {
      if (n.parent && byVar[n.parent]) (kids[n.parent] = kids[n.parent] || []).push(n);
      else if (!n.root) loose.push(n);
    });
    const node = (n) => {
      const par = n.parent && byVar[n.parent];
      const lag = par && n.step > par.step ? `sau ${n.step - par.step} tháng` : null;
      const li = h('li', {}, h('div', { class: 'node' + (n.root ? ' root' : '') + (n.internal ? ' internal' : '') },
        h('span', { class: 'mo' }, monthShort(n.step, c.start_year)),
        h('span', { class: 'dir', title: n.direction > 0 ? 'Tăng' : 'Giảm' }, n.direction > 0 ? '▲ tăng' : '▼ giảm'),
        h('span', {}, nodeLabel(n)),
        n.root ? h('span', { class: 'tag' }, 'Đầu vào') : null,
        n.internal ? h('span', { class: 'tag internal' }, 'Chỉ số nội bộ') : null,
        lag ? h('span', { class: 'muted' }, lag) : null));
      const ks = kids[n.var];
      if (ks) li.appendChild(h('ul', {}, ks.map(node)));
      return li;
    };
    const roots = order.filter((n) => n.root);
    sec.appendChild(h('ul', { class: 'tree' }, roots.map(node)));
    if (loose.length) sec.appendChild(h('div', {}, h('h3', {}, 'Chưa nối được'), h('ul', { class: 'tree' }, loose.map(node))));
    return sec;
  }

  function secGroups() {
    const sec = h('section', { class: 'sec', id: 'sec-dantoc' }, secTitle('Theo dân tộc', 'Chênh lệch số dân cuối năm ' + c.last_year));
    const rows = [], tbl = [];
    c.groups.items.forEach((it) => {
      const d = scope === 'region' ? it.region : it.provinces[scope];
      if (!d) return;
      const L = d.last;
      const f = { kind: 'count', internal: false };
      rows.push({ label: it.label, d: L.d_p50, lo: L.d_p10, hi: L.d_p90, text: fdelta(L.d_p50, f),
        title: `${it.label}: ${fdelta(L.d_p50, f)} (${fdelta(L.d_p10, f)} đến ${fdelta(L.d_p90, f)}), cùng chiều ${L.same}/${L.n}` });
      tbl.push([it.label, fval(L.base_p50, f), fval(L.branch_p50, f), fdelta(L.d_p50, f), `${L.same}/${L.n}`, L.clear ? 'Có' : '—']);
    });
    if (!rows.length) { sec.appendChild(h('div', { class: 'muted' }, '—')); return sec; }
    const host = h('div', {});
    sec.appendChild(h('div', { class: 'card' }, host));
    sec.appendChild(h('details', { class: 'fold' }, h('summary', {}, 'Bảng số'),
      h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' },
        h('thead', {}, h('tr', {}, ['Nhóm', BL, 'Nhánh', 'Chênh lệch', 'Cùng chiều', 'Rõ ràng'].map((t) => h('th', {}, t)))),
        h('tbody', {}, tbl.map((r) => h('tr', {}, r.map((x, k) => h('td', { class: k ? 'num' : '' }, x)))))))));
    requestAnimationFrame(() => deltaBars(host, rows, { aria: 'Chênh lệch số dân theo dân tộc' }));
    return sec;
  }

  function secUnrest() {
    const u = c.unrest;
    const key = scope === 'region' ? 'REGION' : scope;
    const sec = h('section', { class: 'sec', id: 'sec-batoan' }, secTitle('Rủi ro bất ổn', 'Tỷ lệ lần chạy có ít nhất một vụ bất ổn trong năm'));
    const head = ['Năm', BL, 'Nhánh', 'Thêm', 'Bớt'];
    if (u.has_hazard) head.push('Nguy cơ mỗi tháng, mốc so → nhánh', 'Cùng chiều');
    const n = c.runs;
    const body = u.years.map((y) => {
      const r = [String(c.start_year + y.year_index), pct(y.base[key], 0), pct(y.branch[key], 0), `${y.more[key]}/${n}`, `${y.fewer[key]}/${n}`];
      if (u.has_hazard) { const hz = y.hazard[key]; r.push(hz ? `${pct(hz.base_p50, 2)} → ${pct(hz.branch_p50, 2)}` : '—', hz ? `${hz.same}/${hz.n}` : '—'); }
      return r;
    });
    sec.appendChild(h('div', { class: 'tbl-wrap card' }, h('table', { class: 'tbl' },
      h('thead', {}, h('tr', {}, head.map((t) => h('th', {}, t)))),
      h('tbody', {}, body.map((r) => h('tr', {}, r.map((x, k) => h('td', { class: k ? 'num' : '' }, x))))))));
    return sec;
  }

  function drawScore() { renderScore(body, branchId); }

  function drawImpact() {
    clear(body);
    const switchBar = h('div', { class: 'res-top' },
      h('div', { class: 'seg', role: 'group', 'aria-label': 'Phạm vi' }, scopes.map((s) => h('button', { type: 'button', 'aria-pressed': scope === s.id ? 'true' : 'false',
        onclick: () => { scope = s.id; drawImpact(); } }, s.label))),
      h('div', { class: 'anchors' }, [['sec-tacdong', 'Tác động'], ['sec-thoigian', 'Theo thời gian'], ['sec-bando', 'Bản đồ'], ['sec-lantruyen', 'Lan truyền'], ['sec-dantoc', 'Dân tộc'], ['sec-batoan', 'Bất ổn']]
        .map(([id, t]) => h('a', { href: '#', onclick: (e) => { e.preventDefault(); const el = document.getElementById(id); if (el) el.scrollIntoView({ behavior: 'smooth' }); } }, t))));
    const first = !mapSec;
    if (first) mapSec = secMap();
    body.append(switchBar, secImpact(), secTimeline(), mapSec, secChain(), secGroups(), secUnrest());
    if (first) mapSec.loadMap(); else mapSec.refresh();
  }

  function drawBody() {
    if (tab === 'impact') drawImpact(); else drawScore();
  }
  drawTabs();
  drawBody();
}
