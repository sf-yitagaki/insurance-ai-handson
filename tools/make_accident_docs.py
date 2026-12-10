"""Part 7（事故報告書）で読む架空の資料を作る

11/3 の事故（CL-2611-0001、安心さん、借用自動車（架空）品川000あ0002）に届いた資料として、次のファイルを作る。
すべてハンズオン用の架空の資料で、実在の会社・様式とは関係ない。

- data/docs/repair_estimate_scan.pdf       修理見積書（手書き風の記入をスキャンした PDF。テキスト層なし）
- data/docs/accident_report_form_scan.pdf  保険金請求書兼事故状況報告書（同上。チェック欄と略図あり）
- data/docs/mail_customer_20261104.eml     お客様からのメール（事故の補足と問い合わせ4点）
- data/docs/mail_shop_20261106.eml         修理工場からのメール（見積の送付、リアバンパーの傷についての説明）
- data/images/*_scan.jpg                   Notebook で表示する縮小画像
- data/forms/*_blank.pdf                   白紙の様式（印刷して手で書き、スキャンして差し替える用）

手書き風の文字はフォント（Klee）で描くため、本物の手書きではない。お客様に見せる前に、白紙の様式に手で書いてスキャンしたものに差し替えるのが望ましい
（差し替えるときはファイル名を変えずに data/docs/ に置く）。

前提: macOS のフォント（ヒラギノ角ゴシック、Klee）と fc-match、Pillow・numpy
使い方: uv run --isolated --no-project --with pillow --with numpy python tools/make_accident_docs.py
"""
import random
import subprocess
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "data" / "docs"
IMAGES = ROOT / "data" / "images"
FORMS = ROOT / "data" / "forms"

DPI = 200
W, H = 1654, 2339                 # A4 縦（200dpi）
INK = (28, 40, 110, 255)          # 手書きのインク（青黒）
LINE = (40, 40, 40, 255)          # 様式の罫線
RED = (200, 40, 40, 255)
JST = timezone(timedelta(hours=9))


def font_file(pattern: str) -> str:
    """fc-match でフォントのファイルを探す（macOS ではバージョンでパスが変わるため）"""
    return subprocess.run(["fc-match", "-f", "%{file}", pattern],
                          capture_output=True, text=True, check=True).stdout


GOTHIC = font_file("Hiragino Sans:style=W3")
GOTHIC_BOLD = font_file("Hiragino Sans:style=W6")
HAND = font_file("Klee:style=Medium")


@lru_cache(maxsize=None)
def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


class Form:
    """印刷された様式（罫線・ラベル）と、手書き風の記入を別々に描く"""

    def __init__(self, seed: int) -> None:
        self.base = Image.new("RGBA", (W, H), (255, 255, 255, 255))
        self.ink = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.base)
        self.rng = random.Random(seed)
        self.pos: dict[str, float] = {}   # 様式を描いたときの位置（記入で使う）

    # --- 印刷部分 ---------------------------------------------------------
    def text(self, xy, s, size=30, bold=False, anchor="la", fill=LINE) -> None:
        self.d.text(xy, s, font=font(GOTHIC_BOLD if bold else GOTHIC, size), fill=fill, anchor=anchor)

    def box(self, x0, y0, x1, y1, width=3) -> None:
        self.d.rectangle((x0, y0, x1, y1), outline=LINE, width=width)

    def hline(self, x0, x1, y, width=2) -> None:
        self.d.line((x0, y, x1, y), fill=LINE, width=width)

    def vline(self, x, y0, y1, width=2) -> None:
        self.d.line((x, y0, x, y1), fill=LINE, width=width)

    def checkbox(self, x, y, label, size=30) -> float:
        """チェック欄（□＋ラベル）を描き、ラベルの右端の x を返す"""
        self.d.rectangle((x, y, x + size, y + size), outline=LINE, width=3)
        self.text((x + size + 10, y - 2), label, size=size)
        return x + size + 10 + font(GOTHIC, size).getlength(label)

    # --- 手書き風の記入 ---------------------------------------------------
    def hand(self, xy, s, size=40, color=INK) -> None:
        """1文字ずつ大きさと高さを少し揺らし、行全体を少し傾けて描く"""
        x, y = xy
        layer = Image.new("RGBA", (int(size * len(s) * 1.3) + 40, int(size * 2)), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        cx = 10.0
        for ch in s:
            f = font(HAND, max(8, int(size * self.rng.uniform(0.93, 1.07))))
            d.text((cx, size * 0.35 + self.rng.uniform(-size * 0.06, size * 0.06)), ch, font=f, fill=color)
            cx += f.getlength(ch) * self.rng.uniform(0.95, 1.04)
        layer = layer.crop((0, 0, int(cx) + 10, layer.height))
        layer = layer.rotate(self.rng.uniform(-0.7, 0.7), resample=Image.BICUBIC, expand=True)
        self.ink.alpha_composite(layer, (int(x) - 10, int(y - size * 0.35)))

    def check(self, x, y, size=30) -> None:
        """チェック欄に手書きのレ点を入れる"""
        d = ImageDraw.Draw(self.ink)
        j = lambda v: v + self.rng.uniform(-2, 2)  # noqa: E731
        d.line([(j(x + 4), j(y + size * 0.5)), (j(x + size * 0.4), j(y + size - 2)),
                (j(x + size + 8), j(y - 8))], fill=INK, width=5, joint="curve")

    def pen(self, points, width=4) -> None:
        """手で引いた線（点ごとに少し揺らす）"""
        d = ImageDraw.Draw(self.ink)
        pts = [(px + self.rng.uniform(-1.5, 1.5), py + self.rng.uniform(-1.5, 1.5)) for px, py in points]
        d.line(pts, fill=INK, width=width, joint="curve")

    # --- 出力 -------------------------------------------------------------
    def blank(self) -> Image.Image:
        return self.base.convert("RGB")

    def scanned(self) -> Image.Image:
        """記入を重ね、スキャンしたように傾き・ノイズ・紙の色・ぼけを加える"""
        page = Image.alpha_composite(self.base, self.ink).convert("RGB")
        page = page.rotate(self.rng.uniform(-0.5, 0.5), resample=Image.BICUBIC, fillcolor=(255, 255, 255))
        arr = np.asarray(page).astype(np.float32)
        arr = arr * np.array([0.985, 0.975, 0.95]) + 2          # 紙の黄ばみ
        arr += np.random.default_rng(self.rng.randrange(1 << 30)).normal(0, 6, arr.shape)
        page = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        return page.filter(ImageFilter.GaussianBlur(0.6))


def save_pdf(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PDF", resolution=DPI)
    print(path.relative_to(ROOT))


def save_preview(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.resize((W // 2, H // 2), Image.LANCZOS).save(path, quality=85)
    print(path.relative_to(ROOT))


FICTION_NOTE = "※ハンズオン用の架空の資料です。実在の会社・様式・車両とは関係ありません。"

# 修理見積書の明細（作業部位, 区分, 部品代, 工賃）。リアバンパーは前部の事故と合わない項目として入れている
ESTIMATE_ITEMS = [
    ("フロントバンパー", "交換", 98000, 18000),
    ("右ヘッドランプ", "交換", 145000, 12000),
    ("右フロントフェンダー", "板金", None, 35000),
    ("フロント廻り", "塗装", None, 62000),
    ("リアバンパー（すり傷）", "補修", None, 28000),
]


def repair_estimate() -> Form:
    f = Form(seed=1106)
    f.text((W / 2, 110), "御　見　積　書", size=72, bold=True, anchor="ma")
    f.text((W - 400, 230), "No.", size=30)
    f.hline(W - 400, W - 120, 275)
    f.text((W - 400, 300), "見積日", size=30)
    f.hline(W - 400, W - 120, 345)

    # 宛名と工場
    f.hline(120, 760, 330, width=3)
    f.text((770, 290), "様", size=40)
    f.text((120, 360), "下記のとおりお見積り申し上げます。", size=30)
    f.text((W - 120, 400), "（架空）みなと自動車整備", size=40, bold=True, anchor="ra")
    f.text((W - 120, 460), "東京都品川区港南（架空）1-2-3", size=28, anchor="ra")
    f.text((W - 120, 500), "TEL 03-0000-0000", size=28, anchor="ra")
    f.text((W - 470, 550), "担当", size=28)
    f.hline(W - 400, W - 260, 590)

    # 車両
    y0 = 640
    f.box(120, y0, W - 120, y0 + 180)
    f.hline(120, W - 120, y0 + 90)
    for x in (300, 830, 1010):
        f.vline(x, y0, y0 + 180)
    for (x, y, s) in [(140, y0 + 28, "車　名"), (850, y0 + 28, "登録番号"),
                      (140, y0 + 118, "車体の色"), (850, y0 + 118, "入 庫 日")]:
        f.text((x, y), s, size=30)

    # 明細
    t0 = 880
    cols = [120, 210, 800, 980, 1260, W - 120]
    f.box(cols[0], t0, cols[-1], t0 + 80 + 9 * 80)
    for i, s in enumerate(["No", "作業部位・内容", "区分", "部品代（円）", "工賃（円）"]):
        f.text(((cols[i] + cols[i + 1]) / 2, t0 + 24), s, size=30, bold=True, anchor="ma")
    for r in range(1, 10):
        f.hline(cols[0], cols[-1], t0 + 80 * r)
    for x in cols[1:-1]:
        f.vline(x, t0, t0 + 80 + 9 * 80)
    for r in range(1, 10):
        f.text(((cols[0] + cols[1]) / 2, t0 + 80 * r + 24), str(r), size=28, anchor="ma")

    # 合計欄
    s0 = t0 + 80 + 9 * 80 + 40
    labels = ["部品代 計", "工賃 計", "小　計", "消費税（10%）", "合計金額"]
    for i, s in enumerate(labels):
        y = s0 + 75 * i
        f.box(900, y, W - 120, y + 75, width=2)
        f.vline(1180, y, y + 75)
        f.text((920, y + 20), s, size=30, bold=(s == "合計金額"))
    f.text((120, s0), "備考", size=30, bold=True)
    f.box(120, s0 + 50, 860, s0 + 375, width=2)
    f.text((120, H - 110), FICTION_NOTE, size=24)
    return f


def fill_repair_estimate(f: Form) -> None:
    f.hand((440, 260), "安心 太郎", size=52)
    f.hand((W - 330, 225), "2611-0418", size=36)
    f.hand((W - 290, 295), "2026年11月6日", size=36)
    f.hand((W - 360, 540), "港", size=40)
    # 工場の印（赤い丸。社名に重ならない位置）
    d = ImageDraw.Draw(f.ink)
    d.ellipse((W - 235, 525, W - 135, 625), outline=RED, width=5)
    d.text((W - 185, 575), "港", font=font(GOTHIC_BOLD, 44), fill=RED, anchor="mm")

    y0 = 640
    f.hand((330, y0 + 22), "Cクラス セダン", size=42)
    f.hand((1030, y0 + 22), "品川000あ0002", size=42)
    f.hand((330, y0 + 112), "シルバー", size=42)
    f.hand((1030, y0 + 112), "2026年11月5日", size=42)

    t0 = 880
    for r, (part, kind, parts_yen, labor_yen) in enumerate(ESTIMATE_ITEMS, start=1):
        y = t0 + 80 * r + 14
        f.hand((230, y), part, size=40)
        f.hand((850, y), kind, size=40)
        f.hand((1010, y), f"{parts_yen:,}" if parts_yen else "―", size=40)
        f.hand((1290, y), f"{labor_yen:,}", size=40)

    parts_total = sum(p or 0 for _, _, p, _ in ESTIMATE_ITEMS)
    labor_total = sum(l for _, _, _, l in ESTIMATE_ITEMS)
    subtotal = parts_total + labor_total
    tax = subtotal // 10
    s0 = t0 + 80 + 9 * 80 + 40
    for i, v in enumerate([parts_total, labor_total, subtotal, tax, subtotal + tax]):
        f.hand((1210, s0 + 75 * i + 14), f"¥{v:,}", size=42)
    f.hand((140, s0 + 75), "部品の取り寄せに約1週間", size=38)
    f.hand((140, s0 + 140), "修理期間は約10日の見込み", size=38)


def accident_report_form() -> Form:
    f = Form(seed=1104)
    f.text((W / 2, 90), "保険金請求書 兼 事故状況報告書", size=60, bold=True, anchor="ma")
    f.text((W / 2, 175), "1日自動車保険（ハンズオン用の架空の様式）", size=28, anchor="ma")
    f.text((W - 590, 235), "記入日", size=28)

    def section(y, title, height) -> None:
        f.box(100, y, W - 100, y + height)
        f.d.rectangle((100, y, 380, y + height), fill=(232, 236, 242, 255), outline=LINE, width=3)
        f.text((120, y + 18), title, size=28, bold=True)

    # 1 ご契約者
    y = 280
    section(y, "1 ご契約者", 230)
    for i, s in enumerate(["証券番号", "フリガナ", "お名前", "お電話"]):
        f.text((410, y + 18 + 55 * i), s, size=28)
        f.hline(560, W - 130, y + 52 + 55 * i)

    # 2 事故の日時・場所
    y = 530
    section(y, "2 事故の日時\n　 と場所", 230)
    f.text((410, y + 20), "日時", size=28)
    # 数字を書く欄を空けて、年・月・日・時・分のラベルだけを印字する
    for x, s in [(680, "年"), (790, "月"), (880, "日"), (1280, "時"), (1390, "分ごろ")]:
        f.text((x, y + 20), s, size=28)
    f.checkbox(940, y + 20, "午前")
    f.checkbox(1090, y + 20, "午後")
    f.text((410, y + 90), "場所", size=28)
    f.hline(560, W - 130, y + 125)
    f.text((410, y + 160), "天候", size=28)
    x = f.checkbox(560, y + 160, "晴れ")
    f.pos["くもり"] = x + 40      # 記入で印を付ける位置（事故写真の空に合わせて「くもり」にする）
    x = f.checkbox(x + 40, y + 160, "くもり")
    x = f.checkbox(x + 40, y + 160, "雨")
    f.checkbox(x + 40, y + 160, "その他")

    # 3 運転していた車と相手
    y = 780
    section(y, "3 車と相手", 300)
    f.text((410, y + 20), "運転していた車", size=28)
    x = f.checkbox(650, y + 20, "借りた車")
    f.checkbox(x + 40, y + 20, "その他")
    f.text((410, y + 80), "登録番号", size=28)
    f.hline(560, 1000, y + 115)
    f.text((1030, y + 80), "所有者", size=28)
    f.hline(1140, W - 130, y + 115)
    f.text((410, y + 150), "相手の車", size=28)
    f.hline(560, W - 130, y + 185)
    f.text((410, y + 220), "相手の保険会社", size=28)
    f.hline(640, W - 130, y + 255)

    # 4 警察・けが
    y = 1100
    section(y, "4 警察・けが", 160)
    f.text((410, y + 20), "警察への届出", size=28)
    x = f.checkbox(620, y + 20, "あり")
    f.checkbox(x + 40, y + 20, "なし")
    f.text((960, y + 20), "受理番号", size=28)
    f.hline(1090, W - 130, y + 55)
    f.text((410, y + 95), "けが人", size=28)
    x = f.checkbox(620, y + 95, "なし")
    f.checkbox(x + 40, y + 95, "あり（　　　　　　　　　）")

    # 5 事故の状況
    y = 1280
    section(y, "5 事故の状況\n（くわしく）", 330)
    for i in range(5):
        f.hline(410, W - 130, y + 70 + 60 * i)

    # 6 略図
    y = 1630
    section(y, "6 略図", 330)

    # 7 ご請求・ご相談の内容
    y = 1980
    section(y, "7 ご請求・\n　 ご相談", 150)
    x = f.checkbox(410, y + 25, "法律相談費用")
    x = f.checkbox(x + 40, y + 25, "弁護士費用")
    f.checkbox(x + 40, y + 25, "搭乗者傷害")
    f.checkbox(410, y + 90, "その他（")
    f.text((W - 140, y + 88), "）", size=30, anchor="ra")

    f.text((100, H - 160), "上記のとおり相違ありません。　お名前（自署）", size=28)
    f.hline(720, 1200, H - 120)
    f.text((100, H - 80), FICTION_NOTE, size=24)
    return f


def fill_accident_report_form(f: Form) -> None:
    f.hand((W - 480, 222), "2026年11月4日", size=36)
    y = 280
    for i, s in enumerate(["A1D-261103-0001", "アンシン タロウ", "安心 太郎", "090-XXXX-XXXX"]):
        f.hand((590, y + 8 + 55 * i), s, size=40 if i != 2 else 44)

    y = 530
    f.hand((572, y + 12), "2026", size=38)
    f.hand((722, y + 12), "11", size=38)
    f.hand((832, y + 12), "3", size=38)
    f.check(1090, y + 20)
    f.hand((1240, y + 12), "3", size=38)
    f.hand((1325, y + 12), "20", size=38)
    f.hand((580, y + 82), "東京都品川区（架空）港南1丁目の交差点の手前", size=38)
    f.check(f.pos["くもり"], y + 160)

    y = 780
    f.check(650, y + 20)
    f.hand((580, y + 72), "品川000あ0002", size=40)
    f.hand((1160, y + 72), "友人（車を借りました）", size=38)
    f.hand((580, y + 142), "白いワンボックス車（相手の方の連絡先は控えています）", size=36)
    f.hand((660, y + 212), "〇〇損保（架空）", size=38)

    y = 1100
    f.check(620, y + 20)
    f.hand((1110, y + 12), "1103-000123", size=38)
    f.check(620, y + 95)

    y = 1280
    lines = [
        "片側2車線の道をまっすぐ走っていたところ、交差点の手前で",
        "対向車線の白いワンボックス車がセンターラインをはみ出して",
        "きて、私の車の右前（バンパーとライトのあたり）にぶつかり",
        "ました。ブレーキをかけましたが、よけきれませんでした。",
    ]
    for i, s in enumerate(lines):
        f.hand((420, y + 22 + 60 * i), s, size=38)

    # 略図：道路（センターラインは破線）、自分の車は右向き、相手の車は左向きにはみ出してくる
    y = 1630
    x0, x1 = 430, W - 160
    f.pen([(x0, y + 70), (x1, y + 70)])
    f.pen([(x0, y + 300), (x1, y + 300)])
    for xs in range(x0, x1, 70):
        f.pen([(xs, y + 185), (xs + 35, y + 185)], width=3)
    f.pen([(720, y + 210), (880, y + 210), (880, y + 270), (720, y + 270), (720, y + 210)])
    f.hand((745, y + 222), "自分", size=32)
    f.pen([(890, y + 240), (980, y + 240)], width=4)
    f.pen([(965, y + 228), (982, y + 240), (965, y + 252)], width=4)
    f.pen([(1080, y + 120), (1250, y + 140), (1243, y + 200), (1073, y + 180), (1080, y + 120)])
    f.hand((1110, y + 135), "相手", size=32)
    f.pen([(1065, y + 170), (995, y + 205)], width=4)
    f.pen([(1012, y + 192), (993, y + 207), (1016, y + 210)], width=4)
    f.pen([(985, y + 200), (1015, y + 230)], width=5)
    f.pen([(1015, y + 200), (985, y + 230)], width=5)
    f.hand((1300, y + 95), "↑交差点", size=32)

    y = 1980
    f.check(410, y + 25)
    f.hand((600, y + 82), "示談の進め方を行政書士さんに相談したい", size=36)

    f.hand((760, H - 175), "安心 太郎", size=48)


def write_eml(path: Path, sender: str, to: str, cc: str | None, sent: datetime, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Date"] = format_datetime(sent)
    msg["Subject"] = subject
    msg["Message-ID"] = f"<{sent.strftime('%Y%m%d%H%M')}.handson@example.com>"
    msg.set_content(body, charset="utf-8", cte="8bit")
    path.write_bytes(bytes(msg))
    print(path.relative_to(ROOT))


MAIL_CUSTOMER = """事故受付センター ご担当者様

昨日（11月3日）の15時20分ごろに起きた事故について、補足とご相談です。
証券番号は A1D-261103-0001、運転していたのは友人から借りた車（品川000あ0002）です。

【補足】
・相手は白いワンボックス車で、相手の方は「センターラインを越えてしまった」と話していました。
・けが人はいません。警察には届け出ています（受理番号は事故状況報告書に書きました）。
・事故の写真は、昨日代理店（安心保険サービス）経由でお送りしました。

【ご相談】
1. 車は友人のものなので、どこの修理工場に出せばよいでしょうか。近くのみなと自動車整備さんに見積もりをお願いしています。
2. 修理の間、代わりの車は用意してもらえますか。
3. 昨日の夜、相手の保険会社から電話がありました。どのように対応すればよいでしょうか。
4. 示談の進め方について、行政書士さんに相談したいと考えています。費用は保険の対象になりますか。

よろしくお願いいたします。

安心 太郎
090-XXXX-XXXX

※このメールはハンズオン用の架空のメールです。
"""

MAIL_SHOP = """事故受付センター ご担当者様

いつもお世話になっております。みなと自動車整備の港です。
安心様よりご依頼のありました、品川000あ0002（Cクラス セダン・シルバー）の修理見積書を、本日郵送いたしました。
お車は11月5日にお預かりしております。

・フロントバンパーと右ヘッドランプは交換、右フロントフェンダーは板金で対応する見込みです。
・リアバンパーのすり傷は、入庫時の点検で見つけたものです。今回の事故との関係は分かりませんが、
  オーナー様のご希望があれば同時に補修できるよう、見積に含めております。
・部品の取り寄せに1週間ほど、修理に約10日いただく見込みです。

ご確認のほど、よろしくお願いいたします。

（架空）みなと自動車整備　港 一郎
TEL 03-0000-0000

※このメールはハンズオン用の架空のメールです。
"""


def main() -> None:
    est = repair_estimate()
    save_pdf(est.blank(), FORMS / "repair_estimate_blank.pdf")
    fill_repair_estimate(est)
    scan = est.scanned()
    save_pdf(scan, DOCS / "repair_estimate_scan.pdf")
    save_preview(scan, IMAGES / "repair_estimate_scan.jpg")

    form = accident_report_form()
    save_pdf(form.blank(), FORMS / "accident_report_form_blank.pdf")
    fill_accident_report_form(form)
    scan = form.scanned()
    save_pdf(scan, DOCS / "accident_report_form_scan.pdf")
    save_preview(scan, IMAGES / "accident_report_form_scan.jpg")

    write_eml(DOCS / "mail_customer_20261104.eml",
              "安心 太郎 <anshin.taro@example.com>",
              "事故受付センター（架空） <jiko-uketsuke@example.com>", None,
              datetime(2026, 11, 4, 9, 12, tzinfo=JST),
              "11月3日の事故について（証券番号 A1D-261103-0001）", MAIL_CUSTOMER)
    write_eml(DOCS / "mail_shop_20261106.eml",
              "（架空）みなと自動車整備 港 一郎 <front@minato-seibi.example.com>",
              "事故受付センター（架空） <jiko-uketsuke@example.com>",
              "安心 太郎 <anshin.taro@example.com>",
              datetime(2026, 11, 6, 17, 40, tzinfo=JST),
              "修理見積書送付の件（品川000あ0002 Cクラス セダン）", MAIL_SHOP)


if __name__ == "__main__":
    main()
