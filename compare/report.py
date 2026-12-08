"""Viết compare-<mã>.md (tiếng Việt thường ngày cho sinh viên) và bảng ngắn in ra màn hình. Số theo kiểu Việt Nam: dấu phẩy thập phân."""
import math

from engine.labels import month_label, prov_name

MINUS = "−"
PERCENT_KINDS = ("fraction", "probability")


def vn(x, nd=1):
    return f"{x:.{nd}f}".replace(".", ",")


def sig3(x):
    """3 chữ số có nghĩa, không dùng ký hiệu khoa học, dấu phẩy thập phân."""
    if x == 0:
        return "0"
    d = max(0, 2 - math.floor(math.log10(abs(x))))
    return vn(x, d)


def fmt_num(x):
    if x is None:
        return "—"
    if abs(x) >= 1000:
        return f"{round(x):,}".replace(",", ".")
    if abs(x) >= 100:
        return vn(x, 0)
    return sig3(x)


def fmt_val(x, kind):
    if x is None:
        return "—"
    return vn(100 * x, 1) + "%" if kind in PERCENT_KINDS else fmt_num(x)


def fmt_diff(x, kind, nd=1):
    if x is None:
        return "—"
    if x == 0:
        return "0"
    sign = "+" if x > 0 else MINUS
    if kind in PERCENT_KINDS:
        pts = vn(100 * abs(x), nd)
        zero = vn(0, nd)
        return f"{zero} điểm %" if pts == zero else f"{sign}{pts} điểm %"
    return sign + fmt_num(abs(x))


def diff_range(e, kind):
    return f"{fmt_diff(e['d_p50'], kind)} (từ {fmt_diff(e['d_p10'], kind)} đến {fmt_diff(e['d_p90'], kind)})"


def same_text(e):
    if e["d_p50"] == 0:
        return "—"
    return f"{e['same']}/{e['n']}" + (" (nhất quán)" if e["consistent"] else "")


def big_text(e):
    return "có" if e["significant"] else "chưa"


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def year_text(res, step):
    """Số liệu ở bước `step` (chia hết cho 12) là trạng thái cuối năm start_year + step/12 - 1."""
    return f"cuối năm {res['start_year'] + step // 12 - 1}"


CARD_HEAD = ["Chỉ số", "Nhánh gốc", "Chênh lệch (khoảng 10–90%)", "Cùng chiều", "Đáng kể"]


def card_rows(res, pick, label="label"):
    rows = []
    for c in res["indicators"]:
        e = pick(c)
        if e is None:
            continue
        k = c["kind"]
        rows.append([c[label], fmt_val(e["base_p50"], k), diff_range(e, k), same_text(e), big_text(e)])
    return rows


def arrow(d):
    return " ↑" if d > 0 else (" ↓" if d < 0 else "")


def chain_lines(chain):
    """Chuỗi lan truyền dạng văn bản thụt lề: mỗi biến nối từ biến nguồn gần nhất trong đồ thị cơ chế.
    Trả về (các dòng cây, danh sách biến không thuộc cây nào được in)."""
    order = chain["order"]
    kids = {}
    for o in order:
        if o["parent"] is not None:
            kids.setdefault(o["parent"], []).append(o)

    def name(o):
        s = o["label"] + (" (nội bộ mô hình)" if o.get("internal") else "")
        return f"{s}{arrow(o['direction'])} (tháng {o['step']})"

    lines, seen = [], set()

    def walk(o, depth):
        seen.add(o["var"])
        lines.append("  " * depth + ("→ " if depth else "") + name(o))
        for k in kids.get(o["var"], []):
            walk(k, depth + 1)

    for o in order:
        if o["parent"] is None and (kids.get(o["var"]) or o["root"]):
            walk(o, 0)
    # biến lệch rõ nhưng không nối với biến nào, và (phòng hờ) mọi biến chưa được in
    loose = [o for o in order if o["var"] not in seen]
    return lines, loose


def chain_block(chain):
    out = []
    lines, loose = chain_lines(chain)
    if lines:
        out += ["```"] + lines + ["```"]
    elif not loose:
        out.append("Chưa có biến nào lệch rõ ràng.")
    if loose:
        if out:
            out.append("")
        out.append("Lệch rõ ràng nhưng chưa nối được với biến nào khác: " + "; ".join(
            f"{o['label']}{arrow(o['direction'])} (tháng {o['step']})" for o in loose) + ".")
    return out


def provinces_to_show(res):
    """Tỉnh được in chuỗi riêng: tỉnh bị nhắm riêng; hoặc, nếu chuỗi cả vùng chỉ có gốc, tỉnh thay đổi tương đối lớn nhất."""
    order = res["chain"]["order"]
    only_roots = all(o["root"] for o in order)
    if res["targeted_provinces"]:
        return list(res["targeted_provinces"]), "nhắm riêng"
    if only_roots and res.get("top_province"):
        return [res["top_province"]], "thay đổi tương đối lớn nhất"
    return [], ""


def render_md(res):
    L = []
    b, n = res["base"], res["branch"]
    start = res["start_year"]
    last_txt = year_text(res, res["last_year_step"])
    L.append(f"# So nhánh {n['run_id']} với nhánh gốc {b['run_id']}")
    L.append("")
    L.append(f"Nhánh gốc: {b['dir']} (đầu vào {b['input_hash'][:12]}). Nhánh này: {n['dir']} (đầu vào {n['input_hash'][:12]}).")
    L.append(f"Ghép cặp {res['runs']} lần chạy, so từ lúc bắt đầu ({month_label(0, start)}) tới {last_txt} "
             f"(tháng {res['common_step']} là bước cuối hai nhánh cùng chạy tới).")
    L.append("")
    if res["notes"]:
        L.append("## Lưu ý")
        L.append("")
        L += [f"- {x}" for x in res["notes"]]
        L.append("")
    L.append("## Hai nhánh khác nhau ở đâu")
    L.append("")
    if res["marks"]:
        for m in res["marks"]:
            pre = "Nhánh này thêm" if m["side"] == "them" else "Chỉ nhánh gốc có"
            L.append(f"- {pre}: {m['label']}")
    else:
        L.append("Hai đầu vào giống nhau.")
    L.append("")

    L.append("## Thẻ tác động")
    L.append("")
    L.append(f"Cả vùng, {last_txt}. Chênh lệch = nhánh này trừ nhánh gốc, tính riêng từng lần chạy rồi lấy khoảng; "
             "đừng lấy hai cột giá trị trừ nhau. Cùng chiều = số lần chạy có chênh lệch cùng dấu với giá trị giữa "
             "(từ 80% trở lên là nhất quán). Đáng kể = chênh lệch đủ lớn so với cỡ của chỉ số.")
    L.append("")
    L += table(CARD_HEAD, card_rows(res, lambda c: c["region"]["last"]))
    internal = [c["label_province"].split(" (")[0] for c in res["indicators"] if c["internal"]]
    if internal:
        L.append("")
        L.append(f"{', '.join(internal)}: chỉ số nội bộ của mô hình, không đo được ngoài đời.")
    L.append("")
    L.append("### Theo từng năm (cả vùng)")
    L.append("")
    L.append("Chênh lệch giá trị giữa, kèm số lần chạy cùng chiều. Dấu * là chênh lệch vừa nhất quán vừa đáng kể.")
    L.append("")
    cards = res["indicators"]
    head = ["Mốc"] + [c["label"].split(" (")[0] for c in cards]
    rows = []
    for i, step in enumerate(res["year_steps"]):
        row = [year_text(res, step)]
        for c in cards:
            e = c["region"]["years"][i]
            row.append(f"{fmt_diff(e['d_p50'], c['kind'])} ({e['same']}/{e['n']}){'*' if e['clear'] else ''}" if e["d_p50"] != 0 else "0")
        rows.append(row)
    L += table(head, rows)
    L.append("")

    L.append("## Từng tỉnh")
    L.append("")
    prov_ids = sorted({p for c in cards for p in c["provinces"]})
    for p in prov_ids:
        L.append(f"### {prov_name(p)}")
        L.append("")
        L += table(CARD_HEAD, card_rows(res, lambda c, p=p: c["provinces"].get(p, {}).get("last"), "label_province"))
        L.append("")

    L.append("## Chuỗi lan truyền")
    L.append("")
    L.append(f"Các biến xếp theo tháng bắt đầu lệch rõ ràng (vừa nhất quán vừa đáng kể, giữ ít nhất {res['chain']['persist_steps']} tháng liền), "
             "nối theo quan hệ đọc và ghi của các cơ chế. Tháng tính từ lúc bắt đầu; tháng k+1 là tháng đầu tiên thấy tác động của thao tác nhập ở tháng k. "
             "Mỗi biến thụt vào dưới biến nguồn gần nhất; cùng tháng thì theo thứ tự chạy của cơ chế.")
    L.append("")
    L.append("Cả vùng:")
    L.append("")
    L += chain_block(res["chain"])
    shown, why = provinces_to_show(res)
    for p in shown:
        ch = res["chain_provinces"].get(p)
        if ch is None:
            continue
        L.append("")
        L.append(f"{prov_name(p)} ({why}):")
        L.append("")
        L += chain_block(ch)
    L.append("")
    if res["chain"]["edges"]:
        L.append("Độ trễ giữa các biến nối nhau, cả vùng (tháng):")
        L.append("")
        for e in res["chain"]["edges"]:
            L.append(f"- {e['from_label']} → {e['to_label']}: {e['lag']}")
        L.append("")

    g = res["groups"]
    L.append("## Theo dân tộc")
    L.append("")
    if g is None:
        L.append("Lần chạy không ghi số dân theo dân tộc.")
    else:
        L.append(f"Số dân từng dân tộc, cả vùng, {last_txt}.")
        L.append("")
        rows = []
        for it in g["items"]:
            e = it["region"]["last"]
            rows.append([it["label"], fmt_num(e["base_p50"]), diff_range(e, "count"), same_text(e), big_text(e)])
        L += table(["Dân tộc", "Nhánh gốc", "Chênh lệch (khoảng 10–90%)", "Cùng chiều", "Đáng kể"], rows)
        if g["pooled"]:
            L.append("")
            small = [g["pooled_labels"].get(x, x) for x in g["pooled_below"]]
            txt = f"{g['other_label']} gồm các dân tộc chưa ghi riêng trong ảnh chụp"
            if small:
                txt += f" và các nhóm dưới {vn(100 * g['threshold'], 0)}% số dân cả vùng lúc bắt đầu ({', '.join(small)})"
            L.append(txt + ".")
    L.append("")

    u = res["unrest"]
    L.append("## Rủi ro bất ổn")
    L.append("")
    if not u["years"]:
        L.append("Chưa có trọn 12 tháng chung để tính.")
    else:
        units = ["REGION"] + list(u["units"])
        uname = lambda k: "Cả vùng" if k == "REGION" else prov_name(k)  # noqa: E731
        R = res["runs"]
        L.append(f"Ghép từng lần chạy, xét {u['window_months']} tháng tính từ đầu mỗi năm. Mỗi ô cho biết nhánh này so với nhánh gốc có thêm bao nhiêu lần chạy "
                 f"có ít nhất một vụ bất ổn và bớt bao nhiêu lần chạy (trên tổng {R} lần chạy).")
        L.append("")
        rows = [[str(start + y["step"] // 12)] + [f"thêm {y['more'][k]}, bớt {y['fewer'][k]}" for k in units] for y in u["years"]]
        L += table(["Năm"] + [uname(k) for k in units], rows)
        if u["has_hazard"]:
            L.append("")
            L.append("Nguy cơ bất ổn mỗi tháng (trung bình 12 tháng): chênh lệch giá trị giữa khi ghép từng lần chạy, kèm số lần chạy cùng chiều.")
            L.append("")
            rows = []
            for y in u["years"]:
                row = [str(start + y["step"] // 12)]
                for k in units:
                    h = y["hazard"][k]
                    row.append(f"{fmt_diff(h['d_p50'], 'probability', 2)} ({h['same']}/{h['n']})" if h["d_p50"] != 0 else "0")
                rows.append(row)
            L += table(["Năm"] + [uname(k) for k in units], rows)
    L.append("")
    return "\n".join(L).rstrip() + "\n"


def short_text(res):
    L = [f"So nhánh {res['branch']['run_id']} với nhánh gốc {res['base']['run_id']}: {res['runs']} lần chạy ghép cặp, "
         f"tới {year_text(res, res['last_year_step'])}.", ""]
    L += table(CARD_HEAD, card_rows(res, lambda c: c["region"]["last"]))
    lines, loose = chain_lines(res["chain"])
    if lines:
        L += ["", "Chuỗi lan truyền:"] + ["  " + x for x in lines]
    if loose:
        L.append("  Chưa nối được: " + "; ".join(f"{o['label']}{arrow(o['direction'])} (tháng {o['step']})" for o in loose))
    for x in res["notes"]:
        L.append("Lưu ý: " + x)
    return "\n".join(L)
