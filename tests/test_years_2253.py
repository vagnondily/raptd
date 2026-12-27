# -*- coding: utf-8 -*-
"""2.25.3 : une box utilisée longtemps (heure fausse, gros historique, box pleine, plusieurs profils)."""
import datetime
import json
import os
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings        # noqa: E402,F401

from raketa import episodes, gate, network, newepisodes, player, profiles, recover, service, store  # noqa: E402

FIXTURES = (home, settings)


@pytest.fixture
def clock(monkeypatch):
    world = types.SimpleNamespace(now=1790000000.0)
    monkeypatch.setattr(store.time, 'time', lambda: world.now)
    return world


@pytest.fixture
def history(tmp_path):
    return store.ResumeStore(str(tmp_path / 'resume.json'))


# --- Heure de la box fausse -------------------------------------------------------------------------

def test_a_title_watched_with_a_wrong_clock_stays_the_newest(clock, history):
    history.save_position('a', 500, 3000, kind='movie')
    clock.now = 0.0                                   # box rallumée sans internet : 1970
    history.save_position('b', 500, 3000, kind='movie')
    history.mark_seen('c', kind='movie')
    clock.now = 1790000100.0
    order = sorted(history.all().values(), key=lambda e: -e['updated'])
    assert [e['key'] for e in order] == ['c', 'b', 'a']


def test_the_real_time_is_used_when_it_is_right(clock, history):
    history.save_position('a', 500, 3000)
    clock.now += 60
    assert history.save_position('b', 500, 3000)['updated'] == int(clock.now)


def test_released_episodes_stay_released_with_a_wrong_clock(monkeypatch):
    monkeypatch.setattr(newepisodes, 'today', lambda: datetime.date(2026, 11, 10))
    monkeypatch.setitem(episodes._TODAY, 'day', None)
    monkeypatch.setattr(network, 'SINCE', datetime.date(2026, 11, 1))
    assert episodes.coming_day('2026-10-15') is None
    assert episodes.coming_day('2026-12-15') == datetime.date(2026, 12, 15)
    monkeypatch.setattr(newepisodes, 'today', lambda: 1 / 0)      # (gardée une minute : pas redemandée)
    assert episodes.coming_day('2026-10-15') is None


def test_power_cuts_of_several_evenings_are_not_a_crash_loop():
    now = 1614556800.0                                # Android repart toujours à la même date
    times = [now + 3000, now + 3900]
    assert not recover.in_loop(times, now)            # datées d'après « maintenant » : l'heure a reculé
    assert not recover.in_loop([now - 900, now - 60], now, lasted=3600)      # une heure de film, puis le courant
    assert recover.in_loop([now - 900, now - 60], now, lasted=120)           # deux vrais plantages
    assert recover.in_loop([now - 900, now - 60], now, lasted=90 * 86400)    # l'heure a sauté : on ne sait pas


# --- Historique de plusieurs années -------------------------------------------------------------------

def test_the_position_noted_each_minute_does_not_rewrite_the_history(clock, history):
    history.save_position('old', 700, 3000, title='Old')
    history.update('k', touch=False, last_source='u')
    before = os.stat(history.path).st_mtime_ns, os.path.getsize(history.path)
    for minute in range(1, 4):
        clock.now += 60
        history.note_position('k', minute * 60, 3000, title='K')
    assert (os.stat(history.path).st_mtime_ns, os.path.getsize(history.path)) == before
    entry = store.ResumeStore(history.path).get('k')        # (un autre appel de l'extension)
    assert entry['position'] == 180 and entry['last_source'] == 'u' and entry['updated'] == int(clock.now)
    history.save_position('k', 200, 3000)
    assert not os.path.exists(history.playing) and history.get('k')['position'] == 200
    assert history.get('old')['title'] == 'Old'


def test_the_position_of_a_cut_video_is_never_lost(clock, history):
    history.note_position('a', 600, 3000, title='A')         # plus de courant, puis une autre vidéo
    history.note_position('b', 120, 3000, title='B')
    kept = store.ResumeStore(history.path).all()
    assert kept['a']['position'] == 600 and kept['b']['position'] == 120


def test_a_change_made_meanwhile_keeps_the_position(clock, history):
    history.note_position('a', 600, 3000, title='A')
    history.mark_seen('z', kind='movie')
    assert history.get('a')['position'] == 600 and history.get('z')['watched']
    history.note_position('a', 2900, 3000)                   # la fin : vu, comme avant
    assert history.get('a')['watched'] and not os.path.exists(history.playing)


def test_a_new_watch_from_the_small_file_comes_back_in_the_row(clock, history):
    history.mark_seen('a', kind='movie')
    history.take_off('a')
    clock.now += 60
    history.note_position('a', 600, 3000)
    entry = history.get('a')
    assert entry['seen'] and entry['watched'] is False and 'row_off' not in entry


def test_the_history_is_decoded_once_while_it_does_not_change(clock, history, monkeypatch):
    history.save_position('a', 500, 3000)
    reads, real = [], store._read
    monkeypatch.setattr(store, '_read', lambda path, *a: reads.append(path) or real(path, *a))
    store._DECODED.clear()
    first = history.all()
    first['a']['position'] = 1                               # chacun a ses propres entrées
    assert history.get('a')['position'] == 500 and reads.count(history.path) == 1
    history.update('b', title='B')
    assert set(history.all()) == {'a', 'b'}


# --- Box pleine -------------------------------------------------------------------------------------

def test_a_full_box_does_not_wait_for_a_place(tmp_path, monkeypatch):
    slot = gate.Slot(str(tmp_path / 'gate'), 1, wait=30)
    monkeypatch.setattr(gate.os, 'write', lambda *a: (_ for _ in ()).throw(OSError(28, 'No space left')))
    begin = time.time()
    assert slot.__enter__() and time.time() - begin < 2
    slot.__exit__(None, None, None)
    assert not [n for n in os.listdir(str(tmp_path / 'gate')) if not n.endswith('want')]


# --- Profils ---------------------------------------------------------------------------------------

def test_a_video_is_saved_in_the_profile_that_started_it(tmp_path, monkeypatch):
    folder = {'at': 'papa'}
    monkeypatch.setattr(service.player, 'resume_store', lambda: store.ResumeStore(str(tmp_path / folder['at'])))
    session = service.Session(json.dumps({'key': 'k', 'title': 'Saw', 'kind': 'movie'}))
    session.position, session.total = 600, 6000
    svc = service.Service.__new__(service.Service)
    svc._checkpoint(session)
    folder['at'] = 'lina'
    session.position = 900
    svc._checkpoint(session)
    assert store.ResumeStore(str(tmp_path / 'papa')).get('k')['position'] == 900
    assert not store.ResumeStore(str(tmp_path / 'lina')).all()


@pytest.mark.parametrize('pid, searching, stopped', [('lina', True, True), ('papa', True, False), ('lina', False, False)])
def test_a_search_started_for_someone_else_stops_with_the_profile(home, settings, monkeypatch, pid, searching, stopped):  # noqa: F811,E501
    monkeypatch.setattr(profiles, 'store', lambda: types.SimpleNamespace(get=lambda p: {'name': p}))
    monkeypatch.setattr(profiles, 'active_id', lambda: 'papa')
    for name in ('publish', 'refresh_rows', 'reload_home'):
        monkeypatch.setattr(profiles, name, lambda *a, **k: None)
    monkeypatch.setattr(profiles, '_ask_pin', lambda p: True)
    monkeypatch.setattr(sys.modules['xbmc'], 'executebuiltin', lambda *a: None, raising=False)
    if searching:
        home.update({player.BG_TITLE: 'Saw', player.BG_TOKEN: 'k@1', player.BG_BEAT: str(time.time())})
    assert profiles.switch(pid)
    assert (home.get(player.BG_TOKEN) == 'stop') is stopped
