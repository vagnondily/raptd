# -*- coding: utf-8 -*-
"""Relais vidéo : une seule connexion vers l'hébergeur, la suite gardée d'avance (relay.py)."""
import hashlib
import http.client
import os
import random
import socket
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))
from raketa import relay  # noqa: E402

MB = relay.MB
VIDEO = random.Random(7).randbytes(24 * MB + 12345)


class Host(object):
    """Hébergeur de test : une ou plusieurs connexions, débit, coupures, réponses bizarres."""

    def __init__(self, **conf):
        self.conf = dict({'rate': 0, 'single': False, 'latency': 0}, **conf)
        self.one, self.lock = threading.Lock(), threading.Lock()
        self.asked, self.headers, self.live, self.most = [], [], 0, 0
        host = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def do_GET(self):
                self.close_connection = True
                with host.lock:
                    host.live += 1
                    host.most = max(host.most, host.live)
                    host.asked.append(self.headers.get('Range') or '')
                    host.headers.append(dict(self.headers.items()))
                    turn = len(host.asked)
                if host.conf['single']:
                    host.one.acquire()
                try:
                    host.answer(self, turn)
                except OSError:
                    pass
                finally:
                    if host.conf['single']:
                        host.one.release()
                    with host.lock:
                        host.live -= 1
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        self.url = 'http://127.0.0.1:%d/film.mp4' % self.server.server_address[1]

    def answer(self, out, turn):
        conf = self.conf
        time.sleep(conf['latency'])
        if out.path.startswith('/vieux') and conf.get('expired'):
            out.send_response(403)
            out.send_header('Content-Length', '0')
            out.end_headers()
            return
        if conf.get('redirect') and out.path == '/film.mp4':
            out.send_response(302)
            out.send_header('Location', '/vieux/film.mp4' if not conf.get('expired') else '/neuf/film.mp4')
            out.send_header('Content-Length', '0')
            out.end_headers()
            return
        status = conf.get('status')
        if status:
            out.send_response(status)
            out.send_header('Content-Length', '0')
            out.end_headers()
            return
        data = conf.get('data', VIDEO)
        wanted = out.headers.get('Range')
        start = int(wanted.split('=')[1].split('-')[0]) if wanted and not conf.get('norange') else 0
        if start >= len(data):
            out.send_response(416)
            out.send_header('Content-Length', '0')
            out.end_headers()
            return
        out.send_response(206 if wanted and not conf.get('norange') else 200)
        if wanted and not conf.get('norange'):
            out.send_header('Content-Range', 'bytes %d-%d/%d' % (start, len(data) - 1, len(data)))
        out.send_header('Content-Type', conf.get('type', 'video/mp4'))
        out.send_header('Content-Length', str(len(data) - start))
        out.end_headers()
        frozen = conf.get('freeze') if turn == 1 else None       # (octets envoyés, puis secondes de silence)
        stop = start + conf['cut'] if conf.get('cut') and turn <= conf.get('cuts', 1) else len(data)
        while start < min(stop, len(data)):
            piece = data[start:min(start + 65536, stop)]
            out.wfile.write(piece)
            start += len(piece)
            if frozen and start >= frozen[0]:
                time.sleep(frozen[1])
                return
            if conf['rate']:
                time.sleep(len(piece) / float(conf['rate']))

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(relay, 'POLL', 0.05)


@pytest.fixture
def world(tmp_path):
    made = []

    def build(slots=64, memory=False, **conf):
        host = Host(**conf)
        log = []
        gate = relay.Relay(lambda ident: host.url if ident == 'abc' else '',
                           lambda: (None if memory else str(tmp_path / 'reserve'), slots), log.append)
        gate.port = gate.start()
        gate.told = log
        made.append((gate, host))
        return gate, host
    yield build
    for gate, host in made:
        gate.stop()
        host.close()


def ask(gate, start=None, method='GET', path='/raketa/abc/film.mp4', **headers):
    conn = http.client.HTTPConnection('127.0.0.1', gate.port, timeout=30)
    if start is not None:
        headers['Range'] = 'bytes=%s' % start if '-' in str(start) else 'bytes=%d-' % start
    conn.request(method, path, headers=headers)
    return conn, conn.getresponse()


def wait(what, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.02)
    return False


def test_whole_video_comes_out_identical(world):
    gate, host = world()
    conn, got = ask(gate)
    assert got.status == 200 and got.getheader('Accept-Ranges') == 'bytes'
    assert int(got.getheader('Content-Length')) == len(VIDEO)
    assert hashlib.md5(got.read()).digest() == hashlib.md5(VIDEO).digest()
    assert host.most == 1


def test_seek_is_quick_when_the_host_allows_one_connection(world):
    """Le cas de la vidéo de l'utilisateur : la première connexion reste ouverte, la deuxième attendait
    20 s sans réponse."""
    gate, host = world(single=True, rate=2 * MB)
    first, playing = ask(gate, 0)
    assert playing.read(200000) == VIDEO[:200000]
    began = time.time()
    second, jumped = ask(gate, 20 * MB + 77)              # la première n'est pas fermée, comme dans Kodi
    assert jumped.status == 206
    assert jumped.getheader('Content-Range') == 'bytes %d-%d/%d' % (20 * MB + 77, len(VIDEO) - 1, len(VIDEO))
    assert jumped.read(300000) == VIDEO[20 * MB + 77:20 * MB + 300077]
    assert time.time() - began < 3
    assert host.most <= 2                                 # (l'ancienne se ferme pendant que l'autre s'ouvre)


def test_what_comes_next_is_kept_ahead_while_kodi_waits(world):
    gate, host = world()
    conn, got = ask(gate, 0)
    got.read(1000)                                        # Kodi ne lit plus (pause)
    source = gate.current[1]
    assert wait(lambda: source.blocks.missing(0, source.size) == source.size)
    asked = len(host.asked)
    again, jumped = ask(gate, 11 * MB)
    began = time.time()
    assert jumped.read(MB) == VIDEO[11 * MB:12 * MB]
    assert time.time() - began < 0.5 and len(host.asked) == asked      # rien redemandé à l'hébergeur


def test_a_cut_is_repaired_without_kodi_seeing_it(world):
    gate, host = world(cut=3 * MB + 500, cuts=3)
    conn, got = ask(gate)
    assert hashlib.md5(got.read()).digest() == hashlib.md5(VIDEO).digest()
    assert len(host.asked) >= 4


def test_small_room_still_gives_the_whole_video(world):
    gate, host = world(slots=12)
    conn, got = ask(gate)
    assert hashlib.md5(got.read()).digest() == hashlib.md5(VIDEO).digest()


def test_without_a_file_the_reserve_is_in_memory(world):
    gate, host = world(slots=12, memory=True)
    conn, got = ask(gate, 5 * MB)
    assert got.read(9 * MB) == VIDEO[5 * MB:14 * MB]


def test_disk_that_fills_up_does_not_stop_the_video(world, monkeypatch):
    gate, host = world()
    write, count = relay.Blocks.write, [0]

    def full(self, block, offset, data):
        if self.where[block] >= 10:
            count[0] += 1
            raise OSError(28, 'No space left on device')
        write(self, block, offset, data)
    monkeypatch.setattr(relay.Blocks, 'write', full)
    conn, got = ask(gate)
    assert hashlib.md5(got.read()).digest() == hashlib.md5(VIDEO).digest()
    assert count[0]


@pytest.mark.parametrize('conf', [
    {'norange': True}, {'type': 'application/vnd.apple.mpegurl'}, {'type': 'text/html'}, {'status': 403},
    {'data': b'#EXTM3U\n#EXTINF:10,\nun.ts\n', 'type': 'video/mp4'}])
def test_what_it_cannot_read_is_given_back_to_kodi(world, conf):
    gate, host = world(**conf)
    for method in ('HEAD', 'GET'):
        conn, got = ask(gate, method=method)
        assert got.status == 302 and got.getheader('Location') == host.url


def test_kodi_headers_reach_the_host(world):
    gate, host = world()
    conn, got = ask(gate, 0, Referer='https://exemple.test/', **{'User-Agent': 'Box'})
    got.read(10)
    assert host.headers[0]['Referer'] == 'https://exemple.test/' and host.headers[0]['User-Agent'] == 'Box'
    assert host.headers[0]['Accept-Encoding'] == 'identity' and host.headers[0]['Host'].startswith('127.0.0.1')


def test_head_then_get_use_one_connection(world):
    gate, host = world()
    conn, head = ask(gate, method='HEAD')
    assert head.status == 200 and int(head.getheader('Content-Length')) == len(VIDEO)
    conn, got = ask(gate)
    got.read(100)
    assert len(host.asked) == 1


def test_expired_redirect_is_asked_again(world):
    gate, host = world(redirect=True)
    conn, got = ask(gate, 0)
    assert got.read(100) == VIDEO[:100]
    source = gate.current[1]
    assert source.final.endswith('/vieux/film.mp4')
    with source.cond:
        source.blocks.where.clear()
        source.blocks.valid.clear()
        source.blocks.used = 0
    host.conf['expired'] = True
    again, jumped = ask(gate, 22 * MB)
    assert jumped.read(100) == VIDEO[22 * MB:22 * MB + 100]
    assert source.final.endswith('/neuf/film.mp4')


def test_ranges_with_an_end_and_past_the_end(world):
    gate, host = world()
    conn, got = ask(gate, '100-199')
    assert got.status == 206 and got.getheader('Content-Length') == '100' and got.read() == VIDEO[100:200]
    conn, got = ask(gate, len(VIDEO) + 5)
    assert got.status == 416


def test_unknown_address_is_not_an_open_door(world):
    gate, host = world()
    for path in ('/', '/raketa/zzz/film.mp4', '/abc', '/raketa/../abc/x'):
        conn, got = ask(gate, path=path)
        assert got.status == 404
    assert not host.asked


def test_new_video_frees_the_room_of_the_old_one(world, tmp_path):
    gate, host = world()
    gate.lookup = lambda ident: host.url
    conn, got = ask(gate, 0)
    got.read(100)
    old = gate.current[1]
    conn2, got2 = ask(gate, 0, path='/raketa/def/film.mp4')
    assert got2.read(100) == VIDEO[:100]
    assert old.stopped and old.blocks.file is None
    assert any('reçus' in line for line in gate.told)


def test_connection_closes_when_nobody_reads(world, monkeypatch):
    monkeypatch.setattr(relay, 'IDLE', 0.3)
    gate, host = world(rate=MB)
    conn, got = ask(gate, 0)
    got.read(1000)
    got.close()
    conn.close()
    assert wait(lambda: host.live == 0) and wait(lambda: gate.current[1].worker is None)
    conn, got = ask(gate, 0)                              # reprise : la même réserve sert encore
    assert got.read(1000) == VIDEO[:1000]


def test_stop_is_immediate_even_with_a_silent_host(world):
    gate, host = world(single=True, rate=MB)
    host.one.acquire()                                    # l'hébergeur ne répond pas
    done = []

    def play():
        try:
            ask(gate, 0)
        except (OSError, http.client.HTTPException):
            pass
        done.append(1)
    threading.Thread(target=play, daemon=True).start()
    assert wait(lambda: gate.current[1] is not None and gate.current[1].sock is not None)
    began = time.time()
    gate.stop()
    assert time.time() - began < 2 and wait(lambda: done)
    host.one.release()


def test_reserve_is_erased_after_a_while(world):
    gate, host = world()
    conn, got = ask(gate, 0)
    got.read(10)
    got.close()
    conn.close()
    source = gate.current[1]
    assert wait(lambda: not source.readers)
    source.used -= relay.KEEP + 1
    assert wait(lambda: gate.current[1] is None) and source.blocks.file is None


def test_host_that_never_answers_is_given_back(world, monkeypatch):
    monkeypatch.setattr(relay, 'PATIENCE', 1.0)
    monkeypatch.setattr(relay.Source.read, '__defaults__', (1.0,))
    gate, host = world(single=True)
    host.one.acquire()
    conn, got = ask(gate, 0)
    assert got.status == 302
    host.one.release()


# --- Deuxième connexion acceptée ou non -----------------------------------------------------------

def test_a_host_that_still_counts_the_old_connection_is_asked_again(world):
    """Vu dans Kodi : l'ancienne connexion fermée, l'hébergeur répond encore « trop de connexions »
    1 s ; les six essais partaient dans la même seconde et la vidéo était rendue à Kodi."""
    gate, host = world(rate=6 * MB)
    refused, answer = [], host.answer

    def busy(out, turn):
        if since[0] and time.time() - since[0] < 1.2:
            refused.append(turn)
            return out.send_error(503)
        return answer(out, turn)
    host.answer, since = busy, [0]
    first, playing = ask(gate, 0)
    assert playing.read(MB) == VIDEO[:MB]
    since[0] = time.time()
    second, moved = ask(gate, 20 * MB)            # (Kodi garde la première ouverte)
    assert moved.status == 206 and moved.read(5000) == VIDEO[20 * MB:20 * MB + 5000]
    assert time.time() - since[0] < 5 and 1 <= len(refused) <= 3 and not gate.told


def test_a_host_busy_at_the_start_is_asked_again(world):
    gate, host = world()
    answer = host.answer
    host.answer = lambda out, turn: out.send_error(503) if turn < 3 else answer(out, turn)
    conn, got = ask(gate, 0)
    assert got.status == 206 and got.read(1000) == VIDEO[:1000]


def test_only_one_sees_the_silent_host():
    host = Host(single=True, rate=MB)
    try:
        assert relay.only_one(host.url, 1.0) is False                  # personne ne lit : il répond
        first = http.client.HTTPConnection('127.0.0.1', host.server.server_address[1], timeout=5)
        first.request('GET', '/film.mp4')
        first.getresponse().read(1000)
        assert relay.only_one(host.url, 0.7) is True
    finally:
        host.close()


@pytest.mark.parametrize('conf, answer', [({'status': 503}, True), ({'status': 429}, True), ({'status': 404}, None),
                                          ({}, False), ({'redirect': True}, False),
                                          ({'type': 'application/vnd.apple.mpegurl'}, None)])
def test_only_one_reads_the_answer(conf, answer):
    host = Host(**conf)
    try:
        assert relay.only_one(host.url + '|User-Agent=Mon%20Box&Referer=x', 2.0) is answer
        assert host.headers[0]['User-Agent'] == 'Mon Box'
    finally:
        host.close()


def test_fits():
    assert relay.fits('https://a.test/film.mkv?x=1|User-Agent=b')
    for url in ('', 'plugin://plugin.video.vstream/?a', 'https://a.test/x/master.m3u8?t=1', 'https://a.test/v.mpd',
                'http://127.0.0.1:65220/stream', 'http://localhost/x.mp4', '/storage/film.mp4', 'https://u:p@a.test/x.mp4'):
        assert not relay.fits(url), url


def test_a_port_that_closes_never_leaves_threads(world):
    before = threading.active_count()
    gate, host = world()
    conn, got = ask(gate, 0)
    got.read(10)
    gate.stop()
    assert wait(lambda: not any(t.name.startswith('raketa-relais') for t in threading.enumerate()))
    with pytest.raises(OSError):
        socket.create_connection(('127.0.0.1', gate.port), 1)
    assert before


# --- Défauts trouvés à la relecture -----------------------------------------------------------------

def _source(url, path=None, slots=64):
    return relay.Source(url, relay.Blocks(path, slots))


@pytest.fixture(scope='module')
def tls(tmp_path_factory):
    """Hébergeur en https : certificat fabriqué pour le test."""
    folder = tmp_path_factory.mktemp('tls')
    cert, key = str(folder / 'c.pem'), str(folder / 'k.pem')
    try:
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=test',
                        '-keyout', key, '-out', cert], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip('openssl absent')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)

    def build(**conf):
        host = Host(**conf)
        host.server.socket = context.wrap_socket(host.server.socket, server_side=True, do_handshake_on_connect=False)
        host.url = host.url.replace('http:', 'https:') + relay.NO_CHECK
        return host
    return build


def test_https_cut_on_purpose_never_gives_encrypted_bytes(tls):
    """sock.shutdown() faisait oublier le chiffrement à Python : ce qui attendait dans la box arrivait
    chiffré, rangé comme de la vidéo (image cassée après une avance)."""
    host = tls()
    source = _source(host.url)
    try:
        source._open(0)
        source.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * MB)
        got = source.body.read1(1000)
        time.sleep(0.3)                                       # la suite arrive dans la mémoire du système
        source._shut()                                        # (comme Kodi qui avance)
        try:
            for _ in range(200):
                more = source.body.read1(65536)
                if not more:
                    break
                got += more
        except OSError:
            pass
        assert got == VIDEO[:len(got)]
        source._cut()
        source._open(0)
        source.nudged = True
        with pytest.raises(relay.Unwanted):
            source._piece(1000)                               # et plus rien n'en est gardé
    finally:
        source.close()
        host.close()


def test_https_video_is_right_after_many_seeks(tls, tmp_path):
    host = tls(rate=40 * MB)
    gate = relay.Relay(lambda ident: host.url, lambda: (str(tmp_path / 'r'), 64))
    gate.port = gate.start()
    try:
        kept, rng = [], random.Random(5)
        for spot in [0, MB + 20000, 2 * MB + 50000, 15 * MB, 3 * MB + 7] + [rng.randrange(23 * MB) for _ in range(8)]:
            conn, got = ask(gate, spot)
            kept.append((conn, got))                          # Kodi garde l'ancienne ouverte
            assert got.read(300000) == VIDEO[spot:spot + 300000], spot
        source = gate.current[1]
        assert wait(lambda: source.blocks.missing(0, source.size) == source.size, 15)
        conn, got = ask(gate, 0)
        assert hashlib.md5(got.read()).digest() == hashlib.md5(VIDEO).digest()
    finally:
        gate.stop()
        host.close()


def test_pause_after_a_seek_fills_the_new_place(world):
    """La réserve se remplissait à l'endroit quitté : l'ancienne lecture, qui attend, passait pour la bonne."""
    gate, host = world(rate=12 * MB)
    first, left = ask(gate, 0)
    left.read(65536)
    second, live = ask(gate, 12 * MB)
    live.read(MB)                                             # puis pause : Kodi ne lit plus rien
    source = gate.current[1]
    assert wait(lambda: source.blocks.missing(12 * MB, source.size) == source.size, 12)
    assert source.blocks.missing(0, source.size) < 10 * MB


def test_going_back_to_the_old_connection_moves_the_reserve(world, monkeypatch):
    """« -30 s » après « +30 s » : Kodi reprend son ancienne connexion. Elle redevient la lecture suivie."""
    monkeypatch.setattr(relay, 'LEAD', 5 * MB)
    monkeypatch.setattr(relay, 'YIELD', 0.2)
    gate, host = world(rate=30 * MB)
    first, old = ask(gate, 0)
    old.read(65536)
    second, left = ask(gate, 20 * MB)
    left.read(65536)                                          # abandonnée là
    data = b''
    while len(data) < 9 * MB:
        data += old.read(65536)
    assert data == VIDEO[65536:65536 + len(data)]
    source = gate.current[1]
    assert source._ranked()[0] is source.readers[1]
    assert wait(lambda: source.blocks.missing(0, source.size) >= 18 * MB)


def _silent_address():
    """Une adresse qui ne répond jamais : sa file d'attente est pleine."""
    door = socket.socket()
    door.bind(('127.0.0.1', 0))
    door.listen(0)
    held = [door]
    for _ in range(3):
        sock = socket.socket()
        sock.setblocking(False)
        try:
            sock.connect(door.getsockname())
        except BlockingIOError:
            pass
        held.append(sock)
    return door.getsockname(), held


def test_stop_does_not_wait_for_a_connection_that_never_opens(tmp_path):
    address, held = _silent_address()
    gate = relay.Relay(lambda ident: 'http://127.0.0.1:%d/film.mp4' % address[1], lambda: (None, 12))
    gate.port = gate.start()

    def play():
        with pytest.raises((OSError, http.client.HTTPException)):
            ask(gate, 0)
    threading.Thread(target=play, daemon=True).start()
    assert wait(lambda: gate.current[1] is not None and gate.current[1].sock is not None)
    worker = gate.current[1].worker
    time.sleep(0.3)
    began = time.time()
    gate.stop()
    worker.join(1)                                   # (machine chargée : quelques millisecondes de plus)
    assert time.time() - began < 1.5 and not worker.is_alive()
    for sock in held:
        sock.close()


def test_a_seek_does_not_wait_for_a_connection_that_never_opens(world, monkeypatch):
    gate, host = world()
    source = _source(host.url)
    address, held = _silent_address()
    real, silent = socket.getaddrinfo, [True]
    monkeypatch.setattr(socket, 'getaddrinfo', lambda name, port, *a, **k: real(
        name, address[1] if silent[0] else port, *a, **k))
    first = source.enter(0, {})
    assert wait(lambda: source.sock is not None)
    time.sleep(0.2)
    silent[0] = False
    began = time.time()
    second = source.enter(9 * MB, {})
    assert source.read(second, 9 * MB)[:100] == VIDEO[9 * MB:9 * MB + 100]
    assert time.time() - began < 1.5 and first != second
    source.close()
    for sock in held:
        sock.close()


class _Net(object):
    """Le module socket, où « IPv6 » donne une connexion IPv4 (pas d'IPv6 sur la machine de test)."""

    class socket(object):
        shutdown = socket.socket.shutdown

        def __new__(cls, family, kind, proto):
            return socket.socket(socket.AF_INET, kind, proto)

    def __init__(self, addresses):
        self.getaddrinfo = lambda *a, **k: addresses

    def __getattr__(self, name):
        return getattr(socket, name)


def test_a_silent_first_address_is_tried_last_next_time(world, monkeypatch):
    """IPv6 annoncé sans route : 4 s au lieu de 12, une seule fois."""
    monkeypatch.setattr(relay, 'CONNECT', 0.6)
    monkeypatch.setattr(relay, '_SILENT', {})
    gate, host = world()
    address, held = _silent_address()
    monkeypatch.setattr(relay, 'socket', _Net([
        (socket.AF_INET6, socket.SOCK_STREAM, 6, '', address),
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', host.server.server_address)]))
    source = _source(host.url)
    began = time.time()
    source._open(0)
    assert 0.5 < time.time() - began < 1.5
    began = time.time()
    source._open(5 * MB)
    assert time.time() - began < 0.4 and source.body.read1(50) == VIDEO[5 * MB:5 * MB + 50]
    source.close()
    for sock in held:
        sock.close()


def test_a_dead_link_is_said_at_once(world):
    gate, host = world()
    host.close()                                              # plus personne à cette porte
    for limit in (2.0, 0.3):                                  # (Kodi redemande aussitôt : même réponse)
        began = time.time()
        conn, got = ask(gate, 0)
        assert got.status == 302 and time.time() - began < limit


def test_a_lost_reserve_goes_on_in_memory(world, monkeypatch):
    """Clé USB retirée pendant le film : ni image cassée, ni arrêt."""
    gate, host = world()
    conn, got = ask(gate, 0)
    data = got.read(2 * MB)
    source = gate.current[1]

    class Gone(object):
        def __getattr__(self, name):
            raise OSError(5, 'Input/output error')

        def close(self):
            pass
    with source.blocks.lock:
        source.blocks.file = Gone()
    data += got.read()
    assert hashlib.md5(data).digest() == hashlib.md5(VIDEO).digest()
    assert source.blocks.file is None and source.blocks.turn == 1 and source.blocks.slots <= relay.IN_MEMORY


def test_a_lost_reserve_is_dropped_only_once(world, monkeypatch):
    """La lecture et le téléchargement voient la panne en même temps : une seule remise à zéro."""
    gate, host = world()
    conn, got = ask(gate, 0)
    got.read(1 * MB)
    source = gate.current[1]
    source.stop()
    blocks = source.blocks
    blocks.where, blocks.valid, blocks.used = {b: b for b in range(20)}, {b: 10 for b in range(20)}, 20

    def lost(block, offset, data):
        blocks.forget()                          # (la lecture passe juste avant)
        blocks.where[90], blocks.valid[90] = 0, 5
        raise OSError(number, 'panne')
    monkeypatch.setattr(blocks, 'write', lost)
    for turn, number in enumerate((5, 28), 1):
        assert source._keep(3, 0, b'x') is False
        assert blocks.turn == turn and blocks.where == {90: 0}


def test_a_disk_full_from_the_start_goes_on_in_memory(world, monkeypatch):
    gate, host = world()
    write = relay.Blocks.write

    def full(self, block, offset, data):
        if self.file:
            raise OSError(28, 'No space left on device')
        write(self, block, offset, data)
    monkeypatch.setattr(relay.Blocks, 'write', full)
    conn, got = ask(gate)
    assert hashlib.md5(got.read()).digest() == hashlib.md5(VIDEO).digest()


def test_an_address_with_accents_is_given_back_readable(world):
    gate, host = world(norange=True)
    url = host.url.replace('/film.mp4', '/Amélie Poulain œuvre.mp4?t=é')
    gate.lookup = lambda ident: url
    conn, got = ask(gate, 0)
    assert got.status == 302
    assert got.getheader('Location').endswith('/Am%C3%A9lie%20Poulain%20%C5%93uvre.mp4?t=%C3%A9')


def test_the_service_that_restarts_keeps_the_same_door(world):
    """Mise à jour pendant une vidéo : Kodi redemande la suite à la même adresse."""
    gate, host = world()
    conn, got = ask(gate, 0)
    got.read(1000)
    port = gate.port
    gate.stop()
    gate.current = ('', None)
    assert gate.start(port) == port
    conn, got = ask(gate, 5 * MB)
    assert got.read(1000) == VIDEO[5 * MB:5 * MB + 1000]
    other = relay.Relay(lambda ident: '', lambda: (None, 12))
    assert other.start(port) not in (0, port)                 # porte prise : une autre
    other.stop()


def test_a_download_takes_back_the_room_of_the_last_video(world):
    gate, host = world()
    conn, got = ask(gate, 0)
    got.read(10)
    gate.tidy(0)
    assert gate.current[1] is not None                        # Kodi la lit : gardée
    got.close()
    conn.close()
    source = gate.current[1]
    assert wait(lambda: not source.readers)
    gate.tidy(0)
    assert gate.current[1] is None and source.blocks.file is None


# --- Troisième relecture ---------------------------------------------------------------------------

def test_a_reserve_that_cannot_be_written_stays_small_in_memory(world, tmp_path):
    """Clé USB en lecture seule : la réserve prévue pour le fichier (1 Go) partait entière en mémoire."""
    refused = tmp_path / 'cle' / 'absente' / 'reserve'
    blocks = relay.Blocks(str(refused), 1024)
    assert blocks.file is None and blocks.slots == relay.IN_MEMORY
    gate, _ = world()
    gate.room = lambda: (str(refused), 1024)
    conn, answer = ask(gate, 0)
    assert hashlib.md5(answer.read()).digest() == hashlib.md5(VIDEO).digest()
    assert len(gate.current[1].blocks.memory) <= relay.IN_MEMORY


def _reopen(port):
    """Comme la libcurl de Kodi : 'vide' (réponse vide) est la seule fin qu'il ne réessaie jamais."""
    try:
        with socket.create_connection(('127.0.0.1', port), 5) as sock:
            sock.sendall(b'GET /raketa/abc/film.mp4 HTTP/1.1\r\nHost: x\r\nRange: bytes=5000000-\r\n\r\n')
            data = sock.recv(100)
            return data.split(b'\r\n')[0].decode() if data else 'vide'
    except ConnectionRefusedError:
        return 'refusé'
    except ConnectionResetError:
        return 'coupé'


def test_kodi_that_reopens_during_the_closing_tries_again_later(world, monkeypatch):
    """Mise à jour pendant un film : Kodi rouvre aussitôt la connexion coupée. L'ancien relais en repartait
    pour un tour (et gardait la seule connexion de l'hébergeur), ou répondait du vide : Kodi abandonnait."""
    gate, host = world(rate=2 * MB)
    conn, answer = ask(gate, 0)
    answer.read(1000)
    real, seen = relay.Source.stop, []

    def stop(self):
        real(self)
        seen.append(_reopen(gate.port))
    monkeypatch.setattr(relay.Source, 'stop', stop)
    before = len(host.asked)
    gate.stop()
    assert set(seen) == {'refusé'} and gate.current == ('', None) and len(host.asked) == before
    end = time.time() + 2
    while time.time() < end and any(t.name == 'raketa-relais' for t in threading.enumerate()):
        time.sleep(0.02)
    assert not any(t.name == 'raketa-relais' for t in threading.enumerate())


def test_a_request_already_inside_when_it_closes_is_cut_short(world):
    gate, host = world()
    gate.closed = True
    assert _reopen(gate.port) == 'coupé' and not host.asked
    gate.closed = False
    assert _reopen(gate.port).startswith('HTTP/1.1 206')


def test_a_host_slow_to_answer_is_not_asked_again_and_again(world, monkeypatch):
    """14 s avant le premier octet : redemandé toutes les 12 s, il ne donnait jamais rien."""
    monkeypatch.setattr(relay, 'ANSWER', 0.3)
    monkeypatch.setattr(relay, 'FIRST', 3)
    gate, host = world(latency=0.8)
    conn, answer = ask(gate, 0)
    assert answer.status == 206 and answer.read(1000) == VIDEO[:1000]
    assert len(host.asked) == 1


def test_a_video_that_freezes_midway_is_asked_again_soon(world, monkeypatch):
    monkeypatch.setattr(relay, 'ANSWER', 0.3)
    monkeypatch.setattr(relay, 'FIRST', 30)
    gate, host = world(freeze=(3 * MB, 5))
    began = time.time()
    conn, answer = ask(gate, 0)
    assert hashlib.md5(answer.read()).digest() == hashlib.md5(VIDEO).digest()
    assert time.time() - began < 4 and len(host.asked) == 2


def test_kodi_waits_longer_than_the_relay():
    """Kodi abandonne après 20 s sans rien recevoir : le relais doit avoir le temps de redemander."""
    assert relay.ANSWER < relay.FIRST <= 18
