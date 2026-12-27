# -*- coding: utf-8 -*-
"""Recherche rangée par catégories, sagas (les autres films d'une collection) et catalogue vStream.

La partie haute est pure (testable sans Kodi) ; l'affichage passe par les rangées du skin,
comme les rubriques du menu de gauche.
"""
from urllib.parse import quote

from . import textmatch, vstream

# Rangées de la recherche, dans l'ordre d'affichage.
CATS = ('movies', 'shows', 'anime', 'sagas', 'tv', 'sites')
STYLES = {'movies': 'poster', 'shows': 'poster', 'anime': 'poster', 'sagas': 'poster',
          'tv': 'wide', 'sites': 'wide'}
ROWS = 16                  # emplacements de rangées du skin (raketa.r1 … raketa.r16)
TV_LIMIT = 30


def is_animation(entry):
    genre = entry.get('genre') or ''
    if isinstance(genre, (list, tuple)):
        genre = ' '.join(genre)
    words = textmatch.fold(genre).split()
    return 'animation' in words or 'anime' in words or 'animes' in words


def split(movies, shows):
    """Films, séries et « animés et animation » (genre Animation de TMDB, films comme séries)."""
    out = {'movies': [], 'shows': [], 'anime': []}
    for entry in movies:
        if entry.get('kind') == 'movie':
            out['anime' if is_animation(entry) else 'movies'].append(entry)
    for entry in shows:
        if entry.get('kind') == 'show':
            out['anime' if is_animation(entry) else 'shows'].append(entry)
    return out


def search_paths(query):
    """Listes TMDB de vStream pour une recherche (gardées en cache : chaque rangée les relit).

    vStream décode le texte puis le colle tel quel dans l'adresse de TMDB : encodé une fois de plus,
    sinon « Fast & Furious » n'y cherchait que « Fast », et « #Alive » rien du tout."""
    text = quote(query, safe='')
    return {'movies': vstream.tmdb_url('showMovies', sSearch=text),
            'shows': vstream.tmdb_url('showSeries', sSearch=text),
            'sagas': vstream.tmdb_url('searchSagas', searchtext=text)}


def sagas_only(entries):
    return [e for e in entries if e.get('folder') and e.get('kind') == 'folder']


def match_channels(channels, query, limit=TV_LIMIT):
    """Chaînes dont le nom contient la recherche (« canal », « tvm », « france 2 »…)."""
    wanted = textmatch.fold(query)
    if not wanted:
        return []
    found = [(name, c) for name, c in ((textmatch.fold(c.get('label', '')), c) for c in channels) if wanted in name]
    found.sort(key=lambda pair: (not pair[0].startswith(wanted), pair[1].get('label', '')))
    return [c for _name, c in found[:limit]]


def saga_path(saga_id):
    """Films d'une collection TMDB, dans l'ordre de sortie (fonction showSagaMovies de vStream)."""
    return vstream.tmdb_url('showSagaMovies', siteUrl='collection/%s' % saga_id)


def other_parts(entries, tmdb):
    """Films de la saga sauf celui qu'on regarde."""
    return [e for e in entries if e.get('kind') == 'movie' and str(e.get('tmdb')) != str(tmdb)]


def next_part(entries, tmdb):
    """Le film qui suit celui-ci dans la saga (ordre de sortie), sinon None."""
    movies = [e for e in entries if e.get('kind') == 'movie']
    for index, entry in enumerate(movies):
        if str(entry.get('tmdb')) == str(tmdb):
            return movies[index + 1] if index + 1 < len(movies) else None
    return None


def row_plan(counts, labels):
    """[(catégorie, libellé, style)] des rangées non vides, « sur les sites » toujours en dernier."""
    plan = []
    for cat in CATS:
        if cat == 'sites' or counts.get(cat):
            label = labels[cat] % counts[cat] if '%d' in labels[cat] else labels[cat]
            plan.append((cat, label, STYLES[cat]))
    return plan[:ROWS]


# --- Côté Kodi -----------------------------------------------------------------------------

def _kodi():
    import xbmc
    from . import catalog, kodi, listing
    return xbmc, catalog, kodi, listing


def channels(query):
    xbmc, catalog, kodi, _ = _kodi()
    if not xbmc.getCondVisibility('PVR.HasTVChannels'):
        return []
    result = kodi.jsonrpc('PVR.GetChannels', {'channelgroupid': 'alltv',
                                              'properties': ['thumbnail', 'channelnumber']}) or {}
    from . import tvfav
    out = []
    found = tvfav.favourites_first(match_channels(result.get('channels') or [], query), tvfav.favourites().names())
    for channel in found:
        logo = channel.get('thumbnail') or ''
        out.append({'label': channel['label'], 'title': channel['label'], 'kind': 'channel',
                    'art': {'thumb': logo, 'icon': logo, 'landscape': logo},
                    'path': catalog.plugin_url(a='tv', id=channel['channelid'], n=channel['label'])})
    return out


def channel_paths():
    """{nom réduit: adresse} des chaînes que la TV de Kodi montre ({} tant qu'elle n'est pas prête)."""
    xbmc, catalog, kodi, _ = _kodi()
    if not xbmc.getCondVisibility('PVR.HasTVChannels'):
        return {}
    from . import tvfav
    result = kodi.jsonrpc('PVR.GetChannels', {'channelgroupid': 'alltv'}) or {}
    return dict((tvfav.key(c['label']), catalog.plugin_url(a='tv', id=c['channelid'], n=c['label']))
                for c in result.get('channels') or [])


def site_entries(query):
    """Recherche multi-sites de vStream (lente : seulement si on la choisit)."""
    _, catalog, kodi, _ = _kodi()
    out = []
    for cat, text, icon in ((vstream.CAT_MOVIES, kodi.T(32374), 'movies'),
                            (vstream.CAT_SERIES, kodi.T(32375), 'series'),
                            (vstream.CAT_ANIMES, kodi.T(32376), 'anime')):
        out.append({'label': text % query, 'title': text % query, 'kind': 'folder', 'folder': True,
                    'art': {'thumb': 'special://skin/media/icons/%s.png' % icon,
                            'icon': 'special://skin/media/icons/%s.png' % icon},
                    'path': catalog.plugin_url(a='browse', u=vstream.search_url(query, cat), n=text % query)})
    return out


def results(query, cat):
    """Éléments d'une rangée de recherche (les listes vStream viennent du cache)."""
    _, _, _, listing = _kodi()
    paths = search_paths(query)
    from . import profiles
    kids = profiles.is_kids()
    if kids and cat not in ('movies', 'shows', 'anime'):
        return []                                  # profil Enfants : ni chaînes, ni sites, ni sagas
    if cat in ('movies', 'shows', 'anime'):
        movies = listing.fetch(paths['movies'], True)[0] if cat != 'shows' else []
        shows = listing.fetch(paths['shows'], True)[0] if cat != 'movies' else []
        found = split(movies, shows)[cat]
        return profiles.kid_filter(found) if kids else found
    if cat == 'sagas':
        return sagas_only(listing.fetch(paths['sagas'], True)[0])
    if cat == 'tv':
        return channels(query)
    if cat == 'sites':
        return site_entries(query)
    return []


def counts_for(query, progress=lambda pct: None):
    """Nombre de résultats par catégorie (remplit le cache que les rangées reliront)."""
    counts = {}
    for step, cat in enumerate(('movies', 'shows', 'anime', 'sagas', 'tv')):
        progress(int(100 * step / 5))
        counts[cat] = len(results(query, cat))
    return counts


def show_rows(title, section, plan, path_for):
    """Affiche des rangées sur l'accueil du skin, comme une rubrique du menu de gauche."""
    xbmc, _, kodi, _ = _kodi()
    home = kodi.HOME
    home.setProperty('raketa.title', title)
    home.setProperty('raketa.depth', str(ROWS))         # peu de rangées : toutes chargées d'un coup
    home.clearProperty('raketa.touchmax')                 # mode tactile : toutes les catégories trouvées
    for n in range(1, ROWS + 1):
        if n <= len(plan):
            key, label, style = plan[n - 1]
            home.setProperty('raketa.r%d.label' % n, label)
            home.setProperty('raketa.r%d.path' % n, path_for(key))
            home.setProperty('raketa.r%d.style' % n, style)
        else:
            for part in ('label', 'path', 'style'):
                home.clearProperty('raketa.r%d.%s' % (n, part))
    from . import homerows
    homerows.from_the_start()                  # même rubrique, autre contenu
    home.setProperty('raketa.section', section)
    home.setProperty('raketa.jump', '1')
    xbmc.executebuiltin('ActivateWindow(Home)')


def search(query):
    """Recherche rangée par catégories : Films, Séries, Animés, Sagas, Chaînes TV, sites."""
    _, catalog, kodi, _ = _kodi()
    T = kodi.T
    bar = kodi.Bar(kodi.NAME, T(32370) % query)
    try:
        counts = counts_for(query, lambda pct: bar.update(pct, kodi.NAME, T(32370) % query))
    finally:
        bar.close()
    labels = {'movies': T(32377), 'shows': T(32378), 'anime': T(32379), 'sagas': T(32380),
              'tv': T(32381), 'sites': T(32382)}
    plan = row_plan(counts, labels)
    from . import profiles
    if profiles.is_kids():
        plan = [row for row in plan if row[0] != 'sites']      # profil Enfants : pas de sites vStream
        if not plan:                                           # (« essaie les sites » : aucun ici)
            kodi.notify(T(33401) if _lost(query) else T(33554).replace('%s', query), ms=4000)
            return
    elif len(plan) == 1:                                       # seulement « sur les sites »
        kodi.notify(T(33401) if _lost(query) else T(32371) % query, ms=4000)
    show_rows(T(32372) % query, 'search', plan,
              lambda cat: catalog.plugin_url(a='found', c=cat, q=query, w=1))


def _lost(query):
    """Rien trouvé, ou rien reçu ? « Aucun résultat » était dit même quand le réseau était lent.
    Seule la liste des films le dit : elle a toujours sa « page 2 » quand TMDB a répondu, alors que vStream
    rend une liste de séries vide dans les deux cas."""
    from . import listing
    return search_paths(query)['movies'] in listing.failed


# --- Sagas ---------------------------------------------------------------------------------

def saga_of(tmdb):
    """{'id', 'name', …} de la saga d'un film (fiche TMDB gardée 90 jours), sinon {}."""
    from . import suggest
    return suggest.details_for('movie', tmdb).get('saga') or {}


def saga_entries(saga_id):
    _, _, _, listing = _kodi()
    found = [e for e in listing.fetch(saga_path(saga_id), True)[0] if e.get('kind') == 'movie']
    from . import profiles
    return profiles.kid_filter(found) if profiles.is_kids() else found     # profil Enfants


def publish_saga(source):
    """Rangée « La saga X » de l'accueil, d'après le dernier film regardé (lue par le skin)."""
    _, catalog, kodi, _ = _kodi()
    saga = saga_of(source.get('tmdb')) if source and source.get('kind') == 'movie' else {}
    if not saga:
        kodi.HOME.clearProperty('raketa.saga.label')
        kodi.HOME.clearProperty('raketa.saga.path')
        return
    kodi.HOME.setProperty('raketa.saga.label', kodi.T(32385) % (saga.get('name') or source.get('title', '')))
    kodi.HOME.setProperty('raketa.saga.path', catalog.plugin_url(a='saga_row', id=saga['id'],
                                                                 x=source.get('tmdb'), w=1))


def next_in_saga(info):
    """Film suivant de la saga pour l'écran de fin (None si pas de saga ou dernier film)."""
    if info.get('kind') != 'movie' or not str(info.get('tmdb') or '').isdigit():
        return None
    saga = saga_of(info['tmdb'])
    if not saga:
        return None
    found = next_part(saga_entries(saga['id']), info['tmdb'])
    return found if found and released(found) and not _later_this_year(found) else None


def _later_this_year(entry):
    """Film de cette année : sa date (absente des listes) dit s'il est déjà sorti."""
    import time
    if entry.get('aired') or str(entry.get('year') or '') != str(time.localtime().tm_year):
        return False
    from . import episodes, suggest
    return bool(episodes.coming_day(suggest.details_for('movie', entry.get('tmdb')).get('released')))


def released(entry):
    """Le film est sorti (année, ou date quand elle est connue). « Avatar 4 » annoncé pour 2029 était
    proposé à la fin d'« Avatar 3 », sans aucun lien possible."""
    import time
    from . import episodes
    if episodes.coming_day(entry.get('aired')):
        return False
    year = str(entry.get('year') or '')
    return not year.isdigit() or int(year) <= time.localtime().tm_year


# --- Catalogue vStream -----------------------------------------------------------------------

# Menus de vStream montrés dans la rubrique « vStream » (le reste s'ouvre dans ses dossiers).
VSTREAM_MENUS = (
    ('cHome', 'showVOD', 32386), ('cHome', 'showDirect', 32387), ('cHome', 'showReplay', 32388),
    ('cHome', 'showMyVideos', 32389),
)


def vstream_menu_path(site, function):
    return vstream.url(site=site, function=function)
