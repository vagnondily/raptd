# -*- coding: utf-8 -*-
"""Touches de couleur de la télécommande (TV LG, quelques télécommandes Android).

Le raccourci clavier de Raketa Flow (perf.KEYMAP) envoie chaque touche ici (a=key&k=<couleur>) ;
on regarde ce qui est à l'écran et on fait l'action utile :

    hors vidéo   rouge = TV en direct   vert = Rechercher       jaune = Guide TV       bleu = Mes listes
    vidéo        rouge = Sous-titres    vert = Audio            jaune = Passer l'intro bleu = Épisode suivant
    TV en direct rouge = Sous-titres    vert = Audio            jaune = Guide TV       bleu = Chaînes

Le profil Enfants n'ouvre ni la TV ni le guide, comme le menu.

Une touche pressée pendant qu'une fenêtre attend une réponse (menu d'une affiche, « Reprendre ? »,
« Qui regarde ? », panneau des sous-titres…) ou pendant l'écran d'ouverture est ignorée : Kodi
refusait d'ouvrir la rubrique (bip) mais l'accueil changeait derrière. La page d'un titre est
fermée d'abord. Sous une autre apparence (assistant d'installation), Kodi fait ce qu'il fait d'habitude.
"""

import xbmc

from . import kodi
from .kodi import T

COLOURS = ('red', 'green', 'yellow', 'blue')
SKIN = 'skin.raketaflow'
# Ce que font les touches dans Kodi sans Raketa Flow (system/keymaps/keyboard.xml).
KODI_DEFAULT = {'red': 'ActivateWindow(TVChannels)', 'green': 'ActivateWindow(Videos)',
                'yellow': 'ActivateWindow(Music)', 'blue': 'ActivateWindow(Pictures)'}
NO_DIALOG = 9999        # xbmcgui.getCurrentWindowDialogId() sans fenêtre modale
OSD = 12901             # commandes du lecteur (fermées avant l'action)
TITLE_PAGE = 12003      # page d'un titre (movieinformation)
PLUGIN = 'plugin://plugin.video.raketaflow/?'
ADULT_ONLY = ('livetv', 'guide')

# Hors vidéo : rubrique ouverte par le minuteur raketa_goto du skin (mêmes actions que le menu).
MENU = {'red': 'livetv', 'green': 'search', 'yellow': 'guide', 'blue': 'lists'}


def action_for(colour, video=False, live=False, kids=False, intro=False, has_next=False):
    """Ce que fait une touche : ('goto', rubrique), ('run', commande Kodi), ('notify', n° de texte)
    ou None (touche inconnue)."""
    if colour not in COLOURS:
        return None
    if video or live:
        if colour == 'red':
            return ('run', 'RunPlugin(%sa=tracks&f=subs)' % PLUGIN)
        if colour == 'green':
            return ('run', 'RunPlugin(%sa=tracks&f=audio)' % PLUGIN)
        if live:
            return ('run', 'ActivateWindow(TVGuide)' if colour == 'yellow' else 'ActivateWindow(TVChannels)')
        if colour == 'yellow':
            return ('run', 'RunPlugin(%sa=skipintro)' % PLUGIN) if intro else ('notify', 33458)
        return ('run', 'RunPlugin(%sa=next)' % PLUGIN) if has_next else ('notify', 33459)
    target = MENU[colour]
    if kids and target in ADULT_ONLY:
        return ('notify', 33460)
    if target == 'search':
        return ('run', 'RunPlugin(%sa=search)' % PLUGIN)
    return ('goto', target)


def _state():
    cond = xbmc.getCondVisibility
    home = kodi.HOME
    playing = cond('Player.HasVideo')
    live = playing and cond('PVR.IsPlayingTV')
    shown = cond('Window.IsActive(fullscreenvideo)') or cond('Window.IsActive(fullscreenlivetv)') \
        or cond('Window.IsActive(videoosd)')
    return {'video': bool(playing and shown and not live),
            'live': bool(live and shown),
            'kids': home.getProperty('raketa.kids') == '1',
            'intro': bool(home.getProperty('raketa.intro.offer')) and not home.getProperty('raketa.intro.skipped')
                     and cond('VideoPlayer.Content(episodes)'),
            'has_next': bool(home.getProperty('raketa.next.url'))}


def _top_dialog():
    try:
        import xbmcgui
        return int(xbmcgui.getCurrentWindowDialogId())
    except Exception:
        return NO_DIALOG


def press(colour):
    """Touche de couleur pressée (a=key&k=<couleur>)."""
    if colour not in COLOURS:
        return False
    if xbmc.getSkinDir() != SKIN:
        xbmc.executebuiltin(KODI_DEFAULT[colour])
        return True
    if xbmc.getCondVisibility('Window.IsActive(startup)'):
        return False                    # écran d'ouverture : « Qui regarde ? » peut encore venir
    top = _top_dialog()
    if top not in (NO_DIALOG, OSD, TITLE_PAGE):
        return False                    # une fenêtre attend une réponse
    what = action_for(colour, **_state())
    if not what:
        return False
    kind, value = what
    if top == TITLE_PAGE and kind != 'notify':
        xbmc.executebuiltin('Dialog.Close(movieinformation,true)')
    if kind == 'notify':
        kodi.notify(T(value), ms=2500)
    elif kind == 'goto':
        kodi.HOME.setProperty('raketa.goto', value)
    else:
        xbmc.executebuiltin('Dialog.Close(videoosd)')
        if value.startswith('ActivateWindow(TV'):
            # guide ou chaînes ouverts depuis une chaîne : elle continue derrière, comme avec le
            # bouton Guide des commandes du lecteur (raketa.nobackstop, voir VideoFullScreen.xml)
            kodi.HOME.setProperty('raketa.nobackstop', '1')
        xbmc.executebuiltin(value)
    return True
