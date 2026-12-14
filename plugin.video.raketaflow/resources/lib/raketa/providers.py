# -*- coding: utf-8 -*-
"""« Plateformes » : catalogues par service de streaming (Netflix, Prime Video, Hulu…), puis par genre.

Les titres viennent de TMDB (« discover » filtré par plateforme et par pays, via vStream) : on voit
ce qu'une plateforme propose, la lecture passe ensuite par les sources habituelles de Raketa Flow.
Les noms des plateformes ne servent qu'à nommer les catalogues : aucun logo n'est fourni.

On peut aussi ajouter ses listes Trakt (ex. trakt.tv/users/gagnes/lists/netflix) : chacune devient
une tuile de la rangée, qui ouvre une page « Films de la liste » / « Séries de la liste ».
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
ROWS = 12
SKIN_ROWS = 16             # rangées du skin (tools/gen_sections.py, ROWS)
PREFIX = 'raketa.platform.'
SECTION = 'platform'

# Textes (strings.po de l'extension)
POPULAR_MOVIES, POPULAR_SERIES, NEW_MOVIES, TOP_MOVIES = 33280, 33281, 33282, 33283
MOVIES_OF, SERIES_OF, TRAKT_LISTS_OF, ADD_TRAKT = 33284, 33285, 33286, 33287
LIST_MOVIES, LIST_SERIES, NEW_SERIES = 33292, 33293, 33296
POPULAR_ANIME, NEW_ANIME, TOP_ANIME, ANIME_MOVIES, ANIME_OF = 33297, 33298, 33299, 33300, 33301

# Genres des rangées (clés de taste.GENRES) : (type, genre)
MOVIE_GENRES = ('action', 'comedy', 'thriller')
SERIES_GENRES = ('drama', 'crime', 'scifi')
ANIME_GENRES = ('action', 'comedy', 'fantasy', 'drama')
KIDS_ROWS = (('movie', 'animation'), ('movie', 'family'), ('show', 'kids'), ('show', 'animation'),
             ('movie', 'adventure'), ('movie', 'fantasy'), ('show', 'comedy'))

TRAKT_HOSTS = ('trakt.tv', 'app.trakt.tv', 'www.trakt.tv')
_TRAKT_PATH = re.compile(r'(?:^|/)users/([^/?#\s]+)/lists/([^/?#\s]+)')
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
    from .taste import KIDS_MOVIES
    site = 'discover/tv' if kind == 'show' else 'discover/movie'
    parts = ['with_watch_providers=%s' % entry[2], 'watch_region=%s' % region_of(entry, region)]
    parts += list(filters)
    if kids and kind == 'movie':
        parts.append(KIDS_MOVIES)
    if kids and kind == 'show':
        parts.append('without_genres=80,18,9648,10768')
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
        add(POPULAR_SERIES, 0, 'show', POPULAR)
        for kind, genre in KIDS_ROWS:
            ids = _genre_ids(genre, kind)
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
        return rows[:ROWS - 1]
    add(POPULAR_MOVIES, 0, 'movie', POPULAR)
    add(POPULAR_SERIES, 0, 'show', POPULAR)
    add(NEW_MOVIES, 0, 'movie', _new('movie', today))
    add(NEW_SERIES, 0, 'show', _new('show', today))
    add(TOP_MOVIES, 0, 'movie', _top('movie'))
    for genre in MOVIE_GENRES:
        add(MOVIES_OF, _genre_text(genre), 'movie', ('with_genres=%s' % _genre_ids(genre, 'movie'),) + POPULAR)
    for genre in SERIES_GENRES:
        add(SERIES_OF, _genre_text(genre), 'show', ('with_genres=%s' % _genre_ids(genre, 'show'),) + POPULAR)
    return rows[:ROWS - 1]          # la dernière rangée : les listes Trakt de la plateforme


# --- Listes Trakt -------------------------------------------------------------------------------

def parse_trakt(text):
    """« users/<compte>/lists/<liste> » d'une adresse Trakt, ou None.

    Accepte trakt.tv/users/x/lists/y, app.trakt.tv/users/x/lists/y (avec ou sans https et
    paramètres), « users/x/lists/y » et le raccourci « x/y ». Les listes TV Time
    (tvtime.trakt.tv/profile/…) ne donnent pas le compte : elles ne sont pas lisibles."""
    text = str(text or '').strip()
    if not text:
        return None
    lower = text.lower()
    if 'tvtime.' in lower or '/profile/' in lower:
        return None
    match = _TRAKT_PATH.search(text)
    if match:
        if '://' in text or text.startswith(TRAKT_HOSTS):
            host = re.sub(r'^[a-z]+://', '', lower).split('/', 1)[0]
            if host not in TRAKT_HOSTS:
                return None
        return 'users/%s/lists/%s' % (match.group(1), match.group(2))
    if '/' in text and '.' not in text.split('/', 1)[0]:
        short = _SHORT.match(text)
        if short:
            return 'users/%s/lists/%s' % (short.group(1), short.group(2))
    return None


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
    """Listes Trakt ajoutées, les plus anciennes d'abord."""
    lists = trakt_store().all()
    return sorted(lists.values(), key=lambda item: item.get('added', 0))


def tile_art(key):
    _, kodi = _kodi()
    path = os.path.join(kodi.ADDON.getAddonInfo('path'), 'resources', 'media', 'platforms', key + '.jpg')
    # Pas de fanart ; la tuile porte aussi la propriété raketa.platform (list_row), que l'image de
    # fond de l'accueil ignore (FocusFanart) : sinon le nom s'afficherait en grand, flou.
    return {'landscape': path, 'thumb': path}


def list_row(handle, widget):
    """Rangée « Plateformes » de « Mes listes » : une tuile par plateforme et par liste Trakt."""
    import xbmcgui
    import xbmcplugin
    from .catalog import plugin_url
    _, kodi = _kodi()
    for key, name, _ids, _region, _anime in PLATFORMS:
        item = xbmcgui.ListItem(name)
        item.setArt(tile_art(key))
        item.setProperty('raketa.platform', key)
        xbmcplugin.addDirectoryItem(handle, plugin_url(a='platform', id=key), item, False)
    for info in trakt_lists():
        item = xbmcgui.ListItem('Trakt · %s' % info.get('name', info['path']))
        item.setArt({'icon': 'special://skin/media/icons/mylist.png',
                     'thumb': 'special://skin/media/icons/mylist.png'})
        item.addContextMenuItems([(kodi.T(33294), 'RunPlugin(%s)' % plugin_url(a='trakt_list_remove',
                                                                              id=info['path']))])
        xbmcplugin.addDirectoryItem(handle, plugin_url(a='platform', id=list_key(info['path'])), item, False)
    item = xbmcgui.ListItem(kodi.T(ADD_TRAKT))
    item.setArt({'icon': 'special://skin/media/icons/list.png', 'thumb': 'special://skin/media/icons/list.png'})
    xbmcplugin.addDirectoryItem(handle, plugin_url(a='trakt_list_add'), item, False)
    xbmcplugin.setContent(handle, 'videos')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def _text(text_id, genre_text):
    _, kodi = _kodi()
    label = kodi.T(text_id)
    if genre_text:
        label = label % kodi.T(genre_text)
    return label


def rows_for(key):
    """[(titre, adresse, style)] des rangées d'une plateforme ou d'une liste Trakt."""
    from . import profiles, vstream
    from .catalog import plugin_url
    _, kodi = _kodi()
    if key.startswith('trakt:'):
        info = trakt_store().get(key[len('trakt:'):])
        if not info:
            return '', []
        rows = []
        for text_id, kind, cat in ((LIST_MOVIES, 'movie', '1'), (LIST_SERIES, 'show', '2')):
            path = vstream.url(site='cTrakt', function='getTrakt', siteUrl=trakt_items_path(info, kind), sCat=cat)
            rows.append((kodi.T(text_id), plugin_url(a='browse', u=path, w=1), 'poster'))
        return info.get('name') or info['path'], rows
    entry = platform(key)
    if not entry:
        return '', []
    rows = []
    for text_id, genre_text, kind, site, term in plan(key, region(), profiles.is_kids()):
        function = 'showSeries' if kind == 'show' else 'showMovies'
        path = vstream.tmdb_url(function, siteUrl=site, term=term)
        rows.append((_text(text_id, genre_text), plugin_url(a='browse', u=path, w=1), 'poster'))
    if not profiles.is_kids():
        search = vstream.url(site='cTrakt', function='searchList', searchtext=entry[1], sCat='1')
        rows.append((kodi.T(TRAKT_LISTS_OF) % entry[1], plugin_url(a='browse', u=search, w=1), 'wide'))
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


def open_page(key):
    """Ouvre la page d'une plateforme (ou d'une liste Trakt) dans le design de l'accueil."""
    xbmc, kodi = _kodi()
    title, rows = rows_for(key)
    if not rows:
        kodi.notify(kodi.T(33291), ms=4000)
        return
    home = kodi.HOME
    home.setProperty(PREFIX + 'key', key)
    _set_rows(title, rows, copy=True)
    # Comme un clic sur une rubrique du menu (tools/gen_sections.py, section_actions).
    home.setProperty('raketa.title', title)
    home.setProperty('raketa.depth', '1')
    home.clearProperty('raketa.touchmax')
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
    title, rows = rows_for(key)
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


def resolve(path, timeout=10):
    """{'id', 'name', 'count'} d'une liste Trakt publique (None si illisible)."""
    try:
        from urllib.request import Request, urlopen
    except ImportError:              # pragma: no cover (Kodi 18)
        from urllib2 import Request, urlopen
    key = _vstream_trakt_key()
    if not key:
        return None
    request = Request('https://api.trakt.tv/' + path, headers={
        'Content-Type': 'application/json', 'trakt-api-key': key, 'trakt-api-version': '2',
        'User-Agent': 'RaketaFlow/2.13 (Kodi)'})
    try:
        data = json.loads(urlopen(request, timeout=timeout).read().decode('utf-8'))
    except Exception:
        return None
    ids = data.get('ids') or {}
    if not str(ids.get('trakt') or '').isdigit():
        return None
    return {'id': str(ids['trakt']), 'name': data.get('name') or '', 'count': data.get('item_count') or 0}


def add_trakt_list(text=None):
    """Demande l'adresse d'une liste Trakt, la vérifie et l'ajoute à la rangée « Plateformes »."""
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
    found = resolve(path)
    if found is None:
        xbmcgui.Dialog().ok(kodi.NAME, kodi.T(33291))
        return False
    name = found['name'] or path.split('/')[-1]
    trakt_store().set(path, {'path': path, 'id': found['id'], 'name': name, 'count': found['count'],
                             'added': time.time()})
    kodi.notify(kodi.T(33290) % name, ms=4000)
    refresh_row()
    return True


def remove_trakt_list(path):
    _, kodi = _kodi()
    if trakt_store().pop(path) is not None:
        kodi.notify(kodi.T(33295), ms=3000)
        refresh_row()


def refresh_row():
    """Recharge la rangée « Plateformes » de la rubrique affichée (nouvelle adresse = Kodi la relit)."""
    from .catalog import plugin_url
    _, kodi = _kodi()
    home = kodi.HOME
    path = plugin_url(a='providers', w=1, v=int(time.time() * 10) % 100000)
    for k in range(1, SKIN_ROWS + 1):
        if 'a=providers' in home.getProperty('raketa.r%d.path' % k):
            home.setProperty('raketa.r%d.path' % k, path)
