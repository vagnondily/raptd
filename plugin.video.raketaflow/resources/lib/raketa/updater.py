# -*- coding: utf-8 -*-
"""« Une mise à jour est disponible » : Raketa Flow se met à jour sans passer par les menus de Kodi.

Le service compare les versions installées à celles du dépôt Raketa Flow (addons.xml sur GitHub).
S'il y a plus récent : une notification, une pastille sur Réglages et un bouton « Installer ».
L'installation passe d'abord par Kodi (dépôt Raketa Flow, installé s'il manque) ; si Kodi ne
l'a pas fait au bout d'un moment, Raketa Flow pose lui-même les nouveaux fichiers.
"""
import os
import re
import shutil
import time
import zipfile

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import kodi
from .kodi import T

BASE = 'https://raw.githubusercontent.com/vagnondily/raptd/main/'
INDEX = BASE + 'addons.xml'
REPO = 'repository.raketaflow'
# Ordre d'installation : l'extension d'abord (le skin en dépend), le skin ensuite.
IDS = ('plugin.video.raketaflow', 'skin.raketaflow')
CHECK_EVERY = 12 * 3600


def version_key(version):
    """« 2.10.1 » > « 2.9.3 » : comparaison nombre par nombre."""
    return tuple(int(part) for part in re.findall(r'\d+', version or '0')[:4])


def parse_index(text):
    """{id: version} pour chaque <addon> du fichier addons.xml."""
    found = {}
    for match in re.finditer(r'<addon\b[^>]*>', text or ''):
        tag = match.group(0)
        addon_id = re.search(r'\bid="([^"]+)"', tag)
        version = re.search(r'\bversion="([^"]+)"', tag)
        if addon_id and version:
            found[addon_id.group(1)] = version.group(1)
    return found


def pending(remote, installed):
    """Modules à mettre à jour : {id: (installée, disponible)}."""
    out = {}
    for addon_id in IDS + (REPO,):
        have, offer = installed.get(addon_id), remote.get(addon_id)
        if have and offer and version_key(offer) > version_key(have):
            out[addon_id] = (have, offer)
    return out


def _download(url, timeout=30):
    from .partners import _get
    return _get(url, timeout=timeout, limit=64 * 1024 * 1024)


def remote_versions():
    data = _download(INDEX + '?t=%d' % int(time.time() // 600))    # pas de vieille copie en cache
    return parse_index(data.decode('utf-8', 'replace') if isinstance(data, bytes) else data)


def installed_version(addon_id):
    if not kodi.has_addon(addon_id):
        return None
    try:
        return xbmcaddon.Addon(addon_id).getAddonInfo('version')
    except RuntimeError:          # désactivé
        return None


def installed_versions():
    return dict((addon_id, installed_version(addon_id)) for addon_id in IDS + (REPO,))


def publish(todo):
    """Pastille du skin (Réglages) et bouton « Installer la mise à jour »."""
    main = todo.get('plugin.video.raketaflow') or todo.get('skin.raketaflow')
    if main:
        kodi.HOME.setProperty('raketa.update', main[1])
    else:
        kodi.HOME.clearProperty('raketa.update')


def check(tell=True):
    """Service : au démarrage puis toutes les 12 h. Renvoie les modules à mettre à jour."""
    try:
        todo = pending(remote_versions(), installed_versions())
    except Exception as error:
        kodi.log('Mise à jour : dépôt injoignable (%s)' % error)
        return {}
    publish(todo)
    main = todo.get('plugin.video.raketaflow') or todo.get('skin.raketaflow')
    if main:
        kodi.log('Mise à jour disponible : %s' % ', '.join('%s %s -> %s' % (k, v[0], v[1]) for k, v in todo.items()))
        if tell and kodi.setting('update_told') != main[1]:
            kodi.set_setting('update_told', main[1])
            kodi.notify(T(32977) % main[1], ms=8000)
    return todo


def check_due():
    last = kodi.HOME.getProperty('raketa.update.checked')
    if last and time.time() - float(last) < CHECK_EVERY:
        return
    kodi.HOME.setProperty('raketa.update.checked', str(time.time()))
    check()


# --- Installation -----------------------------------------------------------------------------

def _addons_dir():
    return xbmcvfs.translatePath('special://home/addons/')


def _package_url(addon_id, version):
    return '%spackages/%s/%s-%s.zip' % (BASE, addon_id, addon_id, version)


def place_zip(data, addon_id, addons_dir, temp_dir):
    """Pose le contenu d'un zip d'extension dans addons/<id>, en remplaçant l'ancien dossier d'un
    coup (jamais de dossier à moitié copié si la box s'éteint pendant l'opération)."""
    work = os.path.join(temp_dir, 'raketa_update_%s' % addon_id)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    archive = os.path.join(work, 'package.zip')
    with open(archive, 'wb') as handle:
        handle.write(data)
    with zipfile.ZipFile(archive) as package:
        names = package.namelist()
        if not names or any(not n.startswith(addon_id + '/') or '..' in n for n in names):
            raise ValueError('zip inattendu pour %s' % addon_id)
        package.extractall(work)
    target = os.path.join(addons_dir, addon_id)
    old = target + '.old'
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(target):
        os.rename(target, old)
    shutil.move(os.path.join(work, addon_id), target)
    shutil.rmtree(old, ignore_errors=True)
    shutil.rmtree(work, ignore_errors=True)


def _wait_for(todo, seconds, dialog, start, end):
    monitor = xbmc.Monitor()
    waited = 0.0
    while waited < seconds and not monitor.abortRequested():
        if all(version_key(installed_version(k) or '0') >= version_key(v[1]) for k, v in todo.items()):
            return True
        dialog.update(start + int((end - start) * waited / seconds), T(32979))
        monitor.waitForAbort(1)
        waited += 1
    return False


def install():
    """Réglages > « Installer la mise à jour » (ou le bouton du skin)."""
    dialog = xbmcgui.DialogProgress()
    dialog.create(kodi.NAME, T(32978))
    try:
        remote = remote_versions()
    except Exception as error:
        dialog.close()
        xbmcgui.Dialog().ok(kodi.NAME, T(32982) % error)
        return False
    todo = dict((k, v) for k, v in pending(remote, installed_versions()).items() if k in IDS)
    if not todo:
        dialog.close()
        publish({})
        kodi.notify(T(32980) % (installed_version('plugin.video.raketaflow') or ''))
        return True
    kodi.log('Mise à jour : %s' % todo)
    # 1. Par Kodi : dépôt Raketa Flow à jour, puis mise à jour automatique de Kodi.
    if remote.get(REPO) and not kodi.has_addon(REPO):
        try:
            place_zip(_download(_package_url(REPO, remote[REPO])), REPO, _addons_dir(),
                      xbmcvfs.translatePath('special://temp/'))
            xbmc.executebuiltin('UpdateLocalAddons', True)
            xbmc.sleep(1500)
            kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': REPO, 'enabled': True})
        except Exception as error:
            kodi.log('Mise à jour : dépôt non installé (%s)' % error, xbmc.LOGWARNING)
    xbmc.executebuiltin('UpdateAddonRepos')
    done = _wait_for(todo, 30, dialog, 5, 45)
    # 2. Sinon, Raketa Flow pose les fichiers lui-même.
    if not done:
        temp = xbmcvfs.translatePath('special://temp/')
        for number, addon_id in enumerate(k for k in IDS if k in todo):
            have, offer = todo[addon_id]
            if version_key(installed_version(addon_id) or '0') >= version_key(offer):
                continue
            name = T(32983) if addon_id.startswith('skin.') else kodi.NAME
            dialog.update(50 + 20 * number, T(32981) % (name, offer))
            try:
                place_zip(_download(_package_url(addon_id, offer)), addon_id, _addons_dir(), temp)
            except Exception as error:
                dialog.close()
                kodi.log('Mise à jour de %s impossible : %s' % (addon_id, error), xbmc.LOGWARNING)
                xbmcgui.Dialog().ok(kodi.NAME, T(32982) % error)
                return False
        xbmc.executebuiltin('UpdateLocalAddons', True)
        done = _wait_for(todo, 20, dialog, 90, 99)
    dialog.close()
    publish({} if done else todo)
    version = todo.get('plugin.video.raketaflow', todo.get('skin.raketaflow'))[1]
    kodi.log('Mise à jour %s : %s' % (version, 'installée' if done else 'à finir au redémarrage'))
    if 'skin.raketaflow' in todo and xbmc.getSkinDir() == 'skin.raketaflow':
        xbmc.executebuiltin('ReloadSkin()')
    # Le service de l'extension garde l'ancien code jusqu'au prochain démarrage de Kodi.
    if xbmcgui.Dialog().yesno(kodi.NAME, T(32984) % version, nolabel=T(32985), yeslabel=T(32986)):
        xbmc.executebuiltin('Quit()')
    return done
