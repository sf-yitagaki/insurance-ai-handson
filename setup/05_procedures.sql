-- =====================================================================
-- Part 5 のツール（プロシージャ）3つ
--   route_inquiry      : Snowflake Decision で区分・緊急度を判定し、振り分け先を返す（Part 1 の criteria と閾値）
--   get_policy_detail  : ログインした代理店の担当契約のときだけ、その契約の照会結果を返す
--   get_yakkan_versions: 商品と始期日から、約款の版の一覧・適用される版・確定済みの改定箇所を返す
-- notebooks/05_part5_agent.ipynb が区切り行（@@SPLIT@@）ごとに1つのセルにする
-- =====================================================================
-- @@SPLIT@@
CREATE OR REPLACE PROCEDURE tm_handson.app.route_inquiry(p_text VARCHAR)
RETURNS VARIANT
LANGUAGE SQL
COMMENT = '問い合わせ文を Snowflake Decision で分類し、区分・緊急度・振り分け先を返す'
EXECUTE AS OWNER
AS
$$
DECLARE
  v_r     VARIANT;
  v_type  VARCHAR;
  v_conf  FLOAT;
  v_agent FLOAT;
  v_urg   FLOAT;
  v_route VARCHAR;
BEGIN
  -- Part 1 で決めた criteria で判定する（問い合わせ文はバインド変数で渡す）
  SELECT PARSE_JSON(AI_COMPLETE(
           model  => 'snowflake-decision',
           prompt => TO_JSON(OBJECT_CONSTRUCT(
             'state', :p_text,
             'questions', {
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
               },
               'urgency': {
                 'type': 'score',
                 'instructions': 'お客様への対応の緊急度（代理店がお客様から受けた連絡も含む）',
                 'criteria': ['後日の回答でよい', '当日中に回答が必要',
                              '直ちに人が対応する必要がある（事故の直後、けが人がいる、強い不満がある）']
               }
             }
           ))
         ))
    INTO :v_r;

  v_type  := v_r:answers:inquiry_type:choice::VARCHAR;
  v_conf  := v_r:answers:inquiry_type:confidence::FLOAT;
  v_agent := v_r:answers:inquiry_type:probabilities:general::FLOAT
           + v_r:answers:inquiry_type:probabilities:individual::FLOAT;
  v_urg   := v_r:answers:urgency:score::FLOAT;

  -- Part 1 で決めた閾値で振り分ける（判定できなければ自動回答しない）
  v_route := CASE
               WHEN v_type IS NULL OR v_agent IS NULL OR v_urg IS NULL THEN 'clarify'
               WHEN v_urg >= 1.5                 THEN 'human_urgent'
               WHEN v_type = 'out_of_scope'      THEN 'other_desk'
               WHEN v_type = 'procedure'         THEN 'procedure_desk'
               WHEN v_agent < 0.6                THEN 'clarify'
               ELSE 'agent'
             END;

  INSERT INTO tm_handson.app.inquiry_route_log
    VALUES (CURRENT_TIMESTAMP()::TIMESTAMP_NTZ, :v_type, :v_conf, :v_urg, :v_route);

  RETURN OBJECT_CONSTRUCT('inquiry_type', v_type, 'confidence', v_conf,
                          'agent_probability', v_agent, 'urgency_score', v_urg, 'route', v_route);
END;
$$;

-- @@SPLIT@@
CREATE OR REPLACE PROCEDURE tm_handson.app.get_policy_detail(
  p_policy_no  VARCHAR
)
RETURNS VARIANT
LANGUAGE SQL
COMMENT = 'ログインした代理店の担当契約のときだけ、その契約の照会結果を返す'
EXECUTE AS OWNER
AS
$$
DECLARE
  v_match  INTEGER DEFAULT 0;
  v_no     VARCHAR;
  v_result VARIANT;
BEGIN
  v_no := TRIM(:p_policy_no);

  -- 担当代理店の確認。POLICIES の行アクセスポリシーが、ログインユーザー（CURRENT_USER()）の代理店の契約だけを見せる。
  -- 担当外の契約と存在しない契約は区別しない（他の代理店の契約があるかどうかも教えない）
  SELECT COUNT(*) INTO :v_match
  FROM tm_handson.core.policies p
  WHERE p.policy_no = :v_no;

  IF (v_match = 0) THEN
    RETURN OBJECT_CONSTRUCT('authorized', FALSE,
                            'message', '担当代理店の契約として見つかりませんでした。証券番号をご確認ください。担当外の契約は照会できません。');
  END IF;

  -- 照会結果（コードではなく名称を返す。続く SQL も POLICIES と同じ証券番号だけを読む）
  WITH cov AS (
    SELECT ARRAY_AGG(cc.coverage_name) AS v
    FROM tm_handson.core.policy_coverages pc
    JOIN tm_handson.core.coverage_codes cc ON cc.coverage_code = pc.coverage_code
    WHERE pc.policy_no = :v_no
  ), pay AS (
    SELECT ARRAY_AGG(OBJECT_CONSTRUCT('method', payment_method, 'paid_ts', paid_ts)) AS v
    FROM tm_handson.core.payments WHERE policy_no = :v_no
  ), clm AS (
    SELECT ARRAY_AGG(OBJECT_CONSTRUCT('claim_id', claim_id, 'accident_ts', accident_ts,
                                      'accident_type', accident_type, 'description', description,
                                      'claim_status', claim_status)) AS v
    FROM tm_handson.core.claims WHERE policy_no = :v_no
  ), docs AS (
    SELECT ARRAY_AGG(OBJECT_CONSTRUCT('claim_id', claim_id, 'doc_type', doc_type,
                                      'received_at', received_at)) AS v
    FROM tm_handson.core.claim_documents WHERE policy_no = :v_no
  ), chk AS (
    SELECT ARRAY_AGG(OBJECT_CONSTRUCT('claim_id', k.claim_id, 'doc_type', k.doc_type,
                                      'check_item', k.check_item, 'result', k.result,
                                      'needs_review', k.needs_review)) AS v
    FROM tm_handson.core.claim_doc_checks k
    JOIN tm_handson.core.claims c2 ON c2.claim_id = k.claim_id
    WHERE c2.policy_no = :v_no
  )
  SELECT OBJECT_CONSTRUCT(
      'authorized', TRUE,
      'policy_no', p.policy_no,
      'policyholder', c.name_kanji,
      'agency_name', a.agency_name,
      'product_name', p.product_name,
      'product_code', p.product_code,
      'destination', p.destination,
      'coverage_start', p.coverage_start_ts,
      'coverage_end', p.coverage_end_ts,
      'yakkan_version_id', y.yakkan_version_id,
      'yakkan_title', y.yakkan_title,
      'coverages', cov.v,
      'payments', pay.v,
      'claims', clm.v,
      'documents', docs.v,
      'document_checks', chk.v)
    INTO :v_result
  FROM tm_handson.core.policies p
  JOIN tm_handson.core.customers c ON c.customer_id = p.customer_id
  JOIN tm_handson.core.agencies a ON a.agency_code = p.agency_code
  LEFT JOIN tm_handson.core.policy_yakkan y ON y.policy_no = p.policy_no
  CROSS JOIN cov CROSS JOIN pay CROSS JOIN clm CROSS JOIN docs CROSS JOIN chk
  WHERE p.policy_no = :v_no;

  RETURN v_result;
END;
$$;

-- @@SPLIT@@
CREATE OR REPLACE PROCEDURE tm_handson.app.get_yakkan_versions(p_product_code VARCHAR, p_start_date VARCHAR)
RETURNS VARIANT
LANGUAGE SQL
COMMENT = '商品の約款の版の一覧（適用期間）と、始期日に適用される版、版の間の改定箇所を返す'
EXECUTE AS OWNER
AS
$$
DECLARE
  v_result VARIANT;
BEGIN
  WITH app AS (
    -- 始期日が空・日付でない場合は NULL（エージェントはすべての版を見て答える）
    SELECT MAX(d.version_id) AS v
    FROM tm_handson.shared.yakkan_documents d
    WHERE d.product_code = UPPER(:p_product_code)
      AND TRY_TO_DATE(:p_start_date) >= d.effective_from
      AND (d.effective_to IS NULL OR TRY_TO_DATE(:p_start_date) < d.effective_to)
  ), ver AS (
    SELECT ARRAY_AGG(OBJECT_CONSTRUCT_KEEP_NULL(
             'version_id', d.version_id, 'title', d.title,
             'effective_from', d.effective_from, 'effective_to', d.effective_to))
           WITHIN GROUP (ORDER BY d.effective_from) AS v
    FROM tm_handson.shared.yakkan_documents d
    WHERE d.product_code = UPPER(:p_product_code)
  ), chg AS (
    SELECT ARRAY_AGG(OBJECT_CONSTRUCT(
             'old_version', c.old_version, 'new_version', c.new_version,
             'pdf_page', c.pdf_page, 'summary', c.change_summary))
           WITHIN GROUP (ORDER BY c.pdf_page) AS v
    FROM tm_handson.knowledge.yakkan_changes c
    WHERE c.product_code = UPPER(:p_product_code)
      AND c.confirmed   -- 人が原本で確かめた改定だけを返す
  )
  SELECT OBJECT_CONSTRUCT_KEEP_NULL(   -- NULL の値もキーごと残す（版が決まらないことをエージェントに伝える）
      'product_code', UPPER(:p_product_code),
      'start_date', TRY_TO_DATE(:p_start_date),
      'applicable_version_id', app.v,
      'versions', ver.v,
      'changes', chg.v)
    INTO :v_result
  FROM app CROSS JOIN ver CROSS JOIN chg;
  RETURN v_result;
END;
$$;

