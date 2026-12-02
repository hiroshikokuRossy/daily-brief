"""毎朝の自動実行の入口：データ取得 → 履歴に追記 → 画面を作成。
使い方:  python run_daily.py            （毎月1日は月次も自動で実行）
         python run_daily.py --monthly  （月次を強制実行）
         python run_daily.py --render   （取得せず画面だけ作り直す）
"""
import sys
from brief import weather, render

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--render" not in args:
        rec = weather.run(monthly=True if "--monthly" in args else None)
        print(f"天気: {len(rec['points'])}地点, エラー {len(rec['errors'])}件")
        for e in rec["errors"]:
            print("  -", e)
    print("画面:", render.build())
