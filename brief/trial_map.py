"""試しの画面：日本地図に12産地の天気を置き、気象庁の雨雲（現在の観測＋6時間先までの1時間ごとの予測）を重ねる。

・天気は data/history/weather_daily.jsonl の最新記録（毎朝の取得分）を埋め込む
・雨雲はページを開いたときにブラウザが気象庁から直接読み込む（気象庁のデータはブラウザからの読み込みを許可している）
  現在  : 雨雲レーダー（高解像度降水ナウキャスト）の最新観測
  予測  : 降水短時間予報（1時間ごと）
・地図は国土地理院の地理院タイル（淡色地図）、表示ライブラリは Leaflet
"""
import json
from html import escape

from .common import ROOT, now_jst
from . import weather

# 産地のおおよその位置（市役所・町役場付近）
LATLON = {"三笠": (43.245, 141.876), "花巻": (39.389, 141.113), "宇都宮": (36.555, 139.883),
          "久喜": (36.062, 139.667), "柏": (35.868, 139.976), "かほく": (36.720, 136.707),
          "いなべ": (35.116, 136.561), "三木": (34.797, 134.990), "安来": (35.431, 133.251),
          "世羅": (34.586, 133.057), "あわ": (34.102, 134.236), "九重": (33.226, 131.189)}
# 札をずらす量（画面上のピクセル、右・下が正）。近い産地どうしが重ならないように
OFFSET = {"三笠": (0, -14), "花巻": (0, -14), "宇都宮": (40, -14), "久喜": (-44, -4), "柏": (36, 12),
          "かほく": (0, -14), "いなべ": (36, 12), "三木": (0, -16), "安来": (0, -14),
          "世羅": (-36, 8), "あわ": (8, 16), "九重": (-20, 14)}


def build():
    rec, _ = weather.latest()
    pts = []
    for p in (rec or {}).get("points", []):
        f = p.get("forecast") or {}
        ll = LATLON.get(p["sanchi"])
        if not ll:
            continue

        def day(k):
            d = f.get(k) or {}
            return {"sym": d.get("symbol") or "－", "text": d.get("weather") or "－",
                    "max": d.get("max"), "min": d.get("min")}
        pts.append({"name": p["sanchi"], "point": p["point"], "lat": ll[0], "lon": ll[1],
                    "dx": OFFSET.get(p["sanchi"], (0, -14))[0], "dy": OFFSET.get(p["sanchi"], (0, -14))[1],
                    "today": day("today"), "tomorrow": day("tomorrow")})
    data = json.dumps({"points": pts, "date": (rec or {}).get("date"),
                       "fetched": (rec or {}).get("fetched_at")}, ensure_ascii=False)
    html = PAGE.replace("__DATA__", data).replace("__MADE__", escape(now_jst().strftime("%m/%d %H:%M")))
    out = ROOT / "docs" / "trial.html"
    out.write_text(html, encoding="utf-8")
    return out


PAGE = r"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive">
<title>天気マップ（試作）</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<style>
:root{--bg:#f6f7f5;--card:#fff;--fg:#1d2420;--sub:#5f6b64;--line:#e2e6e3;--up:#c0392b;--down:#1f6fb2;--accent:#257de0}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#121513;--card:#1b201d;--fg:#e8ece9;--sub:#9aa6a0;--line:#2c332f;--up:#ff7b6b;--down:#6fb3ff;--accent:#338ced}}
:root[data-theme="dark"]{--bg:#121513;--card:#1b201d;--fg:#e8ece9;--sub:#9aa6a0;--line:#2c332f;--up:#ff7b6b;--down:#6fb3ff;--accent:#338ced}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;font-size:15px}
header{padding:12px 16px 4px}h1{font-size:18px;margin:0}.sub{color:var(--sub);font-size:12px}
.bar{display:flex;flex-wrap:wrap;gap:6px;padding:8px 16px;align-items:center}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.seg button,.times button,.play{background:var(--card);color:var(--fg);border:0;padding:6px 10px;font-size:13px;cursor:pointer}
.seg button[aria-pressed="true"],.times button[aria-pressed="true"]{background:var(--accent);color:#fff}
.times{display:flex;gap:4px;overflow-x:auto;padding:0 16px 6px;scrollbar-width:none}
.times button{border:1px solid var(--line);border-radius:6px;white-space:nowrap;flex:0 0 auto}
.play{border:1px solid var(--line);border-radius:8px}
#map{height:68vh;min-height:380px;margin:0 16px;border-radius:12px;border:1px solid var(--line)}
.now{padding:6px 16px;font-size:13px}
.legend{display:flex;gap:2px;align-items:center;padding:0 16px;font-size:11px;color:var(--sub);flex-wrap:wrap}
.legend i{display:inline-block;width:18px;height:10px}
.src{color:var(--sub);font-size:11px;padding:8px 16px 16px;line-height:1.5}
.pin{position:relative;width:0;height:0}
.pin .dot{position:absolute;left:-3px;top:-3px;width:6px;height:6px;border-radius:50%;background:var(--fg);border:1px solid var(--card)}
.pin svg{position:absolute;left:0;top:0;overflow:visible}
.pin line{stroke:var(--sub);stroke-width:1}
.wx{position:absolute;transform:translate(-50%,-50%);background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:0 4px;
    font-size:10px;line-height:16px;white-space:nowrap;box-shadow:0 1px 2px rgba(0,0,0,.25)}
.wx b{font-size:10px;font-weight:700}.wx .s{font-size:12px}.wx .hi{color:var(--up)}.wx .lo{color:var(--down)}
.leaflet-container{background:var(--bg)}
</style></head><body>
<header><h1>天気マップ（試作）</h1>
<div class="sub">天気は毎朝の取得分（__MADE__ 作成）。雨雲は開いた時点の最新を気象庁から読み込み</div></header>
<div class="bar">
  <span class="seg" role="group" aria-label="天気の日"><button id="dToday" aria-pressed="true">今日</button><button id="dTom" aria-pressed="false">明日</button></span>
  <span class="seg" role="group" aria-label="雨雲"><button id="rOn" aria-pressed="true">雨雲あり</button><button id="rOff" aria-pressed="false">なし</button></span>
  <button class="play" id="play">▶ 再生</button>
</div>
<div class="times" id="times"></div>
<div id="map"></div>
<div class="now" id="now">雨雲を読み込み中…</div>
<div class="legend" id="legend"></div>
<div class="src">天気：気象庁 府県天気予報。札は産地名・主な天気（☀晴 ☁くもり ☂雨 ☃雪）・最高気温。
点をタップすると、予報文と最高・最低気温を表示（－＝発表なし）。産地の位置は市町の中心付近。<br>雨雲：気象庁「雨雲の動き（高解像度降水ナウキャスト）」の最新観測と「今後の雨（降水短時間予報）」の1時間ごとの予測（1時間降水量）。
雨のない範囲は何も表示されない。<br>地図：国土地理院 地理院タイル（淡色地図）。</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<script>
var DATA=__DATA__;
var JMA="https://www.jma.go.jp/bosai/jmatile/data/";
var map=L.map('map',{zoomSnap:1,attributionControl:true});
map.fitBounds(DATA.points.map(function(p){return [p.lat,p.lon]}),{paddingTopLeft:[50,30],paddingBottomRight:[50,30],maxZoom:6});
L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png',
  {maxZoom:18,attribution:'<a href="https://maps.gsi.go.jp/development/ichiran.html">地理院タイル</a> / 雨雲:気象庁'}).addTo(map);
var BLANK='data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==';
// 天気の札
var day='today', markers=[];
function fmt(v){return v===null||v===undefined?'－':Math.round(v);}
function draw(){
  markers.forEach(function(m){map.removeLayer(m)}); markers=[];
  DATA.points.forEach(function(p){
    var d=p[day];
    // 線は札の縁で止める（札の文字に重ねない）
    var hw=(p.name.length*10+30)/2, hh=9, ax=Math.abs(p.dx), ay=Math.abs(p.dy);
    var t=Math.max(0, 1-Math.min(ax>0?hw/ax:1e9, ay>0?hh/ay:1e9));
    var html='<div class="pin"><svg width="1" height="1"><line x1="0" y1="0" x2="'+(p.dx*t)+'" y2="'+(p.dy*t)+'"/></svg>'+
      '<span class="dot"></span><div class="wx" style="left:'+p.dx+'px;top:'+p.dy+'px"><b>'+p.name+'</b> <span class="s">'+d.sym.charAt(0)+'</span>'+
      '<span class="hi">'+fmt(d.max)+'</span></div></div>';
    var m=L.marker([p.lat,p.lon],{icon:L.divIcon({html:html,className:'',iconSize:[0,0],iconAnchor:[0,0]})})
      .bindPopup('<b>'+p.name+'（'+p.point+'）</b><br>'+(day==='today'?'今日':'明日')+'：'+d.text+
        '<br>最高 '+fmt(d.max)+'℃ / 最低 '+fmt(d.min)+'℃').addTo(map);
    markers.push(m);
  });
}
function setDay(d){day=d;document.getElementById('dToday').setAttribute('aria-pressed',d==='today');
  document.getElementById('dTom').setAttribute('aria-pressed',d==='tomorrow');draw();}
document.getElementById('dToday').onclick=function(){setDay('today')};
document.getElementById('dTom').onclick=function(){setDay('tomorrow')};
draw();
// 雨雲
var frames=[], cur=0, rainOn=true, layer=null, timer=null;
function jst(t){var d=new Date(Date.UTC(+t.slice(0,4),+t.slice(4,6)-1,+t.slice(6,8),+t.slice(8,10),+t.slice(10,12)));
  return new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(d);}
function show(i){
  cur=i; if(layer){map.removeLayer(layer);layer=null;}
  document.querySelectorAll('#times button').forEach(function(b,k){b.setAttribute('aria-pressed',k===i);});
  var f=frames[i]; if(!f) return;
  document.getElementById('now').textContent=f.label+'（'+jst(f.valid)+'）'+(f.obs?'の雨雲の観測':'の1時間雨量の予測');
  if(!rainOn) return;
  // 予測（降水短時間予報）の画像は拡大段階が4,6,8,10だけ。奇数の段階では1段下の画像を2倍で使う
  var z=map.getZoom(), odd=f.even && (z%2===1);
  layer=L.tileLayer(f.url,{opacity:0.7,errorTileUrl:BLANK,attribution:'',
    tileSize:odd?512:256, zoomOffset:odd?-1:0, maxNativeZoom:f.even?(odd?9:10):14}).addTo(map);
}
map.on('zoomend',function(){ if(frames.length) show(cur); });
Promise.all([fetch(JMA+'nowc/targetTimes_N1.json').then(function(r){return r.json()}),
             fetch(JMA+'rasrf/targetTimes.json').then(function(r){return r.json()})]).then(function(res){
  var n1=res[0][0];
  frames.push({label:'現在',obs:true,valid:n1.validtime,
    url:JMA+'nowc/'+n1.basetime+'/none/'+n1.validtime+'/surf/hrpns/{z}/{x}/{y}.png'});
  // 予測が入っている最新の発表（同じ発表時刻に複数の予測時刻があるもの）を選ぶ
  var rf=res[1], cnt={};
  rf.forEach(function(x){cnt[x.basetime]=(cnt[x.basetime]||0)+1});
  var base=Object.keys(cnt).filter(function(k){return cnt[k]>1}).sort().pop();
  var v=Array.from(new Set(rf.filter(function(x){return x.basetime===base && x.validtime>base}).map(function(x){return x.validtime}))).sort();
  v.slice(0,6).forEach(function(t,k){
    frames.push({label:(k+1)+'時間後',obs:false,even:true,valid:t,
      url:JMA+'rasrf/'+base+'/none/'+t+'/surf/rasrf/{z}/{x}/{y}.png'});});
  var box=document.getElementById('times');
  frames.forEach(function(f,i){var b=document.createElement('button');b.textContent=f.label+' '+jst(f.valid).split(' ').pop();
    b.onclick=function(){stop();show(i)};box.appendChild(b);});
  show(0);
}).catch(function(e){document.getElementById('now').textContent='雨雲を読み込めませんでした（'+e+'）';});
function stop(){if(timer){clearInterval(timer);timer=null;document.getElementById('play').textContent='▶ 再生';}}
document.getElementById('play').onclick=function(){
  if(timer){stop();return;}
  this.textContent='■ 停止'; timer=setInterval(function(){show((cur+1)%frames.length)},1200);};
document.getElementById('rOn').onclick=function(){rainOn=true;this.setAttribute('aria-pressed',true);
  document.getElementById('rOff').setAttribute('aria-pressed',false);show(cur);};
document.getElementById('rOff').onclick=function(){rainOn=false;this.setAttribute('aria-pressed',true);
  document.getElementById('rOn').setAttribute('aria-pressed',false);show(cur);};
// 凡例（気象庁の1時間降水量の配色）
var lg=[['#F2F2FF','1'],['#A0D2FF','5'],['#218CFF','10'],['#0041FF','20'],['#FAF500','30'],['#FF9900','50'],['#FF2800','80'],['#B40068','80〜']];
document.getElementById('legend').innerHTML='1時間雨量(mm) '+lg.map(function(c){return '<i style="background:'+c[0]+'"></i>'+c[1]}).join(' ');
</script></body></html>
"""
