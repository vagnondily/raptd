# -*- coding: utf-8 -*-
"""« Une mise à jour est disponible » : Raketa Flow se met à jour sans passer par les menus de Kodi.

Le service compare les versions installées à celles du dépôt Raketa Flow (addons.xml sur GitHub).
S'il y a plus récent : une notification, une pastille sur Réglages et un bouton « Installer ».
L'installation passe d'abord par Kodi (dépôt Raketa Flow, installé s'il manque) ; si Kodi ne
l'a pas fait au bout d'un moment, Raketa Flow pose lui-même les nouveaux fichiers.
"""
import json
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
RECHECK_PENDING = 3600                # une version attend : revue toutes les heures (Kodi relancé)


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


def _read_addons():
    """Kodi relit ses extensions ; on attend qu'il connaisse notre dépôt, sans retenir les autres scripts."""
    from .partners import installed
    xbmc.executebuiltin('UpdateLocalAddons')
    for _ in range(20):
        if kodi.monitor().waitForAbort(0.5) or installed(REPO):
            return


def installed_versions():
    return dict((addon_id, installed_version(addon_id)) for addon_id in IDS + (REPO,))


def publish(todo):
    """Pastille du skin (Réglages) et bouton « Installer la mise à jour »."""
    main = todo.get('plugin.video.raketaflow') or todo.get('skin.raketaflow')
    if main:
        kodi.HOME.setProperty('raketa.update', main[1])
    else:
        kodi.HOME.clearProperty('raketa.update')


def check(tell=True, now=None):
    """Service : au démarrage puis toutes les 12 h (toutes les heures quand une version attend).
    Renvoie les modules à mettre à jour.

    Mise à jour automatique (réglage « self_update », activé d'office) : Kodi est relancé sur le
    dépôt Raketa Flow et installe la nouvelle version tout seul ; le service, relancé par Kodi,
    propose ensuite de redémarrer quand rien ne joue. « Disponible : Réglages › Installer » n'est
    dit que si Kodi ne l'a toujours pas installée au bout de TELL_AFTER."""
    now = now or time.time()
    try:
        remote = remote_versions()
        todo = pending(remote, installed_versions())
    except Exception as error:
        kodi.log('Mise à jour : dépôt injoignable (%s)' % error)
        return {}
    publish(todo)
    main = todo.get('plugin.video.raketaflow') or todo.get('skin.raketaflow')
    if not main:
        kodi.HOME.clearProperty(SINCE)
        return todo
    kodi.log('Mise à jour disponible : %s' % ', '.join('%s %s -> %s' % (k, v[0], v[1]) for k, v in todo.items()))
    waited = _waiting_since(main[1], now)
    if auto_enabled():
        ensure_auto_update()
        ensure_repo(remote)
        nudge(now)
        if waited < TELL_AFTER:
            return todo
    if tell and kodi.setting('update_told') != main[1]:
        kodi.set_setting('update_told', main[1])
        kodi.notify(T(32977) % main[1], ms=8000)
    return todo


def check_due(now=None):
    now = now or time.time()
    last = kodi.HOME.getProperty('raketa.update.checked')
    every = RECHECK_PENDING if kodi.HOME.getProperty('raketa.update') else CHECK_EVERY
    try:
        if last and now - float(last) < every:
            return
    except ValueError:
        pass
    kodi.HOME.setProperty('raketa.update.checked', str(now))
    check(now=now)


# --- Mise à jour automatique ------------------------------------------------------------------
# Kodi installe seul les nouvelles versions de ses extensions, sauf si ses mises à jour sont sur
# « Prévenir seulement » ou « Jamais », ou si « Mise à jour automatique » a été coupée sur la page
# de Raketa Flow (règle gardée dans sa base Addons). Avec le réglage « Mettre à jour Raketa Flow
# automatiquement », Raketa Flow remet tout ça en place et relance la lecture du dépôt quand une
# version attend : Kodi l'installe alors lui-même (service relancé proprement, comme d'habitude).

AUTO_SETTING = 'self_update'
AUTO_UPDATES_ON = 0                   # general.addonupdates : 0 auto, 1 prévenir seulement, 2 jamais
NUDGE_EVERY = 3600                    # dépôt relu au plus une fois par heure
TELL_AFTER = 6 * 3600                 # toujours pas installée : « disponible » comme avant
SINCE = 'raketa.update.since'
SINCE_FILE = 'update_since.json'


def auto_enabled():
    return kodi.setting_bool(AUTO_SETTING, True)


def _waiting_since(version, now):
    """Depuis quand cette version attend d'être installée (noté à la première vue)."""
    here = kodi.HOME.getProperty(SINCE)
    for value in (here, _kept_since()):
        seen, _, when = value.partition('|')
        try:
            if seen == version and float(when) <= now:
                kodi.HOME.setProperty(SINCE, value)
                # (Kodi vient de démarrer : il va peut-être l'installer tout seul dans l'heure)
                return now - float(when) if here else 0.0
        except ValueError:
            pass
    value = '%s|%s' % (version, now)
    kodi.HOME.setProperty(SINCE, value)
    try:
        from .store import _write
        _write(kodi.profile_path(SINCE_FILE), value)
    except Exception as error:                      # box pleine : la date ne vaut que pour cette séance
        kodi.log('Mise à jour, date non notée : %s' % error)
    return 0.0


def _kept_since():
    """Sur une box éteinte tous les soirs, le compte repartait de zéro à chaque démarrage : une mise à jour que Kodi
    n'arrive pas à installer n'était jamais annoncée."""
    try:
        with open(kodi.profile_path(SINCE_FILE), 'r', encoding='utf-8') as handle:
            return str(json.load(handle))
    except (IOError, OSError, ValueError):
        return ''


def addons_db(folder=None):
    """Base des extensions de Kodi (Addons33.db pour Kodi 21) : la plus récente du dossier."""
    import glob
    folder = folder or xbmcvfs.translatePath('special://database/')

    def number(path):
        digits = re.sub(r'\D', '', os.path.basename(path))
        return int(digits) if digits else 0
    found = sorted(glob.glob(os.path.join(folder, 'Addons*.db')), key=number)
    return found[-1] if found else ''


def clear_update_rules(path):
    """Retire de la base de Kodi les règles qui bloquent la mise à jour de Raketa Flow (« Mise à
    jour automatique » coupée sur sa page, ou version épinglée). Renvoie le nombre retiré."""
    import sqlite3
    if not path or not os.path.exists(path):
        return 0
    ids = IDS + (REPO,)
    conn = sqlite3.connect(path, timeout=5)
    try:
        cursor = conn.execute('DELETE FROM update_rules WHERE addonID IN (%s)' % ','.join('?' * len(ids)), ids)
        conn.commit()
        return max(0, cursor.rowcount or 0)
    finally:
        conn.close()


def ensure_auto_update():
    """Mises à jour automatiques de Kodi activées, et rien qui bloque celle de Raketa Flow."""
    if not auto_enabled():
        return []
    done = []
    value = kodi.jsonrpc('Settings.GetSettingValue', {'setting': 'general.addonupdates'})
    if value is not None and value.get('value') != AUTO_UPDATES_ON:
        if kodi.jsonrpc('Settings.SetSettingValue',
                        {'setting': 'general.addonupdates', 'value': AUTO_UPDATES_ON}) is not None:
            done.append('Kodi : %s -> automatique' % value.get('value'))
    try:
        removed = clear_update_rules(addons_db())
        if removed:
            xbmc.executebuiltin('UpdateLocalAddons')       # Kodi relit ses règles de mise à jour
            done.append('%d règle(s) de Kodi retirée(s)' % removed)
    except Exception as error:
        kodi.log('Mise à jour automatique : règles de Kodi non lues (%s)' % error, xbmc.LOGWARNING)
    if done:
        kodi.log('Mise à jour automatique de Raketa Flow réactivée : %s' % ', '.join(done))
    return done


def ensure_repo(remote):
    """Le dépôt Raketa Flow installé et activé : sans lui, Kodi ne peut pas mettre Raketa à jour."""
    if kodi.addon_enabled(REPO):
        return True
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': REPO, 'enabled': True})
    if kodi.addon_enabled(REPO):
        kodi.log('Mise à jour automatique : dépôt Raketa Flow réactivé')
        return True
    if not (remote or {}).get(REPO):
        return False
    try:
        place_zip(_download(_package_url(REPO, remote[REPO])), REPO, _addons_dir(),
                  xbmcvfs.translatePath('special://temp/'))
        _read_addons()
        kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': REPO, 'enabled': True})
        kodi.log('Mise à jour automatique : dépôt Raketa Flow installé')
        return kodi.addon_enabled(REPO)
    except Exception as error:
        kodi.log('Mise à jour automatique : dépôt non installé (%s)' % error, xbmc.LOGWARNING)
        return False


def nudge(now=None):
    """Kodi relit les dépôts tout de suite (au lieu d'attendre son tour, jusqu'à 24 h) et, ses
    mises à jour étant automatiques, installe la nouvelle version."""
    now = now or time.time()
    try:
        last = float(kodi.HOME.getProperty('raketa.update.nudged') or 0)
    except ValueError:
        last = 0.0
    if last and now - last < NUDGE_EVERY:
        return False
    kodi.HOME.setProperty('raketa.update.nudged', str(now))
    xbmc.executebuiltin('UpdateAddonRepos')
    kodi.log('Mise à jour automatique : dépôts relus par Kodi')
    return True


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
    Raketa Flow était déjà installé et réglé, une première installation sinon. Une extension
    jamais notée (l'apparence, installée après l'extension) arrive : elle n'est pas mise à jour."""
    if not seen:
        main = now.get(IDS[0]) or now.get(IDS[1])
        return ('', main) if setup_done and main else None
    newer = [k for k in IDS if now.get(k) and seen.get(k) and version_key(now[k]) > version_key(seen[k])]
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
        # (extension absente un instant, que Kodi remplace : sa version d'avant reste notée)
        write_seen(dict(seen, **dict((k, v) for k, v in now.items() if v)))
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


def restart_soft(reload_skin=False):
    """Après une mise à jour. Kodi a déjà relancé le service avec la nouvelle version, et il
    recharge lui-même l'apparence quand il la met à jour : la recharger une seconde fois, pendant
    que l'ancien service s'arrête et que le nouveau prépare l'accueil, pouvait faire planter une
    petite box (écran noir). L'apparence n'est rechargée ici que si Raketa Flow a posé lui-même ses
    fichiers (`reload_skin`, installation de secours sans Kodi)."""
    kodi.log('Mise à jour appliquée%s' % (' : apparence rechargée' if reload_skin else ''))
    xbmc.executebuiltin('Action(reloadkeymaps)')
    if reload_skin and xbmc.getSkinDir() == 'skin.raketaflow':
        kodi.notify(T(33220), ms=2500)
        xbmc.executebuiltin('Dialog.Close(all,true)')
        xbmc.executebuiltin('ReloadSkin()')


def ask_restart(after=None, before=None, reload_skin=False):
    """« Raketa Flow est à jour » (OK / Nouveautés), une seule fois. Avec `reload_skin`
    (fichiers posés par Raketa Flow), l'ancienne question : Redémarrer / Plus tard (/ Nouveautés)."""
    after = after or kodi.HOME.getProperty(PENDING)
    if before is None:
        before = kodi.HOME.getProperty(PENDING_FROM)
    kodi.HOME.clearProperty(PENDING)
    kodi.HOME.clearProperty(PENDING_FROM)
    if not after or kodi.HOME.getProperty(ASKED) == after:
        return False                  # déjà demandé (installation lancée depuis Réglages, puis le service)
    kodi.HOME.setProperty(ASKED, after)
    news = news_text()
    dialog = xbmcgui.Dialog()
    yes = getattr(xbmcgui, 'DLG_YESNO_YES_BTN', 11)
    if not reload_skin:
        # Tout est déjà appliqué par Kodi : on l'annonce, sans rien recharger.
        message = T(33435) % (before, after) if before and before != after else T(33436) % after
        no = getattr(xbmcgui, 'DLG_YESNO_NO_BTN', 10)
        # « OK » est le bouton Non : Retour (qui répond Non) ferme la question. « Nouveautés » (Oui) les
        # montre, puis c'est fini : la question revenait, alors qu'il n'y a plus rien à répondre.
        if news and dialog.yesno(kodi.NAME, message, nolabel=T(33437), yeslabel=T(33219), defaultbutton=no):
            dialog.textviewer(T(33219) + ' — ' + kodi.NAME + ' ' + after, news)
        if not news:
            dialog.ok(kodi.NAME, message)
        restart_soft(False)
        return True
    message = T(33216) % (before, after) if before and before != after else T(33217) % after
    while True:
        # « Redémarrer » sélectionné d'office : OK suffit (quelques secondes, sans quitter Kodi).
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
        restart_soft(True)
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
    target = os.path.join(addons_dir, addon_id)
    # Décompressé à côté du dossier final (même stockage) : sur Android, le dossier temporaire de
    # Kodi et celui des extensions ne sont pas sur le même stockage, et le déplacement copiait
    # fichier par fichier (dossier à moitié copié si la box s'éteignait).
    staging = target + '.new'
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging, exist_ok=True)
    try:
        with open(archive, 'wb') as handle:
            handle.write(data)
        with zipfile.ZipFile(archive) as package:
            names = package.namelist()
            if not names or any(not n.startswith(addon_id + '/') or '..' in n for n in names):
                raise ValueError('zip inattendu pour %s' % addon_id)
            package.extractall(staging)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)
        raise
    old = target + '.old'
    shutil.rmtree(old, ignore_errors=True)
    moved = False
    try:
        if os.path.isdir(target):
            os.rename(target, old)
            moved = True
        os.rename(os.path.join(staging, addon_id), target)   # (même stockage : d'un coup)
    except Exception:
        if moved and not os.path.isdir(target):
            os.rename(old, target)           # l'ancienne version revient : jamais d'extension absente
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)


class Cancelled(Exception):
    """« Annuler » dans la fenêtre de la mise à jour, avant que rien ne soit posé."""


def _wait_for(todo, seconds, dialog, start, end, can_cancel=False):
    monitor = kodi.monitor()
    waited = 0.0
    while waited < seconds and not monitor.abortRequested():
        if all(version_key(installed_version(k) or '0') >= version_key(v[1]) for k, v in todo.items()):
            return True
        if can_cancel and dialog.iscanceled():
            raise Cancelled()
        dialog.update(start + int((end - start) * waited / seconds), T(32979))
        monitor.waitForAbort(1)
        waited += 1
    return False


def install():
    """Réglages > « Installer la mise à jour » (ou le bouton du skin)."""
    dialog = xbmcgui.DialogProgress()
    dialog.create(kodi.NAME, T(32978))
    try:
        return _install(dialog)
    except Cancelled:
        dialog.close()
        kodi.log('Mise à jour : annulée')
        kodi.notify(T(33553), ms=5000)
        return False


def _install(dialog):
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
            _read_addons()
            kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': REPO, 'enabled': True})
        except Exception as error:
            kodi.log('Mise à jour : dépôt non installé (%s)' % error, xbmc.LOGWARNING)
    xbmc.executebuiltin('UpdateAddonRepos')
    done = _wait_for(todo, 30, dialog, 5, 45, can_cancel=True)
    placed = False
    service_placed = False       # extension posée par Raketa Flow : son service tourne encore en ancienne version
    # 2. Sinon, Raketa Flow pose les fichiers lui-même.
    if not done:
        temp = xbmcvfs.translatePath('special://temp/')
        for number, addon_id in enumerate(k for k in IDS if k in todo):
            have, offer = todo[addon_id]
            if version_key(installed_version(addon_id) or '0') >= version_key(offer):
                continue
            if not (placed or service_placed) and dialog.iscanceled():
                raise Cancelled()
            name = T(32983) if addon_id.startswith('skin.') else kodi.NAME
            dialog.update(50 + 20 * number, T(32981) % (name, offer))
            try:
                place_zip(_download(_package_url(addon_id, offer)), addon_id, _addons_dir(), temp)
                placed = placed or addon_id.startswith('skin.')
                service_placed = service_placed or not addon_id.startswith('skin.')
            except Exception as error:
                dialog.close()
                kodi.log('Mise à jour de %s impossible : %s' % (addon_id, error), xbmc.LOGWARNING)
                xbmcgui.Dialog().ok(kodi.NAME, T(32982) % error)
                return False
        xbmc.executebuiltin('UpdateLocalAddons')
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
    if service_placed:
        # Fichiers de l'extension posés sans Kodi : Kodi ne relance pas son service (UpdateLocalAddons
        # relit seulement la liste). Jamais « Tout est déjà appliqué » : la fin se fait au redémarrage.
        kodi.HOME.setProperty(ASKED, version)
        if placed:
            restart_soft(True)
        xbmcgui.Dialog().ok(kodi.NAME, T(32984) % version)
        return done
    ask_restart(version, before, reload_skin=placed)   # Kodi recharge lui-même ce qu'il installe
    return done
