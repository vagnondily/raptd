# -*- coding: utf-8 -*-
"""Tests 2.15.2 (sans Kodi) : TV, guide et liste GitHub (audit de la 2.15.1).  python3 -m pytest tests"""
import json
import os
import sys
import types

sys.path.insert(0, os.path.dirname(__file__))
from test_tv_update import _Box, CLEAN, TODAY  # noqa: E402
from raketa import epgslim, iptv, iptvkodi, iptvorg, tvtools  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')


class _Stop(Exception):
    pass


def _scan(box, monkeypatch, sources, previous=None):
    """Analyse jusqu'au plan des tests : renvoie les chaînes qui seraient testées (ou None)."""
    monkeypatch.setattr(iptvkodi, 'configured_sources', lambda: sources)
    monkeypatch.setattr(iptvkodi, 'load_checkpoint', lambda: {})
    monkeypatch.setattr(iptvkodi, 'tv_gate', lambda: False)
    saved = []
    monkeypatch.setattr(iptvkodi, 'save_checkpoint', lambda *a, **k: saved.append(a) or 0)

    class _Screen(object):
        def __init__(self, background):
            self.stop = False

        def set(self, *args):
            pass

        def poll(self):
            return False

        def close(self):
            pass
    monkeypatch.setattr(iptvkodi, 'ScanScreen', _Screen)
    if previous is not None:
        os.makedirs(os.path.dirname(tvtools.all_path()), exist_ok=True)
        iptv.write_m3u(previous, tvtools.all_path())
    planned = []

    def plan(channels, *args, **kwargs):
        planned.extend(channels)
        raise _Stop()
    monkeypatch.setattr(iptvkodi, 'plan_tests', plan)
    try:
        result = iptvkodi._iptv_scan(background=True)
    except _Stop:
        return planned, saved
    return result, saved


def test_a_list_down_today_keeps_its_channels(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.online[iptvkodi.RAKETA_REPORT] = json.dumps({'date': TODAY, 'time': 1000, 'sources': []})
    box.online[CLEAN] = '#EXTM3U\n#EXTINF:-1,Une\nhttp://one\n'
    previous = [{'name': 'Perso 1', 'url': 'http://perso/1', 'attrs': {}, 'source': 'Ma liste',
                 'probe': {'ok': True, 'height': 720}},
                {'name': 'Autre', 'url': 'http://other/1', 'attrs': {}, 'source': 'Autre liste'}]
    planned, _ = _scan(box, monkeypatch, [(iptvkodi.raketa_source()[0], CLEAN), ('Ma liste', 'http://down/list.m3u')],
                       previous)
    names = [c['name'] for c in planned]
    assert 'Perso 1' in names and 'Autre' not in names          # reprise, et seulement de cette liste


def test_every_list_down_keeps_the_tv_and_the_pending_scan(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    result, saved = _scan(box, monkeypatch, [(iptvkodi.raketa_source()[0], CLEAN), ('Ma liste', 'http://down')])
    assert result is False and saved == []                       # rien d'écrasé, l'analyse reprendra


def test_local_channels_of_a_list_github_already_checked_are_still_tested(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    mg = 'https://iptv-org.github.io/iptv/countries/mg.m3u'
    box.online[iptvkodi.RAKETA_REPORT] = json.dumps({'date': TODAY, 'time': 1000, 'sources': [
        {'url': mg, 'channels': 2, 'read_from': 'url'}]})
    box.online[CLEAN] = '#EXTM3U\n'
    box.online[mg] = '#EXTM3U\n#EXTINF:-1 group-title="News",TV Plus\nhttp://mg/1\n'
    box.online['http://fr.m3u'] = '#EXTM3U\n#EXTINF:-1 tvg-country="FR",France X\nhttp://fr/1\n'
    planned, _ = _scan(box, monkeypatch, [(iptvkodi.raketa_source()[0], CLEAN), ('MG', mg)])
    assert [c['name'] for c in planned] == ['TV Plus']           # pays de la liste : Madagascar
    assert iptvorg.country_of(planned[0]) == 'mg'


def test_github_list_down_is_not_noted_as_up_to_date(tmp_path, monkeypatch):
    source = open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa', 'iptvkodi.py'),
                  encoding='utf-8').read()
    assert "'raketa_version': '' if raketa_failed else list_version(github_report)" in source


def test_country_from_group_or_list():
    assert iptvorg.country_of({'attrs': {'group-title': 'Madagascar'}}) == 'mg'
    assert iptvorg.country_of({'attrs': {'group-title': 'Réunion;News'}}) == 're'
    assert iptvorg.country_of({'attrs': {'group-title': 'News'}}) == ''
    assert iptvorg.country_of({'attrs': {'tvg-id': 'TVM.mz@SD', 'group-title': 'Madagascar'}}) == 'mz'
    assert iptvorg.source_country('https://iptv-org.github.io/iptv/countries/mg.m3u') == 'mg'


def test_written_list_remembers_where_each_channel_came_from(tmp_path):
    path = str(tmp_path / 'all.m3u')
    iptv.write_m3u([{'name': 'A', 'url': 'http://a', 'attrs': {}, 'source': 'Ma liste'}], path)
    assert 'raketa-source="Ma liste"' in open(path, encoding='utf-8').read()


def test_empty_guide_keeps_the_old_one(tmp_path):
    out = tmp_path / 'guide.xml'
    out.write_text('<tv>ancien</tv>', encoding='utf-8')
    import io
    stream = io.BytesIO(b'<?xml version="1.0"?><tv><channel id="X.us"><display-name>X</display-name></channel></tv>')
    count, _ = epgslim.slim(stream, {'tvm.mg'}, {'tvm'}, str(out))
    assert count == 0 and out.read_text(encoding='utf-8') == '<tv>ancien</tv>'


def test_guide_interrupted_by_a_video_is_redone_later(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.m3u.write_text('#EXTM3U\n#EXTINF:-1,TVM\nhttp://gh/tvm\n', encoding='utf-8')
    box.report.write_text(json.dumps({'epg': 'http://guide/epg.xml', 'guide_local': '', 'guide_retry': True}),
                          encoding='utf-8')
    guide = str(tmp_path / 'guide.xml')
    monkeypatch.setattr(iptvkodi, '_guide_path', lambda: guide)
    monkeypatch.setattr(iptvkodi, 'prepare_guide', lambda epg, text, should_stop=None: guide)
    assert iptvkodi.refresh_guide_if_due() is True
    report = box.read_report()
    assert report['guide_local'] == guide and not report['guide_retry']


def test_channel_search_without_tv_hides_what_the_user_hid(monkeypatch):
    from raketa import discover, iptvkodi, kodi, router, tvfav, tvtools
    text = '#EXTM3U\n' + ''.join('#EXTINF:-1 tvg-country="%s",%s\nhttp://tv.example/%d.m3u8\n' % (land, name, n)
                                 for n, (name, land) in enumerate((
                                     ('Info Un', 'FR'), ('Info Deux', 'FR'), ('Info Trois', 'BE'), ('Sport', 'FR'))))
    monkeypatch.setattr(tvtools, '_all_text', lambda: text)
    monkeypatch.setattr(tvtools, 'choices', lambda: types.SimpleNamespace(
        load=lambda: {'hidden': [tvfav.key('Info Deux')], 'countries': ['fr']}))
    monkeypatch.setattr(discover, 'channels', lambda query: [])
    monkeypatch.setattr(discover, 'channel_paths', lambda: {})
    monkeypatch.setattr(iptvkodi, 'dead_here_keys', lambda: set())
    monkeypatch.setattr(iptvkodi, 'favourite_countries', lambda: ['mg'])
    monkeypatch.setattr(kodi, 'T', lambda number: '%s')
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(tvfav, 'favourites', lambda: types.SimpleNamespace(names=lambda: [], has=lambda name: False))
    monkeypatch.setattr(tvfav, 'dress', lambda *a, **k: None)
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    shown = []
    monkeypatch.setattr(router, '_listitem', lambda entry: shown.append(entry['label']))
    monkeypatch.setitem(sys.modules, 'xbmcplugin', types.SimpleNamespace(
        setPluginCategory=lambda *a: None, addDirectoryItem=lambda *a: None))
    tvtools.list_search(1, 'info')
    assert shown == ['Info Un']                 # (« Info Deux » masquée, « Info Trois » : pays décoché, « Sport »…)


def test_opening_the_guide_from_a_channel_does_not_stop_it():
    skin = os.path.join(ROOT, 'skin.raketaflow', '1080i')
    osd = open(os.path.join(skin, 'VideoOSD.xml'), encoding='utf-8').read()
    guide = osd[osd.index('ActivateWindow(TVGuide)') - 200:osd.index('ActivateWindow(TVGuide)')]
    assert 'SetProperty(raketa.nobackstop,1,home)' in guide
    full = open(os.path.join(skin, 'VideoFullScreen.xml'), encoding='utf-8').read()
    assert 'String.IsEmpty(Window(Home).Property(raketa.nobackstop))' in full
    assert 'ClearProperty(raketa.nobackstop,home)' in full


def test_settings_file_of_the_tv_is_written_in_one_go():
    source = open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa', 'iptvkodi.py'),
                  encoding='utf-8').read()
    assert "with open(target, 'w'" not in source
