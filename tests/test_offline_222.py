# -*- coding: utf-8 -*-
"""Box sans Internet : dite clairement, liens gardés, rangées relues au retour (2.22.0)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (modules de Kodi factices)
from test_french_and_rows_222 import _Home  # noqa: E402

from raketa import homerows, kodi, linkcheck, network, perf, player, stall  # noqa: E402

ROW = 'plugin://plugin.video.raketaflow/?a=row&id=movies_top&w=1'


@pytest.fixture
def home(monkeypatch):
    fake = _Home()
    monkeypatch.setattr(kodi, 'HOME', fake)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    return fake


def _internet(monkeypatch, up):
    calls = []
    monkeypatch.setattr(stall, 'online', lambda *a, **k: calls.append(1) or up[0])
    return calls


def test_many_empty_rows_check_the_connection_only_once(home, monkeypatch):
    up = [False]
    calls = _internet(monkeypatch, up)
    for n in range(12):
        homerows.served(ROW.replace('movies_top', 'row%d' % n), 0)
    assert len(calls) == 1 and home.getProperty(network.NONET)


def test_an_empty_row_with_a_working_connection_says_nothing_special(home, monkeypatch):
    _internet(monkeypatch, [True])
    homerows.served(ROW, 0)
    assert not home.getProperty(network.NONET)


def test_the_return_of_the_connection_is_noticed_once(home, monkeypatch):
    up = [False]
    calls = _internet(monkeypatch, up)
    assert not network.came_back() and not calls          # connexion jamais perdue : rien à vérifier
    network.check()
    assert not network.came_back()
    up[0] = True
    assert network.came_back() is True
    assert network.came_back() is False and not home.getProperty(network.NONET)


def test_empty_rows_reload_even_with_the_remote_in_the_rows(home, monkeypatch):
    monkeypatch.setattr(kodi, 'browsing_rows', lambda: True)
    full = ROW.replace('movies_top', 'shows_top')
    home.setProperty('raketa.r1.path', ROW)
    home.setProperty('raketa.r2.path', full)
    home.setProperty(homerows.NONE % homerows.key_of(ROW), '1')
    assert perf.reload_rows({'movies_top', 'shows_top'}) == {'shows_top'}
    assert 'raketa_new=' in home.getProperty('raketa.r1.path')
    assert home.getProperty('raketa.r2.path') == full     # la sélection y reste où elle est


def test_links_are_not_dead_when_the_box_has_no_connection():
    def no_dns(request, timeout):
        raise OSError('[Errno -2] Name or service not known')
    url = 'https://example.org/embed/1'
    assert linkcheck.check(url, opener=no_dns) == linkcheck.DEAD
    assert linkcheck.check(url, opener=no_dns, online=lambda: True) == linkcheck.DEAD
    assert linkcheck.check(url, opener=no_dns, online=lambda: False) == linkcheck.UNKNOWN


def test_the_connection_is_checked_once_for_all_links():
    calls = []
    cands = [{'media_url': 'https://example.org/%d' % n} for n in range(8)]

    def checker(url, timeout, online):
        return linkcheck.DEAD if online() else linkcheck.UNKNOWN
    linkcheck.check_all(cands, checker=checker, online=lambda: calls.append(1) or False)
    assert len(calls) == 1 and set(c['alive'] for c in cands) == {linkcheck.UNKNOWN}


def test_offline_answers_player_too(home, monkeypatch):
    _internet(monkeypatch, [False])
    assert player._offline() is True and home.getProperty(network.NONET)
