# -*- coding: utf-8 -*-
"""2.25.2 : changer la langue d'une vidéo MULTI (une touche, sans recherche, retenue pour la série), avancer
ensuite, et bouton « Passer l'intro » discret."""
import os
import re
import sys
import types
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_nextprep as prep  # noqa: E402
import test_playback_225 as play  # noqa: E402
from test_play_2231 import windows  # noqa: E402,F401
from test_relay import Host, quick, world  # noqa: E402,F401

from raketa import adaptive, kodi, linkpref, links, player, service, subs, tracks, voices  # noqa: E402

FIXTURES = (quick, world, windows)
ROOT = os.path.join(os.path.dirname(__file__), '..')
MASTER = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Français",LANGUAGE="fr",DEFAULT=YES,URI="fr.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Japonais",LANGUAGE="ja",URI="ja.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=3000000,AUDIO="a"
video.m3u8
"""
FR, EN, JA = ({'index': i, 'language': code, 'name': name} for i, code, name in
              ((0, 'fre', 'VF'), (1, 'eng', 'VO'), (2, 'jpn', '')))


# --- Les langues -----------------------------------------------------------------------------------

@pytest.mark.parametrize('said, expected', [
    ('fr', 'fre'), ('fra', 'fre'), ('fr-FR', 'fre'), ('FRE', 'fre'), ('fr\x00', 'fre'), ('ja', 'jpn'), ('de', 'ger'),
    ('und', ''), ('', ''), (None, ''), ('xx', 'xx')])
def test_one_code_per_language(said, expected):
    assert voices.code(said) == expected


def test_a_language_with_a_stray_zero_is_named():
    """Le lecteur de Kodi rend « fr\\0 » : le panneau affichait « Inconnue » pour toutes les langues."""
    assert tracks.language_name('fr\x00') == tracks.language_name('fr') != tracks.language_name('')
    assert subs.norm('fr\x00') == 'fr'


@pytest.mark.parametrize('choice, current, expected', [
    ({'lang': 'jpn'}, 0, 2), ({'lang': 'jpn'}, 2, None), ({'lang': 'ita'}, 0, None), ({}, 0, None), (None, 0, None)])
def test_the_chosen_track_is_found(choice, current, expected):
    assert voices.pick([FR, EN, JA], choice, current) == expected


def test_two_tracks_of_the_same_language():
    vff, vfq = dict(FR, name='VFF'), dict(FR, index=1, name='VFQ')
    blind = dict(FR, index=0, name='Audiodescription', isimpaired=True)
    assert voices.pick([vff, vfq], {'lang': 'fre', 'name': 'vfq'}, 0) == 1
    assert voices.pick([vff, vfq], {'lang': 'fre', 'name': 'autre'}, 0) is None      # déjà en français
    assert voices.pick([blind, vfq], {'lang': 'fre'}, 5) == 1                         # jamais l'audiodescription


def test_old_choices_leave():
    now = 1000 * 24 * 3600
    entries = {'vieux': {'lang': 'fre', 'at': 0}, 'bon': {'lang': 'jpn', 'at': now - 5}, 'cassé': 'x'}
    assert list(voices.trimmed(entries, now)) == ['bon']
    many = dict((str(i), {'lang': 'fre', 'at': now - i}) for i in range(voices.KEEP + 20))
    assert len(voices.trimmed(many, now)) == voices.KEEP and '0' in voices.trimmed(many, now)


# --- Vidéo en morceaux avec plusieurs langues --------------------------------------------------------

@pytest.mark.parametrize('text, expected', [
    (MASTER, True), (MASTER.replace(',URI="fr.m3u8"', ''), True),
    (MASTER.replace(',URI="fr.m3u8"', '').replace(',URI="ja.m3u8"', ''), False),     # langues dans la vidéo
    (MASTER.replace('Japonais', 'Français').replace('"ja"', '"fr"'), False),            # une seule langue
    (MASTER.replace('TYPE=AUDIO', 'TYPE=SUBTITLES'), False), ('#EXTM3U\n#EXTINF:4,\na.ts\n', False), ('', False)])
def test_only_separate_languages_change_the_reader(text, expected):
    assert links.several_voices(text) is expected


@pytest.mark.parametrize('text, expected', [
    (MASTER, links.VOICES),
    (MASTER.split('#EXT-X-MEDIA')[0] + '#EXT-X-STREAM-INF:BANDWIDTH=1\n' + 'x' * 5000 + '\n'
     + MASTER[len('#EXTM3U\n'):], links.VOICES),                  # langues annoncées loin dans la liste
    ('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvideo.m3u8\n', links.HLS)])
def test_the_link_check_sees_the_languages(text, expected):
    host = Host(data=text.encode('utf-8'), type='application/vnd.apple.mpegurl')
    try:
        found, _final, mime = links.look(host.url, 'Kodi')
    finally:
        host.close()
    assert found == links.OK and mime == expected


class _Item(object):
    def __init__(self):
        self.props, self.mime = {}, ''

    def setMimeType(self, mime):
        self.mime = mime

    def setContentLookup(self, wanted):
        pass

    def setPath(self, path):
        self.path = path

    def setProperty(self, name, value):
        self.props[name] = value


@pytest.mark.parametrize('installed', [True, False])
def test_several_languages_open_with_the_light_reader(monkeypatch, installed):
    monkeypatch.setattr(links.relay, 'only_one', None, raising=False)
    import xbmc
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda cond: installed, raising=False)
    item = _Item()
    assert not links.dress(item, 'https://a/m.m3u8|Referer=x', links.VOICES)       # vStream n'en veut pas : respecté
    assert links.dress(item, 'https://a/m.m3u8|Referer=x', links.VOICES, True) is installed
    assert item.mime == links.HLS                                      # Kodi ne connaît pas « ;voices »
    assert item.props.get('inputstream') == ('inputstream.adaptive' if installed else None)


@pytest.mark.parametrize('slow, back, plain, tries', [
    (False, False, False, 2), (True, False, False, 1), (False, True, False, 1), (False, False, True, 1)])
def test_a_refused_stream_is_retried_with_the_usual_reader(monkeypatch, box, slow, back, plain, tries):
    """plain : ce lecteur a déjà refusé cet hébergeur, l'habituel est pris tout de suite. slow : serveur muet, il se
    tairait aussi pour la liste entière (le lien suivant attendait deux fois plus longtemps)."""
    opened, asked, gone, noted = [], [], [], []

    class _Watcher(object):
        def play(self, path, item):
            opened.append(path)

    def wait(watcher, timeout, cancelled, outcome=None, on_wait=None, give_up=None, before=False):
        gone.append(back)
        outcome.update({'slow': True} if slow else {})
        return plain or len(opened) > 1

    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda info, path, at=0, resolved=False: _Item())
    monkeypatch.setattr(player, '_wait_for_start', wait)
    monkeypatch.setattr(player, '_offline', lambda: False)
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number))
    for name in ('set_loading', 'set_progress', 'clear_loading', '_abandon_opening', 'hold_remote'):
        monkeypatch.setattr(player, name, lambda *a, **k: 0)
    monkeypatch.setattr(player, 'back_pressed', lambda *a: bool(gone and gone[-1]))
    monkeypatch.setattr(player, 'sources', types.SimpleNamespace(describe=lambda c: c['path']))
    monkeypatch.setattr(player.vstream, 'params_of', lambda path: {})
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: None)
    monkeypatch.setattr(player.hoststats, 'wants_plain', lambda cand: plain)
    monkeypatch.setattr(player.hoststats, 'note_plain', noted.append)
    monkeypatch.setattr(links, 'checked',
                        lambda url, *a, **k: asked.append(url) or (links.OK, url, links.VOICES))
    monkeypatch.setattr(links, 'dress', lambda item, path, mime, wish=None: False)
    monkeypatch.setattr(links, 'with_one_voice', lambda url, info, path: ('http://127.0.0.1:1/voices/x.m3u8', [], 0))
    monkeypatch.setattr(player.relay, 'through', lambda cand, path, mime: '')
    monkeypatch.setattr(player.relay, 'Probe', lambda *a: types.SimpleNamespace(wanted=False, refused=lambda *b: False, url=''))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(isPlaying=lambda: False), raising=False)
    monkeypatch.setattr(voices, 'before_open', lambda info: None)
    cand = {'path': 'https://a/m.m3u8', 'host': 'a', 'lang': 'multi'}
    result = player.play_candidates(None, [cand], {'title': 'T'})
    assert len(opened) == tries and bool(result) is not (back or slow) and len(noted) == (1 if tries == 2 else 0)
    assert len(asked) <= 1                                       # le lien n'est pas redemandé
    assert opened[-1] == ('https://a/m.m3u8' if tries == 2 or plain else 'http://127.0.0.1:1/voices/x.m3u8')


def test_a_host_the_light_reader_cannot_play_is_remembered(box):
    from raketa import hoststats
    cand = {'host': 'Voe'}
    assert not hoststats.wants_plain(cand)
    hoststats.note_links(cand, 2)
    hoststats.note_plain(cand)
    assert hoststats.wants_plain(cand) and not hoststats.one_connection(cand) and not hoststats.links_unknown(cand)
    assert not hoststats.wants_plain(cand, now=2e9 + hoststats.PLAIN_KEPT) and not hoststats.wants_plain({'host': 'autre'})


# --- La langue choisie décide des liens ----------------------------------------------------------------

@pytest.mark.parametrize('lang, voice, expected', [
    ('vf', 'fre', True), ('multi', 'fre', True), ('vostfr', 'fre', False), ('vo', 'fre', False),
    ('vf', 'jpn', False), ('multi', 'jpn', True), ('vostfr', 'jpn', True), ('', 'jpn', None), ('vf', '', None)])
def test_which_links_have_the_voice(lang, voice, expected):
    assert linkpref.speaks(lang, voice) is expected


def test_a_link_without_the_voice_changes_the_language():
    assert linkpref.other_language({'lang': 'vf'}, {'voice': 'jpn'})
    assert not linkpref.other_language({'lang': 'vostfr'}, {'voice': 'jpn', 'lang': 'multi'})
    assert linkpref.other_language({'lang': 'vostfr'}, {'lang': 'multi'})            # sans choix : comme avant


def test_the_next_episode_keeps_the_voice_first():
    cands = [{'path': 'vf', 'lang': 'vf', 'host': 'h'}, {'path': 'multi', 'lang': 'multi', 'host': 'x'},
             {'path': 'dead', 'lang': 'multi', 'alive': 'dead'}, {'path': 'sub', 'lang': 'vostfr', 'foreign': True}]
    paths = lambda pref, torrent=False: [c['path'] for c in linkpref.same_kind_first(cands, pref, torrent)]
    assert paths({'voice': 'jpn'}) == ['multi', 'sub', 'vf', 'dead']             # jamais un lien mort devant
    assert paths({'voice': 'jpn', 'kind': 'link', 'host': 'h', 'lang': 'vf'}) == ['multi', 'sub', 'vf', 'dead']
    assert paths({'voice': 'fre', 'kind': 'torrent'})[-2:] == ['sub', 'dead']
    assert paths({}) == [c['path'] for c in cands]


@pytest.mark.parametrize('order, voice, first, last, french', [
    (1, '', 'vf', None, True), (1, 'jpn', 'multi', 'vf', False), (1, 'fre', 'vf', None, True)])
def test_the_voice_comes_before_the_usual_language(monkeypatch, order, voice, first, last, french):
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: order if key == 'lang_order' else default)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': default)
    monkeypatch.setattr(player.debrid, 'supported_names', lambda: ())
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    usual = player.prefs_from_settings()
    prefs = player.prefs_from_settings(voice)
    assert prefs.langs[0] == (first if voice else usual.langs[0]) and sorted(prefs.langs) == sorted(usual.langs)
    assert last is None or prefs.langs[-1] == last
    assert prefs.french_first is (french if voice else usual.french_first)


def _ranked():
    return [{'path': 'now', 'lang': 'multi', 'height': 1080}, {'path': 'sub', 'lang': 'vostfr', 'height': 720},
            {'path': 'vf', 'lang': 'vf', 'height': 480}]


@pytest.mark.parametrize('voice, expected', [('', 'vf'), ('fre', 'vf'), ('jpn', 'sub')])
def test_a_lighter_link_keeps_the_language(monkeypatch, voice, expected):
    """Une vidéo MULTI en français passait à une version sous-titrée au milieu du film."""
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(get=lambda k, a: {'ranked': _ranked()}))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(voices, 'choice', lambda info: {'lang': voice} if voice else {})
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(getTime=lambda: 120.0), raising=False)
    tried = []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, info, position, **more: tried.extend(cands) or True)
    monkeypatch.setattr(player, '_playing_info', lambda: {'key': 'k'})
    info = {'key': 'k', 'source': 'now', 'source_lang': 'multi', 'title': 'Film'}
    assert player.switch_quality(info, 'down') and [c['path'] for c in tried] == [expected, 'now']


def test_no_lighter_link_in_the_language_means_no_change():
    same = {'lang': 'multi', 'chosen': True, 'voice': ''}
    fits = lambda c: not linkpref.other_language(c, same)
    assert adaptive.lower_choice(_ranked()[:2], 'now', 600, fits) is None


# --- Le panneau -----------------------------------------------------------------------------------------

@pytest.fixture
def box(monkeypatch, tmp_path):
    """Kodi factice : réglage de langue, notifications, fichiers dans tmp_path."""
    found = types.SimpleNamespace(home=prep._Home(), value='French', calls=[], told=[])

    def rpc(method, params=None, **more):
        found.calls.append((method, params))
        if method == 'Settings.GetSettingValue':
            return {'value': found.value}
        if method == 'Settings.SetSettingValue':
            found.value = params['value']
            return True
        return {}
    monkeypatch.setattr(kodi, 'HOME', found.home)
    monkeypatch.setattr(kodi, 'jsonrpc', rpc)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: found.told.append(text))
    monkeypatch.setattr(kodi, 'user_path', lambda name: str(tmp_path / name))
    monkeypatch.setattr(kodi, 'profile_path', lambda *names: str(tmp_path / ('p_' + '_'.join(names))))
    monkeypatch.setattr(voices, '_english', lambda code: {'jpn': 'Japanese', 'fre': 'French', 'eng': 'English'}.get(code, ''))
    monkeypatch.setattr(player, '_playing_info', lambda: dict(EPISODE))
    return found


EPISODE = {'kind': 'episode', 'show_key': 'movie:tmdb7:', 'key': 'ep:tmdb7:1:2', 'play_url': 'plugin://x'}
PROPS = {'playerid': 1, 'audiostreams': [FR, EN, JA], 'currentaudiostream': FR}


def test_one_click_changes_the_language_and_keeps_it(box):
    assert tracks.choose_audio(PROPS, 2)
    assert ('Player.SetAudioStream', {'playerid': 1, 'stream': 2}) in box.calls
    assert box.home.getProperty(voices.CHANGED) == 'jpn' and len(box.told) == 1
    assert voices.choice(EPISODE)['lang'] == 'jpn'
    assert voices.choice({'show_key': 'movie:tmdb7:', 'key': 'ep:tmdb7:1:3'})['lang'] == 'jpn'     # épisode suivant
    assert not voices.choice({'key': 'movie:tmdb7:'}) and not voices.choice({}) and not voices.choice(None)


def test_the_language_already_playing_reloads_nothing(box):
    assert not tracks.choose_audio(PROPS, 0)
    assert not [c for c in box.calls if c[0] == 'Player.SetAudioStream'] and not box.home.props
    assert voices.choice(EPISODE)['lang'] == 'fre'                     # mais elle est retenue


def test_an_unknown_language_still_changes_the_track(box):
    props = dict(PROPS, audiostreams=[FR, {'index': 1, 'language': '', 'name': ''}])
    assert tracks.choose_audio(props, 1) and voices.choice(EPISODE) == {}
    assert box.home.getProperty(voices.CHANGED) == '?'


def test_another_language_is_offered_only_for_raketa_titles(monkeypatch, box):
    rows = tracks.audio_rows(PROPS, True)
    assert [r['index'] for r in rows] == [0, 1, 2, 'source'] and [r['selected'] for r in rows] == [True, False, False, False]
    assert len(tracks.audio_rows(PROPS)) == 3
    assert tracks.COMMANDS['source'] == 'raketa:source'


# --- Le réglage de Kodi ----------------------------------------------------------------------------------

def test_kodi_opens_the_title_in_the_chosen_language_then_forgets_it(box):
    voices.note(EPISODE, JA)
    voices.before_open(EPISODE)
    assert box.value == 'Japanese' and box.home.getProperty(voices.FORCED) == 'Japanese'
    voices.before_open(EPISODE)                                        # relance : rien à refaire
    assert voices.restore() and box.value == 'French' and not box.home.getProperty(voices.FORCED)
    assert not voices.restore()


def test_a_title_without_a_choice_gets_the_usual_language(box):
    voices.note(EPISODE, JA)
    voices.before_open(EPISODE)
    voices.before_open({'key': 'movie:tmdb9:2020'})
    assert box.value == 'French'


def test_a_language_changed_by_the_user_meanwhile_stays(box):
    voices.note(EPISODE, JA)
    voices.before_open(EPISODE)
    box.value = 'Italian'
    voices.restore()
    assert box.value == 'Italian' and not box.home.getProperty(voices.FORCED)


@pytest.mark.parametrize('replayed', [False, True])
def test_kodi_stopped_in_the_middle_of_a_title(box, replayed):
    voices.note(EPISODE, JA)
    voices.before_open(EPISODE)
    box.home.props.clear()                                             # Kodi a redémarré
    if replayed:                                                       # …et le titre repart aussitôt
        voices.before_open(EPISODE)
        assert not voices.after_restart() and box.value == 'Japanese'
        assert voices.restore() and box.value == 'French'
    else:
        assert voices.after_restart() and box.value == 'French'
        assert not voices.after_restart()


def test_the_usual_language_waits_for_the_end_of_the_title(monkeypatch, box):
    from raketa import setup
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': '')
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'set_setting', lambda *a: None)
    box.home.setProperty(voices.FORCED, 'Japanese')
    before = box.value
    assert setup.follow_audio_language() is False and box.value == before


# --- Le service ------------------------------------------------------------------------------------------

@pytest.fixture
def watch(monkeypatch, box):
    session = play._playing(3000, 600, show_key='movie:tmdb7:')
    svc = play._tracker(monkeypatch, session, box.home)
    svc.freeze, svc.label, svc.streams = service.stall.FreezeWatch(), 'fre', [FR, EN, JA]
    svc.subs = []
    svc._subtitles = svc.subs.append
    monkeypatch.setattr(service.xbmc, 'getInfoLabel', lambda name: svc.label, raising=False)
    monkeypatch.setattr(tracks, 'state', lambda: {'playerid': 1, 'audiostreams': svc.streams, 'currentaudiostream': FR})
    svc.clock = [1000.0]
    monkeypatch.setattr(service.time, 'time', lambda: svc.clock[0])
    monkeypatch.setattr(voices, 'usual', lambda: 'fre')
    return svc


def _sets(box):
    return [c[1]['stream'] for c in box.calls if c[0] == 'Player.SetAudioStream']


def test_the_choice_is_put_back_if_kodi_opened_another_track(watch, box):
    voices.note(watch.session.info, JA)
    watch._voice(watch.session)
    assert _sets(box) == [2] and watch.session.voice == 'jpn' and watch.subs == ['jpn']
    assert watch.freeze.jumping(watch.clock[0]) is not None            # ce rechargement n'est pas une coupure


def test_nothing_moves_without_a_choice(watch, box):
    for _ in range(3):
        watch._voice(watch.session)
        watch.clock[0] += 1
    assert not _sets(box) and not watch.subs and watch.session.voice == 'fre'
    assert not voices.choice(watch.session.info)


def test_languages_kodi_cannot_read_start_in_the_usual_one(watch, box):
    watch.streams, watch.label = [dict(FR, index=0, language='ja\x00'), dict(FR, index=1, language='fr\x00')], 'ja\x00'
    watch._voice(watch.session)
    assert _sets(box) == [1] and not voices.choice(watch.session.info)


def test_the_old_language_shown_during_the_change_is_not_a_choice(watch, box):
    """Sur un hébergeur lent, Kodi dit encore « français » pendant 17 s : le choix était effacé."""
    watch._voice(watch.session)
    tracks.choose_audio(PROPS, 2)
    for _ in range(20):
        watch._voice(watch.session)
        watch.clock[0] += 1
    assert voices.choice(EPISODE)['lang'] == 'jpn' and watch.subs == ['jpn']
    watch.label = 'jpn'
    watch._voice(watch.session)
    watch.label = 'eng'                                                # changée depuis une fenêtre de Kodi
    watch._voice(watch.session)
    # (du japonais à l'anglais, les sous-titres français ne changent pas : ceux réglés à la main restent)
    assert voices.choice(EPISODE)['lang'] == 'eng' and watch.subs == ['jpn']
    watch.clock[0] += 61
    watch.label = 'fre'
    watch._voice(watch.session)
    assert watch.subs == ['jpn', 'fre']


def test_a_change_is_not_a_slow_connection(watch, box):
    """Le rechargement comptait comme une coupure : un autre lien, dans une autre langue, était lancé."""
    session = watch.session
    watch._voice(session)
    box.home.setProperty(voices.CHANGED, 'jpn')
    watch._voice(session)
    jumping = watch.freeze.jumping(watch.clock[0]) is not None
    assert jumping
    slow = adaptive.StallWatch(watch.clock[0])
    states = [slow.update(True, watch.clock[0] + i, jumping) for i in range(25)]
    assert 'slow' not in states


def test_the_usual_language_returns_once_nothing_plays(monkeypatch, watch, box):
    asked = []
    monkeypatch.setattr(voices, 'restore', lambda: asked.append(1))
    monkeypatch.setattr(kodi, 'playing', lambda: False)
    box.home.setProperty(voices.FORCED, 'Japanese')
    watch.media_since = None
    for _ in range(4):                                                 # un épisode joue
        watch._usual_voice()
        watch.clock[0] += 5
    assert not asked
    watch.session = None
    for _ in range(2):
        watch._usual_voice()
        watch.clock[0] += 5
    assert asked == [1]


def test_subtitles_follow_the_new_voice(monkeypatch, box):
    """Son japonais choisi : sous-titres français, même si Kodi annonce encore l'ancienne piste."""
    asked = []
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s: False))
    monkeypatch.setattr(subs, '_kodi', lambda: (types.SimpleNamespace(getCondVisibility=lambda c: False), kodi))
    monkeypatch.setattr(subs, 'languages', lambda: ('fr', 'en'))
    monkeypatch.setattr(tracks, 'state', lambda: dict(PROPS, subtitles=[]))
    monkeypatch.setattr(subs, 'decide', lambda mode, lang, audio, version, embedded: asked.append(audio) or 'none')
    auto = subs.Auto()
    auto.player = types.SimpleNamespace(isPlayingVideo=lambda: True, getPlayingFile=lambda: 'http://a/v.mkv')
    auto._run(0, {}, 'jpn')
    auto._run(0, {})
    assert asked == ['jpn', 'fre']


# --- « Passer l'intro » discret ----------------------------------------------------------------------------

def _button(path, number):
    return next(c for c in ET.parse(path).iter('control') if c.get('id') == number)


def test_the_skip_button_is_small_and_never_a_white_block():
    plugin = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'skins', 'default')
    floating = _button(os.path.join(plugin, '1080i', 'raketa-skip.xml'), '3101')
    osd = _button(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'VideoOSD.xml'), '130')
    for one, media in ((floating, os.path.join(plugin, 'media')), (osd, os.path.join(ROOT, 'skin.raketaflow', 'media'))):
        assert int(one.findtext('height')) <= 60 and int(one.findtext('width')) <= 260
        assert one.find('texturenofocus').text.endswith('pill_quiet.png')
        for name in ('texturefocus', 'texturenofocus'):
            assert os.path.isfile(os.path.join(media, one.find(name).text))
            assert int(one.find(name).get('border')) * 2 == int(one.findtext('height'))     # bouts bien ronds
        assert 'raketa_touch' in ET.tostring(one, encoding='unicode') or one is floating       # plus grand au doigt
    assert floating.find('texturefocus').text == floating.find('texturenofocus').text          # pas de pavé blanc


def test_the_skip_button_fades_a_little_after_a_while(monkeypatch, windows):  # noqa: F811
    clock, props = [100.0], {}
    monkeypatch.setattr(windows.time, 'time', lambda: clock[0])
    dialog = windows.SkipDialog.create(label='Passer')
    dialog.setProperty = props.__setitem__
    dialog.setFocusId = lambda number: None
    dialog.onInit()
    dialog.settle()
    assert 'quiet' not in props
    clock[0] += dialog.QUIET_AFTER
    dialog.settle()
    assert props['quiet'] == 'true'


def test_the_player_button_says_language():
    texts = dict((line.split('\t')[0], line.rstrip('\n').split('\t')[1:]) for line in
                 open(os.path.join(ROOT, 'tools', 'i18n', 'skin.tsv'), encoding='utf-8') if '\t' in line)
    assert texts['31071'] == ['Language', 'Langue']


# --- « Autre langue… » : les autres liens, sans risque pour celui qui joue ----------------------------------

@pytest.mark.parametrize('other, heading, rows, start', [
    (True, 33544, ['MULTI2', 'VF'], -1), (False, 32316, ['32', 'MULTI', 'MULTI2', 'VF'], 1)])
def test_another_language_never_offers_to_throw_the_link_away(monkeypatch, box, other, heading, rows, start):
    info = {'key': 'k', 'source': 'a', 'play_url': 'plugin://x', 'source_lang': 'multi'}
    ranked = [{'path': 'a', 'lang': 'multi', 'n': 'MULTI'}, {'path': 'b', 'lang': 'multi', 'n': 'MULTI2'},
              {'path': 'c', 'lang': 'vf', 'n': 'VF'}]
    asked = []
    monkeypatch.setattr(player, '_playing_info', lambda: info)
    monkeypatch.setattr(player, '_playing_context', lambda i: (None, {}, 'a', ranked, []))
    monkeypatch.setattr(player, '_position_now', lambda: 90)
    monkeypatch.setattr(player, 'T', lambda number: number)
    monkeypatch.setattr(player, 'source_choices', lambda links_, torrents_, current: [('32', 'bad', None)] + [
        ((u'\u25b6 ' if c['path'] == current else '') + c['n'], 'link', c) for c in links_])
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(
        select=lambda title, labels, preselect=0: asked.append(
            (title, [t.replace(u'\u25b6 ', '') for t in labels], preselect)) or -1), raising=False)
    player.change_source(other_voice=other)
    assert asked == [(heading, rows, start)]


def test_another_language_without_another_link_says_so(monkeypatch, box):
    told = []
    monkeypatch.setattr(player, '_playing_info', lambda: {'key': 'k', 'source': 'a', 'play_url': 'plugin://x'})
    monkeypatch.setattr(player, '_playing_context', lambda i: (None, {}, 'a', [{'path': 'a', 'lang': 'vf'}], []))
    monkeypatch.setattr(player.kodi, 'notify', lambda text, **k: told.append(text))
    monkeypatch.setattr(player, 'T', lambda number: '%s' if number == 33322 else str(number))
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: 1 / 0, raising=False)
    searched = []
    monkeypatch.setattr(player, '_sources_behind',
                        lambda work, work_info, info, voice='': searched.append(voice) or ([], []))
    player.change_source(other_voice=True)
    assert told == ['33548'] and searched == ['und']              # cherchée ailleurs avant de le dire


@pytest.mark.parametrize('playing, kept', [('vf', ['multi', 'vostfr']), ('vostfr', ['vf', '', 'multi']), ('multi', [
    'multi', 'vostfr', 'vf', '']), ('', ['vf', '', 'multi', 'vostfr'])])
def test_links_with_the_same_sound_are_not_another_language(playing, kept):
    options = [('x', 'bad', None)] + [(lang, 'link', {'path': lang or 'none', 'lang': lang}) for lang in (
        'vf', '', 'multi', 'vostfr')] + [('here', 'link', {'path': 'here', 'lang': playing})]
    assert [label for label, _, _ in player.other_voices(options, 'here', playing)] == kept


def test_the_other_language_is_searched_when_the_list_has_none(monkeypatch, box):
    vf, sub = {'path': 'b', 'lang': 'vf'}, {'path': 's', 'lang': 'vostfr'}
    info = {'key': 'k', 'source': 'a', 'play_url': 'plugin://x', 'source_lang': 'vf'}
    searched, played, forgotten = [], [], []
    monkeypatch.setattr(player, '_playing_info', lambda: info)
    monkeypatch.setattr(player, '_playing_context', lambda i: (None, {'key': 'k'}, 'a', [{'path': 'a', 'lang': 'vf'}, vf], []))
    monkeypatch.setattr(player, '_position_now', lambda: 90)
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number))
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, 'source_choices', lambda links_, torrents_, current: [(c['path'], 'link', c) for c in links_])
    monkeypatch.setattr(player, '_sources_behind',
                        lambda work, work_info, info, voice='': searched.append(voice) or ([sub, vf], []))
    monkeypatch.setattr(voices, 'follow_link', lambda info, lang: forgotten.append(lang))
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(select=lambda t, labels, preselect=0: 0),
                        raising=False)
    monkeypatch.setattr(player, 'play_candidates',
                        lambda handle, cands, *a, **k: played.extend(c['path'] for c in cands) or True)
    player.change_source(other_voice=True)
    assert searched == ['und'] and forgotten == ['vostfr'] and played == ['s']


def _other(monkeypatch, info, ranked, pick=0, found=None, torrents_=(), dead=(), cancelled=False, returns=True):
    """change_source(other_voice=True) : lignes proposées, recherches, liens lancés, messages, panneau rouvert, et
    retour à la vidéo d'avant. dead : liens et torrents qui ne partent pas."""
    seen = {'rows': None, 'searched': [], 'played': [], 'told': [], 'panel': [], 'kept': [], 'screens': [],
            'back': []}
    state = {'info': dict({'key': 'k', 'source': 'a', 'play_url': 'plugin://x'}, **info)}
    monkeypatch.setattr(player, '_playing_info', lambda: state['info'])
    monkeypatch.setattr(player, '_playing_context', lambda i: (None, {'key': 'k'}, 'a', list(ranked), list(torrents_)))
    monkeypatch.setattr(player, '_position_now', lambda: 90)
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number))
    monkeypatch.setattr(player, 'set_loading', lambda info_, text='', simple=False: seen['screens'].append(simple))
    monkeypatch.setattr(player, 'source_choices', lambda links_, torrents_, current: [
        (c['path'], 'link', c) for c in links_] + [(e['uri'], 'torrent', e) for e in torrents_])
    monkeypatch.setattr(player, 'source_id', lambda entry: entry['uri'])
    monkeypatch.setattr(player, '_sources_behind',
                        lambda work, work_info, info, voice='': seen['searched'].append(voice) or found or ([], []))
    monkeypatch.setattr(voices, 'follow_link', lambda info, lang: seen['kept'].append(lang))
    monkeypatch.setattr(player.kodi, 'notify', lambda text, **k: seen['told'].append(str(text)))
    monkeypatch.setattr(player.xbmc, 'executebuiltin', lambda command, *a: seen['panel'].append(command), raising=False)
    monkeypatch.setattr(player.xbmc, 'getInfoLabel', lambda name: info.get('heard', ''), raising=False)

    def select(title, labels, preselect=0):
        seen['rows'] = labels
        return pick
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(select=select), raising=False)

    def start(cands, names, report):
        seen['played'].extend(names)
        alive = [c for c, name in zip(cands, names) if name not in dead]
        if not alive or cancelled:
            report.update({'cancelled': cancelled, 'told': cancelled})
            return False
        state['info'] = dict(state['info'], source_lang=alive[0].get('lang'), source='new')
        return True
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, *a, **k: start(
        cands, [c['path'] for c in cands], k['report']))
    monkeypatch.setattr(player, '_play_torrents', lambda handle, entries, info_, at, told: start(
        entries, [e['uri'] for e in entries], told))
    monkeypatch.setattr(player, 'reconnect', lambda info_, at, outcome: seen['back'].append((info_['source'], at)) or returns)
    monkeypatch.setattr(player, '_tell_not_started', lambda info_, outcome: seen['told'].append(
        'silence' if outcome.get('cancelled') else 'perdue'))
    player.change_source(other_voice=True)
    return seen


def _links(*langs):
    return [{'path': 'a', 'lang': langs[0]}] + [{'path': '%s%d' % (lang, n), 'lang': lang} for n, lang in enumerate(langs[1:])]


def test_a_dead_pick_tries_the_same_language_then_goes_back(monkeypatch, box):
    """La vidéo repartait dans la langue qu'on voulait quitter, sans un mot, et retenue pour les épisodes suivants."""
    ranked = _links('vf', 'vf', 'vostfr', 'vostfr')
    seen = _other(monkeypatch, {'source_lang': 'vf'}, ranked, dead=('vostfr1',))
    assert seen['rows'] == ['vostfr1', 'vostfr2'] and seen['played'] == ['vostfr1', 'vostfr2']
    assert not seen['told'] and not seen['back']                      # l'autre a la langue voulue : rien à dire
    assert seen['screens'] == [True]                                  # rien n'est cherché : pas d'étapes à l'écran
    seen = _other(monkeypatch, {'source_lang': 'vf'}, ranked, dead=('vostfr1', 'vostfr2'))
    assert seen['back'] == [('a', 90)] and seen['told'] == ['33549'] and not seen['panel']


@pytest.mark.parametrize('playing, langs, played', [
    ('vostfr', ('vf', 'multi', 'vostfr'), ['vf0', 'multi1']),         # la MULTI a aussi le français
    ('vf', ('vostfr', 'vf', 'vo', 'multi'), ['vostfr0', 'vo2', 'multi3']),
    ('vf', ('multi', 'vostfr', 'multi', 'vf'), ['multi0', 'multi2', 'vostfr1'])])
def test_a_dead_pick_tries_every_link_with_the_wanted_sound(monkeypatch, box, playing, langs, played):
    """« Aucune autre langue » s'affichait alors qu'un lien vivant de la liste l'avait."""
    ranked = _links(playing, *langs)
    first = played[0]
    seen = _other(monkeypatch, {'source_lang': playing}, ranked,
                  pick=[c['path'] for c in ranked if c['lang'] != playing].index(first), dead=(first,))
    assert seen['played'] == played and not seen['told'] and not seen['back']


def test_links_known_to_be_dead_are_said_and_not_tried_again(monkeypatch, box):
    from raketa import linkcheck
    ranked = _links('vostfr', 'vf', 'vf')
    ranked[2]['alive'] = linkcheck.DEAD
    seen = _other(monkeypatch, {'source_lang': 'vostfr'}, ranked, dead=('vf0',))
    assert seen['played'] == ['vf0'] and seen['back']
    monkeypatch.undo()
    monkeypatch.setattr(player, 'T', lambda number: '<%d>' % number)
    monkeypatch.setattr(player, 'sources', types.SimpleNamespace(describe=lambda c: c['path']))
    rows = [label for label, kind, _ in player.source_choices(ranked, [], 'a') if kind == 'link']
    assert ['<32315>' in label for label in rows] == [False, False, True]


@pytest.mark.parametrize('info, ranked, torrents_, dead', [
    ({'torrent': {'uri': 'a', 'lang': 'vostfr'}}, [{'path': 'v', 'lang': 'vf'}], [{'uri': 'a', 'lang': 'vostfr'}], 'v'),
    ({'source_lang': 'vostfr'}, [{'path': 'a', 'lang': 'vostfr'}], [{'uri': 't', 'lang': 'vf'}], 't'),
    ({'heard': 'French', 'source': '/storage/film.mkv'}, [{'path': 's', 'lang': 'vostfr'}], [], 's')])
def test_the_video_is_never_lost(monkeypatch, box, info, ranked, torrents_, dead):
    """Torrent, fichier de la box ou lien qui jouait : l'autre genre ne partait pas, et plus rien ne jouait."""
    monkeypatch.setattr(voices, 'code', lambda language, real=voices.code: 'fre' if language == 'French' else real(language))
    seen = _other(monkeypatch, info, ranked, torrents_=torrents_, dead=(dead,))
    assert seen['played'] == [dead] and seen['back'] == [(info.get('source', 'a'), 90)] and seen['told'] == ['33549']


@pytest.mark.parametrize('cancelled, returns, told, back', [(True, True, ['silence'], 0), (False, False, ['perdue'], 1)])
def test_back_during_the_change_stops_there(monkeypatch, box, cancelled, returns, told, back):
    for kind in ('link', 'torrent'):
        seen = _other(monkeypatch, {'source_lang': 'vf'}, _links('vf', 'vostfr') if kind == 'link' else [],
                      torrents_=[] if kind == 'link' else [{'uri': 't', 'lang': 'vostfr'}],
                      dead=('vostfr0', 't'), cancelled=cancelled, returns=returns)
        assert seen['told'] == told and len(seen['back']) == back


def test_too_many_dead_links_do_not_keep_the_video_away(monkeypatch, box):
    """Cinq essais en tout : au plus quatre pour la langue voulue, puis retour à la vidéo."""
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    names = ['s%d' % n for n in range(6)]
    ranked = [{'path': 'a', 'lang': 'vf'}, {'path': 'v', 'lang': 'vf'}] + [{'path': n, 'lang': 'vostfr'} for n in names]
    seen = _other(monkeypatch, {'source_lang': 'vf'}, ranked, dead=names)
    assert seen['played'] == names[:4] and len(seen['back']) == 1
    torrents_ = [{'uri': 'a', 'lang': 'vf'}] + [{'uri': 't%d' % n, 'lang': 'vostfr'} for n in range(4)]
    seen = _other(monkeypatch, {'torrent': {'uri': 'a', 'lang': 'vf'}}, [], torrents_=torrents_, dead=('t0', 't1'))
    assert seen['played'] == ['t0', 't1'] and len(seen['back']) == 1


def test_a_multi_picked_from_the_french_version_shows_its_languages(monkeypatch, box):
    seen = _other(monkeypatch, {'source_lang': 'vf'}, _links('vf', 'multi'))
    assert seen['panel'] == ['RunPlugin(plugin://plugin.video.raketaflow/?a=tracks&f=audio)'] and seen['kept'] == ['multi']


def test_a_multi_picked_from_the_original_version_is_wanted_in_french(monkeypatch, box):
    for usual, shown in (('fre', 0), ('', 1)):                        # (réglage « VOSTFR d'abord » : le panneau s'ouvre)
        monkeypatch.setattr(voices, 'usual', lambda: usual)
        seen = _other(monkeypatch, {'source_lang': 'vostfr'}, _links('vostfr', 'multi'))
        assert seen['kept'] == ['vf'] and len(seen['panel']) == shown and not seen['told']


def test_a_multi_playing_looks_further_than_the_french_links(monkeypatch, box):
    seen = _other(monkeypatch, {'source_lang': 'multi'}, _links('multi', 'vf', 'vf'),
                  found=([{'path': 's', 'lang': 'vostfr'}], []))
    assert seen['searched'] == ['und'] and seen['rows'] == ['s', 'vf0', 'vf1']


@pytest.mark.parametrize('info, rows', [
    ({'torrent': {'uri': 'a', 'lang': 'vf'}}, ['vostfr0', 't']),              # torrent français : les autres versions
    ({'torrent': {'uri': 'a', 'lang': 'vostfr'}}, ['vf1']),
    ({'torrent': {'uri': 'a'}, 'heard': 'French'}, ['vostfr0', 't']),
    ({'heard': 'jpn'}, ['vf1']), ({'heard': 'fr\x00'}, ['vostfr0', 't']), ({}, ['vostfr0', 'vf1', 't'])])
def test_the_version_playing_is_really_the_one_playing(monkeypatch, box, info, rows):
    monkeypatch.setattr(voices, 'code', lambda language, real=voices.code: 'fre' if language == 'French' else real(language))
    ranked = [{'path': 'vostfr0', 'lang': 'vostfr'}, {'path': 'vf1', 'lang': 'vf'}]
    assert _other(monkeypatch, info, ranked, pick=-1, torrents_=[{'uri': 't', 'lang': ''}])['rows'] == rows


def test_another_language_of_a_torrent_asks_the_sites_too(monkeypatch, box):
    asked = []
    monkeypatch.setattr(player, '_Current', lambda p: types.SimpleNamespace(
        stopped=False, ended=False, poll=lambda: None, replaced=lambda: False))
    monkeypatch.setattr(player, '_Gauge', lambda *a, **k: types.SimpleNamespace(
        mine=lambda: True, update=lambda *a: None, close=lambda: None))
    monkeypatch.setattr(player, 'T', lambda number: str(number))
    monkeypatch.setattr(player, 'elementum_file', lambda source: True)
    monkeypatch.setattr(player, 'elementum_url', lambda info: 'plugin://e')
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'find_torrents_quiet', lambda *a, **k: [])
    monkeypatch.setattr(player, 'find_ranked', lambda *a, **k: asked.append(k.get('voice')) or ([], [], 0, False))
    work, info = types.SimpleNamespace(title='T'), {'key': 'k', 'title': 'T'}
    player._sources_behind(work, info, {'source': 'e'})
    player._sources_behind(work, info, {'source': 'e'}, voice='fre')
    assert asked == ['fre']


def test_a_cut_keeps_the_language_of_the_picked_link(monkeypatch, box):
    """VOSTFR prise à la main, lien coupé : le film repartait en VF, et la série avec lui."""
    ranked = _links('vostfr', 'vf', 'vostfr', 'multi')
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(get=lambda key, age: {'ranked': ranked}))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number))
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    tried = []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, *a, **k: tried.append([c['path'] for c in cands]) or True)
    info = {'key': 'k', 'title': 'T', 'source': 'a', 'source_lang': 'vostfr'}
    player.reconnect(info, 500)
    player.reconnect(dict(info, chosen=True), 500)
    assert tried == [['a', 'vf0', 'vostfr1', 'multi2'], ['a', 'vostfr1', 'vf0', 'multi2']]


@pytest.mark.parametrize('listed, voice, searched', [('jpn', '', True), ('', '', False), ('fre', '', False), ('jpn', 'jpn', False)])
def test_the_list_of_another_profile_is_not_mine(monkeypatch, tmp_path, listed, voice, searched):
    """Un profil a choisi le japonais, l'autre rien : celui-ci recevait la liste sans aucune version française."""
    from raketa import store
    box_, asked = store.Cache(str(tmp_path)), []
    box_.put('k', {'ranked': [{'path': 's', 'lang': 'vf' if listed == 'fre' else 'vostfr'}], 'voice': listed})
    monkeypatch.setattr(player, 'source_cache', lambda: box_)
    monkeypatch.setattr(player, 'show_pref', lambda info: {'voice': voice} if voice else {})
    monkeypatch.setattr(player, 'prefs_from_settings', lambda voice='': voice)
    monkeypatch.setattr(player, 'T', lambda number: str(number))
    monkeypatch.setattr(player, 'rerank', lambda cands, voice='': list(cands))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, '_show_key_of_work', lambda work: '')
    monkeypatch.setattr(player.crawler, 'find_sources', lambda work, ls, prefs, **k: asked.append(1) or (
        [{'path': 'v', 'lang': 'vf'}], [], 0))
    player.find_ranked(types.SimpleNamespace(title='T'), 'k', check=False)
    assert bool(asked) is searched


@pytest.mark.parametrize('voice, lang, near, enough', [
    ('', 'vostfr', {'lang': 'vostfr'}, True), ('fre', 'vostfr', {'lang': 'vostfr'}, False),      # retour au français
    ('fre', 'vf', {}, True), ('jpn', 'vf', {}, False), ('', 'vf', {}, True)])
def test_the_other_kind_of_sites_is_asked_for_the_wanted_language(voice, lang, near, enough):
    from raketa import crawler
    ranked = [{'lang': lang, 'foreign': False, 'site': 'x'}]
    assert crawler._enough(types.SimpleNamespace(anime=True), ranked, types.SimpleNamespace(voice=voice), near) is enough


@pytest.mark.parametrize('voice, torrents_, good', [
    ('', [{'lang': 'vostfr'}], True), ('fre', [{'lang': 'vostfr'}], False), ('fre', [{'lang': 'multi'}], True),
    ('fre', [{}], False), ('jpn', [{}], True), ('fre', [{'lang': 'vf', 'below_min': True}], False)])
def test_torrents_without_the_chosen_language_do_not_stop_the_search(monkeypatch, voice, torrents_, good):
    monkeypatch.setattr(player, 'show_pref', lambda info: {'voice': voice} if voice else {})
    assert player._fits_series(torrents_, {}, True) is good


@pytest.mark.parametrize('streams, silent', [([[], [], ['fre']], False), ([[]], True)])
def test_a_language_without_its_pieces_is_noticed(monkeypatch, streams, silent):
    """L'image partait sans aucun son : la liste entière est alors rouverte."""
    clock, answers = [0.0], list(streams)
    monkeypatch.setattr(player.time, 'time', lambda: clock[0])
    monkeypatch.setattr(player.kodi, 'monitor', lambda: types.SimpleNamespace(
        waitForAbort=lambda s: clock.__setitem__(0, clock[0] + s) or False))
    stopped = []

    def position():
        if stopped:
            raise RuntimeError('Kodi is not playing any media file')
        return 1.0
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(getTime=position,
        getAvailableAudioStreams=lambda: answers.pop(0) if len(answers) > 1 else answers[0]), raising=False)
    assert player._no_sound() is silent
    clock[0], answers[:], stopped[:] = 0.0, [[]], [1]                # Stop : liste vide sans erreur, rien à relancer
    assert not player._no_sound()


@pytest.mark.parametrize('base, address, full', [
    ('https://p/x/https://cdn/f/m.m3u8?t=a/b', 'v1.m3u8?k=1', 'https://p/x/https://cdn/f/v1.m3u8?k=1'),
    ('https://cdn//hls//abc/m.m3u8', '../v.m3u8', 'https://cdn//hls//v.m3u8'), ('https://h/a/m.m3u8', './v.m3u8', 'https://h/a/v.m3u8'),
    ('https://h/m.m3u8', '../../v.m3u8', 'https://h/v.m3u8'), ('https://h/a/m.m3u8', '/v.m3u8', 'https://h/v.m3u8'),
    ('https://h/a/m.m3u8', '//cdn/v.m3u8', 'https://cdn/v.m3u8'), ('https://h/a/m.m3u8', '?q=1', 'https://h/a/m.m3u8?q=1'),
    ('https://h/a/m.m3u8', 'http://o/v.m3u8', 'http://o/v.m3u8'), ('https://h/a/m.m3u8', 'b/../v.m3u8', 'https://h/a/v.m3u8'),
    ('https://h//m.m3u8', '../../v.m3u8', 'https://h/v.m3u8'),
    ('https://h/a/m.m3u8', 'p/https://cdn/fr.m3u8?u=//x', 'https://h/a/p/https://cdn/fr.m3u8?u=//x'),
    ('https://h/a/m.m3u8', 'v.m3u8?u=https://x', 'https://h/a/v.m3u8?u=https://x')])
def test_addresses_of_the_list_are_kept_as_the_server_wrote_them(base, address, full):
    assert links.join(base, address) == full


def test_a_search_for_another_language_only_completes_the_kept_list(monkeypatch, tmp_path):
    """La liste du titre était remplacée par celle des versions sous-titrées : il ne partait plus en français."""
    from raketa import store
    box_ = store.Cache(str(tmp_path))
    monkeypatch.setattr(player, 'source_cache', lambda: box_)
    monkeypatch.setattr(player, 'show_pref', lambda info: {})
    monkeypatch.setattr(player, 'prefs_from_settings', lambda voice='': voice)
    monkeypatch.setattr(player, 'T', lambda number: str(number))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, '_show_key_of_work', lambda work: '')
    monkeypatch.setattr(player.crawler, 'find_sources', lambda work, ls, prefs, **k: (
        [{'path': 's', 'lang': 'vostfr'}, {'path': 'v', 'lang': 'vf'}], [], 0))
    work = types.SimpleNamespace(title='T')
    player.find_ranked(work, 'k', check=False, fresh=True, voice='und')
    assert box_.get('k', 60) is None                               # rien de gardé : rien à compléter
    box_.put('k', {'ranked': [{'path': 'v', 'lang': 'vf'}, {'path': 'w', 'lang': 'vf'}], 'near': 'site'})
    player.find_ranked(work, 'k', check=False, fresh=True, voice='und')
    kept = box_.get('k', 60)
    # (à la fin : après une coupure, l'ordre gardé décide du lien suivant)
    assert [c['path'] for c in kept['ranked']] == ['v', 'w', 's'] and kept['near'] == 'site' and not kept.get('voice')


# --- La liste réduite à une langue ------------------------------------------------------------------------

TWO_SOUNDS = '''#EXTM3U
#EXT-X-VERSION:4
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="lo",NAME="Français",LANGUAGE="fr",DEFAULT=YES,AUTOSELECT=YES,URI="lo/fr.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="lo",NAME="English",LANGUAGE="en",AUTOSELECT=YES,DEFAULT=NO,URI="lo/en.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="hi",NAME="Français",LANGUAGE="fr",DEFAULT=YES,URI="hi/fr.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="hi",NAME="English, AD",LANGUAGE="en",CHARACTERISTICS="public.accessibility.describes-video",URI="hi/ad.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="hi",NAME="English",LANGUAGE="en",URI="https://cdn/hi/en.m3u8?t=1"
#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="s",NAME="Français",LANGUAGE="fr",URI="s/fr.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,AUDIO="lo",SUBTITLES="s"
480/v.m3u8

#EXT-X-STREAM-INF:BANDWIDTH=3400000,AUDIO="hi"
/abs/v.m3u8?k=2
'''


@pytest.mark.parametrize('wish, usual, kept, on', [
    ({'lang': 'eng', 'name': 'english'}, 'fre', ['https://h/a/lo/en.m3u8', 'https://cdn/hi/en.m3u8?t=1'], 1),
    ({'lang': 'eng'}, 'fre', ['https://h/a/lo/en.m3u8', 'https://cdn/hi/en.m3u8?t=1'], 1),
    ({}, 'fre', ['https://h/a/lo/fr.m3u8', 'https://h/a/hi/fr.m3u8'], 0),
    ({'lang': 'jpn'}, '', ['https://h/a/lo/fr.m3u8', 'https://h/a/hi/fr.m3u8'], 0)])      # langue absente : celle d'office
def test_the_list_keeps_a_single_language(wish, usual, kept, on):
    text, names, chosen = links.one_voice(TWO_SOUNDS, 'https://h/a/master.m3u8?x=1', wish, usual)
    audio = [line for line in text.splitlines() if 'TYPE=AUDIO' in line]
    assert [re.search('URI="(.*?)"', line).group(1) for line in audio] == kept
    assert all(line.count('DEFAULT=YES') == 1 and line.count('AUTOSELECT=YES') == 1 for line in audio)
    assert 'https://h/a/480/v.m3u8' in text.splitlines() and 'https://h/abs/v.m3u8?k=2' in text.splitlines()
    assert 'URI="https://h/a/s/fr.m3u8"' in text and not links.several_voices(text)
    assert [n['name'] for n in names] == ['Français', 'English', 'English, AD'] and chosen == on


def test_a_language_said_only_by_the_name_of_the_track():
    text = TWO_SOUNDS.replace('LANGUAGE="fr",', '').replace('LANGUAGE="en",', '').replace('Français', 'VF')
    _, names, on = links.one_voice(text, 'https://h/', {}, 'eng')
    assert [n['language'] for n in names] == ['fre', 'eng', 'eng'] and on == 1


@pytest.fixture
def lent(monkeypatch, box):
    """Le relais du service, pour de vrai, et une vidéo à plusieurs langues déjà regardée par look()."""
    from raketa import relay
    server = relay.Relay(lambda ident: '', lambda: (None, 0), lists=lambda: box.home.getProperty(relay.LIST))
    box.home.setProperty(relay.PORT, str(server.start()))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(voices, 'usual', lambda: 'fre')
    monkeypatch.setattr(links, 'MASTERS', {'https://h/a/m.m3u8|Referer=x': TWO_SOUNDS})
    yield box
    server.stop()


def test_kodi_reads_the_short_list_from_the_box(lent):
    from raketa import relay
    from urllib.request import ProxyHandler, build_opener
    voices.note(EPISODE, EN)
    given, names, on = links.with_one_voice('https://h/a/m.m3u8|Referer=x', EPISODE, 'plugin://src')
    assert given.endswith('.m3u8|Referer=x') and on == 1 and relay.original(given) == 'https://h/a/m.m3u8'
    assert not relay.fits(given)                                    # flux en morceaux : jamais testé comme un fichier
    answer = build_opener(ProxyHandler({})).open(given.partition('|')[0], timeout=5)
    body = answer.read().decode('utf-8')
    assert 'en.m3u8' in body and 'lo/fr' not in body and answer.headers['Content-Type'] == links.HLS
    with pytest.raises(Exception):                                  # une autre liste que celle prêtée
        build_opener(ProxyHandler({})).open('http://127.0.0.1:%s/voices/abc.m3u8' % lent.home.getProperty(relay.PORT), timeout=5)
    links.MASTERS.clear()
    assert links.again('plugin://autre') is None
    assert links.again('plugin://src') == ('https://h/a/m.m3u8|Referer=x', links.VOICES) and links.MASTERS


def test_without_the_relay_the_list_is_read_whole(lent):
    from raketa import relay
    lent.home.clearProperty(relay.PORT)
    assert links.with_one_voice('https://h/a/m.m3u8|Referer=x', EPISODE, 'p') is None


def test_the_panel_shows_every_language_of_the_video():
    names = [{'language': 'fre', 'name': 'Français'}, {'language': 'jpn', 'name': '日本語'}]
    seen = tracks.offered({'playerid': 1, 'audiostreams': [FR], 'currentaudiostream': dict(FR, channels=6)},
                          {'voices': names, 'voice_on': 0})
    rows = tracks.audio_rows(seen, True)
    assert [(r['index'], r['selected']) for r in rows] == [('voice:0', True), ('voice:1', False), ('source', False)]
    assert '5.1' in rows[0]['label2'] and tracks.command_for('voice:1') == 'raketa:voice:1'
    assert tracks.offered(PROPS, {}) is PROPS and tracks.offered(PROPS, {'voices': names[:1]}) is PROPS


@pytest.mark.parametrize('number, language, wish', [(1, 'jpn', None), (2, '', {'lang': '', 'name': 'piste 3'}), (0, 'fre', None)])
def test_another_language_reopens_the_same_link_at_the_same_place(monkeypatch, box, number, language, wish):
    info = dict(EPISODE, source='plugin://src', source_lang='multi', title='T', voice_on=0, voices=[
        {'language': 'fre', 'name': 'VF'}, {'language': 'jpn', 'name': 'VO'}, {'language': '', 'name': 'Piste 3'}])
    played = []
    monkeypatch.setattr(player, '_playing_info', lambda: dict(info))
    monkeypatch.setattr(player, '_position_now', lambda: 754)
    monkeypatch.setattr(player, 'T', lambda number_: play._Text(number_))
    screens = []
    monkeypatch.setattr(player, 'set_loading', lambda info_, text, simple=False: screens.append(simple))
    monkeypatch.setattr(player, 'find_ranked', lambda *a, **k: 1 / 0)                      # aucune recherche
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(
        get=lambda key, age: {'ranked': [{'path': 'plugin://b', 'lang': 'vf'}, {'path': 'plugin://src', 'lang': 'multi'}]}))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, work_info, start, stop_first=False, report=None:
                        played.append(([(c['path'], c.get('again', False)) for c in cands], start, stop_first, work_info)) or True)
    player.change_voice(number)
    assert voices.choice(EPISODE).get('lang', '') == language and len(box.told) == 1
    if not number:
        assert not played                                            # elle joue déjà
        return
    cands, start, stop_first, work_info = played[0]
    assert cands == [('plugin://src', True), ('plugin://src', False), ('plugin://b', False)] and start == 754 and stop_first
    assert work_info.get('voice') == wish and screens == [True]      # l'écran ne parle pas de recherche


# --- Relecture : la langue d'un titre ne déborde jamais sur le reste -----------------------------------------

def test_kodi_writes_the_usual_language_down(monkeypatch, box):
    """Kodi écrit ses réglages en quittant la vidéo, avec la langue du titre : elle restait pour toujours."""
    import xbmc
    done = []
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda command, *a: done.append((command, box.value)), raising=False)
    voices.note(EPISODE, EN)
    voices.before_open(EPISODE)
    assert box.value == 'English' and voices.restore()
    assert box.value == 'French' and done == [('Skin.SetBool(raketa_saved)', 'French')]


@pytest.mark.parametrize('chosen', [None, EN])
def test_a_title_opened_right_after_kodi_was_killed(box, chosen):
    voices.note(EPISODE, JA)
    voices.before_open(EPISODE)
    assert box.value == 'Japanese'
    box.home.props.clear()                                           # Kodi coupé net, puis rouvert
    film = {'key': 'movie:tmdb9:'}
    if chosen:
        voices.note(film, chosen)
    voices.before_open(film)
    assert box.value == ('English' if chosen else 'French')
    voices.restore()
    assert box.value == 'French'


def test_a_link_picked_by_hand_wins_over_the_kept_language(box):
    voices.note(EPISODE, JA)
    voices.follow_link(EPISODE, 'multi')
    assert voices.choice(EPISODE)['lang'] == 'jpn'                    # il l'a : rien ne change
    voices.follow_link(EPISODE, 'vf')
    assert voices.choice(EPISODE)['lang'] == 'fre'
    voices.follow_link(EPISODE, 'vostfr')
    assert voices.choice(EPISODE) == {}


def test_ok_on_the_only_track_records_nothing(box):
    props = {'playerid': 1, 'audiostreams': [JA], 'currentaudiostream': JA}
    assert not tracks.choose_audio(props, JA['index']) and voices.choice(EPISODE) == {}


def test_a_channel_never_marks_the_next_title(monkeypatch, box):
    monkeypatch.setattr(player, '_playing_info', lambda: {})
    assert tracks.choose_audio(PROPS, 2) and not box.home.getProperty(voices.CHANGED)


def test_downloads_follow_the_picked_language():
    from raketa import downloads
    ranked = [{'path': 'm', 'lang': 'multi', 'height': 1080}, {'path': 's', 'lang': 'vostfr', 'height': 720},
              {'path': 'v', 'lang': 'vf', 'height': 720}]
    first = lambda voice: downloads.order(ranked, 720, voice=voice)[0]['path']
    assert first('jpn') == 'm' and first('') == first('fre') == 'v'


def test_a_slow_original_link_may_become_a_subtitled_one(monkeypatch):
    ranked = [{'path': 'now', 'lang': 'vo', 'height': 1080}, {'path': 'sub', 'lang': 'vostfr', 'height': 480}]
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(get=lambda k, a: {'ranked': ranked}))
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(voices, 'choice', lambda info: {'lang': 'fre'})
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(getTime=lambda: 120.0), raising=False)
    tried = []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, info, position, **more: tried.extend(cands) or True)
    monkeypatch.setattr(player, '_playing_info', lambda: {'key': 'k'})
    assert player.switch_quality({'key': 'k', 'source': 'now', 'source_lang': 'vo', 'title': 'F'}, 'down')
    assert tried[0]['path'] == 'sub'


def test_a_language_with_a_stray_zero_never_stops_the_subtitles(monkeypatch):
    """Kodi refuse d'écrire « fr\\0 » dans son journal : la recherche de sous-titres s'arrêtait là."""
    said = []

    def write(text, level=0):
        if '\x00' in text:
            raise ValueError('embedded null character')
        said.append(text)
    monkeypatch.setattr(kodi.xbmc, 'log', write, raising=False)
    kodi.log('Sous-titres : audio « %s »' % 'fr\x00')
    assert said and said[0].endswith('« fr »')


# --- Deuxième relecture --------------------------------------------------------------------------------------

@pytest.mark.parametrize('silent, opened', [(True, 2), (False, 1)])
def test_a_silent_language_opens_the_whole_list_again(monkeypatch, box, silent, opened):
    """La liste réduite démarre, mais les morceaux de cette langue manquent : l'autre lecteur de Kodi aurait pris
    une autre langue. L'hébergeur, lui, n'a rien refusé : il n'est pas noté."""
    noted, played = [], []
    monkeypatch.setattr(player, '_Watcher', lambda: types.SimpleNamespace(play=lambda path, item: played.append(path)))
    monkeypatch.setattr(player, '_listitem', lambda info, path, at=0, resolved=False: _Item())
    monkeypatch.setattr(player, '_wait_for_start', lambda *a, **k: True)
    monkeypatch.setattr(player, '_no_sound', lambda cancelled: silent)
    monkeypatch.setattr(player, '_offline', lambda: False)
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number))
    for name in ('set_loading', 'set_progress', 'clear_loading', '_abandon_opening', 'hold_remote', '_stop_current',
                 'back_pressed', '_remember_source'):
        monkeypatch.setattr(player, name, lambda *a, **k: 0, raising=name != '_remember_source')
    monkeypatch.setattr(player, 'sources', types.SimpleNamespace(describe=lambda c: c['path']))
    monkeypatch.setattr(player.vstream, 'params_of', lambda path: {})
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: None)
    monkeypatch.setattr(player.hoststats, 'wants_plain', lambda cand: False)
    monkeypatch.setattr(player.hoststats, 'note_plain', noted.append)
    monkeypatch.setattr(links, 'checked', lambda url, *a, **k: (links.OK, url, links.VOICES))
    monkeypatch.setattr(links, 'dress', lambda item, path, mime, wish=None: False)
    monkeypatch.setattr(links, 'with_one_voice', lambda url, info, path: ('http://127.0.0.1:1/voices/x.m3u8', [], 0))
    monkeypatch.setattr(player.relay, 'through', lambda cand, path, mime: '')
    monkeypatch.setattr(player.relay, 'Probe', lambda *a: types.SimpleNamespace(wanted=False, refused=lambda *b: False, url=''))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(isPlaying=lambda: False), raising=False)
    monkeypatch.setattr(voices, 'before_open', lambda info: None)
    assert player.play_candidates(None, [{'path': 'https://a/m.m3u8', 'host': 'a', 'lang': 'multi'}], {'title': 'T'})
    assert len(played) == opened and not noted
    assert played[-1] == ('https://a/m.m3u8' if silent else 'http://127.0.0.1:1/voices/x.m3u8')


@pytest.mark.parametrize('playing, rows', [('http://127.0.0.1:1/voices/x.m3u8', ['voice:0', 'voice:1']), ('https://phone/clip.mp4', [4]),
                                           (None, [4])])
def test_a_video_sent_from_a_phone_shows_its_own_languages(monkeypatch, box, windows, playing, rows):  # noqa: F811
    """Celles du titre d'avant s'affichaient, et en choisir une le rouvrait."""
    def file_():
        if playing is None:
            raise RuntimeError('Kodi is not playing any file')
        return playing
    monkeypatch.setattr(windows.xbmc, 'Player', lambda: types.SimpleNamespace(getPlayingFile=file_), raising=False)
    monkeypatch.setattr(player, '_playing_info', lambda: dict(EPISODE, voice_on=0, voices=[
        {'language': 'fre', 'name': 'VF'}, {'language': 'jpn', 'name': 'VO'}]))
    clip = {'index': 4, 'language': 'spa', 'name': 'Clip'}
    monkeypatch.setattr(tracks, 'state', lambda playerid=None: {'playerid': 1, 'audiostreams': [clip], 'currentaudiostream': clip})
    panel = types.SimpleNamespace(tracks=tracks)
    found = windows.TracksPanel.state(panel)
    assert [row['index'] for row in tracks.audio_rows(found, False)] == rows


@pytest.mark.parametrize('reopening, finished, sent', [('ep', False, 0), ('', False, 1), ('ep', True, 1), ('other', False, 1)])
def test_trakt_is_told_once_when_the_language_changes_near_the_end(monkeypatch, box, reopening, finished, sent):
    from raketa import service
    saved, told = [], []
    svc = service.Service.__new__(service.Service)
    svc.monitor = types.SimpleNamespace(abortRequested=lambda: False)
    svc._mark_on_trakt = lambda *a: told.append(a)
    monkeypatch.setattr(service, '_publish_rows', lambda: None)
    monkeypatch.setattr(service, '_is_clip', lambda s: False)
    monkeypatch.setattr(service, '_short_for_resume', lambda s: False)
    monkeypatch.setattr(service.threading, 'Thread', lambda target, args=(): types.SimpleNamespace(start=lambda: target(*args)))
    monkeypatch.setattr(player, 'bump_continue_row', lambda: None)
    monkeypatch.setattr(player, 'resume_store', lambda: types.SimpleNamespace(save_position=lambda *a, **k: saved.append(a)))
    box.home.setProperty(voices.REOPENING, reopening)
    svc._save(types.SimpleNamespace(info={'key': 'ep'}, total=2700.0, position=2600.0), finished)
    assert len(saved) == 1 and len(told) == sent


@pytest.mark.parametrize('last, said', [('plugin://src', '33546'), ('plugin://vf', '33548')])
def test_the_message_follows_the_link_that_really_started(monkeypatch, box, last, said):
    state = dict(EPISODE, source='plugin://src', source_lang='multi', title='T', voice_on=0, voices=[
        {'language': 'fre', 'name': 'VF'}, {'language': 'eng', 'name': 'VO'}])
    monkeypatch.setattr(player, '_playing_info', lambda: dict(state))
    monkeypatch.setattr(player, '_position_now', lambda: 754)
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number))
    seen = []

    def again(info, position, outcome, text):
        seen.append(box.home.getProperty(voices.REOPENING))
        state.update(source=last, source_lang='multi' if last == 'plugin://src' else 'vf')
        return True
    monkeypatch.setattr(player, 'reconnect', again)
    player.change_voice(1)
    assert seen == [EPISODE['key']] and not box.home.getProperty(voices.REOPENING)
    assert str(box.told[-1]).startswith(said)


def test_a_language_said_only_by_its_name_is_written_for_kodi():
    """Kodi ne lit que LANGUAGE : le son anglais jouait sans sous-titres français."""
    text = '\n'.join(line if 'AUDIO' not in line else line.replace(',LANGUAGE="fr"', '').replace(',LANGUAGE="en"', '')
                     for line in TWO_SOUNDS.splitlines())
    for wish, code in (({'lang': 'eng'}, 'eng'), ({}, 'fre')):
        out, names, _ = links.one_voice(text, 'https://h/a/m.m3u8', wish, 'fre')
        kept = [line for line in out.splitlines() if 'TYPE=AUDIO' in line]
        assert len(kept) == 2 and all(line.endswith(',LANGUAGE="%s"' % code) for line in kept)
        assert names[0]['language'] == 'fre'
    out, _, _ = links.one_voice(TWO_SOUNDS, 'https://h/a/m.m3u8', {'lang': 'eng'}, 'fre')
    assert out.count('LANGUAGE="en"') == 2 and 'LANGUAGE="eng"' not in out          # déjà dite : pas deux fois


def test_a_stray_character_is_not_a_language(monkeypatch, box):
    from raketa import subs
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s: False))
    monkeypatch.setattr(subs.Auto, '_player', lambda self: types.SimpleNamespace(
        getPlayingFile=lambda: 'http://x', isPlayingVideo=lambda: True))
    monkeypatch.setattr(subs, '_kodi', lambda: (types.SimpleNamespace(getCondVisibility=lambda c: False), kodi))
    monkeypatch.setattr(subs, 'languages', lambda: ('fre', 'eng'))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(tracks, 'state', lambda: {'currentaudiostream': {'language': 'fr\x00'}, 'subtitles': []})
    heard = []
    monkeypatch.setattr(subs, 'decide', lambda mode, lang, audio, said, embedded: heard.append(audio) or 'none')
    finder = subs.Auto()
    finder._run(finder.token, {})
    finder._run(finder.token, {}, 'jpn')
    assert heard == ['fr', 'jpn']


TWO_FRENCH = '''#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Français (Canada)",LANGUAGE="fr-CA",URI="vfq.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Français (France)",LANGUAGE="fr-FR",DEFAULT=YES,URI="vff.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="English",LANGUAGE="en",URI="vo.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,AUDIO="a"
v.m3u8
'''


def test_two_french_tracks_start_on_the_one_the_video_prefers():
    for wish, kept in (({}, 1), ({'lang': 'fre'}, 1), ({'lang': 'fre', 'name': 'français (canada)'}, 0)):
        _, names, on = links.one_voice(TWO_FRENCH, 'https://h/m.m3u8', wish, 'fre')
        assert on == kept and names[0]['name'] == 'Français (Canada)'


def test_a_link_without_a_language_counts_as_french_after_a_cut():
    cands = [{'path': 'f', 'lang': 'vf'}, {'path': 'x', 'lang': ''}, {'path': 's', 'lang': 'vostfr'}]
    assert [c['path'] for c in player._same_sound_first(cands, 'vostfr')] == ['s', 'f', 'x']


def test_trakt_still_learns_a_change_that_never_started(monkeypatch, box):
    """Retour pendant le changement : le service avait laissé cet arrêt de côté."""
    from raketa import traktmark
    state = dict(EPISODE, source='plugin://src', source_lang='multi', title='T', voice_on=0, voices=[
        {'language': 'fre', 'name': 'VF'}, {'language': 'eng', 'name': 'VO'}])
    sent = []
    monkeypatch.setattr(player, '_playing_info', lambda: dict(state))
    monkeypatch.setattr(player, '_position_now', lambda: 1200)
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number))
    monkeypatch.setattr(player, '_tell_not_started', lambda *a: None)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(getTotalTime=lambda: 2700.0), raising=False)
    monkeypatch.setattr(traktmark, 'send', lambda info, position, total: sent.append((info['key'], position, total)))
    for started in (False, True):
        monkeypatch.setattr(player, 'reconnect', lambda *a: started)
        player.change_voice(1)
    assert sent == [(EPISODE['key'], 1200, 2700.0)]


@pytest.mark.parametrize('langs, asked', [(('vf', 'vf'), 1), (('vf', 'vostfr'), 0), ((), 1)])
def test_torrents_are_asked_before_saying_there_is_no_other_language(monkeypatch, box, langs, asked):
    seen = []
    monkeypatch.setattr(player, '_Current', lambda p: types.SimpleNamespace(
        stopped=False, ended=False, poll=lambda: None, replaced=lambda: False))
    monkeypatch.setattr(player, '_Gauge', lambda *a, **k: types.SimpleNamespace(
        mine=lambda: True, update=lambda *a: None, close=lambda: None))
    monkeypatch.setattr(player, 'T', lambda number: str(number))
    monkeypatch.setattr(player, 'sources', types.SimpleNamespace(describe=lambda c: c['path']))
    monkeypatch.setattr(player, 'elementum_file', lambda source: False)
    monkeypatch.setattr(player, 'elementum_url', lambda info: 'plugin://e')
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(player, 'find_torrents_quiet', lambda *a, **k: seen.append(1) or [{'uri': 't'}])
    monkeypatch.setattr(player, 'find_ranked', lambda *a, **k: ([{'path': 'p%d' % n, 'lang': lang} for n, lang in enumerate(langs)], [], 0, False))
    work, info = types.SimpleNamespace(title='T'), {'key': 'k', 'title': 'T'}
    player._sources_behind(work, info, {'source': 'p0', 'source_lang': 'vf'}, voice='und')
    assert len(seen) == asked
    player._sources_behind(work, info, {'source': 'p0', 'source_lang': 'vf'})               # « Changer de source » : comme avant
    assert len(seen) == asked + (not langs)


def _launcher(monkeypatch, starts):
    """play_candidates() sans Kodi : adresses ouvertes. starts(adresse) : elle démarre."""
    opened = []
    monkeypatch.setattr(player, '_Watcher', lambda: types.SimpleNamespace(play=lambda path, item: opened.append(path)))
    monkeypatch.setattr(player, '_listitem', lambda info, path, at=0, resolved=False: _Item())
    monkeypatch.setattr(player, '_wait_for_start', lambda *a, **k: starts(opened[-1]))
    monkeypatch.setattr(player, '_offline', lambda: False)
    monkeypatch.setattr(player, 'T', lambda number: play._Text(number) if number != 32302 else 'essai %d/%d : %s')
    for name in ('set_loading', 'set_progress', 'clear_loading', '_abandon_opening', 'hold_remote', '_stop_current',
                 'back_pressed'):
        monkeypatch.setattr(player, name, lambda *a, **k: 0)
    monkeypatch.setattr(player, 'sources', types.SimpleNamespace(describe=lambda c: c['path']))
    monkeypatch.setattr(player.vstream, 'params_of', lambda path: {})
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: None)
    monkeypatch.setattr(links, 'checked', lambda url, *a, **k: (links.OK, url, ''))
    monkeypatch.setattr(links, 'dress', lambda item, path, mime, wish=None: False)
    monkeypatch.setattr(player.relay, 'through', lambda cand, path, mime: '')
    monkeypatch.setattr(player.relay, 'Probe', lambda *a: types.SimpleNamespace(wanted=False, refused=lambda *b: False, url=''))
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(isPlaying=lambda: False), raising=False)
    monkeypatch.setattr(voices, 'before_open', lambda info: None)
    return opened


def test_the_simple_screen_names_the_link_being_tried(monkeypatch, box):
    """Lien choisi mort : l'écran gardait son nom pendant que d'autres étaient essayés, comme figé."""
    seen = []
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    _launcher(monkeypatch, lambda path: seen.append(box.home.getProperty('raketa.loading.simple')) or 'c' in path)
    cands = [{'path': 'https://%s' % name, 'host': name, 'lang': 'vf'} for name in ('a', 'b', 'c')]
    for simple in ('Source : a', ''):
        del seen[:]
        box.home.setProperty('raketa.loading.simple', simple)
        assert player.play_candidates(None, cands, {'title': 'T'})
        assert seen == ([simple, 'essai 2/3 : https://b', 'essai 3/3 : https://c'] if simple else ['', '', ''])
    # Même lien redemandé (autre langue) : le texte de la langue reste.
    del seen[:]
    box.home.setProperty('raketa.loading.simple', 'Son : Japonais')
    player.play_candidates(None, [dict(cands[2], again='x', host='')] + [cands[2]], {'title': 'T'})
    assert set(seen) == {'Son : Japonais'}


def test_the_known_address_is_not_one_of_the_tries(monkeypatch, box):
    """« Nombre de liens à essayer » à 1 : l'adresse gardée avait expiré, et le lien n'était jamais redemandé."""
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: 1 if key == 'max_tries' else default)
    tried = []
    monkeypatch.setattr(player.nextup, 'try_in_order', lambda cands, attempt, limit, *a: tried.append(limit) or (None, []))
    _launcher(monkeypatch, lambda path: False)
    cand = {'path': 'https://a', 'host': 'a', 'lang': 'multi'}
    player.play_candidates(None, [dict(cand, again=True), cand], {'title': 'T'})
    player.play_candidates(None, [cand, cand], {'title': 'T'})
    assert tried == [2, 1]
