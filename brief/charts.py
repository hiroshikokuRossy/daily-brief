"""天気のグラフ：日平均気温の週ごとの推移、月ごとの天候（平均気温・降水量・日照時間）の推移。

データ
  週  : data/history/weather_obs.json（気象庁 日別値）から計算。直近12週。日平均＝（最高＋最低）÷2 の週平均、
        降水量・日照時間は週合計。7日そろった週だけ
  月  : 気象庁「過去の気象データ」月別値（monthly_s1 / monthly_a1）。平均気温＝（日最高の平均＋日最低の平均）÷2
        data/history/weather_monthly_series.json に保存
描画
  SVG を Python で作り、地点の切り替えとタップ時の値表示だけ小さな JavaScript で行う（外部ライブラリなし）
"""
import json
import time
import datetime as dt
from html import escape

from .common import fetch, now_jst, load_json, save_json, DASH
from .weather import load_points, _TableParser, _header_labels, _col, _num, SRC_ETRN

MONTHLY_URL = ("https://www.data.jma.go.jp/stats/etrn/view/monthly_{kind}1.php"
               "?prec_no={prec}&block_no={block}&year={y}&month=&day=&view=")
WEEKS = 12


# ---------------------------------------------------------------- 月別値の取得
def fetch_year_monthly(etrn, year):
    url = MONTHLY_URL.format(kind=etrn["kind"], prec=etrn["prec"], block=etrn["block"], y=year)
    p = _TableParser()
    p.feed(fetch(url).decode("utf-8", errors="replace"))
    labels = _header_labels(p.rows)
    ix = {"hi": _col(labels, "気温", "日最高"), "lo": _col(labels, "気温", "日最低"),
          "precip": _col(labels, "降水量", "合計"), "sun": _col(labels, "日照時間")}
    out = {}
    for row in p.rows:
        if not row or row[0]["tag"] != "td":
            continue
        try:
            m = int(row[0]["text"].strip())
        except ValueError:
            continue
        cells = [c["text"] for c in row]
        rec, ref = {}, []
        for k, i in ix.items():
            v, r = _num(cells[i], k == "precip") if i is not None and i < len(cells) else (None, False)
            rec[k] = v
            if r and v is not None:
                ref.append(k)
        temp = round((rec["hi"] + rec["lo"]) / 2, 1) if rec["hi"] is not None and rec["lo"] is not None else None
        out[f"{year}-{m:02d}"] = {"temp": temp, "precip": rec["precip"], "sun": rec["sun"],
                                  "ref": sorted({"temp" if k in ("hi", "lo") else k for k in ref})}
    return out, url


def update_monthly_series(force=False):
    """直近24か月（前年同月との比較用）の月別値をそろえる。確定した月は取り直さない"""
    now = now_jst()
    today = now.date()
    cache = load_json("weather_monthly_series.json", {})
    errors = []
    first = today.replace(day=1)
    months = []
    y, m = first.year, first.month
    for _ in range(24):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        months.append(f"{y}-{m:02d}")
    for pt in load_points()["points"]:
        st = cache.setdefault(pt["point"], {})
        # 前月は速報のため毎回、それ以前は未取得または資料不足の月だけ取得
        need_years = sorted({int(k[:4]) for k in months
                             if force or k == months[0] or k not in st or st[k].get("ref")})
        for yr in need_years:
            try:
                data, url = fetch_year_monthly(pt["etrn"], yr)
                for k, v in data.items():
                    if k in months:
                        st[k] = {**v, "src": SRC_ETRN, "url": url, "fetched_at": now.isoformat()}
            except Exception as e:  # noqa: BLE001
                errors.append(f"{pt['point']} {yr}年 月別値: {e}")
            time.sleep(1)
    save_json("weather_monthly_series.json", cache)
    return errors


# ---------------------------------------------------------------- 系列づくり
def weekly_series(obs_point, today):
    """直近12週（昨日までの7日ごと）と前年同期（364日前）の週平均気温・週合計降水量・週合計日照時間"""
    def week(end, field):
        vals = []
        for i in range(7):
            r = obs_point.get((end - dt.timedelta(days=i)).isoformat())
            if field == "temp":
                if not r or r.get("max") is None or r.get("min") is None:
                    return None
                vals.append((r["max"] + r["min"]) / 2)
            else:
                if not r or r.get(field) is None:
                    return None
                vals.append(r[field])
        return round(sum(vals) / 7, 1) if field == "temp" else round(sum(vals), 1)
    ends = [today - dt.timedelta(days=1 + 7 * k) for k in range(WEEKS)][::-1]
    out = {"labels": [f"{(e - dt.timedelta(days=6)).month}/{(e - dt.timedelta(days=6)).day}〜" for e in ends],
           "ends": [e.isoformat() for e in ends]}
    for f in ("temp", "precip", "sun"):
        out[f] = {"cur": [week(e, f) for e in ends], "prev": [week(e - dt.timedelta(days=364), f) for e in ends]}
    return out


def monthly_series(st, today):
    first = today.replace(day=1)
    keys = []
    y, m = first.year, first.month
    for _ in range(12):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        keys.append(f"{y}-{m:02d}")
    keys = keys[::-1]
    prev_keys = [f"{int(k[:4]) - 1}{k[4:]}" for k in keys]
    out = {"labels": [f"{int(k[5:])}月" for k in keys], "keys": keys}
    for f in ("temp", "precip", "sun"):
        out[f] = {"cur": [(st.get(k) or {}).get(f) for k in keys],
                  "prev": [(st.get(k) or {}).get(f) for k in prev_keys],
                  "ref": [f in ((st.get(k) or {}).get("ref") or []) for k in keys]}
    return out


# ---------------------------------------------------------------- SVG
W, H, L, R, T, B = 340, 170, 42, 8, 22, 26


def _scale(vals, zero=False):
    v = [x for x in vals if x is not None]
    if not v:
        return 0, 1
    lo, hi = (0 if zero else min(v)), max(v)
    span = max(abs(hi), abs(lo), 1)
    if hi - lo < span * 0.1:  # 値が1つ・ほぼ同じときは上下に余白をとる
        mid = (hi + lo) / 2
        lo, hi = (0 if zero else mid - span * 0.1), mid + span * 0.1
    pad = (hi - lo) * 0.1
    lo = lo if zero else lo - pad
    hi = hi + pad
    # 見やすい目盛り
    step = _nice((hi - lo) / 4)
    lo = (lo // step) * step
    hi = -(-hi // step) * step
    return lo, hi


def _nice(x):
    import math
    e = 10 ** math.floor(math.log10(x)) if x > 0 else 1
    for f in (1, 2, 2.5, 5, 10):
        if x <= f * e:
            return f * e
    return 10 * e


def _axes(lo, hi, labels, every, unit):
    step = _nice((hi - lo) / 4)
    g = []
    v = lo
    while v <= hi + 1e-9:
        y = T + (H - T - B) * (1 - (v - lo) / (hi - lo))
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{L - 4}" y="{y + 3:.1f}" class="tick" text-anchor="end">{v:,.10g}</text>')
        v += step
    n = len(labels)
    for i, lab in enumerate(labels):
        if i % every == 0 or i == n - 1:
            x = L + (W - L - R) * (i + 0.5) / n
            g.append(f'<text x="{x:.1f}" y="{H - 8}" class="tick" text-anchor="middle">{escape(lab)}</text>')
    g.append(f'<text x="4" y="10" class="tick">（{escape(unit)}）</text>')
    return "".join(g)


def line_svg(labels, cur, prev, unit, every=3, zero=False):
    lo, hi = _scale(cur + prev, zero=zero)
    n = len(labels)

    def xy(i, v):
        return L + (W - L - R) * (i + 0.5) / n, T + (H - T - B) * (1 - (v - lo) / (hi - lo))

    def path(vals):
        d, pen = [], False
        for i, v in enumerate(vals):
            if v is None:
                pen = False
                continue
            x, y = xy(i, v)
            d.append(f"{'L' if pen else 'M'}{x:.1f},{y:.1f}")
            pen = True
        return " ".join(d)
    last = max((i for i, v in enumerate(cur) if v is not None), default=None)
    dot = ""
    if last is not None:
        x, y = xy(last, cur[last])
        dot = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="s1 ring"/>'
    return (f'<svg viewBox="0 0 {W} {H}" role="img">{_axes(lo, hi, labels, every, unit)}'
            f'<path d="{path(prev)}" class="prev-line"/><path d="{path(cur)}" class="cur-line"/>{dot}'
            f'<line class="xhair" y1="{T}" y2="{H - B}" x1="-10" x2="-10"/></svg>')


def bar_svg(labels, cur, prev, unit, every=3):
    lo, hi = _scale(cur + prev, zero=True)
    n = len(labels)
    slot = (W - L - R) / n
    bw = max(2.0, (slot - 4) / 2 - 1)
    g = []
    base = T + (H - T - B)
    for i in range(n):
        x0 = L + slot * i + (slot - (2 * bw + 2)) / 2
        for j, (vals, cls) in enumerate(((prev, "prev-bar"), (cur, "cur-bar"))):
            v = vals[i]
            if v is None:
                continue
            y = T + (H - T - B) * (1 - (v - lo) / (hi - lo))
            h = max(0.0, base - y)
            x = x0 + j * (bw + 2)
            r = min(2.0, bw / 2, h)
            # 上端だけ丸めた棒
            g.append(f'<path class="{cls}" d="M{x:.1f},{base:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} '
                     f'H{x + bw - r:.1f} Q{x + bw:.1f},{y:.1f} {x + bw:.1f},{y + r:.1f} V{base:.1f} Z"/>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img">{_axes(lo, hi, labels, every, unit)}{"".join(g)}'
            f'<line class="xhair" y1="{T}" y2="{H - B}" x1="-10" x2="-10"/></svg>')


def _chart(title, svg, data, fmt_unit, legend_cur, legend_prev, bars=False):
    payload = escape(json.dumps({"labels": data["labels"], "cur": data["cur"], "prev": data["prev"],
                                 "unit": fmt_unit, "n": len(data["labels"]), "L": L, "R": R, "W": W}, ensure_ascii=False))
    return (f'<div class="chart"><div class="ctitle">{escape(title)}</div>'
            f'<div class="legend{" bars" if bars else ""}"><span class="key cur"></span>{escape(legend_cur)}'
            + (f'<span class="key prev"></span>{escape(legend_prev)}' if legend_prev else "") + '</div>'
            f'<div class="plot" data-series="{payload}">{svg}</div>'
            f'<div class="readout">グラフをタップすると値を表示</div></div>')


def _table(rows_labels, series, headers):
    out = ['<table class="ctable"><tr>' + "".join(f"<th>{escape(h)}</th>" for h in headers) + "</tr>"]
    for i, lab in enumerate(rows_labels):
        cells = "".join(f"<td>{DASH if s[i] is None else f'{s[i]:g}'}</td>" for s in series)
        out.append(f'<tr><td class="l">{escape(lab)}</td>{cells}</tr>')
    return "".join(out) + "</table>"


def section(today=None):
    today = today or now_jst().date()
    cfg = load_points()
    obs = load_json("weather_obs.json", {})
    mser = load_json("weather_monthly_series.json", {})
    opts, panels = [], []
    for idx, pt in enumerate(cfg["points"]):
        name = f'{pt["sanchi"]}（{pt["point"]}）'
        opts.append(f'<option value="{idx}">{escape(pt["region"])}・{escape(name)}</option>')
        w = weekly_series(obs.get(pt["point"], {}), today)
        ms = monthly_series(mser.get(pt["point"], {}), today)
        charts = [
            '<div class="cgroup">週ごと（直近12週）</div>',
            _chart("日平均気温（週平均）", line_svg(w["labels"], w["temp"]["cur"], w["temp"]["prev"], "℃", 4),
                   {"labels": w["labels"], **w["temp"]}, "℃", "直近12週", "前年同期"),
            _chart("降水量（週合計）", line_svg(w["labels"], w["precip"]["cur"], w["precip"]["prev"], "mm", 4, zero=True),
                   {"labels": w["labels"], **w["precip"]}, "mm", "直近12週", "前年同期"),
            _chart("日照時間（週合計）", line_svg(w["labels"], w["sun"]["cur"], w["sun"]["prev"], "時間", 4, zero=True),
                   {"labels": w["labels"], **w["sun"]}, "時間", "直近12週", "前年同期"),
            '<div class="cgroup">月ごと（直近12か月）</div>',
            _chart("月平均気温", line_svg(ms["labels"], ms["temp"]["cur"], ms["temp"]["prev"], "℃", 3),
                   {"labels": ms["labels"], **ms["temp"]}, "℃", "直近12か月", "前年同月"),
            _chart("月降水量", line_svg(ms["labels"], ms["precip"]["cur"], ms["precip"]["prev"], "mm", 3, zero=True),
                   {"labels": ms["labels"], **ms["precip"]}, "mm", "直近12か月", "前年同月"),
            _chart("月日照時間", line_svg(ms["labels"], ms["sun"]["cur"], ms["sun"]["prev"], "時間", 3, zero=True),
                   {"labels": ms["labels"], **ms["sun"]}, "時間", "直近12か月", "前年同月"),
        ]
        tables = ('<details><summary>表で見る</summary>'
                  + _table(w["labels"], [w["temp"]["cur"], w["temp"]["prev"], w["precip"]["cur"], w["precip"]["prev"],
                                         w["sun"]["cur"], w["sun"]["prev"]],
                           ["週", "気温", "前年", "降水", "前年", "日照", "前年"])
                  + _table(ms["labels"], [ms["temp"]["cur"], ms["temp"]["prev"], ms["precip"]["cur"],
                                          ms["precip"]["prev"], ms["sun"]["cur"], ms["sun"]["prev"]],
                           ["月", "気温", "前年", "降水", "前年", "日照", "前年"])
                  + "</details>")
        panels.append(f'<div class="cpanel" data-idx="{idx}"{"" if idx == 0 else " hidden"}>'
                      f'{"".join(charts)}{tables}</div>')
    return (f'<section class="viz-root"><h2>天候の推移（グラフ）</h2>'
            f'<label class="csel">地点 <select id="cpoint">{"".join(opts)}</select></label>'
            f'{"".join(panels)}'
            f'<div class="src">週の気温は日平均（（最高＋最低）÷2）の7日平均、降水量・日照時間は7日合計。欠測日を含む週と月は線が途切れる。'
            f'月の平均気温は（日最高の平均＋日最低の平均）÷2。<br>出所：{SRC_ETRN}（日別値・月別値）</div></section>')


CSS = """
.viz-root{--s1:#257de0;--prev:#9c9c9c;--grid:#e6e6e6;--tick:#666666}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz-root{--s1:#338ced;--prev:#6f6f6f;--grid:#2f3532;--tick:#9c9c9c}}
:root[data-theme="dark"] .viz-root{--s1:#338ced;--prev:#6f6f6f;--grid:#2f3532;--tick:#9c9c9c}
.csel{display:block;font-size:13px;color:var(--sub);margin-bottom:6px}
.csel select{font-size:15px;padding:4px 6px;max-width:100%;background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:6px}
.chart{margin:10px 0 14px}
.cgroup{margin-top:12px;padding:4px 6px;background:var(--head);font-size:12px;font-weight:700;color:var(--sub);border-radius:4px}
.ctitle{font-weight:700;font-size:14px}
.legend{font-size:12px;color:var(--sub);display:flex;align-items:center;gap:4px;margin:2px 0}
.legend .key{display:inline-block;width:16px;height:0;border-top:2px solid var(--s1);margin-left:8px}
.legend .key:first-child{margin-left:0}
.legend .key.prev{border-top:2px dashed var(--prev)}
.legend.bars .key{width:10px;height:10px;border:0;border-radius:2px;background:var(--s1)}
.legend.bars .key.prev{background:var(--prev)}
.plot svg{width:100%;height:auto;display:block;touch-action:pan-y}
.grid{stroke:var(--grid);stroke-width:1}
.tick{fill:var(--tick);font-size:10px}
.cur-line{fill:none;stroke:var(--s1);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.prev-line{fill:none;stroke:var(--prev);stroke-width:2;stroke-dasharray:4 3;stroke-linejoin:round}
.s1{fill:var(--s1)}.ring{stroke:var(--card);stroke-width:2}
.cur-bar{fill:var(--s1)}.prev-bar{fill:var(--prev)}
.xhair{stroke:var(--tick);stroke-width:1;stroke-dasharray:2 2}
.readout{font-size:12px;color:var(--sub);min-height:16px}
.ctable{font-size:12px;margin:6px 0}
.ctable th,.ctable td{padding:3px 4px}
"""

JS = """
(function(){
  function bind(id,cls){
    var sel=document.getElementById(id); if(!sel) return;
    function show(i){document.querySelectorAll('.'+cls).forEach(function(p){p.hidden=(p.dataset.idx!==String(i));});}
    try{var s=localStorage.getItem(id); if(s!==null && sel.querySelector('option[value="'+s+'"]')){sel.value=s;}}catch(e){}
    show(sel.value);
    sel.addEventListener('change',function(){show(sel.value); try{localStorage.setItem(id,sel.value);}catch(e){}});
  }
  bind('cpoint','cpanel'); bind('mitem','mpanel');
  function f(v,u){return v===null||v===undefined?'－':v+u;}
  document.querySelectorAll('.plot').forEach(function(pl){
    var d=JSON.parse(pl.dataset.series), svg=pl.querySelector('svg'), xh=svg.querySelector('.xhair'),
        out=pl.parentNode.querySelector('.readout');
    function at(ev){
      var r=svg.getBoundingClientRect(), x=(ev.clientX-r.left)/r.width*d.W;
      var i=Math.floor((x-d.L)/((d.W-d.L-d.R)/d.n)); if(i<0||i>=d.n) return;
      var cx=d.L+(d.W-d.L-d.R)*(i+0.5)/d.n; xh.setAttribute('x1',cx); xh.setAttribute('x2',cx);
      out.textContent=d.labels[i]+'　直近 '+f(d.cur[i],d.unit)+'　前年 '+f(d.prev[i],d.unit);
    }
    svg.addEventListener('pointermove',at); svg.addEventListener('pointerdown',at);
  });
})();
"""


# ---------------------------------------------------------------- 市況の推移
def market_section(today=None):
    """直近12週の週平均値段（各品目の主な産地・規格＝最新の相場表で最初の行）"""
    from . import market
    from .common import read_jsonl
    today = today or now_jst().date()
    hist = [h for h in read_jsonl("market_daily.jsonl") if h.get("date")]
    if not hist:
        return ""
    ends = [today - dt.timedelta(days=7 * k) for k in range(WEEKS)][::-1]
    labels = [f"{(e - dt.timedelta(days=6)).month}/{(e - dt.timedelta(days=6)).day}〜" for e in ends]
    latest = max(hist, key=lambda h: h["date"])
    opts, panels = [], []
    n = 0
    for label, src, group, focus in market.ITEMS:
        if not src:
            continue
        first = next((r for r in latest["rows"] if r["item"] == src), None)
        if not first:
            continue
        key = market._key(first)
        vals = []
        for e in ends:
            xs = []
            for h in hist:
                d = dt.date.fromisoformat(h["date"])
                if e - dt.timedelta(days=6) <= d <= e:
                    r = next((r for r in h["rows"] if r["item"] == src and market._key(r) == key), None)
                    if r and r["high"] is not None:
                        xs.append(r["high"])
            vals.append(round(sum(xs) / len(xs)) if xs else None)
        import unicodedata
        sub = unicodedata.normalize("NFKC", f'{key[0]} {key[1]} {key[2]}')
        opts.append(f'<option value="{n}">{"★" if focus else ""}{escape(label)}（{escape(sub)}）</option>')
        data = {"labels": labels, "cur": vals, "prev": [None] * len(vals)}
        panels.append(f'<div class="mpanel" data-idx="{n}"{"" if n == 0 else " hidden"}>'
                      + _chart(f"{label} 高値（週平均）", line_svg(labels, vals, [None] * len(vals), "円", 4),
                               data, "円", "直近12週", None) + "</div>")
        n += 1
    days = len({h["date"] for h in hist})
    return (f'<section class="viz-root"><h2>市況の推移（グラフ）</h2>'
            f'<label class="csel">品目 <select id="mitem">{"".join(opts)}</select></label>{"".join(panels)}'
            f'<div class="src">東京青果の相場表の高値を、同じ産地・規格で週ごとに平均。記録は{days}日分'
            f'（{md_ja(min(h["date"] for h in hist))}から）で、たまるにつれて線が伸びる。'
            f'<br>出所：東京青果株式会社「野菜相場表」（本人の業務確認用）</div></section>')


def md_ja(iso):
    return f"{int(iso[5:7])}/{int(iso[8:10])}"
