"""海外旅行保険金請求書の記入例（overseas_claim.pdf の5ページ目）から、1面1ページのスキャン PDF を作る

元の5ページ目は記入例の4面を1ページに縮小して並べたもので、AI_EXTRACT では日付が正しく取れない（スコアも低い）。
300dpi で描画し、左上・右上・左下の3面を切り出して、テキスト層のない3ページの PDF にする。

前提: poppler（pdftoppm）と Pillow
使い方: python tools/make_claim_scan.py
"""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "docs" / "overseas_claim.pdf"
OUT_PDF = ROOT / "data" / "docs" / "overseas_claim_scan.pdf"
OUT_IMG = ROOT / "data" / "images" / "overseas_claim_scan_p1.jpg"
OUT_ORIG_IMG = ROOT / "data" / "images" / "overseas_claim_p5.jpg"   # 2-2a で元の PDF を見せる画像

# 300dpi（2445×3508 px）での各面の位置（左, 上, 右, 下）。目視で決めた値
PANELS = [(50, 130, 1235, 1800), (1240, 130, 2435, 1800), (50, 1795, 1235, 3460)]


def save_original_page() -> None:
    """元の PDF の5ページ目（4面を縮小して並べたページ）を、そのまま画像にする"""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-f", "5", "-l", "5", "-r", "200", "-png", str(SRC), f"{tmp}/p"], check=True)
        page = Image.open(next(Path(tmp).glob("p*.png"))).convert("RGB")
    OUT_ORIG_IMG.parent.mkdir(exist_ok=True)
    page.save(OUT_ORIG_IMG, quality=85)
    print(OUT_ORIG_IMG)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-f", "5", "-l", "5", "-r", "300", "-png", str(SRC), f"{tmp}/p"], check=True)
        page = Image.open(next(Path(tmp).glob("p*.png"))).convert("RGB")
    panels = [page.crop(b) for b in PANELS]
    panels[0].save(OUT_PDF, save_all=True, append_images=panels[1:], resolution=300)
    OUT_IMG.parent.mkdir(exist_ok=True)
    panels[0].resize((panels[0].width // 2, panels[0].height // 2)).save(OUT_IMG, quality=85)
    print(OUT_PDF, OUT_IMG)
    save_original_page()


if __name__ == "__main__":
    main()
