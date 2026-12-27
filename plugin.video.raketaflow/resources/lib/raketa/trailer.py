# -*- coding: utf-8 -*-
"""Bande-annonce pendant la recherche des liens.

Pendant que Raketa Flow cherche la meilleure source, la bande-annonce du titre joue dans un cadre,
à droite du résumé (écran de chargement du skin). Elle vient de la fiche TMDB (vidéo YouTube, lue
par l'extension YouTube de Kodi) ou de l'élément lui-même s'il en donne une.

Elle s'arrête avant que la vraie vidéo ne parte, en douceur : Kodi, lui, coupe le son net (un « ploc »),
alors on le baisse d'abord, puis on le lui rend. Tant qu'elle joue, la propriété PROPERTY porte son
adresse : le service de Raketa Flow ignore alors cette lecture (pas de reprise, pas d'épisode
suivant, pas de sous-titres, pas d'écran « Chargement… »).

Jamais pendant que Kodi attend encore la réponse de Raketa Flow pour le film (before_play lui
répond d'abord) : une lecture lancée pendant cette attente s'imbrique dans celle du film, et Kodi
peut planter. Le film ne part qu'une fois la bande-annonce partie ou abandonnée.
"""

import math
import os
import threading
import time

import xbmc

from . import kodi

PROPERTY = 'raketa.trailer'              # adresse de la bande-annonce voulue ou en cours
OWNER = 'raketa.trailer.owner'           # la recherche à qui elle est (deux épisodes ont la même adresse)
MUTED = 'raketa.trailer.muted'           # le son de Kodi a été coupé pour elle
# Son rendu : Kodi montre alors sa barre de volume une seconde ; le skin la garde cachée tant que
# cette propriété est posée, et l'efface quand la barre se ferme (DialogVolumeBar.xml).
UNMUTING = 'raketa.trailer.unmuting'
# Gardé aussi sur le disque : Kodi coupé net pendant la bande-annonce sans le son (plantage, box
# éteinte) restait muet au démarrage suivant, sans rien pour le dire. Le service rend alors le son.
MUTED_FILE = 'trailer_muted'
# Le même filet pour la fin en douceur : volume de Kodi (0 à 100) à remettre, et l'heure du début.
FADED = 'raketa.trailer.volume'
FADED_FILE = 'trailer_volume'
YOUTUBE = 'plugin.video.youtube'
YOUTUBE_PLAY = 'plugin://plugin.video.youtube/play/?video_id=%s'

SOUND, SILENT, OFF = 0, 1, 2
BEAT = 'raketa.trailer.beat'            # heure du dernier signe de vie de la recherche qui la montre
SHOWN = 'raketa.trailer.shown'          # l'image avance : le cadre s'affiche (jamais un cadre noir)
# Demandée « en fenêtre » mais pas encore partie. Kodi retient « démarrer en fenêtre » jusqu'à la
# lecture suivante si celle-ci n'est jamais allée jusqu'au bout (YouTube en échec, recherche coupée) :
# le film d'après partirait alors derrière l'accueil (son et « Reprise à 2:30 » sans l'image, vu sur
# une Mi Box 2 en 2.14.5). Le service remet cette lecture-là en plein écran (service._bring_to_front).
WINDOWED = 'raketa.trailer.windowed'
START_WAIT = 12        # secondes : bande-annonce demandée mais pas encore partie (YouTube la prépare)
LEFT_TURNS = 20        # tours de 0,1 s sans rien, après Retour : la bande-annonce demandée ne partira plus
PAUSE_AFTER_FAILURE = 6 * 3600   # YouTube n'a rien donné : plus de bande-annonce pendant 6 h
OFF_UNTIL = 'raketa.trailer.off_until'  # Kodi ne dit pas quand YouTube échoue : on ne l'attend qu'une fois
STALE = 15             # secondes sans signe de vie : la recherche a disparu, la bande-annonce aussi
PLAYING_PROPERTY = 'raketa.playing'      # même nom que player.PLAYING_PROPERTY (vraie lecture)


def mode():
    return kodi.setting_int('trailer_search', SOUND)


def address(value, has_youtube=True):
    """Adresse lisible par Kodi : clé YouTube, adresse de l'extension YouTube ou lien direct.

    '' si rien d'utilisable (vStream met « plugin » quand il n'a pas de bande-annonce)."""
    value = (value or '').strip()
    if not value:
        return ''
    if value.startswith('plugin://'):
        if value.startswith('plugin://' + YOUTUBE + '/') and has_youtube:
            return value
        return ''
    if value.startswith(('http://', 'https://')):
        return value
    if len(value) == 11 and all(c.isascii() and (c.isalnum() or c in '-_') for c in value):
        return YOUTUBE_PLAY % value if has_youtube else ''      # identifiant YouTube : 11 caractères
    return ''


def _alive(now=None):
    try:
        return (now or time.time()) - float(kodi.HOME.getProperty(BEAT) or 0) < STALE
    except ValueError:
        return False


def playing():
    """Une bande-annonce joue (ou va jouer), sa recherche est toujours là, et aucune vraie vidéo n'a
    été lancée depuis. Vaut aussi pour celle lancée depuis la page d'un titre : le service ne la
    suit pas comme une vraie lecture (pas de sous-titres, pas de reprise, pas d'« À suivre »)."""
    return page_playing() or (bool(kodi.HOME.getProperty(PROPERTY))
                              and not kodi.HOME.getProperty(PLAYING_PROPERTY) and _alive())


def on_screen():
    """Une recherche montre (ou va montrer) sa bande-annonce, même si une vraie lecture a été
    annoncée : la vidéo qui joue peut être la bande-annonce, qui doit rester dans son cadre."""
    return bool(kodi.HOME.getProperty(PROPERTY)) and _alive()


def cleanup_stale(player=None):
    """Service : une recherche arrêtée net (Kodi a coupé l'extension) laisse sa bande-annonce derrière
    elle. Sans nettoyage, le service prendrait toute lecture pour une bande-annonce (plus de reprise,
    plus d'épisode suivant…). Renvoie True si quelque chose a été nettoyé."""
    url = kodi.HOME.getProperty(PROPERTY)
    if not url or _alive():
        return False
    for name in (OWNER, PROPERTY, BEAT, SHOWN):
        kodi.HOME.clearProperty(name)
    player = player or xbmc.Player()
    try:
        if not kodi.HOME.getProperty(PLAYING_PROPERTY) and player.isPlaying() and player.getPlayingFile() == url:
            kodi.stop_player()
    except RuntimeError:
        pass
    restore_sound()
    kodi.log('Bande-annonce laissée par une recherche interrompue : nettoyée')
    return True


def close_failure():
    """L'extension YouTube n'a rien donné : Kodi affiche « Échec de la lecture » par-dessus l'écran
    de recherche. On le referme. True s'il était là."""
    if xbmc.getCondVisibility('Window.IsVisible(okdialog)'):
        xbmc.executebuiltin('Dialog.Close(okdialog,true)')
        return True
    return False


def _set_mute(on):
    kodi.jsonrpc('Application.SetMute', {'mute': bool(on)})


def _mute_file():
    return kodi.profile_path(MUTED_FILE)


def _note_muted(on):
    try:
        if on:
            with open(_mute_file(), 'w') as handle:
                handle.write(str(time.time()))
        elif os.path.exists(_mute_file()):
            os.remove(_mute_file())
    except OSError as error:
        kodi.log('Son de la bande-annonce : %s' % error, xbmc.LOGWARNING)


def restore_sound():
    """Rend le son si c'est la bande-annonce qui l'avait coupé ou baissé (sans faire voir la barre de
    volume de Kodi : MUTED n'est effacé qu'une fois le son rendu, UNMUTING couvre la seconde qui suit)."""
    if _faded()[0]:
        give_volume_back()
    if kodi.HOME.getProperty(MUTED):
        # (son déjà rendu à la main : pas de barre de volume à venir, donc pas d'UNMUTING, qui
        # resterait posé et cacherait la barre de volume pour de bon)
        if xbmc.getCondVisibility('Player.Muted'):
            kodi.HOME.setProperty(UNMUTING, '%.3f' % time.time())
            _set_mute(False)
        kodi.HOME.clearProperty(MUTED)
        _note_muted(False)


# --- Fin en douceur --------------------------------------------------------------------------------

FADE_FOR = 0.5         # s : le son descend jusqu'à zéro
FADE_STEPS = 12        # par petites marches égales (une grande marche s'entendrait aussi)
FADE_LAST = (0.4, 0.2, 0)     # la dernière en trois : sur un PC sous Linux, le son est encore à un quart à ce moment-là
FADE_LATE = 1.0        # s : box chargée, Kodi applique les marches en retard ; on attend la dernière, pas plus
FADE_TAIL = 0.45       # s : Kodi et la box préparent le son jusqu'à une demi-seconde d'avance, et l'arrêt jette
#                        ce qui attend : on laisse sortir la fin, sinon la coupure s'entend quand même
KNOWN_LINKS = 0.7      # s laissées à une recherche déjà faite pour répondre avant de lancer la bande-annonce
FADE_MAX = 8           # s : un fondu ne dure jamais aussi longtemps ; au-delà, celui qui le faisait a été tué


def _volume(muted=False):
    """Volume de Kodi, 0 à 100. -1 : illisible, ou son coupé (muted : le volume réglé, même son coupé)."""
    found = kodi.jsonrpc('Application.GetProperties', {'properties': ['volume', 'muted']}) or {}
    value = found.get('volume')
    return value if isinstance(value, int) and (muted or not found.get('muted')) else -1


def _set_volume(percent):
    """Sans la barre de volume de Kodi. L'ordre est fait par le fil principal de Kodi, à son tour : le volume
    rendu juste après un arrêt ne l'est vraiment qu'une fois la vidéo fermée."""
    xbmc.executebuiltin('SetVolume(%.2f)' % percent)


def _note_faded(percent):
    try:
        if percent:
            with open(kodi.profile_path(FADED_FILE), 'w') as handle:
                handle.write('%d' % percent)
        elif os.path.exists(kodi.profile_path(FADED_FILE)):
            os.remove(kodi.profile_path(FADED_FILE))
    except OSError as error:
        kodi.log('Son de la bande-annonce : %s' % error, xbmc.LOGWARNING)


def _faded():
    """(volume à remettre, depuis combien de secondes). (0, 0) : rien à remettre."""
    percent, _, since = kodi.HOME.getProperty(FADED).partition('@')
    try:
        return int(percent), abs(time.time() - float(since))
    except ValueError:
        return 0, 0


def fade_out(goes_on=lambda: True, sleep=time.sleep):
    """Baisse le son de Kodi jusqu'à zéro, et attend qu'on ne l'entende plus. goes_on() : la bande-annonce joue
    encore. Renvoie le volume à remettre avec give_volume_back(), 0 si rien n'a été baissé (son coupé, ou déjà
    à zéro)."""
    now = _volume()
    if now <= 0:
        return 0
    # (un fondu interrompu juste avant : le volume lu est déjà baissé, le vrai est celui qu'il avait noté)
    before = max(now, _faded()[0])
    _note_faded(before)
    kodi.HOME.setProperty(FADED, '%d@%.3f' % (before, time.time()))
    # Le volume de Kodi compte en décibels (0 à 100 = -60 à 0 dB) : ces valeurs font descendre le son tout droit.
    levels = [max(0.0, now + 100 * math.log10(1.0 - float(step) / FADE_STEPS) / 3) for step in range(1, FADE_STEPS)]
    for level in FADE_LAST:
        levels.append(min(levels[-1], level * now))       # (volume déjà bas : ne remonte jamais)
    began, step = time.time(), 0
    while step < len(levels):
        # Box lente : chaque marche prend du retard, on en saute une sur deux pour que le fondu reste court.
        if step and step < len(levels) - 1 and (time.time() - began) * len(levels) > (step + 1) * FADE_FOR:
            step += 1
        _set_volume(levels[step])
        step += 1
        sleep(FADE_FOR / len(levels))
        if not goes_on():
            return before
    # (à la montre aussi, pas seulement au nombre de tours : demander quelque chose à Kodi prend le temps d'une image)
    late = time.time() + FADE_LATE
    for _ in range(int(FADE_LATE / 0.05)):
        if _volume() <= 0 or time.time() >= late:
            break
        sleep(0.05)
    end = time.time() + FADE_TAIL
    for _ in range(9):
        if time.time() >= end or not goes_on():
            break
        sleep(FADE_TAIL / 9)
    return before


def _close_volume_bar():
    """Kodi ouvre sa barre de volume quand il démarre à zéro (ou qu'on y touche à zéro), et ne la referme plus."""
    if xbmc.getCondVisibility('Window.IsVisible(volumebar)'):
        xbmc.executebuiltin('Dialog.Close(volumebar,true)')


def give_volume_back(percent=0, wait=0, closing=lambda: False, sleep=time.sleep):
    """Remet le volume d'avant le fondu (celui que fade_out a rendu, sinon celui qu'il a noté). La note n'est
    effacée qu'une fois le volume relu : sinon le service recommence (il ne doit jamais rester à zéro).
    True : plus rien à remettre."""
    percent = percent or _faded()[0]
    if not percent:
        return True
    low = _volume(muted=True)
    _set_volume(percent)
    end = time.time() + wait
    for _ in range(int(wait / 0.05) + 1):
        now = _volume(muted=True)
        # Remis (ou remis, puis baissé par l'utilisateur lui-même). Un volume qui n'est pas remonté, ou que Kodi ne
        # dit plus, n'est pas remis : Kodi qui se ferme ne fait plus les ordres, mais enregistre le volume baissé.
        if now >= percent - 1 or (now > low >= 0 and now * 2 >= percent):
            kodi.HOME.clearProperty(FADED)
            _note_faded(0)
            _close_volume_bar()
            return True
        if closing() or time.time() >= end:
            break
        sleep(0.05)
    return False


def expire_fade():
    """Le service : le script qui baissait le son a été tué avant de le rendre. True si le volume a été remis."""
    percent, age = _faded()
    if not percent or age < FADE_MAX:
        return False
    if not give_volume_back(wait=0.3):
        return False                       # (on recommence au prochain tour)
    kodi.log('Volume rendu : la fin d\'une bande-annonce avait été interrompue')
    return True


UNMUTING_FOR = 5                    # s : la barre de volume de Kodi a eu le temps de passer


def expire_unmuting(now=None):
    """Le service efface UNMUTING au bout de quelques secondes, même si la barre de volume de
    Kodi ne s'est jamais ouverte (sinon elle resterait cachée). True s'il a été effacé."""
    value = kodi.HOME.getProperty(UNMUTING)
    if not value:
        return False
    try:
        old = (now or time.time()) - float(value) >= UNMUTING_FOR
    except ValueError:
        old = True                     # ancienne valeur ('1') : effacée
    if old:
        kodi.HOME.clearProperty(UNMUTING)
    return old


def _volume_after_crash():
    """Kodi arrêté pendant les quelques dixièmes de seconde du fondu : le volume baissé a pu être enregistré."""
    path = kodi.profile_path(FADED_FILE)
    if kodi.HOME.getProperty(FADED) or not os.path.exists(path):
        return False
    try:
        with open(path) as handle:
            percent = int(handle.read().strip() or 0)
    except (OSError, ValueError):
        percent = 0
    _note_faded(0)
    if not _volume(muted=True) < percent <= 100:
        return False
    _set_volume(percent)
    xbmc.executebuiltin('Dialog.Close(volumebar,true)')       # (Kodi l'ouvre à cet instant, et la garderait)
    kodi.log('Volume rendu : Kodi s\'était arrêté à la fin d\'une bande-annonce')
    return True


def restore_after_crash():
    """Démarrage du service : la bande-annonce avait coupé (ou baissé) le son et Kodi s'est arrêté net avant
    de le rendre. True si le son a été rendu."""
    return any([_volume_after_crash(), _mute_after_crash()])


def _mute_after_crash():
    if kodi.HOME.getProperty(MUTED) or not os.path.exists(_mute_file()):
        return False
    _note_muted(False)
    if not xbmc.getCondVisibility('Player.Muted'):
        return False
    kodi.HOME.setProperty(UNMUTING, '%.3f' % time.time())
    _set_mute(False)
    kodi.log('Son rendu : Kodi s\'était arrêté pendant une bande-annonce sans le son')
    return True


def _quiet_youtube():
    """L'extension YouTube pose sa question d'assistant au premier lancement, par-dessus l'écran de
    recherche : on la lui épargne (l'assistant reste dans les réglages de YouTube)."""
    try:
        import xbmcaddon
        addon = xbmcaddon.Addon(YOUTUBE)
        if addon.getSetting('kodion.setup_wizard') != 'false':
            addon.setSetting('kodion.setup_wizard', 'false')
        try:
            runs = int(addon.getSetting('kodion.setup_wizard.forced_runs') or 0)
        except ValueError:
            runs = 0
        if runs < 2:
            addon.setSetting('kodion.setup_wizard.forced_runs', '2')
    except Exception as error:          # extension absente ou réglages illisibles : tant pis
        kodi.log('YouTube : %s' % error, xbmc.LOGDEBUG)


_NO_TIME = ('', '00:00', '0:00', '00:00:00', '0:00:00')


class _Events(object):
    """Sait si la bande-annonce a démarré, montré sa première image, échoué ou fini.

    Aucun objet de Kodi n'est créé dans le fil de la bande-annonce : Kodi envoie les événements
    d'un xbmc.Player (ou d'un xbmc.Monitor) au fil qui l'a créé, même une fois ce fil terminé, et
    finit par planter (vu sur Kodi 21 : bande-annonce, puis plantage au lancement du film). Le
    lecteur vient du fil de l'extension, qui vit jusqu'au bout ; l'état se lit sans s'y abonner."""

    def __init__(self, player, closing=lambda: False, owner=lambda: True, left=lambda: False):
        self.player = player
        self.closing = closing            # Kodi se ferme (lu sur le Monitor de l'extension)
        self.owner = owner                # aucune autre recherche n'a lancé la sienne depuis
        self.left = left                  # l'utilisateur a appuyé sur Retour
        self.url = ''
        self.started = threading.Event()
        self.shown = threading.Event()
        self.over = threading.Event()
        self.asked_at = time.time()
        self.file = ''                    # ce que Kodi joue une fois l'adresse YouTube trouvée
        self.stopping = threading.Lock()
        self.stopped = False

    def play(self, url, item, windowed):
        """Kodi doit être libre (attendu avant, hors du verrou de Trailer) : sinon rien n'est lancé."""
        self.asked_at = time.time()
        self.url = url
        if kodi.wait_free(0):
            self.player.play(url, item, windowed)
        else:
            self.over.set()               # pas lancée : stop() n'a rien à attendre

    def _mine(self):
        """C'est encore elle qui joue (ni finie, ni remplacée par une chaîne ou une vraie vidéo)."""
        if self.over.is_set() or kodi.HOME.getProperty(PLAYING_PROPERTY) or not self.owner() \
                or not xbmc.getCondVisibility('Player.HasMedia'):
            return False
        return not self.file or _playing_file(self.player) in ('', self.file)

    def _whose(self):
        """Ce qui vient de démarrer : 'elle', 'autre' (chaîne, bande-annonce d'une autre recherche ou d'une page),
        ou '' (Kodi ne le dit qu'après un dixième de seconde). Retour pendant que YouTube la préparait : elle ne
        part jamais, et la vidéo suivante, prise pour elle, était arrêtée aussitôt."""
        path = xbmc.getInfoLabel('Player.FilenameAndPath')     # (getPlayingFile donne le flux, pas « pvr:// »)
        if not self.owner() or page_playing() or path.startswith('pvr://'):
            return 'autre'
        if not self.left() or path == self.url:
            return 'elle'
        return 'autre' if path else ''

    def stop(self):
        """L'arrête, le son baissé d'abord. Demandé par deux fils (Retour, puis fin de la recherche) : une seule
        fois, et le deuxième attend que ce soit fait."""
        with self.stopping:
            if self.stopped:
                return
            self.stopped = True
            if self.owner():
                kodi.HOME.clearProperty(SHOWN)           # l'image s'efface avec le son
            volume = 0
            self.file = self.file or _playing_file(self.player)
            try:
                # (le son part une demi-seconde avant que l'image n'avance : arrêtée à ce moment-là, elle s'entend)
                heard = self.shown.is_set() or xbmc.getCondVisibility('Player.HasVideo + !Player.Caching')
                if heard and mode() != SILENT:
                    volume = fade_out(lambda: self._mine() and not self.closing())
                if self._mine():
                    kodi.stop_player()
            finally:
                give_volume_back(volume, 3, self.closing)     # (attend la fermeture : Kodi fait les deux dans l'ordre)

    def poll(self):
        if self.over.is_set():
            return
        if xbmc.getCondVisibility('Player.HasMedia'):
            whose = 'elle' if self.started.is_set() else self._whose()
            if whose != 'elle':
                if whose:
                    self.over.set()
                return
            self.started.set()
            if (not self.shown.is_set() and xbmc.getCondVisibility('Player.HasVideo + !Player.Caching')
                    and xbmc.getInfoLabel('Player.Time') not in _NO_TIME):
                self.file = _playing_file(self.player)
                self.shown.set()                 # l'image avance : le cadre peut s'afficher
        elif self.started.is_set():
            self.over.set()                      # finie, arrêtée ou en échec


class Trailer(object):
    """Une bande-annonce pour une recherche : start() au début, stop() avant la vraie lecture."""

    def __init__(self, work_info, finder=None, before_play=None):
        self.work_info = work_info
        self.finder = finder or _from_tmdb
        self.before_play = before_play         # répond à Kodi pour le film avant la bande-annonce
        self.cancelled = threading.Event()
        self.left = threading.Event()          # Retour : l'utilisateur est parti
        self.done = threading.Event()          # stop() fini : le fil de la bande-annonce s'en va
        self.mark = '%x-%.6f' % (id(self), time.time())
        self.lock = threading.Lock()
        self.events = None
        self.url = ''
        self.monitor = xbmc.Monitor()          # créés ici, dans le fil de l'extension (voir _Events)
        self.player = xbmc.Player()

    def wanted(self):
        # Seul le réglage décide, sur chaque box (2.11.1) : la mémoire ne distingue pas une Mi Box 2
        # d'une Mi Box S (2 Go chacune), et la 2.11.0 l'avait coupée sur les deux sans le dire.
        if mode() == OFF or not (self.work_info.get('trailer') or self.work_info.get('tmdb')):
            return False
        try:
            return time.time() >= float(kodi.HOME.getProperty(OFF_UNTIL) or 0)
        except ValueError:
            return True

    def start(self):
        if not self.wanted():
            return
        worker = threading.Thread(target=self._run)
        worker.daemon = True
        worker.start()

    def _run(self):
        began = time.time()
        has_youtube = kodi.has_addon(YOUTUBE)
        url = address(self.work_info.get('trailer'), has_youtube)
        if not url:
            url = address(self.finder(self.work_info), has_youtube)
        if not url or self.cancelled.is_set():
            return
        for _ in range(20):             # la bande-annonce d'un titre quitté à l'instant finit de s'effacer
            if not on_screen() or not xbmc.getCondVisibility('Player.HasMedia') or self.cancelled.wait(0.1):
                break
        if xbmc.getCondVisibility('Player.HasMedia'):
            return                      # autre chose joue encore (épisode précédent, TV) : on n'y touche pas
        if url.startswith('plugin://' + YOUTUBE):
            _quiet_youtube()
        # Liens déjà connus : la recherche finit aussitôt, et une bande-annonce lancée pour rien ferait attendre
        # le film le temps que YouTube réponde.
        if self.cancelled.wait(max(0.0, began + KNOWN_LINKS - time.time())):
            return
        if self.before_play is not None and not self.before_play():
            return                      # Kodi n'a pas pu être libéré (recherche passée en arrière-plan)
        # Kodi qui attend encore une autre extension : on attend ici, hors du verrou (stop() n'attend
        # jamais derrière cette attente, la vraie vidéo n'est pas retardée).
        if not kodi.wait_free(10, self.cancelled.is_set):
            return
        with self.lock:
            if self.cancelled.is_set():
                return
            self.url = url
            kodi.HOME.setProperty(OWNER, self.mark)
            kodi.HOME.setProperty(BEAT, str(time.time()))
            kodi.HOME.setProperty(PROPERTY, url)
            if mode() == SILENT and not xbmc.getCondVisibility('Player.Muted'):
                kodi.HOME.setProperty(MUTED, '1')   # (avant : la barre de volume reste cachée)
                kodi.HOME.clearProperty(UNMUTING)
                _note_muted(True)
                _set_mute(True)
            self.events = _Events(self.player, self.monitor.abortRequested, self._owns, self.left.is_set)
            item = kodi.card(self.work_info.get('title', ''), path=url)
            kodi.log('Bande-annonce pendant la recherche : %s' % url)
            kodi.HOME.setProperty(WINDOWED, '1')
            self.events.play(url, item, True)        # dans le cadre de l'écran, pas en plein écran
        # Ce fil suit la bande-annonce jusqu'à ce que stop() ait fini (au plus une heure).
        begin = time.time()
        limit = begin + 3600
        events = self.events
        gone = 0
        quiet = 0
        stopped = False
        shown = False
        while not self.done.is_set() and time.time() < limit:
            kodi.HOME.setProperty(BEAT, str(time.time()))
            if events is not None:
                events.poll()
                if events.started.is_set() and kodi.HOME.getProperty(WINDOWED):
                    kodi.HOME.clearProperty(WINDOWED)   # partie : Kodi a oublié « en fenêtre »
            if events is not None and not shown and getattr(events, 'shown', events.started).is_set():
                shown = True
                if not self.cancelled.is_set():
                    kodi.HOME.setProperty(SHOWN, '1')
            if (events is not None and self.cancelled.is_set() and not stopped and events.started.is_set()
                    and not events.over.is_set() and not kodi.HOME.getProperty(PLAYING_PROPERTY)):
                stopped = True              # partie après la fin de la recherche (Retour) : arrêtée aussitôt
                events.stop()
            if events is not None and not events.started.is_set() and not events.over.is_set():
                # YouTube n'a rien donné (vidéo bloquée, extension en panne) : pas de message
                # d'erreur par-dessus la recherche, et le film n'attend plus.
                failed = close_failure()
                late = time.time() - begin > START_WAIT
                if self.left.is_set():
                    # Retour pendant que YouTube la préparait : Kodi abandonne sa demande, elle ne partira plus.
                    # YouTube n'est pas en panne : les recherches suivantes gardent leur bande-annonce.
                    quiet = quiet + 1 if kodi.wait_free(0) else 0
                    if failed or late or quiet >= LEFT_TURNS:
                        events.over.set()
                elif failed or late:
                    kodi.log('Bande-annonce : pas de vidéo, abandonnée (plus de bande-annonce pendant 6 h)')
                    kodi.HOME.setProperty(OFF_UNTIL, str(time.time() + PAUSE_AFTER_FAILURE))
                    events.over.set()
            if self.monitor.abortRequested():
                break
            if self.cancelled.is_set() and events is not None and events.over.is_set():
                gone = gone or time.time()
                if time.time() - gone > 1:           # (le service a reçu la fin de la bande-annonce)
                    self._clear()                    # Retour : la recherche continue à côté, mais une chaîne lancée
                    break                            # maintenant est une vraie lecture, avec son son
            time.sleep(0.1)

    def _owns(self):
        return kodi.HOME.getProperty(OWNER) == self.mark

    def _clear(self):
        """Plus de bande-annonce : rien ne reste de celle-ci. Celle d'un autre titre (ou de l'épisode d'après, à la
        même adresse), lancé pendant que celui-ci cherchait encore, n'est pas touchée."""
        if self._owns():
            for name in (OWNER, PROPERTY, BEAT, SHOWN):
                kodi.HOME.clearProperty(name)
            restore_sound()

    def stop(self, wait=True, left=False):
        """Arrête la bande-annonce (ou empêche qu'elle parte). Ne touche jamais une vraie vidéo.
        wait=False (Retour pendant la recherche, ou liens trouvés mais encore à vérifier) : rend la main tout de
        suite ; la bande-annonce s'efface à côté (ou dès qu'elle part), et un stop() normal suit avant toute
        vraie lecture. left : l'utilisateur a appuyé sur Retour."""
        if left:
            self.left.set()
        self.cancelled.set()
        if not wait:
            return
        with self.lock:
            events, self.events = self.events, None
            if events is None:
                self.done.set()
                return
            try:
                # Demandée mais pas encore partie : on attend qu'elle parte (ou échoue) pour l'arrêter,
                # sinon elle partirait après la vraie vidéo et la remplacerait (et Kodi, qui
                # préparerait les deux à la fois, peut planter).
                # (compté depuis la demande de la bande-annonce, pas depuis la fin de la recherche)
                deadline = min(time.time(), getattr(events, 'asked_at', time.time())) + START_WAIT + 2
                while not events.started.is_set() and not events.over.is_set() and time.time() < deadline:
                    if self.monitor.abortRequested():
                        break
                    if close_failure():
                        if not self.left.is_set():
                            kodi.HOME.setProperty(OFF_UNTIL, str(time.time() + PAUSE_AFTER_FAILURE))
                        events.over.set()
                    events.started.wait(0.1)
                if events.started.is_set() and not events.over.is_set() and not kodi.HOME.getProperty(PLAYING_PROPERTY):
                    events.stop()
                    for _ in range(40):
                        if events.over.wait(0.1) or self.monitor.abortRequested():
                            break
            finally:
                self.done.set()
                self._clear()


# --- Bouton « Bande-annonce » de la page d'un titre (2.18.3) ---------------------------------------

PAGE = 'raketa.page.trailer'        # adresse de la bande-annonce lancée depuis la page d'un titre
PAGE_BEAT = 'raketa.page.trailer.beat'   # signe de vie de l'appel qui la montre


def page_playing(now=None):
    """La bande-annonce d'une page joue, et l'appel qui la suit est toujours là (Kodi peut le couper
    net : sans signe de vie depuis 15 s, la lecture suivante est une vraie lecture)."""
    if not kodi.HOME.getProperty(PAGE) or kodi.HOME.getProperty(PLAYING_PROPERTY):
        return False
    try:
        return (now or time.time()) - float(kodi.HOME.getProperty(PAGE_BEAT) or 0) < STALE
    except ValueError:
        return False


def for_page(kind, tmdb, has_youtube=None):
    """Adresse de la bande-annonce d'un film ou d'une série pour sa page, '' sans bande-annonce
    (fiche TMDB gardée 90 jours ; sans extension YouTube, rien)."""
    has_youtube = kodi.has_addon(YOUTUBE) if has_youtube is None else has_youtube
    if not has_youtube or not str(tmdb or '').isdigit():
        return ''
    return address(_from_tmdb({'kind': kind, 'tmdb': str(tmdb)}), has_youtube)


START_CAP = 60          # s : au-delà, même si Kodi attend encore YouTube, on abandonne
LATE_WAIT = 15         # s : après l'abandon, une bande-annonce qui part en retard est arrêtée


def _playing_file(player):
    try:
        return player.getPlayingFile() or ''
    except (RuntimeError, AttributeError):
        return ''


def play_full(url, player=None, monitor=None, clock=time.time, start_wait=START_WAIT, limit=1800,
              waiting=None, fullscreen=None):
    """Joue la bande-annonce en plein écran et attend qu'elle finisse (ou Retour). True si elle a
    vraiment démarré. Dans l'appel de Kodi (RunPlugin), jamais dans un fil à part.
    waiting() : Kodi attend encore YouTube (ce temps-là ne compte pas dans start_wait).
    fullscreen() : la vidéo est en plein écran. En la quittant (Retour, même avec « Retour garde la
    lecture »), la bande-annonce s'arrête ; une autre vidéo lancée à sa place n'est plus suivie
    (sinon le service la prendrait pour la bande-annonce : ni reprise ni épisode suivant)."""
    player = player or xbmc.Player()
    monitor = monitor or kodi.monitor()
    waiting = waiting or (lambda: xbmc.getCondVisibility(kodi.KODI_WAITING))
    fullscreen = fullscreen or (lambda: xbmc.getCondVisibility('Window.IsActive(fullscreenvideo)'))
    kodi.HOME.setProperty(PAGE_BEAT, str(time.time()))
    kodi.HOME.setProperty(PAGE, url)
    started = gave_up = False
    try:
        player.play(url, kodi.card(path=url))
        begin = last = clock()
        waited = 0.0
        mine = ''
        shown = False
        while not monitor.abortRequested() and clock() - begin < limit:
            kodi.HOME.setProperty(PAGE_BEAT, str(time.time()))
            now = clock()
            if not started and waiting():
                waited += now - last            # YouTube prépare encore la vidéo : pas compté
            last = now
            if player.isPlayingVideo():
                if not started:
                    started, mine = True, _playing_file(player)
                elif mine and _playing_file(player) not in ('', mine):
                    break                       # une autre vidéo a pris sa place : plus suivie
                if fullscreen():
                    shown = True
                elif shown:
                    kodi.stop_player()          # Retour (la lecture ne reste pas derrière la page)
                    break
            elif started:
                break                           # finie, ou Retour
            elif close_failure() or now - begin - waited > start_wait or now - begin > START_CAP:
                gave_up = True
                break                           # YouTube n'a rien donné
            monitor.waitForAbort(0.3)
        return started
    finally:
        if gave_up:
            _stop_late(player, monitor, clock, waiting)
        kodi.HOME.clearProperty(PAGE)
        kodi.HOME.clearProperty(PAGE_BEAT)


def _stop_late(player, monitor, clock, waiting):
    """Abandon alors que YouTube prépare encore la vidéo : si elle part quand même juste après, elle
    est arrêtée (PAGE encore posé : le service la laisse tranquille) au lieu de jouer comme une
    vraie vidéo derrière la page revenue."""
    end = clock() + LATE_WAIT
    while clock() < end and waiting() and not monitor.abortRequested():
        monitor.waitForAbort(0.3)
    for _ in range(4):
        kodi.HOME.setProperty(PAGE_BEAT, str(time.time()))
        if player.isPlayingVideo():
            kodi.stop_player()
            kodi.log('Bande-annonce de la page partie trop tard : arrêtée')
            return True
        if monitor.waitForAbort(0.3):
            break
    return False


def _from_tmdb(work_info):
    """Clé YouTube de la fiche TMDB (gardée 90 jours avec le reste de la fiche)."""
    try:
        from . import suggest
        return suggest.details_for(work_info.get('kind'), work_info.get('tmdb')).get('trailer', '')
    except Exception as error:          # pas de réseau : pas de bande-annonce
        kodi.log('Bande-annonce : %s' % error, xbmc.LOGDEBUG)
        return ''
