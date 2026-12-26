# -*- coding: utf-8 -*-
"""2.16.6 : la recherche automatique de sous-titres ne doit plus afficher la fenêtre
« Searching… » d'a4kSubtitles au milieu de la vidéo (« elle gâche la vue »)."""
import json
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))

from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()

from raketa import subs, tracks  # noqa: E402

REAL_A4K_API = subs.a4k_api

LIB = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


class _Player(object):
    def __init__(self, playing='http://site/film.mp4'):
        self.playing = playing
        self.loaded = []

    def isPlayingVideo(self):
        return bool(self.playing)

    def getPlayingFile(self):
        return self.playing

    def setSubtitles(self, path):
        self.loaded.append(path)

    def showSubtitles(self, on):
        pass


class _Api(object):
    def __init__(self, rows, files, on_download=None):
        self.rows = rows
        self.files = files
        self.searched = []
        self.downloaded = []
        self.on_download = on_download

    def search(self, params):
        self.searched.append(params)
        return self.rows

    def download(self, row):
        self.downloaded.append(row['service_name'])
        if self.on_download:
            self.on_download(row)
        return self.files.get(row['service_name'], '')


def _env(monkeypatch, api, home=None, player=None, notes=None, rpc=None, builtins=None):
    home = home or _Home()
    notes = notes if notes is not None else []
    rpc = rpc if rpc is not None else []
    builtins = builtins if builtins is not None else []
    fake_kodi = types.SimpleNamespace(
        HOME=home, ADDON_ID='plugin.video.raketaflow', T=lambda n: '<%d>' % n + (' %s' * {32736: 2, 32737: 1}.get(n, 0)),
        has_addon=lambda addon_id: True, setting_bool=lambda key, default=False: default,
        setting_int=lambda key, default=0: default, get_setting=lambda key: '', setting=lambda key, d='': d,
        notify=lambda text, ms=0: notes.append(text), log=lambda *a, **k: None,
        jsonrpc=lambda method, params: rpc.append((method, params)) or {})
    fake_xbmc = types.SimpleNamespace(LOGWARNING=2, executebuiltin=builtins.append,
                                      getCondVisibility=lambda c: False)
    monkeypatch.setattr(subs, '_kodi', lambda: (fake_xbmc, fake_kodi))
    monkeypatch.setattr(subs, 'configure_a4k', lambda: True)
    monkeypatch.setattr(subs, 'a4k_api', lambda: api)
    monkeypatch.setitem(sys.modules, 'xbmcvfs', types.SimpleNamespace(exists=lambda p: bool(p),
                                                                    translatePath=lambda p: p))
    monkeypatch.setattr(tracks, 'language_name', lambda code: {'fre': 'français', 'eng': 'anglais'}.get(code, code))
    return home, notes, rpc, builtins


def _row(service, lang):
    return {'service_name': service, 'service': service, 'lang': lang, 'lang_code': lang[:2].lower(),
            'name': 'Film.%s.srt' % service, 'action_args': {'url': service}}


def test_api_rows_keep_my_language_first_then_the_second():
    rows = [_row('podnadpisi', 'English'), _row('opensubtitles', 'French'), _row('subdl', 'French'), {'bad': 1}]
    picked = subs.pick_results(subs.api_items(rows), 'fr')
    assert [p['row']['service_name'] for p in picked] == ['opensubtitles', 'subdl', 'podnadpisi']
    assert picked[0]['provider'] == 'OpenSubtitles' and picked[2]['provider'] == 'Podnapisi'


def test_the_service_thread_hands_the_search_to_an_addon_call(monkeypatch):
    # a4kSubtitles crée des xbmc.Player : jamais dans un fil du service, mais dans a=subsearch.
    home, notes, rpc, builtins = _env(monkeypatch, api=None)
    finder = subs.Auto()
    finder.player = _Player()
    finder._search_in_job(1, 'http://site/film.mp4', 'fr')
    job = json.loads(home.props[subs.SUBS_JOB])
    assert job['file'] == 'http://site/film.mp4' and job['lang'] == 'fr'
    assert builtins == ['RunPlugin(plugin://plugin.video.raketaflow/?a=subsearch&key=%s)' % job['key']]
    assert not rpc and not notes                              # rien cherché ni affiché dans le fil


def test_the_job_searches_through_the_api_without_any_window(monkeypatch):
    api = _Api([_row('podnadpisi', 'English'), _row('opensubtitles', 'French'), _row('subdl', 'French')],
               {'opensubtitles': '', 'subdl': '/tmp/Film.fr.srt', 'podnadpisi': '/tmp/Film.en.srt'})
    home, notes, rpc, builtins = _env(monkeypatch, api)
    player = _Player()
    monkeypatch.setattr(subs.Auto, '_player', lambda self: player)
    home.setProperty(subs.SUBS_JOB, json.dumps({'key': 'k1', 'file': player.playing, 'lang': 'fr'}))
    assert subs.run_search_job('k1')
    assert api.searched == [{'languages': 'French,English', 'preferredlanguage': 'French'}]
    assert api.downloaded == ['opensubtitles', 'subdl']       # le 1er n'a rien donné : le suivant
    assert player.loaded == ['/tmp/Film.fr.srt']
    assert not [call for call in rpc if call[0] == 'Files.GetDirectory']   # pas le protocole (sa fenêtre)
    assert notes == ['<32736> français SubDL']
    assert subs.SUBS_JOB not in home.props                    # fini : la clé est rendue
    assert json.loads(home.props[subs.SUBS_FOUND]) == [player.playing, '/tmp/Film.fr.srt']


def test_a_job_for_a_video_that_changed_stops_before_loading(monkeypatch):
    home = _Home()

    def next_video(row):                                      # une autre vidéo démarre pendant le téléchargement
        home.setProperty(subs.SUBS_JOB, json.dumps({'key': 'k2', 'file': 'other', 'lang': 'fr'}))

    api = _Api([_row('opensubtitles', 'French')], {'opensubtitles': '/tmp/a.srt'}, on_download=next_video)
    _home, notes, rpc, builtins = _env(monkeypatch, api, home=home)
    player = _Player()
    monkeypatch.setattr(subs.Auto, '_player', lambda self: player)
    home.setProperty(subs.SUBS_JOB, json.dumps({'key': 'k1', 'file': player.playing, 'lang': 'fr'}))
    assert not subs.run_search_job('k1')
    assert player.loaded == [] and notes == []
    assert json.loads(home.props[subs.SUBS_JOB])['key'] == 'k2'   # la recherche suivante garde sa clé
    assert not subs.run_search_job('k1')                       # vieille clé : rien


def test_without_the_api_the_old_kodi_protocol_still_works(monkeypatch):
    home, notes, rpc, builtins = _env(monkeypatch, api=None)

    def jsonrpc(method, params):
        rpc.append(params['directory'])
        if 'action=search' in params['directory']:
            return {'files': [{'label': 'French', 'file': 'plugin://service.subtitles.a4ksubtitles/?action=download&service_name=subdl'}]}
        return {'files': [{'file': '/tmp/p.srt'}]}

    subs._kodi()[1].jsonrpc = jsonrpc
    player = _Player()
    monkeypatch.setattr(subs.Auto, '_player', lambda self: player)
    home.setProperty(subs.SUBS_JOB, json.dumps({'key': 'k1', 'file': player.playing, 'lang': 'fr'}))
    assert subs.run_search_job('k1')
    assert player.loaded == ['/tmp/p.srt'] and len(rpc) == 2


def test_a_new_video_cancels_the_previous_search(monkeypatch):
    home, notes, rpc, builtins = _env(monkeypatch, api=None)
    home.setProperty(subs.SUBS_JOB, json.dumps({'key': 'old', 'file': 'x', 'lang': 'fr'}))
    finder = subs.Auto()
    monkeypatch.setattr(finder, '_run', lambda token, info: None)
    finder.start({})
    assert subs.SUBS_JOB not in home.props


def test_a4k_api_silences_its_own_bubbles_and_leaves_its_plugin_calls_normal(monkeypatch, tmp_path):
    pkg = tmp_path / 'a4kSubtitles'
    pkg.mkdir()
    (pkg / '__init__.py').write_text('')
    (pkg / 'api.py').write_text(
        'import os, types\n'
        'class A4kSubtitlesApi(object):\n'
        '    def __init__(self):\n'
        '        os.environ["A4KSUBTITLES_API_MODE"] = "{}"\n'
        '        self.core = types.SimpleNamespace(kodi=types.SimpleNamespace(notification=lambda *a: 1/0))\n')
    _env(monkeypatch, api=None)
    monkeypatch.setitem(sys.modules, 'xbmcaddon', types.SimpleNamespace(
        Addon=lambda addon_id: types.SimpleNamespace(getAddonInfo=lambda key: str(tmp_path))))
    monkeypatch.setitem(sys.modules, 'xbmcvfs', types.SimpleNamespace(translatePath=lambda p: p))
    monkeypatch.delitem(sys.modules, 'a4kSubtitles', raising=False)
    monkeypatch.delitem(sys.modules, 'a4kSubtitles.api', raising=False)
    monkeypatch.setattr(sys, 'path', list(sys.path))
    client = REAL_A4K_API()
    assert client is not None
    client.core.kodi.notification('IMDB ID is not provided')    # plus d'erreur : bulle coupée
    assert 'A4KSUBTITLES_API_MODE' not in os.environ
    assert sys.path[-1] == str(tmp_path)                        # à la fin : nos modules d'abord


def test_the_service_thread_never_runs_a4k_itself():
    text = open(os.path.join(LIB, 'subs.py'), encoding='utf-8').read()
    run = text[text.index('    def _run(self, token, info, voice='):text.index('    def _known(')]
    assert 'self.search(' not in run and '_search_in_job' in run
    router = open(os.path.join(LIB, 'router.py'), encoding='utf-8').read()
    assert "action == 'subsearch'" in router and 'subs.run_search_job(' in router
