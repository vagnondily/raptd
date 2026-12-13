# -*- coding: utf-8 -*-
"""Recherche par catégories, sagas, listes de lecture et file « À suivre »."""
from raketa import catalog, discover, lists, suggest


def _movie(title, tmdb, genre='Drame'):
    return {'kind': 'movie', 'title': title, 'tmdb': str(tmdb), 'genre': genre,
            'path': catalog.plugin_url(a='play', k='movie', id=tmdb, t=title)}


def _show(title, tmdb, genre='Drame'):
    return {'kind': 'show', 'title': title, 'tmdb': str(tmdb), 'genre': genre, 'folder': True,
            'path': catalog.plugin_url(a='browse', u='x', n=title)}


def test_search_results_are_split_into_movies_shows_and_animation():
    movies = [_movie('Dune', 438631, 'Science-Fiction, Aventure'),
              _movie('Dune : Le Film d’animation', 1, 'Animation, Science-Fiction'),
              {'kind': 'folder', 'title': 'Sites'}]
    shows = [_show('Dune : Prophecy', 90228, ['Science-Fiction & Fantastique', 'Drame']),
             _show('Naruto', 46260, ['Animation', 'Action & Aventure'])]
    groups = discover.split(movies, shows)
    assert [e['title'] for e in groups['movies']] == ['Dune']
    assert [e['title'] for e in groups['shows']] == ['Dune : Prophecy']
    assert [e['title'] for e in groups['anime']] == ['Dune : Le Film d’animation', 'Naruto']


def test_empty_categories_are_not_shown_and_sites_come_last():
    labels = {'movies': 'Films (%d)', 'shows': 'Séries (%d)', 'anime': 'Animés (%d)',
              'sagas': 'Sagas (%d)', 'tv': 'Chaînes TV (%d)', 'sites': 'Sur les sites'}
    plan = discover.row_plan({'movies': 3, 'shows': 0, 'anime': 1, 'sagas': 2, 'tv': 0}, labels)
    assert [p[0] for p in plan] == ['movies', 'anime', 'sagas', 'sites']
    assert plan[0][1] == 'Films (3)'
    assert plan[-1] == ('sites', 'Sur les sites', 'wide')
    # Rien trouvé : il reste la recherche sur les sites de vStream.
    assert [p[0] for p in discover.row_plan({}, labels)] == ['sites']


def test_channels_match_the_search_without_accents_or_case():
    channels = [{'label': 'Canal+ Afrique'}, {'label': 'TVM Madagascar'}, {'label': 'France 2'},
                {'label': 'Télé Réunion'}, {'label': 'M6'}]
    assert [c['label'] for c in discover.match_channels(channels, 'canal')] == ['Canal+ Afrique']
    assert [c['label'] for c in discover.match_channels(channels, 'tele')] == ['Télé Réunion']
    assert discover.match_channels(channels, '') == []


def test_saga_shows_the_other_films_and_finds_the_next_one():
    parts = [_movie('Dune', 438631), _movie('Dune : Deuxième partie', 693134), _movie('Dune : Messiah', 1170608)]
    assert [e['tmdb'] for e in discover.other_parts(parts, 438631)] == ['693134', '1170608']
    assert discover.next_part(parts, 438631)['title'] == 'Dune : Deuxième partie'
    assert discover.next_part(parts, 1170608) is None
    assert discover.next_part(parts, 42) is None
    assert 'showSagaMovies' in discover.saga_path(726871) and 'collection%2F726871' in discover.saga_path(726871)


def test_saga_search_keeps_only_collections():
    entries = [{'kind': 'folder', 'folder': True, 'title': 'Dune - Saga'},
               {'kind': 'next', 'folder': True, 'title': 'Page 2'},
               _movie('Dune', 438631)]
    assert [e['title'] for e in discover.sagas_only(entries)] == ['Dune - Saga']


def test_tmdb_details_give_the_saga():
    found = suggest.parse_details({'imdb_id': 'tt1160419', 'poster_path': '/p.jpg',
                                   'belongs_to_collection': {'id': 726871, 'name': 'Dune - Saga',
                                                             'poster_path': '/s.jpg', 'backdrop_path': None}})
    assert found['saga']['id'] == '726871'
    assert found['saga']['name'] == 'Dune - Saga'
    assert found['saga']['poster'].endswith('/w342/s.jpg') and found['saga']['fanart'] == ''
    assert 'saga' not in suggest.parse_details({'imdb_id': 'tt0137523', 'belongs_to_collection': None})


def test_lists_add_once_reorder_rename_and_delete(tmp_path):
    store = lists.Lists(str(tmp_path / 'lists.json'))
    dune = lists.make_entry('movie', 'Dune', catalog.plugin_url(a='play', k='movie', id=438631, t='Dune', y=2021),
                            438631, 2021)
    fight = lists.make_entry('movie', 'Fight Club', catalog.plugin_url(a='play', k='movie', id=550, t='Fight Club',
                                                                       y=1999), 550, 1999)
    assert store.create('Ma liste')
    assert store.add('Ma liste', dune)
    assert store.add('Ma liste', fight)
    assert not store.add('Ma liste', dune)                   # pas de doublon
    assert store.move_top('Ma liste', fight['key'])
    assert [e['title'] for e in store.items('Ma liste')] == ['Fight Club', 'Dune']
    assert store.rename('Ma liste', 'Week-end')
    assert store.names() == ['Week-end']
    assert store.remove('Week-end', dune['key'])
    assert store.delete('Week-end') and store.names() == []


def test_list_count_is_limited_and_the_queue_is_hidden(tmp_path):
    store = lists.Lists(str(tmp_path / 'lists.json'))
    for n in range(lists.MAX_LISTS):
        assert store.create('Liste %d' % n)
    assert not store.create('Une de trop')
    store.add(lists.QUEUE, lists.make_entry('movie', 'Dune', catalog.plugin_url(a='play', k='movie', id=1, t='Dune')))
    assert lists.QUEUE not in store.names()
    assert store.head()['title'] == 'Dune'


def test_queue_entry_leaves_when_its_title_starts(tmp_path):
    # La clé d'un titre de la file est celle de la reprise : le service la retrouve au démarrage.
    from raketa import store as store_module
    store = lists.Lists(str(tmp_path / 'lists.json'))
    url = catalog.plugin_url(a='play', k='episode', id=1399, t='Game of Thrones', s=1, e=2)
    store.add(lists.QUEUE, lists.make_entry('episode', 'Game of Thrones S01E02', url, 1399))
    key = store_module.work_key('episode', 'Game of Thrones', None, '1399', '1', '2')
    assert store.played(key)
    assert store.queue() == []


def test_play_all_turns_shows_into_their_next_episode():
    movie = lists.make_entry('movie', 'Dune', catalog.plugin_url(a='play', k='movie', id=1, t='Dune'), 1)
    show = lists.make_entry('show', 'Dark', catalog.plugin_url(a='browse', u='x', n='Dark'), 70523, folder=True)
    assert lists.playable_url(movie) == movie['url']
    first = lists.playable_url(show)
    assert 'k=episode' in first and 's=1' in first and 'e=1' in first
    after = lists.playable_url(show, last_episode=(2, 5, True))
    assert 's=2' in after and 'e=6' in after
    again = lists.playable_url(show, last_episode=(2, 5, False))
    assert 'e=5' in again
    assert lists.playable_url(lists.make_entry('folder', 'Sites', 'plugin://x/')) == ''


def test_queue_card_looks_like_the_next_episode_card():
    entry = lists.make_entry('movie', 'Dune', 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=1&t=Dune',
                             1, art={'fanart': 'f.jpg', 'poster': 'p.jpg'})
    card = lists.as_upcoming(entry, entry['url'], {})
    assert card['name'] == 'Dune' and card['thumb'] == 'f.jpg' and card['queue'] == '1'
    assert card['url'] == entry['url']


def test_big_iptv_lists_test_favourite_and_near_countries_first():
    from raketa import iptvorg

    def ch(name, tvg_id):
        return {'name': name, 'url': 'http://x/' + name, 'attrs': {'tvg-id': tvg_id}}
    world = [ch('BBC', 'BBCOne.uk@SD'), ch('TF1', 'TF1.fr@SD'), ch('Perso', ''), ch('TVM', 'TVM.mg@SD'),
             ch('Antenne Réunion', 'AntenneReunion.re@SD'), ch('CNN', 'CNN.us@SD'), ch('Kolo', 'Kolo.mg@HD')]
    ordered, skipped = iptvorg.test_order(world, ['mg'], 'fr', limit=5)
    assert [c['name'] for c in ordered] == ['TVM', 'Kolo', 'TF1', 'Antenne Réunion', 'Perso']
    assert sorted(c['name'] for c in skipped) == ['BBC', 'CNN']
    everything, none = iptvorg.test_order(world, ['mg'], 'fr')
    assert len(everything) == 7 and none == []


def test_trakt_series_open_their_seasons_and_films_play():
    from raketa import catalog
    show = catalog.convert({'label': 'Arcane', 'folder': True, 'art': {'poster': 'p.jpg'},
                            'path': 'plugin://plugin.video.vstream/?site=globalSearch&function=showSearch'
                                    '&sCat=2&sTmdbId=94605&searchtext=Arcane&sMovieTitle=Arcane'
                                    '&siteUrl=https%3A%2F%2Fapi.trakt.tv%2Fshows%2Ftrending%2F1'})
    assert show['kind'] == 'show' and show['folder'] and show['tmdb'] == '94605'
    assert 'showSeriesSaison' in show['path'] and 'tv%252F94605' in show['path']
    film = catalog.convert({'label': 'Dune', 'folder': True,
                            'path': 'plugin://plugin.video.vstream/?site=globalSearch&function=showSearch'
                                    '&sCat=1&sTmdbId=438631&searchtext=Dune&sMovieTitle=Dune'})
    assert film['kind'] == 'movie' and 'a=play' in film['path'] and 'id=438631' in film['path']
    assert 'site=cTrakt' in catalog.ROWS['trakt_anime_trending']
    assert 'genres%3Danime' in catalog.ROWS['trakt_anime_trending']


def test_every_skin_row_exists_in_the_catalogue():
    import re
    from raketa import catalog
    text = open('tools/gen_sections.py', encoding='utf-8').read()
    used = set(re.findall(r"row\('([a-z_]+)'", text))
    assert used and not (used - set(catalog.ROWS)), used - set(catalog.ROWS)


def test_tv_favourites_toggle_and_come_first(tmp_path):
    from raketa import tvfav
    fav = tvfav.Favourites(str(tmp_path / 'fav.json'))
    assert fav.toggle('TVM', 'tvm.png') is True
    assert fav.toggle('Canal+ Afrique') is True
    assert fav.has('tvm') and fav.names() == ['TVM', 'Canal+ Afrique']
    assert fav.toggle('TVM') is False and fav.names() == ['Canal+ Afrique']
    fav.toggle('TVM')
    channels = [{'label': n} for n in ('France 24', 'TVM', 'Arte', 'Canal+ Afrique')]
    assert [c['label'] for c in tvfav.favourites_first(channels, fav.names())] == \
        ['Canal+ Afrique', 'TVM', 'France 24', 'Arte']


def test_favourite_channels_lead_the_m3u_with_their_own_group():
    from raketa import tvfav
    text = ('#EXTM3U url-tvg="http://guide"\n'
            '#EXTINF:-1 tvg-id="A.fr" group-title="Info",France 24\nhttp://a\n'
            '#EXTINF:-1 tvg-id="T.mg" group-title="Généralistes",TVM\n#EXTVLCOPT:http-user-agent=x\nhttp://t\n'
            '#EXTINF:-1 tvg-id="R.mg",RTA\nhttp://r\n')
    out = tvfav.mark_m3u(text, ['RTA', 'TVM'], '⭐ Favoris')
    lines = out.splitlines()
    assert lines[0] == '#EXTM3U url-tvg="http://guide"'
    assert lines[1] == '#EXTINF:-1 tvg-id="R.mg" group-title="⭐ Favoris",RTA' and lines[2] == 'http://r'
    assert lines[3] == '#EXTINF:-1 tvg-id="T.mg" group-title="⭐ Favoris;Généralistes",TVM'
    assert lines[4] == '#EXTVLCOPT:http-user-agent=x' and lines[5] == 'http://t'
    assert lines[6] == '#EXTINF:-1 tvg-id="A.fr" group-title="Info",France 24'
    # Retirer un favori lui rend son groupe d'origine (et le remet après les favoris).
    back = tvfav.mark_m3u(out, ['RTA'], '⭐ Favoris')
    assert '#EXTINF:-1 tvg-id="T.mg" group-title="Généralistes",TVM' in back.splitlines()
    assert tvfav.mark_m3u(back, ['RTA'], '⭐ Favoris') == back


def test_starred_channel_label_is_the_same_favourite(tmp_path):
    # La rangée « Chaînes TV » affiche « ★ TVM HD » : retirer le favori depuis ce libellé doit marcher.
    from raketa import tvfav
    fav = tvfav.Favourites(str(tmp_path / 'fav.json'))
    fav.toggle('TVM HD')
    assert tvfav.key(u'★ TVM HD') == tvfav.key('TVM HD')
    assert fav.has(u'★ TVM HD')
    assert fav.toggle(u'★ TVM HD') is False and fav.names() == []
