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


def suggestions():
    """Add-ons conseillés qui ne sont pas encore là (page « Extensions »)."""
    try:
        entries = manifest().get('addons', [])
    except Exception:
        return []
    return [e for e in entries if e.get('group') in ('plus', 'torrent') and not kodi.has_addon(e['id'])]


# --- Dépôts ------------------------------------------------------------------------

def find_repo_zip(entry):
    """Adresse du zip d'un dépôt tiers : addons.xml + datadir, dernière version GitHub ou page d'index."""
    if entry.get('addons_xml') and entry.get('datadir'):
        try:
            xml = _get(entry['addons_xml']).decode('utf-8', 'replace')
            match = re.search(r'<addon[^>]+id="%s"[^>]*version="([^"]+)"' % re.escape(entry['id']), xml) or \
                re.search(r'<addon[^>]+version="([^"]+)"[^>]*id="%s"' % re.escape(entry['id']), xml)
            if match:
                return '%s%s/%s-%s.zip' % (entry['datadir'], entry['id'], entry['id'], match.group(1))
        except Exception as error:
            kodi.log('%s : addons.xml illisible (%s)' % (entry['id'], error))
    if entry.get('github_release'):
        try:
            release = json.loads(_get('https://api.github.com/repos/%s/releases/latest'
                                      % entry['github_release']).decode('utf-8'))
            for asset in release.get('assets') or []:
                if asset.get('name', '').endswith('.zip') and entry['id'] in asset['name']:
                    return asset['browser_download_url']
        except Exception as error:
            kodi.log('%s : version GitHub introuvable (%s)' % (entry['id'], error))
    if entry.get('index') and entry.get('pattern'):
        try:
            page = _get(entry['index']).decode('utf-8', 'replace')
            names = re.findall(entry['pattern'], page)
            if names:
                names.sort(key=lambda n: [int(x) for x in re.findall(r'\d+', n)])
                return urljoin(entry['index'], names[-1])
        except Exception as error:
            kodi.log('%s : page d’index illisible (%s)' % (entry['id'], error))
    return None


def install_repo(entry):
    """Installe un dépôt tiers depuis son zip (comme « Installer depuis un fichier zip »)."""
    if installed(entry['id']):
        enable(entry['id'])
        return True
    url = find_repo_zip(entry)
    if not url:
        return False
    try:
        data = _get(url, timeout=40)
        archive = zipfile.ZipFile(io.BytesIO(data))
        names = archive.namelist()
        if not names or not all(n.startswith(entry['id'] + '/') for n in names):
            kodi.log('%s : zip inattendu (%s)' % (entry['id'], url), xbmc.LOGWARNING)
            return False
        archive.extractall(xbmcvfs.translatePath('special://home/addons/'))
    except Exception as error:
        kodi.log('%s : installation impossible (%s)' % (entry['id'], error), xbmc.LOGWARNING)
        return False
    xbmc.executebuiltin('UpdateLocalAddons', True)
    monitor = xbmc.Monitor()
    for _ in range(40):
        if installed(entry['id']):
            enable(entry['id'])
            return True
        monitor.waitForAbort(0.5)
    return False


# --- Add-ons ------------------------------------------------------------------------

def install_addon(addon_id, timeout=240):
    """InstallAddon sans questions : on répond « Oui » aux confirmations de Kodi."""
    if kodi.has_addon(addon_id):
        return True
    if installed(addon_id):
        enable(addon_id)
        return True
    xbmc.executebuiltin('InstallAddon(%s)' % addon_id)
    monitor = xbmc.Monitor()
    waited = 0.0
    while waited < timeout and not monitor.abortRequested():
        if xbmc.getCondVisibility('Window.IsActive(yesnodialog)'):
            xbmc.executebuiltin('SendClick(yesnodialog,11)')
        if installed(addon_id):
            enable(addon_id)
            return True
        if waited > 20 and not xbmc.getCondVisibility('Window.IsActive(extendedprogressdialog)'
                                                      ' | Window.IsActive(progressdialog)'
                                                      ' | Window.IsActive(yesnodialog)'
                                                      ' | System.HasActiveModalDialog'):
            # Plus rien en cours : introuvable dans les dépôts.
            if waited > 45:
                break
        monitor.waitForAbort(0.5)
        waited += 0.5
    return installed(addon_id)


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
    burst = xbmcaddon.Addon(BURST)
    names = burst_providers(include_private=mode == 1)
    for name in names:
        burst.setSetting('use_' + name, 'true')
    return len(names)


def tmdbhelper_players():
    """TMDb Helper : Elementum en lecteur par défaut (mêmes règles), Raketa Flow (vStream) en second."""
    if not kodi.has_addon(TMDBH):
        return False
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/players/' % TMDBH)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    players = {
        'raketa_elementum.json': {
            'name': 'Elementum (Raketa)', 'plugin': 'plugin.video.elementum', 'priority': 50,
            'is_resolvable': 'true',
            'play_movie': 'plugin://plugin.video.elementum/library/movie/play/{tmdb}?doresume=true',
            'play_episode': 'plugin://plugin.video.elementum/library/show/play/{tmdb}/{season}/{episode}'
                            '?doresume=true',
        },
        'raketa_vstream.json': {
            'name': 'Raketa Flow (vStream)', 'plugin': kodi.ADDON_ID, 'priority': 60, 'is_resolvable': 'true',
            'play_movie': 'plugin://%s/?a=play&k=movie&id={tmdb}&t={title_url}&y={year}' % kodi.ADDON_ID,
            'play_episode': 'plugin://%s/?a=play&k=episode&id={tmdb}&t={showname_url}&s={season}&e={episode}'
                            % kodi.ADDON_ID,
        },
    }
    for name, data in players.items():
        with io.open(os.path.join(folder, name), 'w', encoding='utf-8') as handle:
            handle.write(json.dumps(data, indent=2, ensure_ascii=False))
    helper = xbmcaddon.Addon(TMDBH)
    first = 'raketa_elementum.json' if kodi.has_addon('plugin.video.elementum') else 'raketa_vstream.json'
    helper.setSetting('default_player_movies', '%s play_movie' % first)
    helper.setSetting('default_player_episodes', '%s play_episode' % first)
    return True
