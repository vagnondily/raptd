# -*- coding: utf-8 -*-
"""Rangées de l'accueil restées vides.

Le skin ne charge que les rangées proches de celle où l'on est (Mi Box) : raketa.depth. Deux rangées
vides de suite n'ont rien à montrer, donc rien où descendre : la rangée d'après n'était jamais
chargée et la touche Bas ne faisait plus rien. L'extension note ici les rangées vides et fait avancer
raketa.depth. Une rangée vide parce que le site n'a pas répondu est relue plus tard.
"""
import zlib
from urllib.parse import parse_qsl

from . import kodi

SKIN_ROWS = 16
AHEAD = 2                    # rangées chargées d'avance (gen_sections.py : depth >= n - 2)
NONE = 'raketa.none.%s'      # '1' : cette rangée a été lue et n'a rien
_VOLATILE = ('v', 'w', 'rev', 'mk', 'raketa_new', 'raketa_opt', 'reload')


def key_of(path):
    """Même clé pour une rangée, quel que soit le numéro ajouté à son adresse pour la relire."""
    pairs = [(k, v) for k, v in parse_qsl((path or '').partition('?')[2]) if k not in _VOLATILE]
    return '%08x' % (zlib.crc32(repr(sorted(pairs)).encode('utf-8')) & 0xffffffff)


def paths():
    """Adresses des rangées affichées, dans l'ordre ('' : rangée sans contenu)."""
    out = []
    for n in range(1, SKIN_ROWS + 1):
        path = kodi.HOME.getProperty('raketa.r%d.path' % n)
        if path.startswith('@'):                  # rangée perso (« À suivre »…) : vide si pas publiée
            path = kodi.HOME.getProperty('raketa.%s.path' % path[1:])
        out.append(path)
    return out


def is_none(path):
    return not path or kodi.HOME.getProperty(NONE % key_of(path)) == '1'


def advance():
    """Fait charger les rangées suivantes si celles d'avance sont toutes vides."""
    rows = paths()
    if not any(rows):
        return
    try:
        depth = begin = max(1, int(kodi.HOME.getProperty('raketa.depth') or 1))
    except ValueError:
        return
    while depth + AHEAD < SKIN_ROWS and any(rows[depth + AHEAD:]):
        if not all(is_none(path) for path in rows[depth:depth + AHEAD]):
            break
        depth += 1
    if depth > begin and kodi.HOME.getProperty('raketa.depth') in ('', str(begin)):
        kodi.HOME.setProperty('raketa.depth', str(depth))


def served(path, count):
    """Une rangée vient d'être lue : count titres."""
    name = NONE % key_of(path)
    if count:
        kodi.HOME.clearProperty(name)
    else:
        kodi.HOME.setProperty(name, '1')
        advance()
        if 'a=row' in path:                       # rangée du catalogue : site muet, ou connexion ?
            from . import network
            network.row_was_empty()


def empty_ids():
    """Rangées du catalogue (a=row) affichées et vides."""
    out = []
    for path in paths():
        params = dict(parse_qsl(path.partition('?')[2]))
        if params.get('a') == 'row' and params.get('id') and is_none(path):
            out.append(params['id'])
    return out


def from_the_start():
    """Une autre page s'affiche dans la même rubrique (plateforme, recherche) : ses rangées repartent
    de leur premier titre. L'apparence le fait seule quand la rubrique change (raketa.rowof.N)."""
    for n in range(1, SKIN_ROWS + 1):
        kodi.HOME.clearProperty('raketa.rowof.%d' % n)
