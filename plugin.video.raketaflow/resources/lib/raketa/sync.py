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
from urllib.parse import parse_qs, unquote_plus, urlsplit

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
BOXES_MAX = 20                  # box et téléphones reliés, montrés dans « Mes box reliées »
LINK_MAX_AGE = 60 * 24 * 3600
BAD_MAX_AGE = 60 * 24 * 3600
GONE_MAX_AGE = LINK_MAX_AGE      # « ce lien ne marche plus » : gardé aussi longtemps qu'un lien
                                 # (une box éteinte un mois ne fait pas revenir un lien mort)
SKEW = 3600                      # horloges des box un peu décalées : « mort » (annoncé par une
                                 # AUTRE box) gagne sur ce même lien
SIZE_MAX = 900 * 1024            # GitHub coupe un fichier de gist au-delà de 1 Mo
KDF_ROUNDS = 200000              # code de partage -> clé : lent exprès (essais au hasard découragés)
SEALED = 'raketa-1'
PULL_EVERY = 30 * 60
PUSH_DELAY = 20                  # on attend un peu : plusieurs épisodes d'affilée, un seul envoi
HOSTS_EVERY = 24 * 3600
DIRTY = 'raketa.sync.dirty'      # propriété de l'accueil : quelque chose est à envoyer
# Ce qui relie la box : gardé dans sync/link.json (à côté des réglages, jamais envoyé ni écrit dans le
# journal).
LINK_KEYS = ('sync_token', 'sync_refresh', 'sync_expires', 'sync_user', 'sync_gist', 'sync_code', 'sync_key',
             'sync_salt')
FILE_ONLY = ('sync_refresh', 'sync_expires')     # jamais dans les réglages de Kodi
# GitHub coupe l'accès d'une box au bout de 8 h (« Expire user access tokens », coché d'office depuis
# août 2026) et donne avec lui de quoi en demander un nouveau, une seule fois, pendant 6 mois.
RENEW_BEFORE = 600               # renouvelé 10 min avant la fin
RENEW_TIMEOUT = 40               # une réponse perdue coûte l'accès : on lui laisse le temps d'arriver
RENEW_REFUSED = ('bad_refresh_token', 'invalid_grant', 'incorrect_client_credentials', 'unauthorized_client',
                 'unsupported_grant_type')
REFUSED_AGAIN = 300              # GitHub refuse encore 5 min plus tard : l'accès est vraiment retiré
CHANGED_AGAIN = 300              # idem pour un code de partage changé sur une autre box
LINK_PREFIX = 'plugin://plugin.video.vstream/'
TORRENT_PREFIX = 'plugin://plugin.video.elementum/'
TORRENT_PLAY = TORRENT_PREFIX + 'play?'
INFO_KEYS = ('host', 'lang', 'height', 'site', 'hdr', 'audio', 'cam')   # ce que player retient d'un lien
TORRENT_KEYS = ('name', 'provider', 'seeds', 'peers', 'size', 'height', 'lang', 'hash', 'uri', 'play', 'label')

_MEMO = {}
_MEMO_LOCK = threading.Lock()


class SyncError(Exception):
    """Réponse inattendue de GitHub (le message ne contient jamais la clé)."""

    def __init__(self, message, status=0, refused=False):
        Exception.__init__(self, message)
        self.status = status
        self.refused = refused        # GitHub refuse l'accès (pas une limite de débit passagère)


class CodeError(SyncError):
    """Données chiffrées avec un autre code de partage (ou abîmées), ou code inconnu sur la box.
    kind : 'changed' (sel du gist changé : partage recommencé ailleurs), 'unknown' (pas de code sur
    cette box), 'different' (signature fausse), 'damaged' (contenu abîmé)."""

    def __init__(self, message, kind='damaged'):
        SyncError.__init__(self, message)
        self.kind = kind


# --- Données partagées (pur, sans réseau ni Kodi) -----------------------------------------------

def empty():
    return {'v': VERSION, 'links': {}, 'torrents': {}, 'bad': {}, 'hosts': {}, 'boxes': {}}


_LABEL_DROP = re.compile(r'[\x00-\x1f\x7f\[\]]')


def _label(value):
    """Nom d'une box venu du gist : texte simple et court (affiché tel quel dans Kodi)."""
    if not isinstance(value, str):
        return ''
    return _LABEL_DROP.sub('', value).strip()[:40]


def _when(value):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0


_UNSAFE = re.compile(r'[#|\s\x00-\x1f\x7f]')


def _vstream_params(path):
    """Les paramètres tels que vStream les lit (inputParameterHandler : découpe sur « & » et « = »,
    le dernier gagne), ou None si vStream ne saurait pas les lire."""
    if not (isinstance(path, str) and path.startswith(LINK_PREFIX)) or len(path) > 8000 or _UNSAFE.search(path):
        return None
    head, _, query = path.partition('?')
    if head.rstrip('/') != LINK_PREFIX.rstrip('/') or not query:
        return None
    params, seen = {}, []
    for part in query.replace(' & ', ' ').split('&'):
        pieces = part.split('=')
        if len(pieces) != 2:
            return None
        seen.append(pieces[0])
        params[pieces[0]] = unquote_plus(pieces[1])
    if seen.count('site') != 1 or seen.count('function') != 1:
        return None
    return params


def _safe_link(path):
    """vStream exécute tel quel son paramètre « function » : seul un lien de lecture d'hébergeur
    (site=cHosterGui, function=play), le seul que Raketa Flow retient, peut venir d'une autre box."""
    params = _vstream_params(path)
    return bool(params) and params.get('site') == 'cHosterGui' and params.get('function') == 'play'


def _safe_torrent(play):
    """Lecture Elementum d'un aimant, d'un .torrent en ligne ou d'une empreinte, rien d'autre."""
    if not (isinstance(play, str) and play.startswith(TORRENT_PLAY)) or len(play) > 8000 or _UNSAFE.search(play):
        return False
    query = parse_qs(urlsplit(play).query, keep_blank_values=True)
    uri = query.get('uri') or []
    if len(uri) != 1:
        return False
    uri = uri[0]
    return uri.startswith('magnet:?xt=urn:btih:') or uri.startswith(('http://', 'https://')) \
        or bool(re.match(r'^[0-9a-fA-F]{40}$', uri))


def _fields(entry, keys):
    """Champs connus seulement, textes courts et nombres (rien qui change le comportement)."""
    out = {}
    for key in keys:
        value = entry.get(key)
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, (int, float)):
            if value == value and abs(value) < 1e12:          # ni NaN ni infini
                out[key] = int(value) if isinstance(value, int) else float(value)
        elif isinstance(value, str) and value:
            out[key] = value[:8000 if key in ('play', 'uri') else 200]
    return out


def _box(entry):
    box = entry.get('box')
    return box[:16] if isinstance(box, str) else ''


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
        info = _fields(entry.get('info') if isinstance(entry.get('info'), dict) else {}, INFO_KEYS)
        out['links'][key] = {'path': path, 'info': info, 'at': _when(entry.get('at'))}
        if _box(entry):
            out['links'][key]['box'] = _box(entry)
        if not path and isinstance(entry.get('gone'), str):
            out['links'][key]['gone'] = entry['gone'][:8000]
    for key, entry in (data.get('torrents') or {}).items() if isinstance(data.get('torrents'), dict) else ():
        if not isinstance(entry, dict) or not _when(entry.get('at')):
            continue
        torrent = entry.get('entry') if isinstance(entry.get('entry'), dict) else {}
        if torrent and not _safe_torrent(torrent.get('play')):
            continue
        torrent = _fields(torrent, TORRENT_KEYS)
        out['torrents'][key] = {'entry': torrent, 'at': _when(entry.get('at'))}
        if _box(entry):
            out['torrents'][key]['box'] = _box(entry)
        if not torrent and isinstance(entry.get('gone'), str):
            out['torrents'][key]['gone'] = entry['gone'][:8000]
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
            except (TypeError, ValueError, OverflowError):
                continue
            if any(v != v or abs(v) > 1e9 for v in out['hosts'][host].values()):
                del out['hosts'][host]                 # NaN ou valeur absurde : ignoré
    for box, entry in (data.get('boxes') or {}).items() if isinstance(data.get('boxes'), dict) else ():
        if not (isinstance(box, str) and 0 < len(box) <= 16 and box.isalnum()) or not isinstance(entry, dict):
            continue
        if not _when(entry.get('at')):
            continue
        out['boxes'][box] = {'name': _label(entry.get('name')) or 'Box', 'at': _when(entry.get('at'))}
        if entry.get('off'):
            out['boxes'][box]['off'] = 1
    return out


def _ident(part, entry):
    if part == 'links':
        return entry.get('path') or ''
    if part == 'torrents':
        return (entry.get('entry') or {}).get('play') or ''
    return ''


def _pick(part, first, second):
    """Deux infos pour un titre : la plus récente. « Ce lien ne marche plus » annoncé par une autre
    box l'emporte sur ce même lien annoncé jusqu'à une heure plus tard (horloges des box un peu
    décalées) ; la box qui retrouve elle-même un lien qu'elle avait déclaré mort a le dernier mot."""
    for gone, alive in ((first, second), (second, first)):
        if gone.get('gone') and gone['gone'] == _ident(part, alive):
            if bool(_box(gone)) and _box(gone) == _box(alive):
                # même box : le plus récent ; à la même seconde, le lien retrouvé gagne
                return gone if gone.get('at', 0) > alive.get('at', 0) else alive
            return gone if gone.get('at', 0) >= alive.get('at', 0) - SKEW else alive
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
    boxes = dict((k, e) for k, e in data.get('boxes', {}).items() if e['at'] >= now - LINK_MAX_AGE)
    return {'v': VERSION, 'links': _keep_newest(links, LINKS_MAX),
            'torrents': _keep_newest(torrents, TORRENTS_MAX), 'bad': bad,
            'hosts': _keep_newest(dict(data['hosts']), HOSTS_MAX), 'boxes': _keep_newest(boxes, BOXES_MAX)}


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
                  'hosts': _newest(first['hosts'], second['hosts']),
                  'boxes': _newest(first['boxes'], second['boxes'])}, now)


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
            salt = base64.b64decode(doc.get('salt') or '', validate=True)
        except (TypeError, ValueError):
            raise CodeError('gist abîmé', 'damaged')
        if len(salt) < 8:
            raise CodeError('gist abîmé', 'damaged')
        return salt
    return None


def unseal(text, key):
    """Texte du gist -> données partagées ; CodeError si le code n'est pas le bon."""
    try:
        doc = json.loads(text) if text else {}
    except ValueError:
        doc = {}
    if not isinstance(doc, dict) or doc.get('format') != SEALED:
        # Gist vide, ou texte non chiffré : rien n'en est jamais repris (seul ce qui est signé avec
        # le code de partage compte) ; le prochain envoi le remplace.
        if text and text.strip():
            _log('Partage : contenu non chiffré du gist ignoré')
        return empty()
    if not key:
        raise CodeError('code de partage inconnu sur cette box', 'unknown')
    try:
        raw = base64.b64decode(doc.get('data') or '')
    except (TypeError, ValueError):
        raise CodeError('gist abîmé', 'damaged')
    nonce, cipher, tag = raw[:16], raw[16:-32], raw[-32:]
    if len(raw) < 48 or not hmac.compare_digest(hmac.new(key[32:], nonce + cipher, hashlib.sha256).digest(), tag):
        raise CodeError('code de partage différent', 'different')
    plain = _xor(cipher, hashlib.shake_256(b'raketa-flow|' + key[:32] + nonce).digest(len(cipher)))
    try:
        return _clean(json.loads(zlib.decompress(plain).decode('utf-8')))
    except (ValueError, zlib.error):
        raise CodeError('gist abîmé', 'damaged')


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


def with_box(data, now=None, leaving=False):
    """Cette box (son nom, son dernier échange) ajoutée à l'envoi : « Mes box reliées »."""
    entry = {'name': box_name(), 'at': int(now or time.time())}
    if leaving:
        entry['off'] = 1
        known = (data.get('boxes') or {}).get(_box_id()) or {}
        entry['at'] = max(entry['at'], known.get('at', 0) + 1)   # le départ gagne, même à la même seconde
    return merge(data, {'boxes': {_box_id(): entry}}, now)


def _box_due(data, now):
    """Cette box absente de la liste du gist, renommée, ou plus annoncée depuis un jour."""
    entry = (data.get('boxes') or {}).get(_box_id())
    return (not entry or bool(entry.get('off')) or entry.get('name') != box_name()
            or now - entry.get('at', 0) >= HOSTS_EVERY)


def box_name():
    """Nom de cette box dans « Mes box reliées » : choisi par l'utilisateur, sinon « Box 3F2A »."""
    name = _label(settings.get('sync_box_name'))
    if name:
        return name
    try:
        import xbmc
        from .kodi import T
        base = T(33361) if xbmc.getCondVisibility('Skin.HasSetting(raketa_touch)') else T(33360)
    except Exception:
        base = ''
    return '%s %s' % (_label(base) or 'Box', _box_id()[:4].upper())


def fill_hosts(local, shared):
    """Ce que les autres box savent d'un hébergeur, quand cette box en sait moins (moins d'essais)."""
    out = dict(local or {})
    for host, entry in (shared or {}).items():
        mine = out.get(host)
        if not mine or mine.get('tries', 0) < entry.get('tries', 0):
            # Fiabilité de l'hébergeur : celle des autres box. Son temps de démarrage, lui, dépend
            # de la box (une Mi Box 2 est plus lente) : jamais plus court que celui d'ici.
            out[host] = dict(entry, start=(mine or {}).get('start', 0) and
                             max((mine or {}).get('start', 0), entry.get('start', 0)))
    return out


def note(data, part, key, value, now=None):
    """Nouvelle info pour un titre : un lien (dict path/info), un torrent ou une source écartée (id)."""
    now = int(now or time.time())
    data = _clean(data)
    if part == 'links':
        data['links'][key] = {'path': value.get('path') or '', 'info': value.get('info') or {}, 'at': now}
    elif part == 'torrents':
        data['torrents'][key] = {'entry': value.get('entry') or {}, 'at': now}
    if part in ('links', 'torrents'):
        for field in ('gone', 'box'):
            if value.get(field):
                data[part][key][field] = value[field]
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
    return _update_meta(lambda meta: meta.update(fields))


def _update_meta(change):
    """Lire, changer et réécrire meta.json sous un seul verrou (service et lecteur y écrivent)."""
    from . import store
    path = _paths()[1]
    with store.locked(path):
        meta = _read(path, {})
        change(meta)
        store._write(path, meta)
    return meta


def _box_id():
    """Identifiant de cette box dans le partage (pour savoir qui a annoncé un lien mort)."""
    box = _meta().get('box')
    if not box:
        box = base64.b16encode(os.urandom(4)).decode('ascii').lower()
        _update_meta(lambda meta: meta.setdefault('box', box))
        box = _meta().get('box') or box
    return box


# --- Réglages et réseau (remplaçables dans les tests) ---------------------------------------------

class _Settings(object):
    """Réglages du partage. Ceux du lien (LINK_KEYS) vivent dans sync/link.json, écrit d'un seul coup :
    les réglages de Kodi, réécrits en entier par n'importe quelle fenêtre ou mise à jour, n'en gardent
    qu'une copie, lue si ce fichier manque."""

    def _raw_get(self, key):
        from . import kodi
        return kodi.get_setting(key)

    def _raw_put(self, key, value):
        from . import kodi
        kodi.set_setting(key, value, secret=key in LINK_KEYS)

    def get(self, key):
        if key in LINK_KEYS:
            saved = _link()
            if saved is not None and key in saved:
                return saved[key] or ''
            if key in FILE_ONLY:
                return ''
        return self._raw_get(key)

    def put(self, key, value):
        self.put_all({key: value or ''})

    def put_all(self, values):
        """Plusieurs valeurs du lien d'un coup (jeton, son renouvellement, son heure de fin)."""
        kept = dict((k, v) for k, v in values.items() if k in LINK_KEYS)
        if kept:
            _keep(kept)
        for key, value in values.items():
            if key not in FILE_ONLY:
                self._raw_put(key, value or '')


settings = _Settings()


def _link_path():
    from . import kodi
    return kodi.profile_path('sync', 'link.json')


_LINK_MEMO = {}


def _read_link(path):
    """Contenu de link.json, None s'il manque, est abîmé ou interdit (il sera refait). OSError si la
    box n'a pas pu l'ouvrir cette fois (à court de fichiers, de mémoire…) : le prendre pour vide
    ferait revenir l'ancien accès des réglages."""
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
    except (FileNotFoundError, PermissionError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _link():
    """Contenu de link.json (relu seulement s'il a changé), None s'il manque ou est abîmé."""
    path = _link_path()
    try:
        stat = os.stat(path)
    except OSError:
        return None
    stamp = (path, stat.st_mtime, stat.st_size, stat.st_ino)
    with _MEMO_LOCK:
        if _LINK_MEMO.get('stamp') == stamp:
            return _LINK_MEMO['data']
    try:
        data = _read_link(path)
    except OSError as error:                     # rien de sûr : l'échange est remis à plus tard
        raise SyncError('lien de la box illisible pour l\'instant : %s' % error)
    if data is not None:
        with _MEMO_LOCK:
            _LINK_MEMO.update(stamp=stamp, data=data)
    return data


def _keep(values, unless_changed=None):
    """Écrit ces valeurs dans link.json, avec celles que la box a déjà. False si rien n'est écrit.
    unless_changed : (clé, valeur) attendue dans le fichier ; autre chose : box déliée ou reliée
    entre-temps, on n'écrit pas."""
    from . import store
    path = _link_path()
    try:
        with store.locked(path):
            saved = _read_link(path)
            if saved is None:                    # premier passage : le lien est encore dans les réglages
                saved = dict((key, settings._raw_get(key) or '') for key in LINK_KEYS if key not in FILE_ONLY)
            if unless_changed and (saved.get(unless_changed[0]) or '') != unless_changed[1]:
                return False
            saved.update(values)
            store._write(path, saved)
        return True
    except Exception as error:
        _log('Partage, lien non enregistré : %s' % error)
        return False


def backup_value(key):
    """Valeur d'un réglage du lien dans link.json ('' si absente)."""
    return ((_link() or {}).get(key) or '') if key in LINK_KEYS else ''


def keep_link():
    """Service, au démarrage : box reliée avant ce fichier (ou fichier illisible) : le lien y est mis."""
    current = dict((key, settings._raw_get(key) or '') for key in LINK_KEYS if key not in FILE_ONLY)
    if _link() is None and _complete(current):
        _keep(current)
        return True
    return False


def _complete(values):
    """Accès GitHub, clé et sel : de quoi échanger avec les autres box."""
    return bool(values.get('sync_token') and values.get('sync_key') and values.get('sync_salt'))


def _journal(text_id, notify=False):
    """Message dans le journal de Raketa Flow (et à l'écran si notify)."""
    try:
        from . import kodi
        text = kodi.T(text_id)
        if notify:
            kodi.notify(text, ms=8000)
        from . import problems
        problems.note_fix(text)
    except Exception as error:
        _log('Partage, journal : %s' % error)


def _request(method, url, data=None, headers=None, form=False, timeout=15):
    """(code HTTP, JSON ou None, en-têtes) ; les erreurs de l'API sont aussi du JSON."""
    from . import kodi
    if kodi.stopping():
        raise IOError('Kodi s\'arrête : partage remis à plus tard')   # (pas 15 s de plus)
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


def _access_values(answer):
    """Accès donné par GitHub, avec de quoi le renouveler s'il a une fin : écrits ensemble."""
    try:
        lasts = int(answer.get('expires_in') or 0)
    except (TypeError, ValueError):
        lasts = 0
    return {'sync_token': answer['access_token'], 'sync_refresh': answer.get('refresh_token') or '',
            'sync_expires': str(int(time.time()) + lasts) if lasts else ''}


def _access():
    """Jeton d'accès, renouvelé d'abord s'il arrive à sa fin."""
    token = settings.get('sync_token')
    ends = settings.get('sync_expires')
    if token and settings.get('sync_refresh') and ends.isdigit() and time.time() >= int(ends) - RENEW_BEFORE:
        return _renew(token)
    return token


def _renew(used):
    """Nouveau jeton d'accès à la place de `used`. Un seul à la fois sur la box (service et fenêtre des
    réglages) : GitHub ne laisse servir chaque renouvellement qu'une fois."""
    from . import store
    with store.locked(_link_path() + '.renew'):
        token, refresh = settings.get('sync_token'), settings.get('sync_refresh')
        if token and token != used:
            return token                         # renouvelé pendant l'attente
        if not refresh:
            raise SyncError('accès GitHub terminé, rien pour le renouveler', 401, refused=True)
        if not _keep({}):
            # Mémoire de la box pleine : le renouvellement (une seule fois) serait perdu. On ne le
            # demande pas ; nouvel essai dans quelques minutes.
            raise SyncError('accès GitHub à renouveler, mais la box ne peut rien enregistrer')
        status, answer, _ = http('POST', TOKEN_URL, {'client_id': client_id(), 'grant_type': 'refresh_token',
                                                     'refresh_token': refresh}, form=True, timeout=RENEW_TIMEOUT)
        answer = answer if isinstance(answer, dict) else {}
        if answer.get('access_token'):
            # Avant tout le reste : l'ancien ne marche déjà plus.
            if not _keep(_access_values(answer), unless_changed=('sync_refresh', refresh)) \
                    and not _keep(_access_values(answer), unless_changed=('sync_refresh', refresh)):
                raise SyncError('accès GitHub renouvelé mais pas gardé (box déliée entre-temps ?)')
            _log('Partage : accès GitHub renouvelé')
            return answer['access_token']
        error = answer.get('error') or 'réponse %d' % status
        raise SyncError('accès GitHub non renouvelé : %s' % error, 401 if error in RENEW_REFUSED else status,
                        refused=error in RENEW_REFUSED)


def _api(method, path, data=None, etag=None):
    head = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    if etag:
        head['If-None-Match'] = etag
    token = _access()
    status, answer, headers = http(method, API + path, data, dict(head, Authorization='Bearer ' + token))
    if status == 401 and token and settings.get('sync_refresh'):
        # Fini plus tôt que prévu (heure de la box fausse…) : renouvelé, puis une seule nouvelle demande.
        status, answer, headers = http(method, API + path, data,
                                       dict(head, Authorization='Bearer ' + _renew(token)))
    limited = status == 403 and (headers.get('x-ratelimit-remaining') == '0' or headers.get('retry-after'))
    if status in (401, 403) and not limited:
        raise SyncError('accès refusé par GitHub (%d)' % status, status, refused=True)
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
        settings.put_all(_access_values(answer))
        return True
    error = answer.get('error') or ''
    if error == 'authorization_pending':
        return False
    if error == 'slow_down':
        return 'slow'
    if not error and (status == 429 or status >= 500 or status < 400):
        return False                  # GitHub hoquette (502, page d'erreur) : le code reste bon, on redemande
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
        raise CodeError('code de partage inconnu sur cette box', 'unknown')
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
    salt = _secret()[1]
    gist = (gist_with_salt(salt) if salt else '') or find_gist() or create_gist(load_shared())
    settings.put('sync_gist', gist)
    return gist


def gist_with_salt(salt, skip=''):
    """Gist du compte chiffré avec le code de cette box, sinon '' (une autre box a pu en créer un
    second, ou le gist retenu a été perdu). Au plus 5 gists relus."""
    seen = 0
    for page in range(1, 4):
        _, answer, _ = _api('GET', 'gists?per_page=100&page=%d' % page)
        if not isinstance(answer, list):
            break
        for gist in answer:
            ident = gist.get('id') if isinstance(gist, dict) and FILE in (gist.get('files') or {}) else ''
            if not ident or ident == skip:
                continue
            seen += 1
            if seen > 5:
                return ''
            try:
                text, _ = read_gist(ident, forget=False)
                if sealed_salt(text) == salt:
                    return ident
            except CodeError:
                continue                         # illisible : pas le nôtre
            except SyncError as error:
                if error.status == 404:
                    continue
                raise                            # panne passagère : le croire perdu ferait redemander le code
        if len(answer) < 100:
            break
    return ''


def read_gist(gist, etag=None, forget=True):
    """(texte du fichier de partage ou None si inchangé depuis etag, nouvel etag)."""
    try:
        status, answer, headers = _api('GET', 'gists/' + gist, etag=etag)
    except SyncError as error:
        if error.status == 404 and forget:       # gist supprimé : on en refera un
            settings.put('sync_gist', '')
        raise
    if status == 304:
        return None, etag
    if not isinstance(answer, dict) or not isinstance(answer.get('files'), dict):
        # Réponse coupée ou illisible : surtout ne pas la prendre pour un gist vide (l'envoi
        # suivant effacerait ce que les autres box ont partagé).
        raise SyncError('réponse du gist illisible (%d)' % status, status)
    entry = answer['files'].get(FILE) or {}
    text = entry.get('content') or ''
    if entry.get('truncated'):
        raw_status, raw = 0, None
        if (entry.get('raw_url') or '').startswith('https://gist.githubusercontent.com/'):
            raw_status, raw, _ = http('GET', entry['raw_url'],
                                      headers={'Authorization': 'Bearer ' + _access()})
        if raw_status != 200 or not isinstance(raw, dict):
            raise SyncError('fichier du gist incomplet (%d)' % raw_status, raw_status)
        text = json.dumps(raw)
    return text, headers.get('etag')


def fetch_remote(etag=None):
    """(données du gist déchiffrées, ou None si inchangé depuis etag, nouvel etag)."""
    gist = gist_id()
    text, etag = read_gist(gist, etag)
    if text is None:
        return None, etag
    key, salt = _secret()
    try:
        remote_salt = sealed_salt(text)
    except CodeError:
        _log('Partage : gist abîmé, ignoré (le prochain envoi le refait)')
        return empty(), etag
    if remote_salt is not None and salt and remote_salt != salt:
        # Autre code dans ce gist : d'abord chercher le gist de cette box (un second gist du compte)
        # avant de croire le partage recommencé ailleurs.
        own = gist_with_salt(salt, skip=gist)
        if not own:
            raise CodeError('code de partage changé sur une autre box', 'changed')
        _log('Partage : gist de cette box retrouvé')
        settings.put('sync_gist', own)
        text, etag = read_gist(own)
        try:
            remote_salt = sealed_salt(text)
        except CodeError:
            return empty(), etag
    try:
        return unseal(text, key), etag
    except CodeError:
        if remote_salt is None or remote_salt != salt:
            raise
        # Même code, mais signature fausse : gist abîmé ou modifié par quelqu'un d'autre. Rien
        # n'en est repris ; le prochain envoi le remplace par ce que les box savent.
        _log('Partage : gist abîmé ou modifié, ignoré')
        return empty(), etag


def join_or_create(ask_code, tell_code, reset_ok=lambda: False, tries=3):
    """Après la connexion GitHub. Gist d'une autre box : son code de partage est demandé
    (ask_code(essai) -> chiffres, '' pour abandonner). Sinon : nouveau gist et nouveau code,
    montré par tell_code(code). Code oublié : reset_ok() peut tout recommencer. True : box prête."""
    key, own = _secret()
    mine = gist_with_salt(own) if key else ''
    if mine:                                     # GitHub avait coupé l'accès : la box a gardé son code
        try:
            unseal(read_gist(mine)[0], key)
            settings.put('sync_gist', mine)
            return True
        except CodeError:
            pass
    gist = find_gist()
    if gist:
        text, _ = read_gist(gist)
        salt = sealed_salt(text)
        if salt is not None:
            for attempt in range(tries):
                code = clean_code(ask_code(attempt))
                if not code:
                    break                         # pas de code : « code oublié ? » ci-dessous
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
    if key:
        # Gist effacé sur GitHub : refait avec le code que la box a gardé (celui des autres box aussi).
        settings.put('sync_gist', create_gist(load_shared()))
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
    started = time.time()
    now = int(now or time.time())
    meta = _meta()
    with _SYNC_LOCK:
        remote, etag = fetch_remote(None if force else meta.get('etag'))
        shared_path = _paths()[0]
        with store.locked(shared_path):
            if _unlinked_since(started):
                return False                     # déliée pendant la lecture du gist : rien n'est écrit
            local = load_shared()
            if remote is None:                   # rien de neuf sur GitHub
                merged, differs = local, _box_due(local, now)
            else:
                merged = merge(remote, local, now)
                differs = not same_content(merged, remote) or _box_due(remote, now)
            _save_shared(merged)
    meta = _update_meta(lambda current: current.update(
        etag=etag, pulled_at=now, error='', links=len(merged['links']), torrents=len(merged['torrents']),
        dirty=current.get('dirty') or (now if differs else 0)))
    return bool(meta.get('dirty'))


def push(now=None, leaving=False):
    """Ce que cette box a appris -> le gist (fusionné avec ce qu'il contient déjà). leaving : la
    box se délie, elle sort de « Mes box reliées »."""
    if not linked():
        return False
    from . import store
    started = time.time()
    now = int(now or time.time())
    meta = _meta()
    dirty_at = meta.get('dirty') or 0
    with _SYNC_LOCK:
        remote, etag = fetch_remote(None)        # toujours la version du moment : rien n'est perdu
        shared_path = _paths()[0]
        with store.locked(shared_path):
            merged = merge(remote, load_shared(), now)
        hosts_due = now - (meta.get('hosts_at') or 0) >= HOSTS_EVERY
        outgoing = with_box(with_hosts(merged, _local_hosts(), now), now, leaving)
        hosts_at = meta.get('hosts_at', 0)
        if not same_content(outgoing, remote) or hosts_due or leaving or _box_due(remote, now):
            key, salt = _secret()
            if not key:
                raise CodeError('code de partage inconnu sur cette box', 'unknown')
            # (envoi hors du verrou : la lecture peut noter un lien pendant ce temps)
            _, answer, headers = _api('PATCH', 'gists/' + gist_id(),
                                      {'files': {FILE: {'content': encode(outgoing, key, salt)}}})
            etag = (headers or {}).get('etag') or ''
            hosts_at = now
        with store.locked(shared_path):
            if _unlinked_since(started):
                return False                     # déliée pendant l'envoi : l'ancien partage n'est pas réécrit
            # Ce qui a été noté pendant l'envoi est gardé (et part au prochain envoi).
            current = load_shared()
            _save_shared(merge(outgoing, current, now))

    def finish(current):
        current.update(etag=etag, pushed_at=now, error='', hosts_at=hosts_at,
                       links=len(outgoing['links']), torrents=len(outgoing['torrents']))
        if current.get('dirty', 0) == dirty_at:   # rien de nouveau noté pendant l'envoi
            current['dirty'] = 0
    _update_meta(finish)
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
        if part in ('links', 'torrents'):
            value = dict(value, box=_box_id())
        with store.locked(path):
            _save_shared(note(load_shared(), part, key, value, now))
        _mark_dirty(now)
    except Exception as error:
        _log('Partage : %s' % error)


REFRESH_AFTER = 7 * 24 * 3600     # un lien déjà partagé n'est renvoyé qu'une fois par semaine


def _already_shared(part, key, field, value):
    entry = load_shared()[part].get(key) or {}
    return entry.get(field) == value and entry.get('at', 0) >= time.time() - REFRESH_AFTER


def _never_fails(function):
    """Le partage aide la lecture, il ne doit jamais l'arrêter (une vidéo qui vient de démarrer,
    une recherche en cours) : une erreur ici est seulement notée dans le journal."""
    def guarded(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Exception as error:
            _log('Partage (%s) : %s' % (function.__name__, error))
            return None
    guarded.__name__ = function.__name__
    guarded.__doc__ = function.__doc__
    return guarded


@_never_fails
def note_link(key, path, info=None):
    if not key or not _safe_link(path) or not linked():
        return
    if not _already_shared('links', key, 'path', path):
        _note('links', key, {'path': path, 'info': _fields(info or {}, INFO_KEYS)})


@_never_fails
def drop_link(key, path=None):
    """Le lien partagé pour ce titre ne marche plus : les autres box le sauront. Seulement s'il
    est toujours celui partagé (une autre box a pu en trouver un nouveau entre-temps)."""
    gone = (load_shared()['links'].get(key) or {}).get('path')
    if gone and (path is None or path == gone):
        _note('links', key, {'path': '', 'gone': gone})


@_never_fails
def note_torrent(key, entry):
    if not key or not entry or not _safe_torrent(entry.get('play')) or not linked():
        return
    entry = _fields(entry, TORRENT_KEYS)
    if not _already_shared('torrents', key, 'entry', _clean({'torrents': {key: {'entry': entry, 'at': 1}}})
                           ['torrents'].get(key, {}).get('entry')):
        _note('torrents', key, {'entry': entry})


@_never_fails
def drop_torrent(key, play=None):
    gone = ((load_shared()['torrents'].get(key) or {}).get('entry') or {}).get('play')
    if gone and (play is None or play == gone):
        _note('torrents', key, {'entry': {}, 'gone': gone})


@_never_fails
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

_FAILED = {'at': 0}     # dernier échec, aussi en mémoire (box pleine : meta.json ne peut pas le garder)


def due(now=None, playing=False):
    """'push', 'pull' ou '' (appelé souvent par le service : ne lit qu'un petit fichier)."""
    now = int(now or time.time())
    if not linked():
        return ''
    from . import kodi
    flag = kodi.HOME.getProperty(DIRTY)
    meta = _meta()
    dirty = meta.get('dirty') or (int(flag) if flag.isdigit() else 0)

    def since(date):
        """Une date dans le futur (l'horloge de la box était en avance, puis corrigée) est très ancienne :
        sinon le partage s'arrêtait jusqu'à cette date."""
        return now - date if date <= now + 60 else now
    if min(since(meta.get('failed_at') or 0), since(_FAILED['at'])) < 300:
        return ''
    if dirty and since(dirty) >= PUSH_DELAY:
        return 'push'
    if not playing and since(meta.get('pulled_at') or 0) >= PULL_EVERY:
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
        _FAILED['at'] = 0
        meta = _meta()
        if meta.get('refused_at') or meta.get('changed_at'):
            _save_meta(refused_at=0, changed_at=0)  # tout va bien : les alertes repartent de zéro
        publish_state()
    except Exception as error:
        status = getattr(error, 'status', 0)
        now = int(time.time())
        _FAILED['at'] = now
        _log('Partage entre box : %s' % error)
        try:
            _save_meta(failed_at=now, error=str(error)[:120])
        except OSError as full:                  # mémoire de la box pleine : rien d'autre à noter
            _log('Partage entre box : %s' % full)
            return
        if status == 401 and settings.get('sync_token'):
            _refused(now)
        elif isinstance(error, CodeError):
            _code_trouble(error, now)
        publish_state()


def _confirmed(field, now, wait):
    """Deuxième fois au moins `wait` s après la première (dans la journée) : True."""
    first = _meta().get(field) or 0
    if not first or now - first > 86400:
        _save_meta(**{field: now})
        return False
    if now - first < wait:
        return False
    _save_meta(**{field: 0})
    return True


def _refused(now):
    """GitHub refuse l'accès. Une fois peut être passager (réglage mal relu pendant une mise à
    jour…) : l'accès n'est retiré qu'au deuxième refus, 5 min plus tard au moins."""
    if not _confirmed('refused_at', now, REFUSED_AGAIN):
        _log('Partage : accès refusé une fois par GitHub, nouvel essai dans 5 min')
        return False
    _drop_access(lost_at=now)                    # accès retiré par GitHub : il faut relier la box
    _journal(33340, notify=True)
    return True


def _code_trouble(error, now):
    """Erreur de code de partage pendant une synchronisation : jamais de box déliée pour rien."""
    kind = getattr(error, 'kind', 'damaged')
    if kind != 'changed':
        return False                             # gist abîmé : le prochain envoi le refait
    if not _confirmed('changed_at', now, CHANGED_AGAIN):
        _log('Partage : autre code de partage vu une fois, nouvel essai dans 5 min')
        return False
    # Partage recommencé ailleurs avec un autre code : l'accès GitHub reste, seul le nouveau code
    # sera demandé pour relier la box.
    _forget_code()
    _journal(33351, notify=True)
    return True


def linked_boxes():
    """Box et téléphones reliés : [{'id', 'name', 'at', 'here'}], cette box d'abord."""
    here = _box_id()
    boxes = dict((k, e) for k, e in load_shared().get('boxes', {}).items() if not e.get('off'))
    if here not in boxes:
        boxes[here] = {'name': box_name(), 'at': 0}
    out = [{'id': k, 'name': e['name'], 'at': e['at'], 'here': k == here} for k, e in boxes.items()]
    out.sort(key=lambda b: (not b['here'], -b['at']))
    return out


def _alive_links():
    return sum(1 for entry in load_shared()['links'].values() if entry.get('path'))


def publish_state():
    """« État du partage » dans les réglages : reliée ou non, compte, nombre de box et de liens."""
    try:
        from .kodi import T
        if linked():
            text = T(33362) % (settings.get('sync_user') or 'GitHub', len(linked_boxes()), _alive_links())
        elif settings.get('sync_token'):
            text = T(33456)                      # accès GitHub gardé : seul le code est à entrer
        elif (_link() or {}).get('lost_at') and _secret()[0]:
            from . import kodi
            lost = kodi.day_time(_link()['lost_at'])
            text = T(33502) % lost               # et pourquoi, et quoi faire
        else:
            text = T(33363)
        if settings.get('sync_state') != text:
            settings.put('sync_state', text)
    except Exception as error:
        _log('Partage, état : %s' % error)


def _why(error):
    """Pourquoi GitHub n'a pas répondu comme il faut, dans la langue de l'écran (le journal a tout le message)."""
    from .kodi import T
    if getattr(error, 'status', 0):
        return T(33562).replace('%d', str(error.status))
    return T(33563) if isinstance(error, SyncError) else str(error)[:80]


def _when_text(at):
    if not at:
        return '-'
    stamp = time.localtime(at)
    if time.strftime('%Y%m%d', stamp) == time.strftime('%Y%m%d'):
        return time.strftime('%H:%M', stamp)
    from . import kodi
    return kodi.day_time(at)


# --- Fenêtre « Partage entre mes box » ----------------------------------------------------------

def manage():
    import xbmcgui
    from . import kodi
    from .kodi import T
    while True:
        if not linked():
            code = settings.get('sync_code')     # gardé quand GitHub coupe l'accès : utile aux autres box
            options = [(33332, link_box)] + ([(33350, _show_code)] if code else []) \
                + ([] if CLIENT_ID else [(33339, _ask_client_id)])
            choice = xbmcgui.Dialog().select(T(33331), [T(text) for text, _ in options])
            if choice < 0:
                return
            options[choice][1]()
            continue
        meta = _meta()
        boxes = linked_boxes()
        last = max(meta.get('pulled_at') or 0, meta.get('pushed_at') or 0)
        state = T(33335) % (settings.get('sync_user') or 'GitHub', _alive_links(), _when_text(last))
        options = [state, T(33364) % len(boxes), T(33350), T(33367), T(33336), T(33337)]
        choice = xbmcgui.Dialog().select(T(33331), options)
        if choice < 0:
            return
        if choice in (0, 1):
            lines = ['%s%s · %s' % (box['name'], ' ' + T(33365) if box['here'] else '',
                                    T(33366) % _when_text(box['at'])) for box in boxes]
            xbmcgui.Dialog().select(T(33364) % len(boxes), lines)
        elif choice == 2:
            _show_code()
        elif choice == 3:
            name = _label(xbmcgui.Dialog().input(T(33368), box_name()))
            if name and name != box_name():
                settings.put('sync_box_name', name)
                _sync_now()
        elif choice == 4:
            _sync_now()
        elif choice == 5 and xbmcgui.Dialog().yesno(T(33331), T(33338)):
            try:
                push(leaving=True)           # les autres box ne la montrent plus
            except Exception as error:
                _log('Partage, départ : %s' % error)
            unlink()
            kodi.notify(T(33341))


def _show_code():
    import xbmcgui
    from .kodi import T
    xbmcgui.Dialog().ok(T(33331), T(33347) % show_code(settings.get('sync_code')))


def _ask_client_id():
    import xbmcgui
    from .kodi import T
    value = xbmcgui.Dialog().input(T(33339), client_id())
    if value.strip():
        settings.put('sync_client_id', value.strip())
    return bool(value.strip())


def _still_logged_in():
    """Nom du compte si l'accès GitHub gardé sur la box marche encore, sinon ''."""
    if not settings.get('sync_token'):
        return ''
    try:
        return account_name()
    except SyncError as error:
        if error.refused:                 # une limite de débit (403 passager) garde l'accès
            _drop_access()
        return ''
    except Exception:
        return ''


def link_box():
    """Code sur github.com/login/device (sauf accès GitHub encore valable), puis gist trouvé
    (autre box) ou créé, puis échange."""
    import xbmcgui
    from .kodi import T
    user = _still_logged_in()
    if not user and not _device_login():
        return False
    before = _secret()
    try:
        settings.put('sync_user', user or account_name())
        settings.put('sync_gist', '')
        ready = join_or_create(
            ask_code=lambda attempt: xbmcgui.Dialog().numeric(0, T(33348) if not attempt else T(33349)),
            tell_code=lambda code: xbmcgui.Dialog().ok(T(33331), T(33347) % show_code(code)),
            reset_ok=lambda: xbmcgui.Dialog().yesno(T(33331), T(33353)))
    except Exception as error:
        _log('Partage, gist : %s' % error)
        if getattr(error, 'refused', False):
            _drop_access()
        if not before[0] or _secret() != before:
            _forget_code()                # (un code déjà connu reste : une coupure ne le fait pas perdre)
        xbmcgui.Dialog().ok(T(33331), T(33354) % _why(error))
        return False
    if not ready:
        _forget_code()                    # l'accès GitHub reste : la prochaine fois, juste le code
        xbmcgui.Dialog().ok(T(33331), T(33352))
        return False
    try:
        pull(force=True)
        push()
    except Exception as error:
        _log('Partage, premier échange : %s' % error)
    publish_state()
    xbmcgui.Dialog().ok(T(33331), T(33359) % (settings.get('sync_user') or 'GitHub', len(linked_boxes()),
                                              _alive_links()))
    return True


def _device_login():
    """Code à taper sur github.com/login/device ; True quand l'accès GitHub est donné."""
    import xbmc
    import xbmcgui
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
    return done


def _sync_now():
    import xbmcgui
    from . import kodi
    from .kodi import T
    try:
        pull(force=True)
        push()
        kodi.notify(T(33334) % _alive_links(), ms=5000)
    except Exception as error:
        _log('Partage : %s' % error)
        xbmcgui.Dialog().ok(T(33331), T(33343))
    publish_state()


def unlink():
    """La box n'échange plus rien ; le gist reste sur GitHub pour les autres box."""
    _drop_access()
    settings.put('sync_user', '')
    _forget_code()


def _drop_access(lost_at=None):
    """L'accès GitHub est oublié ; le code de partage reste sur la box. lost_at : coupé par GitHub."""
    settings.put_all({'sync_token': '', 'sync_refresh': '', 'sync_expires': ''})
    _keep({'lost_at': int(lost_at or 0)})


def _forget_code():
    """Code de partage et liens partagés oubliés sur cette box (l'accès GitHub, lui, reste).
    Sous le verrou des fichiers partagés, et l'heure est notée : une synchronisation du service
    commencée avant (autre interpréteur Python : _SYNC_LOCK ne la voit pas) ne réécrit plus les
    liens et les box de l'ancien partage, qui partaient ensuite dans le nouveau."""
    from . import store
    for key in ('sync_gist', 'sync_code', 'sync_key', 'sync_salt'):
        settings.put(key, '')
    box = _meta().get('box')                 # la box garde son identifiant (et son nom)
    shared_path, meta_path = _paths()
    with store.locked(shared_path):
        with store.locked(meta_path):
            for path in (shared_path, meta_path):
                try:
                    os.remove(path)
                except OSError:
                    pass
            fresh = {'unlinked': time.time()}
            if box:
                fresh['box'] = box
            store._write(meta_path, fresh)
        with _MEMO_LOCK:
            _MEMO.clear()
    publish_state()


def _unlinked_since(started):
    """La box a été déliée depuis le début de cette synchronisation."""
    try:
        return float(_meta().get('unlinked') or 0) >= started
    except (TypeError, ValueError):
        return False
