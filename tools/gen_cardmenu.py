#!/usr/bin/env python3
"""Génère skin.raketaflow/1080i/Includes_CardMenu.xml : les lignes du menu d'une carte (appui long).

Kodi recopie ses boutons en 1001, 1002… (cachés). raketa/cardmenu.py y met le plan du menu (1001), le titre
(1002), le sous-titre (1003), puis nos entrées (1004 et plus). Chaque ligne du skin affiche le texte d'un de
ces boutons, trouve son icône dans le plan, et presse ce bouton quand on la choisit.
À relancer après un changement d'icône ou du nombre de lignes :  python3 tools/gen_cardmenu.py

Le menu d'une chaîne TV a aussi sa liste (ChannelMenuRows) : une ligne par bouton de Kodi, sauf ceux qui
n'ont pas de sens pour du direct (raketa/ctxmenu.py), et notre bouton favori avec son vrai nom."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))
from raketa.cardmenu import HEAD, MAX, PLAN, TABLE  # noqa: E402
from raketa.ctxmenu import FIRST_BUTTON, KODI_HIDDEN, LABEL_PROPERTY, MAX_BUTTONS, OURS  # noqa: E402

FIRST = 1001 + HEAD           # bouton de Kodi de notre première entrée
OUT = os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes_CardMenu.xml')
ICONS = sorted(set(icon for _text, icon, _group in TABLE))


def says(part):
    return 'String.Contains(Control.GetLabel(1001),%s)' % part


def is_ours(button):
    return '[%s]' % ' | '.join('String.IsEqual(Control.GetLabel(%d),Window(Home).Property(%s))' % (button, name)
                               for name, _text in OURS)


def channel_rows():
    """Le menu d'une chaîne : on le reconnaît à notre bouton, que Kodi n'ajoute que là."""
    buttons = range(FIRST_BUTTON, FIRST_BUTTON + MAX_BUTTONS)
    out = ['  <!-- Le menu ouvert est celui d\'une chaîne TV (il porte notre bouton favori). -->',
           '  <expression name="RaketaChannelMenu">!String.IsEmpty(Window(Home).Property(%s)) + [%s]</expression>'
           % (OURS[0][0], ' | '.join(is_ours(b) for b in buttons))]
    for b in buttons:
        out += ['  <variable name="ChannelMenuText%d">' % b,
                '    <value condition="%s + !String.IsEmpty(Window(Home).Property(%s))">$INFO[Window(Home).Property(%s)]</value>'
                % (is_ours(b), LABEL_PROPERTY, LABEL_PROPERTY),
                '    <value>$INFO[Control.GetLabel(%d)]</value>' % b, '  </variable>']
    out.append('  <include name="ChannelMenuRows">')
    for b in buttons:
        shown = ' + '.join(['!String.IsEmpty(Control.GetLabel(%d))' % b]
                           + ['!String.IsEqual(Control.GetLabel(%d),$LOCALIZE[%d])' % (b, n) for n in KODI_HIDDEN])
        out += ['    <include content="ChannelMenuRow"><param name="id" value="%d" /><param name="button" value="%d" />'
                % (9801 + b - FIRST_BUTTON, b),
                '      <param name="label" value="$VAR[ChannelMenuText%d]" />' % b,
                '      <param name="shown" value="%s" /></include>' % shown]
    return out + ['  </include>']


def build():
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!-- Menu d\'une carte : généré par tools/gen_cardmenu.py, ne pas modifier à la main. -->', '<includes>',
           '  <!-- Le menu ouvert est celui d\'une carte Raketa Flow (et pas d\'une chaîne, d\'un fichier…). -->',
           '  <expression name="RaketaCard">%s</expression>' % says(PLAN)]
    for row in range(MAX):
        out.append('  <variable name="CardMenuIcon%d">' % row)
        out += ['    <value condition="%s">icons/%s.png</value>' % (says(' %d.%s;' % (row, icon)), icon) for icon in ICONS]
        out.append('  </variable>')
    out.append('  <include name="CardMenuRows">')
    for row in range(MAX):
        if row:
            out.append('    <include content="CardMenuLine"><param name="id" value="%d" /><param name="shown" value="%s" />'
                       '</include>' % (9740 + row, says(' -%d;' % row)))
        out += ['    <include content="CardMenuRow"><param name="id" value="%d" /><param name="group" value="%d" />'
                '<param name="button" value="%d" />' % (9701 + row, 9720 + row, FIRST + row),
                # Haut et bas : la ligne d'à côté, en boucle (Kodi saute de lui-même celles qui sont cachées).
                '      <param name="up" value="%d" /><param name="down" value="%d" />'
                % (9701 + (row - 1) % MAX, 9701 + (row + 1) % MAX),
                '      <param name="icon" value="$VAR[CardMenuIcon%d]" /><param name="shown" value="%s" /></include>'
                % (row, says(' %d.' % row))]
    return '\n'.join(out + ['  </include>'] + channel_rows() + ['</includes>', ''])


if __name__ == '__main__':
    with open(OUT, 'w', encoding='utf-8') as handle:
        handle.write(build())
    print('%s : %d lignes au plus' % (os.path.relpath(OUT, ROOT), MAX))
