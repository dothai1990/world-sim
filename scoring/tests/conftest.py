import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scoring_helpers import World  # noqa: E402


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture(autouse=True)
def _no_widening_artefact(monkeypatch, tmp_path):
    """Test chấm điểm không phụ thuộc artefact nới dải của hiệu chỉnh thật (calibration/widening.json)."""
    from scoring import widen
    monkeypatch.setattr(widen, "DEFAULT_PATH", tmp_path / "khong-co-widening.json")
