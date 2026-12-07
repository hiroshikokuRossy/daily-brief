"""長期予報（毎月1日と毎週日曜に更新）：気象庁の1か月・3か月・暖候期／寒候期予報と、エルニーニョ監視速報。

取得元
  長期予報 : https://www.jma.go.jp/bosai/season/data/{P1M|P3M|P6M}/{地方コード}.json
             地域ごとに「低い・平年並・高い」（降水量は少ない・平年並・多い）の確率（％）
  ENSO     : 気象庁「エルニーニョ監視速報」（毎月10日ごろ）の主文
履歴
  data/history/longrange.jsonl
"""
import re
import json
import datetime as dt

from .common import fetch, now_jst, append_jsonl, read_jsonl

URL = "https://www.jma.go.jp/bosai/season/data/{kind}/{code}.json"
ENSO_URL = "https://www.data.jma.go.jp/cpd/elnino/kanshi_joho/kanshi_joho1.html"
SRC = "気象庁 季節予報（1か月・3か月・暖候期／寒候期予報）"
SRC_ENSO = "気象庁「エルニーニョ監視速報」"

# 産地の地方 → 気象庁の季節予報の地方
REGIONS = [("北海道", "010100", "三笠"), ("東北", "010200", "花巻"), ("関東", "010300", "宇都宮・久喜・柏"),
           ("北陸", "010500", "かほく"), ("東海", "010400", "いなべ"), ("近畿", "010600", "三木"),
           ("中国", "010700", "安来・世羅"), ("四国", "010800", "あわ"), ("九州", "010900", "九重")]
KINDS = [("P1M", "1か月"), ("P3M", "3か月"), ("P6M", "暖候期／寒候期")]
ELEMENTS = ["気温", "降水量", "日照時間", "降雪量"]


def _parse(j):
    out = {"report": j.get("reportDatetime"), "target": j.get("targetDatetime"),
           "headline": (j.get("headlineText") or "").strip(), "terms": []}
    for mi in j.get("metInfos", []):
        term = {"name": mi.get("termName"), "probs": {}, "texts": [], "situation": None}
        for it in mi.get("items", []):
            if it.get("kind") in ELEMENTS and it.get("above") is not None:
                term["probs"][it["kind"]] = {"below": int(it["below"]), "normal": int(it["normal"]),
                                             "above": int(it["above"])}
            elif it.get("feature"):
                f = it["feature"]
                term["situation"] = (f.get("situation") or "").strip() or None
                term["texts"] = [e.get("text", "") for e in f.get("elements", [])]
        out["terms"].append(term)
    return out


def enso():
    h = fetch(ENSO_URL).decode("utf-8", errors="replace")
    t = re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", h, flags=re.S))
    m = re.search(r"エルニーニョ監視速報（(No\.\d+)）\s*(\d{4}年\d+月の実況と[^ ]+の見通し)\s*気象庁.{0,20}?(令和\d+年\d+月\d+日)\s*(.+?)\s*解説へ", t)
    if not m:
        raise RuntimeError("監視速報の主文が見つかりません")
    return {"no": m.group(1), "title": m.group(2), "published": m.group(3), "text": m.group(4).strip(),
            "src": SRC_ENSO, "url": ENSO_URL}


def run():
    now = now_jst()
    errors = []
    rec = {"date": now.date().isoformat(), "fetched_at": now.isoformat(), "national": {}, "regions": {},
           "src": SRC, "errors": errors}
    for kind, label in KINDS:
        try:
            rec["national"][kind] = _parse(json.loads(fetch(URL.format(kind=kind, code="010000"))))
        except Exception as e:  # noqa: BLE001
            errors.append(f"長期予報 全国 {label}: {e}")
        for reg, code, _ in REGIONS:
            try:
                rec["regions"].setdefault(reg, {})[kind] = _parse(json.loads(fetch(URL.format(kind=kind, code=code))))
            except Exception as e:  # noqa: BLE001
                errors.append(f"長期予報 {reg} {label}: {e}")
    try:
        rec["enso"] = enso()
    except Exception as e:  # noqa: BLE001
        errors.append(f"エルニーニョ監視速報: {e}")
        rec["enso"] = None
    append_jsonl("longrange.jsonl", rec)
    return rec


def latest():
    r = read_jsonl("longrange.jsonl")
    return r[-1] if r else None
