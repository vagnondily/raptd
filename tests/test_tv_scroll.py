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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')
ADD, REMOVE, OURS = 'Ajouter aux favoris', 'Retirer des favoris', 'Favori TV (ajouter / retirer)'


# --- Un seul bouton favori ----------------------------------------------------------------------

SKIN = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')


def _skin(name):
    with open(os.path.join(SKIN, name), encoding='utf-8') as handle:
        return handle.read()


def _shown(labels, ours=OURS):
    """Lignes que le skin montre pour un menu de Kodi (libellés dans l'ordre), d'après ses conditions."""
    text = _skin('Includes_CardMenu.xml')
    names = {14076: ADD, 14077: REMOVE, 10008: 'Lire ensuite', 13347: "Placer en file d'attente",
             13412: 'Lire à partir de cet épisode', 16103: 'Marquer comme vu', 16104: 'Marquer comme non vu'}
    label = dict((1001 + i, text_) for i, text_ in enumerate(labels))
    if ours not in labels:
        return None                       # pas une chaîne : la liste de Kodi, telle quelle
    rows = re.findall(r'<include content="ChannelMenuRow">.*?name="button" value="(\d+)".*?name="shown" value="([^"]*)"',
                      text, re.S)
    assert len(rows) == ctxmenu.MAX_BUTTONS
    out = []
    for button, shown in rows:
        value = label.get(int(button), '')
        parts = shown.split(' + ')
        assert parts[0] == '!String.IsEmpty(Control.GetLabel(%s))' % button
        hidden = [names[int(re.search(r'LOCALIZE\[(\d+)\]', part).group(1))] for part in parts[1:]]
        assert all('Control.GetLabel(%s)' % button in part for part in parts)
        if value and value not in hidden:
            out.append(value)
    return out


def test_channel_menu_keeps_only_the_tv_favourite_button():
    assert _shown(['Changer de chaîne', ADD, 'Gérer…', OURS]) == ['Changer de chaîne', 'Gérer…', OURS]
    assert _shown(['Changer de chaîne', REMOVE, 'Gérer…', OURS]) == ['Changer de chaîne', 'Gérer…', OURS]


def test_live_channel_menu_drops_kodi_entries_meant_for_videos():
    # Rangée « Chaînes TV » de l'accueil : Kodi y propose des entrées de vidéo sans objet en direct
    assert _shown(['Lire', 'Lire ensuite', "Placer en file d'attente", 'Informations', 'Marquer comme vu',
                   'Lire à partir de cet épisode', OURS]) == ['Lire', 'Informations', OURS]
    assert len(ctxmenu.KODI_HIDDEN) == 7 and 208 not in ctxmenu.KODI_HIDDEN     # « Lire » reste


def test_menus_without_our_button_are_left_alone():
    # Film, épisode, dossier : le favori de Kodi y reste (ce n'est pas une chaîne)
    assert _shown(['Lire', ADD, 'Informations']) is None
    cards = _skin('Includes_CardMenu.xml')
    expression = re.search(r'<expression name="RaketaChannelMenu">(.*?)</expression>', cards).group(1)
    # Service pas encore lancé : la propriété est vide, et un bouton sans texte ne doit pas lui ressembler.
    assert expression.startswith('!String.IsEmpty(Window(Home).Property(raketa.tvfav.ours)) + [')
    assert expression.count('String.IsEqual(') == 2 * ctxmenu.MAX_BUTTONS       # le nom français et le nom anglais
    menu = _skin('DialogContextMenu.xml')
    assert '<onload condition="$EXP[RaketaChannelMenu]">SetFocus(9800)</onload>' in menu
    # … puis sa première ligne : la liste gardait celle choisie la fois d'avant (« Favori » à la place de « Changer »).
    assert menu.index('SetFocus(9800)</onload>') < menu.index('SetFocus(9801)</onload>')
    assert '<visible>String.IsEmpty(Window(10106).Property(card))</visible>' in menu       # la liste de Kodi
    assert menu.count('SetProperty(card,1,10106)') == 2 and '<onunload>ClearProperty(card,10106)</onunload>' in menu


def test_our_button_says_add_or_remove():
    text = _skin('Includes_CardMenu.xml')
    for button in (1001, 1020):
        found = re.search(r'<variable name="ChannelMenuText%d">(.*?)</variable>' % button, text, re.S).group(1)
        assert '$INFO[Window(Home).Property(raketa.tvfav.label)]' in found
        assert '<value>$INFO[Control.GetLabel(%d)]</value>' % button in found


def _watch(monkeypatch, states, page=True, label=lambda: 'Ajouter aux favoris TV'):
    home, told, slept = {}, [], []

    class _Properties(object):
        def setProperty(self, key, value):
            home[key] = value
            told.append((key, value))

        def clearProperty(self, key):
            home.pop(key, None)
            told.append((key, None))
    monkeypatch.setattr(kodi, 'HOME', _Properties())
    monkeypatch.setattr(kodi, 'T', lambda number: {32462: OURS}.get(number, str(number)))
    monkeypatch.setattr(ctxmenu, 'favourite_label', label)
    asked = []

    def cond(expr):
        asked.append(expr)
        if expr == ctxmenu.CHANNEL_PAGES:
            return page
        return states.pop(0) if states else False
    monkeypatch.setattr(sys.modules['xbmc'], 'getCondVisibility', cond, raising=False)
    turns = iter(range(len(states) or 20))
    ctxmenu.watch(lambda: next(turns, None) is None, sleep=slept.append)
    return home, told, asked, slept


def test_the_button_name_is_told_once_per_opening_and_forgotten_after(monkeypatch):
    calls = []

    def label():
        calls.append(1)
        return 'Ajouter aux favoris TV'
    home, told, _asked, _slept = _watch(monkeypatch, [True] * 5 + [False] * 2 + [True] * 3 + [False], label=label)
    assert len(calls) == 2                                       # un seul regard par ouverture
    assert home == dict(ctxmenu.OURS)                            # menu fermé : l'état de la chaîne est oublié
    assert told.count((ctxmenu.LABEL_PROPERTY, 'Ajouter aux favoris TV')) == 2


def test_an_unreadable_favourite_list_never_ends_the_watch(monkeypatch):
    def broken():
        raise OSError('illisible')
    monkeypatch.setattr(sys.modules['xbmc'], 'log', lambda *a: None, raising=False)
    home, _told, _asked, slept = _watch(monkeypatch, [True] * 4 + [False] * 2, label=broken)
    assert home == dict(ctxmenu.OURS) and len(slept) == 6


def test_the_menu_is_known_in_every_language_of_the_addon():
    """Kodi garde le nom d'avant quand on change de langue : le menu d'une chaîne n'était plus reconnu."""
    with open(os.path.join(ROOT, 'tools', 'i18n', 'plugin.tsv'), encoding='utf-8') as handle:
        line = next(line for line in handle if line.startswith('32462\t'))
    assert line.rstrip('\n').split('\t')[1:] == [text for _name, text in ctxmenu.OURS]


def test_menu_watcher_rests_away_from_channel_pages(monkeypatch):
    # Pendant une vidéo ou dans les réglages : une seule question par tour, et des tours lents.
    _home, _told, asked, slept = _watch(monkeypatch, [], page=False)
    assert asked == [ctxmenu.CHANNEL_PAGES] * 20
    assert slept == [ctxmenu.IDLE] * 20 and ctxmenu.IDLE >= 0.5


def test_python_never_touches_the_buttons_of_a_kodi_window():
    # 2.25.2 : le service lisait le texte des boutons du menu ; Kodi les détruit à la fermeture, et un
    # appui long suivi de Retour pouvait fermer Kodi net. Seules NOS fenêtres (windows.py) ont des boutons à nous.
    for name in sorted(os.listdir(LIB)):
        if name.endswith('.py') and name != 'windows.py':
            code = re.sub(r'(?s)""".*?"""|#[^\n]*', '', open(os.path.join(LIB, name), encoding='utf-8').read())
            assert 'getControl(' not in code, name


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
