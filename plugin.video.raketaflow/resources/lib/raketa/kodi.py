# -*- coding: utf-8 -*-
"""Petites aides autour de l'API Kodi."""
import json
import os
import threading
import time
from urllib.parse import unquote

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


# Réglages écrits par ce processus pendant que la fenêtre des réglages était ouverte. Kodi ne les
# donne alors qu'à cette fenêtre (rien sur le disque avant sa fermeture) : sans cette copie, une
# action lancée depuis les réglages (relier la box, compte premium…) ne relit pas ce qu'elle vient
# d'écrire. Ils sont aussi notés dans PENDING : le service les remet si la fenêtre est annulée.
_WRITTEN = {}
PENDING = 'settings-pending.json'
_closed_since = [None]


def settings_window_open():
    return bool(xbmc.getCondVisibility('Window.IsActive(addonsettings)'))


def get_setting(key):
    """Valeur brute d'un réglage de Raketa Flow ('' si vide)."""
    if key in _WRITTEN:
        return _WRITTEN[key]
    value = ADDON.getSetting(key)
    if os.path.exists(_pending_path()):
        # Écrit par un bouton de la fenêtre des réglages, encore ouverte : chaque appui est un autre
        # processus, qui relisait l'ancienne valeur sur le disque (« Premiumize — non connecté »).
        entry = _read_pending().get(key)
        if isinstance(entry, dict) and 'new' in entry and value == (entry.get('old') or ''):
            return entry['new']
    return value


def set_setting(key, value, secret=False):
    """Écrit un réglage de Raketa Flow sans écraser ceux que l'utilisateur vient de changer.

    Chaque objet Addon garde sa propre copie des réglages et l'écrit en entier : le service,
    démarré avant un changement fait dans la fenêtre des réglages, remettrait les anciennes
    valeurs. On repart donc d'une copie fraîche, relue sur le disque.

    secret : accès GitHub, code et clé du partage. Jamais écrits en clair dans le fichier des
    réglages en attente : seulement leur empreinte ; la valeur est reprise de la copie de secours
    du partage (sync/link.json) quand la fenêtre des réglages a été annulée."""
    global ADDON
    value = '' if value is None else value
    fresh = xbmcaddon.Addon(ADDON_ID)
    if settings_window_open():
        _note_pending(key, fresh.getSetting(key), value, secret)
        _WRITTEN[key] = value
    else:
        _WRITTEN.pop(key, None)
    fresh.setSetting(key, value)
    ADDON = fresh


def _pending_path():
    return os.path.join(PROFILE, PENDING)


def _read_pending():
    try:
        with open(_pending_path(), encoding='utf-8') as handle:
            pending = json.load(handle)
    except (OSError, ValueError):
        return {}
    return pending if isinstance(pending, dict) else {}


def _fingerprint(value):
    import hashlib
    return hashlib.sha256(('raketa-pending:' + (value or '')).encode('utf-8')).hexdigest()[:24]


def _note_pending(key, old, new, secret=False):
    path = _pending_path()
    pending = _read_pending()
    if secret:
        entry = pending.get(key) if isinstance(pending.get(key), dict) else {'old_fp': _fingerprint(old)}
        entry.pop('old', None)
        entry.pop('new', None)
        entry['secret'] = True
        entry['new_fp'] = _fingerprint(new)
        entry['clear'] = not new
    else:
        entry = pending.get(key) if isinstance(pending.get(key), dict) else {'old': old}
        entry['new'] = new
    pending[key] = entry
    try:
        os.makedirs(PROFILE, exist_ok=True)
        temp = '%s.%d.%d.tmp' % (path, os.getpid(), threading.get_ident())   # un fichier par fil
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump(pending, handle)
        os.replace(temp, path)
    except OSError:
        pass


def apply_pending(now=None):
    """Service : fenêtre des réglages refermée depuis 2 s, ce que Raketa Flow y avait écrit est
    vérifié sur le disque. Fenêtre enregistrée : déjà en place. Annulée : remis. Changé à la main
    entre-temps : laissé tel quel. True si un réglage a été remis."""
    global ADDON
    import time
    path = _pending_path()
    if not os.path.exists(path):
        _closed_since[0] = None
        return False
    now = now or time.time()
    if settings_window_open():
        _closed_since[0] = None
        return False
    if _closed_since[0] is None:
        _closed_since[0] = now
    if now - _closed_since[0] < 2:
        return False
    _closed_since[0] = None
    pending = _read_pending()
    try:
        os.remove(path)
    except OSError:
        pass
    fresh = xbmcaddon.Addon(ADDON_ID)
    restored = False
    for key, entry in pending.items():
        if isinstance(entry, dict) and entry.get('secret'):
            if _restore_secret(fresh, key, entry):
                restored = True
            continue
        if not isinstance(entry, dict) or 'new' not in entry:
            continue
        current = fresh.getSetting(key)
        _WRITTEN.pop(key, None)
        if current != entry['new'] and current == entry.get('old', ''):
            fresh.setSetting(key, entry['new'])
            restored = True
    ADDON = fresh
    return restored


def _restore_secret(fresh, key, entry):
    """Réglage secret écrit pendant que la fenêtre des réglages était ouverte, puis fenêtre
    annulée : remis depuis la copie de secours du partage, si elle correspond à l'empreinte."""
    _WRITTEN.pop(key, None)
    current = fresh.getSetting(key)
    if _fingerprint(current) != entry.get('old_fp') or _fingerprint(current) == entry.get('new_fp'):
        return False                      # déjà en place, ou changé à la main entre-temps
    if entry.get('clear'):
        value = ''
    else:
        try:
            from . import sync
            value = sync.backup_value(key)
        except Exception:
            return False
        if not value or _fingerprint(value) != entry.get('new_fp'):
            return False
    fresh.setSetting(key, value)
    return True


def reload_settings():
    """Relit les réglages (le service tourne longtemps : sinon il garde les anciennes valeurs)."""
    global ADDON
    ADDON = xbmcaddon.Addon(ADDON_ID)
    if not settings_window_open():
        _WRITTEN.clear()
    if menu_settings_changed():
        try:
            from . import perf
            log('Réglages : menu des affiches changé, %d rangées relues' % perf.restamp_rows())
        except Exception as error:
            log('Réglages : rangées non relues (%s)' % error)
    try:
        from . import profiles
        profiles.publish_ask()                     # « Demander le profil au démarrage » changé
    except Exception as error:
        log('Réglages : question du profil (%s)' % error)


# Réglages qui changent le menu (appui long) des affiches : les rangées déjà affichées sont relues.
MENU_SETTINGS = ('dl_enabled',)
_MENU_SEEN = {}


def menu_settings_changed():
    changed = False
    for name in MENU_SETTINGS:
        value = setting(name)
        if name in _MENU_SEEN and _MENU_SEEN[name] != value:
            changed = True
        _MENU_SEEN[name] = value
    return changed


_QUIT = threading.Event()        # Kodi se ferme pour de bon (et non : le service est relancé par une mise à jour)


def quitting():
    """L'utilisateur quitte Kodi. (Un service arrêté par une mise à jour ne reçoit pas ce signal.)"""
    xbmc.sleep(100)                  # laisse passer le dernier message de Kodi
    return _QUIT.is_set()


ON_BUTTON = {}                   # message de l'apparence -> action du service (« +10 s », « −10 s »)


def settings_monitor():
    """Moniteur du service : relit les réglages dès que l'utilisateur les enregistre. Partagé avec
    les fils du service (voir monitor())."""
    class SettingsMonitor(xbmc.Monitor):
        def onSettingsChanged(self):
            reload_settings()

        def onNotification(self, sender, method, data):
            if method == 'System.OnQuit':
                _QUIT.set()
            elif sender == 'raketaflow':             # bouton de l'apparence : NotifyAll(raketaflow,…)
                action = ON_BUTTON.get(method.split('.')[-1])
                if action:
                    action()
    menu_settings_changed()                       # valeurs de départ
    return share_monitor(SettingsMonitor())


# Un xbmc.Monitor ou un xbmc.Player s'inscrit chez Kodi au nom du fil qui le crée : créé dans un
# fil court, Kodi peut encore lui parler une fois ce fil fini (plantage possible, surtout sur
# Android). Un seul moniteur par appel de l'extension, créé dans le fil principal (ou donné par le
# service) et partagé ; un fil qui n'en a pas attend simplement avec time.sleep.
_SHARED = {}
_ENTRY_THREAD = threading.get_ident()      # fil qui a chargé l'extension : celui de l'appel de Kodi


class _Sleeper(object):
    """Même usage qu'un xbmc.Monitor (attente, arrêt de Kodi), sans rien inscrire chez Kodi."""

    def abortRequested(self):
        return False

    def waitForAbort(self, timeout=None):
        end = time.time() + (timeout if timeout is not None else 24 * 3600)
        while True:
            left = end - time.time()
            if left <= 0:
                return False
            time.sleep(min(0.1, left))


def share_monitor(monitor):
    _SHARED['monitor'] = monitor
    return monitor


def monitor():
    """Moniteur sûr dans n'importe quel fil (à utiliser à la place de xbmc.Monitor())."""
    shared = _SHARED.get('monitor')
    try:
        current = shared is not None and isinstance(shared, xbmc.Monitor)
    except TypeError:                      # (tests : xbmc.Monitor remplacé par une fonction)
        current = False
    if current:
        return shared
    if threading.get_ident() == _ENTRY_THREAD or threading.current_thread() is threading.main_thread():
        # Fil de l'appel lui-même (Kodi le montre à Python comme un « Dummy » thread, pas comme le
        # fil principal) : un vrai moniteur, qui fait aussi arriver les signaux du lecteur
        # (onAVStarted…) pendant ses attentes.
        return share_monitor(xbmc.Monitor())
    return _Sleeper()


def stopping():
    """Kodi s'arrête (ou remplace l'extension par sa mise à jour) : plus de nouvelle requête
    réseau. Kodi attend la fin de chaque fil de l'extension SANS limite : une requête en cours le
    garde ouvert, et il ne peut pas être rouvert proprement tant qu'il n'est pas fini."""
    try:
        return bool(monitor().abortRequested())
    except Exception:
        return False


KODI_WAITING = 'Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)'


def wait_free(limit=60, should_stop=lambda: False):
    """Kodi attend encore la réponse d'une extension (son « Patiente… », par exemple vStream qui
    résout un hébergeur lent, ou YouTube pour une bande-annonce). Lancer une autre lecture à ce
    moment le fait quitter net (« two concurrent busydialogs », Kodi 21) : on attend qu'il ait fini.
    False si l'attente dépasse limit secondes (ne rien lancer alors)."""
    end = time.time() + max(0, limit)
    watch = monitor()
    while xbmc.getCondVisibility(KODI_WAITING):
        close_play_error()
        if time.time() >= end or should_stop() or watch.waitForAbort(0.25):
            return False
    return True


def close_play_error():
    """Ferme « Échec de lecture » de Kodi. Celle d'une vidéo abandonnée n'avait plus personne pour la fermer : ouverte
    par-dessus le « Patiente… » de Kodi, elle le retenait, et le titre suivant attendait 45 s pour rien."""
    if xbmc.getCondVisibility('Window.IsActive(okdialog)') \
            and label('Control.GetLabel(1)') == xbmc.getLocalizedString(16026):
        xbmc.executebuiltin('Dialog.Close(okdialog,true)')
        return True
    return False


def playing():
    """xbmc.Player().isPlaying(), sans créer de Player (sûr dans un fil)."""
    return bool(xbmc.getCondVisibility('Player.HasMedia'))


def playing_video():
    """xbmc.Player().isPlayingVideo(), sans créer de Player (sûr dans un fil)."""
    return bool(xbmc.getCondVisibility('Player.HasVideo'))


def log(message, level=xbmc.LOGINFO):
    xbmc.log(('[%s] %s' % (ADDON_ID, message)).replace('\x00', ''), level)      # (« fr\0 » : langue de certains flux)


def setting(key, default=''):
    value = get_setting(key)
    return value if value != '' else default


def setting_bool(key, default=False):
    value = get_setting(key)
    return default if value == '' else value == 'true'


def setting_int(key, default=0):
    try:
        return int(float(get_setting(key)))
    except (TypeError, ValueError):
        return default


def lang(string_id):
    return ADDON.getLocalizedString(string_id)


def text_in(language):
    """Comme T, mais dans cette langue ('fr'), quand Kodi est reparti en anglais."""
    import re
    path = os.path.join(ADDON.getAddonInfo('path'), 'resources', 'language', 'resource.language.%s_%s' % (language, language),
                        'strings.po')
    found = {}
    try:
        with open(path, encoding='utf-8') as handle:
            found = dict(re.findall(r'msgctxt "#(\d+)"\nmsgid ".*"\nmsgstr "(.*)"', handle.read()))
    except OSError:
        pass
    return lambda number: found.get(str(number), '').replace('\\"', '"') or lang(number)


T = lang          # T(32300) : texte traduit dans la langue de Kodi


def notify(message, heading=NAME, ms=3000, icon=None):
    if len(str(message)) > 70:
        ms = max(ms, 60 * len(str(message)))      # plus de deux lignes : un cadre plus haut, le temps de tout lire
        HOME.setProperty('raketa.toast2', HOME.getProperty('raketa.toast'))     # le précédent est peut-être encore à l'écran
        HOME.setProperty('raketa.toast', str(message))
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


def stop_player():
    """Arrête la lecture, sans attendre que ce soit fait.

    Jamais xbmc.Player().stop() ni .pause() : pendant ces deux appels, Kodi garde le verrou de tous les
    scripts jusqu'à ce qu'il ait fini. Or, pour finir, il attend parfois la suite de la vidéo, que le relais
    (un script) ne peut plus lui envoyer : tout l'écran restait figé."""
    xbmc.executebuiltin('PlayerControl(Stop)')


def toggle_pause():
    """Pause, ou reprise si la vidéo est déjà en pause (voir stop_player)."""
    xbmc.executebuiltin('PlayerControl(Play)')


# Le verrou commun des scripts. Python n'en fait tourner qu'un à la fois, tous scripts confondus, et certains appels
# à Kodi gardent ce verrou pendant qu'ils attendent l'écran ou le fil principal de Kodi. Si ce dernier est alors en
# train de fermer une vidéo, il attend la suite du relais, un script lui aussi, qui n'a plus la main : tout Kodi
# restait figé, plus d'une minute (Retour juste au moment où l'image arrive). Les quatre aides ci-dessous attendent
# d'abord d'une façon qui laisse la main aux autres.

def screen_free():
    """Attend que l'écran de Kodi soit libre. À appeler juste avant un appel qui en a besoin et qui, lui, retiendrait
    tous les scripts : getInfoLabel d'une carte ou d'une fenêtre, contrôle obtenu par getControl."""
    xbmc.getCondVisibility('true')


def label(name):
    """xbmc.getInfoLabel pour ce qui est à l'écran (ListItem, Container, Control, fenêtre) : voir screen_free."""
    screen_free()
    return xbmc.getInfoLabel(name)


def labels(*names):
    """Plusieurs valeurs à l'écran, lues d'un coup : une seule attente de l'écran pour toutes."""
    screen_free()
    return [xbmc.getInfoLabel(name) for name in names]


def card(label='', label2='', path=''):
    """Une carte de liste, remplie « hors écran » : sinon chaque titre ou résumé posé attend l'écran."""
    return xbmcgui.ListItem(label, label2, path, True)


class Bar(object):
    """Petite barre de fond de Kodi (en haut à droite), déjà ouverte. Kodi libère sa mémoire dès qu'elle est fermée :
    mise à jour ou refermée ensuite, souvent par un autre fil, elle écrirait n'importe où. Ici, plus rien ne passe."""

    def __init__(self, heading, message=''):
        self.lock = threading.Lock()
        self.bar = xbmcgui.DialogProgressBG()
        self.bar.create(heading, message)

    def update(self, percent=0, heading='', message=''):
        with self.lock:
            if self.bar is not None:
                self.bar.update(percent, heading, message)

    def close(self):
        with self.lock:
            bar, self.bar = self.bar, None
            if bar is not None:
                bar.close()


def main_ready():
    """Attend que le fil principal de Kodi réponde. À appeler juste avant ce qui l'attend en retenant tous les
    scripts : ouvrir ou fermer une de nos fenêtres, executebuiltin(..., True). (Reste le risque, infime, d'un arrêt
    demandé dans la même image.)"""
    try:
        jsonrpc('XBMC.GetInfoBooleans', {'booleans': ['true']})
    except Exception:                       # (jamais au point d'empêcher une fenêtre de se fermer)
        pass


def run_and_wait(command):
    """xbmc.executebuiltin(command, True) : voir main_ready. Seulement pour une commande qui finit aussitôt : tous
    les scripts, donc la vidéo, attendent avec elle (jamais InstallAddon : partners.install_addon)."""
    main_ready()
    xbmc.executebuiltin(command, True)


def window_gone(xml):
    """Attend (1 s au plus) que cette fenêtre fermée ait fini de s'effacer. Jetée pendant son fondu, Kodi la referme
    une seconde fois, en retenant tous les scripts jusqu'à la réponse de son fil principal."""
    until = time.time() + 1
    while time.time() < until and not monitor().abortRequested() \
            and xbmc.getCondVisibility('Window.IsVisible(%s)' % xml):
        xbmc.sleep(20)


def seek(player, seconds):
    """Player.seekTime sans retenir tous les scripts : il attend le lecteur jusqu'à une demi-seconde, alors que le
    lecteur attend justement le relais. RuntimeError, comme lui, si plus rien ne joue."""
    total = int(round(max(0.0, seconds) * 1000))
    at = {'hours': total // 3600000, 'minutes': total // 60000 % 60, 'seconds': total // 1000 % 60,
          'milliseconds': total % 1000}
    if jsonrpc('Player.Seek', {'playerid': 1, 'value': {'time': at}}) is None:
        player.seekTime(total / 1000.0)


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


_WEBOS = []                  # réponse retenue : l'appareil ne change pas


def webos():
    """Kodi sur TV LG (webOS) : pas de FFmpeg Direct ; Elementum vérifié à part (lgtorrent.py).
    Demandé une seule fois : le relais s'en sert en ouvrant une vidéo, et ne doit jamais attendre l'écran."""
    if not _WEBOS:
        try:
            _WEBOS.append(bool(xbmc.getCondVisibility('System.Platform.WebOS')))
        except Exception:
            return False
    return _WEBOS[0]


def addon_enabled(addon_id):
    result = jsonrpc('Addons.GetAddonDetails', {'addonid': addon_id, 'properties': ['enabled']})
    return bool(result and result.get('addon', {}).get('enabled'))


DIRECTORY_PROPERTIES = ['title', 'year', 'art', 'plot', 'genre', 'rating', 'season', 'episode',
                        'showtitle', 'runtime', 'thumbnail']


def _plain_art(art):
    """Kodi rend les images d'un dossier sous la forme image://adresse%20encodée/ : l'adresse d'origine,
    la même que dans les listes lues sans vStream (la page d'une série ouverte depuis la recherche ne
    retrouvait pas ses saisons). Les images que Kodi fabrique (image://video@…) restent telles quelles."""
    out = {}
    for key, value in (art or {}).items():
        if isinstance(value, str) and value.startswith('image://'):
            inner = unquote(value[8:].rstrip('/'))
            value = inner if inner.startswith(('http://', 'https://')) else value
        out[key] = value
    return out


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
            'art': _plain_art(entry.get('art')),
        })
    return items


def set_resume(listitem, seconds):
    """Point de reprise : Kodi ouvre la vidéo directement là. La durée totale est obligatoire (sans
    elle, Kodi ignore le point) mais ne sert à rien d'autre ici : une valeur plus grande suffit."""
    total = max(float(seconds) * 2, float(seconds) + 7200)
    try:
        listitem.getVideoInfoTag().setResumePoint(float(seconds), total)
    except AttributeError:                      # Kodi 19
        listitem.setProperty('TotalTime', str(total))
        listitem.setProperty('ResumeTime', str(seconds))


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


def _month_first():
    form = xbmc.getRegion('dateshort') or ''
    return '%d' in form and -1 < form.find('%m') < form.find('%d')


def day_month(day, month):
    """« 03/01 » (« 01/03 » si Kodi met le mois en premier) : même ordre que toutes les autres dates."""
    return '%02d/%02d' % ((month, day) if _month_first() else (day, month))


def day_time(stamp):
    """« 03/01 18:10 », dans l'ordre choisi dans Kodi."""
    when = time.localtime(stamp)
    return '%s %s' % (day_month(when.tm_mday, when.tm_mon), time.strftime('%H:%M', when))


def short_day(day):
    """« 03/01/2027 » (date), dans l'ordre choisi dans Kodi."""
    form = xbmc.getRegion('dateshort') or '%d/%m/%Y'
    if '%d' not in form or '%m' not in form:
        form = '%d/%m/%Y'
    return (form.replace('%d', '%02d' % day.day).replace('%m', '%02d' % day.month)
            .replace('%Y', '%d' % day.year).replace('%y', '%02d' % (day.year % 100)))
