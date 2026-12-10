"""直したファイルだけをワークスペースに上書きして確定する（Notebook や README を直したとき用）

使い方: python tools/sync_notebooks.py <接続名> <ワークスペース名> [ファイル（リポジトリからの相対パス） ...]
ファイルを省くと notebooks/*.ipynb をすべて送る
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from upload_workspace import ROOT, connect  # noqa: E402


def main(conn_name: str, ws_name: str, files: list[str]) -> None:
    ws = f'USER$.PUBLIC."{ws_name}"'
    cur = connect(conn_name).cursor()
    try:
        cur.execute(f"ALTER WORKSPACE {ws} ADD LIVE VERSION FROM LAST")
    except Exception as e:  # 既に live version がある場合はそのまま使う
        print("live version:", str(e)[:100])
    paths = [ROOT / f for f in files] if files else sorted((ROOT / "notebooks").glob("*.ipynb"))
    for p in paths:
        rel_dir = p.parent.relative_to(ROOT).as_posix()
        # リポジトリ直下のファイルは head/ に置く（head/./ にすると署名エラーで失敗する）
        dest = f"snow://workspace/{ws}/versions/head/" + ("" if rel_dir == "." else rel_dir + "/")
        cur.execute(f"PUT 'file://{p.as_posix()}' '{dest}' AUTO_COMPRESS=FALSE OVERWRITE=TRUE")
        print(cur.fetchone()[6], p.relative_to(ROOT))
    cur.execute(f"ALTER WORKSPACE {ws} COMMIT")
    print("committed")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
