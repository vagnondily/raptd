# -*- coding: utf-8 -*-
"""TV LG : touches de couleur, molette et pointeur de la Magic Remote.  python3 -m pytest tests"""
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import kodi, perf, remote  # noqa: E402

SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


def _read(name):
    with open(os.path.join(SKIN, name), encoding='utf-8') as handle:
        return handle.read()


# --- touches de couleur ---------------------------------------------------------------------------

def test_colours_outside_video_open_menu_sections():
    assert remote.action_for('red') == ('goto', 'livetv')
    assert remote.action_for('green') == ('run', 'RunPlugin(plugin://plugin.video.raketaflow/?a=search)')
    assert remote.action_for('yellow') == ('goto', 'guide')
    assert remote.action_for('blue') == ('goto', 'lists')
    assert remote.action_for('purple') is None


def test_kids_profile_has_no_tv_or_guide():
    assert remote.action_for('red', kids=True) == ('notify', 33460)
    assert remote.action_for('yellow', kids=True) == ('notify', 33460)
    assert remote.action_for('blue', kids=True) == ('goto', 'lists')
    assert remote.action_for('green', kids=True)[0] == 'run'


def test_colours_during_a_video():
    assert remote.action_for('red', video=True)[1].endswith('a=tracks&f=subs)')
    assert remote.action_for('green', video=True)[1].endswith('a=tracks&f=audio)')
    assert remote.action_for('yellow', video=True) == ('notify', 33458)
    assert remote.action_for('yellow', video=True, intro=True)[1].endswith('a=skipintro)')
    assert remote.action_for('blue', video=True) == ('notify', 33459)
    assert remote.action_for('blue', video=True, has_next=True)[1].endswith('a=next)')
    # le profil Enfants garde ses sous-titres pendant une vidéo
    assert remote.action_for('red', video=True, kids=True)[1].endswith('a=tracks&f=subs)')


def test_colours_during_live_tv():
    assert remote.action_for('red', live=True)[1].endswith('a=tracks&f=subs)')
    assert remote.action_for('yellow', live=True) == ('run', 'ActivateWindow(TVGuide)')
    assert remote.action_for('blue', live=True) == ('run', 'ActivateWindow(TVChannels)')


def test_press_keeps_the_channel_behind_the_guide(monkeypatch):
    done = []
    monkeypatch.setattr(remote, '_state', lambda: {'video': False, 'live': True, 'kids': False,
                                                   'intro': False, 'has_next': False})
    monkeypatch.setattr(remote.xbmc, 'executebuiltin', done.append, raising=False)
    monkeypatch.setattr(kodi, 'HOME', _Home())
    assert remote.press('yellow')
    assert done[-1] == 'ActivateWindow(TVGuide)'
    assert kodi.HOME.getProperty('raketa.nobackstop') == '1'


def test_press_outside_video_asks_the_skin(monkeypatch):
    monkeypatch.setattr(remote, '_state', lambda: {'video': False, 'live': False, 'kids': False,
                                                   'intro': False, 'has_next': False})
    monkeypatch.setattr(kodi, 'HOME', _Home())
    assert remote.press('blue')
    assert kodi.HOME.getProperty('raketa.goto') == 'lists'


def test_goto_timer_opens_tv_and_lists():
    timers = _read('Timers.xml')
    assert 'raketa.goto),livetv) + [System.HasPVRAddon + PVR.HasTVChannels]">ActivateWindow(TVChannels)' in timers
    assert 'raketa.goto),livetv) + [!System.HasPVRAddon | !PVR.HasTVChannels]">RunPlugin(' in timers
    assert 'raketa.goto),lists)">SetProperty(raketa.section,lists,home)' in timers


# --- raccourcis clavier ---------------------------------------------------------------------------

def _keymap():
    return ET.fromstring(perf.KEYMAP.encode('utf-8'))


def test_keymap_maps_colours_and_wheel():
    root = _keymap()
    keyboard = root.find('global/keyboard')
    for colour in remote.COLOURS:
        assert keyboard.find(colour).text == 'RunPlugin(plugin://plugin.video.raketaflow/?a=key&k=%s)' % colour
    mouse = root.find('home/mouse')
    assert mouse.find('wheelup').text == 'Up' and mouse.find('wheeldown').text == 'Down'
    # l'appui long sur Retour garde son menu Quitter / Redémarrer
    assert root.find('home/remote/back').text == 'ActivateWindow(shutdownmenu)'


# --- pointeur -------------------------------------------------------------------------------------

def test_pointer_rows_are_lists_box_rows_stay_fixedlists():
    includes = _read('Includes.xml')
    assert ('<include content="HomeRows" condition="Skin.HasSetting(raketa_pointer)">'
            '<param name="rowtype" value="list" /></include>') in includes
    assert ('<include content="HomeRows" condition="!Skin.HasSetting(raketa_pointer)">'
            '<param name="rowtype" value="fixedlist" /></include>') in includes
    sections = _read('Includes_Sections.xml')
    block = sections[sections.index('<include name="HomeRows">'):]
    block = block[:block.index('</include>', block.index('</definition>'))]
    assert '<param name="rowtype" default="fixedlist" />' in block
    rows = re.findall(r'<control type="([^"]+)" id="50\d1">', block)
    assert rows and set(rows) == {'$PARAM[rowtype]'}


def test_pointer_setting_in_skin_settings():
    settings = _read('SkinSettings.xml')
    assert '<onclick>Skin.ToggleSetting(raketa_pointer)</onclick>' in settings
    assert '<onclick>Skin.SetBool(raketa_pointer_checked)</onclick>' in settings


def test_detect_pointer_once_and_only_on_lg(monkeypatch):
    done = []
    flags = set()
    monkeypatch.setattr(perf.xbmc, 'executebuiltin', done.append, raising=False)
    monkeypatch.setattr(perf.xbmc, 'getCondVisibility',
                        lambda cond: cond.replace('Skin.HasSetting(', '').rstrip(')') in flags, raising=False)
    monkeypatch.setattr(perf.kodi, 'webos', lambda: False)
    assert not perf.detect_pointer()
    assert done == ['Skin.SetBool(raketa_pointer_checked)']
    del done[:]
    monkeypatch.setattr(perf.kodi, 'webos', lambda: True)
    assert perf.detect_pointer()
    assert 'Skin.SetBool(raketa_pointer)' in done
    del done[:]
    flags.add('raketa_pointer_checked')
    assert not perf.detect_pointer() and done == []


# --- mode développeur LG --------------------------------------------------------------------------

from raketa import lgdev  # noqa: E402


class _Response(object):
    def __init__(self, data):
        self.data = data

    def read(self, size=-1):
        return self.data

    def close(self):
        pass


def _server(answers, seen):
    def opener(request, timeout=0):
        url = request.get_full_url()
        seen.append(url)
        for part, body in answers.items():
            if part in url:
                if isinstance(body, Exception):
                    raise body
                return _Response(body.encode('utf-8'))
        raise IOError('no route')
    return opener


def test_read_token(tmp_path):
    good = tmp_path / 'devmode_enabled'
    good.write_text('AbC123xyz\n')
    assert lgdev.read_token(str(good)) == 'AbC123xyz'
    bad = tmp_path / 'bad'
    bad.write_text('abc; rm -rf /')
    assert lgdev.read_token(str(bad)) == ''
    assert lgdev.read_token(str(tmp_path / 'missing')) == ''


def test_time_left_and_friendly():
    assert lgdev.parse_left('998:59:12') > 998
    assert lgdev.parse_left('nope') is None
    assert lgdev.friendly(998.9) == '998 h'
    assert lgdev.friendly(0.4) == '24 min'
    assert lgdev.friendly(None) == '?'


class _Settings(object):
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, '')

    def put(self, key, value):
        self.values[key] = value


def _lg(monkeypatch, webos=True, **values):
    store = _Settings(**values)
    logs, notes = [], []
    monkeypatch.setattr(lgdev.kodi, 'webos', lambda: webos)
    monkeypatch.setattr(lgdev.kodi, 'setting', store.get)
    monkeypatch.setattr(lgdev.kodi, 'set_setting', store.put)
    monkeypatch.setattr(lgdev.kodi, 'setting_bool', lambda key, default=False: store.values.get(key, default))
    monkeypatch.setattr(lgdev.kodi, 'log', lambda text, *a: logs.append(text))
    monkeypatch.setattr(lgdev.kodi, 'notify', lambda text, **k: notes.append(text))
    monkeypatch.setattr(lgdev, 'T', lambda n: 'T%d %%s' % n)
    return store, logs, notes


def test_maintain_extends_once_a_day_and_never_logs_the_token(monkeypatch):
    store, logs, notes = _lg(monkeypatch)
    seen = []
    opener = _server({'ResetDevModeSession': '{"result":"success"}',
                      'CheckDevModeSession': '{"result":"success","errorMsg":"999:00:00"}'}, seen)
    assert lgdev.maintain(now=1000000, reader=lambda: 'Secret42Token', opener=opener)
    assert store.values['lgdev_last'] == '1000000'
    assert any('sessionToken=Secret42Token' in url for url in seen)
    assert all(url.startswith('https://developer.lge.com/secure/') for url in seen)
    assert not any('Secret42Token' in line for line in logs)
    assert any('999 h' in line for line in logs)
    del seen[:]
    assert not lgdev.maintain(now=1000000 + 3600, reader=lambda: 'Secret42Token', opener=opener)
    assert seen == []                                     # déjà fait aujourd'hui


def test_maintain_warns_when_little_time_is_left(monkeypatch):
    store, logs, notes = _lg(monkeypatch)
    opener = _server({'ResetDevModeSession': IOError('Secret42Token refused'),
                      'CheckDevModeSession': '{"result":"success","errorMsg":"40:00:00"}'}, [])
    assert not lgdev.maintain(now=5000000, reader=lambda: 'Secret42Token', opener=opener)
    assert notes and '40 h' in notes[0]
    # réessayé dans une heure, pas toutes les 15 s
    assert int(store.values['lgdev_last']) == 5000000 - lgdev.EVERY + lgdev.RETRY
    assert not any('Secret42Token' in line for line in logs + notes)


def test_maintain_does_nothing_off_lg_or_without_token(monkeypatch):
    day = lgdev.EVERY
    store, logs, notes = _lg(monkeypatch, webos=False)
    assert not lgdev.maintain(now=10 * day, reader=lambda: 'X1', opener=None)
    store, logs, notes = _lg(monkeypatch)
    assert not lgdev.maintain(now=10 * day, reader=lambda: '', opener=None)
    assert store.values['lgdev_unreadable'] == '1' and len(logs) == 1
    read = []
    assert not lgdev.maintain(now=10 * day + 60, reader=lambda: read.append(1) or '', opener=None)
    assert read == []                                     # relu le lendemain seulement
    assert not lgdev.maintain(now=12 * day, reader=lambda: '', opener=None)
    assert len(logs) == 1                                 # dit une seule fois
    store, logs, notes = _lg(monkeypatch, lgdev_auto=False)
    assert not lgdev.maintain(now=10 * day, reader=lambda: 'X1', opener=None)


def test_lg_settings_only_on_lg_tvs():
    with open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'settings.xml'), encoding='utf-8') as handle:
        settings = handle.read()
    assert '<setting id="lgdev_auto" type="bool" label="33467" default="true" visible="System.Platform.WebOS" />' in settings
    assert 'a=lgdev)" visible="System.Platform.WebOS" />' in settings
    for key in ('elementum_fallback', 'burst_sources', 'torrent_folder', 'elementum_mode'):
        line = [l for l in settings.splitlines() if 'id="%s"' % key in l][0]
        assert 'visible="!System.Platform.WebOS"' in line


def test_lg_is_a_light_device(monkeypatch):
    monkeypatch.setattr(perf.kodi, 'setting_bool', lambda key, default=False: False)
    monkeypatch.setattr(perf.kodi, 'webos', lambda: True)
    monkeypatch.setattr(perf, 'ram_mb', lambda: 8000)
    assert perf.small_box()
    monkeypatch.setattr(perf.kodi, 'setting_bool', lambda key, default=False: key == 'powerful_box')
    assert not perf.small_box()
