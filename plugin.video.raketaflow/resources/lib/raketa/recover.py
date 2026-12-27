# -*- coding: utf-8 -*-
"""Kodi qui plante ou reste figé (écran noir) : Raketa Flow s'en remet tout seul.

- Au démarrage qui suit un arrêt brusque (repéré par crashwatch) : les caches sont vidés
  (fichiers temporaires de Kodi, listes enregistrées abîmées, cache de vStream s'il est abîmé),
  pour que Kodi ne reparte pas sur un fichier à moitié écrit au moment du plantage.
- Kodi qui replante peu après : « mode prudent » pendant 30 min (accueil ouvert sans le
  préparer, pas de bande-annonce, pas de torrents préparés en avance, analyse TV reportée).
- Kodi figé (l'écran ne répond plus, souvent noir) : un fil regarde si Kodi répond encore. S'il
  ne répond plus depuis 2 min, Raketa Flow le note puis ferme Kodi (comme « Forcer l'arrêt »),
  pour qu'on puisse le relancer ; le démarrage suivant vide les caches et le dit.
"""
import json
import os
import sqlite3
import threading
import time

from . import kodi
from .kodi import T

CRASHES = 'crashes.json'           # heures des derniers arrêts brusques
LOOP_WINDOW = 30 * 60              # deux arrêts brusques en 30 min : Kodi replante en boucle
SAFE_FOR = 30 * 60                 # puis mode prudent pendant 30 min
SAFE_PROPERTY = 'raketa.safe'      # Window(Home) : heure de fin du mode prudent
RECENT = 120                       # s : fichiers plus récents = de la session en cours, gardés
VSTREAM_CACHE = 'special://home/userdata/addon_data/plugin.video.vstream/video_cache.db'
PROBE_EVERY = 5                    # s entre deux questions à Kodi (« réponds-tu ? »)
FREEZE_NOTE = 20                   # s sans réponse : noté pour le rapport
FREEZE_QUIT = 180                  # s sans réponse : Kodi est fermé (réglage « freeze_quit »)
NAP = 0.2                          # s : pas des attentes des fils (arrêt de Kodi vu tout de suite)
# Écran noir sans apparence : Kodi retire l'apparence pendant qu'il la met à jour (UnloadSkin) et ne
# la remet qu'à la fin de l'installation. Si l'installation n'aboutit pas, l'écran reste noir.
SKIN_BEAT = 'raketa.skin.beat'     # Window(Home) : remis à 1 par l'apparence dès qu'on l'efface
SKIN_SEEN = 'raketa.skin.seen'     # Window(Home) : ce Kodi a vu le signe (reste après une relance du service)
SKIN_CHECK = 10                    # s entre deux regards
SKIN_ASLEEP = 60                   # s sans regard : la box dormait (ou l'heure a changé), on recommence à compter
BLACK_AFTER = 20                   # s sans apparence avant de la recharger
BLACK_IDLE = 30                    # … seulement si la télécommande a servi depuis (quelqu'un regarde)
BLACK_RETRY = 120                  # s entre deux essais
INSTALL_QUIET = 45                 # s sans fichier d'installation récent (Kodi a fini d'installer)
# Elementum ne crée son dossier qu'à son démarrage : retiré pendant qu'il tournait, plus aucun torrent donné en
# fichier .torrent (YTS…) ne partait jusqu'au prochain démarrage.
ELEMENTUM_TEMP, ELEMENTUM_KEPT = 'elementum', ('elementum_library', 'elementum_torrents')
BIG_JSON = 30 * 1048576            # gros fichiers (liste de chaînes) : pas relus après un plantage


# --- Nettoyage -----------------------------------------------------------------------------------

def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def clear_temp(folder, now=None, recent=RECENT):
    """Vide le dossier temporaire de Kodi (sauf ses journaux, les fichiers de la session en cours et les
    dossiers d'Elementum). Renvoie les octets libérés."""
    now = now or time.time()
    freed = 0
    if not folder or not os.path.isdir(folder):
        return 0
    for root, dirs, files in os.walk(folder, topdown=False):
        inside = os.path.relpath(root, folder).split(os.sep)
        if inside[0] in ELEMENTUM_KEPT:
            continue                           # sa bibliothèque et ses téléchargements
        for name in files:
            if root == folder and name.lower().endswith('.log'):
                continue                       # kodi.log / kodi.old.log : le rapport s'en sert
            path = os.path.join(root, name)
            try:
                if now - os.path.getmtime(path) < recent:
                    continue
                size = os.path.getsize(path)
                os.remove(path)
                freed += size
            except OSError:
                continue
        if root != folder and inside != [ELEMENTUM_TEMP]:
            try:
                os.rmdir(root)                 # dossier vidé (seulement s'il est vide)
            except OSError:
                pass
    return freed


def clear_bad_json(folder, now=None, recent=RECENT):
    """Listes enregistrées par Raketa Flow : retire celles qu'un plantage a laissées à moitié
    écrites (illisibles) et les fichiers temporaires abandonnés. Les bonnes restent : l'accueil
    s'ouvre aussi vite que d'habitude. Renvoie (fichiers retirés, octets libérés)."""
    now = now or time.time()
    removed, freed = 0, 0
    if not folder or not os.path.isdir(folder):
        return 0, 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            path = os.path.join(root, name)
            try:
                if now - os.path.getmtime(path) < recent:
                    continue
            except OSError:
                continue
            bad = name.endswith('.tmp')
            if not bad and name.endswith('.json') and _size(path) < BIG_JSON:
                try:
                    with open(path, encoding='utf-8') as handle:
                        json.load(handle)
                except ValueError:
                    bad = True
                except (IOError, OSError):       # la box refuse de l'ouvrir à cet instant : il n'est pas abîmé
                    continue
            if bad:
                size = _size(path)
                try:
                    os.remove(path)
                except OSError:
                    continue
                removed += 1
                freed += size
    return removed, freed


def clear_leftovers(folder, now=None, recent=RECENT):
    """Fichiers temporaires (.tmp) d'écritures jamais finies : une box pleine en gardait. Octets rendus."""
    now, freed = now or time.time(), 0
    for root, _dirs, files in os.walk(folder or ''):
        for name in files:
            path = os.path.join(root, name)
            try:
                if name.endswith('.tmp') and now - os.path.getmtime(path) >= recent:
                    size = os.path.getsize(path)
                    os.remove(path)
                    freed += size
            except OSError:
                continue
    return freed


def clear_folder_json(folder):
    """Toutes les listes enregistrées (Kodi replante en boucle : on repart de zéro)."""
    removed, freed = 0, 0
    if not folder or not os.path.isdir(folder):
        return 0, 0
    for name in os.listdir(folder):
        if name.endswith(('.json', '.tmp')):
            path = os.path.join(folder, name)
            size = _size(path)
            try:
                os.remove(path)
            except OSError:
                continue
            removed += 1
            freed += size
    return removed, freed


def check_sqlite(path, reset=False):
    """Base SQLite d'un cache (vStream) : 'ok', 'reset' (abîmée ou demandée : fichiers retirés,
    l'extension la recrée) ou '' (absente)."""
    if not path or not os.path.isfile(path):
        return ''
    if not reset:
        try:
            db = sqlite3.connect(path, timeout=2)
            try:
                row = db.execute('PRAGMA quick_check').fetchone()
            finally:
                db.close()
            if row and str(row[0]).lower() == 'ok':
                return 'ok'
        except sqlite3.Error:
            pass
    for suffix in ('', '-wal', '-shm', '-journal'):
        try:
            os.remove(path + suffix)
        except OSError:
            pass
    return 'reset'


# --- Plantages en série ------------------------------------------------------------------------

def _crashes_path():
    return kodi.profile_path(CRASHES)


def read_crashes(path=None):
    try:
        with open(path or _crashes_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        return [float(value) for value in data if isinstance(value, (int, float))]
    except (IOError, OSError, ValueError, TypeError):
        return []


def note_crash(when, path=None):
    """Retient l'heure d'un arrêt brusque (les 5 derniers). Renvoie la liste."""
    path = path or _crashes_path()
    times = (read_crashes(path) + [float(when)])[-5:]
    temp = path + '.tmp'
    try:
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump(times, handle)
        os.replace(temp, path)
    except (IOError, OSError):
        pass
    return times


def in_loop(times, now, lasted=None):
    """Deux arrêts brusques à moins de 30 min d'écart, le dernier récent : Kodi replante en boucle.

    lasted : durée de la séance qui vient de s'arrêter. Une soirée entière n'est pas une boucle, même si l'heure de
    la box (revenue en arrière sans internet) rapproche des coupures de courant de jours différents. Au-delà de
    trois jours, c'est l'heure qui a changé pendant la séance : la durée ne dit rien."""
    if lasted is not None and LOOP_WINDOW <= lasted < 3 * 86400:
        return False
    recent = sorted(t for t in times if -60 <= now - t < LOOP_WINDOW + SAFE_FOR)
    return any(b - a < LOOP_WINDOW for a, b in zip(recent, recent[1:]))


def safe_mode(now=None):
    """Mode prudent en cours (Kodi a replanté peu après son démarrage) ?"""
    try:
        until = float(kodi.HOME.getProperty(SAFE_PROPERTY) or 0)
    except ValueError:
        return False
    return (now or time.time()) < until


def _start_safe_mode(now):
    until = now + SAFE_FOR
    kodi.HOME.setProperty(SAFE_PROPERTY, str(int(until)))
    try:
        from . import trailer
        kodi.HOME.setProperty(trailer.OFF_UNTIL, str(int(until)))   # pas de bande-annonce
    except Exception:
        pass


# --- Après un arrêt brusque ----------------------------------------------------------------------

def _paths():
    import xbmcvfs
    return {
        'temp': xbmcvfs.translatePath('special://temp/'),
        'cache': os.path.dirname(kodi.profile_path('cache', 'x')),
        'profile': kodi.PROFILE,
        'vstream': xbmcvfs.translatePath(VSTREAM_CACHE),
    }


def after_crash(flag, now=None, paths=None):
    """Kodi s'est arrêté brusquement la fois d'avant (crashwatch l'a vu) : caches vidés, mode
    prudent si Kodi replante en boucle. Renvoie les lignes à ajouter au rapport."""
    now = now or time.time()
    if not kodi.setting_bool('crash_clean', True):
        return []
    paths = paths or _paths()
    lasted = flag['beat'] - flag['started'] if flag.get('beat') and flag.get('started') else None
    loop = in_loop(note_crash(flag.get('beat') or now), now, lasted)
    freed = clear_temp(paths['temp'], now)
    if loop:
        bad, cache_freed = clear_folder_json(paths['cache'])
    else:
        bad, cache_freed = clear_bad_json(paths['cache'], now)
    leftovers, left_freed = clear_bad_json(paths['profile'], now) if paths.get('profile') else (0, 0)
    freed += cache_freed + left_freed
    vstream = check_sqlite(paths.get('vstream'), reset=loop)
    lines = [T(33369) % (freed / 1048576.0)]
    if bad or leftovers:
        lines.append(T(33370) % (bad + leftovers))
    if vstream == 'reset':
        lines.append(T(33371))
    if loop:
        _start_safe_mode(now)
        lines.append(T(33372))
    for line in lines:
        kodi.log('Récupération après l’arrêt brusque : %s' % line)
    return lines


# --- Kodi figé -----------------------------------------------------------------------------------

class FreezeWatch(object):
    """Un fil pose régulièrement une question simple à Kodi (l'heure affichée). Quand Kodi est
    figé, la question reste sans réponse : un second fil, qui ne parle pas à Kodi, le voit.

    L'horloge est monotone : une box mise en veille (télé éteinte) ne compte pas comme figée."""

    def __init__(self, aborting, probe=None, clock=None, sleep=time.sleep, quit=None, note=None,
                 quit_wanted=None, busy=None):
        import xbmc
        self.aborting = aborting
        self.probe = probe or (lambda: xbmc.getInfoLabel('System.Time'))
        self.clock = clock or time.monotonic
        self.sleep = sleep
        self.quit = quit or (lambda: os._exit(3))
        self.note = note or _note_frozen
        self.quit_wanted = quit_wanted or (lambda: kodi.setting_bool('freeze_quit', True))
        # Une vidéo ou une chaîne s'ouvre ou joue : Kodi peut attendre longtemps un serveur lent
        # (chaîne TV morte) sans être planté. Jamais fermé dans ce cas, seulement noté.
        self.busy = busy or (lambda: False)
        self.calling = 0.0               # heure du début de la question en cours (0 : aucune)
        self.noted = 0
        self.stopped = False

    def start(self):
        for target in (self._probe_loop, self._watch_loop):
            worker = threading.Thread(target=target)
            worker.daemon = True
            worker.start()

    def stop(self):
        self.stopped = True

    def _done(self):
        return self.stopped or self.aborting()

    def _nap(self, seconds):
        """Attente par petits pas : Kodi qui s'arrête (ou met Raketa Flow à jour) n'attend pas.
        Kodi attend la fin de chaque fil de l'extension et tue le service au bout de 5 s."""
        left = seconds
        while left > 0 and not self._done():
            step = min(NAP, left)
            self.sleep(step)
            left -= step

    def ask(self):
        self.calling = self.clock()
        try:
            self.probe()
        finally:
            self.calling = 0.0

    def _probe_loop(self):
        while not self._done():
            self.ask()
            self._nap(PROBE_EVERY)

    def frozen_for(self, now=None):
        if not self.calling:
            return 0.0
        return max(0.0, (now if now is not None else self.clock()) - self.calling)

    def check(self, now=None):
        """'' tant que Kodi répond, 'noted' (figé, noté pour le rapport), 'quit' (Kodi fermé)."""
        if self._done():
            return ''
        frozen = self.frozen_for(now)
        if frozen < FREEZE_NOTE:
            if self.noted:
                self.noted = 0
                self.note(0, False)          # Kodi répond de nouveau : rien à signaler
            return ''
        if int(frozen) // 10 != self.noted // 10:
            self.noted = int(frozen)
            self.note(int(frozen), False)
        if frozen >= FREEZE_QUIT and self.quit_wanted() and not self.busy() and not self._done():
            self.note(int(frozen), True)
            kodi.log('Kodi ne répond plus depuis %d s (écran figé) : fermé par Raketa Flow' % int(frozen))
            self.quit()
            return 'quit'
        return 'noted'

    def _watch_loop(self):
        while not self._done():
            self._nap(2)
            try:
                self.check()
            except Exception as error:       # le guet ne doit jamais tomber
                kodi.log('Guet de Kodi figé : %s' % error)


def skin_rescue(lost_since, now, idle, playing, installing, last_try):
    """Apparence absente depuis `lost_since` (0 : présente) : 'reload' quand il faut la recharger.
    Seulement si quelqu'un appuie sur la télécommande devant l'écran noir (`idle` court), rien ne
    joue, Kodi n'installe plus rien et le dernier essai est assez loin."""
    if not lost_since or now - lost_since < BLACK_AFTER:
        return ''
    if playing or installing or idle > BLACK_IDLE:
        return ''
    if last_try and now - last_try < BLACK_RETRY:
        return ''
    return 'reload'


def installing_addons(now=None, folders=None):
    """Kodi télécharge ou installe une extension : fichier récent dans addons/packages ou temp."""
    now = now or time.time()
    if folders is None:
        import xbmcvfs
        folders = [xbmcvfs.translatePath('special://home/addons/%s' % name) for name in ('packages', 'temp')]
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in [''] + names:
            try:
                if now - os.path.getmtime(os.path.join(folder, name)) < INSTALL_QUIET:
                    return True
            except OSError:
                continue
    return False


def note_black(seconds):
    """Écran noir (apparence absente) depuis `seconds` s, pour le rapport du démarrage suivant."""
    from . import crashwatch

    def change(data):
        if not data.get('running'):
            return False
        if seconds:
            data['black'] = int(seconds)
        else:
            data.pop('black', None)
    crashwatch.update_flag(change)


def note_away(away):
    """Kodi passé derrière une autre application (bouton Accueil) : il ne dessine plus, et Android peut
    le fermer pour faire de la place. Le démarrage suivant n'y voit ni écran noir ni plantage."""
    from . import crashwatch

    def change(data):
        if not data.get('running') or (bool(data.get('away')) == bool(away) and 'black' not in data):
            return False                       # (déjà noté : pas d'écriture toutes les 10 s)
        data.pop('black', None)
        if away:
            data['away'] = 1
        else:
            data.pop('away', None)
    crashwatch.update_flag(change)


def _note_frozen(seconds, closing):
    """Kodi figé depuis `seconds` s (0 : il répond de nouveau) : écrit dans l'état de la session
    (crashwatch), lu au démarrage suivant. Ne parle pas à Kodi (il ne répond plus)."""
    from . import crashwatch

    def change(data):
        if not data.get('running'):
            return False
        if seconds:
            data['frozen'] = seconds
            if closing:
                data['frozen_quit'] = True
        else:
            data.pop('frozen', None)
    crashwatch.update_flag(change)
