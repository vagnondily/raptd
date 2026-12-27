# -*- coding: utf-8 -*-
"""La box a-t-elle Internet ? Une rangée vide le vérifie, l'accueil le dit (« Pas de connexion »),
et le service relit les rangées vides dès que la connexion revient, sans rien toucher.

Une box rallumée après une coupure de courant n'a pas l'heure tant que le réseau ne la lui donne pas : tous les
sites en https la refusent alors (« certificat pas encore valable »), et rien ne dit que les liens sont morts.
Elle compte donc comme « pas encore connectée », avec son propre message."""
import datetime
import time

from . import kodi

NONET = 'raketa.nonet'            # non vide : pas d'Internet (texte des rangées vides du skin) ; 'date' : date fausse
SINCE = datetime.date(2026, 12, 27)     # jour de cette version : aucune box à l'heure n'est avant
BACK = 'raketa.nonet.back'        # la connexion est revenue, les rangées vides ne sont pas encore relues
CHECKED = 'raketa.nonet.at'       # dernière vérification : 16 rangées vides n'en font qu'une
EVERY = 20                        # s


def _publish(problem):
    if not problem:
        if kodi.HOME.getProperty(NONET):
            kodi.HOME.setProperty(BACK, '1')       # vu par un film ou un téléchargement : came_back le saura aussi
        kodi.HOME.clearProperty(NONET)
    elif kodi.HOME.getProperty(NONET) != problem:
        kodi.log('La date de la box est fausse (%s) : les sites la refusent' % datetime.date.today()
                 if problem == 'date' else 'Pas de connexion Internet')
        kodi.HOME.setProperty(NONET, problem)


def wrong_date(today=None):
    """La date de la box est d'avant la dernière donnée par TMDB, ou d'avant cette version. (Un jour d'écart est
    normal : à Hawaï, c'est encore hier.)"""
    try:
        from . import newepisodes
        known = max(newepisodes.last_day() or SINCE, SINCE)
    except Exception:
        known = SINCE
    return (known - (today or datetime.date.today())).days > 1


def problem():
    """'date', '1' (pas d'Internet) ou '' : ce que la dernière vérification a trouvé."""
    return kodi.HOME.getProperty(NONET)


def check(timeout=3, should_stop=lambda: False):
    """Vérifie maintenant et le publie. Vrai si Internet répond et que la box est à l'heure."""
    from . import stall
    try:
        found = '' if stall.online(timeout=timeout, should_stop=should_stop) else '1'
    except Exception:
        found = ''                    # doute : on n'accuse pas la connexion
    if not found and wrong_date():
        found = 'date'
    if not found or not should_stop():
        _publish(found)
    return not found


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
    if not kodi.HOME.getProperty(NONET) and not kodi.HOME.getProperty(BACK):
        return False
    if not check(should_stop=should_stop):
        return False
    kodi.HOME.clearProperty(BACK)
    kodi.log('Connexion Internet revenue, box à l\'heure')
    from . import homerows
    homerows.reread_empty()           # plateformes, listes Trakt, suggestions (le catalogue : service)
    return True
