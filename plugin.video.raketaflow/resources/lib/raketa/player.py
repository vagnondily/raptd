# -*- coding: utf-8 -*-
"""Lecture en un clic : choisit la meilleure source, essaie la suivante en cas d'échec, reprend.

Les sources d'un titre sont gardées en cache (et préparées à l'avance pour l'épisode
suivant par le service) : un clic sur « Épisode suivant » démarre presque tout de suite.
"""
import json
import os
import time

try:
    from urllib.parse import parse_qsl, urlsplit
except ImportError:  # pragma: no cover
    from urlparse import parse_qsl, urlsplit

import xbmc
import xbmcgui
import xbmcplugin

from . import catalog, crawler, kodi, linkcheck, nextup, sources, store, vstream
from .kodi import T

PLAYING_PROPERTY = 'raketa.playing'
NEXT_PREFIX = 'raketa.next.'
NEXT_KEYS = ('url', 'name', 'label', 'thumb', 'fanart', 'plot', 'state')
LOADING_KEYS = ('title', 'sub', 'fanart', 'poster', 'status')
SOURCES_MAX_AGE = 3 * 3600
CHECK_TOP = 8           # sources vérifiées avant lecture


def prefs_from_settings():
    return sources.Prefs(
        lang_order=kodi.setting_int('lang_order', 0),
        min_quality=kodi.setting_int('min_quality', 2),
        max_quality=kodi.setting_int('max_quality', 0),
        allow_lower=kodi.setting_bool('allow_lower', True),
        block_cam=kodi.setting_bool('block_cam', True),
        quality_first=kodi.setting_int('priority', 0) == 1,
        prefer_hosts=kodi.setting('prefer_hosts'),
        avoid_hosts=kodi.setting('avoid_hosts'),
    )


def resume_store():
    return store.ResumeStore(kodi.profile_path('resume.json'))


def intro_memory():
    return store.IntroMemory(kodi.profile_path('intro.json'))


def source_cache():
    return store.Cache(os.path.dirname(kodi.profile_path('sources', 'index')))


def publish_continue_flag(has_entries=None):
    """Indique au skin s'il faut afficher « Continuer à regarder » et force le rechargement de la rangée."""
    if has_entries is None:
        has_entries = bool(resume_store().in_progress(limit=1))
    kodi.HOME.setProperty('raketa.has_continue', 'true' if has_entries else 'false')
    if xbmc.getSkinDir() == 'skin.raketaflow':
        # Réglage du skin : connu dès le démarrage suivant, l'accueil s'affiche sans décalage.
        flag = xbmc.getCondVisibility('Skin.HasSetting(raketa_has_continue)')
        if flag != bool(has_entries):
            xbmc.executebuiltin('Skin.SetBool(raketa_has_continue,%s)' % ('true' if has_entries else 'false'))


def bump_continue_row():
    publish_continue_flag()
    kodi.HOME.setProperty('raketa.rev', str(int(time.time())))


# --- Propriétés lues par le skin --------------------------------------------------------

def set_next(next_info, state):
    """Bouton « Épisode suivant » du lecteur : 'searching', 'ready' ou 'none' (grisé)."""
    if not next_info:
        clear_next()
        return
    for key in NEXT_KEYS:
        value = state if key == 'state' else next_info.get(key, '')
        kodi.HOME.setProperty(NEXT_PREFIX + key, str(value or ''))


def clear_next():
    for key in NEXT_KEYS:
        kodi.HOME.clearProperty(NEXT_PREFIX + key)


def set_loading(work_info, status=''):
    """Écran de chargement façon Netflix : image du titre derrière la progression."""
    art = work_info.get('art') or {}
    values = {'title': work_info.get('show') or work_info.get('title', ''),
              'sub': work_info.get('subtitle', ''),
              'fanart': art.get('fanart') or art.get('landscape') or art.get('thumb', ''),
              'poster': art.get('poster', ''), 'status': status}
    for key in LOADING_KEYS:
        kodi.HOME.setProperty('raketa.loading.' + key, values.get(key) or '')


def clear_loading():
    for key in LOADING_KEYS:
        kodi.HOME.clearProperty('raketa.loading.' + key)


# --- Démarrage d'une source ----------------------------------------------------------------

class _Watcher(xbmc.Player):
    """Signale si la lecture a vraiment démarré."""

    def __init__(self):
        xbmc.Player.__init__(self)
        self.started = False
        self.begun = False
        self.error = False

    def onAVStarted(self):
        self.started = True

    def onPlayBackStarted(self):
        self.begun = True

    def is_running(self):
        """Image pas encore signalée, mais la vidéo avance : c'est parti (appareils lents)."""
        if not self.begun or not xbmc.getCondVisibility('Player.HasVideo + !Player.Caching'):
            return False
        try:
            return self.getTime() > 1.0
        except RuntimeError:
            return False

    def onPlayBackError(self):
        self.error = True


def _wait_for_start(watcher, timeout, cancelled):
    """True dès que l'image arrive ; False si la source échoue, n'a pas de média ou traîne."""
    begin = time.time()
    idle_since = None
    monitor = xbmc.Monitor()
    while time.time() - begin < timeout:
        if watcher.started or watcher.is_running():
            return True
        if watcher.error or monitor.abortRequested() or cancelled():
            return False
        busy = xbmc.getCondVisibility('Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)'
                                      ' | Player.HasMedia | Player.Caching')
        # Plus rien ne se passe depuis 4 s (l'hébergeur n'a rien donné) : source suivante.
        if not busy and time.time() - begin > 5:
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 4:
                return False
        else:
            idle_since = None
        monitor.waitForAbort(0.4)
    return False


def _listitem(work_info, path, start=0):
    item = xbmcgui.ListItem(work_info.get('title', ''), path=path)
    if start:
        item.setProperty('StartOffset', str(max(0, start - 5)))
    if work_info.get('art'):
        item.setArt(work_info['art'])
    kodi.set_info(item, {
        'title': work_info.get('name') or work_info.get('title'), 'year': work_info.get('year'),
        'tvshowtitle': work_info.get('show'), 'season': work_info.get('season'),
        'episode': work_info.get('episode'), 'plot': work_info.get('plot'), 'tmdb': work_info.get('tmdb'),
        'mediatype': 'episode' if work_info.get('kind') == 'episode' else 'movie',
    })
    return item


def fmt_time(seconds):
    seconds = int(seconds)
    return '%d:%02d:%02d' % (seconds // 3600, seconds % 3600 // 60, seconds % 60) if seconds >= 3600 \
        else '%d:%02d' % (seconds // 60, seconds % 60)


def _seek_to(position):
    """Reprise vérifiée : un saut demandé pendant l'ouverture du flux peut être ignoré."""
    player = xbmc.Player()
    target = max(0, position - 5)
    monitor = xbmc.Monitor()

    def now():
        try:
            return player.getTime() if player.isPlayingVideo() else None
        except RuntimeError:
            return None

    for attempt in range(4):
        for _ in range(40):                      # flux prêt (10 s au plus)
            if monitor.abortRequested() or not player.isPlayingVideo():
                return
            if not xbmc.getCondVisibility('Player.Caching') and (now() or 0) > 0:
                break
            monitor.waitForAbort(0.25)
        first = now()
        if first is not None and first >= target - 10:
            monitor.waitForAbort(1.5)
            second = now()
            if second is not None and second >= target - 10:
                kodi.log('Reprise à %ds (essai %d)' % (position, attempt))
                return
        if attempt == 3:
            break
        if attempt == 0:
            kodi.notify(T(32300) % fmt_time(position), ms=2500)
        player.seekTime(target)
        monitor.waitForAbort(2.5)
    kodi.log('Reprise impossible à %ds' % position)


def play_candidates(handle, candidates, work_info, resume_at=0):
    """Essaie les sources dans l'ordre. Le premier essai passe par setResolvedUrl si Kodi l'attend."""
    max_tries = max(1, kodi.setting_int('max_tries', 5))
    timeout = max(10, kodi.setting_int('try_timeout', 30))
    total = min(max_tries, len(candidates))
    dialog = xbmcgui.DialogProgress()
    dialog.create(kodi.NAME, T(32301))
    state = {'resolved': handle is None or handle < 0}

    def on_try(index, cand):
        text = T(32302) % (index + 1, total, sources.describe(cand))
        kodi.HOME.setProperty('raketa.loading.status', text)
        dialog.update(int(100 * index / max(1, total)), text)

    def attempt(cand):
        watcher = _Watcher()
        item = _listitem(work_info, cand['path'], resume_at)
        kodi.HOME.setProperty(PLAYING_PROPERTY, json.dumps(dict(work_info, source=cand['path'])))
        if not state['resolved']:
            xbmcplugin.setResolvedUrl(handle, True, item)
            state['resolved'] = True
        else:
            watcher.play(cand['path'], item)
        if _wait_for_start(watcher, timeout, dialog.iscanceled):
            return True
        kodi.log('Source sans lecture : %s' % sources.describe(cand))
        if xbmc.Player().isPlaying():
            xbmc.Player().stop()
        return False

    try:
        winner, _ = nextup.try_in_order(candidates, attempt, max_tries, dialog.iscanceled, on_try)
    finally:
        dialog.close()
        clear_loading()
    if winner:
        if work_info.get('key'):
            resume_store().update(work_info['key'], last_source=winner['path'], **_entry_fields(work_info))
        if resume_at:
            _seek_to(resume_at)
        return True
    kodi.HOME.clearProperty(PLAYING_PROPERTY)
    if not state['resolved']:
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    return False


def _entry_fields(work_info):
    keep = ('kind', 'title', 'year', 'tmdb', 'show', 'season', 'episode', 'art', 'play_url', 'show_key',
            'anime', 'name')
    return dict((k, work_info[k]) for k in keep if work_info.get(k) not in (None, ''))


def _resume_position(key, work_info=None):
    """Reprendre (avec l'heure) ou recommencer : au choix, comme sur Netflix."""
    mode = kodi.setting_int('resume_mode', 1)    # 0 toujours reprendre, 1 demander, 2 jamais
    position = resume_store().resume_point(key) if key else 0
    if not position or mode == 2:
        return 0
    if mode == 1:
        choice = _ask_resume(position, (resume_store().get(key) or {}).get('total'), work_info or {})
        if choice is None:
            return None                          # Retour : on ne lance rien
        return position if choice == 'resume' else 0
    return position


def _ask_resume(position, total, work_info):
    """Fenêtre « Reprendre à 1:13 / Reprendre depuis le début » (image, titre, barre de progression)."""
    from .windows import ResumeDialog
    title = work_info.get('show') or work_info.get('title') or ''
    sub = ''
    if work_info.get('kind') == 'episode' and work_info.get('season'):
        sub = T(32775) % (int(work_info['season']), int(work_info.get('episode') or 0))
    elif work_info.get('year'):
        sub = str(work_info['year'])
    left = ''
    if total and float(total) > position:
        left = T(32776) % max(1, int((float(total) - position) // 60))
    dialog = ResumeDialog.create(title=title, sub=sub, art=work_info.get('art') or {},
                                 resume_label=T(32303) % fmt_time(position), restart_label=T(32304),
                                 percent=int(100 * position / float(total)) if total else 0, left=left)
    dialog.doModal()
    choice = dialog.result
    del dialog
    return choice if choice in ('resume', 'restart') else None


# --- Recherche des sources ----------------------------------------------------------------

def work_from_params(params):
    kind = 'episode' if params.get('k') == 'episode' else 'movie'
    work = crawler.Work(kind, params.get('t', ''), year=params.get('y'), season=params.get('s'),
                        episode=params.get('e'), tmdb=params.get('id'))
    key = store.work_key(kind, work.title, work.year, work.tmdb, work.season, work.episode)
    info = {
        'key': key, 'kind': kind, 'title': work.title, 'year': work.year, 'tmdb': work.tmdb,
        'show': work.title if kind == 'episode' else '', 'season': work.season, 'episode': work.episode,
        'anime': params.get('an') == '1',
        'play_url': catalog.plugin_url(a='play', k=kind, id=work.tmdb, t=work.title, y=work.year or '',
                                       s=work.season or '', e=work.episode or '', an=params.get('an', '')),
        'show_key': store.work_key('movie', work.title, None, work.tmdb) if kind == 'episode' else '',
    }
    if kind == 'episode':
        info['title'] = '%s S%02dE%02d' % (work.title, work.season or 0, work.episode or 0)
        info['subtitle'] = T(32305) % (work.season or 0, work.episode or 0)
    return work, info


def find_ranked(work, key, progress=lambda text, pct: None, should_stop=lambda: False, check=True):
    """Sources classées d'une œuvre : cache (préparé à l'avance) ou recherche dans vStream."""
    cache = source_cache()
    cached = cache.get(key, SOURCES_MAX_AGE) if key else None
    if cached and cached.get('ranked'):
        kodi.log('%s : %d sources en cache' % (work.title, len(cached['ranked'])))
        return cached['ranked'], cached.get('results', []), cached.get('dropped', 0), True
    ranked, results, dropped = crawler.find_sources(work, kodi.list_directory, prefs_from_settings(),
                                                    should_stop=should_stop, progress=progress,
                                                    texts=(T(32322), T(32323)))
    if check and ranked and kodi.setting_bool('check_links', True) and not should_stop():
        progress(T(32306), 92)
        linkcheck.check_all(ranked[:CHECK_TOP], budget=5.0)
        ranked, dead = linkcheck.reorder(ranked)
        kodi.log('%s : %d liens morts repoussés' % (work.title, dead))
    if ranked and key:
        slim = [dict((k, v) for k, v in c.items() if k != 'score_key') for c in ranked[:40]]
        cache.put(key, {'ranked': slim, 'dropped': dropped,
                        'results': [{'label': r.get('label', ''), 'path': r.get('path', '')} for r in results[:6]]})
    return ranked, results, dropped, False


def play_work(handle, params, kodi_resume_flag=False, manual=False):
    """Lecture en un clic ; l'écran de chargement est toujours retiré, même en cas d'erreur."""
    try:
        _play_work(handle, params, kodi_resume_flag, manual)
    finally:
        clear_loading()


def _play_work(handle, params, kodi_resume_flag=False, manual=False):
    """Point d'entrée « a=play » : un film ou un épisode demandé depuis le catalogue."""
    work, work_info = work_from_params(params)
    work_info['art'] = _art_from_listitem() or _art_from_store(work_info['key'])
    work_info['plot'] = xbmc.getInfoLabel('ListItem.Plot')
    key = work_info['key']

    if not kodi.has_addon(vstream.ADDON_ID):
        _fail(handle, T(32307))
        return
    resume_at = _resume_position(key, work_info) if not manual else 0
    if resume_at is None:
        _fail(handle, None)
        return

    candidates = []
    remembered = (resume_store().get(key) or {}).get('last_source')
    if remembered and kodi.setting_bool('remember_source', True):
        candidates.append({'path': remembered, 'host': T(32308), 'lang': None, 'height': None})

    set_loading(work_info, T(32309))
    dialog = xbmcgui.DialogProgress()
    dialog.create(kodi.NAME, T(32310) % work_info['title'])

    def progress(text, pct):
        kodi.HOME.setProperty('raketa.loading.status', text)
        dialog.update(pct, text)

    try:
        ranked, results, dropped, _ = find_ranked(work, key, progress, dialog.iscanceled)
        cancelled = dialog.iscanceled()
    finally:
        dialog.close()
    if cancelled:
        clear_loading()
        _fail(handle, None)
        return
    candidates += [c for c in ranked if c['path'] != remembered]
    kodi.log('%s : %d résultats, %d sources, %d écartées' % (work.title, len(results), len(ranked), dropped))
    if not candidates or manual or not kodi.setting_bool('autoplay', True):
        clear_loading()
        _fail(handle, None)
        offer_manual(work, ranked, work_info)
        return
    if not play_candidates(handle, candidates, work_info, resume_at):
        source_cache().put(key, {'ranked': []})       # sources usées : nouvelle recherche la prochaine fois
        clear_loading()
        choice = xbmcgui.Dialog().select(T(32311), [T(32312), T(32313), T(32314)])
        if choice == 0:
            offer_manual(work, ranked, work_info)
        elif choice == 1:
            _open_vstream_search(work)


def play_url(url):
    """Lance une adresse « a=play » depuis le lecteur (épisode suivant, liste des épisodes…)."""
    params = dict(parse_qsl(urlsplit(url).query))
    if params.get('a') != 'play':
        xbmc.executebuiltin('PlayMedia(%s)' % url)
        return
    play_work(-1, params)


def _art_from_listitem():
    art = {}
    for key in ('poster', 'fanart', 'thumb', 'landscape', 'clearlogo'):
        value = xbmc.getInfoLabel('ListItem.Art(%s)' % key)
        if value:
            art[key] = value
    return art


def _art_from_store(key):
    return (resume_store().get(key) or {}).get('art') or {}


def _fail(handle, message):
    if handle is not None and handle >= 0:
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    if message:
        kodi.notify(message, ms=5000)


def _open_vstream_search(work):
    cat = work.search_cats()[0]
    xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % vstream.search_url(work.title, cat))


def offer_manual(work, ranked, work_info):
    """Liste des sources trouvées (ou recherche vStream) quand l'automatique ne suffit pas."""
    if ranked:
        labels = []
        for cand in ranked[:40]:
            flag = '  [COLOR FFFF5A5A]%s[/COLOR]' % T(32315) if cand.get('alive') == linkcheck.DEAD else ''
            labels.append('%s  —  %s%s' % (sources.describe(cand), cand.get('label', ''), flag))
        choice = xbmcgui.Dialog().select(T(32316), labels)
        if choice >= 0:
            play_candidates(None, [ranked[choice]], work_info, 0)
        return
    kodi.notify(T(32317), ms=4000)
    _open_vstream_search(work)


def play_folder_sources(handle, hosters, context_label, work_info):
    """Un dossier vStream ne contient que des liens : on lance directement le meilleur."""
    ranked, _ = sources.rank([dict(h, order=i) for i, h in enumerate(hosters)], prefs_from_settings())
    if not ranked:
        return False
    if kodi.setting_bool('check_links', True):
        linkcheck.check_all(ranked[:CHECK_TOP], budget=4.0)
        ranked, _ = linkcheck.reorder(ranked)
    return play_candidates(None, ranked, work_info, 0)


# --- Épisode suivant (préparé par le service) ------------------------------------------------

def prepare_next(info, should_stop=lambda: False):
    """Trouve l'épisode suivant et ses sources pendant la lecture (appelé par le service)."""
    from . import episodes
    try:
        upcoming = episodes.next_for(info)
    except Exception as error:   # vStream ou TMDB indisponible
        kodi.log('Épisode suivant introuvable : %s' % error, xbmc.LOGWARNING)
        upcoming = None
    if not upcoming:
        clear_next()
        return None
    set_next(upcoming, 'searching')
    if should_stop():
        return upcoming
    params = dict(parse_qsl(urlsplit(upcoming['url']).query))
    work, next_info = work_from_params(params)
    try:
        ranked, _, _, _ = find_ranked(work, next_info['key'], should_stop=should_stop)
    except Exception as error:
        kodi.log('Préparation de l’épisode suivant : %s' % error, xbmc.LOGWARNING)
        ranked = []
    upcoming['sources'] = len(ranked)
    set_next(upcoming, 'ready' if ranked else 'none')
    kodi.log('Épisode suivant prêt : %s (%d sources)' % (upcoming['label'], len(ranked)))
    return upcoming


def play_next(auto=False):
    url = kodi.HOME.getProperty(NEXT_PREFIX + 'url')
    if not url:
        kodi.notify(T(32318))
        return
    if kodi.HOME.getProperty(NEXT_PREFIX + 'state') == 'none' and not auto:
        if not xbmcgui.Dialog().yesno(kodi.NAME, T(32319)):
            return
    kodi.HOME.setProperty('raketa.autonext', '1' if auto else '0')
    play_url(url)


def _playing_info():
    raw = kodi.HOME.getProperty(PLAYING_PROPERTY)
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def show_episodes():
    """Liste des épisodes de la saison en cours (bouton « Épisodes » du lecteur)."""
    from . import episodes
    info = _playing_info()
    if info.get('kind') != 'episode' or not info.get('tmdb'):
        kodi.notify(T(32320))
        return
    items = episodes.season_items(info['tmdb'], info.get('show'), info.get('season'), info.get('anime'))
    if not items:
        kodi.notify(T(32320))
        return
    items.sort(key=lambda e: int(e.get('episode') or 0))
    current_number = int(info.get('episode') or 0)
    labels = []
    for item in items:
        mark = '▶ ' if int(item.get('episode') or 0) == current_number else ''
        labels.append('%s%d. %s' % (mark, int(item.get('episode') or 0), episodes.episode_name(item)))
    current = next((i for i, e in enumerate(items) if int(e.get('episode') or 0) == current_number), 0)
    choice = xbmcgui.Dialog().select(T(32321) % int(info.get('season') or 0), labels, preselect=current)
    if choice >= 0 and choice != current:
        play_url(items[choice]['path'])


def change_source():
    """« Changer de source » pendant la lecture : la liste complète, la source en cours marquée."""
    info = _playing_info()
    if not info.get('play_url'):
        return
    params = dict(parse_qsl(urlsplit(info['play_url']).query))
    work, work_info = work_from_params(params)
    work_info['art'] = info.get('art') or {}
    ranked = (source_cache().get(work_info['key'], SOURCES_MAX_AGE) or {}).get('ranked') or []
    if not ranked:
        ranked, _, _, _ = find_ranked(work, work_info['key'])
    if not ranked:
        kodi.notify(T(32317))
        return
    labels = []
    for cand in ranked[:40]:
        mark = '▶ ' if cand['path'] == info.get('source') else ''
        labels.append('%s%s  —  %s' % (mark, sources.describe(cand), cand.get('label', '')))
    choice = xbmcgui.Dialog().select(T(32316), labels)
    if choice < 0:
        return
    try:
        position = int(xbmc.Player().getTime())
    except RuntimeError:
        position = 0
    chosen = ranked[choice]
    play_candidates(None, [chosen] + [c for c in ranked if c is not chosen], work_info,
                    position if position > 30 else 0)
