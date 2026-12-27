# -*- coding: utf-8 -*-
"""La box dans la vraie vie : date fausse après une coupure de courant, Internet qui tombe pendant la nuit, clé USB
retirée, box qui s'endort, anciennes installations, extensions voisines (analyse de la 2.25.4)."""
import datetime
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
import test_lists_downloads_224 as base  # noqa: E402
from test_lists_downloads_224 import box  # noqa: E402,F401
from raketa import (audiosync, direct, downloads, episodes, iptv, iptvkodi, kodi, network, newepisodes, partners,  # noqa: E402
                    perf, player, recover, setup, stall, store, sync, torrents, traktmark)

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
    monkeypatch.setattr(perf, 'elementum_ready', lambda *a, **k: order.append('prêt ?') or True, raising=False)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s=0: True,
                                                                       abortRequested=lambda: False))
    perf.elementum_wake()
    assert order[:2] == ['allumé', 'règles']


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


# --- Extension Trakt officielle ------------------------------------------------------------------------------

@pytest.mark.parametrize('account, scrobble, http, sent', [
    ('{"access_token": "x"}', 'true', 'false', False), ('', 'true', 'false', True),
    ('{"access_token": "x"}', 'false', 'false', True), ('{"access_token": "x"}', 'true', 'true', True)])
def test_a_film_is_marked_once_on_trakt(monkeypatch, account, scrobble, http, sent):
    values = {'authorization': account, 'scrobble_movie': scrobble, 'ExcludeHTTP': http}
    monkeypatch.setitem(sys.modules, 'xbmcaddon', types.SimpleNamespace(
        Addon=lambda name: types.SimpleNamespace(getSetting=lambda key: values.get(key, ''))))
    vstream = types.SimpleNamespace(getSetting=lambda key: {'bstoken': 'B'}.get(key, ''))
    assert traktmark._wanted(vstream, {'kind': 'movie', 'tmdb': 603}) is sent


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
    monkeypatch.setattr(recover, 'note_black', lambda *a, **k: noted.append(1))
    monkeypatch.setattr(recover, 'note_away', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'profile_path', lambda *p: str(tmp_path.joinpath(*p)), raising=False)
    now = 1798000000.0
    for step in range(6):                                          # écran éteint, la box s'endort 25 s après
        svc._watch_skin(now + step * 5)
    svc._watch_skin(now + 1800)                                    # réveil pour une alarme, écran toujours éteint
    svc._watch_skin(now + 1805)
    assert not noted and not seen['builtin']
