#!/usr/bin/env python3
"""Génère les images de marque de Raketa Flow à partir du logo source (cactus néon).

Dépendance (poste de développement uniquement) : pip install pillow
Usage : python3 tools/make_brand.py [tools/brand/raketa-flow-logo.jpg]

Le logo source est un néon sur fond bleu nuit : on le « détoure » en retirant ce fond
(chaque pixel devient une couleur lumineuse plus ou moins transparente), ce qui le pose
proprement sur n'importe quel fond sombre du skin.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'tools', 'brand', 'raketa-flow-logo.jpg')
SKIN_MEDIA = os.path.join(ROOT, 'skin.raketaflow', 'media')

BG = (8, 11, 22)               # fond bleu nuit du logo (= couleur « bg » du skin)
CYAN = (46, 222, 240)
VIOLET = (139, 92, 246)
AMBER = (255, 176, 64)

# Zones du logo source (1024 px) : cactus + anneau, et texte « Raketa Flow ».
MARK_BOX = (283, 181, 759, 696)
TEXT_BOX = (197, 682, 826, 791)
LOGO_BOX = (183, 171, 840, 801)


def unscreen(image, floor=0.10):
    """Fond sombre -> transparence, en gardant la lueur du néon (bords du cadre fondus)."""
    image = image.convert('RGB')
    width, height = image.size
    edge = max(8, int(min(width, height) * 0.07))
    src = image.load()
    out = Image.new('RGBA', image.size)
    dst = out.load()
    for y in range(image.size[1]):
        for x in range(image.size[0]):
            pixel = src[x, y]
            alpha = max(max(0, pixel[c] - BG[c]) / float(255 - BG[c]) for c in range(3))
            alpha = max(0.0, min(1.0, (alpha - floor) / (1.0 - floor)))
            alpha *= min(1.0, min(x, y, width - 1 - x, height - 1 - y) / float(edge))
            if alpha <= 0:
                dst[x, y] = (0, 0, 0, 0)
                continue
            colour = tuple(max(0, min(255, int(BG[c] + (pixel[c] - BG[c]) / alpha))) for c in range(3))
            dst[x, y] = colour + (int(alpha * 255),)
    return out


def backdrop(size, logo_glow=True):
    """Fond bleu nuit avec halos cyan et violet très doux (pas de logo)."""
    width, height = size
    image = Image.new('RGBA', size, BG + (255,))
    glow = Image.new('RGBA', size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    draw.ellipse([int(width * 0.55), int(-height * 0.45), int(width * 1.25), int(height * 0.55)], fill=CYAN + (38,))
    draw.ellipse([int(-width * 0.25), int(height * 0.45), int(width * 0.4), int(height * 1.35)], fill=VIOLET + (34,))
    if logo_glow:
        draw.ellipse([int(width * 0.3), int(height * 0.15), int(width * 0.7), int(height * 0.85)], fill=CYAN + (16,))
    image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(max(width, height) // 9)))
    return image


def gradient(size, start, end, horizontal=False):
    width, height = size
    image = Image.new('RGBA', size)
    draw = ImageDraw.Draw(image)
    steps = width if horizontal else height
    for i in range(steps):
        t = i / max(1, steps - 1)
        colour = tuple(int(start[c] + (end[c] - start[c]) * t) for c in range(len(start)))
        draw.line([(i, 0), (i, height)] if horizontal else [(0, i), (width, i)], fill=colour)
    return image


def fit(image, height=None, width=None):
    if height:
        width = int(image.size[0] * height / float(image.size[1]))
    else:
        height = int(image.size[1] * width / float(image.size[0]))
    return image.resize((width, height), Image.LANCZOS)


def save(image, *parts):
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if path.endswith('.jpg'):
        image.convert('RGB').save(path, quality=88, optimize=True, progressive=True)
    else:
        image.save(path, optimize=True)
    print('écrit', os.path.relpath(path, ROOT), image.size)


def main():
    source = Image.open(sys.argv[1] if len(sys.argv) > 1 else SOURCE).convert('RGB')
    mark = unscreen(source.crop(MARK_BOX))
    text = unscreen(source.crop(TEXT_BOX), floor=0.12)
    logo = unscreen(source.crop(LOGO_BOX))

    # Skin : petit logo du menu (fermé) et logo texte (menu ouvert).
    square = Image.new('RGBA', (mark.size[1], mark.size[1]), (0, 0, 0, 0))
    square.alpha_composite(mark, ((square.size[0] - mark.size[0]) // 2, 0))
    save(square.resize((128, 128), Image.LANCZOS), SKIN_MEDIA, 'logo_mark.png')
    mark_small = fit(mark, height=96)
    text_small = fit(text, height=58)
    wordmark = Image.new('RGBA', (mark_small.size[0] + 14 + text_small.size[0], 96), (0, 0, 0, 0))
    wordmark.alpha_composite(mark_small, (0, 0))
    wordmark.alpha_composite(text_small, (mark_small.size[0] + 14, 20))
    save(wordmark, SKIN_MEDIA, 'logo.png')
    save(fit(text, height=120), SKIN_MEDIA, 'logo_text.png')

    # Écran de démarrage de Kodi et du skin, fond des add-ons.
    splash = backdrop((1920, 1080))
    big = fit(logo, height=760)
    splash.alpha_composite(big, ((1920 - big.size[0]) // 2, (1080 - big.size[1]) // 2))
    for target in ('skin.raketaflow', 'plugin.video.raketaflow'):
        save(splash.resize((1280, 720), Image.LANCZOS), ROOT, target, 'resources', 'fanart.jpg')
    # « powered by Kodi » en bas : c'est Kodi qui démarre derrière Raketa Flow.
    from PIL import ImageFont
    font = ImageFont.truetype(os.path.join(ROOT, 'skin.raketaflow', 'fonts', 'Inter-Regular.ttf'), 30)
    draw = ImageDraw.Draw(splash)
    label = 'powered by Kodi'
    width = draw.textlength(label, font=font)
    draw.text(((1920 - width) / 2, 1080 - 78), label, font=font, fill=(163, 169, 188, 255))
    save(splash, SKIN_MEDIA, 'splash.jpg')
    save(splash, ROOT, 'plugin.video.raketaflow', 'resources', 'media', 'splash.jpg')
    save(backdrop((1280, 720), logo_glow=False), SKIN_MEDIA, 'background.jpg')

    # Dégradés pour lisibilité du texte posé sur les images (couleur du fond).
    save(gradient((960, 8), BG + (255,), BG + (0,), horizontal=True), SKIN_MEDIA, 'fade_left.png')
    # 64 de large : plus étroite, l'image étirée montrait un bord d'une autre teinte à droite de l'écran.
    save(gradient((64, 540), BG + (0,), BG + (255,)), SKIN_MEDIA, 'fade_bottom.png')
    save(gradient((64, 270), BG + (230,), BG + (0,)), SKIN_MEDIA, 'fade_top.png')

    # Icônes des add-ons (512 px) : logo complet, fond du logo.
    for target in ('skin.raketaflow', 'plugin.video.raketaflow', 'repository.raketaflow'):
        icon = backdrop((512, 512))
        small = fit(logo, height=440)
        icon.alpha_composite(small, ((512 - small.size[0]) // 2, (512 - small.size[1]) // 2 + 4))
        save(icon, ROOT, target, 'resources', 'icon.png')


if __name__ == '__main__':
    main()
