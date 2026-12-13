# -*- coding: utf-8 -*-
"""Catalogue : rangées de l'accueil et navigation dans vStream, avec lecture en un clic."""
import json

try:
    from urllib.parse import urlencode
except ImportError:  # pragma: no cover
    from urllib import urlencode

from . import textmatch, vstream

PLUGIN = 'plugin://plugin.video.raketaflow/'

# Rangées de l'accueil et des sections : identifiant -> adresse vStream (catalogue TMDB).
_DOCS = 'with_genres=99&sort_by=popularity.desc&vote_count.gte=20'
ROWS = {
    'movies_now': vstream.tmdb_url('showMovies', siteUrl='movie/now_playing'),
    'movies_popular': vstream.tmdb_url('showMoviesPopular'),
    'movies_trending': vstream.tmdb_url('showMovies', siteUrl='trending/movie/day'),
    'series_trending': vstream.tmdb_url('showSeries', siteUrl='trending/tv/day'),
    'movies_top': vstream.tmdb_url('showMoviesTop'),
    'movies_news': vstream.tmdb_url('showMoviesNews'),
    'movies_boxoffice': vstream.tmdb_url('showMoviesBoxOffice'),
    'movies_genres': vstream.tmdb_url('showGenreMovie'),
    'series_popular': vstream.tmdb_url('showSeries', siteUrl='tv/popular'),
    'series_onair': vstream.tmdb_url('showSeries', siteUrl='tv/on_the_air'),
    'series_top': vstream.tmdb_url('showSeriesTop'),
    'series_news': vstream.tmdb_url('showSeriesNews'),
    'series_genres': vstream.tmdb_url('showGenreTV'),
    'anime_popular': vstream.tmdb_url('showAnimes'),
    'anime_news': vstream.tmdb_url('showAnimesNews'),
    'anime_top': vstream.tmdb_url('showAnimesTop'),
    'docs_movies': vstream.tmdb_url('showMovies', siteUrl='discover/movie', term=_DOCS),
    'docs_series': vstream.tmdb_url('showSeries', siteUrl='discover/tv', term=_DOCS),
    'docs_sites': vstream.url(site='cHome', function='showDocs'),
    'replay_sites': vstream.url(site='cHome', function='showReplay'),
    'tv_sites': vstream.url(site='cHome', function='showDirect'),
    'vstream_home': vstream.BASE,
}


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


def convert(item, widget=False, anime=False):
    """Transforme un élément vStream en élément Raketa (dict sérialisable) ou None.

    anime : la liste vient des rubriques Animes (saut d'intro AniSkip à la lecture)."""
    an = '1' if anime else ''
    params = item.get('params') or vstream.params_of(item.get('path'))
    site, function = params.get('site', ''), params.get('function', '')
    label = textmatch.strip_tags(item.get('label', ''))
    art = dict(item.get('art') or {})
    poster = art.get('poster') or art.get('thumb') or params.get('sThumb', '')
    fanart = art.get('fanart') or params.get('sFanart', '')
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

    if site == 'globalSearch':
        site_url = params.get('siteUrl', '')
        if params.get('sSeason') and params.get('sEpisode') and function == 'showSearch':
            show = _first(params.get('sMovieTitle'), params.get('searchtext'))
            out.update(kind='episode', mediatype='episode', tvshowtitle=show,
                       season=int(params['sSeason']), episode=int(params['sEpisode']),
                       path=plugin_url(a='play', k='episode', id=tmdb, t=show,
                                       s=params['sSeason'], e=params['sEpisode'], an=an))
            out['title'] = _first(item.get('title'), label)
            return out
        if function == 'searchMovie' and site_url.startswith('tv/'):
            title = _first(params.get('sMovieTitle'), params.get('searchtext'), label)
            seasons = vstream.tmdb_url('showSeriesSaison', siteUrl=site_url, sMovieTitle=title,
                                       sTmdbId=tmdb, sId=params.get('sId', tmdb), sFanart=fanart)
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
