"""アプリのアイコンを描く（pip install pillow）。水面に立つヘラウキのトップと波紋。

    python ios/tools/make_icon.py

竿アプリは昼の緑、iPhone だけで遊ぶアプリは朝焼けの水面にして、並べても見分けられるようにする。
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

IOS = Path(__file__).resolve().parents[1]
ICONS = {  # 書き出し先: (水面の色, 遠くの色)
    IOS / "TheAwaseRod/Assets.xcassets/AppIcon.appiconset/icon.png": ((62, 116, 104), (12, 30, 28)),
    IOS / "TheAwase/Assets.xcassets/AppIconSolo.appiconset/icon.png": ((214, 128, 84), (26, 30, 58)),
}
S = 2048  # 2 倍で描いて縮める
WATER = 1300
CX = S // 2
BANDS = [(240, 236, 222), (226, 62, 48), (242, 200, 60), (54, 160, 96), (226, 62, 48)]


def draw(out: Path, near: tuple, far: tuple) -> None:
    img = Image.new("RGB", (S, S))
    d = ImageDraw.Draw(img)
    for y in range(S):
        u = abs(y - WATER) / WATER
        d.line([(0, y), (S, y)], fill=tuple(int(a + (b - a) * min(u, 1)) for a, b in zip(near, far)))
    rings = Image.new("RGBA", (S, S))
    r = ImageDraw.Draw(rings)
    for k, (w, a) in enumerate(((300, 230), (560, 130), (840, 65))):
        h = w * 0.27
        r.ellipse([CX - w, WATER - h, CX + w, WATER + h], outline=(226, 240, 228, a), width=26 - 5 * k)
    img.paste(rings, (0, 0), rings)
    # 水に映った影
    ref = Image.new("RGBA", (S, S))
    r = ImageDraw.Draw(ref)
    step, half = 196, 62
    for i, c in enumerate(reversed(BANDS[-3:])):
        r.rectangle([CX - half, WATER + i * step, CX + half, WATER + (i + 1) * step], fill=(*c, 95 - 30 * i))
    ref = ref.filter(ImageFilter.GaussianBlur(14))
    img.paste(ref, (0, 0), ref)
    top = WATER - step * len(BANDS)
    for i, c in enumerate(BANDS):
        d.rounded_rectangle([CX - half, top + i * step, CX + half, top + (i + 1) * step + (0 if i else 40)],
                            radius=half if i == 0 else 0, fill=c)
        if i:
            d.rectangle([CX - half, top + i * step - 9, CX + half, top + i * step + 9], fill=(18, 24, 24))
    shade = Image.new("RGBA", (S, S))
    ImageDraw.Draw(shade).rectangle([CX + 14, top + step, CX + half, WATER], fill=(0, 0, 0, 55))
    img.paste(shade, (0, 0), shade)
    img.resize((1024, 1024), Image.LANCZOS).save(out)


if __name__ == "__main__":
    for path, colors in ICONS.items():
        draw(path, *colors)
