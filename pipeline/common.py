"""Hàm dùng chung: đường dẫn, ghi nguyên tử, dấu hoàn tất, tải file có kiểm tra dung lượng."""
from __future__ import annotations

import datetime as _dt
import hashlib
import io
import json
import os
import sys
import time
import zipfile_deflate64 as zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
REF = ROOT / "data" / "ref"
SNAP = ROOT / "data" / "snapshots"
TRUTH = ROOT / "data" / "truth"
STATE = ROOT / "data" / ".state"  # dấu hoàn tất cho các bước dựng (không phải dữ liệu)
SEALED = ROOT / "data" / "sealed"  # số thật 2010-2019: chỉ calibration/peek.py được đọc (xem data/sealed/README.md)
SEALED_WORK = SEALED / ".work"     # bản nháp trung gian của số niêm phong (đặc trưng theo ô năm >= 2010), dựng lại được

REGION = "REG.TAY_NGUYEN"
SEAL_FIRST = 2010                        # năm đầu tiên bị niêm phong (cửa sổ kiểm tra mù 2010-2019)
SEAL_LAST = 2019
YEARS = list(range(1990, SEAL_FIRST + 1))  # ảnh chụp @1990..@2010 (@2010 chỉ dùng dữ liệu tới 2009)
TRAIN_LAST = SEAL_FIRST - 1              # năm cuối của số thật huấn luyện (truth)
SEAL_YEARS = list(range(SEAL_FIRST, SEAL_LAST + 1))
BBOX = (107.2, 10.9, 109.0, 15.5)  # lon_min, lat_min, lon_max, lat_max (gần đúng, để cắt dữ liệu)

UA = "world-sim-pipeline/0.1 (open-data research; no login)"
MAX_FILE_BYTES = 3 * 1024**3
MAX_TOTAL_BYTES = 15 * 1024**3


for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def say(msg: str) -> None:
    """Thông báo ngắn tiếng Việt cho người dùng."""
    print(msg, flush=True)


def fail(msg: str) -> "None":
    """Lỗi: một câu nói rõ phải làm gì."""
    print(msg, file=sys.stderr, flush=True)
    raise SystemExit(1)


# ---------- ghi nguyên tử ----------
def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: Path, obj) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def atomic_parquet(df, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, path)


def atomic_csv(df, path: Path, **kw) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n", **kw)
    os.replace(tmp, path)


# ---------- dấu hoàn tất ----------
def done_path(name: str) -> Path:
    return STATE / (name.replace("/", "_").replace("@", "_") + ".done")


def is_done(name: str) -> bool:
    return done_path(name).exists()


def mark_done(name: str, info: dict | None = None) -> None:
    atomic_write_json(done_path(name), {"unit": name, "at": now_iso(), **(info or {})})


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- băm ----------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- tải ----------
def http_get():
    import requests

    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    return s


def head_size(session, url: str) -> int | None:
    """Dung lượng theo HEAD; None nếu máy chủ không báo."""
    r = session.head(url, allow_redirects=True, timeout=60)
    r.raise_for_status()
    cl = r.headers.get("Content-Length")
    return int(cl) if cl else None


def download_file(session, url: str, dest: Path, *, expected: int | None = None, cap: int = MAX_FILE_BYTES) -> int:
    """Tải về dest (ghi .part rồi đổi tên; tiếp tục được nếu máy chủ cho Range). Trả về số byte."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    for attempt in range(4):
        try:
            with session.get(url, headers=headers, stream=True, timeout=120, allow_redirects=True) as r:
                if r.status_code == 416:  # đã đủ
                    break
                r.raise_for_status()
                mode = "ab"
                if have and r.status_code != 206:
                    mode, have = "wb", 0
                total_hint = expected
                with open(part, mode) as f:
                    got = have
                    for chunk in r.iter_content(1 << 20):
                        if not chunk:
                            continue
                        got += len(chunk)
                        if got > cap:
                            raise RuntimeError("file vượt giới hạn")
                        f.write(chunk)
                if total_hint is not None and got != total_hint:
                    raise IOError(f"thiếu byte: {got}/{total_hint}")
            break
        except RuntimeError:
            part.unlink(missing_ok=True)
            raise
        except Exception:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
            have = part.stat().st_size if part.exists() else 0
            headers = {"Range": f"bytes={have}-"} if have else {}
    os.replace(part, dest)
    return dest.stat().st_size


class RangeFile(io.RawIOBase):
    """File từ xa đọc bằng HTTP Range (để lấy từng phần tử trong zip lớn mà không tải cả file)."""

    def __init__(self, session, url: str):
        r = session.get(url, headers={"Range": "bytes=0-0"}, stream=True, timeout=60, allow_redirects=True)
        r.raise_for_status()
        if r.status_code != 206:
            raise IOError("máy chủ không hỗ trợ tải từng phần")
        self.size = int(r.headers["Content-Range"].split("/")[-1])
        self.url = r.url  # địa chỉ sau chuyển hướng (có thể hết hạn)
        r.close()
        self.s = session
        self.pos = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else (self.pos + off if whence == 1 else self.size + off)
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        if n <= 0:
            return b""
        end = self.pos + n - 1
        for attempt in range(4):
            try:
                r = self.s.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=120)
                r.raise_for_status()
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(3)
        data = r.content
        self.pos += len(data)
        return data

    def readinto(self, b):
        d = self.read(len(b))
        b[: len(d)] = d
        return len(d)


def zip_members(rf: RangeFile) -> list[zipfile.ZipInfo]:
    with zipfile.ZipFile(rf) as z:
        return z.infolist()
