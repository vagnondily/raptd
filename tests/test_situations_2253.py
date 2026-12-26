# -*- coding: utf-8 -*-
"""2.25.3 : défauts trouvés en suivant des situations entières (deux choses à la fois, box qui vieillit…)."""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings        # noqa: E402,F401
from test_play_2231 import _play_one                       # noqa: E402

from raketa import letgo, links, player                    # noqa: E402

FIXTURES = (home, settings)


# --- Un titre lancé pendant qu'un autre s'ouvre -----------------------------------------------------

@pytest.fixture
def two_launches(home, settings, monkeypatch):             # noqa: F811
    """Le premier lancement donne une vidéo à Kodi, puis perd la place pendant l'ouverture."""
    url = 'https://slow.test/v.mp4'
    monkeypatch.setattr(links, 'checked', lambda *a: ('ok', url, ''))
    monkeypatch.setattr(letgo, 'where', lambda address, *a: '443 1.1.1.1' if address == url else '443 2.2.2.2')
    world = types.SimpleNamespace(url=url, dropped=[], silent=True, other=lambda: None)
    monkeypatch.setattr(player, '_silent', lambda path: world.silent and path == url)
    monkeypatch.setattr(player, '_drop_silent_opening', lambda path, target=None: world.dropped.append((path, target)))

    def lost(*a, **k):
        home[player.LOADING_LAUNCH] = 'un autre'
        world.other()
        return False
    world.run = lambda: _play_one(monkeypatch, lost, lambda *a: False)
    return world


def test_the_title_clicked_since_does_not_wait_for_the_first_opening(two_launches, home):      # noqa: F811
    """Kodi restait 28 s sur la première vidéo ; la deuxième attendait qu'il soit libre."""
    # (l'autre titre a déjà noté son propre serveur : c'est celui du premier qu'il faut couper)
    two_launches.other = lambda: letgo.remember('https://other.test/w.mp4')
    out, _, stopped = two_launches.run()
    assert out is False and not stopped
    assert two_launches.dropped == [(two_launches.url, '443 1.1.1.1')]


def test_the_opening_of_the_other_title_is_never_cut(two_launches, home):                      # noqa: F811
    two_launches.other = lambda: home.update({player.OPENING: 'un autre'})
    two_launches.run()
    assert not two_launches.dropped


def test_drop_uses_the_server_of_the_video_that_is_left(home, monkeypatch):                    # noqa: F811
    home[letgo.HOST] = '443 2.2.2.2'
    letgo.drop('https://slow.test/v.mp4', '443 1.1.1.1')
    assert home[letgo.ORDER] == 'drop * 443 1.1.1.1'
    letgo.drop('https://slow.test/v.mp4')
    assert home[letgo.ORDER] == 'drop * 443 2.2.2.2'
