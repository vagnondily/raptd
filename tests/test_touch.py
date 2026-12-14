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


# --- 2.12.0 : téléphone facile (barre de gros boutons, menu en tuiles, moins de rangées) ---
import re  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

SKIN = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow')
XML = os.path.join(SKIN, '1080i')
TOUCH = 'Skin.HasSetting(raketa_touch)'


def _read(name):
    with open(os.path.join(XML, name), encoding='utf-8') as handle:
        return handle.read()


def _controls(root, control_id):
    return [c for c in root.iter('control') if c.get('id') == str(control_id)]


def test_rail_replaces_the_text_menu_on_a_phone():
    root = ET.fromstring(_read('Includes_Sections.xml'))
    menus = _controls(root, 9000)
    assert menus and all((m.findtext('visible') or '') == '!' + TOUCH for m in menus)
    for bid in (9090, 9091, 9092, 9093, 9094, 9095, 9096):
        buttons = _controls(root, bid)
        assert buttons, bid
        for button in buttons:
            assert int(button.findtext('width')) >= 110 and int(button.findtext('height')) >= 110
    # ▲ / ▼ : les rangées défilent sans glisser à la verticale sur une rangée horizontale.
    down = _controls(root, 9091)[0]
    assert [e.text for e in down.findall('onclick')] == ['SetFocus(5000)', 'Action(Down)']


def test_menu_window_has_big_tiles_and_closes_before_acting():
    text = _read('Custom_1181_RaketaMenu.xml')
    root = ET.fromstring(text)
    assert root.get('id') == '1181' and root.get('type') == 'dialog'
    close = _controls(root, 10)[0]
    assert close.findtext('onclick') == 'Dialog.Close(1181)'
    assert int(close.findtext('height')) >= 110
    for list_id, count in ((100, 10), (200, 6)):
        panel = _controls(root, list_id)[0]
        items = panel.find('content').findall('item')
        assert len(items) == count, list_id
        for item in items:
            # Le menu se ferme d'abord, sinon la rubrique s'ouvrirait derrière lui.
            assert item.findall('onclick')[0].text == 'Dialog.Close(1181,true)'
    tile = _controls(root, 100)[0].find('itemlayout')
    assert int(tile.get('width')) >= 300 and int(tile.get('height')) >= 260


def test_sections_show_fewer_rows_on_a_phone():
    text = _read('Includes_Sections.xml')
    assert 'SetProperty(raketa.touchmax,' in text
    assert 'Integer.IsGreaterOrEqual(Window(Home).Property(raketa.touchmax),6)' in text
    # Mes listes, Mes extensions et la liste Trakt gardent tout (l'utilisateur les a choisies).
    lists = re.search(r'<include name="RaketaSection_lists">(.*?)</include>', text, re.S).group(1)
    assert 'ClearProperty(raketa.touchmax,home)' in lists


def test_back_on_a_phone_returns_home_instead_of_the_hidden_menu():
    for name in ('Includes_Sections.xml', 'Home.xml'):
        text = _read(name)
        assert '<onback>9000</onback>' not in text and '<onleft>9000</onleft>' not in text
        assert '<onback condition="!%s">9000</onback>' % TOUCH in text
        assert ('<onback condition="%s + !String.IsEqual(Window(Home).Property(raketa.section),home)">'
                'SetFocus(9099)</onback>' % TOUCH) in text
    timers = _read('Timers.xml')
    assert '+ %s">SetFocus(9095)</onstop>' % TOUCH in timers
    # Les onload qui placent le menu de gauche ne visent plus un menu caché.
    for line in _read('Includes_Sections.xml').splitlines():
        if '<onload' in line and '(9000' in line:
            assert '!' + TOUCH in line, line


def test_every_dialog_has_a_close_button_on_a_phone():
    for name in ('DialogSelect.xml', 'DialogTextViewer.xml', 'DialogVideoInfo.xml', 'DialogAddonSettings.xml',
                 'DialogSettings.xml', 'DialogSubtitles.xml', 'DialogPVRInfo.xml', 'FileBrowser.xml',
                 'Settings.xml', 'SettingsCategory.xml', 'AddonBrowser.xml', 'FileManager.xml'):
        assert 'content="TouchClose"' in _read(name), name
    # Menu de l'appui long : son ✕ ne doit rien choisir (un clic y vaut « aucun choix »).
    assert re.search(r'content="TouchClose">\s*<param name="action" value="noop"', _read('DialogContextMenu.xml'))
    include = re.search(r'<include name="TouchClose">(.*?)</include>', _read('Includes.xml'), re.S).group(1)
    assert 'Skin.HasSetting(raketa_touch)' in include and '$PARAM[action]' in include


def test_touch_switch_reloads_the_skin_and_icons_exist():
    settings = _read('SkinSettings.xml')
    block = re.search(r'<control type="radiobutton" id="137">(.*?)</control>', settings, re.S).group(1)
    assert 'ReloadSkin()' in block
    for icon in ('menu', 'close', 'up', 'down', 'back'):
        assert os.path.isfile(os.path.join(SKIN, 'media', 'icons', icon + '.png')), icon
    with open(os.path.join(os.path.dirname(__file__), '..', 'tools', 'i18n', 'skin.tsv'), encoding='utf-8') as f:
        ids = {line.split('\t')[0] for line in f}
    assert {'31336', '31337', '31338', '31339', '31340'} <= ids


def test_detect_touch_reloads_the_home_screen(monkeypatch):
    state = {'Skin.HasSetting(raketa_touch_checked)': False, 'System.Platform.Android': True,
             'Window.IsActive(home)': True}
    calls = []

    def builtin(cmd):
        calls.append(cmd)
        if cmd == 'Skin.SetBool(raketa_touch_checked)':
            state['Skin.HasSetting(raketa_touch_checked)'] = True

    labels = {'System.ScreenWidth': '2400', 'System.ScreenHeight': '1080'}
    monkeypatch.setattr(perf.xbmc, 'getCondVisibility', lambda e: state.get(e, False), raising=False)
    monkeypatch.setattr(perf.xbmc, 'getInfoLabel', lambda key: labels.get(key, ''), raising=False)
    monkeypatch.setattr(perf.xbmc, 'executebuiltin', builtin, raising=False)
    monkeypatch.setattr(perf.kodi, 'notify', lambda *a, **k: None, raising=False)
    monkeypatch.setattr(perf.kodi, 'log', lambda *a, **k: None, raising=False)
    assert perf.detect_touch() is True
    # L'accueil est gardé en mémoire : ses gros boutons n'apparaissent qu'après un rechargement.
    assert calls.index('ReloadSkin()') > calls.index('Skin.SetBool(raketa_touch)')
