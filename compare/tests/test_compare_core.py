import numpy as np
import pytest

from compare import core
from compare.diff import load_config

CFG = load_config()


def test_paired_diff_and_same_sign_count():
    base = np.array([[10, 10, 10, 10, 10]], dtype=float)
    branch = np.array([[11, 12, 13, 14, 9]], dtype=float)           # chênh lệch +1 +2 +3 +4 -1
    pr = core.paired(base, branch)
    assert pr["n"] == 5
    assert pr["d_p50"][0] == 2.0
    assert pr["same"][0] == 4                                     # 4 trong 5 lần chạy cùng dấu dương
    assert pr["d_p10"][0] == pytest.approx(np.percentile([1, 2, 3, 4, -1], 10))
    assert pr["d_p90"][0] == pytest.approx(np.percentile([1, 2, 3, 4, -1], 90))
    assert pr["base_p50"][0] == 10 and pr["branch_p50"][0] == 12


def test_paired_is_run_by_run_not_by_quantiles():
    # hai nhánh cùng phân bố nhưng ghép lệch lần chạy: chênh lệch theo cặp khác 0 dù p50 hai nhánh bằng nhau
    base = np.array([[1.0, 2.0, 3.0]])
    branch = np.array([[3.0, 2.0, 1.0]])
    pr = core.paired(base, branch)
    assert pr["base_p50"][0] == pr["branch_p50"][0]
    assert pr["d_p10"][0] < 0 < pr["d_p90"][0] and pr["d_p50"][0] == 0 and pr["same"][0] == 0


def test_identical_runs_have_zero_difference_and_no_same_sign():
    x = np.random.default_rng(1).normal(size=(4, 6))
    pr = core.paired(x, x)
    assert (pr["d_p50"] == 0).all() and (pr["same"] == 0).all()
    assert not core.is_clear(pr, "count", CFG).any()


def test_size_rule_count_relative_one_percent_and_absolute_scale():
    base = np.full((1, 5), 1000.0)
    small = core.paired(base, base + 5.0)                         # 0,5% < 1%
    big = core.paired(base, base + 20.0)                          # 2% > 1%
    edge = core.paired(base, base + 10.0)                         # đúng bằng ngưỡng: chưa đủ (phải lớn hơn)
    assert not core.annotate(small, "count", CFG, "x.unknown")["significant"][0]
    assert core.annotate(big, "count", CFG, "x.unknown")["significant"][0]
    assert not core.annotate(edge, "count", CFG, "x.unknown")["significant"][0]
    # gốc gần 0: thang tuyệt đối của biến chặn các thay đổi li ti (pop.total: 100 người)
    tiny = core.paired(np.full((1, 5), 0.5), np.full((1, 5), 0.5) + 0.2)
    assert not core.annotate(tiny, "count", CFG, "pop.total")["significant"][0]
    assert core.annotate(core.paired(np.full((1, 5), 0.5), np.full((1, 5), 0.5) + 300.0), "count", CFG, "pop.total")["significant"][0]


def test_size_rule_default_scale_is_share_of_series_peak():
    base = np.array([[0.0] * 5, [1000.0] * 5])                    # biến không có thang riêng: 0,2% của đỉnh = 2
    d = np.array([[1.0] * 5, [1.0] * 5])
    pr = core.annotate(core.paired(base, base + d), "count", CFG, "x.unknown")
    assert list(pr["significant"]) == [False, False]              # +1 < 2 (và < 1% của 1000 = 10)
    pr = core.annotate(core.paired(base, base + 3.0), "count", CFG, "x.unknown")
    assert pr["significant"][0] and not pr["significant"][1]       # +3 > 2 ở gốc 0; nhưng < 10 ở gốc 1000


def test_size_rule_fraction_is_max_of_absolute_and_ten_percent_of_base():
    base = np.full((1, 5), 0.5)
    assert not core.annotate(core.paired(base, base + 0.04), "fraction", CFG)["significant"][0]   # 10% của 0,5 = 0,05
    assert core.annotate(core.paired(base, base + 0.06), "fraction", CFG)["significant"][0]
    low = np.full((1, 5), 0.01)                                                                    # gốc nhỏ: ngưỡng tuyệt đối 0,005
    assert not core.annotate(core.paired(low, low + 0.004), "fraction", CFG)["significant"][0]
    assert core.annotate(core.paired(low, low + 0.006), "fraction", CFG)["significant"][0]
    p = np.full((1, 5), 0.2)                                                                       # xác suất: 10% tương đối
    assert not core.annotate(core.paired(p, p + 0.015), "probability", CFG)["significant"][0]
    assert core.annotate(core.paired(p, p + 0.025), "probability", CFG)["significant"][0]


def test_consistent_and_significant_are_separate_and_clear_needs_both():
    base = np.full((1, 10), 1000.0)
    eight = np.array([[100] * 8 + [-1] * 2], dtype=float)         # 8/10 cùng chiều, lớn
    seven = np.array([[100] * 7 + [-1] * 3], dtype=float)         # 7/10
    r8 = core.annotate(core.paired(base, base + eight), "count", CFG, "x.unknown")
    r7 = core.annotate(core.paired(base, base + seven), "count", CFG, "x.unknown")
    assert r8["consistent"][0] and r8["significant"][0] and r8["clear"][0]
    assert not r7["consistent"][0] and r7["significant"][0] and not r7["clear"][0]
    small = core.annotate(core.paired(base, base + 1.0), "count", CFG, "x.unknown")                # nhất quán 10/10 nhưng nhỏ
    assert small["consistent"][0] and not small["significant"][0] and not small["clear"][0]


def test_var_kind_from_range_unit_or_probability_list():
    assert core.var_kind({"range": [0, 1], "unit": "x"}) == "fraction"
    assert core.var_kind({"range": None, "unit": "0–1"}) == "fraction"
    assert core.var_kind({"range": [0, 1e9], "unit": "người"}) == "count"
    assert core.var_kind({}) == "count"
    assert core.var_kind({"range": [0, 1]}, "event.unrest_p12", CFG) == "probability"


def test_first_clear_needs_three_consecutive_steps():
    steps = list(range(8))
    assert core.first_clear([0, 1, 1, 0, 1, 1, 1, 0], steps, 3) == 4          # đoạn 1,1 đầu quá ngắn
    assert core.first_clear([0, 1, 1, 1, 1, 0, 0, 0], steps, 3) == 1
    assert core.first_clear([1, 1, 0, 1, 1, 0, 1, 1], steps, 3) is None
    assert core.first_clear([0] * 8, steps, 3) is None
    assert core.first_clear([0, 0, 0, 0, 0, 0, 1, 1], steps, 3) is None         # chưa đủ 3 bước tới hết dữ liệu
    assert core.first_clear([1, 1, 1], [0, 1, 2], 3) == 0
    assert core.first_clear([1, 1, 1], [0, 12, 24], 3) is None                  # không liền bước thì không tính


class FakeMech:
    def __init__(self, reads, writes, reads_prev=()):
        self.reads, self.writes, self.reads_prev = reads, writes, list(reads_prev)


def test_graph_edges_from_mechanisms_skip_self_and_mark_reads_prev():
    mechs = {"m1": FakeMech(["a", "b"], ["c"]), "m2": FakeMech(["c", "d"], ["d", "e"], reads_prev=["d"])}
    g = core.graph_edges(mechs, ["m1", "m2"])
    assert g.edges == [("a", "c", "m1", False), ("b", "c", "m1", False), ("c", "d", "m2", False),
                       ("c", "e", "m2", False), ("d", "e", "m2", True)]
    assert g.writer_pos == {"c": 0, "d": 1, "e": 1} and g.rank("a") == -1


def test_chain_keeps_only_graph_edges_between_clear_vars_in_time_order():
    mechs = {"m1": FakeMech(["a"], ["b"]), "m2": FakeMech(["b"], ["c"]), "m3": FakeMech(["a"], ["c"]), "m4": FakeMech(["d"], ["c"]),
             "m5": FakeMech(["c"], ["a2"]), "m6": FakeMech(["c"], ["e"]), "m7": FakeMech(["x"], ["y"])}
    g = core.graph_edges(mechs, ["m1", "m2", "m3", "m4", "m5", "m6", "m7"])
    first = {"a": 0, "b": 2, "c": 2, "e": 5}                                  # d chưa rõ ràng, x và y không có mặt
    nodes, kept, parent = core.chain(first, g)
    assert set(nodes) == {"a", "b", "c", "e"}
    pairs = {(e["from"], e["to"]): e["lag"] for e in kept}
    assert pairs == {("a", "b"): 2, ("a", "c"): 2, ("b", "c"): 0, ("c", "e"): 3}
    assert ("d", "c") not in pairs                                            # nguồn không rõ ràng
    assert parent["a"] is None and parent["b"] == "a" and parent["c"] == "b" and parent["e"] == "c"


def test_chain_lag_zero_edge_needs_writer_order_and_not_reads_prev():
    # a, b cùng tháng. m_a ghi a, m_b đọc a ghi b: nối a->b chỉ khi m_a chạy trước m_b
    mechs = {"m_a": FakeMech([], ["a"]), "m_b": FakeMech(["a"], ["b"])}
    first = {"a": 5, "b": 5}
    _, kept, _ = core.chain(first, core.graph_edges(mechs, ["m_a", "m_b"]))
    assert [(e["from"], e["to"]) for e in kept] == [("a", "b")]
    _, kept, _ = core.chain(first, core.graph_edges(mechs, ["m_b", "m_a"]))              # m_b chạy trước: a chỉ tới bước sau
    assert kept == []
    mechs_prev = {"m_a": FakeMech([], ["a"]), "m_b": FakeMech(["a"], ["b"], reads_prev=["a"])}
    _, kept, _ = core.chain(first, core.graph_edges(mechs_prev, ["m_a", "m_b"]))         # đọc giá trị bước trước
    assert kept == []
    _, kept, _ = core.chain({"a": 5, "b": 6}, core.graph_edges(mechs_prev, ["m_a", "m_b"]))   # nhưng cách một tháng thì nối
    assert [e["lag"] for e in kept] == [1]


def test_chain_mutual_same_month_edges_keep_every_node():
    # revenue_ha <-> coffee_ha cùng tháng: cơ chế ghi revenue_ha chạy trước; income đọc cả hai
    mechs = {"m_price": FakeMech(["price"], ["revenue_ha"]), "m_land": FakeMech(["revenue_ha"], ["coffee_ha"]),
             "m_back": FakeMech(["coffee_ha"], ["revenue_ha"], reads_prev=["coffee_ha"]), "m_inc": FakeMech(["revenue_ha", "coffee_ha"], ["income"])}
    g = core.graph_edges(mechs, ["m_price", "m_land", "m_back", "m_inc"])
    first = {"price": 36, "revenue_ha": 37, "coffee_ha": 37, "income": 37}
    nodes, kept, parent = core.chain(first, g)
    assert set(nodes) == set(first) and nodes[0] == "price"
    # mọi biến có đường về gốc, không có vòng
    for v in nodes:
        seen, cur = set(), v
        while parent[cur] is not None:
            assert cur not in seen
            seen.add(cur)
            cur = parent[cur]
        assert cur == "price" or parent[cur] is None
    assert [v for v in nodes if parent[v] is None] and all(e["lag"] >= 0 for e in kept)


def test_chain_ties_break_by_mechanism_order_not_name():
    mechs = {"zz": FakeMech([], ["z_var"]), "aa": FakeMech(["z_var"], ["a_var"])}
    first = {"z_var": 3, "a_var": 3}
    nodes, kept, _ = core.chain(first, core.graph_edges(mechs, ["zz", "aa"]))
    assert nodes == ["z_var", "a_var"]                                         # z_var trước dù tên đứng sau
    assert [(e["from"], e["to"]) for e in kept] == [("z_var", "a_var")]


def test_chain_levers_are_roots_even_at_same_month():
    mechs = {"m": FakeMech(["lever"], ["y"])}
    nodes, kept, parent = core.chain({"lever": 36, "y": 36}, core.graph_edges(mechs, ["m"]))
    assert [e["lag"] for e in kept] == [0] and parent["lever"] is None and parent["y"] == "lever"


def test_pool_groups_below_threshold_per_d7():
    keep, pooled = core.pool_groups(["A", "B", "C", "D"], [900, 90, 9, 1], 0.01)
    assert keep == ["A", "B"] and pooled == ["C", "D"]
    keep, pooled = core.pool_groups(["A", "B"], [99, 1], 0.01)                 # đúng bằng ngưỡng thì giữ riêng
    assert keep == ["A", "B"] and pooled == []


def test_group_columns_sum_pooled_groups_run_by_run():
    arr = np.arange(2 * 3 * 4, dtype=float).reshape(2, 3, 4)                  # (T, R, G)
    cols = core.group_columns(arr, ["A", "B", "C", "D"], ["A", "B"], ["C", "D"])
    assert np.array_equal(cols["A"], arr[..., 0]) and np.array_equal(cols["OTHER"], arr[..., 2] + arr[..., 3])
    assert np.allclose(sum(cols.values()), arr.sum(axis=2))                    # gộp xong tổng không đổi


def test_diff_interventions_between_two_compiled_inputs():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "inputs"
    base = json.loads((root / "lat-cat-tay-nguyen-1991.compiled.json").read_text(encoding="utf-8"))["interventions"]
    br = json.loads((root / "lat-cat-tay-nguyen-1991-gia-ca-phe-cao.compiled.json").read_text(encoding="utf-8"))["interventions"]
    added, removed = core.diff_interventions(base, br)
    assert removed == [] and len(added) == 1
    assert added[0]["var"] == "price.coffee" and added[0]["op"] == "scale" and added[0]["value"] == 1.5 and added[0]["step"] == 36
    assert core.lever_roots(added, removed) == {"price.coffee": 36}
    assert core.diff_interventions(base, list(reversed(base))) == ([], [])      # thứ tự không làm thành khác biệt
    a2, r2 = core.diff_interventions(br, base)                                 # đảo chiều: thao tác thành "bỏ"
    assert a2 == [] and r2 == added


def test_diff_interventions_changed_value_is_one_removed_and_one_added():
    old = [{"step": 33, "var": "policy.land_rights", "op": "set", "value": 0.7}, {"step": 0, "var": "price.coffee", "op": "scale", "value": 1.0}]
    new = [{"step": 33, "var": "policy.land_rights", "op": "set", "value": 0.9}, {"step": 0, "var": "price.coffee", "op": "scale", "value": 1.0}]
    added, removed = core.diff_interventions(old, new)
    assert [r["value"] for r in added] == [0.9] and [r["value"] for r in removed] == [0.7]
    assert core.diff_interventions(old + old[:1], old) == ([], [old[0]])        # bản trùng đếm theo số lần


def test_unrest_share_counts_runs_with_at_least_one_event_in_window():
    from compare_helpers import event_frame
    ev = event_frame([(0, 3, "P1"), (0, 5, "P1"), (1, 11, "P1"), (2, 12, "P1"), (3, 4, "P2")])
    assert core.unrest_share(ev, 5, "P1", 0, 12) == pytest.approx(2 / 5)       # lần chạy 0 và 1; lần 2 ở bước 12 là ngoài cửa sổ
    assert core.unrest_share(ev, 5, None, 0, 12) == pytest.approx(3 / 5)       # bất kỳ tỉnh nào
    assert core.unrest_share(ev, 5, "P1", 12, 24) == pytest.approx(1 / 5)
    assert core.unrest_share(ev.iloc[0:0], 5, "P1", 0, 12) == 0.0
