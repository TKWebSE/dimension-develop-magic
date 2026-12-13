"""アプリのアイコン(assets/icon.ico と icon.png)を作る。図柄は自作(黒×金の魔法陣と中央のクリスタル)。

使い方: python scripts/make_icon.py   (Pillow が必要。通常のビルドでは不要で、できあがった ico を使う)
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 1024                      # 描画サイズ(縮小して滑らかにする)
GOLD, GOLD_DK = (232, 190, 92), (150, 112, 40)
OUT = Path(__file__).resolve().parent.parent / "assets"


def polar(c, r, deg):
    a = math.radians(deg)
    return (c + r * math.cos(a), c + r * math.sin(a))


def glow(size, center, radius, color, alpha):
    """中心から外へ薄れる光。"""
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse((center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius),
                                  fill=(*color, alpha))
    return layer.filter(ImageFilter.GaussianBlur(radius / 2.2))


def draw() -> Image.Image:
    c = S / 2
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    d.ellipse((0, 0, S, S), fill=(8, 6, 14, 255))                                    # 黒い土台
    base = Image.alpha_composite(base, glow((S, S), (c, c), 330, (123, 63, 228), 170))   # 中央の紫の光
    d = ImageDraw.Draw(base)
    for r, w, col in ((486, 18, GOLD), (452, 6, GOLD_DK), (400, 8, GOLD_DK)):         # 魔法陣の三重の輪
        d.ellipse((c - r, c - r, c + r, c + r), outline=col, width=w)
    for off in (0, 180):                                                             # 重なる三角形
        d.polygon([polar(c, 400, off - 90 + k * 120) for k in range(3)], outline=GOLD_DK, width=9)
    for k in range(6):                                                               # 頂点の宝珠
        x, y = polar(c, 400, -90 + k * 60)
        d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=(8, 6, 14, 255), outline=GOLD, width=7)
    # クリスタル(面ごとに明暗を付けて立体にする)
    top, right, bottom, left, mid = (c, c - 285), (c + 160, c), (c, c + 285), (c - 160, c), (c, c)
    facets = [((top, right, mid), (178, 128, 255)), ((top, mid, left), (222, 190, 255)),
              ((bottom, right, mid), (84, 44, 170)), ((bottom, mid, left), (122, 70, 214))]
    crystal = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    cd = ImageDraw.Draw(crystal)
    for pts, col in facets:
        cd.polygon(pts, fill=(*col, 255))
    cd.polygon((top, (c + 40, c - 110), (c - 20, c - 40)), fill=(255, 255, 255, 120))   # 上面のハイライト
    cd.polygon((top, right, bottom, left), outline=GOLD, width=13)
    cd.line((top, mid, bottom), fill=GOLD, width=5)
    cd.line((left, mid, right), fill=GOLD, width=5)
    base = Image.alpha_composite(base, glow((S, S), (c, c), 230, (190, 140, 255), 110))  # クリスタルの発光
    return Image.alpha_composite(base, crystal)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    big.save(OUT / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    print("作成:", OUT)
