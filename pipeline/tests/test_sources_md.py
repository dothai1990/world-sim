"""SOURCES.md do pipeline.build phải giữ mục của pipeline khác (vd natural_earth do pipeline.globe ghi).

Chạy: .venv\Scripts\python -m pytest pipeline\tests -q   (không tải gì, chỉ ghi vào thư mục tạm)
"""
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("zipfile_deflate64")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pipeline import download as D  # noqa: E402

NE = """## natural_earth

- Trang chính thức: https://www.naturalearthdata.com/
- Giấy phép (theo trang): Public domain

| File | URL | Ngày tải | Dung lượng (byte) | sha256 |
|---|---|---|---|---|
| ne_10m_admin_0_countries.zip | https://example.org/x.zip | 2026-12-08T02:50:14Z | 4930492 | ce1ac7 |
"""


def _setup(tmp_path):
    raw, state = tmp_path / "raw", tmp_path / "state"
    raw.mkdir()
    state.mkdir()
    sid = D.SOURCES[0]["id"]
    fname = D.SOURCES[0]["files"][0][0]
    (state / f"raw__{sid}__{fname}.done").write_text(json.dumps(
        {"unit": "u", "at": "2026-12-07T00:00:00Z", "url": "https://example.org/a", "size": 5, "sha256": "ab", "source": sid, "file": fname}), encoding="utf-8")
    return raw, state, sid, fname


def test_foreign_sections_split():
    old = "# T\n\n## a\n\nx\n\n## natural_earth\n\nrow\n\n## Bỏ qua\n\n- y\n"
    assert D.foreign_sections(old, {"a"}) == ["## natural_earth\n\nrow\n"]
    assert D.foreign_sections("", {"a"}) == []


def test_write_sources_keeps_foreign_section_and_is_idempotent(tmp_path):
    raw, state, sid, fname = _setup(tmp_path)
    (raw / "SOURCES.md").write_text("# Nguồn dữ liệu thô\n\n## old\n\nstale\n\n" + NE + "\n## Bỏ qua\n\n- cũ\n", encoding="utf-8")
    D.write_sources_md(raw, state)
    first = (raw / "SOURCES.md").read_text(encoding="utf-8")
    assert first.count("## natural_earth") == 1
    assert "ne_10m_admin_0_countries.zip | https://example.org/x.zip" in first
    assert f"## {sid}" in first and f"| {fname} | https://example.org/a |" in first
    assert "## old" in first                      # mục lạ cũng giữ
    assert first.index("## natural_earth") < first.index("## Bỏ qua")   # mục lạ nằm trước phần Bỏ qua
    assert "- cũ" not in first                    # mục Bỏ qua được dựng lại
    D.write_sources_md(raw, state)
    assert (raw / "SOURCES.md").read_text(encoding="utf-8") == first


def test_write_sources_without_existing_file(tmp_path):
    raw, state, sid, _ = _setup(tmp_path)
    D.write_sources_md(raw, state)
    t = (raw / "SOURCES.md").read_text(encoding="utf-8")
    assert t.startswith("# Nguồn dữ liệu thô") and "natural_earth" not in t and f"## {sid}" in t
