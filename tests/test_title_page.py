# -*- coding: utf-8 -*-
"""Tests 2.16.0 (sans Kodi) : page d'un titre (appui long › Informations).
Film : toute sa saga ; série : saisons puis épisodes ; tous : « Tu pourrais aimer ».
python3 -m pytest tests"""
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
from raketa import discover, recommend, router  # noqa: E402

SKIN = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')


def _capture(monkeypatch):
    shown = {}
    monkeypatch.setattr(router, '_add', lambda handle, entries, more=False: shown.setdefault('items', list(entries)))
    monkeypatch.setattr(router, '_end', lambda handle, content, widget, succeeded=True: shown.setdefault('end', content))
    return shown


def test_a_movie_page_lists_its_whole_saga(monkeypatch):
    shown = _capture(monkeypatch)
    monkeypatch.setattr(discover, 'saga_of', lambda tmdb: {'id': 9, 'name': 'Dune'})
    monkeypatch.setattr(discover, 'saga_entries', lambda sid: [{'title': 'Dune'}, {'title': 'Dune 2'}])
    router.list_info_saga(1, '438631', 'movie')
    assert [e['title'] for e in shown['items']] == ['Dune', 'Dune 2']
    assert shown['end'] == 'videos'               # la liste se termine toujours (sinon Kodi attend)


def test_a_film_alone_is_not_a_saga(monkeypatch):
    shown = _capture(monkeypatch)
    monkeypatch.setattr(discover, 'saga_of', lambda tmdb: {'id': 9})
    monkeypatch.setattr(discover, 'saga_entries', lambda sid: [{'title': 'Seul'}])
    router.list_info_saga(1, '12', 'movie')
    assert shown['items'] == [] and shown['end'] == 'videos'


def test_a_show_never_asks_tmdb_for_a_movie_saga(monkeypatch):
    # Le numéro TMDB d'une série n'est pas celui d'un film : le demander donnerait la saga d'un autre titre.
    shown = _capture(monkeypatch)
    asked = []
    monkeypatch.setattr(discover, 'saga_of', lambda tmdb: asked.append(tmdb) or {'id': 1})
    for kind in ('tvshow', 'season', 'episode'):
        router.list_info_saga(1, '2010', kind)
    router.list_info_saga(1, 'abc', 'movie')      # pas un numéro TMDB
    assert asked == [] and shown['items'] == []


def test_suggestions_follow_the_kind_of_title(monkeypatch):
    seen = []
    monkeypatch.setattr(router, '_add', lambda handle, entries, more=False: None)
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    monkeypatch.setattr(recommend, 'similar', lambda info, limit=10: seen.append((info['kind'], info['tmdb'], limit)) or [])
    for kind in ('tvshow', 'season', 'episode', 'movie', ''):
        router.list_info_similar(1, kind, '7')
    router.list_info_similar(1, 'movie', '')       # sans numéro : rien à demander
    assert seen == [('show', '7', 20)] * 3 + [('movie', '7', 20)] * 2


def test_the_router_knows_both_title_page_actions(monkeypatch):
    called = []
    monkeypatch.setattr(router, 'list_info_saga', lambda h, i, k='movie': called.append(('saga', i, k)))
    monkeypatch.setattr(router, 'list_info_similar', lambda h, k, i: called.append(('similar', k, i)))
    router.run(['plugin://plugin.video.raketaflow/', '5', '?a=info_saga&k=tvshow&id=3'])
    router.run(['plugin://plugin.video.raketaflow/', '6', '?a=info_similar&k=movie&id=4'])
    assert called == [('saga', '3', 'tvshow'), ('similar', 'movie', '4')]


def _dialog():
    return ET.parse(os.path.join(SKIN, 'DialogVideoInfo.xml')).getroot()


def test_hidden_rows_never_load_a_play_address():
    # Kodi charge le contenu d'une rangée même cachée : l'adresse « a=play » d'un film lancerait une lecture.
    includes = open(os.path.join(SKIN, 'Includes.xml'), encoding='utf-8').read()
    for name in ('InfoSeasonsPath', 'InfoEpisodesPath'):
        block = re.search(r'<variable name="%s">(.*?)</variable>' % name, includes, re.S).group(1)
        assert 'String.Contains' in block and 'a=play' in block
    contents = {c.get('id'): c.findtext('content') for c in _dialog().iter('control') if c.get('type') == 'list'}
    assert contents['5010'] == '$VAR[InfoSeasonsPath]' and contents['5020'] == '$VAR[InfoEpisodesPath]'
    assert 'a=info_saga' in contents['5030'] and 'k=$INFO[ListItem.DBType]' in contents['5030']
    assert 'a=info_similar' in contents['5040']


def test_rows_chain_up_and_down_and_close_the_page_on_click():
    controls = {c.get('id'): c for c in _dialog().iter('control') if c.get('id')}
    assert controls['100'].findtext('ondown') == '5010'
    chain = {'5010': ('100', '5020'), '5020': ('5010', '5030'), '5030': ('5020', '5040'), '5040': ('5030', None)}
    for lid, (up, down) in chain.items():
        assert controls[lid].findtext('onup') == up
        assert controls[lid].findtext('ondown') == down
    for lid in ('5020', '5030', '5040'):
        clicks = [c.text for c in controls[lid].findall('onclick')]
        assert clicks[0] == 'Dialog.Close(movieinformation)'      # sinon la page reste sur la vidéo
        assert any(c.startswith('PlayMedia(') for c in clicks) and any(c.startswith('ActivateWindow(Videos,') for c in clicks)


def test_focus_frames_only_on_the_row_that_has_focus():
    text = open(os.path.join(SKIN, 'DialogVideoInfo.xml'), encoding='utf-8').read()
    assert 'name="focused" value="true"' not in text
    for lid in ('5020', '5030', '5040'):
        assert 'name="focused" value="Control.HasFocus(%s)"' % lid in text


def test_episodes_row_is_shown_as_soon_as_there_are_seasons():
    # Kodi ne charge jamais une rangée cachée : attendre des épisodes pour l'afficher la laisserait vide.
    group = [c for c in _dialog().iter('control') if c.get('id') == '62'][0]
    visible = group.findtext('visible')
    assert 'Container(5010).NumItems' in visible and 'Container(5020)' not in visible

