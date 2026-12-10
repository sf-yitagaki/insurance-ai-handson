-- =====================================================================
-- 事前処理 1: 約款4冊の全文抽出（AI_PARSE_DOCUMENT・LAYOUT・ページ分割）
--   処理ページ数: 142×2 + 164×2 = 612 ページ（処理ページ数で課金されるため、事前に1回だけ実行する）
--   結果は data/prebuilt/yakkan_pages.json に書き出す（tools/export_prebuilt.py）。参加者のアカウントでは
--   Part 0（setup/00_setup.sql）がファイルをステージに置き、3-1b を省略したときだけ表に読み込む
-- =====================================================================
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE handson_wh;

CREATE OR REPLACE TABLE tm_handson.shared.yakkan_pages
  COMMENT = '約款のページごとの本文（AI_PARSE_DOCUMENT LAYOUT・page_split。事前に抽出）'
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

-- 確認: 版ごとに 142 / 142 / 164 / 164 行
SELECT version_id, COUNT(*) AS pages, SUM(LENGTH(content)) AS chars
FROM tm_handson.shared.yakkan_pages
GROUP BY version_id
ORDER BY version_id;
