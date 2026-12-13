# -*- coding: utf-8 -*-
"""Mes chaînes (2.7.0) : chaînes masquées, pays affichés, chaînes principales, recherche. Sans Kodi."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import tvfav, tvtools  # noqa: E402

M3U = '''#EXTM3U url-tvg="http://guide.example/epg.xml"
#EXTINF:-1 tvg-id="TVM.mg@SD" tvg-country="MG" group-title="Madagascar" raketa-quality="HD",TVM HD
http://tv/tvm.m3u8
#EXTINF:-1 tvg-country="MG" group-title="Madagascar",Kolo TV
http://tv/kolo.m3u8
#EXTINF:-1 tvg-country="FR" group-title="Info",France 24
#KODIPROP:inputstream=inputstream.adaptive
http://tv/f24.m3u8
#EXTINF:-1 tvg-country="BE" group-title="Info",RTBF Info
http://tv/rtbf.m3u8
#EXTINF:-1 group-title="Musique",Radio Sans Pays
http://tv/rsp.m3u8
'''


def names(text):
    return [c['name'] for c in tvtools.channels_of(text)]


def test_hidden_channels_and_countries_are_filtered_out():
    assert names(tvtools.filter_m3u(M3U)) == ['TVM HD', 'Kolo TV', 'France 24', 'RTBF Info', 'Radio Sans Pays']
    assert names(tvtools.filter_m3u(M3U, hidden=['Kolo TV (720p)'])) == [
        'TVM HD', 'France 24', 'RTBF Info', 'Radio Sans Pays']           # autre version du nom : même chaîne
    assert names(tvtools.filter_m3u(M3U, countries=['mg', 'fr'])) == ['TVM HD', 'Kolo TV', 'France 24']
    assert names(tvtools.filter_m3u(M3U, countries=['mg', tvtools.UNKNOWN])) == ['TVM HD', 'Kolo TV', 'Radio Sans Pays']


def test_main_channels_always_stay_and_lines_are_kept_whole():
    out = tvtools.filter_m3u(M3U, hidden=['France 24'], countries=['be'], keep=['France 24'])
    assert names(out) == ['France 24', 'RTBF Info']
    assert '#KODIPROP:inputstream=inputstream.adaptive\nhttp://tv/f24.m3u8' in out
    assert out.startswith('#EXTM3U url-tvg="http://guide.example/epg.xml"')   # guide gardé


def test_countries_listed_madagascar_first_then_by_size():
    channels = tvtools.channels_of(M3U)
    codes = [code for code, _, _ in tvtools.country_counts(channels)]
    assert codes[0] == 'mg' and codes[-1] == tvtools.UNKNOWN
    labels = dict((code, label) for code, label, _ in tvtools.country_counts(channels))
    assert labels['mg'] == 'Madagascar' and labels['fr'] == 'France' and labels[tvtools.UNKNOWN] == 'Sans pays'


def test_favourites_group_is_not_taken_as_the_channel_group():
    marked = tvfav.mark_m3u(M3U, ['France 24'], u'★ Favoris')
    channels = tvtools.channels_of(marked)
    assert [c['group'] for c in channels if c['name'] == 'France 24'] == ['Info']
    assert tvtools.group_counts(channels)[0] == ('Info', 2)             # France 24 en tête, puis RTBF


def test_set_visible_only_changes_the_group_shown():
    channels = tvtools.channels_of(M3U)
    info = [c for c in channels if c['group'] == 'Info']
    hidden = tvtools.set_visible(['Kolo TV', 'France 24'], info, [tvfav.key('France 24')])
    assert sorted(hidden) == ['Kolo TV', 'RTBF Info']


def test_search_ignores_accents_case_and_order():
    channels = tvtools.channels_of(M3U)
    assert [c['name'] for c in tvtools.search(channels, 'france')] == ['France 24']
    assert [c['name'] for c in tvtools.search(channels, 'info')] == ['RTBF Info', 'France 24']  # nom avant groupe
    assert [c['name'] for c in tvtools.search(channels, 'KOLO')] == ['Kolo TV']
    assert tvtools.search(channels, '  ') == []


def test_choices_file_survives_bad_content(tmp_path):
    path = str(tmp_path / 'tv_choices.json')
    store = tvtools.Choices(path)
    assert store.load() == {'hidden': [], 'countries': []}
    with open(path, 'w') as handle:
        handle.write('[1, 2')
    assert store.load() == {'hidden': [], 'countries': []}
    store.save({'hidden': ['b', 'A', 'b'], 'countries': ['mg']})
    assert store.load() == {'hidden': ['A', 'b'], 'countries': ['mg']}
