"""共通処理：HTTP取得、日時、履歴ファイルの読み書き。"""
import json
import time
import datetime as dt
import urllib.request
from pathlib import Path

JST = dt.timezone(dt.timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "data" / "history"
DASH = "－"  # 取得できない値の表示


def now_jst() -> dt.datetime:
    return dt.datetime.now(JST).replace(microsecond=0)


def fetch(url: str, retries: int = 2, timeout: int = 20) -> bytes:
    """URLを取得。失敗時は数回リトライし、最後は例外を投げる（値を推測で埋めない）。"""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "daily-brief/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3)
    raise RuntimeError(f"取得失敗 {url}: {last}")


def append_jsonl(name: str, record: dict) -> None:
    HISTORY.mkdir(parents=True, exist_ok=True)
    with open(HISTORY / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(name: str) -> list:
    p = HISTORY / name
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_json(name: str, default):
    p = HISTORY / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save_json(name: str, obj) -> None:
    HISTORY.mkdir(parents=True, exist_ok=True)
    (HISTORY / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
