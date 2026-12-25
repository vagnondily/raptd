# -*- coding: utf-8 -*-
"""Marqueurs des affiches : déjà vu, en cours (avec l'avancement), série en cours (épisode où l'on
en est), dans une liste ou « À suivre », téléchargé.

Lus une fois par liste affichée (pas d'appel réseau) et posés sur chaque élément ayant un
identifiant TMDB : les rangées de l'accueil, les rubriques, la recherche et les dossiers vStream."""

WATCHED, PROGRESS, SHOW = 'watched', 'progress', 'show'


def _tmdb(value):
    value = str(value or '')
    return value if value.isdigit() else ''


def _percent(entry):
    total = float(entry.get('total') or 0)
    position = float(entry.get('position') or 0)
    if not total or not position:
        return 0
    return max(1, min(99, int(round(100 * position / total))))


def build(resume_entries, saved=(), offline=(), fresh=()):
    """{clé: marque} depuis la reprise, les listes (saved) et les téléchargements finis (offline).

    Clés : ('movie', tmdb), ('show', tmdb) et ('ep', tmdb, saison, épisode).
    Marque : {'state': watched | progress | show, 'percent', 'season', 'episode', 'saved', 'offline',
    'fresh'} ; fresh : numéros TMDB des séries dont un épisode vient de sortir (newepisodes)."""
    marks = {}
    latest = {}
    for entry in resume_entries or ():
        tmdb = _tmdb(entry.get('tmdb'))
        if not tmdb:
            continue
        if entry.get('kind') == 'movie':
            if entry.get('watched'):
                marks[('movie', tmdb)] = {'state': WATCHED}
            elif _percent(entry):
                marks[('movie', tmdb)] = {'state': PROGRESS, 'percent': _percent(entry)}
        elif entry.get('kind') == 'episode':
            season, episode = int(entry.get('season') or 0), int(entry.get('episode') or 0)
            if entry.get('watched'):
                marks[('ep', tmdb, season, episode)] = {'state': WATCHED}
            elif _percent(entry):
                marks[('ep', tmdb, season, episode)] = {'state': PROGRESS, 'percent': _percent(entry)}
            # Série : l'épisode lancé en dernier dit où l'on en est.
            known = latest.get(tmdb)
            if known is None or entry.get('updated', 0) >= known.get('updated', 0):
                latest[tmdb] = entry
    for tmdb, entry in latest.items():
        marks[('show', tmdb)] = {'state': SHOW, 'season': int(entry.get('season') or 0),
                                 'episode': int(entry.get('episode') or 0),
                                 'finished': bool(entry.get('watched'))}
    for key in saved or ():
        marks.setdefault(key, {})['saved'] = True
    for key in offline or ():
        marks.setdefault(key, {})['offline'] = True
    for tmdb in fresh or ():
        marks.setdefault(('show', str(tmdb)), {})['fresh'] = True
    return marks


def key_of(entry):
    """Clé de marque d'un élément de liste (film, série, épisode), ou None."""
    tmdb = _tmdb(entry.get('tmdb'))
    if not tmdb:
        return None
    kind = entry.get('kind')
    if kind == 'movie':
        return ('movie', tmdb)
    if kind in ('show', 'tvshow'):
        return ('show', tmdb)
    if kind == 'episode':
        return ('ep', tmdb, int(entry.get('season') or 0), int(entry.get('episode') or 0))
    return None


def lookup(marks, entry):
    key = key_of(entry)
    return marks.get(key) if key else None


def show_line(mark, template):
    """« S2 · E5 » pour une série commencée (template : texte traduit avec deux %d)."""
    if not mark or mark.get('state') != SHOW or not mark.get('season'):
        return ''
    return template % (mark['season'], mark['episode'])


def signature(marks):
    """Empreinte courte des marques : les rangées ne se rechargent que si elle change (avancement
    compté par tranches de 10 %, pour ne pas tout recharger après chaque minute regardée)."""
    import hashlib
    parts = []
    for key in sorted(marks, key=repr):
        mark = marks[key]
        parts.append('%r=%s:%d:%s:%s:%d:%d:%d:%d' % (
            key, mark.get('state', ''), int(mark.get('percent') or 0) // 10, mark.get('season', ''),
            mark.get('episode', ''), bool(mark.get('finished')), bool(mark.get('saved')), bool(mark.get('offline')),
            bool(mark.get('fresh'))))
    return hashlib.md5('|'.join(parts).encode('utf-8')).hexdigest()[:10]


# --- Côté Kodi ----------------------------------------------------------------------------------

MARKS_REV = 'raketa.marks'
MARKS_SIG = 'raketa.marks.sig'


def publish_revision():
    """Change raketa.marks (ajouté aux adresses des rangées par le skin) si les marques ont changé :
    les rangées affichées se rechargent avec « Vu », l'avancement ou l'épisode en cours."""
    import time
    from . import kodi
    sig = signature(current())
    known = kodi.HOME.getProperty(MARKS_SIG)
    if known == sig:
        return False
    kodi.HOME.setProperty(MARKS_SIG, sig)
    if not known:
        return False              # premier calcul (démarrage) : les rangées ont déjà les bonnes marques
    kodi.HOME.setProperty(MARKS_REV, str(int(time.time())))
    return True


def saved_keys():
    """Titres rangés dans une liste ou « À suivre »."""
    from . import lists
    keys = set()
    try:
        store_ = lists.lists()
        names = list(store_.names()) + [lists.QUEUE]
        for name in names:
            for item in store_.items(name):
                tmdb = _tmdb(item.get('tmdb'))
                if tmdb and item.get('kind') in ('movie', 'show', 'episode'):
                    keys.add(('movie', tmdb) if item.get('kind') == 'movie' else ('show', tmdb))
    except Exception:          # liste illisible : pas de marque, jamais d'erreur à l'écran
        pass
    return keys


def offline_keys():
    from . import downloads
    keys = set()
    try:
        for item in downloads.store().all():
            if item.get('state') != downloads.DONE:
                continue
            key = key_of(item)
            if key:
                keys.add(key)
    except Exception:
        pass
    return keys


def current():
    """Marques du profil en cours (reprise, listes, téléchargements)."""
    from . import player
    try:
        entries = list(player.resume_store()._all().values())
    except Exception:
        entries = []
    from . import newepisodes
    return build(entries, saved_keys(), offline_keys(), newepisodes.fresh_shows())


def apply(item, mark, show_template):
    """Pose la marque sur un ListItem Kodi (propriétés lues par les affiches du skin)."""
    if not mark:
        return
    state = mark.get('state')
    if state == WATCHED:
        item.setProperty('raketa.mark', WATCHED)
    elif state == PROGRESS:
        item.setProperty('raketa.mark', PROGRESS)
        item.setProperty('raketa.markpct', str(mark.get('percent') or 0))
    elif state == SHOW:
        line = show_line(mark, show_template)
        if line:
            item.setProperty('raketa.mark', SHOW)
            item.setProperty('raketa.markline', line)
    if mark.get('saved'):
        item.setProperty('raketa.saved', 'true')
    if mark.get('offline'):
        item.setProperty('raketa.offline', 'true')
    if mark.get('fresh'):
        item.setProperty('raketa.newep', 'true')           # un épisode vient de sortir
