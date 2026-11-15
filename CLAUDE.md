# 家系絶好調！

ゲーム本体は `index.html` 1ファイル(ビルドなし)。通信は PeerJS(WebRTC P2P)で、ホストのブラウザが進行役。
GitHub Pages で公開(main ブランチ直下)。push すれば数分で反映される。

## 変更したら必ず通しテストを実行する

```
.venv/bin/python tests/e2e.py
```

4人分のプレイヤーを本物の P2P 通信で動かし、入店 → 注文 → 復唱 → マーカー → 提供 → レビュー → 最終結果まで1周(4杯)確認する。
注文の伝え方「文字」(`text`)と「声」(`voice`)を両方通す。片方だけなら `--mode voice` など。
`全テスト成功` 以外で終わったら、`test-results/FAIL-*.png` とエラー出力を見て直してから完了とする。
UI を変えたときは `test-results/` のフェーズごとのスクリーンショットも目で確認する。
PeerJS の公開サーバーを使うのでネット接続が必要。

## 秘匿のルール

ホストは `sanitizeFor()` で各自に見せてよい情報だけを送る(ホスト自身の画面もこれを通した `V` を描画する)。
お好みカードは客だけ、復唱・提供の答えは全員そろうまで本人だけ、マーカーの種類は本人と客だけ。

## カードのデータ

元データはエクセル(`お好みカード.xlsx`、`オーダーカード.xlsx`)。公開しないので `.gitignore` 済み。
お好みカードは 5×5×5 の全125通りをコードで生成(番号はエクセルの No. と一致)。オーダーカードは `ORDER_CARDS` に書き写してある。エクセルを変えたらここも直す。

## 開発用コマンド

- `python3 dev/serve.py` — http://localhost:8000/ で配信。ファイル保存でブラウザが自動再読み込み
- `.venv/bin/python tests/e2e.py --headed` — 通しテストの動きをウィンドウで見る(`--watch` なら窓を横に並べてゆっくり観戦)
- `.venv/bin/python tests/bots.py <招待コード>` — ボット3体をお店に入れて一緒に遊ばせる(`-n` で人数)
- `tests/players.py` — 画面を操作する部品。テストとボットで共用。UI のセレクタを変えたらここも直す

## 環境

- Playwright は `.venv` に入っている(Python 3.11, playwright 1.48)。ブラウザはインストール済みの Google Chrome(`channel='chrome'`)
- Node.js / Homebrew はこの Mac にない
