# -*- coding: utf-8 -*-
"""Tests 2.15.1 (sans Kodi) : « Playback failed » de Kodi pendant une longue recherche (vStream puis
Elementum). Kodi l'affiche quand l'extension répond « rien à lire » plus de 20 s après le clic ;
Raketa Flow pose deux réglages avancés qui le suppriment.  python3 -m pytest tests"""
import os
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from test_elementum import _Home  # noqa: E402
from raketa import kodi, setup  # noqa: E402

SERVICE = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib',
                       'raketa', 'service.py')


@pytest.fixture
def home(monkeypatch):
    fake = _Home()
    monkeypatch.setattr(kodi, 'HOME', fake)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    return fake


def _values(text):
    root = ET.fromstring(text.encode('utf-8'))
    return root.tag, root.findtext('playlistretries'), root.findtext('playlisttimeout')


def test_new_file_has_both_settings():
    text = setup.quiet_advanced('')
    assert _values(text) == ('advancedsettings', '-1', '0')
    assert setup.quiet_advanced(text) == text            # rien à refaire la fois suivante


def test_user_settings_and_comments_are_kept():
    mine = ('<?xml version="1.0" encoding="UTF-8"?>\n<advancedsettings>\n'
            '  <!-- mon réglage -->\n  <cache><memorysize>0</memorysize></cache>\n'
            '  <videolibrary><importwatchedstate>true</importwatchedstate></videolibrary>\n'
            '</advancedsettings>\n')
    out = setup.quiet_advanced(mine)
    assert _values(out)[1:] == ('-1', '0')
    assert '<!-- mon réglage -->' in out and '<memorysize>0</memorysize>' in out
    assert '<importwatchedstate>true</importwatchedstate>' in out
    assert out.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<advancedsettings>')


def test_other_values_are_replaced_once():
    mine = '<advancedsettings>\n  <playlistretries>100</playlistretries>\n  <playlisttimeout> 20 </playlisttimeout>\n</advancedsettings>'
    out = setup.quiet_advanced(mine)
    assert _values(out)[1:] == ('-1', '0')
    assert out.count('playlistretries>') == 2 and out.count('playlisttimeout>') == 2


def test_broken_or_foreign_file_is_left_alone():
    assert setup.quiet_advanced('<advancedsettings><cache>') is None
    assert setup.quiet_advanced('<settings version="2"></settings>') is None
    assert setup.quiet_advanced('pas du xml') is None


def test_bom_file_is_read():
    out = setup.quiet_advanced('﻿<advancedsettings></advancedsettings>')
    assert out is not None and _values(out.lstrip('﻿'))[1:] == ('-1', '0')


def test_written_once_then_active_after_restart(tmp_path, home):
    path = str(tmp_path / 'userdata' / 'advancedsettings.xml')
    assert setup.ensure_quiet_playback(path) == 'written'
    assert _values(open(path, encoding='utf-8').read())[1:] == ('-1', '0')
    first = os.path.getmtime(path)
    # même session de Kodi (service relancé par une mise à jour) : Kodi ne l'a pas encore lu
    assert setup.ensure_quiet_playback(path) == 'written'
    assert os.path.getmtime(path) == first
    # nouveau lancement de Kodi : les propriétés de la fenêtre Home sont vides, Kodi a lu le fichier
    home.clearProperty(setup.QUIET_WRITTEN)
    assert setup.ensure_quiet_playback(path) == 'active'
    assert not os.path.exists(path + '.raketa.tmp')


def test_user_file_is_not_rewritten_when_unreadable(tmp_path, home):
    path = str(tmp_path / 'advancedsettings.xml')
    broken = '<advancedsettings><cache>'
    open(path, 'w', encoding='utf-8').write(broken)
    assert setup.ensure_quiet_playback(path) == 'skipped'
    assert open(path, encoding='utf-8').read() == broken


def test_service_sets_it_at_every_start():
    source = open(SERVICE, encoding='utf-8').read()
    run = source[source.index('    def run(self):'):source.index('    def _sync_if_due(self):')]
    assert 'setup.ensure_quiet_playback()' in run
    assert run.index('ensure_quiet_playback') < run.index('self._loop()')


# --- Fin d'une vidéo : Kodi redemandait la date du fichier à son serveur, tout l'écran figé (2.25.1) ---------

QUIET = '  <playlistretries>-1</playlistretries>\n  <playlisttimeout>0</playlisttimeout>\n'


@pytest.mark.parametrize('mine', [
    '',
    '<advancedsettings version="1.0">\n%s</advancedsettings>\n' % QUIET,          # posé par la 2.25.0
    '<advancedsettings><videolibrary/></advancedsettings>',
    '<advancedsettings>\n<videolibrary a="1">\n<hideallitems>true</hideallitems></videolibrary></advancedsettings>'])
def test_a_finished_video_is_never_asked_again(mine):
    out = setup.quiet_advanced(mine)
    root = ET.fromstring(out.encode('utf-8'))
    assert root.findtext('videolibrary/dateadded') == '0' and len(root.findall('videolibrary')) == 1
    assert _values(out)[1:] == ('-1', '0') and out.count('<dateadded>') == 1
    assert ('hideallitems' in mine) == (root.findtext('videolibrary/hideallitems') == 'true')
    assert setup.quiet_advanced(out) == out


def test_the_date_rule_chosen_by_the_user_is_kept():
    mine = '<advancedsettings>\n%s<videolibrary><dateadded>2</dateadded></videolibrary></advancedsettings>' % QUIET
    assert setup.quiet_advanced(mine) == mine


def test_a_file_too_strange_to_edit_still_gets_the_rest():
    mine = '<advancedsettings><!-- <videolibrary> --><videolibrary></videolibrary></advancedsettings>'
    out = setup.quiet_advanced(mine)
    assert _values(out)[1:] == ('-1', '0') and 'dateadded' not in out
