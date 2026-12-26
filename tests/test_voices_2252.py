# -*- coding: utf-8 -*-
"""2.25.2 : changer la langue d'une vidéo MULTI (une touche, sans recherche, retenue pour la série), avancer
ensuite, et bouton « Passer l'intro » discret."""
import os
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
    assert links.dress(item, 'https://a/m.m3u8|Referer=x', links.VOICES) is installed
    assert item.mime == links.HLS                                      # Kodi ne connaît pas « ;voices »
    assert item.props.get('inputstream') == ('inputstream.adaptive' if installed else None)


@pytest.mark.parametrize('slow, back, plain, tries', [
    (False, False, False, 2), (True, False, False, 2), (False, True, False, 1), (False, False, True, 1)])
def test_a_refused_stream_is_retried_with_the_usual_reader(monkeypatch, box, slow, back, plain, tries):
    """plain : ce lecteur a déjà refusé cet hébergeur, l'habituel est pris tout de suite."""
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
    monkeypatch.setattr(links, 'dress', lambda item, path, mime, wish=None: mime == links.VOICES)
    monkeypatch.setattr(player.relay, 'through', lambda cand, path, mime: '')
    monkeypatch.setattr(player.relay, 'Probe', lambda *a: types.SimpleNamespace(wanted=False, refused=lambda *b: False, url=''))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: types.SimpleNamespace(isPlaying=lambda: False), raising=False)
    monkeypatch.setattr(voices, 'before_open', lambda info: None)
    cand = {'path': 'https://a/m.m3u8', 'host': 'a', 'lang': 'multi'}
    result = player.play_candidates(None, [cand], {'title': 'T'})
    assert len(opened) == tries and bool(result) is not back and len(noted) == (1 if tries == 2 else 0)
    assert len(asked) <= 1                                       # le lien n'est pas redemandé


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
    assert paths({'voice': 'jpn'}) == ['multi', 'dead', 'sub', 'vf']
    assert paths({'voice': 'jpn', 'kind': 'link', 'host': 'h', 'lang': 'vf'}) == ['multi', 'sub', 'vf', 'dead']
    assert paths({'voice': 'fre', 'kind': 'torrent'})[-1] == 'sub'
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
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, info, position: tried.extend(cands) or True)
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
    assert voices.choice(EPISODE)['lang'] == 'eng' and watch.subs == ['jpn', 'eng']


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
    (True, 33544, ['VF', 'MULTI2'], 0), (False, 32316, ['32', 'MULTI', 'MULTI2', 'VF'], 1)])
def test_another_language_never_offers_to_throw_the_link_away(monkeypatch, box, other, heading, rows, start):
    info = {'key': 'k', 'source': 'a', 'play_url': 'plugin://x'}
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
    player.change_source(other_voice=True)
    assert told == ['33399']
