# 保険 AI基盤ハンズオン（2026/12/15）

**「1件の照会に、契約データと約款の両方で答える」** — 代理店の担当者からの照会（1日自動車保険と海外旅行保険の個別契約照会）に答えるエージェントを、Snowflake の部品から組み立てるハンズオンです。後半（Part 7）では、同じ部品を使って、手書きの書類・メール・写真から事故報告書の下書きを作ります。最後（Part 8）に、代理店の実績を集計するエージェントを Semantic View → ＋Business Ontology → ＋Cortex Sense の3段階で育て、正答が増えることを比べます。

- 照会してくるのは代理店「安心保険サービス」（AG001）の担当者です。Part 0 で自分のユーザーをこの代理店の担当者として登録し、契約の表に代理店ごとの行アクセスポリシーを付けます。エージェントは、ログインした代理店の担当契約だけを照会します（担当外の契約は、あるかどうかも答えない）

- 参加者は Snowsight だけを使います（Part 0 は SQL ワークシートで SQL ファイル1つ、Part 1 以降は Snowflake Notebooks in Workspaces）
- データはすべて架空です。約款・請求書の記入例は損害保険会社の公開資料です
- 参加者は一人ずつ自分の Snowflake アカウントで、同じ手順で同じ環境を作ります
- 2026-11-24 に検証用アカウント（SFSEAPAC-AWS_US_OREGON_DEMO、AWS us-west-2）で Part 0〜5 とオプションの Part 6 を通して確認しました。Notebook の期待結果はこの検証の値です
- 2026-12-09 に、代理店シナリオへの変更と Part 8 を同じアカウントで確認しました（Part 8 の SQL の突き合わせは 1/7 → 3/7 → 7/7）。画面の手順は日本語の Snowsight で確かめ、画面の名前は日本語の表示に合わせています
- 2026-12-03 に、お客様のご要望（10/16）を受けて追加した Part 5 の評価（5-9〜5-12）と Part 7 の SQL を、同じアカウントで確認しました。Part 0〜5・7 の SQL セルを通しで流すと、すべて通り、約18分でした（Part 3 が約6分、Part 5 が約7分で、うち評価2回の待ちが約5分）。画面での操作（評価タブ、画面からの公開、CoWork での PowerPoint の作成）は、当日までに画面で確かめます（評価タブ・公開・CoWork への追加は 2026-12-09 に日本語の画面で確かめた。CoWork での PowerPoint の作成は未確認）

## 構成

| Part | 実行するファイル | 作るもの | 主な機能 |
|---|---|---|---|
| 0 | `setup/00_setup.sql`（SQL ファイル1つ） | ウェアハウス・DB・ステージ・架空データ、ステージに置いたファイル（AI 関数は呼ばない） | Git リポジトリのクローン、COPY FILES |
| 1 | `notebooks/01_part1_route.ipynb` | 問い合わせの区分・緊急度の判定と振り分けルール | Snowflake Decision |
| 2 | `notebooks/02_part2_documents.ipynb` | 請求書と事故写真の確認結果 | AI_EXTRACT（項目・表・scores）、AI_COMPLETE（画像）、Snowflake Decision |
| 3 | `notebooks/03_part3_yakkan.ipynb` | 改定箇所の一覧、商品と版で絞れる約款検索（本文と図の説明） | AI_PARSE_DOCUMENT（LAYOUT・AGENTIC）、AI_TRANSLATE、AI_COMPLETE、Cortex Search、AI_EXTRACT |
| 4 | `notebooks/04_part4_semantic.ipynb` | 適用約款の対応表、Semantic View、社内分析用のエージェント（画面で作る） | Semantic View、Cortex Agent（Semantic View をツールにして SQL を生成）、Agent Studio |
| 5 | `notebooks/05_part5_agent.ipynb` | 振り分け・担当契約だけの照会・版の照会のツール、スキル、エージェント（最小のエージェントは画面で作る）、評価データセットと評価の結果（2つの版の比較） | Cortex Agent、行アクセスポリシー、Snowflake CoWork、Cortex Agent evaluations |
| 7 | `notebooks/07_part7_accident_report.ipynb` | 手書きの見積書・事故状況報告書・メールの抽出結果、突き合わせの確認結果、事故報告書、社内向けのエージェント | AI_EXTRACT（スキャン PDF・.eml）、Snowflake Decision、AI_COMPLETE（構造化出力）、Cortex Agent（コード実行ツール）、Snowflake CoWork（文書の作成） |
| 8 | `notebooks/08_part8_context.ipynb` | 代理店の実績の Semantic View、Business Ontology の用語（画面と SQL）、Cortex Sense のコンテキスト、3段階のエージェント、評価と SQL の突き合わせ、訂正 | Semantic View、Business Ontology、Cortex Sense、Cortex Agent evaluations（BON・Sense は Private Preview） |
| 6（オプション） | `notebooks/06_option_gateway_mcp.ipynb` | エージェントを公開する MCP Server、外部 AI アプリ（Notebook）からの呼び出しとトレース | Snowflake-managed MCP Server、Cortex AI Gateway（AWS の商用リージョンのみ） |

## 手順

前提: ハンズオン用の Snowflake アカウント（AWS・Azure・GCP の商用リージョン）に ACCOUNTADMIN でログインできること。Snowflake Decision を使うため、アカウントの `CORTEX_ENABLED_CROSS_REGION` が `AWS_US`・`AWS_GLOBAL`・`ANY_REGION` のいずれかであること。設定されていなければ、SQL ワークシートで `ALTER ACCOUNT SET CORTEX_ENABLED_CROSS_REGION = 'AWS_US';` のように設定する（どの値を使うかは、データを処理してよいリージョンの方針で決める）。


**Part 0 環境の準備（SQL ファイル1つ）**

Part 0 では環境だけを用意します。約款の全文抽出など AI 関数を使う処理は、Part 1 以降で自分で実行します。

1. Snowsight の SQL ワークシートに `setup/00_setup.sql` の内容を貼り付け、上から順にすべて実行する（Run all。1〜2分）。Git 連携の API 統合・ウェアハウス・DB・ステージ・文書マスタ・架空データを作り、リポジトリの `data/` のファイルをステージに置いて、最後に件数を表示する（期待結果はファイルの 7. のコメント）

**Part 1 以降（Notebook）**

2. 左のメニューの **ワークスペース** を開き、上の **＋**（ワークスペースを作成）から **Gitワークスペース** を選び、このリポジトリの URL と、API 統合に `TM_HANDSON_GIT_API`（Part 0 で作ったもの）を入れる
3. `01`〜`05`、`07`、`08` の Notebook を順に開き、右上で Notebook のサービスに接続して、説明を読みながら1セルずつ実行する（`07` は `05` のあと、`08` は `07` のあと。`06` はオプション）。画面で作る手順は、Notebook の Markdown セルの手順に従い、貼り付けるテキストは `data/gui/` にある（同じものを作る SQL のセルも「（画面で作らない場合）」として残してある）（各節の SQL の前に「図解」のセルがある。Part ごとにまとめて読むときは `guide/` の HTML をダウンロードしてブラウザで開く）
4. （オプション）`06` では、6-3 のあとに Notebook のサービスに外部アクセス統合 `TM_HANDSON_SELF_API_EAI` を付けてから、6-4 以降を実行する

## ファイル

`setup/` はハンズオンで使う SQL です。`tools/` は教材（抽出済みデータ・Notebook・図解）を作り直すときのスクリプトで、ハンズオン中には実行しません。

| ファイル | 内容 |
|---|---|
| `setup/00_setup.sql` | Part 0 のすべて（SQL ワークシートで実行）: 1. ウェアハウス・DB・スキーマ、2. Git 連携の API 統合とリポジトリのクローン `SHARED.HANDSON_REPO`、3. ステージとファイル形式、4. 約款の文書マスタ、5. 架空データ、6. `data/` のファイル（文書・スキル・評価の設定・代わりの結果）を COPY FILES でステージに置く、7. 件数の確認 |
| `setup/05_procedures.sql`・`05_agent.sql`・`05_agent_bon.sql` | Part 5 のプロシージャとエージェント（Notebook の生成元） |
| `setup/07_procedures.sql`・`07_agent.sql` | Part 7 の事故報告書を返すプロシージャと、社内向けのエージェント（Notebook の生成元） |
| `setup/08_context.sql` | Part 8 の Semantic View・Business Ontology の用語・Cortex Sense のコンテキスト・3段階のエージェント・訂正（Notebook の生成元） |
| `setup/06_mcp_gateway.sql` | Part 6 の MCP Server・ロール・サービスユーザー・外部アクセス・（必要な場合）サービスユーザー専用のネットワークポリシー（Notebook の生成元） |
| `setup/99_cleanup.sql` | 片付け（CoWork からエージェントの登録を外し、Part 8 の Cortex Sense のコンテキストと Business Ontology のドメイン `agency_sales`、DB（Git リポジトリのクローンを含む）とウェアハウス、Part 6 のユーザー・ロール・外部アクセス・ネットワークポリシーを削除。API 統合 `TM_HANDSON_GIT_API` はワークスペースが使うため残す） |
| `tools/10_prebuild_yakkan_pages.sql` | 約款4冊（612ページ）の全文抽出。Part 3-1b で参加者も実行するが、時間が押したときの代わりとして結果を `data/prebuilt/` に置いてある（約5分）。Part 0 ではファイルをステージに置くだけで、表にするのは 3-1b を省略したときだけ |
| `tools/40_prebuild_yakkan_figures.sql` | 約款の図（AGENTIC モード、7ページ・13個）。Preview のため、当日使えないときの代わりとして結果を `data/prebuilt/` に置いてある |
| `tools/20_prebuild_yakkan_changes.sql` | 改定箇所の見本（原本で確かめた5ページ） |
| `tools/30_prebuild_glossary.sql` | 用語の定義の候補（53語）。Part 3-5b で参加者も実行するが、3-5 を省略したときの代わりとして結果を `data/prebuilt/` に置いてある |
| `tools/export_prebuilt.py` | 上の結果を `data/prebuilt/*.json` に書き出す（キーを指定するとそのファイルだけ） |
| `tools/make_claim_scan.py` | 請求書の記入例から1面1ページのスキャン PDF を作る |
| `tools/make_accident_docs.py` | Part 7 の架空の資料（手書き風のスキャン PDF 2つ、メール2通、白紙の様式、表示用の画像）を作る。Pillow と numpy、フォント Klee・Hiragino Sans（macOS）を使う |
| `tools/make_ir_excerpt.py` | 統合レポート2026 から Part 3-6 で使う2ページ（p.4・p.44）を抜き出す（mutool） |
| `tools/build_notebooks.py` | `notebooks/*.ipynb` を生成する（SQL を直したらここを直して再生成する）。図解セルは `guide_content.py` の文章から差し込む。02〜04 は別に手で直してあるため生成し直さない（`python tools/build_notebooks.py 1 5 6 7 8`） |
| `tools/patch_notebooks.py` | 02〜04 の Notebook に、代理店シナリオの文言・まず小さく試すセル・画面の手順を当てる（見出しでセルを探し、何度流しても同じ結果になる） |
| `tools/list_gui_shots.py` | 画面の手順のスクリーンショット（リポジトリの外の `../figures/gui-shots/`。講師のスライド用で、Notebook には埋め込まない）と、Notebook の手順の対応表 `index.md` を作る |
| `tools/sense_context.py` | Part 8 の Cortex Sense のコンテキストの取り込む範囲（scope.yaml）のひな形と、作り直す手順 |
| `tools/guide_content.py` | 図解セルと図解ガイドの文章の正本（各節の図・補足・SQL を実行したら見るところ） |
| `tools/build_figures.py` | 図の TikZ 原稿（`guide/figures/*.tex`）から、HTML 用の SVG と Notebook 用の PNG（`notebooks/figures/`）を作る。lualatex と pdftocairo が必要 |
| `tools/build_guides.py` | Part ごとの図解ガイド（`guide/*.html`）を作る |
| `tools/business_ontology.py` | Part 5-8（オプション）の用語集つきエージェントが使う Business Ontology のドメイン（`auto_inquiry`・`handson_sandbox`）を作り、ノード・関係・紐づけを承認まで行う（講師の準備用。すでにあるノードは作り直さない） |
| `tools/run_notebook_sql.py` | Notebook の SQL セル（と Part 0 の `setup/00_setup.sql`）を上から順に CLI で流し、通ることを確かめる |
| `tools/upload_workspace.py`・`sync_notebooks.py` | GitHub を使わずにリポジトリ一式（または Notebook だけ）を Snowsight のワークスペースへ送る（この方法では GitHub にリポジトリがないため、`00_setup.sql` の 2.・6. は通らない。`data/` は別の方法でステージに置く） |

## データ

| フォルダ | 中身 |
|---|---|
| `data/docs/` | 約款 PDF 4冊（1日自動車保険 2026年1月版・10月版、海外旅行保険 2024年4月版・2026年7月版）、海外旅行保険金請求書（元の PDF と1面1ページのスキャン）、事故写真（日時表示を書き換え、ナンバーを塗りつぶし済み）、保険グループ 統合レポート2026 の抜粋（p.4・p.44。出典 （公式サイト） 7 の架空の資料（手書き風の修理見積書・保険金請求書兼事故状況報告書のスキャン PDF、安心さんと修理工場のメール .eml） |
| `data/forms/` | Part 7 の白紙の様式（手で書いてスキャンし、`data/docs/` の同じ名前のファイルと差し替えられる） |
| `data/images/` | Notebook で表示する書類の画像（請求書のスキャン、Part 7 の資料） |
| `data/eval/` | 評価の設定ファイル（Part 5 の1回目 `eval_v1_baseline.yaml`・2回目 `eval_v2_fixed.yaml`、Part 8 の3段階 `eval_p8_sv.yaml`・`eval_p8_bon.yaml`・`eval_p8_sense.yaml`）。Part 0（`00_setup.sql`）でステージ `@tm_handson.app.eval_config` に置く |
| `data/context/` | Part 8 の営業推進部の集計ルール（`agency_reporting_rules.md`。テスト契約・取下げの扱い、月の数え方）。Part 0 でステージ `@tm_handson.sales.context_docs` に置き、Cortex Sense が読む |
| `data/gui/` | 画面の手順で貼り付けるテキスト（Part 2・3・4・5・8。Notebook の手順と、SQL のセルの定義と同じ文字列。生成時に一致を確かめる） |
| `data/prebuilt/` | 各 Part の抽出を省略したときの代わりの結果（1行1 JSON）。約款のページ（612行）と図（13個）、用語の候補（53語）（以上 Part 3）、事故写真の所見と確認結果の見本（Part 2-B）。改定箇所の見本（5行）は、Part 3-2c で原本で確かめた改定を確定するときに使う。Part 0 でステージ `@tm_handson.shared.prebuilt` に置き、表にするのは使う Part の中（3-1b・3-1d・3-5 を省略したときは貼り付ける SQL を用意。2-C・3-2c・7-1 はセルの中で読む） |
| `data/skills/` | エージェントのスキル。Part 5 の業務フロー（`individual-policy-inquiry/SKILL.md`）と、Part 7 の PowerPoint にロゴを入れるスキル（`accident-report-deck/`：SKILL.md・ロゴ画像・配置用の `tm_deck.py`） |
| `notebooks/figures/` | Notebook の図解セルが表示する図（PNG） |
| `guide/` | Part ごとの図解ガイド（HTML）と、図の原稿（`figures/*.tex`・`*.svg`）、デザインシステム（`design-system/`） |

## シナリオからの変更点（2026-11-24 の検証による）

- 参加者ごとにアカウントを配布するため、参加者ごとの DB（`tm_handson_nn`）は作らず、DB `TM_HANDSON` を1つ使う
- Part 1: 区分に `unclear`（用件不明）を足し、criteria を具体的にした。振り分けは「選んだ区分の confidence」ではなく「エージェントが答える区分（general＋individual）の確率の合計 < 0.6」で用件を確認する（confidence では、一般照会か個別照会かで迷うだけの質問まで止まったため）
- Part 2: 元の請求書 PDF（4面を1ページに縮小）では日付が正しく取れずスコアも低いため、1面1ページのスキャン PDF を追加し、両方を比べる演習にした。画像のモデルは `claude-sonnet-5-5`（2026-11-27 に `claude-sonnet-4-6` から変更。`openai-gpt-4.1` は legacy でエラー）
- Part 3: AI で取り出したテキストの比較では、OCR のゆらぎも差分に出る（1日自動車保険で24ページ）。改定箇所に `confirmed` 列を設け、原本で確かめたページだけをエージェントが使う
- Part 3（2026-11-27 追加）: AI_PARSE_DOCUMENT の AGENTIC モード（Preview）を組み込んだ。LAYOUT モードでは図が画像の参照（`![img-…]`）しか残らず、海外旅行保険の「上肢の3大関節」がどの関節かは「関節等の説明図」にしかない（約款本文が「別表1・注2の図に示すところによります」と書く）。画像の参照がある7ページだけを AGENTIC で読み、`image_type` で分けて diagram だけを日本語の「図の説明」にし、検索サービスに `chunk_type = 'figure'` として足した（3-1d・3-1e・3-4c）。Part 5 に図で答える会話テスト T10 を足した（2026-11-29 に通常版と用語集つき（5-8）の両方で確認）。検証では、約款のページでは AGENTIC でも本文は LAYOUT と同じで（統合レポートなどでは表の組み方が少し変わるページがあった）、図表として解析されるのは LAYOUT が画像として切り出す領域だけだった。要約は英語で返り、ラベルや種類は実行ごとに少し変わる。海外旅行保険あんしんガイドブックも検証したが、手順や電話番号の表は本文として取れ、図表として返るのは二次元コード・アイコン・イラストが中心だったため使わない。グラフの例として統合レポートの2ページを任意の 3-6 にした（値は推定で、棒のない年の値も返る）
- Part 5: エージェントは Business Ontology なし（CoWork・REST API でも同じに動く）を標準にし、Business Ontology 付きは別のエージェント（オプション）にした。`response` の指示に「法令の条番号は言い換えずに示す」を加えた
- Part 6（追加オプション）: Notebook を外部 AI アプリに見立て、モデルの推論を Cortex AI Gateway（`/v1/messages`、`claude-sonnet-4-6`）に通し、ツールとして MCP Server 経由で Part 5 のエージェントを呼ぶ。認証はサービスユーザーのキーペア JWT（Notebook のセッショントークンは MCP Server に使えない）。検証用アカウントでは、アカウントのネットワークポリシーが Notebook の送信元 IP（Snowflake の egress IP）を拒否したため、サービスユーザー専用のネットワークポリシーを足した。`openai-gpt-5-mini` はこのアカウントのクロスリージョン設定（AWS_GLOBAL）では使えない
- Part 0（2026-12-09 変更）: Notebook（`00_setup.ipynb`。Python で SQL ファイルを読んで実行し、ファイルを PUT していた）をやめ、SQL ファイル1つ（`setup/00_setup.sql`。旧 `00_git_setup.sql`・`01_setup.sql` を統合）を SQL ワークシートで実行する形にした。ファイルは Git リポジトリのクローンから COPY FILES でステージに置く。Part 0 は環境の準備だけにし、抽出済みの結果を表に読み込む処理は、使う Part に移した（3-1b・3-1d・3-5 は省略したときに貼り付ける SQL、2-C・7-1 はなければ読み込む、3-2c は改定箇所の見本を読み込む）。代わりの結果の JSON を読む SQL は 2026-12-09 に検証用アカウントで件数を確かめた（612・13・53・5・3・1行）。`00_setup.sql` の Git リポジトリのクローンと COPY FILES は、リポジトリを GitHub に置いてから確かめる（未検証）

## 代理店シナリオと Part 8 への変更（2026-12-09）

- 対話するのを、お客様（契約者）から代理店の担当者に変えた。代理店マスタ `CORE.AGENCIES`（AG001 安心保険サービス、AG002 みなと保険企画）と担当者 `CORE.AGENCY_USERS` を足し、Part 0 で `CURRENT_USER()` を AG001 に登録する。契約の表 `CORE.POLICIES` と代理店の実績の表 `SALES.CONTRACTS`・`SALES.CLAIMS` に、行アクセスポリシー `CORE.AGENCY_ROW_POLICY` を付けた。AG002 の契約 A1D-261125-0001 を1件足した
- Part 5: `get_policy_detail` の引数を証券番号だけにした（フリガナ・生年月日による本人確認をやめた）。ログインした代理店の担当契約のときだけ照会結果を返し、担当外の契約と存在しない契約は同じ `authorized: false` を返す。会話テスト T2 を「担当外の契約を尋ねる」にした。評価の中のツール呼び出しは、検証ではユーザー `SYSTEM` として動いたため、5-10a・8-5c で `SYSTEM` を AG001 の担当者として登録する（登録しないと担当契約も担当外になる。公式ドキュメントに書かれた仕様ではないため、この演習で評価を動かすための回避策として扱う。本番の評価は行アクセスポリシーに依存しないデータで行う）。2026-12-09 の検証で、所有者権限のプロシージャ・行アクセスポリシー・エージェント経由のツールでも、`CURRENT_USER()` は呼び出したユーザーになることを確かめた
- Part 1・2・6・7: 照会文・説明・外部アプリの SYSTEM プロンプト・メール（「代理店経由でお送りしました」）を代理店向けにした。Part 6 の MCP のサービスユーザーも AG001 の担当者として登録する
- Part 8 を新設した（`08_part8_context.ipynb`）。代理店の実績（`SALES.CONTRACTS`・`SALES.CLAIMS`）を集計するエージェントを、Semantic View だけ → ＋Business Ontology（ちょいのり保険・挙績・損害率）→ ＋Cortex Sense（集計ルールの文書・クエリ履歴）の3段階で作り、同じ7問を評価と SQL の突き合わせで比べる（検証では 1/7 → 3/7 → 7/7）。参加者は作成とビルドの開始まで、3段階の比較は講師のデモ。段階3は Semantic View の外の SQL も実行できる設定（experimental）が要り、画面にないため SQL で作る。Part 4 の 4-3（Business Ontology）は Part 8 に移した
- 各 Part に「まず小さく試す」セル（関数1つを最小の入力で試す）を足した
- 画面で作れるものは画面で作る手順にし、画面の名前を日本語の Snowsight の表示に合わせた（⑤）。画面で作る最小のエージェント（5-5a・8-2b）には、コード実行ツールが既定で入る
- 図（p2-overview・p4-placement・p4-sv・p5-overview・p5-verify・p5-eval・p6-overview・p6-trace、物語ガイドの全体図）を代理店向けにし、Part 8 の図（p8-overview・p8-roles）と図解ガイド（`guide/20261125-part8-context-guide.html`）を足した

## お客様のご要望（10/16）への対応（2026-12-03）

時間割（2026-12-09 改訂）は、導入12分・Part 0 5分・Part 1 15分・Part 2 25分・休憩10分・Part 3 25分・Part 4 12分・Part 5 35分・Part 7 20分・Part 8 16分・まとめ5分（180分）。Part 8 を入れるため、Part 4・5・7 を縮め、デモアプリの時間をなくした。画面の操作は SQL のセルより時間がかかるので、リハーサルで測ってから見直す（押したときは、画面の手順を講師のデモにするか、SQL のセルに戻す）。それ以前は、導入12分・Part 0 5分・Part 1 15分・Part 2 25分・休憩10分・Part 3 25分・Part 4 15分・Part 5 40分・Part 7 23分・デモ5分・まとめ5分（180分）。

- ①一連の流れ・②システム構成: 物語ガイドに「Snowflake の基本と、画面でできること」の節と、段階ごとの画面と設定の対応表を足した。Part 7 で、取り込み → 読み取り → 突き合わせ → 報告書 → 共有を1つの流れで通す
- ③評価・精度確認: Part 5 に 5-9〜5-12 を足した。会話テストを1往復の質問11問にして評価データセット（`APP.AGENT_EVAL_QUESTIONS`）にし、1回目（VERSION$1）を評価 → ジャッジの理由から、本人確認の要らない質問で証券番号などを尋ねていることを見つける（検証3回のうち2回は T1、1回は T7 で 0.67）→ Response instruction に1行足して公開（VERSION$2）→ 2回目を評価して比べる（以下は 2026-12-03 の、お客様が直接相談する想定での検証。代理店シナリオの 2026-12-09 の検証では、一般照会 T1・他の商品 T6・緊急の連絡 T7 で証券番号を尋ねるずれが出て、直した版で answer_correctness の平均が 0.85 → 0.94）。検証の1組目では T1 が 0.67 → 1.0、T3' が実行ごとの揺れで 1.0 → 0.67、answer_correctness の平均は 0.93 のまま。2組目では T7 の理由が「証券番号を尋ねる」から「人につなぐのが後回し」に変わり、平均は 0.93 → 0.97。1回の評価は2〜3分。最初に考えた「条番号の指示を外して戻す」題材は、外しても T3 の点が下がらず再現しなかったため使わない
- ④手書き・画像: Part 7 で、手書き風のスキャン PDF（文字データなし、表・チェック欄あり）とメール（.eml）を AI_EXTRACT で読む。AI_EXTRACT は日本語に対応し、手書きの読み取りも公式ドキュメントに書かれている。AI_PARSE_DOCUMENT の対応言語の一覧には日本語がないため、Part 7 では使わない
- ⑤GUI 操作: Part 5 の 5-10〜5-12 は Snowsight の画面で行う（SQL の代わりの手順も残した）。2026-12-09 に「画面で作れるものは画面で作る」方針にし、画面の手順と貼り付けるテキスト（`data/gui/`）を足した（2-2c ドキュメント処理プレイグラウンド、3-3c Cortex検索の詳細とプレイグラウンド、4-2a Cortexアナリストからワークスペースで Semantic View を開く、4-2c・5-5a・8-2b Agent Studio でエージェントを作る、5-7 CoWork への追加、5-10 評価、8-3b ビジネスオントロジーのノード）。画面の名前は日本語の Snowsight の表示。スクリーンショットは講師のスライド用に `../figures/gui-shots/` に置き、Notebook には埋め込まない
- ⑥事故報告書: Part 7 を新設した。事故写真の所見（Part 2-5）も使うため、2-5 の指示に「運転席から見た左右」を足した（足す前は損傷を「左前」と答え、Part 7 の判定が崩れた）。報告書は AI_COMPLETE の構造化出力で作り（`max_tokens` 8192 がないと出力が切れて NULL になる）、社内向けのエージェントから CoWork で PowerPoint にする
