# -*- coding: utf-8 -*-
"""Tests 2.22.0 (sans Kodi) : reprise et avance rapide, écran de chargement, liens gardés quand le
réseau est lent ou coupé, Kodi qui se ferme vraiment, fenêtre de note Trakt.  python3 -m pytest tests"""
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (xbmc.Player factice pour player.py)
del test_sound_and_startup

from raketa import crashwatch, iptv, kodi, perf, player, recover, service, setup, stall  # noqa: E402

HERE = os.path.dirname(__file__)
SKIN = os.path.join(HERE, '..', 'skin.raketaflow', '1080i')


def _skin(name):
    return io.open(os.path.join(SKIN, name), encoding='utf-8').read()


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


class _Clock(object):
    """Moniteur dont l'attente fait avancer l'heure."""

    def __init__(self, monkeypatch, start=1000.0):
        self.now = start
        monkeypatch.setattr(player.time, 'time', lambda: self.now)
        monkeypatch.setattr(kodi, 'monitor', lambda: self)

    def abortRequested(self):
        return False

    def waitForAbort(self, seconds=0):
        self.now += seconds
        return False


@pytest.fixture
def box(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(player, 'T', lambda number: '%s %s %s' if number == 32302 else '%s')
    monkeypatch.setattr(player.xbmc, 'executebuiltin', lambda *a, **k: None, raising=False)
    monkeypatch.setattr(player.xbmc, 'getSkinDir', lambda: 'skin.raketaflow', raising=False)
    return home


# --- Ouverture à la bonne position ------------------------------------------------------------------

class _Item(object):
    def __init__(self, label='', label2='', path='', offscreen=False):
        self.props, self.resume = {}, None

    def setProperty(self, key, value):
        self.props[key] = value

    def setArt(self, art):
        pass

    def getVideoInfoTag(self):
        item = self

        class _Tag(object):
            def setResumePoint(self, at, total=0):
                item.resume = (at, total)

            def __getattr__(self, name):
                return lambda *a, **k: None
        return _Tag()


def test_resume_opens_the_stream_at_the_right_place(monkeypatch):
    monkeypatch.setattr(player.xbmcgui, 'ListItem', _Item, raising=False)
    monkeypatch.setattr(kodi, 'set_info', lambda *a: None)
    # Réponse à Kodi (setResolvedUrl) : StartOffset y est perdu, un point de reprise non.
    item = player._listitem({'title': 'T'}, 'http://x', 600, resolved=True)
    assert item.resume[0] == 595 and item.resume[1] > 595 and 'StartOffset' not in item.props
    # Player.play : StartOffset.
    item = player._listitem({'title': 'T'}, 'http://x', 600)
    assert item.props.pop('original_listitem_url').startswith('plugin://plugin.video.raketaflow/?a=played&')
    assert item.props == {'StartOffset': '595'} and item.resume is None
    # « Recommencer » : du début, même si vStream donne à Kodi la position qu'il a gardée.
    for resolved in (True, False):
        item = player._listitem({'title': 'T'}, 'http://x', 0, resolved=resolved)
        assert bool(item.props.pop('original_listitem_url', '')) != resolved
        assert item.resume is None and item.props == {'StartPercent': '0'}


class _Stream(object):
    """Lecteur de Kodi : position, et sauts demandés."""

    def __init__(self, clock, position, jump_takes=None):
        self.clock, self.position, self.seeks, self.jump_takes = clock, position, [], jump_takes
        self.born, self.playing = clock.now, True

    def __call__(self):
        return self

    def isPlayingVideo(self):
        return self.playing

    def isPlaying(self):
        return self.playing

    def getTime(self):
        if self.seeks and self.jump_takes is not None and self.clock.now - self.seeks[0][1] >= self.jump_takes:
            return self.seeks[0][0] + self.clock.now - self.seeks[0][1] - self.jump_takes
        if self.seeks and self.jump_takes is not None:
            return self.position                                 # figée pendant le saut
        return self.position + self.clock.now - self.born

    def seekTime(self, value):
        self.seeks.append((value, self.clock.now))


def test_no_jump_when_the_stream_already_opened_there(box, monkeypatch):
    clock = _Clock(monkeypatch)
    stream = _Stream(clock, 595)
    monkeypatch.setattr(player.xbmc, 'Player', stream, raising=False)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    assert player._seek_to(600) is True and stream.seeks == []


def test_a_stream_opened_too_far_comes_back(box, monkeypatch):
    """« Recommencer », deux minutes, Retour, « Reprendre à 2:00 » : vStream rouvrait à 41:00."""
    clock = _Clock(monkeypatch)
    stream = _Stream(clock, 2460, jump_takes=3)
    monkeypatch.setattr(player.xbmc, 'Player', stream, raising=False)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    assert player._seek_to(125) is True
    assert [value for value, _ in stream.seeks] == [120] and stream.getTime() < 135


def test_vstreams_own_position_a_few_seconds_away_is_fine(box, monkeypatch):
    clock = _Clock(monkeypatch)
    for opened in (582, 610, 624):
        stream = _Stream(clock, opened)
        monkeypatch.setattr(player.xbmc, 'Player', stream, raising=False)
        monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
        assert player._seek_to(600) is True and stream.seeks == [], opened


def test_a_slow_jump_is_asked_only_once(box, monkeypatch):
    # Avant : redemandé toutes les 2,5 s ; chaque demande relançait le téléchargement de zéro et, au
    # bout de 20 s sans image, Kodi arrêtait la vidéo.
    clock = _Clock(monkeypatch)
    stream = _Stream(clock, 1.0, jump_takes=18)
    monkeypatch.setattr(player.xbmc, 'Player', stream, raising=False)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    assert player._seek_to(600) is True
    assert [value for value, _ in stream.seeks] == [595]


def test_back_during_the_jump_gives_up(box, monkeypatch):
    clock = _Clock(monkeypatch)
    stream = _Stream(clock, 1.0, jump_takes=500)
    monkeypatch.setattr(kodi, 'stop_player', lambda: setattr(stream, 'playing', False))
    monkeypatch.setattr(player, '_playing_file', lambda: 'https://cdn.test/v.mp4')
    monkeypatch.setattr(player.xbmc, 'Player', stream, raising=False)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility',
                        lambda cond: stream.playing and 'Player.Has' in cond, raising=False)
    box.setProperty(player.LOADING_CANCEL, '1')
    assert player._seek_to(600) is False and stream.seeks == [] and not stream.playing


# --- Attente du démarrage ---------------------------------------------------------------------------

class _Wait(object):
    def __init__(self, clock, begun_at=None, started_at=None, stopped_at=None):
        self.clock, self.error = clock, False
        self.at = (begun_at, started_at, stopped_at)

    def _passed(self, index):
        return self.at[index] is not None and self.clock.now >= 1000 + self.at[index]
    begun = property(lambda self: self._passed(0))
    started = property(lambda self: self._passed(1))
    stopped = property(lambda self: self._passed(2))

    def is_running(self):
        return False


def _conds(monkeypatch, busy, idle=60):
    monkeypatch.setattr(player.xbmc, 'getGlobalIdleTime', lambda: idle, raising=False)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility',
                        lambda cond: busy() if 'busydialog' in cond and 'IsTopmost' not in cond else False,
                        raising=False)


def test_a_stream_that_opens_slowly_is_not_thrown_away(box, monkeypatch):
    # Hébergeur d'habitude rapide (15 s d'attente au plus) mais réseau lent : 9 s de vStream puis 25 s
    # d'ouverture. Avant : coupé à 15 s et le lien retenu était effacé.
    clock = _Clock(monkeypatch)
    _conds(monkeypatch, lambda: True)
    outcome = {}
    assert player._wait_for_start(_Wait(clock, 9, 34), 15, lambda: False, outcome) is True and not outcome


def test_a_dead_host_is_left_quickly(box, monkeypatch):
    clock = _Clock(monkeypatch)
    _conds(monkeypatch, lambda: False)                            # Kodi n'attend plus rien
    assert player._wait_for_start(_Wait(clock), 30, lambda: False) is False
    assert clock.now - 1000 < 12


def test_a_dead_link_is_left_quickly_even_while_the_old_video_plays(box, monkeypatch):
    # Baisse de qualité : l'ancienne vidéo joue encore. Le lecteur ne dit rien de la nouvelle : un lien
    # plus léger mais mort gardait l'écran de chargement 45 s.
    clock = _Clock(monkeypatch)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: 'Player.Has' in cond, raising=False)
    outcome = {}
    assert player._wait_for_start(_Wait(clock), 30, lambda: False, outcome, before=True) is False
    assert clock.now - 1000 < 12 and not outcome
    clock.now = 1000.0
    asked = []
    assert player._wait_for_start(_Wait(clock, 3, 9), 30, lambda: False, outcome, None,
                                  lambda: asked.append(clock.now), before=True) is True
    assert outcome == {'opened': True} and min(asked) >= 1003          # rien demandé sur l'ancienne


def test_a_link_too_slow_is_told_apart_from_a_dead_one(box, monkeypatch):
    clock = _Clock(monkeypatch)
    _conds(monkeypatch, lambda: True)
    outcome = {}
    assert player._wait_for_start(_Wait(clock, 5), 15, lambda: False, outcome) is False and outcome['slow']
    assert clock.now - 1000 < 55


def test_stop_during_the_opening_does_not_try_the_next_link(box, monkeypatch):
    clock = _Clock(monkeypatch)
    _conds(monkeypatch, lambda: True, idle=1)                     # une touche il y a 1 s
    outcome = {}
    assert player._wait_for_start(_Wait(clock, 3, None, 6), 15, lambda: False, outcome) is False
    assert outcome == {'stopped': True}


def test_a_dead_link_is_not_taken_for_the_stop_button(box, monkeypatch):
    # Kodi 21 annonce un lien mort par « arrêt », comme la touche Stop : personne n'a touché la
    # télécommande, on passe à la source suivante.
    clock = _Clock(monkeypatch)
    _conds(monkeypatch, lambda: True)
    outcome = {}
    assert player._wait_for_start(_Wait(clock, 1, None, 6), 15, lambda: False, outcome) is False and not outcome
    clock.now = 1000.0
    _conds(monkeypatch, lambda: True, idle=2)                     # le OK qui a lancé la vidéo
    assert player._wait_for_start(_Wait(clock, 0, None, 1), 15, lambda: False, outcome) is False and not outcome
    clock.now = 1000.0
    _conds(monkeypatch, lambda: True)                             # abandonné par Kodi après 30 s : lent
    assert player._wait_for_start(_Wait(clock, 1, None, 31), 15, lambda: False, outcome) is False
    assert outcome == {'slow': True}


# --- Écran de chargement ----------------------------------------------------------------------------

def test_loading_screen_has_its_own_window():
    window = _skin('Custom_1182_RaketaLoading.xml')
    assert '<zorder>0</zorder>' in window and '<visible>$EXP[RaketaLoadingScreen]</visible>' in window
    includes = _skin('Includes.xml')
    line = next(l for l in includes.splitlines() if 'expression name="RaketaLoadingScreen"' in l)
    assert 'progressdialog' not in line               # la fenêtre de progression de Kodi, il la ferme lui-même
    confirm = _skin('DialogConfirm.xml')
    assert 'raketa.loading.title' not in confirm and '<visible>!$EXP[RaketaLoadingProgress]</visible>' in confirm
    busy = _skin('DialogBusy.xml')
    assert '<include>RaketaLoadingBack</include>' in busy and '1182</defaultcontrol>' in busy
    assert 'SetProperty(raketa.loading.cancel,1,home)</onback>' in includes


def test_an_old_back_does_not_cancel_the_next_title(box):
    box.setProperty(player.LOADING_CANCEL, '1')                   # pressé juste quand l'écran partait
    player.set_loading({'title': 'Dune'})
    assert not player.back_pressed() and box.getProperty(player.LOADING_BEAT)
    box.setProperty(player.LOADING_CANCEL, '1')
    player.set_loading({'title': 'Dune'}, 'étape suivante')       # même lancement : Retour compte toujours
    assert player.back_pressed()
    player.clear_loading()
    assert not any(key.startswith('raketa.loading') for key in box.props)


def test_a_dead_launch_does_not_leave_the_loading_screen(box):
    box.setProperty('raketa.loading.title', 'Dune')
    box.setProperty(player.LOADING_BEAT, '1000.0')
    assert service._drop_dead_loading(now=1020) is False
    assert service._drop_dead_loading(now=1050) is True and not box.getProperty('raketa.loading.title')
    assert service._drop_dead_loading(now=9999) is False


# --- Avance rapide, coupures ------------------------------------------------------------------------

def test_a_long_jump_is_not_a_lost_connection():
    watch = stall.FreezeWatch()
    for t in range(5):
        watch.update(True, False, 100.0 + t, 1000.0 + t)
    watch.sought(900, 1005)
    states = [watch.update(True, False, 104.0, 1005.0 + t) for t in range(0, 50, 5)]
    assert 'lost' not in states and watch.jumping(1050) == 900
    for t in range(8):
        watch.update(True, False, 900.0 + t, 1052.0 + t)
    assert watch.jumping(1060) is None                            # l'image est repartie
    states = [watch.update(True, False, 907.0, 1060.0 + t) for t in range(0, 25, 5)]
    assert states[-1] == 'lost'                                   # une vraie coupure, ensuite


def test_kodis_own_resync_is_not_a_jump():
    watch = stall.FreezeWatch()
    watch.update(True, False, 100.0, 1000.0)
    watch.sought(100.8, 1001)
    assert watch.jumping(1001) is None


def test_a_stream_frozen_for_long_is_left_for_another_link(monkeypatch):
    watch = stall.FreezeWatch()
    position = 100.0
    for t in range(60):                                           # elle joue normalement
        position += 1
        watch.update(True, False, position, 1000.0 + t)
    assert not watch.stuck(1060)
    for t in range(60, 100):                                      # figée ; Kodi avance d'un cran parfois
        position += 0.3 if t % 20 == 0 else 0
        watch.update(True, False, position, 1000.0 + t)
        assert not watch.stuck(1000.0 + t)
    for t in range(100, 112):
        watch.update(True, False, position, 1000.0 + t)
    assert watch.stuck(1112) and not watch.stuck(1112, stall.STUCK_TORRENT)
    for t in range(112, 300):                                     # en pause : rien d'anormal
        watch.update(True, True, position, 1000.0 + t)
    watch.update(True, False, position, 1300.0)
    assert not watch.stuck(1300)


def test_the_same_link_is_not_relaunched_for_ever():
    cuts = stall.Cuts()
    assert cuts.decide('ep', 600, 1000) == 'again'
    assert cuts.decide('ep', 602, 1100) == 'other'
    assert cuts.decide('ep', 601, 1200) == 'stop'
    assert cuts.decide('ep', 601, 1200 + 2 * stall.Cuts.WINDOW) == 'again'     # bien plus tard
    assert cuts.decide('autre', 601, 9000) == 'again'
    moving = stall.Cuts()
    answers = [moving.decide('ep', 100 * n, 1000 + n) for n in range(8)]
    assert answers[0] == 'again' and 'other' in answers and answers[-1] == 'stop'


def test_next_links_wait_for_a_steady_picture():
    session = service.Session(json.dumps({'title': 'T', 'kind': 'episode'}))
    assert session.steady(now=1000)
    session.busy_at = 990.0
    assert not session.steady(now=1000) and session.steady(now=990 + service.STEADY_FOR)


# --- Liens gardés -----------------------------------------------------------------------------------

def test_no_internet_blames_no_link(box, monkeypatch):
    recorded, played = [], []

    class _Watcher(object):
        started = error = begun = False

        def play(self, path, item):
            played.append(path)
    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda *a, **k: None)
    monkeypatch.setattr(player, '_wait_for_start', lambda *a, **k: False)
    monkeypatch.setattr(player, '_offline', lambda: True)
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, 'sources', type('S', (), {'describe': staticmethod(lambda c: c['path'])}))
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: recorded.append(a))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {'isPlaying': lambda s: False})(), raising=False)
    report = {}
    cands = [{'path': 'a', 'host': 'a'}, {'path': 'b', 'host': 'b'}]
    assert player.play_candidates(None, cands, {'title': 'T'}, report=report) is False
    assert played == ['a'] and recorded == [] and report['offline'] and not report['cancelled']


# --- Kodi quitté ------------------------------------------------------------------------------------

def test_a_quit_kodi_really_ends():
    started = []
    assert service._let_kodi_go(popen=lambda args, **kw: started.append((args, kw)), wanted=True)
    args, options = started[0]
    assert args[0].endswith('/sh') and args[2] == 'sleep %d; kill -9 %d' % (service.QUIT_LIMIT, os.getpid())
    assert options['start_new_session']                           # survit à Kodi
    assert not service._let_kodi_go(popen=lambda *a, **k: 1 / 0, wanted=False)
    body = io.open(service.__file__, encoding='utf-8').read()
    finish = body[body.index('    def _finish(self):'):]
    assert finish.index('crashwatch.stop()') < finish.index('_let_kodi_go')


def test_a_service_restarted_by_an_update_does_not_end_kodi(monkeypatch):
    monkeypatch.setattr(kodi.xbmc, 'sleep', lambda ms: None, raising=False)
    kodi._QUIT.clear()
    assert not kodi.quitting()
    kodi._QUIT.set()
    try:
        assert kodi.quitting()
    finally:
        kodi._QUIT.clear()


def test_a_drip_feed_server_does_not_hold_kodi(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(iptv.time, 'time', lambda: clock[0])

    class _Drip(object):
        def read(self, size):
            clock[0] += 3
            return b'x' * 100
    assert len(iptv._read_all(_Drip(), 10 ** 6, 16)) < 1000        # un essai de chaîne : arrêté net
    clock[0] = 0.0
    with pytest.raises(IOError):
        iptv._read_all(_Drip(), 10 ** 6, 16, whole=True)           # une liste : jamais à moitié
    monkeypatch.setattr(iptv, 'stopping', lambda: True)
    with pytest.raises(iptv.Halted):
        iptv._read_all(_Drip(), 10 ** 6, 16)


def test_the_channel_module_still_works_outside_kodi():
    body = io.open(iptv.__file__, encoding='utf-8').read()
    assert 'import kodi' not in body and 'import xbmc' not in body   # utilisé chaque nuit par GitHub


def test_kodi_behind_another_app_is_not_a_crash(tmp_path, monkeypatch):
    path = str(tmp_path / 'session.json')
    monkeypatch.setattr(crashwatch, '_flag_path', lambda: path)
    monkeypatch.setattr(crashwatch, 'T', lambda number: '<%d>' % number)
    crashwatch.write_flag({'running': True, 'beat': 1000, 'idle': 40, 'black': 12})
    recover.note_away(True)
    flag = crashwatch.read_flag()
    assert flag['away'] and 'black' not in flag
    assert crashwatch.closed_unused(['<33174>'], flag, 1100)
    assert not crashwatch.closed_unused(['<33175>'], flag, 1100)     # une erreur : à signaler
    recover.note_away(False)
    assert not crashwatch.closed_unused(['<33174>'], crashwatch.read_flag(), 1100)


# --- Divers -----------------------------------------------------------------------------------------

def test_elementum_is_not_put_to_sleep_under_an_open_window(monkeypatch):
    calls, window = [], [True]
    monkeypatch.setattr(perf, 'elementum_on_demand', lambda: True)
    monkeypatch.setattr(kodi, 'has_addon', lambda a: True)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda a: True)
    monkeypatch.setattr(kodi, 'playing', lambda: False)
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: calls.append(method))
    monkeypatch.setattr(perf.xbmc, 'getCondVisibility',
                        lambda cond: window[0] if 'HasActiveModalDialog' in cond else False, raising=False)
    assert not perf.elementum_sleep_if_idle() and calls == []
    window[0] = False
    assert perf.elementum_sleep_if_idle() and calls == ['Addons.SetAddonEnabled']


def test_trakt_no_longer_asks_for_a_rating(monkeypatch):
    values = {'rate_movie': 'true', 'rate_episode': 'true', 'rate_min_view_time': '75'}
    mine, wants = {}, [False]

    class _Addon(object):
        def __init__(self, addon_id):
            assert addon_id == 'script.trakt'

        def getSetting(self, key):
            return values[key]

        def setSetting(self, key, value):
            values[key] = value
    monkeypatch.setattr(setup.xbmcaddon, 'Addon', _Addon, raising=False)
    monkeypatch.setattr(kodi, 'has_addon', lambda a: True)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda a: True)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: wants[0])
    monkeypatch.setattr(kodi, 'setting', lambda key: mine.get(key, ''))
    monkeypatch.setattr(kodi, 'set_setting', mine.__setitem__)
    assert setup.follow_trakt_rating()
    assert values == {'rate_movie': 'false', 'rate_episode': 'false', 'rate_min_view_time': '75'}
    values['rate_movie'] = 'true'                     # rallumé à la main dans Trakt : respecté
    assert not setup.follow_trakt_rating() and values['rate_movie'] == 'true'
    wants[0] = True                                   # option de Raketa Flow
    assert setup.follow_trakt_rating() and values['rate_episode'] == 'true'


# --- Deux lancements qui se suivent ---------------------------------------------------------------

def test_the_previous_launch_does_not_touch_the_new_one(box, monkeypatch):
    clock = _Clock(monkeypatch)
    player.new_launch()
    old = dict(player._LAUNCH)
    player.set_loading({'title': 'Dune'})
    box.setProperty(player.LOADING_CANCEL, '1')
    progress = player._Progress(opening=True)
    assert progress.iscanceled()
    clock.now += 1
    player.new_launch()                                           # un autre titre, tout de suite après
    assert not player.back_pressed()
    player.set_loading({'title': 'Ambre'})
    new = dict(player._LAUNCH)
    player._LAUNCH.update(old)                                    # l'ancien appel finit
    stopped = []
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {'stop': lambda s: stopped.append(1)})(),
                        raising=False)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: 'HasMedia' in cond, raising=False)
    assert progress.iscanceled()                                  # lui reste arrêté
    player._abandon_opening()
    player.clear_loading()
    assert box.getProperty('raketa.loading.title') == 'Ambre' and stopped == []
    player._LAUNCH.update(new)
    player.clear_loading()
    assert not box.getProperty('raketa.loading.title')
    player._LAUNCH['id'] = ''


def test_a_server_that_cannot_start_in_the_middle_plays_from_the_beginning(box, monkeypatch):
    starts, told = [], []

    class _Watcher(object):
        def play(self, path, item):
            starts.append(item)

    def wait(watcher, timeout, cancelled, outcome=None, on_wait=None, give_up=None, before=False):
        if starts[-1][1]:
            outcome['opened'] = True                              # s'ouvre, puis s'arrête net
            return False
        return True
    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda info, path, at=0, resolved=False: (path, at))
    monkeypatch.setattr(player, '_wait_for_start', wait)
    monkeypatch.setattr(player, '_offline', lambda: False)
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, 'sources', type('S', (), {'describe': staticmethod(lambda c: c['path'])}))
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: None)
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: told.append(text))
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {'isPlaying': lambda s: False})(), raising=False)
    cands = [{'path': 'a', 'host': 'a'}, {'path': 'b', 'host': 'b'}]
    assert player.play_candidates(None, cands, {'title': 'T'}, resume_at=600) is True
    assert starts == [('a', 600), ('b', 600), ('a', 0)] and len(told) == 1


def test_the_stream_that_opens_has_the_network_for_itself(monkeypatch):
    from raketa import netspeed
    runs, opening = [], [True, False, False, False]
    monkeypatch.setattr(kodi, 'HOME', _Home())
    kodi.HOME.setProperty(netspeed.SCREEN, 'Dune')
    monkeypatch.setattr(netspeed, 'enabled', lambda: True)
    monkeypatch.setattr(netspeed, '_stream_opening', lambda: opening.pop(0) if opening else False)
    left = [True, True, False]
    netspeed._live_loop(False, run=lambda **kw: runs.append(1), nap=lambda seconds, grace=0.0: left.pop(0))
    assert runs == [1]                                            # rien pendant l'ouverture, puis une mesure
