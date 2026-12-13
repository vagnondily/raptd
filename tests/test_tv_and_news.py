# -*- coding: utf-8 -*-
"""Tests 2.3 (sans Kodi) : guide TV allégé, tests de chaînes en pause, nouveautés au démarrage.
python3 -m pytest tests"""
import calendar
import gzip
import io
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import epgslim, iptv, listing  # noqa: E402

NOW = calendar.timegm((2026, 12, 13, 12, 0, 0))


def _xmltv(programmes_per_channel=3):
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv>']
    for cid, name in (('TVM.mg', 'TVM HD'), ('Kolo.mg', 'Kolo TV'), ('Other.fr', 'Autre chaîne'),
                      ('x123', 'TV5Monde Info')):
        parts.append('<channel id="%s"><display-name>%s</display-name></channel>' % (cid, name))
    for cid in ('TVM.mg', 'Kolo.mg', 'Other.fr', 'x123'):
        for hour in (-30, 0, 30, 100)[:programmes_per_channel + 1]:
            start = time.strftime('%Y%m%d%H%M%S', time.gmtime(NOW + hour * 3600))
            stop = time.strftime('%Y%m%d%H%M%S', time.gmtime(NOW + hour * 3600 + 3600))
            parts.append('<programme start="%s +0000" stop="%s +0000" channel="%s">'
                         '<title>Émission %d</title></programme>' % (start, stop, cid, hour))
    parts.append('</tv>')
    return '\n'.join(parts).encode('utf-8')


def test_parse_time_handles_time_zones():
    assert epgslim.parse_time('20261213120000 +0000') == NOW
    assert epgslim.parse_time('20261213130000 +0100') == NOW
    assert epgslim.parse_time('20261213070000 -0500') == NOW
    assert epgslim.parse_time('nonsense') is None


def test_slim_guide_keeps_only_kept_channels_and_next_days(tmp_path):
    out = str(tmp_path / 'guide.xml')
    stream = epgslim.open_source('http://guide', opener=lambda url: io.BytesIO(_xmltv()))
    # TVM par tvg-id, TV5Monde par son nom (id inconnu de la liste), Autre chaîne écartée
    channels, programmes = epgslim.slim(stream, {'TVM.mg'}, {'TV5MONDE INFO HD'}, out, days=3, now=NOW)
    assert channels == 2
    text = open(out, encoding='utf-8').read()
    assert 'Other.fr' not in text and 'Kolo.mg' not in text
    assert 'Émission -30' not in text            # fini depuis longtemps
    assert 'Émission 100' not in text            # dans plus de 3 jours
    assert programmes == 4                         # 0 h et +30 h pour les 2 chaînes
    import xml.etree.ElementTree as ET
    assert ET.parse(out).getroot().tag == 'tv'    # fichier XML valide


def test_slim_guide_reads_gzip(tmp_path):
    data = gzip.compress(_xmltv())
    stream = epgslim.open_source('http://guide', opener=lambda url: io.BytesIO(data))
    channels, _ = epgslim.slim(stream, {'Kolo.mg'}, set(), str(tmp_path / 'g.xml'), now=NOW)
    assert channels == 1


def test_channel_keys_from_iptv_org_playlist():
    m3u = ('#EXTM3U\n#EXTINF:-1 tvg-id="TVM.mg@SD" tvg-name="TVM" group-title="Info",TVM HD\nhttp://a\n'
           '#EXTINF:-1,Kolo TV\nhttp://b\n')
    ids, names = epgslim.channel_keys(m3u)
    assert 'TVM.mg' in ids and 'TVM.mg@SD' in ids
    assert {'TVM', 'TVM HD', 'Kolo TV'} <= names


def test_channel_tests_wait_while_a_video_plays():
    channels = [{'name': 'A', 'url': 'http://a'}, {'name': 'B', 'url': 'http://b'}]
    state = {'pauses': 0}

    def pause():
        state['pauses'] += 1
        return state['pauses'] <= 2          # deux contrôles « en pause », puis on reprend

    original = iptv.probe
    iptv.probe = lambda channel, timeout: {'ok': True, 'height': 720}
    try:
        iptv.probe_all(channels, workers=1, should_pause=pause, sleep=lambda s: None)
    finally:
        iptv.probe = original
    assert all(c['probe']['ok'] for c in channels)
    assert state['pauses'] >= 3


class _Cache(object):
    def __init__(self, data=None, age=None):
        self.data, self.age = data, age

    def get_with_age(self, key):
        return self.data, self.age


def test_news_counts_titles_not_already_in_the_row(monkeypatch):
    old = {'entries': [{'tmdb': '1', 'label': 'A'}, {'tmdb': '2', 'label': 'B'}], 'next': None}
    monkeypatch.setattr(listing, 'cache', lambda: _Cache(old, 4000))
    fresh = [{'tmdb': '3', 'label': 'C'}, {'tmdb': '1', 'label': 'A'}, {'tmdb': '4', 'label': 'D'}]
    monkeypatch.setattr(listing, 'fetch', lambda path, widget, anime, force=False: (fresh, [], None))
    assert listing.check_row('plugin://x', min_age=1800) == 2


def test_news_skips_rows_read_recently_and_new_rows(monkeypatch):
    monkeypatch.setattr(listing, 'cache', lambda: _Cache({'entries': []}, 60))
    monkeypatch.setattr(listing, 'fetch', lambda *a, **k: (_ for _ in ()).throw(AssertionError('lu')))
    assert listing.check_row('plugin://x', min_age=1800) is None
    monkeypatch.setattr(listing, 'cache', lambda: _Cache(None, None))
    monkeypatch.setattr(listing, 'fetch', lambda *a, **k: ([{'tmdb': '9'}], [], None))
    assert listing.check_row('plugin://x') == 0


# --- Mise à jour depuis Raketa Flow -----------------------------------------------------------

from raketa import updater  # noqa: E402


def test_versions_compare_number_by_number():
    assert updater.version_key('2.10.0') > updater.version_key('2.9.9')
    assert updater.version_key('2.3.0') > updater.version_key('2.2.10')


def test_pending_lists_only_newer_installed_addons():
    index = ('<addons><addon id="plugin.video.raketaflow" name="Raketa Flow" version="2.3.0" provider-name="x">'
             '</addon><addon id="skin.raketaflow" version="2.3.0"></addon>'
             '<addon id="repository.raketaflow" version="1.1.0"></addon></addons>')
    remote = updater.parse_index(index)
    todo = updater.pending(remote, {'plugin.video.raketaflow': '2.2.0', 'skin.raketaflow': '2.3.0',
                                    'repository.raketaflow': None})
    assert todo == {'plugin.video.raketaflow': ('2.2.0', '2.3.0')}


def test_place_zip_replaces_the_addon_folder(tmp_path):
    import zipfile as zf
    addons, temp = tmp_path / 'addons', tmp_path / 'temp'
    (addons / 'skin.raketaflow').mkdir(parents=True)
    (addons / 'skin.raketaflow' / 'old.txt').write_text('old')
    temp.mkdir()
    buffer = io.BytesIO()
    with zf.ZipFile(buffer, 'w') as package:
        package.writestr('skin.raketaflow/addon.xml', '<addon version="2.3.0"/>')
    updater.place_zip(buffer.getvalue(), 'skin.raketaflow', str(addons), str(temp))
    assert (addons / 'skin.raketaflow' / 'addon.xml').exists()
    assert not (addons / 'skin.raketaflow' / 'old.txt').exists()
    assert not (addons / 'skin.raketaflow.old').exists()


def test_place_zip_refuses_a_foreign_archive(tmp_path):
    import zipfile as zf
    import pytest
    (tmp_path / 'addons').mkdir()
    buffer = io.BytesIO()
    with zf.ZipFile(buffer, 'w') as package:
        package.writestr('../evil.py', 'x')
    with pytest.raises(ValueError):
        updater.place_zip(buffer.getvalue(), 'skin.raketaflow', str(tmp_path / 'addons'), str(tmp_path))
