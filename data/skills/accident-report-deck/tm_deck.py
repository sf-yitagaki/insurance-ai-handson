"""東京海上日動のロゴを入れた PowerPoint（16:9）を python-pptx で作る補助関数

使い方（SKILL.md の手順 3〜5）:
    import sys; sys.path.insert(0, "<このファイルがあるフォルダ>")
    import tm_deck
    prs = tm_deck.new_presentation()
    tm_deck.add_title_slide(prs, "事故報告書", "事故番号 CL-2611-0001", "2026-12-15 作成（下書き）")
    slide, body = tm_deck.add_content_slide(prs, "事故の内容")
    # 本文は body（left, top, width, height）の中にだけ置く
    tm_deck.finalize(prs, "CL-2611-0001_事故報告書.pptx")
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Emu, Inches, Pt

LOGO_PATH = Path(__file__).resolve().with_name("tokio_marine_nichido_logo.png")
LOGO_NAME = "tm_logo"          # ロゴの図形名（finalize の確認で使う）
LOGO_RATIO = 152 / 200         # ロゴ画像の 高さ / 幅（縦横比を崩さない）

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN = Inches(0.5)

# 2枚目以降: 右上のロゴ
CORNER_LOGO_W = Inches(1.05)
CORNER_LOGO_H = Emu(int(CORNER_LOGO_W * LOGO_RATIO))
CORNER_PAD = Inches(0.2)
CORNER_LOGO_LEFT = SLIDE_W - CORNER_PAD - CORNER_LOGO_W
TITLE_RIGHT = CORNER_LOGO_LEFT - Inches(0.25)   # タイトルはここまで（ロゴに重ねない）
BODY_TOP = CORNER_PAD + CORNER_LOGO_H + Inches(0.3)

# 1枚目（表紙）: 右半分の中央にロゴ、文字は左半分だけ
HALF_W = SLIDE_W // 2
COVER_LOGO_W = Inches(3.3)
COVER_LOGO_H = Emu(int(COVER_LOGO_W * LOGO_RATIO))

TEXT_COLOR = RGBColor(0x1F, 0x29, 0x37)
SUB_COLOR = RGBColor(0x4B, 0x55, 0x63)
RULE_COLOR = RGBColor(0xC8, 0xCD, 0xD3)


def new_presentation() -> Presentation:
    """16:9 の白紙のプレゼンテーションを作る"""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    return prs


def _blank(prs: Presentation):
    return prs.slides.add_slide(prs.slide_layouts[6])   # 6 = Blank


def _add_logo(slide, left: int, top: int, width: int) -> None:
    pic = slide.shapes.add_picture(str(LOGO_PATH), left, top, width=width)
    pic.name = LOGO_NAME


def _text(slide, left: int, top: int, width: int, height: int, text: str,
          size: int, bold: bool = False, color: RGBColor = TEXT_COLOR):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    for i, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line
        p.font.size = Pt(size)
        p.font.bold = bold
        p.font.color.rgb = color
    return box


def add_title_slide(prs: Presentation, title: str, subtitle: str = "", note: str = ""):
    """表紙。文字は左半分に置き、右半分の中央にロゴを置く"""
    slide = _blank(prs)
    text_w = HALF_W - MARGIN - Inches(0.3)
    _text(slide, MARGIN, Inches(2.4), text_w, Inches(1.3), title, 36, bold=True)
    if subtitle:
        _text(slide, MARGIN, Inches(3.8), text_w, Inches(1.0), subtitle, 18, color=SUB_COLOR)
    if note:
        _text(slide, MARGIN, Inches(6.2), text_w, Inches(0.6), note, 12, color=SUB_COLOR)
    _add_logo(slide, HALF_W + (HALF_W - COVER_LOGO_W) // 2, (SLIDE_H - COVER_LOGO_H) // 2, COVER_LOGO_W)
    return slide


def add_content_slide(prs: Presentation, title: str):
    """2枚目以降。右上にロゴを置き、タイトルはロゴの左まで。

    戻り値: (slide, body)。body は本文を置いてよい範囲 (left, top, width, height)
    """
    slide = _blank(prs)
    title_h = CORNER_LOGO_H
    _text(slide, MARGIN, CORNER_PAD, TITLE_RIGHT - MARGIN, title_h, title, 26, bold=True).text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    rule = slide.shapes.add_connector(1, MARGIN, CORNER_PAD + title_h + Inches(0.08),
                                      TITLE_RIGHT, CORNER_PAD + title_h + Inches(0.08))
    rule.line.color.rgb = RULE_COLOR
    rule.line.width = Pt(1)
    _add_logo(slide, CORNER_LOGO_LEFT, CORNER_PAD, CORNER_LOGO_W)
    body = (MARGIN, BODY_TOP, SLIDE_W - 2 * MARGIN, SLIDE_H - BODY_TOP - MARGIN)
    return slide, body


def _overlaps(a: tuple, b: tuple) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def check(prs: Presentation) -> list[str]:
    """ロゴの位置と、ロゴへの重なりを確かめる。問題があれば内容を返す（なければ空）"""
    problems = []
    for no, slide in enumerate(prs.slides, start=1):
        logos = [s for s in slide.shapes if s.name == LOGO_NAME]
        others = [s for s in slide.shapes if s.name != LOGO_NAME]
        if len(logos) != 1:
            problems.append(f"スライド{no}: ロゴが {len(logos)} 個ある（1個にする）")
            continue
        logo = logos[0]
        if no == 1:
            zone = (HALF_W, 0, SLIDE_W - HALF_W, SLIDE_H)   # 右半分はロゴだけにする
            if logo.left < HALF_W:
                problems.append("スライド1: ロゴが右半分にない")
        else:
            zone = (logo.left - Inches(0.1), 0, SLIDE_W - logo.left + Inches(0.1), logo.top + logo.height + Inches(0.1))
            if logo.left + logo.width < SLIDE_W - Inches(0.5) or logo.top > Inches(0.5):
                problems.append(f"スライド{no}: ロゴが右上にない")
        for s in others:
            if _overlaps((s.left, s.top, s.width, s.height), zone):
                problems.append(f"スライド{no}: 「{s.name}」がロゴの範囲に重なっている（位置か幅を直す）")
    return problems


def finalize(prs: Presentation, path: str) -> str:
    """確認してから保存する。問題があれば保存せずに止める"""
    problems = check(prs)
    if problems:
        raise ValueError("ロゴの配置に問題があります:\n" + "\n".join(problems))
    prs.save(path)
    return path
