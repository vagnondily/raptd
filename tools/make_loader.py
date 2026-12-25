# -*- coding: utf-8 -*-
"""Dessine le chargement « atome » du skin (2.23.1) : le logo Raketa est le noyau, trois électrons
lumineux (cyan, violet, orange) tournent autour et passent devant puis derrière lui.

Rien n'est une image animée : Kodi fait tourner quelques images fixes, ce qui ne coûte presque rien à une
petite box. Pour chaque électron, une seule boucle de PERIOD ms commande tout (position, taille, devant ou
derrière) : elles ne peuvent pas se décaler avec le temps.

    python3 tools/make_loader.py   → skin.raketaflow/media/loader/*.png
                                     skin.raketaflow/1080i/Includes_Loader.xml
"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'skin.raketaflow', 'media', 'loader')
XML = os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes_Loader.xml')

SIZE = 200            # côté du chargement à 100 % (points de l'écran)
# Côté des images (assez pour rester nettes, pas trop pour rester lisses) et épaisseur des traits. Le petit
# jeu (« small_ ») sert à l'écran de démarrage : réduites, les grandes images y donnaient des pointillés.
SETS = {'': (320, 1.0), 'small_': (112, 1.6)}
SCALE = 4             # dessin plus grand puis réduit : bords lisses
RADIUS = 88.0         # demi-longueur d'une orbite
FLAT = 0.37           # une orbite est un cercle vu de biais
LOGO = 84             # côté du logo, au centre
HEAD = 34             # côté de l'image d'un électron (lueur comprise)
PERIOD = 1800         # un tour (ms)

CYAN = (46, 222, 240)
VIOLET = (150, 104, 255)
ORANGE = (255, 170, 60)
# (nom, couleur, inclinaison de l'orbite, sens, angle de départ). L'angle va de 0 à 360 : 90 = devant le
# logo, 270 = derrière. Un départ entre 235 et 385 garde la copie « devant » cachée au début de la boucle.
ELECTRONS = (('cyan', CYAN, -28, 1, 238), ('violet', VIOLET, 32, -1, 310), ('orange', ORANGE, 92, 1, 382))
FRONT_IN, FRONT_OUT = (25, 48), (200, 235)        # la copie « devant » apparaît puis s'efface, loin du logo
CROSSING = (58, 122)                              # partie d'une orbite qui passe devant le logo
NEAR, FAR = 1.18, 0.8                             # taille d'un électron devant, derrière


# --- images ---------------------------------------------------------------------------------------------------

def _canvas(side):
    return Image.new('RGBA', (side * SCALE, side * SCALE), (0, 0, 0, 0))


def _save(image, name, side):
    os.makedirs(OUT, exist_ok=True)
    image.resize((side, side), Image.LANCZOS).save(os.path.join(OUT, name), optimize=True)


def _shadow(image, blur, strength):
    """Fine ombre sous le trait : lisible sur une image claire, invisible sur un fond sombre."""
    alpha = image.split()[3].filter(ImageFilter.GaussianBlur(blur * SCALE)).point(
        lambda v: min(150, int(v * strength)))
    dark = Image.new('RGBA', image.size, (4, 6, 14, 255))
    dark.putalpha(alpha)
    return Image.alpha_composite(dark, image)


def _place(angle, tilt, way):
    """Position d'un point de l'orbite (points de l'écran, depuis le centre)."""
    x, y = RADIUS * math.cos(math.radians(angle)), way * FLAT * RADIUS * math.sin(math.radians(angle))
    c, s = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    return x * c - y * s, x * s + y * c


def paths(front, prefix, side, bold):
    """Les trois orbites, d'un trait fin et discret. front : seulement ce qui passe devant le logo (le reste
    est dessous, pour ne jamais barrer un électron)."""
    image, unit = _canvas(side), side * SCALE / float(SIZE)
    middle, soft = side * SCALE / 2.0, 7.0                                # (raccord fondu entre les deux images)
    for _, color, tilt, way, _ in ELECTRONS:
        layer = _canvas(side)
        draw = ImageDraw.Draw(layer)
        for n in range(0, 1440):
            angle = n / 4.0
            inside = max(0.0, min(1.0, min(angle - CROSSING[0], CROSSING[1] - angle) / soft + 0.5))
            part = inside if front else 1 - inside
            depth = (1 + math.sin(math.radians(angle))) / 2                  # 1 tout devant, 0 tout derrière
            x, y = _place(angle, tilt, way)
            half = (0.75 + 0.35 * depth) * bold * unit
            x, y = middle + x * unit, middle + y * unit
            if part:
                draw.ellipse((x - half, y - half, x + half, y + half), fill=color + (int((60 + 95 * depth) * part),))
        image = Image.alpha_composite(image, layer)
    _save(_shadow(image, 2.0 * side / 320, 0.8), prefix + ('orbits_front.png' if front else 'orbits_back.png'), side)


def nucleus(prefix, side):
    """Le logo, avec sous lui sa propre silhouette sombre : il ne pâlit plus sur une image claire, et rien
    ne change sur un fond sombre."""
    logo = Image.open(os.path.join(ROOT, 'skin.raketaflow', 'media', 'logo_mark.png')).convert('RGBA')
    alpha = logo.split()[3]
    # La silhouette pleine : ce que le vide autour du dessin n'atteint pas (sans déborder : pas de halo sombre).
    around = alpha.point(lambda v: 255 if v > 24 else 0).filter(ImageFilter.MaxFilter(3))
    ImageDraw.floodfill(around, (0, 0), 90)
    full = around.point(lambda v: 0 if v == 90 else 255).filter(ImageFilter.MinFilter(3))
    dark = Image.new('RGBA', logo.size, (6, 8, 18, 255))
    dark.putalpha(full.filter(ImageFilter.GaussianBlur(1.4)).point(lambda v: int(v * 0.7)))
    image = Image.alpha_composite(dark, logo)
    size = int(round(side * LOGO / float(SIZE)))
    os.makedirs(OUT, exist_ok=True)
    (image.resize((size, size), Image.LANCZOS) if size < image.size[0] else image).save(
        os.path.join(OUT, prefix + 'nucleus.png'), optimize=True)


def tail(prefix, side, bold, span=135.0):
    """La traînée, dessinée sur un cercle, blanche (le skin lui donne la couleur de l'électron)."""
    image, unit = _canvas(side), side * SCALE / float(SIZE)
    middle, steps, width = side * SCALE / 2.0, 900, 6.2 * bold
    alpha = Image.new('L', image.size, 0)
    draw = ImageDraw.Draw(alpha)
    for n in range(steps):
        t = n / float(steps - 1)                                             # 0 au bout, 1 à l'électron
        angle = math.radians(-span * (1 - t))
        half = (0.9 + (width / 2.0 - 0.9) * t ** 1.3) * unit
        x, y = middle + RADIUS * unit * math.cos(angle), middle + RADIUS * unit * math.sin(angle)
        draw.ellipse((x - half, y - half, x + half, y + half), fill=int(235 * t ** 1.7))
    image = Image.new('RGBA', image.size, (255, 255, 255, 255))
    image.putalpha(alpha.filter(ImageFilter.GaussianBlur(0.5 * SCALE)))
    _save(image, prefix + 'tail.png', side)


def electron(name, color, side=64):
    """Un point blanc entouré de sa couleur, puis une courte lueur."""
    middle = side * SCALE / 2.0

    def disc(radius, fill, blur=0.0):
        layer = _canvas(side)
        r = radius * SCALE
        ImageDraw.Draw(layer).ellipse((middle - r, middle - r, middle + r, middle + r), fill=fill)
        return layer.filter(ImageFilter.GaussianBlur(blur * SCALE)) if blur else layer
    image = Image.new('RGBA', (side * SCALE, side * SCALE), color + (0,))
    for radius, alpha, blur in ((15, 150, 6), (11.5, 255, 1.2)):
        glow = disc(radius, (255, 255, 255, alpha), blur).split()[3]
        layer = Image.new('RGBA', image.size, color + (255,))
        layer.putalpha(glow)
        image = Image.alpha_composite(image, layer)
    white = Image.new('RGBA', image.size, (255, 255, 255, 255))
    white.putalpha(disc(6.6, (255, 255, 255, 255), 1.6).split()[3])
    _save(Image.alpha_composite(image, white), 'electron_%s.png' % name, side)


# --- skin -----------------------------------------------------------------------------------------------------

def _at(angle, start):
    """Instant (ms) où l'électron parti de « start » passe à cet angle."""
    return int(round((angle + 360 - start) % 360 / 360.0 * PERIOD)) if angle + 360 != start + 360 else 0


def _number(value):
    return ('%.2f' % value).rstrip('0').rstrip('.')


def _orbit(tilt, way, start, center):
    """Un cercle, aplati, incliné, puis parcouru (Kodi applique la dernière ligne en premier)."""
    flat = '100,%s' % _number(way * FLAT * 100)
    return ['<effect type="rotate" start="%d" end="%d" center="%s" time="0" />' % (-tilt, -tilt, center),
            '<effect type="zoom" start="%s" end="%s" center="%s" time="0" />' % (flat, flat, center),
            '<effect type="rotate" start="%d" end="%d" center="%s" time="%d" />' % (-start, -start - 360, center, PERIOD)]


def _depth(start):
    """L'électron grossit en passant devant et rapetisse derrière."""
    def size(angle):
        return (NEAR + FAR) / 2 + (NEAR - FAR) / 2 * math.sin(math.radians(angle))
    near, far = _at(90, start), _at(270, start)
    steps = [(0, near, size(start), NEAR, 'out'), (near, far, NEAR, FAR, 'inout'), (far, PERIOD, FAR, size(start), 'in')]
    lines, done = [], None
    for begin, end, first, last, easing in steps:
        if end - begin < 20:
            continue
        lines.append('<effect type="zoom" start="%s" end="%s" center="auto" delay="%d" time="%d" tween="sine" easing="%s" />'
                     % (_number(100 * (first if done is None else 1.0)), _number(100 * last / (1.0 if done is None else first)),
                        begin, end - begin, easing))
        done = last
    return lines


def _loop(effects, pad):
    return ([pad + '<animation type="Conditional" condition="true" loop="true" reversible="false">']
            + [pad + '  ' + effect for effect in effects] + [pad + '</animation>'])


def _electron(name, color, tilt, way, start, pad):
    middle = SIZE // 2
    center = '%d,%d' % (middle, middle)
    tint = 'FF%02X%02X%02X' % color
    lines = [pad + '<control type="image">',
             pad + '  <left>0</left><top>0</top><width>%d</width><height>%d</height>' % (SIZE, SIZE),
             pad + '  <texture colordiffuse="%s">loader/$PARAM[set]tail.png</texture>' % tint]
    lines += _loop(_orbit(tilt, way, start, 'auto'), pad + '  ') + [pad + '</control>']
    around = ['<effect type="rotate" start="%d" end="%d" center="auto" time="%d" />' % (start, start + 360, PERIOD),
              '<effect type="zoom" start="{0}" end="{0}" center="auto" time="0" />'.format('100,%s' % _number(100 / FLAT))]
    lines += [pad + '<control type="image">',
              pad + '  <left>%d</left><top>%d</top><width>%d</width><height>%d</height>' % (
                  middle + RADIUS - HEAD / 2, middle - HEAD / 2, HEAD, HEAD),
              pad + '  <texture>loader/electron_%s.png</texture>' % name]
    lines += _loop(_orbit(tilt, way, start, center) + around + _depth(start), pad + '  ') + [pad + '</control>']
    return lines


def skin():
    pad = ' ' * 8
    whole = '<left>0</left><top>0</top><width>%d</width><height>%d</height>' % (SIZE, SIZE)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<!-- Fichier écrit par tools/make_loader.py : ne pas le modifier à la main.',
             '     Chargement « atome » : le logo Raketa au milieu, trois électrons en orbite devant et derrière lui.',
             '     left, top : coin ; zoom : taille en %% de %d points ; set : small_ en dessous de 60 %%. -->' % SIZE,
             '<includes>',
             '  <include name="RaketaOrbit">',
             '    <param name="left">0</param>',
             '    <param name="top">0</param>',
             '    <param name="zoom">100</param>',
             '    <param name="set"></param>',
             '    <definition>',
             '      <control type="group">',
             pad + '<left>$PARAM[left]</left><top>$PARAM[top]</top><width>%d</width><height>%d</height>' % (SIZE, SIZE),
             pad + '<animation effect="zoom" start="$PARAM[zoom]" end="$PARAM[zoom]" center="$PARAM[left],$PARAM[top]"'
                   ' time="0" condition="true">Conditional</animation>',
             pad + '<!-- Derrière le logo. -->',
             pad + '<control type="image">',
             pad + '  ' + whole,
             pad + '  <texture>loader/$PARAM[set]orbits_back.png</texture>',
             pad + '</control>']
    lines += [pad + '<control type="group">', pad + '  ' + whole,
              pad + '  <animation effect="fade" start="80" end="80" time="0" condition="true">Conditional</animation>']
    for one in ELECTRONS:
        lines += _electron(*one, pad=pad + '  ')
    lines += [pad + '</control>',
              pad + '<control type="image">',
              pad + '  <left>{0}</left><top>{0}</top><width>{1}</width><height>{1}</height>'.format((SIZE - LOGO) // 2, LOGO),
              pad + '  <texture>loader/$PARAM[set]nucleus.png</texture><aspectratio>keep</aspectratio>',
              pad + '  <animation effect="zoom" start="96" end="104" center="auto" time="%d" tween="sine" easing="inout"'
                    ' pulse="true" condition="true">Conditional</animation>' % (PERIOD // 2),
              pad + '</control>',
              pad + '<!-- Devant le logo : les mêmes, visibles seulement pendant ce passage. -->',
              pad + '<control type="image">',
              pad + '  ' + whole,
              pad + '  <texture>loader/$PARAM[set]orbits_front.png</texture>',
              pad + '</control>']
    for one in ELECTRONS:
        start = one[4]
        times = [_at(angle, start) for angle in FRONT_IN + FRONT_OUT]
        if not times == sorted(times):
            raise SystemExit('départ %s : la copie de devant serait visible au début de la boucle' % (start,))
        lines += [pad + '<control type="group">', pad + '  ' + whole]
        lines += _loop(['<effect type="fade" start="0" end="100" delay="%d" time="%d" />' % (times[0], times[1] - times[0]),
                        '<effect type="fade" start="100" end="0" delay="%d" time="%d" />' % (times[2], times[3] - times[2]),
                        '<effect type="fade" start="100" end="100" time="%d" />' % PERIOD], pad + '  ')
        lines += _electron(*one, pad=pad + '  ') + [pad + '</control>']
    lines += ['      </control>', '    </definition>', '  </include>', '</includes>', '']
    with open(XML, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines))


def main():
    for prefix, (side, bold) in SETS.items():
        paths(False, prefix, side, bold)
        paths(True, prefix, side, bold)
        tail(prefix, side, bold)
        nucleus(prefix, side)
    for name, color, _, _, _ in ELECTRONS:
        electron(name, color)
    skin()
    print('écrit', OUT, XML)


if __name__ == '__main__':
    main()
