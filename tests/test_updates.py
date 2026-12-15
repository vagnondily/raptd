# -*- coding: utf-8 -*-
"""Tests 2.9 (sans Kodi) : mise à jour faite par Kodi → « Redémarrer ? » quand rien ne joue,
service relancé en pleine vidéo, liste de chaînes refaite après une mise à jour.
python3 -m pytest tests"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import crashwatch, iptvkodi, kodi, updater  # noqa: E402

PLUGIN, SKIN = 'plugin.video.raketaflow', 'skin.raketaflow'


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


def _setup(tmp_path, monkeypatch, versions):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(updater, '_seen_path', lambda: str(tmp_path / 'versions.json'))
    monkeypatch.setattr(updater, 'current_versions', lambda: dict(versions))
    monkeypatch.setattr(crashwatch, 'read_flag', lambda: {})
    return home


# --- Quelle version a changé ---------------------------------------------------------------------

def test_detect_finds_a_newer_plugin_or_skin():
    seen = {PLUGIN: '2.8.0', SKIN: '2.8.0'}
    assert updater.detect(seen, {PLUGIN: '2.9.0', SKIN: '2.9.0'}, True) == ('2.8.0', '2.9.0')
    assert updater.detect(seen, {PLUGIN: '2.8.0', SKIN: '2.8.1'}, True) == ('2.8.0', '2.8.1')   # skin seul
    assert updater.detect(seen, {PLUGIN: '2.10.0', SKIN: '2.9.0'}, True) == ('2.8.0', '2.10.0')
    assert updater.detect(seen, dict(seen), True) is None
    assert updater.detect(seen, {PLUGIN: '2.7.0', SKIN: '2.8.0'}, True) is None    # retour en arrière


def test_detect_without_notes_is_an_update_only_when_already_set_up():
    now = {PLUGIN: '2.9.0', SKIN: '2.9.0'}
    assert updater.detect({}, now, True) == ('', '2.9.0')      # 2.8.0 ne notait pas ses versions
    assert updater.detect({}, now, False) is None              # première installation : rien à dire
    assert updater.detect({}, {}, True) is None


# --- Mise à jour notée au démarrage du service -----------------------------------------------------

def test_update_while_kodi_runs_waits_for_the_restart_question(tmp_path, monkeypatch):
    (tmp_path / 'versions.json').write_text(json.dumps({PLUGIN: '2.8.0', SKIN: '2.8.0'}))
    home = _setup(tmp_path, monkeypatch, {PLUGIN: '2.9.0', SKIN: '2.9.0'})
    assert updater.note_update(True, setup_done=True) == ('2.8.0', '2.9.0')
    assert home.props[updater.PENDING] == '2.9.0' and home.props[updater.PENDING_FROM] == '2.8.0'
    assert json.loads((tmp_path / 'versions.json').read_text()) == {PLUGIN: '2.9.0', SKIN: '2.9.0'}
    assert updater.note_update(True, setup_done=True) is None   # déjà noté : pas deux fois


def test_update_already_applied_by_a_kodi_start_is_only_announced(tmp_path, monkeypatch):
    (tmp_path / 'versions.json').write_text(json.dumps({PLUGIN: '2.8.0', SKIN: '2.8.0'}))
    home = _setup(tmp_path, monkeypatch, {PLUGIN: '2.9.0', SKIN: '2.9.0'})
    updater.note_update(False, setup_done=True)
    assert updater.PENDING not in home.props and home.props['raketa.updated.tell'] == '2.9.0'


def test_first_install_says_nothing(tmp_path, monkeypatch):
    home = _setup(tmp_path, monkeypatch, {PLUGIN: '2.9.0', SKIN: '2.9.0'})
    assert updater.note_update(False, setup_done=False) is None
    assert home.props == {}
    assert json.loads((tmp_path / 'versions.json').read_text())[PLUGIN] == '2.9.0'


def test_skin_only_update_is_seen_by_the_five_minute_check(tmp_path, monkeypatch):
    (tmp_path / 'versions.json').write_text(json.dumps({PLUGIN: '2.9.0', SKIN: '2.9.0'}))
    home = _setup(tmp_path, monkeypatch, {PLUGIN: '2.9.0', SKIN: '2.9.1'})
    assert updater.poll_due(now=1000) == ('2.9.0', '2.9.1')
    assert home.props[updater.PENDING] == '2.9.1'
    assert updater.poll_due(now=1100) is None                  # pas avant 5 minutes


# --- Jamais pendant une vidéo ----------------------------------------------------------------------

def test_question_waits_for_a_quiet_moment():
    assert updater.quiet(False, False, idle=8, since_playback=60)
    assert not updater.quiet(True, False, idle=8, since_playback=60)       # vidéo, chaîne, bande-annonce
    assert not updater.quiet(False, True, idle=8, since_playback=60)       # recherche des liens, fin de vidéo
    assert not updater.quiet(False, False, idle=2, since_playback=60)      # télécommande en main
    assert not updater.quiet(False, False, idle=8, since_playback=5)       # vidéo à peine finie
    assert not updater.quiet(False, False, idle=8, since_playback=60, busy=True)   # installation


class _Dialog(object):
    def __init__(self, answers):
        self.answers = list(answers)
        self.asked = []
        self.shown = []

    def yesnocustom(self, heading, message, custom, nolabel='', yeslabel='', defaultbutton=None):
        self.asked.append(message)
        return self.answers.pop(0)

    def yesno(self, heading, message, nolabel='', yeslabel='', defaultbutton=None):
        self.asked.append(message)
        return self.answers.pop(0) == 1

    def textviewer(self, heading, text):
        self.shown.append(text)


def _ask(monkeypatch, home, answers, news='2.9.0 : bande-annonce.'):
    dialog = _Dialog(answers)
    monkeypatch.setattr(updater.xbmcgui, 'Dialog', lambda: dialog)
    monkeypatch.setattr(updater, 'news_text', lambda: news)
    restarted = []
    monkeypatch.setattr(updater, 'restart_soft', lambda reload_skin=False: restarted.append(reload_skin))
    monkeypatch.setattr(updater, 'T', lambda n: '<%d>' % n + (' %s → %s' if n in (33216, 33435)
                                                              else ' %s' if n in (33217, 33436) else ''))
    return dialog, restarted


def test_restart_answer_restarts_and_news_can_be_read_first(tmp_path, monkeypatch):
    home = _setup(tmp_path, monkeypatch, {})
    home.props.update({updater.PENDING: '2.9.0', updater.PENDING_FROM: '2.8.0'})
    dialog, restarted = _ask(monkeypatch, home, [2, 1])        # « Nouveautés » puis « Redémarrer »
    # Fichiers posés par Raketa Flow lui-même : l'apparence est à recharger (ancienne question).
    assert updater.ask_restart(reload_skin=True) is True and restarted == [True]
    assert dialog.shown == ['2.9.0 : bande-annonce.'] and len(dialog.asked) == 2
    assert dialog.asked[0] == '<33216> 2.8.0 → 2.9.0'
    assert updater.PENDING not in home.props


def test_later_answer_does_nothing_and_is_not_asked_again(tmp_path, monkeypatch):
    home = _setup(tmp_path, monkeypatch, {})
    home.props[updater.PENDING] = '2.9.0'
    dialog, restarted = _ask(monkeypatch, home, [0])
    assert updater.ask_restart(reload_skin=True) is False and restarted == []
    assert dialog.asked == ['<33217> 2.9.0']
    home.props[updater.PENDING] = '2.9.0'                      # le service relancé la note à nouveau
    assert updater.ask_restart(reload_skin=True) is False and len(dialog.asked) == 1


def test_news_text_puts_each_version_on_its_own_paragraph(tmp_path, monkeypatch):
    folder = tmp_path / 'addon'
    folder.mkdir()
    (folder / 'addon.xml').write_text('<addon><news>2.9.0 : un. 2.8.0 : deux.</news></addon>', encoding='utf-8')
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: str(folder), raising=False)
    monkeypatch.setattr(updater.xbmcvfs, 'translatePath', lambda path: path, raising=False)
    assert updater.news_text() == '2.9.0 : un.[CR][CR]2.8.0 : deux.'


# --- Service relancé par Kodi : pas de faux « arrêt brusque » ----------------------------------------

def test_service_restart_by_kodi_is_not_a_sudden_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(crashwatch, '_flag_path', lambda: str(tmp_path / 'session.json'))
    monkeypatch.setattr(crashwatch, 'report_path', lambda: str(tmp_path / 'last_stop.txt'))
    monkeypatch.setattr(crashwatch, '_old_log_lines', lambda: ['2026-12-13 10:00:00.000 T:1 info <general>: x'])
    monkeypatch.setattr(crashwatch, 'free_mb', lambda: 180)
    monkeypatch.setattr(crashwatch, 'doing_now', lambda: '')
    told = []
    monkeypatch.setattr(kodi, 'notify', lambda text, ms=0: told.append(text))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: '2.9.0', raising=False)
    monkeypatch.setattr(crashwatch, 'T', lambda n: '<%d> %%s' % n)
    crashwatch.start(now=100)                                  # l'ancien service n'a pas eu le temps
    assert crashwatch.start(now=200, report=False) is False and told == []
    assert json.loads((tmp_path / 'session.json').read_text())['running'] is True


# --- Liste de chaînes refaite après une mise à jour --------------------------------------------------

def test_scan_made_with_older_rules_is_redone(tmp_path, monkeypatch):
    report = tmp_path / 'report.json'
    monkeypatch.setattr(iptvkodi, '_paths', lambda: (str(tmp_path / 'tv.m3u'), str(report)))
    assert iptvkodi.scan_outdated() is False                   # jamais analysé : rien à refaire ici
    report.write_text(json.dumps({'time': 1, 'sources': []}))  # analyse d'une version d'avant
    assert iptvkodi.scan_outdated() is True
    report.write_text(json.dumps({'time': 1, 'format': iptvkodi.SCAN_FORMAT}))
    assert iptvkodi.scan_outdated() is False


def test_first_update_from_a_version_without_notes_uses_the_last_started_version(tmp_path, monkeypatch):
    home = _setup(tmp_path, monkeypatch, {PLUGIN: '2.9.0', SKIN: '2.9.0'})
    monkeypatch.setattr(crashwatch, 'read_flag', lambda: {'running': True, 'version': '2.8.0'})
    assert updater.note_update(True, setup_done=True) == ('2.8.0', '2.9.0')
    assert home.props[updater.PENDING_FROM] == '2.8.0'


def test_no_notes_and_same_version_as_last_start_is_not_an_update(tmp_path, monkeypatch):
    home = _setup(tmp_path, monkeypatch, {PLUGIN: '2.9.0', SKIN: '2.9.0'})
    monkeypatch.setattr(crashwatch, 'read_flag', lambda: {'running': False, 'version': '2.9.0'})
    assert updater.note_update(True, setup_done=True) is None and home.props == {}
