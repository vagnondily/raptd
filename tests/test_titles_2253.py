# -*- coding: utf-8 -*-
"""Tests 2.25.3 (sans Kodi) : le bon titre. Séries refaites sous le même nom, séries dérivées en torrent, films
dont un seul mot change, épisodes au-delà de 999, « Multi-Subs ». python3 -m pytest tests"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
from raketa import crawler, sources, textmatch, torrents  # noqa: E402

EPISODE, MOVIE = 'episode', 'movie'


class _Conf(object):
    """TMDB factice. answers : début d'adresse -> réponse."""
    api_key, lang, cache = 'k', 'fr-FR', None

    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def get(self, url, headers=None):
        self.asked.append(url)
        for part, data in self.answers.items():
            if '/%s' % part.replace('_', '/') in url:
                return (data, {}) if data is not None else None
        return {'results': []}, {}


def _tv(name, year, votes=500, ident=99):
    return {'id': ident, 'name': name, 'original_name': name, 'first_air_date': '%d-05-05' % year, 'vote_count': votes}


def _film(title, year, votes=500, ident=99):
    return {'id': ident, 'title': title, 'original_title': title, 'release_date': '%d-05-05' % year, 'vote_count': votes}


def _series(title, year, others, season=1, episode=5, alternative=(), seasons=(), **more):
    work = crawler.Work(EPISODE, title, None, season, episode, '7', **more)
    details = dict(_tv(title, year, ident=7), alternative_titles={'results': [{'title': t} for t in alternative]},
                   seasons=[{'name': 'Saison %d' % n, 'season_number': n, 'air_date': '%d-01-01' % y} for n, y in seasons])
    conf = _Conf(tv_7=details, search_tv={'results': [_tv(title, year, ident=7)] + others})
    work.about = lambda: crawler.tmdb_facts(work, conf)
    return work


def _item(label, site='s1', **params):
    return {'label': label, 'path': 'plugin://x/%s/%s/%s' % (site, label, params), 'folder': True,
            'params': dict(params, site=site)}


def _kept(work, *items, **more):
    return [(i['params'].get('sYear') or i['label'], bool(i.get('unsure')))
            for i in crawler.pick_results(work, list(items), **more)]


# --- Séries du même nom -----------------------------------------------------------------------------

def test_the_year_of_the_site_picks_the_right_charmed():
    new, old = _item('Charmed', sYear='2018'), _item('Charmed', sYear='1998')
    assert _kept(_series('Charmed', 2018, [_tv('Charmed', 1998, 3000)]), old, new) == [('2018', False)]
    assert _kept(_series('Charmed', 1998, [_tv('Charmed', 2018)]), old, new) == [('1998', False)]


def test_a_site_may_write_the_year_of_the_season():
    """Doctor Who (2005), saison 13 : 2021, plus près de la série de 2024."""
    work = _series('Doctor Who', 2005, [_tv('Doctor Who', 2024), _tv('Doctor Who', 1963)], season=13,
                   seasons=[(1, 2005), (13, 2021)])
    assert _kept(work, _item('Doctor Who', sYear='2021')) == [('2021', False)]
    assert _kept(work, _item('Doctor Who', sYear='2005')) == [('2005', False)]
    assert _kept(work, _item('Doctor Who', sYear='2024')) == []


def test_without_a_year_the_same_name_is_tried_last_and_said():
    work = _series('Charmed', 2018, [_tv('Charmed', 1998, 3000)])
    assert _kept(work, _item('Charmed', 'sans'), _item('Charmed', 'avec', sYear='2018')) == [
        ('2018', False), ('Charmed', True)]
    # Le site qui a joué l'épisode d'avant : plus de doute.
    assert _kept(work, _item('Charmed', 'sans'), near={'site': 'sans'}) == [('Charmed', False)]
    # Une homonyme inconnue, ou de la même année (doublon de TMDB), ne compte pas.
    assert _kept(_series('Dark', 2017, [_tv('Dark', 1990, 20), _tv('Dark', 2018)]), _item('Dark')) == [('Dark', False)]


def test_a_title_in_japanese_is_not_the_name_of_every_anime():
    """Naruto : ses suites passaient pour des séries du même nom, et la VF (site sans année) après la VOSTFR."""
    def anime(name, original, year, **more):
        return dict(_tv(name, year, **more), original_name=original)
    others = [anime('Naruto Shippuden', '\u30ca\u30eb\u30c8 \u75be\u98a8\u4f1d', 2007),
              anime('Boruto', '\u535a\u4eba\u4f20', 2017, ident=98)]
    work = _series('Naruto', 2002, others, alternative=['\u30ca\u30eb\u30c8', 'Naruto'])
    assert work.about()['runs'] == [] and ['Naruto Shippuden', 2007] in work.about()['near']
    assert _kept(work, _item('Naruto', 'vf')) == [('Naruto', False)]
    # Le vrai même titre, en japonais aussi : deux séries, une seule convient.
    twin = _series('Hunter', 1999, [anime('Hunter 2011', '\u30cf\u30f3\u30bf\u30fc', 2011)], alternative=['\u30cf\u30f3\u30bf\u30fc'])
    assert twin.about()['runs'] == [2011]


def test_the_live_action_series_never_casts_doubt_on_an_anime_site():
    """« One Piece » (1999) : la série avec acteurs de 2023 porte le même nom, et la VF d'un site d'animés, sans
    année, passait après la VOSTFR."""
    work = _series('One Piece', 1999, [dict(_tv('ONE PIECE', 2023, 3000), genre_ids=[10759, 35])])
    assert _kept(work, dict(_item('One Piece'), from_animes=True)) == [('One Piece', False)]
    assert _kept(work, _item('One Piece')) == [('One Piece', True)]              # site de séries : l'une ou l'autre
    drawn = _series('Hunter', 1999, [dict(_tv('Hunter', 2011, 3000), genre_ids=[16])])
    assert _kept(drawn, dict(_item('Hunter'), from_animes=True)) == [('Hunter', True)]


def test_tmdb_silent_changes_nothing_for_a_series():
    work = crawler.Work(EPISODE, 'Charmed', None, 1, 5, '7')
    assert _kept(work, _item('Charmed', sYear='1998')) == [('1998', False)]
    # La liste des homonymes manque : le reste sert, mais n'est pas gardé 30 jours.
    kept = {}
    conf = _Conf(tv_7=_tv('Charmed', 2018, ident=7), search_tv=None)
    conf.cache = type('C', (), {'get': lambda s, k, a: None, 'put': lambda s, k, v: kept.update({k: v})})()
    facts = crawler.tmdb_facts(crawler.Work(EPISODE, 'Charmed', None, 1, 5, '7'), conf)
    assert facts['year'] == 2018 and facts['runs'] == [] and kept == {}


# --- Torrents d'une autre série ---------------------------------------------------------------------

NEAR = {
    'The Walking Dead': (2010, ['Fear the Walking Dead', 'The Walking Dead : Daryl Dixon', 'The Walking Dead: Dead City']),
    'NCIS': (2003, ['NCIS : Los Angeles', 'NCIS : Nouvelle-Orléans', 'NCIS: Sydney']),
    'Narcos': (2015, ['Narcos : Mexico']),
    'Dexter': (2006, ['Dexter : New Blood', 'Dexter: Resurrection', 'Dexter : Les Origines', 'Dexter: Original Sin']),
    'Naruto': (2002, ['Naruto Shippuden']),
    'Dragon Ball': (1986, ['Dragon Ball Z', 'Dragon Ball Super', 'Dragon Ball GT']),
    'Power': (2014, ['Power Book II: Ghost', 'Power Book III: Raising Kanan']),
    'Lost': (2004, ['Lost in Space', 'Lost Girl']),
    'Kaamelott': (2005, []), 'Vikings': (2013, ['Vikings: Valhalla']), 'The Office': (2005, []), 'Dark': (2017, ['Dark Matter']),
}


def _judge(title, name, facts=True, **more):
    year, others = NEAR[title]
    work = _series(title, year, [_tv(other, year + 9) for other in others], **more)
    if not facts:
        work.about = lambda: None
    return crawler.judge_name(work, name)


@pytest.mark.parametrize('title, name', [
    ('The Walking Dead', 'Fear.The.Walking.Dead.S01E05.FRENCH.1080p.WEB.H264-B'),
    ('The Walking Dead', 'The.Walking.Dead.Daryl.Dixon.S01E05.MULTi.1080p'),
    ('The Walking Dead', 'The.Walking.Dead.Dead.City.S01E05.FRENCH.1080p.WEB.H264-D'),
    ('NCIS', 'NCIS.Los.Angeles.S01E05.FRENCH.720p.HDTV'),
    ('Narcos', 'Narcos.Mexico.S01E05.FRENCH.1080p.WEB.x264'),
    ('Dexter', 'Dexter.New.Blood.S01E05.FRENCH.1080p.WEB.H264'),
    ('Dexter', 'Dexter.Original.Sin.S01E05.FRENCH.WEB.H264'),
    ('Naruto', 'Naruto.Shippuden.S01E05.FRENCH.1080p.BluRay'),
    ('Dragon Ball', 'Dragon.Ball.Super.S01E05.FRENCH.1080p.BluRay'),
    ('Dragon Ball', 'Dragon.Ball.Z.S01E05.FRENCH.720p'),
    ('Lost', 'Lost.In.Space.S01E05.MULTi.1080p'),
    ('Dark', 'Dark.Matter.2024.S01E05.FRENCH.1080p'),
])
def test_the_torrent_of_another_series_is_refused(title, name):
    assert _judge(title, name) == 'other'
    assert _judge(title, name, facts=False) == 'unsure'            # TMDB muet : essayé en dernier


@pytest.mark.parametrize('title, name', [
    ('The Walking Dead', 'The.Walking.Dead.S01E05.FRENCH.1080p.WEB.H264-B'),
    ('The Walking Dead', '[ www.Torrent9.ph ] The.Walking.Dead.S01E05.FRENCH.HDTV'),
    ('The Walking Dead', 'www.Torrent9.ph - The.Walking.Dead.S01E05.FRENCH.HDTV'),
    ('Dark', 'Dark (2017) S01E05 MULTi 1080p NF WEB-DL'), ('Dark', 'Dark.S01.COMPLETE.MULTi.1080p'),
    ('Naruto', '[Judas] Naruto - 005 [1080p]'), ('Vikings', 'Vikings - Intégrale Saison 1 - FRENCH BDRip'),
    ('Kaamelott', 'Kaamelott Livre I S01E05 FRENCH'), ('The Office', 'The.Office.US.S01E05.1080p'),
    ('Dexter', 'Dexter.S01E05.REPACK.MULTi.1080p.BluRay'), ('Dexter', 'Dexter S01 (2006) 1080p BluRay x265'),
])
def test_the_torrent_of_the_right_series_stays_first(title, name):
    assert _judge(title, name) == '' and _judge(title, name, facts=False) == ''


def test_other_titles_of_the_series_are_its_own():
    name = 'NCIS Enquêtes spéciales S01E05 FRENCH'
    assert _judge('NCIS', name, alternative=['NCIS : Enquêtes spéciales']) == ''
    assert _judge('NCIS', name) == 'unsure'
    assert crawler.judge_name(_series('La Casa de Papel', 2017, [_tv('Berlin', 2023)], alternative=['Money Heist']),
                              'Money.Heist.S01E05.1080p.NF') == ''


def test_the_year_in_a_torrent_name_tells_the_two_charmed_apart():
    work = _series('Charmed', 2018, [_tv('Charmed', 1998, 3000)])
    assert crawler.judge_name(work, 'Charmed.1998.S01E05.FRENCH.DVDRip') == 'other'
    assert crawler.judge_name(work, 'Charmed.2018.S01E05.FRENCH.1080p') == ''


def test_refused_and_doubtful_torrents_never_pass_first():
    def torrent(name, seeds=50):
        return {'name': name, 'seeds': seeds, 'peers': 5, 'path': '', 'uri': name}
    info = {'kind': EPISODE, 'show': 'Dexter', 'title': 'Dexter S01E05', 'season': 1, 'episode': 5, 'tmdb': '7'}
    verdicts = {'Dexter.New.Blood.S01E05.FRENCH.1080p': 'other', 'Dexter.Machin.S01E05.FRENCH.1080p': 'unsure'}
    ranked, rejected, _ = torrents.rank([torrent(name) for name in list(verdicts) + ['Dexter.S01E05.720p']],
                                        sources.Prefs(), info, lambda name: verdicts.get(name, ''))
    assert [c['name'] for c in ranked] == ['Dexter.S01E05.720p', 'Dexter.Machin.S01E05.FRENCH.1080p']
    assert rejected == 1 and ranked[1]['unsure'] and 'unsure' not in ranked[0]


# --- Films dont un mot change --------------------------------------------------------------------------

def _movie(title, year, others=(), saga=(), alternative=()):
    work = crawler.Work(MOVIE, title, year, tmdb='7')
    details = dict(_film(title, year, ident=7), alternative_titles={'titles': [{'title': t} for t in alternative]})
    if saga:
        details['belongs_to_collection'] = {'id': 3}
    conf = _Conf(movie_7=details, search_movie={'results': [_film(title, year, ident=7)] + list(others)},
                 collection_3={'parts': [_film(t, y, ident=50 + y) for t, y in saga]})
    work.about = lambda: crawler.tmdb_facts(work, conf)
    return work


@pytest.mark.parametrize('title, year, label', [
    ('La Guerre des mondes', 2005, 'La Guerre des boutons'), ('Le Silence des agneaux', 1991, 'Le Silence des autres'),
    ('Le Monde de Nemo', 2003, 'Le Monde de Charlie'), ('Les Dents de la mer', 1975, 'Les Dents de la nuit'),
])
def test_one_word_replaced_is_another_film(title, year, label):
    aside = []
    assert _kept(_movie(title, year), _item(label), aside=aside) == [] and aside == []
    assert _kept(_movie(title, year), _item(label, sYear=str(year))) == []           # la même année ne suffit pas
    # TMDB muet : mis de côté, essayé tout à la fin avec un avertissement.
    assert _kept(crawler.Work(MOVIE, title, year, tmdb='7'), _item(label), aside=aside) == [] and len(aside) == 1


def test_a_missing_word_or_a_typo_waits_for_the_last_resort():
    for title, label in (('Le Cercle des poètes disparus', 'Le Cercle des disparus'),
                         ('Le Seigneur des anneaux', 'Le Seigneur des aneaux')):
        aside = []
        assert _kept(_movie(title, 1989), _item(label), aside=aside) == [] and [i['label'] for i in aside] == [label]
        assert _kept(_movie(title, 1989), _item(label, sYear='1989')) == [('1989', False)]
    assert _kept(_movie('Le Seigneur des anneaux', 2001, alternative=['Le Seigneur des bagues']),
                 _item('Le Seigneur des bagues')) == [('Le Seigneur des bagues', False)]


def test_two_films_of_the_same_year():
    others = [_film('La Nouvelle Guerre des boutons', 2011, 200)]
    labels = [_item('La Nouvelle Guerre des boutons', sYear='2011'), _item('La Guerre des boutons', 's2', sYear='2011')]
    work = _movie('La Guerre des boutons', 2011, others)
    assert [i['label'] for i in crawler.pick_results(work, labels[:1])] == []
    assert [i['label'] for i in crawler.pick_results(work, labels)] == ['La Guerre des boutons']


def test_a_whole_subtitle_or_a_saga_missing_is_not_a_word_replaced():
    assert _kept(_movie("Rocky III : L'Œil du tigre", 1982), _item('Rocky 3')) == [('Rocky 3', False)]
    assert _kept(_movie('Star Wars : Le Retour du Jedi', 1983), _item('Le Retour du Jedi')) == [('Le Retour du Jedi', False)]
    assert _kept(_movie('(500) jours ensemble', 2009), _item('(500) jours ensemble')) == [('(500) jours ensemble', False)]


def test_a_sequel_with_the_same_subtitle_is_not_the_first_film():
    work = _movie('Expendables : Unité spéciale', 2010, saga=[('Expendables 2 : Unité spéciale', 2012)])
    assert _kept(work, _item('Expendables 2 : Unité spéciale')) == []
    assert _kept(work, _item('Expendables : Unité spéciale')) == [('Expendables : Unité spéciale', False)]
    work = _movie("Avatar : La Voie de l'eau", 2022, saga=[('Avatar', 2009), ('Avatar : De feu et de cendres', 2025)])
    assert _kept(work, _item("Avatar 2 : La Voie de l'eau")) == [("Avatar 2 : La Voie de l'eau", False)]


# --- Numéros d'épisode ----------------------------------------------------------------------------------

def _refused(name, season, episode, **more):
    info = dict({'kind': EPISODE, 'season': season, 'episode': episode, 'show': 'One Piece'}, **more)
    return torrents.analyse({'name': name}, info)['reason'] == 'episode'


def test_episodes_beyond_999():
    for name in ('One.Piece.S21E1085.FRENCH.1080p.WEB.H264', 'One.Piece.E1090.VF.1080p', 'One.Piece.S21E1071E1072',
                 '[SubsPlease] One Piece - 1085 (1080p)', 'One Piece Episode 1085 VF 1080p', 'One.Piece.S01E1070'):
        assert _refused(name, 21, 1099, anime=True), name
    for name in ('One.Piece.S21E1071.VOSTFR.1080p.WEB.H264', '[SubsPlease] One Piece - 1071 (1080p)', 'One Piece E1071 VF',
                 'One.Piece.S21E1060-1085.VOSTFR', 'One.Piece.E1060-E1085', 'One Piece Integrale VOSTFR 1080p'):
        assert not _refused(name, 21, 1071, anime=True), name
    # Une qualité ou une année n'est pas un épisode.
    for name in ('Titre.S02E08-1080.WEB', 'Titre.S02E08-2019.WEB', 'Titre S02E08 1080p'):
        assert not _refused(name, 2, 8) and _refused(name, 2, 9), name
    assert _refused('Titre Episode 7 FRENCH', 1, 5) and not _refused('Titre Episode 5 FRENCH', 1, 5)
    assert not _refused('Titre Episode 30 FRENCH', 2, 5)           # peut compter depuis le début de la série


def test_an_anime_whose_title_ends_with_a_number():
    """« Kaiju No. 8 Épisode 11 » : vStream lit « saison 8 »."""
    def explore(title, season, folder, link):
        work = crawler.Work(EPISODE, title, None, season, 11, '7', anime=True)
        page = {'label': folder, 'path': 'p', 'folder': True, 'params': {}}
        children = [{'label': 'Episode 11', 'path': 'e', 'folder': True, 'params': dict(link, site='a')}]
        host = [{'label': 'VF', 'path': 'h', 'folder': False, 'params': {'function': 'play', 'site': 'cHosterGui',
                                                                         'sMediaUrl': 'http://h/1', 'sHosterIdentifier': 'x'}}]
        explorer = crawler.Explorer(work, lambda path: children if path == 'p' else host, lambda: False)
        explorer.explore(page, 0)
        return len(explorer.found)
    assert explore('Kaiju No. 8', 2, 'Kaiju No. 8 - Saison 2', {'sSeason': '8', 'sEpisode': '11'}) == 1
    assert explore('86', 1, '86 - Saison 1', {'sSeason': '86', 'sEpisode': '11'}) == 1
    assert explore('Kaiju No. 8', 2, 'Kaiju No. 8 - Saison 2', {'sSeason': '3', 'sEpisode': '11'}) == 0


# --- Langue ---------------------------------------------------------------------------------------------

def test_several_subtitles_are_not_the_french_sound():
    for name in ('[Judas] Jujutsu Kaisen - S02E05 [1080p][Multi-Subs]', 'The Substance 2024 WEB-DL Multi Sub x264',
                 'RRR (2022) Hindi-English Dual Audio x264', 'Film Multi Subtitles'):
        assert textmatch.detect_lang(name) != 'multi', name
    for name in ('Film.MULTi.1080p', 'Film.MULTI.VFF.Multi-Subs', 'Film VF et VO', 'Film [MULTI]', 'Film Multi Audio'):
        assert textmatch.detect_lang(name) == 'multi', name
