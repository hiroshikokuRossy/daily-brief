"""警報・注意報（12産地の市町）：ページを開いた時点の最新を、ブラウザが気象庁から直接読み込む。

取得元 : 気象庁 警報・注意報（2026年の制度変更後の形式）
         https://www.jma.go.jp/bosai/warning/data/r8/{府県予報区コード}.json
         ・警報の種類（dataTypeCode：大雨、強風、乾燥など）ごとに最新の発表が入る。種類ごとの最新の発表から「発表中」を判定
         ・区分：レベル2＝注意報、レベル3＝警報、レベル4＝危険警報、レベル5＝特別警報（大雨・土砂災害・高潮・氾濫）
"""
import json

# 産地 → 気象庁の市町村コード（class20）
TOWNS = {"三笠": "0122200", "花巻": "0320500", "宇都宮": "0920100", "久喜": "1123200", "柏": "1221700",
         "かほく": "1720900", "いなべ": "2421400", "三木": "2821500", "安来": "3220600", "世羅": "3446200",
         "あわ": "3620600", "九重": "4446100"}

# 警報・注意報コード → (名称, レベル)。気象庁の警報ページのコード表による
CODES = {
    "10": ("大雨注意報", 2), "03": ("大雨警報", 3), "43": ("大雨危険警報", 4), "33": ("大雨特別警報", 5),
    "29": ("土砂災害注意報", 2), "09": ("土砂災害警報", 3), "49": ("土砂災害危険警報", 4), "39": ("土砂災害特別警報", 5),
    "19": ("高潮注意報", 2), "08": ("高潮警報", 3), "48": ("高潮危険警報", 4), "38": ("高潮特別警報", 5),
    "15": ("強風注意報", 2), "05": ("暴風警報", 3), "35": ("暴風特別警報", 5),
    "13": ("風雪注意報", 2), "02": ("暴風雪警報", 3), "32": ("暴風雪特別警報", 5),
    "12": ("大雪注意報", 2), "06": ("大雪警報", 3), "36": ("大雪特別警報", 5),
    "16": ("波浪注意報", 2), "07": ("波浪警報", 3), "37": ("波浪特別警報", 5),
    "14": ("雷注意報", 2), "17": ("融雪注意報", 2), "20": ("濃霧注意報", 2), "21": ("乾燥注意報", 2),
    "22": ("なだれ注意報", 2), "23": ("低温注意報", 2), "24": ("霜注意報", 2), "25": ("着氷注意報", 2),
    "26": ("着雪注意報", 2),
}

CSS = """
.alist{list-style:none;margin:0;padding:0}
.alist li{display:flex;gap:8px;align-items:flex-start;padding:6px 0;border-bottom:1px solid var(--line)}
.alist .an{min-width:64px;font-weight:700}.alist .an small{display:block;font-weight:400;color:var(--sub);font-size:11px}
.badges{display:flex;flex-wrap:wrap;gap:4px}
.bdg{font-size:12px;border-radius:4px;padding:1px 6px;border:1px solid transparent;line-height:1.5}
.bdg.l2{background:#fff3c4;color:#5a4500;border-color:#e6c84f}
.bdg.l3{background:#ffd6d6;color:#8a0000;border-color:#e05a5a}
.bdg.l4{background:#e9d5ff;color:#4b0082;border-color:#9b59d0}
.bdg.l5{background:#1d1d1d;color:#fff}
.bdg small{opacity:.85}
.anone{color:var(--sub);font-size:13px}
.atime{font-size:12px;color:var(--sub);margin-bottom:4px}
"""


def section(points):
    towns = [{"name": p["sanchi"], "point": p["point"], "office": p["office"], "code": TOWNS[p["sanchi"]]}
             for p in points if p["sanchi"] in TOWNS]
    return ('<section><h2>警報・注意報（産地の市町）</h2><div class="atime" id="atime">気象庁から読み込み中…</div>'
            '<ul class="alist" id="alist"></ul>'
            '<div class="src">ページを開いた時点の最新を気象庁から読み込み。'
            '色：黄＝注意報（レベル2）、赤＝警報（レベル3）、紫＝危険警報（レベル4）、黒＝特別警報（レベル5）。'
            '（ ）内は特に注意する事項（路面凍結、降雪による交通障害など）。<br>出所：気象庁 警報・注意報</div></section>'
            f'<script>var ALERT_TOWNS={json.dumps(towns, ensure_ascii=False)};'
            f'var ALERT_CODES={json.dumps(CODES, ensure_ascii=False)};</script>')


JS = r"""
(function(){
  var list=document.getElementById('alist'); if(!list||typeof ALERT_TOWNS==='undefined') return;
  var offices=Array.from(new Set(ALERT_TOWNS.map(function(t){return t.office})));
  var url=function(o){return 'https://www.jma.go.jp/bosai/warning/data/r8/'+o+'.json'};
  Promise.all(offices.map(function(o){return fetch(url(o)).then(function(r){return r.json()}).then(function(j){return [o,j]})}))
  .then(function(res){
    var byOffice={}; res.forEach(function(x){byOffice[x[0]]=x[1]});
    var latest='';
    list.innerHTML='';
    ALERT_TOWNS.forEach(function(t){
      // 警報の種類（dataTypeCode）ごとに最新の発表だけを使う
      var lastByType={};
      (byOffice[t.office]||[]).forEach(function(r){
        var k=r.dataTypeCode||'';
        if(!lastByType[k]||lastByType[k].reportDatetime<r.reportDatetime) lastByType[k]=r;
      });
      var reps=Object.keys(lastByType).map(function(k){return lastByType[k]});
      var state={};
      reps.forEach(function(r){
        if(r.reportDatetime>latest) latest=r.reportDatetime;
        ((r.warning||{}).class20Items||[]).forEach(function(a){
          if(a.areaCode!==t.code) return;
          (a.kinds||[]).forEach(function(k){ if(k.code) state[k.code]={status:k.status,add:k.additions||[]}; });
        });
      });
      var on=Object.keys(state).filter(function(c){return state[c].status!=='解除' && ALERT_CODES[c]})
        .map(function(c){return {name:ALERT_CODES[c][0],lv:ALERT_CODES[c][1],add:state[c].add}})
        .sort(function(a,b){return b.lv-a.lv});
      var li=document.createElement('li');
      li.innerHTML='<span class="an">'+t.name+'<small>'+t.point+'</small></span>'+
        (on.length?'<span class="badges">'+on.map(function(w){
          return '<span class="bdg l'+w.lv+'">'+w.name+(w.add.length?'<small>（'+w.add.join('・')+'）</small>':'')+'</span>'}).join('')+'</span>'
          :'<span class="anone">発表なし</span>');
      list.appendChild(li);
    });
    var d=new Date(latest);
    document.getElementById('atime').textContent='最新の発表 '+new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(d)+'（開いた時点）';
  }).catch(function(e){document.getElementById('atime').textContent='警報・注意報を読み込めませんでした（'+e+'）';});
})();
"""
