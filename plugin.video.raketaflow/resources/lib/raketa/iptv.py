# -*- coding: utf-8 -*-
"""TV en direct : lecture des listes M3U, test des chaînes, tri par qualité. Sans dépendance à Kodi."""
import gzip
import hashlib
import io
import random
import re
import threading
import time

try:
    from urllib.parse import quote, urljoin, unquote_plus
    from .later import Request, urlopen
except ImportError:  # pragma: no cover
    from urlparse import urljoin
    from urllib import quote, unquote_plus
    from urllib2 import Request, urlopen

from . import textmatch

USER_AGENT = 'Mozilla/5.0 (Linux; Android 11; MIBOX) Kodi/21.0'
MAX_PLAYLIST_BYTES = 2 * 1024 * 1024
SAMPLE_BYTES = 768 * 1024

_ATTR = re.compile(r'([\w-]+)=(?:"([^"]*)"|([^\s",]+))')
# Écrits une fois sur la ligne #EXTM3U, ils valent pour toutes les chaînes de la liste (comme pour IPTV Simple).
_FOR_ALL = ('tvg-shift', 'catchup', 'catchup-days', 'catchup-source', 'catchup-correction')


def attributes(head):
    """Attributs d'une ligne #EXTINF ou #EXTM3U, noms en minuscules : certains panneaux écrivent
    tvg-ID="…" ou, sans guillemets, radio=true. IPTV Simple les lit ; ils étaient perdus ici."""
    return dict((name.lower(), quoted or bare) for name, quoted, bare in _ATTR.findall(head))


def split_extinf(line):
    """« #EXTINF:-1 attributs,Nom » -> (attributs, nom), en coupant à la première virgule hors des
    guillemets : group-title="Info,Sport" ou un nom « Canal+, Sport » ne cassent plus rien."""
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ',' and not quoted:
            return line[:index], line[index + 1:]
    return line, ''


# --- Lecture des listes ---------------------------------------------------------------

def parse_m3u(text, source_name=''):
    """Chaînes d'une liste M3U : nom, adresse, attributs tvg-*, lignes #KODIPROP/#EXTVLCOPT."""
    channels = []
    current = None
    extras = []
    common = {}
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('#EXTM3U') and not channels and current is None:
            found = attributes(line)
            common = dict((key, found[key]) for key in _FOR_ALL if found.get(key))
            continue
        if line.startswith('#EXTINF'):
            head, name = split_extinf(line)
            attrs = dict(common, **attributes(head))
            if current is not None:
                extras = []                  # la chaîne d'avant n'a pas d'adresse : ses options partent avec elle
            current = {'name': name.strip() or attrs.get('tvg-name', ''), 'attrs': attrs, 'source': source_name}
            # (extras n'est pas vidé ici : certaines listes mettent leurs #KODIPROP avant #EXTINF, comme
            # IPTV Simple l'accepte ; il l'est après chaque adresse)
        elif line.startswith(('#KODIPROP', '#EXTVLCOPT', '#EXTHTTP')):
            extras.append(line)
        elif line.startswith('#EXTGRP:') and current is not None:
            current['attrs'].setdefault('group-title', line[8:].strip())
        elif line.startswith('#'):
            continue
        elif current is not None:
            current['url'] = line
            current['extras'] = extras
            channels.append(current)
            current, extras = None, []
        else:
            extras = []                      # adresse sans #EXTINF (secours de la chaîne d'avant) : ignorée
    return channels


def split_kodi_url(url):
    """« adresse|User-Agent=X&Referer=Y » (syntaxe Kodi) -> (adresse, en-têtes)."""
    if '|' not in url:
        return url, {}
    base, _, raw = url.partition('|')
    headers = {}
    for part in raw.split('&'):
        key, _, value = part.partition('=')
        if key:
            headers[key.strip()] = unquote_plus(value.strip())
    return base, headers


def _extra_headers(channel):
    """En-têtes demandés par la liste : #EXTVLCOPT, #KODIPROP …stream_headers / manifest_headers
    et #EXTHTTP (JSON). Sans eux, beaucoup de chaînes répondent 403 au test."""
    headers = {}
    for line in channel.get('extras', []):
        lower = line.lower()
        if 'http-user-agent=' in lower:
            headers['User-Agent'] = line.split('=', 1)[1].strip()
        elif 'http-referrer=' in lower or 'http-referer=' in lower:
            headers['Referer'] = line.split('=', 1)[1].strip()
        elif lower.startswith('#kodiprop') and ('stream_headers=' in lower or 'manifest_headers=' in lower):
            raw = line.split('=', 1)[1]
            for part in raw.split('&'):
                name, _, value = part.partition('=')
                if name.strip():
                    headers.setdefault(name.strip(), unquote_plus(value.strip()))
        elif lower.startswith('#exthttp:'):
            try:
                import json
                for name, value in json.loads(line[9:]).items():
                    headers.setdefault(str(name), str(value))
            except (ValueError, AttributeError):
                pass
    return headers


def channel_headers(channel):
    """(adresse sans « |… », en-têtes) : ceux de l'adresse Kodi et ceux des lignes #… réunis,
    pour toutes les requêtes du test (liste, variante, segment), pas seulement la première."""
    base, headers = split_kodi_url(channel['url'])
    headers.update(_extra_headers(channel))
    return base, headers


def testable(url):
    """Seules les adresses http(s) et les fichiers se testent ; plugin://, rtmp, rtsp, udp… non."""
    lower = (url or '').split('|', 1)[0].strip().lower()
    if lower.startswith(('http://', 'https://', 'file://', '/')):
        return True
    return not re.match(r'^[a-z][a-z0-9+.-]*://', lower)


# Direct officiel d'une chaîne sur YouTube (Viva Madagascar, MBS…) : Raketa Flow demande l'adresse du
# direct à YouTube au moment du clic (router « yt_live », ytlive.py). Rien à tester d'avance.
YT_LIVE_URL = 'plugin://plugin.video.raketaflow/?a=yt_live&id=%s'
_YT_LIVE = re.compile(r'^plugin://plugin\.video\.raketaflow/\?a=yt_live&id=(UC[\w-]{22})\Z', re.ASCII)


def yt_live_id(url):
    """Identifiant de la chaîne YouTube d'une adresse « yt_live », sinon ''."""
    match = _YT_LIVE.match((url or '').strip())
    return match.group(1) if match else ''


def official(channel):
    """Direct officiel sur YouTube : jamais testé, jamais retiré ni renommé par les filtres (une chaîne
    qui n'émet pas à cette heure-ci n'est pas une chaîne morte)."""
    return bool(yt_live_id(channel.get('url')))


def only_official(kept, others, minimum=1):
    """Il ne reste que des directs YouTube (toujours gardés) alors qu'il y avait `minimum` autres chaînes au
    moins : liste trop ancienne ou connexion en cause, la TV d'avant vaut mieux que ces quelques chaînes."""
    return (all(official(c) for c in kept)
            and sum(1 for c in others if not official(c)) >= minimum)


class Halted(IOError):
    """Téléchargement abandonné : Kodi se ferme."""


def stopping():
    """Kodi se ferme ? (remplacé par iptvkodi ; ce fichier sert aussi hors de Kodi, chaque nuit sur GitHub)"""
    return False


def _read_all(response, max_bytes, deadline, whole=False):
    """Lit par morceaux : `timeout` ne limite que chaque attente, pas le total. Un serveur au compte-gouttes
    gardait un fil occupé près d'une minute, et Kodi l'attendait pour se fermer."""
    parts, size = [], 0
    read = getattr(response, 'read1', None) or response.read
    while size < max_bytes:
        block = read(min(65536, max_bytes - size))
        if not block:
            break
        parts.append(block)
        size += len(block)
        if stopping():
            raise Halted('Kodi se ferme')
        if time.time() > deadline:
            if whole:
                raise ListError('liste trop lente (%d octets reçus)' % size, 'slow')
            break
    return b''.join(parts)


class ListError(IOError):
    """Liste pas lue en entier. why : 'cut' (coupée en route) ou 'slow' (trop lente)."""

    def __init__(self, message, why):
        IOError.__init__(self, message)
        self.why = why


def fetch(url, timeout, headers=None, max_bytes=MAX_PLAYLIST_BYTES, byte_range=None, complete=False):
    """Télécharge le début d'une ressource. Renvoie (octets, type, adresse finale, durée en s).
    complete : une liste coupée en route (connexion fermée avant la fin annoncée) lève IOError,
    au lieu d'être lue à moitié comme si elle était entière."""
    base, url_headers = split_kodi_url(url)
    all_headers = {'User-Agent': USER_AGENT, 'Accept': '*/*'}
    all_headers.update(url_headers)
    all_headers.update(headers or {})
    if byte_range:
        all_headers['Range'] = 'bytes=0-%d' % (byte_range - 1)
    start = time.time()
    if base.startswith(('http://', 'https://')):
        response = urlopen(Request(base, headers=all_headers), timeout=timeout)
        # (une liste entière peut être longue sur un réseau lent ; un essai de chaîne, non)
        data = _read_all(response, max_bytes, start + (timeout * 6 if complete else timeout * 2), complete)
        final = response.geturl()
        ctype = response.headers.get('Content-Type', '')
        announced = response.headers.get('Content-Length') or ''
        response.close()
        if complete and announced.isdigit() and len(data) < min(int(announced), max_bytes):
            raise ListError('liste incomplète (%d octets sur %s)' % (len(data), announced), 'cut')
    else:
        path = base[7:] if base.startswith('file://') else base
        with open(path, 'rb') as handle:
            data = handle.read(max_bytes)
        final, ctype = base, ''
    if data[:2] == b'\x1f\x8b':
        try:
            data = gzip.GzipFile(fileobj=io.BytesIO(data)).read(max_bytes)
        except (IOError, OSError, EOFError):
            pass
    return data, ctype.lower(), final, time.time() - start


def load_playlist(url, timeout=20):
    data, _, _, _ = fetch(url, timeout, max_bytes=16 * 1024 * 1024, complete=True)
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):          # « Unicode » du Bloc-notes de Windows
        return data.decode('utf-16', 'replace')
    try:
        return data.decode('utf-8-sig')                # sans le BOM de certaines listes
    except UnicodeDecodeError:
        pass
    lines = []                         # liste enregistrée sous Windows (« Télé »), ou un seul nom abîmé
    for line in data.split(b'\n'):
        try:
            lines.append(line.decode('utf-8-sig'))
        except UnicodeDecodeError:
            lines.append(line.decode('cp1252', 'replace'))
    return '\n'.join(lines)


# --- Test d'une chaîne ------------------------------------------------------------------

_RES = re.compile(r'RESOLUTION=\d+x(\d+)', re.I)
_BW = re.compile(r'(?:AVERAGE-)?BANDWIDTH=(\d+)', re.I)


def _hls_variants(text, base_url):
    variants = []
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith('#EXT-X-STREAM-INF'):
            height = _RES.search(line)
            bandwidth = _BW.search(line)
            for uri in lines[index + 1:]:
                uri = uri.strip()
                if uri and not uri.startswith('#'):
                    variants.append((int(height.group(1)) if height else 0,
                                     int(bandwidth.group(1)) if bandwidth else 0,
                                     urljoin(base_url, uri)))
                    break
    return variants


def _hls_segments(text, base_url):
    segments = []
    duration = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('#EXTINF:'):
            try:
                duration = float(line[8:].split(',')[0])
            except ValueError:
                duration = None
        elif line and not line.startswith('#'):
            segments.append((urljoin(base_url, line), duration))
            duration = None
    return segments


def _is_text(data):
    try:
        data.decode('utf-8')
        return True
    except UnicodeDecodeError as error:
        return error.start > len(data) - 4          # (lettre coupée à la fin du morceau)


def _looks_like_media(data, ctype=''):
    if len(data) >= 189 and data[0] == 0x47 and data[188] == 0x47:
        return 'ts'
    if data[4:8] in (b'ftyp', b'moof', b'styp', b'sidx') or data[:4] == b'\x1aE\xdf\xa3':
        return 'mp4'
    if data[:3] in (b'FLV', b'ID3') or data[:2] in (b'\xff\xf1', b'\xff\xf9'):
        return 'audio' if data[:3] != b'FLV' else 'flv'
    if len(data) > 2 and data[0] == 0x47:
        return 'ts'
    # Radio en MP3 sans étiquette (le cas courant), ou en Ogg.
    if data[:4] == b'OggS' or len(data) > 2 and data[0] == 0xff and data[1] & 0xe6 in (0xe2, 0xe4) and data[2] >> 4 < 15:
        return 'audio'
    # Prise en route, elle ne commence pas toujours au début d'un morceau de son : le serveur, lui, dit ce que c'est.
    if ctype.startswith(('audio/', 'application/ogg')) and len(data) > 1000 and not _is_text(data[:2000]):
        return 'audio'
    return None


def probe(channel, timeout=8):
    """Teste une chaîne : répond-elle, quelle qualité, assez rapide ?"""
    result = {'ok': False, 'height': None, 'bandwidth': 0, 'speed': None, 'latency': None, 'error': ''}
    name_height, _ = textmatch.detect_quality(channel.get('name', ''))
    if not testable(channel.get('url')):
        # rtmp, rtsp, udp, plugin://… : Kodi sait les lire, Raketa ne sait pas les tester.
        result.update(ok=True, kind='untested', height=name_height)
        return result
    url, headers = channel_headers(channel)
    try:
        data, ctype, final, elapsed = fetch(url, timeout, headers, max_bytes=SAMPLE_BYTES)
        result['latency'] = int(elapsed * 1000)
        head = data[:2048].lstrip()
        if head.startswith(b'#EXTM3U') or 'mpegurl' in ctype:
            text = data.decode('utf-8', 'replace')
            variants = _hls_variants(text, final)
            if variants:
                variants.sort(reverse=True)
                height, bandwidth, variant_url = variants[0]
                result['height'] = height or None
                result['bandwidth'] = bandwidth
                data, _, final, _ = fetch(variant_url, timeout, headers)
                text = data.decode('utf-8', 'replace')
            segments = _hls_segments(text, final)
            if not segments:
                result['error'] = 'liste vide'
                return result
            segment_url, duration = segments[-1]
            begin = time.time()
            sample, _, _, _ = fetch(segment_url, timeout, headers, max_bytes=SAMPLE_BYTES)
            spent = max(0.05, time.time() - begin)
            kind = _looks_like_media(sample)
            encrypted = re.search(r'#EXT-X-KEY:.*METHOD=(?!NONE)', text) is not None
            if encrypted and sample:
                kind = kind or 'hls'          # segments chiffrés (AES) : illisibles ici, lisibles par Kodi
            if not kind and not sample.lstrip().startswith(b'#EXTM3U'):
                result['error'] = 'segment illisible'
                return result
            result['kind'] = kind or 'hls'
            speed = len(sample) * 8 / spent
            result['speed'] = int(speed)
            needed = result['bandwidth'] or (len(sample) * 8 / duration if duration else 0)
            result['speed_ratio'] = round(speed / needed, 2) if needed else None
        elif b'<MPD' in data[:4096] and head.startswith(b'<'):
            heights = [int(h) for h in re.findall(rb'height="(\d+)"', data)]
            result['height'] = max(heights) if heights else None
            result['kind'] = 'dash'
        else:
            kind = _looks_like_media(data, ctype)
            if not kind:
                result['error'] = 'pas une vidéo'
                return result
            result['kind'] = kind
            if kind == 'ts':
                result['container'] = 'ts'      # flux TS direct (voir stream_options) ; « kind » l'est aussi en HLS
            result['speed'] = int(len(data) * 8 / max(0.05, elapsed))
        if not result['height']:
            result['height'] = name_height
        result['ok'] = True
    except Halted:
        raise                      # Kodi se ferme : ne dit rien de la chaîne
    except Exception as error:  # délai dépassé, 403 géobloqué, 404, DNS…
        if str(error).startswith('ICY 200'):
            result.update(ok=True, kind='audio', height=name_height)      # vieux serveur de radio : Kodi le lit
            return result
        # Code HTTP d'abord (« 403 ») : c'est la chaîne qui refuse, pas la connexion (network_failure).
        result['error'] = str(getattr(error, 'code', None) or getattr(error, 'reason', None) or error)[:80]
    return result


# --- Filtrage, doublons, écriture ----------------------------------------------------------

_NAME_NOISE = re.compile(
    r'\[(?:geo-?blocked|not 24/7|backup|offline)[^\]]*\]|\((?:\d{3,4}[pi]|4k|uhd|fhd|hd|sd)\)|'
    r'\b(?:\d{3,4}[pi]|4k|uhd|fhd|full hd|hd|sd|hevc|h265|h264|backup|alt)\s*$', re.I)


def channel_key(name):
    """Nom réduit pour repérer les doublons (« TF1 HD » et « TF1 (720p) » -> « tf1 »).
    Les noms en arabe, cyrillique, chinois… gardent leurs lettres (sinon ils seraient tous « »)."""
    previous = None
    name = name or ''
    while previous != name:
        previous = name
        name = _NAME_NOISE.sub(' ', name).strip()
    folded = textmatch.fold(name)
    return folded or re.sub(r'\s+', ' ', name.casefold()).strip()


_COUNTRY = re.compile(r'\.([a-z]{2})(?:@|$)')


def country_code(code):
    """Un seul code par pays : le Royaume-Uni est « uk » chez iptv-org et « gb » dans d'autres listes
    (la même chaîne y était deux fois, dans deux pays du même nom)."""
    code = (code or '').strip().lower()
    return 'uk' if code == 'gb' else code


def is_video_file(url):
    """Film ou épisode d'un abonnement Xtream (…/movie/…/12.mkv) : pas une chaîne de TV."""
    path = (url or '').split('|', 1)[0].split('?', 1)[0].lower()
    return bool(re.search(r'/(?:movies?|series)/', path)) and path.endswith(('.mp4', '.mkv', '.avi', '.m4v', '.mov'))


def channel_country(channel):
    """Pays d'une chaîne : tvg-country, sinon le tvg-id d'iptv-org (« TVM.mg@SD » -> « mg »)."""
    attrs = channel.get('attrs') or {}
    country = (attrs.get('tvg-country') or '').strip().lower()
    if country:
        return country_code(country.split(';')[0].split(',')[0])
    found = _COUNTRY.search((attrs.get('tvg-id') or '').lower())
    return country_code(found.group(1) if found else channel.get('country'))


def quality_label(height):
    if not height:
        return '?'
    if height >= 2160:
        return '4K'
    if height >= 1080:
        return 'FHD'
    if height >= 720:
        return 'HD'
    return 'SD'


QUALITY_HEIGHTS = {'4K': 2160, 'FHD': 1080, 'HD': 720, 'SD': 480}
CHECKED_MAX_AGE = 7 * 86400     # liste Raketa Flow plus vieille : ses chaînes sont retestées


def checked_probe(channel, now=None, any_age=False):
    """Chaîne d'une liste déjà testée par GitHub (raketa-checked="AAAA-MM-JJ", raketa-quality) :
    son résultat est repris tel quel, la box n'a pas à la retester. None si elle doit l'être.
    any_age : même si ce test est vieux (la box n'a pas le temps de tout refaire)."""
    attrs = channel.get('attrs') or {}
    day = attrs.get('raketa-checked') or ''
    if official(channel):             # direct YouTube officiel : rien à tester, même sur une vieille liste
        return {'ok': True, 'kind': 'untested', 'height': None, 'bandwidth': 0, 'speed': None,
                'latency': None, 'error': '', 'checked': day or 'officiel'}
    try:
        checked = time.mktime(time.strptime(day, '%Y-%m-%d'))
    except (ValueError, OverflowError):
        return None
    if not any_age and (now or time.time()) - checked > CHECKED_MAX_AGE:
        return None
    return {'ok': True, 'height': QUALITY_HEIGHTS.get(attrs.get('raketa-quality')), 'bandwidth': 0,
            'speed': None, 'latency': None, 'error': '', 'checked': day}


def url_key(url):
    """Empreinte courte d'une adresse de chaîne (liste des chaînes testées publiée par GitHub)."""
    return hashlib.sha1((url or '').strip().encode('utf-8')).hexdigest()[:16]


def tested_index(channels, day):
    """Résultat de chaque chaîne testée : {'date', 'dead': [empreintes], 'alive': {empreinte: hauteur}}.
    Publié par GitHub avec la liste propre : la box ne reteste ni les chaînes mortes ni celles qui
    marchent mais ne sont pas dans la liste (doublons)."""
    dead, alive = [], {}
    for channel in channels:
        result = channel.get('probe')
        if not result:
            continue
        if result.get('ok'):
            alive[url_key(channel['url'])] = result.get('height') or 0
        else:
            dead.append(url_key(channel['url']))
    return {'date': day, 'dead': sorted(set(dead)), 'alive': alive}


def known_results(channels, dead=(), alive=None, day='', protect=lambda channel: False):
    """(chaînes à garder, nombre de chaînes mortes écartées sans test).
    dead : empreintes des chaînes déjà trouvées mortes ; alive : {empreinte: hauteur} de celles qui
    marchent (résultat repris tel quel). Les chaînes déjà testées et celles que protect garde
    (chaînes principales ★, pays favoris) ne sont pas touchées."""
    alive = alive or {}
    kept, dropped = [], 0
    for channel in channels:
        if 'probe' in channel or official(channel) or protect(channel):
            kept.append(channel)
            continue
        key = url_key(channel.get('url'))
        if key in dead:
            dropped += 1
            continue
        if key in alive:
            channel['probe'] = {'ok': True, 'height': alive[key] or None, 'bandwidth': 0, 'speed': None,
                                'latency': None, 'error': '', 'checked': day}
        kept.append(channel)
    return kept, dropped


def _better(a, b):
    """True si la chaîne a est meilleure que b."""
    def key(channel):
        probe_result = channel['probe']
        ratio = probe_result.get('speed_ratio')
        smooth = 1 if ratio is None or ratio >= 1.2 else 0
        return (smooth, probe_result.get('height') or 0, ratio or 0, -(probe_result.get('latency') or 99999))
    return key(a) > key(b)


def select(channels, min_height=0, keep_unknown=True, dedupe=True, keep_failed=False):
    """Garde les chaînes qui marchent, assez nettes, sans doublon. Un direct officiel sur YouTube reste
    toujours, et passe devant les autres adresses de la même chaîne ; sauf s'il n'émet qu'à certaines
    heures et qu'une autre adresse vient de marcher."""
    kept = []
    for channel in channels:
        if official(channel):
            channel.setdefault('probe', checked_probe(channel))
            kept.append(channel)
            continue
        result = channel.get('probe') or {}
        if not result.get('ok') and not keep_failed:
            continue
        height = result.get('height')
        if min_height and ((height and height < min_height) or (not height and not keep_unknown)):
            continue
        kept.append(channel)
    if not dedupe:
        return kept
    # Même nom = même chaîne, sauf deux pays différents connus (TVM Madagascar / TVM Malte) ;
    # une version sans pays rejoint celle du même nom.
    groups, by_name, by_id = [], {}, {}
    for channel in kept:
        name = channel_key(channel['name']) or channel['url']
        if (channel.get('attrs') or {}).get('radio', '').lower() == 'true':
            name = 'radio ' + name             # France Info la radio n'est pas France Info la télé
        country = channel_country(channel)
        group = next((g for g in by_name.get(name, ())
                      if not country or not g['country'] or g['country'] == country), None)
        base = channel.get('attrs', {}).get('tvg-id', '').split('@')[0].strip().lower()
        if group is None and base:
            # Direct officiel sous un autre nom (« MBS TV » / « MBS (720p) ») : même identifiant tvg-id.
            group = next((g for g in by_id.get(base, ()) if official(channel) or official(g['channel'])), None)
            if group is not None:
                by_name.setdefault(name, []).append(group)      # les autres adresses de ce nom la rejoignent
        if group is not None and official(channel) and official(group['channel']):
            group = None                      # deux directs officiels du même nom : les deux restent
        if group is None:
            group = {'country': country, 'channel': channel}
            groups.append(group)
            by_name.setdefault(name, []).append(group)
            if base:
                by_id.setdefault(base, []).append(group)
            continue
        group['country'] = group['country'] or country
        if official(channel) or official(group['channel']):
            live, other = (channel, group['channel']) if official(channel) else (group['channel'], channel)
            probe = other.get('probe') or {}
            works = probe.get('ok') and probe.get('kind') != 'untested'
            sometimes = live.get('attrs', {}).get('raketa-live') == 'sometimes'
            group['channel'] = other if works and sometimes else live
            continue
        kept_country = channel_country(group['channel'])
        if country and not kept_country:
            group['channel'] = channel        # pays connu : c'est bien cette chaîne-là
        elif kept_country and not country:
            continue                          # jamais remplacée par un homonyme sans pays (TVM Malte)
        elif _better(channel, group['channel']):
            group['channel'] = channel
    return [g['channel'] for g in groups]


_INPUTSTREAM_PROP = re.compile(r'^#KODIPROP:\s*inputstream(?:addon|class)?\s*=\s*(\S+)', re.I)


def drop_missing_modules(extras, missing_modules=()):
    """Retire « #KODIPROP:inputstream=X » quand X n'est pas installé (FFmpeg Direct sur TV LG) :
    Kodi lit alors la chaîne avec son lecteur normal au lieu d'échouer."""
    if not missing_modules:
        return list(extras or [])
    missing = set(m.lower() for m in missing_modules)
    kept = []
    for line in extras or []:
        match = _INPUTSTREAM_PROP.match(line.strip())
        if match and match.group(1).lower() in missing:
            continue
        kept.append(line)
    return kept


_VLC_HEADER = re.compile(r'^#(?:EXTVLCOPT|KODIPROP):\s*(http-user-agent|http-referr?er)\s*=\s*(\S.*)$', re.I)


def whole_option(line):
    """IPTV Simple coupe « #EXTVLCOPT:… » au premier espace : le lecteur n'envoyait que « Mozilla/5.0 »,
    alors que la chaîne avait été testée avec l'en-tête entier. « #KODIPROP:… » est lu jusqu'au bout.
    « http-referer » (un seul r), qu'il ne connaît pas, devient « http-referrer »."""
    match = _VLC_HEADER.match(line.strip())
    if match:
        name, value = match.group(1).lower(), match.group(2).strip()
        if name == 'http-referer':
            return '#KODIPROP:http-referrer=%s' % value
        if ' ' in value:
            return '#KODIPROP:%s=%s' % (name, value)
    return line


_ADAPTIVE_HEADERS = ('inputstream.adaptive.manifest_headers', 'inputstream.adaptive.stream_headers')


def player_options(extras):
    """Lignes #… écrites pour IPTV Simple. Il ne lit pas « #EXTHTTP:{…} » : ces en-têtes, envoyés par le
    test de la box, sont redits dans les lignes qu'il lit, sinon la chaîne est affichée mais ne s'ouvre pas.
    L'adresse ne change pas (favoris, choix et chaînes mortes sont reconnus à elle) : un en-tête rare
    (Cookie, Origin…) n'est donc transmis qu'à inputstream.adaptive."""
    lines = [whole_option(line) for line in extras]
    if not any(line.lower().startswith('#exthttp:') for line in lines):
        return lines
    # (un retour à la ligne dans le JSON couperait la liste : espaces simples)
    headers = dict((name, ' '.join(value.split())) for name, value in _extra_headers({'extras': lines}).items())
    declared = set(line.partition(':')[2].partition('=')[0].strip().lower() for line in lines)
    streams = [match.group(1).lower() for match in map(_INPUTSTREAM_PROP.match, lines) if match]
    if 'inputstream.adaptive' in streams:
        text = '&'.join('%s=%s' % (name, quote(value, safe='')) for name, value in sorted(headers.items())
                        if re.match(r'[\w-]+\Z', name))
        wanted = [(name, text) for name in _ADAPTIVE_HEADERS]
    else:
        lower = dict((name.lower(), value) for name, value in headers.items())
        wanted = [('http-user-agent', lower.get('user-agent')),
                  ('http-referrer', lower.get('referer') or lower.get('referrer'))]
    return lines + ['#KODIPROP:%s=%s' % (name, value) for name, value in wanted if value and name not in declared]


# Adresses qu'IPTV Simple reconnaît seul (StreamUtils::GetStreamType) : rien à lui dire.
_KNOWN_STREAM = re.compile(r'\.m3u8|\.mpd|\.ism', re.I)
# Type déclaré pour les autres. Neutre exprès : « video/mp2t » forcerait Kodi à lire un flux HLS comme du TS.
PLAIN_STREAM = ('inputstream=inputstream.ffmpeg', 'mimetype=video/x-stream')
# Flux TS direct, vu par le test de la box : Kodi l'ouvre sans l'analyser d'abord (jusqu'à 5 s par chaîne).
TS_STREAM = ('inputstream=inputstream.ffmpeg', 'mimetype=video/mp2t')
# En-têtes écrits après « | » que Kodi transmet quand la chaîne s'ouvre ainsi (les autres seraient perdus).
_PASSED_HEADERS = frozenset((
    'user-agent', 'cookie', 'cookies', 'accept', 'accept-language', 'accept-datetime', 'authorization',
    'cache-control', 'connection', 'content-md5', 'date', 'expect', 'forwarded', 'from', 'if-match',
    'if-modified-since', 'if-none-match', 'if-range', 'if-unmodified-since', 'max-forwards', 'origin', 'pragma',
    'range', 'referer', 'te', 'upgrade', 'via', 'warning', 'x-requested-with', 'dnt', 'x-forwarded-for',
    'x-forwarded-host', 'x-forwarded-proto', 'front-end-https', 'x-http-method-override', 'x-att-deviceid',
    'x-wap-profile', 'x-uidh', 'x-csrf-token', 'x-request-id', 'x-correlation-id', 'seekable', 'reconnect',
    'reconnect_at_eof', 'reconnect_streamed', 'reconnect_delay_max', 'icy', 'icy_metadata_headers',
    'icy_metadata_packet',
    # Réglages de Kodi, pas des en-têtes : sans eux, la chaîne s'ouvre aussi bien.
    'verifypeer', 'connection-timeout', 'failonerror', 'redirect-limit', 'noshout', 'sslcipherlist',
    'acceptencoding', 'encoding'))


def stream_options(channel, options):
    """Lignes à ajouter pour une chaîne dont l'adresse ne dit pas le type (« /live/user/1234 », .php…).
    Sans elles, IPTV Simple puis Kodi interrogent le serveur AVANT d'ouvrir la chaîne, en bloquant tout
    l'écran (20 s s'il ne répond pas), et Retour attend encore la fin de ces essais. Avec elles, la
    chaîne s'ouvre à côté de l'écran, comme les .m3u8, et Kodi reconnaît le format en la lisant."""
    url, attrs = channel['url'], channel.get('attrs') or {}
    if not url.lower().startswith(('http://', 'https://')) or _KNOWN_STREAM.search(url):
        return []
    if (attrs.get('radio') or '').lower() == 'true' or any(name.startswith('catchup') for name in attrs):
        return []                        # radio, rattrapage : IPTV Simple a ses propres règles
    if (channel.get('probe') or {}).get('kind') == 'dash':
        return ['#KODIPROP:mimetype=application/xml+dash']
    if any(re.match(r'#KODIPROP:\s*(inputstream|mimetype)', line, re.I) for line in options):
        return []                        # la liste le dit déjà
    names = [part.partition('=')[0].strip().lower() for part in url.partition('|')[2].split('&') if part]
    if any(name not in _PASSED_HEADERS and not name.startswith('!') for name in names):
        return []                        # en-tête rare : seule l'ouverture habituelle de Kodi l'envoie
    # (jamais d'après « .ts » dans l'adresse : une liste HLS s'y cache parfois, et ne s'ouvrirait plus)
    direct = (channel.get('probe') or {}).get('container') == 'ts'
    return ['#KODIPROP:' + option for option in (TS_STREAM if direct else PLAIN_STREAM)]


def write_m3u(channels, path, epg_url='', missing_modules=()):
    header = '#EXTM3U'
    if epg_url:
        header += ' url-tvg="%s" x-tvg-url="%s"' % (epg_url, epg_url)
    lines = [header]
    for number, channel in enumerate(channels, 1):
        attrs = dict(channel.get('attrs') or {})
        attrs.setdefault('tvg-name', channel['name'])
        attrs['tvg-chno'] = str(channel.get('number') or number)
        if channel.get('group'):
            attrs['group-title'] = channel['group']        # rangement Raketa (pays favori, catégories…)
        elif not attrs.get('group-title'):
            attrs['group-title'] = channel.get('source') or 'TV'
        quality = quality_label((channel.get('probe') or {}).get('height'))
        attrs['raketa-quality'] = quality
        if channel.get('source'):
            attrs['raketa-source'] = channel['source']      # liste injoignable un jour : chaînes reprises
        attr_text = ' '.join('%s="%s"' % (k, v.replace('"', "'")) for k, v in sorted(attrs.items()))
        # Pas de guillemet dans le nom : Kodi le coupait à la virgule suivante (« ON » pour une chaîne).
        lines.append('#EXTINF:-1 %s,%s' % (attr_text, channel['name'].replace('"', "'")))
        options = player_options(drop_missing_modules(channel.get('extras'), missing_modules))
        lines.extend(options + stream_options(channel, options))
        lines.append(channel['url'])
    write_text(path, '\n'.join(lines) + '\n')


def instance_has_list(text):
    """Un réglage d'instance d'IPTV Simple donne-t-il une liste de chaînes (fichier ou adresse) ?"""
    for key in ('m3uPath', 'm3uUrl'):
        found = re.search(r'<setting id="%s"[^>]*>([^<]+)</setting>' % key, text or '')
        if found and found.group(1).strip():
            return True
    return False


def disable_instance(text):
    """Le même réglage, avec l'instance éteinte (kodi_addon_instance_enabled à false)."""
    line = '    <setting id="kodi_addon_instance_enabled">false</setting>'
    text, count = re.subn(r'[ \t]*<setting id="kodi_addon_instance_enabled"[^>]*(/>|>[^<]*</setting>)', line, text)
    if not count:
        text = text.replace('</settings>', line + '\n</settings>', 1)
    return text


def own_list_in(texts, instance_name):
    """Un réglage d'IPTV Simple (instance ou ancien settings.xml) lit-il une liste à lui, autre
    que l'instance `instance_name` de Raketa Flow ?"""
    for text in texts:
        if '>%s<' % instance_name in text:
            continue
        if instance_has_list(text):
            return True
    return False


def write_text(path, text):
    """Écriture d'un coup (fichier temporaire puis remplacement) : Kodi qui s'arrête au milieu ne
    laisse jamais une liste à moitié écrite."""
    import os
    temp = '%s.%d.%d.tmp' % (path, os.getpid(), threading.get_ident())
    try:
        with open(temp, 'w', encoding='utf-8') as handle:
            handle.write(text)
        os.replace(temp, path)
    except (IOError, OSError):          # box pleine : le début de la liste gardait les derniers octets libres
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


CONTENT_ERRORS = ('liste vide', 'segment illisible', 'pas une vidéo')
OFFLINE_STREAK = 12            # échecs réseau d'affilée avant de vérifier la connexion


def network_failure(result):
    """Échec qui peut venir de la connexion (délai, DNS, réseau coupé) plutôt que de la chaîne."""
    if result.get('ok'):
        return False
    error = str(result.get('error') or '')
    return not error.isdigit() and error not in CONTENT_ERRORS


REFUSALS = ('401', '403', '406', '423', '429', '456', '458', '461', '503', '509')
ALONE_PAUSE = 3                # s : le serveur compte encore la connexion d'avant quelques secondes
SURE_REFUSALS = 3              # chaînes refusées même seules : ce serveur refuse pour une autre raison
OFTEN = 0.2                    # part des tests à plusieurs refusés : le serveur compte vraiment ses connexions
APART, JUST_AFTER, CROWD = 0, 1, 2     # chaîne testée seule, juste après une autre du même serveur, ou avec
PATIENCE = 6                           # longues attentes pour rien avant de n'attendre que 6 s
LATER = 2                              # à refaire seule, à la fin (voir OneAtATime.again)
FOR_NOTHING = 20                       # chaînes ainsi refaites sans qu'une seule réponde : plus la peine d'attendre


class OneAtATime(object):
    """Beaucoup d'abonnements n'acceptent qu'une connexion à la fois : testées à plusieurs, toutes les chaînes du
    serveur sauf une répondaient « refusé » et disparaissaient de la TV. Une chaîne refusée pendant qu'une autre
    du même serveur était testée est donc refaite seule. Si elle répond, et que ce serveur refuse souvent à
    plusieurs, il est testé une chaîne à la fois ; sinon (raté passager) il est de nouveau testé à plusieurs.
    (Appelée sous le verrou de probe_all.)"""

    def __init__(self):
        self.hosts = {}                # chaîne -> serveur
        self.running = {}              # serveur -> {chaîne en test : CROWD, JUST_AFTER ou APART}
        self.alone = set()             # serveurs testés une chaîne à la fois
        self.crowd = {}                # serveur -> [tests à plusieurs, dont refusés]
        self.rescued = {}              # serveur -> chaînes refusées à plusieurs, puis lues seules
        self.sure = {}                 # serveur -> refus confirmés seuls
        self.cleared = set()           # serveurs qui refusent pour une autre raison (pays, abonnement fini…)
        self.answered = set()          # serveurs qui ont donné au moins une chaîne
        self.keeps = set()             # serveurs qui gardent vraiment la place plus de 6 s
        self.waits = {}                # serveur -> longues attentes pour rien
        self.vain = {}                 # serveur -> chaînes refaites tout à la fin, et encore refusées
        self.after = {}                # serveur -> pas de test avant
        self.last = {}                 # serveur -> fin du dernier test

    def host(self, channel):
        """(Pas urlsplit : une adresse mal écrite, « http://[IP]:8080/… », le fait échouer, et l'analyse avec.)"""
        found = self.hosts.get(id(channel))
        if found is None:
            address = (channel.get('url') or '').partition('|')[0].partition('://')[2]
            found = self.hosts[id(channel)] = address.partition('/')[0].rpartition('@')[2].lower()
        return found

    def pick(self, queue, now):
        """Prochaine chaîne à tester, retirée de la file ; None s'il faut attendre."""
        busy = set(host for host in self.alone if self.running.get(host) or now < self.after.get(host, 0))
        for index, channel in enumerate(queue):
            host = self.host(channel)
            if host in busy or channel.get('_last') and self.running.get(host) and self.vain.get(host, 0) < FOR_NOTHING:
                continue
            del queue[index]
            others = self.running.setdefault(host, {})
            for one in others:
                others[one] = CROWD
            # (le serveur compte encore quelques secondes la connexion qui vient de finir)
            fresh = 0 <= now - self.last.get(host, -ALONE_PAUSE) < ALONE_PAUSE
            others[id(channel)] = CROWD if others else JUST_AFTER if fresh else APART
            return channel
        return None

    def ended(self, channel, now):
        host = self.host(channel)
        others = self.running.get(host) or {}
        together = others.pop(id(channel), APART)
        self.last[host] = now
        if not others:
            self.running.pop(host, None)
        return together

    def again(self, channel, result, together, now):
        """Ce refus ne prouve rien : la chaîne est à refaire, seule."""
        host, tries = self.host(channel), channel.get('_alone')     # None : jamais refusée à plusieurs
        no = refused(result)
        crowd = self.crowd.setdefault(host, [0, 0])
        if together == CROWD:
            crowd[0] += 1
            crowd[1] += no
        if not no:
            if result.get('ok'):
                self.answered.add(host)
                if channel.get('_last'):
                    self.vain[host] = 0
            elif channel.get('_last'):                     # (serveur devenu muet : 45 minutes d'attente, une par une)
                self.vain[host] = self.vain.get(host, 0) + 1
            if tries is not None and result.get('ok'):
                self.rescued[host] = self.rescued.get(host, 0) + 1
                if tries >= 2:
                    self.keeps.add(host)
                if self.rescued[host] < 2 or crowd[1] < crowd[0] * OFTEN:
                    self.alone.discard(host)
            return False
        if channel.get('_last'):
            self.vain[host] = self.vain.get(host, 0) + 1
            return False
        if together != APART and host in self.cleared & self.answered:
            # Il en interdit beaucoup, mais compte peut-être aussi ses connexions (4 permises, une chaîne sur trois
            # interdite) : ce refus-là n'a pas été vu seul. Un seul essai de plus, quand tout le reste est fini.
            channel['_last'] = True
            return LATER
        if not host or host in self.cleared or together == APART and host not in self.alone:
            return False                                   # déjà seule sur ce serveur : vrai refus
        if together == CROWD or host not in self.alone:
            tries = -1                                     # à plusieurs : ce n'était pas encore un essai seule
        elif tries is None:
            tries = 0
        # (abonnement à une connexion, qui la garde plus de 3 s : un seul essai de plus ne suffisait pas)
        limited = self.rescued.get(host, 0) >= 2
        patient = limited and (host in self.keeps or self.waits.get(host, 0) < PATIENCE)
        if tries < (5 if patient else 2 if limited or self.sure.get(host, 0) < SURE_REFUSALS else 1):
            channel['_alone'] = tries + 1
            self.alone.add(host)
            self.after[host] = now + ALONE_PAUSE
            return True
        self.waits[host] = self.waits.get(host, 0) + patient
        self.sure[host] = self.sure.get(host, 0) + 1
        if not limited or crowd[1] < crowd[0] * OFTEN:     # (sinon une vraie interdiction le laissait seul pour de bon)
            self.alone.discard(host)
            # Il donne certaines chaînes et en refuse beaucoup à plusieurs : peut-être une seule connexion permise et
            # trois chaînes vraiment interdites, tombées d'abord. Toutes les autres seraient perdues : plus de preuves.
            enough = SURE_REFUSALS * (1 + self.rescued.get(host, 0))
            if host in self.answered and crowd[1] >= crowd[0] * OFTEN:
                enough *= 3
            if self.sure[host] >= enough:
                self.cleared.add(host)
        return False


def refused(result):
    """Le serveur a dit non tout de suite (et pas « cette chaîne n'existe pas »)."""
    if result.get('ok'):
        return False
    error = str(result.get('error') or '').lower()
    return error in REFUSALS or 'reset by peer' in error or 'closed connection' in error


def probe_all(channels, timeout=8, workers=6, progress=lambda done, total: None, should_stop=lambda: False,
              should_pause=lambda: False, sleep=time.sleep, online=None, clock=time.time,
              offline_changed=lambda is_offline: None, test=None):
    """Teste toutes les chaînes en parallèle (nombre de connexions limité pour la box).
    should_pause : les tests attendent (par exemple pendant une vidéo, pour ne pas lui voler le débit).
    Les chaînes déjà testées (analyse reprise) sont gardées telles quelles.
    online : si la connexion tombe (box en veille, télé éteinte, box coupée du réseau), les chaînes
    en échec pendant la coupure sont remises dans la file et l'analyse attend le retour du réseau.
    Un test qui a duré bien plus que prévu (la box s'est endormie pendant le test) est refait."""
    test = test or probe
    queue = [c for c in channels if 'probe' not in c]
    lock = threading.Lock()
    turns = OneAtATime()
    done = [len(channels) - len(queue)]
    streak, since = [], [0]                   # derniers échecs d'affilée, et depuis quand
    offline = [False]
    checking = [False]
    if done[0]:
        progress(done[0], len(channels))

    def wait_for_network():
        offline_changed(True)
        while not should_stop() and not online():
            sleep(10)
        offline[0] = False
        offline_changed(False)

    def check_network():
        if online():
            with lock:
                del streak[:]             # de vrais échecs (une source morte) : on continue
                checking[0] = False
            return
        with lock:
            offline[0] = True
            for channel in streak:        # échecs dus à la coupure : à refaire
                channel.pop('probe', None)
            queue[:0] = list(streak)
            done[0] -= len(streak)
            del streak[:]
            checking[0] = False
        wait_for_network()

    def worker():
        while not should_stop():
            if should_pause() or offline[0]:
                sleep(2)
                continue
            with lock:
                if not queue:
                    return
                begin = clock()
                channel = turns.pick(queue, begin)
            if channel is None:              # il ne reste que des chaînes à tester une par une
                sleep(1)
                continue
            try:
                result = test(channel, timeout)
            except Halted:
                with lock:
                    turns.ended(channel, clock())
                return                       # pas de résultat : testée à la prochaine analyse
            except Exception as error:
                result = {'ok': False, 'error': str(error)[:80]}
            end = clock()
            took = end - begin
            check = False
            with lock:
                together = turns.ended(channel, end)
                if took > timeout * 4 + 30 and channel.get('_retried', 0) < 2:
                    # La box a dormi pendant le test : son résultat ne dit rien de la chaîne.
                    channel['_retried'] = channel.get('_retried', 0) + 1
                    queue.insert(0, channel)
                    continue
                if offline[0] and network_failure(result):
                    queue.insert(0, channel)  # fini pendant la coupure : à refaire au retour du réseau
                    continue
                again = turns.again(channel, result, together, end)
                if again:
                    place = 0
                    if again == LATER:
                        # Avec celles du même genre, au hasard : un bouquet interdit se suit dans la liste, et ses refus
                        # d'affilée faisaient croire que le serveur ne donnerait plus rien.
                        place = len(queue)
                        while place and queue[place - 1].get('_last'):
                            place -= 1
                        place = random.randint(place, len(queue))
                    queue.insert(place, channel)
                    continue
                channel.pop('_retried', None)
                channel.pop('_last', None)
                channel.pop('_alone', None)
                channel['probe'] = result
                done[0] += 1
                count = done[0]
                if online and network_failure(result):
                    if not streak:
                        since[0] = end
                    streak.append(channel)
                    if len(streak) >= OFFLINE_STREAK and not checking[0]:
                        checking[0] = check = True
                elif begin >= since[0]:       # (commencée avant ces échecs, elle ne dit pas que le réseau marche)
                    del streak[:]
            progress(count, len(channels))
            if check:
                check_network()

    while True:
        threads = [threading.Thread(target=worker) for _ in range(max(1, min(workers, len(queue) or 1)))]
        for thread in threads:
            thread.daemon = True
            thread.start()
        for thread in threads:
            thread.join()
        if not online or len(streak) < 3 or should_stop():
            return channels
        check_network()                      # coupure pendant les toutes dernières : elles sont à refaire
        if not queue:
            return channels


def summary(channels, kept):
    tested = [c for c in channels if 'probe' in c]
    ok = [c for c in tested if c['probe'].get('ok')]
    by_quality = {}
    for channel in kept:
        label = quality_label(channel['probe'].get('height'))
        by_quality[label] = by_quality.get(label, 0) + 1
    return {'total': len(channels), 'tested': len(tested), 'working': len(ok), 'kept': len(kept),
            'by_quality': by_quality}
