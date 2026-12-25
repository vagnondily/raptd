# -*- coding: utf-8 -*-
"""Listes Trakt d'une plateforme (Netflix, Prime Video…), affichées en tête de sa page.

Personne n'a d'adresse à taper : Raketa cherche les listes publiques de Trakt qui portent le nom de la
plateforme. Dans l'ordre : tes propres listes, les comptes qui tiennent une liste par plateforme
(gagnes, streamlists), puis la recherche de Trakt, les plus aimées d'abord. Le choix est relu une fois
par jour ; les titres d'une liste sont relus comme ceux des autres rangées. Trakt muet : le dernier
choix connu reste.
"""
import re
import time

# (mots cherchés sur Trakt, nom reconnu dans le titre d'une liste)
NAMES = {
    'netflix': ('netflix', r'\bnetflix\b'),
    'prime': ('amazon prime', r'\b(?:amazon(?:\s+prime)?(?:\s+video)?|prime\s+video)\b'),
    'disney': ('disney plus', r'\bdisney\s*(?:\+|plus\b)'),
    'apple': ('apple tv', r'\bapple\s*tv\b\s*(?:\+|plus\b)?'),
    'canal': ('canal plus', r'\bcanal\s*(?:\+|plus\b)'),
    'max': ('hbo max', r'\b(?:hbo(?:\s+max)?|max\s+originals?)\b'),
    'paramount': ('paramount plus', r'\bparamount\s*(?:\+|plus\b)'),
    'hulu': ('hulu', r'\bhulu\b'),
    'crunchyroll': ('crunchyroll', r'\bcrunchyroll\b'),
}
SEEDS = {'netflix': ('users/gagnes/lists/netflix',), 'prime': ('lists/32385660',)}
PROFILES = ('streamlists', 'gagnes')
MAX_AGE = 24 * 3600
RETRY = 300                  # s : Trakt n'a pas répondu, on ne le redemande pas à chaque rangée
MIN_ITEMS = 10               # une liste de trois titres n'est pas le catalogue d'une plateforme
MAX_LISTS = 25
TRIES = 3                    # listes essayées pour remplir une rangée
_SHOWS = re.compile(r'\b(?:tv|shows?|s[eé]ries?|animes?)\b', re.I)
_MOVIES = re.compile(r'\b(?:movies?|films?)\b', re.I)


def matches(key, name):
    entry = NAMES.get(key)
    return bool(entry and re.search(entry[1], name or '', re.I))


def kind_of(key, name):
    """'movie', 'show' ou '' (les deux) d'après le nom d'une liste (« Apple TV+ » ne dit pas « TV »)."""
    text = re.sub(NAMES[key][1], ' ', name or '', flags=re.I) if key in NAMES else name or ''
    shows, movies = bool(_SHOWS.search(text)), bool(_MOVIES.search(text))
    return '' if shows == movies else 'show' if shows else 'movie'


def choose(key, seeds=(), profiles=(), results=()):
    """Listes gardées pour une plateforme, la meilleure d'abord, une seule fois chacune."""
    out, seen = [], set()
    good = [i for i in results if matches(key, i.get('name')) and (i.get('count') or 0) >= MIN_ITEMS]
    good.sort(key=lambda i: -(i.get('likes') or 0))
    known = [i for i in profiles if matches(key, i.get('name')) and i.get('count') != 0]
    for info in list(seeds) + known + good:
        if info and info.get('id') and info['id'] not in seen:
            seen.add(info['id'])
            out.append(info)
    return out[:MAX_LISTS]


def for_kind(key, infos, kind):
    """Listes où chercher les films ('movie') ou les séries ('show') : jamais « Netflix Movies » pour
    les séries."""
    return [i for i in infos if kind_of(key, i.get('name')) in ('', kind)][:TRIES]


def _store():
    from . import kodi, store
    return store.JsonDict(kodi.profile_path('cache', 'platform_lists.json'))


def _read(key, api, profile):
    """(listes trouvées, Trakt a répondu)."""
    try:
        from urllib.parse import quote
    except ImportError:              # pragma: no cover (Kodi 18)
        from urllib import quote
    from . import providers
    answers = []
    seeds = []
    for path in SEEDS.get(key, ()):
        data = api(path, 6)
        answers.append(data is not None)
        seeds.append(providers.list_info(data))
    known = []
    for name in PROFILES:
        found = profile('users/%s/lists' % name)
        answers.append(found is not None)
        known += found or []
    data = api('search/list?query=%s&page=1&limit=40' % quote(NAMES[key][0]), 6)
    answers.append(isinstance(data, list))
    results = [providers.list_info((item or {}).get('list')) for item in data or [] if isinstance(item, dict)]
    return choose(key, seeds, known, [r for r in results if r]), any(answers)


def lists_of(key, now=None, api=None, profile=None, data=None):
    """Listes Trakt de la plateforme : [{'id', 'name', 'count', 'likes'}], celles de l'utilisateur d'abord."""
    from . import providers
    if key not in NAMES:
        return []
    now = time.time() if now is None else now
    data = _store() if data is None else data
    mine = [{'id': str(i['id']), 'name': i.get('name') or '', 'count': i.get('count') or 0, 'mine': True}
            for i in providers.trakt_lists() if str(i.get('id') or '').isdigit() and matches(key, i.get('name'))]
    saved = data.get(key) or {}
    age = now - float(saved.get('time') or 0)
    found = saved.get('lists') or []
    if not 0 <= age < (MAX_AGE if saved.get('ok') else RETRY):
        found = _refresh(key, data, saved, now, api or providers._api, profile or _profile)
    ids = set(i['id'] for i in mine)
    return mine + [i for i in found if i.get('id') not in ids]


def _profile(path):
    """Listes d'un compte, demandées une seule fois pour toutes les plateformes."""
    from . import providers
    data = _store()
    saved = data.get('_' + path) or {}
    if saved.get('lists') and 0 <= time.time() - float(saved.get('time') or 0) < MAX_AGE:
        return saved['lists']
    found = providers.resolve_profile(path, 6)
    if found:
        data.set('_' + path, {'time': time.time(), 'lists': found})
    return found


def _refresh(key, data, saved, now, api, profile):
    """Relit Trakt. Les trois rangées d'une page le demandent en même temps : une seule le fait, les
    autres attendent sa réponse."""
    from . import kodi
    busy = 'raketa.platlists.%s' % key
    try:
        since = float(kodi.HOME.getProperty(busy) or 0)
    except ValueError:
        since = 0
    if 0 <= time.time() - since < 30:
        until = time.time() + 15
        monitor = kodi.monitor()
        while kodi.HOME.getProperty(busy) and time.time() < until and not monitor.waitForAbort(0.2):
            pass
        return (data.get(key) or saved).get('lists') or []
    kodi.HOME.setProperty(busy, str(time.time()))
    try:
        found, answered = _read(key, api, profile)
        if not answered:
            found = saved.get('lists') or []
        data.set(key, {'time': now, 'ok': bool(answered and found), 'lists': found})
        kodi.log('Listes Trakt de %s : %d%s' % (key, len(found), '' if answered else ' (Trakt ne répond pas)'))
        return found
    finally:
        kodi.HOME.clearProperty(busy)
