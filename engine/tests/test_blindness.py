import re
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]


def test_engine_never_mentions_truth():
    """D14: mã engine không được nhắc tới kho lịch sử thật (data/truth)."""
    bad = []
    for f in ENGINE.rglob("*"):
        if f.suffix not in (".py", ".yaml", ".yml", ".json", ".md", ".txt") or "tests" in f.relative_to(ENGINE).parts \
                or "__pycache__" in f.parts:
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"truth", text, re.IGNORECASE):
            bad.append(str(f.relative_to(ENGINE)))
    assert not bad, f"Các file nhắc tới truth: {bad}"


def test_engine_reads_only_snapshot_files():
    """Chỉ đọc file trong thư mục ảnh chụp: không có đường dẫn data/ nào được ghi cứng trong mã engine."""
    hits = []
    for f in ENGINE.rglob("*.py"):
        if "tests" in f.relative_to(ENGINE).parts:
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"['\"]data[/\\]", line) and "snapshots_synth" not in line:
                hits.append(f"{f.name}:{i}")
    assert not hits, hits
