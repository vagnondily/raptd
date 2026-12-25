# -*- coding: utf-8 -*-
"""Tests 2.10.0 (sans Kodi) : mise à jour des chaînes TV sans tout retester, chaînes mortes jamais
retestées à chaque analyse, TV relue seulement quand elle ne sert pas.  python3 -m pytest tests"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import test_sound_and_startup  # noqa: E402  (xbmc.Player factice pour player.py, importé par service)
PLAYER_STUB = test_sound_and_startup
from raketa import iptv, iptvkodi, kodi, tvfav, tvtools  # noqa: E402

TODAY = time.strftime('%Y-%m-%d')
CLEAN = iptvkodi.RAKETA_LIST_BASE + 'raketa-clean.m3u'
TEXTS = {33222: 'Recherche…', 33223: 'Analyse complète ?', 33224: 'Mises à jour : liste du %s',
         33225: 'Déjà à jour : liste du %s', 33226: 'Chaînes mises à jour le %s à %s', 33227: '%d chaînes',
         33228: 'liste GitHub du %s', 32604: 'Lecture de %s', 33419: ', vérifiée à %s'}


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


class _Box(object):
    """Box factice : réglages, fichiers en ligne, état de la TV et de la télécommande."""

    def __init__(self, tmp_path, monkeypatch, **settings):
        self.settings = {'iptv_raketa': '0', 'iptv_favourite': 'mg',      # valeurs de départ (settings.xml)
                         'iptv_name1': 'Ma liste', 'iptv_url1': 'http://perso/liste.m3u'}
        self.settings.update(settings)
        self.online = {}
        self.home = _Home()
        self.configured = []
        self.notified = []
        self.conditions = set()
        self.idle = 100
        self.m3u = tmp_path / 'raketa.m3u'
        self.report = tmp_path / 'report.json'
        self.m3u.write_text('#EXTM3U\n', encoding='utf-8')
        monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path / 'profil'))
        monkeypatch.setattr(kodi, 'HOME', self.home)
        monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
        monkeypatch.setattr(kodi, 'notify', lambda text, **k: self.notified.append(text))
        monkeypatch.setattr(kodi, 'setting', self.setting)
        monkeypatch.setattr(kodi, 'setting_bool', self.setting_bool)
        monkeypatch.setattr(kodi, 'setting_int', self.setting_int)
        monkeypatch.setattr(iptvkodi, 'T', lambda number: TEXTS.get(number, '<%d>' % number))
        monkeypatch.setattr(iptvkodi, '_paths', lambda: (str(self.m3u), str(self.report)))
        monkeypatch.setattr(iptvkodi, 'configure_pvr', lambda path, guide: self.configured.append((path, guide)))
        monkeypatch.setattr(iptvkodi, 'ready_cap', lambda: 1000)
        monkeypatch.setattr(iptvkodi.iptv, 'load_playlist', self.load)
        monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility',
                            lambda cond: any(c in cond for c in self.conditions), raising=False)
        monkeypatch.setattr(iptvkodi.xbmc, 'getGlobalIdleTime', lambda: self.idle, raising=False)
        monkeypatch.setattr(iptvkodi.xbmc, 'getLanguage', lambda *a: 'fr', raising=False)
        monkeypatch.setattr(tvtools, 'publish', lambda: shutil.copy(tvtools.all_path(), str(self.m3u)))

    def setting(self, key, default=''):
        value = self.settings.get(key, '')
        return value if value != '' else default

    def setting_bool(self, key, default=False):
        value = self.settings.get(key, '')
        return default if value == '' else value == 'true'

    def setting_int(self, key, default=0):
        try:
            return int(float(self.settings.get(key, '')))
        except ValueError:
            return default

    def load(self, url, timeout=0):
        if url not in self.online:
            raise IOError('injoignable')
        return self.online[url]

    def publish_github(self, version, channels):
        """channels : (nom, adresse, pays, jour du test)."""
        lines = ['#EXTM3U']
        for name, url, country, day in channels:
            lines += ['#EXTINF:-1 tvg-country="%s" raketa-checked="%s" raketa-quality="HD",%s' % (country, day, name),
                      url]
        self.online[CLEAN] = '\n'.join(lines) + '\n'
        self.online[iptvkodi.RAKETA_REPORT] = json.dumps({'date': TODAY, 'time': version})

    def scanned(self, **report):
        """Une analyse complète a déjà eu lieu, avec une chaîne d'une liste perso qui marchait."""
        data = {'time': 1000, 'epg': '', 'raketa_version': '900'}
        data.update(report)
        self.report.write_text(json.dumps(data), encoding='utf-8')
        iptvkodi.save_own([{'name': 'Ma chaîne', 'url': 'http://perso/1', 'attrs': {}, 'source': 'Ma liste',
                            'probe': {'ok': True, 'height': 720}}])

    def tv(self):
        return self.m3u.read_text(encoding='utf-8')

    def read_report(self):
        return json.loads(self.report.read_text(encoding='utf-8'))


# --- Mise à jour rapide : la liste de GitHub reprise sans rien retester ---------------------------

def test_quick_update_needs_a_first_full_scan_and_github(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.publish_github(1000, [('TVM', 'http://gh/tvm', 'MG', TODAY)])
    assert iptvkodi.quick_update() is None                  # jamais analysé : rien à compléter
    box.scanned()
    box.online.clear()
    assert iptvkodi.quick_update() is None                  # GitHub injoignable
    box.publish_github(1000, [('TVM', 'http://gh/tvm', 'MG', TODAY)])
    box.settings['iptv_retest_ready'] = 'true'
    assert iptvkodi.quick_update() is None                  # « tout retester sur la box » demandé
    box.settings['iptv_retest_ready'] = 'false'
    box.settings['iptv_raketa'] = '2'
    assert iptvkodi.quick_update() is None                  # liste Raketa Flow désactivée
    assert box.configured == [] and iptvkodi.TV_RELOAD not in box.home.props


def test_quick_update_takes_the_new_github_list_and_keeps_own_channels(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.scanned()
    box.publish_github(1000, [('TVM', 'http://gh/tvm', 'MG', TODAY), ('France 24', 'http://gh/f24', 'FR', TODAY),
                              ('Trop vieille', 'http://gh/old', 'FR', '2020-01-01')])
    assert iptvkodi.quick_update() is True
    text = box.tv()
    assert 'http://gh/tvm' in text and 'http://gh/f24' in text and 'http://perso/1' in text
    assert 'http://gh/old' not in text                     # pas testée depuis plus d'une semaine
    report = box.read_report()
    assert report['raketa_version'] == '1000' and report['raketa_date'] == TODAY and report['quick_time']
    assert report['stats']['kept'] == 3
    # En arrière-plan : la TV n'est pas redémarrée tout de suite, seulement quand elle ne sert pas.
    assert box.configured == [] and box.home.props[iptvkodi.TV_RELOAD]
    # Même liste : rien n'est téléchargé de nouveau.
    del box.online[CLEAN]
    assert iptvkodi.quick_update() is False


def test_asked_from_the_settings_the_tv_is_reread_at_once_unless_a_channel_plays(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.scanned()
    box.publish_github(1000, [('TVM', 'http://gh/tvm', 'MG', TODAY)])
    assert iptvkodi.check_now() is True
    assert box.configured == [(str(box.m3u), '')]
    assert box.notified[-1] == 'Mises à jour : liste du %s' % iptvkodi._day(TODAY)
    box.publish_github(1001, [('TVM', 'http://gh/tvm', 'MG', TODAY), ('Kolo TV', 'http://gh/kolo', 'MG', TODAY)])
    box.conditions = {'Player.HasMedia', 'VideoPlayer.Content(livetv)'}
    assert iptvkodi.check_now() is True
    # pas au milieu d'une chaîne : relue dès qu'on quitte la TV (2.11.2)
    assert len(box.configured) == 1 and box.home.props[tvfav.RELOAD_PROPERTY]
    assert iptvkodi.check_now() is False
    assert box.notified[-1].startswith('Déjà à jour')


def test_quick_update_impossible_offers_a_full_scan(tmp_path, monkeypatch):
    _Box(tmp_path, monkeypatch)
    asked, scans = [], []

    class _Dialog(object):
        def yesno(self, heading, text):
            asked.append(text)
            return True
    monkeypatch.setattr(iptvkodi.xbmcgui, 'Dialog', _Dialog, raising=False)
    monkeypatch.setattr(iptvkodi, 'iptv_scan', lambda **k: scans.append(k))
    assert iptvkodi.check_now() is None
    assert asked == ['Analyse complète ?'] and scans == [{'background': True, 'interactive': True}]


# --- La TV relit sa liste et son guide quand elle ne sert pas -------------------------------------

def test_tv_reload_waits_until_nothing_plays_no_tv_page_and_the_remote_rests(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.m3u.write_text('#EXTM3U\n#EXTINF:-1,TVM\nhttp://gh/tvm\n', encoding='utf-8')
    box.report.write_text(json.dumps({'epg': 'http://guide.example/epg.xml'}), encoding='utf-8')
    assert iptvkodi.reload_tv_if_due() is False             # rien de demandé
    iptvkodi.request_tv_reload('test')
    box.conditions = {'Player.HasMedia'}
    assert iptvkodi.reload_tv_if_due() is False
    box.conditions = {'Window.IsActive(TVGuide)'}
    assert iptvkodi.reload_tv_if_due() is False
    box.conditions, box.idle = set(), 5
    assert iptvkodi.reload_tv_if_due() is False             # télécommande en main
    assert box.configured == []
    box.idle = 100
    assert iptvkodi.reload_tv_if_due() is True
    assert box.configured == [(str(box.m3u), 'http://guide.example/epg.xml')]
    assert iptvkodi.reload_tv_if_due() is False             # fait une fois
    assert iptvkodi.TV_RELOAD not in box.home.props


def test_daily_guide_is_reread_by_the_tv(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.m3u.write_text('#EXTM3U\n#EXTINF:-1,TVM\nhttp://gh/tvm\n', encoding='utf-8')
    box.report.write_text(json.dumps({'epg': 'http://guide.example/epg.xml', 'guide_local': '/box/guide.xml'}),
                          encoding='utf-8')
    monkeypatch.setattr(iptvkodi, '_guide_path', lambda: str(tmp_path / 'guide.xml'))
    monkeypatch.setattr(iptvkodi, 'prepare_guide', lambda epg, text, should_stop=None: str(tmp_path / 'guide.xml'))
    assert iptvkodi.refresh_guide_if_due() is True
    assert box.home.props[iptvkodi.TV_RELOAD] == 'guide du jour'
    def failed(epg, text, should_stop=None):
        raise iptvkodi.GuideFailed('injoignable', retry=True)
    monkeypatch.setattr(iptvkodi, 'prepare_guide', failed)                                   # échec
    box.home.props.clear()
    assert iptvkodi.refresh_guide_if_due() is False and not box.home.props


def test_status_line_of_the_tv_page(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    assert iptvkodi.status_text({}) == ''
    stamp = int(time.mktime((2026, 12, 13, 6, 10, 0, 0, 0, -1)))
    box.m3u.write_text('#EXTM3U\n#EXTINF:-1,A\nhttp://a\n#EXTINF:-1,B\nhttp://b\n', encoding='utf-8')
    text = iptvkodi.status_text({'time': stamp - 3600, 'quick_time': stamp, 'raketa_date': '2026-12-12'})
    assert text == 'Chaînes mises à jour le 13/12 à 06:10  ·  2 chaînes  ·  liste GitHub du 12/12'
    iptvkodi.publish_status()
    assert iptvkodi.TV_STATUS in box.home.props


def test_own_channels_are_kept_between_scans_with_their_test(tmp_path, monkeypatch):
    _Box(tmp_path, monkeypatch)
    assert iptvkodi.load_own() is None
    iptvkodi.save_own([{'name': 'A', 'url': 'http://a', 'attrs': {'x': '1'}, 'source': 'L', 'group': 'G',
                        'probe': {'ok': True, 'height': 1080}},
                       {'name': 'Sans test', 'url': 'http://b', 'attrs': {}}])
    own = iptvkodi.load_own()
    assert own == [{'name': 'A', 'url': 'http://a', 'attrs': {'x': '1'}, 'source': 'L',
                    'probe': {'ok': True, 'height': 1080}}]


def test_github_list_version_is_its_build_time():
    assert iptvkodi.list_version({'time': 1765600000, 'date': '2026-12-13'}) == '1765600000'
    assert iptvkodi.list_version({'date': '2026-12-13'}) == '2026-12-13'
    assert iptvkodi.list_version({}) == ''
    assert iptvkodi.SCAN_FORMAT >= 3          # chaînes perso notées à part : nouvelle analyse après mise à jour


# --- Chaînes mortes : jamais retestées à chaque analyse -------------------------------------------

def _channel(name, url, country=''):
    return {'name': name, 'url': url, 'attrs': {'tvg-country': country} if country else {}, 'source': 'Ma liste'}


def test_known_results_drop_dead_channels_and_reuse_working_ones():
    channels = [_channel('Morte', 'http://dead'), _channel('Marche', 'http://alive'), _channel('Inconnue', 'http://new'),
                dict(_channel('Déjà testée', 'http://dead'), url='http://dead', probe={'ok': True})]
    kept, dropped = iptv.known_results(channels, dead={iptv.url_key('http://dead')},
                                       alive={iptv.url_key('http://alive'): 720}, day='2026-12-13')
    assert dropped == 1
    assert [c['name'] for c in kept] == ['Marche', 'Inconnue', 'Déjà testée']
    assert kept[0]['probe']['ok'] and kept[0]['probe']['height'] == 720 and kept[0]['probe']['checked']
    assert 'probe' not in kept[1]                           # inconnue : testée sur la box


def test_starred_and_malagasy_channels_are_always_tested_on_the_box(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    channels = [_channel('TVM', 'http://mg', 'MG'), _channel('Ma Chaîne HD', 'http://star'),
                _channel('Autre', 'http://other'), _channel('Morte ici', 'http://here')]
    github = {'date': TODAY, 'dead': {iptv.url_key(u) for u in ('http://mg', 'http://star', 'http://other')},
              'alive': {}}
    dead_here = {iptv.url_key('http://here'): time.time(), iptv.url_key('http://star'): time.time()}
    kept, dropped = iptvkodi.skip_known(channels, github, dead_here, favourites=['mg'], starred=[u'★ Ma Chaîne'])
    assert [c['name'] for c in kept] == ['TVM', 'Ma Chaîne HD'] and dropped == 2
    assert all('probe' not in c for c in kept)


def test_dead_channels_of_the_box_are_skipped_for_three_days(tmp_path, monkeypatch):
    _Box(tmp_path, monkeypatch)
    now = 1797120000
    tested = [dict(_channel('Morte', 'http://dead'), probe={'ok': False, 'error': 'délai dépassé'}),
              dict(_channel('Revenue', 'http://back'), probe={'ok': True, 'height': 720}),
              dict(_channel('GitHub', 'http://gh'), probe={'ok': False, 'checked': TODAY})]   # pas un test de la box
    for i in range(3):
        tested.append(dict(_channel('Marche %d' % i, 'http://ok/%d' % i), probe={'ok': True}))
    previous = {iptv.url_key('http://back'): now - 3600, iptv.url_key('http://old'): now - 3600}
    assert iptvkodi.save_dead(tested, previous, now=now) == 2
    dead = iptvkodi.load_dead(now=now + 3600)
    assert set(dead) == {iptv.url_key('http://dead'), iptv.url_key('http://old')}
    assert iptvkodi.load_dead(now=now + 3 * 86400 + 1) == {}                   # retestées au bout de 3 jours


def test_dead_channels_are_not_noted_when_the_connection_was_down(tmp_path, monkeypatch):
    _Box(tmp_path, monkeypatch)
    tested = [dict(_channel('C%d' % i, 'http://c/%d' % i), probe={'ok': False, 'error': 'délai dépassé'})
              for i in range(30)]
    assert iptvkodi.save_dead(tested, {}) == 0
    assert iptvkodi.load_dead() == {}


def test_github_tested_file_is_used_only_while_recent(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    assert iptvkodi.github_tested() == {}                    # injoignable
    box.online[iptvkodi.RAKETA_TESTED] = json.dumps({'date': TODAY, 'dead': ['abc'], 'alive': {'def': 720}})
    assert iptvkodi.github_tested() == {'date': TODAY, 'dead': {'abc'}, 'alive': {'def': 720}}
    box.online[iptvkodi.RAKETA_TESTED] = json.dumps({'date': '2020-01-01', 'dead': ['abc'], 'alive': {}})
    assert iptvkodi.github_tested() == {}


def test_full_scan_does_not_test_channels_already_known_dead(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.online['http://perso/liste.m3u'] = ('#EXTM3U\n#EXTINF:-1,Morte GitHub\nhttp://dead/gh\n'
                                            '#EXTINF:-1,Morte ici\nhttp://dead/box\n#EXTINF:-1,Nouvelle\nhttp://new\n')
    box.online[iptvkodi.RAKETA_TESTED] = json.dumps({'date': TODAY, 'dead': [iptv.url_key('http://dead/gh')],
                                                     'alive': {}})
    box.online[iptvkodi.RAKETA_REPORT] = json.dumps({'date': TODAY, 'time': 1000, 'sources': []})
    box.online[CLEAN] = '#EXTM3U\n'
    iptvkodi.save_dead([dict(_channel('Morte ici', 'http://dead/box'), probe={'ok': False, 'error': '404'})], {})
    monkeypatch.setattr(iptvkodi, 'configured_sources',
                        lambda: [(iptvkodi.raketa_source()[0], CLEAN), ('Ma liste', 'http://perso/liste.m3u')])
    monkeypatch.setattr(iptvkodi, 'load_checkpoint', lambda: {})
    monkeypatch.setattr(iptvkodi, 'tv_gate', lambda: False)

    class _Screen(object):
        def __init__(self, background):
            self.stop = False

        def set(self, *args):
            pass

        def poll(self):
            return False
    monkeypatch.setattr(iptvkodi, 'ScanScreen', _Screen)
    planned = []

    class _Stop(Exception):
        pass

    def plan(channels, *args, **kwargs):
        planned.extend(channels)
        raise _Stop()
    monkeypatch.setattr(iptvkodi, 'plan_tests', plan)
    try:
        iptvkodi._iptv_scan(background=True)
    except _Stop:
        pass
    assert [c['name'] for c in planned] == ['Nouvelle']
    # « Tout retester sur cette box » : rien n'est écarté.
    planned[:] = []
    box.settings['iptv_retest_ready'] = 'true'
    try:
        iptvkodi._iptv_scan(background=True)
    except _Stop:
        pass
    assert [c['name'] for c in planned] == ['Morte GitHub', 'Morte ici', 'Nouvelle']


def test_the_tv_page_shows_when_the_box_last_read_the_github_list(tmp_path, monkeypatch):
    # « liste GitHub du 14/12 » seule ne dit pas si la box a regardé ce matin : l'heure de la
    # dernière lecture de GitHub s'affiche, même quand il n'y avait rien de neuf.
    box = _Box(tmp_path, monkeypatch)
    monkeypatch.setattr(iptvkodi, 'publish_status', lambda: None)
    box.scanned()
    box.publish_github(1000, [('TVM', 'http://gh/tvm', 'MG', TODAY)])
    assert iptvkodi.quick_update() is True
    first = box.read_report()['github_checked']
    assert first
    report = box.read_report()
    report['github_checked'] = 1                         # lue il y a longtemps
    box.report.write_text(json.dumps(report), encoding='utf-8')
    assert iptvkodi.quick_update() is False              # même liste : rien de neuf…
    checked = box.read_report()['github_checked']
    assert checked >= first                              # … mais l'heure de lecture est notée
    text = iptvkodi.status_text()
    assert 'liste GitHub du' in text and ', vérifiée à %s' % time.strftime('%H:%M', time.localtime(checked)) in text
    # Plus d'un jour sans lecture : l'heure n'est plus montrée (elle tromperait).
    report = box.read_report()
    report['github_checked'] = int(time.time()) - 2 * 86400
    assert 'vérifiée' not in iptvkodi.status_text(report)


def test_github_list_is_still_taken_when_automatic_testing_is_never(tmp_path, monkeypatch):
    # « Analyse automatique : Jamais » coupait aussi la reprise de la liste GitHub (qui ne teste
    # rien) : la TV restait sur une vieille liste. Seule l'analyse sur la box est coupée désormais.
    from raketa import service
    box = _Box(tmp_path, monkeypatch, iptv_auto='0')
    calls = []
    monkeypatch.setattr(service.kodi, 'playing', lambda: False)
    monkeypatch.setattr(iptvkodi, 'scan_pending', lambda: False)
    monkeypatch.setattr(iptvkodi, 'configured_sources', lambda: [('Raketa', CLEAN)])
    monkeypatch.setattr(iptvkodi, 'last_scan_age', lambda: 10 * 86400)        # très vieille analyse
    monkeypatch.setattr(iptvkodi, 'sources_changed', lambda: False)
    monkeypatch.setattr(iptvkodi, 'scan_outdated', lambda: False)
    monkeypatch.setattr(iptvkodi, 'iptv_scan', lambda **k: calls.append('scan'))
    monkeypatch.setattr(iptvkodi, 'quick_update', lambda **k: calls.append('github'))
    service._maybe_scan_tv()
    assert calls == ['github']                       # pas de tests sur la box, mais la liste de GitHub
    box.settings['iptv_github_sync'] = 'false'
    service._maybe_scan_tv()
    assert calls == ['github']                       # reprise coupée à la main : plus rien
    box.settings.update({'iptv_auto': '1', 'iptv_github_sync': 'true'})
    service._maybe_scan_tv()
    assert calls == ['github', 'scan']               # chaque jour : analyse due, elle passe d'abord
    monkeypatch.setattr(iptvkodi, 'last_scan_age', lambda: 3600)
    service._maybe_scan_tv()
    assert calls == ['github', 'scan', 'github']     # analyse récente : la liste de GitHub seulement
