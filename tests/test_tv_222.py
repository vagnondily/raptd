# -*- coding: utf-8 -*-
"""2.22, TV : jamais vide après une relance, chaînes gardées après un seul délai, homonymes, liste de
la nuit ratée, chaînes payantes, tuiles de l'accueil."""
import calendar
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
sys.path.insert(0, os.path.dirname(__file__))
import iptv_clean  # noqa: E402
import test_sound_and_startup  # noqa: E402,F401  (modules de Kodi factices)
del test_sound_and_startup

from raketa import epgslim, iptvkodi, iptvorg, kodi, router, tvfav  # noqa: E402

iptv_clean.PAUSE = 0              # (pas d'attente entre deux essais dans les tests)

ROOT = os.path.join(os.path.dirname(__file__), '..')


class _Home(dict):
    def getProperty(self, name):
        return self.get(name, '')

    def setProperty(self, name, value):
        self[name] = value

    def clearProperty(self, name):
        self.pop(name, None)


@pytest.fixture
def box(tmp_path, monkeypatch):
    class Box(object):
        home, conditions, notes, calls, settings = _Home(), set(), [], [], {}
        m3u = tmp_path / 'raketa.m3u'
    b = Box()
    b.home, b.conditions, b.notes, b.calls, b.settings = _Home(), set(), [], [], {}
    b.m3u.write_text('#EXTM3U\n#EXTINF:-1,TVM\nhttp://x/1\n', encoding='utf-8')
    monkeypatch.setattr(kodi, 'HOME', b.home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: b.notes.append(text))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: int(b.settings.get(key, default)))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: b.settings.get(key, default) in (True, 'true'))
    monkeypatch.setattr(kodi, 'set_setting', lambda key, value: b.settings.__setitem__(key, value))
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon: True)
    monkeypatch.setattr(iptvkodi, 'T', lambda n: '<%d>' % n)
    monkeypatch.setattr(iptvkodi, '_paths', lambda: (str(b.m3u), str(tmp_path / 'report.json')))
    monkeypatch.setattr(iptvkodi, 'pvr_has_own_list', lambda: False)
    monkeypatch.setattr(iptvkodi, 'instance_switched_off', lambda: False)
    monkeypatch.setattr(iptvkodi, '_scan_running', lambda: False)
    monkeypatch.setattr(iptvkodi, 'current_guide', lambda: '')
    monkeypatch.setattr(iptvkodi, 'configure_pvr', lambda *a: b.calls.append(a) or True)
    monkeypatch.setattr(tvfav, '_reload_home_row', lambda *a: None)
    monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility', lambda c: any(x in c for x in b.conditions), raising=False)
    return b


def test_kodi_gets_the_time_to_stop_the_tv_before_it_starts_again(box, monkeypatch):
    waits, seen = [], [True]

    class Monitor(object):
        def waitForAbort(self, seconds):
            waits.append(seconds)
            if len(waits) == 14:                    # 7 s : une Mi Box met plusieurs secondes à l'arrêter
                seen[0] = False
            return False
    monkeypatch.setattr(kodi, 'monitor', Monitor)
    monkeypatch.setattr(iptvkodi, '_tv_seen', lambda: seen[0])
    iptvkodi._wait_tv_stopped(True)
    assert sum(waits) == 7 + iptvkodi.TV_STOP_MORE      # Kodi l'a lâchée, il finit de la fermer
    del waits[:]
    iptvkodi._wait_tv_stopped(False)
    assert sum(waits) >= 15        # rien à observer. Arrêt et relance faits à la file fermaient Kodi


def test_a_tv_left_empty_is_started_once_more(box):
    box.home[iptvkodi.TV_STARTED] = '1000'
    assert not iptvkodi.check_tv_started(now=1030) and box.calls == []        # elle charge encore
    assert iptvkodi.check_tv_started(now=1100) and len(box.calls) == 1
    box.home[iptvkodi.TV_STARTED] = '1100'
    assert not iptvkodi.check_tv_started(now=1300) and len(box.calls) == 1    # pas de boucle
    box.home[iptvkodi.TV_STARTED] = '9000'
    box.conditions.add('PVR.HasTVChannels')
    assert not iptvkodi.check_tv_started(now=9100) and iptvkodi.TV_STARTED not in box.home


def test_the_tv_opens_during_a_scan_when_channels_are_ready(box, monkeypatch):
    opened = []
    monkeypatch.setattr(iptvkodi, '_scan_running', lambda: True)
    monkeypatch.setattr(iptvkodi, 'tv_gate', lambda: None)
    monkeypatch.setattr(kodi, 'monitor', lambda: None)
    monkeypatch.setattr(iptvkodi.xbmc, 'executebuiltin', lambda c, *a: opened.append(c), raising=False)
    box.conditions.add('PVR.HasTVChannels')
    assert iptvkodi.tv_wait() == 'opened' and opened == ['ActivateWindow(TVChannels)']


def _ch(name, country='', url=None, **probe):
    out = {'name': name, 'url': url or 'http://%s/%s' % (country or 'x', name), 'attrs': {'tvg-country': country}}
    if probe:
        out['probe'] = probe
    return out


def test_my_own_channels_survive_a_bad_day_but_not_three():
    timeout = dict(ok=False, error='timed out')
    own = [_ch('A', url='u1', ok=True, height=720), _ch('B', url='u2', ok=True, misses=2), _ch('C', url='u3', ok=True)]
    today = [_ch('A', url='u1', **timeout), _ch('B', url='u2', **timeout), _ch('C', url='u3', ok=False, error='404'),
             _ch('D', url='u4', **timeout)]
    assert iptvkodi.spare_failures(today, own, None) == 1
    assert today[0]['probe'] == {'ok': True, 'height': 720, 'misses': 1}
    assert [c['probe']['ok'] for c in today] == [True, False, False, False]


def test_same_name_in_two_countries_gets_two_names():
    channels = [_ch('TVM', 'mt'), _ch('TVM', 'mg'), _ch('France 24', 'fr'), _ch('TVM')]
    names = [c['name'] for c in iptvorg.distinct_names(channels, ['mg'], 'fr')]
    assert names == ['TVM · Malte', 'TVM', 'France 24', 'TVM']
    assert [c['name'] for c in channels][0] == 'TVM'                 # la liste reçue n'est pas changée
    # Aucun pays favori ni voisin : toujours le même des deux, quel que soit l'ordre de la liste (il change
    # chaque nuit, et l'étoile ★ passait d'une chaîne à l'autre).
    for order in (('af', 'ae'), ('ae', 'af')):
        out = iptvorg.distinct_names([_ch('RTA', c) for c in order], [], 'en')
        assert dict((c['attrs']['tvg-country'], c['name']) for c in out) == {'ae': 'RTA', 'af': 'RTA · AF'}
    # Un pays voisin passe devant un pays lointain, même s'il vient après dans la liste et l'alphabet.
    out = iptvorg.distinct_names([_ch('TV Lux', 'sk'), _ch('TV Lux', 'be')], [], 'fr')
    assert [c['name'] for c in out] == ['TV Lux · Slovaquie', 'TV Lux']
    out = iptvorg.distinct_names([_ch('Kanal', ''), _ch('Kanal', 'se'), _ch('Kanal', 'dk')], [], 'fr')
    assert [c['name'] for c in out] == ['Kanal', 'Kanal · Suède', 'Kanal']


def test_madagascar_only_takes_the_full_list_when_it_is_empty(box):
    box.settings['iptv_raketa'] = 1
    assert iptvkodi.raketa_source()[1].endswith('raketa-mg.m3u')
    assert iptvkodi.note_mg_list({'madagascar': {'found': []}})
    assert iptvkodi.raketa_source()[1].endswith('raketa-clean.m3u') and box.notes == ['<33484>']
    assert not iptvkodi.note_mg_list({'madagascar': {'found': []}})   # dit une fois
    assert not iptvkodi.note_mg_list({})                              # rapport illisible : rien ne change
    assert iptvkodi.note_mg_list({'madagascar': {'found': ['TVM']}})
    assert iptvkodi.raketa_source()[1].endswith('raketa-mg.m3u')


def test_a_home_tile_finds_its_channel_again_after_the_list_changed(monkeypatch, box):
    played = []

    def rpc(method, params=None):
        if method == 'PVR.GetChannels':
            return {'channels': [{'channelid': 12, 'label': 'TVM'}, {'channelid': 5, 'label': 'Arte'}]}
        played.append(params['item']['channelid'])
    monkeypatch.setattr(kodi, 'jsonrpc', rpc)
    monkeypatch.setattr(router, 'T', lambda n: '%s partie')
    router.play_channel('5', 'TVM')                   # le numéro 5 est devenu Arte
    router.play_channel('5', 'Arte')
    router.play_channel('5')                          # ancienne adresse, sans nom
    assert played == [12, 5, 5]
    router.play_channel('5', 'RTA')
    assert played == [12, 5, 5] and box.notes == ['RTA partie']


def test_a_guide_without_seconds_is_read():
    at = calendar.timegm((2026, 12, 25, 9, 45, 0))
    assert epgslim.parse_time('202612250945') == at
    assert epgslim.parse_time('202612251045 +0100') == at
    assert epgslim.parse_time('20261225094500 +0000') == at
    assert epgslim.parse_time('20261225') is None


def test_a_failed_night_does_not_replace_the_good_list():
    before = {'date': '2026-12-24', 'stats': {'kept': 5000}}
    bad, good = {'date': '2026-12-25', 'stats': {'kept': 900}}, {'date': '2026-12-25', 'stats': {'kept': 4100}}
    assert iptv_clean.too_small(bad, before) and not iptv_clean.too_small(good, before)
    assert not iptv_clean.too_small(dict(bad, date='2026-12-28'), before)      # 3 jours après : elle passe
    assert not iptv_clean.too_small(bad, {})


def test_pay_brands_are_out_and_their_free_namesakes_stay():
    patterns = iptv_clean.load_blocklist(os.path.join(ROOT, 'iptv', 'blocklist.txt'))
    for name in ('OSN Movies Action', 'Ziggo Sport 2', 'Digi Sport 1', 'HBO Asia', 'ESPN 2', 'Sky Arte', 'NFL RedZone',
                 'Discovery Channel', 'History', 'A&E', 'Premier Sports 1', 'Nickelodeon (France) (720p)'):
        assert iptv_clean.blocked({'name': name}, patterns), name
    for name in ('Sky News Arabia (1080p)', 'Sky Folk TV', 'ESPN8: The Ocho', 'Asharq Discovery (1080p)',
                 '60 Days In by A&E', 'True History', 'TF1 (1080p)', 'Cartoon Network Arabic', 'Rai Premium',
                 'MTV Lebanon (1080p)', 'Canal 13', 'M6 HD (1080p)'):
        assert not iptv_clean.blocked({'name': name}, patterns), name
