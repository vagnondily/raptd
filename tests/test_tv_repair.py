"""TV allumée mais vide : instance éteinte, module de lecture éteint, chaînes sans image."""

import os
import time
import sys
import types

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


def _raketa_instance(pvr, enabled):
    (pvr.folder / 'instance-settings-1.xml').write_text(
        '<settings version="2">\n'
        '    <setting id="kodi_addon_instance_name">Raketa TV</setting>\n'
        '    <setting id="kodi_addon_instance_enabled">%s</setting>\n'
        '    <setting id="m3uPath">%s</setting>\n</settings>\n' % ('true' if enabled else 'false', pvr.m3u))


def test_raketa_instance_switched_off_by_hand_stays_off(tmp_path, monkeypatch):
    # Kodi n'éteint jamais une instance tout seul (seulement l'add-on entier, après une panne) :
    # une instance « Raketa TV » éteinte l'a été à la main, elle n'est pas rallumée.
    _texts(monkeypatch)
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True, channels=True)
    monkeypatch.setattr(iptvkodi, '_tv_playing', lambda: False)
    monkeypatch.setattr(iptvkodi, 'current_guide', lambda: '')
    _raketa_instance(pvr, enabled=False)
    assert iptvkodi.instance_switched_off()
    iptvkodi.tv_gate()
    assert '<setting id="kodi_addon_instance_enabled">false</setting>' in pvr.file(1)
    assert pvr.toggles() == []
    assert iptvkodi.restart_tv('test') is False


def test_tv_addon_switched_off_by_kodi_is_switched_back_on(tmp_path, monkeypatch):
    # Kodi éteint IPTV Simple après une panne : la liste est prête, la TV est réparée.
    _texts(monkeypatch)
    pvr = _Pvr(tmp_path, monkeypatch, enabled=False, channels=True)
    monkeypatch.setattr(iptvkodi, '_tv_playing', lambda: False)
    monkeypatch.setattr(iptvkodi, 'current_guide', lambda: '')
    _raketa_instance(pvr, enabled=True)
    assert not iptvkodi._pvr_uses(str(pvr.m3u))
    iptvkodi.tv_gate()
    assert pvr.toggles()[-1] is True and iptvkodi._pvr_uses(str(pvr.m3u))
    assert not os.path.exists(str(tmp_path / 'tv_restarting'))      # marque retirée une fois rallumée


def test_kodi_stopped_while_the_tv_restarts_is_switched_back_on(tmp_path, monkeypatch):
    _texts(monkeypatch)
    pvr = _Pvr(tmp_path, monkeypatch, enabled=False, channels=True)
    (tmp_path / 'tv_restarting').write_text('1')        # Kodi coupé entre l'arrêt et le redémarrage
    assert iptvkodi.resume_pvr() is True
    assert pvr.toggles() == [True] and not (tmp_path / 'tv_restarting').exists()
    assert iptvkodi.resume_pvr() is False                # plus de marque : rien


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


def test_a_module_kodi_keeps_off_is_not_claimed_nor_retried_every_time(tmp_path, monkeypatch):
    _texts(monkeypatch)
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True, channels=True)
    props = {}
    monkeypatch.setattr(kodi.HOME, 'getProperty', lambda key: props.get(key, ''), raising=False)
    monkeypatch.setattr(kodi.HOME, 'setProperty', lambda key, value: props.__setitem__(key, value), raising=False)
    monkeypatch.setattr(kodi.HOME, 'clearProperty', lambda key: props.pop(key, None), raising=False)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: addon_id == 'inputstream.adaptive')
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon_id: False)      # Kodi refuse de le rallumer
    assert iptvkodi.repair_modules(now=1000) == []           # pas annoncé comme réparé
    assert iptvkodi.repair_modules(now=1100) == []
    asks = [p for m, p in pvr.calls if m == 'Addons.SetAddonEnabled']
    assert len(asks) == 1                                    # pas redemandé à chaque chaîne
    iptvkodi.repair_modules(now=1000 + iptvkodi.MODULE_RETRY + 1)
    assert len([p for m, p in pvr.calls if m == 'Addons.SetAddonEnabled']) == 2


def _restart_env(monkeypatch, seen, enabled, reads_list):
    props = {}
    monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    monkeypatch.setattr(iptvkodi, '_paths', lambda: ('/x/raketa.m3u', '/x/report.json'))
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon_id: enabled)
    monkeypatch.setattr(iptvkodi, '_pvr_uses', lambda m3u_path, guide='': reads_list)
    monkeypatch.setattr(kodi.HOME, 'getProperty', lambda key: props.get(key, ''), raising=False)
    monkeypatch.setattr(kodi.HOME, 'setProperty', lambda key, value: props.__setitem__(key, value), raising=False)
    restarts = []
    monkeypatch.setattr(iptvkodi, 'restart_tv', lambda reason='': restarts.append(reason) or True)
    return restarts


def test_tv_menu_restarts_a_tv_that_stays_empty(monkeypatch):
    seen = _tv_wait_env(monkeypatch, channels=True)
    restarts = _restart_env(monkeypatch, seen, enabled=False, reads_list=False)
    assert iptvkodi.tv_wait('TVChannels', wait=1) == 'opened'
    assert len(restarts) == 1 and seen['builtin'] == ['ActivateWindow(TVChannels)']
    assert iptvkodi.tv_wait('TVChannels', wait=1) == 'opened'
    assert len(restarts) == 1                    # pas une seconde relance dans les 5 minutes


def test_tv_menu_does_not_restart_a_tv_that_is_just_slow(monkeypatch):
    # IPTV Simple allumé sur la liste de Raketa : il charge encore (longue liste, petite box).
    seen = _tv_wait_env(monkeypatch, channels=True)
    restarts = _restart_env(monkeypatch, seen, enabled=True, reads_list=True)
    assert iptvkodi.tv_wait('TVChannels', wait=1) == 'opened'
    assert restarts == [] and seen['builtin'] == ['ActivateWindow(TVChannels)']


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
    # « la chaîne ne répond pas, test… » d'abord, puis la TV relancée au 3e nom différent
    assert notes == [33413, 33413, 33413, 33413, 33412] and len(restarts) == 1
    for channel in (4, 5, 6):
        svc._tv_failed(channel)                     # relancée il y a moins de 30 min : pas en boucle
    assert len(restarts) == 1 and notes[-1] == 33413


def test_dead_streams_do_not_restart_the_tv(monkeypatch):
    # Trois chaînes ★ / Madagascar mortes à la source d'affilée : leur flux ne répond pas, la TV
    # n'est pas en cause, elle n'est pas relancée (et elles restent dans la liste).
    from raketa import service
    svc, notes, restarts = _service(monkeypatch)
    dead = {'ok': False, 'error': '404'}
    monkeypatch.setattr(iptvkodi, 'check_channel', lambda name: ({'name': name, 'url': 'http://x/%s' % name}, dead))
    monkeypatch.setattr(iptvkodi, 'note_dead_here', lambda channel: False)
    monkeypatch.setattr(service, '_internet_ok', lambda timeout=6: True)
    monkeypatch.setattr(service, 'T', lambda n: '<%d>%%s' % n if n in (33421, 33424) else n)
    for channel in ('A', 'B', 'C'):
        svc._tv_failed(channel)
    assert restarts == [] and notes[-1] == '<33424>C'


def test_a_captive_portal_does_not_hide_every_channel(monkeypatch):
    # Forfait épuisé : l'opérateur renvoie sa page pour chaque adresse (« pas une vidéo »). Internet
    # est vérifié quelle que soit l'erreur : rien n'est retiré.
    from raketa import service
    svc, notes, restarts = _service(monkeypatch)
    hidden = []
    monkeypatch.setattr(iptvkodi, 'check_channel',
                        lambda name: ({'name': name, 'url': 'http://x'}, {'ok': False, 'error': 'pas une vidéo'}))
    monkeypatch.setattr(iptvkodi, 'note_dead_here', lambda channel: hidden.append(channel) or True)
    monkeypatch.setattr(service, '_internet_ok', lambda timeout=6: False)
    svc._tv_failed('RTL9')
    assert hidden == [] and notes[-1] == 33422


def test_the_channel_stopped_by_the_box_does_not_hide_the_next_failure(monkeypatch):
    from raketa import service
    svc = service.Service.__new__(service.Service)
    svc.opening_channel, svc.media_since, svc.session, svc.tv_channel = None, 0.0, None, None
    svc.channel_handled = time.time()        # chaîne A arrêtée par la box
    started = []
    monkeypatch.setattr(service.threading, 'Thread', lambda target=None, args=(), **k: started.append(args) or _NoThread())
    monkeypatch.setattr(service, '_focused_channel', lambda: 'B')
    try:
        svc.ended(False, error=True)         # l'arrêt de A : déjà expliqué
    except AttributeError:
        pass                                 # (la suite de ended() n'est pas montée ici)
    assert started == [] and svc.channel_handled == 0
    svc.opening_channel = 'B'
    try:
        svc.ended(False, error=True)         # B échoue juste après : il compte
    except AttributeError:
        pass
    assert started and started[0][0] == 'B'


class _NoThread(object):
    daemon = False

    def start(self):
        pass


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


def test_same_channel_by_number_and_by_name_counts_once(monkeypatch):
    # Kodi donne le numéro d'une chaîne qui s'ouvre, la page TV donne son nom : c'est la même chaîne.
    svc, notes, restarts = _service(monkeypatch)
    names = {1: 'TVM', 2: 'RTA'}
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: (
        {'channeldetails': {'channel': names[params['channelid']]}} if method == 'PVR.GetChannelDetails' else None))
    for channel in (1, 'TVM', 2):
        svc._tv_failed(channel)
    assert restarts == [] and notes == [33413, 33413, 33413]          # deux chaînes, pas trois


def test_tv_is_not_restarted_under_a_channel_that_now_plays(monkeypatch):
    from raketa import service
    svc, notes, restarts = _service(monkeypatch)
    reloads = []
    monkeypatch.setattr(iptvkodi, 'request_tv_reload', lambda reason='': reloads.append(reason))
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: cond == 'Player.HasMedia', raising=False)
    for channel in ('A', 'B', 'C'):
        svc._tv_failed(channel)
    assert restarts == [] and len(reloads) == 1      # relancée dès qu'elle ne sert plus


def test_playback_found_after_a_service_restart_counts_as_busy(monkeypatch):
    from raketa import service
    svc = service.Service.__new__(service.Service)
    svc.lock = service.threading.Lock()
    monkeypatch.setattr(service.trailer, 'playing', lambda: False)

    class _Player(object):
        def isPlayingVideo(self):
            return True

        def getPlayingFile(self):
            return 'http://x/film.mkv'
    svc.player = _Player()
    svc.guard = types.SimpleNamespace(host='', playing=False)
    monkeypatch.setattr(service, '_spawn', lambda work: None)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    monkeypatch.setattr(kodi.HOME, 'getProperty', lambda key: '', raising=False)
    svc._adopt_playback()
    assert svc.guard.playing                       # Retour et Stop restent immédiats
    assert svc.media_since > 0                     # le guet de Kodi figé ne ferme pas Kodi en pleine vidéo
