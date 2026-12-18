#!/usr/bin/env python3
"""Construit le dépôt Kodi de Raketa Flow à partir des dossiers des extensions.

Produit :
  packages/<id>/<id>-<version>.zip    (+ icône et fanart pour l'affichage dans Kodi)
  addons.xml et addons.xml.md5        (index lu par Kodi)
  repository.raketaflow-<version>.zip (à installer « depuis un fichier zip »)

Usage : python3 tools/build_repo.py
Les zips sont reproductibles (dates fixes, ordre trié) : un fichier inchangé donne le même zip.
"""
import hashlib
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGES = os.path.join(ROOT, 'packages')
ADDONS = ['skin.raketaflow', 'plugin.video.raketaflow', 'repository.raketaflow']
REPOSITORY = 'repository.raketaflow'
# Copies de modules du dépôt officiel de Kodi (dépendances de vStream), voir mirror/README.md.
MIRROR = 'mirror'
# Modules compilés pour Kodi sur TV LG (webOS, armv7 softfp), voir webos/README.md.
# Leur addon.xml ne vise que <platform>linux-armv7</platform> : Kodi sur Android les ignore.
WEBOS = 'webos'
SKIP_DIRS = {'__pycache__', '.git', '.idea', '.vscode'}
SKIP_FILES = {'.DS_Store', 'Thumbs.db'}
FIXED_DATE = (2020, 1, 1, 0, 0, 0)


def source_dir(addon_id):
    for extra in (MIRROR, WEBOS):
        folder = os.path.join(ROOT, extra, addon_id)
        if os.path.isdir(folder):
            return folder
    return os.path.join(ROOT, addon_id)


def _addons_in(name):
    folder = os.path.join(ROOT, name)
    if not os.path.isdir(folder):
        return []
    return sorted(d for d in os.listdir(folder) if os.path.isfile(os.path.join(folder, d, 'addon.xml')))


def mirrored_addons():
    return _addons_in(MIRROR)


def webos_addons():
    return _addons_in(WEBOS)


def manifest(addon_id):
    path = os.path.join(source_dir(addon_id), 'addon.xml')
    with open(path, 'r', encoding='utf-8') as handle:
        text = handle.read()
    root = ET.fromstring(text.encode('utf-8'))
    if root.get('id') != addon_id:
        sys.exit('%s : l’id du addon.xml (%s) ne correspond pas au dossier' % (addon_id, root.get('id')))
    return root.get('version'), text, root


def addon_files(addon_id):
    base = source_dir(addon_id)
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith('.'))
        for name in sorted(files):
            if name in SKIP_FILES or name.endswith(('.pyc', '.pyo')):
                continue
            full = os.path.join(folder, name)
            yield full, os.path.join(addon_id, os.path.relpath(full, base)).replace(os.sep, '/')


def build_zip(addon_id, version):
    target = os.path.join(PACKAGES, addon_id)
    os.makedirs(target, exist_ok=True)
    for old in os.listdir(target):
        if old.startswith(addon_id + '-') and old.endswith('.zip'):
            os.remove(os.path.join(target, old))
    path = os.path.join(target, '%s-%s.zip' % (addon_id, version))
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for full, arcname in addon_files(addon_id):
            info = zipfile.ZipInfo(arcname, FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            # Bibliothèque des modules compilés (webos/) : gardée exécutable, comme dans les zips officiels.
            shared_lib = re.search(r'\.so(\.[0-9.]+)?$', arcname) is not None
            info.external_attr = (0o755 if shared_lib else 0o644) << 16
            with open(full, 'rb') as handle:
                archive.writestr(info, handle.read())
    return path


def copy_assets(addon_id, root):
    """Icône et fanart à côté du zip : Kodi les affiche avant l'installation."""
    assets = root.find('.//assets')
    names = [node.text for node in assets] if assets is not None else []
    for rel in names:
        if not rel:
            continue
        source = os.path.join(source_dir(addon_id), rel)
        if os.path.isfile(source):
            destination = os.path.join(PACKAGES, addon_id, rel)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            shutil.copyfile(source, destination)


def main():
    entries = []
    mirrored, webos = mirrored_addons(), webos_addons()
    both = set(mirrored) & set(webos)
    if both:
        sys.exit('%s : à la fois dans %s/ et %s/' % (', '.join(sorted(both)), MIRROR, WEBOS))
    for addon_id in ADDONS + mirrored + webos:
        version, text, root = manifest(addon_id)
        path = build_zip(addon_id, version)
        copy_assets(addon_id, root)
        entries.append(re.sub(r'^\s*<\?xml[^>]*\?>\s*', '', text).strip())
        print('%-26s %-8s %s' % (addon_id, version, os.path.relpath(path, ROOT)))

    index = '<?xml version="1.0" encoding="UTF-8"?>\n<addons>\n%s\n</addons>\n' % '\n'.join(entries)
    with open(os.path.join(ROOT, 'addons.xml'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(index)
    with open(os.path.join(ROOT, 'addons.xml.md5'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(hashlib.md5(index.encode('utf-8')).hexdigest() + '\n')

    repo_version = manifest(REPOSITORY)[0]
    for old in os.listdir(ROOT):
        if old.startswith(REPOSITORY + '-') and old.endswith('.zip'):
            os.remove(os.path.join(ROOT, old))
    shutil.copyfile(os.path.join(PACKAGES, REPOSITORY, '%s-%s.zip' % (REPOSITORY, repo_version)),
                    os.path.join(ROOT, '%s-%s.zip' % (REPOSITORY, repo_version)))
    zip_name = '%s-%s.zip' % (REPOSITORY, repo_version)
    page = ('<!doctype html>\n<html lang="fr">\n'
            '<head><meta charset="utf-8"><title>Raketa Flow — dépôt Kodi</title></head>\n'
            '<body>\n<a href="%s">%s</a><br>\n</body>\n</html>\n') % (zip_name, zip_name)
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(page)      # page lue par Kodi quand on ajoute la source https://…/raptd/
    print('addons.xml, addons.xml.md5, index.html et %s à jour' % zip_name)


if __name__ == '__main__':
    main()
