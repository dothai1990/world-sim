import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from engine_helpers import SNAP  # noqa: F401
from engine import synth
from engine.loader import load_model
from engine.snapshot import load_snapshot
from engine.state import Layout


@pytest.fixture(scope="session")
def snap_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("snapshots")
    synth.make_snapshot(root)
    return root


@pytest.fixture(scope="session")
def model():
    return load_model()


@pytest.fixture(scope="session")
def snapshot(snap_root):
    return load_snapshot(snap_root / SNAP)


@pytest.fixture(scope="session")
def layout(snapshot):
    return Layout(snapshot)
