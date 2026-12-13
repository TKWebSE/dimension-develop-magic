"""アプリのアイコン(assets/icon.ico と icon.png)を作る。図柄は自作(黒×金の魔法陣と中央のクリスタル)。

使い方: python scripts/make_icon.py   (Pillow が必要。通常のビルドでは不要で、できあがった ico を使う)
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024                      # 描画サイズ(縮小して滑らかにする)
GOLD, GOLD_DK = (232, 190, 92), (150, 112, 40)
OUT = Path(__file__).resolve().parent.parent / "assets"


def polar(c, r, deg):
    a = math.radians(deg)
    return (c + r * math.cos(a), c + r * math.sin(a))


def draw() -> Image.Image:
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = S / 2
    d.ellipse((0, 0, S, S), fill=(10, 8, 18, 255))                                  # 黒い土台
    for r, w, col in ((480, 22, GOLD), (415, 10, GOLD_DK)):                          # 魔法陣の二重の輪
        d.ellipse((c - r, c - r, c + r, c + r), outline=col, width=w)
    for off in (0, 180):                                                             # 重なる三角形
        pts = [polar(c, 415, off - 90 + k * 120) for k in range(3)]
        d.polygon(pts, outline=GOLD_DK, width=10)
    cr = [(c, c - 270), (c + 150, c), (c, c + 270), (c - 150, c)]                    # クリスタル
    d.polygon(cr, fill=(120, 70, 200, 255), outline=GOLD, width=14)
    d.polygon([cr[0], cr[1], (c, c)], fill=(170, 120, 240, 255))                     # 面の明暗
    d.polygon([cr[0], (c, c), cr[3]], fill=(205, 165, 255, 255))
    d.polygon([cr[2], cr[1], (c, c)], fill=(78, 42, 150, 255))
    d.line([cr[0], (c, c), cr[2]], fill=GOLD, width=6)
    d.line([cr[3], (c, c), cr[1]], fill=GOLD, width=6)
    return im


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    big.save(OUT / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    print("作成:", OUT)
