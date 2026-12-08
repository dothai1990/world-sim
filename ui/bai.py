"""Bài và nhánh theo Git (docs/BAI.md hợp đồng, docs/BAI-UI.md chi tiết dựng lại).

Lưu trữ: bai/<bai_id>/{bai.json, refs.json, log.jsonl}. Lần chạy vẫn ở runs/ (kho chung theo mã băm), Bài chỉ giữ ref và nhật ký.
Mọi file JSON ghi nguyên tử (file tạm tên riêng rồi đổi tên); log.jsonl chỉ ghi thêm. Không bao giờ xoá hay sửa runs/.
Mọi thao tác ghi (và đọc refs để ghi) nằm trong `locked()`: khoá luồng cộng khoá file bai/.lock (tạo kiểu O_EXCL, khoá bỏ quên quá
STALE_LOCK giây thì bị phá), nên máy chủ và `python -m ui.bai migrate` chạy cùng lúc không đè nhau.

    python -m ui.bai migrate     chuyển các lần chạy cũ vào Bài (chạy lại cũng ra như cũ) và nâng Bài cũ lên bản 0.2 (main = Lịch sử)
"""
import hashlib
import io
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helpers as H  # noqa: E402
import realdata as RD  # noqa: E402

LOG = logging.getLogger("wsim.ui")
SCHEMA = "wsim-bai/0.3"
SCHEMA_V1 = "wsim-bai/0.1"
BAI_ROOT = Path(os.environ.get("WSIM_BAI_ROOT") or (H.ROOT / "bai"))      # đổi được: thử nghiệm dùng thư mục tạm
RUNMETA_DIR = H.UI / "runmeta"
MAIN = "main"
MAIN_NAME = "Lịch sử"                       # `main` = dòng số thật, không phải một lần chạy (SPEC D18a, D18c); get_bai luôn trả tên này
HISTORY_NAME = "Tái hiện"                   # nhánh đầu tiên rẽ từ main: nạp số thật làm đầu vào (SPEC D18b, D18c)
OLD_HISTORY_SUFFIX = " (cũ)"                # nhánh Tái hiện bị thay khi chạy lại
SEP = " › "                                 # ngăn các đoạn của tên nhánh lồng nhau: "<tên cha> › <thay đổi> · từ <năm>"
LEGACY_HISTORY_NAME = "Mô phỏng lịch sử"    # tên cũ của nhánh Tái hiện (trước D18c): migrate đổi tên
LEGACY_HIDE_PREFIXES = ("Không nhập gì", "Gốc (lần chạy khác)")     # SPEC D18c: bỏ khái niệm "Không nhập gì"; nhánh mang tên cũ thành nhánh thường đã ẩn
LEGACY_BASE_NAME = "Không nhập gì"
LEGACY_OTHER_BASE_NAME = "Không nhập gì (lần chạy khác)"
LEGACY_COMPARE_MSG = "Nhánh cũ, không so được với Tái hiện."
CHECK_NAME = "Kiểm chứng"
NO_INPUT_MSG = "Nhánh này chưa rẽ nhánh được vì thiếu dữ liệu nhập."
BLOCKED_REASON = "Thiếu dữ liệu nhập"
DEFAULT_PACK = "tay-nguyen-ca-phe"
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
OPS = ("create_bai", "create_branch", "commit", "rename", "hide", "unhide", "delete_ref", "migrate_v2")
ROLE_NAME = {"history": HISTORY_NAME}
ROLE_KEY = {"history": "history_branch"}       # khoá trong refs.json trỏ tới nhánh có vai trò
DEV = False                                 # bật bằng `python ui/server.py --dev` (SPEC D18b mục 8); chỉ máy chủ quyết định, không tin yêu cầu
NO_FORK_MSG = "Chỉ rẽ nhánh được từ Tái hiện."
NO_EXTEND_MSG = "Chỉ nhập thêm được trên nhánh rẽ từ Tái hiện."
NOT_IN_BRANCH_MSG = "Nhánh đã chọn không chứa lần chạy này."
NO_BASE_MSG = "Không so được: chưa có mốc để so."
STALE_HISTORY_MSG = "Mô hình đã đổi từ lúc chạy Tái hiện, hãy chạy lại."
_LOCK = threading.RLock()
STALE_LOCK = 120.0                          # giây: khoá file cũ hơn mức này coi là của tiến trình đã chết
LOCK_WAIT = 60.0                            # giây chờ khoá trước khi báo bận
_depth = 0                                  # số lần vào locked() lồng nhau (chỉ đổi khi đang giữ _LOCK)


def _lock_path():
    return BAI_ROOT / ".lock"


@contextmanager
def locked():
    """Khoá ghi Bài: RLock trong tiến trình + file bai/.lock giữa các tiến trình. Vào lồng nhau được."""
    global _depth
    with _LOCK:
        if _depth == 0:
            _acquire_file_lock()
        _depth += 1
        try:
            yield
        finally:
            _depth -= 1
            if _depth == 0:
                try:
                    _lock_path().unlink()
                except OSError:
                    pass


def _acquire_file_lock():
    p = _lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    while True:
        try:
            fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, f"{os.getpid()} {time.time():.0f}".encode("ascii"))
            finally:
                os.close(fd)
            return
        except FileExistsError:
            pass
        except PermissionError:                  # Windows: file đang bị xoá dở
            pass
        try:
            if time.time() - p.stat().st_mtime > STALE_LOCK:
                LOG.warning("Phá khoá bỏ quên %s", p)
                p.unlink()
                continue
        except OSError:
            continue
        if time.time() - t0 > LOCK_WAIT:
            raise H.UiError("Bài đang được máy khác ghi, hãy thử lại sau ít giây.", 409)
        time.sleep(0.05)


# ---------------------------------------------------------------- mã và tên
def slugify(text, maxlen=40):
    """Chữ không dấu, thường, nối bằng gạch ngang; rỗng thì 'bai'."""
    s = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "d")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:maxlen].strip("-")
    return s or "bai"


def check_bai_id(s):
    if not isinstance(s, str) or len(s) > 90 or not SLUG_RE.match(s):
        raise H.UiError("Không thấy Bài này.", 404)
    return s


def check_branch_id(s):
    if not isinstance(s, str) or len(s) > 90 or not SLUG_RE.match(s):
        raise H.UiError("Không thấy nhánh này.", 404)
    return s


def clean_name(name, what="Bài"):
    t = " ".join(str(name or "").split())
    if not t or len(t) > 80 or any(unicodedata.category(c) == "Cc" for c in t):
        raise H.UiError(f"Đặt tên {what} từ 1 đến 80 ký tự.")
    return t


def bai_dir(bai_id):
    d = (BAI_ROOT / check_bai_id(bai_id)).resolve()
    try:
        d.relative_to(BAI_ROOT.resolve())
    except ValueError:
        raise H.UiError("Không thấy Bài này.", 404)
    return d


def _short(text, n=60):
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- đọc và ghi
def _paths(bai_id):
    d = bai_dir(bai_id)
    return d / "bai.json", d / "refs.json", d / "log.jsonl"


def default_targets():
    """Các chỉ số mặc định theo dõi: đúng danh sách giao diện đang dùng, đọc từ compare/indicators.yaml (không chép lại)."""
    import yaml
    d = yaml.safe_load((H.ROOT / "compare" / "indicators.yaml").read_text(encoding="utf-8"))
    return [i["var"] for i in d["indicators"]]


def _load(bai_id):
    pb, pr, _ = _paths(bai_id)
    if not pb.exists() or not pr.exists():
        raise H.UiError("Không thấy Bài này.", 404)
    with locked():                              # đọc cũng qua khoá để không thấy bai.json và refs.json lệch nhau giữa hai lần ghi
        bai = H.read_json_retry(pb)
        refs = H.read_json_retry(pr)
    if "pack" not in bai:                       # Bài cũ chưa có: trả mặc định (không ghi lại)
        bai["pack"] = DEFAULT_PACK
    if "targets" not in bai:
        bai["targets"] = default_targets()
    refs.setdefault("history_branch", None)         # Bài bản 0.1 chưa chuyển: đọc ra như chưa có nhánh vai trò (không ghi lại)
    return bai, refs


def read_log(bai_id):
    out = []
    p = _paths(bai_id)[2]
    if p.exists():
        with io.open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        LOG.warning("Dòng log hỏng ở %s", p)
    return out


def _log(bai_id, op, branch=None, run=None, detail=None, ts=None):
    assert op in OPS
    p = _paths(bai_id)[2]
    p.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": round(ts if ts is not None else time.time(), 3), "op": op, "branch": branch, "run": run, "detail": detail or {}}
    with io.open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _save(bai_id, bai=None, refs=None):
    pb, pr, _ = _paths(bai_id)
    if bai is not None:
        H.write_json_atomic(pb, bai)
    if refs is not None:
        H.write_json_atomic(pr, refs)


def add_to_runmeta(run_id, bai_id):
    """Thêm bai_id vào danh sách `bai` trong ui/runmeta/<run_id>.json để tra ngược (tạo file nếu chưa có)."""
    if not run_id:
        return
    H.check_id(run_id)
    p = RUNMETA_DIR / f"{run_id}.json"
    with locked():
        m = {}
        if p.exists():
            try:
                m = H.read_json_retry(p)
            except (OSError, ValueError):
                m = {}
        lst = m.get("bai") if isinstance(m.get("bai"), list) else []
        if bai_id not in lst or "bai_pending" in m:
            m["bai"] = lst if bai_id in lst else lst + [bai_id]
            m.pop("bai_pending", None)              # đã ghi vào Bài: bỏ dấu "đang chờ ghi"
            H.write_json_atomic(p, m)


def _new_refs():
    """refs bản 0.3: `main` là dòng Lịch sử (kind "history", không có lần chạy); `history_branch` trỏ tới nhánh Tái hiện."""
    return {"branches": {MAIN: {"name": MAIN_NAME, "kind": "history", "head": None, "base": None, "fork_run": None, "fork_step": None,
                                "parent": None, "created": None, "hidden": False}}, "main": MAIN, "history_branch": None}


def _unique_branch_id(refs, name):
    base = slugify(name, 40)
    if base != MAIN and base not in refs["branches"]:
        return base
    n = 2
    while f"{base}-{n}" in refs["branches"]:
        n += 1
    return f"{base}-{n}"


def _unique_name(refs, name):
    """Tên nhánh không trùng (không phân biệt hoa thường); trùng thì thêm (2), (3)."""
    taken = {b["name"].casefold() for b in refs["branches"].values()}
    if name.casefold() not in taken:
        return name
    n = 2
    while f"{name} ({n})".casefold() in taken:
        n += 1
    return f"{name} ({n})"


def auto_branch_name(compiled, start_year, fork_step, parent_name=None, limit=80):
    """Tên tự đặt cho nhánh rẽ từ Tái hiện (SPEC D18c): "Nếu <thay đổi đầu tiên> · từ <năm>", nhiều thay đổi thì "Nếu <đầu tiên> và N thay đổi khác ·
    từ <năm>"; rẽ tiếp từ một nhánh khác: "<tên cha> › <thay đổi> · từ <năm>". Thay đổi của nhánh là các dòng bắt đầu từ tháng rẽ (không tính dòng thừa
    hưởng); không có thì lấy mọi dòng. Dài quá `limit` ký tự thì bỏ bớt đoạn đầu của tên cha, rồi cắt phần thay đổi."""
    ivs = sorted(compiled.get("interventions") or [], key=lambda r: r["step"])
    new = [r for r in ivs if r["step"] >= (fork_step or 0)] or ivs
    if not new:
        return f"Nếu không đổi gì · từ {start_year + (fork_step or 0) // 12}"
    first = new[0]
    year = start_year + first["step"] // 12
    change = H.describe_op(first)
    if len(new) > 1:
        change += f" và {len(new) - 1} thay đổi khác"
    tail = f" · từ {year}"
    if not parent_name:
        return _fit_name("Nếu " + change[:1].lower() + change[1:], tail, limit)
    segs, cut = parent_name.split(SEP), False
    while len(SEP.join(segs) + SEP + change + tail) > limit - 2 and len(segs) > 1:
        segs, cut = segs[1:], True
    return _fit_name(SEP.join((["…"] if cut else []) + segs) + SEP + change, tail, limit)


def _fit_name(head, tail, limit):
    if len(head) + len(tail) <= limit:
        return head + tail
    return head[: max(1, limit - len(tail) - 1)].rstrip() + "…" + tail


def last_segment(name):
    """Đoạn cuối của tên nhánh lồng nhau (dòng thời gian chỉ hiện đoạn này)."""
    return str(name or "").split(SEP)[-1]


def region_label(region_id):
    try:
        _, gaz = H.refs()
        return gaz.name(region_id) if region_id in gaz.nodes else region_id
    except Exception:
        return region_id


def default_name(region_id, year):
    return f"{region_label(region_id)} · bắt đầu {year}"


# ---------------------------------------------------------------- tạo Bài
def _make_bai(bai_id, name, scope, start_year, snapshots, mode, created, archived, pack=None, targets=None):
    d = bai_dir(bai_id)
    if (d / "bai.json").exists():
        raise H.UiError("Bài này đã có.", 409)
    d.mkdir(parents=True, exist_ok=True)        # thư mục dở dang của lần trước (chưa có bai.json) thì làm tiếp
    bai = {"schema": SCHEMA, "id": bai_id, "name": name, "scope": list(scope), "start_year": start_year,
           "snapshots": dict(snapshots), "mode": mode, "created": round(created, 3), "archived": bool(archived),
           "pack": pack or DEFAULT_PACK, "targets": list(targets) if targets is not None else default_targets()}
    refs = _new_refs()
    refs["branches"][MAIN]["created"] = round(created, 3)
    H.write_json_atomic(d / "refs.json", refs)
    _log_once(bai_id, [("create_bai", None, None, {"name": name}, created)])     # log trước bai.json: dừng giữa chừng rồi làm tiếp thì log không thiếu, không trùng
    H.write_json_atomic(d / "bai.json", bai)        # bai.json ghi sau cùng: có nó nghĩa là Bài đã đủ
    return bai


def check_create(name, region, year, mode="verify", pack=None, targets=None):
    """Kiểm tra mọi thứ của Bài mới trước khi ghi gì xuống đĩa. Trả về (tên, năm, ảnh chụp, chế độ)."""
    name = clean_name(name, "Bài")
    try:
        year = int(year)
    except (TypeError, ValueError):
        raise H.UiError("Chọn năm bắt đầu.")
    if year > H.MAX_YEAR:
        raise H.UiError(H.start_year_message())
    if not isinstance(region, str) or not H.RUN_ID_RE.match(region):
        raise H.UiError("Chọn nơi bắt đầu.")
    snap = f"{region}@{year}"
    try:
        H.snapshot_info(snap)
    except H.UiError:
        raise H.UiError("Nơi này chưa chạy được ở năm đã chọn.")
    if mode not in ("verify", "explore"):
        mode = "verify"
    if pack is not None and (not isinstance(pack, str) or not SLUG_RE.match(pack) or len(pack) > 60):
        raise H.UiError("Gói mô hình không hợp lệ.")
    if targets is not None and not (isinstance(targets, list) and targets and all(isinstance(x, str) and H.RUN_ID_RE.match(x) for x in targets)):
        raise H.UiError("Danh sách chỉ số theo dõi không hợp lệ.")
    return name, year, snap, mode


def _unique_bai_name(name):
    """Tên Bài không trùng (không phân biệt hoa thường); trùng thì thêm (2), (3). Gọi khi đang giữ khoá."""
    taken = set()
    if BAI_ROOT.exists():
        for d in BAI_ROOT.iterdir():
            if d.is_dir() and SLUG_RE.match(d.name):
                try:
                    taken.add(_load(d.name)[0]["name"].casefold())
                except (H.UiError, OSError, ValueError, KeyError):
                    continue
    if name.casefold() not in taken:
        return name
    n = 2
    while f"{name} ({n})".casefold() in taken:
        n += 1
    return f"{name} ({n})"


def create_bai(name, region, year, mode="verify", pack=None, targets=None):
    """Tạo Bài mới (chưa chạy). Vùng phải có ảnh chụp và năm không quá MAX_YEAR. Tên trùng Bài khác thì thêm (2)."""
    name, year, snap, mode = check_create(name, region, year, mode, pack, targets)
    with locked():
        name = _unique_bai_name(name)
        bai_id = f"{slugify(name)}-{secrets.token_hex(3)}"
        while bai_dir(bai_id).exists():
            bai_id = f"{slugify(name)}-{secrets.token_hex(3)}"
        return _make_bai(bai_id, name, [region], year, {region: snap}, mode, time.time(), False, pack, targets)


# ---------------------------------------------------------------- tra cứu
def commits_by_branch(bai_id, refs=None):
    """{nhánh: [lần chạy theo thứ tự commit]} từ log, thêm head nếu log thiếu."""
    out = {}
    for e in read_log(bai_id):
        if e.get("op") == "commit" and e.get("branch") and e.get("run"):
            lst = out.setdefault(e["branch"], [])
            if e["run"] not in lst:
                lst.append(e["run"])
    if refs:
        for b, r in refs["branches"].items():
            if r.get("head"):
                lst = out.setdefault(b, [])
                if r["head"] not in lst:
                    lst.append(r["head"])
    return out


def known_runs(bai_id, refs=None, commits=None):
    """Mọi lần chạy đã thuộc Bài: đầu, gốc và điểm rẽ của các nhánh, cùng commit trong log của nhánh còn tồn tại hoặc đã bị xoá
    cố ý (delete_ref). Commit của một nhánh không có trong refs và không bị xoá là dấu vết của lần chuyển dở dang: không tính,
    để lần chuyển sau gom lại lần chạy đó."""
    refs = refs or _load(bai_id)[1]
    commits = commits if commits is not None else commits_by_branch(bai_id, refs)
    gone = {e.get("branch") for e in read_log(bai_id) if e.get("op") == "delete_ref"}
    s = set()
    for r in refs["branches"].values():
        s.update(x for x in (r.get("head"), r.get("base"), r.get("fork_run")) if x)
    for b, lst in commits.items():
        if b in refs["branches"] or b in gone:
            s.update(lst)
    return s


def _owner(refs, commits, run, exclude=None):
    """Nhánh sở hữu lần chạy `run`: ưu tiên nhánh đang trỏ tới nó, rồi nhánh có commit đó."""
    for b, r in refs["branches"].items():
        if b != exclude and r.get("head") == run:
            return b
    for b, lst in commits.items():
        if b != exclude and run in lst and b in refs["branches"]:
            return b
    return None


def parent_of(refs, commits, bid):
    r = refs["branches"][bid]
    if bid == refs["main"]:
        return None
    p = r.get("parent")
    if p and p in refs["branches"] and p != bid:
        return p
    if r.get("fork_run"):
        o = _owner(refs, commits, r["fork_run"], exclude=bid)
        if o:
            return o
    return refs["main"]


def _bai_summary(bai, refs, last_ts):
    n = sum(1 for b in refs["branches"].values() if not b.get("hidden"))
    return {"id": bai["id"], "name": bai["name"], "scope": bai["scope"], "start_year": bai["start_year"],
            "place": ", ".join(region_label(x) for x in bai["scope"]), "branches": n, "updated": last_ts,
            "archived": bool(bai.get("archived")), "mode": bai.get("mode")}


def list_bai():
    out = []
    if BAI_ROOT.exists():
        for d in sorted(BAI_ROOT.iterdir()):
            if not d.is_dir() or not SLUG_RE.match(d.name):
                continue
            try:
                bai, refs = _load(d.name)
            except (H.UiError, OSError, ValueError):
                continue
            log = read_log(d.name)
            out.append(_bai_summary(bai, refs, log[-1]["ts"] if log else bai.get("created")))
    out.sort(key=lambda b: (b["archived"], -(b["updated"] or 0), b["name"]))
    return {"bai": out}


def _has_checkpoint(run_id):
    return bool(run_id) and (H.run_dir(run_id) / "checkpoint.npz").exists()


def _max_step(year):
    return (H.MAX_YEAR - year + 1) * 12


def pass_status(bai):
    """Trạng thái pass của mô hình (gói × vùng) mà Bài dùng: realdata.read_pass. Thiếu file = chưa pass."""
    return RD.read_pass(bai.get("pack") or DEFAULT_PACK, bai["scope"][0], bai.get("targets"))


def history_chain(refs, commits, bid):
    """True nếu `bid` là nhánh Tái hiện hoặc con cháu của nó (đi ngược theo cha)."""
    h = refs.get("history_branch")
    if not h or h not in refs["branches"]:
        return False
    seen, cur = set(), bid
    while cur and cur not in seen and cur in refs["branches"]:
        if cur == h:
            return True
        if cur == refs["main"]:
            return False
        seen.add(cur)
        cur = parent_of(refs, commits, cur)
    return False


def check_dev(dev):
    """Yêu cầu mang dev=true chỉ được nhận khi máy chủ chạy với --dev (máy chủ quyết định, không tin giao diện)."""
    if dev and not DEV:
        raise H.UiError("Chế độ phát triển chưa bật trên máy chủ, hãy chạy máy chủ với --dev.")
    return bool(dev)


def check_fork_allowed(bai, refs, commits, parent_branch, dev=False, extend=False):
    """Luật chặn ở máy chủ (SPEC D18b mục 7, 8). Rẽ nhánh hoặc tạo nhánh phản thực tế chỉ được từ nhánh Tái hiện (hoặc nhánh con của
    nó) và chỉ khi mô hình đã pass; chế độ phát triển (dev) chỉ bỏ điều kiện pass. `extend`: nhập thêm vào một nhánh có sẵn: cùng luật, tức
    nhánh đó phải thuộc dòng của nhánh Tái hiện (không phải chính nhánh đó). Ném UiError một câu nếu không được."""
    dev = check_dev(dev)
    if parent_branch == refs["main"]:
        raise H.UiError(NO_FORK_MSG)
    if extend:
        if parent_branch == refs.get("history_branch"):
            raise H.UiError("Tái hiện không nhập thêm được.")
        if not history_chain(refs, commits, parent_branch):
            raise H.UiError(NO_EXTEND_MSG)
    elif not history_chain(refs, commits, parent_branch):
        raise H.UiError(NO_FORK_MSG)
    if pass_status(bai)["overall"] != RD.PASS and not dev:
        raise H.UiError("Mô hình chưa pass, chưa rẽ nhánh được.")


def main_data(bai_id):
    """GET /api/bai/<id>/main: số thật theo năm của các chỉ số Bài theo dõi (realdata.main_line). Năm trong cửa sổ niêm phong chỉ có
    {year, cờ niêm phong}, không có số."""
    bai, _ = _load(bai_id)
    return RD.main_line(bai)


COMPARE_DIFF = (("snapshot", "Không so được: khác điểm bắt đầu."), ("runs", "Không so được: khác số lần chạy."),
                ("fp", "Không so được: mô hình đã đổi."), ("params", "Không so được: khác bộ tham số."))


def _run_sig(run_id):
    s = H.read_summary(run_id)
    if s is None:
        return None
    return {"snapshot": (s.get("snapshot") or {}).get("hash"), "runs": s.get("runs"), "fp": s.get("model_fingerprint"),
            "params": s.get("params_hash")}


def compare_status(base_run, run_id):
    """(lần chạy để so, lý do): hai lần chạy so được khi cùng ảnh chụp bắt đầu, cùng số lần chạy, cùng dấu vân tay mô hình và cùng bộ tham số
    (cùng chuỗi ngẫu nhiên, D16). Không so được thì lần chạy để so là None kèm một câu lý do."""
    if not base_run:
        return None, NO_BASE_MSG
    a, b = _run_sig(base_run), _run_sig(run_id)
    if a is None or b is None:
        return None, "Không so được: thiếu lần chạy để so."
    for k, msg in COMPARE_DIFF:
        if a[k] != b[k]:
            return None, msg
    return base_run, None


def default_compare(refs, commits, bid, hh):
    """Lần chạy để so mặc định của nhánh `bid` và lý do nếu không so được. `main` và nhánh Tái hiện không có (so với số thật). Nhánh thuộc dòng của
    Tái hiện so với đầu Tái hiện, nếu hai lần chạy so được (compare_status), không thì None kèm một câu lý do. Nhánh ngoài dòng đó (nhánh cũ
    chuyển từ bản trước) không so được với Tái hiện."""
    r = refs["branches"][bid]
    head = r.get("head")
    if not head or role_of(refs, bid) in ("main", "history"):
        return None, None
    if not history_chain(refs, commits, bid):
        return None, LEGACY_COMPARE_MSG
    if not hh:
        return None, NO_BASE_MSG
    return compare_status(hh, head)


def get_bai(bai_id):
    """bai.json + refs + từng nhánh (kèm vai trò, cha, các commit, có nhập thêm / rẽ nhánh được không, lần chạy để so mặc định) + các lần chạy
    (run_row, kèm `branch`) + trạng thái pass. `main` là dòng số thật (không có lần chạy), luôn tên MAIN_NAME.
    Nhánh chưa rẽ được vì thiếu dữ liệu nhập có `blocked` là lý do ngắn; `fork_block` là lý do cứng (không rẽ từ nhánh này được dù mô hình đã pass);
    `pass_block` cho biết mô hình chưa pass (chế độ phát triển bỏ qua được). `compare_base` là lần chạy để so mặc định của nhánh (cùng điểm bắt đầu, số lần
    chạy, mô hình và bộ tham số) hoặc None kèm `compare_reason` một câu; `history_stale`: nhánh Tái hiện chạy bằng mô hình khác mô hình hiện tại."""
    bai, refs = _load(bai_id)
    refs["branches"][refs["main"]]["name"] = MAIN_NAME
    commits = commits_by_branch(bai_id, refs)
    ps = pass_status(bai)
    hh = history_head(refs)
    rows, branches = {}, []

    def row(rid):
        if rid and rid not in rows:
            try:
                rows[rid] = H.run_row(H.run_dir(rid))
            except Exception:
                rows[rid] = None
        return rows.get(rid) if rid else None

    for bid, r in refs["branches"].items():
        head = r.get("head")
        rr = row(head)
        row(r.get("base"))
        form = branch_form(head) if rr else None
        is_main = bid == refs["main"]
        role = role_of(refs, bid)
        can_fork = bool(rr) and form is not None
        at_end = bool(rr) and rr["stop_step"] >= _max_step(rr["year"] or bai["start_year"] or 0)
        has_ck = bool(rr) and _has_checkpoint(head)
        in_chain = history_chain(refs, commits, bid)
        can_extend = bool(rr) and not is_main and role != "history" and in_chain and form is not None and has_ck and not at_end
        extend_blocked = None
        if rr and not is_main and not can_extend:
            extend_blocked = ("Tái hiện không nhập thêm được" if role == "history" else NO_EXTEND_MSG.rstrip(".") if not in_chain
                              else BLOCKED_REASON if form is None else ("Đã chạy tới năm cuối" if at_end else "Không có điểm dừng"))
        fork_block = None
        if rr and not in_chain:
            fork_block = NO_FORK_MSG.rstrip(".")
        cbase, creason = default_compare(refs, commits, bid, hh)
        br = dict(r)
        br.update({"id": bid, "main": is_main, "role": role, "parent": parent_of(refs, commits, bid), "commits": commits.get(bid, []),
                   "can_fork": can_fork, "can_extend": can_extend, "extend_blocked": extend_blocked, "has_form": form is not None,
                   "blocked": BLOCKED_REASON if rr and form is None else None, "fork_block": fork_block,
                   "compare_base": cbase, "compare_reason": creason})
        branches.append(br)
    for b in branches:
        rr = rows.get(b["head"]) if b.get("head") else None
        b["run"] = rr
    runs = []
    for rid, rr in rows.items():
        if rr is None:
            continue
        rr = dict(rr)
        own = [b["id"] for b in branches if b.get("head") == rid]
        rr["branch"] = own[0] if own else None
        rr["branches"] = own
        runs.append(rr)
    hsig = _run_sig(hh) if hh else None
    return {"bai": bai, "refs": refs, "branches": branches, "runs": runs, "history_head": hh, "pass": ps,
            "history_stale": bool(hsig) and hsig["fp"] != H.fingerprint(),
            "pass_block": ps["overall"] != RD.PASS, "dev_enabled": DEV}


# ---------------------------------------------------------------- việc trên nhánh
def _branch(refs, branch_id):
    check_branch_id(branch_id)
    b = refs["branches"].get(branch_id)
    if b is None:
        raise H.UiError("Không thấy nhánh này.", 404)
    return b


def _run_exists(run_id):
    try:
        H.check_id(run_id)
    except H.UiError:
        raise H.UiError("Không thấy lần chạy này.", 404)
    if H.read_summary(run_id) is None:
        raise H.UiError("Không thấy lần chạy này.", 404)
    return run_id


def _step(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        raise H.UiError("Tháng rẽ nhánh cần là số nguyên từ 0 trở lên.")
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise H.UiError("Tháng rẽ nhánh cần là số nguyên từ 0 trở lên.")
    if n < 0 or n > 2400:
        raise H.UiError("Tháng rẽ nhánh cần là số nguyên từ 0 trở lên.")
    return n


def history_branch_id(refs):
    """Mã nhánh Tái hiện, None nếu Bài chưa có."""
    h = refs.get("history_branch")
    return h if h in refs["branches"] else None


def history_head(refs):
    """Lần chạy ở đầu nhánh Tái hiện, None nếu Bài chưa có nhánh đó hoặc nhánh chưa có lần chạy."""
    h = history_branch_id(refs)
    return refs["branches"][h].get("head") if h else None


def create_branch(bai_id, name, from_run=None, fork_step=None, from_branch=None):
    """git checkout -b: nhánh mới trỏ tại commit `from_run` (mặc định đầu nhánh cha đã chọn, không có thì đầu nhánh Tái hiện; nêu cả hai thì
    `from_run` phải là commit của nhánh cha), rẽ ở tháng `fork_step`.
    Luật "chỉ rẽ từ nhánh Tái hiện khi mô hình đã pass" nằm ở lớp máy chủ (check_fork_allowed), không ở đây."""
    name = clean_name(name, "nhánh")
    fork_step = _step(fork_step)
    with locked():
        bai, refs = _load(bai_id)
        if bai.get("archived"):
            raise H.UiError("Bài này chỉ để xem.")
        commits = commits_by_branch(bai_id, refs)
        main = refs["branches"][refs["main"]]
        hist = refs.get("history_branch") if refs.get("history_branch") in refs["branches"] else None
        parent = None
        if from_branch is not None:
            pb = _branch(refs, from_branch)
            parent = from_branch
            if from_run and from_run not in commits.get(from_branch, []):
                raise H.UiError(NOT_IN_BRANCH_MSG)                      # lần chạy phải là commit của chính nhánh cha đã chọn
            if not from_run:
                from_run = pb.get("head")                              # không nêu lần chạy: rẽ từ đầu nhánh cha, không từ nhánh khác
                if not from_run:
                    raise H.UiError("Chạy xong nhánh này trước khi rẽ nhánh.")
        if from_run:
            _run_exists(from_run)
            if from_run not in known_runs(bai_id, refs, commits):
                raise H.UiError("Lần chạy này không thuộc Bài.")
            if parent is None:
                parent = _owner(refs, commits, from_run) or hist or refs["main"]
        else:
            from_run = history_head(refs)
            parent = parent or hist or refs["main"]
        bid = _unique_branch_id(refs, name)
        nm = _unique_name(refs, name)
        now = time.time()
        refs["branches"][bid] = {"name": nm, "head": from_run, "base": history_head(refs), "fork_run": from_run,
                                 "fork_step": fork_step if fork_step is not None else 0, "parent": parent,
                                 "created": round(now, 3), "hidden": False}
        _save(bai_id, refs=refs)
        _log(bai_id, "create_branch", bid, from_run, {"name": nm, "fork_step": refs["branches"][bid]["fork_step"], "parent": parent})
        return dict(refs["branches"][bid], id=bid)


def rename(bai_id, name, branch_id=None):
    """Đổi tên nhánh (có `branch_id`) hoặc đổi tên Bài (không có)."""
    with locked():
        bai, refs = _load(bai_id)
        if branch_id is None:
            nm = clean_name(name, "Bài")
            old, bai["name"] = bai["name"], nm
            _save(bai_id, bai=bai)
            _log(bai_id, "rename", None, None, {"from": old, "to": nm})
            return {"id": bai_id, "name": nm}
        b = _branch(refs, branch_id)
        if branch_id == refs["main"] or role_of(refs, branch_id):
            raise H.UiError("Tên này cố định, không đổi được.")
        nm = clean_name(name, "nhánh")
        others = {x["name"].casefold() for k, x in refs["branches"].items() if k != branch_id}
        if nm.casefold() in others:
            raise H.UiError("Đã có nhánh tên này, hãy chọn tên khác.")
        old, b["name"] = b["name"], nm
        _save(bai_id, refs=refs)
        _log(bai_id, "rename", branch_id, b.get("head"), {"from": old, "to": nm})
        return {"id": branch_id, "name": nm}


def _set_hidden(bai_id, branch_id, hidden):
    with locked():
        bai, refs = _load(bai_id)
        b = _branch(refs, branch_id)
        if branch_id == refs["main"]:
            raise H.UiError("Lịch sử không ẩn được.")
        if branch_id == refs.get("history_branch"):
            raise H.UiError("Tái hiện không ẩn được.")
        if bool(b.get("hidden")) != hidden:
            b["hidden"] = hidden
            _save(bai_id, refs=refs)
            _log(bai_id, "hide" if hidden else "unhide", branch_id, b.get("head"), {})
        return {"id": branch_id, "hidden": hidden}


def role_of(refs, bid):
    """"main" | "history" | None."""
    if bid == refs["main"]:
        return "main"
    for role, key in ROLE_KEY.items():
        if refs.get(key) == bid:
            return role
    return None


def hide(bai_id, branch_id):
    return _set_hidden(bai_id, branch_id, True)


def unhide(bai_id, branch_id):
    return _set_hidden(bai_id, branch_id, False)


def delete_ref(bai_id, branch_id, confirm=False):
    """git branch -D: chỉ bỏ ref khỏi refs.json. Không đụng runs/. Phải xác nhận; không xoá nhánh gốc."""
    if confirm is not True:
        raise H.UiError("Hãy xác nhận trước khi xoá nhánh.")
    with locked():
        bai, refs = _load(bai_id)
        b = _branch(refs, branch_id)
        if branch_id == refs["main"]:
            raise H.UiError("Lịch sử không xoá được.")
        if branch_id == refs.get("history_branch"):
            raise H.UiError("Tái hiện không xoá được.")
        for k, x in refs["branches"].items():       # nhánh con ở lại: nối lên cha của nhánh bị xoá
            if x.get("parent") == branch_id:
                x["parent"] = b.get("parent") or refs["main"]
        del refs["branches"][branch_id]
        _save(bai_id, refs=refs)
        _log(bai_id, "delete_ref", branch_id, b.get("head"), {"name": b["name"]})
        return {"id": branch_id, "deleted": True}


# ---------------------------------------------------------------- commit
def commit_run(bai_id, run_id, base_run=None, branch=None, new_branch=None, expect_head=None):
    """Ghi một lần chạy vào Bài. `branch` có sẵn: dời head sang `run_id` (nếu có `expect_head` thì head hiện tại phải đúng bằng nó:
    nhập thêm chỉ nối tiếp lần chạy mới nhất của nhánh). Không có `branch`: tạo nhánh theo `new_branch` {name, fork_run, fork_step, parent, role};
    `role` "history" tạo nhánh Tái hiện (tên cố định, rẽ từ main ở đầu, ghi vào refs.history_branch);
    `new_branch["replace"]` (chỉ với "history"): thay nhánh Tái hiện đang có, nhánh cũ ở lại thành nhánh thường "Tái hiện (cũ)".
    `base_run` là lần chạy dùng để so (mặc định đầu nhánh Tái hiện). `main` là dòng số thật nên không nhận lần chạy.
    Thứ tự an toàn khi dừng giữa chừng: refs.json ghi trước, log.jsonl và runmeta sau (migrate gom lại phần thiếu)."""
    with locked():
        bai, refs = _load(bai_id)
        commits = commits_by_branch(bai_id, refs)
        now = time.time()
        if branch is not None:
            if branch == refs["main"]:
                raise H.UiError("Lịch sử là số đo được, không nhận lần chạy.")
            b0 = _branch(refs, branch)
            if expect_head is not None and b0.get("head") != expect_head:
                raise H.UiError("Nhập thêm cần bắt đầu từ lần chạy mới nhất của nhánh.")
        logs = []
        if branch is None:
            nb = new_branch or {}
            role = nb.get("role")
            if role is not None and role not in ROLE_NAME:
                raise H.UiError("Vai trò nhánh không hợp lệ.")
            if role and refs.get(ROLE_KEY[role]) in refs["branches"]:
                old_id = refs[ROLE_KEY[role]]
                if not (role == "history" and nb.get("replace")):
                    raise H.UiError(f"Bài này đã có nhánh {ROLE_NAME[role]}.")
                if refs["branches"][old_id].get("head") == run_id:      # chạy lại ra đúng lần chạy đang là nhánh Tái hiện: không đổi gì
                    return {"bai": bai_id, "branch": old_id}
                old = refs["branches"][old_id]                           # nhánh cũ ở lại thành nhánh thường, tên "(cũ)"; nhánh mới giữ tên chuẩn
                new_old = _unique_name(refs, ROLE_NAME[role] + OLD_HISTORY_SUFFIX)
                logs.append(("rename", old_id, old.get("head"), {"from": old["name"], "to": new_old, "role": "history_old"}))
                old["name"] = new_old
                refs[ROLE_KEY[role]] = None
            name = _unique_name(refs, ROLE_NAME[role] if role else clean_name(nb.get("name") or "Nhánh mới", "nhánh"))
            bid = _unique_branch_id(refs, name)
            hist = refs.get("history_branch") if refs.get("history_branch") in refs["branches"] else None
            fork_run = None if role else nb.get("fork_run")
            parent = refs["main"] if role else (nb.get("parent") or (_owner(refs, commits, fork_run) if fork_run else None) or hist or refs["main"])
            fs = 0 if role else nb.get("fork_step")
            refs["branches"][bid] = {"name": name, "head": None, "base": None if role == "history" else (base_run or history_head(refs)),
                                     "fork_run": fork_run, "fork_step": fs if fs is not None else 0, "parent": parent,
                                     "created": round(now, 3), "hidden": False}
            if role:
                refs[ROLE_KEY[role]] = bid
            logs.append(("create_branch", bid, fork_run, {"name": name, "fork_step": refs["branches"][bid]["fork_step"], "parent": parent}))
            branch = bid
        b = _branch(refs, branch)
        b["head"] = run_id
        if base_run and role_of(refs, branch) != "history":
            b["base"] = base_run
        logs.append(("commit", branch, run_id, {"base": base_run}))
        _save(bai_id, refs=refs)                    # refs trước: có ref là run đã thuộc Bài, dù log hay runmeta chưa kịp ghi
        for op, br, run, detail in logs:
            _log(bai_id, op, br, run, detail)
        for r in dict.fromkeys(x[2] for x in logs if x[0] == "commit"):
            add_to_runmeta(r, bai_id)
        return {"bai": bai_id, "branch": branch}


# ---------------------------------------------------------------- nhập lại biểu mẫu từ đầu vào đã biên dịch
def _num_text(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("không phải số")
    return H.fmt_num(v).replace(".", ",")


def _edge_ends(edges, gaz, year):
    """Hai đầu của một dòng nối (nước đi, nước đến) từ các cặp đã bung ra: một mã nếu chỉ có một nước, không thì khối nước có đúng
    các thành viên đó. None nếu không tìm được (dòng được người dùng ghi theo cách khác)."""
    def pick(ids):
        if len(ids) == 1:
            return ids[0]
        for nid in sorted(gaz.nodes):
            if "members" in gaz.nodes[nid] and gaz.members(nid, (year, 1)) == ids:
                return nid
        return None
    a, b = pick(sorted({e[0] for e in edges})), pick(sorted({e[1] for e in edges}))
    return (a, b) if a and b else (None, None)


def form_from_compiled(compiled):
    """Dựng lại các dòng biểu mẫu từ một đầu vào đã biên dịch; None nếu không dựng được đúng như cũ.
    Dòng dựng xong được biên dịch lại và phải ra đúng các thao tác cũ (nên không bao giờ trả dòng sai lệch)."""
    try:
        snap = compiled["start"]["snapshot"]
        region, year = snap.split("@")[0], int(snap.split("@")[1])
        rows = []
        for rec in compiled["interventions"]:
            step = rec["step"]
            row = {"year": year + step // 12, "month": str(step % 12 + 1), "var": rec["var"], "op": rec["op"], "value": "", "duration": "",
                   "interp": "step", "target": "", "edge_from": "", "edge_to": ""}
            if rec.get("edges"):
                row["edge_from"], row["edge_to"] = _edge_ends(rec["edges"], H.refs()[1], year)
                if not row["edge_from"]:
                    return None                      # không tìm được nước hay khối nước ghi ra các cặp này
            else:
                row["target"] = rec["target"]
            if rec["op"] == "series":
                pts = []
                for st, x in rec["series"]:
                    pts.append(f"{year + st // 12}-{st % 12 + 1:02d}: {_num_text(x)}")
                row["value"] = "; ".join(pts)
                row["interp"] = rec.get("interp", "step")
            else:
                row["value"] = _num_text(rec["value"])
                if rec.get("duration"):
                    row["duration"] = str(int(rec["duration"]))
            rows.append(row)
        form = {"mode": compiled.get("mode", "verify"), "start": {"region": region, "year": year}, "rows": rows}
        v = H.validate_form(form)
        if not v.get("ok"):
            return None
        same = lambda c: [c.get("mode"), c.get("start"), c.get("interventions")]  # noqa: E731
        if same(v["compiled"]) != same(compiled):      # so nội dung (1 và 1.0 coi như nhau), không so mã băm: mã băm đổi theo cách viết số
            return None
        return form
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        return None


_FORM_CACHE = {}


def _compiled_of(run_id, meta):
    cp = meta.get("compiled")
    if cp and (H.ROOT / cp).exists():
        try:
            return H.read_json(H.ROOT / cp)
        except (OSError, ValueError):
            pass
    s = H.read_summary(run_id) or {}
    return H.compiled_index().get(s.get("input_hash"))


def branch_form(run_id):
    """Biểu mẫu của một lần chạy: bản đã lưu trong runmeta, nếu thiếu thì dựng lại từ đầu vào đã biên dịch (kết quả nhớ theo mã băm).
    Lần chạy gốc (không thao tác) luôn có biểu mẫu rỗng. None = thiếu dữ liệu nhập."""
    if not run_id:
        return None
    meta = H.read_meta(run_id)
    f = meta.get("form")
    if isinstance(f, dict) and isinstance(f.get("rows"), list):
        return f
    s = H.read_summary(run_id) or {}
    c = _compiled_of(run_id, meta)
    key = (run_id, (c or {}).get("hash") or s.get("input_hash"))
    if key in _FORM_CACHE:
        return _FORM_CACHE[key]
    form = None
    if c is not None:
        form = form_from_compiled(c)
    elif s.get("intervened_vars") == []:
        form = {"mode": s.get("mode") or "verify", "rows": []}
    _FORM_CACHE[key] = form
    return form


# ---------------------------------------------------------------- rẽ nhánh từ bất kỳ commit nào, lồng nhau tuỳ ý
def row_steps(row, region, year, mode="verify"):
    """(tháng bắt đầu, tháng của mốc cuối nếu là chuỗi) của một dòng biểu mẫu, đọc từ bản biên dịch của chính dòng đó:
    đúng như compile.py (chuỗi có mốc đầu sớm hơn t thì tháng bắt đầu là mốc đầu). (None, None) nếu dòng không biên dịch được."""
    try:
        v = H.validate_form({"mode": mode, "start": {"region": region, "year": year}, "rows": [row]})
    except Exception:
        return None, None
    recs = v["compiled"]["interventions"] if v.get("ok") else []
    if not recs:
        return None, None
    last = max((r["series"][-1][0] for r in recs if r.get("series")), default=None)
    return min(r["step"] for r in recs), last


def row_step(row, region, year, mode="verify"):
    return row_steps(row, region, year, mode)[0]


def inherited_rows(rows, fork_step, start_year, region, mode="verify"):
    """Các dòng của đường cha còn hiệu lực tới tháng `fork_step` (bắt đầu trước tháng đó) và số dòng không kế thừa.
    Tháng bắt đầu lấy từ bản biên dịch của từng dòng (compile.py), nên dòng chuỗi có mốc đầu sớm hơn t vẫn đúng. Dòng chuỗi bắt đầu
    trước tháng rẽ giữ nguyên cả dòng; nếu còn mốc từ tháng rẽ trở đi thì đánh dấu `after_fork` (chuỗi vẫn chạy theo nhánh cha).
    Dòng không biên dịch được thì giữ (an toàn)."""
    keep, dropped = [], 0
    for r in rows or []:
        s, last = row_steps(r, region, start_year, mode)
        if s is None or s < fork_step:
            r = dict(r)
            if last is not None and last >= fork_step:
                r["after_fork"] = True
            keep.append(r)
        else:
            dropped += 1
    return keep, dropped


def ui_rows(rows):
    """Dòng biểu mẫu đã lưu -> dòng của giao diện: mã nơi đổi thành tên để không hiện mã."""
    _, gaz = H.refs()

    def nm(v):
        v = v or ""
        return gaz.name(v) if v in gaz.nodes else v

    out = []
    for r in rows:
        x = dict(r)
        for key in ("target", "edge_from", "edge_to"):
            v = r.get(key) or ""
            x[key + "Name"] = r.get(key + "Name") or nm(v)
            x[key] = v if v in gaz.nodes else ""
        out.append(x)
    return out


def _until_year(year, until):
    return year + int(until) // 12 - 1


def history_form(region, year, until_year, mode="verify"):
    """Biểu mẫu của nhánh Tái hiện: mọi dòng số thật của H.history_inputs (giá cà phê thật...), nhãn `history` đủ điều kiện. Không có
    nguồn số thật nào cho vùng này thì rows rỗng (nhánh chạy như không nhập gì) và không có nhãn."""
    h = H.history_inputs(region, year, until_year)
    rows = [{"year": o["year"], "month": o["month"], "var": o["var"], "op": o["op"], "value": o["value"], "duration": o["duration"],
             "interp": o["interp"], "target": o["target"], "edge_from": o["edge_from"], "edge_to": o["edge_to"], "src": o["src"]}
            for o in h["operations"]]
    form = {"mode": mode, "start": {"region": region, "year": int(year)}, "rows": rows, "history": {"until": h["until"]} if rows else None}
    if rows:
        form["history"] = H.history_flag(form, until_year)
    return form


def fork_info(bai_id, branch_id, step, dev=None):
    """Dữ liệu để mở Nhập ở chế độ "Rẽ nhánh từ đây" hoặc "Nhập thêm" (không có `step`: từ điểm dừng): commit cha, tháng rẽ, các dòng
    thừa hưởng (chưa tính dòng sau tháng rẽ), số lần chạy của cha (con phải chạy đúng số đó thì mới trùng bit tới tháng rẽ) và
    năm cha chạy tới. `dev` khác None (máy chủ truyền xuống) thì áp luật chặn rẽ nhánh/nhập thêm (check_fork_allowed); gọi nội bộ để None."""
    bai, refs = _load(bai_id)
    if bai.get("archived"):
        raise H.UiError("Bài này chỉ để xem.")
    b = _branch(refs, branch_id)
    if dev is not None:
        check_fork_allowed(bai, refs, commits_by_branch(bai_id, refs), branch_id, dev, extend=step is None)
    head = b.get("head")
    if not head:
        raise H.UiError("Chạy xong nhánh này trước khi rẽ nhánh.")
    s = H.read_summary(head)
    if s is None:
        raise H.UiError("Không thấy lần chạy của nhánh này.", 404)
    k = _step(step)
    stop = s.get("stop_step", 0)
    if k is None:
        k = stop
    if k > stop:
        raise H.UiError("Chọn tháng trong khoảng nhánh này đã chạy.")
    year = (s.get("snapshot") or {}).get("year") or bai["start_year"]
    form = branch_form(head)
    if form is None or not isinstance(form.get("rows"), list):
        raise H.UiError(NO_INPUT_MSG)
    region = bai["scope"][0]
    mode = s.get("mode") or bai.get("mode") or "verify"
    rows, dropped = inherited_rows([r for r in form["rows"] if isinstance(r, dict) and r.get("var")], k, year, region, mode)
    until = s.get("until") or stop
    return {"bai": bai_id, "branch": branch_id, "name": b["name"], "fork_run": head, "fork_step": k,
            "label": H.month_label(k, year), "min_year": year + k // 12, "min_month": k % 12 + 1, "rows": ui_rows(rows),
            "dropped": dropped, "mode": mode, "runs": s.get("runs"), "stop_step": stop, "until": until, "region": region, "year": bai["start_year"],
            "until_year": min(H.MAX_YEAR, max(_until_year(year, until), year + k // 12)),
            "history": form.get("history") if isinstance(form.get("history"), dict) else None}


def check_inherit(compiled, parent_run, step):
    """Nhánh rẽ ở tháng `step` phải giữ nguyên mọi thao tác của cha bắt đầu trước tháng đó (để trùng bit tới tháng rẽ, D16)."""
    parent = _compiled_of(parent_run, H.read_meta(parent_run))      # runmeta, rồi inputs/ theo mã băm (lần chạy cũ chưa có runmeta)
    if parent is not None:
        def norm(o):                                  # 1 và 1.0 là cùng một số
            if isinstance(o, float) and o.is_integer():
                return int(o)
            if isinstance(o, dict):
                return {k: norm(v) for k, v in o.items()}
            if isinstance(o, list):
                return [norm(v) for v in o]
            return o

        def pre(c):
            return sorted(json.dumps(norm(r), sort_keys=True, ensure_ascii=False) for r in c["interventions"] if r["step"] < step)
        if pre(parent) != pre(compiled):
            s = H.read_summary(parent_run) or {}
            year = (s.get("snapshot") or {}).get("year", 0)
            raise H.UiError(f"Giữ nguyên các dòng của nhánh cha trước {H.month_label(step, year)}.")


# ---------------------------------------------------------------- chuyển dữ liệu cũ
def _backtest_prefixes():
    out = set()
    for f in sorted((H.ROOT / "inputs").glob("backtest-*.compiled.json")):
        try:
            out.add(H.read_json(f)["hash"][:12])
        except (OSError, ValueError, KeyError):
            continue
    return out


def _det_hex(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]


def _all_referenced():
    s = set()
    if BAI_ROOT.exists():
        for d in BAI_ROOT.iterdir():
            if d.is_dir() and SLUG_RE.match(d.name):
                try:
                    bai, refs = _load(d.name)
                except (H.UiError, OSError, ValueError):
                    continue
                s |= known_runs(d.name, refs)
    return s


def _first_op_step(r):
    ops = r.get("ops") or []
    return min((o["step"] for o in ops), default=0)


def _pending_bai(r):
    """Bài mà lần chạy này đã định ghi vào (dấu bai_pending do jobs.py để lại khi việc ghi bị lỗi), nếu Bài còn tồn tại."""
    p = r.get("bai_pending")
    if not isinstance(p, dict) or not isinstance(p.get("bai"), str) or not SLUG_RE.match(p["bai"]):
        return None
    return p["bai"] if (BAI_ROOT / p["bai"] / "bai.json").exists() else None


# ---------------------------------------------------------------- nâng Bài bản 0.1 lên 0.2 (main = Lịch sử)
def _raw_refs(bai_id):
    pb, pr, _ = _paths(bai_id)
    return H.read_json_retry(pb), H.read_json_retry(pr)


def _needs_v2(bai, refs):
    return bai.get("schema") != SCHEMA or "history_branch" not in refs or "baseline" in refs


def _backup_bai():
    """Chép cả bai/ sang bai.bak-<thời gian>/ (bỏ file khoá). Trả về đường dẫn thư mục sao lưu."""
    import shutil
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = BAI_ROOT.parent / f"{BAI_ROOT.name}.bak-{stamp}"
    n = 1
    while dst.exists():
        n += 1
        dst = BAI_ROOT.parent / f"{BAI_ROOT.name}.bak-{stamp}-{n}"
    shutil.copytree(BAI_ROOT, dst, ignore=shutil.ignore_patterns(".lock", "*.tmp"))
    return dst


def _row_key(r):
    """Khoá so hai dòng biểu mẫu số thật: đòn bẩy, giá trị, năm và tháng bắt đầu, thao tác, nơi áp dụng."""
    return (r.get("var"), str(r.get("value")), str(r.get("year")), str(r.get("month")), r.get("op"), r.get("target") or "", r.get("edge_from") or "",
            r.get("edge_to") or "")


def is_history_form(form, region, year, until_year):
    """True nếu các dòng của biểu mẫu đúng bằng các dòng số thật `H.history_inputs` của vùng và năm bắt đầu đó (đủ dòng, không thừa, không có
    đòn bẩy nào ngoài số thật). Không có số thật nào cho vùng này thì không có gì để so: False."""
    try:
        need = {_row_key(r) for r in history_form(region, year, until_year, (form or {}).get("mode") or "verify")["rows"]}
    except H.UiError:
        return False
    have = [_row_key(r) for r in (form or {}).get("rows") or [] if isinstance(r, dict)]
    return bool(need) and len(have) == len(need) and set(have) == need


def _history_candidate(bai, refs):
    """Nhánh cũ để làm nhánh Tái hiện: chạy từ ảnh chụp bắt đầu của Bài (không rẽ từ lần chạy nào: `fork_run` rỗng, `fork_step` 0, cha là
    main hoặc không có) và biểu mẫu đúng bằng mọi dòng số thật của vùng (is_history_form, không dòng thừa). Có nhiều thì lấy nhánh chạy tới tháng
    xa nhất, hoà thì nhiều lần chạy hơn (R lớn hơn), hoà nữa thì lần chạy mới nhất. None nếu không có."""
    region, year = bai["scope"][0], int(bai["start_year"])
    snap = (bai.get("snapshots") or {}).get(region) or f"{region}@{year}"
    best, best_key = None, None
    for bid, b in refs["branches"].items():
        if bid == refs["main"] or not b.get("head") or b.get("parent") not in (None, refs["main"]):
            continue
        if b.get("fork_run") or (b.get("fork_step") or 0) != 0:
            continue
        try:
            row = H.run_row(H.run_dir(b["head"]))
        except Exception:
            continue
        if row.get("snapshot") not in (None, snap):
            continue
        until = row.get("until") or row.get("stop_step") or 0
        if not is_history_form(branch_form(b["head"]), region, year, min(H.MAX_YEAR, max(year, _until_year(year, until)))):
            continue
        key = (row.get("stop_step") or 0, row.get("runs") or 0, row.get("ts") or 0, b["head"])
        if best_key is None or key > best_key:
            best, best_key = bid, key
    return best


def _log_once(bai_id, rows):
    """Ghi các dòng log (op, nhánh, lần chạy, chi tiết) mà log chưa có (so op, nhánh, lần chạy, chi tiết): chạy lại sau khi dừng giữa chừng
    không ghi trùng. Dùng khi dòng log phải dựng lại được từ refs."""
    have = {(e.get("op"), e.get("branch"), e.get("run"), json.dumps(e.get("detail"), sort_keys=True, ensure_ascii=False)) for e in read_log(bai_id)}
    for op, br, run, detail, *ts in rows:
        k = (op, br, run, json.dumps(detail or {}, sort_keys=True, ensure_ascii=False))
        if k not in have:
            _log(bai_id, op, br, run, detail, ts=ts[0] if ts else None)
            have.add(k)


def _is_legacy_name(name):
    return any(str(name or "").startswith(x) for x in LEGACY_HIDE_PREFIXES)


def _migrate_one_v2(bai_id, summary):
    """Một Bài lên bản hiện hành (0.3; SPEC D18a-D18c): main tên "Lịch sử"; bỏ khoá `baseline`; nhánh "Không nhập gì" (cũ) và "Gốc (lần chạy khác)"
    thành nhánh thường đã ẩn (không xoá); nhánh Tái hiện đổi tên từ "Tái hiện"; Bài 0.1 còn chọn thêm nhánh Tái hiện từ các nhánh cũ.
    An toàn khi dừng giữa chừng và chạy lại: log ghi trước (không ghi trùng, _log_once; commit của nhánh chưa có trong refs không tính vào
    known_runs), rồi refs.json (không còn khoá `baseline`, có `history_branch` = phần refs đã xong), dòng migrate_v2 trong log, bai.json (mang dấu
    schema) ghi sau cùng; chạy lại dựng ra đúng những dòng đó."""
    bai_raw, refs_raw = _raw_refs(bai_id)
    if "history_branch" not in refs_raw or "baseline" in refs_raw:
        _, refs = _load(bai_id)
        branches = refs["branches"]
        mid = refs["main"]
        main = branches[mid]
        old_head = main.get("head")
        v1 = "history_branch" not in refs_raw
        logs = []
        legacy_base = None
        refs.pop("baseline", None)
        main.update({"name": MAIN_NAME, "kind": "history", "head": None, "base": None})
        if old_head:                                     # Bài 0.1: lần chạy của nhánh gốc cũ thành nhánh thường đã ẩn "Không nhập gì"
            name = _unique_name(refs, LEGACY_BASE_NAME)
            legacy_base = _unique_branch_id(refs, name)
            branches[legacy_base] = {"name": name, "head": old_head, "base": None, "fork_run": None, "fork_step": 0, "parent": mid,
                                     "created": main.get("created"), "hidden": True}
            logs.append(("create_branch", legacy_base, None, {"name": name, "fork_step": 0, "parent": mid}))
            logs.append(("commit", legacy_base, old_head, {"from": "main"}))
            logs.append(("hide", legacy_base, old_head, {}))
            summary["legacy_hidden"] += 1
        cand = refs.get("history_branch") if refs.get("history_branch") in branches else None
        if v1:
            refs["history_branch"] = None
            cand = _history_candidate(bai_raw, refs)
            if cand:
                h = branches[cand]
                others = {"branches": {k: v for k, v in branches.items() if k != cand}}
                h.update({"name": _unique_name(others, HISTORY_NAME), "parent": mid, "fork_run": None, "fork_step": 0, "base": None})
                refs["history_branch"] = cand
                logs.append(("rename", cand, h["head"], {"to": h["name"], "role": "history"}))
                summary["history_found"] += 1
        elif cand and branches[cand]["name"] == LEGACY_HISTORY_NAME:
            h = branches[cand]
            others = {"branches": {k: v for k, v in branches.items() if k != cand}}
            new = _unique_name(others, HISTORY_NAME)
            logs.append(("rename", cand, h.get("head"), {"from": h["name"], "to": new, "role": "history"}))
            h["name"] = new
        for k, v in branches.items():                    # tên cũ thuộc khái niệm đã bỏ: ẩn (không xoá), kể cả nhánh từng là nhánh mốc
            if k != mid and not v.get("hidden") and _is_legacy_name(v.get("name")):
                v["hidden"] = True
                logs.append(("hide", k, v.get("head"), {}))
                summary["legacy_hidden"] += 1
        if legacy_base:                                  # lần chạy cũ rẽ từ nhánh gốc cũ (không đầu vào) nay rẽ từ nhánh đó
            for k, v in branches.items():
                if k not in (mid, cand, legacy_base) and v.get("parent") in (None, mid):
                    v["parent"] = legacy_base
        _log_once(bai_id, logs)
        _save(bai_id, refs=refs)
    refs = _load(bai_id)[1]
    _log_once(bai_id, [("migrate_v2", None, None, {"history_branch": refs.get("history_branch"), "schema": SCHEMA})])
    bai_raw["schema"] = SCHEMA
    H.write_json_atomic(_paths(bai_id)[0], bai_raw)     # bai.json ghi sau cùng
    summary["bai_migrated"] += 1


def migrate_v2(dry_run=False, backup=True):
    """Nâng mọi Bài cũ (0.1, 0.2) lên bản hiện hành (SPEC D18a-D18c; docs/BAI.md §3a). Chạy lại không đổi gì thêm. Trước khi sửa dữ liệu thật thì
    sao lưu cả bai/ sang bai.bak-<thời gian>/. Trả về {bai_migrated, legacy_hidden, history_found, backup}."""
    summary = {"bai_migrated": 0, "legacy_hidden": 0, "history_found": 0, "backup": None}
    if not BAI_ROOT.exists():
        return summary
    with locked():
        todo = []
        for d in sorted(BAI_ROOT.iterdir()):
            if not (d.is_dir() and SLUG_RE.match(d.name) and (d / "bai.json").exists() and (d / "refs.json").exists()):
                continue
            try:
                bai, refs = _raw_refs(d.name)
            except (OSError, ValueError):
                continue
            if _needs_v2(bai, refs):
                todo.append(d.name)
        if not todo:
            return summary
        if dry_run:
            summary["bai_migrated"] = len(todo)
            return summary
        if backup:
            summary["backup"] = str(_backup_bai())
        for bid in todo:
            _migrate_one_v2(bid, summary)
    return summary


def migrate(runs=None, backtest_prefixes=None, dry_run=False):
    """Gom lần chạy chưa thuộc Bài nào vào Bài (docs/BAI.md §3). Chạy lại không đổi gì thêm.

    - Lần chạy có dấu bai_pending (việc ghi lúc chạy bị lỗi) vào lại đúng Bài và nhánh đã định.
    - Mỗi ảnh chụp (vùng, năm) một Bài, tên "<vùng> · bắt đầu <năm>"; id cố định theo ảnh chụp (băm), nên chạy lại ra cùng Bài.
    - Lần chạy gốc (không đầu vào) thành nhánh thường đã ẩn: mới nhất "Không nhập gì", khác "Không nhập gì (lần chạy khác)" (D18c bỏ khái niệm này).
    - Mỗi lần chạy có thao tác là một nhánh; cha lấy từ from_run (nếu cùng Bài) rồi base_run; tên lấy từ mô tả thao tác.
    - Lần chạy kiểm chứng (kind == backtest hoặc đầu vào trong inputs/backtest-*) vào Bài "Kiểm chứng" (archived).
    Trước đó nâng Bài bản 0.1 lên 0.2 (migrate_v2; sao lưu bai/ trước khi sửa). Dùng backup=False để bỏ sao lưu (thử nghiệm).
    Trả về tóm tắt {bai_created, bai_updated, branches_added, runs_added, runs_skipped, v2}."""
    with locked():
        v2 = migrate_v2(dry_run=dry_run)
        runs = list(H.list_runs() if runs is None else runs)
        bt = _backtest_prefixes() if backtest_prefixes is None else set(backtest_prefixes)
        seen = _all_referenced()
        new = [r for r in runs if r["id"] not in seen]
        new.sort(key=lambda r: (r.get("ts") or 0, r["id"]))
        summary = {"bai_created": 0, "bai_updated": 0, "branches_added": 0, "runs_added": 0, "runs_skipped": 0}
        groups = {}
        for r in new:
            pend = _pending_bai(r)
            if pend:
                groups.setdefault("bai:" + pend, []).append(r)
                continue
            if not r.get("snapshot"):
                summary["runs_skipped"] += 1
                continue
            is_check = r.get("kind") == "backtest" or (r.get("input_hash") or "-") in bt
            key = "check" if is_check else r["snapshot"]
            groups.setdefault(key, []).append(r)
        for key, grp in sorted(groups.items()):
            touched = _migrate_group(key, grp, runs, summary, dry_run)
            if touched:
                summary["bai_updated" if touched == "updated" else "bai_created"] += 1
        _repair_names(runs, dry_run)
        summary["v2"] = v2
        return summary


def _migrate_group(key, grp, all_runs, summary, dry_run):
    pending = key.startswith("bai:")
    check = key == "check"
    if pending:
        bai_id = key[4:]
    elif check:
        bai_id = f"kiem-chung-{_det_hex('kiem-chung')}"
    else:
        bai_id = f"{slugify(default_name(grp[0]['snapshot'].split('@')[0], grp[0]['year']))}-{_det_hex(key)}"
    exists = (bai_dir(bai_id) / "bai.json").exists()
    if dry_run:
        summary["runs_added"] += len(grp)
        return "updated" if exists else "created"
    created_ts = min(r.get("ts") or 0 for r in grp)
    if not exists:
        regions = sorted({r["snapshot"].split("@")[0] for r in grp})
        if check:
            _make_bai(bai_id, CHECK_NAME, regions, min(r["year"] for r in grp), {}, "verify", created_ts, True)
        else:
            reg = regions[0]
            _make_bai(bai_id, default_name(reg, grp[0]["year"]), [reg], grp[0]["year"], {reg: key}, grp[0].get("mode") or "verify",
                      created_ts, False)
    bai, refs = _load(bai_id)
    commits = commits_by_branch(bai_id, refs)
    main = refs["branches"][refs["main"]]
    by_id = {r["id"]: r for r in all_runs}
    hist_head = history_head(refs)
    in_bai = set(known_runs(bai_id, refs, commits)) | {r["id"] for r in grp}
    added = 0
    logs = []                                       # (op, nhánh, lần chạy, chi tiết, ts): ghi (không trùng) TRƯỚC refs để lần chạy lại dựng lại được đủ

    def commit(bid, r, extra=None):
        logs.append(("commit", bid, r["id"], extra or {}, r.get("ts")))

    def add_branch(name, r, fork_run, base, parent, fork_step, role=None):
        bid = _branch_id_for_run(refs, r["id"])
        refs["branches"][bid] = {"name": name, "head": r["id"], "base": base, "fork_run": fork_run, "fork_step": fork_step,
                                 "parent": parent or refs["main"], "created": round(r.get("ts") or 0, 3),
                                 "hidden": bool(r.get("is_base")) and not check}      # lần chạy gốc (không đầu vào): khái niệm đã bỏ (D18c), ẩn
        if role:
            refs[ROLE_KEY[role]] = bid
        logs.append(("create_branch", bid, fork_run, {"name": name, "fork_step": fork_step, "parent": parent or refs["main"]}, r.get("ts")))
        commit(bid, r)
        if refs["branches"][bid]["hidden"]:
            logs.append(("hide", bid, r["id"], {}, r.get("ts")))
        return bid

    legacy_base = next((k for k, v in refs["branches"].items() if v["name"] == LEGACY_BASE_NAME and v.get("parent") == refs["main"]), None)
    plain = [r for r in grp if not pending]
    bases = sorted([r for r in plain if r.get("is_base") and not check], key=lambda r: (r.get("ts") or 0, r["id"]), reverse=True)
    for i, r in enumerate(bases):                                            # lần chạy gốc: nhánh thường đã ẩn (mới nhất tên "Không nhập gì")
        if legacy_base is None:
            legacy_base = add_branch(_migrated_name(refs, LEGACY_BASE_NAME, r), r, None, None, None, 0)
        else:
            add_branch(_migrated_name(refs, LEGACY_OTHER_BASE_NAME, r), r, None, None, legacy_base, 0)
        summary["branches_added"] += 1
        added += 1
    owner_of = {}
    for b, lst in commits_by_branch(bai_id, refs).items():
        for x in lst:
            owner_of.setdefault(x, b)
    rest = [r for r in grp if pending or not (r.get("is_base") and not check)]
    for r in sorted(rest, key=lambda r: (r.get("ts") or 0, r["id"])):
        pb = (r.get("bai_pending") or {}).get("branch") if pending else None
        role = (r.get("bai_pending") or {}).get("role") if pending else None
        if role in ROLE_NAME and refs.get(ROLE_KEY[role]) not in refs["branches"]:     # lần chạy tạo nhánh vai trò bị lỗi lúc ghi
            owner_of[r["id"]] = add_branch(_migrated_name(refs, ROLE_NAME[role], r), r, None, None, None, 0, role=role)
            summary["branches_added"] += 1
            added += 1
            continue
        if pb and pb in refs["branches"] and pb != refs["main"]:           # đã định ghi vào nhánh có sẵn: dời head
            refs["branches"][pb]["head"] = r["id"]
            commit(pb, r)
            owner_of[r["id"]] = pb
            added += 1
            continue
        fr = r.get("from_run") if r.get("from_run") in in_bai and r.get("from_run") != r["id"] else None
        parent_b = None
        if fr:
            parent_b = next((b for b, v in refs["branches"].items() if v.get("head") == fr), None) or owner_of.get(fr)
        if r.get("fork_step") is not None:
            fstep = int(r["fork_step"])
        elif fr and fr in by_id:
            fstep = by_id[fr].get("stop_step", 0)
        else:
            fstep = _first_op_step(r)
        base = None if check else (r.get("base_run") if r.get("base_run") in in_bai else hist_head)
        if parent_b is None and not check and fr is None and legacy_base:
            parent_b = legacy_base                   # lần chạy từ ảnh chụp bắt đầu, không từ nhánh nào: con của nhánh gốc cũ (như bản 0.1)
        name = _migrated_name(refs, f"Kiểm chứng {r.get('year')}" if check else branch_title(r), r)
        bid = add_branch(name, r, fr, base, parent_b or refs["main"], fstep)
        owner_of[r["id"]] = bid
        summary["branches_added"] += 1
        added += 1
    _log_once(bai_id, logs)                         # log trước, refs sau, runmeta cuối: dừng giữa chừng thì lần sau gom lại và dựng lại đúng các dòng log
    _save(bai_id, refs=refs)
    for r in grp:
        add_to_runmeta(r["id"], bai_id)
    summary["runs_added"] += added
    return "updated" if exists else "created"


def branch_title(r):
    """Tên nhánh cho lần chạy chuyển vào Bài: mô tả thao tác; không có mô tả thì đọc từ đầu vào đã biên dịch, rồi từ ngày chạy."""
    d = " ".join(str(r.get("desc") or "").split())
    if d and d != "—":
        return _short(d, 50)
    ops = r.get("ops") or []
    if ops:
        return _short("; ".join(o["text"] for o in ops[:2]), 50)
    try:
        c = _compiled_of(r["id"], H.read_meta(r["id"]))
        if c and c.get("interventions"):
            return _short(H.describe_compiled(c, r.get("year") or 0), 50)
    except Exception:
        pass
    m = re.match(r"^\d{4}-(\d\d)-(\d\d) (\d\d:\d\d)$", r.get("date") or "")
    return f"Lần chạy {m.group(2)}/{m.group(1)} {m.group(3)}" if m else "Lần chạy cũ"


def _repair_names(runs, dry_run):
    """Nhánh đã chuyển trước đây mang tên "—": đặt lại tên đọc được (chỉ đụng tên "—", không đụng tên người dùng đặt)."""
    if dry_run or not BAI_ROOT.exists():
        return
    by_id = {r["id"]: r for r in runs}
    for d in sorted(BAI_ROOT.iterdir()):
        if not (d.is_dir() and SLUG_RE.match(d.name)):
            continue
        try:
            bai, refs = _load(d.name)
        except (H.UiError, OSError, ValueError):
            continue
        todo = [(k, v) for k, v in refs["branches"].items() if v.get("name") == "—" and v.get("head") in by_id]
        for k, v in todo:
            old, v["name"] = v["name"], _migrated_name(refs, branch_title(by_id[v["head"]]), by_id[v["head"]])
            _save(d.name, refs=refs)
            _log(d.name, "rename", k, v["head"], {"from": old, "to": v["name"]})


def _migrated_name(refs, base, r):
    """Tên nhánh từ mô tả; trùng thì thêm ngày giờ chạy (ví dụ "· 07/12 13:57"), vẫn trùng thì (2), (3)."""
    taken = {b["name"].casefold() for b in refs["branches"].values()}
    if base.casefold() not in taken:
        return base
    m = re.match(r"^\d{4}-(\d\d)-(\d\d) (\d\d:\d\d)$", r.get("date") or "")
    if m:
        base = f"{base} · {m.group(2)}/{m.group(1)} {m.group(3)}"
    return _unique_name(refs, base)


def _branch_id_for_run(refs, run_id):
    """Mã nhánh cho lần chạy chuyển vào: "r-<mã lần chạy>". Mã dài quá 60 ký tự thì cắt kèm băm của cả mã (hai mã dài chung phần đầu
    không đụng nhau); trùng mã nhánh đang có thì thêm -2, -3."""
    full = slugify(run_id, 200)
    bid = "r-" + full
    if len(bid) > 60:
        bid = "r-" + full[:48].strip("-") + "-" + _det_hex(run_id) + _det_hex(run_id + "#")[:2]
    n, base = 2, bid
    while bid in refs["branches"]:
        bid = f"{base}-{n}"
        n += 1
    return bid


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    if argv[:1] != ["migrate"]:
        print("Dùng: python -m ui.bai migrate")
        return 2
    s = migrate()
    print(f"Bài mới: {s['bai_created']}, Bài thêm lần chạy: {s['bai_updated']}, nhánh thêm: {s['branches_added']}, "
          f"lần chạy đã gom: {s['runs_added']}, bỏ qua: {s['runs_skipped']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
