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


RETRIES = 3                 # coupures réseau tolérées sur une même source avant de passer à la suivante
SPARE = 100 * 1024 * 1024   # place gardée libre en plus de la taille du fichier


class Unsupported(Exception):
    """Source impossible à enregistrer (flux chiffré, playlist vide…) : on essaie la suivante."""


class DiskFull(Exception):
    """Plus de place sur le disque ou la clé USB : inutile d'essayer une autre source."""


class TooBig(Exception):
    """La clé (FAT32) refuse un fichier de plus de 4 Go : une source plus légère peut encore convenir."""


class NoFolder(OSError):
    """Dossier choisi absent (clé USB débranchée, pas encore montée) ou sur le réseau : on attend."""


def drop_parts(folder, name):
    """Efface les morceaux (.part) d'un titre, quelle que soit leur extension."""
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for item in names:
        if item.startswith(name + '.') and item.endswith('.part'):
            try:
                os.remove(os.path.join(folder, item))
            except OSError:
                pass


def _no_space(error):
    return isinstance(error, OSError) and getattr(error, 'errno', None) in (errno.ENOSPC, errno.EDQUOT)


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


def pick_variant(text, base, max_height=1080):
    """Variante d'une playlist HLS maîtresse : la plus haute qualité sous la limite."""
    best, fallback = None, None
    lines = [line.strip() for line in text.splitlines()]
    for index, line in enumerate(lines):
        if not line.startswith('#EXT-X-STREAM-INF'):
            continue
        uri = next((l for l in lines[index + 1:] if l and not l.startswith('#')), '')
        if not uri:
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

    def _load(self):
        try:
            with open(self.path, 'r') as handle:
                data = json.load(handle)
            return data if isinstance(data, list) else []
        except (IOError, OSError, ValueError):
            return []

    def _save(self, items):
        from .store import temp_name
        tmp = temp_name(self.path)
        with open(tmp, 'w') as handle:
            json.dump(items, handle)
        os.replace(tmp, self.path) if hasattr(os, 'replace') else os.rename(tmp, self.path)

    def all(self):
        return self._load()

    def get(self, key):
        return next((e for e in self._load() if e.get('key') == key), None)

    def _guard(self):
        from .store import locked
        return locked(self.path)

    def add(self, entry):
        with self.lock, self._guard():
            items = self._load()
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
            items = self._load()
            for entry in items:
                if entry.get('key') == key:
                    entry.update(fields)
            self._save(items)

    def carry_on(self, key, **fields):
        """Comme update(), sauf si l'utilisateur a mis en pause entre-temps : son choix reste.
        Faux s'il a mis en pause ou supprimé."""
        with self.lock, self._guard():
            items = self._load()
            entry = next((e for e in items if e.get('key') == key), None)
            if entry is None or entry.get('state') == PAUSED:
                return False
            entry.update(fields)
            self._save(items)
            return True

    def remove(self, key):
        with self.lock, self._guard():
            items = self._load()
            gone = [e for e in items if e.get('key') == key]
            self._save([e for e in items if e.get('key') != key])
            return gone[0] if gone else None

    def next_job(self):
        """Prochain titre à télécharger : celui en cours d'abord, puis le plus ancien en attente."""
        items = self._load()
        for state in (RUNNING, QUEUED):
            waiting = sorted((e for e in items if e.get('state') == state), key=lambda e: e.get('added', 0))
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

    def claim(self, folder, name, source):
        """Un morceau déjà téléchargé ne reprend qu'avec la même source : sinon le fichier
        mélangerait deux vidéos différentes."""
        entry = self.store.get(self.key) or {}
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
        length = int(response.headers.get('Content-Length') or 0)
        total = got + length if length else 0
        free = free_space(os.path.dirname(path))
        if length and free is not None and free < length + SPARE:
            response.close()
            raise DiskFull('%d Mo libres' % (free // (1024 * 1024)))
        if total and self.max_size and total > self.max_size:
            response.close()
            raise TooBig(self.max_size)
        self._progress(file=path, total=total, got=got, mode='file')
        try:
            with open(part, 'ab' if got else 'wb') as handle:
                while True:
                    if self.should_pause():
                        raise InterruptedError('pause')
                    data = response.read(CHUNK)
                    if not data:
                        break
                    handle.write(data)
                    got += len(data)
                    self.received += len(data)
                    self._progress(got=got)
        except OSError as error:
            raise _disk_error(error, got)
        finally:
            response.close()
            self._progress(force=True, got=got)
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
                    data = self._segment(segments[index], headers)
                    handle.write(data)
                    handle.flush()
                    self.received += len(data)
                    state = {'segment': index + 1, 'bytes': handle.tell()}
                    self._progress(got=index + 1, **state)
        except OSError as error:
            raise _disk_error(error, state['bytes'])
        finally:
            self._progress(force=True, got=state['segment'], **state)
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


def local_file(key):
    """Fichier téléchargé d'un titre (lecture hors ligne), ou ''."""
    entry = store().get(key) if key else None
    if entry and entry.get('state') == DONE and entry.get('file') and os.path.exists(entry['file']):
        return entry['file']
    return ''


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
    store().remove(key)           # un téléchargement en cours s'arrête de lui-même (voir Worker)
    for path in (entry.get('file'), (entry.get('file') or '') + '.part'):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
    try:
        drop_parts(os.path.dirname(entry.get('file') or '') or folder(), safe_name(entry))
    except Exception:
        pass
    publish()
    _refresh()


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
        return T(33072)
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
    sig = '%08x' % (zlib.crc32(repr([(e.get('key'), e.get('state'), e.get('error'), percent(e))
                                     for e in items]).encode('utf-8')) & 0xffffffff)
    if home.getProperty('raketa.downloads.sig') == sig and home.getProperty('raketa.downloads.path'):
        return False    # rien de neuf (un titre qui attend) : la rangée se rechargeait toutes les 10 s
    home.setProperty('raketa.downloads.sig', sig)
    done = sum(1 for e in items if e.get('state') == DONE)
    home.setProperty('raketa.downloads.label', T(33081) % (done, len(items)))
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
    """[(adresse, nom)] de la liste de lecture de Kodi (elle peut changer pendant qu'on la lit)."""
    out = []
    try:
        for index in range(playlist.size()):
            out.append((playlist[index].getPath(), playlist[index].getLabel()))
    except Exception:
        pass
    return out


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

    def __init__(self, monitor):
        self.monitor = monitor
        self.folder_told = False

    def _folder_ready(self, job):
        """Clé USB débranchée ou pas encore montée : les titres attendent son retour au lieu de passer
        l'un après l'autre en « échec ». Dit une fois."""
        from . import kodi
        from .kodi import T
        try:
            folder()
            self.folder_told = False
            return True
        except OSError as error:
            if not self.folder_told:
                self.folder_told = True
                kodi.log('Téléchargements : %s' % error)
                kodi.notify(T(33531 if getattr(error, 'errno', None) == errno.EINVAL else 33530), ms=6000)
            if job.get('state') == RUNNING:
                store().carry_on(job['key'], state=QUEUED)
                publish()
            return False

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
            job = store().next_job()
            if not job or not self._folder_ready(job):
                continue
            try:
                self.download(job)
            except Exception as error:     # un titre raté ne doit pas arrêter le service
                kodi.log('Téléchargement %s : %s' % (job.get('title'), error), xbmc.LOGWARNING)
                store().carry_on(job['key'], state=FAILED, error=str(error)[:120])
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
        from . import kodi, player, relay
        from .kodi import T
        key = job['key']
        target = folder()
        relay.make_room()                  # la réserve de la dernière vidéo (jusqu'à 3 Go) rend sa place
        free = free_space(target)
        if free is not None and free < MIN_FREE:
            store().update(key, state=PAUSED, error=T(33064))
            kodi.notify(T(33064), ms=6000)
            return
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
                current = store().get(key)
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
            store().carry_on(key, state=FAILED, error=T(33065))
            return
        max_height = HEIGHTS.get(kodi.setting_int('dl_quality', 1), 720)
        # Sources sous la qualité choisie d'abord (fichier plus léger), les autres en secours.
        allowed = sorted(ranked, key=lambda c: 1 if (c.get('height') or 0) > max_height else 0)
        name = safe_name(job)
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
        last_error, dead = '', False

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
                last_error, dead = 'lien non résolu', True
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
                current = store().get(key)
                if current is None:                     # supprimé pendant le téléchargement
                    drop_parts(target, name)
                else:
                    store().carry_on(key, state=QUEUED)     # reprendra après la vidéo
                return
            except DiskFull as error:
                kodi.log('Téléchargement %s : disque plein (%s)' % (job.get('title'), error), xbmc.LOGWARNING)
                store().update(key, state=PAUSED, error=T(33064))
                kodi.notify(T(33064), ms=6000)
                return
            except TooBig as error:
                fetcher.max_size = int(error.args[0])       # (les sources aussi grosses sont passées)
                last_error = T(33532) or 'fichier trop gros'
                kodi.log('Téléchargement %s : fichier trop gros pour ce disque' % job.get('title'), xbmc.LOGWARNING)
                drop_parts(target, name)
                continue
            except Unsupported as error:
                last_error = str(error)
                kodi.log('Téléchargement %s : source écartée (%s)' % (job.get('title'), error))
                continue
            except (IOError, OSError, HTTPError, HTTPException) as error:
                last_error, dead = str(error), True
                kodi.log('Téléchargement %s : %s' % (job.get('title'), error), xbmc.LOGWARNING)
                if not os.path.isdir(target):               # clé débranchée : le titre attend son retour
                    store().carry_on(key, state=QUEUED)
                    return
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
            store().update(key, state=DONE, file=path, size=size, source=cand.get('host', ''),
                           finished=int(time.time()), retries=0, part_source='')
            kodi.notify(T(33066) % job.get('title', ''), ms=5000)
            kodi.log('Téléchargé : %s (%d Mo)' % (path, size // (1024 * 1024)))
            return
        # Liens morts : « Réessayer » en cherche d'autres. Box sans internet : rien ne dit qu'ils le sont.
        if dead and not player._offline():
            player.source_cache().put(key, {'ranked': []})
        store().carry_on(key, state=FAILED, error=last_error[:120] or T(33065))
