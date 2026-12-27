# -*- coding: utf-8 -*-
"""2.25.0, recherche et lancement : lots de torrents, suite jouée à la place du film voulu, titre court en
dernier recours (« Vaiana »), lien débridé relancé, titre recliqué pendant sa recherche, épisodes spéciaux."""
import os
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401

from raketa import textmatch  # noqa: E402
from raketa import (crawler, debrid, direct, downloads, hoststats, kodi, links, player, relay, sources,  # noqa: E402
                    store, sync, torrents, vstream)

FIXTURES = (home, settings)
MOVIE, EPISODE = 'movie', 'episode'
with open(os.path.join(os.path.dirname(__file__), '..', 'tools', 'i18n', 'plugin.tsv'), encoding='utf-8') as _table:
    TEXTS = dict((int(row[0]), row[2]) for row in (line.rstrip('\n').split('\t') for line in _table)
                 if len(row) > 2 and row[0].isdigit())                        # les vrais textes français


# --- Torrents : lots de plusieurs saisons, épisodes doubles -------------------------------------------

def _refused(name, season, episode, **more):
    info = dict({'kind': 'episode', 'season': season, 'episode': episode, 'title': 'Show'}, **more)
    return torrents.analyse({'name': name, 'seeds': 50, 'size': 9e9}, info).get('reason') == 'episode'


@pytest.mark.parametrize('name, season, episode', [
    ('Breaking.Bad.S01-S05.COMPLETE.MULTi.1080p.BluRay.x265', 3, 5),
    ('Breaking.Bad.S01-05.MULTi.1080p', 3, 5),
    ('Show Season 1-6 1080p', 4, 2),
    ('Show S01 thru S04', 2, 9),
    ('Show Saisons 1 à 4 FRENCH', 3, 1),
    ('Show S01 \u2013 S05 MULTi', 3, 1),
    ('Show.S02E08-E09.MULTi.1080p.WEB', 2, 9),
    ('Show S02E08-10 1080p', 2, 9),
    ('Show S02E08-S02E10', 2, 9),
    ('Show S01E01-S04E10 Complete', 2, 9),
    ('Show 2x08-10', 2, 9),
    ('Show S02E08 & E09 720p', 2, 9),
    ('Show.S02E08E09.1080p', 2, 9),
    ('Show Saison 2 Épisodes 1-8 VF', 2, 5),
])
def test_a_pack_or_a_double_episode_is_kept_for_all_it_holds(name, season, episode):
    assert not _refused(name, season, episode)


@pytest.mark.parametrize('name, season, episode', [
    ('Show Season 2 Episode 5', 2, 9),
    ('Show Season 2 Ep 5 1080p', 2, 9),
    ('Show S02 1080p E05', 2, 9),
    ('Show S02E05E06E07', 2, 9),
    ('Show S01-S05', 6, 1),
    ('Show.S02E08-E09', 2, 10),
    # Un nombre après l'épisode n'est pas une suite d'épisodes.
    ('Show S02E08 - 13 Reasons', 2, 9),
    ('Show S02E08-720p', 2, 9),
    ('Show S02E08-1080p', 2, 9),
])
def test_another_episode_written_another_way_is_refused(name, season, episode):
    assert _refused(name, season, episode)


@pytest.mark.parametrize('name, season, episode, refused', [
    ('[Judas] Titre S2 - 08 [1080p]', 2, 8, False),            # la saison 2, pas les saisons 2 à 8
    ('[Judas] Titre S2 - 08 [1080p]', 5, 1, True),
    ('Titre S02-05 VOSTFR', 2, 5, False),
    ('Titre S02-05 VOSTFR', 4, 1, True),
    ('Titre Saison 2-08 VOSTFR', 4, 1, True),
    ('[HorribleSubs] Titre S3 - 38 [1080p]', 3, 1, False),     # compté depuis le début de la série
    ('Titre S02 - 01 ~ 18 [1080p]', 2, 5, False),
])
def test_anime_names_are_read_as_before(name, season, episode, refused):
    assert _refused(name, season, episode, anime=True) is refused


@pytest.mark.parametrize('name', [
    'Show - Saison 2 - 13 épisodes - VF', 'Show S02 MULTi 1080p - 5.1 DDP', 'Show S02 10bit x265',
    'Show.S02E05.MULTi.1080p', 'Show.S02.COMPLETE.720p', 'Show Integrale S01 a S05 FRENCH',
])
def test_ordinary_names_of_the_right_season_are_kept(name):
    assert not _refused(name, 2, 5)


# --- Une suite à la place du film voulu ------------------------------------------------------------

def _facts(*titles, **more):
    return dict({'titles': list(titles), 'parts': [], 'saga': [], 'older': []}, **more)


def _work(kind, title, year=None, facts=None, **more):
    numbers = {} if kind == MOVIE else {'season': 1, 'episode': 1}
    work = crawler.Work(kind, title, year=year, tmdb='999', **dict(numbers, **more))
    work.asked = []
    work.about = lambda: work.asked.append(1) or facts
    return work


def _item(label, site='site', **params):
    params = dict({'site': site, 'sourceName': site}, **params)
    return {'label': label, 'path': 'page|%s|%s|%s' % (site, label, params.get('sThumb', '')), 'folder': True,
            'params': params}


def _kept(work, *labels):
    items = [_item(label) if isinstance(label, str) else label for label in labels]
    return [item['label'] for item in crawler.pick_results(work, crawler.own_values(work, items))]


SAGA = {
    'Joker': (2019, ['Joker : Folie à deux', 'Joker: Folie à Deux'], ['Joker : Folie à deux']),
    'Avatar': (2009, ["Avatar : La Voie de l'eau", 'Avatar : De feu et de cendres'],
               ["Avatar : La Voie de l'eau", 'Avatar : De feu et de cendres']),
    'Alien': (1979, ['Alien : Romulus', 'Alien : Covenant'], ['Alien : Romulus', 'Alien : Covenant']),
    'Saw': (2004, ['Saw II', 'Saw X'], ['Saw X']),
    'Rocky': (1976, ['Rocky Balboa', 'Rocky V'], ['Rocky Balboa', 'Rocky V']),
    'Spider-Man': (2002, ['Spider-Man 2'], ['Spider-Man : No Way Home']),
    'Matrix': (1999, ['Matrix Reloaded'], ['Matrix Reloaded']),
}


@pytest.mark.parametrize('title', sorted(SAGA))
def test_a_sequel_is_not_played_for_the_first_film(title):
    year, saga, labels = SAGA[title]
    for facts in (_facts(title, saga=saga), None):                 # avec, puis sans réponse de TMDB
        assert _kept(_work(MOVIE, title, year, facts), *labels) == []
        assert _kept(_work(MOVIE, title, year, facts), title, *labels) == [title]


@pytest.mark.parametrize('title, label', [
    ('NCIS', 'NCIS : Los Angeles - Saison 1'),
    ('9-1-1', '9-1-1 : Lone Star - Saison 1'),
    ('The Walking Dead', 'Fear the Walking Dead - Saison 1'),
    ('Dexter', 'Dexter : New Blood - Saison 1'),
])
def test_a_spin_off_is_not_played_for_the_series(title, label):
    assert _kept(_work(EPISODE, title, facts=_facts(title)), label) == []
    assert _kept(_work(EPISODE, title), label) == []


@pytest.mark.parametrize('wanted, year, label', [
    ('Blade Runner 2049', 2017, 'Blade Runner'), ('Wonder Woman 1984', 2020, 'Wonder Woman'),
])
def test_a_film_with_a_year_in_its_title_is_not_the_one_without(wanted, year, label):
    assert _kept(_work(MOVIE, wanted, year, _facts(wanted, saga=[label])), label) == []
    assert _kept(_work(MOVIE, wanted, year, _facts(wanted, saga=[label])), wanted) == [wanted]


WRITTEN = {        # ce que les sites ajoutent au titre
    MOVIE: ('%s FRENCH HDRip XviD-EQUIPE', '%s.FRENCH.1080p.WEB-DL.H264-FW', '%s MULTi 1080p WEB x264-VENUE', 'HD %s',
            '%s Full HD', '%s [HDLight 1080p] (VF)', '%s MULTi VFF 2160p 10bit 4KLight HDR10+ x265', '%s Bluray Rip'),
    EPISODE: ('%s.S01E01.FRENCH.720p.HDTV.x264-HYBRIS', '%s S01 MULTi 1080p WEB-DL x265-TEAM', '%s 1x01', 'S01E01 %s',
              '%s - Saison 1 - 8 \xe9pisodes', '%s Saison 1 Termin\xe9e', '%s S01E01 - Le Pilote', '%s Season 1'),
}


@pytest.mark.parametrize('kind, title, other', [
    (MOVIE, 'Joker', 'Joker : Folie \xe0 deux'), (MOVIE, 'Saw', 'Saw X'), (MOVIE, '1917', '1917 : Le Retour'),
    (MOVIE, 'Spider-Man', 'Spider-Man : No Way Home'), (MOVIE, 'The French Dispatch', 'The French Connection'),
    (EPISODE, 'NCIS', 'NCIS : Los Angeles'), (EPISODE, 'The Walking Dead', 'Fear the Walking Dead'),
    (EPISODE, '9-1-1', '9-1-1 : Lone Star'),
])
def test_what_a_site_adds_after_a_title_changes_nothing(kind, title, other):
    for form in WRITTEN[kind]:
        work = _work(kind, title)
        assert _kept(work, form % title) == [form % title]
        assert _kept(work, form % other) == []


def test_the_year_or_the_tmdb_number_still_confirms_a_longer_title():
    work = _work(MOVIE, 'Joker', 2019)
    assert _kept(work, _item('Joker : le film', sTmdbId='999')) == ['Joker : le film']
    assert not work.asked                                          # déjà confirmé : TMDB n'est pas interrogé
    assert _kept(work, _item('Joker : le film', sYear='2019')) == ['Joker : le film']      # (TMDB muet : gardé)


@pytest.mark.parametrize('title, year, label', [
    ('Joker', 2019, 'Joker [HDLight 1080p] (TRUEFRENCH)'),
    ('Inception', 2010, 'Inception TRUEFRENCH HDLight 1080p H264'),
    ('Inception', 2010, 'Inception film complet en streaming VF'),
    ('Blade Runner', 1982, 'Blade Runner - The Final Cut'),
    ('Gladiator', 2000, 'Gladiator Extended Edition'),
    ('Le Grand Bleu', 1988, 'Le Grand Bleu (Version Longue)'),
    ('Le Hobbit : Un voyage inattendu', 2012, 'Le Hobbit : un voyage inattendu (Version longue)'),
    ("Avatar : La Voie de l'eau", 2022, "Avatar 2 : La Voie de l'eau"),
    ('Matrix', 1999, 'The Matrix'),
])
def test_the_same_film_with_more_words_is_kept_even_if_tmdb_is_silent(title, year, label):
    assert _kept(_work(MOVIE, title, year), label) == [label]


@pytest.mark.parametrize('title, year, label, facts', [
    ('Alien', 1979, 'Alien, le huitième passager', _facts('Alien', 'Alien, le huitième passager', saga=['Aliens'])),
    ('Rambo', 1982, 'Rambo : First Blood', _facts('First Blood', 'Rambo: First Blood',
                                                  saga=['Rambo II : La Mission', 'Rambo: First Blood Part II'])),
    ('Les Évadés', 1994, 'Les Évadés - The Shawshank Redemption', _facts('The Shawshank Redemption')),
])
def test_another_title_of_the_film_known_by_tmdb_is_kept(title, year, label, facts):
    work = _work(MOVIE, title, year, facts)
    assert _kept(work, label) == [label] and len(work.asked) == 1


def test_a_season_name_known_by_tmdb_is_kept():
    facts = _facts('American Horror Story', parts=['Murder House', 'Asylum'])
    label = 'American Horror Story : Murder House - Saison 1'
    assert _kept(_work(EPISODE, 'American Horror Story', facts=facts), label) == [label]
    label = 'Kaamelott : Livre 1 - Saison 1'
    work = _work(EPISODE, 'Kaamelott')
    assert _kept(work, label) == [label]                          # (TMDB muet : gardé quand même)


def test_anime_titles_stay_tolerant():
    label = "Frieren : Beyond Journey's End - Saison 1"
    work = _work(EPISODE, 'Frieren', anime=True)
    assert _kept(work, label) == [label]


def test_tmdb_is_asked_once_and_never_waited_for_long(monkeypatch):
    work = _work(MOVIE, 'Joker', 2019, _facts('Joker'))
    _kept(work, 'Joker : Folie à deux')
    _kept(work, 'Joker : Folie à deux', 'Joker : autre chose')
    assert len(work.asked) == 1
    monkeypatch.setattr(crawler, 'FACTS_WAIT', 0.05)
    gate = threading.Event()
    work = _work(MOVIE, 'Joker', 2019)
    work.about = lambda: gate.wait(5) and _facts('Joker', 'Joker : Folie à deux')
    began = time.time()
    assert _kept(work, 'Joker : Folie à deux') == [] and time.time() - began < 2
    gate.set()


# --- Ce que dit TMDB ---------------------------------------------------------------------------------

def _conf(answers, asked, cache=None):
    def get(url, headers=None):
        asked.append(url)
        for part, data in answers.items():
            if part in url:
                return data, {}
        return None
    return direct.Config(api_key='cle', get=get, cache=cache)


def test_tmdb_gives_the_other_titles_and_the_saga(tmp_path):
    answers = {
        '/movie/999?': {'title': 'Vaiana : La Légende du bout du monde', 'original_title': 'Moana',
                        'alternative_titles': {'titles': [{'title': 'Oceania'}]},
                        'belongs_to_collection': {'id': 7}},
        '/collection/7?': {'parts': [{'id': 999, 'title': 'Vaiana : La Légende du bout du monde'},
                                     {'id': 5, 'title': 'Vaiana 2', 'original_title': 'Moana 2'}]},
        '/search/movie?': {'results': [
            {'id': 999, 'title': 'Vaiana', 'release_date': '2016-10-13', 'vote_count': 900},
            {'id': 11, 'title': 'Vaiana', 'release_date': '1950-01-01', 'vote_count': 0},
            {'id': 12, 'title': 'Vaiana', 'release_date': '2026-07-01', 'vote_count': 900}]},
    }
    asked, cache = [], store.Cache(str(tmp_path))
    work = _work(MOVIE, 'Vaiana : La Légende du bout du monde', 2016)
    facts = crawler.tmdb_facts(work, _conf(answers, asked, cache))
    assert facts['titles'] == ['Vaiana : La Légende du bout du monde', 'Moana', 'Oceania']
    assert facts['saga'] == ['Vaiana 2', 'Moana 2'] and facts['older'] == []
    assert crawler.tmdb_facts(work, _conf({}, asked, cache)) == facts and len(asked) == 3     # gardé un mois
    # Une réponse manque (saga pas arrivée) : rien n'est affirmé, ni gardé.
    del answers['/collection/7?']
    other = store.Cache(str(tmp_path / 'autre'))
    assert crawler.tmdb_facts(work, _conf(answers, asked, other)) is None
    assert crawler.tmdb_facts(work, _conf({}, asked, other)) is None
    assert crawler.tmdb_facts(work, None) is None                 # vStream sans clé TMDB


# --- Titre court en dernier recours : « Vaiana » ------------------------------------------------------

VAIANA = 'Vaiana : La Légende du bout du monde'
KNOWN = _facts(VAIANA, 'Moana', saga=['Vaiana 2', 'Moana 2'])


def _search(work, *items, **more):
    """Vraie recherche : chaque page de film donne un lien. Rend (sources, adresses ouvertes)."""
    opened = []

    def lister(path):
        params = vstream.params_of(path)
        if params.get('site') == 'globalSearch':
            return [dict(item) for item in items] if params['sCat'] == more.get('cat', vstream.CAT_MOVIES) else []
        opened.append(path)
        link = dict(site='cHosterGui', function='play', realHoster='uqload', sLang='VF', sMediaUrl=path)
        return [{'label': 'Lien 1080p', 'path': vstream.url(**link), 'folder': False, 'params': link}]
    ranked, _, _ = crawler.find_sources(work, lister, sources.Prefs(), parallel=1, sleep=lambda s: None)
    return ranked, [path.split('|')[2] for path in opened]


def _vaiana(facts=KNOWN, title=VAIANA, year=2016, kind=MOVIE, last=True):
    work = _work(kind, title, year, facts)
    work.last_resort = last
    return work


def test_a_short_title_is_tried_when_no_site_has_anything_sure():
    ranked, opened = _search(_vaiana(), _item('Vaiana'), _item('Vaiana 2'))
    assert opened == ['Vaiana'] and [c['unsure'] for c in ranked] == ['Vaiana']


def test_a_confirmed_result_is_always_preferred():
    ranked, opened = _search(_vaiana(), _item('Vaiana'), _item(VAIANA, site='autre'))
    assert opened == [VAIANA] and not any(c.get('unsure') for c in ranked)
    ranked, opened = _search(_vaiana(), _item('Vaiana', sYear='2016'))
    assert opened == ['Vaiana'] and not any(c.get('unsure') for c in ranked)


@pytest.mark.parametrize('items', [
    [_item('Vaiana', sYear='2026')],                                              # une autre année
    [_item('Vaiana (2026)')],
    [_item('Vaiana', sTmdbId='1234')],                                            # une autre œuvre
    [_item('Vaiana [1080p] (VF)'), _item('Vaiana [720p] (VOSTFR)')],              # lequel des deux ?
    [_item('Vaiana 2')],
    [_item('Vaiana : autre histoire')],
])
def test_a_short_title_contradicted_by_the_site_stays_refused(items):
    assert _search(_vaiana(), *items) == ([], [])


def test_several_entries_with_the_same_poster_are_the_same_film():
    items = [_item('Vaiana [1080p] (VF)', sThumb='a.jpg'), _item('Vaiana [720p] (VOSTFR)', sThumb='a.jpg')]
    ranked, opened = _search(_vaiana(), *items)
    assert len(opened) == 2 and all(c['unsure'] for c in ranked)


@pytest.mark.parametrize('title, year, facts, label', [
    ('Avatar : De feu et de cendres', 2025, _facts('Avatar: Fire and Ash', saga=['Avatar']), 'Avatar'),
    ('Joker : Folie à deux', 2024, _facts('Joker: Folie à Deux', saga=['Joker']), 'Joker'),
    ('Le Hobbit : Un voyage inattendu', 2012, _facts('The Hobbit: An Unexpected Journey', saga=[
        'Le Hobbit : La Désolation de Smaug']), 'Le Hobbit'),
    ('Batman : The Killing Joke', 2016, _facts('Batman: The Killing Joke', older=['Batman']), 'Batman'),
    ('Mission : Impossible - Fallout', 2018, _facts(saga=['Mission : Impossible']), 'Mission : Impossible'),
])
def test_a_short_title_that_another_film_has_stays_refused(title, year, facts, label):
    assert _search(_vaiana(facts, title, year), _item(label)) == ([], [])
    assert _search(_vaiana(_facts(title), title, year), _item(label))[1] == [label]     # sans homonyme : essayé


def test_without_tmdb_or_for_a_series_or_ahead_of_time_the_short_title_stays_refused():
    assert _search(_vaiana(None), _item('Vaiana')) == ([], [])
    series = _vaiana(_facts('The Walking Dead: Daryl Dixon'), 'The Walking Dead : Daryl Dixon', 2023, EPISODE)
    assert _search(series, _item('The Walking Dead'), cat=vstream.CAT_SERIES) == ([], [])
    assert _search(_vaiana(last=False), _item('Vaiana')) == ([], [])     # préparation, téléchargement


# --- Lecture : un titre incertain n'est ni partagé, ni gardé comme sûr ---------------------------------

class _Dialog(object):
    dialog = left = None

    def __init__(self, *args, **kwargs):
        pass

    def create(self, *args):
        pass

    update = create

    def close(self):
        pass

    def iscanceled(self):
        return False


@pytest.fixture
def launch(monkeypatch, home, settings, tmp_path):
    """play_candidates, vrai, avec un compte premium et un Kodi qui ne lit que les liens directs."""
    seen = types.SimpleNamespace(played=[], shared=[], notes=[], logs=[], names={}, store=None,
                                 works=lambda path: True)
    seen.store = store.ResumeStore(str(tmp_path / 'resume.json'))
    seen.sources = store.Cache(str(tmp_path / 'sources'))

    class Watcher(object):
        def play(self, path, item):
            seen.played.append(path)

    class Probe(object):
        wanted = False

        def __init__(self, *args):
            pass

        def refused(self, *args):
            return False
    for name, value in (
            ('log', lambda message, *a: seen.logs.append(message)),
            ('notify', lambda text, **k: seen.notes.append(text)),
            ('wait_free', lambda *a, **k: True), ('playing_video', lambda: False), ('has_addon', lambda name: True),
            ('stop_player', lambda *a: None)):
        monkeypatch.setattr(kodi, name, value)
    for name, value in (
            ('T', TEXTS.get),
            ('_Progress', _Dialog), ('_Watcher', Watcher), ('resume_store', lambda: seen.store),
            ('source_cache', lambda: seen.sources), ('set_loading', lambda *a, **k: None),
            ('set_progress', lambda *a, **k: 0), ('clear_loading', lambda *a: None),
            ('hold_remote', lambda *a, **k: None), ('_show_picture', lambda *a: None),
            ('_seek_to', lambda *a, **k: None), ('_listitem', lambda *a, **k: None),
            ('_wait_for_start', lambda *a, **k: seen.works(seen.played[-1])), ('_stop_current', lambda *a, **k: None),
            ('_offline', lambda: False), ('note_pref', lambda *a: None), ('_shared_link', lambda *a: None)):
        monkeypatch.setattr(player, name, value)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(
        isPlaying=lambda: False, isPlayingVideo=lambda: False, getTotalTime=lambda: 5400), raising=False)
    monkeypatch.setattr(downloads, 'needs_vstream', lambda cand: False)
    monkeypatch.setattr(downloads, 'local_file', lambda key: '')
    monkeypatch.setattr(player, 'bad_sources', lambda *a: [])
    monkeypatch.setattr(player, '_allowed_here', lambda info: True)
    monkeypatch.setattr(links, 'checked', lambda path, *a: (links.OK, path, 'video/mp4'))
    monkeypatch.setattr(links, 'dress', lambda *a: None)
    monkeypatch.setattr(relay, 'through', lambda *a, **k: None)
    monkeypatch.setattr(relay, 'Probe', Probe)
    monkeypatch.setattr(hoststats, 'load', lambda: {})
    monkeypatch.setattr(hoststats, 'record', lambda *a: None)
    monkeypatch.setattr(sync, 'note_link', lambda key, path, info=None: seen.shared.append(path))
    monkeypatch.setattr(debrid, 'supported_names', lambda *a, **k: seen.names)
    monkeypatch.setattr(debrid, 'unrestrict', lambda cand, names=None: 'https://direct.example/film.mkv')
    return seen


FILM = {'title': 'Film', 'key': 'movie:tmdb1:2020', 'kind': 'movie', 'tmdb': '1', 'year': 2020}
LINK = vstream.url(site='cHosterGui', function='play', realHoster='1fichier', sHosterIdentifier='1fichier',
                   sMediaUrl='https://1fichier.com/?abcd', sourceName='site')


def _ranked(names, **more):
    cand = sources.analyse('Film VF 1080p', vstream.params_of(LINK))
    cand.update(path=LINK, order=0, site='site', media_url='https://1fichier.com/?abcd', **more)
    return sources.rank([cand], sources.Prefs(debrid_names=names))[0]


def test_an_unsure_link_is_not_sent_to_the_other_boxes(launch):
    assert player.play_candidates(None, _ranked({}), FILM) and launch.shared == [LINK]
    del launch.shared[:]
    assert player.play_candidates(None, _ranked({}, unsure=True), FILM) and launch.shared == []
    saved = launch.store.get(FILM['key'])
    assert saved['last_source'] == LINK and saved['last_source_info']['unsure'] == 1


def test_an_unsure_link_starts_alone_next_time_only_if_the_film_was_watched(launch):
    def ready(**more):
        launch.store.update(FILM['key'], last_source=LINK, last_source_info={'unsure': 1}, **more)
        return bool(player._instant_source(FILM['key']))
    assert not ready()
    assert not ready(position=40)                         # quitté tout de suite : sans doute le mauvais
    assert ready(position=1200)
    launch.store.update(FILM['key'], last_source_info={'lang': 'vf'}, position=0)
    assert player._instant_source(FILM['key'])            # lien sûr : comme avant


def test_an_unsure_search_is_not_kept(launch, monkeypatch):
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: sources.Prefs())
    work = _vaiana()
    for unsure in (True, False):
        found = _ranked({}, **({'unsure': True} if unsure else {}))
        monkeypatch.setattr(crawler, 'find_sources', lambda *a, **k: (found, [], 0))
        assert player.find_ranked(work, 'movie:x', check=False)[0]
        assert bool(launch.sources.get('movie:x', 3600)) is not unsure


@pytest.fixture
def click(launch, monkeypatch):
    """Un clic sur un film : _play_work, vrai, autour d'une recherche, de torrents et d'une lecture factices."""
    seen = launch
    seen.steps, seen.found, seen.torrent = [], [], lambda state: False
    seen.plays = False

    def torrent(handle, info, resume_at=0, state=None, **more):
        seen.steps.append('torrents')
        return seen.torrent(state)

    def play(handle, candidates, info, resume_at=0, stop_first=False, report=None):
        seen.steps.append('liens')
        seen.handle = handle
        return seen.plays
    for name in ('_gather_details', '_complete_details', '_find_imdb', '_settle_kodi_failure', '_hide_kodi_failure'):
        monkeypatch.setattr(player, name, lambda *a, **k: None)
    for name, value in (
            ('start_position', lambda *a: 0), ('_known_torrent', lambda *a, **k: None),
            ('_shared_torrent_first', lambda *a: None), ('find_ranked', lambda *a, **k: (seen.found, [], 0, False)),
            ('try_elementum', torrent), ('play_candidates', play), ('elementum_url', lambda info: None),
            ('offer_manual', lambda *a: seen.steps.append('choix')),
            ('_fail', lambda handle, text: seen.steps.append('refus %s' % handle))):
        monkeypatch.setattr(player, name, value)
    monkeypatch.setattr(player, '_PREVIEWS', [])            # (rien ne reste pour les tests suivants)
    monkeypatch.setattr(player.trailer, 'Trailer', lambda *a, **k: types.SimpleNamespace(
        start=lambda: None, stop=lambda wait=True: None))
    monkeypatch.setattr(player.TorrentPrefetch, 'start_for', lambda *a: None)
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(select=lambda *a: -1), raising=False)
    seen.go = lambda **more: player._play_work(4, dict({'k': 'movie', 'id': '999', 't': VAIANA, 'y': '2016'}, **more))
    return seen


def test_torrents_come_before_an_unsure_link_and_are_searched_once(click):
    click.found = _ranked({}, unsure='Vaiana')
    click.go()                                            # rien ne marche : une seule recherche de torrents
    assert click.steps == ['torrents', 'liens'] and click.notes == [TEXTS[33515].replace('%s', 'Vaiana')]
    del click.steps[:], click.notes[:]
    click.torrent = lambda state: True
    click.go()
    assert click.steps == ['torrents'] and not click.notes
    del click.steps[:]
    click.torrent = lambda state: state.update(told=True) or False             # Retour
    click.go()
    assert click.steps == ['torrents', 'refus 4']
    del click.steps[:]
    click.torrent = lambda state: state.update(told=True, fakes=True) or False      # que de faux torrents
    click.go()
    assert click.steps == ['torrents', 'liens']
    del click.steps[:]
    click.torrent = lambda state: state.update(resolved=True) or False         # Kodi a déjà eu sa réponse
    click.go()
    assert click.steps == ['torrents', 'liens'] and click.handle == -1


def test_a_sure_link_is_played_before_any_torrent_as_before(click):
    click.found, click.plays = _ranked({}), True
    click.go()
    assert click.steps == ['liens'] and not click.notes
    del click.steps[:]
    click.plays = False
    click.go()
    assert click.steps == ['liens', 'torrents']


def test_back_gives_the_remote_back_before_the_trailer_fades_out(click, monkeypatch):
    # « Retour : Annuler la recherche » : la fenêtre cachée de Kodi gardait la télécommande 1 à 3 s de plus.
    order = []

    class Dialog(object):
        def __init__(self, opening=False):
            self.back, self.left = False, None

        def create(self, *a):
            click.dialog = self

        def update(self, *a):
            pass

        def iscanceled(self):
            return self.back

        def close(self):
            order.append('télécommande')
    monkeypatch.setattr(player, '_Progress', Dialog)
    monkeypatch.setattr(player.kodi, 'setting_int', lambda name, default=0: 1 if name == 'back_search' else default)
    monkeypatch.setattr(player.trailer, 'Trailer', lambda *a, **k: types.SimpleNamespace(
        start=lambda: None, stop=lambda wait=True, left=False: order.append('fondu') if wait else None))

    def search(work, key, progress, stopped, **more):
        click.dialog.back = True                  # la recherche voit Retour avant le fil qui le guette
        assert stopped()
        return [], [], 0, False
    monkeypatch.setattr(player, 'find_ranked', search)
    click.go()
    assert order[:2] == ['télécommande', 'fondu'] and 'liens' not in click.steps


def test_only_fake_torrents_is_told_apart_from_back(launch, monkeypatch):
    from raketa import perf, setup
    monkeypatch.setattr(perf, 'elementum_wake', lambda **k: True)
    monkeypatch.setattr(perf, 'elementum_settle', lambda **k: None)
    monkeypatch.setattr(setup, 'apply_elementum_rules', lambda: False)
    fake = [{'name': 'Film.2020.1080p.exe', 'seeds': 90, 'size': 9e8}]
    for name, value in (
            ('elementum_url', lambda info: 'plugin://torrent/'), ('_known_torrent', lambda *a, **k: None),
            ('_prepared_torrents', lambda info: None), ('_torrent_search', lambda *a: fake),
            ('prefs_from_settings', lambda *a: sources.Prefs())):
        monkeypatch.setattr(player, name, value)
    state = {}
    assert not player.try_elementum(-1, FILM, state=state) and state == {'told': True, 'nothing': True, 'fakes': True}
    monkeypatch.setattr(player, '_torrent_search', lambda *a: 'stop')          # Retour
    state = {}
    assert not player.try_elementum(-1, FILM, state=state) and state == {'told': True}


# --- Compte premium : le lien retenu repart avec le compte --------------------------------------------

def test_a_kept_link_is_unlocked_again_by_the_premium_account(launch):
    launch.names = {'1fichier': ['pm']}
    launch.works = lambda path: path.startswith('https://direct')       # vStream sans compte : refusé
    assert player.play_candidates(None, _ranked(launch.names), FILM)
    again = player._instant_source(FILM['key'])
    assert again['debrid'] and player.play_candidates(None, [again], FILM)
    assert player.reconnect(dict(FILM, source=LINK), 600)               # lien coupé en pleine lecture
    assert launch.played == ['https://direct.example/film.mkv'] * 3


def test_a_link_shared_by_a_box_uses_the_account_of_this_one(launch, monkeypatch):
    monkeypatch.setattr(player, '_shared_link', lambda *a: {'path': LINK, 'info': {'lang': 'vf', 'debrid': True}})
    assert not player._instant_source(FILM['key'])['debrid']            # l'autre box a un compte, pas celle-ci
    launch.names = {'1fichier': ['pm']}
    cand = player._instant_source(FILM['key'])
    assert cand['debrid'] and cand['shared'] and cand['media_url'] == 'https://1fichier.com/?abcd'


def test_a_click_on_a_film_already_seen_uses_the_account(click, monkeypatch):
    click.names = {'1fichier': ['pm']}
    given = []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, *a, **k: given.extend(cands) or True)
    key = player.work_from_params({'k': 'movie', 'id': '999', 't': VAIANA, 'y': '2016'})[1]['key']
    click.store.update(key, last_source=LINK, last_source_info={'host': '1fichier', 'lang': 'vf'})
    click.go()
    assert [(c['path'], c['debrid'], c['lang']) for c in given] == [(LINK, True, 'vf')]


def test_a_downloaded_video_stays_a_plain_file(launch):
    launch.names = {'1fichier': ['pm']}
    assert player._kept_candidate(None, '/films/film.mkv') == {'path': '/films/film.mkv'}


# --- Titre recliqué pendant sa propre recherche ------------------------------------------------------

def test_a_second_click_on_the_title_being_searched_asks_nothing(click, home, monkeypatch):
    asked = []
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(
        select=lambda *a: asked.append(a) or 1), raising=False)
    _, info = player.work_from_params({'k': 'movie', 'id': '1', 't': 'Dune', 'y': '2021'})
    home.update({player.BG_TITLE: 'Dune', player.BG_BEAT: str(time.time()), player.BG_TOKEN: info['key'] + '@12.5'})
    assert player._while_searching(4, info) is False
    assert not asked and click.steps == ['refus 4'] and click.notes == [TEXTS[32444] % 'Dune']
    assert home[player.BG_TOKEN] == info['key'] + '@12.5'               # la recherche continue
    _, other = player.work_from_params({'k': 'movie', 'id': '2', 't': 'Alien', 'y': '1979'})
    assert player._while_searching(4, other) is True and len(asked) == 1      # un autre titre : la question


# --- Épisodes spéciaux (saison 0) ----------------------------------------------------------------------

@pytest.mark.parametrize('season, place', [
    ('0', 'Épisodes spéciaux · Épisode 5'), ('1', 'Saison 1 · Épisode 5'), (None, '')])
def test_the_resume_window_names_a_special_episode(launch, monkeypatch, season, place):
    shown = []

    class Window(object):
        result = 'resume'

        @classmethod
        def create(cls, **kwargs):
            shown.append(kwargs)
            return cls()

        def doModal(self):
            pass
    monkeypatch.setitem(sys.modules, 'raketa.windows', types.SimpleNamespace(ResumeDialog=Window))
    monkeypatch.setattr(player, 'release_click', lambda *a: None)
    params = {'k': 'episode', 'id': '7', 't': 'Sherlock', 's': season, 'e': '5'} if season else \
        {'k': 'movie', 'id': '7', 't': 'Sherlock', 'y': '2010'}
    _, info = player.work_from_params(params)
    player._ask_resume(600, 5000, dict(info))
    assert shown[0]['title'] == 'Sherlock' and shown[0]['sub'] == (place or '2010')
    if season:
        assert player._prep_label(dict(info, name='Le pilote')) == place + '  ·  Le pilote'


def test_the_new_texts_are_in_both_languages():
    folder = os.path.join(os.path.dirname(kodi.__file__), '..', '..', 'language')
    for language in ('en_gb', 'fr_fr'):
        with open(os.path.join(folder, 'resource.language.' + language, 'strings.po'), encoding='utf-8') as handle:
            text = handle.read()
        assert '"#33514"' in text and '"#33515"' in text


@pytest.mark.parametrize('title, label', [
    ('9-1-1', '911 - Saison 1'), ('9-1-1', '9-1-1 - Saison 1'), ('9-1-1 : Lone Star', '911 Lone Star - Saison 1'),
    ('S.W.A.T.', 'SWAT - Saison 1'), ('SWAT', 'S.W.A.T. - Saison 1'),
    ("Marvel's Agents of S.H.I.E.L.D.", 'Marvel Agents of SHIELD - Saison 1')])
def test_initials_written_in_one_word(title, label):
    assert textmatch.title_similarity(title, label, numbers=True) >= crawler.MIN_SIMILARITY


@pytest.mark.parametrize('name, flat', [
    ('S.W.A.T.S01E02.FRENCH.720p', 'swat s01e02 french 720p'), ('Il.Y.A.Longtemps.2008', 'il y a longtemps 2008'),
    ('Dark.S01E01.AAC.2.0.H.264', 'dark s01e01 aac 2 0 h 264'), ('Saison 1-2-3', 'saison 1 2 3'),
    ("E.T., l'extra-terrestre", 'et l extra terrestre'), ('1-2-3-4', '1 2 3 4')])
def test_only_initials_are_joined(name, flat):
    assert textmatch.fold(name) == flat


@pytest.mark.parametrize('title, asked', [
    ("Marvel's Daredevil", ["Marvel's Daredevil", 'Daredevil']), ('Star Wars : Andor', ['Star Wars : Andor', 'Andor', 'Star Wars']),
    ('Star Wars, épisode VI - Le Retour du Jedi', ['Star Wars, épisode VI - Le Retour du Jedi', 'Le Retour du Jedi',
                                                   'Star Wars, épisode 6']),
    ('Star Wars : Visions', ['Star Wars : Visions', 'Star Wars']), ('S.W.A.T.', ['SWAT', 'S.W.A.T.']),
    ('9-1-1', ['911', '9-1-1']), ('9-1-1 : Lone Star', ['9-1-1 : Lone Star']), ('Star Wars', ['Star Wars']),
    ('Joker', ['Joker']), ('X', ['X']), ('Les 100', ['Les 100'])])
def test_other_writings_are_asked_when_the_title_finds_nothing(title, asked):
    work = crawler.Work('episode', title, season=1, episode=1)
    assert [text for text, cat in work.searches() if cat == vstream.CAT_SERIES] == asked


@pytest.mark.parametrize('title, label, kept', [
    ("Marvel's The Punisher", 'The Punisher - Saison 1', True), ('Star Wars : Andor', 'Andor - Saison 1', True),
    ('S.W.A.T.', 'SWAT - Saison 1', True), ('9-1-1', '911 Lone Star - Saison 1', False),
    ('Star Wars : Andor', 'Star Wars : The Clone Wars - Saison 1', False)])
def test_what_they_find_is_judged_as_usual(title, label, kept):
    work = crawler.Work('episode', title, season=1, episode=1)
    work.about = lambda: {'titles': [title], 'parts': ['Saison 1'], 'saga': [], 'older': []}
    item = {'label': label, 'folder': True, 'path': 'p', 'params': {'sourceName': 'x'}}
    assert bool(crawler.pick_results(work, [item])) is kept
