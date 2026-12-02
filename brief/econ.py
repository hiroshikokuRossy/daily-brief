"""毎月1日：エネルギー価格（千葉）・消費者物価指数・農業生産資材価格指数。

取得元
  千葉市の小売価格・中分類指数 : 千葉県統計課「千葉市消費者物価指数」月報（総務省 小売物価統計調査・消費者物価指数）
  全国の消費者物価指数         : 総務省統計局 CSV（2025年基準）
  LPガス（千葉県・全国）        : 石油情報センター LPガス価格 確報（偶数月調査）
  農業生産資材価格指数          : 農林水産省 農業物価統計（e-Stat Excel）
  軽油・A重油                   : 日本銀行「企業物価指数」（国内企業物価指数・全国の品目指数）
                                  ※千葉の価格は資源エネルギー庁の公表サイトが海外からの接続を拒否するため取得不可
履歴
  data/history/econ_monthly.jsonl
"""
import io
import re
import csv
import datetime as dt

from .common import fetch, now_jst, append_jsonl, read_jsonl

CHIBA_BASE = "https://www.pref.chiba.lg.jp/toukei/toukeidata/shi-shouhisha/"
CPI_CSV = "https://www.stat.go.jp/data/cpi/2025/csv/zmi2025aa.csv"
LP_XLS = "https://oil-info.ieej.or.jp/price/data/LP201104.xls"
MAFF_PAGE = "https://www.maff.go.jp/j/tokei/kouhyou/noubukka/"

SRC_CHIBA = "千葉県統計課「千葉市消費者物価指数」（総務省 小売物価統計調査・消費者物価指数）"
SRC_CPI = "総務省統計局 消費者物価指数（2025年基準）"
SRC_LP = "石油情報センター LPガス価格（確報・偶数月調査）"
SRC_MAFF = "農林水産省 農業物価統計（農業生産資材価格指数）"
SRC_BOJ = "日本銀行「企業物価指数」（国内企業物価指数）"
BOJ_API = "https://www.stat-search.boj.or.jp/api/v1/getDataCode?format=json&lang=jp&db=PR01&code={codes}&startDate={start}"
BOJ_META = "https://www.stat-search.boj.or.jp/api/v1/getMetadata?format=json&lang=jp&db=PR01"
# 2020年基準の国内企業物価指数（基準改定で系列が変わったら、メタデータから探し直す）
BOJ_FUEL = {"軽油": "PRCG20_2200650005", "A重油": "PRCG20_2200650006"}

PRICE_ITEMS = ["電気代", "プロパンガス", "ガソリン", "灯油"]
CPI_ITEMS = ["総合", "生鮮食品", "生鮮野菜", "エネルギー", "電気代", "ガス代"]
MAT_ITEMS = ["農業生産資材総合", "肥料", "農業薬剤", "飼料", "光熱動力", "諸材料", "種苗及び苗木", "農機具", "建築資材"]


def _norm(s):
    return re.sub(r"[\s　]", "", str(s if s is not None else ""))


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _pct(a, b):
    return round((a / b - 1) * 100, 1) + 0.0 if a is not None and b not in (None, 0) else None


def _ym(y, m):
    return f"{y}-{m:02d}"


def _shift(y, m, k):
    t = y * 12 + (m - 1) + k
    return t // 12, t % 12 + 1


def _xlsx(url):
    import openpyxl
    return openpyxl.load_workbook(io.BytesIO(fetch(url)), read_only=True, data_only=True)


# ---------------------------------------------------------------- 千葉市
def chiba_latest_month():
    html = fetch(CHIBA_BASE + "index.html").decode("utf-8", errors="replace")
    best = None
    for r, m in re.findall(r"shi-shouhisha/r(\d\d)-(\d{1,2})\.html", html):
        ym = (2018 + int(r), int(m))  # 令和n年 = 2018+n
        best = max(best, ym) if best else ym
    return best


def chiba_prices(y, m):
    """付表 主要調査品目の小売価格 → {品目: (単位, 価格)}"""
    url = f"{CHIBA_BASE}documents/{y % 100:02d}{m:02d}bukka5.xlsx"
    wb = _xlsx(url)
    out = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            cells = list(row)
            for i, v in enumerate(cells):
                if _norm(v) in PRICE_ITEMS and i + 2 < len(cells):
                    out[_norm(v)] = (str(cells[i + 1] or ""), _num(cells[i + 2]))
    return out, url


def chiba_index(y, m):
    """第1表 中分類指数 → {区分: (指数, 前月比, 前年同月比)}（県公表値）"""
    url = f"{CHIBA_BASE}documents/{y % 100:02d}{m:02d}bukka1.xlsx"
    wb = _xlsx(url)
    out = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            cells = list(row)
            for i, v in enumerate(cells):
                k = _norm(v)
                if k in CPI_ITEMS and k not in out:
                    # 区分名の右にある数値3つ（指数・前月比・前年同月比）。間の空セルは飛ばす
                    vals = [x for x in cells[i + 1:i + 8] if x is not None and str(x).strip() != ""]
                    nums = [_num(x) for x in vals[:3]]
                    if len(nums) == 3:
                        out[k] = tuple(nums)
    return out, url


# ---------------------------------------------------------------- 全国CPI
def national_cpi():
    rows = list(csv.reader(io.StringIO(fetch(CPI_CSV).decode("cp932"))))
    names = rows[0]
    col = {}
    for i, n in enumerate(names):
        if n in CPI_ITEMS and n not in col:
            col[n] = i
    data = {r[0]: r for r in rows if re.fullmatch(r"\d{6}", r[0] or "")}
    return col, data


def cpi_values(col, data, y, m):
    out = {}
    key = f"{y}{m:02d}"
    pk = "%d%02d" % _shift(y, m, -1)
    yk = f"{y - 1}{m:02d}"
    for n, i in col.items():
        cur = _num(data.get(key, [None] * (i + 1))[i]) if key in data else None
        prv = _num(data[pk][i]) if pk in data else None
        yr = _num(data[yk][i]) if yk in data else None
        out[n] = (cur, _pct(cur, prv), _pct(cur, yr))
    return out


# ---------------------------------------------------------------- LPガス（偶数月）
_KANJI_NUM = str.maketrans("０１２３４５６７８９", "0123456789")


def lp_series(sheet="10m3"):
    """{'千葉県'|'全国計': {YYYY-MM: 円}}"""
    import xlrd
    book = xlrd.open_workbook(file_contents=fetch(LP_XLS))
    sh = next((s for s in book.sheets() if _norm(s.name).lower() in (sheet, sheet.replace("m", "ｍ"))), book.sheets()[1])
    # 見出し：年度の行と月の行
    yr_row = mo_row = None
    for r in range(min(10, sh.nrows)):
        vals = [_norm(v) for v in sh.row_values(r)]
        if any("年度" in v for v in vals):
            yr_row = r
        if sum(1 for v in vals if re.fullmatch(r"[０-９\d]+月", v)) > 3:
            mo_row = r
    cols, fy = {}, None
    for c in range(2, sh.ncols):
        yv = _norm(sh.cell_value(yr_row, c)).translate(_KANJI_NUM)
        mm = re.match(r"(平成|令和)(\d+|元)年度", yv)
        if mm:
            n = 1 if mm.group(2) == "元" else int(mm.group(2))
            fy = (1988 if mm.group(1) == "平成" else 2018) + n
        mv = re.match(r"(\d+)月", _norm(sh.cell_value(mo_row, c)).translate(_KANJI_NUM))
        if fy and mv:
            mon = int(mv.group(1))
            cols[c] = _ym(fy + (1 if mon <= 3 else 0), mon)
    out = {}
    for r in range(sh.nrows):
        name = _norm(sh.cell_value(r, 1))
        if name in ("千葉県", "全国計") and name not in out:
            out[name] = {ym: _num(sh.cell_value(r, c)) for c, ym in cols.items() if _num(sh.cell_value(r, c)) is not None}
    return out, sh.name


# ---------------------------------------------------------------- 農業生産資材価格指数
def maff_materials():
    html = fetch(MAFF_PAGE).decode("utf-8", errors="replace")
    links = sorted(set(re.findall(r"https://www\.e-stat\.go\.jp/stat-search/files/data\?sinfid=\d+&(?:amp;)?ext=xls", html)))
    best = None
    for u in links:
        u = u.replace("&amp;", "&")
        try:
            res = _maff_parse(_xlsx(u))
        except Exception:  # noqa: BLE001  形式の違う（印刷用の）ファイルは飛ばす
            continue
        m = re.match(r"(\d{4})年(\d+)月", res["month"])
        ym = _ym(int(m.group(1)), int(m.group(2)))
        if not best or ym > best[0]:
            best = (ym, res, u)
    if not best:
        raise RuntimeError("農業物価統計のExcelが見つかりません")
    ym, res, u = best
    items = [{"name": n, "index": res["idx"].get(n), "mom": res["mom"].get(n), "yoy": res["yoy"].get(n)}
             for n in MAT_ITEMS]
    return {"month": ym, "status": res["status"], "items": items, "src": SRC_MAFF, "url": u}


def _maff_parse(wb):
    res = {}
    for key, sn in (("idx", "ｱ"), ("mom", "ｲ"), ("yoy", "ｳ")):
        sheet = next(s for s in wb.sheetnames if s.startswith("2(1)" + sn))
        rows = [r for r in wb[sheet].iter_rows(values_only=True)]
        hi = next(i for i, r in enumerate(rows) if r and "銘柄等級" in [str(x) for x in r])
        names = {c: _norm(v) for c, v in enumerate(rows[hi - 1]) if v}
        data = [r for r in rows[hi + 1:] if r and len(r) > 5 and r[1] == "月"]
        last = data[-1]
        res[key] = {names[c]: _num(last[c]) for c in names if c >= 6}
        res["month"] = str(last[4])
        res["status"] = str(last[0])
    return res


# ---------------------------------------------------------------- 軽油・A重油（日本銀行）
def _boj_find_codes():
    """最新基準の国内企業物価指数から軽油・A重油の系列コードを探す"""
    import json
    meta = json.loads(fetch(BOJ_META, timeout=120))["RESULTSET"]
    best = {}
    for r in meta:
        cat = r.get("CATEGORY_J", "")
        if "国内企業物価指数" not in cat or "消費税を除く" in cat:
            continue
        name = _norm(r.get("NAME_OF_TIME_SERIES_J", "")).replace("Ａ", "A").split("/")[-1].strip("_")
        if name in BOJ_FUEL and r.get("END_OF_THE_TIME_SERIES"):
            if name not in best or r["END_OF_THE_TIME_SERIES"] > best[name][1]:
                best[name] = (r["SERIES_CODE"], r["END_OF_THE_TIME_SERIES"])
    return {k: v[0] for k, v in best.items()}


def boj_fuel(today):
    import json
    start = f"{today.year - 2}01"
    codes = dict(BOJ_FUEL)
    j = json.loads(fetch(BOJ_API.format(codes=",".join(codes.values()), start=start)))
    res = {r["SERIES_CODE"]: r for r in j.get("RESULTSET", [])}
    # 系列が止まっている（基準改定など）場合はメタデータから探し直す
    stale = [r for r in res.values() if r["VALUES"]["SURVEY_DATES"] and
             str(r["VALUES"]["SURVEY_DATES"][-1]) < "%d%02d" % _shift(today.year, today.month, -4)]
    if not res or stale:
        codes = _boj_find_codes()
        j = json.loads(fetch(BOJ_API.format(codes=",".join(codes.values()), start=start)))
        res = {r["SERIES_CODE"]: r for r in j.get("RESULTSET", [])}
    out = []
    for name, code in codes.items():
        r = res.get(code)
        if not r:
            out.append({"name": name, "code": code, "month": None, "index": None, "mom": None, "yoy": None})
            continue
        vals = {str(d): _num(v) for d, v in zip(r["VALUES"]["SURVEY_DATES"], r["VALUES"]["VALUES"]) if _num(v) is not None}
        last = max(vals)
        y, m = int(last[:4]), int(last[4:])
        cur = vals[last]
        out.append({"name": name, "code": code, "month": _ym(y, m), "index": cur,
                    "mom": _pct(cur, vals.get("%d%02d" % _shift(y, m, -1))),
                    "yoy": _pct(cur, vals.get(f"{y - 1}{m:02d}"))})
    return {"items": out, "src": SRC_BOJ, "url": BOJ_API.format(codes=",".join(codes.values()), start=start)}


# ---------------------------------------------------------------- 実行
def run():
    now = now_jst()
    fetched_at = now.isoformat()
    errors = []
    rec = {"run_date": now.date().isoformat(), "fetched_at": fetched_at, "errors": errors}

    # 千葉市（小売価格・指数）
    try:
        cy, cm = chiba_latest_month()
        cur, url = chiba_prices(cy, cm)
        try:
            prv, _ = chiba_prices(*_shift(cy, cm, -1))
        except Exception as e:  # noqa: BLE001
            prv = {}
            errors.append(f"千葉市 前月の小売価格: {e}")
        try:
            yr, _ = chiba_prices(cy - 1, cm)
        except Exception as e:  # noqa: BLE001
            yr = {}
            errors.append(f"千葉市 前年同月の小売価格: {e}")
        prices = []
        for n in PRICE_ITEMS:
            unit, v = cur.get(n, ("", None))
            p = prv.get(n, ("", None))[1]
            q = yr.get(n, ("", None))[1]
            prices.append({"name": n, "unit": unit, "price": v, "prev": p, "mom": _pct(v, p),
                           "last_year": q, "yoy": _pct(v, q)})
        idx, iurl = chiba_index(cy, cm)
        rec["chiba"] = {"month": _ym(cy, cm), "prices": prices,
                        "index": {k: {"index": v[0], "mom": v[1], "yoy": v[2]} for k, v in idx.items()},
                        "src": SRC_CHIBA, "url": url, "index_url": iurl}
    except Exception as e:  # noqa: BLE001
        errors.append(f"千葉市 消費者物価: {e}")
        rec["chiba"] = None

    # 全国CPI（千葉市と同じ月、および全国の最新月）
    try:
        col, data = national_cpi()
        latest = max(data)
        ly, lm = int(latest[:4]), int(latest[4:])
        rec["national"] = {"month": _ym(ly, lm), "src": SRC_CPI, "url": CPI_CSV,
                           "values": {k: dict(zip(("index", "mom", "yoy"), v)) for k, v in cpi_values(col, data, ly, lm).items()}}
        if rec.get("chiba"):
            y, m = map(int, rec["chiba"]["month"].split("-"))
            rec["national_same_month"] = {"month": _ym(y, m),
                                          "values": {k: dict(zip(("index", "mom", "yoy"), v)) for k, v in cpi_values(col, data, y, m).items()}}
    except Exception as e:  # noqa: BLE001
        errors.append(f"全国 消費者物価指数: {e}")
        rec["national"] = None

    # LPガス
    try:
        ser, sheet = lp_series()
        ch, nz = ser.get("千葉県", {}), ser.get("全国計", {})
        last = max(ch) if ch else None
        if last:
            y, m = map(int, last.split("-"))
            prev = _ym(*_shift(y, m, -2))
            ly = _ym(y - 1, m)
            v = ch[last]
            rec["lpgas"] = {"month": last, "size": sheet, "chiba": v, "national": nz.get(last),
                            "diff_national": round(v - nz[last]) if nz.get(last) is not None else None,
                            "prev_month": prev, "prev": ch.get(prev), "mom": _pct(v, ch.get(prev)),
                            "last_year": ch.get(ly), "yoy": _pct(v, ch.get(ly)), "src": SRC_LP, "url": LP_XLS}
    except Exception as e:  # noqa: BLE001
        errors.append(f"LPガス: {e}")
        rec["lpgas"] = None

    # 農業生産資材
    try:
        rec["materials"] = maff_materials()
    except Exception as e:  # noqa: BLE001
        errors.append(f"農業生産資材価格指数: {e}")
        rec["materials"] = None

    try:
        rec["fuel"] = boj_fuel(now.date())
    except Exception as e:  # noqa: BLE001
        errors.append(f"軽油・A重油（日本銀行）: {e}")
        rec["fuel"] = None
    append_jsonl("econ_monthly.jsonl", rec)
    return rec


def latest():
    r = read_jsonl("econ_monthly.jsonl")
    return r[-1] if r else None
