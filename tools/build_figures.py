"""図解の TikZ 原稿（guide/figures/*.tex）から、HTML 用の SVG と Notebook 用の PNG を作る

- SVG: html スキルの tikz-to-svg.sh で guide/figures/{名前}.svg を作る（HTML にインラインで埋め込む）
- PNG: 同じ原稿を lualatex で PDF にし、pdftocairo で notebooks/figures/{名前}.png にする
  （Notebooks in Workspaces はリモート画像を表示できないため、ワークスペース内の PNG を Markdown セルから参照する）

使い方: python tools/build_figures.py [図の名前 ...]   （省略するとすべて作る）
前提: lualatex（luatexja）と pdftocairo（poppler）、Noto Sans JP・Ubuntu Sans のフォント
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEX_DIR = ROOT / "guide" / "figures"
PNG_DIR = ROOT / "notebooks" / "figures"
TIKZ_TO_SVG = Path(os.environ.get(
    "TIKZ_TO_SVG",
    "~/.snowflake/cortex/plugins/html/skills/html/scripts/tikz-to-svg.sh")).expanduser()
PNG_DPI = 170   # 幅 17cm の図で約 1100px。Notebook の Markdown セルで縮小しても文字が読める大きさ

# tikz-to-svg.sh と同じプリアンブル（PNG は余白を広めにとる）
PREAMBLE = r"""
\documentclass[tikz,border=10pt]{standalone}
\usepackage{fontspec}
\usepackage{luatexja-fontspec}
\IfFontExistsTF{Ubuntu Sans}{\setmainfont{Ubuntu Sans}}{}
\IfFontExistsTF{Noto Sans JP}{\setmainjfont{Noto Sans JP}}{}
\usetikzlibrary{arrows.meta,positioning,calc,fit,shapes.geometric}
\tikzset{every picture/.style={line width=0.8pt, line cap=rect}}
\begin{document}
\input{body.tex}
\end{document}
"""


def build_png(tex: Path) -> None:
    with tempfile.TemporaryDirectory() as work:
        w = Path(work)
        (w / "figure.tex").write_text(PREAMBLE, encoding="utf-8")
        shutil.copy(tex, w / "body.tex")
        r = subprocess.run(["lualatex", "-interaction=nonstopmode", "-halt-on-error", "figure.tex"],
                           cwd=w, capture_output=True, text=True)
        if r.returncode != 0:
            log = (w / "figure.log").read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"lualatex failed: {tex.name}\n" + log[-3000:])
        out = PNG_DIR / tex.stem
        subprocess.run(["pdftocairo", "-png", "-r", str(PNG_DPI), "-singlefile", "figure.pdf", str(out)],
                       cwd=w, check=True)


def build_svg(tex: Path) -> None:
    if not TIKZ_TO_SVG.exists():
        print(f"  SVG skipped (tikz-to-svg.sh not found: {TIKZ_TO_SVG})")
        return
    subprocess.run(["bash", str(TIKZ_TO_SVG), str(tex)], check=True)


def main(names: list[str]) -> None:
    PNG_DIR.mkdir(parents=True, exist_ok=True)
    texs = [TEX_DIR / f"{n}.tex" for n in names] if names else sorted(TEX_DIR.glob("*.tex"))
    failed = []
    for tex in texs:
        print(tex.stem)
        try:
            build_svg(tex)
            build_png(tex)
        except (RuntimeError, subprocess.CalledProcessError) as e:
            # 1枚の失敗で止めず、最後に失敗した図をまとめて示す
            print(f"  FAILED: {e}"[:3000])
            failed.append(tex.stem)
    if failed:
        sys.exit("failed: " + ", ".join(failed))


if __name__ == "__main__":
    main(sys.argv[1:])
