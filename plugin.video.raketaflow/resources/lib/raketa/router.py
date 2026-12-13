# -*- coding: utf-8 -*-
"""Aiguillage des adresses plugin://plugin.video.raketaflow/?a=…"""
try:
    from urllib.parse import parse_qsl
except ImportError:  # pragma: no cover
    from urlparse import parse_qsl

import xbmc
import xbmcgui
import xbmcplugin

from . import catalog, kodi, listing, player, vstream
from .catalog import plugin_url
from .kodi import T

ELEMENTUM = 'plugin://plugin.video.elementum/'

# Vues du skin Raketa Flow : 50 liste, 51 affiches, 52 vignettes.
VIEWS = {'movies': 51, 'tvshows': 51, 'seasons': 51, 'episodes': 52}
FIRST_PAGES = 2           # pages vStream chargées d'un coup en navigation
MORE_PAGES = 2            # pages ajoutées à chaque fin de liste atteinte
NEAR_END = 12             # éléments « presque à la fin » qui déclenchent la suite
ANIME_ROWS = ('anime_popular', 'anime_news', 'anime_top')
SPEEDS = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5)


def _listitem(entry, resume=None, near_end=False, index=None):
    item = xbmcgui.ListItem(entry.get('label') or entry.get('title', ''))
    if entry.get('art'):
        item.setArt(entry['art'])
    kodi.set_info(item, {
        'title': entry.get('title') or entry.get('label'), 'plot': entry.get('plot'),
        'year': int(entry['year']) if str(entry.get('year') or '').isdigit() else None,
        'genre': entry.get('genre'), 'rating': entry.get('rating'),
        'mediatype': entry.get('mediatype'), 'tvshowtitle': entry.get('tvshowtitle'),
        'season': entry.get('season'), 'episode': entry.get('episode'), 'tmdb': entry.get('tmdb'),
        'duration': entry.get('duration') or None,
    })
    context = []
    if entry.get('kind') in ('movie', 'episode'):
        item.setProperty('IsPlayable', 'true')
        manual = entry['path'].replace('?a=play', '?a=choose', 1)
        context.append((T(32316), 'RunPlugin(%s)' % manual))
    elif entry.get('playable'):
        item.setProperty('IsPlayable', 'true')
    if near_end:
        item.setProperty('raketa.near_end', 'true')
    if index is not None:
        item.setProperty('raketa.index', str(index))       # le skin y revient après « voir plus »
    if resume:
        position, total = resume
        item.setProperty('raketa.progress', str(int(100 * position / total)) if total else '0')
        left = int(max(0, total - position) // 60)
        item.setLabel2(T(32340) % left if left else T(32341))
        context.append((T(32342), 'RunPlugin(%s)' % plugin_url(a='remove', key=entry['key'])))
    if context:
        item.addContextMenuItems(context)
    return item


def _end(handle, content, widget, succeeded=True):
    xbmcplugin.setContent(handle, content)
    xbmcplugin.endOfDirectory(handle, succeeded=succeeded, cacheToDisc=False)
    if succeeded and not widget and xbmc.getSkinDir() == 'skin.raketaflow' and content in VIEWS:
        xbmc.executebuiltin('Container.SetViewMode(%d)' % VIEWS[content])


def _add(handle, entries, more=False):
    last = len(entries) - NEAR_END if more else len(entries) + 1
    for index, entry in enumerate(entries):
        xbmcplugin.addDirectoryItem(handle, entry['path'], _listitem(entry, near_end=index >= last, index=index),
                                    bool(entry.get('folder')))


def list_path(handle, path, widget, params=None):
    """Un dossier vStream dans le design Raketa ; les pages s'enchaînent en défilement continu."""
    params = params or {}
    anime = params.get('an') == '1'
    pages = int(params.get('pages') or (1 if widget else FIRST_PAGES))
    still_wanted = params.get('_wanted') or (lambda: True)
    entries, hosters, next_page = listing.fetch_pages(path, pages, widget, anime, still_wanted=still_wanted)
    if str(params.get('max') or '').isdigit():
        entries, next_page = entries[:int(params['max'])], ''        # Top 10
    if hosters and not widget and kodi.setting_bool('autoplay_folders', True):
        # Dossier de liens : pas de choix à faire, on lance le meilleur.
        xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
        title = xbmc.getInfoLabel('ListItem.Label') or xbmc.getInfoLabel('Container.FolderName')
        if not player.play_folder_sources(handle, hosters, title, {'title': title, 'kind': 'video'}):
            kodi.notify(T(32343), ms=4000)
            xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % path)
        return
    more = (bool(next_page) and not widget and pages < listing.MAX_PAGES
            and kodi.setting_bool('endless_scroll', True))
    if more:
        # Le skin recharge cette adresse (pages + 2) quand on approche de la fin, et garde la position.
        xbmcplugin.setProperty(handle, 'raketa.more', plugin_url(
            a='browse', u=path, n=params.get('n', ''), an=params.get('an', ''), pages=pages + MORE_PAGES))
        xbmcplugin.setProperty(handle, 'raketa.count', str(len(entries)))
    _add(handle, entries, more)
    if next_page and not more and not widget:
        item = xbmcgui.ListItem(T(32344))
        item.setArt({'icon': 'special://skin/media/icons/next.png'})
        xbmcplugin.addDirectoryItem(handle, plugin_url(a='browse', u=next_page, n=params.get('n', '')), item, True)
    _end(handle, catalog.content_type(entries), widget)


def row_still_wanted(row_id):
    """Une rangée de l'accueil reste utile tant que la rubrique affichée la contient.

    Sur une petite box, changer de rubrique pendant le chargement empilait les appels à vStream
    (et la mémoire) : une rangée qui n'est plus à l'écran abandonne son tour d'attente.
    """
    mark = 'id=%s&' % row_id

    def wanted():
        paths = [kodi.HOME.getProperty('raketa.r%d.path' % n) for n in range(1, 9)]
        if not any(paths):
            return True                    # autre skin ou accueil pas encore prêt
        return any(mark in (p + '&') for p in paths)
    return wanted


def list_row(handle, row_id, widget, limit=''):
    path = catalog.ROWS.get(row_id)
    if not path or not kodi.has_addon(vstream.ADDON_ID):
        _end(handle, 'videos', widget, succeeded=bool(path))
        return
    params = {'an': '1' if row_id in ANIME_ROWS else '', 'max': limit}
    if widget:
        params['_wanted'] = row_still_wanted(row_id)
    list_path(handle, path, widget, params)


def list_continue(handle, widget):
    entries = []
    for entry in player.resume_store().in_progress():
        url = entry.get('play_url')
        if not url:
            continue
        label = entry.get('title', '')
        listing_entry = {'label': label, 'title': label, 'art': entry.get('art') or {}, 'path': url,
                         'kind': entry.get('kind'), 'key': entry['key'], 'year': entry.get('year'),
                         'mediatype': 'episode' if entry.get('kind') == 'episode' else 'movie'}
        xbmcplugin.addDirectoryItem(handle, url, _listitem(listing_entry, (entry.get('position', 0),
                                                                           entry.get('total', 0))), False)
        entries.append(listing_entry)
    player.publish_continue_flag(bool(entries))
    _end(handle, 'movies' if not widget else 'videos', widget)


def list_because(handle, params, widget):
    from . import recommend
    entries = recommend.similar({'kind': params.get('k'), 'tmdb': params.get('id')}, limit=20)
    _add(handle, entries)
    _end(handle, 'movies' if not widget else 'videos', widget)


def search(handle, query):
    from . import suggest
    if not query:
        kodi.HOME.setProperty('raketa.search', '1')     # le clavier affiche les propositions
        try:
            query = xbmcgui.Dialog().input(T(32345))
        finally:
            kodi.HOME.clearProperty('raketa.search')
        if not query:
            _end(handle, 'videos', False, succeeded=False)
            return
    suggest.save_search(query)
    movies, _, _ = listing.fetch(vstream.tmdb_url('showMovies', sSearch=query), True)
    shows, _, _ = listing.fetch(vstream.tmdb_url('showSeries', sSearch=query), True)
    _add(handle, [e for e in movies + shows if e.get('kind') in ('movie', 'show')])
    _end(handle, 'movies', False)


def list_suggestions(handle, query):
    """Rangée de propositions du clavier : affiches TMDb, ou dernières recherches."""
    from . import suggest
    for entry in suggest.items(query):
        item = xbmcgui.ListItem(entry['title'], entry.get('year', ''))
        if entry.get('history'):
            item.setArt({'icon': 'special://skin/media/icons/search.png',
                         'thumb': 'special://skin/media/icons/search.png'})
            item.setProperty('history', 'true')
        else:
            item.setArt({'poster': entry.get('poster', ''), 'thumb': entry.get('poster', '')})
        pick = plugin_url(a='suggest_pick', q=entry['title'])
        item.setProperty('pick', pick)
        xbmcplugin.addDirectoryItem(handle, pick, item, False)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def pick_suggestion(text):
    """Le titre choisi remplit le clavier et valide la recherche."""
    kodi.jsonrpc('Input.SendText', {'text': text, 'done': True})


def root(handle):
    menu = [
        (T(32346), plugin_url(a='continue'), 'continue'),
        (T(32347), plugin_url(a='search'), 'search'),
        (T(32348), plugin_url(a='row', id='movies_now'), 'movies'),
        (T(32349), plugin_url(a='row', id='movies_popular'), 'movies'),
        (T(32350), plugin_url(a='row', id='series_popular'), 'series'),
        (T(32351), plugin_url(a='row', id='anime_popular'), 'anime'),
        (T(32352), plugin_url(a='row', id='docs_movies'), 'docs'),
        (T(32353), plugin_url(a='row', id='replay_sites'), 'replay'),
        (T(32354), plugin_url(a='trakt'), 'mylist'),
        (T(32355), plugin_url(a='addons'), 'grid'),
        (T(32356), vstream.BASE, 'vstream'),
    ]
    for label, path, icon in menu:
        item = xbmcgui.ListItem(label)
        item.setArt({'icon': 'special://skin/media/icons/%s.png' % icon, 'thumb': kodi.ICON})
        xbmcplugin.addDirectoryItem(handle, path, item, True)
    _end(handle, 'files', False)


def play_torrent(handle, params):
    """Lecteur « Elementum (Raketa) » de TMDb Helper : Elementum réveillé d'abord s'il dort."""
    from . import perf
    url = player.elementum_url({'kind': 'episode' if params.get('k') == 'episode' else 'movie',
                                'tmdb': params.get('id'), 'season': params.get('s'),
                                'episode': params.get('e')})
    if url and perf.elementum_wake():
        xbmcplugin.setResolvedUrl(handle, True, xbmcgui.ListItem(path=url.replace('doresume=false',
                                                                                 'doresume=true')))
        return
    kodi.notify(T(32948), ms=5000)
    if handle >= 0:
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())


def trakt_menu(handle):
    from . import perf
    perf.elementum_wake()
    entries = [
        (T(32357), ELEMENTUM + 'shows/trakt/progress'),
        (T(32358), ELEMENTUM + 'movies/trakt/watchlist'),
        (T(32359), ELEMENTUM + 'shows/trakt/watchlist'),
        (T(32360), ELEMENTUM + 'movies/trakt/recommendations'),
        (T(32361), ELEMENTUM + 'shows/trakt/recommendations'),
        (T(32362), ELEMENTUM + 'movies/trakt/trending'),
        (T(32363), ELEMENTUM + 'shows/trakt/trending'),
        (T(32364), ELEMENTUM + 'trakt/authorize'),
    ]
    if not kodi.has_addon('plugin.video.elementum'):
        entries = [(T(32365), plugin_url(a='setup'))]
    for label, path in entries:
        folder = not path.endswith(('authorize', 'a=setup'))
        item = xbmcgui.ListItem(label)
        item.setArt({'icon': 'special://skin/media/icons/mylist.png'})
        xbmcplugin.addDirectoryItem(handle, path, item, folder)
    _end(handle, 'files', False)


# --- Pendant la lecture (boutons du lecteur) ----------------------------------------------

def set_speed():
    choice = xbmcgui.Dialog().select(T(32366), ['%sx' % ('%g' % s).replace('.', ',') for s in SPEEDS],
                                     preselect=SPEEDS.index(1.0))
    if choice >= 0:
        from . import tracks
        kodi.jsonrpc('Player.SetTempo', {'playerid': tracks.player_id(), 'tempo': SPEEDS[choice]})


def skip_forward(seconds=85):
    """Bouton « Passer l'intro (+85 s) » : saute, et retient l'intro pour les épisodes suivants."""
    xbmc_player = xbmc.Player()
    try:
        position = xbmc_player.getTime()
    except RuntimeError:
        return
    xbmc_player.seekTime(position + seconds)
    info = player._playing_info()
    if info.get('show_key') and position < 15 * 60:
        player.intro_memory().remember(info['show_key'], position, position + seconds)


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
        list_row(handle, params.get('id', ''), widget, params.get('max', ''))
    elif action == 'browse':
        if params.get('n') and handle >= 0:
            xbmcplugin.setPluginCategory(handle, params['n'])   # titre de l'en-tête du skin
        list_path(handle, params.get('u', ''), widget, params)
    elif action == 'continue':
        list_continue(handle, widget)
    elif action == 'because':
        list_because(handle, params, widget)
    elif action == 'suggest':
        list_suggestions(handle, params.get('q', ''))
    elif action == 'suggest_pick':
        pick_suggestion(params.get('q', ''))
    elif action == 'search':
        search(handle, params.get('q', ''))
    elif action == 'trakt':
        trakt_menu(handle)
    elif action == 'addons':
        from . import extensions
        extensions.list_addons(handle)
    elif action == 'next':
        player.play_next(auto=params.get('auto') == '1')
    elif action == 'episodes':
        player.show_episodes()
    elif action == 'source':
        player.change_source()
    elif action == 'speed':
        set_speed()
    elif action == 'tracks':
        from . import tracks
        tracks.open_panel(params.get('f') or 'audio')
    elif action == 'skipintro':
        skip_forward(int(params.get('s') or 85))
    elif action == 'remove':
        player.resume_store().remove(params.get('key', ''))
        player.bump_continue_row()
        xbmc.executebuiltin('Container.Refresh')
    elif action == 'clear_cache':
        count = listing.cache().clear() + player.source_cache().clear()
        kodi.notify(T(32367) % count)
    elif action in ('iptv_scan', 'iptv_report', 'iptv_apply', 'iptv_pick'):
        from . import iptvkodi
        getattr(iptvkodi, action)()
    elif action in ('custom_rows', 'custom_add_path'):
        from . import extensions
        if action == 'custom_rows':
            extensions.manage_rows()
        else:
            extensions.add_path(params.get('path', ''), params.get('label', ''))
    elif action == 'partner_install':
        from . import partners
        ok = partners.install_addon(params.get('id', ''))
        kodi.notify(T(32516 if ok else 32517) % params.get('id', ''))
    elif action == 'setup':
        from . import setup
        setup.setup(first=params.get('first') == '1')
    elif action == 'repair':
        from . import setup
        setup.repair()
    elif action == 'debrid':
        from . import debrid
        debrid.manage()
        debrid.publish_status()
    elif action == 'elementum_wake':
        from . import perf
        if perf.elementum_wake():
            perf.reload_elementum_rows()
    elif action == 'trakt_auth':
        from . import perf
        if perf.elementum_wake():
            xbmc.executebuiltin('RunPlugin(%strakt/authorize)' % ELEMENTUM)
    elif action == 'torrent':
        play_torrent(handle, params)
    elif action == 'clean':
        from . import perf
        perf.clean_now()
    elif action == 'update':
        from . import updater
        updater.install()
    elif action == 'devlog':
        from . import perf
        perf.show_log()
    elif action == 'warm':
        from . import perf
        perf.warm_now()
    elif action in ('elementum_apply', 'vstream_views', 'language'):
        from . import setup
        getattr(setup, 'choose_language' if action == 'language' else action)()
    elif action == 'burst_all':
        from . import partners
        kodi.notify(T(32519) % partners.burst_enable_all(kodi.setting_int('burst_sources', 0)))
    elif action == 'estuary':
        if xbmcgui.Dialog().yesno(kodi.NAME, T(32368)):
            kodi.jsonrpc('Settings.SetSettingValue', {'setting': 'lookandfeel.skin', 'value': 'skin.estuary'})
    elif action == 'cache_apply':
        from . import setup
        setup.apply_cache()
        kodi.notify(T(32369))
    elif handle >= 0:
        root(handle)
