# -*- coding: utf-8 -*-
"""Propositions pendant la saisie d'une recherche : affiches des titres qui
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


# Genres TMDB utiles au filtre du profil Enfants (noms compris par profiles.kid_friendly).
GENRES = {16: 'Animation', 10751: 'Family', 10762: 'Kids', 27: 'Horror', 53: 'Thriller', 80: 'Crime',
          10752: 'War', 10768: 'War Politics', 9648: 'Mystery', 18: 'Drama', 10766: 'Soap',
          10764: 'Reality', 10763: 'News', 10767: 'Talk'}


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
                    'tmdb': item.get('id'), 'poster': POSTER + item['poster_path'] if item.get('poster_path') else '',
                    'genre': [GENRES[g] for g in item.get('genre_ids') or [] if g in GENRES]})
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


DETAILS = 'https://api.themoviedb.org/3/%s/%s?'
IMAGES = 'https://image.tmdb.org/t/p/'


def parse_imdb(data):
    value = (data or {}).get('imdb_id') or ''
    return value if value.startswith('tt') else ''


def pick_trailer(videos, language='fr'):
    """Clé YouTube de la meilleure bande-annonce de la fiche TMDB.

    Dans la langue de Kodi, sinon en anglais, sinon une autre ; bande-annonce avant teaser,
    officielle avant le reste, puis la plus nette. '' s'il n'y en a pas."""
    best, best_rank = '', None
    for video in (videos or {}).get('results') or []:
        if video.get('site') != 'YouTube' or not video.get('key') or video.get('type') not in ('Trailer', 'Teaser'):
            continue
        lang = video.get('iso_639_1') or ''
        try:
            size = int(video.get('size') or 0)
        except (TypeError, ValueError):
            size = 0
        rank = (0 if lang == language else 1 if lang == 'en' else 2,
                0 if video.get('type') == 'Trailer' else 1,
                0 if video.get('official') else 1,
                -size)
        if best_rank is None or rank < best_rank:
            best, best_rank = video['key'], rank
    return best


def parse_details(data, language='fr'):
    """{'imdb': 'tt…', 'art': {...}, 'saga': {...}, 'trailer': 'clé YouTube'} depuis la fiche TMDB
    (avec external_ids et videos)."""
    data = data or {}
    imdb = parse_imdb(data) or parse_imdb(data.get('external_ids'))
    art = {}
    if data.get('poster_path'):
        art['poster'] = art['thumb'] = IMAGES + 'w342' + data['poster_path']
    if data.get('backdrop_path'):
        art['fanart'] = art['landscape'] = IMAGES + 'w780' + data['backdrop_path']
    found = {'imdb': imdb, 'art': art, 'trailer': pick_trailer(data.get('videos'), language)}
    # De quoi habiller l'écran de recherche des liens (résumé, année, genre, durée, note).
    date = data.get('release_date') or data.get('first_air_date') or ''
    runtime = data.get('runtime') or (data.get('episode_run_time') or [0])[0] or 0
    found.update(plot=data.get('overview') or '', year=date[:4], runtime=int(runtime or 0),
                 genres=[g.get('name') for g in data.get('genres') or [] if g.get('name')],
                 rating=round(float(data.get('vote_average') or 0), 1),
                 released=data.get('release_date') or '')    # film pas encore sorti : pas de torrent
    saga = data.get('belongs_to_collection') or {}
    if saga.get('id'):
        # Film d'une saga (Dune, Harry Potter…) : de quoi montrer les autres films.
        found['saga'] = {'id': str(saga['id']), 'name': saga.get('name') or '',
                         'poster': IMAGES + 'w342' + saga['poster_path'] if saga.get('poster_path') else '',
                         'fanart': IMAGES + 'w780' + saga['backdrop_path'] if saga.get('backdrop_path') else ''}
    return found


def fetch_details(kind, tmdb, api_key, language='fr-FR', timeout=5):
    kind = 'tv' if kind in ('episode', 'tv', 'show') else 'movie'
    short = (language or 'fr')[:2]
    url = DETAILS % (kind, tmdb) + urlencode({'api_key': api_key, 'language': language,
                                              'append_to_response': 'external_ids,videos',
                                              'include_video_language': '%s,en,null' % short})
    request = Request(url, headers={'User-Agent': 'RaketaFlow/2.4 (Kodi)', 'Accept': 'application/json'})
    response = urlopen(request, timeout=timeout)
    try:
        return parse_details(json.loads(response.read().decode('utf-8')), short)
    finally:
        response.close()


# --- Côté Kodi ----------------------------------------------------------------------------------

MISS_FOR = 30 * 60                     # une fiche TMDB introuvable n'est redemandée qu'après 30 min


def details_for(kind, tmdb):
    """IMDb, images et saga d'un titre TMDB, gardés 90 jours (sous-titres, affiches, sagas)."""
    import os
    import xbmc
    import xbmcaddon
    from . import kodi, store
    tmdb = str(tmdb or '')
    if not tmdb.isdigit():
        return {}
    cache = store.Cache(os.path.dirname(kodi.profile_path('ids', 'x')))
    key = 'd5:%s:%s' % ('tv' if kind in ('episode', 'show', 'tv', 'tvshow') else 'movie', tmdb)
    known = cache.get(key, 90 * 24 * 3600)
    if known is not None:
        return known
    if cache.get('miss:' + key, MISS_FOR) is not None:
        return {}                       # échec récent : pas 5 s d'attente à chaque affiche ou lecture
    try:
        api_key = xbmcaddon.Addon('plugin.video.vstream').getSetting('api_tmdb')
    except RuntimeError:
        api_key = ''
    if not api_key:
        return {}
    language = xbmc.getLanguage(xbmc.ISO_639_1) or 'fr'
    try:
        found = fetch_details(kind, tmdb, api_key, '%s-%s' % (language, language.upper()))
    except Exception as error:          # pas de réseau : on réessaiera dans un moment
        kodi.log('Fiche TMDB %s : %s' % (key, error), xbmc.LOGDEBUG)
        cache.put('miss:' + key, 1)
        return {}
    cache.put(key, found)
    return found


def imdb_for(kind, tmdb):
    return details_for(kind, tmdb).get('imdb', '')


def _history_store():
    from . import kodi, store
    return store.JsonDict(kodi.user_path('search_history.json'))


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
    found = cache.get(query.lower(), 24 * 3600)      # (filtré plus bas pour le profil Enfants)
    try:
        api_key = xbmcaddon.Addon('plugin.video.vstream').getSetting('api_tmdb') if found is None else ''
    except RuntimeError:
        api_key = ''
    found = found or []
    if api_key:
        language = xbmc.getLanguage(xbmc.ISO_639_1) or 'fr'
        try:
            found = fetch(query, api_key, '%s-%s' % (language, language.upper()))
        except Exception as error:      # pas de réseau : seulement l'historique
            kodi.log('Propositions : %s' % error, xbmc.LOGDEBUG)
            found = []
        if found:
            cache.put(query.lower(), found)
    from . import profiles
    if profiles.is_kids():
        found = profiles.kid_filter(found)          # pas d'affiche d'horreur sous le clavier des enfants
    old = [{'title': q, 'history': True} for q in history_matches(history, query)[:3]]
    titles = set(f['title'].lower() for f in found)
    return [h for h in old if h['title'].lower() not in titles] + found


def pick_show(results, name, year=None):
    """Identifiant TMDB de la série `name` parmi des résultats « multi » (nom exact d'abord)."""
    shows = [r for r in results or [] if r.get('kind') == 'show' and r.get('tmdb')]
    wanted = (name or '').strip().lower()
    exact = [r for r in shows if r['title'].strip().lower() == wanted]
    if year and exact:
        exact = [r for r in exact if r.get('year') == str(year)] or exact
    found = exact or shows[:1]
    return found[0]['tmdb'] if found else None


_SHOW_IDS = {}


def find_show_id(name, year=None):
    """Série TMDB par son nom (lecture lancée depuis Elementum), gardée le temps de la session."""
    if not name:
        return None
    if name not in _SHOW_IDS:
        try:
            import xbmcaddon
            api_key = xbmcaddon.Addon('plugin.video.vstream').getSetting('api_tmdb')
        except Exception:
            api_key = ''
        if not api_key:
            return None
        found = None
        for language in ('en-US', 'fr-FR'):          # Kodi donne le titre de la série tel qu'Elementum l'a reçu
            try:
                found = pick_show(fetch(name, api_key, language), name)
            except Exception:
                found = None
            if found:
                break
        _SHOW_IDS[name] = found
    return _SHOW_IDS[name]

