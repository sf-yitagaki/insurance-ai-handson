"""Part 2 の「実物を見る」で表示する PDF の画像を、data/docs の PDF から作る

作る画像（notebooks/figures/）:
- p2-pdf-original-pages.png    overseas_claim.pdf の全6ページの縮小一覧。5ページ目（記入例）を赤枠で示す
- p2-pdf-original-p5.png       overseas_claim.pdf の5ページ目（記入例）
- p2-pdf-scan-p1〜p3.png       overseas_claim_scan.pdf の各ページ
                               p2 には 2-3 で取り出す2つの表の位置を枠で重ねる（オレンジ：表① 携行品、青：表② 交通費）
- p2-pdf-scan-p2-baggage.png   2ページ目の「⑧ 携行品損害のご請求」の表を切り出したもの
- p2-pdf-scan-p2-transport.png 2ページ目の「入院または通院のための交通費」の表を切り出したもの

前提: poppler（pdftoppm）と Pillow
使い方: python tools/make_pdf_figures.py
"""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ORIGINAL = ROOT / "data" / "docs" / "overseas_claim.pdf"
SCAN = ROOT / "data" / "docs" / "overseas_claim_scan.pdf"
OUT_DIR = ROOT / "notebooks" / "figures"

PAGE_WIDTH = 800   # ページ全体の画像の幅（px）
# スキャン2ページ目を 300dpi（1195×1670 px、PDF に入っている画像と同じ解像度）で描いたときの表の位置（左, 上, 右, 下）。目視で決めた値
SCAN_P2_TABLES = {
    "baggage": {"box": (5, 990, 1100, 1332), "color": "#f58231", "label": "表① baggage_items"},
    "transport": {"box": (568, 503, 1095, 788), "color": "#4363d8", "label": "表② transport_costs"},
}
FONT_PATHS = ["/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc"]


def render(pdf: Path, dpi: int) -> list[Image.Image]:
    """PDF の全ページを画像にする"""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), f"{tmp}/p"], check=True)
        return [Image.open(p).convert("RGB") for p in sorted(Path(tmp).glob("p-*.png"))]


def font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)


def fit_width(img: Image.Image, width: int) -> Image.Image:
    return img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)


def save(img: Image.Image, name: str) -> None:
    """書類の画像は色数が少ないので、256色に減らしてファイルを小さくする"""
    path = OUT_DIR / name
    img.quantize(colors=256, method=Image.Quantize.MEDIANCUT).save(path, optimize=True)
    print(f"{path.relative_to(ROOT)}  {img.width}×{img.height}  {path.stat().st_size // 1024} KB")


def hex_rgb(c: str) -> tuple[int, int, int]:
    return tuple(int(c[j:j + 2], 16) for j in (1, 3, 5))


def original_figures() -> None:
    pages = render(ORIGINAL, 100)
    # 全6ページを横に並べ、5ページ目を赤枠で囲む
    thumb_w, gap, pad = 300, 24, 16
    thumbs = [fit_width(p, thumb_w) for p in pages]
    thumb_h = max(t.height for t in thumbs)
    sheet = Image.new("RGB", (pad * 2 + len(thumbs) * thumb_w + (len(thumbs) - 1) * gap, pad * 2 + thumb_h + 40), "white")
    draw = ImageDraw.Draw(sheet)
    f = font(22)
    for i, t in enumerate(thumbs):
        x = pad + i * (thumb_w + gap)
        sheet.paste(t, (x, pad))
        draw.rectangle((x, pad, x + thumb_w - 1, pad + t.height - 1), outline=(160, 160, 160), width=1)
        if i == 4:
            draw.rectangle((x - 8, pad - 8, x + thumb_w + 7, pad + t.height + 7), outline=(220, 0, 0), width=6)
        label = f"{i + 1}ページ目"
        draw.text((x + (thumb_w - draw.textlength(label, font=f)) / 2, pad + thumb_h + 10), label,
                  fill=(220, 0, 0) if i == 4 else (60, 60, 60), font=f)
    save(sheet, "p2-pdf-original-pages.png")
    # 5ページ目は文字が小さいので幅を広めにする
    save(fit_width(render(ORIGINAL, 200)[4], 1400), "p2-pdf-original-p5.png")


def scan_figures() -> None:
    pages = render(SCAN, 300)
    for i, page in enumerate(pages, start=1):
        if i == 2:
            page = page.copy()
            draw = ImageDraw.Draw(page)
            f = font(30)
            for t in SCAN_P2_TABLES.values():
                rgb = hex_rgb(t["color"])
                box = t["box"]
                draw.rectangle(box, outline=rgb, width=8)
                # ラベルは枠の上に右寄せのタブで置く（枠の中に置くと表の見出しが隠れる。枠の上の右側は空欄か余白）
                tw = draw.textlength(t["label"], font=f)
                tx, ty = box[2] - tw - 16, box[1] - 42
                draw.rectangle((tx, ty, box[2], box[1]), fill=rgb)
                draw.text((tx + 8, ty + 3), t["label"], fill="white", font=f)
        save(fit_width(page, PAGE_WIDTH), f"p2-pdf-scan-p{i}.png")
    # 表の切り出しは解像度を落とさない（枠を描く前のページから切る）
    for name, t in SCAN_P2_TABLES.items():
        save(pages[1].crop(t["box"]), f"p2-pdf-scan-p2-{name}.png")


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    original_figures()
    scan_figures()


if __name__ == "__main__":
    main()
