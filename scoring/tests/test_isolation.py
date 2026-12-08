import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name
        elif isinstance(node, ast.ImportFrom):
            yield ("." * node.level) + (node.module or "")


def test_engine_does_not_import_scoring():
    bad = []
    for f in (ROOT / "engine").rglob("*.py"):
        if "tests" in f.relative_to(ROOT / "engine").parts:
            continue
        for name in _imports(f):
            if name.lstrip(".").split(".")[0] == "scoring":
                bad.append(f"{f.name}: {name}")
    assert not bad, bad


def test_engine_has_no_scoring_reference_at_all():
    for f in (ROOT / "engine").rglob("*.py"):
        if "tests" in f.relative_to(ROOT / "engine").parts:
            continue
        assert "scoring" not in f.read_text(encoding="utf-8").lower(), f.name


def test_scoring_does_not_import_engine_runtime():
    """Bộ chấm điểm chỉ đọc file kết quả, không nạp engine (không cần engine chạy được để chấm)."""
    for f in (ROOT / "scoring").glob("*.py"):
        for name in _imports(f):
            assert name.lstrip(".").split(".")[0] != "engine", f"{f.name}: {name}"
