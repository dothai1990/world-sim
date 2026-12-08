/* Màn 3: nhập tác động. Mỗi dòng là một thao tác chung (không có kịch bản sẵn). */
'use strict';

const MONTHS = ['', ...Array.from({ length: 12 }, (_, i) => 'Tháng ' + (i + 1))];

function newRow(minYear, minMonth) {
  return { year: minYear || S.year, month: minMonth ? String(minMonth) : '', var: '', op: '', value: '', duration: '', interp: 'step',
    target: '', targetName: '', edge_from: '', edge_fromName: '', edge_to: '', edge_toName: '' };
}

function catVar(id) {
  for (const g of S.catalog.groups) for (const v of g.vars) if (v.id === id) return v;
  return null;
}

function apiForm() {
  const f = S.form;
  return {
    mode: f.mode, start: { region: S.region, year: S.year },
    rows: f.rows.map((r) => ({
      year: r.year, month: r.month, var: r.var, op: r.op, value: r.value, duration: r.duration, interp: r.interp,
      target: r.target || r.targetName, edge_from: r.edge_from || r.edge_fromName, edge_to: r.edge_to || r.edge_toName,
    })),
  };
}

async function viewForm(main) {
  const reg = S.snaps.regions.find((r) => r.id === S.region);
  const maxYear = Math.max(...reg.years) + 0;
  if (!S.form) S.form = { mode: 'verify', rows: [], runs: 30, untilYear: null };
  const F = S.form;
  if (!S.cont) F.rows.forEach((r) => { delete r.locked; });
  if (!F.runs) F.runs = 30;
  if (!F.untilYear || F.untilYear < S.year) F.untilYear = Math.min(S.year + 9, 2005);
  if (!F.rows.length) F.rows.push(newRow(S.cont && S.cont.minYear, S.cont && S.cont.minMonth));
  const cont = S.cont;

  const page = h('div', { class: 'page' });
  main.appendChild(page);
  const rowsBox = h('div', { class: 'rows' });
  const errBox = h('div', {});
  const warnBox = h('div', {});
  const yamlPre = h('pre', { class: 'yaml' }, '');
  let showErrors = false;
  let last = null;

  // ---------- đầu trang ----------
  const modeSeg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Chế độ' });
  const modeNote = h('span', { class: 'muted' });
  const drawMode = () => {
    clear(modeSeg);
    [['verify', 'Kiểm chứng'], ['explore', 'Khám phá']].forEach(([k, t]) => modeSeg.appendChild(
      h('button', { type: 'button', 'aria-pressed': F.mode === k ? 'true' : 'false', onclick: () => { F.mode = k; drawMode(); changed(); } }, t)));
    modeNote.textContent = F.mode === 'explore' && !S.catalog.explore_supported ? 'Khám phá: sắp có, hiện chạy như Kiểm chứng.' : '';
  };
  const yearSel = h('select', { 'aria-label': 'Chạy đến năm', onchange: () => { F.untilYear = Number(yearSel.value); save(); } });
  for (let y = S.year; y <= 2005; y++) yearSel.appendChild(h('option', { value: y, selected: y === F.untilYear }, y));
  const runsIn = h('input', { type: 'number', min: 2, max: 200, value: F.runs, style: { width: '90px' }, 'aria-label': 'Số lần chạy',
    onchange: () => { F.runs = Number(runsIn.value) || 30; save(); } });
  if (cont) { yearSel.value = F.untilYear; }

  page.appendChild(h('div', { class: 'card' },
    h('div', { class: 'head-row' },
      h('div', {}, h('div', { class: 'muted' }, 'Bắt đầu'), h('h2', {}, `${reg.name}, ${S.year}`)),
      h('a', { class: 'btn ghost', href: '#/ban-do' }, 'Đổi'),
      h('div', { class: 'grow' }),
      h('div', { class: 'opts' },
        h('div', { class: 'fld' }, 'Chế độ', modeSeg),
        h('label', { class: 'fld' }, 'Chạy đến năm', yearSel),
        h('label', { class: 'fld' }, 'Số lần chạy', runsIn))),
    modeNote));
  if (cont) {
    page.appendChild(h('div', { class: 'msg info' }, `Nhập thêm từ ${cont.label}. Các dòng đã chạy giữ nguyên.`,
      ' ', h('button', { class: 'btn ghost', onclick: () => { S.cont = null; F.rows.forEach((r) => delete r.locked); render(); } }, 'Bỏ nhập thêm')));
  }

  // ---------- các dòng ----------
  const head = h('div', { class: 'row-h' }, ['Thời điểm *', 'Biến *', 'Nơi *', 'Cách đổi *', 'Giá trị *', 'Kéo dài (tháng)', ''].map((t) => h('div', {}, t)));
  const addBtn = h('button', { class: 'btn', onclick: () => { F.rows.push(newRow(cont && cont.minYear, cont && cont.minMonth)); drawRows(); } }, 'Thêm dòng');
  page.appendChild(h('div', { class: 'card' }, h('div', { class: 'rows' }, head, rowsBox), h('div', { style: { marginTop: '10px' } }, addBtn)));

  const placeFetch = (kinds) => async (q) => {
    const r = await api(`/api/search?q=${encodeURIComponent(q)}&kinds=${kinds.join(',')}&year=${S.year}&limit=10`);
    return r.items.map((it) => ({ ...it, note: it.kind_label }));
  };

  function placeInput(row, key, nameKey, kinds, ph, locked) {
    const wrapEl = h('div', { class: 'cell' });
    const inp = h('input', { type: 'text', value: row[nameKey] || '', placeholder: ph, 'aria-label': ph, autocomplete: 'off', disabled: locked });
    wrapEl.appendChild(inp);
    if (!locked) {
      inp.addEventListener('input', () => { row[nameKey] = inp.value; row[key] = ''; changed(); });
      attachSuggest(inp, placeFetch(kinds), (it) => { inp.value = it.name; row[nameKey] = it.name; row[key] = it.id; changed(); });
    }
    return wrapEl;
  }

  function rowEl(row, i) {
    const lk = !!row.locked;
    const v = catVar(row.var);
    const el = h('div', { class: 'frow' + (lk ? ' locked' : ''), 'data-i': i });
    // thời điểm
    const yIn = h('input', { type: 'number', value: row.year, min: S.year, max: 2005, 'aria-label': 'Năm', disabled: lk, oninput: () => { row.year = yIn.value; changed(); } });
    const mSel = h('select', { 'aria-label': 'Tháng', disabled: lk, onchange: () => { row.month = mSel.value; changed(); } },
      MONTHS.map((m, k) => h('option', { value: k ? k : '', selected: String(row.month) === String(k ? k : '') }, m || '—')));
    el.appendChild(h('div', { class: 'cell' }, h('div', { class: 'ym' }, yIn, mSel)));
    // biến
    const vSel = h('select', { 'aria-label': 'Biến', disabled: lk, onchange: () => {
      row.var = vSel.value; const nv = catVar(row.var);
      if (nv && !nv.ops.includes(row.op)) row.op = nv.ops[0];
      row.target = row.targetName = row.edge_from = row.edge_fromName = row.edge_to = row.edge_toName = '';
      if (nv && nv.fixed_target) { row.target = nv.fixed_target.id; row.targetName = nv.fixed_target.name; }
      drawRows(); changed();
    } }, h('option', { value: '' }, '—'));
    S.catalog.groups.forEach((g) => vSel.appendChild(h('optgroup', { label: g.label }, g.vars.map((x) =>
      h('option', { value: x.id, selected: x.id === row.var }, x.label + (x.supported ? '' : ' · Sắp có'))))));
    el.appendChild(h('div', { class: 'cell' }, vSel));
    // nơi
    if (!v) el.appendChild(h('div', { class: 'cell' }, h('input', { type: 'text', disabled: true, placeholder: 'Nơi', 'aria-label': 'Nơi' })));
    else if (v.scope === 'edge') {
      el.appendChild(h('div', { class: 'cell' }, h('div', { class: 'pair' },
        placeInput(row, 'edge_from', 'edge_fromName', v.kinds, 'Từ', lk), placeInput(row, 'edge_to', 'edge_toName', v.kinds, 'Đến', lk))));
    } else if (v.fixed_target) {
      el.appendChild(h('div', { class: 'cell' }, h('input', { type: 'text', value: v.fixed_target.name, disabled: true, 'aria-label': 'Nơi' })));
    } else el.appendChild(placeInput(row, 'target', 'targetName', v.kinds, 'Nơi', lk));
    // cách đổi
    const ops = v ? v.ops : [];
    const oSel = h('select', { 'aria-label': 'Cách đổi', disabled: lk || !v, onchange: () => { row.op = oSel.value; drawRows(); changed(); } },
      h('option', { value: '' }, '—'),
      ops.map((o) => h('option', { value: o, selected: o === row.op }, (S.catalog.ops.find((x) => x.id === o) || {}).label || o)));
    el.appendChild(h('div', { class: 'cell' }, oSel));
    // giá trị
    const series = row.op === 'series';
    const vIn = h('input', { type: 'text', value: row.value, disabled: lk, 'aria-label': 'Giá trị', placeholder: series ? '1991: 1,5; 1994: 3' : '', oninput: () => { row.value = vIn.value; changed(); } });
    const unit = !v || !row.op ? '' : (row.op === 'scale' ? 'lần' : (series ? '' : v.unit));
    const valCell = h('div', { class: 'cell' }, h('div', { class: 'val' }, vIn, unit ? h('span', { class: 'u' }, unit) : null));
    if (series) {
      const ip = h('select', { 'aria-label': 'Cách nối', disabled: lk, onchange: () => { row.interp = ip.value; changed(); } },
        h('option', { value: 'step', selected: row.interp !== 'linear' }, 'Giữ bậc'), h('option', { value: 'linear', selected: row.interp === 'linear' }, 'Nối thẳng'));
      valCell.appendChild(ip);
      if (v) valCell.appendChild(h('span', { class: 'hint' }, v.unit));
    }
    el.appendChild(valCell);
    // kéo dài
    const dIn = h('input', { type: 'text', value: row.duration, placeholder: 'Không giới hạn', 'aria-label': 'Kéo dài (tháng)', disabled: lk || series, oninput: () => { row.duration = dIn.value; changed(); } });
    el.appendChild(h('div', { class: 'cell' }, dIn));
    // xoá
    el.appendChild(h('div', { class: 'cell' }, lk ? null : h('button', { class: 'btn icon-btn', 'aria-label': 'Xoá dòng', title: 'Xoá dòng', onclick: () => {
      F.rows.splice(i, 1); if (!F.rows.length) F.rows.push(newRow(cont && cont.minYear, cont && cont.minMonth)); drawRows(); changed();
    } }, '✕')));
    return el;
  }

  function drawRows() {
    clear(rowsBox);
    F.rows.forEach((r, i) => rowsBox.appendChild(rowEl(r, i)));
  }

  // ---------- kết quả kiểm tra ----------
  page.append(errBox, warnBox);
  const yamlDet = h('details', { class: 'fold' }, h('summary', {}, 'Xem dạng văn bản'), yamlPre);
  page.appendChild(h('div', { class: 'card' }, yamlDet));
  const runBtn = h('button', { class: 'btn primary', onclick: () => start() }, cont ? 'Chạy tiếp' : 'Chạy');
  const runMsg = h('span', {});
  page.appendChild(h('div', { class: 'actions' }, runBtn, runMsg));

  function save() { saveState(); }
  const validate = debounce(async () => {
    try {
      last = await api('/api/validate', { form: apiForm(), from_run: cont ? cont.run : null });
    } catch (e) { last = { ok: false, errors: [e.message], warnings: [], yaml: '' }; }
    drawResult();
  }, 350);
  function changed() { save(); validate(); }

  function drawResult() {
    if (!last) return;
    yamlPre.textContent = last.yaml || '';
    clear(errBox);
    if (showErrors && last.errors && last.errors.length) {
      errBox.appendChild(h('div', { class: 'msg error', role: 'alert' }, h('ul', {}, last.errors.map((e) => h('li', {}, e)))));
    }
    clear(warnBox);
    if (last.warnings && last.warnings.length) {
      warnBox.appendChild(h('details', { class: 'fold card' }, h('summary', {}, `Cần biết (${last.warnings.length})`),
        h('ul', {}, last.warnings.map((w) => h('li', {}, w)))));
    }
  }

  async function start() {
    showErrors = true;
    runBtn.disabled = true;
    clear(runMsg);
    try {
      const v = await api('/api/validate', { form: apiForm(), from_run: cont ? cont.run : null });
      last = v; drawResult();
      if (!v.ok) { runBtn.disabled = false; return; }
      const filled = F.rows.some((r) => r.var);
      if (!filled) { last.errors = ['Thêm ít nhất một dòng.']; drawResult(); runBtn.disabled = false; return; }
      const body = { form: apiForm(), runs: F.runs, until_year: F.untilYear, from_run: cont ? cont.run : null };
      const r = await api('/api/run', body);
      S.submit = { form: body.form, runs: body.runs, until_year: body.until_year, rows: JSON.parse(JSON.stringify(F.rows)), mode: F.mode };
      S.jobs.push(r.job);
      saveState();
      location.hash = '#/chay/' + r.job;
    } catch (e) {
      last = { ...(last || {}), ok: false, errors: [e.message] };
      drawResult();
      runBtn.disabled = false;
    }
  }

  drawMode();
  drawRows();
  validate();
}
