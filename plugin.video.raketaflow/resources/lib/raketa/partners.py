# -*- coding: utf-8 -*-
"""Add-ons partenaires : dépôts tiers, installation sans questions, réglages croisés.

La liste vient de resources/partners.json ; une copie à jour est lue sur GitHub au moment
de l'installation (corriger une adresse ne demande pas de nouvelle version de l'add-on).
"""
import io
import json
import os
import re
import zipfile

try:
    from urllib.parse import urljoin
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urlparse import urljoin
    from urllib2 import Request, urlopen

import xbmc
import xbmcaddon
import xbmcvfs

from . import kodi

MANIFEST_URL = 'https://raw.githubusercontent.com/vagnondily/raptd/main/partners.json'
USER_AGENT = 'Mozilla/5.0 (Linux; Android 11) Kodi/21.0 RaketaFlow'
ELEMENTUM = 'plugin.video.elementum'
BURST = 'script.elementum.burst'
TMDBH = 'plugin.video.themoviedb.helper'
SYSTEM_USE = ('elementum_proxy', 'custom_dns', 'opennic_dns', 'tor_dns', 'custom_user_agent')


def _get(url, timeout=15, limit=8 * 1024 * 1024):
    response = urlopen(Request(url, headers={'User-Agent': USER_AGENT}), timeout=timeout)
    try:
        return response.read(limit)
    finally:
        response.close()


def manifest():
    """Manifeste en ligne s'il répond, sinon celui livré avec l'add-on."""
    bundled_path = os.path.join(kodi.ADDON.getAddonInfo('path'), 'resources', 'partners.json')
    with io.open(bundled_path, encoding='utf-8') as handle:
        bundled = json.load(handle)
    try:
        online = json.loads(_get(MANIFEST_URL, timeout=6).decode('utf-8'))
        if online.get('version', 0) >= bundled.get('version', 0) and online.get('addons'):
            return online
    except Exception as error:
        kodi.log('Manifeste en ligne indisponible : %s' % error)
    return bundled


def installed(addon_id):
    result = kodi.jsonrpc('Addons.GetAddonDetails', {'addonid': addon_id, 'properties': ['enabled']})
    return bool(result and result.get('addon'))


def enable(addon_id):
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': addon_id, 'enabled': True})


def fits_device(entry, language=None, webos=None):
    """L'add-on a sa place sur cet appareil : la langue française seulement en français, et rien
    de ce qui n'existe pas pour Kodi sur TV LG (« when »: « not_webos », Elementum par exemple)."""
    when = entry.get('when')
    if when == 'lang_fr':
        return language is None or language == 'fr'
    if when == 'not_webos':
        return not (kodi.webos() if webos is None else webos)
    return True


def _hidden(addon_id):
    """Déjà là : pas de tuile « Installer ». Une extension installée mais désactivée n'apparaissait nulle part
    (Elementum et Burst, que Raketa Flow endort lui-même sur une petite box, ne sont pas à réinstaller)."""
    return kodi.has_addon(addon_id) and (addon_id in (ELEMENTUM, BURST) or kodi.addon_enabled(addon_id))


def suggestions():
    """Add-ons conseillés qui ne sont pas encore là, ou désactivés (page « Extensions »)."""
    try:
        entries = manifest().get('addons', [])
    except Exception:
        return []
    return [e for e in entries if e.get('group') in ('plus', 'torrent') and fits_device(e)
            and not _hidden(e['id'])]


# --- Dépôts ------------------------------------------------------------------------

def available_ids():
    """Add-ons proposés par les dépôts installés et pas encore installés."""
    result = kodi.jsonrpc('Addons.GetAddons', {'installed': False}) or {}
    return set(a.get('addonid') for a in result.get('addons') or [] if a.get('addonid'))


ASK_AGAIN = 10               # s : dépôt relu tant qu'un add-on attendu n'y est pas
STILL, PATIENT = 3, 12       # lectures (toutes les 2 s) sans rien de neuf avant d'arrêter d'attendre


def refresh_available(want=(), timeout=45, on_wait=None):
    """Met à jour les dépôts puis attend que leurs listes soient lues.

    S'arrête dès que tous les add-ons voulus sont proposés, ou quand la liste ne bouge plus.

    Un add-on voulu manque encore : on attend plus longtemps (sur une connexion lente, une liste peut
    arriver 15 s après les autres) et on redemande. La liste d'Elementum est servie par un programme de son
    dépôt, pas encore démarré quand Kodi la lit : Kodi la croyait vide et ne la relisait que 24 h après.
    """
    kodi.run_and_wait('UpdateAddonRepos')
    monitor = kodi.monitor()
    ids, last, stable, waited = set(), -1, 0, 0
    while waited <= timeout and not monitor.abortRequested():
        ids = available_ids()
        missing = [w for w in want if w not in ids and not installed(w)]
        if want and not missing:
            break
        stable = stable + 1 if len(ids) == last else 0
        last = len(ids)
        if stable >= (PATIENT if missing else STILL) and ids and waited >= 6:
            break
        if missing and waited and waited % ASK_AGAIN == 0:
            kodi.run_and_wait('UpdateAddonRepos')
        if on_wait:
            on_wait(waited)
        monitor.waitForAbort(2)
        waited += 2
    return ids


def repo_zip_urls(entry):
    """Adresses possibles du zip d'un dépôt tiers, dans l'ordre : copie du dépôt Raketa Flow,
    zip direct, addons.xml + datadir, dernière version GitHub, page d'index."""
    for key in ('mirror', 'zip'):
        if entry.get(key):
            yield entry[key]
    if entry.get('addons_xml') and entry.get('datadir'):
        try:
            xml = _get(entry['addons_xml']).decode('utf-8', 'replace')
            for tag in re.findall(r'<addon\b[^>]*>', xml):
                if re.search(r'\bid="%s"' % re.escape(entry['id']), tag):
                    version = re.search(r'\bversion="([^"]+)"', tag)
                    if version:
                        yield '%s%s/%s-%s.zip' % (entry['datadir'], entry['id'], entry['id'], version.group(1))
                    break
        except Exception as error:
            kodi.log('%s : addons.xml illisible (%s)' % (entry['id'], error))
    if entry.get('github_release'):
        try:
            release = json.loads(_get('https://api.github.com/repos/%s/releases/latest'
                                      % entry['github_release']).decode('utf-8'))
            for asset in release.get('assets') or []:
                if asset.get('name', '').endswith('.zip') and entry['id'] in asset['name']:
                    yield asset['browser_download_url']
                    break
        except Exception as error:
            kodi.log('%s : version GitHub introuvable (%s)' % (entry['id'], error))
    if entry.get('index') and entry.get('pattern'):
        try:
            page = _get(entry['index']).decode('utf-8', 'replace')
            names = re.findall(entry['pattern'], page)
            if names:
                names.sort(key=lambda n: [int(x) for x in re.findall(r'\d+', n)])
                yield urljoin(entry['index'], names[-1])
        except Exception as error:
            kodi.log('%s : page d’index illisible (%s)' % (entry['id'], error))


def find_repo_zip(entry):
    """Première adresse proposée (compatibilité)."""
    return next(iter(repo_zip_urls(entry)), None)


def _extract_addon(data, addon_id):
    """Copie le dossier de l'add-on du zip dans special://home/addons/<id>/ (nom du dossier du zip indifférent)."""
    archive = zipfile.ZipFile(io.BytesIO(data))
    root = None
    for name in archive.namelist():
        parts = name.split('/')
        if len(parts) == 2 and parts[1] == 'addon.xml' and not parts[0].startswith('__MACOSX'):
            xml = archive.read(name).decode('utf-8', 'replace')
            found = re.search(r'<addon\b[^>]*\bid="([^"]+)"', xml)
            if found and found.group(1) == addon_id:
                root = parts[0] + '/'
                break
    if root is None:
        return False
    target = os.path.join(xbmcvfs.translatePath('special://home/addons/'), addon_id)
    for name in archive.namelist():
        if not name.startswith(root) or name.endswith('/'):
            continue
        relative = name[len(root):]
        if '..' in relative.split('/'):
            continue
        path = os.path.join(target, *relative.split('/'))
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(archive.read(name))
    return True


def install_repo(entry):
    """Installe un dépôt tiers depuis son zip (comme « Installer depuis un fichier zip »)."""
    if installed(entry['id']):
        enable(entry['id'])
        return True
    url = None
    for candidate in repo_zip_urls(entry):
        try:
            if _extract_addon(_get(candidate, timeout=40), entry['id']):
                url = candidate
                break
            kodi.log('%s : zip inattendu (%s)' % (entry['id'], candidate), xbmc.LOGWARNING)
        except Exception as error:
            kodi.log('%s : %s injoignable (%s)' % (entry['id'], candidate, error), xbmc.LOGWARNING)
    if not url:
        kodi.log('%s : aucun zip utilisable' % entry['id'], xbmc.LOGWARNING)
        return False
    xbmc.executebuiltin('UpdateLocalAddons')
    monitor = kodi.monitor()
    for _ in range(40):
        if installed(entry['id']):
            enable(entry['id'])
            kodi.log('Dépôt installé : %s (%s)' % (entry['id'], url))
            return True
        monitor.waitForAbort(0.5)
    return False


# --- Add-ons ------------------------------------------------------------------------

def _downloading(window=8):
    """Un zip arrive dans special://home/addons/packages/ (téléchargement en cours ou à l'instant)."""
    import time
    folder = xbmcvfs.translatePath('special://home/addons/packages/')
    try:
        newest = max(os.path.getmtime(os.path.join(folder, name)) for name in os.listdir(folder))
    except (OSError, ValueError):
        return False
    return time.time() - newest < window


def _kodi_busy(own_progress=False):
    """Kodi télécharge ou installe quelque chose.

    own_progress : notre propre barre d'arrière-plan est affichée ; la barre en haut à droite
    ne dit alors plus rien de Kodi, seul le dossier des téléchargements compte. (Pendant que Kodi
    décompresse, cette question elle-même attend la fin.)
    """
    if _downloading() or xbmc.getCondVisibility('Window.IsVisible(yesnodialog)'):
        return True
    if own_progress:
        return False
    return xbmc.getCondVisibility('Window.IsVisible(extendedprogressdialog) | Window.IsVisible(progressdialog)')


def _entry(addon_id):
    """(add-on, son dépôt tiers) d'après le manifeste ({} et None s'il n'y est pas)."""
    try:
        data = manifest()
    except Exception:
        data = {}
    entry = dict((a.get('id'), a) for a in data.get('addons', [])).get(addon_id) or {}
    return entry, dict((r.get('id'), r) for r in data.get('repositories', [])).get(entry.get('repo'))


def install_with_repo(addon_id, on_wait=None, own_progress=False, found=None):
    """Tuile « Installer » de la page Extensions : le dépôt tiers de l'add-on d'abord (Elementum,
    TMDb Helper…), sinon Kodi ne le trouvait pas (« dépôt indisponible ») sur une box qui avait
    passé ce groupe dans l'assistant."""
    if installed(addon_id):
        return install_addon(addon_id)
    repo = (found or _entry(addon_id))[1]
    if repo and not installed(repo['id']) and not install_repo(repo):
        kodi.log('Dépôt %s : installation impossible' % repo['id'])
    if addon_id not in available_ids():
        # Même si le dépôt était déjà là : sa liste a pu échouer la première fois.
        refresh_available([addon_id], timeout=60, on_wait=on_wait)
    return install_addon(addon_id, on_wait=on_wait, own_progress=own_progress)


def install_from_tile(addon_id):
    """Clic sur « Installer : … » : une barre pendant l'attente, puis les mêmes réglages que par l'assistant."""
    T = kodi.T
    found = _entry(addon_id)
    name = found[0].get('name') or addon_id
    message = T(32515) % name
    bar, shown = kodi.Bar(kodi.NAME, message), [0]

    def on_wait(_seconds):
        shown[0] = min(95, shown[0] + 1)
        bar.update(shown[0], kodi.NAME, message)
    try:
        ok = install_with_repo(addon_id, on_wait, own_progress=True, found=found)
        if ok:
            from . import setup
            setup.after_install(addon_id)
    finally:
        bar.close()
    kodi.notify(T(32516 if ok else 32517) % name)
    return ok


def install_addon(addon_id, timeout=420, on_wait=None, own_progress=False):
    """InstallAddon sans questions : on répond « Oui » aux confirmations de Kodi.

    Rend la main dès que Kodi n'installe plus rien (add-on introuvable, dépendance manquante),
    au lieu d'attendre plusieurs minutes : l'écran ne reste jamais bloqué.
    """
    if installed(addon_id):
        enable(addon_id)                 # (déjà active : rien ne change ; désactivée : elle le restait)
        return True
    xbmc.executebuiltin('InstallAddon(%s)' % addon_id)
    monitor = kodi.monitor()
    waited = idle = 0.0
    while waited < timeout and not monitor.abortRequested():
        # « Installer ? » de Kodi : accepté à la place de l'utilisateur seulement juste après la
        # demande et si personne ne touche la télécommande. Sinon c'est peut-être une autre question
        # (supprimer, redémarrer…) : on la laisse à l'utilisateur.
        hands_off = waited <= 30 and xbmc.getGlobalIdleTime() + 1 >= waited
        if hands_off and xbmc.getCondVisibility('Window.IsActive(yesnodialog)'):
            xbmc.executebuiltin('SendClick(yesnodialog,11)')
        if hands_off and xbmc.getCondVisibility('Window.IsActive(okdialog)'):
            # Message d'erreur de Kodi (dépendance introuvable…) : on le note et on le ferme.
            kodi.log('%s : Kodi signale « %s »' % (addon_id, kodi.label('Control.GetLabel(9)')),
                     xbmc.LOGWARNING)
            xbmc.executebuiltin('Dialog.Close(okdialog)')
            idle += 5
        if installed(addon_id):
            enable(addon_id)
            return True
        busy = _kodi_busy(own_progress)
        idle = 0.0 if busy else idle + 0.5
        if (waited >= 20 and idle >= 25) or (waited >= 8 and idle >= 8 and addon_id not in available_ids()):
            break
        if on_wait:
            on_wait(int(waited))
        monitor.waitForAbort(0.5)
        waited += 0.5
    ok = installed(addon_id)
    if not ok:
        kodi.log('%s : non installé après %d s' % (addon_id, waited), xbmc.LOGWARNING)
    return ok


# --- Réglages croisés ------------------------------------------------------------------

def burst_providers(include_private=False):
    """Sources de Burst (réglages use_<source>) ; les privées seulement si un identifiant est saisi."""
    if not kodi.has_addon(BURST):
        return []
    path = os.path.join(xbmcaddon.Addon(BURST).getAddonInfo('path'), 'resources', 'settings.xml')
    try:
        with io.open(path, encoding='utf-8') as handle:
            ids = re.findall(r'id="([a-z0-9_]+)"', handle.read())
    except (IOError, OSError):
        return []
    burst = xbmcaddon.Addon(BURST)
    out = []
    for setting_id in ids:
        if not setting_id.startswith('use_') or setting_id[4:] in SYSTEM_USE:
            continue
        name = setting_id[4:]
        if name + '_alias' not in ids:
            continue
        private = any(i.startswith(name + '_') and i.endswith(('username', 'passkey', 'password', 'apikey'))
                      for i in ids)
        if private:
            user = burst.getSetting(name + '_username') or burst.getSetting(name + '_passkey') \
                or burst.getSetting(name + '_apikey')
            if not (include_private and user):
                continue
        out.append(name)
    return out


def burst_enable_all(mode):
    """0 : toutes les sources publiques ; 1 : + les privées renseignées ; 2 : ne rien changer."""
    if mode == 2 or not kodi.has_addon(BURST):
        return 0
    try:
        burst = xbmcaddon.Addon(BURST)
    except RuntimeError:                         # installée mais éteinte à la main
        return 0
    names = burst_providers(include_private=mode == 1)
    for name in names:
        burst.setSetting('use_' + name, 'true')
    if mode == 0:
        # Retour à « sources publiques » : les privées allumées avant (mode 1) sont éteintes, sinon
        # le réglage ne changeait rien.
        for name in set(burst_providers(include_private=True)) - set(names):
            burst.setSetting('use_' + name, 'false')
    return len(names)


def tmdbhelper_players():
    """TMDb Helper : Elementum en lecteur par défaut (mêmes règles), Raketa Flow (vStream) en second."""
    if not kodi.has_addon(TMDBH):
        return False
    try:
        return _write_players()
    except (IOError, OSError, RuntimeError) as error:
        # Disque plein, ou extension éteinte à la main : les réglages d'après sont posés quand même.
        kodi.log('TMDb Helper : %s' % error, xbmc.LOGWARNING)
        return False


def refresh_players():
    """À chaque démarrage : les lecteurs déjà posés dans TMDb Helper par une ancienne version (sans titre, ou qui
    donnaient la vidéo à Elementum sans les règles de Raketa Flow) sont remis à jour. Le lecteur que
    l'utilisateur a choisi par défaut n'est pas touché."""
    if not kodi.has_addon(TMDBH):
        return False
    folder = _players_folder()
    old = [name for name in ('raketa_elementum.json', 'raketa_vstream.json') if os.path.isfile(os.path.join(folder, name))]
    changed = False
    for name, data in _players().items():
        if name not in old:
            continue
        try:
            with io.open(os.path.join(folder, name), encoding='utf-8') as handle:
                same = json.load(handle) == data
        except ValueError:                   # fichier vide ou abîmé
            same = False
        if not same:
            _write_player(folder, name, data)
            changed = True
    if changed:
        kodi.log('TMDb Helper : lecteurs de Raketa Flow mis à jour')
    return changed


def _players_folder():
    return xbmcvfs.translatePath('special://profile/addon_data/%s/players/' % TMDBH)


def _write_player(folder, name, data):
    # (à côté d'abord : un disque plein laissait un fichier vide, que TMDb Helper ne sait pas lire)
    temp = os.path.join(folder, name + '.tmp')
    try:
        with io.open(temp, 'w', encoding='utf-8') as handle:
            handle.write(json.dumps(data, indent=2, ensure_ascii=False))
        os.replace(temp, os.path.join(folder, name))
    except (IOError, OSError):
        if os.path.exists(temp):
            os.remove(temp)
        raise


def _players():
    """{fichier: contenu} des lecteurs donnés à TMDb Helper."""
    players = {
        # Passe par Raketa Flow : Elementum est réveillé s'il dort (petite box), puis lit le torrent.
        'raketa_elementum.json': {
            'name': 'Elementum (Raketa)', 'plugin': kodi.ADDON_ID, 'priority': 50,
            'is_resolvable': 'true',
            'play_movie': 'plugin://%s/?a=torrent&k=movie&id={tmdb}&t={title_url}&y={year}' % kodi.ADDON_ID,
            'play_episode': 'plugin://%s/?a=torrent&k=episode&id={tmdb}&t={showname_url}&s={season}&e={episode}'
                            % kodi.ADDON_ID,
        },
        'raketa_vstream.json': {
            'name': 'Raketa Flow (vStream)', 'plugin': kodi.ADDON_ID, 'priority': 60, 'is_resolvable': 'true',
            'play_movie': 'plugin://%s/?a=play&k=movie&id={tmdb}&t={title_url}&y={year}' % kodi.ADDON_ID,
            'play_episode': 'plugin://%s/?a=play&k=episode&id={tmdb}&t={showname_url}&s={season}&e={episode}'
                            % kodi.ADDON_ID,
        },
    }
    if not kodi.has_addon('plugin.video.elementum'):
        # Sans Elementum (TV LG, ou torrents pas installés) : pas de lecteur qui ne mènerait à rien.
        players.pop('raketa_elementum.json')
    return players


def _write_players():
    folder = _players_folder()
    if not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    elementum = kodi.has_addon('plugin.video.elementum')
    if not elementum:
        try:
            os.remove(os.path.join(folder, 'raketa_elementum.json'))
        except OSError:
            pass
    for name, data in _players().items():
        _write_player(folder, name, data)
    helper = xbmcaddon.Addon(TMDBH)
    first = 'raketa_elementum.json' if elementum else 'raketa_vstream.json'
    helper.setSetting('default_player_movies', '%s play_movie' % first)
    helper.setSetting('default_player_episodes', '%s play_episode' % first)
    return True
