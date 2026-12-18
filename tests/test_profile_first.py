# -*- coding: utf-8 -*-
"""« Qui regarde ? » avant l'accueil (2.18.5). Sur une Mi Box 2, le service démarrait après les
10 s de l'écran d'ouverture : l'accueil s'ouvrait, on cliquait sur un film, puis la question des
profils arrivait par-dessus (et Kodi pouvait se bloquer). OK sur l'écran d'ouverture faisait pareil.
python3 -m pytest tests"""
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_elementum  # noqa: E402  (modules xbmc* factices)

import xbmc  # noqa: E402

from raketa import kodi, profiles  # noqa: E402

FAKES = test_elementum
HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.join(HERE, '..', 'skin.raketaflow', '1080i')
LIB = os.path.join(HERE, '..', 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import gen_sections  # noqa: E402


def _profiles(monkeypatch, tmp_path, count, ask=True):
    store = profiles.Profiles(str(tmp_path / 'profiles.json'), 'Moi')
    for n in range(count - 1):
        store.add('Profil %d' % n)
    monkeypatch.setattr(profiles, 'store', lambda: store)
    monkeypatch.setattr(kodi, 'setting_bool', lambda name, default=False: ask if name == 'profile_ask' else default)


def _skin(monkeypatch, has):
    calls = []
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda cond: has, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda cmd, *a: calls.append(cmd), raising=False)
    return calls


def test_the_skin_learns_that_the_profile_question_will_come(monkeypatch, tmp_path):
    _profiles(monkeypatch, tmp_path, 2)
    assert profiles.asks_at_startup()
    assert _skin_after(monkeypatch, has=False) == ['Skin.SetBool(raketa_profile_ask)']
    assert _skin_after(monkeypatch, has=True) == []                  # déjà su : rien à écrire


def test_one_profile_or_the_setting_off_means_no_wait(monkeypatch, tmp_path):
    _profiles(monkeypatch, tmp_path, 1)
    assert not profiles.asks_at_startup()
    assert _skin_after(monkeypatch, has=True) == ['Skin.Reset(raketa_profile_ask)']
    (tmp_path / 'b').mkdir()
    _profiles(monkeypatch, tmp_path / 'b', 3, ask=False)
    assert not profiles.asks_at_startup()
    assert _skin_after(monkeypatch, has=True) == ['Skin.Reset(raketa_profile_ask)']


def _skin_after(monkeypatch, has):
    calls = _skin(monkeypatch, has)
    profiles.publish_ask()
    return calls


def _timer_stop():
    root = ET.parse(os.path.join(SKIN, 'Timers.xml')).getroot()
    timer = [t for t in root.iter('timer') if t.findtext('name') == 'raketa_startup'][0]
    return timer.findtext('stop')


def test_home_waits_for_the_profile_choice():
    stop = _timer_stop()
    rules = [r.strip() for r in re.split(r'\s\|\s(?=\[|!Window)', stop)]
    # Service silencieux 10 s : l'accueil ne s'ouvre plus s'il y a une question de profil…
    ten = [r for r in rules if 'raketa_startup),10)' in r][0]
    assert '!Skin.HasSetting(raketa_profile_ask)' in ten
    # … mais un service muet pendant 60 s ne bloque jamais Kodi
    assert any('raketa_startup),60)' in r and 'Skin.HasSetting' not in r for r in rules)
    fifty = [r for r in rules if 'raketa_startup),50)' in r][0]
    assert gen_sections.PROFILE_WAIT in fifty
    assert '$EXP' not in stop                                      # Kodi ne les lit pas dans les timers


def test_the_wait_is_the_same_in_the_timer_and_the_startup_window():
    includes = open(os.path.join(SKIN, 'Includes.xml'), encoding='utf-8').read()
    expr = re.search(r'<expression name="RaketaProfileWait">(.*?)</expression>', includes).group(1)
    assert expr == gen_sections.PROFILE_WAIT
    assert 'raketa.profile.done' in expr and 'raketa_startup),20)' in expr


def test_ok_on_the_startup_screen_no_longer_opens_home_before_the_profile():
    root = ET.parse(os.path.join(SKIN, 'Startup.xml')).getroot()
    button = [c for c in root.iter('control') if c.get('id') == '9001'][0]
    for tag in ('onclick', 'onback'):
        actions = button.findall(tag)
        assert actions[0].text == 'SetProperty(raketa.boot.skip,1,home)' and actions[0].get('condition') is None
        for action in actions[1:]:
            assert action.get('condition') == '![$EXP[RaketaProfileWait]]', action.text


def test_the_service_says_when_the_profile_is_chosen():
    source = open(os.path.join(LIB, 'service.py'), encoding='utf-8').read()
    start = source[source.index('def _start_up'):source.index('def _warm_home')]
    assert "clearProperty('raketa.profile.done')" in start
    assert start.index('_wait_for_profile(self.monitor)') < start.index("setProperty('raketa.profile.done', '1')")
    assert 'profiles.asks_at_startup()' in start
    run = source[source.index('    def run(self):'):source.index('def _start_up')]
    assert 'profiles.publish_ask()' in run                         # dès le démarrage du service


def test_adding_a_profile_tells_the_skin_at_once(monkeypatch, tmp_path):
    """Audit 2.20.1 : un 2e profil créé depuis « Gérer les profils » ne prévenait pas le skin ;
    au démarrage suivant d'une Mi Box 2, l'accueil s'ouvrait avant « Qui regarde ? »."""
    import xbmcgui
    _profiles(monkeypatch, tmp_path, 1)
    calls = _skin(monkeypatch, has=False)
    monkeypatch.setattr(profiles, 'active', lambda: {'id': 'main'})

    class _Dialog(object):
        def input(self, *a, **k):
            return 'Invité'

        def yesno(self, *a, **k):
            return False
    monkeypatch.setattr(xbmcgui, 'Dialog', _Dialog, raising=False)
    monkeypatch.setattr(kodi, 'T', lambda sid: 'texte %s', raising=False)
    assert profiles.add(owner_ok=True)
    assert calls == ['Skin.SetBool(raketa_profile_ask)']
