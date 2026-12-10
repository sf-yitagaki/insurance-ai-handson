-- =====================================================================
-- ハンズオン環境の片付け（元に戻す）
--   影響: DB TM_HANDSON（中のテーブル・ステージ・検索サービス・エージェント・MCP Server・ネットワークルールすべて）、
--         ウェアハウス HANDSON_WH、CoWork から追加したエージェントの登録、
--         Part 6（オプション）のサービスユーザー TM_HANDSON_MCP_SVC・ネットワークポリシー・外部アクセス統合・ロール、
--         Part 8 の Cortex Sense のコンテキスト AGENCY_SALES_CONTEXT（記録した訂正も消える）と、Business Ontology のドメイン agency_sales（用語3つ）
--   DROP DATABASE は Time Travel の保持期間内なら UNDROP DATABASE tm_handson で戻せる。Cortex Sense のコンテキストと Business Ontology の用語は戻せない
--   Business Ontology のドメイン（auto_inquiry / handson_sandbox。講師が tools/business_ontology.py で作ったもの）は、作成したロールで別途消す
--   Part 6 の外部アクセス統合は、Notebook のサービスから外してから消す
--   Part 6 の経路 B を試した場合は、先に Snowsight の AI Gateway » MCP & Tools で Snowflake サーバーを Disable にする
-- =====================================================================
USE ROLE ACCOUNTADMIN;

-- CoWork から外す（Part 5-7・7-7 で追加したもの）。追加していない場合は何もしない
EXECUTE IMMEDIATE $$
BEGIN
  ALTER SNOWFLAKE INTELLIGENCE SNOWFLAKE_INTELLIGENCE_OBJECT_DEFAULT DROP AGENT tm_handson.app.policy_inquiry_agent;
  RETURN 'policy_inquiry_agent を CoWork から外しました';
EXCEPTION
  WHEN OTHER THEN RETURN 'policy_inquiry_agent は CoWork に登録されていません';
END;
$$;
EXECUTE IMMEDIATE $$
BEGIN
  ALTER SNOWFLAKE INTELLIGENCE SNOWFLAKE_INTELLIGENCE_OBJECT_DEFAULT DROP AGENT tm_handson.app.accident_report_agent;
  RETURN 'accident_report_agent を CoWork から外しました';
EXCEPTION
  WHEN OTHER THEN RETURN 'accident_report_agent は CoWork に登録されていません';
END;
$$;

-- Part 6（オプション）: ユーザー → ネットワークポリシー → 外部アクセス統合 の順に消す（ネットワークルールは DB と一緒に消える）
DROP USER IF EXISTS tm_handson_mcp_svc;
DROP SECURITY INTEGRATION IF EXISTS tm_handson_tools_oauth;
DROP NETWORK POLICY IF EXISTS tm_handson_mcp_svc_policy;
DROP EXTERNAL ACCESS INTEGRATION IF EXISTS tm_handson_self_api_eai;
DROP ROLE IF EXISTS tm_handson_mcp_client;

-- Part 8: Cortex Sense のコンテキストを消す（DB を消す前に。作っていない場合は NotFound が返るだけ）
SELECT TRY_PARSE_JSON(SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER(
  '{"action":"delete-context","parameters":{"name":"AGENCY_SALES_CONTEXT","database_name":"TM_HANDSON","schema_name":"SALES"}}'
)) AS delete_context;

-- Part 8: Business Ontology の用語3つを消してから、ドメインを消す（ドメインは空でないと消せない。作っていない場合は error が返るだけ）
--   名前は「ドメイン名.用語」で指定し、ほかのドメインの同じ名前の用語を消さないようにする
SELECT SYSTEM$DELETE_ONTOLOGY_TERM('agency_sales.ちょいのり保険') AS delete_term_1;
SELECT SYSTEM$DELETE_ONTOLOGY_TERM('agency_sales.挙績') AS delete_term_2;
SELECT SYSTEM$DELETE_ONTOLOGY_TERM('agency_sales.損害率') AS delete_term_3;
SELECT SYSTEM$DELETE_ONTOLOGY_DOMAIN('agency_sales') AS delete_domain;

DROP DATABASE IF EXISTS tm_handson;
DROP WAREHOUSE IF EXISTS handson_wh;
