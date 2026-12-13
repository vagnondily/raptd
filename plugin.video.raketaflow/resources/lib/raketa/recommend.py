# -*- coding: utf-8 -*-
"""Recommandations (catalogue TMDB de vStream) : fin de film et rangée « Parce que tu as regardé… »."""
from . import catalog, kodi, listing, player, textmatch, vstream
from .kodi import T


def similar_path(kind, tmdb):
    if kind in ('episode', 'show', 'tvshow'):
        return vstream.tmdb_url('showSeries', siteUrl='tv/%s/recommendations' % tmdb)
    return vstream.tmdb_url('showMovies', siteUrl='movie/%s/recommendations' % tmdb)


def similar(info, limit=10):
    """Titres proches d'une œuvre regardée (films si c'était un film, séries sinon)."""
    tmdb = info.get('tmdb')
    if not tmdb:
        return []
    entries, _, _ = listing.fetch(similar_path(info.get('kind'), tmdb), True, bool(info.get('anime')))
    watched = textmatch.fold(info.get('show') or info.get('title') or '')
    keep = [e for e in entries if e.get('kind') in ('movie', 'show') and str(e.get('tmdb')) != str(tmdb)
            and (not watched or textmatch.fold(e.get('title') or '') != watched)]
    from . import profiles
    if profiles.is_kids():
        keep = profiles.kid_filter(keep)          # profil Enfants : suggestions pour enfants seulement
    return keep[:limit]


def because_source():
    """Dernier titre regardé (fini ou en cours) qui a un identifiant TMDB."""
    entries = [e for e in player.resume_store()._all().values() if e.get('tmdb')]
    entries.sort(key=lambda e: e.get('updated', 0), reverse=True)
    return entries[0] if entries else None


def publish_because():
    """Titre et adresse de la rangée « Parce que tu as regardé X » (lus par le skin)."""
    source = because_source()
    if not source:
        kodi.HOME.clearProperty('raketa.because.label')
        kodi.HOME.clearProperty('raketa.because.path')
        return
    title = source.get('show') or source.get('title', '')
    kind = 'show' if source.get('kind') == 'episode' else 'movie'
    kodi.HOME.setProperty('raketa.because.label', T(32338) % title)
    kodi.HOME.setProperty('raketa.because.path', catalog.plugin_url(a='because', k=kind, id=source['tmdb'], w=1))
