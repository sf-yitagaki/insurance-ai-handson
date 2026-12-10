-- =====================================================================
-- 事前処理 4: 約款の図（tm_handson.shared.yakkan_figures）
--   Part 3-1d で参加者が作る knowledge.yakkan_figures と同じ形。
--   AI_PARSE_DOCUMENT の AGENTIC モードは Preview のため、当日使えない場合に備えて事前に1回だけ実行しておく。
--   結果は data/prebuilt/yakkan_figures.json に書き出し（tools/export_prebuilt.py）、
--   参加者のアカウントでは Part 0（setup/00_setup.sql）がファイルをステージに置き、3-1d を省略したときだけ表に読み込む
--   前提: Part 3-1b・3-1d の SQL を実行し、tm_handson.knowledge.yakkan_figures ができていること
--   処理ページ数: 7 ページ（3-1b の LAYOUT の結果に画像の参照があるページ）
-- =====================================================================
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE handson_wh;

CREATE OR REPLACE TABLE tm_handson.shared.yakkan_figures
  COMMENT = '約款の図（AI_PARSE_DOCUMENT AGENTIC。事前に抽出）'
AS
SELECT version_id, product_code, pdf_page, printed_page, image_id, image_type, summary_en, details, is_error
FROM tm_handson.knowledge.yakkan_figures;

SELECT version_id, pdf_page, image_id, image_type FROM tm_handson.shared.yakkan_figures ORDER BY 1, 2, 3;
