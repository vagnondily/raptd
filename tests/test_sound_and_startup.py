# -*- coding: utf-8 -*-
"""Tests 2.6 (sans Kodi) : calage du son, progression de la recherche, analyse TV reprise,
accueil préparé au démarrage.  python3 -m pytest tests"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import audiosync  # noqa: E402


class _FakeKodi(object):
    """Réglages de l'extension, réglages de Kodi et lecteur, en mémoire."""

    def __init__(self, ours=None, kodi_settings=None, delay=0.0, playing=True):
        self.ours = dict(ours or {})
        self.kodi = dict(kodi_settings or {})
        self.delay = delay
        self.playing = playing
        self.calls = []

    def setting(self, key, default=''):
        value = self.ours.get(key, '')
        return value if value != '' else default

    def setting_bool(self, key, default=False):
        value = self.ours.get(key, '')
        return default if value == '' else value == 'true'

    def set_setting(self, key, value):
        self.ours[key] = value

    def jsonrpc(self, method, params=None):
        self.calls.append((method, params))
        if method == 'Player.GetActivePlayers':
            return [{'playerid': 1, 'type': 'video'}] if self.playing else []
        if method == 'Player.GetAudioDelay':
            return {'offset': self.delay}
        if method == 'Player.SetAudioDelay':
            self.delay = params['offset']
            return 'OK'
        if method == 'Settings.GetSettingValue':
            return {'value': self.kodi.get(params['setting'])}
        if method == 'Settings.SetSettingValue':
            self.kodi[params['setting']] = params['value']
            return True
        if method == 'Settings.GetSettings':
            return {'settings': [{'id': 'audiooutput.streamsilence', 'options': [
                {'value': 153722867}, {'value': 0}, {'value': 1}, {'value': 2}]}]}
        return None


def _use(monkeypatch, fake):
    for name in ('setting', 'setting_bool', 'set_setting', 'jsonrpc'):
        monkeypatch.setattr(audiosync.kodi, name, getattr(fake, name))
    monkeypatch.setattr(audiosync.kodi, 'log', lambda *a, **k: None)
    texts = {33148: 'Son à l’heure', 33149: 'Son %s s plus tôt', 33150: 'Son %s s plus tard'}
    monkeypatch.setattr(audiosync, 'T', lambda key: texts.get(key, str(key)))


# --- Calage du son ---------------------------------------------------------------------------------

def test_offset_is_kept_on_kodi_steps_and_limits():
    assert audiosync.clamp(260) == 250 and audiosync.clamp(-13) == -25 and audiosync.clamp('') == 0
    assert audiosync.clamp(99999) == audiosync.LIMIT_MS and audiosync.clamp(-99999) == -audiosync.LIMIT_MS


def test_offset_is_described_in_plain_words(monkeypatch):
    _use(monkeypatch, _FakeKodi())
    assert audiosync.describe(0) == 'Son à l’heure'
    assert audiosync.describe(250) == 'Son 0,25 s plus tôt'
    assert audiosync.describe(-1000) == 'Son 1 s plus tard'


def test_kept_offset_replaces_the_one_kodi_remembered_for_the_file(monkeypatch):
    fake = _FakeKodi(ours={'audio_offset_ms': '300'}, delay=-0.1)
    _use(monkeypatch, fake)
    assert audiosync.apply_to_player()
    assert fake.delay == 0.3                       # positif : l'image attend, le son arrive plus tôt
    fake.calls[:] = []
    assert not audiosync.apply_to_player()        # déjà bon : rien à refaire
    assert not [c for c in fake.calls if c[0] == 'Player.SetAudioDelay']


def test_no_video_no_change(monkeypatch):
    fake = _FakeKodi(ours={'audio_offset_ms': '300'}, playing=False)
    _use(monkeypatch, fake)
    assert not audiosync.apply_to_player()


def test_audio_output_is_tuned_once_and_user_choices_stay(monkeypatch):
    fake = _FakeKodi(kodi_settings={'audiooutput.streamsilence': 1, 'audiooutput.processquality': 30,
                                    'lookandfeel.soundskin': 'resource.uisounds.kodi'})
    _use(monkeypatch, fake)
    changes = audiosync.tune_output(light=True)
    assert fake.kodi['audiooutput.streamsilence'] == 153722867        # « Toujours »
    assert fake.kodi['audiooutput.processquality'] == 20
    assert fake.kodi['lookandfeel.soundskin'] == ''                   # clics coupés par défaut
    assert len(changes) == 3
    # Plus tard l'utilisateur remet les clics et la sortie « 1 minute » dans Kodi : on n'y touche plus.
    fake.kodi.update({'audiooutput.streamsilence': 1, 'lookandfeel.soundskin': 'resource.uisounds.kodi'})
    assert audiosync.tune_output(light=True) == []
    assert fake.kodi['lookandfeel.soundskin'] == 'resource.uisounds.kodi'
    # « Remettre les réglages conseillés » : tout est reposé.
    audiosync.tune_output(light=True, force=True)
    assert fake.kodi['audiooutput.streamsilence'] == 153722867


def test_navigation_sounds_follow_our_setting(monkeypatch):
    fake = _FakeKodi(kodi_settings={'lookandfeel.soundskin': 'resource.uisounds.custom'})
    _use(monkeypatch, fake)
    audiosync.apply_nav_sounds()
    assert fake.kodi['lookandfeel.soundskin'] == ''
    fake.ours['nav_sounds'] = 'true'
    audiosync.apply_nav_sounds()
    assert fake.kodi['lookandfeel.soundskin'] == 'resource.uisounds.custom'   # leurs sons d'avant


def test_sync_test_video_is_shipped():
    path = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'media',
                        'synctest.mp4')
    assert os.path.getsize(path) < 200 * 1024


# --- Recherche des liens : ce qui se fait, en clair, avec un pourcentage -------------------------



class _QuietPlayer(object):
    """xbmc.Player factice que player.py peut dériver : rien ne joue."""

    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


if not isinstance(sys.modules['xbmc'].__dict__.get('Player'), type):
    sys.modules['xbmc'].Player = _QuietPlayer
from raketa import crawler, player, sources, vstream  # noqa: E402


def test_site_names_are_readable():
    assert crawler.site_label({'params': {'sourceName': 'french_stream'}}) == 'French Stream'
    assert crawler.site_label({'params': {'site': 'coflix-com'}}) == 'Coflix'
    assert crawler.site_label({'params': {'sourceName': 'ADKami'}}) == 'ADKami'
    assert crawler.site_label({}) == ''


def _hoster(label, host):
    return {'label': label, 'path': vstream.url(site='cHosterGui', function='play', realHoster=host),
            'folder': False}


def test_search_names_the_sites_and_its_percentage_only_goes_up():
    search = vstream.search_url('Dune', vstream.CAT_MOVIES)
    found = [vstream.url(site=s, function='show', sourceName=s, key=s) for s in ('coflix', 'french_stream', 'zt')]
    tree = {search: [{'label': 'Dune (2021)', 'path': p, 'folder': True} for p in found]}
    for p in found:
        tree[p] = [_hoster('Dune [1080p] VF', 'voe')]
    seen = []

    def lister(path):
        if path != search:
            time.sleep(0.15)          # un site qui met un peu de temps : il doit s'afficher à l'écran
        return [dict(i) for i in tree.get(path, [])]

    crawler.find_sources(crawler.Work('movie', 'Dune', year=2021), lister, sources.Prefs(), parallel=1,
                         sleep=lambda s: time.sleep(0.03),
                         progress=lambda text, pct: seen.append((text, pct)),
                         texts=('Recherche de « %s »', 'Analyse des sites : %d/%d', '%d sources prêtes',
                                'Recherche sur %s'))
    texts = [t for t, _ in seen]
    pcts = [p for _, p in seen]
    assert texts[0] == 'Recherche de « Dune »'
    assert any('Analyse des sites : 1/3' in t for t in texts)
    assert any('sources prêtes' in t for t in texts)
    assert any('Recherche sur Coflix' in t or 'Recherche sur French Stream' in t for t in texts)
    assert pcts == sorted(pcts) and pcts[0] >= 0 and pcts[-1] <= 90


def test_loading_screen_gets_text_percentage_and_step(monkeypatch):
    props = {}
    monkeypatch.setattr(player.kodi.HOME, 'setProperty', lambda k, v: props.__setitem__(k, v), raising=False)
    assert player.set_progress('Recherche sur Coflix', 42.7) == 42
    assert props['raketa.loading.pct'] == '42 %' and props['raketa.loading.step'] == '2'
    assert player.set_progress('x', 3)  == 3 and props['raketa.loading.step'] == '1'
    assert player.set_progress('x', 130) == 100 and props['raketa.loading.step'] == '3'
    assert player.set_progress('x', 50, step=3) == 50 and props['raketa.loading.step'] == '3'


# --- Analyse des chaînes : reprise après coupure, réseau perdu, box en veille ---------------------

from raketa import iptv, iptvkodi  # noqa: E402


def _chans(n):
    return [{'name': 'Chaîne %d' % i, 'url': 'https://tv.example/%d.m3u8' % i, 'source': 'mg'} for i in range(n)]


def test_resumed_scan_only_tests_what_is_missing():
    channels = _chans(5)
    channels[0]['probe'] = {'ok': True, 'height': 720}
    channels[1]['probe'] = {'ok': False, 'error': '404'}
    tested, seen = [], []
    iptv.probe_all(channels, workers=1, progress=lambda d, t: seen.append((d, t)),
                   test=lambda c, timeout: tested.append(c['name']) or {'ok': True, 'height': 1080})
    assert tested == ['Chaîne 2', 'Chaîne 3', 'Chaîne 4']
    assert seen[0] == (2, 5) and seen[-1] == (5, 5)
    assert channels[0]['probe']['height'] == 720


def test_channels_failed_during_a_network_cut_are_tested_again():
    channels = _chans(30)
    state = {'net': True, 'checks': 0, 'changes': [], 'cut': False}

    def test(channel, timeout):
        index = int(channel['url'].split('/')[-1].split('.')[0])
        if index == 3 and not state['cut']:
            state['net'] = False           # la télé s'éteint : plus de réseau
            state['cut'] = True
        if not state['net']:
            return {'ok': False, 'error': 'timed out'}
        return {'ok': True, 'height': 720}

    def online():
        state['checks'] += 1
        if state['checks'] >= 3:
            state['net'] = True            # la box se réveille
        return state['net']

    iptv.probe_all(channels, workers=1, test=test, online=online, sleep=lambda s: None,
                   offline_changed=lambda off: state['changes'].append(off))
    assert all(c['probe']['ok'] for c in channels)       # aucune chaîne jugée morte à tort
    assert state['changes'] == [True, False]


def test_real_dead_channels_stay_dead_when_the_network_is_fine():
    channels = _chans(20)
    iptv.probe_all(channels, workers=1, test=lambda c, t: {'ok': False, 'error': 'timed out'},
                   online=lambda: True, sleep=lambda s: None)
    assert all('probe' in c and not c['probe']['ok'] for c in channels)


def test_a_test_that_spanned_a_sleep_is_done_again():
    channels = _chans(2)
    ticks = iter([0, 500, 600, 601, 700, 701])       # le 1er test « dure » 500 s : la box dormait
    calls = []
    iptv.probe_all(channels, workers=1, timeout=8, clock=lambda: next(ticks),
                   test=lambda c, t: calls.append(c['name']) or {'ok': True})
    assert calls == ['Chaîne 0', 'Chaîne 0', 'Chaîne 1']


def test_http_errors_and_bad_content_are_not_network_failures():
    assert iptv.network_failure({'ok': False, 'error': 'timed out'})
    assert iptv.network_failure({'ok': False, 'error': '[Errno -3] Temporary failure in name resolution'})
    assert not iptv.network_failure({'ok': False, 'error': '404'})
    assert not iptv.network_failure({'ok': False, 'error': 'pas une vidéo'})
    assert not iptv.network_failure({'ok': True})


def test_scan_progress_is_saved_and_restored(tmp_path):
    path = str(tmp_path / 'scan_progress.json')
    channels = _chans(4)
    channels[0]['probe'] = {'ok': True, 'height': 1080}
    channels[2]['probe'] = {'ok': False, 'error': '403'}
    assert iptvkodi.save_checkpoint(channels, [('mg', 'https://iptv-org.github.io/iptv/countries/mg.m3u')],
                                    resumes=1, path=path, now=1000) == 2
    data = iptvkodi.load_checkpoint(path, now=1000 + 3600)
    assert data['pending'] and data['resumes'] == 1
    fresh = _chans(5)
    assert iptvkodi.restore_probes(fresh, data) == 2
    assert fresh[0]['probe']['height'] == 1080 and 'probe' not in fresh[1]
    assert iptvkodi.load_checkpoint(path, now=1000 + 3 * 86400) == {}     # trop vieux : on repart de zéro
    iptvkodi.clear_checkpoint(path)
    assert iptvkodi.load_checkpoint(path) == {}


# --- Accueil préparé pendant l'écran d'ouverture --------------------------------------------------

def test_dead_tv_server_is_not_mistaken_for_a_lost_connection(monkeypatch):
    # Le serveur d'une liste tombe en panne mais Internet marche : l'analyse ne doit pas attendre
    # son retour indéfiniment. Si plus rien ne répond, la box est vraiment hors ligne.
    reachable = {'raw.githubusercontent.com'}
    tried = []

    class _Sock(object):
        def close(self):
            pass

    def connect(target, timeout):
        tried.append(target[0])
        if target[0] in reachable:
            return _Sock()
        raise OSError('refusé')
    monkeypatch.setattr(iptvkodi.socket, 'create_connection', connect)
    online = iptvkodi.network_check([('mg', 'http://tv.example.mg/list.m3u')])
    assert online() is True
    assert tried[0] == 'tv.example.mg'                  # le serveur de la liste d'abord
    reachable.clear()
    online = iptvkodi.network_check([('mg', 'http://tv.example.mg/list.m3u')])
    assert online() is False
    assert iptvkodi.network_check([('box', '/sdcard/tv.m3u')])() is True   # liste sur la box

from raketa import catalog, perf  # noqa: E402


def test_home_rows_match_the_skin_home_section():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'tools'))
    import gen_sections
    home = [path for _, path, _ in dict((s[0], s[3]) for s in gen_sections.SECTIONS)['home']]
    kids = [path for _, path, _ in gen_sections.KIDS_SECTIONS['home']]
    ids = lambda paths: [p.split('id=')[1].split('&')[0] for p in paths if 'a=row&id=' in p]
    assert list(catalog.HOME_ROWS) == ids(home)
    assert list(catalog.KIDS_HOME_ROWS) == ids(kids)


def test_background_order_is_home_then_menu_sections():
    order = catalog.warm_order()
    assert order[:len(catalog.HOME_ROWS)] == list(catalog.HOME_ROWS)
    assert sorted(order) == sorted(r for r in catalog.ROWS if not r.startswith('kids_'))
    first = {prefix: next(i for i, r in enumerate(order) if r.startswith(prefix)) for prefix in ('movies_', 'series_', 'anime_')}
    assert first['movies_'] < first['series_'] < first['anime_']
    assert any(r.startswith('kids_') for r in catalog.warm_order(with_kids_rows=True))
    assert catalog.warm_order(kids=True)[:len(catalog.KIDS_HOME_ROWS)] == list(catalog.KIDS_HOME_ROWS)


def _boot(monkeypatch, states, fetch, **kw):
    monkeypatch.setattr(perf, 'T', lambda key: 'Accueil : %d/%d')
    seen = []
    result = perf.boot_warm(report=lambda text, pct: seen.append((text, pct)), fetch=fetch, places=2, kids=False,
                            state=lambda path, anime: states.get(path, 'fresh'), sleep=lambda s: time.sleep(0.01), **kw)
    return result, seen


def test_opening_prepares_missing_rows_first_and_reports_progress(monkeypatch):
    paths = {r: catalog.ROWS[r] for r in catalog.HOME_ROWS}
    states = {paths['movies_now']: 'missing', paths['trakt_movies_trending']: 'stale',
              paths['trakt_anime_trending']: 'missing'}
    fetched = []
    (ready, total), seen = _boot(monkeypatch, states, lambda path, anime, force: fetched.append((path, force)))
    assert (ready, total) == (5, 5)
    assert [force for _, force in fetched[:2]] == [False, False]      # les absentes d'abord
    assert fetched[-1] == (paths['trakt_movies_trending'], True)       # la périmée est rechargée
    pcts = [p for _, p in seen]
    assert seen[0][0] == 'Accueil : 2/5' and pcts == sorted(pcts) and pcts[-1] == 95


def test_opening_does_not_wait_forever_for_a_slow_site(monkeypatch):
    states = {catalog.ROWS['movies_now']: 'missing'}
    clock = iter(range(0, 1000, 5))
    (ready, total), _ = _boot(monkeypatch, states, lambda path, anime, force: time.sleep(0.5),
                              budget=12, clock=lambda: next(clock))
    assert total == 5 and ready == 4                                    # ouvert sans attendre la rangée lente
    time.sleep(0.6)       # la rangée lente finit en arrière-plan avant que les textes factices soient retirés


def test_opening_has_nothing_to_do_when_rows_are_fresh(monkeypatch):
    (ready, total), seen = _boot(monkeypatch, {}, lambda *a: 1 / 0)
    assert (ready, total) == (5, 5) and len(seen) == 1


def test_offset_is_retried_while_the_player_is_not_ready(monkeypatch):
    fake = _FakeKodi(ours={'audio_offset_ms': '150'}, delay=0.0)
    refusals = [2]
    real = fake.jsonrpc

    def jsonrpc(method, params=None):
        if method == 'Player.SetAudioDelay' and refusals[0] > 0:
            refusals[0] -= 1
            return None                       # « Failed to execute method » juste au démarrage
        return real(method, params)
    fake.jsonrpc = jsonrpc
    _use(monkeypatch, fake)
    assert audiosync.apply_to_player(wait=lambda: None)
    assert abs(fake.delay - 0.15) < 1e-9


def test_turning_audio_keepalive_off_gives_kodi_its_value_back(monkeypatch):
    # Avant : posé une seule fois, le couper ne changeait plus rien.
    fake = _FakeKodi(kodi_settings={'audiooutput.streamsilence': 2, 'audiooutput.processquality': 20,
                                    'lookandfeel.soundskin': ''})
    _use(monkeypatch, fake)
    audiosync.tune_output()
    assert fake.kodi['audiooutput.streamsilence'] == 153722867
    fake.ours['audio_keepalive'] = 'false'
    assert audiosync.apply_keepalive() == ['sortie audio rendue à Kodi']
    assert fake.kodi['audiooutput.streamsilence'] == 2                # sa valeur d'avant
    assert audiosync.apply_keepalive() == []                          # une seule fois
    fake.ours['audio_keepalive'] = 'true'
    audiosync.apply_keepalive()
    assert fake.kodi['audiooutput.streamsilence'] == 153722867


def test_boxes_tuned_by_an_older_version_are_not_changed_again(monkeypatch):
    fake = _FakeKodi(ours={'audio_tuned': audiosync.TUNE_VERSION},
                     kodi_settings={'audiooutput.streamsilence': 1})
    _use(monkeypatch, fake)
    assert audiosync.apply_keepalive() == []                          # choix fait depuis dans Kodi gardé
    assert fake.kodi['audiooutput.streamsilence'] == 1
