# -*- coding: utf-8 -*-
"""Mes chaînes : rechercher une chaîne, choisir ses chaînes principales, les chaînes à afficher ou
à masquer et les pays affichés.

L'analyse écrit toutes les chaînes qui marchent dans raketa-all.m3u ; la TV lit raketa.m3u, la
même liste sans les chaînes masquées ni les pays décochés. Changer un choix réécrit raketa.m3u
tout de suite, sans nouvelle analyse, et la TV la relit dès qu'aucune chaîne n'est regardée.
Les chaînes principales (favoris ★) restent toujours visibles.
"""
import os
import re

from . import iptv, iptvorg, store as files, textmatch, tvfav

UNKNOWN = '-'        # « pays inconnu » dans le filtre


# --- Sans Kodi ----------------------------------------------------------------------------------

def parse_blocks(text):
    """(lignes d'en-tête, [blocs]) : un bloc = #EXTINF, ses lignes #…, puis l'adresse."""
    header, blocks, current = [], [], None
    for line in (text or '').splitlines():
        if line.startswith('#EXTINF'):
            current = [line]
            blocks.append(current)
        elif current is None:
            header.append(line)
        else:
            current.append(line)
            if line.strip() and not line.startswith('#'):
                current = None
    return header, blocks


def block_info(block):
    """Nom, attributs, pays et premier groupe d'un bloc."""
    attrs_text, name = iptv.split_extinf(block[0])
    attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs_text))
    # le groupe des favoris (« ★ Favoris ») n'est pas un vrai groupe : celui d'après l'est
    groups = [g for g in (attrs.get('group-title') or '').split(';')
              if g and not g.startswith(u'\u2605') and g not in tvfav.OLD_GROUPS]
    return {'name': name.strip(), 'attrs': attrs, 'country': iptvorg.country_of({'attrs': attrs}) or UNKNOWN,
            'group': groups[0] if groups else '', 'key': tvfav.key(name)}


def channels_of(text):
    return [dict(block_info(b), block=b) for b in parse_blocks(text)[1]]


def block_url(block):
    lines = [line.strip() for line in block if line.strip() and not line.startswith('#')]
    return lines[-1] if lines else ''


def filter_m3u(text, hidden=(), countries=(), keep=(), dead=(), home=()):
    """La liste sans les chaînes masquées ni celles des pays non choisis.

    hidden : noms des chaînes masquées ; countries : codes des pays gardés (vide = tous ;
    UNKNOWN pour les chaînes sans pays) ; keep : noms toujours gardés (chaînes principales) ;
    dead : empreintes des adresses mortes sur cette box (retirées, sauf chaînes principales et
    chaînes des pays favoris `home`)."""
    hidden = set(tvfav.key(n) for n in hidden)
    keep = set(tvfav.key(n) for n in keep)
    countries = set(c.lower() for c in countries if c)
    dead = set(dead or ())
    home = set(c.lower() for c in home if c)
    header, blocks = parse_blocks(text)
    out = list(header)
    for block in blocks:
        info = block_info(block)
        if info['key'] in keep:
            out.extend(block)
            continue
        url = block_url(block)
        if dead and info['country'] not in home and iptv.url_key(url) in dead and not iptv.yt_live_id(url):
            continue                     # ne marche pas depuis cette box (retestée dans 3 jours)
        if info['key'] not in hidden and (not countries or info['country'] in countries):
            out.extend(block)
    return '\n'.join(out) + '\n'


def country_counts(channels, lang='fr'):
    """[(code, libellé, nombre)] : les pays présents, Madagascar et les plus fournis d'abord."""
    names = iptvorg.places(lang)
    counts = {}
    for channel in channels:
        counts[channel['country']] = counts.get(channel['country'], 0) + 1
    unknown = 'Sans pays' if lang == 'fr' else 'No country'
    ordered = sorted(counts.items(), key=lambda kv: (kv[0] != 'mg', kv[0] == UNKNOWN, -kv[1], kv[0]))
    return [(code, unknown if code == UNKNOWN else names.get(code, code.upper()), n) for code, n in ordered]


def group_counts(channels):
    """[(groupe, nombre)] dans l'ordre de la liste."""
    counts, order = {}, []
    for channel in channels:
        group = channel['group'] or '?'
        if group not in counts:
            order.append(group)
            counts[group] = 0
        counts[group] += 1
    return [(g, counts[g]) for g in order]


def search(channels, query):
    """Chaînes dont le nom (ou le groupe) contient tous les mots cherchés, sans accents."""
    words = textmatch.fold(query).split()
    if not words:
        return []
    found = []
    for channel in channels:
        text = textmatch.fold('%s %s' % (channel['name'], channel['group']))
        name = textmatch.fold(channel['name'])
        if all(w in text for w in words):
            # le nom qui commence par la recherche, puis le nom qui la contient, puis le groupe seul
            rank = 0 if name.startswith(words[0]) else 1 if all(w in name for w in words) else 2
            found.append((rank, channel))
    return [c for _, c in sorted(found, key=lambda entry: entry[0])]


class Choices(object):
    """Chaînes masquées et pays affichés, dans un fichier JSON commun à la maison."""

    def __init__(self, path):
        self.path = path

    def load(self, strict=False):
        """strict : lus pour être modifiés (fichier refusé un instant : une erreur, jamais des choix vides)."""
        data = files._read(self.path, {}, strict)
        if not isinstance(data, dict):
            data = {}
        return {'hidden': [n for n in data.get('hidden') or [] if isinstance(n, str)],
                'countries': sorted(set(iptv.country_code(c) for c in data.get('countries') or []
                                        if isinstance(c, str)))}

    def save(self, data):
        files._write(self.path, {'hidden': sorted(set(data.get('hidden') or []), key=lambda n: n.lower()),
                           'countries': list(data.get('countries') or [])})


def set_visible(hidden, channels, visible_keys):
    """Masquées après un choix fait dans un groupe : celles du groupe non cochées le deviennent,
    celles cochées ne le sont plus ; les autres groupes ne changent pas."""
    shown = set(visible_keys)
    in_group = set(c['key'] for c in channels)
    kept = [n for n in hidden if tvfav.key(n) not in in_group]
    return kept + [c['name'] for c in channels if c['key'] not in shown]


# --- Côté Kodi ----------------------------------------------------------------------------------

def _kodi():
    import xbmc
    import xbmcgui
    from . import iptvkodi, kodi
    return xbmc, xbmcgui, iptvkodi, kodi


def all_path():
    from . import kodi
    return kodi.profile_path('iptv', 'raketa-all.m3u')


def choices():
    from . import kodi
    return Choices(kodi.profile_path('tv_choices.json'))


def _all_text():
    """Toutes les chaînes de la dernière analyse (avant 2.7 : la liste de la TV elle-même)."""
    _, _, iptvkodi, _ = _kodi()
    text = iptvkodi._read_text(all_path())
    if text and text.strip():
        return text
    # Box mise à jour depuis une version d'avant : la liste de la TV devient la liste complète
    # (sans le groupe des favoris), pour qu'une chaîne masquée puisse revenir plus tard.
    if text is None and os.path.exists(all_path()):
        return ''                   # la box ne l'ouvre pas à cet instant : surtout ne pas la remplacer
    text = iptvkodi._read_text(iptvkodi._paths()[0]) or ''
    if text.strip():
        text = tvfav.mark_m3u(text, [], tvfav.group_label())
        iptv.write_text(all_path(), text)
    return text


def publish():
    """raketa.m3u = raketa-all.m3u moins les chaînes masquées et les pays décochés, favoris en tête.
    Renvoie le nombre de chaînes de la TV."""
    _, _, iptvkodi, _ = _kodi()
    m3u_path = iptvkodi._paths()[0]
    text = _all_text()
    if not text.strip():
        return 0
    data = choices().load()
    names = tvfav.favourites().names()
    try:
        dead, home = iptvkodi.dead_here_keys(), iptvkodi.favourite_countries()
    except Exception as error:
        kodi_log('Chaînes mortes sur cette box illisibles : %s' % error)
        dead, home = (), ()
    filtered = filter_m3u(text, data['hidden'], data['countries'], keep=names, dead=dead, home=home)
    if not parse_blocks(filtered)[1]:
        # Tout est masqué : une TV sans aucune chaîne resterait bloquée au démarrage (« PVR manager
        # is starting up »). Les choix sont gardés mais pas appliqués.
        kodi_log('Mes chaînes : tout serait masqué, la liste complète est gardée')
        filtered = text
    if names:
        filtered = tvfav.mark_m3u(filtered, names, tvfav.group_label())
    iptv.write_text(m3u_path, filtered)
    return len(parse_blocks(filtered)[1])


def own_without_country():
    """Nombre de chaînes de tes listes que « Pays affichés » cache parce que leur liste ne dit pas leur pays."""
    data = choices().load()
    if not data['countries'] or UNKNOWN in data['countries']:
        return 0
    known = set(tvfav.key(n) for n in data['hidden'] + tvfav.favourites().names())
    return sum(1 for c in channels_of(_all_text()) if c['country'] == UNKNOWN and c['key'] not in known
               and not c['attrs'].get('raketa-checked'))


def kodi_log(message):
    try:
        from . import kodi
        kodi.log(message)
    except Exception:
        pass


def apply_now():
    """Choix changé : la liste de la TV est réécrite, et relue une fois les pages TV quittées
    (jamais pendant qu'on fait défiler les chaînes : elle repartirait en haut)."""
    xbmc, _, _, kodi = _kodi()
    from . import iptvkodi
    count = publish()
    tvfav.reload_soon('chaînes choisies', 2)
    on_tv_page = iptvkodi.tv_in_use()
    kodi.notify(kodi.T(33199) % count, heading=kodi.T(33241) if on_tv_page else kodi.NAME,
                ms=4000 if on_tv_page else 3000)
    return count


def _lang():
    xbmc, _, _, _ = _kodi()
    return 'fr' if (xbmc.getLanguage(xbmc.ISO_639_1) or 'fr') == 'fr' else 'en'


def tools_menu():
    """Bouton « Mes chaînes » de la page TV."""
    xbmc, xbmcgui, iptvkodi, kodi = _kodi()
    T = kodi.T
    data = choices().load()
    countries = T(33193) if not data['countries'] else T(33194) % len(data['countries'])
    entries = [
        (T(33190), search_dialog),
        (T(33191), pick_main),
        ('%s  [COLOR mute]%s[/COLOR]' % (T(33192), T(33195) % len(data['hidden']) if data['hidden'] else ''),
         pick_hidden),
        ('%s  [COLOR mute]%s[/COLOR]' % (T(33196), countries), pick_countries),
        (T(32627), iptvkodi.iptv_pick),
        (T(33229), iptvkodi.check_now),
        (T(32068), lambda: iptvkodi.iptv_scan(background=True, interactive=True)),
        (T(32069), iptvkodi.iptv_report),
    ]
    if xbmc.getCondVisibility('PVR.HasRadioChannels'):       # Kodi range les radios d'une liste hors de la page TV
        entries.insert(1, (xbmc.getLocalizedString(19024),
                           lambda: xbmc.executebuiltin('ActivateWindow(RadioChannels)')))
    picked = xbmcgui.Dialog().select(T(33197), [label for label, _ in entries])
    if picked >= 0:
        entries[picked][1]()


def _channels_or_warn():
    _, xbmcgui, _, kodi = _kodi()
    channels = channels_of(_all_text())
    if not channels:
        xbmcgui.Dialog().ok(kodi.NAME, kodi.T(33198))
    return channels


def search_dialog(query=None):
    """Clavier, puis les chaînes trouvées dans le design Raketa Flow."""
    xbmc, xbmcgui, _, kodi = _kodi()
    if query is None:
        keyboard = xbmc.Keyboard('', kodi.T(33190))
        keyboard.doModal()
        if not keyboard.isConfirmed():
            return
        query = keyboard.getText().strip()
    if not query:
        return
    from .catalog import plugin_url
    xbmc.executebuiltin('ActivateWindow(Videos,%s,return)' % plugin_url(a='tv_search', q=query))


def _pick_group(channels, heading, counts_label):
    """Choix d'un groupe (Madagascar, Info, Sport…) ; renvoie ses chaînes, ou None si Retour."""
    _, xbmcgui, _, kodi = _kodi()
    groups = group_counts(channels)
    labels = [counts_label(g, n) for g, n in groups]
    picked = xbmcgui.Dialog().select(heading, labels)
    if picked < 0:
        return None
    group = groups[picked][0]
    return [c for c in channels if (c['group'] or '?') == group]


def pick_hidden():
    """Chaînes à afficher ou masquer, groupe par groupe (cochées = affichées)."""
    _, xbmcgui, _, kodi = _kodi()
    T = kodi.T
    channels = _channels_or_warn()
    if not channels:
        return
    store = choices()
    changed = False
    while True:
        data = store.load(strict=True)
        hidden = set(tvfav.key(n) for n in data['hidden'])
        group = _pick_group(channels, T(33192), lambda g, n: '%s  [COLOR mute]%d[/COLOR]' % (g, n))
        if group is None:
            break
        labels = ['%s  [COLOR mute]%s[/COLOR]' % (c['name'], c['attrs'].get('raketa-quality', '').strip('?'))
                  for c in group]
        preselect = [i for i, c in enumerate(group) if c['key'] not in hidden]
        picked = xbmcgui.Dialog().multiselect(T(33192), labels, preselect=preselect)
        if picked is None:
            continue
        data['hidden'] = set_visible(data['hidden'], group, [group[i]['key'] for i in picked])
        store.save(data)
        changed = True
    if changed:
        apply_now()


def pick_countries():
    """Pays affichés (tous cochés = pas de filtre). Les chaînes principales restent toujours."""
    _, xbmcgui, _, kodi = _kodi()
    T = kodi.T
    channels = _channels_or_warn()
    if not channels:
        return
    store = choices()
    data = store.load(strict=True)
    countries = country_counts(channels, _lang())
    chosen = set(data['countries'])
    labels = ['%s  [COLOR mute]%d[/COLOR]' % (label, n) for _, label, n in countries]
    preselect = [i for i, (code, _, _) in enumerate(countries) if not chosen or code in chosen]
    picked = xbmcgui.Dialog().multiselect(T(33196), labels, preselect=preselect)
    if picked is None or (sorted(picked) == preselect and preselect):
        return                               # rien changé
    if not picked:
        xbmcgui.Dialog().ok(kodi.NAME, T(33200))
        return
    # Un pays choisi dont aucune chaîne ne marche aujourd'hui n'est pas dans la fenêtre : il reste choisi.
    away = [code for code in data['countries'] if code not in [c for c, _, _ in countries]]
    data['countries'] = [] if len(picked) == len(countries) else [countries[i][0] for i in picked] + away
    store.save(data)
    apply_now()


def pick_main():
    """Mes chaînes principales (★) : en tête de la TV, de l'accueil et de la recherche, toujours
    visibles. Choisies groupe par groupe ; Madagascar est en premier."""
    _, xbmcgui, _, kodi = _kodi()
    T = kodi.T
    channels = _channels_or_warn()
    if not channels:
        return
    favourites = tvfav.favourites()
    changed = False
    while True:
        current = favourites.items()
        keys = set(tvfav.key(e['name']) for e in current)
        group = _pick_group(channels, T(33191), lambda g, n: '%s  [COLOR mute]%d[/COLOR]' % (g, n))
        if group is None:
            break
        labels = [c['name'] for c in group]
        preselect = [i for i, c in enumerate(group) if c['key'] in keys]
        picked = xbmcgui.Dialog().multiselect(T(33191), labels, preselect=preselect)
        if picked is None:
            continue
        wanted = set(group[i]['key'] for i in picked)
        in_group = set(c['key'] for c in group)
        items = [e for e in current if tvfav.key(e['name']) not in in_group or tvfav.key(e['name']) in wanted]
        have = set(tvfav.key(e['name']) for e in items)
        items += [{'name': group[i]['name'], 'logo': group[i]['attrs'].get('tvg-logo', '')}
                  for i in picked if group[i]['key'] not in have]
        favourites._save(items)
        changed = True
    if changed:
        apply_now()
        try:
            tvfav._reload_home_row()
        except Exception:
            pass


def direct_address(block):
    """Adresse d'une chaîne ouverte hors de la TV, avec les en-têtes que la TV envoie (User-Agent, Referer) : sans
    eux, son serveur la refusait."""
    from urllib.parse import urlencode
    url = block_url(block)
    if not url.lower().startswith('http'):
        return url
    base, headers = iptv.channel_headers({'url': url, 'extras': [line.strip() for line in block[1:-1]]})
    return '%s|%s' % (base, urlencode(headers)) if headers else base


def list_search(handle, query):
    """Résultats de « Rechercher une chaîne » : chaînes de la TV, lues par leur numéro Kodi."""
    import xbmcplugin
    _, _, _, kodi = _kodi()
    from . import discover
    found = discover.channels(query)
    if not found:
        # Un mot de rubrique (« musique ») qui n'est dans aucun nom, ou TV pas encore prête : les chaînes de la
        # liste (sans celles que tu as masquées ni les pays décochés, comme sur la TV).
        data = choices().load()
        from . import iptvkodi
        text = filter_m3u(_all_text(), data['hidden'], data['countries'], keep=tvfav.favourites().names(),
                          dead=iptvkodi.dead_here_keys(), home=iptvkodi.favourite_countries())
        on_tv = discover.channel_paths()
        for channel in search(channels_of(text), query)[:200]:
            if on_tv and tvfav.key(channel['name']) not in on_tv:
                continue                     # la TV est prête et ne la montre pas : pas de chaîne morte ici
            logo = channel['attrs'].get('tvg-logo', '')
            found.append({'label': channel['name'], 'title': channel['name'], 'kind': 'channel',
                          'art': {'thumb': logo, 'icon': logo, 'landscape': logo},
                          'path': on_tv.get(tvfav.key(channel['name'])) or direct_address(channel['block'])})
    from .router import _listitem, _end
    xbmcplugin.setPluginCategory(handle, '%s : %s' % (kodi.T(33190), query))
    favourites = tvfav.favourites()
    for entry in found:
        item = _listitem(entry)
        name = entry['label'].lstrip(u'★ ')
        tvfav.dress(item, name, entry['path'], (entry.get('art') or {}).get('thumb') or '', favourites.has(name))
        xbmcplugin.addDirectoryItem(handle, entry['path'], item, False)
    if not found:
        kodi.notify(kodi.T(33201) % query)
    _end(handle, 'videos', False)
