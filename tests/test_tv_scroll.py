# -*- coding: utf-8 -*-
"""Tests 2.11.2 (sans Kodi) : la liste des chaînes ne repart plus en haut pendant qu'on la parcourt,
un seul bouton favori dans le menu d'une chaîne, rangée « Continuer » jamais rechargée sous la
télécommande.  python3 -m pytest tests"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices, xbmc.Player dérivable)
del test_elementum
from raketa import ctxmenu, iptvkodi, kodi, player, tvfav, tvtools  # noqa: E402
from test_tv_update import TODAY, _Box, _Home  # noqa: E402

LIB = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')
ADD, REMOVE, OURS = 'Ajouter aux favoris', 'Retirer des favoris', 'Favori TV (ajouter / retirer)'


# --- Un seul bouton favori ----------------------------------------------------------------------

def test_channel_menu_keeps_only_the_tv_favourite_button():
    buttons = [(1001, 'Changer de chaîne'), (1002, ADD), (1003, 'Gérer…'), (1004, OURS)]
    assert ctxmenu.plan(buttons, OURS, {ADD, REMOVE}) == ([1002], 1004)
    buttons[1] = (1002, REMOVE)                       # déjà dans les favoris de Kodi
    assert ctxmenu.plan(buttons, OURS, {ADD, REMOVE}) == ([1002], 1004)


def test_live_channel_menu_drops_kodi_entries_meant_for_videos():
    # Rangée « Chaînes TV » de l'accueil : Kodi y propose des entrées de vidéo sans objet en direct
    useless = {'Lire ensuite', "Placer en file d'attente", 'Marquer comme vu', 'Lire à partir de cet épisode'}
    buttons = [(1001, 'Lire'), (1002, 'Lire ensuite'), (1003, "Placer en file d'attente"),
               (1004, 'Informations'), (1005, 'Marquer comme vu'), (1006, 'Lire à partir de cet épisode'),
               (1007, OURS)]
    assert ctxmenu.plan(buttons, OURS, useless | {ADD, REMOVE}) == ([1002, 1003, 1005, 1006], 1007)
    assert len(ctxmenu.KODI_HIDDEN) == 7 and 208 not in ctxmenu.KODI_HIDDEN     # « Lire » reste


def test_menus_without_our_button_are_left_alone():
    # Film, épisode, dossier : le favori de Kodi y reste (ce n'est pas une chaîne)
    buttons = [(1001, 'Lire'), (1002, ADD), (1003, 'Informations')]
    assert ctxmenu.plan(buttons, OURS, {ADD, REMOVE}) == ([], None)


def test_focus_moves_off_the_hidden_button():
    buttons = [(1001, ADD), (1002, 'Gérer…'), (1003, OURS)]
    assert ctxmenu.next_focus(buttons, [1001], 1001) == 1002
    assert ctxmenu.next_focus([(1001, 'Gérer…'), (1002, OURS), (1003, ADD)], [1003], 1003) == 1002
    assert ctxmenu.next_focus(buttons, [1001], 1002) is None        # le bouton choisi reste


def test_menu_is_tidied_once_per_opening_and_waits_for_its_buttons(monkeypatch):
    # Le menu est ouvert 5 tours, fermé 2, rouvert 3 ; ses boutons n'existent qu'au 2e tour.
    states = [True] * 5 + [False] * 2 + [True] * 3
    calls, ready = [], iter([False, True, True])

    def tidy():
        calls.append(len(calls))
        return next(ready)
    monkeypatch.setattr(ctxmenu, 'tidy', tidy)

    def cond(expr):
        if expr == ctxmenu.CHANNEL_PAGES:
            return True                   # on est sur une page TV
        return states.pop(0) if states else False
    monkeypatch.setattr(sys.modules['xbmc'], 'getCondVisibility', cond, raising=False)
    turns = iter(range(len(states)))
    ctxmenu.watch(lambda: next(turns, None) is None, clock=lambda: 0.0, sleep=lambda s: None)
    assert len(calls) == 3            # 1re ouverture : un essai sans boutons puis un vrai ; 2e : un


def test_menu_watcher_rests_away_from_channel_pages(monkeypatch):
    # Pendant une vidéo ou dans les réglages : une seule question par tour, et des tours lents.
    asked, slept = [], []

    def cond(expr):
        asked.append(expr)
        return False
    monkeypatch.setattr(sys.modules['xbmc'], 'getCondVisibility', cond, raising=False)
    monkeypatch.setattr(ctxmenu, 'tidy', lambda: (_ for _ in ()).throw(AssertionError('pas de menu')))
    turns = iter(range(20))
    ctxmenu.watch(lambda: next(turns, None) is None, clock=lambda: 0.0, sleep=slept.append)
    assert asked == [ctxmenu.CHANNEL_PAGES] * 20
    assert slept == [ctxmenu.IDLE] * 20 and ctxmenu.IDLE >= 0.5


class _Button(object):
    def __init__(self, label, menu):
        self.label, self.menu, self.visible = label, menu, True

    def _alive(self):
        _event(self.menu)
        assert not self.menu['freed'], 'bouton touché après la fermeture du menu'

    def getLabel(self):
        self._alive()
        return self.label

    def setVisible(self, value):
        self._alive()
        self.visible = value

    def setLabel(self, value):
        self._alive()
        self.label = value


def _event(menu):
    """Une étape de plus. Le menu commence à se fermer à l'étape close_after ; comme dans Kodi, ses
    boutons ne sont libérés que deux étapes plus tard (fin du fondu de fermeture)."""
    menu['step'] += 1
    start = menu['close_after']
    if start is not None and menu['step'] > start:
        menu['open'] = False
        menu['freed'] = menu['step'] > start + 2


def _menu(monkeypatch, labels, close_after=None):
    """Menu factice : close_after = nombre d'étapes avant que le menu commence à se fermer."""
    menu = {'open': True, 'freed': False, 'step': 0, 'close_after': close_after}
    buttons = dict((1001 + i, _Button(label, menu)) for i, label in enumerate(labels))

    class _Window(object):
        def __init__(self, window_id):
            pass

        def getControl(self, control_id):
            _event(menu)
            assert not menu['freed'], 'bouton cherché après la fermeture du menu'
            if control_id not in buttons:
                raise RuntimeError('no control')
            return buttons[control_id]

        def setFocusId(self, control_id):
            menu['focus'] = control_id

    def is_open():
        _event(menu)
        return menu['open']
    useless = {14076: ADD, 14077: REMOVE, 10008: 'Lire ensuite', 13347: 'Placer en file d\'attente'}
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Window', _Window, raising=False)
    monkeypatch.setattr(sys.modules['xbmc'], 'getLocalizedString', lambda n: useless.get(n, ''), raising=False)
    monkeypatch.setattr(sys.modules['xbmc'], 'getInfoLabel', lambda key: '1002', raising=False)
    monkeypatch.setattr(ctxmenu, 'is_favourite', lambda: False)
    names = {32462: OURS, 33239: 'Ajouter aux favoris TV', 33240: 'Retirer des favoris TV'}
    monkeypatch.setattr(kodi, 'T', lambda number: names.get(number, str(number)))
    return buttons, is_open


LABELS = ['Lire', ADD, 'Lire ensuite', 'Placer en file d\'attente', 'Gérer…', OURS]


def test_tidy_hides_kodi_favourite_and_names_ours(monkeypatch):
    buttons, is_open = _menu(monkeypatch, LABELS)
    assert ctxmenu.tidy(is_open) is True
    assert [b.visible for _, b in sorted(buttons.items())] == [True, False, False, False, True, True]
    assert buttons[1006].label == 'Ajouter aux favoris TV'


def test_tidy_never_touches_a_button_once_the_menu_closes(monkeypatch):
    # OK ou Retour tout de suite après l'appui long : Kodi libère les boutons à la fin du fondu.
    for close_after in range(0, 40):
        buttons, is_open = _menu(monkeypatch, LABELS, close_after)
        assert ctxmenu.tidy(is_open) is True          # jamais d'accès à un bouton libéré


def test_kodi_favourite_button_is_hidden_on_our_own_channel_lists():
    # Rangée « Chaînes TV » et recherche de chaînes : Kodi n'ajoute pas son bouton (propriété lue
    # par Kodi), et notre « Favori TV » y apparaît (le nom de la chaîne est posé sur l'élément).
    for name in ('router.py', 'tvtools.py'):
        text = open(os.path.join(LIB, name), encoding='utf-8').read()
        for found in re.finditer(r'item\.setProperty\(tvfav\.NAME_PROPERTY.*\n(.*)\n', text):
            assert 'ctxmenu.HIDE_PROPERTY' in found.group(1), name
    assert ctxmenu.HIDE_PROPERTY == 'hide_add_remove_favourite'
    addon = open(os.path.join(LIB, '..', '..', '..', 'addon.xml'), encoding='utf-8').read()
    assert '!String.IsEmpty(ListItem.Property(raketa.channel))' in addon


# --- La TV n'est jamais relue sur une page TV ----------------------------------------------------

def _tv(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.m3u.write_text('#EXTM3U\n#EXTINF:-1,TVM\nhttp://gh/tvm\n', encoding='utf-8')
    return box


def test_favourites_reread_only_once_the_tv_pages_are_left(tmp_path, monkeypatch):
    box = _tv(tmp_path, monkeypatch)
    tvfav.reload_soon('favoris', 0)
    for page in ('Window.IsActive(TVChannels)', 'Window.IsActive(TVGuide)', 'Player.HasMedia'):
        box.conditions = {page}
        assert tvfav.reload_if_due() is False          # on parcourt les chaînes : on n'y touche pas
    assert box.configured == []
    box.conditions = set()                             # retour à l'accueil
    assert tvfav.reload_if_due() is True
    assert len(box.configured) == 1 and tvfav.RELOAD_PROPERTY not in box.home.props
    assert tvfav.reload_if_due() is False


def test_a_burst_of_favourites_rereads_the_tv_once_after_the_last_click(tmp_path, monkeypatch):
    box = _tv(tmp_path, monkeypatch)
    tvfav.reload_soon('favoris', tvfav.RELOAD_DELAY)
    assert tvfav.reload_if_due(in_use=False) is False   # encore des clics possibles
    box.home.props[tvfav.RELOAD_PROPERTY] = str(time.time() - 1)
    assert tvfav.reload_if_due(in_use=False) is True


def test_my_channels_changed_on_the_tv_page_wait_for_leaving_it(tmp_path, monkeypatch):
    box = _tv(tmp_path, monkeypatch)
    monkeypatch.setattr(tvtools, 'publish', lambda: 12)
    shown = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: shown.append((text, k.get('heading'))))
    monkeypatch.setattr(kodi, 'T', lambda number: {33199: 'La TV a %d chaînes', 33241: 'En quittant la TV'}
                        .get(number, '<%d>' % number))
    box.conditions = {'Window.IsActive(TVChannels)'}
    assert tvtools.apply_now() == 12
    assert shown == [('La TV a 12 chaînes', 'En quittant la TV')]
    assert tvfav.reload_if_due() is False and box.configured == []
    box.conditions = set()
    box.home.props[tvfav.RELOAD_PROPERTY] = str(time.time() - 1)    # les 2 s sont passées
    assert tvfav.reload_if_due() is True


def test_update_asked_while_on_the_tv_page_is_applied_when_leaving_it(tmp_path, monkeypatch):
    box = _Box(tmp_path, monkeypatch)
    box.scanned()
    box.publish_github(1000, [('TVM', 'http://gh/tvm', 'MG', TODAY)])
    box.conditions = {'Window.IsActive(TVChannels)'}
    assert iptvkodi.quick_update(interactive=True) is True
    assert box.configured == [] and box.home.props[tvfav.RELOAD_PROPERTY]
    box.conditions = set()
    assert tvfav.reload_if_due() is True and len(box.configured) == 1


def test_favourite_from_kodi_tv_does_not_refresh_its_channel_list(monkeypatch):
    refreshed, shown = [], []
    xbmc = sys.modules['xbmc']
    monkeypatch.setattr(sys, 'listitem', type('Item', (), {'getLabel': lambda s: 'TVM',
                                                            'getArt': lambda s, k: ''})(), raising=False)
    monkeypatch.setattr(tvfav, 'favourites', lambda: type('F', (), {'toggle': lambda s, n, l: True})())
    monkeypatch.setattr(tvfav, 'apply_to_list', lambda: True)
    monkeypatch.setattr(tvfav, '_reload_home_row', lambda: None)
    monkeypatch.setattr(iptvkodi, 'tv_in_use', lambda: True)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: shown.append(k.get('heading')))
    monkeypatch.setattr(kodi, 'T', lambda number: {32460: 'Ajoutée : %s', 33241: 'En quittant la TV'}
                        .get(number, '<%d>' % number))
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda command: refreshed.append(command), raising=False)
    paths = {'Container.FolderPath': 'pvr://channels/tv/Toutes les chaînes@-1/'}
    monkeypatch.setattr(xbmc, 'getInfoLabel', lambda label: paths.get(label, ''), raising=False)
    tvfav.toggle_from_context()
    assert refreshed == [] and shown == ['En quittant la TV']
    paths['Container.FolderPath'] = 'plugin://plugin.video.raketaflow/?a=tv_search&q=tvm'
    tvfav.toggle_from_context()
    assert refreshed == ['Container.Refresh']          # nos listes, elles, montrent l'étoile


# --- Rangée « Continuer » ------------------------------------------------------------------------

def test_continue_row_never_reloads_under_the_remote(monkeypatch):
    home = _Home()
    monkeypatch.setattr(player.kodi, 'HOME', home)
    browsing = [True]
    monkeypatch.setattr(player.kodi, 'browsing_rows', lambda: browsing[0])
    monkeypatch.setattr(player, 'publish_continue_flag', lambda *a: None)
    assert player.bump_continue_row(defer_if_browsing=True) is False
    assert 'raketa.rev' not in home.props and home.props[player.CONTINUE_PENDING]
    assert player.flush_continue_bump() is False               # toujours dans la rangée
    browsing[0] = False
    assert player.flush_continue_bump() is True and home.props['raketa.rev']
    assert player.CONTINUE_PENDING not in home.props
    assert player.flush_continue_bump() is False
    browsing[0] = True
    assert player.bump_continue_row() is True                  # fin d'une vidéo : tout de suite
