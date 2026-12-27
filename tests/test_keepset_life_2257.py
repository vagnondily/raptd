# -*- coding: utf-8 -*-
"""Vies entières d'une box dont Kodi perd ses réglages : petit Kodi qui suit l'ordre du vrai (Settings.cpp et
Application::Stop : il enregistre, puis arrête les services), avec le vrai service et le vrai keepset."""
import errno
import os
import re
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum as _stubs  # noqa: E402  (faux modules de Kodi)
import xbmc  # noqa: E402
import xbmcgui  # noqa: E402
from raketa import keepset, kodi, problems, service  # noqa: E402

FIXTURES = (_stubs,)
LOST = ('error <general>: CSettings: unable to load settings from special://profile/guisettings.xml, '
        'creating new default settings\n')
MINE = {'skin': 'skin.raketaflow', 'locale.language': 'resource.language.fr_fr', 'audio': 'passthrough', 'zoom': '-4'}
ZERO = {'skin': 'skin.estuary', 'locale.language': 'resource.language.en_gb', 'audio': 'default', 'zoom': '0'}
PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'plugin.video.raketaflow')


class _Kodi(object):
    def __init__(self, tmp, patch):
        self.folder = tmp / 'addon_data' / kodi.ADDON_ID
        self.folder.mkdir(parents=True)
        self.gui, self.copy = tmp / keepset.KODI_FILE, self.folder / keepset.KODI_COPY
        self.log, self.old = tmp / 'kodi.log', tmp / 'kodi.old.log'
        self.asked, self.close, self.film, self.quits, self.now, self.running = [], True, False, False, 0.0, None
        self.full, self.mem = False, dict(MINE)
        patch.setattr(kodi, 'PROFILE', str(self.folder) + os.sep)
        patch.setattr(service, '_profile_folder', lambda: str(tmp) + os.sep)
        patch.setattr(service, '_repair_settings', lambda: None)
        patch.setattr(problems, 'kodi_log_path', lambda old=False: str(self.old if old else self.log))
        patch.setattr(problems, 'note_fix', lambda text: None)
        patch.setattr(kodi, 'ADDON', types.SimpleNamespace(
            getAddonInfo=lambda key: PLUGIN, getLocalizedString=lambda number: 'english %d' % number))
        patch.setattr(xbmc, 'getSkinDir', lambda: self.mem['skin'], raising=False)
        patch.setattr(xbmc, 'getCondVisibility', lambda condition: not self.film, raising=False)
        patch.setattr(xbmc, 'executebuiltin', lambda command, *a: setattr(self, 'quits', command == 'Quit'), raising=False)
        patch.setattr(xbmcgui, 'Dialog', lambda: types.SimpleNamespace(yesno=self.yesno), raising=False)
        patch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=self.wait, abortRequested=lambda: self.quits))
        patch.setattr(service, 'Service', self.fake)
        real = keepset._write

        def write(path, data):
            if self.full:
                raise OSError(errno.ENOSPC, 'plus de place')
            real(path, data)
        patch.setattr(keepset, '_write', write)
        keepset._SEEN.clear()

    def fake(self):
        self.running = types.SimpleNamespace(kodi_lost=False, run=lambda: None)
        return self.running

    def wait(self, seconds):
        self.now += seconds
        return self.quits

    def yesno(self, name, text, **more):
        assert not self.film
        self.asked.append(text)
        return self.close

    def save(self):
        self.gui.write_bytes(b'' if self.full else ('<settings version="2">\n%s</settings>\n' % ''.join(
            ' <setting id="%s"%s>%s</setting>\n' % (key, ' default="true"' if value == ZERO[key] else '', value)
            for key, value in sorted(self.mem.items()))).encode('utf-8'))

    def start(self, arrives=True):
        """Kodi s'ouvre ; arrives : le service a le temps d'arriver avant la coupure suivante."""
        if self.log.exists():
            os.replace(str(self.log), str(self.old))
        data = self.gui.read_bytes()
        self.log.write_text('démarrage\n' + ('' if keepset.whole(data) else LOST), encoding='utf-8')
        if keepset.whole(data):
            self.mem = dict(re.findall(r'id="([\w.]+)"[^>]*>([^<]*)<', data.decode('utf-8')))
        else:
            self.mem = dict(ZERO)
            self.save()
        self.quits = False
        keepset._SEEN.clear()
        if arrives:
            back, service._give_kodi_back = service._give_kodi_back, lambda: None      # (run() : Kodi ne s'arrête pas encore)
            try:
                service.run()
            finally:
                service._give_kodi_back = back

    def minute(self):
        old = time.time() - 60 - self.now
        self.now += 1
        os.utime(str(self.gui), (old, old))
        service._keep_settings()

    def stop(self):
        self.save()
        service._give_kodi_back()


@pytest.fixture
def box(tmp_path, monkeypatch):
    box = _Kodi(tmp_path, monkeypatch)
    box.save()
    box.start()
    box.minute()
    box.stop()
    assert box.copy.exists() and not box.asked
    return box


def test_power_cut_then_everything_is_back(box):
    box.gui.write_bytes(b'')
    box.start()
    assert box.quits and box.mem == ZERO and len(box.asked) == 1 and box.asked[0].startswith('Un arrêt brusque')
    box.stop()
    for _ in range(3):
        box.start()
        box.minute()
        box.stop()
    assert box.mem == MINE and len(box.asked) == 1 and not (box.folder / keepset.KODI_WAITS).exists()


def test_box_unplugged_again_before_the_service_arrives(box):
    box.gui.write_bytes(b'')
    box.start(arrives=False)                         # l'écran inconnu : elle est débranchée aussitôt
    box.start()
    assert len(box.asked) == 1
    box.stop()
    box.start()
    assert box.mem == MINE


def test_later_then_unplugged_is_already_back(box):
    box.close = False
    box.gui.write_bytes(b'')
    box.start()
    box.start()                                      # coupée net : la copie avait été remise tout de suite
    assert box.mem == MINE and len(box.asked) == 1


@pytest.mark.parametrize('clean', [True, False])
def test_the_look_chosen_again_by_hand_does_not_lose_the_rest(box, clean):
    box.close = False
    box.gui.write_bytes(b'')
    box.start()
    box.mem['skin'] = 'skin.raketaflow'
    box.save()
    box.minute()
    assert b'>resource.language.fr_fr<' in box.copy.read_bytes()          # la bonne copie n'est pas écrasée par un Kodi à zéro
    if clean:
        box.stop()
        box.start()
    else:
        box.close = True
        box.start()
        assert len(box.asked) == 2                   # toujours pas revenu : proposé de nouveau
        box.stop()
        box.start()
    assert box.mem == MINE


def test_everything_chosen_again_by_hand_stays(box):
    box.close = False
    box.gui.write_bytes(b'')
    box.start()
    box.mem = dict(MINE, audio='hdmi')
    box.stop()
    box.start()
    assert box.mem['audio'] == 'hdmi' and len(box.asked) == 1
    box.minute()
    assert b'>hdmi<' in box.copy.read_bytes()


def test_the_question_is_in_english_for_an_english_kodi(box):
    box.mem['locale.language'] = ZERO['locale.language']
    box.save()
    box.minute()
    box.gui.write_bytes(b'')
    box.start()
    assert box.asked == ['english 33570']


def test_the_question_waits_for_the_end_of_the_film(box):
    box.film = True
    box.gui.write_bytes(b'')
    box.start()
    assert not box.asked and box.running.kodi_lost is True and box.now < 40


def test_kodis_own_look_chosen_on_purpose(box):
    keepset.forget_kodi(kodi.PROFILE)
    box.start()
    box.mem.update(skin='skin.estuary')
    box.stop()
    box.gui.write_bytes(b'')
    box.start()
    assert not box.asked and box.mem == ZERO


def test_a_full_box_gets_its_settings_back(box):
    """Box pleine : Kodi vide son fichier et ne peut pas le réécrire. Renommer la copie ne demande pas de place."""
    box.start()
    box.full = True
    box.stop()
    assert keepset._ours(box.gui.read_bytes()) and not box.copy.exists()
    box.full = False
    box.start()
    box.minute()
    assert box.mem == MINE and box.copy.exists() and not box.asked
    box.full = True
    box.save()
    box.minute()                                     # sans attendre que Kodi s'arrête
    assert keepset._ours(box.gui.read_bytes())


def test_the_settings_of_an_addon_on_a_full_box(tmp_path, monkeypatch):
    path, copy, good = tmp_path / 'settings.xml', tmp_path / 'settings.keep.xml', b'<settings version="2">\n</settings>\n'
    path.write_bytes(b'')
    copy.write_bytes(good)

    def full(*args):
        raise OSError(errno.ENOSPC, 'plus de place')
    monkeypatch.setattr(keepset, '_write', full)
    assert keepset.repair(str(path), str(copy), wait=lambda seconds: None) == 'restored' and path.read_bytes() == good
