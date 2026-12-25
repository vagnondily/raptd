# -*- coding: utf-8 -*-
"""Une seule question « Reprendre ? » (2.18.5). Kodi garde son propre point de reprise pour les
adresses de Raketa Flow et posait sa question (« Reprendre depuis 00:46:17 / Lire depuis le début »)
avant celle de Raketa Flow. Et les tests de chaînes attendent pendant qu'un film démarre.
python3 -m pytest tests"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_elementum  # noqa: E402  (modules xbmc* factices)

import xbmc  # noqa: E402

from raketa import iptvkodi, kodi, player, router  # noqa: E402

FAKES = test_elementum
HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.join(HERE, '..', 'skin.raketaflow', '1080i')
GEN = os.path.join(HERE, '..', 'tools', 'gen_sections.py')
URL = 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=597&t=Titanic&y=1997'


class _Store(object):
    def resume_point(self, key):
        return {'movie:tmdb597:1997': 2776}.get(key, 0)

    def get(self, key):
        return {'position': 2776, 'total': 11640}


def _gui(monkeypatch, videos=True, resumable=True, path=URL, action=1):
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda c: videos and resumable, raising=False)
    monkeypatch.setattr(xbmc, 'getInfoLabel', lambda label: path, raising=False)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: {'value': action})


def test_kodi_said_resume_so_raketa_does_not_ask(monkeypatch):
    _gui(monkeypatch)
    argv = ['plugin://plugin.video.raketaflow/', '12', '?a=play&k=movie&id=597&t=Titanic&y=1997', 'resume:true']
    assert player.kodi_answer(argv, 12) == 'resume'


def test_play_from_beginning_in_kodis_question_is_heard(monkeypatch):
    argv = ['plugin://plugin.video.raketaflow/', '12', '?a=play&k=movie&id=597&t=Titanic&y=1997', 'resume:false']
    _gui(monkeypatch)
    assert player.kodi_answer(argv, 12) == 'start'             # fenêtre Vidéos, titre que Kodi savait reprendre
    _gui(monkeypatch, action=5)
    assert player.kodi_answer(argv, 12) == 'start'             # Kodi réglé pour lire du début
    # Kodi n'a rien demandé : Raketa Flow pose sa question
    _gui(monkeypatch, videos=False)
    assert player.kodi_answer(argv, 12) is None
    _gui(monkeypatch, resumable=False)
    assert player.kodi_answer(argv, 12) is None
    _gui(monkeypatch, path=URL.replace('597', '598'))
    assert player.kodi_answer(argv, 12) is None
    _gui(monkeypatch, action=2)                                # « reprendre » sans question : resume:true
    assert player.kodi_answer(argv, 12) is None
    assert player.kodi_answer(argv[:3], 12) is None
    assert player.kodi_answer(argv, -1) is None                # RunPlugin : Kodi ne demande rien


def test_the_start_is_taken_from_kodis_answer_without_a_second_question(monkeypatch):
    monkeypatch.setattr(player, 'resume_store', lambda: _Store())
    asked = []
    monkeypatch.setattr(player, '_ask_resume', lambda *a: asked.append(a) or 'resume')
    monkeypatch.setattr(kodi, 'setting_int', lambda name, default=0: 1)
    key = 'movie:tmdb597:1997'
    assert player.start_position({}, key, {}, 'resume') == 2776
    assert player.start_position({}, key, {}, 'start') == 0
    assert asked == []
    assert player.start_position({'st': '0'}, key, {}, 'resume') == 0      # choisi sur la page du titre
    assert player.start_position({}, key, {}, None) == 2776                 # Raketa Flow demande
    assert len(asked) == 1


def test_the_router_hands_kodis_answer_to_the_player(monkeypatch):
    seen = []
    monkeypatch.setattr(player, 'kodi_answer', lambda argv, handle: 'start')
    monkeypatch.setattr(player, 'play_work', lambda handle, params, flag, manual=False: seen.append(flag))
    router.run(['plugin://plugin.video.raketaflow/', '12', '?a=play&k=movie&id=597&t=Titanic', 'resume:false'])
    assert seen == ['start']


def test_the_skin_never_makes_kodi_wait_for_raketa():
    """PlayMedia d'un titre de Raketa Flow : Kodi attend la réponse ; Retour le fige jusqu'à 5 s, et un
    autre clic pendant ce temps le fige pour de bon. Celui des autres extensions garde « noresume »."""
    found = 0
    for path in glob.glob(os.path.join(SKIN, '*.xml')) + [GEN]:
        text = open(path, encoding='utf-8').read()
        for call in re.findall(r'PlayMedia\((.*?)\)</onclick>', text):
            found += 1
            assert call.endswith(',noresume'), (os.path.basename(path), call)
        for line in text.splitlines():
            if 'PlayMedia(' in line and '<onclick' in line:
                assert '!String.StartsWith(ListItem.FolderPath,plugin://plugin.video.raketaflow/)' in line
    assert found == 1


def test_raketa_titles_in_rows_are_played_without_kodis_question():
    rows = open(os.path.join(SKIN, 'Includes_Sections.xml'), encoding='utf-8').read()
    lines = [line for line in rows.splitlines() if 'content="RaketaLaunch"' in line]
    assert len(lines) >= 10
    for line in lines:
        assert 'String.StartsWith(ListItem.FolderPath,plugin://plugin.video.raketaflow/)' in line
        assert 'ListItem.Property(IsPlayable),true' in line and '!ListItem.IsFolder' in line


def test_channel_tests_wait_while_a_video_is_searched_or_opened(monkeypatch):
    monkeypatch.setattr(iptvkodi, '_STARTING', {'since': 0})
    logs = []
    monkeypatch.setattr(kodi, 'log', lambda message, *a: logs.append(message))
    props = {}
    monkeypatch.setattr(kodi.HOME, 'getProperty', lambda name: props.get(name, ''), raising=False)
    busy = [False]
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda cond: busy[0], raising=False)
    assert iptvkodi._video_starting(clock=lambda: 100) is False
    props['raketa.loading.title'] = 'Titanic'                  # écran de recherche des liens
    assert iptvkodi._video_starting(clock=lambda: 100) is True
    props.clear()
    busy[0] = True                                             # « Chargement… » de Kodi
    assert iptvkodi._video_starting(clock=lambda: 110) is True
    busy[0] = False
    assert iptvkodi._video_starting(clock=lambda: 130) is False
    assert len(logs) == 2 and '30 s' in logs[1]                # une ligne au début, une à la reprise


def test_the_scan_pause_includes_a_video_starting():
    source = open(iptvkodi.__file__, encoding='utf-8').read()
    assert 'should_pause=lambda: (screen.background and (kodi.playing() or _video_starting()))' in source


def test_downloads_play_keeps_raketas_resume_question(monkeypatch):
    """Téléchargements › Lire : lancé ici même (Kodi n'attend rien), Raketa Flow pose sa question."""
    monkeypatch.setattr(player, 'resume_store', lambda: _Store())
    asked = []
    monkeypatch.setattr(player, '_ask_resume', lambda *a: asked.append(a) or 'resume')
    monkeypatch.setattr(kodi, 'setting_int', lambda name, default=0: 1)
    key = 'movie:tmdb597:1997'
    assert player.start_position({'st': 'ask'}, key, {}, 'start') == 2776
    assert len(asked) == 1
    from raketa import downloads
    played = []
    monkeypatch.setattr(downloads, 'store', lambda: {'k': {'title': 'Titanic', 'state': downloads.DONE,
                                                           'play_url': URL}})
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', lambda: type('D', (), {
        'contextmenu': lambda self, labels: 0})(), raising=False)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a: True)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'play_url', lambda url: played.append(url))
    downloads.manage('k')
    assert played == [URL]
