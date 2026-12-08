"""Mã hiệu chỉnh không bao giờ đọc số thật từ năm kiểm tra (>= TEST_START) trở đi, kể cả qua số nội suy (anchor_hi)."""
import re
from pathlib import Path

import pandas as pd
import pytest

from calibration import config as C
from calibration.truthguard import TruthLeak, check_raw, load_truth_capped

CAL = Path(C.ROOT) / "calibration"
TRAIN_MODULES = ["evaluate.py", "search.py", "finalize.py", "screen.py"]


def _raw(var):
    from scoring import data as D
    return D.load_truth(C.TRUTH, var)


@pytest.mark.parametrize("var", list(C.TARGET_VARS) + ["price.coffee", "clim.precip_anom"])
def test_capped_truth_has_no_test_years_or_anchors(var):
    df = load_truth_capped(C.TRUTH, var, C.TEST_START)
    assert df is not None and len(df) > 0
    assert df["year"].max() < C.TEST_START
    assert df["anchor_hi"].max() < C.TEST_START          # không dòng nội suy nào mang mốc >= 1999


def test_hyde_interpolated_rows_dropped_from_training():
    """pop/crop 1991-1999 là nội suy giữa 1990 và 2000: bị bỏ hẳn, chỉ còn mốc đo 1990."""
    for var in ("pop.total", "land.crop_frac"):
        df = load_truth_capped(C.TRUTH, var, C.TEST_START)
        h = df[df["source"].str.startswith("HYDE")]
        assert set(h["year"]) == {1990}
        w = _raw(var)
        assert ((w["year"].between(1991, 1999)) & (w["anchor_hi"] == 2000)).any()       # trước khi lọc thì có
    assert "pop.total" not in C.TRAIN_VARS and "land.crop_frac" not in C.TRAIN_VARS


def _fake(years, lo, hi, conf="grey", source="s (nội suy)"):
    return pd.DataFrame({"level": "region", "unit_id": "x", "year": years, "value": 1.0, "source": source, "conf": conf,
                         "group": "s", "anchor_lo": lo, "anchor_hi": hi, "anchors_declared": True})


def test_guard_drops_fake_interpolated_series(monkeypatch):
    """Chuỗi nội suy giả: 1991..1998 nội suy giữa mốc 1990 và 2000 (anchor_hi=2000 >= cutoff) -> phải bị bỏ dù năm < cutoff."""
    from calibration import truthguard as T
    ys = [1989, 1990, 2000, 2001]
    meas = _fake(ys, ys, ys, conf="yellow", source="s")
    interp = _fake(list(range(1991, 2000)), 1990, 2000)
    monkeypatch.setattr(T.D, "load_truth", lambda *a, **k: pd.concat([meas, interp], ignore_index=True))
    out = T.load_truth_capped("x", "v", 1999)
    assert sorted(out["year"]) == [1989, 1990]                      # 1991-1998 nội suy bị bỏ, 1999+ bị bỏ
    assert T.DROPPED["v"] == 8                                      # 1991..1998 bị bỏ vì anchor_hi >= cutoff (báo cáo)
    inner = pd.concat([meas, _fake([1982, 1983], 1980, 1989)], ignore_index=True)     # nội suy giữa hai mốc đều < cutoff
    monkeypatch.setattr(T.D, "load_truth", lambda *a, **k: inner)
    assert 1982 in set(T.load_truth_capped("x", "v", 1999)["year"])
    assert 1982 not in set(T.load_truth_capped("x", "v", 1999, measured_only=True)["year"])


def test_guard_check_runs_before_filter(monkeypatch):
    """Kiểm tra rò rỉ chạy trên dữ liệu THÔ (trước khi lọc), và dữ liệu thiếu anchor hay gắn nhãn sai bị từ chối ngay."""
    from calibration import truthguard as T
    ys = [1991, 2001]
    raw = _fake(ys, ys, ys, conf="yellow", source="s")
    seen = []
    orig = T.check_raw
    monkeypatch.setattr(T, "check_raw", lambda df, cutoff, var="?": (seen.append(len(df)), orig(df, cutoff, var))[1])
    monkeypatch.setattr(T.D, "load_truth", lambda *a, **k: raw)
    out = T.load_truth_capped("x", "v", 1999)
    assert seen == [2] and len(out) == 1                              # thấy cả dòng 2001 (chưa lọc), kết quả chỉ còn 1991
    monkeypatch.setattr(T, "check_raw", orig)
    noanchor = raw.drop(columns=["anchor_lo", "anchor_hi", "anchors_declared"])
    monkeypatch.setattr(T.D, "load_truth", lambda *a, **k: noanchor)
    with pytest.raises(TruthLeak):
        T.load_truth_capped("x", "v", 1999)
    mislabel = _fake([1995], 1990, 2000, conf="green")               # nội suy nhưng nhãn green
    monkeypatch.setattr(T.D, "load_truth", lambda *a, **k: mislabel)
    with pytest.raises(TruthLeak):
        T.load_truth_capped("x", "v", 1999)
    with pytest.raises(TruthLeak):
        check_raw(_fake([1995], 1996, 1997), 1999, "v")                # anchor_lo > year


def test_uncapped_only_in_heldout():
    # chỉ heldout.py/peek.py được đọc số thật không giới hạn; mã huấn luyện không nhắc đường dẫn số thật trực tiếp
    for f in CAL.glob("*.py"):
        txt = f.read_text(encoding="utf-8")
        if f.name in ("heldout.py", "peek.py", "truthguard.py", "config.py"):
            continue
        assert "read_parquet" not in txt, f.name
        assert not re.search(r"load_truth_capped\([^)]*None[^)]*\)", txt), f.name
        assert "D.load_truth(" not in txt, f.name
    for name in TRAIN_MODULES:
        txt = (CAL / name).read_text(encoding="utf-8")
        assert "data/truth" not in txt and "events.csv" not in txt


def test_evaluator_sees_only_train_years_and_measured_rows():
    from calibration.evaluate import RollingEvaluator
    ev = RollingEvaluator()
    seen = set()
    for e in ev.evs.values():
        for lv in e.truth_levels.values():
            for df in lv.values():
                seen |= set(int(y) for y in df["year"])
                assert (df["anchor_lo"] == df["anchor_hi"]).all() and (df["anchor_hi"] < C.TEST_START).all()
        assert e.years[-1] < C.TEST_START
    assert seen and max(seen) < C.TEST_START
    # số dân và đất canh tác không có tín hiệu huấn luyện; chỉ rừng và cà phê
    in_train = {v for e in ev.evs.values() for (v, _g) in e.truth_levels}
    assert in_train == set(C.TRAIN_VARS) == {"land.forest_frac", "land.coffee_ha"}
    assert set(ev.origins) == {1991, 1993, 1995}
