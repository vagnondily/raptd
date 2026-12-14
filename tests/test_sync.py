# -*- coding: utf-8 -*-
"""Partage entre box par un gist GitHub chiffré : connexion par code, code de partage, fusion,
liens d'une autre box lancés sans recherche.  python3 -m pytest tests"""
import json
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'plugin.video.raketaflow', 'resources', 'lib'))
from test_player_features import _fake_kodi_modules  # noqa: E402
_fake_kodi_modules()

import pytest  # noqa: E402

from raketa import hoststats, sync  # noqa: E402

LINK = 'plugin://plugin.video.vstream/?function=play&site=coflix&id=%d'
TORRENT = 'plugin://plugin.video.elementum/play?tmdb=1&uri=magnet%3A%3Fxt%3Durn%3Abtih%3AABC'


class FakeGitHub(object):
    """github.com (connexion par code) et api.github.com (gists), en mémoire."""

    def __init__(self):
        self.gists = {}
        self.etags = {}
        self.calls = []
        self.pending = {}
        self.tokens = {'tok-a': 'moi', 'tok-b': 'moi'}
        self.next_token = 'tok-a'
        self.revoked = set()

    def __call__(self, method, url, data=None, headers=None, form=False, timeout=15):
        headers = headers or {}
        self.calls.append((method, url))
        if url == sync.DEVICE_URL:
            assert data['scope'] == 'gist' and data['client_id'] == 'Iv1.raketa'
            self.pending['dev'] = ['authorization_pending', 'slow_down']
            return 200, {'device_code': 'dev', 'user_code': 'WXYZ-1234', 'interval': 0, 'expires_in': 900,
                         'verification_uri': 'https://github.com/login/device'}, {}
        if url == sync.TOKEN_URL:
            steps = self.pending.get(data['device_code'])
            if steps:
                return 200, {'error': steps.pop(0)}, {}
            return 200, {'access_token': self.next_token, 'token_type': 'bearer', 'scope': 'gist'}, {}
        token = headers.get('Authorization', '').replace('Bearer ', '')
        if token not in self.tokens or token in self.revoked:
            return 401, {'message': 'Bad credentials'}, {}
        path = url[len(sync.API):]
        if path == 'user':
            return 200, {'login': self.tokens[token]}, {}
        if path.startswith('gists?'):
            return 200, [{'id': gid, 'files': {sync.FILE: {}}} for gid in self.gists], {}
        if path == 'gists' and method == 'POST':
            assert data['public'] is False                       # gist secret, jamais public
            gid = 'g%d' % (len(self.gists) + 1)
            self.gists[gid] = data['files'][sync.FILE]['content']
            self.etags[gid] = 'e1'
            return 201, {'id': gid}, {'etag': 'e1'}
        gid = path.split('/')[1]
        if gid not in self.gists:
            return 404, {'message': 'Not Found'}, {}
        if method == 'GET':
            if headers.get('If-None-Match') == self.etags[gid]:
                return 304, None, {'etag': self.etags[gid]}
            return 200, {'id': gid, 'files': {sync.FILE: {'content': self.gists[gid]}}}, {'etag': self.etags[gid]}
        if method == 'PATCH':
            self.gists[gid] = data['files'][sync.FILE]['content']
            self.etags[gid] = 'e%d' % (int(self.etags[gid][1:]) + 1)
            return 200, {'id': gid}, {'etag': self.etags[gid]}
        raise AssertionError((method, url))


class Box(object):
    """Une box : ses réglages et ses fichiers ; `use()` fait d'elle la box courante de sync."""

    def __init__(self, tmp, name):
        self.values = {'sync_client_id': 'Iv1.raketa'}
        self.folder = os.path.join(str(tmp), name)
        self.props = {}

    def get(self, key):
        return self.values.get(key, '')

    def put(self, key, value):
        self.values[key] = value or ''

    def use(self, monkeypatch):
        monkeypatch.setattr(sync, 'settings', self)
        monkeypatch.setattr(sync, '_paths', lambda: (os.path.join(self.folder, 'shared.json'),
                                                     os.path.join(self.folder, 'meta.json')))
        monkeypatch.setattr(sync, '_local_hosts', lambda: {})
        sync._MEMO.clear()
        return self


@pytest.fixture
def github(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(sync, 'http', fake)
    monkeypatch.setattr(sync, 'KDF_ROUNDS', 1000)               # rapide pour les tests
    monkeypatch.setattr(sync, '_mark_dirty', lambda now: sync._save_meta(dirty=now))
    return fake


def _login(box, monkeypatch, github, codes=(), told=None, reset=False):
    box.use(monkeypatch)
    start = sync.start_login()
    assert start['code'] == 'WXYZ-1234'
    answers = []
    while True:
        answer = sync.poll_login(start)
        answers.append(answer)
        if answer is True:
            break
    assert answers == [False, 'slow', True]                     # on attend que le code soit tapé
    told = told if told is not None else []
    codes = list(codes)
    return sync.join_or_create(lambda attempt: codes.pop(0) if codes else '', told.append,
                               reset_ok=lambda: reset)


def test_first_box_creates_an_encrypted_gist_and_gives_a_code(tmp_path, monkeypatch, github):
    told = []
    box = Box(tmp_path, 'a')
    assert _login(box, monkeypatch, github, told=told)
    assert len(told) == 1 and len(sync.clean_code(told[0])) == 12
    assert sync.show_code(told[0]).count('-') == 2
    assert box.values['sync_gist'] == 'g1' and sync.linked()
    sync.note_link('ep:tmdb66732:1:1', LINK % 1, {'host': 'uqload', 'lang': 'vf', 'height': 1080, 'hdr': True})
    sync.push()
    stored = github.gists['g1']
    assert 'vstream' not in stored and 'uqload' not in stored     # illisible sur GitHub
    assert json.loads(stored)['format'] == sync.SEALED
    assert 'tok-a' not in stored and told[0] not in stored         # ni la clé d'accès ni le code


def test_second_box_types_the_code_and_launches_the_link_without_search(tmp_path, monkeypatch, github):
    told = []
    first = Box(tmp_path, 'a')
    _login(first, monkeypatch, github, told=told)
    sync.note_link('movie:tmdb438631:2021', LINK % 7, {'host': 'voe', 'lang': 'multi', 'height': 2160, 'hdr': True})
    sync.push()
    github.next_token = 'tok-b'
    second = Box(tmp_path, 'b')
    # Un mauvais code, puis le bon : la box rejoint le même gist (pas de second gist).
    assert _login(second, monkeypatch, github, codes=['111122223333', told[0]])
    assert len(github.gists) == 1 and second.values['sync_gist'] == 'g1'
    assert second.values['sync_code'] == told[0]
    assert sync.pull(force=True) is False                        # rien de plus à renvoyer
    shared = sync.shared_link('movie:tmdb438631:2021')
    assert shared == {'path': LINK % 7, 'info': {'host': 'voe', 'lang': 'multi', 'height': 2160, 'hdr': True}}


def test_wrong_code_three_times_leaves_the_box_unlinked(tmp_path, monkeypatch, github):
    _login(Box(tmp_path, 'a'), monkeypatch, github)
    github.next_token = 'tok-b'
    second = Box(tmp_path, 'b')
    assert not _login(second, monkeypatch, github, codes=['1', '22', '333'])
    assert not second.values.get('sync_key')


def test_forgotten_code_can_restart_sharing_and_other_boxes_are_told(tmp_path, monkeypatch, github):
    told = []
    first = Box(tmp_path, 'a')
    _login(first, monkeypatch, github, told=told)
    sync.note_link('k1', LINK % 1)
    sync.push()
    github.next_token = 'tok-b'
    second = Box(tmp_path, 'b')
    told_b = []
    assert _login(second, monkeypatch, github, codes=['9', '9', '9'], told=told_b, reset=True)
    assert told_b and told_b[0] != told[0]                       # nouveau code donné
    notices = []
    first.use(monkeypatch)
    from raketa import kodi
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: notices.append(text))
    monkeypatch.setattr(kodi, 'T', lambda n: 'T%d' % n)
    sync.run_due('pull')
    assert not sync.linked() and notices == ['T33351']         # l'autre box doit être reliée à nouveau


def test_both_boxes_learn_and_nothing_is_lost(tmp_path, monkeypatch, github):
    told = []
    first = Box(tmp_path, 'a')
    _login(first, monkeypatch, github, told=told)
    github.next_token = 'tok-b'
    second = Box(tmp_path, 'b')
    _login(second, monkeypatch, github, codes=[told[0]])
    # Chacune apprend un titre différent, puis envoie (la seconde sans avoir relu avant).
    first.use(monkeypatch)
    sync.note_link('k-a', LINK % 1)
    second.use(monkeypatch)
    sync.note_link('k-b', LINK % 2)
    sync.note_bad('k-c', 't:DEADBEEF')
    sync.note_torrent('k-d', {'play': TORRENT, 'label': '1080p · MULTI', 'hash': 'ABC', 'seeds': 40})
    first.use(monkeypatch)
    sync.push()
    second.use(monkeypatch)
    sync.push()                                                  # relit le gist avant d'écrire
    first.use(monkeypatch)
    sync.pull(force=True)
    assert sync.shared_link('k-a') and sync.shared_link('k-b')
    assert sync.shared_bad('k-c') == {'t:DEADBEEF'}
    assert sync.shared_torrent('k-d')['hash'] == 'ABC'


def test_dead_shared_link_is_dropped_for_every_box(tmp_path, monkeypatch, github):
    told = []
    first = Box(tmp_path, 'a')
    _login(first, monkeypatch, github, told=told)
    sync.note_link('k1', LINK % 1)
    sync.push()
    github.next_token = 'tok-b'
    second = Box(tmp_path, 'b')
    _login(second, monkeypatch, github, codes=[told[0]])
    sync.pull(force=True)
    assert sync.shared_link('k1')
    sync.drop_link('k1')                                         # ne démarre plus sur cette box
    assert sync.shared_link('k1') is None
    sync.push()
    first.use(monkeypatch)
    sync.pull(force=True)
    assert sync.shared_link('k1') is None


def test_unchanged_gist_is_not_downloaded_again(tmp_path, monkeypatch, github):
    _login(Box(tmp_path, 'a'), monkeypatch, github)
    sync.pull(force=True)
    github.calls[:] = []
    assert sync.pull() is False
    assert github.calls == [('GET', sync.API + 'gists/g1')]      # réponse 304 : rien de neuf


def test_revoked_access_unlinks_quietly(tmp_path, monkeypatch, github):
    box = Box(tmp_path, 'a')
    _login(box, monkeypatch, github)
    github.revoked.add('tok-a')
    from raketa import kodi
    notices = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: notices.append(text))
    monkeypatch.setattr(kodi, 'T', lambda n: 'T%d' % n)
    sync.run_due('pull')
    assert not box.values['sync_token'] and notices == ['T33340']


def test_only_vstream_and_elementum_links_are_accepted_from_the_gist():
    data = sync._clean({'links': {'a': {'path': 'plugin://script.evil/?x', 'at': 5},
                                  'b': {'path': 'http://example.com/v.mp4', 'at': 5},
                                  'c': {'path': LINK % 3, 'at': 5, 'info': {'host': 'voe', 'x': {'n': 1}}},
                                  'd': 'nonsense'},
                        'torrents': {'t': {'entry': {'play': 'plugin://plugin.program.x/'}, 'at': 5},
                                     'u': {'entry': {'play': TORRENT, 'label': 'ok'}, 'at': 5}},
                        'bad': {'k': {'x': 'not a time', 'y': 9}}, 'hosts': 'weird'})
    assert list(data['links']) == ['c'] and data['links']['c']['info'] == {'host': 'voe'}
    assert list(data['torrents']) == ['u']
    assert data['bad'] == {'k': {'y': 9}} and data['hosts'] == {}


def test_merge_keeps_the_newest_and_caps_sizes(monkeypatch):
    now = 10 ** 9
    old = {'links': {'k': {'path': LINK % 1, 'at': now - 100}}}
    new = {'links': {'k': {'path': LINK % 2, 'at': now - 10}}}
    assert sync.merge(old, new, now)['links']['k']['path'] == LINK % 2
    assert sync.merge(new, old, now)['links']['k']['path'] == LINK % 2
    stale = {'links': {'k': {'path': LINK % 1, 'at': now - sync.LINK_MAX_AGE - 1}}}
    assert sync.merge(stale, {}, now)['links'] == {}
    monkeypatch.setattr(sync, 'LINKS_MAX', 3)
    many = {'links': dict(('k%d' % i, {'path': LINK % i, 'at': now - i}) for i in range(10))}
    assert sorted(sync.merge(many, {}, now)['links']) == ['k0', 'k1', 'k2']


def test_encryption_refuses_a_wrong_code_and_tampering():
    salt = b'0123456789abcdef'
    key = sync.derive_key('123412341234', salt)
    data = sync.note(sync.empty(), 'links', 'k', {'path': LINK % 1}, now=10 ** 9)
    text = sync.seal(data, key, salt)
    assert sync.unseal(text, key)['links']['k']['path'] == LINK % 1
    with pytest.raises(sync.CodeError):
        sync.unseal(text, sync.derive_key('999999999999', salt))
    doc = json.loads(text)
    raw = bytearray(__import__('base64').b64decode(doc['data']))
    raw[20] ^= 1
    doc['data'] = __import__('base64').b64encode(bytes(raw)).decode('ascii')
    with pytest.raises(sync.CodeError):
        sync.unseal(json.dumps(doc), key)
    assert sync.unseal('', key) == sync.empty()                 # gist vide : rien à lire


def test_big_shares_stay_under_the_gist_limit(monkeypatch):
    monkeypatch.setattr(sync, 'SIZE_MAX', 6000)
    salt = os.urandom(16)
    key = sync.derive_key('123412341234', salt)
    data = sync.empty()
    for i in range(400):
        data['links']['k%d' % i] = {'path': LINK % i + '&r=' + os.urandom(20).hex(), 'info': {}, 'at': 10 ** 9 + i}
    text = sync.encode(data, key, salt)
    assert len(text) <= 6000
    kept = sync.unseal(text, key)['links']
    assert 0 < len(kept) < 400 and 'k399' in kept               # les plus récents restent


def test_other_boxes_fill_in_hosts_this_box_barely_knows(monkeypatch):
    local = {'voe': {'ok': 1.0, 'fail': 0.0, 'start': 4.0, 'tries': 1, 'at': 5}}
    shared = {'voe': {'ok': 0.2, 'fail': 4.0, 'start': 0.0, 'tries': 6, 'at': 9},
              'uqload': {'ok': 3.0, 'fail': 0.0, 'start': 3.0, 'tries': 3, 'at': 9}}
    merged = sync.fill_hosts(local, shared)
    assert merged['voe']['tries'] == 6 and hoststats.unreliable(merged, 'voe')
    assert merged['uqload']['start'] == 3.0
    assert sync.fill_hosts({'voe': dict(local['voe'], tries=9)}, shared)['voe']['tries'] == 9


def test_a_link_already_shared_is_not_sent_again(tmp_path, monkeypatch, github):
    _login(Box(tmp_path, 'a'), monkeypatch, github)
    sync.note_link('k', LINK % 1)
    sync.push()
    assert sync._meta().get('dirty') == 0
    sync.note_link('k', LINK % 1)                                # même lien, relu cette semaine
    assert sync._meta().get('dirty') == 0
    sync.note_link('k', LINK % 2)                                # autre lien : à renvoyer
    assert sync._meta().get('dirty')


def test_service_waits_a_little_before_sending(tmp_path, monkeypatch, github):
    _login(Box(tmp_path, 'a'), monkeypatch, github)
    from raketa import kodi

    class Home(object):
        def getProperty(self, name):
            return ''
    monkeypatch.setattr(kodi, 'HOME', Home())
    sync._save_meta(pulled_at=1000, dirty=0)
    assert sync.due(now=1000 + 60) == ''
    assert sync.due(now=1000 + sync.PULL_EVERY) == 'pull'
    assert sync.due(now=1000 + sync.PULL_EVERY, playing=True) == ''   # pas pendant une vidéo
    sync._save_meta(dirty=5000, pulled_at=5000)
    assert sync.due(now=5005) == ''
    assert sync.due(now=5000 + sync.PUSH_DELAY) == 'push'


# --- Lecture : le lien d'une autre box part sans recherche ---------------------------------------

class _QuietPlayer(object):
    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def _player(monkeypatch):
    if not isinstance(sys.modules['xbmc'].__dict__.get('Player'), type):
        sys.modules['xbmc'].Player = _QuietPlayer
    from raketa import player
    monkeypatch.setattr(player, 'bad_sources', lambda key, cache=None: set(BAD.get(key, ())))
    return player


BAD = {}


def test_shared_link_is_used_unless_marked_bad(monkeypatch):
    player = _player(monkeypatch)
    monkeypatch.setattr(sync, 'shared_link', lambda key: {'path': LINK % 4, 'info': {'host': 'voe'}})
    assert player._shared_link('k')['path'] == LINK % 4
    BAD['k'] = {LINK % 4}
    try:
        assert player._shared_link('k') is None
    finally:
        BAD.clear()


def test_next_episode_uses_a_shared_link_and_drops_it_when_dead(monkeypatch):
    player = _player(monkeypatch)
    from raketa import downloads

    class Resumes(object):
        def get(self, key):
            return {}

        def update(self, key, **fields):
            raise AssertionError('le lien partagé ne touche pas la reprise de la box')
    monkeypatch.setattr(player, 'resume_store', lambda: Resumes())
    monkeypatch.setattr(downloads, 'local_file', lambda key: None)
    monkeypatch.setattr(player.kodi, 'setting_bool', lambda key, default=False: True)
    monkeypatch.setattr(player, 'T', lambda n: 'T%d' % n)
    monkeypatch.setattr(sync, 'shared_link', lambda key: {'path': LINK % 5, 'info': {'host': 'voe'}})
    dropped = []
    monkeypatch.setattr(sync, 'drop_link', dropped.append)
    cand = player._instant_source('ep:1:1:2')
    assert cand['path'] == LINK % 5 and cand['shared'] and cand['host'] == 'voe'
    player._forget_instant('ep:1:1:2', cand)
    assert dropped == ['ep:1:1:2']


def _elementum_env(monkeypatch, player, plays):
    from raketa import perf, setup
    monkeypatch.setattr(player, 'elementum_url', lambda info: 'plugin://plugin.video.elementum/library/x')
    monkeypatch.setattr(player.kodi, 'setting_int', lambda key, default=0: 0)
    monkeypatch.setattr(player.torrents, 'not_released', lambda info: False)
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, 'clear_loading', lambda: None)
    monkeypatch.setattr(player, '_hide_kodi_failure', lambda *a: None)
    monkeypatch.setattr(player, 'T', lambda n: 'T%d' % n)
    monkeypatch.setattr(perf, 'elementum_wake', lambda should_stop=None: True)
    monkeypatch.setattr(setup, 'apply_elementum_rules', lambda: False)
    monkeypatch.setattr(player, '_play_torrents',
                        lambda handle, entries, info, resume_at=0, state=None: plays.append((handle, entries)) or
                        entries[0].get('works', False))


def test_shared_torrent_skips_the_burst_search(monkeypatch):
    player = _player(monkeypatch)
    plays, searched = [], []
    _elementum_env(monkeypatch, player, plays)
    monkeypatch.setattr(sync, 'shared_torrent', lambda key: {'play': TORRENT, 'hash': 'ABC', 'works': True})
    monkeypatch.setattr(player, '_torrent_search', lambda info, dialog: searched.append(1) or 'stop')
    assert player.try_elementum(7, {'key': 'k', 'title': 'Dune', 'kind': 'movie'}) is True
    assert searched == [] and plays == [(7, [{'play': TORRENT, 'hash': 'ABC', 'works': True}])]


def test_dead_shared_torrent_falls_back_to_the_search(monkeypatch):
    player = _player(monkeypatch)
    plays, searched, dropped = [], [], []
    _elementum_env(monkeypatch, player, plays)
    monkeypatch.setattr(sync, 'shared_torrent', lambda key: {'play': TORRENT, 'hash': 'ABC'})
    monkeypatch.setattr(sync, 'drop_torrent', dropped.append)
    monkeypatch.setattr(player, '_torrent_search', lambda info, dialog: searched.append(1) or 'stop')
    state = {}
    assert player.try_elementum(7, {'key': 'k', 'title': 'Dune', 'kind': 'movie'}, state=state) is False
    assert plays[0][0] == 7 and dropped == ['k'] and searched == [1]   # puis recherche normale
    assert state.get('told')                                           # (arrêtée ici par le test)


def test_shared_torrent_alone_never_starts_the_burst_search(monkeypatch):
    player = _player(monkeypatch)
    plays, searched = [], []
    _elementum_env(monkeypatch, player, plays)
    monkeypatch.setattr(sync, 'shared_torrent', lambda key: {'play': TORRENT, 'hash': 'ABC'})
    monkeypatch.setattr(sync, 'drop_torrent', lambda key: None)
    monkeypatch.setattr(player, '_torrent_search', lambda info, dialog: searched.append(1) or [])
    state = {}
    assert player.try_elementum(-1, {'key': 'k', 'title': 'Dune', 'kind': 'movie'}, state=state,
                                search=False) is False
    assert len(plays) == 1 and searched == []          # la recherche vStream prend le relais


def test_shared_vstream_link_must_have_plain_names():
    # vStream exécute son paramètre « function » : un lien piégé venant du gist est refusé.
    from raketa import sync
    good = 'plugin://plugin.video.vstream/?site=cHosterGui&function=play&sMediaUrl=x'
    bad = ('plugin://plugin.video.vstream/?site=cHosterGui'
           '&function=play%28%29%3Bimport%20os%3Bos.system%28%22x%22%29')
    twice = 'plugin://plugin.video.vstream/?site=cHosterGui&function=play&function=boom'
    data = {'links': {'a': {'path': good, 'at': 100}, 'b': {'path': bad, 'at': 100},
                      'c': {'path': twice, 'at': 100}}}
    kept = sync._clean(data)['links']
    assert list(kept) == ['a']
    assert sync._safe_link(good) and not sync._safe_link(bad) and not sync._safe_link(twice)


def test_github_app_is_built_in(monkeypatch):
    # L'appli GitHub de Raketa Flow est intégrée : aucune box n'a à demander son identifiant.
    from raketa import sync

    class Empty(object):
        def get(self, key):
            return ''

    assert sync.CLIENT_ID.startswith('Ov23li') and len(sync.CLIENT_ID) == 20
    monkeypatch.setattr(sync, 'settings', Empty())
    assert sync.client_id() == sync.CLIENT_ID
