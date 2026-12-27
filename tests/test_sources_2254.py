# -*- coding: utf-8 -*-
"""Une source ne part pas : l'autre sorte est essayée, un torrent mort n'est pas relancé, et c'est dit quand rien ne
part (analyse de la 2.25.3)."""
import http.server
import importlib
import json
import os
import sys
import threading
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
importlib.import_module('test_french_and_rows_222')        # (faux modules Kodi)

from raketa import kodi, player, relay  # noqa: E402


def _torrent(n):
    return {'play': 'plugin://plugin.video.elementum/play?uri=magnet%%3A%%3Fxt%%3Durn%%3Abtih%%3A%s' % (str(n) * 40), 'hash': str(n) * 40,
            'label': 'T%d' % n}


LINKS = [{'path': 'plugin://v/?n=%d' % n} for n in range(1, 4)]
TORRENTS = [_torrent(n) for n in range(1, 4)]


@pytest.fixture
def stage(monkeypatch):
    """Ce qui est essayé, dans l'ordre ; good = ce qui démarre."""
    seen = types.SimpleNamespace(tried=[], said=[], good=[], cancelled=False)
    monkeypatch.setattr(player, '_LAUNCH', {'id': 'x', 'held': 0.0})
    monkeypatch.setattr(player, '_still_mine', lambda: True)
    monkeypatch.setattr(player, '_stop_current', lambda *a, **k: None)
    monkeypatch.setattr(player, '_set_aside', lambda *a: None)
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, '_tell_not_started', lambda info, outcome: seen.said.append(dict(outcome)))

    def links(handle, cands, info, at=0, stop_first=False, report=None):
        seen.tried += [c['path'][-1] for c in cands]
        report.update(cancelled=seen.cancelled)
        return 'liens' in seen.good

    def torrent(handle, entries, info, at=0, state=None):
        seen.tried += [e['label'] for e in entries]
        if seen.cancelled:
            state['told'] = True
        return 'torrents' in seen.good
    monkeypatch.setattr(player, 'play_candidates', links)
    monkeypatch.setattr(player, '_play_torrents', torrent)
    return seen


def test_bad_torrent_then_the_links_of_the_same_list(stage):
    stage.good = ['liens']
    info = {'torrent': TORRENTS[0], 'play_url': 'x'}
    assert player.report_bad({}, info, player.source_id(TORRENTS[0]), LINKS, TORRENTS, 60)
    assert stage.tried == ['T2', 'T3', '1', '2', '3'] and stage.said == []


def test_bad_link_then_the_torrents(stage):
    stage.good = ['torrents']
    assert player.report_bad({}, {'play_url': 'x'}, LINKS[0]['path'], LINKS, TORRENTS, 60)
    assert stage.tried == ['2', '3', 'T1', 'T2', 'T3'] and stage.said == []


def test_nothing_starts_and_it_is_said_once(stage):
    assert player.report_bad({}, {'play_url': 'x'}, LINKS[0]['path'], LINKS, TORRENTS, 60) is False
    assert len(stage.said) == 1 and not stage.said[0].get('cancelled')


@pytest.mark.parametrize('info, tried', [({'play_url': 'x'}, ['2', '3']),
                                         ({'play_url': 'x', 'torrent': TORRENTS[0]}, ['T1', 'T2', 'T3'])])
def test_back_stops_there(stage, info, tried):
    stage.cancelled = True
    assert player.report_bad({}, info, LINKS[0]['path'], LINKS, TORRENTS, 60) is False
    assert stage.tried == tried and stage.said == [{'cancelled': True}]


@pytest.mark.parametrize('good, tried, said', [(['torrents'], ['T2', 'T1', 'T3'], 0),
                                               (['liens'], ['T2', 'T1', 'T3', '1', '2', '3'], 0),
                                               ([], ['T2', 'T1', 'T3', '1', '2', '3'], 1)])
def test_a_torrent_chosen_by_hand_does_not_start(stage, monkeypatch, good, tried, said):
    stage.good = good
    info = {'play_url': 'plugin://x/?a=play', 'key': 'k'}
    monkeypatch.setattr(player, '_playing_info', lambda: info)
    monkeypatch.setattr(player, '_playing_context', lambda i: (None, {}, 'autre', LINKS, TORRENTS))
    monkeypatch.setattr(player, 'source_choices', lambda r, t, c: [('x', 'torrent', TORRENTS[1])])
    monkeypatch.setattr(player, '_position_now', lambda: 100)
    monkeypatch.setattr(player.voices, 'follow_link', lambda *a: None)
    monkeypatch.setattr(player, 'T', lambda n: 'T%d %%s' % n)
    monkeypatch.setattr(player.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(select=lambda *a, **k: 0), raising=False)
    player.change_source()
    assert stage.tried == tried and len(stage.said) == said


def test_a_torrent_that_just_failed_is_not_tried_again(monkeypatch):
    monkeypatch.setattr(player, '_LAUNCH', {'id': 'x', 'held': 0.0})
    assert player._untried(TORRENTS) == TORRENTS and player._untried(None) == []
    player._LAUNCH.setdefault('dead', set()).add(player.source_id(TORRENTS[0]))
    assert player._untried(TORRENTS) == TORRENTS[1:]
    monkeypatch.setattr(kodi, 'HOME', types.SimpleNamespace(getProperty=lambda k: '', setProperty=lambda k, v: None,
                                                            clearProperty=lambda k: None), raising=False)
    player.new_launch()                                       # un autre lancement : tout peut être réessayé
    assert player._untried(TORRENTS) == TORRENTS


@pytest.mark.parametrize('props, result', [
    ({}, False), ({'raketa.loading.title': 'Dune'}, True), ({player.CLICK: '1'}, True)])
def test_a_quality_change_leaves_a_title_being_launched_alone(monkeypatch, props, result):
    token, state = 't', dict(props)
    state[player.JOB_INFO % token] = json.dumps({'info': {'key': 'k'}})
    monkeypatch.setattr(kodi, 'HOME', types.SimpleNamespace(
        getProperty=lambda k: state.get(k, ''), setProperty=state.__setitem__,
        clearProperty=lambda k: state.pop(k, None)), raising=False)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    changed = []
    monkeypatch.setattr(player, 'switch_quality', lambda info, do: changed.append(do) or True)
    monkeypatch.setattr(player, 'new_launch', lambda *a: changed.append('launch'))
    monkeypatch.setattr(player, '_LAUNCH', {'id': '', 'held': 0.0})
    assert player.launching() is result
    player.run_job('down', token)
    assert changed == ([] if result else ['launch', 'down'])
    assert state[player.JOB_RESULT % token] == ('2' if result else '1')


@pytest.mark.parametrize('status, headers, single', [
    (429, {'Content-Type': 'text/html'}, True), (503, {'Content-Type': 'text/html; charset=utf-8'}, True),
    (509, {}, True), (503, {'Content-Type': 'text/html', 'cf-mitigated': 'challenge'}, None),
    (200, {'Content-Type': 'text/html'}, None), (206, {'Content-Type': 'video/mp4'}, False),
    (403, {'Content-Type': 'text/html'}, None)])
def test_a_refused_second_connection_is_recognised_with_its_html_page(status, headers, single):
    class Host(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header('Content-Length', '2')
            self.end_headers()
            self.wfile.write(b'ab')

        def log_message(self, *args):
            pass
    server = http.server.HTTPServer(('127.0.0.1', 0), Host)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert relay.only_one('http://127.0.0.1:%d/a.mp4' % server.server_port) is single
    finally:
        server.shutdown()
        server.server_close()
