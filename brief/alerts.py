"""警報・注意報（12産地の市町）：ページを開いた時点の最新を、ブラウザが気象庁から直接読み込む。

取得元 : 気象庁 警報・注意報（2026年の制度変更後の形式）
         https://www.jma.go.jp/bosai/warning/data/r8/{府県予報区コード}.json
         ・警報の種類（dataTypeCode：大雨、強風、乾燥など）ごとに最新の発表が入る。種類ごとの最新の発表から「発表中」を判定
         ・区分：レベル2＝注意報、レベル3＝警報、レベル4＝危険警報、レベル5＝特別警報（大雨・土砂災害・高潮・氾濫）
"""
import json

# 関東の業務拠点（仕入れ・首都圏センター納品）→ 気象庁の市区町村コード（class20）と府県予報区
SITES = [("千葉", "千葉市", "1210000", "120000"), ("市川", "市川市", "1220300", "120000"),
         ("常総", "常総市", "0821100", "080000"), ("三郷", "三郷市", "1123700", "110000"),
         ("吉川", "吉川市", "1124300", "110000"), ("大田", "大田区", "1311100", "130000"),
         ("浮島・川崎", "川崎市", "1413000", "140000"), ("板橋", "板橋区", "1311900", "130000"),
         ("府中", "府中市", "1320600", "130000"), ("相模原", "相模原市東部", "1415012", "140000")]
# 関東の気象情報の対象（全国、関東甲信地方、関東1都6県）
INFO_AREAS = ["010000", "010300", "080000", "090000", "100000", "110000", "120000", "130000", "140000"]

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
.h3{font-size:14px;margin:10px 0 4px}
.ilist{list-style:none;margin:0;padding:0}
.ilist li{padding:6px 0;border-bottom:1px solid var(--line);font-size:13px;line-height:1.5}
.ilist .it{font-weight:700}.ilist .im{color:var(--sub);font-size:11px}
.tag{display:inline-block;font-size:11px;border-radius:4px;padding:0 5px;margin-right:4px;background:var(--head);color:var(--fg)}
.tag.hot{background:#ffd6d6;color:#8a0000}
.typh{font-weight:700;color:#8a0000}
"""


def section():
    towns = [{"name": n, "point": m, "office": o, "code": c} for n, m, c, o in SITES]
    return ('<section><h2>関東の気象（業務拠点）</h2>'
            '<div class="atime" id="ityph"></div>'
            '<h3 class="h3">警報・注意報</h3><div class="atime" id="atime">気象庁から読み込み中…</div>'
            '<ul class="alist" id="alist"></ul>'
            '<h3 class="h3">気象情報（台風・線状降水帯・大雪など）</h3><ul class="ilist" id="ilist"><li class="anone">読み込み中…</li></ul>'
            '<div class="src">ページを開いた時点の最新を気象庁から読み込み。'
            '警報の色：黄＝注意報（レベル2）、赤＝警報（レベル3）、紫＝危険警報（レベル4）、黒＝特別警報（レベル5）。'
            '（ ）内は特に注意する事項（路面凍結、降雪による交通障害など）。浮島は川崎市、相模原は相模原市東部の発表。<br>'
            '気象情報は、全国・関東甲信地方・関東1都6県の気象解説情報と気象防災速報のうち、直近3日以内に発表された有効なもの（同じ事象は最新の号のみ）。'
            '<br>出所：気象庁 警報・注意報、気象情報、台風情報</div></section>'
            f'<script>var ALERT_TOWNS={json.dumps(towns, ensure_ascii=False)};'
            f'var ALERT_CODES={json.dumps(CODES, ensure_ascii=False)};'
            f'var INFO_AREAS={json.dumps(INFO_AREAS)};</script>')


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

  // 気象情報（全国・関東甲信・関東各都県）
  var J='https://www.jma.go.jp/bosai/';
  var fmt=function(s){return new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(s))};
  var HOT=/台風|線状降水帯|大雪|大雨|暴風|記録的|顕著|竜巻/;
  fetch(J+'information/data/r8/information.json').then(function(r){return r.json()}).then(function(all){
    var now=new Date();
    var since=new Date(now.getTime()-72*3600*1000);  // 直近3日以内の発表
    var ok=all.filter(function(x){return INFO_AREAS.indexOf(x.areaCode)>=0 && x.infoType!=='取消' && (!x.valid || new Date(x.valid)>now)
      && new Date(x.reportDatetime)>=since
      && x.controlTitle.indexOf('潮位')<0});
    var byEvent={}; ok.forEach(function(x){var k=x.eventId||x.jsonName; if(!byEvent[k]||byEvent[k].reportDatetime<x.reportDatetime) byEvent[k]=x;});
    var items=Object.keys(byEvent).map(function(k){return byEvent[k]}).sort(function(a,b){return a.reportDatetime<b.reportDatetime?1:-1}).slice(0,10);
    var ul=document.getElementById('ilist'); ul.innerHTML='';
    if(!items.length){ul.innerHTML='<li class="anone">直近3日以内に発表された関東関係の気象情報はありません</li>';return;}
    items.forEach(function(x){
      var tags=(x.infoTag||[]).map(function(t){return t.condition}).filter(Boolean);
      var li=document.createElement('li');
      li.innerHTML='<div>'+tags.map(function(t){return '<span class="tag'+(HOT.test(t)?' hot':'')+'">'+t+'</span>'}).join('')+
        '<span class="it">'+x.headTitle+'</span></div><div class="im">'+fmt(x.reportDatetime)+' 発表・第'+x.serial+'号</div><div class="ih"></div>';
      ul.appendChild(li);
      fetch(J+'information/data/r8/denbun/'+x.jsonName+'.json').then(function(r){return r.json()}).then(function(d){
        li.querySelector('.ih').textContent=(d.headlineText||'').trim();}).catch(function(){});
    });
  }).catch(function(e){document.getElementById('ilist').innerHTML='<li class="anone">気象情報を読み込めませんでした</li>';});

  // 台風
  fetch(J+'typhoon/data/targetTc.json').then(function(r){return r.json()}).then(function(tc){
    var el=document.getElementById('ityph');
    if(!tc||!tc.length){el.textContent='台風：発生中の台風はありません';return;}
    el.innerHTML='<span class="typh">台風：'+tc.map(function(t){return (t.typhoonNumber?'台風'+(+String(t.typhoonNumber).slice(-2))+'号':(t.tropicalCyclone||'熱帯低気圧'))+(t.name?'（'+t.name+'）':'')}).join('、')+' が発生中</span>';
  }).catch(function(){});
})();
"""
