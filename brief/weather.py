"""天気12箇所：気象庁の予報（今日・明日）と過去データ（週比較・月次）。

取得元
  予報   : https://www.jma.go.jp/bosai/forecast/data/forecast/{府県コード}.json
  過去   : 気象庁「過去の気象データ検索」日別値
           https://www.data.jma.go.jp/stats/etrn/view/daily_{s|a}1.php
履歴
  data/history/weather_daily.jsonl   … 毎朝の予報・週比較（1実行1行で追記）
  data/history/weather_obs.json      … 地点別の日別実績（最高・最低・降水量・日照時間）
  data/history/weather_monthly.jsonl … 月次（前月と前年同月の比較）
"""
import json
import re
import time
import calendar
import datetime as dt
from html.parser import HTMLParser

from .common import JST, ROOT, fetch, now_jst, append_jsonl, read_jsonl, load_json, save_json

FORECAST_URL = "https://www.jma.go.jp/bosai/forecast/data/forecast/{office}.json"
ETRN_URL = ("https://www.data.jma.go.jp/stats/etrn/view/daily_{kind}1.php"
            "?prec_no={prec}&block_no={block}&year={y}&month={m}&day=&view=")
SRC_FORECAST = "気象庁 府県天気予報・週間天気予報"
SRC_ETRN = "気象庁 過去の気象データ（日別値）"


def load_points():
    return json.loads((ROOT / "config" / "weather_points.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 天気記号
_WORDS = [("晴", "☀"), ("くもり", "☁"), ("曇", "☁"), ("雨", "☂"), ("雪", "☃")]


def weather_symbol(text: str) -> str:
    """予報文から記号を作る。例「晴れ　時々　くもり」→ ☀|☁、「くもり　のち　雨」→ ☁→☂"""
    if not text:
        return ""
    t = text.replace("　", " ")
    hits = []
    for w, sym in _WORDS:
        for m in re.finditer(w, t):
            hits.append((m.start(), sym))
    hits.sort()
    seq = []
    for pos, sym in hits:
        if not seq or seq[-1][1] != sym:
            seq.append((pos, sym))
    if not seq:
        return ""
    if len(seq) == 1:
        return seq[0][1]
    (p1, s1), (p2, s2) = seq[0], seq[1]
    between = t[p1:p2]
    sep = "|" if re.search("時々|一時|所により", between) else "→"
    return f"{s1}{sep}{s2}"


# ---------------------------------------------------------------- 予報
def _find(areas, key, value):
    for a in areas:
        if a["area"].get(key) == value:
            return a
    return None


def parse_forecast(js, pt, today: dt.date):
    """今日・明日の天気・最高・最低を返す。取れない値は None。"""
    short = js[0]
    report = short.get("reportDatetime")
    report_dt = dt.datetime.fromisoformat(report) if report else None
    notes = []
    days = {d: {"weather": None, "symbol": None, "max": None, "min": None,
                "max_src": None, "min_src": None}
            for d in (today, today + dt.timedelta(days=1))}

    # 天気（一次細分区域）
    ts_w = next((ts for ts in short["timeSeries"] if "weathers" in ts["areas"][0]), None)
    if ts_w:
        area = _find(ts_w["areas"], "code", pt["area"])
        if area is None:
            area = ts_w["areas"][0]
            notes.append(f"天気区域{pt['area']}が見つからず {area['area']['name']} を使用")
        for i, t in enumerate(ts_w["timeDefines"]):
            d = dt.date.fromisoformat(t[:10])
            if d in days and i < len(area.get("weathers", [])):
                txt = area["weathers"][i]
                days[d]["weather"] = txt.replace("　", " ")
                days[d]["symbol"] = weather_symbol(txt)

    # 気温（短期予報）：0時=最低、9時=最高
    ts_t = next((ts for ts in short["timeSeries"] if "temps" in ts["areas"][0]), None)
    if ts_t:
        area = _find(ts_t["areas"], "name", pt["temp_point"])
        if area is None:
            notes.append(f"気温地点{pt['temp_point']}が短期予報に見つからない")
        else:
            cand = {}
            for t, v in zip(ts_t["timeDefines"], area["temps"]):
                if v in ("", None):
                    continue
                d = dt.date.fromisoformat(t[:10])
                hour = int(t[11:13])
                kind = "min" if hour == 0 else "max" if hour == 9 else None
                if kind and d in days:
                    cand.setdefault(d, {})[kind] = float(v)
            for d, c in cand.items():
                mx, mn = c.get("max"), c.get("min")
                # 朝(5時)・昼(11時)の発表では、今日の0時の欄は最低気温ではない（最高と同じ値か、別の値が入る）
                # → 今日の最低気温は常に「－」
                if d == today and report_dt is not None and report_dt.hour < 17 and mn is not None:
                    mn = None
                    notes.append(f"{d} 朝・昼の発表のため今日の最低気温は－")
                # 念のため：最高と同じ値・最高より高い値は最低として扱わない
                elif mx is not None and mn is not None and mn >= mx:
                    mn = None
                    notes.append(f"{d} 最低気温が最高以上のため－")
                if mx is not None:
                    days[d]["max"], days[d]["max_src"] = mx, "府県天気予報"
                if mn is not None:
                    days[d]["min"], days[d]["min_src"] = mn, "府県天気予報"

    # 明日の気温が短期予報にない場合は週間予報で補う（今日分は補わない）
    tomorrow = today + dt.timedelta(days=1)
    if len(js) > 1 and (days[tomorrow]["max"] is None or days[tomorrow]["min"] is None):
        ts_wk = next((ts for ts in js[1]["timeSeries"] if "tempsMax" in ts["areas"][0]), None)
        if ts_wk:
            area = _find(ts_wk["areas"], "name", pt["temp_point"]) or ts_wk["areas"][0]
            for i, t in enumerate(ts_wk["timeDefines"]):
                if dt.date.fromisoformat(t[:10]) != tomorrow:
                    continue
                for kind, key in (("max", "tempsMax"), ("min", "tempsMin")):
                    v = area[key][i] if i < len(area[key]) else ""
                    if days[tomorrow][kind] is None and v not in ("", None):
                        days[tomorrow][kind] = float(v)
                        days[tomorrow][f"{kind}_src"] = "週間天気予報"

    return {
        "report_datetime": report,
        "publishing_office": short.get("publishingOffice"),
        "today": {"date": today.isoformat(), **days[today]},
        "tomorrow": {"date": tomorrow.isoformat(), **days[tomorrow]},
        "notes": notes,
        "report_hour": report_dt.hour if report_dt else None,
    }


# ---------------------------------------------------------------- 過去データ（etrn）
class _TableParser(HTMLParser):
    """id=tablefix1 の表をセル(テキスト, rowspan, colspan, th/td)の行リストに変換"""

    def __init__(self):
        super().__init__()
        self.in_table = False
        self.depth = 0
        self.rows = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            if self.in_table:
                self.depth += 1
            elif a.get("id") == "tablefix1":
                self.in_table, self.depth = True, 0
        if not self.in_table:
            return
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows is not None:
            self.cell = {"tag": tag, "text": "", "rs": int(a.get("rowspan", 1) or 1),
                         "cs": int(a.get("colspan", 1) or 1)}

    def handle_endtag(self, tag):
        if not self.in_table:
            return
        if tag in ("td", "th") and self.cell is not None:
            self.cell["text"] = self.cell["text"].strip()
            self.rows[-1].append(self.cell)
            self.cell = None
        elif tag == "table":
            if self.depth == 0:
                self.in_table = False
            else:
                self.depth -= 1

    def handle_data(self, data):
        if self.in_table and self.cell is not None:
            self.cell["text"] += data


def _header_labels(rows):
    """th だけの見出し行を rowspan/colspan を展開して列ごとのラベルにする"""
    header = [r for r in rows if r and all(c["tag"] == "th" for c in r)]
    grid = {}
    for ri, row in enumerate(header):
        ci = 0
        for c in row:
            while (ri, ci) in grid:
                ci += 1
            for dr in range(c["rs"]):
                for dc in range(c["cs"]):
                    grid[(ri + dr, ci + dc)] = c["text"]
            ci += c["cs"]
    ncol = max((k[1] for k in grid), default=-1) + 1
    labels = []
    for ci in range(ncol):
        parts = []
        for ri in range(len(header)):
            t = grid.get((ri, ci), "")
            if t and (not parts or parts[-1] != t):
                parts.append(t)
        labels.append("/".join(parts))
    return labels


def _col(labels, *words):
    for i, lab in enumerate(labels):
        if all(w in lab for w in words):
            return i
    return None


def _num(s, zero_if_none_phenomenon=False):
    """etrnの値を (数値, 参考値か) に。
    ')' 準正常値 → 採用。']' 資料不足値 → 気象庁の公表値として採用し参考値の印を付ける。
    '×'(欠測)・'///'(観測なし)・'#'(疑問値)・空欄 → None。'--'(現象なし) は降水量のみ 0。"""
    s = (s or "").strip()
    ref = "]" in s
    s = s.replace(")", "").replace("]", "").strip()
    if s == "--" and zero_if_none_phenomenon:
        return 0.0, ref
    if not s or "×" in s or "/" in s or "#" in s or s in ("--", "-"):
        return None, False
    try:
        return float(s), ref
    except ValueError:
        return None, False


def fetch_month_obs(etrn, year, month):
    """1か月分の日別実績 {date: {max,min,precip,sun}} と URL を返す"""
    url = ETRN_URL.format(kind=etrn["kind"], prec=etrn["prec"], block=etrn["block"], y=year, m=month)
    html = fetch(url).decode("utf-8", errors="replace")
    p = _TableParser()
    p.feed(html)
    labels = _header_labels(p.rows)
    ix = {
        "max": _col(labels, "気温", "最高"),
        "min": _col(labels, "気温", "最低"),
        "precip": _col(labels, "降水量", "合計"),
        "sun": _col(labels, "日照時間"),
    }
    if ix["max"] is None or ix["min"] is None:
        raise RuntimeError(f"表の列を特定できません {url} labels={labels}")
    out = {}
    for row in p.rows:
        if not row or row[0]["tag"] != "td":
            continue
        try:
            day = int(re.sub(r"\D", "", row[0]["text"]))
        except ValueError:
            continue
        cells = [c["text"] for c in row]

        rec, ref = {}, []
        for k in ("max", "min", "precip", "sun"):
            i = ix[k]
            v, r = _num(cells[i], k == "precip") if i is not None and i < len(cells) else (None, False)
            rec[k] = v
            if r and v is not None:
                ref.append(k)
        if all(v is None for v in rec.values()):
            continue  # 未来日・未集計
        rec["ref"] = ref  # 資料不足値（参考値）の項目
        out[dt.date(year, month, day).isoformat()] = rec
    return out, url


def _month_complete(st, y, m, today):
    """2か月以上前の月で、全日の最高・最低がそろっていれば取得し直さない（前月・当月は速報値の更新があるため毎回取得）"""
    if y * 12 + m >= today.year * 12 + today.month - 1:
        return False
    n = calendar.monthrange(y, m)[1]
    return all((st.get(dt.date(y, m, d).isoformat()) or {}).get("max") is not None for d in range(1, n + 1))


def update_obs(points, months, fetched_at, errors, today=None):
    """必要な月の実績を取得して weather_obs.json に保存（同じ日は上書き＝速報値の更新を反映）"""
    obs = load_json("weather_obs.json", {})
    for pt in points:
        key = pt["point"]
        st = obs.setdefault(key, {})
        for (y, m) in months:
            if today and _month_complete(st, y, m, today):
                continue
            try:
                data, url = fetch_month_obs(pt["etrn"], y, m)
                for d, rec in data.items():
                    st[d] = {**rec, "src": SRC_ETRN, "url": url, "fetched_at": fetched_at}
            except Exception as e:  # noqa: BLE001
                errors.append(f"{key} {y}-{m:02d} 過去データ: {e}")
            time.sleep(1)
    save_json("weather_obs.json", obs)
    return obs


def _is_ref(r, *keys):
    return any(k in (r.get("ref") or []) for k in keys)


def _mean_daily(st, dates):
    """日平均＝(最高+最低)/2 の平均と、参考値を含むか。1日でも欠ければ None（推測で埋めない）"""
    vals, ref = [], False
    for d in dates:
        r = st.get(d.isoformat())
        if not r or r.get("max") is None or r.get("min") is None:
            return None, False
        vals.append((r["max"] + r["min"]) / 2)
        ref = ref or _is_ref(r, "max", "min")
    return round(sum(vals) / len(vals), 1), ref


def weekly_compare(st, today, n_weeks=4):
    """直近7日（昨日まで）から7日ずつさかのぼった4週分の日平均気温。各週に前の週との差も付ける"""
    weeks = []
    for k in range(n_weeks):
        days = [today - dt.timedelta(days=i) for i in range(1 + 7 * k, 8 + 7 * k)]
        avg, ref = _mean_daily(st, days)
        weeks.append({"from": days[-1].isoformat(), "to": days[0].isoformat(), "avg": avg, "ref": ref})
    for k in range(n_weeks - 1):
        a, b = weeks[k]["avg"], weeks[k + 1]["avg"]
        weeks[k]["diff"] = round(a - b, 1) if a is not None and b is not None else None
        weeks[k]["diff_ref"] = weeks[k]["ref"] or weeks[k + 1]["ref"]
    weeks[-1]["diff"], weeks[-1]["diff_ref"] = None, False
    w0, w1 = weeks[0], weeks[1]
    return {
        "weeks": weeks,
        # 以前の形式（直近と前週の比較）も残す
        "recent_from": w0["from"], "recent_to": w0["to"], "recent_avg": w0["avg"],
        "prev_from": w1["from"], "prev_to": w1["to"], "prev_avg": w1["avg"],
        "diff": w0["diff"], "ref": {"recent_avg": w0["ref"], "prev_avg": w1["ref"], "diff": w0["diff_ref"]},
    }


def month_summary(st, year, month):
    n = calendar.monthrange(year, month)[1]
    dates = [dt.date(year, month, d) for d in range(1, n + 1)]
    recs = [st.get(d.isoformat()) for d in dates]
    avg, ref_t = _mean_daily(st, dates)

    def total(k):
        if any(r is None or r.get(k) is None for r in recs):
            return None, False
        return round(sum(r[k] for r in recs), 1), any(_is_ref(r, k) for r in recs)
    (pr, ref_p), (su, ref_s) = total("precip"), total("sun")
    return {"month": f"{year}-{month:02d}", "avg_temp": avg, "precip": pr, "sun": su,
            "ref": {"avg_temp": ref_t, "precip": ref_p, "sun": ref_s}}


def _prev_month(d: dt.date):
    first = d.replace(day=1)
    last = first - dt.timedelta(days=1)
    return last.year, last.month


# ---------------------------------------------------------------- 実行
def run(today: dt.date | None = None, monthly: bool | None = None):
    now = now_jst()
    today = today or now.date()
    fetched_at = now.isoformat()
    cfg = load_points()
    points = cfg["points"]
    errors = []

    # 予報（府県コードごとに1回取得）
    forecasts = {}
    for office in sorted({p["office"] for p in points}):
        url = FORECAST_URL.format(office=office)
        try:
            forecasts[office] = (json.loads(fetch(url)), url)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{office} 予報: {e}")
        time.sleep(0.5)

    # 過去データ：週比較に必要な月（今日から14日前まで）
    need = {(today.year, today.month)}
    d14 = today - dt.timedelta(days=14)
    need.add((d14.year, d14.month))
    py, pm = _prev_month(today)
    monthly = (today.day == 1) if monthly is None else monthly
    if monthly:
        need |= {(py, pm), (py - 1, pm)}
    # グラフ用：直近13週と、前年の同じ13週
    for back in (0, 364):
        d = today - dt.timedelta(days=back)
        for k in range(0, 13 * 7 + 1, 7):
            x = d - dt.timedelta(days=k)
            need.add((x.year, x.month))
    obs = update_obs(points, sorted(need), fetched_at, errors, today)

    rows = []
    for pt in points:
        row = {k: pt[k] for k in ("region", "sanchi", "point", "office")}
        if pt["office"] in forecasts:
            js, url = forecasts[pt["office"]]
            try:
                row["forecast"] = parse_forecast(js, pt, today)
                row["forecast"]["src"] = SRC_FORECAST
                row["forecast"]["url"] = url
                row["forecast"]["fetched_at"] = fetched_at
            except Exception as e:  # noqa: BLE001
                errors.append(f"{pt['point']} 予報解析: {e}")
                row["forecast"] = None
        else:
            row["forecast"] = None
        row["weekly"] = weekly_compare(obs.get(pt["point"], {}), today)
        row["weekly"]["src"] = SRC_ETRN
        rows.append(row)

    record = {"date": today.isoformat(), "fetched_at": fetched_at, "points": rows, "errors": errors}
    append_jsonl("weather_daily.jsonl", record)

    if monthly:
        mrows = []
        for pt in points:
            st = obs.get(pt["point"], {})
            cur, last = month_summary(st, py, pm), month_summary(st, py - 1, pm)

            def diff(k):
                return round(cur[k] - last[k], 1) if cur[k] is not None and last[k] is not None else None
            mrows.append({"region": pt["region"], "sanchi": pt["sanchi"], "point": pt["point"],
                          "this": cur, "last_year": last,
                          "diff": {k: diff(k) for k in ("avg_temp", "precip", "sun")},
                          "diff_ref": {k: cur["ref"][k] or last["ref"][k] for k in ("avg_temp", "precip", "sun")}})
        append_jsonl("weather_monthly.jsonl", {"month": f"{py}-{pm:02d}", "fetched_at": fetched_at,
                                               "src": SRC_ETRN, "points": mrows})
    return record


def latest():
    daily = read_jsonl("weather_daily.jsonl")
    monthly = read_jsonl("weather_monthly.jsonl")
    return (daily[-1] if daily else None), (monthly[-1] if monthly else None)
