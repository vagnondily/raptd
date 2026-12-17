# -*- coding: utf-8 -*-
"""2.18.6 : « Et le problème de la TV ».

Les photos du journal montraient, « En bref », l'extension TV DVBViewer éteinte trois jours plus tôt,
comme un problème en cours, et un compteur « Test des chaînes : 5501/5988 » qui semblait ne jamais
finir : il comptait aussi les 4 800 chaînes déjà vérifiées par GitHub, qui ne demandent aucun test."""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
import test_tv_update as tv  # noqa: E402
import test_tv_start  # noqa: E402

from raketa import crashwatch, iptvkodi, kodi, perf, problems  # noqa: E402

FAKES = test_tv_start


def _texts(monkeypatch):
    monkeypatch.setattr(problems, 'T', lambda number: {33385: '%s %s %s %s %s'}.get(number, '<%d>' % number))
    monkeypatch.setattr(perf, 'T', lambda number: '<%d>' % number)


def test_old_repairs_and_errors_leave_the_summary(monkeypatch):
    _texts(monkeypatch)
    now = 1797465660
    done = [{'time': now - 3 * 86400, 'text': 'DVBViewer éteinte'}, {'time': now - 3600, 'text': 'TV réparée'}]
    errors = [{'time': now - 2 * 86400, 'what': 'Vieux film', 'error': 'E', 'where': 'x.py', 'version': '2.18.4'},
              {'time': now - 60, 'what': 'Titanic', 'error': 'E', 'where': 'y.py', 'version': '2.18.5'}]
    brief = problems.summary([], errors=errors, done=done, now=now, recent=problems.RECENT)
    assert brief[0].endswith('TV réparée') and len(brief) == 2 and 'Titanic' in brief[1]
    assert not any('DVBViewer' in line or 'Vieux film' in line for line in brief)
    older = problems.earlier(errors=errors, done=done, now=now)
    assert older[0].endswith('DVBViewer éteinte') and 'Vieux film' in older[1] and len(older) == 2
    # Sans durée (anciens appels) : tout reste dans le résumé.
    assert len(problems.summary([], errors=errors, done=done, now=now)) == 4


def test_the_journal_shows_old_repairs_after_the_summary(monkeypatch):
    _texts(monkeypatch)
    shown = []

    class _Dialog(object):
        def textviewer(self, heading, text, usemono=False):
            shown.append(text)
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', _Dialog, raising=False)
    monkeypatch.setattr(crashwatch, 'last_report', lambda: '')
    monkeypatch.setattr(problems, 'kodi_log_path', lambda: '/box/kodi.log')
    monkeypatch.setattr(problems, 'read_tail', lambda path, *a: [])
    seen = {}

    def summary(lines, **k):
        seen.update(k)
        return []
    monkeypatch.setattr(problems, 'summary', summary)
    monkeypatch.setattr(problems, 'earlier', lambda: ['• 14/12 21:07 · DVBViewer éteinte'])
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: '2.18.6', raising=False)
    perf.show_log()
    text = shown[0]
    assert seen.get('recent') == problems.RECENT
    assert text.index('<33390>') < text.index('<33454>') < text.index('<33392>')
    assert 'DVBViewer' in text.split('<33454>')[1].split('<33392>')[0]
    monkeypatch.setattr(problems, 'earlier', lambda: [])
    shown[:] = []
    perf.show_log()
    assert '<33454>' not in shown[0]


def test_the_channel_counter_counts_only_real_tests(tmp_path, monkeypatch):
    box = tv._Box(tmp_path, monkeypatch)
    monkeypatch.setattr(iptvkodi, 'T', lambda number: {32605: '<32605> %d/%d', 32604: '%s'}.get(number, '<%d>' % number))
    box.publish_github(1000, [('Prête %d' % i, 'http://gh/%d' % i, 'FR', tv.TODAY) for i in range(5)])
    box.online['http://perso/liste.m3u'] = ('#EXTM3U\n#EXTINF:-1,Nouvelle 1\nhttp://new/1\n'
                                            '#EXTINF:-1,Nouvelle 2\nhttp://new/2\n')
    box.online[iptvkodi.RAKETA_TESTED] = '{}'
    monkeypatch.setattr(iptvkodi, 'configured_sources',
                        lambda: [(iptvkodi.raketa_source()[0], tv.CLEAN), ('Ma liste', 'http://perso/liste.m3u')])
    monkeypatch.setattr(iptvkodi, 'load_checkpoint', lambda: {})
    monkeypatch.setattr(iptvkodi, 'save_checkpoint', lambda *a, **k: 0)
    monkeypatch.setattr(iptvkodi, 'tv_gate', lambda: False)
    monkeypatch.setattr(iptvkodi, 'network_check', lambda sources: (lambda: True))
    shown = []

    class _Stop(Exception):
        pass

    class _Screen(object):
        def __init__(self, background):
            self.stop, self.background, self.pct = False, background, 0
            self.monitor = kodi.monitor()

        def set(self, pct, text):
            shown.append((pct, text))

        def poll(self):
            return False

        def wait(self, thread, hook=None):
            thread.join(10)
            raise _Stop()
    monkeypatch.setattr(iptvkodi, 'ScanScreen', _Screen)
    monkeypatch.setattr(iptvkodi.iptv, 'probe', lambda channel, timeout: {'ok': True, 'height': 720})
    try:
        iptvkodi._iptv_scan(background=True)
    except _Stop:
        pass
    counts = [text for pct, text in shown if text.startswith('<32605>')]
    assert counts, shown
    assert all(text.endswith('/2') for text in counts)          # 2 vrais tests, pas 7
    assert shown[-1][0] == 95                                    # fini : la barre est pleine


def test_the_dvbviewer_text_says_raketa_channels_are_untouched():
    rows = {}
    tsv = os.path.join(os.path.dirname(__file__), '..', 'tools', 'i18n', 'plugin.tsv')
    with io.open(tsv, encoding='utf-8') as handle:
        for line in handle:
            parts = line.rstrip('\n').split('\t')
            if len(parts) == 3 and parts[0].isdigit():
                rows[int(parts[0])] = parts
    assert 'Raketa Flow' in rows[33383][1] and 'Raketa Flow' in rows[33383][2]
    assert rows[33383][1].count('%') == 2 and rows[33383][2].count('%') == 2
    assert 33454 in rows


def test_a_video_stopped_during_the_resume_seek_is_not_an_error(monkeypatch):
    # Journal de la box de test : « Le Phare » : RuntimeError: Kodi is not playing any media file
    # (player.py) quand la vidéo s'arrêtait pendant le saut de la reprise.
    from raketa import player
    import xbmc
    logged, seeks = [], []

    class _Player(object):
        def isPlayingVideo(self):
            return True

        def getTime(self):
            return 3.0

        def seekTime(self, value):
            seeks.append(value)
            raise RuntimeError('Kodi is not playing any media file')

    class _Monitor(object):
        def abortRequested(self):
            return False

        def waitForAbort(self, seconds=0):
            return False
    monkeypatch.setattr(xbmc, 'Player', _Player, raising=False)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    monkeypatch.setattr(kodi, 'monitor', lambda: _Monitor())
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'log', lambda text, *a: logged.append(text))
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    player._seek_to(600)                       # ne lève rien
    assert seeks == [595] and any('arrêtée' in line for line in logged)


def test_skip_intro_on_a_stopped_video_is_quiet(monkeypatch):
    from raketa import router
    import xbmc

    class _Player(object):
        def getTime(self):
            return 30.0

        def seekTime(self, value):
            raise RuntimeError('Kodi is not playing any media file')
    monkeypatch.setattr(xbmc, 'Player', _Player, raising=False)
    remembered = []
    monkeypatch.setattr(router.player, '_playing_info', lambda: remembered.append('info') or {})
    router.skip_forward(85)                    # ne lève rien, et rien n'est retenu pour la série
    assert remembered == []
