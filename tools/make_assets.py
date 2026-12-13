#!/usr/bin/env python3
"""Génère les images de Raketa Flow (logo, icônes, textures).

Dépendances (poste de développement uniquement, pas sur la box) :
  pip install pillow cairosvg
  npm pack @material-symbols/svg-400   (icônes Material Symbols, licence Apache-2.0)
  Police Inter ExtraBold (licence OFL) pour le logo.

Usage :
  python3 tools/make_assets.py --symbols <dossier material-symbols/package> --font <Inter-ExtraBold.otf>
"""
import argparse
import io
import os

import cairosvg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, 'skin.raketaflow')
MEDIA = os.path.join(SKIN, 'media')

ACCENT = (255, 77, 46)      # rouge-orangé « flamme »
ACCENT2 = (255, 176, 32)    # ambre
BG = (10, 10, 13)

# Icônes du menu et de l'interface : nom du fichier -> symbole Material.
ICONS = {
    'search': 'search', 'home': 'home', 'movies': 'movie', 'series': 'tv',
    'anime': 'animation', 'docs': 'public', 'replay': 'replay', 'livetv': 'live_tv',
    'mylist': 'playlist_add_check', 'continue': 'history', 'settings': 'settings',
    'vstream': 'explore', 'elementum': 'bolt', 'play': 'play_arrow', 'info': 'info',
    'check': 'check_circle', 'refresh': 'refresh', 'pause': 'pause', 'stop': 'stop',
    'next': 'skip_next', 'prev': 'skip_previous', 'subtitles': 'subtitles',
    'language': 'language', 'hd': 'hd', 'trending': 'local_fire_department',
    'back': 'arrow_back', 'chevron': 'chevron_right', 'grid': 'grid_view', 'list': 'list',
    'signal': 'signal_cellular_alt', 'rocket': 'rocket_launch',
}


def svg_icon(symbols, name, size, fill=True):
    """Rend un symbole Material en blanc sur fond transparent."""
    path = os.path.join(symbols, 'rounded', '%s%s.svg' % (name, '-fill' if fill else ''))
    if not os.path.exists(path):
        path = os.path.join(symbols, 'rounded', '%s.svg' % name)
    with open(path, 'rb') as handle:
        svg = handle.read().replace(b'<svg ', b'<svg fill="#ffffff" ', 1)
    png = cairosvg.svg2png(bytestring=svg, output_width=size, output_height=size)
    return Image.open(io.BytesIO(png)).convert('RGBA')


def gradient(size, start, end, horizontal=False):
    width, height = size
    image = Image.new('RGBA', size)
    draw = ImageDraw.Draw(image)
    steps = width if horizontal else height
    for i in range(steps):
        t = i / max(1, steps - 1)
        colour = tuple(int(start[c] + (end[c] - start[c]) * t) for c in range(len(start)))
        if horizontal:
            draw.line([(i, 0), (i, height)], fill=colour)
        else:
            draw.line([(0, i), (width, i)], fill=colour)
    return image


def rounded_mask(size, radius, scale=4):
    big = Image.new('L', (size[0] * scale, size[1] * scale), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, big.size[0] - 1, big.size[1] - 1],
                                          radius=radius * scale, fill=255)
    return big.resize(size, Image.LANCZOS)


def white_alpha(mask):
    """Image blanche dont la transparence suit le masque (pour colordiffuse / diffuse)."""
    white = Image.new('L', mask.size, 255)
    return Image.merge('RGBA', [white, white, white, mask])


def mark(symbols, size):
    """Logo carré : dégradé flamme, coins arrondis, fusée blanche."""
    big = gradient((size * 2, size * 2), ACCENT + (255,), ACCENT2 + (255,))
    big = big.rotate(-35, resample=Image.BICUBIC)
    tile = big.crop((size // 2, size // 2, size // 2 + size, size // 2 + size))
    out = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    out.paste(tile, (0, 0), rounded_mask((size, size), int(size * 0.24)))
    rocket = svg_icon(symbols, 'rocket_launch', int(size * 0.62))
    offset = (size - rocket.size[0]) // 2
    out.alpha_composite(rocket, (offset, offset))
    return out


def wordmark(symbols, font_path, height):
    """« RAKETA » blanc + « FLOW » en couleur, précédés du logo carré."""
    font = ImageFont.truetype(font_path, int(height * 0.62))
    mark_img = mark(symbols, height)
    gap = int(height * 0.28)
    words = [('RAKETA', (245, 245, 247, 255)), (' FLOW', ACCENT + (255,))]
    widths = [font.getbbox(text)[2] for text, _ in words]
    width = height + gap + sum(widths) + 8
    out = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    out.alpha_composite(mark_img, (0, 0))
    draw = ImageDraw.Draw(out)
    x = height + gap
    ascent, descent = font.getmetrics()
    y = (height - (ascent + descent)) // 2 + int(height * 0.02)
    for (text, colour), w in zip(words, widths):
        draw.text((x, y), text, font=font, fill=colour)
        x += w
    return out


def save(image, *parts):
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if path.endswith('.jpg'):
        image.convert('RGB').save(path, quality=86, optimize=True)
    else:
        image.save(path, optimize=True)
    print('écrit', os.path.relpath(path, ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbols', required=True)
    parser.add_argument('--font', required=True)
    args = parser.parse_args()

    filled = {'play', 'pause', 'stop', 'next', 'prev', 'check', 'info', 'rocket'}
    for name, symbol in ICONS.items():
        save(svg_icon(args.symbols, symbol, 64, fill=name in filled), MEDIA, 'icons', name + '.png')

    save(wordmark(args.symbols, args.font, 96), MEDIA, 'logo.png')
    save(mark(args.symbols, 128), MEDIA, 'logo_mark.png')

    # Icône des add-ons (512 px) : logo carré centré sur fond sombre.
    for target, symbol in (('skin.raketaflow', None), ('repository.raketaflow', None),
                           ('plugin.video.raketaflow', 'play')):
        icon = Image.new('RGBA', (512, 512), BG + (255,))
        icon.alpha_composite(mark(args.symbols, 360), (76, 76))
        save(icon, ROOT, target, 'resources', 'icon.png')

    # Fond par défaut : noir, halo flamme discret en haut à droite.
    fanart = Image.new('RGBA', (1920, 1080), BG + (255,))
    glow = Image.new('RGBA', (1920, 1080), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([1100, -500, 2500, 700], fill=ACCENT + (70,))
    fanart.alpha_composite(glow.filter(ImageFilter.GaussianBlur(220)))
    # Fond des écrans (sans logo, pour ne pas gêner les titres).
    save(fanart.resize((1280, 720), Image.LANCZOS), MEDIA, 'background.jpg')
    logo = wordmark(args.symbols, args.font, 120)
    fanart.alpha_composite(logo, ((1920 - logo.size[0]) // 2, 480))
    save(fanart, ROOT, 'skin.raketaflow', 'resources', 'fanart.jpg')

    # Textures d'interface (blanches, teintées par colordiffuse dans le skin).
    save(white_alpha(rounded_mask((64, 64), 14)), MEDIA, 'rounded.png')
    save(white_alpha(rounded_mask((64, 64), 32)), MEDIA, 'pill.png')
    big = Image.new('L', (256, 256), 0)
    draw = ImageDraw.Draw(big)
    draw.rounded_rectangle([0, 0, 255, 255], radius=64, fill=255)
    draw.rounded_rectangle([20, 20, 235, 235], radius=46, fill=0)
    ring = big.resize((64, 64), Image.LANCZOS)
    save(white_alpha(ring), MEDIA, 'focus_ring.png')
    save(white_alpha(rounded_mask((200, 300), 14)), MEDIA, 'mask_poster.png')
    save(white_alpha(rounded_mask((320, 180), 12)), MEDIA, 'mask_landscape.png')
    # Dégradés pour lisibilité du texte posé sur les images.
    save(gradient((960, 8), BG + (255,), BG + (0,), horizontal=True), MEDIA, 'fade_left.png')
    save(gradient((8, 540), BG + (0,), BG + (255,)), MEDIA, 'fade_bottom.png')
    save(gradient((8, 270), BG + (230,), BG + (0,)), MEDIA, 'fade_top.png')


if __name__ == '__main__':
    main()
