# -*- coding: utf-8 -*-
"""Défauts trouvés par la relecture de la 2.25.0."""
import datetime
import errno
import os
import sys
import threading
import time
import types

import pytest

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'plugin.video.raketaflow', 'resources', 'lib')
sys.path.insert(0, LIB)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_french_and_rows_222 as shared  # noqa: E402
import test_playback_225 as play  # noqa: E402
import test_search_225 as search  # noqa: E402

from raketa import cardmenu, crawler, direct, iptv, kodi, letgo, listing, lists, newepisodes  # noqa: E402
from raketa import player, profiles, relay, service, sources, textmatch, torrents, vstream  # noqa: E402


home, settings = shared.home, shared.settings              # (fixtures)


def _full(*args, **kwargs):
    raise OSError(errno.ENOSPC, 'No space left on device')


@pytest.fixture
def told(monkeypatch):
    said = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(kodi, 'T', lambda number: 'T%s' % number)
    monkeypatch.setattr(listing, 'box_full', lambda error, always=False: said.append('pleine'))
    return said


def test_play_all_starts_on_a_full_box(home, told, monkeypatch):
    class Lists(object):
        replace = staticmethod(_full)

        def items(self, name):
            return [{'title': 'A'}, {'title': 'B'}]

    played = []
    monkeypatch.setattr(lists, 'lists', Lists)
    monkeypatch.setattr(lists, 'next_url', lambda entry: 'plugin://plugin.video.raketaflow/?a=play&t=' + entry['title'])
    monkeypatch.setattr(lists, 'play_key', lambda url: url)
    monkeypatch.setattr(player, 'play_url', played.append)
    lists.play_all('Ma liste')
    assert played == ['plugin://plugin.video.raketaflow/?a=play&t=A'] and told == ['pleine']


@pytest.mark.parametrize('undo', ['1', '0'])
def test_seen_is_only_said_when_it_is_noted(home, told, monkeypatch, undo):
    class Store(object):
        mark_seen = forget_watching = staticmethod(_full)

    monkeypatch.setattr(player, 'resume_store', Store)
    monkeypatch.setattr(player, 'bump_continue_row', lambda: told.append('rangées'))
    cardmenu.mark_seen({'a': 'seen', 'k': 'movie', 'id': '7', 't': 'Film', 'y': '2020', 'v': undo})
    assert told == ['pleine']




@pytest.mark.parametrize('site_url, cat, asked', [
    ('users/x/lists/y/items', '1', 'users/x/lists/y/items/movie'), ('users/x/lists/y/items', '2', 'users/x/lists/y/items/show'),
    ('users/x/lists/y/items/movie', '1', 'users/x/lists/y/items/movie'), ('movies/trending', '1', 'movies/trending'),
    ('users/x/lists/y/items', '', 'users/x/lists/y/items')])
def test_a_mixed_trakt_list_is_split_as_vstream_does(monkeypatch, site_url, cat, asked):
    seen = []

    def answer(conf, address, page):
        seen.append(address)
        return [], {}

    class Conf(object):
        trakt_key = api_key = 'x'

    monkeypatch.setattr(direct, '_trakt_get', answer)
    direct._read_trakt(dict(site='cTrakt', function='getTrakt', siteUrl=site_url, sCat=cat), Conf())
    assert seen == [asked] and vstream.url(site='cTrakt')
def test_new_episodes_row_shown_on_a_full_box(home, monkeypatch, tmp_path):
    """Seule l'écriture peut manquer de place : un autre défaut doit rester visible dans le journal."""
    state = types.SimpleNamespace(all=lambda: {'cards': [{'air': 'x'}]}, merge=_full)
    monkeypatch.setattr(newepisodes, '_state', lambda: state)
    monkeypatch.setattr(kodi, 'user_path', lambda name: str(tmp_path / name))
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(newepisodes, 'today', lambda: datetime.date(2026, 12, 26))
    monkeypatch.setattr(newepisodes, 'show', lambda force=False: 'montrée')
    monkeypatch.setattr(newepisodes, '_facts_cache', lambda: None)
    monkeypatch.setattr(newepisodes, '_lang', lambda: 'fr')
    monkeypatch.setattr(profiles, 'active_id', lambda: 'main')
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    assert newepisodes.publish() == 'montrée'


def test_a_full_box_is_said_once_or_each_time_an_action_fails(home, monkeypatch):
    said = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(kodi, 'T', lambda number: number)
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    full = OSError(errno.ENOSPC, 'plein')
    listing.box_full(full)
    listing.box_full(full)
    assert len(said) == 1
    listing.box_full(full, always=True)
    listing.box_full(OSError(errno.EACCES, 'refusé'), always=True)
    assert len(said) == 2


# --- Lien : une box pleine n'arrête ni la lecture ni la recherche ------------------------------------------

def test_nothing_written_on_a_full_box_stops_a_launch(home, monkeypatch):
    told = []
    monkeypatch.setattr(player, 'resume_store', lambda: types.SimpleNamespace(update=_full))
    monkeypatch.setattr(listing, 'box_full', told.append)
    player._note('film', last_source='', last_source_info={})
    assert len(told) == 1
    code = open(os.path.join(LIB, 'raketa', 'player.py'), encoding='utf-8').read()
    assert code.count('resume_store().update(') == 1              # (celui de _note)


# --- Touche Stop : Kodi oublie la vidéo aussitôt, l'écran attend le serveur ---------------------------------

def _watched(monkeypatch, looks, order=''):
    """Fait tourner la surveillance : looks dit à chaque regard si Kodi a encore une vidéo."""
    freed, alive = [], iter(looks)
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, *a, **k: freed.append(target) or 1)
    world = {letgo.ORDER: order} if order else {}
    monkeypatch.setattr(kodi, 'HOME', types.SimpleNamespace(
        getProperty=lambda name: world.get(name, ''), setProperty=world.__setitem__,
        clearProperty=lambda name: world.pop(name, None)))
    guard = letgo.Guard(lambda ident: freed.append('relais'), alive=lambda: next(alive), relayed=lambda: False)
    guard.host, guard.playing = '443 cdn', True
    guard.obey = lambda order: freed.append(order)
    turns = iter([False] * len(looks) + [True])
    monkeypatch.setattr(guard.closed, 'wait', lambda seconds: next(turns))
    guard.run()
    return guard, freed


def test_a_video_kodi_forgot_is_cut_once(monkeypatch):
    guard, freed = _watched(monkeypatch, [True] + [False] * (letgo.DEAF + 6))
    assert freed == ['443 cdn'] and not guard.playing


def test_a_short_gap_between_two_videos_cuts_nothing(monkeypatch):
    looks = [False] * (letgo.DEAF - 1) + [True] + [False] * (letgo.DEAF - 1) + [True]
    assert _watched(monkeypatch, looks)[1] == []


def test_the_relay_is_released_too(monkeypatch):
    freed = []
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, *a, **k: freed.append(target) or 0)
    guard = letgo.Guard(lambda ident: freed.append(ident), relayed=lambda: True)
    guard.host = '443 cdn'
    guard._free()
    assert freed == ['*', '443 cdn']


# --- Clip ou moitié de film à la place du titre --------------------------------------------------------------

@pytest.mark.parametrize('total, position, job', [
    (40, 1500, ('reject', 0)),                    # clip « fichier supprimé »
    (1200, 1500, ('reconnect', 0))])              # vraie vidéo plus courte que la reprise : depuis le début
def test_a_video_shorter_than_the_resume_is_replaced_once(monkeypatch, total, position, job):
    session = play._playing(total, total, resume_at=position)
    svc = play._tracker(monkeypatch, session)
    jobs = []
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    svc._run_job = lambda do, info, position=0, launch=None: jobs.append((do, position))
    svc._reject(session)
    svc._reject(session)                          # la question et la fin du clip : une seule relance
    assert jobs == [job]


def test_a_video_shorter_than_the_resume_is_never_seen(monkeypatch, tmp_path):
    session = play._playing(1200, 1200, resume_at=1500)
    monkeypatch.setattr(service.Service, '_reject', lambda self, session, launch=None: None)
    svc, entry, _ = play._finish(monkeypatch, tmp_path, session)
    assert not entry.get('watched') and entry['position'] == 1500 and not svc.next_played


@pytest.mark.parametrize('total, short', [(1499, True), (1500, False), (0, False)])
def test_short_for_resume(total, short):
    session = types.SimpleNamespace(total=total, info={'resume_at': 1500})
    assert service._short_for_resume(session) is short


# --- TV : ce qu'on dit à Kodi du type de chaîne ----------------------------------------------------------------

def _options(url, **more):
    return iptv.stream_options(dict({'url': url, 'attrs': {}}, **more), more.get('options', []))


def test_raw_ts_is_only_declared_when_the_box_saw_it():
    assert _options('http://tv.test/live/1', probe={'container': 'ts'}) == ['#KODIPROP:' + o for o in iptv.TS_STREAM]
    assert _options('http://tv.test/live/1.ts') == ['#KODIPROP:' + o for o in iptv.PLAIN_STREAM]
    assert _options('http://tv.test/live/1.m3u8') == []


def test_harmless_kodi_options_keep_the_quick_opening():
    plain = ['#KODIPROP:' + option for option in iptv.PLAIN_STREAM]
    assert _options('http://tv.test/live/1|User-Agent=x&verifypeer=false') == plain
    assert _options('http://tv.test/live/1|!Cookie=x') == plain
    assert _options('http://tv.test/live/1|X-Rare=1') == []          # Kodi ne le transmettrait pas


# --- Pause pendant la vérification d'un hébergeur ---------------------------------------------------------------

def test_the_video_restarts_even_when_the_pause_comes_late(monkeypatch):
    world = types.SimpleNamespace(looks=0, toggles=0)

    def cond(name):
        if name == 'Player.Paused':
            world.looks += 1
            return world.looks > 3                 # la pause demandée n'arrive qu'après trois regards
        return name in ('Player.Playing', 'Player.HasMedia')
    monkeypatch.setitem(sys.modules, 'xbmc', types.SimpleNamespace(getCondVisibility=cond))
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s: False))
    monkeypatch.setattr(kodi, 'toggle_pause', lambda: setattr(world, 'toggles', world.toggles + 1))
    monkeypatch.setattr(relay, 'only_one', lambda url: time.sleep(1.3))
    from raketa import hoststats
    monkeypatch.setattr(hoststats, 'note_links', lambda *a: None)
    probe = relay.Probe.__new__(relay.Probe)
    probe.wanted, probe.noted, probe.answer, probe.cand = False, False, None, {}
    probe.thread, probe.began = threading.Thread(target=relay.only_one, args=('',)), time.time()
    probe.thread.start()
    assert not probe.refused(lambda: False) and world.toggles == 2


# --- Recherche : ce que les sites écrivent, et ce qu'il ne faut jamais lancer --------------------------------------

def _known(*titles, **more):
    return dict({'titles': list(titles), 'parts': [], 'saga': [], 'older': [], 'twins': []}, **more)


def _title(kind, title, year=None, facts=None, **more):
    return search._work(kind, title, year, facts, **more)


def test_the_exact_title_is_kept_even_with_the_saga_name_in_it():
    work = _title(search.MOVIE, 'Furiosa : une saga Mad Max', 2024, _known('Furiosa', saga=['Mad Max', 'Mad Max 2']))
    assert search._kept(work, 'Furiosa: une saga Mad Max') and not search._kept(work, 'Mad Max')


@pytest.mark.parametrize('label', ["Marvel's Agents of S.H.I.E.L.D.", "Marvel's Agents of SHIELD"])
def test_initials_are_read_both_ways(label):
    assert textmatch.title_similarity("Marvel's Agents of S.H.I.E.L.D.", label) >= 0.9


def test_a_repeated_word_makes_another_film():
    twice, once = 'Beetlejuice Beetlejuice', 'Beetlejuice'
    for a, b in ((twice, once), (once, twice)):
        assert textmatch.title_similarity(a, b) < crawler.MIN_SIMILARITY
    assert textmatch.title_similarity('Joker', 'Joker (Joker)') >= 0.9


@pytest.mark.parametrize('wanted, other', [
    ('Fear the Walking Dead', 'The Walking Dead'), ('How I Met Your Father', 'How I Met Your Mother'),
    ('Star Wars : The Clone Wars', 'Star Wars : The Mandalorian')])
def test_another_series_is_never_taken_for_the_wanted_one(wanted, other):
    assert not search._kept(_title(search.EPISODE, wanted, facts=_known(wanted)), other + ' Saison 1')
    # TMDB muet : jamais comme un résultat sûr
    assert not search._kept(_title(search.EPISODE, wanted), other + ' Saison 1')


def test_series_written_short_or_long_are_kept():
    for wanted, label, facts in [
            ('Les Anneaux de pouvoir', 'Le Seigneur des anneaux : Les Anneaux de pouvoir', None),
            ('La Reine Charlotte : Un chapitre Bridgerton', 'La Reine Charlotte',
             _known('Queen Charlotte: A Bridgerton Story')),
            ('Star Wars : The Clone Wars', 'The Clone Wars', _known('Star Wars: The Clone Wars'))]:
        assert search._kept(_title(search.EPISODE, wanted, facts=facts), label + ' Saison 1'), label


def _lion(year=2019, **facts):
    return _title(search.MOVIE, 'Le Roi lion', year, _known('The Lion King', twins=['Le Roi lion'], **facts))


def test_a_film_with_a_twin_is_only_sure_with_its_year():
    work = _lion()
    found = {item['label']: item.get('unsure') for item in crawler.pick_results(
        work, [search._item('Le Roi lion', site='a'), search._item('Le Roi lion (2019)', site='b')])}
    assert found['Le Roi lion'] == 'Le Roi lion' and not found['Le Roi lion (2019)']


def test_nearly_the_same_title_is_the_other_film():
    batman = _title(search.MOVIE, 'Batman', 1989, _known('Batman', twins=['The Batman']))
    assert search._kept(batman, 'The Batman', 'Batman') == ['Batman']


def test_a_year_given_by_the_result_above_proves_nothing():
    """vStream garde l'année et le numéro TMDB de la fiche du dessus quand une fiche n'en donne pas."""
    above, below = search._item('Vaiana 2', sYear='2024'), search._item('Vaiana, la légende du bout du monde', sYear='2024')
    work = _title(search.MOVIE, search.VAIANA, 2016, search.KNOWN)
    assert search._kept(work, above, below) == ['Vaiana, la légende du bout du monde']


@pytest.mark.parametrize('wanted, year, label, theirs, kept', [
    ("Hunger Games : L'Embrasement", 2013, 'Hunger Games', 2012, False),
    ('Hunger Games', 2012, "Hunger Games - L'embrasement", 2013, False),
    ('Vaiana : La Légende du bout du monde', 2016, 'Vaiana', 2017, True)])   # sortie en France un an après
def test_one_year_apart_is_right_unless_it_is_the_neighbour(wanted, year, label, theirs, kept):
    saga = {"Hunger Games : L'Embrasement": ['Hunger Games'], 'Hunger Games': ["Hunger Games : L'Embrasement"]}
    work = _title(search.MOVIE, wanted, year, _known(wanted, saga=saga.get(wanted, ['Vaiana 2'])))
    assert bool(search._kept(work, search._item(label, sYear=str(theirs)))) is kept


def test_a_dead_page_does_not_hide_the_short_title():
    work = search._vaiana()
    empty = search._item(search.VAIANA, site='mort')

    def lister(path):
        params = vstream.params_of(path)
        if params.get('site') == 'globalSearch':
            return [dict(item) for item in (empty, search._item('Vaiana', site='b'))] \
                if params['sCat'] == vstream.CAT_MOVIES else []
        if '|mort|' in path:
            return []
        link = dict(site='cHosterGui', function='play', realHoster='uqload', sLang='VF', sMediaUrl=path)
        return [{'label': 'Lien 1080p', 'path': vstream.url(**link), 'folder': False, 'params': link}]
    ranked, _, _ = crawler.find_sources(work, lister, sources.Prefs(), parallel=1, sleep=lambda s: None)
    assert [c['unsure'] for c in ranked] == ['Vaiana']


@pytest.mark.parametrize('title, first', [('S.W.A.T.', 'SWAT'), ('9-1-1', '911')])
def test_letters_and_dots_are_first_asked_joined(title, first):
    """vStream ignore les mots d'une seule lettre : « S.W.A.T. » ne trouvait jamais rien."""
    asked = []

    def lister(path):
        params = vstream.params_of(path)
        if params.get('site') == 'globalSearch':
            asked.append(params['searchtext'])
        return []
    crawler.find_sources(_title(search.EPISODE, title), lister, sources.Prefs(), parallel=1, sleep=lambda s: None)
    assert asked and asked[0] == first


def test_tmdb_is_asked_as_soon_as_the_search_starts():
    """Demandé après la réponse des sites, il ajoutait jusqu'à 4 s, ou n'arrivait pas à temps."""
    work, order = _title(search.MOVIE, 'Rambo', 1982), []
    work.about = lambda: order.append('tmdb') or _known('First Blood')

    def lister(path):
        params = vstream.params_of(path)
        if params.get('site') == 'globalSearch':
            time.sleep(0.05)
            order.append('sites')
            return [search._item('Rambo : First Blood')] if params['sCat'] == vstream.CAT_MOVIES else []
        return []
    crawler.find_sources(work, lister, sources.Prefs(), parallel=1, sleep=lambda s: None)
    assert order[0] == 'tmdb' and order.count('tmdb') == 1


def test_an_unsure_source_never_goes_before_a_sure_one():
    best = {'path': 'a', 'label': 'VF 1080p', 'lang': 'VF', 'height': 1080, 'unsure': 'Le Roi lion'}
    poor = {'path': 'b', 'label': 'VOSTFR 480p', 'lang': 'VOSTFR', 'height': 480}
    ranked = sources.rank([dict(best), dict(poor)], sources.Prefs())[0]
    assert not ranked[0].get('unsure')


@pytest.mark.parametrize('name, right', [
    ('[Subs] Titre 2nd Season - 05 [1080p]', True), ('[Subs] Titre 2nd Season - 02 [1080p]', False),
    ('Titre 2nd Season - 01 ~ 12', True)])
def test_seasons_written_as_ordinals(name, right):
    flat = name.lower().replace('[', ' ').replace(']', ' ')
    assert bool(torrents._wrong_episode(flat, 2, 5, name=name)) is not right


def test_the_notice_says_what_the_site_wrote(home, monkeypatch):
    said = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(player, 'T', lambda number: 'Écrit « %s »')
    player._tell_unsure([{'unsure': 'Le Roi lion'}])
    player._tell_unsure([{}])
    player._tell_unsure([])
    assert said == ['Écrit « Le Roi lion »']
