# -*- coding: utf-8 -*-
"""Défauts trouvés par la relecture de la 2.25.0."""
import errno
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_french_and_rows_222 import home, settings  # noqa: E402,F401

from raketa import cardmenu, direct, kodi, listing, lists, newepisodes, player, vstream  # noqa: E402


def _full(*args, **kwargs):
    raise OSError(errno.ENOSPC, 'No space left on device')


@pytest.fixture
def told(monkeypatch):
    said = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(kodi, 'T', lambda number: 'T%s' % number)
    monkeypatch.setattr(listing, 'box_full', lambda error: said.append('pleine'))
    return said


def test_play_all_starts_on_a_full_box(home, told, monkeypatch):
    class Lists(object):
        replace = staticmethod(_full)

        def items(self, name):
            return [{'title': 'A'}, {'title': 'B'}]

    played = []
    monkeypatch.setattr(lists, 'lists', Lists)
    monkeypatch.setattr(lists, 'next_url', lambda entry: 'plugin://plugin.video.raketaflow/?a=play&t=' + entry['title'])
    monkeypatch.setattr(lists, 'play_key', lambda url: url)
    monkeypatch.setattr(player, 'play_url', played.append)
    lists.play_all('Ma liste')
    assert played == ['plugin://plugin.video.raketaflow/?a=play&t=A'] and told == ['pleine']


@pytest.mark.parametrize('undo', ['1', '0'])
def test_seen_is_only_said_when_it_is_noted(home, told, monkeypatch, undo):
    class Store(object):
        mark_seen = forget_watching = staticmethod(_full)

    monkeypatch.setattr(player, 'resume_store', Store)
    monkeypatch.setattr(player, 'bump_continue_row', lambda: told.append('rangées'))
    cardmenu.mark_seen({'a': 'seen', 'k': 'movie', 'id': '7', 't': 'Film', 'y': '2020', 'v': undo})
    assert told == ['pleine']


def test_new_episodes_row_shown_on_a_full_box(home, monkeypatch):
    monkeypatch.setattr(newepisodes, 'update', _full)
    monkeypatch.setattr(newepisodes, 'show', lambda force=False: 'montrée')
    assert newepisodes.publish() == 'montrée'


@pytest.mark.parametrize('site_url, cat, asked', [
    ('users/x/lists/y/items', '1', 'users/x/lists/y/items/movie'), ('users/x/lists/y/items', '2', 'users/x/lists/y/items/show'),
    ('users/x/lists/y/items/movie', '1', 'users/x/lists/y/items/movie'), ('movies/trending', '1', 'movies/trending'),
    ('users/x/lists/y/items', '', 'users/x/lists/y/items')])
def test_a_mixed_trakt_list_is_split_as_vstream_does(monkeypatch, site_url, cat, asked):
    seen = []

    def answer(conf, address, page):
        seen.append(address)
        return [], {}

    class Conf(object):
        trakt_key = api_key = 'x'

    monkeypatch.setattr(direct, '_trakt_get', answer)
    direct._read_trakt(dict(site='cTrakt', function='getTrakt', siteUrl=site_url, sCat=cat), Conf())
    assert seen == [asked] and vstream.url(site='cTrakt')
