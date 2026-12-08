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
        self.phase = ""              # base | branch | compare
        self.phase_text = "Đang chuẩn bị"
        self.phases = ["base", "branch", "compare"]
        self.fraction = 0.0          # 0-1 trong pha hiện tại
        self.detail = ""
        self.t0 = time.time()
        self.t1 = None
        self.error = None
        self.result = {}
        self.cancel = False
        self.proc = None
        self.lines = []

    def to_dict(self):
        i = self.phases.index(self.phase) if self.phase in self.phases else 0
        done = self.state in ("done", "paused")
        overall = 1.0 if done else min(0.99, (i + self.fraction) / len(self.phases))
        return {"id": self.id, "kind": self.kind, "label": self.label, "state": self.state, "phase": self.phase,
                "text": self.phase_text, "detail": self.detail, "progress": round(overall, 3),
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

    def start(self, params, wait=False):
        """params: snapshot_id, mode, runs, until, branch_compiled, base_compiled(optional), form, yaml, from_run(optional).
        Chỉ cho một lần chạy tại một thời điểm."""
        j = Job("continue" if params.get("from_run") else "run", params.get("label", ""))
        with self.lock:
            if any(x.state == "running" for x in self.jobs.values()):
                raise H.UiError("Đang có một lần chạy khác, hãy đợi nó xong.", 409)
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
    def _set(self, job, phase, text, fraction=0.0, detail=""):
        if job.cancel:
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

    def _ensure_base(self, job, p):
        """Đảm bảo nhánh gốc chạy tới `until`: dùng lại nếu có, chạy tiếp nếu dừng sớm, chạy mới nếu chưa có."""
        snap, runs, until = p["snapshot_id"], p["runs"], p["until"]
        compiled = p["base_compiled"]
        compiled_json = H.read_json(H.ROOT / compiled) if (H.ROOT / compiled).exists() else None
        rid = H.expected_run_id(compiled_json, snap, runs) if compiled_json else None
        summ = H.read_summary(rid) if rid else None
        label = "Nhánh gốc"
        if summ and summ.get("stop_step", 0) >= until:
            self._set(job, "base", f"{label}: dùng lại kết quả có sẵn", 1.0)
            return rid
        n = 0
        cur = rid if summ else None
        while True:
            if cur and (H.run_dir(cur) / "checkpoint.npz").exists() and (H.read_summary(cur) or {}).get("stop_step", 0) < until:
                cur = self._engine(job, "base", f"{label}: đang chạy tiếp", compiled, runs, until,
                                   resume=f"runs/{cur}/checkpoint.npz")
            else:
                cur = self._engine(job, "base", f"{label}: đang chạy", compiled, runs, until)
            s = H.read_summary(cur) or {}
            n += 1
            if s.get("stop_reason") not in PAUSE_REASONS or s.get("stop_step", 0) >= until:
                break
            if n >= MAX_AUTO_RESUME:
                raise JobError(f"Nhánh gốc chỉ chạy được tới {H.month_label(s.get('stop_step', 0), (s.get('snapshot') or {}).get('year', 0))}, "
                               "chạy tiếp nhiều lần vẫn dừng.")
        H.write_meta(cur, {"kind": "base", "compiled": compiled, "created": time.time()})
        return cur

    def _work(self, job, p):
        until = int(p["until"])
        # 1. nhánh gốc
        self._set(job, "base", "Nhánh gốc: đang chuẩn bị")
        base_rid = self._ensure_base(job, p)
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
            if s0 and (s0.get("stop_step", 0) >= until or s0.get("stop_reason") in PAUSE_REASONS):
                self._set(job, "branch", "Nhánh: dùng lại kết quả có sẵn", 1.0)
                branch_rid = rid
        if branch_rid is None:
            branch_rid = self._engine(job, "branch", "Nhánh: đang chạy", compiled, p["runs"], until, resume=resume)
        # chạy tiếp ngay trong thư mục cũ thì không ghi dòng dõi (một lần chạy không là con của chính nó)
        parent = p.get("from_run") if p.get("from_run") != branch_rid else None
        H.write_meta(branch_rid, {"kind": "branch", "base_run": base_rid, "from_run": parent,
                                  "compiled": compiled, "yaml": p.get("yaml_path"), "form": p.get("form"),
                                  "created": time.time()})
        s = H.read_summary(branch_rid) or {}
        res = {"base_run": base_rid, "branch_run": branch_rid, "until": until, "snapshot_id": p["snapshot_id"],
               "unused": sorted({H.var_label(u["var"]) for u in s.get("unused_levers", [])}), "paused": None,
               "compare_error": None}
        # 3. so sánh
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
