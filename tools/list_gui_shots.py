"""画面の手順のスクリーンショットと、Notebook の手順の対応表を作る（講師のスライド用）

build_notebooks.py・patch_notebooks.py の shot("名前", "説明") を拾い、その直前の Markdown セルの見出しと並べる。
画像は Notebook に埋め込まず、リポジトリの外（SHOT_DIR）に置く。

使い方: python tools/list_gui_shots.py   （SHOT_DIR/index.md を書き出し、画像がない名前を示す）
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOT_DIR = ROOT.parent / "figures" / "gui-shots"   # 20261215_ハンズオン/figures/gui-shots（配布するリポジトリには入れない）
SOURCES = {"build_notebooks.py": None, "patch_notebooks.py": None}

CELL = re.compile(r'md\("([^"]+)"')
SHOT = re.compile(r'shot\("([^"]+)", "([^"]+)"\)')
STEP = re.compile(r'\n(\d+)\. ')
NOTEBOOK = {"2": "02_part2_documents", "3": "03_part3_yakkan", "4": "04_part4_semantic",
            "5": "05_part5_agent", "8": "08_part8_context"}


def shots() -> list[tuple[str, str, str, str]]:
    """(名前, セルの見出し, 手順の番号, 説明) を、名前の順に"""
    rows = []
    for src in SOURCES:
        text = (ROOT / "tools" / src).read_text(encoding="utf-8")
        cells = [(m.start(), m.group(1)) for m in CELL.finditer(text)]
        for m in SHOT.finditer(text):
            start, title = [(pos, t) for pos, t in cells if pos < m.start()][-1]
            steps = STEP.findall(text, start, m.start())
            rows.append((m.group(1), title, steps[-1] if steps else "", m.group(2)))

    def key(row):
        return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", row[0])]
    return sorted(rows, key=key)


def main() -> None:
    rows = shots()
    lines = ["# 画面の手順のスクリーンショット（講師のスライド用）", "",
             "`tm-ai-handson/tools/list_gui_shots.py` が生成する。画像は Notebook に埋め込まない。"
             "ユーザー名・ほかのデモの名前・ウェアハウス名はぼかし、操作する場所に赤枠を付けてある（日本語の画面、2026-12-09 撮影）。", "",
             "| 画像 | Notebook | セル | 手順 | 説明 |", "|---|---|---|---|---|"]
    missing = []
    for name, title, step, caption in rows:
        if not (SHOT_DIR / f"{name}.png").exists():
            missing.append(name)
        part = re.match(r"p(\d+)", name).group(1)
        lines.append(f"| `{name}.png` | {NOTEBOOK[part]} | {title} | {step} | {caption} |")
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    (SHOT_DIR / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    extra = sorted(p.stem for p in SHOT_DIR.glob("*.png") if p.stem not in {r[0] for r in rows})
    print(f"{len(rows)} shots -> {SHOT_DIR / 'index.md'}")
    print("missing:", missing or "なし", "/ 一覧にない画像:", extra or "なし")


if __name__ == "__main__":
    main()
