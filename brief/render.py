"""履歴からスマホ向けの日次ブリーフ画面（docs/index.html）を作る。"""
from html import escape

from .common import ROOT, DASH, now_jst
from . import weather, stocks

CSS = """
:root{--bg:#f6f7f5;--card:#fff;--fg:#1d2420;--sub:#5f6b64;--line:#e2e6e3;--up:#c0392b;--down:#1f6fb2;--head:#eef2ee}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#121513;--card:#1b201d;--fg:#e8ece9;--sub:#9aa6a0;--line:#2c332f;--up:#ff7b6b;--down:#6fb3ff;--head:#222a25}}
:root[data-theme="dark"]{--bg:#121513;--card:#1b201d;--fg:#e8ece9;--sub:#9aa6a0;--line:#2c332f;--up:#ff7b6b;--down:#6fb3ff;--head:#222a25}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;font-size:15px;line-height:1.45}
header{padding:16px 16px 4px}
h1{font-size:20px;margin:0}
.date{color:var(--sub);font-size:13px}
section{background:var(--card);margin:12px 16px;border-radius:12px;padding:12px;border:1px solid var(--line)}
h2{font-size:16px;margin:0 0 8px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:5px 3px;border-bottom:1px solid var(--line);text-align:center;white-space:nowrap}
th{font-size:12px;color:var(--sub);font-weight:600}
td.l,th.l{text-align:left}
tr.reg td{background:var(--head);font-size:12px;font-weight:700;text-align:left;color:var(--sub)}
.pt{font-weight:600}.pt small{display:block;font-weight:400;color:var(--sub);font-size:11px}
.wx{font-size:17px}.hi{color:var(--up)}.lo{color:var(--down)}
.up{color:var(--up)}.down{color:var(--down)}
.src{color:var(--sub);font-size:11px;margin-top:8px}
.err{color:var(--up);font-size:12px}
details summary{cursor:pointer;color:var(--sub);font-size:12px}
.scroll{overflow-x:auto}
.ref{color:var(--sub);font-size:11px}
"""


def fmt(v, digits=1, sign=False):
    if v is None:
        return DASH
    s = f"{v:+.{digits}f}" if sign else f"{v:.{digits}f}"
    return s


def refmark(v, is_ref):
    """参考値（資料不足値を含む）には＊を付ける"""
    return '<span class="ref">＊</span>' if v is not None and is_ref else ""


def cls_diff(v):
    return "" if v is None or v == 0 else ("up" if v > 0 else "down")


def short_time(iso):
    if not iso:
        return DASH
    return iso[5:16].replace("T", " ").replace("-", "/")


def _grouped(points, regions):
    for reg in regions:
        items = [p for p in points if p["region"] == reg]
        if items:
            yield reg, items


def weather_section(rec, regions):
    if not rec:
        return f"<section><h2>天気</h2><p>{DASH}（まだデータがありません）</p></section>"
    out = ['<section><h2>天気（今日・明日）</h2><div class="scroll"><table>',
           '<tr><th class="l">産地<br>(地点)</th><th colspan="3">今日</th><th colspan="3">明日</th></tr>',
           '<tr><th></th><th>天気</th><th>最高</th><th>最低</th><th>天気</th><th>最高</th><th>最低</th></tr>']
    reports = set()
    for reg, items in _grouped(rec["points"], regions):
        out.append(f'<tr class="reg"><td colspan="7">{escape(reg)}</td></tr>')
        for p in items:
            f = p.get("forecast")
            cells = []
            for k in ("today", "tomorrow"):
                d = f[k] if f else {}
                wx = d.get("symbol") or DASH
                title = escape(d.get("weather") or "")
                cells.append(f'<td class="wx" title="{title}">{escape(wx)}</td>'
                             f'<td class="hi">{fmt(d.get("max"), 0)}</td><td class="lo">{fmt(d.get("min"), 0)}</td>')
            if f and f.get("report_datetime"):
                reports.add(f["report_datetime"])
            out.append(f'<tr><td class="l pt">{escape(p["sanchi"])}<small>{escape(p["point"])}</small></td>{"".join(cells)}</tr>')
    out.append("</table></div>")
    rep = "、".join(short_time(r) for r in sorted(reports)) or DASH
    out.append(f'<div class="src">出所：{weather.SRC_FORECAST}（発表 {rep}）／取得 {short_time(rec["fetched_at"])}<br>'
               f'記号 ☀晴 ☁くもり ☂雨 ☃雪　|＝時々・一時　→＝のち。「{DASH}」は発表なし・取得不可。</div>')
    # 天気の文章（タップで開く）
    out.append("<details><summary>予報文を表示</summary><table>")
    for p in rec["points"]:
        f = p.get("forecast") or {}
        t = (f.get("today") or {}).get("weather") or DASH
        m = (f.get("tomorrow") or {}).get("weather") or DASH
        out.append(f'<tr><td class="l pt">{escape(p["sanchi"])}</td><td class="l" style="white-space:normal">今日 {escape(t)}<br>明日 {escape(m)}</td></tr>')
    out.append("</table></details></section>")
    return "".join(out)


def weekly_section(rec, regions):
    if not rec:
        return ""
    w0 = rec["points"][0]["weekly"]
    out = ['<section><h2>日平均気温 週比較</h2><table>',
           f'<tr><th class="l">産地</th><th>直近7日<br><small>{w0["recent_from"][5:]}〜{w0["recent_to"][5:]}</small></th>'
           f'<th>前の7日<br><small>{w0["prev_from"][5:]}〜{w0["prev_to"][5:]}</small></th><th>差</th></tr>']
    for reg, items in _grouped(rec["points"], regions):
        out.append(f'<tr class="reg"><td colspan="4">{escape(reg)}</td></tr>')
        for p in items:
            w = p["weekly"]
            rf = w.get("ref") or {}
            out.append(f'<tr><td class="l pt">{escape(p["sanchi"])}<small>{escape(p["point"])}</small></td>'
                       f'<td>{fmt(w["recent_avg"])}{refmark(w["recent_avg"], rf.get("recent_avg"))}</td>'
                       f'<td>{fmt(w["prev_avg"])}{refmark(w["prev_avg"], rf.get("prev_avg"))}</td>'
                       f'<td class="{cls_diff(w["diff"])}">{fmt(w["diff"], sign=True)}{refmark(w["diff"], rf.get("diff"))}</td></tr>')
    out.append(f'</table><div class="src">日平均気温＝（最高＋最低）÷2、単位℃。1日でも欠測があれば「{DASH}」。'
               f'<br>＊＝参考値（気象庁の「資料不足値」を含む）。<br>出所：{weather.SRC_ETRN}／取得 {short_time(rec["fetched_at"])}</div></section>')
    return "".join(out)


def monthly_section(mrec, regions):
    if not mrec:
        return ""
    y, m = mrec["month"].split("-")
    out = [f'<section><h2>月次 {int(y)}年{int(m)}月（前年同月比）</h2><div class="scroll"><table>',
           '<tr><th class="l">産地</th><th>平均気温 ℃<br><small>前年差</small></th><th>降水量 mm<br><small>前年差</small></th>'
           '<th>日照時間<br><small>前年差</small></th></tr>']
    for reg, items in _grouped(mrec["points"], regions):
        out.append(f'<tr class="reg"><td colspan="4">{escape(reg)}</td></tr>')
        for p in items:
            t, d = p["this"], p["diff"]
            tr, dr = t.get("ref") or {}, p.get("diff_ref") or {}
            cells = "".join(
                f'<td>{fmt(t[k])}{refmark(t[k], tr.get(k))}<br>'
                f'<small class="{cls_diff(d[k])}">{fmt(d[k], sign=True)}{refmark(d[k], dr.get(k))}</small></td>'
                for k in ("avg_temp", "precip", "sun"))
            out.append(f'<tr><td class="l pt">{escape(p["sanchi"])}<small>{escape(p["point"])}</small></td>{cells}</tr>')
    out.append(f'</table></div><div class="src">平均気温は日平均（（最高＋最低）÷2）の月平均。'
               f'欠測日がある月は「{DASH}」。<br>＊＝参考値（気象庁の「資料不足値」を含む）。<br>出所：{mrec["src"]}／取得 {short_time(mrec["fetched_at"])}</div></section>')
    return "".join(out)


def price(v, fx=False):
    if v is None:
        return DASH
    if fx:
        return f"{v:,.2f}"
    return f"{v:,.0f}" if abs(v - round(v)) < 0.05 else f"{v:,.1f}"


def chg(diff, pct, fx=False):
    if diff is None:
        return f"<td>{DASH}</td>"
    d = f"{diff:+,.2f}" if fx else (f"{diff:+,.0f}" if abs(diff - round(diff)) < 0.05 else f"{diff:+,.1f}")
    return f'<td class="{cls_diff(diff)}">{d}<br><small>{pct:+.2f}%</small></td>'


def md(iso):
    return f"{int(iso[5:7])}/{int(iso[8:10])}" if iso else DASH


def market_section(drec):
    if not drec:
        return ""
    out = ['<section><h2>株価・為替（毎朝）</h2><table>',
           '<tr><th class="l">銘柄</th><th>終値・現在値</th><th>前日比</th><th>先週同曜日比</th></tr>']
    for r in drec["daily"]:
        out.append(f'<tr><td class="l pt">{escape(r["name"])}<small>{r["code"]}・{md(r["date"])}終値</small></td>'
                   f'<td>{price(r["close"])}</td>{chg(r["diff"], r["pct"])}{chg(r.get("week_diff"), r.get("week_pct"))}</tr>')
    fx = drec.get("fx")
    if fx:
        out.append(f'<tr><td class="l pt">円ドル<small>{short_time(fx["price_time"])}時点</small></td>'
                   f'<td>{price(fx["price"], True)}</td>{chg(fx["diff"], fx["pct"], True)}'
                   f'{chg(fx["week_diff"], fx["week_pct"], True)}</tr>')
    else:
        out.append(f'<tr><td class="l pt">円ドル</td><td>{DASH}</td><td>{DASH}</td><td>{DASH}</td></tr>')
    note = ""
    if fx:
        note = (f'円ドルの前日比は{md(fx["prev_date"])}終値、先週同曜日比は'
                f'{md(fx["week_date"]) if fx["week_date"] else DASH}終値との比較（日付は世界標準時）。<br>')
    out.append(f'</table><div class="src">{note}株価の前日比は前営業日、先週同曜日比は7日前の終値との比較（休場なら「{DASH}」）。'
               f'<br>出所：{stocks.SRC}／取得 {short_time(drec["fetched_at"])}</div></section>')
    return "".join(out)


def weekly_stock_section(wrec):
    if not wrec:
        return ""
    out = [f'<section><h2>株価 週次（{md(wrec["week_ending"])}週・前週比）</h2><table>',
           '<tr><th class="l">銘柄</th><th>週末終値</th><th>前週比</th></tr>']
    for g in wrec["groups"]:
        rows = [r for r in wrec["rows"] if r["group"] == g]
        rows.sort(key=lambda r: (r["pct"] is None, -(r["pct"] or 0)))
        out.append(f'<tr class="reg"><td colspan="3">{escape(g)}</td></tr>')
        for r in rows:
            note = f'<small>※{escape(r["note"])}</small>' if r.get("note") else ""
            out.append(f'<tr><td class="l pt" style="white-space:normal">{escape(r["name"])}<small>{r["code"]}・{md(r["date"])}</small>{note}</td>'
                       f'<td>{price(r["close"])}</td>{chg(r["diff"], r["pct"])}</tr>')
    out.append(f'</table><div class="src">業種ごとに前週比の大きい順。前週比は前の週の最終取引日の終値との比較。'
               f'<br>出所：{wrec["src"]}／取得 {short_time(wrec["fetched_at"])}</div></section>')
    return "".join(out)


def build():
    cfg = weather.load_points()
    rec, mrec = weather.latest()
    srec, wrec = stocks.latest()
    now = now_jst()
    errs = ((rec or {}).get("errors") or []) + ((srec or {}).get("errors") or [])
    err_html = ""
    if errs:
        items = "".join(f"<li>{escape(e)}</li>" for e in errs)
        err_html = f'<section><details><summary class="err">取得エラー {len(errs)}件</summary><ul class="err">{items}</ul></details></section>'
    body = (weather_section(rec, cfg["regions"]) + weekly_section(rec, cfg["regions"])
            + market_section(srec) + weekly_stock_section(wrec)
            + monthly_section(mrec, cfg["regions"]) + err_html)
    date = rec["date"] if rec else now.date().isoformat()
    html = f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>日次ブリーフ</title><style>{CSS}</style></head><body>
<header><h1>日次ブリーフ</h1><div class="date">{date}　（画面作成 {short_time(now.isoformat())}）</div></header>
{body}
</body></html>"""
    out = ROOT / "docs" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
