# -*- coding: utf-8 -*-
"""Tests 2.2 (sans Kodi) : écran de chargement, délai de recherche, petite box, comptes premium.
python3 -m pytest tests"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _cand, _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import crawler, debrid, details, gate, sources  # noqa: E402


# --- Écran de chargement : infos du titre ---------------------------------------------------

def test_meta_line_skips_empty_and_unknown_parts():
    line = details.meta_line('2023', 'Action / Aventure', '128', '7.43', 'FR:12')
    assert line == u'2023  ·  Action / Aventure  ·  2 h 08  ·  ★ 7.4  ·  12'
    assert details.meta_line('0', 'Autre / Inconnu', '', '0', '') == ''
    assert details.duration_text(42) == '42 min'


def test_criteria_line_lists_language_quality_and_premium():
    line = details.criteria_line(('multi', 'vf', 'vostfr', 'vo'), 1080, 0, True, ['Real-Debrid'],
                                 texts={'nocam': 'sans CAM', 'premium': 'Premium : %s'})
    assert line == u'MULTI › VF › VOSTFR  ·  1080p minimum  ·  sans CAM  ·  Premium : Real-Debrid'


def test_listitem_details_are_used_only_for_the_same_title():
    assert details.same_title('Dune', 'Dune')
    assert details.same_title('The Last of Us', 'The Last of Us (2023)')
    assert not details.same_title('Dune', 'Barbie')


# --- Recherche des sources : délai maximum ---------------------------------------------------

class _SlowExplorer(object):
    """Le premier site répond vite avec une bonne source, les autres ne répondent jamais."""

    def __init__(self, work, lister, should_stop):
        self.found = []
        self.should_stop = should_stop

    def explore(self, result, rank):
        if rank == 0:
            self.found.append(_cand('Film 1080p MULTI', order=0, url='https://uqload.io/a'))
            return
        while not self.should_stop():
            time.sleep(0.05)


def test_search_stops_waiting_for_slow_sites_once_a_good_source_exists(monkeypatch):
    monkeypatch.setattr(crawler, 'Explorer', _SlowExplorer)
    monkeypatch.setattr(crawler, 'pick_results', lambda work, items, prefs=None, near=None, aside=None: [{'label': 's%d' % i} for i in range(4)])
    stop = threading.Event()
    begin = time.time()
    ranked, results, _ = crawler.find_sources(crawler.Work('movie', 'Dune'), lambda path: [{}],
                                              sources.Prefs(), should_stop=stop.is_set,
                                              parallel=3, soft_budget=0.3, hard_budget=5, sleep=lambda s: time.sleep(0.05))
    stop.set()                                   # libère les fils lents restés en arrière-plan
    assert time.time() - begin < 3
    assert len(ranked) == 1 and ranked[0]['height'] == 1080


# --- Petite box : pas plus de N appels à vStream en même temps --------------------------------

def test_slot_limits_parallel_vstream_calls(tmp_path):
    first = gate.Slot(str(tmp_path), places=2, wait=0.2, sleep=lambda s: time.sleep(0.01))
    second = gate.Slot(str(tmp_path), places=2, wait=0.2, sleep=lambda s: time.sleep(0.01))
    third = gate.Slot(str(tmp_path), places=2, wait=0.2, sleep=lambda s: time.sleep(0.01))
    assert first.acquire() and second.acquire()
    assert not third.acquire()                   # la 3e rangée attend son tour… puis abandonne
    first.release()
    assert third.acquire()
    second.release()
    third.release()


def test_slot_gives_up_when_the_row_is_no_longer_shown(tmp_path):
    busy = [gate.Slot(str(tmp_path), places=1, wait=5) for _ in range(2)]
    assert busy[0].acquire()
    begin = time.time()
    assert not gate.Slot(str(tmp_path), places=1, wait=5, still_wanted=lambda: False).acquire()
    assert time.time() - begin < 1
    busy[0].release()


# --- Comptes premium ---------------------------------------------------------------------------

class _Memory(object):
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, '')

    def put(self, key, value):
        self.values[key] = value or ''


def test_real_debrid_device_login_stores_tokens(monkeypatch):
    store = _Memory()
    monkeypatch.setattr(debrid, 'settings', store)
    answers = {
        'device/code': (200, {'device_code': 'DEV', 'user_code': 'ABCD', 'interval': 5, 'expires_in': 600,
                              'verification_url': 'https://real-debrid.com/device'}),
        'device/credentials': (200, {'client_id': 'CID', 'client_secret': 'SECRET'}),
        'token': (200, {'access_token': 'ACCESS', 'refresh_token': 'REFRESH', 'expires_in': 3600}),
    }

    def fake_http(method, url, data=None, headers=None, timeout=12):
        for key, answer in answers.items():
            if key in url:
                return answer
        return 404, {}
    monkeypatch.setattr(debrid, 'http', fake_http)
    rd = debrid.RealDebrid()
    state = rd.start()
    assert state['code'] == 'ABCD'
    assert rd.poll(state['state'])
    assert store.get('rd_token') == 'ACCESS' and store.get('rd_refresh') == 'REFRESH'
    assert rd.connected()


def test_unrestrict_uses_only_accounts_supporting_the_host(monkeypatch):
    store = _Memory(rd_token='T', rd_expires=str(time.time() + 3600))
    monkeypatch.setattr(debrid, 'settings', store)
    calls = []

    def fake_http(method, url, data=None, headers=None, timeout=12):
        calls.append(url)
        if 'unrestrict/link' in url:
            return 200, {'download': 'https://direct.example/video.mp4'}
        return 404, {}
    monkeypatch.setattr(debrid, 'http', fake_http)
    monkeypatch.setattr(debrid, '_read_hosts', dict)
    cand = {'host': 'uptobox', 'media_url': 'https://uptobox.com/abc'}
    assert debrid.unrestrict(cand, {'uptobox': ['rd']}) == 'https://direct.example/video.mp4'
    assert debrid.unrestrict(cand, {'1fichier': ['rd']}) is None       # hébergeur non pris en charge
    assert len(calls) == 1


def test_avoided_host_is_kept_and_first_when_a_premium_account_supports_it():
    prefs = sources.Prefs(lang_order=0, min_quality=2, avoid_hosts='uptobox',
                          debrid_names={'uptobox': ['rd']})
    kept, _ = sources.rank([_cand('Film 1080p MULTI', host='uqload', order=0, url='https://uqload.io/x'),
                            _cand('Film 1080p MULTI', host='uptobox', order=1, url='https://uptobox.com/y')],
                           prefs)
    assert [c['host'] for c in kept][0] == 'uptobox' and kept[0]['debrid']
    without = sources.Prefs(lang_order=0, min_quality=2, avoid_hosts='uptobox')
    kept, _ = sources.rank([_cand('Film 1080p MULTI', host='uptobox', order=1, url='https://uptobox.com/y')],
                           without)
    assert kept == []


# --- Qualité adaptative ----------------------------------------------------------------------

def test_three_stalls_in_three_minutes_lower_the_quality():
    from raketa import adaptive
    watch = adaptive.StallWatch(0)
    states = []
    for second in range(0, 120):
        caching = second in (30, 31, 60, 61, 90)               # trois rechargements courts
        states.append(watch.update(caching, second))
    assert 'slow' in states and states.index('slow') == 90


def test_seeking_and_start_up_buffering_do_not_count():
    from raketa import adaptive
    watch = adaptive.StallWatch(0)
    states = [watch.update(True, s) for s in range(0, 10)]      # mise en mémoire du démarrage
    states += [watch.update(s in (40, 41, 42), s, seeked=(s == 40)) for s in range(10, 100)]
    assert 'slow' not in states


def test_long_calm_period_offers_the_original_quality_again():
    from raketa import adaptive
    watch = adaptive.StallWatch(0)
    assert watch.update(False, adaptive.CALM + 1) == 'fast'


def test_lower_choice_keeps_preference_order_and_goes_down():
    from raketa import adaptive
    ranked = [{'path': 'a', 'height': 1080}, {'path': 'b', 'height': 1080}, {'path': 'c', 'height': 720},
              {'path': 'd', 'height': 480}]
    assert adaptive.lower_choice(ranked, 'a')['path'] == 'c'
    assert adaptive.lower_choice(ranked, 'd') is None


# --- Propositions de recherche -----------------------------------------------------------------

def test_tmdb_results_become_movie_and_show_suggestions():
    from raketa import suggest
    data = {'results': [
        {'media_type': 'person', 'name': 'Timothée Chalamet', 'popularity': 99},
        {'media_type': 'movie', 'title': 'Dune', 'release_date': '2021-09-15', 'id': 438631,
         'poster_path': '/d5.jpg', 'popularity': 80},
        {'media_type': 'tv', 'name': 'Dune: Prophecy', 'first_air_date': '2024-11-17', 'id': 90228,
         'poster_path': None, 'popularity': 50},
    ]}
    found = suggest.parse_results(data)
    assert [f['title'] for f in found] == ['Dune', 'Dune: Prophecy']
    assert found[0]['year'] == '2021' and found[0]['poster'].endswith('/w185/d5.jpg')
    assert found[1]['kind'] == 'show' and found[1]['poster'] == ''


def test_search_history_keeps_latest_first_without_duplicates():
    from raketa import suggest
    history = suggest.remember(['dune', 'arcane'], 'Arcane')
    assert history == ['Arcane', 'dune']
    assert suggest.history_matches(history, 'du') == ['dune']
    assert suggest.history_matches(history, '') == history
