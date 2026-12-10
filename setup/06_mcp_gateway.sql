-- =====================================================================
-- オプション Part 6: Cortex AI Gateway と Snowflake-managed MCP Server
--   作成するもの:
--     MCP サーバー       TM_HANDSON.APP.POLICY_INQUIRY_MCP（Part 5 のエージェントを 1 つのツールとして公開）
--     ロール             TM_HANDSON_MCP_CLIENT（MCP クライアント用の最小権限）
--     サービスユーザー   TM_HANDSON_MCP_SVC（TYPE = SERVICE、キーペア認証。公開鍵は Notebook の 6-4 で設定）
--     ネットワークルール TM_HANDSON.APP.SELF_API_RULE と EAI TM_HANDSON_SELF_API_EAI
--                        （Notebook のコンテナから自アカウントの REST API にだけ出られるようにする）
--     （アカウントにネットワークポリシーがある場合だけ）ネットワークルール TM_HANDSON.APP.MCP_SVC_INGRESS_RULE と
--                        ネットワークポリシー TM_HANDSON_MCP_SVC_POLICY（サービスユーザー専用）
--     （経路 B の画面操作だけで使う）OAuth のセキュリティ統合 TM_HANDSON_TOOLS_OAUTH（5 節。Notebook では実行しない）
--   前提: Part 0〜5 を実行済み。ACCOUNTADMIN。AWS の商用リージョン（AI Gateway はプレビュー）
--   元に戻す: このファイル末尾の「片付け」、または setup/99_cleanup.sql
-- =====================================================================
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE handson_wh;

-- @@SPLIT@@
-- ---------------------------------------------------------------------
-- 1. MCP サーバー（Part 5 のエージェントだけを公開する）
--    SQL 実行ツールは載せない（エージェントの担当代理店の確認や版の絞り込みを迂回できてしまうため）
-- ---------------------------------------------------------------------
CREATE OR REPLACE MCP SERVER tm_handson.app.policy_inquiry_mcp
  FROM SPECIFICATION $$
  tools:
    - title: "代理店照会サポート"
      name: "policy_inquiry_agent"
      type: "CORTEX_AGENT_RUN"
      identifier: "TM_HANDSON.APP.POLICY_INQUIRY_AGENT"
      description: "1日自動車保険と海外旅行保険について、代理店の担当者からの照会に答える。個別の契約は、呼び出したユーザーの代理店が担当する契約だけを証券番号で照会し、約款は契約の商品と始期日に合う版で引用する。保険の照会以外には使わない。"
      annotations:
        readOnlyHint: false
        destructiveHint: false
        idempotentHint: false
        openWorldHint: false
  $$;

DESCRIBE MCP SERVER tm_handson.app.policy_inquiry_mcp;

-- @@SPLIT@@
-- ---------------------------------------------------------------------
-- 2. MCP クライアント用のロールとサービスユーザー
--    CREATE OR REPLACE MCP SERVER は付与を消すため、付与は毎回このあとに行う
-- ---------------------------------------------------------------------
CREATE ROLE IF NOT EXISTS tm_handson_mcp_client
  COMMENT = 'ハンズオン Part 6: MCP クライアント（Notebook）がエージェントを呼ぶための最小権限';
GRANT ROLE tm_handson_mcp_client TO ROLE ACCOUNTADMIN;

GRANT DATABASE ROLE SNOWFLAKE.CORTEX_USER TO ROLE tm_handson_mcp_client;
GRANT USAGE ON AI GATEWAY SNOWFLAKE        TO ROLE tm_handson_mcp_client;
GRANT USAGE ON WAREHOUSE handson_wh        TO ROLE tm_handson_mcp_client;
GRANT USAGE ON DATABASE tm_handson         TO ROLE tm_handson_mcp_client;
GRANT USAGE ON SCHEMA tm_handson.app       TO ROLE tm_handson_mcp_client;
GRANT USAGE ON SCHEMA tm_handson.knowledge TO ROLE tm_handson_mcp_client;

-- エージェントと、エージェントが使うツール（プロシージャは所有者権限で動くため、表への権限は付けない）
GRANT USAGE ON MCP SERVER tm_handson.app.policy_inquiry_mcp                     TO ROLE tm_handson_mcp_client;
GRANT USAGE ON AGENT tm_handson.app.policy_inquiry_agent                        TO ROLE tm_handson_mcp_client;
GRANT USAGE ON PROCEDURE tm_handson.app.route_inquiry(VARCHAR)                  TO ROLE tm_handson_mcp_client;
GRANT USAGE ON PROCEDURE tm_handson.app.get_policy_detail(VARCHAR)              TO ROLE tm_handson_mcp_client;
GRANT USAGE ON PROCEDURE tm_handson.app.get_yakkan_versions(VARCHAR, VARCHAR)   TO ROLE tm_handson_mcp_client;
GRANT USAGE ON CORTEX SEARCH SERVICE tm_handson.knowledge.yakkan_search         TO ROLE tm_handson_mcp_client;
GRANT READ ON STAGE tm_handson.app.skill_stage                                  TO ROLE tm_handson_mcp_client;

-- サービスユーザー（パスワードなし。キーペアの公開鍵は Notebook の 6-4 で設定する）
--   MCP のセッションは既定のロールとウェアハウスがないと初期化に失敗する
CREATE USER IF NOT EXISTS tm_handson_mcp_svc
  TYPE = SERVICE
  DEFAULT_ROLE = tm_handson_mcp_client
  DEFAULT_WAREHOUSE = handson_wh
  COMMENT = 'ハンズオン Part 6: Notebook から AI Gateway と MCP Server を呼ぶサービスユーザー';
GRANT ROLE tm_handson_mcp_client TO USER tm_handson_mcp_svc;

-- 外部アプリを「代理店システム」に見立て、サービスユーザーを AG001 の担当者として登録する
--   契約の表の行アクセスポリシーは CURRENT_USER() で代理店を決めるため、登録しないと契約が1件も見えない
MERGE INTO tm_handson.core.agency_users t
USING (SELECT 'TM_HANDSON_MCP_SVC' AS user_name, 'AG001' AS agency_code, '代理店システム（連携用）' AS staff_name) s
  ON t.user_name = s.user_name
WHEN NOT MATCHED THEN INSERT (user_name, agency_code, staff_name) VALUES (s.user_name, s.agency_code, s.staff_name);

SHOW GRANTS TO ROLE tm_handson_mcp_client;

-- @@SPLIT@@
-- ---------------------------------------------------------------------
-- 3. Notebook のコンテナから自アカウントの REST API に出るための外部アクセス
--    ホスト名はアカウント名の _ を - に置き換えた形を使う（MCP クライアントは _ を含むホストで失敗する）
-- ---------------------------------------------------------------------
EXECUTE IMMEDIATE $$
DECLARE
  host VARCHAR DEFAULT LOWER(CURRENT_ORGANIZATION_NAME() || '-' || REPLACE(CURRENT_ACCOUNT_NAME(), '_', '-'))
                       || '.snowflakecomputing.com';
BEGIN
  -- IF NOT EXISTS: 実行中の Notebook に付けた EAI を、やり直しで置き換えないようにする
  EXECUTE IMMEDIATE 'CREATE NETWORK RULE IF NOT EXISTS tm_handson.app.self_api_rule '
                 || 'MODE = EGRESS TYPE = HOST_PORT VALUE_LIST = (''' || host || ':443'') '
                 || 'COMMENT = ''ハンズオン Part 6: 自アカウントの REST API（AI Gateway・MCP Server）だけを許可''';
  RETURN host;
END;
$$;

CREATE EXTERNAL ACCESS INTEGRATION IF NOT EXISTS tm_handson_self_api_eai
  ALLOWED_NETWORK_RULES = (tm_handson.app.self_api_rule)
  ENABLED = TRUE
  COMMENT = 'ハンズオン Part 6: Notebook から自アカウントの AI Gateway と MCP Server を呼ぶ';

DESCRIBE NETWORK RULE tm_handson.app.self_api_rule;

-- @@SPLIT@@
-- ---------------------------------------------------------------------
-- 4. アカウントにネットワークポリシーがある場合だけ: サービスユーザー専用のネットワークポリシー
--    Notebook のコンテナからの要求は、Snowflake の送信元 IP（SYSTEM$GET_SNOWFLAKE_EGRESS_IP_RANGES）から届く。
--    アカウントのポリシーがこの範囲を許可していないと、認証が INCOMING_REQUEST_BLOCKED（390422）で拒否される。
--    ユーザー単位のポリシーは、そのユーザーについてだけアカウントのポリシーより優先される（他のユーザーは変わらない）
--    範囲には期限（expires）があるため、実行のたびに最新の範囲で更新する
-- ---------------------------------------------------------------------
EXECUTE IMMEDIATE $$
DECLARE
  account_policy VARCHAR;
  ranges VARCHAR;
BEGIN
  SHOW PARAMETERS LIKE 'NETWORK_POLICY' IN ACCOUNT;
  SELECT "value" INTO :account_policy FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
  IF (account_policy IS NULL OR account_policy = '') THEN
    RETURN 'アカウントにネットワークポリシーがないため、何もしません';
  END IF;
  SELECT LISTAGG('''' || f.value:"ipv4_prefix"::STRING || '''', ', ')
    INTO :ranges
    FROM TABLE(FLATTEN(PARSE_JSON(SYSTEM$GET_SNOWFLAKE_EGRESS_IP_RANGES()))) f;
  EXECUTE IMMEDIATE 'CREATE NETWORK RULE IF NOT EXISTS tm_handson.app.mcp_svc_ingress_rule '
                 || 'TYPE = IPV4 MODE = INGRESS VALUE_LIST = (' || ranges || ') '
                 || 'COMMENT = ''ハンズオン Part 6: Notebook のコンテナ（Snowflake の送信元 IP）からの認証だけを許可''';
  EXECUTE IMMEDIATE 'ALTER NETWORK RULE tm_handson.app.mcp_svc_ingress_rule SET VALUE_LIST = (' || ranges || ')';
  CREATE NETWORK POLICY IF NOT EXISTS tm_handson_mcp_svc_policy
    ALLOWED_NETWORK_RULE_LIST = ('tm_handson.app.mcp_svc_ingress_rule')
    COMMENT = 'ハンズオン Part 6: TM_HANDSON_MCP_SVC 専用';
  ALTER USER tm_handson_mcp_svc SET NETWORK_POLICY = tm_handson_mcp_svc_policy;
  RETURN 'TM_HANDSON_MCP_SVC にネットワークポリシーを設定しました: ' || ranges;
END;
$$;

-- @@SPLIT@@
-- ---------------------------------------------------------------------
-- 5. 経路 B（画面操作）: AI Gateway の Tools に Snowflake サーバーとして登録するための OAuth クライアント
--    2026-11-24 の検証で確認: policy_inquiry_agent（CORTEX_AGENT_RUN）も Tools 経由で tools/list に出て tools/call できた
--    手順（画面操作を含む。手順書の Part 6「経路 B」）:
--      a. この節を実行し、クライアント ID（DESC）とシークレット（SYSTEM$SHOW_OAUTH_CLIENT_SECRETS）を取り出す
--      b. Snowsight の AI Gateway » MCP & Tools で Snowflake サーバーを Enable
--         アカウント URL（_ は -）・TM_HANDSON・APP・POLICY_INQUIRY_MCP・クライアント ID・シークレット、
--         Scopes = refresh_token session:role:TM_HANDSON_MCP_CLIENT、Access = ロール TM_HANDSON_MCP_CLIENT
--      c. 有効にすると DB SNOWFLAKE$OPS ができるので、末尾の GRANT DATABASE ROLE を実行する
--      d. MCP Connections で Connect を押し、デモをする人が Snowflake にサインインする
--    OAuth は既定で ACCOUNTADMIN などを使えないため、デモをする人に TM_HANDSON_MCP_CLIENT を付けてそのロールで認可する
-- ---------------------------------------------------------------------
CREATE SECURITY INTEGRATION IF NOT EXISTS tm_handson_tools_oauth
  TYPE = OAUTH
  OAUTH_CLIENT = CUSTOM
  OAUTH_CLIENT_TYPE = 'CONFIDENTIAL'
  OAUTH_REDIRECT_URI = 'https://identity.snowflake.com/oauth2/callback'
  OAUTH_ISSUE_REFRESH_TOKENS = TRUE
  OAUTH_REFRESH_TOKEN_VALIDITY = 86400
  ENABLED = TRUE
  COMMENT = 'ハンズオン Part 6 経路 B: AI Gateway の Tools の Snowflake サーバー用';

-- デモをする人（この SQL を実行する人）に MCP クライアントのロールを付ける
EXECUTE IMMEDIATE $$
BEGIN
  EXECUTE IMMEDIATE 'GRANT ROLE tm_handson_mcp_client TO USER "' || CURRENT_USER() || '"';
  RETURN 'TM_HANDSON_MCP_CLIENT を ' || CURRENT_USER() || ' に付けました';
END;
$$;

DESC SECURITY INTEGRATION tm_handson_tools_oauth;   -- OAUTH_CLIENT_ID
-- SELECT PARSE_JSON(SYSTEM$SHOW_OAUTH_CLIENT_SECRETS('TM_HANDSON_TOOLS_OAUTH')):OAUTH_CLIENT_SECRET::STRING;

-- （Tools で Snowflake サーバーを有効にしたあとに実行）
-- GRANT DATABASE ROLE SNOWFLAKE$OPS."MCP$USER" TO ROLE tm_handson_mcp_client;

-- @@SPLIT@@
-- ---------------------------------------------------------------------
-- 片付け（Part 6 だけを元に戻すとき）
--   経路 B を試した場合は、先に Tools で Snowflake サーバーを Disable にする
-- ---------------------------------------------------------------------
-- DROP SECURITY INTEGRATION IF EXISTS tm_handson_tools_oauth;
-- DROP USER IF EXISTS tm_handson_mcp_svc;
-- DROP NETWORK POLICY IF EXISTS tm_handson_mcp_svc_policy;
-- DROP NETWORK RULE IF EXISTS tm_handson.app.mcp_svc_ingress_rule;
-- DROP EXTERNAL ACCESS INTEGRATION IF EXISTS tm_handson_self_api_eai;
-- DROP NETWORK RULE IF EXISTS tm_handson.app.self_api_rule;
-- DROP MCP SERVER IF EXISTS tm_handson.app.policy_inquiry_mcp;
-- DROP ROLE IF EXISTS tm_handson_mcp_client;
