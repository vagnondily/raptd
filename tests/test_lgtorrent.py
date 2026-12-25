# -*- coding: utf-8 -*-
"""Elementum sur TV LG : programme vérifié, bibliothèques de secours, échec.  python3 -m pytest tests"""
import hashlib
import io
import os
import stat
import struct
import sys
import zipfile

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))
import test_elementum  # noqa: E402  (modules xbmc* factices, avec xbmc.Player)
_FAKES = test_elementum
from raketa import kodi, lgtorrent, perf, player, problems  # noqa: E402

RUNTIME = os.path.join(ROOT, 'webos', 'script.module.raketa.armhf')
LIBS = os.path.join(RUNTIME, 'lib')
SETTINGS = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'settings.xml')


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


class _Monitor(object):
    def waitForAbort(self, seconds=0):
        return False

    def abortRequested(self):
        return False


def _elf(path, flags=0x5000400, loader=b'/lib/ld-linux-armhf.so.3', machine=40, done=True):
    """Petit programme ELF ARM 32 bits : en-tête, deux segments (LOAD, INTERP), chargeur."""
    phoff, phnum = 52, 2
    interp_at = phoff + 32 * phnum
    size = len(loader) + 1
    head = bytearray(52)
    head[:6] = b'\x7fELF\x01\x01'
    struct.pack_into('<HHI', head, 16, 2, machine, 1)
    struct.pack_into('<I', head, 28, phoff)
    struct.pack_into('<I', head, 36, flags)
    struct.pack_into('<HHH', head, 40, 52, 32, phnum)
    load = struct.pack('<8I', 1, 0, 0x10000, 0x10000, 200, 200, 5, 0x1000)
    interp = struct.pack('<8I', 3, interp_at, 0x10000 + interp_at, 0x10000 + interp_at, size, size, 4, 1)
    with open(path, 'wb') as handle:
        handle.write(bytes(head) + load + interp + loader + b'\0' + b'\x90' * 40)
    if done:                          # le vrai Elementum n'écrit « version » qu'une fois tout reçu
        with open(os.path.join(os.path.dirname(path), 'version'), 'w') as handle:
            handle.write('0.1.120')
    return path


# --- Chargeur du programme ----------------------------------------------------------------------

def test_loader_is_read_and_replaced_in_place(tmp_path):
    binary = _elf(str(tmp_path / 'elementum'))
    size = os.path.getsize(binary)
    assert lgtorrent.read_interp(binary) == '/lib/ld-linux-armhf.so.3'
    assert lgtorrent.hard_float(binary)
    assert lgtorrent.set_interp(binary, lgtorrent.LOCAL_LOADER)
    assert lgtorrent.read_interp(binary) == './ld-linux-armhf.so.3'
    assert os.path.getsize(binary) == size                    # rien d'autre ne bouge
    assert not lgtorrent.set_interp(binary, lgtorrent.LOCAL_LOADER)   # déjà fait
    with pytest.raises(ValueError):
        lgtorrent.set_interp(binary, './' + 'x' * 40)         # ne déborde jamais


def test_softfp_and_foreign_programs_are_recognised(tmp_path):
    soft = _elf(str(tmp_path / 'soft'), flags=0x5000200, loader=b'/lib/ld-linux.so.3')
    assert not lgtorrent.hard_float(soft)
    assert lgtorrent.read_interp(soft) == '/lib/ld-linux.so.3'
    x86 = _elf(str(tmp_path / 'x86'), machine=62)
    assert lgtorrent.read_interp(x86) == ''
    with pytest.raises(ValueError):
        lgtorrent.set_interp(x86, lgtorrent.LOCAL_LOADER)
    (tmp_path / 'text').write_text('pas un programme')
    assert lgtorrent.read_interp(str(tmp_path / 'text')) == ''
    assert lgtorrent.read_interp(str(tmp_path / 'absent')) == ''


# --- Bibliothèques de secours -------------------------------------------------------------------

def test_pinned_hashes_match_the_published_package():
    with open(os.path.join(RUNTIME, 'SHA256SUMS'), encoding='utf-8') as handle:
        sums = dict(reversed(line.split()) for line in handle if line.strip())
    assert sums == lgtorrent.RUNTIME_FILES
    for name, digest in lgtorrent.RUNTIME_FILES.items():
        with open(os.path.join(LIBS, name), 'rb') as handle:
            assert hashlib.sha256(handle.read()).hexdigest() == digest, name


def test_runtime_package_says_what_it_is():
    with open(os.path.join(RUNTIME, 'addon.xml'), encoding='utf-8') as handle:
        text = handle.read()
    assert 'id="script.module.raketa.armhf" name=' in text and 'version="%s"' % lgtorrent.RUNTIME_VERSION in text
    assert 'linux-armv7' in text and 'LGPL' in text
    for name in ('glibc.copyright', 'gcc.copyright'):
        assert os.path.isfile(os.path.join(RUNTIME, 'LICENSES', name))
    assert lgtorrent.RUNTIME_URL.endswith('/packages/script.module.raketa.armhf/'
                                          'script.module.raketa.armhf-%s.zip' % lgtorrent.RUNTIME_VERSION)


def _zip(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return data.getvalue()


def _real_files():
    files = {}
    for name in lgtorrent.RUNTIME_FILES:
        with open(os.path.join(LIBS, name), 'rb') as handle:
            files['script.module.raketa.armhf/lib/' + name] = handle.read()
    return files


def test_runtime_is_unpacked_only_with_the_right_hashes(tmp_path):
    files = _real_files()
    files['script.module.raketa.armhf/README.md'] = b'notes'           # ignoré
    folder = str(tmp_path / 'armhf')
    assert lgtorrent.unpack_runtime(_zip(files), folder)
    assert sorted(os.listdir(folder)) == sorted(lgtorrent.RUNTIME_FILES)
    assert lgtorrent.runtime_ready(folder)
    assert os.stat(os.path.join(folder, 'libc.so.6')).st_mode & stat.S_IXUSR

    bad = _real_files()
    bad['script.module.raketa.armhf/lib/libc.so.6'] = b'autre chose'
    with pytest.raises(ValueError):
        lgtorrent.unpack_runtime(_zip(bad), str(tmp_path / 'bad'))
    assert not os.path.exists(str(tmp_path / 'bad'))              # rien n'est écrit
    short = _real_files()
    short.pop('script.module.raketa.armhf/lib/libm.so.6')
    with pytest.raises(ValueError):
        lgtorrent.unpack_runtime(_zip(short), str(tmp_path / 'short'))
    outside = dict(('other/' + key.rsplit('/', 1)[-1], value) for key, value in _real_files().items())
    with pytest.raises(ValueError):                                 # pas dans lib/ : refusé
        lgtorrent.unpack_runtime(_zip(outside), str(tmp_path / 'outside'))


def test_patch_puts_the_libraries_next_to_the_program(tmp_path):
    folder = tmp_path / 'linux_armv7'
    folder.mkdir()
    binary = _elf(str(folder / 'elementum'))
    os.chmod(binary, 0o644)
    os.utime(binary, (1000, 1000))
    assert lgtorrent.patch(str(folder), source=LIBS)
    assert lgtorrent.patched(str(folder))
    assert lgtorrent.read_interp(binary) == lgtorrent.LOCAL_LOADER
    assert os.stat(binary).st_mode & stat.S_IXUSR                 # exécutable
    assert os.path.getmtime(binary) > 1000                        # Elementum recopie le dossier
    for name in lgtorrent.RUNTIME_FILES:
        assert os.stat(str(folder / name)).st_mode & stat.S_IXUSR, name
    assert not lgtorrent.patch(str(folder), source=LIBS)           # rien à refaire


def test_patch_refuses_a_softfp_program_or_wrong_libraries(tmp_path):
    soft = tmp_path / 'soft'
    soft.mkdir()
    _elf(str(soft / 'elementum'), flags=0x5000200, loader=b'/lib/ld-linux.so.3')
    with pytest.raises(ValueError):
        lgtorrent.patch(str(soft), source=LIBS)
    hard = tmp_path / 'hard'
    hard.mkdir()
    _elf(str(hard / 'elementum'))
    fake = tmp_path / 'fake'
    fake.mkdir()
    for name in lgtorrent.RUNTIME_FILES:
        (fake / name).write_bytes(b'faux')
    with pytest.raises(ValueError):
        lgtorrent.patch(str(hard), source=str(fake))
    assert lgtorrent.read_interp(str(hard / 'elementum')) == '/lib/ld-linux-armhf.so.3'
    with pytest.raises(IOError):
        lgtorrent.patch(str(tmp_path / 'absent'), source=LIBS)


# --- Quand revérifier ---------------------------------------------------------------------------

def test_when_elementum_is_checked_again():
    now = 10 ** 9
    assert lgtorrent.due({}, '0.1.120', now)                                       # jamais vérifié
    official = {'mode': 'official', 'version': '0.1.120', 'checked': now - 10 ** 7}
    assert not lgtorrent.due(official, '0.1.120', now)
    assert lgtorrent.due(official, '0.1.121', now)                                 # nouvelle version
    runtime = {'mode': 'runtime', 'version': '0.1.120', 'checked': now - 3600}
    assert not lgtorrent.due(runtime, '0.1.120', now)
    assert lgtorrent.due(dict(runtime, checked=now - lgtorrent.RECHECK), '0.1.120', now)
    failed = {'mode': 'failed', 'version': '0.1.120', 'checked': now - 10 ** 7}
    assert not lgtorrent.due(failed, '0.1.120', now)                               # pas en boucle
    assert lgtorrent.due(failed, '0.1.121', now)
    waiting = {'mode': '', 'version': '0.1.120', 'checked': now - 3600}
    assert not lgtorrent.due(waiting, '0.1.120', now)
    assert lgtorrent.due(dict(waiting, checked=now - lgtorrent.RETRY), '0.1.120', now)


# --- Vérification complète (Kodi simulé) --------------------------------------------------------

@pytest.fixture
def tv(monkeypatch, tmp_path):
    home = _Home()
    calls = []
    settings = {'elementum_fallback': '2'}
    elementum = {'platform': 'Auto', 'enabled': True}
    dirs = {lgtorrent.SOFT: tmp_path / 'bin' / lgtorrent.SOFT, lgtorrent.HARD: tmp_path / 'bin' / lgtorrent.HARD}
    for folder in dirs.values():
        folder.mkdir(parents=True)

    def jsonrpc(method, params=None):
        calls.append((method, params))
        if method == 'Addons.SetAddonEnabled':
            elementum['enabled'] = params['enabled']
        return {}

    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'webos', lambda: True)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: True)
    monkeypatch.setattr(kodi, 'jsonrpc', jsonrpc)
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor())
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: int(settings.get(key, default)))
    monkeypatch.setattr(kodi, 'set_setting', lambda key, value, secret=False: settings.__setitem__(key, value))
    monkeypatch.setattr(lgtorrent, 'T', lambda string_id: 'T%d' % string_id)
    monkeypatch.setattr(problems, 'note_fix', lambda text: calls.append(('note', text)))
    monkeypatch.setattr(lgtorrent, 'elementum_version', lambda: '0.1.120')
    monkeypatch.setattr(lgtorrent, 'bin_dir', lambda arch: str(dirs[arch]))
    monkeypatch.setattr(lgtorrent, 'get_platform', lambda: elementum['platform'])
    monkeypatch.setattr(lgtorrent, 'set_platform', lambda value: elementum.__setitem__('platform', value))
    monkeypatch.setattr(lgtorrent, '_wait', lambda test, seconds, monitor, should_stop: bool(test()))
    monkeypatch.setattr(lgtorrent, 'fetch_runtime', lambda getter=None: True)
    monkeypatch.setattr(lgtorrent, 'runtime_dir', lambda: LIBS)
    return {'home': home, 'calls': calls, 'settings': settings, 'elementum': elementum, 'dirs': dirs}


def test_official_softfp_build_works(tv, monkeypatch):
    _elf(str(tv['dirs'][lgtorrent.SOFT] / 'elementum'), flags=0x5000200, loader=b'/lib/ld-linux.so.3')
    monkeypatch.setattr(lgtorrent, '_answers', lambda: True)
    assert lgtorrent.check() == 'official'
    assert tv['home'].getProperty(lgtorrent.PROP) == 'ok' and lgtorrent.torrents_ok()
    assert tv['settings']['elementum_fallback'] == '0'        # « si vStream ne trouve rien » : auto
    assert lgtorrent.load()['mode'] == 'official'
    assert ('note', 'T33473') in tv['calls']
    assert not tv['home'].getProperty(lgtorrent.BUSY)
    tv['settings']['elementum_fallback'] = '2'                 # choix de l'utilisateur ensuite
    lgtorrent.check(force=True)
    assert tv['settings']['elementum_fallback'] == '2'         # plus jamais changé


def test_backup_libraries_when_softfp_does_not_start(tv, monkeypatch):
    _elf(str(tv['dirs'][lgtorrent.SOFT] / 'elementum'), flags=0x5000200, loader=b'/lib/ld-linux.so.3')
    hard = str(tv['dirs'][lgtorrent.HARD] / 'elementum')

    def restart(monitor):                      # Elementum télécharge son programme linux_armv7
        if tv['elementum']['platform'] == lgtorrent.HARD and not os.path.exists(hard):
            _elf(hard)
    monkeypatch.setattr(lgtorrent, '_restart', restart)
    monkeypatch.setattr(lgtorrent, '_answers', lambda: lgtorrent.patched(str(tv['dirs'][lgtorrent.HARD])))
    assert lgtorrent.check() == 'runtime'
    assert tv['elementum']['platform'] == lgtorrent.HARD
    assert lgtorrent.read_interp(hard) == lgtorrent.LOCAL_LOADER
    assert lgtorrent.torrents_ok() and ('note', 'T33474') in tv['calls']


def test_nothing_works_hides_torrents_and_turns_elementum_off(tv, monkeypatch):
    _elf(str(tv['dirs'][lgtorrent.SOFT] / 'elementum'), flags=0x5000200, loader=b'/lib/ld-linux.so.3')
    hard = str(tv['dirs'][lgtorrent.HARD] / 'elementum')
    monkeypatch.setattr(lgtorrent, '_restart', lambda monitor: os.path.exists(hard) or _elf(hard))
    monkeypatch.setattr(lgtorrent, '_answers', lambda: False)
    assert lgtorrent.check() == 'failed'
    assert tv['elementum']['platform'] == 'Auto'               # rendu tel qu'il était
    assert not tv['elementum']['enabled']                      # ne tourne pas pour rien
    assert tv['home'].getProperty(lgtorrent.PROP) == '' and not lgtorrent.torrents_ok()
    assert tv['settings']['elementum_fallback'] == '2'
    assert ('note', 'T33475') in tv['calls']
    assert not lgtorrent.due(lgtorrent.load(), '0.1.120')      # pas de nouvel essai en boucle
    # « Elementum sur la TV » : nouvel essai à la demande, Elementum rallumé d'abord
    monkeypatch.setattr(lgtorrent, '_answers', lambda: tv['elementum']['enabled'])
    assert lgtorrent.check(force=True) == 'official'


def test_program_not_downloaded_yet_is_retried_later(tv, monkeypatch):
    monkeypatch.setattr(lgtorrent, '_answers', lambda: False)
    assert lgtorrent.check() == ''
    state = lgtorrent.load()
    assert state['mode'] == '' and state['reason'] == 'download'
    assert tv['elementum']['platform'] == 'Auto' and tv['elementum']['enabled']


def test_a_check_in_progress_is_not_started_twice(tv, monkeypatch):
    tv['home'].setProperty(lgtorrent.BUSY, str(int(__import__('time').time())))
    monkeypatch.setattr(lgtorrent, '_answers', lambda: True)
    assert lgtorrent.check() == ''
    assert lgtorrent.load() == {}


def test_unreadable_elementum_version_concludes_nothing(tv, monkeypatch):
    monkeypatch.setattr(lgtorrent, 'elementum_version', lambda: '')   # éteint et illisible
    monkeypatch.setattr(lgtorrent, '_answers', lambda: False)
    assert lgtorrent.check() == ''
    assert lgtorrent.load() == {}
    assert not lgtorrent.maintain(lambda: False)


def test_service_check_only_when_due_and_idle(tv, monkeypatch):
    started = []

    class _Thread(object):
        def __init__(self, target=None, kwargs=None):
            self.daemon = False

        def start(self):
            started.append(1)
    monkeypatch.setattr(lgtorrent.threading, 'Thread', _Thread)
    assert not lgtorrent.maintain(lambda: True)                # vidéo ou recherche en cours
    assert lgtorrent.maintain(lambda: False) and started == [1]
    lgtorrent.save({'mode': 'official', 'version': '0.1.120', 'checked': 1})
    assert not lgtorrent.maintain(lambda: False) and started == [1]
    assert tv['home'].getProperty(lgtorrent.PROP) == 'ok'


# --- Ailleurs dans Raketa -----------------------------------------------------------------------

def test_torrents_untouched_outside_lg(monkeypatch):
    monkeypatch.setattr(kodi, 'webos', lambda: False)
    assert lgtorrent.torrents_ok()
    assert not lgtorrent.maintain(lambda: False)


def test_elementum_is_never_woken_on_a_tv_where_it_does_not_work(tv, monkeypatch):
    monkeypatch.setattr(perf, 'elementum_on_demand', lambda: False)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon_id: False)
    assert not perf.elementum_wake(wait=1)
    assert not perf.elementum_keep_awake()
    assert not [c for c in tv['calls'] if c[0] == 'Addons.SetAddonEnabled']
    assert player.elementum_url({'type': 'movie', 'title': 'X', 'tmdb': '1'}) is None


def test_elementum_is_not_put_to_sleep_during_its_check(tv, monkeypatch):
    monkeypatch.setattr(perf, 'elementum_on_demand', lambda: True)
    monkeypatch.setattr(kodi, 'playing', lambda: False)
    tv['home'].setProperty(lgtorrent.BUSY, '1')
    assert not perf.elementum_sleep_if_idle(force=True)


def test_torrent_settings_appear_on_lg_once_elementum_works():
    with open(SETTINGS, encoding='utf-8') as handle:
        text = handle.read()
    wanted = 'visible="!System.Platform.WebOS | String.IsEqual(Window(Home).Property(raketa.lg.torrents),ok)"'
    assert text.count(wanted) == 6
    assert 'visible="!System.Platform.WebOS"' not in text
    line = [l for l in text.splitlines() if 'a=lgtorrent)' in l][0]
    assert 'label="33476"' in line and 'visible="System.Platform.WebOS"' in line


def test_my_list_tile_waits_for_elementum_to_work_on_lg(tv, monkeypatch):
    """« Ma liste » passe par Elementum : pas de tuile sur la TV tant qu'Elementum n'y est pas vérifié."""
    from raketa import service

    def no_cond(condition):
        raise RuntimeError('réglages d\'Elementum illisibles')

    monkeypatch.setattr(service.xbmc, 'getCondVisibility', no_cond)
    monkeypatch.setattr(service, '_elementum_trakt_in_file', lambda: True)   # compte Trakt relié
    service._publish_trakt()
    assert not tv['home'].getProperty('raketa.trakt.elementum')
    tv['home'].setProperty(lgtorrent.PROP, 'ok')
    service._publish_trakt()
    assert tv['home'].getProperty('raketa.trakt.elementum') == '1'


def test_a_slow_download_is_not_a_program_that_does_not_start(tv, monkeypatch):
    # 45 Mo sur une connexion lente : le fichier existe dès les premiers octets.
    restarts = []
    _elf(str(tv['dirs'][lgtorrent.SOFT] / 'elementum'), flags=0x5000200, loader=b'/lib/ld-linux.so.3', done=False)
    monkeypatch.setattr(lgtorrent, '_answers', lambda: False)
    monkeypatch.setattr(lgtorrent, '_restart', lambda monitor: restarts.append(1))
    assert lgtorrent.check() == '' and restarts == []             # téléchargement pas coupé
    state = lgtorrent.load()
    assert state['reason'] == 'download' and tv['elementum']['enabled'] and tv['elementum']['platform'] == 'Auto'
    assert not [c for c in tv['calls'] if c == ('note', 'T33475')]


def test_a_slow_backup_download_goes_on_later(tv, monkeypatch):
    _elf(str(tv['dirs'][lgtorrent.SOFT] / 'elementum'), flags=0x5000200, loader=b'/lib/ld-linux.so.3')
    hard = str(tv['dirs'][lgtorrent.HARD] / 'elementum')
    monkeypatch.setattr(lgtorrent, '_answers', lambda: False)
    monkeypatch.setattr(lgtorrent, '_restart', lambda monitor: os.path.exists(hard) or _elf(hard, done=False))
    assert lgtorrent.check() == ''
    assert tv['elementum'] == {'platform': lgtorrent.HARD, 'enabled': True}


def test_a_verdict_given_before_is_looked_at_once_more():
    old = {'mode': 'failed', 'version': '0.1.120', 'reason': 'start', 'checked': 1}
    assert lgtorrent.due(old, '0.1.120', 10 ** 9)
    assert not lgtorrent.due(dict(old, again=True), '0.1.120', 10 ** 9)
    assert not lgtorrent.due(dict(old, reason='runtime'), '0.1.120', 10 ** 9)
