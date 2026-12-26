# -*- coding: utf-8 -*-
"""Tests 2.15.2 (sans Kodi) : défauts trouvés par l'audit de la 2.15.1.  python3 -m pytest tests"""
import glob
import os
import re
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from test_elementum import _Home  # noqa: E402
from raketa import kodi, player, problems, profiles, service, sources, sync  # noqa: E402

LIB = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')


@pytest.fixture
def home(monkeypatch):
    fake = _Home()
    monkeypatch.setattr(kodi, 'HOME', fake)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    return fake


# --- Pas de xbmc.Player / xbmc.Monitor créé dans un fil court ------------------------------

# Seuls endroits permis : le moniteur partagé (kodi.py), la bande-annonce (créés dans le fil de
# l'appel, voir trailer._Events) et les connexions par code (fil principal d'un appel).
MONITOR_ALLOWED = {'kodi.py', 'trailer.py', 'debrid.py', 'sync.py'}


def test_monitors_are_only_created_where_it_is_safe():
    for path in glob.glob(os.path.join(LIB, '*.py')):
        name = os.path.basename(path)
        code = [line for line in open(path, encoding='utf-8') if not line.lstrip().startswith('#')]
        if name not in MONITOR_ALLOWED:
            assert not [line for line in code if 'xbmc.Monitor()' in line], name


def test_service_threads_and_subtitles_create_no_player():
    text = open(os.path.join(LIB, 'subs.py'), encoding='utf-8').read()
    run = text[text.index('    def _run(self, token, info, voice='):text.index('    def search(')]
    assert 'xbmc.Player()' not in run and 'xbmc.Monitor()' not in run
    for name in ('service.py', 'downloads.py', 'iptvkodi.py', 'perf.py', 'windows.py'):
        text = open(os.path.join(LIB, name), encoding='utf-8').read()
        assert 'xbmc.Player().isPlaying' not in text, name
    text = open(os.path.join(LIB, 'service.py'), encoding='utf-8').read()
    for call in ('player.reconnect(', 'player.reject_playing(', 'player.switch_quality('):
        assert call not in text, call                 # relances : par un appel de l'extension


def test_shared_monitor_in_a_thread_never_creates_one(monkeypatch):
    created = []

    class _Monitor(object):
        def __init__(self):
            created.append(threading.current_thread().name)

        def abortRequested(self):
            return False

        def waitForAbort(self, timeout=None):
            return False
    monkeypatch.setattr(kodi.xbmc, 'Monitor', _Monitor, raising=False)
    monkeypatch.setattr(kodi, '_SHARED', {})
    seen = []
    worker = threading.Thread(target=lambda: seen.append(kodi.monitor()))
    worker.start()
    worker.join()
    assert created == [] and isinstance(seen[0], kodi._Sleeper)
    assert seen[0].waitForAbort(0.01) is False
    main = kodi.monitor()                             # fil principal : un seul, partagé
    assert created == ['MainThread'] and kodi.monitor() is main
    worker = threading.Thread(target=lambda: seen.append(kodi.monitor()))
    worker.start()
    worker.join()
    assert seen[1] is main and created == ['MainThread']


def test_the_kodi_call_thread_gets_a_real_monitor_even_if_python_calls_it_dummy(monkeypatch):
    # Dans Kodi, le fil d'un appel de l'extension est un « Dummy » thread pour Python : il doit
    # quand même avoir un vrai xbmc.Monitor, sinon les signaux du lecteur (onAVStarted) n'arrivent
    # jamais et une vidéo qui joue passe pour « source sans lecture ».
    created = []

    class _Monitor(object):
        def __init__(self):
            created.append(threading.get_ident())

        def abortRequested(self):
            return False

        def waitForAbort(self, timeout=None):
            return False
    monkeypatch.setattr(kodi.xbmc, 'Monitor', _Monitor, raising=False)
    monkeypatch.setattr(kodi, '_SHARED', {})
    seen = []

    def kodi_call():
        monkeypatch.setattr(kodi, '_ENTRY_THREAD', threading.get_ident())   # fil qui a chargé kodi.py
        seen.append(kodi.monitor())
        helper = threading.Thread(target=lambda: seen.append(kodi.monitor()))
        helper.start()
        helper.join()
    call = threading.Thread(target=kodi_call)
    call.start()
    call.join()
    assert isinstance(seen[0], _Monitor) and seen[1] is seen[0] and len(created) == 1


# --- Relances du service : dans un appel de l'extension -----------------------------------

def test_job_runs_in_the_plugin_and_answers_the_service(home, monkeypatch):
    calls = []
    monkeypatch.setattr(player, 'reconnect', lambda info, position, outcome=None: calls.append((info['key'], position)) or True)
    home.setProperty(player.JOB_INFO % 't1', '{"info": {"key": "movie:1"}, "position": 600}')
    player.run_job('reconnect', 't1')
    assert calls == [('movie:1', 600)]
    assert home.getProperty(player.JOB_INFO % 't1') == ''          # pris
    assert home.getProperty(player.JOB_RESULT % 't1') == '1'


def test_job_error_still_answers(home, monkeypatch):
    def broken(info):
        raise RuntimeError('boom')
    monkeypatch.setattr(player, 'reject_playing', broken)
    home.setProperty(player.JOB_INFO % 't2', '{"info": {}}')
    player.run_job('reject', 't2')
    assert home.getProperty(player.JOB_RESULT % 't2') == '0'


class _Monitor(object):
    def __init__(self, on_wait=None):
        self.on_wait = on_wait

    def abortRequested(self):
        return False

    def waitForAbort(self, timeout=None):
        if self.on_wait:
            self.on_wait()
        return False


def test_service_waits_for_the_plugin_answer(home, monkeypatch):
    builtins = []
    monkeypatch.setattr(service.xbmc, 'executebuiltin', builtins.append, raising=False)
    svc = service.Service.__new__(service.Service)

    def plugin_answers():
        token = [k for k in home.props if k.endswith('.done') is False and k.startswith('raketa.job.')][0]
        token = token[len('raketa.job.'):]
        player.run_job('down', token)
    monkeypatch.setattr(player, 'switch_quality', lambda info, direction: direction == 'down')
    svc.monitor = _Monitor(plugin_answers)
    assert svc._run_job('down', {'key': 'movie:1'}) is True
    assert builtins and 'a=job&do=down' in builtins[0]
    assert not [k for k in home.props if k.startswith('raketa.job.')]       # rien ne traîne


def test_service_gives_up_when_the_plugin_never_starts(home, monkeypatch):
    monkeypatch.setattr(service.xbmc, 'executebuiltin', lambda command: None, raising=False)
    monkeypatch.setattr(service, 'JOB_START', -1)
    svc = service.Service.__new__(service.Service)
    svc.monitor = _Monitor()
    assert svc._run_job('reconnect', {'key': 'movie:1'}, 600) is False


# --- Qualité adaptative : retour à la source qui jouait -----------------------------------

class _Cache(object):
    def __init__(self, data):
        self.data = data

    def get(self, key, max_age):
        return self.data


def test_lighter_source_failing_falls_back_to_the_one_playing(home, monkeypatch):
    monkeypatch.setattr(player, 'T', lambda number: '%s')

    class _Player(object):
        def getTime(self):
            return 500
    monkeypatch.setattr(player.xbmc, 'Player', _Player, raising=False)
    ranked = [{'path': 'hd', 'height': 1080, 'order': 0}, {'path': 'sd', 'height': 480, 'order': 1}]
    monkeypatch.setattr(player, 'source_cache', lambda: _Cache({'ranked': ranked}))
    tried = []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, info, pos, **k: tried.append(
        [c['path'] for c in cands]) or False)
    monkeypatch.setattr(player, '_playing_info', lambda: {'key': 'movie:1'})
    player.switch_quality({'key': 'movie:1', 'source': 'hd'}, 'down')
    assert tried == [['sd', 'hd']]


# --- Liens partagés : versions filmées en salle -------------------------------------------

def test_cam_flag_travels_with_shared_links(monkeypatch):
    assert 'cam' in sync.INFO_KEYS
    assert sync._fields({'cam': 1, 'height': 720}, sync.INFO_KEYS) == {'cam': 1, 'height': 720}
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: sources.Prefs(block_cam=True))
    assert player._fits_here({'cam': 1, 'height': 720}) is False
    assert player._fits_here({'height': 720}) is True


def test_cached_links_follow_todays_settings(monkeypatch):
    cached = [{'path': 'vo', 'lang': 'vo', 'height': 1080, 'order': 0},
              {'path': 'vf', 'lang': 'vf', 'height': 1080, 'order': 1},
              {'path': 'cam', 'lang': 'vf', 'height': 1080, 'cam': True, 'order': 2}]
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: sources.Prefs(lang_order=0, block_cam=True))
    paths = [c['path'] for c in player.rerank(cached)]
    assert paths[0] == 'vf' and 'cam' not in paths
    assert all('score_key' not in c for c in player.rerank(cached))


# --- Torrent qui ne part pas : rien d'Elementum n'est attendu ensuite ----------------------

def test_failed_torrents_forget_the_pending_title(home, monkeypatch):
    class _Watcher(object):
        def play(self, url, item):
            pass
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    for name in ('set_loading', 'clear_loading'):
        monkeypatch.setattr(player, name, lambda *a, **k: None)
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda *a, **k: None)
    monkeypatch.setattr(player, '_wait_for_torrent', lambda watcher, **kw: False)
    assert player._play_torrents(None, [{'play': 'plugin://plugin.video.elementum/play?uri=x'}],
                                 {'key': 'movie:1', 'title': 'Film'}) is False
    assert home.getProperty(player.ELEMENTUM_PENDING) == ''


def test_back_during_torrent_buffering_is_not_a_failure(home, monkeypatch):
    # La fenêtre de mise en mémoire d'Elementum fermée juste après une touche : c'est Retour.
    class _Watcher(object):
        started = error = False

        def is_running(self):
            return False
    clock = [1000.0]
    monkeypatch.setattr(player.time, 'time', lambda: clock[0])

    class _Monitor(object):
        def abortRequested(self):
            return False

        def waitForAbort(self, seconds):
            clock[0] += seconds
            return False
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor())
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    monkeypatch.setattr(player.xbmc, 'getGlobalIdleTime', lambda: 2, raising=False)
    outcome = {}
    assert player._wait_for_torrent(_Watcher(), outcome=outcome) is False and outcome.get('stopped')
    monkeypatch.setattr(player.xbmc, 'getGlobalIdleTime', lambda: 300, raising=False)    # personne n'a touché
    outcome = {}
    assert player._wait_for_torrent(_Watcher(), outcome=outcome) is False and not outcome.get('stopped')


def test_torrent_loop_stops_without_trying_the_next_after_back(home, monkeypatch):
    class _Watcher(object):
        def play(self, url, item):
            pass
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    for name in ('set_loading', 'clear_loading'):
        monkeypatch.setattr(player, name, lambda *a, **k: None)
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a: True)
    tried = []

    def wait(watcher, outcome=None, **kw):
        tried.append(1)
        outcome['stopped'] = True
        return False
    monkeypatch.setattr(player, '_wait_for_torrent', wait)
    state = {}
    entries = [{'play': 'plugin://plugin.video.elementum/play?uri=%d' % n} for n in range(3)]
    assert player._play_torrents(None, entries, {'key': 'movie:1', 'title': 'Film'}, state=state) is False
    assert tried == [1] and state.get('told')


def test_resume_question_is_not_asked_twice():
    text = open(os.path.join(LIB, 'player.py'), encoding='utf-8').read()
    assert 'play_work(-1, params, resume_at=resume_at)' in text
    assert re.search(r'def _play_work\(handle, params, kodi_resume_flag=False, manual=False, resume_at=None, '
                     r'skip_link=None\)', text)


# --- Extension TV étrangère : pas éteinte pour des échecs anciens ---------------------------

LOG = '2026-12-14 19:43:%02d.876 T:5574 error <general>: AddOnLog: pvr.hts: %s'


def _guard(home, monkeypatch, playing=False):
    off = []
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(kodi, 'playing', lambda: playing)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon: True)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: off.append(params['addonid']))
    monkeypatch.setattr(problems, 'addon_name', lambda addon: addon)
    monkeypatch.setattr(problems, 'note_fix', lambda text: None)
    return off


def test_tv_addon_that_reconnected_is_left_alone(home, monkeypatch):
    off = _guard(home, monkeypatch)
    lines = [LOG % (s, 'Unable to connect to 192.168.1.2') for s in (1, 2, 3)]
    lines.append(LOG % (4, 'Connected to 192.168.1.2, version 4.2'))
    assert problems.check_foreign_pvr(lines) == [] and off == []


def test_old_failures_are_not_counted_twice(home, monkeypatch):
    off = _guard(home, monkeypatch)
    first = [LOG % (s, 'Unable to connect') for s in (1, 2)]
    assert problems.check_foreign_pvr(first) == []
    later = first + [LOG % (9, 'Unable to connect')]           # un seul échec nouveau
    assert problems.check_foreign_pvr(later) == [] and off == []


def test_tv_guard_waits_while_something_plays(home, monkeypatch):
    off = _guard(home, monkeypatch, playing=True)
    assert problems.check_foreign_pvr([LOG % (s, 'Unable to connect') for s in (1, 2, 3)]) == []
    assert off == []


# --- Profils : au démarrage, ajouter ou modifier demande le code du profil principal -----------

class _Screen(object):
    answers = []

    @classmethod
    def create(cls, profiles=None, current=None):
        return cls()

    def doModal(self):
        self.result = _Screen.answers.pop(0) if _Screen.answers else 'cancel'


def _picker(tmp_path, monkeypatch, pins):
    import types
    import raketa
    fake = types.SimpleNamespace(ProfilesScreen=_Screen)
    monkeypatch.setitem(sys.modules, 'raketa.windows', fake)
    monkeypatch.setattr(raketa, 'windows', fake, raising=False)
    people = profiles.Profiles(str(tmp_path / 'profiles.json'), 'Moi')
    people.update(profiles.MAIN, pin='1234')
    people.add('Mia', kids=True)
    monkeypatch.setattr(profiles, 'store', lambda: people)
    monkeypatch.setattr(profiles, 'active_id', lambda: profiles.MAIN)
    monkeypatch.setattr(profiles, 'publish', lambda: None)
    asked, changed = [], []
    monkeypatch.setattr(profiles, '_ask_pin', lambda profile: asked.append(profile.get('id')) or pins.pop(0))
    monkeypatch.setattr(profiles, 'add', lambda owner_ok=False: changed.append(('add', owner_ok)))
    monkeypatch.setattr(profiles, 'manage', lambda owner_ok=False: changed.append(('manage', owner_ok)))
    return asked, changed


def test_child_cannot_add_a_profile_at_startup_without_the_code(tmp_path, monkeypatch, home):
    asked, changed = _picker(tmp_path, monkeypatch, pins=[False, False])
    _Screen.answers = ['add', 'manage', 'cancel']
    monkeypatch.setattr(profiles, 'active', lambda: {'id': profiles.MAIN})     # (Retour : pas de code)
    profiles._choose(startup=True)
    assert changed == [] and asked[:2] == [profiles.MAIN, profiles.MAIN]


def test_owner_code_once_then_add_and_manage(tmp_path, monkeypatch, home):
    asked, changed = _picker(tmp_path, monkeypatch, pins=[True, True])
    _Screen.answers = ['add', 'manage', 'cancel']
    monkeypatch.setattr(profiles, 'active', lambda: {'id': profiles.MAIN})
    profiles._choose(startup=True)
    assert changed == [('add', True), ('manage', True)] and asked.count(profiles.MAIN) <= 2


# --- Places vStream laissées par un Kodi fermé net ------------------------------------------

def test_slot_of_a_previous_kodi_is_freed_at_once(tmp_path):
    from raketa import gate
    for index in range(2):
        (tmp_path / ('slot%d' % index)).write_text('%d.1.0' % (os.getpid() + 1))   # autre processus
    slot = gate.Slot(str(tmp_path), places=2, wait=0.0)
    assert slot.acquire() is True
    slot.release()
    (tmp_path / 'slot0').write_text('%d.1.0' % os.getpid())                         # ce Kodi-ci
    (tmp_path / 'slot1').write_text('%d.2.0' % os.getpid())
    assert gate.Slot(str(tmp_path), places=2, wait=0.0).acquire() is False


# --- Redémarrage proposé : jamais par-dessus une vidéo repartie -----------------------------

def test_restart_waits_when_a_video_started_under_the_question(home, monkeypatch):
    from raketa import updater
    restarted = []
    monkeypatch.setattr(updater, 'restart_soft', lambda reload_skin=False: restarted.append(1))
    monkeypatch.setattr(updater, 'news_text', lambda: '')
    monkeypatch.setattr(updater, 'T', lambda number: {33216: '%s → %s', 33217: '%s'}.get(number, ''))
    monkeypatch.setattr(kodi, 'playing', lambda: True)

    class _Dialog(object):
        def yesno(self, *a, **k):
            return True
    monkeypatch.setattr(updater.xbmcgui, 'Dialog', _Dialog, raising=False)
    assert updater.ask_restart('2.15.2', '2.15.1', reload_skin=True) is False
    assert restarted == [] and home.getProperty(updater.PENDING) == '2.15.2'


def test_service_holds_the_question_while_reconnecting():
    text = open(os.path.join(LIB, 'service.py'), encoding='utf-8').read()
    assert "getattr(self, 'reconnecting', False)" in text


# --- Téléchargements -------------------------------------------------------------------------

def test_two_titles_with_the_same_name_get_two_files():
    from raketa import downloads
    us = downloads.safe_name({'kind': 'episode', 'show': 'The Office', 'season': 1, 'episode': 1, 'tmdb': 2316})
    uk = downloads.safe_name({'kind': 'episode', 'show': 'The Office', 'season': 1, 'episode': 1, 'tmdb': 2996})
    assert us != uk and us.startswith('The Office - S01E01')


def test_parts_started_before_keep_going(tmp_path):
    from raketa import downloads
    (tmp_path / 'Dune (2021).mp4.part').write_bytes(b'x' * 10)
    downloads.adopt_parts(str(tmp_path), 'Dune (2021)', 'Dune (2021) [438631]')
    assert (tmp_path / 'Dune (2021) [438631].mp4.part').exists()


def test_a_cut_in_the_middle_of_a_read_is_retried():
    from raketa import downloads
    import http.client
    calls = []

    class _Response(object):
        def __init__(self):
            self.left = [b'data', b'']

        def read(self, size=-1):
            calls.append(1)
            if len(calls) == 1:
                raise http.client.IncompleteRead(b'abc', 100)
            return self.left.pop(0)

        def close(self):
            pass
    original, sleep = downloads._open, downloads.time.sleep
    downloads._open = lambda url, headers: _Response()
    downloads.time.sleep = lambda seconds: None
    try:
        assert downloads.Fetcher(None, 'k', lambda: False)._segment('http://x/1.ts', {}) == b'data'
    finally:
        downloads._open, downloads.time.sleep = original, sleep


# --- Comptes premium, partage, listes (audit C) ----------------------------------------------

class _Mem(object):
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, '')

    def put(self, key, value):
        self.values[key] = value or ''

    def put_all(self, values):
        self.values.update(values)


@pytest.mark.parametrize('status,data', [(503, {}), (429, {'error': 'too_many'}), (502, None), (404, {})])
def test_a_server_problem_is_not_a_refused_key(monkeypatch, status, data):
    from raketa import debrid
    monkeypatch.setattr(debrid, 'http', lambda *a, **k: (status, data or {}))
    monkeypatch.setattr(debrid, 'settings', _Mem(ad_token='KEY', pm_token='KEY', tb_token='KEY'))
    for provider in debrid.PROVIDERS[1:]:
        if provider.key not in ('ad', 'pm', 'tb'):
            continue
        with pytest.raises(IOError):
            provider.account()                     # « injoignable » : la clé reste enregistrée


def test_a_refused_key_still_reads_as_refused(monkeypatch):
    from raketa import debrid
    monkeypatch.setattr(debrid, 'http', lambda *a, **k: (401, {'error': 'bad token'}))
    monkeypatch.setattr(debrid, 'settings', _Mem(tb_token='KEY'))
    provider = [p for p in debrid.PROVIDERS if p.key == 'tb'][0]
    assert provider.account() is None


def test_real_debrid_maintenance_comes_back_before_the_token_expires(monkeypatch):
    from raketa import debrid
    memory = _Mem(rd_refresh='R', rd_client_secret='S', rd_expires=str(1000 + 3000))
    monkeypatch.setattr(debrid, 'settings', memory)
    assert debrid.next_maintain(3 * 3600, now=1000) == 3000 - debrid.SOON     # pas dans 3 h
    memory.put('rd_expires', str(1000 + 30 * 24 * 3600))
    assert debrid.next_maintain(3 * 3600, now=1000) == 3 * 3600
    memory.put('rd_expires', '900')
    assert debrid.next_maintain(3 * 3600, now=1000) == 300                    # jamais en boucle
    memory.put('rd_refresh', '')
    assert debrid.next_maintain(3 * 3600, now=1000) == 3 * 3600               # pas de Real-Debrid


def test_github_rate_limit_keeps_the_box_linked(monkeypatch):
    memory = _Mem(sync_token='TOKEN')
    monkeypatch.setattr(sync, 'settings', memory)
    monkeypatch.setattr(sync, '_keep', lambda values: None)
    monkeypatch.setattr(sync, 'http', lambda *a, **k: (403, {'message': 'rate limit'}, {'retry-after': '60'}))
    assert sync._still_logged_in() == ''
    assert memory.get('sync_token') == 'TOKEN'
    monkeypatch.setattr(sync, 'http', lambda *a, **k: (401, {'message': 'Bad credentials'}, {}))
    assert sync._still_logged_in() == ''
    assert memory.get('sync_token') == ''


def test_continue_row_menu_names_the_show_and_its_number():
    # Le menu de l'appui long fabrique « Série S01E02 » depuis tvshowtitle, saison, épisode et tmdb :
    # la rangée « Continuer » doit les lui donner (sinon « Dark S01E02 S00E00 » sans numéro TMDB).
    source = open(os.path.join(LIB, 'router.py'), encoding='utf-8').read()
    start = source.index('def list_continue')
    block = source[start:source.index('\ndef ', start + 10)]
    for field in ("'tvshowtitle': entry.get('show')", "'tmdb': entry.get('tmdb')",
                  "'season': entry.get('season')", "'episode': entry.get('episode')"):
        assert field in block, field


def test_next_page_keeps_the_anime_flag():
    source = open(os.path.join(LIB, 'router.py'), encoding='utf-8').read()
    start = source.index("item = xbmcgui.ListItem(T(32344))")
    assert "an=params.get('an', '')" in source[start:start + 500]


def test_elementum_and_search_episodes_carry_the_show_number():
    from raketa import catalog
    item = {'label': 'Episode 2', 'path': 'plugin://plugin.video.elementum/show/70523/season/1/episode/2/links/Dark',
            'showtitle': 'Dark', 'title': 'Episode 2'}
    out = catalog.convert(item)
    if out and out.get('kind') == 'episode':
        assert out.get('tmdb') == '70523'


def test_unfollowing_a_profile_removes_its_lists(tmp_path, monkeypatch, home):
    from raketa import providers, store
    lists = store.JsonDict(str(tmp_path / 'trakt_lists.json'))
    monkeypatch.setattr(providers, 'trakt_store', lambda: lists)
    monkeypatch.setattr(providers, 'refresh_row', lambda: None)
    monkeypatch.setattr(kodi, 'T', lambda number: '%s %s')
    lists.set('users/bob/lists', {'path': 'users/bob/lists', 'profile': True, 'name': 'bob', 'added': 1})
    lists.set('lists/5', {'path': 'lists/5', 'id': '5', 'name': 'Netflix', 'origin': 'users/bob/lists'})
    lists.set('lists/7', {'path': 'lists/7', 'id': '7', 'name': 'Mine'})
    providers.remove_trakt_list('users/bob/lists')
    assert providers.trakt_profiles() == []
    assert [item['path'] for item in providers.trakt_lists()] == ['lists/7']


def test_a_missing_tmdb_card_is_not_asked_again_at_once(tmp_path, monkeypatch):
    from raketa import suggest
    import xbmcaddon
    calls = []

    def fail(*a, **k):
        calls.append(1)
        raise IOError('no network')

    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(suggest, 'fetch_details', fail)

    class _Addon(object):
        def __init__(self, *a):
            pass

        def getSetting(self, key):
            return 'KEY'

    monkeypatch.setattr(xbmcaddon, 'Addon', _Addon)
    assert suggest.details_for('movie', '123') == {}
    assert suggest.details_for('movie', '123') == {}
    assert len(calls) == 1
