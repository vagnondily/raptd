# -*- coding: utf-8 -*-
"""2.23 : « Nouveaux épisodes » (rangée de l'accueil et pastille) des séries que l'on suit."""
import datetime
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (modules de Kodi factices)
del test_sound_and_startup
from test_shows_and_badges_222 import _Home, _Item, _episode  # noqa: E402

from raketa import direct, kodi, listing, marks, newepisodes as ne, player, profiles, router, stall, store  # noqa: E402

TODAY = datetime.date(2026, 12, 25)
NOW = int(time.mktime(TODAY.timetuple()))


def ago(days):
    return (TODAY - datetime.timedelta(days)).isoformat()


def ep(season, episode, seen=True, at=NOW - 86400, position=0, **more):
    return dict(more, kind='episode', tmdb='1', show='X', season=season, episode=episode, watched=seen,
                updated=at, position=position)


def facts(episodes, first=1, **more):
    listed = [{'s': s, 'e': e, 'air': air} for s, e, air in episodes]
    past = [i for i in listed if i['air'] and i['air'] <= TODAY.isoformat()]
    out = {'episodes': listed, 'last': past[-1] if past else None, 'next': None, 'from': first,
           'seasons': sorted(set(i['s'] for i in listed))}
    out.update(more)
    return out


def go(found, entries, today=TODAY, continuing=(), dismissed=None):
    result = ne.decide(found, ne.progress(entries, 1), today, continuing, dismissed)
    card = result['card']
    return result['fresh'], card and (card['season'], card['episode'], card['count'])


# Saison 3, un épisode par semaine : le 5e est sorti hier, le 6e sort dans 6 jours.
WEEKLY = facts([(3, e, ago(1 + 7 * (5 - e))) for e in range(1, 6)] + [(3, 6, ago(-6))],
               next={'s': 3, 'e': 6, 'air': ago(-6)}, seasons=[1, 2, 3], upto=[3, 5])


def test_the_card_is_the_first_unseen_episode():
    assert go(WEEKLY, [ep(3, 4)]) == (True, (3, 5, 1))
    assert go(WEEKLY, [ep(3, 5)]) == (False, None)                       # à jour
    assert go(WEEKLY, [ep(3, 3)]) == (True, (3, 4, 2))                   # deux de retard : le premier des deux


def test_seeing_an_old_episode_again_does_not_bring_everything_back():
    assert go(WEEKLY, [ep(3, 5), ep(1, 1, at=NOW)]) == (False, None)
    assert go(WEEKLY, [ep(3, 4), ep(1, 1, at=NOW)]) == (True, (3, 5, 1))
    # relancé un moment : « vu » est retenu (seen), même si l'épisode est de nouveau « en cours »
    again = dict(ep(3, 5, seen=False, position=60), seen=True)
    assert go(WEEKLY, [again]) == (False, None)


def test_a_viewer_far_behind_only_gets_the_badge():
    whole = facts([(1, e, ago(400 - 7 * e)) for e in range(1, 11)] + [(2, e, ago(60 - 7 * e)) for e in range(1, 9)])
    assert go(whole, [ep(1, 2)]) == (True, None)
    assert go(dict(WEEKLY, **{'from': 3}), [ep(1, 1)]) == (True, None)   # sa saison n'est pas dans la liste
    assert go(dict(WEEKLY, **{'from': None}), [ep(3, 4)]) == (True, None)


def test_nothing_is_announced_on_the_day_itself_nor_without_a_date():
    out_today = facts([(3, 7, ago(7)), (3, 8, ago(0))])
    assert go(out_today, [ep(3, 7)]) == (False, None)
    assert go(out_today, [ep(3, 7)], TODAY + datetime.timedelta(1)) == (True, (3, 8, 1))
    assert go(facts([(1, 3, ago(5)), (1, 4, None)]), [ep(1, 3)]) == (False, None)
    # la fiche dit encore « prochain épisode », mais sa date est passée
    assert go(facts([(3, 7, ago(7))], next={'s': 3, 'e': 8, 'air': ago(1)}), [ep(3, 7)]) == (True, (3, 8, 1))


def test_a_whole_season_out_at_once():
    whole = facts([(1, 10, ago(300))] + [(2, e, ago(3)) for e in range(1, 11)])
    assert go(whole, [ep(1, 10)]) == (True, (2, 1, 10))
    assert go(whole, [ep(2, 3)]) == (True, (2, 4, 7))


def test_no_card_for_what_is_already_in_continue_watching():
    started = [ep(3, 4), ep(3, 5, seen=False, at=200, position=300)]
    assert go(WEEKLY, started, continuing={(3, 5)}) == (False, None)
    queued = [ep(3, 4), ep(3, 5, seen=False, at=200)]                    # proposé, jamais lancé
    assert go(WEEKLY, queued, continuing={(3, 5)}) == (True, None)


def test_removed_series_specials_old_episodes_and_dismissed_cards():
    assert go(WEEKLY, [ep(0, 1)]) == (False, None)                       # seul un spécial vu
    assert go(WEEKLY, [ep(3, 4, shelf_off=NOW)]) == (False, None)        # retirée de « Mes séries »
    assert go(facts([(1, 1, ago(90)), (1, 2, ago(40))]), [ep(1, 1)]) == (False, None)
    assert go(facts([(0, 3, ago(1))]), [ep(1, 3)]) == (False, None)
    assert go(WEEKLY, [ep(3, 4)], dismissed=[3, 5]) == (False, None)
    assert go(WEEKLY, [ep(3, 4)], TODAY + datetime.timedelta(7), dismissed=[3, 5]) == (True, (3, 6, 1))


def test_anime_numbered_on_and_seasons_merged_by_tmdb():
    anime = facts([(1, 25, ago(200)), (2, 26, ago(8)), (2, 27, ago(1))])
    assert go(anime, [ep(1, 25)]) == (True, (2, 26, 2))
    merged = facts([(1, 37, ago(2))])                                    # la saison 2 n'existe plus
    assert go(merged, [ep(2, 12, at=NOW - 5 * 86400)]) == (True, None)
    # La pastille part une fois l'épisode vu sous l'ancien numéro (relancé depuis sa sortie), et tout
    # reprend normalement dès qu'un épisode est vu sous les nouveaux numéros.
    assert go(merged, [ep(2, 12, at=NOW - 3600)]) == (False, None)
    assert go(merged, [ep(2, 11, at=NOW - 9 * 86400), ep(1, 36)]) == (True, (1, 37, 1))


def test_a_postponed_episode_is_not_announced():
    # La liste de la saison (lue la semaine d'avant) dit encore « sorti hier » ; la fiche du jour, non.
    late = facts([(3, 4, ago(8)), (3, 5, ago(1))], last={'s': 3, 'e': 4, 'air': ago(8)},
                 next={'s': 3, 'e': 5, 'air': ago(-20)})
    assert go(late, [ep(3, 4)]) == (False, None)
    assert go(dict(late, next=None), [ep(3, 4)]) == (False, None)
    # Deux épisodes le même soir : la fiche n'en nomme qu'un.
    both = facts([(3, 4, ago(8)), (3, 5, ago(1)), (3, 6, ago(1))], last={'s': 3, 'e': 4, 'air': ago(8)},
                 next={'s': 3, 'e': 5, 'air': ago(1)})
    assert go(both, [ep(3, 4)]) == (True, (3, 5, 2))


def test_a_new_season_after_a_long_break():
    back = facts([(1, 10, ago(400)), (2, 1, ago(3))])
    long_ago = NOW - 380 * 86400
    assert go(back, [ep(1, 10, at=long_ago)]) == (True, (2, 1, 1))        # finie il y a un an : la suite arrive
    old = facts([(1, e, ago(400)) for e in range(1, 11)] + [(2, 1, ago(3))])
    assert go(old, [ep(1, 4, at=long_ago)]) == (False, None)              # abandonnée en route : rien
    assert go(old, [ep(1, 4)]) == (True, None)


def test_a_viewer_up_to_date_keeps_the_new_season_after_a_holiday():
    # Finie il y a 266 jours ; la saison 2 a commencé il y a 16 jours, un épisode par semaine.
    back = facts([(1, 10, ago(280))] + [(2, e, ago(16 - 7 * (e - 1))) for e in (1, 2, 3)])
    assert go(back, [ep(1, 10, at=NOW - 266 * 86400)]) == (True, (2, 1, 3))
    # Une saison entière manquée depuis (la 2), et la 3 commence : on ne relance pas une vieille série.
    missed = facts([(1, 10, ago(800))] + [(2, e, ago(400)) for e in range(1, 9)] + [(3, 1, ago(3))])
    assert go(missed, [ep(1, 10, at=NOW - 790 * 86400)]) == (False, None)


def test_removing_a_card_never_makes_the_viewer_look_up_to_date():
    season = [(1, e, ago(300)) for e in range(1, 9)]
    later = facts(season + [(2, 1, ago(2))])
    assert go(later, [ep(1, 4, at=NOW - 290 * 86400)], dismissed=[1, 8]) == (False, None)
    assert go(later, [ep(1, 4, at=NOW - 100 * 86400)], dismissed=[1, 8]) == (True, None)
    # À jour par ailleurs : la carte suivante revient, celle retirée non.
    assert go(WEEKLY, [ep(3, 3)], dismissed=[3, 4]) == (True, (3, 5, 1))


def test_episodes_renumbered_inside_a_season():
    yesterday = NOW - 86400
    # Coupée : S1É25 à 27 sont devenus S2É1 à 3. Déjà vus : rien à annoncer.
    split = facts([(1, e, ago(200 - e)) for e in range(1, 25)] + [(2, e, ago(16 - 7 * (e - 1))) for e in (1, 2, 3)],
                  upto=[2, 3])
    seen = [ep(1, e, at=NOW - 40 * 86400) for e in range(20, 25)] + [ep(1, e, at=yesterday) for e in (25, 26, 27)]
    assert go(split, seen) == (False, None)
    # Numérotée en continu, puis repartie de 1 : les suivants sont annoncés dès qu'un est vu ainsi.
    restarted = facts([(2, e, ago(29 - 7 * (e - 1))) for e in range(1, 6)] + [(2, e, ago(-6)) for e in (6,)], upto=[2, 5])
    old = [ep(2, e, at=NOW - 10 * 86400) for e in (25, 26, 27)]
    assert go(restarted, old)[1] is None
    assert go(restarted, old + [ep(2, 4, at=yesterday)]) == (True, (2, 5, 1))
    # Même chose quand la liste gardée sur la box a encore les anciens numéros : elle sera relue.
    kept = dict(facts([(2, e, ago(29 - 7 * (e - 25))) for e in range(25, 31)], upto=[2, 27]),
                last={'s': 2, 'e': 5, 'air': ago(1)}, next={'s': 2, 'e': 6, 'air': ago(-6)})
    prog = ne.progress(old + [ep(2, 4, at=yesterday)], 1)
    assert ne.reached(prog, kept) == ((2, 4), False) and ne.seasons_to_read(kept, prog, TODAY) == [2]
    # Un épisode vu avant que la liste ne soit relue n'est pas une renumérotation.
    assert go(dict(WEEKLY, upto=[3, 4]), [ep(3, 4), ep(3, 5)]) == (False, None)


def test_leaving_during_the_credits_counts_as_seen():
    left = ep(3, 5, seen=False, position=87)
    assert go(WEEKLY, [dict(left, total=100)]) == (False, None)
    assert go(WEEKLY, [ep(3, 4, seen=False, position=87, total=100)]) == (True, (3, 5, 1))
    assert go(WEEKLY, [ep(3, 4, seen=False, position=50, total=100)])[1] is None


def test_the_texts_of_the_day_replace_the_early_ones():
    found = dict(WEEKLY, last={'s': 3, 'e': 5, 'name': 'La pluie', 'still': '/s.jpg', 'plot': ''},
                 episodes=[{'s': 3, 'e': 5, 'name': 'Épisode 5', 'still': '', 'plot': 'Résumé'}])
    assert ne.texts(found, (3, 5)) == {'name': 'La pluie', 'plot': 'Résumé', 'still': '/s.jpg'}


def test_a_box_with_a_wrong_clock():
    assert go(WEEKLY, [ep(3, 4)], datetime.date(1970, 1, 1)) == (False, None)
    box = datetime.date(2015, 1, 1)
    assert ne.pick_today(box, TODAY) == TODAY and ne.pick_today(box, None, TODAY) == TODAY
    assert ne.pick_today(TODAY, None) == TODAY and ne.pick_today(TODAY, TODAY - datetime.timedelta(9)) == TODAY
    assert ne.pick_today(TODAY, TODAY, TODAY - datetime.timedelta(1)) == TODAY         # fuseau horaire
    assert ne.server_day({'date': 'Fri, 25 Dec 2026 10:00:00 GMT'}) == TODAY
    assert ne.server_day({'date': 'x'}) is None and ne.server_day(None) is None


def test_which_seasons_are_read():
    prog = ne.progress([ep(3, 4)], 1)
    empty = dict(WEEKLY, episodes=[], **{'from': None})
    assert ne.seasons_to_read(empty, prog, TODAY) == [3]
    assert ne.seasons_to_read(WEEKLY, prog, TODAY) == []                 # déjà lue
    assert ne.seasons_to_read(dict(WEEKLY, upto=[3, 4]), prog, TODAY) == [3]       # lue avant l'épisode 5
    assert ne.seasons_to_read(dict(WEEKLY, **{'from': 4}), prog, TODAY) == [3]
    assert ne.seasons_to_read(empty, ne.progress([ep(3, 5)], 1), TODAY) == []
    assert ne.seasons_to_read(dict(empty, seasons=[1, 2, 3]), ne.progress([ep(2, 9)], 1), TODAY) == [2, 3]
    assert ne.seasons_to_read(dict(empty, seasons=[1, 2, 3]), ne.progress([ep(1, 1)], 1), TODAY) == []


def test_when_a_series_is_read_again():
    now, hour, day = 10 ** 9, 3600, 24 * 3600
    assert ne.next_check({'status': 'Ended', 'last': {'air': ago(300)}}, TODAY, now) == now + 7 * day
    assert ne.next_check({'status': 'Ended', 'last': {'air': ago(2)}}, TODAY, now) == now + 6 * hour
    assert ne.next_check({'last': {'air': ago(3)}, 'next': {'air': ago(-4)}}, TODAY, now) == now + day
    assert ne.next_check({'last': {'air': ago(3)}}, TODAY, now) == now + 6 * hour
    assert ne.next_check({'last': {'air': ago(200)}}, TODAY, now) == now + day
    assert ne.is_due({}, now) and ne.is_due({'due': now}, now) and not ne.is_due({'due': now + 5}, now)
    assert ne.is_due({'due': now + 400 * day}, now)                      # horloge qui a reculé


def test_an_answer_for_another_series_is_refused():
    data = {'id': 7, 'seasons': [{'season_number': 0}, {'season_number': 1, 'episode_count': 0},
                                 {'season_number': 2, 'episode_count': 8}], 'genres': [{'id': 18}],
            'last_episode_to_air': {'season_number': 2, 'episode_number': 3, 'air_date': '2026-12-24', 'name': 'N'}}
    assert ne.facts_of(data, '8', {}) is None and ne.facts_of(None, '7', {}) is None
    found = ne.facts_of(data, '7', {18: 'Drame'})
    assert found['seasons'] == [2] and found['genres'] == ['Drame'] and found['next'] is None
    assert (found['last']['s'], found['last']['e'], found['last']['air']) == (2, 3, '2026-12-24')


# --- Côté Kodi --------------------------------------------------------------------------------------

class _Conf(object):
    """TMDB factice : {adresse sans clé: réponse}."""
    api_key, lang, cache, incomplete = 'k', 'fr-FR', None, False

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def get(self, url, headers=None):
        path = url.split('/3/')[1].split('?')[0]
        self.asked.append(path)
        found = self.answers.get(path)
        return (found, {'date': 'Fri, 25 Dec 2026 10:00:00 GMT'}) if found else None

    def poster(self, path):
        return 'http://i' + path if path else ''

    fanart = poster


@pytest.fixture
def box(tmp_path, monkeypatch):
    resume = store.ResumeStore(str(tmp_path / 'resume.json'))
    home, day = _Home(), [TODAY]

    class _Day(datetime.date):
        @classmethod
        def today(cls):
            return day[0]

    fake = type('dt', (), {'date': _Day, 'timedelta': datetime.timedelta})
    monkeypatch.setattr(ne, 'datetime', fake)
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'user_path', lambda name: str(tmp_path / name))

    def profile_path(*parts):
        path = tmp_path.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        return str(path)
    monkeypatch.setattr(kodi, 'profile_path', profile_path)
    monkeypatch.setattr(kodi, 'browsing_rows', lambda: False)
    monkeypatch.setattr(kodi, 'T', lambda n: 'S%d · É%d' if n == 33242 else '<%d>' % n)
    monkeypatch.setattr(player, 'resume_store', lambda: resume)
    monkeypatch.setattr(player, 'publish_shows', lambda: None)
    monkeypatch.setattr(profiles, 'active_id', lambda: 'p1')
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    monkeypatch.setattr(marks, 'saved_keys', set)
    monkeypatch.setattr(marks, 'offline_keys', set)
    monkeypatch.setattr(ne, '_lang', lambda: 'fr-FR')
    ne._LAST.clear()
    now = time.time()
    _episode(resume, '2011', 'Coeur de Vanille', 2, 2, now - 9 * 86400, watched=True, anime=True)
    _episode(resume, '2000', 'Orbite Noire', 1, 3, now - 5 * 86400, watched=True)
    conf = _Conf({'tv/2011': {'id': 2011, 'status': 'Returning Series', 'poster_path': '/p.jpg', 'backdrop_path': '/b.jpg',
                              'genres': [], 'seasons': [{'season_number': 1, 'episode_count': 8},
                                                        {'season_number': 2, 'episode_count': 8}],
                              'last_episode_to_air': {'season_number': 2, 'episode_number': 3, 'air_date': ago(2),
                                                      'name': 'Pluie', 'still_path': '/s.jpg'}},
                  'tv/2000': {'id': 2000, 'status': 'Ended', 'seasons': [{'season_number': 1, 'episode_count': 3}],
                              'last_episode_to_air': {'season_number': 1, 'episode_number': 3, 'air_date': ago(900)}}})
    monkeypatch.setattr(direct, 'kodi_config', lambda: conf)
    monkeypatch.setattr(stall, 'online', lambda *a, **k: True)
    seasons = []

    def fetch(path, widget, anime=False, **options):
        seasons.append((path, options))
        return [{'kind': 'episode', 'season': 2, 'episode': n, 'aired': ago(2 + 7 * (3 - n)), 'title': 'E%d' % n,
                 'plot': 'x' * 900, 'art': {'landscape': 'http://i/%d.jpg' % n}} for n in (1, 2, 3)], [], None
    monkeypatch.setattr(listing, 'fetch', fetch)
    return type('Box', (), {'resume': resume, 'home': home, 'conf': conf, 'seasons': seasons, 'day': day})


def test_the_service_finds_the_new_episode_and_the_row_appears(box):
    assert ne.refresh(lambda: False) == 600
    assert sorted(box.conf.asked) == ['tv/2000', 'tv/2011'] and len(box.seasons) == 1
    assert box.seasons[0][1] == {'force': True, 'direct_only': True}
    assert box.home[ne.PENDING] == '1'
    assert ne.flush() and box.home['raketa.newep.label'] == '<33489>'
    path = box.home['raketa.newep.path']
    assert 'a=newep' in path and 'w=1' in path and ne.PENDING not in box.home
    (card, days), = ne.cards()
    assert (card['tmdb'], card['season'], card['episode'], days) == ('2011', 2, 3, 2)
    assert card['still'].endswith('/w300/s.jpg') and len(card['plot']) == ne.PLOT and card['anime'] is True
    assert ne.fresh_shows() == {'2011'} and marks.current()[('show', '2011')]['fresh'] is True
    # Au tour suivant : rien à redemander à TMDB avant l'heure.
    assert ne.refresh(lambda: False) == 600 and len(box.conf.asked) == 2


def test_the_row_goes_once_the_episode_is_seen_and_comes_back_for_the_next(box):
    ne.refresh(lambda: False)
    ne.publish()
    box.resume.save_position('ep:tmdb2011:2:3', 95, 100, kind='episode', tmdb='2011', show='Coeur de Vanille',
                             season=2, episode=3)
    assert box.resume.get('ep:tmdb2011:2:3')['seen'] is True
    player.publish_new_episodes()
    assert box.home['raketa.newep.path'] == '' and ne.fresh_shows() == set()
    box.resume.save_position('ep:tmdb2011:2:3', 60, 100)                 # revu un moment
    player.publish_new_episodes()
    assert box.home['raketa.newep.path'] == ''


def test_the_row_waits_while_the_remote_is_in_a_row(box, monkeypatch):
    ne.refresh(lambda: False)
    monkeypatch.setattr(kodi, 'browsing_rows', lambda: True)
    monkeypatch.setattr(ne, '_safe_to_show', lambda: False)
    assert ne.flush() is False and 'raketa.newep.path' not in box.home and box.home[ne.PENDING] == '1'
    monkeypatch.setattr(ne, '_safe_to_show', lambda: True)
    published = []
    monkeypatch.setattr(marks, 'publish_revision', lambda: published.append(1))
    assert ne.flush() and box.home['raketa.newep.path'] and box.home[ne.MARKS_PENDING] == '1' and not published
    monkeypatch.setattr(kodi, 'browsing_rows', lambda: False)
    ne.flush_marks()
    assert published == [1] and ne.MARKS_PENDING not in box.home


def test_a_new_day_changes_the_text_without_any_request(box):
    ne.refresh(lambda: False)
    ne.flush()
    before, asked = box.home['raketa.newep.path'], len(box.conf.asked)
    box.day[0] = TODAY + datetime.timedelta(1)
    ne._LAST['at'] = 0
    ne.flush()
    assert box.home['raketa.newep.path'] != before and len(box.conf.asked) == asked
    box.day[0] = TODAY + datetime.timedelta(40)                          # plus une nouveauté
    ne._LAST['at'] = 0
    ne.flush()
    assert box.home['raketa.newep.path'] == '' and ne.fresh_shows() == set()


def test_no_connection_counts_no_failure_and_a_missing_answer_waits(box, monkeypatch):
    box.conf.answers.clear()
    monkeypatch.setattr(stall, 'online', lambda *a, **k: False)
    assert ne.refresh(lambda: False) == 900 and len(box.conf.asked) == 1
    monkeypatch.setattr(stall, 'online', lambda *a, **k: True)
    assert ne.refresh(lambda: False) == 600 and len(box.conf.asked) == 3
    assert ne.refresh(lambda: False) == 600 and len(box.conf.asked) == 3  # plus tard, pas en boucle
    assert ne.refresh(lambda: False, now=time.time() + 31 * 60) == 600 and len(box.conf.asked) == 5


def test_a_season_list_without_the_last_episode_never_loops(box, monkeypatch):
    calls = []
    monkeypatch.setattr(listing, 'fetch', lambda *a, **k: (calls.append(1), ([], [], None))[1])
    now = time.time()
    for _ in range(4):
        ne.refresh(lambda: False, now=now)
    assert len(calls) == 1
    ne.refresh(lambda: False, now=now + 31 * 60)
    assert len(calls) == 2


def test_the_refresh_stops_at_once_and_starts_again_later(box):
    assert ne.refresh(lambda: True) == 0 and box.conf.asked == []
    turns = [False, True]
    assert ne.refresh(lambda: turns.pop(0)) == 0 and len(box.conf.asked) == 1
    assert ne.refresh(lambda: False) == 600 and len(box.conf.asked) == 2


def test_a_profile_changed_meanwhile_gets_nothing_from_the_other(box, monkeypatch):
    ids = iter(['p1', 'p2', 'p2', 'p2', 'p2'])
    ne.refresh(lambda: False)
    monkeypatch.setattr(profiles, 'active_id', lambda: next(ids))
    box.resume.update('ep:tmdb2011:2:3', kind='episode', tmdb='2011', show='V', season=2, episode=3, watched=True)
    before = ne._state().all()
    assert ne.update() is False and ne._state().all() == before


def test_kids_profile_only_sees_series_for_children(box, monkeypatch):
    ne.refresh(lambda: False)
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    monkeypatch.setattr(profiles, 'kid_friendly', lambda entry: False)
    ne.publish()
    assert box.home.get('raketa.newep.path', '') == '' and ne.fresh_shows() == set() and ne.cards() == []


def _cards_on_screen(monkeypatch):
    put = []
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item, raising=False)
    monkeypatch.setattr(_Item, 'setLabel2', lambda self, text: setattr(self, 'label2', text))
    monkeypatch.setattr(router, 'T', lambda n: '%s' % {33491: 'il y a %d j', 33492: '%d nouveaux'}.get(n, '<%d>' % n))
    monkeypatch.setattr(router, '_put', lambda handle, url, item, folder=False: put.append((url, item, folder)))
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'set_info', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    router.list_new_episodes(1, True)
    return put


def test_a_card_plays_the_episode_and_can_be_removed(box, monkeypatch):
    ne.refresh(lambda: False)
    ne.publish()
    (url, item, folder), = _cards_on_screen(monkeypatch)
    assert item.label == 'Coeur de Vanille' and item.label2 == 'il y a 2 j' and item.props['raketa.progress'] == '0'
    assert 'a=play' in url and 'id=2011' in url and 's=2' in url and 'e=3' in url and 'an=1' in url and not folder
    menu = dict(item.menu)
    assert 'a=newep_off' in menu['<33499>'] and 'e=3' in menu['<33499>']
    assert ne.dismiss('2011', '2', '3') and not ne.dismiss('x', 2, 3) and not ne.dismiss('2011', 0, 1)
    player.publish_new_episodes()
    assert box.home['raketa.newep.path'] == '' and ne.fresh_shows() == set()


def test_old_season_lists_are_read_again_before_being_shown(monkeypatch):
    """La page d'une série gardait jusqu'à 7 jours l'ancienne liste : l'épisode sorti n'y était pas."""
    path = 'plugin://plugin.video.vstream/?function=showSeriesEpisode'
    old = ({'entries': [{'title': 'vieux'}], 'next': None}, 3 * 86400)
    queued, read = [], []

    class _Cache(object):
        def get_with_age(self, key):
            return old

        def put(self, key, value):
            pass
    monkeypatch.setattr(listing, 'cache', _Cache)
    monkeypatch.setattr(listing, 'cache_seconds', lambda: 6 * 3600)
    monkeypatch.setattr(listing, '_epoch', lambda: 0.0)
    monkeypatch.setattr(listing, 'refresh_queue', lambda: type('Q', (), {'set': lambda s, k, v: queued.append(k)})())
    monkeypatch.setattr(direct, 'is_series', lambda p: True)
    monkeypatch.setattr(direct, 'supports', lambda p: True)
    conf = direct.Config('k')
    monkeypatch.setattr(direct, 'kodi_config', lambda: conf)
    monkeypatch.setattr(direct, 'read', lambda p, c: read.append(c) or None)
    monkeypatch.setattr(kodi, 'list_directory', lambda p: pytest.fail('vStream lancé alors qu’une copie existe'))
    assert listing.fetch(path, True)[0] == [{'title': 'vieux'}] and len(read) == 1 and len(queued) == 1
    assert conf.get is not direct._http_json                             # (4 s au plus, pas 8)
    monkeypatch.setattr(direct, 'is_series', lambda p: False)
    assert listing.fetch(path, True)[0] == [{'title': 'vieux'}] and len(read) == 1      # autres rangées : la copie


def test_compressed_answers_are_read(monkeypatch):
    import gzip
    import io
    body = gzip.compress(b'{"id": 5}')

    class _Response(io.BytesIO):
        headers = {'Content-Encoding': 'gzip', 'Date': 'x'}
    asked = []
    monkeypatch.setattr(direct, 'urlopen', lambda request, timeout: asked.append(request) or _Response(body))
    data, headers = direct._http_json('http://x/')
    assert data == {'id': 5} and headers['date'] == 'x'
    assert asked[0].get_header('Accept-encoding') == 'gzip'
    _Response.headers = {}
    monkeypatch.setattr(direct, 'urlopen', lambda request, timeout: _Response(b'{"id": 6}'))
    assert direct._http_json('http://x/')[0] == {'id': 6}


# --- Service, listes et relecture -----------------------------------------------------------------------

def test_an_error_never_stops_the_other_jobs(monkeypatch):
    from raketa import service
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)

    def broken(stop):
        raise OSError('stockage plein')
    monkeypatch.setattr(ne, 'refresh', broken)
    assert service._refresh_new_episodes(lambda: False) == 600
    monkeypatch.setattr(ne, 'refresh', lambda stop: 42)
    assert service._refresh_new_episodes(lambda: False) == 42


def test_one_broken_series_does_not_hide_the_others(box, monkeypatch):
    real, asked = ne._read_show, []

    def read(conf, cache, entry, *args):
        asked.append(str(entry['tmdb']))
        if asked[-1] == '2000':
            raise ValueError('réponse bizarre')
        return real(conf, cache, entry, *args)
    monkeypatch.setattr(ne, '_read_show', read)
    assert ne.refresh(lambda: False) == 600 and sorted(asked) == ['2000', '2011']
    ne.flush()
    assert ne.fresh_shows() == {'2011'}
    ne.refresh(lambda: False)
    assert len(asked) == 2                                               # pas redemandée en boucle


def test_an_episode_seen_stays_seen_when_opened_again(tmp_path):
    resume = store.ResumeStore(str(tmp_path / 'r.json'))
    resume.update('ep:tmdb1:1:1', watched=True, kind='episode', tmdb='1', season=1, episode=1)
    resume.update('ep:tmdb1:1:1', watched=False)
    assert resume.get('ep:tmdb1:1:1')['seen'] is True


@pytest.fixture
def lists(tmp_path, monkeypatch):
    """Une saison gardée il y a 8 h, et TMDB qui ne répond plus."""
    kept, asked = store.Cache(str(tmp_path / 'c')), []
    monkeypatch.setattr(listing, 'cache', lambda: kept)
    monkeypatch.setattr(listing, 'refresh_queue', lambda: store.JsonDict(str(tmp_path / 'q.json')))
    monkeypatch.setattr(listing, '_epoch', lambda: 0)
    monkeypatch.setattr(listing, 'cache_seconds', lambda: 6 * 3600)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    conf = type('C', (), {'incomplete': False, 'hurry': lambda self, s: None})()
    monkeypatch.setattr(direct, 'kodi_config', lambda: conf)
    monkeypatch.setattr(direct, 'read', lambda path, c: asked.append(path))
    monkeypatch.setitem(listing._SILENT, 'until', 0)
    return type('Lists', (), {'kept': kept, 'asked': asked})


def _keep(lists, path, entries, age=8 * 3600):
    lists.kept.put('w:' + path, {'entries': entries, 'next': None})
    real = lists.kept.get_with_age
    lists.kept.get_with_age = lambda key: (real(key)[0], age) if real(key)[0] is not None else real(key)


def test_a_silent_tmdb_is_waited_for_only_once(lists):
    from raketa import episodes
    one, two = episodes.season_path('5', 'X', 1), episodes.season_path('5', 'X', 2)
    _keep(lists, one, [{'kind': 'episode', 'season': 1, 'episode': 1}])
    _keep(lists, two, [{'kind': 'episode', 'season': 2, 'episode': 1}])
    assert listing.fetch(one, True)[0] and listing.fetch(two, True)[0]
    assert lists.asked == [one]                                          # la 2e copie sert tout de suite
    listing._SILENT['until'] = 0
    listing.fetch(two, True)
    assert lists.asked == [one, two]


def test_the_page_buttons_do_not_wait_for_tmdb_when_the_copy_is_enough(lists, monkeypatch):
    from raketa import episodes
    path = episodes.season_path('5', 'X', 1)
    _keep(lists, path, [{'kind': 'episode', 'season': 1, 'episode': n, 'aired': '2020-01-0%d' % n, 'title': 'E%d' % n}
                        for n in (1, 2, 3)])
    info = {'kind': 'episode', 'tmdb': '5', 'show': 'X', 'season': 1, 'episode': 1}
    found = episodes.next_for(info, strict=True)
    assert (found['season'], found['episode']) == (1, 2) and lists.asked == []
    # Dernier épisode de la copie : la suite vient peut-être de sortir, on demande à TMDB.
    assert episodes.next_for(dict(info, episode=3), strict=True) is None and lists.asked


def test_the_home_is_laid_out_again_after_an_update():
    """La mise à jour automatique garde les rangées de l'ancienne version en mémoire : « @shows »."""
    import re
    skin = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'Includes_Sections.xml')
    text = open(skin, encoding='utf-8').read()
    block = re.search(r'<include name="HomeDefaultSection">(.*?)</include>', text, re.S).group(1)
    lines = re.findall(r'<onload[^>]*>.*?</onload>', block)
    stamp = re.search(r'SetProperty\(raketa.layout,(\w+),home\)', lines[-1]).group(1)
    assert all('!String.IsEqual(Window(Home).Property(raketa.layout),%s)' % stamp in line for line in lines[:-1])
    assert not any('raketa.layout,' in line for line in lines[:-1])      # posée en dernier


def test_the_skin_never_cancels_a_video_that_starts():
    timers = open(os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'Timers.xml'),
                  encoding='utf-8').read()
    block = timers[timers.index('raketa_cancelled_folder'):]
    start = block[block.index('<start'):block.index('</start>')]
    assert '!System.HasActiveModalDialog' in start and 'raketa.loading.title' in start


def test_the_folder_mark_is_only_set_for_a_window_that_waits(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    router._opening('1')
    assert router.OPENING not in home
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', lambda cond: True, raising=False)
    router._opening('1')
    assert home[router.OPENING] == '1'


@pytest.mark.parametrize('path, busy, back', [('', False, True), ('plugin://x/', False, False), ('', True, False)])
def test_a_folder_of_links_never_leaves_the_viewer_at_kodis_root(monkeypatch, path, busy, back):
    """Vidéo lancée depuis un dossier de liens de l'accueil : Retour ramenait à « Fichiers, Listes de lecture »."""
    done = []

    def visible(cond):
        if cond == 'Window.IsActive(videos)':
            return not done
        if 'busydialog' in cond:
            return not busy
        return not path                                                  # racine des vidéos de Kodi

    clock = [0.0]
    monkeypatch.setattr(router.time, 'time', lambda: clock[0])
    monkeypatch.setattr(router.xbmc, 'sleep', lambda ms: clock.__setitem__(0, clock[0] + ms / 1000.0), raising=False)
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', visible, raising=False)
    monkeypatch.setattr(router.xbmc, 'getInfoLabel', lambda label: path, raising=False)
    monkeypatch.setattr(router.xbmc, 'executebuiltin', lambda command, wait=False: done.append(command), raising=False)
    router._leave_videos_root()
    assert done == (['Action(Back)'] if back else []) and clock[0] <= 2.1


def test_a_box_set_days_ahead_announces_nothing_early_and_asks_only_once(box):
    box.day[0] = TODAY + datetime.timedelta(5)                           # la réponse de TMDB dit le 25
    ne.refresh(lambda: False)
    assert ne.today() == TODAY
    asked, read = len(box.conf.asked), len(box.seasons)
    for _ in range(5):
        ne.refresh(lambda: False)
    assert len(box.conf.asked) == asked and len(box.seasons) == read
    box.day[0] = TODAY + datetime.timedelta(1)                           # horloge corrigée : jamais avant hier
    assert ne.today() == TODAY
    ne._note_day({'date': 'Sat, 26 Dec 2026 10:00:00 GMT'})
    assert ne.today() == TODAY + datetime.timedelta(1)


def test_a_series_removed_from_continue_does_not_come_back_just_below(box):
    ne.refresh(lambda: False)
    ne.publish()
    assert [c['episode'] for c, _ in ne.cards()] == [3]
    assert ne.dismiss('2011', 2, 2, all_out=True)
    ne.publish()
    assert not ne.cards() and ne.fresh_shows() == set()
    assert ne._state().get('dismissed')['2011'] == [2, 3]                # le prochain sera annoncé


def test_a_new_episode_card_still_offers_another_source(box, monkeypatch):
    ne.refresh(lambda: False)
    ne.publish()
    menus, put = [], []
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item, raising=False)
    monkeypatch.setattr(_Item, 'setLabel2', lambda self, text: None)
    monkeypatch.setattr(_Item, 'addContextMenuItems', lambda self, items: menus.append(items))
    monkeypatch.setattr(kodi, 'set_info', lambda *a, **k: None)
    monkeypatch.setattr(router, 'T', lambda n: '<%d>' % n if n not in (33491, 33492) else '%s')
    monkeypatch.setattr(router, '_put', lambda handle, url, item, folder=False: put.append(url))
    monkeypatch.setattr(router, '_end', lambda *a: None)
    router.list_new_episodes(1, True)
    labels = dict(menus[-1])                                             # Kodi ne garde que le dernier menu
    assert '<33499>' in labels and 'a=choose' in labels['<32316>'] and 'a=play' in put[0]


def test_a_failed_read_is_remembered_even_without_a_copy(lists, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(listing.time, 'time', lambda: clock[0])

    def slow(path, conf):
        lists.asked.append(path)
        clock[0] += 8
    monkeypatch.setattr(direct, 'read', slow)
    from raketa import episodes
    with pytest.raises(episodes.Unreadable):
        episodes.next_for({'kind': 'episode', 'tmdb': '5', 'show': 'X', 'season': 1, 'episode': 1}, strict=True)
    assert len(lists.asked) == 1 and clock[0] == 1008.0
    listing.fetch(episodes.season_path('5', 'X', 1), True, direct_only=True)
    assert len(lists.asked) == 1                                         # encore muet : rien n'est redemandé
