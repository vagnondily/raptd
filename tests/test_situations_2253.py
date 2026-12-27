# -*- coding: utf-8 -*-
"""2.25.3 : défauts trouvés en suivant des situations entières (deux choses à la fois, animés, écrans…)."""
import json
import os
import re
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings        # noqa: E402,F401
from test_play_2231 import _play_one                       # noqa: E402

from raketa import catalog, direct, kodi, letgo, links, player, service, vstream     # noqa: E402

FIXTURES = (home, settings)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --- Un titre lancé pendant qu'un autre s'ouvre -----------------------------------------------------

@pytest.fixture
def two_launches(home, settings, monkeypatch):             # noqa: F811
    """Le premier lancement donne une vidéo à Kodi, puis perd la place pendant l'ouverture."""
    url = 'https://slow.test/v.mp4'
    monkeypatch.setattr(links, 'checked', lambda *a: ('ok', url, ''))
    monkeypatch.setattr(letgo, 'where', lambda address, *a: '443 1.1.1.1' if address == url else '443 2.2.2.2')
    world = types.SimpleNamespace(url=url, dropped=[], silent=True, other=lambda: None)
    monkeypatch.setattr(player, '_silent', lambda path: world.silent and path == url)
    monkeypatch.setattr(player, '_drop_silent_opening', lambda path, target=None: world.dropped.append((path, target)))

    def lost(*a, **k):
        home[player.LOADING_LAUNCH] = 'un autre'
        world.other()
        return False
    world.run = lambda: _play_one(monkeypatch, lost, lambda *a: False)
    return world


def test_the_title_clicked_since_does_not_wait_for_the_first_opening(two_launches, home):      # noqa: F811
    """Kodi restait 28 s sur la première vidéo ; la deuxième attendait qu'il soit libre."""
    # (l'autre titre a déjà noté son propre serveur : c'est celui du premier qu'il faut couper)
    two_launches.other = lambda: letgo.remember('https://other.test/w.mp4')
    out, _, stopped = two_launches.run()
    assert out is False and not stopped
    assert two_launches.dropped == [(two_launches.url, '443 1.1.1.1')]


def test_the_opening_of_the_other_title_is_never_cut(two_launches, home):                      # noqa: F811
    two_launches.other = lambda: home.update({player.OPENING: 'un autre'})
    two_launches.run()
    assert not two_launches.dropped


def test_drop_uses_the_server_of_the_video_that_is_left(home, monkeypatch):                    # noqa: F811
    home[letgo.HOST] = '443 2.2.2.2'
    letgo.drop('https://slow.test/v.mp4', '443 1.1.1.1')
    assert home[letgo.ORDER] == 'drop * 443 1.1.1.1'
    letgo.drop('https://slow.test/v.mp4')
    assert home[letgo.ORDER] == 'drop * 443 2.2.2.2'


# --- Lecture coupée : Retour pendant « Reprise à … » ------------------------------------------------

def test_the_remote_is_held_as_soon_as_a_cut_video_restarts(home, settings, monkeypatch):       # noqa: F811
    """Rien ne recevait Retour : l'accueil, caché dessous, le prenait, et le film repartait tout seul."""
    order = []
    monkeypatch.setattr(service.player, 'set_loading', lambda *a, **k: order.append('écran'))
    monkeypatch.setattr(service.player, 'hold_remote', lambda *a: order.append('télécommande'))
    monkeypatch.setattr(service, 'T', lambda number: '%s')
    svc = service.Service.__new__(service.Service)
    svc.cuts = types.SimpleNamespace(decide=lambda *a: 'same')
    svc.playing_file = 'https://h.test/v.mp4'
    svc._start_reconnect = lambda *a: order.append('relance')
    svc._relaunch_after_cut(types.SimpleNamespace(info={'key': 'k', 'title': 'Dune'}, position=600))
    assert order == ['écran', 'télécommande', 'relance']


@pytest.mark.parametrize('do, runs', [('reconnect', False), ('down', True)])
def test_back_pressed_before_the_relaunch_starts_is_obeyed(home, settings, monkeypatch, do, runs):   # noqa: F811
    ran = []
    for name in ('reconnect', 'switch_quality'):
        monkeypatch.setattr(player, name, lambda *a: ran.append(1) or True)
    monkeypatch.setattr(player, 'release_click', lambda: None)
    home.update({player.JOB_INFO % 't': json.dumps({'info': {'key': 'k'}, 'position': 5}), player.LOADING_CANCEL: '1'})
    if do == 'reconnect':
        home['raketa.loading.title'] = 'Dune'       # (une autre qualité se prépare sans écran)
    player.run_job(do, 't')
    assert bool(ran) is runs
    if not runs:
        assert home[player.JOB_RESULT % 't'] == '2' and not home.get('raketa.loading.title')


# --- Qualité baissée au moment où l'on quitte la vidéo ----------------------------------------------

@pytest.mark.parametrize('playing, position, starts', [
    ({'key': 'k'}, 1510, True), ({'key': 'k'}, None, False), ({'key': 'autre'}, 40, False)])
def test_a_video_just_left_does_not_come_back_in_a_lighter_quality(home, settings, monkeypatch, playing, position,   # noqa: F811,E501
                                                                   starts):
    ranked = [{'path': 'now', 'lang': 'vf', 'height': 1080}, {'path': 'low', 'lang': 'vf', 'height': 480}]
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(get=lambda k, a: {'ranked': ranked}))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: told.append(a))
    monkeypatch.setattr(player, '_playing_info', lambda: playing)
    monkeypatch.setattr(player, '_position_now', lambda: position)
    told, tried = [], []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, info, at:
                        tried.append((cands[0]['path'], at)) or True)
    done = player.switch_quality({'key': 'k', 'source': 'now', 'source_lang': 'vf', 'title': 'F'}, 'down')
    assert done is starts and tried == ([('low', 1510)] if starts else []) and bool(told) is starts


def test_the_quality_change_knows_which_launch_it_belongs_to(home, monkeypatch):                 # noqa: F811
    home[player.LOADING_LAUNCH] = 'celui-ci'
    asked = []
    svc = service.Service.__new__(service.Service)
    svc._run_job = lambda *a: asked.append(a) or True
    svc._switch_quality(types.SimpleNamespace(info={'key': 'k'}, switching=True, declined_up=False), 'slow')
    assert asked == [('down', {'key': 'k'}, 0, 'celui-ci')]


@pytest.mark.parametrize('playing, ago, starts', [(True, 0, False), (True, 60, True), (False, 0, True)],
                         ids=['Stop pendant la préparation', 'Stop il y a longtemps', 'aucune vidéo avant'])
def test_stop_also_cancels_the_link_being_prepared(home, settings, monkeypatch, playing, ago, starts):    # noqa: F811
    """Autre qualité ou autre source : vStream met quelques secondes à ouvrir le lien, la vidéo joue encore. La touche
    Stop l'arrêtait, puis le nouveau lien partait tout seul."""
    from raketa import links
    from test_play_2231 import _play_one

    home[player.OVER] = 'stopped@1.0'                # l'heure de la box peut avoir été corrigée depuis

    def checked(path, *a):
        if not ago:
            home[player.OVER] = 'stopped@0.5'
        return 'ok', path, ''
    monkeypatch.setattr(links, 'checked', checked)
    out, report, _ = _play_one(monkeypatch, lambda *a, **k: True, lambda *a: False, playing=playing)
    assert out is starts and bool(home.get(player.OPENING)) is starts and report['cancelled'] is not starts


def test_a_failed_read_never_erases_the_history(tmp_path, monkeypatch):
    """La box refusait un instant d'ouvrir le fichier (trop de fichiers ouverts) : retenu comme vide, il était
    réécrit avec un seul titre."""
    from raketa import store
    path = str(tmp_path / 'resume.json')
    store.ResumeStore(path).update('a', position=5)
    store.ResumeStore(path).update('b', position=6)
    real, broken = open, {'left': 99}

    def refused(name, mode='r', *a, **k):
        if name == path and 'r' in mode and broken['left'] > 0:
            broken['left'] -= 1
            raise OSError(24, 'Too many open files')
        return real(name, mode, *a, **k)
    monkeypatch.setattr('builtins.open', refused)
    monkeypatch.setattr(store.time, 'sleep', lambda s: None)
    store._DECODED.clear()
    fresh = store.ResumeStore(path)
    assert fresh.all() == {}                               # illisible en ce moment
    with pytest.raises(OSError):
        fresh.update('c', position=7)                      # … donc rien n'est réécrit par-dessus
    broken['left'] = 0
    fresh.update('c', position=7)
    assert sorted(fresh.all()) == ['a', 'b', 'c']
    broken['left'], store._DECODED = 2, {}                 # deux refus de suite : le troisième essai suffit
    assert sorted(fresh.all()) == ['a', 'b', 'c']
    values = store.JsonDict(path)
    broken['left'] = 99
    with pytest.raises(OSError):
        values.set('d', 1)


def test_an_old_position_never_replaces_a_newer_one(tmp_path):
    """Position notée avant une coupure de courant, puis l'épisode fini avec une version d'avant : il redevenait
    « pas vu »."""
    from raketa import store
    resume = store.ResumeStore(str(tmp_path / 'resume.json'))
    resume.update('ep', position=100, total=3000)
    resume.note_position('ep', 1200, 3000)
    assert resume.get('ep')['position'] == 1200
    with open(resume.playing, encoding='utf-8') as handle:
        late = handle.read()
    resume.save_position('ep', 3000, 3000)
    data = json.loads((tmp_path / 'resume.json').read_text(encoding='utf-8'))
    data['ep']['updated'] += 60
    (tmp_path / 'resume.json').write_text(json.dumps(data), encoding='utf-8')
    with open(resume.playing, 'w', encoding='utf-8') as handle:
        handle.write(late)
    assert resume.get('ep')['watched'] is True


def test_a_doubtful_torrent_stays_doubtful(home, settings, tmp_path, monkeypatch):              # noqa: F811
    """« Dexter New Blood » joué faute de mieux pour « Dexter » : il repartait ensuite sans recherche, comme sûr."""
    from raketa import linkpref, store
    resume = store.ResumeStore(str(tmp_path / 'resume.json'))
    monkeypatch.setattr(player, 'resume_store', lambda: resume)
    monkeypatch.setattr(player, 'note_pref', lambda *a, **k: None)
    monkeypatch.setattr(player, '_shared_torrent', lambda info: None)
    monkeypatch.setattr(player, '_allowed_here', lambda *a: True)
    monkeypatch.setattr(player, 'bad_sources', lambda key: [])
    info = {'key': 'ep:tmdb1:1:5', 'kind': 'episode', 'title': 'Dexter S01E05'}
    entry = {'play': 'plugin://plugin.video.elementum/play?uri=magnet:?xt=urn:btih:' + 'a' * 40, 'name': 'Dexter.New.Blood',
             'uri': 'magnet:?xt=urn:btih:' + 'a' * 40, 'unsure': True}
    player.remember_torrent(info, entry)
    assert player._known_torrent(info) is None                          # quitté tout de suite : cherché à nouveau
    resume.save_position(info['key'], player.SURE_AFTER, 3000)
    assert player._known_torrent(info)['mine']                          # regardé un moment : c'était le bon
    player.remember_torrent(info, dict(entry, unsure=False))
    resume.update(info['key'], position=0)
    assert player._known_torrent(info)['mine']
    # Épisode suivant : même équipe que le précédent, mais jamais devant le titre confirmé.
    pref = {'kind': 'torrent', 'height': 1080, 'team': 'x', 'provider': 'p'}
    cands = [{'name': 'Dexter.S01E06', 'height': 720}, {'name': 'New.Blood', 'height': 1080, 'provider': 'p', 'unsure': True}]
    assert [c['name'] for c in linkpref.same_kind_first(cands, pref, torrent=True)] == ['Dexter.S01E06', 'New.Blood']


def test_a_relaunched_film_stays_with_the_person_who_started_it(home, settings, monkeypatch):      # noqa: F811
    monkeypatch.setattr(player, 'clear_next', lambda *a: None)
    monkeypatch.setattr(player, 'resume_store', lambda: profile[0])
    profile = ['parent']

    def begin(svc, key):
        svc.session = types.SimpleNamespace(info={'key': key}, history=None, is_episode=False)
        try:
            svc._begin_session()
        except (AttributeError, TypeError):                # (la suite a besoin d'un vrai service)
            pass
        return svc.session.history
    svc = service.Service.__new__(service.Service)
    assert begin(svc, 'film') == 'parent'
    profile[0] = 'enfant'
    svc.relaunching = 'film'                               # coupure, ou qualité changée
    assert begin(svc, 'film') == 'parent' and svc.relaunching == ''
    home[player.voices.REOPENING] = 'film'                 # autre langue
    assert begin(svc, 'film') == 'parent'
    del home[player.voices.REOPENING]
    assert begin(svc, 'film') == 'enfant'                  # choisi par l'enfant lui-même


def test_a_dead_link_takes_the_loading_screen_from_a_quality_change(home, settings, monkeypatch):   # noqa: F811
    svc = service.Service.__new__(service.Service)
    svc.session, svc.playing_file = types.SimpleNamespace(info={'title': 'F'}, position=900), 'https://h/v.mp4'
    svc.player = types.SimpleNamespace(isPlayingVideo=lambda: True, getTime=lambda: 900.0)
    svc.freeze = types.SimpleNamespace(update=lambda *a: 'slow', stuck=lambda *a: True)
    svc._show_freeze, svc._online_now = (lambda state: None), (lambda now: True)
    monkeypatch.setattr(service.trailer, 'playing', lambda: False)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda c: False, raising=False)
    monkeypatch.setattr(service, 'T', lambda number: '%s')
    seen = []
    monkeypatch.setattr(player, 'set_loading', lambda *a: seen.append(home[player.LOADING_LAUNCH]))
    monkeypatch.setattr(letgo, 'stop', lambda *a: seen.append('stop'))
    home[player.LOADING_LAUNCH] = 'autre qualité'
    svc._watch_freeze()
    assert svc.stuck_stop and len(seen) == 2 and seen[0] != 'autre qualité' and seen[1] == 'stop'


def test_stop_just_before_the_new_link_opens(home, settings, monkeypatch):                       # noqa: F811
    """Vu dans Kodi : Stop 0,1 s avant l'ouverture. Kodi a déjà fermé la vidéo, le service ne le sait pas encore."""
    from raketa import links
    from test_play_2231 import _play_one
    monkeypatch.setattr(links, 'checked', lambda path, *a: ('ok', path, ''))
    waits = []

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 3:
            home[player.OVER] = 'stopped@%.6f' % (time.time() + 1)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=wait, abortRequested=lambda: False))
    asked = []

    def playing_video():
        asked.append(1)
        return len(asked) == 1                       # au début, la vidéo joue ; juste avant l'ouverture, plus rien
    out, report, _ = _play_one(monkeypatch, lambda *a, **k: True, lambda *a: False, playing=playing_video)
    assert out is False and report['cancelled'] and not home.get(player.OPENING) and len(waits) >= 3


# --- La vidéo s'arrête pendant une question -----------------------------------------------------------

@pytest.mark.parametrize('row', [0, 1, 2])
def test_a_list_closed_by_the_end_of_the_video_changes_nothing(monkeypatch, row):
    """Kodi rend alors la ligne d'avant, et le menu revenait par-dessus l'accueil."""
    from raketa import tracks
    playing, written, shown = [True], [], []

    def select(title, lines, preselect=-1):
        shown.append(preselect)
        if len(shown) == 1:
            return row
        playing[0] = False                         # la vidéo finit, Kodi ferme la liste
        return preselect if len(shown) == 2 else -1
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', lambda: types.SimpleNamespace(select=select), raising=False)
    monkeypatch.setattr(tracks, '_get', lambda setting, default: default)
    monkeypatch.setattr(tracks, '_set', lambda *a: written.append(a))
    monkeypatch.setattr(tracks, 'T', lambda number: '%s')
    monkeypatch.setattr(tracks.kodi, 'playing_video', lambda: playing[0])
    tracks.subtitle_style()
    assert not written and len(shown) == 2


# --- Animés ouverts ailleurs que dans « Animés » -------------------------------------------------------

ANIME = {'id': 37854, 'name': 'One Piece', 'genre_ids': [16, 10759], 'original_language': 'ja', 'poster_path': '/p.jpg'}
CARTOON = {'id': 60625, 'name': 'Rick et Morty', 'genre_ids': [16, 35], 'original_language': 'en',
           'origin_country': ['US']}


class _Conf(object):
    api_key, lang, adult, cache = 'x', 'fr', False, None

    def __init__(self, results):
        self.results, self.asked = results, []

    def poster(self, path):
        return 'https://img.test%s' % path if path else ''
    fanart = poster

    def get(self, url, *a):
        self.asked.append(url)
        return {'results': self.results, 'total_pages': 3}, {}


@pytest.mark.parametrize('row, anime', [(ANIME, '1'), (CARTOON, ''), (dict(ANIME, original_language='',
                                                                             origin_country=['JP']), '1')])
def test_an_anime_is_one_wherever_it_is_opened_from(row, anime):
    conf = _Conf([row])
    items, _ = direct.read(vstream.tmdb_url('showSeries', siteUrl='tv/popular'), conf)
    entry = catalog.convert(items[0], True)
    assert vstream.params_of(entry['path']).get('an', '') == anime


def test_the_search_is_read_directly_and_knows_the_animes():
    from raketa import discover
    conf = _Conf([ANIME, CARTOON])
    path = discover.search_paths('Fast & Furious')['shows']
    items, following = direct.read(path, conf)
    assert '/search/tv?' in conf.asked[0] and conf.asked[0].endswith('&query=Fast%20%26%20Furious&page=1')
    assert [vstream.params_of(catalog.convert(i, True)['path']).get('an', '') for i in items] == ['1', '']
    direct.read(following, conf)
    assert conf.asked[1].endswith('&query=Fast%20%26%20Furious&page=2')
    direct.read(discover.search_paths('Dune')['movies'], conf)
    assert '/search/movie?' in conf.asked[2]


def test_pictures_wrapped_by_kodi_get_their_address_back(monkeypatch):
    """La page d'une série ouverte depuis la recherche ne retrouvait pas ses saisons."""
    art = {'poster': 'image://https%3a%2f%2fimg.test%2fp.jpg/', 'thumb': 'image://video@%2fa%2fb.mp4/',
           'fanart': 'https://img.test/f.jpg', 'icon': 'image://DefaultVideo.png/'}
    monkeypatch.setattr(kodi, 'jsonrpc', lambda *a: {'files': [{'label': 'x', 'file': 'plugin://x', 'art': art}]})
    assert kodi.list_directory('plugin://x')[0]['art'] == dict(art, poster='https://img.test/p.jpg')


# --- Écrans -------------------------------------------------------------------------------------------

def _xml(*parts):
    from xml.etree import ElementTree
    return ElementTree.parse(os.path.join(ROOT, *parts)).getroot()


@pytest.mark.parametrize('name', ['MusicOSD', 'PlayerControls', 'GameOSD'])
def test_every_player_button_has_a_number(name):
    """Kodi ne va jamais, avec les flèches, sur un bouton sans numéro."""
    ids = [c.get('id') for c in _xml('skin.raketaflow', '1080i', name + '.xml').iter('control')
           if c.get('type') == 'button']
    assert ids == [str(9001 + n) for n in range(6)]


def test_no_unnumbered_control_cuts_a_settings_list():
    for group in _xml('skin.raketaflow', '1080i', 'SkinSettings.xml').iter('control'):
        if group.get('type') == 'grouplist':
            assert all(c.get('id') for c in group.findall('control')), group.get('id')


def test_long_messages_are_shown_whole_and_long_enough(home, monkeypatch):                       # noqa: F811
    controls = dict((c.get('id'), c) for c in _xml('skin.raketaflow', '1080i', 'DialogNotification.xml').iter('control'))
    assert controls['403'].findtext('label') == '$INFO[Control.GetLabel(402)]'
    shown = []
    monkeypatch.setattr(kodi.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(
        notification=lambda heading, text, icon, ms, sound: shown.append(ms)), raising=False)
    kodi.notify('court')
    assert not home.get('raketa.toast')
    kodi.notify('x' * 150)
    assert home['raketa.toast'] == 'x' * 150
    kodi.notify('y' * 100, ms=20000)
    assert shown == [3000, 9000, 20000]
    # Deux longs messages de suite : le premier, encore à l'écran, garde son grand cadre.
    assert home['raketa.toast'] == 'y' * 100 and home['raketa.toast2'] == 'x' * 150
    assert 'raketa.toast2' in controls['402'].find('animation').get('condition')


def test_personal_rows_give_the_focus_back():
    """« À suivre », téléchargements… : la carte choisie sortait de l'écran, ou la télécommande restait
    dans la rangée disparue."""
    timers = dict((t.findtext('name'), t) for t in _xml('skin.raketaflow', '1080i', 'Timers.xml').iter('timer'))
    for name in ('continue', 'tv', 'queue', 'downloads', 'newep', 'shows', 'because', 'saga', 'foryou'):
        for side in ('on', 'off'):
            acts = dict((a.text, a.get('condition')) for a in timers['raketa_refocus_%s_%s' % (name, side)].findall('onstart'))
            assert 'Action(Down)' not in acts
            # Jamais vers une rangée cachée : en revenant sur l'accueil, le dernier minuteur y ramenait.
            assert acts['SetFocus(5011)'] == 'Control.HasFocus(5011) + Control.IsVisible(5010)'
    lost = timers['raketa_lost_row']
    assert [a.text for a in lost.findall('onstart')] == ['Action(Down)']           # une seule rangée à la fois
    assert 'Control.HasFocus(5011) + ![' in lost.findtext('start')
    assert 'raketa.jump' in lost.findtext('start') and 'raketa.r1.path' in lost.findtext('start')


def test_the_name_of_a_list_may_hold_quotes():
    with open(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes_Sections.xml'), encoding='utf-8') as handle:
        text = handle.read()
    assert '.label,"$INFO[' not in text and '.label,$ESCINFO[Window(Home).Property(raketa.lists.r1.label)],home)' in text


@pytest.mark.parametrize('awake, said, run', [(True, ['32940'], True), (False, ['32940', '32948'], False)])
def test_connecting_trakt_in_elementum_always_says_something(settings, monkeypatch, awake, said, run):       # noqa: F811
    from raketa import lgtorrent, perf, router
    told, ran = [], []
    monkeypatch.setattr(router, 'T', lambda number: str(number))
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: told.append(text))
    monkeypatch.setattr(kodi, 'has_addon', lambda name: True)
    monkeypatch.setattr(lgtorrent, 'torrents_ok', lambda: True)
    monkeypatch.setattr(perf, 'elementum_wake', lambda *a: awake)
    monkeypatch.setattr(router.xbmc, 'executebuiltin', lambda what, *a: ran.append(what), raising=False)
    router._run(['plugin://plugin.video.raketaflow/', '-1', '?a=trakt_auth'], -1, {'a': 'trakt_auth'})
    assert told == said and bool([r for r in ran if 'trakt/authorize' in r]) is run


# --- Aucun script ne retient les autres pendant que Kodi ferme une vidéo (Kodi figé 69 s) ----------

LIB = os.path.dirname(kodi.__file__)


def _sources():
    for name in sorted(os.listdir(LIB)):
        if name.endswith('.py'):
            with open(os.path.join(LIB, name), encoding='utf-8') as handle:
                yield name, handle.read()


def test_no_call_waits_for_the_screen_while_holding_every_script():
    import re
    screen = re.compile(r"xbmc\.getInfoLabel\('(ListItem|Container|Control|System\.CurrentWindow|Window)")
    waits = re.compile(r'xbmc\.executebuiltin\(.*,\s*(wait=)?True\)')
    card = re.compile(r'xbmcgui\.ListItem\((?!\))')
    for name, text in _sources():
        assert not screen.search(text), name                  # kodi.label
        if name != 'kodi.py':
            assert not waits.search(text), name               # kodi.run_and_wait
        if name not in ('kodi.py', 'windows.py'):             # (windows.py : nos listes, jamais de fiche vidéo)
            assert not card.search(text), name                # kodi.card
    windows = dict(_sources())['windows.py']
    assert 'getVideoInfoTag' not in windows and 'set_info(' not in windows
    assert '.getSelectedItem()' in windows and windows.count('.getSelectedItem()') == 1     # par selected() seulement


def test_cards_are_filled_off_screen(monkeypatch):
    made = []
    monkeypatch.setattr(kodi.xbmcgui, 'ListItem', lambda *a: made.append(a), raising=False)
    kodi.card('Titre', path='plugin://x')
    assert made == [('Titre', '', 'plugin://x', True)]


def test_waiting_helpers_let_the_other_scripts_run_first(monkeypatch):
    seen = []
    monkeypatch.setattr(kodi.xbmc, 'getCondVisibility', lambda c: seen.append('écran') or True, raising=False)
    monkeypatch.setattr(kodi.xbmc, 'getInfoLabel', lambda n: seen.append(n) or 'x', raising=False)
    monkeypatch.setattr(kodi.xbmc, 'executebuiltin', lambda *a: seen.append(a), raising=False)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: seen.append('fil principal'))
    assert kodi.label('ListItem.Title') == 'x' and seen == ['écran', 'ListItem.Title']
    del seen[:]
    kodi.run_and_wait('UpdateLocalAddons')
    assert seen == ['fil principal', ('UpdateLocalAddons', True)]

    def broken(method, params=None):
        raise ValueError('réponse illisible')
    monkeypatch.setattr(kodi, 'jsonrpc', broken)
    kodi.main_ready()                                         # jamais au point d'empêcher une fenêtre de se fermer


def test_our_windows_wait_for_kodi_before_opening_and_closing(monkeypatch):
    import importlib
    seen = []

    class Dialog(object):
        def __init__(self, *a): pass
        def show(self): seen.append('show')
        def doModal(self): seen.append('modal')
        def close(self): seen.append('close')
    monkeypatch.setattr(kodi.xbmcgui, 'WindowXMLDialog', Dialog, raising=False)
    monkeypatch.delitem(sys.modules, 'raketa.windows', raising=False)
    windows = importlib.import_module('raketa.windows')
    monkeypatch.setattr(kodi, 'main_ready', lambda: seen.append('prêt'))
    window = windows.EndScreen()
    window.show()
    window.doModal()
    window.finish('cancel')
    assert seen == ['prêt', 'show', 'prêt', 'modal', 'prêt', 'close'] and window.result == 'cancel'
    monkeypatch.delitem(sys.modules, 'raketa.windows', raising=False)          # (les autres essais ont leur fenêtre)


def test_the_page_of_a_plain_folder_never_offers_to_play_it():
    path = os.path.join(LIB, '..', '..', '..', '..', 'skin.raketaflow', '1080i', 'DialogVideoInfo.xml')
    text = open(path, encoding='utf-8').read()
    play, close = (text.split('id="%d">' % n)[1].split('</control>')[0] for n in (8, 24))
    assert '!ListItem.IsFolder' in play and '[ListItem.IsFolder |' in close


def test_nothing_on_the_screen_is_read_through_a_list_item(monkeypatch):
    """playlist[n].getPath(), sys.listitem… attendent l'écran en retenant tous les scripts, donc la vidéo."""
    for name in sorted(os.listdir(LIB)):
        if name.endswith('.py'):
            text = open(os.path.join(LIB, name), encoding='utf-8').read()
            assert not re.search(r'(?<!« )playlist\[|\.getListItem\(|getSelectedItem\(\)\.', text), name
            if name != 'kodi.py':
                assert '.seekTime(' not in text, name                         # kodi.seek
            assert "run_and_wait('InstallAddon" not in text, name             # partners.install_addon
            for read in re.finditer(r'item = sys\.listitem|path, name = item\.getPath', text):
                assert 'screen_free()' in text[read.start() - 60:read.start()], name


def test_a_jump_never_holds_the_other_scripts(monkeypatch):
    from raketa import kodi
    asked, old = [], []
    player = types.SimpleNamespace(seekTime=old.append)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: asked.append((method, params)) or {})
    kodi.seek(player, 3725.25)
    kodi.seek(player, -4)
    assert [params['value']['time'] for _, params in asked] == [
        {'hours': 1, 'minutes': 2, 'seconds': 5, 'milliseconds': 250},
        {'hours': 0, 'minutes': 0, 'seconds': 0, 'milliseconds': 0}]
    assert {method for method, _ in asked} == {'Player.Seek'} and old == []
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: None)    # refusé : comme avant
    kodi.seek(player, 12.5)
    assert old == [12.5]


def test_the_relay_never_asks_kodi_which_device_it_is(monkeypatch):
    from raketa import kodi, relay
    import xbmc
    asked = []
    monkeypatch.setattr(kodi, '_WEBOS', [])
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda text: asked.append(text) or False, raising=False)
    assert kodi.webos() is False and kodi.webos() is False and len(asked) == 1
    text = open(relay.__file__, encoding='utf-8').read()
    assert text.index('kodi.webos()') < text.index('port = str(relay.start(')


def test_back_while_the_search_window_reopens_leaves_nothing_on_the_screen(monkeypatch):
    """Retour (un autre fil) pendant que Kodi répond « elle n'est plus là » : rouverte, elle restait seule."""
    from raketa import player
    calls = []
    window = player._Progress()
    window.dialog = types.SimpleNamespace(create=lambda *a: calls.append('open'), close=lambda: calls.append('close'))
    window.shown, window.checked = ('Raketa Flow', ''), 0.0

    def gone(text):
        window.close()
        return False
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', gone, raising=False)
    window._keep_open()
    assert calls == ['close']
    calls[:] = []
    window.shown, window.checked = ('Raketa Flow', ''), 0.0
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda text: False, raising=False)
    window.dialog.create = lambda *a: calls.append('open') or setattr(window, 'shown', None)      # au pire moment
    window._keep_open()
    assert calls == ['open', 'close']


def test_a_window_is_let_go_only_once_it_has_faded_out(monkeypatch):
    from raketa import kodi
    import xbmc
    answers, waited = [True, True, False], []
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(abortRequested=lambda: False))
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda text: answers.pop(0), raising=False)
    monkeypatch.setattr(xbmc, 'sleep', waited.append, raising=False)
    kodi.window_gone('raketa-skip.xml')
    assert waited == [20, 20] and answers == []


def test_a_bar_already_closed_is_never_touched_again(monkeypatch):
    """Kodi libère la barre de fond dès qu'elle est fermée : la toucher ensuite écrit dans sa mémoire."""
    from raketa import kodi
    done = []

    class Bar(object):
        def create(self, *a):
            done.append(('create',) + a)

        def update(self, *a):
            done.append(('update',) + a)

        def close(self):
            done.append(('close',))
    monkeypatch.setattr(kodi.xbmcgui, 'DialogProgressBG', Bar, raising=False)
    bar = kodi.Bar('Raketa Flow', 'Recherche')
    bar.update(40), bar.close(), bar.update(60, 'x', 'y'), bar.close()
    assert done == [('create', 'Raketa Flow', 'Recherche'), ('update', 40, '', ''), ('close',)]
    for name in sorted(os.listdir(LIB)):
        if name.endswith('.py') and name != 'kodi.py':
            assert 'DialogProgressBG(' not in open(os.path.join(LIB, name), encoding='utf-8').read(), name


def test_the_scan_bar_is_closed_once(monkeypatch):
    from raketa import iptvkodi, kodi
    closed, told = [], []
    monkeypatch.setattr(kodi, 'Bar', lambda *a: types.SimpleNamespace(close=lambda: closed.append(1)))
    monkeypatch.setattr(kodi, 'set_activity', told.append)
    monkeypatch.setattr(kodi, 'monitor', lambda: None)
    monkeypatch.setattr(iptvkodi, 'T', lambda number: str(number))
    monkeypatch.setattr(kodi, 'HOME', types.SimpleNamespace(clearProperty=lambda name: None))
    screen = iptvkodi.ScanScreen(True)
    screen.close(), screen.close()
    assert closed == [1] and told[1:] == ['']


@pytest.mark.parametrize('ready', [False, True])
def test_the_installer_opens_before_the_list_of_modules_is_known(home, settings, monkeypatch, ready):
    """Premier lancement : la liste vient de GitHub, la fenêtre s'ouvre avant. Ses étapes arrivent ensuite."""
    import importlib
    from raketa import kodi

    class Control(object):
        def __init__(self):
            self.items = []

        def size(self):
            return len(self.items)

        def reset(self):
            self.items = []

        def addItems(self, items):
            self.items = self.items + list(items)

        def selectItem(self, index):
            pass

        def setPercent(self, pct):
            pass

    class Item(object):
        def __init__(self, label='', *rest):
            self.label, self.props = label, {}

        def setLabel(self, text):
            self.label = text

        def setLabel2(self, text):
            self.label2 = text

        def setProperty(self, key, value):
            self.props[key] = value

    class Dialog(object):
        def __init__(self, *args):
            self.controls, self.props = {}, {}

        def getControl(self, number):
            return self.controls.setdefault(number, Control())

        def setProperty(self, key, value):
            self.props[key] = value
    monkeypatch.setattr(kodi.xbmcgui, 'WindowXMLDialog', Dialog, raising=False)
    monkeypatch.setattr(kodi.xbmcgui, 'ListItem', Item, raising=False)
    monkeypatch.setattr(kodi, 'window_gone', lambda xml: None)
    monkeypatch.delitem(sys.modules, 'raketa.windows', raising=False)
    windows = importlib.import_module('raketa.windows')
    steps = [{'name': 'vStream', 'note': '', 'state': 'run'}, {'name': 'Elementum', 'note': '', 'state': ''}]
    job = types.SimpleNamespace(steps=list(steps) if ready else [], pct=3, status='', done=False, counts=lambda: (0, 0))
    screen = windows.InstallScreen.create(job=job)
    screen.items, screen.shown, screen.T = screen.getControl(5100), None, lambda number: '%s'
    screen.render()                                            # (liste vide : ne lève rien)
    job.steps = steps
    screen.render()
    assert [(i.label, i.props['state']) for i in screen.items.items] == [('vStream', 'run'), ('Elementum', '')]
    monkeypatch.delitem(sys.modules, 'raketa.windows', raising=False)


def _facts(**known):
    found = {'titles': [], 'parts': [], 'saga': [], 'when': {}, 'older': [], 'twins': [], 'near': [], 'runs': [],
             'drawn': [], 'year': 0, 'season_years': {}}
    return dict(found, **known)


@pytest.mark.parametrize('name', [
    'Breaking Bad Saisons 1 à 5 MULTI 1080p BluRay x265', 'Breaking Bad - Intégrale Saisons 1-5 - FRENCH 720p',
    'Breaking Bad (Saisons 1 à 5) MULTI 1080p BluRay x265', 'www.CpasBien.cm Breaking.Bad.S03E04.FRENCH.720p.HDTV',
    'Breaking Bad Complete Series MULTI 1080p BluRay x265', 'Breaking Bad Coffret Intégral FRENCH 1080p BluRay x265'])
def test_a_french_pack_stays_before_the_english_episode(name):
    from raketa import crawler, sources, torrents
    work = crawler.Work('episode', 'Breaking Bad', season=3, episode=4, tmdb='1396')
    work.about = lambda: _facts(titles=['Breaking Bad'], year=2008, near=[['El Camino', 2019]])
    english = 'Breaking.Bad.S03E04.1080p.BluRay.x264-ROVERS'
    found = [{'name': n, 'seeds': 40, 'peers': 3, 'uri': n} for n in (english, name)]
    info = {'kind': 'episode', 'show': 'Breaking Bad', 'title': 'x', 'season': 3, 'episode': 4, 'tmdb': '1396'}
    ranked = torrents.rank(found, sources.Prefs(lang_order=1), info, lambda n: crawler.judge_name(work, n))[0]
    assert ranked[0]['name'] == name and not ranked[0].get('unsure')


@pytest.mark.parametrize('title, name, verdict', [
    ('Dexter', 'Dexter New Blood S01 Complete', 'other'), ('Dexter', 'Dexter: New Blood Integrale FRENCH', 'other'),
    ('Dexter', 'www.site.com Dexter New Blood S02E01', 'other'), ('Dexter', 'Dexter Saisons 1-8', ''),
    ('Dexter', 'Dexter.Laboratory.S02E01', 'unsure'), ('Dexter', 'Equipe-Raws Dexter S02E01 VOSTFR', '')])
def test_a_pack_of_another_show_is_still_refused(title, name, verdict):
    from raketa import crawler
    work = crawler.Work('episode', title, season=2, episode=1, tmdb='1405')
    work.about = lambda: _facts(titles=['Dexter'], year=2006, near=[['Dexter: New Blood', 2021]])
    assert crawler.judge_name(work, name) == verdict


def test_a_damaged_history_is_replaced_after_a_while(tmp_path, monkeypatch):
    """Fichier que le stockage ne rend plus : 10 min plus tard, il est mis de côté et tout se note de nouveau."""
    import builtins
    import errno
    from raketa import store
    path = str(tmp_path / 'resume.json')
    open(path, 'w').write('{"old": 1}')
    real, clock, failure = builtins.open, [1000.0], [errno.EMFILE]

    def refuse(name, *args, **kwargs):
        if name == path and failure[0]:
            raise OSError(failure[0], 'refusé')
        return real(name, *args, **kwargs)
    monkeypatch.setattr(builtins, 'open', refuse)
    monkeypatch.setattr(store, 'time', types.SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: None))
    monkeypatch.setattr(store, '_REFUSED', {})

    def refused(wait):
        clock[0] += wait
        with pytest.raises(OSError):
            store._read(path, {}, strict=True)
    for wait in (0, 5000, 60, 60, 60, 60):                  # trop de fichiers ouverts : jamais mis de côté
        refused(wait)
    failure[0] = errno.EIO
    for wait in (0, 3600):                                  # deux refus isolés ne suffisent pas
        refused(wait)
    failure[0] = 0
    assert store._read(path, {}, strict=True) == {'old': 1} and not store._REFUSED
    failure[0] = errno.EIO
    for wait in (0, 60, 60, 60, 60, 60):
        refused(wait)
    clock[0] += 400
    assert store._read(path, {}, strict=True) == {}
    assert not os.path.exists(path) and os.path.exists(path + '.bad')
    store._write(path, {'new': 2})
    failure[0] = 0
    assert store._read(path, {}, strict=True) == {'new': 2} and not store._REFUSED


def test_leaving_a_channel_never_stops_the_next_video(home, monkeypatch):
    """Chaîne arrêtée pour lancer un épisode : son plein écran se ferme et demande « back ». Lu une fois
    l'épisode ouvert, cet ordre le coupait, et son bon lien passait pour mort."""
    import xbmc
    from raketa import kodi, letgo
    stops = []
    guard = letgo.Guard(lambda ident: None)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda c: c == 'Player.HasMedia', raising=False)

    def stop():
        stops.append(1)
        guard.ended()                                       # la chaîne s'arrête, son plein écran se ferme avec elle
        home[letgo.BACK], home[letgo.ORDER] = '1', 'back'
    monkeypatch.setattr(kodi, 'stop_player', stop)
    monkeypatch.setattr(guard.closed, 'wait', lambda s: False)
    guard.obey('stop')
    assert stops == [1] and not home.get(letgo.ORDER) and not home.get(letgo.BACK)
    full = open(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'VideoFullScreen.xml'), encoding='utf-8').read()
    assert full.count('[Player.HasVideo | Player.HasMedia + String.StartsWith(Player.Filenameandpath,pvr://)]') == 2


@pytest.mark.parametrize('title, known, name, verdict', [
    ('One Piece', {}, 'One.Piece.S22E1089.FRENCH.1080p.WEB.x264-TEAM', ''),
    ('Breaking Bad', {}, 'Breaking.Bad.S01E01E02.FRENCH.720p', ''), ('Breaking Bad', {}, 'Breaking Bad S01EP05 VF', ''),
    ('1923', {}, '1923.S01E05.FRENCH.1080p.WEB.H264-FW', ''),
    ('1923', {}, 'www.CpasBien.cm 1883.S01E05.FRENCH.HDTV', 'unsure'),
    ('House', {'titles': ['House', 'House M.D.']}, 'House.M.D.S01E05.FRENCH.720p', ''),
    ('Frieren', {'titles': ['Sousou no Frieren']}, '[SubsPlease] Sousou no Frieren - 05v2 (1080p) [ABCD1234].mkv', ''),
    ('Dark', {'near': [['Dark Winds', 2022]]}, 'Dark.Winds - S01E05 - The Dark FRENCH', 'other'),
    ('The Walking Dead', {'near': [['Fear the Walking Dead', 2015]]},
     'www.Torrent9.Fear.The.Walking.Dead.S01E05.FRENCH', 'unsure')])
def test_usual_torrent_names_are_recognized(title, known, name, verdict):
    from raketa import crawler
    work = crawler.Work('episode', title, season=1, episode=5, tmdb='1')
    work.about = lambda: _facts(**known)
    assert crawler.judge_name(work, name) == verdict
