# -*- coding: utf-8 -*-
"""La box a-t-elle Internet ? Une rangée vide le vérifie, l'accueil le dit (« Pas de connexion »),
et le service relit les rangées vides dès que la connexion revient, sans rien toucher."""
import time

from . import kodi

NONET = 'raketa.nonet'            # non vide : pas d'Internet (texte des rangées vides du skin)
CHECKED = 'raketa.nonet.at'       # dernière vérification : 16 rangées vides n'en font qu'une
EVERY = 20                        # s


def _publish(online):
    if online:
        kodi.HOME.clearProperty(NONET)
    elif not kodi.HOME.getProperty(NONET):
        kodi.log('Pas de connexion Internet')
        kodi.HOME.setProperty(NONET, '1')


def check(timeout=3, should_stop=lambda: False):
    """Vérifie maintenant et le publie. Vrai si Internet répond."""
    from . import stall
    try:
        online = stall.online(timeout=timeout, should_stop=should_stop)
    except Exception:
        online = True                 # doute : on n'accuse pas la connexion
    if online or not should_stop():
        _publish(online)
    return online


def row_was_empty(now=None):
    """Une rangée venue d'Internet n'a rien reçu : est-ce la connexion ?"""
    now = time.time() if now is None else now
    try:
        last = float(kodi.HOME.getProperty(CHECKED) or 0)
    except ValueError:
        last = 0.0
    if 0 <= now - last < EVERY:
        return
    kodi.HOME.setProperty(CHECKED, str(now))
    check(timeout=2)


def came_back(should_stop=lambda: False):
    """Service : vrai une seule fois, quand Internet répond de nouveau."""
    if not kodi.HOME.getProperty(NONET):
        return False
    if not check(should_stop=should_stop):
        return False
    kodi.log('Connexion Internet revenue')
    from . import homerows
    homerows.reread_empty()           # plateformes, listes Trakt, suggestions (le catalogue : service)
    return True
