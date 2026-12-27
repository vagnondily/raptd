# -*- coding: utf-8 -*-
"""La box refuse un instant d'ouvrir un fichier (trop de fichiers ouverts, stockage qui cale), ou elle est pleine :
rien de ce que l'utilisateur a rangé ne doit disparaître (analyse de la 2.25.3)."""
import builtins
import errno
import importlib
import json
import os
import sys
import time
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(__file__))
importlib.import_module('test_french_and_rows_222')        # (faux modules Kodi)

from raketa import downloads, iptv, lists, profiles, recover, store, sync, tvfav, tvtools, updater  # noqa: E402

_open = builtins.open


@pytest.fixture
def refuse(monkeypatch):
    """refuse(chemin, fois, code) : les prochaines lectures de ce fichier sont refusées."""
    left = {}

    def fake(path, mode='r', *args, **kwargs):
        name = str(path)
        if left.get(name, (0, 0))[0] and 'r' in mode and '+' not in mode:
            left[name] = (left[name][0] - 1, left[name][1])
            raise OSError(left[name][1], 'refusé', name)
        return _open(path, mode, *args, **kwargs)
    monkeypatch.setattr(builtins, 'open', fake)
    monkeypatch.setattr(store.time, 'sleep', lambda s: None)
    monkeypatch.setattr(store, '_REFUSED', {})
    return lambda path, times, code=errno.EMFILE: left.__setitem__(str(path), (times, code))


def _film(n):
    return {'key': 'film%d' % n, 'kind': 'movie', 'title': 'Film %d' % n, 'url': 'plugin://x/?a=page&id=%d' % n}


def _downloads(path):
    box = downloads.Store(path)
    for n in range(3):
        box.add(dict(_film(n), state='done'))
    return box, lambda: [e['key'] for e in box.all()], [
        lambda: box.add(_film(9)), lambda: box.update('film0', got=5), lambda: box.carry_on('film0', got=5),
        lambda: box.remove('film0')]


def _favourites(path):
    box = tvfav.Favourites(path)
    for n in range(3):
        box.toggle('Chaine %d' % n)
    return box, box.names, [lambda: box.toggle('Autre'), lambda: box.toggle('Chaine 0'),
                            lambda: box.choose([('Autre', '')], [0])]


def _lists(path):
    box = lists.Lists(path)
    for n in range(3):
        box.add('Ma liste', _film(n))
    box.create('Enfants')
    return box, lambda: (box.names(), [e['key'] for e in box.items('Ma liste')]), [
        lambda: box.add('Ma liste', _film(9)), lambda: box.create('Autre'), lambda: box.rename('Enfants', 'Petits'),
        lambda: box.delete('Enfants'), lambda: box.remove('Ma liste', 'film0'), lambda: box.move_top('Ma liste', 'film2'),
        lambda: box.replace('Enfants', [_film(8)]), lambda: box.played('film0')]


def _profiles(path):
    box = profiles.Profiles(path)
    papa = box.add('Papa')
    box.add('Léa', kids=True)
    box.update('main', pin='x')
    return box, lambda: [(p['name'], p['pin']) for p in box.all()], [
        lambda: box.add('Tom'), lambda: box.update('main', color=2), lambda: box.remove(papa['id'])]


@pytest.mark.parametrize('make', [_downloads, _favourites, _lists, _profiles])
def test_nothing_is_lost_when_the_file_is_refused(make, tmp_path, refuse):
    path = str(tmp_path / 'data.json')
    _box, content, changes = make(path)
    before, raw = content(), _open(path, encoding='utf-8').read()
    for change in changes:
        refuse(path, 3)                                    # refusé pour de bon : rien n'est réécrit
        with pytest.raises(OSError):
            change()
        refuse(path, 0)
        assert content() == before and _open(path, encoding='utf-8').read() == raw


@pytest.mark.parametrize('make, change, expected', [
    (_downloads, 0, ['film0', 'film1', 'film2', 'film9']),
    (_favourites, 0, ['Chaine 0', 'Chaine 1', 'Chaine 2', 'Autre']),
    (_lists, 0, (['Ma liste', 'Enfants'], ['film0', 'film1', 'film2', 'film9'])),
    (_profiles, 0, [('Moi', 'x'), ('Papa', ''), ('Léa', ''), ('Tom', '')])])
def test_a_short_refusal_is_not_even_noticed(make, change, expected, tmp_path, refuse):
    path = str(tmp_path / 'data.json')
    _box, content, changes = make(path)
    refuse(path, 2)
    changes[change]()
    refuse(path, 0)
    assert content() == expected


def test_a_list_can_be_changed_again_after_an_error(tmp_path, refuse):
    box = lists.Lists(str(tmp_path / 'lists.json'))
    refuse(box.path, 3)
    with pytest.raises(OSError):
        box.create('Une')
    refuse(box.path, 0)
    assert box.create('Une') and box.names() == ['Une'] and box.strict is False


def test_tv_choices_are_read_strictly_before_a_change(tmp_path, refuse):
    box = tvtools.Choices(str(tmp_path / 'tv_choices.json'))
    box.save({'hidden': ['W9'], 'countries': ['fr']})
    refuse(box.path, 3)
    with pytest.raises(OSError):
        box.load(strict=True)
    refuse(box.path, 3)
    assert box.load() == {'hidden': [], 'countries': []}
    refuse(box.path, 2)
    assert box.load() == {'hidden': ['W9'], 'countries': ['fr']}


def test_the_whole_tv_list_is_not_replaced_when_it_cannot_be_read(tmp_path, monkeypatch, refuse):
    from raketa import iptvkodi
    full, shown = str(tmp_path / 'raketa-all.m3u'), str(tmp_path / 'raketa.m3u')
    block = '#EXTINF:-1,%s\nhttp://a/%s\n'
    iptv.write_text(full, '#EXTM3U\n' + block % ('A', 1) + block % ('B', 2))
    iptv.write_text(shown, '#EXTM3U\n' + block % ('A', 1))
    monkeypatch.setattr(tvtools, 'all_path', lambda: full)
    monkeypatch.setattr(iptvkodi, '_paths', lambda: (shown, '', ''))
    monkeypatch.setattr(tvtools, '_kodi', lambda: (None, None, iptvkodi, None))
    monkeypatch.setattr(iptvkodi.time, 'sleep', lambda s: None)
    refuse(full, 3)
    assert tvtools._all_text() == ''
    refuse(full, 0)
    assert len(iptv.parse_m3u(_open(full, encoding='utf-8').read())) == 2
    refuse(full, 1)
    assert len(iptv.parse_m3u(tvtools._all_text())) == 2
    os.remove(full)                                         # version d'avant 2.7 : la liste de la TV la remplace
    assert len(iptv.parse_m3u(tvtools._all_text())) == 1 and os.path.exists(full)


def test_the_cleaning_after_a_crash_keeps_a_file_it_cannot_open(tmp_path, refuse):
    good, bad = tmp_path / 'resume.json', tmp_path / 'broken.json'
    good.write_text('{"a": {}}')
    bad.write_text('{"a": ')
    old = time.time() - 3600
    for path in (good, bad):
        os.utime(str(path), (old, old))
    refuse(good, 1, errno.EIO)
    assert recover.clear_bad_json(str(tmp_path))[0] == 1
    assert good.exists() and not bad.exists()


class _Full(object):
    """Fichier ouvert, mais plus un octet libre."""

    def __init__(self, handle):
        self.handle = handle

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.handle.close()

    def write(self, data):
        self.handle.write(data[:3])
        raise OSError(errno.ENOSPC, 'No space left on device')


def test_a_full_box_gets_its_last_bytes_back(tmp_path, monkeypatch):
    target = tmp_path / 'iptv' / 'raketa-all.m3u'
    target.parent.mkdir()
    target.write_text('avant')
    monkeypatch.setattr(builtins, 'open', lambda path, mode='r', *a, **k: _Full(_open(path, mode, *a, **k))
                        if 'w' in mode else _open(path, mode, *a, **k))
    with pytest.raises(OSError):
        iptv.write_text(str(target), 'longue liste')
    assert os.listdir(str(target.parent)) == ['raketa-all.m3u'] and target.read_text() == 'avant'
    with pytest.raises(OSError):
        updater.place_zip(b'zip' * 10, 'plugin.x', str(tmp_path / 'addons'), str(tmp_path / 'temp'))
    assert os.listdir(str(tmp_path / 'temp')) == [] and os.listdir(str(tmp_path / 'addons')) == []


def test_the_installed_update_is_still_placed(tmp_path):
    archive = tmp_path / 'x.zip'
    with zipfile.ZipFile(str(archive), 'w') as package:
        package.writestr('plugin.x/addon.xml', '<addon/>')
    updater.place_zip(archive.read_bytes(), 'plugin.x', str(tmp_path / 'addons'), str(tmp_path / 'temp'))
    assert (tmp_path / 'addons' / 'plugin.x' / 'addon.xml').read_text() == '<addon/>'
    assert os.listdir(str(tmp_path / 'temp')) == []


def test_old_unfinished_files_are_removed(tmp_path):
    (tmp_path / 'iptv').mkdir()
    old, new, kept = [tmp_path / 'iptv' / n for n in ('a.m3u.1.2.tmp', 'b.m3u.1.2.tmp', 'raketa.m3u')]
    for path in (old, new, kept):
        path.write_text('12345')
    past = time.time() - 3600
    os.utime(str(old), (past, past))
    os.utime(str(kept), (past, past))
    assert recover.clear_leftovers(str(tmp_path), recent=600) == 5
    assert not old.exists() and new.exists() and kept.exists() and recover.clear_leftovers('') == 0


@pytest.mark.parametrize('status, answer, result', [
    (502, None, False), (503, '<html>', False), (429, {}, False), (200, None, False),
    (200, {'error': 'authorization_pending'}, False), (200, {'error': 'slow_down'}, 'slow'),
    (200, {'error': 'expired_token'}, None), (503, {'error': 'access_denied'}, None), (404, None, None)])
def test_a_github_hiccup_does_not_cancel_the_code(monkeypatch, status, answer, result):
    monkeypatch.setattr(sync, 'http', lambda *a, **k: (status, answer, {}))
    monkeypatch.setattr(sync, 'client_id', lambda: 'x')
    if result is None:
        with pytest.raises(sync.SyncError):
            sync.poll_login({'device': 'd'})
    else:
        assert sync.poll_login({'device': 'd'}) == result


def _worker(monkeypatch, tmp_path, turns):
    import types
    from raketa import kodi
    told, turns = [], list(turns)
    worker = downloads.Worker.__new__(downloads.Worker)
    worker.monitor = types.SimpleNamespace(waitForAbort=lambda s: not turns.pop(0), abortRequested=lambda: False)
    worker.full_told, worker.box_told, worker.folder_told = '', '', False
    worker.bad_folder, worker.size_limits = '', {}
    monkeypatch.setattr(worker, '_paused', lambda: False)
    monkeypatch.setattr(worker, '_folder_ready', lambda job: True)
    monkeypatch.setattr(downloads, 'folder', lambda: str(tmp_path))
    monkeypatch.setattr(downloads, 'publish', lambda: False)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'T', lambda key: 'T%d' % key)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: told.append(text))
    monkeypatch.setattr(kodi, 'HOME', types.SimpleNamespace(clearProperty=lambda k: None, setProperty=lambda k, v: None),
                        raising=False)
    return worker, told


def test_a_full_box_says_so_once_and_the_title_waits(tmp_path, monkeypatch):
    worker, told = _worker(monkeypatch, tmp_path, [True, True, True, False])
    box = downloads.Store(str(tmp_path / 'downloads.json'))
    box.add(dict(_film(1), state='queued'))
    monkeypatch.setattr(downloads, 'store', lambda: box)

    def full(*_a, **_k):
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.setattr(worker, 'download', full)
    worker.run()
    assert told == ['T33537'] and box.get('film1')['state'] == 'queued'


@pytest.mark.parametrize('refused, removed, kept', [(3, False, True), (0, False, True), (0, True, False)])
def test_a_running_download_is_not_taken_for_a_removed_one(tmp_path, monkeypatch, refuse, refused, removed, kept):
    """Liste refusée pendant le téléchargement : le film passait pour supprimé, et son morceau était effacé."""
    from raketa import kodi, player, relay, voices
    worker, _told = _worker(monkeypatch, tmp_path, [])
    box = downloads.Store(str(tmp_path / 'downloads.json'))
    box.add(dict(_film(1), state='queued'))
    monkeypatch.setattr(downloads, 'store', lambda: box)
    monkeypatch.setattr(relay, 'make_room', lambda: None, raising=False)
    monkeypatch.setattr(downloads, 'free_space', lambda path: 10 ** 12)
    monkeypatch.setattr(player, 'work_from_params', lambda params: ({}, {}))
    monkeypatch.setattr(player, 'find_ranked', lambda *a, **k: ([{'url': 'http://a/1', 'path': 'http://a/1'}], ''))
    monkeypatch.setattr(kodi, 'setting_int', lambda k, d=0: d)
    monkeypatch.setattr(kodi, 'setting_bool', lambda k, d=False: False)
    monkeypatch.setattr(voices, 'wanted_language', lambda *a, **k: '', raising=False)
    monkeypatch.setattr(downloads, 'order', lambda ranked, *a, **k: list(ranked))
    monkeypatch.setattr(downloads, 'needs_vstream', lambda cand: False)
    monkeypatch.setattr(downloads, 'resolve', lambda cand: cand['url'])
    dropped = []

    def fetch(self, *a, **k):
        if removed:
            box.remove('film1')
        refuse(box.path, refused)
        raise InterruptedError()
    monkeypatch.setattr(downloads.Fetcher, 'fetch', fetch)
    monkeypatch.setattr(downloads, 'drop_parts', lambda *a: dropped.append(a))
    worker.download(dict(_film(1), params={}))
    refuse(box.path, 0)
    assert bool(dropped) is not kept and (box.get('film1') is not None) is kept


def test_main_channels_of_other_groups_do_not_change(tmp_path):
    box = tvfav.Favourites(str(tmp_path / 'f.json'))
    for name in ('TF1', 'M6', 'W9'):
        box.toggle(name)
    box.choose([('TF1', 'a.png'), ('M6', ''), ('Arte', 'b.png')], [1, 2])
    assert box.items() == [{'name': 'M6', 'logo': ''}, {'name': 'W9', 'logo': ''}, {'name': 'Arte', 'logo': 'b.png'}]


def test_the_files_stay_readable_by_the_older_versions(tmp_path):
    box = profiles.Profiles(str(tmp_path / 'p.json'))
    box.add('Léa')
    assert [p['name'] for p in json.loads((tmp_path / 'p.json').read_text(encoding='utf-8'))] == ['Moi', 'Léa']


# --- Suite de la relecture : fichier abîmé pour de bon, clé USB pleine -------------------------------

def test_a_dead_file_heals_even_when_each_click_is_a_new_python(tmp_path, refuse, monkeypatch):
    path = str(tmp_path / 'tv_favourites.json')
    box = tvfav.Favourites(path)
    box.toggle('TVM')
    clock = [5000.0]
    monkeypatch.setattr(store.time, 'monotonic', lambda: clock[0])
    refuse(path, 10 ** 6, errno.EIO)

    def click(name, wait):
        clock[0] += wait
        monkeypatch.setattr(store, '_REFUSED', {})                    # un autre Python : rien en mémoire
        tvfav.Favourites(path).toggle(name)
    for _ in range(4):
        with pytest.raises(OSError):
            click('RTA', 60)
    with pytest.raises(OSError):
        click('RTA', 60)                                              # 5 refus, mais depuis 4 minutes seulement
    click('RTA', 600)
    refuse(path, 0)
    assert tvfav.Favourites(path).names() == ['RTA'] and os.path.exists(path + '.bad')
    assert not os.path.exists(path + store.REFUSED)


def test_a_readable_file_forgets_its_refusals(tmp_path, refuse, monkeypatch):
    path = str(tmp_path / 'lists.json')
    store._write(path, {'a': 1})
    clock = [5000.0]
    monkeypatch.setattr(store.time, 'monotonic', lambda: clock[0])
    refuse(path, 12, errno.EIO)                                       # (3 essais par lecture)
    for _ in range(4):
        with pytest.raises(OSError):
            store._read(path, {}, strict=True)
    assert os.path.exists(path + store.REFUSED)
    assert store._read(path, {}) == {'a': 1} and not os.path.exists(path + store.REFUSED)
    refuse(path, 3, errno.EIO)
    clock[0] += 9000
    with pytest.raises(OSError):
        store._read(path, {}, strict=True)
    refuse(path, 3, errno.EIO)
    clock[0] = 10.0                                                   # box rallumée : compteur de départ
    with pytest.raises(OSError):
        store._read(path, {}, strict=True)
    assert open(path + store.REFUSED).read() == '10 1'


def test_a_full_usb_key_is_said_after_a_full_box(tmp_path, monkeypatch):
    worker, told = _worker(monkeypatch, tmp_path, [True, True, False])
    box = downloads.Store(str(tmp_path / 'downloads.json'))
    box.add(dict(_film(1), state='queued'))
    monkeypatch.setattr(downloads, 'store', lambda: box)
    monkeypatch.setattr(downloads, 'free_space', lambda path: 10 ** 9)
    turns = ['box', 'clé']

    def download(job):
        if turns.pop(0) == 'box':
            raise OSError(errno.ENOSPC, 'No space left on device')
        worker._no_room(job['key'], str(tmp_path), 'film1')
    monkeypatch.setattr(worker, 'download', download)
    monkeypatch.setattr(downloads, 'T', lambda key: 'T%d' % key, raising=False)
    worker.run()
    assert told == ['T33537', 'T33064'] and box.get('film1')['state'] == downloads.PAUSED
