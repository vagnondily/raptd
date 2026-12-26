# -*- coding: utf-8 -*-
"""2.22 : français en premier, rangées vides, épisodes pas encore sortis, listes complètes."""
import datetime
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (xbmc.Player factice pour player.py)
del test_sound_and_startup

from raketa import (catalog, crawler, direct, downloads, episodes, homerows, kodi, linkpref, listing, lists,
                    perf, player, setup, sources, titlepage, vstream)  # noqa: E402


class _Home(dict):
    def getProperty(self, name):
        return self.get(name, '')

    def setProperty(self, name, value):
        self[name] = value

    def clearProperty(self, name):
        self.pop(name, None)


@pytest.fixture
def home(monkeypatch):
    fake = _Home()
    monkeypatch.setattr(kodi, 'HOME', fake)
    return fake


@pytest.fixture
def settings(monkeypatch):
    values = {}
    monkeypatch.setattr(kodi, 'setting', lambda key: values.get(key, ''))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False:
                        values[key] == 'true' if key in values else default)
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: int(values[key]) if key in values else default)
    monkeypatch.setattr(kodi, 'set_setting', lambda key, value: values.__setitem__(key, value))
    return values


def _cand(lang, height, order=0, **more):
    return dict({'lang': lang, 'height': height, 'cam': False, 'host': 'uqload', 'order': order,
                 'path': '%s%s%d' % (lang, height, order)}, **more)


FR = dict(lang_order=1, min_quality=2)


# --- Français en premier -------------------------------------------------------------------------

def test_french_sound_comes_before_quality_and_subtitles():
    cands = [_cand('vostfr', 1080), _cand('vo', 2160), _cand('multi', 1080), _cand('vf', 480), _cand('vf', 720),
             _cand('', 1080)]
    ranked, _ = sources.rank(cands, sources.Prefs(**FR))
    # VF, puis MULTI, puis sans langue (site français), puis VF en 480p, et seulement après le sous-titré
    assert [(c['lang'], c['height']) for c in ranked] == [('vf', 720), ('multi', 1080), ('', 1080), ('vf', 480),
                                                          ('vostfr', 1080), ('vo', 2160)]


def test_other_language_orders_are_unchanged():
    cands = [_cand('vf', 480), _cand('vostfr', 1080), _cand('multi', 720)]
    ranked, _ = sources.rank(cands, sources.Prefs(lang_order=0, min_quality=2))
    assert [c['lang'] for c in ranked] == ['multi', 'vostfr', 'vf']
    quality, _ = sources.rank(cands, sources.Prefs(lang_order=1, min_quality=2, quality_first=True))
    assert quality[0]['lang'] == 'vostfr'                    # « La qualité d'abord » choisi : elle gagne


def test_a_french_link_starts_at_once_and_a_multi_one_soon_after():
    prefs = sources.Prefs(**FR)
    ranked = lambda lang: sources.rank([_cand(lang, 1080)], prefs)[0][0]
    assert sources.is_ideal(ranked('vf'), prefs)
    assert not sources.is_ideal(ranked('multi'), prefs) and sources.is_ideal(ranked('multi'), prefs, near=True)
    assert not sources.is_ideal(ranked('vostfr'), prefs, near=True)
    assert not sources.is_ideal(ranked(''), prefs, near=True)


def test_french_sites_are_searched_first():
    def item(label, lang=''):
        return {'label': label, 'folder': True, 'path': label + lang, 'params': {'sLang': lang}}
    work = crawler.Work('movie', 'Dune')
    items = [item('Dune', 'VOSTFR'), item('Dune [VO]'), item('Dune'), item('Dune', 'VF')]
    first = crawler.pick_results(work, items, sources.Prefs(**FR))
    assert [i['path'] for i in first] == ['DuneVF', 'Dune', 'DuneVOSTFR', 'Dune [VO]']
    assert [i['path'] for i in crawler.pick_results(work, items)][0] == 'DuneVOSTFR'     # sans préférence : ordre reçu


def test_four_subtitled_links_do_not_stop_the_search_for_french(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(crawler, 'pick_results', lambda work, items, prefs=None, near=None, aside=None: [{'label': 's%d' % i} for i in range(6)])

    def explore(self, result, rank):
        lang = 'vf' if result['label'] == 's5' else 'vostfr'
        self.found.append(_cand(lang, 1080, rank))
    monkeypatch.setattr(crawler.Explorer, 'explore', explore)
    ranked, _, _ = crawler.find_sources(crawler.Work('movie', 'Dune'), lambda path: [], sources.Prefs(**FR),
                                        parallel=1, clock=lambda: now[0], sleep=lambda s: None)
    assert ranked[0]['lang'] == 'vf'


def test_a_subtitled_episode_does_not_push_the_french_one_back():
    prefs = sources.Prefs(**FR)
    ranked, _ = sources.rank([_cand('vf', 1080, 1, site='b'), _cand('vostfr', 1080, 2, site='a')], prefs)
    pref = {'kind': 'link', 'site': 'a', 'lang': 'vostfr'}
    assert linkpref.same_kind_first(ranked, pref)[0]['lang'] == 'vf'
    assert linkpref.same_kind_first(ranked, dict(pref, chosen=True))[0]['lang'] == 'vostfr'   # choisi à la main


def test_a_multi_link_shared_by_another_box_is_good_enough(monkeypatch):
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: sources.Prefs(**FR))
    assert player._fits_here({'lang': 'multi', 'height': 1080, 'host': 'uqload'})
    assert not player._fits_here({'lang': 'vostfr', 'height': 1080, 'host': 'uqload'})


def test_boxes_on_the_old_default_move_to_french_once(settings):
    settings['lang_order'] = '0'
    assert setup.french_first_once() and settings['lang_order'] == '1'
    settings['lang_order'] = '0'                             # remis à la main sur MULTI : ça reste
    assert not setup.french_first_once() and settings['lang_order'] == '0'


def test_a_subtitle_fan_keeps_his_order(settings):
    settings['lang_order'] = '2'
    assert not setup.french_first_once() and settings['lang_order'] == '2'


def test_kodi_plays_the_french_track_of_a_multi_file(settings, monkeypatch):
    values = {'v': 'mediadefault'}

    def rpc(method, params=None):
        if method == 'Settings.SetSettingValue':
            values['v'] = params['value']
            return True
        return {'value': values['v']}
    monkeypatch.setattr(kodi, 'jsonrpc', rpc)
    settings['lang_order'] = '1'
    assert setup.follow_audio_language() and values['v'] == 'French'
    values['v'] = 'Malagasy'                                 # changé à la main dans Kodi : ça reste
    assert not setup.follow_audio_language() and values['v'] == 'Malagasy'
    settings['lang_order'] = '3'
    setup.follow_audio_language()
    assert values['v'] == 'Malagasy'


# --- Rangées vides de l'accueil ------------------------------------------------------------------

ROW = 'plugin://plugin.video.raketaflow/?a=row&id=%s&w=1'


def test_two_empty_rows_let_the_next_ones_load(home):
    for n, row in enumerate(('a', 'b', 'c', 'd', 'e'), 1):
        home['raketa.r%d.path' % n] = ROW % row
    home['raketa.depth'] = '1'
    homerows.served(ROW % 'a' + '&mk=5', 12)
    homerows.served(ROW % 'b' + '&mk=5', 0)
    assert home['raketa.depth'] == '1'                       # la 3e n'a pas encore répondu
    homerows.served(ROW % 'c' + '&raketa_new=9', 0)
    assert home['raketa.depth'] == '2'                       # la 4e se charge
    homerows.served(ROW % 'd', 0)
    assert home['raketa.depth'] == '3'
    homerows.served(ROW % 'e', 8)
    assert home['raketa.depth'] == '3'
    assert homerows.empty_ids() == ['b', 'c', 'd']


def test_unpublished_personal_rows_count_as_empty(home):
    for n, path in enumerate((ROW % 'a', '@queue', '@foryou', '@saga', ROW % 'z'), 1):
        home['raketa.r%d.path' % n] = path
    homerows.advance()
    assert home['raketa.depth'] == '3'
    home['raketa.depth'], home['raketa.queue.path'] = '1', 'plugin://x/?a=list&n=q'
    homerows.advance()
    assert home['raketa.depth'] == '1'


def test_the_last_rows_do_not_loop(home):
    home['raketa.r1.path'] = ROW % 'a'
    homerows.served(ROW % 'a', 0)
    assert home.get('raketa.depth', '') == ''


def test_rows_that_failed_at_start_come_back(home, monkeypatch):
    row = 'movies_now'
    home['raketa.r1.path'] = ROW % row
    homerows.served(ROW % row, 0)
    from raketa import stall
    monkeypatch.setattr(stall, 'online', lambda *a, **k: True)
    monkeypatch.setattr(listing, 'row_state', lambda path, anime=False: 'missing')
    asked = []
    monkeypatch.setattr(listing, 'fetch', lambda path, *a, **k: (asked.append(path) or [{'a': 1}], [], None))
    perf._REVIVE['next'] = 0
    assert perf.revive_rows(now=1000) == {row}
    assert perf.revive_rows(now=1010) == set() and len(asked) == 1       # au plus toutes les 10 min
    monkeypatch.setattr(listing, 'row_state', lambda path, anime=False: 'fresh')
    assert perf.revive_rows(now=1020) == {row}                           # arrivée entre-temps


# --- Épisodes pas encore sortis --------------------------------------------------------------------

TODAY = datetime.date.today()
SOON = (TODAY + datetime.timedelta(days=9)).isoformat()


def test_coming_day_only_for_the_future():
    assert episodes.coming_day(SOON) == TODAY + datetime.timedelta(days=9)
    assert episodes.coming_day(TODAY.isoformat()) is None
    assert episodes.coming_day('') is None and episodes.coming_day('2020') is None


def _season(monkeypatch, items):
    monkeypatch.setattr(episodes, 'season_items', lambda *a, **k: items)
    monkeypatch.setattr(episodes, 'season_numbers', lambda *a, **k: [1])


INFO = {'kind': 'episode', 'tmdb': '7', 'show': 'Phare', 'season': 1, 'episode': 1}


def test_an_unaired_episode_is_not_the_next_one(monkeypatch):
    item = {'kind': 'episode', 'season': 1, 'episode': 2, 'title': 'Deux'}
    _season(monkeypatch, [dict(item, aired=SOON)])
    assert episodes.next_for(INFO) is None
    _season(monkeypatch, [dict(item, aired='2020-01-01')])
    assert episodes.next_for(INFO)['episode'] == 2


def test_clicking_an_unaired_episode_says_when(monkeypatch):
    said = []
    monkeypatch.setattr(player, '_fail', lambda handle, text: said.append(text))
    monkeypatch.setattr(player, '_gather_details', lambda info: pytest.fail('ne doit pas chercher'))
    monkeypatch.setattr(kodi, 'short_day', lambda day: 'JOUR')
    monkeypatch.setattr(player, 'T', lambda n: 'Sort le %s')
    monkeypatch.setattr(player, 'work_from_params', lambda params: (None, {'title': 'Phare'}))
    player._play_work(1, {'k': 'episode', 'id': '7', 't': 'Phare', 's': '1', 'e': '2', 'air': SOON})
    assert said == ['Sort le JOUR']


def test_the_series_page_does_not_restart_when_tmdb_is_slow():
    saved = {'ep:tmdb7:2:4': {'position': 900, 'total': 900, 'watched': True, 'updated': 5}}

    def unreadable(info, strict=False):
        raise episodes.Unreadable('Phare')
    main, restart = titlepage.play_buttons({'k': 'show', 'id': '7', 't': 'Phare'}, saved, unreadable)
    assert (main['role'], main['season'], main['episode']) == ('resume', 2, 5) and restart['role'] == 'restart'


def test_play_all_skips_a_finished_series(monkeypatch):
    entry = lists.make_entry('show', 'Phare', catalog.plugin_url(a='browse', u='x', n='Phare'), 7, folder=True)
    monkeypatch.setattr(lists, 'last_episode', lambda tmdb: (3, 8, True))
    monkeypatch.setattr(episodes, 'next_for', lambda info, strict=False: None)
    assert lists.next_url(entry) == ''

    def unreadable(info, strict=False):
        raise episodes.Unreadable('Phare')
    monkeypatch.setattr(episodes, 'next_for', unreadable)
    assert 'e=9' in lists.next_url(entry)


def test_a_special_does_not_say_where_we_are(monkeypatch):
    class Store(object):
        def _all(self):
            return {'a': {'kind': 'episode', 'tmdb': '7', 'season': 0, 'episode': 3, 'updated': 9, 'watched': True},
                    'b': {'kind': 'episode', 'tmdb': '7', 'season': 1, 'episode': 2, 'updated': 5, 'watched': True}}
    monkeypatch.setattr(player, 'resume_store', Store)
    assert lists.last_episode('7') == (1, 2, True)


# --- Listes complètes --------------------------------------------------------------------------------

def test_trakt_titles_without_their_sheet_make_the_row_incomplete():
    data = [{'movie': {'title': 'A', 'year': 2020, 'ids': {'tmdb': 1}}},
            {'movie': {'title': 'B', 'year': 2021, 'ids': {'tmdb': 2}}}]

    def get(url, headers=None):
        if 'api.trakt.tv' in url:
            return data, {}
        return ({'id': 1, 'title': 'A', 'poster_path': '/a.jpg'}, {}) if '/movie/1' in url else None
    conf = direct.Config(api_key='k', trakt_key='t', get=get)
    items, _ = direct.read(vstream.url(site='cTrakt', function='getTrakt', siteUrl='movies/trending', sCat='1'), conf)
    assert len(items) == 2 and conf.incomplete


def test_a_waiting_download_does_not_reload_its_row(home, monkeypatch):
    items = [{'key': 'a', 'state': downloads.QUEUED, 'title': 'A'}]

    class Store(object):
        def all(self):
            return items
    monkeypatch.setattr(downloads, 'store', Store)
    from raketa import profiles
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    monkeypatch.setattr(kodi, 'T', lambda n: '%d/%d')
    stamps = iter(range(1, 50))
    monkeypatch.setattr(downloads.time, 'time', lambda: next(stamps))
    downloads.publish()
    first = home['raketa.downloads.path']
    downloads.publish()
    assert home['raketa.downloads.path'] == first
    items[0]['state'] = downloads.PAUSED
    downloads.publish()
    assert home['raketa.downloads.path'] != first


def test_an_episode_not_out_yet_keeps_its_page_open():
    """Le clic dit « Sort le … » : la page ne se ferme pas, et rien ne se lance."""
    folder = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'DialogVideoInfo.xml')
    text = open(folder, encoding='utf-8').read()
    clicks = text[text.index('id="5020"'):text.index('InfoEpisodesPath')]
    assert 'condition="!String.IsEmpty(ListItem.Property(raketa.soon))">RunPlugin(' in clicks
    assert '!ListItem.IsFolder + String.IsEmpty(ListItem.Property(raketa.soon))' in clicks
