# -*- coding: utf-8 -*-
"""Marques « vu » et « arrêté à 42 % » envoyées à Trakt en fin de vidéo, avec le compte relié dans vStream.

Jusqu'à la 2.24, le lecteur de vStream les envoyait lui-même. Depuis que Raketa Flow donne la vidéo
directement à Kodi (links.py), c'est à lui de le faire : mêmes règles, mêmes réglages de vStream.
Les torrents sont marqués par Elementum, avec son propre compte. Les rangées « Lectures en cours » et « Vus » de
vStream, que son lecteur remplissait, ne reçoivent plus ces titres : celles de Raketa Flow les remplacent.
"""
import json
import time

from . import kodi

API = 'https://api.trakt.tv/'
SEEN = 0.9                  # part de la vidéo au-delà de laquelle elle est vue (règle de vStream)
PAUSED_AFTER = 180          # s : arrêtée avant, Trakt n'a pas besoin de le savoir
IDS = 'script.trakt.ids'    # identifiant du titre en cours, lu par l'extension Trakt officielle


def _number(value):
    text = str(value if value is not None else '')
    return int(text) if text.isdigit() else None


def request_for(info, position, total, finished=False):
    """(chemin, contenu) à envoyer à Trakt, ou None."""
    tmdb = _number(info.get('tmdb'))
    source = str(info.get('source') or '')       # (« elementum » seul : lancé depuis ses menus)
    if not tmdb or not total or info.get('torrent') or 'plugin.video.elementum' in source or source == 'elementum':
        return None
    episode = info.get('kind') == 'episode'
    season, number = _number(info.get('season')), _number(info.get('episode'))
    if episode and (season is None or not number):
        return None
    share = position / float(total)
    if finished or share > SEEN:
        if episode:
            return 'sync/history', {'shows': [{'ids': {'tmdb': tmdb}, 'seasons': [
                {'number': season, 'episodes': [{'number': number}]}]}]}
        return 'sync/history', {'movies': [{'ids': {'tmdb': tmdb}}]}
    if position <= PAUSED_AFTER:
        return None
    body = {'progress': round(share * 100, 2)}
    if episode:
        body.update(show={'ids': {'tmdb': tmdb}}, episode={'season': season, 'number': number})
    else:
        body['movie'] = {'ids': {'tmdb': tmdb}}
    return 'scrobble/stop', body


def _vstream():
    try:
        import xbmcaddon
        return xbmcaddon.Addon('plugin.video.vstream')
    except Exception:                     # vStream absent ou éteint
        return None


def _official(info):
    """L'extension Trakt officielle est allumée, reliée à un compte et marque ce genre de titre : un film vu
    était sinon compté deux fois."""
    try:
        import xbmcaddon
        addon = xbmcaddon.Addon('script.trakt')
        if not addon.getSetting('authorization') or addon.getSetting('ExcludeHTTP') == 'true':
            return False
        return addon.getSetting('scrobble_episode' if info.get('kind') == 'episode' else 'scrobble_movie') != 'false'
    except Exception:                     # pas installée, ou éteinte
        return False


def _wanted(addon, info, replaced=False):
    """Compte relié dans vStream, et envoi permis par ses réglages pour ce genre de titre. replaced : une chaîne s'est
    ouverte par-dessus, l'extension officielle ne saura jamais que ce titre est arrêté."""
    if not addon.getSetting('bstoken') or addon.getSetting('use_trakt_addon') == 'true' \
            or not replaced and _official(info):
        return False                      # (« true » : l'extension Trakt officielle s'en charge)
    name = 'trakt_tvshows_activate_scrobbling' if info.get('kind') == 'episode' \
        else 'trakt_movies_activate_scrobbling'
    return addon.getSetting(name) != 'false'


def _post(path, body, key, token=''):
    """(code, réponse JSON) de Trakt ; code 0 : injoignable."""
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen
    headers = {'Content-Type': 'application/json', 'User-Agent': 'RaketaFlow (Kodi)',
               'trakt-api-key': key, 'trakt-api-version': '2'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        with urlopen(Request(API + path, json.dumps(body).encode('utf-8'), headers), timeout=10) as answer:
            return answer.status, json.loads(answer.read().decode('utf-8') or '{}')
    except HTTPError as error:
        return error.code, {}
    except Exception:
        return 0, {}


def _expired(addon):
    try:
        return time.time() > float(addon.getSetting('token_time')) + int(addon.getSetting('expires_in'))
    except ValueError:
        return True


def _token(key):
    """Jeton du compte, renouvelé s'il est périmé (comme vStream, et rangé chez lui)."""
    addon = _vstream()
    if not addon:
        return ''
    if not _expired(addon):
        return addon.getSetting('bstoken')
    refresh = addon.getSetting('refresh_token')
    code, answer = _post('oauth/token', {'refresh_token': refresh, 'client_id': key,
                                         'grant_type': 'refresh_token'}, key) if refresh else (0, {})
    if not answer.get('access_token') or not answer.get('refresh_token'):
        kodi.log('Trakt : compte de vStream à relier de nouveau (réponse %s)' % code)
        return ''
    # L'ancien jeton ne vaut plus rien dès maintenant : les quatre valeurs vont ensemble.
    for name, value in (('bstoken', answer['access_token']), ('refresh_token', answer['refresh_token']),
                        ('expires_in', answer.get('expires_in') or 86400), ('token_time', time.time())):
        addon.setSetting(name, str(value))
    return answer['access_token']


def announce(info):
    """Avant la lecture : l'identifiant du titre, pour l'extension Trakt officielle si elle est installée. Sans lui,
    elle cherche le titre français, que Trakt ne reconnaît pas toujours."""
    tmdb = _number(info.get('tmdb'))
    if tmdb:
        kodi.HOME.setProperty(IDS, json.dumps({'tmdb': tmdb}))
    else:
        kodi.HOME.clearProperty(IDS)      # (celui du titre d'avant marquerait celui-ci)


def forget():
    """Une chaîne s'ouvre : l'extension officielle prendrait son programme pour le film d'avant, et le noterait vu."""
    kodi.HOME.clearProperty(IDS)


def send(info, position, total, finished=False, replaced=False):
    """Fin d'une vidéo. Bloquant (réseau) : dans un fil du service."""
    asked = request_for(info, position, total, finished)
    addon = asked and _vstream()
    if not addon or not _wanted(addon, info, replaced):
        return False
    from .providers import _vstream_trakt_key
    key = _vstream_trakt_key()
    token = key and _token(key)
    if not token:
        return False
    path, body = asked
    code, _ = _post(path, body, key, token)
    kodi.log('Trakt : %s (%s) : %s' % ('vu' if path == 'sync/history' else 'arrêté à %d %%' % body['progress'],
                                       info.get('title') or info.get('show') or '', code or 'injoignable'))
    return code in (200, 201, 409)        # (409 : déjà noté à l'instant)
