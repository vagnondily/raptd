# -*- coding: utf-8 -*-
"""Tests 2.11.3 (sans Kodi) : corrections de la relecture du test complet.
python3 -m pytest tests"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import test_osd  # noqa: E402  (modules xbmc* factices et aides du lecteur)
from raketa import iptvkodi, kodi, nextup, player, service, tvfav  # noqa: E402
from test_tv_update import _Home  # noqa: E402


# --- « Passer l'intro » pressé : pas de seconde fenêtre pendant le saut ------------------------

def test_no_skip_window_while_the_intro_button_jump_arrives(monkeypatch):
    # Intro connue commencée commandes ouvertes ; bouton du lecteur pressé : les commandes se
    # ferment, le saut arrive 0,5 à 2 s plus tard. Entre-temps, aucune fenêtre ne doit s'ouvrir.
    osd_open = [True]
    home, shown = test_osd._tracker_setup(monkeypatch, osd_open)
    tracker = test_osd._Tracker()
    session = test_osd._Session(70, [{'type': nextup.INTRO, 'start': 60, 'end': 150}])
    tracker._skip(session)
    home.props[nextup.INTRO_SKIPPED] = '1'
    osd_open[0] = False
    session.position = 72                     # toujours dans l'intro : le saut n'est pas encore arrivé
    tracker._skip(session)
    assert shown == []
    session.position = 74
    tracker._skip(session)
    assert shown == []


def test_intro_skipped_flag_does_not_follow_to_the_next_video(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    home.props[nextup.INTRO_SKIPPED] = '1'    # pressé juste avant de changer d'épisode

    class _Self(object):
        skip_dialog = upnext_dialog = None
        intro_offer = ('1', '')
        _publish_intro = service.Service._publish_intro
    service.Service._close_dialogs(_Self())
    assert nextup.INTRO_SKIPPED not in home.props


# --- Bouton « Suivant » : jamais celui de la vidéo d'avant ---------------------------------------

def test_next_button_from_the_previous_video_is_taken_back(monkeypatch):
    stopped = iter([False, True])             # la vidéo change entre le regard et l'écriture
    published = []
    monkeypatch.setattr(player, '_queued_upcoming', lambda: None)
    import raketa.episodes as episodes
    monkeypatch.setattr(episodes, 'next_for', lambda info: {'season': 1, 'episode': 3})
    monkeypatch.setattr(player, 'set_next', lambda upcoming, state: published.append(state))
    monkeypatch.setattr(player, 'clear_next', lambda: published.append('cleared'))
    found = player.find_upcoming({'kind': 'episode'}, should_stop=lambda: next(stopped))
    assert found is None and published == ['waiting', 'cleared']


def test_next_button_stays_when_the_video_goes_on(monkeypatch):
    published = []
    monkeypatch.setattr(player, '_queued_upcoming', lambda: None)
    import raketa.episodes as episodes
    monkeypatch.setattr(episodes, 'next_for', lambda info: {'season': 1, 'episode': 3})
    monkeypatch.setattr(player, 'set_next', lambda upcoming, state: published.append(state))
    monkeypatch.setattr(player, 'clear_next', lambda: published.append('cleared'))
    assert player.find_upcoming({'kind': 'episode'}, should_stop=lambda: False)
    assert published == ['waiting']


# --- Film : la file « À suivre » n'est pas relue à chaque seconde --------------------------------

def test_queue_file_is_read_every_30_seconds_during_a_movie(monkeypatch):
    reads = []
    monkeypatch.setattr(service, '_queue_waiting', lambda: reads.append(1) or False)
    session = type('S', (), {})()
    for second in range(0, 95):
        service.Service._queue_check(session, now=1000.0 + second)
    assert len(reads) == 4                    # à 0, 30, 60 et 90 s


# --- TV : une seule relance d'IPTV Simple, et la réparation sur une TV vide -----------------------

def _tv(monkeypatch, conditions):
    home, configured = _Home(), []
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(iptvkodi, 'configure_pvr', lambda *a: configured.append(a))
    monkeypatch.setattr(iptvkodi, '_paths', lambda: ('/tmp/raketa.m3u', '/tmp/report.json'))
    monkeypatch.setattr(iptvkodi, 'current_guide', lambda: '')
    monkeypatch.setattr(iptvkodi, 'has_channels', lambda: True)
    monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility', lambda c: conditions.get(c, False), raising=False)
    return home, configured


def test_favourites_reload_also_covers_a_pending_scan_reload(monkeypatch):
    home, configured = _tv(monkeypatch, {})
    home.props[iptvkodi.TV_RELOAD] = 'analyse finie'
    home.props[tvfav.RELOAD_PROPERTY] = '1'
    assert tvfav.reload_if_due(in_use=False)
    assert iptvkodi.reload_tv_if_due(idle=999) is False      # plus rien à relire
    assert len(configured) == 1


def test_scan_reload_also_covers_pending_favourites(monkeypatch):
    home, configured = _tv(monkeypatch, {})
    home.props[iptvkodi.TV_RELOAD] = 'analyse finie'
    home.props[tvfav.RELOAD_PROPERTY] = '1'
    assert iptvkodi.reload_tv_if_due(idle=999)
    assert tvfav.reload_if_due(in_use=False) is False
    assert len(configured) == 1


def test_broken_tv_is_repaired_even_on_the_tv_page(monkeypatch):
    # IPTV Simple ne lit pas la liste de Raketa Flow : page TV ouverte mais vide.
    _tv(monkeypatch, {'Window.IsActive(TVChannels)': True})
    assert iptvkodi._repair_would_disturb() is False


def test_tv_with_channels_on_screen_is_not_restarted(monkeypatch):
    _tv(monkeypatch, {'Window.IsActive(TVChannels)': True, 'PVR.HasTVChannels': True})
    assert iptvkodi._repair_would_disturb() is True
    _tv(monkeypatch, {'Player.HasMedia': True})
    assert iptvkodi._repair_would_disturb() is True


# --- Menu de gauche : la rubrique allumée suit la fenêtre TV ouverte --------------------------

SKIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'skin.raketaflow', '1080i')


def _read(name):
    with open(os.path.join(SKIN, name), encoding='utf-8') as handle:
        return handle.read()


def test_sidebar_lights_the_tv_window_that_is_open():

    expr = re.search(r'<expression name="SidebarCurrent">(.*?)</expression>', _read('Includes.xml')).group(1)
    first = expr.split('|')[0]
    for window, section in (('TVChannels', 'livetv'), ('TVGuide', 'guide')):
        # la rubrique de l'accueil ne reste pas allumée par-dessus…
        assert '!Window.IsActive(%s)' % window in first
        # … et c'est l'entrée de la fenêtre ouverte qui s'allume
        assert '[Window.IsActive(%s) + String.IsEqual(ListItem.Property(section),%s)]' % (window, section) in expr
    # Sur une box, le guide n'a pas d'entrée à lui dans le menu : « TV en direct », comme la recherche et la radio.
    tv = re.search(r'\[\[([^\[]*\[Window.IsActive\(TVGuide\) \+ !Skin.HasSetting\(raketa_touch\)\])\] \+ '
                   r'String.IsEqual\(ListItem.Property\(section\),livetv\)\]', expr).group(1)
    for window in ('RadioChannels', 'RadioGuide', 'RadioSearch', 'TVSearch'):
        assert '!Window.IsActive(%s)' % window in first and 'Window.IsActive(%s) |' % window in tv


def test_selected_empty_guide_slot_says_there_is_no_guide():
    guide = _read('MyPVRGuide.xml')
    focused = guide[guide.index('<focusedlayout height="78"'):]
    assert '$VAR[GuideBlockLabel]' in focused[:focused.index('</focusedlayout>')]
    var = re.search(r'<variable name="GuideBlockLabel">(.*?)</variable>', _read('Includes.xml'), re.S).group(1)
    assert '<value condition="String.IsEmpty(ListItem.Label)">$LOCALIZE[31099]</value>' in var


# --- Langue de Kodi changée : titres de l'accueil réécrits -------------------------------------

def test_home_titles_are_rewritten_when_kodi_language_changes(monkeypatch):
    import importlib
    calls = []
    for name in ('profiles', 'lists', 'downloads'):
        module = importlib.import_module('raketa.' + name)
        monkeypatch.setattr(module, 'publish', lambda name=name: calls.append(name))
    extensions = importlib.import_module('raketa.extensions')
    monkeypatch.setattr(extensions, 'publish_rows', lambda: calls.append('extensions'))
    monkeypatch.setattr(service, '_publish_trakt', lambda: calls.append('trakt'))
    monkeypatch.setattr(service, '_publish_rows', lambda: calls.append('rows'))
    # démarrage : on retient la langue, rien n'est republié
    assert service._republish_on_language('', current='fr') == 'fr'
    assert calls == []
    # même langue : rien
    assert service._republish_on_language('fr', current='fr') == 'fr'
    assert calls == []
    # Kodi passe en anglais : chaque titre posé par le service est réécrit
    assert service._republish_on_language('fr', current='en') == 'en'
    for _ in range(50):
        if 'rows' in calls:
            break
        import time
        time.sleep(0.01)
    assert sorted(calls) == ['downloads', 'extensions', 'lists', 'profiles', 'rows', 'trakt']
    # langue illisible : on garde la précédente
    assert service._republish_on_language('en', current='') == 'en'
