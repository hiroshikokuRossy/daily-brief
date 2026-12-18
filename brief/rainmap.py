"""雨雲の地図（本番画面の一部）：気象庁の雨雲を日本地図に重ね、12産地の位置を示す。

・雨雲はページを開いたときにブラウザが気象庁から直接読み込む（毎朝の自動実行とは無関係に、開いた時点の最新）
  現在          : 雨雲レーダー（高解像度降水ナウキャスト）の最新観測
  1〜6時間後    : 降水短時間予報（1時間ごとの1時間雨量）。画像は拡大段階4,6,8,10のみなので、奇数段階では1段下を2倍で使う
・地図は国土地理院の地理院タイル（淡色地図）、表示ライブラリは Leaflet
"""
import json

# 産地のおおよその位置（市役所・町役場付近）
LATLON = {"三笠": (43.245, 141.876), "花巻": (39.389, 141.113), "宇都宮": (36.555, 139.883),
          "久喜": (36.062, 139.667), "柏": (35.868, 139.976), "かほく": (36.720, 136.707),
          "いなべ": (35.116, 136.561), "三木": (34.797, 134.990), "安来": (35.431, 133.251),
          "世羅": (34.586, 133.057), "あわ": (34.102, 134.236), "九重": (33.226, 131.189)}

LEAFLET_CSS = '<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">'
LEAFLET_JS = '<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>'

CSS = """
.rbar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:6px}
.rtimes{display:flex;gap:4px;overflow-x:auto;padding-bottom:6px;scrollbar-width:none}
.rtimes button,.rplay{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:5px 8px;font-size:12px;white-space:nowrap;flex:0 0 auto;cursor:pointer}
.rtimes button[aria-pressed="true"]{background:#257de0;color:#fff;border-color:#257de0}
#rainmap{height:62vh;min-height:340px;border-radius:10px;border:1px solid var(--line)}
.rnow{font-size:13px;margin:6px 0 2px}
.rlegend{display:flex;gap:2px;align-items:center;font-size:11px;color:var(--sub);flex-wrap:wrap}
.rlegend i{display:inline-block;width:16px;height:9px}
.rpin{position:relative;width:0;height:0}
.rpin .dot{position:absolute;left:-4px;top:-4px;width:8px;height:8px;border-radius:50%;background:#1d2420;border:2px solid #fff}
.rpin .nm.left{left:auto;right:6px}.rpin .nm.below{top:2px}
.rpin .nm{position:absolute;left:6px;top:-8px;font-size:10px;font-weight:700;color:#1d2420;white-space:nowrap;
  text-shadow:0 0 2px #fff,0 0 2px #fff,0 0 2px #fff}
"""


def section(points):
    pts = [{"name": p["sanchi"], "point": p["point"], "lat": LATLON[p["sanchi"]][0], "lon": LATLON[p["sanchi"]][1],
            "pos": {"久喜": "left", "柏": "below"}.get(p["sanchi"], "")}
           for p in points if p["sanchi"] in LATLON]
    data = json.dumps(pts, ensure_ascii=False)
    return ('<section><h2>雨雲（現在〜6時間後）</h2>'
            '<div class="rbar"><button class="rplay" id="rplay">▶ 再生</button>'
            '<span class="sub" style="font-size:12px;color:var(--sub)">開いた時点の最新を気象庁から読み込み</span></div>'
            '<div class="rtimes" id="rtimes"></div><div id="rainmap"></div>'
            '<div class="rnow" id="rnow">雨雲を読み込み中…</div><div class="rlegend" id="rlegend"></div>'
            '<div class="src">雨雲：気象庁「雨雲の動き（高解像度降水ナウキャスト）」の最新観測と、'
            '「今後の雨（降水短時間予報）」の1時間ごとの予測（1時間雨量）。雨のない所は色が付かない。'
            '点は12産地（市町の中心付近）。<br>地図：国土地理院 地理院タイル（淡色地図）</div></section>'
            + f"<script>var RAIN_POINTS={data};</script>")


JS = r"""
(function(){
  if(typeof L==='undefined'||!document.getElementById('rainmap')) return;
  var JMA="https://www.jma.go.jp/bosai/jmatile/data/";
  var BLANK='data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==';
  var map=L.map('rainmap',{zoomSnap:1});
  L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png',
    {maxZoom:18,attribution:'<a href="https://maps.gsi.go.jp/development/ichiran.html">地理院タイル</a> / 雨雲:気象庁'}).addTo(map);
  map.fitBounds(RAIN_POINTS.map(function(p){return [p.lat,p.lon]}),{paddingTopLeft:[30,20],paddingBottomRight:[50,20],maxZoom:6});
  RAIN_POINTS.forEach(function(p){
    L.marker([p.lat,p.lon],{icon:L.divIcon({html:'<div class="rpin"><span class="dot"></span><span class="nm '+p.pos+'">'+p.name+'</span></div>',
      className:'',iconSize:[0,0],iconAnchor:[0,0]})}).bindPopup(p.name+'（'+p.point+'）').addTo(map);
  });
  var frames=[],cur=0,layer=null,timer=null;
  function jst(t){var d=new Date(Date.UTC(+t.slice(0,4),+t.slice(4,6)-1,+t.slice(6,8),+t.slice(8,10),+t.slice(10,12)));
    return new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(d);}
  function show(i){
    cur=i; if(layer){map.removeLayer(layer);layer=null;}
    document.querySelectorAll('#rtimes button').forEach(function(b,k){b.setAttribute('aria-pressed',k===i);});
    var f=frames[i]; if(!f) return;
    document.getElementById('rnow').textContent=f.label+'（'+jst(f.valid)+'）'+(f.obs?'の雨雲の観測':'の1時間雨量の予測');
    var z=map.getZoom(), odd=f.even&&(z%2===1);
    layer=L.tileLayer(f.url,{opacity:0.75,errorTileUrl:BLANK,attribution:'',
      tileSize:odd?512:256,zoomOffset:odd?-1:0,maxNativeZoom:f.even?(odd?9:10):14}).addTo(map);
  }
  map.on('zoomend',function(){if(frames.length)show(cur);});
  function stop(){if(timer){clearInterval(timer);timer=null;document.getElementById('rplay').textContent='▶ 再生';}}
  Promise.all([fetch(JMA+'nowc/targetTimes_N1.json').then(function(r){return r.json()}),
               fetch(JMA+'rasrf/targetTimes.json').then(function(r){return r.json()})]).then(function(res){
    var n1=res[0][0];
    frames.push({label:'現在',obs:true,valid:n1.validtime,url:JMA+'nowc/'+n1.basetime+'/none/'+n1.validtime+'/surf/hrpns/{z}/{x}/{y}.png'});
    var rf=res[1],cnt={}; rf.forEach(function(x){cnt[x.basetime]=(cnt[x.basetime]||0)+1});
    var base=Object.keys(cnt).filter(function(k){return cnt[k]>1}).sort().pop();
    var v=Array.from(new Set(rf.filter(function(x){return x.basetime===base&&x.validtime>base}).map(function(x){return x.validtime}))).sort();
    v.slice(0,6).forEach(function(t,k){frames.push({label:(k+1)+'時間後',obs:false,even:true,valid:t,
      url:JMA+'rasrf/'+base+'/none/'+t+'/surf/rasrf/{z}/{x}/{y}.png'});});
    var box=document.getElementById('rtimes');
    frames.forEach(function(f,i){var b=document.createElement('button');b.textContent=f.label+' '+jst(f.valid).split(' ').pop();
      b.onclick=function(){stop();show(i)};box.appendChild(b);});
    show(0);
  }).catch(function(e){document.getElementById('rnow').textContent='雨雲を読み込めませんでした（'+e+'）';});
  document.getElementById('rplay').onclick=function(){if(timer){stop();return;}
    this.textContent='■ 停止';timer=setInterval(function(){show((cur+1)%frames.length)},1200);};
  var lg=[['#F2F2FF','1'],['#A0D2FF','5'],['#218CFF','10'],['#0041FF','20'],['#FAF500','30'],['#FF9900','50'],['#FF2800','80'],['#B40068','80〜']];
  document.getElementById('rlegend').innerHTML='1時間雨量(mm) '+lg.map(function(c){return '<i style="background:'+c[0]+'"></i>'+c[1]}).join(' ');
})();
"""
