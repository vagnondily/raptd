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


# --- Mise à jour faite : prévenir, puis proposer de redémarrer -----------------------------------
# Kodi installe tout seul les nouvelles versions (mises à jour automatiques des extensions). Raketa
# Flow le remarque (versions installées comparées à celles vues la fois d'avant) et, quand rien
# ne joue, le dit et propose de redémarrer Raketa Flow : jamais pendant une vidéo ou une chaîne.

PENDING = 'raketa.updated'            # version installée pendant que Kodi tournait : redémarrage proposé
PENDING_FROM = 'raketa.updated.from'
ASKED = 'raketa.updated.asked'
POLL_EVERY = 300                      # le skin peut être mis à jour seul : versions relues toutes les 5 min
AFTER_PLAYBACK = 15                   # secondes de calme après une vidéo avant de poser la question


def _seen_path():
    return kodi.profile_path('versions.json')


def read_seen():
    import json
    try:
        with open(_seen_path(), 'r', encoding='utf-8') as handle:
            data = json.load(handle)
        return dict((k, v) for k, v in data.items() if k in IDS and v) if isinstance(data, dict) else {}
    except (IOError, OSError, ValueError):
        return {}


def write_seen(versions):
    from .store import _write
    _write(_seen_path(), dict((k, v) for k, v in versions.items() if v))


def current_versions():
    return dict((addon_id, installed_version(addon_id)) for addon_id in IDS)


def detect(seen, now, setup_done):
    """(avant, après) si Raketa Flow a changé de version depuis la dernière fois, sinon None.

    Rien de noté (versions d'avant 2.9.0, qui ne les notaient pas) : c'est une mise à jour si
    Raketa Flow était déjà installé et réglé, une première installation sinon."""
    if not seen:
        main = now.get(IDS[0]) or now.get(IDS[1])
        return ('', main) if setup_done and main else None
    newer = [k for k in IDS if now.get(k) and version_key(now[k]) > version_key(seen.get(k) or '0')]
    if not newer:
        return None
    top = max(newer, key=lambda k: version_key(now[k]))
    return (seen.get(top) or '', now[top])


def note_update(restarted, setup_done=None):
    """Service : versions installées comparées à celles notées. Une mise à jour faite pendant que
    Kodi tournait (service relancé par Kodi, ou skin mis à jour seul) attend une question
    « Redémarrer ? » ; une mise à jour déjà prise en compte par un démarrage de Kodi est
    seulement annoncée."""
    now = current_versions()
    if setup_done is None:
        setup_done = kodi.setting_bool('setup_done', False)
    seen = read_seen()
    if not seen:
        # Versions d'avant 2.9.0 : la dernière version lancée est notée par le suivi des arrêts.
        try:
            from . import crashwatch
            last = crashwatch.read_flag().get('version')
        except Exception:
            last = None
        if last:
            seen = dict((addon_id, last) for addon_id in IDS)
    change = detect(seen, now, setup_done)
    if now.get(IDS[0]) or now.get(IDS[1]):
        write_seen(now)
    if not change:
        return None
    before, after = change
    kodi.log('Raketa Flow mis à jour : %s -> %s%s' % (before or '?', after,
                                                       ' (pendant que Kodi tournait)' if restarted else ''))
    publish({})                                     # plus de « mise à jour disponible »
    if restarted:
        kodi.HOME.setProperty(PENDING_FROM, before)
        kodi.HOME.setProperty(PENDING, after)
    else:
        kodi.HOME.setProperty('raketa.updated.tell', after)
    return change


def poll_due(now=None):
    """Toutes les 5 min (fil de fond) : une mise à jour du skin seul ne relance pas le service."""
    now = now or time.time()
    try:
        last = float(kodi.HOME.getProperty('raketa.updated.polled') or 0)
    except ValueError:
        last = 0.0
    if now - last < POLL_EVERY:
        return None
    kodi.HOME.setProperty('raketa.updated.polled', str(now))
    return note_update(True)


def quiet(playing, modal, idle, since_playback, busy=False):
    """Moment où l'on peut parler de la mise à jour : rien ne joue (ni vidéo, ni chaîne, ni
    bande-annonce), pas de fenêtre ouverte (recherche des liens, fin de vidéo, installation…),
    télécommande posée quelques secondes, et un peu de calme après la dernière vidéo."""
    return not playing and not modal and not busy and idle >= 5 and since_playback >= AFTER_PLAYBACK


def news_text():
    """Nouveautés de la version installée (balise <news> de l'extension)."""
    try:
        path = os.path.join(xbmcvfs.translatePath(kodi.ADDON.getAddonInfo('path')), 'addon.xml')
        with open(path, 'r', encoding='utf-8') as handle:
            found = re.search(r'<news>(.*?)</news>', handle.read(), re.S)
    except (IOError, OSError):
        return ''
    if not found:
        return ''
    text = found.group(1).strip()
    # une version par paragraphe : « 2.9.0 : … 2.8.0 : … »
    return re.sub(r'\s+(?=\d+\.\d+\.\d+ : )', '[CR][CR]', text)


def restart_soft():
    """Redémarre Raketa Flow sans quitter Kodi : le service tourne déjà avec la nouvelle version
    (Kodi l'a relancé) et l'extension est relue à chaque ouverture ; il reste à recharger le skin."""
    kodi.log('Redémarrage de Raketa Flow après la mise à jour')
    kodi.notify(T(33220), ms=2500)
    xbmc.executebuiltin('Dialog.Close(all,true)')
    xbmc.executebuiltin('Action(reloadkeymaps)')
    if xbmc.getSkinDir() == 'skin.raketaflow':
        xbmc.executebuiltin('ReloadSkin()')


def ask_restart(after=None, before=None):
    """« Raketa Flow a été mis à jour » : Redémarrer / Plus tard (/ Nouveautés). Une seule fois."""
    after = after or kodi.HOME.getProperty(PENDING)
    if before is None:
        before = kodi.HOME.getProperty(PENDING_FROM)
    kodi.HOME.clearProperty(PENDING)
    kodi.HOME.clearProperty(PENDING_FROM)
    if not after or kodi.HOME.getProperty(ASKED) == after:
        return False                  # déjà demandé (installation lancée depuis Réglages, puis le service)
    kodi.HOME.setProperty(ASKED, after)
    message = T(33216) % (before, after) if before and before != after else T(33217) % after
    news = news_text()
    dialog = xbmcgui.Dialog()
    while True:
        # « Redémarrer » sélectionné d'office : OK suffit (quelques secondes, sans quitter Kodi).
        yes = getattr(xbmcgui, 'DLG_YESNO_YES_BTN', 11)
        if news:
            choice = dialog.yesnocustom(kodi.NAME, message, T(33219), nolabel=T(32985), yeslabel=T(33218),
                                        defaultbutton=yes)
        else:
            choice = 1 if dialog.yesno(kodi.NAME, message, nolabel=T(32985), yeslabel=T(33218),
                                       defaultbutton=yes) else 0
        if choice == 2:
            dialog.textviewer(T(33219) + ' — ' + kodi.NAME + ' ' + after, news)
            continue
        break
    if choice == 1:
        if kodi.playing():
            # Une vidéo est repartie sous la question (réseau revenu) : on ne la coupe pas, la
            # question reviendra quand rien ne joue.
            kodi.HOME.setProperty(PENDING, after)
            kodi.HOME.setProperty(PENDING_FROM, before or '')
            kodi.HOME.clearProperty(ASKED)
            kodi.log('Redémarrage après la mise à jour : reporté (une vidéo joue)')
            return False
        restart_soft()
        return True
    kodi.log('Redémarrage après la mise à jour : plus tard')
    return False


def tell_updated():
    """Mise à jour déjà prise en compte (Kodi a redémarré depuis) : juste l'annoncer."""
    version = kodi.HOME.getProperty('raketa.updated.tell')
    kodi.HOME.clearProperty('raketa.updated.tell')
    if version:
        kodi.notify(T(33221) % version, ms=6000)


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
    monitor = kodi.monitor()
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
    installed = installed_versions()
    todo = dict((k, v) for k, v in pending(remote, installed).items() if k in IDS)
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
    if not done:
        # Kodi finira de l'installer au prochain démarrage.
        xbmcgui.Dialog().ok(kodi.NAME, T(32984) % version)
        return False
    # Même question que pour une mise à jour faite par Kodi (le service n'en pose pas une seconde).
    before = (installed or {}).get('plugin.video.raketaflow') or ''
    note_update(False)
    kodi.HOME.clearProperty('raketa.updated.tell')
    ask_restart(version, before)
    return done
