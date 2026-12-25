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


def _nav(control, tag):
    return [(e.get('condition'), e.text) for e in control.findall(tag)]


def test_rows_chain_up_and_down_and_close_the_page_on_click():
    controls = {c.get('id'): c for c in _dialog().iter('control') if c.get('id')}
    # Boutons de lecture → saisons (série) ou saga (film) ou suggestions.
    downs = _nav(controls['100'], 'ondown')
    assert ('Control.IsVisible(61)', '5010') in downs
    # Descendre des boutons note que la page a été parcourue : le minuteur ne recale plus les colonnes.
    assert downs[0] == (None, 'SetProperty(raketa.infobrowsed,$INFO[ListItem.Property(raketa.q)],home)')
    # Série : saisons à gauche, épisodes à droite ; les deux remontent aux boutons, descendent à la
    # distribution (aux suggestions s'il n'y en a pas).
    def included(control):
        return [i.text for i in control.findall('include') if i.text]
    assert _nav(controls['5010'], 'onright') == [(None, '5020')]
    assert _nav(controls['5020'], 'onleft') == [(None, '5010')]
    for lid in ('5010', '5020'):
        assert _nav(controls[lid], 'onup') == [(None, '100')]
        assert included(controls[lid]) == ['InfoDownToCast']
    assert 'InfoDownToCast' in included(controls['5030'])
    assert ('$EXP[RaketaCastReady]', '5060') in _nav(controls['5040'], 'onup')
    assert ('![$EXP[RaketaCastReady]] + Control.IsVisible(61)', '5010') in _nav(controls['5040'], 'onup')
    assert _nav(controls['5060'], 'ondown') == [(None, '5040')] and 'InfoUpFromRows' in included(controls['5060'])
    # Un clic sur une saison ouvre ses épisodes ; un clic sur un épisode le lance, page fermée d'abord.
    assert [c.text for c in controls['5010'].findall('onclick')] == ['SetFocus(5020)']
    clicks = [c.text for c in controls['5020'].findall('onclick')]
    assert clicks[0] == 'Dialog.Close(movieinformation)' and clicks[1].startswith('ActivateWindow(Videos,')
    assert [i.get('content') for i in controls['5020'].findall('include') if i.get('content')] == ['RaketaLaunch']
    # Saga et suggestions : un clic ouvre la page du titre (ou le lance, au choix dans les réglages).
    for lid in ('5030', '5040'):
        assert [i.get('content') for i in controls[lid].findall('include') if i.get('content')] == ['InfoTitleClick']
    launch = ET.parse(os.path.join(SKIN, 'Includes.xml')).getroot().find(".//include[@name='RaketaLaunch']/definition")
    steps = [c.text for c in launch.findall('onclick')]
    # L'adresse est lue avant de fermer la page ; la fenêtre du clic vient en dernier (elle attend).
    assert steps[-3:] == ['RunPlugin($PARAM[run])', 'Dialog.Close(movieinformation)', 'ActivateWindow(1183)']
    assert steps[0] == 'SetProperty(raketa.click,1,home)'
    includes = open(os.path.join(SKIN, 'Includes.xml'), encoding='utf-8').read()
    block = re.search(r'<include name="InfoTitleClick">(.*?)</include>', includes, re.S).group(1)
    actions = re.findall(r'<onclick[^>]*>(.*?)</onclick>', block)
    assert actions[0] == 'Dialog.Close(movieinformation)'
    assert 'a=page&amp;$INFO[ListItem.Property(raketa.q)]' in actions[1]
    assert 'raketa_click_play' in block


def test_play_buttons_read_their_address_before_closing_the_page():
    # Une fois la page fermée, Kodi ne peut plus lire la liste 5005 : la lecture doit partir avant.
    controls = {c.get('id'): c for c in _dialog().iter('control') if c.get('id')}
    for bid, pos in (('21', 0), ('22', 1)):
        assert controls[bid].findall('onclick') == []
        launch = controls[bid].find('include')
        assert launch.get('content') == 'RaketaLaunch'
        params = {p.get('name'): p.get('value') for p in launch.findall('param')}
        assert params == {'run': '$ESCINFO[Container(5005).ListItemAbsolute(%d).FolderPath]' % pos, 'when': '$EXP[RaketaPageReady]'}
    # Page pas encore prête : OK n'est pas perdu, l'extension trouve quoi lancer.
    early = controls['21'].findall('include')[1]
    assert {p.get('name'): p.get('value') for p in early.findall('param')} == {
        'run': 'plugin://plugin.video.raketaflow/?a=page_play&$INFO[ListItem.Property(raketa.q)]',
        'when': '!$EXP[RaketaPageReady]'}
    # Chaque page s'ouvre sur Lecture / Continuer, jamais sur le bouton choisi la fois d'avant.
    group = controls['100'].find('defaultcontrol')
    assert group is not None and group.text == '21' and group.get('always') == 'true'


def test_focus_frames_only_on_the_row_that_has_focus():
    text = open(os.path.join(SKIN, 'DialogVideoInfo.xml'), encoding='utf-8').read()
    assert 'name="focused" value="true"' not in text
    for lid in ('5020', '5030', '5040'):
        assert 'name="focused" value="Control.HasFocus(%s)"' % lid in text


def test_episodes_row_is_shown_as_soon_as_there_are_seasons():
    # Kodi ne charge jamais une rangée cachée : attendre des épisodes pour l'afficher la laisserait vide.
    group = [c for c in _dialog().iter('control') if c.get('id') == '61'][0]
    visible = group.findtext('visible')
    assert 'Container(5010).NumItems' in visible and 'Container(5020)' not in visible

