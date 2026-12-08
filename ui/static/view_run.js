/* Màn 4: chạy nhánh Tái hiện và các nhánh "Nếu…", hiện tiến độ; dừng ở điểm rẽ nhánh (D8) thì hỏi nhập thêm hay chạy tiếp ngẫu nhiên. */
'use strict';

async function viewRun(main, jobId) {
  if (!jobId) { location.hash = bhash('/nhap'); return; }
  const page = h('div', { class: 'page' });
  main.appendChild(page);
  const card = h('div', { class: 'card runcard' });
  page.appendChild(card);
  let timer = null, stopped = false;
  S.cleanup = () => { stopped = true; clearInterval(timer); };

  const PH_TEXT = { branch: 'Nhánh', compare: 'So sánh' };
  const toResult = (r) => bhash(`/ket-qua/${r.base_run || 'main'}/${r.branch_run}`);       // nhánh Tái hiện không có lần chạy để so: so với số thật

  function draw(j) {
    clear(card);
    if (j.state === 'error') {
      card.append(h('h2', {}, 'Chưa chạy được'), h('div', { class: 'msg error', role: 'alert' }, j.error || 'Máy gặp lỗi, hãy thử lại.'),
        h('div', { class: 'actions' }, h('a', { class: 'btn primary', href: bhash('/nhap') }, 'Quay lại nhập')));
      return;
    }
    if (j.state === 'paused') {
      const p = j.result.paused;
      S.fork = null;
      S.last = { bai: S.bai, base: j.result.base_run, branch: j.result.branch_run }; saveState(); drawNav('chay');
      card.append(h('h2', {}, 'Tạm dừng'), h('div', {}, p.text),
        j.result.commit_error ? h('div', { class: 'msg warn' }, j.result.commit_error) : null,
        j.result.unused && j.result.unused.length ? h('div', { class: 'muted' }, 'Máy chưa tính được: ' + j.result.unused.join(', ') + '.') : null,
        h('div', { class: 'actions' },
          h('button', { class: 'btn primary', onclick: () => moreInput(j) }, 'Nhập thêm'),
          h('button', { class: 'btn', id: 'rand', onclick: (e) => randomContinue(j, e.target) }, 'Chạy tiếp ngẫu nhiên')),
        h('div', {}, h('a', { href: toResult(j.result) }, 'Xem kết quả tới đây')));
      return;
    }
    if (j.state === 'done') {
      S.fork = null;
      if (j.result.commit_error) {                                                // chạy xong nhưng chưa vào Bài: nói rõ, không tự chuyển trang
        S.last = { bai: S.bai, base: j.result.base_run, branch: j.result.branch_run }; saveState();
        card.append(h('h2', {}, 'Đã chạy xong'), h('div', { class: 'msg warn', role: 'alert' }, j.result.commit_error),
          h('div', { class: 'actions' }, j.result.history ? h('a', { class: 'btn primary', href: bhash('/nhanh') }, 'Mở Bài')
            : h('a', { class: 'btn primary', href: toResult(j.result) }, 'Xem kết quả')));
        return;
      }
      if (j.result.history) { location.hash = bhash('/nhanh'); return; }   // Tái hiện xong: xem trên dòng thời gian
      S.last = { bai: S.bai, base: j.result.base_run, branch: j.result.branch_run }; saveState();
      location.hash = toResult(j.result);
      return;
    }
    const PH = (j.phases || ['branch', 'compare']).map((k) => [k, k === 'branch' && j.phases && j.phases.length === 1 ? HISTORY_NAME : PH_TEXT[k] || k]);
    const idx = PH.findIndex(([k]) => k === j.phase);
    card.append(h('h2', {}, 'Đang chạy'),
      h('div', { class: 'steps' }, PH.map(([k, t], i) => h('div', { class: 'step' + (i === idx ? ' on' : '') + (i < idx ? ' done' : '') },
        h('span', { class: 'dot' }, i < idx ? '✓' : ''), t))),
      h('div', { class: 'bar', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': Math.round(j.progress * 100) }, h('div', { style: { width: Math.round(j.progress * 100) + '%' } })),
      h('div', { class: 'muted' }, [j.text, j.detail].filter(Boolean).join(' · ')),
      h('div', { class: 'muted' }, 'Đã chạy ' + Math.round(j.elapsed) + ' giây'),
      h('div', { class: 'actions' }, h('button', { class: 'btn', onclick: () => api('/api/job/cancel', { id: jobId }) }, 'Huỷ')));
  }

  async function moreInput(j) {
    const id = j.result.branch;
    if (!id) { toast('Lần chạy này chưa ghi vào Bài nên chưa nhập thêm được.'); return; }
    try { await continueFrom(id); location.hash = bhash('/nhap'); }       // cùng đường với menu Nhánh ở màn Nhập
    catch (e) { toast(e.message); }
  }

  async function randomContinue(j, btn) {
    const sub = S.submit;
    if (!sub) { toast('Mở lại màn Nhập để chạy tiếp.'); return; }
    btn.disabled = true;
    try {
      const r = await api('/api/run', { form: sub.form, runs: sub.runs, until_year: sub.until_year, from_run: j.result.paused.run_id, bai: j.result.bai || S.bai, branch: j.result.branch || undefined, dev: devOn() });
      S.jobs.push(r.job);
      location.hash = bhash('/chay/' + r.job);
    } catch (e) { toast(e.message); btn.disabled = false; }
  }

  async function poll() {
    if (stopped) return;
    let j;
    try { j = await api('/api/job?id=' + encodeURIComponent(jobId)); } catch (e) {
      clear(card).append(h('div', { class: 'msg error' }, e.message), h('a', { class: 'btn', href: bhash('/nhap') }, 'Quay lại nhập'));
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
