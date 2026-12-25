# -*- coding: utf-8 -*-
"""2.24.1 : défauts trouvés par la relecture de la 2.24.0."""
import os
import re
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
from test_stall import _Session, _service  # noqa: E402

from raketa import (crawler, homerows, iptv, platlists, providers, service, sources, stall, store,  # noqa: E402
                    textmatch, torrents, vstream)

FIXTURES = (home, settings)


# --- Un lien qui lâche vers la fin n'est pas la fin ----------------------------------------------------

@pytest.mark.parametrize('position, total, runtime, cut', [
    (6180, 7200, 120, True),             # film de 2 h, lien coupé à 1 h 43 : il repart
    (9300, 13680, 178, True),            # version longue (3 h 48), coupée à 2 h 35
    (7150, 7200, 120, False),            # générique de fin
    (2600, 6000, 45, False)])            # durée très exagérée par l'hébergeur : vraie fin
def test_a_link_dying_near_the_end_is_not_the_end(position, total, runtime, cut):
    assert stall.interrupted(True, False, position, total, False, runtime) is cut


@pytest.mark.parametrize('position, total', [(2580, 3000), (2700, 5880)])
def test_an_episode_ignores_the_typical_length(monkeypatch, position, total):
    session = _Session(position, total)              # épisode : TMDB annonce 50 min pour toute la série
    session.info.update(kind='episode', runtime=50)
    svc = _service(monkeypatch, session)
    svc._run_job = lambda *a, **k: None
    svc.ended(True)
    assert svc.saved == [False] and svc.reconnects    # position gardée, pas « vu », relancé


# --- Boutons ±10 s : changer de sens --------------------------------------------------------------------

def _stepper(monkeypatch):
    svc = _service(monkeypatch, _Session(600, 7200))
    sought, shown = [], [601.2]
    svc.player = types.SimpleNamespace(getTime=lambda: shown[0], getTotalTime=lambda: 7200.0,
                                       seekTime=sought.append)
    svc.freeze.update(True, False, 600.2, service.time.time())
    svc.freeze.update(True, False, 601.2, service.time.time())
    return svc, sought, shown


@pytest.mark.parametrize('first, then', [(-10, 10), (10, -10)])
def test_steps_keep_counting_after_a_change_of_direction(monkeypatch, first, then):
    svc, sought, shown = _stepper(monkeypatch)
    svc.step(first)
    assert sought[-1] == pytest.approx(601.2 + first)
    svc.step(then)                                   # retour à l'endroit de départ, image pas encore repartie
    assert sought[-1] == pytest.approx(601.2)
    shown[0] = 601.9                                 # l'image y est
    svc.step(then)
    assert sought[-1] == pytest.approx(601.9 + then)


def test_kodi_seeking_back_to_the_start_point_forgets_the_old_jump():
    watch, now = stall.FreezeWatch(), 1000.0
    watch.update(True, False, 600.0, now)
    watch.sought(590, now)
    watch.sought(600.5, now + 1)
    assert watch.jumping(now + 1) == 600.5
    watch = stall.FreezeWatch()                      # Kodi qui recale le son sur place : pas un saut
    watch.update(True, False, 600.0, now)
    watch.sought(601, now)
    assert watch.jumping(now) is None


# --- Épisode spécial très court ---------------------------------------------------------------------------

@pytest.mark.parametrize('season, asked', [(0, 0), (1, 1)])
def test_a_short_special_is_not_a_wrong_video(monkeypatch, season, asked):
    svc = _service(monkeypatch, _Session(10, 300))
    session = svc.session
    session.is_episode = True
    session.info.update(kind='episode', season=season, runtime=50, title='x')
    started = []
    monkeypatch.setattr(service.threading, 'Thread',
                        lambda target=None, args=(): types.SimpleNamespace(start=lambda: started.append(target)))
    svc._verify(session)
    assert len(started) == asked


# --- Lien retenu trop lent : une seule fois ------------------------------------------------------------

def test_a_slow_link_is_not_tried_twice_in_a_row():
    text = open(os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib',
                             'raketa', 'player.py'), encoding='utf-8').read()
    assert "play_work(-1, params, resume_at=resume_at, skip_link=instant.get('path'))" in text
    body = text[text.index('def _play_work('):]
    assert body.index('remembered == skip_link') < body.index("set_loading(work_info, T(33345) if shared")


# --- TV ---------------------------------------------------------------------------------------------------

def _tested(name, tvg_id, url='http://a.example/1.m3u8'):
    return {'name': name, 'url': url, 'attrs': {'tvg-id': tvg_id, 'tvg-country': 'MG'},
            'probe': {'ok': True, 'height': 720, 'kind': 'hls'}}


def _live(name, tvg_id, when):
    return {'name': name, 'url': 'plugin://plugin.video.raketaflow/?a=yt_live&id=UC' + 'a' * 22,
            'attrs': {'tvg-id': tvg_id, 'tvg-country': 'MG', 'raketa-live': when}}


@pytest.mark.parametrize('order', [1, -1])
def test_an_official_channel_is_listed_once(order):
    pair = [_tested('MBS (720p)', 'MBS.mg@SD'), _live('MBS TV', 'MBS.mg', 'sometimes')][::order]
    assert [c['name'] for c in iptv.select(pair)] == ['MBS (720p)']        # elle marche ; le direct, à ses heures
    pair = [_tested('Viva', 'VivaMadagascar.mg'), _live('Viva Madagascar', 'VivaMadagascar.mg', 'always')][::order]
    assert [c['name'] for c in iptv.select(pair)] == ['Viva Madagascar']
    dead = dict(_tested('MBS', 'MBS.mg'), probe={'ok': False})
    assert [c['name'] for c in iptv.select([dead, _live('MBS TV', 'MBS.mg', 'sometimes')][::order])] == ['MBS TV']


def test_options_of_a_channel_without_address_do_not_leak():
    text = ('#EXTM3U\n#EXTINF:-1,A\n#EXTVLCOPT:http-referrer=https://a.example/\n#http://dead.example/a.m3u8\n'
            '#EXTINF:-1,B\nhttp://b.example/b.m3u8\n#EXTVLCOPT:http-user-agent=Backup\nhttp://b.example/2.m3u8\n'
            '#EXTINF:-1,C\nhttp://c.example/c.m3u8\n#KODIPROP:x=1\n#EXTINF:-1,D\nhttp://d.example/d.m3u8\n')
    assert [(c['name'], c['extras']) for c in iptv.parse_m3u(text)] == [
        ('B', []), ('C', []), ('D', ['#KODIPROP:x=1'])]                    # (option placée avant #EXTINF : gardée)


# --- Page d'un titre : numéros réservés par Kodi -----------------------------------------------------------

def test_the_title_page_uses_no_button_number_of_kodi():
    page = open(os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'DialogVideoInfo.xml'),
                encoding='utf-8').read()
    ids = set(int(n) for n in re.findall(r'type="(?:button|togglebutton|radiobutton)" id="(\d+)"', page))
    # Kodi : 5 revoir, 6 noter, 7 distribution, 8 lire, 9 reprendre, 10 affiche, 11 bande-annonce, 12 fond…
    assert not ids & {3, 4, 5, 6, 7, 10, 12, 13, 14, 15} and 24 in ids


# --- Recherche des liens : la bonne œuvre ------------------------------------------------------------------

def _folder(label, **params):
    return {'label': label, 'path': 'plugin://x/' + label, 'folder': True, 'params': params}


@pytest.mark.parametrize('title, year, label', [
    ('The Walking Dead : Daryl Dixon', 2023, 'The Walking Dead'), ('NCIS : Los Angeles', 2009, 'NCIS'),
    ('9-1-1 : Lone Star', 2020, '9-1-1')])
def test_the_parent_show_is_not_the_spin_off(title, year, label):
    work = crawler.Work('episode', title, year=year, season=1, episode=1)
    assert not crawler.pick_results(work, [_folder(label), _folder(label + ' - Saison 1')])
    assert crawler.pick_results(work, [_folder(title)])


def test_the_first_film_is_not_the_third():
    work = crawler.Work('movie', 'Avatar : De feu et de cendres', year=2025)
    assert not crawler.pick_results(work, [_folder('Avatar'), _folder('Avatar (2009)', sYear='2009')])
    assert crawler.pick_results(work, [_folder('Avatar (2025)')]) and crawler.pick_results(work, [_folder(work.title)])
    assert crawler.pick_results(crawler.Work('movie', "Rocky III : L'\u0152il du tigre", year=1982), [_folder('Rocky 3')])


def test_a_short_anime_title_is_still_found():
    work = crawler.Work('episode', 'Demon Slayer: Kimetsu no Yaiba', year=2019, season=1, episode=1, anime=True)
    assert crawler.pick_results(work, [_folder('Demon Slayer')])
    assert not crawler.pick_results(work, [_folder('Demon Slayer', sYear='2003')])


def test_an_episode_is_not_the_anime_film():
    work = crawler.Work('movie', 'Naruto', anime=True)
    assert not crawler.pick_results(work, [_folder('Naruto S01E05', sSeason='1', sEpisode='5')])


@pytest.mark.parametrize('near, asked', [(None, ['3', '2']), ({'site': 'animesama', 'lang': 'vostfr'}, ['3']),
                                         ({'site': 'frenchstream', 'lang': 'vf'}, ['3', '2'])])
def test_the_french_dub_is_looked_for_beyond_the_anime_sites(near, asked):
    def link(name, lang):
        params = {'site': 'cHosterGui', 'function': 'play', 'realHoster': 'uqload', 'sLang': lang, 'sMediaUrl': name}
        return {'label': name, 'path': vstream.url(**params), 'folder': False, 'params': params}
    shows = {'3': _folder('Naruto', site='anime_sama', sourceName='Anime Sama'),
             '2': dict(_folder('Naruto', site='french_stream', sourceName='French Stream'), path='plugin://fs')}
    sama = _folder('Naruto S01E05', sourceName='Anime Sama', sSeason='1', sEpisode='5')
    stream = _folder('Naruto S01E05 fs', sourceName='French Stream', sSeason='1', sEpisode='5')
    sama['params'].update(site='anime_sama'), stream['params'].update(site='french_stream')
    seen = []

    def lister(path):
        cat = vstream.params_of(path).get('sCat')
        if cat:
            seen.append(cat)
            return [shows[cat]]
        if path == shows['3']['path']:
            return [sama]
        if path == shows['2']['path']:
            return [stream]
        site = 'Anime Sama' if path == sama['path'] else 'French Stream'
        found = link(*(('sub', 'VOSTFR') if path == sama['path'] else ('dub', 'VF')))
        found['params']['sourceName'] = site
        return [found]
    ranked, _, _ = crawler.find_sources(crawler.Work('episode', 'Naruto', season=1, episode=5, anime=True), lister,
                                        sources.Prefs(lang_order=1), parallel=1, sleep=lambda s: None, near=near)
    assert seen == asked and ranked[0]['label'] == ('dub' if '2' in asked else 'sub')


@pytest.mark.parametrize('wanted, label, good', [
    ('Le Retour du Jedi', 'Star Wars : Episode VI - Le Retour du Jedi', True),
    ('Advent Children', 'Final Fantasy VII : Advent Children', True),
    ('Rocky', 'Rocky II', False), ('Saw', 'Saw III', False), ('Dune', 'Dune 2', False)])
def test_a_saga_name_in_front_is_the_same_film(wanted, label, good):
    for pair in ((wanted, label), (label, wanted)):
        assert (textmatch.title_similarity(*pair, numbers=True) >= crawler.MIN_SIMILARITY) is good


@pytest.mark.parametrize('season, episode, name, good', [
    (3, 1, '[HorribleSubs] Shingeki no Kyojin S3 - 38 [1080p].mkv', True),
    (2, 5, 'Breaking Bad - Saison 2 - 13 \u00e9pisodes - VF', True), (2, 5, 'Naruto Saison 2 - 01 \u00e0 35 VOSTFR', True),
    (2, 5, 'Demon Slayer (Season 2) - 01 to 18 [1080p]', True), (2, 3, 'Dark S02 MULTi 1080p - 5.1 DDP', True),
    (2, 5, 'Demon Slayer S2 - 06 VOSTFR', False), (1, 5, 'Demon Slayer S1 - 26 VOSTFR', False)])
def test_packs_and_absolute_numbers_are_kept(season, episode, name, good):
    show = re.split(r' - | S\d| Saison| \(', name.replace('[HorribleSubs] ', ''))[0]
    found = torrents.analyse({'name': name}, {'kind': 'episode', 'show': show, 'season': season, 'episode': episode})
    assert (found['reason'] != 'episode') is good


def test_links_unlocked_by_vstream_are_not_avoided():
    prefs = sources.Prefs(avoid_hosts='uptobox, 1fichier')
    for name, count in (('realdebrid', 1), ('1fichier', 0)):
        info = sources.analyse('x', {'sHosterIdentifier': name, 'sMediaUrl': 'https://1fichier.com/?abc'})
        assert len(sources.rank([dict(info, path='p', order=0)], prefs)[0]) == count


# --- Listes Trakt d'une plateforme ---------------------------------------------------------------------------

def _infos(*ids):
    return [{'id': i, 'name': 'Netflix %s' % i, 'count': 40} for i in ids]


def test_one_failed_search_keeps_the_known_lists(tmp_path, monkeypatch, home):
    data = store.JsonDict(str(tmp_path / 'p.json'))
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [])
    data.set('netflix', {'time': time.time() - 90000, 'ok': True, 'lists': _infos('1', '2', '3')})
    platlists.lists_of('netflix', data=data)
    platlists.refresh_due(api=lambda *a: None, profile=lambda name: _infos('9'), data=data)
    saved = data.get('netflix')
    assert [i['id'] for i in saved['lists']] == ['9', '1', '2', '3'] and saved['ok'] is False      # redemandé bientôt
    data.set('netflix', dict(saved, time=0, whole=time.time() - 8 * 86400))
    platlists.lists_of('netflix', data=data)
    platlists.refresh_due(api=lambda *a: None, profile=lambda name: _infos('9'), data=data)
    assert [i['id'] for i in data.get('netflix')['lists']] == ['9']         # listes disparues : une semaine au plus


def test_a_slow_trakt_does_not_hold_the_page(tmp_path, monkeypatch, home):
    data = store.JsonDict(str(tmp_path / 'p.json'))
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [])
    monkeypatch.setattr(platlists, 'READ_FOR', 0.2)
    monkeypatch.setattr(platlists._together, '__defaults__', (0.2,))
    begin = time.time()
    found = platlists.lists_of('netflix', data=data, api=lambda *a: time.sleep(3), profile=lambda name: _infos('9'))
    assert [i['id'] for i in found] == ['9'] and time.time() - begin < 2


def test_the_connection_back_asks_trakt_again(tmp_path, monkeypatch, home):
    data = store.JsonDict(str(tmp_path / 'p.json'))
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [])
    monkeypatch.setattr(platlists, '_store', lambda: data)
    assert platlists.lists_of('hulu', api=lambda *a: None, profile=lambda n: None) == []
    homerows.reread_empty()
    assert platlists.lists_of('hulu', api=lambda *a: None, profile=lambda n: [dict(_infos('4')[0], name='Hulu')])


def test_a_full_storage_does_not_break_the_page(tmp_path, monkeypatch, home):
    data = store.JsonDict(str(tmp_path / 'p.json'))
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [])

    def full(*args):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(data, 'set', full)
    assert platlists.lists_of('netflix', data=data, api=lambda *a: None, profile=lambda n: _infos('9'))


def test_followed_profiles_do_not_block_the_service(tmp_path, monkeypatch, home):
    lists = store.JsonDict(str(tmp_path / 'l.json'))
    monkeypatch.setattr(providers, 'trakt_store', lambda: lists)
    for n in range(20):
        lists.set('lists/%d' % n, {'id': str(n), 'name': 'x', 'count': 1, 'path': 'lists/%d' % n})
    lists.set('users/a/lists', {'profile': True, 'name': 'a'})
    asked = []
    providers.refresh_lists(resolve_one=lambda path: asked.append(path) or {'id': '1', 'name': 'x', 'count': 1},
                            resolve_many=lambda path: _infos(*[str(n) for n in range(18)]))
    assert sorted(asked) == ['lists/18', 'lists/19']                       # les autres viennent d'être données
    silent = []
    providers.refresh_lists(resolve_one=lambda path: silent.append(path), resolve_many=lambda path: None)
    assert len(silent) == 2                                                # trois silences : Trakt est en panne
    assert time.time() - lists.get(providers._META)['refreshed'] > providers.REFRESH_EVERY - 3700


def test_the_same_list_opened_twice_still_goes_back_to_its_platform(monkeypatch, home):
    monkeypatch.setattr(providers, 'rows_for', lambda key, name='': ('T', [('a', 'b')]))
    monkeypatch.setattr(providers, '_set_rows', lambda *a, **k: None)
    home.setProperty('raketa.section', 'home')
    for key in ('netflix', 'trakt:lists/20', 'trakt:lists/20'):
        providers.open_page(key)
    assert home.getProperty(providers.PREFIX + 'parent') == 'netflix'


# --- Défauts trouvés dans ces corrections (2.24.2) -----------------------------------------------------------

def test_a_wrong_duration_still_ends_the_episode(monkeypatch):
    session = _Session(2600, 6000)                   # épisode de 45 min, l'hébergeur annonce 1 h 40
    session.info.update(kind='episode', runtime=45)
    svc = _service(monkeypatch, session)
    svc.ended(True)
    assert svc.saved == [True] and not svc.reconnects


def test_deleted_lists_do_not_stop_the_others(tmp_path, monkeypatch, home):
    lists = store.JsonDict(str(tmp_path / 'l.json'))
    monkeypatch.setattr(providers, 'trakt_store', lambda: lists)
    monkeypatch.setattr(providers, '_GONE', set('lists/%d' % n for n in range(4)))
    for n in range(7):
        lists.set('lists/%d' % n, {'id': str(n), 'name': 'old', 'count': 1, 'path': 'lists/%d' % n})
    providers.refresh_lists(resolve_one=lambda path: None if providers.is_gone(path) else
                            {'id': path[6:], 'name': 'new', 'count': 2})
    assert [lists.get('lists/%d' % n)['name'] for n in range(7)] == ['old'] * 4 + ['new'] * 3
    assert time.time() - lists.get(providers._META)['refreshed'] < 60


def test_a_renamed_list_of_a_followed_profile_is_shown(tmp_path, monkeypatch, home):
    lists = store.JsonDict(str(tmp_path / 'l.json'))
    monkeypatch.setattr(providers, 'trakt_store', lambda: lists)
    lists.set('users/a/lists', {'profile': True, 'name': 'a'})
    lists.set('lists/1', {'id': '1', 'name': 'old', 'count': 40, 'path': 'lists/1', 'origin': 'users/a/lists'})
    assert providers.refresh_lists(resolve_one=lambda path: None, resolve_many=lambda path: _infos('1'))
    assert not providers.refresh_lists(resolve_one=lambda path: None, resolve_many=lambda path: _infos('1'))


def test_a_deleted_account_counts_as_an_answer(tmp_path, monkeypatch, home):
    data = store.JsonDict(str(tmp_path / 'p.json'))
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [])
    monkeypatch.setattr(providers, '_GONE', {'users/gagnes/lists/netflix', 'users/streamlists/lists', 'users/gagnes/lists'})
    answer = [{'list': {'name': 'Netflix', 'item_count': 50, 'likes': 1, 'ids': {'trakt': 5}}}]
    platlists.lists_of('netflix', data=data, api=lambda path, t=0: answer if path.startswith('search') else None,
                       profile=lambda n: None)
    assert data.get('netflix')['ok'] is True


@pytest.mark.parametrize('order', [(0, 1, 2), (1, 0, 2), (1, 2, 0)])
def test_two_addresses_and_an_official_live_are_one_channel(order):
    trio = [_live('MBS TV', 'MBS.mg', 'sometimes'), _tested('MBS (720p)', 'MBS.mg@SD'),
            _tested('MBS (576p)', 'MBS.mg@SD', 'http://a.example/2.m3u8')]
    assert len(iptv.select([trio[n] for n in order])) == 1


def test_a_slow_link_goes_to_the_search_not_to_a_shared_torrent():
    text = open(os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib',
                             'raketa', 'player.py'), encoding='utf-8').read()
    assert "if not remembered and not tried and not manual and kodi.setting_bool('autoplay', True):" in text


def _searched(kind, title, year, label, **more):
    """Liens trouvés quand le site n'a que « label », avec un vStream qui exige presque tous les mots."""
    def lister(path):
        q = vstream.params_of(path)
        if q.get('site') == 'globalSearch':
            asked = textmatch.title_words(q['searchtext'])
            hit = len(set(asked) & set(textmatch.title_words(label)))
            return [dict(_folder(label, sourceName='Site', **more), path='p')] if asked and hit >= 0.75 * len(asked) else []
        if path == 'p':
            q = {'site': 'cHosterGui', 'function': 'play', 'realHoster': 'uqload', 'sLang': 'VF', 'sMediaUrl': 'u',
                 'sourceName': 'Site'}
            return [{'label': 'film 1080p', 'path': vstream.url(**q), 'folder': False, 'params': q}]
        return []
    return crawler.find_sources(crawler.Work(kind, title, year=year), lister, sources.Prefs(), parallel=1)[0]


@pytest.mark.parametrize('title, year, label', [
    ('Rogue One : A Star Wars Story', 2016, 'Rogue One'), ('Furiosa : Une saga Mad Max', 2024, 'Furiosa'),
    ('Glass Onion : Une histoire à couteaux tirés', 2022, 'Glass Onion'), ('Dune : Première partie', 2021, 'Dune')])
def test_a_film_listed_without_its_subtitle_is_found(title, year, label):
    assert _searched('movie', title, year, label, sYear=str(year))
    assert not _searched('movie', title, year, label, sYear=str(year - 20))


@pytest.mark.parametrize('title, label, right', [
    ('La Reine Charlotte : Un chapitre Bridgerton', 'La Reine Charlotte', True),
    ('Dahmer - Monstre : L\'histoire de Jeffrey Dahmer', 'Dahmer', True),
    ('Fargo - La série', 'Fargo', True),
    ('The Walking Dead : Daryl Dixon', 'The Walking Dead', False),
    ('Star Wars : Visions', 'Star Wars : The Bad Batch', False)])
def test_only_an_empty_subtitle_may_be_missing(title, label, right):
    work = crawler.Work('episode', title, year=2022, season=1, episode=1)
    assert bool(crawler.pick_results(work, [_folder(label)])) is right


@pytest.mark.parametrize('wanted, label', [('La Mission', 'Rambo II : La Mission'), ('Le Retour', 'Les Visiteurs 2 : Le Retour')])
def test_a_short_title_is_not_a_numbered_film(wanted, label):
    work = crawler.Work('movie', wanted, year=2020)
    assert not crawler.pick_results(work, [_folder(label)])


@pytest.mark.parametrize('end, told, runtime', [(42, 100, 45), (50, 100, 45), (21, 45, 23), (58, 120, 50)])
def test_a_second_stop_at_the_same_place_is_the_real_end(monkeypatch, end, told, runtime):
    now = time.time()
    session = _Session(end * 60, told * 60)
    session.info.update(kind='episode', runtime=runtime)
    svc = _service(monkeypatch, session)
    svc.ended(True)
    assert not any(svc.saved) and svc.cuts.seen                    # 1re fois : peut-être une coupure
    key = session.info.get('key') or session.info.get('title', '')
    assert svc.cuts.real_end(key, end * 60 + 3, told * 60, runtime, now)
    assert not svc.cuts.real_end(key, end * 60 + 3, end * 60 + 90, runtime, now)      # durée normale : coupure
    assert not svc.cuts.real_end(key, 600, told * 60, runtime, now)
    svc.session, svc.saved[:] = session, []
    session.stop.clear()
    svc.ended(True)
    assert svc.saved == [True]
