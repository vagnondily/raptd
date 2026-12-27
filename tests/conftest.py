# -*- coding: utf-8 -*-
import os
import sys

import pytest


@pytest.fixture(autouse=True)
def _one_launch_per_test():
    """Dans Kodi, chaque lancement est un appel neuf de l'extension : aucun ne garde le numéro d'avant."""
    gui = sys.modules.get('xbmcgui')
    if gui is not None and type(gui).__name__ != 'module':
        gui.getCurrentWindowId = lambda: 10000          # faux Kodi : une seule page à l'écran
    xbmc = sys.modules.get('xbmc')
    if xbmc is not None and type(xbmc).__name__ != 'module' and 'executeJSONRPC' not in vars(xbmc):
        xbmc.executeJSONRPC = lambda text: '{}'         # rien à dire (kodi.seek passe alors par seekTime)
    kodi = sys.modules.get('raketa.kodi')
    if kodi is not None and not isinstance(kodi.PROFILE, str) and not hasattr(kodi, '_real_pending_path'):
        kodi._real_pending_path = kodi._pending_path     # faux Kodi sans dossier : aucun réglage en attente
        kodi._pending_path = lambda: kodi._real_pending_path() if isinstance(kodi.PROFILE, str) else os.devnull + '/x'
    yield
    player = sys.modules.get('raketa.player')
    if player is not None and hasattr(player, '_LAUNCH'):
        player._LAUNCH.update({'id': '', 'held': 0.0})
