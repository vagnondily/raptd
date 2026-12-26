# -*- coding: utf-8 -*-
"""2.24 : téléchargements (comptes premium, clé USB, pause, 4 Go), listes perso, comptes finis, horloge en avance."""
import errno
import os
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import home, settings  # noqa: E402,F401

from raketa import (debrid, downloads, hoststats, kodi, lists, player, providers, relay, router,  # noqa: E402
                    sources, sync, vstream)

FIXTURES = (home, settings)
xbmc = sys.modules['xbmc']
ROOT = os.path.join(os.path.dirname(__file__), '..')


def _vlink(name='realdebrid', real='realdebrid', link='https://uqload.cx/a.html'):
    return vstream.url(site='cHosterGui', function='play', sHosterIdentifier=name, realHoster=real,
                       sMediaUrl=link, sFileName='Dune')


class _Text(str):
    """Un texte traduit : son numéro, quelles que soient les valeurs qu'on y met."""
    def __mod__(self, _values):
        return self


@pytest.fixture
def box(monkeypatch, tmp_path, home, settings):
    """Une box : son dossier, ses réglages, ses messages, Kodi au repos."""
    state = types.SimpleNamespace(notes=[], commands=[], playing=False, idle=99, settings=settings, home=home,
                                  path=tmp_path)
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(kodi, 'get_setting', lambda key: settings.get(key, ''))
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': settings.get(key, default))
    monkeypatch.setattr(kodi, 'user_path', lambda name: str(tmp_path / name))
    monkeypatch.setattr(kodi, 'notify', lambda text, *a, **k: state.notes.append(text))
    monkeypatch.setattr(kodi, 'T', lambda n: _Text(n))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'playing', lambda: state.playing)
    monkeypatch.setattr(xbmc, 'getGlobalIdleTime', lambda: state.idle, raising=False)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda c: False, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda c, *a: state.commands.append(c), raising=False)
    monkeypatch.setattr(sys.modules['xbmcvfs'], 'translatePath', lambda p: p, raising=False)
    monkeypatch.setattr(relay, 'make_room', lambda: None)
    monkeypatch.setattr(downloads, 'SMALLEST_FILM', 1)      # (les films d'essai font quelques octets)
    from raketa import profiles
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    monkeypatch.setattr(player, 'work_from_params', lambda p: (types.SimpleNamespace(title='Dune'), {}))
    return state


class _Monitor(object):
    def __init__(self, rounds=0):
        self.rounds = rounds

    def abortRequested(self):
        return False

    def waitForAbort(self, _seconds=0):
        self.rounds -= 1
        return self.rounds < 0


def _queue(key='m1', title='Dune'):
    downloads.store().add({'key': key, 'title': title, 'kind': 'movie', 'params': {}})


def _state(key='m1'):
    return downloads.store().get(key)['state']


def _found(monkeypatch, *names):
    cands = [{'path': 'http://h/%s.mp4' % name, 'host': 'uqload', 'height': 720} for name in names]
    monkeypatch.setattr(player, 'find_ranked', lambda *a, **k: (list(cands), [], 0, False))


# --- Vrai nom de l'hébergeur derrière un compte premium de vStream -----------------------------------

def test_the_real_host_is_known_behind_a_premium_account():
    def host(label='', **params):
        return sources.analyse(label, vstream.params_of(_vlink(**params)))['host']
    assert host('Dune (VF) [COLOR violet]RealDebrid/uqload[/COLOR] [COLOR violet]RealDebrid[/COLOR]') == 'uqload'
    assert host(name='alldebrid', real='voe', link='https://autre.example/x') == 'voe'
    assert host(name='debrid_link', real='debrid_link', link='https://www.uqload.cx/a') == 'uqload'
    assert host(name='vidmoly', real='vidmoly') == 'vidmoly'                # sans compte : comme avant


def test_notes_taken_under_the_name_of_the_account_are_forgotten(monkeypatch):
    kept = {'realdebrid': {'links': 1}, 'uqload': {'links': 1}}
    monkeypatch.setattr(hoststats, '_store', lambda: types.SimpleNamespace(all=lambda: kept))
    assert list(hoststats.load_local()) == ['uqload']


def _asked(monkeypatch, answers=()):
    asked = []

    def ask(path, wait, cancelled, on_wait=None, watched=False):
        asked.append(vstream.params_of(path)['sHosterIdentifier'])
        return ('https://cdn/v.mp4' if asked[-1] in answers else ''), False
    monkeypatch.setattr(downloads, '_ask_vstream', ask)
    return asked


def test_a_link_is_asked_to_the_host_when_the_account_cannot_unlock_it(box, monkeypatch):
    cand = {'path': _vlink(), 'label': 'Dune RealDebrid/uqload'}
    box.settings['rd_token'] = 'T'                          # relié à Raketa : déjà essayé par elle
    asked = _asked(monkeypatch, ['uqload'])
    assert downloads.resolve(cand) == 'https://cdn/v.mp4' and asked == ['uqload']
    box.settings['rd_token'] = ''                           # connu de vStream seulement : lui d'abord
    del asked[:]
    assert downloads.resolve(cand) == 'https://cdn/v.mp4' and asked == ['realdebrid', 'uqload']
    del asked[:]
    downloads.resolve({'path': _vlink('uqload', 'uqload')})
    assert asked == ['uqload']
    # Hébergeur inconnu de vStream : seul le compte peut l'ouvrir.
    unknown = {'path': _vlink('alldebrid', 'rare.example'), 'label': 'Dune'}
    del asked[:]
    downloads.resolve(unknown)
    assert asked == ['alldebrid']


def test_a_click_asks_the_host_too_when_the_account_cannot(box, monkeypatch):
    asked = _asked(monkeypatch, ['uqload'])
    cand = {'path': _vlink(), 'label': 'Dune RealDebrid/uqload'}
    assert downloads.ask(cand, 25, lambda: False) == ('https://cdn/v.mp4', False)
    assert asked == ['realdebrid', 'uqload']
    del asked[:]
    assert downloads.ask(cand, 25, lambda: True) == ('', False) and asked == ['realdebrid']     # Retour


# --- Comptes premium ----------------------------------------------------------------------------------

class _VStream(dict):
    def setSetting(self, key, value):
        self[key] = value


def test_debrid_link_is_no_longer_given_to_vstream_and_is_taken_back(box):
    box.settings.update(dl_token='K', dl_pushed='true', rd_token='T', debrid_vstream='true')
    theirs = _VStream(hoster_debridlink_premium='true', hoster_debridlink_token='K')
    debrid.push_to_vstream(theirs)
    assert theirs['hoster_debridlink_premium'] == 'false' and theirs['hoster_debridlink_token'] == ''
    assert theirs['hoster_realdebrid_premium'] == 'true' and theirs['hoster_realdebrid_token'] == 'T'
    del theirs['hoster_debridlink_premium']
    debrid.push_to_vstream(theirs)                           # réglage mis à la main dans vStream : pas touché
    assert 'hoster_debridlink_premium' not in theirs


def test_an_ended_subscription_no_longer_puts_its_hosts_first(box, monkeypatch):
    box.settings.update(ad_token='K', debrid_vstream='true')
    answers = {'isPremium': False, 'username': 'u'}
    asked = []

    def http(method, url, data=None, headers=None, timeout=12):
        asked.append(url)
        if '/user' in url:
            if answers is None or answers.get('down'):
                raise IOError('réseau')
            return 200, {'status': 'success', 'data': {'user': dict(answers)}}
        return 200, {'data': {'hosts': ['1fichier.com']}}
    monkeypatch.setattr(debrid, 'http', http)
    theirs = _VStream()
    push = debrid.push_to_vstream
    monkeypatch.setattr(debrid, 'push_to_vstream', lambda *a: push(theirs))
    assert debrid.supported_names() == {'1fichier': ['ad']}      # pas encore vérifié : comme avant
    debrid.maintain()
    assert debrid.supported_names() == {} and theirs.get('hoster_alldebrid_premium') != 'true'
    assert debrid.unrestrict({'media_url': 'https://1fichier.com/?x'}, {'1fichier': ['ad']}) is None
    assert box.notes == ['33534'] and '33535' in box.home['raketa.debrid']
    before = len([u for u in asked if '/user' in u])
    debrid.maintain()                                            # une fois par jour, dit une fois
    assert len([u for u in asked if '/user' in u]) == before and box.notes == ['33534']
    tomorrow = time.time() + 2 * 86400
    answers['down'] = True
    debrid.check_accounts(tomorrow)                              # réseau coupé : rien ne change
    assert debrid.supported_names() == {}
    answers.update(down=False, isPremium=True)
    debrid.check_accounts(tomorrow)
    assert debrid.supported_names() == {'1fichier': ['ad']}


def test_another_account_is_not_ended_because_the_last_one_was(box, monkeypatch):
    item = debrid.provider('pm')
    box.settings['pm_token'] = 'K'
    debrid._note_account(item, {'premium': False})
    assert debrid.ended(item)
    monkeypatch.setattr(debrid, '_key_login', lambda one: True)
    monkeypatch.setattr(type(item), 'account', lambda self: 1 / 0)               # réseau coupé
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', lambda: types.SimpleNamespace(ok=lambda *a: None),
                        raising=False)
    debrid.connect(item)
    assert not debrid.ended(item)


def test_free_and_trial_accounts_are_not_called_ended(box):
    box.settings.update(tb_token='K', ad_token='K')
    debrid._note_account(debrid.provider('tb'), {'premium': False})
    debrid._note_account(debrid.provider('ad'), {'premium': False, 'trial': True})
    assert not debrid.ended(debrid.provider('tb')) and not debrid.ended(debrid.provider('ad'))


# --- Listes perso ---------------------------------------------------------------------------------------

class _Item(object):
    def __init__(self, label='', *_args, **_more):
        self.label, self.props = label, {}

    def setProperty(self, key, value):
        self.props[key] = value

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture
def shown(monkeypatch, box):
    tiles = []
    plugin = sys.modules['xbmcplugin']
    monkeypatch.setattr(sys.modules['xbmcgui'], 'ListItem', _Item, raising=False)
    monkeypatch.setattr(plugin, 'addDirectoryItem', lambda h, u, i, f=False, *a: tiles.append((u, i, f)), raising=False)
    monkeypatch.setattr(plugin, 'setContent', lambda *a: None, raising=False)
    monkeypatch.setattr(plugin, 'endOfDirectory', lambda *a, **k: None, raising=False)
    monkeypatch.setattr(router, 'T', lambda n: '<%d>' % n)
    monkeypatch.setattr(router, '_listitem', lambda entry, **k: _Item(entry['title']))
    monkeypatch.setattr(router, '_opens_page', lambda: False)
    from raketa import marks
    monkeypatch.setattr(marks, 'current', dict)
    return tiles


def _movie(n):
    return lists.make_entry('movie', 'F%d' % n, 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=%d&t=F' % n, n)


def test_a_long_list_opens_its_own_page_and_not_the_one_of_kodi(box, shown):
    lists.lists().create('Films')
    lists.lists().replace('Films', [_movie(n) for n in range(45)])
    router.list_list(5, 'Films', True)
    assert len(shown) <= 40                                  # Kodi n'ajoute pas sa tuile « Plus… »
    url, _tile, is_folder = shown[-1]
    assert is_folder and 'a=list' in url and 'n=Films' in url and 'w=1' not in url
    del shown[:]
    router.list_list(5, 'Films', False)                      # la page : tout, et « Tout lire » s'y lance
    assert len(shown) == 46 and 'IsPlayable' not in shown[0][1].props
    lists.lists().replace('Films', [_movie(n) for n in range(5)])
    del shown[:]
    router.list_list(5, 'Films', True)
    assert len(shown) == 6                                   # liste courte : comme avant


def test_the_row_limit_is_the_one_of_the_skin():
    with open(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes_Sections.xml'), encoding='utf-8') as handle:
        assert 'limit="%d">$VAR[Row1Content]' % router.ROW_LIMIT in handle.read()


def test_removing_a_title_refreshes_the_page_of_the_list(box, monkeypatch):
    monkeypatch.setattr(router.kodi, 'has_addon', lambda name: True)
    lists.lists().create('Films')
    lists.lists().replace('Films', [_movie(1), _movie(2)])
    argv = ['plugin://plugin.video.raketaflow/', '-1',
            '?a=list_remove&n=Films&key=%s' % lists.lists().items('Films')[0]['key']]
    router.run(argv)
    assert len(lists.lists().items('Films')) == 1 and 'Container.Refresh' not in box.commands
    argv[2] = '?a=list_top&n=Films&key=x'
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda c: 'a=list&' in c, raising=False)
    router.run(argv)
    assert 'Container.Refresh' in box.commands


def test_a_refused_title_says_why(box, monkeypatch):
    texts = {32426: 'ajouté %s %s', 32427: 'déjà %s %s', 32429: 'ensuite %s %d', 32455: 'À suivre',
             33533: 'pleine %s %d'}
    monkeypatch.setattr(kodi, 'T', lambda n: texts.get(n, '%d (%%d)' % n if n == 32420 else str(n)))
    monkeypatch.setattr(lists, '_focused_art', lambda: {'poster': 'x'})
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog',
                        lambda: types.SimpleNamespace(select=lambda *a: 0), raising=False)
    params = {'k': 'movie', 'id': '9', 't': 'Dune'}
    lists.play_after(params)
    lists.play_after(params)
    assert box.notes == ['ensuite Dune 1', 'déjà Dune À suivre']
    del box.notes[:]
    lists.lists().create('Films')
    lists.lists().replace('Films', [_movie(n) for n in range(1000, 1000 + lists.MAX_ITEMS)])
    lists.add_to_list(params)
    assert box.notes == ['pleine Films 200']


def test_the_same_series_from_two_rows_is_added_once(box):
    store = lists.lists()
    first = lists.make_entry('show', 'Breaking Bad', 'plugin://x/?a=browse&u=1&f=image1', 1396, folder=True)
    again = lists.make_entry('show', 'Breaking Bad', 'plugin://x/?a=browse&u=1&f=image2', 1396, folder=True)
    other = lists.make_entry('show', 'Better Call Saul', 'plugin://x/?a=browse&u=2', 60059, folder=True)
    assert store.add('Séries', first) and not store.add('Séries', again) and store.add('Séries', other)


# --- Titres qui ressemblent à « page suivante » ---------------------------------------------------------

@pytest.mark.parametrize('title', ['Plus belle la vie', 'Plus belle la vie, encore plus belle', 'Next (2007)',
                                   'Next Exit (2022)', 'Next on Netflix (125)', 'Suivant le vent'])
def test_a_title_is_not_a_next_page(title):
    assert not vstream.is_next_page(title)


@pytest.mark.parametrize('label', ['Page 2 >', 'Page 3/12 >>>', 'page suivante', 'Page suivante >', 'Suivant', 'Next >',
                                   'Plus >>', 'Suivant : page 4 >', 'Next page', '[COLOR teal]Next >>>[/COLOR]'])
def test_a_next_page_is_still_a_next_page(label):
    assert vstream.is_next_page(label)


# --- Téléchargements --------------------------------------------------------------------------------------

def test_downloads_wait_for_the_usb_drive(box, monkeypatch):
    drive = box.path / 'usb'
    box.settings['dl_folder'] = str(drive)
    for n in range(3):
        _queue('m%d' % n, 'Film %d' % n)
    worker = downloads.Worker(_Monitor(rounds=4))
    worker.run()
    assert [_state('m%d' % n) for n in range(3)] == [downloads.QUEUED] * 3
    assert box.notes == ['33530'] and not drive.exists()          # dit une fois, dossier jamais créé
    drive.mkdir()
    done = []
    monkeypatch.setattr(worker, 'download', lambda job: done.append(job['key']))
    worker.monitor = _Monitor(rounds=1)
    worker.run()
    assert done == ['m0']


def test_a_network_folder_is_refused_clearly(box, monkeypatch):
    monkeypatch.chdir(box.path)
    box.settings['dl_folder'] = 'smb://nas/Films/'
    _queue()
    downloads.Worker(_Monitor(rounds=2)).run()
    assert box.notes == ['33531'] and _state() == downloads.QUEUED and not (box.path / 'smb:').exists()
    with open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'settings.xml'), encoding='utf-8') as handle:
        line = next(one for one in handle if 'id="dl_folder"' in one)
    assert 'source="local"' in line                               # Kodi ne propose plus le réseau


def test_the_drive_pulled_out_during_a_download_leaves_it_waiting(box, monkeypatch):
    drive = box.path / 'usb'
    drive.mkdir()
    box.settings['dl_folder'] = str(drive)
    _queue()
    _found(monkeypatch, 'a', 'b')

    def fetch(self, *a):
        drive.rmdir()
        raise OSError(errno.ENOENT, 'plus de clé')
    monkeypatch.setattr(downloads.Fetcher, 'fetch', fetch)
    downloads.Worker(_Monitor()).download(downloads.store().next_job())
    assert _state() == downloads.QUEUED


@pytest.mark.parametrize('names', [(), ('a',)])
def test_pause_during_the_search_is_kept(box, monkeypatch, names):
    _queue()
    stops = []

    def search(work, key, should_stop=None):
        assert _state() == downloads.RUNNING
        downloads.toggle_pause('m1')
        stops.append(should_stop())
        return [{'path': 'http://h/%s.mp4' % n, 'height': 720} for n in names], [], 0, False
    monkeypatch.setattr(player, 'find_ranked', search)
    box.idle = 0                                                  # la télécommande vient de servir
    downloads.Worker(_Monitor()).download(downloads.store().next_job())
    assert _state() == downloads.PAUSED and stops == [True]
    assert downloads.store().next_job() is None


def test_retry_searches_again_when_the_links_were_dead(box, monkeypatch):
    _found(monkeypatch, 'a', 'b')
    kept = []
    monkeypatch.setattr(player, 'source_cache', lambda: types.SimpleNamespace(put=lambda *a: kept.append(a)))

    def fetch(error):
        def _fetch(self, *a):
            raise error
        monkeypatch.setattr(downloads.Fetcher, 'fetch', _fetch)
        _queue()
        downloads.Worker(_Monitor()).download(downloads.store().next_job())
        assert _state() == downloads.FAILED
    fetch(downloads.Unsupported('chiffré'))
    assert kept == []                                             # ces liens-là se lisent : ils restent
    fetch(IOError('HTTP Error 404'))
    assert kept == [('m1', {'ranked': []})]


def test_the_downloads_row_moves_during_the_download(box, monkeypatch):
    _queue()
    _found(monkeypatch, 'a')
    published, clock = [], [1000.0]
    monkeypatch.setattr(downloads, 'publish', lambda: published.append(_state()))
    monkeypatch.setattr(downloads.time, 'time', lambda: clock[0])

    def fetch(self, *a):
        assert published == [downloads.RUNNING]                   # « Téléchargement… » dès le début
        for step in range(1, 100):
            clock[0] += 1
            self.on_progress({'title': 'Dune', 'total': 100, 'got': step})
        path = box.path / 'dune.mp4'
        path.write_bytes(b'x')
        return str(path)
    monkeypatch.setattr(downloads.Fetcher, 'fetch', fetch)
    downloads.Worker(_Monitor()).download(downloads.store().next_job())
    assert _state() == downloads.DONE
    assert len(published) == 4                                    # le début, puis toutes les 30 s


class _Big(object):
    """Un fichier de 40 morceaux ; ailleurs, un petit."""
    def __init__(self, pieces):
        self.left, self.headers = pieces, {'Content-Length': str(pieces * 10), 'Content-Type': 'video/mp4'}
        self.status = 200

    def read(self, _size=-1):
        self.left -= 1
        return b'0123456789' if self.left >= 0 else b''

    def geturl(self):
        return 'http://h/x'

    def close(self):
        pass


def test_a_file_too_big_for_the_drive_does_not_loop(box, monkeypatch):
    """FAT32 refuse plus de 4 Go (EFBIG) : le même fichier était repris de zéro sans fin."""
    opened, real_open = [], open

    class Limited(object):
        def __init__(self, path, mode):
            self.handle, self.size = real_open(path, mode), 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.handle.close()

        def write(self, data):
            if self.size + len(data) > 200:
                raise OSError(errno.EFBIG, 'File too large')
            self.size += len(data)
            self.handle.write(data)

    def fake_open(path, mode='r', *a, **k):
        return Limited(path, mode) if str(path).endswith('.part') else real_open(path, mode, *a, **k)
    monkeypatch.setattr(downloads, 'open', fake_open, raising=False)
    monkeypatch.setattr(downloads, '_open', lambda url, headers, start=0, timeout=20: (
        opened.append((url, start)) or _Big(5 if 'small' in url else 40)))
    _queue()
    _found(monkeypatch, 'big1', 'big2', 'small')
    downloads.Worker(_Monitor()).download(downloads.store().next_job())
    assert _state() == downloads.DONE and downloads.store().get('m1')['file'].endswith('.mp4')
    assert not [n for n in os.listdir(downloads.folder()) if n.endswith('.part')]
    _queue('m2')
    _found(monkeypatch, 'big1', 'big2')
    downloads.Worker(_Monitor()).download(downloads.store().get('m2'))
    assert _state('m2') == downloads.FAILED and downloads.store().get('m2')['error'] == '33532'


def test_the_row_is_not_reloaded_while_the_remote_is_used(box, monkeypatch):
    _queue()
    published = []
    monkeypatch.setattr(player, 'find_ranked', lambda *a, **k: ([{'path': _vlink(), 'height': 720}], [], 0, False))
    monkeypatch.setattr(downloads, 'publish', lambda: published.append(_state()))
    box.idle = 0
    downloads.Worker(_Monitor()).download(downloads.store().next_job())
    assert published == [] and _state() == downloads.QUEUED


def test_a_full_quota_is_a_full_disk():
    assert downloads._no_space(OSError(errno.EDQUOT, 'quota')) and downloads._no_space(OSError(errno.ENOSPC, 'plein'))


# --- Horloge de la box en avance, puis corrigée -----------------------------------------------------------

@pytest.mark.parametrize('field, wanted', [('pulled_at', 'pull'), ('dirty', 'push'), ('failed_at', 'pull')])
def test_sharing_starts_again_after_a_clock_in_the_future(box, monkeypatch, field, wanted):
    now = 1000000
    monkeypatch.setattr(sync, 'linked', lambda: True)
    monkeypatch.setitem(sync._FAILED, 'at', 0)
    meta = {'pulled_at': now - 10 if field == 'dirty' else 0}
    meta[field] = now + 365 * 86400
    monkeypatch.setattr(sync, '_meta', lambda: meta)
    assert sync.due(now) == wanted
    meta = {'pulled_at': now - 10}
    assert sync.due(now) == ''                                   # rien à faire : comme avant
    meta = {'pulled_at': 0, 'failed_at': now - 10}
    assert sync.due(now) == ''


def test_trakt_lists_are_checked_after_a_clock_in_the_future(box, monkeypatch):
    refreshed = [time.time() + 365 * 86400]
    monkeypatch.setattr(providers, 'trakt_store', lambda: types.SimpleNamespace(
        all=lambda: {'lists/1': {}}, get=lambda key: {'refreshed': refreshed[0]}))
    monkeypatch.setattr(providers, 'refresh_row', lambda: None)
    monkeypatch.setattr(providers, 'refresh_lists', lambda **k: True)
    assert providers.refresh_lists_if_due()
    refreshed[0] = time.time() - 60
    assert not providers.refresh_lists_if_due()
