"""東京海上ホールディングス 統合レポート2026 から、Part 3 の 3-6（発展: グラフを読む）で使う2ページだけを抜き出す

元の PDF は78ページ・約17MB あり、ワークスペースとステージに置くには大きいため、使うページだけにする。
  - p.4  Tokio Marine At a Glance（TSR の折れ線、事業展開の地図、ランキング表）
  - p.44 中期経営計画（修正純利益の棒グラフと修正ROE の折れ線、中計の流れ）
抜き出した PDF では、この順に 1・2 ページ目（index 0・1）になる。

出典: https://www.tokiomarinehd.com/ir/download/Integrated_Report_2026_j.pdf
前提: mutool（MuPDF。pdfunite はページ間で共有する画像を重複して持ち、元より大きくなるため使わない）
使い方: python tools/make_ir_excerpt.py <ダウンロードした Integrated_Report_2026_j.pdf>
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PDF = ROOT / "data" / "docs" / "tmhd_integrated_report_2026_excerpt.pdf"
PAGES = [4, 44]   # 元の PDF のページ番号（1始まり）


def main(src: str) -> None:
    # -gggz: 使われていないオブジェクトを除き、ストリームを圧縮する
    subprocess.run(["mutool", "clean", "-gggz", src, str(OUT_PDF), ",".join(map(str, PAGES))], check=True)
    print(OUT_PDF, f"{OUT_PDF.stat().st_size / 1e6:.1f}MB", "pages:", PAGES)


if __name__ == "__main__":
    main(sys.argv[1])
