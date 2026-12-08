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
    mode: f.mode, start: { region: S.region, year: S.year }, history: f.history || undefined,
    rows: f.rows.map((r) => ({
      year: r.year, month: r.month, var: r.var, op: r.op, value: r.value, duration: r.duration, interp: r.interp,
      target: r.target || r.targetName, edge_from: r.edge_from || r.edge_fromName, edge_to: r.edge_to || r.edge_toName,
      src: r.src || undefined,                 // nhãn nguồn đi theo dòng: máy chủ lưu lại và tính lại nhãn "Theo lịch sử"
    })),
  };
}

async function viewForm(main) {
  const bd = await api('/api/bai/' + encodeURIComponent(S.bai));
  if (bd.bai.archived) {
    main.appendChild(h('div', { class: 'page' }, h('div', { class: 'msg info' }, 'Bài này chỉ để xem.')));
    return;
  }
  S.passBlock = !!bd.pass_block;
  // luôn nhập cho một nhánh của Bài đang mở: nơi và năm bắt đầu lấy từ Bài
  if (S.region !== bd.bai.scope[0] || S.year !== bd.bai.start_year) { S.region = bd.bai.scope[0]; S.year = bd.bai.start_year; S.form = null; }
  if (S.fork && S.fork.bai !== S.bai) S.fork = null;
  if (S.cont && S.cont.bai && S.cont.bai !== S.bai) S.cont = null;
  /* Không có nhánh để nhập thêm hoặc rẽ thì rẽ từ nhánh Tái hiện (mặc định tháng 1 năm thứ hai). Luật chặn (chưa pass...) do máy chủ trả lời;
     gate là lý do khiến màn này chưa cho chạy. */
  let gate = null;
  const histId = bd.refs.history_branch;
  const histRun = histId && bd.branches.find((b) => b.id === histId).run;
  if (!S.fork && !S.cont) {
    if (!histId || !histRun) gate = { text: 'Chưa có Tái hiện.', run: !histId };
    else if (bd.history_stale) gate = { text: 'Tái hiện đã chạy bằng mô hình cũ, hãy chạy lại.', run: true, replace: true };
    else {
      try { await openFork(histId, Math.min(12, histRun.stop_step || 0)); } catch (e) { gate = { text: e.message }; }
    }
  }
  const reg = S.snaps.regions.find((r) => r.id === S.region);
  const MAXY = S.catalog.max_year;                       // năm cuối máy chạy tới (SPEC D12), lấy từ máy chủ
  const tooLate = S.year > MAXY || !!gate;
  if (!S.form) S.form = { mode: 'verify', rows: [], runs: 30, untilYear: null };
  const F = S.form;
  if (!S.cont && !S.fork) F.rows.forEach((r) => { delete r.locked; });
  const histKey = `${S.region}@${S.year}`;
  if (S.fork) {                         // "Rẽ nhánh từ đây": các dòng của nhánh cha trước tháng rẽ, khoá lại
    const fk = S.fork.branch + '@' + S.fork.step;
    if (F.forkKey !== fk) {
      F.rows = S.fork.rows.map((r) => ({ ...r, locked: true }));
      F.forkKey = fk; F.history = S.fork.history || null; F.histKey = histKey; F.missing = null; F.branchName = '';
      if (S.fork.mode) F.mode = S.fork.mode;
      if (S.fork.until_year) F.untilYear = S.fork.until_year;
    }
  } else F.forkKey = null;
  if (F.histKey !== histKey) { F.history = null; F.missing = null; F.rows.forEach((r) => { r.src = ''; }); }
  const anchor = S.cont || S.fork;
  if (!F.runs) F.runs = 30;
  if (anchor && anchor.runs) F.runs = anchor.runs;         // con giữ đúng số lần chạy của cha thì mới trùng bit tới tháng rẽ
  if (!F.untilYear || F.untilYear < S.year) F.untilYear = Math.min(S.year + 9, MAXY);
  if (anchor && F.untilYear < anchor.minYear) F.untilYear = Math.min(anchor.minYear, MAXY);   // kết thúc phải sau tháng rẽ / điểm dừng
  if (!F.rows.some((r) => !r.locked)) F.rows.push(newRow(anchor && anchor.minYear, anchor && anchor.minMonth));
  const cont = S.cont, fork = S.fork;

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
  const yearSel = h('select', { 'aria-label': 'Chạy đến năm', onchange: () => { F.untilYear = Number(yearSel.value); save(); if (F.history && !cont && !fork) fillHistory(); } });
  for (let y = anchor ? Math.max(S.year, anchor.minYear) : S.year; y <= MAXY; y++) yearSel.appendChild(h('option', { value: y, selected: y === F.untilYear }, y));
  const runsIn = h('input', { type: 'number', min: 2, max: 200, value: F.runs, style: { width: '90px' }, 'aria-label': 'Số lần chạy', disabled: !!(anchor && anchor.runs),
    onchange: () => { F.runs = Number(runsIn.value) || 30; save(); } });
  yearSel.value = F.untilYear;

  page.appendChild(h('div', { class: 'card' },
    h('div', { class: 'head-row' },
      h('div', {}, h('div', { class: 'muted' }, 'Bắt đầu'), h('h2', {}, `${reg.name}, ${S.year}`)),
      h('div', { class: 'grow' }),
      h('div', { class: 'opts' },
        h('div', { class: 'fld' }, 'Chế độ', modeSeg),
        h('label', { class: 'fld' }, 'Chạy đến năm', yearSel),
        h('label', { class: 'fld' }, 'Số lần chạy', runsIn, anchor && anchor.runs ? h('span', { class: 'muted' }, cont ? 'Giống nhánh này' : 'Giống nhánh cha') : null))),
    modeNote));
  if (S.year > MAXY) page.appendChild(h('div', { class: 'msg error', role: 'alert' }, `Chọn năm bắt đầu từ ${MAXY} trở về trước.`));
  if (gate) {
    page.appendChild(h('div', { class: 'msg info', role: 'alert' }, gate.text, gate.run ? [' ', h('button', { class: 'btn', type: 'button', onclick: async () => {
      try { const r = await api(`/api/bai/${encodeURIComponent(S.bai)}/history`, gate.replace ? { replace: true } : {}); S.jobs.push(r.job); location.hash = bhash('/chay/' + r.job); } catch (e) { toast(e.message); }
    } }, gate.replace ? 'Chạy lại Tái hiện' : 'Chạy Tái hiện')] : null));
  }
  if (devOn() && S.passBlock) page.appendChild(h('div', { class: 'msg warn' }, 'Chế độ phát triển: mô hình chưa pass, kết quả chỉ để xây và thử.'));
  // ---------- nhánh nhận lần nhập này: nhánh mới (mặc định, từ nhánh gốc) hoặc nhập thêm vào một nhánh có sẵn ----------
  const heads = bd.branches.filter((b) => !b.main && !b.hidden && b.role !== 'history');
  const branchSel = h('select', { 'aria-label': 'Nhánh', onchange: () => pickBranch(branchSel.value) },
    h('option', { value: '' }, 'Nhánh mới'),
    heads.map((b) => h('option', { value: b.id, selected: !!cont && cont.branch === b.id, disabled: !b.can_extend || passBlocks(), title: passBlocks() ? PASS_MSG : (b.extend_blocked || null) },
      b.name + (passBlocks() ? ' · ' + PASS_MSG.replace(/\.$/, '') : b.can_extend || !b.extend_blocked ? '' : ' · ' + b.extend_blocked))));
  const nameIn = h('input', { type: 'text', value: F.branchName || '', maxlength: 80, placeholder: 'Để trống: máy tự đặt', 'aria-label': 'Tên nhánh',
    oninput: () => { F.branchName = nameIn.value; save(); } });
  page.appendChild(h('div', { class: 'card' }, h('div', { class: 'head-row' },
    h('label', { class: 'fld' }, 'Nhánh', branchSel), cont ? null : h('label', { class: 'fld' }, 'Tên nhánh', nameIn), forkYear())));
  async function pickBranch(id) {
    if (!id) { S.cont = null; F.rows.forEach((r) => delete r.locked); render(); return; }
    try { await continueFrom(id); render(); }
    catch (e) { toast(e.message); branchSel.value = cont ? cont.branch : ''; }
  }
  /* đổi tháng rẽ ở đầu năm khác trên nhánh cha (tháng cụ thể thì chọn trên dòng thời gian) */
  function forkYear() {
    if (!fork || !histRun || fork.branch !== histId) return null;
    const y0 = S.year, y1 = y0 + Math.floor((histRun.stop_step || 0) / 12) - 1;
    const sel = h('select', { 'aria-label': 'Rẽ từ năm', onchange: async () => {
      try { await openFork(histId, (Number(sel.value) - S.year) * 12); render(); } catch (e) { toast(e.message); }
    } });
    for (let y = y0 + 1; y <= y1; y++) sel.appendChild(h('option', { value: y, selected: y === fork.minYear && fork.minMonth === 1 }, `Rẽ từ năm ${y}`));
    return h('label', { class: 'fld' }, 'Rẽ từ', sel);
  }
  const dropNote = (n, label) => (n ? ` Không mang theo ${n} dòng bắt đầu từ ${label} trở đi.` : '');
  if (cont) {
    page.appendChild(h('div', { class: 'msg info' }, `Nhập thêm từ ${cont.label}. Các dòng đã chạy giữ nguyên.` + dropNote(cont.dropped, cont.label)));
  }
  if (fork) {
    page.appendChild(h('div', { class: 'msg info' }, `Rẽ từ nhánh ${fork.name}, ${fork.label}. Các dòng trước đó giữ nguyên.` + dropNote(fork.dropped, fork.label)));
  }

  // ---------- các dòng ----------
  const head = h('div', { class: 'row-h' }, ['Thời điểm *', 'Biến *', 'Nơi *', 'Cách đổi *', 'Giá trị *', 'Kéo dài (tháng)', ''].map((t) => h('div', {}, t)));
  const addBtn = h('button', { class: 'btn', onclick: () => { F.rows.push(newRow(anchor && anchor.minYear, anchor && anchor.minMonth)); drawRows(); } }, 'Thêm dòng');
  const histBtn = h('button', { class: 'btn', type: 'button', onclick: () => fillHistory() }, 'Theo lịch sử');
  const baseBtn = h('button', { class: 'btn', type: 'button', 'aria-expanded': 'false', onclick: () => toggleBase() }, 'Thông số lúc bắt đầu');
  if (tooLate) { histBtn.disabled = true; baseBtn.disabled = true; }
  const histMsg = h('span', { class: 'err' });
  const missBox = h('div', { class: 'miss-box' });
  const baseBox = h('div', { class: 'card base-box', hidden: true });
  page.appendChild(h('div', { class: 'form-tools' }, anchor ? null : histBtn, baseBtn, histMsg));
  page.appendChild(baseBox);
  page.appendChild(h('div', { class: 'card' }, h('div', { class: 'rows' }, head, rowsBox), h('div', { style: { marginTop: '10px' } }, addBtn)));
  page.appendChild(missBox);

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
    const yIn = h('input', { type: 'number', value: row.year, min: S.year, max: MAXY, 'aria-label': 'Năm', disabled: lk, oninput: () => { edited(row, el); row.year = yIn.value; changed(); } });
    const mSel = h('select', { 'aria-label': 'Tháng', disabled: lk, onchange: () => { edited(row, el); row.month = mSel.value; changed(); } },
      MONTHS.map((m, k) => h('option', { value: k ? k : '', selected: String(row.month) === String(k ? k : '') }, m || '—')));
    el.appendChild(h('div', { class: 'cell' }, h('div', { class: 'ym' }, yIn, mSel)));
    // biến
    const vSel = h('select', { 'aria-label': 'Biến', disabled: lk, onchange: () => {
      edited(row, el); row.var = vSel.value; const nv = catVar(row.var);
      if (nv && !nv.ops.includes(row.op)) row.op = nv.ops[0];
      row.target = row.targetName = row.edge_from = row.edge_fromName = row.edge_to = row.edge_toName = '';
      if (nv && nv.fixed_target) { row.target = nv.fixed_target.id; row.targetName = nv.fixed_target.name; }
      drawRows(); changed();
    } }, h('option', { value: '' }, '—'));
    S.catalog.groups.forEach((g) => vSel.appendChild(h('optgroup', { label: g.label }, g.vars.map((x) =>
      h('option', { value: x.id, selected: x.id === row.var }, x.label + (x.supported ? '' : ' · Sắp có'))))));
    el.appendChild(h('div', { class: 'cell' }, vSel, row.src ? h('span', { class: 'src-tag' }, row.src) : null));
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
    const oSel = h('select', { 'aria-label': 'Cách đổi', disabled: lk || !v, onchange: () => { edited(row, el); row.op = oSel.value; drawRows(); changed(); } },
      h('option', { value: '' }, '—'),
      ops.map((o) => h('option', { value: o, selected: o === row.op }, (S.catalog.ops.find((x) => x.id === o) || {}).label || o)));
    el.appendChild(h('div', { class: 'cell' }, oSel));
    // giá trị
    const series = row.op === 'series';
    const vIn = h('input', { type: 'text', value: row.value, disabled: lk, 'aria-label': 'Giá trị', placeholder: series ? '1991: 1,5; 1994: 3' : '', oninput: () => { edited(row, el); row.value = vIn.value; changed(); } });
    const unit = !v || !row.op ? '' : (row.op === 'scale' ? 'lần' : (series ? '' : v.unit));
    const valCell = h('div', { class: 'cell' }, h('div', { class: 'val' }, vIn, unit ? h('span', { class: 'u' }, unit) : null));
    if (series) {
      const ip = h('select', { 'aria-label': 'Cách nối', disabled: lk, onchange: () => { edited(row, el); row.interp = ip.value; changed(); } },
        h('option', { value: 'step', selected: row.interp !== 'linear' }, 'Giữ bậc'), h('option', { value: 'linear', selected: row.interp === 'linear' }, 'Nối thẳng'));
      valCell.appendChild(ip);
      if (v) valCell.appendChild(h('span', { class: 'hint' }, v.unit));
    }
    if (lk && row.after_fork) valCell.appendChild(h('span', { class: 'hint' }, fork ? 'Dòng này tiếp tục theo nhánh cha sau tháng rẽ' : 'Dòng này tiếp tục sau điểm dừng'));
    el.appendChild(valCell);
    // kéo dài
    const dIn = h('input', { type: 'text', value: row.duration, placeholder: 'Không giới hạn', 'aria-label': 'Kéo dài (tháng)', disabled: lk || series, oninput: () => { edited(row, el); row.duration = dIn.value; changed(); } });
    el.appendChild(h('div', { class: 'cell' }, dIn));
    // xoá
    el.appendChild(h('div', { class: 'cell' }, lk ? null : h('button', { class: 'btn icon-btn', 'aria-label': 'Xoá dòng', title: 'Xoá dòng', onclick: () => {
      if (row.src) F.history = null;
      F.rows.splice(i, 1); if (!F.rows.length) F.rows.push(newRow(anchor && anchor.minYear, anchor && anchor.minMonth)); drawRows(); changed();
    } }, '✕')));
    return el;
  }

  function drawRows() {
    clear(rowsBox);
    F.rows.forEach((r, i) => rowsBox.appendChild(rowEl(r, i)));
    drawMissing();
  }

  // ---------- theo lịch sử ----------
  // Sửa một dòng lấy từ số thật thì dòng đó không còn là số thật: bỏ nhãn nguồn và nhãn "Theo lịch sử" của nhánh.
  function edited(row, el) {
    if (!row.src) return;
    row.src = ''; F.history = null;
    const t = el && el.querySelector('.src-tag');
    if (t) t.remove();
  }

  function drawMissing() {
    clear(missBox);
    const used = new Set(F.rows.map((r) => r.var));
    const list = (F.missing || []).filter((m) => !used.has(m.var));
    if (!list.length) return;
    missBox.appendChild(h('div', { class: 'card' }, h('h3', {}, 'Chưa có số thật'),
      h('div', { class: 'miss-list' }, list.map((m) => h('button', { class: 'miss-item', type: 'button', title: m.help || null, onclick: () => addLever(m.var) }, m.label)))));
  }

  function addLever(id) {
    const v = catVar(id);
    const row = newRow(anchor && anchor.minYear, anchor && anchor.minMonth);
    row.var = id;
    if (v) {
      row.op = v.ops[0];
      if (v.fixed_target) { row.target = v.fixed_target.id; row.targetName = v.fixed_target.name; }
      else if (v.scope !== 'edge' && v.kinds.includes('REGION')) { row.target = S.region; row.targetName = reg.name; }
    }
    const blank = F.rows.length === 1 && !F.rows[0].var && !F.rows[0].value;
    if (blank) F.rows.splice(0, 1);
    F.rows.push(row);
    drawRows(); changed();
  }

  async function fillHistory() {
    clear(histMsg);
    histBtn.disabled = true;
    try {
      const r = await api(`/api/history_inputs?region=${encodeURIComponent(S.region)}&year=${S.year}&until=${F.untilYear}`);
      // thay đúng các dòng lấy từ số thật (có src); dòng người dùng tự thêm giữ nguyên
      const keep = F.rows.filter((x) => x.locked || (x.var && !x.src));
      F.rows = [...r.operations.map((o) => ({ ...o })), ...keep];
      F.missing = r.missing; F.histKey = histKey;
      F.history = r.operations.length ? { until: r.until } : null;
      if (!F.rows.length) F.rows.push(newRow(anchor && anchor.minYear, anchor && anchor.minMonth));
      drawRows(); changed();
    } catch (e) { histMsg.textContent = e.message; }
    histBtn.disabled = tooLate;
  }

  // ---------- thông số nhánh gốc ----------
  let baseData = null;
  async function toggleBase() {
    const open = baseBox.hidden;
    baseBox.hidden = !open;
    baseBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (!open) return;
    if (!baseData) {
      clear(baseBox).appendChild(h('div', { class: 'loading' }, 'Đang tải'));
      try { baseData = await api(`/api/base_params?snapshot=${encodeURIComponent(S.region + '@' + S.year)}`); }
      catch (e) { clear(baseBox).appendChild(h('div', { class: 'err' }, e.message)); return; }
    }
    clear(baseBox);
    baseBox.appendChild(h('div', { class: 'head-row' }, h('h3', {}, 'Thông số lúc bắt đầu'), h('div', { class: 'grow' }),
      h('button', { class: 'btn ghost', type: 'button', onclick: () => toggleBase() }, 'Đóng')));
    baseBox.appendChild(h('table', { class: 'bp' },
      h('thead', {}, h('tr', {}, ['Tên', 'Lúc bắt đầu', 'Đơn vị', 'Khi không nhập'].map((t, i) => h('th', { class: i === 1 ? 'num' : '' }, t)))),
      h('tbody', {}, baseData.items.map((it) => h('tr', {}, h('td', {}, it.label), h('td', { class: 'num' }, it.value_text), h('td', { class: 'muted' }, it.unit), h('td', {}, it.how))))));
  }

  // ---------- kết quả kiểm tra ----------
  page.append(errBox, warnBox);
  const yamlDet = h('details', { class: 'fold' }, h('summary', {}, 'Xem dạng văn bản'), yamlPre);
  page.appendChild(h('div', { class: 'card' }, yamlDet));
  const runBtn = h('button', { class: 'btn primary', onclick: () => start() }, cont ? 'Chạy tiếp' : 'Chạy');
  if (tooLate) runBtn.disabled = true;
  const runMsg = h('span', {});
  page.appendChild(h('div', { class: 'actions' }, runBtn, runMsg));

  function save() { saveState(); }
  const validate = debounce(async () => {
    try {
      last = await api('/api/validate', { form: apiForm(), from_run: cont ? cont.run : null, fork_run: fork ? fork.run : null, fork_step: fork ? fork.step : null });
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
      const v = await api('/api/validate', { form: apiForm(), from_run: cont ? cont.run : null, fork_run: fork ? fork.run : null, fork_step: fork ? fork.step : null });
      last = v; drawResult();
      if (!v.ok) { runBtn.disabled = false; return; }
      const filled = F.rows.some((r) => r.var);
      if (!filled) { last.errors = ['Thêm ít nhất một dòng.']; drawResult(); runBtn.disabled = false; return; }
      const body = { form: apiForm(), runs: F.runs, until_year: F.untilYear, from_run: cont ? cont.run : null, bai: S.bai, dev: devOn() };
      if (cont) body.branch = cont.branch;
      else {
        body.branch_name = (F.branchName || '').trim();
        if (fork) { body.fork_run = fork.run; body.fork_step = fork.step; body.from_branch = fork.branch; }
      }
      const r = await api('/api/run', body);
      S.submit = { form: body.form, runs: body.runs, until_year: body.until_year, rows: JSON.parse(JSON.stringify(F.rows)), mode: F.mode };
      S.jobs.push(r.job);
      saveState();
      location.hash = bhash('/chay/' + r.job);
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
