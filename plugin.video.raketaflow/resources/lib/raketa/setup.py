# -*- coding: utf-8 -*-
"""Assistant d'installation et réglages des add-ons partenaires (vStream, Elementum, Burst)."""
import xbmc
import xbmcaddon
import xbmcgui

from . import kodi, router

VSTREAM = 'plugin.video.vstream'
ELEMENTUM = 'plugin.video.elementum'
BURST = 'script.elementum.burst'
VSTREAM_REPO = 'https://kodi-vstream.github.io/repo/'
ELEMENTUM_REPO = 'https://elementum.surge.sh/'
MEMORY_SIZES = (32, 64, 128)


def _install(addon_id, label):
    if kodi.has_addon(addon_id):
        return True
    xbmc.executebuiltin('InstallAddon(%s)' % addon_id, True)
    for _ in range(40):
        if kodi.has_addon(addon_id):
            return True
        xbmc.sleep(250)
    return False


def setup():
    dialog = xbmcgui.Dialog()
    if not dialog.yesno(kodi.NAME, 'Bienvenue ![CR]L’assistant va installer et régler ce qu’il faut : vStream, '
                        'la TV (IPTV Simple), Elementum + Burst et la mémoire de lecture.[CR]On commence ?'):
        return
    report = []

    if _install(VSTREAM, 'vStream'):
        vstream_views(quiet=True)
        report.append('vStream : prêt')
    else:
        report.append('vStream : à installer depuis son dépôt (source %s)' % VSTREAM_REPO)

    report.append('TV (IPTV Simple) : %s' % ('prête' if _install('pvr.iptvsimple', 'IPTV Simple')
                                             else 'non installée'))

    if dialog.yesno(kodi.NAME, 'Installer Elementum + Burst pour lire Trakt en torrent ?[CR]'
                    '(il faut le dépôt Elementum : %s)' % ELEMENTUM_REPO):
        ok = _install(ELEMENTUM, 'Elementum') and _install(BURST, 'Burst')
        if ok:
            elementum_apply(quiet=True)
        report.append('Elementum + Burst : %s' % ('prêts' if ok else 'dépôt Elementum manquant'))

    if _install('script.trakt', 'Trakt'):
        report.append('Trakt : installé (connecte ton compte dans ses réglages)')

    apply_cache()
    # Pas d'élément « .. » dans les dossiers : la touche Retour suffit, comme sur Netflix.
    kodi.jsonrpc('Settings.SetSettingValue', {'setting': 'filelists.showparentdiritems', 'value': False})
    report.append('Mémoire de lecture : %d Mo' % MEMORY_SIZES[min(2, kodi.setting_int('cache_size', 1))])

    if dialog.yesno(kodi.NAME, 'Ajouter maintenant tes listes de chaînes TV (jusqu’à 6) ?'):
        xbmc.executebuiltin('Addon.OpenSettings(%s)' % kodi.ADDON_ID)
        report.append('TV : renseigne tes listes, puis « Analyser les chaînes »')

    kodi.ADDON.setSetting('setup_done', 'true')
    dialog.textviewer('Raketa Flow est prêt', '\n'.join('• ' + line for line in report))
    if xbmc.getSkinDir() != 'skin.raketaflow' and kodi.has_addon('skin.raketaflow'):
        if dialog.yesno(kodi.NAME, 'Passer à l’apparence Raketa Flow maintenant ?'):
            kodi.jsonrpc('Settings.SetSettingValue', {'setting': 'lookandfeel.skin', 'value': 'skin.raketaflow'})


def vstream_views(quiet=False):
    """Demande à vStream d'utiliser les vues du skin (affiches pour films et séries)."""
    if not kodi.has_addon(VSTREAM):
        if not quiet:
            kodi.notify('vStream n’est pas installé.')
        return
    addon = xbmcaddon.Addon(VSTREAM)
    for key, value in (('active-view', 'true'), ('movies-view', router.VIEWS['movies']),
                       ('tvshows-view', router.VIEWS['tvshows']), ('seasons-view', router.VIEWS['seasons']),
                       ('episodes-view', router.VIEWS['episodes']), ('default-view', 50)):
        addon.setSetting(key, str(value))
    if not quiet:
        kodi.notify('vStream suit maintenant les vues Raketa Flow.')


def elementum_apply(quiet=False):
    """Lecture automatique de la meilleure source torrent, mêmes règles que pour vStream."""
    if not kodi.has_addon(ELEMENTUM):
        if not quiet:
            kodi.notify('Elementum n’est pas installé.')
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
    if not quiet:
        kodi.notify('Elementum et Burst réglés.')


def apply_cache():
    """Mémoire tampon de Kodi : assez pour éviter les coupures, sans saturer une box à 2 Go."""
    size = MEMORY_SIZES[min(2, max(0, kodi.setting_int('cache_size', 1)))]
    kodi.jsonrpc('Settings.SetSettingValue', {'setting': 'filecache.memorysize', 'value': size})
    kodi.jsonrpc('Settings.SetSettingValue', {'setting': 'filecache.readfactor', 'value': 400})
