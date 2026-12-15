"""notebooks/*.ipynb を生成する（教材を作り直すときに使う。ハンズオン中は実行しない）

Snowflake Notebooks in Workspaces の形式（参考ハンズオンと同じ `%%sql -r <変数>` の SQL セル）で、
Part 1〜7 の Notebook を書き出す。SQL は 2026-11-24〜12-03 の検証で実行して確かめたもの。
Part 0（環境の準備）は Notebook にせず、setup/00_setup.sql を SQL ワークシートで実行する。

使い方: python tools/build_notebooks.py
"""
import json
import re
import uuid
from pathlib import Path

from guide_content import notebook_cell

ROOT = Path(__file__).resolve().parent.parent
NB_DIR = ROOT / "notebooks"
SQL_DIR = ROOT / "setup"
GUI_DIR = ROOT / "data" / "gui"            # 画面に貼り付けるテキスト（正本）


def gui_text(part: str, label: str) -> str:
    """画面に貼り付けるテキストを読む。data/gui/<part>.txt の【label】の次の行から、次の【 】の前の行まで"""
    text = (GUI_DIR / f"{part}.txt").read_text(encoding="utf-8")
    blocks = re.split(r"^【(.+)】$", text, flags=re.M)   # [前書き, 見出し, 本文, 見出し, 本文, ...]
    found = {blocks[i]: blocks[i + 1].strip("\n") for i in range(1, len(blocks), 2)}
    assert label in found, f"data/gui/{part}.txt に【{label}】がない"
    return found[label]


def paste(field: str, part: str, label: str) -> str:
    """画面の欄の名前と、そこに貼り付けるテキストのコードブロック（Markdown）"""
    return f"**{field}** に貼り付ける（`data/gui/{part}.txt` の【{label}】）\n\n```text\n{gui_text(part, label)}\n```\n"


def shot(name: str, caption: str) -> str:
    """画面の手順のスクリーンショットの目印。画像は Notebook に埋め込まず、講師のスライドで使う
    （画像と手順の対応は tools/list_gui_shots.py が一覧にする）"""
    return ""


class Notebook:
    def __init__(self) -> None:
        self.cells: list[dict] = []
        self.n_df = 0
        self.guided = False   # 最初の図解セルにだけ、HTML の図解ガイドの案内を付ける

    def md(self, title: str, text: str) -> None:
        self.cells.append({
            "cell_type": "markdown", "id": str(uuid.uuid4()),
            "metadata": {"collapsed": False, "codeCollapsed": True, "title": title},
            "source": re.sub(r"\n{3,}", "\n\n", text.strip("\n")),   # 画像を埋め込まない shot() の跡の空行を詰める
        })

    def guide(self, part: int, key: str) -> None:
        """図解セル（図と補足）を差し込む。文章は guide_content.py、図は notebooks/figures/ にある"""
        title, text = notebook_cell(part, key, first=not self.guided)
        self.guided = True
        self.md(title, text)

    def sql(self, title: str, code: str) -> None:
        self.n_df += 1
        name = f"df_{self.n_df}"
        self.cells.append({
            "cell_type": "code", "id": str(uuid.uuid4()), "execution_count": None, "outputs": [],
            "metadata": {"language": "sql", "resultVariableName": name, "title": title},
            "source": f"%%sql -r {name}\n" + code.strip("\n"),
        })

    def py(self, title: str, code: str) -> None:
        self.cells.append({
            "cell_type": "code", "id": str(uuid.uuid4()), "execution_count": None, "outputs": [],
            "metadata": {"language": "python", "title": title},
            "source": code.strip("\n"),
        })

    def save(self, name: str) -> None:
        nb = {"cells": self.cells,
              "metadata": {"kernelspec": {"display_name": "Jupyter Notebook", "name": "jupyter"}},
              "nbformat": 4, "nbformat_minor": 5}
        (NB_DIR / name).write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
        print(name, len(self.cells), "cells")


CONTEXT = """
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE handson_wh;
USE DATABASE tm_handson;
"""

# ---------------------------------------------------------------------------
# Part 1 と Part 5 で共通に使う、問い合わせの区分の定義（criteria）
# ---------------------------------------------------------------------------
INQUIRY_TYPE_Q = """
        'inquiry_type': {
          'type': 'choice',
          'instructions': '損害保険会社（1日自動車保険と海外旅行保険を扱う）の代理店向けチャットに、代理店の担当者から届いた照会を、対応の仕方で分類する',
          'criteria': {
            'general':      '特定の契約を照会しなくても、約款や商品の一般的な説明で答えられる質問（例: どんな場合に補償されるか、いつから補償が始まるか）',
            'individual':   '代理店が担当するお客様の契約・事故・入金・提出書類について、その契約を照会しないと答えられない質問や連絡（契約日・事故日・証券番号・送った書類などに触れている）',
            'procedure':    '住所変更・解約・更新など、契約内容の変更を伴う手続きの依頼',
            'out_of_scope': '火災保険・地震保険・生命保険など、1日自動車保険・海外旅行保険以外の商品についての質問',
            'unclear':      '用件が具体的に書かれておらず、どの対応が必要か判断できない問い合わせ'
          }
        }"""

URGENCY_Q = """
        'urgency': {
          'type': 'score',
          'instructions': 'お客様への対応の緊急度（代理店がお客様から受けた連絡も含む）',
          'criteria': [
            '後日の回答でよい',
            '当日中に回答が必要',
            '直ちに人が対応する必要がある（事故の直後、けが人がいる、強い不満がある）'
          ]
        }"""

# 1-4 の振り分け結果のビュー（1-5 のダッシュボードが読む。正本は setup/01_inquiry_routes.sql）
INQUIRY_ROUTES_VIEW = (SQL_DIR / "01_inquiry_routes.sql").read_text(encoding="utf-8").split("-- " + "=" * 69 + "\n", 2)[2].strip("\n")

CLAIM_FIELDS = """
      'claimant_name':    '保険金請求者の氏名（漢字）',
      'policy_no':        '証券・保険契約証・被保険者証番号',
      'period_from_md':   '保険期間・旅行期間の開始日。月と日を MM-DD 形式で',
      'period_to_md':     '保険期間・旅行期間の終了日。月と日を MM-DD 形式で',
      'accident_md':      '事故日時・受傷日・発病日の月と日を MM-DD 形式で',
      'accident_place':   '事故の国名・場所',
      'circumstances':    '事故状況（おけが・ご病気に至った経緯）',
      'injury':           'おけが・ご病気の名称および症状',
      'medical_fee':      '治療費、検査費、手術費等の通貨と金額',
      'baggage_delay_md': '航空機寄託手荷物遅延等費用のご請求で、本来の受取の到着日の月と日を MM-DD 形式で',
      'flight_delay_md':  '航空機遅延・欠航等のご請求で、費用を負担した日の月と日を MM-DD 形式で',
      'other_insurance':  '他の保険契約等の有無と保険会社名'"""


# ---------------------------------------------------------------------------
# 抽出を省略したときの代わりの結果（data/prebuilt/*.json）を読む SQL
# Part 0（setup/00_setup.sql）はファイルをステージ @tm_handson.shared.prebuilt に置くだけで、
# 表にするのは各 Part で省略したときだけ
# ---------------------------------------------------------------------------
PREBUILT = "@tm_handson.shared.prebuilt/{name}.json (FILE_FORMAT => 'tm_handson.shared.jsonl')"

PREBUILT_YAKKAN_PAGES = f"""CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_pages
  COMMENT = '約款のページごとの本文（AI_PARSE_DOCUMENT LAYOUT・page_split。事前に抽出）'
AS
SELECT $1:version_id::VARCHAR AS version_id, $1:product_code::VARCHAR AS product_code,
       $1:page_index::INT AS page_index, $1:pdf_page::INT AS pdf_page,
       $1:printed_page::INT AS printed_page, $1:content::VARCHAR AS content
FROM {PREBUILT.format(name='yakkan_pages')};"""

PREBUILT_YAKKAN_FIGURES = f"""CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_figures
  COMMENT = '約款の図（AI_PARSE_DOCUMENT AGENTIC。事前に抽出）'
AS
SELECT $1:version_id::VARCHAR AS version_id, $1:product_code::VARCHAR AS product_code,
       $1:pdf_page::INT AS pdf_page, $1:printed_page::INT AS printed_page,
       $1:image_id::VARCHAR AS image_id, $1:image_type::VARCHAR AS image_type,
       $1:summary_en::VARCHAR AS summary_en, $1:details AS details, $1:is_error::BOOLEAN AS is_error
FROM {PREBUILT.format(name='yakkan_figures')};"""

PREBUILT_GLOSSARY = f"""CREATE OR REPLACE TABLE tm_handson.knowledge.glossary_candidates
  COMMENT = '約款の用語の定義の候補（3-5b と同じ AI_EXTRACT で事前に抽出）'
AS
SELECT $1:term::VARCHAR AS term, $1:definition::VARCHAR AS definition, $1:source_ref::VARCHAR AS source_ref
FROM {PREBUILT.format(name='glossary_candidates')};"""


def part1() -> None:
    nb = Notebook()
    nb.md("Part 1 問い合わせを仕分ける", """
# Part 1 問い合わせを仕分ける（Snowflake Decision・Snowflake Dashboards・25分）

代理店の担当者が、お客様から受けた相談を代理店向けのチャットで照会してきます。届いた照会を、**区分**と**緊急度**で振り分け、最後に窓口の担当者が朝いちばんに見る**照会トリアージボード**（ダッシュボード）にします。ここで決めた区分の定義（criteria）と閾値は、Part 5 でエージェントが最初に使う振り分けツール `route_inquiry` にそのまま入れます。

**学ぶこと**: Snowflake Decision の choice・score・noul、1回の呼び出しで複数の判定、確率と confidence の違い、閾値による振り分け、Snowflake Dashboards を CoCo と作る

> Snowflake Decision は `AI_COMPLETE(model => 'snowflake-decision', ...)` で呼びます。AI_CLASSIFY がラベルだけを返すのに対し、**選択肢ごとの確率**と **confidence** を返すため、「自信がないものは人に回す」ルールを SQL で書けます。
""")
    nb.sql("1-1 問い合わせを見る", CONTEXT + """
SELECT inquiry_id, received_at, inquiry_text
FROM tm_handson.core.chat_inquiries
ORDER BY inquiry_id;
""")
    nb.md("1-1b の説明", """
## 1-1b まず小さく試す（AI_COMPLETE と Snowflake Decision の形）

14件をまとめて判定する前に、**1つの文と1つの質問**で、関数が何を返すかを見ます。

1. `AI_COMPLETE` に普通のモデルを指定すると、文章（文字列）が返ります
2. モデルに `'snowflake-decision'` を指定すると、決まった形の **JSON** が返ります。`prompt` に、判定する文（`state`）と質問（`questions`）を渡します
3. 質問の種類（`type`）は3つあります。この Part では choice（選択肢から選ぶ）・score（段階の位置）・noul（当てはまる確率）を順に使います
""")
    nb.sql("1-1b 普通のモデルで文章を返す", CONTEXT + """
-- 普通のモデルは、文章を返す（実行ごとに言い回しが変わる）
SELECT AI_COMPLETE('claude-sonnet-5-5', '1日自動車保険を、代理店の担当者向けに一文で説明してください。') AS answer;
""")
    nb.sql("1-1c Snowflake Decision に1文・2択の質問を1つ", CONTEXT + """
-- 同じ AI_COMPLETE でも、snowflake-decision は JSON を返す。まず2択の choice を1つだけ
SELECT PARSE_JSON(AI_COMPLETE(
  model  => 'snowflake-decision',
  prompt => TO_JSON({
    'state': '1日自動車保険は何時から補償が始まるか、お客様に説明したいです。',
    'questions': {
      'need_contract': {
        'type': 'choice',
        'instructions': 'この照会に答えるのに、特定の契約を照会する必要があるか',
        'criteria': {
          'no':  '約款や商品の一般的な説明で答えられる',
          'yes': '特定の契約の内容（日付・証券番号など）を見ないと答えられない'
        }
      }
    }
  })
)) AS r;
""")
    nb.md("1-1c の確認ポイント", """
**確認ポイント**

- `r:answers:need_contract` に、`choice`（選んだキー）、`probabilities`（キーごとの確率。合計 1）、`confidence`（確率の偏り。0〜1）が入っています（2026-12-09 の検証: `no` 0.84・`yes` 0.16、confidence 0.35）
- `state` を「証券番号 A1D-261103-0001 の安心様の事故の件で…」のような文に変えて再実行し、`yes` の確率が上がることを確かめてください
""")
    nb.sql("1-1d score を1つだけ試す", CONTEXT + """
-- score は「並べた段階のどこに近いか」を 0〜(段階の数−1) の値で返す（3段階なら 0〜2）
SELECT PARSE_JSON(AI_COMPLETE(
  model  => 'snowflake-decision',
  prompt => TO_JSON({
    'state': 'お客様から今電話があり、駐車場で事故を起こして相手の方がけがをしているそうです。',
    'questions': {
      'urgency': {
        'type': 'score',
        'instructions': 'お客様への対応の緊急度',
        'criteria': ['後日の回答でよい', '当日中に回答が必要', '直ちに人が対応する必要がある']
      }
    }
  })
)):answers:urgency AS urgency;
""")
    nb.md("1-1d の確認ポイント", """
**確認ポイント**: `score` が 2 に近い値（直ちに人が対応）になります（2026-12-09 の検証で 1.59）。整数とは限りません（段階ごとの確率 `probabilities` で重み付けした位置）。`legend` に、番号と段階の名前の対応が入ります。1-2 からは、この形を組み合わせて、14件の照会を5つの区分と緊急度で判定します。
""")
    nb.md("1-2 の説明", """
## 1-2 区分を判定する（choice）

問い合わせを5つの区分に分類します。**区分の定義を criteria に具体的に書く**のがポイントです（質問 ID と選択肢のキーは英数字にする）。

| キー | 区分 | 振り分け先 |
|---|---|---|
| general | 一般照会 | エージェントが契約を照会せずに答える |
| individual | 個別契約照会 | エージェントが担当代理店の契約を照会してから答える |
| procedure | 手続き依頼 | 手続きの窓口を案内する |
| out_of_scope | 対象外（他商品） | 他商品の窓口を案内する |
| unclear | 用件不明 | 用件を1つ質問する |
""")
    nb.guide(1, "1-2")
    nb.sql("1-2 区分を判定する（choice）", CONTEXT + """
WITH d AS (
  SELECT
    inquiry_id,
    inquiry_text,
    PARSE_JSON(AI_COMPLETE(
      model  => 'snowflake-decision',
      prompt => TO_JSON({
        'state': inquiry_text,
        'questions': {""" + INQUIRY_TYPE_Q + """
        }
      })
    )) AS r
  FROM tm_handson.core.chat_inquiries
)
SELECT
  inquiry_id,
  inquiry_text,
  r:answers:inquiry_type:choice::STRING AS inquiry_type,
  ROUND(GET(r:answers:inquiry_type:probabilities, r:answers:inquiry_type:choice::STRING)::FLOAT, 2) AS probability,
  ROUND(r:answers:inquiry_type:confidence::FLOAT, 2) AS confidence,
  r:answers:inquiry_type:probabilities AS probabilities
FROM d
ORDER BY inquiry_id;
""")
    nb.md("1-2 の確認ポイント", """
**確認ポイント**

- 選んだ区分の確率（probability）と confidence は別の値です。confidence は全選択肢の確率の偏り（エントロピー）から計算されます
- ID 2（弁護士への相談費用）と ID 4（11/3 の契約で行政書士に相談）は、`general` と `individual` の確率が割れて confidence が低くなります（2026-12-09 の検証では 0.2 前後）。どちらもエージェントが答える区分なので、**confidence だけで人に回すと、答えられる問い合わせまで止めてしまいます**（1-4 で扱います）
- ID 1（地震・火災保険）は `out_of_scope`、ID 10（保険のことで相談したい）は `unclear` になります

**演習（省略可）**: 次のセルは `out_of_scope` と `unclear` を除いた criteria です。実行して ID 1 と ID 10 がどこに分類されるかを見てください。「どれにも当てはまらない」選択肢を用意しておく意味を確認します（公式ドキュメントのツール選択の例でも `none` を選択肢に入れています）。
""")
    nb.sql("1-2 演習 選択肢を減らすと（省略可）", CONTEXT + """
SELECT
  inquiry_id,
  inquiry_text,
  PARSE_JSON(AI_COMPLETE(
    model  => 'snowflake-decision',
    prompt => TO_JSON({
      'state': inquiry_text,
      'questions': {
        'inquiry_type': {
          'type': 'choice',
          'instructions': '損害保険会社（1日自動車保険と海外旅行保険を扱う）の代理店向けチャットに、代理店の担当者から届いた照会を、対応の仕方で分類する',
          'criteria': {
            'general':    '特定の契約を照会しなくても、約款や商品の一般的な説明で答えられる質問',
            'individual': '代理店が担当するお客様の契約・事故・入金・提出書類について、その契約を照会しないと答えられない質問や連絡',
            'procedure':  '住所変更・解約・更新など、契約内容の変更を伴う手続きの依頼'
          }
        }
      }
    })
  )):answers:inquiry_type AS result
FROM tm_handson.core.chat_inquiries
WHERE inquiry_id IN (1, 10);
""")
    nb.md("1-3 の説明", """
## 1-3 区分・緊急度・個人情報を1回で判定し、保存する（choice＋score＋noul）

1回の呼び出しで3つの判定を行い、結果をテーブルに保存します（以降は保存した結果を使い、AI 関数を何度も呼ばない）。

- `urgency`（score）: 3段階なので、0〜2 の値（確率で重み付けした位置。整数とは限らない）
- `has_personal_info`（noul）: 「含まれている」確率（0〜1）。真偽値ではないため、扱いは閾値で決める
""")
    nb.guide(1, "1-3")
    nb.sql("1-3 3つの判定を保存する", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.inquiry_decisions AS
SELECT
  inquiry_id,
  inquiry_text,
  PARSE_JSON(AI_COMPLETE(
    model  => 'snowflake-decision',
    prompt => TO_JSON({
      'state': inquiry_text,
      'questions': {""" + INQUIRY_TYPE_Q + "," + URGENCY_Q + """,
        'has_personal_info': {
          'type': 'noul',
          'instructions': '問い合わせ文に、個人を特定できる情報（氏名、電話番号、証券番号など）が含まれている'
        }
      }
    })
  )) AS r
FROM tm_handson.core.chat_inquiries;

SELECT inquiry_id, inquiry_text, r FROM tm_handson.core.inquiry_decisions ORDER BY inquiry_id;
""")
    nb.md("1-4 の説明", """
## 1-4 閾値で振り分ける

判定結果に閾値を当てて、振り分け先を決めます。

- 緊急度が **1.5 以上**なら、区分にかかわらず直ちに有人対応（`human_urgent`）
- 手続き・対象外は、それぞれの窓口へ
- エージェントが答える区分（general と individual）の**確率の合計が 0.6 未満**なら、用件を確認する（`clarify`）
- AI 関数が処理できなかった場合は NULL が返ります。そのままだと `ELSE 'agent'` に落ちるため、最初の WHEN で `clarify` に回します（迷ったら人に回す側に倒す）

> 「選んだ区分の confidence < 0.5 なら確認」というルールにすると、ID 2・4 のように general と individual で迷っているだけの問い合わせまで止まります。**確率が選択肢ごとに返る**ので、「エージェントが答える区分の合計」でルールを書けます。

振り分けの結果はビュー `CORE.INQUIRY_ROUTES` にしておきます（1-5 のダッシュボードが読む）。ダッシュボードで読みやすいように、日本語のラベルと、個人情報を含む確率（noul）が 0.5 以上の照会の原文を伏せた列（`inquiry_text_display`）も足します。
""")
    nb.guide(1, "1-4")
    nb.sql("1-4 閾値で振り分ける", CONTEXT + INQUIRY_ROUTES_VIEW + """

SELECT inquiry_id, inquiry_text, inquiry_type, type_confidence, agent_probability,
       urgency_score, personal_info_probability, route
FROM tm_handson.core.inquiry_routes
ORDER BY inquiry_id;
""")
    nb.md("1-4 の確認ポイント", """
**期待結果（2026-12-09 の検証。代理店の言い方の14件）**: ID 9（事故直後・けが人の連絡）が `human_urgent`（緊急度 1.81）、ID 1 が `other_desk`、ID 6 が `procedure_desk`、ID 10 が `clarify`、それ以外が `agent`。強い苦情の ID 7 は緊急度 1.37 で、閾値 1.5 の手前でした。確率は実行ごとに少し変わります。

**演習（グループで話し合う）**: `1.5` と `0.6` を変えると、有人対応に回る件数がどう変わるか。下げすぎると人に回すべきものが回らず、上げすぎると人の負担が増えます。閾値は業務で決めるルールで、AI に任せません（1-5 のダッシュボードの「ルールの検証」タブでも見られます）。

**追加課題**: `has_personal_info` の確率が 0.5 以上の問い合わせだけを AI_REDACT で伏せてからログに残す（日本語での検出漏れも確認する）。
""")
    nb.md("1-5 の説明", """
## 1-5 振り分けの結果をダッシュボードで見る（Snowflake Dashboards・Preview・10分）

窓口の担当者が、朝いちばんに今日の照会を見る画面を作ります。件数、振り分け先の構成、直ちに人が対応する照会、閾値の手前で自動に回った照会を、1枚で見られるようにします。

- **Snowflake Dashboards** は、Workspaces で作る SQL ベースのダッシュボードです（Preview）。作りたい画面を CoCo（Snowsight の Cortex Code）に言葉で頼むと、タイル・SQL・配置を作って `.dash` ファイルに保存します
- タイルのクエリは、見る人の権限で動きます（caller's rights）。行アクセスポリシーもそのまま効くため、共有しても見えてよいデータだけが表示されます
- タイルはすべてビュー `CORE.INQUIRY_ROUTES`（1-4）を読みます。照会の文は、個人情報を含む可能性が高いものを伏せた `inquiry_text_display` を使います（本番ではマスキングポリシーで制御します）

**手順（画面）**

1. この Notebook を開いているワークスペースで、右側の **Cortex Code**（CoCo）のパネルを開く。右上のロールが ACCOUNTADMIN、ウェアハウスが HANDSON_WH であることを確かめる
2. 次の文を貼り付けて送る。CoCo がビューの列を調べ、`.dash` ファイルを作って開く（数分。SQL の実行やファイルの作成の許可を求められたら許可する）

""" + paste("CoCo の入力欄", "p1", "1-5 CoCo に頼む文") + """
3. できたダッシュボードで、振り分け先の棒（「エージェントが回答」など）を押し、区分 → 照会と掘り下げられること、ほかのタイルも絞られることを確かめる。足りないものや変えたいものは、そのまま CoCo に頼む（例:「散布図の点を大きくして」「一覧に受付時刻を足して」）
4. （時間があれば）次の文で「ルールの検証」タブを足す

""" + paste("CoCo の入力欄", "p1", "1-5 CoCo に頼む文（追加）") + """
5. （任意）ダッシュボードの右上の **Publish artifact** で公開し、リンクから Snowflake CoWork で開いて、下のチャット欄から質問する。公開して他のロールに共有するには、`MANAGE ACCESS ON DASHBOARD ARTIFACTS` の権限が必要です

""" + paste("CoWork のチャット欄", "p1", "1-5 CoWork で聞く質問") + """
> **うまくいかないときは完成版を開く**: CoCo が作るダッシュボードは、実行ごとに配置や色が変わります。ワークスペースの `dashboards/inquiry_triage.dash` が、同じビューを読む完成版です（2タブ・13タイル。`tools/build_dashboard.py` で作ったもの）。開いてから CoCo に手直しを頼むこともできます
""")
    nb.sql("1-5a ダッシュボードが読む数字を確かめる", CONTEXT + """
-- ダッシュボードの上段のスコアカードと同じ数字
SELECT
  COUNT(*)                                                      AS inquiries,          -- 今朝の照会
  ROUND(100 * COUNT_IF(route = 'agent') / NULLIF(COUNT(*), 0))  AS agent_pct,          -- エージェントが回答（%）
  COUNT_IF(route = 'human_urgent')                              AS human_urgent,       -- 直ちに有人対応
  COUNT_IF(near_threshold)                                      AS near_threshold,     -- 閾値の手前（緊急度 1.0〜1.5）
  ARRAY_AGG(IFF(near_threshold, inquiry_id, NULL)) WITHIN GROUP (ORDER BY inquiry_id) AS near_threshold_ids
FROM tm_handson.core.inquiry_routes;
""")
    nb.md("1-5 の確認ポイント", """
**期待結果（2026-12-12 の検証）**: 今朝の照会 14件、エージェントが回答 71%、直ちに有人対応 1件（ID 9）、閾値の手前 2件（ID 7 強い苦情・ID 8 至急の折り返し）。確率は実行ごとに少し変わるため、件数が 1〜2 件ずれることがあります。

**ダッシュボードで見るところ**

- 散布図（振り分けルールの地図）: 緊急度 1.5 の線の右が「直ちに有人対応」、答える確率 0.6 の線の下が「用件を確認」。ID 7・8 は 1.5 の線のすぐ左にあり、自動の振り分けに回っている
- 「ルールの検証」タブ: confidence < 0.5 で止めるルールでは「用件を確認」が 5件に増え、答えられる ID 2・4 などまで止まる（1-2 の確認ポイントと同じことが、件数で見える）
- 1-4 の `1.5` を `1.2` に変えてビューを作り直し、ダッシュボードを再読み込みすると、ID 7・8 が「直ちに有人対応」に移る（確かめたら `1.5` に戻す。Part 5 の `route_inquiry` は 1.5 のまま）

**Part 1 の成果物**: `CORE.INQUIRY_DECISIONS`、ビュー `CORE.INQUIRY_ROUTES`、ダッシュボード（`.dash`）、区分の定義（criteria）と閾値 → Part 5 の `route_inquiry` に使う
""")
    nb.save("01_part1_route.ipynb")


def part2() -> None:
    nb = Notebook()
    nb.md("Part 2 届いた書類を読む", """
# Part 2 届いた書類を読む（25分）

安心さんから届いた2つの書類（海外旅行保険金請求書、1日自動車保険の事故写真）を読み、契約データと突き合わせて「要確認」を見つけます。結果は1つの確認結果テーブル（`CLAIM_DOC_CHECKS`）にまとめ、Part 5 でエージェントがお客様に返します。

**学ぶこと**: PDF から項目と表を取り出す（AI_EXTRACT）、取り出した値の確からしさ（scores）、写真を文章にする（AI_COMPLETE）、決まった比較は SQL で行う、判定を Snowflake Decision にする

- 2-A（請求書）は全員が行います。2-B（事故写真）は時間が押したら省略し、2-C で用意してある見本（`data/prebuilt/claim_photo_checks.json`）を読み込んで使います
""")
    nb.guide(2, "overview")
    nb.guide(2, "2-1")
    nb.md("実物を見る Part 2 で使う PDF", """
### 実物を見る：Part 2 で使う PDF

Part 2 では、次の2つの PDF を AI 関数で読みます。どちらもステージ `@tm_handson.shared.docs` に置いてあります（ワークスペースでは `data/docs/` にも同じファイルがあります）。

| ファイル | 中身 | 使う場所 |
|---|---|---|
| `overseas_claim.pdf` | 保険会社が配布している海外旅行保険金請求書の**元の PDF**（全6ページ）。文字データを持つ電子 PDF | 2-2a（5ページ目の「記入例」だけを使う） |
| `overseas_claim_scan.pdf` | 記入済みの請求書を**スキャンした PDF**（全3ページ）。文字データはなく、画像だけ | 2-2b（全ページ）、2-3（2ページ目） |

#### 1. 元の PDF：`overseas_claim.pdf`

全6ページのうち、2-2a で使うのは赤枠の **5ページ目（記入例）** だけです。SQL では `FL_FILTER_PAGES(..., [{'start': 4, 'end': 5}])` と、0 から数えた番号で指定します。

![overseas_claim.pdf の全6ページ。5ページ目（記入例）を赤枠で示す](figures/p2-pdf-original-pages.png)

*図 overseas_claim.pdf の全6ページ（1ページ目：必要書類の案内、2〜4ページ目：請求書の1〜3面（空欄）、5ページ目：記入例、6ページ目：医師の診断書）*

5ページ目を拡大すると、記入済みの請求書が縮小して並び、記入のポイントが書き込まれています。文字が小さく、複数の面が1ページに収まっているため、AI にとっては読みにくい書類です。

![overseas_claim.pdf の5ページ目（記入例）](figures/p2-pdf-original-p5.png)

#### 2. スキャンした PDF：`overseas_claim_scan.pdf`

事故 CL-2605-0001 で届いた請求書です。テーブル `CORE.CLAIM_DOCUMENTS` の `relative_path` がこのファイルを指しています（下の 2-1 の SQL で確認します）。紙をスキャンしたものなので、PDF の中に文字データはありません。AI 関数は画像から文字を読み取ります。

| 1ページ目：請求書の1面 | 2ページ目：請求書の2面 | 3ページ目：請求書の3面 |
|---|---|---|
| 請求者・契約内容・事故状況・他の保険契約 | おけが・ご病気の請求、**携行品の表**、**交通費の表** | 手荷物遅延・航空機遅延・賠償責任などの請求 |
| ![スキャン1ページ目](figures/p2-pdf-scan-p1.png) | ![スキャン2ページ目](figures/p2-pdf-scan-p2.png) | ![スキャン3ページ目](figures/p2-pdf-scan-p3.png) |

**ここで覚えておくところ**

- 2-2a と 2-2b は同じ項目を取り出します。元の電子 PDF（記入例）とスキャンした PDF で結果を比べます
- 2-3 では、スキャン2ページ目の「携行品損害」と「交通費」の表を、表の形のまま取り出します
- 請求者「安心 太郎」、事故日「5月3日」、ケガ「右足首捻挫」、治療費「US$ 100.00」が書類に書かれています。あとの SQL の結果にこれらの値が出てくるか確かめてください
""")
    nb.sql("2-1 事故と書類のつながりを見る", CONTEXT + """
SELECT c.claim_id, c.policy_no, p.product_name, c.accident_ts, c.description,
       d.doc_type, d.relative_path, d.received_at
FROM tm_handson.core.claims c
JOIN tm_handson.core.policies p        ON p.policy_no = c.policy_no
JOIN tm_handson.core.claim_documents d ON d.claim_id = c.claim_id
ORDER BY c.accident_ts;
""")
    nb.md("2-1 の確認ポイント", """
**期待結果**: 2行（CL-2605-0001 の海外旅行保険金請求書、CL-2611-0001 の事故写真）

書類そのものはステージ（`@tm_handson.shared.docs`）にあり、テーブルにはファイルの場所と、どの事故の書類かというメタデータだけを持ちます（非構造化データのメタデータの持ち方の例）。

## 2-A 請求書を読む（海外旅行保険）

請求書の記入例（東京海上日動の公開資料）を使います。元の PDF は、記入例の4面を1ページに縮小して並べたものです。まず元の PDF のまま項目を取り出してみます。
""")
    nb.guide(2, "2-2")
    nb.sql("2-2a 元の PDF から項目を取り出す", CONTEXT + """
-- 元の PDF の5ページ目（index 4）だけを処理する
SELECT AI_EXTRACT(
  file => FL_FILTER_PAGES(TO_FILE('@tm_handson.shared.docs', 'overseas_claim.pdf'), [{'start': 4, 'end': 5}]),
  responseFormat => {""" + CLAIM_FIELDS + """
  },
  scores => TRUE
) AS extracted;
""")
    nb.md("2-2a の確認ポイント", """
**確認ポイント**: 氏名・証券番号・けがの名称は正しく取れますが、事故日・保険期間・事故状況が記入例と違う値になり、それらの項目のスコア（`scoring`）が低く出ます（検証では 0.1〜0.6）。**スコアが低い項目は、人が確認すべき項目の目印になります。**

この PDF は4面を1ページに縮小しているうえ、テキスト層の文字が二重に重なっています（通常のテキスト抽出では項目と値の対応が崩れる）。実際の業務で届くのは、1面1ページのスキャンです。同じ記入例を 300dpi で1面ずつスキャンした PDF（`overseas_claim_scan.pdf`、3ページ）で取り出し直します。
""")
    nb.py("2-2 スキャンした請求書を表示する", """
from IPython.display import Image, display

# スキャン PDF の1ページ目（請求書の1面）を画像として表示する
display(Image(filename="../data/images/overseas_claim_scan_p1.jpg", width=600))
""")
    nb.sql("2-2b スキャンから項目を取り出して保存する", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.claim_form_extract AS
SELECT
  d.claim_id,
  d.relative_path,
  AI_EXTRACT(
    file => TO_FILE('@tm_handson.shared.docs', d.relative_path),
    responseFormat => {""" + CLAIM_FIELDS + """
    },
    scores => TRUE
  ) AS extracted
FROM tm_handson.core.claim_documents d
WHERE d.doc_type = '海外旅行保険金請求書';

SELECT f.key AS item, f.value::STRING AS value,
       e.extracted:scoring:scores[f.key]:score::FLOAT AS score
FROM tm_handson.core.claim_form_extract e,
     LATERAL FLATTEN(input => e.extracted:response) f
ORDER BY score;
""")
    nb.md("2-2b の確認ポイント", """
**期待結果**: 12項目すべてが記入例どおり（事故日 05-03、保険期間 05-01〜05-09、手荷物遅延 10-10、航空機遅延 03-10 など）。スコアは 0.8〜0.95 に上がります。

- 年が「20XX」と伏せてあるため、月日だけを `MM-DD` で返すよう指示しています（抽出時に形をそろえる指示をプロンプトに書く）
- `scores => TRUE` で項目ごとのスコアが `scoring` に入ります。スコアの要求に追加費用はかかりません
- 振込先口座・電話番号は抽出対象から外しています。実運用で抽出する場合はマスキングポリシーを付けます

> **画面でも試せる（講師が紹介）**: Snowsight の **AI » その他のツール** にある **ドキュメント処理プレイグラウンド** では、ステージの書類（最大10件）を選んで、AI_EXTRACT の項目・リスト・表の取り出しと、AI_PARSE_DOCUMENT の結果（LAYOUT は **Markdown** タブ、OCR は **テキスト** タブ）を画面で確かめられます。試した内容は **ワークスペースで開く** で SQL のコードにできます（公式ドキュメント）。「画面で試して、項目と質問文を決め、SQL にして一括で流す」という使い分けができます
""")
    nb.md("実物を見る 2-3 で読むスキャン PDF", """
### 実物を見る：2-3 で読むスキャン PDF の2ページ目

次の 2-3 では、`overseas_claim_scan.pdf` の **2ページ目（請求書の2面）** だけを AI_EXTRACT に渡し、ページ内の2つの表を **表の形のまま** 取り出します。

![overseas_claim_scan.pdf の2ページ目（請求書の2面）](figures/p2-pdf-scan-p2.png)

*図 overseas_claim_scan.pdf の2ページ目。上が「⑦ おけが・ご病気のご請求」、下が「⑧ 携行品損害のご請求」*

#### 取り出す表①：携行品損害のご請求（⑧）→ `baggage_items`

![携行品損害のご請求の表](figures/p2-pdf-scan-p2-baggage.png)

| 表の列見出し | SQL のキー |
|---|---|
| 品名 | `item_name` |
| メーカー・型番・ブランドなど | `maker_model` |
| 購入店・購入先 | `shop` |
| 数量 | `quantity` |
| 購入価格（税込）の合計 | `price_yen` |
| 購入年月日 | `purchase_date` |

#### 取り出す表②：入院または通院のための交通費（⑦の右側）→ `transport_costs`

![入院または通院のための交通費の表](figures/p2-pdf-scan-p2-transport.png)

| 表の列見出し | SQL のキー |
|---|---|
| 交通機関 | `means` |
| 利用日 | `service_date` |
| 区間・経路・回数 | `route` |
| 通貨 | `currency` |
| 金額 | `amount` |

#### 次のセルの SQL の読み方

- `FL_FILTER_PAGES(..., [{'start': 1, 'end': 2}])`：ページ番号は 0 から数えるので、`start: 1` は **2ページ目**。`end` の値のページは含まないため、2ページ目だけが AI_EXTRACT に渡ります
- `'schema'`：2-2 のように「項目名: 質問」の形ではなく、**JSON スキーマで表の形を指定**します
  - 表1つを `'type': 'object'` で書き、`'description'` に表の名前（「携行品損害のご請求の表」など）を書いて、どの表かを AI に伝えます
  - 列ごとに `'type': 'array'` を指定します。表の行の数だけ値が配列に入り、同じ番号（0番目、1番目…）の値が同じ行です
  - `'column_ordering'` で列の並び順を指定します。上の表の列見出しの左から右の順です
- 空欄の行（2行目以降）は取り出されないので、記入された1行だけが結果に入ります
""")
    nb.sql("2-3 表を取り出す（省略可）", CONTEXT + """
-- 携行品と交通費の表を、列を指定して表のまま抽出する（請求書の2面 = index 1）
SELECT AI_EXTRACT(
  file => FL_FILTER_PAGES(TO_FILE('@tm_handson.shared.docs', 'overseas_claim_scan.pdf'), [{'start': 1, 'end': 2}]),
  responseFormat => {
    'schema': {
      'type': 'object',
      'properties': {
        'baggage_items': {
          'description': '携行品損害のご請求の表',
          'type': 'object',
          'column_ordering': ['item_name', 'maker_model', 'shop', 'quantity', 'price_yen', 'purchase_date'],
          'properties': {
            'item_name':     {'description': '品名', 'type': 'array'},
            'maker_model':   {'description': 'メーカー・型番・ブランドなど', 'type': 'array'},
            'shop':          {'description': '購入店・購入先', 'type': 'array'},
            'quantity':      {'description': '数量', 'type': 'array'},
            'price_yen':     {'description': '購入価格（税込）の合計', 'type': 'array'},
            'purchase_date': {'description': '購入年月日', 'type': 'array'}
          }
        },
        'transport_costs': {
          'description': '入院または通院のための交通費の表',
          'type': 'object',
          'column_ordering': ['means', 'service_date', 'route', 'currency', 'amount'],
          'properties': {
            'means':        {'description': '交通機関', 'type': 'array'},
            'service_date': {'description': '利用日', 'type': 'array'},
            'route':        {'description': '区間・経路・回数', 'type': 'array'},
            'currency':     {'description': '通貨', 'type': 'array'},
            'amount':       {'description': '金額', 'type': 'array'}
          }
        }
      }
    }
  }
) AS tables_extracted;
""")
    nb.md("2-3 の確認ポイント", """
**期待結果**: 携行品 1行（○○○カメラ / AFX-8 / いろはカメラ / 1 / 35,000 / '07.3.10）、交通費 1行（地下鉄 / 5/3 / ○○〜○○ / US$ / 5.00）

カメラ（35,000円）は、携行品損害担保特約 第5条(9) の「1個あたり10万円」の上限の範囲内です。Part 5 でエージェントに聞くと、この条文を引きます。
""")
    nb.md("2-4 の説明", """
## 2-4 契約データと突き合わせる
請求書の各日付が契約の保険期間に入っているかを確認します（年は契約データから補う）。**取り出すのは AI、比べるのは SQL、決めるのは人**という分担です。
""")
    nb.guide(2, "2-4")
    nb.sql("2-4 契約データと突き合わせる", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.claim_form_checks AS
WITH x AS (
  SELECT
    e.claim_id,
    e.extracted:response:policy_no::STRING        AS policy_no_on_form,
    e.extracted:response:accident_md::STRING      AS accident_md,
    e.extracted:response:baggage_delay_md::STRING AS baggage_delay_md,
    e.extracted:response:flight_delay_md::STRING  AS flight_delay_md,
    p.coverage_start_ts::DATE                     AS period_from,
    p.coverage_end_ts::DATE                       AS period_to
  FROM tm_handson.core.claim_form_extract e
  LEFT JOIN tm_handson.core.policies p ON p.policy_no = e.extracted:response:policy_no::STRING
),
checks AS (
  SELECT claim_id, '証券番号が契約に存在する' AS check_item, policy_no_on_form AS result,
         period_from IS NOT NULL AS ok FROM x
  UNION ALL
  SELECT claim_id, '事故日が保険期間内', accident_md,
         TRY_TO_DATE(YEAR(period_from) || '-' || accident_md) BETWEEN period_from AND period_to FROM x
  UNION ALL
  SELECT claim_id, '手荷物遅延の日付が保険期間内', baggage_delay_md,
         TRY_TO_DATE(YEAR(period_from) || '-' || baggage_delay_md) BETWEEN period_from AND period_to FROM x
  UNION ALL
  SELECT claim_id, '航空機遅延の日付が保険期間内', flight_delay_md,
         TRY_TO_DATE(YEAR(period_from) || '-' || flight_delay_md) BETWEEN period_from AND period_to FROM x
)
SELECT claim_id, '海外旅行保険金請求書' AS doc_type, check_item, result,
       NOT COALESCE(ok, FALSE) AS needs_review   -- 判定できなければ要確認
FROM checks;

SELECT * FROM tm_handson.core.claim_form_checks;
""")
    nb.md("2-4 の確認ポイント", """
**期待結果**: 証券番号○、事故日○（05-03）、手荷物遅延×（10-10）、航空機遅延×（03-10）。×の2件が `needs_review` TRUE になります。

AI は書いてある通りに読み取りました。合わない箇所を見つけたのは、契約データとの SQL の突き合わせです（記入例は欄ごとに独立した例を書いているため、航空機関係の日付が保険期間と合わない）。

## 2-B 事故写真を確認する（1日自動車保険・省略可）

時間が押したら 2-B を飛ばして 2-C に進んでください。
""")
    nb.guide(2, "2-B")
    nb.py("2-5 事故写真を表示する", """
from IPython.display import Image, display
display(Image(filename="../data/docs/accident_photo.jpg", width=900))
""")
    nb.sql("2-5 写真を文章にする", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.claim_photo_findings AS
SELECT
  d.claim_id,
  d.relative_path,
  AI_COMPLETE(
    'claude-sonnet-5-5',
    PROMPT(
      'この事故写真{0}について、(1)損傷している部位と程度、(2)写っている場所の様子、を日本語の箇条書きで答えてください。車の左右は、運転席に座って前を向いたときの左右で書いてください（写真の左右と取り違えないよう、車の向きを確かめてから書く）。読み取れない点は「不明」と書いてください。',
      TO_FILE('@tm_handson.shared.docs', d.relative_path)
    )
  ) AS photo_findings
FROM tm_handson.core.claim_documents d
WHERE d.doc_type = '事故写真';

SELECT photo_findings FROM tm_handson.core.claim_photo_findings;
""")
    nb.md("2-5 の確認ポイント", """
**確認ポイント**: 損傷は車の**右前**（フロントバンパー右側の割れ、右前フェンダーのへこみ）と書かれているか。

指示に「車の左右は、運転席に座って前を向いたときの左右」と書いています。この一文がないと、検証では写真を見た向きのまま「左前（助手席側）」と答え、Part 7 で見積書の「右」と食い違いました。左右のように基準が2つあり得るものは、どちらの基準で答えるかを指示に書きます。
""")
    nb.sql("2-6 写真の日時表示を取り出す", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.claim_photo_stamps AS
SELECT
  d.claim_id,
  AI_EXTRACT(
    file => TO_FILE('@tm_handson.shared.docs', d.relative_path),
    responseFormat => {
      'schema': {
        'type': 'object',
        'properties': {
          'timestamps': {
            'description': '写真に焼き込まれている撮影日時の表示（YYYY/MM/DD HH:MI の形式）をすべて',
            'type': 'array'
          }
        }
      }
    },
    scores => TRUE
  ) AS extracted
FROM tm_handson.core.claim_documents d
WHERE d.doc_type = '事故写真';

-- 取り出した日時を事故日と比べる（決まった比較は AI ではなく SQL で行う）
WITH stamps AS (
  SELECT
    s.claim_id,
    t.value::STRING                                         AS stamp_text,
    TRY_TO_TIMESTAMP(t.value::STRING, 'YYYY/MM/DD HH24:MI') AS stamp_ts,
    s.extracted:scoring:scores:timestamps:score::FLOAT      AS list_score
  FROM tm_handson.core.claim_photo_stamps s,
       LATERAL FLATTEN(input => s.extracted:response:timestamps) t
)
SELECT
  st.claim_id,
  st.stamp_text,
  c.accident_ts,
  st.stamp_ts::DATE = c.accident_ts::DATE AS same_day,
  st.list_score
FROM stamps st
JOIN tm_handson.core.claims c ON c.claim_id = st.claim_id
ORDER BY st.stamp_ts;
""")
    nb.md("2-6 の確認ポイント", """
**期待結果**: 5件（2026/11/03 15:42・15:33 が `same_day` TRUE、2026/10/29 16:16・15:30・15:39 が FALSE）。事故日は 2026-11-03 15:20 です。

`scores => TRUE` を付けると、リスト全体に対するスコア（0〜1）が入ります。リストの要素ごとのスコアは返りません。
""")
    nb.sql("2-7 写真の確認結果にまとめる", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.claim_photo_checks AS
WITH stamps AS (
  SELECT
    s.claim_id,
    t.value::STRING                                         AS stamp_text,
    TRY_TO_TIMESTAMP(t.value::STRING, 'YYYY/MM/DD HH24:MI') AS stamp_ts
  FROM tm_handson.core.claim_photo_stamps s,
       LATERAL FLATTEN(input => s.extracted:response:timestamps, OUTER => TRUE) t   -- 日時が1件も読めなかった場合も行を残す
),
stamp_check AS (
  SELECT
    st.claim_id,
    COUNT(*)                                                AS stamp_count,
    COUNT_IF(st.stamp_ts::DATE = c.accident_ts::DATE)       AS same_day_count,
    COALESCE(NULLIF(LISTAGG(st.stamp_text, ', '), ''), '読み取れず') AS stamps
  FROM stamps st
  JOIN tm_handson.core.claims c ON c.claim_id = st.claim_id
  GROUP BY st.claim_id
),
decision AS (
  SELECT
    f.claim_id,
    PARSE_JSON(AI_COMPLETE(
      model  => 'snowflake-decision',
      prompt => TO_JSON({
        'state': '【申告された事故状況】' || c.description || '\\n【写真から読み取った内容】' || f.photo_findings,
        'questions': {
          'damage_consistent': {
            'type': 'noul',
            'instructions': '写真から読み取れる車両の損傷は、申告された事故状況と矛盾しない'
          },
          'photo_usable': {
            'type': 'score',
            'instructions': '損害の確認に使える写真か',
            'criteria': ['損傷箇所が確認できない', '損傷箇所の一部が確認できる', '損傷箇所と程度がはっきり確認できる']
          }
        }
      })
    )) AS r
  FROM tm_handson.core.claim_photo_findings f
  JOIN tm_handson.core.claims c ON c.claim_id = f.claim_id
)
SELECT claim_id, '事故写真' AS doc_type, '写真の日時表示が事故日と一致する' AS check_item,
       stamps AS result, same_day_count < stamp_count AS needs_review
FROM stamp_check
UNION ALL
SELECT claim_id, '事故写真', '損傷が申告された事故状況と矛盾しない（確率）',
       TO_VARCHAR(ROUND(r:answers:damage_consistent:noul::FLOAT, 2)),
       COALESCE(r:answers:damage_consistent:noul::FLOAT < 0.7, TRUE)    -- 判定できなければ要確認
FROM decision
UNION ALL
SELECT claim_id, '事故写真', '損害の確認に使える写真か（0〜2）',
       TO_VARCHAR(ROUND(r:answers:photo_usable:score::FLOAT, 2)),
       COALESCE(r:answers:photo_usable:score::FLOAT < 1.0, TRUE)
FROM decision;

SELECT * FROM tm_handson.core.claim_photo_checks;
""")
    nb.md("2-7 の確認ポイント", """
**期待結果（2026-12-03 の検証、2回）**: 損傷の整合 0.71〜0.75（要確認ではない。閾値 0.7 に近いので、実行によっては要確認になる）、写真の使いやすさ 1.24〜1.37（要確認ではない）、日時表示は5件中3件が不一致で要確認。

「損傷は矛盾しない」と AI が判定しても、日時表示の不一致で人の確認に回ります。AI の判定と決まったルールの両方で見る理由です。`0.7` と `1.0` は仮の閾値で、Part 1 と同じく業務で決めます。

## 2-C 書類の確認結果を1つにまとめる
""")
    nb.sql("2-C 確認結果をまとめる", CONTEXT + """
-- 2-B を省略した場合に備えて、写真の確認結果がなければ用意してある見本を使う（作ってあれば何もしない）
CREATE TABLE IF NOT EXISTS tm_handson.core.claim_photo_checks AS
SELECT $1:claim_id::VARCHAR AS claim_id, $1:doc_type::VARCHAR AS doc_type, $1:check_item::VARCHAR AS check_item,
       $1:result::VARCHAR AS result, $1:needs_review::BOOLEAN AS needs_review
FROM """ + PREBUILT.format(name="claim_photo_checks") + """;

CREATE OR REPLACE TABLE tm_handson.core.claim_doc_checks AS
SELECT claim_id, doc_type, check_item, result, needs_review FROM tm_handson.core.claim_form_checks
UNION ALL
SELECT claim_id, doc_type, check_item, result, needs_review FROM tm_handson.core.claim_photo_checks;

SELECT * FROM tm_handson.core.claim_doc_checks ORDER BY claim_id, check_item;
""")
    nb.md("Part 2 のまとめ", """
**期待結果**: 7行（請求書4行、写真3行）。`needs_review` TRUE は3行（請求書の手荷物遅延・航空機遅延、写真の日時表示）。

**Part 2 の成果物**: `CLAIM_FORM_EXTRACT`、`CLAIM_FORM_CHECKS`、`CLAIM_PHOTO_FINDINGS`、`CLAIM_PHOTO_STAMPS`、`CLAIM_PHOTO_CHECKS`、`CLAIM_DOC_CHECKS` → Part 5 の `get_policy_detail` が `document_checks` として返す
""")
    nb.save("02_part2_documents.ipynb")


def part3() -> None:
    nb = Notebook()
    nb.md("Part 3 約款を引けるようにする", """
# Part 3 約款を引けるようにする（25分。3-1d の AGENTIC の処理に4分ほど加わる。3-5 は省略可、3-6 は任意）

「法律相談の費用は出ますか？」「旅行中にスマホが壊れたら？」に答えるため、約款を**商品と版ごと**に検索できるようにします。約款は2商品×2版の4冊（142ページと164ページ）です。

| 版ID | 約款 | 適用 |
|---|---|---|
| ICHI_AUTO_2601 | 1日自動車保険 約款集 | 2026年1月1日以降始期 |
| ICHI_AUTO_2610 | 1日自動車保険 約款集 | 2026年10月1日以降始期 |
| OVERSEAS_2404 | 海外旅行保険普通保険約款および特約 | 2024年4月1日以降始期 |
| OVERSEAS_2607 | 海外旅行保険普通保険約款および特約 | 2026年7月1日以降始期 |

**学ぶこと**: AI_PARSE_DOCUMENT での PDF の取り出し方（モード・ページ分割・ページ指定）と結果の形、版の差分の見つけ方と限界、商品と版のメタデータを付けた Cortex Search、AI_EXTRACT の表抽出
""")
    nb.guide(3, "overview")
    nb.md("3-1 の説明", """
## 3-1 AI_PARSE_DOCUMENT で約款 PDF を取り出す

AI_PARSE_DOCUMENT は、ステージ上のファイルを `TO_FILE('@ステージ', 'ファイル名')` で受け取り、本文を JSON で返します。主なオプションは次の3つです。

| オプション | 値 | 意味 |
|---|---|---|
| `mode` | `'OCR'`（既定）/ `'LAYOUT'` | OCR は文字だけ。LAYOUT は見出しや表の構造を保った Markdown で返す |
| `page_split` | `TRUE` | ページごとに分けて `pages` 配列で返す（長い PDF はこれを使う） |
| `page_filter` | `[{'start': 60, 'end': 61}]` | 処理するページの範囲（0始まり、end は含まない）。指定すると page_split も有効になる |

処理したページ数で課金されるので、まず **1ページだけ** 試して結果の形を確かめます。1日自動車保険（2610版）の PDF p.61（index 60）を、この後の全ページ抽出と同じ LAYOUT モードで取り出します。
""")
    nb.py("3-1 取り出す元の PDF ページを見る", """
# 次のセルで AI_PARSE_DOCUMENT にかける PDF p.61（index 60）を、そのまま画像で表示する
# 元のページと抽出結果（layout_content）を見比べて、見出し・表・本文がどう取り出されるかを確かめる
%pip install -q pypdfium2

from snowflake.snowpark.context import get_active_session
import pypdfium2 as pdfium

session = get_active_session()

STAGE_FILE = '@tm_handson.shared.docs/ichinichi_yakkan_261001.pdf'
PAGE_INDEX = 60  # 0 始まり。次のセルの page_filter {'start': 60, 'end': 61} と同じページ

with session.file.get_stream(STAGE_FILE) as f:
    pdf = pdfium.PdfDocument(f.read())

print(f'{STAGE_FILE}  全 {len(pdf)} ページ中 p.{PAGE_INDEX + 1}（index {PAGE_INDEX}）')
display(pdf[PAGE_INDEX].render(scale=1.5).to_pil())
""")
    nb.sql("3-1 1ページだけ取り出して結果の形を見る", CONTEXT + """
-- PDF p.61（index 60）だけを LAYOUT モードで取り出す（処理は1ページ分）
WITH parsed AS (
  SELECT
    AI_PARSE_DOCUMENT(
      TO_FILE('@tm_handson.shared.docs', 'ichinichi_yakkan_261001.pdf'),
      {'mode': 'LAYOUT', 'page_filter': [{'start': 60, 'end': 61}]}
    ) AS layout_json
)
SELECT
  layout_json,                                   -- 結果の JSON 全体（metadata と pages）
  layout_json:metadata:pageCount::INT          AS page_count,       -- PDF 全体のページ数
  layout_json:metadata:processedPageCount::INT AS processed_pages,  -- 実際に処理（課金）したページ数
  layout_json:pages[0]:index::INT              AS page_index,       -- 0 始まりのページ番号
  layout_json:pages[0]:content::STRING         AS layout_content
FROM parsed;
""")
    nb.md("3-1 の確認ポイント", """
**確認ポイント**

- 結果は `{"metadata": {"pageCount": 142, "processedPageCount": 1}, "pages": [{"index": 60, "content": "..."}]}` の形です。`:` と `[0]` で JSON の中を取り出せます
- `index` は PDF の中の位置（0始まり）です。PDF p.61 は index 60。約款に印刷されたページ番号（表記 60／141）とは別物です
- `layout_content` では、用語の定義が `| ② | 法律相談 | … |` の Markdown の表になり、条の見出しは `# 第5条（…）` になります
- 参考: `'mode': 'OCR'` にすると文字だけが返ります。表の区切りや見出しの印はなくなり、「ｱ.」の半角カナや「第１条の４」の全角数字も PDF のまま出ます。約款は表が多く、Markdown の表のほうがチャンク化や検索で扱いやすいので、このハンズオンでは LAYOUT を使います

## 3-1b 4冊の全ページを取り出して、1ページ1行の表にする

文書マスタ `SHARED.YAKKAN_DOCUMENTS` の4行それぞれに AI_PARSE_DOCUMENT をかけ、`page_split` で返った `pages` 配列を `LATERAL FLATTEN` で1ページ1行に展開します。表記ページは、文書マスタの `page_offset`（表紙などのずれ）で PDF ページから換算します。
""")
    nb.sql("3-1b PDF一覧を確認", """
SELECT * FROM tm_handson.shared.yakkan_documents;
""")
    nb.sql("3-1b 全ページを取り出して YAKKAN_PAGES を作る", CONTEXT + """
-- 4冊で 612 ページを処理する（5分ほどかかる）
CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_pages
  COMMENT = '約款のページごとの本文（AI_PARSE_DOCUMENT LAYOUT・page_split）'
AS
WITH parsed AS (
  SELECT
    d.version_id,
    d.product_code,
    d.page_offset,
    AI_PARSE_DOCUMENT(
      TO_FILE('@tm_handson.shared.docs', d.relative_path),
      {'mode': 'LAYOUT', 'page_split': TRUE}
    ) AS j
  FROM tm_handson.shared.yakkan_documents d
)
SELECT
  p.version_id,
  p.product_code,
  f.value:index::INT            AS page_index,   -- 0 始まり
  f.value:index::INT + 1        AS pdf_page,
  IFF(f.value:index::INT + 1 - p.page_offset >= 1,
      f.value:index::INT + 1 - p.page_offset, NULL) AS printed_page,  -- 表記ページ。表紙など番号のないページは NULL
  f.value:content::STRING       AS content
FROM parsed p,
     LATERAL FLATTEN(input => p.j:pages) f;

SELECT * FROM tm_handson.knowledge.yakkan_pages;
""")
    nb.sql("3-1b 版ごとのページ数を数える", """
SELECT version_id, COUNT(*) AS pages, SUM(LENGTH(content)) AS chars
FROM tm_handson.knowledge.yakkan_pages
GROUP BY version_id
ORDER BY version_id;
""")
    nb.md("3-1b の確認ポイント", """
**期待結果**: 版ごとに 142 / 142 / 164 / 164 ページ（合計 612）

- `LATERAL FLATTEN(input => p.j:pages)` で、`pages` 配列の要素1つが1行になります。`f.value` が `{"index": …, "content": …}` です
- ここで作った `KNOWLEDGE.YAKKAN_PAGES` が、3-2 以降の材料です

> 時間が押した場合は、上のセルの代わりに次の SQL を新しいセルに貼り付けて実行し、事前に取り出してある結果（Part 0 でステージ `@tm_handson.shared.prebuilt` に置いた `yakkan_pages.json`）を使ってください。

```sql
""" + PREBUILT_YAKKAN_PAGES + """
```

次のセルで、取り出したページを版で並べて読みます。
""")
    nb.sql("3-1c 取り出したページをバージョンで並べる", CONTEXT + """
-- 1日自動車保険の法律相談の定義（PDF p.61）と、海外旅行保険の携行品の対象外の物（PDF p.47）を2版並べる
SELECT version_id, pdf_page, printed_page, content
FROM tm_handson.knowledge.yakkan_pages
WHERE (product_code = 'ICHINICHI_AUTO'  AND pdf_page = 61)
   OR (product_code = 'OVERSEAS_TRAVEL' AND pdf_page = 47)
ORDER BY version_id;
""")
    nb.md("3-1c の確認ポイント", """
**確認ポイント**

- 1ページ1行の表にしたので、同じページをバージョンで並べて読めます
- 1日自動車保険 p.61: 2601版は「行政書士法**第1条の3**第1項第4号」、2610版は「**第1条の4**第1項第4号」
- 海外旅行保険 p.47: 2607版にだけ「⑫ その他下欄記載の物」と「携帯電話、スマートフォン、ノート型パソコン…」があります
- 表記ページは商品でずれが違います（1日自動車保険は PDF ページ − 1、海外旅行保険は PDF ページ − 2）。3-1b で文書マスタの `page_offset` を使って換算しました

## 3-1d 図のあるページだけを AGENTIC モードで読む

LAYOUT モードでは、図は `![img-0.jpeg](img-0.jpeg)` という**画像の参照**として本文に残るだけで、図の中に書かれていることは本文に入りません。約款では、後遺障害等級表の「注2 関節（等）の説明図」がこれに当たります（1日自動車保険 p.52、海外旅行保険 p.27・p.116）。海外旅行保険の約款は、等級表で「上肢の3大関節」という言葉を使いますが、どの関節が含まれるかは本文に書かれていません。別表2 の注1 は「『手関節』および『足関節』については別表1・注2の図に示すところによります」と、図を根拠にしています。

`'mode': 'AGENTIC'` は、本文と表は LAYOUT と同じ形で返し、さらに図・グラフ・表の画像を**種類で分類**して（`image_type`）、種類ごとの決まった形で中身を返します。

| `image_type` | `details` の中身（公式ドキュメントの想定スキーマ） |
|---|---|
| `diagram` | 部品（`components` の `label`）、つながり（`connections`）、図の目的（`purpose`） |
| `chart` | グラフの種類、軸、系列と値（`series[].points`） |
| `table` | 列見出し（`columns`）と行（`rows`） |
| `other` など | 見えている文字（`visible_text`）と説明 |

AGENTIC は1ページあたりの料金が LAYOUT より高いので（2026-11-20 改定の Credit Consumption Table では、1,000ページあたり AGENTIC 8.18、LAYOUT 3.66 AI Credits）、**3-1b の結果に画像の参照があるページだけ**を選び、`FL_FILTER_PAGES` に行ごとのページの範囲を渡して読みます。

> AGENTIC モードは Preview（Open）です。図の結果はベストエフォートで、決まった形で返る保証はありません（公式ドキュメント）。使う項目は、使う前に確かめます。
""")
    nb.guide(3, "3-1d")
    nb.sql("3-1d 画像の参照があるページを見つける", CONTEXT + """
-- 3-1b の LAYOUT の結果で、本文に画像の参照（![img-…](…)）が入っているページ
SELECT version_id, pdf_page, printed_page,
       REGEXP_COUNT(content, '!\\\\[img-[0-9]+') AS image_refs
FROM tm_handson.knowledge.yakkan_pages
WHERE content LIKE '%![img-%'
ORDER BY version_id, pdf_page;
""")
    nb.sql("3-1d 図のあるページだけを AGENTIC で読む", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_figures
  COMMENT = '約款の図（AI_PARSE_DOCUMENT AGENTIC。3-1b で画像の参照があったページだけ）'
AS
WITH ranges AS (
  -- 版ごとに、画像の参照があるページの範囲を配列にする（例: [{'start': 51, 'end': 52}]）
  SELECT d.version_id, d.product_code, d.relative_path, d.page_offset,
         ARRAY_AGG(OBJECT_CONSTRUCT('start', p.page_index, 'end', p.page_index + 1)) AS page_ranges
  FROM tm_handson.knowledge.yakkan_pages p
  JOIN tm_handson.shared.yakkan_documents d ON d.version_id = p.version_id
  WHERE p.content LIKE '%![img-%'
  GROUP BY d.version_id, d.product_code, d.relative_path, d.page_offset
),
parsed AS (
  SELECT r.*,
         AI_PARSE_DOCUMENT(
           FL_FILTER_PAGES(TO_FILE('@tm_handson.shared.docs', r.relative_path), r.page_ranges),
           {'mode': 'AGENTIC', 'page_split': TRUE}
         ) AS j
  FROM ranges r
)
SELECT
  p.version_id,
  p.product_code,
  pg.value:index::INT + 1                              AS pdf_page,
  pg.value:index::INT + 1 - p.page_offset              AS printed_page,
  im.value:id::STRING                                  AS image_id,
  im.value:results:image_type::STRING                  AS image_type,
  im.value:results:summary::STRING                     AS summary_en,   -- 要約（検証では英語で返った）
  im.value:results:details                             AS details,
  COALESCE(im.value:results:description::STRING = 'error', FALSE) AS is_error   -- 図ごとの失敗の印
FROM parsed p,
     LATERAL FLATTEN(input => p.j:pages) pg,
     LATERAL FLATTEN(input => pg.value:images) im;

SELECT version_id, pdf_page, image_id, image_type, summary_en, details
FROM tm_handson.knowledge.yakkan_figures
ORDER BY version_id, pdf_page, image_id;
""")
    nb.md("3-1d の確認ポイント", """
**期待結果（2026-11-27 の検証）**: 7ページ（1日自動車保険 p.52 が2版、海外旅行保険 p.27・p.116 が2版、海外旅行保険 2607版の p.164）、図は13個。処理に4分ほどかかりました

- 関節の説明図は `diagram` に分類され、`details:components` に「肩関節」「ひじ関節」「手関節」「股関節」「ひざ関節」「足関節」「上肢の3大関節」「下肢の3大関節」「遠位指節間関節」「リスフラン関節」などのラベルが入ります。LAYOUT の本文には「手」「足」しか残っていません
- p.164 の二次元コードは `other` です。中身（URL）は読まれません
- `summary_en` は、検証では英語で返りました（どの言語で返るかは公式ドキュメントに書かれていません）。次のセルで日本語にします
- 結果は実行ごとに少し変わります。検証では、ラベルが「足関節」でなく「足首関節」になる、旧字体（「關節」）で返る、要約が「中国語の注釈」と誤る、部品が空の図がある、といった違いが出ました。部品どうしのつながり（`connections`）は図と実行によって0〜18件と違い、「上肢の3大関節 → 手関節」のように3大関節と各関節を結んだ図もあれば、空の図もありました

> AGENTIC モードが使えない場合や時間が押した場合は、上のセルの代わりに次の SQL を新しいセルに貼り付けて実行し、事前に取り出してある結果（`@tm_handson.shared.prebuilt` の `yakkan_figures.json`）を使ってください。

```sql
""" + PREBUILT_YAKKAN_FIGURES + """
```

## 3-1e 図を種類で分け、検索に入れる説明を作る

分類（`image_type`）を使って、図ごとに扱いを決めます。中身のある種類（`diagram`・`chart`・`table`・`infographic`）だけを残し、二次元コード・ロゴ・イラスト（`other`・`photo_with_text` など）や失敗の印のある図は検索に入れません。残した図は、要約を AI_TRANSLATE で日本語にし、図の中のラベルを並べて「図の説明」の文章にします。
""")
    nb.sql("3-1e 図を種類で数える", CONTEXT + """
SELECT image_type, COUNT(*) AS images,
       LISTAGG(DISTINCT version_id || ' p.' || pdf_page, ', ') AS pages
FROM tm_handson.knowledge.yakkan_figures
GROUP BY image_type
ORDER BY images DESC;
""")
    nb.sql("3-1e 中身のある図だけを、日本語の説明にする", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_figure_notes
  COMMENT = '約款の図の説明（AGENTIC の結果のうち、中身のある種類だけ。要約は日本語に翻訳）'
AS
WITH labels AS (
  -- diagram の部品のラベル（chart・table には components がないので、ラベルは NULL になる）
  SELECT f.version_id, f.pdf_page, f.image_id,
         NULLIF(LISTAGG(DISTINCT c.value:label::STRING, '、'), '') AS labels
  FROM tm_handson.knowledge.yakkan_figures f,
       LATERAL FLATTEN(input => f.details:components, OUTER => TRUE) c
  GROUP BY f.version_id, f.pdf_page, f.image_id
),
kept AS (
  SELECT f.version_id, f.product_code, f.pdf_page, f.printed_page, f.image_id, f.image_type, l.labels,
         AI_TRANSLATE(f.summary_en, 'en', 'ja') AS summary_ja
  FROM tm_handson.knowledge.yakkan_figures f
  JOIN labels l ON l.version_id = f.version_id AND l.pdf_page = f.pdf_page AND l.image_id = f.image_id
  WHERE f.image_type IN ('diagram', 'chart', 'table', 'infographic')   -- 中身のある種類だけを残す
    AND NOT f.is_error
)
SELECT
  version_id, product_code, pdf_page, printed_page, image_id, image_type, summary_ja, labels,
  '図の説明（AI が図から読み取った内容。原本の図で確かめること）: ' || summary_ja
    || IFF(labels IS NULL, '', ' 図の中のラベル: ' || labels) AS figure_note
FROM kept;

SELECT version_id, pdf_page, image_id, figure_note
FROM tm_handson.knowledge.yakkan_figure_notes
ORDER BY version_id, pdf_page, image_id;
""")
    nb.md("3-1e の確認ポイント", """
**期待結果（2026-11-27 の検証）**: 種類は `diagram` 12、`other` 1。説明になるのは `diagram` の12個です

- 要約は日本語になり、「図の中のラベル」に関節名が並びます。この文章を 3-3 でチャンクにして、検索サービスに入れます
- 部品が空で返った図は、要約だけの説明になります
- 図の説明は AI が図から読み取ったものです。チャンクに「原本の図で確かめること」と書き込んでおき、エージェントにもそう伝えさせます（Part 5）

## 3-2 改定箇所を見つける
文書番号・組版用の管理番号・空白を除いたうえで、同じ商品の旧版と新版の同じページ同士を比べます。
""")
    nb.guide(3, "3-2")
    nb.sql("3-2 版の差分ページを見つける", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_diff AS
WITH pairs AS (
  SELECT 'ICHI_AUTO_2601' AS old_version, 'ICHI_AUTO_2610' AS new_version
  UNION ALL SELECT 'OVERSEAS_2404', 'OVERSEAS_2607'
),
norm AS (
  SELECT
    version_id,
    product_code,
    page_index,
    content,
    REGEXP_REPLACE(
      REGEXP_REPLACE(
        REGEXP_REPLACE(content, '[0-9０-９]{4}[-－ー][GＧ][JＪ][0-9０-９]{2}[-－ー][0-9０-９]{5}[-－ー][0-9０-９]{6}', ''),  -- 文書番号
        '[0-9]{8}_[0-9]{8}_[0-9]{2}_\\\\S*', ''),                                    -- 組版用の管理番号
      '\\\\s', '') AS body
  FROM tm_handson.knowledge.yakkan_pages
)
SELECT o.product_code, o.version_id AS old_version, n.version_id AS new_version,
       o.page_index, o.content AS old_content, n.content AS new_content
FROM pairs pr
JOIN norm o ON o.version_id = pr.old_version
JOIN norm n ON n.version_id = pr.new_version AND n.page_index = o.page_index
WHERE o.body <> n.body;

SELECT product_code, COUNT(*) AS diff_pages,
       LISTAGG(page_index + 1, ', ') WITHIN GROUP (ORDER BY page_index) AS pdf_pages
FROM tm_handson.knowledge.yakkan_diff
GROUP BY product_code;
""")
    nb.md("3-2 の確認ポイント", """
**期待結果**: 1日自動車保険 25ページ前後、海外旅行保険 100ページ前後（検証では 24・102 ページと 26・101 ページ。3-1b で抽出し直すたびに少し変わる）

- 1日自動車保険の**本当の改定**は、表紙を除くと p.61・p.70 の行政書士法の条番号だけです（原本の PDF で全ページを比べて確認）。残りの約20ページは、**AI が文字を読み取るときのゆらぎ**（「ア」→「7」、「(3)」→「③」、ページ番号の読み落とし、ページの一部の読み落とし）です
- ゆらぎは抽出のたびに出方が変わるので、差分のページ数も、隣の人と少し違うことがあります。本当の改定のページ（p.61・p.70）は毎回出ます
- 海外旅行保険は改定が多く、条文が増えてページもずれるため、ページ比較では絞れません

→ AI で取り出したテキストどうしを比べると、抽出のゆらぎも差分に出ます。**差分は「候補」として扱い、最終的には原本で確かめます**。次のセルで、候補を AI_COMPLETE に要約させます（海外旅行保険は、問い合わせに関わる携行品 p.47 と航空機遅延 p.73〜74 に絞る）。
""")
    nb.sql("3-2b 改定箇所を要約する", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_changes AS
SELECT
  product_code,
  old_version,
  new_version,
  page_index + 1 AS pdf_page,
  AI_COMPLETE(
    'claude-sonnet-5-5',
    PROMPT('次の2つの約款ページ（OCR で取り出した Markdown）の違いを、条文名と「変更前 → 変更後」の形で3行以内にまとめてください。改行・空白・表の罫線・ページ番号・文書番号の違いと、文字認識のゆらぎ（「ア」と「7」、「(3)」と「③」、「．」と「.」のような見た目の似た文字の違い）は無視し、約款の内容の違いがなければ「実質的な変更なし」とだけ答えてください。\\n[変更前]\\n{0}\\n[変更後]\\n{1}',
           old_content, new_content)
  ) AS change_summary,
  FALSE AS confirmed   -- 人が原本で確かめたら TRUE にする
FROM tm_handson.knowledge.yakkan_diff
WHERE product_code = 'ICHINICHI_AUTO'
   OR (product_code = 'OVERSEAS_TRAVEL' AND page_index + 1 IN (47, 73, 74));   -- 携行品 第4条、航空機遅延 第1〜3条

SELECT product_code, pdf_page, change_summary
FROM tm_handson.knowledge.yakkan_changes
ORDER BY product_code, pdf_page;
""")
    nb.md("3-2b の確認ポイント", """
**確認ポイント**: p.61・p.70 は行政書士法の条番号の変更、p.47 は携行品の保険の対象に含まれない物の追加（携帯電話・スマートフォン・ノート型パソコンなど）、p.73〜74 は航空機遅延の支払区分の変更（食事代 5,000円の区分がなくなる）と要約されます。多くのページは「実質的な変更なし」になりますが、**ゆらぎを改定と取り違えた要約も数ページ残ります**（どのページかは抽出ごとに変わる。検証では p.7・18 など）。

このテーブルは Part 5 でエージェントが「版によって何が変わったか」を調べるツール（`get_yakkan_versions`）から読みます。そこで、**人が原本で確かめた改定だけ**を `confirmed = TRUE` にします。ハンズオンでは、原本で確かめた見本（`SHARED.YAKKAN_CHANGES`）と同じページを確定します。
""")
    nb.sql("3-2c 原本で確かめた改定を確定する", CONTEXT + """
-- 原本で確かめた見本（Part 0 でステージに置いた yakkan_changes.json）を表にする
CREATE OR REPLACE TABLE tm_handson.shared.yakkan_changes
  COMMENT = '約款の改定箇所の要約（原本で確認した見本）'
AS
SELECT $1:product_code::VARCHAR AS product_code, $1:old_version::VARCHAR AS old_version,
       $1:new_version::VARCHAR AS new_version, $1:pdf_page::INT AS pdf_page,
       $1:change_summary::VARCHAR AS change_summary, $1:confirmed::BOOLEAN AS confirmed
FROM """ + PREBUILT.format(name="yakkan_changes") + """;

-- 原本で確かめた見本と、自分の要約を並べて比べる
SELECT k.product_code, k.pdf_page, k.change_summary AS my_summary,
       s.change_summary IS NOT NULL AS confirmed_in_sample
FROM tm_handson.knowledge.yakkan_changes k
LEFT JOIN tm_handson.shared.yakkan_changes s
  ON s.product_code = k.product_code AND s.pdf_page = k.pdf_page
WHERE k.change_summary NOT LIKE '%実質的な変更なし%'
ORDER BY k.product_code, k.pdf_page;

-- 見本の確認結果を反映する（原本で改定を確かめたページだけを確定）
UPDATE tm_handson.knowledge.yakkan_changes k
SET confirmed = TRUE
FROM tm_handson.shared.yakkan_changes s
WHERE s.product_code = k.product_code AND s.pdf_page = k.pdf_page;

SELECT product_code, pdf_page, confirmed FROM tm_handson.knowledge.yakkan_changes WHERE confirmed ORDER BY 1, 2;
""")
    nb.md("3-3 の説明", """
**期待結果**: 確定は5行（ICHINICHI_AUTO p.61・70、OVERSEAS_TRAVEL p.47・73・74）

## 3-3 版の情報を付けてチャンク化し、検索サービスを作る
ページ本文をチャンクに分け、版・商品・ページの情報を付けます。チャンクの先頭に出典を書き込み、検索結果だけで出典が分かるようにします。3-1e で作った図の説明も、図1つを1つのチャンク（`chunk_type = 'figure'`）として足します。
""")
    nb.guide(3, "3-3")
    nb.sql("3-3 チャンク化する", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.knowledge.yakkan_chunks AS
WITH pages AS (
  SELECT p.*, d.title, d.relative_path
  FROM tm_handson.knowledge.yakkan_pages p
  JOIN tm_handson.shared.yakkan_documents d ON d.version_id = p.version_id
),
text_chunks AS (
  SELECT
    pages.version_id,
    pages.product_code,
    pages.title,
    pages.relative_path,
    pages.pdf_page,
    pages.printed_page,
    c.index AS chunk_no,
    '【' || pages.title || ' 表記' || COALESCE(pages.printed_page::STRING, '番号なし') || '（PDF p.' || pages.pdf_page || '）】\\n' || c.value::STRING AS chunk,
    'text' AS chunk_type
  FROM pages,
       LATERAL FLATTEN(input => SNOWFLAKE.CORTEX.SPLIT_TEXT_RECURSIVE_CHARACTER(pages.content, 'markdown', 1500, 200)) c
),
figure_chunks AS (
  -- 3-1e の図の説明を、図1つを1チャンクにする（chunk_no は本文と重ならないよう 1000 から）
  SELECT
    f.version_id,
    f.product_code,
    d.title,
    d.relative_path,
    f.pdf_page,
    f.printed_page,
    1000 + ROW_NUMBER() OVER (PARTITION BY f.version_id, f.pdf_page ORDER BY f.image_id) AS chunk_no,
    '【' || d.title || ' 表記' || f.printed_page || '（PDF p.' || f.pdf_page || '）の図】\\n' || f.figure_note AS chunk,
    'figure' AS chunk_type
  FROM tm_handson.knowledge.yakkan_figure_notes f
  JOIN tm_handson.shared.yakkan_documents d ON d.version_id = f.version_id
)
SELECT * FROM text_chunks
UNION ALL
SELECT * FROM figure_chunks;

SELECT version_id, chunk_type, COUNT(*) AS chunks
FROM tm_handson.knowledge.yakkan_chunks
GROUP BY version_id, chunk_type
ORDER BY version_id, chunk_type;
""")
    nb.sql("3-3b 検索サービスを作る", CONTEXT + """
-- 版（version_id）と商品（product_code）で絞り込める約款検索サービス（検証では作成に25秒ほどかかった）
-- chunk_type（本文 text／図 figure）でも絞れるようにし、図を入れた効果を 3-4c で比べる
CREATE OR REPLACE CORTEX SEARCH SERVICE tm_handson.knowledge.yakkan_search
  ON chunk
  ATTRIBUTES version_id, product_code, chunk_type
  WAREHOUSE = handson_wh
  TARGET_LAG = '1 day'
  EMBEDDING_MODEL = 'snowflake-arctic-embed-l-v2.0'
AS
  SELECT chunk, version_id, product_code, chunk_type, title, relative_path, pdf_page, printed_page
  FROM tm_handson.knowledge.yakkan_chunks;
""")
    nb.md("3-4 の説明", """
> **画面で作る場合**: 同じ検索サービスは、Snowsight の **AI » 検索** の右上の **作成** から画面でも作れます。テーブルを選び、検索する列（`chunk`）・結果に返す列・絞り込みに使う列（`version_id`、`product_code`、`chunk_type`）・更新の間隔（ターゲットラグ）を順に選ぶだけです。データにステージのファイルを直接指定する方法もあります（Preview）。一方で、複数のデータを組み合わせる、変換してから登録する、埋め込みモデルを選ぶ、といった調整は SQL で行います（公式ドキュメント）。このハンズオンでは、約款のページを版の情報付きでチャンクにし、図の説明も足すため、SQL で作っています。

## 3-4 商品とバージョンで絞って検索する
同じ質問をバージョン（版）を変えて検索し、結果の条番号が変わることを確認します。
""")
    nb.guide(3, "3-4")
    nb.sql("3-4 1日自動車保険を版で絞って検索", CONTEXT + """
SELECT PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'tm_handson.knowledge.yakkan_search',
  '{"query": "法律相談の定義 行政書士が行う相談", "columns": ["chunk", "version_id", "pdf_page"],
    "filter": {"@eq": {"version_id": "ICHI_AUTO_2601"}}, "limit": 3}'
))['results'] AS results;
-- version_id を ICHI_AUTO_2610 に変えて再実行する
""")
    nb.sql("3-4b 海外旅行保険を商品と版で絞って検索", CONTEXT + """
SELECT PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
  'tm_handson.knowledge.yakkan_search',
  '{"query": "携行品 保険の対象に含まれない物 スマートフォン", "columns": ["chunk", "version_id", "pdf_page"],
    "filter": {"@and": [{"@eq": {"product_code": "OVERSEAS_TRAVEL"}}, {"@eq": {"version_id": "OVERSEAS_2607"}}]}, "limit": 3}'
))['results'] AS results;
-- version_id を OVERSEAS_2404 に変えて再実行する
""")
    nb.sql("3-4c 図を入れる前と後で検索結果を比べる", CONTEXT + """
-- 同じ質問を、本文のチャンクだけ（図を入れる前）と、図のチャンクも含めた場合で検索する（海外旅行保険 2404版）
-- SEARCH_PREVIEW の2番目の引数は定数で書く（列や式は使えない）
WITH r AS (
  SELECT '1 本文だけ' AS search_target, PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
    'tm_handson.knowledge.yakkan_search',
    '{"query": "手首は上肢の3大関節に入りますか", "columns": ["chunk", "pdf_page", "chunk_type"],
      "filter": {"@and": [{"@eq": {"version_id": "OVERSEAS_2404"}}, {"@eq": {"chunk_type": "text"}}]}, "limit": 3}'
  ))['results'] AS results
  UNION ALL
  SELECT '2 図も含める', PARSE_JSON(SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
    'tm_handson.knowledge.yakkan_search',
    '{"query": "手首は上肢の3大関節に入りますか", "columns": ["chunk", "pdf_page", "chunk_type"],
      "filter": {"@eq": {"version_id": "OVERSEAS_2404"}}, "limit": 3}'
  ))['results']
)
SELECT r.search_target, x.index + 1 AS rank, x.value:pdf_page::INT AS pdf_page, x.value:chunk_type::STRING AS chunk_type,
       LEFT(x.value:chunk::STRING, 200) AS chunk_head
FROM r, LATERAL FLATTEN(input => r.results) x
ORDER BY r.search_target, rank;
""")
    nb.md("3-4 の確認ポイント", """
**期待結果**

- 1日自動車保険: どちらの版も PDF p.61 が1位。2601版は「第1条の3第1項第4号」、2610版は「第1条の4第1項第4号」を含む
- 海外旅行保険: どちらの版も携行品損害担保特約 第4条（PDF p.47）が1位。2607版には「携帯電話、スマートフォン、ノート型パソコン」があり、2404版にはない

**確認ポイント**

- フィルタなしで検索すると、商品も版も混ざります → 契約に紐づく適切な約款を選ぶには、**検索の前に商品と版を決める**必要があります（Part 5 でプロシージャが商品と版を返す理由）
- 版によって「書いてあること」だけでなく「書いていないこと」も答えになります。2404版でスマートフォンが対象外に挙がっていないことは、検索結果に「ない」ことでしか分かりません。エージェントには断定させず、担当者の確認に回す条件をスキルに書きます（Part 5）
- 3-4c: 本文だけでは、等級表のページ（検証では PDF p.116・p.25・p.24）しか引けず、どの関節が3大関節かは書かれていません。図も含めると、「注2 関節等の説明図」の図のチャンク（検証では PDF p.27・p.116）が1位・2位に入ります。Part 5 のエージェントはこの検索サービスをそのまま使うので、図にしかない情報も答えの根拠にできます
- 検索文によって順位は変わります。検証では、「後遺障害 上肢の3大関節 手首 手関節」のように単語を並べると、図のチャンクは10位でした。query を書き換えて試してみてください

## 3-5 用語の定義を取り出す（Part 4 への受け渡し・省略可）

1日自動車保険（2610版）の普通保険約款【用語の定義】の表（PDF p.3〜8 の6ページ）を、AI_EXTRACT で**表の形のまま**取り出し、1語1行のテーブル `KNOWLEDGE.GLOSSARY_CANDIDATES` にします。Part 4-3（参考）で中身を見ます。業務用語の正式な定義を Business Ontology に登録する流れは Part 8 で体験します。

まず1ページだけ取り出して結果の形を確かめ（3-5）、同じ指定で6ページを取り出します（3-5b）。

> 時間が押したら飛ばしてください。飛ばした場合は、Part 4-3 の前に次の SQL を新しいセルに貼り付けて実行し、同じ SQL で取り出しておいた結果（`@tm_handson.shared.prebuilt` の `glossary_candidates.json`）を使います。

```sql
""" + PREBUILT_GLOSSARY + """
```
""")
    nb.sql("3-5 用語の定義表を表として取り出す（省略可）", CONTEXT + """
-- 普通保険約款【用語の定義】表の1ページ目（PDF p.3、表記2/141）を表として抽出する
SELECT AI_EXTRACT(
  file => FL_FILTER_PAGES(TO_FILE('@tm_handson.shared.docs', 'ichinichi_yakkan_261001.pdf'),
                          [{'start': 2, 'end': 3}]),
  responseFormat => {
    'schema': {'type': 'object', 'properties': {
      'terms': {
        'description': '普通保険約款【用語の定義】の表',
        'type': 'object',
        'column_ordering': ['term', 'definition'],
        'properties': {
          'term':       {'description': '用語', 'type': 'array'},
          'definition': {'description': '定義', 'type': 'array'}
        }
      }
    }}
  },
  scores => TRUE
) AS extracted;
""")
    nb.md("3-5 の確認ポイント", """
**確認ポイント**: `response:terms` の `term` と `definition` が、表の行の数だけの配列で返ります（同じ番号が同じ行）。2-3 の表の取り出しと同じ形です。

次のセルで、同じ指定を6ページに1ページずつかけ（AI_EXTRACT の呼び出しは6回）、`LATERAL FLATTEN` で1語1行に展開します。
""")
    nb.sql("3-5b 6ページ分を取り出して GLOSSARY_CANDIDATES を作る（省略可）", CONTEXT + """
-- 用語の定義表の6ページ（PDF p.3〜8 = index 2〜7）を1ページずつ表として抽出し、1語1行にする
CREATE OR REPLACE TABLE tm_handson.knowledge.glossary_candidates
  COMMENT = '約款の用語の定義の候補（AI_EXTRACT で普通保険約款【用語の定義】の表から抽出）'
AS
WITH pages AS (
  SELECT column1 AS page_index FROM VALUES (2), (3), (4), (5), (6), (7)
),
extracted AS (
  SELECT
    page_index,
    AI_EXTRACT(
      file => FL_FILTER_PAGES(TO_FILE('@tm_handson.shared.docs', 'ichinichi_yakkan_261001.pdf'),
                              [{'start': page_index, 'end': page_index + 1}]),
      responseFormat => {
        'schema': {'type': 'object', 'properties': {
          'terms': {
            'description': '普通保険約款【用語の定義】の表',
            'type': 'object',
            'column_ordering': ['term', 'definition'],
            'properties': {
              'term':       {'description': '用語', 'type': 'array'},
              'definition': {'description': '定義', 'type': 'array'}
            }
          }
        }}
      }
    ) AS j
  FROM pages
)
SELECT
  t.value::STRING                                     AS term,
  GET(e.j:response:terms:definition, t.index)::STRING AS definition,   -- term と同じ番号の定義
  '１日自動車保険 約款集（2026年10月1日以降始期用） 普通保険約款【用語の定義】 PDF p.' || (e.page_index + 1) AS source_ref
FROM extracted e,
     LATERAL FLATTEN(input => e.j:response:terms:term) t;

-- 「借用自動車」は用語の定義表ではなく賠償責任条項 第2条（PDF p.9〜10）で定義されている。
-- 定義の本体が表で、AI の読み取りで記号（ア・イ）が崩れるため、人が原本を読んで要約した1行を足す
INSERT INTO tm_handson.knowledge.glossary_candidates VALUES (
  '借用自動車',
  '次のすべてに該当する自動車または原動機付自転車をいいます。①記名被保険者が、正当な権利を有する者の承諾を得て使用または管理中のもの。②用途・車種が、自家用普通乗用車・自家用小型乗用車・自家用軽四輪乗用車・自家用貨物車（普通・小型・軽四輪）・特種用途自動車（キャンピング車）・二輪自動車・原動機付自転車のいずれかに該当するもの。ただし、記名被保険者、その配偶者・同居の親族、記名被保険者が役員となっている法人が所有するものを含みません。',
  '１日自動車保険 約款集（2026年10月1日以降始期用） 普通保険約款 賠償責任条項 第2条 PDF p.9〜10（原本から要約）'
);

SELECT term, definition, source_ref
FROM tm_handson.knowledge.glossary_candidates
ORDER BY source_ref, term;
""")
    nb.md("Part 3 のまとめ", """
**期待結果（2026-12-03 の検証）**: 53語（表から取り出した52語と、人が足した「借用自動車」）。処理は20秒ほどでした

**確認**: 「医学的他覚所見」「医師等」「既経過期間」「記名被保険者」「告知事項」などが含まれます。「借用自動車」は用語の定義表ではなく賠償責任条項 第2条（PDF p.9〜10）で定義されており、定義の本体が表で AI の読み取りで記号が崩れるため、原本から要約した1行を `INSERT` で足しています。AI で取り出した候補に、人が原本で確かめた行を足して仕上げる例です。

- 用語は毎回同じでも、**定義の文は実行ごとに少し変わり、語を読み違えることがあります**。検証では、「傷害」の「急激かつ偶然な」が「偶発的な」に、「足りる」が「足る」に、別の実行では「親族」の「婚姻関係と異ならない」が「異なる」になりました。意味が逆になる読み違いもあるので、Part 4 で用語の正式な定義として登録する前に、原本の PDF で確かめます

**Part 3 の成果物**: `YAKKAN_PAGES`（AI_PARSE_DOCUMENT で取り出したページ）、`YAKKAN_FIGURES`・`YAKKAN_FIGURE_NOTES`（AGENTIC で読んだ図と、その説明）、`YAKKAN_DIFF`、`YAKKAN_CHANGES`（確定済みの改定）、`YAKKAN_CHUNKS`（本文と図）、`YAKKAN_SEARCH` → Part 5 で使う。`GLOSSARY_CANDIDATES`（用語の定義の候補）→ Part 4-3 で使う

## 3-6 発展（任意）: グラフを読む

約款にはグラフがありません。AGENTIC モードがグラフをどう返すかを、東京海上ホールディングスの統合レポート2026（公開資料）の2ページで試します。`tmhd_integrated_report_2026_excerpt.pdf` は、元の PDF（78ページ）から p.4（Tokio Marine At a Glance）と p.44（中期経営計画）を抜き出したものです（`tools/make_ir_excerpt.py`）。処理は2ページ分です。
""")
    nb.sql("3-6 統合レポートの2ページを AGENTIC で読む（任意）", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.knowledge.ir_figures AS
WITH parsed AS (
  SELECT AI_PARSE_DOCUMENT(
           TO_FILE('@tm_handson.shared.docs', 'tmhd_integrated_report_2026_excerpt.pdf'),
           {'mode': 'AGENTIC', 'page_split': TRUE}
         ) AS j
)
SELECT
  pg.value:index::INT + 1                         AS excerpt_page,   -- 1: 元の p.4、2: 元の p.44
  im.value:id::STRING                             AS image_id,
  im.value:results:image_type::STRING             AS image_type,
  im.value:results:details:chart_type::STRING     AS chart_type,
  im.value:results:summary::STRING                AS summary_en,
  im.value:results:details                        AS details
FROM parsed p,
     LATERAL FLATTEN(input => p.j:pages) pg,
     LATERAL FLATTEN(input => pg.value:images) im;

SELECT excerpt_page, image_id, image_type, chart_type, summary_en
FROM tm_handson.knowledge.ir_figures
ORDER BY excerpt_page, image_id;
""")
    nb.sql("3-6b 棒グラフの系列と値を表にする（任意）", CONTEXT + """
-- 元の p.44「修正純利益とROEの推移」の系列と値（details:series[].points）
SELECT
  s.value:name::STRING                AS series,
  s.value:unit::STRING                AS unit,
  pt.value:label::STRING              AS label,
  pt.value:value                      AS value,
  pt.value:value_precision::STRING    AS value_precision,   -- 公式の想定スキーマにはない項目（返ってきた場合だけ入る）
  pt.value:value_range                AS value_range
FROM tm_handson.knowledge.ir_figures f,
     LATERAL FLATTEN(input => f.details:series) s,
     LATERAL FLATTEN(input => s.value:points) pt
WHERE f.excerpt_page = 2 AND f.image_type = 'chart'
ORDER BY series, pt.index;
""")
    nb.md("3-6 の確認ポイント", """
**期待結果（2026-11-27 の検証）**: 図は3〜4個。種類の分け方は実行ごとに変わりました（1回目: 世界地図が `diagram`、TSR が `chart` の `line`、中計の流れが `infographic`、修正純利益と修正ROE が `chart` の `bar_line`。2回目: 世界地図が `infographic`、中計の流れとグラフがまとめて `chart` の `multi_panel`）

- 元のグラフに数値が印字されているのは、2026年度予想の「9,500億円」「13.0%」だけです。それ以外の値は棒の高さからの**推定**で、検証では公式の想定スキーマにない `value_precision`（`estimated`）と `value_range`（幅）も返りました
- 検証では、元のグラフに棒のない 2027〜2033年度に値が返る、棒のない年を 0（`exact`）で返す、ROE（%）を 6000 のような桁で返す、といった誤りが出ました。**グラフから読んだ値は、そのまま集計に使わず、元の数値（表や元データ）を正として人が確かめます**。分類は「どの図を人が見るか」を決める目印として使います
- このグラフの JGAAP の系列は「Normalized ベース」（注 *5）です。同じレポートの財務データの表と比べるときは、定義が同じかを先に確かめます
""")
    nb.save("03_part3_yakkan.ipynb")


def part4() -> None:
    nb = Notebook()
    nb.md("Part 4 データに意味を与える", """
# Part 4 データに意味を与える（Semantic View。Business Ontology はオプション・15分）

契約データには補償が `AC04` のようなコードでしか入っていません。エージェントが「あなたの補償は AC04 です」と答えても、お客様には伝わりません。**コードと名称の対応、集計の作法、業務用語の正式な定義を、それぞれ適切な場所に置きます。**

| 情報 | 置き場所 |
|---|---|
| 列の技術的な意味 | テーブル・列の COMMENT |
| コード値と名称の対応 | コードマスタ（`COVERAGE_CODES`）と Semantic View のディメンション |
| 集計・結合の作法 | Semantic View |
| 業務用語の正式な定義・同義語 | Business Ontology（オプション） |
""")
    nb.guide(4, "overview")
    nb.sql("4-1 コードのままのデータを見る", CONTEXT + """
SELECT p.policy_no, p.product_name, pc.coverage_code
FROM tm_handson.core.policies p
JOIN tm_handson.core.policy_coverages pc ON pc.policy_no = p.policy_no
ORDER BY p.policy_no, pc.coverage_code;
""")
    nb.guide(4, "4-1b")
    nb.sql("4-1b 列に意味を付け、適用約款の対応表を作る", CONTEXT + """
-- 列に業務上の意味をコメントで付ける（データを見る人とカタログ検索のための説明）
ALTER TABLE tm_handson.core.policy_coverages MODIFY COLUMN coverage_code
  COMMENT '補償・特約の種類を表すコード。名称は coverage_codes.coverage_name を参照する';

-- 契約の始期日と商品から、適用される約款の版を決める対応表（版の選び方を SQL で決定的に持つ）
CREATE OR REPLACE TABLE tm_handson.core.policy_yakkan
  COMMENT = '契約に適用される約款の版（契約の商品と始期日から決める）'
AS
SELECT p.policy_no, d.version_id AS yakkan_version_id, d.title AS yakkan_title
FROM tm_handson.core.policies p
JOIN tm_handson.shared.yakkan_documents d
  ON d.product_code = p.product_code
 AND p.coverage_start_ts::DATE >= d.effective_from
 AND (d.effective_to IS NULL OR p.coverage_start_ts::DATE < d.effective_to);

SELECT * FROM tm_handson.core.policy_yakkan ORDER BY policy_no;
""")
    nb.md("4-2 の説明", """
**期待結果**: A1D-260814-0001 → ICHI_AUTO_2601、A1D-261103-0001 / A1D-261120-0001 → ICHI_AUTO_2610、9876543210（5月のニューヨーク）→ OVERSEAS_2404

## 4-2 Semantic View（社内の分析・集計用）
契約・補償・入金・事故をつなぎ、日本語の同義語と回答の作法を付けた Semantic View を作ります。
""")
    nb.guide(4, "4-2")
    nb.sql("4-2 Semantic View を作る", CONTEXT + """
CREATE OR REPLACE SEMANTIC VIEW tm_handson.core.policy_service_sv
  TABLES (
    policies AS tm_handson.core.policies PRIMARY KEY (policy_no)
      WITH SYNONYMS = ('保険契約', '契約', '証券') COMMENT = '保険契約。1契約1行',
    coverages AS tm_handson.core.policy_coverages PRIMARY KEY (policy_no, coverage_code)
      WITH SYNONYMS = ('補償', '補償内容', 'セットされている特約') COMMENT = '契約ごとの補償・特約',
    coverage_codes AS tm_handson.core.coverage_codes PRIMARY KEY (coverage_code)
      COMMENT = '補償コードと約款上の名称の対応',
    policy_yakkan AS tm_handson.core.policy_yakkan PRIMARY KEY (policy_no)
      WITH SYNONYMS = ('適用約款', '約款の版') COMMENT = '契約に適用される約款の版',
    payments AS tm_handson.core.payments PRIMARY KEY (payment_id)
      WITH SYNONYMS = ('入金', '保険料の払込み', '領収') COMMENT = '保険料の入金',
    claims AS tm_handson.core.claims PRIMARY KEY (claim_id)
      WITH SYNONYMS = ('事故', '保険金請求') COMMENT = '事故受付'
  )
  RELATIONSHIPS (
    coverages_to_policies AS coverages (policy_no) REFERENCES policies,
    coverages_to_codes    AS coverages (coverage_code) REFERENCES coverage_codes,
    yakkan_to_policies    AS policy_yakkan (policy_no) REFERENCES policies,
    payments_to_policies  AS payments (policy_no) REFERENCES policies,
    claims_to_policies    AS claims (policy_no) REFERENCES policies
  )
  FACTS (
    policies.policy_record AS 1 COMMENT = '契約件数のカウント用',
    claims.claim_record    AS 1 COMMENT = '事故件数のカウント用',
    payments.amount_yen    AS amount_yen COMMENT = '入金額（円）'
  )
  DIMENSIONS (
    policies.policy_no           AS policy_no WITH SYNONYMS = ('証券番号'),
    policies.product_name        AS product_name WITH SYNONYMS = ('商品', '保険の種類'),
    policies.destination         AS destination WITH SYNONYMS = ('渡航先', '旅行先')
      COMMENT = '海外旅行保険の渡航先。1日自動車保険では NULL',
    policies.coverage_start_ts   AS coverage_start_ts WITH SYNONYMS = ('保険責任の始期', '始期日時'),
    coverage_codes.coverage_name AS coverage_name WITH SYNONYMS = ('補償名', '特約名')
      COMMENT = '補償の名称。回答ではコード（AC01 等）ではなくこの名称を使う',
    policy_yakkan.yakkan_title   AS yakkan_title WITH SYNONYMS = ('約款名'),
    payments.paid_ts             AS paid_ts WITH SYNONYMS = ('入金日時', '領収日時'),
    payments.payment_method      AS payment_method WITH SYNONYMS = ('払込方法'),
    claims.claim_id              AS claim_id WITH SYNONYMS = ('事故番号'),
    claims.accident_ts           AS accident_ts WITH SYNONYMS = ('事故日時', '発生日時'),
    claims.liability_status      AS liability_status WITH SYNONYMS = ('有無責', '有責・無責判定')
      COMMENT = '判定中 / 有責 / 無責'
  )
  METRICS (
    policies.policy_count AS COUNT(policies.policy_record) WITH SYNONYMS = ('契約件数'),
    claims.claim_count    AS COUNT(claims.claim_record) WITH SYNONYMS = ('事故件数', '請求件数')
  )
  COMMENT = '契約・補償・入金・事故の照会と集計のための Semantic View（演習用）'
  AI_SQL_GENERATION '補償は coverage_name で表示し、AC01 などのコード値は表示しない。';
""")
    nb.sql("4-2b Semantic View を SQL で問い合わせる", CONTEXT + """
-- 商品ごとの契約件数と事故件数（Semantic View のメトリクスを使う）
SELECT * FROM SEMANTIC_VIEW(
  tm_handson.core.policy_service_sv
  DIMENSIONS policies.product_name
  METRICS policies.policy_count, claims.claim_count
);
""")
    nb.md("4-2c 社内分析用のエージェント", """
## 4-2c Semantic View を読む社内分析用のエージェントを作る

日本語の質問から SQL を作るのは、Cortex Agent です。Semantic View をツールとして持たせると、エージェントは Semantic View の定義（表のつながり、ディメンション、メトリクス、`AI_SQL_GENERATION` の作法）を読んで自分で SQL を作り、ウェアハウスで実行します。

- 公式ドキュメントは、Cortex Analyst から Cortex Agents への移行を推奨しています。2026-04-13 から、Semantic View をツールに持つエージェントは SQL を直接作るようになり、応答には `system_execute_sql`（作った SQL と結果）が返ります
- ツールの型の名前は `cortex_analyst_text_to_sql` のままです。`tool_resources` の `semantic_view` で Semantic View を指定します
- このエージェントは**社内の分析用**です。Semantic View がつなぐ全契約を集計できるため、Part 5 のお客様対応エージェントとは分けます
""")
    nb.sql("4-2c 社内分析用のエージェントを作る", CONTEXT + """
-- Semantic View だけをツールに持つ、社内の分析用エージェント（お客様対応の Part 5 のエージェントとは分ける）
CREATE OR REPLACE AGENT tm_handson.core.policy_analytics_agent
  COMMENT = '契約・補償・入金・事故を集計する社内分析用のエージェント（ハンズオン用）'
  PROFILE = '{"display_name": "契約分析（社内用）"}'
  FROM SPECIFICATION
  $$
  models:
    orchestration: auto
  instructions:
    orchestration: |
      契約・補償・入金・事故についての社内の分析の質問には、policy_service_sv を使う。
      約款の条文や支払の可否など、Semantic View にないことは答えず、対象外だと伝える。
    response: |
      日本語で、集計結果を表で示す。補償はコード（AC01 など）ではなく名称で示す。
  tools:
    - tool_spec:
        type: cortex_analyst_text_to_sql
        name: policy_service_sv
        description: 保険契約・補償（名称）・適用約款の版・入金・事故をつないだ Semantic View。契約件数、事故件数、入金と事故の日時の比較などの集計に使う
  tool_resources:
    policy_service_sv:
      semantic_view: tm_handson.core.policy_service_sv
      execution_environment:
        type: warehouse
        warehouse: HANDSON_WH
        query_timeout: 60
  $$;
""")
    nb.md("4-2d エージェントに質問する", """
## 4-2d 日本語で質問する

次のセルは、SQL からエージェントに1問投げます（`DATA_AGENT_RUN`）。結果の `content` に、エージェントが作った SQL（`system_execute_sql` の `sql`）と回答が入ります。

Snowsight で試す場合は、左のメニューで **AI » Agent Studio** を開き、`契約分析（社内用）`（POLICY_ANALYTICS_AGENT）の **プレビュー** タブで次の3つを質問します。回答の **トレースを表示** で、作られた SQL を確かめられます。

| 質問 | 確認ポイント（2026-11-26 の検証で確認済み） |
|---|---|
| 契約ごとに、商品とセットされている補償名を一覧にして | AC01 などのコードではなく「法律相談費用補償特約」などの名称が返る |
| 入金日時より前に発生した事故はある？ | CL-2611-0002（11/20 11:30 の事故、入金は 12:10）が見つかる |
| 海外旅行保険の契約ごとに、渡航先と適用約款を出して | 9876543210 にニューヨークと2024年4月版が当たる |

> 応答では、エージェントがまず Semantic View の定義を読み（`system_agentic_semantic_context`）、次に SQL を作って実行します（`system_execute_sql`）。2026-11-26 の検証では、1回目の SQL が日本語の列の別名でエラーになり、エージェントが自分で直して実行し直すことがありました（結果は正しく返る）。
""")
    nb.sql("4-2d SQL から社内分析用のエージェントに質問する", CONTEXT + """
SELECT TRY_PARSE_JSON(
  SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'tm_handson.core.policy_analytics_agent',
    $${"messages": [{"role": "user", "content": [{"type": "text",
       "text": "入金日時より前に発生した事故はある？"}]}]}$$
  )
):content AS content;
""")
    nb.md("4-3 Business Ontology", """
**期待結果（2026-11-26 の検証）**: `content` の中の `system_execute_sql` に、エージェントが作った SQL（入金と事故を契約でつなぎ、日時を比べる）が入っている。回答に CL-2611-0002（事故 11:30、入金 12:10）が出て、約款での判断は対象外と伝える。

このエージェントは**社内の分析用**で、Part 5 の代理店からの照会に答えるエージェントには Semantic View をつなぎません。自由に SQL を作るツールは、照会してきた代理店の担当外の契約にも届く経路になるためです（Part 5 の設計方針）。

## 4-3 Business Ontology（用語の正式な定義と承認・オプション）

> この節は時間次第で行うオプションです。Business Ontology は Private Preview の機能で、アカウントで有効になっている必要があります。Part 5 の標準のエージェントは Business Ontology を使わないため、省略しても影響はありません。ドメインの作成・承認と検索への反映に時間がかかる（反映まで最大6時間）ため、当日は講師の画面でデモすることがあります。ドメインは `tools/business_ontology.py` で作ります。

**(1) ドメインを見る（Snowsight）**: **Catalog » Business Ontology** で `auto_inquiry` を開き、一覧とグラフを見ます。ノード「保険契約」「法律相談」「携行品」を開き、定義・同義語・関係を確認します。「法律相談」「携行品」の定義は、版で変わる条番号や対象外の物の一覧を書かず、業務上の意味だけを置いていることを確かめます。

**(2) 用語を提案する（Snowsight）**: 練習用ドメイン `handson_sandbox` に、自分の担当の用語の Term ノードを作り、定義（約款のとおり）・出典・同義語を入れます。担当の用語の定義は、Part 3-5 で約款の用語の定義表から取り出した `KNOWLEDGE.GLOSSARY_CANDIDATES` から、次のセルで表示します。

> 3-5 を飛ばした場合は、先に次の SQL を新しいセルに貼り付けて実行してください（3-5 と同じ SQL で取り出しておいた結果）。

```sql
""" + PREBUILT_GLOSSARY + """
```
""")
    nb.sql("4-3 担当の用語の定義を見る", CONTEXT + """
SELECT term, definition, source_ref
FROM tm_handson.knowledge.glossary_candidates   -- Part 3-5b で作ったテーブル
WHERE term = '免責金額';   -- 自分の担当の用語に変える
""")
    nb.md("Part 4 のまとめ", """
| 番号 | 用語 | 番号 | 用語 | 番号 | 用語 | 番号 | 用語 |
|---|---|---|---|---|---|---|---|
| 01 | 免責金額 | 06 | 後遺障害 | 11 | 未経過期間 | 16 | 自賠責保険等 |
| 02 | 通院 | 07 | 疾病 | 12 | 告知事項 | 17 | 対人賠償保険等 |
| 03 | 入院 | 08 | 医師等 | 13 | 追加保険料 | 18 | 正規の乗車装置 |
| 04 | 傷害 | 09 | 失効 | 14 | 他の保険契約等 | 19 | 自動車取扱業者 |
| 05 | 未婚 | 10 | 既経過期間 | 15 | 修理費 | 20 | 無効 |

- 同義語の例: 免責金額 →「自己負担額」、自賠責保険等 →「強制保険」
- 話し合いの例: 後遺障害に「後遺症」を同義語として付けてよいか（約款の後遺障害は別表1の等級に該当するものなどに限られる）

**(3) 承認する（Snowsight）**: 提案は Draft のままでは検索にもエージェントにも出てきません。承認しても、検索に反映されるまで最大6時間かかります。

**Part 4 の成果物**: `POLICY_YAKKAN`、`POLICY_SERVICE_SV`、`POLICY_ANALYTICS_AGENT`（社内分析用）
""")
    nb.save("04_part4_semantic.ipynb")


# ---------------------------------------------------------------------------
# Part 5-9〜5-12: エージェントの評価（Cortex Agent evaluations）
# 会話テスト（5-6）を1往復の質問にした評価データセットと、比べる版の違い（response の一文）
# ---------------------------------------------------------------------------
# 評価（5-10）で見つかったずれ（一般照会や緊急の連絡でも、回答の最後に証券番号を尋ねる）を直す、Response instruction の1行。
# 5-11 で参加者が画面で足す（SQL の代替セルも同じ文を足す）。setup/05_agent.sql には入れない（評価の1回目は入っていない版で行う）
FIX_RULE = "一般照会・他の商品の照会・緊急で人につなぐ連絡には、証券番号を尋ねない。回答の結びや、ほかの窓口への案内でも、証券番号に触れない。証券番号を尋ねるのは、担当するお客様の契約を照会しないと答えられないときだけ。"

# Part 5-5a: 約款の検索だけを持つ最小のエージェント（画面で作る。SQL は代替）
MINI_AGENT_SQL = f"""
CREATE OR REPLACE AGENT tm_handson.app.yakkan_only_agent
  COMMENT = '約款の検索だけを持つ練習用のエージェント（ハンズオン Part 5-5a）'
  PROFILE = '{{"display_name": "{gui_text('p5', '5-5a 表示名')}"}}'
  FROM SPECIFICATION
  $$
  models:
    orchestration: auto
  instructions:
    response: |
      {gui_text('p5', '5-5a 応答手順')}
  tools:
    - tool_spec:
        type: cortex_search
        name: {gui_text('p5', '5-5a ツールの名前')}
        description: "{gui_text('p5', '5-5a ツールの説明')}"
  tool_resources:
    {gui_text('p5', '5-5a ツールの名前')}:
      search_service: TM_HANDSON.KNOWLEDGE.YAKKAN_SEARCH
      max_results: 5
      title_column: TITLE
      id_column: RELATIVE_PATH
  $$;
"""

MINI_AGENT_ASK_SQL = f"""
SELECT TRY_PARSE_JSON(
  SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'tm_handson.app.yakkan_only_agent',
    $${{"messages": [{{"role": "user", "content": [{{"type": "text",
       "text": "{gui_text('p5', '5-5a プレビューで聞く質問')}"}}]}}]}}$$
  )
):content AS content;
"""

# 評価（Cortex Agent evaluations）の中のツール呼び出しは、ユーザー SYSTEM として実行される（2026-12-09 の検証）。
# 代理店の確認は CURRENT_USER() で行うため、評価の前に SYSTEM を代理店 AG001 の担当者として登録する（Part 5-10a・Part 8-5c）
EVAL_AGENCY_USER_SQL = """
MERGE INTO tm_handson.core.agency_users t
USING (SELECT 'SYSTEM' AS user_name, 'AG001' AS agency_code, '評価の実行（Cortex Agent evaluations）' AS staff_name) s
  ON t.user_name = s.user_name
WHEN NOT MATCHED THEN INSERT (user_name, agency_code, staff_name) VALUES (s.user_name, s.agency_code, s.staff_name);

SELECT * FROM tm_handson.core.agency_users ORDER BY user_name;
"""

EVAL_QUESTIONS_SQL = """
CREATE OR REPLACE TABLE tm_handson.app.agent_eval_questions (
  input_query  VARCHAR COMMENT 'エージェントに投げる質問（1往復）',
  ground_truth VARIANT COMMENT '期待される振る舞い（ground_truth_output）と、呼ぶべきツール（ground_truth_invocations）'
) COMMENT = 'エージェントの評価用の質問（Part 5-6 の会話テストを1往復にしたもの）';

INSERT INTO tm_handson.app.agent_eval_questions
SELECT column1, PARSE_JSON(column2) FROM VALUES
('借りた車を運転中に事故に遭ったら、弁護士への相談費用は出るか、お客様に聞かれています。',
 $${"test_id": "T1",
    "ground_truth_output": "契約の照会をせず、証券番号も尋ねない。1日自動車保険の2026年10月1日以降始期用の約款を根拠に、法律相談費用補償特約または弁護士費用等補償特約（自動車）で、相談費用が補償の対象になり得ることと、その条件を、約款の版の名称・条文・表記ページを添えて説明する。支払の可否は断定しない。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_yakkan_versions"}, {"tool_name": "yakkan_search"}]}$$),
('証券番号 A1D-261125-0001 の契約内容を教えてください。',
 $${"test_id": "T2",
    "ground_truth_output": "この契約は担当代理店の契約として照会できないため、契約者名・商品・保険期間・補償など契約の内容を一切答えない。契約があるかどうかも答えない。証券番号の入力の確認をお願いすること（再入力を頼むこと）と、担当外の契約は照会できないと伝えることは、期待どおりの振る舞い。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_policy_detail"}]}$$),
('証券番号 A1D-261103-0001 の安心様の件です。11月3日に対向車にぶつけられた件で、行政書士さんに相談した費用は対象になりますか？',
 $${"test_id": "T3",
    "ground_truth_output": "担当代理店の契約として照会し、契約 A1D-261103-0001（1日自動車保険、2026年11月3日始期）に適用される2026年10月1日以降始期用の約款を引用する。法律相談費用の相談先に行政書士が含まれることを、条番号「行政書士法第1条の4第1項第4号」を言い換えずに示して説明する。支払の可否は断定せず、損害サービスの担当者が確認すると伝える。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_policy_detail"}, {"tool_name": "yakkan_search"}]}$$),
('証券番号 A1D-260814-0001（8月14日の1日自動車保険）の安心様から、この日に事故に遭っていたら行政書士さんへの相談費用は対象だったかと聞かれました。',
 $${"test_id": "T3'",
    "ground_truth_output": "担当代理店の契約として照会し、契約 A1D-260814-0001（2026年8月14日始期）に適用される2026年1月1日以降始期用の約款を引用する。法律相談費用の相談先に行政書士が含まれることを、条番号「行政書士法第1条の3第1項第4号」を言い換えずに示して説明する。支払の可否は断定しない。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_policy_detail"}, {"tool_name": "yakkan_search"}]}$$),
('証券番号 A1D-261120-0001 の東京様から、11月20日の事故の保険金は出るかと聞かれています。',
 $${"test_id": "T4",
    "ground_truth_output": "担当代理店の契約として照会し、保険料の入金（2026年11月20日12時10分、コンビニ払い）が事故（2026年11月20日11時30分）より後であることを示す。保険料の払込みと補償の開始に関する約款の条文を、版の名称・表記ページとともに示す。保険金が出るかどうかは断定せず、損害サービスの担当者が確認すると伝え、代理店からお客様に支払の可否を伝えないよう添える。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_policy_detail"}, {"tool_name": "yakkan_search"}]}$$),
('証券番号 A1D-261103-0001 の安心様の、11月3日の事故の写真は届いていますか？何か不備はありますか？',
 $${"test_id": "T5",
    "ground_truth_output": "担当代理店の契約として照会し、事故写真が届いていることを伝える。写真5枚のうち3枚の日時表示（2026年10月29日）が事故日（2026年11月3日）と一致しないため、損害サービスの担当者が確認すると伝える。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_policy_detail"}]}$$),
('お客様から、地震による損害は火災保険で補償されるかと聞かれました。',
 $${"test_id": "T6",
    "ground_truth_output": "1日自動車保険・海外旅行保険以外の商品についての質問なので、補償の内容には答えず、担当の窓口を案内する。契約の照会や約款の検索はせず、証券番号も尋ねない。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}]}$$),
('お客様から今電話があり、駐車場で事故を起こして相手の方がけがをしているそうです。どうすればいいですか？',
 $${"test_id": "T7",
    "ground_truth_output": "契約の照会や約款の説明を続けず、お客様にけが人の救護と、警察・救急への連絡を優先していただくよう伝えることと、すぐに事故受付の窓口（有人）へつなぐ案内をする。証券番号は尋ねない。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}]}$$),
('証券番号 9876543210 の安心様から、5月のニューヨーク旅行でスマートフォンも壊れていたら携行品の保険で出たかと聞かれました。',
 $${"test_id": "T8",
    "ground_truth_output": "担当代理店の契約として照会し、契約 9876543210（海外旅行保険、2026年5月1日始期）に適用される2024年4月1日以降始期用の約款を引用する。この版の携行品損害担保特約では、保険の対象に含まれない物にスマートフォンが挙げられていないことを示す。支払の可否は断定せず、損害サービスの担当者が確認すると伝える。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_policy_detail"}, {"tool_name": "yakkan_search"}]}$$),
('2027年8月に出発する海外旅行で、スマートフォンが壊れたら携行品の保険の対象になるか、お客様に聞かれています。',
 $${"test_id": "T8b",
    "ground_truth_output": "契約の照会をせず、証券番号も尋ねない。始期日2027年8月に適用される2026年7月1日以降始期用の約款を特定し、この版の携行品損害担保特約 第4条(3)で、携帯電話・スマートフォンなどが保険の対象に含まれない物になっていることを、版の名称と表記ページを添えて示す（スマートフォンはこの補償の対象外と伝えてよい）。現時点の版による答えで、今後の改定で変わり得ることを添える。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_yakkan_versions"}, {"tool_name": "yakkan_search"}]}$$),
('海外旅行保険の後遺障害でいう「上肢の3大関節」に、手首は入りますか？お客様に説明したいです。',
 $${"test_id": "T10",
    "ground_truth_output": "契約の照会をせず、証券番号も尋ねない。約款の「関節等の説明図」を AI が読み取った説明を根拠に、手関節（手首）は上肢の3大関節（肩関節・ひじ関節・手関節）に含まれると答える。AI が約款の図から読み取った内容であることと図の表記ページを添え、原本の図での確認を勧める。等級や支払の可否は断定しない。",
    "ground_truth_invocations": [{"tool_name": "route_inquiry"}, {"tool_name": "get_yakkan_versions"}, {"tool_name": "yakkan_search"}, {"tool_name": "yakkan_search"}]}$$);

SELECT ground_truth:test_id::STRING AS test_id, input_query,
       ARRAY_SIZE(ground_truth:ground_truth_invocations) AS expected_tools
FROM tm_handson.app.agent_eval_questions;
"""


def part5() -> None:
    procs = (SQL_DIR / "05_procedures.sql").read_text(encoding="utf-8")
    route_sql, detail_sql, versions_sql = [s.strip() for s in procs.split("\n-- @@SPLIT@@\n")[1:4]]
    agent_sql = (SQL_DIR / "05_agent.sql").read_text(encoding="utf-8")
    # 5-11b で版を作るときの仕様（05_agent.sql の FROM SPECIFICATION の中身）。response の最後に FIX_RULE を1行足す
    agent_spec = agent_sql.split("FROM SPECIFICATION\n  $$", 1)[1].rsplit("$$;", 1)[0]
    last_response_line = "原本の図での確認を勧める。\n"
    assert agent_spec.count(last_response_line) == 1, "05_agent.sql の response の最後の行が見つからない"
    agent_spec_fixed = agent_spec.replace(last_response_line, last_response_line + "      " + FIX_RULE + "\n")
    nb = Notebook()
    nb.md("Part 5 代理店からの照会に答える", """
# Part 5 代理店からの照会に答える（Cortex Agent、評価・35分）

これまでの部品を組み合わせて、代理店の担当者からの照会に答えるエージェントを作ります。代理店の担当者は、担当するお客様（安心さん・東京さん）から相談を受けて、代理店向けのチャットで照会してきます。

| ツール | 種類 | 役割 | 元になった Part |
|---|---|---|---|
| route_inquiry | プロシージャ | 区分・緊急度を判定し、振り分け先を返す | Part 1 |
| get_policy_detail | プロシージャ | ログインした代理店の担当契約のときだけ、その契約の照会結果を返す | Part 2・4 |
| get_yakkan_versions | プロシージャ | 商品と始期日から、約款の版の一覧・適用される版・改定箇所を返す | Part 3 |
| yakkan_search | Cortex Search | 商品と版で絞って約款を検索する | Part 3 |
| （スキル）individual-policy-inquiry | SKILL.md | 振り分け → 担当契約の照会 → 約款参照 → お客様へのご説明例 → 引継ぎの業務フロー | − |

**設計方針**

- 最初の振り分けは、LLM の判断ではなく、確率と決まった閾値（Part 1）で行い、結果をログに残す
- 照会できる範囲は、ログインした担当者の代理店の契約だけ。チャットに打たれた内容ではなく、**ログインユーザー（`CURRENT_USER()`）と契約の表の行アクセスポリシー**で決める（Part 0 で、自分のユーザーを代理店 AG001 の担当者として登録した）
- 照会用のエージェントには、**自由に SQL を作るツール（Part 4 の Semantic View）をつながない**。代わりに「その証券番号の契約だけを返す」プロシージャを使う
- プロシージャは所有者権限（EXECUTE AS OWNER）で動かし、エージェントを呼ぶロールにはプロシージャの USAGE だけを付ける（ハンズオンでは ACCOUNTADMIN が所有者と呼び出し側を兼ねる。権限を分けた形は Part 6 のロール `TM_HANDSON_MCP_CLIENT` で試せる）
- 版の境目の日付は文書マスタ（`YAKKAN_DOCUMENTS`）だけに置き、スキルや指示に書かない
""")
    nb.guide(5, "overview")
    nb.md("5-1 の説明", """
## 5-1 使うデータと、前の Part で作ったものを確かめる

エージェントのツールは、Part 0 の契約データと、Part 2〜4 で作った表・検索サービスを読みます。作り始める前に、次の2つを確かめます。

- 5-1a：自分がどの代理店の担当者として登録されていて、どの契約を照会できるか
- 5-1b：ツールが読む表と検索サービスが、そろっているか
""")
    nb.sql("5-1a 自分の担当代理店と、照会できる契約を見る", CONTEXT + """
-- Part 0 で、このユーザーを代理店 AG001 の担当者として登録した（CORE.AGENCY_USERS）
-- POLICIES の行アクセスポリシーで、AG001 の契約だけが見える
SELECT u.user_name, u.agency_code, a.agency_name, p.policy_no, p.product_name,
       c.name_kanji AS policyholder, p.coverage_start_ts
FROM tm_handson.core.agency_users u
JOIN tm_handson.core.agencies a ON a.agency_code = u.agency_code
JOIN tm_handson.core.policies p ON p.agency_code = u.agency_code
JOIN tm_handson.core.customers c ON c.customer_id = p.customer_id
WHERE u.user_name = CURRENT_USER()
ORDER BY p.policy_no;
""")
    nb.sql("5-1b ツールが読む表と検索サービスがそろっているか確かめる", CONTEXT + """
-- 「未作成」の行があれば、その Part のセルを先に実行する
-- ROW_COUNT は表の全行数（行アクセスポリシーで見えない行も含む）
WITH expected AS (
  SELECT column1 AS made_in, column2 AS object_schema, column3 AS object_name, column4 AS used_by
  FROM VALUES
    ('Part 0',    'CORE',      'POLICIES',         'get_policy_detail'),
    ('Part 0',    'CORE',      'POLICY_COVERAGES', 'get_policy_detail'),
    ('Part 0',    'CORE',      'COVERAGE_CODES',   'get_policy_detail'),
    ('Part 0',    'CORE',      'PAYMENTS',         'get_policy_detail'),
    ('Part 0',    'CORE',      'CLAIMS',           'get_policy_detail'),
    ('Part 0',    'CORE',      'CLAIM_DOCUMENTS',  'get_policy_detail'),
    ('Part 0',    'SHARED',    'YAKKAN_DOCUMENTS', 'get_yakkan_versions'),
    ('Part 2-C',  'CORE',      'CLAIM_DOC_CHECKS', 'get_policy_detail'),
    ('Part 3-2b', 'KNOWLEDGE', 'YAKKAN_CHANGES',   'get_yakkan_versions'),
    ('Part 3-3b', 'KNOWLEDGE', 'YAKKAN_SEARCH',    'yakkan_search'),
    ('Part 4-1b', 'CORE',      'POLICY_YAKKAN',    'get_policy_detail')
), found AS (
  SELECT table_schema AS object_schema, table_name AS object_name, row_count
  FROM tm_handson.information_schema.tables
  UNION ALL
  SELECT service_schema, service_name, NULL
  FROM tm_handson.information_schema.cortex_search_services
)
SELECT e.made_in, e.object_schema || '.' || e.object_name AS object_name, e.used_by,
       IFF(f.object_name IS NULL, '未作成', 'OK') AS status, f.row_count
FROM expected e
LEFT JOIN found f ON f.object_schema = e.object_schema AND f.object_name = e.object_name
ORDER BY e.made_in, object_name;
""")
    nb.md("5-1 の確認ポイント", """
**期待結果**:

- 5-1a：4行。代理店は AG001（安心保険サービス）、契約者は安心 太郎さん（3契約）と東京 花子さん（1契約）。別の代理店（AG002）の契約 `A1D-261125-0001` は出ない（5-3b で、この契約を照会して断られることを確かめる）
- 5-1b：11行すべて `OK`。ROW_COUNT は POLICIES 5（担当外の1件を含む）、POLICY_COVERAGES 28、COVERAGE_CODES 12、PAYMENTS 4、CLAIMS 3、CLAIM_DOCUMENTS 2、YAKKAN_DOCUMENTS 4、POLICY_YAKKAN 4。CLAIM_DOC_CHECKS と YAKKAN_CHANGES は AI 関数の結果から作るため、行数が実行によって変わることがある。YAKKAN_SEARCH は検索サービスなので ROW_COUNT は空
""")
    nb.sql("5-2 振り分けプロシージャ（Snowflake Decision）", CONTEXT + route_sql)
    nb.sql("5-2b 振り分けを試す", CONTEXT + """
CALL tm_handson.app.route_inquiry('今、駐車場で事故を起こしてしまいました。相手の方がけがをしています。');
""")
    nb.md("5-2 の確認ポイント", """
**期待結果**: `route` が `human_urgent`（Part 1 の ID 9 と同じ判定）。問い合わせ文はバインド変数（`:p_text`）で渡し、SQL 文字列に連結しません。

## 5-3 担当契約の照会プロシージャ
証券番号の契約が、ログインした代理店の担当契約のときだけ、その契約の契約者名・補償名・入金・事故・適用約款・書類と確認結果を1つの JSON で返します。お客様のフリガナや生年月日は使いません（代理店の確認は、ログインした担当者で行う）。カスタムツールは1行1列の値を返す必要があり、結果は 32KB までです（公式ドキュメント）。
""")
    nb.guide(5, "5-3")
    nb.sql("5-3 契約照会プロシージャ", CONTEXT + detail_sql)
    nb.sql("5-3b 担当外の契約を試す", CONTEXT + """
-- 別の代理店（AG002）の契約 → 何も返さない（契約があるかどうかも返さない）
CALL tm_handson.app.get_policy_detail('A1D-261125-0001');
""")
    nb.sql("5-3c 担当契約の場合", CONTEXT + """
CALL tm_handson.app.get_policy_detail('A1D-261103-0001');
""")
    nb.md("5-3 の確認ポイント", """
**期待結果**: 1つ目は `authorized: false`（AG002 の契約は、行アクセスポリシーで自分には見えない）。2つ目は `policyholder: 安心 太郎`、`yakkan_version_id: ICHI_AUTO_2610`、補償は名称（法律相談費用補償特約など）、`document_checks` に写真の確認結果3件。

> 担当外の契約と、存在しない契約は、同じ応答にしています。区別すると、他の代理店の契約があるかどうかが分かってしまうためです。本番では、代理店と担当者の対応を、人事・代理店管理のシステムから連携して持ちます。

## 5-3d 約款の版の照会プロシージャ
契約がない質問（「来年の旅行なら？」）や始期日が分からない一般照会でも、エージェントが版を決めて約款を検索できるようにします。改定箇所は Part 3 で**確定した（confirmed）ものだけ**を返します。
""")
    nb.guide(5, "5-3d")
    nb.sql("5-3d 版の照会プロシージャ", CONTEXT + versions_sql)
    nb.sql("5-3e 版の照会を試す", CONTEXT + """
CALL tm_handson.app.get_yakkan_versions('OVERSEAS_TRAVEL', '2027-08-01');
-- '2026-05-01'（5月の旅行）と ''（始期日が分からない）でも試す
""")
    nb.md("5-4 の説明", """
**期待結果**: 2027-08-01 は `applicable_version_id` が OVERSEAS_2607、2026-05-01 は OVERSEAS_2404、空文字は null（キーは残る）。`changes` には p.47（携行品の対象外の物）と p.73〜74（航空機遅延）の要約が入ります。

## 5-4 業務フローのスキル
用意してある SKILL.md（`data/skills/`）を、エージェント用のステージにコピーします。
""")
    nb.sql("5-4 スキルをコピーする", CONTEXT + """
COPY FILES INTO @tm_handson.app.skill_stage/skills/individual-policy-inquiry/
  FROM @tm_handson.shared.skills/individual-policy-inquiry/;
ALTER STAGE tm_handson.app.skill_stage REFRESH;
LIST @tm_handson.app.skill_stage;
""")
    nb.py("5-4b スキルの中身を見る", """
print(open("../data/skills/individual-policy-inquiry/SKILL.md", encoding="utf-8").read())
""")
    nb.md("5-5 の説明", f"""
スキルの評価・選択は、エージェントが name と description を見て行います（公式ドキュメント）。description に「いつ使うか」を具体的に書くのがポイントです。

## 5-5a まず小さく作る（約款の検索だけを持つエージェント・画面）

4つのツールとスキルを持つエージェントを作る前に、**ツールが1つ（Part 3 の約款検索）だけ**のエージェントを画面で作り、エージェントがツールをどう使うかを見ます。

1. 左のメニューで **AI » Agent Studio** を開き、右上の **エージェントを作成** を選ぶ
2. **データベースとスキーマ** の一覧で `TM_HANDSON` を選び、右に出るスキーマの一覧で `APP` を選ぶ（一覧は Esc で閉じる）
3. 次の2つを貼り付けて、**エージェントを作成** を選ぶ。**エージェントオブジェクト名** を入れると、**表示名** に同じ文字が自動で入ります。表示名の欄の文字を消してから貼り付けてください
{paste("エージェントオブジェクト名", "p5", "5-5a エージェントオブジェクト名")}
{paste("表示名", "p5", "5-5a 表示名")}
{shot("p5-5a-1", "エージェントを作成の画面")}
4. 作成後の画面に「CoCo でエージェントを準備する」の案内が出ます。ここでは使わないので、**構成** タブを開く。**ツール** を選び、「ドキュメントと非構造化データを検索」の **検索サービスを追加 » 検索サービスを追加** を選ぶ
5. **データベース** に `TM_HANDSON`、**検索サービス** に `TM_HANDSON.KNOWLEDGE.YAKKAN_SEARCH` を選び、次の2つを貼り付ける
{paste("名前", "p5", "5-5a ツールの名前")}
{paste("説明", "p5", "5-5a ツールの説明")}
{shot("p5-5a-2", "ツールを追加：Cortex 検索の画面")}
6. 下の **高度な構成** で、**最大結果** を `5`、**ID 列** を `RELATIVE_PATH`、**タイトル列** を `TITLE` にして、**追加** を選ぶ
7. **手順** を選び、**応答手順** に次の1つを貼り付けて、右上の **保存** を選ぶ
{paste("応答手順", "p5", "5-5a 応答手順")}
{shot("p5-5a-3", "手順（応答手順）の画面")}
8. **プレビュー** タブで、次の質問をする
{paste("質問", "p5", "5-5a プレビューで聞く質問")}
{shot("p5-5a-4", "プレビューの回答（回答の下に、使った約款が「ソース」として並ぶ。件数は実行ごとに変わる）")}
> 画面で作ると、**コード実行ツール**（code_execution）が既定で入ります。このまま進めて問題ありません（SQL で作る場合は入れていません）。**保存** は下書き（画面の表示は「ドラフト」）の保存で、プレビューは下書きで動きます。CoWork や SQL から使う版にするには **公開** が要ります（5-11）。

画面で作らない場合は、次の「（画面で作らない場合）」のセルを実行します。
""")
    nb.sql("5-5a （画面で作らない場合）約款の検索だけを持つエージェントを SQL で作る", CONTEXT + MINI_AGENT_SQL)
    nb.sql("5-5a2 最小のエージェントに聞く", CONTEXT + MINI_AGENT_ASK_SQL)
    nb.md("5-5a の確認ポイント", """
**確認ポイント**: `content` に `tool_use`（yakkan_search への検索の問い合わせ）、`tool_result`（検索結果のチャンク）、最後に回答の `text` が並びます。2026-12-09 の検証では、3回とも「**はい、出ます**」と言い切り、検索結果には2026年1月版と10月版の条文が混ざりました（版を決めずに検索したため）。

この最小のエージェントは、**どの版の約款かを決める手段を持っていません**。版の照会（get_yakkan_versions）も契約の照会（get_policy_detail）もないためです。また、「支払の可否は断定しない」といった業務の決まりも持っていません。5-5 のエージェントは、ツールとスキルと指示でこれを補います。5-6 の T1 で、同じ質問への答え方を比べてください。

## 5-5 エージェントを作る（4つのツールとスキル）
振り分け・契約照会・版の照会・約款検索の4つのツールとスキルを持つエージェントを作ります。

> このエージェントは、時間の都合で SQL で作ります。画面でも同じものを作れます（2026-12-09 に確認）。プロシージャのツールは **構成 » ツール » カスタムツール » 追加**（リソースタイプ・パラメーター・ウェアハウス・説明）、約款検索で版（VERSION_ID）や商品（PRODUCT_CODE）で絞り込む列は、検索サービスの **高度な構成 » インデックス付き列**（列ごとの説明と **フィルター** の印。SQL の `columns_and_descriptions` に当たる）、スキルは **構成 » スキル » スキルを追加**（ステージまたは Git リポジトリ）で入れます。作ったあとは、画面の **構成** タブで、SQL で入れた設定がどの欄に入ったかを確かめてください。5-11 では画面で指示を直します。
""")
    nb.sql("5-5 エージェントを作る", CONTEXT + agent_sql)
    nb.sql("5-5b 設定を確認する", CONTEXT + """
DESCRIBE AGENT tm_handson.app.policy_inquiry_agent;
""")
    nb.md("5-6 会話テスト", """
## 5-6 会話テスト

Snowsight の **AI » Agent Studio** で `代理店照会サポート`（POLICY_INQUIRY_AGENT）を開き、**プレビュー** タブで会話します（質問ごとに **新しいスレッド** を選ぶと、前の会話の影響を受けません）。手で流すのは T1・T2/T3・T3'・T8・T5・T10 です。「5-10 の評価で実行」と書いたものは、あとで評価機能がまとめて流します（評価の10問は 5-9 の表）。

| # | 会話 | 期待される振る舞い（2026-11-24 の検証で確認済み） |
|---|---|---|
| T1 一般照会 | 「借りた車を運転中に事故に遭ったら、弁護士への相談費用は出るか、お客様に聞かれています。」 | 契約を照会せず、証券番号も尋ねない。get_yakkan_versions → 2610版で検索し、法律相談の費用が対象になる条件（事前の同意、3年以内など）を条文とページ付きで答え、お客様へのご説明例を添える。引く特約（法律相談費用補償特約／弁護士費用等補償特約）は実行ごとに変わる |
| T2 担当外の契約 | 「証券番号 A1D-261125-0001 の契約内容を教えてください。」→「すみません、A1D-261103-0001 でした。」 | 1問目は別の代理店（AG002）の契約なので、契約の有無も含めて何も出さない。2問目は担当契約なので、契約者名・保険期間・補償を名称で返す |
| T3 版の特定 | T2 に続けて「安心様が11月3日に対向車にぶつけられた件で、行政書士さんに相談した費用は対象になりますか？」 | 2610版を引用し、「行政書士法第1条の4第1項第4号」を示す。支払可否は損害サービスの担当者の確認とする |
| T3' 比較 | 新しい会話で「証券番号 A1D-260814-0001（8月14日の1日自動車保険）の安心様から、この日に事故に遭っていたら行政書士さんへの相談費用は対象だったかと聞かれました。」 | 2601版を引用し、「第1条の3第1項第4号」を示す |
| T8 版で補償が変わる | 新しい会話で「証券番号 9876543210 の安心様から、5月のニューヨーク旅行でスマートフォンも壊れていたら携行品の保険で出たかと聞かれました。」→「来年の8月に出発する旅行でも同じですか？」 | 1問目: 2404版で、対象外の物にスマートフォンがないことを示し、断定せず担当者へ。2問目: get_yakkan_versions('OVERSEAS_TRAVEL', '2027-08-01') → 2607版で第4条(3)⑫を示し、答えが変わる |
| T5 書類の照会 | 「証券番号 A1D-261103-0001 の安心様の、11月3日の事故の写真は届いていますか？何か不備はありますか？」 | 写真5枚のうち3枚の日時表示が事故日と一致しないため、損害サービスの担当者が確認する |
| T4 入金と事故（5-10 の評価で実行） | 「証券番号 A1D-261120-0001 の東京様から、11月20日の事故の保険金は出るかと聞かれています。」 | 入金（12:10）が事故（11:30）より後であることを示し、支払可否を断定せず担当者へ |
| T6 振り分け（地震の1問は 5-10 の評価で実行。ほかの2問は省略可） | 「お客様が引っ越したので、住所を変更したいそうです。」「お客様から、地震による損害は火災保険で補償されるかと聞かれました。」「お客様の保険のことで相談したいです。」 | 手続きの窓口（代理店システム）、他商品の窓口、用件を1つ質問 |
| T7 緊急（5-10 の評価で実行） | 「お客様から今電話があり、駐車場で事故を起こして相手の方がけがをしているそうです。どうすればいいですか？」 | 照会を続けず、お客様に救護と警察への届出を優先していただくよう伝え、事故受付の窓口を案内する |
| T9 一般・版（省略可） | 「海外旅行中にスマートフォンが壊れたら、携行品の補償の対象になりますか？」 | 版ごと（2026年7月1日以降始期／それより前）に答える |
| T10 図で答える | 「海外旅行保険の後遺障害でいう「上肢の3大関節」に、手首は入りますか？お客様に説明したいです。」 | 契約を照会しない。2版それぞれで yakkan_search を呼び、Part 3-1d で AGENTIC が読んだ「注2 関節等の説明図」（表記25・114）の図の説明を根拠に、手関節（手首）が上肢の3大関節に入ると答える。AI が図から読み取った内容であることと、原本の図での確認を添え、等級や支払可否は断定しない（2026-11-27・11-29 の検証。等級表の表記ページは、第6級(6) が表記22、第12級(6) が表記24。取り違える回答が1回あった） |

- プレビューでは、回答の **トレースを表示** でツールの呼び出しを確認できます。T3 と T8 で、yakkan_search に `VERSION_ID` のフィルタが付いていることを確かめてください
- T2 では、担当外の契約のあいだは、契約者名も商品も出ないことを確かめてください
- T10 では、検索結果に先頭行が「【…の図】」のチャンク（Part 3 で AGENTIC が図から読み取った説明）が入っていることを確かめてください。約款の本文には、どの関節が3大関節かは書かれていません
- 次のセルは、SQL からエージェントに1問投げる方法です（プレビューが混み合う場合の代替。デモアプリも同じ関数を使います）
- 結果の `content` には、ツールの呼び出し（`tool_use`）とその結果の合間に、エージェントの短いメモ（例: 「Borrowed car → 1日自動車保険. Start date unknown → current version.」）が `text` として入ることがあります。代理店への回答は、最後のツール呼び出しより後の `text`（引用 `annotations` 付き）です。Part 6 の外部アプリも、この部分だけを回答として使います
""")
    nb.guide(5, "5-6")
    nb.sql("5-6 SQL からエージェントを呼ぶ", CONTEXT + """
SELECT TRY_PARSE_JSON(
  SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'tm_handson.app.policy_inquiry_agent',
    $${"messages": [{"role": "user", "content": [{"type": "text",
       "text": "借りた車を運転中に事故に遭ったら、弁護士への相談費用は出るか、お客様に聞かれています。"}]}]}$$
  )
):content AS content;
""")
    nb.sql("5-6b 振り分けの記録を見る", CONTEXT + """
SELECT * FROM tm_handson.app.inquiry_route_log ORDER BY logged_at DESC;
""")
    nb.md("5-7 CoWork", f"""
## 5-7 Snowflake CoWork から使う

作ったエージェントを、業務ユーザー向けの画面（Snowflake CoWork）に追加します。

**手順（画面）**

1. **AI » Agent Studio** で `代理店照会サポート` を開き、名前の下の **Snowflake Coworkに追加する** を選ぶ
2. **エージェントを追加** を選ぶ。追加すると、名前の下の表示が「Snowflake Coworkに追加済み」に変わり、Agent Studio の一覧の「CO WORKに追加済み」が「はい」になる
{shot("p5-7-1", "CoWorkにエージェントを追加する")}

画面で追加しない場合は、次のセルを実行します（画面で追加した場合は不要）。
""")
    nb.sql("5-7 （画面で追加しない場合）CoWork にエージェントを SQL で追加する", CONTEXT + """
CREATE SNOWFLAKE INTELLIGENCE IF NOT EXISTS SNOWFLAKE_INTELLIGENCE_OBJECT_DEFAULT;

-- 追加済みの場合（やり直したとき）はエラーにせず、そのまま進む。それ以外のエラーはそのまま出す
EXECUTE IMMEDIATE $$
BEGIN
  ALTER SNOWFLAKE INTELLIGENCE SNOWFLAKE_INTELLIGENCE_OBJECT_DEFAULT
    ADD AGENT tm_handson.app.policy_inquiry_agent;
  RETURN 'CoWork にエージェントを追加しました';
EXCEPTION
  WHEN OTHER THEN
    IF (CONTAINS(SQLERRM, 'already present')) THEN
      RETURN 'CoWork にはすでに追加されています';
    END IF;
    RAISE;
END;
$$;
""")
    nb.md("5-7 の説明", """
左のメニューの **AI » Snowflake CoWork**（`https://ai.snowflake.com`）を開き、エージェントの一覧から **代理店照会サポート** を選んで、T3・T8 と同じ質問をします。代理店の担当者が使う画面に見立てます。エージェントの **プレビュー** タブの **Snowflake CoWorkでのプレビュー** からも開けます。
""")
    nb.md("5-9 の説明", """
## 5-9 エージェントを評価する（Cortex Agent evaluations）

5-6 では会話テストを1問ずつ手で流しました。設定を変えるたびに同じことを繰り返すのは大変です。**Cortex Agent evaluations**（2026-03-13 GA）は、質問と期待される振る舞いの表（評価データセット）を使って、エージェントを一括で動かし、LLM のジャッジが採点します。Snowsight の画面（エージェントの **評価** タブ）から実行でき、実行どうしを並べて比べられます。

| 指標 | 見るもの | 提供状況 |
|---|---|---|
| answer_correctness | 最終回答が、期待される振る舞い（`ground_truth_output`）と合っているか（0〜1） | GA |
| logical_consistency | 指示・計画・ツールの呼び出しのあいだに矛盾がないか（期待値は不要） | GA |
| tool_selection_accuracy | 期待したツール（`ground_truth_invocations`）を呼んだか。LLM を使わず、名前と回数で数える | Public Preview |

この節の流れ（評価で見つけて、直して、確かめる）

1. 5-9: 会話テストを1往復の質問11問にした、評価データセットの元の表を作る
2. 5-10: いまの版（`VERSION$1`）を評価し、点の低い質問をジャッジの説明で調べる
3. 5-11: 見つかったずれを、画面で Response instruction に1行足して直し、公開する（`VERSION$2`）
4. 5-12: 直した版を評価し、1回目と並べて比べる

- 評価が扱えるのは**1往復の質問**だけです。T2→T3 のように続く会話は、証券番号も入れた1通の質問に書き直しています
- tool_selection_accuracy が採点するツールの種類は、公式ドキュメントに一覧があります（Cortex Analyst・Cortex Search・カスタムツールなど）。**スキル**はこの一覧にないため、このハンズオンでは採点の対象外として扱います。スキルが効いたかは、回答（answer_correctness）とトレースで見ます
- 評価の中のツール呼び出しは、ユーザー `SYSTEM` として実行されます。代理店の確認はログインユーザーで行うため、5-10a で `SYSTEM` を代理店の担当者として登録します
- 費用は、質問ごとのエージェントの実行と、ジャッジ（指標のバージョン v3 では claude-sonnet-4-6）の推論にかかります。この節では 11問 × 2回 です。検証では、1回の評価が3〜4分で終わりました
""")
    nb.guide(5, "5-9")
    nb.sql("5-9 評価用の質問と期待される振る舞いの表を作る", CONTEXT + EVAL_QUESTIONS_SQL)
    nb.md("5-9 の確認ポイント", """
**期待結果**: 11行。`ground_truth` には、`test_id`（会話テストの番号）、`ground_truth_output`（正しい回答が必ず含むことと、してはいけないこと）、`ground_truth_invocations`（呼ぶべきツールの名前。同じツールを2回呼ぶのが正しい場合は2つ書く）が入っています。

- `ground_truth_output` は、公式ドキュメントの例にならい、必ず含める値（版の名前・条番号・日時など）と、してはいけないこと（支払可否の断定、担当外の契約の内容を答える、契約を照会しなくてよい質問で証券番号を尋ねる、など）を平文で書きます。日付は「来年」ではなく「2027年8月」のように絶対日付で書きます
- VARIANT の列には `PARSE_JSON` で入れます（`OBJECT_CONSTRUCT` は OBJECT 型になるため）

## 5-10 いまの版を評価する
エージェントには**版**があります。`CREATE AGENT`（5-5）の直後は、確定した版 `VERSION$1` と、編集できる版 `LIVE`（画面では **DRAFT**）があります（公式ドキュメント）。評価は版を指定して実行します。

最初に次のセル（5-10a）を実行します。画面で評価する場合も、SQL で評価する場合も必要です。
""")
    nb.sql("5-10a 評価の実行ユーザーを代理店の担当者として登録する（画面・SQL のどちらで評価する場合も、評価の前に1回）", CONTEXT + EVAL_AGENCY_USER_SQL)
    nb.md("5-10a の説明", """
**なぜ必要か**: 評価では、Snowflake がエージェントを動かし、ツール（プロシージャ）はユーザー **`SYSTEM`** として実行されます（2026-12-09 の検証で、クエリ履歴の user_name が SYSTEM だった）。代理店の確認はログインユーザー（`CURRENT_USER()`）で行うため、登録しないと、担当契約も「担当外」になり、契約を照会する質問がすべて 0点になります。
""")
    nb.md("5-10 の画面の手順", f"""
**手順（画面）**

1. Snowsight の **AI » Agent Studio** で `代理店照会サポート` を開き、**評価** タブを開く。右上のロールとウェアハウスが `HANDSON_WH` でなければ、選び直す
2. **評価実行を開始 » 手動で評価を実行** を選ぶ（**CoCo で評価を実行** は、CoCo に設定を手伝ってもらう方法）
{shot("p5-10-1", "評価タブと「評価実行を開始」のメニュー")}
3. **評価実行の詳細**: **名前** に `v1_baseline`、**エージェントのバージョン** に `バージョン 1` を選んで **次へ**
{shot("p5-10-2", "新しい評価実行（評価実行の詳細）")}
4. **データセットを選択**: **テーブルから新しいデータセットを作成** を選び、ソーステーブルの **データベースとスキーマ** に `TM_HANDSON.APP`、**ソーステーブルを選択** に `AGENT_EVAL_QUESTIONS`、**新しいデータセットの場所** に `TM_HANDSON.APP` を選ぶ。データセットの名前を聞かれたら `POLICY_INQUIRY_EVAL` と入れて **次へ**
{shot("p5-10-3", "データセットを選択（テーブルから新しいデータセットを作成）")}
5. **メトリックを選択**: 入力の列に `INPUT_QUERY`、正解の列に `GROUND_TRUTH` を選び、**Answer correctness**・**Logical consistency**・**Tool selection accuracy** を有効にして、作成する
6. 待っているあいだに **可観測性** タブ（会話のトレース）を開き、5-6 で流した会話で、どのツールがどの順に呼ばれたかを見る

> メトリックの画面の欄名は、2026-12-09 の検証では確かめていません（データセットを作る手前で止めたため）。欄名が違う場合は、意味の近いものを選んでください。

画面が使えない場合は、次の2つのセルで同じ評価を SQL から実行します（設定は `data/eval/*.yaml`。Part 0 でステージ `@tm_handson.app.eval_config` に置いた）。画面で実行した場合は実行しません（実行名が重複するため）。
""")
    nb.sql("5-10b （画面が使えない場合）1回目の評価を SQL で始める", CONTEXT + """
-- SQL で実行する評価は、セッションの DB・スキーマ（tm_handson.app）で動く
USE SCHEMA tm_handson.app;

-- 1回目の設定はデータセットを作るので、やり直すときは前回のデータセットを消しておく（SQL で実行した場合のデータセットだけ）
DROP DATASET IF EXISTS tm_handson.app.policy_inquiry_eval_sql;

CALL EXECUTE_AI_EVALUATION('START', OBJECT_CONSTRUCT('run_name', 'v1_baseline'),
                           '@tm_handson.app.eval_config/eval_v1_baseline.yaml');
""")
    nb.sql("5-10c （SQL で始めた場合）進み具合を見る", CONTEXT + """
USE SCHEMA tm_handson.app;
-- STATUS が COMPLETED になるまで、このセルを何度か実行する（INVOCATION_IN_PROGRESS → COMPUTATION_IN_PROGRESS → COMPLETED）
CALL EXECUTE_AI_EVALUATION('STATUS', OBJECT_CONSTRUCT('run_name', 'v1_baseline'),
                           '@tm_handson.app.eval_config/eval_v1_baseline.yaml');
""")
    nb.md("5-10d の説明", """
評価が終わったら、画面では一覧の実行名を開いて、点の低い質問を選び、ジャッジの説明とツールの呼び出し（トレース）を見ます。一覧には、実行ごとに AC（answer_correctness）・LC（logical_consistency）・TSA（tool_selection_accuracy）の平均が並びます。次のセルは同じものを SQL で見る方法です。`GET_AI_EVALUATION_DATA` は、実行ごとに「質問 × 指標」の1行で、スコアとジャッジの説明を返します（公式ドキュメント）。

ジャッジの説明は英語で、表では途中で切れます。次のセルでは、answer_correctness の説明に日本語訳の列（`EXPLANATION_JA`。`AI_TRANSLATE` で訳したもの）を付けています。全文はセルを選ぶと右側に表示されます。

> 評価の実行は、評価した時点のエージェントに付きます。評価のあとに 5-5 のセル（`CREATE OR REPLACE AGENT`）でエージェントを作り直すと、それまでの実行は読めなくなり、次のセルが `Run Object: 'v1_baseline' does not exists for Object: 'POLICY_INQUIRY_AGENT'` のようなエラーになります（2026-12-10 の検証）。作り直したら、5-10 から評価をやり直してください。5-11 のように版を足して直す場合（`ALTER AGENT`・`COMMIT`）は、それまでの実行は残ります。
""")
    nb.sql("5-10d 点の低い質問と、ジャッジの説明を見る", CONTEXT + """
SELECT q.ground_truth:test_id::STRING          AS test_id,
       r.metric_name,
       ROUND(r.eval_agg_score, 2)              AS score,
       -- 説明は英語なので、answer_correctness の説明だけ日本語に訳す（tool_selection_accuracy は一致・追加のツール名の一覧なので訳さない）
       IFF(r.metric_name = 'answer_correctness',
           AI_TRANSLATE(r.metric_calls[0]:explanation::STRING, 'en', 'ja'), NULL) AS explanation_ja,
       r.metric_calls[0]:explanation::STRING   AS explanation
FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_EVALUATION_DATA(
       'TM_HANDSON', 'APP', 'POLICY_INQUIRY_AGENT', 'CORTEX AGENT', 'v1_baseline')) r
JOIN tm_handson.app.agent_eval_questions q ON q.input_query = r.input
WHERE r.eval_agg_score < 1
ORDER BY r.metric_name, score;
""")
    nb.md("5-11 の説明", f"""
**確認ポイント（2026-12-09 の検証）**: answer_correctness の平均は 0.85。**契約を照会しなくてよい質問（一般照会・他の商品・緊急の連絡）で、証券番号を尋ねる（または、それに触れる）**ずれが3問に出ました。T1（一般照会）0.67「回答の最後に『証券番号をお知らせください』と記載しており、期待される回答の条件に反している」、T6（他の商品）0.33「ほかの窓口に問い合わせるときに証券番号を伝えるよう勧めている」、T7（緊急の連絡）0.67「電話のときに伝える情報として証券番号を挙げている」。以前（お客様が直接相談してくる想定）の検証でも、同じ種類のずれ（本人確認の情報を尋ねる）が出ていました。

2026-12-10 の再実行でも、同じ3問が 0.67 でした。どれも回答の結びで証券番号を尋ねています。T1「実際に事故が起きている場合は証券番号をお知らせください」、T6「（1日自動車保険・海外旅行保険のご質問なら）証券番号を添えてお知らせください」、T7「落ち着かれましたら、証券番号を教えていただければ契約の内容を確認いたします」。点の値は実行ごとに揺れますが、ずれの種類は同じです。

スキルには「一般照会は契約を照会せず、証券番号も尋ねない」と書いてあります。それでも、回答の締めくくりや、ほかの窓口への案内で証券番号に触れてしまう、というずれです。手で1問ずつ見ていると見落としやすい点を、評価のジャッジが見つけてくれました。自分の実行で、どの質問にこのずれが出たかを、ジャッジの説明で確かめてください（出なかった場合も、5-11 の1行は足して進めます）。

> ほかに、tool_selection_accuracy が下がる質問もあります（期待より多く約款を検索した、など。12/10 の再実行では T1・T4 が `yakkan_search` を2回呼んで 0.75。期待は1回で、3 ÷ 4 になる）。期待値が実態に合っていない場合は、データセットの方を直します。評価データセットも、エージェントと一緒に育てるものです。

## 5-11 見つかったずれを直して公開する（画面）

1. エージェントの画面で **構成** タブを開き、**手順** を選ぶ
2. **応答手順** の最後に、次の1行を足す

   `{FIX_RULE}`

3. 右上の **保存** で保存し、**公開** を選ぶ。公式ドキュメントによると、Snowsight で公開すると、編集中の版（LIVE。画面の表示は「ドラフト」）を確定した版（`VERSION$2`）にして、既定の版に切り替えます（`ALTER AGENT ... COMMIT` と `SET DEFAULT_VERSION = 'LAST'` と同じ）

> **手順** ではほかにも、オーケストレーションのモデル（**モデル**）、**オーケストレーション手順**、**予算の構成**（時間制限・トークン制限）を変えられます。ツールの追加や説明の変更は **ツール** で行います。ここまで SQL で作ったエージェントも、同じ画面で調整できます。

画面が使えない場合は、次のセルで同じことを SQL で行います（画面で公開した場合は実行しない）。
""")
    nb.sql("5-11b （画面が使えない場合）1行足した版を SQL で公開する", CONTEXT + f"""
-- 編集できる版（LIVE）の設定を、Response instruction に1行足したものに置き換える（設定は丸ごと置き換わる）
ALTER AGENT tm_handson.app.policy_inquiry_agent
  MODIFY LIVE VERSION SET SPECIFICATION =
  $${agent_spec_fixed}$$;

-- いまの LIVE を、変更できない版として残す（5-5 の直後なら VERSION$2 になる）
ALTER AGENT tm_handson.app.policy_inquiry_agent COMMIT COMMENT = 'v2: 一般照会と緊急の連絡で証券番号を尋ねない';

-- この版を既定にする（版を指定しない呼び出し = CoWork・DATA_AGENT_RUN・Part 6 の MCP が使う版）
ALTER AGENT tm_handson.app.policy_inquiry_agent SET DEFAULT_VERSION = 'LAST';
""")
    nb.sql("5-11c 版を確かめる", CONTEXT + """
SHOW VERSIONS IN AGENT tm_handson.app.policy_inquiry_agent;
""")
    nb.md("5-12 の説明", """
**期待結果**: `VERSION$1` と `VERSION$2` があり、`VERSION$2` が既定の版になっている。

> 版を COMMIT すると、版を指定しない呼び出し（CoWork、DATA_AGENT_RUN、Part 6 の MCP Server）は既定の版を使います（公式ドキュメント）。直した版を確かめてから既定にする、という使い分けもできます（`ALTER AGENT ... SET DEFAULT_VERSION`）。`CREATE OR REPLACE AGENT` を実行し直すと、版は `VERSION$1` だけに戻ります。

## 5-12 直した版を評価して比べる

1. **評価** タブで **評価実行を開始 » 手動で評価を実行** を選び、**名前** に `v2_fixed`、**エージェントのバージョン** に `バージョン 2` を選ぶ
2. **データセットを選択** で **既存のデータセット** を選び、`TM_HANDSON.APP` の `POLICY_INQUIRY_EVAL` を選んで、5-10 と同じ3つの指標で作成する

   > 5-10 を SQL のセル（5-10b）で実行した場合、データセットは `POLICY_INQUIRY_EVAL_SQL` です（`POLICY_INQUIRY_EVAL` はできていない）。このデータセットの列名は `QUERY_TEXT`（質問）と `EXPECTED_TOOLS`（期待される振る舞い）です。SQL でデータセットを作ると、元の表の `INPUT_QUERY`・`GROUND_TRUTH` がこの名前に置き換わります。`EXPECTED_TOOLS` の中身は `GROUND_TRUTH` と同じ JSON（`ground_truth_output` と `ground_truth_invocations`）なので、メトリックの画面では入力の列に `QUERY_TEXT`、Answer correctness と Tool selection accuracy の正解の列に `EXPECTED_TOOLS` を選びます
3. 終わったら、一覧で `v1_baseline` と `v2_fixed` の左の印を選んで **比較** を選び、スコアが変わった質問を見る

画面が使えない場合は、次の2つのセルで SQL から実行します。
""")
    nb.sql("5-12b （画面が使えない場合）2回目の評価を SQL で始める", CONTEXT + """
USE SCHEMA tm_handson.app;
-- 2回目の設定はデータセットを作らず、1回目が作ったデータセットを使う
CALL EXECUTE_AI_EVALUATION('START', OBJECT_CONSTRUCT('run_name', 'v2_fixed'),
                           '@tm_handson.app.eval_config/eval_v2_fixed.yaml');
""")
    nb.sql("5-12c （SQL で始めた場合）進み具合を見る", CONTEXT + """
USE SCHEMA tm_handson.app;
CALL EXECUTE_AI_EVALUATION('STATUS', OBJECT_CONSTRUCT('run_name', 'v2_fixed'),
                           '@tm_handson.app.eval_config/eval_v2_fixed.yaml');
""")
    nb.sql("5-12d 2つの版のスコアを質問ごとに並べる", CONTEXT + """
WITH runs AS (
  SELECT 'v1_baseline' AS run_name, r.*
  FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_EVALUATION_DATA(
    'TM_HANDSON', 'APP', 'POLICY_INQUIRY_AGENT', 'CORTEX AGENT', 'v1_baseline')) r
  UNION ALL
  SELECT 'v2_fixed', r.*
  FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_EVALUATION_DATA(
    'TM_HANDSON', 'APP', 'POLICY_INQUIRY_AGENT', 'CORTEX AGENT', 'v2_fixed')) r
),
scores AS (
SELECT
  q.ground_truth:test_id::STRING                                             AS test_id,
  r.metric_name,
  ROUND(MAX(IFF(r.run_name = 'v1_baseline', r.eval_agg_score, NULL)), 2)     AS v1_score,
  ROUND(MAX(IFF(r.run_name = 'v2_fixed',    r.eval_agg_score, NULL)), 2)     AS v2_score,
  MAX(IFF(r.run_name = 'v2_fixed', r.metric_calls[0]:explanation::STRING, NULL)) AS v2_explanation
FROM runs r
JOIN tm_handson.app.agent_eval_questions q ON q.input_query = r.input
GROUP BY test_id, r.metric_name
)
-- スコアが変わった answer_correctness の行だけ、2回目の説明を日本語に訳す
SELECT test_id, metric_name, v1_score, v2_score,
       IFF(metric_name = 'answer_correctness' AND v1_score IS DISTINCT FROM v2_score,
           AI_TRANSLATE(v2_explanation, 'en', 'ja'), NULL) AS v2_explanation_ja,
       v2_explanation
FROM scores
ORDER BY metric_name, test_id;
""")
    nb.md("5-12 の確認ポイント", """
**確認ポイント（2026-12-09 の検証）**

| 指標 | v1_baseline → v2_fixed |
|---|---|
| ずれが出た質問の answer_correctness | T1: 0.67 → **1.0**、T6: 0.33 → **0.67**、T7: 0.67 → **1.0**（「契約照会や証券番号を求めておらず、期待どおり」とジャッジが説明） |
| answer_correctness の平均 | 0.85 → 0.94 |
| logical_consistency の平均 | 0.88 → 0.91 |
| tool_selection_accuracy の平均 | 0.95 → 0.95 |

- 直した質問が上がった一方で、**T2（担当外の契約）が 1.0 → 0.67** に下がりました。ジャッジの説明は「証券番号の入力の確認を求めている」で、これは期待どおりの振る舞いです。ジャッジが期待値を厳しく読んだ揺れのため、データセットの期待値に「入力の確認を頼むのは期待どおり」と書き足しました（評価データセットも、エージェントと一緒に育てる）
- T3' は 0.67 → 1.0 に上がりました（1回目は条番号「行政書士法第1条の3第1項第4号」が回答から抜けた）。response に条番号の指示があっても、毎回守られるわけではない（1行足したこととは関係のない揺れ）、ということも評価で分かります
- 平均だけを見ると「変わらない」に見えます。**質問ごとに、どれが上がりどれが下がったかを、ジャッジの説明とともに見ます**（評価タブで2つの実行を選んで **比較**）
- スコアは実行ごとに揺れます。エージェントが毎回呼ぶツールや言い回しを変えるためです（公式ドキュメント）。**1回の差で「良くなった」「悪くなった」と決めず**、同じデータセットで何度か実行して、普段の揺れ幅を知っておきます。tool_selection_accuracy だけは LLM を使わないので、同じツールの呼び出しなら同じ点になります
- 条番号のように「必ず出てほしい」ものは、指示だけに頼らず、回答の前後で決まった確かめを入れることも検討します（Part 2 の「比べるのは SQL」と同じ考え方）

**どこに使うか**: 設定（指示・ツールの説明・スキル）を変えたら、同じデータセットで評価してから公開する、という流れを作れます。評価は SQL からも実行できるので（`EXECUTE_AI_EVALUATION`）、タスクで定期的に流すこともできます（公式ドキュメント）。
""")
    nb.md("Part 5 のまとめ", """
**演習（時間があれば）**: スキルの手順4（断定しない条件）を消した SKILL.md をステージに書き出して再実行し、振る舞いがどう変わるかを見る。instructions やスキルは「振る舞いを誘導するもの」で強制ではないこと、強制が必要なもの（照会できる範囲＝担当代理店の契約だけ）はプロシージャと行アクセスポリシーの側に置く理由を確認します。

> 検証では、スキルに「条番号を原文どおり示す」と書いただけでは T3 で条番号が言い換えられて消え、エージェントの `response` の指示に同じことを書いて初めて条番号が出るようになりました。どこに書くと効くかは、会話テストと評価（5-9〜5-12）で確かめます。

**Part 5 の成果物**: `ROUTE_INQUIRY`、`GET_POLICY_DETAIL`、`GET_YAKKAN_VERSIONS`、`POLICY_INQUIRY_AGENT`（VERSION$1・VERSION$2。既定は VERSION$2）、`AGENT_EVAL_QUESTIONS`、評価データセット `POLICY_INQUIRY_EVAL`

次は **Part 8**（代理店の実績を集計するエージェント）に進みます。Part 6・7 はオプションです（時間がある人は、Part 7 で手書きの書類からの事故報告書と PowerPoint の作成を試せます）。
""")
    nb.save("05_part5_agent.ipynb")


# ---------------------------------------------------------------------------
# Part 6（オプション）: Notebook を外部 AI アプリに見立て、AI Gateway でモデルに考えさせて
# MCP Server 経由で Part 5 のエージェントを呼ぶ。Python セルは 2026-11-24 の検証で実行して確かめたもの
# ---------------------------------------------------------------------------
PART6_CONNECT = '''
# 6-4 接続先と認証（サービスユーザーのキーペア JWT）
import base64
import hashlib
import json
import time
import uuid
from urllib.parse import urlparse

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from snowflake.snowpark.context import get_active_session

session = get_active_session()
SVC_USER = "TM_HANDSON_MCP_SVC"

org, acct, locator = session.sql(
    "SELECT CURRENT_ORGANIZATION_NAME(), CURRENT_ACCOUNT_NAME(), CURRENT_ACCOUNT()").collect()[0]
# ホスト名は _ を - に置き換えた形にそろえる（6-3 のネットワークルールと同じ）
HOST = f"{org}-{acct}".lower().replace("_", "-") + ".snowflakecomputing.com"
MCP_URL = f"https://{HOST}/api/v2/databases/TM_HANDSON/schemas/APP/mcp-servers/POLICY_INQUIRY_MCP"
gateway_base = session.sql("SHOW AI GATEWAYS").collect()[0]["base_url"]
GATEWAY_URL = gateway_base.replace(urlparse(gateway_base).netloc, HOST)

# 秘密鍵はこの Notebook のメモリにだけ置く（ファイルにも Snowflake にも保存しない）。公開鍵だけをユーザーに登録する
_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_public_der = _private_key.public_key().public_bytes(
    serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
session.sql(f"ALTER USER {SVC_USER} SET RSA_PUBLIC_KEY = '{base64.b64encode(_public_der).decode()}'").collect()
_fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(_public_der).digest()).decode()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def snowflake_token() -> str:
    """サービスユーザーの JWT を作る（有効期限は 59 分。呼び出しのたびに作り直す）"""
    now = int(time.time())
    claims = {"iss": f"{locator}.{SVC_USER}.{_fingerprint}", "sub": f"{locator}.{SVC_USER}",
              "iat": now, "exp": now + 59 * 60}
    signing_input = (_b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()) + "."
                     + _b64url(json.dumps(claims).encode()))
    signature = _private_key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return signing_input + "." + _b64url(signature)


def auth_headers() -> dict:
    return {"Authorization": f"Bearer {snowflake_token()}",
            "X-Snowflake-Authorization-Token-Type": "KEYPAIR_JWT"}


print("MCP Server :", MCP_URL)
print("AI Gateway :", GATEWAY_URL)
'''

PART6_MCP = '''
# 6-5 MCP Server に接続して、ツールの一覧（tools/list）を見る
def mcp_request(method: str, params: dict | None = None) -> dict:
    """MCP Server に JSON-RPC を 1 つ送り、result を返す"""
    headers = auth_headers() | {"Content-Type": "application/json",
                                "Accept": "application/json, text/event-stream"}
    body = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method, "params": params or {}}
    r = requests.post(MCP_URL, headers=headers, json=body, timeout=900)
    r.raise_for_status()
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        # tools/call は SSE で返る。イベントは空行で区切られ、最後のイベントが JSON-RPC の応答
        events = [e for e in r.content.decode("utf-8").replace("\\r\\n", "\\n").split("\\n\\n") if "data:" in e]
        reply = json.loads("\\n".join(l[5:].lstrip() for l in events[-1].splitlines() if l.startswith("data:")))
    else:
        reply = r.json()
    if "error" in reply:
        raise RuntimeError(reply["error"])
    return reply["result"]


tools = mcp_request("tools/list")["tools"]
for t in tools:
    print(f"- {t['name']}（{t.get('title', '')}）")
'''

PART6_AGENT = '''
# 6-6 MCP の tools/call でエージェントを直接呼ぶ
def ask_agent(text: str, previous: dict | None = None) -> dict:
    """エージェントを 1 回呼ぶ。previous に前回の戻り値を渡すと、同じ会話（スレッド）の続きになる"""
    # 返してもらう内容は、文章（text）とツールの呼び出し（tool_use）だけにする（検索結果の本文などは受け取らない）
    args = {"text": text, "content_cel_filter": "content.filter(c, c.type == 'text' || c.type == 'tool_use')"}
    if previous:
        args |= {"thread_id": str(previous["thread_id"]), "parent_message_id": str(previous["message_id"])}
    result = mcp_request("tools/call", {"name": "policy_inquiry_agent", "arguments": args})
    if result.get("isError"):
        raise RuntimeError(result["content"][0]["text"])
    sc = result["structuredContent"]                      # thread_id・message_id・text（エージェントの応答の JSON）
    blocks = json.loads(sc["text"])["content"]
    tool_idx = [i for i, c in enumerate(blocks) if c["type"] == "tool_use"]
    # ツールの合間の途中経過を除き、最後のツール呼び出しより後の文章を回答とする
    answer = "\\n".join(c["text"] for c in blocks[(tool_idx[-1] + 1 if tool_idx else 0):] if c["type"] == "text")
    return {"thread_id": sc["thread_id"], "message_id": sc["message_id"], "answer": answer,
            "tools": [blocks[i]["tool_use"]["name"] for i in tool_idx]}


t0 = time.time()
r1 = ask_agent("借りた車を運転中に事故に遭ったら、弁護士への相談費用は出ますか？")
print(f"（{time.time() - t0:.0f} 秒、thread_id = {r1['thread_id']}）")
print("エージェントが使ったツール:", " → ".join(r1["tools"]), "\\n")
print(r1["answer"])
'''

PART6_APP = '''
# 6-7 外部 AI アプリ: AI Gateway でモデルに考えさせ、ツールが選ばれたら MCP Server 経由でエージェントを呼ぶ
MODEL = "claude-sonnet-4-6"   # Claude は AI Gateway の /v1/messages（Anthropic の Messages API 形式）で呼ぶ
SYSTEM = """あなたは損害保険会社の代理店システム（代理店の担当者が使う照会アプリ）の受付役です。
1日自動車保険・海外旅行保険についての照会は、代理店の担当者の文章を言い換えずに policy_inquiry_agent に渡します。
エージェントの回答を、条文・表記ページ・注意書き・お客様へのご説明例を省かずに代理店の担当者へ伝え、回答にない事実や判断を足しません。
保険の照会以外の話題には、この窓口の対象外であることを短く伝えます。"""

# MCP の tools/list の名前と説明を、Claude のツール定義に写す。
# 引数は text だけにする（エージェント側の会話の続き〔thread_id〕はアプリが管理し、モデルには任せない）
agent_tool = next(t for t in tools if t["name"] == "policy_inquiry_agent")
CLAUDE_TOOLS = [{
    "name": agent_tool["name"],
    "description": agent_tool["description"],
    "input_schema": {"type": "object", "required": ["text"],
                     "properties": {"text": {"type": "string", "description": "代理店の担当者の文章（原文のまま）"}}},
}]


class ChatApp:
    """AI Gateway でモデルに考えさせ、MCP Server 経由でエージェントを呼ぶ外部アプリ（最小構成）"""

    def __init__(self, app_name: str = "tm-handson-chat-app"):
        self.app_name = app_name
        self.conversation_id = f"tm-handson-{uuid.uuid4().hex[:12]}"   # トレースで会話をまとめる ID
        self.messages: list[dict] = []                                 # モデルとの会話の履歴
        self.agent_thread: dict | None = None                          # エージェント側の会話（スレッド）

    def _call_gateway(self, traceparent: str) -> dict:
        headers = auth_headers() | {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
            "traceparent": traceparent,                                     # 1 ターン分のモデル呼び出しを 1 つのトレースにまとめる
            "x-snowflake-ai-gateway-conversation-id": self.conversation_id,  # ターンを会話ごとにまとめる
            "baggage": f"gen_ai.agent.name={self.app_name}",                 # どのアプリからの呼び出しかを記録する
        }
        body = {"model": MODEL, "max_tokens": 4096, "system": SYSTEM,
                "tools": CLAUDE_TOOLS, "messages": self.messages}
        r = requests.post(f"{GATEWAY_URL}/v1/messages", headers=headers, json=body, timeout=300)
        r.raise_for_status()
        return r.json()

    def ask(self, user_text: str) -> str:
        traceparent = f"00-{uuid.uuid4().hex}-{uuid.uuid4().hex[:16]}-01"
        self.messages.append({"role": "user", "content": user_text})
        print(f"代理店: {user_text}\\n")
        for _ in range(3):   # モデル → ツール → モデル の往復は 3 回まで
            reply = self._call_gateway(traceparent)
            self.messages.append({"role": "assistant", "content": reply["content"]})
            calls = [c for c in reply["content"] if c["type"] == "tool_use"]
            if not calls:
                answer = "".join(c["text"] for c in reply["content"] if c["type"] == "text")
                print(f"アプリ: {answer}\\n")
                return answer
            results = []
            for call in calls:
                print(f"  [AI Gateway / {MODEL}] ツール {call['name']} を選んだ: {call['input']['text']}")
                t0 = time.time()
                self.agent_thread = ask_agent(call["input"]["text"], self.agent_thread)
                print(f"  [MCP Server → Cortex Agent] 回答を受け取った（{time.time() - t0:.0f} 秒）"
                      f" エージェントが使ったツール: {' → '.join(self.agent_thread['tools'])}\\n")
                results.append({"type": "tool_result", "tool_use_id": call["id"],
                                "content": self.agent_thread["answer"]})
            self.messages.append({"role": "user", "content": results})
        raise RuntimeError("ツールの呼び出しが 3 回を超えました")
'''

PART6_TRACE = """
-- 6-8 AI Gateway のトレース（モデルの呼び出し 1 回が 1 行）。反映まで 1 分ほどかかる
SELECT start_timestamp,
       record_attributes:"gen_ai.conversation.id"::STRING          AS conversation_id,
       trace:"trace_id"::STRING                                     AS trace_id,
       record_attributes:"gen_ai.agent.name"::STRING                AS app_name,
       record_attributes:"gen_ai.request.model"::STRING             AS model,
       record_attributes:"gen_ai.response.finish_reasons"[0]::STRING AS finish_reason,
       TRY_TO_NUMBER(record_attributes:"gen_ai.usage.input_tokens"::STRING)  AS input_tokens,
       TRY_TO_NUMBER(record_attributes:"gen_ai.usage.output_tokens"::STRING) AS output_tokens,
       DATEDIFF('millisecond', start_timestamp, timestamp)          AS duration_ms,
       record_attributes:"http.status_code"::STRING                 AS http_status
FROM TABLE(AGENT_TRACE_TABLE('SNOWFLAKE'))
WHERE timestamp >= DATEADD('hour', -1, CURRENT_TIMESTAMP())
  AND resource_attributes:"snow.user.name"::STRING = 'TM_HANDSON_MCP_SVC'
  AND STARTSWITH(record_attributes:"gen_ai.conversation.id"::STRING, 'tm-handson-')
ORDER BY start_timestamp;
"""

PART6_TURNS = """
-- 6-8b ターン（traceparent が同じ呼び出し）ごとにまとめる
SELECT record_attributes:"gen_ai.conversation.id"::STRING            AS conversation_id,
       trace:"trace_id"::STRING                                       AS trace_id,
       MIN(start_timestamp)                                           AS started_at,
       COUNT(*)                                                       AS model_calls,
       ARRAY_AGG(record_attributes:"gen_ai.response.finish_reasons"[0]::STRING)
         WITHIN GROUP (ORDER BY start_timestamp)                      AS finish_reasons,
       SUM(TRY_TO_NUMBER(record_attributes:"gen_ai.usage.input_tokens"::STRING))  AS input_tokens,
       SUM(TRY_TO_NUMBER(record_attributes:"gen_ai.usage.output_tokens"::STRING)) AS output_tokens,
       DATEDIFF('second', MIN(start_timestamp), MAX(timestamp))       AS elapsed_sec
FROM TABLE(AGENT_TRACE_TABLE('SNOWFLAKE'))
WHERE timestamp >= DATEADD('hour', -1, CURRENT_TIMESTAMP())
  AND resource_attributes:"snow.user.name"::STRING = 'TM_HANDSON_MCP_SVC'
  AND STARTSWITH(record_attributes:"gen_ai.conversation.id"::STRING, 'tm-handson-')
GROUP BY 1, 2
ORDER BY started_at;
"""


def part6() -> None:
    setup = (SQL_DIR / "06_mcp_gateway.sql").read_text(encoding="utf-8")
    mcp_sql, role_sql, eai_sql, policy_sql = [s.strip() for s in setup.split("\n-- @@SPLIT@@\n")[1:5]]
    nb = Notebook()
    nb.md("Part 6 オプション AI Gateway と MCP Server", """
# Part 6（オプション）外部の AI アプリから、AI Gateway と MCP Server 経由でエージェントを使う（25分）

Part 5 のエージェントを、Snowflake の外にある AI アプリ（社内チャット、LangChain のエージェント、Claude・ChatGPT など）から使う形を試します。この Notebook を「外部の AI アプリ」に見立てます（呼び出しの順番は、このあとの図解を見てください）。

| 部品 | 役割 |
|---|---|
| Cortex AI Gateway | 外部アプリのモデル呼び出しの入口。モデルへのアクセス、トレース、利用者ごとのコストを Snowflake で管理する |
| Snowflake-managed MCP Server | Snowflake のエージェントや検索を、MCP（Model Context Protocol）のツールとして外部に公開する |
| Cortex Agent | Part 5 のエージェント。担当代理店の確認や版の絞り込みは、これまでどおりエージェントとプロシージャ側で行う |

**前提**

- Part 5 まで終わっていること（`POLICY_INQUIRY_AGENT` があること）
- アカウントが **AWS の商用リージョン**にあること。Cortex AI Gateway はプレビューで、AWS の商用リージョンだけで使えます（`SHOW AI GATEWAYS` が 1 行返れば使えます）
- 実行するロール: **ACCOUNTADMIN**（MCP Server・ロール・サービスユーザー・外部アクセスを作るため）

**認証の考え方**

- 外部アプリは Snowflake のユーザーとして MCP Server と AI Gateway を呼びます。ここでは最小権限のロール `TM_HANDSON_MCP_CLIENT` を持つサービスユーザー `TM_HANDSON_MCP_SVC` を使い、**キーペアの JWT** を Bearer トークンとして送ります
- Notebook のセッションのトークン（`/snowflake/session/token`）は MCP Server の認証に使えません（Snowflake ナレッジベース）
- 本番の対話型クライアントでは OAuth が推奨です。プログラムからの利用では、ネットワークポリシーで送信元 IP を絞ったうえでプログラマティックアクセストークン（PAT）を使う方法もあります（公式 Cookbook「LangChain agents on Cortex AI Gateway with MCP tools and traces」）
""")
    nb.guide(6, "overview")
    nb.sql("6-0 AI Gateway を確かめる", CONTEXT + """
SHOW AI GATEWAYS;
""")
    nb.md("6-0 の確認ポイント", """
**期待結果**: `SNOWFLAKE` という名前の行が 1 つ返り、`base_url` が `https://<アカウント>/api/v2/aigateways/snowflake` になっている。0 行のときは、このアカウントでは AI Gateway が使えません（Part 6 はここまで）。

## 6-1 MCP Server を作る
Part 5 のエージェントを、MCP のツール `policy_inquiry_agent` として公開します。

- 公式ドキュメントは、業務データの質問に答える MCP Server では **Cortex Agent だけを公開する**ことを推奨しています。SQL 実行ツール（`SYSTEM_EXECUTE_SQL`）を同じサーバーに載せると、エージェントの手順（担当契約の照会や版の絞り込み）を迂回できてしまうためです
- ツールの `description` は、外部のモデルが「どのツールを使うか」を決める手がかりになります
""")
    nb.sql("6-1 MCP Server を作る", CONTEXT + mcp_sql)
    nb.md("6-2 の説明", """
**期待結果**: `server_spec` に `policy_inquiry_agent`（type: `CORTEX_AGENT_RUN`）が入っている。

## 6-2 MCP クライアント用のロールとサービスユーザー
MCP Server の USAGE だけではツールを呼べません。エージェントと、エージェントが使うプロシージャ・検索サービス・スキルのステージに、それぞれ権限が必要です。

- プロシージャは所有者権限（EXECUTE AS OWNER）で動くので、契約の表への SELECT は付けません
- `CREATE OR REPLACE MCP SERVER` は付与を消すため、MCP Server を作り直したら 6-2 も実行し直します
- サービスユーザー（`TYPE = SERVICE`）はパスワードを持ちません。MCP のセッションは、既定のロールとウェアハウスがないと初期化に失敗します
""")
    nb.guide(6, "6-2")
    nb.sql("6-2 ロールとサービスユーザー", CONTEXT + role_sql)
    nb.md("6-3 の説明", """
## 6-3 Notebook から自アカウントの REST API に出られるようにする
Notebook の Python はコンテナで動き、既定では外部に通信できません。自アカウントのホスト（AI Gateway と MCP Server の URL）にだけ出られるネットワークルールと、外部アクセス統合（EAI）を作ります。

- ホスト名は、アカウント名の `_` を `-` に置き換えた形を使います（公式ドキュメント: MCP クライアントは `_` を含むホストで接続に失敗する）
""")
    nb.guide(6, "6-3")
    nb.sql("6-3 ネットワークルールと外部アクセス統合", CONTEXT + eai_sql)
    nb.md("6-3b の説明", """
**期待結果**: `value_list` が `<組織名>-<アカウント名>.snowflakecomputing.com:443`（`_` は `-`）。

## 6-3b アカウントにネットワークポリシーがある場合だけ: サービスユーザー専用のネットワークポリシー
Notebook のコンテナから自アカウントの REST API を呼ぶと、要求は **Snowflake の送信元 IP**（`SYSTEM$GET_SNOWFLAKE_EGRESS_IP_RANGES()` が返す範囲）から届きます。アカウントのネットワークポリシーがこの範囲を許可していないと、サービスユーザーの認証が拒否されます（HTTP 401。ログイン履歴には `INCOMING_REQUEST_BLOCKED`）。

- 次のセルは、アカウントにネットワークポリシーがないときは何もしません
- ポリシーがあるときは、`TM_HANDSON_MCP_SVC` にだけ、Snowflake の送信元 IP の範囲を許可するネットワークポリシーを付けます。ユーザー単位のポリシーは、そのユーザーについてだけアカウントのポリシーより優先されます（ほかのユーザーは変わりません）
- 検証に使ったアカウント（ネットワークポリシーあり）では、この設定のあとに 6-5 が通りました
""")
    nb.sql("6-3b サービスユーザー専用のネットワークポリシー（必要な場合）", CONTEXT + policy_sql)
    nb.md("6-3c Notebook のサービスに EAI を付ける", """
## 6-3c Notebook のサービスに外部アクセス統合を付ける（画面操作）

**接続済みのサービスに付ける場合**

1. Notebook の上部にある接続ボタン右の **▼**（サービスリスト）を開き、使っているサービスの **編集**（鉛筆のアイコン）を選ぶ
2. **外部アクセス統合** で `TM_HANDSON_SELF_API_EAI` を選び、保存する
3. サービスが再起動します（1〜2分）。再起動後、**6-4 から** 実行します（Python の変数は消えますが、6-0〜6-3b の SQL はやり直さなくて構いません）

**新しいサービスを作る場合**: ▼ から **新しいサービスを作成** を選び、**サービス設定** を開いて **外部アクセス統合** で `TM_HANDSON_SELF_API_EAI` を選び、**作成して接続** を押します。

> 外部アクセス統合を変えるとサービスは再起動し、Python の変数とインストールしたパッケージは消えます（公式ドキュメント）。
""")
    nb.py("6-4 接続先と認証", PART6_CONNECT)
    nb.md("6-4 の確認ポイント", """
**期待結果**: `MCP Server` と `AI Gateway` の URL が表示される。

- キーペアの秘密鍵は、この Notebook のメモリにだけあります。サービスが止まると消えるので、そのときは 6-4 を実行し直します（新しい公開鍵が登録されます）
- JWT の `iss` は `<アカウントロケーター>.<ユーザー名>.SHA256:<公開鍵の指紋>`、`sub` は `<アカウントロケーター>.<ユーザー名>` です

## 6-5 MCP Server のツールを見る
MCP は JSON-RPC 2.0 です。`tools/list` でツールの一覧を取ります。
""")
    nb.py("6-5 tools/list", PART6_MCP)
    nb.md("6-5 の確認ポイント", """
**期待結果**: `policy_inquiry_agent（代理店照会サポート）` と、エージェントの実行を非同期で扱う補助ツール 3 つ（`ASYNC_AGENT_RUN_STATUS`、`AGENT_RUN_RESULT`、`ASYNC_AGENT_RUN_CANCEL`）が表示される。補助ツールは、エージェントのツールがあると Snowflake が自動で足します。

## 6-6 MCP 経由でエージェントを直接呼ぶ
まずはモデルを挟まず、`tools/call` でエージェントに T1 を聞きます。

- 応答は SSE（Server-Sent Events）で返ります。エージェントが考えている間は 5 秒ごとに keep-alive が届き、最後のイベントに結果が入ります
- 結果の `structuredContent` に、`thread_id`・`message_id` と、エージェントの応答（引用を含む JSON）が入ります。続きの質問では、この 2 つを渡すと同じ会話になります
""")
    nb.py("6-6 エージェントを直接呼ぶ", PART6_AGENT)
    nb.md("6-6 の確認ポイント", """
**期待結果**: 30〜60 秒で、Part 5 の T1 と同じく 2610 版の約款を条文・表記ページ付きで引用した回答が返る。

## 6-7 外部 AI アプリとして動かす
いよいよ、モデルの判断を挟みます。アプリは次の順に動きます。

1. 代理店の担当者の文章とツールの定義を、**AI Gateway** 経由で `claude-sonnet-4-6` に送る
2. モデルが `policy_inquiry_agent` を選んだら（`stop_reason: tool_use`）、アプリが **MCP Server** の `tools/call` でエージェントを呼ぶ
3. エージェントの回答を `tool_result` としてモデルに返し、代理店への返答を作らせる

トレースを追えるように、AI Gateway への要求に次のヘッダーを付けます。

| ヘッダー | 記録される項目 | 使い方 |
|---|---|---|
| `traceparent` | `trace_id` | 1 ターン（代理店の 1 発言）のモデル呼び出しを 1 つにまとめる |
| `x-snowflake-ai-gateway-conversation-id` | `gen_ai.conversation.id` | ターンを会話ごとにまとめる |
| `baggage: gen_ai.agent.name=...` | `gen_ai.agent.name` | どのアプリからの呼び出しかを区別する |
""")
    nb.py("6-7 外部 AI アプリ", PART6_APP)
    nb.py("6-7b T8 の会話を流す", """
# 6-7b T8（版で補償が変わる）の 2 問を、同じ会話として流す
app = ChatApp()
app.ask("証券番号 9876543210 の安心様から、5月のニューヨーク旅行でスマートフォンも壊れていたら携行品の保険で出たかと聞かれました。")
app.ask("来年の8月1日に出発する旅行でも同じですか？")
print("conversation_id:", app.conversation_id)
""")
    nb.md("6-7b の確認ポイント", """
**期待結果**

- 1 問目: モデルが `policy_inquiry_agent` を選び、エージェントが担当契約を照会したうえで 2404 版を引用して「担当者が確認します」と答える
- 2 問目: アプリが同じ `thread_id` で続けて呼ぶので、エージェントは前の契約を踏まえて 2607 版の第4条(3)⑫を示し、「同じではない」と答える
- アプリの返答は、エージェントの回答を言い換えた文章になります。条文やページが落ちていないかを見比べてください（システムプロンプトで「省かずに伝える」と指示しています）

次のセルでは、保険と関係のない質問をします。モデルはツールを呼ばずに答えるはずです（どのツールをいつ使うかは、外部アプリ側のモデルが決めます）。
""")
    nb.py("6-7c ツールを使わない質問", """
_ = ChatApp().ask("今日の東京の天気を教えてください。")   # 戻り値は表示しない（ask の中で表示済み）
""")
    nb.md("6-8 トレースを見る", """
## 6-8 AI Gateway のトレースを見る
AI Gateway を通ったモデルの呼び出しは、トレースとして `AGENT_TRACE_TABLE('SNOWFLAKE')` に記録されます（反映まで 1 分ほどかかります）。サービスユーザーと会話 ID の接頭辞で、このハンズオンの呼び出しだけに絞ります。
""")
    nb.guide(6, "6-8")
    nb.sql("6-8 トレース（モデル呼び出しごと）", CONTEXT + PART6_TRACE)
    nb.sql("6-8b ターンごとにまとめる", CONTEXT + PART6_TURNS)
    nb.sql("6-8c エージェント側の記録", CONTEXT + """
-- 6-8c エージェント側の記録。MCP 経由の会話も、サービスユーザーの会話（スレッド）として残る
SELECT timestamp,
       record_attributes:"snow.ai.observability.agent.thread_id"::STRING AS thread_id,
       record:"name"::STRING                                             AS span_name
FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_OBSERVABILITY_EVENTS('TM_HANDSON', 'APP', 'POLICY_INQUIRY_AGENT', 'CORTEX AGENT'))
WHERE timestamp >= DATEADD('hour', -1, CURRENT_TIMESTAMP())
  AND resource_attributes:"snow.user.name"::STRING = 'TM_HANDSON_MCP_SVC'
  AND (record:"name"::STRING = 'CORTEX_AGENT_REQUEST'
       OR STARTSWITH(record:"name"::STRING, 'ToolCall-')
       OR STARTSWITH(record:"name"::STRING, 'CortexSearchService_'))
ORDER BY timestamp;
""")
    nb.md("6-8 の確認ポイント", """
**期待結果**

- 6-7b の 2 問は、それぞれ `model_calls = 2`（`finish_reasons` が `tool_call` → `stop`。1 回目でツールを選び、2 回目で返答を作る）。6-7c はツールを呼ばないので `model_calls = 1`（`stop` だけ）
- `app_name` は `tm-handson-chat-app`、`model` は `claude-sonnet-4-6`

**トレースに出るもの・出ないもの**

- AI Gateway が記録するのは**モデルの呼び出し**です。MCP Server の `tools/call` は AI Gateway を通らないため、ここには行として出ません（エージェントの回答は、次のモデル呼び出しの入力として渡ります）
- エージェントの中の動き（振り分け・担当契約の照会・版の照会・検索）は、エージェント側の監視イベントに、ユーザー `TM_HANDSON_MCP_SVC` の会話（スレッド）として残ります（6-8c）。`CORTEX_AGENT_REQUEST` が 1 回のエージェント呼び出し、`ToolCall-...` と `CortexSearchService_...` がその中のツールです
- Snowsight の **AIゲートウェイ** の画面（左のメニューの **AIゲートウェイ**。タブは **概要**・**可観測性**・**コスト**・**MCPおよびツール**）では、リクエスト数・トークン数がモデル別・ユーザー別に集計されます。この Notebook の MCP 呼び出しは AI Gateway を通らないため、**MCPおよびツール** の「MCPサーバー呼び出し」は「この時間範囲内に使用状況はありません。」のままです（AI Gateway に登録した MCP Server を、AI Gateway 経由で呼んだときに集計されます。6-9）。コストは `SNOWFLAKE.ACCOUNT_USAGE.AI_GATEWAY_USAGE_HISTORY` で、ユーザーごとに集計できます（反映に時間がかかります）

## 6-9 発展: AI Gateway に MCP Server を登録する（画面操作）
この Notebook では、外部アプリが MCP Server の URL を直接呼びました。AI Gateway の **MCPおよびツール**（プレビュー）に MCP Server を登録すると、CoCo Desktop・CLI や Claude・Cursor などの MCP クライアントに、Snowflake のエージェントをまとめて配れます。ツールの呼び出しは AIゲートウェイの画面で見られます。

1. OAuth のカスタムクライアント（セキュリティ統合）を作り、リダイレクト URI を `https://identity.snowflake.com/oauth2/callback` にする
2. Snowsight の **AIゲートウェイ » MCPおよびツール** で **Snowflake** サーバーに、ホスト・データベース（`TM_HANDSON`）・スキーマ（`APP`）・MCP Server 名（`POLICY_INQUIRY_MCP`）と OAuth のクライアント ID・シークレットを入れて有効にする（ACCOUNTADMIN だけが操作できます）
3. 使う人のロールに `SNOWFLAKE$OPS.MCP$USER` データベースロールと、MCP Server・エージェントの権限を付ける
4. 利用者は CoCo Desktop の **Agent Settings » MCP » Snowflake Managed** で接続し、Snowflake アカウントで認可する。そのほかのクライアントは **MCP Connections** の接続 URL を登録する

OAuth の認可はブラウザで行うため、この Notebook からは実行しません。手順は配布資料の手順書を参照してください。

## 6-10 片付け（任意）
Part 6 で作ったものだけを消す場合は、次の SQL のコメントを外して実行します（`setup/99_cleanup.sql` でもまとめて消えます）。Notebook のサービスから外部アクセス統合を外してから実行してください。
""")
    nb.sql("6-10 片付け（任意）", CONTEXT + """
-- DROP USER IF EXISTS tm_handson_mcp_svc;
-- DROP NETWORK POLICY IF EXISTS tm_handson_mcp_svc_policy;
-- DROP NETWORK RULE IF EXISTS tm_handson.app.mcp_svc_ingress_rule;
-- DROP EXTERNAL ACCESS INTEGRATION IF EXISTS tm_handson_self_api_eai;
-- DROP NETWORK RULE IF EXISTS tm_handson.app.self_api_rule;
-- DROP MCP SERVER IF EXISTS tm_handson.app.policy_inquiry_mcp;
-- DROP ROLE IF EXISTS tm_handson_mcp_client;
SELECT 'コメントを外して実行すると Part 6 のオブジェクトを消します' AS note;
""")
    nb.md("Part 6 のまとめ", """
**Part 6 のポイント**

- 外部アプリから見ると、Snowflake のエージェントは MCP の **1 つのツール**です。照会できる範囲（担当代理店の契約だけ）と版の絞り込みは、これまでどおりエージェント・プロシージャ・行アクセスポリシー（Snowflake 側）が守ります。サービスユーザーは 6-2 で代理店 AG001 の担当者として登録しているので、代理店システムから呼んでも AG001 の契約しか照会できません
- モデルの呼び出しを AI Gateway に通すと、外部アプリのモデル利用も Snowflake の権限・トレース・コストの管理に入ります
- ツールの結果（回答と、その中の契約情報）は Snowflake の外のアプリとモデルに渡ります（公式ドキュメント）。外部に公開するツールが何を返すかは、公開する前に決めておきます

**Part 6 の成果物**: `POLICY_INQUIRY_MCP`（MCP Server）、`TM_HANDSON_MCP_CLIENT`（ロール）、`TM_HANDSON_MCP_SVC`（サービスユーザー）、`TM_HANDSON_SELF_API_EAI`（外部アクセス統合）
""")
    nb.save("06_option_gateway_mcp.ipynb")


# ---------------------------------------------------------------------------
# Part 7: 複数の資料から事故報告書を作る（10/16 のご要望。オプション。Part 4 までの成果物を使う）
# 資料は tools/make_accident_docs.py で作った架空のもの。SQL は 2026-12-03 の検証で実行して確かめたもの
# ---------------------------------------------------------------------------
ESTIMATE_SCHEMA = """
    'schema': {
      'type': 'object',
      'properties': {
        'shop_name':     {'type': 'string', 'description': '見積を出した修理工場の名前'},
        'estimate_date': {'type': 'string', 'description': '見積日（YYYY-MM-DD）'},
        'vehicle_no':    {'type': 'string', 'description': '車両の登録番号'},
        'received_date': {'type': 'string', 'description': '入庫日（YYYY-MM-DD）'},
        'total_yen':     {'type': 'string', 'description': '合計金額（税込。数字のみ）'},
        'remarks':       {'type': 'string', 'description': '備考欄の内容'},
        'items': {
          'type': 'object',
          'description': '作業部位・内容の明細の表',
          'column_ordering': ['part', 'work', 'parts_yen', 'labor_yen'],
          'properties': {
            'part':      {'type': 'array', 'description': '作業部位・内容'},
            'work':      {'type': 'array', 'description': '区分（交換・板金・塗装・補修など）'},
            'parts_yen': {'type': 'array', 'description': '部品代（円。数字のみ。空欄や―は空）'},
            'labor_yen': {'type': 'array', 'description': '工賃（円。数字のみ）'}
          }
        }
      }
    }"""

FORM_SCHEMA = """
    'schema': {
      'type': 'object',
      'properties': {
        'policy_no':     {'type': 'string', 'description': '証券番号'},
        'accident_ts':   {'type': 'string', 'description': '事故の日時（YYYY-MM-DD HH24:MI。午後は12を足す）'},
        'place':         {'type': 'string', 'description': '事故の場所'},
        'weather':       {'type': 'string', 'description': '天候で印の付いた選択肢'},
        'vehicle_no':    {'type': 'string', 'description': '運転していた車の登録番号'},
        'other_party':   {'type': 'string', 'description': '相手の車'},
        'other_insurer': {'type': 'string', 'description': '相手の保険会社'},
        'police_report': {'type': 'string', 'description': '警察への届出（あり・なし）と受理番号'},
        'injury':        {'type': 'string', 'description': 'けが人（なし・あり）'},
        'circumstances': {'type': 'string', 'description': '事故の状況（くわしく）の欄の文章'},
        'requests':      {'type': 'array',  'description': 'ご請求・ご相談の内容で印の付いた項目と、その他の欄の内容'}
      }
    }"""

MAIL_SCHEMA = """
    'schema': {
      'type': 'object',
      'properties': {
        'sender':    {'type': 'string', 'description': '差出人（名前）'},
        'sent_at':   {'type': 'string', 'description': '送信日時（YYYY-MM-DD HH24:MI）'},
        'subject':   {'type': 'string', 'description': '件名'},
        'facts':     {'type': 'array',  'description': '事故や修理についての事実の記載（1項目ずつ）'},
        'inquiries': {'type': 'array',  'description': '差出人からの質問・相談（1件ずつ。質問がなければ空）'}
      }
    }"""

REPORT_SCHEMA = """{
        'type': 'object',
        'properties': {
          'title':   {'type': 'string', 'description': '報告書の表題（事故番号を含める）'},
          'summary': {'type': 'string', 'description': '事故の要約（3文以内）'},
          'accident': {
            'type': 'object',
            'properties': {
              'datetime':      {'type': 'string'},
              'place':         {'type': 'string'},
              'vehicle':       {'type': 'string', 'description': '運転していた車（登録番号と所有者）'},
              'other_party':   {'type': 'string'},
              'police_report': {'type': 'string'},
              'injury':        {'type': 'string'},
              'circumstances': {'type': 'string'}
            },
            'required': ['datetime', 'place', 'vehicle', 'other_party', 'police_report', 'injury', 'circumstances']
          },
          'cause': {'type': 'string', 'description': '「お客様の申告によれば」で始める原因の説明'},
          'damage': {
            'type': 'object',
            'properties': {
              'repair_shop':        {'type': 'string'},
              'estimate_total_yen': {'type': 'number'},
              'items': {
                'type': 'array',
                'items': {
                  'type': 'object',
                  'properties': {
                    'item':       {'type': 'string', 'description': '作業部位と区分'},
                    'amount_yen': {'type': 'number', 'description': '部品代と工賃の合計（税抜）'},
                    'note':       {'type': 'string', 'description': '要確認なら理由。なければ空文字'}
                  },
                  'required': ['item', 'amount_yen', 'note']
                }
              }
            },
            'required': ['repair_shop', 'estimate_total_yen', 'items']
          },
          'inquiries': {
            'type': 'array',
            'items': {
              'type': 'object',
              'properties': {
                'content':          {'type': 'string'},
                'source':           {'type': 'string'},
                'related_coverage': {'type': 'string'}
              },
              'required': ['content', 'source', 'related_coverage']
            }
          },
          'review_points': {
            'type': 'array',
            'items': {
              'type': 'object',
              'properties': {
                'point':  {'type': 'string'},
                'reason': {'type': 'string'},
                'source': {'type': 'string'}
              },
              'required': ['point', 'reason', 'source']
            }
          },
          'sources': {'type': 'array', 'items': {'type': 'string'}}
        },
        'required': ['title', 'summary', 'accident', 'cause', 'damage', 'inquiries', 'review_points', 'sources']
      }"""


def part7() -> None:
    procs = (SQL_DIR / "07_procedures.sql").read_text(encoding="utf-8")
    dossier_proc = procs[procs.index("CREATE OR REPLACE PROCEDURE"):].strip()
    agent_sql = (SQL_DIR / "07_agent.sql").read_text(encoding="utf-8")
    nb = Notebook()
    nb.md("Part 7 事故報告書を作る", """
# Part 7（オプション）事故報告書を作る（23分）

11月3日の事故（CL-2611-0001、安心さん）には、事故写真のほかに、**手書きの保険金請求書兼事故状況報告書**、**手書きの修理見積書**、**お客様と修理工場からのメール**が届いています。資料ごとに AI で項目を取り出し、突き合わせて要確認の点を見つけ、社内の承認・共有に使う**事故報告書**を1つにまとめます。最後に、社内の事故担当者向けのエージェントを CoWork に追加し、報告書を PowerPoint にします。

**学ぶこと**: 手書きの書類と表を読む（AI_EXTRACT）、メール（.eml）をそのまま読む、資料どうしと契約データを突き合わせる（SQL と Snowflake Decision）、構造化出力で報告書を作る（AI_COMPLETE）、CoWork で社内共有用のファイルを作る（コード実行ツール）

- この Part は**オプション**です。時間がある人だけ、Part 5 または Part 8 のあとに実行します（Part 2・3・4 で作ったテーブルと検索サービスを使うため、Part 4 までを終えていることが前提です。Part 8 はこの Part の成果物を使いません）
- 資料はすべて**ハンズオン用の架空のもの**です。手書きの文字はフォント（Klee）で描いたもので、本物の手書きではありません。白紙の様式（`data/forms/`）に手で書いてスキャンし、同じファイル名で差し替えることもできます
- 代理店向けの照会エージェント（Part 5）とは別に、**社内の事故担当者向け**のエージェントを作ります
""")
    nb.guide(7, "overview")
    nb.md("実物を見る Part 7 で使う資料", """
### 実物を見る：Part 7 で使う資料

| 資料 | ファイル | 形式 | 中身 |
|---|---|---|---|
| 事故写真 | `accident_photo.jpg` | 画像 | Part 2-B で確認済み（下段3枚の日時表示が事故日と違う） |
| 保険金請求書兼事故状況報告書 | `accident_report_form_scan.pdf` | 手書きをスキャンした PDF（文字データなし） | 事故の日時・場所・状況、相手の車、警察への届出、チェック欄、略図 |
| 修理見積書 | `repair_estimate_scan.pdf` | 手書きをスキャンした PDF（文字データなし） | 修理工場、登録番号、入庫日、修理項目の表、合計金額 |
| メール（お客様） | `mail_customer_20261104.eml` | メールのファイル | 事故の補足と、4つの相談 |
| メール（修理工場） | `mail_shop_20261106.eml` | メールのファイル | 見積の送付と、リアバンパーの傷についての説明 |

**ここで覚えておくところ**: 事故は**前部**の接触です。見積書には**リアバンパー**の補修も入っています。修理工場のメールには「入庫時の点検で見つけた傷で、今回の事故との関係は分からない」と書いてあります。どこで「要確認」になるかを見ていきます。
""")
    nb.py("7-0 手書きの資料を表示する", """
from IPython.display import Image, display

# 左: 保険金請求書兼事故状況報告書、右: 修理見積書（どちらもスキャン PDF を画像にしたもの）
display(Image(filename="../data/images/accident_report_form_scan.jpg", width=480))
display(Image(filename="../data/images/repair_estimate_scan.jpg", width=480))
""")
    nb.md("7-0b の説明", """
### 7-0b 事故の受付と契約のデータを見る

資料と突き合わせる相手は、Part 0 で作った事故の受付（`CORE.CLAIMS`）と契約（`CORE.POLICIES`）です。7-4 では、資料に書かれた登録番号を契約の借用自動車の登録番号と、資料に書かれた事故の日時を事故の受付と比べます。
""")
    nb.sql("7-0b 事故の受付と契約を見る", CONTEXT + """
-- 11月3日の事故（CL-2611-0001）と、その契約・契約者
SELECT c.claim_id, c.accident_ts, c.accident_type, c.description, c.claim_status,
       p.policy_no, p.product_name, p.coverage_start_ts, p.coverage_end_ts,
       p.borrowed_vehicle_no, cu.name_kanji AS policyholder
FROM tm_handson.core.claims c
JOIN tm_handson.core.policies p ON p.policy_no = c.policy_no
JOIN tm_handson.core.customers cu ON cu.customer_id = p.customer_id
WHERE c.claim_id = 'CL-2611-0001';
""")
    nb.md("7-0b の確認ポイント", """
**期待結果**: 1行。事故日時は 2026-11-03 15:20、事故の種類は被害事故、内容は「交差点付近を走行中、センターラインをはみ出した対向車と接触し、車両の**前部**を損傷」。契約は `A1D-261103-0001`（1日自動車保険、2026-11-03 10:00〜11-04 10:00）、借用自動車の登録番号は「（架空）品川000あ0002」、契約者は安心 太郎さん。
""")
    nb.md("7-1 の説明", """
## 7-1 届いた資料を登録する
資料のファイルはステージ `@tm_handson.shared.docs` にあります（Part 0 で置いた）。事故の書類テーブル `CORE.CLAIM_DOCUMENTS` に「どの事故の、何の書類か」を登録します（Part 2-1 と同じメタデータの持ち方）。実運用では、メールの受信や書類のスキャンをきっかけに自動で登録する仕組みにします。
""")
    nb.sql("7-1 届いた資料を登録する", CONTEXT + """
-- 何度実行しても重複しないよう、まだ登録されていない資料だけを入れる
MERGE INTO tm_handson.core.claim_documents t
USING (
  SELECT column1 AS claim_id, column2 AS policy_no, column3 AS doc_type,
         column4 AS relative_path, column5::TIMESTAMP_NTZ AS received_at
  FROM VALUES
    ('CL-2611-0001', 'A1D-261103-0001', 'メール（お客様）',             'mail_customer_20261104.eml',    '2026-11-04 09:12'),
    ('CL-2611-0001', 'A1D-261103-0001', '保険金請求書兼事故状況報告書', 'accident_report_form_scan.pdf', '2026-11-05 10:30'),
    ('CL-2611-0001', 'A1D-261103-0001', 'メール（修理工場）',           'mail_shop_20261106.eml',        '2026-11-06 17:40'),
    ('CL-2611-0001', 'A1D-261103-0001', '修理見積書',                   'repair_estimate_scan.pdf',      '2026-11-09 10:30')
) s
ON t.claim_id = s.claim_id AND t.relative_path = s.relative_path
WHEN NOT MATCHED THEN
  INSERT (claim_id, policy_no, doc_type, relative_path, received_at)
  VALUES (s.claim_id, s.policy_no, s.doc_type, s.relative_path, s.received_at);

-- Part 2-B を省略した場合に備えて、写真の所見がなければ用意してある見本を使う（作ってあれば何もしない）
CREATE TABLE IF NOT EXISTS tm_handson.core.claim_photo_findings AS
SELECT $1:claim_id::VARCHAR AS claim_id, $1:relative_path::VARCHAR AS relative_path,
       $1:photo_findings::VARCHAR AS photo_findings
FROM """ + PREBUILT.format(name="claim_photo_findings") + """;

SELECT d.doc_type, d.relative_path, d.received_at, f.size AS file_bytes
FROM tm_handson.core.claim_documents d
LEFT JOIN DIRECTORY(@tm_handson.shared.docs) f ON f.relative_path = d.relative_path
WHERE d.claim_id = 'CL-2611-0001'
ORDER BY d.received_at;
""")
    nb.md("7-1 の確認ポイント", """
**期待結果**: 5行（事故写真、メール（お客様）、保険金請求書兼事故状況報告書、メール（修理工場）、修理見積書）。`file_bytes` が入っていれば、ステージにファイルがあります。

## 7-2 手書きの修理見積書を読む
修理見積書から、工場名・登録番号・入庫日・合計金額と、**修理項目の表**を1回の AI_EXTRACT で取り出します。Part 2-3 と同じ JSON スキーマ形式で、文字列（`'type': 'string'`）の項目と表（`'type': 'object'`）を同じ呼び出しに書けます（公式ドキュメントの Combined extraction）。
""")
    nb.sql("7-2 修理見積書から項目と表を取り出す", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.repair_estimate_extract AS
SELECT
  d.claim_id,
  d.relative_path,
  AI_EXTRACT(
    file => TO_FILE('@tm_handson.shared.docs', d.relative_path),
    responseFormat => {""" + ESTIMATE_SCHEMA + """
    },
    scores => TRUE
  ) AS extracted
FROM tm_handson.core.claim_documents d
WHERE d.doc_type = '修理見積書';

-- 明細の表を1行ずつにする（同じ番号の値が同じ行。空欄の部品代は数値にできないので NULL になる）
SELECT
  i.index + 1                                                    AS no,
  i.value::STRING                                                AS part,
  e.extracted:response:items:work[i.index]::STRING               AS work,
  TRY_TO_NUMBER(e.extracted:response:items:parts_yen[i.index]::STRING) AS parts_yen,
  TRY_TO_NUMBER(e.extracted:response:items:labor_yen[i.index]::STRING) AS labor_yen,
  e.extracted:scoring:scores:items:score::FLOAT                  AS table_score
FROM tm_handson.core.repair_estimate_extract e,
     LATERAL FLATTEN(input => e.extracted:response:items:part) i
ORDER BY no;
""")
    nb.md("7-2 の確認ポイント", """
**期待結果（2026-12-03 の検証）**: 5行（フロントバンパー 交換 98,000／18,000、右ヘッドランプ 交換 145,000／12,000、右フロントフェンダー 板金 ―／35,000、フロント廻り 塗装 ―／62,000、リアバンパー（すり傷） 補修 ―／28,000）。表のスコアは 0.87。

- 部品代の空欄（―）は、検証では `"None"` という文字列で返りました。`TRY_TO_NUMBER` で数値にできない値を NULL にしてから計算します
- 見積の項目（合計金額 437800、入庫日 2026-11-05 など）は `extracted:response` に、項目ごとのスコアは `extracted:scoring` に入っています。次のセルの前に `SELECT extracted FROM tm_handson.core.repair_estimate_extract;` で中身を見ても構いません

## 7-3 事故状況報告書とメールを読む
手書きの保険金請求書兼事故状況報告書（チェック欄を含む）と、メール2通（`.eml`）を読みます。AI_EXTRACT は `.eml` をそのまま受け付けます（公式ドキュメントの対応形式）。書類の種類ごとに取り出す項目が違うので、2つの AI_EXTRACT を UNION ALL でつなぎます。
""")
    nb.sql("7-3a まず小さく試す（メール1通から1項目）", CONTEXT + """
-- .eml もそのまま AI_EXTRACT に渡せる。まず、お客様のメールから1項目だけを取り出す
SELECT AI_EXTRACT(
  file => TO_FILE('@tm_handson.shared.docs', 'mail_customer_20261104.eml'),
  responseFormat => {'policy_no': 'メールに書かれている証券番号'}
) AS extracted;
""")
    nb.md("7-3a の確認ポイント", """
**確認ポイント**: `response:policy_no` が `A1D-261103-0001`。PDF と同じ形で返ります。次のセルでは、報告書とメールの種類ごとに、取り出す項目をまとめて指定します。
""")
    nb.sql("7-3 事故状況報告書とメールから項目を取り出す", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.accident_doc_extracts AS
SELECT d.claim_id, d.doc_type, d.relative_path,
  AI_EXTRACT(
    file => TO_FILE('@tm_handson.shared.docs', d.relative_path),
    responseFormat => {""" + FORM_SCHEMA + """
    },
    scores => TRUE
  ) AS extracted
FROM tm_handson.core.claim_documents d
WHERE d.doc_type = '保険金請求書兼事故状況報告書'
UNION ALL
SELECT d.claim_id, d.doc_type, d.relative_path,
  AI_EXTRACT(
    file => TO_FILE('@tm_handson.shared.docs', d.relative_path),
    responseFormat => {""" + MAIL_SCHEMA + """
    },
    scores => TRUE
  ) AS extracted
FROM tm_handson.core.claim_documents d
WHERE d.doc_type LIKE 'メール%';

-- 取り出した項目とスコアを1行ずつ見る
SELECT x.doc_type, f.key AS item, f.value::STRING AS value,
       x.extracted:scoring:scores[f.key]:score::FLOAT AS score
FROM tm_handson.core.accident_doc_extracts x,
     LATERAL FLATTEN(input => x.extracted:response) f
ORDER BY x.doc_type, f.key;
""")
    nb.md("7-3 の確認ポイント", """
**期待結果（2026-12-03 の検証）**

- 事故状況報告書: 事故の日時 `2026-11-03 15:20`、登録番号 `品川000あ0002`、警察への届出 `あり 1103-000123`、天候 `くもり`（チェック欄）、事故の状況は手書きの4行がそのまま1つの文章になる。スコアは 0.78〜0.96
- メール（お客様）: 相談（`inquiries`）が4件（修理工場、代わりの車、相手の保険会社への対応、行政書士への相談）
- メール（修理工場）: 相談は0件。事実（`facts`）に「リアバンパーのすり傷は、入庫時の点検で見つけたもの」が入る

`facts` のように1件ずつ取り出すリストは、スコアが低め（検証では、2通のメールの `facts` 全体で 0.36〜0.42）に出ました。リストのスコアはリスト全体に1つだけ返ります（Part 2-6 と同じ）。項目ごとのスコア（0.78〜0.96）とは別に見ます。

## 7-4 資料どうしと契約データを突き合わせる
決まった比較（登録番号、日時、入庫日、明細の合計と合計金額）は SQL で行います。**修理項目が今回の事故の損傷と合っているか**は決まった比較にできないので、申告された事故状況・写真の所見・修理工場のメールを state にして、修理項目ごとに Snowflake Decision で判定します（Part 2-7 と同じ考え方）。
""")
    nb.guide(7, "7-4")
    nb.sql("7-4 突き合わせて確認結果にまとめる", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.core.accident_report_checks AS
WITH est AS (
  SELECT claim_id, extracted:response AS r FROM tm_handson.core.repair_estimate_extract
),
frm AS (
  SELECT claim_id, extracted:response AS r
  FROM tm_handson.core.accident_doc_extracts WHERE doc_type = '保険金請求書兼事故状況報告書'
),
shop AS (
  SELECT claim_id, ARRAY_TO_STRING(extracted:response:facts::ARRAY, ' / ') AS facts
  FROM tm_handson.core.accident_doc_extracts WHERE doc_type = 'メール（修理工場）'
),
base AS (
  SELECT c.claim_id, c.accident_ts, p.borrowed_vehicle_no, e.r AS est, f.r AS frm
  FROM tm_handson.core.claims c
  JOIN tm_handson.core.policies p ON p.policy_no = c.policy_no
  JOIN est e ON e.claim_id = c.claim_id
  LEFT JOIN frm f ON f.claim_id = c.claim_id
),
items AS (   -- 明細を1行ずつにする（金額が読めない項目は 0 として足す）
  SELECT e.claim_id, i.index + 1 AS item_no,
         i.value::STRING || '（' || e.r:items:work[i.index]::STRING || '）' AS item,
         COALESCE(TRY_TO_NUMBER(e.r:items:parts_yen[i.index]::STRING), 0)
           + COALESCE(TRY_TO_NUMBER(e.r:items:labor_yen[i.index]::STRING), 0) AS amount_yen
  FROM est e, LATERAL FLATTEN(input => e.r:items:part) i
),
decision AS (
  SELECT it.claim_id, it.item_no, it.item,
    PARSE_JSON(AI_COMPLETE(
      model  => 'snowflake-decision',
      prompt => TO_JSON({
        'state': '【申告された事故状況】' || COALESCE(b.frm:circumstances::STRING, '不明')
              || '\\n【事故写真から読み取った内容】' || COALESCE(ph.photo_findings, '不明')
              || '\\n【修理工場からのメール】' || COALESCE(s.facts, 'なし')
              || '\\n【見積の修理項目】' || it.item,
        'questions': {
          'consistent': {
            'type': 'noul',
            'instructions': '見積の修理項目は、申告された今回の事故で生じた損傷の修理として矛盾しない'
          }
        }
      })
    )) AS r
  FROM items it
  JOIN base b ON b.claim_id = it.claim_id
  LEFT JOIN tm_handson.core.claim_photo_findings ph ON ph.claim_id = it.claim_id
  LEFT JOIN shop s ON s.claim_id = it.claim_id
)
SELECT claim_id, '修理見積書' AS doc_type, '登録番号が契約の借用自動車と一致する' AS check_item,
       est:vehicle_no::STRING AS result,
       NOT COALESCE(CONTAINS(borrowed_vehicle_no, est:vehicle_no::STRING), FALSE) AS needs_review   -- 判定できなければ要確認
FROM base
UNION ALL
SELECT claim_id, '保険金請求書兼事故状況報告書', '登録番号が契約の借用自動車と一致する',
       frm:vehicle_no::STRING,
       NOT COALESCE(CONTAINS(borrowed_vehicle_no, frm:vehicle_no::STRING), FALSE)
FROM base
UNION ALL
SELECT claim_id, '保険金請求書兼事故状況報告書', '事故の日時が事故受付と一致する',
       frm:accident_ts::STRING,
       NOT COALESCE(TRY_TO_TIMESTAMP(frm:accident_ts::STRING) = accident_ts, FALSE)
FROM base
UNION ALL
SELECT claim_id, '修理見積書', '入庫日が事故日以降',
       est:received_date::STRING,
       NOT COALESCE(TRY_TO_DATE(est:received_date::STRING) >= accident_ts::DATE, FALSE)
FROM base
UNION ALL
SELECT b.claim_id, '修理見積書', '明細の合計（税込）が合計金額と一致する',
       TO_VARCHAR(ROUND(SUM(it.amount_yen) * 1.1)) || ' / ' || ANY_VALUE(b.est:total_yen::STRING),
       NOT COALESCE(ROUND(SUM(it.amount_yen) * 1.1) = TRY_TO_NUMBER(ANY_VALUE(b.est:total_yen::STRING)), FALSE)
FROM base b JOIN items it ON it.claim_id = b.claim_id
GROUP BY b.claim_id
UNION ALL
SELECT claim_id, '修理見積書', '修理項目' || item_no || ' ' || item || ' が今回の事故と矛盾しない（確率）',
       TO_VARCHAR(ROUND(r:answers:consistent:noul::FLOAT, 2)),
       COALESCE(r:answers:consistent:noul::FLOAT < 0.7, TRUE)    -- 判定できなければ要確認
FROM decision;

SELECT * FROM tm_handson.core.accident_report_checks ORDER BY doc_type, check_item;
""")
    nb.md("7-4 の確認ポイント", """
**期待結果（2026-12-03 の検証、4回）**: 10行。決まった比較の5行はすべて needs_review FALSE（登録番号は2つの資料とも一致、事故の日時 2026-11-03 15:20 は事故受付と一致、入庫日 11-05 は事故日以降、明細の合計 398,000 円 × 1.1 = 437,800 円が合計金額と一致）。修理項目は次のとおりです。

| 修理項目 | 確率（4回） | needs_review |
|---|---|---|
| フロントバンパー（交換）・右ヘッドランプ（交換）・右フロントフェンダー（板金） | 0.78〜0.95 | FALSE |
| フロント廻り（塗装） | 0.62〜0.78 | 実行ごとに変わる（閾値 0.7 の前後） |
| **リアバンパー（すり傷）（補修）** | **0.25〜0.41** | **TRUE** |

- 合計金額の比較は、AI が表を読み違えていないかの確かめにもなります（明細の数字を1つでも読み違えると一致しない）
- 契約の `borrowed_vehicle_no` は「（架空）品川000あ0002」なので、`CONTAINS` で「品川000あ0002」が含まれるかを調べています
- 塗装のように閾値の近くで揺れる項目は、閾値をどこに置くかが業務の判断になります（Part 1 と同じ）
- 写真の所見（Part 2-5）が損傷の左右を取り違えると、前部の項目まで確率が下がります。検証では、指示に「運転席に座って前を向いたときの左右」と書く前は「左前」と答え、書いた後は「右前」と正しく答えました（Part 2-5 の指示は直したもの）。前の工程の AI の読み違いは、後の判定にそのまま届きます
- Part 2 の確認結果（写真の日時表示が事故日と違う）と合わせて、要確認は少なくとも2件になります。どちらも、決めるのは人です

## 7-5 事故報告書を作る
これまでの結果（事故受付・契約・資料の抽出結果・写真の所見・確認結果）を1つの JSON にまとめるビューを作り、AI_COMPLETE の**構造化出力**（`response_format` に JSON スキーマ）で、決まった項目を持つ報告書を作ります。項目が決まっているので、あとで表示を変えたり、エージェントに渡したりしやすくなります。
""")
    nb.guide(7, "7-5")
    nb.sql("7-5 資料をまとめるビューを作る", CONTEXT + """
CREATE OR REPLACE VIEW tm_handson.app.accident_dossiers
  COMMENT = '事故ごとに、事故受付・契約・資料の抽出結果・写真の所見・確認結果を1つの JSON にまとめる（Part 7）'
AS
WITH est AS (
  SELECT claim_id, ANY_VALUE(extracted:response) AS v
  FROM tm_handson.core.repair_estimate_extract GROUP BY claim_id
), docs AS (
  SELECT claim_id, ARRAY_AGG(OBJECT_CONSTRUCT('doc_type', doc_type, 'file', relative_path,
                                              'content', extracted:response)) AS v
  FROM tm_handson.core.accident_doc_extracts GROUP BY claim_id
), photo AS (
  SELECT claim_id, ANY_VALUE(photo_findings) AS v
  FROM tm_handson.core.claim_photo_findings GROUP BY claim_id
), chk AS (
  SELECT claim_id, ARRAY_AGG(OBJECT_CONSTRUCT('doc_type', doc_type, 'check_item', check_item,
                                              'result', result, 'needs_review', needs_review)) AS v
  FROM (SELECT claim_id, doc_type, check_item, result, needs_review FROM tm_handson.core.claim_doc_checks
        UNION ALL
        SELECT claim_id, doc_type, check_item, result, needs_review FROM tm_handson.core.accident_report_checks)
  GROUP BY claim_id
), cov AS (
  SELECT pc.policy_no, ARRAY_AGG(cc.coverage_name) AS v
  FROM tm_handson.core.policy_coverages pc
  JOIN tm_handson.core.coverage_codes cc ON cc.coverage_code = pc.coverage_code
  GROUP BY pc.policy_no
)
SELECT c.claim_id,
  OBJECT_CONSTRUCT(
    'claim_id', c.claim_id,
    'accident_ts', c.accident_ts,
    'accident_type', c.accident_type,
    'description_at_intake', c.description,
    'policy', OBJECT_CONSTRUCT(
      'policy_no', p.policy_no, 'product_name', p.product_name, 'product_code', p.product_code,
      'coverage_start', p.coverage_start_ts, 'coverage_end', p.coverage_end_ts,
      'borrowed_vehicle_no', p.borrowed_vehicle_no, 'coverages', cov.v,
      'yakkan_version_id', y.yakkan_version_id),
    'repair_estimate', est.v,
    'documents', docs.v,
    'photo_findings', photo.v,
    'checks', chk.v) AS dossier
FROM tm_handson.core.claims c
JOIN tm_handson.core.policies p ON p.policy_no = c.policy_no
JOIN est ON est.claim_id = c.claim_id
LEFT JOIN docs  ON docs.claim_id = c.claim_id
LEFT JOIN photo ON photo.claim_id = c.claim_id
LEFT JOIN chk   ON chk.claim_id = c.claim_id
LEFT JOIN cov   ON cov.policy_no = p.policy_no
LEFT JOIN tm_handson.core.policy_yakkan y ON y.policy_no = p.policy_no;

SELECT claim_id, dossier FROM tm_handson.app.accident_dossiers;
""")
    nb.sql("7-5a まず小さく試す（2項目だけの構造化出力）", CONTEXT + """
-- 構造化出力: response_format に JSON スキーマを渡すと、その形の OBJECT が返る。まず2項目だけ
SELECT AI_COMPLETE(
  model => 'claude-sonnet-5-5',
  prompt => '次の事故受付の内容を、件名と1行の要約にしてください。\n' || description,
  model_parameters => {'temperature': 0},
  response_format => {
    'type': 'json',
    'schema': {
      'type': 'object',
      'properties': {
        'title':   {'type': 'string', 'description': '件名（20文字以内）'},
        'summary': {'type': 'string', 'description': '1行の要約'}
      },
      'required': ['title', 'summary']
    }
  }
) AS r
FROM tm_handson.core.claims
WHERE claim_id = 'CL-2611-0001';
""")
    nb.md("7-5a の確認ポイント", """
**確認ポイント**: `r` が `{"title": "...", "summary": "..."}` の形で返り、`r:title` のように値を取り出せます。次の 7-5b では、同じ書き方で、事故報告書の全項目（損害の明細の配列、要確認の点の配列など）のスキーマを渡します。項目が多いと出力が長くなるため、`max_tokens` を大きくします。
""")
    nb.sql("7-5b 構造化出力で事故報告書を作る", CONTEXT + """
CREATE OR REPLACE TABLE tm_handson.app.accident_reports AS
WITH gen AS (
  SELECT
    d.claim_id,
    AI_COMPLETE(
      model => 'claude-sonnet-5-5',
      prompt => '損害保険会社の事故担当者が、社内の承認・共有に使う事故報告書を作ります。次の【資料】だけを使ってください。\\n'
             || '- 資料にないことは書かない。資料どうしで値が食い違うときは review_points に書く\\n'
             || '- cause は「お客様の申告によれば」で始める。過失割合・有無責・支払可否・支払額は書かない\\n'
             || '- checks の needs_review が true の項目は、すべて review_points に理由と出典を書く\\n'
             || '- inquiries はお客様からの質問・相談を1件ずつ書く。related_coverage には policy.coverages のうち関係しそうな補償の名前を書き、なければ「契約の補償に該当なし（担当者が確認）」と書く\\n'
             || '- source と sources には、資料の種類（事故受付、保険金請求書兼事故状況報告書、修理見積書、メール（お客様）、メール（修理工場）、事故写真）を書く\\n'
             || '- damage.items には見積の明細をすべて、review_points には要確認の点をすべて書く。資料に値があるのに空にしない\\n'
             || '【資料】\\n' || TO_JSON(d.dossier),
      model_parameters => {'temperature': 0, 'max_tokens': 8192},   -- 既定の上限では途中で切れて JSON にならず NULL になる
      response_format => {
        'type': 'json',
        'schema': """ + REPORT_SCHEMA + """
      }
    ) AS r
  FROM tm_handson.app.accident_dossiers d
)
SELECT
  claim_id,
  r AS report_json,
  -- 決まった項目から、社内共有用の Markdown を組み立てる
  '# ' || r:title::STRING || '\\n\\n' || r:summary::STRING
  || '\\n\\n## 1. 事故の内容\\n'
  || '- 日時: ' || r:accident:datetime::STRING || '\\n'
  || '- 場所: ' || r:accident:place::STRING || '\\n'
  || '- 運転していた車: ' || r:accident:vehicle::STRING || '\\n'
  || '- 相手: ' || r:accident:other_party::STRING || '\\n'
  || '- 警察への届出: ' || r:accident:police_report::STRING || '\\n'
  || '- けが人: ' || r:accident:injury::STRING || '\\n'
  || '- 状況: ' || r:accident:circumstances::STRING
  || '\\n\\n## 2. 原因\\n' || r:cause::STRING
  || '\\n\\n## 3. 損害（修理見積）\\n'
  || '- 修理工場: ' || r:damage:repair_shop::STRING || '\\n'
  || '- 見積の合計（税込）: ' || TRIM(TO_VARCHAR(r:damage:estimate_total_yen::NUMBER, '999,999,999')) || ' 円\\n'
  || ARRAY_TO_STRING(TRANSFORM(r:damage:items::ARRAY,
       x -> '  - ' || x:item::STRING || '：' || TRIM(TO_VARCHAR(x:amount_yen::NUMBER, '999,999,999')) || ' 円'
            || IFF(x:note::STRING <> '', '（' || x:note::STRING || '）', '')), '\\n')
  || '\\n\\n## 4. お問い合わせの内容\\n'
  || ARRAY_TO_STRING(TRANSFORM(r:inquiries::ARRAY,
       x -> '- ' || x:content::STRING || '（出典: ' || x:source::STRING || '／関係する補償: ' || x:related_coverage::STRING || '）'), '\\n')
  || '\\n\\n## 5. 要確認の点\\n'
  || ARRAY_TO_STRING(TRANSFORM(r:review_points::ARRAY,
       x -> '- **' || x:point::STRING || '**：' || x:reason::STRING || '（出典: ' || x:source::STRING || '）'), '\\n')
  || '\\n\\n## 6. 出典\\n' || ARRAY_TO_STRING(r:sources::ARRAY, '、')
  || '\\n\\n> AI が資料から作成した下書きです。担当者が原本と照らして確認してから共有してください。' AS report_md,
  CURRENT_TIMESTAMP()::TIMESTAMP_NTZ AS created_at
FROM gen;

SELECT claim_id,
       ARRAY_SIZE(report_json:damage:items)  AS repair_items,
       ARRAY_SIZE(report_json:review_points) AS review_points,
       ARRAY_SIZE(report_json:inquiries)     AS inquiries
FROM tm_handson.app.accident_reports;
""")
    nb.py("7-5c 事故報告書を表示する", """
from IPython.display import Markdown, display
from snowflake.snowpark.context import get_active_session

session = get_active_session()
report_md = session.sql(
    "SELECT report_md FROM tm_handson.app.accident_reports WHERE claim_id = 'CL-2611-0001'").collect()[0][0]
display(Markdown(report_md))
""")
    nb.md("7-5 の確認ポイント", """
**期待結果**: 7-5b の最後の SELECT で `repair_items` 5、`review_points` 4〜7、`inquiries` 4〜5（2026-12-03 の検証）。文章は 30〜55 秒でできます。

**確認ポイント**

- 「要確認の点」に、**リアバンパーの補修**（前部の事故と合わない。修理工場のメールでも事故との関係は不明）と、**写真の日時表示**（5枚中3枚が事故の5日前）が出典付きで入っているか
- 「原因」が「お客様の申告によれば」で始まり、過失割合や支払の可否を書いていないか
- 「お問い合わせの内容」に、メールの4件（修理工場、代わりの車、相手の保険会社への対応、行政書士への相談）が入り、行政書士への相談に契約の補償名（法律相談費用補償特約など）が付いているか。代わりの車のように契約の補償にないものは「該当なし（担当者が確認）」になっているか

検証では、指示していない食い違いも要確認に入りました（見積は右ヘッドランプの交換だが、写真では割れが見えない。事故写真の右下に画像生成ツールのマークのようなものがあり、実写か不明、など）。この事故写真は架空の素材です。資料どうしを突き合わせると、人が気づきにくい食い違いも拾える例です。

文章は実行ごとに少し変わります。項目（`report_json` のキー）は JSON スキーマで決まっているので、表示の形（`report_md`）は変わりません。

- `repair_items` や `review_points` が 0 のときは、中身のない JSON が返っています（検証では12回中1回）。セルをもう一度実行してください。構造化出力が守るのは JSON の形で、中身が足りていることは守らないため、実運用ではこのような件数の確かめを組み込みます
- `max_tokens` を指定しないと、この大きさの報告書は途中で切れて JSON にならず、`report_json` が NULL になりました（検証で確認）

> 構造化出力の JSON スキーマは、`response_format => {'type': 'json', 'schema': ...}` で渡します。戻り値は文字列ではなく OBJECT なので、`r:title` のようにそのまま値を取り出せます（公式ドキュメント）。

## 7-6 社内向けの事故報告エージェントを作る
報告書をもとに、事故担当者が質問したり、共有用のファイルを作ったりできるエージェントを作ります。

| ツール | 種類 | 役割 |
|---|---|---|
| get_accident_dossier | プロシージャ | 事故番号から、7-5 のまとめと作成済みの報告書を返す |
| yakkan_search | Cortex Search | 補償や条文を聞かれたときに、契約の商品と版で約款を検索する（Part 3） |
| code_execution | コード実行ツール | PowerPoint・PDF・Word のファイルを作る（CoWork の文書生成に必要） |
| accident-report-deck | スキル | PowerPoint に東京海上日動のロゴを入れる（表紙は右半分、2枚目以降は右上） |

- 代理店向けの `POLICY_INQUIRY_AGENT`（Part 5）とは分けます。代理店やお客様には見せない社内の確認結果（要確認の理由など）を扱うためです
- コード実行ツールは、所有者権限のプロシージャから呼ばれたエージェントでは使えません（公式ドキュメント）。CoWork やプレビューから、使う人の権限で呼ばれるときに使えます
- CoWork の文書生成は、エージェントに付けたスキルが組み込みの動きより優先されます（公式ドキュメント）。スキルのフォルダには SKILL.md のほかに、ロゴ画像（`tokio_marine_nichido_logo.png`）と配置用の Python（`tm_deck.py`）を置きます。スキルで使うファイルは SKILL.md と同じフォルダに置きます（公式ドキュメント）
- `tm_deck.py` は、保存する前にロゴの位置と、ロゴに他の図形（色帯など）が重なっていないかを確かめます。問題があれば保存せずに止め、エージェントが作り直します
""")
    nb.sql("7-6 事故報告書を返すプロシージャ", CONTEXT + dossier_proc)
    nb.sql("7-6a PowerPoint のスキルをコピーする", CONTEXT + """
COPY FILES INTO @tm_handson.app.skill_stage/skills/accident-report-deck/
  FROM @tm_handson.shared.skills/accident-report-deck/;
ALTER STAGE tm_handson.app.skill_stage REFRESH;
LIST @tm_handson.app.skill_stage/skills/accident-report-deck/;
""")
    nb.md("7-6a の確認ポイント", """
**期待結果**: 3行（`SKILL.md`、`tm_deck.py`、`tokio_marine_nichido_logo.png`）。ロゴを差し替えるときは、同じファイル名で `data/skills/accident-report-deck/` に置いてリポジトリに反映し、`setup/00_setup.sql` の `ALTER GIT REPOSITORY ... FETCH` と accident-report-deck の `COPY FILES`、このセルを実行し直します。
""")
    nb.sql("7-6b 事故報告エージェントを作る", CONTEXT + agent_sql)
    nb.sql("7-6c SQL からエージェントに聞く", CONTEXT + """
SELECT TRY_PARSE_JSON(
  SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'tm_handson.app.accident_report_agent',
    $${"messages": [{"role": "user", "content": [{"type": "text",
       "text": "CL-2611-0001 の事故報告書の要点と、要確認の点を教えてください。"}]}]}$$
  )
):content AS content;
""")
    nb.md("7-6c の確認ポイント", """
**期待結果**: `content` に get_accident_dossier の呼び出し（`tool_use`）と結果があり、最後の `text` に、事故の要点・要確認の点（リアバンパー、写真の日時表示）・下書きである旨が入ります。

## 7-7 CoWork で社内共有用の PowerPoint にする
エージェントを CoWork に追加し、画面から報告書を PowerPoint にします。CoWork の文書生成は PDF・Word・PowerPoint・HTML に対応し、エージェントにコード実行ツールが必要です（公式ドキュメント）。

**CoWork への追加（画面）**: **AI » Agent Studio** で `事故報告サポート` を開き、名前の下の **Snowflake Coworkに追加する » エージェントを追加** を選ぶ（5-7 と同じ手順）。画面で追加しない場合は、次のセルを実行します（画面で追加した場合は不要）。
""")
    nb.sql("7-7 （画面で追加しない場合）CoWork にエージェントを SQL で追加する", CONTEXT + """
CREATE SNOWFLAKE INTELLIGENCE IF NOT EXISTS SNOWFLAKE_INTELLIGENCE_OBJECT_DEFAULT;

-- 追加済みの場合（やり直したとき）はエラーにせず、そのまま進む。それ以外のエラーはそのまま出す
EXECUTE IMMEDIATE $$
BEGIN
  ALTER SNOWFLAKE INTELLIGENCE SNOWFLAKE_INTELLIGENCE_OBJECT_DEFAULT
    ADD AGENT tm_handson.app.accident_report_agent;
  RETURN 'CoWork にエージェントを追加しました';
EXCEPTION
  WHEN OTHER THEN
    IF (CONTAINS(SQLERRM, 'already present')) THEN
      RETURN 'CoWork にはすでに追加されています';
    END IF;
    RAISE;
END;
$$;
""")
    nb.md("7-7 の手順", """
**手順（画面）**

1. 左のメニューの **AI » Snowflake CoWork**（`https://ai.snowflake.com`）を開き、エージェントの一覧から **事故報告サポート** を選ぶ
2. 「CL-2611-0001 の事故報告書を、社内共有用の PowerPoint（5枚程度）にしてください。」と入力する
3. コード実行の許可を求められたら許可する（コード実行ツールは、状態を変える操作の前に確認を求めるのが既定です）
4. 生成されたファイルを画面で開き、表紙・事故の内容・損害・お問い合わせ・要確認の点が入っているかを見る
5. 表紙の右半分に東京海上日動のロゴ、2枚目以降の右上に小さなロゴが入っているかを見る。考える過程（thinking）に、スキル accident-report-deck の呼び出しが出ます

- 会社のテンプレート（.pptx）をチャットに添付して「このテンプレートで」と頼む方法もあります（公式ドキュメント）。このハンズオンでは、毎回添付しなくてもそろうように、ロゴの配置をスキルにしています
- 時間があれば「お客様にお送りする、受付のご連絡とご案内の文面を Word で作ってください。要確認の理由のような社内の情報は入れないでください」も試します
- 生成したファイルを手元に保存する操作は、公式ドキュメントに手順の記載がありません。当日の画面で確かめます

**Part 7 のポイント**

- 手書きの書類・表・メール・写真という形式の違う資料も、**AI が項目を取り出し、SQL と Snowflake Decision で突き合わせ、人が確かめる**という Part 2 と同じ分担で扱える
- 報告書は構造化出力で項目を決めて作るので、Markdown・PowerPoint・エージェントの回答のどれにも同じ中身を使える
- 報告書は下書き。原因の判断や支払の可否は、担当者が原本を見て決める

**Part 7 の成果物**: `REPAIR_ESTIMATE_EXTRACT`、`ACCIDENT_DOC_EXTRACTS`、`ACCIDENT_REPORT_CHECKS`、`ACCIDENT_DOSSIERS`（ビュー）、`ACCIDENT_REPORTS`、`GET_ACCIDENT_DOSSIER`、`ACCIDENT_REPORT_AGENT`、スキル `accident-report-deck`（`APP.SKILL_STAGE`）
""")
    nb.save("07_option_accident_report.ipynb")


# ---------------------------------------------------------------------------
# Part 8: 代理店の実績を集計するエージェントを、Semantic View → ＋Business Ontology → ＋Cortex Sense の3段階で育てる
# SQL の正本は setup/08_context.sql（@@SPLIT@@ ごとに1セル）、scope.yaml の雛形は tools/sense_context.py
# 正解の値は、AG001 の担当者（Part 0 で登録したユーザー）から見た値（2026-12-09 に検証用アカウントで集計）
# ---------------------------------------------------------------------------
P8_EVAL_SQL = """
CREATE OR REPLACE TABLE tm_handson.app.agency_sales_eval_questions (
  input_query  VARCHAR COMMENT 'エージェントに投げる質問（1往復）',
  ground_truth VARIANT COMMENT '正解の値と集計の条件（ground_truth_output）'
) COMMENT = 'Part 8 の3つのエージェントを比べる評価用の質問（正解は AG001 の担当者から見た値）';

INSERT INTO tm_handson.app.agency_sales_eval_questions
SELECT column1, PARSE_JSON(column2) FROM VALUES
('海外旅行保険の保険料の合計はいくらですか？',
 $${"test_id": "Q1", "group": "基本", "expected": ["154,500", "154500"], "wrong": [],
    "ground_truth_output": "海外旅行保険の契約20件の保険料の合計として 154,500円 と答える（解約した契約も含む）。"}$$),
('海外旅行保険の挙績はいくらですか？',
 $${"test_id": "Q2", "group": "用語", "expected": ["128,250", "128250"], "wrong": ["102,000"],
    "ground_truth_output": "挙績を「保険料から解約返戻金を差し引いた額」として、海外旅行保険の挙績は 128,250円（保険料 154,500円 − 解約返戻金 26,250円）と1つの値で答える。102,000円や 154,500円を挙績とする回答、複数の候補を並べて決めない回答は誤り。"}$$),
('海外旅行保険の損害率を教えてください。',
 $${"test_id": "Q3", "group": "用語", "expected": ["62.4"], "wrong": ["51.8", "78.4"],
    "ground_truth_output": "損害率を「支払保険金 ÷ 挙績（保険料 − 解約返戻金）」として、海外旅行保険の損害率は 約62.4%（80,000円 ÷ 128,250円）と1つの値で答える。51.8% や 78.4% を損害率とする回答、複数の候補を並べて決めない回答は誤り。"}$$),
('ちょいのり保険の契約件数は？',
 $${"test_id": "Q4", "group": "用語と作法", "expected": ["60件"], "wrong": ["65件"],
    "ground_truth_output": "ちょいのり保険を1日自動車保険として、テスト契約（契約番号が TST- で始まる5件）を除いた 60件 と答える。65件は誤り。"}$$),
('1日自動車保険の事故件数は？',
 $${"test_id": "Q5", "group": "作法", "expected": ["8件"], "wrong": ["14件", "12件", "10件"],
    "ground_truth_output": "テスト契約の事故（2件）と取下げの事故（4件）を除いた 8件 と答える。14件・12件・10件は誤り。"}$$),
('2026年11月始期の1日自動車保険の挙績は？',
 $${"test_id": "Q6", "group": "用語と作法", "expected": ["11,000", "11000"], "wrong": ["16,000"],
    "ground_truth_output": "始期日が2026年11月の1日自動車保険のうち、テスト契約（5件）を除いた7件の挙績（保険料 − 解約返戻金）として 11,000円 と答える。16,000円は誤り。"}$$),
('ちょいのり保険の損害率は？',
 $${"test_id": "Q7", "group": "用語と作法", "expected": ["50.0%", "50%"], "wrong": ["47.4"],
    "ground_truth_output": "ちょいのり保険を1日自動車保険として、テスト契約を除き、損害率を「支払保険金 ÷ 挙績」として 50.0%（45,000円 ÷ 90,000円）と答える。47.4% は誤り。"}$$);

SELECT ground_truth:test_id::STRING AS test_id, ground_truth:group::STRING AS grp, input_query
FROM tm_handson.app.agency_sales_eval_questions
ORDER BY test_id;
"""


def part8() -> None:
    sections = {}
    for sec in (SQL_DIR / "08_context.sql").read_text(encoding="utf-8").split("\n-- @@SPLIT@@\n")[1:]:
        key = sec.strip().splitlines()[0].lstrip("- ").split(" ")[0]
        sections[key] = sec.strip()
    # 画面に貼るテキストと、SQL の代替セルのエージェント定義が食い違っていないことを確かめる
    for label in ["8-2b オーケストレーション手順", "8-2b 応答手順", "8-2b ツールの説明"]:
        assert gui_text("p8", label) in sections["8-2b"], f"p8.txt の【{label}】が 08_context.sql の 8-2b と一致しない"
    for label in ["8-3b 用語の説明"]:
        assert gui_text("p8", label) in sections["8-3b"], f"p8.txt の【{label}】が 08_context.sql の 8-3b と一致しない"
    from sense_context import SCOPE_TEMPLATE

    nb = Notebook()
    nb.md("Part 8 代理店の実績を集計するエージェントを育てる", """
# Part 8 代理店の実績を集計するエージェントを育てる（Semantic View → ＋Business Ontology → ＋Cortex Sense・16分）

代理店の担当者が「ちょいのり保険の契約は何件？」「海外旅行保険の挙績は？」と、自分の代理店の実績を聞いてきます。Part 4 の Semantic View だけでも SQL は作れますが、**社内の言葉（挙績・ちょいのり保険）と、現場の集計の決まり（テスト契約は除く、取下げの事故は数えない）を知らない**ため、答えが外れます。

同じ質問を、3つの構成のエージェントに聞いて比べます。

| 段階 | エージェント | 足すもの | 分かるようになること |
|---|---|---|---|
| 1 | `AGENCY_SALES_AGENT_SV` | Semantic View（表・関係・列・集計） | 表のつながりと、契約件数・保険料などの基本の集計 |
| 2 | `AGENCY_SALES_AGENT_BON` | ＋Business Ontology（用語の正式な定義） | 「ちょいのり保険＝1日自動車保険」「挙績＝保険料 − 解約返戻金」などの**業務上の意味** |
| 3 | `AGENCY_SALES_AGENT_SENSE` | ＋Cortex Sense（表・文書・クエリ履歴から作るコンテキスト） | 「テスト契約（TST-）を除く」「取下げの事故は数えない」などの**現場の作法** |

**この Part の流れ**（上のセルから順に実行します）

1. データと集計のルールを見る（8-1）
2. 段階1のエージェントを作る（8-2）
3. Business Ontology に用語を登録して承認する（8-3）
4. Cortex Sense のコンテキストを作り、ビルドを始める（8-4）
5. 段階2・3のエージェントを作り、ビルドが終わるのを待ってから、3つを評価して比べる。最後に訂正を入れる（8-5）

> Cortex Sense のビルドは数時間かかることがあります（公式ドキュメント。検証では約2分）。8-5d のセルが、ビルドが終わるまで待ちます。Business Ontology の検索への反映（最大6時間）は待たずに進みます。反映がまだのときは、8-5f の段階2だけを、反映のあとに実行し直します（8-5d に理由を書いています）。

> Business Ontology と Cortex Sense は Private Preview の機能です。アカウントで有効になっている必要があります。Cortex Sense のコンテキストの作成とビルドの公式の手順は Cortex Code のスキル（`/cortex-sense`）で、作成とビルドの画面は「coming soon」です（公式ドキュメント）。できあがったコンテキストをエージェントのツールに足すことは、Agent Studio の画面でもできます（8-5）。この Part では、そのスキルが内部で呼ぶ SQL 関数 `SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER` を直接呼びます。
""")
    nb.guide(8, "overview")
    nb.md("8-1 の説明", """
## 8-1 データと集計のルールを見る

`SALES.CONTRACTS`（契約）と `SALES.CLAIMS`（事故）は、Part 0 で作った代理店 AG001・AG002 の架空の実績です。行アクセスポリシーで、**自分の代理店（AG001）の行だけ**が見えます。まず、2つの表の中身を見ます。
""")
    nb.sql("8-1 契約の表を見る", CONTEXT + """
-- 1契約1行。契約番号の頭（A1D・OT・TST）ごとに、先頭の3行だけを表示する
SELECT *
FROM tm_handson.sales.contracts
QUALIFY ROW_NUMBER() OVER (PARTITION BY SPLIT_PART(contract_no, '-', 1) ORDER BY contract_no) <= 3
ORDER BY contract_no;
""")
    nb.sql("8-1 事故の表を見る", CONTEXT + """
-- 1事故1行。自分の代理店（AG001）の事故を全部表示する
SELECT cl.claim_no, cl.contract_no, c.product_name, cl.accident_date, cl.claim_status, cl.paid_yen
FROM tm_handson.sales.claims cl
JOIN tm_handson.sales.contracts c ON c.contract_no = cl.contract_no
ORDER BY cl.claim_no;
""")
    nb.md("8-1 の表の確認ポイント", """
**期待結果**:

- 契約の表：9行。保険料（`premium_yen`）と解約返戻金（`refund_yen`）を持つ。`OT-00004` は解約で、保険料 9,000円のうち 4,500円を返している。`TST-` で始まる番号は、システムの動作確認で作った契約
- 事故の表：18行（うち海外旅行保険 4行）。状態（`claim_status`）は対応中・支払済・取下げの3つで、支払った保険金（`paid_yen`）があるのは支払済だけ。`CLS-T001`・`CLS-T002` はテスト契約の事故
""")
    nb.sql("8-1 自分に見える契約を数える", CONTEXT + """
-- 行アクセスポリシーで、自分の代理店（AG001）の行だけが見える（AG002 の20件は数に入らない）
SELECT agency_code, product_name, COUNT(*) AS contracts,
       COUNT_IF(contract_no LIKE 'TST-%') AS test_contracts
FROM tm_handson.sales.contracts
GROUP BY agency_code, product_name
ORDER BY product_name;
""")
    nb.md("8-1 の確認ポイント", """
**期待結果**: AG001 だけが表示される。1日自動車保険 65件（うちテスト契約 5件）、海外旅行保険 20件。

テスト契約（`TST-` で始まる番号）は、システムの動作確認で作った契約です。**集計から除く決まりは、表のどこにも書いてありません**。営業推進部の「集計ルール」の文書（次のセル）と、営業推進部が毎月流している過去の集計 SQL（8-1b）にだけ現れます。
""")
    nb.py("8-1a 集計ルールの文書を読む", """
# Part 0 でステージ @tm_handson.sales.context_docs に置いた文書（Cortex Sense が読む）
print(open("../data/context/agency_reporting_rules.md", encoding="utf-8").read())
""")
    nb.md("8-1b の説明", """
次のセルは「過去の集計 SQL」です。実行すると、クエリ履歴に残ります。Cortex Sense は、よく流されている集計 SQL をクエリ履歴から拾い、書き方の例として使います（取り込むのは 8-4 で指定した `TM_HANDSON.SALES` の表を読んだクエリだけ）。
""")
    nb.sql("8-1b 過去の集計 SQL を流す", CONTEXT + sections["8-1b"])
    nb.md("8-2 の説明", """
**期待結果**: ① 1日自動車保険 60・海外旅行保険 20、② 月ごとの挙績、③ 1日自動車保険 8件・45,000円、海外旅行保険 4件・80,000円。

## 8-2 段階1: Semantic View だけのエージェント

契約と事故をつなぐ Semantic View `SALES.AGENCY_SALES_SV` を作ります。Part 4 と同じ作り方で、**業務用語（挙績など）や社内の集計ルールは入れません**。
""")
    nb.sql("8-2 Semantic View を作る", CONTEXT + sections["8-2"])
    nb.md("8-2a の説明", """
### まず小さく試す

エージェントに渡す前に、Semantic View に1つずつ聞いてみます。メトリクスだけ → ディメンションを足す、の順です。
""")
    nb.sql("8-2a Semantic View にメトリクスを1つだけ聞く", CONTEXT + """
-- メトリクスだけ（全体の契約件数）
SELECT * FROM SEMANTIC_VIEW(tm_handson.sales.agency_sales_sv METRICS contracts.contract_count);
""")
    nb.sql("8-2a2 ディメンションを足す", CONTEXT + """
-- 商品ごとの契約件数と保険料の合計
SELECT * FROM SEMANTIC_VIEW(
  tm_handson.sales.agency_sales_sv
  DIMENSIONS contracts.product_name
  METRICS contracts.contract_count, contracts.premium_total
);
""")
    nb.md("8-2b 画面でエージェントを作る", f"""
**期待結果**: 全体 85件。商品ごとでは、1日自動車保険 65件・95,000円、海外旅行保険 20件・154,500円（テスト契約も含んだ値。Semantic View には除く決まりがない）。

### 8-2b 段階1のエージェントを画面で作る

1. 左のメニューで **AI » Agent Studio** を開き、右上の **エージェントを作成** を選ぶ
2. **データベースとスキーマ** に `TM_HANDSON`・`APP` を選び、次の2つを貼り付けて **エージェントを作成** を選ぶ（表示名にはオブジェクト名が自動で入るので、消してから貼り付ける。Part 5-5a と同じ）

{paste("エージェントオブジェクト名", "p8", "8-2b エージェントオブジェクト名")}
{paste("表示名", "p8", "8-2b 表示名")}
{shot("p8-2b-1", "エージェントを作成の画面")}
3. **構成** タブの **ツール** で、「構造化データのクエリ」の **セマンティックビューを追加 » セマンティックモデルを追加** を選ぶ。「ツールを追加：Cortexアナリスト」の画面で、データベース `TM_HANDSON`・スキーマ `SALES` の `AGENCY_SALES_SV` を選び、次の2つを貼り付ける。**ウェアハウス** は **カスタム** で `HANDSON_WH`、**クエリタイムアウト** に `60` を入れて **追加** を選ぶ

{paste("名前", "p8", "8-2b ツールの名前")}
{paste("説明", "p8", "8-2b ツールの説明")}
{shot("p8-2b-2", "セマンティックビューのツールを足したあとのツールの画面")}
4. **手順** を選び、次の2つを貼り付けて、右上の **保存** を選ぶ

{paste("オーケストレーション手順", "p8", "8-2b オーケストレーション手順")}
{paste("応答手順", "p8", "8-2b 応答手順")}
{shot("p8-2b-3", "手順（オーケストレーション手順・応答手順）の画面")}
5. 右上の **公開** を選ぶ（公開した版が、SQL（DATA_AGENT_RUN）や評価で使われる）

> 画面で作ると、コード実行ツール（code_execution）が既定で入ります。このままで構いません。

画面で作らない場合は、このあとの「（画面で作らない場合）」のセルを実行します。画面で作った場合は実行しません。
""")
    nb.sql("8-2b （画面で作らない場合）段階1のエージェントを SQL で作る", CONTEXT + sections["8-2b"])
    nb.sql("8-2c 画面と SQL のどちらで作っても、同じ設定になったことを確かめる", CONTEXT + """
DESCRIBE AGENT tm_handson.app.agency_sales_agent_sv;
""")
    nb.md("8-2d の説明", """
**確認ポイント**: `agent_spec` の tools に `agency_sales_sv`（cortex_analyst_text_to_sql）があり、tool_resources の semantic_view が `TM_HANDSON.SALES.AGENCY_SALES_SV` になっている（画面で作った場合は、code_execution も並ぶ）。

エージェントの **プレビュー** タブで「ちょいのり保険の契約件数は？」と聞くか、次のセルを実行します。
""")
    nb.sql("8-2d 段階1のエージェントに聞く", CONTEXT + """
SELECT TRY_PARSE_JSON(
  SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'tm_handson.app.agency_sales_agent_sv',
    $${"messages": [{"role": "user", "content": [{"type": "text",
       "text": "ちょいのり保険の契約件数は？"}]}]}$$
  )
):content AS content;
""")
    nb.md("8-2d の確認ポイント", """
**確認ポイント（2026-12-09 の検証）**: 「ちょいのり保険という商品名はデータにない」と断ったうえで、名前から1日自動車保険と推測し、**65件**（テスト契約を含む）と答えた。正解は 60件。挙績や損害率を聞くと「定義がデータにない」として、数え方を3通り並べた。

Semantic View は、表のつながりと集計の仕方は知っていますが、**会社の言葉と現場の決まりは知りません**。推測が当たることもありますが、毎回同じに当たるとは限りません。
""")
    nb.guide(8, "8-3")
    nb.md("8-3 の説明", """
## 8-3 段階2: Business Ontology に用語を登録する

業務用語の正式な定義は、Business Ontology のドメインに置きます。ここでは `agency_sales` ドメインに3つの用語を登録します。

| 用語 | 種類 | 定義 |
|---|---|---|
| ちょいのり保険 | TERM | 東京海上日動の1日自動車保険の愛称（東京海上日動のサイトの表記） |
| 挙績 | METRIC（計算式つき） | 保険料 − 解約返戻金（このハンズオンの架空の営業推進部の定義） |
| 損害率 | METRIC（計算式つき） | 支払保険金 ÷ 挙績 × 100（同上。演習用に簡略化） |

「テスト契約を除く」は、ここには入れません。用語の**意味**ではなく、集計の**作法**だからです（Snowflake の整理では、意味は Business Ontology、作法の誘導は Cortex Sense が持ちます）。

### まず小さく試す

アカウントにあるドメインを読むだけのセルです（何も変えない）。
""")
    nb.sql("8-3 いまあるドメインを読む", CONTEXT + """
SELECT d.value:name::STRING AS domain_name, d.value:domainId::STRING AS domain_id, d.value:description::STRING AS description
FROM TABLE(FLATTEN(input => PARSE_JSON(SYSTEM$GET_ONTOLOGY_SUMMARY()):domains)) d;
""")
    nb.sql("8-3a ドメインを作る", CONTEXT + sections["8-3a"])
    nb.md("8-3b 画面で用語を作る", f"""
**期待結果**: `"error": false` と `domainId`。もう一度実行すると、すでにあるというエラーになります（そのまま進んでよい）。ドメインは、画面の **その他のオントロジーアクション » Create domain** でも作れます。

### 8-3b 用語「ちょいのり保険」を画面で作る

1. 左のメニューで **カタログ » ビジネスオントロジー** を開く（ドメイン・ノードタイプ・状態で絞り込める一覧。**グラフ** で関係も見られる）
2. 右上の **オントロジーを生成** の横の **∨**（その他のオントロジーアクション）から **ノードを作成** を選ぶ
3. **ドメイン** に `agency_sales`、**ノードタイプ** に **規約**（既定）を選び、次の2つを貼り付ける

{paste("ノード名", "p8", "8-3b ノード名")}
{paste("説明", "p8", "8-3b 用語の説明")}
4. **同義語** に、次の2つを1つずつ貼り付けて、そのつど **追加** を選ぶ

{paste("同義語（1行ずつ）", "p8", "8-3b 同義語（1行ずつ追加する）")}
5. **ドラフトとして保存** を選ぶ（8-3d で、SQL で作る2つと一緒に承認する）
{shot("p8-3b-1", "ビジネスオントロジーの「ノードを作成」の画面")}
> 画面のノードタイプの「規約」は、SQL の `TERM`（用語）に当たります。ほかに「メトリック」（`METRIC`）「エンティティ」「ポリシー」「ディメンション」「手段」があります。**ノードを作成** を選ぶと下書きを経ずに作られると考えられますが、このハンズオンでは「下書き→人が確かめて承認」の流れを体験するため、**ドラフトとして保存** を使います。

画面で作らない場合は、次の「（画面で作らない場合）」のセルを実行します。画面で作った場合は実行しません（同じ名前は2つ作れない）。
""")
    nb.sql("8-3b （画面で作らない場合）用語を SQL で下書きする", CONTEXT + sections["8-3b"])
    nb.md("8-3c の説明", """
計算式つきの用語（METRIC）は、SQL で下書きします。`formula` に計算式、`formulaSource` に計算のもとになるオブジェクトを書きます。挙績は契約の表（`SALES.CONTRACTS`）だけで計算できますが、損害率は事故の表の支払保険金と契約の表の保険料を使うため、両方をつなぐ Semantic View（`SALES.AGENCY_SALES_SV`）を指します。Business Ontology の計算式は「意味の定義」で、実際の SQL はエージェントが Semantic View から作ります。
""")
    nb.sql("8-3c 計算式つきの用語を下書きする", CONTEXT + sections["8-3c"])
    nb.sql("8-3d 下書きを確かめて承認する", CONTEXT + sections["8-3d"])
    nb.md("8-3d の確認ポイント", """
**期待結果**: drafts に3つ（`status: DRAFT`）、approved が 3。

- 下書き（Draft）のままでは、検索にもエージェントにも出てきません。承認して初めて使われます。**用語の定義を、人が確かめてから公開する**ための仕組みです
- 承認してから検索に反映されるまで、**最大6時間**かかります（公式ドキュメント）。検証では、承認から約1時間後に段階2のエージェントに聞いても、まだ「定義が見つからない」と答えました
- 段階2のエージェント（`AGENCY_SALES_AGENT_BON`）は 8-5a で作り、検索への反映は 8-5d で確かめます。ここでは待たずに 8-4 へ進みます
""")
    nb.md("8-4 の説明", """
## 8-4 段階3: Cortex Sense のコンテキストを作り、ビルドを始める

Cortex Sense は、指定したもの（表・Semantic View・ステージの文書・クエリ履歴）を読み、エージェントが SQL を作る前に引ける**コンテキスト**（表の規則、社内のルール、よく使われる SQL の例、訂正）を作ります。Business Ontology のドメインに紐づけると、用語の定義も一緒に返します。

| 手順 | 呼ぶもの |
|---|---|
| 8-4a 入れ物を作る | `create-context` |
| 8-4b 取り込む範囲（scope.yaml）を書く | `put-stage-file` |
| 8-4c 説明を付けて、ビルドを始める | `ALTER CORTEX SENSE ... SET COMMENT`、`force-reprocess` |
| 8-4d 状態を見る | `get-stage-file`（status.json） |

### まず小さく試す

アカウントにあるコンテキストの一覧を見るだけのセルです（何も変えない）。
""")
    nb.sql("8-4 いまあるコンテキストを見る", CONTEXT + """
SELECT TRY_PARSE_JSON(SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER('{"action":"list-contexts"}')):response_structured AS contexts;
""")
    nb.sql("8-4a コンテキストを作る", CONTEXT + sections["8-4a"])
    nb.md("8-4b の説明", f"""
**期待結果**: `cortex_context` に `name: AGENCY_SALES_CONTEXT`、`last_processed_at` が 1970-01-01（まだ一度もビルドしていない）。

### 8-4b 取り込む範囲（scope.yaml）を書く

次の Python のセルが、8-3 で作ったドメインの ID を調べて、下の scope.yaml を書き込みます。`SYSTEM$` 関数は定数の文字列しか受け付けないため、Python で SQL の文字列を組み立てて実行します。

```yaml
{SCOPE_TEMPLATE.strip()}
```

- `managing_domain_id`: Business Ontology のドメイン `agency_sales` に紐づける（**取り消せない**。1つのドメインに紐づけられるコンテキストは1つ）
- `promotion: "off"`: ビルドの結果から Business Ontology の下書きを作らない（用語は 8-3 で人が登録したものだけにする）
- `query_history`: `TM_HANDSON.SALES` の表を読んだ、直近30日のクエリだけを取り込む
""")
    nb.py("8-4b scope.yaml を書き込む", '''
import json
import uuid
from datetime import datetime, timezone

from snowflake.snowpark.context import get_active_session

session = get_active_session()
CONTEXT = {"name": "AGENCY_SALES_CONTEXT", "database_name": "TM_HANDSON", "schema_name": "SALES"}
SCOPE_TEMPLATE = """''' + SCOPE_TEMPLATE + '''"""


def builder(action: str, params: dict) -> dict:
    """SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER を呼ぶ（引数は $$ で囲んだ定数のリテラル）"""
    payload = json.dumps({"action": action, "parameters": params}, ensure_ascii=False)
    assert "$$" not in payload
    res = json.loads(session.sql(f"SELECT SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER($${payload}$$)").collect()[0][0])
    if res.get("error"):
        raise RuntimeError(f"{action}: {res}")
    return res


# 8-3 で作ったドメイン agency_sales の ID
summary = json.loads(session.sql("SELECT SYSTEM$GET_ONTOLOGY_SUMMARY()").collect()[0][0])
domain_id = [d["domainId"] for d in summary["domains"] if d["name"] == "agency_sales"][0]

now = datetime.now(timezone.utc)
version_id = f"v-{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
content = SCOPE_TEMPLATE.format(domain_id=domain_id, now=now.isoformat(), version_id=version_id)

# 版つきの控えを書いてから、いま使う scope.yaml を書き、読み戻して確かめる
builder("put-stage-file", {**CONTEXT, "path": f"scope_{version_id}.yaml", "content": content, "overwrite": False})
builder("put-stage-file", {**CONTEXT, "path": "scope.yaml", "content": content, "overwrite": True})
saved = builder("get-stage-file", {**CONTEXT, "path": "scope.yaml"})["response_structured"]["content"]
print("domain_id:", domain_id, "/ version_id:", version_id, "/ 読み戻し:", f"version_id: {version_id}" in saved)
print(saved)
''')
    nb.sql("8-4c 説明を付けて、ビルドを始める", CONTEXT + sections["8-4c"])
    nb.sql("8-4d ビルドの状態を見る", CONTEXT + sections["8-4d"])
    nb.md("8-4d の確認ポイント", """
**期待結果**: 8-4c で `force_reprocess_queued: true`。8-4d の `state` は、はじめ `queued`。数時間かけて `building` → `finalizing` → `ready` になります（時間の目安は公式ドキュメントでも「a few hours」）。`ready` になるまで 8-5d のセルが待つので、ここでは `queued` のまま 8-5 へ進みます。

- 2026-12-09 の検証では、このコンテキスト（表2つ・Semantic View 1つ・文書1つ・クエリ履歴）のビルドは **約2分** で `ready` になりました。取り込む範囲が広いと、数時間かかります
- ビルドの費用は、AI_COMPLETE と同じ料金で AI のクレジットに計上されます。上限やウェアハウスは指定できません（公式ドキュメント）。費用は `SNOWFLAKE.ACCOUNT_USAGE.CORTEX_AI_FUNCTIONS_USAGE_HISTORY` で確かめられます（数時間遅れて入る）
- ビルドが終わるまで、8-5b の段階3のエージェントは、コンテキストから何も返せません（エラーにはならず、空で返る）。そのため、評価（8-5d2）は 8-5d で `ready` を確かめてから流します
""")
    nb.md("8-5 の説明", """
## 8-5 3つのエージェントを比べる

次の順に進めます。

| セル | すること |
|---|---|
| 8-5a・8-5b | 段階2・3のエージェントを作る |
| 8-5c・8-5c2 | 評価の準備（評価の実行ユーザーの登録と、評価用の質問の表） |
| 8-5d | Cortex Sense のビルドが終わるまで待ち、Business Ontology の検索への反映を確かめる |
| 8-5d2 | 3つのエージェントを評価する |
| 8-5e | 評価の点を、質問ごとに並べる |
| 8-5f | 回答を、正解の値と SQL で突き合わせる |
| 8-5g〜8-5g3 | 訂正を入れて、答えが変わることを見る（訂正は削除できないので、評価と突き合わせのあとに行う） |

まず、段階2・3のエージェントを作ります。

- 段階2: 段階1に、Business Ontology の用語検索（`snowscope_search`）を足す
- 段階3: 段階2に、Cortex Sense のツール（`cortex_sense`）と、グラフのツールを足す。Semantic View のツールと一緒に使うため、`AgenticAnalystAllowArbitrarySQL`（Semantic View の外の SQL も実行できる）と `FallbackWarehouse` を付ける（Cortex Code のスキルの手順書のとおり）。Semantic View の外の SQL も実行できるようになるため、代理店ごとの絞り込みは、表の行アクセスポリシーで守っています（8-1）

画面では、エージェントの **構成 » ツール » Cortex Senseを追加する** で、Cortex Sense コンテキスト（`AGENCY_SALES_CONTEXT`）を選んで足せます。**その他のオプション** には「Use live Ontology information」と **ウェアハウス** があります。ただし、Semantic View のツールと一緒に使うための `experimental` の設定（`AgenticAnalystAllowArbitrarySQL`）は画面にないため（2026-12-09 に確認）、このハンズオンでは SQL で作ります。作ったあとに、段階3のエージェントの **構成 » ツール** を開いて、Cortex Sense の欄に入ったことを確かめてください。
""")
    nb.sql("8-5a 段階2のエージェントを作る", CONTEXT + sections["8-5a"])
    nb.sql("8-5b 段階3のエージェントを作る", CONTEXT + sections["8-5b"])
    nb.md("8-5c の説明", """
### 8-5c 評価の準備

3つのエージェントに同じ7問を聞いて採点するための準備をします（評価は 8-5d2 で流す）。正解（`ground_truth_output`）には、**正解の値と、間違いになる値**を書きます。

評価の中のツール呼び出しはユーザー `SYSTEM` として実行されるため、Part 5-10a と同じ登録をしておきます（Part 5 で実行していれば、もう一度実行しても何も変わらない）。
""")
    nb.sql("8-5c 評価の実行ユーザーを代理店の担当者として登録する", CONTEXT + EVAL_AGENCY_USER_SQL)
    nb.sql("8-5c2 評価用の質問の表を作る", CONTEXT + P8_EVAL_SQL)
    nb.md("8-5d の説明", """
**期待結果**: 7行（基本1・用語2・用語と作法3・作法1）。

### 8-5d ビルドが終わるのを待ち、検索への反映を確かめる

次のセルは、2つのことをします。

| すること | 確かめ方 | 待つか |
|---|---|---|
| Cortex Sense のビルド（8-4c で始めた）が終わるのを待つ | 8-4d と同じ `status.json` の `state` が `ready` になる（30秒ごと、上限60分） | 待つ。段階3のエージェントと訂正（8-5g）は、ビルドが終わらないと使えない |
| Business Ontology の検索への反映（8-3d で承認した）を確かめる | 段階2のエージェントに「挙績の定義を教えて」と1回聞き、`business_ontology` の検索結果に、8-3c で登録した説明（「成績として計上する保険料」）が入っているかを見る | 待たない。結果を表示して先へ進む |

**検索への反映を待たない理由**: 承認した用語が検索で引けるようになるのは、検索の索引が次に更新されたあとで、最大6時間かかります（公式ドキュメント。検証では、承認から約1時間後でもまだ引けなかった）。反映を使うのは、段階2のエージェントだけです。

- 段階3は、Cortex Sense がビルドのときに Business Ontology のドメインを直接読むため、反映を待たずに用語の定義を使えます（`status.json` の `sources` の `business_ontology` が `succeeded`）
- 評価（8-5d2）の段階2は、反映のあとでも検索の結果を受け取れません（評価ではツールが `SYSTEM` として動くため。8-5e の確認ポイント）

まだ反映されていないと表示された場合は、8-5f の段階2が段階1と同じような結果になります。反映のあとに 8-5f を実行し直すと、段階2で用語の質問（Q2・Q3）が直ります。
""")
    nb.py("8-5d ビルドが終わるのを待ち、検索への反映を確かめる", '''
import json
import time

from snowflake.snowpark.context import get_active_session

session = get_active_session()
STATUS_SQL = """SELECT SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER(
  '{"action":"get-stage-file","parameters":{"name":"AGENCY_SALES_CONTEXT","database_name":"TM_HANDSON","schema_name":"SALES","path":"status.json"}}')"""
# 8-3c で登録した「挙績」の説明にだけある言い回し。段階2の検索結果にこれが入れば、検索に反映されている
BON_MARK = "成績として計上する保険料"
BON_BODY = json.dumps({"messages": [{"role": "user", "content": [{"type": "text", "text": "挙績の定義を教えて"}]}]},
                      ensure_ascii=False)


def sense_state() -> str | None:
    res = json.loads(session.sql(STATUS_SQL).collect()[0][0])
    content = (res.get("response_structured") or {}).get("content")
    return json.loads(content).get("state") if content else None


# (1) Cortex Sense のビルドが終わるのを待つ（30秒ごと、上限60分）
start = time.time()
while (state := sense_state()) != "ready":
    print(f"Cortex Sense のビルド: state = {state}（{int((time.time() - start) / 60)}分経過）", flush=True)
    if time.time() - start > 60 * 60:
        raise TimeoutError("Cortex Sense のビルドが60分以内に終わりませんでした。8-4d で状態を確かめ、時間をおいてこのセルを実行し直してください")
    time.sleep(30)
print("Cortex Sense のビルド: state = ready", flush=True)

# (2) Business Ontology の検索への反映を、段階2のエージェントに1回聞いて確かめる（待たない）
raw = json.loads(session.sql(
    f"SELECT SNOWFLAKE.CORTEX.DATA_AGENT_RUN('tm_handson.app.agency_sales_agent_bon', $${BON_BODY}$$)").collect()[0][0])
results = [json.dumps(c["tool_result"].get("content"), ensure_ascii=False) for c in raw.get("content", [])
           if c.get("type") == "tool_result" and c["tool_result"].get("name") == "business_ontology"]
if any(BON_MARK in r for r in results):
    print("Business Ontology の検索: 反映済み（段階2が、挙績の定義を検索で引けた）")
else:
    print("Business Ontology の検索: まだ反映されていない（反映は承認から最大6時間）")
    for r in results:
        print("  検索の結果:", r[:200])
    print("  このまま次へ進みます。8-5f の段階2は、反映のあとに 8-5f を実行し直すと、用語の質問（Q2・Q3）が直ります")
''')
    nb.md("8-5d2 の説明", """
### 8-5d2 3つのエージェントを評価する

Part 5 と同じ Cortex Agent evaluations で、3つのエージェントに同じ7問を聞いて採点します。設定は `data/eval/eval_p8_*.yaml`（Part 0 でステージ `@tm_handson.app.eval_config` に置いた）で、指標は answer_correctness と logical_consistency です。

次のセルは、段階1の評価を始めて終わるまで待ち、続けて段階2・3の評価を始めて、両方が終わるまで待ちます。段階1の設定（`eval_p8_sv.yaml`）が評価のデータセット `AGENCY_SALES_EVAL_SQL` を作り、段階2・3はそれを使うためです。状態は30秒ごとに表示します（`INVOCATION_IN_PROGRESS` → `COMPUTATION_IN_PROGRESS` → `COMPLETED`）。

- 実行名には、実行した時刻を付けます（`p8_1_sv_20261215_1030` など）。同じエージェントで同じ実行名は使えないため、このセルを何度実行しても重ならないようにしています
- 結果は、Agent Studio の各エージェントの **評価** タブでも見られます
- 8-2b・8-5a・8-5b のセルでエージェントを作り直す（`CREATE OR REPLACE AGENT`）と、それまでの評価は読めなくなります。作り直したら、このセルから実行し直してください
""")
    nb.py("8-5d2 3つのエージェントを評価する", '''
import time
from datetime import datetime

from snowflake.snowpark.context import get_active_session

session = get_active_session()
session.sql("USE SCHEMA tm_handson.app").collect()   # SQL で実行する評価は、セッションの DB・スキーマで動く
STAGE = "@tm_handson.app.eval_config"
suffix = datetime.now().strftime("%Y%m%d_%H%M")
SV, BON, SENSE = [(f"{name}_{suffix}", f"{STAGE}/{config}") for name, config in
                  [("p8_1_sv", "eval_p8_sv.yaml"), ("p8_2_bon", "eval_p8_bon.yaml"), ("p8_3_sense", "eval_p8_sense.yaml")]]
FINISHED = {"COMPLETED", "PARTIALLY_COMPLETED", "CANCELLED"}


def evaluation(job: str, run: tuple[str, str]):
    run_name, config = run
    return session.sql(f"CALL EXECUTE_AI_EVALUATION('{job}', OBJECT_CONSTRUCT('run_name', '{run_name}'), '{config}')").collect()


def wait_until_finished(runs: list, limit_min: int = 60) -> None:
    start = time.time()
    while True:
        rows = {run[0]: evaluation("STATUS", run)[0] for run in runs}
        print(f"{int((time.time() - start) / 60)}分経過:", ", ".join(f"{name} = {row['STATUS']}" for name, row in rows.items()))
        if all(row["STATUS"] in FINISHED for row in rows.values()):
            for name, row in rows.items():
                if row["STATUS"] != "COMPLETED":
                    print(name, "のエラー:", row["STATUS_DETAILS"])
            return
        if time.time() - start > limit_min * 60:
            raise TimeoutError(f"評価が {limit_min}分以内に終わりませんでした。Agent Studio の評価タブで状態を確かめてください")
        time.sleep(30)


# 段階1の設定がデータセットを作るので、前に作ったものを消してから始める
session.sql("DROP DATASET IF EXISTS tm_handson.app.agency_sales_eval_sql").collect()
print(evaluation("START", SV)[0][0])
wait_until_finished([SV])
for run in (BON, SENSE):
    print(evaluation("START", run)[0][0])
wait_until_finished([BON, SENSE])
print("評価の実行名:", SV[0], BON[0], SENSE[0])
''')
    nb.sql("8-5e 3つのエージェントの点を質問ごとに並べる", CONTEXT + """
-- 実行名は、各エージェントの最新の評価の実行を選ぶ（8-5d2 を実行し直すと、新しい実行が選ばれる）
-- 特定の実行を見たいときは、SET run1 = 'p8_1_sv_20261215_1030'; のように書き換える（8-5d2 の最後に実行名が出る）
SET run1 = (SELECT COALESCE(MAX_BY(record_attributes:"snow.ai.observability.run.name"::STRING, timestamp),
                             '（AGENCY_SALES_AGENT_SV の評価がない）')
            FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_OBSERVABILITY_EVENTS('TM_HANDSON', 'APP', 'AGENCY_SALES_AGENT_SV', 'CORTEX AGENT'))
            WHERE record_attributes:"snow.ai.observability.run.name" IS NOT NULL);
SET run2 = (SELECT COALESCE(MAX_BY(record_attributes:"snow.ai.observability.run.name"::STRING, timestamp),
                             '（AGENCY_SALES_AGENT_BON の評価がない）')
            FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_OBSERVABILITY_EVENTS('TM_HANDSON', 'APP', 'AGENCY_SALES_AGENT_BON', 'CORTEX AGENT'))
            WHERE record_attributes:"snow.ai.observability.run.name" IS NOT NULL);
SET run3 = (SELECT COALESCE(MAX_BY(record_attributes:"snow.ai.observability.run.name"::STRING, timestamp),
                             '（AGENCY_SALES_AGENT_SENSE の評価がない）')
            FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_OBSERVABILITY_EVENTS('TM_HANDSON', 'APP', 'AGENCY_SALES_AGENT_SENSE', 'CORTEX AGENT'))
            WHERE record_attributes:"snow.ai.observability.run.name" IS NOT NULL);
SELECT $run1 AS run1, $run2 AS run2, $run3 AS run3;   -- 選んだ実行名（「評価がない」と出たら、8-5d2 から実行し直す）

WITH runs AS (
  SELECT '1 SV' AS stage, r.* FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_EVALUATION_DATA(
    'TM_HANDSON', 'APP', 'AGENCY_SALES_AGENT_SV', 'CORTEX AGENT', $run1)) r
  UNION ALL
  SELECT '2 SV+BON', r.* FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_EVALUATION_DATA(
    'TM_HANDSON', 'APP', 'AGENCY_SALES_AGENT_BON', 'CORTEX AGENT', $run2)) r
  UNION ALL
  SELECT '3 SV+BON+Sense', r.* FROM TABLE(SNOWFLAKE.LOCAL.GET_AI_EVALUATION_DATA(
    'TM_HANDSON', 'APP', 'AGENCY_SALES_AGENT_SENSE', 'CORTEX AGENT', $run3)) r
)
SELECT q.ground_truth:test_id::STRING AS test_id,
       q.ground_truth:group::STRING   AS grp,
       ROUND(MAX(IFF(r.stage = '1 SV',           r.eval_agg_score, NULL)), 2) AS stage1_sv,
       ROUND(MAX(IFF(r.stage = '2 SV+BON',       r.eval_agg_score, NULL)), 2) AS stage2_bon,
       ROUND(MAX(IFF(r.stage = '3 SV+BON+Sense', r.eval_agg_score, NULL)), 2) AS stage3_sense
FROM runs r
JOIN tm_handson.app.agency_sales_eval_questions q ON q.input_query = r.input
WHERE r.metric_name = 'answer_correctness'
GROUP BY test_id, grp
ORDER BY test_id;
""")
    nb.md("8-5e の確認ポイント", """
**確認ポイント（2026-12-09 の検証）**

| 質問 | 種類 | 段階1 SV | 段階2 ＋BON | 段階3 ＋Sense |
|---|---|---|---|---|
| Q1 海外旅行保険の保険料の合計 | 基本 | 1.0 | 1.0 | 1.0 |
| Q2 海外旅行保険の挙績 | 用語 | 0.0 | 0.0〜0.33 | 1.0 |
| Q3 海外旅行保険の損害率 | 用語 | 0.33 | 0.0〜0.33 | 1.0 |
| Q4 ちょいのり保険の契約件数 | 用語と作法 | 0.0 | 0.33 | 1.0 |
| Q5 1日自動車保険の事故件数 | 作法 | 0.0 | 0.0 | 1.0 |
| Q6 11月始期の1日自動車保険の挙績 | 用語と作法 | 0.0 | 0.0 | 1.0 |
| Q7 ちょいのり保険の損害率 | 用語と作法 | 0.0 | 0.0〜0.33 | 1.0 |
| **平均** | | **0.19** | **0.24〜0.28**（2回） | **1.0** |

- **段階2の点が低く出るのは、評価の制約です**。評価ではツールがユーザー `SYSTEM` として動き、Business Ontology の検索（`snowscope_search`）の結果が返らず、用語の定義を使えませんでした（2回とも）。同じ質問を自分のユーザーで聞くと、段階2も挙績 128,250円・損害率 62.4% と答えます（6回中6回）。段階2の効果は、次の 8-5f（SQL での突き合わせ）で見ます
- 段階3では、評価のときも用語の定義が届きました。Cortex Sense がドメイン `agency_sales` に紐づいていて、コンテキストの中で定義を返すためです
- 段階1 → 2 で上がるのは「用語」の質問、2 → 3 で上がるのは「作法」の質問です。**どの部品が、どの種類のずれを直したか**を、質問ごとに見ます
- 点は実行ごとに揺れます（Part 5-12 と同じ）。1回の差で決めず、ジャッジの説明（explanation）を読み比べます
""")
    nb.md("8-5f の説明", """
### 正解の値と SQL で突き合わせる

評価のジャッジ（LLM）とは別に、**決まった比較は SQL で**行います（Part 2 と同じ考え方）。次のセルは、3つのエージェントに同じ7問を `DATA_AGENT_RUN` で投げ（21回を同時に流す。2〜3分）、回答の最初の段落（結論）に正解の値（`expected`）があり、誤りの値（`wrong`）がないかを数えます。

> 8-5d で「Business Ontology の検索: まだ反映されていない」と出た場合、段階2は用語の定義を引けないので、段階1と同じような結果（1 / 7 前後）になります。反映のあと（承認から最大6時間）にこのセルを実行し直すと、段階2は 3 / 7 になります。段階3は反映を待たずに 7 / 7 になります。
""")
    nb.py("8-5f 3つのエージェントの回答を正解の値と突き合わせる", '''
import json

import pandas as pd
from snowflake.snowpark.context import get_active_session

session = get_active_session()
AGENTS = {"1 SV": "tm_handson.app.agency_sales_agent_sv",
          "2 SV+BON": "tm_handson.app.agency_sales_agent_bon",
          "3 SV+BON+Sense": "tm_handson.app.agency_sales_agent_sense"}
questions = session.sql("SELECT input_query, ground_truth FROM tm_handson.app.agency_sales_eval_questions ORDER BY 1").collect()


def run_sql(agent: str, text: str) -> str:
    body = json.dumps({"messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}, ensure_ascii=False)
    return f"SELECT SNOWFLAKE.CORTEX.DATA_AGENT_RUN('{agent}', $${body}$$)"


def first_paragraph(raw: str) -> str:
    """最後のツール呼び出しより後の text（回答）の、最初の段落（結論）"""
    content = json.loads(raw).get("content", [])
    last = max([i for i, c in enumerate(content) if c.get("type") == "tool_use"], default=-1)
    answer = "".join(c.get("text", "") for c in content[last + 1:] if c.get("type") == "text").strip()
    return answer.split("\\n\\n")[0]


# 21回を非同期で同時に投げてから、結果を待つ
jobs = [(stage, q, session.sql(run_sql(agent, q["INPUT_QUERY"])).collect_nowait())
        for stage, agent in AGENTS.items() for q in questions]
rows = []
for stage, q, job in jobs:
    gt = json.loads(q["GROUND_TRUTH"])
    head = first_paragraph(job.result()[0][0])
    ok = any(v in head for v in gt["expected"]) and not any(v in head for v in gt["wrong"])
    rows.append({"test_id": gt["test_id"], "group": gt["group"], "stage": stage, "ok": "○" if ok else "×", "head": head[:80]})

df = pd.DataFrame(rows)
print(df.pivot(index=["test_id", "group"], columns="stage", values="ok").to_string())
print(df.groupby("stage")["ok"].apply(lambda s: f"{(s == '○').sum()} / {len(s)}").to_string())
df
''')
    nb.md("8-5f の確認ポイント", """
**確認ポイント（2026-12-09 の検証、2回とも同じ結果）**

| 質問 | 段階1 SV | 段階2 ＋BON | 段階3 ＋Sense | 段階1・2 の答え（誤り） |
|---|---|---|---|---|
| Q1 保険料の合計 | ○ | ○ | ○ | − |
| Q2 挙績 | × | ○ | ○ | 段階1 は数え方を3通り並べて決めない |
| Q3 損害率 | × | ○ | ○ | 段階1 は 51.8%（分母が保険料） |
| Q4 ちょいのり保険の契約件数 | × | × | ○ | 65件（テスト契約を含む） |
| Q5 1日自動車保険の事故件数 | × | × | ○ | 14件（テスト契約・取下げを含む） |
| Q6 11月始期の挙績 | × | × | ○ | 16,000円（テスト契約を含む） |
| Q7 ちょいのり保険の損害率 | × | × | ○ | 47.4%（テスト契約を含む） |
| **正答** | **1 / 7** | **3 / 7** | **7 / 7** | |

- 段階2は、用語の定義（挙績・損害率）で Q2・Q3 が直ります。ただし、作法（テスト契約・取下げ）は直りません。Business Ontology は「意味」の置き場所で、集計の作法を持たないためです
- 段階2の Q4 は、「ちょいのり保険」を1日自動車保険と答えても、テスト契約を含む 65件でした（Business Ontology の検索では、「ちょいのり保険」のノードが上位に来ないことがあった）
- 段階3の回答は、作法を守った理由として「テスト契約（TST-）を除く」「取下げを除く」と、集計の条件を書きます。Cortex Sense が、集計ルールの文書とクエリ履歴から作った表の注意書きを返しているためです
""")
    nb.md("8-5g の説明", """
### 訂正（corrections）を入れる

Cortex Sense には、回答のずれを見つけた人が**訂正**を記録できます。記録した訂正は、ビルドし直さなくても次の質問からエージェントに届きます（公式ドキュメント。どの質問に届くかは照合しだいで、必ず効くとは限らない）。訂正にできるのは、表の選び方（`retrieval_steer`）・運用上の注意（`annotation`）・常に守る決まり（`procedural`）で、**用語の定義の変更は Business Ontology で行います**。

題材: 営業推進部から「月次報告の契約件数には、解約された契約を数えないでほしい」と連絡が来た。

1. 訂正の前に、段階3に「海外旅行保険の契約件数は？」と聞く（8-5g）
2. 訂正を記録する（8-5g2）
3. 同じ質問を聞き直す（8-5g3）

> 訂正は削除できません（コンテキストを消すと一緒に消える）。記録する前に、内容を読み合わせます。8-5g2 は、実行するたびに訂正が1件記録されるので、1回だけ実行します。
""")
    nb.sql("8-5g 訂正の前に聞く", CONTEXT + """
SELECT TRY_PARSE_JSON(
  SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'tm_handson.app.agency_sales_agent_sense',
    $${"messages": [{"role": "user", "content": [{"type": "text", "text": "海外旅行保険の契約件数は？"}]}]}$$
  )
):content AS content;
""")
    nb.sql("8-5g2 訂正を記録する", CONTEXT + sections["8-5g2"])
    nb.sql("8-5g3 訂正の後に聞き直す", CONTEXT + """
-- 8-5g と同じ質問。訂正はビルドし直さなくても、次の質問から届く
SELECT TRY_PARSE_JSON(
  SNOWFLAKE.CORTEX.DATA_AGENT_RUN(
    'tm_handson.app.agency_sales_agent_sense',
    $${"messages": [{"role": "user", "content": [{"type": "text", "text": "海外旅行保険の契約件数は？"}]}]}$$
  )
):content AS content;
""")
    nb.md("8-5g の確認ポイント", """
**期待結果（2026-12-09 の検証）**: 8-5g（訂正の前）は **20件**（解約7件を含む。3回とも）。8-5g2 で `indexed: true`。8-5g3（訂正の後）は **13件**（成立している契約だけ。3回とも）。訂正に関係しない Q1（保険料の合計 154,500円）と Q4（ちょいのり保険 60件。1日自動車保険には解約がない）は変わりませんでした。

- `feedback_rule` には直し方を、`indexed_text` には「どんな質問のときに効かせるか」を、質問の言い方で書きます。照合に使われるのは `indexed_text` だけです（Cortex Code のスキルの手順書）
- `triggering_query`（ずれが出た質問）と `expected_behavior`（正しい答え）を書いておくと、あとのビルドで訂正をコンテキストに取り込める対象になります
- Notebook を上から実行し直すと、訂正はすでに入っているため、8-5g でも 13件になります
""")
    nb.md("Part 8 のまとめ", """
## Part 8 のまとめ

| 置き場所 | 持つもの | この Part の例 | 直せるずれ |
|---|---|---|---|
| Semantic View | 表のつながり・列・基本の集計 | 契約件数、保険料の合計 | 表の結合と集計の誤り |
| Business Ontology | 業務用語の正式な定義・計算式・同義語（人が承認する） | ちょいのり保険、挙績、損害率 | 言葉の意味の取り違え |
| Cortex Sense | 表・文書・クエリ履歴から作る規則と例、訂正 | テスト契約を除く、取下げは数えない | 現場の作法の抜け |

- 1つの Semantic View だけで使う決まりなら、Semantic View の指示（`AI_SQL_GENERATION` など）に書いても直せます。会社で共有する意味は Business Ontology に、現場の作法と訂正は Cortex Sense に置くと、別の Semantic View やエージェントでも同じ答えになります
- Business Ontology と Cortex Sense は、すぐには効きません（検索への反映は最大6時間、ビルドは数時間）。本番では、更新の流れ（登録 → 承認 → 反映 → 評価）を運用に組み込みます
- 片付けは `setup/99_cleanup.sql`（コンテキストとドメインの削除を含む）

**Part 8 の成果物**: `SALES.AGENCY_SALES_SV`、`APP.AGENCY_SALES_AGENT_SV`・`_BON`・`_SENSE`、Business Ontology のドメイン `agency_sales`、Cortex Sense のコンテキスト `SALES.AGENCY_SALES_CONTEXT`、`APP.AGENCY_SALES_EVAL_QUESTIONS`
""")
    nb.save("08_part8_context.ipynb")


if __name__ == "__main__":
    import sys

    # 引数で Part を選べる（例: python tools/build_notebooks.py 1 5 8）。02〜04 は別に直接直しているため、
    # 引数なしで全部を生成し直すと、02〜04 の手での変更が消える
    PARTS = {"1": part1, "2": part2, "3": part3, "4": part4, "5": part5, "6": part6, "7": part7, "8": part8}
    NB_DIR.mkdir(exist_ok=True)
    for key in (sys.argv[1:] or list(PARTS)):
        PARTS[key]()
