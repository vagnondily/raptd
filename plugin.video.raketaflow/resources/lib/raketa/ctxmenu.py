# -*- coding: utf-8 -*-
"""Menu d'une chaîne TV : un seul bouton favori (2.11.2).

Kodi ajoute de lui-même « Ajouter aux favoris » à côté de notre « Favori TV ». Ce sont ses favoris à
lui (une liste à part, que la TV de Raketa Flow n'utilise pas) : deux boutons favoris, dont un ne
sert à rien. Sur nos propres listes, la propriété « hide_add_remove_favourite » le retire. Sur la
TV de Kodi, aucune propriété ne peut être posée sur une chaîne : le service le cache donc dès que le
menu s'ouvre, et renomme le nôtre « Ajouter aux favoris TV » ou « Retirer des favoris TV ».
Sur une chaîne, les entrées de Kodi qui n'ont pas de sens pour du direct partent aussi (« Marquer
comme vu », « Lire à partir de cet épisode », « Placer en file d'attente », « Lire ensuite »).
Le menu apparaît en fondu (skin) : on ne voit pas les boutons disparaître.
"""
import time

CONTEXT_MENU = 10106          # fenêtre du menu contextuel
FIRST_BUTTON = 1001           # Kodi recopie le bouton 1000 du skin en 1001, 1002…
MAX_BUTTONS = 30
POLL = 0.06                   # secondes entre deux regards (le fondu du skin dure plus)
SETTLE = 1.0                  # le menu met un instant à créer ses boutons
HIDE_PROPERTY = 'hide_add_remove_favourite'   # lue par Kodi sur un élément de liste
# Textes de Kodi cachés sur une chaîne : ajouter / retirer des favoris (de Kodi), lire ensuite,
# placer en file d'attente, lire à partir de cet épisode, marquer comme vu / non vu.
KODI_HIDDEN = (14076, 14077, 10008, 13347, 13412, 16103, 16104)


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


def _buttons(window):
    found = []
    for control_id in range(FIRST_BUTTON, FIRST_BUTTON + MAX_BUTTONS):
        try:
            control = window.getControl(control_id)
        except (RuntimeError, TypeError):
            break
        found.append((control_id, control))
    return found


def is_favourite():
    """La chaîne sur laquelle le menu est ouvert est-elle une favorite TV ?"""
    from . import tvfav
    name = tvfav.current_name()
    return bool(name) and tvfav.favourites().has(name)


def tidy():
    """Menu ouvert : cache le bouton favori de Kodi et nomme clairement le nôtre.
    Renvoie False si les boutons ne sont pas encore là (on réessaie)."""
    import xbmc
    import xbmcgui
    from .kodi import T
    window = xbmcgui.Window(CONTEXT_MENU)
    controls = _buttons(window)
    if not controls:
        return False
    buttons = [(cid, control.getLabel()) for cid, control in controls]
    kodi_labels = set(xbmc.getLocalizedString(number) for number in KODI_HIDDEN) - {''}
    hide, ours = plan(buttons, T(32462), kodi_labels)
    if ours is None:
        return True
    by_id = dict(controls)
    current = next((cid for cid, _ in buttons if xbmc.getCondVisibility('Control.HasFocus(%d)' % cid)), None)
    target = next_focus(buttons, hide, current)
    for cid in hide:
        by_id[cid].setVisible(False)
    if target:
        window.setFocusId(target)
    by_id[ours].setLabel(T(33240) if is_favourite() else T(33239))
    return True


def watch(should_stop, clock=time.time, sleep=time.sleep):
    """Fil du service : regarde si un menu s'ouvre, le range une fois par ouverture."""
    import xbmc
    handled, opened = False, 0.0
    while not should_stop():
        if xbmc.getCondVisibility('Window.IsActive(%d)' % CONTEXT_MENU):
            if not handled:
                opened = opened or clock()
                try:
                    handled = tidy() or clock() - opened > SETTLE
                except Exception as error:      # un menu fermé entre-temps : rien de grave
                    xbmc.log('[plugin.video.raketaflow] Menu : %s' % error, xbmc.LOGDEBUG)
                    handled = True
        else:
            handled, opened = False, 0.0
        sleep(POLL)
