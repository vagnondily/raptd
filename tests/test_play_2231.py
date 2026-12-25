# -*- coding: utf-8 -*-
"""2.23.1 : avancer dans une vidéo, « Passer l'intro », sous-titres français puis anglais, même site
pour l'épisode suivant."""
import os
import re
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


def test_asking_for_subtitles_looks_for_a_file_not_the_track_already_there(finder):
    made = finder(ENGLISH_TRACK, [('English', 'subdl')], {'subdl': 'en.srt'})
    assert made.search(token=1, filename='film', tell=True) and made.loaded == ['en.srt'] and not made.chosen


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
    shared.cache['ep'] = {'ranked': [_cand('vf', 1080, site='French Stream', alive='?')]}
    assert not player._shared_link('ep', PREF)                                # le même site est prêt : lui d'abord
    shared.cache['ep'] = {'ranked': [_cand('vf', 1080, site='French Stream')]}
    assert player._shared_link('ep', PREF)                                    # jamais vérifié : pas mieux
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


def test_nothing_found_on_the_same_site_keeps_the_links_already_prepared(shared, monkeypatch):
    monkeypatch.setattr(player, 'show_pref', lambda info: PREF)
    monkeypatch.setattr(player, 'prefs_from_settings', lambda: sources.Prefs(**FR))
    monkeypatch.setattr(player.crawler, 'find_sources', lambda *a, **k: ([], [], 0))          # réseau coupé
    shared.cache['ep'] = {'ranked': [_cand('vf', 1080, site='Autre')], 'near': 'autre'}
    ranked = player.find_ranked(crawler.Work('episode', 'Dark', season=1, episode=2), 'ep', same_site=True)[0]
    assert [c['site'] for c in ranked] == ['Autre'] and shared.cache['ep']['ranked']


def test_a_language_alone_never_beats_the_quality_rules():
    elsewhere = dict(PREF, site='parti', host='parti')
    cands = [_cand('multi', 2160, 1, host='a'), _cand('vf', 720, 2, host='b')]
    ranked, _ = sources.rank(cands, sources.Prefs(lang_order=1, min_quality=2, quality_first=True))
    assert linkpref.same_kind_first(ranked, elsewhere)[0]['height'] == 2160
    assert linkpref.same_kind_first(ranked, dict(elsewhere, chosen=True))[0]['lang'] == 'vf'      # choisi à la main


def test_the_same_site_is_searched_even_without_the_season_in_its_titles():
    work = crawler.Work('episode', 'Dark', season=2, episode=2)
    items = [dict(_result('autre%d' % i, 'Dark S2'), params={'site': 'autre%d' % i}) for i in range(7)]
    items.append({'label': 'Dark', 'path': 'fs', 'folder': True, 'params': {'site': 'french_stream'}})
    assert crawler.pick_results(work, items, None, PREF)[0]['path'] == 'fs'
    # …mais pas pour un autre titre, seulement ressemblant.
    items = [_result('un', 'The Dark Night Returns')] + [_result('french_stream', 'The Dark Night of Something Else')]
    items[0]['params'].pop('sSeason'), items[1]['params'].pop('sSeason')
    picked = crawler.pick_results(crawler.Work('episode', 'The Dark Night Returns', season=1, episode=1), items, None, PREF)
    assert picked[0]['path'] == 'un'


@pytest.mark.parametrize('pref,found,limit', [
    (PREF, 'vf', 5), (dict(PREF, lang='vostfr'), 'vostfr', crawler.NEAR_WAIT + 4)])
def test_no_waiting_once_the_same_site_answered_or_had_only_subtitles(monkeypatch, pref, found, limit):
    stop, now = threading.Event(), [0.0]

    def explore(self, result, rank):
        if result['path'] == 'lent':
            stop.wait(5)                                        # 2e résultat du même site, très lent
        else:
            self.found.append(_cand('vf', 1080, rank, site=result['params']['site']))

    def sleep(seconds):
        now[0] += seconds
        time.sleep(0.005)
    monkeypatch.setattr(crawler.Explorer, 'explore', explore)
    items = [dict(_result('french_stream'), path='a'), dict(_result('french_stream'), path='lent')]
    ranked, _, _ = crawler.find_sources(crawler.Work('episode', 'Dark', season=1, episode=2), lambda path: items,
                                        sources.Prefs(**FR), clock=lambda: now[0], sleep=sleep, near=pref)
    stop.set()
    assert ranked and now[0] < 5


def test_a_torrent_from_another_box_does_not_replace_the_site_already_ready(shared, monkeypatch):
    entry = {'play': 'plugin://plugin.video.elementum/play?x', 'name': 'Dark.S01E02', 'lang': ''}
    monkeypatch.setattr(player.sync, 'shared_torrent', lambda key: dict(entry))
    pref = [{}]
    monkeypatch.setattr(player, 'show_pref', lambda info: pref[0])
    first = lambda: player._shared_torrent_first({'key': 'ep'})
    assert first()
    pref[0] = PREF
    assert not first() and player._shared_torrent({'key': 'ep'})               # langue inconnue : secours seulement
    entry['lang'] = 'multi'
    assert first()
    shared.cache['ep'] = {'ranked': [_cand('vf', 1080, site='French Stream', alive='ok')]}
    assert not first()


def test_french_found_by_another_box_beats_the_subtitled_version_of_the_same_site(shared):
    pref = dict(PREF, lang='vostfr')
    shared.cache['ep'] = {'ranked': [_cand('vostfr', 1080, site='French Stream', alive='ok', foreign=True)]}
    shared.give(lang='vf', site='autre')
    assert player._shared_link('ep', pref)
    assert not player._shared_link('ep', dict(pref, chosen=True))             # VOSTFR choisi à la main


def test_a_reconnection_does_not_forget_the_site_and_the_language(monkeypatch, settings):
    info = {'host': 'uqload', 'lang': 'vf', 'site': 'French Stream', 'height': 1080}
    monkeypatch.setattr(player, 'resume_store', lambda: types.SimpleNamespace(
        get=lambda key: {'last_source': 'plugin://lien', 'last_source_info': info}))
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(get=lambda key, age: None))
    monkeypatch.setattr(player, 'without_bad', lambda ranked, key: ranked)
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, 'T', lambda n: '%s')
    tried = []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, *a, **k: tried.extend(cands) or True)
    assert player.reconnect({'key': 'ep', 'source': 'plugin://lien', 'source_host': 'x', 'title': 'Dark'}, 300)
    assert tried == [dict(info, path='plugin://lien')]
    del tried[:]
    assert player.reconnect({'key': 'ep', 'source': '/films/dark.mp4', 'title': 'Dark'}, 300)
    assert tried[0]['offline']                                   # vidéo téléchargée : la série garde son site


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


def test_a_stream_in_pieces_never_goes_through_the_relay(home, settings, tmp_path, monkeypatch):
    """Noté « une seule connexion » après une coupure, un hébergeur de flux en morceaux faisait demander
    son lien deux fois à vStream (jusqu'à 10 s de plus à chaque lancement, pendant deux semaines)."""
    from raketa import downloads
    home[relay.PORT] = '4567'
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path / parts[-1]))
    asked, cand = [], {'host': 'filelions', 'path': OTHER}
    monkeypatch.setattr(downloads, 'resolve', lambda *a: asked.append(1) or 'https://cdn.test/hls/master.m3u8')
    hoststats.note_links(cand, 1)
    assert relay.through(cand, OTHER) == '' and len(asked) == 1
    assert not hoststats.one_connection(cand)                    # la note fausse est corrigée tout de suite
    assert relay.through(cand, OTHER) == '' and len(asked) == 1


def test_okru_keeps_the_address_vstream_recognises():
    """« &ct=6& » dit à vStream de lire cette adresse avec inputstream.adaptive : jamais remplacée."""
    assert not relay.fits('https://vd1.okcdn.ru/?expires=1&type=1&ct=6&id=2&sig=x|User-Agent=x')
    assert relay.fits('https://vd1.okcdn.ru/?expires=1&type=1&ct=0&id=2&sig=x|User-Agent=x')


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


# --- Le bon film : réponses de vStream --------------------------------------------------------------

class _Playlist(object):
    """Liste de lecture de Kodi : commune à toutes les extensions."""

    def __init__(self):
        self.items = []

    def size(self):
        return len(self.items)

    def __getitem__(self, index):
        link, label = self.items[index]
        return types.SimpleNamespace(getPath=lambda: link, getLabel=lambda: label)

    def remove(self, link):
        self.items = [one for one in self.items if one[0] != link]


class _Turns(object):
    """Horloge et attente : chaque tour avance de 0,25 s et joue ce qui était prévu."""

    def __init__(self, monkeypatch, module):
        self.now, self.plan = 5000.0, []
        monkeypatch.setattr(module.time, 'time', lambda: self.now)
        monkeypatch.setattr(kodi, 'monitor', lambda: self)

    def abortRequested(self):
        return False

    def waitForAbort(self, seconds=0):
        self.now += seconds
        for step in [one for one in self.plan if one[0] <= self.now]:
            self.plan.remove(step)
            step[1]()
        return False


@pytest.fixture
def answers(home, monkeypatch):
    import xbmc
    from raketa import downloads
    world = types.SimpleNamespace(list=_Playlist(), asked=[], turns=_Turns(monkeypatch, downloads), dl=downloads)
    monkeypatch.setattr(xbmc, 'PLAYLIST_VIDEO', 1, raising=False)
    monkeypatch.setattr(xbmc, 'PlayList', lambda kind: world.list, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda text, *a: world.asked.append(
        vstream.params_of(text[len('RunPlugin('):-1])), raising=False)

    def answer(number, link):
        assert world.asked[number]['function'] == 'addToPlaylist'
        world.list.items.append((link, world.asked[number]['sFileName']))
    world.answer = answer
    return world


def test_the_answer_for_the_film_left_with_back_never_plays_as_another_film(answers, home):
    """Clic sur A, Retour, clic sur B : le lien de A, arrivé en retard, partait sous le nom de B."""
    a, b = OTHER.replace('sFileName=Dark', 'sFileName=Film+A'), OTHER.replace('sFileName=Dark', 'sFileName=Film+B')
    answers.list.items.append(('https://ailleurs.test/perso.mp4', 'Ma vidéo'))
    assert answers.dl.resolve({'path': a}, cancelled=lambda: answers.turns.now > 5001) == ''
    assert home[answers.dl.WAITING] == 'late'                    # sa notification reste cachée
    start = answers.turns.now
    answers.turns.plan = [(start + 1, lambda: answers.answer(0, 'https://cdn.test/A.mp4')),
                          (start + 3, lambda: answers.answer(1, 'https://cdn.test/B.mp4'))]
    assert answers.dl.resolve({'path': b}) == 'https://cdn.test/B.mp4'
    assert answers.asked[1]['sFileName'].startswith('Film B #r')
    answers.dl.sweep()                                           # (le service, chaque seconde)
    assert answers.list.items == [('https://ailleurs.test/perso.mp4', 'Ma vidéo')]
    assert home[answers.dl.WAITING] == 'late'
    answers.turns.now += answers.dl.LATE + 1
    answers.dl.sweep()
    assert not home.get(answers.dl.WAITING) and not home.get(answers.dl.DROPPED)


def test_the_mark_of_a_request_is_never_shown(answers):
    """vStream annonce « Liste de lecture : <sFileName> » à chaque lien demandé, donc à chaque lancement :
    « Dark #r4445ff70ce » passait sur l'écran de recherche."""
    answers.dl.resolve({'path': OTHER}, wait=1)
    assert re.match(r'Dark #r[0-9a-f]{10}$', answers.asked[0]['sFileName'])
    root = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'DialogNotification.xml')
    with open(root, encoding='utf-8') as handle:
        shown = re.findall(r'<visible>(.*?)</visible>', handle.read())[0]
    assert shown.endswith('+ [!String.IsEqual(Control.GetLabel(401),Liste de lecture) | '
                          '!String.Contains(Control.GetLabel(402),#r)]')


def test_a_dead_link_does_not_make_us_wait_25_seconds(answers, settings, home, monkeypatch):
    home[relay.PORT] = '4567'
    monkeypatch.setattr(hoststats, 'one_connection', lambda cand: True)
    assert relay.through({'host': 'vidoza', 'path': OTHER}, OTHER) == ''
    assert 9.5 < answers.turns.now - 5000 < 11


def test_two_requests_at_once_do_not_mix(answers):
    """Téléchargement en fond pendant un clic : chacun son lien."""
    got = []
    answers.turns.plan = [(5000.2, lambda: got.append(answers.dl.resolve({'path': DIRECT}))),
                          (5001, lambda: answers.answer(1, 'https://cdn.test/2.mp4')),
                          (5002, lambda: answers.answer(0, 'https://cdn.test/1.mp4'))]
    assert answers.dl.resolve({'path': OTHER}) == 'https://cdn.test/1.mp4' and got == ['https://cdn.test/2.mp4']
    assert answers.list.items == []


# --- Vérification d'un hébergeur nouveau ------------------------------------------------------------

@pytest.fixture
def silent(home, settings, monkeypatch):
    """Lecteur qui joue ; l'hébergeur ne répond pas du tout à la deuxième connexion."""
    import xbmc
    home[relay.PORT] = '4567'
    world = types.SimpleNamespace(paused=False, noted=[], hold=threading.Event(), answer=None)

    class Player(object):
        def getPlayingFile(self):
            return 'https://cdn.test/v.mp4'

        def pause(self):
            world.paused = not world.paused

    def only_one(url):
        world.hold.wait(20)
        return world.answer
    monkeypatch.setattr(relay, 'PROBE', 0.3)
    monkeypatch.setattr(relay, 'only_one', only_one)
    monkeypatch.setattr(hoststats, 'links_unknown', lambda cand: True)
    monkeypatch.setattr(hoststats, 'note_links', lambda cand, count: world.noted.append(count))
    monkeypatch.setattr(xbmc, 'Player', Player, raising=False)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda cond: {
        'Player.Playing': not world.paused, 'Player.Paused': world.paused}.get(cond, False), raising=False)
    yield world
    world.hold.set()


def test_silence_is_an_answer(silent):
    probe = relay.Probe({'host': 'vidoza'})
    assert not probe.refused()                                   # (l'image arrive : on n'attend pas encore)
    began = time.time()
    assert probe.refused(lambda: False) and silent.noted == [1]
    assert time.time() - began < 2


def test_the_video_never_stays_paused_after_the_check(silent):
    probe = relay.Probe({'host': 'vidoza'})
    threading.Timer(1.1, silent.hold.set).start()                # répond juste après la mise en pause
    silent.answer = False
    assert not probe.refused(lambda: False)
    assert not silent.paused and silent.noted == [2]
    assert not probe.refused() and silent.noted == [2]           # retenu une seule fois


class _Text(str):
    def __mod__(self, values):
        return ''


def _play_one(monkeypatch, wait, probe, playing=False):
    """play_candidates avec une source ; renvoie (réponse, rapport, vidéos arrêtées)."""
    stopped, report = [], {}

    class _Watcher(object):
        def play(self, path, item):
            pass
    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda *a, **k: None)
    monkeypatch.setattr(player, '_wait_for_start', wait)
    monkeypatch.setattr(player, '_abandon_opening', lambda *a: stopped.append(1))
    monkeypatch.setattr(player, '_offline', lambda: False)
    monkeypatch.setattr(player, '_show_picture', lambda *a: None)
    monkeypatch.setattr(player, 'T', lambda number: _Text())
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, 'hold_remote', lambda **k: None)
    monkeypatch.setattr(player, 'sources', types.SimpleNamespace(describe=lambda cand: cand['path']))
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: None)
    monkeypatch.setattr(player.relay, 'through', lambda *a: '')
    monkeypatch.setattr(player.relay, 'Probe', lambda *a: types.SimpleNamespace(wanted=True, refused=probe, url=''))
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(kodi, 'playing_video', lambda: playing)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(isPlaying=lambda: False), raising=False)
    out = player.play_candidates(None, [{'path': 'a', 'host': 'a'}], {'title': 'T'}, report=report)
    return out, report, stopped


def test_back_during_the_check_stops_the_video(home, settings, monkeypatch):
    def probe(cancelled=None):
        home[player.LOADING_CANCEL] = '1'                        # Retour pendant la vérification
        return False
    out, report, stopped = _play_one(monkeypatch, lambda *a, **k: True, probe)
    assert out is False and report['cancelled'] and stopped


def test_the_check_is_never_done_on_the_video_we_leave(home, settings, monkeypatch):
    seen, asked = [], []

    def wait(watcher, timeout, cancelled, outcome=None, on_wait=None, give_up=None, before=False):
        seen.append((give_up, before))
        outcome['opened'] = True
        return False
    out, report, stopped = _play_one(monkeypatch, wait, lambda *a: asked.append(1), playing=True)
    assert out is False and seen == [(None, True)] and not asked


# --- Relances, relais du service ---------------------------------------------------------------------

@pytest.mark.parametrize('online, noted', [([True], ['zonetest']), ([False, True], [])])
def test_a_host_blocked_by_a_jump_is_noted_before_the_relaunch(home, settings, monkeypatch, online, noted):
    """Dès la première fois. Mais si la box n'avait plus internet, l'hébergeur n'y est pour rien."""
    done, notes = [], []
    svc = service.Service.__new__(service.Service)
    svc.monitor = types.SimpleNamespace(waitForAbort=lambda s: False, abortRequested=lambda: False)
    svc.player = types.SimpleNamespace(isPlaying=lambda: False)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    monkeypatch.setattr(service.stall, 'online', lambda *a, **k: online.pop(0))
    monkeypatch.setattr(service.player, 'back_pressed', lambda: False)
    monkeypatch.setattr(service.player, 'clear_loading', lambda: None)
    monkeypatch.setattr(kodi, 'set_activity', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(hoststats, 'note_links', lambda cand, count: notes.append((cand['host'], count, len(done))))
    svc._wait_and_relaunch(lambda: done.append(1) or True, [], threading.Event(), 'zonetest')
    assert done and notes == [(name, 1, 0) for name in noted]


def test_the_relay_opens_the_same_door_after_an_update(home, monkeypatch):
    first = relay.start()
    port = home[relay.PORT]
    relay.stop(first)
    assert not home.get(relay.PORT) and home[relay.LAST_PORT] == port
    again = relay.start()
    assert home[relay.PORT] == port
    room = []
    monkeypatch.setattr(again, 'tidy', lambda kept=None: room.append(kept))
    relay.make_room()                                            # un téléchargement va commencer
    assert room == [0]
    relay.stop(again)
    relay.make_room()


@pytest.mark.parametrize('usb, chosen, blocks', [('refuse', 'box', 200), ('accepte', 'cle', 1024)])
def test_the_reserve_only_goes_where_the_box_can_write(monkeypatch, tmp_path, usb, chosen, blocks):
    from raketa import downloads, perf
    box, key = tmp_path / 'box', tmp_path / 'cle'
    box.mkdir()
    key.mkdir()
    if usb == 'refuse':
        (key / '.raketa-reserve').mkdir()        # l'ouverture échoue, comme sur une clé en lecture seule
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(box.joinpath(*parts[1:])))
    monkeypatch.setattr(downloads, 'folder', lambda: str(key))
    monkeypatch.setattr(downloads, 'free_space', lambda folder: relay.SPARE + (
        200 * relay.MB if folder == str(box) else 60000 * relay.MB))
    monkeypatch.setattr(perf, 'light_mode', lambda: True)
    assert relay._room() == (str(tmp_path / chosen / '.raketa-reserve'), blocks)
    assert not (box / '.raketa-reserve').exists()


def test_a_finger_beside_the_skip_button_shows_the_controls(monkeypatch, windows):
    sent = []
    monkeypatch.setattr(windows.xbmc, 'executebuiltin', lambda text, *a: sent.append(text), raising=False)

    def touch(number, dialog):
        dialog.onAction(types.SimpleNamespace(getId=lambda: number))
    dialog = windows.SkipDialog.create(label='Passer')
    for number in (107, 401, 511, 521):                          # curseur qui bouge : rien
        touch(number, dialog)
    assert sent == ['Action(OSD,fullscreenvideo)', 'Action(stepback)', 'Action(stepforward)']
    dialog.onClick(3101)                                         # sur le bouton : passé, rien d'autre
    touch(401, dialog)
    assert len(sent) == 3 and dialog.result == 'skip'


def test_only_one_question_to_resume():
    """vStream pose « Reprendre la lecture » dès qu'un titre qu'il connaît s'ouvre avant 3 min (« Depuis le
    début », ou reprise qui attend l'hébergeur) : par-dessus la réponse déjà donnée à Raketa Flow."""
    folder = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
    with open(os.path.join(folder, 'Timers.xml'), encoding='utf-8') as handle:
        timer = handle.read().split('<name>raketa_vstream_resume</name>')[1].split('</timer>')[0]
    question = 'String.IsEqual(Control.GetLabel(1),Reprendre la lecture)'
    ours = 'String.IsEmpty(Window(Home).Property(raketa.playing))'
    assert '<onstart>Dialog.Close(selectdialog,true)</onstart>' in timer
    assert question in timer and '!' + ours in timer             # lancée depuis vStream : elle reste
    with open(os.path.join(folder, 'DialogSelect.xml'), encoding='utf-8') as handle:
        dialog = handle.read()
    assert '<visible>%s | !%s</visible>' % (ours, question) in dialog
    assert player.PLAYING_PROPERTY == 'raketa.playing'
