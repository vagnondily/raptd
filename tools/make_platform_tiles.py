# -*- coding: utf-8 -*-
"""Tuiles 16:9 de la rangée « Plateformes » (plugin.video.raketaflow/resources/media/platforms).

Le nom de la plateforme en texte (police Inter du skin) sur un fond sombre teinté : ce ne sont
pas les logos officiels, seulement des noms de catalogues.
Usage : python3 tools/make_platform_tiles.py
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))
from raketa.providers import PLATFORMS  # noqa: E402

OUT = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'media', 'platforms')
FONT = os.path.join(ROOT, 'skin.raketaflow', 'fonts', 'Inter-Bold.ttf')
W, H = 640, 360
TINTS = {
    'netflix': (214, 38, 61), 'prime': (31, 140, 230), 'disney': (60, 90, 220), 'apple': (150, 156, 166),
    'canal': (200, 200, 210), 'max': (110, 60, 255), 'paramount': (45, 108, 223), 'hulu': (28, 200, 120),
    'crunchyroll': (244, 117, 33),
}


def tile(key, name):
    tint = TINTS.get(key, (120, 120, 140))
    base = Image.new('RGB', (W, H), (10, 12, 22))
    glow = Image.new('RGB', (W, H), (0, 0, 0))
    draw = ImageDraw.Draw(glow)
    draw.ellipse((-W * 0.3, H * 0.15, W * 0.9, H * 1.6), fill=tint)
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    image = Image.blend(base, glow, 0.55)
    draw = ImageDraw.Draw(image)
    size = 78
    font = ImageFont.truetype(FONT, size)
    while draw.textlength(name, font=font) > W - 90 and size > 30:
        size -= 4
        font = ImageFont.truetype(FONT, size)
    width = draw.textlength(name, font=font)
    draw.text(((W - width) / 2, H / 2 - size * 0.62), name, font=font, fill=(245, 247, 252))
    draw.rounded_rectangle(((W - 90) / 2, H / 2 + size * 0.62, (W + 90) / 2, H / 2 + size * 0.62 + 8),
                           radius=4, fill=tint)
    return image


def main():
    os.makedirs(OUT, exist_ok=True)
    for key, name, _ids, _region, _anime in PLATFORMS:
        path = os.path.join(OUT, key + '.jpg')
        tile(key, name).save(path, quality=84, optimize=True, progressive=True)
        print('écrit', os.path.relpath(path, ROOT), os.path.getsize(path))


if __name__ == '__main__':
    main()
