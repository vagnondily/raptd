# -*- coding: utf-8 -*-
"""2.25.1 : défauts trouvés à la relecture de la 2.25.0, chacun rejoué ici."""
import errno
import glob
import os
import re
import socket
import sys
import threading
import time
import types
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
from test_launch_225 import guard, silent  # noqa: E402,F401
from test_title_click import SHOW  # noqa: E402

from raketa import (downloads, iptv, iptvkodi, kodi, letgo, linkcheck, links, perf, player,  # noqa: E402
                    problems, recover, relay, store, sync, titlepage, torrents, tvtools)

FIXTURES = (home, settings, guard, silent)
SKIN = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
HASH = 'c' * 40


# --- Vidéo quittée : la suivante n'est jamais touchée -----------------------------------------------

def test_a_video_already_over_is_not_cut_again(guard, home):
    """Souvent chez le même hébergeur, la vidéo suivante échouait, et son bon lien passait pour mort."""
    guard.guard.alive = lambda: False
    guard.guard.obey('drop * 443 1.2.3.4')
    assert not guard.cut and home[letgo.DONE] == '1'
    guard.guard.playing = True                                           # elle s'ouvre encore
    guard.guard.obey('drop * 443 1.2.3.4')
    assert guard.cut == ['443 1.2.3.4']


def test_cutting_stops_when_the_next_video_opens(monkeypatch):
    alive, looks = [True, True, False, False, True], []
    one = letgo.Guard(lambda ident: None, alive=lambda: alive.pop(0) if alive else True)
    monkeypatch.setattr(letgo, 'shut', lambda target: looks.append(1) or 1)
    monkeypatch.setattr(letgo, 'EVERY', 0)
    one._cut('443 1.2.3.4')
    assert len(looks) == 3                    # encore là, puis arrêtée deux fois ; la suivante n'est pas coupée


def test_files_and_databases_are_never_touched(monkeypatch, tmp_path):
    """Dupliquer puis fermer un fichier SQLite de Kodi relâche ses verrous."""
    copied, real = [], os.dup
    monkeypatch.setattr(letgo.os, 'dup', lambda number: copied.append(number) or real(number))
    with open(str(tmp_path / 'Textures13.db'), 'w') as base:
        assert letgo._open_copy(base.fileno()) is None and not copied


# --- Torrents ----------------------------------------------------------------------------------------

def _torrent(uri, name='Dune 2021 | MULTi #1', code=HASH):
    from urllib.parse import urlencode
    return {'name': name, 'hash': code, 'play': 'plugin://plugin.video.elementum/play?'
            + urlencode({'uri': uri, 'tmdb': '438631', 'type': 'movie'})}


def _uri(entry):
    from urllib.parse import parse_qs, urlsplit
    return parse_qs(urlsplit(entry['play']).query)['uri'][0]


def test_a_torrent_file_deleted_by_elementum_is_replaced_by_its_magnet(tmp_path):
    path = tmp_path / (HASH + '.torrent')
    path.write_text('d4:info')
    entry = _torrent(str(path))
    assert torrents.lasting(entry, now=True) is entry                    # encore là : plus rapide
    kept = torrents.lasting(entry)
    assert _uri(kept).startswith('magnet:?xt=urn:btih:' + HASH) and sync._safe_torrent(kept['play'])
    path.unlink()
    assert _uri(torrents.lasting(entry, now=True)) == _uri(kept)
    assert 'tmdb=438631' in kept['play']


@pytest.mark.parametrize('uri, code', [('magnet:?xt=urn:btih:' + HASH, HASH), ('https://yts.test/x', HASH), (HASH, HASH),
                                       ('/temp/x.torrent', ''), ('/temp/x.torrent', 'ABC')])
def test_other_torrents_are_left_alone(uri, code):
    entry = _torrent(uri, code=code)
    assert torrents.lasting(entry) is entry


@pytest.mark.parametrize('idle, stopped, seconds', [
    (lambda at: at - 9.5 if at >= 9.5 else 60, True, 13),                # Retour, juste avant la fermeture
    (lambda at: 60, False, 20),                                          # fermée toute seule : une autre fenêtre suit
])
def test_back_on_the_buffering_window_of_elementum_is_understood(home, monkeypatch, idle, stopped, seconds):
    clock, at = {'now': 100.0}, lambda: clock['now'] - 100
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(
        abortRequested=lambda: False, waitForAbort=lambda s: clock.update(now=clock['now'] + s) or False))
    monkeypatch.setattr(player, 'time', types.SimpleNamespace(time=lambda: clock['now']))
    for name, answer in (('loading_beat', None), ('hold_remote', None), ('_still_mine', True), ('back_pressed', False)):
        monkeypatch.setattr(player, name, lambda *a, answer=answer: answer)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond:
                        'okdialog) + ' not in cond and 'progressdialog' in cond and 2 <= at() < 10, raising=False)
    monkeypatch.setattr(player.xbmc, 'getGlobalIdleTime', lambda: idle(at()), raising=False)
    watcher = types.SimpleNamespace(started=False, error=False, is_running=lambda: False)
    outcome = {}
    assert not player._wait_for_torrent(watcher, outcome=outcome)
    assert bool(outcome.get('stopped')) is stopped and at() < seconds


# --- Téléchargements ---------------------------------------------------------------------------------

def _names(cands):
    return [c['host'] for c in cands]


def test_french_first_for_downloads_too():
    ranked = [{'host': 'VF 1080', 'lang': 'vf', 'height': 1080}, {'host': 'MULTI 720', 'lang': 'multi', 'height': 720},
              {'host': 'VOSTFR 720', 'lang': 'vostfr', 'height': 720}]
    assert _names(downloads.order(ranked, 720)) == ['MULTI 720', 'VF 1080', 'VOSTFR 720']
    assert _names(downloads.order(ranked, 720, quality_first=True)) == ['MULTI 720', 'VOSTFR 720', 'VF 1080']


def test_dead_links_and_doubtful_titles_are_tried_last():
    ranked = [{'host': 'mort', 'height': 720, 'alive': linkcheck.DEAD}, {'host': 'autre film ?', 'height': 480, 'unsure': True},
              {'host': 'sûr 1080', 'height': 1080}]
    assert _names(downloads.order(ranked, 720)) == ['sûr 1080', 'autre film ?', 'mort']


def test_a_downloaded_film_plays_under_another_year(monkeypatch, tmp_path):
    path = tmp_path / 'Dune.mkv'
    path.write_bytes(b'x' * 200)
    items = [{'key': 'movie:tmdb438631:2021', 'state': downloads.DONE, 'file': str(path)}]
    monkeypatch.setattr(downloads, 'store', lambda: types.SimpleNamespace(all=lambda: items))
    monkeypatch.setattr(downloads, 'smallest', lambda entry: 100)
    monkeypatch.setattr(player, 'bad_sources', lambda key: set())
    assert downloads.local_file('movie:tmdb438631:2022') == str(path)
    assert not downloads.local_file('movie:tmdb4386:2021') and not downloads.local_file('movie:dune:2021')
    monkeypatch.setattr(player, 'bad_sources', lambda key: {str(path)})
    assert not downloads.local_file('movie:tmdb438631:2022')             # « Mauvaise source » : elle le reste


def test_a_downloaded_title_does_not_need_vstream(home, settings, monkeypatch):
    done, refused = [], []
    monkeypatch.setattr(player, 'work_from_params', lambda params: (types.SimpleNamespace(title='Film'),
                                                                    {'key': 'movie:1', 'title': 'Film', 'kind': 'movie'}))
    for name in ('_gather_details', '_complete_details', '_find_imdb', 'set_loading', 'clear_loading'):
        monkeypatch.setattr(player, name, lambda *a, **k: None, raising=False)
    monkeypatch.setattr(player, 'start_position', lambda *a, **k: 0)
    monkeypatch.setattr(player, 'bad_sources', lambda key: set())
    monkeypatch.setattr(player, '_while_searching', lambda *a: True, raising=False)
    monkeypatch.setattr(kodi, 'has_addon', lambda ident: False)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, '_fail', lambda handle, text: refused.append(text))
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, *a, **k: done.append(cands[0]['path']) or True)
    monkeypatch.setattr(downloads, 'local_file', lambda key: '/sdcard/Film.mkv')
    player._play_work(-1, {'a': 'play'})
    assert done == ['/sdcard/Film.mkv'] and not refused
    monkeypatch.setattr(downloads, 'local_file', lambda key: '')
    player._play_work(-1, {'a': 'play'})
    assert len(refused) == 1 and len(done) == 1


# --- Ménage ------------------------------------------------------------------------------------------

def test_the_folders_of_elementum_survive_the_weekly_cleaning(monkeypatch, tmp_path):
    old = time.time() - 60 * 86400
    for name in ('elementum', 'elementum_library/Movies', 'elementum_torrents', 'autre'):
        (tmp_path / name).mkdir(parents=True)
    for name in ('elementum/vieux.torrent', 'elementum/neuf.torrent', 'elementum_library/Movies/Dune.strm', 'autre/x.tmp'):
        (tmp_path / name).write_text('x')
        if 'neuf' not in name:
            os.utime(str(tmp_path / name), (old, old))
    monkeypatch.setattr(kodi, 'translate', lambda path: str(tmp_path) if 'temp' in path else path, raising=False)
    monkeypatch.setattr(recover, '_temp_folder', lambda: str(tmp_path), raising=False)
    import inspect
    names = list(inspect.signature(recover.clear_temp).parameters)
    recover.clear_temp(**({'folder': str(tmp_path)} if 'folder' in names else {}))
    left = sorted(os.path.relpath(os.path.join(root, one), str(tmp_path))
                  for root, dirs, files in os.walk(str(tmp_path)) for one in dirs + files)
    assert left == ['elementum', 'elementum/neuf.torrent', 'elementum_library', 'elementum_library/Movies',
                    'elementum_library/Movies/Dune.strm', 'elementum_torrents']


def test_old_link_lists_go_and_the_rest_stays(tmp_path):
    now = time.time()
    files = {'vieille.json': ('{"time": 1, "data": {"ranked": []}}', 3), 'jour.json': ('{"time": 1, "data": {"ranked": []}}', 1),
             'genre.json': ('{"time": 1, "data": {"lang": "vf"}}', 100), 'perdu.json': ('{"time": 1, "data": {}}', 130),
             'hosts.json': ('{}', 300)}
    for name, (text, days) in files.items():
        (tmp_path / name).write_text(text)
        os.utime(str(tmp_path / name), (now - days * 86400,) * 2)
    folder = str(tmp_path)
    perf._remove_old_files(folder, 120 * 86400, ('.json',), keep=('hosts.json',))
    perf._remove_old_files(folder, 2 * 86400, ('.json',), only=b'"ranked"')
    assert sorted(os.listdir(folder)) == ['genre.json', 'hosts.json', 'jour.json']


def test_emptying_the_cache_keeps_bad_sources(tmp_path):
    cache = store.Cache(str(tmp_path))
    cache.put('liens', {'ranked': []})
    cache.put('bad:movie:1', ['x'])
    assert cache.clear(only='"ranked"') == 1 and cache.get('bad:movie:1', 86400) == ['x']


def test_a_full_box_is_said_as_such(monkeypatch):
    from raketa import listing
    told = []
    monkeypatch.setattr(listing, 'box_full', lambda error, always=False: told.append(always))
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: told.append(a))
    monkeypatch.setattr(problems, 'record', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    try:
        raise OSError(errno.ENOSPC, 'No space left on device')
    except OSError:
        problems.report('play', {'t': 'Dune'}, -1)
    assert told == [True]


# --- Page d'une série à jour ---------------------------------------------------------------------------

def test_a_show_up_to_date_opens_where_you_are():
    saved = {'ep:tmdb2011:5:3': {'position': 900, 'total': 900, 'watched': True, 'updated': 5}}
    buttons = titlepage.play_buttons(SHOW, saved, lambda info, strict=False: None)
    assert [b['role'] for b in buttons] == ['restart'] and buttons[0]['season'] == 1      # « Recommencer »
    assert titlepage.open_at(buttons) == {'season': 5, 'seasonpos': 4, 'epos': 2}


# --- Adresses muettes (IPv6 annoncé, mais perdu) ---------------------------------------------------------

def test_a_silent_family_of_addresses_is_paid_once(home, silent, monkeypatch):
    tries, real = [], socket.socket

    class _Mute(object):
        def __init__(self, *a):
            self.wait = None

        def settimeout(self, seconds):
            self.wait = seconds

        def connect(self, address):
            tries.append(address[0])
            raise socket.timeout('timed out')

        def close(self):
            pass
    fake = types.SimpleNamespace(**{name: getattr(socket, name) for name in dir(socket)})
    fake.socket = lambda family, *rest: _Mute() if family == socket.AF_INET6 else real(family, *rest)
    monkeypatch.setattr(links, 'socket', fake)
    rows = [(socket.AF_INET6, 1, 6, '', ('2606::%d' % n, silent.port, 0, 0)) for n in (1, 2)]
    rows.append((socket.AF_INET, 1, 6, '', ('127.0.0.1', silent.port)))
    monkeypatch.setattr(relay, '_SILENT', {})
    monkeypatch.setattr(relay, 'socket', types.SimpleNamespace(**dict(vars(fake), getaddrinfo=lambda *a, **k: list(rows))))
    parts = links.urlsplit('http://host.test:%d/v.mp4' % silent.port)
    links._plug(parts, True).close()
    assert tries == ['2606::1']                                          # la deuxième n'est même pas essayée
    links._keep_silent()
    monkeypatch.setattr(relay, '_SILENT', {})                            # clic suivant : un programme neuf
    links._recall_silent()
    links._plug(parts, True).close()
    assert tries == ['2606::1']


# --- TV ------------------------------------------------------------------------------------------------

def _panel(count, allowed, refuse=lambda url: False, late=0):
    """Chaînes d'un abonnement qui n'accepte que `allowed` connexions à la fois."""
    busy, lock = [], threading.Lock()                 # fin de chaque connexion comptée par le serveur

    def test(channel, timeout):
        test.asked.append(channel['url'])
        no = refuse(channel['url'])
        with lock:
            now = time.time()
            busy[:] = [end for end in busy if end > now]
            no = no or len(busy) >= allowed
            if not no:
                busy.append(float('inf'))
            test.crowd.append(len(busy))
        time.sleep(0.004)                              # un refus aussi demande un aller-retour
        if no:
            return {'ok': False, 'error': '403'}
        with lock:
            busy.remove(float('inf'))
            busy.append(time.time() + late)
        return {'ok': True, 'height': 720}
    test.asked, test.crowd = [], []
    return [{'name': 'Chaîne %d' % n, 'url': 'http://panel.test/%d|User-Agent=x' % n} for n in range(count)], test


@pytest.mark.parametrize('allowed, late', [(1, 0), (2, 0), (1, 0.02), (2, 0.02)])
def test_an_account_with_one_connection_keeps_all_its_channels(monkeypatch, allowed, late):
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', 0.03)     # (place rendue un peu après la fin, comme les vrais serveurs)
    channels, test = _panel(40, allowed, late=late)
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(min(s, 0.002)))
    assert [c['name'] for c in channels if not c['probe']['ok']] == []
    assert not any(key.startswith('_') for c in channels for key in c)


@pytest.mark.parametrize('always', [True, False])
def test_one_refused_channel_does_not_slow_the_others(monkeypatch, always):
    """Une chaîne interdite, ou un raté passager : le serveur est de nouveau testé à plusieurs juste après."""
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', 0.01)
    bad = 'http://panel.test/5|User-Agent=x'
    channels, test = _panel(120, 9, refuse=lambda url: url == bad and (always or test.asked.count(bad) < 2))
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(min(s, 0.002)))
    assert [c['url'] for c in channels if not c['probe']['ok']] == ([bad] if always else [])
    assert sum(one >= 3 for one in test.crowd[20:]) > 60


def test_a_forbidden_channel_after_two_passing_refusals_does_not_slow_the_rest(monkeypatch):
    """Deux ratés passagers, puis une chaîne vraiment interdite : tout le reste de la liste passait une à une."""
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', 0.01)
    once, never = ['http://panel.test/%d|User-Agent=x' % n for n in (40, 80)], 'http://panel.test/120|User-Agent=x'
    channels, test = _panel(300, 9, refuse=lambda url: url == never or url in once and test.asked.count(url) < 2)
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(min(s, 0.002)))
    assert [c['url'] for c in channels if not c['probe']['ok']] == [never]
    assert sum(one >= 3 for one in test.crowd[140:]) > 100


def test_a_connection_kept_a_little_longer_does_not_cost_good_channels(monkeypatch):
    """Une seule connexion, rendue après plus d'une pause, et trois chaînes interdites : une bonne sur deux perdue."""
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', 0.05)
    bad = ['http://panel.test/%d|User-Agent=x' % n for n in (3, 6, 9)]
    channels, test = _panel(22, 1, refuse=lambda url: url in bad, late=0.07)
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(min(s, 0.002)))
    assert [c['url'] for c in channels if not c['probe']['ok']] == bad


def test_a_badly_written_address_does_not_stop_the_scan():
    """« http://[IP]:8080/… » faisait échouer la lecture de l'adresse, et toute l'analyse s'arrêtait là."""
    channels, test = _panel(12, 9)
    for place, url in ((0, 'http://[SERVEUR]:8080/live/1.m3u8'), (6, 'http://[::1/x'), (9, 'pas une adresse'), (11, '')):
        channels.insert(place, {'name': 'mal écrite', 'url': url})
    iptv.probe_all(channels, workers=3, test=test, sleep=lambda s: time.sleep(min(s, 0.002)))
    assert len(channels) == 16 and all('probe' in c for c in channels)


def test_a_server_that_refuses_everybody_does_not_slow_the_scan(monkeypatch):
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', 0.01)
    asked = []
    channels, test = _panel(60, 9, refuse=lambda url: asked.append(url) or True)
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(min(s, 0.002)))
    assert all(c['probe'] == {'ok': False, 'error': '403'} for c in channels)
    assert len(asked) <= 60 + (6 + 3) * iptv.SURE_REFUSALS      # (les six en cours, et trois essais seule)


def test_a_channel_that_does_not_exist_is_not_tested_again():
    asked = []
    channels = [{'name': str(n), 'url': 'http://panel.test/%d' % n} for n in range(12)]
    iptv.probe_all(channels, workers=6, test=lambda c, t: asked.append(c['url']) or {'ok': False, 'error': '404'})
    assert len(asked) == 12


def test_a_list_survives_when_the_account_is_used_on_another_screen(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    own = [{'name': 'A', 'url': 'http://p/a', 'probe': {'ok': True, 'height': 720}}]
    for turn, kept in enumerate((True, True, False)):
        channels = [{'name': 'A', 'url': 'http://p/a', 'probe': {'ok': False, 'error': '403'}}]
        iptvkodi.spare_failures(channels, own, lambda c: False)
        assert channels[0]['probe']['ok'] is kept, turn
        own = [dict(channels[0])]


@pytest.mark.parametrize('data', ['Télé Réunion\nMédi1'.encode('cp1252'), 'Télé Réunion\nMédi1'.encode('utf-8-sig'),
                                  'Télé Réunion\n'.encode('utf-8') + 'Médi1'.encode('cp1252')])
def test_lists_saved_on_windows_keep_their_accents(monkeypatch, data):
    monkeypatch.setattr(iptv, 'fetch', lambda *a, **k: (data, '', '', 0.1))
    assert iptv.load_playlist('http://liste') == 'Télé Réunion\nMédi1'


def test_the_country_known_from_the_group_is_written(monkeypatch):
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': 'mg')
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: 0)
    monkeypatch.setattr(iptvkodi.xbmc, 'getLanguage', lambda *a: 'fr', raising=False)
    monkeypatch.setattr(iptvkodi.xbmc, 'ISO_639_1', 0, raising=False)
    channels = [{'name': 'Sport Un', 'url': 'http://p/1', 'attrs': {'group-title': 'France'}},
                {'name': 'Sans rien', 'url': 'http://p/2', 'attrs': {'group-title': 'SPORT'}}]
    out = {c['name']: c['attrs'].get('tvg-country') for c in iptvkodi.arrange(channels)}
    assert out == {'Sport Un': 'FR', 'Sans rien': None}


def test_the_channels_hidden_for_lack_of_a_country_are_counted(monkeypatch):
    text = ('#EXTM3U\n#EXTINF:-1 group-title="Sport",Sport Un\nhttp://p/1\n#EXTINF:-1 tvg-country="FR",Arte\nhttp://p/2\n'
            '#EXTINF:-1 raketa-checked="1",De GitHub\nhttp://p/3\n#EXTINF:-1 group-title="Sport",Cachée\nhttp://p/4\n')
    chosen = {'hidden': ['Cachée'], 'countries': ['mg', 'fr']}
    monkeypatch.setattr(tvtools, '_all_text', lambda: text)
    monkeypatch.setattr(tvtools, 'choices', lambda: types.SimpleNamespace(load=lambda: chosen))
    monkeypatch.setattr(tvtools.tvfav, 'favourites', lambda: types.SimpleNamespace(names=lambda: []))
    assert tvtools.own_without_country() == 1
    chosen['countries'] = []
    assert tvtools.own_without_country() == 0
    chosen['countries'] = ['mg', tvtools.UNKNOWN]
    assert tvtools.own_without_country() == 0


# --- Apparence -----------------------------------------------------------------------------------------

def _windows():
    for path in sorted(glob.glob(os.path.join(SKIN, '*.xml'))):
        yield os.path.basename(path), ET.parse(path).getroot()


def test_the_chosen_row_stays_readable_when_the_list_loses_focus():
    """Texte presque noir sur une ligne grise : la ligne choisie ne se lisait plus une fois sur les boutons."""
    wrong = []
    for name, root in _windows():
        for box in root.iter('control'):
            if box.get('type') not in ('list', 'panel', 'fixedlist', 'wraplist') or box.find('focusedlayout') is None:
                continue
            layout, ident = box.find('focusedlayout'), box.get('id')
            grey = [c for c in layout.iter('control') if c.get('type') == 'image'
                    and (c.findtext('visible') or '') == '!Control.HasFocus(%s)' % ident]
            # (fond gris toujours là, blanc seulement avec le focus : DialogSelect, FileBrowser)
            white = [c for c in layout.iter('control') if c.get('type') == 'image'
                     and (c.findtext('visible') or '') == 'Control.HasFocus(%s)' % ident]
            if not grey and not white or ident == '5900':          # (5900 : toujours sur une image de couleur)
                continue
            parents = {child: parent for parent in layout.iter() for child in parent}
            for label in layout.iter('control'):
                if label.get('type') != 'label' or label.findtext('textcolor') not in ('focustext', 'FF3A4152'):
                    continue
                conds, one = [], label
                while one is not None:
                    conds.append(one.findtext('visible') or '')
                    one = parents.get(one)
                if not any(cond.startswith('Control.HasFocus(%s)' % ident) for cond in conds):
                    wrong.append('%s %s' % (name, ident))
    assert not wrong


def test_every_button_of_the_spare_windows_does_something():
    """« Ajouter », « Réglages », « Éteindre »… : Kodi ne les remplit pas, un clic ne faisait rien."""
    for window, idents in (('LoginScreen', ('20',)), ('MyMusicNav', ('612', '619', '621', '624')),
                           ('MyPics', ('621', '624')), ('MyPrograms', ('621', '624')), ('MyGames', ('621', '624'))):
        root = ET.parse(os.path.join(SKIN, window + '.xml')).getroot()
        for ident in idents:
            (button,) = [c for c in root.iter('control') if c.get('id') == ident]
            assert button.findtext('onclick'), (window, ident)
    text = open(os.path.join(SKIN, 'MyWeather.xml'), encoding='utf-8').read()
    assert '<label></label></control>' not in text


def test_the_tool_writes_the_same_buttons_as_the_skin():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
    import gen_fallback_windows as tool
    for window, buttons in tool.CLICKS.items():
        text = open(os.path.join(SKIN, window + '.xml'), encoding='utf-8').read()
        for ident, (action, visible) in buttons.items():
            line = next(one for one in text.split('\n') if 'id="%s"' % ident in one)
            assert '<onclick>%s</onclick>' % action in line and visible in line
    for window, idents in tool.DROPPED.items():
        text = open(os.path.join(SKIN, window + '.xml'), encoding='utf-8').read()
        assert not [ident for ident in idents if 'type="button" id="%s"' % ident in text]


def test_no_condition_unknown_to_kodi_21():
    for name in os.listdir(SKIN):
        with open(os.path.join(SKIN, name), encoding='utf-8') as handle:
            assert not re.search(r'>[^<]*Player\.HasNext\b[^<]*<', re.sub(r'<!--.*?-->', '', handle.read(), flags=re.S)), name


def test_menu_texts_are_short_enough():
    path = os.path.join(os.path.dirname(__file__), '..', 'tools', 'i18n', 'plugin.tsv')
    rows = {line.split('\t')[0]: line.rstrip('\n').split('\t')[1:] for line in open(path, encoding='utf-8')}
    for number, limit in (('32746', 28), ('32754', 34), ('32813', 34), ('32967', 38),
                          ('33540', 92)):              # (deux lignes dans la petite fenêtre des messages)
        assert max(len(text) for text in rows[number]) <= limit, rows[number]


# --- Fin d'une vidéo dont le serveur ne répond plus (touche Stop) : l'écran restait figé 40 s ---------------

def _given(path, resolved=False):
    from raketa import player
    item = player._listitem({'kind': 'episode', 'tmdb': 2001, 'title': 'Le Dernier Phare', 'season': 1, 'episode': 5},
                            path, 0, resolved=resolved)
    return item.getProperty('original_listitem_url')


def test_kodi_does_not_ask_the_server_for_the_date_of_a_finished_video(monkeypatch):
    kept = {}

    class Item:
        def __init__(self, *a, **k): kept.clear()
        def setProperty(self, name, value): kept[name] = value
        def getProperty(self, name): return kept.get(name, '')
        def __getattr__(self, name): return lambda *a, **k: None
    from raketa import player
    monkeypatch.setattr(player.xbmcgui, 'ListItem', Item)
    monkeypatch.setattr(player.kodi, 'set_info', lambda *a: None)
    noted = _given('https://cdn.example/v.mp4|User-Agent=x')
    assert noted.startswith('plugin://plugin.video.raketaflow/?a=played&') and 'cdn.example' not in noted
    assert 's=1&e=5' in noted
    assert _given('http://127.0.0.1:4242/raketa/1/v.mp4') == noted       # même titre, un seul nom
    assert not _given('https://cdn.example/v.mp4', resolved=True)        # Kodi le pose lui-même
    assert not _given('plugin://plugin.video.elementum/play?uri=x')      # une extension répondra
    assert not _given('/storage/emulated/0/film.mp4')                    # fichier de la box : rien à demander


def test_the_guard_sees_the_end_even_when_kodi_answers_no_script(monkeypatch):
    """Kodi figé en dessinant l'écran : lire une propriété attend aussi."""
    stuck, freed = threading.Event(), []
    monkeypatch.setattr(letgo, 'LOOK', 0.01)
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(kodi, 'HOME', types.SimpleNamespace(getProperty=lambda name: stuck.wait(5) and ''))
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, *a, **k: freed.append(target) or 1)
    one = letgo.Guard(lambda ident: None, alive=lambda: False)
    one.host, one.playing = '443 1.2.3.4', True
    one.start()
    for _ in range(100):
        if freed:
            break
        time.sleep(0.02)
    one.closed.set()
    stuck.set()
    one.join(2)
    assert freed == ['443 1.2.3.4'] and not one.is_alive()


def test_the_stop_key_is_seen_while_the_back_order_waits_for_kodi(monkeypatch):
    """L'écran vidéo se ferme aussi avec Stop : l'apparence donne l'ordre « back », et run() reste bloqué dessus."""
    import xbmc
    stuck, freed, orders = threading.Event(), [], ['back']
    monkeypatch.setattr(letgo, 'LOOK', 0.01)
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(kodi, 'HOME', types.SimpleNamespace(
        getProperty=lambda name: orders.pop() if name == letgo.ORDER and orders else '',
        clearProperty=lambda name: None, setProperty=lambda *a: None))
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda condition: stuck.wait(5) and False, raising=False)
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, *a, **k: freed.append(target) or 1)
    one = letgo.Guard(lambda ident: None, alive=lambda: False)
    one.host, one.playing = '443 1.2.3.4', True
    one.start()
    for _ in range(100):
        if freed:
            break
        time.sleep(0.02)
    one.closed.set()
    stuck.set()
    one.join(2)
    assert freed == ['443 1.2.3.4']


def test_a_cut_under_way_is_not_doubled(monkeypatch):
    freed = []
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, *a, **k: freed.append(target) or 1)
    one = letgo.Guard(lambda ident: None, alive=lambda: False)
    one.host, one.playing, one.cutting = '443 1.2.3.4', True, True
    turns = iter([False] * 8 + [True])
    monkeypatch.setattr(one.closed, 'wait', lambda seconds: next(turns))
    one._watch_end()
    assert not freed and one.playing


def test_a_network_cut_during_the_last_channels_is_noticed():
    """Moins de douze échecs à la fin de l'analyse : la coupure passait inaperçue, et ces chaînes pour mortes."""
    channels, _ = _panel(20, 9)
    up, asked = [True], []

    def test(channel, timeout):
        asked.append(channel['url'])
        up[0] = up[0] and len(asked) != 15
        return {'ok': True, 'height': 720} if up[0] else {'ok': False, 'error': 'timed out'}

    def online():
        was, up[0] = up[0], True                       # (revenu à la question suivante)
        return was
    iptv.probe_all(channels, workers=2, test=test, online=online, sleep=lambda s: None)
    assert all(c['probe']['ok'] for c in channels)
    # Des chaînes vraiment mortes à la fin, réseau en marche : une question, et c'est tout.
    channels, _ = _panel(8, 9)
    asked = []
    iptv.probe_all(channels, workers=2, online=lambda: asked.append(1) or True, sleep=lambda s: None,
                   test=lambda channel, timeout: {'ok': False, 'error': 'timed out'})
    assert len(asked) == 1 and all('probe' in c for c in channels)


def _asks(address):
    one = socket.socket()
    one.setblocking(False)
    one.connect_ex(address)
    return one


def test_video_pieces_on_another_dead_server_are_cut_and_a_slow_request_is_not():
    """Liste de la vidéo chez l'un, morceaux chez un autre qui ne répond pas : son lecteur insiste six fois 30 s."""
    from raketa import letgo
    dead, slow = (socket.create_server((address, 0), backlog=0) for address in ('127.0.0.2', '127.0.0.3'))
    kept = [_asks(server.getsockname()) for server in (dead, slow) for _ in range(3)]    # file pleine : plus de réponse
    time.sleep(0.1)
    since, mute = {}, set()
    try:
        assert letgo.shut_dead(since, mute, 0) == 0 == letgo.shut_dead(since, mute, letgo.STUCK - 0.1)
        for one in kept[3:]:
            one.close()
        kept[3:] = [_asks(slow.getsockname())]                               # une autre demande, toute récente
        assert letgo.shut_dead(since, mute, letgo.STUCK) >= 1 and mute == {dead.getsockname()}
        kept.append(_asks(dead.getsockname()))                               # il insiste : coupée tout de suite
        assert letgo.shut_dead(since, mute, letgo.STUCK + 0.1) == 1 and mute == {dead.getsockname()}
        # La vidéo quittée, son serveur à elle ne garde plus aucune connexion : c'est l'autre qui est coupé.
        kept.append(_asks(dead.getsockname()))
        clock = iter([0, 0, 0, 0] + [n for one in range(1, 60) for n in (one / 4.0,) * 3])
        cut = letgo.cut('1 127.0.0.1', lambda: True, nap=lambda s: None, clock=lambda: next(clock), calm=2.5)
        assert cut == 2                                                      # (et la « lente », muette depuis 2 s)
    finally:
        for one in kept + [dead, slow]:
            one.close()


def test_a_dead_second_server_is_waited_for_when_a_channel_is_left(monkeypatch):
    """Chaîne quittée : la recherche d'un deuxième serveur muet s'arrêtait avant d'avoir pu le reconnaître."""
    now, cuts = [0.0], []

    def shut_dead(since, dead, at):                      # muet depuis 0 s, coupé à 2 s, puis redemandé chaque seconde
        since.clear()
        if at < letgo.STUCK:
            since['socket'] = 0
        elif at < 6 and at - (cuts[-1] if cuts else 0) >= 1:
            dead.add('serveur')
            cuts.append(at)
            return 1
        return 0
    monkeypatch.setattr(letgo, 'shut', lambda target: 1 if now[0] == 0 else 0)
    monkeypatch.setattr(letgo, 'shut_dead', shut_dead)
    total = letgo.cut('443 a', lambda: True, nap=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0],
                      calm=letgo.CHANNEL_CALM, patience=letgo.CHANNEL_PATIENCE)
    assert total == 1 + len(cuts) and len(cuts) >= 4 and now[0] <= letgo.PATIENCE + 1
    now[0], cuts[:] = 0.0, []                            # aucun serveur muet : rien n'est attendu en plus
    monkeypatch.setattr(letgo, 'shut_dead', lambda since, dead, at: 0)
    letgo.cut('443 a', lambda: True, nap=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0],
              calm=letgo.CHANNEL_CALM, patience=letgo.CHANNEL_PATIENCE)
    assert now[0] <= letgo.CHANNEL_CALM + 0.3


def test_stop_while_a_relayed_video_opens(monkeypatch):
    """Touche Stop pendant l'ouverture : « relayée ? » parlait encore de la vidéo d'avant, écran figé 17 s."""
    freed = []
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, *a, **k: freed.append(target) or 0)
    letgo.Guard(freed.append, relayed=lambda: False)._free()
    assert freed[0] == '*'


def test_thin_bars_are_drawn_flat():
    """Un rond de 64 × 64 écrasé sur 6 pixels de haut donnait un trait en pointe, et un coin arrondi de 16 sur
    10 pixels de large un trait abîmé."""
    bad = []
    for path in glob.glob(os.path.join(SKIN, '*.xml')):
        for control in ET.parse(path).getroot().iter('control'):
            if control.get('type') != 'image' or control.find('texture') is None:
                continue
            texture, sizes = control.find('texture'), [control.findtext(k) or '' for k in ('width', 'height')]
            if not all(re.match(r'\d+$', size) for size in sizes) or '0' in sizes:
                continue
            width, height = map(int, sizes)
            border = re.match(r'\d+$', texture.get('border') or '')
            if (texture.text or '') == 'pill.png' and not border and width != height \
                    or border and 2 * int(border.group()) > min(width, height):
                bad.append((os.path.basename(path), texture.text, width, height))
    assert bad == []
