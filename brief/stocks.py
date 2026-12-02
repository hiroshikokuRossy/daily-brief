"""株価27銘柄と円ドル相場：Yahoo Finance のチャートデータから終値を取得。

毎朝   : イオン（前日終値・前日比）と円ドル（現在値・前日比・先週同曜日比）
毎週日曜: 全銘柄の金曜終値（その週の最終取引日）と前週比
履歴
  data/history/market_close.json    … 銘柄別の日別終値 {symbol: {date: close}}
  data/history/stocks_daily.jsonl   … 毎朝の記録
  data/history/stocks_weekly.jsonl  … 毎週の記録
"""
import json
import time
import datetime as dt

from .common import ROOT, JST, fetch, now_jst, append_jsonl, read_jsonl, load_json, save_json

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=3mo&interval=1d"
SRC = "Yahoo Finance"
UTC = dt.timezone.utc


def load_config():
    return json.loads((ROOT / "config" / "stocks.json").read_text(encoding="utf-8"))


def fetch_chart(symbol, tz):
    """日別終値 {date: close} と、現在値・その時刻を返す。日付は tz（東証=JST、為替=UTC）で付ける。"""
    url = CHART_URL.format(symbol=symbol)
    j = json.loads(fetch(url))["chart"]["result"][0]
    closes = {}
    q = j["indicators"]["quote"][0]
    for t, c in zip(j.get("timestamp") or [], q.get("close") or []):
        if c is not None:
            closes[dt.datetime.fromtimestamp(t, tz).date().isoformat()] = round(c, 3)
    m = j["meta"]
    price_time = dt.datetime.fromtimestamp(m["regularMarketTime"], JST).isoformat() if m.get("regularMarketTime") else None
    return closes, m.get("regularMarketPrice"), price_time, url


def _chg(a, b):
    if a is None or b is None or b == 0:
        return None, None
    return round(a - b, 3), round((a - b) / b * 100, 2)


def _last_on_or_before(closes, d):
    keys = [k for k in closes if k <= d.isoformat()]
    return (max(keys), closes[max(keys)]) if keys else (None, None)


def _symbols(cfg):
    for g in cfg["groups"]:
        for it in g["items"]:
            yield g["name"], it, it["code"] + ".T"


def run(today=None, weekly=None):
    now = now_jst()
    today = today or now.date()
    fetched_at = now.isoformat()
    cfg = load_config()
    weekly = (today.weekday() == 6) if weekly is None else weekly  # 日曜
    hist = load_json("market_close.json", {})
    errors, meta = [], {}

    targets = [(g, it, s) for g, it, s in _symbols(cfg) if weekly or it.get("daily")]
    for _, it, sym in targets:
        try:
            closes, price, ptime, url = fetch_chart(sym, JST)
            hist.setdefault(sym, {}).update(closes)
            meta[sym] = {"url": url, "price": price, "price_time": ptime}
        except Exception as e:  # noqa: BLE001
            errors.append(f"{it['name']}({it['code']}): {e}")
        time.sleep(0.5)

    fx_sym = cfg["fx"]["symbol"]
    try:
        closes, price, ptime, url = fetch_chart(fx_sym, UTC)
        hist.setdefault(fx_sym, {}).update(closes)
        meta[fx_sym] = {"url": url, "price": price, "price_time": ptime}
    except Exception as e:  # noqa: BLE001
        errors.append(f"円ドル: {e}")
    save_json("market_close.json", hist)

    # 毎朝：日次銘柄（最新の終値と前営業日比）
    daily = []
    for g, it, sym in _symbols(cfg):
        if not it.get("daily"):
            continue
        c = hist.get(sym, {})
        # 大引け（15:30）前は今日の場中の値を使わない
        cutoff = today if (now.date() == today and now.time() < dt.time(15, 30)) else today + dt.timedelta(days=1)
        keys = sorted(k for k in c if k < cutoff.isoformat())
        last_d = keys[-1] if keys else None
        prev_d = keys[-2] if len(keys) > 1 else None
        last, prev = (c[last_d] if last_d else None), (c[prev_d] if prev_d else None)
        diff, pct = _chg(last, prev)
        wk_d = (dt.date.fromisoformat(last_d) - dt.timedelta(days=7)).isoformat() if last_d else None
        wk = c.get(wk_d) if wk_d else None
        wdiff, wpct = _chg(last, wk)
        daily.append({"group": g, "code": it["code"], "name": it["name"], "date": last_d, "close": last,
                      "prev_date": prev_d, "prev_close": prev, "diff": diff, "pct": pct,
                      "week_date": wk_d if wk is not None else None, "week_close": wk,
                      "week_diff": wdiff, "week_pct": wpct,
                      "src": SRC, "url": meta.get(sym, {}).get("url")})

    # 円ドル：現在値、前日（前のUTC日）終値、先週同曜日の終値
    fx = None
    c = hist.get(fx_sym, {})
    if fx_sym in meta:
        m = meta[fx_sym]
        utc_today = dt.datetime.fromisoformat(m["price_time"]).astimezone(UTC).date() if m.get("price_time") else None
        cur = m.get("price")
        prev_d, prev = _last_on_or_before(c, utc_today - dt.timedelta(days=1)) if utc_today else (None, None)
        wk_d = (utc_today - dt.timedelta(days=7)).isoformat() if utc_today else None
        wk = c.get(wk_d)
        d1, p1 = _chg(cur, prev)
        d7, p7 = _chg(cur, wk)
        fx = {"name": cfg["fx"]["name"], "price": cur, "price_time": m.get("price_time"),
              "prev_date": prev_d, "prev_close": prev, "diff": d1, "pct": p1,
              "week_date": wk_d if wk is not None else None, "week_close": wk, "week_diff": d7, "week_pct": p7,
              "src": SRC, "url": m.get("url")}

    rec = {"date": today.isoformat(), "fetched_at": fetched_at, "daily": daily, "fx": fx, "errors": errors}
    append_jsonl("stocks_daily.jsonl", rec)

    if weekly:
        # 直近の金曜（その週の最終取引日）と、その前の週の最終取引日
        last_fri = today - dt.timedelta(days=(today.weekday() - 4) % 7)
        rows = []
        for g, it, sym in _symbols(cfg):
            c = hist.get(sym, {})
            d1, v1 = _last_on_or_before(c, last_fri)
            # その週（月〜金）に取引がなければ「－」
            if d1 and d1 < (last_fri - dt.timedelta(days=4)).isoformat():
                d1, v1 = None, None
            d0, v0 = _last_on_or_before(c, last_fri - dt.timedelta(days=7))
            if d0 and d0 < (last_fri - dt.timedelta(days=11)).isoformat():
                d0, v0 = None, None
            diff, pct = _chg(v1, v0)
            rows.append({"group": g, "code": it["code"], "name": it["name"], "note": it.get("note"),
                         "date": d1, "close": v1, "prev_date": d0, "prev_close": v0, "diff": diff, "pct": pct})
        append_jsonl("stocks_weekly.jsonl", {"week_ending": last_fri.isoformat(), "fetched_at": fetched_at,
                                             "src": SRC, "groups": [g["name"] for g in cfg["groups"]],
                                             "rows": rows, "errors": errors})
    return rec


def latest():
    d, w = read_jsonl("stocks_daily.jsonl"), read_jsonl("stocks_weekly.jsonl")
    return (d[-1] if d else None), (w[-1] if w else None)
