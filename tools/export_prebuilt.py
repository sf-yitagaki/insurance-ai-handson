"""抽出済みのテーブルを data/prebuilt/*.json（1行1 JSON）に書き出す

参加者のアカウントでは Part 0（setup/00_setup.sql）がこのファイルをステージ @tm_handson.shared.prebuilt に置き、
各 Part で抽出を省略したときだけ、同じ形のテーブルに読み込む。
AI_PARSE_DOCUMENT（612ページ）や AI_EXTRACT を参加者ごとに実行しなくて済むようにするため。
約款の図（AGENTIC モード）は Preview のため、当日使えない場合の代わりとして書き出す。

使い方: python tools/export_prebuilt.py <connections.toml の接続名> [書き出すキー ...]
  キー（yakkan_pages など）を指定すると、そのファイルだけを書き出す（ほかのファイルは上書きしない）
"""
import json
import sys
import tomllib
from pathlib import Path

import snowflake.connector

OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "prebuilt"

# 書き出すテーブルと列（列の順序は読み込み側の CREATE TABLE と合わせる）
TABLES = {
    "yakkan_pages": ("tm_handson.shared.yakkan_pages",
                     ["version_id", "product_code", "page_index", "pdf_page", "printed_page", "content"],
                     "version_id, page_index"),
    "yakkan_figures": ("tm_handson.shared.yakkan_figures",
                       ["version_id", "product_code", "pdf_page", "printed_page", "image_id", "image_type",
                        "summary_en", "details", "is_error"],
                       "version_id, pdf_page, image_id"),
    "glossary_candidates": ("tm_handson.shared.glossary_candidates",
                            ["term", "definition", "source_ref"], "source_ref, term"),
    "yakkan_changes": ("tm_handson.shared.yakkan_changes",
                       ["product_code", "old_version", "new_version", "pdf_page", "change_summary", "confirmed"],
                       "product_code, pdf_page"),
    "claim_photo_checks": ("tm_handson.core.claim_photo_checks",
                           ["claim_id", "doc_type", "check_item", "result", "needs_review"], "check_item"),
    # Part 2-B を省略した参加者が Part 7 で使う、写真の所見（AI_COMPLETE の結果）
    "claim_photo_findings": ("tm_handson.core.claim_photo_findings",
                             ["claim_id", "relative_path", "photo_findings"], "claim_id"),
}
# VARIANT の列（コネクタは JSON の文字列で返すので、書き出す前にオブジェクトに戻す）
VARIANT_COLS = {"details"}


def connect(name: str):
    cfg = tomllib.loads(Path("~/.snowflake/connections.toml").expanduser().read_text())[name]
    return snowflake.connector.connect(
        account=cfg["account"], user=cfg["user"], authenticator=cfg.get("authenticator", "snowflake"),
        private_key_file=cfg.get("private_key_file"), role=cfg.get("role"), warehouse="HANDSON_WH",
    )


def main(conn_name: str, keys: list[str]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cur = connect(conn_name).cursor()
    for key, (fqn, cols, order) in TABLES.items():
        if keys and key not in keys:
            continue
        rows = cur.execute(f"SELECT {', '.join(cols)} FROM {fqn} ORDER BY {order}").fetchall()
        path = OUT_DIR / f"{key}.json"
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                rec = {c: (json.loads(v) if c in VARIANT_COLS and isinstance(v, str) else v) for c, v in zip(cols, r)}
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        print(f"{key}: {len(rows)} rows -> {path.name} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "aws_us_oregon_demo", sys.argv[2:])
