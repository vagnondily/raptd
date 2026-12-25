# -*- coding: utf-8 -*-
"""Elementum suit les règles de Raketa Flow et ses lectures gardent l'épisode suivant.
python3 -m pytest tests"""
import json
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'plugin.video.raketaflow', 'resources', 'lib'))
from test_player_features import _fake_kodi_modules  # noqa: E402
_fake_kodi_modules()


class _QuietPlayer(object):
    """xbmc.Player factice que player.py peut dériver : rien ne joue."""

    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


if not isinstance(sys.modules['xbmc'].__dict__.get('Player'), type):
    sys.modules['xbmc'].Player = _QuietPlayer
from raketa import player, setup, suggest  # noqa: E402


def _settings(monkeypatch, values):
    monkeypatch.setattr(setup.kodi, 'setting', lambda key, default='': values.get(key, default))
    monkeypatch.setattr(setup.kodi, 'setting_int', lambda key, default=0: int(values.get(key, default)))
    monkeypatch.setattr(setup.kodi, 'setting_bool',
                        lambda key, default=False: values[key] == 'true' if key in values else default)


def test_rules_follow_raketa_settings(monkeypatch):
    _settings(monkeypatch, {'lang_order': '1', 'max_quality': '2', 'min_quality': '2', 'allow_lower': 'false',
                            'priority': '0'})
    rules = setup.elementum_rules()
    elementum, burst = rules[setup.ELEMENTUM], rules[setup.BURST]
    assert elementum['choose_stream_auto_show'] == 'true' and elementum['silent_stream_start'] == 'true'
    assert elementum['smart_episode_choose'] == 'false'        # la carte « À suivre » de Raketa s'en charge
    assert burst['language_priority'] == 'fr'                  # VF d'abord
    assert burst['filter_4k'] == burst['filter_2k'] == 'false'  # 1080p au plus
    assert burst['filter_480p'] == 'false' and burst['filter_720p'] == 'true'
    assert burst['filter_cam'] == burst['filter_telesync'] == 'false'   # pas de CAM
    _settings(monkeypatch, {'lang_order': '0', 'max_quality': '3', 'priority': '1', 'block_cam': 'false'})
    rules = setup.elementum_rules()
    assert rules[setup.BURST]['language_priority'] == 'fr,en'  # MULTI : français puis anglais
    assert rules[setup.BURST]['filter_1080p'] == 'false'       # 720p pour économiser la connexion
    assert rules[setup.ELEMENTUM]['resolution_preference_movies'] == '1'
    assert rules[setup.ELEMENTUM]['sorting_mode_shows'] == '1'   # la qualité d'abord
    assert rules[setup.BURST]['filter_cam'] == 'true'


def test_rules_only_rewrite_what_changed(monkeypatch):
    _settings(monkeypatch, {})
    stored = {setup.ELEMENTUM: {}, setup.BURST: {}}
    writes = []

    class Addon(object):
        def __init__(self, addon_id):
            self.id = addon_id

        def getSetting(self, key):
            return stored[self.id].get(key, '')

        def setSetting(self, key, value):
            writes.append(key)
            stored[self.id][key] = value

    monkeypatch.setattr(setup.xbmcaddon, 'Addon', Addon, raising=False)
    monkeypatch.setattr(setup.kodi, 'has_addon', lambda addon_id: True)
    monkeypatch.setattr(setup.kodi, 'addon_enabled', lambda addon_id: True)
    monkeypatch.setattr(setup.kodi, 'log', lambda *a, **k: None)
    first = setup.apply_elementum_rules()
    assert first == len(writes) > 10
    assert setup.apply_elementum_rules() == 0                  # rien n'a changé : Elementum pas dérangé


def test_torrents_are_searched_with_burst_since_elementum_0_1_122(monkeypatch):
    """« Automatique » d'Elementum ne passe plus par Burst : une question à l'écran, puis une recherche
    sans les réglages de Raketa Flow. Burst est redemandé ; un choix fait à la main est gardé."""
    present = {setup.BURST: True}
    monkeypatch.setattr(setup.kodi, 'has_addon', lambda addon_id: present.get(addon_id, False))
    monkeypatch.setattr(setup.kodi, 'addon_enabled', lambda addon_id: present.get(addon_id, False))
    assert setup.search_with_burst('0') == '2'
    assert setup.search_with_burst('2') == '2'
    assert setup.search_with_burst('1') == '1' and setup.search_with_burst('3') == '3'   # choisi à la main
    assert setup.search_with_burst('') == ''                   # Elementum d'avant la 0.1.120 : rien à écrire
    present.clear()                                            # Burst retiré : la recherche d'Elementum
    assert setup.search_with_burst('2') == '0' and setup.search_with_burst('0') == '0'
    _settings(monkeypatch, {})
    assert setup.elementum_rules()[setup.ELEMENTUM]['providers_source'] is setup.search_with_burst


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


def test_elementum_restart_keeps_the_raketa_title(monkeypatch):
    home = _Home()
    monkeypatch.setattr(player.kodi, 'HOME', home)
    info = {'kind': 'episode', 'tmdb': '1399', 'title': 'Dark S01E01', 'season': 1, 'episode': 1}
    player.remember_elementum(info, now=1000)
    served = 'http://127.0.0.1:65220/files/Dark.S01E01.MULTI.1080p.mkv'
    assert player.elementum_playing('http://example.com/film.mp4', now=1010) == ''   # pas Elementum
    assert player.elementum_playing(served, now=2000) == ''           # plus de 15 minutes : oublié
    player.remember_elementum(info, now=1000)
    raw = player.elementum_playing(served, now=1100)
    assert json.loads(raw)['tmdb'] == '1399' and json.loads(raw)['source'] == 'elementum'
    assert player.elementum_playing(served, now=1101) == ''           # repris une seule fois


def test_playback_from_elementum_menus_is_recognised(monkeypatch):
    monkeypatch.setattr(player, 'T', lambda key: 'S%d · É%d')
    found = []
    info = player.info_from_tag('episode', 'Dark', 'Secrets', 1, 2, 2017, '1170000',
                                find_show=lambda name, year: found.append(name) or 70523)
    assert found == ['Dark'] and info['tmdb'] == '70523'        # la série, pas l'épisode
    assert info['kind'] == 'episode' and info['season'] == 1 and info['episode'] == 2
    movie = player.info_from_tag('movie', '', 'Dune', None, None, 2021, '438631')
    assert movie['tmdb'] == '438631' and movie['kind'] == 'movie'
    assert player.info_from_tag('episode', 'Dark', 'x', 1, 2, 2017, '', find_show=lambda n, y: None) is None
    assert player.info_from_tag('video', '', 'Clip', None, None, 0, '') is None


def test_show_is_found_by_exact_name():
    results = [{'kind': 'movie', 'title': 'Dark', 'tmdb': 1}, {'kind': 'show', 'title': 'Dark Matter', 'tmdb': 2},
               {'kind': 'show', 'title': 'Dark', 'tmdb': 3, 'year': '2017'}]
    assert suggest.pick_show(results, 'dark') == 3
    assert suggest.pick_show(results, 'Inconnue') == 2         # sinon la plus populaire
    assert suggest.pick_show([], 'Dark') is None


def test_next_episode_goes_through_elementum_when_vstream_has_nothing(monkeypatch):
    monkeypatch.setattr(player, 'elementum_url', lambda info: 'plugin://plugin.video.elementum/x')
    monkeypatch.setattr(player.kodi, 'setting_int', lambda key, default=0: 2)    # « Jamais » en repli
    assert player.elementum_for_next({'source': 'elementum'}, {})                # mais la série vient d'Elementum
    assert not player.elementum_for_next({'source': 'https://uqload.example/x'}, {})
    monkeypatch.setattr(player.kodi, 'setting_int', lambda key, default=0: 0)    # automatique
    assert player.elementum_for_next({'source': 'https://uqload.example/x'}, {})


def test_profile_rows_reload_only_once_the_picker_is_gone(monkeypatch):
    from raketa import profiles
    import xbmc
    import xbmcgui
    home = _Home()
    home.props['raketa.r1.path'] = 'ancienne'
    from raketa import kodi
    monkeypatch.setattr(kodi, 'HOME', home)
    dialogs = [10100, 10100, profiles.NO_DIALOG]       # « Qui regarde ? » encore devant, puis parti
    focused = []

    def builtin(command):
        focused.append(command)
        if dialogs[0] == profiles.NO_DIALOG:
            home.setProperty('raketa.r1.path', 'plugin://plugin.video.raketaflow/?a=continue')

    class Monitor(object):
        def abortRequested(self):
            return False

        def waitForAbort(self, seconds):
            if len(dialogs) > 1:
                dialogs.pop(0)

    monkeypatch.setattr(xbmc, 'Monitor', Monitor, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', builtin, raising=False)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda condition: False, raising=False)
    monkeypatch.setattr(xbmcgui, 'getCurrentWindowId', lambda: 10000, raising=False)
    monkeypatch.setattr(xbmcgui, 'getCurrentWindowDialogId', lambda: dialogs[0], raising=False)
    assert profiles.reload_home()
    assert focused == ['SetFocus(9099)']            # pas envoyé tant que la fenêtre était devant
    assert home.getProperty('raketa.r1.path').endswith('a=continue')
