# -*- coding: utf-8 -*-
"""2.25 : téléchargements (place sur la box, son à part, pages web, reprise, dossier changé) et boutons des réglages."""
import errno
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
from test_lists_downloads_224 import _found, _Monitor, _queue, _state, box  # noqa: E402,F401

from raketa import downloads, kodi, perf, player, router  # noqa: E402

FIXTURES = (home, settings, box)
KB = 1024
HLS = 'application/vnd.apple.mpegurl'
MP4 = b'\0\0\0\x20ftypisom'


def _film(size):
    return MP4 + b'\0' * (size - len(MP4))


class _Answer(object):
    """Réponse d'un hébergeur ; at_end : ce qui se passe à la fin de ce qu'il envoie."""
    def __init__(self, body, kind='video/mp4', start=0, length=True, at_end=None):
        self.body, self.pos, self.at_end = body, start, at_end
        self.status, self.headers = 206 if start else 200, {'Content-Type': kind}
        if length:
            self.headers['Content-Length'] = str(len(body) - start)

    def read(self, size=-1):
        data = self.body[self.pos:self.pos + size if size >= 0 else None]
        self.pos += len(data)
        if not data and self.at_end:
            self.at_end()
        return data

    def geturl(self):
        return 'http://h/x/index.m3u8'

    def close(self):
        pass


@pytest.fixture
def web(monkeypatch):
    """Les hébergeurs : nom -> réponse (ou fonction du début demandé). asked : ce qui a été demandé."""
    pages, asked = {}, []

    def fetch(url, headers, start=0, timeout=20):
        name = url.rsplit('/', 1)[1]
        asked.append(name)
        answer = pages[name]
        return answer(start) if callable(answer) else _Answer(answer[0], answer[1], start)
    monkeypatch.setattr(downloads, '_open', fetch)
    monkeypatch.setattr(downloads, 'CHUNK', 10 * KB)
    monkeypatch.setattr(player, '_offline', lambda: False)
    return types.SimpleNamespace(pages=pages, asked=asked)


def _stream(web, name, pieces):
    """Un flux de len(pieces) morceaux."""
    web.pages[name] = (('#EXTM3U\n' + ''.join('#EXTINF:6,\n%s-%d.ts\n' % (name, i) for i in range(len(pieces)))
                        + '#EXT-X-ENDLIST\n').encode(), HLS)
    for index, size in enumerate(pieces):
        web.pages['%s-%d.ts' % (name, index)] = (b'G' * size, 'video/mp2t')


class _Disk(object):
    """Un disque de size octets (1 Mo du vrai = 1 Ko ici) : place libre d'après les fichiers du dossier, et
    « No space left on device » quand il est plein."""
    def __init__(self, monkeypatch, root, size):
        self.root, self.size, self.real_open = str(root), size, open
        for name, value in (('MIN_FREE', 800), ('SPARE', 100), ('BLIND_SPARE', 300), ('FULL_BOX', 50),
                            ('LOOK_EVERY', 16), ('SMALLEST_FILM', 5), ('SMALLEST', 1)):
            monkeypatch.setattr(downloads, name, value * KB, raising=False)
        monkeypatch.setattr(downloads, 'free_space', self.free)
        monkeypatch.setattr(downloads, 'open', self.open, raising=False)

    def free(self, _path=None):
        used = sum(os.path.getsize(os.path.join(where, name)) for where, _, names in os.walk(self.root)
                   for name in names if name != 'downloads.json')
        return max(0, self.size - used)

    def open(self, path, mode='r', *args, **kwargs):
        handle, disk = self.real_open(path, mode, *args, **kwargs), self
        if mode == 'r':
            return handle

        class Full(object):
            def __enter__(self):
                return self

            def __exit__(self, *_):
                handle.close()

            def __getattr__(self, name):
                return getattr(handle, name)

            def write(self, data):
                handle.flush()
                if len(data) > disk.free():
                    raise OSError(errno.ENOSPC, 'No space left on device')
                handle.write(data)
                handle.flush()
        return Full()


def _parts():
    return sorted(name for name in os.listdir(os.path.join(kodi.PROFILE, 'downloads')) if name.endswith('.part'))


def _go(key='m1'):
    downloads.Worker(_Monitor()).download(downloads.store().get(key))


def _entry(key='m1'):
    return downloads.store().get(key)


# --- Un flux ne remplit plus la box ----------------------------------------------------------------------

def test_a_stream_too_big_for_the_box_is_refused_early(box, web, monkeypatch):
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    _stream(web, 'a.mp4', [10 * KB] * 300)                      # 3 Go pour 1 Go libre
    _found(monkeypatch, 'a')
    _queue()
    _go()
    assert _state() == downloads.PAUSED and _entry()['error'] == '33064' and box.notes == ['33064']
    assert len([name for name in web.asked if name.endswith('.ts')]) <= 20
    assert disk.free() >= 700 * KB and _parts() == ['Dune.ts.part']     # le début reste, pour une reprise


def test_a_stream_that_fits_is_kept_even_with_a_heavy_start(box, web, monkeypatch):
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    _stream(web, 'a.mp4', [10 * KB] * 10 + [7 * KB] * 90)       # 730 Ko ; deviné au début : 1000
    _found(monkeypatch, 'a')
    _queue()
    _go()
    assert _state() == downloads.DONE and _entry()['size'] == 730 * KB and disk.free() == 270 * KB


def test_a_file_of_unknown_size_stops_before_the_box_is_full(box, web, monkeypatch):
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    web.pages['a.mp4'] = lambda start: _Answer(_film(3000 * KB), start=start, length=False)
    _found(monkeypatch, 'a')
    _queue()
    _go()
    assert _state() == downloads.PAUSED and box.notes == ['33064']
    assert 250 * KB <= disk.free() <= 300 * KB


def test_the_downloads_thread_survives_a_full_disk(box, web, monkeypatch):
    """Disque rempli jusqu'au dernier octet (par autre chose) : l'erreur d'écriture de la liste tuait le fil."""
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    _stream(web, 'a.mp4', [10 * KB] * 40)
    _found(monkeypatch, 'a')
    _queue()
    piece = web.pages['a.mp4-8.ts']

    def filled(_start):
        (box.path / 'autre').write_bytes(b'x' * disk.free())
        return _Answer(*piece)
    web.pages['a.mp4-8.ts'] = filled
    monkeypatch.setattr(downloads.Fetcher, '_room_for', staticmethod(lambda *a: None), raising=False)
    downloads.Worker(_Monitor(rounds=1)).run()
    assert box.notes == ['33064'] and _state() == downloads.PAUSED
    assert _parts() == [] and disk.free() >= 80 * KB            # le morceau a rendu la place
    assert not [name for name in os.listdir(str(box.path)) if name.endswith('.tmp')]


def test_a_box_filled_by_something_else_is_told_once(box, web, monkeypatch):
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    _queue()
    (box.path / 'autre').write_bytes(b'x' * 1000 * KB)
    downloads.Worker(_Monitor(rounds=3)).run()                  # la liste ne peut pas être écrite
    assert box.notes == ['33064'] and disk.free() == 0


def test_a_download_can_be_removed_from_a_full_box(box, web, monkeypatch):
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    _queue()
    path = os.path.join(downloads.folder(), 'Dune.ts')
    downloads.store().update('m1', state=downloads.RUNNING, file=path)
    with open(path + '.part', 'wb') as handle:
        handle.write(b'x' * 1000 * KB)
    assert disk.free() == 0
    downloads.remove('m1', ask=False)
    assert _parts() == [] and downloads.store().all() == []


# --- Le son dans un fichier à part ------------------------------------------------------------------------

BASE = 'http://h/x/master.m3u8'
SOUND = '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="%s",NAME="fr",LANGUAGE="fr"%s'


def _master(*lines):
    return '\n'.join(('#EXTM3U',) + lines)


def _variant(height, uri, extra=''):
    size = ',RESOLUTION=%dx%d' % (height * 16 // 9, height) if height else ''
    return '#EXT-X-STREAM-INF:BANDWIDTH=%d%s%s\n%s' % (1000 * (height or 64), size, extra, uri)


def test_the_variant_with_its_own_sound_is_preferred():
    text = _master(SOUND % ('apart', ',URI="fr.m3u8"'), SOUND % ('in', ''), SOUND % ('in', ',URI="vo.m3u8"'),
                   _variant(720, 'mute.m3u8', ',AUDIO="apart"'), _variant(480, 'full.m3u8', ',AUDIO="in"'))
    assert downloads.pick_variant(text, BASE, 1080) == 'http://h/x/full.m3u8'
    text = _master(SOUND % ('apart', ',URI="fr.m3u8"'), _variant(720, 'mute.m3u8', ',AUDIO="apart"'),
                   _variant(480, 'plain.m3u8'))
    assert downloads.pick_variant(text, BASE, 1080) == 'http://h/x/plain.m3u8'


def test_a_sound_only_variant_is_never_the_film():
    text = _master(_variant(0, 'sound.m3u8', ',CODECS="mp4a.40.2"'), _variant(1080, 'film.m3u8'))
    assert downloads.pick_variant(text, BASE, 720) == 'http://h/x/film.m3u8'
    text = _master(_variant(0, 'a.m3u8'))                        # taille jamais dite : comme avant
    assert downloads.pick_variant(text, BASE, 720) == 'http://h/x/a.m3u8'


def test_a_silent_film_is_never_saved(box, web, monkeypatch):
    master = _master(SOUND % ('a', ',URI="fr.m3u8"'), _variant(0, 'fr.m3u8', ',AUDIO="a"'),
                     _variant(720, 'v.m3u8', ',AUDIO="a",SUBTITLES="s"'))
    web.pages['multi.mp4'] = (master.encode(), HLS)
    _stream(web, 'v.m3u8', [10 * KB] * 5)
    web.pages['next.mp4'] = (_film(50 * KB), 'video/mp4')
    _found(monkeypatch, 'multi', 'next')
    _queue()
    _go()
    assert _state() == downloads.DONE and _entry()['file'].endswith('.mp4') and _entry()['size'] == 50 * KB
    # Que des sources comme ça : la liste dit pourquoi, et ces liens (qui se lisent) sont gardés.
    monkeypatch.setattr(player, 'source_cache', lambda: pytest.fail('liens jetés'))
    _found(monkeypatch, 'multi')
    _queue('m2')
    _go('m2')
    assert _state('m2') == downloads.FAILED and _entry('m2')['error'] == '33542'


# --- Une page web n'est pas un film ------------------------------------------------------------------------

PAGE = (b'<!DOCTYPE html><html><body>File Not Found</body></html>', 'text/html')


@pytest.mark.parametrize('answer', [
    PAGE, (b'\xef\xbb\xbf\r\n<html>' + b' ' * 9000, 'video/mp4'), (b'', 'video/mp4'),
    (b'{"error": "expired"}', 'application/octet-stream'), (b'File Not Found', 'text/plain'),
    (b'<?xml version="1.0"?><MPD></MPD>', 'application/dash+xml'), (b'\x89PNG\r\n\x1a\n' + b'\0' * 9000, 'image/png'),
    (b'Gone', 'video/mp4')])
def test_a_page_is_not_a_film(box, web, monkeypatch, answer):
    monkeypatch.setattr(downloads, 'SMALLEST_FILM', 5 * KB, raising=False)
    kept = []
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(put=lambda *a: kept.append(a)))
    web.pages['dead.mp4'], web.pages['good.mp4'] = answer, (_film(60 * KB), 'video/mp4')
    _found(monkeypatch, 'dead', 'good')
    _queue()
    _go()
    assert _state() == downloads.DONE and _entry()['size'] == 60 * KB and box.notes == ['33066']
    _found(monkeypatch, 'dead')
    _queue('m2', 'Alien')
    _go('m2')
    assert _state('m2') == downloads.FAILED and _entry('m2')['error'] == '33543'
    assert kept == [('m2', {'ranked': []})]                      # « Réessayer » cherchera d'autres liens
    assert not [name for name in os.listdir(downloads.folder()) if name.startswith('Alien')]


def test_a_real_film_under_a_wrong_type_is_accepted():
    assert not downloads.not_video('text/plain', MP4)
    assert not downloads.not_video('text/html; charset=utf-8', b'\x1aE\xdf\xa3' + b'\0' * 100)
    assert not downloads.not_video('text/plain', (b'G' + b'\0' * 187) * 3)
    assert not downloads.not_video('application/octet-stream', b'\0\0\x01\xba')      # type inconnu : comme avant
    assert not downloads.not_video('', b'<' + b'\0' * 100)                          # hasard : pas une page


def test_an_address_that_only_works_once_never_puts_a_page_in_the_film(box, web, monkeypatch):
    answers = [(_film(60 * KB), 'video/mp4'), PAGE]
    web.pages['once.mp4'] = lambda start: _Answer(*answers.pop(0))
    web.pages['good.mp4'] = (_film(70 * KB), 'video/mp4')
    _found(monkeypatch, 'once', 'good')
    _queue()
    _go()
    assert _state() == downloads.DONE and _entry()['size'] == 70 * KB


def test_a_page_during_a_resume_keeps_what_is_already_there(box, web, monkeypatch):
    film = _film(60 * KB)

    def cut():
        raise OSError(errno.ECONNRESET, 'coupure')
    answers = [lambda s: _Answer(film), lambda s: _Answer(film[:30 * KB], at_end=cut), lambda s: _Answer(*PAGE),
               lambda s: _Answer(film), lambda s: _Answer(film, start=s)]
    web.pages['a.mp4'] = lambda start: answers.pop(0)(start)
    web.pages['b.mp4'] = (_film(70 * KB), 'video/mp4')
    _found(monkeypatch, 'a', 'b')
    _queue()
    for state in (downloads.QUEUED, downloads.QUEUED, downloads.DONE):
        _go()
        assert _state() == state
    with open(_entry()['file'], 'rb') as handle:
        assert handle.read() == film
    assert 'b.mp4' not in web.asked


def test_a_page_already_saved_as_a_film_is_ignored(box, monkeypatch):
    monkeypatch.setattr(downloads, 'SMALLEST_FILM', 5 * KB, raising=False)
    monkeypatch.setattr(downloads, 'SMALLEST', KB, raising=False)
    path = box.path / 'Dune.mp4'
    for kind, size, played in (('movie', 5 * KB, True), ('episode', KB, True), ('movie', 109, False),
                               ('episode', 109, False)):
        path.write_bytes(b'x' * size)
        downloads.store().remove('m1')
        downloads.store().add({'key': 'm1', 'kind': kind, 'state': downloads.DONE, 'file': str(path)})
        assert downloads.local_file('m1') == (str(path) if played else '')
    path.unlink()
    assert downloads.local_file('m1') == '' and downloads.local_file('') == ''


# --- Reprendre quand la suite tient ------------------------------------------------------------------------

@pytest.mark.parametrize('stream', [False, True])
def test_a_download_resumes_when_the_rest_fits(box, web, monkeypatch, stream):
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    if stream:
        _stream(web, 'a.mp4', [10 * KB] * 70)
    else:
        web.pages['a.mp4'] = (_film(700 * KB), 'video/mp4')
    _found(monkeypatch, 'a')
    _queue()
    real = downloads.Fetcher._progress

    def video_starts(self, force=False, **fields):
        box.playing = fields.get('got', 0) == (40 if stream else 400 * KB) and not done
        return real(self, force, **fields)
    done = []
    monkeypatch.setattr(downloads.Fetcher, '_progress', video_starts)
    _go()
    assert _state() == downloads.QUEUED and disk.free() == 600 * KB
    done.append(1)
    box.playing = False
    _go()
    assert _state() == downloads.DONE and box.notes == ['33066'] and disk.free() == 300 * KB


def test_a_resume_that_does_not_fit_and_a_new_title_are_still_refused(box, web, monkeypatch):
    disk = _Disk(monkeypatch, box.path, 1000 * KB)
    web.pages['a.mp4'] = (_film(900 * KB), 'video/mp4')
    _found(monkeypatch, 'a')
    _queue()
    with open(os.path.join(downloads.folder(), 'Dune.mp4.part'), 'wb') as handle:
        handle.write(_film(600 * KB))
    downloads.store().update('m1', part_source='http://h/a.mp4', got=600 * KB)
    _go()                                                       # il manque 300, il reste 400 : ça tient
    assert _state() == downloads.DONE and disk.free() == 100 * KB
    _queue('m2', 'Alien')
    _go('m2')
    assert _state('m2') == downloads.PAUSED and 'Alien.mp4.part' not in _parts()
    os.remove(_entry()['file'])
    (box.path / 'autre').write_bytes(b'x' * 300 * KB)           # 700 libres : pas assez pour un nouveau titre
    downloads.store().update('m2', state=downloads.QUEUED)
    _go('m2')
    assert _state('m2') == downloads.PAUSED
    assert len([name for name in web.asked if name == 'a.mp4']) == 2


# --- Dossier changé dans Réglages --------------------------------------------------------------------------

def _half(box, web, monkeypatch, where):
    """Un film commencé dans le dossier where (30 Ko sur 60), et la même source toujours là."""
    where.mkdir(exist_ok=True)
    (where / 'Dune.mp4.part').write_bytes(_film(30 * KB))
    web.pages['a.mp4'] = (_film(60 * KB), 'video/mp4')
    _found(monkeypatch, 'a')
    _queue()
    downloads.store().update('m1', file=str(where / 'Dune.mp4'), part_source='http://h/a.mp4', got=30 * KB,
                             total=60 * KB, mode='file')


def test_the_part_left_in_the_box_goes_away_with_the_usb_drive(box, web, monkeypatch):
    inside, drive = box.path / 'downloads', box.path / 'usb'
    _half(box, web, monkeypatch, inside)
    (inside / 'Dune.mkv').write_bytes(b'x')                     # un film fini n'est jamais touché
    drive.mkdir()
    box.settings['dl_folder'] = str(drive) + '/'
    _go()
    assert _state() == downloads.DONE and (drive / 'Dune.mp4').stat().st_size == 60 * KB
    assert os.listdir(str(inside)) == ['Dune.mkv']


def test_the_part_on_an_unplugged_drive_is_erased_when_it_comes_back(box, web, monkeypatch):
    drive, away = box.path / 'usb', box.path / 'ailleurs'
    _half(box, web, monkeypatch, drive)
    drive.rename(away)
    _go()                                                       # le film est repris dans la box
    assert _state() == downloads.DONE and _entry()['file'].startswith(str(box.path / 'downloads'))
    away.rename(drive)
    downloads.remove('m1', ask=False)
    assert os.listdir(str(drive)) == [] and os.listdir(str(box.path / 'downloads')) == []


def test_a_drive_that_changes_its_name_still_resumes(box, web, monkeypatch):
    """Même clé, autre chemin (TV LG : /tmp/usb/sda1, puis sdb1) : son morceau reprend."""
    drive, again = box.path / 'sda1', box.path / 'sdb1'
    _half(box, web, monkeypatch, drive)
    drive.rename(again)
    box.settings['dl_folder'] = str(again)
    starts = []
    web.pages['a.mp4'] = lambda start: starts.append(start) or _Answer(_film(60 * KB), start=start)
    _go()
    assert _state() == downloads.DONE and starts == [0, 30 * KB]


def test_cleaning_the_box_removes_only_forgotten_parts(box, monkeypatch):
    inside = box.path / 'downloads'
    inside.mkdir()
    for name in ('Dune.mp4.part', 'Alien.ts.part', 'Vieux (2001) [7].mkv.part', 'Vieux (2001) [7].mkv'):
        (inside / name).write_bytes(b'x' * 100)
    monkeypatch.setattr(perf, '_remove_old_files', lambda *a, **k: 0)
    from raketa import recover
    monkeypatch.setattr(recover, 'clear_temp', lambda *a, **k: 0)
    monkeypatch.setattr(recover, 'clear_bad_json', lambda *a: (0, 0))
    monkeypatch.setattr(kodi, 'set_setting', lambda *a: None)
    store = box.path / 'downloads.json'
    store.write_text('[{"key": ')                              # liste illisible : rien n'est effacé
    perf.clean_storage()
    assert len(os.listdir(str(inside))) == 4
    store.write_text(json.dumps([{'key': 'm1', 'title': 'Dune', 'kind': 'movie', 'state': downloads.PAUSED},
                                 {'key': 'm2', 'title': 'Alien', 'kind': 'movie', 'state': downloads.DONE,
                                  'file': '/usb/Alien.ts'}]))
    assert perf.clean_storage() == 200 / 1048576.0
    assert sorted(os.listdir(str(inside))) == ['Dune.mp4.part', 'Vieux (2001) [7].mkv']


# --- Boutons des réglages ------------------------------------------------------------------------------------

@pytest.mark.parametrize('action, name', [('language', 'choose_language'), ('setup', 'setup'), ('repair', 'repair')])
def test_buttons_that_reload_the_skin_keep_the_settings_first(monkeypatch, home, settings, action, name):
    from raketa import setup
    opened, calls = [True], []
    monkeypatch.setattr(kodi, 'settings_window_open', lambda: opened[0])

    def builtin(command, *_):
        calls.append(command)
        opened[0] = False
    monkeypatch.setattr(router.xbmc, 'executebuiltin', builtin, raising=False)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s: False))
    monkeypatch.setattr(kodi, 'reload_settings', lambda: None)
    monkeypatch.setattr(setup, name, lambda **k: calls.append((name, opened[0])))
    router._run(['plugin://x/', '-1', '?a=' + action], -1, {'a': action})
    assert calls == ['SendClick(addonsettings,28)', (name, False)]
    del calls[:]
    router._run(['plugin://x/', '-1', '?a=' + action], -1, {'a': action})       # ailleurs que dans les réglages
    assert calls == [(name, False)]
