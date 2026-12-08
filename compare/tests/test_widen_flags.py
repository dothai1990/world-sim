"""Nới dải: tắt mặc định ở so nhánh, bật mặc định ở dải hiện trạng."""
import inspect

from compare import diff, status


def test_widen_defaults():
    assert inspect.signature(diff.compare_runs).parameters["widen"].default is False
    assert inspect.signature(status.build_status).parameters["widen"].default is True
    a = diff.build_parser().parse_args(["a", "b"])
    assert a.widen is False and diff.build_parser().parse_args(["a", "b", "--widen"]).widen is True
    assert status.build_parser().parse_args(["x"]).no_widen is False
