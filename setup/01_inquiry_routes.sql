-- =====================================================================
-- Part 1-4 の振り分け結果のビュー（1-5 のダッシュボードが読む）
--   閾値は Part 5 の route_inquiry と同じ（緊急度 1.5 以上は直ちに有人対応、
--   エージェントが答える区分の確率の合計 0.6 未満は用件を確認）
--   Notebook の生成元（tools/build_notebooks.py が 1-4 のセルに入れる）
-- =====================================================================
CREATE OR REPLACE VIEW tm_handson.core.inquiry_routes
  COMMENT = '照会ごとの判定結果と振り分け先（Part 1-4。閾値は Part 5 の route_inquiry と同じ）'
AS
WITH a AS (
  SELECT
    d.inquiry_id,
    q.received_at,
    d.inquiry_text,
    d.r:answers:inquiry_type:choice::STRING                     AS inquiry_type,
    d.r:answers:inquiry_type:confidence::FLOAT                  AS type_confidence,
    d.r:answers:inquiry_type:probabilities:general::FLOAT
      + d.r:answers:inquiry_type:probabilities:individual::FLOAT AS agent_probability,  -- エージェントが答える区分の確率の合計
    d.r:answers:urgency:score::FLOAT                            AS urgency_score,       -- 0〜2
    d.r:answers:has_personal_info:noul::FLOAT                   AS personal_info_probability  -- 0〜1
  FROM tm_handson.core.inquiry_decisions d
  JOIN tm_handson.core.chat_inquiries q ON q.inquiry_id = d.inquiry_id
),
b AS (
  SELECT
    a.*,
    CASE
      WHEN inquiry_type IS NULL OR agent_probability IS NULL OR urgency_score IS NULL
                                         THEN 'clarify'         -- 判定できなかったら自動回答に回さない
      WHEN urgency_score >= 1.5          THEN 'human_urgent'    -- 直ちに有人対応
      WHEN inquiry_type = 'out_of_scope' THEN 'other_desk'      -- 他商品の窓口を案内
      WHEN inquiry_type = 'procedure'    THEN 'procedure_desk'  -- 手続きの窓口を案内
      WHEN agent_probability < 0.6       THEN 'clarify'         -- 用件を確認する
      ELSE 'agent'                                              -- エージェントが回答
    END AS route
  FROM a
)
SELECT
  inquiry_id,
  received_at,
  inquiry_text,
  -- 個人情報を含む確率が高い照会は、ダッシュボードに原文を出さない（本番ではマスキングポリシーで制御する）
  IFF(personal_info_probability >= 0.5, '（個人情報を含む可能性が高いため伏せています）', inquiry_text) AS inquiry_text_display,
  inquiry_type,
  DECODE(inquiry_type, 'general', '一般照会', 'individual', '個別契約照会', 'procedure', '手続き依頼',
         'out_of_scope', '対象外（他商品）', 'unclear', '用件不明', '判定できず') AS inquiry_type_label,
  ROUND(type_confidence, 2)           AS type_confidence,
  ROUND(agent_probability, 2)         AS agent_probability,
  ROUND(urgency_score, 2)             AS urgency_score,
  CASE WHEN urgency_score >= 1.5 THEN '直ちに' WHEN urgency_score >= 0.5 THEN '当日中' ELSE '後日でよい' END AS urgency_band,
  urgency_score >= 1.0 AND urgency_score < 1.5 AS near_threshold,   -- 閾値 1.5 の手前（自動で回すが、人が見ておく候補）
  ROUND(personal_info_probability, 2) AS personal_info_probability,
  route,
  DECODE(route, 'agent', 'エージェントが回答', 'clarify', '用件を確認', 'human_urgent', '直ちに有人対応',
         'procedure_desk', '手続きの窓口へ', 'other_desk', '他商品の窓口へ') AS route_label,
  -- ダッシュボードで「振り分け先 → 区分 → 照会」と掘り下げるためのキー（区分のキーは振り分け先ごとに一意にする）
  route || ':' || COALESCE(inquiry_type, 'none') AS route_type_key,
  inquiry_id::VARCHAR                           AS inquiry_key,
  'ID ' || inquiry_id                           AS inquiry_label
FROM b;
