"""notebooks/*.ipynb の SQL セルを上から順に CLI で実行し、Notebook が通ることを確かめる

Snowsight で「すべてのセルを実行」するのと同じ SQL を同じ順に流す（Python セルは表示用のため飛ばす）。
Part 0 の SQL ファイル（setup/00_setup.sql）も渡せる（ファイル全体を1つのセルとして流す）。
使い方: python tools/run_notebook_sql.py <接続名> setup/00_setup.sql notebooks/02_part2_documents.ipynb [...]
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from upload_workspace import ROOT, connect  # noqa: E402


def split_statements(sql: str) -> list[str]:
    """; で文を区切る。$$ で囲んだ部分と、文字列リテラル・行コメントの中の ; は区切りにしない"""
    stmts, buf, i, in_dollar, in_str = [], [], 0, False, False
    while i < len(sql):
        ch, two = sql[i], sql[i:i + 2]
        if not in_str and two == "$$":
            in_dollar = not in_dollar
            buf.append(two)
            i += 2
            continue
        if not in_dollar and not in_str and two == "--":
            j = sql.find("\n", i)
            j = len(sql) if j < 0 else j
            buf.append(sql[i:j])
            i = j
            continue
        if not in_dollar and ch == "'":
            in_str = not in_str
        if ch == ";" and not in_dollar and not in_str:
            stmts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    stmts.append("".join(buf))
    return [s.strip() for s in stmts if s.strip() and not all(l.strip().startswith("--") or not l.strip() for l in s.splitlines())]


def sql_cells(path: str) -> list[tuple[str, str]]:
    """(タイトル, SQL) の一覧。.sql はファイル全体を1つ、.ipynb は SQL セルごとに返す"""
    text = (ROOT / path).read_text(encoding="utf-8")
    if path.endswith(".sql"):
        return [(path, text)]
    cells = []
    for cell in json.loads(text)["cells"]:
        meta = cell.get("metadata", {})
        if cell["cell_type"] != "code" or meta.get("language") != "sql":
            continue
        src = cell["source"] if isinstance(cell["source"], str) else "".join(cell["source"])
        cells.append((meta.get("title"), "\n".join(src.splitlines()[1:])))  # 先頭の %%sql 行を除く
    return cells


def run(conn_name: str, notebook: str) -> bool:
    cur = connect(conn_name).cursor()
    ok = True
    for title, body in sql_cells(notebook):
        t0 = time.time()
        try:
            last = None
            for stmt in split_statements(body):
                cur.execute(stmt)
                last = cur.fetchall() if cur.description else None
            summary = f"{len(last)} rows" if last is not None else "ok"
            print(f"  OK   {title} ({time.time() - t0:.0f}s, {summary})")
        except Exception as e:  # セルの失敗を記録して次へ進む
            ok = False
            print(f"  FAIL {title}: {str(e)[:300]}")
    return ok


if __name__ == "__main__":
    results = {nb: run(sys.argv[1], nb) for nb in sys.argv[2:]}
    print({k: ("PASS" if v else "FAIL") for k, v in results.items()})
