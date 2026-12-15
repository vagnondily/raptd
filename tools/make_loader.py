# -*- coding: utf-8 -*-
"""Dessine le chargement « orbites néon » du skin (2.15.0) : des arcs cyan, violet et orange qui
tournent autour du logo, chacun dans sa propre image. Le skin les fait tourner à des vitesses et
dans des sens différents (animation « rotate » de Kodi) : aucune image animée à décoder, presque
rien à faire pour une petite box comme la Mi Box 2.

    python3 tools/make_loader.py   → skin.raketaflow/media/loader/*.png
    (halo.png : le fond sans bords sous le chargement, 2.16.4)
"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'skin.raketaflow', 'media', 'loader')
SIZE = 360            # taille finale (affichée de 90 à 240 points selon l'écran)
SCALE = 4             # dessin 4 fois plus grand puis réduit : bords lisses

CYAN = (46, 222, 240)
VIOLET = (139, 92, 246)
ORANGE = (255, 176, 64)


def _canvas():
    return Image.new('RGBA', (SIZE * SCALE, SIZE * SCALE), (0, 0, 0, 0))


def _arc(draw, radius, start, span, width, color, fade=True, steps=90):
    """Arc de « span » degrés à partir de « start » ; sa queue s'efface (comète)."""
    c = SIZE * SCALE / 2.0
    r = radius * SCALE
    box = (c - r, c - r, c + r, c + r)
    for i in range(steps):
        a0 = start + span * i / steps
        a1 = start + span * (i + 1) / steps + 0.6
        alpha = int(35 + 220 * ((i + 1) / steps) ** 1.1) if fade else 255
        draw.arc(box, a0, a1, fill=color + (alpha,), width=int(width * SCALE))


def _dot(draw, radius, angle, size, color):
    c = SIZE * SCALE / 2.0
    x = c + radius * SCALE * math.cos(math.radians(angle))
    y = c + radius * SCALE * math.sin(math.radians(angle))
    s = size * SCALE
    draw.ellipse((x - s, y - s, x + s, y + s), fill=color + (255,))
    s2 = s * 0.45
    draw.ellipse((x - s2, y - s2, x + s2, y + s2), fill=(255, 255, 255, 255))


def _glow(sharp, blur=7, strength=2.2):
    """Halo néon : la même forme, floutée et renforcée, sous le trait net."""
    halo = sharp.filter(ImageFilter.GaussianBlur(blur * SCALE))
    r, g, b, a = halo.split()
    a = a.point(lambda v: min(255, int(v * strength)))
    halo = Image.merge('RGBA', (r, g, b, a))
    return Image.alpha_composite(halo, sharp)


def _save(image, name):
    os.makedirs(OUT, exist_ok=True)
    image.resize((SIZE, SIZE), Image.LANCZOS).save(os.path.join(OUT, name), optimize=True)


def orbit(name, radius, span, width, color, dot, extra=None):
    image = _canvas()
    draw = ImageDraw.Draw(image)
    _arc(draw, radius, -90, span, width, color)
    if extra:
        extra(draw)
    _dot(draw, radius, -90 + span, dot, color)
    _save(_glow(image), name)


def track():
    """Les pistes fixes : un cercle de points et deux fins cercles, très discrets."""
    image = _canvas()
    draw = ImageDraw.Draw(image)
    c = SIZE * SCALE / 2.0
    for n in range(72):
        angle = math.radians(n * 5)
        r = 150 * SCALE
        x, y = c + r * math.cos(angle), c + r * math.sin(angle)
        s = 1.3 * SCALE
        draw.ellipse((x - s, y - s, x + s, y + s), fill=CYAN + (110,))
    for radius, color, alpha in ((126, VIOLET, 60), (100, CYAN, 45)):
        r = radius * SCALE
        draw.ellipse((c - r, c - r, c + r, c + r), outline=color + (alpha,), width=int(1.2 * SCALE))
    _save(_glow(image, blur=3, strength=1.0), 'track.png')


def halo(size=256, inner=0.25, strength=0.62):
    """Fond sous le chargement (2.16.4) : une tache sombre ronde dont le bord s'efface tout à fait,
    au lieu d'un carré. Le skin l'étire en ovale ; les textes restent lisibles sur une affiche
    claire ou une vidéo, sans cadre visible."""
    image = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    pixels = image.load()
    c = (size - 1) / 2.0
    for y in range(size):
        for x in range(size):
            r = math.hypot(x - c, y - c) / c
            t = min(1.0, max(0.0, (r - inner) / (1.0 - inner)))
            alpha = strength * (1.0 - (3 * t * t - 2 * t * t * t))
            pixels[x, y] = (8, 11, 22, int(round(255 * alpha)))
    os.makedirs(OUT, exist_ok=True)
    image.save(os.path.join(OUT, 'halo.png'), optimize=True)


def main():
    halo()
    track()
    orbit('cyan.png', 166, 210, 4.5, CYAN, 7)
    orbit('violet.png', 138, 150, 4.0, VIOLET, 5,
          extra=lambda d: _arc(d, 138, 110, 60, 2.0, VIOLET, fade=False))   # second trait, en face
    orbit('orange.png', 114, 115, 4.0, ORANGE, 6)
    print('écrit', OUT)


if __name__ == '__main__':
    main()
