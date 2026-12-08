/* Màn 4: chạy nhánh gốc và nhánh, hiện tiến độ; dừng ở điểm rẽ nhánh (D8) thì hỏi nhập thêm hay chạy tiếp ngẫu nhiên. */
'use strict';

async function viewRun(main, jobId) {
  if (!jobId) { location.hash = '#/nhap'; return; }
  const page = h('div', { class: 'page' });
  main.appendChild(page);
  const card = h('div', { class: 'card runcard' });
  page.appendChild(card);
  let timer = null, stopped = false;
  S.cleanup = () => { stopped = true; clearInterval(timer); };

  const PH = [['base', 'Nhánh gốc'], ['branch', 'Nhánh'], ['compare', 'So sánh']];

  function draw(j) {
    clear(card);
    if (j.state === 'error') {
      card.append(h('h2', {}, 'Chưa chạy được'), h('div', { class: 'msg error', role: 'alert' }, j.error || 'Máy gặp lỗi, hãy thử lại.'),
        h('div', { class: 'actions' }, h('a', { class: 'btn primary', href: '#/nhap' }, 'Quay lại nhập')));
      return;
    }
    if (j.state === 'paused') {
      const p = j.result.paused;
      S.last = { base: j.result.base_run, branch: j.result.branch_run }; saveState(); drawNav('chay');
      card.append(h('h2', {}, 'Tạm dừng'), h('div', {}, p.text),
        j.result.unused && j.result.unused.length ? h('div', { class: 'muted' }, 'Máy chưa tính được: ' + j.result.unused.join(', ') + '.') : null,
        h('div', { class: 'actions' },
          h('button', { class: 'btn primary', onclick: () => moreInput(j) }, 'Nhập thêm'),
          h('button', { class: 'btn', id: 'rand', onclick: (e) => randomContinue(j, e.target) }, 'Chạy tiếp ngẫu nhiên')),
        h('div', {}, h('a', { href: `#/ket-qua/${j.result.base_run}/${j.result.branch_run}` }, 'Xem kết quả tới đây')));
      return;
    }
    if (j.state === 'done') {
      S.last = { base: j.result.base_run, branch: j.result.branch_run }; saveState();
      location.hash = `#/ket-qua/${j.result.base_run}/${j.result.branch_run}`;
      return;
    }
    const idx = PH.findIndex(([k]) => k === j.phase);
    card.append(h('h2', {}, 'Đang chạy'),
      h('div', { class: 'steps' }, PH.map(([k, t], i) => h('div', { class: 'step' + (i === idx ? ' on' : '') + (i < idx ? ' done' : '') },
        h('span', { class: 'dot' }, i < idx ? '✓' : ''), t))),
      h('div', { class: 'bar', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': Math.round(j.progress * 100) }, h('div', { style: { width: Math.round(j.progress * 100) + '%' } })),
      h('div', { class: 'muted' }, [j.text, j.detail].filter(Boolean).join(' · ')),
      h('div', { class: 'muted' }, 'Đã chạy ' + Math.round(j.elapsed) + ' giây'),
      h('div', { class: 'actions' }, h('button', { class: 'btn', onclick: () => api('/api/job/cancel', { id: jobId }) }, 'Huỷ')));
  }

  function moreInput(j) {
    const sub = S.submit;
    if (!sub || !sub.rows) { toast('Mở lại màn Nhập để nhập thêm.'); return; }
    const p = j.result.paused;
    const rows = JSON.parse(JSON.stringify(sub.rows)).filter((r) => r.var);
    rows.forEach((r) => { r.locked = true; });
    S.form = { mode: sub.mode, rows, runs: sub.runs, untilYear: sub.until_year };
    S.cont = { run: p.run_id, label: p.label, minYear: p.min_year, minMonth: p.min_month };
    saveState();
    location.hash = '#/nhap';
  }

  async function randomContinue(j, btn) {
    const sub = S.submit;
    if (!sub) { toast('Mở lại màn Nhập để chạy tiếp.'); return; }
    btn.disabled = true;
    try {
      const r = await api('/api/run', { form: sub.form, runs: sub.runs, until_year: sub.until_year, from_run: j.result.paused.run_id });
      S.jobs.push(r.job);
      location.hash = '#/chay/' + r.job;
    } catch (e) { toast(e.message); btn.disabled = false; }
  }

  async function poll() {
    if (stopped) return;
    let j;
    try { j = await api('/api/job?id=' + encodeURIComponent(jobId)); } catch (e) {
      clear(card).append(h('div', { class: 'msg error' }, e.message), h('a', { class: 'btn', href: '#/nhap' }, 'Quay lại nhập'));
      clearInterval(timer); return;
    }
    if (stopped) return;
    draw(j);
    if (j.state !== 'running') clearInterval(timer);
  }
  card.appendChild(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), ' Đang tải'));
  await poll();
  if (!stopped) timer = setInterval(poll, 1000);
}
