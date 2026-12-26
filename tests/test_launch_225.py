# -*- coding: utf-8 -*-
"""2.25.0 : lancement d'une vidéo sans jamais faire attendre Kodi (links.py, traktmark.py, relay.release)."""
import ast
import glob
import http.client
import json
import os
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
from test_play_2231 import OTHER, _play_one, _Playlist, _Turns  # noqa: E402
from test_relay import VIDEO, Host, ask, quick, world  # noqa: E402,F401

from raketa import downloads, kodi, links, player, relay, traktmark  # noqa: E402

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


def test_the_relay_lets_go_so_kodi_stops_at_once(home, settings, monkeypatch):
    home[relay.PORT] = '4567'
    path = relay.wrap('https://host.test/film.mp4')
    sent = _opening(monkeypatch, lambda cond, at: cond == 'Player.HasMedia' and at < 0.5)
    player._abandon_opening(path=path)
    assert home[relay.LEFT] == path.split('/')[4] and sent == [('PlayerControl(Stop)', 0)]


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
    left = []
    gate.left = lambda: left.pop() if left else ''
    conn, answer = ask(gate)
    assert answer.read(100000) == VIDEO[:100000]
    left.append('autre')                                                 # une autre vidéo : celle-ci continue
    time.sleep(0.3)
    assert answer.read(1000) == VIDEO[100000:101000]
    began = time.time()
    left.append('*')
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


def test_leaving_is_asked_by_name(home, settings):
    home[relay.PORT] = '4567'
    path = relay.wrap('https://host.test/film.mp4')
    assert relay.leave(path) and home[relay.LEFT] == path.split('/')[4]
    assert not relay.leave('https://cdn.test/v.mp4') and home[relay.LEFT] == path.split('/')[4]
    assert relay.leave() and home[relay.LEFT] == '*'


def test_the_skin_lets_go_before_it_stops():
    root = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'Timers.xml')
    with open(root, encoding='utf-8') as handle:
        text = handle.read()
    timer = text[text.index('raketa_back_stop'):]
    assert 0 < timer.index('SetProperty(%s,*,home)' % relay.LEFT) < timer.index('PlayerControl(Stop)')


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


