import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_widening_artefact(monkeypatch, tmp_path):
    """Test so nhánh/hiện trạng không phụ thuộc artefact nới dải của hiệu chỉnh thật; test nới dải tự đặt artefact."""
    from scoring import widen
    monkeypatch.setattr(widen, "DEFAULT_PATH", tmp_path / "khong-co-widening.json")
