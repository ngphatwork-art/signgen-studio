# -*- coding: utf-8 -*-
"""Xử lý ảnh, đặt tên file, manifest: phần không dính tới giao diện."""
import io
import json
import os
import re
import time

from PIL import Image, ImageDraw

MAX_INPUT_SIDE = 2048
ANGLE_NAMES = ["01_personalization", "02_size_fit", "03_craftsmanship",
               "04_display", "05_gift"]

# Tên file output trong <out_dir>/<SKU>/: ảnh main = 1.png, 5 góc = 2..6.png
MAIN_FILE = "1.png"


def angle_file(idx):
    """Tên file cho góc thứ idx (0..4) -> 2.png .. 6.png."""
    return f"{idx + 2}.png"


def load_main_image(path):
    """Đọc ảnh main, chuẩn hoá về PNG, cạnh dài <= 2048px (tiết kiệm token)."""
    with Image.open(path) as img:
        img = img.convert("RGB")
        longest = max(img.size)
        if longest > MAX_INPUT_SIDE:
            ratio = MAX_INPUT_SIDE / longest
            img = img.resize((int(img.width * ratio), int(img.height * ratio)),
                             Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def name_from_filename(path):
    """OLIVIA-001.jpg -> Olivia."""
    stem = os.path.splitext(os.path.basename(path))[0]
    first = re.split(r"[-_ ]", stem)[0]
    return first.capitalize() if first else stem


def save_png(data, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def upscale(png_bytes, target=2048):
    """Upscale bằng Pillow LANCZOS (baseline miễn phí)."""
    with Image.open(io.BytesIO(png_bytes)) as img:
        img = img.convert("RGB")
        if max(img.size) >= target:
            return png_bytes
        img = img.resize((target, target), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def upscale_aspect(png_bytes, target=2048):
    """Upscale GIỮ ĐÚNG TỈ LỆ (dùng cho ảnh main / ảnh tham chiếu).

    core.upscale() ép về hình vuông target×target vì ảnh API trả về luôn
    vuông; ảnh main là ảnh chụp biển thật (ngang/dọc), ép vuông sẽ bè biển.
    Cạnh dài -> target px, cạnh kia theo đúng tỉ lệ. Ảnh đã lớn hơn hoặc
    bằng target thì giữ nguyên.
    """
    with Image.open(io.BytesIO(png_bytes)) as img:
        img = img.convert("RGB")
        longest = max(img.size)
        if longest >= target:
            return png_bytes
        ratio = target / longest
        size = (max(1, round(img.width * ratio)),
                max(1, round(img.height * ratio)))
        img = img.resize(size, Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def write_manifest(sku_dir, entries):
    path = os.path.join(sku_dir, "manifest.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "images": entries}, f, ensure_ascii=False, indent=2)
    return path


def append_manifest(sku_dir, entry):
    path = os.path.join(sku_dir, "manifest.json")
    data = {"images": []}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    data.setdefault("images", []).append(entry)
    data["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def thumbnail(png_bytes, size=(520, 520)):
    """Trả về PIL.Image đã resize vừa khung để hiện preview."""
    with Image.open(io.BytesIO(png_bytes)) as img:
        img = img.convert("RGB")
        img.thumbnail(size, Image.LANCZOS)
        return img.copy()


def rounded_thumbnail(png_bytes, size=(520, 520), radius=12):
    """Như thumbnail nhưng bo góc (RGBA) — preview/thumbnail trông liền khối."""
    with Image.open(io.BytesIO(png_bytes)) as raw:
        img = raw.convert("RGB")
        img.thumbnail(size, Image.LANCZOS)
        img = img.copy()

    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1),
                                           radius=radius, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out
