# 日次ブリーフ

野菜の仕入れ・納品業務向けに、毎朝の天気・相場などを1画面で確認するためのアプリ。

- データ取得：`run_daily.py`（本体は `brief/`）
- 履歴：`data/history/`（毎回追記。各データに出所・取得日時つき）
- 画面：`docs/index.html`（GitHub Pages で公開）
- 自動実行：`.github/workflows/daily.yml`（毎朝 5:40 JST、Actions タブから手動実行も可）

取得できない値は推測で埋めず「－」。気象庁の資料不足値は「＊」（参考値）を付けて表示。

## 実装済み
- 天気12箇所（気象庁 府県天気予報・週間天気予報、過去の気象データ）

## 地点の設定
`config/weather_points.json`
