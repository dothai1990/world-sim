"""Kho số thật niêm phong chỉ calibration/peek.py được nhắc tới (và pipeline/ là nơi ghi kho). Mọi mã khác (engine, scoring, compare, ui, input-compiler,
phần còn lại của calibration) không được chứa từ 'sealed', trừ cấu hình năm `sealed_from`/`sealed_to` và tên file `sealed.yaml` (chỉ để biết năm nào bị khoá)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCAN = ["engine", "scoring", "compare", "ui", "input-compiler", "calibration"]
EXT = {".py", ".js", ".html", ".css", ".yaml", ".yml", ".json"}
ALLOW_FILES = {Path("calibration/peek.py")}                 # đọc kho
ALLOW_DIRS = [Path("pipeline")]                             # nơi ghi kho (không quét thư mục này)
SKIP_DIRS = {"tests", "__pycache__", ".venv", "node_modules", "runs", "screenshots", "runmeta", "out", "trials"}
OK = re.compile(r"sealed(_from|_to|\.yaml)", re.I)


def _files():
    for top in SCAN:
        base = ROOT / top
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.suffix not in EXT or not p.is_file():
                continue
            rel = p.relative_to(ROOT)
            if SKIP_DIRS & set(rel.parts) or rel in ALLOW_FILES or any(rel.is_relative_to(d) for d in ALLOW_DIRS):
                continue
            yield p, rel


def bad_refs(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        stripped = OK.sub("", line)
        if re.search(r"sealed", stripped, re.I):
            out.append((i, line.strip()[:100]))
    return out


def test_no_module_outside_peek_references_the_sealed_store():
    bad = []
    for p, rel in _files():
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for i, line in bad_refs(text):
            bad.append(f"{rel}:{i}: {line}")
    assert not bad, bad


def test_scan_sees_the_expected_trees_and_the_checker_catches_paths():
    files = {str(rel).replace("\\", "/") for _, rel in _files()}
    assert "scoring/score.py" in files and "compare/diff.py" in files and "engine/runner.py" in files and "calibration/heldout.py" in files
    assert "calibration/peek.py" not in files                                   # file được phép
    assert any(f.startswith("ui/") for f in files)
    assert bad_refs('p = ROOT / "data" / "sealed" / "truth"') and bad_refs("from x import SEALED_TRUTH")
    assert not bad_refs("sealed_from: 2010") and not bad_refs('P = "calibration/sealed.yaml"')
    assert bad_refs('{"year": y, "sealed": True}') and bad_refs("if (p.sealed) x = 1;") and bad_refs("const a = { sealed: true };")   # khoá dữ liệu phải gọi là holdout
    assert bad_refs('open(os.path.join("data", "sealed", "truth"))') and bad_refs("p = 'data/sealed/truth'") and bad_refs('x = ROOT / "data" / "sealed"')


def test_peek_is_the_only_calibration_module_that_reads_the_store():
    peek = (ROOT / "calibration" / "peek.py").read_text(encoding="utf-8")
    assert '"sealed" / "truth"' in peek
    others = [p.name for p in (ROOT / "calibration").glob("*.py") if p.name != "peek.py" and re.search(r"sealed", OK.sub("", p.read_text(encoding="utf-8")), re.I)]
    assert others == []
