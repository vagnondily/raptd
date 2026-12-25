# -*- coding: utf-8 -*-
"""2.24, lecture : avance jusqu'au bout, chaîne ouverte par-dessus un film, spéciaux (saison 0), source
choisie à la main qui ne démarre pas, box sans internet, compte à rebours en pause, boutons des réglages."""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401
from test_stall import _Session, _service  # noqa: E402

from raketa import kodi, player, router, service  # noqa: E402

FIXTURES = (home, settings)
ROOT = os.path.join(os.path.dirname(__file__), '..')


# --- Fin d'une vidéo --------------------------------------------------------------------------------

@pytest.mark.parametrize('target, position, finished', [
    (3000, 3000, True), (3300, 3000, True),          # avance au bout, ou plus loin : vraie fin
    (1500, 1500, False)])                            # avance au milieu, lien coupé : reprise là
def test_jump_to_the_end_is_a_real_end(monkeypatch, target, position, finished):
    session = _Session(2400, 3000)
    svc = _service(monkeypatch, session)
    svc._run_job = lambda *a, **k: None
    svc.freeze.update(True, False, 2400, service.time.time())
    svc.freeze.sought(target, service.time.time())
    svc.ended(True)
    assert session.position == position
    assert svc.saved == [finished] and bool(svc.reconnects) == (not finished)


def test_a_channel_opened_over_a_film_saves_the_film_and_forgets_it(monkeypatch, home):
    session = _Session(600, 3000)
    svc = _service(monkeypatch, session)
    home[player.PLAYING_PROPERTY], home[player.SOURCE_LABEL] = session.raw, 'uqload'
    svc._drop_replaced()
    assert svc.saved == [False] and session.stop.is_set() and svc.session is None
    assert not home.get(player.PLAYING_PROPERTY) and not home.get(player.SOURCE_LABEL)
    svc._drop_replaced()                             # plus de film : rien
    assert svc.saved == [False]


# --- Spéciaux (saison 0) ------------------------------------------------------------------------------

def test_a_special_keeps_its_season_in_the_address(monkeypatch):
    class Text(str):
        def __mod__(self, values):
            return self
    monkeypatch.setattr(player, 'T', lambda number: Text(number))
    assert player._num(0) == 0 and player._num(None) == '' and player._num(3) == 3
    work, _ = player.work_from_params({'k': 'episode', 't': 'Dark', 's': '0', 'e': '1'})[:2]
    assert work.season == 0 and work.episode == 1
    old, _ = player.work_from_params({'k': 'episode', 't': 'Dark', 's': '', 'e': '1'})[:2]
    assert old.season == 0                           # gardé avant la 2.24 : la saison manquait
    anime, _ = player.work_from_params({'k': 'episode', 't': 'Naruto', 's': '1', 'e': '1', 'an': '1'})[:2]
    assert anime.anime


# --- Source choisie à la main ----------------------------------------------------------------------------

@pytest.fixture
def notes(monkeypatch):
    out = []
    monkeypatch.setattr(player, 'T', lambda number: 'T%d' % number)
    monkeypatch.setattr(kodi, 'notify', lambda text, *a, **k: out.append(text))
    monkeypatch.setattr(player, 'clear_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, '_tell_offline', lambda info: out.append('offline'))
    return out


@pytest.mark.parametrize('outcome, told, again', [
    ({'cancelled': True}, [], False), ({'offline': True}, ['offline'], False),
    ({'stuck': True}, ['T33418'], False), ({}, ['T32311'], True)])
def test_a_source_that_does_not_start_says_why(notes, outcome, told, again):
    assert player._tell_not_started({}, outcome) is again and notes == told


def test_the_list_comes_back_after_a_dead_link_chosen_by_hand(notes, monkeypatch):
    ranked = [{'path': 'a', 'label': 'A'}, {'path': 'b', 'label': 'B'}]
    shown, played, picks = [], [], [0, 1]

    class Dialog(object):
        def select(self, heading, labels):
            shown.append(['T32315' in label for label in labels])
            return picks.pop(0)

    def play(handle, cands, *args, **kwargs):
        played.append(cands[0]['path'])
        return cands[0]['path'] == 'b'
    monkeypatch.setattr(player.xbmcgui, 'Dialog', Dialog)
    monkeypatch.setattr(player.sources, 'describe', lambda cand: cand['path'])
    monkeypatch.setattr(player, 'play_candidates', play)
    player.offer_manual(None, ranked, {})
    assert played == ['a', 'b'] and notes == ['T32311']
    assert shown == [[False, False], [True, False]]              # la liste revient, le lien mort est marqué


# --- Réglages : un bouton agit après la fermeture de la fenêtre ---------------------------------------------

def test_buttons_of_the_settings_save_and_close_first(monkeypatch):
    calls, is_open = [], [True]
    monkeypatch.setattr(router.xbmc, 'getCondVisibility',
                        lambda cond: is_open[0] if 'addonsettings' in cond.lower() else False, raising=False)

    def builtin(command, *args):
        calls.append(command)
        is_open[0] = False
    monkeypatch.setattr(router.xbmc, 'executebuiltin', builtin, raising=False)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(waitForAbort=lambda s: False,
                                                                      abortRequested=lambda: False))
    router.close_settings()
    assert calls, 'la fenêtre doit être enregistrée et fermée'
    done = len(calls)
    router.close_settings()                          # déjà fermée : rien
    assert len(calls) == done


def test_no_button_of_the_settings_opens_a_page_behind_them():
    xml = open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'settings.xml'), encoding='utf-8').read()
    source = open(router.__file__, encoding='utf-8').read()
    assert '<data>ActivateWindow' not in xml and '<data>Addon.OpenSettings(service.subtitles' not in xml
    for action in router.AFTER_SETTINGS:
        assert "action == '%s'" % action in source or "'%s'" % action in source.split('AFTER_SETTINGS = ', 1)[1]


def test_every_press_counts_ten_seconds(monkeypatch):
    session = _Session(300, 1440)
    svc = _service(monkeypatch, session)
    sought, clock = [], [300.0]
    svc.player = types.SimpleNamespace(getTime=lambda: clock[0], getTotalTime=lambda: 1440.0,
                                       seekTime=sought.append)
    svc.freeze.update(True, False, 300, service.time.time())
    svc.step(10), svc.step(10), svc.step(10)         # l'image n'est pas encore repartie : l'heure reste 5:00
    assert sought == [310, 320, 330]
    clock[0] = 331.0                                 # arrivée
    svc.step(-10)
    assert sought[-1] == 321
    clock[0] = 1436.0
    svc.freeze.jump = None
    svc.step(10)
    assert sought[-1] == 1439                        # jamais au-delà de la fin
    svc.player.getTotalTime = lambda: 0.0
    svc.step(10)
    assert len(sought) == 5                          # direct


def test_ten_seconds_buttons_add_up():
    osd = open(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'VideoOSD.xml'), encoding='utf-8').read()
    assert 'NotifyAll(raketaflow,step_forward)' in osd and 'NotifyAll(raketaflow,step_back)' in osd
    assert osd.count('Property(raketa.step)') == 4 and service.STEP_READY == 'raketa.step'
    assert '<onclick>Seek(' not in osd
    assert 'Player.TempoEnabled' in osd


# --- Fin d'une vidéo : suggestion choisie ---------------------------------------------------------------

def _choose(monkeypatch, entry, click_play=False):
    done = []
    monkeypatch.setattr(service.xbmc, 'executebuiltin', lambda b, *a: done.append(b), raising=False)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda c: click_play, raising=False)
    service.Service._open_choice({'path': entry['path'], 'folder': entry.get('folder', False)}, [entry])
    assert len(done) == 1
    return done[0]


def test_a_suggested_series_opens_its_page_not_a_folder(monkeypatch):
    show = {'kind': 'show', 'tmdb': '2011', 'title': 'Coeur de Vanille', 'folder': True,
            'path': 'plugin://plugin.video.raketaflow/?a=browse&u=x'}
    for click_play in (False, True):                 # « un clic lance la lecture » ne concerne que les films
        done = _choose(monkeypatch, show, click_play)
        assert done.startswith('RunPlugin(') and 'a=page&k=show&id=2011' in done


def test_a_suggested_film_follows_the_click_setting(monkeypatch):
    film = {'kind': 'movie', 'tmdb': '5', 'title': 'La suite : Dune 2', 'name': 'Dune 2',
            'path': 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=5'}
    assert 'a=page&k=movie&id=5&t=Dune+2' in _choose(monkeypatch, film)
    assert _choose(monkeypatch, film, True) == 'RunPlugin(%s)' % film['path']


def test_a_suggestion_without_a_page_still_opens(monkeypatch):
    folder = {'kind': 'folder', 'title': 'X', 'folder': True, 'path': 'plugin://x/?a=1'}
    assert _choose(monkeypatch, folder) == 'ActivateWindow(Videos,"plugin://x/?a=1",return)'
