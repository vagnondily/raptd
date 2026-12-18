# -*- coding: utf-8 -*-
"""Kodi sur TV LG (webOS) : modules compilés pour la TV, installation sans ce qui n'existe pas
pour elle (Elementum, FFmpeg Direct), chaînes lues sans FFmpeg Direct.  python3 -m pytest tests"""
import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import iptv, iptvkodi, kodi, partners, setup  # noqa: E402

WEBOS_ADDONS = ('pvr.iptvsimple', 'inputstream.adaptive')
NOT_ON_WEBOS = ('inputstream.ffmpegdirect', 'plugin.video.themoviedb.helper')
# 2.21.0 : installés aussi sur TV LG, puis vérifiés sur la TV (lgtorrent.py)
TORRENTS = ('plugin.video.elementum', 'script.elementum.burst')


def _manifest():
    with open(os.path.join(ROOT, 'partners.json'), encoding='utf-8') as handle:
        return json.load(handle)


# --- appareil -----------------------------------------------------------------------------------

def test_fits_device_language_and_webos():
    fr = {'id': 'resource.language.fr_fr', 'when': 'lang_fr'}
    elem = {'id': 'plugin.video.elementum', 'when': 'not_webos'}
    plain = {'id': 'plugin.video.vstream'}
    assert partners.fits_device(fr, 'fr', False) and not partners.fits_device(fr, 'en', False)
    assert partners.fits_device(elem, 'fr', False) and not partners.fits_device(elem, 'fr', True)
    assert partners.fits_device(plain, 'en', True)


def test_manifest_marks_what_lg_tvs_lack():
    data = _manifest()
    when = dict((a['id'], a.get('when')) for a in data['addons'])
    for addon_id in NOT_ON_WEBOS:
        assert when[addon_id] == 'not_webos', addon_id
    for addon_id in WEBOS_ADDONS + TORRENTS + ('plugin.video.vstream', 'service.subtitles.a4ksubtitles'):
        assert when[addon_id] != 'not_webos', addon_id


def test_suggestions_on_webos_skip_only_what_lg_lacks(monkeypatch):
    monkeypatch.setattr(partners, 'manifest', _manifest)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: False)
    monkeypatch.setattr(kodi, 'webos', lambda: True)
    ids = [e['id'] for e in partners.suggestions()]
    assert 'plugin.video.youtube' in ids and 'plugin.video.elementum' in ids
    assert not set(ids) & set(NOT_ON_WEBOS)
    monkeypatch.setattr(kodi, 'webos', lambda: False)
    assert 'plugin.video.elementum' in [e['id'] for e in partners.suggestions()]


def _run_job(monkeypatch, webos):
    monkeypatch.setattr(partners, 'manifest', _manifest)
    monkeypatch.setattr(kodi, 'webos', lambda: webos)
    monkeypatch.setattr(partners, 'installed', lambda addon_id: False)
    asked = []

    def refresh(want=(), timeout=45, on_wait=None):
        asked.extend(want)
        return set(a['id'] for a in _manifest()['addons'])
    monkeypatch.setattr(partners, 'refresh_available', refresh)
    done = []
    monkeypatch.setattr(partners, 'install_addon', lambda key, on_wait=None, own_progress=False: done.append(key) or True)
    monkeypatch.setattr(partners, 'install_repo', lambda repo: True)
    monkeypatch.setattr(setup, 'T', lambda string_id: 'T%d %%s' % string_id)
    monkeypatch.setattr(setup, 'configure', lambda language: [])
    monkeypatch.setattr(setup.InstallJob, '_warm_catalog', lambda self, monitor: None)
    job = setup.InstallJob(['core', 'plus', 'torrent'], 'fr')
    job._run()
    return job, done


def test_install_on_lg_tv_skips_and_says_so(monkeypatch):
    job, done = _run_job(monkeypatch, True)
    assert 'pvr.iptvsimple' in done and 'inputstream.adaptive' in done and 'plugin.video.vstream' in done
    assert set(TORRENTS) <= set(done)                   # 2.21.0 : vérifiés ensuite sur la TV
    assert not set(done) & set(NOT_ON_WEBOS)
    # À l'écran : pas d'étape « échec », mais chacun marqué « Pas pour TV LG » (audit 2.20.1)
    shown = [s for s in job.steps if s['key'] in NOT_ON_WEBOS]
    assert shown and all(s['state'] == 'skip' for s in shown)
    assert job.counts()[1] == 0
    assert any('TMDb Helper' in line for line in job.report)


def test_install_on_android_box_unchanged(monkeypatch):
    job, done = _run_job(monkeypatch, False)
    assert set(NOT_ON_WEBOS + TORRENTS) <= set(done)


# --- chaînes ------------------------------------------------------------------------------------

def test_m3u_without_missing_inputstream(tmp_path):
    channel = {'name': 'Chaîne', 'url': 'http://example.invalid/live.m3u8',
               'extras': ['#KODIPROP:inputstream=inputstream.ffmpegdirect',
                          '#KODIPROP:inputstream.ffmpegdirect.is_realtime_stream=true',
                          '#KODIPROPinputstreamaddon=x',
                          '#EXTVLCOPT:http-user-agent=Mozilla']}
    out = tmp_path / 'tv.m3u'
    iptv.write_m3u([channel], str(out), '', ['inputstream.ffmpegdirect'])
    text = out.read_text(encoding='utf-8')
    assert '#KODIPROP:inputstream=inputstream.ffmpegdirect' not in text
    assert '#EXTVLCOPT:http-user-agent=Mozilla' in text and text.rstrip().endswith('live.m3u8')
    iptv.write_m3u([channel], str(out), '')
    assert '#KODIPROP:inputstream=inputstream.ffmpegdirect' in out.read_text(encoding='utf-8')


def test_drop_missing_modules_variants():
    lines = ['#KODIPROP:inputstreamaddon=inputstream.rtmp', '#KODIPROP: inputstream = INPUTSTREAM.RTMP',
             '#KODIPROP:inputstream=inputstream.adaptive']
    assert iptv.drop_missing_modules(lines, ['inputstream.rtmp']) == ['#KODIPROP:inputstream=inputstream.adaptive']
    assert iptv.drop_missing_modules(lines) == lines


def test_missing_modules_uses_installed_check(monkeypatch):
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: addon_id == 'inputstream.adaptive')
    assert iptvkodi.missing_modules() == ['inputstream.ffmpegdirect', 'inputstream.rtmp']


# --- modules compilés ---------------------------------------------------------------------------

def _elf_header(path):
    with open(path, 'rb') as handle:
        head = handle.read(52)
    assert head[:4] == b'\x7fELF'
    return head[4], struct.unpack('<H', head[18:20])[0], struct.unpack('<I', head[36:40])[0]


def test_webos_libraries_are_arm_softfp():
    """Kodi pour webOS est armv7 « softfp » : une bibliothèque « hard-float » ne s'y charge pas."""
    for addon_id in WEBOS_ADDONS:
        root = ET.parse(os.path.join(ROOT, 'webos', addon_id, 'addon.xml')).getroot()
        dll = root.find(".//extension[@library_linux]")
        assert dll is not None, addon_id
        platforms = [node.text for node in root.iter('platform')]
        assert platforms == ['linux-armv7'], (addon_id, platforms)    # jamais proposé sur Android
        path = os.path.join(ROOT, 'webos', addon_id, dll.get('library_linux'))
        elf_class, machine, flags = _elf_header(path)
        assert elf_class == 1 and machine == 40                      # 32 bits, ARM
        assert flags & 0xff000000 == 0x05000000                     # EABI 5
        assert flags & 0x400 == 0 and flags & 0x200                 # soft-float, pas hard-float


def test_repo_index_and_zips_carry_webos_modules():
    index = ET.parse(os.path.join(ROOT, 'addons.xml')).getroot()
    for addon_id in WEBOS_ADDONS:
        manifest = ET.parse(os.path.join(ROOT, 'webos', addon_id, 'addon.xml')).getroot()
        version = manifest.get('version')
        entries = [a for a in index.findall('addon') if a.get('id') == addon_id]
        assert len(entries) == 1 and entries[0].get('version') == version
        assert [p.text for p in entries[0].iter('platform')] == ['linux-armv7']
        path = os.path.join(ROOT, 'packages', addon_id, '%s-%s.zip' % (addon_id, version))
        with zipfile.ZipFile(path) as archive:
            libs = [i for i in archive.infolist() if re.search(r'\.so(\.[0-9.]+)?$', i.filename)]
            assert len(libs) == 1 and libs[0].filename.startswith(addon_id + '/')
            assert (libs[0].external_attr >> 16) & 0o777 == 0o755
            assert archive.read(libs[0]) == open(os.path.join(ROOT, 'webos', libs[0].filename), 'rb').read()
