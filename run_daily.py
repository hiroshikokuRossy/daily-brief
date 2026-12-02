"""毎朝の自動実行の入口：データ取得 → 履歴に追記 → 画面を作成。
使い方:  python run_daily.py            （毎月1日は月次も自動で実行）
         python run_daily.py --monthly  （月次を強制実行）
         python run_daily.py --weekly   （株価の週次を強制実行。通常は日曜に自動）
         python run_daily.py --render   （取得せず画面だけ作り直す）
"""
import sys
from brief import weather, stocks, econ, render
from brief.common import now_jst

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--render" not in args:
        rec = weather.run(monthly=True if "--monthly" in args else None)
        print(f"天気: {len(rec['points'])}地点, エラー {len(rec['errors'])}件")
        for e in rec["errors"]:
            print("  -", e)
        if "--monthly" in args or now_jst().day == 1:
            erec = econ.run()
            print(f"月次（エネルギー・物価・資材）: エラー {len(erec['errors'])}件")
            for e in erec["errors"]:
                print("  -", e)
        srec = stocks.run(weekly=True if "--weekly" in args else None)
        print(f"株価・為替: エラー {len(srec['errors'])}件")
        for e in srec["errors"]:
            print("  -", e)
    print("画面:", render.build())
