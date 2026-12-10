---
name: accident-report-deck
description: 事故報告書を PowerPoint（.pptx）にするときに使う。東京海上日動のロゴを、表紙（1枚目）は右半分の中央に、2枚目以降は右上に置く。ロゴ画像と配置用の Python（tm_deck.py）がこのフォルダにある。
---

# 事故報告書の PowerPoint

PowerPoint を作るときは、コード実行ツールで次の手順に従う。PDF・Word・HTML には使わない。

## 手順

1. 中身は get_accident_dossier の結果と、この会話で確かめた約款の内容だけにする。
2. このスキルのフォルダ（この SKILL.md と同じ場所）にある `tm_deck.py` と `tokio_marine_nichido_logo.png` を使う。フォルダの場所が分からなければ、Python で `tm_deck.py` を探す（例: `glob.glob('/**/accident-report-deck/tm_deck.py', recursive=True)`）。フォルダは読み取り専用なので、ファイルは別の場所に保存する。
3. `sys.path` にそのフォルダを足して `import tm_deck` し、`prs = tm_deck.new_presentation()` で 16:9 の白紙から作る。
4. 1枚目は `tm_deck.add_title_slide(prs, タイトル, サブタイトル, 注記)` で作る。文字は左半分だけに入り、右半分の中央にロゴが入る。右半分には何も足さない。
5. 2枚目以降は `slide, (left, top, width, height) = tm_deck.add_content_slide(prs, 見出し)` で作る。右上にロゴが入り、見出しはロゴの左まで。表・箇条書き・図は返ってきた範囲（left, top, width, height）の中にだけ置く。
6. 最後に `tm_deck.finalize(prs, ファイル名)` で保存する。ロゴが無い・ずれている・他の図形が重なっているときは例外になるので、位置や幅を直して作り直す。

## 守ること

- ロゴは同梱の画像だけを使う。縦横比を変えない、切り抜かない、色や効果を付けない、作り直さない。1枚に1個だけ置く。
- ロゴの上や周りに、色帯・背景・図形を重ねない（ロゴの画像は白地のため）。スライドの背景は白のままにする。
- ロゴ以外の装飾（帯・波模様・他社のロゴや社名の飾り）は足さない。
- 各スライドの下に「AI が資料から作成した下書きです。担当者が原本で確認してから共有してください。」を本文の範囲の中に入れる。
