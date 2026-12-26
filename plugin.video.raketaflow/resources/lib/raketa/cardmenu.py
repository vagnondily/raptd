# -*- coding: utf-8 -*-
"""Menu d'une carte (appui long sur un film, une série, un épisode).

Kodi ajoute toujours les siennes à nos entrées (« Lire », « Lire ensuite », « Placer en file d'attente »,
« Informations », « Marquer comme vu », « Ajouter aux favoris ») : douze lignes sans ordre, dont plusieurs
en double, et « Lire » y lance le titre sans passer par Raketa Flow. Le skin ne montre donc que les nôtres,
rangées par groupes : regarder, garder, ranger.

Le skin ne peut lire ici que les textes des boutons de Kodi (DialogContextMenu.xml). Les trois premières
« entrées », cachées, sont donc pour lui : le plan du menu (icône de chaque ligne, traits entre les groupes),
le titre et le sous-titre de la carte. Après un changement d'icône dans TABLE ou de MAX, relancer
tools/gen_cardmenu.py."""

SKIN = 'skin.raketaflow'
SKIN_FILE = 'special://skin/1080i/Includes_CardMenu.xml'
PLAN = 'raketa_card'          # début du plan : « raketa_card 0.play; 1.source; 2.add; -2 3.check; -3 »
HEAD = 3                      # entrées cachées : plan, titre, sous-titre
MAX = 10                      # lignes prévues dans le skin
NOTHING = 'Action(noop)'
OURS = 'raketa.menu'          # propriété d'une carte dont le menu est le nôtre (lue par addon.xml)

PLAY, SEASONS, PAGE, SOURCE, INSTALL = 33076, 33487, 33496, 32316, 32412
PAUSE, RESUME, RETRY, ERASE = 33077, 33078, 33079, 33080
QUEUE, LIST, DOWNLOAD, HOME = 32436, 32437, 33060, 32411
TV_ON, TV_OFF = 33239, 33240
MARKED_SEEN, MARKED_UNSEEN = 33500, 33501
SEEN, UNSEEN, TOP, OFF_LIST, OFF_ROW, OFF_TRAKT, OFF_USER = 33497, 33498, 32438, 32439, 33499, 33294, 33395

# (texte, icône, groupe), dans l'ordre du menu.
TABLE = (
    (PLAY, 'play', 1), (SEASONS, 'episodes', 1), (PAGE, 'info', 1), (SOURCE, 'source', 1),
    (PAUSE, 'pause', 1), (RESUME, 'play', 1), (RETRY, 'refresh', 1), (INSTALL, 'download', 1),
    (QUEUE, 'mylist', 2), (LIST, 'add', 2), (DOWNLOAD, 'download', 2), (HOME, 'home', 2),
    (TV_ON, 'star', 2), (TV_OFF, 'star', 2),
    (SEEN, 'check', 3), (UNSEEN, 'replay', 3), (TOP, 'up', 3), (OFF_LIST, 'delete', 3), (OFF_ROW, 'delete', 3),
    (OFF_TRAKT, 'delete', 3), (OFF_USER, 'delete', 3), (ERASE, 'delete', 3),
)
_ORDER = dict((row[0], n) for n, row in enumerate(TABLE))
_STATE = {}


def _our_skin():
    """L'apparence affichée sait lire le plan. Une mise à jour installe l'extension et l'apparence l'une
    après l'autre : entre les deux, l'ancienne montrerait le plan comme une entrée du menu."""
    if 'ours' not in _STATE:
        import xbmc
        import xbmcvfs
        _STATE['ours'] = xbmc.getSkinDir() == SKIN and bool(xbmcvfs.exists(SKIN_FILE))
    return _STATE['ours']


def ordered(entries):
    """Entrées [(numéro de texte, action)] ou [(numéro, action, mot à mettre dans le texte)] dans l'ordre
    du menu, sans doublon ni action vide."""
    seen, out = set(), []
    for entry in entries:
        if entry[1] and entry not in seen:
            seen.add(entry)
            out.append(entry)
    return sorted(out, key=lambda e: _ORDER[e[0]])


def plan(numbers):
    """Le menu décrit au skin : icône de chaque ligne, et un trait devant chaque nouveau groupe."""
    parts, before = [PLAN], None
    for row, number in enumerate(numbers):
        _text, icon, group = TABLE[_ORDER[number]]
        parts.append('%d.%s;' % (row, icon))
        if row and group != before:
            parts.append('-%d;' % row)
        before = group
    return ' '.join(parts)


def rows(title, subtitle, entries, translate, ours=True):
    """Ce que reçoit Kodi : [(texte, action)]. Autre skin que le nôtre : les entrées seules."""
    found = ordered(entries)
    items = [(translate(e[0]) % e[2] if len(e) > 2 else translate(e[0]), e[1]) for e in found]
    if not items or not ours or len(items) > MAX:
        return items
    return [(plan([e[0] for e in found]), NOTHING), (title or ' ', NOTHING), (subtitle or ' ', NOTHING)] + items


def put(item, title, subtitle, entries):
    from . import kodi
    tile(item)
    found = rows(title, subtitle, entries, kodi.T, _our_skin())
    if found:
        item.addContextMenuItems(found)
        item.setProperty(OURS, 'true')


def tile(item):
    """Tuile, dossier : pas de menu. Kodi y proposait seul « Ajouter aux favoris », des favoris à lui
    qu'aucune page du skin ne montre."""
    if _our_skin():
        from .ctxmenu import HIDE_PROPERTY
        item.setProperty(HIDE_PROPERTY, 'true')


def ask(title, subtitle, entries):
    """Le même menu, ouvert par un clic : [(numéro de texte, valeur)]. Renvoie la valeur choisie, ou None."""
    import xbmcgui
    from . import kodi
    found = ordered(entries)
    labels = [row[0] for row in rows(title, subtitle, entries, kodi.T, _our_skin())]
    picked = xbmcgui.Dialog().contextmenu(labels)
    picked = (-1 if picked is None else picked) - (len(labels) - len(found))
    return found[picked][1] if 0 <= picked < len(found) else None


def channel_entries(name, path, logo, favourite):
    """Chaîne TV de l'accueil ou de la recherche."""
    from . import titlepage
    return [(PLAY, path.startswith(titlepage.PLUGIN) and 'RunPlugin(%s)' % path),
            (TV_OFF if favourite else TV_ON, _run(a='tv_fav', n=name, i=logo))]


def _run(**params):
    from .catalog import plugin_url
    return 'RunPlugin(%s)' % plugin_url(**params)


def _number(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def heading(entry):
    """(titre, sous-titre) de la carte : « Orbite Noire », « S1 · É6 · Le retour »."""
    from . import kodi, titlepage
    if entry.get('kind') != 'episode':
        year = _number(entry.get('year'))
        return entry.get('title') or entry.get('label') or '', str(year) if year > 0 else ''
    params = titlepage._params(entry.get('path'))
    show = entry.get('tvshowtitle') or params.get('t') or entry.get('title') or ''
    season, episode = _number(entry.get('season') or params.get('s')), _number(entry.get('episode') or params.get('e'))
    parts = [kodi.T(33242) % (season, episode)] if episode else []
    name = entry.get('title') or ''
    if name and not name.startswith(show):
        parts.append(name)
    return show, u' · '.join(parts)


def title_entries(entry, page=True, seen=False, saving=True, queue=True, on_page=False):
    """Entrées d'un film, d'une série ou d'un épisode. page : un clic ouvre déjà sa page. seen : déjà vu.
    saving : proposer « À suivre » et « Ajouter à une liste » (pas depuis la liste elle-même) ; queue :
    « À suivre » (pas dans « Continuer », où le titre est déjà sous la main) ; on_page : épisode de la page de sa
    série, déjà ouverte."""
    from . import kodi, profiles, titlepage
    kind, path = entry.get('kind'), entry.get('path') or ''
    if kind not in ('movie', 'show', 'episode') or not path:
        return []
    params = titlepage._params(path)
    mine = path.startswith('%s?' % titlepage.PLUGIN) and params.get('a') == 'play'
    show = (entry.get('tvshowtitle') or (params.get('t') if mine else '')) if kind == 'episode' else ''
    title = entry.get('title') or entry.get('label') or ''
    if kind == 'episode' and show:
        title = '%s S%02dE%02d' % (show, _number(entry.get('season') or params.get('s')),
                                   _number(entry.get('episode') or params.get('e')))
    common = dict(k=kind, id=entry.get('tmdb') or '', t=title, y=entry.get('year') or '', u=path)
    menu, kids = [], profiles.is_kids()
    if show and on_page:
        pass
    elif show:
        url = titlepage.page_path(dict(entry, kind='show', title=show, path='', anime=params.get('an') == '1'))
        menu.append((SEASONS, url and 'RunPlugin(%s)' % url))
    elif not page:
        url = titlepage.page_path(entry)
        menu.append((PAGE if kind == 'movie' else SEASONS, url and 'RunPlugin(%s)' % url))
    elif kind == 'movie' and mine:
        menu.append((PLAY, 'RunPlugin(%s)' % path))           # sans passer par la page
    if saving and queue:
        menu.append((QUEUE, _run(a='queue_add', **common)))
    if kids:
        return menu                                           # profil Enfants : la page et « À suivre »
    if saving:
        menu.append((LIST, _run(a='list_add', **common)))
    if kind == 'show':
        return menu
    from . import episodes
    if kind == 'episode' and episodes.coming_day(entry.get('aired')):
        return menu                                           # pas encore sorti : rien à chercher
    if mine:
        menu.append((SOURCE, 'RunPlugin(%s)' % path.replace('?a=play', '?a=choose', 1)))
        menu.append((UNSEEN if seen else SEEN,
                     'RunPlugin(%s&v=%d)' % (path.replace('?a=play', '?a=seen', 1), 0 if seen else 1)))
    if kodi.setting_bool('dl_enabled', True):
        menu.append((DOWNLOAD, _run(a='dl_add', u=path)))
    return menu


def mark_seen(params):
    """« Marquer comme vu » / « pas vu » : la même marque que Raketa Flow pose à la fin d'une vidéo
    (icône sur l'affiche, « Continuer », « Nouveaux épisodes »)."""
    from . import kodi, listing, player
    info = player.work_from_params(params)[1]
    undo = params.get('v') == '0'
    try:
        if undo:
            player.resume_store().forget_watching(info['key'])
        else:
            fields = dict((k, v) for k, v in info.items() if k not in ('key', 'subtitle') and v not in ('', None))
            player.resume_store().mark_seen(info['key'], **fields)
    except (IOError, OSError) as error:        # box pleine : rien n'est noté, on ne dit pas le contraire
        listing.box_full(error, always=True)
        return
    # Dit avant de refaire les rangées : sur une petite box, l'icône de l'affiche met quelques secondes à changer.
    kodi.notify(kodi.T(MARKED_UNSEEN if undo else MARKED_SEEN), heading=info['title'], ms=2000)
    player.bump_continue_row()
