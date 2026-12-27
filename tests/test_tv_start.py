# -*- coding: utf-8 -*-
"""Tests 2.6.2 (sans Kodi) : TV de Kodi jamais bloquée sur « PVR manager is starting up »,
instances vides d'IPTV Simple, rapport des arrêts brusques de Kodi.  python3 -m pytest tests"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import crashwatch, iptv, iptvkodi, kodi  # noqa: E402

KODI_DEFAULT = '''<settings version="2">
    <setting id="kodi_addon_instance_name" default="true" />
    <setting id="kodi_addon_instance_enabled" default="true">true</setting>
    <setting id="m3uPathType" default="true">1</setting>
    <setting id="m3uPath" default="true" />
    <setting id="m3uUrl" default="true" />
</settings>
'''
OWN_LIST = KODI_DEFAULT.replace('<setting id="m3uUrl" default="true" />',
                                '<setting id="m3uUrl">http://fournisseur.example/liste.m3u</setting>')


def _texts(monkeypatch):
    fake = lambda number: '<%d>' % number + (' %s' if number in (33171, 33172, 33173, 33452) else '')  # noqa: E731
    monkeypatch.setattr(kodi, 'T', fake)
    monkeypatch.setattr(crashwatch, 'T', fake)


# --- Instances d'IPTV Simple --------------------------------------------------------------------

def test_kodi_default_instance_has_no_list_but_a_real_one_has():
    assert not iptv.instance_has_list(KODI_DEFAULT)
    assert iptv.instance_has_list(OWN_LIST)
    assert iptv.instance_has_list(KODI_DEFAULT.replace('<setting id="m3uPath" default="true" />',
                                                       '<setting id="m3uPath">/sdcard/liste.m3u</setting>'))


def test_disable_instance_switches_it_off_and_keeps_the_rest():
    off = iptv.disable_instance(KODI_DEFAULT)
    assert '<setting id="kodi_addon_instance_enabled">false</setting>' in off
    assert off.count('kodi_addon_instance_enabled') == 1 and 'm3uPathType' in off
    bare = '<settings version="2">\n    <setting id="m3uUrl" />\n</settings>\n'
    assert '<setting id="kodi_addon_instance_enabled">false</setting>\n</settings>' in iptv.disable_instance(bare)


class _Pvr(object):
    """IPTV Simple factice : dossier de réglages et état allumé / éteint."""

    def __init__(self, tmp_path, monkeypatch, enabled=True, channels=False, own=False, has_tv=False):
        self.folder = tmp_path / 'pvr'
        self.folder.mkdir()
        self.m3u = tmp_path / 'raketa.m3u'
        self.m3u.write_text('#EXTM3U\n' + ('#EXTINF:-1,Chaîne\nhttp://x/1.m3u8\n' if channels else ''))
        self.enabled = enabled
        self.calls = []
        if own:
            (self.folder / 'instance-settings-1.xml').write_text(OWN_LIST)
        monkeypatch.setattr(iptvkodi, '_paths', lambda: (str(self.m3u), str(tmp_path / 'report.json')))
        monkeypatch.setattr(iptvkodi.xbmcvfs, 'translatePath', lambda path: str(self.folder) + '/', raising=False)
        monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility', lambda cond: (
            (has_tv and 'HasTVChannels' in cond) or ('AddonIsEnabled' in cond and self.enabled)), raising=False)
        monkeypatch.setattr(iptvkodi.xbmc, 'sleep', lambda ms: None, raising=False)
        monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: True)
        monkeypatch.setattr(kodi, 'addon_enabled', lambda addon_id: self.enabled)
        monkeypatch.setattr(kodi, 'jsonrpc', self.jsonrpc)
        monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
        monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))

    def jsonrpc(self, method, params=None):
        self.calls.append((method, params))
        if method == 'Addons.SetAddonEnabled':
            self.enabled = params['enabled']
        return 'OK'

    def toggles(self):
        return [p['enabled'] for m, p in self.calls if m == 'Addons.SetAddonEnabled']

    def file(self, number):
        return (self.folder / ('instance-settings-%d.xml' % number)).read_text()


def test_tv_is_switched_off_while_no_channel_is_ready(tmp_path, monkeypatch):
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True, channels=False)
    assert iptvkodi.tv_gate() is True
    assert pvr.toggles() == [False] and not pvr.enabled
    assert iptvkodi.tv_gate() is False and pvr.toggles() == [False]      # déjà éteint : rien


def test_tv_stays_on_with_channels_an_own_list_or_channels_in_kodi(tmp_path, monkeypatch):
    monkeypatch.setattr(iptvkodi, '_pvr_uses', lambda m3u_path, guide='': True)   # liste déjà lue
    for index, kwargs in enumerate((dict(channels=True), dict(own=True), dict(has_tv=True))):
        folder = tmp_path / str(index)
        folder.mkdir()
        pvr = _Pvr(folder, monkeypatch, enabled=True, **kwargs)
        assert iptvkodi.tv_gate() is False and pvr.toggles() == [] and pvr.enabled


def test_ready_channels_that_the_tv_does_not_read_are_repaired_once(tmp_path, monkeypatch):
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True, channels=True)
    (tmp_path / 'report.json').write_text(json.dumps({'epg': 'http://guide.example/epg.xml', 'guide_local': ''}))
    monkeypatch.setattr(iptvkodi, '_tv_playing', lambda: False)
    (pvr.folder / 'instance-settings-1.xml').write_text(KODI_DEFAULT)      # instance vide, liste prête
    assert iptvkodi.tv_gate() is False
    assert '>Raketa TV<' in pvr.file(1) and str(pvr.m3u) in pvr.file(1) and 'epg.xml' in pvr.file(1)
    assert pvr.toggles() == [False, True]
    iptvkodi.tv_gate()                                                   # déjà bon : plus rien
    assert pvr.toggles() == [False, True]


def test_scan_start_switches_the_stuck_tv_off(tmp_path, monkeypatch):
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True, channels=False)
    monkeypatch.setattr(iptvkodi, 'configured_sources', lambda: [('Liste', 'http://x/l.m3u')])
    monkeypatch.setattr(iptvkodi, 'load_checkpoint', lambda: {})

    class _Stop(Exception):
        pass

    def stop(*args, **kwargs):
        raise _Stop()
    monkeypatch.setattr(iptvkodi, 'ScanScreen', stop)
    try:
        iptvkodi._iptv_scan(background=True)
    except _Stop:
        pass
    assert pvr.toggles() == [False]


def test_configure_takes_over_the_empty_instance_kodi_created(tmp_path, monkeypatch):
    pvr = _Pvr(tmp_path, monkeypatch, enabled=False)
    (pvr.folder / 'instance-settings-1.xml').write_text(KODI_DEFAULT)
    assert iptvkodi.configure_pvr('/box/raketa.m3u', '')
    text = pvr.file(1)
    assert '>Raketa TV<' in text and '/box/raketa.m3u' in text
    assert not (pvr.folder / 'instance-settings-2.xml').exists()
    assert pvr.toggles() == [True]                     # éteint avant : un seul démarrage de la TV


def test_configure_keeps_an_own_list_and_switches_off_other_empty_instances(tmp_path, monkeypatch):
    pvr = _Pvr(tmp_path, monkeypatch, enabled=True)
    (pvr.folder / 'instance-settings-1.xml').write_text(OWN_LIST)
    (pvr.folder / 'instance-settings-2.xml').write_text(
        KODI_DEFAULT.replace('default="true" />', '>Raketa TV</setting>', 1)
        .replace('<setting id="m3uPath" default="true" />', '<setting id="m3uPath">/old.m3u</setting>'))
    (pvr.folder / 'instance-settings-3.xml').write_text(KODI_DEFAULT)
    assert iptvkodi.configure_pvr('/box/raketa.m3u', 'http://guide.example/epg.xml')
    assert pvr.file(1) == OWN_LIST                     # la liste de l'utilisateur n'est jamais touchée
    assert '/box/raketa.m3u' in pvr.file(2) and 'epg.xml' in pvr.file(2)
    assert '<setting id="kodi_addon_instance_enabled">false</setting>' in pvr.file(3)
    assert pvr.toggles() == [False, True]              # allumé avant : redémarré pour relire


# --- Arrêts brusques de Kodi --------------------------------------------------------------------

LOG_CLEAN = ['2026-12-13 15:26:04.838 T:1 info <general>: unload sections\n',
             '2026-12-13 15:26:04.850 T:1 info <general>: Exiting the application...\n']
LOG_ERRORS = ['2026-12-13 21:02:01.000 T:2 info <general>: [plugin.video.raketaflow] Analyse TV\n',
              '2026-12-13 21:02:02.000 T:3 error <general>: CCurlFile::Open - Failed: Timeout\n',
              '2026-12-13 21:02:03.000 T:4 info <general>: PVR Manager: Starting\n']
LOG_SILENT = ['2026-12-13 21:02:01.000 T:2 info <general>: [plugin.video.raketaflow] Analyse TV\n',
              '2026-12-13 21:02:03.000 T:4 info <general>: PVR Manager: Starting\n']


def test_normal_exit_or_no_running_session_gives_no_report(monkeypatch):
    _texts(monkeypatch)
    assert crashwatch.analyse(LOG_CLEAN, {'running': True, 'beat': 1}) == []
    assert crashwatch.analyse(LOG_ERRORS, {'running': False}) == []
    assert crashwatch.analyse(LOG_ERRORS, {}) == []


def test_sudden_stop_report_gives_what_ran_memory_and_errors(monkeypatch):
    _texts(monkeypatch)
    report = crashwatch.analyse(LOG_ERRORS, {'running': True, 'beat': 1765659720, 'free_mb': 61,
                                             'doing': 'Analyse des chaînes'})
    text = '\n'.join(report)
    assert report[0].startswith('<33171>')
    assert '<33172> Analyse des chaînes' in text and '<33173> 61' in text
    assert '<33175>' in text and 'CCurlFile::Open - Failed' in text and '<33174>' not in text
    assert 'PVR Manager: Starting' in text                       # dernières lignes du journal


def test_old_errors_from_the_start_of_the_session_are_left_out(monkeypatch):
    _texts(monkeypatch)
    log = ['2026-12-13 20:00:00.000 T:1 error <general>: (VDPAU) unable to init VDPAU\n'] + LOG_SILENT
    text = '\n'.join(crashwatch.analyse(log, {'running': True, 'beat': 1}))
    assert 'VDPAU' not in text.split('<33176>')[0] and '<33174>' in text


def test_sudden_stop_without_error_points_to_android_memory(monkeypatch):
    _texts(monkeypatch)
    text = '\n'.join(crashwatch.analyse(LOG_SILENT, {'running': True, 'beat': 1}))
    assert '<33174>' in text and '<33175>' not in text


def _watch_files(tmp_path, monkeypatch, old_log):
    monkeypatch.setattr(crashwatch, '_flag_path', lambda: str(tmp_path / 'session.json'))
    monkeypatch.setattr(crashwatch, 'report_path', lambda: str(tmp_path / 'last_stop.txt'))
    monkeypatch.setattr(crashwatch, 'quiet_path', lambda: str(tmp_path / 'last_stop.quiet'))
    monkeypatch.setattr(crashwatch, '_old_log_lines', lambda: old_log)
    monkeypatch.setattr(crashwatch, 'free_mb', lambda: 180)
    monkeypatch.setattr(crashwatch, 'doing_now', lambda: 'Accueil')
    told = []
    monkeypatch.setattr(kodi, 'notify', lambda text, ms=0: told.append(text))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi.ADDON, 'getAddonInfo', lambda key: '2.6.2', raising=False)
    _texts(monkeypatch)
    return told


def test_start_beat_stop_cycle(tmp_path, monkeypatch):
    told = _watch_files(tmp_path, monkeypatch, LOG_SILENT)
    assert crashwatch.start(now=100) is False and told == []        # premier démarrage : rien
    flag = json.loads((tmp_path / 'session.json').read_text())
    assert flag['running'] and flag['started'] == 100
    crashwatch.beat(now=160)
    flag = json.loads((tmp_path / 'session.json').read_text())
    assert flag['beat'] == 160 and flag['free_mb'] == 180 and flag['doing'] == 'Accueil'
    crashwatch.stop()
    assert crashwatch.start(now=200) is False and told == []        # arrêt normal : rien à dire


def test_start_after_sudden_stop_reports_once(tmp_path, monkeypatch):
    told = _watch_files(tmp_path, monkeypatch, LOG_SILENT)
    from raketa import recover
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: False if key == 'crash_clean' else default)
    assert recover.after_crash({}) == []          # nettoyage coupé : l'ancien message reste
    crashwatch.start(now=100)
    crashwatch.beat(now=160)                                         # puis Kodi est tué : pas de stop()
    assert crashwatch.start(now=300) is True and told == ['<33170>']
    assert '<33174>' in crashwatch.last_report() and '<33173> 180' in crashwatch.last_report()
    crashwatch.stop()
    assert crashwatch.start(now=400) is False and told == ['<33170>']


def test_scan_waits_while_memory_is_almost_full(monkeypatch):
    free = {'mb': 60}
    monkeypatch.setattr(crashwatch, 'free_mb', lambda: free['mb'])
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    assert iptvkodi._memory_tight(clock=lambda: 10) is True
    free['mb'] = 400
    assert iptvkodi._memory_tight(clock=lambda: 40) is False
    free['mb'] = 0                                                   # Kodi ne donne rien : on n'attend pas
    assert iptvkodi._memory_tight() is False


# --- Menu TV quand l'add-on TV est éteint -------------------------------------------------------

def _tv_wait_env(monkeypatch, scanning=False, channels=False):
    seen = {'ok': [], 'builtin': [], 'scan': [], 'gate': 0}
    monkeypatch.setattr(iptvkodi, '_scan_running', lambda: scanning)
    monkeypatch.setattr(iptvkodi, 'has_channels', lambda m3u_path=None: channels)
    monkeypatch.setattr(iptvkodi, 'tv_gate', lambda: seen.__setitem__('gate', seen['gate'] + 1))
    monkeypatch.setattr(iptvkodi, '_paths', lambda: ('/liste.m3u', '/rapport.json'))
    monkeypatch.setattr(iptvkodi, '_pvr_uses', lambda m3u_path, guide='': True)
    monkeypatch.setattr(iptvkodi, 'iptv_scan', lambda **kw: seen['scan'].append(kw))
    monkeypatch.setattr(iptvkodi, 'T', lambda number: '<%d>' % number + (' %s' if number == 33180 else ''))

    class _Dialog(object):
        def ok(self, heading, text):
            seen['ok'].append(text)
    monkeypatch.setattr(iptvkodi.xbmcgui, 'Dialog', _Dialog, raising=False)

    class _Monitor(object):
        def waitForAbort(self, seconds):
            return False
    monkeypatch.setattr(iptvkodi.xbmc, 'Monitor', _Monitor, raising=False)
    monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility', lambda cond: True, raising=False)
    monkeypatch.setattr(iptvkodi.xbmc, 'executebuiltin', lambda text, *a: seen['builtin'].append(text), raising=False)
    monkeypatch.setattr(kodi.HOME, 'getProperty', lambda key: 'Test des chaînes : 6/1200  ·  4 %', raising=False)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    return seen


def test_tv_menu_during_a_scan_says_where_it_is(monkeypatch):
    seen = _tv_wait_env(monkeypatch, scanning=True)
    assert iptvkodi.tv_wait('TVChannels') == 'scanning'
    assert seen['ok'] == ['<33180> Test des chaînes : 6/1200  ·  4 %'] and seen['builtin'] == []


def test_tv_menu_with_ready_channels_repairs_and_opens_the_asked_window(monkeypatch):
    seen = _tv_wait_env(monkeypatch, channels=True)
    assert iptvkodi.tv_wait('TVGuide') == 'opened'
    assert seen['gate'] == 1 and seen['builtin'] == ['ActivateWindow(TVGuide)']
    assert iptvkodi.tv_wait('Settings') == 'opened' and seen['builtin'][-1] == 'ActivateWindow(TVChannels)'


def test_tv_menu_without_any_channel_offers_lists_or_starts_the_scan(monkeypatch):
    seen = _tv_wait_env(monkeypatch)
    monkeypatch.setattr(iptvkodi, 'pvr_has_own_list', lambda: False)
    assert iptvkodi.tv_wait() == 'scan'
    assert seen['scan'] == [{'background': True, 'interactive': True}] and seen['ok'] == []


def test_menu_opens_kodi_tv_only_when_a_tv_add_on_runs():
    # Guide TV : tuile « Explorer » de l'accueil (minuteur raketa_goto) depuis le menu court
    folder = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
    text = ''.join(open(os.path.join(folder, name), encoding='utf-8').read()
                   for name in ('Includes_Sections.xml', 'Timers.xml'))
    # TV allumée mais vide (extension ou module éteint après une erreur) : réparée par l'extension
    assert ('<onclick condition="System.HasPVRAddon + PVR.HasTVChannels">ActivateWindow(TVChannels)'
            '</onclick>') in text
    assert ('<onclick condition="!System.HasPVRAddon | !PVR.HasTVChannels">RunPlugin(plugin://'
            'plugin.video.raketaflow/?a=tv_wait&amp;window=TVChannels)</onclick>') in text
    assert 'a=tv_wait&amp;window=TVChannels' in text and 'a=tv_wait&amp;window=TVGuide' in text
    assert '<onclick>ActivateWindow(TVChannels)</onclick>' not in text


def test_tv_reminder_cancel_really_cancels():
    # Kodi 21 lit le « Annuler » d'un rappel de chaîne IPTV Simple (2e choix) comme
    # « Enregistrer » : sans vrai enregistrement, il recrée le même rappel, qui revient.
    # Le skin cache ce bouton et met à sa place un « Annuler » qui passe par Retour.
    import xml.etree.ElementTree as ET
    base = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
    tree = ET.parse(os.path.join(base, 'DialogConfirm.xml'))
    buttons = {c.get('id'): c for c in tree.iter('control') if c.get('type') == 'button'}
    assert buttons['11'].findtext('visible') == '!$EXP[RaketaReminderCancel]'
    cancel = buttons['14']
    assert cancel.findtext('onclick') == 'Action(Back)'
    assert cancel.findtext('label') == '$LOCALIZE[222]'
    assert cancel.findtext('visible') == '$EXP[RaketaReminderCancel]'
    order = [c.get('id') or (c.find('param').get('value') if c.find('param') is not None else None)
             for c in tree.find(".//control[@id='9000']")]
    assert order.index('10') < order.index('14')          # « Regarder », puis « Annuler »
    includes = open(os.path.join(base, 'Includes.xml'), encoding='utf-8').read()
    assert ('<expression name="RaketaReminderCancel">Window.IsVisible(progressdialog) + '
            'String.IsEqual(Control.GetLabel(11),$LOCALIZE[222])</expression>') in includes
    # l'écran de chargement des liens ne recouvre jamais un rappel
    assert '!String.IsEqual(Control.GetLabel(1),$LOCALIZE[19312])</expression>' in includes
