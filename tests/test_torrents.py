# -*- coding: utf-8 -*-
"""Torrents d'Elementum choisis par Raketa Flow (mêmes règles que vStream, faux fichiers écartés,
jamais de liste de choix). python3 -m pytest tests"""
import datetime
import io
import json
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'plugin.video.raketaflow', 'resources', 'lib'))
from test_player_features import _fake_kodi_modules  # noqa: E402
_fake_kodi_modules()

from raketa import setup, sources, torrents  # noqa: E402

AVENGERS = {'kind': 'movie', 'tmdb': '1003596', 'title': 'Avengers : Doomsday', 'year': '2026'}


def _item(name, seeds, tagline_extra='1080p - 1.6 GB', uri=None, provider='[COLOR FFFFDE00]Site[/COLOR]'):
    uri = uri or 'magnet:?xt=urn:btih:%s' % (abs(hash(name)) % 10 ** 12)
    from urllib.parse import quote
    path = 'plugin://plugin.video.elementum/play?doresume=true&tmdb=1003596&type=movie&uri=' + quote(uri, safe='')
    return {'label': name, 'label2': provider, 'path': path, 'is_playable': True,
            'info': {'title': name, 'tagline': '%d / %d - %s' % (seeds, seeds * 2, tagline_extra), 'code': 'h'}}


def _prefs(**kwargs):
    return sources.Prefs(**kwargs)


def test_elementum_list_is_read_with_magnet_health_and_site():
    found = torrents.parse_view({'items': [_item('Film.2026.MULTI.1080p.WEB', 154), {'label': 'vide'}]})
    assert len(found) == 1
    first = found[0]
    assert first['uri'].startswith('magnet:?xt=urn:btih:') and first['seeds'] == 154 and first['peers'] == 308
    assert first['provider'] == 'Site' and first['size'] == '1.6 GB'      # couleurs de Kodi retirées


def test_programs_and_archives_are_never_films():
    assert torrents.bad_file('Avengers Doomsday (2026) 1080p AMZN WEB-DL DDP5 1 H 264-FLUX.exe')
    assert torrents.bad_file('Avengers Doomsday 2026 1080p WEB FLUX exe')   # sans le point
    assert torrents.bad_file('Film.2026.1080p.rar') and torrents.bad_file('Film 2026 [setup].msi')
    assert not torrents.bad_file('The Bat 2026 MULTI 1080p WEB')          # « bat » est un mot ordinaire
    assert not torrents.bad_file('Film.2026.MULTI.1080p.WEB.x264.mkv')
    assert not torrents.bad_file('The.Bat.2026.MULTI.1080p.WEB')
    assert not torrents.bad_file('[www.Torrenting.com] - Film.2026.1080p.WEB')
    assert not torrents.is_video_path('http://127.0.0.1:65220/files/Film/Film.2026.1080p-FLUX.exe')
    assert torrents.is_video_path('http://127.0.0.1:65220/files/Film/Film.2026.MULTI.1080p.mkv')
    assert torrents.is_video_path('http://127.0.0.1:65220/files/Film.2026.1080p')   # pas d'extension
    assert torrents.is_video_path('http://127.0.0.1:65220/files/Film.2026.FRENCH')  # pas une extension connue
    assert not torrents.is_video_path('http://127.0.0.1:65220/files/Film%20Doomsday.ZIP')


def test_ranking_follows_the_vstream_rules():
    found = torrents.parse_view({'items': [
        _item('Avengers Doomsday (2026) 1080p AMZN WEB-DL DDP5 1 H 264-FLUX.exe', 900),   # faux
        _item('Avengers.Doomsday.2026.1080p.WEB.H264-GRP', 500),                          # VO
        _item('Avengers.Doomsday.2026.VOSTFR.720p.WEB', 80),
        _item('Avengers.Doomsday.2026.MULTI.1080p.WEB.x264', 40),
        _item('Avengers.Doomsday.2026.HDCAM.TRUEFRENCH', 2000),                           # CAM
        _item('Avengers.Endgame.2019.MULTI.1080p', 3000),                                 # autre film
        _item('Avengers.Doomsday.2026.MULTI.720p', 0, uri='magnet:?xt=urn:btih:mort'),    # mort
    ]})
    ranked, rejected, fakes = torrents.rank(found, _prefs(lang_order=0, min_quality=2), AVENGERS)
    names = [c['name'] for c in ranked]
    assert names == ['Avengers.Doomsday.2026.MULTI.1080p.WEB.x264', 'Avengers.Doomsday.2026.VOSTFR.720p.WEB',
                     'Avengers.Doomsday.2026.1080p.WEB.H264-GRP']                    # MULTI, VOSTFR, puis VO
    assert fakes == 1 and rejected == 4
    ranked, _, _ = torrents.rank(found, _prefs(lang_order=0, quality_first=True), AVENGERS)
    assert ranked[0]['height'] == 1080 and ranked[-1]['height'] == 720             # la qualité d'abord


def test_more_shared_torrent_wins_when_rules_are_equal():
    found = torrents.parse_view({'items': [_item('Film.2026.MULTI.1080p.A', 2), _item('Film.2026.MULTI.1080p.B', 60),
                                           _item('Film.2026.MULTI.1080p.C', 15)]})
    ranked, _, _ = torrents.rank(found, _prefs(), {'kind': 'movie', 'title': 'Film', 'year': '2026'})
    assert [c['seeds'] for c in ranked] == [60, 15, 2]                # presque pas partagé : en dernier


def test_other_episodes_and_seasons_are_left_out():
    info = {'kind': 'episode', 'tmdb': '70523', 'show': 'Dark', 'title': 'Dark S02E05', 'season': 2, 'episode': 5}
    found = torrents.parse_view({'items': [_item('Dark.S02E06.MULTI.1080p', 50), _item('Dark.S02E05.MULTI.1080p', 50),
                                           _item('Dark.S01.MULTI.1080p', 50), _item('Dark.S02.COMPLETE.MULTI.1080p', 50),
                                           _item('Dark 2x05 VOSTFR 720p', 50)]})
    ranked, rejected, _ = torrents.rank(found, _prefs(), info)
    assert [c['name'] for c in ranked] == ['Dark.S02E05.MULTI.1080p', 'Dark.S02.COMPLETE.MULTI.1080p',
                                           'Dark 2x05 VOSTFR 720p']
    assert rejected == 2


def test_a_film_not_out_yet_is_not_searched():
    today = datetime.date(2026, 12, 14)
    assert torrents.not_released({'kind': 'movie', 'released': '2026-12-18'}, today)       # Avengers : Doomsday
    assert not torrents.not_released({'kind': 'movie', 'released': '2026-11-01'}, today)
    assert not torrents.not_released({'kind': 'movie', 'released': ''}, today)              # inconnue : on cherche
    assert not torrents.not_released({'kind': 'episode', 'released': '2027-01-01'}, today)


def test_play_addresses_never_open_a_choice():
    cand = torrents.parse_view({'items': [_item('Film.2026.MULTI.1080p', 10, uri='magnet:?xt=urn:btih:abc&dn=Film')]})[0]
    url = torrents.play_url(cand, AVENGERS)
    assert url.startswith('plugin://plugin.video.elementum/play?')
    params = dict(p.split('=', 1) for p in url.split('?', 1)[1].split('&'))
    assert params['doresume'] == 'never' and params['skip_file_dialog'] == 'true'      # ni reprise ni fichiers
    assert params['tmdb'] == '1003596' and params['type'] == 'movie'
    assert 'magnet%3A%3Fxt%3Durn%3Abtih%3Aabc%26dn%3DFilm' in url
    # Sans liste (ancien Elementum) : la route « /play » choisit toujours seule.
    assert torrents.direct_url(AVENGERS) == 'plugin://plugin.video.elementum/movie/1003596/play?doresume=never'
    episode = torrents.direct_url({'kind': 'episode', 'tmdb': '70523', 'season': 2, 'episode': 5})
    assert episode.endswith('/show/70523/season/2/episode/5/play?doresume=never')
    assert 'library' not in torrents.direct_url(AVENGERS)
    assert torrents.links_path(AVENGERS) == '/movie/1003596/links'


def test_list_mode_needs_elementum_0_1_115():
    assert torrents.has_list_mode('0.1.120') and torrents.has_list_mode('0.1.115')
    assert not torrents.has_list_mode('0.1.114') and not torrents.has_list_mode('')


class _Response(object):
    def __init__(self, data):
        self.body = io.BytesIO(json.dumps(data).encode('utf-8'))

    def read(self):
        return self.body.read()

    def close(self):
        pass


def test_fetch_reads_the_list_and_can_be_stopped():
    asked = []

    def opener(request, timeout):
        asked.append((request.get_full_url(), request.get_header('User-agent')))
        return _Response({'items': [_item('Film.2026.MULTI.1080p', 10)]})

    found = torrents.fetch(AVENGERS, opener=opener)
    assert len(found) == 1 and asked[0][0] == 'http://127.0.0.1:65220/movie/1003596/links?list=1'
    assert 'elementum' not in asked[0][1].lower()          # vu comme un client web : réponse en liste

    def slow(request, timeout):
        import time
        time.sleep(1.5)
        return _Response({'items': []})

    assert torrents.fetch(AVENGERS, opener=slow, should_stop=lambda: True) == 'stop'

    def broken(request, timeout):
        raise IOError('refused')

    assert torrents.fetch(AVENGERS, opener=broken) is None      # Elementum absent : None


def test_burst_block_keeps_the_user_words():
    assert setup.burst_block('') == ', '.join(torrents.BURST_BLOCK)
    merged = setup.burst_block('hindi, EXE')
    assert merged.startswith('hindi, EXE') and merged.count('exe') + merged.count('EXE') == 1
    assert setup.burst_block(merged) == merged                       # déjà à jour : rien ne change


def test_elementum_list_items_play_through_raketa():
    # « Mes listes » (Trakt servi par Elementum) : un clic suit les règles de Raketa Flow,
    # jamais la liste de sources d'Elementum (adresses « …/links/… »).
    from raketa import catalog
    from urllib.parse import parse_qsl, urlsplit

    def query(path):
        return dict(parse_qsl(urlsplit(path).query))

    film = catalog.convert({'label': 'Dune: Part Two', 'title': 'Dune: Part Two', 'year': 2024, 'folder': False,
                            'path': 'plugin://plugin.video.elementum/movie/693134/links/Dune%3A%20Part%20Two%20%282024%29',
                            'art': {'poster': 'p.jpg'}}, widget=True)
    assert film['kind'] == 'movie' and query(film['path']) == {
        'a': 'play', 'k': 'movie', 'id': '693134', 't': 'Dune: Part Two', 'y': '2024'}
    episode = catalog.convert({'label': 'S02E05 Le Retour', 'title': 'Le Retour', 'showtitle': 'Arcane',
                               'folder': False, 'art': {},
                               'path': 'plugin://plugin.video.elementum/show/94605/season/2/episode/5/play/Arcane%20S02E05'})
    assert episode['kind'] == 'episode' and query(episode['path']) == {
        'a': 'play', 'k': 'episode', 'id': '94605', 't': 'Arcane', 's': '2', 'e': '5'}
    show = catalog.convert({'label': 'Arcane', 'title': 'Arcane', 'folder': True, 'art': {'fanart': 'f.jpg'},
                            'path': 'plugin://plugin.video.elementum/show/94605/seasons'})
    assert show['kind'] == 'show' and query(show['path'])['a'] == 'browse'
    assert 'showSeriesSaison' in query(show['path'])['u'] and 'tv%2F94605' in query(show['path'])['u']
    more = catalog.convert({'label': 'Page suivante', 'folder': True, 'art': {},
                            'path': 'plugin://plugin.video.elementum/movies/trakt/watchlist?page=2'})
    assert more['kind'] == 'next'
    assert catalog.convert({'label': 'Réglages', 'folder': False, 'art': {},
                            'path': 'plugin://plugin.video.elementum/setviewmode/movies'}) is None


def test_mylist_rows_are_read_by_raketa():
    here = os.path.dirname(os.path.abspath(__file__))
    with io.open(os.path.join(here, '..', 'skin.raketaflow', '1080i', 'Includes_Sections.xml'), encoding='utf-8') as f:
        xml = f.read()
    assert '"plugin://plugin.video.elementum/' not in xml           # plus aucune rangée lue par Elementum
    assert 'a=browse&amp;w=1&amp;u=plugin%3A%2F%2Fplugin.video.elementum%2Fmovies%2Ftrakt%2Fwatchlist' in xml
