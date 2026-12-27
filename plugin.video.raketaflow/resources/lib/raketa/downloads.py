# -*- coding: utf-8 -*-
"""Téléchargements hors connexion.

« Télécharger » sur un film ou un épisode : la meilleure source (mêmes règles que la lecture)
est enregistrée sur la box ou sur la clé USB, en arrière-plan, une à la fois.
- fichier direct (MP4, MKV…) : reprise là où ça s'est arrêté après une coupure (en-tête Range) ;
- flux HLS (m3u8) non chiffré : les morceaux sont mis bout à bout dans un .ts, reprise au morceau ;
- flux chiffré ou source qui ne répond pas : la source suivante est essayée.
Pendant une vidéo, le téléchargement se met en pause (la lecture reste fluide sur une petite box).
Un titre téléchargé se lance depuis le fichier, même sans internet, avec la même reprise.
"""
import errno
import json
import os
import random
import re
import threading
import time
import zlib

try:
    from http.client import HTTPException     # IncompleteRead : coupure au milieu d'une lecture
except ImportError:  # pragma: no cover
    from httplib import HTTPException
try:
    from urllib.parse import parse_qsl, unquote, urljoin
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
except ImportError:  # pragma: no cover
    from urllib import unquote
    from urlparse import parse_qsl, urljoin
    from urllib2 import HTTPError, Request, urlopen

QUEUED, RUNNING, PAUSED, DONE, FAILED = 'queued', 'running', 'paused', 'done', 'failed'
CHUNK = 256 * 1024
SEGMENT_MAX = 64 * 1024 * 1024    # un morceau HLS fait quelques Mo : au-delà, ce n'est pas un morceau
SAVE_EVERY = 4.0            # secondes entre deux enregistrements de l'avancement
MAX_SOURCES = 5             # sources essayées avant d'abandonner un titre
MIN_FREE = 800 * 1024 * 1024
USER_AGENT = ('Mozilla/5.0 (Linux; Android 11; MIBOX4) AppleWebKit/537.36 (KHTML, like Gecko) '
              'Chrome/120.0 Safari/537.36')
HEIGHTS = {0: 1080, 1: 720, 2: 480}      # réglage « qualité des téléchargements »
IDLE_BEFORE_RESOLVE = 8                  # secondes sans toucher la télécommande
ROW_EVERY = 30              # secondes entre deux mises à jour de la rangée pendant un téléchargement


NET_EVERY = 30              # s entre deux vérifications d'Internet, titre en attente de la connexion
REFUSING = 20            # s : une clé arrachée refuse l'écriture avant que son dossier ne disparaisse
NET_ANYWAY = 600            # s : un essai quand même (les serveurs de référence peuvent être bloqués ici)
RETRIES = 3                 # coupures réseau tolérées sur une même source avant de passer à la suivante
SPARE = 100 * 1024 * 1024   # place gardée libre en plus de la taille du fichier
BLIND_SPARE = 300 * 1024 * 1024    # la même, tant que la taille n'est pas connue
FULL_BOX = 50 * 1024 * 1024        # en dessous, la box ne sait bientôt plus rien enregistrer (reprises, réglages)
LOOK_EVERY = 16 * 1024 * 1024      # fichier de taille inconnue : la place est regardée tous les 16 Mo
SMALLEST_FILM, SMALLEST = 5000000, 1000000     # octets ; plus petit (épisode : le second) : une page ou un reste


class Unsupported(Exception):
    """Source impossible à enregistrer (flux chiffré, playlist vide…) : on essaie la suivante."""
    text = 33558            # texte montré dans la liste (le message de l'erreur, en français, est pour le journal)


class SoundApart(Unsupported):
    """Flux dont le son est dans un fichier à part : enregistré ici, le film serait muet."""
    text = 33542


class NotVideo(Unsupported):
    """Le lien répond, mais avec une page (« fichier supprimé »), une erreur ou rien."""
    text = 33543


class DiskFull(Exception):
    """Plus de place sur le disque ou la clé USB : inutile d'essayer une autre source."""


class TooBig(Exception):
    """La clé (FAT32) refuse un fichier de plus de 4 Go : une source plus légère peut encore convenir."""


class NoFolder(OSError):
    """Dossier choisi absent (clé USB débranchée, pas encore montée) ou sur le réseau : on attend."""


def parts(folder, name):
    """Morceaux (.part) d'un titre dans ce dossier, quelle que soit leur extension."""
    try:
        return [os.path.join(folder, item) for item in os.listdir(folder)
                if item.startswith(name + '.') and item.endswith('.part')]
    except OSError:
        return []


def part_size(folder, name):
    """Ce qui est vraiment écrit du morceau en cours."""
    try:
        return max([os.path.getsize(path) for path in parts(folder, name)] or [0])
    except OSError:
        return 0


def drop_parts(folder, name):
    """Efface les morceaux (.part) d'un titre, quelle que soit leur extension."""
    for path in parts(folder, name):
        try:
            os.remove(path)
        except OSError:
            pass


def _no_space(error):
    return isinstance(error, OSError) and getattr(error, 'errno', None) in (errno.ENOSPC, errno.EDQUOT)


_BROKEN = (errno.EROFS, errno.EIO, errno.EACCES, errno.EPERM, errno.ENODEV, errno.ENXIO)


def _broken_disk(error, target):
    """L'erreur vient de la clé (protégée d'elle-même après une erreur, usée), pas d'Internet : une connexion https
    coupée porte les mêmes numéros (1, 5, 6), mais c'est une ssl.SSLError. Clé débranchée : non, le titre attend
    simplement son retour."""
    return type(error) in (OSError, PermissionError) and error.errno in _BROKEN and os.path.isdir(target)


FAT_MAX = 4 * 1024 ** 3 - 1        # plus gros fichier d'une clé FAT32


def _on_fat(path, mounts='/proc/self/mounts'):
    """Dossier sur une clé FAT32. Android la montre sous /storage/1A2B-3C4D (« fuse ») ; la vraie clé porte le même
    nom sous /mnt/media_rw. Faux si on ne sait pas : la limite s'apprend alors à la première erreur."""
    try:
        with open(mounts, encoding='utf-8', errors='replace') as handle:
            table = [line.split()[1:3] for line in handle if len(line.split()) > 2]
    except (IOError, OSError):
        return False
    path = os.path.realpath(path) + '/'
    place = max((mount for mount, _ in table if path.startswith(mount.rstrip('/') + '/')), key=len, default='')
    name = re.match(r'/storage/([0-9A-Fa-f]{4}-[0-9A-Fa-f]{4})/', path)
    return any(kind in ('vfat', 'msdos') and (mount == place or name and mount.endswith('/' + name.group(1)))
               for mount, kind in table)


def _disk_error(error, written):
    """L'erreur d'écriture, dite clairement : disque plein, ou fichier trop gros pour ce disque."""
    if _no_space(error):
        return DiskFull(str(error))
    if isinstance(error, OSError) and getattr(error, 'errno', None) == errno.EFBIG:
        return TooBig(written)
    return error


# --- Outils sans Kodi (testés) -------------------------------------------------------------------

def split_kodi_url(url):
    """« adresse|User-Agent=…&Referer=… » (format Kodi) -> (adresse, en-têtes)."""
    if '|' not in (url or ''):
        return url or '', {}
    address, raw = url.split('|', 1)
    headers = dict((k, unquote(v)) for k, v in parse_qsl(raw, keep_blank_values=True))
    return address, headers


def safe_name(entry):
    """Nom de fichier lisible : « Dune (2021) » ou « Arcane - S01E03 »."""
    if entry.get('kind') == 'episode' and entry.get('season') and entry.get('episode'):
        base = '%s - S%02dE%02d' % (entry.get('show') or entry.get('title', ''), int(entry['season']),
                                    int(entry['episode']))
    else:
        year = str(entry.get('year') or '')
        base = '%s (%s)' % (entry.get('title', ''), year) if year else entry.get('title', '')
    base = re.sub(r'[\\/:*?"<>|]+', ' ', base)
    base = re.sub(r'\s+', ' ', base).strip(' .') or 'video'
    tmdb = re.sub(r'[^0-9A-Za-z]', '', str(entry.get('tmdb') or ''))[:12]
    # Deux titres de même nom (The Office US et UK, deux films de même titre et même année)
    # n'écrivent jamais le même fichier : le numéro TMDB les distingue.
    return '%s [%s]' % (base[:105], tmdb) if tmdb else base[:120]


def adopt_parts(folder, old, new):
    """Morceaux commencés avant la 2.15.2 (nom sans numéro TMDB) : renommés, pas perdus."""
    if old == new:
        return
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for item in names:
        if item.startswith(old + '.') and item.endswith('.part'):
            try:
                os.rename(os.path.join(folder, item), os.path.join(folder, new + item[len(old):]))
            except OSError:
                pass


def is_playlist(content_type, first_bytes):
    content_type = (content_type or '').lower()
    return 'mpegurl' in content_type or (first_bytes or b'').lstrip().startswith(b'#EXTM3U')


def not_video(content_type, head):
    """Vrai si la réponse n'est pas un fichier vidéo : page « fichier supprimé », erreur JSON, manifeste, rien.
    Une vidéo reconnue à ses premiers octets passe, même annoncée « text/plain » (certains hébergeurs)."""
    from . import links, relay
    # (sans vidéo reconnue, mime_of se fie au nom du fichier : ce nom-là, d'un autre type, le révèle)
    if links.mime_of('', head, 'x.m3u8').startswith('video/'):
        return False
    if any(kind in (content_type or '').lower() for kind in relay.NOT_FILES):
        return True
    start = head.lstrip(b'\xef\xbb\xbf \r\n\t')[:1]
    return not start or start in b'<{' and b'\0' not in head        # (un octet nul : jamais dans une page)


def smallest(entry):
    return SMALLEST_FILM if entry.get('kind') == 'movie' else SMALLEST


def pick_variant(text, base, max_height=1080):
    """Variante d'une playlist HLS maîtresse : la plus haute qualité sous la limite, parmi celles qui ont
    leur son avec l'image. Lève SoundApart s'il n'y en a pas (seule la vidéo serait enregistrée)."""
    best, fallback, apart = None, None, False
    lines = [line.strip() for line in text.splitlines()]
    inside = {}                 # groupe de pistes son -> une piste au moins est dans la vidéo (pas d'adresse à elle)
    for line in lines:
        if line.startswith('#EXT-X-MEDIA:') and re.search(r'[:,]\s*TYPE=AUDIO\b', line):
            group = (re.search(r'GROUP-ID="([^"]*)"', line) or re.search('()', '')).group(1)
            inside[group] = inside.get(group, False) or not re.search(r'[:,]\s*URI="[^"]', line)
    # Une variante sans image (le son seul, pour les connexions lentes) n'est jamais le film.
    pictures = any(line.startswith('#EXT-X-STREAM-INF') and 'RESOLUTION=' in line for line in lines)
    for index, line in enumerate(lines):
        if not line.startswith('#EXT-X-STREAM-INF'):
            continue
        uri = next((l for l in lines[index + 1:] if l and not l.startswith('#')), '')
        if not uri or pictures and 'RESOLUTION=' not in line:
            continue
        group = re.search(r'[:,]\s*AUDIO="([^"]*)"', line)
        if group and not inside.get(group.group(1), True):
            apart = True
            continue
        height = 0
        match = re.search(r'RESOLUTION=\d+x(\d+)', line)
        if match:
            height = int(match.group(1))
        bandwidth = int((re.search(r'BANDWIDTH=(\d+)', line) or re.search('()', '0')).group(1) or 0)
        score = (height, bandwidth)
        if height <= max_height and (best is None or score > best[0]):
            best = (score, urljoin(base, uri))
        if fallback is None or score < fallback[0]:
            fallback = (score, urljoin(base, uri))
    chosen = best or fallback
    if not chosen and apart:
        raise SoundApart('son dans un fichier à part')
    return chosen[1] if chosen else ''


def parse_media(text, base):
    """Playlist HLS de morceaux -> (adresse d'initialisation ou '', [adresses des morceaux]).

    Lève Unsupported pour un flux chiffré ou découpé en plages d'octets."""
    init, segments = '', []
    for line in (l.strip() for l in text.splitlines()):
        if not line:
            continue
        if line.startswith('#EXT-X-KEY'):
            method = (re.search(r'METHOD=([A-Z0-9-]+)', line) or re.search('()', '')).group(1)
            if method and method != 'NONE':
                raise Unsupported('flux chiffré (%s)' % method)
        elif line.startswith('#EXT-X-BYTERANGE'):
            raise Unsupported('morceaux en plages d’octets')
        elif line.startswith('#EXT-X-MAP'):
            match = re.search(r'URI="([^"]+)"', line)
            if match:
                init = urljoin(base, match.group(1))
        elif not line.startswith('#'):
            segments.append(urljoin(base, line))
    if not segments:
        raise Unsupported('playlist vide')
    return init, segments


def percent(entry):
    total = entry.get('total') or 0
    if entry.get('state') == DONE:
        return 100
    if not total:
        return 0
    return max(0, min(99, int(100 * (entry.get('got') or 0) / total)))


class Store(object):
    """Liste des téléchargements (fichier JSON partagé par tous les profils)."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def _load(self, strict=False):
        """strict : lue pour être réécrite. Un seul refus d'ouvrir le fichier vidait sinon toute la liste."""
        from .store import _read
        data = _read(self.path, [], strict)
        return data if isinstance(data, list) else []

    def _save(self, items):
        from .store import temp_name
        tmp = temp_name(self.path)
        try:
            with open(tmp, 'w') as handle:
                json.dump(items, handle)
            os.replace(tmp, self.path) if hasattr(os, 'replace') else os.rename(tmp, self.path)
        except (IOError, OSError):               # disque plein : pas de reste en plus
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise

    def all(self):
        return self._load()

    def get(self, key, strict=False):
        """strict : lève l'erreur si la liste ne s'ouvre pas (sinon « absent », comme un titre supprimé)."""
        return next((e for e in self._load(strict) if e.get('key') == key), None)

    def _guard(self):
        from .store import locked
        return locked(self.path)

    def add(self, entry):
        with self.lock, self._guard():
            items = self._load(strict=True)
            if any(e.get('key') == entry['key'] and e.get('state') != FAILED for e in items):
                return False
            items = [e for e in items if e.get('key') != entry['key']]
            entry.setdefault('state', QUEUED)
            entry.setdefault('added', int(time.time()))
            items.append(entry)
            self._save(items)
            return True

    def update(self, key, **fields):
        with self.lock, self._guard():
            items = self._load(strict=True)
            for entry in items:
                if entry.get('key') == key:
                    entry.update(fields)
            self._save(items)

    def carry_on(self, key, **fields):
        """Comme update(), sauf si l'utilisateur a mis en pause entre-temps : son choix reste.
        Faux s'il a mis en pause ou supprimé."""
        with self.lock, self._guard():
            items = self._load(strict=True)
            entry = next((e for e in items if e.get('key') == key), None)
            if entry is None or entry.get('state') == PAUSED:
                return False
            entry.update(fields)
            self._save(items)
            return True

    def remove(self, key):
        with self.lock, self._guard():
            items = self._load(strict=True)
            gone = [e for e in items if e.get('key') == key]
            self._save([e for e in items if e.get('key') != key])
            return gone[0] if gone else None

    def next_job(self, last=()):
        """Prochain titre à télécharger : celui en cours d'abord, puis le plus ancien en attente. last : titres qui
        laissent passer les autres, du plus anciennement essayé au dernier."""
        items = self._load()
        for state in (RUNNING, QUEUED):
            waiting = sorted((e for e in items if e.get('state') == state),
                             key=lambda e: (last.index(e.get('key')) + 1 if e.get('key') in last else 0,
                                            e.get('added', 0)))
            if waiting:
                return waiting[0]
        return None


# --- Réseau --------------------------------------------------------------------------------------

def _open(url, headers, start=0, timeout=20):
    merged = {'User-Agent': USER_AGENT, 'Accept': '*/*'}
    merged.update(headers or {})
    if start:
        merged['Range'] = 'bytes=%d-' % start
    return urlopen(Request(url, headers=merged), timeout=timeout)


def _read_text(url, headers):
    response = _open(url, headers)
    try:
        return response.read(4 * 1024 * 1024).decode('utf-8', 'replace'), response.geturl()
    finally:
        response.close()


class Fetcher(object):
    """Enregistre une adresse résolue dans un fichier ; reprend après une coupure."""

    def __init__(self, store, key, should_pause, max_height=1080, on_progress=None):
        self.store, self.key = store, key
        self.should_pause = should_pause
        self.max_height = max_height
        self.on_progress = on_progress or (lambda entry: None)
        self.saved_at = 0.0
        self.received = 0           # octets reçus pendant cet essai (coupure après un vrai progrès ?)
        self.restarted = False      # le serveur a refusé de reprendre : l'essai est reparti de zéro
        self.max_size = 0           # taille refusée par le disque (FAT32) : pas la peine d'y retourner

    def _progress(self, force=False, **fields):
        now = time.time()
        if force or now - self.saved_at >= SAVE_EVERY or fields.get('state'):
            self.saved_at = now
            self.store.update(self.key, **fields)
            entry = self.store.get(self.key) or {}
            self.on_progress(entry)

    def _last_progress(self, **fields):
        """Avancement noté en quittant un fichier. Impossible (disque plein) : ce n'est pas grave, et l'erreur
        d'origine, qui dit quoi faire, ne doit pas être remplacée par celle-ci."""
        try:
            self._progress(force=True, **fields)
        except (IOError, OSError):
            pass

    @staticmethod
    def _room_for(folder, rest=None):
        """Lève DiskFull si la suite ne tient pas. rest : octets encore attendus (None : on ne sait pas)."""
        free = free_space(folder)
        if free is not None and free < (BLIND_SPARE if rest is None else rest + SPARE):
            raise DiskFull('%d Mo libres' % (free // (1024 * 1024)))

    def claim(self, folder, name, source):
        """Un morceau déjà téléchargé ne reprend qu'avec la même source : sinon le fichier
        mélangerait deux vidéos différentes."""
        entry = self.store.get(self.key, strict=True) or {}
        if entry.get('part_source') != source:
            drop_parts(folder, name)
            self.store.update(self.key, part_source=source, segment=0, bytes=0, got=0, total=0, mode='',
                              retries=0)

    def fetch(self, url, folder, name, source=None):
        """Télécharge ; renvoie le chemin du fichier.
        Lève Unsupported, DiskFull, IOError ou InterruptedError."""
        if source is not None:
            self.claim(folder, name, source)
        self.restarted = False
        address, headers = split_kodi_url(url)
        response = _open(address, headers)
        content_type = response.headers.get('Content-Type', '')
        head = response.read(2048)
        if is_playlist(content_type, head):
            text = (head + response.read(4 * 1024 * 1024)).decode('utf-8', 'replace')
            final = response.geturl()
            response.close()
            return self._hls(text, final, headers, folder, name)
        response.close()
        if not_video(content_type, head):
            raise NotVideo('pas une vidéo (%s, %d octets)' % (content_type or '?', len(head)))
        extension = os.path.splitext(address.split('?')[0])[1].lower()
        if extension not in ('.mp4', '.mkv', '.avi', '.webm', '.mov', '.m4v', '.ts'):
            extension = '.mkv' if 'matroska' in content_type else '.mp4'
        return self._file(address, headers, os.path.join(folder, name + extension))

    def _file(self, address, headers, path):
        part = path + '.part'
        got = os.path.getsize(part) if os.path.exists(part) else 0
        response = _open(address, headers, start=got)
        status = getattr(response, 'status', None) or response.getcode()
        if got and status != 206:
            got = 0                                # le serveur ne sait pas reprendre : on repart à zéro
            self.restarted = True                  # (ce qui arrive ensuite n'avance pas vraiment)
        data = b'' if got else response.read(CHUNK)
        if not got and not_video(response.headers.get('Content-Type', ''), data[:2048]):
            response.close()                       # adresse à usage unique : une page, la deuxième fois
            raise NotVideo('pas une vidéo')
        length = int(response.headers.get('Content-Length') or 0)
        total = got + length if length else 0
        try:
            self._room_for(os.path.dirname(path), length or None)
        except DiskFull:
            response.close()
            raise
        if total and self.max_size and total > self.max_size:
            response.close()
            raise TooBig(self.max_size)
        self._progress(file=path, total=total, got=got, mode='file')
        look_at = got + LOOK_EVERY
        try:
            with open(part, 'ab' if got else 'wb') as handle:
                while True:
                    if self.should_pause():
                        raise InterruptedError('pause')
                    data = data or response.read(CHUNK)
                    if not data:
                        break
                    handle.write(data)
                    got += len(data)
                    self.received += len(data)
                    data = b''
                    self._progress(got=got)
                    if not total and got >= look_at:       # taille inconnue : jamais jusqu'au dernier octet
                        look_at = got + LOOK_EVERY
                        self._room_for(os.path.dirname(path))
        except OSError as error:
            raise _disk_error(error, got)
        finally:
            response.close()
            self._last_progress(got=got)
        if total and got < total:
            raise IOError('téléchargement incomplet (%d/%d)' % (got, total))
        os.rename(part, path)
        return path

    def _hls(self, text, base, headers, folder, name):
        if '#EXT-X-STREAM-INF' in text:
            variant = pick_variant(text, base, self.max_height)
            if not variant:
                raise Unsupported('aucune variante')
            text, base = _read_text(variant, headers)
        init, segments = parse_media(text, base)
        path = os.path.join(folder, name + ('.mp4' if init else '.ts'))
        part = path + '.part'
        entry = self.store.get(self.key) or {}
        done, offset = 0, 0
        if os.path.exists(part) and entry.get('mode') == 'hls' and entry.get('total') == len(segments):
            # Reprise : segment et taille sont enregistrés ensemble ; ce qui a été écrit après
            # (segments pas encore notés) est coupé, sinon il serait en double.
            done, offset = int(entry.get('segment') or 0), int(entry.get('bytes') or 0)
            if not done or not offset or offset > os.path.getsize(part):
                done, offset = 0, 0
        self._progress(force=True, file=path, total=len(segments), got=done, segment=done,
                       bytes=offset, mode='hls')
        state = {'segment': done, 'bytes': offset}
        try:
            with open(part, 'r+b' if done else 'wb') as handle:
                if done:
                    handle.truncate(offset)
                    handle.seek(offset)
                elif init:
                    handle.write(self._segment(init, headers))
                for index in range(done, len(segments)):
                    if self.should_pause():
                        raise InterruptedError('pause')
                    # La taille d'un flux n'est écrite nulle part : elle se devine au bout de 5 %, d'après ce qui
                    # est déjà là (un quart de marge : un film qui tient n'est pas refusé pour un début chargé).
                    rest = None if index * 20 < len(segments) else \
                        state['bytes'] // max(1, index) * (len(segments) - index) * 3 // 4
                    self._room_for(folder, rest)
                    if self.max_size and rest is not None and state['bytes'] + rest > self.max_size:
                        raise TooBig(self.max_size)        # (4 Go téléchargés pour rien, sinon)
                    data = self._segment(segments[index], headers)
                    handle.write(data)
                    handle.flush()
                    self.received += len(data)
                    state = {'segment': index + 1, 'bytes': handle.tell()}
                    self._progress(got=index + 1, **state)
        except OSError as error:
            raise _disk_error(error, state['bytes'])
        finally:
            self._last_progress(got=state['segment'], **state)
        os.rename(part, path)
        return path

    def _segment(self, url, headers, tries=3):
        """Un morceau HLS, lu par petits bouts : la pause (vidéo lancée, Kodi qui s'arrête) se voit
        en quelques dixièmes de seconde, et un morceau anormalement gros n'emplit pas la mémoire."""
        for attempt in range(tries):
            try:
                response = _open(url, headers)
                try:
                    parts, size = [], 0
                    while True:
                        if self.should_pause():
                            raise InterruptedError('pause')
                        chunk = response.read(CHUNK)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > SEGMENT_MAX:
                            raise IOError('morceau HLS trop gros (%d Mo)' % (size // (1024 * 1024)))
                        parts.append(chunk)
                    return b''.join(parts)
                finally:
                    response.close()
            except InterruptedError:
                raise                          # (sous-classe d'OSError : jamais réessayée)
            except (IOError, OSError, HTTPError, HTTPException):
                if attempt == tries - 1:
                    raise
                for _ in range(4 * (attempt + 1)):     # 2 s, puis 4 s, sans manquer une pause
                    if self.should_pause():
                        raise InterruptedError('pause')
                    time.sleep(0.5)
        return b''


# --- Côté Kodi -----------------------------------------------------------------------------------

def store():
    from . import kodi
    return Store(kodi.profile_path('downloads.json'))


def folder():
    """Dossier choisi (clé USB…), sinon le dossier de l'extension. Un dossier choisi n'est jamais créé :
    clé débranchée, les films rempliraient la mémoire de la box à sa place. Lève NoFolder."""
    import xbmcvfs
    from . import kodi
    chosen = kodi.setting('dl_folder', '')
    if chosen:
        path = xbmcvfs.translatePath(chosen)
        if '://' in path:                        # smb://… : Python ne sait pas y écrire
            raise NoFolder(errno.EINVAL, 'dossier réseau')
        if not os.path.isdir(path):
            raise NoFolder(errno.ENOENT, 'dossier absent')
        return path
    path = os.path.dirname(kodi.profile_path('downloads', 'x'))
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)
    return path


def free_space(path):
    try:
        import shutil
        return shutil.disk_usage(path).free
    except Exception:
        return None


def order(ranked, max_height, quality_first=False, voice=''):
    """Ordre des essais. La qualité choisie (fichier plus léger) départage les liens de même son ; elle ne fait passer
    ni une version sous-titrée devant la française, ni un titre non confirmé ou un lien mort devant un bon."""
    from . import linkcheck, sources
    sounds = []                          # dans l'ordre de la lecture (réglages, langue choisie pour la série)

    def sound(cand):
        lang = cand.get('lang') or 'vf'                 # (sans langue : site français, voir sources.is_foreign)
        return '' if quality_first else 'fr' if lang in sources.FRENCH and voice in ('', 'fre') else lang
    for cand in ranked:
        if sound(cand) not in sounds:
            sounds.append(sound(cand))
    return sorted(ranked, key=lambda c: (c.get('alive') == linkcheck.DEAD, bool(c.get('unsure')),
                                         sounds.index(sound(c)), (c.get('height') or 0) > max_height))


def local_file(key):
    """Fichier téléchargé d'un titre (lecture hors ligne), ou ''. Trop petit : une page web, enregistrée comme
    un film avant la 2.25.0."""
    items = store().all() if key else []
    found = [e for e in items if e.get('key') == key]
    if key and key.startswith('movie:tmdb') and key.count(':') == 2:
        # Le même film sous une autre année (deux catalogues ne donnent pas toujours la même) : son affiche
        # dit « sur la box ». (Pas un fichier signalé « Mauvaise source » sous cette année-là.)
        from . import player
        film = key.rsplit(':', 1)[0] + ':'
        found += [e for e in items if e.get('key') != key and str(e.get('key')).startswith(film)
                  and e.get('state') == DONE and e.get('file') not in player.bad_sources(e['key'])]
    for entry in found:
        try:
            if entry.get('state') == DONE and os.path.getsize(entry.get('file') or '') >= smallest(entry):
                return entry['file']
        except OSError:
            pass
    return ''


def _inside():
    """Dossier des téléchargements dans la box, même quand une clé USB est choisie."""
    from . import kodi
    return os.path.dirname(kodi.profile_path('downloads', 'x'))


def _names(entry):
    """Noms possibles des morceaux d'un titre : avec son numéro TMDB, et sans (avant la 2.15.2)."""
    return {safe_name(entry), safe_name(dict(entry, tmdb=''))}


def _same_folder(one, other):
    try:
        return os.path.samefile(one, other)
    except OSError:
        return os.path.normpath(one) == os.path.normpath(other)


def clean_orphans():
    """Morceaux restés dans la box alors que leur titre est fini (ailleurs) ou n'est plus dans la liste. Renvoie
    les octets rendus. Un film fini n'est jamais touché ; liste illisible : rien non plus."""
    try:
        with open(store().path, 'r') as handle:
            items = json.load(handle)
        waiting = [name + '.' for entry in items if entry.get('state') != DONE for name in _names(entry)]
        found = os.listdir(_inside())
    except (IOError, OSError, ValueError, TypeError, AttributeError):
        return 0
    freed = 0
    for item in found:
        if item.endswith('.part') and not item.startswith(tuple(waiting)):
            path = os.path.join(_inside(), item)
            try:
                size = os.path.getsize(path)
                os.remove(path)
                freed += size
            except OSError:
                pass
    return freed


def add_from_params(params):
    """« Télécharger » sur un film ou un épisode."""
    from . import kodi, player
    from .kodi import T
    work, info = player.work_from_params(params)
    player._gather_details(info)
    entry = {'key': info['key'], 'title': info.get('title', ''), 'kind': info.get('kind', 'movie'),
             'show': info.get('show') or info.get('tvshowtitle') or '', 'season': info.get('season'),
             'episode': info.get('episode'), 'year': info.get('year'), 'tmdb': info.get('tmdb', ''),
             'art': info.get('art') or {}, 'play_url': info.get('play_url', ''), 'params': params}
    if store().add(entry):
        kodi.notify(T(33061) % entry['title'], ms=3000)
        kodi.HOME.setProperty('raketa.dl.wake', str(time.time()))
        publish()
    else:
        kodi.notify(T(33062) % entry['title'], ms=3000)


def remove(key, ask=True):
    import xbmcgui
    from . import kodi
    from .kodi import T
    entry = store().get(key)
    if not entry:
        return
    if ask and not xbmcgui.Dialog().yesno(kodi.NAME, T(33063) % entry.get('title', '')):
        return
    # Les fichiers d'abord : box pleine, la liste ne s'enregistre pas tant que la place n'est pas rendue.
    if entry.get('file'):
        if not _erase(entry['file']) and entry.get('size'):
            _erase_list().set(entry['file'], entry['size'])        # clé débranchée : effacé à son retour
        _erase(entry['file'] + '.part')
    places = [os.path.dirname(entry.get('file') or '')] + (entry.get('left') or [])
    for find in (_inside, folder):
        try:
            places.append(find())
        except OSError:                               # clé USB débranchée
            pass
    for place in filter(None, places):
        for name in _names(entry):
            drop_parts(place, name)
    store().remove(key)           # un téléchargement en cours s'arrête de lui-même (voir Worker)
    publish()
    _refresh()


def _erase(path):
    """Efface un fichier. Faux s'il est peut-être encore là (clé débranchée, écriture refusée)."""
    try:
        os.remove(path)
    except OSError:
        return os.path.isdir(os.path.dirname(path)) and not os.path.exists(path)
    return True


def _erase_list():
    from .store import JsonDict
    return JsonDict(os.path.join(os.path.dirname(store().path), 'dl_erase.json'))


def erase_later():
    """Films supprimés de la liste pendant que leur clé était débranchée : ils y seraient restés pour toujours, sans
    plus aucun moyen de les effacer d'ici. Pas s'ils ont été téléchargés de nouveau au même endroit."""
    waiting = _erase_list().all()
    if not waiting:
        return
    kept = {entry.get('file') for entry in store().all()}
    for path, size in waiting.items():
        try:
            other = os.path.getsize(path) != size          # un autre fichier du même nom, posé depuis : pas le nôtre
        except OSError:
            other = False
        if path in kept or other or _erase(path):
            _erase_list().pop(path)


def toggle_pause(key):
    entry = store().get(key)
    if not entry or entry.get('state') == DONE:
        return                                   # fini entre-temps : il reste téléchargé
    state = entry.get('state')
    store().update(key, state=QUEUED if state in (PAUSED, FAILED) else PAUSED, error='')
    from . import kodi
    kodi.HOME.setProperty('raketa.dl.wake', str(time.time()))
    publish()
    _refresh()


def _refresh():
    import xbmc
    from . import kodi
    kodi.HOME.setProperty('raketa.rev', str(int(time.time())))
    xbmc.executebuiltin('Container.Refresh')


def state_label(entry):
    from .kodi import T
    state = entry.get('state')
    if state == RUNNING:
        return T(33073) % percent(entry)
    if state == PAUSED:
        return T(33074) % percent(entry)
    if state == FAILED:
        return T(33075) % (entry.get('error') or '?')
    if state == QUEUED:
        return T(33072) + (' · ' + entry['error'] if entry.get('error') else '')
    return ''


def publish():
    """Rangée « Téléchargements » du skin, seulement si elle a quelque chose (adresse changée à
    chaque modification pour que Kodi la relise). Vrai si quelque chose a changé."""
    from . import catalog, kodi
    from .kodi import T
    from . import profiles
    home = kodi.HOME
    items = store().all()
    if not items or profiles.is_kids():          # (les téléchargements de la maison, pas pour les enfants)
        for name in ('label', 'path', 'sig'):
            home.clearProperty('raketa.downloads.' + name)
        return False
    done = sum(1 for e in items if e.get('state') == DONE)
    label = T(33081) % (done, len(items))       # dans la signature : la langue de Kodi peut changer
    sig = '%08x' % (zlib.crc32(repr([label] + [(e.get('key'), e.get('state'), e.get('error'), percent(e))
                                               for e in items]).encode('utf-8')) & 0xffffffff)
    if home.getProperty('raketa.downloads.sig') == sig and home.getProperty('raketa.downloads.path'):
        return False    # rien de neuf (un titre qui attend) : la rangée se rechargeait toutes les 10 s
    home.setProperty('raketa.downloads.sig', sig)
    home.setProperty('raketa.downloads.label', label)
    home.setProperty('raketa.downloads.path',
                     catalog.plugin_url(a='dl_row', w=1, v=str(int(time.time() * 10) % 100000)))
    return True


def actions(entry):
    """[(numéro de texte, action)] pour ce téléchargement : lire, pause, reprendre, réessayer, supprimer."""
    from . import cardmenu
    first = {DONE: (cardmenu.PLAY, 'play'), RUNNING: (cardmenu.PAUSE, 'pause'), QUEUED: (cardmenu.PAUSE, 'pause'),
             PAUSED: (cardmenu.RESUME, 'resume'), FAILED: (cardmenu.RETRY, 'retry')}.get(entry.get('state'))
    return ([first] if first else []) + [(cardmenu.ERASE, 'remove')]


def manage(key, action=''):
    """Clic sur un téléchargement : le choix (action vide), puis ce qui est choisi. Le menu a pu rester
    ouvert, ou la liste à l'écran, pendant que le téléchargement avançait : « Mettre en pause » sur un film
    fini le rendait illisible. Un choix qui n'a plus de sens rouvre donc le menu du moment."""
    from . import cardmenu, kodi
    entry = store().get(key)
    while entry and action not in [do for _text, do in actions(entry)]:
        action = cardmenu.ask(entry.get('title', ''), state_label(entry), actions(entry))
        if not action:
            return
        entry = store().get(key)
    if not entry:
        return
    kodi.log('Téléchargement %s : %s (%s)' % (entry.get('title'), action, state_label(entry)))
    if action == 'play' and entry.get('play_url'):
        if kodi.wait_free(30):
            # Ici même, sans PlayMedia (Kodi attendrait notre réponse) ; Raketa Flow pose la question
            # « Reprendre ? ».
            from . import player
            player.play_url(entry['play_url'])
    elif action in ('pause', 'resume', 'retry'):
        toggle_pause(key)
    elif action == 'remove':
        remove(key)


def needs_vstream(cand):
    from . import vstream
    path = cand.get('path', '')
    return vstream.is_vstream(path) and 'function=play' in path


def without_debrider(cand):
    """La même adresse vStream, demandée à l'hébergeur lui-même et plus au compte premium de vStream.
    vStream ne sait revenir à l'hébergeur que pour « Lecture » : pour donner un lien (addToPlaylist), un
    compte qui ne débride pas cet hébergeur, ou un abonnement fini, ne répond rien."""
    from . import sources, vstream
    path = cand.get('path', '')
    params = vstream.params_of(path)
    if params.get('sHosterIdentifier') not in sources.DEBRIDERS:
        return path
    real = sources.real_host(params, cand.get('label', ''))
    # (« site.com » : hébergeur inconnu de vStream, seul le compte peut l'ouvrir)
    return vstream.changed(path, {'sHosterIdentifier': real}) if real and '.' not in real else path


def _links_to_ask(cand):
    """Adresses à demander à vStream, dans l'ordre. Compte relié à Raketa : il vient d'être essayé
    (debrid.unrestrict). Compte connu de vStream seulement : lui d'abord, puis l'hébergeur."""
    from . import debrid, vstream
    path, direct = cand.get('path', ''), without_debrider(cand)
    name = vstream.params_of(path).get('sHosterIdentifier')
    if direct == path or any(p.vstream and p.vstream[0].split('_')[1] == name.replace('_', '')
                             for p in debrid.active()):
        return [direct]
    return [path, direct]


def resolve(cand, wait=25.0, cancelled=None):
    """Adresse finale d'une source (sans la lire) : compte premium, sinon vStream la calcule."""
    from . import debrid
    if cand.get('debrid'):
        link = debrid.unrestrict(cand)
        if link:
            return link
    path = cand.get('path', '')
    if not needs_vstream(cand):
        return path if path.startswith('http') else ''
    for one in _links_to_ask(cand):
        link, _ = _ask_vstream(one, wait, cancelled)
        if link or (cancelled and cancelled()):
            return link
    return ''


def ask(cand, wait, cancelled, on_wait=None):
    """(adresse finale, trop lent) d'une source vStream, pour la lire tout de suite. Kodi n'attend pas :
    Retour rend la main aussitôt, et vStream finit de son côté. ('', False) : vStream dit que le lien est
    mort (réponse immédiate, sans attendre la fin du délai)."""
    late = False
    for one in _links_to_ask(cand):
        link, late = _ask_vstream(one, wait, cancelled, on_wait, watched=True)
        if link or cancelled():
            return link, False
    return '', late


def _run_vstream(address, watched):
    """Lance vStream sans que Kodi attende. watched : renvoie un Event, mis quand il a fini (jamais dans
    le service : ce fil l'empêcherait de s'arrêter tant que vStream cherche)."""
    import xbmc
    if not watched:
        xbmc.executebuiltin('RunPlugin(%s)' % address)
        return None
    over = threading.Event()

    def run():
        try:
            xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Files.GetDirectory',
                                            'params': {'directory': address, 'media': 'files'}}))
        finally:
            over.set()
    thread = threading.Thread(target=run, name='raketa-vstream')
    thread.daemon = True
    thread.start()
    return over


def _ask_vstream(path, wait, cancelled, on_wait=None, watched=False):
    """(adresse finale calculée par vStream ou '', délai dépassé)."""
    import xbmc
    from . import kodi, vstream
    # vStream met sa réponse dans la liste de lecture de Kodi, commune à tout le monde : elle est reconnue à
    # son nom. (Avant : un clic, Retour, puis un autre titre, et le lien du premier film partait sous le nom
    # du second.)
    sweep()
    mark = '#r%010x' % random.getrandbits(40)
    name = '%s %s' % (vstream.params_of(path).get('sFileName') or kodi.NAME, mark)
    playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
    kodi.HOME.setProperty(WAITING, mark)
    answered = False
    try:
        over = _run_vstream(vstream.changed(path, {'function': 'addToPlaylist', 'sFileName': name}), watched)
        monitor = kodi.monitor()
        began = time.time()
        while time.time() < began + wait and not monitor.abortRequested() and not (cancelled and cancelled()):
            finished = over is not None and over.is_set()      # (lu avant la liste : la réponse y est déjà)
            for link, label in _entries(playlist):
                if mark in label:
                    playlist.remove(link)
                    answered = True
                    return link, False
            if finished:
                answered = True                  # rien ne viendra plus tard : le lien est mort
                return '', False
            if on_wait:
                on_wait(time.time() - began)
            monitor.waitForAbort(0.15 if watched else 0.25)
    finally:
        dropped = _dropped()
        if not answered:
            dropped.append((mark, int(time.time()) + LATE))
            kodi.HOME.setProperty(DROPPED, ' '.join('%s|%d' % one for one in dropped))
        if dropped:
            kodi.HOME.setProperty(WAITING, 'late')
        else:
            kodi.HOME.clearProperty(WAITING)
    return '', True


WAITING = 'raketa.dl.resolving'     # vStream répond : l'apparence cache sa notification « Liste de lecture »
DROPPED = 'raketa.dl.dropped'       # demandes abandonnées (Retour, délai) : leur réponse peut encore arriver
LATE = 30                           # s


def _entries(playlist):
    """[(adresse, nom)] de la liste de lecture de Kodi. Par JSON-RPC : lire « playlist[n] » attend l'écran en
    retenant tous les scripts, donc la vidéo qui joue ou que Kodi est en train de fermer."""
    from . import kodi
    if not playlist.size():
        return []
    found = kodi.jsonrpc('Playlist.GetItems', {'playlistid': 1, 'properties': ['mediapath']}) or {}
    return [(item.get('mediapath') or item.get('file') or '', item.get('label') or '')
            for item in found.get('items') or []]


def _dropped():
    from . import kodi
    words = [word.partition('|') for word in kodi.HOME.getProperty(DROPPED).split()]
    return [(mark, int(until)) for mark, _, until in words if until.isdigit()]


def sweep():
    """Réponse de vStream arrivée trop tard : retirée de la liste de lecture de Kodi, sinon ce film-là se
    lancerait à la fin de la vidéo en cours. Appelée par le service, et avant chaque demande."""
    from . import kodi
    dropped = _dropped()
    if not dropped:
        return
    import xbmc
    playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
    for link, label in _entries(playlist):
        if any(mark in label for mark, _ in dropped):
            playlist.remove(link)
    left = [one for one in dropped if one[1] > time.time()]
    if left:
        kodi.HOME.setProperty(DROPPED, ' '.join('%s|%d' % one for one in left))
        return
    kodi.HOME.clearProperty(DROPPED)
    if kodi.HOME.getProperty(WAITING) == 'late':
        kodi.HOME.clearProperty(WAITING)


class Worker(object):
    """Fil du service : un téléchargement à la fois, en pause pendant les vidéos."""
    net_lost = net_at = 0.0              # depuis quand la connexion manque, dernière vérification
    net_forced = False                   # essai fait quand même, au bout de NET_ANYWAY
    turned = ()                          # titres déjà essayés ainsi : au suivant
    bad_at = 0.0                         # heure de l'écriture refusée
    worn = ('', 0, 0)                    # clé qui refuse par moments : titre, octets écrits au mieux, essais sans progrès
    reasons = True                       # un titre en attente porte peut-être encore « la clé refuse l'écriture »
    bad_told = None                      # clé qui refuse l'écriture : dit quand (redit si on a touché à la liste depuis)

    def __init__(self, monitor):
        self.monitor = monitor
        self.folder_told = False
        self.full_told = ''              # titre arrêté faute de place, sans pouvoir l'écrire dans la liste
        self.box_told = ''               # titre pour lequel « plus de place sur la box » a été dit
        self.bad_folder = ''             # dossier qui a refusé l'écriture
        self.size_limits = {}            # {clé : plus gros fichier accepté}, appris à la première erreur

    def _folder_ready(self, job):
        """Clé USB débranchée ou pas encore montée : les titres attendent son retour au lieu de passer
        l'un après l'autre en « échec ». Dit une fois."""
        from . import kodi
        from .kodi import T
        try:
            from .store import writable
            place = folder()
            self.folder_told = False
            if self.bad_folder == place and not writable(place):
                if time.monotonic() - self.bad_at >= REFUSING:
                    self._tell_refused(job)  # les titres attendent une clé en bon état
                return False
            self.bad_folder, self.bad_told = '', None
            self._forget_reasons()
            return True
        except OSError as error:
            self._forget_reasons()
            if not self.folder_told:
                self.folder_told = True
                kodi.log('Téléchargements : %s' % error)
                kodi.notify(T(33531 if getattr(error, 'errno', None) == errno.EINVAL else 33530), ms=6000)
            if job.get('state') == RUNNING:
                self._note(job['key'], state=QUEUED)
                publish()
            return False

    def _refused(self, key, target):
        """Une écriture a été refusée : est-ce la clé ? Avant, chaque lien était essayé, tous passaient pour morts, et
        le titre repartait sans fin. Il attend, ses liens et son morceau sont gardés ; _folder_ready dit pourquoi : clé
        débranchée (son dossier met quelques secondes à disparaître), ou clé qui refuse. Faux : la clé va bien."""
        from .store import writable
        if not self.monitor.waitForAbort(5) and os.path.isdir(target) and writable(target):
            return False
        self.bad_folder, self.bad_at = target, time.monotonic()
        self._note(key, state=QUEUED, error='')
        return True

    def _worn_out(self, key, target, name):
        """La clé a refusé, puis réécrit (mauvais contact, clé usée). Vrai si le titre n'avance plus : trois essais
        sans que son fichier ne grandisse. Les octets reçus ne comptent pas, ils ne sont peut-être pas écrits."""
        title, best, tries = self.worn
        if title != key:
            best, tries = 0, 0
        size = part_size(target, name)
        self.worn = (key, max(best, size), 0 if size >= best + 1024 * 1024 else tries + 1)
        return self.worn[2] > RETRIES

    def _forget_reasons(self):
        """La clé va bien, ou n'est plus là : aucun titre en attente ne dit plus qu'elle refuse l'écriture."""
        if not self.reasons:
            return
        self.reasons = False
        for entry in store().all():
            if entry.get('state') == QUEUED and entry.get('error'):
                self._note(entry['key'], error='')

    def _tell_refused(self, job):
        """La clé est là, mais refuse l'écriture : dit une fois, et de nouveau après « Réessayer » ou un ajout."""
        from . import kodi
        from .kodi import T
        touched = kodi.HOME.getProperty('raketa.dl.wake')
        if self.bad_told != touched:
            self.bad_told = touched
            kodi.notify(T(33565), ms=8000)
        if job.get('error') != T(33564):
            self.reasons = True
            self._note(job['key'], error=T(33564))
            publish()

    @staticmethod
    def _drive(target):
        """De quelle clé il s'agit : une autre au même endroit n'a pas la même taille."""
        try:
            facts = os.statvfs(target)
            return '%s|%d' % (target, facts.f_blocks * facts.f_frsize)
        except (AttributeError, OSError):
            return target

    def _net_gone(self, key):
        """Un essai vient de rater : si c'est la box qui n'a plus Internet (coupure de courant, box internet qui
        redémarre), le titre attend au lieu de passer en « échec », lui puis toute la file. Vrai si c'est ça."""
        from . import kodi, network, player
        if player._offline():
            if self.net_forced:                      # (la vérification se trompe peut-être : au titre suivant)
                self.turned = tuple(k for k in self.turned if k != key) + (key,)
        elif self.net_forced or not network.wrong_date():
            return False                             # Internet répond ; l'heure, elle, n'est pas venue en 10 min
        if not self.net_lost:
            kodi.log('Téléchargements : pas d\'Internet (ou pas encore l\'heure), ils reprendront tout seuls')
        self.net_lost, self.net_forced = time.monotonic(), False
        self.net_at = self.net_lost
        self._note(key, state=QUEUED, error='')
        return True

    def _net_ready(self):
        """Internet manquait au dernier essai : on attend qu'il réponde avant de chercher de nouveau des liens."""
        from . import network
        if not self.net_lost:
            return True
        now = time.monotonic()
        if now - self.net_at < NET_EVERY:
            return False
        self.net_at = now
        if network.check(should_stop=self.monitor.abortRequested):
            self.net_lost, self.net_forced, self.turned = 0.0, False, ()
            return True
        if now - self.net_lost >= NET_ANYWAY:
            self.net_lost, self.net_forced = 0.0, True
            return True
        return False

    @staticmethod
    def _reason(text):
        """Pourquoi un titre passe en échec : la date de la box, si c'est elle."""
        from . import network
        from .kodi import T
        return T(33566) if network.wrong_date() else text

    @staticmethod
    def _note(key, **fields):
        """Note l'état d'un titre. Disque plein : ce fil doit survivre, sinon plus rien ne se télécharge
        jusqu'au prochain démarrage de Kodi."""
        from . import kodi
        try:
            store().carry_on(key, **fields)
        except (IOError, OSError) as error:
            kodi.log('Téléchargements : liste non enregistrée (%s)' % error)

    def _no_room(self, key, target, name):
        """Plus de place : le titre passe en pause, et le message dit quoi faire. Si la box elle-même est pleine,
        son morceau est effacé avant tout : sans un octet libre, plus rien ne s'enregistre (liste, reprises)."""
        from . import kodi
        from .kodi import T
        fields = {}
        if max(free_space(target) or 0, free_space(os.path.dirname(store().path)) or 0) < FULL_BOX:
            drop_parts(target, name)
            fields = {'got': 0, 'segment': 0, 'bytes': 0}
        told, self.full_told = self.full_told, ''
        try:
            store().update(key, state=PAUSED, error=T(33064), **fields)
        except (IOError, OSError) as error:
            kodi.log('Téléchargements : liste non enregistrée (%s)' % error)
            self.full_told = key                     # (il repassera ici toutes les 10 s : dit une fois)
        if told != key:
            kodi.notify(T(33064), ms=6000)

    @staticmethod
    def _leave_old_folder(job, target):
        """Dossier changé dans Réglages (la box, puis une clé USB) : le morceau commencé dans l'ancien ne servira
        plus et garderait la place. Ancien dossier absent (clé débranchée) : retenu, effacé quand il revient.
        Renvoie le titre à jour."""
        old, places = os.path.dirname(job.get('file') or ''), list(job.get('left') or [])
        if old and old not in places:
            places.append(old)
        places = [place for place in places if not _same_folder(place, target)]
        for place in places:
            for name in _names(job):
                drop_parts(place, name)
        fields = {'left': [place for place in places if not os.path.isdir(place)]}
        if old in places and old not in fields['left']:
            fields.update(file='', part_source='', got=0, total=0, segment=0, bytes=0, mode='')
        if fields['left'] != (job.get('left') or []) or len(fields) > 1:
            store().update(job['key'], **fields)
        return dict(job, **fields)

    def _paused(self):
        from . import kodi
        if self.monitor.abortRequested() or not kodi.setting_bool('dl_enabled', True):
            return True
        if kodi.setting_bool('dl_pause_playing', True) and kodi.playing():
            return True
        return False

    @staticmethod
    def _idle():
        import xbmc
        from . import kodi
        return not kodi.playing() and xbmc.getGlobalIdleTime() >= IDLE_BEFORE_RESOLVE

    def run(self):
        import xbmc
        from . import kodi
        publish()
        changed = False
        while not self.monitor.waitForAbort(10):
            if self._paused():
                continue
            if changed and self._refresh_open_list():
                changed = False
            try:
                erase_later()
            except Exception:                # (liste illisible à cet instant : au prochain tour)
                pass
            job = store().next_job(self.turned)
            if not job or not self._folder_ready(job) or not self._net_ready():
                continue
            try:
                self.download(job)
                self.box_told = ''
            except Exception as error:     # un titre raté ne doit pas arrêter le service
                kodi.log('Téléchargement %s : %s' % (job.get('title'), error), xbmc.LOGWARNING)
                if _no_space(error):
                    # Box pleine (le film, lui, va peut-être sur une clé) : dit une fois. Le titre reste en attente
                    # et repart tout seul quand la place revient.
                    if job['key'] not in (self.full_told, self.box_told):
                        self.box_told = job['key']
                        kodi.notify(kodi.T(33537), ms=8000)
                elif not self._net_gone(job['key']):
                    self._note(job['key'], state=FAILED, error=self._reason(kodi.T(33559)))
            kodi.HOME.clearProperty('raketa.dl.now')
            changed = publish() or changed
            if changed and self._refresh_open_list():
                changed = False

    @staticmethod
    def _refresh_open_list():
        """La liste des téléchargements est à l'écran : elle montre « Téléchargé » et non plus 45 %. Jamais
        pendant que Kodi attend une réponse ou qu'une fenêtre est ouverte (deux attentes à la fois le font
        quitter), ni juste après un appui. Vrai si c'est fait, ou s'il n'y a rien à relire."""
        import xbmc
        from . import kodi
        if not xbmc.getCondVisibility('Window.IsActive(videos) + String.Contains(Container.FolderPath,a=dl_row)'):
            return True
        if not kodi.wait_free(0) or xbmc.getCondVisibility('System.HasActiveModalDialog') \
                or xbmc.getGlobalIdleTime() < 3:
            return False
        xbmc.executebuiltin('Container.Refresh')
        return True

    def download(self, job):
        import xbmc
        from . import kodi, player, relay, voices
        from .kodi import T
        key, name = job['key'], safe_name(job)
        target = folder()
        relay.make_room()                  # la réserve de la dernière vidéo (jusqu'à 3 Go) rend sa place
        free = free_space(target)
        # Déjà commencé ici : seule la suite doit tenir, et le Fetcher la compte (avant : 300 Mo manquants
        # refusés avec 600 Mo libres).
        started = job.get('part_source') and parts(target, name)
        if free is not None and free < (SPARE if started else MIN_FREE):
            self._no_room(key, target, name)
            return
        job = self._leave_old_folder(job, target)
        if not store().carry_on(key, state=RUNNING, error=''):
            return
        checked = {'at': 0.0, 'stop': False}

        def should_stop():
            """Pause demandée (vidéo, réglage) ou titre mis en pause / supprimé dans la liste."""
            if self._paused():
                return True
            now = time.time()
            if now - checked['at'] >= 2:
                checked['at'] = now
                try:
                    current = store().get(key, strict=True)
                except (IOError, OSError):
                    return checked['stop']       # liste illisible à cet instant : ni supprimé, ni en pause
                checked['stop'] = current is None or current.get('state') == PAUSED
            return checked['stop']
        work, info = player.work_from_params(job.get('params') or {})
        # (une recherche vStream peut durer 40 s : elle s'arrête si Kodi s'arrête ou qu'une vidéo
        # démarre, sinon Kodi coupe le service en pleine mise à jour)
        ranked = player.find_ranked(work, key, should_stop=should_stop)[0]
        checked['at'] = 0.0
        if should_stop():
            store().carry_on(key, state=QUEUED)     # reprendra plus tard, pas « aucune source »
            return
        if not ranked:
            if not self._net_gone(key):
                store().carry_on(key, state=FAILED, error=self._reason(T(33065)))
            return
        max_height = HEIGHTS.get(kodi.setting_int('dl_quality', 1), 720)
        # Sources sous la qualité choisie d'abord (fichier plus léger), les autres en secours.
        allowed = order(ranked, max_height, kodi.setting_int('priority', 0) == 1,
                        voices.choice(info).get('lang', ''))
        adopt_parts(target, safe_name(dict(job, tmdb='')), name)

        shown = {'at': time.time(), 'percent': percent(job)}

        def progress(entry):
            now, done = time.time(), percent(entry)
            kodi.HOME.setProperty('raketa.dl.now', '%s · %d %%' % (entry.get('title', ''), done))
            # La rangée avance aussi, tous les 10 % et 30 s au moins : chaque fois, Kodi la relit.
            if now - shown['at'] >= ROW_EVERY and abs(done - shown['percent']) >= 10 and self._idle():
                shown.update(at=now, percent=done)
                publish()

        def source_id(cand):
            return cand.get('path') or cand.get('url') or cand.get('label') or ''

        # La source du morceau déjà téléchargé passe devant : il reprend au lieu de recommencer.
        started = job.get('part_source')
        if started:
            allowed.sort(key=lambda c: 0 if source_id(c) == started else 1)
        fetcher = Fetcher(store(), key, should_stop, max_height, progress)
        drive = self._drive(target)
        known = dict([job['big']]) if job.get('big') else {}         # (appris avant le dernier redémarrage)
        fetcher.max_size = self.size_limits.get(drive) or known.get(drive) or (FAT_MAX if _on_fat(target) else 0)
        last_error, dead = '', False
        silent = False                                  # un site au moins n'a pas répondu du tout

        def keep_part(cand):
            """Le morceau déjà téléchargé vient de cette source : elle est réessayée plus tard (3 fois
            de suite au plus sans progrès) au lieu de jeter ce morceau pour une autre source."""
            entry = store().get(key) or {}
            if entry.get('part_source') != source_id(cand) or not (entry.get('got') or entry.get('bytes')):
                return False
            retries = int(entry.get('retries') or 0)
            if retries >= RETRIES:
                return False
            store().carry_on(key, state=QUEUED, retries=retries + 1, error='')
            return True
        for cand in allowed[:MAX_SOURCES]:
            if should_stop() or (needs_vstream(cand) and not self._idle()):
                # vStream passe par la liste de lecture de Kodi : jamais pendant une vidéo, et
                # seulement quand la télécommande est au repos (rien ne s'affiche par-dessus).
                store().carry_on(key, state=QUEUED)
                return
            url = resolve(cand)
            if not url:
                if self._net_gone(key):
                    return
                last_error, dead, silent = T(33543), True, True
                if keep_part(cand):
                    return                              # (site lent pour l'instant : réessayé plus tard)
                continue
            fetcher.received = 0
            # La rangée dit « Téléchargement… » et plus « En attente ». (Pas avant : télécommande en main, la
            # recherche s'arrête et reprend toutes les 10 s, et la rangée se rechargerait à chaque fois.)
            publish()
            try:
                path = fetcher.fetch(url, target, name, source_id(cand))
            except InterruptedError:
                try:
                    current = store().get(key, strict=True)
                except (IOError, OSError):
                    return                              # on ne sait pas : le morceau reste, il reprendra
                if current is None:                     # supprimé pendant le téléchargement
                    drop_parts(target, name)
                else:
                    store().carry_on(key, state=QUEUED)     # reprendra après la vidéo
                return
            except DiskFull as error:
                kodi.log('Téléchargement %s : disque plein (%s)' % (job.get('title'), error), xbmc.LOGWARNING)
                self._no_room(key, target, name)
                return
            except TooBig as error:
                fetcher.max_size = int(error.args[0])       # (les sources aussi grosses sont passées)
                self.size_limits[drive] = fetcher.max_size
                store().carry_on(key, big=[drive, fetcher.max_size])
                last_error = T(33532) or 'fichier trop gros'
                kodi.log('Téléchargement %s : fichier trop gros pour ce disque' % job.get('title'), xbmc.LOGWARNING)
                drop_parts(target, name)
                continue
            except Unsupported as error:
                last_error = T(error.text)
                kodi.log('Téléchargement %s : source écartée (%s)' % (job.get('title'), error))
                if isinstance(error, NotVideo):         # lien mort : « Réessayer » en cherchera d'autres
                    dead = True
                    if keep_part(cand):
                        return                          # (page d'attente de l'hébergeur : le morceau reste)
                continue
            except (IOError, OSError, HTTPError, HTTPException) as error:
                last_error, dead = T(33543 if isinstance(error, HTTPError) else 33559), True
                silent = silent or not isinstance(error, HTTPError)
                kodi.log('Téléchargement %s : %s' % (job.get('title'), error), xbmc.LOGWARNING)
                if _no_space(error):                    # (en écrivant la liste, pas le film)
                    self._no_room(key, target, name)
                    return
                if _broken_disk(error, target):
                    if self._refused(key, target):
                        return
                    # Mauvais contact, clé usée qui écrit encore un peu : même lien plus tard, son morceau est gardé.
                    # Un autre lien irait sur la même clé. Sans progrès, 3 essais, puis c'est dit.
                    if self._worn_out(key, target, name):
                        store().carry_on(key, state=FAILED, error=T(33564))
                        kodi.notify(T(33565), ms=8000)
                    else:
                        store().carry_on(key, state=QUEUED, error='')
                    return
                if not os.path.isdir(target):               # clé débranchée : le titre attend son retour
                    store().carry_on(key, state=QUEUED)
                    return
                if not isinstance(error, HTTPError) and self._net_gone(key):
                    return                              # (HTTPError : un serveur a répondu)
                if fetcher.received >= 1024 * 1024 and not getattr(fetcher, 'restarted', False):
                    # Coupure après un vrai progrès : on garde le morceau et on reprendra avec
                    # cette même source au prochain tour (compteur remis à zéro : ça avance).
                    # Un serveur qui ne sait pas reprendre repart de zéro à chaque fois : ces
                    # essais-là comptent (keep_part), sinon le téléchargement tournerait sans fin.
                    store().carry_on(key, state=QUEUED, retries=0, error='')
                    return
                if keep_part(cand):
                    return                              # erreur passagère (503…) : le morceau reste
                continue
            size = os.path.getsize(path) if os.path.exists(path) else 0
            if size < smallest(job):                    # reste de fichier, message d'erreur : jamais annoncé
                last_error, dead = T(33543), True
                kodi.log('Téléchargement %s : %d octets seulement, source écartée' % (job.get('title'), size))
                try:
                    os.remove(path)
                except OSError:
                    pass
                continue
            store().update(key, state=DONE, file=path, size=size, source=cand.get('host', ''),
                           finished=int(time.time()), retries=0, part_source='')
            kodi.notify(T(33066) % job.get('title', ''), ms=5000)
            player._tell_unsure([cand])               # « Le Roi lion » sans année : à vérifier
            kodi.log('Téléchargé : %s (%d Mo)' % (path, size // (1024 * 1024)))
            return
        if silent and self._net_gone(key):
            return
        if dead:                            # liens morts : « Réessayer » en cherchera d'autres
            player.source_cache().put(key, {'ranked': []})
        store().carry_on(key, state=FAILED, error=self._reason(last_error[:120] or T(33065)))
