# -*- coding: utf-8 -*-
"""Kodi 21 quitte net (« two concurrent busydialogs ») si une lecture est lancée pendant qu'il attend
encore la réponse d'une extension (vStream qui résout un hébergeur lent, YouTube pour une
bande-annonce). Raketa Flow attend qu'il soit libre.  python3 -m pytest tests"""
import os
import sys

import pytest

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
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, '_offline', lambda: False)
    monkeypatch.setattr(player, 'T', lambda n: _Text('texte'))
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, '_wait_for_start', lambda *a, **k: False)
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a, **k: None)
    monkeypatch.setattr(player.hoststats, 'wait_for', lambda *a, **k: 1)
    monkeypatch.setattr(player.kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(player.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'new_launch', lambda: None)
    monkeypatch.setattr(player.kodi, 'HOME', type('H', (), {'setProperty': lambda *a: None,
                                                          'getProperty': lambda *a: '',
                                                          'clearProperty': lambda *a: None})())
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {'isPlaying': lambda s: False,
                                                                     'isPlayingVideo': lambda s: False})())
    free = iter([True, False, False])
    monkeypatch.setattr(player.kodi, 'wait_free', lambda *a, **k: next(free))
    cands = [{'path': 'plugin://vstream/a', 'host': 'a'}, {'path': 'plugin://vstream/b', 'host': 'b'},
             {'path': 'plugin://vstream/c', 'host': 'c'}]
    report = {}
    assert player.play_candidates(None, cands, {'title': 'T', 'key': ''}, report=report) is False
    assert _Watcher.plays == ['plugin://vstream/a']      # b et c jamais lancés par-dessus
    assert report.get('stuck') and not report.get('cancelled')
    waits = []
    monkeypatch.setattr(player.kodi, 'wait_free', lambda limit, *a, **k: waits.append(limit) or True)
    _Watcher.plays = []
    player.play_candidates(None, cands, {'title': 'T', 'key': ''})
    assert len(_Watcher.plays) == 3 and waits == [45, 45, 45]     # chaque essai a sa propre attente


def test_back_or_busy_kodi_after_the_tries_opens_nothing_else(monkeypatch):
    seen = []
    monkeypatch.setattr(player, 'clear_loading', lambda: None)
    monkeypatch.setattr(player, '_all_failed', lambda *a: seen.append('failed'))
    monkeypatch.setattr(player.kodi, 'notify', lambda text, **k: seen.append(text))
    monkeypatch.setattr(player, 'T', lambda n: 'T%d' % n)
    player._after_all_tried(None, [], {'key': 'k'}, 0, {'cancelled': True})
    assert seen == []                                   # Retour : ni Elementum ni liste de choix
    player._after_all_tried(None, [], {'key': 'k'}, 0, {'stuck': True})
    assert seen == ['T33418']                           # sources gardées, on le dit
    player._after_all_tried(None, [], {'key': 'k'}, 0, {})
    assert seen[-1] == 'failed'


def test_tiles_that_are_not_titles_never_make_kodi_wait():
    # « Tout lire », Explorer, plateformes, chaînes… : le clic par défaut de Kodi est un PlayMedia,
    # qui attend l'extension ; Retour pendant ce temps le figeait jusqu'à 5 s.
    import xml.etree.ElementTree as ET
    path = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'Includes_Sections.xml')
    rows = [c for c in ET.parse(path).getroot().iter('control')
            if (c.find('content') is not None and (c.find('content').text or '').startswith('$VAR['))]
    assert len(rows) == 17                                   # 16 rangées et la grille tactile
    for row in rows:
        run = [o for o in row.findall('onclick') if (o.text or '') == 'RunPlugin($ESCINFO[ListItem.FolderPath])']
        assert len(run) == 1, row.get('id')
        condition = run[0].get('condition')
        assert '!String.IsEqual(ListItem.Property(IsPlayable),true)' in condition
        assert 'String.StartsWith(ListItem.FolderPath,plugin://plugin.video.raketaflow/)' in condition


def test_an_empty_list_takes_the_loading_screen_away(monkeypatch):
    from raketa import lists
    done = []

    class _Empty(object):
        def items(self, name):
            return []
    monkeypatch.setattr(lists, 'lists', lambda: _Empty())
    monkeypatch.setattr(player, 'drop_click', lambda: done.append('écran'))
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: done.append('message'))
    monkeypatch.setattr(kodi, 'T', lambda n: str(n))
    lists.play_all('Soirée')
    assert done == ['écran', 'message']


@pytest.mark.parametrize('heading, closed', [('16026', True), ('Captcha', False)])
def test_the_failure_of_the_video_left_does_not_hold_the_next_one(monkeypatch, heading, closed):
    """« Échec de lecture » par-dessus le « Patiente… » de Kodi : le titre suivant attendait 45 s, puis renonçait."""
    clock, box = [1000.0], {'open': True}
    monkeypatch.setattr(kodi.time, 'time', lambda: clock[0])
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor(clock))
    monkeypatch.setattr(kodi.xbmc, 'getCondVisibility', lambda cond: box['open'])
    monkeypatch.setattr(kodi.xbmc, 'getInfoLabel', lambda label: heading, raising=False)
    monkeypatch.setattr(kodi.xbmc, 'getLocalizedString', str, raising=False)
    monkeypatch.setattr(kodi.xbmc, 'executebuiltin', lambda command, *a: box.update(
        open=box['open'] and command != 'Dialog.Close(okdialog,true)'), raising=False)
    assert kodi.wait_free(5) is closed
    assert (clock[0] - 1000.0 < 1) is closed
