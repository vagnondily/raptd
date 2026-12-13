# -*- coding: utf-8 -*-
"""Lecture en un clic : choisit la meilleure source, essaie la suivante en cas d'échec, reprend."""
import json
import time

import xbmc
import xbmcgui
import xbmcplugin

from . import catalog, crawler, kodi, sources, store, vstream

PLAYING_PROPERTY = 'raketa.playing'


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
    """True dès que l'image arrive ; False si la source échoue ou met trop de temps."""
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
        # Plus rien ne se passe depuis 4 s (vStream a abandonné) : source suivante.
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
        item.setProperty('StartOffset', str(max(0, start - 5)))   # départ direct au point de reprise
    if work_info.get('art'):
        item.setArt(work_info['art'])
    kodi.set_info(item, {
        'title': work_info.get('title'), 'year': work_info.get('year'),
        'tvshowtitle': work_info.get('show'), 'season': work_info.get('season'),
        'episode': work_info.get('episode'),
        'mediatype': 'episode' if work_info.get('kind') == 'episode' else 'movie',
    })
    return item


def _fmt(seconds):
    seconds = int(seconds)
    return '%d:%02d:%02d' % (seconds // 3600, seconds % 3600 // 60, seconds % 60) if seconds >= 3600 \
        else '%d:%02d' % (seconds // 60, seconds % 60)


def _seek_to(position):
    """Filet de sécurité si le départ à `position` (StartOffset) n'a pas été pris en compte :
    saut vérifié, 3 essais au plus (un saut pendant l'ouverture du flux peut être ignoré)."""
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
            kodi.notify('Reprise à %s' % _fmt(position), ms=2500)
        player.seekTime(target)
        monitor.waitForAbort(2.5)
    kodi.log('Reprise impossible à %ds' % position)


def play_candidates(handle, candidates, work_info, resume_at=0):
    """Essaie les sources dans l'ordre. Le premier essai passe par setResolvedUrl si Kodi l'attend."""
    max_tries = max(1, kodi.setting_int('max_tries', 5))
    timeout = max(10, kodi.setting_int('try_timeout', 30))
    dialog = xbmcgui.DialogProgress()
    dialog.create(kodi.NAME, 'Lancement de la meilleure source…')
    resolved = handle is None or handle < 0
    tried = 0
    try:
        for cand in candidates[:max_tries]:
            if dialog.iscanceled():
                break
            tried += 1
            dialog.update(int(100 * (tried - 1) / max_tries),
                          'Source %d/%d : %s' % (tried, min(max_tries, len(candidates)), sources.describe(cand)))
            watcher = _Watcher()
            item = _listitem(work_info, cand['path'], resume_at)
            kodi.HOME.setProperty(PLAYING_PROPERTY, json.dumps(dict(work_info, source=cand['path'])))
            if not resolved:
                xbmcplugin.setResolvedUrl(handle, True, item)
                resolved = True
            else:
                watcher.play(cand['path'], item)
            if _wait_for_start(watcher, timeout, dialog.iscanceled):
                dialog.close()
                if work_info.get('key'):
                    resume_store().update(work_info['key'], last_source=cand['path'],
                                          **_entry_fields(work_info))
                if resume_at:
                    _seek_to(resume_at)
                return True
            kodi.log('Source sans lecture : %s' % sources.describe(cand))
            if xbmc.Player().isPlaying():
                xbmc.Player().stop()
    finally:
        dialog.close()
    kodi.HOME.clearProperty(PLAYING_PROPERTY)
    if not resolved:
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    return False


def _entry_fields(work_info):
    keep = ('kind', 'title', 'year', 'tmdb', 'show', 'season', 'episode', 'art', 'play_url', 'show_key')
    return dict((k, work_info[k]) for k in keep if work_info.get(k) not in (None, ''))


def _resume_position(key, kodi_resume_flag):
    mode = kodi.setting_int('resume_mode', 0)    # 0 auto, 1 demander, 2 jamais
    position = resume_store().resume_point(key) if key else 0
    if not position or mode == 2:
        return 0
    if mode == 1:
        choice = xbmcgui.Dialog().contextmenu(['Reprendre à %s' % _fmt(position), 'Depuis le début'])
        return position if choice == 0 else 0
    return position


def play_work(handle, params, kodi_resume_flag=False, manual=False):
    """Point d'entrée « a=play » : un film ou un épisode demandé depuis le catalogue."""
    kind = 'episode' if params.get('k') == 'episode' else 'movie'
    work = crawler.Work(kind, params.get('t', ''), year=params.get('y'), season=params.get('s'),
                        episode=params.get('e'), tmdb=params.get('id'))
    key = store.work_key(kind, work.title, work.year, work.tmdb, work.season, work.episode)
    work_info = {
        'key': key, 'kind': kind, 'title': work.title, 'year': work.year, 'tmdb': work.tmdb,
        'show': work.title if kind == 'episode' else '', 'season': work.season, 'episode': work.episode,
        'art': _art_from_params(params),
        'play_url': catalog.plugin_url(a='play', k=kind, id=work.tmdb, t=work.title, y=work.year or '',
                                       s=work.season or '', e=work.episode or ''),
        'show_key': store.work_key('movie', work.title, None, work.tmdb) if kind == 'episode' else '',
    }
    if kind == 'episode':
        work_info['title'] = '%s S%02dE%02d' % (work.title, work.season or 0, work.episode or 0)
    resume_at = _resume_position(key, kodi_resume_flag)

    if not kodi.has_addon(vstream.ADDON_ID):
        _fail(handle, 'vStream n’est pas installé. Lance l’assistant dans Réglages.')
        return

    candidates = []
    remembered = (resume_store().get(key) or {}).get('last_source')
    if remembered and kodi.setting_bool('remember_source', True):
        candidates.append({'path': remembered, 'host': 'source précédente', 'lang': None, 'height': None})

    dialog = xbmcgui.DialogProgress()
    dialog.create(kodi.NAME, 'Recherche de « %s »…' % work_info['title'])

    def progress(text, pct):
        dialog.update(pct, text)

    try:
        ranked, results, dropped = crawler.find_sources(
            work, _lister, prefs_from_settings(), should_stop=dialog.iscanceled, progress=progress)
        cancelled = dialog.iscanceled()
    finally:
        dialog.close()
    if cancelled:
        _fail(handle, None)
        return
    candidates += [c for c in ranked if c['path'] != remembered]
    kodi.log('%s : %d résultats, %d sources, %d écartées' % (work.title, len(results), len(ranked), dropped))
    if not candidates or manual or not kodi.setting_bool('autoplay', True):
        _fail(handle, None)
        _offer_manual(work, ranked, work_info, results)
        return
    if not play_candidates(handle, candidates, work_info, resume_at):
        if xbmcgui.Dialog().yesno(kodi.NAME, 'Aucune source n’a démarré.[CR]Choisir une source à la main ?'):
            _offer_manual(work, ranked, work_info, results)


def _art_from_params(params):
    art = {}
    for key in ('poster', 'fanart', 'thumb'):
        value = xbmc.getInfoLabel('ListItem.Art(%s)' % key)
        if value:
            art[key] = value
    return art


def _lister(path):
    return kodi.list_directory(path)


def _fail(handle, message):
    if handle is not None and handle >= 0:
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    if message:
        kodi.notify(message, ms=5000)


def _offer_manual(work, ranked, work_info, results):
    """Liste des sources trouvées (ou recherche vStream) quand l'automatique ne suffit pas."""
    if ranked:
        labels = ['%s  —  %s' % (sources.describe(c), c.get('label', '')) for c in ranked[:40]]
        choice = xbmcgui.Dialog().select('Choisir une source', labels)
        if choice >= 0:
            play_candidates(None, [ranked[choice]], work_info, 0)
        return
    kodi.notify('Aucune source trouvée automatiquement. Ouverture de la recherche vStream.', ms=4000)
    cat = work.search_cats()[0]
    xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % vstream.search_url(work.title, cat))


def play_folder_sources(handle, hosters, context_label, work_info):
    """Un dossier vStream ne contient que des liens : on lance directement le meilleur."""
    ranked, _ = sources.rank([dict(h, order=i) for i, h in enumerate(hosters)], prefs_from_settings())
    if not ranked:
        return False
    return play_candidates(None, ranked, work_info, 0)
