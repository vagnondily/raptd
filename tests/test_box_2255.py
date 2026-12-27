# -*- coding: utf-8 -*-
"""La box dans la vraie vie : date fausse après une coupure de courant, Internet qui tombe pendant la nuit, clé USB
retirée, box qui s'endort, anciennes installations, extensions voisines (analyse de la 2.25.4)."""
import datetime
import errno
import json
import os
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
import test_lists_downloads_224 as base  # noqa: E402
from test_lists_downloads_224 import box  # noqa: E402,F401
from raketa import (audiosync, direct, downloads, episodes, iptv, iptvkodi, kodi, network, newepisodes, partners,  # noqa: E402
                    perf, player, recover, service, setup, stall, store, sync, torrents, traktmark)

FIXTURES = (home, settings, box)
DAY = datetime.date
WORK = player.work_from_params


# --- Date fausse -------------------------------------------------------------------------------------

def test_a_date_before_tmdb_s_last_one_is_wrong(monkeypatch):
    monkeypatch.setattr(newepisodes, 'last_day', lambda: DAY(2027, 3, 10))
    assert network.wrong_date(DAY(1970, 1, 1)) and network.wrong_date(DAY(2027, 3, 8))
    assert not network.wrong_date(DAY(2027, 3, 9)) and not network.wrong_date(DAY(2027, 3, 10))
    assert not network.wrong_date(DAY(2028, 1, 1))                  # box longtemps éteinte : rien de faux
    monkeypatch.setattr(newepisodes, 'last_day', lambda: None)      # jamais rien reçu : le jour de la version
    assert network.wrong_date(DAY(2020, 1, 1)) and not network.wrong_date(network.SINCE)


@pytest.fixture
def world(home, monkeypatch):
    state = types.SimpleNamespace(net=True, late=False, reread=[], home=home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(stall, 'online', lambda *a, **k: state.net)
    monkeypatch.setattr(network, 'wrong_date', lambda today=None: state.late)
    from raketa import homerows
    monkeypatch.setattr(homerows, 'reread_empty', lambda: state.reread.append(1))
    return state


def test_a_wrong_date_is_told_as_such_and_rows_come_back(world):
    assert network.check() and network.problem() == ''
    world.late = True
    assert not network.check() and network.problem() == 'date'
    assert not network.came_back() and not world.reread
    world.net = False
    assert not network.check() and network.problem() == '1'         # câble débranché : c'est ça qu'il faut dire
    world.net, world.late = True, False
    assert network.came_back() and world.reread == [1] and network.problem() == ''


def test_a_late_box_does_not_find_every_film_too_new(monkeypatch):
    monkeypatch.setattr(episodes, '_TODAY', {'day': None, 'until': 0.0})
    monkeypatch.setattr(newepisodes, 'today', lambda: DAY(2027, 3, 10))       # (date de TMDB, box en 1970)
    film = {'kind': 'movie', 'released': '2027-03-01'}
    assert not torrents.not_released(film) and torrents.not_released(dict(film, released='2027-04-01'))
    monkeypatch.setattr(episodes, '_TODAY', {'day': None, 'until': 0.0})
    monkeypatch.setattr(newepisodes, 'today', lambda: 1 // 0)                 # fichier illisible : la date de la box
    assert episodes.current_day() == DAY.today()


# --- Téléchargements sans Internet ---------------------------------------------------------------------

def _queue(monkeypatch, tmp_path):
    monkeypatch.setattr(player, 'work_from_params', WORK)
    monkeypatch.setattr(player, 'T', lambda n: base._Text(n))
    monkeypatch.setattr(downloads, 'publish', lambda: False)
    monkeypatch.setattr(kodi, 'setting_int', lambda k, d=0: d)
    monkeypatch.setattr(kodi, 'setting_bool', lambda k, d=False: d)
    monkeypatch.setattr(kodi, 'profile_path', lambda *p: str(tmp_path.joinpath(*p)))
    for name in ('cache', 'meta'):
        (tmp_path / name).mkdir(exist_ok=True)
    (tmp_path / 'downloads').mkdir(exist_ok=True)
    for number in range(1, 5):
        params = {'k': 'episode', 'id': '1396', 't': 'Dark', 's': '1', 'e': str(number)}
        downloads.store().add({'key': WORK(params)[1]['key'], 'title': 'Dark S1E%d' % number, 'kind': 'episode',
                               'params': params})


def test_a_queue_waits_for_internet_instead_of_failing(box, monkeypatch, tmp_path):
    _queue(monkeypatch, tmp_path)
    net, clock, tried = [False], [1000.0], []
    monkeypatch.setattr(stall, 'online', lambda *a, **k: net[0])
    monkeypatch.setattr(network, 'wrong_date', lambda today=None: False)
    monkeypatch.setattr(downloads.time, 'monotonic', lambda: clock[0])

    def ranked(*a, **k):
        tried.append(clock[0])
        return [], ''
    monkeypatch.setattr(player, 'find_ranked', ranked)

    class Monitor(base._Monitor):
        def waitForAbort(self, seconds=0):
            clock[0] += 10
            return base._Monitor.waitForAbort(self, seconds)
    downloads.Worker(Monitor(rounds=12)).run()
    assert {e['state'] for e in downloads.store().all()} == {downloads.QUEUED}
    assert len(tried) == 1                                  # et la box ne cherche pas dans le vide toutes les 10 s
    net[0] = True                                            # Internet revient : la recherche reprend, et là
    downloads.Worker(Monitor(rounds=40)).run()               # « aucune source » est vrai
    assert len(tried) >= 4 and {e['state'] for e in downloads.store().all()} == {downloads.FAILED}


def _rounds(monkeypatch, tmp_path, net, late, rounds):
    """La file de quatre titres, sans aucune source, pendant tant de tours de 10 s : [(heure, titre cherché)]."""
    _queue(monkeypatch, tmp_path)
    clock, tried = [1000.0], []
    monkeypatch.setattr(stall, 'online', lambda *a, **k: net)
    monkeypatch.setattr(network, 'wrong_date', lambda today=None: late)
    monkeypatch.setattr(downloads.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(player, 'find_ranked', lambda work, key, **k: (tried.append((int(clock[0]), key[-1])), ([], ''))[1])

    class Monitor(base._Monitor):
        def waitForAbort(self, seconds=0):
            clock[0] += 10
            return base._Monitor.waitForAbort(self, seconds)
    downloads.Worker(Monitor(rounds=rounds)).run()
    return tried


def test_a_date_that_stays_wrong_does_not_block_the_queue(box, monkeypatch, tmp_path):
    """Heure automatique coupée sur la box : après une attente, chaque titre est essayé et la raison est dite."""
    monkeypatch.setattr(kodi, 'T', lambda n: 'T%d' % n)
    tried = _rounds(monkeypatch, tmp_path, net=True, late=True, rounds=90)
    assert [title for _, title in tried] == ['1', '1', '2', '3', '4']
    assert {(e['state'], e['error']) for e in downloads.store().all()} == {(downloads.FAILED, 'T33566')}


def test_without_internet_each_title_has_its_turn(box, monkeypatch, tmp_path):
    """Nos adresses de vérification sont peut-être refusées par ce réseau : le premier titre ne bloque pas les autres."""
    tried = _rounds(monkeypatch, tmp_path, net=False, late=False, rounds=260)
    assert [title for _, title in tried] == ['1', '1', '2', '3', '4'] and tried[1][0] >= 1000 + downloads.NET_ANYWAY
    assert {e['state'] for e in downloads.store().all()} == {downloads.QUEUED}


def test_without_internet_the_turns_go_on(box, monkeypatch, tmp_path):
    tried = _rounds(monkeypatch, tmp_path, net=False, late=False, rounds=620)
    assert [title for _, title in tried][:9] == ['1', '1', '2', '3', '4', '1', '2', '3', '4']


def test_links_that_all_answer_404_are_a_real_failure(box, monkeypatch, tmp_path):
    """Même si nos adresses de vérification sont refusées par ce réseau : les sites, eux, ont répondu."""
    from urllib.error import HTTPError
    _titles(monkeypatch, 'm1', 'm2')
    monkeypatch.setattr(stall, 'online', lambda *a, **k: False)

    def fetch(self, url, folder, name, source=None):
        raise HTTPError(url, 404, 'Not Found', {}, None)
    monkeypatch.setattr(downloads.Fetcher, 'fetch', fetch)
    downloads.Worker(base._Monitor(rounds=4)).run()
    assert {e['state'] for e in downloads.store().all()} == {downloads.FAILED}


def test_a_download_does_not_swallow_the_return_of_internet(world):
    """Le téléchargement en attente voyait le premier la connexion revenue, et les rangées vides le restaient."""
    world.net = False
    network.check()
    world.net = True
    assert network.check()                                         # un film, un téléchargement, une chaîne
    assert not world.home.getProperty(network.NONET)               # plus de « pas d'Internet » à l'écran
    assert network.came_back() and world.reread == [1]
    assert not network.came_back() and world.reread == [1]         # une seule fois
    assert network.check() and not network.came_back()


def test_the_worker_tries_again_by_itself_when_the_check_is_wrong(monkeypatch):
    """Un réseau peut laisser passer les sites et refuser nos adresses de vérification : 10 min, pas pour toujours."""
    clock = [1000.0]
    monkeypatch.setattr(downloads.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(network, 'check', lambda **k: False)
    worker = downloads.Worker.__new__(downloads.Worker)
    worker.monitor = types.SimpleNamespace(abortRequested=lambda: False)
    worker.net_lost = worker.net_at = 1000.0
    seen = []
    for _ in range(80):
        clock[0] += 10
        seen.append(worker._net_ready())
    assert seen.index(True) * 10 + 10 == downloads.NET_ANYWAY and not worker.net_lost


# --- Dossier de cache des torrents ------------------------------------------------------------------------

@pytest.fixture
def torrent(home, settings, monkeypatch, tmp_path):
    said = []
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(setup, 'T', lambda n: 'T%d' % n)
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': settings.get(key) or default)
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: int(settings.get(key) or default))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: settings.get(key, str(default)).lower() == 'true')
    monkeypatch.setattr(setup.xbmcvfs, 'translatePath', lambda p: p, raising=False)
    return types.SimpleNamespace(settings=settings, said=said, folder=tmp_path,
                                 rules=lambda: setup.elementum_rules()[setup.ELEMENTUM])


def test_torrents_go_to_the_usb_stick_only_while_it_is_there(torrent):
    stick = torrent.folder / 'torrents'
    torrent.settings['torrent_folder'] = str(stick)
    assert torrent.rules()['download_storage'] == '1'                 # clé retirée : la mémoire, et pas d'échec
    stick.mkdir()
    rules = torrent.rules()
    assert rules['download_storage'] == '0' and rules['download_path'] == str(stick) and not list(stick.iterdir())
    assert not torrent.said                                           # (une clé remise plus tard : rien à dire)


@pytest.mark.parametrize('folder', ['smb://192.168.1.10/cache/', 'nfs://192.168.1.10/cache/', '\\\\nas\\cache'])
def test_a_network_folder_is_refused_and_said_once(torrent, folder):
    torrent.settings['torrent_folder'] = folder
    assert torrent.rules()['download_storage'] == '1' and torrent.rules()['download_storage'] == '1'
    assert torrent.said == ['T33557']


def test_the_stick_does_not_fill_up_and_a_choice_made_by_hand_stays(torrent):
    torrent.settings['torrent_folder'] = str(torrent.folder)
    rule = torrent.rules()['keep_downloading']
    assert (rule('1'), rule(''), rule('0'), rule('2')) == ('2', '2', '0', '2')
    torrent.settings['torrent_folder'] = ''
    assert 'keep_downloading' not in torrent.rules()


def test_rules_are_written_before_elementum_starts(home, monkeypatch):
    order, state = [], {'on': False}
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon: True)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon: state['on'])

    def rpc(method, params=None):
        if method == 'Addons.SetAddonEnabled':
            state['on'] = params['enabled']
            order.append('allumé')
    monkeypatch.setattr(kodi, 'jsonrpc', rpc)
    monkeypatch.setattr(setup, 'apply_elementum_rules', lambda: order.append('règles'))
    monkeypatch.setattr(perf, '_daemon_answers', lambda *a: order.append('prêt ?') or True)
    monkeypatch.setattr(perf, '_lg_torrents_ok', lambda: True)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s=0: True,
                                                                       abortRequested=lambda: False))
    perf.elementum_wake()
    assert order == ['allumé', 'règles', 'prêt ?']


# --- Listes Trakt : titre que TMDB n'a plus ------------------------------------------------------------------

def _trakt_row(tmp_path, monkeypatch, answers):
    monkeypatch.setattr(direct, '_GONE', set())
    asked = []

    def get(url, headers=None):
        asked.append(url)
        if 'api.trakt.tv' in url:
            return ([{'type': 'movie', 'movie': {'title': 'Film %d' % n, 'year': 2020, 'ids': {'tmdb': n}}}
                     for n in answers], {})
        number = int(url.split('/movie/')[1].split('?')[0])
        if answers[number] == 404:
            direct._GONE.add(url)                                  # (ce que fait _http_json sur un vrai 404)
        return ({'id': number, 'title': 'Film %d' % number, 'poster_path': '/p.jpg'}, {}) \
            if answers[number] == 200 else None
    conf = direct.Config(api_key='k', trakt_key='t', cache=store.Cache(str(tmp_path)), get=get)
    params = {'site': 'cTrakt', 'function': 'getTrakt', 'siteUrl': 'users/moi/lists/films/items', 'sCat': '1'}
    items, _ = direct._read_trakt(params, conf)
    return conf, items, asked


def test_a_title_removed_from_tmdb_does_not_freeze_the_list(tmp_path, monkeypatch):
    conf, titles, asked = _trakt_row(tmp_path, monkeypatch, {1: 200, 2: 404, 3: 200})
    assert len(titles) == 3 and not conf.incomplete                # liste complète : gardée telle quelle
    conf, titles, asked = _trakt_row(tmp_path, monkeypatch, {1: 200, 2: 404, 3: 200})
    assert not conf.incomplete and not [u for u in asked if '/movie/' in u]      # et la fiche n'est pas redemandée
    assert direct.details(conf, 'movie', '2') == {} and direct.details(conf, 'movie', '1')['id'] == 1


def test_a_tmdb_failure_still_marks_the_list_incomplete(tmp_path, monkeypatch):
    conf, titles, _ = _trakt_row(tmp_path, monkeypatch, {1: 200, 2: 503, 3: 200})
    assert conf.incomplete and len(titles) == 3


def test_a_removed_title_is_asked_again_after_three_days(tmp_path, monkeypatch):
    conf, _, _ = _trakt_row(tmp_path, monkeypatch, {2: 404})
    entry = store._read(conf.cache._path('d:movie:2:fr-FR'), None)
    store._write(conf.cache._path('d:movie:2:fr-FR'), dict(entry, time=entry['time'] - direct.GONE_MAX_AGE - 60))
    conf.get = lambda url, headers=None: ({'id': 2, 'title': 'Revenu'}, {})
    assert direct.details(conf, 'movie', '2')['title'] == 'Revenu'


def test_only_tmdb_itself_says_that_a_title_is_gone(monkeypatch):
    """La page 404 d'une box Internet ou d'un opérateur ne fait pas disparaître un titre pendant trois jours."""
    import io
    import urllib.error
    import zlib
    squeeze = zlib.compressobj(9, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    said = b'{"success":false,"status_code":34,"status_message":"not found"}'
    for body, code, gone in ((said, 404, True), (squeeze.compress(said) + squeeze.flush(), 404, True), (b'[]', 404, False),
                             (b'<html>Bienvenue sur le Wi-Fi</html>', 404, False), (b'', 404, False), (said, 503, False)):
        monkeypatch.setattr(direct, '_GONE', set())

        def answer(*args, **kwargs):
            raise urllib.error.HTTPError('u', code, 'x', {}, io.BytesIO(body))
        monkeypatch.setattr(direct, 'urlopen', answer)
        assert direct._http_json('https://api.themoviedb.org/3/movie/2') is None
        assert bool(direct._GONE) is gone, body


# --- Extension Trakt officielle ------------------------------------------------------------------------------

@pytest.mark.parametrize('account, scrobble, http, sent', [
    ('{"access_token": "x"}', 'true', 'false', False), ('', 'true', 'false', True),
    ('{"access_token": "x"}', 'false', 'false', True), ('{"access_token": "x"}', 'true', 'true', True)])
def test_a_film_is_marked_once_on_trakt(monkeypatch, account, scrobble, http, sent):
    values = {'authorization': account, 'scrobble_movie': scrobble, 'ExcludeHTTP': http}
    monkeypatch.setitem(sys.modules, 'xbmcaddon', types.SimpleNamespace(
        Addon=lambda name: types.SimpleNamespace(getSetting=lambda key: values.get(key, ''))))
    vstream = types.SimpleNamespace(getSetting=lambda key: {'bstoken': 'B'}.get(key, ''))
    film = {'kind': 'movie', 'tmdb': 603}
    assert traktmark._wanted(vstream, film) is sent
    assert traktmark._wanted(vstream, film, replaced=True)      # chaîne ouverte par-dessus : elle n'en saura rien


def test_a_channel_opened_over_a_film_is_not_that_film_on_trakt(monkeypatch, home):
    """L'extension officielle notait le film « vu » avec l'avancement du programme de la chaîne."""
    svc = service.Service.__new__(service.Service)
    svc.guard, svc.dropped, seen = types.SimpleNamespace(), [], []
    svc._drop_replaced = lambda: seen.append(home.get(traktmark.IDS))
    svc._watch_channel_open = lambda *a: None
    monkeypatch.setattr(service.trailer, 'playing', lambda: False)
    channel = [None]
    monkeypatch.setattr(service, '_current_channel', lambda: channel[0])
    traktmark.announce({'kind': 'movie', 'tmdb': 603})
    svc.opening()                                               # le film lui-même s'ouvre : son identifiant reste
    assert json.loads(home[traktmark.IDS]) == {'tmdb': 603} and not seen
    channel[0] = ('1', 'TF1')
    svc.opening()
    assert not home.get(traktmark.IDS) and len(seen) == 1


def test_without_the_official_addon_raketa_marks(monkeypatch):
    def absent(name):
        raise RuntimeError('Unknown addon id')
    monkeypatch.setitem(sys.modules, 'xbmcaddon', types.SimpleNamespace(Addon=absent))
    assert not traktmark._official({'kind': 'movie'})


# --- Anciennes installations ----------------------------------------------------------------------------------

def test_the_subtitle_list_shows_again_on_old_boxes(monkeypatch):
    kept, written = {}, []
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: kept.get(key, default) in (True, 'true'))
    monkeypatch.setattr(kodi, 'set_setting', lambda key, value: kept.__setitem__(key, value))
    monkeypatch.setattr(setup, '_set', lambda key, value: written.append((key, value)))
    assert setup.subtitle_list_once() and not setup.subtitle_list_once()      # une fois : un choix d'après reste
    assert written == [('subtitles.downloadfirst', False)]


def test_old_players_in_tmdb_helper_are_brought_up_to_date(monkeypatch, tmp_path):
    monkeypatch.setattr(kodi, 'has_addon', lambda addon: True)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(partners, '_players_folder', lambda: str(tmp_path))
    assert not partners.refresh_players() and not list(tmp_path.iterdir())    # jamais posés : pas ajoutés
    old = tmp_path / 'raketa_elementum.json'
    old.write_text('{"plugin": "plugin.video.elementum"}')
    (tmp_path / 'raketa_vstream.json').write_text('')
    assert partners.refresh_players() and not partners.refresh_players()
    assert json.loads(old.read_text())['plugin'] == kodi.ADDON_ID
    assert json.loads((tmp_path / 'raketa_vstream.json').read_text())['priority'] == 60


# --- Textes et dates dans la langue de Kodi ----------------------------------------------------------------------

@pytest.mark.parametrize('region, text', [('%m/%d/%Y', '01/03'), ('%d/%m/%Y', '03/01'), ('', '03/01'), ('%Y-%m-%d', '01/03')])
def test_every_date_has_the_same_order(monkeypatch, region, text):
    monkeypatch.setattr(kodi.xbmc, 'getRegion', lambda what: region, raising=False)
    assert kodi.day_month(3, 1) == text
    stamp = datetime.datetime(2027, 1, 3, 18, 10).timestamp()
    assert kodi.day_time(stamp) == text + ' 18:10' and iptvkodi._day('2027-01-03') == text
    assert iptvkodi._day('') == '?' and iptvkodi._day('hier') == 'hier'


def test_reasons_are_not_in_french_on_an_english_box(monkeypatch):
    texts = {33560: 'list cut on the way', 33561: 'list too slow to read', 33562: 'GitHub answered %d',
             33563: 'unreadable', 0: ''}
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(iptvkodi, 'T', lambda n: texts[n])
    monkeypatch.setattr(kodi, 'T', lambda n: texts[n])
    assert iptvkodi._list_error(iptv.ListError('liste incomplète', 'cut')) == 'list cut on the way'
    assert iptvkodi._list_error(iptv.ListError('liste trop lente', 'slow')) == 'list too slow to read'
    assert iptvkodi._list_error(IOError('HTTP Error 404')) == 'HTTP Error 404'
    assert sync._why(sync.SyncError('GitHub a répondu 503', 503)) == 'GitHub answered 503'
    assert sync._why(sync.SyncError('gist non créé')) == 'unreadable'
    assert all(cls.text for cls in (downloads.Unsupported, downloads.SoundApart, downloads.NotVideo))


@pytest.mark.parametrize('mark, text', [('.', '0.25'), (',', '0,25')])
def test_the_sound_shift_uses_the_right_decimal_mark(monkeypatch, mark, text):
    monkeypatch.setattr(audiosync, 'T', lambda n: '%s')
    monkeypatch.setattr(audiosync.netspeed, 'decimal_mark', lambda: mark)
    assert audiosync.describe(250) == text


# --- Box endormie ---------------------------------------------------------------------------------------------

def test_a_sleep_is_not_a_black_screen(monkeypatch, tmp_path):
    import test_update_crash as crash
    svc, home_, seen = crash._skin_service(monkeypatch)
    noted = []
    monkeypatch.setattr(recover, 'note_black', lambda seconds: noted.append(seconds))
    monkeypatch.setattr(recover, 'note_away', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'profile_path', lambda *p: str(tmp_path.joinpath(*p)), raising=False)
    now = 1798000000.0
    for step in range(12):                                         # écran éteint, la box s'endort 30 s après
        if step < 6:
            home_.setProperty(recover.SKIN_BEAT, '1')
        svc._watch_skin(now - 60 + step * 5)
    svc._watch_skin(now + 1800)                                    # réveil pour une alarme, écran toujours éteint
    svc._watch_skin(now + 1805)
    assert not seen['builtin'] and max(noted) < 60                 # ni accueil rechargé, ni « 30 min d'écran noir »


# --- Clés USB : protégée, FAT32, débranchée -----------------------------------------------------------------------

def _titles(monkeypatch, *names):
    cands = [{'path': 'http://h/%s.mp4' % n, 'host': 'uqload', 'height': 720} for n in 'ab']
    asked, cache = [], []
    monkeypatch.setattr(player, 'find_ranked', lambda w, key, **k: (asked.append(key), (list(cands), [], 0, False))[1])
    monkeypatch.setattr(player, 'source_cache',
                        lambda: types.SimpleNamespace(put=lambda k, v: cache.append(k), get=lambda k: None))
    monkeypatch.setattr(downloads, 'resolve', lambda cand: cand['path'])
    monkeypatch.setattr(downloads, 'publish', lambda: False)
    monkeypatch.setattr(stall, 'online', lambda *a, **k: True)
    monkeypatch.setattr(network, 'wrong_date', lambda today=None: False)
    for name in names:
        downloads.store().add({'key': name, 'title': name, 'kind': 'movie', 'params': {'k': 'movie', 'id': '1', 't': name}})
    return asked, cache


def test_a_stick_that_refuses_writing_stops_the_queue_once(box, monkeypatch, tmp_path):
    key = tmp_path / 'usb'
    key.mkdir()
    box.settings['dl_folder'] = str(key)
    asked, cache = _titles(monkeypatch, 'm1', 'm2', 'm3')
    good = [False]
    monkeypatch.setattr(store, 'writable', lambda place: good[0])
    monkeypatch.setattr(downloads, 'REFUSING', 0)

    def fetch(self, url, folder, name, source=None):
        self.received = 5 * 1024 * 1024
        raise OSError(errno.EROFS, 'Read-only file system')
    monkeypatch.setattr(downloads.Fetcher, 'fetch', fetch)
    downloads.Worker(base._Monitor(rounds=12)).run()
    states = dict((e['key'], e['state']) for e in downloads.store().all())
    assert set(states.values()) == {downloads.QUEUED}                    # aucun titre en échec : ils attendent
    assert asked == ['m1'] and not cache and len(box.notes) == 1       # liens gardés, rien dit deux fois
    waiting = downloads.store().get('m1')
    assert str(waiting['error']) and downloads.state_label(waiting).endswith(str(waiting['error']))
    good[0] = True                                                       # clé changée ou réparée : tout repart
    tried = []
    monkeypatch.setattr(downloads.Fetcher, 'fetch',
                        lambda self, url, folder, name, source=None: tried.append(name) or 1 // 0)
    downloads.Worker(base._Monitor(rounds=4)).run()
    assert tried and len(box.notes) == 1


def test_try_again_on_a_refusing_stick_gets_an_answer(box, monkeypatch, tmp_path):
    key = tmp_path / 'usb'
    key.mkdir()
    box.settings['dl_folder'] = str(key)
    _titles(monkeypatch, 'm1')
    monkeypatch.setattr(store, 'writable', lambda place: False)
    worker = downloads.Worker(base._Monitor(rounds=100))
    worker.bad_folder = str(key)
    for wake, said in (('', 1), ('', 1), ('5', 2), ('5', 2)):            # « Réessayer », ou un titre ajouté
        kodi.HOME.setProperty('raketa.dl.wake', wake)
        monkeypatch.setattr(kodi.HOME, 'getProperty', lambda name, wake=wake: wake if name == 'raketa.dl.wake' else '')
        assert not worker._folder_ready(downloads.store().get('m1')) and len(box.notes) == said


@pytest.mark.parametrize('gone', [True, False])
def test_a_stick_pulled_out_while_writing_is_not_a_failure(box, monkeypatch, tmp_path, gone):
    """L'erreur d'écriture arrive quelques secondes avant que le dossier de la clé ne disparaisse."""
    key = tmp_path / 'usb'
    key.mkdir()
    box.settings['dl_folder'] = str(key)
    asked, _ = _titles(monkeypatch, 'm1')

    def fetch(self, url, folder, name, source=None):
        raise OSError(errno.EIO, 'E/S')
    monkeypatch.setattr(downloads.Fetcher, 'fetch', fetch)

    class Monitor(base._Monitor):
        def waitForAbort(self, seconds=0):
            if seconds == 5 and gone:                                    # Android vient de retirer la clé
                key.rename(tmp_path / 'ailleurs')
            return base._Monitor.waitForAbort(self, seconds)
    downloads.Worker(Monitor(rounds=14)).run()
    assert downloads.store().get('m1')['state'] == (downloads.QUEUED if gone else downloads.FAILED)
    assert len(box.notes) == 1 and len(asked) == (1 if gone else 4)      # « rebranche la clé », ou « change de clé »


def test_a_refusing_stick_is_not_blamed_at_once(box, monkeypatch, tmp_path):
    """Android met une quinzaine de secondes à retirer le dossier d'une clé arrachée."""
    key = tmp_path / 'usb'
    key.mkdir()
    box.settings['dl_folder'] = str(key)
    _titles(monkeypatch, 'm1')
    clock = [1000.0]
    monkeypatch.setattr(downloads.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(store, 'writable', lambda place: False)
    worker, job = downloads.Worker(base._Monitor(rounds=100)), downloads.store().get('m1')
    assert worker._refused('m1', str(key)) and not worker._folder_ready(job) and not box.notes
    clock[0] += 13
    assert not worker._folder_ready(job) and not box.notes and not downloads.store().get('m1')['error']
    clock[0] += 10
    assert not worker._folder_ready(job) and len(box.notes) == 1 and downloads.store().get('m1')['error']


@pytest.mark.parametrize('written, states', [
    (5, [downloads.QUEUED] * 6),                                         # chaque essai écrit 5 Mo de plus
    (0, [downloads.QUEUED] * 3 + [downloads.FAILED])])                   # octets reçus, jamais écrits : pas sans fin
def test_a_loose_stick_keeps_the_part_and_the_link(box, monkeypatch, tmp_path, written, states):
    """Elle refuse, puis réécrit 5 s après : même lien, même morceau. Avant, il était jeté pour un autre lien."""
    key = tmp_path / 'usb'
    key.mkdir()
    box.settings['dl_folder'] = str(key)
    _titles(monkeypatch, 'm1')
    urls, seen = [], []

    def fetch(self, url, folder, name, source=None):
        urls.append(url)
        self.received = 9 << 20
        with open(os.path.join(folder, name + '.mp4.part'), 'ab') as handle:
            handle.truncate(handle.tell() + (written << 20))
        raise OSError(errno.EIO, 'E/S')
    monkeypatch.setattr(downloads.Fetcher, 'fetch', fetch)
    worker = downloads.Worker(base._Monitor(rounds=100))
    for _ in states:
        worker.download(downloads.store().get('m1'))
        seen.append(downloads.store().get('m1')['state'])
    assert seen == states and set(urls) == {'http://h/a.mp4'}


def test_no_title_says_the_stick_refuses_once_it_is_fine(box, monkeypatch, tmp_path):
    key = tmp_path / 'usb'
    key.mkdir()
    box.settings['dl_folder'] = str(key)
    _titles(monkeypatch, 'm1', 'm2')
    downloads.store().update('m2', error='T33564')                       # (gardé d'avant un redémarrage)
    good = [True]
    monkeypatch.setattr(store, 'writable', lambda place: good[0])
    worker = downloads.Worker(base._Monitor(rounds=100))
    assert worker._folder_ready(downloads.store().get('m1')) and not downloads.store().get('m2')['error']
    good[0], worker.bad_folder = False, str(key)
    assert not worker._folder_ready(downloads.store().get('m2')) and downloads.store().get('m2')['error']
    good[0] = True
    assert worker._folder_ready(downloads.store().get('m1')) and not downloads.store().get('m2')['error']


def test_the_write_test_reaches_the_stick(monkeypatch, tmp_path):
    assert store.writable(str(tmp_path)) and not os.listdir(str(tmp_path))
    monkeypatch.setattr(store.os, 'fsync', lambda handle: (_ for _ in ()).throw(OSError(errno.EIO, 'E/S')))
    assert not store.writable(str(tmp_path))
    monkeypatch.setattr(store.os, 'fsync', lambda handle: (_ for _ in ()).throw(OSError(errno.EINVAL, 'pas ici')))
    assert store.writable(str(tmp_path))


def test_a_network_error_is_not_a_broken_stick(tmp_path):
    for error in (OSError(errno.ECONNRESET, 'reset'), TimeoutError('timed out'), OSError('sans numéro')):
        assert not downloads._broken_disk(error, str(tmp_path))
    import ssl                                      # une coupure https porte les numéros EPERM (1), EIO (5), ENXIO (6)
    for error in (ssl.SSLError(1, 'bad record mac'), ssl.SSLSyscallError(5, 'EOF'), ssl.SSLZeroReturnError(6, 'closed')):
        assert error.errno in downloads._BROKEN and not downloads._broken_disk(error, str(tmp_path))
    assert downloads._broken_disk(OSError(errno.EIO, 'E/S'), str(tmp_path))
    assert downloads._broken_disk(PermissionError(errno.EACCES, 'refus'), str(tmp_path))
    assert not downloads._broken_disk(OSError(errno.EIO, 'E/S'), str(tmp_path / 'débranchée'))


@pytest.mark.parametrize('path, fat', [
    ('/mnt/fat/films', True), ('/mnt/ext/films', False), ('/storage/1A2B-3C4D/films', True),
    ('/storage/5E6F-7A8B/films', False), ('/storage/emulated/0', False), ('/mnt/fatigue', False)])
def test_fat32_sticks_are_known_before_downloading(tmp_path, path, fat):
    mounts = tmp_path / 'mounts'
    mounts.write_text('/dev/root / ext4 rw 0 0\n/dev/sda1 /mnt/fat vfat rw 0 0\n/dev/sdb1 /mnt/ext ext4 rw 0 0\n'
                      '/dev/fuse /storage fuse rw 0 0\n/dev/block/vold/1 /mnt/media_rw/1A2B-3C4D vfat rw 0 0\n'
                      '/dev/block/vold/2 /mnt/media_rw/5E6F-7A8B exfat rw 0 0\n')
    assert downloads._on_fat(path, str(mounts)) is fat
    assert not downloads._on_fat(path, str(tmp_path / 'absent'))


def test_a_segmented_film_too_big_for_the_stick_stops_early(tmp_path, monkeypatch):
    box_ = downloads.Store(str(tmp_path / 'downloads.json'))
    box_.add({'key': 'f', 'title': 'F', 'state': 'queued'})
    fetcher = downloads.Fetcher(box_, 'f', lambda: False, 720, lambda entry: None)
    fetcher.max_size = 40 * 1000
    read = []
    monkeypatch.setattr(fetcher, '_segment', lambda url, headers: read.append(url) or b'x' * 1000)
    monkeypatch.setattr(downloads.Fetcher, '_room_for', staticmethod(lambda folder, rest=None: None))
    text = '#EXTM3U\n' + ''.join('#EXTINF:4,\n%d.ts\n' % n for n in range(100))
    with pytest.raises(downloads.TooBig):
        fetcher._hls(text, 'http://h/a.m3u8', {}, str(tmp_path), 'F')
    assert len(read) == 5                                            # 5 morceaux sur 100, pas 40
    fetcher.max_size = 200 * 1000
    assert fetcher._hls(text, 'http://h/a.m3u8', {}, str(tmp_path), 'F').endswith('F.ts')


def test_a_film_deleted_while_its_stick_is_away_is_erased_later(box, monkeypatch, tmp_path):
    key, away = tmp_path / 'usb', tmp_path / 'ailleurs'
    key.mkdir()
    film = key / 'Dune.mkv'
    film.write_bytes(b'x')
    box.settings['dl_folder'] = str(key)
    monkeypatch.setattr(downloads, 'publish', lambda: False)
    monkeypatch.setattr(downloads, '_refresh', lambda: None)
    downloads.store().add({'key': 'dune', 'title': 'Dune', 'state': 'done', 'file': str(film), 'size': 1})
    key.rename(away)
    downloads.remove('dune', ask=False)
    assert not downloads.store().all()
    downloads.erase_later()
    away.rename(key)
    assert film.exists()
    downloads.erase_later()
    assert not film.exists() and not downloads._erase_list().all()
    downloads._erase_list().set(str(film), 1)                          # retéléchargé au même endroit : gardé
    film.write_bytes(b'x')
    downloads.store().add({'key': 'dune', 'title': 'Dune', 'state': 'done', 'file': str(film)})
    downloads.erase_later()
    assert film.exists() and not downloads._erase_list().all()
    downloads.store().remove('dune')
    downloads._erase_list().set(str(film), 700)                        # autre fichier du même nom, posé à la main
    downloads.erase_later()
    assert film.exists() and not downloads._erase_list().all()


# --- Sites lents : titre court ---------------------------------------------------------------------------------------

@pytest.mark.parametrize('seconds, found', [(4, 1), (12, 1), (18, 1), (22, 1), (40, 0)])
def test_the_short_title_is_asked_even_when_the_sites_are_slow(monkeypatch, seconds, found):
    from raketa import crawler, sources, vstream
    clock, asked = [0.0], []

    def lister(path):
        params = vstream.params_of(path)
        if 'searchtext' in params or params.get('site') == 'globalSearch':
            clock[0] += seconds
            asked.append(params.get('searchtext'))
        return []
    work = crawler.Work('episode', 'Demon Slayer: Kimetsu no Yaiba', season=1, episode=1, tmdb='85937', anime=True)
    monkeypatch.setattr(work, 'ask', lambda: None)
    crawler.find_sources(work, lister, sources.Preferences() if hasattr(sources, 'Preferences') else None,
                         clock=lambda: clock[0], sleep=lambda s: None)
    assert ('Demon Slayer' in asked) is bool(found) and clock[0] <= 100


# --- Lire quand même avec une date fausse ----------------------------------------------------------------------------

def _certificate(code):
    import ssl
    error = ssl.SSLCertVerificationError('certificate verify failed')
    error.verify_code = code
    return error


@pytest.mark.parametrize('code, options, plays', [(9, '', True), (9, '|Referer=http://a/', True), (10, '', False), (18, '', False)])
def test_a_link_plays_although_the_box_has_an_old_date(monkeypatch, code, options, plays):
    """9 : « pas encore valable » (la box est en retard). Périmé (10) ou inventé (18) : toujours refusé."""
    from raketa import links, relay
    asked = []

    class Conn(object):
        def __init__(self, *args):
            pass

        def request(self, method, path, headers=None):
            pass

        def getresponse(self):
            return types.SimpleNamespace(status=206, read=lambda n: b'\0\0\0\x20ftypisom' + b'\0' * 64,
                                         getheader=lambda name: 'video/mp4' if name == 'Content-Type' else None)

        def close(self):
            pass

    def plug(parts, check):
        asked.append(check)
        if check:
            raise _certificate(code)
    monkeypatch.setattr(links, '_plug', plug)
    monkeypatch.setattr(links.http.client, 'HTTPConnection', Conn)
    state, final, mime = links.look('https://cdn.example.org/film.mp4' + options)
    assert (state == links.OK) is plays and asked == ([True, False] if plays else [True])
    assert (relay.NO_CHECK[1:] in final) is plays and final.count('|') == (1 if plays or options else 0)


def test_a_wrong_date_does_not_stop_the_search(world, monkeypatch):
    said = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(player, 'T', lambda n: 'T%d' % n)
    world.late = True
    assert not network.check() and not player._offline()           # une date peut rester fausse des mois
    player._tell_wrong_date({'title': 'Dune'})
    assert said == ['T33556']
    world.late = False
    player._tell_wrong_date({'title': 'Dune'})
    assert len(said) == 1
    world.net = False
    assert player._offline()


def test_after_a_sleep_the_return_of_the_home_is_still_noted(monkeypatch, tmp_path):
    """« Partie derrière une autre application » restait noté après le retour : un vrai plantage plus tard ne
    comptait plus."""
    import test_update_crash as crash
    svc, home_, seen = crash._skin_service(monkeypatch)
    away = []
    monkeypatch.setattr(recover, 'note_black', lambda *a, **k: None)
    monkeypatch.setattr(recover, 'note_away', lambda gone: away.append(gone))
    now = 1798000000.0
    monkeypatch.setattr(kodi.xbmc, 'getGlobalIdleTime', lambda: 3600, raising=False)
    for step in range(12):
        if step < 3:
            home_.setProperty(recover.SKIN_BEAT, '1')              # l'accueil est là, puis l'écran s'éteint
        svc._watch_skin(now - 120 + step * 10)
    assert away and away[-1] is True
    svc._watch_skin(now + 3600)
    home_.setProperty(recover.SKIN_BEAT, '1')
    svc._watch_skin(now + 3610)
    assert away[-1] is False


# --- Un clic à l'instant où une recherche en arrière-plan se termine ---------------------------------------------------

def test_a_click_is_not_lost_when_a_background_search_ends(monkeypatch):
    """Vu sur une box ralentie : la recherche finie prenait l'écran entre le clic et sa demande de lecture, et le
    titre cliqué s'arrêtait sans un mot."""
    from test_nextprep import _Home
    monkeypatch.setattr(player.kodi, 'HOME', _Home())
    monkeypatch.setitem(player._LAUNCH, 'deciding', None)
    clicked = '%.3f' % time.time()
    player.kodi.HOME.setProperty(player.DECIDING, clicked)
    waits = []

    def sleep(seconds):                                            # le clic décide pendant qu'on attend
        waits.append(seconds)
        if len(waits) == 3:
            player.kodi.HOME.setProperty(player.LAST_REQUEST, '%.3f' % (time.time() + 1))
            player._LAUNCH['deciding'] = clicked
            player._decided()
        return False
    assert player._asked_since(time.time(), sleep=sleep) and len(waits) == 3
    player.kodi.HOME.setProperty(player.LAST_REQUEST, '')                 # « Lire après » : la recherche garde l'écran
    assert not player._asked_since(time.time(), sleep=lambda s: 1 / 0)
    player.kodi.HOME.setProperty(player.DECIDING, '%.3f' % (time.time() - player.DECIDE_MAX - 1))         # clic tué par Kodi
    assert not player._asked_since(time.time(), sleep=lambda s: 1 / 0)


def test_the_question_left_open_is_waited_for(monkeypatch):
    """« Lire après / maintenant » encore ouverte quand la recherche se termine : la réponse compte."""
    from test_nextprep import _Home
    monkeypatch.setattr(player.kodi, 'HOME', _Home())
    began, waits = time.time(), []
    player.kodi.HOME.setProperty(player.ASKING, '1')

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == player.DECIDE_MAX * 10 + 50:                     # réponse au bout de 15 s : « maintenant »
            player.kodi.HOME.setProperty(player.LAST_REQUEST, '%.3f' % (time.time() + 1))
            player.kodi.HOME.setProperty(player.ASKING, '')
        return False
    assert player._asked_since(began, sleep=sleep)
    player.kodi.HOME.setProperty(player.ASKING, '1')
    del waits[:]
    assert not player._asked_since(time.time() + 5, sleep=lambda s: waits.append(s))    # jamais sans fin
    assert len(waits) == player.USER_WAIT * 10


def test_an_old_launch_does_not_clear_the_mark_of_a_newer_click(monkeypatch):
    from test_nextprep import _Home
    monkeypatch.setattr(player.kodi, 'HOME', _Home())
    monkeypatch.setitem(player._LAUNCH, 'deciding', '%.3f' % (time.time() - 5))
    newer = '%.3f' % time.time()
    player.kodi.HOME.setProperty(player.DECIDING, newer)
    player._decided()
    assert player.kodi.HOME.getProperty(player.DECIDING) == newer
    steps = []

    def sleep(seconds):
        steps.append(seconds)
        if len(steps) == 2:
            player.kodi.HOME.setProperty(player.BG_TOKEN, 'stop')         # « Lire maintenant » le nouveau titre
        return False
    player.kodi.HOME.setProperty(player.BG_TOKEN, 'a@1')
    assert player._wait_for_user('a@1', sleep=sleep) is False and len(steps) == 2
