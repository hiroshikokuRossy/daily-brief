"""毎週（日曜）：産地の作況、米の相場、欧州天然ガス（TTF）。

取得元
  作況 : 農林水産省「野菜の生育状況及び価格見通し」（毎月末ごろ発表のプレスリリース）
  米   : 農林水産省「スーパーでの販売数量・価格の推移（POSデータ・全国・週次）」PDF
  TTF  : Yahoo Finance（TTF=F、ユーロ/MWh）
履歴
  data/history/weekly.jsonl
"""
import io
import re
import html as htmlmod
import datetime as dt

from .common import JST, fetch, now_jst, append_jsonl, read_jsonl
from . import stocks

PRESS_URL = "https://www.maff.go.jp/j/press/nousan/engei/{d}.html"
RICE_PDF = "https://www.maff.go.jp/j/nousan/kokumotu/ksppos.pdf"
SRC_CROP = "農林水産省「野菜の生育状況及び価格見通し」"
SRC_RICE = "農林水産省「スーパーでの販売数量・価格の推移」（KSP-SP POSデータ）"
SRC_TTF = "Yahoo Finance（Dutch TTF Natural Gas）"

# 依頼品目 → 発表資料での品目名（ミニトマトは対象外）
CROP_ITEMS = [("じゃがいも", "ばれいしょ"), ("たまねぎ", "たまねぎ"), ("にんじん", "にんじん"),
              ("キャベツ", "キャベツ"), ("白菜", "はくさい"), ("トマト", "トマト"),
              ("ミニトマト", None), ("長ネギ", "ねぎ")]

_ZEN = str.maketrans("０１２３４５６７８９", "0123456789")


def _text(s):
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = htmlmod.unescape(s).replace("\xa0", " ")
    return "\n".join(x.strip() for x in s.split("\n") if x.strip())


def _reiwa(y):
    return 2018 + int(y)


# ---------------------------------------------------------------- 作況
def find_crop_press(today, last_known=None, days=60):
    """今日からさかのぼって、最新の「野菜の生育状況及び価格見通し」の発表ページを探す"""
    stop = dt.date.fromisoformat(last_known) if last_known else today - dt.timedelta(days=days)
    d = today
    while d >= stop:
        url = PRESS_URL.format(d=d.strftime("%y%m%d"))
        try:
            h = fetch(url, retries=1, timeout=15).decode("utf-8", errors="replace")
            if "野菜の生育状況及び価格見通し" in h:
                return d, url, h
        except Exception:  # noqa: BLE001  その日の発表なし（404）
            pass
        d -= dt.timedelta(days=1)
    return None


def parse_crop(h):
    title = re.search(r"野菜の生育状況及び価格見通し（(令和\d+年\d+月)）", h)
    i = h.find("主要な野菜の生育、出荷及び価格の見通し")
    tb = h[i:h.find("</table>", i)]
    rows = {}
    for tr in re.findall(r"<tr.*?</tr>", tb, re.S):
        cells = [_text(c) for c in re.findall(r"<td.*?>(.*?)</td>", tr, re.S)]
        if len(cells) >= 4 and cells[0] and "品目" not in cells[0]:
            rows[cells[0]] = {"areas": cells[1].replace("\n", "・"), "outlook": cells[2].replace("\n", ""),
                              "price": cells[3].replace("\n", " ")}
    return (title.group(1) if title else None), rows


# ---------------------------------------------------------------- 米
def rice():
    from pypdf import PdfReader
    t = PdfReader(io.BytesIO(fetch(RICE_PDF))).pages[0].extract_text().translate(_ZEN)
    t = re.sub(r"[ 　]+", " ", t)
    out = {"src": SRC_RICE, "url": RICE_PDF}
    m = re.search(r"令和(\d+)年(\d+)月(\d+)日公表", t)
    out["published"] = dt.date(_reiwa(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat() if m else None
    m = re.search(r"令和(\d+)年(\d+)月(\d+)日～(\d+)月(\d+)日 ([\d,]+)円\s*対前週 ([▲＋+]?[\d,]+)円（([▲＋+]?[\d.]+)%）\s*対前年同期 ([▲＋+]?[\d,]+)円（([▲＋+]?[\d.]+)%）", t)
    if m:
        y = _reiwa(m.group(1))
        sign = lambda s: -float(s.replace("▲", "").replace(",", "")) if "▲" in s else float(s.replace("＋", "").replace("+", "").replace(",", ""))  # noqa: E731
        start = dt.date(y, int(m.group(2)), int(m.group(3)))
        out.update({"week_start": start.isoformat(), "week_label": f"{int(m.group(2))}/{int(m.group(3))}〜{int(m.group(4))}/{int(m.group(5))}",
                    "price": float(m.group(6).replace(",", "")),
                    "wow": sign(m.group(7)), "wow_pct": sign(m.group(8)),
                    "yoy": sign(m.group(9)), "yoy_pct": sign(m.group(10))})
    return out


# ---------------------------------------------------------------- TTF
def ttf(today):
    closes, price, ptime, url = stocks.fetch_chart("TTF=F", JST)
    last_fri = today - dt.timedelta(days=(today.weekday() - 4) % 7)
    d1 = max((k for k in closes if k <= last_fri.isoformat()), default=None)
    d0 = max((k for k in closes if k <= (last_fri - dt.timedelta(days=7)).isoformat()), default=None)
    v1, v0 = (closes.get(d1) if d1 else None), (closes.get(d0) if d0 else None)
    diff = round(v1 - v0, 2) if v1 is not None and v0 is not None else None
    pct = round((v1 / v0 - 1) * 100, 1) if diff is not None and v0 else None
    return {"date": d1, "close": v1, "prev_date": d0, "prev_close": v0, "diff": diff, "pct": pct,
            "unit": "ユーロ/MWh", "src": SRC_TTF, "url": url}


# ---------------------------------------------------------------- 実行
def run(today=None):
    now = now_jst()
    today = today or now.date()
    errors = []
    rec = {"date": today.isoformat(), "fetched_at": now.isoformat(), "errors": errors}

    prev = latest()
    last_known = ((prev or {}).get("crop") or {}).get("published")
    try:
        found = find_crop_press(today, last_known)
        if found is None and prev and prev.get("crop"):
            rec["crop"] = prev["crop"]  # 新しい発表がなければ前回の内容をそのまま表示
        elif found is None:
            raise RuntimeError("発表ページが見つかりません")
        else:
            d, url, h = found
            month, rows = parse_crop(h)
            items = []
            for label, key in CROP_ITEMS:
                r = rows.get(key) if key else None
                items.append({"name": label, "source_name": key, **(r or {"areas": None, "outlook": None, "price": None})})
            rec["crop"] = {"published": d.isoformat(), "month": month, "items": items, "src": SRC_CROP, "url": url}
    except Exception as e:  # noqa: BLE001
        errors.append(f"作況: {e}")
        rec["crop"] = None

    for key, fn in (("rice", rice), ("ttf", lambda: ttf(today))):
        try:
            rec[key] = fn()
        except Exception as e:  # noqa: BLE001
            errors.append(f"{key}: {e}")
            rec[key] = None

    append_jsonl("weekly.jsonl", rec)
    return rec


def latest():
    r = read_jsonl("weekly.jsonl")
    return r[-1] if r else None
