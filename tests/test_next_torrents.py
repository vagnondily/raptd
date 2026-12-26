# -*- coding: utf-8 -*-
"""2.16.0 : « Suivant » et « Changer de source » pendant un épisode lu en torrent (vidéos de
l'utilisateur IMG_0801 et IMG_0802), torrent retenu comme un lien, même genre de lien d'un
épisode à l'autre."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import test_nextprep as base  # noqa: E402  (modules xbmc* factices, _Flow, _Card)
from test_nextprep import NEXT_KEY, NEXT_URL, _Flow  # noqa: E402

from raketa import linkpref, player  # noqa: E402

TORRENT = {'play': 'plugin://plugin.video.elementum/play?uri=magnet:?xt=urn:btih:AAA', 'label': '1080p · MULTI',
           'name': '[AnoZu] Overgeared S01E02 1080p MULTI', 'hash': 'aaa', 'height': 1080, 'lang': 'multi'}


# --- Équipe d'un torrent, même genre de lien -----------------------------------------------------

def test_release_group_is_read_from_both_naming_styles():
    assert linkpref.release_group('[AnoZu] Overgeared S01E01 1080p') == 'anozu'
    assert linkpref.release_group('Overgeared.S01E01.1080p.CR.WEB-DL.MULTi.AAC2.0.H.264-ToonsHub.mkv') == 'toonshub'
    assert linkpref.release_group('Overgeared S01E01 1080p WEB H264') == ''
    assert linkpref.release_group('Movie.2026.1080p.WEB-DL') == ''          # « DL » n'est pas une équipe
    assert linkpref.release_group('[1080p] Overgeared 01') == ''            # une qualité n'est pas une équipe


def test_same_team_comes_first_for_the_next_episode():
    pref = linkpref.from_source({'name': '[AnoZu] Overgeared S01E01 1080p', 'height': 1080, 'lang': 'multi'},
                                torrent=True)
    others = [{'name': 'Overgeared S01E02 1080p WEB-ToonsHub', 'lang': 'multi'},
              {'name': '[AnoZu] Overgeared S01E02 1080p', 'lang': 'multi'},
              {'name': '[AnoZu] Overgeared S01E02 720p VOSTFR', 'lang': 'vostfr'}]
    ranked = linkpref.same_kind_first(others, pref, torrent=True)
    assert ranked[0]['name'].startswith('[AnoZu]') and ranked[0]['lang'] == 'multi'
    assert ranked[-1]['lang'] == 'vostfr'           # même équipe, autre langue : pas « le même genre »
    assert linkpref.same_kind_first(others, {}, torrent=True) == others


def test_same_site_comes_first_for_vstream_links():
    pref = linkpref.from_source({'site': 'French Stream', 'host': 'uqload', 'lang': 'vf', 'height': 720})
    links = [{'site': 'Coflix', 'host': 'voe', 'lang': 'vf'}, {'site': 'French Stream', 'host': 'doodstream', 'lang': 'vf'},
             {'site': 'French Stream', 'host': 'uqload', 'lang': 'vf'}]
    ranked = linkpref.same_kind_first(links, pref)
    assert [c['host'] for c in ranked] == ['uqload', 'doodstream', 'voe']
    # Un torrent retenu ne change pas l'ordre des liens vStream (et inversement).
    assert linkpref.same_kind_first(links, dict(pref, kind='torrent')) == links


# --- Torrent retenu comme un lien (animés relancés sans nouvelle recherche) --------------------

class _Store(object):
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def update(self, key, **fields):
        self.data.setdefault(key, {}).update(fields)


def test_a_torrent_that_played_is_remembered_and_comes_back_first(monkeypatch):
    saved, prefs = _Store(), {}
    monkeypatch.setattr(player, 'resume_store', lambda: saved)
    monkeypatch.setattr(player, 'note_pref', lambda info, cand, torrent=False: prefs.update(cand=cand, torrent=torrent))
    monkeypatch.setattr(player, 'bad_sources', lambda key: set())
    monkeypatch.setattr(player.kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(player, '_shared_torrent', lambda info: None)
    info = {'key': NEXT_KEY, 'kind': 'episode', 'title': 'Lanterns S01E06', 'show_key': 'movie:lanterns'}
    saved.update(NEXT_KEY, last_source='plugin://plugin.video.vstream/?old', last_source_info={'host': 'voe'})
    player.remember_torrent(info, dict(TORRENT, mine=True, extra='x'))
    entry = saved.get(NEXT_KEY)
    assert entry['last_torrent']['play'] == TORRENT['play'] and 'mine' not in entry['last_torrent']
    assert entry['last_source'] == ''               # le dernier qui a joué l'emporte
    assert prefs['torrent'] is True
    known = player._known_torrent(info)
    assert known['play'] == TORRENT['play'] and known['mine']
    player._forget_torrent(info, known)             # ne démarre plus : oublié, la recherche suit
    assert player._known_torrent(info) is None


def test_quick_torrent_list_starts_with_the_remembered_one(monkeypatch):
    other = dict(TORRENT, play='plugin://x/play?uri=b', hash='bbb', name='Overgeared S01E06 1080p-ToonsHub')
    monkeypatch.setattr(player, 'show_pref', lambda info: {})
    monkeypatch.setattr(player, '_known_torrent', lambda info, shared_too=True: dict(TORRENT, mine=True))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))

    class _Cache(object):
        def get(self, key, age):
            return {'ranked': [other, dict(TORRENT)]}
    monkeypatch.setattr(player, 'source_cache', lambda: _Cache())
    found = player.find_torrents_quiet({'key': NEXT_KEY, 'title': 'Lanterns S01E06'})
    assert [e['hash'] for e in found] == ['aaa', 'bbb'] and found[0]['mine']


def test_change_source_on_a_remembered_torrent_still_searches_the_others(monkeypatch):
    # Avant : titre lancé depuis un torrent retenu, « Changer de source » ne proposait que lui.
    from raketa import perf, setup
    other = dict(TORRENT, play='plugin://x/play?uri=b', hash='bbb', name='Overgeared S01E06 1080p-ToonsHub')
    monkeypatch.setattr(player, 'show_pref', lambda info: {})
    monkeypatch.setattr(player, '_known_torrent', lambda info, shared_too=True: dict(TORRENT, mine=True))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))

    class _Cache(object):
        def get(self, key, age):
            return None

        def put(self, key, value):
            pass
    monkeypatch.setattr(player, 'source_cache', lambda: _Cache())
    monkeypatch.setattr(player, 'elementum_url', lambda info: 'plugin://plugin.video.elementum/x')
    monkeypatch.setattr(player.kodi, 'has_addon', lambda addon_id: True)
    monkeypatch.setattr(player.torrents, 'not_released', lambda info: False)
    monkeypatch.setattr(perf, 'elementum_wake', lambda should_stop=None: True)
    monkeypatch.setattr(player.torrents, 'has_list_mode', lambda version: True)
    monkeypatch.setattr(player, '_elementum_version', lambda: '0.1.120')
    monkeypatch.setattr(setup, 'apply_elementum_rules', lambda: False)
    fetched = []
    monkeypatch.setattr(player.torrents, 'fetch', lambda info, should_stop=None: fetched.append(1) or ['raw'])
    monkeypatch.setattr(player.torrents, 'rank', lambda found, prefs, info, judge=None: ([other], 0, 0))
    monkeypatch.setattr(player, 'torrent_entry', lambda cand, info: cand)
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: {})
    info = {'key': NEXT_KEY, 'title': 'Lanterns S01E06'}
    assert [e['hash'] for e in player.find_torrents_quiet(info)] == ['aaa'] and fetched == []
    found = player.find_torrents_quiet(info, full=True)
    assert fetched == [1] and [e['hash'] for e in found] == ['aaa', 'bbb']


# --- « Suivant » pendant un épisode en torrent : recherche derrière la vidéo, puis la question ----

def _torrent_flow(monkeypatch, torrents=None, pref=None):
    flow = _Flow(monkeypatch, ranked=[])
    flow.torrents = [dict(TORRENT)] if torrents is None else torrents
    flow.played_torrents = []

    def play_torrents(handle, entries, work_info, resume_at=0, state=None):
        flow.played_torrents.append({'entries': entries, 'video_on': flow.video.on,
                                     'loading': flow.home.getProperty('raketa.loading.title')})
        return True
    monkeypatch.setattr(player, '_play_torrents', play_torrents)
    monkeypatch.setattr(player, 'show_pref', lambda info: pref or {})
    monkeypatch.setattr(player, 'elementum_url', lambda info: 'plugin://plugin.video.elementum/library/show/play/1/1/6')
    monkeypatch.setattr(player.kodi, 'setting_int', lambda key, default=0: default)
    base._cards(monkeypatch, 'play')
    return flow


def test_next_in_torrent_searches_behind_the_video_then_asks(monkeypatch):
    flow = _torrent_flow(monkeypatch)
    flow.run()
    assert flow.elementum == []                     # plus l'écran de recherche d'Elementum
    assert len(base._Card.made) == 1                # « La suite est prête » : la question d'abord
    assert flow.played_torrents and flow.played_torrents[0]['entries'][0]['hash'] == 'aaa'
    assert flow.notes == []


def test_next_in_torrent_keeps_the_episode_when_the_answer_is_no(monkeypatch):
    flow = _torrent_flow(monkeypatch)
    base._cards(monkeypatch, 'cancel')
    flow.run()
    assert flow.played_torrents == [] and flow.video.stops == 0
    assert flow.home.getProperty('raketa.next.state') == 'ready'


def test_previous_episode_in_torrent_means_torrents_first(monkeypatch):
    flow = _torrent_flow(monkeypatch, pref={'kind': 'torrent', 'group': 'anozu'})
    flow.run()
    assert flow.searches == []                      # vStream pas interrogé : même genre de lien
    assert flow.played_torrents


def test_torrents_first_follows_the_service_search_before_its_own(monkeypatch):
    flow = _torrent_flow(monkeypatch, pref={'kind': 'torrent', 'group': 'anozu'})
    order = []
    monkeypatch.setattr(player, '_follow_service', lambda *a: order.append('service') or 'ready')
    real = player.find_torrents_quiet
    monkeypatch.setattr(player, 'find_torrents_quiet', lambda *a, **k: order.append('burst') or real(*a, **k))
    flow.run()
    assert order[:2] == ['service', 'burst'] and order.count('service') == 1 and flow.played_torrents


def _failing_torrents(monkeypatch, flow, told):
    def play_torrents(handle, entries, work_info, resume_at=0, state=None):
        flow.played_torrents.append({'entries': entries})
        if told and state is not None:
            state['told'] = True                    # Retour pendant la mise en mémoire
        return False
    monkeypatch.setattr(player, '_play_torrents', play_torrents)
    forgot, searched = [], []
    flow.dropped = []
    monkeypatch.setattr(player, '_drop_tried_torrents',
                        lambda info, tried: flow.dropped.append([e.get('hash') for e in tried]))
    monkeypatch.setattr(player, '_forget_torrent', lambda info, entry: forgot.append(entry.get('hash')))
    monkeypatch.setattr(player, 'play_work', lambda handle, params, **k: searched.append(1))
    return forgot, searched


def test_back_during_the_next_torrent_keeps_it_and_searches_nothing(monkeypatch):
    flow = _torrent_flow(monkeypatch)
    forgot, searched = _failing_torrents(monkeypatch, flow, told=True)
    flow.run()
    assert flow.played_torrents and forgot == [] and searched == [] and flow.dropped == []


def test_a_next_torrent_that_fails_is_forgotten_then_searched(monkeypatch):
    flow = _torrent_flow(monkeypatch)
    forgot, searched = _failing_torrents(monkeypatch, flow, told=False)
    flow.run()
    assert forgot == ['aaa'] and searched == [1]    # (aussi un torrent venu d'une autre box)
    # 2.18.4 : les torrents essayés sont retirés de la liste gardée (la recherche de secours ne
    # les relance pas aussitôt, jusqu'à 5 min chacun) ; Retour, lui, ne retire rien.
    assert flow.dropped and flow.dropped[0][0] == 'aaa'


def test_nothing_at_all_greys_next_and_the_video_goes_on(monkeypatch):
    flow = _torrent_flow(monkeypatch, torrents=[])
    flow.run()
    assert flow.played_torrents == [] and flow.video.stops == 0
    assert flow.home.getProperty('raketa.next.state') == 'none'
    assert flow.notes and 'Aucun lien' in flow.notes[0]


def test_next_pressed_during_a_torrent_episode_no_longer_opens_the_search_screen(monkeypatch):
    flow = _Flow(monkeypatch)
    player.set_next({'url': NEXT_URL, 'name': 'S1E6', 'label': 'S1E6', 'via': 'elementum'}, 'ready')
    calls = []
    monkeypatch.setattr(player, 'play_url', lambda url, **k: calls.append(('behind', k)))
    monkeypatch.setattr(player.xbmc, 'Player', lambda: flow.video)
    player.play_next()
    assert calls == [('behind', {'behind': True, 'auto': False, 'go': False})] and flow.elementum == []


# --- « Changer de source » : liste cherchée pendant la vidéo, choix retenu ------------------------

def test_change_source_searches_while_the_video_plays(monkeypatch):
    flow = _Flow(monkeypatch)
    info = {'play_url': NEXT_URL, 'source': 'http://127.0.0.1:65220/files/ep6.mkv', 'key': NEXT_KEY,
            'torrent': {'hash': 'zzz'}}
    monkeypatch.setattr(player, '_playing_info', lambda: info)
    monkeypatch.setattr(player, 'source_cache', lambda: type('C', (), {'get': lambda self, k, a: None})())
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'elementum_url', lambda work_info: 'plugin://plugin.video.elementum/x')
    seen = {}

    def quiet(work_info, should_stop, progress, wake=True, full=False):
        seen['video_on'] = flow.video.on
        seen['gauge'] = player.kodi.HOME.getProperty(player.PREP)
        return [dict(TORRENT)]
    monkeypatch.setattr(player, 'find_torrents_quiet', quiet)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: flow.video)
    chosen = []

    class _Dialog(object):
        def select(self, heading, labels, preselect=0):
            chosen.append(labels)
            return -1                                # Retour : rien ne change
    monkeypatch.setattr(player.xbmcgui, 'Dialog', _Dialog)
    monkeypatch.setattr(player, 'T', lambda number: base.TEXTS.get(number, '%s' if number == 33322 else str(number)))
    player.change_source()
    assert seen['video_on'] and seen['gauge']        # jauge en haut à droite, vidéo qui continue
    assert flow.searches == []                       # épisode en torrent : pas de recherche vStream
    assert chosen and flow.video.stops == 0
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)


def test_dead_links_of_the_same_site_are_never_moved_up():
    # Site de l'épisode précédent en panne : ses liens morts passaient devant les vivants.
    from raketa import linkpref as lp
    pref = {'kind': 'link', 'site': 'coflix', 'host': 'uqload'}
    cands = [{'site': 'other', 'host': 'x', 'n': 1},
             {'site': 'Coflix', 'host': 'uqload', 'alive': 'dead', 'n': 2},
             {'site': 'Coflix', 'host': 'voe', 'n': 3}]
    assert [c['n'] for c in lp.same_kind_first(cands, pref)] == [3, 1, 2]


def test_a_same_team_torrent_without_seeds_is_not_moved_up():
    from raketa import linkpref as lp
    pref = {'kind': 'torrent', 'group': 'anozu'}
    cands = [{'name': 'Show S01E02 1080p', 'seeds': 50, 'n': 1},
             {'name': '[AnoZu] Show - 02', 'seeds': 1, 'n': 2},
             {'name': '[AnoZu] Show - 02 1080p', 'seeds': 20, 'n': 3}]
    assert [c['n'] for c in lp.same_kind_first(cands, pref, torrent=True)] == [3, 1, 2]


def test_a_torrent_chosen_here_wins_over_another_box_link(monkeypatch):
    # Lien L joué, puis torrent T choisi à la main : la fois suivante, L (encore partagé) revenait.
    from raketa import downloads
    monkeypatch.setattr(downloads, 'local_file', lambda key: None)
    monkeypatch.setattr(player.kodi, 'setting_bool', lambda key, default=False: default)

    class _Store(object):
        def get(self, key):
            return {'last_source': '', 'last_torrent': dict(TORRENT)}
    monkeypatch.setattr(player, 'resume_store', lambda: _Store())
    monkeypatch.setattr(player, '_shared_link', lambda key, pref=None: {'path': 'plugin://plugin.video.vstream/?L',
                                                             'info': {'host': 'voe'}})
    assert player._instant_source(NEXT_KEY) is None
