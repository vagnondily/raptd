# -*- coding: utf-8 -*-
"""Saisons et épisodes d'une série (catalogue TMDB de vStream) : épisode suivant, liste du lecteur."""
import re

from . import catalog, listing, nextup, vstream

_PREFIX = re.compile(r'^\s*S\s*\d+\s*E\s*\d+\s*[-:·]?\s*', re.I)


def episode_name(item):
    """« S1 E2 Le retour » -> « Le retour »."""
    return _PREFIX.sub('', item.get('title') or item.get('label') or '').strip()


def season_path(tmdb, show, season):
    return vstream.tmdb_url('showSeriesEpisode', siteUrl='tv/%s/season/%d' % (tmdb, int(season)),
                            sMovieTitle=show, sTmdbId=tmdb, sSeason=int(season))


def seasons_path(tmdb, show):
    return vstream.tmdb_url('showSeriesSaison', siteUrl='tv/%s' % tmdb, sMovieTitle=show, sTmdbId=tmdb, sId=tmdb)


def season_items(tmdb, show, season, anime=False):
    if not tmdb or season in (None, ''):          # (la saison 0 des épisodes spéciaux existe)
        return []
    entries, _, _ = listing.fetch(season_path(tmdb, show, season), True, anime)
    return [e for e in entries if e.get('kind') == 'episode']


def season_numbers(tmdb, show):
    if not tmdb:
        return []
    entries, _, _ = listing.fetch(seasons_path(tmdb, show), True)
    numbers = []
    for entry in entries:
        if entry.get('kind') == 'season' and entry.get('season') is not None:
            numbers.append(int(entry['season']))
    return [n for n in numbers if n > 0]


def next_for(info):
    """Épisode suivant d'une lecture (dict de player.work_info), prêt pour le lecteur, ou None."""
    if info.get('kind') != 'episode' or not info.get('tmdb'):
        return None
    show, tmdb, anime = info.get('show') or info.get('title'), info['tmdb'], bool(info.get('anime'))
    items = season_items(tmdb, show, info.get('season'), anime)
    if not items:
        # Liste de la saison illisible (TMDB et vStream injoignables) : on ne sait pas si un autre
        # épisode suit dans cette saison. Pas de saut à la saison suivante (il sautait la fin).
        return None
    found = nextup.next_episode(items, info.get('season'), info.get('episode'))
    if not found and str(info.get('season')) in ('0', ''):
        return None      # épisode spécial : la suite n'est pas le premier épisode de la série
    if not found:
        found = nextup.next_episode(items, info.get('season'), info.get('episode'), season_numbers(tmdb, show))
    if not found:
        return None
    item = found['item']
    if item is None:   # première de la saison suivante
        items = season_items(tmdb, show, found['season'], anime)
        item = next((e for e in items if int(e.get('episode') or 0) == found['episode']), None)
        if item is None:
            # Animé numéroté en continu (saison 2 = épisodes 26 à 37) : son premier épisode.
            numbered = [e for e in items if int(e.get('episode') or 0) > 0]
            if numbered:
                item = min(numbered, key=lambda e: int(e.get('episode') or 0))
                found = dict(found, episode=int(item['episode']))
    if item is None:
        return None
    art = item.get('art') or {}
    return {
        'season': found['season'], 'episode': found['episode'],
        'name': episode_name(item),
        'label': 'S%d · É%d' % (found['season'], found['episode']),
        'plot': item.get('plot', ''),
        'thumb': art.get('thumb') or art.get('fanart') or '',
        'fanart': art.get('fanart') or (info.get('art') or {}).get('fanart', ''),
        'url': catalog.plugin_url(a='play', k='episode', id=tmdb, t=show, s=found['season'],
                                  e=found['episode'], an='1' if anime else ''),
    }
