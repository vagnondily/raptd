# -*- coding: utf-8 -*-
"""Tests 2.15.0 (sans Kodi) : un titre jamais lancé ailleurs plantait la recherche (« Raketa Flow
error », seule la bande-annonce partait), journal lent et illisible, extension TV étrangère qui
échoue sans fin.  python3 -m pytest tests"""
import datetime
import os
import re
import sys
import types

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from test_elementum import _Home, _QuietPlayer  # noqa: E402  (xbmc.Player factice, pour importer player.py)
from raketa import kodi, player, problems, router, service, sync, torrents, trailer  # noqa: E402

assert _QuietPlayer
PLUGIN = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow')


def _texts(monkeypatch):
    fake = lambda number: '<%d>' % number + ''.join(' %s' for _ in range(  # noqa: E731
        {33380: 2, 33382: 1, 33383: 2, 33384: 1, 33385: 5, 33386: 3, 33387: 2, 33388: 2}.get(number, 0)))
    for module in (kodi, problems):
        monkeypatch.setattr(module, 'T', fake)


# --- La cause : datetime.strptime dans le Python de Kodi -----------------------------------------

def test_release_date_is_read_without_strptime():
    assert torrents.parse_day('2026-07-17') == datetime.date(2026, 7, 17)
    assert torrents.parse_day('2026-07-17T00:00:00Z') == datetime.date(2026, 7, 17)
    for wrong in ('', None, '2026-13-01', '2026-07', 'bientôt', '17/07/2026'):
        assert torrents.parse_day(wrong) is None
    today = datetime.date(2026, 12, 14)
    assert torrents.not_released({'kind': 'movie', 'released': '2026-12-18'}, today) is True
    assert torrents.not_released({'kind': 'movie', 'released': '2026-07-17'}, today) is False
    assert torrents.not_released({'kind': 'movie', 'released': ''}, today) is False
    assert torrents.not_released({'kind': 'episode', 'released': '2030-01-01'}, today) is False


def test_no_datetime_strptime_anywhere_in_the_addons():
    # Python 3.11 de Kodi (Android) : datetime.strptime garde le module _strptime du premier script
    # qui l'appelle ; ensuite « 'NoneType' object is not callable » dans tous les autres.
    # time.strptime, lui, relit le module à chaque appel : permis.
    bad = []
    for root in (PLUGIN,):
        for folder, _dirs, files in os.walk(root):
            for name in files:
                if not name.endswith('.py'):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding='utf-8') as handle:
                    text = handle.read()
                for found in re.finditer(r'([\w.]+)\.strptime\(', text):
                    if found.group(1) != 'time':
                        bad.append('%s: %s' % (name, found.group(0)))
    assert bad == []


def test_torrent_preparation_never_stops_the_search(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)

    def broken(work_info):
        raise TypeError("'NoneType' object is not callable")
    monkeypatch.setattr(player, '_prefetch_allowed', broken)
    assert player._prefetch_wanted({'key': 'movie|1', 'released': '2026-07-17'}) is False


def test_the_trailer_is_stopped_when_the_search_fails(monkeypatch):
    stopped = []

    class _Preview(object):
        def __init__(self):
            self.done = types.SimpleNamespace(is_set=lambda: False)

        def stop(self, wait=True):
            stopped.append(wait)

    def search_that_fails(handle, params, flag, manual, resume_at=None, skip_link=None):
        player._PREVIEWS.append(_Preview())          # la bande-annonce est déjà partie
        raise TypeError("'NoneType' object is not callable")
    monkeypatch.setattr(player, '_play_work', search_that_fails)
    monkeypatch.setattr(player, 'clear_loading', lambda: None)
    try:
        player.play_work(3, {'a': 'play', 't': "L'Odyssée"})
    except TypeError:
        pass
    assert stopped == [True] and player._PREVIEWS == []


def test_sharing_calls_never_stop_playback(monkeypatch):
    monkeypatch.setattr(sync, '_log', lambda message: None)

    def boom(*args, **kwargs):
        raise OSError('disque plein')
    monkeypatch.setattr(sync, 'linked', boom)
    monkeypatch.setattr(sync, 'load_shared', boom)
    monkeypatch.setattr(sync, '_note', boom)
    assert sync.note_link('movie|1', 'plugin://x') is None
    assert sync.note_torrent('movie|1', {'play': 'plugin://plugin.video.elementum/play?uri=x'}) is None
    assert sync.drop_link('movie|1', 'plugin://x') is None
    assert sync.drop_torrent('movie|1') is None
    assert sync.note_bad('movie|1', 't:abc') is None


# --- Une erreur n'arrive plus jamais à Kodi (« Check the log ») ---------------------------------

def test_an_error_is_kept_in_plain_words_and_kodi_gets_its_answer(tmp_path, monkeypatch):
    _texts(monkeypatch)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: '2.15.0', raising=False)
    told, answered = [], []
    monkeypatch.setattr(kodi, 'notify', lambda text, ms=0: told.append(text))
    import xbmcplugin
    monkeypatch.setattr(xbmcplugin, 'setResolvedUrl', lambda handle, ok, item: answered.append((handle, ok)),
                        raising=False)

    def crash(argv, handle, params):
        torrents.datetime = None                    # comme le module cassé du Python de Kodi
        try:
            raise TypeError("'NoneType' object is not callable")
        finally:
            torrents.datetime = datetime
    monkeypatch.setattr(router, '_run', crash)
    router.run(['plugin://plugin.video.raketaflow/', '7', "?a=play&k=movie&id=1&t=L'Odyssée"])
    assert answered == [(7, False)]                 # fin du « Loading… » de Kodi
    assert told == ["<33382> L'Odyssée"]            # où regarder, en clair
    entry = problems.recorded()[-1]
    assert entry['what'] == "L'Odyssée" and entry['error'].startswith('TypeError')
    assert entry['where'].startswith('<33380> router.py')      # dernière ligne de Raketa Flow traversée
    assert entry['version'] == '2.15.0'
    told[:] = []
    router.run(['plugin://plugin.video.raketaflow/', '-1', '?a=devlog'])
    assert told == ['<33394>']                       # pas de nom d'action technique à l'écran
    assert problems.recorded()[-1]['what'] == 'devlog'     # mais gardé pour les développeurs


def test_episode_errors_name_the_episode():
    assert problems.describe('play', {'t': 'Arcane', 's': '1', 'e': '3'}) == 'Arcane S01E03'


# --- Journal : rapide, et un résumé en clair -----------------------------------------------------

DVB = '2026-12-14 19:43:%02d.876 T:5574 error <general>: AddOnLog: pvr.dvbviewer: Unable to open url: ' \
      'http://127.0.0.1:8089/api/version.html'
CURL = '2026-12-14 19:43:11.876 T:5574 error <general>: CCurlFile::Open - <https://uqload.cx/embed-1.html> ' \
       'Failed with code 0:'
PY_ERROR = [
    "2026-12-14 19:44:00.000 T:1 error <general>: EXCEPTION Thrown (PythonToCppException) : -->Python callback/script returned the following error<--",
    "Error Type: <class 'AttributeError'>",
    "Error Contents: 'NoneType' object has no attribute 'get'",
    'Traceback (most recent call last):',
    '  File "/storage/emulated/0/Android/data/org.xbmc.kodi/files/.kodi/addons/plugin.video.vstream/default.py", line 9, in <module>',
    "AttributeError: 'NoneType' object has no attribute 'get'",
    '-->End of Python script error report<--',
]


def test_only_the_end_of_a_big_kodi_log_is_read(tmp_path):
    path = tmp_path / 'kodi.log'
    path.write_text('\n'.join('ligne %06d' % n for n in range(200000)) + '\n')
    lines = problems.read_tail(str(path), 4096)
    assert lines[-1] == 'ligne 199999' and len(lines) < 400
    assert all(re.match(r'^ligne \d{6}$', line) for line in lines)     # pas de ligne coupée
    assert problems.read_tail(str(tmp_path / 'absent.log')) == []


def test_a_foreign_tv_addon_that_keeps_failing_is_found():
    lines = [DVB % s for s in (11, 21, 31)] + ['AddOnLog: pvr.iptvsimple: Unable to open url: x'] * 5
    assert problems.failing_pvr(lines) == {'pvr.dvbviewer': 3}      # jamais celle de Raketa Flow
    assert problems.failing_pvr(lines[:2]) == {}                     # deux échecs : on attend
    other = ['2026-12-14 17:16:48.763 T:12015    info <general>: AddOnLog: pvr.dvbviewer: Connection to the '
             'backend server failed. Retrying in 10 seconds...',
             "2026-12-14 17:16:48.763 T:12015   error <general>: AddOnLog: pvr.hts: Endpoint "
             "http://127.0.0.1:8089/api/version.html didn't return a status line.",
             'AddOnLog: pvr.dvbviewer: Trying to connect to the backend server...'] * 3
    assert problems.failing_pvr(other) == {'pvr.dvbviewer': 3, 'pvr.hts': 3}   # autre version, autre phrase


def test_the_failing_tv_addon_is_turned_off_and_said_once(tmp_path, monkeypatch):
    _texts(monkeypatch)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    enabled = {'pvr.dvbviewer': True}
    calls, told = [], []
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon: enabled.get(addon, False))

    def rpc(method, params=None):
        calls.append((method, params))
        enabled[params['addonid']] = params['enabled']
    monkeypatch.setattr(kodi, 'jsonrpc', rpc)
    monkeypatch.setattr(kodi, 'notify', lambda text, ms=0: told.append(text))
    monkeypatch.setattr(problems, 'addon_name', lambda addon: 'DVBViewer Client')
    from test_elementum import _Home
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(kodi, 'playing', lambda: False)
    lines = [DVB % s for s in (11, 21, 31)]
    assert problems.check_foreign_pvr(lines) == ['pvr.dvbviewer']
    assert calls == [('Addons.SetAddonEnabled', {'addonid': 'pvr.dvbviewer', 'enabled': False})]
    assert told == ['<33384> DVBViewer Client']
    assert problems.check_foreign_pvr(lines) == [] and len(told) == 1     # déjà éteinte : rien de plus
    assert problems.fixes()[-1]['text'] == '<33383> DVBViewer Client (pvr.dvbviewer) 3'


def test_the_guard_can_be_turned_off(monkeypatch):
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: key != 'pvr_guard')
    assert problems.check_foreign_pvr([DVB % s for s in (11, 21, 31)]) == []


def test_the_summary_speaks_plainly(monkeypatch):
    _texts(monkeypatch)
    errors = [{'time': 0, 'what': "L'Odyssée", 'error': "TypeError: 'NoneType' object is not callable",
               'where': 'torrents.py, ligne 56', 'version': '2.14.5'}]
    done = [{'time': 0, 'text': 'TV réparée'}]
    lines = [DVB % s for s in (11, 21, 31)] + [CURL, CURL] + PY_ERROR + ['lowmemorykiller: killed']
    brief = problems.summary(lines, errors=errors, done=done)
    assert brief[0].endswith('TV réparée')
    assert "L'Odyssée" in brief[1] and 'torrents.py, ligne 56' in brief[1]
    assert any('plugin.video.vstream' in line and 'AttributeError' in line for line in brief)
    assert any(line.startswith('• <33387> pvr.dvbviewer 3') for line in brief)
    assert any(line.startswith('• <33388> uqload.cx 2') for line in brief)
    assert brief[-1] == '• <33389>'
    assert not any('127.0.0.1' in line for line in brief)            # services de la box : pas des sites
    off = problems.summary(lines, errors=errors, done=done, enabled=lambda addon: False)
    assert not any('<33387>' in line for line in off)                 # déjà éteinte : rien à signaler


def test_raw_lines_keep_the_useful_ones_latest_first():
    lines = ['info: rien', DVB % 11, '[plugin.video.raketaflow] Démarrage', 'info: encore rien', DVB % 21]
    assert problems.raw_lines(lines) == [DVB % 21, '[plugin.video.raketaflow] Démarrage', DVB % 11]


# --- Film parti derrière l'accueil après une bande-annonce ratée (vidéo de la box 2) -------------

class _Screen(object):
    """Kodi factice : ce qui est visible, et les commandes reçues."""

    def __init__(self, video=True, fullscreen=False, modal=0):
        self.video, self.fullscreen, self.modal, self.ran = video, fullscreen, modal, []

    def cond(self, text):
        if text == 'System.HasActiveModalDialog':
            if self.modal:
                self.modal -= 1
                return True
            return False
        return {'Player.HasVideo': self.video, 'Window.IsActive(fullscreenvideo)': self.fullscreen}[text]

    def run(self, command):
        self.ran.append(command)
        self.fullscreen = True


import pytest  # noqa: E402


@pytest.fixture
def home(monkeypatch):
    fake = _Home()
    monkeypatch.setattr(kodi, 'HOME', fake)
    return fake


def _clear_trailer_state():
    for name in (trailer.PROPERTY, trailer.BEAT, trailer.SHOWN, trailer.WINDOWED):
        kodi.HOME.clearProperty(name)


def test_raketa_playback_behind_home_waits_for_the_search_window_then_goes_fullscreen(home):
    _clear_trailer_state()
    screen = _Screen(modal=3)                   # la recherche des liens est encore ouverte
    assert service._bring_to_front(True, cond=screen.cond, run=screen.run, sleep=lambda s: None)
    assert screen.ran == ['ActivateWindow(fullscreenvideo)']


def test_first_playback_after_a_failed_windowed_trailer_is_brought_forward_once(home):
    _clear_trailer_state()
    kodi.HOME.setProperty(trailer.WINDOWED, '1')     # bande-annonce demandée, jamais partie
    screen = _Screen()
    assert service._bring_to_front(False, cond=screen.cond, run=screen.run, sleep=lambda s: None)
    assert screen.ran == ['ActivateWindow(fullscreenvideo)']
    assert kodi.HOME.getProperty(trailer.WINDOWED) == ''
    other = _Screen()                                 # la lecture d'après : plus rien à corriger
    assert not service._bring_to_front(False, cond=other.cond, run=other.run, sleep=lambda s: None)
    assert other.ran == []


def test_fullscreen_or_audio_or_trailer_playback_is_left_alone(home):
    _clear_trailer_state()
    for screen in (_Screen(fullscreen=True), _Screen(video=False)):
        assert not service._bring_to_front(True, cond=screen.cond, run=screen.run, sleep=lambda s: None)
        assert screen.ran == []
    import time as _time
    kodi.HOME.setProperty(trailer.PROPERTY, 'plugin://plugin.video.youtube/play/?video_id=abcdefghijk')
    kodi.HOME.setProperty(trailer.BEAT, str(_time.time()))
    screen = _Screen()                                # c'est la bande-annonce : elle reste dans son cadre
    assert not service._bring_to_front(True, cond=screen.cond, run=screen.run, sleep=lambda s: None)
    assert screen.ran == []
    _clear_trailer_state()


def test_never_forced_after_waiting_too_long_behind_a_window(home):
    _clear_trailer_state()
    screen = _Screen(modal=10 ** 6)
    clock = {'t': 0.0}

    def sleep(seconds):
        clock['t'] += seconds

    import time as _time
    real = _time.time
    _time.time = lambda: real() + clock['t']
    try:
        assert not service._bring_to_front(True, wait=2.0, cond=screen.cond, run=screen.run, sleep=sleep)
    finally:
        _time.time = real
    assert screen.ran == []


def test_service_start_checks_the_front_and_the_trailer_marks_its_windowed_request():
    src = open(os.path.join(PLUGIN, 'resources', 'lib', 'raketa', 'service.py'), encoding='utf-8').read()
    start = src.index('    def started(self):')
    assert 'target=_bring_to_front' in src[start:src.index('    def _begin_session(self):')]
    tsrc = open(os.path.join(PLUGIN, 'resources', 'lib', 'raketa', 'trailer.py'), encoding='utf-8').read()
    assert tsrc.index('setProperty(WINDOWED') < tsrc.index('self.events.play(url, item, True)')
