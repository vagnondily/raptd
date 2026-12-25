# -*- coding: utf-8 -*-
"""Rangées lues directement (TMDB, Trakt) et priorité des dossiers ouverts.  python3 -m pytest tests"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import catalog, direct, gate, vstream  # noqa: E402


class _Cache(object):
    def __init__(self):
        self.data = {}

    def get(self, key, max_age):
        return self.data.get(key)

    def put(self, key, value):
        self.data[key] = value


def _conf(answers, **kw):
    calls = []

    def get(url, headers=None):
        calls.append((url, headers))
        for part, answer in answers:
            if part in url:
                return answer
        return None
    conf = direct.Config(api_key='KEY', lang='fr-FR', trakt_key='TK', cache=_Cache(), get=get, **kw)
    return conf, calls


MOVIES = {'page': 1, 'total_pages': 3, 'results': [
    {'id': 101, 'title': 'Orbite Noire', 'release_date': '2020-05-01', 'poster_path': '/p.jpg',
     'backdrop_path': '/b.jpg', 'overview': 'Un vaisseau…', 'vote_average': 7.26, 'genre_ids': [878, 28]}]}
SHOWS = {'page': 3, 'total_pages': 3, 'results': [
    {'id': 202, 'name': 'Les Saisons d\'Ambre', 'first_air_date': '2019-01-01', 'poster_path': '/s.jpg',
     'genre_ids': [16, 10765]}]}


def test_helper_rows_use_the_same_tmdb_filters_as_vstream():
    params = vstream.params_of(vstream.tmdb_url('showMoviesPopular', siteUrl='discover/movie'))
    kind, site, term, page = direct._tmdb_plan(params, adult=False)
    assert (kind, site, page) == ('movie', 'discover/movie', 1)
    assert term.startswith('sort_by=popularity.desc&with_release_type=3')
    assert term.endswith('&with_original_language=en|fr')
    anime = direct._tmdb_plan(vstream.params_of(vstream.tmdb_url('showAnimes', siteUrl='discover/tv')), False)
    assert 'with_keywords=210024' in anime[2] and 'without_companies=125825' in anime[2]
    assert 'without_companies' not in direct._tmdb_plan(
        vstream.params_of(vstream.tmdb_url('showAnimes', siteUrl='discover/tv')), True)[2]
    given = direct._tmdb_plan(vstream.params_of(vstream.tmdb_url(
        'showSeries', siteUrl='discover/tv', term='with_watch_providers=8&watch_region=FR')), False)
    assert given[2] == 'with_watch_providers=8&watch_region=FR'          # filtre de la rangée gardé tel quel
    assert direct._tmdb_plan(vstream.params_of(vstream.tmdb_url('showGenreMovie', siteUrl='genre/movie/list')),
                             False) is None


def test_tmdb_row_read_in_one_call_gives_what_vstream_gave():
    path = vstream.tmdb_url('showMovies', siteUrl='discover/movie', term='with_genres=878')
    conf, calls = _conf([('discover/movie', (MOVIES, {}))])
    items, following = direct.read(path, conf)
    assert len(calls) == 1 and 'api_key=KEY' in calls[0][0] and 'with_genres=878&page=1' in calls[0][0]
    entry = catalog.convert(items[0])
    assert entry['kind'] == 'movie' and entry['tmdb'] == '101' and entry['year'] == 2020
    assert 'a=play' in entry['path'] and 'k=movie' in entry['path']
    assert entry['art']['poster'] == direct.IMG + 'w500/p.jpg'
    assert entry['genre'] == ['Science-Fiction', 'Action'] and entry['rating'] == 7.3
    params = vstream.params_of(following)
    assert params['function'] == 'showMovies' and params['page'] == '2' and params['term'] == 'with_genres=878'


def test_tmdb_show_opens_its_seasons_and_last_page_has_no_next():
    path = vstream.tmdb_url('showSeries', siteUrl='discover/tv', term='x=1', page=3)
    conf, _ = _conf([('discover/tv', (SHOWS, {}))], light=True)
    items, following = direct.read(path, conf)
    entry = catalog.convert(items[0], anime=True)
    assert entry['kind'] == 'show' and entry['folder'] and 'showSeriesSaison' in entry['path']
    assert entry['art']['poster'] == direct.IMG + 'w342/s.jpg'           # petite box : images plus légères
    assert following is None


def test_problems_fall_back_to_vstream():
    path = vstream.tmdb_url('showMovies', siteUrl='discover/movie')
    assert direct.read(path, _conf([])[0]) is None                                   # réseau
    assert direct.read(path, _conf([('discover', ({'results': []}, {}))])[0]) == ([], None)  # vide, pas une panne
    assert direct.read(path, None) is None                                            # pas de clé
    assert direct.read(vstream.url(site='cHome', function='callpluging'), _conf([])[0]) is None


def test_trakt_rows_read_directly_with_tmdb_posters_cached():
    trending = [{'watchers': 9, 'movie': {'title': 'Black Orbit', 'year': 2020, 'ids': {'tmdb': 101}}}]
    details = {'id': 101, 'title': 'Orbite Noire', 'poster_path': '/p.jpg', 'release_date': '2020-05-01',
               'genres': [{'id': 878, 'name': 'SF'}]}
    path = vstream.url(site='cTrakt', function='getTrakt', siteUrl='movies/trending', sCat='1')
    conf, calls = _conf([('api.trakt.tv', (trending, {'x-pagination-page-count': '4'})),
                         ('movie/101', (details, {}))])
    items, following = direct.read(path, conf)
    entry = catalog.convert(items[0])
    assert entry['kind'] == 'movie' and entry['label'] == 'Orbite Noire' and entry['genre'] == ['Science-Fiction']
    assert calls[0][1]['trakt-api-key'] == 'TK' and 'page=1&limit=20' in calls[0][0]
    assert vstream.params_of(following)['sPage'] == '2'
    before = len(calls)
    direct.read(path, conf)
    assert len(calls) == before + 1                     # la fiche TMDB vient du cache : seul Trakt est relu


def test_trakt_list_shows_and_plain_lists():
    items_list = [{'type': 'show', 'show': {'title': 'Amber', 'ids': {'tmdb': 202}}},
                  {'type': 'person', 'person': {'name': 'X'}}]
    path = vstream.url(site='cTrakt', function='getTrakt', siteUrl='lists/32385660/items/show', sCat='2')
    conf, _ = _conf([('api.trakt.tv', (items_list, {})), ('tv/202', ({'id': 202, 'name': 'Ambre'}, {}))])
    items, following = direct.read(path, conf)
    entry = catalog.convert(items[0])
    assert len(items) == 1 and entry['kind'] == 'show' and 'showSeriesSaison' in entry['path']
    assert following is None
    popular = [{'title': 'Ambre', 'year': 2019, 'ids': {'tmdb': 202}}]       # « popular » : sans enveloppe
    path = vstream.url(site='cTrakt', function='getTrakt', siteUrl='shows/popular?genres=anime', sCat='2')
    conf, calls = _conf([('api.trakt.tv', (popular, {})), ('tv/202', (None and {}, {}))])
    items, _ = direct.read(path, conf)
    assert 'genres=anime&page=1' in calls[0][0]
    assert catalog.convert(items[0])['kind'] == 'show'                       # fiche absente : titre Trakt


def test_account_lists_stay_with_vstream():
    for site_url in ('sync/watchlist/movies', 'users/me/lists/x/items', 'recommendations/movies',
                     'users/bob/history'):
        assert not direct.supports(vstream.url(site='cTrakt', function='getTrakt', siteUrl=site_url, sCat='1'))
    assert direct.supports(vstream.url(site='cTrakt', function='getTrakt',
                                       siteUrl='users/bob/lists/netflix/items/movie', sCat='1'))


def test_opened_folder_skips_the_queue_of_background_rows(tmp_path):
    folder = str(tmp_path)
    busy = gate.Slot(folder, places=1, wait=0.0)
    assert busy.acquire()
    started = time.time()
    mine = gate.Slot(folder, places=1, wait=5, priority=True)
    assert mine.acquire() and time.time() - started < 1           # place réservée : tout de suite
    other = gate.Slot(folder, places=1, wait=0.0, priority=True)
    assert not other.acquire()                                     # les deux places sont prises
    background = gate.Slot(folder, places=1, wait=0.0)
    open(os.path.join(folder, 'want.1.2'), 'w').close()            # un dossier attend son tour
    busy.release()
    assert not background.acquire()                                # la rangée de fond le laisse passer
    os.utime(os.path.join(folder, 'want.1.2'), (time.time() - 10, time.time() - 10))
    assert background.acquire()                                    # attente oubliée : la rangée repart
    for slot in (mine, background):
        slot.release()
    assert not [n for n in os.listdir(folder) if n.startswith('want.%d' % os.getpid())]


def test_series_seasons_and_episodes_read_directly():
    show = {'id': 202, 'name': 'Ambre', 'backdrop_path': '/f.jpg', 'poster_path': '/p.jpg',
            'genres': [{'id': 16}], 'seasons': [
                {'season_number': 0, 'episode_count': 2, 'name': 'Spéciaux'},
                {'season_number': 1, 'episode_count': 12, 'poster_path': '/s1.jpg', 'air_date': '2019-01-01'}]}
    path = vstream.tmdb_url('showSeriesSaison', siteUrl='tv/202', sMovieTitle='Ambre', sTmdbId='202', sId='202')
    assert direct.supports(path)
    conf, _ = _conf([('tv/202?', (show, {}))])
    items, following = direct.read(path, conf)
    seasons = catalog.order_seasons([catalog.convert(i, anime=True) for i in items], 'Épisodes spéciaux')
    assert [s['season'] for s in seasons] == [1, 0] and seasons[0]['kind'] == 'season'
    assert seasons[0]['art']['poster'] == direct.IMG + 'w500/s1.jpg' and following is None
    episodes = {'episodes': [{'episode_number': 1, 'name': 'Le départ', 'overview': 'Tout commence.',
                              'still_path': '/e1.jpg', 'air_date': '2019-01-01', 'vote_average': 8}]}
    season_path = vstream.params_of(seasons[0]['path'])['u']
    conf, calls = _conf([('tv/202/season/1', (episodes, {}))])
    items, _ = direct.read(season_path, conf)
    entry = catalog.convert(items[0], anime=True)
    assert entry['kind'] == 'episode' and (entry['season'], entry['episode']) == (1, 1)
    assert entry['title'] == 'Le départ' and entry['art']['thumb'] == direct.IMG + 'w300/e1.jpg'
    assert 'a=play' in entry['path'] and 'an=1' in entry['path'] and entry['plot'] == 'Tout commence.'


def test_false_images_never_reach_kodi():
    # Un site de vStream met False à la place d'une image : Kodi cherchait un fichier « False ».
    from raketa import catalog
    assert catalog.clean_art({'thumb': 'False', 'poster': 'http://x/p.jpg', 'fanart': None,
                              'icon': '', 'banner': 'none'}) == {'poster': 'http://x/p.jpg'}
    item = {'label': 'Film', 'path': 'plugin://plugin.video.vstream/?site=x&function=y&sThumb=False',
            'art': {'thumb': 'False'}, 'folder': True}
    out = catalog.convert(item)
    assert 'False' not in out['art'].values() and not out['art'].get('poster')


def test_late_tmdb_details_flag_the_row_as_incomplete(monkeypatch):
    # Une fiche TMDB qui n'arrive pas avant la limite : la liste est marquée incomplète (gardée peu
    # de temps) et aucune nouvelle fiche n'est demandée après la limite.
    trending = [{'movie': {'title': 'T%d' % n, 'ids': {'tmdb': 100 + n}}} for n in range(6)]
    path = vstream.url(site='cTrakt', function='getTrakt', siteUrl='movies/trending', sCat='1')
    clock = [1000.0]
    monkeypatch.setattr(direct.time, 'time', lambda: clock[0])
    asked = []

    def get(url, headers=None):
        if 'api.trakt.tv' in url:
            return trending, {}
        asked.append(url)
        clock[0] += 30                       # chaque fiche met 30 s : la limite (25 s) est passée
        return {'id': int(url.split('movie/')[1].split('?')[0]), 'title': 'X'}, {}
    conf = direct.Config(api_key='KEY', trakt_key='TK', cache=_Cache(), get=get)
    items, _ = direct.read(path, conf)
    assert conf.incomplete and len(items) == 6
    assert len(asked) <= direct.DETAILS_THREADS            # pas de nouvelle fiche après la limite


def test_incomplete_row_never_replaces_a_complete_copy(monkeypatch):
    from raketa import listing
    stored = {}

    class _Store(object):
        def get_with_age(self, key):
            return stored.get(key, (None, None))

        def put(self, key, value):
            stored[key] = (value, time.time())
    queue = {}

    class _Queue(object):
        def set(self, key, value):
            queue[key] = value

        def pop(self, key):
            return queue.pop(key, None)
    monkeypatch.setattr(listing, 'cache', lambda: _Store())
    monkeypatch.setattr(listing, 'refresh_queue', lambda: _Queue())
    monkeypatch.setattr(listing, 'cache_seconds', lambda: 0)
    monkeypatch.setattr(listing, '_epoch', lambda: 0)
    path = vstream.url(site='cTrakt', function='getTrakt', siteUrl='movies/trending', sCat='1')
    good = {'entries': [{'label': 'Complet', 'path': 'p1'}], 'next': None}
    key = 'w:' + path
    stored[key] = (good, time.time() - 10 ** 5)

    class _Conf(object):
        incomplete = True
    monkeypatch.setattr(direct, 'kodi_config', lambda: _Conf())
    monkeypatch.setattr(direct, 'read', lambda p, conf: ([{'label': 'Sans affiche', 'path': 'p2'}], None))
    monkeypatch.setattr(catalog, 'convert', lambda item, widget=False, anime=False: {
        'label': item['label'], 'path': item['path'], 'kind': 'movie'})
    entries, _, _ = listing.fetch(path, True, force=True)
    assert [e['label'] for e in entries] == ['Complet'] and stored[key][0] is good
    assert key not in queue                                  # relecture au repos : pas remise en file
    entries, _, _ = listing.fetch(path, True)
    assert key in queue                                      # ouverte à la main : relue au repos
    del stored[key]
    entries, _, _ = listing.fetch(path, True)
    assert [e['label'] for e in entries] == ['Sans affiche'] and stored[key][0].get('partial')


def test_saga_is_filtered_for_the_kids_profile(monkeypatch):
    from raketa import discover, listing, profiles
    films = [{'kind': 'movie', 'title': 'A', 'mpaa': 'PG'}, {'kind': 'movie', 'title': 'B'}]
    monkeypatch.setattr(listing, 'fetch', lambda path, widget, *a, **k: (films, [], None))
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    monkeypatch.setattr(profiles, 'kid_friendly', lambda entry: entry['title'] == 'A')
    assert [e['title'] for e in discover.saga_entries(1)] == ['A']
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    assert len(discover.saga_entries(1)) == 2


def test_title_page_rows_load_as_rows():
    # Les saisons et épisodes de la page d'un titre se chargent comme une rangée (w=1) : sinon le
    # dossier changeait la vue de la fenêtre restée derrière et proposait « Réessayer ».
    text = open(os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'Includes.xml'),
                encoding='utf-8').read()
    for name in ('InfoSeasonsPath', 'InfoEpisodesPath'):
        block = text.split('<variable name="%s">' % name)[1].split('</variable>')[0]
        assert re.search(r'&amp;w=1(&amp;pg=1.*)?</value>', block)
