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


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _raketa_skin(monkeypatch):
    """Détection seulement sur l'apparence Raketa Flow (audit 2.20.1 : 1re installation sur Estuary)."""
    monkeypatch.setattr(perf.xbmc, 'getSkinDir', lambda: 'skin.raketaflow', raising=False)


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

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import gen_sections  # noqa: E402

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
    for bid in (9090, 9093, 9094, 9095, 9096):
        buttons = _controls(root, bid)
        assert buttons, bid
        for button in buttons:
            assert int(button.findtext('width')) >= 120 and int(button.findtext('height')) >= 110
    # 2.12.1 : chaque bouton a son nom sous l'icône ; plus de ▲ / ▼ (la grille défile au doigt).
    text = _read('Includes_Sections.xml')
    for sid in (31331, 31100, 31107, 31341):
        assert '<label>$LOCALIZE[%d]</label>' % sid in text, sid
    assert not _controls(root, 9091) and not _controls(root, 9092)


def test_menu_window_has_big_tiles_and_closes_before_acting():
    text = _read('Custom_1181_RaketaMenu.xml')
    root = ET.fromstring(text)
    assert root.get('id') == '1181' and root.get('type') == 'dialog'
    close = _controls(root, 10)[0]
    assert close.findtext('onclick') == 'Dialog.Close(1181)'
    assert int(close.findtext('height')) >= 110
    for list_id, count in ((100, 10), (200, 7)):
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
    # Les rangées (et leur Retour vers le menu de gauche) n'existent qu'à la télécommande.
    home = _read('Home.xml')
    assert '<include condition="!%s">HomeRowsGroup</include>' % TOUCH in home
    assert '<include condition="%s">HomeTouchGrid</include>' % TOUCH in home
    grid = re.search(r'<include name="HomeTouchGrid">(.*?)\n  </include>', _read('Includes_Sections.xml'), re.S).group(1)
    assert '9000' not in grid
    # (page d'une plateforme : Retour revient à la page d'où l'on vient)
    back = ('<onback condition="!String.IsEqual(Window(Home).Property(raketa.section),home) + '
            '!String.IsEqual(Window(Home).Property(raketa.section),platform)">SetFocus(9099)</onback>')
    assert grid.count(back) == 2           # pastilles et grille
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
    for icon in ('menu', 'close', 'home', 'search', 'back'):
        assert os.path.isfile(os.path.join(SKIN, 'media', 'icons', icon + '.png')), icon
    with open(os.path.join(os.path.dirname(__file__), '..', 'tools', 'i18n', 'skin.tsv'), encoding='utf-8') as f:
        ids = {line.split('\t')[0] for line in f}
    assert {'31336', '31337', '31339', '31340', '31341'} <= ids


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


# --- 2.12.1 : accueil tactile sur le modèle de la page TV (pastilles + grille) ---------------------
def _touch_grid():
    root = ET.fromstring(_read('Includes_Sections.xml'))
    include = [i for i in root.iter('include') if i.get('name') == 'HomeTouchGrid'][0]
    return include


def test_touch_home_is_pills_and_a_grid_like_the_tv_page():
    grid = _touch_grid()
    # Au doigt, une « fixedlist » lance sa première affiche : ni fixedlist ni wraplist ici.
    types = {c.get('id'): c.get('type') for c in grid.iter('control') if c.get('id')}
    assert types == {'5000': 'group', '5900': 'list', '5950': 'panel'}
    panel = _controls(grid, 5950)[0]
    assert panel.findtext('orientation') == 'vertical'
    assert panel.findtext('content') == '$VAR[TouchGridContent]'
    pills = _controls(grid, 5900)[0]
    items = pills.find('content').findall('item')
    assert len(items) == 16
    for n, item in enumerate(items, 1):
        # « r1 » : un nombre seul serait lu comme le numéro d'un texte traduit (1 = « Images »)
        assert item.find('property').text == 'r%d' % n
        # toucher une pastille : la grille repart en haut (avant que le nouveau catalogue arrive)
        assert item.findtext('onclick') == 'SetFocus(5950,0,absolute)'
        assert 'raketa.r%d.path' % n in item.findtext('visible')
        assert 'raketa.touchmax' in item.findtext('visible')


def test_touch_grid_loads_the_chosen_catalogue():
    text = _read('Includes_Sections.xml')
    var = re.search(r'<variable name="TouchGridContent">(.*?)</variable>', text, re.S).group(1)
    for n in range(1, 17):
        cond = 'String.IsEqual(Container(5900).ListItem.Property(row),r%d) + ' % n
        # les rangées spéciales qui peuvent être à cette place, « Continuer », celles de l'extension
        # (avec les marques), les autres
        assert var.count(cond) == 3 + len(gen_sections.specials_at(n)), n
    # « Continuer », puis « Nouveaux épisodes » : seulement à la 2e place, sans la marque des affiches.
    assert 'newep' in dict((n, k) for k, n in gen_sections.specials_at(2))
    assert not any('newep' in dict((n, k) for k, n in gen_sections.specials_at(m)) for m in range(3, 17))
    newep = re.search(r'<value condition="[^"]*@newep[^"]*">(.*?)</value>', var).group(1)
    assert newep == '$INFO[Window(Home).Property(raketa.newep.path)]'
    # pas de chargement progressif dans la grille : une seule liste à la fois
    assert 'raketa.depth' not in var
    label = re.search(r'<variable name="PillLabel">(.*?)</variable>', text, re.S).group(1)
    assert '$VAR[Row16Label]' in label
    timers = _read('Timers.xml')
    assert '<onstart condition="%s">SetFocus(5900,0,absolute)</onstart>' % TOUCH in timers
    assert '<onstart condition="%s">SetFocus(5950,0,absolute)</onstart>' % TOUCH in timers


def test_touch_header_follows_the_grid():
    includes = _read('Includes.xml')
    for name in ('TouchFanart', 'TouchHeroTitle', 'TouchMetaLine'):
        block = re.search(r'<variable name="%s">(.*?)</variable>' % name, includes, re.S).group(1)
        assert 'Container(5950).ListItem.' in block and ' ListItem.' not in block.replace('>ListItem', '')
    home = _read('Home.xml')
    assert '$VAR[TouchHeroTitle]' in home and '$VAR[TouchMetaLine]' in home and '$VAR[TouchFanart]' in home


def test_tv_grid_clears_the_touch_rail():
    """Mode tactile : le rail (150 px, opaque) ne mange plus le bord du cadre de la chaîne choisie ;
    à la télécommande, la grille ne bouge pas."""
    text = _read('MyPVRChannels.xml')
    panel = text[text.index('<control type="panel" id="50">'):]
    panel = panel[:panel.index('</control>')]
    assert '<left>140</left>' in panel
    assert ('<animation effect="slide" end="12,0" time="0" '
            'condition="Skin.HasSetting(raketa_touch)">Conditional</animation>') in panel
