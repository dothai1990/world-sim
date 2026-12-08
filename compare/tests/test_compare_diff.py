import json

import numpy as np
import pandas as pd
import pytest

from compare import CompareError
from compare.diff import compare_runs, main
from compare.load import Run
from compare_helpers import GROUPS, PROVS, event_frame, input_rec, write_run

K = 1_000_000.0                               # cỡ thu nhập cà phê (USD/năm), lớn hơn thang tuyệt đối trong thresholds.yaml
T, R = 37, 5                                  # 0..36 tháng, 5 lần chạy


def series(const, step_from=None, add=0.0, noise=None):
    a = np.full((T, R), float(const))
    if step_from is not None:
        a[step_from:] += add
    return a


def build(tmp_path, branch_over=None, base_over=None, base_events=None, branch_events=None):
    """Nhánh gốc: mọi thứ hằng. Nhánh thử: nhập giá cà phê x1,5 ở bước 24 (hiện ra ở bản ghi 25), thu nhập cà phê +20 từ bản ghi 26.
    Số dân và rừng không đổi. Hai nhánh giống hệt nhau tới hết bản ghi 24."""
    base_kw = dict(
        region={"econ.coffee_income": series(K), "pop.total": series(1000), "land.forest_frac": series(0.5)},
        province={"econ.coffee_income": np.stack([series(0.6 * K), series(0.4 * K)], axis=2), "pop.total": np.stack([series(600), series(400)], axis=2)},
        world={"price.coffee": series(2.0)},
        interventions=[], events=base_events, run_id="base00000000")
    br_kw = dict(
        region={"econ.coffee_income": series(K, 26, K / 5), "pop.total": series(1000), "land.forest_frac": series(0.5)},
        province={"econ.coffee_income": np.stack([series(0.6 * K, 26, 0.12 * K), series(0.4 * K, 26, 0.08 * K)], axis=2),
                  "pop.total": np.stack([series(600), series(400)], axis=2)},
        world={"price.coffee": series(2.0, 25, 1.0)},
        interventions=[input_rec("price.coffee", 24, 1.5)], events=branch_events, run_id="branch000000")
    base_kw.update(base_over or {})
    br_kw.update(branch_over or {})
    return write_run(tmp_path / "base", **base_kw), write_run(tmp_path / "branch", **br_kw)


def test_end_to_end_known_answers(tmp_path):
    b, n = build(tmp_path)
    res, mapdf = compare_runs(Run(b), Run(n))
    assert res["common_step"] == 36 and res["last_year_step"] == 36 and res["year_steps"] == [12, 24, 36]
    cards = {c["var"]: c for c in res["indicators"]}
    inc = cards["econ.coffee_income"]["region"]["last"]
    assert (inc["base_p50"], inc["branch_p50"], inc["d_p50"], inc["same"], inc["n"], inc["clear"]) == (K, 1.2 * K, K / 5, 5, 5, True)
    pop = cards["pop.total"]["region"]["last"]
    assert pop["d_p50"] == 0 and pop["same"] == 0 and not pop["clear"]
    assert cards["land.forest_frac"]["kind"] == "fraction"
    # từng tỉnh
    assert cards["econ.coffee_income"]["provinces"][PROVS[0]]["last"]["d_p50"] == pytest.approx(0.12 * K)
    assert cards["econ.coffee_income"]["provinces"][PROVS[1]]["last"]["d_p50"] == pytest.approx(0.08 * K)
    # theo từng năm: chưa lệch ở cuối năm 1 và 2 (lệch từ bước 26 > 24 nhưng bước 24 vẫn bằng nhau)
    yrs = cards["econ.coffee_income"]["region"]["years"]
    assert [y["d_p50"] for y in yrs] == [0, 0, K / 5]
    # dòng thời gian: mọi bước, dải hai nhánh
    tl = {t["var"]: t for t in res["timeline"]}["econ.coffee_income"]
    assert len(tl["steps"]) == T and tl["region"]["branch"]["p50"][-1] == 1.2 * K and tl["region"]["base"]["p50"][-1] == K
    assert set(tl["provinces"]) == set(PROVS)
    # vạch lúc nhập
    assert [(m["step"], m["var"], m["side"]) for m in res["marks"]] == [(24, "price.coffee", "them")]
    assert "branch_p50" in inc and "consistent" in inc and inc["significant"]
    assert "nhân 1,5" in res["marks"][0]["label"] and "Giá cà phê thế giới" in res["marks"][0]["label"]


def test_chain_has_lever_root_and_first_clear_with_persistence(tmp_path):
    b, n = build(tmp_path)
    res, _ = compare_runs(Run(b), Run(n))
    order = {o["var"]: o for o in res["chain"]["order"]}
    # thao tác nhập ở bước 24 hiện ra ở bản ghi 25 (bản ghi s = trạng thái sau bước s-1): gốc ở 25, không phải 24
    assert order["price.coffee"]["step"] == 25 and order["price.coffee"]["root"] and order["price.coffee"]["direction"] == 1
    assert order["econ.coffee_income"]["step"] == 26 and order["econ.coffee_income"]["direction"] == 1
    assert "pop.total" not in order and "land.forest_frac" not in order          # không lệch thì không vào chuỗi
    edges = {(e["from"], e["to"]): e["lag"] for e in res["chain"]["edges"]}
    assert edges == {("price.coffee", "econ.coffee_income"): 1}                    # có trong đồ thị cơ chế thật, nguồn sớm hơn đích
    assert [o["var"] for o in res["chain"]["order"]] == ["price.coffee", "econ.coffee_income"]


def test_one_or_two_clear_steps_do_not_count(tmp_path):
    over = {"region": {"econ.coffee_income": _blip(), "pop.total": series(1000), "land.forest_frac": series(0.5)}}
    b, n = build(tmp_path, branch_over=over)
    res, _ = compare_runs(Run(b), Run(n))
    assert "econ.coffee_income" not in {o["var"] for o in res["chain"]["order"]}   # chỉ lệch 2 bước liền


def _blip():
    a = series(K)
    a[30:32] += K / 2
    return a


def test_unrest_risk_is_paired_counts_and_hazard_change(tmp_path):
    base_ev = event_frame([(0, 3, PROVS[0]), (1, 5, PROVS[0]), (0, 15, PROVS[1])])
    br_ev = event_frame([(0, 3, PROVS[0]), (2, 6, PROVS[0]), (3, 7, PROVS[0]), (0, 15, PROVS[1])])    # gốc có 0,1; nhánh có 0,2,3
    hz_b = np.stack([series(0.02), series(0.01)], axis=2)
    hz_n = hz_b.copy()
    hz_n[25:, :, 0] += 0.01                                                                      # tỉnh 0: +1 điểm % từ bản ghi 25 (sau bước nhập 24)
    b, n = build(tmp_path, base_events=base_ev, branch_events=br_ev,
                 base_over={"province": {"econ.coffee_income": np.stack([series(0.6 * K), series(0.4 * K)], axis=2), "event.unrest_hazard": hz_b}},
                 branch_over={"province": {"econ.coffee_income": np.stack([series(0.6 * K), series(0.4 * K)], axis=2), "event.unrest_hazard": hz_n}})
    res, _ = compare_runs(Run(b), Run(n))
    u = res["unrest"]
    assert [y["step"] for y in u["years"]] == [0, 12, 24]                           # cửa sổ 12 tháng phải nằm trọn trong 36 bước
    y0, y1 = u["years"][0], u["years"][1]
    assert (y0["more"][PROVS[0]], y0["fewer"][PROVS[0]]) == (2, 1)                    # thêm lần chạy 2 và 3; bớt lần chạy 1
    assert y0["base"][PROVS[0]] == pytest.approx(0.4) and y0["branch"][PROVS[0]] == pytest.approx(0.6)   # tỷ lệ riêng vẫn trong json
    assert (y0["more"][PROVS[1]], y0["fewer"][PROVS[1]]) == (0, 0)
    assert (y1["more"][PROVS[1]], y1["fewer"][PROVS[1]]) == (0, 0) and y1["more"]["REGION"] == 0
    # nguy cơ: cửa sổ năm 0 dùng bản ghi 1..12 và năm 1 dùng 13..24 (chưa đổi); năm 2 dùng 25..36 (+0,01)
    y2 = u["years"][2]
    assert y0["hazard"][PROVS[0]]["d_p50"] == 0 and y1["hazard"][PROVS[0]]["d_p50"] == 0
    assert y2["hazard"][PROVS[0]]["d_p50"] == pytest.approx(0.01, abs=1e-6) and y2["hazard"][PROVS[0]]["same"] == 5
    assert y2["hazard"][PROVS[1]]["d_p50"] == 0
    md = (lambda: __import__("compare.report", fromlist=["x"]).render_md(res))()
    assert "thêm 2, bớt 1" in md and "Nguy cơ bất ổn mỗi tháng" in md


def test_ethnic_pooling_and_paired_diff_by_group(tmp_path):
    # 3 nhóm: KINH 900, EDE 90... ETH.OTHER luôn vào Nhóm khác; nhóm dưới 1% cũng gộp
    gb = np.zeros((T, R, 3))
    gb[..., 0], gb[..., 1], gb[..., 2] = 9000.0, 990.0, 10.0                       # ETH.OTHER chiếm 0,1%
    gn = gb.copy()
    gn[26:, :, 0] += 300.0
    gn[26:, :, 2] += 1.0
    b, n = build(tmp_path, base_over={"region": {"pop.group": gb, "econ.coffee_income": series(K), "pop.total": series(1000), "land.forest_frac": series(0.5)}},
                 branch_over={"region": {"pop.group": gn, "econ.coffee_income": series(K), "pop.total": series(1000), "land.forest_frac": series(0.5)}})
    res, _ = compare_runs(Run(b), Run(n))
    g = res["groups"]
    ids = [it["id"] for it in g["items"]]
    assert ids == ["ETH.KINH", "ETH.EDE", "OTHER"] and g["pooled"] == ["ETH.OTHER"]
    kinh = g["items"][0]["region"]["last"]
    assert kinh["d_p50"] == 300 and kinh["clear"] and g["items"][1]["region"]["last"]["d_p50"] == 0
    assert g["items"][2]["label"] == "Nhóm khác" and g["items"][2]["region"]["last"]["d_p50"] == 1.0


def test_map_parquet_has_paired_median_and_same_sign_share(tmp_path):
    cb = np.zeros((4, R, 2)) + 10.0                                                    # 4 mốc năm: 0, 12, 24, 36
    cn = cb.copy()
    cn[3, :, 0] += np.array([1, 2, 3, 4, -1])                                         # ô c0 ở bước 36: chênh lệch +1 +2 +3 +4 -1
    b, n = build(tmp_path, base_over={"cell": {"pop.total": cb}}, branch_over={"cell": {"pop.total": cn}})
    res, df = compare_runs(Run(b), Run(n))
    row = df[(df["var"] == "pop.total") & (df["step"] == 36) & (df["cell_id"] == "c0")].iloc[0]
    assert row["diff_p50"] == 2 and row["same_sign"] == pytest.approx(0.8)
    other = df[(df["var"] == "pop.total") & (df["step"] == 36) & (df["cell_id"] == "c1")].iloc[0]
    assert other["diff_p50"] == 0 and other["same_sign"] == 0
    assert df["step"].max() == 36 and set(df["step"]) == {12, 24, 36}


def test_compare_only_over_common_steps_and_notes_early_stop(tmp_path):
    b, n = build(tmp_path)
    short = write_run(tmp_path / "short", region={"econ.coffee_income": series(K)[:31], "pop.total": series(1000)[:31], "land.forest_frac": series(0.5)[:31]},
                      stop_step=30, run_id="branch000000", stop_reason="branch", interventions=[input_rec("price.coffee", 24, 1.5)])
    res, _ = compare_runs(Run(b), Run(short))
    assert res["common_step"] == 30 and res["last_year_step"] == 24
    assert any("chỉ so tới bước 30" in x for x in res["notes"]) and any("điểm rẽ nhánh" in x for x in res["notes"])


def test_cli_writes_deterministic_files_atomically(tmp_path, capsys):
    b, n = build(tmp_path)
    assert main([str(b), str(n)]) == 0
    out = capsys.readouterr().out
    assert "Chuỗi lan truyền" in out
    files = sorted(p.name for p in n.iterdir() if p.name.startswith("compare-"))
    assert files == ["compare-base00000000-map.parquet", "compare-base00000000.json", "compare-base00000000.md"]
    assert not list(n.glob("*.tmp"))
    first = {f: (n / f).read_bytes() for f in files}
    assert main([str(b), str(n)]) == 0
    assert {f: (n / f).read_bytes() for f in files} == first                        # chạy lại ra đúng từng byte
    md = (n / "compare-base00000000.md").read_text(encoding="utf-8")
    d = json.loads((n / "compare-base00000000.json").read_text(encoding="utf-8"))
    assert d["schema"] == "wsim-compare/0.1" and "Thẻ tác động" in md and "Chuỗi lan truyền" in md and "Theo dân tộc" in md
    assert "!" not in md and "econ." not in md and "price.coffee" not in md        # chữ cho người học, không lộ mã biến
    assert "nhiễu" not in md.lower() and "Đáng kể" in md and "Cùng chiều" in md and "Nhánh này |" not in md.split("## Từng tỉnh")[0].split("## Thẻ tác động")[1].split("###")[0]
    assert "1,5" in md                                                              # số kiểu Việt Nam


@pytest.mark.parametrize("what,expect", [
    ({"snap_hash": "z" * 64}, "ảnh chụp khác nhau"),
    ({"fingerprint": "g" * 64}, "dấu vân tay mô hình khác"),
    ({"runs": 4}, "số lần chạy khác nhau (5 và 4)"),
    ({"snap_id": "REG.TEST@2001", "year": 2001}, "thời điểm khác nhau"),
])
def test_refuses_runs_that_cannot_be_compared(tmp_path, capsys, what, expect):
    b, _ = build(tmp_path)
    kw = dict(region={"econ.coffee_income": series(K)[:, :what.get("runs", R)]}, run_id="other0000000", **what)
    other = write_run(tmp_path / "other", **kw)
    assert main([str(b), str(other)]) == 1
    err = capsys.readouterr().err
    assert expect in err and err.strip().count("\n") == 0                           # một câu, một dòng
    assert not list(other.glob("compare-*"))                                         # không ghi gì


def test_refuses_same_run_by_directory(tmp_path, capsys):
    b, _ = build(tmp_path)
    assert main([str(b), str(b)]) == 1
    assert "cùng một lần chạy" in capsys.readouterr().err
    assert main([str(b), str(b / ".." / "base")]) == 1                                # cùng thư mục viết kiểu khác
    assert "cùng một lần chạy" in capsys.readouterr().err


def test_same_run_id_in_two_different_dirs_is_not_refused(tmp_path):
    b, n = build(tmp_path, branch_over={"run_id": "base00000000"})                     # trùng mã nhưng là hai thư mục
    res, _ = compare_runs(Run(b), Run(n))
    assert res["common_step"] == 36


def test_refuses_when_sampled_parameters_differ(tmp_path, capsys):
    b, n = build(tmp_path, branch_over={"params_hash": "q" * 64})
    assert main([str(b), str(n)]) == 1
    err = capsys.readouterr().err
    assert "bộ tham số" in err and err.strip().count("\n") == 0 and not list(n.glob("compare-*"))


def test_refuses_when_runs_are_not_identical_before_the_first_changed_lever(tmp_path, capsys):
    bad = series(1000)
    bad[10:, 2] += 1.0                                                                 # lần chạy 2 lệch từ bản ghi 10, trước bước nhập 24
    b, n = build(tmp_path, branch_over={"region": {"econ.coffee_income": series(K, 26, K / 5), "pop.total": bad, "land.forest_frac": series(0.5)}})
    assert main([str(b), str(n)]) == 1
    err = capsys.readouterr().err.strip()
    assert err == "Hai nhánh không dùng cùng chuỗi ngẫu nhiên, hãy chạy lại cả hai."
    assert not list(n.glob("compare-*"))


def test_guard_allows_differences_after_the_changed_lever_step(tmp_path):
    late = series(1000)
    late[25:, 2] += 1.0                                                                # lệch từ bản ghi 25 = sau bước nhập 24: hợp lệ
    b, n = build(tmp_path, branch_over={"region": {"econ.coffee_income": series(K, 26, K / 5), "pop.total": late, "land.forest_frac": series(0.5)}})
    compare_runs(Run(b), Run(n))
    early = series(1000)
    early[24:, 2] += 1.0                                                               # lệch từ bản ghi 24 (tức còn thuộc phần "trước hoặc tại bước nhập"): phải bị từ chối
    b2, n2 = build(tmp_path / "x", branch_over={"region": {"econ.coffee_income": series(K, 26, K / 5), "pop.total": early, "land.forest_frac": series(0.5)}})
    with pytest.raises(CompareError):
        compare_runs(Run(b2), Run(n2))


def test_stale_compare_files_for_same_base_are_replaced(tmp_path):
    b, n = build(tmp_path)
    (n / "compare-base00000000.old.txt").write_text("cu", encoding="utf-8")
    (n / "compare-other.json").write_text("khac", encoding="utf-8")
    assert main([str(b), str(n)]) == 0
    assert not (n / "compare-base00000000.old.txt").exists() and (n / "compare-other.json").exists()


def test_chain_is_also_computed_per_province_and_shown_for_targeted_provinces(tmp_path):
    rec = dict(input_rec("econ.coffee_income", 24, 1.2), target=PROVS[0])                # thao tác nhắm riêng một tỉnh
    b, n = build(tmp_path, branch_over={"interventions": [rec]})
    res, _ = compare_runs(Run(b), Run(n))
    assert res["targeted_provinces"] == [PROVS[0]] and set(res["chain_provinces"]) == set(PROVS)
    j = res["chain_provinces"][PROVS[0]]
    assert "econ.coffee_income" in {o["var"] for o in j["order"]}
    from compare.report import render_md
    assert "Đắk Lắk (nhắm riêng)" in render_md(res)


def test_top_province_is_shown_when_region_chain_has_only_the_root(tmp_path):
    # chỉ giá cà phê (đòn bẩy) đổi, không biến nào lệch rõ ràng ở cả vùng; tỉnh 0 đổi tương đối nhiều hơn tỉnh 1 ở thu nhập, nhưng không nhất quán
    base_p = np.stack([series(0.6 * K), series(0.4 * K)], axis=2)
    br_p = np.stack([series(0.6 * K, 26, 0.12 * K), series(0.4 * K, 26, 0.001 * K)], axis=2)
    b, n = build(tmp_path, branch_over={"region": {"econ.coffee_income": series(K), "pop.total": series(1000), "land.forest_frac": series(0.5)}, "province": {"econ.coffee_income": br_p, "pop.total": np.stack([series(600), series(400)], axis=2)}})
    res, _ = compare_runs(Run(b), Run(n))
    assert [o["var"] for o in res["chain"]["order"]] == ["price.coffee"] and res["top_province"] == PROVS[0]
    from compare.report import render_md
    assert "Đắk Lắk (thay đổi tương đối lớn nhất)" in render_md(res)


def test_lever_root_is_first_record_with_effect(tmp_path):
    b, n = build(tmp_path)
    res, _ = compare_runs(Run(b), Run(n))
    mark = res["marks"][0]
    root = next(o for o in res["chain"]["order"] if o["root"])
    assert mark["step"] == 24 and root["step"] == 25                                    # bước nhập k -> bản ghi k+1
    tl = {t["var"]: t for t in res["timeline"]}
    inc = {c["var"]: c for c in res["indicators"]}["econ.coffee_income"]
    first_diff = next(i for i, y in enumerate(tl["econ.coffee_income"]["region"]["branch"]["p50"]) if y != K)
    assert first_diff == 26 and res["chain"]["edges"][0]["lag"] == 1                    # income lệch ở bản ghi 26: trễ 1 tháng sau gốc


def test_refuses_run_without_members_file(tmp_path, capsys):
    b, n = build(tmp_path)
    (n / "members.npz").unlink()
    assert main([str(b), str(n)]) == 1
    assert "members.npz" in capsys.readouterr().err


def test_refuses_when_no_full_year_in_common(tmp_path, capsys):
    b, _ = build(tmp_path)
    tiny = write_run(tmp_path / "tiny", region={"pop.total": series(1000)[:7]}, stop_step=6, run_id="tiny00000000")
    assert main([str(b), str(tiny)]) == 1
    assert "trọn một năm" in capsys.readouterr().err
