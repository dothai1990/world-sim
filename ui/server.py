#!/usr/bin/env python3
"""Giao diện web World-Sim. Chạy: python ui/server.py [--port 8765]  rồi mở http://127.0.0.1:8765

Chỉ dùng thư viện chuẩn của Python cho máy chủ; engine, bộ biên dịch, so nhánh và chấm điểm chạy bằng python hệ thống.
Lỗi trả về là một câu tiếng Việt; chi tiết kỹ thuật ghi vào ui/server.log.
"""
import argparse
import json
import logging
import math
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers as H  # noqa: E402
import jobs as J  # noqa: E402
import bai as B  # noqa: E402

STATIC = H.UI / "static"
DEFAULT_PORT = 8765
GENERIC = "Máy gặp lỗi, hãy thử lại."
MAX_BODY = 2_000_000
MANAGER = J.JobManager()


def setup_logging():
    h = logging.FileHandler(H.UI / "server.log", encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    H.LOG.addHandler(h)
    H.LOG.setLevel(logging.INFO)


def clean(o):
    """NaN và vô cực không hợp lệ trong JSON: đổi thành null."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


def to_json(o):
    try:
        return json.dumps(o, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except ValueError:
        return json.dumps(clean(o), ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# ---------------------------------------------------------------- các điểm vào API
def check_resume(compiled, from_run):
    """Nhánh nhập thêm chỉ được đổi từ bước dừng trở đi (engine từ chối nếu đổi phần đã chạy)."""
    s = H.read_summary(from_run)
    if s is None:
        raise H.UiError("Không thấy lần chạy cần nhập thêm.", 404)
    step = s.get("stop_step", 0)
    meta = H.read_meta(from_run)
    cp = meta.get("compiled")
    if cp and (H.ROOT / cp).exists():
        def pre(c):
            return sorted(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in c["interventions"] if r["step"] < step)
        if pre(H.read_json(H.ROOT / cp)) != pre(compiled):
            raise H.UiError(f"Chỉ thêm hoặc sửa được từ {H.month_label(step, s['snapshot']['year'])} trở đi.")
    return s


def api_validate(body):
    v = H.validate_form(body.get("form") or {})
    compiled = v.pop("compiled", None)
    if v["ok"] and body.get("from_run"):
        try:
            check_resume(compiled, H.check_id(body["from_run"]))
        except H.UiError as e:
            v["ok"] = False
            v["errors"] = [e.message]
    if v["ok"] and body.get("fork_run"):
        try:
            B.check_inherit(compiled, H.check_id(body["fork_run"]), B._step(body.get("fork_step")) or 0)
        except H.UiError as e:
            v["ok"] = False
            v["errors"] = [e.message]
    return v


def _runs_of(run_id):
    """Số lần chạy trong ensemble của một lần chạy đã xong."""
    return (H.read_summary(run_id) or {}).get("runs")


def _same_as_history(refs, runs):
    """Nhánh phản thực tế mới phải so được với Tái hiện: cùng số lần chạy và cùng mô hình (cùng chuỗi ngẫu nhiên, D16). Từ chối ngay, trước khi chạy."""
    hh = B.history_head(refs)
    if not hh:
        return
    s = H.read_summary(hh) or {}
    n = s.get("runs")
    if n and n != runs:
        raise H.UiError(f"Nhánh mới giữ nguyên số lần chạy của Tái hiện ({n} lần).")
    if s.get("model_fingerprint") != H.fingerprint():
        raise H.UiError(B.STALE_HISTORY_MSG)


def run_target(body, snap_id, year, runs, until):
    """Phần Bài của yêu cầu chạy: kiểm tra `bai`, `branch` (nhập thêm trên nhánh có sẵn) hoặc nhánh mới (`branch_name`,
    `fork_run`, `fork_step`, `from_branch`). `runs` và `until` (tháng) là số lần chạy và điểm dừng người dùng chọn.
    Trả về dict {bai, branch, new_branch, from_run, fork_run, fork_step, parent_name, pending} (`parent_name`: tên nhánh cha để đặt tên tự động).

    Quy tắc để nhánh con trùng bit với cha tới tháng rẽ (D16): nhánh rẽ phải có đúng số lần chạy của cha, kết thúc sau tháng rẽ,
    rẽ trong khoảng cha đã chạy, và `from_branch` phải là nhánh sở hữu lần chạy cha. Nhập thêm chỉ nối tiếp đầu nhánh."""
    bai_id = body.get("bai")
    bai, refs = B._load(bai_id)
    if bai.get("archived"):
        raise H.UiError("Bài này chỉ để xem.")
    if bai.get("start_year") != year or bai.get("snapshots", {}).get(snap_id.split("@")[0]) != snap_id:
        raise H.UiError("Bài này bắt đầu từ nơi hoặc năm khác.")
    commits = B.commits_by_branch(bai_id, refs)
    dev = B.check_dev(body.get("dev") is True)
    branch, from_run = body.get("branch"), body.get("from_run")
    new_branch, parent_name = None, None
    if branch:
        b = B._branch(refs, branch)
        if branch == refs["main"]:
            raise H.UiError("Lịch sử không nhập thêm được.")
        B.check_fork_allowed(bai, refs, commits, branch, dev, extend=True)
        if not from_run or from_run != b.get("head"):
            raise H.UiError("Nhập thêm cần bắt đầu từ lần chạy mới nhất của nhánh.")
        n = _runs_of(from_run)
        if n and n != runs:
            raise H.UiError(f"Nhập thêm giữ nguyên số lần chạy của nhánh ({n} lần).")
    else:
        fork_run, fork_step = body.get("fork_run"), B._step(body.get("fork_step"))
        parent = body.get("from_branch")
        if parent:
            B._branch(refs, parent)
        if fork_run:
            B._run_exists(fork_run)
            if fork_run not in B.known_runs(bai_id, refs, commits):
                raise H.UiError("Lần chạy này không thuộc Bài.")
            if parent and fork_run not in commits.get(parent, []):
                raise H.UiError("Nhánh đã chọn không chứa lần chạy này.")
            s = H.read_summary(fork_run) or {}
            if fork_step is not None and fork_step > s.get("stop_step", 0):
                raise H.UiError("Chọn tháng trong khoảng nhánh cha đã chạy.")
            n = s.get("runs")
            if n and n != runs:
                raise H.UiError(f"Nhánh rẽ giữ nguyên số lần chạy của nhánh cha ({n} lần).")
            if until <= (fork_step or 0):
                raise H.UiError(f"Chọn năm kết thúc sau {H.month_label(fork_step or 0, year)}.")
        elif fork_step is not None:
            raise H.UiError("Chọn nhánh để rẽ.")
        if from_run:
            if from_run not in B.known_runs(bai_id, refs, commits):
                raise H.UiError("Lần chạy này không thuộc Bài.")
            if not fork_run and parent and from_run not in commits.get(parent, []):
                raise H.UiError(B.NOT_IN_BRANCH_MSG)               # lần chạy phải là commit của nhánh cha đã chọn
        anchor = fork_run or from_run
        gate_parent = parent or (B._owner(refs, commits, anchor) if anchor else None) or refs["main"]
        B.check_fork_allowed(bai, refs, commits, gate_parent, dev)
        _same_as_history(refs, runs)
        new_branch = {"name": (body.get("branch_name") or "").strip() or None, "fork_run": fork_run, "fork_step": fork_step, "parent": parent}
        gp = refs["branches"][gate_parent]
        parent_name = None if gate_parent in (refs["main"], refs.get("history_branch")) else gp["name"]
    return {"bai": bai_id, "branch": branch, "new_branch": new_branch, "from_run": from_run, "parent_name": parent_name if not branch else None,
            "fork_run": (new_branch or {}).get("fork_run"), "fork_step": (new_branch or {}).get("fork_step"),
            "base_run": B.history_head(refs) or (B._branch(refs, branch).get("base") if branch else None),
            "pending": {"bai": bai_id, "branch": branch}}


def make_hook(t):
    """Hàm ghi lần chạy vào Bài khi lần chạy xong. t["role"] "history" (nhánh Tái hiện, chỉ có branch_rid; `t["replace"]`: thay nhánh Tái hiện đang có)
    hoặc không có (nhánh thường: so với base_rid = đầu Tái hiện)."""
    def hook(base_rid, branch_rid):
        if t.get("role") == "history":
            with B.locked():
                return B.commit_run(t["bai"], branch_rid, new_branch={"role": "history", "replace": bool(t.get("replace"))})
        nb = t["new_branch"]
        if nb is not None and not nb.get("name") and branch_rid:
            s = H.read_summary(branch_rid) or {}
            nb["name"] = B._short(H.run_desc(s, H.read_meta(branch_rid)))
        with B.locked():
            return B.commit_run(t["bai"], branch_rid, base_run=base_rid, branch=t["branch"], new_branch=nb,
                                expect_head=t.get("from_run") if t["branch"] else None)
    return hook


def _rel(p):
    return p.relative_to(H.ROOT).as_posix()


def history_params(t, region, year, snap_id, runs, until_year, mode):
    """Tham số lần chạy cho nhánh Tái hiện: start snapshot + mọi số thật (B.history_form), R giữ như người dùng chọn, chạy tới `until_year`.
    `t` là dict {"bai": id|None, "role": "history"} dùng chung với hook (id có thể chỉ biết sau khi tạo Bài)."""
    form = B.history_form(region, year, until_year, mode)
    if form["rows"]:
        yp, cp, _ = H.write_inputs(form)
        compiled, yaml_path = _rel(cp), _rel(yp)
    else:                                              # vùng chưa có số thật nào: nhánh chạy như không nhập gì
        _, bp, _ = H.write_base_inputs(snap_id, mode)
        compiled, yaml_path = _rel(bp), None
    pend = {"bai": t["bai"], "branch": None, "role": "history"}
    return {"snapshot_id": snap_id, "mode": mode, "runs": runs, "until": (until_year - year + 1) * 12, "branch_compiled": compiled,
            "form": form, "yaml_path": yaml_path, "no_base": True, "label": snap_id, "on_commit": make_hook(t), "pending": pend}, pend


def _runs_and_until(body, year):
    try:
        runs = int(body.get("runs") or 30)
    except (TypeError, ValueError):
        raise H.UiError("Số lần chạy cần là số.")
    if not 2 <= runs <= 200:
        raise H.UiError("Số lần chạy từ 2 đến 200.")
    try:
        until_year = int(body.get("until_year") or H.MAX_YEAR)
    except (TypeError, ValueError):
        raise H.UiError("Năm kết thúc cần là số.")
    if not year <= until_year <= H.MAX_YEAR:
        raise H.UiError(f"Năm kết thúc từ {year} đến {H.MAX_YEAR}.")
    return runs, until_year


def api_bai_create(body):
    """Tạo Bài (main = số thật, không chạy gì) rồi tự chạy nhánh "Tái hiện": ảnh chụp bắt đầu + số thật làm đầu vào, R mặc định của giao diện,
    chạy tới năm cuối máy chạy được. Kiểm tra hết trước (số lần chạy, năm, tên, nơi, chỗ chạy); Bài chỉ được tạo khi lần chạy đã có chỗ."""
    name, year, snap_id, mode = B.check_create(body.get("name"), body.get("region"), body.get("year"), body.get("mode") or "verify",
                                               body.get("pack"), body.get("targets"))
    runs, until_year = _runs_and_until(body, year)
    if MANAGER.busy():
        raise H.UiError("Đang có một lần chạy khác, hãy đợi nó xong.", 409)
    t = {"bai": None, "role": "history"}
    params, pend = history_params(t, body.get("region"), year, snap_id, runs, until_year, mode)
    made = {}

    def create():
        made.update(B.create_bai(name, body.get("region"), year, mode, body.get("pack"), body.get("targets")))
        t["bai"] = pend["bai"] = made["id"]

    jid = MANAGER.start(params, before=create)
    return {"job": jid, "bai": made["id"]}


def _bai_for_role_job(bai_id):
    bai, refs = B._load(bai_id)
    if bai.get("archived"):
        raise H.UiError("Bài này chỉ để xem.")
    region = bai["scope"][0]
    return bai, refs, region, bai["snapshots"].get(region) or f"{region}@{bai['start_year']}"


def api_bai_history(bai_id, body):
    """Chạy nhánh Tái hiện cho Bài chưa có (Bài chuyển từ dữ liệu cũ). Có `replace: true` thì chạy lại một lần mới (số lần chạy mặc định của giao diện,
    tới năm cuối máy chạy được): chạy xong thì nó thành Tái hiện, nhánh cũ ở lại thành nhánh thường "Tái hiện (cũ)"."""
    bai, refs, region, snap_id = _bai_for_role_job(bai_id)
    replace = body.get("replace") is True
    if refs.get("history_branch") in refs["branches"] and not replace:
        raise H.UiError("Bài này đã có Tái hiện.")
    runs, until_year = _runs_and_until(body, bai["start_year"])
    if MANAGER.busy():
        raise H.UiError("Đang có một lần chạy khác, hãy đợi nó xong.", 409)
    params, _ = history_params({"bai": bai_id, "role": "history", "replace": replace}, region, bai["start_year"], snap_id, runs, until_year,
                               bai.get("mode") or "verify")
    return {"job": MANAGER.start(params), "bai": bai_id}


def api_bai_post(parts, body):
    """POST /api/bai/<id>/<việc>: branch, rename, hide, unhide, delete_ref, history."""
    bai_id, act = parts[0], parts[1]
    B.check_bai_id(bai_id)
    if act == "history":
        return api_bai_history(bai_id, body)
    if act == "branch":
        bai, refs = B._load(bai_id)
        commits = B.commits_by_branch(bai_id, refs)
        parent = body.get("from_branch") or None
        if parent is None and body.get("from_run"):
            parent = B._owner(refs, commits, body.get("from_run"))
        B.check_fork_allowed(bai, refs, commits, parent or B.history_branch_id(refs) or refs["main"], body.get("dev") is True)
        return B.create_branch(bai_id, body.get("name"), body.get("from_run") or None, body.get("fork_step"), body.get("from_branch") or None)
    if act == "rename":
        return B.rename(bai_id, body.get("name"), body.get("branch") or None)
    if act == "hide":
        return B.hide(bai_id, body.get("branch"))
    if act == "unhide":
        return B.unhide(bai_id, body.get("branch"))
    if act == "delete_ref":
        return B.delete_ref(bai_id, body.get("branch"), body.get("confirm") is True)
    raise H.UiError("Không thấy trang này.", 404)


def api_run(body):
    if not body.get("bai"):
        raise H.UiError("Hãy mở một Bài trước khi chạy.")
    if MANAGER.busy():
        raise H.UiError("Đang có một lần chạy khác, hãy đợi nó xong.", 409)
    form = body.get("form") or {}
    start = form.get("start") or {}
    try:
        year = int(start.get("year"))
    except (TypeError, ValueError):
        raise H.UiError("Chọn năm bắt đầu.")
    if year > H.MAX_YEAR:
        raise H.UiError(H.start_year_message())
    snap_id = f"{start.get('region')}@{year}"
    H.snapshot_info(snap_id)
    try:
        runs = int(body.get("runs") or 30)
        until_year = int(body.get("until_year") or min(year + 9, H.MAX_YEAR))
    except (TypeError, ValueError):
        raise H.UiError("Số lần chạy và năm kết thúc cần là số.")
    if not 2 <= runs <= 200:
        raise H.UiError("Số lần chạy từ 2 đến 200.")
    if not year <= until_year <= H.MAX_YEAR:
        raise H.UiError(f"Năm kết thúc từ {year} đến {H.MAX_YEAR}.")
    until = (until_year - year + 1) * 12
    v = H.validate_form(form)
    if not v["ok"]:
        raise H.UiError(v["errors"][0] if v["errors"] else "Chưa biên dịch được.")
    if not v["compiled"]["interventions"]:
        raise H.UiError("Thêm ít nhất một dòng.")
    from_run = body.get("from_run")
    t = run_target(body, snap_id, year, runs, until)
    if t["new_branch"] is not None and not t["new_branch"].get("name"):        # tên tự đặt (SPEC D18c): "Nếu <thay đổi đầu tiên> · từ <năm>"
        t["new_branch"]["name"] = B.auto_branch_name(v["compiled"], year, t["fork_step"], t.get("parent_name"))
    if t["fork_run"]:                                  # rẽ nhánh: giữ nguyên mọi dòng của cha trước tháng rẽ
        B.check_inherit(v["compiled"], t["fork_run"], t["fork_step"] or 0)
    if from_run:
        H.check_id(from_run)
        s = check_resume(v["compiled"], from_run)
        if until <= s.get("stop_step", 0):
            raise H.UiError(f"Chọn năm kết thúc sau {H.month_label(s['stop_step'], s['snapshot']['year'])}.")
        if s["snapshot"]["id"] != snap_id:
            raise H.UiError("Nhánh này bắt đầu từ nơi hoặc năm khác.")
    form["history"] = H.history_flag(form, until_year)      # nhãn "Theo lịch sử" chỉ giữ khi các dòng số thật còn nguyên
    yp, cp, _ = H.write_inputs(form)
    rel = lambda p: p.relative_to(H.ROOT).as_posix()  # noqa: E731
    params = {"snapshot_id": snap_id, "mode": form.get("mode") or "verify", "runs": runs, "until": until,
              "branch_compiled": rel(cp), "form": form, "yaml_path": rel(yp), "from_run": from_run, "label": snap_id,
              "on_commit": make_hook(t), "pending": t["pending"], "fork_run": t["fork_run"], "fork_step": t["fork_step"]}
    if t.get("base_run"):
        params["base_run"] = t["base_run"]                   # so với đầu Tái hiện (cùng mô hình, cùng chuỗi ngẫu nhiên)
    return {"job": MANAGER.start(params), "yaml_path": rel(yp), "bai": t["bai"]}


def q1(q, k, default=None):
    v = q.get(k)
    return v[0] if v else default


def qint(q, k, default=None):
    v = q1(q, k)
    if v in (None, ""):
        return default
    try:
        return int(v)
    except ValueError:
        raise H.UiError("Giá trị gửi lên cần là số nguyên.")


def route_get(path, q):
    if path == "/api/catalog":
        return H.catalog_api()
    if path == "/api/snapshots":
        return H.list_snapshots()
    if path == "/api/search":
        kinds = [k for k in (q1(q, "kinds") or "").split(",") if k] or None
        limit = max(1, min(50, qint(q, "limit", 12)))
        return {"items": H.search_places(q1(q, "q", ""), kinds, qint(q, "year"), limit)}
    if path == "/api/cells":
        return H.snapshot_cells(q1(q, "snapshot", ""))
    if path == "/api/globe/ethnic_cells":
        return H.globe_ethnic_cells(qint(q, "id", -1))
    if path == "/api/history_inputs":
        return H.history_inputs(q1(q, "region", ""), qint(q, "year"), qint(q, "until"))
    if path == "/api/base_params":
        return H.base_params(q1(q, "snapshot", ""))
    if path == "/api/status":
        return H.get_status(q1(q, "snapshot", ""), qint(q, "runs"))
    if path == "/api/runs":
        return {"runs": H.list_runs()}
    if path == "/api/compare":
        return H.get_compare(q1(q, "base", ""), q1(q, "branch", ""))
    if path == "/api/map":
        return H.get_map(q1(q, "base", ""), q1(q, "branch", ""), q1(q, "var"))
    if path == "/api/series":
        return H.get_series(q1(q, "run", ""), q1(q, "var", ""), q1(q, "level", "region"), q1(q, "unit"))
    if path == "/api/score":
        return H.get_score(q1(q, "run", ""))
    if path == "/api/job":
        return MANAGER.get(q1(q, "id", ""))
    if path == "/api/config":
        return {"dev": B.DEV}
    if path == "/api/pass":
        pack, region = B.RD.check_names(q1(q, "pack", ""), q1(q, "region", ""))
        return B.RD.read_pass(pack, region, B.default_targets())
    if path == "/api/bai":
        return B.list_bai()
    if path.startswith("/api/bai/"):
        parts = path[len("/api/bai/"):].split("/")
        if len(parts) == 1:
            return B.get_bai(parts[0])
        if len(parts) == 2 and parts[1] == "fork":
            return B.fork_info(parts[0], q1(q, "branch", ""), qint(q, "step"), q1(q, "dev") in ("1", "true"))
        if len(parts) == 2 and parts[1] == "main":
            return B.main_data(parts[0])
    raise H.UiError("Không thấy trang này.", 404)


def route_post(path, body):
    if path == "/api/validate":
        return api_validate(body)
    if path == "/api/run":
        return api_run(body)
    if path == "/api/job/cancel":
        return MANAGER.cancel(body.get("id", ""))
    if path == "/api/bai":
        return api_bai_create(body)
    if path.startswith("/api/bai/"):
        parts = path[len("/api/bai/"):].split("/")
        if len(parts) == 2:
            return api_bai_post(parts, body)
    raise H.UiError("Không thấy trang này.", 404)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "WorldSimUI"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, data, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, status, obj):
        self._send(status, to_json(obj))

    def _allowed(self):
        """Chỉ nhận yêu cầu gửi tới 127.0.0.1 hoặc localhost đúng cổng, và (nếu có Origin) cũng từ đúng nơi đó."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if (self.headers.get("Host") or "").lower() not in hosts:
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() not in {f"http://{h}" for h in hosts}:
            return False
        return True

    def _handle_api(self, fn):
        try:
            self._json(200, fn())
        except H.UiError as e:
            self._json(e.status, {"error": e.message})
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception:
            H.LOG.exception("Lỗi khi xử lý %s", self.path)
            self._json(500, {"error": GENERIC})

    def do_GET(self):
        if not self._allowed():
            return self._json(403, {"error": "Yêu cầu này không được nhận."})
        u = urlparse(self.path)
        if u.path.startswith("/api/"):
            q = parse_qs(u.query)
            return self._handle_api(lambda: route_get(u.path, q))
        self._static(u.path)

    do_HEAD = do_GET

    def do_POST(self):
        # đọc hết phần thân trước khi trả lời, kể cả khi từ chối, để kết nối không bị ngắt giữa chừng
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            self.close_connection = True
            return self._json(413, {"error": "Dữ liệu gửi lên quá lớn."})
        raw = self.rfile.read(n) if n else b""
        if not self._allowed():
            return self._json(403, {"error": "Yêu cầu này không được nhận."})
        u = urlparse(self.path)
        if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
            return self._json(415, {"error": "Dữ liệu gửi lên cần ở dạng JSON."})
        try:
            body = json.loads(raw.decode("utf-8") or "{}") if raw else {}
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._json(400, {"error": "Không đọc được dữ liệu gửi lên."})
        if not u.path.startswith("/api/"):
            return self._json(404, {"error": "Không thấy trang này."})
        self._handle_api(lambda: route_post(u.path, body))

    def _static(self, path):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        p = (STATIC / rel).resolve()
        try:
            p.relative_to(STATIC.resolve())
        except ValueError:
            return self._send(404, "Không thấy trang này.".encode("utf-8"), "text/plain; charset=utf-8")
        if not p.is_file():
            return self._send(404, "Không thấy trang này.".encode("utf-8"), "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, p.read_bytes(), ctype)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False      # trên Windows, bật cái này cho phép hai máy chủ cùng nghe một cổng


def make_server(port=DEFAULT_PORT):
    return Server(("127.0.0.1", port), Handler)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Giao diện web World-Sim")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--dev", action="store_true", help="chế độ phát triển: giao diện có công tắc cho rẽ nhánh khi mô hình chưa pass (mọi số hiện kèm dấu \"mô hình chưa pass\")")
    a = ap.parse_args(argv)
    B.DEV = bool(a.dev)
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    mimetypes.add_type("application/javascript", ".js")
    setup_logging()
    try:
        sm = B.migrate()
        H.LOG.info("Chuyển dữ liệu cũ vào Bài: %s", sm)
    except Exception:
        H.LOG.exception("Không chuyển được dữ liệu cũ vào Bài")
    try:
        srv = make_server(a.port)
    except OSError:
        print(f"Cổng {a.port} đang bận. Chạy lại với --port <số khác>.")
        return 1
    print(f"Mở http://127.0.0.1:{a.port}" + (" (chế độ phát triển)" if B.DEV else ""))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
