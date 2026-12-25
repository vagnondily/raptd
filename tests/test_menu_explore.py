# -*- coding: utf-8 -*-
"""Menu de gauche court (profil en haut) et rangée « Explorer » de l'accueil."""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import gen_sections  # noqa: E402
from raketa import explore  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')


def _read(name):
    return open(os.path.join(SKIN, name), encoding='utf-8').read()


def _sidebar_labels():
    s = _read('Includes_Sections.xml')
    start = s.index('<include name="SidebarHome">')
    block = s[s.index('<control type="list" id="9000">', start):]
    block = block[:block.index('</content>')]
    return re.findall(r'<label>([^<]*)</label>', block)


def test_short_menu_with_the_profile_on_top():
    assert gen_sections.SIDEBAR[0] == 'profile'
    assert gen_sections.SIDEBAR[-1] == 'power'
    assert len(gen_sections.SIDEBAR) <= 10
    labels = _sidebar_labels()
    assert len(labels) == len(gen_sections.SIDEBAR)
    assert 'raketa.profile.label' in labels[0]
    # Les rubriques sorties du menu n'y sont plus
    for key in explore.KEYS:
        assert key not in gen_sections.SIDEBAR


def test_explore_tiles_match_the_skin():
    assert tuple(gen_sections.EXPLORE) == explore.KEYS
    for key in explore.KEYS:
        path = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'media', 'explore', key + '.jpg')
        assert os.path.isfile(path), key


def test_explore_row_comes_right_after_the_personal_rows_and_loads_at_once():
    home = [rows for key, _t, _i, rows in gen_sections.SECTIONS if key == 'home'][0]
    assert 'a=continue' in home[0][1] and 'a=providers' in home[3][1] and 'a=explore' in home[4][1]
    assert [r[1] for r in home[1:3]] == ['@newep', '@shows']
    # toujours chargée au premier affichage (comme « Continuer »)
    assert gen_sections.leading_personal(home) >= 3


def test_goto_timer_opens_each_section_then_clears():
    timers = _read('Timers.xml')
    block = timers[timers.index('<name>raketa_goto</name>'):]
    block = block[:block.index('</timer>')]
    for key in explore.KEYS:
        assert 'Property(raketa.goto),%s)' % key in block, key
    assert block.rstrip().endswith('<onstart>ClearProperty(raketa.goto,home)</onstart>')
    # le guide garde son ouverture sans add-on TV (message d'attente)
    assert 'a=tv_wait&amp;window=TVGuide' in block


def test_home_button_selects_home_in_the_menu():
    index = gen_sections.sidebar_index()
    home_xml = _read('Home.xml')
    assert 'SetFocus(9000,%d,absolute)' % index['home'] in home_xml
    assert index['home'] == gen_sections.SIDEBAR.index('home')
    # les tuiles « Explorer » renvoient à l'Accueil, le guide à la TV, une plateforme à Mes listes
    assert index['docs'] == index['home'] and index['guide'] == index['livetv']
    assert index['platform'] == index['lists']
    # Les entrées cachées au profil Enfants (TV, Réglages) viennent après les autres :
    # les numéros des premières entrées ne bougent pas.
    hidden = [k for k in gen_sections.SIDEBAR if k in gen_sections.ADULT_ONLY]
    assert all(gen_sections.SIDEBAR.index(k) > index['lists'] for k in hidden)


def test_shown_tiles_follow_the_profile():
    assert explore.shown() == ['foryou', 'docs', 'replay', 'guide', 'vstream', 'extensions']
    assert explore.shown(has_mylist=True)[-1] == 'mylist'
    assert explore.shown(kids=True, has_mylist=True) == ['foryou']


def test_goto_only_accepts_known_sections(monkeypatch):
    import xbmcgui
    props = {}

    class Window(object):
        def __init__(self, _id):
            pass

        def setProperty(self, key, value):
            props[key] = value
    monkeypatch.setattr(xbmcgui, 'Window', Window, raising=False)
    assert explore.goto('docs')
    assert props == {'raketa.goto': 'docs'}
    assert not explore.goto('ActivateWindow(Settings)')
    assert props == {'raketa.goto': 'docs'}
