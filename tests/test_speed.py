# -*- coding: utf-8 -*-
"""Recherche et lancement plus rapides : hébergeurs appris, source idéale, torrents préparés.
python3 -m pytest tests"""
import os
import sys
import threading
import time

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'plugin.video.raketaflow', 'resources', 'lib'))
from test_player_features import _fake_kodi_modules  # noqa: E402
_fake_kodi_modules()

from raketa import crawler, hoststats, sources  # noqa: E402


def test_hosts_that_keep_failing_are_learned_and_forgiven():
    stats = {}
    for _ in range(4):
        stats = hoststats.update(stats, 'deadhost', False)
    stats = hoststats.update(stats, 'goodhost', True, 4.0)
    stats = hoststats.update(stats, 'goodhost', True, 6.0)
    stats = hoststats.update(stats, 'goodhost', True, 5.0)
    assert hoststats.unreliable(stats, 'deadhost')
    assert not hoststats.unreliable(stats, 'goodhost')
    assert not hoststats.unreliable(stats, 'unknown')
    assert not hoststats.unreliable(hoststats.update({}, 'x', False), 'x')       # un seul échec : on ne juge pas
    # Réparé : quelques réussites suffisent à le remettre devant.
    for _ in range(6):
        stats = hoststats.update(stats, 'deadhost', True, 8.0)
    assert not hoststats.unreliable(stats, 'deadhost')
    # Attente adaptée : ~5 s d'habitude -> 21 s au lieu de 30, jamais moins de 15.
    assert hoststats.wait_for(stats, 'goodhost', 30) == 20       # ~4,7 s d'habitude : 20 s au lieu de 30
    assert hoststats.wait_for(stats, 'unknown', 30) == 30
    assert hoststats.wait_for({'h': {'start': 1.0, 'tries': 5}}, 'h', 30) == 15


def test_size_of_the_host_memory_is_capped():
    stats = {}
    for n in range(hoststats.KEEP + 10):
        stats = hoststats.update(stats, 'h%d' % n, True, 3, now=1000 + n)
    assert len(stats) == hoststats.KEEP
    assert 'h0' not in stats and 'h%d' % (hoststats.KEEP + 9) in stats


def test_unreliable_host_goes_after_others_of_the_same_language():
    prefs = sources.Prefs()
    prefs.host_stats = {'deadhost': {'ok': 0.0, 'fail': 4.0, 'tries': 4}}
    cands = [{'host': 'deadhost', 'lang': 'vf', 'height': 1080, 'order': 0, 'path': 'a'},
             {'host': 'goodhost', 'lang': 'vf', 'height': 720, 'order': 1, 'path': 'b'},
             {'host': 'other', 'lang': 'vostfr', 'height': 1080, 'order': 2, 'path': 'c'}]
    ranked, _ = sources.rank(cands, prefs)
    assert [c['path'] for c in ranked] == ['b', 'a', 'c']      # la langue reste avant tout
    prefs.host_stats = {}
    ranked, _ = sources.rank(cands, prefs)
    assert [c['path'] for c in ranked][0] == 'a'                # sans historique : comme avant


def test_ideal_source():
    prefs = sources.Prefs()          # VF d'abord, 720p minimum
    first = prefs.langs[0]
    assert sources.is_ideal({'lang': first, 'height': 1080, 'host': 'h'}, prefs)
    assert not sources.is_ideal({'lang': first, 'height': 720, 'host': 'h'}, prefs)
    assert not sources.is_ideal({'lang': 'vo', 'height': 1080, 'host': 'h'}, prefs) or first == 'vo'
    assert not sources.is_ideal({'lang': first, 'height': 1080, 'below_min': True}, prefs)
    prefs.host_stats = {'h': {'ok': 0.0, 'fail': 5.0, 'tries': 5}}
    assert not sources.is_ideal({'lang': first, 'height': 1080, 'host': 'h'}, prefs)


def test_search_launches_as_soon_as_an_ideal_source_is_found():
    prefs = sources.Prefs()
    lang = prefs.langs[0].upper()
    hoster = {'site': 'cHosterGui', 'function': 'play'}
    lock = threading.Lock()
    calls = []

    def lister(path):
        with lock:
            calls.append(path)
        if 'globalSearch' in path:
            return [{'label': 'Dune', 'folder': True, 'path': 'plugin://v/?r=%d' % i,
                     'params': {'site': 'site%d' % i}} for i in range(6)]
        if path.endswith('r=0'):
            return [{'label': 'Dune %s 1080p Uqload' % lang, 'folder': False, 'path': 'plugin://h/ideal',
                     'params': hoster}]
        time.sleep(3)                 # les autres sites sont lents
        return []
    work = crawler.Work('movie', 'Dune')
    began = time.time()
    ranked, _, _ = crawler.find_sources(work, lister, prefs, parallel=3, quick_budget=0.3,
                                        soft_budget=30, hard_budget=60)
    assert ranked and ranked[0]['path'] == 'plugin://h/ideal'
    assert time.time() - began < 2.5               # avant : 12 s (ou la fin des sites lents)
