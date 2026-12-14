# -*- coding: utf-8 -*-
"""Partage entre mes box : les liens qui marchent passent d'une box à l'autre par GitHub.

Quand une box trouve un lien qui démarre (vStream ou torrent), les autres box reliées le lancent
tout de suite pour ce titre, sans refaire la recherche. Les sources signalées « mauvaises » et ce
que chaque box sait des hébergeurs (morts, lents) suivent aussi.

- Connexion sans clavier : la box affiche un code, on le tape sur github.com/login/device depuis
  son téléphone. L'appli GitHub de Raketa Flow ne demande que le droit « gist ».
- Les données vont dans UN gist secret du compte GitHub de l'utilisateur (non listé, jamais dans le
  dépôt public de Raketa Flow) : le fichier « raketa-sync.json ». Chaque box fusionne : pour chaque
  titre, l'information la plus récente gagne.
- La clé d'accès reste sur la box (réglage caché) et n'apparaît jamais dans le journal.
- Seuls des liens vStream et Elementum sont acceptés depuis le gist : rien d'autre n'est lancé.
- Le contenu du gist est chiffré : sur GitHub, on ne voit que des données illisibles. La clé vient
  d'un « code de partage » de 12 chiffres, donné par la première box et tapé une fois sur chaque
  autre box ; il ne quitte jamais les box.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
import zlib
from urllib.parse import parse_qs, urlsplit

try:
    from urllib.error import HTTPError
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urllib import urlencode
    from urllib2 import HTTPError, Request, urlopen

# Identifiant public de l'appli GitHub « Raketa Flow » (pas un secret : la connexion se fait par
# le code tapé sur github.com/login/device). Le réglage caché « sync_client_id » le remplace s'il
# est rempli ; vide ici, la box le demanderait une fois.
CLIENT_ID = 'Ov23lioFOtJqhDndTp7J'
DEVICE_URL = 'https://github.com/login/device/code'
TOKEN_URL = 'https://github.com/login/oauth/access_token'
API = 'https://api.github.com/'
FILE = 'raketa-sync.json'
DESCRIPTION = 'Raketa Flow : partage entre mes box'
VERSION = 1
USER_AGENT = 'RaketaFlow (Kodi)'
GRANT = 'urn:ietf:params:oauth:grant-type:device_code'

LINKS_MAX = 600              # titres dont on partage le lien qui marche
TORRENTS_MAX = 200
BAD_KEYS_MAX = 300
BAD_IDS_MAX = 80             # comme sur la box (player.mark_bad)
HOSTS_MAX = 60
LINK_MAX_AGE = 60 * 24 * 3600
BAD_MAX_AGE = 60 * 24 * 3600
GONE_MAX_AGE = 30 * 24 * 3600    # « ce lien ne marche plus » : annoncé aux autres box, puis oublié
SKEW = 3600                      # horloges des box un peu décalées : « mort » gagne sur ce même lien
SIZE_MAX = 900 * 1024            # GitHub coupe un fichier de gist au-delà de 1 Mo
KDF_ROUNDS = 200000              # code de partage -> clé : lent exprès (essais au hasard découragés)
SEALED = 'raketa-1'
PULL_EVERY = 30 * 60
PUSH_DELAY = 20                  # on attend un peu : plusieurs épisodes d'affilée, un seul envoi
HOSTS_EVERY = 24 * 3600
DIRTY = 'raketa.sync.dirty'      # propriété de l'accueil : quelque chose est à envoyer
LINK_PREFIX = 'plugin://plugin.video.vstream/'
TORRENT_PREFIX = 'plugin://plugin.video.elementum/'

_MEMO = {}
_MEMO_LOCK = threading.Lock()


class SyncError(Exception):
    """Réponse inattendue de GitHub (le message ne contient jamais la clé)."""

    def __init__(self, message, status=0):
        Exception.__init__(self, message)
        self.status = status


class CodeError(SyncError):
    """Données chiffrées avec un autre code de partage (ou abîmées), ou code inconnu sur la box."""


# --- Données partagées (pur, sans réseau ni Kodi) -----------------------------------------------

def empty():
    return {'v': VERSION, 'links': {}, 'torrents': {}, 'bad': {}, 'hosts': {}}


def _when(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')


def _safe_link(path):
    """vStream exécute tel quel son paramètre « function » : seuls des noms simples passent."""
    if not (isinstance(path, str) and path.startswith(LINK_PREFIX)) or len(path) > 8000:
        return False
    query = parse_qs(urlsplit(path).query, keep_blank_values=True)
    for name in ('site', 'function'):
        values = query.get(name) or ['']
        if len(values) != 1 or not _NAME.match(values[0]):
            return False
    return True


def _clean(data):
    """Ce qui vient du gist est vérifié : forme attendue, liens vStream / Elementum seulement."""
    out = empty()
    if not isinstance(data, dict):
        return out
    for key, entry in (data.get('links') or {}).items() if isinstance(data.get('links'), dict) else ():
        if not isinstance(entry, dict) or not _when(entry.get('at')):
            continue
        path = entry.get('path') or ''
        if path and not _safe_link(path):
            continue
        info = entry.get('info') if isinstance(entry.get('info'), dict) else {}
        info = dict((k, v) for k, v in info.items() if isinstance(v, (str, int, float)))
        out['links'][key] = {'path': path, 'info': info, 'at': _when(entry.get('at'))}
        if not path and isinstance(entry.get('gone'), str):
            out['links'][key]['gone'] = entry['gone'][:4000]
    for key, entry in (data.get('torrents') or {}).items() if isinstance(data.get('torrents'), dict) else ():
        if not isinstance(entry, dict) or not _when(entry.get('at')):
            continue
        torrent = entry.get('entry') if isinstance(entry.get('entry'), dict) else {}
        play = torrent.get('play') or ''
        if torrent and not (isinstance(play, str) and play.startswith(TORRENT_PREFIX)):
            continue
        torrent = dict((k, v) for k, v in torrent.items() if isinstance(v, (str, int, float)))
        out['torrents'][key] = {'entry': torrent, 'at': _when(entry.get('at'))}
        if not torrent and isinstance(entry.get('gone'), str):
            out['torrents'][key]['gone'] = entry['gone'][:4000]
    for key, ids in (data.get('bad') or {}).items() if isinstance(data.get('bad'), dict) else ():
        if isinstance(ids, dict):
            ids = dict((str(i), _when(at)) for i, at in ids.items() if i and _when(at))
            if ids:
                out['bad'][key] = ids
    for host, entry in (data.get('hosts') or {}).items() if isinstance(data.get('hosts'), dict) else ():
        if isinstance(entry, dict) and _when(entry.get('at')):
            try:
                out['hosts'][host] = {'ok': float(entry.get('ok') or 0), 'fail': float(entry.get('fail') or 0),
                                      'start': float(entry.get('start') or 0),
                                      'tries': int(entry.get('tries') or 0), 'at': _when(entry.get('at'))}
            except (TypeError, ValueError):
                continue
    return out


def _ident(part, entry):
    if part == 'links':
        return entry.get('path') or ''
    if part == 'torrents':
        return (entry.get('entry') or {}).get('play') or ''
    return ''


def _pick(part, first, second):
    """Deux infos pour un titre : la plus récente. « Ce lien ne marche plus » l'emporte sur ce
    même lien annoncé jusqu'à une heure plus tard (horloges des box un peu décalées)."""
    for gone, alive in ((first, second), (second, first)):
        if gone.get('gone') and gone['gone'] == _ident(part, alive) and gone.get('at', 0) >= alive.get('at', 0) - SKEW:
            return gone
    return second if second.get('at', 0) > first.get('at', 0) else first


def _newest(first, second, part=''):
    out = dict(first)
    for key, entry in second.items():
        out[key] = _pick(part, out[key], entry) if key in out else entry
    return out


def _keep_newest(entries, limit):
    if len(entries) <= limit:
        return entries
    keep = sorted(entries, key=lambda k: entries[k].get('at', 0), reverse=True)[:limit]
    return dict((k, entries[k]) for k in keep)


def prune(data, now=None):
    """Plafonds et oubli : un lien vieux de 60 jours, un « lien mort » annoncé il y a 30 jours."""
    now = int(now or time.time())
    links = dict((k, e) for k, e in data['links'].items()
                 if e['at'] >= now - (LINK_MAX_AGE if e.get('path') else GONE_MAX_AGE))
    torrents = dict((k, e) for k, e in data['torrents'].items()
                    if e['at'] >= now - (LINK_MAX_AGE if e.get('entry') else GONE_MAX_AGE))
    bad = {}
    for key, ids in data['bad'].items():
        ids = dict((i, at) for i, at in ids.items() if at >= now - BAD_MAX_AGE)
        if len(ids) > BAD_IDS_MAX:
            ids = dict(sorted(ids.items(), key=lambda pair: pair[1], reverse=True)[:BAD_IDS_MAX])
        if ids:
            bad[key] = ids
    if len(bad) > BAD_KEYS_MAX:
        keep = sorted(bad, key=lambda k: max(bad[k].values()), reverse=True)[:BAD_KEYS_MAX]
        bad = dict((k, bad[k]) for k in keep)
    return {'v': VERSION, 'links': _keep_newest(links, LINKS_MAX),
            'torrents': _keep_newest(torrents, TORRENTS_MAX), 'bad': bad,
            'hosts': _keep_newest(dict(data['hosts']), HOSTS_MAX)}


def merge(first, second, now=None):
    """Deux versions (gist et box) -> une : par titre, l'information la plus récente gagne."""
    first, second = _clean(first), _clean(second)
    bad = {}
    for side in (first['bad'], second['bad']):
        for key, ids in side.items():
            target = bad.setdefault(key, {})
            for ident, at in ids.items():
                if at > target.get(ident, 0):
                    target[ident] = at
    return prune({'v': VERSION, 'links': _newest(first['links'], second['links'], 'links'),
                  'torrents': _newest(first['torrents'], second['torrents'], 'torrents'), 'bad': bad,
                  'hosts': _newest(first['hosts'], second['hosts'])}, now)


def same_content(first, second):
    """Même liens, torrents et sources écartées (les hébergeurs bougent tout le temps : à part)."""
    return all(first.get(part) == second.get(part) for part in ('links', 'torrents', 'bad'))


def encode(data, key, salt):
    """Texte chiffré du gist, sous 900 Ko : les entrées les plus anciennes partent d'abord."""
    data = dict(data)
    text = seal(data, key, salt)
    while len(text) > SIZE_MAX and (data['links'] or data['torrents']):
        for part in ('links', 'torrents'):
            if data[part]:
                data[part] = _keep_newest(data[part], max(0, int(len(data[part]) * 0.8)))
        text = seal(data, key, salt)
    return text


# --- Chiffrement (bibliothèque standard de Python : rien à installer sur la box) -----------------
#
# Clé : PBKDF2-HMAC-SHA256 du code de partage (sel aléatoire gardé dans le gist).
# Données : compressées, puis chiffrées par un flot SHAKE-256 (clé + nombre aléatoire à usage
# unique) et signées par HMAC-SHA256 : une donnée modifiée ou un mauvais code sont refusés.

def new_code():
    """12 chiffres au hasard : faciles à taper à la télécommande, longs à deviner."""
    return '%012d' % (int(base64.b16encode(os.urandom(8)), 16) % 10 ** 12)


def show_code(code):
    """« 123456789012 » -> « 1234-5678-9012 »."""
    code = clean_code(code)
    return '-'.join(code[i:i + 4] for i in range(0, len(code), 4))


def clean_code(text):
    return ''.join(c for c in (text or '') if c.isdigit())


def derive_key(code, salt):
    return hashlib.pbkdf2_hmac('sha256', clean_code(code).encode('ascii'), salt, KDF_ROUNDS, 64)


def _xor(data, stream):
    if not data:
        return b''
    return (int.from_bytes(data, 'big') ^ int.from_bytes(stream, 'big')).to_bytes(len(data), 'big')


def _b64(raw):
    return base64.b64encode(raw).decode('ascii')


def seal(data, key, salt):
    """Données partagées -> texte du gist (illisible sans le code de partage)."""
    plain = zlib.compress(json.dumps(data, ensure_ascii=False, separators=(',', ':'),
                                     sort_keys=True).encode('utf-8'), 9)
    nonce = os.urandom(16)
    cipher = _xor(plain, hashlib.shake_256(b'raketa-flow|' + key[:32] + nonce).digest(len(plain)))
    tag = hmac.new(key[32:], nonce + cipher, hashlib.sha256).digest()
    return json.dumps({'format': SEALED, 'salt': _b64(salt), 'data': _b64(nonce + cipher + tag)},
                      separators=(',', ':'))


def sealed_salt(text):
    """Sel du gist s'il est chiffré, sinon None (gist vide ou ancien format en clair)."""
    try:
        doc = json.loads(text) if text else {}
    except ValueError:
        return None
    if isinstance(doc, dict) and doc.get('format') == SEALED:
        try:
            return base64.b64decode(doc.get('salt') or '')
        except (TypeError, ValueError):
            raise CodeError('gist abîmé')
    return None


def unseal(text, key):
    """Texte du gist -> données partagées ; CodeError si le code n'est pas le bon."""
    try:
        doc = json.loads(text) if text else {}
    except ValueError:
        doc = {}
    if not isinstance(doc, dict) or doc.get('format') != SEALED:
        return _clean(doc)                         # gist vide (ou en clair) : rien de secret
    if not key:
        raise CodeError('code de partage inconnu sur cette box')
    try:
        raw = base64.b64decode(doc.get('data') or '')
    except (TypeError, ValueError):
        raise CodeError('gist abîmé')
    nonce, cipher, tag = raw[:16], raw[16:-32], raw[-32:]
    if len(raw) < 48 or not hmac.compare_digest(hmac.new(key[32:], nonce + cipher, hashlib.sha256).digest(), tag):
        raise CodeError('code de partage différent')
    plain = _xor(cipher, hashlib.shake_256(b'raketa-flow|' + key[:32] + nonce).digest(len(cipher)))
    try:
        return _clean(json.loads(zlib.decompress(plain).decode('utf-8')))
    except (ValueError, zlib.error):
        raise CodeError('gist abîmé')


def _secret():
    """(clé, sel) de la box, ou (None, None) avant le code de partage."""
    try:
        key, salt = bytes.fromhex(settings.get('sync_key')), bytes.fromhex(settings.get('sync_salt'))
    except ValueError:
        return None, None
    return (key, salt) if len(key) == 64 and salt else (None, None)


def _remember_code(code, salt):
    settings.put('sync_code', clean_code(code))
    settings.put('sync_salt', salt.hex())
    settings.put('sync_key', derive_key(code, salt).hex())


def with_hosts(data, hosts, now=None):
    """Hébergeurs de cette box ajoutés à l'envoi (les plus récents gagnent)."""
    return merge(data, {'hosts': hosts or {}}, now)


def fill_hosts(local, shared):
    """Ce que les autres box savent d'un hébergeur, quand cette box en sait moins (moins d'essais)."""
    out = dict(local or {})
    for host, entry in (shared or {}).items():
        mine = out.get(host)
        if not mine or mine.get('tries', 0) < entry.get('tries', 0):
            out[host] = dict(entry)
    return out


def note(data, part, key, value, now=None):
    """Nouvelle info pour un titre : un lien (dict path/info), un torrent ou une source écartée (id)."""
    now = int(now or time.time())
    data = _clean(data)
    if part == 'links':
        data['links'][key] = {'path': value.get('path') or '', 'info': value.get('info') or {}, 'at': now}
        if value.get('gone'):
            data['links'][key]['gone'] = value['gone']
    elif part == 'torrents':
        data['torrents'][key] = {'entry': value.get('entry') or {}, 'at': now}
        if value.get('gone'):
            data['torrents'][key]['gone'] = value['gone']
    elif part == 'bad':
        data['bad'].setdefault(key, {})[value] = now
    return prune(_clean(data), now)


# --- Fichiers sur la box --------------------------------------------------------------------------

def _paths():
    from . import kodi
    return kodi.profile_path('sync', 'shared.json'), kodi.profile_path('sync', 'meta.json')


def _read(path, default):
    from . import store
    value = store._read(path, default)
    return value if isinstance(value, dict) else default


def load_shared():
    """Données partagées connues de cette box (relues seulement si le fichier a changé)."""
    path = _paths()[0]
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        return empty()
    with _MEMO_LOCK:
        if _MEMO.get('stamp') == stamp and _MEMO.get('path') == path:
            return _MEMO['data']
    data = _clean(_read(path, {}))
    with _MEMO_LOCK:
        _MEMO.update(stamp=stamp, path=path, data=data)
    return data


def _save_shared(data):
    from . import store
    store._write(_paths()[0], data)


def _meta():
    return _read(_paths()[1], {})


def _save_meta(**fields):
    from . import store
    path = _paths()[1]
    with store.locked(path):
        meta = _read(path, {})
        meta.update(fields)
        store._write(path, meta)
    return meta


# --- Réglages et réseau (remplaçables dans les tests) ---------------------------------------------

class _Settings(object):
    def get(self, key):
        from . import kodi
        return kodi.ADDON.getSetting(key)

    def put(self, key, value):
        from . import kodi
        kodi.set_setting(key, value or '')


settings = _Settings()


def _request(method, url, data=None, headers=None, form=False, timeout=15):
    """(code HTTP, JSON ou None, en-têtes) ; les erreurs de l'API sont aussi du JSON."""
    body = None
    if data is not None:
        body = (urlencode(data) if form else json.dumps(data)).encode('utf-8')
    head = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    if body is not None and not form:
        head['Content-Type'] = 'application/json'
    head.update(headers or {})
    request = Request(url, data=body, headers=head)
    request.get_method = lambda: method
    try:
        response = urlopen(request, timeout=timeout)
        status = response.getcode()
    except HTTPError as error:
        response, status = error, error.code
    try:
        raw = response.read(4 * 1024 * 1024)
        answer_headers = dict((k.lower(), v) for k, v in (response.headers or {}).items())
    finally:
        response.close()
    try:
        return status, json.loads(raw.decode('utf-8')) if raw else None, answer_headers
    except ValueError:
        return status, None, answer_headers


http = _request


def client_id():
    return (settings.get('sync_client_id') or CLIENT_ID).strip()


def linked():
    """Box reliée : accès GitHub et code de partage connus."""
    return bool(settings.get('sync_token')) and bool(settings.get('sync_key'))


def _api(method, path, data=None, etag=None):
    head = {'Authorization': 'Bearer ' + settings.get('sync_token'),
            'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    if etag:
        head['If-None-Match'] = etag
    status, answer, headers = http(method, API + path, data, head)
    if status in (401, 403) and not (status == 403 and headers.get('x-ratelimit-remaining') == '0'):
        raise SyncError('accès refusé par GitHub (%d)' % status, status)
    if status >= 400:
        raise SyncError('GitHub a répondu %d' % status, status)
    return status, answer, headers


# --- Connexion par code (github.com/login/device) -------------------------------------------------

def start_login():
    """{'code', 'url', 'device', 'interval', 'expires_in'} ou None."""
    status, answer, _ = http('POST', DEVICE_URL, {'client_id': client_id(), 'scope': 'gist'}, form=True)
    if status != 200 or not isinstance(answer, dict) or not answer.get('device_code'):
        error = (answer or {}).get('error') if isinstance(answer, dict) else ''
        raise SyncError(error or 'pas de code (%d)' % status, status)
    return {'code': answer['user_code'], 'url': answer.get('verification_uri') or 'https://github.com/login/device',
            'device': answer['device_code'], 'interval': int(answer.get('interval') or 5),
            'expires_in': int(answer.get('expires_in') or 900)}


def poll_login(start):
    """True : relié ; False : pas encore ; 'slow' : attendre plus ; SyncError : refusé ou expiré."""
    status, answer, _ = http('POST', TOKEN_URL, {'client_id': client_id(), 'device_code': start['device'],
                                                 'grant_type': GRANT}, form=True)
    answer = answer if isinstance(answer, dict) else {}
    if answer.get('access_token'):
        settings.put('sync_token', answer['access_token'])
        return True
    error = answer.get('error') or ''
    if error == 'authorization_pending':
        return False
    if error == 'slow_down':
        return 'slow'
    raise SyncError(error or 'réponse %d' % status, status)


def account_name():
    _, answer, _ = _api('GET', 'user')
    return (answer or {}).get('login') or ''


# --- Gist ---------------------------------------------------------------------------------------

def find_gist():
    """Le gist de partage du compte (créé par une autre box), sinon ''."""
    for page in range(1, 4):
        _, answer, _ = _api('GET', 'gists?per_page=100&page=%d' % page)
        if not isinstance(answer, list):
            break
        for gist in answer:
            if isinstance(gist, dict) and FILE in (gist.get('files') or {}):
                return gist.get('id') or ''
        if len(answer) < 100:
            break
    return ''


def create_gist(data):
    key, salt = _secret()
    if not key:
        raise CodeError('code de partage inconnu sur cette box')
    _, answer, _ = _api('POST', 'gists', {'description': DESCRIPTION, 'public': False,
                                          'files': {FILE: {'content': encode(data, key, salt)}}})
    gist = (answer or {}).get('id') or ''
    if not gist:
        raise SyncError('gist non créé')
    return gist


def gist_id():
    """Gist retenu sur la box, sinon celui du compte, sinon un nouveau."""
    gist = settings.get('sync_gist')
    if gist:
        return gist
    gist = find_gist() or create_gist(load_shared())
    settings.put('sync_gist', gist)
    return gist


def read_gist(gist, etag=None):
    """(texte du fichier de partage ou None si inchangé depuis etag, nouvel etag)."""
    try:
        status, answer, headers = _api('GET', 'gists/' + gist, etag=etag)
    except SyncError as error:
        if error.status == 404:                   # gist supprimé : on en refera un
            settings.put('sync_gist', '')
        raise
    if status == 304:
        return None, etag
    entry = ((answer or {}).get('files') or {}).get(FILE) or {}
    text = entry.get('content') or ''
    if entry.get('truncated') and (entry.get('raw_url') or '').startswith('https://gist.githubusercontent.com/'):
        raw_status, raw, _ = http('GET', entry['raw_url'], headers={'Authorization': 'Bearer ' + settings.get('sync_token')})
        if raw_status == 200 and isinstance(raw, dict):
            text = json.dumps(raw)
    return text, headers.get('etag')


def fetch_remote(etag=None):
    """(données du gist déchiffrées, ou None si inchangé depuis etag, nouvel etag)."""
    text, etag = read_gist(gist_id(), etag)
    if text is None:
        return None, etag
    return unseal(text, _secret()[0]), etag


def join_or_create(ask_code, tell_code, reset_ok=lambda: False, tries=3):
    """Après la connexion GitHub. Gist d'une autre box : son code de partage est demandé
    (ask_code(essai) -> chiffres, '' pour abandonner). Sinon : nouveau gist et nouveau code,
    montré par tell_code(code). Code oublié : reset_ok() peut tout recommencer. True : box prête."""
    gist = find_gist()
    if gist:
        text, _ = read_gist(gist)
        salt = sealed_salt(text)
        if salt is not None:
            for attempt in range(tries):
                code = clean_code(ask_code(attempt))
                if not code:
                    return False
                try:
                    unseal(text, derive_key(code, salt))
                except CodeError:
                    continue
                _remember_code(code, salt)
                settings.put('sync_gist', gist)
                return True
            if not reset_ok():
                return False
        code, salt = new_code(), os.urandom(16)
        _remember_code(code, salt)
        key = derive_key(code, salt)
        _api('PATCH', 'gists/' + gist, {'files': {FILE: {'content': encode(empty(), key, salt)}}})
        settings.put('sync_gist', gist)
        tell_code(code)
        return True
    code, salt = new_code(), os.urandom(16)
    _remember_code(code, salt)
    settings.put('sync_gist', create_gist(load_shared()))
    tell_code(code)
    return True


# --- Synchronisation ----------------------------------------------------------------------------

_SYNC_LOCK = threading.Lock()


def _local_hosts():
    try:
        from . import hoststats
        return hoststats.load_local()
    except Exception:
        return {}


def pull(force=False, now=None):
    """Nouveautés des autres box -> cette box. True si quelque chose est à renvoyer."""
    if not linked():
        return False
    from . import store
    now = int(now or time.time())
    meta = _meta()
    with _SYNC_LOCK:
        remote, etag = fetch_remote(None if force else meta.get('etag'))
        shared_path = _paths()[0]
        with store.locked(shared_path):
            local = load_shared()
            if remote is None:                   # rien de neuf sur GitHub
                merged, differs = local, False
            else:
                merged = merge(remote, local, now)
                differs = not same_content(merged, remote)
            _save_shared(merged)
    pending = differs or bool(meta.get('dirty'))
    _save_meta(etag=etag, pulled_at=now, error='', dirty=now if pending else 0,
               links=len(merged['links']), torrents=len(merged['torrents']))
    return pending


def push(now=None):
    """Ce que cette box a appris -> le gist (fusionné avec ce qu'il contient déjà)."""
    if not linked():
        return False
    from . import store
    now = int(now or time.time())
    meta = _meta()
    dirty_at = meta.get('dirty') or 0
    with _SYNC_LOCK:
        remote, etag = fetch_remote(None)        # toujours la version du moment : rien n'est perdu
        shared_path = _paths()[0]
        with store.locked(shared_path):
            merged = merge(remote, load_shared(), now)
            hosts_due = now - (meta.get('hosts_at') or 0) >= HOSTS_EVERY
            outgoing = with_hosts(merged, _local_hosts(), now)
            if not same_content(outgoing, remote) or hosts_due:
                key, salt = _secret()
                if not key:
                    raise CodeError('code de partage inconnu sur cette box')
                _, answer, headers = _api('PATCH', 'gists/' + gist_id(),
                                          {'files': {FILE: {'content': encode(outgoing, key, salt)}}})
                etag = (headers or {}).get('etag') or ''
                meta['hosts_at'] = now
            _save_shared(outgoing)
    fields = dict(etag=etag, pushed_at=now, error='', hosts_at=meta.get('hosts_at', 0),
                  links=len(outgoing['links']), torrents=len(outgoing['torrents']))
    if _meta().get('dirty', 0) == dirty_at:      # rien de nouveau noté pendant l'envoi
        fields['dirty'] = 0
    _save_meta(**fields)
    return True


def _mark_dirty(now):
    _save_meta(dirty=now)
    try:
        from . import kodi
        kodi.HOME.setProperty(DIRTY, str(now))
    except Exception:
        pass


def _note(part, key, value):
    """Retenu sur la box tout de suite ; envoyé par le service un peu plus tard."""
    if not key or not linked():
        return
    try:
        from . import store
        now = int(time.time())
        path = _paths()[0]
        with store.locked(path):
            _save_shared(note(load_shared(), part, key, value, now))
        _mark_dirty(now)
    except Exception as error:
        _log('Partage : %s' % error)


REFRESH_AFTER = 7 * 24 * 3600     # un lien déjà partagé n'est renvoyé qu'une fois par semaine


def _already_shared(part, key, field, value):
    entry = load_shared()[part].get(key) or {}
    return entry.get(field) == value and entry.get('at', 0) >= time.time() - REFRESH_AFTER


def note_link(key, path, info=None):
    if not key or not _safe_link(path) or not linked():
        return
    if not _already_shared('links', key, 'path', path):
        _note('links', key, {'path': path, 'info': info or {}})


def drop_link(key):
    """Le lien partagé pour ce titre ne marche plus : les autres box le sauront."""
    gone = (load_shared()['links'].get(key) or {}).get('path')
    if gone:
        _note('links', key, {'path': '', 'gone': gone})


def note_torrent(key, entry):
    if not key or not entry or not (entry.get('play') or '').startswith(TORRENT_PREFIX) or not linked():
        return
    entry = dict((k, v) for k, v in entry.items() if isinstance(v, (str, int, float)))
    if not _already_shared('torrents', key, 'entry', _clean({'torrents': {key: {'entry': entry, 'at': 1}}})
                           ['torrents'].get(key, {}).get('entry')):
        _note('torrents', key, {'entry': entry})


def drop_torrent(key):
    gone = ((load_shared()['torrents'].get(key) or {}).get('entry') or {}).get('play')
    if gone:
        _note('torrents', key, {'entry': {}, 'gone': gone})


def note_bad(key, ident):
    if ident:
        _note('bad', key, ident)


def shared_link(key):
    """{'path', 'info'} trouvé par une autre box pour ce titre, sinon None."""
    if not key or not linked() or not _use_shared():
        return None
    entry = load_shared()['links'].get(key) or {}
    return {'path': entry['path'], 'info': dict(entry.get('info') or {})} if entry.get('path') else None


def shared_torrent(key):
    if not key or not linked() or not _use_shared():
        return None
    entry = load_shared()['torrents'].get(key) or {}
    return dict(entry['entry']) if entry.get('entry') else None


def shared_bad(key):
    if not key:
        return set()
    try:
        return set(load_shared()['bad'].get(key) or {})
    except Exception:
        return set()


def shared_hosts():
    try:
        return load_shared()['hosts']
    except Exception:
        return {}


def _use_shared():
    value = settings.get('sync_links')
    return value != 'false'


def _log(message):
    try:
        from . import kodi
        kodi.log(message)
    except Exception:
        pass


# --- Service : quand synchroniser ---------------------------------------------------------------

def due(now=None, playing=False):
    """'push', 'pull' ou '' (appelé souvent par le service : ne lit qu'un petit fichier)."""
    if not linked():
        return ''
    now = int(now or time.time())
    from . import kodi
    flag = kodi.HOME.getProperty(DIRTY)
    meta = _meta()
    dirty = meta.get('dirty') or (int(flag) if flag.isdigit() else 0)
    if dirty and now - dirty >= PUSH_DELAY and now - (meta.get('failed_at') or 0) >= 300:
        return 'push'
    if not playing and now - (meta.get('pulled_at') or 0) >= PULL_EVERY \
            and now - (meta.get('failed_at') or 0) >= 300:
        return 'pull'
    return ''


def run_due(job):
    """Dans un fil du service ; une erreur est notée, jamais gênante pour la lecture."""
    from . import kodi
    try:
        if job == 'pull':
            if pull():
                push()
        elif job == 'push':
            push()
        kodi.HOME.clearProperty(DIRTY)
    except Exception as error:
        status = getattr(error, 'status', 0)
        _save_meta(failed_at=int(time.time()), error=str(error)[:120])
        _log('Partage entre box : %s' % error)
        if status == 401:
            settings.put('sync_token', '')           # accès retiré sur GitHub : il faut relier la box
            kodi.notify(kodi.T(33340), ms=8000)
        elif isinstance(error, CodeError):
            unlink()                                 # partage recommencé ailleurs avec un autre code
            kodi.notify(kodi.T(33351), ms=8000)


# --- Fenêtre « Partage entre mes box » ----------------------------------------------------------

def manage():
    import xbmcgui
    from . import kodi
    from .kodi import T
    while True:
        if not linked():
            options = [T(33332)] + ([] if CLIENT_ID else [T(33339)])
            choice = xbmcgui.Dialog().select(T(33331), options)
            if choice == 0:
                link_box()
                continue
            if choice == 1:
                _ask_client_id()
                continue
            return
        meta = _meta()
        state = T(33335) % (settings.get('sync_user') or 'GitHub', meta.get('links', 0), meta.get('torrents', 0))
        choice = xbmcgui.Dialog().select(T(33331), [state, T(33350), T(33336), T(33337)])
        if choice < 0:
            return
        if choice == 1:
            xbmcgui.Dialog().ok(T(33331), T(33347) % show_code(settings.get('sync_code')))
        elif choice == 2:
            _sync_now()
        elif choice == 3 and xbmcgui.Dialog().yesno(T(33331), T(33338)):
            unlink()
            kodi.notify(T(33341))


def _ask_client_id():
    import xbmcgui
    from .kodi import T
    value = xbmcgui.Dialog().input(T(33339), client_id())
    if value.strip():
        settings.put('sync_client_id', value.strip())
    return bool(value.strip())


def link_box():
    """Code sur github.com/login/device, puis gist trouvé (autre box) ou créé, puis échange."""
    import xbmc
    import xbmcgui
    from . import kodi
    from .kodi import T
    if not client_id():
        xbmcgui.Dialog().ok(T(33331), T(33342))
        if not _ask_client_id():
            return False
    try:
        start = start_login()
    except Exception as error:
        _log('Partage, connexion : %s' % error)
        xbmcgui.Dialog().ok(T(33331), T(33343))
        return False
    dialog = xbmcgui.DialogProgress()
    url = start['url'].replace('https://', '').rstrip('/')
    dialog.create(T(33331), T(33333) % (url, start['code']))
    monitor = xbmc.Monitor()
    begin, interval, done = time.time(), start['interval'], False
    try:
        while time.time() - begin < start['expires_in']:
            left = start['expires_in'] - (time.time() - begin)
            dialog.update(int(100 * left / start['expires_in']), T(33333) % (url, start['code']))
            if dialog.iscanceled() or monitor.waitForAbort(interval):
                return False
            try:
                answer = poll_login(start)
            except SyncError as error:
                _log('Partage, connexion : %s' % error)
                break
            except Exception as error:           # coupure passagère : on redemande au tour suivant
                _log('Partage, connexion : %s' % error)
                continue
            if answer == 'slow':
                interval += 5
            elif answer:
                done = True
                break
    finally:
        dialog.close()
    if not done:
        xbmcgui.Dialog().ok(T(33331), T(33343))
        return False
    try:
        settings.put('sync_user', account_name())
        settings.put('sync_gist', '')
        ready = join_or_create(
            ask_code=lambda attempt: xbmcgui.Dialog().numeric(0, T(33348) if not attempt else T(33349)),
            tell_code=lambda code: xbmcgui.Dialog().ok(T(33331), T(33347) % show_code(code)),
            reset_ok=lambda: xbmcgui.Dialog().yesno(T(33331), T(33353)))
    except Exception as error:
        _log('Partage, gist : %s' % error)
        ready = False
    if not ready:
        unlink()
        xbmcgui.Dialog().ok(T(33331), T(33352))
        return False
    try:
        pull(force=True)
        push()
    except Exception as error:
        _log('Partage, premier échange : %s' % error)
    meta = _meta()
    kodi.notify(T(33334) % meta.get('links', 0), ms=6000)
    return True


def _sync_now():
    import xbmcgui
    from . import kodi
    from .kodi import T
    try:
        pull(force=True)
        push()
        meta = _meta()
        kodi.notify(T(33334) % meta.get('links', 0), ms=5000)
    except Exception as error:
        _log('Partage : %s' % error)
        xbmcgui.Dialog().ok(T(33331), T(33343))


def unlink():
    """La box n'échange plus rien ; le gist reste sur GitHub pour les autres box."""
    for key in ('sync_token', 'sync_gist', 'sync_user', 'sync_code', 'sync_key', 'sync_salt'):
        settings.put(key, '')
    for path in _paths():
        try:
            os.remove(path)
        except OSError:
            pass
    with _MEMO_LOCK:
        _MEMO.clear()
