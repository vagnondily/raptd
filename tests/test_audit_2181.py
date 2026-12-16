# -*- coding: utf-8 -*-
"""Tests 2.18.1 (sans Kodi) : défauts trouvés en relisant la 2.18.0.
python3 -m pytest tests"""
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
from raketa import debrid, downloads, listing, titlepage, vstream  # noqa: E402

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
