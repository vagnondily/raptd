# -*- coding: utf-8 -*-
"""Le lien entre box ne se perd plus : ni après une mise à jour (2.18.7), ni quand GitHub coupe l'accès
au bout de 8 h (2.23.1).  python3 -m pytest tests"""
import json
import os
import threading
import time
import types

import pytest

from test_sync import LINK, Box, _login, github  # noqa: F401  (fixture)

from raketa import sync

FIXTURE = github


def _quiet(monkeypatch):
    from raketa import kodi, problems
    notices, journal = [], []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: notices.append(text))
    monkeypatch.setattr(kodi, 'T', lambda n: 'T%d' % n)
    monkeypatch.setattr(kodi, 'settings_window_open', lambda: False)
    monkeypatch.setattr(problems, 'note_fix', lambda text, now=None: journal.append(text))
    return notices, journal


def _wipe(box):
    """Ce que montrait la box après une mise à jour : les réglages du lien vides."""
    for key in sync.LINK_KEYS:
        box.values[key] = ''


def _saved():
    return json.load(open(sync._link_path()))


def test_link_lost_from_the_settings_changes_nothing(tmp_path, monkeypatch, github):
    notices, _ = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    before = dict((key, box.get(key)) for key in sync.LINK_KEYS)
    _wipe(box)
    assert sync.linked() and dict((key, box.get(key)) for key in sync.LINK_KEYS) == before
    assert notices == []
    sync.note_link('k1', LINK % 1)
    sync.push()                                               # le partage marche comme avant
    assert len(github.gists) == 1


def test_an_old_value_in_the_settings_never_wins(tmp_path, monkeypatch, github):
    """La fenêtre des réglages, ouverte avant un renouvellement, réécrit ce qu'elle avait lu."""
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    box.values.update(sync_token='vieux', sync_key='')
    assert box.get('sync_token') == 'tok-a' and sync.linked()


def test_the_service_finds_the_link_after_an_update(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    _wipe(box)
    sync._LINK_MEMO.clear()                                   # Kodi relancé : rien en mémoire
    assert sync.due(now=int(time.time()) + sync.PULL_EVERY) in ('push', 'pull')


def test_a_box_unlinked_on_purpose_stays_unlinked(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    sync.unlink()
    assert not sync.keep_link() and not sync.linked()
    _wipe(box)
    assert not sync.keep_link() and not sync.linked()


def test_box_linked_before_the_file_gets_one(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    os.remove(sync._link_path())                              # box reliée avec une version d'avant
    assert sync.linked() and sync.keep_link() and not sync.keep_link()
    assert _saved()['sync_token'] == 'tok-a' and _saved()['sync_key'] == box.values['sync_key']
    _wipe(box)
    assert sync.linked()


def test_a_new_access_keeps_what_was_only_in_the_settings(tmp_path, monkeypatch, github):
    """Box reliée avec une version d'avant : renouveler l'accès n'oublie ni le code ni la clé."""
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    os.remove(sync._link_path())
    key, code = box.values['sync_key'], box.values['sync_code']
    box.put_all({'sync_token': 'tok-b', 'sync_refresh': 'r', 'sync_expires': '1'})
    _wipe(box)
    assert (box.get('sync_key'), box.get('sync_code'), box.get('sync_token')) == (key, code, 'tok-b')


def test_a_lost_code_never_unlinks_the_box(tmp_path, monkeypatch, github):
    notices, _ = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    box.put('sync_salt', '')                                     # clé illisible pour la box
    sync.run_due('push')
    assert box.get('sync_token') == 'tok-a' and notices == []


def test_damaged_gist_is_ignored_and_rewritten(tmp_path, monkeypatch, github):
    notices, _ = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    github.gists['g1'] = json.dumps({'format': sync.SEALED, 'salt': '***', 'data': ''})
    sync.note_link('k1', LINK % 1)
    sync.run_due('push')
    assert sync.linked() and notices == []
    assert json.loads(github.gists['g1'])['salt'] != '***'       # refait par l'envoi


def test_box_finds_its_own_gist_when_another_one_is_read(tmp_path, monkeypatch, github):
    notices, _ = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    sync.note_link('k1', LINK % 1)
    sync.push()
    other_key = sync.derive_key('111122223333', b'x' * 16)
    github.gists['g9'] = sync.encode(sync.empty(), other_key, b'x' * 16)
    github.etags['g9'] = 'e1'
    box.put('sync_gist', 'g9')                                  # gist d'un autre partage
    sync.run_due('pull')
    assert notices == [] and box.get('sync_gist') == 'g1' and sync.linked()
    assert sync.shared_link('k1')


def test_lost_gist_prefers_the_one_sealed_with_this_code(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    other_key = sync.derive_key('111122223333', b'x' * 16)
    github.gists = dict([('g0', sync.encode(sync.empty(), other_key, b'x' * 16))] + list(github.gists.items()))
    github.etags['g0'] = 'e1'
    box.put('sync_gist', '')
    assert sync.gist_id() == 'g1'


def test_refusal_then_success_starts_over(tmp_path, monkeypatch, github):
    notices, _ = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    github.revoked.add('tok-a')
    sync.run_due('pull')
    assert sync._meta().get('refused_at')
    github.revoked.discard('tok-a')
    sync.run_due('pull')
    assert not sync._meta().get('refused_at') and box.values['sync_token'] == 'tok-a'
    github.revoked.add('tok-a')
    sync.run_due('pull')                                      # nouveau premier refus : rien de retiré
    assert box.values['sync_token'] == 'tok-a' and notices == []


def test_refusal_with_an_empty_token_read_is_not_counted(tmp_path, monkeypatch, github):
    notices, _ = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    sync._save_meta(refused_at=int(time.time()) - 400)
    real_get = box._raw_get
    monkeypatch.setattr(box, '_raw_get', lambda key: '' if key == 'sync_token' else real_get(key))
    monkeypatch.setattr(sync, 'linked', lambda: True)
    sync.run_due('pull')                                      # GitHub : 401 (jeton vide envoyé)
    monkeypatch.undo()
    assert box.values['sync_token'] == 'tok-a' and notices == []


def test_state_says_only_the_code_is_needed_when_github_access_is_kept(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    sync._forget_code()
    sync.publish_state()
    assert box.values['sync_state'] == 'T33456'
    sync.unlink()
    sync.publish_state()
    assert box.values['sync_state'] == 'T33363'


class _Disk(object):
    """Réglages sur le disque (xbmcaddon.Addon factice) : ce que Kodi garde vraiment."""
    values = {}

    def __init__(self, addon_id=None):
        pass

    def getSetting(self, key):
        return _Disk.values.get(key, '')

    def setSetting(self, key, value):
        _Disk.values[key] = value

    def getAddonInfo(self, key):
        return ''


def test_secrets_never_reach_the_pending_settings_file(tmp_path, monkeypatch):
    """Audit 2.20.1 : relier la box depuis la fenêtre des réglages écrivait l'accès GitHub et la clé
    en clair dans settings-pending.json. Seule une empreinte y va ; si la fenêtre est annulée, la
    valeur revient de la copie de secours du partage."""
    from raketa import kodi
    _Disk.values = {'sync_token': '', 'sync_key': ''}
    monkeypatch.setattr(kodi, 'ADDON', kodi.ADDON)        # remis en place après le test
    monkeypatch.setattr(kodi.xbmcaddon, 'Addon', _Disk, raising=False)
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(kodi, '_WRITTEN', {})
    monkeypatch.setattr(sync, '_link_path', lambda: str(tmp_path / 'link.json'))
    window = [True]
    monkeypatch.setattr(kodi, 'settings_window_open', lambda: window[0])
    sync.settings.put('sync_token', 'gho_SECRET123')
    sync.settings.put('sync_key', 'KEY-SECRET-456')
    sync.settings.put('sync_gist', 'abc')
    pending = (tmp_path / 'settings-pending.json').read_text()
    assert 'gho_SECRET123' not in pending and 'KEY-SECRET-456' not in pending
    assert kodi.get_setting('sync_token') == 'gho_SECRET123'       # lu par la suite du partage
    # Fenêtre annulée : rien sur le disque (Kodi 21), le service remet tout
    _Disk.values = {'sync_token': '', 'sync_key': '', 'sync_gist': ''}
    window[0] = False
    assert not kodi.apply_pending(now=100)
    assert kodi.apply_pending(now=103)
    assert _Disk.values == {'sync_token': 'gho_SECRET123', 'sync_key': 'KEY-SECRET-456', 'sync_gist': 'abc'}
    assert not os.path.exists(str(tmp_path / 'settings-pending.json'))


def test_unlinking_from_the_settings_window_stays_unlinked(tmp_path, monkeypatch):
    from raketa import kodi
    _Disk.values = {'sync_token': 'gho_OLD', 'sync_key': 'K'}
    monkeypatch.setattr(kodi, 'ADDON', kodi.ADDON)        # remis en place après le test
    monkeypatch.setattr(kodi.xbmcaddon, 'Addon', _Disk, raising=False)
    monkeypatch.setattr(kodi, 'PROFILE', str(tmp_path))
    monkeypatch.setattr(kodi, '_WRITTEN', {})
    monkeypatch.setattr(sync, '_link_path', lambda: str(tmp_path / 'link.json'))
    window = [True]
    monkeypatch.setattr(kodi, 'settings_window_open', lambda: window[0])
    order = []
    real_keep = sync._keep
    monkeypatch.setattr(sync, '_keep', lambda values: order.append('copy') or real_keep(values))
    real_put = sync.settings._raw_put
    monkeypatch.setattr(sync.settings, '_raw_put', lambda key, value: order.append('setting') or real_put(key, value))
    sync.settings.put('sync_token', '')
    assert order == ['copy', 'setting']           # le fichier d'abord : c'est lui qui compte
    _Disk.values = {'sync_token': 'gho_OLD', 'sync_key': 'K'}      # fenêtre annulée
    window[0] = False
    kodi.apply_pending(now=200)
    assert kodi.apply_pending(now=203) and _Disk.values['sync_token'] == ''


# --- L'accès de 8 h, renouvelé tout seul (2.23.1) -------------------------------------------------

def _renewals(github):
    return [url for method, url in github.calls if url == sync.TOKEN_URL]


@pytest.fixture
def short(tmp_path, monkeypatch, github):
    """Box reliée à un GitHub qui coupe l'accès au bout de 8 h."""
    notices, journal = _quiet(monkeypatch)
    github.lasts = 28800
    box = Box(tmp_path, 'a')
    told = []
    assert _login(box, monkeypatch, github, told=told)
    clock = [time.time()]
    monkeypatch.setattr(sync.time, 'time', lambda: clock[0])
    github.calls = []
    return types.SimpleNamespace(box=box, clock=clock, told=told, notices=notices, journal=journal)


def test_access_is_renewed_before_it_ends(short, github):
    sync.pull(force=True)
    assert not _renewals(github)                              # encore valable : rien à demander
    short.clock[0] += 28800 - 60
    sync.pull(force=True)
    assert len(_renewals(github)) == 1 and short.box.get('sync_token') == 'tok-n2'
    assert _saved()['sync_refresh'] == 'ghr-tok-n2' and int(_saved()['sync_expires']) > short.clock[0] + 28000
    short.clock[0] += 28800                                   # et ainsi de suite, tous les jours
    sync.pull(force=True)
    assert short.box.get('sync_token') == 'tok-n3' and short.notices == [] and sync.linked()


def test_access_cut_earlier_than_expected_is_renewed_at_once(short, github):
    github.revoked.add('tok-a')                               # heure de la box fausse
    sync.pull(force=True)
    assert len(_renewals(github)) == 1 and short.box.get('sync_token') == 'tok-n2'


def test_renewal_is_never_written_in_the_kodi_settings(short):
    assert not [k for k in short.box.values if k in sync.FILE_ONLY]


def test_a_renewal_cut_by_the_network_is_tried_again_later(short, github, monkeypatch):
    short.clock[0] += 30000

    def down(*args, **kwargs):
        raise IOError('réseau coupé')
    monkeypatch.setattr(sync, 'http', down)
    sync.run_due('pull')
    assert short.box.get('sync_refresh') == 'ghr-tok-a' and short.notices == []
    monkeypatch.setattr(sync, 'http', github)
    sync.run_due('pull')
    assert short.box.get('sync_token') == 'tok-n2'


def test_two_callers_renew_only_once(short, github, monkeypatch):
    short.clock[0] += 30000
    both, seen = threading.Barrier(2), []
    real = sync.settings.get

    def read(key):
        value = real(key)
        if key == 'sync_expires' and len(seen) < 2:
            seen.append(key)
            both.wait(5)                                      # les deux voient l'accès fini en même temps
        return value
    monkeypatch.setattr(sync.settings, 'get', read)
    got = []
    fils = [threading.Thread(target=lambda: got.append(sync._access())) for _ in range(2)]
    [f.start() for f in fils]
    [f.join(10) for f in fils]
    assert got == ['tok-n2', 'tok-n2'] and len(_renewals(github)) == 1


def test_access_ended_for_good_keeps_the_code_and_asks_nothing_to_relink(short, github, monkeypatch):
    code = short.box.get('sync_code')
    github.refresh.clear()                                    # box éteinte plus de 6 mois
    short.clock[0] += 30000
    sync.run_due('pull')
    assert short.box.get('sync_token') == 'tok-a' and short.notices == []       # un refus peut être passager
    short.clock[0] += sync.REFUSED_AGAIN + 1
    sync.run_due('pull')
    assert not sync.linked() and short.notices == ['T33340']
    assert short.box.get('sync_code') == code and short.box.get('sync_key')
    from raketa import kodi
    monkeypatch.setattr(kodi, 'T', lambda n: 'T%d%s' % (n, ' %s' if n == 33502 else ''))
    sync.publish_state()
    assert short.box.values['sync_state'].startswith('T33502')
    # Relier : github.com/login/device seulement, le code n'est plus demandé.
    github.next_token = 'tok-b'
    asked, told = [], []
    start = sync.start_login()
    while sync.poll_login(start) is not True:
        pass
    assert sync.join_or_create(lambda attempt: asked.append(1) or '', told.append)
    assert not asked and not told and sync.linked() and len(github.gists) == 1


def test_an_access_without_end_is_never_renewed(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)                   # application sans fin d'accès
    github.calls = []
    now = time.time() + 400 * 86400
    monkeypatch.setattr(sync.time, 'time', lambda: now)
    sync.pull(force=True)
    assert not _renewals(github) and sync.linked()


# --- Relecture de la 2.23.1 -----------------------------------------------------------------------

def test_a_full_box_does_not_waste_its_only_renewal(short, github, monkeypatch):
    from raketa import store
    real, full = store._write, [True]

    def write(path, data):
        if full[0]:
            raise OSError(28, 'No space left on device')
        return real(path, data)
    monkeypatch.setattr(store, '_write', write)
    short.clock[0] += 30000
    with pytest.raises(sync.SyncError) as error:
        sync._access()
    assert not error.value.refused and not _renewals(github)      # rien demandé à GitHub
    full[0] = False
    assert sync._access() == 'tok-n2'


def test_a_link_file_that_cannot_be_opened_once_changes_nothing(short, monkeypatch):
    short.clock[0] += 30000
    assert sync._access() == 'tok-n2'
    import builtins
    real = builtins.open

    def busy(path, *args, **kwargs):
        if str(path).endswith('link.json'):
            raise OSError(24, 'Too many open files')
        return real(path, *args, **kwargs)
    sync._LINK_MEMO.clear()
    monkeypatch.setattr(builtins, 'open', busy)
    with pytest.raises(sync.SyncError):
        sync.settings.get('sync_token')                            # jamais l'ancien, resté dans les réglages
    sync.run_due('pull')
    assert not sync._keep({'sync_token': 'x'}) and short.notices == []
    monkeypatch.setattr(builtins, 'open', real)
    assert sync.settings.get('sync_token') == 'tok-n2' and sync.settings.get('sync_refresh')


def test_a_renewal_answered_after_unlinking_links_nothing(short, github, monkeypatch):
    short.clock[0] += 30000

    def answer(method, url, *args, **kwargs):
        out = github(method, url, *args, **kwargs)
        if url == sync.TOKEN_URL:
            sync.unlink()                                         # « Délier » pendant la demande
        return out
    monkeypatch.setattr(sync, 'http', answer)
    with pytest.raises(sync.SyncError):
        sync._access()
    assert not sync.settings.get('sync_token') and not sync.settings.get('sync_refresh')


def test_a_gist_deleted_on_github_is_made_again_with_the_same_code(short, github):
    code = short.box.get('sync_code')
    github.gists.clear()
    sync._drop_access(lost_at=1)
    github.next_token = 'tok-b'
    start, told = sync.start_login(), []
    while sync.poll_login(start) is not True:
        pass
    assert sync.join_or_create(lambda attempt: '', told.append)
    assert not told and short.box.get('sync_code') == code and len(github.gists) == 1
    sync.note_link('k1', LINK % 1)
    sync.push()
    assert sync.unseal(next(iter(github.gists.values())), sync._secret()[0])['links']


def test_the_day_the_access_was_cut_is_always_written(short, monkeypatch):
    from raketa import kodi
    monkeypatch.setattr(kodi, 'T', lambda n: '%s' if n == 33502 else 'T%d' % n)
    sync._drop_access(lost_at=int(short.clock[0]))
    sync.publish_state()
    assert '/' in short.box.values['sync_state'] and ':' in short.box.values['sync_state']


def test_a_link_file_that_is_forbidden_is_made_again(short, monkeypatch):
    import builtins
    real = builtins.open

    def forbidden(path, mode='r', *args, **kwargs):
        if str(path).endswith('link.json') and 'r' in mode:
            raise PermissionError(13, 'Permission denied')
        return real(path, mode, *args, **kwargs)
    monkeypatch.setattr(builtins, 'open', forbidden)
    sync._LINK_MEMO.clear()
    assert sync._link() is None and sync._keep({'sync_token': 'tok-b'})
    monkeypatch.setattr(builtins, 'open', real)
    assert sync.settings.get('sync_token') == 'tok-b' and sync.linked()


def test_a_passing_failure_while_relinking_never_asks_the_code_again(short, github, monkeypatch):
    code, gist = short.box.get('sync_code'), next(iter(github.gists))
    sync._drop_access(lost_at=1)
    settings_put = sync.settings.put
    settings_put('sync_token', 'tok-a')
    down = [True]

    def shaky(method, url, *args, **kwargs):
        if down[0] and method == 'GET' and url.endswith('gists/' + gist):
            raise sync.SyncError('HTTP 502', 502)
        return github(method, url, *args, **kwargs)
    monkeypatch.setattr(sync, 'http', shaky)
    asked = []
    with pytest.raises(sync.SyncError):
        sync.join_or_create(lambda attempt: asked.append(attempt) or '', asked.append)
    assert not asked and short.box.get('sync_code') == code
    down[0] = False
    assert sync.join_or_create(lambda attempt: asked.append(attempt) or '', asked.append) and not asked


def test_a_full_box_still_waits_between_two_tries(short, github, monkeypatch):
    from raketa import store
    monkeypatch.setattr(store, '_write', lambda path, data: (_ for _ in ()).throw(OSError(28, 'full')))
    short.clock[0] += 30000
    now = int(short.clock[0])
    assert sync.due(now) == 'pull'
    sync.run_due('pull')                                          # aucune erreur ne sort
    assert sync.due(now + 60) == '' and sync.due(now + 400) == 'pull'
