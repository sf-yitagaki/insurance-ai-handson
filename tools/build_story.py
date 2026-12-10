"""ハンズオン全体の物語ガイド（guide/20261126-handson-story.html）を作る

- 図の原稿は guide/story-figures/*.tex。Part ごとの「現在地の地図」（story-map-p0〜p7.tex）はこのスクリプトが生成する
- story-accident.tex は guide/figures/p7-overview.tex のコピー（Part 7 の流れは図1 に描かないため、別の図にする）
- story-context.tex は guide/figures/p8-overview.tex のコピー（Part 8 も図1 の外の別のエージェントなので、地図ではなくこの図を使う）
- 本文は guide/story-figures/story.html.tmpl。<!--FIG:名前--> の位置に SVG をインラインで埋め込む
- guide/figures/ とは別のフォルダにしているのは、build_figures.py が guide/figures/*.tex をすべて Notebook 用 PNG にするため

使い方: python tools/build_story.py [--no-svg]   （--no-svg は SVG を作り直さず、HTML だけを組み立てる）
前提: lualatex（luatexja）と pdftocairo（poppler）、html スキルの tikz-to-svg.sh
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = ROOT / "guide" / "story-figures"
TEMPLATE = FIG_DIR / "story.html.tmpl"
OUT = ROOT / "guide" / "20261126-handson-story.html"
TIKZ_TO_SVG = Path(os.environ.get(
    "TIKZ_TO_SVG",
    "~/.snowflake/cortex/plugins/html/skills/html/scripts/tikz-to-svg.sh")).expanduser()

# 現在地の地図の箱：名前 → (中心 x, 段, 幅 cm, ラベル)。配置は story-architecture.tex と同じ並び
STEP, W = 2.9, 2.7
COL = {i: (i - 3.5) * STEP for i in range(1, 7)}          # 6 列の中心
ROW_Y = {"entry": 0.0, "agent": -1.15, "tool": -2.3, "part": -3.45, "data": -4.6}
ROW_LABEL = {"entry": "入口", "agent": "エージェント", "tool": "ツール", "part": "部品", "data": "データ"}


def span(a: int, b: int) -> tuple[float, float]:
    """a 列から b 列までをまたぐ箱の（中心 x, 幅）"""
    left, right = COL[a] - W / 2, COL[b] + W / 2
    return (left + right) / 2, right - left


BOXES = {
    "e1": (*span(1, 3), "entry", "Snowflake CoWork・Agent Studio"),
    "e2": (*span(4, 5), "entry", "外部 AI アプリ（AI Gateway・MCP Server）"),
    "e3": (*span(6, 6), "entry", "社内の分析者"),
    "ag": (*span(1, 5), "agent", r"POLICY\_INQUIRY\_AGENT とスキル"),
    "ag2": (*span(6, 6), "agent", "社内分析用"),
    "t1": (*span(1, 1), "tool", r"route\_inquiry"),
    "t2": (*span(2, 2), "tool", r"get\_yakkan\_versions"),
    "t3": (*span(3, 3), "tool", r"yakkan\_search"),
    "t4": (*span(4, 5), "tool", r"get\_policy\_detail"),
    "t6": (*span(6, 6), "tool", r"policy\_service\_sv"),
    "a1": (*span(1, 1), "part", "区分の定義と閾値"),
    "a2": (*span(2, 2), "part", r"YAKKAN\_CHANGES"),
    "a3": (*span(3, 3), "part", r"YAKKAN\_SEARCH"),
    "a4": (*span(4, 4), "part", r"CLAIM\_DOC\_CHECKS"),
    "a5": (*span(5, 5), "part", r"POLICY\_YAKKAN"),
    "a6": (*span(6, 6), "part", r"POLICY\_SERVICE\_SV"),
    "d1": (*span(1, 1), "data", "問い合わせ"),
    "d2": (*span(2, 4), "data", "ステージのファイル（約款・請求書・写真）と抽出済みのページ"),
    "d3": (*span(5, 6), "data", "契約データ・文書マスタ"),
}

# Part ごとに黒く塗る箱
HIGHLIGHT = {
    0: {"d1", "d2", "d3"},
    1: {"a1"},
    2: {"a4"},
    3: {"a2", "a3"},
    4: {"a5", "a6", "t6", "ag2", "e3"},
    5: {"ag", "t1", "t2", "t3", "t4", "e1"},
    6: {"e2"},
    7: {"e1", "a3", "a4", "d2", "d3"},   # Part 7 は新しい箱を作らず、既存の部品を使う
}

# 線：(始点の箱, 終点の箱, x, 矢印の有無)。x は線を引く縦の位置
LINKS = [
    ("e1", "ag", COL[2], True), ("e2", "ag", span(4, 5)[0], True), ("e3", "ag2", COL[6], True),
    ("ag2", "t6", COL[6], True),
    ("t1", "a1", COL[1], False), ("t2", "a2", COL[2], False), ("t3", "a3", COL[3], False),
    ("t4", "a4", COL[4], False), ("t4", "a5", COL[5], False), ("t6", "a6", COL[6], False),
    ("d1", "a1", COL[1], True), ("d2", "a2", COL[2], True), ("d2", "a3", COL[3], True),
    ("d2", "a4", COL[4], True), ("d3", "a5", COL[5], True), ("d3", "a6", COL[6], True),
]
H = 0.7   # 箱の高さ


def map_tex(part: int) -> str:
    on = HIGHLIGHT[part]
    lines = [
        r"\begin{tikzpicture}[",
        r"  mb/.style={draw, line width=0.8pt, fill=white, font=\scriptsize, inner sep=2pt, minimum height=0.7cm, anchor=center},",
        r"  mbon/.style={mb, fill=black, text=white, line width=1.2pt},",
        r"  rowl/.style={font=\scriptsize\bfseries, anchor=east},",
        r"  arr/.style={-{Stealth[length=5pt,width=4pt]}, line width=0.8pt}",
        "]",
        f"% Part {part} の現在地（build_story.py が生成。直接編集しない）",
    ]
    x_label = COL[1] - W / 2 - 0.15
    for row, y in ROW_Y.items():
        lines.append(rf"\node[rowl] at ({x_label:.3f},{y:.3f}) {{{ROW_LABEL[row]}}};")
    for name, (x, w, row, label) in BOXES.items():
        style = "mbon" if name in on else "mb"
        lines.append(rf"\node[{style}, minimum width={w:.3f}cm] ({name}) at ({x:.3f},{ROW_Y[row]:.3f}) {{{label}}};")
    # エージェントからツールへの分岐
    bus_y = (ROW_Y["agent"] + ROW_Y["tool"]) / 2
    lines.append(rf"\draw (ag.south) -- ({COL[3]:.3f},{bus_y:.3f});")
    lines.append(rf"\draw ({COL[1]:.3f},{bus_y:.3f}) -- ({span(4, 5)[0]:.3f},{bus_y:.3f});")
    for t, x in [("t1", COL[1]), ("t2", COL[2]), ("t3", COL[3]), ("t4", span(4, 5)[0])]:
        lines.append(rf"\draw[arr] ({x:.3f},{bus_y:.3f}) -- ({x:.3f},0 |- {t}.north);")
    for a, b, x, arrow in LINKS:
        a_row, b_row = BOXES[a][2], BOXES[b][2]
        # 上の段から下の段へは south → north、下の段から上の段へは north → south
        if ROW_Y[a_row] > ROW_Y[b_row]:
            src, dst = f"{a}.south", f"{b}.north"
        else:
            src, dst = f"{a}.north", f"{b}.south"
        style = "[arr]" if arrow else ""
        lines.append(rf"\draw{style} ({x:.3f},0 |- {src}) -- ({x:.3f},0 |- {dst});")
    # 書類の確認結果は契約の保険期間とも突き合わせる（他の矢印と交差しないよう折れ線にする）
    x_from, x_to = COL[5] - W / 2 + 0.25, COL[4] + W / 2 - 0.4
    y_mid = (ROW_Y["part"] + ROW_Y["data"]) / 2
    lines.append(rf"\draw[arr] ({x_from:.3f},0 |- d3.north) -- ({x_from:.3f},{y_mid:.3f}) -- ({x_to:.3f},{y_mid:.3f}) -- ({x_to:.3f},0 |- a4.south);")
    lines.append(r"\end{tikzpicture}")
    return "\n".join(lines) + "\n"


def build_svgs() -> None:
    for part in HIGHLIGHT:
        (FIG_DIR / f"story-map-p{part}.tex").write_text(map_tex(part), encoding="utf-8")
    if not TIKZ_TO_SVG.exists():
        sys.exit(f"tikz-to-svg.sh not found: {TIKZ_TO_SVG}")
    for tex in sorted(FIG_DIR.glob("*.tex")):
        print(tex.stem)
        subprocess.run(["bash", str(TIKZ_TO_SVG), str(tex)], check=True)


def svg(name: str) -> str:
    text = (FIG_DIR / f"{name}.svg").read_text(encoding="utf-8")
    # 図の意味をスクリーンリーダーにも伝える
    return text.replace("<svg ", '<svg role="img" ', 1)


def build_html() -> Path:
    tmpl = TEMPLATE.read_text(encoding="utf-8")
    out = re.sub(r"<!--FIG:([a-z0-9-]+)-->", lambda m: svg(m.group(1)), tmpl)
    OUT.write_text(out, encoding="utf-8")
    return OUT


if __name__ == "__main__":
    if "--no-svg" not in sys.argv[1:]:
        build_svgs()
    print(build_html().relative_to(ROOT))
