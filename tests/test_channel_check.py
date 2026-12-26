# -*- coding: utf-8 -*-
"""Tests 2.16.3 (sans Kodi) : une chaîne TV qui ne s'ouvre pas est testée par la box (arrêtée tôt,
retirée si elle ne marche pas depuis ici), Elementum en mode bibliothèque quand Android refuse son
programme, et Kodi fermé pendant qu'il ne servait pas n'est plus présenté comme un plantage.
python3 -m pytest tests"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import test_sound_and_startup  # noqa: E402  (xbmc.Player factice pour player.py, importé par service)
import test_tv_start  # noqa: E402
import test_tv_update  # noqa: E402
PLAYER_STUB = test_sound_and_startup
from raketa import crashwatch, iptv, iptvkodi, kodi, setup, tvfav, tvtools  # noqa: E402

TODAY = test_tv_update.TODAY

M3U = u'''#EXTM3U
#EXTINF:-1 tvg-id="RTL9.lu@SD" group-title="Divertissement",RTL9 (720p)
#EXTVLCOPT:http-referrer=https://www.rtl9.com/
https://cdn.example/rtl9/playlist.m3u8
#EXTINF:-1 tvg-id="TVM.mg@SD" group-title="Madagascar",TVM
http://mg.example/tvm.m3u8
#EXTINF:-1 tvg-id="W9.fr@SD" group-title="Divertissement",W9 (1080p)
https://cdn.example/w9/playlist.m3u8
'''


# --- Trouver la chaîne de la TV et son adresse ----------------------------------------------------

def test_channel_by_name_gives_the_address_and_the_headers_of_the_list():
    channel = iptvkodi.channel_by_name(u'RTL9 (720p)', text=M3U)
    assert channel['url'] == 'https://cdn.example/rtl9/playlist.m3u8'
    assert iptv.channel_headers(channel)[1]['Referer'] == 'https://www.rtl9.com/'
    assert iptvkodi.channel_by_name(u'★ TVM', text=M3U)['url'] == 'http://mg.example/tvm.m3u8'
    assert iptvkodi.channel_by_name('Inconnue', text=M3U) is None


def test_dead_addresses_leave_the_tv_but_not_favourites_nor_home_channels():
    dead = {iptv.url_key('https://cdn.example/rtl9/playlist.m3u8'), iptv.url_key('http://mg.example/tvm.m3u8'),
            iptv.url_key('https://cdn.example/w9/playlist.m3u8')}
    names = [c['name'] for c in tvtools.channels_of(tvtools.filter_m3u(M3U, dead=dead, home=['mg']))]
    assert names == ['TVM']                                    # Madagascar : retestée, jamais retirée ici
    names = [c['name'] for c in tvtools.channels_of(
        tvtools.filter_m3u(M3U, keep=['W9 (1080p)'], dead=dead, home=['mg']))]
    assert names == ['TVM', 'W9 (1080p)']                      # chaîne principale ★ : gardée
    assert len(tvtools.channels_of(tvtools.filter_m3u(M3U))) == 3      # rien de mort : tout reste


# --- Chaîne morte sur cette box ----------------------------------------------------------------

def test_a_foreign_channel_dead_here_is_removed_and_the_github_list_taken_again(tmp_path, monkeypatch):
    box = test_tv_update._Box(tmp_path, monkeypatch)
    box.scanned()
    monkeypatch.setattr(tvfav, 'favourites', lambda: _Favs([]))
    os.makedirs(os.path.dirname(tvtools.all_path()), exist_ok=True)
    iptv.write_text(tvtools.all_path(), M3U)
    rtl9 = iptvkodi.channel_by_name(u'RTL9 (720p)', text=M3U)
    assert iptvkodi.note_dead_here(rtl9) is True
    assert iptv.url_key(rtl9['url']) in iptvkodi.load_dead()
    assert box.read_report()['raketa_version'] == ''          # la liste GitHub est reprise au repos
    assert box.home.props.get(iptvkodi.TV_RELOAD)               # TV relue quand elle ne sert pas
    tvm = iptvkodi.channel_by_name('TVM', text=M3U)
    assert iptvkodi.note_dead_here(tvm) is False                # pays favori : gardée
    monkeypatch.setattr(tvfav, 'favourites', lambda: _Favs(['W9 (1080p)']))
    assert iptvkodi.note_dead_here(iptvkodi.channel_by_name('W9 (1080p)', text=M3U)) is False   # ★


class _Favs(object):
    def __init__(self, names):
        self._names = names

    def names(self):
        return list(self._names)


def test_github_list_takes_another_address_when_one_is_dead_here(tmp_path, monkeypatch):
    box = test_tv_update._Box(tmp_path, monkeypatch)
    box.scanned()
    monkeypatch.setattr(tvfav, 'favourites', lambda: _Favs([]))
    box.publish_github(1000, [('RTL9', 'http://gh/rtl9-a', 'FR', TODAY), ('RTL9 HD', 'http://gh/rtl9-b', 'FR', TODAY),
                              ('TVM', 'http://gh/tvm', 'MG', TODAY)])
    from raketa.store import _write
    _write(iptvkodi._dead_path(), {'time': 1, 'dead': {iptv.url_key('http://gh/rtl9-a'): 9e12,
                                                       iptv.url_key('http://gh/tvm'): 9e12}})
    monkeypatch.setattr(iptvkodi, 'load_dead',
                        lambda now=None: {iptv.url_key('http://gh/rtl9-a'): 1, iptv.url_key('http://gh/tvm'): 1})
    assert iptvkodi.quick_update() is True
    tv = box.tv()
    assert 'http://gh/rtl9-a' not in tv and 'http://gh/rtl9-b' in tv     # l'autre adresse de RTL9
    assert 'http://gh/tvm' in tv                                         # Madagascar : gardée


# --- Pendant l'ouverture d'une chaîne -------------------------------------------------------------

class _Monitor(object):
    def waitForAbort(self, seconds=0):
        return False


def _watch_env(monkeypatch, result, removed=True, internet=True, again=True):
    from raketa import service
    seen = {'builtin': [], 'notes': [], 'dead': []}
    monkeypatch.setattr(service, 'OPEN_CHECK_AFTER', 0)
    monkeypatch.setattr(service, 'T', lambda number: '<%d>' % number + (' %s' if number in (33421, 33424) else ''))
    monkeypatch.setattr(service, '_channel_name', lambda channel: 'RTL9 (720p)')
    monkeypatch.setattr(service, '_internet_ok', lambda timeout=6: internet)
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor())
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: seen['notes'].append(text))
    monkeypatch.setattr(service.xbmc, 'executebuiltin', lambda cmd, *a: seen['builtin'].append(cmd), raising=False)
    monkeypatch.setattr(service.letgo, 'stop', lambda: seen['builtin'].append('PlayerControl(Stop)'))
    channel = {'name': 'RTL9 (720p)', 'url': 'https://cdn.example/rtl9/playlist.m3u8', 'attrs': {}}
    monkeypatch.setattr(iptvkodi, 'check_channel', lambda name, timeout=7: (channel, result))
    monkeypatch.setattr(iptvkodi, 'repair_modules', lambda: [])
    monkeypatch.setattr(iptvkodi, 'second_failure', lambda c, *a: again)
    monkeypatch.setattr(iptvkodi, 'note_dead_here', lambda c: seen['dead'].append(c['name']) or removed)
    svc = service.Service.__new__(service.Service)
    svc.tv_failures = []
    svc.opening_channel, svc.open_token = 5, 1
    return svc, seen


def test_a_channel_without_answer_is_stopped_early_and_removed(monkeypatch):
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': 'timed out'})
    svc._watch_channel_open(5, 1)
    assert seen['builtin'] == ['PlayerControl(Stop)']        # sans attendre les 30 s de Kodi
    assert seen['dead'] == ['RTL9 (720p)'] and seen['notes'] == ['<33421> RTL9 (720p)']
    assert svc.opening_channel is None and svc.channel_handled > 0
    assert svc.tv_failures == []                               # sa panne n'est pas une TV abîmée


def test_a_single_timeout_does_not_remove_a_channel(monkeypatch):
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': 'timed out'}, again=False)
    svc._watch_channel_open(5, 1)
    assert seen['builtin'] == ['PlayerControl(Stop)'] and seen['dead'] == [] and seen['notes'] == ['<33413>']
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': '404'}, again=False)
    svc._watch_channel_open(5, 1)
    assert seen['dead'] == ['RTL9 (720p)']                    # n'existe plus : tout de suite


def test_two_timeouts_ten_minutes_apart_count(tmp_path, monkeypatch):
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path / '_'.join(parts)))
    channel = {'name': 'X', 'url': 'http://x/1'}
    assert not iptvkodi.second_failure(channel, now=1000)
    assert not iptvkodi.second_failure(channel, now=1100)     # essayée deux fois de suite : un seul échec
    assert iptvkodi.second_failure(channel, now=1700)
    assert not iptvkodi.second_failure(channel, now=1800)     # compteur remis à zéro
    assert not iptvkodi.second_failure(channel, now=1800 + 4 * 86400)
    assert iptvkodi.sure_dead({'error': '404'}) and iptvkodi.sure_dead({'error': 'pas une vidéo'})
    assert not iptvkodi.sure_dead({'error': 'timed out'}) and not iptvkodi.sure_dead({'error': '503'})


def test_a_favourite_channel_without_answer_is_kept_and_explained(monkeypatch):
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': 'timed out'}, removed=False)
    svc._watch_channel_open(5, 1)
    assert seen['builtin'] == ['PlayerControl(Stop)'] and seen['notes'] == ['<33424> RTL9 (720p)']


def test_no_internet_is_said_and_the_channel_kept(monkeypatch):
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': 'timed out'}, internet=False)
    svc._watch_channel_open(5, 1)
    assert seen['dead'] == [] and seen['notes'] == ['<33422>']


def test_a_channel_that_answers_or_already_started_is_left_to_kodi(monkeypatch):
    svc, seen = _watch_env(monkeypatch, {'ok': True, 'error': ''})
    svc._watch_channel_open(5, 1)
    assert seen['builtin'] == [] and seen['notes'] == [] and svc.opening_channel == 5
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': '404'})
    svc.opening_channel = None                                 # l'image est arrivée pendant le test
    svc._watch_channel_open(5, 1)
    assert seen['builtin'] == [] and seen['notes'] == []
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': '404'})
    svc.open_token = 2                                         # une autre chaîne s'ouvre déjà
    svc._watch_channel_open(5, 1)
    assert seen['builtin'] == []


def test_a_channel_refusing_a_second_access_is_left_to_kodi(monkeypatch):
    # Audit 2.18.1 : un 403 / 429 au 2e accès (Kodi tient déjà la connexion) n'est pas une panne.
    for code in ('403', '429'):
        svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': code})
        svc._watch_channel_open(5, 1)
        assert seen['builtin'] == [] and seen['dead'] == [] and svc.opening_channel == 5
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': '410'})      # flux retiré : en panne
    svc._watch_channel_open(5, 1)
    assert seen['builtin'] == ['PlayerControl(Stop)'] and seen['dead'] == ['RTL9 (720p)']


def test_kodi_failure_is_explained_then_checked_by_the_box(monkeypatch):
    svc, seen = _watch_env(monkeypatch, {'ok': False, 'error': 'liste vide'})
    svc._tv_failed(5)
    assert seen['notes'] == ['<33413>', '<33421> RTL9 (720p)'] and seen['dead'] == ['RTL9 (720p)']
    svc, seen = _watch_env(monkeypatch, {'ok': True, 'error': ''})
    svc._tv_failed(5)
    assert seen['notes'] == ['<33413>', '<33423>']           # le flux répond : Kodi n'a pas su le lire


# --- Elementum sur Android 10 et plus ------------------------------------------------------------

DENIED = ("2026-12-15 12:44:02.851 T:10337 critical <general>: [plugin.video.elementum] Unable to start binary: "
          "[Errno 13] Permission denied: '/data/user/0/org.xbmc.kodi/cache/apk/assets/files/plugin.video.elementum"
          "/bin/android_arm64/elementum'\n")


def test_elementum_starts_as_a_library_when_android_refuses_its_program(monkeypatch):
    values, applied = {}, []
    monkeypatch.setattr(setup.kodi, 'setting', lambda key, default='': values.get(key, default))
    monkeypatch.setattr(setup.kodi, 'setting_int', lambda key, default=0: int(values.get(key, default)))
    monkeypatch.setattr(setup.kodi, 'setting_bool',
                        lambda key, default=False: values[key] == 'true' if key in values else default)
    monkeypatch.setattr(setup.kodi, 'set_setting', lambda key, value: values.__setitem__(key, value))
    monkeypatch.setattr(setup.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(setup, 'apply_elementum_rules', lambda: applied.append(1) or 1)
    assert 'local_force_library' not in setup.elementum_rules()[setup.ELEMENTUM]
    assert setup.elementum_library_if_needed(['2026-12-15 info <general>: rien\n']) is False
    assert setup.elementum_library_if_needed([DENIED]) is True and applied == [1]
    assert setup.elementum_rules()[setup.ELEMENTUM]['local_force_library'] == 'true'
    assert setup.elementum_library_if_needed([DENIED]) is False      # une seule fois


# --- Kodi fermé pendant qu'il ne servait pas ------------------------------------------------------

def _quiet_texts(monkeypatch):
    fake = lambda number: '<%d>' % number + (' %s' if number in (33171, 33172, 33173, 33425, 33452) else '')  # noqa: E731
    monkeypatch.setattr(kodi, 'T', fake)
    monkeypatch.setattr(crashwatch, 'T', fake)


def test_kodi_closed_long_after_its_last_use_is_not_a_crash(tmp_path, monkeypatch):
    told = test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_SILENT)
    _quiet_texts(monkeypatch)
    from raketa import recover
    monkeypatch.setattr(recover, 'after_crash', lambda flag, now=None: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(crashwatch.xbmc, 'getGlobalIdleTime', lambda: 20 * 60, raising=False)
    crashwatch.start(now=100)
    crashwatch.beat(now=160)                                  # puis Android ferme Kodi en arrière-plan
    assert crashwatch.start(now=160 + 4 * 3600) is False and told == []     # ni alerte ni cache vidé
    assert crashwatch.last_report().startswith('<33425>') and crashwatch.last_stop_was_quiet()


def test_kodi_killed_while_in_use_is_reported_even_the_next_day(tmp_path, monkeypatch):
    # Android le tue faute de mémoire pendant qu'on navigue (touche il y a 20 s), relancé le lendemain :
    # c'est un arrêt brusque, le cache est vérifié.
    test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_SILENT)
    _quiet_texts(monkeypatch)
    from raketa import recover
    cleaned = []
    monkeypatch.setattr(recover, 'after_crash', lambda flag, now=None: cleaned.append(1) or [])
    monkeypatch.setattr(crashwatch.xbmc, 'getGlobalIdleTime', lambda: 20, raising=False)
    crashwatch.start(now=100)
    crashwatch.beat(now=160)
    assert crashwatch.start(now=160 + 12 * 3600) is True and cleaned == [1]
    assert not crashwatch.last_stop_was_quiet()


def test_kodi_closed_soon_after_being_left_aside_is_not_a_crash(tmp_path, monkeypatch):
    # Laissé en arrière-plan 10 min puis fermé par Android, relancé tout de suite : pas une alerte.
    told = test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_SILENT)
    _quiet_texts(monkeypatch)
    from raketa import recover
    monkeypatch.setattr(recover, 'after_crash', lambda flag, now=None: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(crashwatch.xbmc, 'getGlobalIdleTime', lambda: 10 * 60, raising=False)
    crashwatch.start(now=100)
    crashwatch.beat(now=160)
    assert crashwatch.start(now=220) is False and told == []


def test_a_stop_with_errors_or_during_a_video_is_still_reported(tmp_path, monkeypatch):
    told = test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_ERRORS)
    from raketa import recover
    monkeypatch.setattr(recover, 'after_crash', lambda flag, now=None: [])
    crashwatch.start(now=100)
    crashwatch.beat(now=160)
    assert crashwatch.start(now=160 + 4 * 3600) is True and told == ['<33170>']
    assert not crashwatch.last_stop_was_quiet()
    told[:] = []
    monkeypatch.setattr(crashwatch, '_old_log_lines', lambda: test_tv_start.LOG_SILENT)
    monkeypatch.setattr(crashwatch, 'doing_now', lambda: '<33177>')     # une vidéo jouait
    crashwatch.beat(now=200)
    assert crashwatch.start(now=200 + 4 * 3600) is True and told == ['<33170>']


def test_report_file_keeps_json_out_of_the_way(tmp_path, monkeypatch):
    test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_SILENT)
    crashwatch.start(now=100)
    assert json.loads((tmp_path / 'session.json').read_text())['running'] is True
