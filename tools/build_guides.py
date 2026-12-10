"""Part ごとの図解ガイド（guide/*.html）を作る

文章は guide_content.py、図は guide/figures/*.svg（build_figures.py で作る）を使う。
HTML は html スキルのデザインシステム（guide/design-system/）に従い、ビルドなしでブラウザが直接描画できる。

使い方: python tools/build_guides.py
"""
import html
import re
from pathlib import Path

from guide_content import GUIDES, figure_numbers

ROOT = Path(__file__).resolve().parent.parent
GUIDE_DIR = ROOT / "guide"
FIG_DIR = GUIDE_DIR / "figures"

HEAD = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Ubuntu+Sans:wght@400;500;700&family=Noto+Sans+JP:wght@400;500;700&family=Ubuntu+Mono:wght@400;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="./design-system/document.css">
<script src="./design-system/math-copy.js"></script>
<script async src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.11.1/highlight.min.js"></script>
<script>document.addEventListener("DOMContentLoaded", () => hljs.highlightAll());</script>
</head>
<body>
<div class="mb-page">
"""


def inline(text: str) -> str:
    """`コード` と **強調** だけを HTML にする（ほかはエスケープする）"""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    return out


def svg(name: str) -> str:
    text = (FIG_DIR / f"{name}.svg").read_text(encoding="utf-8")
    # 図の意味をスクリーンリーダーにも伝える
    return text.replace("<svg ", '<svg role="img" ', 1)


def build(part: int) -> Path:
    g = GUIDES[part]
    nums = figure_numbers(part)
    ids = {key: f"s-{key.lower()}" for key in g["sections"]}
    title = f"{g['title']}：図解ガイド"

    parts = [HEAD.format(title=html.escape(title))]
    parts.append('<div class="mb-hero">\n<header class="mb-header">\n  <div>\n'
                 f"    <h1>{html.escape(title)}</h1>\n"
                 f'    <p class="mb-meta-line">東京海上 AI基盤ハンズオン（2026年12月15日）　Notebook：notebooks/{g["notebook"]}</p>\n'
                 "  </div>\n</header>\n")
    parts.append(f'<p class="mb-lede">\n{inline(g["lede"])}\n</p>\n')
    parts.append('<nav class="mb-toc">\n  <ol>\n')
    for key, s in g["sections"].items():
        parts.append(f'    <li><a href="#{ids[key]}">{html.escape(s["heading"])}</a></li>\n')
    parts.append('    <li><a href="#next">次の Part へのつながり</a></li>\n  </ol>\n</nav>\n')
    parts.append('<div class="mb-summary">\n  <ul>\n')
    parts += [f"    <li>{inline(p)}</li>\n" for p in g["summary"]]
    parts.append("  </ul>\n</div>\n\n</div><!-- /.mb-hero -->\n\n")

    parts.append('<div class="mb-wrap">\n<main class="mb-main">\n\n')
    for key, s in g["sections"].items():
        parts.append(f'<h2 id="{ids[key]}">{html.escape(s["heading"])}</h2>\n\n')
        parts += [f"<p>\n{inline(p)}\n</p>\n\n" for p in s["body"]]
        parts.append('<figure class="mb-figure">\n  <div class="mb-figure-frame">\n')
        parts.append(svg(s["fig"]))
        parts.append(f'  </div>\n  <figcaption>図{nums[key]} {inline(s["caption"])}</figcaption>\n</figure>\n\n')
        if s["points"]:
            parts.append("<h3>SQL を実行したら見るところ</h3>\n<ul>\n")
            parts += [f"  <li>{inline(p)}</li>\n" for p in s["points"]]
            parts.append("</ul>\n\n")
    parts.append('<h2 id="next">次の Part へのつながり</h2>\n\n')
    parts.append(f"<p>\n{inline(g['closing'])}\n</p>\n\n")
    parts.append("</main><!-- /.mb-main -->\n</div><!-- /.mb-wrap -->\n\n")
    parts.append('<footer class="mb-footer">東京海上 AI基盤ハンズオン 図解ガイド（データはすべて架空。数値は 2026-11-24〜11-27 の検証結果）</footer>\n\n')
    parts.append("</div>\n</body>\n</html>\n")

    out = GUIDE_DIR / g["file"]
    out.write_text("".join(parts), encoding="utf-8")
    return out


if __name__ == "__main__":
    for part in GUIDES:
        print(build(part).relative_to(ROOT))
