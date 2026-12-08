import numpy as np
import pytest

from scoring.metrics import brier, coverage_flags, pinball, qscore, skill


def test_pinball_known_values():
    # y = 10, q = 8: thấp hơn số thật 2 đơn vị
    assert pinball(10, 8, 0.1) == pytest.approx(0.2)
    assert pinball(10, 8, 0.9) == pytest.approx(1.8)
    # q = 12: cao hơn số thật 2 đơn vị
    assert pinball(10, 12, 0.1) == pytest.approx(1.8)
    assert pinball(10, 12, 0.9) == pytest.approx(0.2)


def test_qscore_hand_computed():
    # y=10, p10=8 (0.2), p50=9 (0.5), p90=12 (0.2): 2 * (0.2+0.5+0.2)/3 = 0.6
    assert qscore(10, 8, 9, 12) == pytest.approx(0.6)


def test_qscore_point_forecast_equals_abs_error():
    rng = np.random.default_rng(1)
    y = rng.normal(size=200) * 50
    x = rng.normal(size=200) * 50
    assert np.allclose(qscore(y, x, x, x), np.abs(y - x))


def test_coverage_flags_counts():
    y = np.array([1.0, 5.0, 9.0, 10.0, 0.0, 20.0])
    below, above, inside = coverage_flags(y, np.full(6, 1.0), np.full(6, 10.0))
    # biên p10 và p90 tính là nằm trong khoảng
    assert below.tolist() == [False, False, False, False, True, False]
    assert above.tolist() == [False, False, False, False, False, True]
    assert inside.sum() == 4
    assert (below | above | inside).all() and not (below & above).any()


def test_brier_and_skill():
    assert brier([0.5, 0.0], [1, 0]) == pytest.approx(0.125)
    assert skill(1.0, 4.0) == pytest.approx(0.75)
    assert skill(5.0, 4.0) == pytest.approx(-0.25)
    assert skill(1.0, 0.0) is None
    assert skill(1.0, None) is None
