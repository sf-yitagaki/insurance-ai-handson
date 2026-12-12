-- =====================================================================
-- Part 7 のツール（プロシージャ）
--   get_accident_dossier: 事故番号から、契約・資料の抽出結果・確認結果・作成済みの報告書を1つの JSON で返す
--                         （社内の事故担当者向けのエージェント accident_report_agent が使う）
-- notebooks/07_option_accident_report.ipynb がこのファイルを1つのセルにする
-- =====================================================================
CREATE OR REPLACE PROCEDURE tm_handson.app.get_accident_dossier(p_claim_id VARCHAR)
RETURNS VARIANT
LANGUAGE SQL
COMMENT = '事故番号から、契約・資料の抽出結果・確認結果・作成済みの報告書を返す（社内向け）'
EXECUTE AS OWNER
AS
$$
DECLARE
  v_result VARIANT;
BEGIN
  -- 資料のまとめ（7-5 のビュー）に、作成済みの報告書を足して返す（事故番号はバインド変数で渡す）
  SELECT OBJECT_INSERT(d.dossier, 'report', r.report_json)
    INTO :v_result
  FROM tm_handson.app.accident_dossiers d
  LEFT JOIN tm_handson.app.accident_reports r ON r.claim_id = d.claim_id
  WHERE d.claim_id = UPPER(TRIM(:p_claim_id));

  IF (v_result IS NULL) THEN
    RETURN OBJECT_CONSTRUCT('found', FALSE,
                            'message', '指定された事故番号の資料が見つかりません。事故番号（例: CL-2611-0001）を確認してください。');
  END IF;
  RETURN v_result;
END;
$$;
