# -*- coding: utf-8 -*-
"""« Plateformes » : catalogues par service de streaming (Netflix, Prime Video, Hulu…), puis par genre.

Les titres viennent de TMDB (« discover » filtré par plateforme et par pays, via vStream) : on voit
ce qu'une plateforme propose, la lecture passe ensuite par les sources habituelles de Raketa Flow.
Les noms des plateformes ne servent qu'à nommer les catalogues : aucun logo n'est fourni.

La page d'une plateforme commence par ses listes Trakt (raketa/platlists.py).
On peut aussi ajouter ses listes Trakt ou TV Time (ex. trakt.tv/users/gagnes/lists/netflix,
tvtime.trakt.tv/lists/32385660) : chacune devient une tuile de « Listes Trakt », qui ouvre une page
« Films de la liste » / « Séries de la liste ». L'adresse d'un profil ajoute toutes ses listes.
Les titres sont relus à chaque mise à jour des rangées ; nom, nombre de titres et nouvelles listes
d'un profil sont vérifiés une fois par jour (refresh_lists_if_due).
"""
import datetime
import json
import os
import re
import time

# (clé, nom affiché, identifiants TMDB des offres, pays imposé, animés d'abord)
# Les identifiants « a|b » couvrent les deux offres d'une même plateforme (avec / sans pub).
PLATFORMS = (
    ('netflix', 'Netflix', '8|1796', '', False),
    ('prime', 'Prime Video', '119|9', '', False),
    ('disney', 'Disney+', '337', '', False),
    ('apple', 'Apple TV+', '350', '', False),
    ('canal', 'Canal+', '381', '', False),
    ('max', 'Max', '1899|384', '', False),
    ('paramount', 'Paramount+', '531', '', False),
    ('hulu', 'Hulu', '15', 'US', False),            # Hulu n'existe qu'aux États-Unis
    ('crunchyroll', 'Crunchyroll', '283', '', True),
)
REGIONS = ('FR', 'BE', 'CH', 'CA', 'US', 'GB', 'DE', 'ES', 'IT', 'MG')
DEFAULT_REGION = 'FR'
ROWS = 14
TMDB_ROWS = 11             # rangées TMDB d'une page, après celles de Trakt
SKIN_ROWS = 16             # rangées du skin (tools/gen_sections.py, ROWS)
PREFIX = 'raketa.platform.'
SECTION = 'platform'

# Textes (strings.po de l'extension)
POPULAR_MOVIES, POPULAR_SERIES, NEW_MOVIES, TOP_MOVIES = 33280, 33281, 33282, 33283
MOVIES_OF, SERIES_OF, TRAKT_LISTS_OF, ADD_TRAKT = 33284, 33285, 33286, 33287
LIST_MOVIES, LIST_SERIES, NEW_SERIES = 33292, 33293, 33296
TRAKT_MOVIES, TRAKT_SERIES, TRAKT_ANIME = 33507, 33508, 33509
POPULAR_ANIME, NEW_ANIME, TOP_ANIME, ANIME_MOVIES, ANIME_OF = 33297, 33298, 33299, 33300, 33301

# Genres des rangées (clés de taste.GENRES) : (type, genre)
MOVIE_GENRES = ('action', 'comedy', 'thriller')
SERIES_GENRES = ('drama', 'crime', 'scifi')
ANIME_GENRES = ('action', 'comedy', 'fantasy', 'drama')
KIDS_ROWS = (('movie', 'animation'), ('movie', 'family'), ('show', 'kids'), ('show', 'animation'),
             ('movie', 'adventure'), ('movie', 'fantasy'))

TRAKT_HOSTS = ('trakt.tv', 'app.trakt.tv', 'www.trakt.tv', 'tvtime.trakt.tv')
_TRAKT_PATH = re.compile(r'(?:^|/)users/([^/?#\s]+)/lists/([^/?#\s]+)')
_LIST_ID = re.compile(r'(?:^|/)lists/(\d+)(?=$|[/?#])')                     # TV Time, trakt.tv/lists/<id>
_USER_LISTS = re.compile(r'(?:^|/)(?:users|profile)/([^/?#\s]+)/lists/?(?=$|[?#])')   # tout un profil
REFRESH_EVERY = 24 * 3600
_META = '_meta'            # clé réservée du fichier des listes (dernière vérification)
_SHORT = re.compile(r'^([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+)$')


def platform(key):
    for entry in PLATFORMS:
        if entry[0] == key:
            return entry
    return None


def region_of(entry, region):
    """Pays des offres : celui imposé par la plateforme (Hulu → US), sinon le réglage."""
    region = str(region or '').strip().upper()
    if entry and entry[3]:
        return entry[3]
    return region if re.match(r'^[A-Z]{2}$', region) else DEFAULT_REGION


def _since(today, days=365):
    return (today - datetime.timedelta(days=days)).isoformat()


def _genre_ids(genre, kind):
    from .taste import GENRES
    movie, tv, _ = GENRES.get(genre, ('', '', 0))
    return movie if kind == 'movie' else tv


def _genre_text(genre):
    from .taste import GENRES
    return GENRES.get(genre, ('', '', 0))[2]


def _query(entry, region, kind, filters, kids=False):
    """(type, siteUrl, filtre TMDB) d'une rangée de la plateforme."""
    from .taste import KIDS_MOVIES, KIDS_SHOWS
    site = 'discover/tv' if kind == 'show' else 'discover/movie'
    parts = ['with_watch_providers=%s' % entry[2], 'watch_region=%s' % region_of(entry, region)]
    parts += list(filters)
    if kids and kind == 'movie':
        parts.append(KIDS_MOVIES)
    if kids and kind == 'show':
        parts.append(KIDS_SHOWS)
    return kind, site, '&'.join(parts)


POPULAR = ('sort_by=popularity.desc', 'vote_count.gte=20')


def _new(kind, today):
    field = 'first_air_date.gte' if kind == 'show' else 'primary_release_date.gte'
    return ('%s=%s' % (field, _since(today)), 'sort_by=popularity.desc', 'vote_count.gte=10')


def _top(kind):
    return ('sort_by=vote_average.desc', 'vote_count.gte=%d' % (200 if kind == 'show' else 500))


def plan(key, region=DEFAULT_REGION, kids=False, today=None):
    """Rangées de la page d'une plateforme : [(texte, texte du genre ou 0, type, site, filtre)].

    Les populaires et les nouveautés d'abord, puis un genre par rangée (les animés d'abord pour
    une plateforme d'animés ; seulement des rangées pour enfants sur un profil Enfants)."""
    entry = platform(key)
    if not entry:
        return []
    today = today or datetime.date.today()
    rows = []

    def add(text, genre_text, kind, filters):
        rows.append((text, genre_text) + _query(entry, region, kind, filters, kids))

    if kids:
        add(POPULAR_MOVIES, 0, 'movie', POPULAR)
        # Séries : TMDB n'a pas d'âge pour elles, seulement les genres Enfants (10762) et Familial (10751).
        add(POPULAR_SERIES, 0, 'show', ('with_genres=10762|10751',) + POPULAR)
        for kind, genre in KIDS_ROWS:
            ids = _genre_ids(genre, kind)
            if kind == 'show' and genre == 'animation':
                ids += ',10762'                 # (« Big Mouth » est aussi de l'animation)
            if ids:
                add(MOVIES_OF if kind == 'movie' else SERIES_OF, _genre_text(genre), kind,
                    ('with_genres=%s' % ids,) + POPULAR)
        return rows[:ROWS]
    if entry[4]:
        anime = ('with_genres=16',)
        add(POPULAR_ANIME, 0, 'show', anime + POPULAR)
        add(NEW_ANIME, 0, 'show', anime + _new('show', today))
        add(TOP_ANIME, 0, 'show', anime + _top('show'))
        add(ANIME_MOVIES, 0, 'movie', anime + POPULAR)
        for genre in ANIME_GENRES:
            ids = _genre_ids(genre, 'show')
            add(ANIME_OF, _genre_text(genre), 'show', ('with_genres=16,%s' % ids,) + POPULAR)
        add(POPULAR_SERIES, 0, 'show', ('without_genres=16',) + POPULAR)
        add(POPULAR_MOVIES, 0, 'movie', ('without_genres=16',) + POPULAR)
        return rows[:TMDB_ROWS]
    add(POPULAR_MOVIES, 0, 'movie', POPULAR)
    add(POPULAR_SERIES, 0, 'show', POPULAR)
    add(NEW_MOVIES, 0, 'movie', _new('movie', today))
    add(NEW_SERIES, 0, 'show', _new('show', today))
    add(TOP_MOVIES, 0, 'movie', _top('movie'))
    for genre in MOVIE_GENRES:
        add(MOVIES_OF, _genre_text(genre), 'movie', ('with_genres=%s' % _genre_ids(genre, 'movie'),) + POPULAR)
    for genre in SERIES_GENRES:
        add(SERIES_OF, _genre_text(genre), 'show', ('with_genres=%s' % _genre_ids(genre, 'show'),) + POPULAR)
    return rows[:TMDB_ROWS]


# --- Listes Trakt -------------------------------------------------------------------------------

def parse_trakt(text):
    """Chemin Trakt d'une adresse de liste ou de profil, ou None.

    - « lists/<id> » : tvtime.trakt.tv/lists/32385660?name=…, trakt.tv/lists/<id>, ou une adresse
      de liste dont le nom est un numéro ;
    - « users/<compte>/lists/<liste> » : trakt.tv/users/x/lists/y, app.trakt.tv/… ;
    - « users/<compte>/lists » : un profil entier (trakt.tv/users/x/lists, tvtime.trakt.tv/profile/x/lists) ;
    - « x/y » : raccourci de users/x/lists/y.
    Une adresse d'un autre site est refusée."""
    text = str(text or '').strip()
    if not text:
        return None
    lower = text.lower()
    if '://' in text or lower.startswith(TRAKT_HOSTS):
        host = re.sub(r'^[a-z]+://', '', lower).split('/', 1)[0].split('?', 1)[0]
        if host not in TRAKT_HOSTS:
            return None
    match = _LIST_ID.search(text)
    if match:
        return 'lists/%s' % match.group(1)
    match = _TRAKT_PATH.search(text)
    if match:
        return 'users/%s/lists/%s' % (match.group(1), match.group(2))
    match = _USER_LISTS.search(text)
    if match:
        return 'users/%s/lists' % match.group(1)
    if '/' in text and '.' not in text.split('/', 1)[0]:
        short = _SHORT.match(text)
        if short and short.group(1) not in ('lists', 'users', 'profile'):
            return 'users/%s/lists/%s' % (short.group(1), short.group(2))
    return None


def is_profile(path):
    return bool(re.match(r'^users/[^/]+/lists$', path or ''))


def name_hint(text):
    """Nom donné dans l'adresse (TV Time : « ?name=Amazon+Prime+Shows »), sinon ''."""
    try:
        from urllib.parse import parse_qs, urlsplit
    except ImportError:              # pragma: no cover (Kodi 18)
        from urlparse import parse_qs, urlsplit
    query = urlsplit(str(text or '').strip()).query
    names = parse_qs(query).get('name') or ['']
    return names[0].strip()


def trakt_items_path(list_info, kind):
    """Adresse vStream (siteUrl de getTrakt) des films ou des séries d'une liste Trakt.

    Avec l'identifiant chiffré, la liste se lit sans connexion à Trakt (« lists/<id> ») ;
    sinon on passe par le compte (vStream demande alors sa connexion Trakt)."""
    suffix = '/items/%s' % ('movie' if kind == 'movie' else 'show')
    if str(list_info.get('id') or '').isdigit():
        return 'lists/%s%s' % (list_info['id'], suffix)
    return list_info['path'] + suffix


def list_key(path):
    return 'trakt:' + path


# --- Kodi ---------------------------------------------------------------------------------------

def _kodi():
    import xbmc
    from . import kodi
    return xbmc, kodi


def region():
    _, kodi = _kodi()
    return kodi.setting('providers_region', DEFAULT_REGION) or DEFAULT_REGION


def trakt_store():
    from . import store
    _, kodi = _kodi()
    return store.JsonDict(kodi.user_path('trakt_lists.json'))


def trakt_lists():
    """Listes Trakt ajoutées (pas les profils suivis), les plus anciennes d'abord."""
    lists = trakt_store().all()
    return sorted((item for key, item in lists.items()
                   if key != _META and isinstance(item, dict) and not item.get('profile')),
                  key=lambda item: item.get('added', 0))


def trakt_profiles():
    """Profils suivis : leurs nouvelles listes s'ajoutent seules."""
    return [item for key, item in trakt_store().all().items()
            if key != _META and isinstance(item, dict) and item.get('profile')]


def tile_art(key):
    _, kodi = _kodi()
    path = os.path.join(kodi.ADDON.getAddonInfo('path'), 'resources', 'media', 'platforms', key + '.jpg')
    # Pas de fanart ; la tuile porte aussi la propriété raketa.tile (list_row), que l'image de
    # fond de l'accueil ignore (FocusFanart) : sinon le nom s'afficherait en grand, flou.
    return {'landscape': path, 'thumb': path}


def list_row(handle, widget):
    """Rangée « Plateformes » (Accueil, Mes listes) : une tuile par plateforme."""
    import xbmcgui
    import xbmcplugin
    from . import cardmenu
    from .catalog import plugin_url
    for key, name, _ids, _region, _anime in PLATFORMS:
        item = xbmcgui.ListItem(name)
        item.setArt(tile_art(key))
        item.setProperty('raketa.platform', key)
        item.setProperty('raketa.tile', '1')
        cardmenu.tile(item)
        xbmcplugin.addDirectoryItem(handle, plugin_url(a='platform', id=key), item, False)
    xbmcplugin.setContent(handle, 'videos')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def _account_linked():
    """Compte Trakt relié dans vStream ? (jamais le jeton lui-même)"""
    try:
        import xbmcaddon
        from . import vstream
        return bool(xbmcaddon.Addon(vstream.ADDON_ID).getSetting('bstoken'))
    except Exception:
        return False


def trakt_row(handle, widget):
    """Rangée « Listes Trakt » de « Mes listes » : les listes ajoutées, celles du compte, « Ajouter »."""
    import xbmcgui
    import xbmcplugin
    from . import cardmenu, profiles, vstream
    from .catalog import plugin_url
    _, kodi = _kodi()
    for info in trakt_lists():
        item = xbmcgui.ListItem(info.get('name') or info['path'])
        item.setArt({'icon': 'special://skin/media/icons/mylist.png',
                     'thumb': 'special://skin/media/icons/mylist.png'})
        cardmenu.put(item, info.get('name') or info['path'], 'Trakt', [
            (cardmenu.OFF_TRAKT, 'RunPlugin(%s)' % plugin_url(a='trakt_list_remove', id=info['path']))])
        xbmcplugin.addDirectoryItem(handle, plugin_url(a='platform', id=list_key(info['path'])), item, False)
    if _account_linked() and not profiles.is_kids():
        # Listes de ton compte Trakt et listes que tu y as aimées : ouvertes comme des dossiers. vStream ne
        # montre que les listes qui ont des films (sCat 1) ou des séries (sCat 2) : une tuile pour chaque.
        for text_id, old_id, site_url, cat in ((33526, 33510, 'users/me/lists', '1'),
                                               (33527, 33510, 'users/me/lists', '2'),
                                               (33528, 33511, 'users/likes/lists', '1'),
                                               (33529, 33511, 'users/likes/lists', '2')):
            name = kodi.T(text_id) or kodi.T(old_id)        # (mise à jour : textes pas encore relus par Kodi)
            item = xbmcgui.ListItem(name)
            item.setArt({'icon': 'special://skin/media/icons/person.png',
                         'thumb': 'special://skin/media/icons/person.png'})
            cardmenu.tile(item)
            path = vstream.url(site='cTrakt', function='getLists', siteUrl=site_url, sCat=cat)
            xbmcplugin.addDirectoryItem(handle, plugin_url(a='browse', u=path, n=name), item, True)
    item = xbmcgui.ListItem(kodi.T(ADD_TRAKT))
    item.setArt({'icon': 'special://skin/media/icons/list.png', 'thumb': 'special://skin/media/icons/list.png'})
    # Profils suivis : pas de tuile à eux, on arrête de les suivre depuis l'appui long sur « Ajouter ».
    cardmenu.put(item, kodi.T(ADD_TRAKT), '', [
        (cardmenu.OFF_USER, 'RunPlugin(%s)' % plugin_url(a='trakt_list_remove', id=info['path']),
         info.get('name', info['path'])) for info in trakt_profiles()])
    xbmcplugin.addDirectoryItem(handle, plugin_url(a='trakt_list_add'), item, False)
    xbmcplugin.setContent(handle, 'videos')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def _text(text_id, genre_text):
    _, kodi = _kodi()
    label = kodi.T(text_id)
    if genre_text:
        label = label % kodi.T(genre_text)
    return label


def lists_row(handle, key):
    """Rangée « Listes Trakt : Netflix » : une tuile par liste trouvée, la meilleure d'abord."""
    import xbmcgui
    import xbmcplugin
    from . import cardmenu, platlists
    from .catalog import plugin_url
    found = platlists.lists_of(key)
    for info in found:
        count = info.get('count') or 0
        item = xbmcgui.ListItem(info.get('name') or info['id'], _kodi()[1].T(33512).replace('%d', str(count)) if count else '')
        item.setArt({'icon': 'special://skin/media/icons/mylist.png',
                     'thumb': 'special://skin/media/icons/mylist.png'})
        cardmenu.tile(item)
        xbmcplugin.addDirectoryItem(handle, plugin_url(a='platform', id=list_key('lists/%s' % info['id']),
                                                       n=info.get('name') or ''), item, False)
    xbmcplugin.setContent(handle, 'videos')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    return len(found)


LIST_PAGES = 5               # pages Trakt d'une de « Mes listes » (100 titres par rangée)


def _named(text, name):
    """« Trakt · Films %s » avec le nom. Juste après une mise à jour, Kodi ne connaît pas encore les
    nouveaux textes : la page s'ouvre quand même (« not all arguments converted » l'en empêchait)."""
    return text.replace('%s', name) if '%s' in (text or '') else name


def rows_for(key, name=''):
    """[(titre, adresse, style)] des rangées d'une plateforme ou d'une liste Trakt."""
    from . import profiles, vstream
    from .catalog import plugin_url
    _, kodi = _kodi()
    if key.startswith('trakt:'):
        path = key[len('trakt:'):]
        info = trakt_store().get(path)
        if not info:
            # Liste trouvée pour une plateforme : pas dans « Mes listes », son numéro suffit.
            number = re.match(r'^lists/(\d+)$', path)
            if not number:
                return '', []
            info = {'path': path, 'id': number.group(1), 'name': name}
        rows = []
        order = ((LIST_MOVIES, 'movie', '1'), (LIST_SERIES, 'show', '2'))
        if re.search(r'\b(?:shows?|s[eé]ries?|animes?)\b', info.get('name') or '', re.I):
            order = order[::-1]                 # « Netflix Shows » : ses séries d'abord
        for text_id, kind, cat in order:
            path = vstream.url(site='cTrakt', function='getTrakt', siteUrl=trakt_items_path(info, kind), sCat=cat)
            # (une page Trakt = 20 titres : la rangée s'arrêtait là, sans rien dire)
            rows.append((kodi.T(text_id), plugin_url(a='browse', u=path, w=1, pages=LIST_PAGES), 'poster'))
        return info.get('name') or info['path'], rows
    entry = platform(key)
    if not entry:
        return '', []
    rows = []
    if not profiles.is_kids():
        # Les listes Trakt de la plateforme d'abord : elles étaient en 12e rangée, hors de portée.
        kinds = ((TRAKT_ANIME, 'show'),) if entry[4] else ((TRAKT_SERIES, 'show'), (TRAKT_MOVIES, 'movie'))
        for text_id, kind in kinds:
            rows.append((_named(kodi.T(text_id), entry[1]), plugin_url(a='plat', id=key, k=kind, w=1), 'poster'))
        rows.append((_named(kodi.T(TRAKT_LISTS_OF), entry[1]), plugin_url(a='plat', id=key, k='lists', w=1), 'wide'))
    for text_id, genre_text, kind, site, term in plan(key, region(), profiles.is_kids()):
        function = 'showSeries' if kind == 'show' else 'showMovies'
        path = vstream.tmdb_url(function, siteUrl=site, term=term)
        rows.append((_text(text_id, genre_text), plugin_url(a='browse', u=path, w=1), 'poster'))
    return entry[1], rows


def _set_rows(title, rows, copy):
    _, kodi = _kodi()
    home = kodi.HOME
    home.setProperty(PREFIX + 'name', title)
    for k in range(1, SKIN_ROWS + 1):
        label, path, style = rows[k - 1] if k <= len(rows) else ('', '', 'poster')
        for part, value in (('label', label), ('path', path), ('style', style)):
            if k <= ROWS:
                home.setProperty(PREFIX + 'r%d.%s' % (k, part), value)
            if copy:
                home.setProperty('raketa.r%d.%s' % (k, part), value)


def open_page(key, name=''):
    """Ouvre la page d'une plateforme (ou d'une liste Trakt) dans le design de l'accueil."""
    xbmc, kodi = _kodi()
    title, rows = rows_for(key, name)
    if not rows:
        kodi.notify(kodi.T(33291), ms=4000)
        return
    home = kodi.HOME
    before, came_from = home.getProperty(PREFIX + 'key'), home.getProperty('raketa.section')
    if came_from != SECTION:
        home.setProperty(PREFIX + 'origin', came_from if came_from in ('home', 'lists') else 'lists')
        before = ''
    # Retour depuis une liste : la page de la plateforme où on l'a choisie.
    if before != key:                          # (même tuile choisie deux fois : la page d'où l'on vient reste)
        home.setProperty(PREFIX + 'parent', before if platform(before) and key.startswith('trakt:') else '')
    home.setProperty(PREFIX + 'key', key)
    _set_rows(title, rows, copy=True)
    # Comme un clic sur une rubrique du menu (tools/gen_sections.py, section_actions).
    home.setProperty('raketa.title', title)
    home.setProperty('raketa.depth', '1')
    home.clearProperty('raketa.touchmax')
    from . import homerows
    homerows.from_the_start()                  # même rubrique, autre plateforme
    home.setProperty('raketa.section', SECTION)
    home.setProperty('raketa.jump', '1')
    xbmc.executebuiltin('ActivateWindow(Home)')


def publish():
    """Après un changement de langue ou de profil : on refait les titres de la page ouverte."""
    _, kodi = _kodi()
    home = kodi.HOME
    key = home.getProperty(PREFIX + 'key')
    if not key or home.getProperty('raketa.section') != SECTION:
        return
    title, rows = rows_for(key, home.getProperty(PREFIX + 'name'))
    if rows:
        _set_rows(title, rows, copy=True)
        home.setProperty('raketa.title', title)


def _vstream_trakt_key():
    """Clé d'accès Trakt de vStream (pour lire une liste publique sans compte)."""
    try:
        import xbmcaddon
        import xbmcvfs
        base = xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.vstream').getAddonInfo('path'))
        with open(os.path.join(base, 'resources', 'lib', 'trakt.py'), 'rb') as handle:
            text = handle.read().decode('utf-8', 'replace')
        match = re.search(r"^API_KEY\s*=\s*['\"]([A-Za-z0-9_\-]{20,})['\"]", text, re.M)
        return match.group(1) if match else ''
    except Exception:
        return ''


_GONE = set()            # adresses que Trakt dit supprimées ou privées : une réponse, pas une panne


def is_gone(path):
    return path.split('?')[0] in _GONE


def _api(path, timeout=10):
    """Réponse JSON de l'API Trakt (clé de vStream, sans compte), ou None."""
    try:
        from urllib.request import Request, urlopen
    except ImportError:              # pragma: no cover (Kodi 18)
        from urllib2 import Request, urlopen
    key = _vstream_trakt_key()
    if not key:
        return None
    request = Request('https://api.trakt.tv/' + path, headers={
        'Content-Type': 'application/json', 'trakt-api-key': key, 'trakt-api-version': '2',
        'User-Agent': 'RaketaFlow (Kodi)'})
    try:
        found = json.loads(urlopen(request, timeout=timeout).read().decode('utf-8'))
        _GONE.discard(path.split('?')[0])
        return found
    except Exception as error:
        if getattr(error, 'code', 0) in (401, 403, 404, 410):
            _GONE.add(path.split('?')[0])
        return None


def list_info(data):
    """{'id', 'name', 'count', 'slug', 'user'} d'une liste renvoyée par Trakt, ou None."""
    if not isinstance(data, dict):
        return None
    ids = data.get('ids') or {}
    if not str(ids.get('trakt') or '').isdigit():
        return None
    user = ((data.get('user') or {}).get('ids') or {}).get('slug') or ''
    return {'id': str(ids['trakt']), 'name': data.get('name') or '', 'count': data.get('item_count') or 0,
            'likes': data.get('likes') or 0, 'slug': ids.get('slug') or '', 'user': user}


def resolve(path, timeout=10):
    """{'id', 'name', 'count'…} d'une liste Trakt publique (None si illisible)."""
    return list_info(_api(path, timeout))


PROFILE_LIMIT, PROFILE_PAGES = 100, 5


def resolve_profile(path, timeout=10):
    """Listes publiques d'un profil (users/<compte>/lists), ou None si illisible."""
    found = []
    for page in range(1, PROFILE_PAGES + 1):
        # Trakt pagine ces listes : sans « limit », il n'en rend que les premières (10 en général).
        data = _api('%s?page=%d&limit=%d' % (path, page, PROFILE_LIMIT), timeout)
        if not isinstance(data, list):
            return found or None
        found += [info for info in (list_info(item) for item in data) if info]
        if len(data) < PROFILE_LIMIT:
            break
    return found


def _store_list(lists, info, origin='', when=None):
    """Ajoute ou met à jour une liste dans le fichier ; renvoie True si elle est nouvelle."""
    path = 'lists/%s' % info['id']
    known = lists.get(path) or {}
    entry = dict(known, path=path, id=info['id'], name=info.get('name') or known.get('name') or path,
                 count=info.get('count', known.get('count', 0)), checked=time.time())
    if origin:
        entry['origin'] = origin
    entry.setdefault('added', when or time.time())
    lists[path] = entry
    return not known


def add_trakt_list(text=None):
    """Demande l'adresse d'une liste Trakt / TV Time (ou d'un profil), la vérifie et l'ajoute."""
    xbmc, kodi = _kodi()
    if text is None:
        keyboard = xbmc.Keyboard('', kodi.T(33288))
        keyboard.doModal()
        if not keyboard.isConfirmed():
            return False
        text = keyboard.getText()
    import xbmcgui
    path = parse_trakt(text)
    if not path:
        xbmcgui.Dialog().ok(kodi.NAME, kodi.T(33289))      # message long : une fenêtre, pas un bandeau
        return False
    lists = trakt_store()
    if is_profile(path):
        found = resolve_profile(path)
        if not found:
            xbmcgui.Dialog().ok(kodi.NAME, kodi.T(33291))
            return False
        user = path.split('/')[1]
        lists.set(path, {'path': path, 'profile': True, 'name': user, 'added': time.time(),
                         'checked': time.time(), 'skip': []})
        data, now = {}, time.time()
        for n, info in enumerate(found):
            _store_list(data, info, origin=path, when=now + n / 1000.0)
        lists.merge(data, new_keys=set(data))
        kodi.notify(kodi.T(33303) % (len(found), user), ms=4000)
        refresh_row()
        return True
    found = resolve(path)
    if found is None:
        match = re.match(r'^lists/(\d+)$', path)
        if not match:
            xbmcgui.Dialog().ok(kodi.NAME, kodi.T(33291))
            return False
        # Liste TV Time / Trakt par numéro : vStream la lit sans compte, même si la vérification
        # a échoué (Trakt lent) ; le nom vient de l'adresse et sera corrigé à la prochaine vérification.
        found = {'id': match.group(1), 'name': name_hint(text) or 'Trakt %s' % match.group(1), 'count': 0}
    data = {}
    known = lists.get('lists/%s' % found['id'])
    if known:
        data['lists/%s' % found['id']] = known
    _store_list(data, found)
    lists.merge(data, new_keys=set(data))
    kodi.notify(kodi.T(33290) % found['name'], ms=4000)
    refresh_row()
    return True


def remove_trakt_list(path):
    _, kodi = _kodi()
    lists = trakt_store()
    removed = lists.pop(path)
    if isinstance(removed, dict) and removed.get('profile'):
        # Ne plus suivre un profil : ses listes partent avec lui (plus de nouvelles demain).
        gone = [key for key, item in lists.all().items()
                if key != _META and isinstance(item, dict) and item.get('origin') == path]
        for key in gone:
            lists.pop(key)
        kodi.notify(kodi.T(33396) % (removed.get('name', path), len(gone)), ms=4000)
        refresh_row()
        return
    if removed is not None:
        origin = removed.get('origin') if isinstance(removed, dict) else ''
        profile = lists.get(origin) if origin else None
        if profile:                  # liste d'un profil suivi : ne pas la remettre demain
            profile['skip'] = sorted(set(profile.get('skip') or []) | {removed.get('id', '')})
            lists.set(origin, profile)
        kodi.notify(kodi.T(33295), ms=3000)
        refresh_row()


def refresh_lists(now=None, resolve_one=None, resolve_many=None, should_stop=lambda: False):
    """Nom et nombre de titres de chaque liste, et nouvelles listes des profils suivis. S'arrête si une vidéo
    démarre ou si Trakt ne répond plus : la suite dans une heure.

    Renvoie True si la rangée « Plateformes » doit être relue."""
    now = time.time() if now is None else now
    resolve_one = resolve_one or resolve
    resolve_many = resolve_many or resolve_profile
    lists = trakt_store()
    data = lists.all()
    before = set(data)
    changed, fresh, silent, stopped = False, set(), 0, False
    # Les profils d'abord : leur réponse donne déjà le nom et le nombre de titres de toutes leurs listes.
    for key, item in sorted(data.items(), key=lambda pair: not (pair[1] or {}).get('profile')):
        if key == _META or not isinstance(item, dict) or 'lists/%s' % item.get('id') in fresh:
            continue
        if should_stop() or silent >= 3:
            stopped = True
            break
        if item.get('profile'):
            found = resolve_many(key)
            silent = 0 if found is not None or is_gone(key) else silent + 1
            if found is None:
                continue
            skip = set(item.get('skip') or [])
            for n, info in enumerate(found):
                if info['id'] in skip:
                    continue
                fresh.add('lists/%s' % info['id'])
                known = data.get('lists/%s' % info['id']) or {}
                if known and ((info.get('name') and info['name'] != known.get('name'))
                              or info.get('count') != known.get('count')):
                    changed = True
                if _store_list(data, info, origin=key, when=now + n / 1000.0):
                    changed = True
            item['checked'] = now
            continue
        if not str(item.get('id') or '').isdigit():
            continue
        info = resolve_one('lists/%s' % item['id'])
        silent = 0 if info is not None or is_gone('lists/%s' % item['id']) else silent + 1
        if info is None:
            continue
        if (info.get('name') and info['name'] != item.get('name')) or info.get('count') != item.get('count'):
            changed = True
        item.update(name=info.get('name') or item.get('name'), count=info.get('count', 0), checked=now)
    data[_META] = {'refreshed': now - REFRESH_EVERY + 3600 if stopped else now}
    lists.merge(data, new_keys=(set(data) - before) | {_META})
    return changed


def refresh_lists_if_due(should_stop=lambda: False):
    """Une fois par jour, au repos (service) : listes et profils Trakt vérifiés."""
    lists = trakt_store()
    if not any(key != _META for key in lists.all()):
        return False
    ago = time.time() - float((lists.get(_META) or {}).get('refreshed') or 0)
    if -60 < ago < REFRESH_EVERY:        # (date future : l'horloge de la box était en avance)
        return False
    if refresh_lists(should_stop=should_stop):
        refresh_row()
        return True
    return False


def refresh_row():
    """Recharge la rangée « Listes Trakt » de la rubrique affichée (nouvelle adresse = Kodi la relit)."""
    from .catalog import plugin_url
    _, kodi = _kodi()
    home = kodi.HOME
    path = plugin_url(a='trakt_lists', w=1, v=int(time.time() * 10) % 100000)
    for k in range(1, SKIN_ROWS + 1):
        if 'a=trakt_lists' in home.getProperty('raketa.r%d.path' % k):
            home.setProperty('raketa.r%d.path' % k, path)
