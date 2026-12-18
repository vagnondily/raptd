# -*- coding: utf-8 -*-
"""Journal de Raketa Flow (2.18.5) : après un arrêt brusque de Kodi, ce qui tournait et les
dernières erreurs se lisent tout en haut, sur une seule photo de l'écran (avant, le rapport complet
était tout en bas, après 250 lignes pour les développeurs : la télécommande n'y descendait pas).
python3 -m pytest tests"""
import os
import sys

from test_player_features import _fake_kodi_modules

_fake_kodi_modules()
import test_tv_start  # noqa: E402

from raketa import crashwatch, kodi, perf, problems  # noqa: E402

FORMATS = (33171, 33172, 33173, 33425, 33452, 33453)
LOG = ['2026-12-17 21:00:10.000 T:2 info <general>: [plugin.video.raketaflow] Démarrage\n',
       '2026-12-17 21:01:40.120 T:10520 error <general>: CCurlFile::Open - Failed: Timeout\n',
       '2026-12-17 21:01:55.452 T:10533 error <general>: AddOnLog: inputstream.adaptive: Segment failed\n',
       '2026-12-17 21:01:56.000 T:4 info <general>: CVideoPlayer::OpenFile\n']


def _texts(monkeypatch):
    fake = lambda number: '<%d>' % number + (' %s' if number in FORMATS else '')  # noqa: E731
    monkeypatch.setattr(kodi, 'T', fake)
    monkeypatch.setattr(crashwatch, 'T', fake)
    monkeypatch.setattr(perf, 'T', fake)


def test_the_key_lines_of_a_stop_are_read_back_for_the_summary(monkeypatch):
    _texts(monkeypatch)
    report = crashwatch.analyse(LOG, {'running': True, 'beat': 1797465660, 'free_mb': 554,
                                      'doing': 'a video was playing · Home', 'version': '2.18.4'})
    assert '<33452> 2.18.4' in report                  # version au moment de l'arrêt
    brief = crashwatch.brief('\n'.join(report))
    assert brief[:3] == ['<33172> a video was playing · Home', '<33173> 554', '<33452> 2.18.4']
    # les 2 dernières erreurs, sans date ni fil : lisibles sur la TV
    assert brief[3:] == ['<33453> 21:01:40 CCurlFile::Open - Failed: Timeout',
                         '<33453> 21:01:55 AddOnLog: inputstream.adaptive: Segment failed']


def test_a_stop_without_error_says_so_in_the_summary(monkeypatch):
    _texts(monkeypatch)
    log = [line for line in LOG if ' error ' not in line]
    brief = crashwatch.brief('\n'.join(crashwatch.analyse(log, {'running': True, 'beat': 1, 'free_mb': 80})))
    assert brief == ['<33173> 80', '<33174>']
    assert crashwatch.brief('') == [] and crashwatch.brief('<33171> 17/12 21:01') == []


def test_the_full_report_comes_right_after_the_summary(monkeypatch):
    _texts(monkeypatch)
    report = '\n'.join(crashwatch.analyse(LOG, {'running': True, 'beat': 1797465660, 'free_mb': 554}))
    shown = []

    class _Dialog(object):
        def textviewer(self, heading, text, usemono=False):
            shown.append(text)
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', _Dialog, raising=False)
    monkeypatch.setattr(crashwatch, 'last_report', lambda: report)
    monkeypatch.setattr(crashwatch, 'last_stop_was_quiet', lambda: False)
    monkeypatch.setattr(crashwatch, 'report_age', lambda now=None: 600)
    monkeypatch.setattr(problems, 'kodi_log_path', lambda: '/box/kodi.log')
    monkeypatch.setattr(problems, 'read_tail', lambda path, *a: LOG * 80)
    monkeypatch.setattr(problems, 'summary', lambda lines, **k: ['• 14/12 21:07 · TV'])
    monkeypatch.setattr(problems, 'earlier', lambda: [])
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: '2.18.5', raising=False)
    perf.show_log()
    text = shown[0]
    brief = text.split('<33390>')[1].split('<33451>')[0]
    assert '<33173> 554' in brief and '<33453> 21:01:55 AddOnLog' in brief and '• 14/12 21:07 · TV' in brief
    assert text.index('<33451>') < text.index('<33392>')       # rapport complet avant les détails
    assert text.index('<33176>') < text.index('<33392>')


def test_a_harmless_stop_does_not_hide_a_recent_crash_report(tmp_path, monkeypatch):
    test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_ERRORS)
    _texts(monkeypatch)
    from raketa import recover
    monkeypatch.setattr(recover, 'after_crash', lambda flag, now=None: [])
    monkeypatch.setattr(crashwatch.xbmc, 'getGlobalIdleTime', lambda: 20 * 60, raising=False)
    crashwatch.start(now=100)
    crashwatch.beat(now=160)
    assert crashwatch.start(now=200) is True                   # vrai arrêt brusque : rapport écrit
    loud = crashwatch.last_report()
    os.utime(crashwatch.report_path(), (200, 200))
    monkeypatch.setattr(crashwatch, '_old_log_lines', lambda: test_tv_start.LOG_SILENT)
    crashwatch.beat(now=260)
    # Android ferme Kodi laissé de côté, le lendemain : le rapport du plantage reste à lire
    assert crashwatch.start(now=260 + 20 * 3600) is False
    assert crashwatch.last_report() == loud and not crashwatch.last_stop_was_quiet()
    crashwatch.beat(now=300)
    # 3 jours plus tard, il peut être remplacé
    assert crashwatch.start(now=300 + 4 * 86400) is False
    assert crashwatch.last_stop_was_quiet()


def test_a_kept_crash_report_still_records_the_new_session(tmp_path, monkeypatch):
    """Audit 2.20.1 : quand un arrêt sans gravité ne remplace pas un vrai rapport récent, la
    session en cours doit quand même être notée (sinon l'arrêt suivant était jugé sur l'ancienne
    session : « sans gravité » à tort, et l'ancienne version de Raketa Flow dans le rapport)."""
    import json
    test_tv_start._watch_files(tmp_path, monkeypatch, test_tv_start.LOG_ERRORS)
    _texts(monkeypatch)
    from raketa import recover
    monkeypatch.setattr(recover, 'after_crash', lambda flag, now=None: [])
    monkeypatch.setattr(crashwatch.xbmc, 'getGlobalIdleTime', lambda: 20 * 60, raising=False)
    crashwatch.start(now=100)
    crashwatch.beat(now=160)
    assert crashwatch.start(now=200) is True
    os.utime(crashwatch.report_path(), (200, 200))
    monkeypatch.setattr(crashwatch, '_old_log_lines', lambda: test_tv_start.LOG_SILENT)
    crashwatch.beat(now=260)
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: '9.9.9', raising=False)
    later = 260 + 20 * 3600
    assert crashwatch.start(now=later) is False
    flag = json.loads((tmp_path / 'session.json').read_text())
    assert flag['started'] == later and flag['version'] == '9.9.9' and 'idle' not in flag


def _journal(monkeypatch, report, quiet, age):
    shown = []

    class _Dialog(object):
        def textviewer(self, heading, text, usemono=False):
            shown.append(text)
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', _Dialog, raising=False)
    monkeypatch.setattr(crashwatch, 'last_report', lambda: report)
    monkeypatch.setattr(crashwatch, 'last_stop_was_quiet', lambda: quiet)
    monkeypatch.setattr(crashwatch, 'report_age', lambda now=None: age)
    monkeypatch.setattr(problems, 'kodi_log_path', lambda: '/box/kodi.log')
    monkeypatch.setattr(problems, 'read_tail', lambda path, *a: LOG)
    monkeypatch.setattr(problems, 'summary', lambda lines, **k: [])
    monkeypatch.setattr(problems, 'earlier', lambda: ['• 10/12 08:00 · TV'])
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: '2.20.1', raising=False)
    perf.show_log()
    return shown[0]


def test_an_old_or_harmless_stop_is_not_shown_as_a_current_crash(monkeypatch):
    """Audit 2.20.1 : un arrêt sans gravité (Kodi fermé pendant qu'il ne servait pas) ou de plus
    de 3 jours n'est plus annoncé « Dernier arrêt brusque » en tête du journal."""
    _texts(monkeypatch)
    loud = '\n'.join(crashwatch.analyse(LOG, {'running': True, 'beat': 1797465660, 'free_mb': 554}))
    text = _journal(monkeypatch, loud, False, 3600)
    assert '<33451>' in text and text.split('<33390>')[1].split('<33451>')[0].count('<33173> 554')
    for quiet, age in ((True, 3600), (False, 4 * 86400)):
        text = _journal(monkeypatch, loud, quiet, age)
        assert '<33451>' not in text
        brief = text.split('<33390>')[1].split('<33454>')[0]
        assert '<33173>' not in brief and '<33391>' in brief          # « rien d'anormal »
        older = text.split('<33454>')[1].split('<33392>')[0]
        assert older.index(loud.splitlines()[0]) < older.index('10/12 08:00')
