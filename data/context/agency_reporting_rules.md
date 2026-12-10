# 代理店実績の集計ルール（営業推進部・架空）

この文書は、代理店の契約実績（TM_HANDSON.SALES の表）を集計するときの社内ルールです。
代理店向けの月次報告・成績表は、すべてこのルールで集計します。

## 1. テスト契約を除く

- 契約番号（contract_no）が `TST-` で始まる契約は、システムの動作確認のために作ったテスト契約です。
- 契約件数・保険料・挙績・事故件数・保険金のどの集計にも含めません。
- テスト契約に紐づく事故（sales.claims の contract_no が `TST-` で始まるもの）も除きます。

集計の例:

```sql
SELECT COUNT(*) AS contract_count
FROM tm_handson.sales.contracts
WHERE contract_no NOT LIKE 'TST-%';
```

## 2. 取下げの事故は事故件数に数えない

- 事故（sales.claims）の claim_status が `取下げ` のものは、お客様が請求を取り下げた事故です。
- 事故件数・損害率の集計には含めません（支払った保険金も 0 円です）。

集計の例:

```sql
SELECT COUNT(*) AS claim_count
FROM tm_handson.sales.claims
WHERE contract_no NOT LIKE 'TST-%'
  AND claim_status <> '取下げ';
```

## 3. 月別の集計は始期日の月で数える

- 契約件数と挙績を月別に集計するときは、保険期間の始期日（start_date）の月で数えます。
- 事故件数を月別に集計するときは、事故日（accident_date）の月で数えます。

## 4. 用語

用語の正式な定義は、Business Ontology のドメイン `agency_sales` を見てください（挙績、損害率、ちょいのり保険 など）。
