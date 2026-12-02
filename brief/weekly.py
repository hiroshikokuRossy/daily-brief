"""毎週（日曜）：産地の作況、米の相場、欧州天然ガス（TTF）。

取得元
  作況 : 農林水産省「野菜の生育状況及び価格見通し」（毎月末ごろ発表のプレスリリース）
  米   : 農林水産省「スーパーでの販売数量・価格の推移（POSデータ・全国・週次）」PDF
  TTF  : Yahoo Finance（TTF=F、ユーロ/MWh）
  米国の作物生育状況 : USDA NASS「Crop Progress」週報（4〜11月の毎週月曜発表。12〜3月は休刊）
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
SRC_USDA = "USDA NASS「Crop Progress」"
USDA_LIST = "https://esmis.nal.usda.gov/publication/crop-progress"

CROP_JA = {"Corn": "トウモロコシ", "Soybeans": "大豆", "Winter Wheat": "冬小麦", "Spring Wheat": "春小麦",
           "Cotton": "綿花", "Sorghum": "ソルガム", "Rice": "米", "Peanuts": "落花生", "Sunflowers": "ひまわり",
           "Oats": "えん麦", "Barley": "大麦", "Sugarbeets": "てん菜", "Durum Wheat": "デュラム小麦"}
STAGE_JA = {"Planted": "作付", "Emerged": "出芽", "Harvested": "収穫", "Silking": "絹糸抽出", "Dough": "糊熟",
            "Dented": "黄熟", "Mature": "成熟", "Blooming": "開花", "Setting Pods": "着莢",
            "Dropping Leaves": "落葉", "Headed": "出穂", "Jointed": "節間伸長", "Squaring": "つぼみ",
            "Setting Bolls": "結実", "Bolls Opening": "開絮", "Coloring": "着色", "Pegging": "子房柄伸長"}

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


# ---------------------------------------------------------------- USDA Crop Progress
def _usda_num(x):
    x = x.strip()
    return 0 if x == "-" else (int(x) if x.isdigit() else None)


def parse_crop_progress(txt):
    """作物ごとの作柄（良＋優の割合）と作業進捗（全米計）を取り出す"""
    rel = re.search(r"Released (\w+ \d+, \d{4})", txt)
    released = dt.datetime.strptime(rel.group(1), "%B %d, %Y").date().isoformat() if rel else None
    out = []
    blocks = re.split(r"\n(?=[A-Z][A-Za-z ]+ - Selected States)", txt)
    for b in blocks:
        head = b.split("\n", 1)[0]
        mc = re.match(r"(.+?) Condition - Selected States", head)
        m = mc or re.match(r"(.+?) ([A-Z][A-Za-z ]+?) - Selected States", head)
        if not m:
            continue
        name = m.group(1).strip()
        kind = "Condition" if mc else m.group(2).strip()
        if kind == "Condition":
            crop = name
            if crop not in CROP_JA:
                continue
            def row(label):
                r = re.search(rf"^{label}[ .]*:(.*)$", b, re.M)
                v = [_usda_num(x) for x in r.group(1).split()] if r else []
                return (v[3] + v[4]) if len(v) == 5 and None not in v else None
            cur = row(r"\d+ States")
            out.append({"crop": crop, "crop_ja": CROP_JA[crop], "type": "condition", "label": "作柄 良以上",
                        "value": cur, "prev_week": row("Previous week"), "prev_year": row("Previous year")})
        else:
            # 例：「Corn Harvested」→ 作物＝Corn、段階＝Harvested
            crop = next((c for c in sorted(CROP_JA, key=len, reverse=True) if f"{name} {kind}".startswith(c + " ")), None)
            if not crop:
                continue
            stage = f"{name} {kind}"[len(crop) + 1:]
            r = re.search(r"^\d+ States[ .]*:(.*)$", b, re.M)
            v = [_usda_num(x) for x in r.group(1).split()] if r else []
            if len(v) == 4:
                out.append({"crop": crop, "crop_ja": CROP_JA[crop], "type": "progress",
                            "label": STAGE_JA.get(stage, stage) + "進捗", "value": v[2], "prev_week": v[1],
                            "prev_year": v[0], "avg5": v[3]})
    return released, out


def usda():
    page = fetch(USDA_LIST).decode("utf-8", errors="replace")
    m = re.search(r'href="([^"]+/prog\d+\.txt)"', page)
    if not m:
        raise RuntimeError("Crop Progress の最新号が見つかりません")
    url = "https://esmis.nal.usda.gov" + m.group(1) if m.group(1).startswith("/") else m.group(1)
    txt = fetch(url).decode("utf-8", errors="replace")
    released, items = parse_crop_progress(txt)
    last = "last weekly Crop Progress report" in txt
    return {"released": released, "items": items, "season_end": last, "src": SRC_USDA, "url": url}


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

    for key, fn in (("rice", rice), ("ttf", lambda: ttf(today)), ("usda", usda)):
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
