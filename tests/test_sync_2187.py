# -*- coding: utf-8 -*-
"""2.18.7 : le lien entre box ne se perd plus après une mise à jour.  python3 -m pytest tests"""
import json
import os
import time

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


def test_link_lost_from_the_settings_is_put_back(tmp_path, monkeypatch, github):
    notices, journal = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    before = dict((key, box.values.get(key, '')) for key in sync.LINK_KEYS)
    _wipe(box)
    assert not sync.linked()
    assert sync.keep_link()
    assert sync.linked() and dict((key, box.values.get(key, '')) for key in sync.LINK_KEYS) == before
    assert journal == ['T33455'] and notices == []
    sync.note_link('k1', LINK % 1)
    sync.push()                                               # le partage marche comme avant
    assert len(github.gists) == 1


def test_only_part_of_the_link_lost_is_put_back(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    key = box.values['sync_key']
    box.values['sync_key'] = ''
    box.values['sync_salt'] = ''
    assert sync.keep_link() and box.values['sync_key'] == key and sync.linked()


def test_service_check_puts_the_link_back_by_itself(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    _wipe(box)
    monkeypatch.setattr(sync, '_KEPT', [0.0])
    sync.due(now=int(time.time()))                            # appelé toutes les 10 s par le service
    assert sync.linked()


def test_a_box_unlinked_on_purpose_stays_unlinked(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    sync.unlink()
    assert not sync.keep_link() and not sync.linked()
    _wipe(box)
    assert not sync.keep_link() and not sync.linked()


def test_box_linked_before_the_copy_gets_one(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    os.remove(sync._link_path())                              # box reliée avec une version d'avant
    assert not sync.keep_link()
    saved = json.load(open(sync._link_path()))
    assert saved['sync_token'] == 'tok-a' and saved['sync_key'] == box.values['sync_key']
    _wipe(box)
    assert sync.keep_link() and sync.linked()


def test_link_is_not_touched_while_the_settings_window_is_open(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    from raketa import kodi
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    _wipe(box)
    monkeypatch.setattr(kodi, 'settings_window_open', lambda: True)
    assert not sync.keep_link() and not sync.linked()


def test_a_lost_code_never_unlinks_the_box(tmp_path, monkeypatch, github):
    notices, _ = _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    box.values['sync_salt'] = ''                                 # clé illisible pour la box
    monkeypatch.setattr(sync, 'linked', lambda: True)
    sync.run_due('push')
    monkeypatch.undo()
    assert box.values['sync_token'] == 'tok-a' and box.values['sync_salt'] and notices == []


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
    box.values['sync_gist'] = 'g9'                              # gist d'un autre partage
    sync.run_due('pull')
    assert notices == [] and box.values['sync_gist'] == 'g1' and sync.linked()
    assert sync.shared_link('k1')


def test_lost_gist_prefers_the_one_sealed_with_this_code(tmp_path, monkeypatch, github):
    _quiet(monkeypatch)
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github)
    other_key = sync.derive_key('111122223333', b'x' * 16)
    github.gists = dict([('g0', sync.encode(sync.empty(), other_key, b'x' * 16))] + list(github.gists.items()))
    github.etags['g0'] = 'e1'
    box.values['sync_gist'] = ''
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
    real_mirror = sync._mirror
    monkeypatch.setattr(sync, '_mirror', lambda key, value: order.append('copy') or real_mirror(key, value))
    real_put = sync.settings._raw_put
    monkeypatch.setattr(sync.settings, '_raw_put', lambda key, value: order.append('setting') or real_put(key, value))
    sync.settings.put('sync_token', '')
    assert order == ['copy', 'setting']           # copie vidée d'abord : keep_link ne relie pas à nouveau
    _Disk.values = {'sync_token': 'gho_OLD', 'sync_key': 'K'}      # fenêtre annulée
    window[0] = False
    kodi.apply_pending(now=200)
    assert kodi.apply_pending(now=203) and _Disk.values['sync_token'] == ''
