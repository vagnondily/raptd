# -*- coding: utf-8 -*-
"""Audit de la 2.20.0 (TV LG) : corrections de la 2.20.1 qui n'ont pas leur place ailleurs.
python3 -m pytest tests"""
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import iptv, kodi, partners, perf  # noqa: E402


def _manifest():
    with open(os.path.join(ROOT, 'partners.json'), encoding='utf-8') as handle:
        return json.load(handle)


def test_every_way_of_asking_for_ffmpeg_direct_is_dropped_on_lg():
    extras = ['#KODIPROP:inputstreamclass=inputstream.ffmpegdirect',      # ancien nom (Kodi 17)
              '#KODIPROP:inputstreamaddon=inputstream.ffmpegdirect',
              '#KODIPROP:inputstream=inputstream.ffmpegdirect',
              '#KODIPROP:inputstream.ffmpegdirect.is_realtime_stream=true',
              '#KODIPROP:inputstream=inputstream.adaptive']
    kept = iptv.drop_missing_modules(extras, ['inputstream.ffmpegdirect'])
    assert kept == extras[3:]


def test_tmdb_helper_is_not_offered_on_lg_tvs():
    entry = [a for a in _manifest()['addons'] if a['id'] == 'plugin.video.themoviedb.helper'][0]
    assert entry.get('when') == 'not_webos'
    assert not partners.fits_device(entry, 'fr', True) and partners.fits_device(entry, 'fr', False)
    with open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'partners.json'), encoding='utf-8') as handle:
        assert json.load(handle) == _manifest()                       # les deux copies restent pareilles


def test_the_elementum_trakt_login_is_hidden_on_lg_until_elementum_works():
    # 2.21.0 : sur TV LG, visible seulement une fois Elementum vérifié sur la TV (lgtorrent.py)
    with open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'settings.xml'), encoding='utf-8') as handle:
        text = handle.read()
    line = [l for l in text.splitlines() if 'a=trakt_auth)' in l][0]
    assert 'visible="!System.Platform.WebOS | String.IsEqual(Window(Home).Property(raketa.lg.torrents),ok)"' in line


def test_an_addon_is_installed_with_its_repository(monkeypatch):
    calls = []
    data = {'repositories': [{'id': 'repository.elementumorg'}],
            'addons': [{'id': 'plugin.video.elementum', 'repo': 'repository.elementumorg'}]}
    monkeypatch.setattr(partners, 'manifest', lambda: data)
    monkeypatch.setattr(partners, 'installed', lambda addon_id: False)
    monkeypatch.setattr(partners, 'install_repo', lambda repo: calls.append(('repo', repo['id'])) or True)
    monkeypatch.setattr(partners, 'refresh_available', lambda ids, timeout=0: calls.append(('refresh', ids)))
    monkeypatch.setattr(partners, 'install_addon', lambda addon_id, **k: calls.append(('addon', addon_id)) or True)
    assert partners.install_with_repo('plugin.video.elementum')
    assert calls == [('repo', 'repository.elementumorg'), ('refresh', ['plugin.video.elementum']),
                     ('addon', 'plugin.video.elementum')]


def test_tmdb_helper_gets_no_elementum_player_without_elementum(monkeypatch, tmp_path):
    folder = tmp_path / 'players'
    folder.mkdir()
    (folder / 'raketa_elementum.json').write_text('{}')               # laissé par une ancienne version
    settings = {}

    class _Helper(object):
        def __init__(self, *a):
            pass

        def setSetting(self, key, value):
            settings[key] = value
    monkeypatch.setattr(partners.xbmcvfs, 'translatePath', lambda path: str(folder) + '/', raising=False)
    monkeypatch.setattr(partners.xbmcaddon, 'Addon', _Helper, raising=False)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: addon_id == partners.TMDBH)
    assert partners.tmdbhelper_players()
    assert sorted(os.listdir(str(folder))) == ['raketa_vstream.json']
    assert settings['default_player_movies'] == 'raketa_vstream.json play_movie'


def test_the_box_profile_also_sets_the_trailer(monkeypatch):
    written = {}
    monkeypatch.setattr(kodi, 'set_setting', lambda key, value, **k: written.__setitem__(key, value))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(perf, 'ram_mb', lambda: 1024)
    monkeypatch.setattr(perf, 'apply_images', lambda: None)
    monkeypatch.setattr(perf, 'apply_tv', lambda: None)
    perf.apply_box_profile(False)
    assert written['trailer_search'] == '2'
    perf.apply_box_profile(True)
    assert written['trailer_search'] == '0'
