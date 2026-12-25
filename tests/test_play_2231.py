# -*- coding: utf-8 -*-
"""2.23.1 : avancer dans une vidéo, « Passer l'intro », sous-titres français puis anglais, même site
pour l'épisode suivant."""
import os
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import FR, _cand, home, settings  # noqa: E402,F401

from raketa import (crawler, hoststats, kodi, linkpref, player, relay, service, setup, sources, subs,  # noqa: E402
                    tracks, vstream)

FIXTURES = (home, settings)


# --- Bouton « Passer l'intro » (vidéo IMG_1086 : il clignotait) -----------------------------------

def _is_true(condition, truths):
    """Évalue une condition de Kodi : + et, | ou, ! non, crochets."""
    import re
    text = re.sub(r'!?[\w.]+(?:\([^()]*\))?', lambda m: str(
        (m.group(0).lstrip('!') in truths) != m.group(0).startswith('!')), condition)
    return eval(text.replace('[', '(').replace(']', ')').replace('+', ' and ').replace('|', ' or '))


def test_the_skip_button_does_not_count_itself_as_another_window():
    alone = {'System.HasActiveModalDialog', 'Window.IsModalDialogTopmost(raketa-skip.xml)'}
    assert not _is_true(service.REMOTE_DIALOGS, alone)
    assert _is_true(service.REMOTE_DIALOGS, {'System.HasActiveModalDialog'})        # une autre par-dessus
    assert _is_true(service.REMOTE_DIALOGS, alone | {'Window.IsActive(videoosd)'})
    assert not _is_true(service.REMOTE_DIALOGS, {'System.HasActiveModalDialog', 'Window.IsActive(busydialog)'})


@pytest.fixture
def windows(monkeypatch):
    """Le vrai module des fenêtres, sur une fenêtre de Kodi factice."""
    import importlib.util
    import xbmcgui

    class Dialog(object):
        def __init__(self, *args):
            pass

        def close(self):
            pass
    monkeypatch.setattr(xbmcgui, 'WindowXMLDialog', Dialog, raising=False)
    path = os.path.join(os.path.dirname(kodi.__file__), 'windows.py')
    spec = importlib.util.spec_from_file_location('raketa.windows_for_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_arrows_still_move_the_video_while_the_skip_button_shows(monkeypatch, windows):
    sent = []
    monkeypatch.setattr(windows.xbmc, 'executebuiltin', sent.append, raising=False)
    dialog = windows.SkipDialog.create(label='Passer')
    press = lambda code: dialog.onAction(types.SimpleNamespace(getId=lambda: code))  # noqa: E731
    press(2)
    press(1)
    assert sent == ['Action(stepforward)', 'Action(stepback)'] and not dialog.closed
    press(92)                                                # Retour : le bouton s'en va
    assert dialog.closed and dialog.result == 'cancel'


# --- Sous-titres : français, puis anglais ---------------------------------------------------------

def test_subtitles_are_french_then_english_even_with_english_menus(settings):
    settings['ui_language'] = 'en'
    assert subs.languages() == ('fr', 'en')
    settings['subs_first'] = '1'
    assert subs.languages() == ('en', 'fr')


def test_many_french_files_leave_room_for_the_english_ones():
    items = [{'label': 'French', 'file': 'f%d' % i} for i in range(9)] + [{'label': 'English', 'file': 'e'}]
    picked = [i['file'] for i in subs.pick_results(items, 'fr')]
    assert picked == ['f0', 'f1', 'f2', 'f3', 'f4', 'e']


class _Finder(subs.Auto):
    def __init__(self, streams, files):
        subs.Auto.__init__(self)
        self.streams, self.files, self.loaded = streams, files, []
        self.player = types.SimpleNamespace(getPlayingFile=lambda: 'film', setSubtitles=self.loaded.append,
                                            showSubtitles=lambda on: None, isPlayingVideo=lambda: True)

    def _stale(self, token, filename):
        return False


@pytest.fixture
def finder(monkeypatch, home, settings):
    def build(streams, rows, files):
        made = _Finder(streams, files)
        made.chosen, made.notes = [], []
        monkeypatch.setattr(kodi, 'has_addon', lambda name: True)
        monkeypatch.setattr(kodi, 'notify', lambda text, ms=0: made.notes.append(text))
        monkeypatch.setattr(kodi, 'T', lambda n: '%s %s' if n == 32736 else '%s' if n == 32737 else str(n))
        monkeypatch.setattr(subs, 'configure_a4k', lambda: True)
        monkeypatch.setattr(subs, 'a4k_api', lambda: object())
        monkeypatch.setattr(subs, '_api_search', lambda api, lang, fallback: [
            {'lang': lang_, 'service_name': name, 'action_args': {}} for lang_, name in rows])
        monkeypatch.setattr(subs, '_api_download', lambda api, row: files.get(row['service_name'], ''))
        monkeypatch.setattr(tracks, 'state', lambda *a: {'subtitles': streams, 'playerid': 1})
        monkeypatch.setattr(tracks, 'set_subtitle', lambda pid, index: made.chosen.append(index))
        monkeypatch.setattr(tracks, 'language_name', lambda code: code)
        return made
    return build


ENGLISH_TRACK = [{'index': 4, 'language': 'eng', 'name': ''}]


def test_a_french_file_beats_the_english_track_of_the_video(finder):
    made = finder(ENGLISH_TRACK, [('English', 'subdl'), ('French', 'podnadpisi')], {'podnadpisi': 'fr.srt', 'subdl': 'en.srt'})
    assert made.search(token=1, filename='film') and made.loaded == ['fr.srt'] and not made.chosen


def test_without_french_the_english_track_comes_before_an_english_file(finder):
    made = finder(ENGLISH_TRACK, [('English', 'subdl'), ('French', 'podnadpisi')], {'subdl': 'en.srt'})
    assert made.search(token=1, filename='film') and made.chosen == [4] and not made.loaded
    made = finder(ENGLISH_TRACK, [], {})
    assert made.search(token=1, filename='film') and made.chosen == [4] and not made.notes
    made = finder([], [('English', 'subdl')], {'subdl': 'en.srt'})
    assert made.search(token=1, filename='film') and made.loaded == ['en.srt']


def test_kodi_follows_the_subtitle_languages(settings, monkeypatch):
    values = {'locale.subtitlelanguage': 'default', 'subtitles.languages': ['English', 'French']}

    def rpc(method, params=None):
        if method.endswith('SetSettingValue'):
            values[params['setting']] = params['value']
            return True
        return {'value': values[params['setting']]}
    monkeypatch.setattr(kodi, 'jsonrpc', rpc)
    assert setup.follow_subtitle_language()
    assert values == {'locale.subtitlelanguage': 'French', 'subtitles.languages': ['French', 'English']}
    assert not setup.follow_subtitle_language()
    values.update({'locale.subtitlelanguage': 'Spanish', 'subtitles.languages': ['Spanish']})
    settings['subs_first'] = '1'
    assert setup.follow_subtitle_language()
    assert values['locale.subtitlelanguage'] == 'Spanish' and values['subtitles.languages'] == ['Spanish']


# --- Épisode suivant : le même site ---------------------------------------------------------------

PREF = {'kind': 'link', 'site': 'frenchstream', 'host': 'uqload', 'lang': 'vf'}


def test_the_same_site_comes_first_then_the_same_language():
    vf = _cand('vf', 1080, 1, site='Autre')
    multi = _cand('multi', 1080, 2, site='French Stream', host='vidoza')
    same = _cand('vf', 720, 3, site='French-Stream', host='vidoza')
    subbed = _cand('vostfr', 1080, 4, site='French Stream')
    ranked, _ = sources.rank([vf, multi, same, subbed], sources.Prefs(**FR))
    first = [c['path'] for c in linkpref.same_kind_first(ranked, PREF)]
    assert first == [same['path'], multi['path'], vf['path'], subbed['path']]


def test_only_a_real_change_of_language_counts():
    assert linkpref.other_language({'lang': 'vostfr'}, PREF)
    assert not linkpref.other_language({'lang': 'multi'}, PREF) and not linkpref.other_language({}, PREF)
    subbed = {'kind': 'link', 'lang': 'vostfr'}
    assert not linkpref.other_language({'lang': 'vf'}, subbed)                # mieux : le français revient
    assert linkpref.other_language({'lang': 'vf'}, dict(subbed, chosen=True))  # choisi à la main : on y reste


def _result(site, label='Dark'):
    return {'label': label, 'path': site, 'folder': True, 'params': {'site': site, 'sSeason': '1'}}


def test_the_site_of_the_last_episode_is_searched_first_and_waited_for(monkeypatch):
    work = crawler.Work('episode', 'Dark', season=1, episode=2)
    items = [_result(s) for s in ('un', 'deux', 'trois', 'french_stream')]
    assert [i['path'] for i in crawler.pick_results(work, items, None, PREF)][0] == 'french_stream'
    assert [i['path'] for i in crawler.pick_results(work, items)][0] == 'un'
    now, order = [0.0], []

    def explore(self, result, rank):
        order.append(result['path'])
        if result['path'] == 'french_stream':
            answered.wait(5)
        self.found.append(_cand('vf', 1080, rank, site=result['path']))

    def sleep(seconds):
        now[0] += seconds
        if now[0] >= 6:                       # le site de l'épisode précédent répond au bout de 6 s
            answered.set()
        time.sleep(0.02)
    answered = threading.Event()
    monkeypatch.setattr(crawler.Explorer, 'explore', explore)
    ranked, _, _ = crawler.find_sources(work, lambda path: items, sources.Prefs(**FR), clock=lambda: now[0],
                                        sleep=sleep, near=PREF)
    assert order[0] == 'french_stream'
    assert 'french_stream' in [c['site'] for c in ranked] and now[0] < crawler.NEAR_WAIT


def test_a_silent_site_does_not_hold_the_episode_for_long(monkeypatch):
    work, now, stop = crawler.Work('episode', 'Dark', season=1, episode=2), [0.0], threading.Event()

    def explore(self, result, rank):
        if result['path'] == 'french_stream':
            stop.wait(5)
        else:
            self.found.append(_cand('vf', 1080, rank, site=result['path']))

    def sleep(seconds):
        now[0] += seconds
        time.sleep(0.005)
    monkeypatch.setattr(crawler.Explorer, 'explore', explore)
    items = [_result(s) for s in ('un', 'deux', 'french_stream')]
    ranked, _, _ = crawler.find_sources(work, lambda path: items, sources.Prefs(**FR), clock=lambda: now[0],
                                        sleep=sleep, near=PREF)
    stop.set()
    assert ranked and crawler.NEAR_WAIT <= now[0] < crawler.NEAR_WAIT + 4


@pytest.fixture
def shared(monkeypatch, settings):
    cache = {}
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(
        get=lambda key, age: cache.get(key), put=cache.__setitem__))
    monkeypatch.setattr(player, 'bad_sources', lambda key, c=None: set())
    monkeypatch.setattr(player, '_fits_here', lambda info, *a: True)

    def give(**info):
        monkeypatch.setattr(player.sync, 'shared_link', lambda key: {'path': 'plugin://x', 'info': info})
    return types.SimpleNamespace(give=give, cache=cache)


def test_a_shared_link_never_changes_the_language_nor_a_site_already_found(shared):
    shared.give(lang='vostfr', site='autre')
    assert player._shared_link('ep') and not player._shared_link('ep', PREF)
    shared.give(lang='multi', site='autre')
    assert player._shared_link('ep', PREF)                                    # rien de prêt : il sert
    shared.cache['ep'] = {'ranked': [_cand('vf', 1080, site='French Stream')]}
    assert not player._shared_link('ep', PREF)                                # le même site est prêt : lui d'abord
    shared.cache['ep'] = {'ranked': [_cand('vf', 1080, site='French Stream', alive=linkpref.DEAD)]}
    assert player._shared_link('ep', PREF)
    shared.give(lang='vf', site='french-stream')
    assert player._shared_link('ep', PREF)


def test_the_next_episode_is_searched_again_after_a_change_of_site(shared, monkeypatch, settings):
    settings['check_links'] = 'false'
    asked = []
    monkeypatch.setattr(player, 'show_pref', lambda info: PREF)
    monkeypatch.setattr(player, 'prefs_from_settings', lambda: sources.Prefs(**FR))
    monkeypatch.setattr(player.crawler, 'find_sources', lambda work, lister, prefs, near=None, **k: (
        asked.append(near) or [_cand('vf', 1080, site='French Stream')], [], 0))
    work = crawler.Work('episode', 'Dark', season=1, episode=2)
    shared.cache['ep'] = {'ranked': [_cand('vf', 1080, site='Autre')]}
    assert player.find_ranked(work, 'ep')[3] and not asked                    # clic : le cache, tout de suite
    assert player.find_ranked(work, 'ep', same_site=True)[0][0]['site'] == 'French Stream'
    assert asked == [PREF]
    assert player.find_ranked(work, 'ep', same_site=True)[3] and len(asked) == 1     # une seule fois


# --- Relais : ce que Kodi reçoit ------------------------------------------------------------------

DIRECT = ('plugin://plugin.video.vstream/?site=cHosterGui&function=play&sHosterIdentifier=lien_direct'
          '&sMediaUrl=https%3A%2F%2Fhost.test%2Ffilm.mp4&sFileName=Dark')
OTHER = DIRECT.replace('lien_direct', 'vidoza')


def test_the_address_given_to_kodi_leads_back_to_the_host(home, settings):
    url = 'https://host.test/a/Dark S01E02.mkv|User-Agent=Box&verifypeer=false'
    assert relay.wrap(url) == ''                                              # service pas encore là
    home[relay.PORT] = '4567'
    ours = relay.wrap(url)
    assert ours.startswith('http://127.0.0.1:4567/raketa/') and '/Dark%20S01E02.mkv|User-Agent=Box' in ours
    assert relay.original(ours) == 'https://host.test/a/Dark S01E02.mkv'
    assert relay.original('https://host.test/x') == 'https://host.test/x'
    assert relay.wrap('https://host.test/film.m3u8') == '' and relay.wrap(ours) == ''
    settings['relay'] = 'false'
    assert relay.wrap(url) == ''


def test_direct_links_and_one_connection_hosts_go_through_the_relay(home, settings, monkeypatch):
    home[relay.PORT] = '4567'
    known = set()
    monkeypatch.setattr(hoststats, 'one_connection', lambda cand: cand['host'] in known)
    from raketa import downloads
    monkeypatch.setattr(downloads, 'resolve', lambda cand, wait=25.0, cancelled=None: 'https://cdn.test/v.mp4')
    params = vstream.params_of(relay.through({'host': 'lien_direct'}, DIRECT))
    assert relay.original(params['sMediaUrl']) == 'https://host.test/film.mp4' and params['sFileName'] == 'Dark'
    assert relay.through({'host': 'vidoza'}, OTHER) == ''                     # rien à lui reprocher : comme avant
    known.add('vidoza')
    params = vstream.params_of(relay.through({'host': 'vidoza'}, OTHER))
    assert params['sHosterIdentifier'] == 'lien_direct'
    assert relay.original(params['sMediaUrl']) == 'https://cdn.test/v.mp4'
    assert relay.through({'host': 'rd'}, 'https://premium.test/v.mkv') == ''  # compte premium : direct


def test_what_a_host_accepts_is_remembered_two_weeks(tmp_path, monkeypatch):
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path / parts[-1]))
    cand = {'host': 'Vidoza'}
    assert hoststats.links_unknown(cand) and not hoststats.one_connection(cand)
    hoststats.note_links(cand, 1)
    assert hoststats.one_connection({'host': 'vidoza'}) and not hoststats.links_unknown(cand)
    later = hoststats.time.time() + hoststats.LINKS_KEPT + 60
    monkeypatch.setattr(hoststats.time, 'time', lambda: later)
    assert hoststats.links_unknown(cand)


class _Watched(object):
    """Lecteur factice pour Probe."""

    def __init__(self, url):
        self.url, self.paused = url, 0

    def getPlayingFile(self):
        return self.url

    def pause(self):
        self.paused += 1


@pytest.fixture
def probing(home, settings, monkeypatch):
    home[relay.PORT] = '4567'
    noted = []
    monkeypatch.setattr(hoststats, 'links_unknown', lambda cand: True)
    monkeypatch.setattr(hoststats, 'note_links', lambda cand, count: noted.append(count))

    def build(url, answer):
        import xbmc
        monkeypatch.setattr(xbmc, 'Player', lambda: _Watched(url), raising=False)
        monkeypatch.setattr(relay, 'only_one', lambda u: answer)
        return relay.Probe({'host': 'vidoza'}), noted
    return build


def test_a_new_host_is_checked_once_the_video_is_open(probing):
    probe, noted = probing('https://cdn.test/v.mp4', True)
    assert probe.wanted and probe.refused(lambda: False) and probe.url == 'https://cdn.test/v.mp4' and noted == [1]
    probe, noted = probing('https://cdn.test/v.mp4', False)
    assert not probe.refused(lambda: False) and noted[-1] == 2
    count = len(noted)
    probe, noted = probing('https://cdn.test/v.mp4', None)                    # pas de réponse nette : rien retenu
    assert not probe.refused(lambda: False) and len(noted) == count


def test_a_stream_in_pieces_is_not_checked_again(probing):
    probe, noted = probing('https://cdn.test/v.m3u8', True)
    assert not probe.refused(lambda: False) and noted == [2]


def test_a_video_already_relayed_is_not_checked(home, settings, monkeypatch):
    home[relay.PORT] = '4567'
    monkeypatch.setattr(hoststats, 'links_unknown', lambda cand: True)
    assert not relay.Probe({'host': 'vidoza'}, True).wanted
    assert not relay.Probe({'host': 'x', 'offline': True}).wanted


def test_vstream_link_keeps_everything_but_the_address():
    out = vstream.params_of(vstream.with_media(OTHER, 'http://127.0.0.1:1/raketa/a/b.mp4'))
    assert out['sMediaUrl'] == 'http://127.0.0.1:1/raketa/a/b.mp4' and out['sHosterIdentifier'] == 'lien_direct'
    assert out['sFileName'] == 'Dark' and out['function'] == 'play'
