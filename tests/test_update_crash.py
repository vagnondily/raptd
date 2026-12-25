# -*- coding: utf-8 -*-
"""Tests 2.17.2 (sans Kodi) : Kodi planté ou écran noir après une mise à jour automatique.

Pendant une mise à jour, Kodi retire l'apparence (écran noir), installe d'abord ses dépendances,
puis la remet. L'apparence exigeait la version exacte de l'extension : Kodi attendait, écran noir,
la fin de l'installation de l'extension (téléchargement, arrêt du service…). L'ancien service
mettait plus de 5 s à s'arrêter (Kodi le tuait), puis Raketa Flow rechargeait l'apparence une
seconde fois. python3 -m pytest tests"""
import os
import sys
import threading
import time
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import test_sound_and_startup  # noqa: E402  (xbmc.Player factice pour player.py, importé par service)
from raketa import crashwatch, kodi, recover, updater  # noqa: E402
from test_tv_update import _Home  # noqa: E402

PLAYER_STUB = test_sound_and_startup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --- Apparence : jamais suspendue à l'installation de l'extension ----------------------------

def test_the_skin_does_not_wait_for_the_new_plugin_version():
    skin = ET.parse(os.path.join(ROOT, 'skin.raketaflow', 'addon.xml')).getroot()
    plugin = ET.parse(os.path.join(ROOT, 'plugin.video.raketaflow', 'addon.xml')).getroot()
    needed = [item.get('version') for item in skin.iter('import')
              if item.get('addon') == 'plugin.video.raketaflow']
    assert needed == ['2.0.0']
    assert updater.version_key(needed[0]) < updater.version_key(plugin.get('version'))


def test_the_skin_gives_a_sign_of_life_that_the_service_can_clear():
    timers = ET.parse(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Timers.xml')).getroot()
    beat = [timer for timer in timers if timer.findtext('name') == 'raketa_skin_beat']
    assert len(beat) == 1
    assert beat[0].findtext('start') == 'String.IsEmpty(Window(Home).Property(%s))' % recover.SKIN_BEAT
    assert beat[0].findtext('onstart') == 'SetProperty(%s,1,home)' % recover.SKIN_BEAT
    # Arrêt au bout d'une seconde quoi qu'il arrive : un signe effacé juste après le départ ne
    # bloque plus le minuteur (sinon faux écran noir réparé après chaque mise à jour).
    assert beat[0].findtext('stop') == 'Integer.IsGreater(Skin.TimerElapsedSecs(raketa_skin_beat),0)'


# --- Arrêt rapide : Kodi tue le service qui met plus de 5 s à s'arrêter ----------------------

def test_the_freeze_watch_threads_end_at_once_when_kodi_stops(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    aborting = [False]
    watch = recover.FreezeWatch(lambda: aborting[0], probe=lambda: None, quit=lambda: None,
                                note=lambda s, c: None, quit_wanted=lambda: False)
    before = set(threading.enumerate())
    watch.start()
    mine = [thread for thread in threading.enumerate() if thread not in before]
    assert len(mine) == 2
    time.sleep(0.3)                              # les deux fils sont dans leur attente (5 s et 2 s)
    aborting[0] = True
    begin = time.time()
    for thread in mine:
        thread.join(2)
    assert not any(thread.is_alive() for thread in mine)
    assert time.time() - begin < 1.0


def test_nap_wakes_up_in_small_steps_and_stops_early():
    steps = []
    stop = [False]

    def sleep(seconds):
        steps.append(seconds)
        if len(steps) == 3:
            stop[0] = True
    watch = recover.FreezeWatch(lambda: stop[0], probe=lambda: None, sleep=sleep, quit=lambda: None,
                                note=lambda s, c: None, quit_wanted=lambda: False)
    watch._nap(5)
    assert steps == [recover.NAP] * 3


def test_threads_still_running_at_the_end_are_waited_a_little_then_named(monkeypatch):
    from raketa import service
    logged = []
    monkeypatch.setattr(kodi, 'log', lambda text, *a: logged.append(text))
    quick = threading.Thread(target=time.sleep, args=(0.1,), name='rapide')
    slow_stop = threading.Event()
    slow = threading.Thread(target=slow_stop.wait, args=(5,), name='lent')
    quick.start()
    slow.start()
    try:
        begin = time.time()
        late = service._join_threads(0.5, threads=[quick, slow])
        assert [name.split(' : ')[0] for name in late] == ['lent'] and 'threading.py' in late[0]   # et où il en est
        assert time.time() - begin < 1.5
        assert logged and 'lent' in logged[-1]
    finally:
        slow_stop.set()
        slow.join()


# --- Écran noir : apparence absente pendant qu'on appuie sur la télécommande -----------------

def test_the_skin_is_reloaded_only_when_someone_waits_in_front_of_a_black_screen():
    lost = 1000.0
    rescue = recover.skin_rescue
    assert rescue(0, 2000, idle=1, playing=False, installing=False, last_try=0) == ''      # apparence là
    assert rescue(lost, lost + 10, idle=1, playing=False, installing=False, last_try=0) == ''  # trop tôt
    assert rescue(lost, lost + 40, idle=1, playing=False, installing=False, last_try=0) == 'reload'
    assert rescue(lost, lost + 40, idle=600, playing=False, installing=False, last_try=0) == ''  # personne
    assert rescue(lost, lost + 40, idle=1, playing=True, installing=False, last_try=0) == ''
    assert rescue(lost, lost + 40, idle=1, playing=False, installing=True, last_try=0) == ''   # Kodi installe
    assert rescue(lost, lost + 40, idle=1, playing=False, installing=False, last_try=lost + 30) == ''
    assert rescue(lost, lost + 200, idle=1, playing=False, installing=False, last_try=lost + 30) == 'reload'


def test_recent_install_files_mean_kodi_is_still_installing(tmp_path):
    packages, temp = tmp_path / 'packages', tmp_path / 'temp'
    packages.mkdir()
    temp.mkdir()
    zipped = packages / 'skin.raketaflow-2.17.2.zip'
    zipped.write_bytes(b'zip')
    old = time.time() - 3600
    for path in (zipped, packages, temp):
        os.utime(str(path), (old, old))
    folders = [str(packages), str(temp)]
    assert recover.installing_addons(folders=folders) is False
    os.utime(str(zipped), None)                        # téléchargement en cours
    assert recover.installing_addons(folders=folders) is True
    assert recover.installing_addons(folders=[str(tmp_path / 'absent')]) is False


class _Clock(object):
    now = 10000.0


def _skin_service(monkeypatch, skin='skin.raketaflow', idle=2, playing=False, installing=False, has_skin=True):
    from raketa import service
    home = _Home()
    seen = {'builtin': [], 'notes': [], 'black': []}
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: seen['notes'].append(text))
    monkeypatch.setattr(kodi, 'playing', lambda: playing)
    monkeypatch.setattr(service, 'T', lambda number: '<%d>' % number)
    monkeypatch.setattr(service.xbmc, 'executebuiltin', lambda cmd, *a: seen['builtin'].append(cmd), raising=False)
    monkeypatch.setattr(service.xbmc, 'getSkinDir', lambda: skin, raising=False)
    monkeypatch.setattr(service.xbmc, 'getGlobalIdleTime', lambda: idle, raising=False)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility',
                        lambda cond: has_skin if 'HasAddon(skin.raketaflow)' in cond else False, raising=False)
    monkeypatch.setattr(recover, 'installing_addons', lambda now=None: installing)
    monkeypatch.setattr(recover, 'note_black', lambda seconds: seen['black'].append(int(seconds)))
    seen['away'] = []
    monkeypatch.setattr(recover, 'note_away', lambda away: seen['away'].append(away))
    svc = service.Service.__new__(service.Service)
    svc.skin_seen, svc.skin_lost, svc.skin_checked, svc.skin_tried = False, 0.0, 0.0, 0.0
    return svc, home, seen


def _beat(svc, home, now, alive):
    if alive:
        home.setProperty(recover.SKIN_BEAT, '1')       # l'apparence l'a remis
    svc._watch_skin(now)


def test_a_missing_skin_is_put_back_after_30_s_of_black_screen(monkeypatch):
    svc, home, seen = _skin_service(monkeypatch)
    _beat(svc, home, 100, alive=True)
    assert svc.skin_seen and home.getProperty(recover.SKIN_BEAT) == ''        # effacé pour le regard suivant
    _beat(svc, home, 110, alive=False)                                       # Kodi a retiré l'apparence
    assert svc.skin_lost == 110 and seen['builtin'] == []
    _beat(svc, home, 125, alive=False)
    assert seen['builtin'] == []                                             # Kodi installe peut-être
    _beat(svc, home, 145, alive=False)
    # Relue depuis le disque d'abord (installation ratée en route), puis rechargée.
    assert seen['builtin'] == ['UpdateLocalAddons', 'ReloadSkin()'] and seen['notes'] == ['<33434>']
    assert seen['black'][-1] == 35                                           # noté pour le rapport
    _beat(svc, home, 160, alive=True)                                        # revenue
    assert svc.skin_lost == 0 and seen['black'][-1] == 0


def test_a_service_restarted_while_the_skin_is_gone_still_repairs_it(monkeypatch):
    # Kodi relance le service pendant qu'il installe l'apparence : le nouveau service ne l'a jamais
    # vue lui-même, mais la propriété de l'accueil (gardée entre deux services) le dit.
    svc, home, seen = _skin_service(monkeypatch)
    _beat(svc, home, 100, alive=True)
    assert home.getProperty(recover.SKIN_SEEN) == '1'
    from raketa import service
    fresh = service.Service.__new__(service.Service)
    fresh.skin_seen, fresh.skin_lost, fresh.skin_checked, fresh.skin_tried = False, 0.0, 0.0, 0.0
    for now in (200, 210, 225, 245):
        _beat(fresh, home, now, alive=False)
    assert 'ReloadSkin()' in seen['builtin']


def test_a_skin_kodi_lost_is_not_announced_as_put_back(monkeypatch):
    # Installation ratée : l'apparence n'est plus connue de Kodi. Le rechargement montre au moins
    # l'apparence de Kodi, sans annoncer « apparence remise ».
    svc, home, seen = _skin_service(monkeypatch, has_skin=False)
    for now, alive in ((100, True), (110, False), (125, False), (145, False)):
        _beat(svc, home, now, alive)
    assert seen['builtin'] == ['UpdateLocalAddons', 'ReloadSkin()'] and seen['notes'] == []


def test_the_update_question_waits_for_the_skin(monkeypatch):
    from raketa import service
    svc = service.Service.__new__(service.Service)
    monkeypatch.setattr(service.xbmc, 'getSkinDir', lambda: 'skin.raketaflow', raising=False)
    svc.skin_beat_at = 0.0
    assert not svc._skin_shown(now=1000)                  # Kodi installe l'apparence : pas de question
    svc.skin_beat_at = 995.0
    assert svc._skin_shown(now=1000)
    monkeypatch.setattr(service.xbmc, 'getSkinDir', lambda: 'skin.estuary', raising=False)
    svc.skin_beat_at = 0.0
    assert svc._skin_shown(now=1000)                      # autre apparence : pas de signe à attendre


def test_nothing_is_done_with_an_old_skin_or_another_skin(monkeypatch):
    svc, home, seen = _skin_service(monkeypatch)
    for now in range(100, 400, 10):
        _beat(svc, home, now, alive=False)              # apparence 2.17.1 : jamais de signe de vie
    assert seen['builtin'] == [] and svc.skin_lost == 0
    svc, home, seen = _skin_service(monkeypatch, skin='skin.estuary')
    _beat(svc, home, 100, alive=True)
    for now in range(110, 400, 10):
        _beat(svc, home, now, alive=False)
    assert seen['builtin'] == []


def test_no_reload_while_kodi_installs_or_nobody_uses_the_remote(monkeypatch):
    for options in ({'installing': True}, {'idle': 900}, {'playing': True}):
        svc, home, seen = _skin_service(monkeypatch, **options)
        _beat(svc, home, 100, alive=True)
        for now in range(110, 400, 10):
            _beat(svc, home, now, alive=False)
        assert seen['builtin'] == [], options


def test_black_screen_is_explained_in_the_next_start_report(monkeypatch):
    monkeypatch.setattr(crashwatch, 'T', lambda number: '<%d>' % number + (' %s' if number in (33171, 33433) else ''))
    report = crashwatch.analyse(['2026-12-15 18:00:00.000 T:1 info <general>: x'],
                                {'running': True, 'beat': 0, 'black': 75})
    assert '<33433> 75' in report


# --- Après la mise à jour : pas de second rechargement de l'apparence ------------------------

def test_after_a_kodi_update_nothing_is_reloaded(monkeypatch):
    calls = []
    monkeypatch.setattr(updater.xbmc, 'executebuiltin', lambda cmd, *a: calls.append(cmd), raising=False)
    monkeypatch.setattr(updater.xbmc, 'getSkinDir', lambda: 'skin.raketaflow', raising=False)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    updater.restart_soft()
    assert 'ReloadSkin()' not in calls and 'Dialog.Close(all,true)' not in calls
    calls[:] = []
    updater.restart_soft(reload_skin=True)               # fichiers posés par Raketa Flow lui-même
    assert calls[-1] == 'ReloadSkin()'


def test_the_question_now_says_everything_is_already_applied(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    home.setProperty(updater.PENDING, '2.17.2')
    home.setProperty(updater.PENDING_FROM, '2.17.1')
    asked, shown, applied = [], [], []

    class _Dialog(object):
        answers = [True]                                 # « Nouveautés » (Oui)

        def yesno(self, heading, message, nolabel='', yeslabel='', defaultbutton=None):
            asked.append((message, nolabel, yeslabel))
            return self.answers.pop(0)

        def textviewer(self, heading, text):
            shown.append(text)
    monkeypatch.setattr(updater.xbmcgui, 'Dialog', _Dialog, raising=False)
    monkeypatch.setattr(updater, 'news_text', lambda: '2.17.2 : écran noir réparé.')
    monkeypatch.setattr(updater, 'restart_soft', lambda reload_skin=False: applied.append(reload_skin))
    monkeypatch.setattr(updater, 'T', lambda n: '<%d>' % n + (' %s → %s' if n == 33435 else ''))
    assert updater.ask_restart() is True
    assert asked[0] == ('<33435> 2.17.1 → 2.17.2', '<33437>', '<33219>')       # OK = Non : Retour ferme
    assert len(asked) == 1                           # (2.24) la question ne revient pas après les nouveautés
    assert shown == ['2.17.2 : écran noir réparé.'] and applied == [False]


# --- Relancé par une mise à jour : rien d'ouvert avant le retour de l'apparence --------------

def test_restarted_service_waits_for_the_skin_and_delays_heavy_work():
    text = open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa', 'service.py'),
                encoding='utf-8').read()
    run = text[text.index('    def run(self):'):text.index('    def _start_up(')]
    assert run.index('self._wait_for_skin(SKIN_WAIT)') < run.index('iptvkodi.resume_pvr()')
    loop = text[text.index('    def _loop(self):'):text.index('    def _wait_for_skin(')]
    assert 'calm = UPDATE_CALM if self.restarted else 0.0' in loop
    for start in ('next_scan = 90.0 + calm', 'next_debrid = 20.0 + calm', 'next_sync = 25.0 + calm',
                  'next_pvr = 45.0 + calm', 'waited >= 15.0 + calm'):
        assert start in loop, start
    assert '_join_threads(STOP_BUDGET)' in loop


def test_wait_for_skin_returns_as_soon_as_the_skin_answers(monkeypatch):
    from raketa import service
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    home.setProperty(recover.SKIN_BEAT, '1')                    # ancienne valeur : effacée d'abord
    waits, comes_back = [], [True]

    class _Monitor(object):
        def waitForAbort(self, seconds):
            waits.append(seconds)
            if len(waits) == 4 and comes_back[0]:
                home.setProperty(recover.SKIN_BEAT, '1')        # l'apparence est revenue
            return False
    svc = service.Service.__new__(service.Service)
    svc.monitor, svc.skin_seen = _Monitor(), False
    assert svc._wait_for_skin(20) is True and len(waits) == 4 and svc.skin_seen
    waits[:] = []
    comes_back[0] = False
    assert svc._wait_for_skin(3) is False and len(waits) == 6   # apparence d'avant 2.17.2 : 3 s au plus
