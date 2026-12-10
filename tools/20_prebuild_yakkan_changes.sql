-- =====================================================================
-- 事前処理 2: 改定箇所の見本（tm_handson.shared.yakkan_changes）
--   Part 3-2 で参加者が作る knowledge.yakkan_changes と同じ形。
--   AI_COMPLETE の要約のうち、原本（PDF）で改定を確認できたページだけを残す。
--   1日自動車保険: pdftotext の全文比較で、文書番号・表紙以外の違いは p.61・p.70 のみ（シナリオ 4.1）
--   海外旅行保険 : 携行品 p.47、航空機遅延 p.73〜74 を原本で目視確認（シナリオ 4.2）
--   前提: Part 3-2 の SQL を実行し、tm_handson.knowledge.yakkan_changes ができていること
-- =====================================================================
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE handson_wh;

CREATE OR REPLACE TABLE tm_handson.shared.yakkan_changes
  COMMENT = '約款の改定箇所の要約（原本で確認した見本）'
AS
SELECT product_code, old_version, new_version, pdf_page, change_summary
FROM tm_handson.knowledge.yakkan_changes
WHERE (product_code = 'ICHINICHI_AUTO'  AND pdf_page IN (61, 70))
   OR (product_code = 'OVERSEAS_TRAVEL' AND pdf_page IN (47, 73, 74));

SELECT * FROM tm_handson.shared.yakkan_changes ORDER BY product_code, pdf_page;
