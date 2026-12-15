"""TV allumée mais vide : instance éteinte, module de lecture éteint, chaînes sans image."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import test_sound_and_startup  # noqa: E402  (xbmc.Player factice pour player.py)
PLAYER_STUB = test_sound_and_startup
from raketa import iptvkodi, kodi, problems  # noqa: E402
from test_tv_start import _Pvr, _tv_wait_env  # noqa: E402


def _texts(monkeypatch):
    monkeypatch.setattr(iptvkodi, 'T', lambda number: '<%d> %%s' % number)
    monkeypatch.setattr(problems, 'note_fix', lambda text, now=None: None)


def test_switched_off_raketa_instance_is_switched_back_on(tmp_path, monkeypatch):
    # Kodi éteint une instance après une erreur : le fichier pointe toujours sur la liste,
    # mais la TV est vide. Elle doit être réparée, pas prise pour « déjà bonne ».
    _texts(monkeypatch)
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True, channels=True)
    monkeypatch.setattr(iptvkodi, '_tv_playing', lambda: False)
    monkeypatch.setattr(iptvkodi, 'current_guide', lambda: '')
    (pvr.folder / 'instance-settings-1.xml').write_text(
        '<settings version="2">\n'
        '    <setting id="kodi_addon_instance_name">Raketa TV</setting>\n'
        '    <setting id="kodi_addon_instance_enabled">false</setting>\n'
        '    <setting id="m3uPath">%s</setting>\n</settings>\n' % pvr.m3u)
    assert not iptvkodi._pvr_uses(str(pvr.m3u))
    iptvkodi.tv_gate()
    assert '<setting id="kodi_addon_instance_enabled">true</setting>' in pvr.file(1)
    assert pvr.toggles()[-1] is True and iptvkodi._pvr_uses(str(pvr.m3u))


def test_switched_off_playback_modules_are_switched_back_on(tmp_path, monkeypatch):
    _texts(monkeypatch)
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True, channels=True)
    off = {'inputstream.adaptive', 'inputstream.ffmpegdirect'}
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: addon_id != 'inputstream.rtmp')
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon_id: addon_id not in off)

    def jsonrpc(method, params=None):
        pvr.calls.append((method, params))
        if method == 'Addons.SetAddonEnabled' and params['enabled']:
            off.discard(params['addonid'])
        return 'OK'
    monkeypatch.setattr(kodi, 'jsonrpc', jsonrpc)
    assert sorted(iptvkodi.repair_modules()) == ['inputstream.adaptive', 'inputstream.ffmpegdirect']
    assert iptvkodi.repair_modules() == []                  # déjà rallumés : rien de plus


def test_tv_menu_restarts_a_tv_that_stays_empty(monkeypatch):
    seen = _tv_wait_env(monkeypatch, channels=True)
    monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    restarts = []
    monkeypatch.setattr(iptvkodi, 'restart_tv', lambda reason='': restarts.append(reason) or True)
    assert iptvkodi.tv_wait('TVChannels', wait=1) == 'opened'
    assert len(restarts) == 1 and seen['builtin'] == ['ActivateWindow(TVChannels)']


def test_own_provider_list_still_loading_is_opened_not_scanned(monkeypatch):
    seen = _tv_wait_env(monkeypatch, channels=False)
    monkeypatch.setattr(iptvkodi, 'pvr_has_own_list', lambda: True)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon_id: True)
    assert iptvkodi.tv_wait('TVGuide') == 'opened'
    assert seen['scan'] == [] and seen['builtin'] == ['ActivateWindow(TVGuide)']


def _service(monkeypatch, fixed=(), restarted=True):
    from raketa import service
    notes, restarts = [], []
    monkeypatch.setattr(service, 'T', lambda number: number)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: notes.append(text))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(iptvkodi, 'repair_modules', lambda: list(fixed))
    monkeypatch.setattr(iptvkodi, 'restart_tv', lambda reason='': restarts.append(reason) or restarted)
    return service.Service.__new__(service.Service), notes, restarts


def test_one_dead_channel_is_explained(monkeypatch):
    svc, notes, restarts = _service(monkeypatch)
    svc._tv_failed(12)
    assert notes == [33413] and restarts == []


def test_a_switched_off_module_is_turned_back_on_first(monkeypatch):
    svc, notes, restarts = _service(monkeypatch, fixed=['inputstream.adaptive'])
    svc._tv_failed(12)
    assert notes == [33411] and restarts == []


def test_three_channels_without_picture_restart_the_tv_once(monkeypatch):
    svc, notes, restarts = _service(monkeypatch)
    for channel in (1, 2, 2, 3):
        svc._tv_failed(channel)
    assert notes == [33413, 33413, 33413, 33412] and len(restarts) == 1
    for channel in (4, 5, 6):
        svc._tv_failed(channel)                     # relancée il y a moins de 30 min : pas en boucle
    assert len(restarts) == 1 and notes[-1] == 33413


def test_channel_stopping_before_its_picture_counts_as_failed(monkeypatch):
    from raketa import service
    svc, notes, restarts = _service(monkeypatch)
    failed = []
    monkeypatch.setattr(service.Service, '_tv_check_failed', lambda self, channel, sure: failed.append(channel))
    monkeypatch.setattr(service.trailer, 'playing', lambda: False)

    class _Thread(object):
        def __init__(self, target, args=()):
            self.target, self.args, self.daemon = target, args, False

        def start(self):
            self.target(*self.args)
    monkeypatch.setattr(service.threading, 'Thread', _Thread)
    svc.opening_channel, svc.media_since = 7, service.time.time() - 3
    try:
        svc.ended(False, error=True)
    except Exception:
        pass                                    # la suite de ended() n'est pas le sujet ici
    assert failed == [7] and svc.opening_channel is None and svc.media_since == 0.0


def test_kodi_failure_message_is_replaced_and_counted(monkeypatch):
    from raketa import service
    svc, notes, restarts = _service(monkeypatch)
    failed, closed = [], []
    monkeypatch.setattr(service.Service, '_tv_failed', lambda self, channel: failed.append(channel))
    monkeypatch.setattr(service.xbmc, 'getLocalizedString', lambda number: 'Échec de lecture', raising=False)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: 'okdialog' in cond, raising=False)
    monkeypatch.setattr(service.xbmc, 'getInfoLabel', lambda label: 'Échec de lecture', raising=False)
    monkeypatch.setattr(service.xbmc, 'executebuiltin', lambda text, *a: closed.append(text), raising=False)

    class _Monitor(object):
        def waitForAbort(self, seconds):
            return False
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor())
    svc._tv_check_failed('Chaîne 3', False)          # Kodi a dit « arrêt », puis son message d'échec
    assert failed == ['Chaîne 3'] and closed == ['Dialog.Close(okdialog)']


def test_back_while_a_channel_opens_is_not_a_failure(monkeypatch):
    from raketa import service
    svc, notes, restarts = _service(monkeypatch)
    failed = []
    monkeypatch.setattr(service.Service, '_tv_failed', lambda self, channel: failed.append(channel))
    monkeypatch.setattr(service.xbmc, 'getLocalizedString', lambda number: 'Échec de lecture', raising=False)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: False, raising=False)

    class _Monitor(object):
        def waitForAbort(self, seconds):
            return False
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor())
    svc._tv_check_failed('Chaîne 3', False)          # aucun message de Kodi : c'était Retour
    assert failed == []


def test_an_emptied_favourite_countries_field_means_no_favourite(monkeypatch):
    # Le champ vidé était lu comme « mg » : impossible de n'avoir aucun pays en premier.
    monkeypatch.setattr(iptvkodi.kodi, 'setting', lambda key, default='': '' if key == 'iptv_favourite' else 'x')
    assert iptvkodi.favourite_countries() == []
    monkeypatch.setattr(iptvkodi.kodi, 'setting', lambda key, default='': ' MG; fr ,re' if key == 'iptv_favourite' else '')
    assert iptvkodi.favourite_countries() == ['mg', 'fr', 're']
