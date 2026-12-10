"""Business Ontology のドメイン auto_inquiry / handson_sandbox を作り、ノード・関係・紐づけを承認まで行う

シナリオ 4-3 (4)・8.5 の内容。ノードの定義は約款の原文（出典ページ付き）かテーブル定義に基づく。
使い方: python tools/business_ontology.py <接続名>
（SYSTEM$ 関数は定数の JSON 文字列しか受け付けないため、値は SQL の文字列リテラルとしてエスケープして渡す）
"""
import json
import sys
import tomllib
from pathlib import Path

import snowflake.connector

DOMAIN = "auto_inquiry"
SANDBOX = "handson_sandbox"
SRC_AUTO = "１日自動車保険 約款集（2026年10月1日以降始期用）"
SRC_OVS = "海外旅行保険普通保険約款および特約（2026年7月1日以降始期用）"

NODES = [
    ("保険契約", "ENTITY", ["契約", "証券"],
     "保険会社と保険契約者の間で結ばれた保険の契約。1つの契約に証券番号が1つ付き、商品（1日自動車保険・海外旅行保険）、保険期間、セットされている補償（補償種目）を持つ。適用される約款の版は、商品と保険期間の始期日で決まる（約款の適用版）。"),
    ("証券番号", "TERM", ["証券No", "保険証券番号"],
     "保険契約を一つずつ識別する番号。保険金請求書の「証券・保険契約証・被保険者証番号」欄に記入する。代理店からの照会では、証券番号の契約が、照会してきた代理店の担当する契約かを確かめてから答える。"),
    ("借用自動車", "ENTITY", ["借りた車"],
     "1日自動車保険で補償の対象になる、記名被保険者が借りて使う自動車または原動機付自転車。記名被保険者が正当な権利を有する者の承諾を得て使用または管理中のもので、自家用の乗用車・貨物車などの用途・車種に該当するもの。記名被保険者、その配偶者・同居の親族、記名被保険者が役員となっている法人が所有するものは含まない。"
     f"（出典: {SRC_AUTO} 普通保険約款 賠償責任条項 第2条、PDF p.9〜10）"),
    ("法律相談", "TERM", ["法律相談費用", "弁護士への相談"],
     "法律上の損害賠償請求に関して、弁護士・司法書士・行政書士が行う相談と書類の作成。どの法律のどの条文に基づく相談・書類作成が対象かは約款の版で異なるため、条文は契約に適用される版の約款で確かめる。"
     f"（出典: {SRC_AUTO} 法律相談費用補償特約 第4条②、PDF p.61）"),
    ("携行品", "TERM", ["手荷物", "持ち物", "身の回り品"],
     "海外旅行保険の携行品損害担保特約で保険の対象になる、被保険者が旅行行程中に携行する身の回り品。被保険者が所有する物と、旅行行程開始前にその旅行のために他人から無償で借りた物に限る。保険の対象に含まれない物（通貨・クレジットカードなど）の一覧は約款の版で異なるため、契約に適用される版の約款で確かめる。"
     f"（出典: {SRC_OVS} 携行品損害担保特約 第4条(1)、PDF p.47）"),
    ("補償種目", "DIMENSION", ["補償", "特約", "補償内容"],
     "保険契約にセットされている補償・特約の種類。社内のデータではコード（例: AC04）で持ち、代理店やお客様には約款上の名称（例: 法律相談費用補償特約）で伝える。"),
    ("初回保険料領収前の事故の取扱い", "POLICY", ["保険料領収前の事故"],
     "保険期間が開始した後でも、初回保険料を領収する前に生じた事故による損害または傷害に対しては保険金を支払わないという規定。保険証券に払込期日の記載がある場合やクレジットカード払の場合などの例外規定があるため、個別の契約にあてはまるかは担当者が判断する。"
     f"（出典: {SRC_AUTO} 普通保険約款 基本条項 第7節第1条(2)、PDF p.44）"),
    ("約款の適用版", "POLICY", ["適用約款", "約款の版"],
     "保険契約に適用する約款は、保険期間の始期日に応じて、表紙に「○年○月○日以降始期用」と記載された版を使うというルール。商品ごとに版があり、版によって条文の番号や補償の対象が異なる場合がある。"),
]
# 用語の定義表から原文のまま入れる用語（Part 0 でステージに置いた glossary_candidates.json から読む。
# 参加者の 3-5b の抽出は実行ごとに定義文が揺れるため、事前に取り出した結果を使う）
GLOSSARY_TERMS = ["記名被保険者", "被保険者", "初回保険料", "親族", "同居"]

RELATIONSHIPS = [
    ("保険契約", "証券番号", "IDENTIFIED_BY"),
    ("補償種目", "保険契約", "CLASSIFIES"),
    ("初回保険料領収前の事故の取扱い", "保険契約", "APPLIES_TO"),
    ("約款の適用版", "保険契約", "APPLIES_TO"),
]
REPRESENTATIONS = [
    ("保険契約", {"refType": "TABLE", "fqn": "TM_HANDSON.CORE.POLICIES", "objectName": "POLICIES"}, "DESCRIBES"),
    ("証券番号", {"refType": "COLUMN", "fqn": "TM_HANDSON.CORE.POLICIES", "dimensionName": "POLICY_NO"}, "DESCRIBES"),
    ("補償種目", {"refType": "SEMANTIC_VIEW", "fqn": "TM_HANDSON.CORE.POLICY_SERVICE_SV", "subObjectType": "DIMENSION",
                 "entityQualifier": "COVERAGE_CODES", "subObjectName": "COVERAGE_NAME"}, "RELATED_SEMANTIC_VIEW"),
]


def lit(s: str) -> str:
    """SQL の文字列リテラルにする（単一引用符とバックスラッシュをエスケープ）"""
    return "'" + s.replace("\\", "\\\\").replace("'", "''") + "'"


class Bon:
    def __init__(self, conn_name: str) -> None:
        cfg = tomllib.loads(Path("~/.snowflake/connections.toml").expanduser().read_text())[conn_name]
        self.cur = snowflake.connector.connect(
            account=cfg["account"], user=cfg["user"], authenticator=cfg["authenticator"],
            private_key_file=cfg["private_key_file"], role=cfg.get("role"), warehouse="HANDSON_WH").cursor()

    def call(self, fn: str, *args) -> dict:
        sql = f"SELECT SYSTEM${fn}({', '.join('NULL' if a is None else lit(a) for a in args)})"
        res = json.loads(self.cur.execute(sql).fetchone()[0])
        if res.get("error"):
            raise RuntimeError(f"{fn}: {res.get('errorMessage') or res}")
        return res

    def domain_id(self, name: str) -> str | None:
        summary = self.call("GET_ONTOLOGY_SUMMARY")
        return next((d["domainId"] for d in summary["domains"] if d["name"] == name), None)

    def ensure_domain(self, name: str, desc: str) -> str:
        did = self.domain_id(name)
        if did:
            print(f"domain {name}: exists")
            return did
        res = self.call("CREATE_ONTOLOGY_DOMAIN", name, desc)
        print(f"domain {name}: created")
        return res["domainId"]


def main(conn_name: str) -> None:
    bon = Bon(conn_name)
    did = bon.ensure_domain(DOMAIN, "1日自動車保険と海外旅行保険の個別契約照会で使う業務用語とルール（東京海上 AI基盤ハンズオン）")
    bon.ensure_domain(SANDBOX, "ハンズオン参加者が用語を提案する練習用のドメイン（提案を承認して使う）")

    rows = bon.cur.execute(
        "SELECT $1:term::VARCHAR, $1:definition::VARCHAR, $1:source_ref::VARCHAR"
        " FROM @tm_handson.shared.prebuilt/glossary_candidates.json (FILE_FORMAT => 'tm_handson.shared.jsonl')"
        " WHERE $1:term::VARCHAR IN ("
        + ", ".join(lit(t) for t in GLOSSARY_TERMS) + ")").fetchall()
    nodes = NODES + [(t, "TERM", [], f"{d}（出典: {s}）") for t, d, s in rows]

    existing = {t["name"]: t["termId"] for t in
                json.loads(bon.cur.execute(f"SELECT SYSTEM$GET_ONTOLOGY_TERM_LIST({lit(DOMAIN)}, 'TERM')").fetchone()[0]).get("terms", [])}
    ids: dict[str, str] = {}
    for name, kind, syn, desc in nodes:
        if name in existing:
            ids[name] = existing[name]
            print(f"node {name}: exists")
            continue
        payload = {"name": name, "domainId": did, "itemKind": kind, "description": desc,
                   "synonyms": syn, "sourceType": "MANUAL"}
        draft = bon.call("DRAFT_ONTOLOGY_TERM", json.dumps(payload, ensure_ascii=False))
        bon.call("APPROVE_ONTOLOGY_TERM", draft["termId"])
        ids[name] = draft["termId"]
        print(f"node {name} ({kind}): approved")

    for src, tgt, typ in RELATIONSHIPS:
        # ラベルに NULL を渡すと "inputs may not be null" になるため、標準の関係はラベルなしの3引数で作る
        try:
            bon.call("DRAFT_ONTOLOGY_RELATIONSHIP", ids[src], ids[tgt], typ)
        except RuntimeError as e:
            print(f"rel {src} -{typ}-> {tgt}: draft skipped ({e})")
        bon.call("APPROVE_ONTOLOGY_RELATIONSHIP", ids[src], ids[tgt], typ)
        print(f"rel {src} -{typ}-> {tgt}: approved")

    for name, ref, role in REPRESENTATIONS:
        ref_json = json.dumps(ref, ensure_ascii=False)
        try:
            bon.call("DRAFT_ONTOLOGY_ASSET", ids[name], ref_json, role, "MANUAL")
        except RuntimeError as e:
            print(f"rep {name}: draft skipped ({e})")
        bon.call("APPROVE_ONTOLOGY_ASSET", ids[name], ref_json)
        print(f"rep {name} -> {ref['fqn']}: approved")

    # 読み戻して確かめる（承認の応答だけでは保存を確かめたことにならない）
    graph = bon.call("GET_ONTOLOGY_GRAPH", json.dumps({"domainName": DOMAIN, "includeAssociations": True}))
    terms = {t.get("termId"): t.get("name") for t in graph.get("terms", [])}
    rels = graph.get("relationships", [])
    assocs = graph.get("associations", [])
    print("graph terms:", len(terms), sorted(terms.values()))
    print("graph relationships:", len(rels), [(terms.get(r.get("sourceTermId")), r.get("relationshipType"), terms.get(r.get("targetTermId"))) for r in rels])
    print("graph associations:", len(assocs))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "aws_us_oregon_demo")
