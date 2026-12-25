# -*- coding: utf-8 -*-
"""Direct officiel d'une chaîne TV sur YouTube. Sans dépendance à Kodi (sert aussi la nuit sur GitHub).

Des chaînes malgaches diffusent gratuitement en direct sur leur chaîne YouTube officielle (Viva
Madagascar, MBS…). L'adresse du direct change à chaque émission et expire en quelques heures : elle est
demandée à YouTube au moment du clic.

1. La page https://www.youtube.com/channel/<id>/live montre le direct en cours, s'il y en a un, avec
   souvent son adresse HLS (hlsManifestUrl).
2. Sinon, une seule demande à l'adresse publique du lecteur de YouTube, avec l'identifiant de la vidéo.

Rien ici ne lève d'erreur : `resolve` dit toujours ce qu'il sait ('status').
"""
import json
import re
import threading
import time
import zlib

try:
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urllib2 import Request, urlopen

PAGE_TIMEOUT = 7                      # s, lecture complète de la page comprise
PLAYER_TIMEOUT = 6
BUDGET = 14                           # s en tout : Kodi attend la réponse avec « Chargement… »
MAX_BYTES = 6 * 1024 * 1024           # la page d'un direct fait environ 1 Mo

# Un navigateur d'ordinateur : avec celui d'un téléphone, YouTube renvoie vers m.youtube.com, dont la page
# est faite autrement.
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
              'Chrome/131.0.0.0 Safari/537.36')
# Sans ces cookies, l'Europe reçoit la page « Avant de continuer » au lieu du direct.
COOKIES = 'SOCS=CAI; CONSENT=YES+cb'
PLAYER_URL = 'https://www.youtube.com/youtubei/v1/player?prettyPrint=false'
IOS_VERSION = '20.10.4'
IOS_AGENT = 'com.google.ios.youtube/%s (iPhone16,2; U; CPU iOS 18_3_2 like Mac OS X;)' % IOS_VERSION

LIVE = 'live'                 # en direct en ce moment
OFFLINE = 'offline'           # pas en direct (ou direct annoncé, pas commencé)
CONSENT = 'consent'           # page des cookies à la place du direct
BLOCKED = 'blocked'           # YouTube demande de prouver qu'on n'est pas un robot
UNREADABLE = 'unreadable'     # page illisible
NETWORK = 'network'           # YouTube injoignable, ou trop lent

_CHANNEL = re.compile(r'^UC[\w-]{22}\Z', re.ASCII)
_VIDEO = re.compile(r'^[\w-]{11}\Z', re.ASCII)
_PLAYER_JSON = re.compile(r'ytInitialPlayerResponse["\']?\]?\s*=\s*(?=\{)')
_CANONICAL = re.compile(r'<link[^>]+rel="canonical"[^>]+href="https?://www\.youtube\.com/watch\?v=([\w-]{11})"')
_LIVE_NOW = re.compile(r'"isLiveNow"\s*:\s*true')
_HLS = re.compile(r'"hlsManifestUrl"\s*:\s*("(?:[^"\\]|\\.)*")')
_CONSENT_PAGE = re.compile(r'consent\.youtube\.com/(?:save|m\b|ml\b)|consent\.google\.com/save')


def live_page_url(channel_id):
    return 'https://www.youtube.com/channel/%s/live' % channel_id


def valid_channel(channel_id):
    return bool(_CHANNEL.match(channel_id or ''))


def _answer(status, live=False, video_id='', title='', hls='', author=''):
    return {'live': bool(live), 'video_id': video_id, 'title': title, 'hls': hls, 'author': author,
            'status': status}


def _dict(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value if isinstance(value, str) else ''


def balanced(text, start):
    """Le bloc { … } qui commence à `start`, accolades des textes entre guillemets ignorées ('' s'il n'est
    pas fini : page coupée en route)."""
    depth, quoted, escaped = 0, False, False
    for index in range(start, len(text)):
        char = text[index]
        if quoted:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if not depth:
                return text[start:index + 1]
    return ''


def player_response(html):
    """L'objet ytInitialPlayerResponse de la page, {} s'il manque ou s'il est illisible."""
    decoder = json.JSONDecoder()
    for match in _PLAYER_JSON.finditer(html):
        try:
            data, _ = decoder.raw_decode(html, match.end())
        except (ValueError, RecursionError):
            try:                       # caractère de contrôle dans un titre : relu sans être strict
                data = json.loads(balanced(html, match.end()) or 'null', strict=False)
            except (ValueError, RecursionError):
                continue
        if isinstance(data, dict) and (data.get('videoDetails') or data.get('playabilityStatus')):
            return data
    return {}


def _https(url):
    url = _text(url)
    return url if url.startswith('https://') else ''


def read_player(data):
    """Ce que dit une réponse du lecteur YouTube (celle de la page ou celle de l'adresse du lecteur)."""
    data = _dict(data)
    details, playability = _dict(data.get('videoDetails')), _dict(data.get('playabilityStatus'))
    video_id = _text(details.get('videoId'))
    video_id = video_id if _VIDEO.match(video_id) else ''
    title, author = _text(details.get('title')), _text(details.get('author'))
    state = _text(playability.get('status'))
    hls = _https(_dict(data.get('streamingData')).get('hlsManifestUrl'))
    broadcast = _dict(_dict(_dict(data.get('microformat')).get('playerMicroformatRenderer'))
                      .get('liveBroadcastDetails'))
    if state == 'LIVE_STREAM_OFFLINE' or details.get('isUpcoming') is True:
        return _answer(OFFLINE, video_id=video_id, title=title, author=author)      # annoncé, pas commencé
    if details.get('isLive') is True or broadcast.get('isLiveNow') is True:
        return _answer(LIVE, True, video_id, title, hls, author)
    if state == 'LOGIN_REQUIRED':
        return _answer(BLOCKED, video_id=video_id, title=title, author=author)
    if video_id or state:
        return _answer(OFFLINE, video_id=video_id, title=title, author=author)      # une rediffusion
    return _answer(UNREADABLE)


def parse(html):
    """{'live', 'video_id', 'title', 'hls'…} d'après la page /live d'une chaîne. 'status' dit pourquoi
    il n'y a pas de direct : la chaîne n'émet pas, ou YouTube n'a pas donné la vraie page."""
    html = html if isinstance(html, str) else ''
    data = player_response(html)
    canonical = _CANONICAL.search(html)
    video_id = canonical.group(1) if canonical else ''
    if data:
        found = read_player(data)
        if not found['video_id'] and found['status'] in (LIVE, BLOCKED, UNREADABLE):
            found['video_id'] = video_id
        if found['status'] == BLOCKED and _LIVE_NOW.search(html):
            found.update(live=True, status=LIVE)
        return found
    if video_id and _LIVE_NOW.search(html):
        # Réponse du lecteur illisible (page changée ou coupée), mais la page dit bien « en direct ».
        hls = _HLS.search(html)
        try:
            hls = _https(json.loads(hls.group(1))) if hls else ''
        except ValueError:
            hls = ''
        return _answer(LIVE, True, video_id, hls=hls)
    if 'ytInitialData' in html and not video_id and not _PLAYER_JSON.search(html):
        return _answer(OFFLINE)               # la page d'accueil de la chaîne : rien en direct
    if _CONSENT_PAGE.search(html):
        return _answer(CONSENT)
    return _answer(UNREADABLE, video_id=video_id)


def _unpack(data, encoding):
    if 'gzip' in (encoding or '').lower() or data[:2] == b'\x1f\x8b':
        unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)      # (une page coupée est lue jusqu'où elle va)
        return unpacker.decompress(data, 4 * MAX_BYTES)
    return data


def fetch(url, data=None, headers=None, timeout=PAGE_TIMEOUT):
    """Texte d'une page. `timeout` compte pour toute la lecture, pas pour chaque attente."""
    deadline = time.time() + timeout
    all_headers = {'User-Agent': USER_AGENT, 'Accept-Language': 'fr,en;q=0.8', 'Accept-Encoding': 'gzip',
                   'Cookie': COOKIES}
    all_headers.update(headers or {})
    response = urlopen(Request(url, data=data, headers=all_headers), timeout=timeout)
    try:
        parts, size = [], 0
        read = getattr(response, 'read1', None) or response.read
        while size < MAX_BYTES:
            block = read(65536)
            if not block:
                break
            parts.append(block)
            size += len(block)
            if time.time() > deadline:
                raise IOError('YouTube trop lent (%d octets reçus)' % size)
        encoding = response.headers.get('Content-Encoding', '')
    finally:
        response.close()
    return _unpack(b''.join(parts), encoding).decode('utf-8', 'replace')


def _ask_player(video_id, fetch_page, timeout):
    """La réponse du lecteur YouTube pour une vidéo, demandée comme l'application iPhone : c'est elle qui
    reçoit les directs en HLS, ce que Kodi sait lire. Adresse publique, sans clé."""
    body = {'videoId': video_id, 'contentCheckOk': True, 'racyCheckOk': True,
            'context': {'client': {'clientName': 'IOS', 'clientVersion': IOS_VERSION, 'deviceMake': 'Apple',
                                   'deviceModel': 'iPhone16,2', 'osName': 'iPhone',
                                   'osVersion': '18.3.2.22D82', 'userAgent': IOS_AGENT,
                                   'hl': 'fr', 'timeZone': 'UTC', 'utcOffsetMinutes': 0}}}
    headers = {'User-Agent': IOS_AGENT, 'Content-Type': 'application/json', 'X-YouTube-Client-Name': '5',
               'X-YouTube-Client-Version': IOS_VERSION, 'Origin': 'https://www.youtube.com'}
    text = fetch_page(PLAYER_URL, data=json.dumps(body).encode('utf-8'), headers=headers, timeout=timeout)
    return read_player(json.loads(text))


def resolve(channel_id, fetch=None, budget=BUDGET, clock=time.time):
    """Le direct d'une chaîne YouTube, avec l'adresse HLS à donner à Kodi ('hls', '' si rien à lire).
    fetch(adresse, data=None, headers=None, timeout=s) -> texte. Ne lève jamais d'erreur."""
    fetch_page = fetch or globals()['fetch']
    if not valid_channel(channel_id):
        return _answer(UNREADABLE)
    end = clock() + budget
    try:
        found = parse(fetch_page(live_page_url(channel_id), timeout=min(PAGE_TIMEOUT, budget)))
    except Exception as error:                 # délai, DNS, 429…
        return _answer(BLOCKED if getattr(error, 'code', None) in (403, 429) else NETWORK)
    left = end - clock()
    if found['hls'] or not found['video_id'] or found['status'] == OFFLINE or left < 1:
        return found
    try:
        asked = _ask_player(found['video_id'], fetch_page, min(PLAYER_TIMEOUT, left))
    except Exception:
        return found
    if asked['live'] or asked['status'] == OFFLINE:
        for key in ('title', 'author', 'video_id'):
            asked[key] = asked[key] or found[key]
        return asked
    return found


def resolve_within(channel_id, seconds=BUDGET, resolver=None):
    """`resolve` dans un délai garanti : une recherche de nom (DNS) bloquée ne suit pas les délais de
    Python et pourrait garder Kodi sur « Chargement… ». Aucun objet de Kodi dans ce fil."""
    box = []

    def work():
        try:
            box.append((resolver or resolve)(channel_id, budget=seconds))
        except Exception:
            pass
    worker = threading.Thread(target=work)
    worker.daemon = True
    worker.start()
    worker.join(seconds)
    return box[0] if box else _answer(NETWORK)


def live_state(channel_id, fetch=None):
    """'yes', 'no' ou 'unknown' (YouTube refuse de répondre au serveur) : pour le rapport de la nuit."""
    fetch_page = fetch or globals()['fetch']
    try:
        found = parse(fetch_page(live_page_url(channel_id), timeout=PAGE_TIMEOUT))
    except Exception:
        return 'unknown'
    return 'yes' if found['live'] else 'no' if found['status'] == OFFLINE else 'unknown'
