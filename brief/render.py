"""履歴からスマホ向けの日次ブリーフ画面（docs/index.html）を作る。"""
import re
import unicodedata
from html import escape

from .common import ROOT, DASH, now_jst
from . import weather, stocks, econ, weekly, market, charts, longrange, rainmap, alerts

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
.enso{font-size:13px;background:var(--head);border-radius:8px;padding:8px;margin-bottom:8px;line-height:1.5}
.pbar{color:var(--sub);font-size:10px}
.lrlist{font-size:13px;padding-left:18px;margin:6px 0}
.minigrid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.mini{border:1px solid var(--line);border-radius:8px;padding:4px 6px}
.mini .mt{font-size:12px;font-weight:700}.mini .mt small{font-weight:400;color:var(--sub)}
.mini .mv{font-size:13px;font-variant-numeric:tabular-nums}
.mini svg{width:100%;height:auto;display:block}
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


def four_week_chart(rec, regions):
    """12産地の小さな折れ線（3週前→直近）。縦軸の1℃あたりの長さを全産地でそろえ、傾きを比べられるようにする"""
    pts = []
    for reg, items in _grouped(rec["points"], regions):
        for p in items:
            ws = (p["weekly"].get("weeks") or [])[::-1]  # 古い週から
            pts.append((p, [w.get("avg") for w in ws], ws))
    spans = [max(v for v in vals if v is not None) - min(v for v in vals if v is not None)
             for _, vals, _ in pts if any(v is not None for v in vals)]
    span = max(spans + [2.0]) + 1.0
    W, H, L, R, T, B = 110, 66, 6, 6, 16, 6
    cells = []
    for p, vals, ws in pts:
        got = [v for v in vals if v is not None]
        if not got:
            cells.append(f'<div class="mini"><div class="mt">{escape(p["sanchi"])}</div><div class="mv">{DASH}</div></div>')
            continue
        mid = (max(got) + min(got)) / 2
        lo = mid - span / 2

        def xy(i, v):
            return L + (W - L - R) * i / max(1, len(vals) - 1), T + (H - T - B) * (1 - (v - lo) / span)
        d, pen = [], False
        for i, v in enumerate(vals):
            if v is None:
                pen = False
                continue
            x, y = xy(i, v)
            d.append(f"{'L' if pen else 'M'}{x:.1f},{y:.1f}")
            pen = True
        dots = "".join(f'<circle cx="{xy(i, v)[0]:.1f}" cy="{xy(i, v)[1]:.1f}" r="{3.5 if i == len(vals) - 1 else 2}" '
                       f'class="s1{" ring" if i == len(vals) - 1 else ""}"><title>{md(ws[i]["from"])}〜{md(ws[i]["to"])} {v}℃</title></circle>'
                       for i, v in enumerate(vals) if v is not None)
        last = vals[-1]
        diff = ws[-1].get("diff")
        dtxt = f'<span class="{cls_diff(diff)}">{fmt(diff, sign=True)}</span>' if diff is not None else ""
        cells.append(f'<div class="mini"><div class="mt">{escape(p["sanchi"])} <small>{escape(p["point"])}</small></div>'
                     f'<div class="mv">{fmt(last)}℃ {dtxt}</div>'
                     f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{escape(p["sanchi"])}の4週の推移">'
                     f'<path d="{" ".join(d)}" class="cur-line"/>{dots}</svg></div>')
    w0 = (rec["points"][0]["weekly"].get("weeks") or [{}])
    rng = f'{md(w0[-1].get("from"))}〜{md(w0[0].get("to"))}' if len(w0) == 4 else ""
    return (f'<div class="viz-root"><div class="minigrid">{"".join(cells)}</div>'
            f'<div class="src" style="margin:4px 0 8px">左から3週前→直近（{rng}）。大きい数字は直近の週平均、色付きは前週との差。'
            f'縦の目盛りは全産地で同じ（1℃あたりの長さが共通）なので、線の傾きで変化の大きさを比べられる。</div></div>')


def weekly_section(rec, regions):
    if not rec:
        return ""
    w0 = rec["points"][0]["weekly"]
    weeks0 = w0.get("weeks")
    if not weeks0:  # 4週分の記録がない古い形式
        weeks0 = [{"from": w0["recent_from"], "to": w0["recent_to"]}, {"from": w0["prev_from"], "to": w0["prev_to"]}]
    names = ["直近", "1週前", "2週前", "3週前"]
    head = "".join(f'<th>{names[i]}<br><small>{md(w["from"])}〜<br>{md(w["to"])}</small></th>' for i, w in enumerate(weeks0))
    out = ['<section><h2>日平均気温 週比較（4週）</h2>', four_week_chart(rec, regions),
           '<details><summary>表で見る</summary><table>', f'<tr><th class="l">産地</th>{head}</tr>']
    for reg, items in _grouped(rec["points"], regions):
        out.append(f'<tr class="reg"><td colspan="{len(weeks0) + 1}">{escape(reg)}</td></tr>')
        for p in items:
            pw = p["weekly"]
            ws = pw.get("weeks") or [  # 古い形式の記録（直近と前週のみ）
                {"avg": pw.get("recent_avg"), "ref": (pw.get("ref") or {}).get("recent_avg"),
                 "diff": pw.get("diff"), "diff_ref": (pw.get("ref") or {}).get("diff")},
                {"avg": pw.get("prev_avg"), "ref": (pw.get("ref") or {}).get("prev_avg"), "diff": None}]
            cells = []
            for w in ws:
                d = w.get("diff")
                sub = (f'<br><small class="{cls_diff(d)}">{fmt(d, sign=True)}{refmark(d, w.get("diff_ref"))}</small>'
                       if d is not None else "<br><small>&nbsp;</small>")
                cells.append(f'<td>{fmt(w["avg"])}{refmark(w["avg"], w.get("ref"))}{sub}</td>')
            out.append(f'<tr><td class="l pt">{escape(p["sanchi"])}<small>{escape(p["point"])}</small></td>{"".join(cells)}</tr>')
    out.append(f'</table></details><div class="src">日平均気温＝（最高＋最低）÷2 の7日平均、単位℃。表の下段は前の週との差。'
               f'1日でも欠測があれば「{DASH}」。<br>＊＝参考値（気象庁の「資料不足値」を含む）。'
               f'<br>出所：{weather.SRC_ETRN}／取得 {short_time(rec["fetched_at"])}</div></section>')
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


def chg(diff, pct, fx=False, pd=2):
    if diff is None:
        return f"<td>{DASH}</td>"
    d = f"{diff:+,.2f}" if fx else (f"{diff:+,.0f}" if abs(diff - round(diff)) < 0.05 else f"{diff:+,.1f}")
    return f'<td class="{cls_diff(diff)}">{d}<br><small>{pct:+.{pd}f}%</small></td>'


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


def ym_ja(ym):
    return f"{int(ym[:4])}年{int(ym[5:7])}月" if ym else DASH


def pct_cell(v, small=None):
    if v is None:
        return f"<td>{DASH}</td>"
    sm = f"<br><small>{small}</small>" if small else ""
    return f'<td class="{cls_diff(v)}">{v:+.1f}%{sm}</td>'


def two_pct(a, b):
    """上段・下段に2つの変化率を並べるセル"""
    def one(v):
        return DASH if v is None else f'<span class="{cls_diff(v)}">{v:+.1f}%</span>'
    return f"<td>{one(a)}<br>{one(b)}</td>"


def econ_section(e):
    if not e:
        return ""
    out = []
    ch, lp, nat_s = e.get("chiba"), e.get("lpgas"), e.get("national_same_month")
    # エネルギー価格
    out.append('<section><h2>エネルギー価格（千葉・毎月1日）</h2><table>'
               '<tr><th class="l">品目</th><th>千葉</th><th>前月比<br>前年比</th><th>全国</th></tr>')
    pr = {p["name"]: p for p in (ch or {}).get("prices", [])}
    el = pr.get("電気代")
    if el:
        nat_e = ((nat_s or {}).get("values") or {}).get("電気代", {})
        natcell = (f'<td><small>物価指数<br>前年比</small><br>{DASH if nat_e.get("yoy") is None else f"{nat_e['yoy']:+.1f}%"}</td>'
                   if nat_e else f"<td>{DASH}</td>")
        out.append(f'<tr><td class="l pt">電気<small>千葉市 {escape(el["unit"].replace("1か月･", "月"))}<br>{ym_ja(ch["month"])}</small></td>'
                   f'<td>{price(el["price"])}円</td>{two_pct(el["mom"], el["yoy"])}{natcell}</tr>')
    if lp:
        d = lp.get("diff_national")
        natcell = (f'<td>{price(lp["national"])}円<br><small class="{cls_diff(d)}">差{d:+,}円</small></td>'
                   if d is not None else f"<td>{DASH}</td>")
        out.append(f'<tr><td class="l pt">LPガス<small>千葉県 月10㎥<br>{ym_ja(lp["month"])}</small></td>'
                   f'<td>{price(lp["chiba"])}円</td>{two_pct(lp["mom"], lp["yoy"])}{natcell}</tr>')
    fuel = (e.get("fuel") or {}).get("items") or [{"name": "軽油"}, {"name": "A重油"}]
    for f in fuel:
        idx = f"<small>卸値指数</small><br>{f['index']:.1f}" if f.get("index") is not None else DASH
        out.append(f'<tr><td class="l pt">{escape(f["name"])}<small>全国 卸値の指数※<br>{ym_ja(f.get("month"))}</small></td>'
                   f'<td>{DASH}</td>{two_pct(f.get("mom"), f.get("yoy"))}<td>{idx}</td></tr>')
    for n in ("ガソリン", "灯油"):
        p = pr.get(n)
        if p:
            out.append(f'<tr><td class="l pt">{n}（参考）<small>千葉市 {escape(p["unit"])}<br>{ym_ja(ch["month"])}</small></td>'
                       f'<td>{price(p["price"])}円</td>{two_pct(p["mom"], p["yoy"])}<td>{DASH}</td></tr>')
    srcs = [x["src"] for x in (ch, lp, e.get("fuel")) if x]
    out.append('</table><div class="src">電気・ガソリン・灯油は千葉市の小売価格（全国平均の価格は公表されていないため、'
               '電気は消費者物価指数「電気代」の全国の前年同月比を表示）。LPガスは偶数月調査のため前月比は2か月前との比較。'
               '<br>※軽油・A重油：日本銀行の企業物価指数（全国・2020年＝100）の変化率。千葉の価格は、公表元の資源エネルギー庁のサイトが海外からの接続を拒否するため取得できない。'
               f'<br>出所：{escape("／".join(srcs)) or DASH}／取得 {short_time(e["fetched_at"])}</div></section>')

    # 消費者物価指数
    nat = e.get("national")
    if ch or nat:
        cm = ch["month"] if ch else None
        out.append('<section><h2>消費者物価指数</h2><table>'
                   f'<tr><th class="l">区分</th><th>千葉市<br><small>{ym_ja(cm)}</small></th>'
                   f'<th>全国<br><small>{ym_ja(cm)}</small></th><th>全国 最新<br><small>{ym_ja(nat["month"]) if nat else DASH}</small></th></tr>')
        for k in econ.CPI_ITEMS:
            c = ((ch or {}).get("index") or {}).get(k, {})
            a = ((nat_s or {}).get("values") or {}).get(k, {})
            b = ((nat or {}).get("values") or {}).get(k, {})
            out.append(f'<tr><td class="l pt">{k}</td>{two_pct(c.get("yoy"), c.get("mom"))}'
                       f'{two_pct(a.get("yoy"), a.get("mom"))}{two_pct(b.get("yoy"), b.get("mom"))}</tr>')
        out.append('</table><div class="src">上段＝前年同月比、下段＝前月比。千葉市は県の公表値。全国は2025年基準の指数から計算（公表値と0.1ポイント程度ずれることがある）。'
                   f'<br>出所：{escape((ch or {}).get("src", ""))}／{escape((nat or {}).get("src", ""))}'
                   f'／取得 {short_time(e["fetched_at"])}</div></section>')

    # 農業生産資材
    mt = e.get("materials")
    if mt:
        out.append(f'<section><h2>農業生産資材価格指数（{ym_ja(mt["month"])}・{escape(mt["status"])}）</h2><table>'
                   '<tr><th class="l">区分</th><th>指数</th><th>前月比</th><th>前年<br>同月比</th></tr>')
        for it in mt["items"]:
            out.append(f'<tr><td class="l pt">{escape(it["name"])}</td><td>{fmt(it["index"])}</td>'
                       f'{pct_cell(it["mom"])}{pct_cell(it["yoy"])}</tr>')
        out.append(f'</table><div class="src">全国・2020年＝100。概数は後日確定値に改訂される。'
                   f'<br>出所：{escape(mt["src"])}／取得 {short_time(e["fetched_at"])}</div></section>')
    return "".join(out)


def weekly_items_section(w):
    if not w:
        return ""
    out = []
    c = w.get("crop")
    if c:
        out.append(f'<section><h2>産地の作況（{escape(c["month"] or "")}の見通し）</h2><table>'
                   '<tr><th class="l">品目</th><th class="l">主産地（入荷シェア）</th><th>価格<br><small>平年比</small></th></tr>')
        for it in c["items"]:
            pv = it.get("price") or DASH
            cl = "up" if "上回" in pv else ("down" if "下回" in pv else "")
            short = (pv.replace("やや平年を上回って推移", "やや高い").replace("平年を上回って推移", "高い")
                     .replace("やや平年を下回って推移", "やや安い").replace("平年を下回って推移", "安い")
                     .replace("平年並みで推移", "平年並み"))
            areas = escape((it.get("areas") or DASH).replace("・", " "))
            out.append(f'<tr><td class="l pt">{escape(it["name"])}</td><td class="l" style="white-space:normal"><small>{areas}</small></td>'
                       f'<td class="{cl}">{escape(short)}</td></tr>')
        out.append('</table><details><summary>生育・入荷の見通し（本文）</summary><table>')
        for it in c["items"]:
            out.append(f'<tr><td class="l pt">{escape(it["name"])}</td><td class="l" style="white-space:normal"><small>'
                       f'{escape(it.get("outlook") or DASH)}</small></td></tr>')
        out.append(f'</table></details><div class="src">東京都中央卸売市場向けの主産地等への聞き取り（月1回、月末ごろ発表）。'
                   f'ミニトマトは対象外のため「{DASH}」。じゃがいも＝ばれいしょ、長ネギ＝ねぎ。<br>'
                   f'出所：{escape(c["src"])}（{md(c["published"])}発表）／取得 {short_time(w["fetched_at"])}</div></section>')
    r, t = w.get("rice"), w.get("ttf")
    out.append('<section><h2>米・天然ガス（毎週）</h2><table>'
               '<tr><th class="l">項目</th><th>価格</th><th>前週比</th><th>前年比</th></tr>')
    if r and r.get("price") is not None:
        out.append(f'<tr><td class="l pt">米（スーパー）<small>5kg平均・{escape(r["week_label"])}の週</small></td>'
                   f'<td>{price(r["price"])}円</td>{chg(r["wow"], r["wow_pct"], pd=1)}{chg(r["yoy"], r["yoy_pct"], pd=1)}</tr>')
    else:
        out.append(f'<tr><td class="l pt">米（スーパー）</td><td>{DASH}</td><td>{DASH}</td><td>{DASH}</td></tr>')
    if t and t.get("close") is not None:
        out.append(f'<tr><td class="l pt">欧州天然ガス TTF<small>{escape(t["unit"])}・{md(t["date"])}終値</small></td>'
                   f'<td>{t["close"]:.2f}</td>{chg(t["diff"], t["pct"], True, pd=1)}<td>{DASH}</td></tr>')
    else:
        out.append(f'<tr><td class="l pt">欧州天然ガス TTF</td><td>{DASH}</td><td>{DASH}</td><td>{DASH}</td></tr>')
    srcs = [x["src"] + (f'（{md(x["published"])}公表）' if x.get("published") else "") for x in (r, t) if x]
    usda_html = usda_section(w.get("usda"), w["fetched_at"])
    out.append(f'</table><div class="src">米は全国約1,000店舗のPOSデータ（税込）。TTFは期近の先物。'
               f'<br>出所：{escape("／".join(srcs)) or DASH}／取得 {short_time(w["fetched_at"])}</div></section>')
    out.append(usda_html)
    return "".join(out)


def usda_section(u, fetched_at):
    if not u:
        return ""
    out = [f'<section><h2>米国の作物生育状況（{md(u["released"])}発表）</h2><table>'
           '<tr><th class="l">作物</th><th>今週</th><th>前週</th><th>前年</th><th>5年<br>平均</th></tr>']
    for it in u["items"]:
        def pc(v):
            return DASH if v is None else f"{v}%"
        d = (it["value"] - it["prev_week"]) if it["value"] is not None and it["prev_week"] is not None else None
        out.append(f'<tr><td class="l pt">{escape(it["crop_ja"])}<small>{escape(it["label"])}</small></td>'
                   f'<td class="{cls_diff(d) if it["type"] == "condition" else ""}">{pc(it["value"])}</td>'
                   f'<td>{pc(it["prev_week"])}</td><td>{pc(it["prev_year"])}</td><td>{pc(it.get("avg5"))}</td></tr>')
    note = "今シーズン最後の週報。次の週報は4月上旬から（12〜3月は休刊）。<br>" if u.get("season_end") else ""
    out.append(f'</table><div class="src">{note}全米の主要州の合計。作柄 良以上＝Good＋Excellentの割合、進捗＝作業が済んだ面積の割合。'
               f'<br>出所：{escape(u["src"])}／取得 {short_time(fetched_at)}</div></section>')
    return "".join(out)


def ota_cmp(r):
    """前日比（上段）と先週比（下段）。前日と同じ値なら「同値◯日」、先週と同じなら「±0」"""
    def one(v, is_dod):
        if v is None:
            return DASH
        if v == 0:
            if is_dod:
                n = r.get("same_days") or 0
                if n < 2:
                    return "±0"
                return f'<small>同値{n}日{"〜" if r.get("same_since_start") else ""}</small>'
            return "±0"
        return f'<span class="{cls_diff(v)}">{v:+.1f}%</span>'
    return f"<td>{one(r['dod'], True)}<br>{one(r['wow'], False)}</td>"


def ota_section(v):
    if not v:
        return ""
    out = [f'<section><h2>大田市場 市況（{md(v["date"])}）</h2>',
           f'<div class="src" style="margin:0 0 6px">本日の市況：{escape(v.get("trend_overall") or DASH)}'
           f'　総入荷量：{fmt(v.get("total_tons"))}トン　★＝重点品目</div><table>'
           '<tr><th class="l">品目・産地</th><th>値段<br><small>円</small></th><th>前日比<br>先週比</th><th>前年<br>同期比</th></tr>']
    for g in v["groups"]:
        out.append(f'<tr class="reg"><td colspan="4">{escape(g)}</td></tr>')
        for it in [x for x in v["items"] if x["group"] == g]:
            star = "★" if it["focus"] else ""
            if not it["rows"]:
                why = "相場表に掲載なし" if it["src_name"] is None else "本日の相場表になし"
                out.append(f'<tr><td class="l pt">{star}{escape(it["label"])}<small>{why}</small></td>'
                           f'<td>{DASH}</td><td>{DASH}</td><td>{DASH}</td></tr>')
                continue
            for i, r in enumerate(it["rows"]):
                name = f'{star}{escape(it["label"])}' if i == 0 else ""
                sub = unicodedata.normalize("NFKC", f'{r["area"]} {r["unit"]} {r["grade"]}')
                mark = "<small>（中値）</small>" if r["kind"] == "中値" else ""
                tl = r.get("trend_label")
                if tl:
                    tc = "up" if tl.startswith("強") else ("down" if tl.startswith("弱") else "")
                    mark += f'<br><small class="{tc}">{escape(r["trend"])}{tl}</small>'
                out.append(f'<tr><td class="l pt">{name}<small>{escape(sub)}</small></td>'
                           f'<td>{price(r["price"])}{mark}</td>'
                           f'{ota_cmp(r)}{two_pct(r["yoy"], None) if r["yoy"] is not None else f"<td>{DASH}</td>"}</tr>')
    cmp = (f'前日比は{md(v["prev_date"])}、先週比は{md(v["week_date"])}、前年同期比は前年の同じ曜日の相場表との比較'
           f'（同じ産地・規格。履歴がない間は「{DASH}」）。')
    out.append(f'</table><div class="src">市況記号（東京青果の相場表どおり）：○強い　○＃強保合い　＃保合い　△＃弱保合い　△弱い。'
               f'「同値◯日」は同じ値段が続いている開市日数（「〜」は記録開始の12/3から変わっていない）。高値は税抜き100〜200円刻みのため動きにくい。<br>'
               f'値段は高値（相場表で中値が空欄の品目が多いため）。中値があるものは中値を「（中値）」と表示。{cmp}<br>'
               f'出所：{escape(v["src"])}（本人の業務確認用。転載禁止の表示あり）／取得 {short_time(v["fetched_at"])}</div></section>')
    return "".join(out)


def _prob_cell(pr, wet=False):
    """確率の最も大きい階級を表示（同率なら両方）"""
    if not pr:
        return f"<td>{DASH}</td>"
    names = ({"below": "少", "normal": "並", "above": "多"} if wet else {"below": "低", "normal": "並", "above": "高"})
    top = max(pr.values())
    keys = [k for k in ("below", "normal", "above") if pr[k] == top]
    lab = "〜".join(names[k] for k in keys)
    cls = "up" if keys == ["above"] or keys == ["normal", "above"] else ("down" if keys == ["below"] or keys == ["below", "normal"] else "")
    if wet:  # 雨は多い＝青、少ない＝赤
        cls = {"up": "down", "down": "up"}.get(cls, cls)
    return (f'<td class="{cls}">{lab}<small>{top}%</small><br>'
            f'<small class="pbar">{pr["below"]}/{pr["normal"]}/{pr["above"]}</small></td>')


def longrange_section(lr):
    if not lr:
        return ""
    nat = lr.get("national") or {}

    def hdr(kind):
        n = nat.get(kind) or {}
        t = (n.get("terms") or [{}])[0].get("name") or ""
        t = unicodedata.normalize("NFKC", t).replace("向こう", "")
        t = escape(t)
        t = re.sub(r"\((\d+)月から(\d+)月\)", r"<br>\1〜\2月", t)
        rep = n.get("report")
        return f'{t}<br><small>{md(rep) if rep else DASH}発表</small>'
    out = ['<section><h2>長期予報（気象庁）</h2>']
    en = lr.get("enso")
    if en:
        out.append(f'<div class="enso"><b>エルニーニョ監視速報 {escape(en["no"])}</b>（{escape(en["published"])}）<br>'
                   f'{escape(en["text"])}</div>')
    for el, wet in (("気温", False), ("降水量", True)):
        out.append(f'<div class="cgroup">{el}（平年と比べて）</div><table>'
                   f'<tr><th class="l">地方<br><small>産地</small></th>'
                   + "".join(f"<th>{hdr(k)}</th>" for k, _ in longrange.KINDS) + "</tr>")
        for reg, code, sanchi in longrange.REGIONS:
            r = (lr.get("regions") or {}).get(reg, {})
            cells = "".join(_prob_cell(((r.get(k) or {}).get("terms") or [{}])[0].get("probs", {}).get(el), wet)
                            for k, _ in longrange.KINDS)
            out.append(f'<tr><td class="l pt">{escape(reg)}<small>{escape(sanchi)}</small></td>{cells}</tr>')
        out.append("</table>")
    heads = []
    for k, label in longrange.KINDS:
        h = (nat.get(k) or {}).get("headline")
        if h:
            heads.append(f"<li><b>{label}</b>：{escape(h)}</li>")
    if heads:
        out.append('<details><summary>全国の見通し（要点）</summary><ul class="lrlist">' + "".join(heads) + "</ul></details>")
    out.append(f'<div class="src">各セルは最も確率の高い階級と、その確率。下段は 低い(少ない)/平年並/高い(多い) の確率％。'
               f'気温は高い＝赤、降水量は多い＝青。暖候期予報は2月、寒候期予報は9月に発表。'
               f'<br>出所：{escape(lr["src"])}／{escape((en or {}).get("src", ""))}／取得 {short_time(lr["fetched_at"])}</div></section>')
    return "".join(out)


def build():
    cfg = weather.load_points()
    rec, mrec = weather.latest()
    srec, wrec = stocks.latest()
    erec = econ.latest()
    wkrec = weekly.latest()
    mv = market.view()
    lr = longrange.latest()
    now = now_jst()
    errs = ((rec or {}).get("errors") or []) + ((srec or {}).get("errors") or [])
    if erec and erec.get("run_date") == (rec or {}).get("date"):
        errs += erec.get("errors") or []
    err_html = ""
    if errs:
        items = "".join(f"<li>{escape(e)}</li>" for e in errs)
        err_html = f'<section><details><summary class="err">取得エラー {len(errs)}件</summary><ul class="err">{items}</ul></details></section>'
    body = ((alerts.section(rec["points"]) if rec else "") + weather_section(rec, cfg["regions"])
            + (rainmap.section(rec["points"]) if rec else "") + ota_section(mv) + charts.market_section()
            + weekly_section(rec, cfg["regions"]) + charts.section() + longrange_section(lr)
            + market_section(srec) + weekly_stock_section(wrec) + weekly_items_section(wkrec)
            + monthly_section(mrec, cfg["regions"]) + econ_section(erec) + err_html)
    date = rec["date"] if rec else now.date().isoformat()
    html = f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive">
<title>日次ブリーフ</title>{rainmap.LEAFLET_CSS}<style>{CSS}{charts.CSS}{rainmap.CSS}{alerts.CSS}</style></head><body>
<header><h1>日次ブリーフ</h1><div class="date">{date}　（画面作成 {short_time(now.isoformat())}）</div></header>
{body}
<script>{charts.JS}</script>
<script>{alerts.JS}</script>
{rainmap.LEAFLET_JS}<script>{rainmap.JS}</script>
</body></html>"""
    out = ROOT / "docs" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
