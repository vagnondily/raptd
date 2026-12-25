# -*- coding: utf-8 -*-
"""Rangée « Explorer » de l'accueil.

Le menu de gauche ne garde que l'essentiel (profil, recherche, accueil, films, séries, animés,
mes listes, TV, réglages). Les autres rubriques deviennent des tuiles de cette rangée. Une tuile
appelle a=goto : l'extension pose raketa.goto=<rubrique> sur la fenêtre Accueil, et le minuteur
raketa_goto du skin ouvre la rubrique avec les mêmes actions que le menu (Timers.xml).
"""
import os

# (rubrique, texte du nom) ; l'ordre est celui de la rangée.
TILES = (
    ('foryou', 33304),
    ('docs', 33305),
    ('replay', 33306),
    ('guide', 33307),
    ('vstream', 33308),
    ('extensions', 33309),
    ('mylist', 33310),
)
KEYS = tuple(key for key, _text in TILES)
# Cachées au profil Enfants (comme dans le menu).
ADULT_ONLY = ('docs', 'replay', 'guide', 'vstream', 'extensions', 'mylist')


def shown(kids=False, has_mylist=False):
    """Rubriques affichées : « Ma liste » seulement si Trakt passe par Elementum."""
    keys = []
    for key in KEYS:
        if kids and key in ADULT_ONLY:
            continue
        if key == 'mylist' and not has_mylist:
            continue
        keys.append(key)
    return keys


def tile_art(addon_path, key):
    path = os.path.join(addon_path, 'resources', 'media', 'explore', key + '.jpg')
    # Pas de fanart : l'image de fond de l'accueil reste sobre (propriété raketa.tile, FocusFanart).
    return {'landscape': path, 'thumb': path}


def row(handle, widget=False):
    import xbmcgui
    import xbmcplugin
    from . import cardmenu, kodi
    from .catalog import plugin_url
    home = xbmcgui.Window(10000)
    texts = dict(TILES)
    path = kodi.ADDON.getAddonInfo('path')
    for key in shown(kids=home.getProperty('raketa.kids') == '1',
                     has_mylist=bool(home.getProperty('raketa.trakt.elementum'))):
        item = xbmcgui.ListItem(kodi.T(texts[key]))
        item.setArt(tile_art(path, key))
        item.setProperty('raketa.tile', '1')
        cardmenu.tile(item)
        xbmcplugin.addDirectoryItem(handle, plugin_url(a='goto', id=key), item, False)
    xbmcplugin.setContent(handle, 'videos')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def goto(key):
    """Ouvre la rubrique d'une tuile (le minuteur raketa_goto du skin fait le reste)."""
    if key not in KEYS:
        return False
    import xbmcgui
    xbmcgui.Window(10000).setProperty('raketa.goto', key)
    return True
