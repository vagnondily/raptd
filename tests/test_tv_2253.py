# -*- coding: utf-8 -*-
"""Tests 2.25.3 (sans Kodi) : la TV sur plusieurs jours. Liste qui répond une page web, liste de GitHub plus
refaite, grosse liste personnelle, guide de plusieurs pays, chaînes principales en tête, liste désactivée.
python3 -m pytest tests"""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
from raketa import epgslim, iptv, iptvkodi, iptvorg, kodi, tvfav, tvtools  # noqa: E402
from test_tv_update import CLEAN, TODAY, _Box  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import iptv_clean  # noqa: E402

iptv_clean.PAUSE = 0              # (pas d'attente entre deux essais dans les tests)

NOW = 1800000000


def _ch(name, country='', url='', **attrs):
    return {'name': name, 'url': url or 'http://%s/%s.m3u8' % (country or 'x', name.replace(' ', '')),
            'attrs': dict({'tvg-country': country}, **attrs)}


# --- Lire une liste ---------------------------------------------------------------------------------

def test_attributes_in_capitals_or_without_quotes_are_read():
    text = ('#EXTM3U tvg-shift="2" x-tvg-url="http://g"\n'
            '#EXTINF:-1 tvg-ID="TF1.fr" TVG-LOGO="http://l/a.png",TF1\nhttp://h/1\n'
            '#EXTINF:-1 tvg-id=NRJ.fr radio=true tvg-shift=-1 group-title="Radio, musique",NRJ\nhttp://h/2\n')
    tf1, nrj = iptv.parse_m3u(text)
    assert tf1['attrs'] == {'tvg-id': 'TF1.fr', 'tvg-logo': 'http://l/a.png', 'tvg-shift': '2'}
    assert nrj['name'] == 'NRJ' and nrj['attrs'] == {'tvg-id': 'NRJ.fr', 'radio': 'true', 'tvg-shift': '-1',
                                                      'group-title': 'Radio, musique'}


def test_a_windows_unicode_list_is_read(tmp_path):
    path = tmp_path / 'l.m3u'
    path.write_bytes('#EXTM3U\n#EXTINF:-1,Télé\nhttp://h/a\n'.encode('utf-16'))
    assert [c['name'] for c in iptv.parse_m3u(iptv.load_playlist(str(path)))] == ['Télé']


def test_films_and_episodes_of_a_subscription_are_not_channels():
    assert iptv.is_video_file('http://s:80/movie/u/p/12.mkv') and iptv.is_video_file('http://s/series/u/p/9.mp4?x=1')
    for url in ('http://s/live/u/p/12.ts', 'http://s/u/p/12', 'http://s/movie/u/p/12.m3u8', 'http://s/hbo-series/a.m3u8',
                'http://s/films/direct.mp4'):
        assert not iptv.is_video_file(url), url


def test_the_radio_and_the_tv_channel_of_the_same_name_both_stay():
    ok = {'ok': True, 'height': None}
    kept = iptv.select([dict(_ch('France Info', 'fr', 'http://tv'), probe=ok),
                        dict(_ch('France Info', 'fr', 'http://radio', radio='true'), probe=ok),
                        dict(_ch('France Info HD', 'fr', 'http://tv2'), probe=dict(ok, height=720))])
    assert sorted(c['url'] for c in kept) == ['http://radio', 'http://tv2']


def test_one_code_for_the_united_kingdom():
    assert iptvorg.country_of(_ch('BBC', 'GB')) == iptvorg.country_of(_ch('BBC', 'uk')) == 'uk'
    assert iptvorg.country_of({'attrs': {'tvg-id': 'BBC.gb@HD'}}) == 'uk'
    assert iptvorg.country_of({'attrs': {'group-title': 'United Kingdom'}}) == 'uk'
    assert iptv.channel_country(_ch('BBC', 'gb')) == 'uk'
    codes = [code for code, _ in iptvorg.COUNTRIES]
    assert 'uk' in codes and 'gb' not in iptvorg.COUNTRY_NAMES      # iptv-org : countries/uk.m3u


def test_countries_ticked_before_the_update_still_count(tmp_path):
    path = tmp_path / 'tv.json'
    path.write_text(json.dumps({'hidden': [], 'countries': ['gb', 'uk', 'fr']}), encoding='utf-8')
    assert tvtools.Choices(str(path)).load()['countries'] == ['fr', 'uk']


# --- Quelles chaînes tester -----------------------------------------------------------------------------

def _checked(name, days, country='us'):
    day = time.strftime('%Y-%m-%d', time.localtime(time.time() - days * 86400))
    return _ch(name, country, **{'raketa-checked': day, 'raketa-quality': 'HD'})


def test_an_old_github_list_does_not_empty_the_tv(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    channels = [_checked('C%d' % i, 9) for i in range(50)] + [_ch('Perso %d' % i, 'us') for i in range(5)]
    kept, skipped = iptvkodi.plan_tests(channels, ['mg'], 'fr', 10, 1000)
    assert len(kept) == 50 and len(skipped) == 5                  # 10 à retester, 40 gardées telles quelles
    assert sum('probe' not in c for c in kept) == 10
    assert all(c['probe']['ok'] and c['probe']['height'] == 720 for c in kept if 'probe' in c)
    # « Tout retester sur cette box » : GitHub n'est pas cru, même faute de temps.
    channels = [_checked('C%d' % i, 0) for i in range(50)]
    kept, skipped = iptvkodi.plan_tests(channels, ['mg'], 'fr', 10, 1000, trust_old=False)
    assert len(kept) == 10 and len(skipped) == 40 and not any('probe' in c for c in kept)
    # Petite box : le plafond compte aussi celles qu'elle teste.
    kept, skipped = iptvkodi.plan_tests([_checked('C%d' % i, 9) for i in range(50)], ['mg'], 'fr', 10, 25)
    assert len(kept) == 25 and len(skipped) == 25


def test_a_working_channel_out_of_the_limit_stays_two_scans(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    channels = [_ch('C%d' % i, 'us') for i in range(30)]
    own = [dict(c, probe={'ok': True, 'height': 720}) for c in channels[20:28]] + [dict(channels[28], probe={'ok': False})]
    for left in (8, 8, 0):
        kept, skipped = iptvkodi.plan_tests([dict(c) for c in channels], ['mg'], 'fr', 12, 1000)
        spared = iptvkodi.spare_untested(skipped, own)
        assert len(kept) == 12 and len(spared) == left and len(skipped) == 18 - left
        own = spared
    # Une liste française ajoutée à un long abonnement est testée tout de suite, pas après lui.
    kept, _ = iptvkodi.plan_tests(channels + [_ch('TF1', 'fr')], ['mg'], 'fr', 12, 1000)
    assert kept[0]['name'] == 'TF1'


def test_the_nightly_list_tests_working_channels_before_dead_ones():
    channels = [_ch('C%d' % i, 'us') for i in range(30)]
    worked = set(iptv.url_key(c['url']) for c in channels[20:])
    first = iptvorg.test_order(channels + [_ch('TVM', 'mg'), _ch('TF1', 'fr')], ['mg'], 'fr', 12, worked=worked)[0]
    assert [c['name'] for c in first] == ['TVM'] + ['C%d' % i for i in range(20, 30)] + ['TF1']


def test_the_nightly_list_tests_yesterdays_channels_first(tmp_path, monkeypatch):
    monkeypatch.setattr(iptv, 'load_playlist', lambda url, timeout=0: json.dumps({'alive': {'abc': 720}}))
    assert iptv_clean.worked_before() == {'abc'}
    monkeypatch.setattr(iptv, 'load_playlist', lambda url, timeout=0: '<html>')
    assert iptv_clean.worked_before() == set()
    with open(os.path.join(iptv_clean.ROOT, 'iptv', 'sources.json'), encoding='utf-8') as handle:
        assert json.load(handle)['max_test'] >= 9000           # 7 008 chaînes dans les listes le 26/12


# --- Guide ---------------------------------------------------------------------------------------------

def _guide(tmp_path, m3u, xml):
    out = str(tmp_path / 'g.xml')
    ids, names = epgslim.channel_keys(m3u)
    counts = epgslim.slim(io.BytesIO(xml.encode('utf-8')), ids, names, out, now=NOW, rename=epgslim.channel_map(m3u))
    return counts, open(out, encoding='utf-8').read()


def _show(channel, title, start='20270115080000 +0000', stop='20270115090000 +0000'):
    return '<programme channel="%s" start="%s" stop="%s"><title>%s</title></programme>' % (channel, start, stop, title)


def test_the_guide_of_another_country_never_mixes_in(tmp_path):
    m3u = '#EXTM3U\n#EXTINF:-1 tvg-id="Eurosport1.fr",Eurosport 1\nhttp://h\n'
    names = '<channel id="%s"><display-name>Eurosport 1</display-name></channel>'
    for order in (('Eurosport1.de', 'Eurosport1.fr'), ('Eurosport1.fr', 'Eurosport1.de')):
        (channels, programmes), text = _guide(tmp_path, m3u, '<tv>' + ''.join(names % i for i in order)
                                              + _show('Eurosport1.de', 'DEUTSCH') + _show('Eurosport1.fr', 'FRANCAIS') + '</tv>')
        assert (channels, programmes) == (1, 1) and 'DEUTSCH' not in text and 'FRANCAIS' in text
    # Identifiant absent du guide : une seule chaîne du même nom est prise, pas les deux.
    (channels, _), text = _guide(tmp_path, m3u, '<tv>' + names % 'a.de' + names % 'b.it' + _show('a.de', 'UN')
                                 + _show('b.it', 'DEUX') + '</tv>')
    assert channels == 1 and 'UN' in text and 'DEUX' not in text and 'id="Eurosport1.fr"' in text
    # Chaque chaîne suivie de ses programmes : la bonne l'emporte aussi quand elle arrive après.
    for order in ((('Eurosport1.de', 'DEUTSCH'), ('Eurosport1.fr', 'FRANCAIS')),
                  (('Eurosport1.fr', 'FRANCAIS'), ('Eurosport1.de', 'DEUTSCH'))):
        (channels, programmes), text = _guide(tmp_path, m3u, '<tv>' + ''.join(names % i + _show(i, title) for i, title in order)
                                              + '</tv>')
        assert (channels, programmes) == (1, 1) and 'DEUTSCH' not in text and 'FRANCAIS' in text
    (channels, programmes), text = _guide(tmp_path, m3u, '<tv>' + names % 'a.de' + _show('a.de', 'UN') + names % 'b.it'
                                          + _show('b.it', 'DEUX') + '</tv>')
    assert (channels, programmes) == (1, 1) and 'UN' in text and 'DEUX' not in text
    assert os.listdir(str(tmp_path)) == ['g.xml']                                # rien d'oublié sur le disque


def test_a_marked_channel_keeps_its_name_when_it_is_missing(tmp_path, monkeypatch):
    """La ★ de « TVM » (Madagascar) allait à la chaîne du Mozambique la nuit où la première manquait."""
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(tvfav, 'favourites', lambda: type('F', (), {'names': lambda self: ['TVM']})())
    monkeypatch.setattr(tvtools, 'choices', lambda: type('C', (), {'load': lambda self: {'hidden': ['Kanal'], 'countries': []}})())
    yesterday = tmp_path / 'all.m3u'
    yesterday.write_text('#EXTM3U\n#EXTINF:-1 tvg-country="MG",TVM\nhttp://mg\n#EXTINF:-1 tvg-country="MZ",TVM · Mozambique\nhttp://mz\n'
                         '#EXTINF:-1 tvg-country="SE",Kanal\nhttp://se\n', encoding='utf-8')
    monkeypatch.setattr(tvtools, 'all_path', lambda: str(yesterday))
    here = [_ch('TVM', 'mz'), _ch('Kanal', 'dk'), _ch('Kanal', 'se'), _ch('Libre', 'dk')]
    for _ in range(2):
        owners = iptvkodi.marked_owners(here)
        assert owners == {'tvm': 'mg', 'kanal': 'se'}
        names = [c['name'] for c in iptvorg.distinct_names(here, ['mg'], 'fr', owners)]
        assert names == ['TVM · Mozambique', 'Kanal · Danemark', 'Kanal', 'Libre']
        yesterday.write_text('#EXTM3U\n', encoding='utf-8')                      # noté : la liste d'avant ne sert plus


def test_the_guide_ignores_letter_case_and_keeps_the_time_zone(tmp_path):
    m3u = ('#EXTM3U\n#EXTINF:-1 tvg-ID="m6.fr",FR| M6\nhttp://h\n')
    xml = ('<tv><channel id="M6.fr"><display-name>M6 France</display-name></channel>'
           + _show('M6.fr', 'Journal', '202701151100 +0300', '202701151200 +0300') + '</tv>')
    (channels, programmes), text = _guide(tmp_path, m3u, xml)
    assert (channels, programmes) == (1, 1) and 'channel="m6.fr"' in text
    assert 'start="20270115080000 +0000"' in text and 'stop="20270115090000 +0000"' in text


# --- Chaînes principales ---------------------------------------------------------------------------------

def test_main_channels_get_the_first_numbers():
    text = '#EXTM3U\n' + ''.join('#EXTINF:-1 tvg-chno="%d" group-title="G",C%d\nhttp://h/%d\n' % (i, i, i)
                                 for i in range(1, 6))
    lines = [line for line in tvfav.mark_m3u(text, ['C4', 'C2'], u'★ Favoris').splitlines() if line.startswith('#EXTINF')]
    assert [(line.split('tvg-chno="')[1].split('"')[0], line.rsplit(',', 1)[1]) for line in lines] == [
        ('1', 'C4'), ('2', 'C2'), ('3', 'C1'), ('4', 'C3'), ('5', 'C5')]
    assert tvfav.mark_m3u(text, [], u'★ Favoris') == text                      # sans ★ : rien ne bouge


# --- Une journée après l'autre ---------------------------------------------------------------------------

def test_a_web_page_instead_of_a_list_keeps_its_channels(tmp_path, monkeypatch):
    from test_audit_2152_tv import _scan
    box = _Box(tmp_path, monkeypatch)
    mine = 'http://perso/liste.m3u'
    previous = [{'name': 'Perso 1', 'url': 'http://perso/1', 'attrs': {}, 'source': 'Ma liste',
                 'probe': {'ok': True, 'height': 720}}]
    sources = [(iptvkodi.raketa_source()[0], CLEAN), ('Ma liste', mine)]
    for answer in ('<html>Connecte-toi au Wi-Fi</html>', '', '#EXTM3U\n'):
        box.online[iptvkodi.RAKETA_REPORT] = json.dumps({'date': TODAY, 'time': 1000, 'sources': []})
        box.online[CLEAN] = '#EXTM3U\n#EXTINF:-1,Une\nhttp://one\n'
        box.online[mine] = answer
        planned, _ = _scan(box, monkeypatch, sources, previous)
        assert [c['name'] for c in planned] == ['Une', 'Perso 1'], answer
    box.online[mine] = '#EXTM3U\n#EXTINF:-1,Direct\nhttp://s/live/1.ts\n#EXTINF:-1,Film\nhttp://s/movie/u/p/2.mkv\n'
    planned, _ = _scan(box, monkeypatch, sources, previous)
    assert [c['name'] for c in planned] == ['Une', 'Direct']
    box.online[mine] = '#EXTM3U\n#EXTINF:-1,Film\nhttp://s/movie/u/p/2.mkv\n'         # rien que des films : gardés
    planned, _ = _scan(box, monkeypatch, sources, previous)
    assert [c['name'] for c in planned] == ['Une', 'Film']


def test_kodi_closing_while_the_progress_is_written_never_publishes_half_a_scan(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    closing = {'now': False}

    class _Screen(object):
        def __init__(self, background):
            self.background, self.stop, self.pct = background, False, 0
            self.monitor = type('M', (), {'abortRequested': lambda s: closing['now'],
                                          'waitForAbort': lambda s, t: closing['now']})()

        def set(self, *a):
            pass

        def poll(self):
            return False

        def close(self):
            pass

        def wait(self, thread, hook=None):
            closing['now'] = True              # Kodi se ferme ici : les tests s'arrêtent sans que wait() le voie
            thread.join()
    saved = []
    monkeypatch.setattr(iptvkodi, 'ScanScreen', _Screen)
    monkeypatch.setattr(iptvkodi, 'load_checkpoint', lambda: {})
    monkeypatch.setattr(iptvkodi, 'save_checkpoint', lambda *a, **k: saved.append(k.get('pending')) or 0)
    monkeypatch.setattr(iptvkodi, 'clear_checkpoint', lambda: saved.append('effacé'))
    monkeypatch.setattr(iptvkodi, 'network_check', lambda sources: None)
    monkeypatch.setattr(iptvkodi, 'missing_modules', lambda: ())
    monkeypatch.setattr(iptv, 'probe_all', lambda channels, **k: channels[0].update(probe={'ok': True, 'height': 720}))
    box.online[iptvkodi.RAKETA_REPORT] = json.dumps({'date': TODAY, 'time': 1000, 'sources': []})
    box.online[CLEAN] = '#EXTM3U\n#EXTINF:-1,Une\nhttp://one\n#EXTINF:-1,Deux\nhttp://two\n'
    box.settings['iptv_url1'] = ''
    before = '#EXTM3U\n#EXTINF:-1,Avant\nhttp://avant\n'
    box.m3u.write_text(before, encoding='utf-8')
    assert iptvkodi._iptv_scan(background=True) is False
    assert box.m3u.read_text(encoding='utf-8') == before
    assert saved == [True, True]                         # l'analyse reprendra au prochain démarrage


def test_no_list_left_takes_its_channels_off_the_tv(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch, iptv_raketa='2', iptv_url1='')
    calls = []
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: calls.append((method, params)))
    monkeypatch.setattr(kodi, 'has_addon', lambda addon: True)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon: True, raising=False)
    monkeypatch.setattr(iptvkodi, 'pvr_has_own_list', lambda: False)
    monkeypatch.setattr(iptvkodi, 'publish_status', lambda: None)
    os.makedirs(os.path.dirname(tvtools.all_path()), exist_ok=True)
    listed = '#EXTM3U\n#EXTINF:-1,TVM\nhttp://gh/tvm\n'
    box.m3u.write_text(listed, encoding='utf-8')
    box.report.write_text(json.dumps({'sources': [{'name': 'x', 'url': 'u'}]}), encoding='utf-8')
    assert iptvkodi.forget_lists() is True
    assert box.m3u.read_text(encoding='utf-8') == '#EXTM3U\n' and iptvkodi.load_own() == []
    assert calls == [('Addons.SetAddonEnabled', {'addonid': iptvkodi.PVR_ID, 'enabled': False})]
    shown = []                                            # « Voir le dernier rapport » s'ouvre encore
    monkeypatch.setattr(iptvkodi, 'T', lambda number: '%s')
    monkeypatch.setattr(iptvkodi.xbmcgui, 'Dialog', lambda: type('D', (), {'textviewer': lambda s, *a: shown.append(a)})(), raising=False)
    iptvkodi.iptv_report()
    assert shown
    assert not iptvkodi.sources_changed() and iptvkodi.forget_lists() is False       # une seule fois
    # Réglages illisibles un instant (tout vide) : la TV n'est jamais vidée.
    box.m3u.write_text(listed, encoding='utf-8')
    box.settings.clear()
    assert iptvkodi.forget_lists() is False and 'TVM' in box.m3u.read_text(encoding='utf-8')
    # Une liste à soi reste choisie : rien n'est retiré.
    box.settings.update(iptv_raketa='2', iptv_url1='http://perso/liste.m3u', iptv_name1='Ma liste')
    assert iptvkodi.forget_lists() is False
