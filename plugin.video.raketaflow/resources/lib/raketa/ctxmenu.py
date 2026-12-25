# -*- coding: utf-8 -*-
"""Menu d'une chaîne TV : un seul bouton favori (2.11.2).

Kodi ajoute de lui-même « Ajouter aux favoris » à côté de notre « Favori TV ». Ce sont ses favoris à
lui (une liste à part, que la TV de Raketa Flow n'utilise pas) : deux boutons favoris, dont un ne
sert à rien. Sur nos propres listes, la propriété « hide_add_remove_favourite » le retire. Sur la
TV de Kodi, aucune propriété ne peut être posée sur une chaîne : le service le cache donc dès que le
menu s'ouvre, et renomme le nôtre « Ajouter aux favoris TV » ou « Retirer des favoris TV ».
Une chaîne de l'accueil ou de la recherche a le menu d'une carte (cardmenu.py) : rien à y ranger.
Sur une chaîne, les entrées de Kodi qui n'ont pas de sens pour du direct partent aussi (« Marquer
comme vu », « Lire à partir de cet épisode », « Placer en file d'attente », « Lire ensuite »).
Le menu apparaît en fondu (skin) : on ne voit pas les boutons disparaître.
"""
import time

from .cardmenu import PLAN

CONTEXT_MENU = 10106          # fenêtre du menu contextuel
FIRST_BUTTON = 1001           # Kodi recopie le bouton 1000 du skin en 1001, 1002…
MAX_BUTTONS = 30
POLL = 0.08                   # secondes entre deux regards là où un menu de chaîne peut s'ouvrir
IDLE = 0.5                    # ailleurs (vidéo, réglages…) : bien plus rarement, la box respire
SETTLE = 1.0                  # le menu met un instant à créer ses boutons
HIDE_PROPERTY = 'hide_add_remove_favourite'   # lue par Kodi sur un élément de liste
# Textes de Kodi cachés sur une chaîne : ajouter / retirer des favoris (de Kodi), lire ensuite,
# placer en file d'attente, lire à partir de cet épisode, marquer comme vu / non vu.
KODI_HIDDEN = (14076, 14077, 10008, 13347, 13412, 16103, 16104)
# Fenêtres où l'on ouvre le menu d'une chaîne : l'accueil (rangée TV) et les pages TV.
CHANNEL_PAGES = ('Window.IsActive(%d) | Window.IsActive(Home) | Window.IsActive(TVChannels) | '
                 'Window.IsActive(TVGuide) | Window.IsActive(TVSearch)' % CONTEXT_MENU)


def plan(buttons, ours, kodi_labels):
    """buttons : [(id, libellé)] du menu ouvert. Renvoie (ids à cacher, id de notre bouton ou None).
    On ne touche au menu que s'il porte notre bouton (c'est alors une chaîne TV)."""
    our_id = next((cid for cid, label in buttons if label == ours), None)
    if our_id is None:
        return [], None
    return [cid for cid, label in buttons if label in kodi_labels], our_id


def next_focus(buttons, hidden, current):
    """Bouton à sélectionner si celui qui l'était va être caché : le suivant, sinon le précédent."""
    ids = [cid for cid, _ in buttons if cid not in hidden]
    if current not in hidden or not ids:
        return None
    after = [cid for cid in ids if cid > current]
    return after[0] if after else ids[-1]


def is_favourite():
    """La chaîne sur laquelle le menu est ouvert est-elle une favorite TV ?"""
    from . import tvfav
    name = tvfav.current_name()
    return bool(name) and tvfav.favourites().has(name)


def menu_open():
    """Le menu est-il ouvert, et pas en train de se fermer ? Kodi ne libère ses boutons qu'à la
    fin du fondu de fermeture (skin : 150 ms) et « Window.IsActive » devient faux dès son début :
    regardé juste avant chaque bouton touché, il garantit que ce bouton existe encore."""
    import xbmc
    return xbmc.getCondVisibility('Window.IsActive(%d)' % CONTEXT_MENU)


def tidy(is_open=menu_open):
    """Menu ouvert : cache le bouton favori de Kodi et nomme clairement le nôtre.
    Renvoie False si les boutons ne sont pas encore là (on réessaie).
    Chaque bouton est un objet de Kodi qui disparaît avec le menu : on ne le touche jamais sans
    avoir revu, juste avant, que le menu est encore ouvert (sinon Kodi peut planter)."""
    import xbmc
    import xbmcgui
    from .kodi import T
    favourite = is_favourite()            # lecture de fichier : avant de toucher aux boutons
    kodi_labels = set(xbmc.getLocalizedString(number) for number in KODI_HIDDEN) - {''}
    window = xbmcgui.Window(CONTEXT_MENU)
    buttons, by_id = [], {}
    for control_id in range(FIRST_BUTTON, FIRST_BUTTON + MAX_BUTTONS):
        if not is_open():
            return True                   # fermé entre-temps : plus rien à faire
        try:
            control = window.getControl(control_id)
        except (RuntimeError, TypeError):
            break
        label = control.getLabel()
        if control_id == FIRST_BUTTON and label.startswith(PLAN):
            return True                   # carte Raketa Flow : le skin ne montre que nos entrées
        buttons.append((control_id, label))
        by_id[control_id] = control
    if not buttons:
        return False
    hide, ours = plan(buttons, T(32462), kodi_labels)
    if ours is None:
        return True
    try:
        current = int(xbmc.getInfoLabel('System.CurrentControlId') or 0)
    except ValueError:
        current = 0
    target = next_focus(buttons, hide, current)
    for cid in hide:
        if not is_open():
            return True
        by_id[cid].setVisible(False)
    if target and is_open():
        window.setFocusId(target)
    if is_open():
        by_id[ours].setLabel(T(33240) if favourite else T(33239))
    return True


def watch(should_stop, clock=time.time, sleep=time.sleep):
    """Fil du service : regarde si un menu s'ouvre, le range une fois par ouverture.
    Souvent là où le menu d'une chaîne peut s'ouvrir, rarement ailleurs (pendant une vidéo, rien
    ne peut s'ouvrir : une question deux fois par seconde suffit)."""
    import xbmc
    handled, opened = False, 0.0
    while not should_stop():
        delay = IDLE
        if xbmc.getCondVisibility(CHANNEL_PAGES):
            delay = POLL
            if xbmc.getCondVisibility('Window.IsActive(%d)' % CONTEXT_MENU):
                if not handled:
                    opened = opened or clock()
                    try:
                        handled = tidy() or clock() - opened > SETTLE
                    except Exception as error:      # un menu fermé entre-temps : rien de grave
                        xbmc.log('[plugin.video.raketaflow] Menu : %s' % error, xbmc.LOGDEBUG)
                        handled = True
                sleep(delay)
                continue
        handled, opened = False, 0.0
        sleep(delay)
