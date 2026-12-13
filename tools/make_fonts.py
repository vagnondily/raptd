#!/usr/bin/env python3
"""Polices du skin : Inter (licence OFL) réduite aux alphabets utiles, convertie en TrueType.

Kodi ne dessine que les contours TrueType : les .otf d'Inter (contours CFF) restent invisibles.
  pip install fonttools
  python3 tools/make_fonts.py --src /chemin/vers/inter/otf
"""
import argparse
import os

from fontTools import subset
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'skin.raketaflow', 'fonts')
WEIGHTS = ('Regular', 'SemiBold', 'Bold')
# Latin (+ étendu), grec, cyrillique, ponctuation, flèches, €, ★, ▶, ●.
UNICODES = ('U+0000-024F,U+0300-036F,U+0370-03FF,U+0400-04FF,U+1E00-1EFF,U+2000-206F,U+20AC,'
            'U+2190-21FF,U+2122,U+2212,U+25B6,U+25CF,U+2605,U+2713')


def to_truetype(font, max_err=1.0):
    order = font.getGlyphOrder()
    glyphs = font.getGlyphSet()
    glyf = newTable('glyf')
    glyf.glyphOrder = order
    glyf.glyphs = {}
    for name in order:
        pen = TTGlyphPen(glyphs)
        glyphs[name].draw(Cu2QuPen(pen, max_err, reverse_direction=True))
        glyf.glyphs[name] = pen.glyph()
    font['glyf'] = glyf
    font['loca'] = newTable('loca')
    del font['CFF ']
    maxp = font['maxp']
    maxp.tableVersion = 0x00010000
    for attr in ('maxTwilightPoints', 'maxStorage', 'maxFunctionDefs', 'maxInstructionDefs',
                 'maxStackElements', 'maxSizeOfInstructions', 'maxComponentElements'):
        setattr(maxp, attr, 0)
    maxp.maxZones = 1
    font['head'].glyphDataFormat = 0
    post = font['post']
    post.formatType = 2.0
    post.extraNames = []
    post.mapping = {}
    font.sfntVersion = '\x00\x01\x00\x00'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--src', required=True, help='dossier contenant Inter-Regular.otf, Inter-SemiBold.otf, Inter-Bold.otf')
    args = parser.parse_args()
    options = subset.Options()
    options.layout_features = ['kern', 'liga', 'calt', 'ccmp', 'locl', 'mark', 'mkmk']
    options.name_IDs = ['*']
    options.notdef_outline = True
    for weight in WEIGHTS:
        font = TTFont(os.path.join(args.src, 'Inter-%s.otf' % weight))
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=subset.parse_unicodes(UNICODES))
        subsetter.subset(font)
        to_truetype(font)
        path = os.path.join(OUT, 'Inter-%s.ttf' % weight)
        font.save(path)
        print('écrit', os.path.relpath(path, ROOT), os.path.getsize(path) // 1024, 'Ko')


if __name__ == '__main__':
    main()
