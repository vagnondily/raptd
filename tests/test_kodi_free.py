# -*- coding: utf-8 -*-
"""Kodi 21 quitte net (« two concurrent busydialogs ») si une lecture est lancée pendant qu'il attend
encore la réponse d'une extension (vStream qui résout un hébergeur lent, YouTube pour une
bande-annonce). Raketa Flow attend qu'il soit libre.  python3 -m pytest tests"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import test_sound_and_startup  # noqa: E402,F401  (lecteur de remplacement)
from raketa import kodi, player  # noqa: E402

PLAYER_STUB = test_sound_and_startup


class _Monitor(object):
    def __init__(self, clock):
        self.clock = clock

    def waitForAbort(self, seconds):
        self.clock[0] += seconds
        return False


def _clock(monkeypatch, busy_for):
    """Kodi « occupé » pendant busy_for secondes (horloge simulée)."""
    clock = [1000.0]
    start = clock[0]
    monkeypatch.setattr(kodi.time, 'time', lambda: clock[0])
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor(clock))
    monkeypatch.setattr(kodi.xbmc, 'getCondVisibility',
                        lambda cond: 'busydialog' in cond and clock[0] - start < busy_for)
    return clock


def test_waits_until_kodi_is_free(monkeypatch):
    clock = _clock(monkeypatch, busy_for=3)
    assert kodi.wait_free(10) is True
    assert 3 <= clock[0] - 1000.0 < 4


def test_gives_up_when_kodi_stays_busy(monkeypatch):
    clock = _clock(monkeypatch, busy_for=999)
    assert kodi.wait_free(5) is False
    assert clock[0] - 1000.0 >= 5


def test_stops_waiting_when_asked(monkeypatch):
    _clock(monkeypatch, busy_for=999)
    assert kodi.wait_free(60, should_stop=lambda: True) is False


class _Text(str):
    def __mod__(self, values):
        return str(self)


class _Dialog(object):
    def create(self, *a):
        pass

    def update(self, *a):
        pass

    def iscanceled(self):
        return False

    def close(self):
        pass


class _Watcher(object):
    plays = []

    def __init__(self):
        self.started = self.error = self.begun = False

    def play(self, path, item):
        _Watcher.plays.append(path)


def test_next_source_is_never_started_while_kodi_still_waits(monkeypatch):
    """Le 1er hébergeur ne répond pas (Kodi attend encore vStream) : la source suivante n'est pas
    lancée par-dessus, sinon Kodi quitte."""
    _Watcher.plays = []
    monkeypatch.setattr(player.xbmcgui, 'DialogProgress', _Dialog)
    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda *a, **k: None)
    monkeypatch.setattr(player, 'clear_loading', lambda: None)
    monkeypatch.setattr(player, 'T', lambda n: _Text('texte'))
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, '_wait_for_start', lambda *a, **k: False)
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a, **k: None)
    monkeypatch.setattr(player.hoststats, 'wait_for', lambda *a, **k: 1)
    monkeypatch.setattr(player.kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(player.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player.kodi, 'HOME', type('H', (), {'setProperty': lambda *a: None,
                                                          'clearProperty': lambda *a: None})())
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {'isPlaying': lambda s: False,
                                                                     'isPlayingVideo': lambda s: False})())
    free = iter([True, False, False])
    monkeypatch.setattr(player.kodi, 'wait_free', lambda *a, **k: next(free))
    cands = [{'path': 'plugin://vstream/a', 'host': 'a'}, {'path': 'plugin://vstream/b', 'host': 'b'},
             {'path': 'plugin://vstream/c', 'host': 'c'}]
    assert player.play_candidates(None, cands, {'title': 'T', 'key': ''}) is False
    assert _Watcher.plays == ['plugin://vstream/a']      # b et c jamais lancés par-dessus
