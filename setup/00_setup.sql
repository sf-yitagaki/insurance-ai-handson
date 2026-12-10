-- =====================================================================
-- 東京海上 AI基盤ハンズオン（2026/12/15）Part 0 環境の準備
--   このファイル1つで環境を作る。AI 関数は呼ばない（約款の抽出などは、各 Part で自分で実行する）
--   作成するもの: ウェアハウス HANDSON_WH、DB TM_HANDSON（SHARED / CORE / KNOWLEDGE / APP / SALES）、
--                 Git 連携（API 統合・リポジトリのクローン）、ステージとファイル、約款の文書マスタ、演習用の架空データ
--   想定       : チャットで照会してくるのは代理店の担当者。このファイルを実行したユーザーを、
--                代理店 AG001（安心保険サービス）の担当者として登録する
--   実行ロール : ACCOUNTADMIN（ハンズオン用に配布されたアカウントを想定）
--   実行方法   : Snowsight の SQL ワークシートにこのファイルの内容を貼り付け、上から順にすべて実行する（Run all）
--   所要時間   : 1〜2分
--   元に戻す   : setup/99_cleanup.sql
-- =====================================================================
USE ROLE ACCOUNTADMIN;
ALTER ACCOUNT SET CORTEX_ENABLED_CROSS_REGION = 'ANY_REGION';

-- ---------------------------------------------------------------------
-- 1. ウェアハウス・DB・スキーマ
-- ---------------------------------------------------------------------
-- ウェアハウス（AI 関数は WH サイズで速くならないため XSMALL）
CREATE WAREHOUSE IF NOT EXISTS handson_wh
  WAREHOUSE_SIZE = 'XSMALL'
  AUTO_SUSPEND = 60
  AUTO_RESUME = TRUE
  INITIALLY_SUSPENDED = TRUE
  COMMENT = '東京海上 AI基盤ハンズオン用';
USE WAREHOUSE handson_wh;

CREATE DATABASE IF NOT EXISTS tm_handson COMMENT = '東京海上 AI基盤ハンズオン（架空データ）';
CREATE SCHEMA IF NOT EXISTS tm_handson.shared    COMMENT = '事前に用意した参照用のデータ（文書・抽出済みの結果・スキル）';
CREATE SCHEMA IF NOT EXISTS tm_handson.core      COMMENT = '代理店・顧客・契約・入金・事故・書類・問い合わせ（基幹システムから入ったデータの想定）';
CREATE SCHEMA IF NOT EXISTS tm_handson.knowledge COMMENT = '約款の差分・チャンク・検索サービス';
CREATE SCHEMA IF NOT EXISTS tm_handson.app       COMMENT = 'エージェントとツール（プロシージャ）';
CREATE SCHEMA IF NOT EXISTS tm_handson.sales     COMMENT = '代理店の契約実績（Part 8 の集計用）';

-- ---------------------------------------------------------------------
-- 2. GitHub のリポジトリを Snowflake から読めるようにする
--    API 統合は、ファイルのコピー（このファイルの 6.）と、Part 1 以降の Notebook を開く
--    ワークスペース（Projects » Workspaces » From Git repository）の両方で使う
-- ---------------------------------------------------------------------
-- 公開リポジトリの場合
CREATE API INTEGRATION IF NOT EXISTS tm_handson_git_api
  API_PROVIDER = git_https_api
  API_ALLOWED_PREFIXES = ('https://github.com/sf-yitagaki/')
  ENABLED = TRUE
  COMMENT = '東京海上 AI基盤ハンズオンのリポジトリ用';

-- プライベートリポジトリの場合は、個人用アクセストークンをシークレットにして、API 統合で許可する
-- CREATE SECRET IF NOT EXISTS tm_handson.shared.git_pat
--   TYPE = password USERNAME = '<github_user>' PASSWORD = '<personal_access_token>';
-- ALTER API INTEGRATION tm_handson_git_api SET ALLOWED_AUTHENTICATION_SECRETS = (tm_handson.shared.git_pat);

-- リポジトリのクローン（COPY FILES は、Git リポジトリのクローンから内部ステージへのコピーに対応している）
CREATE GIT REPOSITORY IF NOT EXISTS tm_handson.shared.handson_repo
  API_INTEGRATION = tm_handson_git_api
  ORIGIN = 'https://github.com/sf-yitagaki/insurance-ai-handson.git'
  -- プライベートリポジトリの場合は、上で作ったシークレットを指定する
  -- GIT_CREDENTIALS = tm_handson.shared.git_pat
  COMMENT = 'ハンズオンのリポジトリ（data/ のファイルをステージに置くために使う）';

-- 最新のコミットを取り込む（ファイルを差し替えたときは、ここと 6. を実行し直す）
ALTER GIT REPOSITORY tm_handson.shared.handson_repo FETCH;

-- ---------------------------------------------------------------------
-- 3. ステージとファイル形式（AI 関数で読むステージはサーバー側暗号化にする）
-- ---------------------------------------------------------------------
CREATE STAGE IF NOT EXISTS tm_handson.shared.docs
  DIRECTORY = (ENABLE = TRUE) ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
  COMMENT = '約款 PDF 4冊・海外旅行保険金請求書・事故写真';
CREATE STAGE IF NOT EXISTS tm_handson.shared.skills
  DIRECTORY = (ENABLE = TRUE) ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
  COMMENT = '用意してある SKILL.md';
CREATE STAGE IF NOT EXISTS tm_handson.shared.prebuilt
  DIRECTORY = (ENABLE = TRUE) ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
  COMMENT = '各 Part の抽出を省略したときの代わりの結果（data/prebuilt/*.json）';
CREATE STAGE IF NOT EXISTS tm_handson.app.skill_stage
  DIRECTORY = (ENABLE = TRUE) ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
  COMMENT = 'エージェントが読むスキル';
CREATE STAGE IF NOT EXISTS tm_handson.sales.context_docs
  DIRECTORY = (ENABLE = TRUE) ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
  COMMENT = '代理店の集計ルールの文書（Part 8 で Cortex Sense が読む）';

-- 代わりの結果（data/prebuilt/*.json は1行1 JSON）を読むファイル形式。
-- Part 0 では表にしない。各 Part で抽出を省略したときに、その場で読み込む
CREATE FILE FORMAT IF NOT EXISTS tm_handson.shared.jsonl TYPE = JSON;

-- エージェントの評価（Part 5-11 を SQL で実行する場合）の設定ファイル（YAML）を置くステージ。
-- EXECUTE_AI_EVALUATION は、区切り文字なしの CSV のファイル形式を持つステージから YAML を読む（公式 Cookbook）
CREATE FILE FORMAT IF NOT EXISTS tm_handson.app.eval_yaml_format
  TYPE = 'CSV' FIELD_DELIMITER = NONE RECORD_DELIMITER = '\n' SKIP_HEADER = 0
  FIELD_OPTIONALLY_ENCLOSED_BY = NONE ESCAPE_UNENCLOSED_FIELD = NONE;
CREATE STAGE IF NOT EXISTS tm_handson.app.eval_config
  FILE_FORMAT = tm_handson.app.eval_yaml_format
  COMMENT = 'エージェントの評価の設定ファイル（data/eval/*.yaml）';

-- ---------------------------------------------------------------------
-- 4. 約款の文書マスタ（非構造化データに「商品・版・適用期間」を持たせる）
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE tm_handson.shared.yakkan_documents (
  version_id      VARCHAR COMMENT '約款の版ID',
  product_code    VARCHAR COMMENT '商品コード',
  title           VARCHAR COMMENT '表紙の表題',
  effective_from  DATE    COMMENT 'この日以降に始期を迎える契約に適用',
  effective_to    DATE    COMMENT '次の版の適用開始日（この日を含まない）。NULL は現行版',
  doc_no          VARCHAR COMMENT 'フッターまたは表紙の文書番号',
  page_offset     INT     COMMENT '表記ページ = PDF ページ − page_offset',
  relative_path   VARCHAR COMMENT 'ステージ上のファイル'
) COMMENT = '約款の文書マスタ';

INSERT INTO tm_handson.shared.yakkan_documents VALUES
  ('ICHI_AUTO_2601', 'ICHINICHI_AUTO', '１日自動車保険 約款集（2026年1月1日以降始期用）',
   '2026-01-01', '2026-10-01', '0111-GJ02-10127-202508', 1, 'ichinichi_yakkan_260101.pdf'),
  ('ICHI_AUTO_2610', 'ICHINICHI_AUTO', '１日自動車保険 約款集（2026年10月1日以降始期用）',
   '2026-10-01', NULL, '0111-GJ02-10127-202605', 1, 'ichinichi_yakkan_261001.pdf'),
  ('OVERSEAS_2404', 'OVERSEAS_TRAVEL', '海外旅行保険普通保険約款および特約（2024年4月1日以降始期用）',
   '2024-04-01', '2026-07-01', '0703-GJ05-07414-202308', 2, 'overseas_yakkan_240401.pdf'),
  ('OVERSEAS_2607', 'OVERSEAS_TRAVEL', '海外旅行保険普通保険約款および特約（2026年7月1日以降始期用）',
   '2026-07-01', NULL, '0703-GJ05-07414-202512', 2, 'overseas_yakkan_260701.pdf');

-- ---------------------------------------------------------------------
-- 5. 演習用の架空データ（列名は英語、補償はあえてコード値で持つ）
-- 証券番号 9876543210 と請求書の内容は、公開されている請求書の記入例の値
-- ---------------------------------------------------------------------
-- 代理店と担当者。チャットで照会してくるのは代理店の担当者で、担当する代理店の契約だけを照会できる
CREATE OR REPLACE TABLE tm_handson.core.agencies (
  agency_code VARCHAR COMMENT '代理店コード',
  agency_name VARCHAR COMMENT '代理店名（架空）'
) COMMENT = '代理店（架空）';
CREATE OR REPLACE TABLE tm_handson.core.agency_users (
  user_name   VARCHAR COMMENT 'Snowflake のユーザー名（CURRENT_USER() と比べる）',
  agency_code VARCHAR COMMENT '所属する代理店',
  staff_name  VARCHAR COMMENT '担当者の表示名'
) COMMENT = '代理店の担当者（Snowflake のユーザーと代理店の対応）';

INSERT INTO tm_handson.core.agencies VALUES
  ('AG001', '安心保険サービス'),
  ('AG002', 'みなと保険企画');

-- このファイルを実行したユーザーを、AG001 の担当者にする（参加者ごとに自分のユーザーが入る）
INSERT INTO tm_handson.core.agency_users
SELECT CURRENT_USER(), 'AG001', '代理店 担当者';

CREATE OR REPLACE TABLE tm_handson.core.customers (
  customer_id VARCHAR, name_kanji VARCHAR, name_kana VARCHAR, birth_date DATE, prefecture VARCHAR
) COMMENT = '顧客（架空）';
CREATE OR REPLACE TABLE tm_handson.core.policies (
  policy_no VARCHAR, customer_id VARCHAR,
  agency_code VARCHAR COMMENT 'この契約を扱う代理店',
  product_code VARCHAR, product_name VARCHAR,
  coverage_start_ts TIMESTAMP_NTZ, coverage_end_ts TIMESTAMP_NTZ,
  borrowed_vehicle_no VARCHAR COMMENT '借用自動車の登録番号（架空。1日自動車保険のみ）',
  destination VARCHAR COMMENT '渡航先（海外旅行保険のみ）',
  policy_status VARCHAR
) COMMENT = '保険契約（架空）。1契約1行';
CREATE OR REPLACE TABLE tm_handson.core.coverage_codes (
  coverage_code VARCHAR, coverage_name VARCHAR, yakkan_section VARCHAR
) COMMENT = '補償コードと約款上の名称の対応';
CREATE OR REPLACE TABLE tm_handson.core.policy_coverages (
  policy_no VARCHAR, coverage_code VARCHAR
) COMMENT = '契約ごとの補償・特約';
CREATE OR REPLACE TABLE tm_handson.core.payments (
  payment_id VARCHAR, policy_no VARCHAR, payment_method VARCHAR, amount_yen NUMBER, paid_ts TIMESTAMP_NTZ
) COMMENT = '保険料の入金（架空）';
CREATE OR REPLACE TABLE tm_handson.core.claims (
  claim_id VARCHAR, policy_no VARCHAR, accident_ts TIMESTAMP_NTZ, accident_type VARCHAR,
  description VARCHAR, liability_status VARCHAR, claim_status VARCHAR
) COMMENT = '事故受付（架空）';
CREATE OR REPLACE TABLE tm_handson.core.claim_documents (
  claim_id      VARCHAR,
  policy_no     VARCHAR,
  doc_type      VARCHAR COMMENT '海外旅行保険金請求書 / 事故写真 など',
  relative_path VARCHAR COMMENT '共有ステージ @tm_handson.shared.docs 上のファイル',
  received_at   TIMESTAMP_NTZ
) COMMENT = '事故に紐づく提出書類（ファイルの場所とメタデータだけを持つ）';
CREATE OR REPLACE TABLE tm_handson.core.chat_inquiries (
  inquiry_id   INT,
  received_at  TIMESTAMP_NTZ,
  inquiry_text VARCHAR
) COMMENT = '代理店からチャットに届いた照会（架空）';

INSERT INTO tm_handson.core.customers VALUES
  ('C001', '安心 太郎', 'アンシン タロウ', '1986-04-10', '東京都'),
  ('C002', '東京 花子', 'トウキョウ ハナコ', '1990-07-07', '神奈川県'),
  ('C003', '港 次郎',   'ミナト ジロウ',   '1978-02-14', '神奈川県');

-- 4契約は AG001 の契約。A1D-261125-0001 は別の代理店（AG002）の契約で、AG001 の担当者は照会できない（Part 5 で試す）
INSERT INTO tm_handson.core.policies VALUES
  ('9876543210',      'C001', 'AG001', 'OVERSEAS_TRAVEL', '海外旅行保険', '2026-05-01 00:00', '2026-05-09 23:59', NULL, 'アメリカ合衆国（ニューヨーク）', '満了'),
  ('A1D-260814-0001', 'C001', 'AG001', 'ICHINICHI_AUTO',  '1日自動車保険', '2026-08-14 09:00', '2026-08-15 09:00', '（架空）品川000あ0001', NULL, '満了'),
  ('A1D-261103-0001', 'C001', 'AG001', 'ICHINICHI_AUTO',  '1日自動車保険', '2026-11-03 10:00', '2026-11-04 10:00', '（架空）品川000あ0002', NULL, '満了'),
  ('A1D-261120-0001', 'C002', 'AG001', 'ICHINICHI_AUTO',  '1日自動車保険', '2026-11-20 10:00', '2026-11-21 10:00', '（架空）横浜000い0003', NULL, '満了'),
  ('A1D-261125-0001', 'C003', 'AG002', 'ICHINICHI_AUTO',  '1日自動車保険', '2026-11-25 09:00', '2026-11-26 09:00', '（架空）横浜000う0004', NULL, '満了');

-- 補償コードは、あえて意味の分からない値にしておく（FCOV-A1 の例と同じ状況を再現）
INSERT INTO tm_handson.core.coverage_codes VALUES
  ('AC01', '対人賠償',                         '普通保険約款 賠償責任条項'),
  ('AC02', '対物賠償',                         '普通保険約款 賠償責任条項'),
  ('AC03', '対物超過修理費用補償特約',         '特約'),
  ('AC04', '法律相談費用補償特約',             '特約'),
  ('AC05', '弁護士費用等補償特約（自動車）',   '特約'),
  ('AC06', '搭乗者傷害特約（一時金払）',       '特約'),
  ('AC07', '自損事故傷害特約',                 '特約'),
  ('AC08', '借用自動車の復旧費用補償特約',     '特約'),
  ('OT01', '治療・救援費用',                   '治療・救援費用担保特約'),
  ('OT02', '携行品損害',                       '携行品損害担保特約'),
  ('OT03', '航空機寄託手荷物遅延等費用',       '航空機寄託手荷物遅延等費用担保特約'),
  ('OT04', '航空機遅延費用等',                 '航空機遅延費用等担保特約');

INSERT INTO tm_handson.core.policy_coverages
SELECT p.policy_no, c.coverage_code
FROM tm_handson.core.policies p
JOIN tm_handson.core.coverage_codes c
  ON (p.product_code = 'ICHINICHI_AUTO'  AND c.coverage_code IN ('AC01', 'AC02', 'AC04', 'AC05', 'AC06', 'AC07'))
  OR (p.product_code = 'OVERSEAS_TRAVEL' AND c.coverage_code IN ('OT01', 'OT02', 'OT03', 'OT04'));

INSERT INTO tm_handson.core.payments VALUES
  ('PM-0001', 'A1D-260814-0001', 'クレジットカード', 1000, '2026-08-14 08:50'),
  ('PM-0002', 'A1D-261103-0001', 'クレジットカード', 1000, '2026-11-03 09:40'),
  ('PM-0003', 'A1D-261120-0001', 'コンビニ払い',     1000, '2026-11-20 12:10'),  -- 事故より後の入金（演習用）
  ('PM-0004', '9876543210',      'クレジットカード', 3000, '2026-04-20 12:00');

INSERT INTO tm_handson.core.claims VALUES
  ('CL-2605-0001', '9876543210',      '2026-05-03 11:00', '傷害・携行品',   -- 現地時間（請求書の記載どおり）
   'ニューヨーク5番街で人とぶつかって転倒し右足首を捻挫。カメラを落として破損', '判定中', '書類受付'),
  ('CL-2611-0001', 'A1D-261103-0001', '2026-11-03 15:20', '被害事故',
   '交差点付近を走行中、センターラインをはみ出した対向車と接触し、車両の前部を損傷', '判定中', '受付'),
  ('CL-2611-0002', 'A1D-261120-0001', '2026-11-20 11:30', '対物事故',
   '駐車場から出る際に隣の車に接触', '判定中', '受付');

INSERT INTO tm_handson.core.claim_documents VALUES
  ('CL-2605-0001', '9876543210',      '海外旅行保険金請求書', 'overseas_claim_scan.pdf', '2026-12-14 18:30'),
  ('CL-2611-0001', 'A1D-261103-0001', '事故写真',             'accident_photo.jpg', '2026-11-03 17:05');

-- 代理店の担当者がチャットに送ってきた照会（お客様から受けた相談を、代理店が保険会社に照会する）
INSERT INTO tm_handson.core.chat_inquiries VALUES
  (1,  '2026-12-15 09:01', 'お客様から、地震による損害は火災保険で補償されるかと聞かれました。'),
  (2,  '2026-12-15 09:03', '借りた車を運転中に事故に遭ったら、弁護士への相談費用は出るか、お客様に聞かれています。'),
  (3,  '2026-12-15 09:05', '1日自動車保険は親の車にも使えるか、お客様に説明したいです。'),
  (4,  '2026-12-15 09:10', '安心様が11月3日に友人の車を借りて1日自動車保険に入り、その日に対向車にぶつけられました。行政書士さんに相談したいそうですが、費用は対象ですか？'),
  (5,  '2026-12-15 09:12', '安心様の11月3日の事故の写真を、こちらから送りました。届いていますか？'),
  (6,  '2026-12-15 09:15', 'お客様が引っ越したので、住所を変更したいそうです。'),
  (7,  '2026-12-15 09:18', 'お客様から、先週の事故の保険金はいつ振り込まれるのかと強い苦情が来ています。担当の方から連絡がないそうです。'),
  (8,  '2026-12-15 09:22', '証券番号A1D-261120-0001の東京花子様の件で、至急折り返しがほしいとのことです。お客様の電話番号は090-1111-2222です。'),
  (9,  '2026-12-15 09:25', 'お客様から今電話があり、駐車場で事故を起こして相手の方がけがをしているそうです。どうすればいいですか？'),
  (10, '2026-12-15 09:30', 'お客様の保険のことで相談したいです。'),
  (11, '2026-12-15 09:32', '1日自動車保険は何時から補償が始まるか、お客様に説明したいです。'),
  (12, '2026-12-15 09:35', '安心様がニューヨークでけがをした件の請求書を送りました。不備はありませんか？証券番号は9876543210です。'),
  (13, '2026-12-15 09:40', '証券番号9876543210の安心様から、5月のニューヨーク旅行でスマートフォンも壊れていたら携行品の保険で出たか、来年の旅行でも同じかと聞かれました。'),
  (14, '2026-12-15 09:45', '海外旅行中にスマートフォンが壊れたら、携行品の補償の対象になりますか？');

-- 振り分けの記録用（Part 5）。問い合わせの原文は個人情報を含み得るため保存しない
CREATE TABLE IF NOT EXISTS tm_handson.app.inquiry_route_log (
  logged_at     TIMESTAMP_NTZ,
  inquiry_type  VARCHAR,
  confidence    FLOAT,
  urgency_score FLOAT,
  route         VARCHAR
);

-- ---------------------------------------------------------------------
-- 5b. Part 8 で集計する代理店の契約実績（架空。式で作るので、何度実行しても同じ値になる）
--     契約 100件（AG001 80件・AG002 20件）＋ テスト契約 5件、事故 25件
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE tm_handson.sales.contracts (
  contract_no   VARCHAR COMMENT '契約番号',
  agency_code   VARCHAR COMMENT '代理店コード',
  product_code  VARCHAR COMMENT '商品コード（ICHINICHI_AUTO / OVERSEAS_TRAVEL）',
  product_name  VARCHAR COMMENT '商品名',
  contract_type VARCHAR COMMENT '新規 / 継続',
  start_date    DATE    COMMENT '保険期間の始期日',
  end_date      DATE    COMMENT '保険期間の終期日',
  status        VARCHAR COMMENT '成立 / 解約',
  premium_yen   NUMBER  COMMENT '保険料（円）',
  refund_yen    NUMBER  COMMENT '解約返戻金（円）。解約でなければ 0'
) COMMENT = '代理店の契約（架空）。1契約1行';

INSERT INTO tm_handson.sales.contracts
WITH g AS (
  SELECT SEQ4() + 1 AS i FROM TABLE(GENERATOR(ROWCOUNT => 100))
), c AS (
  SELECT i,
         IFF(MOD(i, 4) = 0, 'OVERSEAS_TRAVEL', 'ICHINICHI_AUTO') AS product_code,
         DATEADD(day, MOD(i * 37, 270), '2026-04-01'::DATE)     AS start_date
  FROM g
)
SELECT
  IFF(product_code = 'OVERSEAS_TRAVEL', 'OT-', 'A1D-') || LPAD(i, 5, '0'),
  IFF(i <= 80, 'AG001', 'AG002'),
  product_code,
  IFF(product_code = 'OVERSEAS_TRAVEL', '海外旅行保険', '1日自動車保険'),
  IFF(MOD(i, 3) = 0, '継続', '新規'),
  start_date,
  IFF(product_code = 'OVERSEAS_TRAVEL', DATEADD(day, 3 + MOD(i, 10), start_date), DATEADD(day, 1, start_date)),
  IFF(product_code = 'OVERSEAS_TRAVEL' AND MOD(i, 12) = 4, '解約', '成立'),
  IFF(product_code = 'OVERSEAS_TRAVEL', 3000 + MOD(i, 7) * 1500, 500 + MOD(i, 4) * 500),
  IFF(product_code = 'OVERSEAS_TRAVEL' AND MOD(i, 12) = 4, (3000 + MOD(i, 7) * 1500) / 2, 0)
FROM c;

-- システムの動作確認で作った契約（番号が TST- で始まる）。集計では除く決まりは、集計ルールの文書にだけ書いてある
INSERT INTO tm_handson.sales.contracts VALUES
  ('TST-00001', 'AG001', 'ICHINICHI_AUTO', '1日自動車保険', '新規', '2026-11-02', '2026-11-03', '成立', 1000, 0),
  ('TST-00002', 'AG001', 'ICHINICHI_AUTO', '1日自動車保険', '新規', '2026-11-09', '2026-11-10', '成立', 1000, 0),
  ('TST-00003', 'AG001', 'ICHINICHI_AUTO', '1日自動車保険', '新規', '2026-11-16', '2026-11-17', '成立', 1000, 0),
  ('TST-00004', 'AG001', 'ICHINICHI_AUTO', '1日自動車保険', '新規', '2026-11-23', '2026-11-24', '成立', 1000, 0),
  ('TST-00005', 'AG001', 'ICHINICHI_AUTO', '1日自動車保険', '新規', '2026-11-30', '2026-12-01', '成立', 1000, 0);

CREATE OR REPLACE TABLE tm_handson.sales.claims (
  claim_no      VARCHAR COMMENT '事故番号',
  contract_no   VARCHAR COMMENT '契約番号',
  agency_code   VARCHAR COMMENT '代理店コード',
  accident_date DATE    COMMENT '事故日',
  claim_status  VARCHAR COMMENT '対応中 / 支払済 / 取下げ',
  paid_yen      NUMBER  COMMENT '支払った保険金（円）'
) COMMENT = '代理店の契約の事故（架空）。1事故1行';

-- 5件に1件の契約で事故。取下げは1日自動車保険だけにある
INSERT INTO tm_handson.sales.claims
SELECT 'CLS-' || LPAD(ROW_NUMBER() OVER (ORDER BY c.contract_no), 4, '0'),
       c.contract_no, c.agency_code, c.start_date,
       CASE WHEN c.product_code = 'ICHINICHI_AUTO' AND MOD(TRY_TO_NUMBER(RIGHT(c.contract_no, 5)), 15) = 0 THEN '取下げ'
            WHEN MOD(TRY_TO_NUMBER(RIGHT(c.contract_no, 5)), 2) = 0 THEN '支払済'
            ELSE '対応中' END,
       IFF(MOD(TRY_TO_NUMBER(RIGHT(c.contract_no, 5)), 2) = 0
           AND NOT (c.product_code = 'ICHINICHI_AUTO' AND MOD(TRY_TO_NUMBER(RIGHT(c.contract_no, 5)), 15) = 0),
           IFF(c.product_code = 'OVERSEAS_TRAVEL', 20000, 15000), 0)
FROM tm_handson.sales.contracts c
WHERE c.contract_no NOT LIKE 'TST-%'
  AND MOD(TRY_TO_NUMBER(RIGHT(c.contract_no, 5)), 5) = 0
UNION ALL
SELECT 'CLS-T001', 'TST-00002', 'AG001', '2026-11-09', '対応中', 0
UNION ALL
SELECT 'CLS-T002', 'TST-00004', 'AG001', '2026-11-23', '対応中', 0;

-- ---------------------------------------------------------------------
-- 5c. 代理店の担当者には、自分の代理店の契約だけを見せる（行アクセスポリシー）
--     CURRENT_USER() は、所有者権限のプロシージャやエージェントのツールから呼ばれても、呼び出したユーザーを返す
--     （2026-12-09 に検証用アカウントで確認）。ACCOUNTADMIN でも、担当していない代理店の行は見えない
-- ---------------------------------------------------------------------
-- 表に付いているポリシーは置き換えられないため、IF NOT EXISTS にする（このファイルを実行し直しても止まらない）
CREATE ROW ACCESS POLICY IF NOT EXISTS tm_handson.core.agency_row_policy
  AS (p_agency_code VARCHAR) RETURNS BOOLEAN ->
  EXISTS (SELECT 1 FROM tm_handson.core.agency_users u
          WHERE u.user_name = CURRENT_USER() AND u.agency_code = p_agency_code)
  COMMENT = 'ログインユーザーの代理店の行だけを見せる';

ALTER TABLE tm_handson.core.policies  ADD ROW ACCESS POLICY tm_handson.core.agency_row_policy ON (agency_code);
ALTER TABLE tm_handson.sales.contracts ADD ROW ACCESS POLICY tm_handson.core.agency_row_policy ON (agency_code);
ALTER TABLE tm_handson.sales.claims    ADD ROW ACCESS POLICY tm_handson.core.agency_row_policy ON (agency_code);

-- ---------------------------------------------------------------------
-- 6. リポジトリの data/ のファイルをステージにコピーする（同じ名前のファイルは上書きされる）
--     約款 PDF 4冊・請求書・事故写真・事故の資料・統合レポートの抜粋 → @tm_handson.shared.docs
--     スキル（SKILL.md など）                                          → @tm_handson.shared.skills
--     エージェントの評価の設定ファイル（YAML）                         → @tm_handson.app.eval_config
--     各 Part の抽出を省略したときの代わりの結果（JSON）               → @tm_handson.shared.prebuilt
-- ---------------------------------------------------------------------
COPY FILES INTO @tm_handson.shared.docs
  FROM @tm_handson.shared.handson_repo/branches/main/data/docs/;

COPY FILES INTO @tm_handson.shared.skills/individual-policy-inquiry/
  FROM @tm_handson.shared.handson_repo/branches/main/data/skills/individual-policy-inquiry/;

COPY FILES INTO @tm_handson.shared.skills/accident-report-deck/
  FROM @tm_handson.shared.handson_repo/branches/main/data/skills/accident-report-deck/;

COPY FILES INTO @tm_handson.app.eval_config
  FROM @tm_handson.shared.handson_repo/branches/main/data/eval/;

COPY FILES INTO @tm_handson.shared.prebuilt
  FROM @tm_handson.shared.handson_repo/branches/main/data/prebuilt/;

COPY FILES INTO @tm_handson.sales.context_docs
  FROM @tm_handson.shared.handson_repo/branches/main/data/context/;

-- ディレクトリテーブルを更新する（AI 関数や DIRECTORY() からファイルが見えるようにする）
ALTER STAGE tm_handson.shared.docs REFRESH;
ALTER STAGE tm_handson.shared.skills REFRESH;
ALTER STAGE tm_handson.shared.prebuilt REFRESH;
ALTER STAGE tm_handson.sales.context_docs REFRESH;

-- ---------------------------------------------------------------------
-- 7. 環境を確認する
--   期待結果: policies 4（AG002 の1件は行アクセスポリシーで見えない）、chat_inquiries 14、yakkan_documents 4、
--             sales_contracts 85（AG001 の80件とテスト契約5件）、
--             docs 12（約款4冊、請求書2種、事故写真、統合レポートの抜粋、Part 7 の事故の資料4点）、
--             skills 4（individual-policy-inquiry の SKILL.md、accident-report-deck の3ファイル）、
--             prebuilt 6、context_docs 1（集計ルールの文書）、eval_config 3（Part 5 の2つと Part 8 の1つ）
-- ---------------------------------------------------------------------
LIST @tm_handson.app.eval_config;
SET eval_files = (SELECT COUNT(*) FROM TABLE(RESULT_SCAN(LAST_QUERY_ID())));

SELECT 'policies' AS item, COUNT(*) AS cnt FROM tm_handson.core.policies
UNION ALL SELECT 'chat_inquiries', COUNT(*) FROM tm_handson.core.chat_inquiries
UNION ALL SELECT 'yakkan_documents', COUNT(*) FROM tm_handson.shared.yakkan_documents
UNION ALL SELECT 'sales_contracts', COUNT(*) FROM tm_handson.sales.contracts
UNION ALL SELECT 'docs', COUNT(*) FROM DIRECTORY(@tm_handson.shared.docs)
UNION ALL SELECT 'skills', COUNT(*) FROM DIRECTORY(@tm_handson.shared.skills)
UNION ALL SELECT 'prebuilt', COUNT(*) FROM DIRECTORY(@tm_handson.shared.prebuilt)
UNION ALL SELECT 'context_docs', COUNT(*) FROM DIRECTORY(@tm_handson.sales.context_docs)
UNION ALL SELECT 'eval_config', $eval_files;

-- ---------------------------------------------------------------------
-- この後、Part 1 以降の Notebook を開くワークスペースを Snowsight で作る
--   1. Projects » Workspaces » ワークスペース名の横の「+」 » From Git repository
--   2. Repository URL: https://github.com/sf-yitagaki/insurance-ai-handson
--   3. API Integration: TM_HANDSON_GIT_API、認証は Public repository（または Personal access token）
--   4. 作成したワークスペースで notebooks/01_part1_route.ipynb から順に開く
-- ---------------------------------------------------------------------
