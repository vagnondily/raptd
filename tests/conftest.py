# -*- coding: utf-8 -*-
import sys

import pytest


@pytest.fixture(autouse=True)
def _one_launch_per_test():
    """Dans Kodi, chaque lancement est un appel neuf de l'extension : aucun ne garde le numéro d'avant."""
    gui = sys.modules.get('xbmcgui')
    if gui is not None and type(gui).__name__ != 'module':
        gui.getCurrentWindowId = lambda: 10000          # faux Kodi : une seule page à l'écran
    yield
    player = sys.modules.get('raketa.player')
    if player is not None and hasattr(player, '_LAUNCH'):
        player._LAUNCH.update({'id': '', 'held': 0.0})
