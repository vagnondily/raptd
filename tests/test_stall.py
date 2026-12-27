# -*- coding: utf-8 -*-
"""Tests (sans Kodi) : vidéo figée par une coupure du réseau, écran « Chargement », reprise
au même endroit quand le réseau revient.  python3 -m pytest tests"""
import os
import sys
import types
import threading

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (xbmc.Player factice pour player.py)
from test_french_and_rows_222 import _Home  # noqa: E402
del test_sound_and_startup  # seul son effet compte : il installe le faux xbmc.Player

from raketa import player, service, stall  # noqa: E402


# --- Vidéo figée ------------------------------------------------------------------------------------

def _run(watch, steps):
    """steps : (secondes, position, en pause). Renvoie l'état après chaque pas."""
    states, now = [], 1000.0
    for seconds, position, paused in steps:
        now += seconds
        states.append(watch.update(True, paused, position, now))
    return states


def test_frozen_video_shows_loading_then_connection_lost():
    watch = stall.FreezeWatch()
    states = _run(watch, [(1, 10, False), (1, 11, False), (1, 11, False), (2, 11, False),
                          (3, 11, False), (10, 11, False), (1, 12, False)])
    # 3 s figée : rien encore (Kodi peut jouer sa réserve), 6 s : chargement, 16 s : coupure.
    assert states == ['', '', '', '', 'slow', 'lost', '']   # et tout s'efface dès que ça repart
    assert watch.stalled_recently(1000 + 19)
    assert not watch.stalled_recently(1000 + 18 + stall.RECENT + 1)


def test_pause_is_not_a_cut():
    watch = stall.FreezeWatch()
    states = _run(watch, [(1, 10, False), (1, 11, False), (30, 11, True), (1, 11, False), (1, 12, False)])
    assert states == ['', '', '', '', '']
    assert not watch.stalled_recently(1100)


def test_start_of_playback_is_left_to_the_loading_screen():
    watch = stall.FreezeWatch()
    assert _run(watch, [(1, 0, False), (5, 0, False), (20, 0, False)]) == ['', '', '']


def test_stopping_clears_everything():
    watch = stall.FreezeWatch()
    _run(watch, [(1, 10, False), (1, 11, False), (5, 11, False)])
    assert watch.state == 'slow'
    assert watch.update(False, False, None, 2000) == ''


def test_only_a_cut_counts_as_an_interruption():
    # Retour (arrêt demandé) : jamais une coupure, même juste après un ralentissement.
    assert not stall.interrupted(False, False, 600, 3000, stalled=True)
    # Vraie fin du film : pas une coupure.
    assert not stall.interrupted(True, False, 2990, 3000, stalled=True)
    # Fin soudaine au milieu, juste après une image figée : coupure.
    assert stall.interrupted(True, False, 600, 3000, stalled=True)
    # Erreur de lecture juste après une image figée : coupure.
    assert stall.interrupted(False, True, 600, 3000, stalled=True)
    # Un lien qui lâche annonce une « fin » sans image figée avant : ce n'est pas la fin de l'épisode
    # (il était noté « vu », sa position perdue, et le suivant démarrait).
    assert stall.interrupted(True, False, 600, 3000, stalled=False)
    assert not stall.interrupted(False, False, 600, 3000, stalled=False)
    # Durée mal annoncée par l'hébergeur : celle du titre (TMDB, en minutes) tranche.
    assert not stall.interrupted(True, False, 2600, 6000, stalled=False, runtime=45)
    assert stall.interrupted(True, False, 600, 6000, stalled=False, runtime=45)


# --- Retour du réseau -------------------------------------------------------------------------------

class _Sock(object):
    def close(self):
        pass


def test_network_is_back_when_the_video_server_or_a_reference_answers():
    up, tried = set(), []

    def connect(target, timeout):
        tried.append(target[0])
        if target[0] in up:
            return _Sock()
        raise OSError('coupé')
    hosts = stall.hosts_of(['http://cdn.example.org:8080/v.mp4', 'pvr://channels/tv/1', ''])
    assert hosts == [('cdn.example.org', 8080)]
    assert not stall.online(hosts, connect=connect)
    assert tried[0] == 'cdn.example.org'
    up.add('raw.githubusercontent.com')
    assert stall.online(hosts, connect=connect)


# --- Fin de lecture : coupure ou vraie fin ------------------------------------------------------------

class _Session(object):
    def __init__(self, position, total):
        self.raw = '{"key": "movie:1"}'
        self.info = {'key': 'movie:1', 'title': 'Dune', 'source': 'plugin://vs/?h=uqload'}
        self.position, self.total = position, total
        self.advanced = False
        self.upcoming = None
        self.upnext_done = False
        self.stop, self.over = threading.Event(), ''


def _service(monkeypatch, session, stalled_ago=None, tv_channel=None):
    svc = service.Service.__new__(service.Service)
    svc.lock = threading.Lock()
    svc.session = session
    svc.upnext_dialog = None
    svc.freeze = stall.FreezeWatch()
    svc.guard = types.SimpleNamespace(host='', ended=lambda: None)
    if stalled_ago is not None:
        svc.freeze.last_stall = service.time.time() - stalled_ago
    svc.freeze_shown = ''
    svc.playing_file = 'http://cdn.example.org/v.mp4'
    svc.tv_channel = tv_channel
    svc.saved, svc.reconnects, svc.next_played = [], [], []
    svc._close_dialogs = lambda: None
    svc._save = lambda s, finished, replaced=False: svc.saved.append(finished)
    svc._start_reconnect = lambda relaunch, hosts, suspect='': svc.reconnects.append((relaunch, hosts))
    svc._play_next = lambda auto: svc.next_played.append(auto)
    svc._end_screen = lambda s: None
    svc._credits_start = lambda s: s.total - 60
    monkeypatch.setattr(service.kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(service.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(service.player, 'clear_next', lambda: None)
    monkeypatch.setattr(service, 'T', lambda number: '%s')
    svc.loading = []
    monkeypatch.setattr(service.player, 'set_loading', lambda info, text='', **k: svc.loading.append(text))
    svc.cuts = stall.Cuts()
    return svc


def test_cut_in_the_middle_keeps_the_position_and_relaunches_there(monkeypatch):
    session = _Session(600, 3000)
    session.upcoming = {'title': 'épisode suivant'}
    svc = _service(monkeypatch, session, stalled_ago=5)
    calls = []
    # La relance passe par un appel de l'extension (pas par un fil du service).
    svc._run_job = lambda do, info, position=0: calls.append((do, info['key'], position))
    svc.ended(True)                          # Kodi annonce une « fin » à 10 min sur 50
    assert svc.saved == [False]              # pas marqué « vu »
    assert svc.next_played == []             # pas d'épisode suivant lancé
    relaunch, hosts = svc.reconnects[0]
    assert hosts == [('cdn.example.org', 80)]
    relaunch()
    assert calls == [('reconnect', 'movie:1', 600)]       # même titre, même endroit


def test_real_end_is_not_mistaken_for_a_cut(monkeypatch):
    session = _Session(2995, 3000)
    session.upcoming = {'title': 'épisode suivant'}
    svc = _service(monkeypatch, session, stalled_ago=5)
    svc.ended(True)
    assert svc.saved == [True]
    assert svc.reconnects == []
    assert svc.next_played == [True]         # l'épisode suivant enchaîne comme avant


def test_back_during_a_cut_stops_for_good(monkeypatch):
    svc = _service(monkeypatch, _Session(600, 3000), stalled_ago=5)
    svc.ended(False)                         # Retour : arrêt demandé
    assert svc.saved == [False]
    assert svc.reconnects == []


@pytest.mark.parametrize('playing, suspect', [
    ('https://cdn.example.org/v.mp4|User-Agent=x', 'filelions'),
    ('https://cdn.example.org/hls/master.m3u8', ''),             # flux en morceaux : le relais n'y peut rien
    ('https://vd1.okcdn.ru/?expires=1&ct=6&id=2', '')])          # ok.ru : lu par inputstream.adaptive
def test_only_a_file_can_be_blamed_on_a_single_connection(monkeypatch, playing, suspect):
    session = _Session(600, 3000)
    session.info['source_host'] = 'filelions'
    svc = _service(monkeypatch, session, stalled_ago=5)
    svc.playing_file, svc.relayed, asked = playing, False, []
    monkeypatch.setattr(svc.freeze, 'jumping', lambda now: 900)
    svc._relaunch_after_cut = lambda session, stuck, host: asked.append((session.position, host))
    svc.ended(True)
    assert asked == [(900, suspect)]


def test_tv_channel_cut_by_the_network_comes_back_by_itself(monkeypatch):
    svc = _service(monkeypatch, None, stalled_ago=3, tv_channel=42)
    svc._tv_hosts = lambda: []
    opened = []
    monkeypatch.setattr(service.kodi, 'jsonrpc', lambda method, params=None: opened.append((method, params)))
    svc.ended(False, error=True)
    relaunch, _ = svc.reconnects[0]
    relaunch()
    assert opened == [('Player.Open', {'item': {'channelid': 42}})]


def test_tv_channel_left_with_back_is_not_relaunched(monkeypatch):
    svc = _service(monkeypatch, None, stalled_ago=None, tv_channel=42)
    svc.ended(False)
    assert svc.reconnects == []


class _Monitor(object):
    def __init__(self):
        self.waits = 0

    def abortRequested(self):
        return False

    def waitForAbort(self, seconds):
        self.waits += 1
        return False


class _Player(object):
    def __init__(self, playing=False):
        self.playing = playing

    def isPlaying(self):
        return self.playing


def _reconnect_service(monkeypatch, online_after, playing=False):
    svc = service.Service.__new__(service.Service)
    svc.monitor = _Monitor()
    svc.player = _Player(playing)
    monkeypatch.setattr(service.kodi, 'HOME', _Home())      # (l'écran de chargement a un propriétaire)
    answers = iter([False] * online_after + [True] * 10)
    monkeypatch.setattr(service.stall, 'online', lambda hosts, **k: next(answers))
    svc.told = []
    monkeypatch.setattr(service.kodi, 'notify', lambda text, **k: svc.told.append(text) if text != '33164' else None)
    monkeypatch.setattr(service.kodi, 'set_activity', lambda text='': None)
    monkeypatch.setattr(service.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(service, 'T', lambda key: str(key))
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    return svc


def test_relaunch_waits_for_the_network_then_happens_once(monkeypatch):
    svc = _reconnect_service(monkeypatch, online_after=3)
    launched = []
    svc._reconnect(lambda: launched.append(1) or True, [], threading.Event())
    assert launched == [1]
    assert svc.monitor.waits >= 4
    assert svc.told == []                    # rien à signaler : la vidéo est repartie


def test_failed_relaunch_is_retried_then_the_user_is_told(monkeypatch):
    svc = _reconnect_service(monkeypatch, online_after=0)
    launched = []
    svc._reconnect(lambda: launched.append(1) and False, [], threading.Event())
    assert len(launched) == service.RECONNECT_TRIES
    assert svc.told == ['33166']             # « retrouve la vidéo dans Continuer »


def test_relaunch_is_dropped_when_something_else_plays(monkeypatch):
    svc = _reconnect_service(monkeypatch, online_after=0, playing=True)
    launched = []
    svc._reconnect(lambda: launched.append(1) or True, [], threading.Event())
    assert launched == []


def test_relaunch_tries_the_source_that_was_playing_first(monkeypatch):
    ranked = [{'path': 'a', 'height': 1080}, {'path': 'b', 'height': 720}, {'path': 'c', 'height': 480}]

    class _Cache(object):
        def get(self, key, age):
            return {'ranked': ranked}
    seen = []
    monkeypatch.setattr(player, 'source_cache', lambda: _Cache())
    monkeypatch.setattr(player, 'play_candidates',
                        lambda handle, cands, info, resume_at=0, **kw: seen.append(([c['path'] for c in cands], info, resume_at)))
    monkeypatch.setattr(player.kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(player.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'T', lambda key: '%s')
    player.reconnect({'key': 'movie:1', 'title': 'Dune', 'source': 'b', 'source_lang': 'vf'}, 612.4)
    paths, info, resume_at = seen[0]
    assert paths == ['b', 'a', 'c']
    assert 'source' not in info and 'source_lang' not in info
    assert resume_at == 612


def test_link_preparation_waits_while_the_box_is_offline(monkeypatch):
    # Wi-Fi coupé : les liens mémorisés ne doivent pas être jugés morts et oubliés.
    from raketa import instant, kodi
    touched = []
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: True)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi.HOME, 'getProperty', lambda key: '', raising=False)
    monkeypatch.setattr(kodi.HOME, 'setProperty', lambda key, value: None, raising=False)
    monkeypatch.setattr(stall, 'online', lambda hosts=(), timeout=4, connect=None: False)
    monkeypatch.setattr(player, 'resume_store', lambda: touched.append('store'))
    assert instant.warm(lambda: False) is False
    assert touched == []


def test_skin_shows_the_stall_overlay_above_the_video():
    # L'écran « Chargement / Connexion perdue » est une fenêtre à part (VideoFullScreen.xml ne
    # s'affiche pas par-dessus l'image) et lit la propriété que le service écrit.
    import os
    import xml.etree.ElementTree as ET
    root = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
    win = ET.parse(os.path.join(root, 'Custom_1180_RaketaStall.xml')).getroot()
    assert win.get('type') == 'dialog'
    shown = ' '.join(v.text for v in win.findall('visible'))
    assert 'Window.IsActive(fullscreenvideo)' in shown
    assert 'Window(Home).Property(%s)' % stall.PROPERTY in shown
    assert 'Player.Caching' in shown
    assert stall.PROPERTY not in open(os.path.join(root, 'VideoFullScreen.xml'), encoding='utf-8').read()


def test_progress_bar_of_the_pvr_start_is_hidden():
    import os
    path = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'DialogExtendedProgressBar.xml')
    assert '!String.IsEqual(Control.GetLabel(30),$LOCALIZE[19235])' in open(path, encoding='utf-8').read()
