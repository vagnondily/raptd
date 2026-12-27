# -*- coding: utf-8 -*-
"""Adresse finale d'une source, vérifiée avant de la donner à Kodi.

Avant la 2.25.0, Kodi demandait lui-même l'adresse à vStream, puis le type du fichier à l'hébergeur, et
tout l'écran attendait les réponses : Retour restait sans effet 5 s (le temps d'arrêter vStream), et un
serveur muet figeait la box 20 s, même sans rien presser. Ici, vStream répond à un fil de l'extension
(downloads.ask), et l'hébergeur aussi (look). Kodi reçoit une adresse qui répond et dont le type est connu :
il l'ouvre du premier coup (avant : trois demandes de plus à l'hébergeur), et Retour est immédiat.

La première moitié (look, mime_of) n'a pas besoin de Kodi.
"""
import http.client
import json
import re
import socket
import ssl
import threading
import time
from urllib.parse import parse_qsl, urljoin, urlsplit

from . import relay

OK, DEAD, SILENT, UNSURE = 'ok', 'dead', 'silent', '?'
FIRST = 15                   # s : première réponse (un hébergeur surchargé en met 14)
CONNECT = 5                  # s : une de ses adresses reste muette : la suivante est essayée
LIMIT = 20                   # s : tout compris ; ensuite, la source suivante
SAMPLE = 2048                # octets lus : de quoi reconnaître le type du fichier
SILENT_FAMILY = 'raketa.silent_family'     # adresses (IPv6…) sans réponse : gardé d'un clic à l'autre

HLS, DASH = 'application/vnd.apple.mpegurl', 'application/dash+xml'
VOICES = HLS + ';voices'     # flux HLS avec une liste de morceaux par langue
PLAYLIST = 256 * 1024        # octets lus au plus d'une liste qui annonce plusieurs langues
MASTERS = {}                 # adresse finale -> cette liste, gardée pour one_voice()
PAGE = 'text/html'           # une page (« fichier supprimé »), pas une vidéo
_BY_NAME = {'mkv': 'video/x-matroska', 'webm': 'video/webm', 'mp4': 'video/mp4', 'm4v': 'video/mp4',
            'mov': 'video/mp4', 'avi': 'video/x-msvideo', 'ts': 'video/mp2t', 'flv': 'video/x-flv',
            'mpg': 'video/mpeg', 'wmv': 'video/x-ms-wmv', 'm3u8': HLS, 'mpd': DASH}
NOT_YET = 9                          # OpenSSL : « certificate is not yet valid »
# Options de Kodi derrière « | », qui ne sont pas des en-têtes pour le serveur.
_KODI_OPTIONS = ('verifypeer', 'seekable', 'connection-timeout', 'failonerror', 'redirect-limit', 'auth',
                 'sslcipherlist', 'noshout', 'acceptencoding', 'active-remote', 'customrequest', 'postdata')


def mime_of(said, head, url=''):
    """Type de la vidéo : ses premiers octets d'abord (beaucoup d'hébergeurs disent n'importe quoi), puis ce
    que dit le serveur, puis le nom du fichier. PAGE : ce n'est pas une vidéo."""
    said = (said or '').partition(';')[0].strip().lower()
    text = (head or b'').lstrip(b'\xef\xbb\xbf \r\n\t')
    if text.startswith(b'#EXTM3U'):
        return HLS
    if text.startswith(b'\x1aE\xdf\xa3'):
        return 'video/webm' if b'webm' in text[:80] else 'video/x-matroska'
    if head[4:8] in (b'ftyp', b'moov', b'mdat', b'free', b'wide'):
        return 'video/mp4'
    if head[:3] == b'FLV':
        return 'video/x-flv'
    if head[:4] == b'RIFF' and head[8:12] == b'AVI ':
        return 'video/x-msvideo'
    if head[:1] == b'G' and head[188:189] in (b'G', b''):
        return 'video/mp2t'
    if text[:5] == b'<?xml' and b'<MPD' in text or text[:4] == b'<MPD':
        return DASH
    if text[:1] == b'<' or text[:1] == b'{' and 'json' in said:
        return PAGE
    if 'mpegurl' in said:
        return HLS
    if 'dash+xml' in said:
        return DASH
    if said.startswith('video/') and not said.startswith('video/x-ms-'):
        return said
    name = urlsplit((url or '').partition('|')[0]).path.rpartition('.')[2].lower()
    return _BY_NAME.get(name, 'video/mp4')


_MEDIA = re.compile(r'^#EXT-X-MEDIA:(.*TYPE=AUDIO.*)$', re.M)


def several_voices(text):
    """Cette liste HLS a-t-elle plusieurs langues, chacune dans ses propres morceaux ? Le lecteur de Kodi les
    télécharge alors TOUTES pendant toute la vidéo : départ en 15 s au lieu de 5, 17 s pour changer de
    langue, et les avances qui suivent restent bloquées."""
    names, apart = set(), False
    for line in _MEDIA.findall(text or ''):
        found = dict(re.findall(r'(NAME|LANGUAGE|URI)="([^"]*)"', line))
        names.add((found.get('LANGUAGE', '').lower(), found.get('NAME', '').lower()))
        apart = apart or bool(found.get('URI'))
    return apart and len(names) > 1


def join(base, address):
    """Adresse complète d'une ligne de liste. (urljoin retire les « // » du chemin : une adresse qui en contient
    une autre, celle d'un relais par exemple, n'existait plus.)"""
    if not address or address[0] in '/?#' or urlsplit(address).scheme \
            or '//' not in urlsplit(base).path and '//' not in re.split(r'[?#]', address, maxsplit=1)[0]:
        return urljoin(base, address)
    folder = re.split(r'[?#]', base, maxsplit=1)[0].rpartition('/')[0]
    root = len(urlsplit(base).scheme) + 3 + len(urlsplit(base).netloc)
    while address.startswith(('./', '../')):
        if address.startswith('../'):
            folder = folder[:max(root, folder.rfind('/'))]
        address = address.partition('/')[2]
    return folder + '/' + address


_ATTRIBUTE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^",]*)')


def one_voice(text, base, wish=None, usual=''):
    """La liste (ouverte à l'adresse base) réduite à une seule langue : (texte, langues de la vidéo, numéro de
    celle gardée). wish : {'lang', 'name'} voulu ; usual : langue d'office. Le lecteur de Kodi ne télécharge
    alors plus que celle-là."""
    from . import voices
    lines, tracks, streams = text.splitlines(), [], []
    for number, line in enumerate(lines):
        said = dict((k, v.strip('"')) for k, v in _ATTRIBUTE.findall(line)) if line.startswith('#EXT-X-MEDIA:') else {}
        if said.get('TYPE') != 'AUDIO':
            continue
        name = ' '.join(said.get('NAME', '').split())
        one = {'language': voices.code(said.get('LANGUAGE')) or voices.spoken(name), 'name': name}
        ident = (one['language'], name.lower())
        if ident not in [track['ident'] for track in tracks]:
            streams.append(dict(one, index=len(streams), first=said.get('DEFAULT') == 'YES',
                                isimpaired='describes-video' in said.get('CHARACTERISTICS', '')))
        tracks.append({'line': number, 'group': said.get('GROUP-ID', ''), 'ident': ident,
                       'first': said.get('DEFAULT') == 'YES'})
    wish = wish or {}
    exact = [s['index'] for s in streams if wish and (s['language'], voices._name(s))
             == (voices.code(wish.get('lang')), wish.get('name') or '')]
    marked = sorted(streams, key=lambda s: not s['first'])    # deux pistes françaises : celle que la vidéo met d'office
    tries = exact + [voices.pick(marked, wish), voices.pick(marked, {'lang': usual})] \
        + [s['index'] for s in streams if s['first']] + [0]
    chosen = streams[next(n for n in tries if n is not None)]
    ident, kept = (chosen['language'], chosen['name'].lower()), {}
    for track in tracks:                         # une seule par groupe (qualités du son)
        rank = (track['ident'] != ident, track['ident'][0] != ident[0], not track['first'])
        if rank < kept.get(track['group'], ((2,), 0))[0]:
            kept[track['group']] = (rank, track['line'])
    gone = set(track['line'] for track in tracks) - set(line for _, line in kept.values())
    out = []
    for number, line in enumerate(lines):
        if number in gone:
            continue
        if line.startswith('#'):
            line = re.sub(r'URI="([^"]+)"', lambda m: 'URI="%s"' % join(base, m.group(1)), line)
            if number in [one[1] for one in kept.values()]:
                line = re.sub(r'\b(DEFAULT|AUTOSELECT)=(YES|NO),?', '', line).rstrip(',') + ',DEFAULT=YES,AUTOSELECT=YES'
                own = next(track['ident'][0] for track in tracks if track['line'] == number)
                if own and 'LANGUAGE=' not in line:      # dite seulement par son nom : Kodi ne le lit pas
                    line += ',LANGUAGE="%s"' % own
        elif line.strip():
            line = join(base, line.strip())
        out.append(line)
    return '\n'.join(out) + '\n', [
        {'language': s['language'], 'name': s['name'], 'isimpaired': s['isimpaired']} for s in streams], chosen['index']


def _more(answer, head):
    """La liste entière si elle annonce des pistes (elles peuvent dépasser le premier morceau lu)."""
    if b'#EXT-X-MEDIA:' not in head and b'#EXT-X-STREAM-INF' not in head:
        return head
    try:
        return head + answer.read(PLAYLIST)
    except (OSError, http.client.HTTPException):
        return head


def _plug(parts, check):
    """Connexion à l'hébergeur : ses adresses l'une après l'autre. Une famille muette (IPv6 annoncé sans
    route) passe en dernier, ici et pour les liens suivants : elle coûtait 5 s à chaque source."""
    secure = parts.scheme == 'https'
    trouble, silent = OSError('aucune adresse'), set()
    found = relay._addresses(parts.hostname, parts.port or (443 if secure else 80))
    while found:
        family, kind, proto, _, address = found.pop(0)
        sock = None
        try:
            sock = socket.socket(family, kind, proto)
            sock.settimeout(CONNECT if found else FIRST)
            sock.connect(address)
        except OSError as error:
            trouble = error
            if sock:
                sock.close()
            if isinstance(error, socket.timeout):
                silent.add(family)
                found.sort(key=lambda one: one[0] in silent)
            continue
        for other in silent - {family}:
            relay._SILENT[other] = time.time() + relay.KEEP
        try:
            sock.settimeout(FIRST)
            return relay._tls(check).wrap_socket(sock, server_hostname=parts.hostname) if secure else sock
        except OSError as error:
            trouble = error
            sock.close()
    raise trouble


def _recall_silent():
    """Chaque clic est un programme neuf : ce que le lien d'avant a appris sur les adresses est repris."""
    from . import kodi
    try:
        relay._SILENT.update(json.loads(kodi.HOME.getProperty(SILENT_FAMILY) or '[]'))
    except (ValueError, TypeError):
        pass


def _keep_silent():
    from . import kodi
    if relay._SILENT:
        kodi.HOME.setProperty(SILENT_FAMILY, json.dumps([[int(k), v] for k, v in list(relay._SILENT.items())]))


def look(url, agent=''):
    """(état, adresse après redirections, type) d'une adresse « https://…|En-tête=valeur ». Bloquant."""
    base, bar, options = url.partition('|')
    asked = parse_qsl(options, keep_blank_values=True)
    headers = dict((k, v) for k, v in asked if k.lower() not in _KODI_OPTIONS)
    if agent and not any(k.lower() == 'user-agent' for k in headers):
        headers['User-Agent'] = agent
    check = relay.NO_CHECK[1:] not in options.lower()
    conn = None
    try:
        for _ in range(8):
            parts = urlsplit(base)
            if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username:
                return UNSURE, url, ''
            conn = http.client.HTTPConnection(parts.hostname, parts.port or (443 if parts.scheme == 'https' else 80))
            conn.sock = _plug(parts, check)
            conn.request('GET', relay._asked(parts), headers=dict(headers, **{
                'Host': parts.netloc.rpartition('@')[2], 'Accept': '*/*', 'Range': 'bytes=0-',
                'Accept-Encoding': 'identity', 'Connection': 'close'}))
            answer = conn.getresponse()
            if answer.status in (301, 302, 303, 307, 308) and answer.getheader('Location'):
                base = urljoin(base, answer.getheader('Location'))
                conn.close()
                continue
            if answer.status in (404, 410):
                return DEAD, url, ''
            if answer.status not in (200, 206):
                return UNSURE, url, ''           # refus, trop de connexions… : Kodi essaiera lui-même
            head = answer.read(SAMPLE)
            if not head:
                return UNSURE, url, ''
            mime = mime_of(answer.getheader('Content-Type'), head, base)
            if mime == HLS:
                text = _more(answer, head).decode('utf-8', 'replace').lstrip(u'\ufeff')
                if several_voices(text):
                    mime, MASTERS[base + bar + options] = VOICES, text
            return (DEAD if mime == PAGE else OK), base + bar + options, mime
        return DEAD, url, ''                     # il tourne en rond
    except ssl.SSLError as error:
        if check and getattr(error, 'verify_code', 0) == NOT_YET:
            # Box revenue à une vieille date (coupure de courant) : aucun certificat ne lui paraît encore valable.
            # Comme vStream pour ses pages : la vidéo est lue sans cette vérification, le lien n'est pas en cause.
            return look(url.rstrip('|') + ('&' if options else '|') + relay.NO_CHECK[1:], agent)
        return UNSURE, url, ''
    except socket.timeout:
        return SILENT, url, ''
    except (OSError, http.client.HTTPException, ValueError):
        return UNSURE, url, ''
    finally:
        if conn:
            conn.close()


def aside(work, limit, cancelled=lambda: False, nap=None, on_wait=None):
    """(fini, résultat) de work(), faite dans un autre fil : Retour ou le délai la laissent finir seule.
    (Kodi attend la fin de ce fil avant de ranger l'appel de l'extension ; il ne retient rien d'autre.)"""
    out = []

    def run():
        try:
            out.append(work())
        except Exception:
            out.append(None)
    thread = threading.Thread(target=run, name='raketa-a-cote')
    thread.daemon = True
    began = time.time()
    thread.start()
    nap = nap or (lambda: thread.join(0.15))
    while thread.is_alive() and not out:
        if cancelled() or time.time() - began >= limit:
            return False, None
        if on_wait:
            on_wait(time.time() - began)
        nap()
    return True, out[0] if out else None


# --- Avec Kodi --------------------------------------------------------------------------------------

def checked(url, cancelled, on_wait=None):
    """(état, adresse, type) d'une adresse, sans jamais faire attendre Kodi. Autre chose qu'une vidéo
    d'Internet (fichier de la box, extension…) : rien à vérifier."""
    import xbmc
    if not url.startswith(('http://', 'https://')):
        return UNSURE, url, ''
    try:
        agent = xbmc.getUserAgent()
    except Exception:
        agent = ''
    _recall_silent()
    done, found = aside(lambda: look(url, agent), LIMIT, cancelled, on_wait=on_wait)
    _keep_silent()
    if not done:
        return SILENT, url, ''
    return found or (UNSURE, url, '')


KEPT = 'raketa.voices.list'  # dernière liste réduite : changer de langue ne redemande rien à vStream


def light_reader():
    """Le lecteur des flux en morceaux (inputstream.adaptive) est là : il ne télécharge que la langue écoutée."""
    import xbmc
    return bool(xbmc.getCondVisibility('System.AddonIsEnabled(inputstream.adaptive)'))


def with_one_voice(url, info, path):
    """Vidéo à plusieurs langues pour le lecteur habituel de Kodi : (adresse de la liste réduite, langues,
    numéro de celle qui jouera), ou None. path : la source, pour again()."""
    from . import kodi, voices
    text = MASTERS.get(url)
    if not text:
        return None
    try:
        short, names, on = one_voice(text, url.partition('|')[0], info.get('voice') or voices.choice(info),
                                     voices.usual())
    except Exception as error:                   # liste bizarre : lue comme avant
        kodi.log('Langues de la vidéo : %s' % error)
        return None
    given = relay.lend(url, short)
    if not given:
        return None
    kodi.HOME.setProperty(KEPT, json.dumps([path, url, text]))
    return given, names, on


def again(path):
    """La source qui joue, rouverte dans une autre langue : (adresse, type) déjà connus, ou None."""
    from . import kodi
    try:
        source, url, text = json.loads(kodi.HOME.getProperty(KEPT) or '[]')
    except ValueError:
        return None
    if source != path:
        return None
    MASTERS[url] = text
    return url, VOICES


def dress(item, url, mime, adaptive=False):
    """Prépare l'élément donné à Kodi : type connu (il ne redemande rien à l'hébergeur), et lecteur des
    flux en morceaux quand vStream le veut (mêmes règles que son lecteur, resources/lib/player.py)."""
    if not item or not mime:
        return False
    mime = mime.partition(';')[0]
    item.setMimeType(mime)
    item.setContentLookup(False)
    base, _, options = url.partition('|')
    okru = '&ct=6&' in base                      # (ok.ru en DASH, sans extension dans l'adresse)
    if not (mime == DASH or okru or adaptive and mime == HLS) or not light_reader():
        return False
    if 'user-agent' not in options.lower():
        options = 'User-Agent=%s%s' % (AGENT, '&' + options if options else '')
    if 'accept=' not in options.lower():
        options += '&Accept=%2A%2F%2A'
    item.setPath(base)
    item.setProperty('inputstream', 'inputstream.adaptive')
    item.setProperty('inputstream.adaptive.manifest_type', 'hls' if mime == HLS else 'mpd')
    for name in ('stream_headers', 'manifest_headers', 'common_headers'):
        item.setProperty('inputstream.adaptive.' + name, options)
    return True


AGENT = ('Mozilla%2F5.0+%28Windows+NT+10.0%29+AppleWebKit%2F537.36+%28KHTML%2C+like+Gecko%29'
         '+Chrome%2F120.0+Safari%2F537.36')
