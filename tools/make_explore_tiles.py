# -*- coding: utf-8 -*-
"""Tuiles 16:9 de la rangée « Explorer » de l'Accueil (plugin.video.raketaflow/resources/media/explore).

Une tuile par rubrique sortie du menu de gauche : l'icône de la rubrique (Material Symbols, comme le
menu) sur un fond sombre teinté. Pas de texte dans l'image : le nom traduit s'affiche sous la tuile.

Usage : python3 tools/make_explore_tiles.py --symbols <dossier material-symbols/package>
"""
import argparse
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from make_assets import ICONS, svg_icon  # noqa: E402

OUT = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'media', 'explore')
W, H, ICON = 640, 360, 150
# rubrique -> (icône du skin, teinte)
TILES = {
    'foryou': ('foryou', (150, 80, 255)),
    'docs': ('docs', (20, 170, 160)),
    'replay': ('replay', (240, 140, 40)),
    'guide': ('guide', (50, 120, 230)),
    'vstream': ('vstream', (0, 190, 225)),
    'extensions': ('extension', (80, 190, 90)),
    'mylist': ('mylist', (230, 60, 110)),
}
FILLED = {'extension'}


def tile(symbols, icon, tint):
    base = Image.new('RGB', (W, H), (10, 12, 22))
    glow = Image.new('RGB', (W, H), (0, 0, 0))
    draw = ImageDraw.Draw(glow)
    draw.ellipse((-W * 0.35, -H * 0.2, W * 0.85, H * 1.5), fill=tint)
    glow = glow.filter(ImageFilter.GaussianBlur(110))
    image = Image.blend(base, glow, 0.5).convert('RGBA')
    mark = svg_icon(symbols, ICONS[icon], ICON, fill=icon in FILLED)
    image.alpha_composite(mark, ((W - ICON) // 2, (H - ICON) // 2))
    return image.convert('RGB')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbols', required=True)
    args = parser.parse_args()
    os.makedirs(OUT, exist_ok=True)
    for key, (icon, tint) in TILES.items():
        path = os.path.join(OUT, key + '.jpg')
        tile(args.symbols, icon, tint).save(path, quality=84, optimize=True, progressive=True)
        print('écrit', os.path.relpath(path, ROOT), os.path.getsize(path))


if __name__ == '__main__':
    main()
