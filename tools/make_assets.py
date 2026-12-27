#!/usr/bin/env python3
"""Génère les icônes et textures d'interface de Raketa Flow (le logo : tools/make_brand.py).

Dépendances (poste de développement uniquement, pas sur la box) :
  pip install pillow cairosvg
  npm pack @material-symbols/svg-400   (icônes Material Symbols, licence Apache-2.0)

Usage :
  python3 tools/make_assets.py --symbols <dossier material-symbols/package>
"""
import argparse
import io
import os

import cairosvg
from PIL import Image, ImageChops, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, 'skin.raketaflow')
MEDIA = os.path.join(SKIN, 'media')
PLUGIN_MEDIA = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'skins', 'default', 'media')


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
    # Lecteur et nouvelles entrées
    'back10': 'replay_10', 'fwd10': 'forward_10', 'skip': 'fast_forward', 'episodes': 'video_library',
    'audio': 'graphic_eq', 'speed': 'speed', 'source': 'swap_horiz', 'tune': 'tune',
    'guide': 'view_timeline', 'extension': 'extension', 'keyboard': 'keyboard', 'cc': 'closed_caption',
    'power': 'power_settings_new', 'cc_off': 'closed_caption_disabled',
    'sync': 'av_timer', 'star': 'star',
    # Marqueurs des affiches, « Pour toi » et plateformes (2.13.0)
    'bookmark': 'bookmark', 'foryou': 'wand_stars', 'providers': 'subscriptions',
    # Pack premium : lecture instantanée, téléchargements, profils
    'bolt': 'bolt', 'download': 'download', 'downloading': 'downloading', 'person': 'person',
    'kids': 'child_care', 'lock': 'lock', 'premium': 'workspace_premium', 'add': 'add',
    'edit': 'edit', 'delete': 'delete',
    # Mode tactile (téléphone) : rail de gros boutons et menu en tuiles
    'menu': 'menu', 'close': 'close', 'up': 'keyboard_arrow_up', 'down': 'keyboard_arrow_down',
    # Pastille « un épisode vient de sortir »
    'bell': 'notifications',
    # Réglages : tuile « Journal de Raketa Flow »
    'article': 'article',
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


def rounded_mask(size, radius, scale=4):
    big = Image.new('L', (size[0] * scale, size[1] * scale), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, big.size[0] - 1, big.size[1] - 1],
                                          radius=radius * scale, fill=255)
    return big.resize(size, Image.LANCZOS)


def white_alpha(mask):
    """Image blanche dont la transparence suit le masque (pour colordiffuse / diffuse)."""
    white = Image.new('L', mask.size, 255)
    return Image.merge('RGBA', [white, white, white, mask])


def save(image, *parts):
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if path.endswith('.jpg'):
        image.convert('RGB').save(path, quality=86, optimize=True)
    else:
        image.save(path, optimize=True)
    print('écrit', os.path.relpath(path, ROOT))


def make_pills():
    """Pastilles plus basses que pill.png : Kodi ne réduit pas une bordure, l'arrondi doit donc être
    exactement la moitié de la hauteur affichée (sinon les bouts deviennent pointus)."""
    for height in (16, 40, 52, 56, 60):
        save(white_alpha(rounded_mask((height, height), height // 2)), MEDIA, 'pill_%d.png' % height)


def quiet_pill(height=56):
    """« Passer l'intro » : pastille sombre à demi transparente et fin liseré clair. Discrète sur la vidéo, et
    le texte reste lisible sur une image claire comme sur une image sombre."""
    outer = rounded_mask((height, height), height // 2)
    inner = Image.new('L', (height, height), 0)
    inner.paste(rounded_mask((height - 4, height - 4), height // 2 - 2), (2, 2))
    image = Image.merge('RGBA', [Image.new('L', outer.size, v) for v in (11, 15, 28)] + [outer.point(lambda a: int(a * .62))])
    edge = ImageChops.subtract(outer, inner).point(lambda a: int(a * .42))
    line = Image.merge('RGBA', [Image.new('L', outer.size, 255)] * 3 + [edge])
    return Image.alpha_composite(image, line)


def make_quiet_pill():
    save(quiet_pill(), MEDIA, 'pill_quiet.png')
    save(quiet_pill(), PLUGIN_MEDIA, 'raketa_pill_quiet.png')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbols', required=True)
    args = parser.parse_args()

    filled = {'play', 'pause', 'stop', 'next', 'prev', 'check', 'info', 'rocket', 'skip', 'cc', 'cc_off', 'extension',
              'sync', 'star', 'bolt', 'person', 'kids', 'lock', 'premium', 'bookmark', 'bell'}
    for name, symbol in ICONS.items():
        save(svg_icon(args.symbols, symbol, 64, fill=name in filled), MEDIA, 'icons', name + '.png')

    # Logo, icônes des add-ons, fonds et dégradés : tools/make_brand.py (logo néon).

    # Textures d'interface (blanches, teintées par colordiffuse dans le skin).
    save(white_alpha(rounded_mask((64, 64), 14)), MEDIA, 'rounded.png')
    save(white_alpha(rounded_mask((64, 64), 32)), MEDIA, 'pill.png')
    make_pills()
    make_quiet_pill()
    big = Image.new('L', (256, 256), 0)
    draw = ImageDraw.Draw(big)
    draw.rounded_rectangle([0, 0, 255, 255], radius=64, fill=255)
    draw.rounded_rectangle([20, 20, 235, 235], radius=46, fill=0)
    ring = big.resize((64, 64), Image.LANCZOS)
    save(white_alpha(ring), MEDIA, 'focus_ring.png')
    save(white_alpha(rounded_mask((200, 300), 14)), MEDIA, 'mask_poster.png')
    save(white_alpha(rounded_mask((320, 180), 12)), MEDIA, 'mask_landscape.png')
    save(white_alpha(rounded_mask((200, 200), 100)), MEDIA, 'mask_circle.png')        # photo d'un acteur
    save(channel_fallback(), MEDIA, 'channel_fallback.png')


def channel_fallback():
    """Logo de chaîne qui ne se charge pas (lien mort, site lent) : petite TV grise au centre de la
    case au lieu d'une case vide. Couleur « mute » du skin déjà appliquée (le logo, lui, n'est pas
    teinté) ; le nom de la chaîne reste écrit sous la case."""
    glyph = Image.open(os.path.join(MEDIA, 'icons', 'livetv.png')).convert('RGBA').resize((72, 72), Image.LANCZOS)
    alpha = glyph.split()[3].point(lambda a: a * 150 // 255)
    tinted = Image.merge('RGBA', [Image.new('L', glyph.size, c) for c in (0x6B, 0x72, 0x89)] + [alpha])
    canvas = Image.new('RGBA', (240, 138), (0, 0, 0, 0))
    canvas.paste(tinted, ((240 - 72) // 2, (138 - 72) // 2), tinted)
    return canvas

if __name__ == '__main__':
    main()
