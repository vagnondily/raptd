# -*- coding: utf-8 -*-
"""Tests du choix automatique de source (sans Kodi) : python3 -m pytest tests"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))

from raketa import crawler, sources, textmatch, vstream  # noqa: E402


def test_lang_and_quality_detection():
    assert textmatch.detect_lang('Dune [COLOR skyblue]Uqload[/COLOR] (MULTI)') == 'multi'
    assert textmatch.detect_lang('Dune VOSTFR') == 'vostfr'
    assert textmatch.detect_lang('Dune TrueFrench') == 'vf'
    assert textmatch.detect_lang('Dune') is None
    assert textmatch.detect_quality('Dune 1080p WEB') == (1080, False)
    assert textmatch.detect_quality('Dune HDCAM') == (None, True)
    assert textmatch.detect_quality('Dune [HDLight 720p]') == (720, False)
    assert textmatch.detect_quality('Dune 4K HDR') == (2160, False)
    assert textmatch.detect_quality('Dune TS 720p')[1] is True


def test_season_episode_and_titles():
    assert textmatch.season_episode('Breaking Bad S02E05 VF') == (2, 5)
    assert textmatch.season_episode('Saison 3 - Episode 12') == (3, 12)
    assert textmatch.season_episode('Épisode 7') == (None, 7)
    assert textmatch.title_similarity('Dune : Deuxième partie', 'Dune: Deuxieme Partie (2024) VF') == 1.0
    assert textmatch.title_similarity('Dune', 'Dune 2021 1080p') == 1.0
    assert textmatch.title_similarity('Dune', 'Le Cinquième Élément') == 0.0


def _cand(label, host='uqload', order=0):
    info = sources.analyse(label, {'realHoster': host})
    info['order'] = order
    return info


def test_rank_prefers_language_then_quality_and_blocks_cam():
    prefs = sources.Prefs(lang_order=0, min_quality=2)   # MULTI d'abord, 720p minimum
    cands = [_cand('Film CAM VF', order=0), _cand('Film 480p MULTI', order=1),
             _cand('Film 1080p VF', order=2), _cand('Film 720p MULTI', order=3),
             _cand('Film 1080p MULTI', 'netu', order=4)]
    ranked, dropped = sources.rank(cands, sources.Prefs(lang_order=0, min_quality=2, avoid_hosts='netu'))
    labels = [(c['lang'], c['height']) for c in ranked]
    assert labels == [('multi', 720), ('vf', 1080), ('multi', 480)]
    assert dropped == 2
    # Sans repli : la 480p disparaît.
    ranked, _ = sources.rank(cands, sources.Prefs(min_quality=2, allow_lower=False))
    assert all(not c['below_min'] for c in ranked)
    # Qualité d'abord.
    ranked, _ = sources.rank(cands, sources.Prefs(min_quality=2, quality_first=True, avoid_hosts='netu'))
    assert ranked[0]['height'] == 1080
    assert prefs.langs[0] == 'multi'


def _hoster(label, host, **extra):
    params = dict(site='cHosterGui', function='play', realHoster=host, **extra)
    return {'label': label, 'path': vstream.url(**params), 'folder': False}


def _folder(label, key):
    return {'label': label, 'path': vstream.url(site='fake', function='show', key=key), 'folder': True}


def test_find_sources_for_movie():
    search = vstream.search_url('Dune', vstream.CAT_MOVIES)
    tree = {
        search: [
            {'label': '1. Site A', 'path': vstream.url(site='globalSearch', function='DoNothing'), 'folder': False},
            _folder('Dune (2021)', 'a'),
            _folder('Dune (1984)', 'old'),
            _folder('Le Cinquième Élément', 'x'),
        ],
        _folder('Dune (2021)', 'a')['path']: [_folder('VF', 'a-vf'), _folder('VOSTFR', 'a-vo')],
        _folder('VF', 'a-vf')['path']: [_hoster('Dune [720p]', 'uqload'), _hoster('Dune [1080p]', 'voe')],
        _folder('VOSTFR', 'a-vo')['path']: [_hoster('Dune [1080p]', 'voe')],
    }
    opened = []

    def lister(path):
        opened.append(path)
        return [dict(item) for item in tree.get(path, [])]

    work = crawler.Work('movie', 'Dune', year=2021)
    ranked, results, _ = crawler.find_sources(work, lister, sources.Prefs(lang_order=1), parallel=1)
    assert [r['label'] for r in results] == ['Dune (2021)']
    assert (ranked[0]['lang'], ranked[0]['height'], ranked[0]['host']) == ('vf', 1080, 'voe')
    assert _folder('Dune (1984)', 'old')['path'] not in opened


def test_find_sources_for_episode_skips_other_seasons():
    search = vstream.search_url('Lupin', vstream.CAT_SERIES)
    tree = {
        search: [_folder('Lupin - Saison 1', 's1'), _folder('Lupin - Saison 2', 's2')],
        _folder('Lupin - Saison 2', 's2')['path']: [_folder('Episode 3', 'e3'), _folder('Episode 4', 'e4')],
        _folder('Episode 3', 'e3')['path']: [_hoster('Lupin S02E03 VF 1080p', 'voe')],
        _folder('Episode 4', 'e4')['path']: [_hoster('Lupin S02E04 VF 1080p', 'voe')],
    }

    def lister(path):
        assert path != _folder('Lupin - Saison 1', 's1')['path']
        return [dict(item) for item in tree.get(path, [])]

    work = crawler.Work('episode', 'Lupin', season=2, episode=3)
    ranked, _, _ = crawler.find_sources(work, lister, sources.Prefs(), parallel=1)
    assert len(ranked) == 1 and 'S02E03' in ranked[0]['label']
