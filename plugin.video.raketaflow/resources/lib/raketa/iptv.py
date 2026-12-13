# -*- coding: utf-8 -*-
"""TV en direct : lecture des listes M3U, test des chaînes, tri par qualité. Sans dépendance à Kodi."""
import gzip
import io
import re
import threading
import time

try:
    from urllib.parse import urljoin, unquote_plus
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urlparse import urljoin
    from urllib import unquote_plus
    from urllib2 import Request, urlopen

from . import textmatch

USER_AGENT = 'Mozilla/5.0 (Linux; Android 11; MIBOX) Kodi/21.0'
MAX_PLAYLIST_BYTES = 2 * 1024 * 1024
SAMPLE_BYTES = 768 * 1024

_ATTR = re.compile(r'([\w-]+)="([^"]*)"')


# --- Lecture des listes ---------------------------------------------------------------

def parse_m3u(text, source_name=''):
    """Chaînes d'une liste M3U : nom, adresse, attributs tvg-*, lignes #KODIPROP/#EXTVLCOPT."""
    channels = []
    current = None
    extras = []
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('#EXTINF'):
            head, _, name = line.partition(',')
            attrs = dict(_ATTR.findall(head))
            current = {'name': name.strip() or attrs.get('tvg-name', ''), 'attrs': attrs, 'source': source_name}
            extras = []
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
    headers = {}
    for line in channel.get('extras', []):
        lower = line.lower()
        if 'http-user-agent=' in lower:
            headers['User-Agent'] = line.split('=', 1)[1].strip()
        elif 'http-referrer=' in lower or 'http-referer=' in lower:
            headers['Referer'] = line.split('=', 1)[1].strip()
    return headers


def fetch(url, timeout, headers=None, max_bytes=MAX_PLAYLIST_BYTES, byte_range=None):
    """Télécharge le début d'une ressource. Renvoie (octets, type, adresse finale, durée en s)."""
    base, url_headers = split_kodi_url(url)
    all_headers = {'User-Agent': USER_AGENT, 'Accept': '*/*'}
    all_headers.update(url_headers)
    all_headers.update(headers or {})
    if byte_range:
        all_headers['Range'] = 'bytes=0-%d' % (byte_range - 1)
    start = time.time()
    if base.startswith(('http://', 'https://')):
        response = urlopen(Request(base, headers=all_headers), timeout=timeout)
        data = response.read(max_bytes)
        final = response.geturl()
        ctype = response.headers.get('Content-Type', '')
        response.close()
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
    data, _, _, _ = fetch(url, timeout, max_bytes=16 * 1024 * 1024)
    return data.decode('utf-8', 'replace')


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


def _looks_like_media(data):
    if len(data) >= 189 and data[0] == 0x47 and data[188] == 0x47:
        return 'ts'
    if data[4:8] in (b'ftyp', b'moof', b'styp', b'sidx') or data[:4] == b'\x1aE\xdf\xa3':
        return 'mp4'
    if data[:3] in (b'FLV', b'ID3') or data[:2] in (b'\xff\xf1', b'\xff\xf9'):
        return 'audio' if data[:3] != b'FLV' else 'flv'
    if len(data) > 2 and data[0] == 0x47:
        return 'ts'
    return None


def probe(channel, timeout=8):
    """Teste une chaîne : répond-elle, quelle qualité, assez rapide ?"""
    result = {'ok': False, 'height': None, 'bandwidth': 0, 'speed': None, 'latency': None, 'error': ''}
    url = channel['url']
    headers = _extra_headers(channel)
    name_height, _ = textmatch.detect_quality(channel.get('name', ''))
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
            if not kind and not sample.lstrip().startswith(b'#EXTM3U'):
                result['error'] = 'segment illisible'
                return result
            result['kind'] = kind or 'hls'
            speed = len(sample) * 8 / spent
            result['speed'] = int(speed)
            needed = result['bandwidth'] or (len(sample) * 8 / duration if duration else 0)
            result['speed_ratio'] = round(speed / needed, 2) if needed else None
        elif head.startswith(b'<?xml') and b'<MPD' in data[:4096]:
            heights = [int(h) for h in re.findall(rb'height="(\d+)"', data)]
            result['height'] = max(heights) if heights else None
            result['kind'] = 'dash'
        else:
            kind = _looks_like_media(data)
            if not kind:
                result['error'] = 'pas une vidéo'
                return result
            result['kind'] = kind
            result['speed'] = int(len(data) * 8 / max(0.05, elapsed))
        if not result['height']:
            result['height'] = name_height
        result['ok'] = True
    except Exception as error:  # délai dépassé, 403 géobloqué, 404, DNS…
        result['error'] = str(getattr(error, 'reason', None) or getattr(error, 'code', None) or error)[:80]
    return result


# --- Filtrage, doublons, écriture ----------------------------------------------------------

_NAME_NOISE = re.compile(
    r'\[(?:geo-?blocked|not 24/7|backup|offline)[^\]]*\]|\((?:\d{3,4}[pi]|4k|uhd|fhd|hd|sd)\)|'
    r'\b(?:\d{3,4}[pi]|4k|uhd|fhd|full hd|hd|sd|hevc|h265|h264|backup|alt)\s*$', re.I)


def channel_key(name):
    """Nom réduit pour repérer les doublons (« TF1 HD » et « TF1 (720p) » -> « tf1 »)."""
    previous = None
    name = name or ''
    while previous != name:
        previous = name
        name = _NAME_NOISE.sub(' ', name).strip()
    return textmatch.fold(name)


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


def _better(a, b):
    """True si la chaîne a est meilleure que b."""
    def key(channel):
        probe_result = channel['probe']
        ratio = probe_result.get('speed_ratio')
        smooth = 1 if ratio is None or ratio >= 1.2 else 0
        return (smooth, probe_result.get('height') or 0, ratio or 0, -(probe_result.get('latency') or 99999))
    return key(a) > key(b)


def select(channels, min_height=0, keep_unknown=True, dedupe=True, keep_failed=False):
    """Garde les chaînes qui marchent, assez nettes, sans doublon."""
    kept = []
    for channel in channels:
        result = channel.get('probe') or {}
        if not result.get('ok') and not keep_failed:
            continue
        height = result.get('height')
        if min_height and ((height and height < min_height) or (not height and not keep_unknown)):
            continue
        kept.append(channel)
    if not dedupe:
        return kept
    best = {}
    order = []
    for channel in kept:
        key = channel_key(channel['name']) or channel['url']
        if key not in best:
            best[key] = channel
            order.append(key)
        elif _better(channel, best[key]):
            best[key] = channel
    return [best[key] for key in order]


def write_m3u(channels, path, epg_url=''):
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
        attr_text = ' '.join('%s="%s"' % (k, v.replace('"', "'")) for k, v in sorted(attrs.items()))
        lines.append('#EXTINF:-1 %s,%s' % (attr_text, channel['name']))
        lines.extend(channel.get('extras') or [])
        lines.append(channel['url'])
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines) + '\n')


def probe_all(channels, timeout=8, workers=6, progress=lambda done, total: None, should_stop=lambda: False,
              should_pause=lambda: False, sleep=time.sleep):
    """Teste toutes les chaînes en parallèle (nombre de connexions limité pour la box).
    should_pause : les tests attendent (par exemple pendant une vidéo, pour ne pas lui voler le débit)."""
    queue = list(enumerate(channels))
    lock = threading.Lock()
    done = [0]

    def worker():
        while not should_stop():
            if should_pause():
                sleep(2)
                continue
            with lock:
                if not queue:
                    return
                _, channel = queue.pop(0)
            channel['probe'] = probe(channel, timeout)
            with lock:
                done[0] += 1
                count = done[0]
            progress(count, len(channels))

    threads = [threading.Thread(target=worker) for _ in range(max(1, min(workers, len(channels) or 1)))]
    for thread in threads:
        thread.daemon = True
        thread.start()
    for thread in threads:
        thread.join()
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
