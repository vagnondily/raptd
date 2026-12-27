# -*- coding: utf-8 -*-
"""Assistant d'installation : au premier lancement, installe et règle tout ce qu'il faut.

vStream (catalogue), la TV (IPTV Simple + InputStream), les sous-titres, et au choix les
extras (YouTube, Catch-up TV & More, Trakt) et la partie torrent (Elementum + Burst +
TMDb Helper). Puis la langue, le clavier, la mémoire de lecture et l'écran de démarrage.
"""
import os
import re
import time

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import kodi, partners, showcase
from .kodi import T

VSTREAM = 'plugin.video.vstream'
ELEMENTUM = 'plugin.video.elementum'
BURST = 'script.elementum.burst'
TRAKT = 'script.trakt'
MEMORY_SIZES = (32, 64, 128)
READ_FACTOR = 1000               # remplissage du tampon 10× plus vite que la lecture
LANGUAGES = {
    'fr': {'addon': 'resource.language.fr_fr', 'keyboards': ['French AZERTY', 'English QWERTY']},
    'en': {'addon': 'resource.language.en_gb', 'keyboards': ['English QWERTY', 'French AZERTY']},
}
GROUPS = ('core', 'plus', 'torrent')


def _set(setting, value):
    return kodi.jsonrpc('Settings.SetSettingValue', {'setting': setting, 'value': value})


def setup(first=False):
    dialog = xbmcgui.Dialog()
    intro = T(33470) if kodi.webos() else T(32501)     # TV LG : Elementum vérifié sur la TV
    asked = time.monotonic()
    try:        # « C'est parti » sélectionné d'office (Kodi 20 et plus)
        start = dialog.yesno(T(32500), intro, nolabel=T(32314), yeslabel=T(32502),
                             defaultbutton=xbmcgui.DLG_YESNO_YES_BTN)
    except (TypeError, AttributeError):
        start = dialog.yesno(T(32500), intro, nolabel=T(32314), yeslabel=T(32502))
    if not start:
        # Un « Non » en moins d'une seconde vient de Kodi (sa propre question était déjà ouverte, il n'a
        # qu'une fenêtre Oui / Non) : personne n'a répondu, l'assistant reviendra au prochain démarrage.
        if first and time.monotonic() - asked >= 1:
            kodi.set_setting('setup_done', 'true')     # on ne redemande pas à chaque démarrage
        return
    language = dialog.select(T(32503), ['Français', 'English'])
    if language < 0:
        return                            # Retour : rien n'est choisi, l'assistant reviendra
    language = 'en' if language == 1 else 'fr'
    # Torrents aussi sur TV LG : Elementum y est vérifié tout seul après l'installation, avec une
    # solution de secours (lgtorrent.py) ; ses réglages n'apparaissent que s'il démarre.
    options = [('plus', T(32504)), ('torrent', T(32505))]
    picked = dialog.multiselect(T(32506), [label for _, label in options],
                                preselect=list(range(len(options))))
    if picked is None:
        return
    groups = ['core'] + [options[i][0] for i in picked]
    # Profil de la box : économe sur une Mi Box (2 Go), confort sur une box plus rapide.
    # Modifiable ensuite dans Réglages > Box et performances.
    from . import perf
    box = dialog.select(T(32967), [T(32968), T(32969)], preselect=0 if perf.small_box() else 1)
    if box >= 0:
        perf.apply_box_profile(box == 1)
    kodi.set_setting('setup_done', 'true')
    kodi.set_setting('ui_language', language)
    kodi.set_setting('setup_groups', ','.join(groups))
    _note_unfinished(groups, language)
    _complete(run_install(groups, language), language, offer_skin=True)


def _complete(job, language, offer_skin=False):
    """Installation finie : apparence, langue, accueil rechargé. Dans cet ordre, et jamais pendant un film."""
    monitor = kodi.monitor()
    if monitor.abortRequested() or (job.in_background and not _wait_quiet()):
        return                          # Kodi se ferme avant la fin : reprise au prochain démarrage
    switch = offer_skin and xbmc.getSkinDir() != 'skin.raketaflow' and kodi.has_addon('skin.raketaflow') \
        and xbmcgui.Dialog().yesno(kodi.NAME, T(32510))
    current = (kodi.jsonrpc('Settings.GetSettingValue', {'setting': 'locale.language'}) or {}).get('value')
    reloads = bool(language) and current != LANGUAGES.get(language, LANGUAGES['fr'])['addon']
    if not reloads:
        refresh_home(job)               # la langue ne change pas : Kodi ne recharge rien de lui-même
    if language:
        reloads = apply_language(language) and reloads
    _clear_unfinished()
    if switch:
        if reloads:
            # La langue recharge l'interface. L'apparence après, en tout dernier : Kodi demande alors
            # « Garder ce changement ? », et ce rechargement fermait sa question (réponse : non).
            monitor.waitForAbort(1)
            kodi.screen_free()
            monitor.waitForAbort(1)
        _set('lookandfeel.skin', 'skin.raketaflow')


def _wait_quiet(seconds=5):
    """Installation finie en arrière-plan : la langue et l'accueil rechargent toute l'interface de Kodi, ce qui
    mettait en pause et cachait le film commencé entre-temps. On attend que rien ne joue. False : Kodi se ferme."""
    monitor = kodi.monitor()
    free = 0
    while free < seconds:
        if monitor.waitForAbort(1):
            return False
        busy = (kodi.playing() or bool(kodi.HOME.getProperty('raketa.loading.title'))
                or xbmc.getCondVisibility('System.HasActiveModalDialog | Window.IsActive(fullscreenvideo)'))
        free = 0 if busy else free + 1
    return True


# Installation commencée et pas finie (box éteinte, Kodi fermé pendant le téléchargement) : elle reprend au
# démarrage suivant. Sans cela, il manquait la plupart des modules et l'assistant ne revenait jamais.
UNFINISHED = 'setup-unfinished.json'
RESUMES = 2                             # reprises au plus : une installation qui échoue ne revient pas sans fin


def _note_unfinished(groups, language, tries=0):
    from . import store
    try:
        store._write(kodi.profile_path(UNFINISHED), {'groups': list(groups), 'language': language, 'tries': tries})
    except (IOError, OSError) as error:
        kodi.log('Installation : reprise impossible si elle est coupée (%s)' % error)


def unfinished():
    """{'groups', 'language', 'tries'} d'une installation coupée, ou None."""
    from . import store
    saved = store._read(kodi.profile_path(UNFINISHED), None)
    if not isinstance(saved, dict) or not isinstance(saved.get('groups'), list):
        return None
    return saved


def _clear_unfinished():
    try:
        os.remove(kodi.profile_path(UNFINISHED))
    except OSError:
        pass


def resume():
    """Installation coupée par la fermeture de Kodi : elle reprend, sans reposer les questions."""
    saved = unfinished()
    if not saved or installing():
        return
    groups = [g for g in saved['groups'] if g in GROUPS] or ['core']
    language = saved.get('language') if saved.get('language') in LANGUAGES else 'fr'
    tries = int(saved.get('tries') or 0) + 1
    if tries > RESUMES:
        _clear_unfinished()
        return
    _note_unfinished(groups, language, tries)
    kodi.log('Installation coupée la dernière fois : reprise (%d)' % tries)
    kodi.notify(T(33552), ms=5000)
    _complete(run_install(groups, language), language)


def repair():
    """Réinstalle ce qui manque (vStream absent, extension désinstallée…), sans reposer les questions."""
    groups = [g for g in (kodi.get_setting('setup_groups') or 'core,plus,torrent').split(',') if g in GROUPS]
    language = kodi.get_setting('ui_language') or 'fr'
    saved = unfinished()                 # assistant jamais allé au bout : sa langue n'a pas été appliquée
    _complete(run_install(groups or ['core'], language), language if saved else None)


def after_install(addon_id):
    """Extension ajoutée depuis sa tuile (« Mes extensions ») : reliée à Raketa Flow comme par l'assistant."""
    try:
        if addon_id in (ELEMENTUM, BURST):
            elementum_apply(quiet=True)
        elif addon_id == partners.TMDBH:
            partners.tmdbhelper_players()
    except Exception as error:
        kodi.log('Réglages de %s : %s' % (addon_id, error), xbmc.LOGWARNING)


def refresh_home(job):
    """vStream vient d'arriver : l'accueil recharge ses rangées tout de suite (sans redémarrer Kodi)."""
    if job and VSTREAM in job.installed_now and xbmc.getSkinDir() == 'skin.raketaflow':
        xbmc.executebuiltin('ReloadSkin()')




def run_install(groups, language):
    """Écran d'installation (modules + diaporama) ; Retour laisse l'installation finir en arrière-plan."""
    import threading
    from . import windows
    # Le service attend la fin de l'installation pour son travail de fond (catalogue, mises à
    # jour) : sinon la box ferait tout deux fois en même temps.
    kodi.HOME.setProperty(INSTALLING, str(int(time.time())))
    try:
        return _run_install(groups, language, threading, windows)
    finally:
        kodi.HOME.clearProperty(INSTALLING)


INSTALLING = 'raketa.installing'


def installing():
    """Installation en cours (au plus 30 min : une installation plantée ne bloque rien)."""
    try:
        return time.time() - float(kodi.HOME.getProperty(INSTALLING) or 0) < 1800
    except ValueError:
        return False


def _run_install(groups, language, threading, windows):
    # Le vrai moniteur naît ici, dans le fil de l'appel, avant les fils de l'installation et de son
    # écran : sinon ils recevaient un moniteur de secours qui ne voit jamais Kodi s'arrêter, et
    # l'installation continuait pendant l'arrêt de Kodi.
    kodi.monitor()
    fresh = []                           # gardé d'un essai à l'autre : l'accueil est rechargé pour vStream
    while True:
        job = InstallJob(groups, language)
        job.installed_now = fresh
        worker = threading.Thread(target=job.run)
        worker.daemon = True
        worker.start()
        screen = windows.InstallScreen.create(job=job, slides=showcase.SLIDES)
        screen.doModal()
        choice = screen.result
        del screen
        if choice == 'retry' and job.done:
            continue
        if not job.done:
            job.go_background()
            monitor = kodi.monitor()
            while worker.is_alive() and not monitor.abortRequested():
                monitor.waitForAbort(1)
            job._background.close()          # (installation finie juste avant que la barre s'ouvre)
            kodi.notify(job.summary(), ms=6000)
        return job


class InstallJob(object):
    """Installation des modules dans un fil séparé ; l'écran lit son état (étapes, progression)."""

    def __init__(self, groups, language):
        self.groups, self.language = groups, language
        self.steps = []
        self.status = T(32507)
        self.pct = 0
        self.done = False
        self.report = []
        self.installed_now = []
        self.in_background = False
        self._background = None

    # --- état lu par l'écran -------------------------------------------------------------
    def _step(self, key, name, state='wait', note=None):
        self.steps.append({'key': key, 'name': name, 'state': state, 'note': T(32855) if note is None else note})

    def _set(self, key, state, note=''):
        for step in self.steps:
            if step['key'] == key:
                step['state'], step['note'] = state, note
        if state in ('ok', 'fail'):
            kodi.log('Installation : %s → %s %s' % (key, state, note))

    def _progress(self, status, pct=None):
        self.status = status
        if pct is not None:
            self.pct = max(0, min(100, int(pct)))
        if self._background:
            try:
                self._background.update(self.pct, T(32867), status)
            except RuntimeError:
                pass

    def go_background(self):
        self.in_background = True
        self._background = kodi.Bar(T(32867), self.status)
        kodi.notify(T(32887), ms=4000)

    def counts(self):
        ready = sum(1 for s in self.steps if s['state'] == 'ok')
        missing = sum(1 for s in self.steps if s['state'] == 'fail')
        return ready, missing

    def summary(self):
        return T(32863) % self.counts()

    # --- travail ---------------------------------------------------------------------------
    def run(self):
        try:
            self._run()
        except Exception as error:          # l'écran ne doit jamais rester bloqué
            kodi.log('Installation interrompue : %s' % error, xbmc.LOGERROR)
            self.report.append(T(32514))
            for step in self.steps:         # sinon l'écran disait « Tout est prêt », sans « Réessayer »
                if step['state'] in ('run', 'wait'):
                    step['state'], step['note'] = 'fail', T(32860)
        finally:
            self.done = True
            self.pct = 100
            ready, missing = self.counts()
            self.status = T(32865) if missing else T(32864)
            if self._background:
                try:
                    self._background.close()
                except RuntimeError:
                    pass

    def _run(self):
        data = partners.manifest()
        wanted = [a for a in data.get('addons', []) if a.get('group') in self.groups]
        webos = kodi.webos()
        skipped = [a for a in wanted if not partners.fits_device(a, self.language, webos)]
        wanted = [a for a in wanted if partners.fits_device(a, self.language, webos)]
        if webos and any(a.get('when') == 'not_webos' for a in skipped):
            names = ', '.join(a['name'] for a in skipped if a.get('when') == 'not_webos')
            kodi.log('TV LG : pas encore pour cet appareil, non installé : %s' % names)
            self.report.append(T(33457) % names)
        repos = dict((r['id'], r) for r in data.get('repositories', []))
        for addon in wanted:
            self._step(addon['id'], addon['name'])
        for addon in skipped:
            if addon.get('when') == 'not_webos':
                # Dit sur l'écran d'installation (la liste report n'est affichée nulle part).
                self._step(addon['id'], addon['name'], state='skip', note=T(33468))
        self._step('config', T(32862))
        self._step('catalog', T(32944))
        monitor = kodi.monitor()

        self._progress(T(32866), 3)
        todo = [a for a in wanted if not partners.installed(a['id'])]
        # (ce qui vient d'un dépôt tiers pas encore ajouté n'est pas attendu ici)
        available = partners.refresh_available(
            [a['id'] for a in todo if not a.get('repo') or partners.installed(a['repo'])], timeout=40,
            on_wait=lambda s: self._progress('%s %d s' % (T(32866), s)))

        # Dépôts tiers : pour ce qui n'est proposé par aucun dépôt déjà là, et toujours pour vStream
        # (il dépend de repository.vstream, que Kodi refuse d'installer comme simple dépendance).
        needed = []
        for addon in todo:
            repo = addon.get('repo')
            missing = addon['id'] not in available or (addon.get('needs_repo') and not partners.installed(repo))
            if missing and repo in repos and repo not in needed:
                needed.append(repo)
        added = []
        for index, repo_id in enumerate(needed):
            if monitor.abortRequested():
                return
            name = T(32861) % repos[repo_id]['name']
            self.steps.insert(index, {'key': repo_id, 'name': name, 'state': 'run', 'note': ''})
            self._progress(T(32511) % repos[repo_id]['name'], 5 + 5 * index)
            if partners.install_repo(repos[repo_id]):
                self._set(repo_id, 'ok', T(32857))
                added.append(repo_id)
            else:
                self._set(repo_id, 'fail', T(32859))
        if added:
            want = [a['id'] for a in todo if a.get('repo') in added]
            available = partners.refresh_available(
                want, timeout=90, on_wait=lambda s: self._progress('%s %d s' % (T(32513), s)))

        total = max(1, len(wanted))
        for number, addon in enumerate(wanted):
            if monitor.abortRequested():
                return
            key, name = addon['id'], addon['name']
            pct = 15 + 75 * number / total
            if partners.installed(key):
                partners.enable(key)
                self._set(key, 'ok', T(32858))
                continue
            if key not in available:
                available = available | partners.available_ids()       # liste arrivée depuis (connexion lente)
            if key not in available:
                self._set(key, 'fail', T(32859))
                self.report.append(T(32517) % name)
                continue
            self._set(key, 'run', '')
            self._progress(T(32515) % name, pct)

            def waiting(seconds, key=key):
                self._set(key, 'run', T(32856) % seconds)

            if partners.install_addon(key, on_wait=waiting, own_progress=bool(self._background)):
                self.installed_now.append(key)
                self._set(key, 'ok', T(32857))
                self.report.append(T(32516) % name)
            else:
                self._set(key, 'fail', T(32860))
                self.report.append(T(32517) % name)

        self._set('config', 'run', '')
        self._progress(T(32508), 90)
        self.report += configure(self.language)
        self._set('config', 'ok', T(32857))
        self._warm_catalog(monitor)

    def _warm_catalog(self, monitor):
        """Dernière étape : chaque rangée de l'accueil chargée une fois, pour un accueil immédiat."""
        from . import perf
        if not kodi.has_addon(VSTREAM):
            self._set('catalog', 'fail', T(32859))
            return
        self._set('catalog', 'run', '')

        def on_row(number, total):
            self._set('catalog', 'run', '%d/%d' % (number, total))
            self._progress(T(32941) % (number, total), 93 + 6 * number / max(1, total))
        ready = perf.warm_catalog(monitor.abortRequested, on_row=on_row)
        self._set('catalog', 'ok' if ready else 'fail', T(32945) % ready if ready else T(32946))


def install_all(groups, language, progress=None):
    """Compatibilité : installation sans écran (utilisée par d'anciens appels)."""
    job = InstallJob(groups, language)
    job.run()
    return job.report


def configure(language):
    """Réglages croisés : vues vStream, Elementum/Burst, TMDb Helper, sous-titres, cache, démarrage."""
    from . import perf
    report = []
    if kodi.has_addon(VSTREAM):
        vstream_views(quiet=True)
        perf.apply_images()                 # affiches à la taille de l'écran (moins de mémoire)
        perf.vstream_no_upnext()            # pas de question « épisode suivant » de vStream en pleine vidéo
        kodi.set_setting('vstream_seen', perf.vstream_version())
        report.append(T(32518))
    perf.auto_updates()                     # vStream et les autres modules se mettent à jour seuls
    if kodi.has_addon(ELEMENTUM):
        elementum_apply(quiet=True)
        report.append(T(32519) % partners.burst_enable_all(kodi.setting_int('burst_sources', 0)))
    if partners.tmdbhelper_players():
        report.append(T(32520))
    if kodi.has_addon('service.subtitles.a4ksubtitles'):
        _set('subtitles.tv', 'service.subtitles.a4ksubtitles')
        _set('subtitles.movie', 'service.subtitles.a4ksubtitles')
        report.append(T(32521))
    subtitles()
    apply_cache()
    report.append(T(32522) % MEMORY_SIZES[min(2, kodi.setting_int('cache_size', 1))])
    # Pas d'élément « .. » dans les dossiers : la touche Retour suffit.
    _set('filelists.showparentdiritems', False)
    if splash():
        report.append(T(32523))
    report.append(T(32524))
    return report


def subtitles():
    """Sous-titres français (puis anglais) quand l'audio est dans une autre langue.

    Le choix et la recherche en ligne sont faits par Raketa Flow (subs.py) au début de chaque vidéo ;
    la fenêtre de recherche de Kodi garde la liste des résultats pour choisir à la main.
    """
    from . import subs
    follow_subtitle_language()
    _set('subtitles.downloadfirst', False)
    _set('subtitles.pauseonsearch', False)
    subs.configure_a4k()


def splash():
    """Écran de démarrage de Kodi aux couleurs de Raketa Flow."""
    source = os.path.join(kodi.ADDON.getAddonInfo('path'), 'resources', 'media', 'splash.jpg')
    target_dir = xbmcvfs.translatePath('special://home/media/')
    if not os.path.isfile(source):
        return False
    try:
        if not os.path.isdir(target_dir):
            os.makedirs(target_dir, exist_ok=True)
        import shutil
        shutil.copyfile(source, os.path.join(target_dir, 'splash.jpg'))
        return True
    except (IOError, OSError):
        return bool(xbmcvfs.copy(source, os.path.join(target_dir, 'splash.jpg')))


def apply_language(code):
    """Langue de l'interface (Kodi, skin et add-on) et claviers à l'écran."""
    info = LANGUAGES.get(code, LANGUAGES['fr'])
    _set('locale.keyboardlayouts', info['keyboards'])
    kodi.set_setting('ui_language', code)
    if info['addon'] != 'resource.language.en_gb' and not partners.install_addon(info['addon'], timeout=180):
        kodi.notify(T(32525))
        return False
    current = kodi.jsonrpc('Settings.GetSettingValue', {'setting': 'locale.language'}) or {}
    if current.get('value') != info['addon']:
        _set('locale.language', info['addon'])
    return True


def choose_language():
    choice = xbmcgui.Dialog().select(T(32503), ['Français', 'English'])
    if choice >= 0:
        apply_language(('fr', 'en')[choice])


def vstream_views(quiet=False):
    """Demande à vStream d'utiliser les vues du skin (affiches pour films et séries)."""
    if not kodi.has_addon(VSTREAM):
        if not quiet:
            kodi.notify(T(32526))
        return
    from .router import VIEWS
    addon = xbmcaddon.Addon(VSTREAM)
    for key, value in (('active-view', 'true'), ('movies-view', VIEWS['movies']),
                       ('tvshows-view', VIEWS['tvshows']), ('seasons-view', VIEWS['seasons']),
                       ('episodes-view', VIEWS['episodes']), ('default-view', 50)):
        addon.setSetting(key, str(value))
    if not quiet:
        kodi.notify(T(32527))


TORRENT_FOLDER_SAID = 'raketa.torrent.folder'       # Window(Home) : pourquoi le dossier ne sert pas (dit une fois)
# Langue préférée de Raketa Flow (MULTI, VF, VOSTFR, VO) -> langues que Burst met en avant.
BURST_LANGUAGES = ('fr,en', 'fr', 'fr,en', 'all')


def elementum_rules():
    """Réglages d'Elementum et de Burst qui suivent ceux de Raketa Flow (mêmes règles que vStream) :
    {extension: {réglage: valeur}}."""
    auto = 'true' if kodi.setting_bool('autoplay', True) else 'false'
    max_quality = kodi.setting_int('max_quality', 0)        # 0 sans limite, 1 4K, 2 1080p, 3 720p
    min_quality = kodi.setting_int('min_quality', 2)        # 0 toutes, 1 480p, 2 720p, 3 1080p
    lower = kodi.setting_bool('allow_lower', True)
    quality_first = kodi.setting_int('priority', 0) == 1
    sorting = '1' if quality_first else '2'                 # par résolution, sinon équilibré (sources + qualité)
    resolution = '1' if max_quality == 3 else '0'           # 720p d'abord, sinon la meilleure d'abord
    elementum = {
        'choose_stream_auto_movie': auto, 'choose_stream_auto_show': auto, 'choose_stream_auto_search': auto,
        'silent_stream_start': auto,                        # aucune question avant la lecture
        'smart_episode_choose': 'false',                    # épisode suivant : la carte « À suivre » de Raketa
        # Un torrent déjà choisi n'est pas repris en silence (il peut être mort ou faux) : Raketa
        # Flow choisit à chaque fois avec ses règles.
        'use_cache_selection': 'false',
        'sorting_mode_movies': sorting, 'sorting_mode_shows': sorting,
        'resolution_preference_movies': resolution, 'resolution_preference_shows': resolution,
        'providers_source': search_with_burst,
    }
    folder = torrent_folder()
    if folder:
        elementum.update(download_storage='0', download_path=folder)   # fichier : sur la clé USB
        # Fin d'un film : effacé, comme en mémoire. Elementum demandait « Continuer le téléchargement ? », se
        # répondait « oui » 5 s après, et la clé se remplissait. Un choix fait à la main dans Elementum reste.
        elementum.update(keep_downloading=_no_question, keep_files_playing=_no_question,
                         keep_files_finished=_no_question)
    else:
        elementum['download_storage'] = '1'                 # mémoire
    block = 'false' if kodi.setting_bool('block_cam', True) else 'true'
    no_4k = max_quality >= 2
    burst = {
        'filter_cam': block, 'filter_telesync': block, 'filter_screener': block, 'filter_dvdscr': block,
        'filter_workprint': block, 'filter_trailer': 'false', 'filter_240p': 'false',
        'filter_480p': 'true' if lower or min_quality <= 1 else 'false',
        'filter_720p': 'true' if lower or min_quality <= 2 else 'false',
        'filter_1080p': 'false' if max_quality == 3 else 'true',
        'filter_2k': 'false' if no_4k else 'true', 'filter_4k': 'false' if no_4k else 'true',
        'sort_by': '0' if quality_first else '3',           # résolution, sinon équilibré
        'language_priority': BURST_LANGUAGES[min(3, max(0, kodi.setting_int('lang_order', 1)))],
        # Faux films (programmes « .exe », archives) écartés dès la recherche ; les mots que
        # l'utilisateur a déjà mis dans « Bloquer » sont gardés.
        'require_release_type': 'true', 'additional_filters': 'true', 'block': burst_block,
    }
    if kodi.setting_bool('elementum_library', False):
        elementum['local_force_library'] = 'true'           # Android 10+ : son programme ne peut pas tourner
    return {ELEMENTUM: elementum, BURST: burst}


def _no_question(current):
    return '2' if current in ('', '1') else current         # 1 : « demander », sa valeur d'office


def torrent_folder():
    """« Dossier de cache des torrents » s'il peut servir maintenant, sinon '' (cache en mémoire). Elementum refuse
    de démarrer, et ouvre ses réglages avec un message, si ce dossier manque (clé USB retirée ou pas encore
    montée), s'il est protégé, ou s'il est sur le réseau."""
    folder = kodi.setting('torrent_folder').strip()
    if not folder:
        return ''
    path = xbmcvfs.translatePath(folder)
    why = 'dossier réseau' if '://' in path or path.startswith('\\\\') else '' if _writable(path) else 'introuvable ou protégé'
    if kodi.HOME.getProperty(TORRENT_FOLDER_SAID) != why:
        kodi.HOME.setProperty(TORRENT_FOLDER_SAID, why)
        kodi.log('Cache des torrents : %s' % ('dossier %s, la mémoire sert à la place' % why if why else 'dossier de retour'))
        if why == 'dossier réseau':
            kodi.notify(T(33557), ms=8000)
    return '' if why else folder


def _writable(folder):
    test = os.path.join(folder, '.raketa')
    try:
        with open(test, 'w') as handle:
            handle.write('1')
        os.remove(test)
        return True
    except (IOError, OSError):
        return False


def search_with_burst(current):
    """« Rechercher les torrents avec » d'Elementum (0.1.120+) : Burst, celui que Raketa Flow règle
    (sites, langue, qualité, faux fichiers bloqués).

    Depuis la 0.1.122, « Automatique » (0) veut dire « sa propre recherche, sans Burst » : la première
    recherche posait une question à l'écran, puis cherchait sans les réglages de Raketa Flow. Un choix
    fait à la main dans Elementum (sa recherche, ou les deux) est gardé. Sans Burst : « Automatique »."""
    if current not in ('0', '2'):
        return current                                  # réglage inconnu (ancienne version) ou choix de l'utilisateur
    return '2' if kodi.has_addon(BURST) and kodi.addon_enabled(BURST) else '0'


ELEMENTUM_DENIED = re.compile(r'\[plugin\.video\.elementum\].*Unable to start binary.*(?:Errno 13|Permission denied)',
                              re.I)


def elementum_library_if_needed(lines=None):
    """Android 10 et plus (téléphones, box récentes) refusent de lancer le programme d'Elementum
    (« Permission denied ») : Elementum démarre alors en mode bibliothèque, mais seulement après cet
    échec, noté en erreur critique à chaque démarrage. Vu une fois dans le journal de Kodi, Elementum
    est réglé pour démarrer directement en mode bibliothèque. True si c'est fait maintenant."""
    if kodi.setting_bool('elementum_library', False):
        return False
    if lines is None:
        from . import problems
        lines = problems.read_tail(problems.kodi_log_path(), 256 * 1024)
    if not any(ELEMENTUM_DENIED.search(line) for line in lines or ()):
        return False
    kodi.set_setting('elementum_library', 'true')
    kodi.log('Elementum : son programme ne peut pas tourner sur cet appareil (Android 10 ou plus), '
             'il démarrera directement en mode bibliothèque')
    if not kodi.playing():
        apply_elementum_rules()    # écrit tout de suite si Elementum est éveillé, sinon à son réveil
    # (pendant une lecture, souvent un torrent : l'entretien l'écrira une fois la vidéo finie)
    return True


def burst_block(current):
    """Filtre « Bloquer » de Burst : ses mots actuels, plus ceux des faux fichiers."""
    from . import torrents
    words = [w.strip() for w in (current or '').split(',') if w.strip()]
    known = set(w.lower() for w in words)
    words += [w for w in torrents.BURST_BLOCK if w not in known]
    return ', '.join(words)


def apply_elementum_rules():
    """Écrit les règles dans Elementum et Burst s'ils sont là et éveillés. Seuls les réglages qui ont
    changé sont réécrits (Elementum relit sa configuration à chaque écriture). Renvoie le nombre de
    réglages modifiés."""
    changed = 0
    for addon_id, values in elementum_rules().items():
        if not kodi.has_addon(addon_id) or not kodi.addon_enabled(addon_id):
            continue
        try:
            addon = xbmcaddon.Addon(addon_id)
        except RuntimeError:
            continue
        for key, value in values.items():
            current = addon.getSetting(key)
            if callable(value):
                value = value(current)
            if current != value:
                addon.setSetting(key, value)
                changed += 1
    if changed:
        kodi.log('Elementum / Burst : %d réglages remis aux règles de Raketa Flow' % changed)
    return changed


def subtitle_list_once():
    """L'assistant des versions 2.0 à 2.3 réglait Kodi pour prendre le premier sous-titre trouvé : « Chercher des
    sous-titres » se refermait sans montrer la liste. Corrigé une fois sur ces box."""
    if kodi.setting_bool('subtitle_list_done', False):
        return False
    _set('subtitles.downloadfirst', False)
    kodi.set_setting('subtitle_list_done', 'true')
    return True


def french_first_once():
    """« Français d'abord » devient l'ordre d'office. Les box qui avaient encore l'ancien (MULTI, puis
    VF) y passent une fois ; un autre choix (VOSTFR ou VO d'abord) reste, et on peut revenir à MULTI."""
    if kodi.setting_bool('french_first_done', False):
        return False
    changed = kodi.setting_int('lang_order', 1) == 0
    if changed:
        kodi.set_setting('lang_order', '1')
        kodi.log('Langue préférée : VF, puis MULTI, puis VOSTFR')
    kodi.set_setting('french_first_done', 'true')
    return changed


AUDIO_LANGUAGE = 'locale.audiolanguage'
SUBTITLE_LANGUAGE = 'locale.subtitlelanguage'
KODI_AUDIO_DEFAULTS = ('original', 'mediadefault', 'default', '')


def follow_audio_language():
    """Piste son lancée d'office par Kodi dans un fichier à plusieurs langues : le français quand il
    est voulu en premier (VF ou MULTI), sinon la version originale. Un choix fait à la main dans les
    réglages de Kodi reste."""
    wanted = 'French' if kodi.setting_int('lang_order', 1) in (0, 1) else 'original'
    applied = kodi.setting('audio_lang_applied')
    if applied == wanted or kodi.HOME.getProperty('raketa.voice'):
        return False                       # (Kodi a en ce moment la langue choisie pour un titre : voices.py)
    current = (kodi.jsonrpc('Settings.GetSettingValue', {'setting': AUDIO_LANGUAGE}) or {}).get('value')
    if current is None:
        return False                       # Kodi pas prêt : au prochain passage
    changed = False
    if current != wanted and (current == applied or current in KODI_AUDIO_DEFAULTS):
        changed = kodi.jsonrpc('Settings.SetSettingValue', {'setting': AUDIO_LANGUAGE, 'value': wanted}) is not None
        if not changed:
            return False
        kodi.log('Langue du son dans Kodi : %s' % wanted)
    kodi.set_setting('audio_lang_applied', wanted)
    return changed


def follow_subtitle_language():
    """Kodi suit « Langues des sous-titres » : la piste qu'il prend d'office et les langues de sa
    fenêtre de recherche (français puis anglais, même avec des menus en anglais)."""
    from . import subs
    names = [subs.english_name(code) for code in subs.languages()]
    applied = kodi.setting('subs_lang_applied')
    if applied == names[0]:
        return False
    current = (kodi.jsonrpc('Settings.GetSettingValue', {'setting': SUBTITLE_LANGUAGE}) or {}).get('value')
    if current is None:
        return False                       # Kodi pas prêt : au prochain passage
    if current in (applied, 'default', 'original', '') and _set(SUBTITLE_LANGUAGE, names[0]) is None:
        return False
    listed = (kodi.jsonrpc('Settings.GetSettingValue', {'setting': 'subtitles.languages'}) or {}).get('value')
    if sorted(listed or ['English']) in (['English'], ['English', 'French']):       # (une autre liste reste)
        _set('subtitles.languages', names)
    kodi.set_setting('subs_lang_applied', names[0])
    kodi.log('Sous-titres : %s puis %s' % tuple(names))
    return True


def follow_trakt_rating():
    """Fenêtre « Qu'en avez-vous pensé ? » de l'extension Trakt : elle prend tout l'écran à la fin de
    chaque vidéo et oblige à noter. Coupée par Raketa Flow (réglage « Demander une note Trakt… »).
    Écrit seulement quand le choix change : un réglage fait à la main dans Trakt reste."""
    wanted = 'true' if kodi.setting_bool('trakt_rating', False) else 'false'
    if kodi.setting('trakt_rating_applied') == wanted or not kodi.has_addon(TRAKT) \
            or not kodi.addon_enabled(TRAKT):
        return False
    try:
        addon = xbmcaddon.Addon(TRAKT)
        for key in ('rate_movie', 'rate_episode'):
            if addon.getSetting(key) != wanted:
                addon.setSetting(key, wanted)
    except RuntimeError:
        return False
    kodi.set_setting('trakt_rating_applied', wanted)
    kodi.log('Trakt : note demandée après une vidéo = %s' % wanted)
    return True


def follow_burst_option():
    """« Sources torrent de Burst » changé : appliqué sans attendre le bouton « Appliquer »."""
    wanted = str(kodi.setting_int('burst_sources', 0))
    if kodi.setting('burst_applied') == wanted or not kodi.has_addon(partners.BURST) \
            or not kodi.addon_enabled(partners.BURST):
        return False
    partners.burst_enable_all(int(wanted))
    kodi.set_setting('burst_applied', wanted)
    return True


def elementum_apply(quiet=False):
    """Lecture automatique de la meilleure source torrent, mêmes règles que pour vStream."""
    if not kodi.has_addon(ELEMENTUM):
        if not quiet:
            kodi.notify(T(32528))
        return
    if not kodi.addon_enabled(ELEMENTUM):      # endormi (petite box) : réglages lisibles une fois réveillé
        kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': True})
        kodi.HOME.setProperty('raketa.elementum.used', str(int(time.time())))
    apply_elementum_rules()
    count = partners.burst_enable_all(kodi.setting_int('burst_sources', 0))
    if kodi.addon_enabled(partners.BURST):       # (éteinte à la main : à refaire quand elle sera rallumée)
        kodi.set_setting('burst_applied', str(kodi.setting_int('burst_sources', 0)))
    partners.tmdbhelper_players()
    if not quiet:
        kodi.notify(T(32529) % count)


def apply_cache():
    """Mémoire tampon : remplie 10× plus vite que la lecture, sans saturer une box à 1-2 Go."""
    size = MEMORY_SIZES[min(2, max(0, kodi.setting_int('cache_size', 1)))]
    _set('filecache.memorysize', size)
    _set('filecache.readfactor', READ_FACTOR if kodi.setting_bool('fast_cache', True) else 400)
    _set('filecache.chunksize', 131072)


# --- « Playback failed » de Kodi -----------------------------------------------------------------
# Kodi joue un titre cliqué sur une affiche par sa file de lecture. Quand l'extension répond « rien à
# lire » (recherche annulée, aucune source, torrent abandonné par Elementum) plus de 20 s après le clic,
# cette file affiche « Playback failed » (code de Kodi 21 : PlayListPlayer::Play, playlisttimeout = 20 s,
# compteur d'échecs remis à zéro seulement par une lecture réussie). Une recherche vStream puis
# Elementum dure souvent plus de 20 s : le message tombait par-dessus l'écran de Raketa Flow. Ces deux
# réglages avancés de Kodi le suppriment (le reste de la file de lecture fonctionne comme avant).
# Kodi ne les lit qu'au démarrage : actifs après le prochain lancement de Kodi.
ADVANCED_FILE = 'special://masterprofile/advancedsettings.xml'
QUIET_PLAYBACK = (('playlistretries', '-1'), ('playlisttimeout', '0'))
# À la fin de chaque vidéo, Kodi demande à son serveur la date du fichier, jusqu'à trois fois et tout l'écran
# figé : 20 s à chaque fois s'il ne répond plus (Kodi 21, CVideoDatabase::GetDateAdded). 0 : la date du jour,
# sans rien demander. Une valeur déjà choisie par l'utilisateur est gardée.
NO_DATE_ASKED = ('videolibrary', 'dateadded', '0')
QUIET_WRITTEN = 'raketa.quietfail.written'     # écrit pendant cette session de Kodi (pas encore lu)


def quiet_advanced(text):
    """Contenu d'advancedsettings.xml avec QUIET_PLAYBACK et NO_DATE_ASKED. Rien d'autre ne change
    (commentaires et réglages de l'utilisateur gardés tels quels). None : fichier illisible ou qui
    n'est pas un advancedsettings de Kodi (on n'y touche pas)."""
    import re
    import xml.etree.ElementTree as ET
    group, name, zero = NO_DATE_ASKED
    asked = '<%s>%s</%s>' % (name, zero, name)
    if not (text or '').strip():
        lines = ['<advancedsettings version="1.0">',
                 '  <!-- Raketa Flow : pas de « Playback failed » quand une extension ne trouve rien, et rien',
                 '       n\'est redemandé au serveur d\'une vidéo finie -->']
        lines += ['  <%s>%s</%s>' % (tag, value, tag) for tag, value in QUIET_PLAYBACK]
        lines.append('  <%s>%s</%s>' % (group, asked, group))
        return '\n'.join(lines + ['</advancedsettings>', ''])
    try:
        root = ET.fromstring(text.encode('utf-8'))
    except (ET.ParseError, ValueError):
        return None
    if root.tag != 'advancedsettings':
        return None
    out = text
    for tag, value in QUIET_PLAYBACK:
        child = root.find(tag)
        if child is not None:
            if (child.text or '').strip() == value:
                continue
            out, count = re.subn(r'<%s(\s[^>]*)?>[^<]*</%s>' % (tag, tag), '<%s>%s</%s>' % (tag, value, tag),
                                 out, count=1)
            if not count:
                return None
        else:
            end = out.rfind('</advancedsettings>')
            if end < 0:
                return None
            out = out[:end] + '  <%s>%s</%s>\n' % (tag, value, tag) + out[end:]
    try:
        check = ET.fromstring(out.encode('utf-8'))
    except (ET.ParseError, ValueError):
        return None
    if any((check.findtext(tag) or '').strip() != value for tag, value in QUIET_PLAYBACK):
        return None
    if root.find('%s/%s' % (group, name)) is not None:
        return out
    if root.find(group) is None:
        end = out.rfind('</advancedsettings>')
        asked = out[:end] + '  <%s>%s</%s>\n' % (group, asked, group) + out[end:]
    else:
        asked = re.sub(r'<%s(\s[^>]*?)?(/?)>' % group, lambda tag: '<%s%s>%s%s' % (
            group, tag.group(1) or '', asked, '</%s>' % group if tag.group(2) else ''), out, count=1)
    try:
        done = (ET.fromstring(asked.encode('utf-8')).findtext('%s/%s' % (group, name)) or '').strip() == zero
    except (ET.ParseError, ValueError):
        done = False
    return asked if done else out                # (écriture inattendue : le reste d'abord)


def ensure_quiet_playback(path=None):
    """Appelé par le service à chaque démarrage. 'active' : Kodi a lu les réglages à son lancement ;
    'written' : ils viennent d'être posés (actifs au prochain lancement de Kodi) ; 'skipped' : fichier
    de l'utilisateur illisible, laissé tel quel."""
    path = path or xbmcvfs.translatePath(ADVANCED_FILE)
    try:
        with open(path, encoding='utf-8') as handle:
            text = handle.read()
    except FileNotFoundError:
        text = ''
    except (IOError, OSError, UnicodeDecodeError) as error:
        kodi.log('advancedsettings.xml illisible (%s) : laissé tel quel' % error, xbmc.LOGWARNING)
        return 'skipped'
    wanted = quiet_advanced(text)
    if wanted is None:
        kodi.log('advancedsettings.xml n\'est pas un fichier de Kodi valide : laissé tel quel', xbmc.LOGWARNING)
        return 'skipped'
    if wanted == text:
        return 'written' if kodi.HOME.getProperty(QUIET_WRITTEN) else 'active'
    temp = path + '.raketa.tmp'
    try:
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        with open(temp, 'w', encoding='utf-8') as handle:
            handle.write(wanted)
        os.replace(temp, path)
    except (IOError, OSError) as error:
        kodi.log('advancedsettings.xml : écriture impossible (%s)' % error, xbmc.LOGWARNING)
        return 'skipped'
    kodi.HOME.setProperty(QUIET_WRITTEN, '1')
    kodi.log('advancedsettings.xml : plus de « Playback failed » quand une recherche ne trouve rien, ni de '
             'demande au serveur d\'une vidéo finie (actif au prochain lancement de Kodi)')
    return 'written'


def first_run_check():
    """Appelé par le service : propose l'assistant tant qu'il n'a jamais été lancé, ou reprend une
    installation coupée."""
    if kodi.setting_bool('setup_done', False):
        if unfinished() and not installing():
            xbmc.executebuiltin('RunPlugin(plugin://%s/?a=setup&resume=1)' % kodi.ADDON_ID)
        return
    xbmc.executebuiltin('RunPlugin(plugin://%s/?a=setup&first=1)' % kodi.ADDON_ID)
