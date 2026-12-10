"""Part 8 の Cortex Sense のコンテキスト AGENCY_SALES_CONTEXT を作る・ビルドする・状態を見る（講師の事前ビルド用）

ハンズオンの参加者は Notebook の 8-4 で同じことを SQL と Python のセルで行う。Notebook の scope.yaml は、
このファイルの SCOPE_TEMPLATE から生成する（build_notebooks.py が読む。正本はここ）。

Cortex Sense は Private Preview。作成・ビルドの公式の手順は Cortex Code のスキル（/cortex-sense）で、
ここではそのスキルが内部で呼んでいる SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER を直接呼ぶ。
SYSTEM$ 関数は定数の文字列しか受け付けないため、JSON はドル記号で囲んだリテラルにして渡す。

使い方: python tools/sense_context.py <接続名> create|scope|build|status|ask "<質問>"
"""
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

CONTEXT = {"name": "AGENCY_SALES_CONTEXT", "database_name": "TM_HANDSON", "schema_name": "SALES"}
BON_DOMAIN = "agency_sales"

# 取り込むもの: 契約実績の表、Semantic View、ステージの集計ルール、クエリ履歴（SALES の表を読んだものだけ・30日）
# promotion "off": ビルドの結果から Business Ontology の下書きを作らない（用語は 8-3 で人が登録したものだけにする）
SCOPE_TEMPLATE = """business_domain: AGENCY_SALES_CONTEXT
managing_domain_id: "{domain_id}"
promotion: "off"
status: active
warehouse: HANDSON_WH
created_at: "{now}"
updated_at: "{now}"
version_id: {version_id}
sources:
  - name: catalog_objects
    type: snowflake_metadata
    enabled: true
    rules:
      - type: pattern
        pattern: TM_HANDSON.SALES.*
        user_prompt: "代理店の契約実績の表（契約と事故）"
  - name: semantic_views
    type: snowflake_content
    enabled: true
    rules:
      - type: pattern
        pattern: TM_HANDSON.SALES.AGENCY_SALES_SV
        user_prompt: "代理店の契約と事故の Semantic View"
  - name: stage_files
    type: snowflake_content
    enabled: true
    rules:
      - type: file
        stage: TM_HANDSON.SALES.CONTEXT_DOCS
        file_pattern: agency_reporting_rules.md
        user_prompt: "営業推進部の代理店実績の集計ルール"
  - name: query_history
    type: snowflake_metadata
    enabled: true
    rules:
      - type: pattern
        pattern: TM_HANDSON.SALES.*
        user_prompt: "代理店の契約実績の表を読んだ集計 SQL だけ"
      - type: lookback_days
        days: 30
        user_prompt: "直近30日"
"""


def scope_yaml(domain_id: str) -> tuple[str, str]:
    """(version_id, scope.yaml の中身) を返す。版 ID は Cortex Code のスキルと同じ形"""
    now = datetime.now(timezone.utc)
    version_id = f"v-{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    return version_id, SCOPE_TEMPLATE.format(domain_id=domain_id, now=now.isoformat(), version_id=version_id)


def builder_sql(action: str, params: dict | None = None) -> str:
    """SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER を呼ぶ SQL（引数は $$ で囲んだ定数のリテラル）"""
    payload = json.dumps({"action": action, **({"parameters": params} if params else {})}, ensure_ascii=False)
    if "$$" in payload:
        raise ValueError("payload に $$ が入っているため、ドル記号で囲めない")
    return f"SELECT SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT_BUILDER($${payload}$$)"


def call(cur, action: str, params: dict | None = None) -> dict:
    raw = cur.execute(builder_sql(action, params)).fetchone()[0]
    res = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(res, dict) or res.get("error"):
        raise RuntimeError(f"{action} が失敗した: {json.dumps(res, ensure_ascii=False)[:500]}")
    return res


def bon_domain_id(cur) -> str:
    summary = json.loads(cur.execute("SELECT SYSTEM$GET_ONTOLOGY_SUMMARY()").fetchone()[0])
    ids = [d["domainId"] for d in summary.get("domains", []) if d.get("name") == BON_DOMAIN]
    if len(ids) != 1:
        raise RuntimeError(f"Business Ontology のドメイン {BON_DOMAIN} が {len(ids)} 件見つかった（1件のはず）")
    return str(ids[0])


def write_scope(cur) -> str:
    """版つきの控え（scope_<版>.yaml）を書いてから scope.yaml を書き、読み戻して確かめる"""
    version_id, content = scope_yaml(bon_domain_id(cur))
    call(cur, "put-stage-file", {**CONTEXT, "path": f"scope_{version_id}.yaml", "content": content, "overwrite": False})
    call(cur, "put-stage-file", {**CONTEXT, "path": "scope.yaml", "content": content, "overwrite": True})
    got = call(cur, "get-stage-file", {**CONTEXT, "path": "scope.yaml"})["response_structured"]["content"]
    if f"version_id: {version_id}" not in got:
        raise RuntimeError("scope.yaml を読み戻したが、書いた版と一致しない")
    return version_id


def main(conn_name: str, cmd: str, arg: str | None = None) -> None:
    from upload_workspace import connect

    cur = connect(conn_name).cursor()
    if cmd == "create":
        print(json.dumps(call(cur, "create-context", CONTEXT), ensure_ascii=False)[:500])
    elif cmd == "scope":
        print("scope.yaml の版:", write_scope(cur))
    elif cmd == "build":
        print(json.dumps(call(cur, "force-reprocess", CONTEXT)["response_structured"], ensure_ascii=False))
    elif cmd == "status":
        res = call(cur, "get-stage-file", {**CONTEXT, "path": "status.json"})
        print(res["response_structured"].get("content"))
        print(json.dumps(call(cur, "get-context", CONTEXT).get("response_structured"), ensure_ascii=False)[:800])
    elif cmd == "ask":
        # コンテキストに質問を直接投げ、返る文書（規則・クエリの例・訂正）を見る。
        # 絞り込みはコンテキストの数値の ID（get-context の id。JSON では 4.4E7 のような浮動小数で返るので整数にする）
        ctx_id = int(float(call(cur, "get-context", CONTEXT)["response_structured"]["cortex_context"]["id"]))
        q = json.dumps({"request_structured": {"query": arg, "cortex_context_ids": [ctx_id]}}, ensure_ascii=False)
        print(cur.execute(f"SELECT SYSTEM$CORTEX_AGENT_CORTEX_CONTEXT($${q}$$)").fetchone()[0][:6000])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
