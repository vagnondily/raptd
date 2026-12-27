# -*- coding: utf-8 -*-
"""2.24 : installation et démarrage. L'assistant attend la fin des questions de Kodi, « Qui regarde ? »
survit à une mise à jour, les rangées nouvelles arrivent sans redémarrer Kodi, une première installation
n'est pas annoncée comme une mise à jour, et quelques fenêtres du skin."""
import os
import re
import sys
import types
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401

import xbmc  # noqa: E402
import xbmcgui  # noqa: E402

from raketa import (extensions, kodi, lgtorrent, lists, marks, partners, perf, player, profiles,  # noqa: E402
                    recover, service, setup, updater)

FIXTURES = (home, settings)
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')
ASK = 'RunPlugin(plugin://plugin.video.raketaflow/?a=profiles&startup=1)'
RAKETA = 'skin.raketaflow'


@pytest.fixture
def screen(monkeypatch, home):  # noqa: F811
    """L'écran de Kodi : fenêtres ouvertes, apparence active, commandes lancées, horloge."""
    state = types.SimpleNamespace(open=set(), skin=RAKETA, ran=[], now=1000.0, home=home, on_wait=lambda: None)

    def visible(cond):
        return any(name in cond for name in state.open)
    monkeypatch.setattr(xbmc, 'getCondVisibility', visible, raising=False)
    monkeypatch.setattr(xbmc, 'getSkinDir', lambda: state.skin, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda cmd, *a: state.ran.append(cmd), raising=False)
    monkeypatch.setattr(service.time, 'monotonic', lambda: state.now)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'T', lambda sid: '<%s>' % sid)
    monkeypatch.setattr(service, 'T', kodi.T)
    monkeypatch.setattr(partners, '_downloading', lambda window=8: False)
    return state


class _Monitor(object):
    def __init__(self, state, stop_at=None, step=None):
        self.state, self.stop_at, self.step = state, stop_at, step

    def abortRequested(self):
        return self.stop_at is not None and self.state.now >= self.stop_at

    def waitForAbort(self, seconds):
        self.state.now += seconds
        if self.state.now > 2000:
            pytest.fail('le service attend toujours')
        if self.step:
            self.step()
        return self.abortRequested()


def _service(monitor=None):
    svc = service.Service.__new__(service.Service)
    svc.monitor, svc.session, svc.media_since = monitor, None, 0
    return svc


# --- 8.1 : l'assistant n'arrive plus sur une question de Kodi ---------------------------------------

def _offers(monkeypatch, turns):
    """Moments où l'assistant est proposé ; `turns` : (secondes, avant ce tour)."""
    offered, svc = [], _service()
    monkeypatch.setattr(setup, 'first_run_check', lambda: offered.append(now[0]))
    now = [0]
    for now[0], before in turns:
        before()
        if not svc.setup_offered:
            svc._offer_setup(float(now[0]))
    return offered


def test_the_assistant_waits_for_the_questions_of_kodi(monkeypatch, screen, settings):  # noqa: F811
    def is_open(*names):
        return lambda: screen.open.clear() or screen.open.update(names)
    turns = [(15, is_open('yesnodialog')), (20, is_open('yesnodialog')), (25, is_open()),
             (30, is_open('System.HasActiveModalDialog')), (35, is_open()), (40, is_open()), (45, is_open())]
    assert _offers(monkeypatch, turns) == [40]            # libre deux tours de suite, une seule fois


def test_the_assistant_waits_for_the_skin_but_not_for_ever(monkeypatch, screen, settings):  # noqa: F811
    screen.skin = 'skin.estuary'
    nothing = (lambda: None)
    assert _offers(monkeypatch, [(n, nothing) for n in range(15, 120, 5)]) == [95]

    def arrives():
        screen.skin = RAKETA
    assert _offers(monkeypatch, [(15, nothing), (20, nothing), (25, arrives), (30, nothing)]) == [30]


def test_a_box_already_set_up_never_sees_the_assistant(monkeypatch, screen, settings):  # noqa: F811
    settings['setup_done'] = True
    monkeypatch.setattr(kodi, 'setting_bool', lambda name, default=False: bool(settings.get(name, default)))
    monkeypatch.setattr(setup, 'unfinished', lambda: None)
    svc = _service()
    monkeypatch.setattr(setup, 'first_run_check', lambda: pytest.fail('assistant rouvert'))
    svc._offer_setup(15.0)
    assert svc.setup_offered


def test_an_interrupted_installation_goes_on_once_the_screen_is_free(monkeypatch, screen, settings):  # noqa: F811
    settings['setup_done'] = True
    monkeypatch.setattr(kodi, 'setting_bool', lambda name, default=False: bool(settings.get(name, default)))
    monkeypatch.setattr(setup, 'unfinished', lambda: {'groups': ['core'], 'language': 'fr', 'tries': 0})
    asked = []
    monkeypatch.setattr(setup, 'first_run_check', lambda: asked.append(1))
    monkeypatch.setattr(service, '_screen_free', lambda waited: True)
    monkeypatch.setattr(setup, 'installing', lambda: False)
    svc = _service()
    svc._offer_setup(15.0)
    assert not asked
    svc._offer_setup(21.0)
    assert asked and svc.setup_offered
    monkeypatch.setattr(setup, 'installing', lambda: True)       # service relancé pendant l'installation
    svc = _service()
    svc._offer_setup(15.0)
    assert svc.setup_offered and len(asked) == 1


def test_the_service_asks_through_the_free_screen_check():
    source = open(service.__file__, encoding='utf-8').read()
    loop = source[source.index('    def _run_loop('):source.index('    def _offer_setup(')]
    assert '_offer_setup(waited)' in loop and 'first_run_check' not in loop


@pytest.mark.parametrize('seconds, kept', [(0.0, None), (0.4, None), (3.0, 'true')])
def test_a_no_given_by_kodi_itself_is_not_a_refusal(monkeypatch, screen, seconds, kept):
    saved = {}

    class Dialog(object):
        def yesno(self, *a, **k):
            screen.now += seconds
            return False
    monkeypatch.setattr(xbmcgui, 'Dialog', Dialog, raising=False)
    monkeypatch.setattr(kodi, 'webos', lambda: False)
    monkeypatch.setattr(kodi, 'set_setting', lambda name, value: saved.update({name: value}))
    setup.setup(first=True)
    assert saved.get('setup_done') == kept


# --- 8.2 : « Qui regarde ? » et une mise à jour ------------------------------------------------------

@pytest.fixture
def boot(monkeypatch, screen):
    def nop(*args, **kwargs):
        return None
    for module, name in ((perf, 'detect_touch'), (perf, 'detect_pointer'), (lgtorrent, 'publish'),
                         (marks, 'publish_revision'), (lists, 'publish'), (extensions, 'publish_rows'),
                         (profiles, 'publish'), (service, '_publish_trakt'), (service, '_publish_rows'),
                         (kodi, 'set_activity'), (player, 'publish_continue_flag'), (player, 'publish_shows'),
                         (player, 'publish_new_episodes'), (player, 'clear_next'), (player, 'clear_loading')):
        monkeypatch.setattr(module, name, nop)
    monkeypatch.setattr(profiles, 'asks_at_startup', lambda: True)
    monkeypatch.setattr(recover, 'safe_mode', lambda now=None: False)
    monkeypatch.setattr(service.Service, '_warm_home', nop)
    return screen


def _start(state, stop_at=None, step=None):
    _service(_Monitor(state, stop_at, step))._start_up(0.0)


def test_an_update_during_the_question_does_not_open_home_without_an_answer(boot):
    def question():
        boot.open.add('raketa-profiles.xml')
    _start(boot, stop_at=1010, step=question)             # Kodi arrête le service : nouvelle version
    assert boot.ran == [ASK]
    for name in (service.BOOT_DONE, 'raketa.profile.done'):
        assert not boot.home.getProperty(name)             # personne n'a répondu
    assert boot.home.getProperty(profiles.PICKING)

    # Le nouveau service : la question est encore là, il l'attend sans l'ouvrir en double.
    def chosen():
        if boot.now > 1020:
            boot.open.clear()
            boot.home.clearProperty(profiles.PICKING)
    boot.ran.clear()
    _start(boot, step=chosen)
    assert boot.ran == [] and boot.home.getProperty(service.BOOT_DONE) == '1'


def test_a_question_taken_away_with_the_skin_is_asked_again(boot):
    def skin_replaced():
        if ASK in boot.ran and boot.now < 1003:
            boot.open.add('raketa-profiles.xml')
        elif len(boot.ran) == 1:
            boot.open.clear()                              # l'apparence est retirée, la question avec
            if boot.now > 1030:
                boot.home.setProperty(recover.SKIN_BEAT, '1')      # revenue
        elif len(boot.ran) == 2:
            boot.home.clearProperty(profiles.PICKING)
    _start(boot, step=skin_replaced)
    assert boot.ran == [ASK, ASK] and boot.now > 1030      # pas tant que l'apparence manque
    assert boot.home.getProperty(service.BOOT_DONE) == '1'


def test_the_code_typed_after_the_choice_is_not_a_lost_question(boot):
    def typing():
        boot.home.setProperty(recover.SKIN_BEAT, '1')
        boot.open.clear()
        boot.open.add('raketa-profiles.xml' if boot.now < 1005 else 'System.HasActiveModalDialog')
        if boot.now > 1100:
            boot.home.clearProperty(profiles.PICKING)
    _start(boot, step=typing)
    assert boot.ran == [ASK]


# --- 8.4 : rangées d'une nouvelle version, sans redémarrer Kodi --------------------------------------

def test_a_restarted_service_publishes_the_rows_again(monkeypatch, screen):
    done = []
    for module, name in ((player, 'publish_continue_flag'), (player, 'publish_shows'),
                         (player, 'publish_new_episodes'), (lists, 'publish'), (extensions, 'publish_rows'),
                         (service, '_publish_trakt'), (service, '_publish_rows')):
        def job(name=name):
            done.append(name)
            if name == 'publish_shows':
                raise ValueError('un fichier abîmé ne retient pas les autres')
        monkeypatch.setattr(module, name, job)
    monkeypatch.setattr(service, '_spawn', lambda work: work())
    _service(_Monitor(screen))._publish_again()
    assert done == ['publish_continue_flag', 'publish_shows', 'publish_new_episodes', 'publish', 'publish_rows',
                    '_publish_trakt', '_publish_rows']
    assert screen.now == 1000 + service.UPDATE_CALM and screen.ran == []       # le réseau après le calme
    source = open(service.__file__, encoding='utf-8').read()
    run = source[source.index('    def run(self):'):source.index('    def _sync_if_due(')]
    assert re.search(r'if restarted:\n\s+self\._adopt_playback\(\)\n\s+self\._publish_again\(\)', run)


# --- 8.5 : première installation ---------------------------------------------------------------------

def test_the_skin_arriving_after_the_plugin_is_not_an_update(monkeypatch, tmp_path, home):  # noqa: F811
    plugin, skin = updater.IDS
    monkeypatch.setattr(updater, '_seen_path', lambda: str(tmp_path / 'versions.json'))
    monkeypatch.setattr(updater, 'publish', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    from raketa import crashwatch
    monkeypatch.setattr(crashwatch, 'read_flag', lambda: {})
    now = {plugin: '2.24.0', skin: ''}
    monkeypatch.setattr(updater, 'current_versions', lambda: dict(now))
    assert updater.note_update(False, setup_done=False) is None
    now[skin] = '2.24.0'                                  # Kodi installe l'apparence ensuite
    assert updater.note_update(True, setup_done=True) is None
    assert not home.getProperty(updater.PENDING)
    # Une vraie mise à jour, relue pendant que Kodi remplace l'apparence, est toujours annoncée.
    now[skin] = ''
    assert updater.note_update(True, setup_done=True) is None
    assert updater.read_seen() == {plugin: '2.24.0', skin: '2.24.0'}
    now[skin] = '2.25.0'
    assert updater.note_update(True, setup_done=True) == ('2.24.0', '2.25.0')


# --- 8.6 : profil actif passé en Enfants --------------------------------------------------------------

@pytest.mark.parametrize('which, choice, reloaded', [(0, 1, True), (0, 3, False), (1, 1, False)])
def test_home_follows_the_kids_switch_of_the_active_profile(monkeypatch, tmp_path, screen, which, choice, reloaded):
    store = profiles.Profiles(str(tmp_path / 'profiles.json'), 'Moi')
    other = store.add('Autre', False)
    monkeypatch.setattr(profiles, 'store', lambda: store)
    monkeypatch.setattr(profiles, 'active_id', lambda: profiles.MAIN)
    monkeypatch.setattr(profiles, 'publish', lambda: None)
    monkeypatch.setattr(kodi, 'monitor', lambda: None)
    done, picks = [], [which, choice, -1]

    class Dialog(object):
        def select(self, *a, **k):
            return picks.pop(0)

    class Thread(object):
        def __init__(self, target, args=()):
            self.start = lambda: target(*args)
    import threading
    monkeypatch.setattr(threading, 'Thread', Thread)
    monkeypatch.setattr(xbmcgui, 'Dialog', Dialog, raising=False)
    monkeypatch.setattr(profiles, 'refresh_rows', lambda: done.append('rows'))
    monkeypatch.setattr(profiles, 'reload_home', lambda tries=30: done.append('home'))
    profiles.manage(owner_ok=True)
    assert picks == [] and done == (['rows', 'home'] if reloaded else [])
    assert bool(store.get(profiles.MAIN if which == 0 else other['id']).get('kids')) == (choice == 1)


# --- Fenêtres du skin ----------------------------------------------------------------------------------

def _xml(name):
    return ET.parse(os.path.join(SKIN, name)).getroot()


def test_restart_kodi_is_not_offered_on_a_tv_that_cannot_do_it():
    root = _xml('DialogButtonMenu.xml')
    restart = [i for i in root.iter('item') if i.findtext('onclick') == 'RestartApp()'][0]
    assert restart.findtext('visible') == '!System.Platform.Android + !System.Platform.WebOS'
    notes = dict((c.findtext('visible'), c.findtext('label')) for c in root.iter('control')
                 if c.get('type') == 'label' and c.findtext('visible'))
    assert notes == {'System.Platform.Android': '$LOCALIZE[31209]', 'System.Platform.WebOS': '$LOCALIZE[31375]'}


def test_the_second_font_set_has_every_font_and_changes_nothing_by_default():
    default, other = _xml('Font.xml').findall('fontset')
    assert default.get('id') == 'Default' and other.get('id') == 'Arial'

    def sizes(node):
        return [(f.findtext('name'), f.findtext('size')) for f in node.findall('font')]
    assert sizes(default) == sizes(other)
    assert set(f.findtext('filename') for f in other.findall('font')) == {'arial.ttf'}      # fourni par Kodi
    assert all(f.findtext('filename').startswith('Inter-') for f in default.findall('font'))
    for a, b in zip(default.findall('font'), other.findall('font')):
        assert (b.findtext('style') == 'bold') == ('Regular' not in a.findtext('filename'))


def test_the_subtitle_badge_fits_and_does_not_cover_the_name():
    ImageFont = pytest.importorskip('PIL.ImageFont')
    font = ImageFont.truetype(os.path.join(ROOT, 'skin.raketaflow', 'fonts', 'Inter-Regular.ttf'), 20)
    root = _xml('DialogSubtitles.xml')
    names = [c for c in root.iter('control') if c.findtext('label') == '$INFO[ListItem.Label2]']
    badges = [c for c in root.iter('control') if c.findtext('label') == '$VAR[SubtitleBadges]']
    assert len(names) == 3 and len(badges) == 2
    for badge in badges:
        assert int(badge.findtext('width')) >= font.getlength('SYNCHRO  ·  SME')
        for name in names:
            assert int(name.findtext('left')) + int(name.findtext('width')) <= int(badge.findtext('left'))


def test_the_guide_window_says_and_does_something():
    buttons = [c for c in _xml('DialogPVRGuideControls.xml').iter('control') if c.get('type') == 'button']
    assert len(buttons) == 12
    actions = [b.findall('onclick')[-1].text for b in buttons]
    assert len(set(actions)) == 12 and all(re.match(r'PVR\.EpgGridControl\([-+\w]+\)$', a) for a in actions)
    for button in buttons:
        assert re.match(r'\$LOCALIZE\[19\d{3}\]$', button.findtext('label'))
        assert button.findtext('pulseonselect') == 'false'
        assert button.find('onclick').text == 'Dialog.Close(PVRGuideControls,true)'      # on voit le guide bouger
