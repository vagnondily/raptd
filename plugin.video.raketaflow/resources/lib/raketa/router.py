# -*- coding: utf-8 -*-
"""Aiguillage des adresses plugin://plugin.video.raketaflow/?a=…"""
try:
    from urllib.parse import parse_qsl
except ImportError:  # pragma: no cover
    from urlparse import parse_qsl


import time

import xbmc
import xbmcgui
import xbmcplugin

from . import cardmenu, catalog, ctxmenu, kodi, later, listing, player, titlepage, vstream
from .catalog import plugin_url
from .kodi import T

trailer, = later.modules('trailer')

ELEMENTUM = 'plugin://plugin.video.elementum/'

# Vues du skin Raketa Flow : 50 liste, 51 affiches, 52 vignettes.
VIEWS = {'movies': 51, 'tvshows': 51, 'seasons': 51, 'episodes': 52}
FIRST_PAGES = 2           # pages vStream chargées d'un coup en navigation
MORE_PAGES = 2            # pages ajoutées à chaque fin de liste atteinte
NEAR_END = 12             # éléments « presque à la fin » qui déclenchent la suite
SKIN_ROWS = 16            # emplacements de rangées du skin (comme discover.ROWS)
PAGE_WAIT = 2.0            # s : attente au plus de la fiche TMDB avant d'ouvrir une page
ANIME_ROWS = ('anime_popular', 'anime_news', 'anime_top', 'trakt_anime_trending', 'trakt_anime_popular',
              'trakt_anime_movies', 'anime_action', 'anime_films', 'kids_anime', 'anime_comedy',
              'anime_fantasy', 'anime_drama', 'anime_mystery', 'anime_family')
SPEEDS = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5)


def card_label(entry):
    """Nom écrit sous la carte. Un épisode repris s'appelle « Série S01E02 » : l'apparence écrit déjà
    « Saison 1 · Épisode 2 » dessous, le nom de la série suffit."""
    label, show = entry.get('label') or entry.get('title', ''), entry.get('tvshowtitle') or ''
    if entry.get('kind') == 'episode' and show and entry.get('season') is not None and entry.get('episode'):
        if label.strip() == '%s S%02dE%02d' % (show, int(entry['season'] or 0), int(entry['episode'])):
            return show
    return label


def _listitem(entry, resume=None, near_end=False, index=None, list_name=None, mark=None, page=True, menu=None,
              only=None, on_page=False):
    """page : un clic sur ce film ou cette série ouvre sa page (pas dans « Continuer » ni
    « Téléchargements », où le clic reprend la lecture). menu : entrées en plus dans le menu de la carte
    (appui long) ; only : ces entrées seules."""
    item = kodi.card(card_label(entry))
    art = catalog.clean_art(entry.get('art'))      # anciens éléments en cache : « False » écarté
    if art:
        item.setArt(art)
    kodi.set_info(item, {
        'title': entry.get('title') or entry.get('label'), 'plot': entry.get('plot'),
        'year': int(entry['year']) if str(entry.get('year') or '').isdigit() else None,
        'genre': entry.get('genre'), 'rating': entry.get('rating'),
        'mediatype': entry.get('mediatype'), 'tvshowtitle': entry.get('tvshowtitle'),
        'season': entry.get('season'), 'episode': entry.get('episode'), 'tmdb': entry.get('tmdb'),
        'duration': entry.get('duration') or None,
    })
    extra = list(menu or ())
    if entry.get('kind') in ('movie', 'episode') or entry.get('playable'):
        item.setProperty('IsPlayable', 'true')
    if entry.get('kind') == 'episode':
        from . import episodes
        day = episodes.coming_day(entry.get('aired'))
        name = episodes.episode_name(entry)
        if day:                                         # pas encore sorti : dit avant de cliquer
            item.setProperty('raketa.soon', '1')        # (un clic le redit, sans fermer la page)
            name = '%s · %s' % (name, T(33483) % kodi.short_day(day)) if name else T(33483) % kodi.short_day(day)
        item.setProperty('raketa.epname', name)         # page : « 3. Le retour »
    query = titlepage.page_query(entry)
    if query:
        item.setProperty(titlepage.QUERY, query)          # boutons de la page, page d'une suggestion
        if page:
            item.setProperty(titlepage.PAGE, 'true')
        seasons = titlepage.seasons_path(entry)
        if seasons:
            item.setProperty(titlepage.SEASONS, seasons)
    if mark:
        from . import marks
        marks.apply(item, mark, T(33242))               # « Vu », avancement, « S2 · E5 », liste…
    if near_end:
        item.setProperty('raketa.near_end', 'true')
    if index is not None:
        item.setProperty('raketa.index', str(index))       # le skin y revient après « voir plus »
    if resume:
        position, total = resume
        item.setProperty('raketa.progress', str(int(100 * position / total)) if total else '0')
        left = int(max(0, total - position) // 60)
        if not position:
            item.setLabel2(T(33134))                   # épisode à peine lancé : « À commencer »
        else:
            item.setLabel2(T(32340) % left if left else T(32341))
        extra.append((cardmenu.OFF_ROW, 'RunPlugin(%s)' % plugin_url(a='remove', key=entry['key'])))
    if list_name is not None and entry.get('list_key'):
        extra.append((cardmenu.TOP, 'RunPlugin(%s)' % plugin_url(a='list_top', n=list_name, key=entry['list_key'])))
        extra.append((cardmenu.OFF_LIST,
                      'RunPlugin(%s)' % plugin_url(a='list_remove', n=list_name, key=entry['list_key'])))
    if only is None:
        seen = (mark or {}).get('state') == 'watched'
        only = cardmenu.title_entries(entry, page and _opens_page(), seen, saving=list_name is None,
                                      queue=not resume, on_page=on_page) + extra
    cardmenu.put(item, *(cardmenu.heading(entry) + (only,)))
    return item


_ROW = {'path': '', 'count': 0}       # rangée de l'accueil en cours de lecture (cet appel)


def _put(handle, url, item, folder=False):
    cardmenu.tile(item)
    xbmcplugin.addDirectoryItem(handle, url, item, folder)
    _ROW['count'] += 1


# Dossier en cours d'ouverture. Retour pendant ce temps : Kodi abandonne, puis affiche la racine de ses
# vidéos (« Fichiers, Listes de lecture »). Tant que cette marque est là, le skin en sort tout seul
# (minuterie raketa_cancelled_folder). Valeur : 1, ou la page du titre à rouvrir (films d'un acteur).
# Effacée par le skin en quittant la fenêtre, pas ici : l'extension finit souvent sa liste après l'abandon.
OPENING = 'raketa.opening'


def _opening(value):
    """Pose la marque, seulement si la fenêtre Vidéos attend bien ce dossier : sur une box lente, Retour
    peut l'avoir déjà fermée, et plus rien n'effacerait la marque."""
    if xbmc.getCondVisibility('Window.IsActive(videos)'):
        kodi.HOME.setProperty(OPENING, value)


def _end(handle, content, widget, succeeded=True):
    xbmcplugin.setContent(handle, content)
    xbmcplugin.endOfDirectory(handle, succeeded=succeeded, cacheToDisc=False)
    if widget and _ROW['path']:
        from . import homerows
        homerows.served(_ROW['path'], _ROW['count'])      # vide : les rangées d'après se chargent
    if succeeded and not widget and xbmc.getSkinDir() == 'skin.raketaflow' and content in VIEWS:
        xbmc.executebuiltin('Container.SetViewMode(%d)' % VIEWS[content])


def _opens_page():
    """Un clic sur un film ou une série ouvre sa page (réglage du skin, oui par défaut)."""
    return xbmc.getSkinDir() == 'skin.raketaflow' and not xbmc.getCondVisibility(titlepage.CLICK_PLAY)


def _add(handle, entries, more=False, page=False, on_page=False):
    """page : dossier de la fenêtre Vidéos. Le skin n'y voit pas les clics : un film ou une série
    y mène donc à « a=page », qui ouvre sa page (les rangées de l'accueil le font sans Python).
    on_page : épisodes de la page d'une série (elle est déjà ouverte)."""
    from . import marks
    last = len(entries) - NEAR_END if more else len(entries) + 1
    known = marks.current() if any(marks.key_of(e) for e in entries) else {}
    pages = page and _opens_page()
    for index, entry in enumerate(entries):
        if entry.get('aired'):
            from . import episodes
            if episodes.coming_day(entry['aired']):          # un clic dit quand il sort, sans chercher
                entry = dict(entry, path='%s&air=%s' % (entry['path'], entry['aired'][:10]))
        item = _listitem(entry, near_end=index >= last, index=index, mark=marks.lookup(known, entry), on_page=on_page)
        _add_item(handle, entry, item, pages)


def _add_item(handle, entry, item, pages=False):
    """Ajoute un élément ; pages : un film ou une série y mène à sa page (« a=page »)."""
    target = titlepage.page_path(entry) if pages else ''
    if target:
        item.setProperty('IsPlayable', 'false')         # Kodi lance l'adresse comme une commande
        _put(handle, target, item, False)
    else:
        _put(handle, entry['path'], item, bool(entry.get('folder')))


def list_path(handle, path, widget, params=None):
    """Un dossier vStream dans le design Raketa ; les pages s'enchaînent en défilement continu."""
    from . import profiles
    params = params or {}
    anime = params.get('an') == '1'
    pages = int(params.get('pages') or (1 if widget else FIRST_PAGES))
    still_wanted = params.get('_wanted') or (lambda: True)
    missed = []
    entries, hosters, next_page = listing.fetch_pages(path, pages, widget, anime, still_wanted=still_wanted,
                                                      missed=missed)
    if not catalog.made_for_kids(path) and profiles.is_kids():
        # Plateforme, liste Trakt ajoutée… : seuls les films et les séries sont triés, pas les saisons ni
        # les épisodes.
        entries = [e for e in entries if e.get('kind') not in ('movie', 'show') or profiles.kid_friendly(e)]
    if str(params.get('max') or '').isdigit():
        entries, next_page = entries[:int(params['max'])], ''        # Top 10
    entries = catalog.order_seasons(entries, T(33320), T(33536))
    if hosters and not widget and kodi.setting_bool('autoplay_folders', True):
        # Dossier de liens : pas de choix à faire, on lance le meilleur. Le skin ne doit pas s'en mêler
        # (raketa_cancelled_folder : son Retour annulerait le lancement).
        kodi.HOME.clearProperty(OPENING)
        title = (kodi.label('ListItem.Label') or kodi.label('Container.FolderName')
                 or params.get('n') or '')
        xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
        _leave_videos_root()
        outcome = {}
        folder_info = {'title': title, 'kind': 'video'}
        if not player.play_folder_sources(handle, hosters, title, folder_info, report=outcome):
            if outcome.get('cancelled'):
                return                              # Retour pendant l'ouverture : rien ne s'ouvre à sa place
            if outcome.get('offline') or outcome.get('stuck'):
                player._tell_not_started(folder_info, outcome)
                return
            kodi.notify(T(32343), ms=4000)
            xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % path)
        return
    more = (bool(next_page) and not widget and pages < listing.MAX_PAGES and not missed
            and kodi.setting_bool('endless_scroll', True))
    if more:
        # Le skin recharge cette adresse (pages + 2) quand on approche de la fin, et garde la position.
        xbmcplugin.setProperty(handle, 'raketa.more', plugin_url(
            a='browse', u=path, n=params.get('n', ''), an=params.get('an', ''), pages=pages + MORE_PAGES))
        xbmcplugin.setProperty(handle, 'raketa.count', str(len(entries)))
    _add(handle, entries, more, page=not widget, on_page=params.get('pg') == '1')
    if not entries and not hosters and not widget:
        # Rien reçu (site lent, réseau, box occupée) : pas de dossier vide, Kodi reviendrait à
        # l'accueil. On propose de réessayer.
        item = kodi.card(T(33400))
        item.setArt({'icon': 'special://skin/media/icons/refresh.png'})
        kodi.set_info(item, {'plot': T(33401)})
        _put(handle, plugin_url(a='refresh'), item, False)
    if next_page and entries and widget and params.get('pages'):
        _rest_tile(handle, path, params.get('an', ''), pages)
    if next_page and not more and not widget:
        item = kodi.card(T(32344))
        item.setArt({'icon': 'special://skin/media/icons/next.png'})
        _put(handle, plugin_url(a='browse', u=next_page, n=params.get('n', ''),
                                                       an=params.get('an', '')), item, True)   # animés : saut d'intro
    _end(handle, catalog.content_type(entries), widget)


def _rest_tile(handle, path, anime, pages):
    """Fin d'une rangée dont la liste continue : la liste entière, dans la fenêtre Vidéos. (Au-delà de sa
    limite, Kodi met sa propre tuile « Plus… » à la place : voir MORE_TILE dans gen_sections.py.)"""
    item = kodi.card(T(32344))
    item.setArt({'icon': 'special://skin/media/icons/next.png'})
    _put(handle, plugin_url(a='browse', u=path, an=anime, pages=pages + MORE_PAGES), item, True)


def _leave_videos_root():
    """Dossier de liens ouvert depuis l'accueil : sans dossier à montrer, Kodi affiche la racine de ses
    vidéos (« Fichiers, Listes de lecture »), et Retour après la vidéo y ramenait. On en sort avant
    de lancer. Ouvert depuis un dossier, Kodi y reste : rien à faire."""
    until = time.time() + 2
    while time.time() < until and xbmc.getCondVisibility('Window.IsActive(videos)'):
        if xbmc.getCondVisibility('!Window.IsActive(busydialog) + !Window.IsActive(busydialognocancel)'
                                  ' + !Container.IsUpdating + !System.HasActiveModalDialog'):
            if xbmc.getCondVisibility('String.IsEmpty(Container.FolderPath) + Integer.IsGreater(Container.NumItems,0)'):
                xbmc.executebuiltin('Action(Back)')
                gone = time.time() + 1
                while time.time() < gone and xbmc.getCondVisibility('Window.IsActive(videos)'):
                    xbmc.sleep(50)
                return
            if kodi.label('Container.FolderPath'):
                return
        xbmc.sleep(50)


def row_still_wanted(row_id):
    """Une rangée de l'accueil reste utile tant que la rubrique affichée la contient.

    Sur une petite box, changer de rubrique pendant le chargement empilait les appels à vStream
    (et la mémoire) : une rangée qui n'est plus à l'écran abandonne son tour d'attente.
    """
    mark = 'id=%s&' % row_id

    def wanted():
        paths = [kodi.HOME.getProperty('raketa.r%d.path' % n) for n in range(1, SKIN_ROWS + 1)]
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
    if row_id.startswith('trakt_'):
        params['pages'] = catalog.TRAKT_PAGES
    if widget:
        params['_wanted'] = row_still_wanted(row_id)
    list_path(handle, path, widget, params)


PLATFORM_PAGES = 3           # pages Trakt par rangée de plateforme (30 à 60 titres)


PLATFORM_PATIENCE = 15       # s pour les trois listes possibles d'une rangée (place d'attente de vStream comprise)


def list_platform(handle, params, widget):
    """Page d'une plateforme : films ou séries de sa liste Trakt (la première qui en a), ou ses listes."""
    from . import homerows, platlists, providers
    key, kind = params.get('id', ''), params.get('k', '')
    if kind == 'lists':
        count = providers.lists_row(handle, key)
        if _ROW['path']:
            homerows.served(_ROW['path'], count)
        return
    entry = providers.platform(key)
    anime = bool(entry and entry[4])
    entries, path, next_page = [], '', None
    begin = time.time()
    for info in platlists.for_kind(key, platlists.lists_of(key), kind):
        path = vstream.url(site='cTrakt', function='getTrakt', siteUrl=providers.trakt_items_path(info, kind),
                           sCat='2' if kind == 'show' else '1')
        entries, _, next_page = listing.fetch_pages(path, PLATFORM_PAGES if widget else 1, True, anime)
        if entries or time.time() - begin > PLATFORM_PATIENCE:
            break                    # (Trakt ne répond pas : inutile d'attendre encore)
    if entries and not widget:
        # Tuile « Plus… » de la rangée : la même liste, mais en entier (défilement continu).
        list_path(handle, path, False, {'an': '1' if anime else '', 'pages': PLATFORM_PAGES})
        return
    _add(handle, entries, page=not widget)
    if entries and next_page:
        _rest_tile(handle, path, '1' if anime else '', PLATFORM_PAGES)
    _end(handle, catalog.content_type(entries), widget)


def list_anime_genres(handle, widget):
    """Tuiles « Par genre » des Animés : chacune ouvre la liste complète du genre. Image : un titre
    du genre déjà chargé sur la box (rien n'est téléchargé pour ces tuiles)."""
    store_ = listing.cache()
    missing = [catalog.ROWS[r] for r, _ in catalog.ANIME_GENRES
               if store_.get_with_age('w:an:' + catalog.ROWS[r])[0] is None]
    if missing:
        # Première visite : les titres de chaque genre, lus directement (TMDB), donnent les images.
        import threading
        workers = [threading.Thread(target=listing.fetch, args=(p, True, True), kwargs={'direct_only': True})
                   for p in missing]
        for worker in workers:
            worker.daemon = True
            worker.start()
        deadline = time.time() + 8
        for worker in workers:
            worker.join(max(0.1, deadline - time.time()))
    used = set()
    for row_id, text_id in catalog.ANIME_GENRES:
        path = catalog.ROWS[row_id]
        label = T(text_id)
        cached, _ = store_.get_with_age('w:an:' + path)
        art = {'icon': 'special://skin/media/icons/anime.png'}
        for entry in listing._unpack(cached)[0] if cached is not None else []:
            fanart = (entry.get('art') or {}).get('fanart')
            if fanart and fanart not in used:
                used.add(fanart)
                art.update(fanart=fanart, landscape=fanart, thumb=fanart)
                break
        item = kodi.card(label)
        item.setArt(art)
        kodi.set_info(item, {'title': label})
        _put(handle, plugin_url(a='browse', u=path, n=label, an='1'), item, True)
    _end(handle, 'videos', widget)


def list_continue(handle, widget):
    from . import downloads, instant, marks
    entries = []
    kept = marks.saved_keys()
    cache = player.source_cache()
    offline = set(e['key'] for e in downloads.store().all() if e.get('state') == downloads.DONE)
    for entry in player.resume_store().in_progress():
        url = entry.get('play_url')
        if not url:
            continue
        label = entry.get('title', '')
        art = entry.get('art') or {}
        if not (art.get('fanart') or art.get('landscape') or art.get('thumb')) and entry.get('tmdb'):
            art = _repair_art(entry) or art
        listing_entry = {'label': label, 'title': label, 'art': art, 'path': url,
                         'kind': entry.get('kind'), 'key': entry['key'], 'year': entry.get('year'),
                         'mediatype': 'episode' if entry.get('kind') == 'episode' else 'movie',
                         # Menu de l'appui long (liste, file, saga) : le titre de la série et son
                         # numéro TMDB, pas « Dark S01E02 S00E00 » sans numéro.
                         'tmdb': entry.get('tmdb'), 'tvshowtitle': entry.get('show'),
                         'season': entry.get('season'), 'episode': entry.get('episode')}
        tmdb = str(entry.get('tmdb') or '')
        saved = ('movie' if entry.get('kind') == 'movie' else 'show', tmdb) in kept
        item = _listitem(listing_entry, (entry.get('position', 0), entry.get('total', 0)), page=False,
                         mark={'saved': True} if saved else None)
        if entry['key'] in offline and downloads.local_file(entry['key']):
            item.setProperty('raketa.offline', 'true')    # pastille : sur la box, même sans internet
        elif instant.is_ready(entry, cache.stamp(entry['key'])):
            item.setProperty('raketa.ready', 'true')      # pastille éclair : la lecture part tout de suite
        _put(handle, url, item, False)
        entries.append(listing_entry)
    player.publish_continue_flag(bool(entries))
    _end(handle, 'movies' if not widget else 'videos', widget)


SHELF_WAIT = 6                # s : affiches manquantes, demandées ensemble à TMDB


def list_shows(handle, which, widget):
    """Rangée « Mes séries en cours » : une affiche par série commencée ; un clic ouvre sa page (saisons,
    épisodes, Continuer), alors que « Continuer à regarder » lance tout de suite l'épisode."""
    import threading
    from . import marks, suggest
    found = player.resume_store().shows(dict(player.SHOW_ROWS).get(which))
    arts = {}

    def look(tmdb):
        arts[tmdb] = suggest.details_for('show', tmdb).get('art') or {}
    workers = []
    for entry in found:
        workers.append(threading.Thread(target=look, args=(str(entry['tmdb']),)))
        workers[-1].daemon = True
        workers[-1].start()
    deadline = time.time() + SHELF_WAIT
    for worker in workers:
        worker.join(max(0.05, deadline - time.time()))
    known = marks.current() if found else {}
    for entry in found:
        tmdb, art = str(entry['tmdb']), entry.get('art') or {}
        art = dict((k, art[k]) for k in ('poster', 'fanart') if art.get(k))
        art.update((k, v) for k, v in (arts.get(tmdb) or {}).items() if v)
        show = {'kind': 'show', 'tmdb': tmdb, 'title': entry['show'], 'label': entry['show'], 'art': art,
                'anime': bool(entry.get('anime')), 'mediatype': 'tvshow', 'folder': True}
        show['path'] = titlepage.seasons_path(show)
        item = _listitem(show, mark=marks.lookup(known, show),
                         menu=[(cardmenu.OFF_ROW, 'RunPlugin(%s)' % plugin_url(a='show_off', id=tmdb))])
        _add_item(handle, show, item, _opens_page() and not widget)
    _end(handle, 'tvshows' if not widget else 'videos', widget)


def list_new_episodes(handle, widget):
    """Rangée « Nouveaux épisodes » : une carte par série suivie dont un épisode vient de sortir. Un clic
    lance l'épisode (celui qui vient après le dernier vu), comme partout pour un épisode."""
    from . import newepisodes
    for card, days in newepisodes.cards():
        tmdb, season, episode = card['tmdb'], card['season'], card['episode']
        fanart = card.get('fanart') or card.get('poster') or ''
        art = {'thumb': card.get('still') or fanart, 'landscape': card.get('still') or fanart,
               'fanart': fanart, 'poster': card.get('poster') or ''}
        entry = {'label': '%s S%02dE%02d' % (card['show'], season, episode), 'kind': 'episode', 'tmdb': tmdb,
                 'title': card.get('name') or card['show'], 'tvshowtitle': card['show'], 'mediatype': 'episode',
                 'season': season, 'episode': episode, 'plot': card.get('plot') or '',
                 'genre': card.get('genre') or [], 'art': dict((k, v) for k, v in art.items() if v),
                 'path': plugin_url(a='play', k='episode', id=tmdb, t=card['show'], s=season, e=episode,
                                    an='1' if card.get('anime') else '')}
        last = card.get('latest') or (season, episode)
        item = _listitem(entry, page=False, menu=[
            (cardmenu.OFF_ROW, 'RunPlugin(%s)' % plugin_url(a='newep_off', id=tmdb, s=last[0], e=last[1]))])
        item.setProperty('raketa.progress', '0')     # la carte écrit « S2 · É5  ·  » puis ce texte
        item.setLabel2(T(33492) % card['count'] if card['count'] > 1 else T(33490) if days <= 1 else T(33491) % days)
        _put(handle, entry['path'], item, False)
    _end(handle, 'episodes' if not widget else 'videos', widget)


def list_downloads(handle, widget):
    """Rangée « Téléchargements » : prêts d'abord, puis en cours, en attente, en pause, ratés."""
    from . import downloads
    order = {downloads.DONE: 0, downloads.RUNNING: 1, downloads.QUEUED: 2, downloads.PAUSED: 3,
             downloads.FAILED: 4}
    items = sorted(downloads.store().all(), key=lambda e: (order.get(e.get('state'), 5), -e.get('added', 0)))
    resume = player.resume_store().all()                     # une seule lecture, quel que soit le nombre de cartes
    if handle >= 0 and not widget:
        xbmcplugin.setPluginCategory(handle, T(33091))       # titre de l'en-tête du skin
    for entry in items:
        state = entry.get('state')
        url = entry.get('play_url') or ''
        saved = resume.get(entry['key']) or {}
        listing_entry = {'label': entry.get('title', ''), 'title': entry.get('title', ''),
                         'art': entry.get('art') or saved.get('art') or {}, 'path': url, 'kind': entry.get('kind'),
                         'key': entry['key'], 'year': entry.get('year'),
                         'mediatype': 'episode' if entry.get('kind') == 'episode' else 'movie'}
        position, total = saved.get('position', 0), saved.get('total', 0)
        item = _listitem(listing_entry, (position, total) if position and total else None, page=False,
                         only=[(text, 'RunPlugin(%s)' % plugin_url(a='dl_manage', key=entry['key'], do=do))
                               for text, do in downloads.actions(entry)])
        if state == downloads.DONE:
            item.setProperty('raketa.offline', 'true')
            size = entry.get('size') or 0
            if not position:
                item.setLabel2(T(33069) % (size / 1073741824.0) if size >= 1073741824 else
                               T(33070) % (size // 1048576))
            target = url
        else:
            item.setProperty('raketa.dl.state', state or '')
            item.setProperty('raketa.progress', str(downloads.percent(entry)))
            item.setLabel2(downloads.state_label(entry))
            item.setProperty('IsPlayable', 'false')
            target = plugin_url(a='dl_manage', key=entry['key'])
        _put(handle, target, item, False)
    _end(handle, 'episodes' if not widget else 'videos', widget)     # vignettes larges, avec les badges


def _repair_art(entry):
    """Titre gardé sans image (anciennes versions) : images TMDB, enregistrées pour la suite."""
    from . import suggest
    art = suggest.details_for(entry.get('kind'), entry.get('tmdb')).get('art') or {}
    if art:
        try:
            player.resume_store().set_art(entry['key'], art)
        except (IOError, OSError) as error:        # box pleine : l'image sert quand même cette fois
            listing.box_full(error)
    return art


def list_because(handle, params, widget):
    from . import recommend
    entries = recommend.similar({'kind': params.get('k'), 'tmdb': params.get('id')}, limit=20)
    _add(handle, entries, page=not widget)
    _end(handle, 'movies' if not widget else 'videos', widget)


def list_foryou(handle, params, widget):
    """Une rangée « Pour toi » (sélection mélangée, ou un genre préféré)."""
    from . import taste
    spec = dict((k, params[k]) for k in ('p', 'k', 'g') if params.get(k))
    try:
        entries = taste.entries(spec)
    except Exception as error:          # pas de réseau, vStream absent : rangée vide, jamais d'erreur
        kodi.log('Pour toi (%s) : %s' % (spec, error), xbmc.LOGWARNING)
        entries = []
    _add(handle, entries, page=not widget)
    _end(handle, catalog.content_type(entries) if not widget and entries else 'videos' if widget else 'movies',
         widget)


def search(handle, query):
    """Recherche rangée par catégories (Films, Séries, Animés, Sagas, Chaînes TV…) sur l'accueil."""
    from . import discover, suggest
    if handle >= 0:
        # Ancienne entrée (fenêtre Vidéos) : on rend la main, les rangées s'affichent sur l'accueil.
        _end(handle, 'videos', False, succeeded=False)
        handle = -1
    if not query:
        kodi.HOME.setProperty('raketa.search', '1')     # le clavier affiche les propositions
        try:
            query = xbmcgui.Dialog().input(T(32345))
        finally:
            kodi.HOME.clearProperty('raketa.search')
        if not query:
            return
    try:
        suggest.save_search(query)
    except (IOError, OSError) as error:            # box pleine : l'historique manque, pas la recherche
        listing.box_full(error)
    discover.search(query)


def list_found(handle, cat, query, widget):
    """Une rangée de résultats de recherche (les listes vStream viennent du cache)."""
    from . import discover
    from . import marks
    entries = discover.results(query, cat)
    known = marks.current() if any(marks.key_of(e) for e in entries) else {}
    pages = not widget and _opens_page()
    if cat == 'tv':
        from . import tvfav
        names = tvfav.favourites()
    for entry in entries:
        item = _listitem(entry, mark=marks.lookup(known, entry))
        if cat == 'tv':
            name = entry['label'].lstrip(u'\u2605 ')
            tvfav.dress(item, name, entry['path'], (entry.get('art') or {}).get('thumb') or '', names.has(name))
        _add_item(handle, entry, item, pages)
    _end(handle, catalog.content_type(entries) if cat != 'tv' else 'videos', widget)


def list_saga(handle, saga_id, exclude, widget):
    """Rangée « La saga X » : les autres films de la collection, dans l'ordre de sortie."""
    from . import discover
    _add(handle, discover.other_parts(discover.saga_entries(saga_id), exclude), page=not widget)
    _end(handle, 'movies' if not widget else 'videos', widget)


def list_info_saga(handle, tmdb, kind='movie'):
    """Fiche d'un film : toute sa saga (1, 2, 3…) dans l'ordre de sortie, lui compris."""
    from . import discover
    # (une série n'a pas de saga : son numéro TMDB n'est pas celui d'un film)
    saga = discover.saga_of(tmdb) if kind in ('', 'movie') and str(tmdb or '').isdigit() else {}
    entries = discover.saga_entries(saga['id']) if saga else []
    _add(handle, entries if len(entries) > 1 else [])          # un film seul n'est pas une saga
    _end(handle, 'videos', True)


def list_info_similar(handle, kind, tmdb):
    """Fiche d'un titre : « Tu pourrais aimer » (recommandations TMDB du même genre de titre)."""
    from . import recommend
    kind = 'show' if kind in ('tvshow', 'show', 'season', 'episode', 'tv') else 'movie'
    entries = recommend.similar({'kind': kind, 'tmdb': tmdb}, limit=20) if str(tmdb or '').isdigit() else []
    _add(handle, entries)
    _end(handle, 'videos', True)


def list_info_cast(handle, params, page_q=''):
    """Page d'un titre : sa distribution (photo, nom, rôle). Un clic ouvre les films de la personne.

    Pas de fiche vidéo sur ces éléments : « Information » remplacerait la page par celle d'un acteur.
    raketa.for : la page pour laquelle ils ont été lus ; tant que ce n'est pas celle qui est ouverte, le
    skin ne les montre pas (il restait les acteurs du titre d'avant). Sans distribution, un seul élément
    « raketa.none » le dit : le skin retire la rangée (une liste vide ressemble à une liste qui charge)."""
    from . import direct, people
    try:
        from urllib.parse import quote
    except ImportError:                  # pragma: no cover (Kodi 18)
        from urllib import quote
    conf = direct.kodi_config()
    if conf:
        conf.hurry(6)
    # x : la page est rouverte après une lecture ratée (l'adresse change, donc Kodi redemande).
    page_q = page_q.rsplit('&x=', 1)[0] if params.get('x') else page_q
    found = people.cast(conf, params.get('k', ''), params.get('id', ''))
    if found is None and conf:
        kodi.HOME.setProperty('raketa.castfail', '1')          # TMDB n'a pas répondu : voir InfoCastPath
    for person in found or ():
        item = kodi.card(person['name'])
        item.setLabel2(T(33494) if person.get('job') else person.get('role') or '')
        if person.get('photo'):
            item.setArt({'thumb': person['photo'], 'icon': person['photo']})
        item.setProperty('raketa.for', page_q)
        item.setProperty(ctxmenu.HIDE_PROPERTY, 'true')
        path = plugin_url(a='person', id=person['id'], n=person['name'])
        # Page ouverte par-dessus l'accueil : Retour, depuis les films de la personne, la rouvre (b). z :
        # la même personne ouverte deux fois repart de ses films, pas du dossier où l'on s'était arrêté.
        item.setProperty('raketa.person', '%s&b=%s&z=%d' % (path, quote(page_q, safe=''), int(time.time())))
        _put(handle, path, item, True)
    if not found:
        item = kodi.card('')
        item.setProperty('raketa.for', page_q)
        item.setProperty('raketa.none', '1')
        _put(handle, plugin_url(a='refresh'), item, False)
    _end(handle, 'videos', True)


def list_person(handle, params):
    """Films et séries d'une personne, les plus connus d'abord. Un clic ouvre la page du titre."""
    from . import direct, people, profiles
    if params.get('b'):
        xbmcplugin.setProperty(handle, 'raketa.back', params['b'])     # Retour rouvre cette page (voir le skin)
    found = people.person(direct.kodi_config(), params.get('id', ''))
    name = (found or {}).get('name') or params.get('n', '')
    xbmcplugin.setPluginCategory(handle, name)
    entries = people.entries_of((found or {}).get('films'), direct.kodi_config()) if found else []
    if profiles.is_kids():
        entries = profiles.kid_filter(entries)
    _add(handle, entries, page=True)
    if not entries:
        # Jamais un dossier vide : Kodi enverrait à la racine des vidéos, sans rien à choisir.
        item = kodi.card(T(33495) % name if found else T(33400))
        item.setArt({'icon': 'special://skin/media/icons/%s.png' % ('person' if found else 'refresh')})
        if not found:
            kodi.set_info(item, {'plot': T(33401)})
        _put(handle, plugin_url(a='refresh'), item, False)
    _end(handle, 'movies' if entries else 'files', False)


def list_info_play(handle, params, page_q=''):
    """Page d'un titre : ses boutons de lecture (« Lecture », « Continuer S2 · É5 », « Recommencer »).
    Le skin lit le texte et l'adresse de chaque élément ; rien n'est lancé ici.
    page_q : l'adresse de la page, telle que le skin l'a passée. Le skin la compare à celle de la
    page ouverte pour ne pas suivre les boutons d'une page précédente. Pour une série, la saison
    et l'épisode du premier bouton disent où ouvrir les deux colonnes (raketa.seasonpos/epos)."""
    from . import episodes
    buttons = titlepage.play_buttons(params, player.resume_store().all(), episodes.next_for)
    show = params.get('k') in ('show', 'tvshow')
    where = None
    if show:
        # Les saisons d'une rangée ont leur propre adresse (avec le fond) : on essaie celle-ci d'abord.
        where = titlepage.open_at(buttons, titlepage.page_seasons_paths(params), params.get('an') == '1')
    for button in buttons:
        role, left = button['role'], button.get('left') or 0
        if role == 'restart':
            label, label2 = T(33428), T(33431) if show else ''
        elif role == 'resume':
            label = T(33430) % (button['season'], button['episode']) if show else T(33427)
            label2 = T(32340) % left if left else ''
        else:
            label = T(33429) % (button['season'], button['episode']) if show else T(33426)
            label2 = ''
        item = kodi.card(label, label2)
        item.setProperty('IsPlayable', 'true')
        item.setProperty('raketa.role', role)
        item.setProperty('raketa.for', page_q)
        if where:
            item.setProperty('raketa.season', str(where['season']))
            item.setProperty('raketa.seasonpos', str(where['seasonpos']))
            item.setProperty('raketa.epos', str(where['epos']))
        _put(handle, button['url'], item, False)
    _end(handle, 'videos', True)


def list_info_trailer(handle, params, page_q=''):
    """Page d'un titre : sa bande-annonce (un élément, ou rien). Le bouton « Bande-annonce » du skin
    lance l'adresse de cet élément (a=page_trailer) ; raketa.for comme pour les boutons de lecture."""
    kind = 'show' if params.get('k') in ('show', 'tvshow') else 'movie'
    if trailer.for_page(kind, params.get('id')):
        item = kodi.card(T(33449))
        item.setProperty('raketa.for', page_q)
        _put(handle, plugin_url(**dict(params, a='page_trailer')), item, False)
    _end(handle, 'videos', True)


def play_page_trailer(params):
    """Bouton « Bande-annonce » : la page se ferme, la bande-annonce passe en plein écran, puis la
    page du titre revient (à la fin, ou après Retour)."""
    kind = 'show' if params.get('k') in ('show', 'tvshow') else 'movie'
    url = trailer.for_page(kind, params.get('id'))
    if not url:
        kodi.notify(T(33450))
        return
    xbmc.executebuiltin('Dialog.Close(movieinformation,true)')
    if xbmc.getCondVisibility('Player.HasMedia'):
        # Une vidéo continue derrière (« Retour garde la lecture ») : elle s'arrête d'abord, comme un
        # arrêt normal (sa position est gardée), avant que la bande-annonce prenne sa place.
        player._stop_current(settle=True)
    kodi.log('Bande-annonce de la page : %s' % url)
    if not trailer.play_full(url):
        kodi.notify(T(33450))
    if not kodi.monitor().abortRequested():
        # Kodi revient à la fenêtre d'avant : on attend que le plein écran soit fermé.
        for _ in range(20):
            if not xbmc.getCondVisibility('Window.IsActive(fullscreenvideo)'):
                break
            kodi.monitor().waitForAbort(0.15)
        open_page(params)


def open_page(params):
    """Ouvre la page d'un film ou d'une série (dossier de la fenêtre Vidéos, suggestion d'une page).
    Ses images viennent de l'adresse ; le résumé, de la fiche TMDB (gardée 14 jours)."""
    from . import direct
    kind = 'show' if params.get('k') in ('show', 'tvshow') else 'movie'
    tmdb = str(params.get('id') or '')
    if not tmdb.isdigit() or not params.get('t'):
        return
    found = {}
    conf = direct.kodi_config()

    def read():
        try:
            info = direct.details(conf, 'tv' if kind == 'show' else 'movie', tmdb)
            found['details'] = info and (direct._show_item(conf, info) if kind == 'show'
                                         else direct._movie_item(conf, info))
        except Exception as error:      # pas de réseau : la page s'ouvre quand même, sans résumé
            kodi.log('Page %s : fiche TMDB absente (%s)' % (tmdb, error), xbmc.LOGWARNING)
    if conf:
        # TMDB lent : la page s'ouvre après 2 s au plus, sans résumé (il attendait 8 s sans rien montrer).
        # La fiche arrivée après est gardée pour la prochaine fois.
        import threading
        reader = threading.Thread(target=read)
        reader.daemon = True
        reader.start()
        reader.join(PAGE_WAIT)
    entry = titlepage.page_entry(params, found.get('details') or None)
    from . import marks
    item = _listitem(entry, mark=marks.lookup(marks.current(), entry))
    item.setPath(entry['path'])
    if kind == 'show':
        try:
            item.setIsFolder(True)
        except AttributeError:       # pragma: no cover (Kodi 19)
            pass
    if params.get('r') and not _page_may_reopen():
        return
    xbmcgui.Dialog().info(item)


REOPEN_WAIT = 2.5             # s : Kodi referme les films de l'acteur et montre l'accueil


def _page_may_reopen():
    """Retour depuis les films d'un acteur : la page du titre revient seulement si l'accueil est là, sans
    rien par-dessus. Un second Retour, un film lancé ou le menu ouvert entre-temps passent avant."""
    until = time.time() + REOPEN_WAIT
    while time.time() < until:
        if xbmc.getCondVisibility('Window.IsActive(home) + !System.HasActiveModalDialog'):
            # (pas de test « une vidéo joue » : une musique ou une vidéo laissée en fond n'empêche rien)
            return not (kodi.HOME.getProperty('raketa.loading.title')
                        or xbmc.getCondVisibility('Control.HasFocus(9000)'))
        xbmc.sleep(100)
    return False


ROW_LIMIT = 40                 # tuiles d'une rangée de l'accueil (« limit » dans le skin)


def list_list(handle, name, widget):
    """Une liste de lecture (ou la file « À suivre ») : « Tout lire » puis ses titres."""
    from . import lists
    from . import marks
    items = lists.lists().items(name)
    known = marks.current() if items else {}
    queue = name == lists.QUEUE              # « À suivre » : l'épisode retenu se lance, sans page
    pages = not widget and not queue and _opens_page()
    # Au-delà de 40 tuiles, Kodi ajoute la sienne, « Plus… », qui ouvre l'adresse de la rangée (w=1) en grand :
    # « Tout lire » y restait bloqué. Notre tuile ouvre la vraie page de la liste.
    more = widget and len(items) >= ROW_LIMIT
    if more:
        items = items[:ROW_LIMIT - 2]
    if items and name != lists.QUEUE:
        play_all = kodi.card(T(32440))        # tuile sans image : le texte s'affiche en grand
        if widget:                                   # l'écran de chargement s'affiche dès le clic
            play_all.setProperty('IsPlayable', 'true')
        _put(handle, plugin_url(a='list_play', n=name), play_all, False)
    for saved in items:
        entry = {'label': saved.get('title', ''), 'title': saved.get('title', ''), 'art': saved.get('art') or {},
                 'path': saved.get('url', ''), 'kind': saved.get('kind'), 'tmdb': saved.get('tmdb'),
                 'year': saved.get('year'), 'list_key': saved.get('key'),
                 'mediatype': {'show': 'tvshow', 'episode': 'episode'}.get(saved.get('kind'), 'movie')}
        mark = dict(marks.lookup(known, entry) or {}, saved=False)     # déjà dans cette liste
        # Une série rangée dans « À suivre » porte l'adresse de son épisode à lire : la donner comme un
        # dossier faisait ouvrir à Kodi une page vide au lieu de la vidéo.
        starts = lists.is_play(entry['path'])
        entry['folder'] = bool(saved.get('folder')) and not starts
        entry['playable'] = starts
        _add_item(handle, entry, _listitem(entry, list_name=name, mark=mark, page=not queue), pages)
    if more:
        tile = kodi.card(T(32344))
        tile.setArt({'icon': 'special://skin/media/icons/next.png'})
        _put(handle, plugin_url(a='list', n=name), tile, True)
    _end(handle, 'movies' if not widget else 'videos', widget)


def list_manage_row(handle, widget):
    """Rangée « Gérer mes listes » : nouvelle liste, puis une tuile par liste."""
    from . import lists
    tiles = [(T(32441), plugin_url(a='list_new'), 'list')]
    tiles += [(T(32442) % name, plugin_url(a='list_manage', n=name), 'mylist') for name in lists.lists().names()]
    for label, path, icon in tiles:
        item = kodi.card(label)
        item.setArt({'icon': 'special://skin/media/icons/%s.png' % icon,
                     'thumb': 'special://skin/media/icons/%s.png' % icon})
        _put(handle, path, item, False)
    _end(handle, 'videos', widget)


TV_ROW_LIMIT = 40


def list_tv_row(handle, widget):
    """Rangée « Chaînes TV » de l'accueil : les favoris d'abord (★), puis les autres chaînes."""
    from . import tvfav
    channels = []
    if xbmc.getCondVisibility('PVR.HasTVChannels'):
        result = kodi.jsonrpc('PVR.GetChannels', {'channelgroupid': 'alltv',
                                                  'properties': ['thumbnail', 'channelnumber', 'broadcastnow']}) or {}
        channels = result.get('channels') or []
    favourites = tvfav.favourites()
    names = favourites.names()
    for channel in tvfav.favourites_first(channels, names)[:TV_ROW_LIMIT]:
        logo = channel.get('thumbnail') or ''
        now = (channel.get('broadcastnow') or {}).get('title', '')
        star = favourites.has(channel['label']) if names else False
        label = (u'\u2605 ' if star else '') + channel['label']
        entry = {'label': label, 'title': label, 'kind': 'channel', 'plot': now,
                 'art': {'thumb': logo, 'icon': logo, 'landscape': logo},
                 'path': plugin_url(a='tv', id=channel['channelid'], n=channel['label'])}
        item = _listitem(entry)
        item.setLabel2(now)
        tvfav.dress(item, channel['label'], entry['path'], logo, star, now)
        _put(handle, entry['path'], item, False)
    _end(handle, 'videos', widget)


def play_channel(channel_id, name=''):
    """Chaîne de l'accueil ou de la recherche : lecture comme depuis la liste des chaînes. Kodi change
    les numéros des chaînes quand la liste est relue : la chaîne est retrouvée par son nom."""
    known = (kodi.jsonrpc('PVR.GetChannels', {'channelgroupid': 'alltv'}) or {}).get('channels') or []
    if name and known:
        same = [c['channelid'] for c in known if c.get('label') == name]
        if same and str(channel_id) not in [str(c) for c in same]:
            channel_id = same[0]
        elif not same:
            kodi.notify(T(33485) % name, ms=5000)       # retirée de la liste depuis
            from . import tvfav
            tvfav._reload_home_row()
            return
    elif name:
        from . import iptvkodi
        iptvkodi.tv_wait()                              # la TV se recharge : on le dit, puis on l'ouvre
        return
    if str(channel_id).isdigit():
        kodi.jsonrpc('Player.Open', {'item': {'channelid': int(channel_id)}})


TV_TOLD = 'raketa.tv.told'       # heure : Raketa Flow vient de dire pourquoi la chaîne ne s'ouvre pas (service)


def _live_name(channel_id):
    """Nom d'une chaîne « direct YouTube » dans la liste de la TV ('' si elle n'y est plus)."""
    from . import iptv, iptvkodi, tvtools
    try:
        for channel in iptv.parse_m3u(iptvkodi._read_text(tvtools.all_path()) or ''):
            if iptv.yt_live_id(channel['url']) == channel_id:
                return channel['name'].lstrip(u'\u2605 ').strip()
    except Exception as error:                      # le nom ne sert qu'au message
        kodi.log('Nom de la chaîne : %s' % error, xbmc.LOGDEBUG)
    return ''


def play_live(handle, channel_id):
    """Chaîne TV diffusée sur YouTube (Viva Madagascar, MBS…) : l'adresse du direct est demandée à YouTube
    maintenant, et Kodi la lit comme les autres chaînes HLS (son propre lecteur, sans module en plus).
    Réponse à Kodi en 15 s au plus, direct ou pas."""
    from . import iptv, ytlive
    if handle < 0:
        # Ouverte sans que Kodi attende d'adresse (raccourci du skin) : il la redemande lui-même.
        if ytlive.valid_channel(channel_id):
            kodi.jsonrpc('Player.Open', {'item': {'file': iptv.YT_LIVE_URL % channel_id}})
        return
    found = ytlive.resolve_within(channel_id)
    if found['hls']:
        item = kodi.card(path=found['hls'])
        item.setMimeType('application/vnd.apple.mpegurl')
        item.setContentLookup(False)
        kodi.log('Direct YouTube %s : %s' % (channel_id, found['title'] or found['video_id']))
        xbmcplugin.setResolvedUrl(handle, True, item)
        return
    name = _live_name(channel_id) or found['author'] or T(33522)
    kodi.log('Direct YouTube %s (%s) : pas d\'adresse (%s)' % (channel_id, name, found['status']))
    # Avant la réponse à Kodi : le service ne doit ni compter une panne de la TV, ni ajouter son message.
    kodi.HOME.setProperty(TV_TOLD, '%.0f' % time.time())
    player._fail(handle, T(33520 if found['status'] == ytlive.OFFLINE else 33521).replace('%s', name))


def list_suggestions(handle, query):
    """Rangée de propositions du clavier : affiches TMDb, ou dernières recherches."""
    from . import suggest
    for entry in suggest.items(query):
        item = kodi.card(entry['title'], entry.get('year', ''))
        if entry.get('history'):
            item.setArt({'icon': 'special://skin/media/icons/search.png',
                         'thumb': 'special://skin/media/icons/search.png'})
            item.setProperty('history', 'true')
        else:
            item.setArt({'poster': entry.get('poster', ''), 'thumb': entry.get('poster', '')})
        pick = plugin_url(a='suggest_pick', q=entry['title'])
        item.setProperty('pick', pick)
        _put(handle, pick, item, False)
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
    from . import lgtorrent
    if kodi.webos() and not lgtorrent.torrents_ok():
        # TV LG sans Elementum qui marche (pas encore vérifié, ou ne démarre pas) : Trakt passe par lui.
        menu = [entry for entry in menu if entry[1] != plugin_url(a='trakt')]
    for label, path, icon in menu:
        item = kodi.card(label)
        item.setArt({'icon': 'special://skin/media/icons/%s.png' % icon, 'thumb': kodi.ICON})
        _put(handle, path, item, True)
    _end(handle, 'files', False)


def play_torrent(handle, params):
    """Lecteur « Elementum (Raketa) » de TMDb Helper : mêmes règles et même écran que quand
    vStream ne trouve rien (Raketa Flow choisit le torrent, jamais de liste de choix)."""
    kind = 'episode' if params.get('k') == 'episode' else 'movie'
    _, info = player.work_from_params(dict(params, k=kind))
    if not player.elementum_url(info):
        player._fail(handle, T(32948))
        return
    try:
        player._gather_details(info)
        player._complete_details(info)
        resume_at = player._resume_position(info['key'], info)
        if resume_at is None:                      # Retour à la question « Reprendre ? »
            player._fail(handle, None)
            return
        state = {}
        if not player.try_elementum(handle, info, resume_at, asked=True, state=state) \
                and not state.get('resolved'):
            player._fail(handle, None)
    finally:
        player.clear_loading()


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
    from . import lgtorrent
    if not kodi.has_addon('plugin.video.elementum'):
        entries = [(T(32365), plugin_url(a='setup'))]
    elif not lgtorrent.torrents_ok():
        entries = [(T(33476), plugin_url(a='lgtorrent'))]       # TV LG : vérifier Elementum
    for label, path in entries:
        folder = not path.endswith(('authorize', 'a=setup'))
        item = kodi.card(label)
        item.setArt({'icon': 'special://skin/media/icons/mylist.png'})
        if folder and path.startswith(ELEMENTUM):
            # Liste lue par Raketa Flow : ses titres suivent tes règles (vStream puis Elementum).
            path = plugin_url(a='browse', u=path, n=label)
        _put(handle, path, item, folder)
    _end(handle, 'files', False)


# --- Pendant la lecture (boutons du lecteur) ----------------------------------------------

def set_speed():
    from . import netspeed
    mark = netspeed.decimal_mark()
    try:
        now = float(kodi.label('Player.PlaySpeed') or 1)
    except ValueError:
        now = 1.0
    now = now or 1.0                       # vidéo en pause : Kodi donne 0
    choice = xbmcgui.Dialog().select(T(32366), ['%sx' % ('%g' % s).replace('.', mark) for s in SPEEDS],
                                     preselect=min(range(len(SPEEDS)), key=lambda n: abs(SPEEDS[n] - now)))
    if choice < 0:
        return
    from . import tracks
    if xbmc.getCondVisibility('Player.Paused'):
        kodi.toggle_pause()                # Kodi refuse de changer la vitesse d'une vidéo en pause
        end = time.time() + 2
        while xbmc.getCondVisibility('Player.Paused') and time.time() < end:
            xbmc.sleep(50)
    kodi.jsonrpc('Player.SetTempo', {'playerid': tracks.player_id(), 'tempo': SPEEDS[choice]})


def skip_forward(seconds=85):
    """Bouton « Passer l'intro » des commandes du lecteur : jusqu'à la fin de l'intro connue en
    cours (AniSkip ou apprise), sinon +85 s, retenu pour les épisodes suivants."""
    from . import nextup
    now = time.time()
    try:
        last = float(kodi.HOME.getProperty(nextup.INTRO_SKIPPED_AT) or 0)
    except ValueError:
        last = 0
    if 0 <= now - last < 6:
        # 2e appui pendant que le 1er s'exécute (Python met ~1 s à démarrer sur une TV) : il
        # sautait 85 s de plus dans l'épisode et retenait une fausse intro.
        return
    kodi.HOME.setProperty(nextup.INTRO_SKIPPED_AT, '%d' % now)
    xbmc_player = xbmc.Player()
    try:
        position = xbmc_player.getTime()
    except RuntimeError:
        return
    try:
        known_end = float(kodi.HOME.getProperty(nextup.INTRO_END) or 0)
    except ValueError:
        known_end = 0
    kodi.HOME.setProperty(nextup.INTRO_SKIPPED, '1')      # intro passée : le bouton s'en va
    try:
        if known_end > position + 2:
            kodi.seek(xbmc_player, known_end)
            return
        kodi.seek(xbmc_player, position + seconds)
    except RuntimeError:                                   # vidéo arrêtée entre-temps
        return
    info = player._playing_info()
    if info.get('show_key') and position < 15 * 60:
        player.intro_memory().remember(info['show_key'], position, position + seconds)


def close_settings(wait=8.0):
    """Ferme la fenêtre des réglages avec OK (les changements sont gardés). True si elle est fermée.

    Tant qu'elle est ouverte, ce qui vient d'y être changé n'est pas encore enregistré, et Kodi refuse
    d'ouvrir une page derrière elle."""
    if not kodi.settings_window_open():
        return True
    xbmc.executebuiltin('SendClick(addonsettings,28)')
    end = time.time() + wait
    watch = kodi.monitor()
    while kodi.settings_window_open() and time.time() < end:
        if watch.waitForAbort(0.1):
            return False
    if kodi.settings_window_open():
        # Box très occupée : la page s'ouvrirait encore derrière les réglages.
        kodi.notify(T(33417), ms=5000)
        return False
    kodi.reload_settings()
    return True


# Boutons des réglages qui utilisent les valeurs de la fenêtre (mémoire tampon, listes TV, torrents), qui
# ouvrent autre chose à l'écran (profil, extensions, essai du son) ou qui rechargent l'apparence (langue,
# assistant, réparation, mise à jour : Kodi ferme alors la fenêtre sans rien garder) : elle est enregistrée et fermée avant.
AFTER_SETTINGS = ('audiocal', 'cache_apply', 'iptv_pick', 'iptv_scan', 'iptv_check', 'elementum_apply', 'profiles',
                  'profiles_manage', 'addons_open', 'a4k_settings', 'language', 'setup', 'repair', 'update')


def _open_downloads(wait=8.0):
    """« Ouvrir mes téléchargements » (réglages de l'extension) : la liste, ou pourquoi elle est vide."""
    from . import downloads
    if not close_settings(wait):
        return
    if not kodi.setting_bool('dl_enabled', True):
        xbmcgui.Dialog().ok(T(33090), T(33414))
        return
    if not downloads.store().all():
        xbmcgui.Dialog().ok(T(33090), T(33415))
        return
    xbmc.executebuiltin('ActivateWindow(Videos,%s,return)' % plugin_url(a='dl_row'))


def run(argv):
    """Entrée de l'extension. Aucune erreur ne remonte à Kodi (son « Raketa Flow error — Check
    the log » ne dit rien d'utile) : elle est gardée en clair dans le Journal de Raketa Flow."""
    handle = int(argv[1]) if len(argv) > 1 and argv[1].lstrip('-').isdigit() else -1
    params = dict(parse_qsl(argv[2][1:] if len(argv) > 2 else ''))
    try:
        _run(argv, handle, params)
    except Exception:
        from . import problems
        problems.report(params.get('a', ''), params, handle)


def _run(argv, handle, params):
    action = params.get('a', '')
    resume_flag = player.kodi_answer(argv, handle) if action in ('play', 'choose') else None
    widget = params.get('w') == '1'
    if widget and handle >= 0 and len(argv) > 2:
        _ROW.update(path='?' + argv[2].lstrip('?'), count=0)
    if handle >= 0 and not widget and not action.startswith('info_') and action not in ('play', 'choose', 'yt_live'):
        _opening(action == 'person' and params.get('b') or '1')
    kodi.log('action=%s handle=%s' % (action or 'root', handle), xbmc.LOGDEBUG)
    if action in AFTER_SETTINGS and not close_settings():
        return

    if action in ('play', 'page_play'):
        player.play_work(handle, params, resume_flag)
    elif action == 'choose':
        player.play_work(handle, params, resume_flag, manual=True)
    elif action == 'row':
        list_row(handle, params.get('id', ''), widget, params.get('max', ''))
    elif action == 'browse':
        if params.get('n') and handle >= 0:
            xbmcplugin.setPluginCategory(handle, params['n'])   # titre de l'en-tête du skin
        list_path(handle, params.get('u', ''), widget, params)
    elif action == 'refresh':
        xbmc.executebuiltin('Container.Refresh')
    elif action == 'anime_genres':
        list_anime_genres(handle, widget)
    elif action == 'continue':
        list_continue(handle, widget)
    elif action == 'newep':
        list_new_episodes(handle, widget)
    elif action == 'newep_off':
        from . import newepisodes
        if newepisodes.dismiss(params.get('id', ''), params.get('s'), params.get('e')):
            player.publish_new_episodes()
            from . import marks
            marks.publish_revision()                 # la pastille de la série part aussi
    elif action == 'shows':
        list_shows(handle, params.get('f', 'shows'), widget)
    elif action == 'because':
        list_because(handle, params, widget)
    elif action == 'foryou':
        list_foryou(handle, params, widget)
    elif action == 'suggest':
        # Le skin ne sait pas encoder la saisie dans l'adresse (« Fast & Furious » serait coupé) :
        # le texte est relu dans le clavier ; q ne sert qu'à faire changer l'adresse.
        from . import suggest
        list_suggestions(handle, suggest._keyboard_text() or params.get('q', ''))
    elif action == 'suggest_pick':
        pick_suggestion(params.get('q', ''))
    elif action == 'found':
        list_found(handle, params.get('c', ''), params.get('q', ''), widget)
    elif action == 'saga_row':
        list_saga(handle, params.get('id', ''), params.get('x', ''), widget)
    elif action == 'info_saga':
        list_info_saga(handle, params.get('id', ''), params.get('k', 'movie'))
    elif action == 'info_cast':
        raw = argv[2][1:] if len(argv) > 2 else ''
        list_info_cast(handle, params, raw.split('&', 1)[1] if raw.startswith('a=info_cast&') else '')
    elif action == 'person':
        list_person(handle, params)
    elif action == 'info_similar':
        list_info_similar(handle, params.get('k', ''), params.get('id', ''))
    elif action == 'info_play':
        raw = argv[2][1:] if len(argv) > 2 else ''
        list_info_play(handle, params, raw.split('&', 1)[1].split('&mr=')[0] if raw.startswith('a=info_play&') else '')
    elif action == 'info_trailer':
        raw = argv[2][1:] if len(argv) > 2 else ''
        list_info_trailer(handle, params, raw.split('&', 1)[1] if raw.startswith('a=info_trailer&') else '')
    elif action == 'page_trailer':
        play_page_trailer(params)
    elif action == 'page':
        if handle >= 0 and widget:
            _end(handle, 'videos', True, succeeded=False)   # lu comme une liste : rien à ouvrir
        else:
            open_page(params)
    elif action == 'tv':
        play_channel(params.get('id', ''), params.get('n', ''))
    elif action == 'yt_live':
        play_live(handle, params.get('id', ''))
    elif action == 'tv_fav':
        from . import tvfav
        tvfav.toggle(params.get('n', ''), params.get('i', ''))
    elif action == 'tv_row':
        list_tv_row(handle, widget)
    elif action == 'tv_search':
        from . import tvtools
        if params.get('q'):
            tvtools.list_search(handle, params['q'])
        else:
            tvtools.search_dialog()
    elif action in ('tv_tools', 'tv_main', 'tv_hide', 'tv_countries'):
        from . import tvtools
        {'tv_tools': tvtools.tools_menu, 'tv_main': tvtools.pick_main, 'tv_hide': tvtools.pick_hidden,
         'tv_countries': tvtools.pick_countries}[action]()
    elif action == 'list':
        list_list(handle, params.get('n', ''), widget)
    elif action == 'lists_row':
        list_manage_row(handle, widget)
    elif action == 'explore':
        from . import explore
        explore.row(handle, widget)
    elif action == 'goto':
        from . import explore
        explore.goto(params.get('id', ''))
    elif action == 'plat':
        list_platform(handle, params, widget)
    elif action in ('providers', 'trakt_lists', 'platform', 'trakt_list_add', 'trakt_list_remove'):
        from . import providers
        if action == 'providers':
            providers.list_row(handle, widget)
        elif action == 'trakt_lists':
            providers.trakt_row(handle, widget)
        elif action == 'platform':
            providers.open_page(params.get('id', ''), params.get('n', ''))
        elif action == 'trakt_list_add':
            providers.add_trakt_list()
        else:
            providers.remove_trakt_list(params.get('id', ''))
    elif action in ('list_add', 'queue_add', 'list_play', 'list_manage', 'list_new', 'list_remove', 'list_top'):
        from . import lists
        if action == 'list_add':
            lists.add_to_list(params)
        elif action == 'queue_add':
            lists.play_after(params)
        elif action == 'list_play':
            lists.play_all(params.get('n', ''))
        elif action == 'list_manage':
            lists.manage(params.get('n', ''))
        elif action == 'list_new':
            lists.new_list()
        elif action == 'list_remove':
            lists.remove(params.get('n', ''), params.get('key', ''))
        else:
            lists.move_top(params.get('n', ''), params.get('key', ''))
        if action in ('list_remove', 'list_top') and xbmc.getCondVisibility(
                'Window.IsActive(videos) + String.Contains(Container.FolderPath,a=list&)'):
            xbmc.executebuiltin('Container.Refresh')         # la page de la liste est à l'écran
    elif action in ('profiles', 'profiles_manage', 'profile'):
        from . import profiles
        if action == 'profiles':
            profiles.choose(startup=params.get('startup') == '1')
        elif action == 'profiles_manage':
            profiles.manage()
        else:
            profiles.switch(params.get('id', ''))
    elif action in ('dl_add', 'dl_remove', 'dl_pause', 'dl_row', 'dl_manage', 'dl_open'):
        from . import downloads
        if action == 'dl_open':
            _open_downloads()
        elif action == 'dl_add':
            query = params.get('u', '').split('?', 1)[-1]
            downloads.add_from_params(dict(parse_qsl(query)))
        elif action == 'dl_remove':
            downloads.remove(params.get('key', ''))
        elif action == 'dl_pause':
            downloads.toggle_pause(params.get('key', ''))
        elif action == 'dl_manage':
            downloads.manage(params.get('key', ''), params.get('do', ''))
        else:
            list_downloads(handle, widget)
    elif action == 'search':
        search(handle, params.get('q', ''))
    elif action == 'trakt':
        trakt_menu(handle)
    elif action == 'addons_open':
        xbmc.executebuiltin('ActivateWindow(Videos,%s,return)' % plugin_url(a='addons'))
    elif action == 'a4k_settings':
        xbmc.executebuiltin('Addon.OpenSettings(service.subtitles.a4ksubtitles)')
    elif action == 'addons':
        from . import extensions
        extensions.list_addons(handle)
    elif action == 'job':
        player.run_job(params.get('do', ''), params.get('token', ''))
    elif action == 'subsearch':
        from . import subs
        subs.run_search_job(params.get('key', ''))
    elif action == 'next':
        player.play_next(auto=params.get('auto') == '1', go=params.get('go') == '1')
    elif action == 'episodes':
        player.show_episodes()
    elif action == 'source':
        player.change_source()
    elif action == 'speed':
        set_speed()
    elif action == 'tracks':
        from . import tracks
        tracks.open_panel(params.get('f') or 'audio')
    elif action in ('audiosync', 'audiocal'):
        # Calage son / image, gardé pour toutes les vidéos et la TV (vidéo de test s'il n'y a rien à l'écran).
        from . import audiosync
        xbmc.executebuiltin('Dialog.Close(videoosd)')
        xbmc.sleep(300)
        audiosync.calibrate(test=True if action == 'audiocal' else None)
    elif action == 'audiotune':
        from . import audiosync, perf
        audiosync.tune_output(light=perf.light_mode(), force=True)
        kodi.notify(T(33158), ms=3000)
    elif action == 'skipintro':
        skip_forward(int(params.get('s') or 85))
    elif action == 'lgdev':
        from . import lgdev
        lgdev.manage()
    elif action == 'lgtorrent':
        from . import lgtorrent
        lgtorrent.manage()
    elif action == 'key':
        # Touche de couleur de la télécommande (raccourci perf.KEYMAP)
        from . import remote
        remote.press(params.get('k', ''))
    elif action == 'remove':
        gone = player.resume_store().get(params.get('key', '')) or {}
        player.resume_store().take_off(params.get('key', ''))
        if gone.get('kind') == 'episode':
            # Sinon l'épisode retiré ici revenait juste dessous, dans « Nouveaux épisodes ».
            from . import newepisodes
            newepisodes.dismiss(gone.get('tmdb'), gone.get('season'), gone.get('episode'), all_out=True)
        player.bump_continue_row()
        xbmc.executebuiltin('Container.Refresh')
    elif action == 'seen':
        cardmenu.mark_seen(params)
        # La page d'un titre garde ses listes en mémoire, même fermée : une nouvelle adresse les fait relire
        # (ses boutons et ses épisodes, et ses affiches du bas pour un film).
        stamp = str(int(time.time() * 10))
        kodi.HOME.setProperty('raketa.infomarks', stamp)
        if params.get('k') != 'episode':
            kodi.HOME.setProperty('raketa.infoposters', stamp)
        xbmc.executebuiltin('Container.Refresh')
    elif action == 'show_off':
        player.resume_store().take_show_off(params.get('id', ''))
        player.publish_shows()
        player.publish_new_episodes()                # série retirée : plus d'annonces non plus
        from . import marks
        marks.publish_revision()                     # ni de cloche sur ses autres affiches
    elif action == 'clear_cache':
        # (les liens trouvés seulement : « Mauvaise source » et le genre de lien de chaque série restent)
        count = listing.cache().clear() + player.source_cache().clear(only='"ranked"')
        kodi.notify(T(32367) % count)
    elif action == 'iptv_scan':
        from . import iptvkodi
        iptvkodi.iptv_scan(background=True, interactive=True)   # jamais d'écran bloquant : Kodi reste utilisable
    elif action == 'iptv_check':
        from . import iptvkodi
        iptvkodi.check_now()                 # liste Raketa Flow plus récente, sans analyse
    elif action == 'tv_wait':
        from . import iptvkodi
        iptvkodi.tv_wait(params.get('window', 'TVChannels'))
    elif action in ('iptv_report', 'iptv_apply', 'iptv_pick'):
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
        if partners.install_from_tile(params.get('id', '')):
            from . import extensions
            extensions.reread()
    elif action == 'setup':
        from . import setup
        if params.get('resume') == '1':
            setup.resume()
        else:
            setup.setup(first=params.get('first') == '1')
    elif action == 'repair':
        from . import setup
        setup.repair()
    elif action == 'sync':
        from . import sync
        sync.manage()
    elif action == 'debrid':
        from . import debrid
        debrid.manage()
        debrid.publish_status()
    elif action == 'elementum_wake':
        from . import perf
        if perf.elementum_wake():
            perf.reload_elementum_rows()
    elif action in ('trakt_auth', 'elementum_settings'):
        # Elementum peut dormir (petite box) : réveillé d'abord, sinon ses réglages et la
        # connexion Trakt ne répondaient pas depuis « Apparence Raketa ».
        from . import lgtorrent, perf
        if not kodi.has_addon('plugin.video.elementum'):
            kodi.notify(T(32528))
        elif not lgtorrent.torrents_ok():
            lgtorrent.manage()                     # TV LG : Elementum vérifié d'abord
        else:
            kodi.notify(T(32940))                  # jusqu'à 45 s : la page Réglages n'a pas de pastille d'attente
            if not perf.elementum_wake():
                kodi.notify(T(32948), ms=5000)
            elif action == 'trakt_auth':
                xbmc.executebuiltin('RunPlugin(%strakt/authorize)' % ELEMENTUM)
            else:
                xbmc.executebuiltin('Addon.OpenSettings(plugin.video.elementum)')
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
        # (Kodi recharge l'apparence : ce qui vient d'être changé dans les réglages est enregistré avant)
        if xbmcgui.Dialog().yesno(kodi.NAME, T(32368)) and close_settings():
            from . import keepset
            keepset.forget_kodi(kodi.PROFILE)
            kodi.jsonrpc('Settings.SetSettingValue', {'setting': 'lookandfeel.skin', 'value': 'skin.estuary'})
    elif action == 'cache_apply':
        from . import setup
        setup.apply_cache()
        kodi.notify(T(32369))
    elif handle >= 0:
        root(handle)
