"""Chạy engine nền: nhánh gốc, nhánh, so sánh. Tiến độ lấy từ dòng engine in ra, thiếu thì báo thời gian đã chạy."""
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import helpers as H

PAUSE_REASONS = ("branch", "spread")
MAX_AUTO_RESUME = 30
GENERIC_RUN_ERROR = "Máy không chạy được đầu vào này, hãy kiểm tra lại các dòng đã nhập."
COMMIT_ERROR = "Chạy xong nhưng chưa ghi được vào Bài. Lần mở máy sau sẽ ghi lại."
COMMIT_TRIES = 3
COMMIT_DELAY = 0.2
_PROGRESS = re.compile(r"^\s*Đã chạy tới tháng (\d+) \(tháng")
_OUT = re.compile(r"Kết quả ở:\s*(.+)")
_TECH = re.compile(r"--|compile\.py|\.npz|Traceback|Error|File \"|Exception")


class JobError(Exception):
    pass


class Cancelled(Exception):
    pass


def default_execute(args, on_line, job):
    """Chạy python <args> ở thư mục gốc, đọc từng dòng. Trả về (mã thoát, các dòng cuối)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen([sys.executable, "-u"] + list(args), cwd=str(H.ROOT), env=H.utf8_env(), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=flags)
    job.proc = p
    tail = []
    for line in p.stdout:
        line = line.rstrip("\r\n")
        tail.append(line)
        del tail[:-60]
        on_line(line)
    p.wait()
    job.proc = None
    return p.returncode, tail


class Job:
    def __init__(self, kind, label):
        self.id = uuid.uuid4().hex[:10]
        self.kind = kind
        self.label = label
        self.state = "running"       # running | paused | done | error
        self.phase = ""              # branch | compare
        self.phase_text = "Đang chuẩn bị"
        self.phases = ["branch", "compare"]      # tuỳ tham số lần chạy (xem JobManager.start)
        self.fraction = 0.0          # 0-1 trong pha hiện tại
        self.detail = ""
        self.t0 = time.time()
        self.t1 = None
        self.error = None
        self.result = {}
        self.cancel = False
        self.committed = False       # đã ghi vào Bài: từ đây lệnh huỷ không còn tác dụng (nhánh đã được tạo)
        self.proc = None
        self.lines = []

    def to_dict(self):
        i = self.phases.index(self.phase) if self.phase in self.phases else 0
        done = self.state in ("done", "paused")
        overall = 1.0 if done else min(0.99, (i + self.fraction) / len(self.phases))
        return {"id": self.id, "kind": self.kind, "label": self.label, "state": self.state, "phase": self.phase,
                "text": self.phase_text, "detail": self.detail, "progress": round(overall, 3), "phases": list(self.phases),
                "elapsed": round((self.t1 or time.time()) - self.t0, 1), "error": self.error, "result": self.result}


class JobManager:
    def __init__(self, execute=default_execute):
        self.execute = execute
        self.jobs = {}
        self.lock = threading.Lock()

    # ------------------------------------------------------------- vòng đời
    def get(self, job_id):
        with self.lock:
            j = self.jobs.get(job_id)
        if j is None:
            raise H.UiError("Không thấy lần chạy này.", 404)
        return j.to_dict()

    def cancel(self, job_id):
        with self.lock:
            j = self.jobs.get(job_id)
        if j is None:
            raise H.UiError("Không thấy lần chạy này.", 404)
        if j.committed or j.state != "running":       # đã ghi vào Bài thì để chạy nốt, không báo huỷ một nhánh đã có
            return j.to_dict()
        j.cancel = True
        p = j.proc
        if p is not None:
            try:
                p.terminate()
            except OSError:
                pass
        return j.to_dict()

    def busy(self):
        with self.lock:
            return any(j.state == "running" for j in self.jobs.values())

    def start(self, params, wait=False, before=None):
        """params: snapshot_id, mode, runs, until, branch_compiled, base_compiled(optional), form, yaml, from_run(optional),
        fork_run/fork_step(optional), on_commit(optional), pending(optional {bai, branch}). Chỉ cho một lần chạy tại một thời điểm.
        `before` (nếu có) chạy sau khi đã giữ được chỗ chạy và trước khi có lần chạy: lỗi ở đó thì không có lần chạy nào
        (dùng để tạo Bài đúng lúc còn chỗ, không để lại Bài trống)."""
        j = Job("continue" if params.get("from_run") else "run", params.get("label", ""))
        if params.get("no_base"):
            j.phases = ["branch"]                       # nhánh Tái hiện: không có lần chạy gốc và không so sánh
        elif params.get("base_run"):
            j.phases = ["branch", "compare"]            # so với đầu Tái hiện có sẵn
        with self.lock:
            if any(x.state == "running" for x in self.jobs.values()):
                raise H.UiError("Đang có một lần chạy khác, hãy đợi nó xong.", 409)
            if before is not None:
                before()
            self.jobs[j.id] = j
        t = threading.Thread(target=self._guard, args=(j, params), daemon=True)
        t.start()
        if wait:
            t.join()
        return j.id

    def _guard(self, job, p):
        try:
            self._work(job, p)
        except Cancelled:
            job.state, job.error = "error", "Đã huỷ."
        except JobError as e:
            job.state, job.error = "error", str(e)
        except H.UiError as e:
            job.state, job.error = "error", e.message
        except Exception:
            H.LOG.exception("Lỗi khi chạy %s", job.id)
            job.state, job.error = "error", "Máy gặp lỗi khi chạy, hãy thử lại."
        finally:
            job.t1 = time.time()
            job.proc = None

    # ------------------------------------------------------------- việc chính
    def _commit(self, job, p, base_rid, branch_rid):
        """Ghi lần chạy vào Bài (nếu yêu cầu có on_commit). Huỷ được đến lúc này; sau khi ghi xong thì không huỷ nữa.
        Lỗi ghi không làm hỏng lần chạy đã xong: thử lại vài lần ngắn, vẫn lỗi thì trả `commit_error` (dấu `bai_pending` trong
        runmeta để `ui.bai migrate` đưa lần chạy vào đúng Bài và nhánh lần sau)."""
        hook = p.get("on_commit")
        if not hook:
            return {}
        if job.cancel:
            raise Cancelled()
        run_id = branch_rid or base_rid
        pend = p.get("pending")
        if pend and pend.get("bai"):
            try:
                H.write_meta(run_id, {"bai_pending": pend})
            except Exception:
                H.LOG.exception("Không ghi được dấu chờ vào Bài cho %s", run_id)
        for i in range(COMMIT_TRIES):
            try:
                out = hook(base_rid, branch_rid) or {}
                job.committed = True
                return out
            except Exception:
                H.LOG.exception("Không ghi được lần chạy vào Bài (lần %d)", i + 1)
                time.sleep(COMMIT_DELAY * (i + 1))
        return {"commit_error": COMMIT_ERROR}

    def _set(self, job, phase, text, fraction=0.0, detail=""):
        if job.cancel and not job.committed:
            raise Cancelled()
        job.phase, job.phase_text, job.fraction, job.detail = phase, text, fraction, detail

    def _engine(self, job, phase, text, compiled, runs, until, resume=None):
        """Chạy engine một lần; trả về mã thư mục kết quả."""
        args = ["-m", "engine.run", str(compiled), "--snapshots", "data/snapshots", "--until", str(int(until))]
        args += ["--resume", str(resume)] if resume else ["--runs", str(int(runs))]
        out = {}

        def on_line(line):
            job.lines.append(line)
            del job.lines[:-40]
            m = _PROGRESS.search(line)
            if m and until:
                job.fraction = min(0.98, int(m.group(1)) / float(until))
                job.detail = f"Tới tháng {int(m.group(1))} trên {int(until)}"
            o = _OUT.search(line)
            if o:
                out["dir"] = o.group(1).strip()
            if job.cancel:
                raise Cancelled()

        self._set(job, phase, text)
        rc, tail = self.execute(args, on_line, job)
        if job.cancel:
            raise Cancelled()
        if rc != 0:
            H.LOG.warning("engine lỗi (%s): %s", args, "\n".join(tail[-12:]))
            last = next((t for t in reversed(tail) if t.strip()), "")
            raise JobError(GENERIC_RUN_ERROR if (not last or _TECH.search(last) or len(last) > 200) else last)
        if not out.get("dir"):
            raise JobError(GENERIC_RUN_ERROR)
        job.fraction = 1.0
        return Path(out["dir"]).name

    def _run_through(self, job, phase, label, compiled, runs, until, cur=None):
        """Chạy engine tới `until`, tự chạy tiếp qua các điểm dừng (D8) bằng checkpoint; `cur` là lần chạy dở dang có sẵn (nếu có)."""
        n = 0
        while True:
            if cur and (H.run_dir(cur) / "checkpoint.npz").exists() and (H.read_summary(cur) or {}).get("stop_step", 0) < until:
                cur = self._engine(job, phase, f"{label}: đang chạy tiếp", compiled, runs, until, resume=f"runs/{cur}/checkpoint.npz")
            else:
                cur = self._engine(job, phase, f"{label}: đang chạy", compiled, runs, until)
            s = H.read_summary(cur) or {}
            n += 1
            if s.get("stop_reason") not in PAUSE_REASONS or s.get("stop_step", 0) >= until:
                return cur
            if n >= MAX_AUTO_RESUME:
                raise JobError(f"{label} chỉ chạy được tới {H.month_label(s.get('stop_step', 0), (s.get('snapshot') or {}).get('year', 0))}, "
                               "chạy tiếp nhiều lần vẫn dừng.")

    def _work(self, job, p):
        until = int(p["until"])
        # 1. lần chạy để so: không có (nhánh Tái hiện) hoặc đầu Tái hiện có sẵn
        base_rid = None
        if p.get("no_base"):
            pass
        elif p.get("base_run"):
            base_rid = H.check_id(p["base_run"])
        else:
            raise JobError("Chưa có Tái hiện để so, hãy chạy Tái hiện trước.")
        # 2. nhánh
        compiled = p["branch_compiled"]
        branch_rid = None
        resume = None
        if p.get("from_run"):
            resume = f"runs/{H.check_id(p['from_run'])}/checkpoint.npz"
        else:
            cj = H.read_json(H.ROOT / compiled)
            rid = H.expected_run_id(cj, p["snapshot_id"], p["runs"])
            s0 = H.read_summary(rid) if rid else None
            if s0 and (s0.get("stop_step", 0) >= until or (not p.get("no_base") and s0.get("stop_reason") in PAUSE_REASONS)):
                self._set(job, "branch", "Nhánh: dùng lại kết quả có sẵn", 1.0)
                branch_rid = rid
        if branch_rid is None and p.get("no_base"):       # nhánh Tái hiện: chạy liền một mạch tới năm cuối, tự qua điểm dừng
            cj = H.read_json(H.ROOT / compiled)
            rid = H.expected_run_id(cj, p["snapshot_id"], p["runs"])
            branch_rid = self._run_through(job, "branch", "Tái hiện", compiled, p["runs"], until, rid if rid and H.read_summary(rid) else None)
        if branch_rid is None:
            branch_rid = self._engine(job, "branch", "Nhánh: đang chạy", compiled, p["runs"], until, resume=resume)
        # chạy tiếp ngay trong thư mục cũ thì không ghi dòng dõi (một lần chạy không là con của chính nó)
        parent = p.get("from_run") if p.get("from_run") != branch_rid else None
        if parent is None and p.get("fork_run") and p.get("fork_run") != branch_rid:     # nhánh rẽ: ghi cha và tháng rẽ để chuyển dữ liệu dựng lại đúng
            parent = p["fork_run"]
        H.write_meta(branch_rid, {"kind": "branch", "base_run": base_rid, "from_run": parent, "fork_step": p.get("fork_step"),
                                  "compiled": compiled, "yaml": p.get("yaml_path"), "form": p.get("form"),
                                  "created": time.time()})
        s = H.read_summary(branch_rid) or {}
        res = {"base_run": base_rid, "branch_run": branch_rid, "until": until, "snapshot_id": p["snapshot_id"],
               "unused": sorted({H.var_label(u["var"]) for u in s.get("unused_levers", [])}), "paused": None,
               "compare_error": None, "history": bool(p.get("no_base"))}
        res.update(self._commit(job, p, base_rid, branch_rid))
        # 3. so sánh với lần chạy để so (nhánh Tái hiện so với số thật ở phần "So với thực tế", không qua đây)
        if base_rid:
            self._set(job, "compare", "Đang so sánh hai nhánh")
            try:
                H.get_compare(base_rid, branch_rid, force=True)
            except H.UiError as e:
                res["compare_error"] = e.message
        job.fraction = 1.0
        if s.get("stop_reason") in PAUSE_REASONS and s.get("stop_step", 0) < until:
            res["paused"] = pause_info(s, branch_rid)
            job.result = res
            job.state = "paused"
        else:
            job.result = res
            job.state = "done"


def pause_info(summary, run_id):
    """Thông tin điểm dừng của engine (D8) bằng câu tiếng Việt ngắn."""
    step = summary.get("stop_step", 0)
    year = summary.get("snapshot", {}).get("year", 0)
    label = H.month_label(step, year)
    d = summary.get("stop_details") or {}
    reason = summary.get("stop_reason")
    info = {"run_id": run_id, "step": step, "label": label, "reason": reason,
            "min_year": year + step // 12, "min_month": step % 12 + 1}
    if reason == "branch":
        cat, gaz = H.refs()
        names = [gaz.name(x) if x in gaz.nodes else x for x in d.get("provinces", [])]
        p = max(d.get("p12", [0]) or [0])
        info.update({"provinces": names, "probability": p,
                     "text": f"Dừng ở {label}. Xác suất bất ổn trong 12 tháng tới ở {', '.join(names)} khoảng {round(p * 100)}%."})
    else:
        info.update({"text": f"Dừng ở {label}. Kết quả các lần chạy phân tán quá rộng, xa hơn kém tin cậy."})
    return info
