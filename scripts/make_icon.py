"""把 ``assets/brand/icon-tile-1024.png`` 打成多档 PNG 与 ``yunsun.ico``。

用法::

    python scripts/make_icon.py

做三件事：

1. 白底去透明（对近白像素做线性过渡，保住抗锯齿边缘）
2. 裁到内容边界并居中成正方形，生成 ``icon-master-1024.png``
3. 预乘 alpha 后逐档缩放，写 ``icon-tile-{256,128,64,48,32,16}.png`` 与仓库根的
   ``yunsun.ico``（16/32/48/64/128/256 六档）

为什么要预乘：直接对 RGBA 做 LANCZOS，透明像素里的白色会渗到边缘，小图标看着发灰。
"""
from __future__ import annotations

import os

from PIL import Image, ImageChops

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "brand", "icon-tile-1024.png")
OUT_DIR = os.path.join(ROOT, "assets", "brand")
ICO_PATH = os.path.join(ROOT, "yunsun.ico")
# 白底版：透明圆角外填白。桌面快捷方式用这个 —— 透明底贴深色壁纸会「融进去」，
# 看着像没有底板。程序窗口 / 任务栏 / 托盘仍用透明版（那些背景色由系统给）。
ICO_WHITE_PATH = os.path.join(ROOT, "yunsun-white.ico")
SIZES = [256, 128, 64, 48, 32, 16]


def cutout_white(src: Image.Image) -> Image.Image:
    """白底转透明；近白像素按距离做线性过渡，边缘不留白边。"""
    rgb = src.convert("RGB")
    w, h = rgb.size
    px = rgb.load()
    alpha = Image.new("L", rgb.size, 0)
    ap = alpha.load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            d = max(255 - r, 255 - g, 255 - b)
            if d <= 6:
                ap[x, y] = 0
            elif d >= 40:
                ap[x, y] = 255
            else:
                ap[x, y] = int((d - 6) * 255 / 34)
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def square_master(img: Image.Image, side_px: int = 1024) -> Image.Image:
    """裁到内容边界 + 1% 外扩，居中放进正方形画布。"""
    bbox = img.split()[3].getbbox()
    if not bbox:
        return img.resize((side_px, side_px), Image.LANCZOS)
    pad = max(1, int(min(bbox[2] - bbox[0], bbox[3] - bbox[1]) * 0.01))
    box = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
           min(img.size[0], bbox[2] + pad), min(img.size[1], bbox[3] + pad))
    cropped = img.crop(box)
    side = max(cropped.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(cropped, ((side - cropped.size[0]) // 2,
                           (side - cropped.size[1]) // 2))
    return canvas.resize((side_px, side_px), Image.LANCZOS)


def resize_premultiplied(img: Image.Image, size: int) -> Image.Image:
    """预乘 alpha 后缩放，再反预乘 —— 否则透明边缘渗白。"""
    alpha = img.split()[3].resize((size, size), Image.LANCZOS)
    premul = ImageChops.multiply(
        img.convert("RGB"),
        Image.merge("RGB", (img.split()[3],) * 3)).resize((size, size),
                                                          Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    a_px, o_px, pm_px = alpha.load(), out.load(), premul.load()
    for y in range(size):
        for x in range(size):
            a = a_px[x, y]
            if a == 0:
                continue
            r, g, b = pm_px[x, y]
            o_px[x, y] = (min(255, r * 255 // a), min(255, g * 255 // a),
                          min(255, b * 255 // a), a)
    return out


def on_white(img: Image.Image) -> Image.Image:
    """把透明图压在纯白上，得到不透明版本（圆角外是白，不是透明）。"""
    canvas = Image.new("RGBA", img.size, (255, 255, 255, 255))
    canvas.alpha_composite(img)
    return canvas


def main() -> int:
    src = Image.open(SRC)
    master = square_master(cutout_white(src))
    master.save(os.path.join(OUT_DIR, "icon-master-1024.png"))

    images = {}
    for size in SIZES:
        images[size] = resize_premultiplied(master, size)
        images[size].save(os.path.join(OUT_DIR, f"icon-tile-{size}.png"))

    # ICO 由最大的一档写出，其余档位一起塞进去
    images[256].save(ICO_PATH, format="ICO",
                     sizes=[(s, s) for s in SIZES])
    print(f"[+] {ICO_PATH} ({os.path.getsize(ICO_PATH)} bytes, "
          f"{len(SIZES)} 档)")

    # 白底版：桌面快捷方式用（透明底贴深色壁纸会融进去，看着没底板）
    white_images = {s: on_white(images[s]) for s in SIZES}
    white_images[256].save(ICO_WHITE_PATH, format="ICO",
                           sizes=[(s, s) for s in SIZES])
    print(f"[+] {ICO_WHITE_PATH} ({os.path.getsize(ICO_WHITE_PATH)} bytes, "
          f"白底 {len(SIZES)} 档)")

    for size in SIZES:
        print(f"    assets/brand/icon-tile-{size}.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
