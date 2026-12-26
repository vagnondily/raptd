# -*- coding: utf-8 -*-
"""Catalogue : rangées de l'accueil et navigation dans vStream, avec lecture en un clic."""
import json

try:
    from urllib.parse import urlencode
except ImportError:  # pragma: no cover
    from urllib import urlencode

import re

from . import textmatch, vstream

PLUGIN = 'plugin://plugin.video.raketaflow/'

# Rangées de l'accueil et des sections : identifiant -> adresse vStream (catalogue TMDB).
# Les listes « nouveautés / populaires / top / animés » de vStream lisent la requête TMDB dans
# siteUrl : sans lui, elles interrogent une adresse vide et restent vides. On passe donc les mêmes
# valeurs que le menu de vStream (resources/lib/home.py).
_DOCS = 'with_genres=99&sort_by=popularity.desc&vote_count.gte=20'
_MOVIES = 'discover/movie'
_TV = 'discover/tv'
def _popular(min_votes=50, **filters):
    """Filtre TMDB « discover » trié par popularité (assez de votes pour éviter les fiches vides)."""
    parts = ['%s=%s' % (k, v) for k, v in sorted(filters.items())]
    return '&'.join(parts + ['sort_by=popularity.desc', 'vote_count.gte=%d' % min_votes])


def _trakt(list_path, cat):
    return vstream.url(site='cTrakt', function='getTrakt', siteUrl=list_path, sCat=cat)


ROWS = {
    'movies_now': vstream.tmdb_url('showMovies', siteUrl='movie/now_playing'),
    'movies_popular': vstream.tmdb_url('showMoviesPopular', siteUrl=_MOVIES),
    'movies_trending': vstream.tmdb_url('showMovies', siteUrl='trending/movie/day'),
    'series_trending': vstream.tmdb_url('showSeries', siteUrl='trending/tv/day'),
    'movies_top': vstream.tmdb_url('showMoviesTop', siteUrl=_MOVIES),
    'movies_news': vstream.tmdb_url('showMoviesNews', siteUrl=_MOVIES),
    'movies_boxoffice': vstream.tmdb_url('showMoviesBoxOffice', siteUrl=_MOVIES),
    'movies_genres': vstream.tmdb_url('showGenreMovie', siteUrl='genre/movie/list'),
    'series_popular': vstream.tmdb_url('showSeries', siteUrl='tv/popular'),
    'series_onair': vstream.tmdb_url('showSeries', siteUrl='tv/on_the_air'),
    'series_top': vstream.tmdb_url('showSeriesTop', siteUrl=_TV),
    'series_news': vstream.tmdb_url('showSeriesNews', siteUrl=_TV),
    'series_genres': vstream.tmdb_url('showGenreTV', siteUrl='genre/tv/list'),
    'anime_popular': vstream.tmdb_url('showAnimes', siteUrl=_TV),
    'anime_news': vstream.tmdb_url('showAnimesNews', siteUrl=_TV),
    'anime_top': vstream.tmdb_url('showAnimesTop', siteUrl=_TV),
    'docs_movies': vstream.tmdb_url('showMovies', siteUrl='discover/movie', term=_DOCS),
    'docs_series': vstream.tmdb_url('showSeries', siteUrl='discover/tv', term=_DOCS),
    'docs_sites': vstream.url(site='cHome', function='showDocs'),
    'replay_sites': vstream.url(site='cHome', function='showReplay'),
    'tv_sites': vstream.url(site='cHome', function='showDirect'),
    'vstream_home': vstream.BASE,
    # Rubrique « vStream » : ses propres menus et la liste de ses sites, par catégorie.
    'vs_menu': vstream.url(site='cHome', function='showVOD'),
    'vs_movies': vstream.url(site='cHome', function='callpluging', siteUrl='MOVIE_MOVIE'),
    'vs_series': vstream.url(site='cHome', function='callpluging', siteUrl='SERIE_SERIES'),
    'vs_anime': vstream.url(site='cHome', function='callpluging', siteUrl='ANIM_ANIMS'),
    'vs_docs': vstream.url(site='cHome', function='callpluging', siteUrl='DOC_DOCS'),
    'vs_direct': vstream.url(site='cHome', function='showDirect'),
    'vs_replay': vstream.url(site='cHome', function='callpluging', siteUrl='REPLAYTV_REPLAYTV'),
    'vs_mine': vstream.url(site='cHome', function='showMyVideos'),
    # Catégories Trakt (listes publiques, sans compte) lues par vStream : beaucoup plus fournies.
    'trakt_movies_trending': _trakt('movies/trending', '1'),
    'trakt_movies_popular': _trakt('movies/popular', '1'),
    'trakt_movies_boxoffice': _trakt('movies/boxoffice', '1'),
    'trakt_shows_trending': _trakt('shows/trending', '2'),
    'trakt_shows_popular': _trakt('shows/popular', '2'),
    'trakt_anime_trending': _trakt('shows/trending?genres=anime', '2'),
    'trakt_anime_popular': _trakt('shows/popular?genres=anime', '2'),
    'trakt_anime_movies': _trakt('movies/popular?genres=anime', '1'),
    'trakt_docs': _trakt('movies/popular?genres=documentary', '1'),
}
# Rangées par genre ou par pays (TMDB « discover » lu par vStream) : plus de choix dans chaque rubrique.
for _rid, _genre in (('action', 28), ('comedy', 35), ('horror', 27), ('scifi', 878), ('thriller', 53),
                     ('family', '16|10751'), ('romance', 10749)):
    ROWS['movies_' + _rid] = vstream.tmdb_url('showMovies', siteUrl=_MOVIES, term=_popular(with_genres=_genre))
ROWS['movies_french'] = vstream.tmdb_url('showMovies', siteUrl=_MOVIES,
                                         term=_popular(20, with_original_language='fr'))
for _rid, _genre in (('crime', 80), ('drama', 18), ('comedy', 35), ('scifi', 10765), ('action', 10759),
                     ('mystery', 9648)):
    ROWS['series_' + _rid] = vstream.tmdb_url('showSeries', siteUrl=_TV, term=_popular(30, with_genres=_genre))
ROWS['series_kdrama'] = vstream.tmdb_url('showSeries', siteUrl=_TV,
                                         term=_popular(20, with_original_language='ko', with_genres=18))
ROWS['series_french'] = vstream.tmdb_url('showSeries', siteUrl=_TV, term=_popular(10, with_original_language='fr'))
ROWS['anime_action'] = vstream.tmdb_url('showSeries', siteUrl=_TV,
                                        term=_popular(20, with_original_language='ja', with_genres='16,10759'))
# Animés par genre (séries japonaises d'animation, TMDB : virgule = « et »).
for _rid, _genre in (('comedy', '16,35'), ('fantasy', '16,10765'), ('drama', '16,18'),
                     ('mystery', '16,9648'), ('family', '16,10751')):
    ROWS['anime_' + _rid] = vstream.tmdb_url('showSeries', siteUrl=_TV,
                                             term=_popular(20, with_original_language='ja', with_genres=_genre))
# Tuiles « Par genre » des Animés : (rangée, texte de l'extension).
ANIME_GENRES = (('anime_action', 33402), ('anime_comedy', 33403), ('anime_fantasy', 33404),
                ('anime_drama', 33405), ('anime_mystery', 33406), ('anime_family', 33407),
                ('anime_films', 33408))
ROWS['anime_films'] = vstream.tmdb_url('showMovies', siteUrl=_MOVIES,
                                       term=_popular(20, with_original_language='ja', with_genres=16))
# Profil Enfants : films classés tous publics (US « G » ou « PG ») et séries du genre TMDB Enfants.
_KIDS_MOVIES = dict(certification_country='US', **{'certification.lte': 'PG'})
_NOT_FOR_KIDS_TV = '80,18,9648,10768'          # crime, drame, mystère, guerre & politique
ROWS['kids_movies'] = vstream.tmdb_url('showMovies', siteUrl=_MOVIES,
                                       term=_popular(50, with_genres=10751, **_KIDS_MOVIES))
ROWS['kids_animation'] = vstream.tmdb_url('showMovies', siteUrl=_MOVIES,
                                          term=_popular(50, with_genres=16, **_KIDS_MOVIES))
ROWS['kids_top'] = vstream.tmdb_url('showMovies', siteUrl=_MOVIES,
                                    term='&'.join(['with_genres=10751', 'certification_country=US',
                                                   'certification.lte=PG', 'sort_by=vote_average.desc',
                                                   'vote_count.gte=1500']))
ROWS['kids_series'] = vstream.tmdb_url('showSeries', siteUrl=_TV,
                                       term=_popular(10, with_genres=10762, without_genres=_NOT_FOR_KIDS_TV))
ROWS['kids_family_series'] = vstream.tmdb_url('showSeries', siteUrl=_TV,
                                              term=_popular(20, with_genres=10751, without_genres=_NOT_FOR_KIDS_TV))
ROWS['kids_anime'] = vstream.tmdb_url('showSeries', siteUrl=_TV,
                                      term=_popular(5, with_original_language='ja', with_genres='16,10762',
                                                    without_genres=_NOT_FOR_KIDS_TV))
ROWS['kids_french'] = vstream.tmdb_url('showSeries', siteUrl=_TV,
                                       term=_popular(5, with_original_language='fr', with_genres=10762))
KIDS_ROWS = ('kids_movies', 'kids_animation', 'kids_top', 'kids_series', 'kids_family_series', 'kids_anime',
             'kids_french')
_KIDS_TERMS = set(vstream.params_of(ROWS[_rid])['term'] for _rid in KIDS_ROWS)
TRAKT_PAGES = 3          # vStream donne 10 titres Trakt par page : 3 pages pour une rangée bien remplie


# Rangées de l'accueil (comme dans tools/gen_sections.py, vérifié par les tests) : préparées
# pendant l'écran d'ouverture, avant que l'accueil s'affiche.
HOME_ROWS = ('movies_trending', 'trakt_movies_trending', 'trakt_shows_trending', 'movies_now',
             'trakt_anime_trending')
KIDS_HOME_ROWS = ('kids_movies', 'kids_series', 'kids_animation', 'kids_anime', 'kids_family_series',
                  'kids_top', 'kids_french')
# Ensuite, en arrière-plan, les rubriques dans l'ordre du menu : Films, Séries, Animés…
SECTION_ORDER = ('movies_', 'trakt_movies', 'series_', 'trakt_shows', 'anime_', 'trakt_anime', 'docs_',
                 'trakt_docs', 'replay_', 'tv_', 'vs_')


def made_for_kids(path):
    """Liste que sa recherche TMDB limite déjà aux enfants : films classés tous publics, rangées Enfants
    (et leurs pages suivantes). La trier encore par genre y ôterait de bons titres : « Le Roi lion » est
    aussi un drame."""
    term = vstream.params_of(path).get('term') or ''
    return term in _KIDS_TERMS or 'certification.lte=PG&' in term + '&'


def warm_order(kids=False, with_kids_rows=False):
    """Toutes les rangées, l'accueil du profil d'abord puis les rubriques dans l'ordre du menu.
    Les rangées Enfants ne sont préparées que s'il existe un profil Enfants."""
    first = list(KIDS_HOME_ROWS if kids else HOME_ROWS)
    rest = [r for r in ROWS if r not in first and (with_kids_rows or kids or not r.startswith('kids_'))]

    def rank(row_id):
        for index, prefix in enumerate(SECTION_ORDER):
            if row_id.startswith(prefix):
                return index
        return len(SECTION_ORDER)
    rest.sort(key=lambda r: (rank(r), r))
    return [r for r in first if r in ROWS] + rest


def plugin_url(**params):
    """Adresse de l'add-on avec des paramètres dans un ordre stable (utile pour la reprise)."""
    order = ['a', 'k', 'id', 't', 'y', 's', 'e', 'an', 'u', 'w']
    pairs = [(key, params[key]) for key in order if params.get(key) not in (None, '')]
    pairs += sorted((k, v) for k, v in params.items() if k not in order and v not in (None, ''))
    return PLUGIN + '?' + urlencode([(k, str(v)) for k, v in pairs])


def _first(*values):
    for value in values:
        if value:
            return value
    return ''


ELEMENTUM_PREFIX = 'plugin://plugin.video.elementum/'
_EL_MOVIE = re.compile(r'^/movie/(\d+)/(?:force)?(?:play|links)\b')
_EL_EPISODE = re.compile(r'^/show/(\d+)/season/(\d+)/episode/(\d+)/(?:force)?(?:play|links)\b')
_EL_SHOW = re.compile(r'^/show/(\d+)/seasons/?$')
_EL_NEXT = re.compile(r'[?&]page=\d+$')


def _from_elementum(item, out, an):
    """Titre d'une liste d'Elementum (Trakt) : lu par Raketa Flow comme les autres (vStream puis,
    s'il ne trouve rien, Elementum avec tes règles), jamais par la liste de sources d'Elementum."""
    path = item.get('path') or ''
    route = path[len(ELEMENTUM_PREFIX) - 1:].split('?')[0]
    title = textmatch.strip_tags(item.get('title') or out['label'])
    match = _EL_MOVIE.match(route)
    if match:
        year = item.get('year') or textmatch.find_year(out['label']) or ''
        out.update(kind='movie', mediatype='movie', title=title, year=year, tmdb=match.group(1),
                   path=plugin_url(a='play', k='movie', id=match.group(1), t=title, y=year, an=an))
        return out
    match = _EL_EPISODE.match(route)
    if match:
        show = textmatch.strip_tags(item.get('showtitle') or '') or title
        show_id, season, episode = match.groups()
        out.update(kind='episode', mediatype='episode', tvshowtitle=show, title=title,
                   season=int(season), episode=int(episode), tmdb=show_id,   # menu : liste, file
                   path=plugin_url(a='play', k='episode', id=show_id, t=show, s=season, e=episode, an=an))
        return out
    match = _EL_SHOW.match(route)
    if match:
        tmdb = match.group(1)
        fanart = out['art'].get('fanart', '')
        seasons = vstream.tmdb_url('showSeriesSaison', siteUrl='tv/%s' % tmdb, sMovieTitle=title,
                                   sTmdbId=tmdb, sId=tmdb, sFanart=fanart)
        out.update(kind='show', mediatype='tvshow', title=title, folder=True, tmdb=tmdb,
                   path=plugin_url(a='browse', u=seasons, n=title, an=an))
        return out
    if item.get('folder') and _EL_NEXT.search(path):
        out.update(kind='next', title=out['label'], folder=True, path=path)
        return out
    if item.get('folder'):
        out.update(kind='folder', title=out['label'], folder=True,
                   path=plugin_url(a='browse', u=path, n=out['label'], an=an))
        return out
    return None                                    # actions d'Elementum (réglages, recherche…)


_NO_IMAGE = ('', 'false', 'none', 'null', '0', 'true')


def clean_art(art):
    """Images d'un élément sans valeurs vides ou absurdes. Certains sites de vStream mettent
    False à la place d'une image : Kodi l'écrit « False » et cherche un fichier de ce nom
    (« Direct texture file loading failed for False » dans le journal, place vide à l'écran)."""
    out = {}
    for key, value in (art or {}).items():
        if isinstance(value, str) and value.strip().lower() not in _NO_IMAGE:
            out[key] = value
    return out


def convert(item, widget=False, anime=False):
    """Transforme un élément vStream en élément Raketa (dict sérialisable) ou None.

    anime : la liste vient des rubriques Animes (saut d'intro AniSkip à la lecture). Une série
    d'animation japonaise l'est aussi ailleurs (plateforme, recherche, suggestions…) : direct.is_anime."""
    an = '1' if anime or item.get('anime') else ''
    params = item.get('params') or vstream.params_of(item.get('path'))
    site, function = params.get('site', ''), params.get('function', '')
    label = textmatch.strip_tags(item.get('label', ''))
    art = clean_art(item.get('art'))
    poster = art.get('poster') or art.get('thumb') or clean_art({'p': params.get('sThumb')}).get('p', '')
    fanart = art.get('fanart') or clean_art({'f': params.get('sFanart')}).get('f', '')
    if poster:
        art.setdefault('poster', poster)
        art.setdefault('thumb', poster)
    if fanart:
        art.setdefault('fanart', fanart)
        art.setdefault('landscape', fanart)
    out = {'label': label, 'art': art, 'plot': item.get('plot', ''), 'year': item.get('year') or 0,
           'genre': item.get('genre') or [], 'rating': item.get('rating') or 0,
           'duration': int(item.get('runtime') or 0)}
    tmdb = params.get('sTmdbId', '')

    if (item.get('path') or '').startswith(ELEMENTUM_PREFIX):
        return _from_elementum(item, out, an)
    if site == 'globalSearch':
        site_url = params.get('siteUrl', '')
        if params.get('sSeason') and params.get('sEpisode') and function == 'showSearch':
            show = _first(params.get('sMovieTitle'), params.get('searchtext'))
            out.update(kind='episode', mediatype='episode', tvshowtitle=show, tmdb=tmdb,
                       season=int(params['sSeason']), episode=int(params['sEpisode']),
                       path=plugin_url(a='play', k='episode', id=tmdb, t=show,
                                       s=params['sSeason'], e=params['sEpisode'], an=an))
            out['title'] = _first(item.get('title'), label)
            if item.get('aired'):
                out['aired'] = item['aired']
            return out
        if function == 'searchMovie' and site_url.startswith('tv/'):
            title = _first(params.get('sMovieTitle'), params.get('searchtext'), label)
            seasons = vstream.tmdb_url('showSeriesSaison', siteUrl=site_url, sMovieTitle=title,
                                       sTmdbId=tmdb, sId=params.get('sId', tmdb), sFanart=fanart)
            out.update(kind='show', mediatype='tvshow', title=title, folder=True, tmdb=tmdb,
                       path=plugin_url(a='browse', u=seasons, n=title, an=an))
            return out
        if function == 'showSearch' and params.get('sCat') == '2' and tmdb:
            # Série d'une liste Trakt : ses saisons TMDB, comme les séries des rangées TMDB.
            title = _first(params.get('sMovieTitle'), params.get('searchtext'), label)
            seasons = vstream.tmdb_url('showSeriesSaison', siteUrl='tv/%s' % tmdb, sMovieTitle=title,
                                       sTmdbId=tmdb, sId=tmdb, sFanart=fanart)
            out.update(kind='show', mediatype='tvshow', title=title, folder=True, tmdb=tmdb,
                       path=plugin_url(a='browse', u=seasons, n=title, an=an))
            return out
        if function == 'showSearch' and (params.get('sCat') in ('1', '') or site_url.startswith('http://tmdb')):
            title = _first(params.get('sMovieTitle'), params.get('searchtext'), label)
            year = item.get('year') or textmatch.find_year(label) or ''
            out.update(kind='movie', mediatype='movie', title=title, year=year, tmdb=tmdb,
                       path=plugin_url(a='play', k='movie', id=tmdb, t=title, y=year, an=an))
            return out
        return None   # raccourcis « rechercher la saison complète »…
    if vstream.is_hoster(params):
        out.update(kind='source', title=label, path=item['path'], playable=True)
        return out
    if item.get('folder') and vstream.is_next_page(item.get('label', ''), item.get('art')):
        out.update(kind='next', title=label, folder=True, path=item['path'])
        return out
    if item.get('folder'):
        if not label or label.startswith('['):
            label = label.strip('[]') or label
        name = label
        if site == 'themoviedb_org' and function == 'showSeriesEpisode':
            season = params.get('sSeason', '')
            out.update(kind='season', mediatype='season', title=label,
                       season=int(season) if str(season).isdigit() else None)
            show = textmatch.strip_tags(params.get('sMovieTitle', ''))
            if show and show not in label:
                name = '%s · %s' % (show, label)      # en-tête : « Série · Saison 1 »
        else:
            out.update(kind='folder', title=label)
        out.update(folder=True, path=plugin_url(a='browse', u=item['path'], n=name, an=an))
        return out
    return None


def _name_season(entry, name):
    """Nom d'une saison, dans la langue de Kodi : sur sa carte et en tête de son dossier (n)."""
    old = entry.get('label') or entry.get('title') or ''
    count = re.search(r'\((\d+)\)\s*$', old)
    new = name + (' (%s)' % count.group(1) if count else '')
    entry['label'] = entry['title'] = new
    params = vstream.params_of(entry.get('path'))
    if old and params.get('a') == 'browse' and (params.get('n') or '').endswith(old):
        entry['path'] = plugin_url(**dict(params, n=params['n'][:-len(old)] + new))


def order_seasons(entries, specials_label='', season_label=''):
    """Saisons d'une série : la saison 1 d'abord, les épisodes spéciaux (saison 0) à la fin.

    TMDB range la « saison 0 » (bonus, épisodes spéciaux) en tête : on tombait dessus en ouvrant
    une série, et ses épisodes n'ont presque jamais de source.
    specials_label, season_label (« Saison %d ») : les noms à écrire. C'est fait ici, à l'affichage : les
    listes gardées sur la box ont le nom français, quelle que soit la langue de Kodi."""
    for entry in entries:
        if entry.get('kind') == 'season' and entry.get('season') is not None:
            name = season_label.replace('%d', str(entry['season'])) if entry['season'] else specials_label
            if name:
                _name_season(entry, name)
    specials = [e for e in entries if e.get('kind') == 'season' and e.get('season') == 0]
    if not specials:
        return entries
    return [e for e in entries if e not in specials] + specials


def content_type(entries):
    """Type de contenu Kodi déduit de la majorité des éléments."""
    counts = {}
    for entry in entries:
        counts[entry.get('kind')] = counts.get(entry.get('kind'), 0) + 1
    if not counts:
        return 'videos'
    kind = max(counts, key=counts.get)
    return {'movie': 'movies', 'show': 'tvshows', 'season': 'seasons', 'episode': 'episodes',
            'continue': 'movies'}.get(kind, 'videos')


def serialise(entries):
    return json.dumps(entries)
