# -*- coding: utf-8 -*-
"""Réglages écrits pendant que la fenêtre des réglages de Raketa Flow est ouverte (relier une box,
compte premium… lancés depuis les réglages). Kodi les donne alors seulement à cette fenêtre : la
box ne les relisait pas (« Cette box n'est pas reliée » juste après la connexion GitHub).
python3 -m pytest tests"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import kodi  # noqa: E402


class Kodi(object):
    """Réglages sur le disque, et ceux de la fenêtre des réglages tant qu'elle est ouverte."""

    def __init__(self):
        self.disk = {'sync_token': '', 'iptv_url1': 'old'}
        self.window = None                 # copie de la fenêtre des réglages quand elle est ouverte

    def open_settings(self):
        self.window = dict(self.disk)

    def close_settings(self, save):
        if save:
            self.disk.update(self.window)  # OK ou Retour : la fenêtre écrit sa copie entière
        self.window = None

    def addon(self, _id=None):
        box = self

        class Addon(object):
            def getSetting(self, key):
                return box.disk.get(key, '')

            def setSetting(self, key, value):
                if box.window is not None:  # comme Kodi 21 : seulement dans la fenêtre ouverte
                    box.window[key] = value
                else:
                    box.disk[key] = value
        return Addon()


def _setup(tmp_path, monkeypatch):
    box = Kodi()
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(kodi, '_WRITTEN', {})
    monkeypatch.setattr(kodi, '_closed_since', [None])
    monkeypatch.setattr(kodi.xbmcaddon, 'Addon', box.addon, raising=False)
    monkeypatch.setattr(kodi, 'settings_window_open', lambda: box.window is not None)
    monkeypatch.setattr(kodi, 'ADDON', box.addon())
    return box


def test_a_value_written_from_the_settings_window_is_read_back_at_once(tmp_path, monkeypatch):
    box = _setup(tmp_path, monkeypatch)
    box.open_settings()
    kodi.set_setting('sync_token', 'gho_x')
    assert box.disk['sync_token'] == ''                 # Kodi ne l'a pas encore écrit
    assert kodi.get_setting('sync_token') == 'gho_x'    # mais Raketa Flow le relit tout de suite
    assert kodi.setting('sync_token') == 'gho_x'
    assert os.path.exists(os.path.join(str(tmp_path), kodi.PENDING))


def test_cancelled_settings_window_does_not_lose_it(tmp_path, monkeypatch):
    box = _setup(tmp_path, monkeypatch)
    box.open_settings()
    kodi.set_setting('sync_token', 'gho_x')
    box.close_settings(save=False)                      # Annuler
    assert kodi.apply_pending(now=100) is False         # on laisse 2 s à la fenêtre pour écrire
    assert kodi.apply_pending(now=103) is True
    assert box.disk['sync_token'] == 'gho_x'
    assert not os.path.exists(os.path.join(str(tmp_path), kodi.PENDING))


def test_saved_settings_window_is_left_alone(tmp_path, monkeypatch):
    box = _setup(tmp_path, monkeypatch)
    box.open_settings()
    kodi.set_setting('sync_token', 'gho_x')
    box.close_settings(save=True)                       # OK ou Retour
    kodi.apply_pending(now=100)
    assert kodi.apply_pending(now=103) is False
    assert box.disk['sync_token'] == 'gho_x'


def test_a_value_then_changed_by_hand_is_kept(tmp_path, monkeypatch):
    box = _setup(tmp_path, monkeypatch)
    box.open_settings()
    kodi.set_setting('iptv_url1', 'http://new')
    box.window['iptv_url1'] = 'http://mine'             # retouché à la main dans la fenêtre
    box.close_settings(save=True)
    kodi.apply_pending(now=100)
    kodi.apply_pending(now=103)
    assert box.disk['iptv_url1'] == 'http://mine'


def test_nothing_is_applied_while_the_window_is_still_open(tmp_path, monkeypatch):
    box = _setup(tmp_path, monkeypatch)
    box.open_settings()
    kodi.set_setting('sync_token', 'gho_x')
    assert kodi.apply_pending(now=100) is False
    assert kodi.apply_pending(now=200) is False
    assert json.load(open(os.path.join(str(tmp_path), kodi.PENDING)))['sync_token'] == {'old': '', 'new': 'gho_x'}


def test_settings_written_outside_the_window_go_straight_to_disk(tmp_path, monkeypatch):
    box = _setup(tmp_path, monkeypatch)
    kodi.set_setting('sync_token', 'gho_y')
    assert box.disk['sync_token'] == 'gho_y' and kodi.get_setting('sync_token') == 'gho_y'
    assert not os.path.exists(os.path.join(str(tmp_path), kodi.PENDING))
