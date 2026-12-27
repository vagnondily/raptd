# -*- coding: utf-8 -*-
"""Box et performances : garder une petite box (Mi Box, 1-2 Go) fluide.

- catalogue préparé à l'avance (premier lancement) puis rafraîchi une rangée à la fois ;
- images de vStream à la bonne taille pour l'écran (affiches w342 au lieu de w780) ;
- Elementum démarré seulement quand il sert, endormi quand on ne s'en sert plus ;
- TV en direct (IPTV Simple) éteinte tant qu'aucune chaîne n'est configurée ;
- nettoyage du stockage (paquets d'add-ons déjà installés, vieux fichiers de cache) ;
- cache des listes vidé quand vStream change de version (ses adresses peuvent changer).
"""
import os
import threading
import time

try:
    from urllib.parse import unquote
    from urllib.request import urlopen
except ImportError:  # pragma: no cover
    from urllib import unquote
    from urllib2 import urlopen

import xbmc
import xbmcaddon
import xbmcvfs

from . import kodi
from .kodi import T

SKIN_ROWS = 16            # emplacements de rangées du skin (comme router.SKIN_ROWS)

VSTREAM = 'plugin.video.vstream'
ELEMENTUM = 'plugin.video.elementum'
PVR = 'pvr.iptvsimple'
ELEMENTUM_PORT = 65220
ELEMENTUM_IDLE = 20 * 60        # Elementum endormi après 20 min sans torrent
SMALL_BOX_MB = 2600             # en dessous : réglages économes par défaut
IMAGES = {True: ('w342', 'w780'), False: ('w500', 'w1280')}   # (affiches, fonds) allégés / normaux
PACKAGE_AGE = 24 * 3600
CLEAN_EVERY = 7 * 24 * 3600


# --- La box ------------------------------------------------------------------------------------

def ram_mb():
    """Mémoire totale de la box en Mo (0 si Kodi ne la donne pas)."""
    text = xbmc.getInfoLabel('System.Memory(total)') or ''
    digits = ''.join(c for c in text if c.isdigit())
    if not digits:
        return 0
    value = int(digits)
    return value * 1024 if 'GB' in text.upper() else value


def small_box():
    if kodi.setting_bool('powerful_box', False):
        return False
    if kodi.webos():
        return True          # TV LG : Kodi y partage la mémoire et le processeur de la TV
    mb = ram_mb()
    return mb == 0 or mb < SMALL_BOX_MB


# Guide TV de Kodi : valeurs d'origine -> valeurs allégées pour une petite box. On ne touche
# qu'aux réglages restés à la valeur d'origine (un choix de l'utilisateur est respecté).
TV_LIGHT = (('epg.pastdaystodisplay', 1, 0), ('epg.futuredaystodisplay', 3, 2), ('epg.epgupdate', 120, 720))


def apply_tv():
    """La TV démarre et vit plus légèrement : moins de jours de guide sur une petite box, et
    jamais de mise à jour du guide pendant qu'on regarde une chaîne (sinon l'image saccade)."""
    def get(key):
        return (kodi.jsonrpc('Settings.GetSettingValue', {'setting': key}) or {}).get('value')

    def put(key, value):
        kodi.jsonrpc('Settings.SetSettingValue', {'setting': key, 'value': value})

    if get('epg.preventupdateswhileplayingtv') is False:
        put('epg.preventupdateswhileplayingtv', True)
    light = light_mode()
    for key, default, lighter in TV_LIGHT:
        current = get(key)
        if light and current == default:
            put(key, lighter)
        elif not light and current == lighter:
            put(key, default)        # box passée en mode confort : on rend les valeurs d'origine


def apply_box_profile(powerful):
    """Choix de l'assistant. Confort : images HD, Elementum toujours prêt, 4 rangées chargées
    en même temps. Économe : réglages automatiques selon la mémoire de la box."""
    kodi.set_setting('powerful_box', 'true' if powerful else 'false')
    kodi.set_setting('light_mode', '2' if powerful else '0')
    kodi.set_setting('elementum_mode', '2' if powerful else '0')
    # Ce que dit le choix de l'assistant (« sans bande-annonce pendant la recherche ») : le réglage
    # de la bande-annonce suit, et reste ensuite le seul à décider (2.11.1).
    kodi.set_setting('trailer_search', '0' if powerful else '2')
    kodi.log('Profil de la box : %s (%d Mo)' % ('confort' if powerful else 'économe', ram_mb()))
    apply_images()
    apply_tv()


def light_mode():
    """Mode économe : 0 automatique (selon la mémoire), 1 toujours, 2 jamais."""
    mode = kodi.setting_int('light_mode', 0)
    return small_box() if mode == 0 else mode == 1


# --- Images ------------------------------------------------------------------------------------

def apply_images():
    """Affiches et fonds de vStream à une taille adaptée : moins de mémoire et de téléchargement."""
    if not kodi.has_addon(VSTREAM):
        return False
    poster, backdrop = IMAGES[light_mode()]
    addon = xbmcaddon.Addon(VSTREAM)
    changed = False
    for key, value in (('poster_tmdb', poster), ('backdrop_tmdb', backdrop)):
        if addon.getSetting(key) != value:
            addon.setSetting(key, value)
            changed = True
    return changed


def vstream_no_upnext():
    """vStream a sa propre question « lire automatiquement l'épisode suivant ? » (extension UpNext),
    posée en pleine vidéo, 3 minutes après le début. Raketa Flow s'occupe déjà de la suite (bouton
    Suivant, carte « À suivre ») : la question de vStream est coupée."""
    if not kodi.has_addon(VSTREAM):
        return False
    addon = xbmcaddon.Addon(VSTREAM)
    if addon.getSetting('upnext') == 'false':
        return False
    addon.setSetting('upnext', 'false')
    kodi.log('vStream : question « épisode suivant » coupée (Raketa Flow s\'en occupe)')
    return True


# --- vStream mis à jour ------------------------------------------------------------------------

def vstream_version():
    if not kodi.has_addon(VSTREAM):
        return ''
    try:
        return xbmcaddon.Addon(VSTREAM).getAddonInfo('version')
    except RuntimeError:
        return ''


def check_vstream_update():
    """Nouvelle version de vStream (mise à jour automatique de Kodi) : listes rechargées à neuf."""
    version = vstream_version()
    known = kodi.setting('vstream_seen')
    if not version or version == known:
        return False
    kodi.set_setting('vstream_seen', version)
    if known:
        # Les rangées gardées restent affichées, mais passent pour périmées : elles se rechargent
        # en fond avec la nouvelle version (nouveaux contenus, sites corrigés).
        kodi.set_setting('cache_epoch', str(int(time.time())))
        kodi.log('vStream %s -> %s : rangées rechargées en fond' % (known, version))
        apply_images()
    return True


def auto_updates():
    """Mises à jour automatiques des add-ons (vStream compris) : comme le veut Raketa Flow."""
    from . import updater
    if updater.auto_enabled():
        updater.ensure_auto_update()     # Kodi en automatique, rien qui bloque Raketa Flow
    # Option coupée : c'est l'utilisateur qui décide, on ne touche pas au réglage de Kodi
    # (le repasser en automatique mettrait aussi Raketa Flow à jour sans lui demander).


# --- TV en direct ------------------------------------------------------------------------------

def pvr_gate():
    """IPTV Simple n'a rien à faire sans chaînes : éteint tant qu'aucune n'est prête (sinon la
    TV de Kodi reste bloquée sur « PVR manager is starting up »). Jamais quand il a sa propre
    liste (réglée hors de Raketa Flow), même lente à charger."""
    from . import iptvkodi
    return iptvkodi.tv_gate()


# --- Elementum à la demande --------------------------------------------------------------------

def elementum_on_demand():
    mode = kodi.setting_int('elementum_mode', 0)     # 0 automatique, 1 à la demande, 2 toujours
    return light_mode() if mode == 0 else mode == 1


def _daemon_answers(timeout=2):
    try:
        urlopen('http://127.0.0.1:%d/' % ELEMENTUM_PORT, timeout=timeout).close()
        return True
    except Exception as error:     # une réponse HTTP d'erreur prouve aussi que le service tourne
        return hasattr(error, 'code')


def _lg_torrents_ok():
    """Hors TV LG : toujours vrai. Sur TV LG : Elementum vérifié et marche (lgtorrent.py)."""
    from . import lgtorrent
    return lgtorrent.torrents_ok()


def elementum_used():
    """Elementum vient de servir : il reste éveillé 20 min de plus."""
    kodi.HOME.setProperty('raketa.elementum.used', str(int(time.time())))


def elementum_wake(wait=45, should_stop=lambda: False):
    """Réveille Elementum s'il dort et attend qu'il réponde. True s'il est prêt."""
    if not kodi.has_addon(ELEMENTUM) or not _lg_torrents_ok():
        return False
    elementum_used()
    if kodi.addon_enabled(ELEMENTUM) and _daemon_answers(1):
        return True
    kodi.set_activity(T(32940))
    try:
        kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': True})
        _elementum_rules_now()
        monitor = kodi.monitor()
        end = time.time() + wait
        while time.time() < end and not should_stop() and not monitor.abortRequested():
            if _daemon_answers(1):
                kodi.log('Elementum réveillé')
                return True
            monitor.waitForAbort(1)
        kodi.log('Elementum ne répond pas après %d s' % wait, xbmc.LOGWARNING)
        return False
    finally:
        kodi.set_activity('')


def _elementum_rules_now():
    """Elementum vient d'être rallumé : ses réglages ne s'écrivent pas pendant qu'il dort, et son dossier de cache a
    pu disparaître entre-temps (clé USB retirée). Écrits avant qu'il les lise, sinon il ne démarre pas."""
    from . import setup
    try:
        setup.apply_elementum_rules()
    except Exception as error:
        kodi.log('Règles Elementum au réveil : %s' % error, xbmc.LOGWARNING)


def elementum_settle(wait=10, should_stop=lambda: False):
    """Après un changement de réglages, Elementum relit sa configuration : on attend qu'il
    réponde de nouveau avant de lui demander une recherche."""
    monitor = kodi.monitor()
    if monitor.waitForAbort(1):
        return False
    end = time.time() + wait
    while time.time() < end and not should_stop():
        if _daemon_answers(1):
            return True
        if monitor.waitForAbort(0.5):
            break
    return False


def elementum_sleep_if_idle(force=False):
    """Endort Elementum quand il ne sert pas (il garde sinon 50 à 150 Mo de mémoire)."""
    if not elementum_on_demand() or not kodi.has_addon(ELEMENTUM) or kodi.playing():
        return False
    if kodi.HOME.getProperty('raketa.lg.checking'):
        return False                        # TV LG : Elementum en cours de vérification
    try:
        used = int(kodi.HOME.getProperty('raketa.elementum.used') or 0)
    except ValueError:
        used = 0
    if not force and time.time() - used < ELEMENTUM_IDLE:
        return False
    if xbmc.getCondVisibility('String.StartsWith(Container.FolderPath,plugin://%s)' % ELEMENTUM):
        return False
    if not kodi.addon_enabled(ELEMENTUM):
        return False
    if xbmc.getCondVisibility('System.HasActiveModalDialog'):
        # En s'arrêtant, Elementum ferme TOUTES les fenêtres ouvertes : la page d'un titre, les
        # réglages (sans les enregistrer) ou le clavier disparaissaient tout seuls.
        return False
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': False})
    kodi.log('Elementum endormi (inutilisé)')
    return True


def elementum_keep_awake():
    """« Elementum : toujours actif » (ou box puissante en automatique) : réveillé s'il dort encore
    depuis l'ancien réglage « à la demande » (avant, il restait endormi)."""
    if elementum_on_demand() or not kodi.has_addon(ELEMENTUM) or kodi.addon_enabled(ELEMENTUM):
        return False
    if not _lg_torrents_ok():
        return False                     # TV LG : éteint car il n'y démarre pas
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': True})
    _elementum_rules_now()
    kodi.log('Elementum réveillé (réglage « toujours actif »)')
    return True


def reload_elementum_rows():
    """Rangées Trakt (servies par Elementum) rechargées une fois Elementum réveillé."""
    stamp = str(int(time.time()))
    for n in range(1, SKIN_ROWS + 1):
        path = kodi.HOME.getProperty('raketa.r%d.path' % n)
        if ELEMENTUM in unquote(path):             # liste d'Elementum, directe ou lue par Raketa (adresse encodée)
            base = path.split('raketa_wake=')[0].rstrip('?&')
            kodi.HOME.setProperty('raketa.r%d.path' % n,
                                  base + ('&' if '?' in base else '?') + 'raketa_wake=' + stamp)


# --- Télécommande ------------------------------------------------------------------------------

KEYMAP = """<?xml version="1.0" encoding="UTF-8"?>
<!-- Raketa Flow : appui long sur Retour depuis l'accueil = menu Quitter / Redémarrer.
     (Le bouton Home d'Android ne peut pas être intercepté par Kodi.)
     Écran tactile : un appui long sur la vidéo ouvre les commandes au lieu de quitter la vidéo.
     Touches de couleur (TV LG, certaines télécommandes) : raccourcis Raketa, selon l'écran (remote.py).
     Molette (Magic Remote LG) sur l'accueil : rangée du dessus / du dessous. -->
<keymap>
  <global>
    <keyboard>
      <red>RunPlugin(plugin://plugin.video.raketaflow/?a=key&amp;k=red)</red>
      <green>RunPlugin(plugin://plugin.video.raketaflow/?a=key&amp;k=green)</green>
      <yellow>RunPlugin(plugin://plugin.video.raketaflow/?a=key&amp;k=yellow)</yellow>
      <blue>RunPlugin(plugin://plugin.video.raketaflow/?a=key&amp;k=blue)</blue>
    </keyboard>
  </global>
  <FullscreenVideo>
    <touch>
      <longpress>OSD</longpress>
    </touch>
  </FullscreenVideo>
  <FullscreenLiveTV>
    <touch>
      <longpress>OSD</longpress>
    </touch>
  </FullscreenLiveTV>
  <home>
    <keyboard>
      <backspace mod="longpress">ActivateWindow(shutdownmenu)</backspace>
      <browser_back mod="longpress">ActivateWindow(shutdownmenu)</browser_back>
      <escape mod="longpress">ActivateWindow(shutdownmenu)</escape>
    </keyboard>
    <remote>
      <back mod="longpress">ActivateWindow(shutdownmenu)</back>
    </remote>
  </home>
</keymap>
"""

# Molette de la Magic Remote sur l'accueil (TV LG seulement : ailleurs, la souris garde le
# comportement de Kodi).
WHEEL = """    <mouse>
      <wheelup>Up</wheelup>
      <wheeldown>Down</wheeldown>
    </mouse>
  </home>"""


def keymap_text(webos=None):
    """Texte du raccourci clavier de Raketa Flow pour cet appareil."""
    webos = kodi.webos() if webos is None else webos
    return KEYMAP.replace('  </home>', WHEEL) if webos else KEYMAP


def ensure_keymap():
    """Installe (ou met à jour) le raccourci « appui long sur Retour » de Raketa Flow."""
    folder = xbmcvfs.translatePath('special://profile/keymaps/')
    path = os.path.join(folder, 'raketaflow.xml')
    text = keymap_text()
    try:
        with open(path, encoding='utf-8') as handle:
            if handle.read() == text:
                return False
    except (IOError, OSError):
        pass
    if not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)
    xbmc.executebuiltin('Action(reloadkeymaps)')
    return True


# --- Écran tactile ------------------------------------------------------------------------------

TOUCH_SETTING = 'raketa_touch'
TOUCH_CHECKED = 'raketa_touch_checked'


def looks_like_phone(width, height, android=True, ios=False):
    """Téléphone ou tablette : Android sur un écran qui n'est pas en 16:9 (box et TV le sont toutes).
    20:9, 19.5:9 pour les téléphones, 16:10 ou 4:3 pour les tablettes.
    iPhone et iPad (Kodi pour iOS) : toujours tactiles. L'Apple TV est « tvOS », pas « iOS »."""
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError):
        return False
    if width <= 0 or height <= 0:
        return False
    if ios:
        return True
    if not android:
        return False
    return abs(float(width) / height - 16.0 / 9) > 0.06


def detect_touch():
    """Une seule fois : allume le mode tactile sur un téléphone ou une tablette (Android, iPhone, iPad).
    Le réglage reste modifiable dans Réglages (Raketa Flow) ; on ne le retouche plus ensuite."""
    if xbmc.getCondVisibility('Skin.HasSetting(%s)' % TOUCH_CHECKED):
        return False
    if xbmc.getSkinDir() != 'skin.raketaflow':
        return False                      # 1re installation, encore sur Estuary : réessayé ensuite
    android = xbmc.getCondVisibility('System.Platform.Android')
    ios = xbmc.getCondVisibility('System.Platform.IOS')
    width = xbmc.getInfoLabel('System.ScreenWidth')
    height = xbmc.getInfoLabel('System.ScreenHeight')
    if not width or not height:
        return False                      # écran pas encore connu : on réessaiera
    xbmc.executebuiltin('Skin.SetBool(%s)' % TOUCH_CHECKED)
    if looks_like_phone(width, height, android, ios):
        xbmc.executebuiltin('Skin.SetBool(%s)' % TOUCH_SETTING)
        kodi.log('Mode tactile allumé (écran %sx%s)' % (width, height))
        if xbmc.getCondVisibility('Window.IsActive(home)'):
            # l'accueil lit sa mise en page (deux rangées, rail de gros boutons) à son chargement
            xbmc.executebuiltin('ReloadSkin()')
        kodi.notify(T(33210))
        return True
    return False


# --- Pointeur (Magic Remote des TV LG) ------------------------------------------------------------

POINTER_SETTING = 'raketa_pointer'
POINTER_CHECKED = 'raketa_pointer_checked'


def detect_pointer():
    """Une seule fois : sur une TV LG (Kodi pour webOS), rangées faites pour le pointeur de la
    Magic Remote (pointer une affiche la choisit). Modifiable ensuite dans les réglages de
    l'apparence ; on ne le retouche plus."""
    if xbmc.getCondVisibility('Skin.HasSetting(%s)' % POINTER_CHECKED):
        return False
    if xbmc.getSkinDir() != 'skin.raketaflow':
        # 1re installation : le service démarre avant que l'assistant passe sur Raketa Flow ; le
        # réglage serait allé à Estuary. Réessayé toutes les 15 s par le service.
        return False
    xbmc.executebuiltin('Skin.SetBool(%s)' % POINTER_CHECKED)
    if not kodi.webos():
        return False
    xbmc.executebuiltin('Skin.SetBool(%s)' % POINTER_SETTING)
    # Torrents d'abord coupés : Elementum n'est utilisé sur la TV qu'une fois vérifié (lgtorrent.py
    # remet alors « si vStream ne trouve rien » en automatique, une seule fois).
    kodi.set_setting('elementum_fallback', '2')
    # Version allégée : pas de bande-annonce pendant la recherche (réglage modifiable ensuite).
    kodi.set_setting('trailer_search', '2')
    kodi.log('TV LG : rangées pour la Magic Remote, version allégée, torrents après vérification')
    if xbmc.getCondVisibility('Window.IsActive(home)'):
        xbmc.executebuiltin('ReloadSkin()')       # l'accueil lit le type de ses rangées à son chargement
    return True


# --- Démarrage ----------------------------------------------------------------------------------

def ensure_splash():
    """Écran de démarrage de Kodi à jour (« powered by Kodi ») après une mise à jour de Raketa Flow."""
    source = os.path.join(kodi.ADDON.getAddonInfo('path'), 'resources', 'media', 'splash.jpg')
    target = xbmcvfs.translatePath('special://home/media/splash.jpg')
    try:
        if os.path.getsize(source) == os.path.getsize(target):
            return False
    except OSError:
        if not os.path.isfile(source):
            return False
    from . import setup
    return setup.splash()


def show_log():
    """Réglages > « Journal de Raketa Flow » : un résumé en clair, puis les lignes utiles du
    journal de Kodi (les plus récentes d'abord). Seule la fin du journal est lue : il s'ouvre
    tout de suite, même gros."""
    import xbmcgui
    from . import crashwatch, problems
    path = problems.kodi_log_path()
    lines = problems.read_tail(path)
    parts = ['Raketa Flow %s' % kodi.ADDON.getAddonInfo('version')]
    stop = crashwatch.last_report()     # dernier arrêt brusque de Kodi : sa 1re ligne dans « En bref »
    fresh = bool(stop) and crashwatch.stop_is_fresh()
    brief = problems.summary(lines, enabled=kodi.addon_enabled, recent=problems.RECENT)
    if fresh:
        # Ce qui tournait et les dernières erreurs tout de suite : une seule photo de l'écran suffit.
        brief = (['• ' + stop.splitlines()[0]] + ['   ' + line for line in crashwatch.brief(stop)]
                 + brief)
    parts.append('%s\n%s' % (T(33390), '\n'.join(brief) if brief else T(33391)))
    if fresh:
        # Le rapport complet juste après le résumé, avant les 250 lignes pour les développeurs
        # (tout en bas, la télécommande ne permettait pas d'y descendre).
        parts.append('%s\n%s' % (T(33451), stop))
    older = problems.earlier()
    if stop and not fresh:
        # Kodi fermé pendant qu'il ne servait pas, ou arrêt de plus de 3 jours : déjà passé, une ligne.
        older = ['• ' + stop.splitlines()[0]] + older
    if older:                           # déjà réglé (plus de 24 h) : rien à faire
        parts.append('%s\n%s' % (T(33454), '\n'.join(older)))
    parts.append('%s\n%s' % (T(33392), '\n'.join(problems.raw_lines(lines)) or '-'))
    parts.append(path)
    xbmcgui.Dialog().textviewer(T(32965), '\n\n'.join(parts), usemono=True)


# --- Stockage ----------------------------------------------------------------------------------

def _remove_old_files(folder, max_age, suffixes=None, only=b'', keep=()):
    """only : seulement les fichiers dont le début contient ce texte. keep : noms jamais retirés.
    Renvoie les octets libérés."""
    freed = 0
    now = time.time()
    if not os.path.isdir(folder):
        return 0
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if not os.path.isfile(path):
                continue
            if name in keep or suffixes and not name.lower().endswith(suffixes):
                continue
            if now - os.path.getmtime(path) < max_age:
                continue
            if only:
                with open(path, 'rb') as handle:
                    if only not in handle.read(200):
                        continue
            size = os.path.getsize(path)
            os.remove(path)
            freed += size
        except OSError:
            continue
    return freed


def clean_storage():
    """Supprime les paquets d'add-ons déjà installés et les vieux fichiers temporaires. Renvoie les Mo."""
    freed = _remove_old_files(xbmcvfs.translatePath('special://home/addons/packages/'), PACKAGE_AGE,
                              ('.zip',))
    freed += _remove_old_files(xbmcvfs.translatePath('special://temp/archive_cache/'), PACKAGE_AGE)
    from . import downloads, listing, recover
    freed += downloads.clean_orphans()                 # morceaux de films dont plus personne ne veut
    cache = os.path.dirname(kodi.profile_path('cache', 'x'))
    freed += _remove_old_files(cache, listing.STALE_MAX, ('.json',))
    # Fiches TMDB, distributions, filmographies : relues à la demande, elles s'accumulaient sans fin.
    for folder, days in (('meta', 30), ('suggest', 7), ('ids', 90), ('sources', 120)):
        freed += _remove_old_files(os.path.dirname(kodi.profile_path(folder, 'x')), days * 24 * 3600, ('.json',),
                                   keep=('hosts.json',))
    # Liens trouvés pour chaque titre ouvert : utiles 3 h. (« Mauvaise source » et le genre de lien de chaque
    # série sont dans le même dossier : gardés.)
    freed += _remove_old_files(os.path.dirname(kodi.profile_path('sources', 'x')), 2 * 24 * 3600, ('.json',),
                               only=b'"ranked"')
    freed += recover.clear_temp(xbmcvfs.translatePath('special://temp/'), recent=600)
    freed += recover.clear_bad_json(cache)[1]          # listes abîmées (illisibles)
    freed += recover.clear_leftovers(os.path.dirname(kodi.profile_path('x')), recent=600)
    kodi.set_setting('last_clean', str(int(time.time())))
    kodi.log('Nettoyage : %.1f Mo libérés' % (freed / 1048576.0))
    return freed / 1048576.0


def clean_if_due():
    try:
        last = int(kodi.setting('last_clean') or 0)
    except ValueError:
        last = 0
    if time.time() - last > CLEAN_EVERY:
        return clean_storage()
    return None


def clean_now():
    """Réglages > « Nettoyer la box »."""
    import xbmcgui
    megabytes = clean_storage()
    xbmcgui.Dialog().ok(kodi.NAME, T(32947) % megabytes)


# --- Catalogue préparé à l'avance --------------------------------------------------------------

BOOT_BUDGET = 20          # secondes au plus d'écran d'ouverture pour préparer l'accueil
BOOT_BUDGET_LIGHT = 35    # petite box : vStream y est plus lent


def kids_rows_wanted():
    try:
        from . import profiles
        return any(p.get('kids') for p in profiles.store().all())
    except Exception:
        return False


def boot_warm(report=lambda text, pct: None, should_stop=lambda: False, budget=None, clock=time.time,
              sleep=time.sleep, fetch=None, state=None, places=None, kids=None):
    """Pendant l'écran d'ouverture : les rangées de l'accueil absentes de la box d'abord, puis les
    périmées, quelques-unes à la fois. L'accueil s'ouvre quand tout est prêt ou au bout du temps
    prévu ; ce qui n'est pas fini continue en arrière-plan. Renvoie (rangées prêtes, rangées)."""
    from . import catalog, gate, listing
    from .router import ANIME_ROWS
    if fetch is None and (not kodi.has_addon(VSTREAM) or not kodi.setting_bool('setup_done', False)):
        return 0, 0                            # premier lancement : l'assistant s'en occupe
    fetch = fetch or (lambda path, anime, force: listing.fetch(path, True, anime, force=force)[0])
    state = state or listing.row_state
    if kids is None:
        try:
            from . import profiles
            kids = profiles.is_kids()
        except Exception:
            kids = False
    rows = [r for r in (catalog.KIDS_HOME_ROWS if kids else catalog.HOME_ROWS) if r in catalog.ROWS]
    todo = []
    for row_id in rows:
        current = state(catalog.ROWS[row_id], row_id in ANIME_ROWS)
        if current != 'fresh':
            todo.append((current == 'stale', row_id))
    todo.sort()                                # absentes d'abord : sans elles l'accueil serait vide
    total = len(rows)
    ready = [total - len(todo)]
    report(T(33162) % (ready[0], total), 30 + int(65 * ready[0] / max(1, total)))
    if not todo:
        return ready[0], total
    queue = list(todo)
    lock = threading.Lock()

    def worker():
        while not should_stop():
            with lock:
                if not queue:
                    return
                stale, row_id = queue.pop(0)
            try:
                fetch(catalog.ROWS[row_id], row_id in ANIME_ROWS, stale)
            except Exception as error:         # un site en panne ne bloque pas l'ouverture
                kodi.log('Accueil, rangée %s : %s' % (row_id, error), xbmc.LOGWARNING)
            with lock:
                ready[0] += 1
                count = ready[0]
            report(T(33162) % (count, total), 30 + int(65 * count / max(1, total)))

    threads = [threading.Thread(target=worker) for _ in range(max(1, min(places or gate.places(), len(todo))))]
    for thread in threads:
        thread.daemon = True                   # au-delà du temps prévu, elles finissent en arrière-plan
        thread.start()
    budget = budget or (BOOT_BUDGET_LIGHT if light_mode() else BOOT_BUDGET)
    begin = clock()
    while any(t.is_alive() for t in threads) and not should_stop():
        if clock() - begin > budget:
            kodi.log('Accueil : ouvert après %d s, %d/%d rangées prêtes (le reste suit en arrière-plan)'
                     % (budget, ready[0], total))
            break
        sleep(0.2)
    return ready[0], total


def warm_catalog(should_stop=lambda: False, force=False, on_row=None):
    """Charge chaque rangée de l'accueil une fois, l'une après l'autre : l'accueil s'ouvre ensuite
    tout de suite. Renvoie le nombre de rangées prêtes."""
    from . import catalog, listing
    from .router import ANIME_ROWS
    if not kodi.has_addon(VSTREAM):
        return 0
    rows = [(r, catalog.ROWS[r]) for r in catalog.warm_order(with_kids_rows=kids_rows_wanted())]
    ready = 0
    completed = True
    for number, (row_id, path) in enumerate(rows, 1):
        if should_stop():
            completed = False                # repris plus tard : les rangées prêtes restent en cache
            break
        kodi.set_activity(T(32941) % (number, len(rows)))
        if on_row:
            on_row(number, len(rows))
        try:
            entries, _, _ = listing.fetch(path, True, row_id in ANIME_ROWS, force=force)
            ready += 1 if entries else 0
        except Exception as error:     # un site en panne ne bloque pas les autres rangées
            kodi.log('Préparation de %s : %s' % (row_id, error), xbmc.LOGWARNING)
    kodi.set_activity('')
    if completed and ready:
        kodi.set_setting('warm_done', 'true')
    kodi.log('Catalogue préparé : %d/%d rangées' % (ready, len(rows)))
    return ready


_NEWS = {'index': 0, 'found': 0, 'rows': set()}


def check_news(should_stop=lambda: False):
    """À chaque démarrage de Kodi : chaque rangée du catalogue est relue chez vStream, une à la
    fois et seulement quand la box ne fait rien ; les titres qui n'y étaient pas encore y entrent.
    Reprend où il s'était arrêté si la télécommande sert entre-temps. True une fois fini."""
    from . import catalog, listing
    from .router import ANIME_ROWS
    if not kodi.has_addon(VSTREAM):
        return True
    if 'rows_order' not in _NEWS:          # accueil, puis Films, Séries, Animés… (ordre du menu)
        _NEWS['rows_order'] = [(r, catalog.ROWS[r]) for r in catalog.warm_order(with_kids_rows=kids_rows_wanted())]
    rows = _NEWS['rows_order']
    from . import stall
    if not stall.online(timeout=4, should_stop=should_stop):
        # Wi-Fi pas encore là : chaque rangée lançait vStream pour rien (62 fois de suite), et ses
        # nouveautés n'étaient plus regardées jusqu'au prochain démarrage.
        return False
    while _NEWS['index'] < len(rows):
        if should_stop():
            kodi.set_activity('')
            return False
        row_id, path = rows[_NEWS['index']]
        kodi.set_activity(T(32970) % (_NEWS['index'] + 1, len(rows)))
        try:
            absent = listing.row_state(path, row_id in ANIME_ROWS) == 'missing'
            new = listing.check_row(path, row_id in ANIME_ROWS)
            if new:
                _NEWS['found'] += new
                _NEWS['rows'].add(row_id)
            elif absent and listing.row_state(path, row_id in ANIME_ROWS) != 'missing':
                _NEWS['rows'].add(row_id)        # elle n'avait pas répondu au démarrage : à afficher
        except Exception as error:     # un site en panne ne bloque pas les autres rangées
            kodi.log('Nouveautés de %s : %s' % (row_id, error), xbmc.LOGWARNING)
        _NEWS['index'] += 1
    kodi.set_activity('')
    kodi.log('Nouveautés : %d titres ajoutés (%s)' % (_NEWS['found'], ', '.join(sorted(_NEWS['rows'])) or '-'))
    if _NEWS['found']:
        kodi.notify(T(32971) % _NEWS['found'], ms=5000)
    return True


def news_rows():
    return set(_NEWS['rows'])


def reload_rows(row_ids):
    """Recharge les rangées affichées qui ont changé, sauf celle où se trouve la télécommande
    (Kodi remettrait la sélection au début). Renvoie les rangées qui restent à recharger."""
    if not row_ids:
        return set()
    from . import homerows
    browsing = kodi.browsing_rows()    # la télécommande est dans une rangée : les remplies plus tard
    stamp = str(int(time.time()))
    later = set()
    for n in range(1, SKIN_ROWS + 1):
        path = kodi.HOME.getProperty('raketa.r%d.path' % n)
        ours = set(row for row in row_ids if 'id=%s&' % row in path)
        if ours and browsing and not homerows.is_none(path):
            later |= ours              # (une rangée vide n'a pas de sélection à perdre)
        elif ours:
            base = path.split('raketa_new=')[0].rstrip('?&')
            kodi.HOME.setProperty('raketa.r%d.path' % n,
                                  base + ('&' if '?' in base else '?') + 'raketa_new=' + stamp)
    return later


REVIVE_EVERY = 600       # s entre deux essais d'une rangée affichée qui reste vide
_REVIVE = {'next': 0.0}


def revive_soon():
    """La connexion est revenue : les rangées vides sont relues tout de suite."""
    _REVIVE['next'] = 0.0


def revive_rows(should_stop=lambda: False, now=None):
    """Rangées affichées mais vides (site ou réseau en panne à ce moment-là) : relues au repos.
    Renvoie celles à recharger à l'écran."""
    from . import catalog, homerows, listing, stall
    from .router import ANIME_ROWS
    now = time.time() if now is None else now
    rows = [r for r in homerows.empty_ids() if r in catalog.ROWS]
    ready = set(r for r in rows if listing.row_state(catalog.ROWS[r], r in ANIME_ROWS) != 'missing')
    todo = [r for r in rows if r not in ready]
    if todo and now >= _REVIVE['next']:
        _REVIVE['next'] = now + REVIVE_EVERY
        if stall.online(timeout=4, should_stop=should_stop):
            for row_id in todo:
                if should_stop():
                    break
                if listing.fetch(catalog.ROWS[row_id], True, row_id in ANIME_ROWS, force=True)[0]:
                    ready.add(row_id)
    return ready


def row_properties():
    """Adresses des rangées de l'accueil qui montrent des titres de Raketa Flow."""
    names = ['raketa.r%d.path' % n for n in range(1, SKIN_ROWS + 1)]
    names += ['raketa.lists.r%d.path' % n for n in range(1, SKIN_ROWS + 1)]
    names += ['raketa.foryou.r%d.path' % n for n in range(1, SKIN_ROWS + 1)]
    names += ['raketa.%s.path' % one for one in ('queue', 'saga', 'because', 'downloads', 'foryou', 'shows',
                                                 'showsanime', 'showstv', 'newep')]
    return names


def restamp_rows():
    """Toutes les rangées relues : leur menu (appui long) dépend d'un réglage qui vient de changer,
    comme « Proposer Télécharger ». Kodi garde sinon les affiches déjà affichées telles quelles."""
    stamp = str(int(time.time()))
    count = 0
    for name in row_properties():
        path = kodi.HOME.getProperty(name)
        if not path.startswith('plugin://plugin.video.raketaflow/'):
            continue
        base = path.split('raketa_opt=')[0].rstrip('?&')
        kodi.HOME.setProperty(name, base + ('&' if '?' in base else '?') + 'raketa_opt=' + stamp)
        count += 1
    return count


def warm_now():
    """Réglages > « Préparer le catalogue maintenant » (avec une barre de progression)."""
    dialog = kodi.Bar(kodi.NAME, T(32942))

    def on_row(number, total):
        dialog.update(int(100 * (number - 1) / max(1, total)), kodi.NAME, T(32941) % (number, total))
    try:
        ready = warm_catalog(kodi.monitor().abortRequested, force=True, on_row=on_row)
    finally:
        dialog.close()
    kodi.notify(T(32943) % ready)
