# -*- coding: utf-8 -*-
"""Listes vStream converties pour Raketa Flow, avec cache disque et pages enchaînées."""
import os

from . import catalog, kodi, sources, store, vstream

MAX_PAGES = 20          # pages vStream enchaînées au plus dans une même liste


def cache():
    return store.Cache(os.path.dirname(kodi.profile_path('cache', 'index')))


def cache_seconds():
    return max(1, kodi.setting_int('cache_hours', 6)) * 3600


def fetch(path, widget, anime=False):
    """Une page vStream convertie. Renvoie (éléments Raketa, liens d'hébergeurs, page suivante)."""
    store_ = cache()
    key = ('w:' if widget else 'b:') + ('an:' if anime else '') + path
    cached = store_.get(key, cache_seconds())
    if cached is not None:
        if isinstance(cached, dict):
            return cached.get('entries', []), [], cached.get('next')
        return cached, [], None
    entries, hosters, next_page = [], [], None
    for item in kodi.list_directory(path):
        item['params'] = vstream.params_of(item['path'])
        if vstream.is_hoster(item['params']):
            info = sources.analyse(item['label'], item['params'])
            info.update(path=item['path'], label=item['label'], media_url=item['params'].get('sMediaUrl', ''))
            hosters.append(info)
        entry = catalog.convert(item, widget, anime)
        if not entry:
            continue
        if entry.get('kind') == 'next':
            next_page = entry['path']
            continue
        entries.append(entry)
    if entries and not hosters:
        store_.put(key, {'entries': entries, 'next': next_page})
    return entries, hosters, next_page


def fetch_pages(path, pages, widget=False, anime=False):
    """Pages 1 à `pages` d'une liste vStream mises bout à bout (défilement continu).

    Renvoie (éléments, liens d'hébergeurs de la 1re page, adresse de la page suivante)."""
    entries, hosters, next_page = fetch(path, widget, anime)
    entries = list(entries)        # copie : ne pas modifier la liste mise en cache
    seen = set(e.get('path') for e in entries)
    count = 1
    while next_page and count < min(MAX_PAGES, max(1, pages)):
        more, _, following = fetch(next_page, widget, anime)
        count += 1
        fresh = [e for e in more if e.get('path') not in seen]
        if not fresh:
            next_page = None
            break
        seen.update(e.get('path') for e in fresh)
        entries += fresh
        next_page = following
    return entries, hosters, next_page
