# -*- coding: utf-8 -*-
"""« Mes listes » : plateformes et listes Trakt en tête, listes d'une plateforme trouvées toutes seules."""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import gen_sections  # noqa: E402
from test_french_and_rows_222 import home  # noqa: E402,F401
from raketa import lists, platlists, providers  # noqa: E402

FIXTURES = (home,)


def _rows(key):
    return [rows for k, _t, _i, rows in gen_sections.SECTIONS if k == key][0]


def test_my_lists_opens_on_the_platforms():
    rows = _rows('lists')
    assert 'a=providers' in rows[0][1] and 'a=trakt_lists' in rows[1][1]
    assert [r[1] for r in rows[2:4]] == ['@downloads', '@queue']
    # les listes de l'utilisateur sont publiées dans les rangées prévues par le skin
    for k in range(1, gen_sections.LISTS + 1):
        assert 'raketa.lists.r%d.' % k in rows[lists.FIRST_ROW - 2 + k][1]
    # aucune rangée vide ne peut cacher « Gérer mes listes »
    assert gen_sections.first_depth('lists', rows) == len(rows)


def test_platforms_are_on_the_home_page_too():
    first = _rows('home')
    assert any('a=providers' in r[1] for r in first[:4]) and len(first) <= gen_sections.ROWS


def test_a_platform_page_starts_with_its_trakt_lists(monkeypatch):
    from raketa import kodi, profiles
    monkeypatch.setattr(kodi, 'T', lambda number: 'T%d %%s' % number)
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    title, rows = providers.rows_for('netflix')
    assert title == 'Netflix' and len(rows) <= providers.ROWS <= providers.SKIN_ROWS
    assert ['k=show' in rows[0][1], 'k=movie' in rows[1][1], 'k=lists' in rows[2][1]] == [True] * 3
    assert all('a=plat&' in r[1] for r in rows[:3]) and len(rows) > 8      # puis les rangées TMDB
    _title, anime = providers.rows_for('crunchyroll')
    assert 'k=show' in anime[0][1] and 'k=lists' in anime[1][1]
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    assert not any('a=plat&' in r[1] for r in providers.rows_for('disney')[1])


def test_a_list_found_for_a_platform_opens_without_being_saved(monkeypatch, tmp_path):
    from raketa import store
    monkeypatch.setattr(providers, 'trakt_store', lambda: store.JsonDict(str(tmp_path / 'l.json')))
    title, rows = providers.rows_for('trakt:lists/602', 'Prime Movies')
    assert title == 'Prime Movies' and len(rows) == 2
    assert providers.rows_for('trakt:users/x/lists', '') == ('', [])


def test_names_and_kinds():
    ok = {'netflix': 'Netflix Originals', 'prime': 'Amazon Prime Shows', 'disney': 'Disney+ Movies', 'apple': 'Apple TV+',
          'canal': 'Canal+ Séries', 'max': 'HBO Max', 'paramount': 'Paramount Plus', 'hulu': 'HULU', 'crunchyroll': 'Crunchyroll'}
    for key, name in ok.items():
        assert platlists.matches(key, name), name
    for key, name in (('disney', 'Disney classics'), ('canal', 'Canal Street'), ('max', 'Mad Max'), ('prime', 'Optimus Prime'),
                      ('apple', 'Apple pie')):
        assert not platlists.matches(key, name), name
    assert platlists.kind_of('apple', 'Apple TV+') == '' and platlists.kind_of('apple', 'Apple TV+ Shows') == 'show'
    assert platlists.kind_of('netflix', 'Netflix Movies') == 'movie' and platlists.kind_of('netflix', 'Netflix Movies & Shows') == ''
    infos = [{'id': '1', 'name': 'Netflix Movies'}, {'id': '2', 'name': 'Netflix Shows'}, {'id': '3', 'name': 'Netflix'}]
    assert [i['id'] for i in platlists.for_kind('netflix', infos, 'show')] == ['2', '3']


def _answers():
    def item(i, name, count, likes=0):
        return {'name': name, 'item_count': count, 'likes': likes, 'ids': {'trakt': i, 'slug': 'x'}, 'user': {}}
    return {'users/gagnes/lists/netflix': item(7, 'Netflix', 300),
            'search/list?query=netflix&page=1&limit=40': [
                {'list': item(20, 'Netflix peu aimée', 50, 1)}, {'list': item(21, 'Best of Netflix', 50, 90)},
                {'list': item(22, 'Netflix courte', 3, 999)}, {'list': item(23, 'Sans rapport', 80, 500)}]}


def test_lists_are_found_ranked_and_kept_one_day(monkeypatch, tmp_path, home):
    from raketa import store
    data = store.JsonDict(str(tmp_path / 'p.json'))
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [])
    asked, answers = [], _answers()

    def api(path, timeout=0):
        asked.append(path)
        return answers.get(path)

    def profile(path):
        return [{'id': '9', 'name': 'Netflix Shows', 'count': 40}, {'id': '10', 'name': 'Hulu', 'count': 40}]
    now = time.time()
    found = platlists.lists_of('netflix', now=now, api=api, profile=profile, data=data)
    assert [i['id'] for i in found] == ['7', '9', '21', '20']
    count = len(asked)
    platlists.lists_of('netflix', now=now + 3600, api=api, profile=profile, data=data)
    assert len(asked) == count                                      # relu une fois par jour
    # Trakt muet le lendemain : le dernier choix reste, et on ne redemande pas à chaque rangée
    down = lambda *a, **k: asked.append('x') and None               # noqa: E731
    later = now + 25 * 3600
    keep = ['7', '9', '21', '20']
    count = len(asked)
    assert [i['id'] for i in platlists.lists_of('netflix', now=later, api=down, profile=down, data=data)] == keep
    assert len(asked) == count                                      # affichées tout de suite ; le service relira
    assert platlists.refresh_due(api=down, profile=down, data=data, now=later) and len(asked) > count
    assert not platlists.refresh_due(api=down, profile=down, data=data, now=later)
    count = len(asked)
    assert [i['id'] for i in platlists.lists_of('netflix', now=later + 60, api=down, profile=down, data=data)] == keep
    assert not platlists.refresh_due(api=down, profile=down, data=data, now=later + 60) and len(asked) == count
    assert platlists.lists_of('inconnu') == []


def test_the_users_own_list_comes_first(monkeypatch, tmp_path):
    from raketa import store
    data = store.JsonDict(str(tmp_path / 'p.json'))
    data.set('netflix', {'time': time.time(), 'ok': True, 'lists': [{'id': '7', 'name': 'Netflix'}, {'id': '9', 'name': 'Netflix Shows'}]})
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [{'id': '9', 'name': 'Netflix Shows', 'path': 'lists/9'}])
    assert [i['id'] for i in platlists.lists_of('netflix', data=data)] == ['9', '7']


def test_a_profile_with_many_lists_is_read_in_full(monkeypatch):
    every = [{'name': 'L%d' % n, 'ids': {'trakt': n + 1}, 'item_count': 5} for n in range(130)]

    def api(path, timeout=0):
        base, query = path.split('?')
        page, limit = [int(x.split('=')[1]) for x in query.split('&')]
        assert base == 'users/streamlists/lists' and limit >= 100
        return every[(page - 1) * limit:page * limit]
    monkeypatch.setattr(providers, '_api', api)
    assert len(providers.resolve_profile('users/streamlists/lists')) == 130
    monkeypatch.setattr(providers, '_api', lambda path, timeout=0: None)
    assert providers.resolve_profile('users/streamlists/lists') is None
