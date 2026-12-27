# -*- coding: utf-8 -*-
"""Extensions : rangées personnelles (n'importe quel dossier d'add-on) et add-ons conseillés."""
import sys
import time

import xbmc
import xbmcgui
import xbmcplugin

from . import cardmenu, kodi, store
from .kodi import T

ROWS = 6


def custom_rows():
    return store.CustomRows(kodi.profile_path('custom_rows.json'))


def publish_rows():
    """Copie les rangées perso dans des propriétés de l'accueil (section « Mes extensions »)."""
    rows = custom_rows().rows()
    shown = kodi.HOME.getProperty('raketa.section') == 'extensions'
    for n in range(1, ROWS + 1):
        row = rows[n - 1] if n <= len(rows) else {}
        kodi.HOME.setProperty('raketa.custom.r%d.label' % n, row.get('label', ''))
        kodi.HOME.setProperty('raketa.custom.r%d.path' % n, row.get('path', ''))
        kodi.HOME.setProperty('raketa.custom.r%d.style' % n, row.get('style', 'poster'))
        if shown:                        # rubrique à l'écran : ses rangées avaient été copiées au clic du menu
            for part in ('label', 'path', 'style'):
                kodi.HOME.setProperty('raketa.r%d.%s' % (n + 1, part),
                                      kodi.HOME.getProperty('raketa.custom.r%d.%s' % (n, part)))
    kodi.HOME.setProperty('raketa.custom.count', str(len(rows)))
    if xbmc.getSkinDir() == 'skin.raketaflow':
        xbmc.executebuiltin('Skin.SetBool(raketa_has_custom,%s)' % ('true' if rows else 'false'))


def widget_path(path):
    """Les listes Raketa ont une version « rangée » (w=1), plus légère."""
    if path.startswith('plugin://%s/' % kodi.ADDON_ID) and 'w=1' not in path:
        path += '&w=1' if '?' in path else '?w=1'
    return path


def add_from_context():
    """Menu contextuel « Ajouter à l'accueil Raketa » sur un dossier de n'importe quel add-on."""
    item = getattr(sys, 'listitem', None)
    if item is None:
        return
    kodi.screen_free()
    path, name = item.getPath(), item.getLabel()
    label = xbmcgui.Dialog().input(T(32400), name) or name
    style = xbmcgui.Dialog().select(T(32401), [T(32402), T(32403)])
    if style < 0:
        return
    if custom_rows().add(label, widget_path(path), 'wide' if style == 1 else 'poster'):
        kodi.notify(T(32404))
    publish_rows()
    kodi.notify(T(32405) % label)


def manage_rows():
    """Réglages > Mes extensions : renommer l'ordre, retirer une rangée."""
    while True:
        rows = custom_rows().rows()
        if not rows:
            xbmcgui.Dialog().ok(kodi.NAME, T(32406))
            return
        choice = xbmcgui.Dialog().select(T(32407), ['%d. %s' % (i + 1, r['label']) for i, r in enumerate(rows)])
        if choice < 0:
            return
        action = xbmcgui.Dialog().select(rows[choice]['label'], [T(32408), T(32409), T(32410)])
        if action == 0:
            custom_rows().move(choice, -1)
        elif action == 1:
            custom_rows().move(choice, 1)
        elif action == 2:
            custom_rows().remove(choice)
        publish_rows()


def list_addons(handle):
    """Mes extensions vidéo (en tuiles), puis les add-ons conseillés pas encore installés."""
    from . import partners
    installed = kodi.jsonrpc('Addons.GetAddons', {'type': 'xbmc.addon.video', 'enabled': True,
                                                  'properties': ['name', 'thumbnail', 'fanart', 'summary']}) or {}
    for addon in installed.get('addons') or []:
        if addon['addonid'] == kodi.ADDON_ID:
            continue
        item = kodi.card(addon.get('name') or addon['addonid'])
        item.setArt({'icon': addon.get('thumbnail'), 'thumb': addon.get('thumbnail'),
                     'poster': addon.get('thumbnail'), 'fanart': addon.get('fanart')})
        kodi.set_info(item, {'title': addon.get('name'), 'plot': addon.get('summary')})
        cardmenu.put(item, addon.get('name') or addon['addonid'], '', [
            (cardmenu.HOME, 'RunPlugin(plugin://%s/?a=custom_add_path&path=%s&label=%s)'
             % (kodi.ADDON_ID, quote('plugin://%s/' % addon['addonid']), quote(addon.get('name') or addon['addonid'])))])
        xbmcplugin.addDirectoryItem(handle, 'plugin://%s/' % addon['addonid'], item, True)
    for entry in partners.suggestions():
        item = kodi.card(T(32412) % entry['name'])
        if entry.get('icon'):
            item.setArt({'icon': entry['icon'], 'thumb': entry['icon']})
        # sans image, la tuile du skin affiche le nom en grand
        kodi.set_info(item, {'title': entry['name'], 'plot': entry.get('why', '')})
        url = 'plugin://%s/?a=partner_install&id=%s' % (kodi.ADDON_ID, entry['id'])
        cardmenu.put(item, entry['name'], '', [(cardmenu.INSTALL, 'RunPlugin(%s)' % url, entry['name'])])
        xbmcplugin.addDirectoryItem(handle, url, item, False)
    xbmcplugin.setContent(handle, 'addons')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def quote(text):
    try:
        from urllib.parse import quote_plus
    except ImportError:  # pragma: no cover
        from urllib import quote_plus
    return quote_plus(text)


def add_path(path, label):
    if custom_rows().add(label, widget_path(path), 'poster'):
        kodi.notify(T(32404))
    publish_rows()
    kodi.notify(T(32405) % label)


def reread():
    """Extension installée depuis sa tuile : « Installer : … » s'en va de la rangée à l'écran."""
    from . import homerows
    from .catalog import plugin_url
    homerows.reread('a=addons', plugin_url(a='addons', w=1, v=int(time.time() * 10) % 100000))
