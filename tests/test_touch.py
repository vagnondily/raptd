# -*- coding: utf-8 -*-
"""Mode tactile (sans Kodi) : détection d'un téléphone ou d'une tablette (Android, iPhone, iPad).
python3 -m pytest tests"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import perf  # noqa: E402


def test_tv_boxes_stay_in_remote_mode():
    for width, height in ((1920, 1080), (3840, 2160), (1280, 720), (1366, 768)):
        assert not perf.looks_like_phone(width, height, android=True)


def test_phones_and_tablets_switch_to_touch():
    for width, height in ((2400, 1080), (2340, 1080), (2560, 1600), (2048, 1536), (1280, 800)):
        assert perf.looks_like_phone(width, height, android=True)


def test_only_android_and_known_screens():
    assert not perf.looks_like_phone(2560, 1600, android=False)    # PC portable
    assert not perf.looks_like_phone('', '1080')
    assert not perf.looks_like_phone(0, 0)


def test_detect_touch_runs_once(monkeypatch):
    state = {'Skin.HasSetting(raketa_touch_checked)': False, 'System.Platform.Android': True}
    calls = []

    def cond(expr):
        return state.get(expr, False)

    def builtin(cmd):
        calls.append(cmd)
        if cmd == 'Skin.SetBool(raketa_touch_checked)':
            state['Skin.HasSetting(raketa_touch_checked)'] = True

    labels = {'System.ScreenWidth': '2400', 'System.ScreenHeight': '1080'}
    monkeypatch.setattr(perf.xbmc, 'getCondVisibility', cond, raising=False)
    monkeypatch.setattr(perf.xbmc, 'getInfoLabel', lambda key: labels.get(key, ''), raising=False)
    monkeypatch.setattr(perf.xbmc, 'executebuiltin', builtin, raising=False)
    monkeypatch.setattr(perf.kodi, 'notify', lambda *a, **k: calls.append('notify'), raising=False)
    monkeypatch.setattr(perf.kodi, 'log', lambda *a, **k: None, raising=False)
    assert perf.detect_touch() is True
    assert 'Skin.SetBool(raketa_touch)' in calls and 'notify' in calls
    calls[:] = []
    assert perf.detect_touch() is False          # déjà fait : on ne retouche plus le choix
    assert calls == []


def test_iphone_and_ipad_are_always_touch():
    # Kodi pour iOS : l'iPhone en paysage (19.5:9) comme l'iPad (4:3) sont tactiles.
    assert perf.looks_like_phone(2532, 1170, android=False, ios=True)
    assert perf.looks_like_phone(2048, 1536, android=False, ios=True)
    # Un iPad Pro branché en 16:9 sur une TV reste tactile : c'est l'appareil qui compte.
    assert perf.looks_like_phone(1920, 1080, android=False, ios=True)
    assert not perf.looks_like_phone('', '', android=False, ios=True)


def test_detect_touch_on_an_iphone(monkeypatch):
    state = {'Skin.HasSetting(raketa_touch_checked)': False, 'System.Platform.IOS': True}
    calls = []

    def builtin(cmd):
        calls.append(cmd)
        if cmd == 'Skin.SetBool(raketa_touch_checked)':
            state['Skin.HasSetting(raketa_touch_checked)'] = True

    labels = {'System.ScreenWidth': '2532', 'System.ScreenHeight': '1170'}
    monkeypatch.setattr(perf.xbmc, 'getCondVisibility', lambda e: state.get(e, False), raising=False)
    monkeypatch.setattr(perf.xbmc, 'getInfoLabel', lambda key: labels.get(key, ''), raising=False)
    monkeypatch.setattr(perf.xbmc, 'executebuiltin', builtin, raising=False)
    monkeypatch.setattr(perf.kodi, 'notify', lambda *a, **k: calls.append('notify'), raising=False)
    monkeypatch.setattr(perf.kodi, 'log', lambda *a, **k: None, raising=False)
    assert perf.detect_touch() is True
    assert 'Skin.SetBool(raketa_touch)' in calls
