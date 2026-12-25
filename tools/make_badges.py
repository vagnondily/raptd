#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pastilles des affiches et des vignettes : un petit rond avec une icône, sans texte.

Une seule image par pastille (fond et icône ensemble) : un seul élément à dessiner par affiche au
lieu de trois ou quatre, donc plus léger sur une petite box. Les icônes viennent de
skin.raketaflow/media/icons (Material Symbols, licence Apache 2.0).

    python3 tools/make_badges.py
"""
import os

from PIL import Image, ImageDraw

MEDIA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skin.raketaflow', 'media')
SIZE, ICON, ZOOM = 80, 48, 4            # affichée en 36 à 40 px : nette sur un écran 4K
INK, CYAN, WHITE, AMBER = (8, 11, 22), (46, 222, 240), (245, 247, 250), (255, 196, 61)
BADGES = {                              # nom : (icône, couleur de l'icône, fond, opacité du fond)
    'seen': ('tick', INK, CYAN, 255),              # déjà vu
    'playing': ('play', CYAN, INK, 225),            # série commencée
    'new': ('bell', INK, AMBER, 255),               # série suivie : un épisode vient de sortir
    'ready': ('bolt', INK, WHITE, 255),             # lien prêt : la lecture part tout de suite
    'saved': ('bookmark', WHITE, INK, 225),         # dans une de mes listes
    'offline': ('download', INK, CYAN, 255),        # téléchargé
    'downloading': ('downloading', CYAN, INK, 225),
}


def tick():
    """Coche simple aux bouts ronds (celle des icônes est déjà dans un rond)."""
    side = ICON * ZOOM
    shape = Image.new('L', (side, side), 0)
    draw, width = ImageDraw.Draw(shape), side // 8
    points = [(side * x, side * y) for x, y in ((0.17, 0.53), (0.40, 0.75), (0.83, 0.28))]
    draw.line(points, fill=255, width=width, joint='curve')
    for x, y in points:
        draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=255)
    return shape


def main():
    folder = os.path.join(MEDIA, 'badges')
    os.makedirs(folder, exist_ok=True)
    for name, (icon, tint, back, alpha) in sorted(BADGES.items()):
        big = Image.new('RGBA', (SIZE * ZOOM, SIZE * ZOOM), back + (0,))
        ImageDraw.Draw(big).ellipse((ZOOM, ZOOM, SIZE * ZOOM - ZOOM - 1, SIZE * ZOOM - ZOOM - 1), fill=back + (alpha,))
        badge = big.resize((SIZE, SIZE), Image.LANCZOS)
        shape = tick() if icon == 'tick' else Image.open(
            os.path.join(MEDIA, 'icons', icon + '.png')).convert('RGBA').split()[-1]
        shape = shape.resize((ICON, ICON), Image.LANCZOS)
        drawing = Image.new('RGBA', (SIZE, SIZE), tint + (0,))
        drawing.paste(Image.new('RGBA', (ICON, ICON), tint + (255,)), ((SIZE - ICON) // 2,) * 2, shape)
        Image.alpha_composite(badge, drawing).save(os.path.join(folder, name + '.png'), optimize=True)
    print('%d pastilles -> %s' % (len(BADGES), os.path.normpath(folder)))


if __name__ == '__main__':
    main()
