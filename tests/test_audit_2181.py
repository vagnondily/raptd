# -*- coding: utf-8 -*-
"""Tests 2.18.1 (sans Kodi) : défauts trouvés en relisant la 2.18.0.
python3 -m pytest tests"""
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
import test_tv_start  # noqa: E402
import test_tv_update  # noqa: E402
from raketa import (debrid, downloads, episodes, iptv, iptvkodi, kodi, linkpref, listing, player, service,  # noqa: E402
                    sources, sync, titlepage, vstream)

ROOT = os.path.join(os.path.dirname(__file__), '..')
LIB = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')


def _query(url):
    return dict(parse_qsl(urlsplit(url).query))


def _source(name):
    with open(os.path.join(LIB, name), encoding='utf-8') as handle:
        return handle.read()


# --- Page d'une série ouverte depuis une rangée -------------------------------------------------------

def test_the_page_finds_the_seasons_loaded_from_a_row(monkeypatch):
    # Les rangées TMDB / Trakt donnent l'adresse des saisons avec le fond (sFanart) : la page doit
    # la retrouver pour ouvrir les colonnes sur la vraie saison (animé sans saison 1, épisodes 26 à 37).
    fanart = 'https://image.example/fond.jpg'
    row_seasons = vstream.tmdb_url('showSeriesSaison', siteUrl='tv/77', sMovieTitle='Kaiju', sTmdbId='77',
                                   sId='77', sFanart=fanart)
    known = {row_seasons: [{'kind': 'season', 'season': 2, 'path': 'plugin://x/?a=browse&u=S2'},
                           {'kind': 'season', 'season': 3, 'path': 'plugin://x/?a=browse&u=S3'}],
             'S2': [{'kind': 'episode', 'episode': n} for n in range(26, 38)]}
    monkeypatch.setattr(titlepage, '_known_listing', lambda path, anime=False: known.get(path))
    params = {'k': 'show', 'id': '77', 't': 'Kaiju', 'f': fanart, 'an': '1'}
    paths = titlepage.page_seasons_paths(params)
    assert _query(paths[0])['u'] == row_seasons                          # celle des rangées d'abord
    assert 'sFanart' not in _query(paths[-1])['u']                       # puis celle de TMDB seule
    assert titlepage.open_at([{'season': 2, 'episode': 30}], paths, True) == \
        {'season': 2, 'seasonpos': 0, 'epos': 4}
    # Sans fond (liste, file « À suivre ») : l'adresse TMDB seule, comme avant.
    plain = titlepage.page_seasons_paths({'k': 'show', 'id': '77', 't': 'Kaiju'})
    assert len(plain) == 1 and 'sFanart' not in _query(plain[0])['u']
    assert titlepage.page_seasons_paths({'k': 'movie', 'id': '77', 't': 'Kaiju'}) == []
    assert "titlepage.page_seasons_paths(params)" in _source('router.py')


# --- Téléchargement depuis un serveur qui ne sait pas reprendre ---------------------------------------

class _NoRangeServer(object):
    """Répond toujours 200 depuis le début (ignore Range) et coupe après `cut` octets."""

    def __init__(self, body, cut):
        outer = self
        self.body, self.cut = body, cut

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Type', 'video/mp4')
                self.send_header('Content-Length', str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body[:outer.cut])
                self.wfile.flush()
                self.connection.shutdown(2)

        self.httpd = HTTPServer(('127.0.0.1', 0), Handler)
        self.base = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        thread = threading.Thread(target=self.httpd.serve_forever)
        thread.daemon = True
        thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_a_server_that_cannot_resume_is_not_real_progress(tmp_path):
    server = _NoRangeServer(os.urandom(400 * 1024), cut=150 * 1024)
    try:
        store = downloads.Store(str(tmp_path / 'downloads.json'))
        store.add({'key': 'm1', 'title': 'Film'})
        fetcher = downloads.Fetcher(store, 'm1', should_pause=lambda: False)
        with pytest.raises((IOError, OSError)):
            fetcher.fetch(server.base + '/v.mp4', str(tmp_path), 'Film', 'src')
        assert fetcher.restarted is False                    # 1er essai : il partait de zéro
        with pytest.raises((IOError, OSError)):
            fetcher.fetch(server.base + '/v.mp4', str(tmp_path), 'Film', 'src')
        assert fetcher.restarted is True                     # le serveur a refusé la reprise
    finally:
        server.close()
    # Le compteur d'essais n'est remis à zéro que si l'essai a vraiment avancé.
    block = _source('downloads.py')
    assert "fetcher.received >= 1024 * 1024 and not getattr(fetcher, 'restarted', False)" in block


# --- Debrid-Link en panne ---------------------------------------------------------------------------

class _Mem(object):
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, '')

    def put(self, key, value):
        self.values[key] = value or ''


@pytest.mark.parametrize('status,data', [(503, {}), (429, {'error': 'too_many'}), (502, None)])
def test_a_debrid_link_outage_keeps_the_key(monkeypatch, status, data):
    monkeypatch.setattr(debrid, 'http', lambda *a, **k: (status, data))
    monkeypatch.setattr(debrid, 'settings', _Mem(dl_token='KEY'))
    provider = [p for p in debrid.PROVIDERS if p.key == 'dl'][0]
    with pytest.raises(IOError):
        provider.account()                     # « injoignable, réessaie » au lieu de « clé refusée »


def test_a_refused_debrid_link_key_still_reads_as_refused(monkeypatch):
    monkeypatch.setattr(debrid, 'http', lambda *a, **k: (401, {'success': False, 'error': 'badToken'}))
    monkeypatch.setattr(debrid, 'settings', _Mem(dl_token='KEY'))
    provider = [p for p in debrid.PROVIDERS if p.key == 'dl'][0]
    assert provider.account() is None


# --- Défilement continu : une page qui n'arrive pas ---------------------------------------------------

def test_a_page_that_does_not_arrive_keeps_the_rest_of_the_list(monkeypatch):
    pages = {'p1': ([{'path': 'a'}, {'path': 'b'}], [], 'p2'),
             'p2': ([], [], None),                       # site lent, box occupée : rien reçu
             'p3': ([{'path': 'c'}], [], None)}
    monkeypatch.setattr(listing, 'fetch', lambda path, widget, anime=False, **kw: pages[path])
    missed = []
    entries, _, following = listing.fetch_pages('p1', 4, missed=missed)
    assert [e['path'] for e in entries] == ['a', 'b']
    assert following == 'p2' and missed == ['p2']        # la suite reste proposée
    # Le dossier propose alors « Page suivante » à la main, sans se recharger en boucle.
    source = _source('router.py')
    assert 'and not missed' in source and 'missed=missed' in source


# --- TV ------------------------------------------------------------------------------------------------

def test_a_madagascar_channel_failed_once_is_retested(monkeypatch):
    # Chaîne du pays favori ou ★ : retestée à chaque analyse, au lieu d'être écartée 3 jours après
    # une seule panne passagère. Les autres chaînes mortes ici restent écartées.
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    channels = [dict(name='TVM', url='http://mg/tvm', attrs={'group-title': 'Madagascar'}),
                dict(name='Ma Chaîne', url='http://fr/ma'),
                dict(name='Autre', url='http://fr/autre')]
    dead = dict((iptv.url_key(c['url']), time.time()) for c in channels)
    kept, dropped = iptvkodi.skip_known(channels, {}, dead, favourites=['mg'], starred=[u'★ Ma Chaîne'])
    assert [c['name'] for c in kept] == ['TVM', 'Ma Chaîne'] and dropped == 1
    assert all('probe' not in c for c in kept)                           # retestées, pas jugées


def test_own_list_keeps_the_country_of_each_channel():
    assert 'country' in iptvkodi.OWN_FIELDS     # Madagascar reconnue sans groupe (countries/mg.m3u)


def test_tv_instance_switched_off_by_hand_stays_off(tmp_path, monkeypatch):
    pvr = test_tv_start._Pvr(tmp_path, monkeypatch, enabled=True)
    own = (test_tv_start.KODI_DEFAULT
           .replace('<setting id="kodi_addon_instance_name" default="true" />',
                    '<setting id="kodi_addon_instance_name">Raketa TV</setting>')
           .replace('<setting id="kodi_addon_instance_enabled" default="true">true</setting>',
                    '<setting id="kodi_addon_instance_enabled">false</setting>')
           .replace('<setting id="m3uPath" default="true" />', '<setting id="m3uPath">/old.m3u</setting>'))
    (pvr.folder / 'instance-settings-1.xml').write_text(own)
    assert iptvkodi.configure_pvr('/box/raketa.m3u', '')
    text = pvr.file(1)
    assert '/box/raketa.m3u' in text                                     # liste mise à jour
    assert '<setting id="kodi_addon_instance_enabled">false</setting>' in text
    assert pvr.toggles() == []                                           # TV pas relancée


class _CutServer(BaseHTTPRequestHandler):
    """Annonce 4 000 octets, en envoie 1 000 puis coupe la connexion."""

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'audio/x-mpegurl')
        self.send_header('Content-Length', '4000')
        self.end_headers()
        self.wfile.write(b'#EXTM3U\n' + b'#' * 992)
        self.wfile.flush()
        self.close_connection = True

    def log_message(self, *args):
        pass


def test_a_list_cut_on_the_way_is_not_read_as_complete():
    server = HTTPServer(('127.0.0.1', 0), _CutServer)
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    try:
        url = 'http://127.0.0.1:%d/liste.m3u' % server.server_address[1]
        monkey_proxy = os.environ.pop('http_proxy', None), os.environ.pop('HTTP_PROXY', None)
        try:
            with pytest.raises(IOError):
                iptv.load_playlist(url, timeout=5)
        finally:
            for name, value in zip(('http_proxy', 'HTTP_PROXY'), monkey_proxy):
                if value is not None:
                    os.environ[name] = value
    finally:
        thread.join(5)
        server.server_close()


class _RefusingServer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(403)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *args):
        pass


def test_a_refused_channel_reports_its_http_code():
    # « 403 » et non « Forbidden » : la box sait que la chaîne refuse (pas une panne du réseau).
    server = HTTPServer(('127.0.0.1', 0), _RefusingServer)
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    saved = os.environ.pop('http_proxy', None), os.environ.pop('HTTP_PROXY', None)
    try:
        result = iptv.probe({'name': 'X', 'url': 'http://127.0.0.1:%d/x.m3u8' % server.server_address[1]},
                            timeout=5)
    finally:
        for name, value in zip(('http_proxy', 'HTTP_PROXY'), saved):
            if value is not None:
                os.environ[name] = value
        thread.join(5)
        server.server_close()
    assert result['ok'] is False and result['error'] == '403'
    assert not iptv.network_failure(result)


def test_a_paused_scan_stops_as_soon_as_asked():
    started = time.time()
    iptvkodi._nap(30, lambda: True)
    assert time.time() - started < 0.2
    flags = []
    iptvkodi._nap(30, lambda: flags.append(1) or len(flags) > 2)
    assert time.time() - started < 2


def test_the_scan_screen_lets_kodi_stop():
    # Kodi s'arrête pendant l'analyse : l'écran n'attend pas la fin des tests (Kodi tue à 5 s).
    release = threading.Event()
    worker = threading.Thread(target=release.wait, args=(30,))
    worker.daemon = True
    worker.start()

    class Monitor(object):
        def abortRequested(self):
            return True

    class Screen(object):
        monitor, stop = Monitor(), False

        def poll(self):
            raise AssertionError('pas de tour d\'écran pendant l\'arrêt')

    screen = Screen()
    started = time.time()
    iptvkodi.ScanScreen.wait(screen, worker)
    assert screen.stop is True and time.time() - started < 3
    release.set()


def test_the_daily_guide_waits_while_a_scan_runs(monkeypatch):
    home = test_tv_update._Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    home.setProperty(iptvkodi.SCAN_BEAT, str(time.time()))
    monkeypatch.setattr(iptvkodi, '_paths', lambda: (_ for _ in ()).throw(AssertionError('guide refait')))
    assert iptvkodi.refresh_guide_if_due() is False


# --- Lecture ----------------------------------------------------------------------------------------------

def test_same_kind_never_goes_before_the_minimum_quality():
    pref = {'kind': 'link', 'site': 'wiflix', 'host': 'voe'}
    cands = [{'path': 'ok', 'site': 'autre', 'host': 'uqload', 'below_min': False},
             {'path': 'low', 'site': 'wiflix', 'host': 'voe', 'below_min': True},
             {'path': 'same', 'site': 'wiflix', 'host': 'voe', 'below_min': False}]
    assert [c['path'] for c in linkpref.same_kind_first(cands, pref)] == ['same', 'ok', 'low']


def test_kept_torrents_remember_they_are_below_the_minimum(monkeypatch):
    monkeypatch.setattr(player.torrents, 'play_url', lambda cand, info: 'plugin://x')
    monkeypatch.setattr(player.torrents, 'describe', lambda cand: '480p')
    entry = player.torrent_entry({'name': 'Dune.480p', 'height': 480, 'below_min': True, 'hash': 'A'}, {})
    assert entry['below_min'] is True
    pref = {'kind': 'torrent', 'group': 'x'}
    good = player.torrent_entry({'name': 'Dune.1080p', 'height': 1080, 'hash': 'B'}, {})
    assert linkpref.same_kind_first([entry, good], pref, torrent=True) == [good, entry]


def test_a_shared_cam_torrent_is_refused_when_cams_are_blocked(monkeypatch):
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: sources.Prefs(block_cam=True))
    monkeypatch.setattr(player, 'bad_sources', lambda key, cache=None: set())
    cam = {'play': 'plugin://e/1', 'hash': 'A', 'name': 'Dune.2026.HDCAM.x264', 'height': 720}
    clean = {'play': 'plugin://e/2', 'hash': 'B', 'name': 'Dune.2026.1080p.WEB', 'height': 1080}
    monkeypatch.setattr(sync, 'shared_torrent', lambda key: cam)
    assert player._shared_torrent({'key': 'movie:1'}) is None
    monkeypatch.setattr(sync, 'shared_torrent', lambda key: clean)
    assert player._shared_torrent({'key': 'movie:1'}) == clean


class _Cache(object):
    def __init__(self, data):
        self.data = data

    def get(self, key, max_age=None):
        return self.data

    def put(self, key, value):
        pass


def test_a_source_marked_bad_is_never_taken_again(monkeypatch):
    ranked = [{'path': 'bad', 'height': 1080, 'order': 0}, {'path': 'good', 'height': 720, 'order': 1}]
    monkeypatch.setattr(player, 'bad_sources', lambda key, cache=None: {'bad'})
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: sources.Prefs())
    monkeypatch.setattr(player, 'source_cache', lambda: _Cache({'ranked': ranked}))
    monkeypatch.setattr(player, 'show_pref', lambda info: {})
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)

    class Work(object):
        title = 'Dune'
    found, _, _, cached = player.find_ranked(Work(), 'movie:1')
    assert cached and [c['path'] for c in found] == ['good']
    # Reconnexion après une coupure : la source signalée n'est pas reprise.
    tried = []
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, info, pos, **k: tried.append(
        [c['path'] for c in cands]) or True)
    player.reconnect({'key': 'movie:1', 'source': 'good'}, 120)
    assert tried == [['good']]


def test_a_remembered_link_marked_bad_is_not_relaunched(monkeypatch):
    class Resumes(object):
        def get(self, key):
            return {'last_source': 'bad', 'last_source_info': {'host': 'voe'}}
    monkeypatch.setattr(player, 'resume_store', lambda: Resumes())
    monkeypatch.setattr(downloads, 'local_file', lambda key: None)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: True)
    monkeypatch.setattr(player, 'bad_sources', lambda key, cache=None: {'bad'})
    monkeypatch.setattr(player, '_shared_link', lambda key, pref=None: None)
    assert player._instant_source('movie:1') is None


def test_quality_never_switches_during_a_torrent(monkeypatch):
    monkeypatch.setattr(player, 'source_cache', lambda: (_ for _ in ()).throw(AssertionError('liste lue')))
    monkeypatch.setattr(player, '_still_playing', lambda info: True)
    assert player.switch_quality({'key': 'k', 'torrent': {'hash': 'A'}, 'source': 'x'}, 'down') is False
    assert player.switch_quality({'key': 'k', 'source': 'plugin://plugin.video.elementum/play?x'}, 'down') is False


def test_change_source_keeps_its_gauge_during_the_mid_episode_preparation(monkeypatch):
    home = test_tv_update._Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    assert not player.source_search_shown()
    home.setProperty(player.PREP, 'Dune')
    home.setProperty(player.PREP_BEAT, str(time.time()))
    home.setProperty(player.PREP_TOKEN, 'ep:1:1:2@src%.3f' % time.time())
    assert player.source_search_shown()
    home.setProperty(player.PREP_TOKEN, 'ep:1:1:3@auto%.3f' % time.time())
    assert not player.source_search_shown()
    assert 'source_search_shown()' in _source('player.py').split('def prepare_sources', 1)[1][:2500]


def test_next_season_starts_at_its_first_episode_even_without_episode_1(monkeypatch):
    seasons = {1: [{'episode': n, 'art': {}} for n in range(1, 26)],
               2: [{'episode': n, 'art': {}} for n in range(26, 38)]}
    monkeypatch.setattr(episodes, 'season_items', lambda tmdb, show, season, anime=False: seasons.get(int(season), []))
    monkeypatch.setattr(episodes, 'season_numbers', lambda tmdb, show: [1, 2])
    monkeypatch.setattr(episodes, 'episode_name', lambda item: 'E%d' % item['episode'])
    found = episodes.next_for({'kind': 'episode', 'tmdb': '77', 'show': 'Kaiju', 'season': 1, 'episode': 25,
                               'anime': True})
    assert found and (found['season'], found['episode']) == (2, 26)
    assert '&e=26' in found['url'] or 'e=26' in found['url']


def test_elementum_marker_is_dropped_after_a_short_real_playback():
    assert service.PENDING_WATCHED <= 15
    assert 'session.position > PENDING_WATCHED' in _source('service.py')


def test_debrid_upkeep_runs_once_at_a_time(monkeypatch):
    calls = []
    monkeypatch.setattr(debrid, 'maintain', lambda: calls.append(1))
    assert service._DEBRID_BUSY.acquire(False)
    try:
        service._debrid_upkeep()                 # un entretien tourne déjà : rien
    finally:
        service._DEBRID_BUSY.release()
    service._debrid_upkeep()
    assert calls == [1] and not service._DEBRID_BUSY.locked()


def test_an_update_placed_by_raketa_says_it_finishes_at_the_next_start():
    # Avant : « Tout est déjà appliqué », alors que le service tournait encore en ancienne version.
    code = _source('updater.py')
    block = code.split('service_placed = False', 1)[1]
    assert "service_placed = service_placed or not addon_id.startswith('skin.')" in block
    assert block.index('if service_placed:') < block.index('ask_restart(version, before, reload_skin=placed)')
    assert 'T(32984) % version' in block.split('if service_placed:', 1)[1].split('ask_restart', 1)[0]
