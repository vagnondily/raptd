# -*- coding: utf-8 -*-
"""Menu d'une chaîne TV : un seul bouton favori (2.11.2).

Kodi ajoute de lui-même « Ajouter aux favoris » à côté de notre « Favori TV ». Ce sont ses favoris à
lui (une liste à part, que la TV de Raketa Flow n'utilise pas) : deux boutons favoris, dont un ne
sert à rien. Sur nos propres listes, la propriété « hide_add_remove_favourite » le retire. Sur la
TV de Kodi, aucune propriété ne peut être posée sur une chaîne : le skin montre donc ce menu dans sa
propre liste (Includes_CardMenu.xml), sans les entrées de Kodi qui n'ont pas de sens pour du direct.

Ici, on ne fait que lui donner deux textes : comment reconnaître notre bouton, et comment le nommer
(« Ajouter aux favoris TV » ou « Retirer des favoris TV »).
On ne touche JAMAIS aux boutons du menu depuis Python : Kodi les détruit à la fermeture du menu, et un
bouton lu juste à ce moment-là ferme Kodi net (jusqu'en 2.25.2 : appui long, puis Retour tout de suite).
Une chaîne de l'accueil ou de la recherche a le menu d'une carte (cardmenu.py) : rien à y ranger.
"""
import time

CONTEXT_MENU = 10106          # fenêtre du menu contextuel
FIRST_BUTTON = 1001           # Kodi recopie le bouton 1000 du skin en 1001, 1002…
MAX_BUTTONS = 20              # lignes que le skin sait montrer (une chaîne en a une douzaine)
POLL = 0.08                   # secondes entre deux regards là où un menu de chaîne peut s'ouvrir
IDLE = 0.5                    # ailleurs (vidéo, réglages…) : bien plus rarement, la box respire
HIDE_PROPERTY = 'hide_add_remove_favourite'   # lue par Kodi sur un élément de liste
# Textes de notre bouton (n° 32462) : le skin y reconnaît le menu d'une chaîne. Tous, et pas celui de la langue du
# moment : Kodi garde l'ancien texte quand on change de langue, et le menu n'était plus reconnu.
OURS = (('raketa.tvfav.ours', 'TV favourite (add / remove)'), ('raketa.tvfav.ours2', 'Favori TV (ajouter / retirer)'))
LABEL_PROPERTY = 'raketa.tvfav.label'         # ce qu'il affiche à la place (vide : pas encore connu)
# Textes de Kodi cachés sur une chaîne : ajouter / retirer des favoris (de Kodi), lire ensuite,
# placer en file d'attente, lire à partir de cet épisode, marquer comme vu / non vu.
KODI_HIDDEN = (14076, 14077, 10008, 13347, 13412, 16103, 16104)
# Fenêtres où l'on ouvre le menu d'une chaîne : l'accueil (rangée TV) et les pages TV.
CHANNEL_PAGES = ('Window.IsActive(%d) | Window.IsActive(Home) | Window.IsActive(TVChannels) | '
                 'Window.IsActive(TVGuide) | Window.IsActive(TVSearch)' % CONTEXT_MENU)


def favourite_label():
    """Le texte de notre bouton pour la chaîne choisie, ou '' si ce n'est pas une chaîne."""
    from . import tvfav
    from .kodi import T
    name = tvfav.current_name()
    if not name:
        return ''
    return T(33240) if tvfav.favourites().has(name) else T(33239)


def watch(should_stop, sleep=time.sleep):
    """Fil du service : quand un menu s'ouvre, dit au skin comment nommer notre bouton.
    Souvent là où le menu d'une chaîne peut s'ouvrir, rarement ailleurs (pendant une vidéo, rien
    ne peut s'ouvrir : une question deux fois par seconde suffit)."""
    import xbmc
    from .kodi import HOME
    HOME.clearProperty(LABEL_PROPERTY)
    for name, text in OURS:
        HOME.setProperty(name, text)
    handled = False
    while not should_stop():
        delay = IDLE
        if xbmc.getCondVisibility(CHANNEL_PAGES):
            delay = POLL
            if xbmc.getCondVisibility('Window.IsActive(%d)' % CONTEXT_MENU):
                if not handled:
                    handled = True
                    try:
                        HOME.setProperty(LABEL_PROPERTY, favourite_label())
                    except Exception as error:      # le skin garde « Favori TV (ajouter / retirer) »
                        xbmc.log('[plugin.video.raketaflow] Menu : %s' % error, xbmc.LOGDEBUG)
                sleep(delay)
                continue
        if handled:
            HOME.clearProperty(LABEL_PROPERTY)      # la prochaine chaîne ne montre pas l'état de celle-ci
        handled = False
        sleep(delay)
