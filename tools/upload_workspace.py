"""リポジトリ一式を Snowsight の私用ワークスペースに PUT する（GitHub を使わずに Git ワークスペースと同じ状態を作る）

使い方: python tools/upload_workspace.py <接続名> <ワークスペース名>
"""
import sys
import tomllib
from pathlib import Path

import snowflake.connector

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".git", "__pycache__", ".DS_Store", ".ipynb_checkpoints"}


def connect(name: str):
    cfg = tomllib.loads(Path("~/.snowflake/connections.toml").expanduser().read_text())[name]
    return snowflake.connector.connect(
        account=cfg["account"], user=cfg["user"], authenticator=cfg.get("authenticator", "snowflake"),
        private_key_file=cfg.get("private_key_file"), role=cfg.get("role"), warehouse="HANDSON_WH",
    )


def main(conn_name: str, ws_name: str) -> None:
    ws = f'USER$.PUBLIC."{ws_name}"'
    cur = connect(conn_name).cursor()
    cur.execute(f"CREATE WORKSPACE IF NOT EXISTS {ws}")
    try:
        cur.execute(f"ALTER WORKSPACE {ws} ADD LIVE VERSION FROM LAST")
    except snowflake.connector.errors.ProgrammingError as e:
        print("live version:", e.msg[:120])
    files = [p for p in ROOT.rglob("*") if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP)]
    for p in sorted(files):
        rel_dir = p.parent.relative_to(ROOT).as_posix()
        dest = f"snow://workspace/{ws}/versions/head/" + ("" if rel_dir == "." else rel_dir + "/")
        cur.execute(f"PUT 'file://{p.as_posix()}' '{dest}' AUTO_COMPRESS=FALSE OVERWRITE=TRUE")
        print(cur.fetchone()[6], p.relative_to(ROOT))
    print(cur.execute(f"LIST 'snow://workspace/{ws}/versions/head/'").fetchall().__len__(), "files listed")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
