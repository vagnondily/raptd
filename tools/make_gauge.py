#!/usr/bin/env python3
"""Jauge ronde du skin (« Préparation de l'épisode suivant ») : un anneau de fond et 21 arcs
(0 à 100 % par pas de 5 %), blancs, teintés dans le skin par colordiffuse. Plus la fine barre
qui la remplace une fois repliée (bar_track.png et bar_00.png à bar_20.png).

    python3 tools/make_gauge.py
"""
import math
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'skin.raketaflow', 'media', 'gauge')
SIZE = 112          # pixels (l'anneau est affiché en 112 × 112 dans un écran 1080p)
WIDTH = 9           # épaisseur de l'anneau
SCALE = 4           # dessiné en grand puis réduit : bords lisses
STEPS = 20          # 5 % par image


def _canvas():
    return Image.new('L', (SIZE * SCALE, SIZE * SCALE), 0)


def _box():
    pad = (WIDTH / 2.0 + 1) * SCALE
    return [pad, pad, SIZE * SCALE - pad, SIZE * SCALE - pad]


def _finish(mask, name):
    mask = mask.resize((SIZE, SIZE), Image.LANCZOS)
    white = Image.new('L', mask.size, 255)
    image = Image.merge('RGBA', [white, white, white, mask])
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    image.save(path, optimize=True)
    return path


def track():
    mask = _canvas()
    ImageDraw.Draw(mask).ellipse(_box(), outline=255, width=WIDTH * SCALE)
    return _finish(mask, 'track.png')


def arc(step):
    """Arc parti d'en haut, dans le sens des aiguilles d'une montre, bouts arrondis."""
    mask = _canvas()
    if step:
        draw = ImageDraw.Draw(mask)
        box = _box()
        sweep = 360.0 * step / STEPS
        draw.arc(box, -90, -90 + sweep, fill=255, width=WIDTH * SCALE)
        centre = SIZE * SCALE / 2.0
        radius = (box[2] - box[0]) / 2.0 - WIDTH * SCALE / 2.0
        cap = WIDTH * SCALE / 2.0
        for angle in (-90, -90 + sweep):
            x = centre + radius * math.cos(math.radians(angle))
            y = centre + radius * math.sin(math.radians(angle))
            draw.ellipse([x - cap, y - cap, x + cap, y + cap], fill=255)
    return _finish(mask, 'arc_%02d.png' % step)


BAR_W, BAR_H = 220, 6     # fine barre en haut à droite (jauge repliée)


def _bar(fill_w, name):
    """Barre aux bouts arrondis, remplie sur fill_w pixels depuis la gauche."""
    mask = Image.new('L', (BAR_W * SCALE, BAR_H * SCALE), 0)
    if fill_w > 0:
        width = max(BAR_H, fill_w) * SCALE
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, width - 1, BAR_H * SCALE - 1],
                                               radius=BAR_H * SCALE / 2.0, fill=255)
    mask = mask.resize((BAR_W, BAR_H), Image.LANCZOS)
    white = Image.new('L', mask.size, 255)
    image = Image.merge('RGBA', [white, white, white, mask])
    path = os.path.join(OUT, name)
    image.save(path, optimize=True)
    return path


def main():
    print('écrit', os.path.relpath(track(), ROOT))
    for step in range(STEPS + 1):
        print('écrit', os.path.relpath(arc(step), ROOT))
    print('écrit', os.path.relpath(_bar(BAR_W, 'bar_track.png'), ROOT))
    for step in range(STEPS + 1):
        print('écrit', os.path.relpath(_bar(int(round(BAR_W * step / float(STEPS))), 'bar_%02d.png' % step), ROOT))


if __name__ == '__main__':
    main()
