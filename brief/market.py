"""大田市場の市況：東京青果株式会社「野菜相場表」（販売値段報告書）PDF。

・相場表は東京青果の著作物（同意のない複写・転載は禁止と表示あり）。本人の業務確認用としてのみ利用し、
  保存するのは対象14品目の数値だけ（PDFそのものは保存しない）。
・中値は空欄の品目が多いため、高値も合わせて保存・表示する。
・入荷量（品目別）は別PDFで形式が不規則なため未対応。
履歴
  data/history/market_daily.jsonl … 相場表の日付ごとに1行（同じ日付は上書きせず追記しない）
"""
import io
import re
import datetime as dt

from .common import fetch, now_jst, append_jsonl, read_jsonl

PRICE_PDF = "https://www.tokyo-seika.co.jp/corp/wp-content/uploads/2022/11/yasaso.pdf"
SRC = "東京青果株式会社「野菜相場表」（大田市場）"

# 表示名, 相場表での品目名, 種類, 重点
ITEMS = [
    ("じゃがいも", "ばれいしょ", "いも・根菜", True),
    ("たまねぎ", "たまねぎ", "いも・根菜", True),
    ("にんじん", "にんじん", "いも・根菜", True),
    ("さつまいも", "かんしょ", "いも・根菜", False),
    ("小松菜", "こまつな", "葉物", False),
    ("ほうれん草", "ほうれんそう", "葉物", False),
    ("レタス", "レタス", "葉物", False),
    ("キャベツ", "きゃべつ", "葉物", False),
    ("白菜", "はくさい", "葉物", False),
    ("長ネギ", "ねぎ", "葉物", False),
    ("ベビーリーフ", None, "葉物", True),
    ("トマト", "とまと", "果菜", False),
    ("ミニトマト", "ミニとまと", "果菜", False),
    ("生しいたけ", "菌床しいたけ", "きのこ", True),
]
GROUPS = ["いも・根菜", "葉物", "果菜", "きのこ"]
# 相場表の「市況」記号
TREND = {"○": "強い", "○＃": "強保合", "＃": "保合", "△＃": "弱保合", "△": "弱い"}

_UNIT = re.compile(r"^[\d０-９.．]+(Ｋｇ|ｋｇ|ｇ|Kg|kg|g|ｋg|Ｋg)$")
_PRICE = re.compile(r"^([\d,]+|-)$")
_MKT = {"＃", "○", "△", "○＃", "△＃", "-"}
_ZEN = str.maketrans("０１２３４５６７８９．，", "0123456789.,")


def _price(tok):
    return None if tok == "-" else int(tok.replace(",", ""))


def parse_table(text):
    """レイアウト文字列 → 行のリスト {item, area, unit, grade, high, mid, low, trend}"""
    lines = text.splitlines()
    date = None
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
    if m:
        date = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    head = next((ln for ln in lines if ln.count("品　　目") >= 2), None)
    if head is None:
        raise RuntimeError("相場表の見出し行が見つかりません")
    starts = [mm.start() for mm in re.finditer("品　　目", head)]
    starts[0] = 0

    def col_of(pos):
        return max(i for i, s in enumerate(starts) if pos >= s - 6)

    rows, cur_item = [], {}
    for ln in lines[lines.index(head) + 1:]:
        if "COPYRIGHT" in ln or ln.strip().startswith("○＝"):
            break
        toks = [(mm.start(), mm.group()) for mm in re.finditer(r"[^ ]+", ln)]
        toks = [(p, t.strip("　")) for p, t in toks if t.strip("　")]
        i = 0
        while i < len(toks):
            # 単位を探し、その前を品目・産地とみなす
            j = next((k for k in range(i, min(i + 4, len(toks))) if _UNIT.match(toks[k][1])), None)
            if j is None:
                break
            before = [t for _, t in toks[i:j]]
            col = col_of(toks[i][0])
            if len(before) >= 2:
                item, area = before[0], "".join(before[1:])
            elif len(before) == 1:
                item, area = cur_item.get(col), before[0]
            else:
                break
            k = j + 1
            grade = ""
            if k < len(toks) and not _PRICE.match(toks[k][1]):
                grade = toks[k][1]
                k += 1
            vals = [t for _, t in toks[k:k + 4]]
            if len(vals) < 4 or not all(_PRICE.match(v) for v in vals[:3]) or vals[3] not in _MKT:
                break
            cur_item[col] = item
            rows.append({"item": item, "area": area.replace("　", ""), "unit": toks[j][1].translate(_ZEN),
                         "grade": grade, "high": _price(vals[0]), "mid": _price(vals[1]), "low": _price(vals[2]),
                         "trend": None if vals[3] == "-" else vals[3]})
            i = k + 4
    return date, rows


def _key(r):
    return (r["area"], r["unit"], r["grade"])


def _pct(a, b):
    return round((a / b - 1) * 100, 1) + 0.0 if a is not None and b else None


def run():
    from pypdf import PdfReader
    now = now_jst()
    errors = []
    try:
        text = PdfReader(io.BytesIO(fetch(PRICE_PDF))).pages[0].extract_text(extraction_mode="layout")
        date, rows = parse_table(text)
    except Exception as e:  # noqa: BLE001
        return {"errors": [f"市況（東京青果）: {e}"], "date": None}
    hist = read_jsonl("market_daily.jsonl")
    if any(h.get("date") == date for h in hist):
        return {"errors": errors, "date": date, "skipped": True}  # 同じ日付の相場表は取得済み
    names = {src for _, src, _, _ in ITEMS if src}
    keep = [r for r in rows if r["item"] in names]
    found = {r["item"] for r in keep}
    for label, src, _, _ in ITEMS:
        if src and src not in found:
            errors.append(f"市況: {label}（{src}）が本日の相場表にありません")
    rec = {"date": date, "fetched_at": now.isoformat(), "rows": keep, "trend_overall": None,
           "src": SRC, "url": PRICE_PDF, "errors": errors}
    m = re.search(r"本日の市況\s*（\s*(\S+)\s*）", text)
    rec["trend_overall"] = m.group(1) if m else None
    m = re.search(r"本日の総入荷量\s*（\s*([\d,.]+)\s*ﾄﾝ", text)
    rec["total_tons"] = float(m.group(1).replace(",", "")) if m else None
    append_jsonl("market_daily.jsonl", rec)
    return rec


def view():
    """画面用：最新日の各品目（産地ごと）と、前日・先週同曜日・前年同期との比較"""
    hist = [h for h in read_jsonl("market_daily.jsonl") if h.get("date")]
    if not hist:
        return None
    hist.sort(key=lambda h: h["date"])
    cur = hist[-1]
    d = dt.date.fromisoformat(cur["date"])
    prev = hist[-2] if len(hist) > 1 else None
    by_date = {h["date"]: h for h in hist}
    wk = by_date.get((d - dt.timedelta(days=7)).isoformat())
    yr = by_date.get((d - dt.timedelta(days=364)).isoformat())  # 前年の同じ曜日

    def lookup(h, item, key):
        if not h:
            return None
        return next((r for r in h["rows"] if r["item"] == item and _key(r) == key), None)

    items = []
    for label, src, group, focus in ITEMS:
        rows = [r for r in cur["rows"] if r["item"] == src] if src else []
        out_rows = []
        for r in rows:
            p = r["mid"] if r["mid"] is not None else r["high"]
            kind = "中値" if r["mid"] is not None else "高値"

            def comp(h):
                o = lookup(h, src, _key(r))
                if not o:
                    return None
                q = o["mid"] if kind == "中値" else o["high"]
                return _pct(p, q)
            # 同じ値が何開市日続いているか（今日を含む）
            same = 0
            for h in reversed(hist):
                o = lookup(h, src, _key(r))
                q = (o["mid"] if kind == "中値" else o["high"]) if o else None
                if q != p:
                    break
                same += 1
            out_rows.append({**r, "price": p, "kind": kind, "same_days": same, "same_since_start": same >= len(hist),
                             "trend_label": TREND.get(r.get("trend") or "", None),
                             "dod": comp(prev), "wow": comp(wk), "yoy": comp(yr)})
        items.append({"label": label, "src_name": src, "group": group, "focus": focus, "rows": out_rows})
    return {"date": cur["date"], "prev_date": prev["date"] if prev else None,
            "week_date": wk["date"] if wk else None, "year_date": yr["date"] if yr else None,
            "trend_overall": cur.get("trend_overall"), "total_tons": cur.get("total_tons"),
            "items": items, "groups": GROUPS, "market_days": len(hist), "src": cur["src"], "fetched_at": cur["fetched_at"],
            "errors": cur.get("errors") or []}
