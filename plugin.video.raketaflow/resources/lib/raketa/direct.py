# -*- coding: utf-8 -*-
"""Rangées TMDB et Trakt lues directement, sans passer par vStream.

Pour une rangée, vStream lit une page TMDB puis va chercher les détails de chaque titre un par
un : 3 à 15 s sur une Mi Box 2, et une des 2 places de chargement occupée pendant ce temps (les
autres rangées et le dossier qu'on vient d'ouvrir attendent derrière). Raketa lit la même page en
un seul appel et fabrique les mêmes éléments que ceux que vStream lui rendait (mêmes adresses
globalSearch, donc même lecture, mêmes saisons). Au moindre souci (pas de clé, réseau, réponse
vide), read() rend None et la rangée repasse par vStream comme avant.
"""
import json
import os
import re
import threading
import time
import zlib

from . import vstream

try:
    from .later import Request, urlopen_again as urlopen     # connexion gardée d'une fiche à l'autre
except ImportError:              # pragma: no cover (Kodi 18)
    from urllib2 import Request, urlopen

TMDB_API = 'https://api.themoviedb.org/3/'
TRAKT_API = 'https://api.trakt.tv/'
IMG = 'https://image.tmdb.org/t/p/'
TIMEOUT = 8
PER_PAGE = 20                 # titres par page Trakt (comme vStream)
DETAILS_MAX_AGE = 14 * 24 * 3600
GONE_MAX_AGE = 3 * 24 * 3600        # titre que TMDB n'a plus : redemandé après 3 jours
DETAILS_THREADS = 4

# Noms des genres TMDB, comme vStream (resources/lib/tmdb.py, TMDB_GENRES) : le profil Enfants
# et « Pour toi » comparent ces noms.
GENRES = {
    12: 'Aventure', 14: 'Fantastique', 16: 'Animation', 18: 'Drame', 27: 'Horreur', 28: 'Action',
    35: 'Comédie', 36: 'Histoire', 37: 'Western', 53: 'Thriller', 80: 'Crime', 99: 'Documentaire',
    878: 'Science-Fiction', 9648: 'Mystère', 10402: 'Musique', 10749: 'Romance', 10751: 'Familial',
    10752: 'Guerre', 10759: 'Action & Aventure', 10762: 'Kids', 10763: 'News', 10764: 'Réalité',
    10765: 'Science-Fiction & Fantastique', 10766: 'Feuilleton', 10767: 'Talk',
    10768: 'Guerre & Politique', 10769: 'Etranger', 10770: 'Téléfilm'}

# Rangées toutes faites de vStream (sites/themoviedb_org.py) : leurs filtres TMDB.
_MOVIE_HELPERS = {
    'showMoviesNews': 'sort_by=primary_release_date.desc&without_genres=99&vote_count.gte=10',
    'showMoviesBoxOffice': ('sort_by=primary_release_date.desc&with_release_type=3&region=FR&'
                            'without_genres=99&vote_count.gte=100'),
    'showMoviesPopular': 'sort_by=popularity.desc&with_release_type=3&without_genres=99&vote_count.gte=1000',
    'showMoviesTop': 'sort_by=vote_average.desc&vote_count.gte=4000&',
}
_NO_ADULT = 'without_companies=125825&'
_SERIES_HELPERS = {
    'showSeriesNews': ('with_original_language=en|fr&sort_by=first_air_date.desc&vote_count.gte=10', ''),
    'showSeriesTop': ('with_original_language=en|fr&sort_by=vote_average.desc&vote_count.gte=1900&', ''),
    'showAnimes': ('with_keywords=210024&', _NO_ADULT + 'vote_count.gte=150&'),
    'showAnimesNews': ('sort_by=first_air_date.desc&with_keywords=210024&', _NO_ADULT + 'vote_count.gte=150&'),
    'showAnimesTop': ('with_keywords=210024&sort_by=vote_average.desc&vote_count.gte=800&', _NO_ADULT),
}
_MOVIE_DEFAULT = 'with_original_language=en|fr'
_SERIES_DEFAULT = '&without_genres=10767|10763|10764&with_status=0|2|3'


_GONE = set()                # fiches que TMDB n'a plus (ce n'est pas une panne)


def _gone(error):
    """TMDB dit lui-même que la fiche n'existe pas (code 34). La page 404 d'un réseau d'hôtel ou d'opérateur : non."""
    if getattr(error, 'code', 0) != 404:
        return False
    try:
        body = error.read(4096)
        if body[:2] == b'\x1f\x8b':
            body = zlib.decompress(body, 16 + zlib.MAX_WBITS)
        return json.loads(body.decode('utf-8')).get('status_code') == 34
    except Exception:
        return False


def _http_json(url, headers=None, timeout=TIMEOUT):
    """(données JSON, en-têtes) ou None."""
    # Réponses compressées : 5 à 8 fois moins à télécharger sur une connexion lente.
    request = Request(url, headers=dict({'User-Agent': 'RaketaFlow (Kodi)', 'Accept': 'application/json',
                                         'Accept-Encoding': 'gzip'}, **(headers or {})))
    try:
        response = urlopen(request, timeout=timeout)
        try:
            body, sent = response.read(), dict((k.lower(), v) for k, v in response.headers.items())
        finally:
            response.close()
        if sent.get('content-encoding', '').lower() == 'gzip':
            body = zlib.decompress(body, 16 + zlib.MAX_WBITS)
        return json.loads(body.decode('utf-8')), sent
    except Exception as error:
        if _gone(error) and len(_GONE) < 500:
            _GONE.add(url)
        return None


class Config(object):
    """Réglages de vStream utiles ici (clé TMDB, langue, contenu adulte) et taille des images."""

    def __init__(self, api_key='', lang='fr-FR', adult=False, light=False, trakt_key='', cache=None,
                 get=_http_json, per_page=PER_PAGE):
        self.api_key = api_key
        self.lang = lang or 'fr-FR'
        self.adult = adult
        self.light = light
        self.trakt_key = trakt_key
        self.cache = cache
        self.get = get
        self.per_page = per_page
        self.incomplete = False       # une fiche TMDB n'est pas arrivée à temps (titre sans affiche)

    def hurry(self, seconds):
        """Attend moins longtemps une réponse (une copie est déjà là pour la remplacer)."""
        if self.get is _http_json:
            self.get = lambda url, headers=None: _http_json(url, headers, seconds)

    def poster(self, path):
        return IMG + ('w342' if self.light else 'w500') + path if path else ''

    def fanart(self, path):
        return IMG + ('w780' if self.light else 'w1280') + path if path else ''


def kodi_config():
    """Config lue dans Kodi (vStream installé), ou None."""
    try:
        import xbmcaddon
        from . import kodi, perf, providers, store
        addon = xbmcaddon.Addon(vstream.ADDON_ID)
        key = addon.getSetting('api_tmdb')
        if not key:
            return None
        meta = store.Cache(os.path.dirname(kodi.profile_path('meta', 'index')))
        per_page = addon.getSetting('trakt_number_element')
        return Config(per_page=int(per_page) if per_page.isdigit() and 5 <= int(per_page) <= 100 else PER_PAGE,
                      api_key=key, lang=addon.getSetting('tmdb_lang') or 'fr-FR',
                      adult=addon.getSetting('contenu_adulte') == 'true', light=perf.light_mode(),
                      trakt_key=providers._vstream_trakt_key(), cache=meta)
    except Exception:
        return None


# --- Adresses vStream comprises -------------------------------------------------------------------

def _tmdb_plan(params, adult):
    """(type, siteUrl, term, page) d'une liste TMDB de vStream, ou None."""
    function = params.get('function', '')
    site_url = params.get('siteUrl', '')
    page = params.get('page') or '1'
    if not str(page).isdigit():
        return None
    if params.get('sSearch') and function in ('showMovies', 'showSeries'):
        # Recherche par nom (le texte est déjà encodé : discover.search_paths). Lue ici, elle dit aussi
        # quelles séries sont des animés, ce que les listes de vStream ne disent pas.
        kind = 'movie' if function == 'showMovies' else 'tv'
        return kind, 'search/' + kind, 'query=' + params['sSearch'], int(page)
    if not site_url:
        return None
    if function == 'showMovies' or function in _MOVIE_HELPERS:
        kind = 'movie'
        if 'term' in params:
            term = params['term']
        elif function in _MOVIE_HELPERS:
            term = _MOVIE_HELPERS[function] + '&' + _MOVIE_DEFAULT
        else:
            term = _MOVIE_DEFAULT
    elif function == 'showSeries' or function in _SERIES_HELPERS:
        kind = 'tv'
        if 'term' in params:
            term = params['term']
        elif function in _SERIES_HELPERS:
            base, safe = _SERIES_HELPERS[function]
            term = base + ('' if adult else safe) + _SERIES_DEFAULT
        else:
            term = _SERIES_DEFAULT
    else:
        return None
    return kind, site_url, term, int(page)


def _trakt_plan(params):
    """(siteUrl, sCat) d'une liste Trakt publique de vStream, ou None (compte Trakt nécessaire)."""
    if params.get('function') != 'getTrakt':
        return None
    site_url = (params.get('siteUrl') or '').lstrip('/')
    if not site_url or any(part in '/' + site_url for part in ('/sync/', '/my/', '/recommendations/', 'users/me/')):
        return None
    if site_url.startswith('users/') and '/lists/' not in site_url:
        return None                           # historique, collection… d'un compte
    if params.get('limite'):
        return None
    return site_url, params.get('sCat', '')


_SEASONS = re.compile(r'^tv/(\d+)$')
_EPISODES = re.compile(r'^tv/(\d+)/season/(\d+)$')


def _series_plan(params):
    """('seasons', id, None) ou ('episodes', id, saison) d'une série TMDB de vStream, ou None."""
    site_url = params.get('siteUrl', '')
    if params.get('function') == 'showSeriesSaison':
        match = _SEASONS.match(site_url)
        return ('seasons', match.group(1), None) if match else None
    if params.get('function') == 'showSeriesEpisode':
        match = _EPISODES.match(site_url)
        return ('episodes', match.group(1), match.group(2)) if match else None
    return None


def is_series(path):
    """Saisons d'une série ou épisodes d'une saison (TMDB)."""
    params = vstream.params_of(path)
    return params.get('site') == 'themoviedb_org' and _series_plan(params) is not None


def supports(path):
    params = vstream.params_of(path)
    if params.get('site') == 'themoviedb_org':
        return _tmdb_plan(params, False) is not None or _series_plan(params) is not None
    if params.get('site') == 'cTrakt':
        return _trakt_plan(params) is not None
    return False


# --- Éléments au format de vStream (ceux que catalog.convert sait lire) ---------------------------

def _year(date):
    text = str(date or '')[:4]
    return int(text) if text.isdigit() else 0


def _movie_item(conf, info):
    tmdb = str(info.get('id') or '')
    title = info.get('title') or info.get('name') or ''
    if not tmdb or not title:
        return None
    poster, fanart = conf.poster(info.get('poster_path')), conf.fanart(info.get('backdrop_path'))
    path = vstream.url(site='globalSearch', function='showSearch', siteUrl='http://tmdb/%s' % tmdb,
                       sMovieTitle=title, sThumb=poster, sTmdbId=tmdb, type='film', searchtext=title, sCat='1')
    return _item(path, title, poster, fanart, info, _year(info.get('release_date')))


def _show_item(conf, info):
    tmdb = str(info.get('id') or '')
    title = info.get('name') or info.get('title') or ''
    if not tmdb or not title:
        return None
    poster, fanart = conf.poster(info.get('poster_path')), conf.fanart(info.get('backdrop_path'))
    path = vstream.url(site='globalSearch', function='searchMovie', siteUrl='tv/%s' % tmdb, sMovieTitle=title,
                       sThumb=poster, sId=tmdb, sFanart=fanart, sTmdbId=tmdb, searchtext=title)
    return _item(path, title, poster, fanart, info, _year(info.get('first_air_date')))


def is_anime(info):
    """Animation japonaise (fiche ou ligne de liste TMDB)."""
    ids = info.get('genre_ids') or [g.get('id') for g in info.get('genres') or [] if isinstance(g, dict)]
    return 16 in ids and (info.get('original_language') == 'ja' or 'JP' in (info.get('origin_country') or ()))


def _item(path, title, poster, fanart, info, year):
    ids = info.get('genre_ids') or [g.get('id') for g in info.get('genres') or [] if isinstance(g, dict)]
    art = {}
    if poster:
        art.update(poster=poster, thumb=poster)
    if fanart:
        art['fanart'] = fanart
    return {'label': title, 'path': path, 'folder': True, 'art': art, 'plot': info.get('overview') or '',
            'anime': is_anime(info), 'year': year, 'genre': [GENRES[g] for g in ids if g in GENRES],
            'rating': round(float(info.get('vote_average') or 0), 1)}


# --- Lecture ----------------------------------------------------------------------------------

def read(path, conf):
    """(éléments au format vStream, adresse de la page suivante) ou None (vStream prend le relais)."""
    if conf is None:
        return None
    params = vstream.params_of(path)
    try:
        if params.get('site') == 'themoviedb_org':
            if _series_plan(params):
                return _read_series(params, conf)
            return _read_tmdb(params, conf)
        if params.get('site') == 'cTrakt':
            return _read_trakt(params, conf)
    except Exception:
        return None
    return None


def _read_tmdb(params, conf):
    plan = _tmdb_plan(params, conf.adult)
    if not plan or not conf.api_key:
        return None
    kind, site_url, term, page = plan
    query = '%s&page=%d' % (term, page) if term else 'page=%d' % page
    url = '%s%s?language=%s&api_key=%s&%s' % (TMDB_API, site_url, conf.lang, conf.api_key, query.lstrip('&'))
    answer = conf.get(url)
    if not answer or not isinstance(answer[0], dict):
        return None
    data = answer[0]
    make = _movie_item if kind == 'movie' else _show_item
    if data.get('results') == []:
        return [], None               # réponse valable, sans titre : vStream n'en trouverait pas plus
    items = [i for i in (make(conf, r) for r in data.get('results') or [] if isinstance(r, dict)) if i]
    if not items:
        return None
    following = None
    if page < min(int(data.get('total_pages') or 1), 500):
        function = 'showMovies' if kind == 'movie' else 'showSeries'
        following = vstream.tmdb_url(function, sSearch=params['sSearch'], page=page + 1) if params.get('sSearch') \
            else vstream.tmdb_url(function, siteUrl=site_url, page=page + 1, term=term)
    return items, following


def _read_series(params, conf):
    """Saisons d'une série, ou épisodes d'une saison : mêmes éléments que vStream."""
    kind, tmdb, season = _series_plan(params)
    if not conf.api_key:
        return None
    title = params.get('sMovieTitle') or ''
    fanart = params.get('sFanart') or ''
    path = 'tv/%s' % tmdb if kind == 'seasons' else 'tv/%s/season/%s' % (tmdb, season)
    answer = conf.get('%s%s?language=%s&api_key=%s' % (TMDB_API, path, conf.lang, conf.api_key))
    if not answer or not isinstance(answer[0], dict):
        return None
    data = answer[0]
    items = []
    if kind == 'seasons':
        title = title or data.get('name') or ''
        fanart = fanart or conf.fanart(data.get('backdrop_path'))
        show_poster = conf.poster(data.get('poster_path'))
        for entry in data.get('seasons') or []:
            number = entry.get('season_number')
            if not isinstance(number, int):
                continue
            poster = conf.poster(entry.get('poster_path')) or show_poster
            label = 'Saison %d (%s)' % (number, entry.get('episode_count') or 0)
            url = vstream.tmdb_url('showSeriesEpisode', siteUrl='tv/%s/season/%d' % (tmdb, number),
                                   sMovieTitle=title, sThumb=poster, sId=tmdb, sSeason=number, sFanart=fanart,
                                   sTmdbId=tmdb)
            info = dict(entry, genre_ids=[g.get('id') for g in data.get('genres') or [] if isinstance(g, dict)])
            items.append(_item(url, label, poster, fanart, info, _year(entry.get('air_date'))))
    else:
        poster = params.get('sThumb') or ''
        for entry in data.get('episodes') or []:
            number = entry.get('episode_number')
            if not isinstance(number, int):
                continue
            name = entry.get('name') or ''
            label = 'S%s E%d %s' % (season, number, name)
            url = vstream.url(site='globalSearch', function='showSearch',
                              siteUrl='%s| S%02dE%02d' % (title, int(season), number), sMovieTitle=title,
                              sThumb=poster, sTmdbId=tmdb, sSeason=season, sEpisode=number, type='serie',
                              searchtext=title)
            item = _item(url, label, poster, fanart, entry, _year(entry.get('air_date')))
            still = (IMG + 'w300' + entry['still_path']) if entry.get('still_path') else ''
            if still:
                item['art'].update(thumb=still, landscape=still)
            item['folder'] = False
            item['title'] = name
            item['aired'] = entry.get('air_date') or ''       # pas encore sorti : « Sort le … »
            items.append(item)
    if not items and data.get('seasons' if kind == 'seasons' else 'episodes') == []:
        return [], None
    return (items, None) if items else None


def _trakt_get(conf, site_url, page):
    joiner = '&' if '?' in site_url else '?'
    url = '%s%s%spage=%d&limit=%d' % (TRAKT_API, site_url, joiner, page, conf.per_page)
    return conf.get(url, {'Content-Type': 'application/json', 'trakt-api-key': conf.trakt_key,
                          'trakt-api-version': '2'})


# (vStream écrit les listes aimées de deux façons : « users/x/lists/y/items » et « lists/123/items »)
_TRAKT_LIST = re.compile(r'^(?:users/[^/]+/)?lists/[^/?]+/items$')


def _read_trakt(params, conf):
    plan = _trakt_plan(params)
    if not plan or not conf.trakt_key or not conf.api_key:
        return None
    site_url, cat = plan
    page = int(params.get('sPage') or 1) if str(params.get('sPage') or '1').isdigit() else 1
    # Liste mélangée : vStream n'y garde que les films (sCat 1) ou que les séries (sCat 2).
    only = {'1': '/movie', '2': '/show'}.get(cat, '') if _TRAKT_LIST.match(site_url) else ''
    answer = _trakt_get(conf, site_url + only, page)
    if not answer or not isinstance(answer[0], list):
        return None
    data, headers = answer
    wanted = []
    for element in data:
        if not isinstance(element, dict):
            continue
        kind = element.get('type')
        obj = element.get('movie') or element.get('show')
        if obj is None:
            obj = element
            kind = 'movie' if cat == '1' else ('show' if cat in ('2', '3') else '')
        elif not kind:
            kind = 'movie' if element.get('movie') else 'show'
        tmdb = (obj.get('ids') or {}).get('tmdb')
        if kind in ('movie', 'show') and tmdb:
            wanted.append(('movie' if kind == 'movie' else 'tv', str(tmdb), obj))
    if not data:
        # Liste Trakt vide : ce n'est pas une panne. Côté séries, elle peut n'avoir que des saisons ou des
        # épisodes (ordre de visionnage d'une saga) : vStream en montre les séries.
        return None if only == '/show' else ([], None)
    if not wanted:
        return None
    found = details_many(conf, [(k, t) for k, t, _ in wanted])
    if any((k, t) not in found for k, t, _ in wanted):
        conf.incomplete = True        # titres sans affiche : liste relue au repos, pas gardée telle quelle
    items = []
    for kind, tmdb, obj in wanted:
        info = found.get((kind, tmdb)) or {'id': tmdb, 'title': obj.get('title'), 'name': obj.get('title'),
                                            'release_date': str(obj.get('year') or ''),
                                            'first_air_date': str(obj.get('year') or '')}
        item = _movie_item(conf, info) if kind == 'movie' else _trakt_show_item(conf, info)
        if item:
            items.append(item)
    if not items:
        return None
    following = None
    count = headers.get('x-pagination-page-count')
    if count and str(count).isdigit() and page < int(count):
        following = vstream.url(site='cTrakt', function='getTrakt', siteUrl=params.get('siteUrl'),
                                sCat=cat, sPage=page + 1)
    return items, following


def _trakt_show_item(conf, info):
    """Série d'une liste Trakt : comme vStream (showSearch, sCat 2), ses saisons TMDB à l'ouverture."""
    tmdb = str(info.get('id') or '')
    title = info.get('name') or info.get('title') or ''
    if not tmdb or not title:
        return None
    poster, fanart = conf.poster(info.get('poster_path')), conf.fanart(info.get('backdrop_path'))
    path = vstream.url(site='globalSearch', function='showSearch', siteUrl='http://tmdb/%s' % tmdb,
                       sMovieTitle=title, sThumb=poster, sTmdbId=tmdb, searchtext=title, sCat='2')
    return _item(path, title, poster, fanart, info, _year(info.get('first_air_date')))


_KEEP = ('id', 'title', 'name', 'poster_path', 'backdrop_path', 'overview', 'vote_average',
         'release_date', 'first_air_date', 'genres', 'original_language', 'origin_country')


def details(conf, kind, tmdb):
    """Fiche TMDB réduite d'un film ('movie') ou d'une série ('tv'), gardée 14 jours. None : pas arrivée.
    {} : TMDB n'a plus ce titre (404, retenu 3 jours) ; sans cela, une liste Trakt qui en contient un
    passait pour « pas arrivée à temps » à chaque lecture, et restait figée des semaines."""
    key = 'd:%s:%s:%s' % (kind, tmdb, conf.lang)
    if conf.cache is not None:
        cached = conf.cache.get(key, DETAILS_MAX_AGE)
        if cached and not cached.get('gone'):
            return cached
        if cached and conf.cache.get(key, GONE_MAX_AGE):
            return {}
    url = '%s%s/%s?language=%s&api_key=%s' % (TMDB_API, kind, tmdb, conf.lang, conf.api_key)
    answer = conf.get(url)
    if not answer and url in _GONE:
        _GONE.discard(url)
        if conf.cache is not None:
            conf.cache.put(key, {'gone': True})
        return {}
    if not answer or not isinstance(answer[0], dict) or not answer[0].get('id'):
        return None
    info = dict((k, answer[0].get(k)) for k in _KEEP if answer[0].get(k) is not None)
    info['genres'] = [{'id': g.get('id')} for g in info.get('genres') or [] if isinstance(g, dict)]
    if conf.cache is not None:
        conf.cache.put(key, info)
    return info


def details_many(conf, pairs):
    """{(type, id): fiche} pour plusieurs titres, 4 à la fois ({} : titre que TMDB n'a plus)."""
    found = {}
    todo = list(dict.fromkeys(pairs))
    lock = threading.Lock()

    deadline = time.time() + 25

    def work():
        while True:
            with lock:
                if not todo or time.time() > deadline:
                    return            # trop tard : plus de nouvelle fiche (la box a d'autres choses à faire)
                kind, tmdb = todo.pop(0)
            info = details(conf, kind, tmdb)
            if info is not None:
                with lock:
                    found[(kind, tmdb)] = info

    workers = [threading.Thread(target=work) for _ in range(min(DETAILS_THREADS, len(todo)))]
    for worker in workers:
        worker.daemon = True
        worker.start()
    for worker in workers:
        worker.join(max(0.1, deadline - time.time()))
    with lock:
        if todo or any(worker.is_alive() for worker in workers):
            conf.incomplete = True    # des fiches pas arrivées à temps : liste relue au repos
        return dict(found)
