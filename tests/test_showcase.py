# -*- coding: utf-8 -*-
"""Diaporama de l'installation : vrais titres du moment, un par scène, jamais inventés."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))

from raketa import showcase  # noqa: E402


def _tmdb(name, n, **extra):
    entry = {'title': name, 'poster_path': '/p%d.jpg' % n, 'backdrop_path': '/b%d.jpg' % n,
             'release_date': '2024-03-01', 'genre_ids': [878, 12], 'vote_average': 8.24,
             'overview': ' Résumé %d ' % n}
    entry.update(extra)
    return entry


def test_parse_keeps_only_complete_safe_titles():
    found = showcase.parse([_tmdb('Dune', 1), _tmdb('Sans fond', 2, backdrop_path=None),
                            _tmdb('Adulte', 3, adult=True), 'pas un titre'], 'movie')
    assert [f['name'] for f in found] == ['Dune']
    dune = found[0]
    assert dune['year'] == '2024' and dune['genre'] == 'Science-fiction' and dune['rating'] == 8.2
    assert dune['poster'].endswith('/w342/p1.jpg') and dune['fanart'].endswith('/w780/b1.jpg')
    assert dune['overview'] == 'Résumé 1'
    assert showcase.meta_line(dune) == '2024  ·  Science-fiction  ·  ★ 8.2'


def test_series_use_name_and_first_air_date_in_english():
    found = showcase.parse([{'name': 'Arcane', 'poster_path': '/a', 'backdrop_path': '/b',
                             'first_air_date': '2021-11-06', 'genre_ids': [10765]}], 'tv', 'en')
    assert found[0]['name'] == 'Arcane' and found[0]['year'] == '2021'
    assert found[0]['genre'] == 'Sci-fi & fantasy'


def test_each_scene_gets_a_different_title_and_the_row_the_rest():
    pools = {'movie': showcase.parse([_tmdb('Film %d' % i, i) for i in range(10)], 'movie'),
             'tv': showcase.parse([_tmdb('Série %d' % i, 20 + i) for i in range(3)], 'tv'),
             'anime': showcase.parse([_tmdb('Animé', 40)], 'anime')}
    picks, row = showcase.assign(pools)
    assert set(picks) == {'home', 'play', 'resume', 'upnext', 'skip', 'tracks'}
    assert picks['upnext']['kind'] == 'tv' and picks['skip']['name'] == 'Animé'
    names = [p['name'] for p in picks.values()] + [r['name'] for r in row]
    assert len(names) == len(set(names))                   # jamais deux fois le même titre
    assert len(row) == showcase.ROW


def test_missing_anime_falls_back_and_nothing_means_empty_scenes():
    pools = {'movie': showcase.parse([_tmdb('Film %d' % i, i) for i in range(8)], 'movie')}
    picks, row = showcase.assign(pools)
    assert picks['skip']['kind'] == 'movie' and picks['upnext']['kind'] == 'movie'
    few = {'movie': showcase.parse([_tmdb('Film %d' % i, i) for i in range(2)], 'movie')}
    assert set(showcase.assign(few)[0]) == {'home', 'play'}   # les autres scènes restent vides
    assert showcase.assign({}) == ({}, [])


def test_scenes_tv_and_guide_show_no_media():
    kinds = {name: kind for name, _t, _x, kind in showcase.SLIDES}
    assert kinds['tv'] is None and kinds['guide'] is None and len(showcase.SLIDES) == 8
