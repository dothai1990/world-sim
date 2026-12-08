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
    return v


def api_run(body):
    if MANAGER.busy():
        raise H.UiError("Đang có một lần chạy khác, hãy đợi nó xong.", 409)
    form = body.get("form") or {}
    start = form.get("start") or {}
    try:
        year = int(start.get("year"))
    except (TypeError, ValueError):
        raise H.UiError("Chọn năm bắt đầu.")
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
    if from_run:
        H.check_id(from_run)
        s = check_resume(v["compiled"], from_run)
        if until <= s.get("stop_step", 0):
            raise H.UiError(f"Chọn năm kết thúc sau {H.month_label(s['stop_step'], s['snapshot']['year'])}.")
        if s["snapshot"]["id"] != snap_id:
            raise H.UiError("Nhánh này bắt đầu từ ảnh chụp khác.")
    yp, cp, _ = H.write_inputs(form)
    _, bp, _ = H.write_base_inputs(snap_id, form.get("mode") or "verify")
    rel = lambda p: p.relative_to(H.ROOT).as_posix()  # noqa: E731
    params = {"snapshot_id": snap_id, "mode": form.get("mode") or "verify", "runs": runs, "until": until,
              "branch_compiled": rel(cp), "base_compiled": rel(bp), "form": form, "yaml_path": rel(yp),
              "from_run": from_run, "label": snap_id}
    return {"job": MANAGER.start(params), "yaml_path": rel(yp)}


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
    raise H.UiError("Không thấy trang này.", 404)


def route_post(path, body):
    if path == "/api/validate":
        return api_validate(body)
    if path == "/api/run":
        return api_run(body)
    if path == "/api/job/cancel":
        return MANAGER.cancel(body.get("id", ""))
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
    a = ap.parse_args(argv)
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    mimetypes.add_type("application/javascript", ".js")
    setup_logging()
    try:
        srv = make_server(a.port)
    except OSError:
        print(f"Cổng {a.port} đang bận. Chạy lại với --port <số khác>.")
        return 1
    print(f"Mở http://127.0.0.1:{a.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
