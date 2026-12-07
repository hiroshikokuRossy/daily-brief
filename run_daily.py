"""毎朝の自動実行の入口：データ取得 → 履歴に追記 → 画面を作成。
使い方:  python run_daily.py            （毎月1日は月次も自動で実行）
         python run_daily.py --monthly  （月次を強制実行）
         python run_daily.py --weekly   （株価の週次を強制実行。通常は日曜に自動）
         python run_daily.py --market   （市況だけ取得。東京青果の相場表が出る9時台に実行）
         python run_daily.py --render   （取得せず画面だけ作り直す）
"""
import sys
from brief import weather, stocks, econ, weekly, market, charts, longrange, render
from brief.common import HISTORY
from brief.common import now_jst

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--market" in args:
        m = market.run()
        print(f"市況: {m.get('date')} {'取得済みのためスキップ' if m.get('skipped') else ''} エラー {len(m['errors'])}件")
        for e in m["errors"]:
            print("  -", e)
    elif "--render" not in args:
        rec = weather.run(monthly=True if "--monthly" in args else None)
        print(f"天気: {len(rec['points'])}地点, エラー {len(rec['errors'])}件")
        for e in rec["errors"]:
            print("  -", e)
        if "--monthly" in args or now_jst().day == 1 or not (HISTORY / "weather_monthly_series.json").exists():
            for e in charts.update_monthly_series():
                print("  - グラフ用月別値:", e)
        if "--monthly" in args or now_jst().day == 1:
            erec = econ.run()
            print(f"月次（エネルギー・物価・資材）: エラー {len(erec['errors'])}件")
            for e in erec["errors"]:
                print("  -", e)
        if "--weekly" in args or "--monthly" in args or now_jst().weekday() == 6 or now_jst().day == 1:
            lr = longrange.run()
            print(f"長期予報: エラー {len(lr['errors'])}件")
            for e in lr["errors"]:
                print("  -", e)
        if "--weekly" in args or now_jst().weekday() == 6:
            wk = weekly.run()
            print(f"毎週（作況・米・TTF）: エラー {len(wk['errors'])}件")
            for e in wk["errors"]:
                print("  -", e)
        m = market.run()
        print(f"市況: {m.get('date')} エラー {len(m['errors'])}件")
        srec = stocks.run(weekly=True if "--weekly" in args else None)
        print(f"株価・為替: エラー {len(srec['errors'])}件")
        for e in srec["errors"]:
            print("  -", e)
    print("画面:", render.build())
