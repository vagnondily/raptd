# -*- coding: utf-8 -*-
"""Relais vidéo : une seule connexion vers l'hébergeur, et la suite gardée d'avance sur la box.

Pour avancer dans une vidéo (barre, +10 s, « Passer l'intro », reprise), Kodi ouvre une deuxième
connexion et garde la première. Certains hébergeurs n'en acceptent qu'une : la deuxième reste sans
réponse, Kodi attend 20 s, puis la lecture casse. Kodi lit donc ces vidéos à travers le relais, une
adresse de la box (127.0.0.1) tenue par le service :
- jamais plus d'une connexion vers l'hébergeur ; pour aller ailleurs, l'ancienne est fermée d'abord ;
- la suite se télécharge pendant la lecture, même en pause, dans un fichier de la box : avancer dans
  ce qui est déjà reçu est immédiat ;
- une coupure est reprise au même octet, sans que Kodi la voie ;
- une vidéo que le relais ne sait pas lire est rendue à Kodi telle quelle (redirection).
Le fichier disparaît à la vidéo suivante, ou quand Kodi se ferme.

La première moitié (Blocks, Source, Relay) n'a pas besoin de Kodi.
"""
import errno
import hashlib
import http.client
import os
import re
import socket
import ssl
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit

MB = 1024 * 1024
BLOCK = MB                   # la vidéo est gardée par blocs de 1 Mo
CHUNK = 128 * 1024
ENDS = 2                     # premiers et derniers blocs jamais effacés (l'index de la vidéo y est)
BEHIND = 24                  # blocs gardés derrière la lecture (« -10 s » immédiat)
SKIP = MB                    # trou plus petit : lu et jeté, plus rapide qu'une nouvelle connexion
FAST = 32 * MB               # réserve remplie à pleine vitesse ; au-delà, plus doucement
CALM_RATE = 3 * MB           # octets/s une fois cette réserve faite (la box garde du débit et du calme)
ANSWER = 12                  # s : une vidéo commencée doit continuer d'arriver
FIRST = 17                   # s : première réponse (un hébergeur surchargé en met 14 ; Kodi, lui, attend 20 s :
                             # il reste de quoi redemander une fois)
CONNECT = 4                  # s : une de ses adresses reste muette : la suivante est essayée
PATIENCE = 45                # s : Kodi attend un morceau au plus ce temps
TRIES = 6                    # échecs de suite avant d'abandonner
DEAD_TRIES = 2               # rien n'a jamais répondu à cette adresse (refus, nom inconnu, TLS) : lien mort
VERDICT = 8                  # s : Kodi redemande aussitôt un lien mort : la même réponse suffit
BUSY = (429, 503, 509)       # « trop de connexions » : l'ancienne n'est pas encore comptée comme fermée
YIELD = 1.5                  # s : l'ancienne lecture ne reprend la connexion que si la nouvelle ne lit plus
LEAD = 16 * MB               # une ancienne lecture qui prend tout ça est celle que Kodi suit de nouveau
NEAR = 4 * MB                # réserve d'une ancienne lecture qui avance, tant qu'on n'en est pas sûr
IDLE = 1                     # s sans lecteur : la connexion est fermée (la vidéo suivante peut vouloir la sienne)
POLL = 0.5                   # s : la porte regarde s'il faut se fermer
KEEP = 1800                  # s : vidéo arrêtée, sa réserve reste (reprise immédiate)

IN_MEMORY = 32               # blocs gardés en mémoire quand le fichier de la réserve est perdu
REFUSE = 1                   # s : vidéo quittée : Kodi redemande aussitôt la suite, elle lui est refusée
FULL = (errno.ENOSPC, errno.EDQUOT, errno.EFBIG)

NOT_FILES = ('mpegurl', 'dash+xml', 'text/', 'json', 'xml', 'image/')


class Refused(Exception):
    """L'hébergeur a répondu, mais pas avec une vidéo que le relais sait lire."""


class Crowded(Refused):
    """« Trop de connexions » : l'hébergeur compte encore l'ancienne quelques secondes."""


class Failed(Exception):
    """Plus rien à donner à Kodi pour cette lecture."""


class Lost(Exception):
    """Le fichier de la réserve n'est plus lisible (clé USB retirée…)."""


class Unwanted(OSError):
    """Connexion coupée exprès : Kodi veut un autre endroit, ou s'arrête."""


def _asked(parts):
    """Chemin et options d'une adresse, codés comme un serveur les attend (accents, espaces)."""
    return quote(parts.path or '/', safe="/%:=&~+!$,;'@()*[]") + (
        '?' + quote(parts.query, safe="/%:=&?~+!$,;'@()*[]") if parts.query else '')


def encoded(url):
    parts = urlsplit(url)
    try:
        parts.netloc.encode('ascii')
        host = parts.netloc
    except UnicodeEncodeError:
        host = parts.netloc.encode('idna').decode('ascii')
    return '%s://%s%s' % (parts.scheme, host, _asked(parts))


_SILENT = {}                 # famille d'adresses (IPv4, IPv6) sans réponse -> essayée en dernier jusque-là


def _addresses(host, port):
    """Adresses de l'hébergeur, dans l'ordre du système (celui de vStream : certains liens ne marchent que
    pour l'adresse qui les a demandés). Une famille muette (IPv6 annoncé sans route) passe en dernier."""
    now = time.time()
    return sorted(socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM), key=lambda a: _SILENT.get(a[0], 0) > now)


class Blocks(object):
    """Blocs de la vidéo, dans un fichier ou, sans la place, en mémoire."""

    def __init__(self, path, slots):
        self.slots = max(12, int(slots))
        self.where, self.valid = {}, {}          # bloc -> emplacement, octets reçus depuis son début
        self.used = self.turn = 0                # turn : change quand tout ce qui était gardé est perdu
        self.lock = threading.Lock()
        self.memory, self.file = {}, None
        if path:
            try:
                self.file = open(path, 'w+b', buffering=0)
                try:
                    os.unlink(path)              # la place est rendue même si Kodi est coupé net
                except OSError:
                    pass                         # (Windows : effacé à la fermeture)
            except OSError:                      # (clé USB en lecture seule) : jamais 1 Go en mémoire
                self.slots = min(self.slots, IN_MEMORY)
        self.path = path

    def full(self, block, size):
        return self.valid.get(block, 0) >= min(BLOCK, size - block * BLOCK)

    def have(self, pos):
        """Octets lisibles à partir de pos, sans sortir de son bloc."""
        return max(0, self.valid.get(pos // BLOCK, 0) - pos % BLOCK)

    def missing(self, pos, size):
        """Premier octet pas encore reçu à partir de pos (size : tout est là)."""
        block = pos // BLOCK
        while block * BLOCK < size and self.full(block, size):
            block += 1
        return min(size, block * BLOCK + self.valid.get(block, 0))

    def place(self, block, keep, reading, needed=False):
        """Réserve un emplacement ; efface au besoin ce qui sert le moins. keep : blocs intouchables.
        reading : bloc en cours de lecture. needed : Kodi attend ce bloc. False : tout ce qui est gardé
        sert encore."""
        if block in self.where:
            return True
        if self.used < self.slots:
            slot, self.used = self.used, self.used + 1
        else:
            others = [b for b in self.where if b not in keep]
            old = [b for b in others if b < reading - min(BEHIND, self.slots // 4)]
            far = [b for b in others if b > max(block, reading)]
            victim = min(old) if old else max(far) if far else min(others) if needed and others else None
            if victim is None:
                return False
            slot = self.where.pop(victim)
            self.valid.pop(victim, None)
        self.where[block], self.valid[block] = slot, 0
        return True

    def write(self, block, offset, data):
        start = self.where[block] * BLOCK + offset
        with self.lock:
            if self.file:
                self.file.seek(start)
                view = memoryview(data)
                while view:
                    view = view[self.file.write(view):]
            else:
                self.memory.setdefault(self.where[block], bytearray(BLOCK))[offset:offset + len(data)] = data

    def read(self, turn, slot, offset, count):
        with self.lock:
            if turn != self.turn:
                raise Lost()                     # cet emplacement contient peut-être déjà autre chose
            if self.file:
                try:
                    self.file.seek(slot * BLOCK + offset)
                    data = self.file.read(count)
                except (OSError, ValueError):
                    raise Lost()
            else:
                data = bytes(self.memory.get(slot, b'')[offset:offset + count])
        if len(data) != count:
            raise Lost()
        return data

    def forget(self):
        """Le fichier est perdu (clé USB retirée, disque abîmé) : tout repart de zéro, en mémoire."""
        self.close()
        with self.lock:
            self.where, self.valid, self.used = {}, {}, 0
            self.slots = min(self.slots, IN_MEMORY)
            self.turn += 1

    def close(self):
        with self.lock:
            self.memory = {}
            if self.file:
                try:
                    self.file.close()
                except OSError:
                    pass
                self.file = None
                try:
                    os.unlink(self.path)
                except OSError:
                    pass


class _Reader(object):
    """Une lecture de Kodi. at : dernière demande ; took : derniers octets pris ; taken : octets pris depuis
    qu'une lecture plus récente a avancé ; rank : la plus haute est celle que Kodi suit."""

    def __init__(self, pos, now, rank):
        self.pos, self.waiting, self.at = pos, True, now
        self.rank, self.took, self.taken = rank, now, 0
        self.gone = False                        # vidéo quittée : cette lecture s'arrête


NO_CHECK = '|verifypeer=false'                   # option de Kodi : certificat de l'hébergeur pas vérifié
_CONTEXTS = {}


def _tls(check=True):
    if check not in _CONTEXTS:
        context = ssl.create_default_context()
        if not check:
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        _CONTEXTS[check] = context
    return _CONTEXTS[check]


class Source(object):
    """Une vidéo d'Internet : ce qui en est déjà là, qui la lit, et son unique connexion."""

    def __init__(self, url, blocks, clock=time.time):
        self.check = not url.endswith(NO_CHECK)
        self.url, self.final = url.partition('|')[0], ''     # final : adresse après redirection
        self.blocks, self.clock = blocks, clock
        self.cond = threading.Condition()
        self.size, self.type = None, ''
        self.headers = {}
        self.readers, self.count = {}, 0
        self.body = self.sock = None
        self.at = 0                              # prochain octet de la connexion ouverte
        self.error, self.fails, self.nudged = '', 0, False
        self.dead_at = 0.0                       # quand « error » a été constatée
        self.stopped, self.worker = False, None
        self.used = clock()
        self.opened, self.received = 0, 0        # pour le journal

    # --- côté Kodi ------------------------------------------------------------------------------

    def enter(self, pos, headers):
        """Nouvelle lecture à partir de pos ; renvoie son numéro."""
        with self.cond:
            number = self.count = self.count + 1
            self.readers[number] = _Reader(pos, self.clock(), number)
            if headers:
                self.headers = headers
            self.used = self.clock()
            if self.size is not None or self.used - self.dead_at > VERDICT:
                self.error, self.fails = '', 0
            if not self.stopped and self.worker is None:
                self.worker = threading.Thread(target=self._run, name='raketa-relais')
                self.worker.daemon = True
                self.worker.start()
            near = self.size is not None and self.blocks.have(pos) or 0 <= pos - self.at <= SKIP
            if not near:
                self.nudged = True               # une réponse attendue pour rien : coupée tout de suite
                self._shut()
            self.cond.notify_all()
            return number

    def release(self):
        """Vidéo quittée : toutes ses lectures s'arrêtent, la réserve reste."""
        with self.cond:
            for reader in self.readers.values():
                reader.gone = True
            self.cond.notify_all()

    def leave(self, number):
        with self.cond:
            self.readers.pop(number, None)
            self.used = self.clock()
            self.cond.notify_all()

    def read(self, number, pos, patience=PATIENCE):
        """Octets suivants à partir de pos ; b'' à la fin de la vidéo."""
        end = self.clock() + patience
        while True:
            with self.cond:
                reader = self.readers[number]
                reader.pos = pos
                while True:
                    reader.at = self.used = self.clock()
                    if self.stopped or reader.gone:
                        raise Failed('arrêté')
                    if self.size is not None:
                        if pos >= self.size:
                            return b''
                        count = min(self.blocks.have(pos), CHUNK)
                        if count:
                            reader.waiting = False
                            turn, slot = self.blocks.turn, self.blocks.where[pos // BLOCK]
                            self._follow(reader, count)
                            self.cond.notify_all()   # la lecture avance : de la place se libère derrière
                            break
                    if self.error or reader.at >= end:
                        raise Failed(self.error or 'rien reçu en %d s' % patience)
                    reader.waiting = True
                    self.cond.notify_all()
                    self.cond.wait(1.0)
            try:
                # (hors du verrou : le bloc lu est protégé tant que ce lecteur est là)
                return self.blocks.read(turn, slot, pos % BLOCK, count)
            except Lost:
                with self.cond:
                    if self.blocks.turn == turn:
                        self.blocks.forget()     # redemandé à l'hébergeur, sans que Kodi le voie

    def _follow(self, reader, count):
        """Quelle lecture Kodi suit-il ? La dernière ouverte : il garde l'ancienne quelque temps. Sauf si une
        plus ancienne avance seule : il y est revenu. (Avant, une pause juste après une avance remplissait
        la réserve à l'ancien endroit.)"""
        reader.took, reader.taken = self.clock(), reader.taken + count
        for other in self.readers.values():
            if other.rank < reader.rank:
                other.taken = 0
        if reader.taken > LEAD and reader.rank < self.count:
            self.count += 1
            reader.rank = self.count

    # --- côté hébergeur -------------------------------------------------------------------------

    def _shut(self):
        sock = self.sock
        if sock is not None:
            try:
                # (pas sock.shutdown : en https, Python oublie alors le chiffrement et ce qui restait à lire
                # arrivait tel quel, chiffré, dans la vidéo)
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
            except (OSError, ValueError):
                pass

    def _cut(self):
        self._shut()
        body, sock, self.body, self.sock = self.body, self.sock, None, None
        for thing in (body, sock):
            if thing is not None:
                try:
                    thing.close()
                except (OSError, ValueError):
                    pass

    def _hold(self, sock):
        """Cette connexion devient celle de la vidéo (_shut peut la couper), si elle est encore voulue."""
        with self.cond:
            if self.stopped or self.nudged:
                sock.close()
                raise Unwanted('coupée exprès')
            self.sock = sock
        return sock

    def _plug(self, parts):
        """Connexion à l'hébergeur. Rien n'y attend sans pouvoir être coupé : Kodi qui s'arrête, ou qui
        avance encore, n'attend pas la fin d'un délai."""
        secure = parts.scheme == 'https'
        trouble, silent = OSError('aucune adresse'), set()
        found = _addresses(parts.hostname, parts.port or (443 if secure else 80))
        for index, (family, kind, proto, _, address) in enumerate(found):
            try:
                sock = self._hold(socket.socket(family, kind, proto))
                sock.settimeout(CONNECT if index + 1 < len(found) else ANSWER)
                sock.connect(address)
                break
            except Unwanted:
                raise
            except OSError as error:             # (IPv6 absent de la box, adresse muette ou qui refuse…)
                trouble = error
                if isinstance(error, socket.timeout):
                    silent.add(family)
                self._cut()
        else:
            raise trouble
        for other in silent - {family}:
            _SILENT[other] = time.time() + KEEP
        sock.settimeout(ANSWER)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        if secure:
            sock = self._hold(_tls(self.check).wrap_socket(sock, server_hostname=parts.hostname,
                                                           do_handshake_on_connect=False))
            sock.do_handshake()
        return sock

    def _open(self, pos):
        """La connexion, à partir de pos. L'ancienne est fermée avant : l'hébergeur n'en voit qu'une."""
        self._cut()
        self.at = pos
        for url in ([self.final] if self.final else []) + [self.url]:
            try:
                return self._ask(url, pos)
            except Refused as error:
                if url == self.url or isinstance(error, Crowded):
                    raise
                self.final = ''                  # redirection périmée : redemandée à l'adresse de départ

    def _ask(self, url, pos):
        for _ in range(8):
            parts = urlsplit(url)
            if parts.scheme == 'https':
                conn = http.client.HTTPSConnection(parts.hostname, parts.port, context=_tls(self.check))
            elif parts.scheme == 'http' and parts.hostname:
                conn = http.client.HTTPConnection(parts.hostname, parts.port)
            else:
                raise Refused('adresse illisible')
            conn.sock = sock = self._plug(parts)
            sock.settimeout(FIRST)
            conn.request('GET', _asked(parts), headers=dict(self.headers, **{
                'Range': 'bytes=%d-' % pos, 'Accept-Encoding': 'identity', 'Connection': 'close'}))
            self.body = body = conn.getresponse()
            sock.settimeout(ANSWER)
            self.opened += 1
            if body.status in (301, 302, 303, 307, 308) and body.getheader('Location'):
                url = urljoin(url, body.getheader('Location'))
                self._cut()
                continue
            break
        else:
            raise Refused('trop de redirections')
        try:
            self._check(body, pos)
        except Refused:
            self._cut()
            raise
        self.final = url if url != self.url else ''

    def _check(self, body, pos):
        if body.status not in (200, 206):
            raise (Crowded if body.status in BUSY else Refused)('réponse %d' % body.status)
        kind = (body.getheader('Content-Type') or '').lower()
        if any(word in kind for word in NOT_FILES):
            raise Refused('pas un fichier vidéo (%s)' % kind[:40])
        if (body.getheader('Content-Encoding') or 'identity').lower() != 'identity':
            raise Refused('réponse compressée')
        if body.status == 206:
            match = re.match(r'bytes (\d+)-\d+/(\d+)', body.getheader('Content-Range') or '')
            if not match or int(match.group(1)) != pos:
                raise Refused('autre morceau que celui demandé')
            size = int(match.group(2))
        else:
            if pos or 'bytes' not in (body.getheader('Accept-Ranges') or '').lower():
                raise Refused('ce serveur ne sait pas partir du milieu')
            size = int(body.getheader('Content-Length') or 0)
        if size <= 0 or (self.size is not None and size != self.size):
            raise Refused('taille inconnue ou changée')
        with self.cond:
            self.size, self.type = size, kind or self.type
            self.cond.notify_all()

    def _ranked(self):
        return sorted(self.readers.values(), key=lambda r: r.rank, reverse=True)

    def _served_first(self, now):
        """Lecteurs qui attendent, le plus récent d'abord. Un ancien (Kodi en garde un ouvert) n'a son
        tour que si les plus récents ne lisent plus : sinon la connexion passerait de l'un à l'autre."""
        out, newest = [], 0.0
        for reader in self._ranked():
            if reader.waiting and now - newest > YIELD:
                out.append(reader)
            newest = max(newest, reader.at)
        return out

    def _target(self, now):
        """(octet à télécharger, réserve déjà faite devant la lecture) ou None : rien à faire."""
        if self.error or not self.readers:
            return None
        size, ranked = self.size, self._ranked()
        main = ranked[0]
        if size is None:
            block = main.pos // BLOCK
            self.blocks.place(block, (), block, True)
            return block * BLOCK + self.blocks.valid[block], 0
        last = (size - 1) // BLOCK
        keep = set(range(ENDS)) | set(range(last - ENDS + 1, last + 1))
        for reader in ranked:
            block = reader.pos // BLOCK
            keep.update((block, block + 1))
        for reader in self._served_first(now):
            pos = self.blocks.missing(reader.pos, size)
            if pos < size and self.blocks.place(pos // BLOCK, keep, reader.pos // BLOCK, True):
                return pos, 0
        if now - main.at > YIELD:
            # Une ancienne lecture avance pendant que la dernière ne prend rien : Kodi y est peut-être
            # revenu (« -30 s » après « +30 s »). Un peu d'avance, sans perdre la connexion à chaque bloc.
            for reader in ranked[1:]:
                pos = self.blocks.missing(reader.pos, size)
                if now - reader.took < YIELD and pos < size and pos - reader.pos < NEAR \
                        and self.blocks.place(pos // BLOCK, keep, reader.pos // BLOCK):
                    return pos, 0
        pos = self.blocks.missing(main.pos, size)
        ahead = pos - main.pos
        if ahead >= FAST // 2 or pos >= size:
            # L'index d'un MKV est à la fin : pris d'avance, le premier saut n'attend plus rien.
            end = self.blocks.missing(max(0, last - ENDS + 1) * BLOCK, size)
            if end < size and self.blocks.place(end // BLOCK, keep, main.pos // BLOCK):
                return end, 0
        if pos < size and self.blocks.place(pos // BLOCK, keep, main.pos // BLOCK):
            return pos, ahead
        return None

    def _elsewhere(self, block, now):
        """Quelqu'un attend un autre endroit que ce bloc."""
        return any(reader.pos // BLOCK != block for reader in self._served_first(now))

    def _piece(self, count):
        """Octets suivants de la connexion. Après une coupure exprès, plus rien n'en est gardé."""
        data = self.body.read1(min(count, CHUNK))
        if self.nudged or self.stopped:
            raise Unwanted('coupée exprès')
        if not data:
            raise OSError('coupé')
        return data

    def _advance(self, pos):
        """Télécharge à partir de pos jusqu'à la fin de son bloc, ou jusqu'à ce qu'on attende ailleurs."""
        gap = pos - self.at
        if self.body is None or not 0 <= gap <= SKIP:
            self._open(pos)
            gap = 0
        while gap:
            data = self._piece(gap)
            self.at += len(data)
            gap -= len(data)
        block, offset = pos // BLOCK, pos % BLOCK
        end = min(BLOCK, self.size - block * BLOCK)
        while offset < end:
            data = self._piece(end - offset)
            if not self._keep(block, offset, data):
                self._cut()
                return
            offset += len(data)
            self.at += len(data)
            self.received += len(data)
            with self.cond:
                if block not in self.blocks.where:
                    return                       # réserve perdue à l'instant (clé USB retirée)
                self.blocks.valid[block] = offset
                self.fails = 0
                self.cond.notify_all()
                if self.stopped or not self.readers or self._elsewhere(block, self.clock()):
                    return

    def _keep(self, block, offset, data):
        """Range ces octets dans la réserve. Faux : plus de place (elle s'arrête à ce qu'elle a déjà), ou
        fichier perdu (elle continue en mémoire)."""
        turn = self.blocks.turn
        try:
            self.blocks.write(block, offset, data)
            return True
        except (OSError, KeyError, ValueError) as error:
            with self.cond:
                kept = len(self.blocks.where) - 1
                if self.blocks.turn != turn:
                    pass                         # Kodi, en lisant, l'a vu en premier : déjà repartie de zéro
                elif getattr(error, 'errno', None) in FULL and kept >= 12:
                    self.blocks.where.pop(block, None)
                    self.blocks.valid.pop(block, None)
                    self.blocks.slots = self.blocks.used = kept
                elif not isinstance(error, KeyError):       # (KeyError : déjà repartie de zéro)
                    self.blocks.forget()
            return False

    def _rest(self, seconds, over):
        """Attend `seconds` (verrou tenu), sauf arrêt ou over() ; les réveils des lecteurs ne comptent pas."""
        until = self.clock() + seconds
        while not self.stopped and not over() and self.clock() < until:
            self.cond.wait(max(0.01, until - self.clock()))

    def _run(self):
        """Fil unique de cette vidéo : tout ce qui touche la connexion se passe ici."""
        while True:
            began = self.clock()
            with self.cond:
                if self.stopped or (not self.readers and began - self.used > IDLE):
                    break
                if self.nudged:                  # coupée exprès : ce qui en reste n'est plus lu
                    self._cut()
                    self.nudged = False
                wanted = self._target(began)
                if wanted is None:
                    self.cond.wait(1.0)
                    continue
            pos, ahead = wanted
            try:
                self._advance(pos)
            except Exception as error:           # réseau, TLS, réponse illisible : jamais la fin du fil
                self._cut()
                with self.cond:
                    if self.nudged:
                        continue                 # coupée exprès : Kodi veut un autre endroit
                    self.fails += 1
                    if self.fails >= self._tries(error):
                        self.error, self.dead_at = str(error) or error.__class__.__name__, self.clock()
                    self.cond.notify_all()
                    if not self.error:           # (une nouvelle lecture remet fails à 0 : tout de suite)
                        self._rest(min(4.0, 0.25 * 2 ** self.fails), lambda: not self.fails)
                continue
            if ahead > FAST:
                with self.cond:
                    self._rest(BLOCK / float(CALM_RATE) - (self.clock() - began),
                               lambda: self._served_first(self.clock()))
        self._cut()
        with self.cond:
            self.worker = None
            if self.readers and not self.stopped:        # arrivé pendant qu'on fermait
                self.worker = threading.Thread(target=self._run, name='raketa-relais')
                self.worker.daemon = True
                self.worker.start()

    def _tries(self, error):
        """Essais avant d'abandonner : un lien qui n'a jamais répondu ne fait pas attendre 12 s."""
        if isinstance(error, Crowded):
            return 4
        if self.size is None and isinstance(error, (Refused, ssl.SSLCertVerificationError)):
            return 1
        if self.size is None and isinstance(error, (ConnectionRefusedError, socket.gaierror, ssl.SSLError)):
            return DEAD_TRIES
        return TRIES

    def stop(self):
        with self.cond:
            self.stopped = True
            self._shut()
            self.cond.notify_all()

    def close(self):
        self.stop()
        worker = self.worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(2.0)
        self.blocks.close()


class _Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 16
    relay = None

    def handle_error(self, request, client_address):
        pass                                     # Kodi a fermé sa connexion : normal

    def service_actions(self):
        self.relay.tidy()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def setup(self):
        # Une lecture que Kodi abandonne sans la fermer ne remplit pas des Mo de mémoire du système.
        self.request.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * CHUNK)
        BaseHTTPRequestHandler.setup(self)

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self._answer(False)

    def do_GET(self):
        self._answer(True)

    def _forwarded(self):
        """En-têtes de Kodi transmis tels quels (navigateur annoncé, page d'origine, cookies…)."""
        skip = ('host', 'connection', 'range', 'accept-encoding', 'icy-metadata', 'content-length', 'keep-alive')
        return dict((name, value) for name, value in self.headers.items() if name.lower() not in skip)

    def _drop(self):
        """Coupée net : Kodi redemande la suite (au service suivant). Fermée sans réponse, ou avec une
        erreur 404, il abandonnerait la vidéo."""
        try:
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
            socket.close(self.connection.detach())
        except OSError:
            pass

    def _list(self, with_body):
        """Liste de lecture réduite à une langue (voir lend)."""
        ident, _, text = self.server.relay.lists().partition('\n')
        if not ident or not self.path.startswith('/voices/%s.' % ident):
            self.send_error(404)
            return
        body = text.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/vnd.apple.mpegurl')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        if with_body:
            self.wfile.write(body)

    def _answer(self, with_body):
        self.close_connection = True
        if self.path.startswith('/voices/'):
            return self._list(with_body)
        source = self.server.relay.source(self.path)
        if source is None:
            if self.server.relay.closed:
                self._drop()
            else:
                self.send_error(404)
            return
        match = re.match(r'bytes=(\d+)-(\d*)$', (self.headers.get('Range') or '').strip())
        pos = int(match.group(1)) if match else 0
        number = source.enter(pos, self._forwarded())
        self.server.relay.join(self.connection)
        try:
            try:
                data = source.read(number, pos)
                if pos == 0 and data[:7] == b'#EXTM3U':
                    raise Failed('liste de lecture')
            except Failed as error:
                if source.readers[number].gone:
                    return                       # vidéo quittée : la connexion est déjà coupée
                self.server.relay.log('Relais : rendu à Kodi (%s)' % error)
                self.send_response(302)          # comme avant : Kodi s'adresse à l'hébergeur
                self.send_header('Location', encoded(source.url))
                self.send_header('Content-Length', '0')
                self.send_header('Connection', 'close')
                self.end_headers()
                return
            last = source.size - 1
            if match and match.group(2):
                last = min(last, int(match.group(2)))
            if pos > last:
                self.send_response(416)
                self.send_header('Content-Range', 'bytes */%d' % source.size)
                self.send_header('Content-Length', '0')
                self.send_header('Connection', 'close')
                self.end_headers()
                return
            self.send_response(206 if match else 200)
            if match:
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (pos, last, source.size))
            self.send_header('Content-Type', source.type or 'application/octet-stream')
            self.send_header('Content-Length', str(last - pos + 1))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Connection', 'close')
            self.end_headers()
            while with_body and data and pos <= last:
                data = data[:last - pos + 1]
                self.wfile.write(data)
                pos += len(data)
                if pos <= last:
                    data = source.read(number, pos)
        except (Failed, OSError, ValueError):
            pass                                 # Kodi est parti, ou redemandera la suite lui-même
        finally:
            self.server.relay.part(self.connection)
            source.leave(number)


class Relay(object):
    """Le petit serveur de la box. lookup(identifiant) -> adresse de la vidéo ; room() -> (fichier de
    la réserve ou None, nombre de blocs)."""

    def __init__(self, lookup, room, log=lambda text: None, clock=time.time, lists=lambda: ''):
        self.lookup, self.room, self.log, self.clock = lookup, room, log, clock
        self.lists = lists                       # -> « identifiant, texte » de la liste prêtée à Kodi
        self.refused = ('', 0.0)                 # (vidéo quittée à l'instant, jusqu'à quand)
        self.lock = threading.Lock()
        self.current = ('', None)                # une seule vidéo gardée à la fois
        self.sockets = set()
        self.server = self.thread = None
        self.closed = False                      # le service s'arrête : plus aucune vidéo n'est prise

    def start(self, port=0):
        """Ouvre la porte, la même qu'avant si possible (port) : une vidéo est peut-être en train de la lire."""
        try:
            self.server = _Server(('127.0.0.1', port), _Handler)
        except OSError:
            self.server = _Server(('127.0.0.1', 0), _Handler)
        self.server.relay, self.closed = self, False
        self.thread = threading.Thread(target=self.server.serve_forever, args=(POLL,), name='raketa-relais-porte')
        self.thread.daemon = True
        self.thread.start()
        return self.server.server_address[1]

    def source(self, path):
        parts = path.split('?')[0].strip('/').split('/')
        ident = parts[1] if len(parts) > 2 and parts[0] == 'raketa' else ''
        old = None
        with self.lock:
            if self.closed or ident == self.refused[0] and self.clock() < self.refused[1]:
                return None                      # Kodi rouvre aussitôt sa connexion coupée
            if ident and ident == self.current[0]:
                return self.current[1]
            url = self.lookup(ident) if ident else ''
            if not url:
                return None
            old = self.current[1]
            if old is not None:
                old.stop()                       # sa réserve est rendue avant de compter la place libre
                old.blocks.close()
            source = Source(url, Blocks(*self.room()), self.clock)
            self.current = (ident, source)
        if old is not None:
            self._told(old)
        return source

    def _told(self, source):
        self.log('Relais : %d Mo reçus en %d connexion(s)' % (source.received // MB, source.opened))

    def tidy(self, kept=KEEP):
        """Vidéo arrêtée depuis longtemps (ou place demandée : kept = 0) : sa réserve est effacée."""
        with self.lock:
            source = self.current[1]
            if source is None or source.readers or self.clock() - source.used < kept:
                return
            self.current = ('', None)
        source.close()
        self._told(source)

    def release(self, left='*'):
        """Vidéo quittée (letgo.py ; left : son identifiant, « * » pour celle en cours) alors que l'hébergeur ne
        répond plus : ses lectures sont coupées net, Kodi ne les attend plus. La réserve reste : relancer la
        même vidéo est immédiat."""
        with self.lock:
            ident, source = self.current
            if source is None or left not in ('*', ident):
                return
            self.refused = (ident, self.clock() + REFUSE)
            sockets = list(self.sockets)
        source.release()
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def join(self, sock):
        with self.lock:
            self.sockets.add(sock)

    def part(self, sock):
        with self.lock:
            self.sockets.discard(sock)

    def stop(self):
        if self.server is not None:
            # La porte d'abord : Kodi rouvre aussitôt une connexion coupée. Refusé, il réessaie, et trouve
            # le service suivant à la même porte (mise à jour pendant un film).
            self.server.shutdown()
            self.server.server_close()
        with self.lock:
            self.closed = True
            sockets, (_, source) = list(self.sockets), self.current
            self.current = ('', None)
        if source is not None:
            source.stop()
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if source is not None:
            source.close()


# --- Dans Kodi ----------------------------------------------------------------------------------

PORT = 'raketa.relay.port'                       # porte du relais, donnée par le service
LAST_PORT = 'raketa.relay.last'                  # la même, gardée quand le service redémarre (mise à jour)
LIST = 'raketa.relay.list'                       # « identifiant, texte » de la dernière liste prêtée
ADDRESS = 'raketa.relay.%s'                      # adresse d'une vidéo confiée au relais
FILES = ('mp4', 'mkv', 'avi', 'm4v', 'webm', 'mov', 'ts', 'flv', 'wmv', 'mpg')
# Adresses que vStream complète lui-même (hosters/lien_direct.py) : laissées telles quelles.
VSTREAM_OWN = ('hds.', 'bidzen', 'zerocdn.to', 'pixsil', 'aplayer1.me', 'sport7', 'toonanime')
PROBE = 4.0                  # s : une deuxième connexion sans réponse au bout de ce temps


def fits(url):
    """Un fichier vidéo d'Internet (pas un flux en morceaux, ni un serveur de la box)."""
    base = (url or '').partition('|')[0]
    parts = urlsplit(base)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username:
        return False
    if parts.hostname == 'localhost' or parts.hostname.startswith('127.'):
        return False
    if '&ct=6&' in base:
        return False                             # ok.ru en DASH : vStream le reconnaît à ces mots de l'adresse
    return not re.search(r'\.(m3u8?|mpd|f4m|ism)\b', base.lower())


def ready():
    from . import kodi
    return kodi.setting_bool('relay', True) and kodi.HOME.getProperty(PORT)


def wrap(url):
    """Adresse à donner à Kodi pour cette vidéo (options « |User-Agent=… » comprises), '' si le relais
    n'est pas là ou ne sait pas la lire."""
    from . import kodi
    port = ready()
    if not port or not fits(url):
        return ''
    base, bar, options = url.partition('|')
    ident = hashlib.sha1(base.encode('utf-8')).hexdigest()[:20]
    unsafe = NO_CHECK if NO_CHECK[1:] in options.lower() else ''
    kodi.HOME.setProperty(ADDRESS % ident, base + unsafe)
    # (le nom du fichier aide la recherche de sous-titres)
    name = unquote(urlsplit(base).path.rstrip('/').rsplit('/', 1)[-1])[-90:]
    if name.rsplit('.', 1)[-1].lower() not in FILES or any(word in name.lower() for word in VSTREAM_OWN):
        name = 'video.mp4'
    return 'http://127.0.0.1:%s/raketa/%s/%s%s%s' % (port, ident, quote(name, safe=''), bar, options)


def lend(url, text):
    """Adresse où Kodi lira cette liste de lecture (text) à la place de celle de l'hébergeur (url) ; '' si le
    relais n'est pas là. Seule la liste passe par la box : la vidéo vient toujours de l'hébergeur."""
    from . import kodi
    port = ready()
    if not port:
        return ''
    base, bar, options = url.partition('|')
    ident = hashlib.sha1(text.encode('utf-8')).hexdigest()[:20]
    kodi.HOME.setProperty(ADDRESS % ident, base)
    kodi.HOME.setProperty(LIST, ident + '\n' + text)
    return 'http://127.0.0.1:%s/voices/%s.m3u8%s%s' % (port, ident, bar, options)


def original(url):
    """Adresse de l'hébergeur derrière une adresse du relais ; toute autre adresse est rendue telle quelle."""
    match = re.match(r'http://127\.0\.0\.1:\d+/(?:raketa|voices)/(\w+)[/.]', url or '')
    if not match:
        return url
    from . import kodi
    return kodi.HOME.getProperty(ADDRESS % match.group(1)).partition('|')[0] or url


def through(cand, url, mime=''):
    """Adresse du relais pour cette vidéo, ou '' : lue directement (l'hébergeur accepte plusieurs connexions,
    ou c'est un flux en morceaux)."""
    from . import hoststats, links, vstream
    if mime in (links.HLS, links.VOICES, links.DASH):
        return ''                                # la note de l'hébergeur reste : il donne aussi des fichiers
    link = vstream.params_of(cand.get('path', '')).get('sHosterIdentifier') == 'lien_direct' \
        and not any(word in url for word in VSTREAM_OWN)
    return wrap(url) if link or hoststats.one_connection(cand) else ''


def only_one(url, timeout=PROBE):
    """La vidéo joue : l'hébergeur accepte-t-il une deuxième connexion ? True : non (silence ou refus),
    False : oui, None : on ne sait pas."""
    base, _, options = url.partition('|')
    headers = dict(parse_qsl(options, keep_blank_values=True))
    for _ in range(5):
        parts = urlsplit(base)
        kind = http.client.HTTPSConnection if parts.scheme == 'https' else http.client.HTTPConnection
        more = {'context': _tls(NO_CHECK[1:] not in options.lower())} if parts.scheme == 'https' else {}
        conn = kind(parts.hostname, parts.port, timeout=timeout, **more)
        try:
            conn.request('GET', _asked(parts), headers=dict(headers, **{
                'Range': 'bytes=0-1', 'Connection': 'close'}))
            answer = conn.getresponse()
            if answer.status in (301, 302, 303, 307, 308) and answer.getheader('Location'):
                base = urljoin(base, answer.getheader('Location'))
                continue
            if answer.status in BUSY:            # (avant le type : ce refus vient avec une page d'erreur en HTML)
                return None if answer.getheader('cf-mitigated') else True      # (contrôle anti-robot : on ne sait pas)
            if any(word in (answer.getheader('Content-Type') or '').lower() for word in NOT_FILES):
                return None
            return False if answer.status in (200, 206) else None
        except ssl.SSLError:
            return None
        except (socket.timeout, ConnectionError):
            return True
        except (OSError, http.client.HTTPException, ValueError):
            return None
        finally:
            conn.close()
    return None


class Probe(object):
    """Pendant l'écran de chargement : ce nouvel hébergeur accepte-t-il une deuxième connexion ? Une
    seule vérification par hébergeur (retenue deux semaines)."""

    def __init__(self, cand, settled=False):
        """settled : la vidéo passe déjà par le relais, ou vient d'être vérifiée."""
        from . import hoststats
        self.cand, self.url, self.answer, self.thread, self.began = cand, '', None, None, 0.0
        self.noted = False
        self.wanted = bool(not settled and not cand.get('offline') and ready() and hoststats.host_key(cand)
                           and hoststats.links_unknown(cand))

    def _begin(self):
        """La vidéo est ouverte (Kodi tient sa connexion) : une deuxième est demandée à côté."""
        import xbmc
        from . import hoststats
        self.wanted = False
        try:
            url = xbmc.Player().getPlayingFile()
        except RuntimeError:
            return                               # déjà arrêtée
        if not fits(url) or original(url) != url:
            hoststats.note_links(self.cand, 2)   # flux en morceaux : avancer y ouvre une demande de plus, courte
            return
        self.url = url

        def ask():
            try:
                self.answer = only_one(url)
            except Exception:
                self.answer = None
        self.thread = threading.Thread(target=ask, name='raketa-deux-connexions')
        self.thread.daemon, self.began = True, time.time()
        self.thread.start()

    def refused(self, cancelled=None):
        """True : cet hébergeur n'accepte qu'une connexion. Avec cancelled, attend la réponse (la vidéo,
        cachée par l'écran de chargement, est mise en pause si elle tarde)."""
        import xbmc
        from . import hoststats, kodi
        if self.wanted:
            self._begin()
        if not self.thread:
            return False
        paused, asked = False, time.time()
        while cancelled and self.thread.is_alive() and not cancelled() and time.time() - self.began < PROBE + 1:
            self.thread.join(0.2)
            if not paused and time.time() - asked > 0.8 and self.thread.is_alive() \
                    and xbmc.getCondVisibility('Player.Playing'):
                kodi.toggle_pause()
                paused = True
        answer = self.answer
        if self.thread.is_alive():
            # Toujours rien après tout ce temps, connexion comprise : une avance y resterait bloquée aussi.
            answer = True if time.time() - self.began >= PROBE + 1 else None
        if answer is not None and not self.noted:
            self.noted = True
            hoststats.note_links(self.cand, 1 if answer else 2)
        if paused and not answer:
            # Elle repart (Retour entre-temps : l'appelant l'arrête). La pause demandée n'est pas toujours déjà
            # faite : la vidéo y restait pour de bon.
            monitor, end = kodi.monitor(), time.time() + 2
            while not xbmc.getCondVisibility('Player.Paused') and time.time() < end and not cancelled() \
                    and xbmc.getCondVisibility('Player.HasMedia') and not monitor.waitForAbort(0.05):
                pass
            if xbmc.getCondVisibility('Player.Paused'):
                kodi.toggle_pause()
        return bool(answer)


SPARE = 900 * MB             # place toujours laissée libre (un téléchargement en demande 800)


def _opens(path):
    """La box peut-elle écrire ce fichier ? (clé USB en lecture seule, ou qu'Android refuse à Kodi)"""
    try:
        open(path, 'wb').close()
        os.unlink(path)
        return True
    except OSError:
        return False


def _room():
    """(fichier de la réserve, nombre de blocs) : 1 Go au plus sur une petite box, 3 Go sinon ; sur la
    box, ou sur la clé USB des téléchargements si la box est pleine ; en mémoire en dernier recours."""
    from . import downloads, kodi, perf
    small = perf.light_mode()
    best = (None, 0)
    for find in (lambda: os.path.dirname(kodi.profile_path('relais', 'x')), downloads.folder):
        try:
            folder = find()
            os.makedirs(folder, exist_ok=True)
            free = (downloads.free_space(folder) or 0) - SPARE
        except Exception:
            continue
        blocks = min((1024 if small else 3072) * MB, free) // BLOCK
        path = os.path.join(folder, '.raketa-reserve')
        if blocks > best[1] and _opens(path):
            best = (path, blocks)
        if best[1] >= 512:
            break
    return best if best[1] >= 64 else (None, 32 if small else 96)


def start():
    """Service : ouvre le relais. None si la box ne le permet pas (Kodi lit alors comme avant)."""
    from . import kodi
    relay = Relay(lambda ident: kodi.HOME.getProperty(ADDRESS % ident), _room, kodi.log,
                  lists=lambda: kodi.HOME.getProperty(LIST))
    kodi.webos()                 # réponse retenue avant la première vidéo : _room() n'attend alors jamais Kodi
    last = kodi.HOME.getProperty(LAST_PORT)
    port = str(relay.start(int(last) if last.isdigit() else 0))
    kodi.HOME.setProperty(LAST_PORT, port)
    kodi.HOME.setProperty(PORT, port)
    _HERE['relay'] = relay
    return relay


_HERE = {}                   # relais ouvert par ce service


def make_room():
    """Un téléchargement va commencer (même service) : la réserve de la dernière vidéo lui rend sa place."""
    if _HERE.get('relay'):
        _HERE['relay'].tidy(0)


def stop(relay):
    from . import kodi
    kodi.HOME.clearProperty(PORT)
    _HERE.clear()
    if relay is not None:
        relay.stop()
