# -*- coding: utf-8 -*-
"""Chaînes TV favorites : en tête de la TV (groupe « ★ Favoris »), de l'accueil et de la recherche.

On les marque par le menu contextuel d'une chaîne (« Ajouter aux favoris TV »). La liste M3U de
Raketa Flow est réécrite tout de suite (favoris en tête, groupe à part) ; la TV la relit plus tard,
une fois qu'on a quitté les pages TV et qu'aucune chaîne n'est regardée (2.11.2) : relire la TV vide
puis remplit la liste des chaînes, et la sélection repartait sur la chaîne 1 en pleine descente.
"""
import os
import re
import time

from . import store as files, textmatch

RELOAD_PROPERTY = 'raketa.tvfav.reload'   # heure à partir de laquelle la TV relit la liste
REASON_PROPERTY = 'raketa.tvfav.reason'   # pourquoi (journal)
NAME_PROPERTY = 'raketa.channel'         # nom de la chaîne sur les éléments de la rangée TV (sans ★)
RELOAD_DELAY = 20                          # secondes après le dernier favori ajouté ou retiré
_GROUP = re.compile(r'group-title="([^"]*)"')
_NUMBER = re.compile(r'tvg-chno="[^"]*"')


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
        data = files._read(self.path, [], getattr(self, 'strict', False))
        return [e for e in data if isinstance(e, dict) and e.get('name')] if isinstance(data, list) else []

    def _save(self, items):
        files._write(self.path, items)

    def items(self):
        return self._load()

    def names(self):
        return [e['name'] for e in self._load()]

    def has(self, name):
        wanted = key(name)
        return any(key(e['name']) == wanted for e in self._load())

    @files.changing
    def choose(self, group, wanted):
        """Choix fait dans un groupe : group = [(nom, logo)], wanted = numéros cochés. Les favorites des autres
        groupes ne changent pas."""
        ticked = set(key(group[i][0]) for i in wanted)
        in_group = set(key(name) for name, _logo in group)
        items = [e for e in self._load() if key(e['name']) not in in_group or key(e['name']) in ticked]
        have = set(key(e['name']) for e in items)
        items += [{'name': group[i][0], 'logo': group[i][1]} for i in wanted if key(group[i][0]) not in have]
        self._save(items)

    @files.changing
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
    if not rank:
        return list(channels)
    first, others = [], []
    for channel in channels:                     # (6 500 chaînes : chaque nom n'est réduit qu'une fois)
        place = rank.get(key(label(channel)))
        others.append(channel) if place is None else first.append((place, channel))
    return [c for _place, c in sorted(first, key=lambda pair: pair[0])] + others


# Ancien nom du groupe (l'emoji ⭐ n'existe pas dans la police du skin : carré vide à l'écran).
OLD_GROUPS = ('\u2b50 Favoris', '\u2b50 Favourites')


def mark_m3u(text, names, group):
    """Liste M3U réécrite : les favoris en tête et dans le groupe `group` (en plus de leur groupe).

    Les autres chaînes perdent ce groupe si elles l'avaient. Les numéros suivent le nouvel ordre.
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
    for number, block in enumerate(favourites + others, 1):
        block = with_group(block, number <= len(favourites))
        if favourites:
            # Kodi range la TV par numéro, pas dans l'ordre du fichier : sans ça, les ★ restaient à leur
            # place d'avant dans « Toutes les chaînes ».
            attrs, title = split_extinf(block[0])
            block[0] = _NUMBER.sub('tvg-chno="%d"' % number, attrs, count=1) + ',' + title
        out.extend(block)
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
    from . import iptvkodi, tvtools
    m3u_path, _ = iptvkodi._paths()
    if not os.path.exists(m3u_path):
        return False
    text = iptvkodi._read_text(m3u_path)
    tvtools.publish()          # favoris en tête, et toujours visibles même dans un pays décoché
    if iptvkodi._read_text(m3u_path) != text:
        reload_soon('favoris, chaînes masquées ou pays affichés', RELOAD_DELAY)
    return True


def reload_soon(reason, delay=0):
    """La TV relira sa liste dès qu'on aura quitté les pages TV (et au plus tôt dans `delay` s)."""
    from . import kodi
    kodi.HOME.setProperty(RELOAD_PROPERTY, str(time.time() + delay))
    kodi.HOME.setProperty(REASON_PROPERTY, reason)


def reload_if_due(in_use=None):
    """Appelé par le service : la TV relit la liste une fois les clics finis, jamais pendant une
    chaîne ni sur une page TV (la liste des chaînes repartirait en haut)."""
    from . import iptvkodi, kodi
    try:
        due = float(kodi.HOME.getProperty(RELOAD_PROPERTY) or 0)
    except ValueError:
        due = 0
    if not due or time.time() < due or (iptvkodi.tv_in_use() if in_use is None else in_use):
        return False
    kodi.HOME.clearProperty(RELOAD_PROPERTY)
    reason = kodi.HOME.getProperty(REASON_PROPERTY) or 'liste changée'
    kodi.HOME.clearProperty(REASON_PROPERTY)
    m3u_path, _ = iptvkodi._paths()
    # Une analyse finie pendant la visite de la TV attendait aussi sa relecture : celle-ci lit la
    # même liste et le même guide, donc une seule relance d'IPTV Simple (lourde sur une Mi Box).
    kodi.HOME.clearProperty(iptvkodi.TV_RELOAD)
    iptvkodi.configure_pvr(m3u_path, iptvkodi.current_guide())
    kodi.log('TV : liste relue (%s)' % reason)
    return True


def dress(item, name, path, logo, favourite, now=''):
    """Carte d'une chaîne (accueil, recherche) : son nom sans ★, et son menu."""
    from . import cardmenu, ctxmenu
    item.setProperty(NAME_PROPERTY, name)
    item.setProperty(ctxmenu.HIDE_PROPERTY, 'true')      # un seul bouton favori (le nôtre), même sur un autre skin
    cardmenu.put(item, name, now, cardmenu.channel_entries(name, path, logo, favourite))


def current_name(label=''):
    """Nom de la chaîne sélectionnée (celle du menu contextuel), sans ★ ni mise en forme."""
    from . import kodi
    name = (kodi.label('ListItem.Property(%s)' % NAME_PROPERTY)
            or kodi.label('ListItem.ChannelName') or label)
    return textmatch.strip_tags(name).lstrip(u'\u2605 ').strip()


def toggle_from_context():
    """Menu de Kodi sur une chaîne (pages TV) : favori ajouté ou retiré."""
    import sys
    from . import kodi
    kodi.screen_free()
    item = sys.listitem
    name, logo = item.getLabel(), item.getArt('thumb') or item.getArt('icon')
    toggle(current_name(name), logo or kodi.label('ListItem.Icon'))


def toggle(name, logo=''):
    """Chaîne ajoutée aux favoris TV ou retirée, avec un mot à l'écran."""
    import xbmc
    from . import kodi
    from .kodi import T
    if not name:
        return
    added = favourites().toggle(name, logo)
    from . import iptvkodi
    on_tv_page = iptvkodi.tv_in_use()
    # Sur une page TV, la liste n'est relue qu'en la quittant : on le dit, pour qu'on ne cherche pas
    # tout de suite la chaîne dans « ★ Favoris ».
    kodi.notify((T(32460) if added else T(32461)) % name, heading=T(33241) if on_tv_page else kodi.NAME,
                ms=4000 if on_tv_page else 3000)
    apply_to_list()
    _reload_home_row()
    # Les étoiles d'une liste Raketa Flow (recherche de chaînes…) ; jamais sur la TV de Kodi, dont la
    # liste ne change qu'une fois relue.
    if kodi.label('Container.FolderPath').startswith('plugin://plugin.video.raketaflow/'):
        xbmc.executebuiltin('Container.Refresh')


def _reload_home_row(rows=16):
    """Change l'adresse des chaînes de l'accueil (rangée « Chaînes TV », résultats d'une recherche) :
    Kodi les relit (étoiles, ordre, menu)."""
    import xbmcgui
    home = xbmcgui.Window(10000)
    version = str(int(time.time()))
    for n in range(rows):
        name = 'raketa.r%d.path' % n
        path = home.getProperty(name)
        if 'a=tv_row' in path or ('a=found' in path and 'c=tv' in path):
            home.setProperty(name, re.sub(r'&v=[^&]*', '', path) + '&v=' + version)
