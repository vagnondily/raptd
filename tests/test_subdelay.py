# -*- coding: utf-8 -*-
"""Tests 2.14.5 (sans Kodi) : décalage des sous-titres pendant l'intro d'un épisode.
python3 -m pytest tests"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import test_osd  # noqa: E402  (modules xbmc* factices et aides du bouton « Passer l'intro »)
from raketa import kodi, nextup, service, tracks  # noqa: E402


def _windows(monkeypatch, opened):
    """getCondVisibility factice : vrai seulement pour les fenêtres listées dans `opened`."""
    def visible(condition):
        if condition == service.REMOTE_DIALOGS:
            return 'remote' in opened
        if condition == 'Window.IsActive(seekbar)':
            return 'seekbar' in opened
        return False
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', visible)


def _intro_session():
    return test_osd._Session(70, [{'type': nextup.INTRO, 'start': 60, 'end': 150, 'learned': True}])


def test_skip_button_gives_the_remote_to_the_subtitle_slider_and_comes_back(monkeypatch):
    opened = set()
    test_osd._tracker_setup(monkeypatch, [False])
    _windows(monkeypatch, opened)
    tracker, session = test_osd._Tracker(), _intro_session()
    tracker._skip(session)
    first = tracker.skip_dialog
    assert first is not None and not first.closed
    opened.add('remote')                       # curseur « Décalage des sous-titres » ouvert
    session.position = 80
    tracker._skip(session)
    assert first.closed and tracker.skip_dialog is None
    assert id(session.segments[0]) not in session.handled
    session.position = 90
    tracker._skip(session)                     # curseur toujours ouvert : le bouton attend
    assert tracker.skip_dialog is None
    opened.discard('remote')                   # curseur refermé, toujours dans l'intro
    session.position = 100
    tracker._skip(session)
    again = tracker.skip_dialog
    assert again is not None and again is not first and not again.closed


def test_skip_button_waits_for_the_progress_bar_without_closing(monkeypatch):
    opened = {'seekbar'}
    home, shown = test_osd._tracker_setup(monkeypatch, [False])
    _windows(monkeypatch, opened)
    tracker, session = test_osd._Tracker(), _intro_session()
    tracker._skip(session)
    assert shown == []                         # barre de progression : pas de bouton par-dessus
    opened.clear()
    tracker._skip(session)
    assert len(shown) == 1
    opened.add('seekbar')                      # la barre revient (saut, saccade) : le bouton reste
    session.position = 75
    tracker._skip(session)
    assert not shown[0].closed and tracker.skip_dialog is shown[0]


def test_remote_dialogs_condition_groups_with_brackets():
    # Kodi groupe ses conditions avec [ ] : une parenthèse seule rend la condition illisible.
    rest = re.sub(r'[\w.]+\([^()]*\)', '', service.REMOTE_DIALOGS)
    assert '(' not in rest and ')' not in rest
    for window in ('sliderdialog', 'osdsubtitlesettings', 'videoosd', 'subtitlesearch'):
        assert 'Window.IsActive(%s)' % window in service.REMOTE_DIALOGS
    assert 'Window.IsActive(seekbar)' not in service.REMOTE_DIALOGS


def test_subtitle_delay_is_read_and_shown_in_the_panel(monkeypatch):
    assert tracks.parse_delay('0.300 s') == 0.3
    assert tracks.parse_delay('-1,500 s') == -1.5
    assert tracks.parse_delay('') == 0.0 and tracks.parse_delay('abc') == 0.0
    monkeypatch.setattr(tracks, 'T', lambda number: str(number))
    rows = dict((row['index'], row['label2']) for row in tracks.setting_rows({'subdelay': 0.6, 'audiodelay': 0}))
    assert rows['subdelay'] == tracks.format_delay(0.6) and rows['subdelay'] != ''


def test_slider_action_is_sent_again_when_it_got_lost(monkeypatch):
    sent, checks = [], []
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: sent.append((method, params)))
    monkeypatch.setattr(tracks.xbmc, 'sleep', lambda ms: None)

    def slider_open(condition):
        checks.append(condition)
        return len(sent) >= 2                  # le premier envoi s'est perdu, le second ouvre
    monkeypatch.setattr(tracks.xbmc, 'getCondVisibility', slider_open)

    class _Playing(object):
        def isPlayingVideo(self):
            return True
    monkeypatch.setattr(tracks.xbmc, 'Player', _Playing)
    assert tracks.run_slider('subtitledelay', wait=3)
    assert sent == [('Input.ExecuteAction', {'action': 'subtitledelay'})] * 2


def test_slider_is_not_sent_again_once_the_video_stopped(monkeypatch):
    sent = []
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: sent.append(method))
    monkeypatch.setattr(kodi, 'log', lambda *args, **kwargs: None)
    monkeypatch.setattr(tracks.xbmc, 'sleep', lambda ms: None)
    monkeypatch.setattr(tracks.xbmc, 'getCondVisibility', lambda condition: False)

    class _Stopped(object):
        def isPlayingVideo(self):
            return False
    monkeypatch.setattr(tracks.xbmc, 'Player', _Stopped)
    assert not tracks.run_slider('subtitledelay', wait=2)
    assert sent == ['Input.ExecuteAction']
