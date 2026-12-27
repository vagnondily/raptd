# -*- coding: utf-8 -*-
"""2.25.4 : défauts trouvés dans le code qu'aucun test n'avait jamais fait tourner."""
import os
import re
import sys
import threading
import time
import types
import xml.etree.ElementTree as ElementTree

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings        # noqa: E402,F401

from raketa import (audiosync, debrid, epgslim, extensions, homerows, iptvkodi, iptvorg, kodi, lists,     # noqa: E402
                    partners, player, providers, router, setup, store, tvtools, updater)

FIXTURES = (home, settings)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')


# --- « À suivre » : une série se lance -----------------------------------------------------------------

@pytest.fixture
def queue(tmp_path, home, settings, monkeypatch):           # noqa: F811
    box = lists.Lists(str(tmp_path / 'lists.json'))
    monkeypatch.setattr(lists, 'lists', lambda: box)
    monkeypatch.setattr(lists, 'last_episode', lambda tmdb: None)
    monkeypatch.setattr(lists, '_focused_art', lambda: {'poster': 'p.jpg'})
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'T', lambda number: '%s %d' if number in (32429,) else '%s')
    return box


def test_a_series_put_in_the_queue_is_kept_as_a_video(queue):
    """Sa carte était un dossier dont l'adresse est une lecture : Kodi ouvrait une page vide."""
    lists.play_after({'k': 'show', 'id': '3003', 't': 'Dark'})
    entry = queue.queue()[0]
    assert 'a=play' in entry['url'] and entry['kind'] == 'show' and not entry['folder']


def test_play_all_keeps_series_as_videos(queue, monkeypatch):
    from raketa import player
    monkeypatch.setattr(player, 'play_url', lambda url: None)
    for number in (1, 2):
        queue.add('Soirée', lists.make_entry('show', 'Série %d' % number, 'plugin://x/?a=browse', number, folder=True))
    lists.play_all('Soirée')
    assert [e['folder'] for e in queue.queue()] == [False]


def _rows(monkeypatch, items, name):
    """Cartes données à Kodi par une liste : [(adresse, dossier, lisible)]."""
    out = []

    class Item(object):
        def __init__(self, *a, **k):
            self.props = {}

        def setProperty(self, key, value):
            self.props[key] = value

        def __getattr__(self, _):
            return lambda *a, **k: None

    monkeypatch.setattr(kodi, 'card', lambda *a, **k: Item())
    monkeypatch.setattr(kodi, 'set_info', lambda *a, **k: None)
    monkeypatch.setattr(router, '_put', lambda handle, url, item, folder=False: out.append(
        (url, folder, item.props.get('IsPlayable'))))
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    monkeypatch.setattr(router, '_opens_page', lambda: True)
    monkeypatch.setattr(lists, 'lists', lambda: types.SimpleNamespace(items=lambda n: items))
    from raketa import marks
    monkeypatch.setattr(marks, 'current', lambda: {})
    monkeypatch.setattr(router, 'T', lambda number: '%s')
    router.list_list(1, name, True)
    return out


def test_an_old_queue_entry_is_repaired_when_shown(queue, tmp_path, monkeypatch):
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': default)
    old = {'title': 'Dark', 'kind': 'show', 'tmdb': '3003', 'folder': True, 'key': 'k',
           'url': 'plugin://plugin.video.raketaflow/?a=play&k=episode&id=3003&s=1&e=1'}
    assert _rows(monkeypatch, [old], lists.QUEUE) == [(old['url'], False, 'true')]


def test_a_series_in_a_personal_list_still_opens_its_page(queue, tmp_path, monkeypatch):
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': default)
    saved = {'title': 'Dark', 'kind': 'show', 'tmdb': '3003', 'folder': True, 'key': 'k',
             'url': 'plugin://plugin.video.vstream/?function=showSeasons'}
    assert _rows(monkeypatch, [saved], 'Soirée')[-1] == (saved['url'], True, None)


def test_a_vstream_address_is_not_taken_for_a_launch():
    assert lists.is_play('plugin://plugin.video.raketaflow/?w=1&a=play&id=3')
    assert not lists.is_play('plugin://plugin.video.vstream/?function=x&sMedia=playlist')
    assert not lists.is_play('') and not lists.is_play(None)


def test_emptying_a_list_that_is_gone_does_not_bring_it_back(queue, monkeypatch):
    """Tuile « Gérer » d'une liste renommée entre-temps."""
    queue.create('Vacances')
    gui = types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(select=lambda *a: 1, yesno=lambda *a: True))
    monkeypatch.setitem(sys.modules, 'xbmcgui', gui)
    lists.manage('Week-end')
    assert queue.names() == ['Vacances']


# --- Rangées à l'écran après un changement --------------------------------------------------------------

def test_the_manage_row_is_read_again_after_a_change(queue, home):                          # noqa: F811
    home.update({'raketa.section': 'lists', 'raketa.r11.path': 'plugin://plugin.video.raketaflow/?a=lists_row&w=1',
                 'raketa.r1.path': 'plugin://plugin.video.raketaflow/?a=providers&w=1'})
    queue.create('Week-end')
    lists.publish()
    assert 'a=lists_row' in home['raketa.r11.path'] and 'v=' in home['raketa.r11.path']
    assert home['raketa.r1.path'].endswith('a=providers&w=1')


def test_rows_of_another_section_are_left_alone(queue, home):                               # noqa: F811
    home.update({'raketa.section': 'home', 'raketa.r11.path': 'plugin://plugin.video.raketaflow/?a=lists_row&w=1'})
    lists.publish()
    assert home['raketa.r11.path'].endswith('a=lists_row&w=1')


def test_reread_only_changes_the_wanted_row(home):                                          # noqa: F811
    home.update({'raketa.r1.path': 'plugin://x/?a=addons&w=1', 'raketa.r2.path': 'plugin://y/'})
    homerows.reread('a=addons', 'plugin://x/?a=addons&w=1&v=5')
    assert home['raketa.r1.path'].endswith('v=5') and home['raketa.r2.path'] == 'plugin://y/'


@pytest.fixture
def custom(tmp_path, home, monkeypatch):                                                    # noqa: F811
    rows = store.CustomRows(str(tmp_path / 'custom_rows.json'))
    said = []
    monkeypatch.setattr(extensions, 'custom_rows', lambda: rows)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(extensions, 'T', lambda number: str(number) + (' %s' if number == 32405 else ''))
    monkeypatch.setattr(extensions, 'xbmc', types.SimpleNamespace(getSkinDir=lambda: 'autre'))
    return said


def test_an_added_extension_row_appears_at_once(custom, home):                              # noqa: F811
    home['raketa.section'] = 'extensions'
    extensions.add_path('plugin://plugin.video.youtube/', 'YouTube')
    assert home['raketa.r2.path'] == 'plugin://plugin.video.youtube/' and home['raketa.r2.label'] == 'YouTube'
    assert custom == ['32405 YouTube']


def test_an_extension_row_does_not_touch_another_section(custom, home):                     # noqa: F811
    home.update({'raketa.section': 'home', 'raketa.r2.path': 'plugin://mine/'})
    extensions.add_path('plugin://plugin.video.youtube/', 'YouTube')
    assert home['raketa.r2.path'] == 'plugin://mine/'


def test_the_seventh_row_says_that_the_oldest_leaves(custom):
    for number in range(7):
        extensions.add_path('plugin://x%d/' % number, 'X%d' % number)
    assert custom.count('32404') == 1


# --- Liste Trakt qui n'existe pas -----------------------------------------------------------------------

def _add_number(monkeypatch, gone):
    said, kept = [], {}
    monkeypatch.setattr(providers, 'resolve', lambda path, *a: None)
    monkeypatch.setattr(providers, 'is_gone', lambda path: gone)
    monkeypatch.setattr(providers, 'trakt_store', lambda: types.SimpleNamespace(
        get=lambda key: None, merge=lambda data, new_keys=(): kept.update(data)))
    monkeypatch.setattr(providers, 'refresh_row', lambda: None)
    monkeypatch.setattr(kodi, 'T', lambda number: str(number) + (' %s' if number == 33290 else ''))
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    gui = types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(ok=lambda *a: said.append(a[-1])))
    monkeypatch.setattr(providers, '_kodi', lambda: (gui, kodi))
    monkeypatch.setitem(sys.modules, 'xbmcgui', gui)
    return providers.add_trakt_list('https://trakt.tv/lists/99999999'), said, kept


def test_a_list_number_that_trakt_does_not_know_is_refused(monkeypatch):
    assert _add_number(monkeypatch, True) == (False, ['33291'], {})


def test_a_slow_trakt_does_not_refuse_a_list_number(monkeypatch):
    added, said, kept = _add_number(monkeypatch, False)
    assert added and said == ['33290 Trakt 99999999'] and list(kept) == ['lists/99999999']


# --- Réglages : ce qu'un bouton vient d'écrire --------------------------------------------------------------

@pytest.fixture
def window(tmp_path, monkeypatch):
    """La fenêtre des réglages : Kodi n'écrit rien sur le disque tant qu'elle est ouverte."""
    disk, opened = {'premiumize': '', 'sync_box_name': 'Box 43A3'}, [True]

    class Addon(object):
        def __init__(self, *a):
            pass

        getSetting = staticmethod(lambda key: disk.get(key, ''))

        @staticmethod
        def setSetting(key, value):
            if not opened[0]:
                disk[key] = value

    monkeypatch.setattr(kodi, 'ADDON', Addon())
    monkeypatch.setattr(kodi, 'xbmcaddon', types.SimpleNamespace(Addon=Addon))
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(kodi, 'settings_window_open', lambda: opened[0])
    monkeypatch.setattr(kodi, '_WRITTEN', {})
    return types.SimpleNamespace(disk=disk, opened=opened)


def _other_button():
    """Chaque bouton est un autre processus : il ne sait rien de ce que le précédent a écrit."""
    kodi._WRITTEN.clear()


def test_a_second_button_sees_what_the_first_one_wrote(window):
    kodi.set_setting('premiumize', 'cle')
    _other_button()
    assert kodi.get_setting('premiumize') == 'cle'
    kodi.set_setting('premiumize', '')
    _other_button()
    assert kodi.get_setting('premiumize') == ''


def test_a_value_changed_by_hand_since_wins(window):
    kodi.set_setting('sync_box_name', 'Salon')
    _other_button()
    window.disk['sync_box_name'] = 'Chambre'                 # fenêtre enregistrée avec un autre nom
    assert kodi.get_setting('sync_box_name') == 'Chambre'


def test_secrets_are_never_read_from_the_pending_file(window):
    kodi.set_setting('premiumize', 'jeton', secret=True)
    _other_button()
    assert kodi.get_setting('premiumize') == ''              # (le partage garde les siens dans sync/link.json)
    assert 'jeton' not in open(kodi._pending_path(), encoding='utf-8').read()


def test_a_broken_pending_file_changes_nothing(window):
    with open(kodi._pending_path(), 'w', encoding='utf-8') as handle:
        handle.write('[1, 2')
    assert kodi.get_setting('sync_box_name') == 'Box 43A3'


def test_profiles_are_managed_once_the_settings_are_closed():
    """L'accueil ne peut pas se recharger derrière la fenêtre des réglages."""
    assert 'profiles_manage' in router.AFTER_SETTINGS


# --- Petits défauts ----------------------------------------------------------------------------------------

def test_back_on_the_explanation_does_not_open_the_keyboard(monkeypatch):
    asked = []
    gui = types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(
        ok=lambda *a: False, input=lambda *a, **k: asked.append(a) or 'cle'))
    monkeypatch.setitem(sys.modules, 'xbmcgui', gui)
    monkeypatch.setattr(kodi, 'T', lambda number: '%s')
    item = types.SimpleNamespace(name='TorBox', site='https://torbox.app', set_key=lambda key: asked.append(key))
    assert debrid._key_login(item) is False and not asked


@pytest.mark.parametrize('shown,paused,first', [('1.25', False, 4), ('1.00', False, 2), ('0.00', True, 2), ('', False, 2)])
def test_the_speed_list_starts_on_the_current_speed(monkeypatch, shown, paused, first):
    seen, sent, state = {}, [], [paused]
    monkeypatch.setattr(kodi, 'label', lambda name: shown)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params: sent.append((method, params['tempo'], state[0])))
    monkeypatch.setattr(kodi, 'toggle_pause', lambda: state.__setitem__(0, not state[0]))
    monkeypatch.setattr(router, 'T', lambda number: 'x')
    monkeypatch.setattr(router, 'xbmc', types.SimpleNamespace(getCondVisibility=lambda c: state[0], sleep=lambda ms: None))

    def select(title, rows, preselect=0):
        seen['at'] = preselect
        return 5
    monkeypatch.setattr(router, 'xbmcgui', types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(select=select)))
    from raketa import tracks
    monkeypatch.setattr(tracks, 'player_id', lambda: 1)
    router.set_speed()
    assert seen['at'] == first and sent == [('Player.SetTempo', 1.5, False)]


# --- Installation ------------------------------------------------------------------------------------------

class _Clock(object):
    """Faux moniteur : le temps avance de ce qu'on attend."""

    def __init__(self):
        self.now, self.stopped = 0.0, False

    def waitForAbort(self, seconds=0):
        self.now += seconds
        return self.stopped

    def abortRequested(self):
        return self.stopped


@pytest.fixture
def clock(monkeypatch):
    watch = _Clock()
    monkeypatch.setattr(kodi, 'monitor', lambda: watch)
    return watch


def _repos(monkeypatch, clock, arrives):
    """Dépôts dont chaque liste arrive à un moment donné : {add-on: secondes}."""
    asked = []
    monkeypatch.setattr(kodi, 'run_and_wait', lambda command: asked.append((command, clock.now)))
    monkeypatch.setattr(partners, 'available_ids', lambda: set(k for k, at in arrives(asked).items() if clock.now >= at))
    monkeypatch.setattr(partners, 'installed', lambda addon_id: False)
    return asked


def test_a_list_that_arrives_late_is_waited_for(clock, monkeypatch):
    """Connexion lente : la liste de vStream arrivait 9 s après les autres, le module était dit indisponible."""
    _repos(monkeypatch, clock, lambda asked: {'officiel': 0, 'plugin.video.vstream': 15})
    assert 'plugin.video.vstream' in partners.refresh_available(['plugin.video.vstream'], timeout=90)


def test_the_repository_is_asked_again_while_the_addon_is_missing(clock, monkeypatch):
    """La liste d'Elementum n'est servie qu'une fois son dépôt démarré : la première demande échoue toujours."""
    asked = _repos(monkeypatch, clock,
                   lambda asked: dict({'officiel': 0}, **({'plugin.video.elementum': 0} if len(asked) > 1 else {})))
    assert 'plugin.video.elementum' in partners.refresh_available(['plugin.video.elementum'], timeout=60)
    assert len(asked) == 2


def test_a_module_that_no_repository_has_does_not_block_for_long(clock, monkeypatch):
    _repos(monkeypatch, clock, lambda asked: {'officiel': 0})
    partners.refresh_available(['nulle.part'], timeout=90)
    assert clock.now <= 30
    clock.now = 0.0
    partners.refresh_available([], timeout=90)
    assert clock.now <= 10


@pytest.fixture
def tile(monkeypatch, clock):
    world = types.SimpleNamespace(offered=set(), here=set(['repository.elementumorg']), calls=[], said=[], bars=[])
    monkeypatch.setattr(partners, 'manifest', lambda: {
        'addons': [{'id': 'plugin.video.elementum', 'name': 'Elementum', 'repo': 'repository.elementumorg'}],
        'repositories': [{'id': 'repository.elementumorg', 'name': 'Elementum'}]})
    monkeypatch.setattr(partners, 'installed', lambda addon_id: addon_id in world.here)
    monkeypatch.setattr(partners, 'available_ids', lambda: world.offered)
    monkeypatch.setattr(partners, 'refresh_available', lambda want, **k: world.calls.append(('lire', tuple(want))))
    monkeypatch.setattr(partners, 'install_addon', lambda addon_id, **k: world.calls.append(('installer', addon_id)) or True)
    monkeypatch.setattr(setup, 'after_install', lambda addon_id: world.calls.append(('régler', addon_id)))
    monkeypatch.setattr(kodi, 'Bar', lambda *a: types.SimpleNamespace(
        update=lambda *b: None, close=lambda: world.bars.append('fermée')))
    monkeypatch.setattr(kodi, 'T', lambda number: str(number) + ' %s')
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: world.said.append(text))
    return world


def test_the_tile_reads_a_repository_already_there(tile):
    """Deuxième clic : le dépôt était installé mais sa liste jamais lue, l'installation échouait toujours."""
    assert partners.install_from_tile('plugin.video.elementum')
    assert tile.calls == [('lire', ('plugin.video.elementum',)), ('installer', 'plugin.video.elementum'),
                          ('régler', 'plugin.video.elementum')]
    assert tile.said == ['32516 Elementum'] and tile.bars == ['fermée']


def test_the_tile_does_not_wait_when_the_addon_is_offered(tile):
    tile.offered.add('plugin.video.elementum')
    partners.install_from_tile('plugin.video.elementum')
    assert tile.calls[0][0] == 'installer'


def test_an_addon_from_a_tile_is_linked_to_raketa(monkeypatch):
    done = []
    monkeypatch.setattr(setup, 'elementum_apply', lambda quiet=False: done.append('elementum'))
    monkeypatch.setattr(partners, 'tmdbhelper_players', lambda: done.append('tmdbh'))
    for addon_id in (setup.ELEMENTUM, setup.BURST, partners.TMDBH, 'plugin.video.youtube'):
        setup.after_install(addon_id)
    assert done == ['elementum', 'elementum', 'tmdbh']


@pytest.fixture
def assistant(tmp_path, clock, home, monkeypatch):                                          # noqa: F811
    world = types.SimpleNamespace(calls=[], playing=[], language='resource.language.en_gb', skin='skin.raketaflow',
                                  job=types.SimpleNamespace(in_background=False, installed_now=[setup.VSTREAM]),
                                  yes=True, during=lambda: None)
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(setup, 'T', lambda number: str(number))
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: world.calls.append('dit ' + text))
    monkeypatch.setattr(kodi, 'playing', lambda: bool(world.playing) and world.playing.pop())
    monkeypatch.setattr(kodi, 'screen_free', lambda: world.calls.append('écran libre'))
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: True)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, params=None: {'value': world.language})
    monkeypatch.setattr(setup, '_set', lambda key, value: world.calls.append('%s=%s' % (key, value)))
    monkeypatch.setattr(setup, 'apply_language', lambda code: world.calls.append('langue ' + code) or True)
    monkeypatch.setattr(setup, 'xbmc', types.SimpleNamespace(
        getSkinDir=lambda: world.skin, getCondVisibility=lambda c: False,
        executebuiltin=lambda c: world.calls.append(c), LOGWARNING=2, LOGERROR=3))
    monkeypatch.setattr(setup, 'xbmcgui', types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(
        yesno=lambda *a, **k: world.yes)))

    def run_install(groups, language):
        world.calls.append('installer %s %s' % (','.join(groups), language))
        world.during()
        return world.job
    monkeypatch.setattr(setup, 'run_install', run_install)
    return world


def test_an_interrupted_installation_goes_on_at_the_next_start(assistant, clock):
    """Box éteinte pendant l'installation : l'assistant ne revenait jamais et Kodi restait en anglais."""
    setup._note_unfinished(['core', 'plus'], 'fr')
    assistant.during = lambda: setattr(clock, 'stopped', True)         # Kodi se ferme pendant l'installation
    setup.resume()
    assert setup.unfinished() and 'langue fr' not in assistant.calls
    clock.stopped, assistant.during = False, lambda: None
    del assistant.calls[:]
    setup.resume()
    assert assistant.calls == ['dit 33552', 'installer core,plus fr', 'langue fr'] and setup.unfinished() is None


def test_an_installation_is_not_resumed_for_ever(assistant, clock):
    setup._note_unfinished(['core'], 'fr')
    assistant.during = lambda: setattr(clock, 'stopped', True)
    for _ in range(5):
        clock.stopped = False
        setup.resume()
    assert len([c for c in assistant.calls if c.startswith('installer')]) == setup.RESUMES
    assert setup.unfinished() is None


def test_only_an_interrupted_installation_is_proposed_again(assistant, monkeypatch):
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: True)
    setup.first_run_check()
    assert assistant.calls == []
    setup._note_unfinished(['core'], 'fr')
    setup.first_run_check()
    assert assistant.calls == ['RunPlugin(plugin://%s/?a=setup&resume=1)' % kodi.ADDON_ID]


def test_repair_applies_the_language_the_assistant_never_set(assistant, monkeypatch):
    monkeypatch.setattr(kodi, 'get_setting', lambda key: {'setup_groups': 'core', 'ui_language': 'fr'}[key])
    setup.repair()
    assert 'langue fr' not in assistant.calls and 'ReloadSkin()' in assistant.calls     # déjà installé : langue gardée
    setup._note_unfinished(['core'], 'fr')
    setup.repair()
    assert 'langue fr' in assistant.calls


def test_the_interface_is_never_reloaded_during_a_film(assistant, clock):
    """Installation finie en arrière-plan : Kodi mettait le film en pause et revenait à l'accueil."""
    assistant.job.in_background, assistant.playing = True, [True] * 40
    setup._complete(assistant.job, 'fr')
    assert clock.now >= 45 and assistant.calls == ['langue fr']


def test_the_skin_changes_after_the_language(assistant):
    """Le rechargement dû à la langue fermait la question « Garder ce changement ? » : réponse non."""
    assistant.skin = 'skin.estuary'
    setup._complete(assistant.job, 'fr', offer_skin=True)
    assert assistant.calls == ['langue fr', 'écran libre', 'lookandfeel.skin=skin.raketaflow']


def test_home_is_reloaded_when_the_language_does_not_change(assistant):
    assistant.language = 'resource.language.fr_fr'
    setup._complete(assistant.job, 'fr')
    assert assistant.calls == ['ReloadSkin()', 'langue fr']


def test_back_on_the_language_question_cancels(assistant, monkeypatch):
    written = []
    monkeypatch.setattr(kodi, 'webos', lambda: False)
    monkeypatch.setattr(kodi, 'set_setting', lambda key, value: written.append(key))
    monkeypatch.setattr(setup, 'xbmcgui', types.SimpleNamespace(DLG_YESNO_YES_BTN=11, Dialog=lambda: types.SimpleNamespace(
        yesno=lambda *a, **k: True, select=lambda *a, **k: -1, multiselect=lambda *a, **k: [0, 1])))
    setup.setup(first=True)
    assert not written and not assistant.calls


def test_an_unexpected_error_is_not_shown_as_ready(monkeypatch):
    monkeypatch.setattr(setup, 'T', lambda number: str(number))
    monkeypatch.setattr(setup.InstallJob, '_run', lambda self: (
        self._step('a', 'A', 'ok'), self._step('config', 'Réglages', 'run'), self._step('catalog', 'Catalogue'), 1 / 0))
    job = setup.InstallJob(['core'], 'fr')
    job.run()
    assert job.done and job.counts() == (1, 2) and job.status == '32865'


# --- Mise à jour, saga, profil Enfants -----------------------------------------------------------------------

def test_cancel_stops_the_update_before_anything_is_written(clock, monkeypatch):
    said, closed, placed = [], [], []
    monkeypatch.setattr(updater, 'T', lambda number: str(number))
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: True)
    monkeypatch.setattr(updater, 'remote_versions', lambda: {'plugin.video.raketaflow': '9.0.0', updater.REPO: '1.0'})
    monkeypatch.setattr(updater, 'installed_versions', lambda: {'plugin.video.raketaflow': '1.0.0'})
    monkeypatch.setattr(updater, 'installed_version', lambda addon_id: '1.0.0')
    monkeypatch.setattr(updater, 'place_zip', lambda *a: placed.append(a))
    dialog = types.SimpleNamespace(create=lambda *a: None, update=lambda *a: None, iscanceled=lambda: clock.now >= 3,
                                   close=lambda: closed.append(1))
    monkeypatch.setattr(updater, 'xbmcgui', types.SimpleNamespace(DialogProgress=lambda: dialog))
    monkeypatch.setattr(updater, 'xbmc', types.SimpleNamespace(executebuiltin=lambda c: None, LOGWARNING=2))
    assert updater.install() is False
    assert clock.now <= 5 and not placed and closed and said == ['33553']


def test_a_film_of_the_saga_not_released_yet_is_not_proposed(monkeypatch):
    from raketa import discover
    films = [{'kind': 'movie', 'tmdb': '1', 'title': 'Avatar 3', 'year': '2025'},
             {'kind': 'movie', 'tmdb': '2', 'title': 'Avatar 4', 'year': '2099'}]
    monkeypatch.setattr(discover, 'saga_of', lambda tmdb: {'id': 9})
    monkeypatch.setattr(discover, 'saga_entries', lambda saga_id: films)
    assert discover.next_in_saga({'kind': 'movie', 'tmdb': '1'}) is None
    films[1]['year'] = '2024'
    assert discover.next_in_saga({'kind': 'movie', 'tmdb': '1'})['title'] == 'Avatar 4'
    films[1]['aired'] = '2099-01-01'
    assert discover.next_in_saga({'kind': 'movie', 'tmdb': '1'}) is None


# --- Apparence ---------------------------------------------------------------------------------------------

# Fenêtres que Kodi garde en mémoire : leur groupe de boutons revenait au dernier bouton pressé.
FIRST_BUTTON = {'DialogSelect.xml': 5, 'FileBrowser.xml': 413, 'DialogAddonSettings.xml': 28, 'DialogSettings.xml': 28,
                'DialogAddonInfo.xml': 12, 'DialogMediaSource.xml': 18, 'DialogPVRGuideSearch.xml': 26,
                'DialogPVRChannelManager.xml': 4, 'DialogPVRGroupManager.xml': 29}


@pytest.mark.parametrize('name', sorted(FIRST_BUTTON))
def test_the_arrow_lands_on_ok_not_on_the_last_button_pressed(name):
    window = ElementTree.parse(os.path.join(SKIN, name)).getroot()
    groups = [c for c in window.iter('control') if c.get('type') in ('grouplist', 'group')
              and c.find('defaultcontrol') is not None]
    chosen = [(g.find('defaultcontrol').text, g.find('defaultcontrol').get('always'), g) for g in groups]
    assert [(text, always) for text, always, _ in chosen] == [(str(FIRST_BUTTON[name]), 'true')]
    inside = ElementTree.tostring(chosen[0][2], encoding='unicode')
    assert re.search(r'(id|value)="%d"' % FIRST_BUTTON[name], inside)          # contrôle, ou bouton d'un modèle


def test_the_bookmarks_window_starts_on_its_buttons():
    window = ElementTree.parse(os.path.join(SKIN, 'VideoOSDBookmarks.xml')).getroot()
    assert window.find('defaultcontrol').text == '9001'


# --- Pendant la lecture -------------------------------------------------------------------------------------

def test_going_back_during_the_countdown_removes_the_card(monkeypatch):
    """Retour en arrière au clavier ou au téléphone : l'épisode suivant partait quand même, au milieu du film."""
    import test_nextprep as prep
    from test_playback_225 import _playing, _tracker
    prep._cards(monkeypatch, None)
    session = _playing(1440, 1405)
    svc = _tracker(monkeypatch, session)
    svc._upnext(session)
    card = prep._Card.made[-1]
    assert svc.upnext_dialog is card and session.upnext_done
    session.position = 300
    svc._upnext(session)
    assert svc.upnext_dialog is None and not session.upnext_done and not svc.next_played
    session.position = 1406
    svc._upnext(session)
    assert len(prep._Card.made) == 2                          # au vrai générique, elle revient


def test_a_film_started_from_elementum_is_followed(home, monkeypatch):                       # noqa: F811
    """La recherche du titre partait trop tôt : elle finissait la première et son résultat était effacé."""
    from raketa import service
    source = open(service.__file__, encoding='utf-8').read()
    body = source[source.index('    def started(self):'):source.index('    def _note_host(')]
    start = body.index('target=self._adopt_elementum')
    assert start > body.index('self.session = Session(raw) if raw else None') and start > body.index('player.clear_next()')


def test_the_title_found_too_late_is_not_given_to_the_next_video(home, monkeypatch):          # noqa: F811
    from raketa import service
    svc = service.Service.__new__(service.Service)
    svc.lock, svc.session, svc.playing_file = threading.RLock(), None, 'http://127.0.0.1:65220/play'
    svc.player, svc.media_since = types.SimpleNamespace(getVideoInfoTag=lambda: _Tag()), 1.0
    svc._leave_queue = svc._begin_session = lambda: None
    monkeypatch.setattr(kodi, 'label', lambda name: '')

    def slow(*a, **k):                                        # vidéo arrêtée pendant la recherche du titre
        svc.media_since = stopped[0]
        return {'kind': 'movie', 'title': 'Dune', 'key': 'k'}
    monkeypatch.setattr(service.player, 'info_from_tag', slow)
    for later in (0.0, 5.0):                                  # arrêtée, ou une autre vidéo s'ouvre déjà
        stopped, svc.media_since = [later], 1.0
        svc._adopt_elementum(svc.playing_file, 1.0)
        assert svc.session is None and not home.getProperty(service.player.PLAYING_PROPERTY)
    stopped, svc.media_since = [1.0], 1.0
    svc._adopt_elementum(svc.playing_file, 1.0)
    assert svc.session.info['title'] == 'Dune' and home.getProperty(service.player.PLAYING_PROPERTY) == svc.session.raw


class _Tag(object):
    def __getattr__(self, _):
        return lambda *a: ''


@pytest.fixture
def calibrating(home, monkeypatch):                                                          # noqa: F811
    live = []
    monkeypatch.setattr(audiosync, 'offset_ms', lambda: 0)
    monkeypatch.setattr(audiosync, 'video_player_id', lambda: 1)

    def jsonrpc(method, params=None):
        if method == 'Player.SetAudioDelay':
            live.append(params['offset'])
            return {}
        return {'offset': live[-1] if live else 0.0}
    monkeypatch.setattr(kodi, 'jsonrpc', jsonrpc)
    return live


def test_the_test_clip_restarting_keeps_the_value_being_tried(calibrating, home):             # noqa: F811
    """La vidéo de test recommence toutes les 10 s : le calage gardé (0) revenait, l'écran disait 0,25 s."""
    audiosync.trying(250)
    calibrating.append(0.0)                                    # Kodi rouvre la vidéo : calage à zéro
    audiosync.apply_to_player(wait=lambda: None)
    assert calibrating[-1] == 0.25
    home.clearProperty(audiosync.TRYING)
    audiosync.apply_to_player(wait=lambda: None)
    assert calibrating[-1] == 0.0


def test_the_tried_value_is_forgotten_when_the_window_closes(calibrating, home, monkeypatch):  # noqa: F811
    seen = []

    class Dialog(object):
        value, result = 250, 'cancel'

        def doModal(self):
            seen.append(home.getProperty(audiosync.TRYING))
    fake = types.ModuleType('raketa.windows')                 # (les vraies fenêtres ont besoin de Kodi)
    fake.AudioSyncDialog = types.SimpleNamespace(create=lambda **k: Dialog())
    monkeypatch.setitem(sys.modules, 'raketa.windows', fake)
    monkeypatch.setattr(sys.modules['raketa'], 'windows', fake, raising=False)
    monkeypatch.setattr(kodi, 'monitor', lambda: None)
    assert audiosync.calibrate(test=False) is None
    assert seen == ['0'] and not home.getProperty(audiosync.TRYING) and calibrating[-1] == 0.0


# --- Extensions désactivées, disque plein, profil Enfants --------------------------------------------------

def _addons(monkeypatch, here, enabled):
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: addon_id in here)
    monkeypatch.setattr(kodi, 'addon_enabled', lambda addon_id: addon_id in enabled)
    monkeypatch.setattr(partners, 'installed', lambda addon_id: addon_id in here)
    monkeypatch.setattr(partners, 'fits_device', lambda entry, *a: True)
    monkeypatch.setattr(partners, 'manifest', lambda: {'addons': [
        {'id': i, 'group': 'plus'} for i in ('plugin.video.youtube', 'plugin.video.elementum', 'autre')]})


def test_a_disabled_addon_can_be_turned_on_again(monkeypatch):
    """Installée mais désactivée, une extension conseillée n'apparaissait nulle part, et l'« installer » ne faisait
    rien. Elementum, endormi exprès sur une petite box, n'est pas à réinstaller."""
    _addons(monkeypatch, ('plugin.video.youtube', 'plugin.video.elementum'), ())
    assert [e['id'] for e in partners.suggestions()] == ['plugin.video.youtube', 'autre']
    turned_on = []
    monkeypatch.setattr(partners, 'enable', turned_on.append)
    assert partners.install_with_repo('plugin.video.youtube') and turned_on == ['plugin.video.youtube']
    _addons(monkeypatch, ('plugin.video.youtube',), ('plugin.video.youtube',))
    assert 'plugin.video.youtube' not in [e['id'] for e in partners.suggestions()]


@pytest.mark.parametrize('lost', [False, True])
def test_a_search_without_answer_is_not_a_search_without_result(home, monkeypatch, lost):     # noqa: F811
    from raketa import discover, listing, profiles
    said = []
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    monkeypatch.setattr(discover, 'counts_for', lambda query, tick: {})
    monkeypatch.setattr(discover, 'row_plan', lambda counts, labels: [('sites', 'x', 0)])
    monkeypatch.setattr(discover, 'search_paths', lambda query: {'movies': 'chemin'})
    monkeypatch.setattr(listing, 'failed', {'chemin': 1} if lost else {})
    monkeypatch.setattr(kodi, 'T', lambda number: '%d %%s' % number)
    monkeypatch.setattr(kodi, 'Bar', lambda *a: types.SimpleNamespace(update=lambda *a: None, close=lambda: None))
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text[:5]))
    discover.search('souris')
    assert said == ['33401' if lost else '33554']


# --- TV ------------------------------------------------------------------------------------------------------

def test_every_country_has_an_english_name():
    assert set(iptvorg.COUNTRY_NAMES_EN) == set(iptvorg.COUNTRY_NAMES)
    assert all(name.strip() == name and len(name) > 2 for name in iptvorg.COUNTRY_NAMES_EN.values())
    assert dict(iptvorg.choices('countries', 'en'))['be'] == 'Belgium'
    assert dict(iptvorg.choices('languages', 'en'))['fra'] == 'French'
    assert dict(iptvorg.choices('regions', 'en'))['afr'] == 'Africa'
    assert dict(iptvorg.choices('categories', 'en'))['news'] == 'News'
    assert dict(iptvorg.choices('countries'))['be'] == 'Belgique' and dict(iptvorg.choices('categories'))['news'] == 'Info'
    assert [n for _, n, _ in tvtools.country_counts([{'country': 'be'}], 'en')] == ['Belgium']


def _countries(monkeypatch, chosen, present, ticked):
    saved, dialog = [], types.SimpleNamespace()
    dialog.multiselect = lambda title, labels, preselect: preselect if ticked is None else ticked
    dialog.ok = lambda *a: None
    monkeypatch.setattr(tvtools, '_kodi', lambda: (None, types.SimpleNamespace(Dialog=lambda: dialog), None, kodi))
    monkeypatch.setattr(tvtools, '_lang', lambda: 'fr')
    monkeypatch.setattr(tvtools, '_channels_or_warn', lambda: [{'country': c} for c in present])
    monkeypatch.setattr(tvtools, 'choices', lambda: types.SimpleNamespace(
        load=lambda strict=False: {'countries': list(chosen), 'hidden': []}, save=lambda data: saved.append(data['countries'])))
    monkeypatch.setattr(tvtools, 'apply_now', lambda: None)
    tvtools.pick_countries()
    return saved


def test_a_chosen_country_without_channel_today_stays_chosen(monkeypatch):
    present = ['mg', 'fr', 'us']
    order = [code for code, _, _ in tvtools.country_counts([{'country': c} for c in present])]
    assert _countries(monkeypatch, ['fr', 'mg', 're'], present, None) == []                 # OK sans rien changer
    saved = _countries(monkeypatch, ['fr', 'mg', 're'], present, [order.index('mg')])
    assert saved == [['mg', 're']]
    assert _countries(monkeypatch, ['fr', 're'], present, [0, 1, 2]) == [[]]               # tous cochés : pas de filtre


def test_a_channel_opened_outside_the_tv_keeps_its_headers():
    block = ['#EXTINF:-1 group-title="Musique",Clubbing', '#EXTVLCOPT:http-user-agent=VLC/3.0 test',
             '#EXTVLCOPT:http-referrer=https://a.example/', 'https://a.example/x.m3u8']
    assert tvtools.direct_address(block) == \
        'https://a.example/x.m3u8|User-Agent=VLC%2F3.0+test&Referer=https%3A%2F%2Fa.example%2F'
    assert tvtools.direct_address(['#EXTINF:-1,A', 'https://a.example/y.m3u8']) == 'https://a.example/y.m3u8'
    assert tvtools.direct_address(['#EXTINF:-1,A', 'plugin://x/?a=yt_live&id=1']) == 'plugin://x/?a=yt_live&id=1'


def _names(path):
    """Noms de chaque chaîne du guide écrit : IPTV Simple réunit les « channel » du même identifiant."""
    found = {}
    for channel in ElementTree.parse(path).findall('channel'):
        found.setdefault(channel.get('id'), []).extend(d.text for d in channel.findall('display-name'))
    return found


def _slimmed(path, text, guide):
    import io
    ids, names = epgslim.channel_keys(text)
    epgslim.slim(io.BytesIO(guide.encode()), ids, names, path, now=1798365600, rename=epgslim.channel_map(text),
                 spoken=epgslim.exact_names(text))
    return _names(path)


@pytest.mark.parametrize('wanted, guide', [
    ('Eurosport 1 HD', [('DE', 'Eurosport 1'), ('FR', 'Eurosport 1 HD')]),      # l'allemande d'abord
    ('BBC One HD', [('EMPTY', 'BBC One'), ('FR', 'bbc one hd')]),
    ('TF1 HD', [('FR', 'TF1'), ('LATER', 'TF1 FHD')]),                          # jamais ce nom exact : la première
    ('5 канал', [('RU', '5'), ('FR', '5 Канал')]),
])
def test_the_exact_name_of_the_guide_comes_first(tmp_path, wanted, guide):
    shown = _slimmed(str(tmp_path / 'guide.xml'), '#EXTM3U\n#EXTINF:-1,%s\nhttp://a/1\n' % wanted, '<tv>%s</tv>' % ''.join(
        '<channel id="%s"><display-name>%s</display-name></channel>' % pair for pair in guide))
    assert [cid for cid, names in shown.items() if wanted.lower() in [n.lower() for n in names]] == ['FR']


def test_a_name_whose_own_channel_is_dropped_takes_the_near_one(tmp_path):
    text = '#EXTM3U\n#EXTINF:-1 tvg-id="TF1.fr",TF1\nhttp://a/1\n#EXTINF:-1,TF1 HD\nhttp://a/2\n'
    guide = ('<tv><channel id="TF1.fr"><display-name>TF1</display-name><icon src="http://l/1.png"/></channel>'
             '<channel id="x"><display-name>TF1 HD</display-name></channel></tv>')
    path = str(tmp_path / 'guide.xml')
    shown = _slimmed(path, text, guide)
    assert 'TF1 HD' in sum(shown.values(), []) and set(shown) <= {'TF1.fr', 'x'}
    assert [i.get('src') for i in ElementTree.parse(path).iter('icon')][:1] == ['http://l/1.png']


def test_the_guide_reaches_a_channel_without_identifier(tmp_path):
    """« TF1 HD » sans tvg-id : reconnue dans le guide, mais IPTV Simple la cherche sous son nom exact."""
    import io
    text = '#EXTM3U\n#EXTINF:-1,TF1 HD\nhttp://a/1\n#EXTINF:-1 tvg-id="M6.fr",M6 FHD\nhttp://a/2\n'
    guide = ('<tv><channel id="C1"><display-name>TF1</display-name></channel>'
             '<channel id="M6.fr"><display-name>M6</display-name></channel>'
             '<programme channel="C1" start="20261227100000 +0000" stop="20261227110000 +0000"><title>A</title></programme>'
             '</tv>')
    ids, names = epgslim.channel_keys(text)
    out = str(tmp_path / 'guide.xml')
    now = 1798365600                                                                       # 27/12/2026 10:00
    assert epgslim.slim(io.BytesIO(guide.encode()), ids, names, out, now=now, rename=epgslim.channel_map(text),
                        spoken=epgslim.exact_names(text)) == (2, 1)
    assert _names(out) == {'C1': ['TF1', 'TF1 HD'], 'M6.fr': ['M6']}


@pytest.mark.parametrize('name, twin, own', [('Sport1', 'Sport1+', 'Sport1'), ('5 канал', '5', '5 канал'),
                                            ('TF1 HD', 'TF1 Series', 'TF1'), ('TF1 ᴴᴰ', 'TF1 +1', 'TF1'),
                                            ('Téva HD', 'TVA', 'Téva'), ('France-2 FHD', 'France 3', 'France 2'),
                                            ('Canal+ HD', 'Canal', 'Canal +')])
def test_the_guide_never_mixes_two_real_channels(tmp_path, name, twin, own):
    guide = '<tv>%s</tv>' % ''.join('<channel id="C%d"><display-name>%s</display-name></channel>' % (n, shown)
                                    for n, shown in enumerate((twin, own)))
    shown = _slimmed(str(tmp_path / 'guide.xml'), '#EXTM3U\n#EXTINF:-1,%s\nhttp://a/1\n' % name, guide)
    assert name in shown['C1'] and name not in shown.get('C0', [])


class _Dialogs(object):
    def __init__(self, **answers):
        self.answers, self.seen = answers, []

    def __call__(self):
        return self

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.seen.append((name, args))
            answer = self.answers.get(name)
            return answer.pop(0) if isinstance(answer, list) and name != 'multiselect' else answer
        return call


def test_the_report_forgets_only_the_list_that_answers_again(home, monkeypatch):            # noqa: F811
    monkeypatch.setattr(iptvkodi, 'T', lambda number: 'Liste Raketa Flow' if number == 33185 else str(number))
    home[iptvkodi.SCAN_ERRORS] = 'Liste Raketa Flow · Toutes : timed out\nMa liste : timed out'
    iptvkodi._raketa_list_answers()
    assert home[iptvkodi.SCAN_ERRORS] == 'Ma liste : timed out'
    home[iptvkodi.SCAN_ERRORS] = 'Liste Raketa Flow · Toutes : timed out'
    iptvkodi._raketa_list_answers()
    assert not home.get(iptvkodi.SCAN_ERRORS)


@pytest.fixture
def tv(home, settings, monkeypatch, tmp_path):                                              # noqa: F811
    said = []
    monkeypatch.setattr(iptvkodi, 'T', lambda number: '%d %%s' % number)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(kodi, 'set_setting', lambda key, value: settings.__setitem__(key, value))
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': str(settings.get(key, default)))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: str(settings.get(key, default)).lower() == 'true')
    monkeypatch.setattr(tvtools, '_lang', lambda: 'fr')
    return types.SimpleNamespace(said=said, settings=settings)


def test_a_list_chosen_from_the_empty_scan_is_scanned(tv, home, monkeypatch):                # noqa: F811
    """« Analyser les chaînes » sans liste → ajouter → « Analyser maintenant ? » Oui : rien n'était analysé."""
    found, runs = [], []
    monkeypatch.setattr(iptvkodi, 'configured_sources', lambda: list(found))
    monkeypatch.setattr(iptvkodi, '_iptv_scan', lambda *a: runs.append(1) or True)
    monkeypatch.setattr(iptvkodi.xbmcgui, 'Dialog', _Dialogs(yesno=True), raising=False)

    def pick():
        found.append(('France', 'http://a/fr.m3u'))
        iptvkodi.iptv_scan(background=True, interactive=True)
    monkeypatch.setattr(iptvkodi, 'iptv_pick', pick)
    iptvkodi.iptv_scan(background=True, interactive=True)
    assert runs == [1] and not tv.said


def test_a_list_already_there_but_off_is_turned_on(tv, monkeypatch):
    address = iptvorg.url('countries', 'fr')
    tv.settings.update(iptv_url1=address, iptv_on1='false')
    index = [code for code, _ in iptvorg.choices('countries')].index('fr')
    dialog = _Dialogs(select=1, multiselect=[index], yesno=False)
    monkeypatch.setattr(iptvkodi.xbmcgui, 'Dialog', dialog, raising=False)
    iptvkodi.iptv_pick()
    assert tv.settings['iptv_on1'] == 'true' and [a for n, a in dialog.seen if n == 'yesno']
    dialog.seen[:] = []
    iptvkodi.iptv_pick()
    assert tv.said == ['33555 France'] and not [a for n, a in dialog.seen if n == 'yesno']


ELEM = 'plugin://plugin.video.elementum'


@pytest.mark.parametrize('address, ids', [
    (ELEM + '/movie/438631/links/Dune', ('movie', '438631')),
    (ELEM + '/movie/438631/forceplay/Dune%20(2021)', ('movie', '438631')),
    (ELEM + '/library/movie/play/438631', ('movie', '438631')),
    (ELEM + '/library/play/movie/438631', ('movie', '438631')),
    (ELEM + '/show/70523/season/1/episode/2/play/Dark', ('episode', '70523', '1', '2')),
    (ELEM + '/library/show/play/70523/1/2', ('episode', '70523', '1', '2')),
    (ELEM + '/library/play/show/70523/season/1/episode/2', ('episode', '70523', '1', '2')),
    (ELEM + '/play?doresume=&tmdb=438631&type=movie&uri=x', ('movie', '438631')),
    (ELEM + '/play?episode=2&season=1&show=70523&tmdb=1330000&type=episode&uri=x', ('episode', '70523', '1', '2')),
    (ELEM + '/play?uri=magnet%3A', None), (ELEM + '/show/70523/season/1/play/Dark', None),
    ('http://127.0.0.1:65220/files/a.mkv', None), ('', None), (None, None)])
def test_what_elementum_plays_is_read_in_its_address(address, ids):
    assert player.elementum_ids(address) == ids


def test_a_film_of_elementum_is_recognised_without_its_identifier(monkeypatch):
    monkeypatch.setattr(player, 'T', lambda key: 'S%d · É%d')
    film = player.info_from_tag('movie', '', 'Dune', -1, -1, 2021, '', ids=('movie', '438631'))
    assert film['tmdb'] == '438631' and film['kind'] == 'movie' and film['source'] == 'elementum'
    show = player.info_from_tag('episode', 'Dark', 'Secrets', 1, 2, 2017, '', ids=('episode', '70523', '1', '2'),
                                find_show=lambda *a: pytest.fail('cherchée par son nom'))
    assert show['tmdb'] == '70523' and (show['season'], show['episode']) == (1, 2)


def test_a_channel_dead_here_does_not_come_back_in_the_search(tv, monkeypatch):
    text = '#EXTM3U\n' + ''.join('#EXTINF:-1 group-title="Musique",Chaine %d\nhttp://a/%d\n' % (n, n) for n in range(3))
    shown = []
    monkeypatch.setattr(tvtools, '_all_text', lambda: text)
    monkeypatch.setattr(tvtools, 'choices', lambda: types.SimpleNamespace(load=lambda: {'hidden': [], 'countries': []}))
    monkeypatch.setattr(iptvkodi, 'dead_here_keys', lambda: set([iptvkodi.iptv.url_key('http://a/0')]))
    monkeypatch.setattr(iptvkodi, 'favourite_countries', lambda: [])
    from raketa import discover, tvfav
    monkeypatch.setattr(discover, 'channels', lambda query: [])
    monkeypatch.setattr(discover, 'channel_paths', lambda: {})
    monkeypatch.setattr(tvfav, 'favourites', lambda: types.SimpleNamespace(names=lambda: [], has=lambda n: False))
    monkeypatch.setattr(tvfav, 'dress', lambda item, name, path, *a: shown.append((name, path)))
    monkeypatch.setattr(router, '_listitem', lambda entry: None)
    monkeypatch.setattr(router, '_end', lambda *a, **k: None, raising=False)
    tvtools.list_search(1, 'musique')
    assert shown == [('Chaine 1', 'http://a/1'), ('Chaine 2', 'http://a/2')]
    shown[:] = []
    monkeypatch.setattr(discover, 'channel_paths', lambda: {tvfav.key('Chaine 2'): 'plugin://tv/2'})
    tvtools.list_search(1, 'musique')
    assert shown == [('Chaine 2', 'plugin://tv/2')]                    # la TV est prête : ses chaînes à elle


# --- Suite de la relecture : installation ------------------------------------------------------------------

def test_a_full_disk_never_stops_the_settings(monkeypatch):
    monkeypatch.setattr(kodi, 'has_addon', lambda key: True)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)

    def full():
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(partners, '_write_players', full)
    assert partners.tmdbhelper_players() is False
    monkeypatch.setattr(partners, '_write_players', lambda: True)
    assert partners.tmdbhelper_players() is True


def test_the_player_files_of_tmdb_helper_are_never_left_empty(monkeypatch, tmp_path):
    folder = str(tmp_path / 'players')
    monkeypatch.setattr(kodi, 'has_addon', lambda key: True)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(partners.xbmcvfs, 'translatePath', lambda path: folder, raising=False)
    monkeypatch.setattr(partners.xbmcaddon, 'Addon', lambda key: types.SimpleNamespace(setSetting=lambda k, v: None),
                        raising=False)
    assert partners.tmdbhelper_players() is True and sorted(os.listdir(folder)) == ['raketa_elementum.json',
                                                                                   'raketa_vstream.json']
    kept = open(os.path.join(folder, 'raketa_vstream.json'), encoding='utf-8').read()

    class Full(object):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def write(self, text):
            raise OSError(28, 'No space left on device')

    def full(path, *args, **kwargs):
        open(path, 'w').close()
        return Full()
    monkeypatch.setattr(partners, 'io', types.SimpleNamespace(open=full))
    assert partners.tmdbhelper_players() is False
    assert open(os.path.join(folder, 'raketa_vstream.json'), encoding='utf-8').read() == kept
    assert sorted(os.listdir(folder)) == ['raketa_elementum.json', 'raketa_vstream.json']


# --- Suite de la relecture : titres lancés depuis les menus d'Elementum ------------------------------------

FROM_MENUS = {'key': 'movie:tmdb7:2024', 'kind': 'movie', 'title': 'Dune', 'tmdb': '7', 'source': 'elementum'}


def test_a_title_from_the_menus_of_elementum_is_recognised():
    assert player.adopted(FROM_MENUS) and not player.adopted({}) and not player.adopted({'source': 'plugin://v/?x=1'})
    assert not player.adopted(dict(FROM_MENUS, torrent={'play': 'plugin://plugin.video.elementum/play?uri=x'}))


def test_no_quality_change_and_no_trakt_mark_for_it(monkeypatch):
    from raketa import service, traktmark
    monkeypatch.setattr(player, '_still_playing', lambda info: True)
    assert player.switch_quality(dict(FROM_MENUS), 'down') is False
    assert traktmark.request_for(FROM_MENUS, 5900, 6000, True) is None
    assert traktmark.request_for(dict(FROM_MENUS, source='plugin://plugin.video.vstream/?x=1'), 5900, 6000, True)
    monkeypatch.setattr(player, 'launching', lambda: False)
    monkeypatch.setattr(service.kodi, 'setting_bool', lambda key, default=False: True)
    svc = service.Service.__new__(service.Service)
    svc._adaptive(types.SimpleNamespace(switching=False, info=FROM_MENUS))      # (sans watch : rien n'est mesuré)


def test_a_library_number_is_not_a_tmdb_number():
    assert player.elementum_ids('plugin://plugin.video.elementum/context/media/movie/42/play') is None
    assert player.elementum_ids('plugin://plugin.video.elementum/movie/42/play') == ('movie', '42')


@pytest.mark.parametrize('day, proposed', [('2999-12-31', False), ('2001-01-01', True), ('', True), (None, True)])
def test_a_film_of_this_year_needs_its_date(monkeypatch, day, proposed):
    from raketa import discover, suggest
    this_year = time.localtime().tm_year
    entry = {'kind': 'movie', 'tmdb': '2', 'title': 'Suite', 'year': str(this_year)}
    monkeypatch.setattr(discover, 'saga_of', lambda tmdb: {'id': 9})
    monkeypatch.setattr(discover, 'saga_entries', lambda saga: [])
    monkeypatch.setattr(discover, 'next_part', lambda entries, tmdb: entry)
    monkeypatch.setattr(suggest, 'details_for', lambda kind, tmdb: {'released': day} if day is not None else {})
    assert bool(discover.next_in_saga({'kind': 'movie', 'tmdb': '1'})) is proposed


def test_an_add_on_switched_off_by_hand_never_stops_the_settings(monkeypatch):
    def off(key):
        raise RuntimeError('Unknown addon id')
    monkeypatch.setattr(kodi, 'has_addon', lambda key: True)                 # (vrai aussi pour une extension éteinte)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(partners.xbmcaddon, 'Addon', off, raising=False)
    monkeypatch.setattr(partners, '_write_players', lambda: off('x'))
    assert partners.tmdbhelper_players() is False and partners.burst_enable_all(0) == 0


def test_the_add_on_page_can_select_a_button_still_hidden():
    path = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'DialogAddonInfo.xml')
    text = open(path, encoding='utf-8').read()
    assert re.findall(r'<visible allowhiddenfocus="true">Control.IsEnabled\((\d+)\)', text) == ['9', '6']
