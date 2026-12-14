# -*- coding: utf-8 -*-
"""Petites aides autour de l'API Kodi."""
import json
import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ADDON_ID = 'plugin.video.raketaflow'
ADDON = xbmcaddon.Addon(ADDON_ID)
NAME = 'Raketa Flow'
ICON = ADDON.getAddonInfo('icon')
HOME = xbmcgui.Window(10000)
PROFILE = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))


def set_setting(key, value):
    """Écrit un réglage de Raketa Flow sans écraser ceux que l'utilisateur vient de changer.

    Chaque objet Addon garde sa propre copie des réglages et l'écrit en entier : le service,
    démarré avant un changement fait dans la fenêtre des réglages, remettrait les anciennes
    valeurs. On repart donc d'une copie fraîche, relue sur le disque."""
    global ADDON
    fresh = xbmcaddon.Addon(ADDON_ID)
    fresh.setSetting(key, value)
    ADDON = fresh


def reload_settings():
    """Relit les réglages (le service tourne longtemps : sinon il garde les anciennes valeurs)."""
    global ADDON
    ADDON = xbmcaddon.Addon(ADDON_ID)


def settings_monitor():
    """Moniteur du service : relit les réglages dès que l'utilisateur les enregistre."""
    class SettingsMonitor(xbmc.Monitor):
        def onSettingsChanged(self):
            reload_settings()
    return SettingsMonitor()


def log(message, level=xbmc.LOGINFO):
    xbmc.log('[%s] %s' % (ADDON_ID, message), level)


def setting(key, default=''):
    value = ADDON.getSetting(key)
    return value if value != '' else default


def setting_bool(key, default=False):
    value = ADDON.getSetting(key)
    return default if value == '' else value == 'true'


def setting_int(key, default=0):
    try:
        return int(float(ADDON.getSetting(key)))
    except (TypeError, ValueError):
        return default


def lang(string_id):
    return ADDON.getLocalizedString(string_id)


T = lang          # T(32300) : texte traduit dans la langue de Kodi


def notify(message, heading=NAME, ms=3000, icon=None):
    xbmcgui.Dialog().notification(heading, message, icon or ICON, ms, False)


def browsing_rows():
    """La télécommande est dans une rangée de l'accueil : la recharger maintenant la ramènerait au
    début (on attend qu'elle en sorte)."""
    return xbmc.getCondVisibility('Window.IsActive(Home) + !Control.HasFocus(9000) + !Control.HasFocus(7000)')


def set_activity(text=''):
    """Pastille « ça travaille » du skin (bas à droite) pendant un travail de fond."""
    if text:
        HOME.setProperty('raketa.activity', text)
    else:
        HOME.clearProperty('raketa.activity')


def profile_path(*parts):
    path = os.path.join(PROFILE, *parts)
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    return path


def user_path(name):
    """Fichier propre au profil actif (« Qui regarde ? ») : reprises, listes, recherches, favoris TV.

    Le premier profil garde les fichiers d'origine : rien ne change pour qui n'a qu'un profil."""
    active = HOME.getProperty('raketa.profile.id') or setting('profile_id', '') or 'main'
    if active == 'main' or not active.replace('_', '').isalnum():
        return profile_path(name)
    return profile_path('profiles', active, name)


def jsonrpc(method, params=None):
    request = {'jsonrpc': '2.0', 'id': 1, 'method': method}
    if params is not None:
        request['params'] = params
    response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    if 'error' in response:
        log('JSON-RPC %s : %s' % (method, response['error']), xbmc.LOGWARNING)
        return None
    return response.get('result')


def has_addon(addon_id):
    return xbmc.getCondVisibility('System.HasAddon(%s)' % addon_id)


def addon_enabled(addon_id):
    result = jsonrpc('Addons.GetAddonDetails', {'addonid': addon_id, 'properties': ['enabled']})
    return bool(result and result.get('addon', {}).get('enabled'))


DIRECTORY_PROPERTIES = ['title', 'year', 'art', 'plot', 'genre', 'rating', 'season', 'episode',
                        'showtitle', 'runtime', 'thumbnail']


def list_directory(path):
    """Contenu d'un dossier (y compris plugin://) sous forme de dicts simples."""
    result = jsonrpc('Files.GetDirectory', {'directory': path, 'media': 'files',
                                            'properties': DIRECTORY_PROPERTIES}) or {}
    items = []
    for entry in result.get('files') or []:
        items.append({
            'label': entry.get('label', ''),
            'path': entry.get('file', ''),
            'folder': entry.get('filetype') == 'directory',
            'title': entry.get('title') or '',
            'year': entry.get('year') or 0,
            'plot': entry.get('plot') or '',
            'genre': entry.get('genre') or [],
            'rating': entry.get('rating') or 0,
            'season': entry.get('season', -1),
            'episode': entry.get('episode', -1),
            'showtitle': entry.get('showtitle') or '',
            'runtime': entry.get('runtime') or 0,
            'art': entry.get('art') or {},
        })
    return items


def set_info(listitem, info):
    """Renseigne les métadonnées vidéo, avec l'API Kodi 20+ si elle existe."""
    try:
        tag = listitem.getVideoInfoTag()
    except AttributeError:
        listitem.setInfo('video', dict((k, v) for k, v in info.items() if v))
        return
    setters = {
        'title': tag.setTitle, 'plot': tag.setPlot, 'year': tag.setYear, 'mediatype': tag.setMediaType,
        'tvshowtitle': tag.setTvShowTitle, 'season': tag.setSeason, 'episode': tag.setEpisode,
        'rating': tag.setRating, 'duration': tag.setDuration,
    }
    for key, value in info.items():
        if key in setters and value not in (None, '', -1):
            try:
                setters[key](value)
            except (TypeError, ValueError):
                pass
    if info.get('genre'):
        tag.setGenres(info['genre'] if isinstance(info['genre'], list) else [info['genre']])
    ids = dict((name, str(info[name])) for name in ('tmdb', 'imdb') if info.get(name))
    if ids:
        # IMDb d'abord : c'est ce que lisent les extensions de sous-titres (VideoPlayer.IMDBNumber).
        tag.setUniqueIDs(ids, 'imdb' if 'imdb' in ids else 'tmdb')
