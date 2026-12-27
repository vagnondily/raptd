# -*- coding: utf-8 -*-
"""Directs officiels sur YouTube (Viva Madagascar, MBS…) : lecture de la page du direct, liste de la nuit,
filtres de la box et réponse à Kodi. Sans réseau ni Kodi ; pages écrites pour ces tests."""
import gzip
import io
import json
import os
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import test_sound_and_startup  # noqa: E402  (xbmc.Player factice pour player.py, importé par service)
PLAYER_STUB = test_sound_and_startup
import iptv_clean  # noqa: E402
from raketa import iptv, iptvkodi, iptvorg, kodi, router, service, tvtools, ytlive  # noqa: E402
from test_tv_update import TODAY, _Box  # noqa: E402

iptv_clean.PAUSE = 0              # (pas d'attente entre deux essais dans les tests)

VIVA = 'UCxjA5_vnrzATgAuy5yv749A'
MBS = 'UCj8IDT_XOQBje1L5SmAn1Zw'
VIVA_URL = 'plugin://plugin.video.raketaflow/?a=yt_live&id=' + VIVA
MBS_URL = 'plugin://plugin.video.raketaflow/?a=yt_live&id=' + MBS
HLS = 'https://manifest.googlevideo.com/api/manifest/hls_variant/expire/1/file/index.m3u8'


def _response(live=True, hls=HLS, status='OK', **details):
    data = {'videoDetails': dict({'videoId': 'abcdefghi_1', 'title': 'Vaovao "19h" {direct} \\ };',
                                  'author': 'Viva Madagascar', 'isLiveContent': True}, **details),
            'playabilityStatus': {'status': status}}
    if live:
        data['videoDetails']['isLive'] = True
    if hls:
        data['streamingData'] = {'expiresInSeconds': '21540', 'hlsManifestUrl': hls}
    return data


def _page(data, before='var ytInitialPlayerResponse = null;'):
    return ('<!DOCTYPE html><html><head><link rel="canonical" href="https://www.youtube.com/watch?v=abcdefghi_1">'
            '</head><body><script nonce="x">%s</script><script nonce="x">var ytInitialPlayerResponse = %s;'
            'var meta = document.createElement("meta");</script><script>var ytInitialData = {"a": 1};</script>'
            '</body></html>') % (before, json.dumps(data))


HOME_PAGE = ('<html><head><link rel="canonical" href="https://www.youtube.com/channel/%s"></head><script>'
             'var ytInitialPlayerResponse = null; var ytInitialData = {"header": {"title": "MBS"}};</script></html>' % MBS)
CONSENT_PAGE = ('<html><title>Avant de continuer</title><form action="https://consent.youtube.com/save" '
                'method="POST"><button>Tout refuser</button></form></html>')


class _Fetch(object):
    """Répond comme YouTube : la page du direct, puis l'adresse du lecteur."""

    def __init__(self, page, answer=None):
        self.page, self.answer, self.calls = page, answer, []

    def __call__(self, url, data=None, headers=None, timeout=None):
        self.calls.append((url, data, timeout))
        value = self.page if data is None else self.answer
        if isinstance(value, Exception):
            raise value
        return value


# --- Page du direct ---------------------------------------------------------------------------

def test_module_never_imports_kodi():
    lib = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib')
    code = ('import sys; sys.path.insert(0, %r); from raketa import ytlive, iptv, linkcheck; '
            'sys.exit(any(m.startswith("xbmc") or m == "raketa.kodi" for m in sys.modules))' % lib)
    assert subprocess.call([sys.executable, '-c', code]) == 0


def test_live_page_gives_the_stream():
    found = ytlive.parse(_page(_response()))
    assert found['live'] and found['video_id'] == 'abcdefghi_1' and found['hls'] == HLS
    assert found['title'] == 'Vaovao "19h" {direct} \\ };' and found['author'] == 'Viva Madagascar'
    fetch = _Fetch(_page(_response()))
    assert ytlive.resolve(VIVA, fetch)['hls'] == HLS
    assert [c[0] for c in fetch.calls] == ['https://www.youtube.com/channel/%s/live' % VIVA]   # une seule demande


@pytest.mark.parametrize('page', [
    HOME_PAGE,                                                      # page de la chaîne : rien en direct
    HOME_PAGE.replace('var ytInitialPlayerResponse = null; ', ''),
    _page(_response(live=False, hls='', status='LIVE_STREAM_OFFLINE', isUpcoming=True)),       # annoncé
    _page(_response(live=False, hls='')),                                                      # rediffusion
    _page(_response(live=False)),                                   # rediffusion en HLS : pas un direct
])
def test_not_live_is_said_and_nothing_more_is_asked(page):
    fetch = _Fetch(page, json.dumps(_response()))
    found = ytlive.resolve(MBS, fetch)
    assert not found['live'] and not found['hls'] and found['status'] == ytlive.OFFLINE
    assert len(fetch.calls) == 1


def test_consent_page_is_not_read_as_off_air():
    found = ytlive.resolve(VIVA, _Fetch(CONSENT_PAGE))
    assert found['status'] == ytlive.CONSENT and not found['live'] and not found['hls']
    assert ytlive.live_state(VIVA, _Fetch(CONSENT_PAGE)) == 'unknown'
    assert 'SOCS=' in ytlive.COOKIES and 'CONSENT=' in ytlive.COOKIES


def test_live_without_address_asks_the_player_once():
    fetch = _Fetch(_page(_response(hls='')), json.dumps(_response()))
    found = ytlive.resolve(VIVA, fetch)
    assert found['hls'] == HLS and len(fetch.calls) == 2
    url, body, timeout = fetch.calls[1]
    asked = json.loads(body.decode('utf-8'))
    assert url.startswith('https://www.youtube.com/youtubei/v1/player') and 'key=' not in url
    assert asked['videoId'] == 'abcdefghi_1' and asked['context']['client']['clientName'] == 'IOS'
    assert timeout <= 6
    # La demande échoue, ou sa réponse est illisible : on sait quand même que la chaîne est en direct.
    for answer in (IOError('timed out'), '<html>', '[]', 'null'):
        found = ytlive.resolve(VIVA, _Fetch(_page(_response(hls='')), answer))
        assert found['live'] and found['hls'] == ''


def test_robot_check_still_tries_the_player():
    page = _page({'playabilityStatus': {'status': 'LOGIN_REQUIRED', 'reason': 'Sign in'}})
    assert ytlive.parse(page)['status'] == ytlive.BLOCKED
    assert ytlive.resolve(VIVA, _Fetch(page, json.dumps(_response())))['hls'] == HLS
    ended = json.dumps(_response(live=False, hls='', status='LIVE_STREAM_OFFLINE'))
    assert ytlive.resolve(VIVA, _Fetch(page, ended))['status'] == ytlive.OFFLINE
    assert ytlive.live_state(VIVA, _Fetch(page)) == 'unknown'


def test_broken_pages_never_raise():
    cut = _page(_response())[:450]
    broken = _page(_response()).replace('"videoDetails": {', '"videoDetails": {,,')
    for page in (cut, broken, '', None, 'ytInitialPlayerResponse = {', '\x00\xff', '{}', 'ytInitialPlayerResponse = {}'):
        found = ytlive.resolve(VIVA, _Fetch(page, 'pas du JSON'))
        assert set(found) >= {'live', 'video_id', 'title', 'hls', 'status'} and not found['hls']
    # JSON illisible mais page qui dit « en direct », avec l'adresse dedans
    loose = broken.replace('</body>', '<script>{"isLiveNow":true}</script></body>')
    assert ytlive.parse(loose)['live'] and ytlive.parse(loose)['hls'] == HLS
    # Retour à la ligne brut dans un titre : relu quand même
    raw = _page(_response(title='Une NL deux')).replace('Une NL deux', 'Une \n deux')
    assert ytlive.parse(raw)['hls'] == HLS
    for odd in ({'videoDetails': [], 'playabilityStatus': 'OK'}, {'videoDetails': {'videoId': 5}}, [], None):
        assert not ytlive.read_player(odd)['live']


def test_only_https_addresses_and_real_channel_ids():
    assert ytlive.parse(_page(_response(hls='plugin://plugin.video.autre/?x')))['hls'] == ''
    assert ytlive.parse(_page(_response(hls='http://192.168.1.1/x.m3u8')))['hls'] == ''
    for bad in ('', None, 'UC123', VIVA + '/../..', VIVA + '\n'):
        fetch = _Fetch(_page(_response()))
        assert not ytlive.resolve(bad, fetch)['hls'] and not fetch.calls


def test_network_failures():
    assert ytlive.resolve(VIVA, _Fetch(IOError('timed out')))['status'] == ytlive.NETWORK
    refused = IOError('429')
    refused.code = 429
    assert ytlive.resolve(VIVA, _Fetch(refused))['status'] == ytlive.BLOCKED
    assert ytlive.live_state(VIVA, _Fetch(IOError())) == 'unknown'
    assert ytlive.live_state(VIVA, _Fetch(_page(_response()))) == 'yes'
    assert ytlive.live_state(VIVA, _Fetch(HOME_PAGE)) == 'no'


def test_kodi_is_answered_in_time_even_when_dns_hangs():
    begin = time.time()
    found = ytlive.resolve_within(VIVA, 0.2, resolver=lambda *a, **k: time.sleep(3))
    assert time.time() - begin < 1 and found['status'] == ytlive.NETWORK
    assert ytlive.BUDGET <= 15


class _Answer(object):
    def __init__(self, data, encoding=''):
        self.stream, self.headers = io.BytesIO(data), {'Content-Encoding': encoding}

    def read(self, size):
        return self.stream.read(size)

    def close(self):
        pass


def test_fetch_reads_gzip_and_sends_the_cookies(monkeypatch):
    seen = []
    monkeypatch.setattr(ytlive, 'urlopen', lambda request, timeout: seen.append(request) or _Answer(
        gzip.compress('en direct é'.encode('utf-8')), 'gzip'))
    assert ytlive.fetch('https://www.youtube.com/x') == 'en direct é'
    assert 'SOCS=' in seen[0].get_header('Cookie') and 'Mozilla' in seen[0].get_header('User-agent')


# --- Liste de la nuit ---------------------------------------------------------------------------

def _night(tmp_path, live=lambda channel_id: 'unknown', sources=(), texts=None, test=None):
    config = json.load(io.open(os.path.join(ROOT, 'iptv', 'sources.json'), encoding='utf-8'))
    config['sources'] = config['sources'][:1] + list(sources)

    def read(source):
        if source.get('url'):
            return (texts or {}).get(source['url'], ''), 'url', ''
        return iptv_clean.read_source(source)
    tested = []

    def probe(channel, timeout=8):
        tested.append(channel['url'])
        return test(channel) if test else {'ok': False, 'height': None, 'error': '404'}
    out = str(tmp_path / 'out')
    report = iptv_clean.build(config, iptv_clean.load_blocklist(os.path.join(ROOT, 'iptv', 'blocklist.txt')),
                              iptv_clean.load_reference(os.path.join(ROOT, 'iptv', 'madagascar-channels.csv')),
                              out, workers=2, today='2026-12-25', read=read, test=probe, log=lambda *a: None,
                              live=live)
    return report, out, tested


def _lists(out):
    return [iptv.parse_m3u(io.open(os.path.join(out, name), encoding='utf-8').read())
            for name in ('raketa-clean.m3u', 'raketa-mg.m3u')]


OFFICIAL = ['MBS TV', 'Real TV Madagascar', 'RTV Yahoshuah', 'Viva Madagascar']


def test_official_file_is_first_and_clean():
    config = json.load(io.open(os.path.join(ROOT, 'iptv', 'sources.json'), encoding='utf-8'))
    first = config['sources'][0]
    assert first['file'] == 'iptv/sources/madagascar-officiel.m3u' and first['official'] and not first.get('url')
    text, origin, error = iptv_clean.read_source(first)
    channels = iptv.parse_m3u(text)
    assert origin == 'file' and not error and len(channels) == 5
    assert sorted(c['name'] for c in channels if iptv.official(c)) == sorted(OFFICIAL)
    assert [c['name'] for c in channels if not iptv.official(c)] == ['TVM']
    for channel in channels:
        assert channel['attrs']['tvg-country'] == 'MG' and channel['attrs']['tvg-id'].endswith('.mg')
        assert channel['attrs']['tvg-logo'].startswith('https://')
    assert [c['name'] for c in channels if c['attrs'].get('raketa-live') == 'always'] == ['Viva Madagascar']


@pytest.mark.parametrize('state', ['yes', 'no', 'unknown', None])
def test_official_lives_are_always_published(tmp_path, state):
    def live(channel_id):
        if state is None:
            raise IOError('YouTube refuse')
        return state
    report, out, tested = _night(tmp_path, live)
    # (deux fois : une chaîne de Madagascar muette a droit à un deuxième essai)
    assert tested == ['https://uvotv-aniview.global.ssl.fastly.net/hls/live/2120686/tvmmadagascar/playlist.m3u8'] * 2
    for channels in _lists(out):                       # TVM ne répond pas : retirée ; les directs restent
        assert sorted(c['name'] for c in channels) == sorted(OFFICIAL)
        assert all(iptv.official(c) and c['attrs']['group-title'] == 'Madagascar' for c in channels)
        assert VIVA_URL in [c['url'] for c in channels]
    assert [c['live'] for c in report['official']] == [state or 'unknown'] * 4
    assert [c['name'] for c in report['official'] if c['always']] == ['Viva Madagascar']
    assert set(['MBS', 'Real TV', 'RTV Yahoshuah', 'Viva Madagascar']) <= set(report['madagascar']['found'])
    assert 'TVM' in report['madagascar']['missing']
    index = json.load(io.open(os.path.join(out, 'raketa-tested.json'), encoding='utf-8'))
    assert iptv.url_key(VIVA_URL) not in list(index['alive']) + index['dead']
    assert 'Directs officiels sur YouTube' in io.open(os.path.join(out, 'README.md'), encoding='utf-8').read()


def test_official_lives_win_over_doubles_and_foreign_lists_cannot_add_some(tmp_path):
    other = ('#EXTM3U\n#EXTINF:-1 tvg-id="VivaMadagascar.mg" group-title="General",Viva Madagascar (1080p)\n'
             'http://tv.example/viva.m3u8\n#EXTINF:-1 tvg-country="GB",MBS TV\nhttp://tv.example/mbs-gb.m3u8\n'
             '#EXTINF:-1,Inconnue\nplugin://plugin.video.raketaflow/?a=yt_live&id=UC0000000000000000000000\n')
    report, out, tested = _night(tmp_path, sources=[{'name': 'Autre', 'url': 'http://x/l.m3u'}],
                                 texts={'http://x/l.m3u': other},
                                 test=lambda c: {'ok': True, 'height': 1080, 'error': ''})
    channels = _lists(out)[0]
    names = [c['name'] for c in channels]
    assert names.count('Viva Madagascar') == 1 and 'Viva Madagascar (1080p)' not in names
    assert dict((c['name'], c['url']) for c in channels)['Viva Madagascar'] == VIVA_URL
    assert MBS_URL in [c['url'] for c in channels] and 'http://tv.example/mbs-gb.m3u8' in [c['url'] for c in channels]
    assert 'Inconnue' not in names and report['stats']['official'] == 4


def test_a_night_without_network_is_not_published(tmp_path, monkeypatch):
    """Les 4 directs sont toujours là : ils ne doivent pas faire passer une nuit ratée pour une liste."""
    report, _, _ = _night(tmp_path)
    assert report['stats']['kept'] == 4 and iptv_clean.proven(report['stats']) == 0
    monkeypatch.setattr(iptv_clean, 'build', lambda *a, **k: report)
    monkeypatch.setattr(iptv_clean, 'previous_report', lambda: {})
    assert iptv_clean.main(['--out', str(tmp_path / 'x')]) == 1
    before = {'stats': {'kept': 10}, 'date': report['date']}
    assert iptv_clean.too_small({'stats': {'kept': 9, 'official': 4}, 'date': report['date']}, before)
    good = dict(report, stats=dict(report['stats'], kept=5))
    monkeypatch.setattr(iptv_clean, 'build', lambda *a, **k: good)
    assert iptv_clean.main(['--out', str(tmp_path / 'x')]) == 0


# --- Sur la box ---------------------------------------------------------------------------------

def _viva(**attrs):
    return {'name': 'Viva Madagascar', 'url': VIVA_URL, 'extras': [], 'source': 'Raketa',
            'attrs': dict({'tvg-country': 'MG', 'raketa-checked': '2020-01-01', 'raketa-quality': '?'}, **attrs)}


def test_box_never_tests_nor_drops_an_official_live(monkeypatch):
    monkeypatch.setattr(iptv, 'fetch', lambda *a, **k: pytest.fail('testée comme un flux'))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    viva = _viva()
    assert iptv.probe(viva)['ok'] and iptv.checked_probe(viva)['ok']           # même sur une vieille liste
    key = iptv.url_key(VIVA_URL)
    kept, dropped = iptv.known_results([_viva()], dead={key: 1})
    assert len(kept) == 1 and not dropped
    kept, dropped = iptvkodi.skip_known([dict(_viva(), probe=iptv.checked_probe(viva))], {'dead': {key}},
                                        {key: time.time()}, favourites=(), starred=())
    assert len(kept) == 1 and not dropped
    assert iptvkodi.protected_channel(viva, favourites=['fr'], starred=[])
    # qualité inconnue refusée, qualité minimale : ne concernent pas un direct YouTube
    assert iptv.select([_viva()], min_height=1080, keep_unknown=False)[0]['url'] == VIVA_URL
    hls = {'name': 'Viva Madagascar', 'url': 'http://x/v.m3u8', 'attrs': {'tvg-country': 'MG'},
           'probe': {'ok': True, 'height': 1080}}
    for channels in ([hls, _viva()], [_viva(), hls]):
        assert [c['url'] for c in iptv.select(channels)] == [VIVA_URL]
    # plafonds d'une petite box, sans Madagascar en pays favori
    many = [{'name': 'F%d' % n, 'url': 'http://x/%d' % n, 'attrs': {'tvg-country': 'FR'}} for n in range(9)]
    assert VIVA_URL in [c['url'] for c in iptvorg.test_order(many + [_viva()], ['fr'], 'fr', 3)[0]]


def test_official_live_keeps_its_name():
    other = {'name': 'MBS TV', 'url': 'http://x/mbs', 'attrs': {'tvg-country': 'GB'}}
    mbs = {'name': 'MBS TV', 'url': MBS_URL, 'attrs': {'tvg-country': 'MG'}}
    names = dict((c['url'], c['name']) for c in iptvorg.distinct_names([other, mbs], ['gb']))
    assert names == {'http://x/mbs': 'MBS TV · Royaume-Uni', MBS_URL: 'MBS TV'}


def test_official_live_reaches_the_tv_unchanged(tmp_path):
    path = str(tmp_path / 'raketa-all.m3u')
    iptv.write_m3u(iptvorg.organize(iptv.select([_viva()])), path, missing_modules=('inputstream.adaptive',))
    text = io.open(path, encoding='utf-8').read()
    shown = tvtools.filter_m3u(text, dead=[iptv.url_key(VIVA_URL)], home=())
    assert VIVA_URL in shown.splitlines()
    assert iptv.parse_m3u(shown)[0]['url'] == VIVA_URL
    assert VIVA_URL not in tvtools.filter_m3u(text, hidden=['Viva Madagascar'])   # masquée par l'utilisateur


def test_quick_update_takes_the_official_lives(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch, iptv_min_quality='2', iptv_keep_unknown='false', iptv_favourite='fr')
    box.scanned()
    box.publish_github(1000, [('France 24', 'http://gh/f24', 'FR', TODAY), ('Viva Madagascar', VIVA_URL, 'MG', TODAY)])
    assert iptvkodi.quick_update() is True
    assert VIVA_URL in box.tv().splitlines()
    # Liste vieille de plus d'une semaine : les seuls directs YouTube ne remplacent pas la TV d'avant.
    before = box.tv()
    box.publish_github(2000, [('France 24', 'http://gh/f24', 'FR', '2020-01-01'),
                              ('Viva Madagascar', VIVA_URL, 'MG', '2020-01-01')])
    assert iptvkodi.quick_update() is None and box.tv() == before
    # « Madagascar seulement », un jour où il n'y a que les directs : c'est bien la liste.
    box.publish_github(3000, [('Viva Madagascar', VIVA_URL, 'MG', TODAY)])
    assert iptvkodi.quick_update() is True and VIVA_URL in box.tv() and 'http://gh/f24' not in box.tv()


def test_a_scan_where_everything_failed_is_seen():
    dead = [{'name': str(n), 'url': 'http://x/%d' % n} for n in range(25)]
    assert iptv.only_official([_viva()], dead + [_viva()], minimum=20)
    assert not iptv.only_official([_viva()], dead[:5], minimum=20)
    assert not iptv.only_official([_viva(), dead[0]], dead, minimum=20)
    assert not iptv.only_official([_viva()], [_viva()])


# --- Clic sur la chaîne --------------------------------------------------------------------------

class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


class _Item(object):
    def __init__(self, label='', label2='', path='', offscreen=False):
        self.path, self.mime, self.lookup, self.props = path, '', True, {}

    def setMimeType(self, value):
        self.mime = value

    def setContentLookup(self, value):
        self.lookup = value

    def setProperty(self, key, value):
        self.props[key] = value


@pytest.fixture
def click(monkeypatch):
    seen = {'resolved': [], 'notes': [], 'rpc': [], 'home': _Home()}
    monkeypatch.setattr(kodi, 'HOME', seen['home'])
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: seen['notes'].append(text))
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: seen['rpc'].append((method, params)))
    monkeypatch.setattr(router, 'T', {33520: '%s : pas en direct', 33521: '%s : YouTube muet', 33522: 'Cette chaîne'}.get)
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item, raising=False)
    monkeypatch.setattr(router.xbmcplugin, 'setResolvedUrl',
                        lambda handle, ok, item: seen['resolved'].append((handle, ok, item)), raising=False)
    monkeypatch.setattr(router.player, '_hide_kodi_failure', lambda *a: None)
    monkeypatch.setattr(iptvkodi, '_read_text', lambda path: '#EXTM3U\n#EXTINF:-1,Viva Madagascar\n%s\n' % VIVA_URL)
    monkeypatch.setattr(tvtools, 'all_path', lambda: 'raketa-all.m3u')
    return seen


def _open(monkeypatch, found, handle='7', channel=VIVA):
    monkeypatch.setattr(ytlive, 'resolve', lambda *a, **k: found)
    router._run(['plugin://plugin.video.raketaflow/', handle, '?a=yt_live&id=' + channel, 'resume:false'],
                int(handle), {'a': 'yt_live', 'id': channel})


def test_click_plays_the_live(monkeypatch, click):
    _open(monkeypatch, ytlive._answer('live', True, 'abcdefghi_1', 'Vaovao', HLS))
    (handle, ok, item), = click['resolved']
    assert (handle, ok, item.path, item.lookup) == (7, True, HLS, False)
    assert item.mime == 'application/vnd.apple.mpegurl' and not item.props      # sans inputstream.adaptive
    assert not click['notes'] and not click['home'].props


@pytest.mark.parametrize('status,text', [
    ('offline', 'Viva Madagascar : pas en direct'), ('network', 'Viva Madagascar : YouTube muet'),
    ('blocked', 'Viva Madagascar : YouTube muet'), ('live', 'Viva Madagascar : YouTube muet')])
def test_click_when_there_is_nothing_to_play(monkeypatch, click, status, text):
    _open(monkeypatch, ytlive._answer(status))
    assert [(h, ok) for h, ok, _ in click['resolved']] == [(7, False)] and click['notes'] == [text]
    # Le service ne répète pas le message et ne compte pas une panne de la TV (une seule fois).
    monkeypatch.setattr(service, '_channel_name', lambda channel: pytest.fail('compté comme une panne'))
    svc = service.Service.__new__(service.Service)
    svc.tv_failures = []
    svc._tv_failed(5)
    assert svc.tv_failures == [] and click['notes'] == [text]
    assert not service._already_told()


def test_told_mark_does_not_hide_a_later_failure(click):
    click['home'].setProperty(router.TV_TOLD, str(time.time() - 60))
    assert not service._already_told() and not click['home'].getProperty(router.TV_TOLD)
    click['home'].setProperty(router.TV_TOLD, 'x')
    assert not service._already_told()


def test_click_without_handle_or_unknown_channel(monkeypatch, click):
    _open(monkeypatch, None, handle='-1')
    assert click['rpc'] == [('Player.Open', {'item': {'file': VIVA_URL}})] and not click['resolved']
    _open(monkeypatch, None, handle='-1', channel='nimporte')
    assert len(click['rpc']) == 1
    monkeypatch.undo()


def test_texts_exist_in_both_languages():
    for language in ('en_gb', 'fr_fr'):
        path = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'language',
                            'resource.language.' + language, 'strings.po')
        text = io.open(path, encoding='utf-8').read()
        assert all('msgctxt "#%d"' % number in text for number in (33520, 33521, 33522))
