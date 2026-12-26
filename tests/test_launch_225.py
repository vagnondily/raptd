# -*- coding: utf-8 -*-
"""2.25.0 : lancement d'une vidéo sans jamais faire attendre Kodi (links.py, traktmark.py, relay.release)."""
import ast
import glob
import http.client
import json
import os
import re
import socket
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
from test_play_2231 import OTHER, _play_one, _Playlist, _Turns  # noqa: E402
from test_relay import VIDEO, Host, ask, quick, world  # noqa: E402,F401

from raketa import downloads, kodi, letgo, links, player, relay, traktmark  # noqa: E402

FIXTURES = (home, settings, quick, world)
LIB = os.path.dirname(kodi.__file__)


# --- Jamais d'appel de Kodi qui bloque tous les scripts --------------------------------------------

def test_no_blocking_stop_or_pause_anywhere():
    """xbmc.Player().stop() et .pause() gardent le verrou de tous les scripts : le relais ne peut plus
    envoyer la vidéo, Kodi l'attend pour s'arrêter, et tout l'écran reste figé."""
    found = []
    for path in glob.glob(os.path.join(LIB, '*.py')):
        with open(path, encoding='utf-8') as handle:
            tree = ast.parse(handle.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('stop', 'pause'):
                owner = ast.unparse(node.func.value)
                if owner.endswith('Player()') or owner.split('.')[-1] in ('player', 'watcher', 'current'):
                    found.append('%s:%d %s' % (os.path.basename(path), node.lineno, owner))
    assert not found


# --- Type de la vidéo ------------------------------------------------------------------------------

@pytest.mark.parametrize('said, head, url, expected', [
    ('text/html', b'\x1aE\xdf\xa3' + b'\0' * 30, '', 'video/x-matroska'),
    ('application/octet-stream', b'\0\0\0\x20ftypisom', '', 'video/mp4'),
    ('text/plain', b'\xef\xbb\xbf#EXTM3U\n', 'https://a/b.txt', links.HLS),
    ('video/mp4', b'<!DOCTYPE html><p>File deleted', 'https://a/film.mp4', links.PAGE),
    ('application/json', b'{"error": "gone"}', '', links.PAGE),
    ('text/xml', b'<?xml version="1.0"?>\n<MPD xmlns=', '', links.DASH),
    ('', b'G' + b'\0' * 187 + b'G', 'https://a/seg', 'video/mp2t'),
    ('application/octet-stream', b'????????', 'https://a/film.avi|Referer=x', 'video/x-msvideo'),
    ('', b'????????', 'https://a/film', 'video/mp4'),
])
def test_what_a_link_really_is(said, head, url, expected):
    assert links.mime_of(said, head, url) == expected


@pytest.fixture
def host():
    made = []

    def build(**conf):
        made.append(Host(**conf))
        return made[-1]
    yield build
    for one in made:
        one.close()


def test_a_good_link_is_followed_to_its_last_address(host):
    one = host(redirect=True)
    found, final, mime = links.look(one.url + '|Referer=https%3A%2F%2Fsite.test%2F&verifypeer=false', 'Kodi')
    assert found == links.OK and mime == 'video/mp4'
    assert final.endswith('/vieux/film.mp4|Referer=https%3A%2F%2Fsite.test%2F&verifypeer=false')


@pytest.mark.parametrize('conf, expected', [
    ({'status': 404}, links.DEAD), ({'status': 410}, links.DEAD),
    ({'data': b'<html>supprime</html>', 'type': 'text/html'}, links.DEAD),
    ({'status': 403}, links.UNSURE), ({'status': 503}, links.UNSURE),      # Kodi essaiera lui-même
])
def test_dead_and_doubtful_links(host, conf, expected):
    assert links.look(host(**conf).url)[0] == expected


def test_a_silent_host_is_left_after_a_while(host, monkeypatch):
    monkeypatch.setattr(links, 'FIRST', 0.3)
    assert links.look(host(latency=2).url)[0] == links.SILENT


def test_back_does_not_wait_for_the_answer():
    began = time.time()
    done, _ = links.aside(lambda: time.sleep(3), 20, cancelled=lambda: time.time() - began > 0.3)
    assert not done and time.time() - began < 1
    assert links.aside(lambda: 1 / 0, 5) == (True, None)
    assert links.aside(lambda: 'x', 5) == (True, 'x')


def test_a_local_file_is_not_asked_to_anyone(monkeypatch):
    monkeypatch.setattr(links, 'look', lambda *a: 1 / 0)
    assert links.checked('/storage/film.mkv', lambda: False) == (links.UNSURE, '/storage/film.mkv', '')


class _Item(object):
    def __init__(self):
        self.path, self.props, self.mime, self.lookup = '', {}, '', True

    def setMimeType(self, mime):
        self.mime = mime

    def setContentLookup(self, wanted):
        self.lookup = wanted

    def setPath(self, path):
        self.path = path

    def setProperty(self, name, value):
        self.props[name] = value


def test_kodi_gets_the_type_and_the_right_player(monkeypatch):
    monkeypatch.setattr(links.relay, 'only_one', None, raising=False)
    import xbmc
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda cond: True, raising=False)
    item = _Item()
    links.dress(item, 'https://a/film.mp4', 'video/mp4')
    assert item.mime == 'video/mp4' and item.lookup is False and not item.props
    item = _Item()
    links.dress(item, 'https://a/m.mpd|Referer=https%3A%2F%2Fb', links.DASH)
    assert item.path == 'https://a/m.mpd' and item.props['inputstream'] == 'inputstream.adaptive'
    said = item.props['inputstream.adaptive.stream_headers']
    assert 'Referer=https%3A%2F%2Fb' in said and 'User-Agent=' in said and said.endswith('&Accept=%2A%2F%2A')
    item = _Item()
    links.dress(item, 'https://a/m.m3u8', links.HLS)                      # Kodi lit le HLS lui-même…
    assert not item.props and item.mime == links.HLS
    links.dress(item, 'https://a/m.m3u8', links.HLS, adaptive='True')      # …sauf si vStream veut l'autre lecteur
    assert item.props['inputstream.adaptive.manifest_type'] == 'hls'
    item = _Item()
    links.dress(item, 'https://a/m.mpd', '')
    assert item.lookup is True                                             # type inconnu : Kodi cherche


# --- vStream interrogé à côté ----------------------------------------------------------------------

@pytest.fixture
def aside_world(home, monkeypatch):
    import xbmc
    world = types.SimpleNamespace(list=_Playlist(), asked=[], turns=_Turns(monkeypatch, downloads),
                                  over=threading.Event())
    monkeypatch.setattr(xbmc, 'PLAYLIST_VIDEO', 1, raising=False)
    monkeypatch.setattr(xbmc, 'PlayList', lambda kind: world.list, raising=False)
    monkeypatch.setattr(xbmc, 'executeJSONRPC', lambda text: world.list.json(text), raising=False)

    def run(address, watched):
        assert watched                                       # jamais RunPlugin : il ne dit pas quand il a fini
        from raketa import vstream
        world.asked.append(vstream.params_of(address))
        return world.over
    monkeypatch.setattr(downloads, '_run_vstream', run)
    return world


def test_a_dead_link_is_known_as_soon_as_vstream_has_finished(aside_world, home):
    start = aside_world.turns.now
    aside_world.turns.plan = [(start + 2, aside_world.over.set)]
    assert downloads.ask({'path': OTHER}, 25, lambda: False) == ('', False)
    assert aside_world.turns.now - start < 3
    assert not home.get(downloads.WAITING) and not home.get(downloads.DROPPED)      # rien n'arrivera plus tard


def test_a_slow_vstream_is_not_a_dead_link(aside_world):
    assert downloads.ask({'path': OTHER}, 10, lambda: False) == ('', True)


def test_the_answer_given_at_the_very_end_counts(aside_world):
    start = aside_world.turns.now

    def finish():
        aside_world.list.items.append(('https://cdn.test/v.mp4', aside_world.asked[0]['sFileName']))
        aside_world.over.set()
    aside_world.turns.plan = [(start + 1, finish)]
    assert downloads.ask({'path': OTHER}, 25, lambda: False) == ('https://cdn.test/v.mp4', False)


# --- Retour pendant l'ouverture ---------------------------------------------------------------------

def _opening(monkeypatch, conds, playing=''):
    """Kodi factice : conds(condition) ; renvoie les commandes envoyées."""
    sent, clock = [], {'now': 1000.0}
    monitor = types.SimpleNamespace(abortRequested=lambda: False,
                                    waitForAbort=lambda s: clock.update(now=clock['now'] + s) or False)
    monkeypatch.setattr(kodi, 'monitor', lambda: monitor)
    monkeypatch.setattr(player.time, 'time', lambda: clock['now'])
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: bool(conds(cond, clock['now'] - 1000)),
                        raising=False)
    monkeypatch.setattr(player.xbmc, 'executebuiltin', lambda text, *a: sent.append((text, clock['now'] - 1000)),
                        raising=False)
    monkeypatch.setattr(player, '_playing_file', lambda: playing)
    monkeypatch.setattr(player.trailer, 'close_failure', lambda: sent.append(('failure', 0)) or True)
    monkeypatch.setattr(player, '_still_mine', lambda: True)
    return sent


def test_back_on_a_silent_server_stops_the_video_when_it_answers(home, settings, monkeypatch):
    """Arrêter Kodi pendant qu'il attend le serveur fige tout l'écran jusqu'à 20 s."""
    url = 'https://cdn.test/v.mp4|Referer=x'

    def conds(cond, at):
        if cond == 'Player.HasMedia':
            return at < 13
        return cond == player.SPEAKING and at >= 12
    sent = _opening(monkeypatch, conds, playing='https://cdn.test/v.mp4')
    player._abandon_opening(path=url)
    assert [text for text, _ in sent] == ['PlayerControl(Stop)'] and sent[0][1] >= 12      # une seule fois
    assert not home.get(player.ABANDONED)


def test_a_silent_server_that_gives_up_leaves_no_error_window(home, settings, monkeypatch):
    sent = _opening(monkeypatch, lambda cond, at: cond == 'Player.HasMedia' and at < 20)
    player._abandon_opening(path='https://cdn.test/v.mp4')
    assert sent == [('failure', 0)] and not home.get(player.ABANDONED)


def test_a_channel_opened_meanwhile_is_not_stopped(home, settings, monkeypatch):
    sent = _opening(monkeypatch, lambda cond, at: cond == 'Player.HasMedia' or cond == player.SPEAKING and at > 5,
                    playing='pvr://channels/tv/1.pvr')
    player._abandon_opening(path='https://cdn.test/v.mp4')
    assert not sent


def test_a_silent_opening_is_stopped_once_its_connection_is_cut(home, settings, monkeypatch):
    home[relay.PORT] = '4567'
    path = relay.wrap('https://host.test/film.mp4')

    def conds(cond, at):
        if at >= 1:
            home[letgo.DONE] = '1'                                       # (le service l'a coupée)
        return cond == 'Player.HasMedia' and at < 1.5
    sent = _opening(monkeypatch, conds)
    player._abandon_opening(path=path)
    assert home[letgo.ORDER] == 'drop ' + path.split('/')[4]
    assert [text for text, _ in sent] == ['PlayerControl(Stop)'] and sent[0][1] >= 1
    home[letgo.HOST] = '443 1.2.3.4'
    _opening(monkeypatch, lambda cond, at: cond == 'Player.HasMedia' and at < 1.5)
    player._abandon_opening(path='https://cdn.test/v.mp4')
    assert home[letgo.ORDER] == 'drop * 443 1.2.3.4' and not home.get(letgo.DONE)


def test_nothing_open_nothing_cut(home, settings, monkeypatch):
    """Touche Stop : Kodi avait déjà fini. L'ordre donné quand même coupait la vidéo lancée ensuite."""
    home[letgo.HOST] = '443 1.2.3.4'
    _opening(monkeypatch, lambda cond, at: False)
    player._abandon_opening(path='https://cdn.test/v.mp4')
    assert not home.get(letgo.ORDER)


def test_the_stop_is_not_repeated_every_third_of_a_second(home, settings, monkeypatch):
    """Une demande en trop arrêterait la vidéo suivante."""
    sent = _opening(monkeypatch, lambda cond, at: cond == 'Player.HasMedia' and at < 5)
    player._abandon_opening()
    assert len(sent) == 2 and sent[1][1] - sent[0][1] > 3


def test_a_new_title_waits_for_the_old_opening(home, settings, monkeypatch):
    home[player.ABANDONED] = 'https://cdn.test/v.mp4'
    waited = []
    _opening(monkeypatch, lambda cond, at: cond == 'Player.HasMedia' and at < 8)
    assert player._old_opening_gone(lambda: False, waited.append) and 7 < waited[-1] < 9
    _opening(monkeypatch, lambda cond, at: True)
    assert not player._old_opening_gone(lambda: True)                   # Retour
    assert not player._old_opening_gone(lambda: False)                  # jamais finie : on n'insiste pas


def test_a_dead_page_goes_on_to_the_next_source_without_kodi(home, settings, monkeypatch):
    noted = []
    monkeypatch.setattr(links, 'checked', lambda *a: (links.DEAD, 'a', ''))
    out, report, stopped = _play_one(monkeypatch, lambda *a, **k: noted.append(1) or True, lambda *a: False)
    assert out is False and not noted and not stopped and not report['slow'] and not report['cancelled']


def test_a_silent_link_is_slow_not_dead(home, settings, monkeypatch):
    monkeypatch.setattr(links, 'checked', lambda *a: (links.SILENT, 'a', ''))
    out, report, _ = _play_one(monkeypatch, lambda *a, **k: True, lambda *a: False)
    assert out is False and report['slow']


# --- Relais : vidéo quittée ------------------------------------------------------------------------

def test_a_video_left_is_cut_at_once_even_with_a_silent_host(world):
    gate, host = world(rate=400000)
    conn, answer = ask(gate)
    assert answer.read(100000) == VIDEO[:100000]
    gate.release('autre')                                                # une autre vidéo : celle-ci continue
    assert answer.read(1000) == VIDEO[100000:101000]
    began = time.time()
    gate.release('*')
    with pytest.raises((http.client.HTTPException, OSError)):
        answer.read()
    assert time.time() - began < 1
    assert ask(gate, 101000)[1].status == 404                            # Kodi insiste : refusé, il abandonne
    assert time.time() - began < 1.5
    assert not [line for line in gate.told if 'rendu' in line]           # jamais renvoyé chez l'hébergeur
    time.sleep(relay.REFUSE)
    conn, answer = ask(gate, 0)                                          # relancée : la réserve est là
    assert answer.read(100000) == VIDEO[:100000]
    conn.close()


# --- Vidéo quittée, serveur muet : la connexion de Kodi est coupée (letgo.py) ------------------------

@pytest.fixture
def silent():
    """Serveur qui accepte et ne dit rien. silent.open() : une connexion vers lui, comme celle de Kodi."""
    door = socket.create_server(('127.0.0.1', 0))
    made = [door]

    def connect():
        made.append(socket.create_connection(door.getsockname()))
        return made[-1]
    yield types.SimpleNamespace(open=connect, port=door.getsockname()[1])
    for one in made:
        one.close()


def test_only_the_connections_of_this_video_are_cut(silent):
    mine, target = silent.open(), letgo.where('http://127.0.0.1:%d/film.mp4|Referer=x' % silent.port)
    assert target == '%d 127.0.0.1' % silent.port
    other_door = socket.create_server(('127.0.0.1', 0))
    other = socket.create_connection(other_door.getsockname())
    other.settimeout(0.2)
    mine.setblocking(True)
    assert letgo.shut(target) == 1
    assert mine.recv(10) == b'' and mine.fileno() > 0                    # coupée, mais Kodi la ferme lui-même
    with pytest.raises(socket.timeout):
        other.recv(1)                                                    # les autres continuent
    other.close()
    other_door.close()


def test_the_other_connections_keep_their_way_of_waiting(silent):
    """Python rend « non bloquante » toute connexion qu'il ouvre quand un script a choisi un délai par
    défaut : celles de Kodi ne doivent pas changer."""
    kept = silent.open()
    kept.setblocking(True)
    before = socket.getdefaulttimeout()
    socket.setdefaulttimeout(5)
    try:
        letgo.shut('1 127.0.0.1')
        assert os.get_blocking(kept.fileno())
    finally:
        socket.setdefaulttimeout(before)


def test_a_connection_without_answer_is_cut_only_if_it_goes_there():
    door = socket.create_server(('127.0.0.1', 0), backlog=0)
    full = []
    try:
        for _ in range(4):                                               # file d'attente pleine : plus de réponse
            one = socket.socket()
            one.setblocking(False)
            one.connect_ex(door.getsockname())
            full.append(one)
        time.sleep(0.1)
        port = door.getsockname()[1]
        assert letgo.shut('1 127.0.0.1') == 0 == letgo.shut('%d 127.0.0.2' % port)   # un autre serveur, lent
        assert letgo.shut('%d 127.0.0.1' % port) == 4                    # celles sans réponse aussi
    finally:
        for one in full + [door]:
            one.close()


def test_where_the_video_comes_from():
    assert letgo.where('https://a.test/x', [(2, 1, 6, '', ('9.9.9.9', 443)), (2, 1, 6, '', ('8.8.8.8', 443))]) \
        == '443 8.8.8.8 9.9.9.9'
    assert letgo.where('/storage/film.mkv') == '' == letgo.where('pvr://channels/tv/1.pvr')


def test_kodi_that_insists_is_cut_again_then_left_alone(monkeypatch):
    clock, told = {'now': 0.0}, []
    answers = [1, 0, 1]
    monkeypatch.setattr(letgo, 'shut', lambda target: answers.pop(0) if answers else 0)

    def nap(seconds):
        clock['now'] += seconds
    total = letgo.cut('443 1.1.1.1', lambda: True, lambda: told.append(1), nap, lambda: clock['now'])
    assert total == 2 and told == [1] and letgo.CALM <= clock['now'] < letgo.CALM + 1      # pas la vidéo suivante
    assert letgo.cut('', lambda: True) == 0


@pytest.fixture
def guard(home, monkeypatch):
    world = types.SimpleNamespace(sent=[], conds=set(), cut=[], released=[])
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: cond in world.conds, raising=False)
    monkeypatch.setattr(kodi, 'stop_player', lambda: world.sent.append('stop'))
    monkeypatch.setattr(kodi, 'log', lambda *a: None)
    monkeypatch.setattr(letgo, 'GRACE', 0.05)
    monkeypatch.setattr(letgo, 'LOOK', 0.01)
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, first: world.cut.append(target) or first() or 1)
    world.guard = letgo.Guard(world.released.append)
    world.guard.host = '443 1.2.3.4'
    return world


def test_back_stops_first_and_cuts_only_when_kodi_waits(guard, home):
    guard.conds.add('Player.HasMedia')
    home[letgo.BACK] = '1'
    guard.guard.obey('back')
    assert guard.sent == ['stop'] and guard.cut == ['443 1.2.3.4'] and guard.released == ['*']
    assert not home.get(letgo.BACK)                                      # le filet de l'apparence ne sert pas
    del guard.cut[:], guard.released[:]
    guard.guard.host = '443 1.2.3.4'
    threading.Timer(0.01, guard.guard.ended).start()                     # serveur bavard : arrêt immédiat
    guard.guard.obey('stop')
    assert guard.sent == ['stop', 'stop'] and not guard.cut and not guard.released


def test_back_waits_for_the_screen_and_gives_up_in_full_screen(guard, home):
    guard.conds.update(('Player.HasMedia', letgo.FULL_SCREEN))
    guard.guard.obey('back')
    assert not guard.sent                                                # il est revenu à la vidéo
    threading.Timer(0.03, lambda: guard.conds.discard(letgo.FULL_SCREEN)).start()
    guard.guard.obey('back')
    assert guard.sent == ['stop']
    guard.conds.clear()
    guard.guard.obey('stop')                                             # rien ne joue
    assert guard.sent == ['stop']


def test_an_abandoned_opening_is_cut_without_stopping_kodi(guard, home):
    guard.guard.obey('drop * 80 5.6.7.8')
    assert guard.cut == ['80 5.6.7.8'] and home[letgo.DONE] == '1' and not guard.sent
    home.pop(letgo.DONE)
    guard.guard.obey('drop 43693160a97e')
    assert guard.released == ['43693160a97e'] and home[letgo.DONE] == '1' and not guard.sent


def test_stop_does_it_alone_when_the_service_is_silent(home, monkeypatch):
    sent = []
    monkeypatch.setattr(kodi, 'stop_player', lambda: sent.append(1))
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s: time.sleep(0.01)))
    letgo.stop(patience=0.05)
    assert sent == [1] and not home.get(letgo.ORDER)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(
        waitForAbort=lambda s: home.pop(letgo.ORDER, None) and False))
    letgo.stop()                                                          # le service a pris l'ordre
    assert sent == [1]


def test_the_skin_asks_the_service_and_keeps_a_safety_net():
    root = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')

    def read(name):
        with open(os.path.join(root, name), encoding='utf-8') as handle:
            return handle.read()
    full = read('VideoFullScreen.xml')
    # (Kodi juge toutes les conditions avant la première action : la même pour les deux)
    conditions = re.findall(r'<onunload condition="([^"]*)">SetProperty\(raketa\.(?:backstop|leave),', full)
    assert len(conditions) == 2 and conditions[0] == conditions[1]
    assert full.index('SetProperty(raketa.backstop,1,home)') < full.index('SetProperty(%s,back,home)' % letgo.ORDER)
    assert 'SetProperty(%s,stop,home)' % letgo.ORDER in read('VideoOSD.xml')
    assert 'PlayerControl(Stop)' not in read('VideoOSD.xml')
    timers = read('Timers.xml')
    net = timers[timers.index('<name>raketa_back_stop'):]
    net = net[:net.index('</timer>')]
    assert 'Skin.TimerElapsedSecs(raketa_back_wait),0)' in net and 'PlayerControl(Stop)' in net


# --- Trakt -----------------------------------------------------------------------------------------

EPISODE = {'kind': 'episode', 'tmdb': '70523', 'season': '0', 'episode': '3', 'show': 'Dark', 'source': 'plugin://x'}
MOVIE = {'kind': 'movie', 'tmdb': 603, 'title': 'Matrix'}


def test_what_trakt_receives():
    path, body = traktmark.request_for(EPISODE, 3000, 3100)
    assert path == 'sync/history'
    assert body == {'shows': [{'ids': {'tmdb': 70523}, 'seasons': [{'number': 0, 'episodes': [{'number': 3}]}]}]}
    assert traktmark.request_for(MOVIE, 10, 100, finished=True) == ('sync/history', {'movies': [{'ids': {'tmdb': 603}}]})
    path, body = traktmark.request_for(MOVIE, 1200, 6000)
    assert path == 'scrobble/stop' and body == {'progress': 20.0, 'movie': {'ids': {'tmdb': 603}}}
    assert traktmark.request_for(MOVIE, 100, 6000) is None                       # à peine commencé
    assert traktmark.request_for(dict(MOVIE, tmdb=''), 5900, 6000) is None
    assert traktmark.request_for(dict(MOVIE, torrent='1'), 5900, 6000) is None    # Elementum s'en charge
    assert traktmark.request_for(dict(MOVIE, source='plugin://plugin.video.elementum/x'), 5900, 6000) is None
    assert traktmark.request_for(dict(EPISODE, season=''), 5900, 6000) is None


class _Addon(dict):
    def getSetting(self, name):
        return self.get(name, '')

    def setSetting(self, name, value):
        self[name] = value


@pytest.fixture
def trakt(home, monkeypatch):
    from raketa import providers
    world = types.SimpleNamespace(sent=[], addon=_Addon(bstoken='B', refresh_token='R', expires_in='86400',
                                                        token_time=str(time.time())), codes={})
    monkeypatch.setattr(traktmark, '_vstream', lambda: world.addon)
    monkeypatch.setattr(providers, '_vstream_trakt_key', lambda: 'K')
    monkeypatch.setattr(kodi, 'log', lambda *a: None)

    def post(path, body, key, token=''):
        world.sent.append((path, body, token))
        return world.codes.get(path, (201, {}))
    monkeypatch.setattr(traktmark, '_post', post)
    return world


def test_marks_follow_the_settings_of_vstream(trakt):
    assert traktmark.send(MOVIE, 5900, 6000) and trakt.sent[-1][2] == 'B'
    trakt.addon['trakt_movies_activate_scrobbling'] = 'false'
    assert not traktmark.send(MOVIE, 5900, 6000) and len(trakt.sent) == 1
    assert traktmark.send(EPISODE, 5900, 6000) and len(trakt.sent) == 2
    trakt.addon['use_trakt_addon'] = 'true'                                      # l'extension officielle marque
    assert not traktmark.send(EPISODE, 5900, 6000)
    trakt.addon.update(use_trakt_addon='false', bstoken='')                      # pas de compte
    assert not traktmark.send(EPISODE, 5900, 6000) and len(trakt.sent) == 2


def test_an_old_token_is_renewed_and_kept_for_vstream(trakt):
    trakt.addon['token_time'] = str(time.time() - 90000)
    trakt.codes['oauth/token'] = (200, {'access_token': 'B2', 'refresh_token': 'R2', 'expires_in': 7776000})
    assert traktmark.send(MOVIE, 5900, 6000)
    assert [one[2] for one in trakt.sent] == ['', 'B2']
    assert trakt.addon['bstoken'] == 'B2' and trakt.addon['refresh_token'] == 'R2'
    assert trakt.addon['expires_in'] == '7776000' and float(trakt.addon['token_time']) > time.time() - 5
    trakt.addon['token_time'] = '1'
    trakt.codes['oauth/token'] = (401, {})
    assert not traktmark.send(MOVIE, 5900, 6000) and trakt.addon['bstoken'] == 'B2'     # rien d'effacé


def test_the_official_addon_gets_the_right_title(trakt, home):
    traktmark.announce(MOVIE)
    assert not home.get(traktmark.IDS)
    trakt.addon['use_trakt_addon'] = 'true'
    traktmark.announce(MOVIE)
    assert json.loads(home[traktmark.IDS]) == {'tmdb': 603}
    traktmark.announce({'title': 'Inconnu'})
    assert not home.get(traktmark.IDS)                                          # pas celui du film d'avant




# --- Avance au-delà de la fin ------------------------------------------------------------------------

def test_a_jump_past_the_end_ends_the_video_now(home, monkeypatch):
    """▲ (+10 min) à 5 min de la fin : Kodi lisait tout le reste avant de conclure, image fixe."""
    from test_stall import _Session, _service
    svc = _service(monkeypatch, _Session(2700, 3000))
    svc._run_job = lambda *a, **k: None
    svc.sought(2999)                                          # juste avant la fin : Kodi continue
    assert not home.get(letgo.ORDER) and not svc.past_end
    svc.sought(3300)
    assert home[letgo.ORDER] == 'stop' and svc.past_end
    session = svc.session
    svc.ended(False)                                          # Kodi annonce un simple arrêt
    assert svc.saved == [True] and session.position == 3000 and not svc.reconnects and not svc.past_end


def test_a_stop_without_jump_is_not_the_end(home, monkeypatch):
    from test_stall import _Session, _service
    svc = _service(monkeypatch, _Session(2700, 3000))
    svc._run_job = lambda *a, **k: None
    svc.sought(2800)
    svc.ended(False)
    assert svc.saved == [False]


# --- Chaîne quittée pendant son ouverture ---------------------------------------------------------------

class _Xbmc(object):
    def __init__(self, true):
        self.true = set(true)

    def getCondVisibility(self, condition):
        return condition in self.true


def _guard(monkeypatch, true, host='80 192.0.2.7'):
    seen = []
    monkeypatch.setitem(sys.modules, 'xbmc', _Xbmc(true))
    from raketa import kodi
    monkeypatch.setattr(kodi, 'stop_player', lambda: seen.append('stop'))
    guard = letgo.Guard(lambda ident: seen.append('relais'), lambda: seen.append('abandon'))
    guard.host = host
    monkeypatch.setattr(letgo, 'cut', lambda target, busy, first=None, **k: seen.append(target) or 1)
    monkeypatch.setattr(guard.closed, 'wait', lambda seconds: False)
    return guard, seen


@pytest.mark.parametrize('order', ['opening', 'back', 'stop'])
def test_a_channel_left_while_opening_is_stopped_and_cut_together(home, monkeypatch, order):
    """L'arrêt seul fige parfois l'écran jusqu'à 30 s ; la coupure seule ne suffit pas quand la vidéo vient d'un
    autre serveur que sa liste ; sans rien faire, Kodi garde la chaîne et oublie celle choisie ensuite."""
    guard, seen = _guard(monkeypatch, [letgo.OPENING_CHANNEL, 'Player.HasMedia'])
    guard.obey(order)
    assert seen == ['abandon', 'stop', '80 192.0.2.7']


def test_a_dash_channel_left_while_opening_is_only_cut(home, monkeypatch):
    guard, seen = _guard(monkeypatch, [letgo.OPENING_CHANNEL, 'Player.HasMedia'])
    guard.stoppable = False                          # inputstream.adaptive : son arrêt attend le serveur
    guard.obey('back')
    assert seen == ['abandon', '80 192.0.2.7']


def test_loading_window_closed_because_the_picture_came(home, monkeypatch):
    guard, seen = _guard(monkeypatch, ['Player.HasMedia'])
    guard.obey('opening')
    assert not seen


def test_loading_window_back_for_another_reason(home, monkeypatch):
    guard, seen = _guard(monkeypatch, [letgo.OPENING_CHANNEL, 'Player.HasMedia', 'Window.IsVisible(busydialog)'])
    guard.obey('opening')
    assert not seen


def test_an_unwanted_channel_that_opens_anyway_is_stopped(home, monkeypatch):
    from raketa import service
    svc = service.Service.__new__(service.Service)
    svc.media_since, svc.opening_channel, svc.open_token = 0.0, 12, 4
    monkeypatch.setattr(svc, '_tv_check_failed', lambda channel, sure: None)
    svc._abandon_channel()
    assert svc.opening_channel is None and svc.unwanted == 4 and svc.channel_handled
    svc.started()
    assert home[letgo.ORDER] == 'stop' and not svc.unwanted


def _read(name):
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), name), encoding='utf-8') as handle:
        return handle.read()


def test_the_loading_window_tells_the_service():
    text = _read('skin.raketaflow/1080i/DialogBusy.xml')
    assert 'SetProperty(raketa.leave,opening,home)' in text and letgo.OPENING_CHANNEL in text
    full = _read('skin.raketaflow/1080i/VideoFullScreen.xml')
    assert full.count('[Player.HasVideo | Player.HasMedia + String.StartsWith(Player.Filenameandpath,pvr://)]') == 2


def test_address_of_a_channel(tmp_path, monkeypatch):
    from raketa import iptvkodi
    path = tmp_path / 'raketa.m3u'
    path.write_text('#EXTM3U\n#EXTINF:-1 tvg-name="A",TVM\n#KODIPROP:mimetype=video/x-stream\nhttp://h.example/a\n'
                    '#EXTINF:-1,TVM HD\nhttp://h.example/b.m3u8\n#EXTINF:-1,Deux\nhttp://x/1\n#EXTINF:-1,Deux\nhttp://x/2\n',
                    encoding='utf-8')
    monkeypatch.setattr(iptvkodi, '_paths', lambda: (str(path), ''))
    assert iptvkodi.address_of('TVM') == 'http://h.example/a'
    assert iptvkodi.address_of('TVM HD') == 'http://h.example/b.m3u8'
    assert iptvkodi.address_of('Deux') == ''                 # deux fois ce nom : on ne devine pas
    assert iptvkodi.address_of('Absente') == ''


# --- Chaînes dont l'adresse ne dit pas le type ------------------------------------------------------------

def _written(tmp_path, **channel):
    from raketa import iptv
    path = str(tmp_path / 'x.m3u')
    iptv.write_m3u([dict({'name': 'A', 'attrs': {}, 'source': 'L'}, **channel)], path)
    return [line for line in open(path, encoding='utf-8').read().split('\n') if line.startswith('#KODIPROP')]


PLAIN = ['#KODIPROP:inputstream=inputstream.ffmpeg', '#KODIPROP:mimetype=video/x-stream']


def test_a_channel_without_known_extension_is_opened_aside(tmp_path):
    """Sinon IPTV Simple puis Kodi interrogent son serveur en figeant l'écran, avant même de l'ouvrir."""
    assert _written(tmp_path, url='http://h.example/live/user/1234') == PLAIN
    assert _written(tmp_path, url='http://h.example/v.php?id=3|User-Agent=x') == PLAIN


@pytest.mark.parametrize('channel', [
    {'url': 'https://h.example/a.m3u8?token=1'}, {'url': 'https://h.example/a.mpd'},
    {'url': 'plugin://plugin.video.raketaflow/?a=yt_live&id=UC1'}, {'url': 'srt://h.example:9000'},
    {'url': 'http://h.example/radio', 'attrs': {'radio': 'true'}},
    {'url': 'http://h.example/live/1', 'attrs': {'catchup': 'shift', 'catchup-days': '7'}}])
def test_the_others_keep_their_own_rules(tmp_path, channel):
    assert _written(tmp_path, **channel) == []


def test_a_list_that_says_it_already_is_kept_and_nothing_is_doubled(tmp_path):
    from raketa import iptv
    own = ['#KODIPROP:inputstream=inputstream.adaptive']
    assert _written(tmp_path, url='http://h.example/live/1', extras=own) == own
    assert _written(tmp_path, url='http://h.example/live/1', probe={'kind': 'dash'}) == [
        '#KODIPROP:mimetype=application/xml+dash']
    again = iptv.parse_m3u('#EXTM3U\n#EXTINF:-1,A\n%s\nhttp://h.example/live/1\n' % '\n'.join(PLAIN), 'L')[0]
    assert _written(tmp_path, url=again['url'], extras=again['extras']) == PLAIN
