# -*- coding: utf-8 -*-
"""Tests 2.25.6 (sans Kodi) : la bande-annonce de la recherche se termine en douceur.

Kodi coupe le son net à l'arrêt d'une vidéo (enregistré : plein volume, puis zéro en moins de 0,1 ms) :
on entendait un « ploc ». Raketa baisse le son, arrête, puis rend le volume."""
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_trailer import _Home, _wait  # noqa: E402

from raketa import kodi, trailer  # noqa: E402

URL = 'http://x/t.mp4'
STEPS = trailer.FADE_STEPS - 1 + len(trailer.FADE_LAST)


class Box(object):
    """Un Kodi qui fait les ordres dans l'ordre, et note le volume qu'on entendait à l'arrêt."""

    def __init__(self, volume=100):
        self.volume = float(volume)
        self.muted = False
        self.file = URL
        self.named = None                # nom que Kodi donne à ce qui joue (None : son adresse ; '' : pas encore)
        self.media = True
        self.caching = False
        self.quitting = False            # Kodi se ferme : il ne fait plus aucun ordre
        self.time = '00:07'
        self.bar = False                 # barre de volume de Kodi à l'écran
        self.levels = []
        self.stops = []
        self.asleep = False              # le fil principal de Kodi est occupé : les ordres attendent
        self.waiting = []

    def builtin(self, text):
        if self.quitting:
            return
        self.waiting.append(text)
        if not self.asleep:
            self.run()

    def run(self):
        while self.waiting:
            text = self.waiting.pop(0)
            if text.startswith('SetVolume('):
                self.volume = float(text[10:-1])
                self.levels.append(self.volume)
            elif text == 'PlayerControl(Stop)':
                self.stops.append(self.volume)
                self.media = False
            elif text.startswith('Dialog.Close(volumebar'):
                self.bar = False

    def rpc(self, method, params=None, **more):
        assert method == 'Application.GetProperties'       # (Application.SetVolume montrerait la barre de volume)
        return {'volume': int(round(self.volume)), 'muted': self.muted}

    def cond(self, text):
        if text == 'Player.HasMedia':
            return self.media
        if text == 'Player.HasVideo + !Player.Caching':
            return self.media and not self.caching
        if text == 'Window.IsVisible(volumebar)':
            return self.bar
        return self.muted if text == 'Player.Muted' else False

    def label(self, name):
        if not self.media:
            return ''
        if name == 'Player.FilenameAndPath':
            return self.file if self.named is None else self.named
        return self.time

    def getPlayingFile(self):
        if not self.media:
            raise RuntimeError('Kodi is not playing any media file')
        return self.file

    def play(self, url, item, windowed):
        self.media, self.file = True, url


@pytest.fixture
def box(monkeypatch, tmp_path):
    b = Box()
    b.home = _Home()
    b.path = tmp_path / trailer.FADED_FILE
    monkeypatch.setattr(kodi, 'HOME', b.home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(kodi, 'jsonrpc', b.rpc)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon: False)
    monkeypatch.setattr(kodi, 'card', lambda *a, **k: None)
    monkeypatch.setattr(trailer.xbmc, 'executebuiltin', b.builtin, raising=False)
    monkeypatch.setattr(trailer.xbmc, 'getCondVisibility', b.cond, raising=False)
    monkeypatch.setattr(trailer.xbmc, 'getInfoLabel', b.label, raising=False)
    monkeypatch.setattr(trailer, 'mode', lambda: trailer.SOUND)
    monkeypatch.setattr(trailer, 'close_failure', lambda: False)
    monkeypatch.setattr(trailer, 'FADE_FOR', 0.05)
    monkeypatch.setattr(trailer, 'FADE_TAIL', 0.02)
    monkeypatch.setattr(trailer, 'FADE_LATE', 0.2)
    return b


def _playing(box):
    """Une bande-annonce à l'écran, avec le son."""
    events = trailer._Events(box)
    events.poll()
    assert events.shown.is_set() and events.file == URL
    box.home.setProperty(trailer.SHOWN, '1')
    return events


def test_the_sound_goes_down_step_by_step_before_the_stop_then_comes_back(box):
    events = _playing(box)
    events.stop()
    assert box.stops == [0.0]                              # plus rien à couper quand Kodi arrête
    down = box.levels[:-1]
    assert down == sorted(down, reverse=True) and down[-1] == 0 and len(down) >= STEPS // 2
    assert box.levels[-1] == 100 and box.volume == 100     # rendu, une fois la vidéo fermée
    assert not box.home.getProperty(trailer.FADED) and not box.path.exists()
    assert not box.home.getProperty(trailer.SHOWN)         # l'image s'en va avec le son


def test_every_step_takes_the_same_share_of_the_sound(box, monkeypatch):
    # Volume de Kodi en décibels (0-100 = -60 à 0 dB) : des marches égales pour l'oreille du haut-parleur.
    monkeypatch.setattr(trailer.time, 'time', lambda: 1000.0)
    box.volume = 70.0
    assert trailer.fade_out(sleep=lambda s: None) == 70
    heard = [10 ** (v * 3 / 100.0) / 1000 if v else 0 for v in [70.0] + box.levels]
    steps = [a - b for a, b in zip(heard, heard[1:])]
    assert len(steps) == STEPS and max(steps) < 1.1 * heard[0] / trailer.FADE_STEPS
    assert box.levels[-3:-1] == [28.0, 14.0]               # (PC sous Linux : la fin s'entend encore à ce moment-là)


def test_a_slow_box_skips_steps_to_keep_the_fade_short(box, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(trailer.time, 'time', lambda: clock[0])

    def sleep(seconds):
        clock[0] += 0.2                                    # chaque marche prend 0,2 s
    trailer.fade_out(sleep=sleep)
    assert STEPS // 2 <= len(box.levels) < STEPS and box.levels[-1] == 0


@pytest.mark.parametrize('volume', [100, 70, 50, 30, 10, 1])
def test_the_sound_only_ever_goes_down(box, volume):
    box.volume = float(volume)
    trailer.fade_out(lambda: True, sleep=lambda seconds: None)
    assert box.levels == sorted(box.levels, reverse=True) and box.levels[-1] == 0
    assert max(box.levels) < volume


def test_a_slow_answer_from_kodi_does_not_stretch_the_end_of_the_fade(box, monkeypatch):
    # Box lente : chaque question à Kodi prend une image (0,15 s). La fin durait 1,8 s au lieu de 0,45 s.
    clock = [0.0]
    monkeypatch.setattr(trailer, 'FADE_TAIL', 0.45)
    monkeypatch.setattr(trailer.time, 'time', lambda: clock[0])
    zero = []

    def goes_on():
        clock[0] += 0.15
        if box.volume == 0 and not zero:
            zero.append(clock[0])
        return True

    def sleep(seconds):
        clock[0] += seconds
    trailer.fade_out(goes_on, sleep=sleep)
    assert clock[0] - zero[0] < 0.8


@pytest.mark.parametrize('state', ['muet', 'zero', 'sans le son', 'pas encore ouverte'])
def test_nothing_is_touched_when_there_is_no_sound_to_fade(box, monkeypatch, state):
    events = trailer._Events(box)
    if state == 'pas encore ouverte':
        box.caching = True
    events.poll()
    if state == 'muet':
        box.muted = True
    elif state == 'zero':
        box.volume = 0.0
    elif state == 'sans le son':
        monkeypatch.setattr(trailer, 'mode', lambda: trailer.SILENT)
    events.stop()
    assert box.levels == [] and len(box.stops) == 1 and not box.path.exists()


def test_a_trailer_stopped_in_its_first_half_second_of_sound_fades_too(box):
    box.time = '00:00'                                     # le son est parti, l'image n'avance pas encore
    events = trailer._Events(box)
    events.poll()
    assert events.started.is_set() and not events.shown.is_set()
    events.stop()
    assert box.stops == [0.0] and box.volume == 100


def test_a_real_video_that_took_over_is_not_stopped_and_gets_its_sound(box, monkeypatch):
    events = _playing(box)
    asked = []

    def builtin(text):
        box.builtin(text)
        asked.append(text)
        if len(asked) == 3:
            box.file = 'http://film'                       # une chaîne, un film lancé pendant le fondu
    monkeypatch.setattr(trailer.xbmc, 'executebuiltin', builtin, raising=False)
    events.stop()
    assert box.stops == [] and box.media
    assert box.volume == 100 and len(box.levels) == 4      # rendu tout de suite


def test_a_trailer_that_ends_by_itself_during_the_fade_leaves_the_volume_alone(box, monkeypatch):
    events = _playing(box)

    def builtin(text):
        box.builtin(text)
        box.media = False
    monkeypatch.setattr(trailer.xbmc, 'executebuiltin', builtin, raising=False)
    events.stop()
    assert box.stops == [] and box.volume == 100 and not box.home.getProperty(trailer.FADED)


def test_two_threads_asking_to_stop_make_one_fade(box):
    events = _playing(box)
    threads = [threading.Thread(target=events.stop) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert box.stops == [0.0] and box.volume == 100
    assert len(box.levels) <= STEPS + 1


def test_kodi_closed_while_the_sound_goes_down_keeps_the_note(box, monkeypatch):
    # Kodi arrête la vidéo, enregistre le volume baissé (74), et ne fait plus aucun ordre.
    events = _playing(box)
    set_volume = box.builtin

    def builtin(text):
        set_volume(text)
        if text.startswith('SetVolume(') and box.volume < 80:
            box.quitting, box.media = True, False
    monkeypatch.setattr(trailer.xbmc, 'executebuiltin', builtin, raising=False)
    events.closing = lambda: box.quitting
    began = time.time()
    events.stop()
    assert time.time() - began < 1                         # Kodi n'attend pas (il tue un script au bout de 5 s)
    assert 50 < box.volume < 80 and box.path.read_text() == '100'
    box.quitting = False                                   # démarrage suivant : propriétés perdues, fichier là
    box.home.props.clear()
    box.bar = True
    assert trailer.restore_after_crash() and box.volume == 100
    assert not box.bar                                     # Kodi démarré à zéro garde sa barre de volume à l'écran


def test_a_last_step_done_while_kodi_closes_is_not_taken_for_the_volume_given_back(box, monkeypatch):
    # Vu dans Kodi 21 : 55 lu, une dernière marche faite (54), puis plus rien. Kodi redémarrait à 54.
    reads = [80.0] + [79.0] * 200
    box.quitting = True
    monkeypatch.setattr(trailer, '_volume', lambda muted=False: reads.pop(0))
    trailer._note_faded(100)
    assert not trailer.give_volume_back(100, 0.1)
    assert box.path.read_text() == '100'


def test_a_volume_kodi_no_longer_tells_is_not_a_volume_given_back(box, monkeypatch):
    # Kodi qui se ferme ne répond plus : la note était effacée, et il redémarrait au volume baissé.
    monkeypatch.setattr(kodi, 'jsonrpc', lambda *a, **k: None)
    trailer._note_faded(67)
    assert not trailer.give_volume_back(67, 0.1) and box.path.read_text() == '67'


def test_the_sound_cut_by_the_user_does_not_lose_the_volume(box):
    box.muted, box.volume = True, 0.0
    trailer._note_faded(80)
    assert trailer.give_volume_back(80, 0.2) and box.volume == 80 and not box.path.exists()


def test_the_orders_done_late_by_a_busy_kodi_end_well(box):
    events = _playing(box)
    box.asleep = True                                      # Kodi ne fait aucun ordre pour l'instant
    trailer.FADE_LATE = 0.05
    events.stop()
    box.asleep = False
    box.run()
    assert box.volume == 100 and box.stops == [0.0]


def test_the_service_gives_the_volume_back_when_the_script_was_killed(box):
    box.volume = 0.0
    box.home.setProperty(trailer.FADED, '65@%.3f' % (time.time() - 2))
    assert not trailer.expire_fade() and box.volume == 0   # le fondu est peut-être encore en cours
    box.home.setProperty(trailer.FADED, '65@%.3f' % (time.time() - trailer.FADE_MAX - 1))
    assert trailer.expire_fade() and box.volume == 65
    assert not box.home.getProperty(trailer.FADED) and not trailer.expire_fade()


def test_the_volume_bar_never_stays_on_screen(box):
    box.volume, box.bar = 0.0, True                        # touche de volume pendant que le son est à zéro
    box.home.setProperty(trailer.FADED, '90@%.3f' % time.time())
    assert trailer.give_volume_back() and box.volume == 90 and not box.bar


def test_a_real_video_never_starts_without_its_sound(box):
    box.volume = 0.0
    box.home.setProperty(trailer.FADED, '90@%.3f' % time.time())
    trailer.restore_sound()                                # le service, dès qu'une vraie vidéo démarre
    assert box.volume == 90


def test_volume_lowered_by_hand_right_after_is_kept(box):
    box.home.setProperty(trailer.FADED, '80@%.3f' % time.time())
    set_volume = box.builtin

    def by_hand(text):
        set_volume(text)
        box.volume = 60.0
    trailer.xbmc.executebuiltin = by_hand
    box.volume = 0.0
    assert trailer.give_volume_back()
    assert box.volume == 60 and not trailer.expire_fade()


def test_kodi_closed_during_the_fade_gets_its_volume_back_at_the_next_start(box):
    trailer._note_faded(75)
    box.volume = 20.0
    assert trailer.restore_after_crash() and box.volume == 75
    assert not box.path.exists() and not trailer.restore_after_crash()
    trailer._note_faded(75)
    box.volume = 90.0                                      # remonté depuis : on n'y touche pas
    assert not trailer.restore_after_crash() and box.volume == 90 and not box.path.exists()
    box.path.write_text('n\'importe quoi')
    assert not trailer.restore_after_crash() and not box.path.exists()


def test_the_trailer_fades_while_the_links_are_checked_and_the_film_waits_only_for_the_rest(box, monkeypatch):
    preview = trailer.Trailer({'trailer': URL, 'tmdb': '1'})
    box.media = False
    monkeypatch.setattr(preview.monitor, 'abortRequested', lambda: False, raising=False)
    preview.player = box
    preview.start()
    assert _wait(lambda: box.home.getProperty(trailer.SHOWN))
    began = time.time()
    preview.stop(wait=False)                               # liens trouvés, encore à vérifier
    assert time.time() - began < 0.1 and box.media
    assert _wait(lambda: box.stops)                        # le fondu se fait à côté
    preview.stop()                                         # juste avant le film
    assert box.stops == [0.0] and box.volume == 100
    assert not box.home.getProperty(trailer.PROPERTY) and not box.home.getProperty(trailer.FADED)


def _search(box, monkeypatch, info=None):
    preview = trailer.Trailer(info or {'trailer': URL, 'tmdb': '1'})
    monkeypatch.setattr(preview.monitor, 'abortRequested', lambda: False, raising=False)
    preview.player = box
    return preview


def test_links_already_known_never_launch_a_trailer(box, monkeypatch):
    # Recherche finie en 0,03 s : la bande-annonce lancée pour rien faisait attendre le film jusqu'à 14 s.
    box.media = False
    preview = _search(box, monkeypatch)
    preview.start()
    time.sleep(0.03)
    preview.stop()
    time.sleep(trailer.KNOWN_LINKS + 0.2)
    assert not box.media and not box.home.getProperty(trailer.PROPERTY)


def test_after_back_a_channel_is_a_real_playback_with_its_sound(box, monkeypatch):
    # « Bande-annonce sans le son », Retour, puis une chaîne : elle restait muette jusqu'à la fin de la recherche.
    box.media = False
    given = []
    monkeypatch.setattr(trailer, 'restore_sound', lambda: given.append(box.home.getProperty(trailer.PROPERTY)))
    preview = _search(box, monkeypatch)
    preview.start()
    assert _wait(lambda: box.home.getProperty(trailer.SHOWN))
    preview.stop(wait=False)
    assert _wait(lambda: box.stops)
    assert trailer.playing()                               # le service reçoit encore la fin de la bande-annonce
    assert _wait(lambda: given)
    assert not trailer.playing() and not box.home.getProperty(trailer.PROPERTY)
    preview.stop()                                         # la recherche finit plus tard : sans effet
    assert box.stops == [0.0]


def test_the_end_of_an_old_search_leaves_the_trailer_of_the_new_one(box, monkeypatch):
    preview = trailer.Trailer({'trailer': URL, 'tmdb': '1'})
    box.media = False
    monkeypatch.setattr(preview.monitor, 'abortRequested', lambda: False, raising=False)
    preview.player = box
    preview.start()
    assert _wait(lambda: box.home.getProperty(trailer.SHOWN))
    preview.stop(wait=False)
    assert _wait(lambda: box.stops)
    box.home.setProperty(trailer.OWNER, 'autre')
    box.home.setProperty(trailer.PROPERTY, 'http://x/autre.mp4')     # autre titre lancé entre-temps
    box.home.setProperty(trailer.SHOWN, '1')
    preview.stop()
    assert box.home.getProperty(trailer.PROPERTY) == 'http://x/autre.mp4' and box.home.getProperty(trailer.SHOWN)


def test_the_next_episode_keeps_its_trailer_when_the_first_search_ends(box, monkeypatch):
    # Même série, même bande-annonce : la fin de la première recherche effaçait celle de la seconde (cadre parti,
    # son rendu, et le service la prenait pour un film).
    box.media = False
    first, second = _search(box, monkeypatch), _search(box, monkeypatch)
    first.start()
    assert _wait(lambda: box.home.getProperty(trailer.SHOWN))
    first.stop(wait=False, left=True)
    assert _wait(lambda: box.stops)
    second.start()
    assert _wait(lambda: box.home.getProperty(trailer.SHOWN))
    time.sleep(1.4)                                        # (le premier fil fait son ménage 1 s après)
    first.stop()                                           # sa recherche finit enfin
    assert box.media and box.stops == [0.0]
    assert box.home.getProperty(trailer.PROPERTY) == URL and box.home.getProperty(trailer.SHOWN) and trailer.playing()
    second.stop()
    assert not box.media and not box.home.getProperty(trailer.PROPERTY) and not box.home.getProperty(trailer.OWNER)


@pytest.mark.parametrize('after', ['rien', 'chaîne', 'vidéo', 'page', 'autre recherche'])
def test_back_while_youtube_prepares_the_trailer(box, monkeypatch, after):
    # Kodi abandonne alors sa demande : elle ne part jamais. Ce n'est pas une panne de YouTube (6 h sans
    # bande-annonce), et la vidéo suivante n'est pas elle (elle était arrêtée aussitôt).
    monkeypatch.setattr(trailer, 'LEFT_TURNS', 8)
    box.media = False
    box.play = lambda url, item, windowed: None
    preview = _search(box, monkeypatch)
    preview.start()
    assert _wait(lambda: box.home.getProperty(trailer.PROPERTY))
    preview.stop(wait=False, left=True)
    if after != 'rien':
        if after in ('chaîne', 'vidéo'):
            box.file, box.named = '/flux/direct.ts', ''     # Kodi ne dit son nom qu'un instant plus tard
        if after == 'page':
            box.home.setProperty(trailer.PAGE, URL)
            box.home.setProperty(trailer.PAGE_BEAT, '%f' % time.time())
        elif after == 'autre recherche':
            box.home.setProperty(trailer.OWNER, 'autre')
        box.media = True
        time.sleep(0.25)
        box.named = {'chaîne': 'pvr://channels/tv/1.pvr', 'vidéo': '/films/vacances.mkv'}.get(after)
    assert _wait(preview.events.over.is_set)
    began = time.time()
    preview.stop()
    assert time.time() - began < 0.5 and box.stops == [] and box.levels == []
    assert not box.home.getProperty(trailer.OFF_UNTIL)
    assert bool(box.home.getProperty(trailer.PROPERTY)) == (after == 'autre recherche')


def test_a_trailer_that_starts_after_back_is_stopped(box, monkeypatch):
    box.media = False
    box.play = lambda url, item, windowed: None
    preview = _search(box, monkeypatch)
    preview.start()
    assert _wait(lambda: box.home.getProperty(trailer.PROPERTY))
    preview.stop(wait=False, left=True)
    box.named, box.media = '', True
    time.sleep(0.25)
    assert box.stops == []
    box.named = None                                       # c'est bien elle : YouTube avait juste fini
    assert _wait(lambda: box.stops == [0.0]) and box.volume == 100


def test_youtube_that_gives_nothing_still_pauses_the_trailers(box, monkeypatch):
    monkeypatch.setattr(trailer, 'START_WAIT', 0.3)
    box.media = False
    box.play = lambda url, item, windowed: None
    preview = _search(box, monkeypatch)
    preview.start()
    assert _wait(lambda: box.home.getProperty(trailer.OFF_UNTIL))
    preview.stop()


def test_the_search_screen_asks_for_the_fade_as_soon_as_the_links_are_known():
    from raketa import player
    source = open(player.__file__, encoding='utf-8').read()
    step = source[source.index('stopped()                      # Retour pressé'):]
    step = step[:step.index('shown.told(')]
    assert 'if pct > SEARCH_SHARE:' in step and 'preview.stop(wait=False)' in step
    found = source[source.index('ranked, results, dropped, _ = find_ranked(work, key, progress, stopped)'):]
    assert found.split('\n')[1].strip().startswith('preview.stop(wait=False)')      # rien à vérifier : dès maintenant
    check = source[source.index('progress(T(32306)'):]
    assert check.index('SEARCH_SHARE + ') < check.index('linkcheck.check_all(')


# --- TV : éteinte puis rallumée ------------------------------------------------------------------

@pytest.fixture
def tv(monkeypatch, tmp_path):
    """IPTV Simple, et l'ordre exact des arrêts et des démarrages demandés à Kodi."""
    from raketa import iptvkodi, partners
    b = Box()
    b.home = _Home()
    b.calls = []
    b.enabled = True
    b.channels = True
    b.waited = []
    instance = tmp_path / 'instance-settings-1.xml'

    b.loading = False                    # IPTV Simple charge sa liste et son guide

    def rpc(method, params=None, **more):
        assert method == 'Addons.SetAddonEnabled'
        assert params['enabled'] or not b.loading, 'Kodi s\'arrête net'
        b.enabled = params['enabled']
        b.calls.append('on' if b.enabled else 'off')

    def direct(request):
        import json
        assert json.loads(request)['method'] == 'PVR.GetClients'
        if not b.known:
            return '{"error": {"code": -32100, "message": "Failed to execute method."}}'
        return json.dumps({'result': {'clients': [{'addonid': addon} for addon in b.clients]}})
    b.known = True
    b.clients = ['pvr.iptvsimple']       # extensions TV que Kodi a en main

    class Monitor(object):
        def waitForAbort(self, seconds):
            b.waited.append(seconds)
            if b.on_wait:
                b.on_wait()
            return b.aborted
    b.on_wait, b.aborted = None, False
    monkeypatch.setattr(kodi, 'HOME', b.home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'jsonrpc', rpc)
    monkeypatch.setattr(kodi, 'monitor', Monitor)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon: True)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon: b.enabled)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(iptvkodi.xbmcvfs, 'translatePath', lambda path: str(tmp_path) + '/', raising=False)
    monkeypatch.setattr(iptvkodi.xbmc, 'getCondVisibility',
                        lambda cond: b.channels if cond == 'PVR.HasTVChannels' else
                        b.enabled if cond == 'System.AddonIsEnabled(pvr.iptvsimple)' else
                        b.watching if cond == 'Player.HasMedia' else False, raising=False)
    b.watching = False
    monkeypatch.setattr(iptvkodi, '_paths', lambda: ('/liste.m3u', str(tmp_path / 'report.json')))
    monkeypatch.setattr(iptvkodi.xbmc, 'executeJSONRPC', direct, raising=False)
    monkeypatch.setattr(iptvkodi, 'current_guide', lambda: b.guide)
    b.guide = ''
    monkeypatch.setattr(partners, 'install_addon', lambda *a, **k: True)
    b.instance = instance
    b.mod = iptvkodi
    return b


def test_two_requests_at_once_restart_the_tv_only_once(tv):
    # Vu dans Kodi 21 : deux ordres faits à la file, IPTV Simple fermé pendant qu'il démarre, Kodi s'arrête net.
    def second():
        tv.on_wait = None
        tv.channels = tv.known = False
        assert tv.mod.configure_pvr('/liste2.m3u', '')         # une analyse finit pendant l'arrêt
        assert tv.calls == ['off']                             # pas de second arrêt, pas de démarrage en avance
    tv.on_wait = second
    assert tv.mod.configure_pvr('/liste1.m3u', '')
    assert tv.calls == ['off', 'on']
    assert '/liste2.m3u' in tv.instance.read_text()            # rallumée sur ce qui a été écrit en dernier
    assert not tv.home.getProperty(tv.mod.TV_RESTARTING)
    tv.channels = tv.known = True

    def gone():
        tv.channels = tv.known = False
    tv.on_wait = gone
    assert tv.mod.configure_pvr('/liste3.m3u', '') and tv.calls == ['off', 'on', 'off', 'on']


def _clock(tv, monkeypatch):
    clock = [5000.0]
    monkeypatch.setattr(tv.mod.time, 'monotonic', lambda: clock[0])
    return clock


def test_a_restart_that_was_killed_is_finished_by_the_service(tv, monkeypatch):
    tv.enabled = False
    tv.mod._mark_restart(True)
    clock = _clock(tv, monkeypatch)
    tv.home.setProperty(tv.mod.TV_RESTARTING, '%.3f' % (clock[0] - 5))
    assert tv.mod.tv_work()
    tv.mod.tv_upkeep()
    assert not tv.mod.resume_pvr()                             # ni le service qui vient d'être mis à jour
    assert tv.calls == []                                      # encore en cours : on n'y touche pas
    clock[0] += 120
    tv.mod.tv_upkeep()
    assert tv.calls == ['on'] and tv.enabled and not tv.mod.tv_work()


def test_an_empty_tv_is_left_closed_long_enough(tv):
    tv.channels = tv.known = False
    assert tv.mod.configure_pvr('/liste.m3u', '')
    assert tv.calls == ['off', 'on'] and sum(tv.waited) >= 15


def test_the_tv_is_never_closed_while_it_loads_its_list_and_guide(tv):
    # IPTV Simple éteint pendant son chargement : Kodi s'arrête net, à chaque fois.
    tv.channels = False
    tv.loading = True
    tv.mod._note_tv_on()

    def step():
        if len(tv.waited) == 20:
            tv.loading, tv.channels = False, True          # chargée : Kodi montre ses chaînes
        elif tv.calls:
            tv.channels = tv.known = False
    tv.on_wait = step
    assert tv.mod.configure_pvr('/liste.m3u', '')
    assert tv.calls == ['off', 'on'] and len(tv.waited) > 20
    assert tv.mod._tv_loading()                            # rallumée : de nouveau protégée


def test_the_tv_gets_more_time_when_it_downloads_the_whole_guide(tv, monkeypatch):
    tv.channels = False
    clock = _clock(tv, monkeypatch)
    tv.mod._note_tv_on()
    monkeypatch.setattr(tv.mod.time, 'time', lambda: 4e9)  # la box se met à l'heure : sans effet
    assert tv.mod._tv_loading()
    clock[0] += 120
    assert not tv.mod._tv_loading()
    tv.guide = 'https://exemple/guide.xml.gz'
    tv.mod._note_tv_on()
    clock[0] += 120
    tv.guide = '/guide-du-jour.xml'                        # réglé entre-temps : elle charge encore l'ancien
    assert tv.mod._tv_loading()
    clock[0] += 200
    assert not tv.mod._tv_loading()
    tv.home.setProperty(tv.mod.TV_ON, 'x')
    assert not tv.mod._tv_loading()


def test_a_kodi_busy_after_a_film_gets_all_the_time_it_needs(tv):
    # Ses rangées d'accueil passent d'abord : il n'arrête la TV que 26 s plus tard. Rallumée avant, il s'arrêtait net.
    when = []

    def step():
        if sum(tv.waited) >= 26 and not when:
            tv.channels = tv.known = False
            when.append(sum(tv.waited))
        assert tv.calls != ['off', 'on'] or when
    tv.on_wait = step
    assert tv.mod.configure_pvr('/liste.m3u', '')
    assert tv.calls == ['off', 'on'] and when and sum(tv.waited) >= when[0] + tv.mod.TV_STOP_MORE


def test_the_tv_page_never_opens_over_a_film_started_while_waiting(tv, monkeypatch):
    # « TV » appuyé, la TV se prépare 10 s, un film est lancé pendant ce temps : la page TV s'ouvrait par-dessus.
    said, commands, where = [], [], ['Home']
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: said.append(a[0]))
    monkeypatch.setattr(tv.mod.xbmc, 'executebuiltin', lambda text, *a: commands.append(text), raising=False)
    monkeypatch.setattr(tv.mod, '_where', lambda: where[0])
    monkeypatch.setattr(tv.mod, '_busy_screen', lambda: where[0] == 'film')
    monkeypatch.setattr(tv.mod, '_scan_running', lambda: False)
    monkeypatch.setattr(tv.mod, 'has_channels', lambda: True)
    tv.channels = False

    def gate():
        assert said                                        # le message est déjà là
        where[0], tv.channels = 'film', True
    monkeypatch.setattr(tv.mod, 'tv_gate', gate)
    assert tv.mod.tv_wait('TVChannels', wait=2) == 'left'
    assert not [text for text in commands if text.startswith('ActivateWindow')]


LISTED = ('<settings version="2"><setting id="kodi_addon_instance_name">Raketa TV</setting>'
          '<setting id="m3uPath">/liste.m3u</setting></settings>')


def test_kodi_loading_the_tv_at_its_start_is_protected_too(tv):
    tv.channels = False
    tv.mod.note_tv_at_start()
    assert not tv.home.getProperty(tv.mod.TV_ON) and not tv.mod.note_tv_reloaded()     # aucune liste : rien à charger
    tv.instance.write_text(LISTED)
    tv.mod.note_tv_at_start()
    first = tv.home.getProperty(tv.mod.TV_ON)
    assert first and tv.mod._tv_loading()
    tv.mod.note_tv_at_start()                              # service relancé par une mise à jour : l'heure reste
    assert tv.home.getProperty(tv.mod.TV_ON) == first


def test_channels_of_another_source_do_not_say_that_ours_are_loaded(tv, monkeypatch):
    # Deux extensions TV : les chaînes de la plus rapide faisaient croire qu'IPTV Simple avait fini.
    clock = _clock(tv, monkeypatch)
    tv.mod._note_tv_on()
    assert not tv.mod._tv_loading()
    tv.clients = ['pvr.autre', 'pvr.iptvsimple']
    assert tv.mod._tv_loading()
    clock[0] += tv.mod.TV_START_WAIT
    assert not tv.mod._tv_loading()
    tv.clients = ['pvr.iptvsimple']
    monkeypatch.setattr(tv.mod, 'pvr_has_own_list', lambda: True)       # la liste de son fournisseur, à côté
    tv.mod._note_tv_on()
    clock[0] += tv.mod.TV_START_WAIT + 5                                # (son guide peut être long)
    assert tv.mod._tv_loading()


def test_first_channels_wait_until_kodi_has_closed_the_empty_tv(tv, monkeypatch):
    # Première installation : TV éteinte (aucune chaîne), rallumée 5 s après avec les premières. Kodi occupé
    # faisait les deux à la file.
    clock = _clock(tv, monkeypatch)
    tv.channels = tv.known = False
    assert tv.mod.tv_gate() and tv.calls == ['off']
    clock[0] += 5
    assert tv.mod.configure_pvr('/liste.m3u', '')
    assert tv.calls == ['off', 'on'] and sum(tv.waited) == tv.mod.TV_EMPTY_WAIT - 5
    tv.enabled = False
    del tv.waited[:]
    clock[0] += 60
    assert tv.mod.configure_pvr('/liste.m3u', '') and tv.waited == []


@pytest.mark.parametrize('what', ['film', 'page TV', 'TV appuyé'])
def test_what_was_opened_while_the_tv_loaded_is_not_disturbed(tv, monkeypatch, what):
    from raketa import tvfav
    tv.channels = False
    tv.mod._note_tv_on()

    def step():
        tv.channels = True
        tv.watching = what == 'film'
    tv.on_wait = step
    monkeypatch.setattr(tv.mod, 'tv_in_use', lambda: tv.channels and what != 'TV appuyé')
    if what == 'TV appuyé':
        tv.home.setProperty(tv.mod.TV_WAITING, '%f' % (time.time() - 20))
    assert tv.mod.configure_pvr('/liste.m3u', '')
    assert tv.calls == [] and tv.home.getProperty(tvfav.RELOAD_PROPERTY) and '/liste.m3u' in tv.instance.read_text()


def test_the_tv_is_not_switched_on_blindly_when_the_service_stops(tv):
    # Mise à jour de Raketa Flow pendant les quelques secondes d'une relance.
    tv.on_wait = lambda: setattr(tv, 'aborted', True)
    assert tv.mod.configure_pvr('/liste.m3u', '')
    assert tv.calls == ['off'] and tv.home.getProperty(tv.mod.TV_RESTARTING)
    assert os.path.exists(tv.mod._restart_mark()) and tv.mod.tv_work()       # le service suivant la rallumera


def test_no_list_left_never_closes_a_tv_still_loading(tv, monkeypatch):
    tv.channels, told = False, []
    monkeypatch.setattr(kodi, 'setting_int', lambda name, default=0: tv.mod.RAKETA_OFF)
    for name, value in (('configured_sources', []), ('has_channels', True), ('save_own', None),
                        ('clear_checkpoint', None), ('publish_status', None), ('_tv_settings', {})):
        monkeypatch.setattr(tv.mod, name, lambda *a, value=value: value)
    monkeypatch.setattr(tv.mod.iptv, 'write_text', lambda *a: None)
    monkeypatch.setattr(tv.mod.tvtools, 'all_path', lambda: '/toutes.m3u')
    tv.loading, tv.guide = True, 'https://exemple/guide.xml.gz'
    tv.mod._note_tv_on()
    assert tv.mod.forget_lists(lambda: told.append(len(tv.waited)))
    assert told == [0] and tv.calls == []                  # dit tout de suite ; toujours pas chargée : laissée

    def step():
        tv.loading, tv.channels = False, True
    tv.on_wait = step
    assert tv.mod.forget_lists() and tv.calls == ['off']


def test_a_foreign_tv_extension_is_not_closed_while_ours_loads(tv, monkeypatch):
    # Kodi referme et rouvre toutes les extensions TV quand l'une change : IPTV Simple, en plein chargement, l'arrêtait.
    from raketa import problems
    line = '2026-01-02 11:00:%02d.000 T:1 error <general>: AddOnLog: pvr.%s: Unable to connect'
    lines = [line % (s, name) for s in (11, 21, 31) for name in ('dvb', 'hts')]
    off = []
    monkeypatch.setattr(problems, 'failing_pvr', lambda fresh: {'pvr.dvb': 3, 'pvr.hts': 3} if fresh else {})
    monkeypatch.setattr(problems, 'addon_name', lambda addon: addon)
    monkeypatch.setattr(problems, 'note_fix', lambda text: None)
    monkeypatch.setattr(problems, 'T', lambda number: '%s %s' if number == 33383 else '%s')
    monkeypatch.setattr(kodi, 'setting_bool', lambda name, default=False: default)
    monkeypatch.setattr(kodi, 'playing', lambda: False)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon: addon not in off)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: off.append(params['addonid']))
    tv.instance.write_text(LISTED)
    tv.channels = False
    tv.mod.note_tv_at_start()
    assert problems.check_foreign_pvr(lines) == [] and off == []
    assert not tv.home.getProperty(problems.PVR_SEEN)      # ses échecs seront revus la fois suivante
    tv.channels = True
    clock = _clock(tv, monkeypatch)
    tv.home.clearProperty(tv.mod.TV_ON)
    assert problems.check_foreign_pvr(lines) == ['pvr.dvb'] and off == ['pvr.dvb']      # une à la fois
    tv.channels = False
    assert tv.mod._tv_loading()                            # la nôtre recharge : de nouveau protégée
    clock[0] += 100
    assert not tv.mod.tv_busy()


def test_nothing_is_closed_when_kodi_itself_is_closing(tv, monkeypatch):
    class Closing(object):
        def waitForAbort(self, seconds):
            return True
    monkeypatch.setattr(kodi, 'monitor', Closing)
    tv.channels = False
    tv.mod._note_tv_on()
    assert tv.mod.configure_pvr('/liste.m3u', '') and tv.calls == []


def test_the_service_never_waits_for_the_tv_itself():
    from raketa import service
    source = open(service.__file__, encoding='utf-8').read()
    assert 'target=iptvkodi.tv_upkeep' in source
    for slow in ('reload_tv_if_due(', 'check_tv_started(', 'reload_if_due('):
        assert slow not in source
