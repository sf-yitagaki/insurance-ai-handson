-- =====================================================================
-- 事前処理 3: 用語の定義の候補（tm_handson.shared.glossary_candidates）
--   1日自動車保険 普通保険約款【用語の定義】表（PDF p.3〜8）を1ページずつ表として抽出する
--   参加者は Part 3-5b で同じ抽出を行い tm_handson.knowledge.glossary_candidates を作る。
--   結果は data/prebuilt/glossary_candidates.json に書き出し、3-5 を省略したときの代わりにする（Part 0 でステージに置き、省略したときだけ表に読み込む）
-- =====================================================================
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE handson_wh;

CREATE OR REPLACE TABLE tm_handson.shared.glossary_raw AS
WITH pages AS (
  SELECT ROW_NUMBER() OVER (ORDER BY SEQ4()) + 1 AS page_index   -- 2〜7（PDF p.3〜8）
  FROM TABLE(GENERATOR(ROWCOUNT => 6))
)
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
  ) AS extracted
FROM pages;

CREATE OR REPLACE TABLE tm_handson.shared.glossary_candidates
  COMMENT = '約款の用語の定義の候補（AI_EXTRACT で事前に抽出）'
AS
SELECT
  t.value::STRING                                                AS term,
  GET(g.extracted:response:terms:definition, t.index)::STRING    AS definition,
  '１日自動車保険 約款集（2026年10月1日以降始期用） 普通保険約款【用語の定義】 PDF p.' || (g.page_index + 1) AS source_ref
FROM tm_handson.shared.glossary_raw g,
     LATERAL FLATTEN(input => g.extracted:response:terms:term) t;

-- 「借用自動車」は用語の定義表ではなく賠償責任条項 第2条（PDF p.9〜10）で定義されている。
-- 定義の本体が表で、OCR で記号（ア・イ）が崩れるため、原本を読んで要約した1行を足す
INSERT INTO tm_handson.shared.glossary_candidates VALUES (
  '借用自動車',
  '次のすべてに該当する自動車または原動機付自転車をいいます。①記名被保険者が、正当な権利を有する者の承諾を得て使用または管理中のもの。②用途・車種が、自家用普通乗用車・自家用小型乗用車・自家用軽四輪乗用車・自家用貨物車（普通・小型・軽四輪）・特種用途自動車（キャンピング車）・二輪自動車・原動機付自転車のいずれかに該当するもの。ただし、記名被保険者、その配偶者・同居の親族、記名被保険者が役員となっている法人が所有するものを含みません。',
  '１日自動車保険 約款集（2026年10月1日以降始期用） 普通保険約款 賠償責任条項 第2条 PDF p.9〜10（原本から要約）'
);

SELECT COUNT(*) AS terms FROM tm_handson.shared.glossary_candidates;
SELECT term FROM tm_handson.shared.glossary_candidates
WHERE term IN ('免責金額','通院','入院','傷害','未婚','後遺障害','疾病','医師等','失効','既経過期間',
               '未経過期間','告知事項','追加保険料','他の保険契約等','修理費','自賠責保険等','対人賠償保険等',
               '正規の乗車装置','自動車取扱業者','無効','記名被保険者','借用自動車');
