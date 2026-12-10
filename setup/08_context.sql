-- =====================================================================
-- Part 8 代理店の実績を集計するエージェントを育てる
--   Semantic View だけ → ＋Business Ontology → ＋Cortex Sense の3段階で、同じ質問への答えがどう変わるかを見る
--   作成するもの:
--     Semantic View     TM_HANDSON.SALES.AGENCY_SALES_SV
--     エージェント      TM_HANDSON.APP.AGENCY_SALES_AGENT_SV（段階1）・_BON（段階2）・_SENSE（段階3）
--     Business Ontology ドメイン agency_sales（用語3つ）
--     Cortex Sense      TM_HANDSON.SALES.AGENCY_SALES_CONTEXT（ビルドに数時間かかる）
--     （評価用の表 TM_HANDSON.APP.AGENCY_SALES_EVAL_QUESTIONS は、Notebook の 8-5c2 のセルで作る。生成元は tools/build_notebooks.py の P8_EVAL_SQL）
--   前提: Part 0〜5 を実行済み。ACCOUNTADMIN。Business Ontology と Cortex Sense（Private Preview）が有効なアカウント
--   notebooks/08_part8_context.ipynb が区切り行（@@SPLIT@@）ごとに1つのセルにする
-- =====================================================================
-- @@SPLIT@@
-- 8-1b 先輩の集計 SQL（営業推進部が毎月流している集計。Cortex Sense はクエリ履歴からこの書き方を学ぶ）
-- ① 商品別の契約件数（テスト契約を除く）
SELECT product_name, COUNT(*) AS contract_count
FROM tm_handson.sales.contracts
WHERE contract_no NOT LIKE 'TST-%'
GROUP BY product_name
ORDER BY product_name;

-- ② 月別・商品別の挙績（保険料 − 解約返戻金。テスト契約を除く。始期日の月で数える）
SELECT DATE_TRUNC('month', start_date) AS start_month, product_name,
       SUM(premium_yen - refund_yen) AS kyoseki_yen
FROM tm_handson.sales.contracts
WHERE contract_no NOT LIKE 'TST-%'
GROUP BY start_month, product_name
ORDER BY start_month, product_name;

-- ③ 商品別の事故件数と支払保険金（テスト契約と取下げの事故を除く）
SELECT c.product_name, COUNT(*) AS claim_count, SUM(cl.paid_yen) AS paid_yen
FROM tm_handson.sales.claims cl
JOIN tm_handson.sales.contracts c ON c.contract_no = cl.contract_no
WHERE cl.contract_no NOT LIKE 'TST-%'
  AND cl.claim_status <> '取下げ'
GROUP BY c.product_name
ORDER BY c.product_name;

-- @@SPLIT@@
-- 8-2 段階1: 契約と事故をつなぐ Semantic View（業務用語や社内の集計ルールは、あえて入れない）
CREATE OR REPLACE SEMANTIC VIEW tm_handson.sales.agency_sales_sv
  TABLES (
    contracts AS tm_handson.sales.contracts PRIMARY KEY (contract_no)
      WITH SYNONYMS = ('契約', '保険契約') COMMENT = '代理店の契約。1契約1行',
    claims AS tm_handson.sales.claims PRIMARY KEY (claim_no)
      WITH SYNONYMS = ('事故', '保険金請求') COMMENT = '契約の事故。1事故1行'
  )
  RELATIONSHIPS (
    claims_to_contracts AS claims (contract_no) REFERENCES contracts
  )
  FACTS (
    contracts.contract_record AS 1           COMMENT = '契約件数のカウント用',
    contracts.premium         AS premium_yen COMMENT = '保険料（円）',
    contracts.refund          AS refund_yen  COMMENT = '解約返戻金（円）',
    claims.claim_record       AS 1           COMMENT = '事故件数のカウント用',
    claims.paid               AS paid_yen    COMMENT = '支払った保険金（円）'
  )
  DIMENSIONS (
    contracts.contract_no   AS contract_no   WITH SYNONYMS = ('契約番号'),
    contracts.product_code  AS product_code  WITH SYNONYMS = ('商品コード'),
    contracts.product_name  AS product_name  WITH SYNONYMS = ('商品', '保険の種類'),
    contracts.contract_type AS contract_type WITH SYNONYMS = ('新規・継続')  COMMENT = '新規 / 継続',
    contracts.start_date    AS start_date    WITH SYNONYMS = ('始期日'),
    contracts.status        AS status        WITH SYNONYMS = ('契約の状態') COMMENT = '成立 / 解約',
    claims.claim_no         AS claim_no      WITH SYNONYMS = ('事故番号'),
    claims.accident_date    AS accident_date WITH SYNONYMS = ('事故日'),
    claims.claim_status     AS claim_status  WITH SYNONYMS = ('事故の状態') COMMENT = '対応中 / 支払済 / 取下げ'
  )
  METRICS (
    contracts.contract_count AS COUNT(contracts.contract_record) WITH SYNONYMS = ('契約件数'),
    contracts.premium_total  AS SUM(contracts.premium)           WITH SYNONYMS = ('保険料の合計'),
    contracts.refund_total   AS SUM(contracts.refund)            WITH SYNONYMS = ('解約返戻金の合計'),
    claims.claim_count       AS COUNT(claims.claim_record)       WITH SYNONYMS = ('事故件数'),
    claims.paid_total        AS SUM(claims.paid)                 WITH SYNONYMS = ('支払保険金の合計')
  )
  COMMENT = '代理店の契約と事故の集計（演習用）';

-- @@SPLIT@@
-- 8-2b 段階1のエージェント: Semantic View だけをツールに持つ
CREATE OR REPLACE AGENT tm_handson.app.agency_sales_agent_sv
  COMMENT = '代理店の契約実績を集計するエージェント（段階1: Semantic View だけ。ハンズオン用）'
  PROFILE = '{"display_name": "代理店実績（1 SV）"}'
  FROM SPECIFICATION
  $$
  models:
    orchestration: auto
  instructions:
    orchestration: |
      代理店の契約実績（契約件数・保険料・事故・保険金）の質問には、agency_sales_sv で集計して答える。
    response: |
      代理店の担当者に向けて、日本語で簡潔に答える。集計した値と、集計に使った条件（対象の商品・期間・除いたもの）を示す。金額は円で示す。
  tools:
    - tool_spec:
        type: cortex_analyst_text_to_sql
        name: agency_sales_sv
        description: 代理店の契約（商品・新規/継続・始期日・状態・保険料・解約返戻金）と事故（事故日・状態・支払保険金）をつないだ Semantic View
  tool_resources:
    agency_sales_sv:
      semantic_view: TM_HANDSON.SALES.AGENCY_SALES_SV
      execution_environment:
        type: warehouse
        warehouse: HANDSON_WH
        query_timeout: 60
  $$;

-- @@SPLIT@@
-- 8-3a 段階2: Business Ontology のドメインを作る（業務用語の正式な定義の置き場所）
SELECT SYSTEM$CREATE_ONTOLOGY_DOMAIN('agency_sales', '代理店の実績の集計で使う業務用語（東京海上 AI基盤ハンズオン）');

-- @@SPLIT@@
-- 8-3b （画面で作らない場合）用語「ちょいのり保険」を下書きする（Draft。承認するまで検索にもエージェントにも出てこない）
--   東京海上日動のサイトでの、1日自動車保険の愛称
SELECT SYSTEM$DRAFT_ONTOLOGY_TERM('{
  "name": "ちょいのり保険",
  "domainName": "agency_sales",
  "itemKind": "TERM",
  "description": "東京海上日動の1日自動車保険の愛称。社内のデータでは、商品名「1日自動車保険」（商品コード ICHINICHI_AUTO）の契約を指す。（出典: 東京海上日動 ちょいのり保険（1日自動車保険）のサイト）",
  "synonyms": ["ちょいのり", "ちょいのり自動車保険"],
  "sourceType": "MANUAL"
}') AS draft_choinori;

-- @@SPLIT@@
-- 8-3c 計算式つきの用語（METRIC）を2つ下書きする。挙績・損害率は、このハンズオンの架空の営業推進部の定義
SELECT SYSTEM$DRAFT_ONTOLOGY_TERM('{
  "name": "挙績",
  "domainName": "agency_sales",
  "itemKind": "METRIC",
  "description": "代理店の成績として計上する保険料。保険料から解約返戻金を差し引いた額（円）。（営業推進部の定義・架空）",
  "formula": "SUM(premium_yen - refund_yen)",
  "formulaSource": "TM_HANDSON.SALES.CONTRACTS",
  "synonyms": ["挙績保険料", "成績保険料"],
  "sourceType": "MANUAL"
}') AS draft_kyoseki;

SELECT SYSTEM$DRAFT_ONTOLOGY_TERM('{
  "name": "損害率",
  "domainName": "agency_sales",
  "itemKind": "METRIC",
  "description": "支払った保険金を挙績で割った割合（%）。支払保険金の合計 ÷ 挙績 × 100。（営業推進部の定義・架空。演習用に簡略化しており、実務の損害率は会社ごとの定義に従う）",
  "formula": "SUM(paid_yen) / SUM(premium_yen - refund_yen) * 100",
  "formulaSource": "TM_HANDSON.SALES.AGENCY_SALES_SV",
  "synonyms": ["ロス率", "ロスレシオ"],
  "sourceType": "MANUAL"
}') AS draft_loss_ratio;

-- @@SPLIT@@
-- 8-3d 下書きを確かめてから承認する（画面で作った下書きも SQL で作った下書きも、agency_sales ドメインの自分の下書きをまとめて承認する）
SELECT SYSTEM$GET_ONTOLOGY_TERM_DRAFTS('agency_sales') AS drafts;
SELECT SYSTEM$APPROVE_ALL_ONTOLOGY_TERMS('[]', 'ACTIVE', '{"domain":"agency_sales","submittedByUserId":"CURRENT_USER"}') AS approved;

-- @@SPLIT@@
-- 8-4a 段階3: Cortex Sense のコンテキストを作る（名前は大文字。中身はまだ空）
SELECT TRY_PARSE_JSON(SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER(
  '{"action":"create-context","parameters":{"name":"AGENCY_SALES_CONTEXT","database_name":"TM_HANDSON","schema_name":"SALES"}}'
)) AS result;

-- @@SPLIT@@
-- 8-4c エージェントがこのコンテキストを選ぶときの説明（COMMENT）と、ビルドの開始
ALTER CORTEX SENSE tm_handson.sales."AGENCY_SALES_CONTEXT" SET COMMENT =
  '代理店の契約実績（TM_HANDSON.SALES の契約・事故）の集計に使うコンテキスト。契約件数・挙績・事故件数・損害率を、営業推進部の集計ルールに沿って求めるときに使う。';

SELECT TRY_PARSE_JSON(SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER(
  '{"action":"force-reprocess","parameters":{"name":"AGENCY_SALES_CONTEXT","database_name":"TM_HANDSON","schema_name":"SALES"}}'
)):response_structured AS build_request;

-- @@SPLIT@@
-- 8-4d ビルドの状態を見る（state: queued → building → finalizing → ready。数時間かかる）
SELECT TRY_PARSE_JSON(TRY_PARSE_JSON(SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER(
  '{"action":"get-stage-file","parameters":{"name":"AGENCY_SALES_CONTEXT","database_name":"TM_HANDSON","schema_name":"SALES","path":"status.json"}}'
)):response_structured:content::STRING) AS status;

-- @@SPLIT@@
-- 8-5a 段階2のエージェント: 段階1に、Business Ontology の用語検索を足す
CREATE OR REPLACE AGENT tm_handson.app.agency_sales_agent_bon
  COMMENT = '代理店の契約実績を集計するエージェント（段階2: Semantic View＋Business Ontology。ハンズオン用）'
  PROFILE = '{"display_name": "代理店実績（2 SV＋BON）"}'
  FROM SPECIFICATION
  $$
  models:
    orchestration: auto
  experimental:
    EnableSnowscopeBusinessOntologySearch: true
  instructions:
    orchestration: |
      代理店の契約実績（契約件数・保険料・事故・保険金）の質問には、agency_sales_sv で集計して答える。
      業務用語（挙績・損害率・商品の愛称など）が出てきたら、SQL を作る前に business_ontology で agency_sales ドメインの定義を確かめ、その定義と計算式のとおりに集計する。agency_sales ドメイン以外の結果は使わない。
    response: |
      代理店の担当者に向けて、日本語で簡潔に答える。集計した値と、集計に使った条件（対象の商品・期間・除いたもの）を示す。金額は円で示す。
  tools:
    - tool_spec:
        type: cortex_analyst_text_to_sql
        name: agency_sales_sv
        description: 代理店の契約（商品・新規/継続・始期日・状態・保険料・解約返戻金）と事故（事故日・状態・支払保険金）をつないだ Semantic View
    - tool_spec:
        type: snowscope_search
        name: business_ontology
        description: "業務用語の正式な定義・計算式・同義語を検索する。データは返さない。"
  tool_resources:
    agency_sales_sv:
      semantic_view: TM_HANDSON.SALES.AGENCY_SALES_SV
      execution_environment:
        type: warehouse
        warehouse: HANDSON_WH
        query_timeout: 60
    business_ontology:
      corpus: businessOntology
  $$;

-- @@SPLIT@@
-- 8-5b 段階3のエージェント: 段階2に、Cortex Sense のコンテキストを足す（ビルドが ready になってから使う）
CREATE OR REPLACE AGENT tm_handson.app.agency_sales_agent_sense
  COMMENT = '代理店の契約実績を集計するエージェント（段階3: Semantic View＋Business Ontology＋Cortex Sense。ハンズオン用）'
  PROFILE = '{"display_name": "代理店実績（3 SV＋BON＋Sense）"}'
  FROM SPECIFICATION
  $$
  models:
    orchestration: auto
  experimental:
    EnableSnowscopeBusinessOntologySearch: true
    AgenticAnalystAllowArbitrarySQL: true
    FallbackWarehouse: HANDSON_WH
  instructions:
    orchestration: |
      代理店の契約実績（契約件数・保険料・事故・保険金）の質問には、agency_sales_sv で集計して答える。
      業務用語（挙績・損害率・商品の愛称など）が出てきたら、SQL を作る前に business_ontology で agency_sales ドメインの定義を確かめ、その定義と計算式のとおりに集計する。agency_sales ドメイン以外の結果は使わない。
      SQL を作る前に、必ず agency_sales_context に質問をそのまま渡し、表の規則・社内の集計ルール・過去の集計 SQL の例・訂正（corrections）を確かめて、それに従う。
    response: |
      代理店の担当者に向けて、日本語で簡潔に答える。集計した値と、集計に使った条件（対象の商品・期間・除いたもの）を示す。金額は円で示す。
  tools:
    - tool_spec:
        type: cortex_analyst_text_to_sql
        name: agency_sales_sv
        description: 代理店の契約（商品・新規/継続・始期日・状態・保険料・解約返戻金）と事故（事故日・状態・支払保険金）をつないだ Semantic View
    - tool_spec:
        type: snowscope_search
        name: business_ontology
        description: "業務用語の正式な定義・計算式・同義語を検索する。データは返さない。"
    - tool_spec:
        type: cortex_sense
        name: agency_sales_context
        description: "代理店の契約実績（TM_HANDSON.SALES）の表の規則・社内の集計ルール・過去の集計 SQL・訂正を返す。SQL を作る前に呼ぶ"
    - tool_spec:
        type: data_to_chart
        name: data_to_chart
  tool_resources:
    agency_sales_sv:
      semantic_view: TM_HANDSON.SALES.AGENCY_SALES_SV
      execution_environment:
        type: warehouse
        warehouse: HANDSON_WH
        query_timeout: 60
    business_ontology:
      corpus: businessOntology
    agency_sales_context:
      context_name: TM_HANDSON.SALES.AGENCY_SALES_CONTEXT
      execution_environment:
        type: warehouse
        warehouse: HANDSON_WH
  $$;

-- @@SPLIT@@
-- 8-5g2 訂正を1件記録する（種類 procedural = 常に守る決まり。記録は削除できない）
SELECT TRY_PARSE_JSON(SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER($${"action":"record-feedback","parameters":{"name":"AGENCY_SALES_CONTEXT","database_name":"TM_HANDSON","schema_name":"SALES","type":"procedural","raw_feedback":"月次報告の契約件数には、解約された契約を数えないでほしい","feedback_rule":"契約件数を数えるときは、TM_HANDSON.SALES.CONTRACTS の status が '解約' の契約を除き、成立している契約だけを数える。","indexed_text":"代理店の契約件数を知りたい。商品ごと・月ごとの契約件数や、ちょいのり保険・海外旅行保険の契約が何件あるか。解約された契約は数えず、成立している契約だけを数える。","triggering_query":"海外旅行保険の契約件数は？","expected_behavior":"解約7件を除いた成立の契約13件と答える。"}}$$)):response_structured AS result;
