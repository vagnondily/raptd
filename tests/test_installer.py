# -*- coding: utf-8 -*-
"""Installateur (sans Kodi) : zip d'un dépôt dont le dossier ne porte pas l'id, fichiers __MACOSX,
chemins dangereux.  python3 -m pytest tests"""
import io
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))
from test_player_features import _fake_kodi_modules  # noqa: E402

_fake_kodi_modules()
from raketa import partners  # noqa: E402


def _zip(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        for name, text in entries:
            archive.writestr(name, text)
    return data.getvalue()


def _extract(data, addon_id):
    home = tempfile.mkdtemp()
    partners.xbmcvfs.translatePath = lambda path: home + '/'
    ok = partners._extract_addon(data, addon_id)
    return ok, os.path.join(home, addon_id)


def test_repo_zip_with_other_folder_name():
    """Le zip d'a4kSubtitles s'appelle a4kSubtitles-repository/ mais l'add-on est repository.a4ksubtitles."""
    data = _zip([('a4kSubtitles-repository/addon.xml', '<addon id="repository.a4ksubtitles" version="1.1.1"/>'),
                 ('a4kSubtitles-repository/icon.png', 'png'),
                 ('__MACOSX/a4kSubtitles-repository/._addon.xml', 'junk')])
    ok, target = _extract(data, 'repository.a4ksubtitles')
    assert ok
    assert sorted(os.listdir(target)) == ['addon.xml', 'icon.png']


def test_zip_of_another_addon_is_refused():
    data = _zip([('repository.other/addon.xml', '<addon id="repository.other" version="1.0"/>')])
    ok, _ = _extract(data, 'repository.vstream')
    assert not ok


def test_parent_paths_are_skipped():
    data = _zip([('repository.vstream/addon.xml', '<addon id="repository.vstream" version="0.0.6"/>'),
                 ('repository.vstream/../evil.py', 'x')])
    ok, target = _extract(data, 'repository.vstream')
    assert ok
    assert not os.path.exists(os.path.join(os.path.dirname(target), 'evil.py'))


def test_manifest_lists_vstream_repo_first():
    """vStream dépend de repository.vstream, que Kodi n'installe pas comme dépendance."""
    import json
    path = os.path.join(os.path.dirname(__file__), '..', 'partners.json')
    data = json.load(open(path, encoding='utf-8'))
    vstream = [a for a in data['addons'] if a['id'] == 'plugin.video.vstream'][0]
    assert vstream.get('needs_repo') and vstream['repo'] == 'repository.vstream'
    assert any(r['id'] == 'repository.vstream' for r in data['repositories'])
    bundled = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'partners.json')
    assert json.load(open(bundled, encoding='utf-8')) == data


def test_elementum_repo_comes_from_raketa_first():
    """Elementum s'installe sans navigateur : le zip copié dans le dépôt Raketa Flow passe avant GitHub."""
    import json
    root = os.path.join(os.path.dirname(__file__), '..')
    data = json.load(open(os.path.join(root, 'partners.json'), encoding='utf-8'))
    entry = [r for r in data['repositories'] if r['id'] == 'repository.elementumorg'][0]
    partners._get = lambda url, timeout=20: (_ for _ in ()).throw(IOError('hors ligne'))
    urls = list(partners.repo_zip_urls(entry))
    assert urls[0] == entry['mirror']
    prefix = 'https://raw.githubusercontent.com/vagnondily/raptd/main/'
    local = os.path.join(root, entry['mirror'][len(prefix):])
    assert entry['mirror'].startswith(prefix) and os.path.isfile(local)
    ok, target = _extract(open(local, 'rb').read(), 'repository.elementumorg')
    assert ok and os.path.isfile(os.path.join(target, 'service.py'))
