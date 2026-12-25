# -*- coding: utf-8 -*-
"""Listes Trakt d'une plateforme (Netflix, Prime Video…), affichées en tête de sa page.

Personne n'a d'adresse à taper : Raketa cherche les listes publiques de Trakt qui portent le nom de la
plateforme. Dans l'ordre : tes propres listes, les comptes qui tiennent une liste par plateforme
(gagnes, streamlists), puis la recherche de Trakt, les plus aimées d'abord. Le choix est relu une fois
par jour, par le service : la page montre tout de suite le dernier choix connu. Trakt muet : il reste.
"""
import re
import threading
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
KEEP_OLD = 7 * 24 * 3600     # réponses incomplètes : les listes déjà connues restent une semaine
RETRY = 300                  # s : Trakt n'a pas répondu, on ne le redemande pas à chaque rangée
READ_FOR = 8                 # s au plus pour la première lecture, demandes faites en même temps
DUE = 'raketa.platlists.due'  # plateformes affichées dont le choix est à relire (service)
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


def _keep(data, key, value):
    try:
        data.set(key, value)
    except (IOError, OSError) as error:          # mémoire de la box pleine : la page s'affiche quand même
        from . import kodi
        kodi.log('Listes Trakt : %s' % error)


def _together(jobs, seconds=READ_FOR):
    """Réponses de plusieurs demandes faites en même temps (None : pas arrivée à temps)."""
    answers = [None] * len(jobs)

    def run(n):
        try:
            answers[n] = jobs[n]()
        except Exception as error:
            from . import kodi
            kodi.log('Listes Trakt : %s' % error)
    threads = [threading.Thread(target=run, args=(n,)) for n in range(len(jobs))]
    deadline = time.time() + seconds
    for thread in threads:
        thread.daemon = True
        thread.start()
    for thread in threads:
        thread.join(max(0.1, deadline - time.time()))
    return list(answers)


def _read(key, api, profile):
    """(listes trouvées, Trakt a répondu à tout)."""
    try:
        from urllib.parse import quote
    except ImportError:              # pragma: no cover (Kodi 18)
        from urllib import quote
    from . import providers
    paths = SEEDS.get(key, ())
    search = 'search/list?query=%s&page=1&limit=40' % quote(NAMES[key][0])
    answers = _together([lambda p=p: api(p, 6) for p in paths]
                        + [lambda n=n: profile('users/%s/lists' % n) for n in PROFILES] + [lambda: api(search, 6)])
    seeds = [providers.list_info(data) for data in answers[:len(paths)]]
    known = [info for found in answers[len(paths):-1] for info in found or []]
    data = answers[-1] if isinstance(answers[-1], list) else None
    results = [providers.list_info((item or {}).get('list')) for item in data or [] if isinstance(item, dict)]
    asked = list(paths) + ['users/%s/lists' % name for name in PROFILES]
    # (une liste ou un compte supprimés : Trakt a répondu)
    return (choose(key, seeds, known, [r for r in results if r]),
            data is not None and all(answer is not None or providers.is_gone(path)
                                     for path, answer in zip(asked, answers)))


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
        if found:
            _ask_service(key)                    # déjà connues : la page s'affiche tout de suite
        else:
            found = _refresh(key, data, saved, now, api or providers._api, profile or _profile)
    ids = set(i['id'] for i in mine)
    return mine + [i for i in found if i.get('id') not in ids]


def _ask_service(key):
    from . import kodi
    due = [k for k in kodi.HOME.getProperty(DUE).split(',') if k]
    if key not in due:
        kodi.HOME.setProperty(DUE, ','.join(due + [key]))


def refresh_due(api=None, profile=None, data=None, now=None):
    """Service, au repos : relit le choix d'une plateforme affichée il y a peu. Vrai si c'est fait."""
    from . import kodi, providers
    due = [k for k in kodi.HOME.getProperty(DUE).split(',') if k in NAMES]
    kodi.HOME.setProperty(DUE, ','.join(due[1:]))
    if not due:
        return False
    data = _store() if data is None else data
    _refresh(due[0], data, data.get(due[0]) or {}, time.time() if now is None else now,
             api or providers._api, profile or _profile)
    return True


def forget_failures(data=None):
    """La connexion est revenue : une lecture ratée ne fait plus attendre RETRY."""
    data = _store() if data is None else data
    for key, saved in list(data.all().items()):
        if isinstance(saved, dict) and saved.get('ok') is False and saved.get('time'):
            _keep(data, key, dict(saved, time=0))


def _profile(path):
    """Listes d'un compte, demandées une seule fois pour toutes les plateformes."""
    from . import providers
    data = _store()
    saved = data.get('_' + path) or {}
    if saved.get('lists') and 0 <= time.time() - float(saved.get('time') or 0) < MAX_AGE:
        return saved['lists']
    found = providers.resolve_profile(path, 6)
    if found and len(found) % providers.PROFILE_LIMIT:          # (compte rond : la page suivante a pu manquer)
        _keep(data, '_' + path, {'time': time.time(), 'lists': found})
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
        until = time.time() + READ_FOR + 4
        monitor = kodi.monitor()
        while kodi.HOME.getProperty(busy) and time.time() < until and not monitor.waitForAbort(0.2):
            pass
        return (data.get(key) or saved).get('lists') or []
    kodi.HOME.setProperty(busy, str(time.time()))
    try:
        found, answered = _read(key, api, profile)
        if not answered:
            # Réponse incomplète : les listes connues restent, et on redemandera bientôt (une seule recherche
            # ratée ne laissait qu'une liste sur vingt-cinq pendant un jour).
            kodi.log('Listes Trakt de %s : réponse incomplète (%d)' % (key, len(found)))
            if not found or now - float(saved.get('whole') or saved.get('time') or now) < KEEP_OLD:
                ids = set(i['id'] for i in found)
                found = found + [i for i in saved.get('lists') or [] if i.get('id') not in ids]
        whole = now if answered else saved.get('whole') or saved.get('time') or now
        _keep(data, key, {'time': now, 'ok': bool(answered and found), 'lists': found[:MAX_LISTS], 'whole': whole})
        kodi.log('Listes Trakt de %s : %d' % (key, len(found)))
        return found
    finally:
        kodi.HOME.clearProperty(busy)
