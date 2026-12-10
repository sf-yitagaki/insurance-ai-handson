"""手で直されている Notebook（02〜04）に、代理店シナリオの文言・理解を深めるセル・画面の手順を当てる

build_notebooks.py で 02〜04 を生成し直すと別作業の変更が消えるため、02〜04 はこのスクリプトで直接直す。
見出し（metadata の title / name）でセルを探し、同じ内容がすでにあれば何もしない（何度流しても同じ結果になる）。
画面の手順のスクリーンショットは Notebook に埋め込まない（講師のスライドで使う。対応は tools/list_gui_shots.py）。

使い方: python tools/patch_notebooks.py
"""
import json
import re
import uuid
from pathlib import Path

from build_notebooks import CONTEXT, NB_DIR, gui_text, paste, shot

# ---------------------------------------------------------------------------
# 部品
# ---------------------------------------------------------------------------


def load(name: str) -> dict:
    return json.loads((NB_DIR / name).read_text(encoding="utf-8"))


def save(name: str, nb: dict) -> None:
    (NB_DIR / name).write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(name, len(nb["cells"]), "cells")


def title_of(cell: dict) -> str:
    m = cell.get("metadata", {})
    return m.get("title") or m.get("name") or ""


def src(cell: dict) -> str:
    s = cell["source"]
    return s if isinstance(s, str) else "".join(s)


def find(nb: dict, title: str) -> int:
    hits = [i for i, c in enumerate(nb["cells"]) if title_of(c) == title]
    assert len(hits) == 1, f"見出し「{title}」のセルが {len(hits)} 個"
    return hits[0]


def md(title: str, text: str) -> dict:
    return {"cell_type": "markdown", "id": str(uuid.uuid4()),
            "metadata": {"collapsed": False, "codeCollapsed": True, "title": title},
            "source": re.sub(r"\n{3,}", "\n\n", text.strip("\n"))}   # 画像を埋め込まない shot() の跡の空行を詰める


def sql(title: str, var: str, code: str) -> dict:
    return {"cell_type": "code", "id": str(uuid.uuid4()), "execution_count": None, "outputs": [],
            "metadata": {"language": "sql", "resultVariableName": var, "title": title},
            "source": f"%%sql -r {var}\n" + code.strip("\n")}


def replace(nb: dict, title: str, old: str, new: str) -> None:
    """セルの文章の一部を置き換える。すでに置き換え済みなら何もしない"""
    c = nb["cells"][find(nb, title)]
    s = src(c)
    if new in s and old not in s:
        return
    assert s.count(old) == 1, f"「{title}」に置き換える元の文が {s.count(old)} 個: {old[:40]}"
    c["source"] = s.replace(old, new)


def set_source(nb: dict, title: str, text: str) -> None:
    nb["cells"][find(nb, title)]["source"] = text.strip("\n")


def set_title(nb: dict, old: str, new: str) -> None:
    if any(title_of(c) == new for c in nb["cells"]):
        return
    m = nb["cells"][find(nb, old)]["metadata"]
    m["title"] = new
    if "name" in m:
        m["name"] = new


def upsert_after(nb: dict, anchor: str, cells: list[dict]) -> None:
    """anchor の後ろにセルを入れる。同じ見出しのセルがあれば、中身だけを入れ替える（画像の差し込みに使う）"""
    pos = find(nb, anchor)
    for cell in cells:
        t = title_of(cell)
        hit = [i for i, c in enumerate(nb["cells"]) if title_of(c) == t]
        if hit:
            nb["cells"][hit[0]]["source"] = cell["source"]
            pos = hit[0]
        else:
            nb["cells"].insert(pos + 1, cell)
            pos += 1


def remove(nb: dict, title: str) -> None:
    nb["cells"] = [c for c in nb["cells"] if title_of(c) != title]


# ---------------------------------------------------------------------------
# Part 2
# ---------------------------------------------------------------------------


def part2() -> None:
    nb = load("02_part2_documents.ipynb")
    replace(nb, "Part 2 届いた書類を読む",
            "安心さんから届いた2つの書類（海外旅行保険金請求書、1日自動車保険の事故写真）を読み、契約データと突き合わせて「要確認」を見つけます。結果は1つの確認結果テーブル（`CLAIM_DOC_CHECKS`）にまとめ、Part 5 でエージェントがお客様に返します。",
            "お客様の安心さんから、代理店（安心保険サービス）経由で届いた2つの書類（海外旅行保険金請求書、1日自動車保険の事故写真）を読み、契約データと突き合わせて「要確認」を見つけます。結果は1つの確認結果テーブル（`CLAIM_DOC_CHECKS`）にまとめ、Part 5 でエージェントが代理店からの照会（「書類は届いていますか？不備はありますか？」）に返します。")

    # 理解を深めるセル: AI_EXTRACT を1項目だけ
    upsert_after(nb, "2-2 スキャンした請求書を表示する", [
        md("2-2 まず小さく試す", """
### まず小さく試す（AI_EXTRACT に1項目だけ）

12項目をまとめて取り出す前に、**1つのファイルから1つの項目**だけを取り出して、結果の形を見ます。`responseFormat` には「項目名: 質問文」を書きます。
"""),
        sql("2-2 1項目だけ取り出す", "df_101", CONTEXT + """
-- スキャン PDF の1ページ目（index 0）から、請求者の氏名だけを取り出す
SELECT AI_EXTRACT(
  file => FL_FILTER_PAGES(TO_FILE('@tm_handson.shared.docs', 'overseas_claim_scan.pdf'), [{'start': 0, 'end': 1}]),
  responseFormat => {'claimant_name': '保険金請求者の氏名（漢字）'}
) AS extracted;

-- 同じ1項目に scores => TRUE を足すと、確からしさ（0〜1）が scoring に入る
SELECT AI_EXTRACT(
  file => FL_FILTER_PAGES(TO_FILE('@tm_handson.shared.docs', 'overseas_claim_scan.pdf'), [{'start': 0, 'end': 1}]),
  responseFormat => {'claimant_name': '保険金請求者の氏名（漢字）'},
  scores => TRUE
) AS extracted_with_score;
"""),
        md("2-2 1項目の確認ポイント", """
**確認ポイント**: 1つ目は `{"response": {"claimant_name": "..."}}`、2つ目はそれに `scoring` が加わった形です（2026-12-09 の検証: 「安心 太郎」、score 0.92）。項目を増やすと、`response` のキーが増えるだけです。次の 2-2a・2-2b では、この形のまま12項目を取り出します。
"""),
    ])

    # 画面: Document Processing Playground（貼り付けるテキストつき）
    replace(nb, "2-2b の確認ポイント",
            "> **画面でも試せる**:\n> \n> Snowsight の **AI & ML » AI Studio** にある **Document Processing Playground** では、"
            "ステージの書類（最大10件）を選んで、AI_EXTRACT の項目・リスト・表の取り出しと、AI_PARSE_DOCUMENT の結果（LAYOUT は Markdown タブ、OCR は Text タブ）を"
            "画面で確かめられます。試した内容は **Open in Workspaces** で SQL のコードにできます（公式ドキュメント）。",
            "> **画面でも試せる（次の「2-2c 画面で試す」）**:\n> \n> Snowsight の **AI » その他のツール** にある **ドキュメント処理プレイグラウンド** では、"
            "ステージの書類（最大10件）を選んで、AI_EXTRACT の項目・リスト・表の取り出しと、AI_PARSE_DOCUMENT の結果（LAYOUT は **Markdown** タブ、OCR は **テキスト** タブ）を"
            "画面で確かめられます。試した内容は **ワークスペースで開く** で SQL のコードにできます（公式ドキュメント）。")
    upsert_after(nb, "2-2b の確認ポイント", [
        md("2-2c 画面で試す（ドキュメント処理プレイグラウンド）", f"""
### 2-2c 画面で試す（ドキュメント処理プレイグラウンド・任意）

1. 左のメニューで **AI » その他のツール** を開き、**ドキュメント処理プレイグラウンド** の **開く** を選ぶ
2. **ステージから追加** を選ぶ。**データソースを選択** で、データベース `TM_HANDSON`・スキーマ `SHARED`・ステージ `DOCS` を選ぶ
3. **ファイルを選択** で、**ファイルを検索...** に `overseas_claim_scan` と入れて絞り込み、ファイル名の左のチェックを付ける。**ウェアハウス** に `HANDSON_WH` を選び、**プレイグラウンドを開く** を選ぶ
4. **抽出** タブの下の入力欄で **質問する** が選ばれていることを確かめ、次の **キー** と **質問** を貼り付けて **プロンプトを追加** を選ぶ。2つ目のキーと質問も同じように足す
{paste("キー（1つ目）", "p2/playground_key_1.txt")}
{paste("質問（1つ目）", "p2/playground_question_1.txt")}
{paste("キー（2つ目）", "p2/playground_key_2.txt")}
{paste("質問（2つ目）", "p2/playground_question_2.txt")}
{shot("p2-2c-1", "抽出タブでキーと質問を入れたところ（右に書類が表示される）")}
{shot("p2-2c-2", "取り出した結果（claimant_name に「安心 太郎」）")}
5. 結果を確かめたら、右上の **ワークスペースで開く** を選ぶと、同じ取り出しの SQL がワークスペースに開きます（ステージから入れた書類のときだけ）。**コードスニペット** でも SQL を見られます

> ほかのタブ: **Markdown** は AI_PARSE_DOCUMENT の LAYOUT、**テキスト** は OCR の結果です。入力欄の **リスト**・**テーブルを抽出** で、リストや表の形でも取り出せます。

> 画面で項目と質問文を決め、SQL にして一括で流す、という使い分けができます。このハンズオンでは、2-2b の SQL の結果を使って先に進みます。
"""),
    ])

    # 理解を深めるセル: AI_COMPLETE に写真と一言だけ
    upsert_after(nb, "2-5 事故写真を表示する", [
        md("2-5 まず小さく試す", """
### まず小さく試す（AI_COMPLETE に写真と短い質問）

`AI_COMPLETE` は、`PROMPT('…{0}…', TO_FILE(...))` の形で、文章の中に画像を差し込んで渡せます。まず短い質問で、何が返るかを見ます。
"""),
        sql("2-5 写真に短い質問をする", "df_102", CONTEXT + """
SELECT AI_COMPLETE(
  'claude-sonnet-5-5',
  PROMPT('この写真{0}に写っているものを、日本語で1文で答えてください。', TO_FILE('@tm_handson.shared.docs', 'accident_photo.jpg'))
) AS answer;
"""),
        md("2-5 短い質問の確認ポイント", """
**確認ポイント**: 車と損傷の様子を1文で答えます。答えは文章（文字列）で、実行ごとに言い回しが変わります。次の 2-5 では、指示を具体的にして（部位と程度、左右の決め方、読み取れない点は「不明」）、表に保存します。
"""),
    ])
    save("02_part2_documents.ipynb", nb)


# ---------------------------------------------------------------------------
# Part 3
# ---------------------------------------------------------------------------


def part3() -> None:
    nb = load("03_part3_yakkan.ipynb")
    replace(nb, "3-4 の説明",
            "Snowsight の **AI & ML » Cortex Search » Create** から画面でも作れます。"
            "テーブルを選び、検索する列（`chunk`）・結果に返す列・絞り込みに使う列（`version_id`、`product_code`、`chunk_type`）・更新の間隔（Target lag）を",
            "Snowsight の **AI » 検索** の右上の **作成** から画面でも作れます。"
            "テーブルを選び、検索する列（`chunk`）・結果に返す列・絞り込みに使う列（`version_id`、`product_code`、`chunk_type`）・更新の間隔（ターゲットラグ）を")
    # 用語の定義の行き先（Business Ontology は Part 8 に移した）
    replace(nb, "3-4 の確認ポイント",
            "1語1行のテーブル `KNOWLEDGE.GLOSSARY_CANDIDATES` にします。Part 4-3 の Business Ontology で、用語の正式な定義として使います。",
            "1語1行のテーブル `KNOWLEDGE.GLOSSARY_CANDIDATES` にします。Part 4-3（参考）で中身を見ます。業務用語の正式な定義を Business Ontology に登録する流れは Part 8 で体験します（Part 5-8 のオプションのエージェントが使う用語集は、講師がこの結果から用意しています）。")
    replace(nb, "Part 3 のまとめ", "`GLOSSARY_CANDIDATES`（用語の定義の候補）→ Part 4-3 で使う",
            "`GLOSSARY_CANDIDATES`（用語の定義の候補）→ Part 4-3（参考）で見る")
    # 理解を深めるセル: AI_TRANSLATE を1文だけ
    upsert_after(nb, "3-1e 図を種類で数える", [
        sql("3-1e まず小さく試す（AI_TRANSLATE に1文）", "df_103", CONTEXT + """
-- AGENTIC の図の要約は英語で返る。日本語にする前に、1文だけ訳して結果の形を見る（第2引数は元の言語。'' で自動判定）
SELECT AI_TRANSLATE('Diagram of upper-limb joints: shoulder joint, elbow joint and wrist joint.', '', 'ja') AS translated;
"""),
    ])
    # 理解を深めるセル: SPLIT_TEXT_RECURSIVE_CHARACTER を短い文で
    upsert_after(nb, "図解 3-3", [
        sql("3-3 まず小さく試す（チャンク化）", "df_104", CONTEXT + """
-- 長い文章を、決まった長さ（chunk_size）で、重なり（overlap）を付けて分ける。数を小さくして、分かれ方を見る
SELECT c.index, c.value::STRING AS chunk
FROM LATERAL FLATTEN(input => SNOWFLAKE.CORTEX.SPLIT_TEXT_RECURSIVE_CHARACTER(
  '# 第1条（用語の定義）\\n\\n法律相談とは、弁護士・司法書士・行政書士が行う相談をいいます。\\n\\n# 第2条（保険金を支払う場合）\\n\\n当会社は、事故について保険金を支払います。',
  'markdown', 60, 10)) c;
"""),
        md("3-3 チャンク化の確認ポイント", """
**確認ポイント**: 見出し（`#`）や段落の切れ目で、60文字以内のチャンクに分かれます。次の 3-3 では、約款のページを 1500文字・重なり 200文字で分け、先頭に出典（版・表記ページ）を書き込みます。
"""),
    ])
    # 理解を深めるセル: SEARCH_PREVIEW をフィルタなしで
    upsert_after(nb, "図解 3-4", [
        sql("3-4 まず小さく試す（フィルタなしで検索）", "df_105", CONTEXT + """
-- まずフィルタなしで検索する。4冊（2商品 × 2版）の条文が混ざって返る
SELECT r.value:version_id::STRING AS version_id, r.value:pdf_page::INT AS pdf_page, LEFT(r.value:chunk::STRING, 80) AS chunk_head
FROM TABLE(FLATTEN(input => PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'tm_handson.knowledge.yakkan_search',
  '{"query": "法律相談の定義 行政書士が行う相談", "columns": ["chunk", "version_id", "pdf_page"], "limit": 5}'
)):results)) r;
"""),
        md("3-4 フィルタなしの確認ポイント", """
**確認ポイント**: `version_id` に ICHI_AUTO_2601 と ICHI_AUTO_2610 が混ざります。どちらの版の条文かを、エージェントが取り違えるおそれがあります。次の 3-4 では、`filter` で版を1つに絞ります。
"""),
    ])
    # 画面: 作った検索サービスを画面で開いて確かめる
    upsert_after(nb, "3-3b 検索サービスを作る", [
        md("3-3c 画面で確かめる", f"""
### 3-3c 作った検索サービスを画面で確かめる

1. 左のメニューで **AI » 検索** を開き（画面の名前は「Cortex検索」）、一覧の `YAKKAN_SEARCH`（データベース TM_HANDSON・スキーマ KNOWLEDGE）を選ぶ。一覧が長いときは、右上の **検索** 欄で絞り込む
2. **検索サービス** タブで、**ベーステーブル** の検索可能な列（`CHUNK`）と属性の列（`VERSION_ID`・`PRODUCT_CODE`・`CHUNK_TYPE`）、右の **サービス詳細** のウェアハウス・ターゲットラグ・埋め込みモデル（`snowflake-arctic-embed-l-v2.0`）が、3-3b の SQL と同じになっていることを見る
{shot("p3-3c-1", "Cortex検索の詳細画面（検索サービス タブ）")}
3. 右上の **プレイグラウンド** を選び、検索欄に次の文を貼り付けて検索する。右の **設定** の **フィルター** で **条件を追加** を選ぶと、`VERSION_ID` などで絞り込めます（3-4 と同じことを画面で試せる）
{paste("検索する文", "p3/search_query.txt")}
{shot("p3-3c-2", "プレイグラウンドで検索したところ（右の設定で、制限・列・フィルターを変えられる）")}
> 一覧の右上の **作成** から、画面でも同じサービスを作れます。このハンズオンでは、埋め込みモデルと元のデータ（版の情報つきのチャンク）を 3-3b の SQL でそろえて作ります。埋め込みモデルが変わると、3-4c の検索の順位が検証の値と変わります。
"""),
    ])
    save("03_part3_yakkan.ipynb", nb)


# ---------------------------------------------------------------------------
# Part 4
# ---------------------------------------------------------------------------


def part4() -> None:
    nb = load("04_part4_semantic.ipynb")
    # 画面に貼るテキストが、4-2c の SQL のエージェント定義と食い違っていないことを確かめる
    agent_sql = next(src(c) for c in nb["cells"] if "CREATE OR REPLACE AGENT tm_handson.core.policy_analytics_agent" in src(c))
    for rel in ["p4/agent_tool_description.txt", "p4/agent_response.txt"]:
        assert gui_text(rel) in agent_sql, f"{rel} が 04 の 4-2c と一致しない"
    for line in gui_text("p4/agent_orchestration.txt").splitlines():
        assert line in agent_sql, f"p4/agent_orchestration.txt の「{line[:20]}」が 04 の 4-2c と一致しない"
    replace(nb, "Part 4 データに意味を与える",
            "# Part 4 データに意味を与える（Semantic View。Business Ontology はオプション）",
            "# Part 4 データに意味を与える（Semantic View。Business Ontology は Part 8）")
    replace(nb, "Part 4 データに意味を与える",
            "エージェントが「あなたの補償は AC04 です」と答えても、お客様には伝わりません。",
            "エージェントが代理店に「補償は AC04 です」と答えても、代理店にもお客様にも伝わりません。")
    replace(nb, "Part 4 データに意味を与える",
            "| 業務用語の正式な定義・同義語 | Business Ontology（オプション） |",
            "| 業務用語の正式な定義・同義語 | Business Ontology（Part 8 で体験） |")
    replace(nb, "図解 全体像", "そのままではお客様に伝わりません。", "そのままでは代理店にもお客様にも伝わりません。")

    # 理解を深めるセル: Semantic View を小さく問い合わせる・中身を見る
    upsert_after(nb, "4-2 Semantic View を作る", [
        md("4-2a まず小さく試す", """
### 4-2a まず小さく試す（Semantic View の中身と、メトリクス1つ）

作った Semantic View を、`DESCRIBE` で中身を見てから、メトリクスを1つだけ聞きます。次の 4-2b でディメンションを足します。
"""),
        sql("4-2a Semantic View の中身を見る", "df_106", CONTEXT + """
-- 表・関係・ディメンション・メトリクス・同義語が1行ずつ並ぶ
DESCRIBE SEMANTIC VIEW tm_handson.core.policy_service_sv;
"""),
        sql("4-2a メトリクスを1つだけ聞く", "df_107", CONTEXT + """
-- ディメンションなしで、メトリクスだけ（全体の契約件数）
SELECT * FROM SEMANTIC_VIEW(tm_handson.core.policy_service_sv METRICS policies.policy_count);
"""),
        md("4-2a の確認ポイント", f"""
**確認ポイント**: DESCRIBE に `SYNONYMS`（同義語）や `AI_SQL_GENERATION` の行がある。契約件数は 4（Part 0 で自分を代理店 AG001 の担当者として登録したため、行アクセスポリシーで AG001 の4契約だけが見える）。

**画面で見る**:

1. 左のメニューで **AI » アナリスト** を開く（画面の名前は「Cortexアナリスト」）。**セマンティックビュー** タブの **データベースが選択されていません** を選び、データベース `TM_HANDSON`・スキーマ `CORE` を選ぶ
{shot("p4-2a-1", "Cortexアナリストのセマンティックビューの一覧")}
2. `POLICY_SERVICE_SV` を選ぶと **ワークスペースでセマンティックビューを開く** が出る。**宛先ワークスペース** は **自分のワークスペース** のまま **開く** を選ぶ
{shot("p4-2a-2", "ワークスペースでセマンティックビューを開く")}
3. ワークスペースに `POLICY_SERVICE_SV.sv.yaml` が開く。**ビジュアル**（表・ディメンション・メトリクス・同義語の一覧）、**YAML**（定義そのもの）、**ダイアグラム**（表のつながり）を切り替えて見る。右の **プレイグラウンド** では日本語で質問でき、**評価**・**提案** もここから使えます
{shot("p4-2a-3", "ワークスペースで開いた Semantic View（ビジュアル）")}
> 画面の「ワークスペースはセマンティックビューの新しいホームです」のとおり、Semantic View の編集はワークスペースで行います。このハンズオンでは見るだけにし、ワークスペースで編集・反映（デプロイ）はしません（4-2 の SQL の定義と食い違うため）。開いたときにできた `.sv.yaml` は、自分のワークスペースに残ります（消してもかまいません）。
"""),
    ])

    # 画面: 社内分析用のエージェントを画面で作る
    replace(nb, "4-2c 社内分析用のエージェント",
            "- このエージェントは**社内の分析用**です。Semantic View がつなぐ全契約を集計できるため、Part 5 のお客様対応エージェントとは分けます",
            "- このエージェントは**社内の分析用**です。Semantic View がつなぐ契約を自由に集計できるため、Part 5 の代理店からの照会に答えるエージェントとは分けます")
    upsert_after(nb, "4-2c 社内分析用のエージェント", [
        md("4-2c 画面でエージェントを作る", f"""
### 4-2c 画面でエージェントを作る

1. 左のメニューで **AI » Agent Studio** を開き、右上の **エージェントを作成** を選ぶ
2. **データベースとスキーマ** の一覧で `TM_HANDSON` を選び、右に出るスキーマの一覧で `CORE` を選ぶ（一覧は Esc で閉じる）。次の2つを貼り付けて **エージェントを作成** を選ぶ（**表示名** にはオブジェクト名が自動で入るので、消してから貼り付ける）
{paste("エージェントオブジェクト名", "p4/agent_object_name.txt")}
{paste("表示名", "p4/agent_display_name.txt")}
{shot("p4-2c-1", "エージェントを作成の画面")}
3. 作成後の画面で **構成** タブを開き、**ツール** を選ぶ。「構造化データのクエリ」の **セマンティックビューを追加 » セマンティックモデルを追加** を選ぶ。「ツールを追加：Cortexアナリスト」の画面で、データベース `TM_HANDSON`・スキーマ `CORE` の `POLICY_SERVICE_SV` を選び、次の2つを貼り付ける。**ウェアハウス** は **カスタム** で `HANDSON_WH`、**クエリタイムアウト** に `60` を入れて **追加** を選ぶ
{paste("名前", "p4/agent_tool_name.txt")}
{paste("説明", "p4/agent_tool_description.txt")}
{shot("p4-2c-2", "セマンティックビューのツールを足したあとのツールの画面")}
4. **手順** を選び、次の2つを貼り付けて、右上の **保存** を選ぶ
{paste("オーケストレーション手順", "p4/agent_orchestration.txt")}
{paste("応答手順", "p4/agent_response.txt")}
{shot("p4-2c-3", "手順（オーケストレーション手順・応答手順）の画面")}
5. 右上の **公開** を選ぶ（**保存** は下書きの保存。SQL（DATA_AGENT_RUN）から使うのは公開した版）

> 画面で作ると、コード実行ツール（code_execution）が既定で入ります。このままで構いません（SQL で作る場合は入れていません）。

画面で作らない場合は、次の「（画面で作らない場合）」のセルを実行します。画面で作った場合は実行しません。
"""),
    ])
    set_title(nb, "4-2c 社内分析用のエージェントを作る", "4-2c （画面で作らない場合）社内分析用のエージェントを SQL で作る")
    replace(nb, "4-2c （画面で作らない場合）社内分析用のエージェントを SQL で作る",
            "-- Semantic View だけをツールに持つ、社内の分析用エージェント（お客様対応の Part 5 のエージェントとは分ける）",
            "-- Semantic View だけをツールに持つ、社内の分析用エージェント（代理店からの照会に答える Part 5 のエージェントとは分ける）")
    replace(nb, "4-2d エージェントに質問する",
            "Snowsight で試す場合は、左のメニューで **AI & ML » Agents** を開き、`契約分析（社内用）`（POLICY_ANALYTICS_AGENT）の playground で次の3つを質問します。各回答の下の「思考の過程」で、作られた SQL を確かめられます。",
            "Snowsight で試す場合は、左のメニューで **AI » Agent Studio** を開き、`契約分析（社内用）`（POLICY_ANALYTICS_AGENT）の **プレビュー** タブで次の3つを質問します。回答の **トレースを表示** で、作られた SQL を確かめられます。")
    upsert_after(nb, "4-2c （画面で作らない場合）社内分析用のエージェントを SQL で作る", [
        sql("4-2c2 画面と SQL のどちらで作っても、同じ設定になったことを確かめる", "df_108", CONTEXT + """
DESCRIBE AGENT tm_handson.core.policy_analytics_agent;
"""),
    ])

    # 4-3 は Part 8 へ
    set_title(nb, "4-3 Business Ontology", "4-3 業務用語の正式な定義")
    set_source(nb, "4-3 業務用語の正式な定義", """
**期待結果（2026-11-26 の検証）**: `content` の中の `system_execute_sql` に、エージェントが作った SQL（入金と事故を契約でつなぎ、日時を比べる）が入っている。回答に CL-2611-0002（事故 11:30、入金 12:10）が出て、約款での判断は対象外と伝える。

このエージェントは**社内の分析用**で、Part 5 の代理店からの照会に答えるエージェントには Semantic View をつなぎません。自由に SQL を作るツールは、照会してきた代理店の担当外の契約にも届く経路になるためです（Part 5 の設計方針）。この演習では、表に付けた行アクセスポリシーで、自分（代理店 AG001 の担当者）に見える契約だけが集計されます。

## 4-3 業務用語の正式な定義（Business Ontology は Part 8 で）

業務用語の正式な定義と同義語は、Business Ontology に置きます（上の表の4つ目）。Business Ontology への登録・承認と、Semantic View だけの場合との答えの違いは、**Part 8** で、代理店の実績の集計を題材に体験します。

次のセルは参考です。Part 3-5 で約款の用語の定義表から取り出した定義を見ます（Part 8 では、このような定義を Business Ontology に登録します）。

> 3-5 を飛ばした場合は、`KNOWLEDGE.GLOSSARY_CANDIDATES` がないため、次のセルは飛ばしてください。
""")
    set_title(nb, "4-3 担当の用語の定義を見る", "4-3 （参考）約款の用語の定義を見る")
    replace(nb, "4-3 （参考）約款の用語の定義を見る", "WHERE term = '免責金額';   -- 自分の担当の用語に変える",
            "WHERE term = '免責金額';   -- ほかの用語（後遺障害、自賠責保険等 など）に変えて試せる")
    set_source(nb, "Part 4 のまとめ", """
**Part 4 の成果物**: `POLICY_YAKKAN`、`POLICY_SERVICE_SV`、`POLICY_ANALYTICS_AGENT`（社内分析用）

次は **Part 5**（代理店からの照会に答えるエージェント）に進みます。
""")
    save("04_part4_semantic.ipynb", nb)


if __name__ == "__main__":
    part2()
    part3()
    part4()
