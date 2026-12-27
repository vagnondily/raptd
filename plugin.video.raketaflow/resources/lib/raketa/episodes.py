# -*- coding: utf-8 -*-
"""Saisons et épisodes d'une série (catalogue TMDB de vStream) : épisode suivant, liste du lecteur."""
import datetime
import re
import time

from . import catalog, kodi, listing, nextup, vstream
from .torrents import parse_day

_PREFIX = re.compile(r'^\s*S\s*\d+\s*E\s*\d+\s*[-:·]?\s*', re.I)


def episode_name(item):
    """« S1 E2 Le retour » -> « Le retour »."""
    return _PREFIX.sub('', item.get('title') or item.get('label') or '').strip()


def number_label(season, episode):
    """« S1 · É4 », « S1 · E4 » si Kodi est en anglais. (replace : un texte pas encore lisible ne fait
    pas perdre l'épisode suivant, comme le ferait « % ».)"""
    return kodi.T(33242).replace('%d', str(season), 1).replace('%d', str(episode), 1)


_TODAY = {'day': None, 'until': 0.0}


def current_day():
    """La date, même sur une box rallumée des mois en arrière, sans internet (newepisodes.today). Gardée une minute :
    demandée pour chaque épisode d'une rangée."""
    now = time.monotonic()
    if _TODAY['day'] is None or now > _TODAY['until']:
        from . import network, newepisodes
        try:
            # (jamais avant le jour de cette version : sans série suivie, aucune date de TMDB n'est retenue)
            _TODAY['day'] = max(newepisodes.today(), network.SINCE)
        except Exception:
            _TODAY['day'] = datetime.date.today()
        _TODAY['until'] = now + 60
    return _TODAY['day']


def coming_day(aired, today=None):
    """Jour de sortie (date) d'un épisode pas encore sorti, sinon None."""
    day = parse_day(aired)
    return day if day and day > (today or current_day()) else None


class Unreadable(LookupError):
    """Liste des épisodes illisible (réseau) : on ne sait pas s'il y a une suite."""


def season_path(tmdb, show, season):
    return vstream.tmdb_url('showSeriesEpisode', siteUrl='tv/%s/season/%d' % (tmdb, int(season)),
                            sMovieTitle=show, sTmdbId=tmdb, sSeason=int(season))


def seasons_path(tmdb, show):
    return vstream.tmdb_url('showSeriesSaison', siteUrl='tv/%s' % tmdb, sMovieTitle=show, sTmdbId=tmdb, sId=tmdb)


def season_items(tmdb, show, season, anime=False, quick=False, kept=False):
    if not tmdb or season in (None, ''):          # (la saison 0 des épisodes spéciaux existe)
        return []
    entries, _, _ = listing.fetch(season_path(tmdb, show, season), True, anime, direct_only=quick, kept=kept)
    return [e for e in entries if e.get('kind') == 'episode']


def season_numbers(tmdb, show, quick=False, kept=False):
    if not tmdb:
        return []
    entries, _, _ = listing.fetch(seasons_path(tmdb, show), True, direct_only=quick, kept=kept)
    numbers = []
    for entry in entries:
        if entry.get('kind') == 'season' and entry.get('season') is not None:
            numbers.append(int(entry['season']))
    return [n for n in numbers if n > 0]


def next_for(info, strict=False):
    """Épisode suivant (voir _next_for). Page d'une série (strict) : les listes gardées sur la box
    répondent tout de suite ; TMDB n'est attendu que si elles ne connaissent pas la suite."""
    if strict:
        found = _next_for(info, True, kept=True)       # (Unreadable : ni copie, ni réponse de TMDB)
        if found:
            return found
    return _next_for(info, strict)


def _next_for(info, strict=False, kept=False):
    """Épisode suivant d'une lecture (dict de player.work_info), prêt pour le lecteur, ou None (série
    finie, ou suite pas encore sortie). strict (page d'une série, « Tout lire ») : lève Unreadable si
    la liste est illisible, et n'attend que TMDB (vStream peut prendre 30 s)."""
    if info.get('kind') != 'episode' or not info.get('tmdb'):
        return None
    show, tmdb, anime = info.get('show') or info.get('title'), info['tmdb'], bool(info.get('anime'))
    quick = {'quick': True} if strict else {}
    if kept:
        quick['kept'] = True
    items = season_items(tmdb, show, info.get('season'), anime, **quick)
    if not items and strict:
        raise Unreadable(show)
    if not items:
        # Liste de la saison illisible (TMDB et vStream injoignables) : on ne sait pas si un autre
        # épisode suit dans cette saison. Pas de saut à la saison suivante (il sautait la fin).
        return None
    found = nextup.next_episode(items, info.get('season'), info.get('episode'))
    if not found and str(info.get('season')) in ('0', ''):
        return None      # épisode spécial : la suite n'est pas le premier épisode de la série
    if not found:
        found = nextup.next_episode(items, info.get('season'), info.get('episode'), season_numbers(tmdb, show, **quick))
    if not found:
        return None
    item = found['item']
    if item is None:   # première de la saison suivante
        items = season_items(tmdb, show, found['season'], anime, **quick)
        item = next((e for e in items if int(e.get('episode') or 0) == found['episode']), None)
        if item is None:
            # Animé numéroté en continu (saison 2 = épisodes 26 à 37) : son premier épisode.
            numbered = [e for e in items if int(e.get('episode') or 0) > 0]
            if numbered:
                item = min(numbered, key=lambda e: int(e.get('episode') or 0))
                found = dict(found, episode=int(item['episode']))
    if item is None:
        return None
    if coming_day(item.get('aired')):
        return None                # pas encore sorti : ni préparé, ni proposé
    art = item.get('art') or {}
    return {
        'season': found['season'], 'episode': found['episode'],
        'name': episode_name(item),
        'label': number_label(found['season'], found['episode']),
        'plot': item.get('plot', ''),
        'thumb': art.get('thumb') or art.get('fanart') or '',
        'fanart': art.get('fanart') or (info.get('art') or {}).get('fanart', ''),
        'url': catalog.plugin_url(a='play', k='episode', id=tmdb, t=show, s=found['season'],
                                  e=found['episode'], an='1' if anime else ''),
    }
