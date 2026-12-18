# -*- coding: utf-8 -*-
"""Mode développeur des TV LG : compte à rebours de Kodi, et prolongation.

Kodi installé en mode développeur disparaît quand le compte à rebours de l'appli « Developer Mode »
arrive à zéro. Le webOS Dev Manager le prolonge en lisant le jeton de session de la TV
(/var/luna/preferences/devmode_enabled) et en appelant le serveur de LG ; on fait la même chose,
une fois par jour, si Kodi a le droit de lire ce fichier (ça dépend du modèle de TV).

Le jeton est un secret : il n'est jamais écrit dans le journal, ni gardé ailleurs que sur la TV.
"""

import json
import re
import time

try:
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
except ImportError:          # pragma: no cover
    from urllib import urlencode
    from urllib2 import Request, urlopen

from . import kodi
from .kodi import T

TOKEN_FILE = '/var/luna/preferences/devmode_enabled'
CHECK_URL = 'https://developer.lge.com/secure/CheckDevModeSession.dev?'
RESET_URL = 'https://developer.lge.com/secure/ResetDevModeSession.dev?'
TOKEN_RE = re.compile(r'^[0-9a-zA-Z]+$')
EVERY = 24 * 3600               # prolongation automatique : une fois par jour
RETRY = 3600                    # serveur de LG sans réponse : nouvel essai une heure plus tard
WARN_BELOW_H = 72
TELL_EVERY = 7 * 24 * 3600     # s : session illisible, rappel à l'écran une fois par semaine               # sous 3 jours restants et sans prolongation : on prévient


def read_token(path=TOKEN_FILE):
    """Jeton de session du mode développeur, ou '' si Kodi ne peut pas le lire (ou s'il est bizarre)."""
    try:
        with open(path, 'rb') as handle:
            data = handle.read(256)
    except (IOError, OSError):
        return ''
    try:
        token = data.decode('ascii').strip()
    except UnicodeDecodeError:
        return ''
    return token if TOKEN_RE.match(token) else ''


def _call(base, token, opener=urlopen, timeout=8):
    """Réponse JSON du serveur de LG ({} en cas d'échec). Aucune erreur ne contient le jeton."""
    request = Request(base + urlencode({'sessionToken': token}),
                      headers={'User-Agent': 'RaketaFlow (Kodi)', 'Accept': 'application/json'})
    try:
        response = opener(request, timeout=timeout)
        try:
            data = json.loads(response.read(4096).decode('utf-8'))
        finally:
            response.close()
    except Exception as error:
        kodi.log('Mode développeur LG : serveur de LG sans réponse (%s)' % type(error).__name__)
        return {}
    return data if isinstance(data, dict) else {}


def parse_left(text):
    """Temps restant « HHH:MM:SS » de LG -> heures (float), None si illisible."""
    match = re.match(r'^\s*(\d+):(\d{1,2}):(\d{1,2})\s*$', text or '')
    if not match:
        return None
    hours, minutes, seconds = (int(part) for part in match.groups())
    return hours + minutes / 60.0 + seconds / 3600.0


def friendly(hours):
    """« 998 h », « 3 h », « 25 min »."""
    if hours is None:
        return '?'
    if hours >= 1:
        return '%d h' % int(hours)
    return '%d min' % max(1, int(round(hours * 60)))


def time_left(token, opener=urlopen):
    """Heures restantes avant que Kodi soit effacé (None si inconnu)."""
    data = _call(CHECK_URL, token, opener)
    if data.get('result') != 'success':
        return None
    return parse_left(data.get('errorMsg'))


def extend(token, opener=urlopen):
    """Remet le compte à rebours au maximum. True si LG a dit oui."""
    return _call(RESET_URL, token, opener).get('result') == 'success'


def maintain(now=None, reader=read_token, opener=urlopen):
    """Travail de fond du service : sur une TV LG, prolonge le mode développeur une fois par jour."""
    if not kodi.webos() or not kodi.setting_bool('lgdev_auto', True):
        return False
    now = now or time.time()
    try:
        last = float(kodi.setting('lgdev_last') or 0)
    except ValueError:
        last = 0
    if last > now + 3600:
        last = 0        # horloge de la TV qui avait de l'avance : sinon plus rien jusqu'à cette date
    if now - last < EVERY:
        return False
    token = reader()
    if not token:
        kodi.set_setting('lgdev_last', str(int(now)))      # fichier relu demain, pas toutes les 15 s
        try:
            told = float(kodi.setting('lgdev_unreadable') or 0)
        except ValueError:
            told = 0
        if now - told >= TELL_EVERY:
            # Dit à l'écran (une fois par semaine) : sans ça, on croyait la TV prolongée jusqu'au
            # jour où Kodi était effacé.
            kodi.set_setting('lgdev_unreadable', str(int(now)))
            kodi.log('Mode développeur LG : session illisible depuis Kodi sur cette TV, '
                     'prolonger avec l\'appli Developer Mode (Extend)')
            kodi.notify(T(33469), ms=15000)
        return False
    kodi.set_setting('lgdev_unreadable', '')
    ok = extend(token, opener)
    left = time_left(token, opener)
    if ok:
        kodi.set_setting('lgdev_last', str(int(now)))
        kodi.log('Mode développeur LG prolongé (reste %s)' % friendly(left))
        return True
    kodi.set_setting('lgdev_last', str(int(now - EVERY + RETRY)))
    kodi.log('Mode développeur LG : prolongation refusée (reste %s)' % friendly(left))
    if left is not None and left < WARN_BELOW_H:
        kodi.notify(T(33465) % friendly(left), ms=12000)
    return False


def manage():
    """Réglages > « Mode développeur LG » : temps restant, et prolonger maintenant."""
    import xbmcgui
    dialog = xbmcgui.Dialog()
    token = read_token()
    if not token:
        dialog.ok(T(33461), T(33463))
        return False
    left = time_left(token)
    if not dialog.yesno(T(33461), T(33462) % friendly(left)):
        return False
    if extend(token):
        kodi.set_setting('lgdev_last', str(int(time.time())))
        dialog.ok(T(33461), T(33464) % friendly(time_left(token)))
        return True
    dialog.ok(T(33461), T(33466))
    return False
