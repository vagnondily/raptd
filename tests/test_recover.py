# -*- coding: utf-8 -*-
"""Tests 2.15.0 (sans Kodi) : Kodi qui plante ou reste figé (écran noir) : caches vidés au
démarrage suivant, mode prudent s'il replante, Kodi fermé s'il reste figé.
python3 -m pytest tests"""
import json
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import crashwatch, kodi, recover  # noqa: E402
from test_tv_update import _Home  # noqa: E402
import test_tv_start  # noqa: E402

OLD = time.time() - 3600


def _crash_texts(monkeypatch):
    fake = lambda number: '<%d>' % number + (' %s' if number in (33171, 33172, 33173, 33373, 33374, 33452) else '')  # noqa: E731
    monkeypatch.setattr(kodi, 'T', fake)
    monkeypatch.setattr(crashwatch, 'T', fake)


def _file(path, text='x', age=OLD):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(str(path), (age, age))
    return path


def test_kodi_temp_is_emptied_but_its_logs_and_fresh_files_stay(tmp_path):
    temp = tmp_path / 'temp'
    log, old_log = _file(temp / 'kodi.log', 'L' * 10), _file(temp / 'kodi.old.log', 'O' * 10)
    junk = _file(temp / 'archive_cache' / 'pkg.zip', 'Z' * 100)
    leftover = _file(temp / 'xbmc-dl.tmp', 'T' * 50)
    fresh = _file(temp / 'session-now.tmp', 'N', age=time.time())
    freed = recover.clear_temp(str(temp))
    assert freed == 150
    assert log.exists() and old_log.exists() and fresh.exists()
    assert not junk.exists() and not leftover.exists() and not (temp / 'archive_cache').exists()


def test_only_damaged_saved_lists_are_removed(tmp_path):
    cache = tmp_path / 'cache'
    good = _file(cache / 'a.json', json.dumps({'time': 1, 'data': [1, 2]}))
    broken = _file(cache / 'b.json', '{"time": 1, "data": [1, 2')       # coupé net par le plantage
    temp = _file(cache / 'c.json.12.34.tmp', '{"x"')
    part = _file(cache / 'film.mp4.part', 'P' * 5)                        # téléchargement : jamais
    removed, freed = recover.clear_bad_json(str(cache))
    assert removed == 2 and freed > 0
    assert good.exists() and part.exists() and not broken.exists() and not temp.exists()


def test_vstream_cache_is_checked_and_rebuilt_only_when_damaged(tmp_path):
    path = str(tmp_path / 'video_cache.db')
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE movie (title TEXT)')
    db.commit()
    db.close()
    assert recover.check_sqlite(path) == 'ok' and os.path.exists(path)
    with open(path, 'r+b') as handle:                 # base abîmée (écrite au moment du plantage)
        handle.seek(0)
        handle.write(b'\0' * 100)
    assert recover.check_sqlite(path) == 'reset' and not os.path.exists(path)
    assert recover.check_sqlite(path) == ''           # absente : rien à faire


def test_two_crashes_within_30_minutes_mean_a_crash_loop():
    now = 100000
    assert not recover.in_loop([now - 10], now)
    assert not recover.in_loop([now - 3 * 3600, now - 10], now)
    assert recover.in_loop([now - 600, now - 10], now)


def _recover_setup(tmp_path, monkeypatch, clean=True):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: clean if key == 'crash_clean' else default)
    monkeypatch.setattr(recover, 'T', lambda number: '<%d>' % number + (' %s' if number in (33369, 33370) else ''))
    monkeypatch.setattr(recover, '_crashes_path', lambda: str(tmp_path / 'crashes.json'))
    paths = {'temp': str(tmp_path / 'temp'), 'cache': str(tmp_path / 'profile' / 'cache'),
             'profile': str(tmp_path / 'profile'), 'vstream': str(tmp_path / 'video_cache.db')}
    monkeypatch.setattr(recover, '_paths', lambda: paths)
    _file(tmp_path / 'temp' / 'junk.bin', 'J' * 2048)
    _file(tmp_path / 'profile' / 'cache' / 'good.json', '{"time": 1, "data": []}')
    _file(tmp_path / 'profile' / 'cache' / 'bad.json', '{"time"')
    _file(tmp_path / 'profile' / 'resume.json', '{"a": 1}')
    return home, paths


def test_after_a_crash_the_cache_is_cleared_and_said(tmp_path, monkeypatch):
    home, paths = _recover_setup(tmp_path, monkeypatch)
    lines = recover.after_crash({'beat': time.time() - 30})
    assert lines[0].startswith('<33369>') and '<33370> 1' in lines
    assert not os.path.exists(os.path.join(paths['temp'], 'junk.bin'))
    assert os.path.exists(os.path.join(paths['cache'], 'good.json'))
    assert os.path.exists(os.path.join(paths['profile'], 'resume.json'))     # données : jamais touchées
    assert not recover.safe_mode() and '<33372>' not in lines


def test_a_second_crash_soon_after_starts_careful_mode(tmp_path, monkeypatch):
    home, paths = _recover_setup(tmp_path, monkeypatch)
    now = time.time()
    recover.note_crash(now - 900)                         # premier plantage il y a 15 min
    lines = recover.after_crash({'beat': now - 20}, now)
    assert '<33372>' in lines and recover.safe_mode(now) and not recover.safe_mode(now + recover.SAFE_FOR + 1)
    assert not os.path.exists(os.path.join(paths['cache'], 'good.json'))     # on repart de zéro
    assert os.path.exists(os.path.join(paths['profile'], 'resume.json'))
    from raketa import trailer
    assert float(home.props[trailer.OFF_UNTIL]) > now                         # pas de bande-annonce


def test_cache_is_left_alone_when_the_setting_is_off(tmp_path, monkeypatch):
    _home, paths = _recover_setup(tmp_path, monkeypatch, clean=False)
    assert recover.after_crash({'beat': time.time()}) == []
    assert os.path.exists(os.path.join(paths['temp'], 'junk.bin'))


# --- Kodi figé ----------------------------------------------------------------------------------

class _Clock(object):
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _watch(quit_wanted=True, aborting=lambda: False, busy=lambda: False):
    clock, notes, quits = _Clock(), [], []
    watch = recover.FreezeWatch(aborting, probe=lambda: None, clock=clock, sleep=lambda s: None,
                                quit=lambda: quits.append(clock.now), note=lambda s, c: notes.append((s, c)),
                                quit_wanted=lambda: quit_wanted, busy=busy)
    return watch, clock, notes, quits


def test_answering_kodi_is_never_taken_for_frozen():
    watch, clock, notes, quits = _watch()
    for _ in range(100):
        watch.ask()                         # Kodi répond tout de suite
        clock.now += 5
        assert watch.check() == ''
    assert notes == [] and quits == []


def test_frozen_kodi_is_noted_then_closed_after_three_minutes(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    watch, clock, notes, quits = _watch()
    watch.calling = clock.now               # la question est partie… et Kodi ne répond plus
    clock.now += 10
    assert watch.check() == '' and notes == []
    clock.now += 15
    assert watch.check() == 'noted' and notes[-1] == (25, False)
    clock.now += 100
    assert watch.check() == 'noted' and quits == []
    clock.now += 60
    assert watch.check() == 'quit' and quits and notes[-1] == (185, True)


def test_never_closed_while_a_video_or_a_channel_opens(monkeypatch):
    # Une chaîne morte peut faire attendre Kodi longtemps : ce n'est pas un plantage.
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    playing = [True]
    watch, clock, notes, quits = _watch(busy=lambda: playing[0])
    watch.calling = clock.now
    clock.now += 600
    assert watch.check() == 'noted' and quits == []
    playing[0] = False
    assert watch.check() == 'quit' and quits


def test_kodi_answering_again_clears_the_freeze_note():
    watch, clock, notes, quits = _watch()
    watch.calling = clock.now
    clock.now += 30
    watch.check()
    watch.calling = 0.0                     # Kodi répond de nouveau
    assert watch.check() == '' and notes[-1] == (0, False) and quits == []


def test_no_close_when_the_setting_is_off_or_kodi_is_stopping(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    watch, clock, notes, quits = _watch(quit_wanted=False)
    watch.calling = clock.now
    clock.now += 600
    assert watch.check() == 'noted' and quits == []
    stopping = [False]
    watch, clock, notes, quits = _watch(aborting=lambda: stopping[0])
    watch.calling = clock.now
    stopping[0] = True                      # Kodi s'arrête (Quitter) : il peut mettre du temps
    clock.now += 600
    assert watch.check() == '' and quits == [] and notes == []


def test_freeze_is_written_for_the_next_start(tmp_path, monkeypatch):
    test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_SILENT)
    _crash_texts(monkeypatch)
    crashwatch.start(now=100, report=False)
    recover._note_frozen(130, True)
    flag = crashwatch.read_flag()
    assert flag['frozen'] == 130 and flag['frozen_quit']
    report = crashwatch.analyse(test_tv_start.LOG_SILENT, flag)
    assert report[1].startswith('<33374>')


def test_start_after_a_freeze_cleans_and_says_kodi_was_closed(tmp_path, monkeypatch):
    told = test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_SILENT)
    _crash_texts(monkeypatch)
    monkeypatch.setattr(recover, 'after_crash', lambda flag, now=None: ['<33369> 12'])
    crashwatch.start(now=100)
    recover._note_frozen(125, True)
    assert crashwatch.start(now=400) is True and told == ['<33375>']
    report = crashwatch.last_report().splitlines()
    assert report[1] == '<33369> 12' and report[2].startswith('<33374>')
