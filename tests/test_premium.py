# -*- coding: utf-8 -*-
"""Pack premium : lecture instantanée, téléchargements, profils, qualité premium."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))

from raketa import instant  # noqa: E402

P = 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=%s&t=%s'


# --- Lecture instantanée -----------------------------------------------------------------------

def test_instant_plan_takes_recent_resumes_then_queue_without_duplicates():
    resumes = [{'key': 'm1', 'title': 'Dune', 'play_url': P % (1, 'Dune'), 'last_source': 'vs://1'},
               {'key': 'm2', 'title': 'Pas jouable', 'play_url': 'plugin://x/?a=browse'}]
    queue = [{'key': 'm1', 'title': 'Dune', 'url': P % (1, 'Dune')},
             {'key': 'm3', 'title': 'Arcane', 'url': P % (3, 'Arcane')},
             {'key': 'm4', 'title': 'Trop loin', 'url': P % (4, 'Trop loin')}]
    chosen = instant.plan(resumes, queue, limit=2)
    assert [c['title'] for c in chosen] == ['Dune', 'Arcane']
    assert chosen[0]['last_source'] == 'vs://1'
    assert instant.plan(resumes, queue, limit=0) == []


def test_instant_ready_badge():
    now = 1000000
    assert instant.is_ready({'last_source': 'vs://1', 'instant': now - 600}, now=now)
    assert not instant.is_ready({'last_source': 'vs://1', 'instant': now - 4 * 3600}, now=now)
    assert instant.is_ready({}, cached_time=now - 3600, now=now)
    assert not instant.is_ready({}, cached_time=now - 4 * 3600, now=now)
    assert not instant.is_ready({}, now=now)


# --- Téléchargements hors connexion ------------------------------------------------------------

import threading  # noqa: E402

try:
    from http.server import BaseHTTPRequestHandler, HTTPServer
except ImportError:  # pragma: no cover
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer

import pytest  # noqa: E402

from raketa import downloads  # noqa: E402


def test_kodi_url_headers_are_split():
    url, headers = downloads.split_kodi_url('https://h.example/v.mp4|User-Agent=Mozilla%2F5.0&Referer=https://h.example/')
    assert url == 'https://h.example/v.mp4'
    assert headers == {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://h.example/'}
    assert downloads.split_kodi_url('https://h.example/v.mp4') == ('https://h.example/v.mp4', {})


def test_download_file_names_are_readable_and_safe():
    assert downloads.safe_name({'kind': 'movie', 'title': 'Dune: Part Two', 'year': 2024}) == 'Dune Part Two (2024)'
    assert downloads.safe_name({'kind': 'episode', 'show': 'Arcane', 'title': 'Arcane S01E03',
                                'season': 1, 'episode': 3}) == 'Arcane - S01E03'
    assert downloads.safe_name({'kind': 'movie', 'title': '???'}) == 'video'


def test_hls_variant_respects_the_quality_limit():
    master = '\n'.join(['#EXTM3U',
                        '#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=854x480', 'low/index.m3u8',
                        '#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720', 'mid/index.m3u8',
                        '#EXT-X-STREAM-INF:BANDWIDTH=6000000,RESOLUTION=1920x1080', 'high/index.m3u8'])
    base = 'https://cdn.example/movie/master.m3u8'
    assert downloads.pick_variant(master, base, 720) == 'https://cdn.example/movie/mid/index.m3u8'
    assert downloads.pick_variant(master, base, 1080) == 'https://cdn.example/movie/high/index.m3u8'
    assert downloads.pick_variant(master, base, 360) == 'https://cdn.example/movie/low/index.m3u8'


def test_encrypted_or_empty_hls_is_skipped_for_the_next_source():
    clear = '#EXTM3U\n#EXTINF:6,\nseg1.ts\n#EXTINF:6,\nseg2.ts\n#EXT-X-ENDLIST\n'
    init, segments = downloads.parse_media(clear, 'https://cdn.example/a/index.m3u8')
    assert init == '' and segments == ['https://cdn.example/a/seg1.ts', 'https://cdn.example/a/seg2.ts']
    with pytest.raises(downloads.Unsupported):
        downloads.parse_media('#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="k"\n#EXTINF:6,\ns.ts\n', 'https://x/')
    with pytest.raises(downloads.Unsupported):
        downloads.parse_media('#EXTM3U\n#EXT-X-ENDLIST\n', 'https://x/')
    clear_key = '#EXTM3U\n#EXT-X-KEY:METHOD=NONE\n#EXTINF:6,\ns.ts\n'
    assert downloads.parse_media(clear_key, 'https://x/')[1] == ['https://x/s.ts']


def test_download_queue_order_and_duplicates(tmp_path):
    store = downloads.Store(str(tmp_path / 'downloads.json'))
    assert store.add({'key': 'a', 'title': 'A', 'added': 2})
    assert store.add({'key': 'b', 'title': 'B', 'added': 1})
    assert not store.add({'key': 'a', 'title': 'A'})            # déjà dans la liste
    assert store.next_job()['key'] == 'b'                        # le plus ancien d'abord
    store.update('a', state=downloads.RUNNING)
    assert store.next_job()['key'] == 'a'                        # celui en cours avant tout
    store.update('a', state=downloads.FAILED)
    assert store.add({'key': 'a', 'title': 'A'})                 # un échec peut être relancé
    store.update('a', state=downloads.DONE, total=10, got=3)
    assert downloads.percent(store.get('a')) == 100
    assert downloads.percent({'state': downloads.RUNNING, 'total': 4, 'got': 1}) == 25
    assert store.remove('b')['title'] == 'B' and len(store.all()) == 1


class _Server(object):
    """Petit serveur web local : fichiers avec reprise (Range) et coupure simulée."""

    def __init__(self, files, cut_after=None):
        outer = self
        self.files, self.cut_after, self.calls = files, cut_after, []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                outer.calls.append((self.path, self.headers.get('Range'), self.headers.get('Referer')))
                body, ctype = outer.files.get(self.path.split('?')[0], (None, None))
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                start = 0
                if self.headers.get('Range'):
                    start = int(self.headers['Range'].split('=')[1].split('-')[0])
                    self.send_response(206)
                else:
                    self.send_response(200)
                part = body[start:]
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(part)))
                self.end_headers()
                if outer.cut_after and not start:
                    self.wfile.write(part[:outer.cut_after])        # coupure réseau en plein milieu
                    self.wfile.flush()
                    self.connection.shutdown(2)
                    return
                self.wfile.write(part)

        self.httpd = HTTPServer(('127.0.0.1', 0), Handler)
        self.base = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        thread = threading.Thread(target=self.httpd.serve_forever)
        thread.daemon = True
        thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _fetcher(tmp_path, key='m1'):
    store = downloads.Store(str(tmp_path / 'downloads.json'))
    store.add({'key': key, 'title': 'Film'})
    return store, downloads.Fetcher(store, key, should_pause=lambda: False)


def test_direct_file_download_resumes_after_a_cut(tmp_path):
    video = os.urandom(700 * 1024)
    server = _Server({'/v.mp4': (video, 'video/mp4')}, cut_after=300 * 1024)
    try:
        store, fetcher = _fetcher(tmp_path)
        url = server.base + '/v.mp4|Referer=https://site.example/'
        with pytest.raises((IOError, OSError)):
            fetcher.fetch(url, str(tmp_path), 'Film (2024)')        # la connexion tombe
        part = tmp_path / 'Film (2024).mp4.part'
        assert 0 < part.stat().st_size < len(video)
        server.cut_after = None
        path = fetcher.fetch(url, str(tmp_path), 'Film (2024)')     # reprise là où ça s'est arrêté
        assert open(path, 'rb').read() == video and not part.exists()
        assert any(rng for _, rng, _ in server.calls), 'la reprise doit demander la suite (Range)'
        assert all(ref == 'https://site.example/' for _, _, ref in server.calls)
    finally:
        server.close()


def test_hls_download_joins_segments_in_order(tmp_path):
    segs = [os.urandom(50 * 1024) for _ in range(3)]
    files = {'/m/master.m3u8': ('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1280x720\nv/index.m3u8\n',
                                'application/vnd.apple.mpegurl'),
             '/m/v/index.m3u8': ('#EXTM3U\n' + ''.join('#EXTINF:6,\ns%d.ts\n' % i for i in range(3))
                                 + '#EXT-X-ENDLIST\n', 'application/vnd.apple.mpegurl')}
    files = dict((k, (v.encode('utf-8'), t)) for k, (v, t) in files.items())
    files.update(('/m/v/s%d.ts' % i, (segs[i], 'video/mp2t')) for i in range(3))
    server = _Server(files)
    try:
        store, fetcher = _fetcher(tmp_path)
        path = fetcher.fetch(server.base + '/m/master.m3u8', str(tmp_path), 'Arcane - S01E01')
        assert path.endswith('.ts') and open(path, 'rb').read() == b''.join(segs)
        assert store.get('m1')['mode'] == 'hls'
    finally:
        server.close()


def test_download_pauses_when_a_video_starts(tmp_path):
    server = _Server({'/v.mp4': (os.urandom(600 * 1024), 'video/mp4')})
    try:
        store = downloads.Store(str(tmp_path / 'downloads.json'))
        store.add({'key': 'm1', 'title': 'Film'})
        fetcher = downloads.Fetcher(store, 'm1', should_pause=lambda: True)
        with pytest.raises(InterruptedError):
            fetcher.fetch(server.base + '/v.mp4', str(tmp_path), 'Film')
        assert not (tmp_path / 'Film.mp4').exists()
    finally:
        server.close()


# --- Qualité premium ---------------------------------------------------------------------------

from raketa import sources  # noqa: E402


def test_hdr_and_surround_are_read_from_link_names():
    cand = sources.analyse('Dune 2160p HDR10 DDP5.1 [MULTI] Uqload')
    assert (cand['height'], cand['hdr'], cand['audio'], cand['lang']) == (2160, 'hdr', '5.1', 'multi')
    cand = sources.analyse('Dune.2024.Dolby.Vision.Atmos.1080p')
    assert (cand['hdr'], cand['audio']) == ('dv', 'atmos')
    cand = sources.analyse('Dune DVDRip VF')
    assert (cand['hdr'], cand['audio']) == (None, None)
    assert sources.describe({'host': 'uqload', 'height': 2160, 'hdr': 'dv', 'audio': 'atmos', 'lang': 'vf'}) \
        == 'uqload · 4K · Dolby Vision · Atmos · VF'


def test_premium_bonus_only_breaks_ties_when_wanted():
    plain = {'host': 'a', 'height': 1080, 'lang': 'vf', 'order': 1}
    hdr = {'host': 'b', 'height': 1080, 'lang': 'vf', 'order': 2, 'hdr': 'hdr', 'audio': '5.1'}
    lower_hdr = {'host': 'c', 'height': 720, 'lang': 'vf', 'order': 0, 'hdr': 'dv'}
    off = sources.rank([plain, hdr, lower_hdr], sources.Prefs(lang_order=1))[0]
    assert [c['host'] for c in off] == ['a', 'b', 'c']                      # réglages coupés : rien ne change
    on = sources.rank([plain, hdr, lower_hdr], sources.Prefs(lang_order=1, prefer_hdr=True, prefer_surround=True))[0]
    assert [c['host'] for c in on] == ['b', 'a', 'c']                       # jamais au-dessus d'une meilleure définition


# --- Profils « Qui regarde ? » et profil Enfants ----------------------------------------------

from raketa import profiles  # noqa: E402


def test_kids_filter_keeps_family_and_animation_only():
    entries = [{'kind': 'movie', 'title': 'Vaiana', 'genre': ['Animation', 'Familial']},
               {'kind': 'show', 'title': 'Bluey', 'genre': 'Kids / Family'},
               {'kind': 'movie', 'title': 'Alien', 'genre': ['Science-Fiction', 'Horreur']},
               {'kind': 'show', 'title': 'Arcane', 'genre': ['Animation', 'Drame']},
               {'kind': 'movie', 'title': 'Sans genre'},
               {'kind': 'channel', 'title': 'TV', 'genre': ['Familial']}]
    assert [e['title'] for e in profiles.kid_filter(entries)] == ['Vaiana', 'Bluey']


def test_profiles_store_keeps_the_main_profile_and_a_limit(tmp_path):
    store = profiles.Profiles(str(tmp_path / 'profiles.json'), 'Moi')
    assert [p['id'] for p in store.all()] == [profiles.MAIN]
    mia = store.add('  Mia  ', kids=True)
    assert mia['name'] == 'Mia' and mia['kids'] and mia['color'] != store.get(profiles.MAIN)['color']
    while store.add('X'):
        pass
    assert len(store.all()) == profiles.MAX_PROFILES
    assert not store.remove(profiles.MAIN)
    store.update(mia['id'], pin='1234')
    assert store.get(mia['id'])['pin'] == '1234'
    assert store.remove(mia['id']) and store.get(mia['id']) is None
    assert profiles.initial(' sarah') == 'S'


# --- Reprise : épisode suivant et travail de fond ---------------------------------------------

from raketa import store as store_mod  # noqa: E402


def test_continue_follows_the_episode_started_last(tmp_path, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(store_mod.time, 'time', lambda: clock[0])
    resume = store_mod.ResumeStore(str(tmp_path / 'resume.json'))
    resume.save_position('ep:1:1:1', 600, 1500, show_key='show:1', title='S01E01', play_url='p1')
    clock[0] += 10
    resume.save_position('movie:9', 300, 6000, title='Film', play_url='m')
    clock[0] += 10
    # S01E02 lancé il y a 20 s : pas encore de position, mais c'est lui qu'on reprend.
    resume.update('ep:1:1:2', show_key='show:1', title='S01E02', play_url='p2')
    assert [e['key'] for e in resume.in_progress()] == ['ep:1:1:2', 'movie:9']
    # Un film à peine lancé n'entre pas dans « Continuer » (clic par erreur).
    clock[0] += 10
    resume.update('movie:10', title='Autre', play_url='m2')
    assert 'movie:10' not in [e['key'] for e in resume.in_progress()]


def test_background_update_keeps_continue_order(tmp_path, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(store_mod.time, 'time', lambda: clock[0])
    resume = store_mod.ResumeStore(str(tmp_path / 'resume.json'))
    resume.save_position('a', 600, 1500, title='A', play_url='pa')
    clock[0] += 10
    resume.save_position('b', 600, 1500, title='B', play_url='pb')
    clock[0] += 10
    resume.update('a', touch=False, instant=clock[0])      # lecture instantanée : lien vérifié
    assert [e['key'] for e in resume.in_progress()] == ['b', 'a']
