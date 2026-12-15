# -*- coding: utf-8 -*-
"""Tests 2.16.0 (sans Kodi) : fenêtre « Réglages » du skin rangée en rubriques, téléchargements qui
s'ouvrent depuis les réglages de l'extension, et menu des affiches relu quand « Proposer
Télécharger » change.
python3 -m pytest tests"""
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
from raketa import downloads, kodi, perf, router  # noqa: E402

SKIN = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
CATS = ('play', 'tv', 'sources', 'ui', 'kodi')


def _settings_window():
    return ET.parse(os.path.join(SKIN, 'SkinSettings.xml')).getroot()


# --- Fenêtre « Réglages » du skin --------------------------------------------------------

def test_the_settings_window_opens_on_its_categories():
    root = _settings_window()
    assert root.find('defaultcontrol').text.strip() == '9100'
    cats = root.find(".//control[@id='9100']")
    items = cats.findall('.//content/item')
    assert [i.find("property[@name='cat']").text for i in items] == list(CATS)
    assert all(i.find('onclick').text.strip() == 'SetFocus(100)' for i in items)


def test_every_setting_belongs_to_a_category():
    root = _settings_window()
    group = root.find(".//control[@id='100']")
    found = {c: 0 for c in CATS}
    for control in group.findall('control'):
        if control.get('type') not in ('button', 'radiobutton'):
            continue
        visible = ' '.join(v.text or '' for v in control.findall('visible'))
        cats = re.findall(r'Container\(9100\)\.ListItem\.Property\(cat\),(\w+)\)', visible)
        if control.get('id') == '136':                 # mise à jour : dans toutes les rubriques
            assert not cats
            continue
        assert len(cats) == 1, control.get('id')
        found[cats[0]] += 1
    assert all(found.values()), found               # aucune rubrique vide


def test_no_decorative_header_is_left_in_the_settings_list():
    # Plus de titres « TV », « Lecture »… au-dessus des réglages : un texte qui reste n'explique
    # qu'un réglage, dans sa rubrique.
    group = _settings_window().find(".//control[@id='100']")
    for label in [c for c in group.findall('control') if c.get('type') == 'label']:
        visible = ' '.join(v.text or '' for v in label.findall('visible'))
        assert 'Container(9100).ListItem.Property(cat)' in visible


def test_no_info_label_inside_a_visible_condition():
    text = open(os.path.join(SKIN, 'SkinSettings.xml'), encoding='utf-8').read()
    for condition in re.findall(r'<visible>(.*?)</visible>', text):
        assert '$INFO[' not in condition


def test_each_category_explains_itself_in_the_help_box():
    text = open(os.path.join(SKIN, 'Includes.xml'), encoding='utf-8').read()
    for cat in CATS:
        assert 'Property(cat),%s)' % cat in text


# --- Téléchargements depuis les réglages de l'extension -------------------------------------

class _Gui(object):
    def __init__(self, monkeypatch, settings_open=False, enabled=True, entries=()):
        self.open = settings_open
        self.builtins = []
        self.dialogs = []
        gui = self

        def builtin(cmd):
            gui.builtins.append(cmd)
            if cmd == 'SendClick(addonsettings,28)':
                gui.open = False                         # OK : Kodi enregistre et ferme

        class Dialog(object):
            def ok(self, heading, text):
                gui.dialogs.append(text)

        class Store(object):
            def all(self):
                return list(entries)
        monkeypatch.setattr(router.xbmc, 'executebuiltin', builtin, raising=False)
        monkeypatch.setattr(router.xbmcgui, 'Dialog', Dialog, raising=False)
        monkeypatch.setattr(kodi, 'settings_window_open', lambda: gui.open)
        monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: enabled if key == 'dl_enabled' else default)
        monkeypatch.setattr(downloads, 'store', Store)
        monkeypatch.setattr(router, 'T', lambda n: 'T%d' % n)


def test_opening_downloads_closes_the_add_on_settings_first(monkeypatch):
    gui = _Gui(monkeypatch, settings_open=True, entries=[{'key': 'a'}])
    router._open_downloads(wait=0.5)
    assert gui.builtins[0] == 'SendClick(addonsettings,28)'
    assert gui.builtins[-1].startswith('ActivateWindow(Videos,plugin://plugin.video.raketaflow/')
    assert 'dl_row' in gui.builtins[-1] and not gui.dialogs


def test_settings_that_stay_open_never_hide_the_downloads_behind_them(monkeypatch):
    gui = _Gui(monkeypatch, settings_open=True, entries=[{'key': 'a'}])
    notes = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: notes.append(text))
    monkeypatch.setattr(router.xbmc, 'executebuiltin', lambda text, *a: gui.builtins.append(text), raising=False)
    router._open_downloads(wait=0.2)                 # la box ne ferme pas les réglages à temps
    assert gui.builtins == ['SendClick(addonsettings,28)'] and notes == ['T33417']


def test_no_downloads_says_how_to_download(monkeypatch):
    gui = _Gui(monkeypatch, entries=[])
    router._open_downloads(wait=0.1)
    assert gui.dialogs == ['T33415'] and not gui.builtins


def test_downloads_turned_off_says_where_to_turn_them_on(monkeypatch):
    gui = _Gui(monkeypatch, enabled=False, entries=[{'key': 'a'}])
    router._open_downloads(wait=0.1)
    assert gui.dialogs == ['T33414'] and not gui.builtins


# --- « Proposer Télécharger » : les affiches déjà affichées relues -----------------------------

def test_a_menu_setting_change_is_seen_once(monkeypatch):
    values = {'dl_enabled': 'true'}
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': values.get(key, default))
    monkeypatch.setattr(kodi, '_MENU_SEEN', {})
    assert kodi.menu_settings_changed() is False        # valeurs de départ
    assert kodi.menu_settings_changed() is False
    values['dl_enabled'] = 'false'
    assert kodi.menu_settings_changed() is True
    assert kodi.menu_settings_changed() is False


def test_rows_of_raketa_are_restamped_and_others_left_alone(monkeypatch):
    props = {'raketa.r1.path': 'plugin://plugin.video.raketaflow/?a=row&r=1',
             'raketa.r2.path': 'plugin://plugin.video.raketaflow/?a=row&r=2&raketa_opt=1',
             'raketa.r3.path': 'plugin://plugin.video.vstream/?function=x',
             'raketa.queue.path': ''}

    class Home(object):
        def getProperty(self, name):
            return props.get(name, '')

        def setProperty(self, name, value):
            props[name] = value
    monkeypatch.setattr(kodi, 'HOME', Home())
    assert perf.restamp_rows() == 2
    assert props['raketa.r1.path'].startswith('plugin://plugin.video.raketaflow/?a=row&r=1&raketa_opt=')
    assert props['raketa.r2.path'].count('raketa_opt=') == 1
    assert props['raketa.r3.path'] == 'plugin://plugin.video.vstream/?function=x'
    assert props['raketa.queue.path'] == ''


def test_skin_settings_reach_elementum_through_raketa():
    # Elementum endormi (petite box) : ses réglages et la connexion Trakt ne répondaient pas.
    path = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'SkinSettings.xml')
    text = open(path, encoding='utf-8').read()
    assert 'plugin://plugin.video.elementum/' not in text
    assert 'Addon.OpenSettings(plugin.video.elementum)' not in text
    assert '?a=trakt_auth' in text and '?a=elementum_settings' in text


def test_next_episode_sliders_show_only_when_the_card_is_on():
    path = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'settings.xml')
    text = open(path, encoding='utf-8').read()
    for key, offset in (('upnext_seconds', 1), ('upnext_countdown', 2), ('still_after', 3)):
        line = [l for l in text.splitlines() if ('id="%s"' % key) in l][0]
        assert 'visible="eq(-%d,true)"' % offset in line
