# -*- coding: utf-8 -*-
"""2.25, lecture : clip à la place du titre, Retour pendant le générique, chaîne ouverte pendant la
préparation, « Changer de source » sur une image figée, titre de la file sans lien, relance qui passe
devant un clic, écran de fin, « Autre source » sans liste, épisodes pas encore sortis."""
import datetime
import json
import os
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_nextprep as prep  # noqa: E402
import test_stall as cuts  # noqa: E402

from raketa import downloads, episodes, lists, perf, player, recommend, service, store  # noqa: E402

PLAY = 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=%d&t=%s&y=2026'


class _Text(str):
    """Texte d'une doublure de T : accepte n'importe quel nombre de %."""

    def __mod__(self, args):
        return '%s %s' % (str(self), args if isinstance(args, str) else ' '.join(str(a) for a in args)
                          if isinstance(args, tuple) else args)


@pytest.fixture
def flow(monkeypatch):
    """Préparation de la suite avec la vraie lecture de raketa.playing."""
    found = prep._Flow(monkeypatch)
    monkeypatch.setitem(player._LAUNCH, 'id', '')
    monkeypatch.setattr(player, 'T', lambda number: _Text(number))
    monkeypatch.setattr(player, '_playing_info', lambda: json.loads(
        found.home.getProperty(player.PLAYING_PROPERTY) or '{}'))
    found.home.setProperty(player.PLAYING_PROPERTY, json.dumps({'key': 'episode:current'}))
    found.home.setProperty('raketa.next.state', 'waiting')
    monkeypatch.setattr(player.xbmc, 'Player', lambda: found.video, raising=False)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    monkeypatch.setattr(player, '_offline', lambda: False)
    prep._cards(monkeypatch, 'play')
    return found


def _tracker(monkeypatch, session, home=None):
    svc = cuts._service(monkeypatch, session)
    del svc._credits_start                       # la vraie
    svc.auto_chain = 0
    svc.monitor = types.SimpleNamespace(waitForAbort=lambda s=0: False, abortRequested=lambda: False)
    home = home or prep._Home()
    monkeypatch.setattr(service.kodi, 'HOME', home)
    monkeypatch.setattr(service.kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: False, raising=False)
    monkeypatch.setattr(service.xbmc, 'getGlobalIdleTime', lambda: 10, raising=False)
    return svc


# --- 5. Petit clip (« fichier supprimé ») à la place du titre ----------------------------------------------

def _playing(total, position, kind='episode', runtime=55, season=1, **more):
    info = dict({'key': 'k', 'kind': kind, 'title': 'x', 'show': 'Lanterns' if kind == 'episode' else '',
                 'tmdb': '1', 'runtime': runtime, 'season': season, 'episode': 3}, **more)
    session = service.Session(json.dumps(info))
    session.position, session.total = position, total
    session.upcoming = {'url': 'u', 'name': 'E4'}
    return session


def _finish(monkeypatch, tmp_path, session, shown='u'):
    """Vraie fin de lecture, avec une vraie reprise à 25 min."""
    svc = _tracker(monkeypatch, session)
    del svc._save
    resume = store.ResumeStore(str(tmp_path / 'resume.json'))
    resume.save_position('k', 1500, 3300, title='x')
    monkeypatch.setattr(service.player, 'resume_store', lambda: resume)
    monkeypatch.setattr(service.player, 'bump_continue_row', lambda: None)
    monkeypatch.setattr(service, '_publish_rows', lambda: None)
    monkeypatch.setattr(service.Service, '_mark_on_trakt', staticmethod(lambda *a: None))
    monkeypatch.setattr(service.Service, '_run_job', lambda self, do, info, position=0, launch=None: None)
    cleared = []
    monkeypatch.setattr(service.player, 'clear_next', lambda: cleared.append(1))
    svc.ended(True)
    return svc, resume.get('k'), cleared


@pytest.mark.parametrize('address, awake', [('http://127.0.0.1:65220/files/a.mkv', True), ('http://h.example/a.mkv', False)])
def test_elementum_stays_awake_twenty_minutes_after_the_end(monkeypatch, tmp_path, address, awake):
    """Compté depuis le début du torrent, il était endormi dès la fin de chaque épisode long."""
    session = _playing(3300, 1200)
    svc = _tracker(monkeypatch, session)
    svc.playing_file = address
    asked = []
    monkeypatch.setattr(perf.kodi, 'HOME', service.kodi.HOME)
    service.kodi.HOME.setProperty('raketa.elementum.used', str(int(time.time()) - 3300))
    for name, value in (('has_addon', True), ('addon_enabled', True), ('playing', False)):
        monkeypatch.setattr(perf.kodi, name, lambda *a, value=value: value)
    monkeypatch.setattr(perf, 'elementum_on_demand', lambda: True)
    monkeypatch.setattr(perf.kodi, 'jsonrpc', lambda method, params=None: asked.append(method))
    monkeypatch.setattr(service, '_publish_rows', lambda: None)
    monkeypatch.setattr(service.Service, '_run_job', lambda self, do, info, position=0, launch=None: None)
    svc.ended(False)
    assert perf.elementum_sleep_if_idle() is not awake and bool(asked) is not awake


@pytest.mark.parametrize('kind', ['episode', 'movie'])
def test_a_removed_clip_is_not_seen_and_starts_nothing(monkeypatch, tmp_path, kind):
    svc, entry, cleared = _finish(monkeypatch, tmp_path, _playing(30, 30, kind))
    assert not entry.get('watched') and entry['position'] == 1500 and not svc.next_played and cleared


@pytest.mark.parametrize('session, kept', [
    (_playing(3200, 3200), False),                   # vidéo normale
    (_playing(200, 200, season=0), False),           # épisode spécial : court, c'est normal
    (_playing(400, 400), False),                     # court, mais plus de 5 min : peut être vrai
    (_playing(200, 200, runtime=0), False),          # durée du titre inconnue
    (_playing(200, 200), True)])                     # « Garder cette vidéo »
def test_a_real_video_still_counts_and_chains(monkeypatch, tmp_path, session, kept):
    session.kept = kept
    svc, entry, _ = _finish(monkeypatch, tmp_path, session)
    assert entry['watched'] and svc.next_played == [True]


def test_no_card_during_a_removed_clip(monkeypatch):
    prep._cards(monkeypatch, None)
    session = _playing(30, 5)
    svc = _tracker(monkeypatch, session)
    for session.position in range(5, 30):
        svc._upnext(session)
    assert not prep._Card.made and not session.upnext_done
    session.kept = True                              # « Garder cette vidéo » : la carte, mais pas dès le début
    session.position = 14
    svc._upnext(session)
    assert not prep._Card.made
    session.position = 16
    svc._upnext(session)
    assert len(prep._Card.made) == 1


def test_a_removed_clip_writes_no_position(monkeypatch, tmp_path):
    written = []
    monkeypatch.setattr(service.player, 'resume_store', lambda: types.SimpleNamespace(
        note_position=lambda key, position, total, **fields: written.append(position)))
    svc = _tracker(monkeypatch, None)
    svc._checkpoint(_playing(200, 100))
    assert not written
    svc._checkpoint(_playing(3200, 100))
    assert written == [100]


@pytest.mark.parametrize('kind, answer, waited, kept, other', [
    ('episode', 0, 2, True, False), ('episode', 0, 15, False, False), ('episode', -1, 2, False, False),
    ('episode', 1, 2, False, True), ('movie', 1, 2, True, False), ('movie', 0, 15, False, True),
    ('movie', -1, 2, False, True)])
def test_only_a_real_answer_keeps_the_short_video(monkeypatch, kind, answer, waited, kept, other):
    """Pas de réponse à la question : même suite qu'avant, mais le clip ne passe pas pour une vraie vidéo."""
    session = _playing(30, 9, kind)
    svc = _tracker(monkeypatch, session)
    clock, jobs, buttons = [1000.0], [], []
    monkeypatch.setattr(service.time, 'time', lambda: clock[0])
    monkeypatch.setattr(service, 'T', lambda number: _Text(number))

    class _Dialog(object):
        def yesnocustom(self, heading, text, custom, nolabel='', yeslabel='', autoclose=0):
            buttons.append((custom, nolabel, yeslabel, autoclose))
            clock[0] += waited
            return answer
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', _Dialog, raising=False)
    svc._run_job = lambda do, info, position=0, launch=None: jobs.append(do)
    monkeypatch.setattr(service.kodi, 'playing_video', lambda: True)
    svc._offer_other_source(session, 'very_short')
    assert buttons == [('', '33324', '33325', 15000) if kind == 'episode' else ('', '33325', '33324', 15000)]
    assert session.kept is kept and jobs == (['reject'] if other else [])


@pytest.mark.parametrize('stopped, other', [(True, []), (False, ['reject'])])
def test_stop_during_the_question_is_not_an_answer(monkeypatch, stopped, other):
    """Stop ferme aussi la question, avant que Kodi annonce l'arrêt : une autre source partait toute seule."""
    session, jobs, turns = _playing(30, 9, 'movie'), [], []
    svc = _tracker(monkeypatch, session)
    monkeypatch.setattr(service, 'T', lambda number: _Text(number))
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', lambda: types.SimpleNamespace(
        yesnocustom=lambda *a, **k: -1), raising=False)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda cond: not stopped and 'fullscreenvideo' in cond)

    def wait(seconds):
        turns.append(seconds)
        if len(turns) == 7:
            session.over = 'stopped'                  # Kodi l'annonce 0,7 s après
        return False
    svc.monitor = types.SimpleNamespace(waitForAbort=wait, abortRequested=lambda: False)
    svc._run_job = lambda do, info, position=0, launch=None: jobs.append(do)
    svc._offer_other_source(session, 'very_short')
    assert jobs == other and len(turns) == (7 if stopped else 0)


# --- 6. Retour dans les 90 dernières secondes --------------------------------------------------------------

@pytest.mark.parametrize('left', [300, 80, 30])
def test_back_near_the_end_cancels_the_next_episode(monkeypatch, flow, left):
    flow.video.position = flow.video.total - left

    def back():
        flow.video.on = False
        cuts._service(monkeypatch, None).ended(False)            # onPlayBackStopped
    flow.on_search = back
    flow.run(auto=True)
    assert not flow.started and flow.notes and '33235' in flow.notes[0]


@pytest.mark.parametrize('word', [{'finished': True}, {'finished': False, 'error': True}, None])
def test_the_real_end_still_starts_the_next_episode(monkeypatch, flow, word):
    flow.home.setProperty(player.OVER, 'stopped@%.6f' % (time.time() - 60))      # une autre vidéo, avant
    flow.video.position = flow.video.total - 45

    def end():
        flow.video.on = False
        if word:                                                 # (None : le service n'a rien dit)
            cuts._service(monkeypatch, None).ended(**word)
    flow.on_search = end
    flow.run(auto=True)
    assert len(flow.started) == 1


# --- 7. Une chaîne ouverte pendant la préparation ----------------------------------------------------------

def test_the_next_episode_does_not_cut_a_channel(flow):
    flow.video.position = flow.video.total - 20

    def end():
        flow.video.on = False
        flow.home.clearProperty(player.PLAYING_PROPERTY)

    def channel():
        flow.video.on, flow.video.position, flow.video.total = True, 5.0, 0.0
    flow.on_search, flow.after_check = end, channel
    flow.run(auto=True)
    assert not flow.started


def test_no_card_over_a_channel_when_the_stop_was_missed(flow):
    def channel():
        flow.home.clearProperty(player.PLAYING_PROPERTY)         # (Service.started : une chaîne n'a pas de clé)
        flow.video.position, flow.video.total = 5.0, 0.0
    flow.on_search = channel
    flow.run()
    assert not prep._Card.made and not flow.started


def test_a_radio_after_the_end_is_something_else():
    video = types.SimpleNamespace(isPlaying=lambda: True, isPlayingVideo=lambda: False, getTime=lambda: 0.0,
                                  getTotalTime=lambda: 0.0)
    current = player._Current(video)
    current.key = 'episode:current'
    assert not current.replaced()
    current.ended = True
    assert current.replaced()


# --- 8. « Changer de source » sur une image figée ----------------------------------------------------------

@pytest.mark.parametrize('case, start', [('joue', 2460), ('arretee', 2460), ('relancee', 2460),
                                         ('autre titre', 2460), ('deja arretee', 1800)])
@pytest.mark.parametrize('kind', ['link', 'bad'])
def test_the_place_is_kept_when_the_video_stops_under_the_list(monkeypatch, flow, case, start, kind):
    video = flow.video
    video.position, video.total = 2460.0, 6000.0
    video.on = case != 'deja arretee'

    def get_time():
        if not video.on:
            raise RuntimeError('Kodi is not playing any media file')
        return video.position
    video.getTime = get_time
    info = {'key': 'movie:tmdb1:', 'kind': 'movie', 'title': 'Dune', 'tmdb': '1', 'source': 'plugin://vs/a',
            'play_url': 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=1&t=Dune'}
    flow.home.setProperty(player.PLAYING_PROPERTY, json.dumps(info))
    ranked = [{'path': 'plugin://vs/a', 'host': 'uqload'}, {'path': 'plugin://vs/b', 'host': 'vidoza'}]
    monkeypatch.setattr(player, '_playing_context', lambda i: (None, dict(i), i['source'], ranked, []))
    monkeypatch.setattr(player, 'resume_store', lambda: types.SimpleNamespace(resume_point=lambda key: 1800))
    monkeypatch.setattr(player, 'source_choices', lambda *a: [('x', kind, ranked[1])])
    asked = []
    monkeypatch.setattr(player, 'play_candidates', lambda h, c, w, at=0, **k: asked.append(at) or True)
    monkeypatch.setattr(player, 'report_bad', lambda w, i, c, r, tl, position: asked.append(position))
    if kind == 'bad':
        monkeypatch.setattr(player, 'source_choices', lambda *a: [('x', 'bad', None), ('y', 'link', ranked[1])])

    class _Dialog(object):
        def select(self, *args, **kwargs):
            if case == 'arretee':
                video.on = False                 # 45 s figée : le service l'arrête, la liste reste ouverte
            elif case == 'relancee':
                video.position = 1.0             # relancée, pas encore revenue à sa place
            elif case == 'autre titre':
                video.position = 5000.0
                flow.home.setProperty(player.PLAYING_PROPERTY, json.dumps({'key': 'movie:autre'}))
            return 0
    monkeypatch.setattr(player.xbmcgui, 'Dialog', _Dialog, raising=False)
    player.change_source()
    assert asked == [start]


# --- 9. Un titre de la file « À suivre » sans aucun lien ---------------------------------------------------

@pytest.fixture
def queue(monkeypatch, tmp_path, flow):
    """File : un film pas encore en ligne, puis Dune ; ensuite l'épisode 6."""
    waiting = lists.Lists(str(tmp_path / 'lists.json'))
    monkeypatch.setattr(lists, 'lists', lambda: waiting)
    for number, title in ((11, 'Demain'), (22, 'Dune')):
        entry = lists.make_entry('movie', title, PLAY % (number, title), number, 2026)
        waiting.add(lists.QUEUE, dict(entry, added=int(time.time()) - 3600))
    monkeypatch.setattr(episodes, 'next_for', lambda info: {
        'url': prep.NEXT_URL, 'label': 'S1E6', 'name': 'Six'} if info.get('kind') == 'episode' else None)
    monkeypatch.setattr(player, 'elementum_for_next', lambda *a: False)
    flow.dead = ['11']

    def find(work, key, *args, **kwargs):
        flow.searches.append(work.title)
        return ([] if str(work.tmdb) in flow.dead else [{'path': 'ok-%s' % work.title}]), [], 0, False
    monkeypatch.setattr(player, 'find_ranked', find)
    return waiting


EPISODE = {'kind': 'episode', 'tmdb': '123', 'season': 1, 'episode': 5, 'key': 'e5', 'title': 'Lanterns'}


def _names(waiting):
    return [e['title'] for e in waiting.queue()]


def test_a_queue_title_without_link_lets_the_next_one_pass(flow, queue):
    upcoming = player.find_upcoming(EPISODE)
    assert upcoming['name'] == 'Demain'
    kept = player.prepare_sources(EPISODE, upcoming, sleep=lambda s: None)
    assert kept['name'] == 'Dune' and flow.home.getProperty('raketa.next.name') == 'Dune'
    assert flow.home.getProperty('raketa.next.state') == 'ready'
    assert _names(queue) == ['Demain', 'Dune']                    # il reste dans la file
    assert [n for n in flow.notes if '33517' in n]
    # Épisode suivant : il n'est plus proposé ni cherché, et rien n'est redit.
    flow.searches[:], flow.notes[:] = [], []
    assert player.find_upcoming(EPISODE)['name'] == 'Dune'
    player.prepare_sources(EPISODE, player.find_upcoming(EPISODE), sleep=lambda s: None)
    assert flow.searches == ['Dune'] and not flow.notes


def test_the_next_episode_when_the_whole_queue_has_no_link(flow, queue):
    flow.dead = ['11', '22']
    kept = player.prepare_sources(EPISODE, player.find_upcoming(EPISODE), sleep=lambda s: None)
    assert kept['name'] == 'Six' and flow.home.getProperty('raketa.next.state') == 'ready'


def test_nothing_else_to_play_keeps_the_greyed_button(flow, queue):
    flow.dead = ['11', '22']
    film = {'kind': 'movie', 'tmdb': '9', 'key': 'm', 'title': 'Film'}
    kept = player.prepare_sources(film, player.find_upcoming(film), sleep=lambda s: None)
    assert kept['name'] == 'Dune' and flow.home.getProperty('raketa.next.state') == 'none'
    assert flow.home.getProperty('raketa.next.name') == 'Dune'


@pytest.mark.parametrize('why', ['internet', 'erreur', 'elementum muet', 'autre video'])
def test_an_unfinished_search_does_not_push_the_title_aside(monkeypatch, flow, queue, why):
    upcoming, stopped = player.find_upcoming(EPISODE), []
    if why == 'internet':
        monkeypatch.setattr(player, '_offline', lambda: True)
    elif why == 'erreur':
        def broken(*args, **kwargs):
            raise RuntimeError('vStream')
        monkeypatch.setattr(player, 'find_ranked', broken)
    elif why == 'elementum muet':
        monkeypatch.setattr(player, 'elementum_for_next', lambda *a: True)       # (flow.torrents : None)
    else:
        def interrupted(*args, **kwargs):
            stopped.append(1)
            return [], [], 0, False
        monkeypatch.setattr(player, 'find_ranked', interrupted)
    kept = player.prepare_sources(EPISODE, upcoming, should_stop=lambda: bool(stopped), sleep=lambda s: None)
    assert kept['name'] == 'Demain' and player._queued_upcoming()['name'] == 'Demain'


def test_a_title_put_back_in_the_queue_or_a_day_later_is_tried_again(monkeypatch, flow, queue):
    player._note_without_link(lists.play_key(PLAY % (11, 'Demain')))
    assert player._queued_upcoming()['name'] == 'Dune'
    entry = lists.make_entry('movie', 'Demain', PLAY % (11, 'Demain'), 11, 2026)
    queue.remove(lists.QUEUE, entry['key'])
    queue.add(lists.QUEUE, dict(entry, added=int(time.time()) + 5))
    assert [e['title'] for e in queue.queue()][-1] == 'Demain'
    queue.remove(lists.QUEUE, lists.play_key(PLAY % (22, 'Dune')))
    assert player._queued_upcoming()['name'] == 'Demain'
    queue.remove(lists.QUEUE, entry['key'])
    queue.add(lists.QUEUE, dict(entry, added=1))
    assert player._queued_upcoming() is None
    later = time.time() + player.NO_LINK_FOR + 1
    monkeypatch.setattr(player.time, 'time', lambda: later)
    assert player._queued_upcoming()['name'] == 'Demain'


def test_the_queue_goes_on_after_a_background_search_without_result(monkeypatch, flow, queue):
    """Le titre cherché en arrière-plan est encore en tête de la file : il était relancé sans fin."""
    asked = []
    monkeypatch.setattr(player, 'play_url', asked.append)
    player._note_without_link(lists.play_key(PLAY % (11, 'Demain')))
    player._play_queue_head()
    assert asked == [PLAY % (22, 'Dune')]


def test_next_pressed_on_a_title_without_link_prepares_the_following_one(flow, queue):
    """« Suivant » pressé tôt, avant la préparation du service."""
    player.find_upcoming(EPISODE)
    player.play_next()
    assert flow.searches == ['Demain', 'Dune'] and len(prep._Card.made) == 1
    assert [s['paths'] for s in flow.started] == [['ok-Dune']]


def test_at_the_end_the_following_title_starts(monkeypatch, flow, queue, tmp_path):
    """Rien n'était préparé : la suite se cherche une fois la vidéo finie, sur l'écran de chargement."""
    monkeypatch.setattr(downloads, 'local_file', lambda key: None)
    for name in ('user_path', 'profile_path'):
        monkeypatch.setattr(player.kodi, name, lambda *a: str(tmp_path / a[-1]))
    monkeypatch.setattr(player, '_while_searching', lambda *a: types.SimpleNamespace(
        stop=lambda: None, done=threading.Event()))
    monkeypatch.setattr(player, 'offer_manual', lambda *a, **k: flow.notes.append('manual'))
    player.find_upcoming(EPISODE)
    flow.video.on = False
    flow.home.clearProperty(player.PLAYING_PROPERTY)
    player.play_next(auto=True)
    assert flow.searches == ['Demain', 'Dune'] and [s['paths'] for s in flow.started] == [['ok-Dune']]
    assert 'manual' not in flow.notes


@pytest.mark.parametrize('answer, started', [({}, True), ({'told': True, 'nothing': True}, True),
                                             ({'told': True}, False)])
def test_elementum_finds_nothing_for_a_queue_title(monkeypatch, flow, queue, answer, started):
    """Retour pendant Elementum (« told » seul) : on s'arrête là. Rien trouvé : la suite d'après."""
    monkeypatch.setattr(player, 'try_elementum',
                        lambda handle, info, resume_at=0, state=None, **k: state.update(answer) and False)
    monkeypatch.setattr(player, 'play_work', lambda handle, params, resume_at=None: player._launch_after_queued(
        params.get('queued'), {}) and None)
    upcoming = player.find_upcoming(EPISODE)
    player.set_next(dict(upcoming, via='elementum'), 'ready')
    flow.video.on, asked = False, []
    monkeypatch.setattr(player, 'play_url', lambda url, **k: asked.append(url))
    player.play_next(auto=True)
    assert asked == ([PLAY % (22, 'Dune')] if started else [])


def test_next_follows_the_service_to_the_following_title(flow, queue):
    """Le service cherche déjà : « Suivant » le suit, et passe avec lui au titre d'après."""
    player.set_next(player.find_upcoming(EPISODE), 'searching')
    flow.home.setProperty('raketa.next.beat', str(time.time()))
    ticks = []

    def sleep(seconds):
        ticks.append(seconds)
        if len(ticks) == 1:
            player._note_without_link(lists.play_key(PLAY % (11, 'Demain')))
            player.set_next(player.find_upcoming(EPISODE), 'ready')
        return False
    params = dict(player.parse_qsl(player.urlsplit(PLAY % (11, 'Demain')).query))
    params['queued'] = player._queued_next(player.work_from_params(params)[1])
    player._play_behind(params, player=flow.video, sleep=sleep)
    assert flow.searches == ['Dune'] and [s['paths'] for s in flow.started] == [['ok-Dune']]


def test_the_service_shows_the_card_of_the_title_kept(monkeypatch, flow, queue):
    session = _playing(2400, 1300)
    session.info = dict(EPISODE)
    session.busy_at = 0
    svc = _tracker(monkeypatch, session, flow.home)
    svc._prepare_next(session)
    assert session.upcoming['name'] == 'Dune'
    # « Suivant » a pu passer encore un titre dans son propre appel : la carte suit le bouton.
    player.set_next({'url': prep.NEXT_URL, 'name': 'Six'}, 'ready')
    prep._cards(monkeypatch, None)
    session.position = 2390
    svc._upnext(session)
    assert [card.upcoming['name'] for card in prep._Card.made] == ['Six']


# --- 10. Relance après une coupure, et un autre titre cliqué -----------------------------------------------

def _click(home):
    home.setProperty(player.LOADING_LAUNCH, 'dune')
    home.setProperty('raketa.loading.title', 'Dune')


@pytest.mark.parametrize('when', ['attente', 'essai', 'clic'])
def test_the_relaunch_gives_way_to_the_title_just_clicked(monkeypatch, when):
    svc = cuts._reconnect_service(monkeypatch, online_after=2)
    home = service.kodi.HOME
    home.setProperty(player.LOADING_LAUNCH, 'opp')
    launched = []

    def wait(seconds):
        svc.monitor.waits += 1
        if svc.monitor.waits == 2 and when == 'attente':
            _click(home)
        elif svc.monitor.waits == 2 and when == 'clic':
            home.setProperty(player.CLICK, '1')
            home.setProperty('raketa.loading.title', 'Dune')
        elif launched and when == 'essai' and home.getProperty(player.LOADING_LAUNCH) != 'dune':
            _click(home)
        return False
    svc.monitor.waitForAbort = wait

    def relaunch():
        launched.append(1)
        home.setProperty(player.LOADING_LAUNCH, 'relance %d' % len(launched))     # run_job : new_launch()
        return False
    svc._reconnect(relaunch, [], threading.Event())
    assert len(launched) == (1 if when == 'essai' else 0)
    assert home.getProperty('raketa.loading.title') == 'Dune' and svc.told == []


def test_its_own_launches_do_not_stop_the_relaunch(monkeypatch):
    svc = cuts._reconnect_service(monkeypatch, online_after=0)
    launched = []

    def relaunch():
        launched.append(1)
        service.kodi.HOME.setProperty(player.LOADING_LAUNCH, 'relance %d' % len(launched))
        service.kodi.HOME.setProperty('raketa.loading.title', 'Oppenheimer')
        return False
    svc._reconnect(relaunch, [], threading.Event())
    assert len(launched) == service.RECONNECT_TRIES and svc.told == ['33166']
    assert not service.kodi.HOME.getProperty('raketa.loading.title')              # l'écran ne reste pas


@pytest.mark.parametrize('clicked, launch, done', [('', 'opp', '1'), ('', 'dune', '2'), ('1', 'opp', '2')])
def test_the_plugin_checks_again_before_relaunching(monkeypatch, clicked, launch, done):
    """RunPlugin met 1 à 2 s : le clic peut tomber entre la demande du service et son démarrage."""
    home = prep._Home()
    monkeypatch.setattr(player.kodi, 'HOME', home)
    monkeypatch.setattr(player.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'back_pressed', lambda: False)
    monkeypatch.setitem(player._LAUNCH, 'id', '')
    calls = []
    monkeypatch.setattr(player, 'reconnect', lambda info, position, outcome=None: calls.append(position) or True)
    home.setProperty(player.LOADING_LAUNCH, 'opp')
    svc = service.Service.__new__(service.Service)
    svc.launch_mark = 'opp'

    def run_plugin(command):
        home.setProperty(player.LOADING_LAUNCH, launch)
        home.setProperty(player.CLICK, clicked)
        token = command.split('token=')[1].rstrip(')')
        player.run_job('reconnect', token)
        svc.answer = home.getProperty(player.JOB_RESULT % token)
    monkeypatch.setattr(service.xbmc, 'executebuiltin', run_plugin, raising=False)
    svc.monitor = types.SimpleNamespace(abortRequested=lambda: False, waitForAbort=lambda s: False)
    assert svc._run_job('reconnect', {'key': 'movie:opp'}, 3000) is True
    assert svc.answer == done and calls == ([3000] if done == '1' else [])
    assert done == '1' or home.getProperty(player.LOADING_LAUNCH) == launch


# --- 11. Écran de fin --------------------------------------------------------------------------------------

class _EndScreen(object):
    shown, during = [], None
    result = None
    closed = False

    @classmethod
    def create(cls, **attrs):
        return cls()

    def doModal(self):
        _EndScreen.shown.append(1)
        if _EndScreen.during:
            _EndScreen.during()

    def close(self):
        _EndScreen.shown.append('ferme')


def _end(monkeypatch, event, modal=()):
    svc = _tracker(monkeypatch, None)
    home, left = service.kodi.HOME, list(modal)
    svc.player = types.SimpleNamespace(isPlaying=lambda: False)
    svc.skip_dialog = svc.upnext_dialog = None
    svc.intro_offer = ('', '')
    del svc._end_screen, svc._close_dialogs
    fake = types.ModuleType('raketa.windows')
    fake.EndScreen = _EndScreen
    _EndScreen.shown, _EndScreen.during = [], None
    monkeypatch.setitem(sys.modules, 'raketa.windows', fake)
    monkeypatch.setattr(service.xbmc, 'getCondVisibility',
                        lambda cond: 'HasActiveModalDialog' in cond and bool(left) and left.pop(0), raising=False)

    def slow(info, limit=10):                    # TMDB répond en quelques secondes
        if event:
            home.setProperty(*event())
        return [{'title': 'A', 'path': 'p', 'kind': 'show'}]
    monkeypatch.setattr(recommend, 'similar', slow)
    return svc


@pytest.mark.parametrize('event', [lambda: ('raketa.loading.title', 'Dune'), lambda: (player.CLICK, '1'),
                                   lambda: (player.LAST_REQUEST, '%.3f' % (time.time() + 1))])
def test_the_end_screen_does_not_open_over_the_title_just_clicked(monkeypatch, event):
    svc = _end(monkeypatch, event)
    svc._end_screen(_playing(3000, 3000))
    assert _EndScreen.shown == []


@pytest.mark.parametrize('modal, shown', [((), [1]), ((True, True), [1]), ((True,) * 50, [])])
def test_the_end_screen_waits_for_the_windows_of_the_player(monkeypatch, modal, shown):
    svc = _end(monkeypatch, None, modal)
    service.kodi.HOME.setProperty(player.LAST_REQUEST, '%.3f' % (time.time() - 3000))      # l'épisode fini
    svc._end_screen(_playing(3000, 3000))
    assert _EndScreen.shown == shown and svc.end_screen is None


def test_the_end_screen_closes_when_a_video_starts(monkeypatch):
    svc = _end(monkeypatch, None)
    _EndScreen.during = lambda: svc._close_dialogs()            # Service.started()
    svc._end_screen(_playing(3000, 3000))
    assert _EndScreen.shown == [1, 'ferme']


@pytest.mark.parametrize('following, loaded', [(None, True), ({'url': 'u'}, False)])
def test_suggestions_are_ready_before_the_last_episode_ends(monkeypatch, following, loaded):
    session = _playing(3000, 2700)
    session.upcoming, session.checked = None, True
    svc = _tracker(monkeypatch, session)
    monkeypatch.setattr(service.kodi, 'setting_bool', lambda key, default=False: False)
    monkeypatch.setattr(player, 'find_upcoming', lambda info, should_stop=None: following)
    svc._prepare_next(session)
    session.prepare_started, calls = True, []
    svc.player = types.SimpleNamespace(isPlayingVideo=lambda: True, getTime=lambda: 2700, getTotalTime=lambda: 3000)
    svc._voice = svc._skip = svc._upnext = svc._adaptive = lambda s: None
    svc._load_recos = lambda s: calls.append(1)
    svc.tick()
    svc.tick()
    time.sleep(0.05)
    assert calls == ([1] if loaded else [])


# --- 12. L'écran du titre cliqué pendant une préparation abandonnée -----------------------------------------

@pytest.mark.parametrize('clicked', [True, False])
def test_an_abandoned_preparation_leaves_the_screen_of_the_new_title(monkeypatch, flow, clicked):
    flow.home.setProperty(player.LOADING_LAUNCH, 'episode')

    def back():
        flow.video.on = False
        flow.home.setProperty('raketa.loading.title', 'Dune')
        if clicked:                              # (sinon : écran laissé par une erreur, il s'en va)
            _click(flow.home)
            flow.home.setProperty(player.LAST_REQUEST, '%.3f' % (time.time() + 1))
    flow.on_search = back
    player.play_behind(dict(player.parse_qsl(player.urlsplit(prep.NEXT_URL).query)))
    assert flow.home.getProperty('raketa.loading.title') == ('Dune' if clicked else '')


# --- 13. « Autre source » sans liste en mémoire ------------------------------------------------------------

@pytest.fixture
def lonely(monkeypatch, tmp_path, flow):
    """Film parti d'un lien retenu, liste des sources trop ancienne."""
    resume = store.ResumeStore(str(tmp_path / 'resume.json'))
    info = {'key': 'movie:tmdb1:2021', 'kind': 'movie', 'title': 'Dune', 'tmdb': '1', 'runtime': 155,
            'source': 'plugin://vs/a', 'play_url': PLAY.replace('2026', '2021') % (1, 'Dune')}
    resume.save_position(info['key'], 1500, 9000, title='Dune')
    resume.update(info['key'], last_source=info['source'], last_source_info={'host': 'uqload'})
    flow.bad, flow.calls, flow.resume = [], [], resume
    monkeypatch.setattr(player, 'resume_store', lambda: resume)
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(get=lambda *a: None))
    monkeypatch.setattr(player, 'mark_bad', lambda key, source: flow.bad.append(source))
    monkeypatch.setattr(player, 'bad_sources', lambda key, cache=None: list(flow.bad))
    monkeypatch.setattr(player, 'elementum_url', lambda info: '')
    monkeypatch.setattr(player, '_stop_current', lambda **k: flow.calls.append('stop'))
    monkeypatch.setattr(player, 'play_work', lambda handle, params, resume_at=None, **k: flow.calls.append(
        (params['t'], resume_at, resume.get(info['key'])['last_source'])))
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, work_info, at=0, **k: flow.calls.append(
        ([c['path'] for c in cands], at)) or True)
    flow.home.setProperty(player.PLAYING_PROPERTY, json.dumps(info))
    return info


@pytest.mark.parametrize('playing', [True, False])
def test_a_clip_without_other_source_starts_a_new_search(flow, lonely, playing):
    flow.video.on, flow.video.total, flow.video.position = playing, 30.0, 9.0
    assert player.reject_playing(lonely) is True
    assert flow.calls == ['stop', ('Dune', 1500, '')] and flow.bad == ['plugin://vs/a']
    assert not [n for n in flow.notes if '33399' in n]


def test_the_start_chosen_for_the_title_is_kept(flow, lonely):
    """« Recommencer » choisi au lancement : la source suivante aussi part du début."""
    flow.video.on = False
    player.reject_playing(dict(lonely, resume_at=0))
    assert flow.calls[-1][1] == 0


@pytest.mark.parametrize('found', [True, False])
def test_a_long_wrong_video_goes_on_during_the_search(flow, lonely, found):
    flow.video.total, flow.video.position = 2400.0, 9.0
    flow.ranked = [{'path': 'plugin://vs/a'}] + ([{'path': 'plugin://vs/b'}] if found else [])
    assert player.reject_playing(lonely) is found
    assert len(flow.searches) == 1 and flow.searches[0]['video_on']
    assert flow.calls == ([(['plugin://vs/b'], 1500)] if found else [])
    assert bool([n for n in flow.notes if '33399' in n]) is not found


def test_a_title_clicked_meanwhile_is_not_stopped(flow, lonely):
    flow.video.on = False
    player._LAUNCH['id'] = 'job'
    flow.home.setProperty(player.LOADING_LAUNCH, 'dune 2')
    assert player.reject_playing(lonely) is False and flow.calls == []


# --- 14. Épisode pas encore sorti dans la liste du lecteur --------------------------------------------------

@pytest.mark.parametrize('choice, launched', [(1, ['e4']), (2, []), (3, ['e6'])])
def test_an_episode_not_released_yet_is_marked_and_not_searched(monkeypatch, flow, choice, launched):
    soon = datetime.date.today() + datetime.timedelta(days=5)
    days = {3: '2020-12-01', 4: '2020-12-08', 5: soon.isoformat(), 6: None}
    items = [dict({'kind': 'episode', 'episode': n, 'season': 1, 'name': 'E%d' % n, 'path': 'e%d' % n},
                  **({'aired': day} if day else {})) for n, day in days.items()]
    monkeypatch.setattr(episodes, 'season_items', lambda *a, **k: list(items))
    monkeypatch.setattr(player.kodi, 'short_day', lambda day: day.isoformat())
    monkeypatch.setattr(player, '_playing_info', lambda: {'kind': 'episode', 'tmdb': '1', 'show': 'X', 'season': 1,
                                                          'episode': 3})
    seen, urls = [], []
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(
        select=lambda heading, labels, preselect=0: seen.extend(labels) or choice), raising=False)
    monkeypatch.setattr(player, 'play_url', lambda url, **k: urls.append(url))
    player.show_episodes()
    out = '33483 %s' % soon.isoformat()
    assert [out in label for label in seen] == [False, False, True, False]
    assert urls == launched and flow.notes == ([] if launched else [out])
