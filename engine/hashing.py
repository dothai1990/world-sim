"""Mã băm của đầu vào, ảnh chụp, mô hình và mã gộp đặt tên thư mục kết quả."""
import hashlib
import json


def input_hash(compiled):
    """sha256 của JSON chuẩn của đầu vào đã biên dịch, bỏ khoá hash (cùng cách với input-compiler/compile.py)."""
    body = {k: v for k, v in compiled.items() if k != "hash"}
    blob = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def run_id(input_h, snapshot_h, fingerprint, runs, options):
    """Mã gộp dùng đặt tên thư mục kết quả (12 ký tự đầu): đầu vào, ảnh chụp, mô hình, số lần chạy và các tuỳ chọn
    làm đổi kết quả (lấy mẫu tham số hay dùng giá trị giữa, ngưỡng dừng). Hai lần chạy khác một trong các thứ đó không chung thư mục."""
    opt = json.dumps(options, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{input_h}:{snapshot_h}:{fingerprint}:{int(runs)}:{opt}".encode("utf-8")).hexdigest()[:12]
