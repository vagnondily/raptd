# -*- coding: utf-8 -*-
"""Chaînes TV favorites : en tête de la TV (groupe « ★ Favoris »), de l'accueil et de la recherche.

On les marque par le menu contextuel d'une chaîne (« Favori TV »). La liste M3U de Raketa Flow est
réécrite tout de suite (favoris en tête, groupe à part) ; la TV la relit un peu plus tard, quand
aucune chaîne n'est regardée, pour qu'une série de clics ne la redémarre qu'une fois.
"""
import json
import os
import re
import time

from . import textmatch

RELOAD_PROPERTY = 'raketa.tvfav.reload'   # heure à partir de laquelle la TV relit la liste
NAME_PROPERTY = 'raketa.channel'         # nom de la chaîne sur les éléments de la rangée TV (sans ★)
RELOAD_DELAY = 20                          # secondes après le dernier favori ajouté ou retiré
_GROUP = re.compile(r'group-title="([^"]*)"')


def key(name):
    """Nom comparable d'une chaîne (« TF1 HD », « TF1 (720p) » et « ★ TF1 HD » sont la même) : une
    autre version de la chaîne gardée par l'analyse reste favorite ; les noms non latins aussi."""
    from . import iptv
    return iptv.channel_key((name or '').lstrip(u'\u2605 ').strip())


class Favourites(object):
    """Liste ordonnée de chaînes favorites : [{'name', 'logo'}] dans un fichier JSON."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        try:
            with open(self.path, encoding='utf-8') as handle:
                data = json.load(handle)
            return [e for e in data if isinstance(e, dict) and e.get('name')]
        except (OSError, ValueError):
            return []

    def _save(self, items):
        from .store import _write
        _write(self.path, items)

    def items(self):
        return self._load()

    def names(self):
        return [e['name'] for e in self._load()]

    def has(self, name):
        wanted = key(name)
        return any(key(e['name']) == wanted for e in self._load())

    def toggle(self, name, logo=''):
        """Ajoute la chaîne (à la fin) ou la retire. Renvoie True si elle est maintenant favorite."""
        items = self._load()
        wanted = key(name)
        kept = [e for e in items if key(e['name']) != wanted]
        if len(kept) != len(items):
            self._save(kept)
            return False
        kept.append({'name': name, 'logo': logo or ''})
        self._save(kept)
        return True


def favourites_first(channels, names, label=lambda c: c.get('label', '')):
    """Les chaînes favorites d'abord (dans l'ordre des favoris), puis les autres dans leur ordre."""
    rank = dict((key(n), i) for i, n in enumerate(names))
    first = sorted((c for c in channels if key(label(c)) in rank), key=lambda c: rank[key(label(c))])
    return first + [c for c in channels if key(label(c)) not in rank]


# Ancien nom du groupe (l'emoji ⭐ n'existe pas dans la police du skin : carré vide à l'écran).
OLD_GROUPS = ('\u2b50 Favoris', '\u2b50 Favourites')


def mark_m3u(text, names, group):
    """Liste M3U réécrite : les favoris en tête et dans le groupe `group` (en plus de leur groupe).

    Les autres chaînes perdent ce groupe si elles l'avaient. Le reste du fichier ne change pas.
    """
    lines = (text or '').splitlines()
    header, blocks, current = [], [], None
    for line in lines:
        if line.startswith('#EXTINF'):
            current = [line]
            blocks.append(current)
        elif current is None:
            header.append(line)
        else:
            current.append(line)
            if line.strip() and not line.startswith('#'):
                current = None                      # adresse de la chaîne : bloc complet
    rank = dict((key(n), i) for i, n in enumerate(names))

    from .iptv import split_extinf

    def name_of(block):
        return split_extinf(block[0])[1].strip()

    def with_group(block, favourite):
        head = block[0]
        found = _GROUP.search(split_extinf(head)[0])
        groups = [g for g in (found.group(1).split(';') if found else [])
                  if g and g != group and g not in OLD_GROUPS]
        if favourite:
            groups.insert(0, group)
        value = ';'.join(groups)
        if found:
            attrs, title = split_extinf(head)
            attrs = attrs[:found.start()] + 'group-title="%s"' % value + attrs[found.end():]
            head = attrs + ',' + title
        elif value:
            attrs, title = split_extinf(head)
            head = '%s group-title="%s",%s' % (attrs, value, title)
        return [head] + block[1:]

    favourites = sorted((b for b in blocks if key(name_of(b)) in rank), key=lambda b: rank[key(name_of(b))])
    others = [b for b in blocks if key(name_of(b)) not in rank]
    out = list(header)
    for block in favourites:
        out.extend(with_group(block, True))
    for block in others:
        out.extend(with_group(block, False))
    return '\n'.join(out) + '\n'


# --- Côté Kodi ----------------------------------------------------------------------------------

def favourites():
    from . import kodi
    return Favourites(kodi.profile_path('tv_favourites.json'))   # chaînes communes à la maison


def group_label():
    from .kodi import T
    return T(32459)


def apply_to_list():
    """Réécrit la liste M3U de Raketa Flow et demande à la TV de la relire bientôt."""
    from . import iptvkodi, kodi
    m3u_path, _ = iptvkodi._paths()
    if not os.path.exists(m3u_path):
        return False
    text = iptvkodi._read_text(m3u_path)
    marked = mark_m3u(text, favourites().names(), group_label())
    if marked != text:
        with open(m3u_path, 'w', encoding='utf-8') as handle:
            handle.write(marked)
        kodi.HOME.setProperty(RELOAD_PROPERTY, str(time.time() + RELOAD_DELAY))
    return True


def reload_if_due():
    """Appelé par le service : la TV relit la liste une fois les clics finis, jamais pendant une chaîne."""
    from . import iptvkodi, kodi
    try:
        due = float(kodi.HOME.getProperty(RELOAD_PROPERTY) or 0)
    except ValueError:
        due = 0
    if not due or time.time() < due or iptvkodi._tv_playing():
        return
    kodi.HOME.clearProperty(RELOAD_PROPERTY)
    m3u_path, _ = iptvkodi._paths()
    epg = kodi.setting('iptv_epg').strip()
    guide = iptvkodi._guide_path()
    iptvkodi.configure_pvr(m3u_path, guide if os.path.exists(guide) else epg)
    kodi.log('Favoris TV : liste relue par la TV')


def toggle_from_context():
    """Menu contextuel d'une chaîne : favori ajouté ou retiré."""
    import sys
    import xbmc
    from . import kodi
    from .kodi import T
    item = sys.listitem
    name = (xbmc.getInfoLabel('ListItem.Property(%s)' % NAME_PROPERTY)
            or xbmc.getInfoLabel('ListItem.ChannelName') or item.getLabel())
    name = textmatch.strip_tags(name).lstrip(u'\u2605 ').strip()
    if not name:
        return
    logo = item.getArt('thumb') or item.getArt('icon') or xbmc.getInfoLabel('ListItem.Icon')
    added = favourites().toggle(name, logo)
    kodi.notify((T(32460) if added else T(32461)) % name)
    apply_to_list()
    _reload_home_row()
    xbmc.executebuiltin('Container.Refresh')


def _reload_home_row(rows=16):
    """Change l'adresse de la rangée « Chaînes TV » de l'accueil : Kodi la relit (étoiles, ordre)."""
    import xbmcgui
    home = xbmcgui.Window(10000)
    version = str(int(time.time()))
    for n in range(rows):
        name = 'raketa.r%d.path' % n
        path = home.getProperty(name)
        if 'a=tv_row' in path:
            home.setProperty(name, re.sub(r'&v=[^&]*', '', path) + '&v=' + version)
