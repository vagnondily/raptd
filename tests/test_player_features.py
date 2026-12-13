# -*- coding: utf-8 -*-
"""Tests du lecteur (sans Kodi) : repli de qualité, sources mortes, épisode suivant,
saut d'intro, rangement IPTV et défilement continu.  python3 -m pytest tests"""
import os
import sys
import types
from urllib.error import HTTPError, URLError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))


class _Stub(types.ModuleType):
    """Module xbmc* factice : tout attribut est un objet appelable qui renvoie du vide."""

    def __init__(self, name='stub'):
        types.ModuleType.__init__(self, name)

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _Stub(name)

    def __call__(self, *args, **kwargs):
        return _Stub()

    def __str__(self):
        return ''

    def __bool__(self):
        return False


def _fake_kodi_modules():
    """Modules xbmc* minimaux pour importer listing.py hors de Kodi."""
    for name in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs', 'xbmcplugin'):
        sys.modules.setdefault(name, _Stub(name))


from raketa import iptvorg, linkcheck, nextup, sources, vstream  # noqa: E402


def _cand(label, host='uqload', order=0, url=''):
    info = sources.analyse(label, {'realHoster': host, 'sMediaUrl': url})
    info['order'] = order
    info['params'] = {'sMediaUrl': url}
    return info


# --- Aucune source ne remplit le critère principal -----------------------------------

def test_no_source_meets_minimum_falls_back_to_lower_quality():
    prefs = sources.Prefs(lang_order=0, min_quality=2)          # 720p minimum
    kept, dropped = sources.rank([_cand('Film 480p VF', order=0), _cand('Film 360p MULTI', order=1),
                                  _cand('Film HDCAM MULTI', order=2)], prefs)
    assert dropped == 1                                          # la CAM reste écartée
    assert len(kept) == 2 and all(c['below_min'] for c in kept)  # repli vers la basse qualité
    assert kept[0]['lang'] == 'multi'                            # la langue préférée d'abord


def test_no_source_meets_minimum_and_fallback_disabled_gives_nothing():
    prefs = sources.Prefs(lang_order=0, min_quality=2, allow_lower=False)
    kept, dropped = sources.rank([_cand('Film 480p VF'), _cand('Film 360p MULTI', order=1)], prefs)
    assert kept == [] and dropped == 2


def test_sources_meeting_minimum_always_come_before_fallbacks():
    prefs = sources.Prefs(lang_order=0, min_quality=2, quality_first=False)
    kept, _ = sources.rank([_cand('Film 480p MULTI', order=0), _cand('Film 1080p VOSTFR', order=1)], prefs)
    assert [c['below_min'] for c in kept] == [False, True]


# --- Toutes les sources échouent ou n'ont pas de média --------------------------------

def test_all_sources_fail_returns_none():
    tried_labels = []
    found, tried = nextup.try_in_order([{'n': 1}, {'n': 2}, {'n': 3}], lambda cand: False,
                                       on_try=lambda i, c: tried_labels.append(c['n']))
    assert found is None and tried == 3 and tried_labels == [1, 2, 3]


def test_sources_without_media_raise_and_are_skipped():
    def attempt(cand):
        if cand['n'] < 3:
            raise ValueError('pas de média')
        return True
    found, tried = nextup.try_in_order([{'n': 1}, {'n': 2}, {'n': 3}], attempt)
    assert found == {'n': 3} and tried == 3


def test_try_in_order_respects_limit_and_cancel():
    found, tried = nextup.try_in_order([{'n': i} for i in range(10)], lambda c: False, max_tries=4)
    assert found is None and tried == 4
    found, tried = nextup.try_in_order([{'n': 1}, {'n': 2}], lambda c: True, cancelled=lambda: True)
    assert found is None and tried == 0
    assert nextup.try_in_order([], lambda c: True) == (None, 0)


# --- Vérification des liens ----------------------------------------------------------

def test_linkcheck_classify():
    assert linkcheck.classify(404, b'') == linkcheck.DEAD
    assert linkcheck.classify(403, b'') == linkcheck.UNKNOWN          # anti-robot : on ne sait pas
    assert linkcheck.classify(200, b'<title>File was deleted</title>') == linkcheck.DEAD
    assert linkcheck.classify(200, '<h1>Vidéo supprimée</h1>'.encode('utf-8')) == linkcheck.DEAD
    assert linkcheck.classify(200, b'<title>Watch Dune</title><video src=x>') == linkcheck.ALIVE
    assert linkcheck.classify(502, b'') == linkcheck.UNKNOWN


class _Response(object):
    def __init__(self, status, body):
        self.status, self.body = status, body

    def read(self, size=-1):
        return self.body

    def getcode(self):
        return self.status

    def close(self):
        pass


def test_linkcheck_check_with_fake_network():
    def opener_ok(request, timeout):
        return _Response(200, b'<title>player</title>')

    def opener_dns(request, timeout):
        raise URLError('[Errno -2] Name or service not known')

    def opener_404(request, timeout):
        raise HTTPError(request.full_url, 404, 'Not Found', {}, None)

    def opener_timeout(request, timeout):
        raise URLError('timed out')

    assert linkcheck.check('https://host/e/1', opener=opener_ok) == linkcheck.ALIVE
    assert linkcheck.check('https://host/e/1', opener=opener_dns) == linkcheck.DEAD
    assert linkcheck.check('https://host/e/1', opener=opener_404) == linkcheck.DEAD
    assert linkcheck.check('https://host/e/1', opener=opener_timeout) == linkcheck.UNKNOWN
    assert linkcheck.check('', opener=opener_ok) == linkcheck.UNKNOWN


def test_dead_links_move_to_the_end():
    cands = [_cand('A 1080p', url='https://dead/1'), _cand('B 720p', url='https://ok/2', order=1),
             _cand('C 720p', url='https://unknown/3', order=2)]
    verdicts = {'https://dead/1': linkcheck.DEAD, 'https://ok/2': linkcheck.ALIVE,
                'https://unknown/3': linkcheck.UNKNOWN}
    linkcheck.check_all(cands, budget=2, checker=lambda url, timeout: verdicts[url])
    ordered, dead = linkcheck.reorder(cands)
    assert dead == 1
    assert [linkcheck.media_url(c) for c in ordered] == ['https://ok/2', 'https://unknown/3', 'https://dead/1']


def test_every_link_dead_keeps_them_as_last_resort():
    cands = [_cand('A', url='https://a'), _cand('B', url='https://b', order=1)]
    linkcheck.check_all(cands, budget=2, checker=lambda url, timeout: linkcheck.DEAD)
    ordered, dead = linkcheck.reorder(cands)
    assert dead == 2 and len(ordered) == 2


# --- Épisode suivant -------------------------------------------------------------------

def test_next_episode_in_season_then_next_season_then_none():
    eps = [{'season': 1, 'episode': n} for n in (1, 2, 3)]
    assert nextup.next_episode(eps, 1, 1)['episode'] == 2
    following = nextup.next_episode(eps, 1, 3, seasons=[1, 2])
    assert following == {'season': 2, 'episode': 1, 'item': None}
    assert nextup.next_episode(eps, 1, 3, seasons=[1]) is None     # bouton « Suivant » grisé
    prev, nxt = nextup.season_neighbours(eps, 1, 2)
    assert prev['episode'] == 1 and nxt['episode'] == 3


# --- Saut d'intro --------------------------------------------------------------------

def test_parse_aniskip_and_active_segment():
    payload = {'found': True, 'results': [
        {'skipType': 'ed', 'interval': {'startTime': 1300.0, 'endTime': 1390.0}},
        {'skipType': 'op', 'interval': {'startTime': 60.5, 'endTime': 150.5}},
        {'skipType': 'op', 'interval': {'startTime': 10, 'endTime': 5}}]}
    segments = nextup.parse_aniskip(payload)
    assert [s['type'] for s in segments] == [nextup.INTRO, nextup.OUTRO]
    assert nextup.active_segment(segments, 61)['type'] == nextup.INTRO
    assert nextup.active_segment(segments, 200) is None
    assert nextup.parse_aniskip({'found': False}) == []


def test_pick_mal_id_prefers_matching_season():
    payload = {'data': [
        {'mal_id': 1, 'title': 'Shingeki no Kyojin', 'title_english': 'Attack on Titan', 'type': 'TV'},
        {'mal_id': 2, 'title': 'Shingeki no Kyojin Season 2', 'title_english': 'Attack on Titan Season 2',
         'type': 'TV'}]}
    assert nextup.pick_mal_id(payload, 'Attack on Titan') == 1
    assert nextup.pick_mal_id(payload, 'Attack on Titan', season=2) == 2
    assert nextup.pick_mal_id(payload, 'Le Cinquième Élément') is None


def test_learned_intro_from_manual_skips():
    window = nextup.learned_intro([{'start': 30, 'end': 115}, {'start': 32, 'end': 117}, {'start': 90}])
    assert window['learned'] and 28 <= window['start'] <= 30 and window['end'] > window['start'] + 30
    assert nextup.learned_intro([]) is None


# --- IPTV rangée comme les listes iptv-org -------------------------------------------

def _channel(name, tvg_id='', group='', source='Liste 1', country=''):
    attrs = {'tvg-id': tvg_id, 'group-title': group}
    if country:
        attrs['tvg-country'] = country
    return {'name': name, 'attrs': attrs, 'source': source}


def test_iptv_organize_puts_madagascar_first_and_numbers_channels():
    chans = [_channel('France 24', 'France24.fr@SD', 'News'), _channel('TVM', 'TVM.mg@SD', 'General'),
             _channel('Eurosport', 'Eurosport.fr', 'Sports'), _channel('Kolo TV', 'KoloTV.mg', 'Entertainment'),
             _channel('TF1', 'TF1.fr', 'General')]
    out = iptvorg.organize(chans, mode='category', favourite_countries=('mg',))
    assert [c['name'] for c in out[:2]] == ['TVM', 'Kolo TV']
    assert out[0]['group'] == out[1]['group'] == 'Madagascar'
    assert [c['number'] for c in out] == [1, 2, 3, 4, 5]
    groups = [c['group'] for c in out[2:]]
    assert groups.index(iptvorg.category_label('general')) < groups.index(iptvorg.category_label('news'))
    by_country = iptvorg.organize(chans, mode='country', favourite_countries=())
    assert len(set(c['group'] for c in by_country)) == 2


def test_iptv_country_categories_and_epg_header():
    assert iptvorg.country_of(_channel('TVM', 'TVM.mg@SD')) == 'mg'
    assert iptvorg.country_of(_channel('X', 'X.fr', country='MG;FR')) == 'mg'
    assert iptvorg.categories_of(_channel('X', group='News;General')) == ['news', 'general']
    assert iptvorg.categories_of(_channel('X', group='Bizarre')) == [iptvorg.OTHER]
    assert iptvorg.header_epg('#EXTM3U x-tvg-url="https://a/epg.xml,https://b/g.xml.gz"\n#EXTINF:-1,A') == \
        ['https://a/epg.xml', 'https://b/g.xml.gz']
    assert iptvorg.header_epg('#EXTINF:-1,A') == []
    assert iptvorg.url('countries', 'mg').endswith('/countries/mg.m3u')


# --- Pages vStream mises bout à bout -------------------------------------------------

def test_vstream_next_page_detection():
    assert vstream.is_next_page('[COLOR teal]Page 2 >[/COLOR]')
    assert vstream.is_next_page('Suite', {'icon': 'special://home/addons/x/next.png'})
    assert not vstream.is_next_page('Dune : Deuxième partie')


def test_fetch_pages_merges_pages_without_duplicates(monkeypatch):
    _fake_kodi_modules()
    from raketa import listing
    pages = {
        'p1': ([{'path': 'a'}, {'path': 'b'}], [], 'p2'),
        'p2': ([{'path': 'b'}, {'path': 'c'}], [], 'p3'),
        'p3': ([{'path': 'd'}], [], None),
    }
    monkeypatch.setattr(listing, 'fetch', lambda path, widget, anime=False, **kw: pages[path])
    entries, _, following = listing.fetch_pages('p1', 2)
    assert [e['path'] for e in entries] == ['a', 'b', 'c'] and following == 'p3'
    entries, _, following = listing.fetch_pages('p1', 10)
    assert [e['path'] for e in entries] == ['a', 'b', 'c', 'd'] and following is None
    pages['p2'] = ([{'path': 'a'}], [], 'p3')          # page qui se répète : on s'arrête
    entries, _, following = listing.fetch_pages('p1', 10)
    assert [e['path'] for e in entries] == ['a', 'b'] and following is None
