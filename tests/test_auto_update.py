# -*- coding: utf-8 -*-
"""Mise à jour automatique de Raketa Flow (réglage « Mettre à jour Raketa Flow automatiquement ») :
Kodi remis en automatique, règles qui bloquent retirées, dépôt relu quand une version attend.
python3 -m pytest tests"""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(__file__))
from test_updates import PLUGIN, SKIN, _Home  # noqa: E402
from raketa import kodi, updater  # noqa: E402


class _Kodi(object):
    def __init__(self, monkeypatch, mode=1, auto=True):
        monkeypatch.setattr(kodi, 'profile_path', lambda *names: os.path.join(tempfile.mkdtemp(), names[-1]))
        self.mode = mode
        self.builtins = []
        self.notified = []
        self.home = _Home()
        box = self

        def jsonrpc(method, params=None):
            if method == 'Settings.GetSettingValue':
                return {'value': box.mode}
            if method == 'Settings.SetSettingValue':
                box.mode = params['value']
                return True
            return {}
        monkeypatch.setattr(kodi, 'HOME', self.home)
        monkeypatch.setattr(kodi, 'jsonrpc', jsonrpc)
        monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
        monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: auto if key == 'self_update' else default)
        monkeypatch.setattr(kodi, 'setting', lambda key, default='': '')
        monkeypatch.setattr(kodi, 'set_setting', lambda key, value: None)
        monkeypatch.setattr(kodi, 'notify', lambda text, ms=0: box.notified.append(text))
        monkeypatch.setattr(updater.xbmc, 'executebuiltin', lambda cmd, wait=False: box.builtins.append(cmd),
                            raising=False)
        monkeypatch.setattr(updater, 'T', lambda n: '%s' if n == 32977 else 'T%d' % n)
        monkeypatch.setattr(updater, 'addons_db', lambda folder=None: '')
        monkeypatch.setattr(updater, 'ensure_repo', lambda remote: True)


def _db(tmp_path, rows):
    path = str(tmp_path / 'Addons33.db')
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE update_rules (id integer primary key, addonID TEXT, updateRule INTEGER)')
    conn.executemany('INSERT INTO update_rules (addonID, updateRule) VALUES (?, ?)', rows)
    conn.commit()
    conn.close()
    return path


def test_kodi_set_to_notify_only_is_put_back_on_automatic(monkeypatch):
    box = _Kodi(monkeypatch, mode=1)
    assert updater.ensure_auto_update()
    assert box.mode == 0


def test_nothing_is_touched_when_the_option_is_off(monkeypatch):
    box = _Kodi(monkeypatch, mode=1, auto=False)
    assert updater.ensure_auto_update() == []
    assert box.mode == 1


def test_kodi_never_setting_is_left_alone_when_the_option_is_off(monkeypatch):
    # L'utilisateur a coupé la mise à jour automatique : « Jamais » dans Kodi reste « Jamais ».
    from raketa import perf
    box = _Kodi(monkeypatch, mode=2, auto=False)
    perf.auto_updates()
    assert box.mode == 2 and box.builtins == []


def test_only_raketa_rules_are_removed_from_kodi_database(tmp_path):
    path = _db(tmp_path, [(PLUGIN, 1), (SKIN, 2), ('repository.raketaflow', 1), ('plugin.video.other', 1)])
    assert updater.clear_update_rules(path) == 3
    conn = sqlite3.connect(path)
    left = [row[0] for row in conn.execute('SELECT addonID FROM update_rules')]
    conn.close()
    assert left == ['plugin.video.other']                 # le choix fait pour une autre extension reste
    assert updater.clear_update_rules(path) == 0
    assert updater.clear_update_rules(str(tmp_path / 'absent.db')) == 0


def test_removed_rules_make_kodi_reload_them(tmp_path, monkeypatch):
    box = _Kodi(monkeypatch, mode=0)
    path = _db(tmp_path, [(PLUGIN, 1)])
    monkeypatch.setattr(updater, 'addons_db', lambda folder=None: path)
    assert updater.ensure_auto_update()
    assert 'UpdateLocalAddons' in box.builtins


def test_newest_addons_database_is_used(tmp_path):
    for name in ('Addons27.db', 'Addons33.db', 'Addons9.db'):
        (tmp_path / name).write_text('')
    assert os.path.basename(updater.addons_db(str(tmp_path))) == 'Addons33.db'


def test_a_waiting_version_makes_kodi_read_the_repository_quietly(monkeypatch):
    box = _Kodi(monkeypatch, mode=0)
    monkeypatch.setattr(updater, 'remote_versions', lambda: {PLUGIN: '2.17.0', SKIN: '2.17.0'})
    monkeypatch.setattr(updater, 'installed_versions', lambda: {PLUGIN: '2.16.0', SKIN: '2.16.0'})
    todo = updater.check(now=1000.0)
    assert PLUGIN in todo
    assert box.builtins.count('UpdateAddonRepos') == 1
    assert box.notified == []                             # Kodi l'installe : rien à dire
    updater.check(now=1000.0 + 600)
    assert box.builtins.count('UpdateAddonRepos') == 1    # au plus une fois par heure
    updater.check(now=1000.0 + updater.TELL_AFTER + 1)
    assert box.notified == ['2.17.0']                     # toujours pas installée : on le dit


def test_without_the_option_the_update_is_only_announced(monkeypatch):
    box = _Kodi(monkeypatch, mode=1, auto=False)
    monkeypatch.setattr(updater, 'remote_versions', lambda: {PLUGIN: '2.17.0'})
    monkeypatch.setattr(updater, 'installed_versions', lambda: {PLUGIN: '2.16.0'})
    updater.check(now=50.0)
    assert box.notified == ['2.17.0'] and 'UpdateAddonRepos' not in box.builtins and box.mode == 1


def test_a_waiting_version_is_checked_again_within_the_hour(monkeypatch):
    box = _Kodi(monkeypatch)
    calls = []
    monkeypatch.setattr(updater, 'check', lambda now=None: calls.append(now))
    box.home.setProperty('raketa.update', '2.17.0')
    box.home.setProperty('raketa.update.checked', '0')
    updater.check_due(now=updater.RECHECK_PENDING - 10)
    assert calls == []
    updater.check_due(now=updater.RECHECK_PENDING + 10)
    assert calls == [updater.RECHECK_PENDING + 10]


def test_the_option_is_declared_and_on_by_default():
    path = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'settings.xml')
    text = open(path, encoding='utf-8').read()
    assert '<setting id="self_update" type="bool" label="33416" default="true" />' in text
