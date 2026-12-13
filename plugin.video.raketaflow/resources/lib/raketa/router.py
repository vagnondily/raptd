# -*- coding: utf-8 -*-
"""Aiguillage des adresses plugin://plugin.video.raketaflow/?a=…"""
import os

try:
    from urllib.parse import parse_qsl
except ImportError:  # pragma: no cover
    from urlparse import parse_qsl

import xbmc
import xbmcgui
import xbmcplugin

from . import catalog, kodi, player, sources, store, vstream
from .catalog import plugin_url

ELEMENTUM = 'plugin://plugin.video.elementum/'

# Vues du skin Raketa Flow : 50 liste, 51 affiches, 52 vignettes.
VIEWS = {'movies': 51, 'tvshows': 51, 'seasons': 51, 'episodes': 52}


def _cache():
    return store.Cache(os.path.dirname(kodi.profile_path('cache', 'index')))


def _cache_seconds():
    return max(1, kodi.setting_int('cache_hours', 6)) * 3600


def fetch(path, widget):
    """Liste vStream convertie, avec cache disque. Renvoie (éléments Raketa, liens d'hébergeurs)."""
    cache = _cache()
    key = ('w:' if widget else 'b:') + path
    cached = cache.get(key, _cache_seconds())
    if cached is not None:
        return cached, []
    raw = kodi.list_directory(path)
    entries, hosters = [], []
    for item in raw:
        item['params'] = vstream.params_of(item['path'])
        if vstream.is_hoster(item['params']):
            info = sources.analyse(item['label'], item['params'])
            info.update(path=item['path'], label=item['label'])
            hosters.append(info)
        entry = catalog.convert(item, widget)
        if entry:
            entries.append(entry)
    if entries and not hosters:
        cache.put(key, entries)
    return entries, hosters


def _listitem(entry, resume=None):
    item = xbmcgui.ListItem(entry.get('label') or entry.get('title', ''))
    if entry.get('art'):
        item.setArt(entry['art'])
    kodi.set_info(item, {
        'title': entry.get('title') or entry.get('label'), 'plot': entry.get('plot'),
        'year': int(entry['year']) if str(entry.get('year') or '').isdigit() else None,
        'genre': entry.get('genre'), 'rating': entry.get('rating'),
        'mediatype': entry.get('mediatype'), 'tvshowtitle': entry.get('tvshowtitle'),
        'season': entry.get('season'), 'episode': entry.get('episode'), 'tmdb': None,
        'duration': entry.get('duration') or None,
    })
    context = []
    if entry.get('kind') in ('movie', 'episode'):
        item.setProperty('IsPlayable', 'true')
        manual = entry['path'].replace('?a=play', '?a=choose', 1)
        context.append(('Choisir la source', 'RunPlugin(%s)' % manual))
    elif entry.get('playable'):
        item.setProperty('IsPlayable', 'true')
    if resume:
        position, total = resume
        item.setProperty('raketa.progress', str(int(100 * position / total)) if total else '0')
        left = int(max(0, total - position) // 60)
        item.setLabel2('Il reste %d min' % left if left else 'Presque fini')
        context.append(('Retirer de « Continuer »', 'RunPlugin(%s)' % plugin_url(a='remove', key=entry['key'])))
    if context:
        item.addContextMenuItems(context)
    return item


def _end(handle, content, widget, entries=None, succeeded=True):
    xbmcplugin.setContent(handle, content)
    xbmcplugin.endOfDirectory(handle, succeeded=succeeded, cacheToDisc=False)
    if succeeded and not widget and xbmc.getSkinDir() == 'skin.raketaflow' and content in VIEWS:
        xbmc.executebuiltin('Container.SetViewMode(%d)' % VIEWS[content])


def _add(handle, entries):
    for entry in entries:
        xbmcplugin.addDirectoryItem(handle, entry['path'], _listitem(entry), bool(entry.get('folder')))


def list_path(handle, path, widget):
    entries, hosters = fetch(path, widget)
    if hosters and not widget and kodi.setting_bool('autoplay_folders', True):
        # Dossier de liens : pas de choix à faire, on lance le meilleur.
        xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
        title = xbmc.getInfoLabel('ListItem.Label') or xbmc.getInfoLabel('Container.FolderName')
        if not player.play_folder_sources(handle, hosters, title, {'title': title, 'kind': 'video'}):
            kodi.notify('Aucun lien n’a démarré : liste complète affichée.', ms=4000)
            xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % path)
        return
    _add(handle, entries)
    _end(handle, catalog.content_type(entries), widget)


def list_row(handle, row_id, widget):
    path = catalog.ROWS.get(row_id)
    if not path or not kodi.has_addon(vstream.ADDON_ID):
        _end(handle, 'videos', widget, succeeded=bool(path))
        return
    list_path(handle, path, widget)


def list_continue(handle, widget):
    entries = []
    for entry in player.resume_store().in_progress():
        url = entry.get('play_url')
        if not url:
            continue
        label = entry.get('title', '')
        listing = {'label': label, 'title': label, 'art': entry.get('art') or {}, 'path': url,
                   'kind': entry.get('kind'), 'mediatype': 'episode' if entry.get('kind') == 'episode' else 'movie',
                   'key': entry['key'], 'year': entry.get('year')}
        xbmcplugin.addDirectoryItem(handle, url, _listitem(listing, (entry.get('position', 0), entry.get('total', 0))),
                                    False)
        entries.append(listing)
    player.publish_continue_flag(bool(entries))
    _end(handle, 'movies' if not widget else 'videos', widget)


def search(handle, query):
    if not query:
        query = xbmcgui.Dialog().input('Rechercher un film, une série…')
        if not query:
            _end(handle, 'videos', False, succeeded=False)
            return
    movies, _ = fetch(vstream.tmdb_url('showMovies', sSearch=query), True)
    shows, _ = fetch(vstream.tmdb_url('showSeries', sSearch=query), True)
    _add(handle, [e for e in movies + shows if e.get('kind') in ('movie', 'show')])
    _end(handle, 'movies', False)


def root(handle):
    menu = [
        ('Continuer à regarder', plugin_url(a='continue'), 'continue'),
        ('Rechercher', plugin_url(a='search'), 'search'),
        ('Films à l’affiche', plugin_url(a='row', id='movies_now'), 'movies'),
        ('Films populaires', plugin_url(a='row', id='movies_popular'), 'movies'),
        ('Films par genre', plugin_url(a='row', id='movies_genres'), 'movies'),
        ('Séries populaires', plugin_url(a='row', id='series_popular'), 'series'),
        ('Séries par genre', plugin_url(a='row', id='series_genres'), 'series'),
        ('Animes', plugin_url(a='row', id='anime_popular'), 'anime'),
        ('Documentaires', plugin_url(a='row', id='docs_movies'), 'docs'),
        ('Replay', plugin_url(a='row', id='replay_sites'), 'replay'),
        ('Ma liste Trakt (Elementum)', plugin_url(a='trakt'), 'mylist'),
        ('vStream complet', vstream.BASE, 'vstream'),
    ]
    for label, path, icon in menu:
        item = xbmcgui.ListItem(label)
        item.setArt({'icon': 'special://skin/media/icons/%s.png' % icon, 'thumb': kodi.ICON})
        xbmcplugin.addDirectoryItem(handle, path, item, True)
    _end(handle, 'files', False)


def trakt_menu(handle):
    entries = [
        ('Mes séries en cours', ELEMENTUM + 'shows/trakt/progress'),
        ('Ma liste : films', ELEMENTUM + 'movies/trakt/watchlist'),
        ('Ma liste : séries', ELEMENTUM + 'shows/trakt/watchlist'),
        ('Recommandés pour moi : films', ELEMENTUM + 'movies/trakt/recommendations'),
        ('Recommandés pour moi : séries', ELEMENTUM + 'shows/trakt/recommendations'),
        ('Tendances : films', ELEMENTUM + 'movies/trakt/trending'),
        ('Tendances : séries', ELEMENTUM + 'shows/trakt/trending'),
        ('Connecter mon compte Trakt', ELEMENTUM + 'trakt/authorize'),
    ]
    if not kodi.has_addon('plugin.video.elementum'):
        entries = [('Installer Elementum (assistant)', plugin_url(a='setup'))]
    for label, path in entries:
        folder = not path.endswith(('authorize', 'a=setup'))
        item = xbmcgui.ListItem(label)
        item.setArt({'icon': 'special://skin/media/icons/mylist.png'})
        xbmcplugin.addDirectoryItem(handle, path, item, folder)
    _end(handle, 'files', False)


def run(argv):
    handle = int(argv[1]) if len(argv) > 1 and argv[1].lstrip('-').isdigit() else -1
    params = dict(parse_qsl(argv[2][1:] if len(argv) > 2 else ''))
    resume_flag = len(argv) > 3 and argv[3] == 'resume:true'
    action = params.get('a', '')
    widget = params.get('w') == '1'
    kodi.log('action=%s handle=%s' % (action or 'root', handle), xbmc.LOGDEBUG)

    if action == 'play':
        player.play_work(handle, params, resume_flag)
    elif action == 'choose':
        player.play_work(handle, params, resume_flag, manual=True)
    elif action == 'row':
        list_row(handle, params.get('id', ''), widget)
    elif action == 'browse':
        if params.get('n') and handle >= 0:
            xbmcplugin.setPluginCategory(handle, params['n'])   # titre de l'en-tête du skin
        list_path(handle, params.get('u', ''), widget)
    elif action == 'continue':
        list_continue(handle, widget)
    elif action == 'search':
        search(handle, params.get('q', ''))
    elif action == 'trakt':
        trakt_menu(handle)
    elif action == 'remove':
        player.resume_store().remove(params.get('key', ''))
        player.bump_continue_row()
        xbmc.executebuiltin('Container.Refresh')
    elif action == 'clear_cache':
        count = _cache().clear()
        kodi.notify('Cache vidé (%d listes).' % count)
    elif action in ('iptv_scan', 'iptv_report', 'iptv_apply'):
        from . import iptvkodi
        getattr(iptvkodi, action)()
    elif action in ('setup', 'elementum_apply', 'vstream_views'):
        from . import setup
        getattr(setup, action)()
    elif action == 'estuary':
        if xbmcgui.Dialog().yesno(kodi.NAME, 'Revenir à l’apparence d’origine de Kodi (Estuary) ?'):
            kodi.jsonrpc('Settings.SetSettingValue', {'setting': 'lookandfeel.skin', 'value': 'skin.estuary'})
    elif action == 'cache_apply':
        from . import setup
        setup.apply_cache()
        kodi.notify('Mémoire tampon appliquée.')
    elif handle >= 0:
        root(handle)
