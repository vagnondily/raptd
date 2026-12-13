# -*- coding: utf-8 -*-
"""Assistant d'installation : au premier lancement, installe et règle tout ce qu'il faut.

vStream (catalogue), la TV (IPTV Simple + InputStream), les sous-titres, et au choix les
extras (YouTube, Catch-up TV & More, Trakt) et la partie torrent (Elementum + Burst +
TMDb Helper). Puis la langue, le clavier, la mémoire de lecture et l'écran de démarrage.
"""
import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import kodi, partners
from .kodi import T

VSTREAM = 'plugin.video.vstream'
ELEMENTUM = 'plugin.video.elementum'
BURST = 'script.elementum.burst'
MEMORY_SIZES = (32, 64, 128)
READ_FACTOR = 1000               # remplissage du tampon 10× plus vite que la lecture
LANGUAGES = {
    'fr': {'addon': 'resource.language.fr_fr', 'keyboards': ['French AZERTY', 'English QWERTY'],
           'subtitles': ['French', 'English']},
    'en': {'addon': 'resource.language.en_gb', 'keyboards': ['English QWERTY', 'French AZERTY'],
           'subtitles': ['English', 'French']},
}
GROUPS = ('core', 'plus', 'torrent')


def _set(setting, value):
    return kodi.jsonrpc('Settings.SetSettingValue', {'setting': setting, 'value': value})


def setup(first=False):
    dialog = xbmcgui.Dialog()
    if not dialog.yesno(T(32500), T(32501), nolabel=T(32314), yeslabel=T(32502)):
        if first:
            kodi.ADDON.setSetting('setup_done', 'true')     # on ne redemande pas à chaque démarrage
        return
    language = dialog.select(T(32503), ['Français', 'English'])
    language = 'en' if language == 1 else 'fr'
    choices = [T(32504), T(32505)]
    picked = dialog.multiselect(T(32506), choices, preselect=[0, 1])
    if picked is None:
        return
    groups = ['core'] + [('plus', 'torrent')[i] for i in picked]

    progress = xbmcgui.DialogProgress()
    progress.create(T(32500), T(32507))
    report = []
    try:
        report += install_all(groups, language, progress)
        if not progress.iscanceled():
            progress.update(92, T(32508))
            report += configure(language)
    finally:
        progress.close()
    kodi.ADDON.setSetting('setup_done', 'true')
    kodi.ADDON.setSetting('ui_language', language)
    dialog.textviewer(T(32509), '\n'.join('• ' + line for line in report))
    if xbmc.getSkinDir() != 'skin.raketaflow' and kodi.has_addon('skin.raketaflow'):
        if dialog.yesno(kodi.NAME, T(32510)):
            _set('lookandfeel.skin', 'skin.raketaflow')
    apply_language(language)          # en dernier : Kodi recharge l'interface


def install_all(groups, language, progress):
    data = partners.manifest()
    wanted = [a for a in data.get('addons', []) if a.get('group') in groups]
    wanted = [a for a in wanted if a.get('when') != 'lang_fr' or language == 'fr']
    repos_needed = set(a['repo'] for a in wanted if a.get('repo'))
    report = []
    steps = len(repos_needed) + len(wanted) + 1
    step = 0
    for repo in data.get('repositories', []):
        if repo['id'] not in repos_needed or progress.iscanceled():
            continue
        step += 1
        progress.update(int(90 * step / steps), T(32511) % repo['name'])
        if not partners.install_repo(repo):
            report.append(T(32512) % repo['name'])
    progress.update(int(90 * step / steps), T(32513))
    xbmc.executebuiltin('UpdateAddonRepos', True)
    xbmc.Monitor().waitForAbort(8)
    for addon in wanted:
        if progress.iscanceled():
            report.append(T(32514))
            break
        step += 1
        progress.update(int(90 * step / steps), T(32515) % addon['name'])
        ok = partners.install_addon(addon['id'])
        report.append((T(32516) if ok else T(32517)) % addon['name'])
    return report


def configure(language):
    """Réglages croisés : vues vStream, Elementum/Burst, TMDb Helper, sous-titres, cache, démarrage."""
    report = []
    if kodi.has_addon(VSTREAM):
        vstream_views(quiet=True)
        report.append(T(32518))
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
    # Pas d'élément « .. » dans les dossiers : la touche Retour suffit, comme sur Netflix.
    _set('filelists.showparentdiritems', False)
    if splash():
        report.append(T(32523))
    report.append(T(32524))
    return report


def subtitles():
    """Sous-titres dans la langue de l'interface quand l'audio est dans une autre langue."""
    _set('locale.subtitlelanguage', 'default')
    _set('subtitles.downloadfirst', kodi.setting_bool('subs_auto', True))
    _set('subtitles.pauseonsearch', False)


def splash():
    """Écran de démarrage de Kodi aux couleurs de Raketa Flow."""
    source = os.path.join(kodi.ADDON.getAddonInfo('path'), 'resources', 'media', 'splash.jpg')
    target_dir = xbmcvfs.translatePath('special://home/media/')
    if not os.path.isfile(source):
        return False
    try:
        if not os.path.isdir(target_dir):
            os.makedirs(target_dir)
        import shutil
        shutil.copyfile(source, os.path.join(target_dir, 'splash.jpg'))
        return True
    except (IOError, OSError):
        return bool(xbmcvfs.copy(source, os.path.join(target_dir, 'splash.jpg')))


def apply_language(code):
    """Langue de l'interface (Kodi, skin et add-on) et claviers à l'écran."""
    info = LANGUAGES.get(code, LANGUAGES['fr'])
    _set('locale.keyboardlayouts', info['keyboards'])
    _set('subtitles.languages', info['subtitles'])
    kodi.ADDON.setSetting('ui_language', code)
    if info['addon'] != 'resource.language.en_gb' and not partners.install_addon(info['addon'], timeout=120):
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


def elementum_apply(quiet=False):
    """Lecture automatique de la meilleure source torrent, mêmes règles que pour vStream."""
    if not kodi.has_addon(ELEMENTUM):
        if not quiet:
            kodi.notify(T(32528))
        return
    auto = 'true' if kodi.setting_bool('autoplay', True) else 'false'
    elementum = xbmcaddon.Addon(ELEMENTUM)
    for key in ('choose_stream_auto_movie', 'choose_stream_auto_show', 'choose_stream_auto_search'):
        elementum.setSetting(key, auto)
    folder = kodi.setting('torrent_folder').strip()
    if folder:
        elementum.setSetting('download_storage', '0')      # fichier : sur la clé USB
        elementum.setSetting('download_path', folder)
    else:
        elementum.setSetting('download_storage', '1')      # mémoire
    if kodi.has_addon(BURST):
        burst = xbmcaddon.Addon(BURST)
        block = 'false' if kodi.setting_bool('block_cam', True) else 'true'
        for key in ('filter_cam', 'filter_telesync', 'filter_screener', 'filter_dvdscr', 'filter_workprint'):
            burst.setSetting(key, block)
        min_quality = kodi.setting_int('min_quality', 2)
        lower = kodi.setting_bool('allow_lower', True)
        burst.setSetting('filter_240p', 'false')
        burst.setSetting('filter_480p', 'true' if lower or min_quality <= 1 else 'false')
        burst.setSetting('filter_720p', 'true' if lower or min_quality <= 2 else 'false')
        max_quality = kodi.setting_int('max_quality', 0)
        burst.setSetting('filter_4k', 'false' if max_quality >= 2 else 'true')
        burst.setSetting('filter_1080p', 'false' if max_quality == 3 else 'true')
        burst.setSetting('sort_by', '0' if kodi.setting_int('priority', 0) == 1 else '3')
    count = partners.burst_enable_all(kodi.setting_int('burst_sources', 0))
    partners.tmdbhelper_players()
    if not quiet:
        kodi.notify(T(32529) % count)


def apply_cache():
    """Mémoire tampon : remplie 10× plus vite que la lecture, sans saturer une box à 1-2 Go."""
    size = MEMORY_SIZES[min(2, max(0, kodi.setting_int('cache_size', 1)))]
    _set('filecache.memorysize', size)
    _set('filecache.readfactor', READ_FACTOR if kodi.setting_bool('fast_cache', True) else 400)
    _set('filecache.chunksize', 131072)


def first_run_check():
    """Appelé par le service : propose l'assistant tant qu'il n'a jamais été lancé."""
    if kodi.setting_bool('setup_done', False):
        return
    xbmc.executebuiltin('RunPlugin(plugin://%s/?a=setup&first=1)' % kodi.ADDON_ID)
