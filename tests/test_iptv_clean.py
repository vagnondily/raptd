# -*- coding: utf-8 -*-
"""Liste IPTV propre publiée sur GitHub (tools/iptv_clean.py), sans réseau."""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
sys.path.insert(0, os.path.join(HERE, '..', 'plugin.video.raketaflow', 'resources', 'lib'))

import iptv_clean  # noqa: E402
from raketa import iptv  # noqa: E402

iptv_clean.PAUSE = 0              # (pas d'attente entre deux essais dans les tests)

ROOT = os.path.join(HERE, '..')

LIST_MG = '''#EXTM3U x-tvg-url="https://example.org/guide.xml.gz"
#EXTINF:-1 tvg-id="TVM.mg@SD" group-title="General",TVM HD
http://tv.example/tvm.m3u8
#EXTINF:-1 group-title="Sports",GSTV
http://tv.example/gstv.m3u8
#EXTINF:-1 group-title="Movies",Novegasy
http://tv.example/novegasy.m3u8
#EXTINF:-1 group-title="General",Kolo TV
http://tv.example/kolo.m3u8
'''
LIST_OTHER = '''#EXTM3U
#EXTINF:-1 tvg-country="FR" group-title="Movies",CANAL+ Cinéma
http://tv.example/canal.m3u8
#EXTINF:-1 tvg-country="FR" group-title="Kids",Ciné+ Famiz
http://tv.example/cine.m3u8
#EXTINF:-1 tvg-country="DZ" group-title="General",Canal Algérie
http://tv.example/canal-algerie.m3u8
#EXTINF:-1 group-title="Sports",beIN SPORTS 1
http://tv.example/bein.m3u8
#EXTINF:-1 tvg-country="FR" group-title="News",France 24
http://tv.example/f24.m3u8
#EXTINF:-1 tvg-country="FR" group-title="News",France 24 (720p)
http://tv.example/f24-b.m3u8
#EXTINF:-1 group-title="General",Viva Madagascar
http://tv.example/viva.m3u8
#EXTINF:-1 group-title="General",RTA
http://tv.example/dead.m3u8
#EXTINF:-1 tvg-id="TVM.mg@SD",TVM HD
http://tv.example/tvm.m3u8
#EXTINF:-1 group-title="Undefined",TVM
https://stream.tvm.co.mz/hls/tvm/playlist.m3u8
#EXTINF:-1 group-title="Actualités",Africa Info Direct
http://tv.example/africa-info.m3u8
#EXTINF:-1 group-title="Religious | Gospel",Lumière
http://tv.example/lumiere.m3u8
#EXTINF:-1 tvg-country="BE" group-title="Undefined",Télé Bruxelles
http://tv.example/bx1.m3u8
'''

CONFIG = {'favourite_countries': ['mg'], 'lang': 'fr', 'max_test': 100, 'sources': [
    {'name': 'Madagascar', 'url': 'http://lists.example/mg.m3u', 'country': 'mg'},
    {'name': 'Autres', 'url': 'http://lists.example/other.m3u'},
    {'name': 'En panne', 'url': 'http://lists.example/down.m3u'},
]}


def fake_read(source):
    texts = {'http://lists.example/mg.m3u': LIST_MG, 'http://lists.example/other.m3u': LIST_OTHER}
    if source['url'] in texts:
        return texts[source['url']], 'url', ''
    return '', '', 'HTTP Error 503'


def fake_test(channel, timeout=8):
    if 'dead' in channel['url']:
        return {'ok': False, 'height': None, 'error': '404'}
    height = 720 if channel['url'].endswith('-b.m3u8') else 1080
    return {'ok': True, 'height': height, 'bandwidth': 0, 'speed': None, 'latency': 0.2, 'error': ''}


def _build(tmp_path):
    patterns = iptv_clean.load_blocklist(os.path.join(ROOT, 'iptv', 'blocklist.txt'))
    reference = iptv_clean.load_reference(os.path.join(ROOT, 'iptv', 'madagascar-channels.csv'))
    out = str(tmp_path / 'out')
    report = iptv_clean.build(CONFIG, patterns, reference, out, workers=4, today='2026-12-13',
                              read=fake_read, test=fake_test, log=lambda *a: None, worked=())
    return report, out


def test_pay_channels_never_reach_the_list(tmp_path):
    report, out = _build(tmp_path)
    text = io.open(os.path.join(out, 'raketa-clean.m3u'), encoding='utf-8').read()
    for name in ('GSTV', 'Novegasy', 'CANAL+', 'Ciné+', 'beIN'):
        assert name not in text, name
    assert 'Canal Algérie' in text            # chaîne publique gratuite : « Canal » seul n'est pas bloqué
    assert set(report['pay_removed']) >= {'GSTV', 'Novegasy', 'CANAL+ Cinéma', 'Ciné+ Famiz', 'beIN SPORTS 1'}


def test_working_channels_kept_once_madagascar_first(tmp_path):
    report, out = _build(tmp_path)
    channels = iptv.parse_m3u(io.open(os.path.join(out, 'raketa-clean.m3u'), encoding='utf-8').read())
    names = [c['name'] for c in channels]
    assert names.count('TVM HD') == 1                       # même adresse dans deux listes
    assert len([n for n in names if n.startswith('France 24')]) == 1   # doublon : la meilleure version
    assert 'RTA' not in names                               # ne répond pas
    assert names[:3] == ['Kolo TV', 'TVM HD', 'Viva Madagascar']     # Madagascar en tête
    viva = channels[names.index('Viva Madagascar')]
    assert viva['attrs']['tvg-country'] == 'MG'             # reconnue grâce au CSV des chaînes malgaches
    assert all(c['attrs']['raketa-checked'] == '2026-12-13' for c in channels)
    assert channels[names.index('France 24')]['attrs']['raketa-quality'] == 'FHD'
    mg = iptv.parse_m3u(io.open(os.path.join(out, 'raketa-mg.m3u'), encoding='utf-8').read())
    assert [c['name'] for c in mg] == ['Kolo TV', 'TVM HD', 'Viva Madagascar']
    head = io.open(os.path.join(out, 'raketa-clean.m3u'), encoding='utf-8').readline()
    assert 'example.org' not in head          # guide d'une source pas repris (souvent d'un autre pays)


def test_report_lists_madagascar_found_missing_and_pay(tmp_path):
    report, out = _build(tmp_path)
    mg = report['madagascar']
    assert {'Kolo TV', 'Viva Madagascar', 'TVM'} <= set(mg['found'])
    assert 'RTA' in mg['missing']
    assert {'GSTV', 'Novegasy'} <= set(mg['pay_excluded'])
    saved = json.load(io.open(os.path.join(out, 'report.json'), encoding='utf-8'))
    # Kolo, TVM HD, Viva, Canal Algérie, France 24, et les 4 chaînes ajoutées pour les groupes
    assert saved['stats']['kept'] == report['stats']['kept'] == 9
    down = [s for s in saved['sources'] if s['name'] == 'En panne'][0]
    assert down['error'] == 'HTTP Error 503' and down['added'] == 0
    readme = io.open(os.path.join(out, 'README.md'), encoding='utf-8').read()
    assert 'raketa-clean.m3u' in readme and 'Payantes, jamais ajoutées' in readme


def test_local_copy_used_when_address_is_not_a_playlist(tmp_path):
    source = {'name': 'M3U Player Pro', 'url': 'http://lists.example/page', 'file': 'iptv/sources/free-streams-fr.m3u'}
    text, origin, error = iptv_clean.read_source(source, root=ROOT, load=lambda url, timeout: '<html>…</html>')
    assert origin == 'file' and error == 'pas une liste M3U' and '#EXTINF' in text


def test_sources_file_is_valid():
    config = json.load(io.open(os.path.join(ROOT, 'iptv', 'sources.json'), encoding='utf-8'))
    assert len(config['sources']) >= 6
    for source in config['sources']:
        assert source['name'] and (source.get('url') or source.get('file'))
        if source.get('file'):
            assert os.path.exists(os.path.join(ROOT, source['file']))


# --- Sur la box : liste Raketa Flow ------------------------------------------------------------

def _box_modules():
    sys.path.insert(0, HERE)
    from test_player_features import _fake_kodi_modules
    _fake_kodi_modules()
    from raketa import iptvkodi
    return iptvkodi


def test_checked_channels_are_not_tested_again_unless_too_old():
    now = 1797120000                                   # 13/12/2026
    channel = {'name': 'TVM', 'url': 'http://x', 'attrs': {'raketa-checked': '2026-12-12', 'raketa-quality': 'HD'}}
    result = iptv.checked_probe(channel, now=now)
    assert result['ok'] and result['height'] == 720 and result['checked'] == '2026-12-12'
    old = {'name': 'TVM', 'url': 'http://x', 'attrs': {'raketa-checked': '2026-11-20', 'raketa-quality': 'HD'}}
    assert iptv.checked_probe(old, now=now) is None             # plus d'une semaine : retestée
    assert iptv.checked_probe({'name': 'TVM', 'url': 'http://x', 'attrs': {}}, now=now) is None
    assert iptv.checked_probe({'attrs': {'raketa-checked': 'n’importe quoi'}}, now=now) is None
    unknown = {'attrs': {'raketa-checked': '2026-12-13', 'raketa-quality': '?'}}
    assert iptv.checked_probe(unknown, now=now)['height'] is None


def test_probe_all_skips_channels_already_checked():
    tested = []
    channels = [{'name': 'A', 'url': 'http://a', 'probe': {'ok': True, 'height': 720}},
                {'name': 'B', 'url': 'http://b'}]
    iptv.probe_all(channels, workers=2, test=lambda c, timeout=8: tested.append(c['name']) or {'ok': True})
    assert tested == ['B']


def _settings(monkeypatch, iptvkodi, settings):
    get = lambda key, default='': settings.get(key, default)
    monkeypatch.setattr(iptvkodi.kodi, 'setting', get)
    monkeypatch.setattr(iptvkodi.kodi, 'set_setting', lambda key, value: settings.__setitem__(key, value))
    monkeypatch.setattr(iptvkodi.kodi, 'setting_int', lambda key, default=0: int(settings.get(key, default)))
    monkeypatch.setattr(iptvkodi.kodi, 'setting_bool',
                        lambda key, default=False: settings[key] == 'true' if key in settings else default)
    monkeypatch.setattr(iptvkodi, 'T', lambda key: {33185: 'Liste Raketa Flow', 33183: 'Toutes',
                                                    33184: 'Madagascar', 32600: 'Liste %d'}.get(key, str(key)))


def test_raketa_list_is_always_there_without_taking_a_slot(monkeypatch):
    iptvkodi = _box_modules()
    base = 'https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/'
    settings = dict(('iptv_url%d' % slot, 'http://perso.example/%d.m3u' % slot) for slot in range(1, 7))
    settings['iptv_url3'] = base + 'raketa-clean.m3u'          # mise dans une case par la 2.7.0
    _settings(monkeypatch, iptvkodi, settings)
    sources = iptvkodi.configured_sources()
    assert sources[0] == ('Liste Raketa Flow · Toutes', base + 'raketa-clean.m3u')   # en premier, d'office
    assert [url for _, url in sources].count(base + 'raketa-clean.m3u') == 1         # jamais lue deux fois
    assert len(sources) == 6                                    # les 5 listes perso restent
    assert iptvkodi.add_raketa_list(1) == 'Liste Raketa Flow · Madagascar'
    assert iptvkodi.configured_sources()[0][1] == base + 'raketa-mg.m3u'
    settings['iptv_raketa'] = '2'                               # désactivée dans Réglages > TV
    assert all('raketa-mg' not in url for _, url in iptvkodi.configured_sources())


def test_channels_checked_by_github_skip_the_test_cap(monkeypatch):
    iptvkodi = _box_modules()
    _settings(monkeypatch, iptvkodi, {})
    ready = [{'name': 'Prête %d' % i, 'url': 'http://r/%d' % i, 'attrs': {}, 'probe': {'ok': True}}
             for i in range(30)]
    raw = [{'name': 'Brute %d' % i, 'url': 'http://b/%d' % i, 'attrs': {}} for i in range(30)]
    kept, skipped = iptvkodi.plan_tests(ready + raw, ['mg'], 'fr', limit=10, cap=25)
    assert sum(1 for c in kept if 'probe' in c) == 25           # déjà testées : jusqu'au plafond large
    assert sum(1 for c in kept if 'probe' not in c) == 10       # à tester : plafond de tests
    assert len(skipped) == 25


def test_lists_already_checked_by_github_are_known(monkeypatch):
    iptvkodi = _box_modules()
    report = {'sources': [
        {'url': 'https://iptv-org.github.io/iptv/countries/fr.m3u', 'read_from': 'url', 'channels': 230, 'error': ''},
        {'url': 'https://m3uplayerpro.com/free-streams/fr', 'read_from': 'file', 'channels': 39, 'error': ''},
        {'url': 'https://mort.example/l.m3u', 'read_from': 'url', 'channels': 0, 'error': 'HTTP 404'}]}
    monkeypatch.setattr(iptvkodi.iptv, 'load_playlist', lambda url, timeout=0: json.dumps(report))
    assert iptvkodi.raketa_covered() == {'https://iptv-org.github.io/iptv/countries/fr.m3u'}


def test_same_name_in_another_country_is_not_malagasy(tmp_path):
    report, out = _build(tmp_path)
    channels = iptv.parse_m3u(io.open(os.path.join(out, 'raketa-clean.m3u'), encoding='utf-8').read())
    mozambique = [c for c in channels if 'tvm.co.mz' in c['url']][0]
    assert mozambique['attrs'].get('tvg-country') == 'MZ'          # TVM du Mozambique (domaine .mz)
    assert mozambique['attrs']['group-title'] != 'Madagascar'
    mg = iptv.parse_m3u(io.open(os.path.join(out, 'raketa-mg.m3u'), encoding='utf-8').read())
    assert all('tvm.co.mz' not in c['url'] for c in mg)


def test_unknown_groups_are_guessed_or_sorted_by_country(tmp_path):
    report, out = _build(tmp_path)
    channels = iptv.parse_m3u(io.open(os.path.join(out, 'raketa-clean.m3u'), encoding='utf-8').read())
    group = dict((c['name'], c['attrs']['group-title']) for c in channels)
    assert group['Africa Info Direct'] == 'Info'          # « Actualités »
    assert group['Lumière'] == 'Religion'                 # « Religious | Gospel »
    assert group['Télé Bruxelles'] == 'Autres · Belgique'  # rien à deviner : rangée par pays


def test_epg_only_from_config(tmp_path):
    patterns = iptv_clean.load_blocklist(os.path.join(ROOT, 'iptv', 'blocklist.txt'))
    config = dict(CONFIG, epg='https://guide.example/fr.xml.gz')
    out = str(tmp_path / 'out')
    iptv_clean.build(config, patterns, [], out, workers=2, today='2026-12-13',
                     read=fake_read, test=fake_test, log=lambda *a: None, worked=())
    head = io.open(os.path.join(out, 'raketa-clean.m3u'), encoding='utf-8').readline()
    assert 'https://guide.example/fr.xml.gz' in head


def test_web_page_about_m3u_falls_back_to_the_local_copy(tmp_path):
    page = '<html><p>Exemple : #EXTINF:-1,Ma chaîne</p></html>'
    local = tmp_path / 'copie.m3u'
    local.write_text('#EXTM3U\n#EXTINF:-1,France 24\nhttp://tv.example/f24.m3u8\n', encoding='utf-8')
    source = {'name': 'Page', 'url': 'http://site.example/page', 'file': 'copie.m3u'}
    text, origin, error = iptv_clean.read_source(source, root=str(tmp_path), load=lambda url, timeout=30: page)
    assert origin == 'file' and 'France 24' in text and error


def test_country_groups_use_full_country_names():
    from raketa import iptvorg
    chans = [{'name': 'Canal Argentino', 'url': 'http://example.com/a.m3u8',
              'attrs': {'tvg-country': 'AR', 'group-title': ''}},
             {'name': 'Kanal Kosova', 'url': 'http://example.com/k.m3u8',
              'attrs': {'tvg-country': 'XK', 'group-title': ''}}]
    groups = sorted(c['group'] for c in iptvorg.organize(chans))
    assert groups == ['Autres · Argentine', 'Autres · Kosovo']


def test_every_tested_channel_is_published_so_the_box_does_not_test_it_again(tmp_path):
    report, out = _build(tmp_path)
    tested = json.load(io.open(os.path.join(out, 'raketa-tested.json'), encoding='utf-8'))
    assert tested['date'] == '2026-12-13'
    assert tested['dead'] == [iptv.url_key('http://tv.example/dead.m3u8')]          # RTA : morte
    kept = iptv.parse_m3u(io.open(os.path.join(out, 'raketa-clean.m3u'), encoding='utf-8').read())
    assert all(iptv.url_key(c['url']) in tested['alive'] for c in kept)
    # Doublon écarté de la liste (France 24 en 720p) : il marche, la box n'a pas à le retester.
    assert tested['alive'][iptv.url_key('http://tv.example/f24-b.m3u8')] == 720
    assert 'raketa-tested.json' in report['urls']['tested']


def test_homonym_needs_proof_and_server_of_another_country_wins():
    # « RTA » existe à Madagascar et en Afghanistan : la RTA afghane (serveur rta-tv, comme
    # « RTA Education » marquée AF) ne doit plus être rangée dans Madagascar.
    afghan = '''#EXTM3U
#EXTINF:-1 tvg-id="a094542a" group-title="General",RTA
https://rta-tv.akamaized.net/live/SD/RTA-1/RTA/RTA-1.m3u8
#EXTINF:-1 tvg-country="AF" tvg-id="RTAEducation.af@SD",RTA Education
https://rta-tv.akamaized.net/live/SD/RTA-4/RTA/RTA-4.m3u8
#EXTINF:-1 group-title="General",Viva Madagascar
https://cdn.shared.example/viva.m3u8
#EXTINF:-1 tvg-country="FR",France 24
https://cdn.shared.example/f24.m3u8
#EXTINF:-1 tvg-country="BE",BX1
https://cdn.shared.example/bx1.m3u8
#EXTINF:-1 group-title="General",TVM
https://tv.example/tvm-unknown.m3u8
'''
    config = {'sources': [{'name': 'Mondiale', 'url': 'http://lists.example/world.m3u'},
                          {'name': 'Madagascar', 'url': 'http://lists.example/mg.m3u', 'country': 'mg'}]}
    texts = {'http://lists.example/world.m3u': afghan,
             'http://lists.example/mg.m3u': '#EXTM3U\n#EXTINF:-1,RTV\nhttp://mg.example/rtv.m3u8\n'}
    reference = iptv_clean.load_reference(os.path.join(ROOT, 'iptv', 'madagascar-channels.csv'))
    homonyms = iptv_clean.load_homonyms(os.path.join(ROOT, 'iptv', 'madagascar-homonyms.txt'))
    assert {'rta', 'tvm', 'rtv'} <= homonyms
    channels, _, _, _ = iptv_clean.collect(config, [], reference, homonyms=homonyms,
                                           read=lambda s: (texts[s['url']], 'url', ''))
    country = dict((c['name'], c['attrs'].get('tvg-country')) for c in channels)
    assert country['RTA'] == 'AF'               # même serveur que RTA Education (Afghanistan)
    assert country['TVM'] != 'MG'               # homonyme sans preuve
    assert country['RTV'] == 'MG'               # homonyme, mais dans la liste de Madagascar
    assert country['Viva Madagascar'] == 'MG'   # serveur partagé par plusieurs pays : ne prouve rien


def test_pay_channels_are_found_by_brand_and_tvg_id():
    patterns = iptv_clean.load_blocklist(os.path.join(ROOT, 'iptv', 'blocklist.txt'))
    for name, attrs in [('beIN Sports 1', {}), ('Sport 1', {'tvg-id': 'beINSports1.qa@SD'}), ('Eurosport2', {}),
                        ('Novelas TV2', {}), ('Canal', {'tvg-id': 'CanalPlus.fr'})]:
        assert iptv_clean.blocked({'name': name, 'attrs': attrs}, patterns), name
    for name, attrs in [('GS TV', {'tvg-id': 'GSTV.in@SD'}), ('France 24', {}), ('TVM', {'tvg-id': 'TVM.mg'})]:
        assert not iptv_clean.blocked({'name': name, 'attrs': attrs}, patterns), name
