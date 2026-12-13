# -*- coding: utf-8 -*-
"""Propositions pendant la saisie d'une recherche (comme Netflix) : affiches des titres qui
correspondent aux lettres tapées, et dernières recherches tant qu'il y a moins de 2 lettres.

La clé TMDb est celle que vStream utilise déjà (lue dans ses réglages, jamais recopiée ici).
"""
import json
import time

try:
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urllib import urlencode
    from urllib2 import Request, urlopen

TMDB = 'https://api.themoviedb.org/3/search/multi?'
POSTER = 'https://image.tmdb.org/t/p/w185'
MIN_LETTERS = 2
LIMIT = 12
HISTORY_MAX = 12
DEBOUNCE = 0.6        # s : on attend que la saisie se pose avant d'interroger TMDb


def parse_results(data, limit=LIMIT):
    """Résultats TMDb « multi » -> [{'title', 'year', 'kind', 'tmdb', 'poster'}] (films et séries)."""
    out = []
    seen = set()
    results = sorted((data or {}).get('results') or [], key=lambda r: -(r.get('popularity') or 0))
    for item in results:
        kind = item.get('media_type')
        if kind not in ('movie', 'tv'):
            continue
        title = item.get('title') if kind == 'movie' else item.get('name')
        date = item.get('release_date') if kind == 'movie' else item.get('first_air_date')
        if not title or (title.lower(), kind) in seen:
            continue
        seen.add((title.lower(), kind))
        out.append({'title': title, 'year': (date or '')[:4], 'kind': 'movie' if kind == 'movie' else 'show',
                    'tmdb': item.get('id'), 'poster': POSTER + item['poster_path'] if item.get('poster_path') else ''})
        if len(out) >= limit:
            break
    return out


def remember(history, query, limit=HISTORY_MAX):
    """Ajoute une recherche en tête de l'historique (sans doublon, casse ignorée)."""
    query = (query or '').strip()
    if len(query) < MIN_LETTERS:
        return list(history or [])
    rest = [q for q in (history or []) if q.lower() != query.lower()]
    return ([query] + rest)[:limit]


def history_matches(history, query):
    """Recherches passées qui commencent comme la saisie (toutes si la saisie est vide)."""
    query = (query or '').strip().lower()
    return [q for q in (history or []) if q.lower().startswith(query)]


def fetch(query, api_key, language='fr-FR', timeout=6):
    url = TMDB + urlencode({'api_key': api_key, 'language': language, 'query': query, 'include_adult': 'false',
                            'page': 1})
    request = Request(url, headers={'User-Agent': 'RaketaFlow/2.2 (Kodi)', 'Accept': 'application/json'})
    response = urlopen(request, timeout=timeout)
    try:
        return parse_results(json.loads(response.read().decode('utf-8')))
    finally:
        response.close()


# --- Côté Kodi ----------------------------------------------------------------------------------

def _history_store():
    from . import kodi, store
    return store.JsonDict(kodi.profile_path('search_history.json'))


def save_search(query):
    data = _history_store()
    data.set('items', remember(data.get('items') or [], query))


def _keyboard_text():
    import xbmc
    return xbmc.getInfoLabel('Control.GetLabel(312).index(1)')


def items(query):
    """Propositions pour la saisie en cours (appelé par la rangée du clavier)."""
    import xbmc
    import xbmcaddon
    from . import kodi, store
    query = (query or '').strip()
    history = _history_store().get('items') or []
    if len(query) < MIN_LETTERS:
        return [{'title': q, 'history': True} for q in history_matches(history, query)]
    time.sleep(DEBOUNCE)
    if _keyboard_text().strip() != query:
        return []                                  # l'utilisateur a continué à taper
    import os
    cache = store.Cache(os.path.dirname(kodi.profile_path('suggest', 'x')))
    cached = cache.get(query.lower(), 24 * 3600)
    if cached is not None:
        return cached
    try:
        api_key = xbmcaddon.Addon('plugin.video.vstream').getSetting('api_tmdb')
    except RuntimeError:
        api_key = ''
    found = []
    if api_key:
        language = xbmc.getLanguage(xbmc.ISO_639_1) or 'fr'
        try:
            found = fetch(query, api_key, '%s-%s' % (language, language.upper()))
        except Exception as error:      # pas de réseau : seulement l'historique
            kodi.log('Propositions : %s' % error, xbmc.LOGDEBUG)
            found = []
        if found:
            cache.put(query.lower(), found)
    old = [{'title': q, 'history': True} for q in history_matches(history, query)[:3]]
    titles = set(f['title'].lower() for f in found)
    return [h for h in old if h['title'].lower() not in titles] + found
