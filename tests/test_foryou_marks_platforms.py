# -*- coding: utf-8 -*-
"""2.13 : marqueurs des affiches, « Pour toi » (goûts d'après les visionnages) et « Plateformes ».
python3 -m pytest tests"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import marks, providers, taste  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')
DAY = 86400.0
NOW = 1800000000.0


# --- Marqueurs ----------------------------------------------------------------------------------

def _resume():
    return [
        {'kind': 'movie', 'tmdb': '1', 'watched': True, 'updated': NOW},
        {'kind': 'movie', 'tmdb': '2', 'position': 1800, 'total': 6000, 'updated': NOW},
        {'kind': 'movie', 'tmdb': '3', 'position': 0, 'total': 6000, 'updated': NOW},
        {'kind': 'episode', 'tmdb': '50', 'season': 1, 'episode': 3, 'watched': True, 'updated': NOW - 50},
        {'kind': 'episode', 'tmdb': '50', 'season': 1, 'episode': 4, 'position': 600, 'total': 2400,
         'updated': NOW},
        {'kind': 'movie', 'tmdb': '', 'title': 'Sans identifiant', 'watched': True},
    ]


def test_marks_watched_progress_and_show_position():
    built = marks.build(_resume(), saved=[('movie', '9')], offline=[('movie', '1')])
    assert built[('movie', '1')] == {'state': 'watched', 'offline': True}
    assert built[('movie', '2')] == {'state': 'progress', 'percent': 30}
    assert ('movie', '3') not in built                   # jamais lancé pour de vrai
    assert built[('ep', '50', 1, 3)]['state'] == 'watched'
    assert built[('ep', '50', 1, 4)] == {'state': 'progress', 'percent': 25}
    show = built[('show', '50')]
    assert (show['state'], show['season'], show['episode'], show['finished']) == ('show', 1, 4, False)
    assert built[('movie', '9')] == {'saved': True}
    assert marks.show_line(show, 'S%d · E%d') == 'S1 · E4'
    assert marks.show_line(built[('movie', '1')], 'S%d · E%d') == ''


def test_marks_lookup_by_kind():
    built = marks.build(_resume())
    assert marks.lookup(built, {'kind': 'movie', 'tmdb': 1})['state'] == 'watched'
    assert marks.lookup(built, {'kind': 'tvshow', 'tmdb': '50'})['state'] == 'show'
    assert marks.lookup(built, {'kind': 'episode', 'tmdb': '50', 'season': '1', 'episode': '3'})['state'] == 'watched'
    assert marks.lookup(built, {'kind': 'movie', 'tmdb': 'abc'}) is None
    assert marks.lookup(built, {'kind': 'folder'}) is None


def test_marks_signature_ignores_small_progress():
    base = marks.build(_resume())
    entries = _resume()
    entries[1]['position'] = 1900                       # 30 % → 32 % : même tranche de 10 %
    assert marks.signature(marks.build(entries)) == marks.signature(base)
    entries[1]['position'] = 3000                       # 50 % : les rangées se rechargent
    assert marks.signature(marks.build(entries)) != marks.signature(base)
    entries[0]['watched'] = False
    assert marks.signature(marks.build(entries)) != marks.signature(base)


# --- « Pour toi » -------------------------------------------------------------------------------

def test_genre_names_in_french_and_english():
    assert taste.genre_keys('Science-Fiction, Aventure') == ['scifi', 'adventure']
    assert taste.genre_keys('Action & Adventure / Drama') == ['action', 'adventure', 'drama']
    assert taste.genre_keys('Comédie') == ['comedy']
    assert taste.genre_keys('') == []


def _history():
    return [
        {'kind': 'movie', 'tmdb': '11', 'watched': True, 'genres': 'Action, Science-Fiction', 'updated': NOW - DAY},
        {'kind': 'movie', 'tmdb': '12', 'watched': True, 'genres': 'Action, Thriller', 'updated': NOW - 2 * DAY},
        {'kind': 'movie', 'tmdb': '13', 'position': 300, 'total': 6000, 'genres': 'Romance',
         'updated': NOW - 3 * DAY},
        {'kind': 'episode', 'tmdb': '70', 'season': 1, 'episode': 1, 'watched': True, 'genres': 'Crime, Drame',
         'updated': NOW - 4 * DAY},
        {'kind': 'episode', 'tmdb': '70', 'season': 1, 'episode': 2, 'watched': True, 'updated': NOW - 4 * DAY},
        {'kind': 'movie', 'tmdb': '14', 'watched': True, 'genres': 'Comédie', 'updated': NOW - 400 * DAY},
    ]


def test_analyse_weights_finished_and_recent_titles():
    profile = taste.analyse(_history(), now=NOW)
    ranked = [g for g, _ in profile['genres']]
    assert ranked[0] == 'action'                         # deux films finis récemment
    assert ranked.index('romance') > ranked.index('thriller')   # film à peine commencé
    assert ranked.index('comedy') > ranked.index('scifi')       # vu il y a plus d'un an
    assert profile['count'] == 5                         # la série compte une fois
    assert ('show', '70') in profile['seen'] and ('movie', '13') in profile['seen']
    assert profile['shares']['movie'] > profile['shares']['show'] > 0


def test_analyse_uses_cached_genres_when_entry_has_none():
    entries = [{'kind': 'movie', 'tmdb': '21', 'watched': True, 'updated': NOW}]
    profile = taste.analyse(entries, genres_of=lambda kind, tmdb: 'Horreur' if tmdb == '21' else '', now=NOW)
    assert [g for g, _ in profile['genres']] == ['horror']


def test_plan_is_rich_in_movies_and_categorised_by_genre():
    rows = taste.plan(taste.analyse(_history(), now=NOW))
    specs = [spec for _, _, spec in rows]
    assert specs[0] == {'p': 'mix'}
    movie_rows = [s for s in specs if s.get('k') == 'movie']
    show_rows = [s for s in specs if s.get('k') == 'show']
    assert len(movie_rows) >= 6 and len(movie_rows) > 2 * len(show_rows)
    assert specs[1] == {'p': 'genre', 'k': 'movie', 'g': 'action'}
    # Le crime de la série regardée compte aussi pour les films : « Action et Crime ».
    assert {'p': 'genre', 'k': 'movie', 'g': 'action,crime'} in specs
    assert any(s.get('p') == 'gems' for s in specs) and any(s.get('p') == 'new' for s in specs)
    assert show_rows[0]['g'] in ('crime', 'drama')
    assert len(rows) <= taste.ROWS


def test_plan_without_history_uses_popular_genres_and_kids_stay_kids():
    rows = taste.plan({'genres': [], 'shares': {}})
    assert [spec.get('g') for _, _, spec in rows[1:4]] == list(taste.DEFAULT_GENRES[:3])
    kids = taste.plan({'genres': [('horror', 5.0), ('animation', 3.0)], 'shares': {}}, kids=True)
    genres = ','.join(spec.get('g', '') for _, _, spec in kids)
    assert 'horror' not in genres and 'animation' in genres


def test_discover_queries():
    today = datetime.date(2026, 12, 14)
    kind, site, term = taste.discover_query({'p': 'genre', 'k': 'movie', 'g': 'action,scifi'}, today)
    assert (kind, site) == ('movie', 'discover/movie') and 'with_genres=28,878' in term
    kind, site, term = taste.discover_query({'p': 'new', 'k': 'show', 'g': 'crime'}, today)
    assert site == 'discover/tv' and 'first_air_date.gte=2025-12-14' in term
    _, _, term = taste.discover_query({'p': 'gems', 'k': 'movie', 'g': 'drama'}, today, kids=True)
    assert 'sort_by=vote_average.desc' in term and 'certification.lte=PG' in term
    assert taste.discover_query({'p': 'anime'})[1] == 'discover/tv'
    assert taste.discover_query({'p': 'genre', 'k': 'show', 'g': 'horror'}) is None   # pas de genre TV


def test_interleave_mixes_without_duplicates_or_seen():
    a = [{'kind': 'movie', 'tmdb': '1'}, {'kind': 'movie', 'tmdb': '2'}, {'kind': 'movie', 'tmdb': '3'}]
    b = [{'kind': 'movie', 'tmdb': '2'}, {'kind': 'show', 'tmdb': '9'}]
    mixed = taste.interleave([a, b], seen={('movie', '3')})
    assert [(e['kind'], e['tmdb']) for e in mixed] == [('movie', '1'), ('movie', '2'), ('show', '9')]
    assert len(taste.interleave([a, b], limit=2)) == 2
    assert taste.drop_seen(a, {('movie', '1')}) == a[1:]


def test_strength_grows_with_history():
    assert taste.strength({'count': 0}) == 0
    assert 0 < taste.strength({'count': 3}) < taste.strength({'count': 12}) <= 100


# --- Plateformes --------------------------------------------------------------------------------

def test_platform_pages_filter_by_provider_region_and_genre():
    today = datetime.date(2026, 12, 14)
    rows = providers.plan('netflix', 'BE', today=today)
    assert 8 <= len(rows) < providers.ROWS
    for _text, _genre, kind, site, term in rows:
        assert 'with_watch_providers=8|1796' in term and 'watch_region=BE' in term
        assert site == ('discover/tv' if kind == 'show' else 'discover/movie')
    terms = [r[4] for r in rows]
    assert any('with_genres=28' in t for t in terms)                  # Films · Action
    assert any('with_genres=80' in t and r[2] == 'show' for r, t in zip(rows, terms))   # Séries · Crime
    assert any('primary_release_date.gte=2025-12-14' in t for t in terms)
    assert [r[0] for r in rows[:2]] == [providers.POPULAR_MOVIES, providers.POPULAR_SERIES]


def test_hulu_is_always_read_in_the_us_and_bad_regions_fall_back():
    assert all('watch_region=US' in r[4] for r in providers.plan('hulu', 'FR'))
    assert all('watch_region=FR' in r[4] for r in providers.plan('prime', 'zz9'))
    assert providers.plan('inconnu') == []


def test_anime_platform_and_kids_pages():
    anime = providers.plan('crunchyroll', 'FR')
    assert anime[0][0] == providers.POPULAR_ANIME and 'with_genres=16' in anime[0][4]
    assert sum('with_genres=16' in r[4] for r in anime) >= 6
    kids = providers.plan('disney', 'FR', kids=True)
    assert all(('certification.lte=PG' in r[4]) if r[2] == 'movie' else ('without_genres=' in r[4]) for r in kids)


def test_trakt_list_addresses():
    expected = 'users/gagnes/lists/netflix'
    for text in ('https://app.trakt.tv/users/gagnes/lists/netflix',
                 'https://trakt.tv/users/gagnes/lists/netflix?sort=rank,asc',
                 'trakt.tv/users/gagnes/lists/netflix', 'users/gagnes/lists/netflix', 'gagnes/netflix',
                 '  https://www.trakt.tv/users/gagnes/lists/netflix/  '):
        assert providers.parse_trakt(text) == expected, text
    for text in ('https://exemple.com/users/a/lists/b', 'https://exemple.com/lists/123', 'netflix', '', None,
                 'https://tvtime.trakt.tv/shows/123'):
        assert providers.parse_trakt(text) is None, text


def test_tv_time_and_profile_addresses():
    # Listes TV Time : le numéro de la liste suffit, Trakt la lit sans compte.
    tvtime = 'https://tvtime.trakt.tv/lists/32385660?name=Amazon+Prime+Shows&owner=14164134'
    assert providers.parse_trakt(tvtime) == 'lists/32385660'
    assert providers.name_hint(tvtime) == 'Amazon Prime Shows'
    assert providers.parse_trakt('https://trakt.tv/lists/32385660') == 'lists/32385660'
    assert providers.parse_trakt('trakt.tv/users/gagnes/lists/32385660') == 'lists/32385660'
    assert providers.name_hint('https://trakt.tv/users/gagnes/lists/netflix') == ''
    # Profils : toutes leurs listes.
    for text in ('https://tvtime.trakt.tv/profile/streamlists/lists', 'https://trakt.tv/users/streamlists/lists',
                 'https://app.trakt.tv/users/streamlists/lists/'):
        assert providers.parse_trakt(text) == 'users/streamlists/lists', text
    assert providers.is_profile('users/streamlists/lists')
    assert not providers.is_profile('users/gagnes/lists/netflix') and not providers.is_profile('lists/1')
    info = {'path': 'lists/32385660', 'id': '32385660'}
    assert providers.trakt_items_path(info, 'show') == 'lists/32385660/items/show'


def test_lists_refresh_daily_and_follow_profiles(tmp_path, monkeypatch):
    from raketa import store
    lists = store.JsonDict(str(tmp_path / 'trakt_lists.json'))
    monkeypatch.setattr(providers, 'trakt_store', lambda: lists)
    lists.set('lists/1', {'path': 'lists/1', 'id': '1', 'name': 'Trakt 1', 'count': 0, 'added': 1})
    lists.set('users/bob/lists', {'path': 'users/bob/lists', 'profile': True, 'name': 'bob', 'added': 2,
                                  'skip': ['9']})
    remote = {'1': {'id': '1', 'name': 'Amazon Prime Shows', 'count': 40}}
    profile = [{'id': '5', 'name': 'Netflix', 'count': 10}, {'id': '9', 'name': 'Retirée', 'count': 3}]
    changed = providers.refresh_lists(now=1000, resolve_one=lambda p: remote.get(p.split('/')[1]),
                                      resolve_many=lambda p: profile)
    assert changed
    names = dict((item['path'], item['name']) for item in providers.trakt_lists())
    assert names == {'lists/1': 'Amazon Prime Shows', 'lists/5': 'Netflix'}   # la liste retirée ne revient pas
    assert [p['path'] for p in providers.trakt_profiles()] == ['users/bob/lists']
    # Rien de neuf le lendemain : la rangée n'est pas rechargée.
    assert not providers.refresh_lists(now=2000, resolve_one=lambda p: remote.get(p.split('/')[1]),
                                       resolve_many=lambda p: profile)
    # Trakt injoignable : rien n'est perdu.
    assert not providers.refresh_lists(now=3000, resolve_one=lambda p: None, resolve_many=lambda p: None)
    assert len(providers.trakt_lists()) == 2


def test_store_merge_does_not_bring_back_a_removed_key(tmp_path):
    from raketa import store
    data = store.JsonDict(str(tmp_path / 'd.json'))
    data.set('a', 1)
    data.set('b', 2)
    snapshot = data.all()
    data.pop('b')                       # retirée par l'utilisateur pendant la vérification
    snapshot.update(a=10, c=3)
    data.merge(snapshot, new_keys={'c'})
    assert data.all() == {'a': 10, 'c': 3}


def test_trakt_list_reads_without_account_when_id_is_known():
    info = {'path': 'users/gagnes/lists/netflix', 'id': '12345'}
    assert providers.trakt_items_path(info, 'movie') == 'lists/12345/items/movie'
    assert providers.trakt_items_path(info, 'show') == 'lists/12345/items/show'
    assert providers.trakt_items_path({'path': info['path']}, 'movie') == 'users/gagnes/lists/netflix/items/movie'


def test_platform_tiles_exist_for_each_platform():
    folder = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'media', 'platforms')
    for key, *_ in providers.PLATFORMS:
        assert os.path.getsize(os.path.join(folder, key + '.jpg')) > 2000


def test_new_texts_exist_in_both_languages():
    ids = set()
    with open(os.path.join(ROOT, 'tools', 'i18n', 'plugin.tsv'), encoding='utf-8') as handle:
        for line in handle:
            parts = line.rstrip('\n').split('\t')
            if len(parts) == 3 and parts[0].isdigit() and parts[1] and parts[2]:
                ids.add(int(parts[0]))
    wanted = set(range(33280, 33311)) | set(range(33250, 33269)) | set(range(33270, 33277)) | {33242}
    assert wanted <= ids


def test_platform_tiles_leave_the_home_backdrop_plain():
    # La tuile n'a pas de fanart, et l'image de fond ignore les tuiles de plateforme : sinon
    # le nom écrit sur la tuile s'affichait en très grand, flou, derrière l'accueil.
    src = open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa',
                            'providers.py'), encoding='utf-8').read()
    start = src.index('def tile_art')
    assert "'fanart'" not in src[start:src.index('\ndef ', start + 1)]
    assert "item.setProperty('raketa.tile', '1')" in src
    skin = open(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes.xml'), encoding='utf-8').read()
    for name, prefix in (('FocusFanart', ''), ('TouchFanart', 'Container(5950).')):
        block = skin[skin.index('<variable name="%s">' % name):]
        first = block[:block.index('</value>')]
        assert '%sListItem.Property(raketa.tile)' % prefix in first
        assert first.endswith('background.jpg')


def test_platform_page_selects_my_lists_in_the_menu():
    # La page d'une plateforme n'est pas dans le menu : Gauche / Retour mènent à « Mes listes ».
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    import gen_sections
    at = gen_sections.sidebar_index()['lists']
    timers = open(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Timers.xml'), encoding='utf-8').read()
    jump = timers[timers.index('<name>raketa_section_jump</name>'):]
    first = jump[jump.index('<onstart'):]
    first = first[:first.index('</onstart>')]
    assert 'raketa.section),platform)' in first and 'SetFocus(9000,%d,absolute)' % at in first
