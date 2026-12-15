# 保険 AI基盤ハンズオン

**「1件の照会に、契約データと約款の両方で答える」** — 代理店の担当者からの照会（1日自動車保険と海外旅行保険の個別契約照会）に答えるエージェントを、Snowflake の部品から組み立てるハンズオンです。最初（Part 1）に照会を振り分けて窓口のダッシュボードにし、最後（Part 8）に、代理店の実績を集計するエージェントを Semantic View → ＋Business Ontology → ＋Cortex Sense の3段階で育て、正答が増えることを比べます。オプションの Part 7 では、同じ部品を使って、手書きの書類・メール・写真から事故報告書の下書きと PowerPoint を作ります。

- 照会してくるのは代理店「安心保険サービス」（AG001）の担当者です。Part 0 で自分のユーザーをこの代理店の担当者として登録し、契約の表に代理店ごとの行アクセスポリシーを付けます。エージェントは、ログインした代理店の担当契約だけを照会します（担当外の契約は、あるかどうかも答えない）

- 参加者は Snowsight だけを使います（Part 0 は SQL ワークシートで SQL ファイル1つ、Part 1 以降は Snowflake Notebooks in Workspaces）
- データはすべて架空です。約款・請求書の記入例は損害保険会社の公開資料です
- 参加者は一人ずつ自分の Snowflake アカウントで、同じ手順で同じ環境を作ります
- 2026-11-24 に検証用アカウント（SFSEAPAC-AWS_US_OREGON_DEMO、AWS us-west-2）で Part 0〜5 とオプションの Part 6 を通して確認しました。Notebook の期待結果はこの検証の値です

## 構成

| Part | 実行するファイル | 作るもの | 主な機能 |
|---|---|---|---|
| 0 | `setup/00_setup.sql`（SQL ファイル1つ） | ウェアハウス・DB・ステージ・架空データ、ステージに置いたファイル（AI 関数は呼ばない） | Git リポジトリのクローン、COPY FILES |
| 1 | `notebooks/01_part1_route.ipynb` | 問い合わせの区分・緊急度の判定と振り分けルール、振り分け結果のビュー、照会トリアージボード（ダッシュボード。CoCo に頼んで作る） | Snowflake Decision、Snowflake Dashboards（Preview）、Cortex Code（Snowsight） |
| 2 | `notebooks/02_part2_documents.ipynb` | 請求書と事故写真の確認結果 | AI_EXTRACT（項目・表・scores）、AI_COMPLETE（画像）、Snowflake Decision |
| 3 | `notebooks/03_part3_yakkan.ipynb` | 改定箇所の一覧、商品と版で絞れる約款検索（本文と図の説明） | AI_PARSE_DOCUMENT（LAYOUT・AGENTIC）、AI_TRANSLATE、AI_COMPLETE、Cortex Search、AI_EXTRACT |
| 4 | `notebooks/04_part4_semantic.ipynb` | 適用約款の対応表、Semantic View、社内分析用のエージェント（画面で作る） | Semantic View、Cortex Agent（Semantic View をツールにして SQL を生成）、Agent Studio |
| 5 | `notebooks/05_part5_agent.ipynb` | 振り分け・担当契約だけの照会・版の照会のツール、スキル、エージェント（最小のエージェントは画面で作る）、評価データセットと評価の結果（2つの版の比較） | Cortex Agent、行アクセスポリシー、Snowflake CoWork、Cortex Agent evaluations |
| 8 | `notebooks/08_part8_context.ipynb` | 代理店の実績の Semantic View、Business Ontology の用語（画面と SQL）、Cortex Sense のコンテキスト、3段階のエージェント、評価と SQL の突き合わせ、訂正 | Semantic View、Business Ontology、Cortex Sense、Cortex Agent evaluations（BON・Sense は Private Preview） |
| 7（オプション） | `notebooks/07_option_accident_report.ipynb` | 手書きの見積書・事故状況報告書・メールの抽出結果、突き合わせの確認結果、事故報告書、社内向けのエージェント、PowerPoint | AI_EXTRACT（スキャン PDF・.eml）、Snowflake Decision、AI_COMPLETE（構造化出力）、Cortex Agent（コード実行ツール）、Snowflake CoWork（文書の作成） |
| 6（オプション） | `notebooks/06_option_gateway_mcp.ipynb` | エージェントを公開する MCP Server、外部 AI アプリ（Notebook）からの呼び出しとトレース | Snowflake-managed MCP Server、Cortex AI Gateway（AWS の商用リージョンのみ） |

## 手順

前提: ハンズオン用の Snowflake アカウント（AWS・Azure・GCP の商用リージョン）に ACCOUNTADMIN でログインできること。Snowflake Decision を使うため、アカウントの `CORTEX_ENABLED_CROSS_REGION` が `AWS_US`・`AWS_GLOBAL`・`ANY_REGION` のいずれかであること。設定されていなければ、SQL ワークシートで `ALTER ACCOUNT SET CORTEX_ENABLED_CROSS_REGION = 'AWS_US';` のように設定する（どの値を使うかは、データを処理してよいリージョンの方針で決める）。


**Part 0 環境の準備（SQL ファイル1つ）**

Part 0 では環境だけを用意します。約款の全文抽出など AI 関数を使う処理は、Part 1 以降で自分で実行します。

1. Snowsight の SQL ワークシートに `setup/00_setup.sql` の内容を貼り付け、上から順にすべて実行する（Run all。1〜2分）。ウェアハウス・DB・ステージ・文書マスタ・架空データを作り、最後に件数を表示する（期待結果はファイルの 7. のコメント）

   **GitHub 連携（`00_setup.sql` の 2. と 6.）の補足**

   このリポジトリの `data/` にある資料（約款 PDF・スキル・評価の設定・各 Part の代わりの結果など）は、自分で Snowflake アカウントにアップロードしません。`00_setup.sql` が、Snowflake から GitHub のリポジトリを直接読んで、ステージにコピーします。

   | 順 | `00_setup.sql` の箇所 | やること |
   |---|---|---|
   | 1 | 2. `CREATE API INTEGRATION tm_handson_git_api` | `https://github.com/sf-yitagaki/` への接続を、アカウントに許可する（このリポジトリは公開のため、ログインや認証情報は要りません） |
   | 2 | 2. `CREATE GIT REPOSITORY tm_handson.shared.handson_repo` と `ALTER GIT REPOSITORY ... FETCH` | このリポジトリの最新の内容を、Snowflake の中に「Git リポジトリのクローン」として取り込む |
   | 3 | 6. `COPY FILES INTO @ステージ FROM @tm_handson.shared.handson_repo/branches/main/data/...` | クローンの `data/` の各フォルダを、ステージ（`@tm_handson.shared.docs` など）にコピーする |

   - 実行に必要なのは、ACCOUNTADMIN のロールと、アカウントから GitHub（github.com）への通信ができることです。
   - 3 のコピーは、同じ名前のファイルを上書きします。リポジトリのファイルを差し替えたときは、`FETCH` と 6. をもう一度実行します。
   - 実行後、`SHOW GIT BRANCHES IN GIT REPOSITORY tm_handson.shared.handson_repo;` で `main` が出れば取り込めています。`LS @tm_handson.shared.docs;` でファイルが並べば、コピーも済んでいます。
   - エラーになったときは、まず 2. の API 統合が作られているか（`SHOW API INTEGRATIONS;`）、会社のネットワークが github.com への通信を止めていないかを確かめてください。
   - このリポジトリを自分のアカウントのリポジトリにコピーして使う場合は、2. の `API_ALLOWED_PREFIXES` と `ORIGIN` の URL を、自分のリポジトリに書き換えます（非公開のリポジトリは、ファイル内のコメントにある個人用アクセストークンのシークレットを使う設定に切り替える）。

**Part 1 以降（Notebook）**

2. 左のメニューの **ワークスペース** を開き、上の **＋**（ワークスペースを作成）から **Gitワークスペース** を選び、このリポジトリの URL と、API 統合に `TM_HANDSON_GIT_API`（Part 0 で作ったもの）を入れる
3. `01`〜`05`、`08` の Notebook を順に開き、右上で Notebook のサービスに接続して、説明を読みながら1セルずつ実行する（`06`・`07` はオプション。`07` は `04` まで終えていれば実行でき、`08` は `07` の成果物を使わない）。画面で作る手順は、Notebook の Markdown セルの手順に従い、貼り付けるテキストは Part ごとに `data/gui/p1.txt`〜`p8.txt` の1ファイルにまとめてある（手順の順に【見出し】を付けて並べてある）（同じものを作る SQL のセルも「（画面で作らない場合）」として残してある）（各節の SQL の前に「図解」のセルがある）
4. （オプション）`06` では、6-3 のあとに Notebook のサービスに外部アクセス統合 `TM_HANDSON_SELF_API_EAI` を付けてから、6-4 以降を実行する

## 試すときの注意点

- **エージェントを作り直すと、それまでの評価は読めなくなります。** 評価の実行は、評価した時点のエージェントに付きます。評価のあとに `CREATE OR REPLACE AGENT` のセル（5-5、8-2b・8-5a・8-5b）を実行し直すと、評価の結果を読むセル（5-10d・5-12d・8-5e）が `Run Object: 'p8_1_sv' does not exists for Object: 'AGENCY_SALES_AGENT_SV'` のようなエラーになります（2026-12-10 の検証）。作り直したら、評価をやり直してください。Part 8 は 8-5d2 から実行し直すと、8-5e が各エージェントの最新の実行を自動で選びます。5-11 のように版を足して直す場合（`ALTER AGENT`・`COMMIT`）は、それまでの実行は残ります
- **評価の前に、評価の実行ユーザー `SYSTEM` を代理店の担当者に登録します**（5-10a・8-5c）。評価ではツールが `SYSTEM` として動くため、登録しないと契約を照会する質問がすべて 0点になります。`SYSTEM` で動くことは公式ドキュメントに書かれた仕様ではなく、2026-12-09 の検証で見た振る舞いです
- **ACCOUNTADMIN でも、担当外の代理店の契約は見えません。** 行アクセスポリシーはロールではなくログインユーザー（`CURRENT_USER()`）で判定します。別の代理店（AG002）の契約 `A1D-261125-0001` を照会して `authorized: false` が返るのは、正しい結果です
- **抽出を省略したときは、代わりの結果を使います。** 3-1b・3-1d・3-5 などのセルの説明に、`@tm_handson.shared.prebuilt` の JSON から表を作る SQL があります。3-5（用語の定義）を飛ばした場合は、Part 4-3 の前にその SQL を実行します
- **Business Ontology と Cortex Sense は、すぐには効きません**（Part 8）。検索への反映は最大6時間、Cortex Sense のビルドは数時間かかることがあります。8-5d のセルはビルドの終わりだけを待ち（上限60分）、検索への反映は1回確かめて表示するだけで先へ進みます。反映がまだのときは、反映のあとに 8-5f を実行し直すと、段階2の用語の質問が直ります
- **ダッシュボード（Part 1-5）は、CoCo が作るたびに見た目が変わります。** Snowflake Dashboards は Preview です。うまくいかないときは、ワークスペースの完成版 `dashboards/inquiry_triage.dash` を開きます（1-4 のビュー `CORE.INQUIRY_ROUTES` を読むので、先に 1-4 までを実行しておく）。タイルのクエリは見る人の権限で動き、公開して共有するには `MANAGE ACCESS ON DASHBOARD ARTIFACTS` の権限が要ります

## ファイル

`setup/` はハンズオンで使う SQL です。参加者が SQL ワークシートで直接実行するのは、`00_setup.sql`（Part 0）と、終わったあとの片付けの `99_cleanup.sql` だけです。`05`〜`08` の SQL ファイルは Notebook の生成元で、同じ SQL が Notebook のセルに入っているため、直接実行する必要はありません（`tools/build_notebooks.py` が読むので、消さずに残します）。`tools/` は教材（抽出済みデータ・Notebook・図解）を作り直すときのスクリプトで、ハンズオン中には実行しません。

| ファイル | 内容 |
|---|---|
| `setup/00_setup.sql` | Part 0 のすべて（SQL ワークシートで実行）: 1. ウェアハウス・DB・スキーマ、2. Git 連携の API 統合とリポジトリのクローン `SHARED.HANDSON_REPO`、3. ステージとファイル形式、4. 約款の文書マスタ、5. 架空データ、6. `data/` のファイル（文書・スキル・評価の設定・代わりの結果）を COPY FILES でステージに置く、7. 件数の確認 |
| `setup/01_inquiry_routes.sql` | Part 1-4 の振り分け結果のビュー `CORE.INQUIRY_ROUTES`（1-5 のダッシュボードが読む。Notebook の生成元） |
| `setup/05_procedures.sql`・`05_agent.sql` | Part 5 のプロシージャとエージェント（Notebook の生成元） |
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
| `tools/build_dashboard.py` | Part 1-5 の完成版ダッシュボード `dashboards/inquiry_triage.dash` を作る（`--check <接続名>` で各タイルの SQL を流して確かめる）。.dash の書式は公開されていないため、Snowsight の CoCo が作った .dash と同じ形に合わせている |
| `tools/run_notebook_sql.py` | Notebook の SQL セル（と Part 0 の `setup/00_setup.sql`）を上から順に CLI で流し、通ることを確かめる |
| `tools/upload_workspace.py`・`sync_notebooks.py` | GitHub を使わずにリポジトリ一式（または Notebook だけ）を Snowsight のワークスペースへ送る（この方法では GitHub にリポジトリがないため、`00_setup.sql` の 2.・6. は通らない。`data/` は別の方法でステージに置く） |

## データ

| フォルダ | 中身 |
|---|---|
| `data/docs/` | 約款 PDF 4冊（1日自動車保険 2026年1月版・10月版、海外旅行保険 2024年4月版・2026年7月版）、海外旅行保険金請求書（元の PDF と1面1ページのスキャン）、事故写真（日時表示を書き換え、ナンバーを塗りつぶし済み）、保険グループ 統合レポート2026 の抜粋（p.4・p.44。出典 保険グループの公式サイトの統合レポート）、Part 7 の架空の資料（手書き風の修理見積書・保険金請求書兼事故状況報告書のスキャン PDF、安心さんと修理工場のメール .eml） |
| `data/forms/` | Part 7 の白紙の様式（手で書いてスキャンし、`data/docs/` の同じ名前のファイルと差し替えられる） |
| `data/images/` | Notebook で表示する書類の画像（請求書のスキャン、Part 7 の資料） |
| `data/eval/` | 評価の設定ファイル（Part 5 の1回目 `eval_v1_baseline.yaml`・2回目 `eval_v2_fixed.yaml`、Part 8 の3段階 `eval_p8_sv.yaml`・`eval_p8_bon.yaml`・`eval_p8_sense.yaml`）。Part 0（`00_setup.sql`）でステージ `@tm_handson.app.eval_config` に置く |
| `data/context/` | Part 8 の営業推進部の集計ルール（`agency_reporting_rules.md`。テスト契約・取下げの扱い、月の数え方）。Part 0 でステージ `@tm_handson.sales.context_docs` に置き、Cortex Sense が読む |
| `data/gui/` | 画面の手順で貼り付けるテキスト。Part ごとに1ファイル（`p1.txt`・`p2.txt`・`p3.txt`・`p4.txt`・`p5.txt`・`p8.txt`）で、【見出し】の次の行から次の見出しの前までが1つの欄。Notebook の手順と、SQL のセルの定義と同じ文字列（生成時に一致を確かめる） |
| `dashboards/` | Part 1-5 の完成版ダッシュボード（`inquiry_triage.dash`。`tools/build_dashboard.py` で作る）。ワークスペースで開くと、ビュー `CORE.INQUIRY_ROUTES` を読んで表示する |
| `data/prebuilt/` | 各 Part の抽出を省略したときの代わりの結果（1行1 JSON）。約款のページ（612行）と図（13個）、用語の候補（53語）（以上 Part 3）、事故写真の所見と確認結果の見本（Part 2-B）。改定箇所の見本（5行）は、Part 3-2c で原本で確かめた改定を確定するときに使う。Part 0 でステージ `@tm_handson.shared.prebuilt` に置き、表にするのは使う Part の中（3-1b・3-1d・3-5 を省略したときは貼り付ける SQL を用意。2-C・3-2c・7-1 はセルの中で読む） |
| `data/skills/` | エージェントのスキル。Part 5 の業務フロー（`individual-policy-inquiry/SKILL.md`）と、Part 7 の PowerPoint にロゴを入れるスキル（`accident-report-deck/`：SKILL.md・ロゴ画像・配置用の `tm_deck.py`） |
| `notebooks/figures/` | Notebook の図解セルが表示する図（PNG） |
| `guide/` | Part ごとの図解ガイド（HTML）と、図の原稿（`figures/*.tex`・`*.svg`）、デザインシステム（`design-system/`） |
