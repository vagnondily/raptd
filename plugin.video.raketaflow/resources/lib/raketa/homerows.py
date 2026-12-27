# -*- coding: utf-8 -*-
"""Rangées de l'accueil restées vides.

Le skin ne charge que les rangées proches de celle où l'on est (Mi Box) : raketa.depth. Deux rangées
vides de suite n'ont rien à montrer, donc rien où descendre : la rangée d'après n'était jamais
chargée et la touche Bas ne faisait plus rien. L'extension note ici les rangées vides et fait avancer
raketa.depth. Une rangée vide parce que le site n'a pas répondu est relue plus tard.
"""
import time
import zlib
from urllib.parse import parse_qsl

from . import kodi

SKIN_ROWS = 16
AHEAD = 2                    # rangées chargées d'avance (gen_sections.py : depth >= n - 2)
NONE = 'raketa.none.%s'      # '1' : cette rangée a été lue et n'a rien
# Rangées dont le contenu vient d'Internet : vides, est-ce la connexion ? (row : catalogue ; browse et
# plat : pages d'une plateforme ou d'une liste Trakt ; les autres : suggestions et saga.)
ONLINE = ('row', 'browse', 'plat', 'foryou', 'because', 'saga_row')
_VOLATILE = ('v', 'w', 'rev', 'mk', 'raketa_new', 'raketa_opt', 'reload')


def key_of(path):
    """Même clé pour une rangée, quel que soit le numéro ajouté à son adresse pour la relire."""
    pairs = [(k, v) for k, v in parse_qsl((path or '').partition('?')[2]) if k not in _VOLATILE]
    return '%08x' % (zlib.crc32(repr(sorted(pairs)).encode('utf-8')) & 0xffffffff)


def action_of(path):
    return dict(parse_qsl((path or '').partition('?')[2])).get('a', '')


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
        if action_of(path) in ONLINE:             # site muet, ou connexion ?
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


def reread_empty():
    """La connexion est revenue : les rangées vides qui ne sont pas du catalogue (plateforme, liste Trakt,
    « Pour toi »…) changent d'adresse, Kodi les relit. Celles du catalogue : perf.revive_rows."""
    try:
        from . import platlists
        platlists.forget_failures()               # sinon la relecture ne redemandait rien à Trakt
    except Exception as error:
        kodi.log('Listes Trakt : %s' % error)
    stamp = str(int(time.time()))
    count = 0
    for n in range(1, SKIN_ROWS + 1):
        name = 'raketa.r%d.path' % n
        path = kodi.HOME.getProperty(name)
        if path.startswith('@'):
            name = 'raketa.%s.path' % path[1:]
            path = kodi.HOME.getProperty(name)
        action = action_of(path)
        if action == 'row' or action not in ONLINE or not is_none(path):
            continue
        base = path.split('raketa_new=')[0].rstrip('?&')
        kodi.HOME.setProperty(name, base + '&raketa_new=' + stamp)
        count += 1
    return count


def reread(wanted, path):
    """Donne une nouvelle adresse aux rangées affichées dont l'adresse contient « wanted » : Kodi les relit."""
    for n in range(1, SKIN_ROWS + 1):
        name = 'raketa.r%d.path' % n
        if wanted in kodi.HOME.getProperty(name):
            kodi.HOME.setProperty(name, path)


def from_the_start():
    """Une autre page s'affiche dans la même rubrique (plateforme, recherche) : ses rangées repartent
    de leur premier titre. L'apparence le fait seule quand la rubrique change (raketa.rowof.N)."""
    for n in range(1, SKIN_ROWS + 1):
        kodi.HOME.clearProperty('raketa.rowof.%d' % n)
