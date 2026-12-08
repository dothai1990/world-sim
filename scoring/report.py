"""Viết score.md (tiếng Việt thường ngày cho sinh viên) và bảng ngắn in ra màn hình."""
from . import data as D

LEVEL_LABEL = {"region": "Cả vùng", "province": "Tỉnh", "cell": "Ô lưới"}
REASON_ORDER = ["lever", "intervened", "exogenous", "static", "hidden", "no_truth", "no_snapshot", "no_anchor", "no_series", "no_years", "agg"]


def vn(x, nd=1):
    return f"{x:.{nd}f}".replace(".", ",")


def pct(x, nd=0):
    return "không có" if x is None else vn(100 * x, nd) + "%"


def err_text(x, kind):
    if x is None:
        return "không có"
    if kind == "relative":
        return pct(x, 1)
    return "dưới 0,001" if x < 0.0005 else vn(x, 3)


def skill_text(x, none="không có"):
    if x is None:
        return none
    p = round(100 * x)
    if p == 0:
        return "ngang nhau"
    if p > 0:
        return f"tốt hơn {p}%"
    if x <= -2:
        return f"sai gấp {round(1 - x)} lần"
    return f"kém hơn {abs(p)}%"


def years_text(years):
    return f"{years[0]}" if len(years) == 1 else f"{years[0]}–{years[-1]}"


def _name(v, multi):
    return f"{v['label']} ({D.source_short(v['source'])})" if multi.get(v["var"], 0) > 1 else v["label"]


def _multi(result):
    cnt = {}
    for v in result["variables"]:
        cnt[v["var"]] = cnt.get(v["var"], 0) + 1
    return cnt


def _rows(result, cls):
    multi = _multi(result)
    rows = []
    for v in result["variables"]:
        for level in D.LEVELS:
            c = v["levels"].get(level, {}).get(cls)
            if c:
                rows.append((v, _name(v, multi), level, c))
    return rows


def _table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def headline(result, cls):
    """Sai số và 'Trong khoảng 80%' tính trên dải GỐC của máy. Khi có dải nới thì thêm hai cột riêng cho dải nới (hai cột này '—' ở biến không được nới)."""
    show_w = bool(result.get("widening", {}).get("applied"))
    rows = []
    for v, name, level, c in _rows(result, cls):
        o = c["overall"]
        row = [name, LEVEL_LABEL[level], err_text(o["qscore"], v["error_kind"]), pct(o["coverage"]),
               skill_text(o["skill_persistence"]), skill_text(o["skill_trend"])]
        if show_w:
            qw, cw = o.get("qscore_widened"), o.get("coverage_widened")
            row += [err_text(qw, v["error_kind"]) if qw is not None else "—", pct(cw) if cw is not None else "—"]
        rows.append(row)
    head = ["Biến", "Cấp", "Sai số", "Trong khoảng 80%", "So với giữ nguyên", "So với xu hướng"]
    if show_w:
        head += ["Sai số (dải nới)", "Trong khoảng 80% (dải nới)"]
    return _table(head, rows)


def by_lead(result, kind):
    rows = _rows(result, "main")
    leads = sorted({int(k) for _, _, _, c in rows for k in c["by_lead"]})
    if not leads:
        return []
    out = []
    for v, name, level, c in rows:
        cells = []
        for k in leads:
            x = c["by_lead"].get(str(k))
            if x is None:
                cells.append("–")
            elif kind == "err":
                cells.append(err_text(x["qscore"], v["error_kind"]))
            else:
                cells.append(skill_text(x["skill_persistence"], "—"))
        out.append([name, LEVEL_LABEL[level]] + cells)
    return _table(["Biến", "Cấp"] + [f"Năm {k}" for k in leads], out)


def events_section(ev):
    if ev["status"] != "ok":
        return [ev["message"] + "."]
    lines = [f"Xác suất có bất ổn ở từng tỉnh và năm ({years_text(ev['years'])}, {ev['n']} lượt tỉnh-năm). "
             f"Điểm Brier càng thấp càng tốt (0 là đúng hoàn toàn).", ""]
    lines[0] = lines[0] + f" Chỉ chấm trong khoảng năm đã mã hóa sự kiện thật ({ev['coverage'][0]}–{ev['coverage'][1]}); tỉnh-năm không có sự kiện được tính là không xảy ra."
    rows = [["Mô hình", vn(ev["brier"], 3)]]
    if ev["brier_climatology"] is not None:
        cy = ev["climatology_years"]
        rows.append([f"Mức cơ sở: tần suất thật {cy[0]}–{cy[1]} ({pct(ev['climatology_rate'])} mỗi tỉnh-năm)", vn(ev["brier_climatology"], 3)])
        rows.append(["Mô hình so với mức cơ sở", skill_text(ev["skill_climatology"])])
    lines += _table(["", "Điểm Brier"], rows)
    lines += ["", f"Máy dự báo trung bình {pct(ev['mean_forecast'])} mỗi tỉnh-năm, thực tế có sự kiện ở {pct(ev['observed_rate'])}."]
    if ev.get("climatology_note"):
        lines.append(ev["climatology_note"])
    if ev.get("multi_mapped"):
        lines.append(f"{ev['multi_mapped']} sự kiện thật trước năm bắt đầu thuộc tỉnh về sau tách ra nhiều tỉnh; đã tính cho từng tỉnh con.")
    if ev.get("unmatched"):
        lines.append(f"{ev['unmatched']} sự kiện thật không gán được vào tỉnh của lần chạy nên không được tính.")
    return lines


def render_md(result):
    run = result["run"]
    years = run["scored_years"]
    L = ["# Kết quả chấm điểm", "",
         f"Lần chạy {run['run_id']}, bắt đầu năm {run['start_year']}, {run['runs']} lần chạy trong ensemble. "
         f"Chấm các năm {years_text(years)} (trạng thái cuối năm), lần chạy dừng ở {run['stop_label']}.", ""]
    L += ["## Kết quả chính", "",
          "Chỉ tính số thật có độ tin cậy cao và vừa. Máy và số thật đều được so theo mức thay đổi từ lúc bắt đầu, "
          "nên chênh lệch mặt bằng giữa các nguồn số không làm sai điểm. Sai số của số dân và diện tích cà phê tính theo phần trăm "
          "của số lúc bắt đầu; độ che phủ rừng và tỷ lệ đất canh tác tính bằng hiệu số trên thang 0 đến 1. "
          "Trong khoảng 80% là tỷ lệ số thật nằm giữa p10 và p90 của máy, lý tưởng là khoảng 80%. "
          "Hai cột đầu (Sai số, Trong khoảng 80%) tính trên dải gốc của máy; hai cột cuối (nếu có) tính trên dải đã nới theo chân trời từ phần dư huấn luyện, chỉ cho biến đã có số huấn luyện. "
          "Tốt hơn 0% nghĩa là máy đoán gần số thật hơn cách đoán đơn giản.", ""]
    main = headline(result, "main")
    if len(main) > 2:
        L += main
    else:
        L.append("Chưa có biến nào đủ số thật tin cậy để chấm.")
    L += ["", "## Theo số năm kể từ năm bắt đầu", "",
          "Cột so với giữ nguyên chỉ hiện khi có ít nhất 3 đơn vị và mức giữ nguyên không quá nhỏ; còn lại ghi dấu gạch.", ""]
    t1 = by_lead(result, "err")
    if t1:
        L += ["Sai số:", ""] + t1 + ["", "So với cách giữ nguyên số của năm bắt đầu:", ""] + by_lead(result, "skill")
    else:
        L.append("Chưa có.")
    ref = headline(result, "reference")
    if len(ref) > 2:
        L += ["", "## Tham khảo, số thật độ tin cậy thấp", "",
              "Các số thật này là nội suy hoặc suy luận, nên không trộn vào kết quả chính. Chỉ để tham khảo.", ""] + ref
    L += ["", "## Sự kiện bất ổn", ""] + events_section(result["events"])
    L += ["", "## Không chấm", ""]
    groups = {}
    for s in result["skipped"]:
        groups.setdefault(s["reason_code"], []).append(s["label"])
    for code in REASON_ORDER:
        if code in groups:
            reason = next(s["reason"] for s in result["skipped"] if s["reason_code"] == code)
            L.append(f"- {reason}: {', '.join(sorted(groups[code]))}.")
    L += ["", "## Lưu ý", ""]
    L += [f"- Chỉ có {len(years)} năm để chấm, nên kết quả chỉ mang tính gợi ý."] if len(years) < 5 else []
    if run["stop_reason"] != "until":
        L.append(f"- Lần chạy dừng sớm hơn dự định ở {run['stop_label']}, nên các năm sau đó chưa được chấm.")
    if any(not v["trend_available"] for v in result["variables"]):
        L.append("- Cột so với xu hướng để trống khi số thật trước năm bắt đầu có dưới 3 năm, chưa đủ để vẽ xu hướng.")
    if any(c in ("reference",) for v in result["variables"] for lv in v["levels"].values() for c in lv):
        L.append("- Một số biến chỉ có số thật nội suy hoặc suy luận ở các năm đã chạy, nên nằm ở phần tham khảo.")
    L += [f"- {n}" for n in result["notes"]]
    L.append("- Điểm số giả định đã nạp giá cà phê thật của lịch sử làm đầu vào; nếu nạp giá khác thì kết quả không so được với số thật.")
    L.append("- Số thật và ảnh chụp bắt đầu có cùng nguồn, nên sai số ở đây đo mô hình so với dữ liệu, chưa phải so với thực tế ngoài đời.")
    return "\n".join(L) + "\n"


def short_table(result):
    run = result["run"]
    lines = [f"Chấm {run['run_id']}: năm {years_text(run['scored_years'])}, dừng ở {run['stop_label']}."]
    main = headline(result, "main")
    lines += main if len(main) > 2 else ["Chưa có biến nào đủ số thật tin cậy để chấm."]
    ref = headline(result, "reference")
    if len(ref) > 2:
        lines.append("Tham khảo (số thật độ tin cậy thấp, không trộn vào kết quả chính):")
        lines += ref
    lines.append(events_section(result["events"])[0])
    return "\n".join(lines)
