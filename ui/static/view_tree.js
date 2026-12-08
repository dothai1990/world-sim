/* Màn 6: dòng thời gian nhánh. Trục hoành là thời gian thật; "Lịch sử" (số đo được, SPEC D18a) là đường giữa, "Tái hiện" là nhánh sát
   nó, các nhánh khác uốn ra trên và dưới. Các năm còn niêm phong vẽ mờ, ghi "Đang niêm phong", không có số.
   Bấm một điểm hoặc một đường để mở kết quả của nhánh đó. Kéo để trượt, cuộn để phóng to hoặc thu nhỏ. */
'use strict';

function stopReasonText(r) {
  if (r.stop_reason === 'until') return 'Chạy hết';
  if (r.stop_reason === 'branch') return `Dừng ở ${r.stop_label}, điểm rẽ nhánh`;
  if (r.stop_reason === 'spread') return `Dừng ở ${r.stop_label}, kết quả phân tán quá rộng`;
  return `Dừng ở ${r.stop_label}`;
}

const LOCKED_TEXT = 'Đang niêm phong';
const TLN = {
  LANE: 42, PAD_TOP: 46, PAD_BOT: 30, AXIS: 38, EDGE_L: 30, EDGE_R: 210,
  BASE: '#ffb04a', BASE_CORE: '#ffe4ad', INK: '#cfd6e4', DIM: '#8793aa', BG: '#07090f',
  HUES: [195, 268, 152, 322, 218, 92, 356, 175],
  SPEED: 12 / 0.6,          // tháng mỗi giây khi phát: 1 năm trong 0,6 giây
  SLICE_ROWS: 8,            // số dòng tối đa ở thẻ cắt lát (gồm cả nhánh gốc)
  APPLIED_ROWS: 4,          // số thao tác tối đa ở mục "Đang áp dụng"
};

/* Chỉ số hiện ở thẻ: số liệu mức vùng, trung vị của bộ chạy (p50). Chuỗi theo năm, nội suy tuyến tính theo tháng. */
const sgnTxt = (v) => (v > 0 ? '+' : v < 0 ? '−' : '');
const IND = [
  { k: 'pop', var: 'pop.total', label: 'Số dân', head: 'Số dân (người)', unit: ' người',
    fv: (v) => nf(0, 0).format(Math.round(v)),
    fd: (d) => { const r = Math.round(d); return sgnTxt(r) + nf(0, 0).format(Math.abs(r)) + ' người'; } },
  { k: 'forest', var: 'land.forest_frac', label: 'Độ che phủ rừng', head: 'Độ che phủ rừng', unit: '',
    fv: (v) => pct(v, 1),
    fd: (d) => { const x = Math.abs(d) * 100, dg = x >= 1 ? 1 : 2, s = nf(dg, dg).format(x); return (parseFloat(s.replace(',', '.')) ? sgnTxt(d) : '') + s + ' điểm %'; } },
  { k: 'coffee', var: 'land.coffee_ha', label: 'Diện tích cà phê', head: 'Diện tích cà phê (ha)', unit: ' ha',
    fv: (v) => nf(0, 0).format(Math.round(v)),
    fd: (d) => { const r = Math.round(d); return sgnTxt(r) + nf(0, 0).format(Math.abs(r)) + ' ha'; } },
];
const deltaCls = (txt) => (txt[0] === '+' ? 'up' : txt[0] === '−' ? 'dn' : '');
const cap1 = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const clampN = (v, a, b) => Math.min(b, Math.max(a, v));

/* giá trị tại tháng m (tính từ tháng 1 của năm bắt đầu); null nếu chưa có hoặc ngoài khoảng của chuỗi */
function tlInterp(s, m) {
  if (!s || s === 'loading' || s === 'err' || !s.steps.length || m < s.steps[0]) return null;
  const st = s.steps, n = st.length;
  if (m >= st[n - 1]) return m - st[n - 1] <= 12 ? s.p50[n - 1] : null;
  let i = 0;
  while (i < n - 2 && st[i + 1] <= m) i++;
  const f = (m - st[i]) / (st[i + 1] - st[i]);
  return s.p50[i] + (s.p50[i + 1] - s.p50[i]) * f;
}

/* ---------- dữ liệu: nhóm theo điểm bắt đầu, dựng cây cha con, xếp làn ---------- */

/* Thao tác của một lần chạy lấy từ r.ops ([{step, month_label, text}]), tính từ tháng 1 của năm bắt đầu. */
function tlOps(r) {
  return { ops: (r.ops || []).map((o) => ({ step: Math.max(0, o.step), text: o.text })) };
}

function tlBuild(runs) {
  const byId = {};
  runs.forEach((r) => { byId[r.id] = r; });
  const rawParent = (r) => {
    // cha là nhánh mà Bài ghi (r.parent, mã nhánh); "Lịch sử" không tính là cha vì nó là đường chính (tlRows đã bỏ nó)
    const k = r.parent;
    return k && k !== r.id && byId[k] && byId[k].snapshot === r.snapshot ? byId[k] : null;
  };
  const parentOf = (r) => {       // không để vòng lặp
    const p = rawParent(r);
    if (!p) return null;
    const seen = new Set([r.id]);
    for (let q = p; q; q = rawParent(q)) { if (seen.has(q.id)) return null; seen.add(q.id); }
    return p;
  };
  const groups = {};
  runs.forEach((r) => {
    const sid = r.snapshot || '?';
    const g = groups[sid] || (groups[sid] = { sid, region: sid.split('@')[0], year: r.year || +(sid.split('@')[1]) || 0, items: [] });
    g.items.push({ r, kids: [], parent: null, depth: 1 });
  });
  const list = Object.values(groups).sort((a, b) => (a.year - b.year) || (a.region < b.region ? -1 : 1));
  list.forEach((g) => {
    const itemOf = {};
    g.items.forEach((it) => { itemOf[it.r.id] = it; });
    g.items.forEach((it) => {
      const p = parentOf(it.r);
      it.parent = p && itemOf[p.id] ? itemOf[p.id] : null;
      Object.assign(it, tlOps(it.r));
    });
    // độ sâu và thứ tự cha trước con
    const depthOf = (it) => (it.parent ? depthOf(it.parent) + 1 : 1);
    g.items.forEach((it) => { it.depth = depthOf(it); if (it.parent) it.parent.kids.push(it); });
    g.items.forEach((it) => {
      const r = it.r;
      const first = it.ops.length ? Math.min(...it.ops.map((o) => o.step)) : null;
      const st = r.start_step || 0;
      /* Tái hiện chạy liền từ tháng 0; start_step của lần chạy cuối chỉ là chỗ chạy tiếp qua điểm dừng nên không dùng */
      it.fork = r.role === 'history' ? 0 : Math.max(st, r.fork_step !== null && r.fork_step !== undefined ? r.fork_step : (first === null ? st : first));
      it.end = Math.max(r.stop_step || 0, 1);
    });
    const rank = (it) => (it.r.role === 'history' ? 0 : 1);          // nhánh Tái hiện xếp đầu: nó là nhánh sát đường giữa
    g.items.sort((a, b) => a.depth - b.depth || rank(a) - rank(b) || a.fork - b.fork);
    g.items.forEach((it) => {     // nhánh con không rẽ trước nhánh cha và không rẽ sau khi cha đã dừng
      if (it.parent) it.fork = Math.min(Math.max(it.fork, it.parent.fork), Math.max(it.parent.end - 1, it.parent.fork));
      if (it.end <= it.fork) it.end = it.fork + 1;
      it.Tm = Math.min(8, Math.max(2, (it.end - it.fork) * 0.35));
    });
    g.end = Math.max(1, ...g.items.map((i) => i.end));
    g.hist = g.items.find((i) => i.r.role === 'history') || null;
    tlLanes(g);
  });
  return list;
}

function tlLanes(g) {
  const occ = { '-1': [], '1': [] };
  const free = (side, lane, a, b) => {
    const L = occ[side][lane];
    return !L || L.every(([x, y]) => !(a < y && b > x));
  };
  const mark = (side, lane, a, b) => { (occ[side][lane] = occ[side][lane] || []).push([a, b]); };
  let flip = 0;
  g.items.forEach((it) => {          // đã xếp cha trước con
    const a = it.fork - 0.4, b = it.end + 0.6, tr = it.fork + it.Tm + 0.4;
    /* làn gần nhất còn trống cả đoạn dài, và đường uốn tới đó không cắt đường khác; null nếu bị chặn */
    const strict = (side, from) => {
      for (let lane = from + 1; lane < 200; lane++) {
        if (free(side, lane, a, b)) return lane;
        if (!free(side, lane, a, tr)) return null;      // làn này đang bị chiếm lúc uốn: không đi xuyên qua được
      }
      return null;
    };
    const loose = (side, from) => { let lane = from + 1; while (!free(side, lane, a, b)) lane++; return lane; };
    let side, from, lane = null;
    if (it.parent) {
      side = it.parent.side; from = it.parent.lane;
      lane = strict(side, from);
    } else {
      from = 0;
      const pref = flip++ % 2 ? 1 : -1;
      const a1 = strict(pref, 0), a2 = strict(-pref, 0);       // bên nào có làn gần hơn thì lấy, hoà thì theo thứ tự xen kẽ
      if (a1 !== null && (a2 === null || a1 <= a2)) { side = pref; lane = a1; } else if (a2 !== null) { side = -pref; lane = a2; }
      if (lane === null) {                           // đành cắt ngang một đường khác: chọn bên cắt ít hơn
        const l1 = loose(pref, 0), l2 = loose(-pref, 0);
        if (l2 < l1) { side = -pref; lane = l2; } else { side = pref; lane = l1; }
      }
    }
    if (lane === null) lane = loose(side, from);
    for (let k = from + 1; k < lane; k++) mark(side, k, a, tr);
    mark(side, lane, a, b);
    it.side = side; it.lane = lane;
  });
  // màu: mỗi nhánh gốc một sắc, nhánh con cùng sắc nhưng lệch dần
  const rootsSeen = new Map();
  g.items.forEach((it) => {
    let top = it; while (top.parent) top = top.parent;
    if (!rootsSeen.has(top)) rootsSeen.set(top, rootsSeen.size);
    const hue = (TLN.HUES[rootsSeen.get(top) % TLN.HUES.length] + 14 * (it.depth - 1)) % 360;
    it.core = `hsl(${hue} 92% 74%)`; it.glow = `hsl(${hue} 100% 60%)`;
    it.label = lastSeg(it.r.name);
  });
  g.up = Math.max(0, ...g.items.filter((i) => i.side < 0).map((i) => i.lane));
  g.down = Math.max(0, ...g.items.filter((i) => i.side > 0).map((i) => i.lane));
}

/* ---------- màn hình ---------- */

/* Các dòng của cây từ Bài: mỗi nhánh có lần chạy một dòng (khoá là mã nhánh, `rid` là lần chạy ở đầu nhánh); "Lịch sử" không có lần chạy nên
   không nằm ở đây. Nhánh ẩn bị bỏ khi tắt công tắc; con của nhánh ẩn nối lên tổ tiên còn hiện. `base_rid` là lần chạy để so mặc định
   (đầu nhánh Tái hiện; chính nhánh đó thì so với số thật, viết là "main"). */
function tlRows(bd, showHidden) {
  const br = {};
  bd.branches.forEach((b) => { br[b.id] = b; });
  const shown = (b) => b.main || showHidden || !b.hidden;
  const up = (b) => { let p = b.parent && br[b.parent]; while (p && !p.main && !shown(p)) p = p.parent && br[p.parent]; return p && !p.main ? p.id : null; };
  const rows = [];
  bd.branches.forEach((b) => {
    if (b.main || !b.run || !shown(b)) return;
    rows.push(Object.assign({}, b.run, { id: b.id, rid: b.run.id, name: b.name, hidden: !!b.hidden, role: b.role, parent: up(b),
      fork_step: b.fork_step, base_rid: b.role === 'history' ? 'main' : b.compare_base, compare_reason: b.compare_reason || '', can_fork: b.can_fork }));
  });
  return rows;
}

/* Nhóm rỗng cho Bài chưa có nhánh nào chạy xong: vẫn vẽ được đường "Lịch sử" */
function tlEmptyGroup(bai) {
  const region = bai.scope[0];
  return { sid: `${region}@${bai.start_year}`, region, year: bai.start_year, items: [], end: 1, hist: null, up: 0, down: 0 };
}

async function viewTree(main) {
  main.className = 'fill';
  const wrap = h('div', { class: 'tl' });
  main.appendChild(wrap);
  wrap.appendChild(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), ' Đang tải'));
  const [bd, mainD] = await Promise.all([api('/api/bai/' + encodeURIComponent(S.bai)), api('/api/bai/' + encodeURIComponent(S.bai) + '/main').catch(() => null)]);
  S.passBlock = !!bd.pass_block;
  clear(wrap);
  const runs = tlRows(bd, !!S.showHidden);
  const brOf = {};
  bd.branches.forEach((b) => { brOf[b.id] = b; });
  const canEdit = !bd.bai.archived;

  /* thanh công cụ: chọn Bài, hiện nhánh đã ẩn */
  const baiSel = h('select', { 'aria-label': 'Bài', onchange: () => switchBai(baiSel.value) },
    S.baiList.filter((b) => S.showArch || !b.archived || b.id === S.bai).map((b) => h('option', { value: b.id, selected: b.id === S.bai }, b.name)));
  const hidChk = h('input', { type: 'checkbox', checked: !!S.showHidden, onchange: () => { S.showHidden = hidChk.checked; render(); } });
  const tools = h('div', { class: 'tl-tools' }, baiSel, bd.branches.some((b) => b.hidden) ? h('label', { class: 'tl-chk' }, hidChk, 'Hiện nhánh đã ẩn') : null,
    bd.pass_block ? h('span', { class: 'tl-pass' }, devOn() ? 'Mô hình chưa pass · chế độ phát triển' : PASS_MSG) : null);
  wrap.appendChild(tools);

  const groups = tlBuild(runs);
  /* "Lịch sử" của Bài: số đo được theo năm, năm cuối chính là hết phần niêm phong; mỗi chỉ số là một chuỗi (bước = cuối năm, như bộ chấm) */
  const mainGroup = groups.find((g) => mainD && g.region === bd.bai.scope[0] && g.year === bd.bai.start_year)
    || (mainD ? (groups.push(tlEmptyGroup(bd.bai)), groups[groups.length - 1]) : null);
  groups.sort((a, b) => (a.year - b.year) || (a.region < b.region ? -1 : 1));
  if (mainGroup) {
    mainGroup.main = mainD;
    mainGroup.sealStep = (mainD.sealed_from - mainGroup.year) * 12;
    mainGroup.end = Math.max(mainGroup.end, (mainD.last_year - mainGroup.year + 1) * 12);
    mainGroup.mainS = {};
    IND.forEach((ind) => {
      const t = mainD.targets.find((x) => x.var === ind.var);
      const pts = t && t.has_data ? t.points.filter((p) => !p.holdout && p.value !== null) : [];
      mainGroup.mainS[ind.k] = pts.length ? { steps: pts.map((p) => (p.year - mainGroup.year + 1) * 12), p50: pts.map((p) => p.value) } : null;
    });
  }
  if (!groups.length) {
    wrap.appendChild(h('div', { class: 'tl-empty' }, 'Chưa có nhánh nào chạy xong.'));
    return;
  }

  /* trục thời gian chung, đơn vị tháng tính từ đầu năm sớm nhất */
  const Y0 = Math.min(...groups.map((g) => g.year));
  let tMin = Infinity, tMax = -Infinity;
  let H = 0;
  groups.forEach((g) => {
    g.off = (g.year - Y0) * 12;
    tMin = Math.min(tMin, g.off);
    tMax = Math.max(tMax, g.off + Math.max(g.end, ...g.items.map((i) => i.end)));
    g.top = H;
    g.cy = g.top + TLN.PAD_TOP + g.up * TLN.LANE;
    g.h = TLN.PAD_TOP + (g.up + g.down) * TLN.LANE + TLN.PAD_BOT;
    H += g.h;
    g.order = g.items;            // đã sắp cha trước con
  });
  if (tMax <= tMin) tMax = tMin + 12;

  /* địa chỉ mở kết quả: nhánh so với lần chạy gốc nó dùng (base) hoặc đầu nhánh gốc */
  const byId = {};
  runs.forEach((r) => { byId[r.id] = r; });
  groups.forEach((g) => g.items.forEach((it) => { it.url = it.r.base_rid ? bhash(`/ket-qua/${it.r.base_rid}/${it.r.rid}`) : null; }));
  const mainActions = true;                                                  // menu của "Lịch sử": chạy Tái hiện hoặc chạy lại

  /* khung: trục trên cố định, vùng cuộn dọc, thẻ nổi */
  const axis = svg('svg', { class: 'tl-axis', height: TLN.AXIS });
  const scroll = h('div', { class: 'tl-scroll' });
  const sv = svg('svg', { class: 'tl-svg', role: 'img', 'aria-label': 'Dòng thời gian các nhánh' });
  const card = h('div', { class: 'tl-card', hidden: true });
  const slice = h('div', { class: 'tl-card tl-slice', hidden: true });
  scroll.appendChild(sv);
  wrap.append(axis, scroll, card, slice);

  const V = { t0: 0, ppm: 6 };
  let W = 0, svH = H, dead = false;
  let P = tMax;                       // đầu phát (tháng); bằng tMax nghĩa là hiện đủ
  let playing = false, scrubbing = false, raf = 0, lastTs = 0;
  const cur = { m: null };            // tháng đang có vạch dọc (tính từ tháng 1 của năm sớm nhất)
  let curGi = 0, giAuto = true, ptr = null, ptrIn = false;     // giAuto: chưa trỏ vào nhóm nào, lấy nhóm có nhiều dòng nhất
  const revealed = () => P < tMax - 1e-9;

  /* ---------- số liệu theo thời gian: lấy lười từng lần chạy, giữ trong bộ nhớ ---------- */
  const sdata = {}, queue = [];
  let inflight = 0, dataVer = 0, refQ = false;
  function pump() {
    while (inflight < 6 && queue.length) {
      const [id, ind] = queue.pop();               // yêu cầu mới nhất lấy trước
      inflight++;
      api(`/api/series?run=${encodeURIComponent(id)}&var=${ind.var}&level=region`)
        .then((d) => { sdata[id][ind.k] = { steps: d.steps, p50: d.p50 }; })
        .catch(() => { sdata[id][ind.k] = 'err'; })
        .finally(() => { inflight--; dataVer++; pump(); refresh(); });
    }
  }
  function valueAt(id, k, m) {
    if (!sdata[id]) {
      sdata[id] = {};
      IND.forEach((ind) => { sdata[id][ind.k] = 'loading'; queue.push([id, ind]); });
      pump();
    }
    return tlInterp(sdata[id][k], m);
  }
  const baseVal = (g, k, m) => (g.hist ? valueAt(g.hist.r.rid, k, m) : null);        // mốc so mặc định: nhánh Tái hiện
  /* số thật tại tháng m: {v, cờ niêm phong}; từ sau điểm cuối của phần mở thì "đang niêm phong", không có số */
  function mainVal(g, k, m) {
    if (!g.main) return { v: null, holdout: false };
    if (m > g.sealStep) return { v: null, holdout: true };
    return { v: tlInterp(g.mainS[k], m), holdout: false };
  }
  function refresh() {
    if (refQ || dead) return;
    refQ = true;
    requestAnimationFrame(() => {
      refQ = false;
      if (dead) return;
      if (ptrIn && ptr) onHover(); else if (playing || scrubbing || revealed()) followHead();
    });
  }
  const fit = () => {
    W = Math.max(320, scroll.clientWidth);
    V.ppm = Math.max(0.8, (W - TLN.EDGE_L - TLN.EDGE_R) / (tMax - tMin));
    V.t0 = tMin - TLN.EDGE_L / V.ppm;
  };
  const clampView = () => {
    const lo = tMin - (W - 120) / V.ppm, hi = tMax - 120 / V.ppm;
    V.t0 = Math.min(hi, Math.max(lo, V.t0));
  };
  const xOf = (t) => (t - V.t0) * V.ppm;

  /* y của đường nhánh `it` tại hoành độ x: đoạn uốn là bezier bậc ba, sau đó nằm ngang ở làn của nó */
  function yAt(it, x) {
    if (x >= it.fx + it.T) return it.ly;
    if (x <= it.fx) return it.y0;
    const u = (x - it.fx) / it.T;
    let lo = 0, hi = 1;
    for (let i = 0; i < 14; i++) { const s = (lo + hi) / 2; if (1.5 * s * (1 - s) + s * s * s < u) lo = s; else hi = s; }
    const s = (lo + hi) / 2;
    return it.y0 + (it.ly - it.y0) * (3 * s * s - 2 * s * s * s);
  }

  /* ---------- vẽ ---------- */
  let queued = false;
  const schedule = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; draw(); }); } };

  function line(parent, d, color, wd, op) {
    parent.appendChild(svg('path', { d, fill: 'none', stroke: color, 'stroke-width': wd, 'stroke-opacity': op, 'stroke-linecap': 'round' }));
  }
  /* nút "⋯" ở cuối mỗi đường: mở menu của nhánh */
  function menuDot(gv, gh, x, y, gi, ii) {
    gv.appendChild(svg('circle', { cx: x, cy: y, r: 9, fill: '#0e1320', stroke: '#fff', 'stroke-opacity': 0.25 }));
    [-4, 0, 4].forEach((d) => gv.appendChild(svg('circle', { cx: x + d, cy: y, r: 1.2, fill: TLN.INK })));
    const hit = svg('circle', { cx: x, cy: y, r: 11, fill: 'transparent', 'data-g': gi, 'data-i': ii, 'data-k': 'menu' });
    hit.style.cursor = 'pointer';
    gh.appendChild(hit);
  }
  function halo(parent, x, y, color, rs, ops) {
    rs.forEach((r, i) => parent.appendChild(svg('circle', { cx: x, cy: y, r, fill: color, 'fill-opacity': ops[i] })));
  }

  /* vạch dọc theo tháng (nằm trong sv, không bị cắt khi phát) và nhãn tháng trên trục */
  const curG = svg('g', { 'pointer-events': 'none', display: 'none' });
  const curBand = svg('rect', { y: 0, fill: '#fff', 'fill-opacity': 0.05 });
  const curGlow = svg('line', { y1: 0, stroke: '#fff', 'stroke-opacity': 0.1, 'stroke-width': 6 });
  const curLine = svg('line', { y1: 0, stroke: '#fff', 'stroke-opacity': 0.6, 'stroke-width': 1 });
  curG.append(curBand, curGlow, curLine);
  const pillBg = svg('rect', { y: 7, height: 19, rx: 5, fill: '#0e1320', stroke: '#fff', 'stroke-opacity': 0.3 });
  const pillTx = svg('text', { y: 20.5, fill: '#fff', 'font-size': 11, 'font-weight': 600, 'text-anchor': 'middle' });
  const axCur = svg('g', { 'pointer-events': 'none', display: 'none' });
  axCur.append(pillBg, pillTx);
  let clipRect = null, layer = null;

  function placeCursor(m) {
    cur.m = m;
    const x = xOf(m);
    curBand.setAttribute('x', x); curBand.setAttribute('width', V.ppm); curBand.setAttribute('height', svH);
    [curGlow, curLine].forEach((l) => { l.setAttribute('x1', x); l.setAttribute('x2', x); l.setAttribute('y2', svH); });
    const s = monthShort(m, Y0), w = s.length * 7 + 14;
    pillTx.textContent = s;
    const px = clampN(x, w / 2 + 2, Math.max(w / 2 + 2, scroll.clientWidth - w / 2 - 2));
    pillBg.setAttribute('x', px - w / 2); pillBg.setAttribute('width', w);
    pillTx.setAttribute('x', px);
    curG.removeAttribute('display'); axCur.removeAttribute('display');
  }
  function hideCursor() {
    cur.m = null;
    curG.setAttribute('display', 'none'); axCur.setAttribute('display', 'none');
    slice.hidden = true; sliceKey = '';
  }

  /* hiện dần từ trái sang phải: cắt các lớp vẽ theo hoành độ của đầu phát */
  function applyClip() {
    if (!clipRect) return;
    clipRect.setAttribute('width', Math.max(0, xOf(P) + 50));
    if (revealed()) layer.setAttribute('clip-path', 'url(#tl-clip)'); else layer.removeAttribute('clip-path');
  }

  function draw() {
    W = Math.max(320, scroll.clientWidth);
    svH = Math.max(H, scroll.clientHeight);
    sv.setAttribute('width', W); sv.setAttribute('height', svH);
    axis.setAttribute('width', scroll.clientWidth);
    clear(sv); clear(axis);
    const t1 = V.t0 + W / V.ppm;

    /* lưới, dải nền xen kẽ theo năm, nhãn năm và tháng */
    const gridG = svg('g', {}), ax = svg('g', {});
    const yearStep = [1, 2, 5, 10, 20].find((s) => s * 12 * V.ppm >= 54) || 20;
    const showMonths = V.ppm >= 22, monthLines = V.ppm >= 11;
    const mA = Math.floor(V.t0) - 1, mB = Math.ceil(t1) + 1;
    if (V.ppm * 12 >= 5) {
      for (let y = Math.floor(mA / 12) - 1; y <= Math.ceil(mB / 12); y++) {
        if (((y % 2) + 2) % 2 !== 1) continue;
        const bx = xOf(y * 12), bw = 12 * V.ppm;
        gridG.appendChild(svg('rect', { x: bx, y: 0, width: bw, height: svH, fill: '#fff', 'fill-opacity': 0.03 }));
        axis.appendChild(svg('rect', { x: bx, y: 0, width: bw, height: TLN.AXIS, fill: '#fff', 'fill-opacity': 0.04 }));
      }
    }
    for (let m = mA; m <= mB; m++) {
      const x = xOf(m);
      const yr = Y0 + Math.floor(m / 12), mo = ((m % 12) + 12) % 12;
      if (V.ppm >= 5 && mo !== 0) ax.appendChild(svg('line', { x1: x, x2: x, y1: TLN.AXIS - 5, y2: TLN.AXIS, stroke: '#fff', 'stroke-opacity': 0.22 }));
      if (mo === 0) {
        gridG.appendChild(svg('line', { x1: x, x2: x, y1: 0, y2: svH, stroke: '#fff', 'stroke-opacity': 0.07 }));
        if ((yr - Y0) % yearStep === 0 || yearStep === 1) {
          ax.appendChild(svg('text', { x: x + 5, y: showMonths ? 15 : 24, fill: TLN.INK, 'font-size': 12, 'font-weight': 600 }, String(yr)));
          ax.appendChild(svg('line', { x1: x, x2: x, y1: showMonths ? 2 : 10, y2: TLN.AXIS, stroke: '#fff', 'stroke-opacity': 0.25 }));
        }
      } else if (monthLines) {
        gridG.appendChild(svg('line', { x1: x, x2: x, y1: 0, y2: svH, stroke: '#fff', 'stroke-opacity': 0.03 }));
      }
      if (showMonths) ax.appendChild(svg('text', { x: x + V.ppm / 2, y: 31, fill: TLN.DIM, 'font-size': 10, 'text-anchor': 'middle' }, 'T' + (mo + 1)));
    }
    axis.appendChild(svg('line', { x1: 0, x2: scroll.clientWidth, y1: TLN.AXIS - 0.5, y2: TLN.AXIS - 0.5, stroke: '#fff', 'stroke-opacity': 0.12 }));
    axis.appendChild(ax);
    axis.appendChild(axCur);
    sv.appendChild(gridG);
    const gSep = svg('g'), gTitle = svg('g', { 'pointer-events': 'none' });
    sv.append(gSep);

    const gGlow = svg('g'), gMid = svg('g'), gCore = svg('g'), gNode = svg('g'), gText = svg('g'), gHit = svg('g');
    const txtTo = (parent) => (x, y, s, o) => parent.appendChild(svg('text', Object.assign({ x, y, fill: TLN.INK, 'font-size': 11, stroke: TLN.BG, 'stroke-width': 3, 'paint-order': 'stroke', 'stroke-linejoin': 'round' }, o), s));
    const txt = txtTo(gText), txtTitle = txtTo(gTitle);

    groups.forEach((g, gi) => {
      if (gi) gSep.appendChild(svg('line', { x1: 0, x2: W, y1: g.top, y2: g.top, stroke: '#fff', 'stroke-opacity': 0.08 }));
      txtTitle(16, g.top + 22, `${regionName(g.region)} · bắt đầu ${g.year}`, { fill: TLN.DIM, 'font-size': 12, 'font-weight': 600 });

      /* "Lịch sử": sáng tới hết phần mở, mờ nét đứt ở phần đang niêm phong (không có số) */
      const sx = xOf(g.off), ex = xOf(g.off + g.end);
      const sealX = g.main ? Math.min(ex, Math.max(sx, xOf(g.off + g.sealStep))) : ex;
      const bd = `M${sx},${g.cy} L${ex},${g.cy}`;
      const lit = `M${sx},${g.cy} L${sealX},${g.cy}`;
      const dash = g.main ? null : '2 7';
      [[22, 0.07], [10, 0.16], [3.4, 1]].forEach(([wd, op], i) => {
        const p = svg('path', { d: lit, fill: 'none', stroke: i === 2 ? TLN.BASE_CORE : TLN.BASE, 'stroke-width': wd, 'stroke-opacity': dash && i === 2 ? 0.55 : op, 'stroke-linecap': 'round', 'stroke-dasharray': i === 2 ? dash : null });
        (i === 0 ? gGlow : i === 1 ? gMid : gCore).appendChild(p);
      });
      if (g.main && ex > sealX + 1) {
        gCore.appendChild(svg('path', { d: `M${sealX},${g.cy} L${ex},${g.cy}`, fill: 'none', stroke: TLN.BASE_CORE, 'stroke-width': 2.2, 'stroke-opacity': 0.3, 'stroke-dasharray': '7 6' }));
        gNode.appendChild(svg('line', { x1: sealX, x2: sealX, y1: g.cy - 12, y2: g.cy + 12, stroke: TLN.BASE_CORE, 'stroke-opacity': 0.45 }));
        if (ex - sealX > 120) txt((sealX + ex) / 2, g.cy - 11, LOCKED_TEXT, { 'text-anchor': 'middle', fill: TLN.DIM });
      }
      halo(gNode, sx, g.cy, TLN.BASE, [13, 8], [0.18, 0.35]);
      gNode.appendChild(svg('circle', { cx: sx, cy: g.cy, r: 4.2, fill: '#fff' }));
      halo(gNode, ex, g.cy, TLN.BASE, [9], [g.main && ex > sealX + 1 ? 0.08 : 0.2]);
      gNode.appendChild(svg('circle', { cx: ex, cy: g.cy, r: 4.6, fill: TLN.BG, stroke: TLN.BASE_CORE, 'stroke-width': 1.8, 'stroke-opacity': g.main && ex > sealX + 1 ? 0.4 : 1 }));
      gHit.appendChild(svg('path', { d: bd, fill: 'none', stroke: 'transparent', 'stroke-width': 16, 'data-g': gi, 'data-k': 'base' }));
      if (canEdit && mainActions && ex + 20 < W) menuDot(gNode, gHit, ex + 20, g.cy, gi, -1);
      txt(Math.max(sx + 14, 16), g.cy - 11, MAIN_NAME, { fill: TLN.BASE_CORE, 'font-weight': 600 });

      /* hình học của từng nhánh, cha trước con */
      g.order.forEach((it) => {
        it.fx = xOf(g.off + it.fork);
        it.T = Math.min(Math.max(it.Tm * V.ppm, 30), (it.end - it.fork) * V.ppm);
        it.ly = g.cy + it.side * it.lane * TLN.LANE;
        it.y0 = it.parent ? yAt(it.parent, it.fx) : g.cy;
        it.ex = xOf(g.off + it.end);
      });
      g.order.forEach((it, ii) => {
        if (it.ex < -40 || it.fx > W + 40) return;
        const d = `M${it.fx},${it.y0} C${it.fx + it.T / 2},${it.y0} ${it.fx + it.T / 2},${it.ly} ${it.fx + it.T},${it.ly} L${it.ex},${it.ly}`;
        const dim = it.r.hidden ? 0.4 : 1;
        line(gGlow, d, it.glow, 16, 0.07 * dim);
        line(gMid, d, it.glow, 7, 0.17 * dim);
        line(gCore, d, it.core, 2, 0.95 * dim);
        if (sel.includes(it.r.id)) line(gMid, d, '#fff', 6, 0.5);
        const hit = svg('path', { d, fill: 'none', stroke: 'transparent', 'stroke-width': 14, 'data-g': gi, 'data-i': ii, 'data-k': 'line' });
        if (it.url) hit.style.cursor = 'pointer';
        gHit.appendChild(hit);

        /* điểm nhập tác động */
        const steps = [];
        it.ops.forEach((o) => { const s = Math.min(Math.max(o.step, it.fork), it.end); if (!steps.includes(s)) steps.push(s); });
        if (!steps.length) steps.push(it.fork);
        steps.sort((a, b) => a - b).forEach((s) => {
          const x = xOf(g.off + s), y = yAt(it, x);
          halo(gNode, x, y, it.glow, [12, 7.5], [0.16, 0.34]);
          gNode.appendChild(svg('circle', { cx: x, cy: y, r: 3.8, fill: '#fff' }));
          const nh = svg('circle', { cx: x, cy: y, r: 11, fill: 'transparent', 'data-g': gi, 'data-i': ii, 'data-s': s, 'data-k': 'node' });
          if (it.url) nh.style.cursor = 'pointer';
          gHit.appendChild(nh);
        });

        /* điểm cuối */
        halo(gNode, it.ex, it.ly, it.glow, [9], [0.2]);
        gNode.appendChild(svg('circle', { cx: it.ex, cy: it.ly, r: 4.4, fill: TLN.BG, stroke: it.core, 'stroke-width': 1.8 }));
        const eh = svg('circle', { cx: it.ex, cy: it.ly, r: 10, fill: 'transparent', 'data-g': gi, 'data-i': ii, 'data-k': 'end' });
        if (it.url) eh.style.cursor = 'pointer';
        gHit.appendChild(eh);
        if (canEdit && it.ex + 20 < W) menuDot(gNode, gHit, it.ex + 20, it.ly, gi, ii);

        /* tên nhánh nằm trên đường, sát điểm cuối; ẩn khi không đủ chỗ */
        if (it.label) {
          const s = it.label.length > 30 ? it.label.slice(0, 29) + '…' : it.label;
          const w = s.length * 6.1;
          const right = Math.min(it.ex, W - 12) - 10, left = Math.max(it.fx + it.T, 0);
          if (right - w > left + 14) txt(right, it.ly - 9, s, { 'text-anchor': 'end', fill: it.core, 'fill-opacity': 0.9 });
          else if (it.r.role === 'history') txt(Math.max(left, it.fx) + 8, it.ly - 9, s, { fill: it.core, 'fill-opacity': 0.95, 'font-weight': 600 });      // Tái hiện luôn có nhãn trên đường, kể cả khi đường ngắn
        }
      });
    });
    layer = svg('g', {});
    layer.append(gGlow, gMid, gCore, gNode, gText, gHit);
    const defs = svg('defs');
    clipRect = svg('rect', { x: -50, y: 0, height: svH, width: 0 });
    defs.appendChild(svg('clipPath', { id: 'tl-clip' }, clipRect));
    sv.append(defs, layer, gTitle, curG);
    applyClip();
    if (cur.m !== null) placeCursor(cur.m);
  }

  /* ---------- thẻ khi trỏ vào ---------- */
  const CMP_HINT = 'Shift + bấm để so sánh';
  const MAXL = 8;
  const capLines = (lines) => (lines.length > MAXL ? lines.slice(0, MAXL).concat(`và ${lines.length - MAXL} thay đổi khác`) : lines);
  const opLines = (it, only) => {
    const out = [];
    it.ops.forEach((o) => {
      const s = Math.min(Math.max(o.step, it.fork), it.end);
      if (only === undefined || only === s) out.push(only === undefined ? `${monthShort(o.step, it.r.year)} · ${o.text}` : o.text);
    });
    return capLines(out);
  };

  /* chỉ số của một dòng tại tháng mi (tính từ tháng 1 của năm bắt đầu của nhóm); dòng "Lịch sử" thì it = null. dv là chênh với mốc:
     nhánh Tái hiện so với số thật, nhánh khác so với nhánh Tái hiện (cùng mô hình, cùng chuỗi ngẫu nhiên). real là số thật cùng tháng. */
  function indAt(g, it, mi, ind) {
    const real = mainVal(g, ind.k, mi);
    if (!it) return { v: real.v, dv: null, vs: '', real, holdout: real.holdout };
    const v = valueAt(it.r.rid, ind.k, mi);
    let dv = null, vs = '';
    if (v !== null) {
      if (it.r.role === 'history') { if (real.v !== null) { dv = v - real.v; vs = 'số thật'; } }
      else if (it !== g.hist && g.hist && it.r.base_rid === g.hist.r.rid) { const b = baseVal(g, ind.k, mi); if (b !== null) { dv = v - b; vs = HISTORY_NAME; } }      // chỉ so khi máy chủ nói so được
    }
    return { v, dv, vs, real, holdout: false };
  }

  /* thẻ của đường, nút, điểm cuối; tm là tháng dưới con trỏ */
  function cardFor(t, tm) {
    const gi = +t.dataset.g, k = t.dataset.k;
    const g = groups[gi];
    if (k === 'base' || k === 'line') {
      const it = k === 'line' ? g.order[+t.dataset.i] : null;
      const mi = it ? clampN(tm - g.off, it.fork, it.end) : clampN(tm - g.off, 0, g.end);
      const head = cap1(monthLabel(mi, g.year));
      if (!it && g.main && mi > g.sealStep) return { head, sub: MAIN_NAME, ind: [], lines: [LOCKED_TEXT], foot: '', hint: '', mi, model: false };
      const ind = IND.map((d) => {
        const x = indAt(g, it, mi, d);
        const dt = x.dv === null ? (it && x.v !== null ? '—' : '') : d.fd(x.dv) + ' so với ' + x.vs;
        const real = it && x.real.v !== null ? `Số thật ${d.fv(x.real.v)}${d.unit}` : '';
        return { label: d.label, v: x.v === null ? '—' : d.fv(x.v) + d.unit, d: dt, cls: dt ? deltaCls(dt) : '', real };
      });
      const c = { head, sub: it ? it.r.name : MAIN_NAME, ind, lines: [], foot: '', hint: '', mi, model: !!it };
      if (!it) { c.foot = g.main ? `Số đo được tới hết ${g.main.sealed_from - 1}` : `Bắt đầu năm ${g.year}`; return c; }
      const on = it.ops.map((o, i) => [o, i]).filter(([o]) => o.step <= mi).sort((x, y) => (y[0].step - x[0].step) || (y[1] - x[1]));
      if (on.length) {
        const lines = on.slice(0, TLN.APPLIED_ROWS).map(([o]) => `${monthShort(o.step, it.r.year)} · ${o.text}`);
        if (on.length > TLN.APPLIED_ROWS) lines.push(`và ${on.length - TLN.APPLIED_ROWS} thay đổi khác`);
        c.sec = { title: 'Đang áp dụng', lines };
      }
      if (it.r.role === 'history') c.sec2 = { title: 'Chấm theo mục tiêu', lines: Object.values(bd.pass.targets || {}).map((x) => `${x.label}: ${x.mark}`) };
      c.foot = `Rẽ từ ${it.parent ? 'nhánh ' + lastSeg(it.parent.r.name) : MAIN_NAME} tháng ${monthShort(it.fork, it.r.year)} · chạy tới ${monthShort(it.end, it.r.year)}`;
      c.hint = it.r.role === 'history' ? '' : it.r.compare_reason || CMP_HINT;
      return c;
    }
    const it = g.order[+t.dataset.i];
    const yr = it.r.year;
    if (k === 'end') return { head: stopReasonText(it.r), lines: [], foot: '' };
    const lines = opLines(it, +t.dataset.s);
    if (!it.ops.length) lines.push(fmtDate(it.r.date));
    return { head: monthLabel(+t.dataset.s, yr), lines, foot: '' };
  }

  /* đặt thẻ cạnh con trỏ, không đè lên vạch dọc (xl là hoành độ vạch) và không chui xuống thanh phát/so sánh */
  function place(el, mx, my, xl) {
    const rc = wrap.getBoundingClientRect();
    const w = el.offsetWidth, hh = el.offsetHeight;
    let x = Math.max(mx, xl) + 16, y = my + 16;
    if (x + w > rc.width - 8) x = Math.min(mx, xl) - w - 16;
    if (y + hh > rc.height - 8) y = my - hh - 16;
    x = Math.max(4, x); y = Math.max(4, y);
    /* thanh đang hiện: lấy mép trên của thanh nào chồng ngang với thẻ làm sàn */
    const bars = [playBox, bar].filter((b) => b && !b.hidden && b.offsetWidth).map((b) => {
      const r = b.getBoundingClientRect();
      return { l: r.left - rc.left, r: r.right - rc.left, t: r.top - rc.top };
    });
    const hit = (xx, yy) => bars.filter((b) => xx < b.r + 4 && xx + w > b.l - 4 && yy + hh > b.t - 6);
    if (hit(x, y).length) {
      const up = Math.max(4, my - hh - 16);
      if (!hit(x, up).length) y = up;
      else {
        /* chuyển sang cạnh thanh nếu còn chỗ, không thì đặt ngay trên sàn */
        const b = hit(x, y)[0];
        const alt = [b.r + 8, b.l - w - 8].find((xx) => xx >= 4 && xx + w <= rc.width - 8 && !hit(xx, y).length);
        if (alt !== undefined) x = alt;
        else y = Math.max(4, Math.min(...hit(x, y).map((q) => q.t)) - hh - 6);
      }
    }
    el.style.left = x + 'px'; el.style.top = y + 'px';
  }

  let cardKey = '', sliceKey = '';
  function showCard(t, cx, cy, tm) {
    const c = cardFor(t, tm);
    const key = [t.dataset.g, t.dataset.i, t.dataset.k, t.dataset.s, c.mi, dataVer].join('|');
    if (key !== cardKey) {
      clear(card);
      card.appendChild(h('div', { class: 'tl-ch' }, c.head));
      if (c.sub) card.appendChild(h('div', { class: 'tl-cg' }, c.sub, c.model ? devMark() : null));
      (c.ind || []).forEach((r) => card.appendChild(h('div', { class: 'tl-ir' },
        h('span', { class: 'tl-il' }, r.label), h('span', { class: 'tl-iv' }, r.v),
        r.d ? h('span', { class: 'tl-id ' + r.cls }, r.d) : null,
        r.real ? h('span', { class: 'tl-id' }, r.real) : null)));
      if (c.sec) {
        card.appendChild(h('div', { class: 'tl-cs' }, c.sec.title));
        c.sec.lines.forEach((l) => card.appendChild(h('div', { class: 'tl-cl' }, l)));
      }
      if (c.sec2) {
        card.appendChild(h('div', { class: 'tl-cs' }, c.sec2.title));
        c.sec2.lines.forEach((l) => card.appendChild(h('div', { class: 'tl-cl' }, l)));
      }
      c.lines.forEach((l) => card.appendChild(h('div', { class: 'tl-cl' }, l)));
      if (c.foot) card.appendChild(h('div', { class: 'tl-cf' }, c.foot));
      if (c.hint) card.appendChild(h('div', { class: 'tl-ch2' }, c.hint));
      cardKey = key;
    }
    card.hidden = false;
    const rc = wrap.getBoundingClientRect();
    place(card, cx - rc.left, cy - rc.top, cur.m === null ? 0 : xOf(cur.m));
  }
  const hideCard = () => { card.hidden = true; cardKey = ''; };

  /* thẻ cắt lát: mọi dòng của nhóm còn sống ở tháng m, kèm vài chỉ số; "Lịch sử" đứng đầu (đang niêm phong thì không có số) */
  function buildSlice(g, m) {
    const mi = m - g.off;
    const rows = [];
    if (mi >= 0 && mi <= g.end) rows.push(null);
    g.order.forEach((it) => { if (mi >= it.fork && mi <= it.end) rows.push(it); });
    if (!rows.length) return null;
    const shown = rows.slice(0, TLN.SLICE_ROWS), more = rows.length - shown.length;
    const tbl = h('table', { class: 'tl-st' });
    tbl.appendChild(h('thead', {}, h('tr', {}, h('th', {}), IND.map((d) => h('th', {}, d.head)))));
    const body = h('tbody');
    shown.forEach((it) => {
      const name = it ? (it.label || fmtDate(it.r.date)) : MAIN_NAME;
      const tr = h('tr', {},
        h('td', { class: 'tl-sn' }, h('span', { class: 'tl-dot', style: { background: it ? it.core : TLN.BASE_CORE } }), h('span', { class: 'tl-nm' }, name)));
      if (!it && g.main && mi > g.sealStep) {
        tr.appendChild(h('td', { class: 'tl-locked', colspan: IND.length }, LOCKED_TEXT));
        body.appendChild(tr);
        return;
      }
      IND.forEach((d) => {
        const { v, dv, vs } = indAt(g, it, mi, d);
        const dt = dv === null ? '' : d.fd(dv);
        tr.appendChild(h('td', {}, h('div', { class: 'tl-sv' }, v === null ? '—' : d.fv(v)), dt ? h('div', { class: 'tl-sd ' + deltaCls(dt), title: 'so với ' + vs }, dt) : null));
      });
      body.appendChild(tr);
    });
    tbl.appendChild(body);
    return h('div', {}, h('div', { class: 'tl-ch' }, cap1(monthLabel(m, Y0))),
      h('div', { class: 'tl-cg' }, `${regionName(g.region)} · bắt đầu ${g.year}`, devMark()), tbl,
      more > 0 ? h('div', { class: 'tl-cf' }, `và ${more} nhánh khác`) : null);
  }
  function showSlice(gi, m, mx, my) {
    const key = [gi, m, dataVer].join('|');
    if (key !== sliceKey) {
      const dom = buildSlice(groups[gi], m);
      clear(slice);
      if (dom) slice.appendChild(dom);
      slice.dataset.empty = dom ? '' : '1';
      sliceKey = key;
    }
    slice.hidden = slice.dataset.empty === '1';
    if (slice.hidden) return;
    const xl = xOf(m);
    place(slice, mx === null ? xl : mx, my === null ? TLN.AXIS - 4 : my, xl);
  }

  /* trỏ chuột: đường hoặc nút thì hiện thẻ riêng của nó, chỗ khác thì hiện thẻ cắt lát; vạch dọc dính theo tháng dưới con trỏ */
  function onHover() {
    const { target: t, x: cx, y: cy } = ptr;
    const rc = scroll.getBoundingClientRect();
    let tm = Math.floor(V.t0 + (cx - rc.left) / V.ppm);
    const hit = t && t.dataset && t.dataset.k && t.dataset.k !== 'menu' ? t : null;
    const yy = cy - rc.top + scroll.scrollTop;
    if (cy >= rc.top) { const f = groups.findIndex((g) => yy >= g.top && yy < g.top + g.h); if (f >= 0) { curGi = f; giAuto = false; } }
    if (hit) {
      curGi = +hit.dataset.g; giAuto = false;
      const g = groups[curGi];
      if (hit.dataset.k === 'line') { const it = g.order[+hit.dataset.i]; tm = clampN(tm, g.off + it.fork, g.off + it.end); }
      else if (hit.dataset.k === 'base') tm = clampN(tm, g.off, g.off + g.end);
    }
    if (!playing && revealed() && tm > P) { hideCursor(); hideCard(); return; }      // phần chưa hiện
    const wr = wrap.getBoundingClientRect();
    if (playing) {                                  // vạch dọc đi theo đầu phát
      placeCursor(Math.floor(P));
      if (hit) { showCard(hit, cx, cy, tm); slice.hidden = true; } else { hideCard(); showSlice(curGi, Math.floor(P), cx - wr.left, cy - wr.top); }
      return;
    }
    placeCursor(tm);
    if (hit) { showCard(hit, cx, cy, tm); slice.hidden = true; sliceKey = ''; }
    else { hideCard(); showSlice(curGi, tm, cx - wr.left, cy - wr.top); }
  }
  function followHead() {
    const m = Math.floor(P);
    if (giAuto) {
      let best = -1;
      groups.forEach((g, i) => {
        const mi = m - g.off;
        const n = (mi >= 0 && mi <= g.end ? 1 : 0) + g.order.filter((it) => mi >= it.fork && mi <= it.end).length;
        if (n > best) { best = n; curGi = i; }
      });
    }
    placeCursor(m);
    hideCard();
    showSlice(curGi, m, null, null);
  }
  function restCursor() {
    hideCard();
    if (playing || scrubbing || revealed()) followHead(); else hideCursor();
  }

  /* ---------- chọn hai lần chạy để so sánh: Shift + bấm ---------- */
  const sel = [];
  let swapped = false;
  const bar = h('div', { class: 'tl-bar', hidden: true });
  wrap.appendChild(bar);
  const runOf = (t) => {
    const g = groups[+t.dataset.g];
    return t.dataset.k === 'base' ? null : g.order[+t.dataset.i].r;          // "Lịch sử" không có lần chạy để so
  };
  const itemById = {};
  groups.forEach((g) => g.items.forEach((it) => { itemById[it.r.id] = it; }));
  const isAncestor = (a, b) => { for (let q = itemById[b.id] && itemById[b.id].parent; q; q = q.parent) if (q.r.id === a.id) return true; return false; };
  function order2(a, b) {      // gốc trước; hai nhánh thì tổ tiên trước, rồi ít thao tác hơn, rồi chạy sớm hơn
    const ka = a.role === 'history' ? 0 : 1, kb = b.role === 'history' ? 0 : 1;       // nhánh Tái hiện là mốc so
    if (ka !== kb) return ka < kb ? [a, b] : [b, a];
    if (isAncestor(a, b)) return [a, b];
    if (isAncestor(b, a)) return [b, a];
    const na = (a.ops || []).length, nb = (b.ops || []).length;
    if (na !== nb) return na < nb ? [a, b] : [b, a];
    return a.ts <= b.ts ? [a, b] : [b, a];
  }
  function drawBar() {
    clear(bar);
    bar.hidden = sel.length === 0;
    if (!sel.length) return;
    const clearBtn = h('button', { class: 'btn ghost', onclick: () => { sel.length = 0; drawBar(); schedule(); } }, 'Bỏ chọn');
    if (sel.length < 2) { bar.append(h('span', {}, 'Đã chọn 1'), h('span', { class: 'muted' }, 'Chọn thêm một nhánh'), clearBtn); return; }
    let [a, b] = order2(byId[sel[0]], byId[sel[1]]);
    if (swapped) [a, b] = [b, a];
    bar.append(h('span', { class: 'tl-bt' }, `So ${b.name} với ${a.name}`),
      h('button', { class: 'btn ghost', onclick: () => { swapped = !swapped; drawBar(); } }, 'Đổi chỗ'),
      h('button', { class: 'btn primary', onclick: () => { location.hash = bhash(`/ket-qua/${a.rid}/${b.rid}`); } }, 'So sánh'), clearBtn);
  }
  function toggleSel(r) {
    if (!r) return;
    const i = sel.indexOf(r.id);
    if (i >= 0) sel.splice(i, 1);
    else {
      if (sel.length && byId[sel[0]].snapshot !== r.snapshot) sel.length = 0;      // chỉ so sánh trong cùng điểm bắt đầu
      sel.push(r.id); if (sel.length > 2) sel.shift();
    }
    swapped = false; drawBar(); schedule();
  }

  /* ---------- kéo, cuộn, bấm ---------- */
  let drag = null;
  const onSvg = (t) => t && t.closest && t.closest('svg');
  wrap.addEventListener('pointerdown', (e) => {
    if (e.button || !onSvg(e.target)) return;
    drag = { x: e.clientX, y: e.clientY, t0: V.t0, st: scroll.scrollTop, target: e.target, moved: false };
    wrap.setPointerCapture(e.pointerId);
  });
  wrap.addEventListener('pointermove', (e) => {
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) > 4) { drag.moved = true; hideCard(); if (!playing) hideCursor(); wrap.classList.add('drag'); }
      if (drag.moved) { V.t0 = drag.t0 - dx / V.ppm; clampView(); scroll.scrollTop = drag.st - dy; schedule(); }
      return;
    }
    if (e.target.closest && e.target.closest('.tl-bar, .tl-play, .tl-menu')) { ptrIn = false; restCursor(); return; }
    ptr = { target: e.target, x: e.clientX, y: e.clientY }; ptrIn = true;
    onHover();
  });
  const endDrag = (e) => {
    if (!drag) return;
    const d = drag; drag = null;
    wrap.classList.remove('drag');
    try { wrap.releasePointerCapture(e.pointerId); } catch (x) { /* bỏ qua */ }
    const k = d.target.dataset && d.target.dataset.k;
    if (!d.moved && e.type === 'pointerup' && k === 'menu') { openMenu(groups[+d.target.dataset.g], +d.target.dataset.i, e.clientX, e.clientY, null); return; }
    if (!d.moved && e.type === 'pointerup' && k) {
      if (e.shiftKey || e.ctrlKey || e.metaKey) toggleSel(runOf(d.target));
      else if (k !== 'base') {
        const it = groups[+d.target.dataset.g].order[+d.target.dataset.i];
        if (it && it.url) location.hash = it.url;
      }
    }
  };
  /* ---------- menu: "Lịch sử" (chạy Tái hiện, tạo nhánh không nhập gì); nhánh (Rẽ nhánh từ đây, Đổi tên, Ẩn; nhánh đã ẩn: Hiện lại, Xoá hẳn) ---------- */
  let menuEl = null;
  const closeMenu = () => { if (menuEl) { menuEl.remove(); menuEl = null; } };
  const onDocDown = (e) => { if (menuEl && !menuEl.contains(e.target)) closeMenu(); };
  const onDocKey = (e) => { if (e.key === 'Escape') closeMenu(); };
  document.addEventListener('pointerdown', onDocDown, true);
  document.addEventListener('keydown', onDocKey);
  function openMenu(g, ii, cx, cy, step) {
    closeMenu(); hideCard(); if (!playing) hideCursor();
    if (!canEdit) return;
    const it = ii >= 0 ? g.order[ii] : null;
    const b = it ? brOf[it.r.id] : null;
    if (it && !b) return;
    const el = h('div', { class: 'tl-menu', role: 'menu' });
    ['pointerdown', 'pointermove', 'pointerup', 'dblclick'].forEach((n) => el.addEventListener(n, (e) => e.stopPropagation()));
    const post = async (path, body) => {
      try { await api(`/api/bai/${encodeURIComponent(S.bai)}/${path}`, body); closeMenu(); render(); } catch (e) { toast(e.message); }
    };
    const item = (text, sub, fn, off) => h('button', { class: 'tl-mi', type: 'button', role: 'menuitem', disabled: !!off, onclick: off ? null : fn }, h('span', {}, text), sub ? h('span', { class: 'tl-ms' }, sub) : null);
    const runJob = async (path, body) => {                            // chạy Tái hiện (mới hoặc chạy lại): sang màn Chạy xem tiến độ
      try { const r = await api(`/api/bai/${encodeURIComponent(S.bai)}/${path}`, body); closeMenu(); S.jobs.push(r.job); location.hash = bhash('/chay/' + r.job); } catch (e) { toast(e.message); }
    };
    const histItem = !bd.refs.history_branch ? item('Chạy Tái hiện', '', () => runJob('history', {})) : item('Chạy lại Tái hiện', '', () => runJob('history', { replace: true }));
    if (!it) {                                                        // "Lịch sử"
      el.append(h('div', { class: 'tl-mh' }, MAIN_NAME), histItem);
    } else {
      const row = it.r;
      const stop = row.stop_step || 0;
      const k = clampN(step === null || step === undefined ? stop : step, 0, stop);
      const forkHere = async () => {
        try { await openFork(b.id, k); closeMenu(); location.hash = bhash('/nhap'); } catch (e) { toast(e.message); }
      };
      const rename = () => {
        const inp = h('input', { type: 'text', value: b.name, maxlength: 80, 'aria-label': 'Tên nhánh' });
        const save = () => post('rename', { branch: b.id, name: inp.value });
        inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') save(); else if (e.key === 'Escape') closeMenu(); });
        clear(el).append(h('div', { class: 'tl-mh' }, 'Đổi tên'), inp,
          h('div', { class: 'tl-mrow' }, h('button', { class: 'btn primary', type: 'button', onclick: save }, 'Lưu'), h('button', { class: 'btn ghost', type: 'button', onclick: closeMenu }, 'Huỷ')));
        inp.focus(); inp.select();
      };
      const confirmDel = () => {
        clear(el).append(h('div', { class: 'tl-mh' }, 'Xoá hẳn nhánh này?'),
          h('div', { class: 'tl-mrow' }, h('button', { class: 'btn primary', type: 'button', onclick: () => post('delete_ref', { branch: b.id, confirm: true }) }, 'Xoá'),
            h('button', { class: 'btn ghost', type: 'button', onclick: closeMenu }, 'Không')));
      };
      /* Rẽ nhánh: mờ kèm lý do. Thiếu dữ liệu nhập, rồi không rẽ được từ nhánh này, rồi mô hình chưa pass (chế độ phát triển bỏ qua điều cuối) */
      const forkOff = !b.can_fork ? (b.blocked || 'Thiếu dữ liệu nhập') : b.fork_block ? b.fork_block : passBlocks() ? PASS_MSG : null;
      const locked = !!b.role;                                      // tên của nhánh vai trò cố định
      el.append(...[h('div', { class: 'tl-mh' }, b.name),
        row.stop_step ? item('Rẽ nhánh từ đây', forkOff || monthLabel(k, row.year), forkOff ? null : forkHere, !!forkOff) : null,
        locked ? null : item('Đổi tên', '', rename),
        b.role === 'history' ? null : item(b.hidden ? 'Hiện lại' : 'Ẩn', '', () => post(b.hidden ? 'unhide' : 'hide', { branch: b.id })),
        b.role !== 'history' && b.hidden ? item('Xoá hẳn', '', confirmDel) : null,
        b.role === 'history' ? histItem : null].filter(Boolean));
    }
    menuEl = el;
    wrap.appendChild(el);
    const rc = wrap.getBoundingClientRect();
    el.style.left = Math.max(4, Math.min(cx - rc.left, rc.width - el.offsetWidth - 8)) + 'px';
    el.style.top = Math.max(4, Math.min(cy - rc.top + 6, rc.height - el.offsetHeight - 8)) + 'px';
  }
  wrap.addEventListener('contextmenu', (e) => {
    const t = e.target, k = t.dataset && t.dataset.k;
    if (!canEdit || !k || k === 'menu') return;
    e.preventDefault();
    const g = groups[+t.dataset.g], rc = scroll.getBoundingClientRect();
    const tm = Math.floor(V.t0 + (e.clientX - rc.left) / V.ppm) - g.off;
    if (k === 'base') { openMenu(g, -1, e.clientX, e.clientY, clampN(tm, 0, g.end)); return; }
    const it = g.order[+t.dataset.i];
    openMenu(g, +t.dataset.i, e.clientX, e.clientY, clampN(k === 'node' ? +t.dataset.s : k === 'end' ? it.end : tm, it.fork, it.end));
  });
  wrap.addEventListener('pointerup', endDrag);
  wrap.addEventListener('pointercancel', endDrag);
  wrap.addEventListener('pointerleave', () => { ptrIn = false; restCursor(); });
  wrap.addEventListener('wheel', (e) => {
    if (e.target.closest && e.target.closest('.tl-card, .tl-play, .tl-bar, .tl-menu')) return;
    e.preventDefault();
    hideCard(); if (!playing) hideCursor();
    const rc = scroll.getBoundingClientRect();
    const x = e.clientX - rc.left;
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) V.t0 += e.deltaX / V.ppm;
    else {
      const at = V.t0 + x / V.ppm;
      const base = V.ppm0 || (V.ppm0 = V.ppm);
      V.ppm = Math.min(80, Math.max(base * 0.35, V.ppm * Math.exp(-e.deltaY * 0.0016)));
      V.t0 = at - x / V.ppm;
    }
    clampView(); schedule();
  }, { passive: false });
  wrap.addEventListener('dblclick', (e) => {
    if (e.target.closest && e.target.closest('.tl-play, .tl-bar')) return;
    fit(); scroll.scrollTop = 0; hideCard(); if (!playing) hideCursor(); schedule();
  });
  const onResize = () => schedule();
  window.addEventListener('resize', onResize);

  /* ---------- phát: dòng thời gian mọc dần từ trái sang phải, mỗi năm 0,6 giây ---------- */
  const reduceMotion = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const playBtn = h('button', { class: 'btn ghost', type: 'button' }, 'Phát');
  const range = h('input', { type: 'range', min: Math.floor(tMin), max: Math.ceil(tMax), step: 1, value: Math.ceil(tMax), 'aria-label': 'Thời điểm' });
  const yearTx = h('span', { class: 'tl-py' }, String(Y0 + Math.floor(tMax / 12)));
  const playBox = h('div', { class: 'tl-play' }, playBtn, range, yearTx);
  wrap.appendChild(playBox);
  function syncUI() {
    range.value = Math.round(P);
    yearTx.textContent = String(Y0 + Math.floor(P / 12));
    playBtn.textContent = playing ? 'Dừng' : 'Phát';
  }
  function autoPan() {          // giữ đầu phát trong khung
    const x = xOf(P), old = V.t0;
    if (x > W - 90) V.t0 = P - (W - 90) / V.ppm; else if (x < 0) V.t0 = P - 60 / V.ppm;
    clampView();
    return V.t0 !== old;
  }
  function setHead(p) {         // đặt đầu phát (kéo thanh, nhảy)
    P = clampN(p, tMin, tMax);
    if (autoPan()) draw(); else applyClip();
    syncUI();
    if (playing || scrubbing || revealed()) followHead(); else hideCursor();
  }
  function stopPlay() {
    if (!playing) return;
    playing = false; cancelAnimationFrame(raf);
    syncUI();
    if (!revealed() && !scrubbing) { hideCursor(); hideCard(); if (ptrIn && ptr) onHover(); }
  }
  function tick(ts) {
    if (!playing || dead) return;
    const dt = lastTs ? Math.min(0.1, (ts - lastTs) / 1000) : 0;
    lastTs = ts;
    P = Math.min(tMax, P + dt * TLN.SPEED);
    if (autoPan()) draw(); else applyClip();
    followHead();
    if (ptrIn && ptr && ptr.target.dataset && ptr.target.dataset.k && ptr.target.dataset.k !== 'menu') onHover();
    if (P >= tMax) { P = tMax; applyClip(); stopPlay(); return; }
    syncUI();
    raf = requestAnimationFrame(tick);
  }
  function togglePlay() {
    if (playing) { stopPlay(); return; }
    if (reduceMotion()) { setHead(tMax); return; }          // không chuyển động: nhảy tới cuối
    if (P >= tMax) P = tMin;
    playing = true; lastTs = 0;
    if (autoPan()) draw(); else applyClip();
    syncUI(); followHead();
    raf = requestAnimationFrame(tick);
  }
  playBtn.addEventListener('click', togglePlay);
  range.addEventListener('pointerdown', () => { scrubbing = true; });
  const endScrub = () => { if (!scrubbing) return; scrubbing = false; if (revealed()) followHead(); else { hideCursor(); hideCard(); } };
  const SCRUB_KEYS = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End'];
  range.addEventListener('pointerup', endScrub);
  range.addEventListener('keydown', (e) => { if (SCRUB_KEYS.includes(e.key)) scrubbing = true; });
  range.addEventListener('keyup', endScrub);
  range.addEventListener('change', endScrub);
  range.addEventListener('blur', endScrub);
  window.addEventListener('pointerup', endScrub);
  range.addEventListener('input', () => { stopPlay(); setHead(+range.value); });
  S.cleanup = () => { dead = true; cancelAnimationFrame(raf); closeMenu(); document.removeEventListener('pointerdown', onDocDown, true); document.removeEventListener('keydown', onDocKey); window.removeEventListener('resize', onResize); window.removeEventListener('pointerup', endScrub); };

  fit();
  V.ppm0 = V.ppm;
  draw();
}
