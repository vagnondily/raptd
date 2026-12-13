# -*- coding: utf-8 -*-
"""Bande-annonce pendant la recherche des liens.

Pendant que Raketa Flow cherche la meilleure source, la bande-annonce du titre joue dans un cadre,
à droite du résumé (écran de chargement du skin). Elle vient de la fiche TMDB (vidéo YouTube, lue
par l'extension YouTube de Kodi) ou de l'élément lui-même s'il en donne une.

Elle s'arrête avant que la vraie vidéo ne parte. Tant qu'elle joue, la propriété PROPERTY porte son
adresse : le service de Raketa Flow ignore alors cette lecture (pas de reprise, pas d'épisode
suivant, pas de sous-titres, pas d'écran « Chargement… »).
"""

import threading
import time

import xbmc
import xbmcgui

from . import kodi

PROPERTY = 'raketa.trailer'              # adresse de la bande-annonce voulue ou en cours
MUTED = 'raketa.trailer.muted'           # le son de Kodi a été coupé pour elle
YOUTUBE = 'plugin.video.youtube'
YOUTUBE_PLAY = 'plugin://plugin.video.youtube/play/?video_id=%s'

SOUND, SILENT, OFF = 0, 1, 2
START_WAIT = 12        # secondes : bande-annonce demandée mais pas encore partie (YouTube la prépare)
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


def playing():
    """Une bande-annonce joue (ou va jouer) et aucune vraie vidéo n'a été lancée depuis."""
    return bool(kodi.HOME.getProperty(PROPERTY)) and not kodi.HOME.getProperty(PLAYING_PROPERTY)


def _set_mute(on):
    kodi.jsonrpc('Application.SetMute', {'mute': bool(on)})


def restore_sound():
    """Rend le son si c'est la bande-annonce qui l'avait coupé."""
    if kodi.HOME.getProperty(MUTED):
        kodi.HOME.clearProperty(MUTED)
        _set_mute(False)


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


class _Events(xbmc.Player):
    """Sait si la bande-annonce a démarré, échoué ou fini."""

    def __init__(self):
        xbmc.Player.__init__(self)
        self.started = threading.Event()
        self.over = threading.Event()

    def onAVStarted(self):
        self.started.set()

    def onPlayBackStarted(self):
        self.started.set()

    def onPlayBackError(self):
        self.over.set()

    def onPlayBackEnded(self):
        self.over.set()

    def onPlayBackStopped(self):
        self.over.set()


class Trailer(object):
    """Une bande-annonce pour une recherche : start() au début, stop() avant la vraie lecture."""

    def __init__(self, work_info, finder=None):
        self.work_info = work_info
        self.finder = finder or _from_tmdb
        self.cancelled = threading.Event()
        self.done = threading.Event()          # stop() fini : le fil de la bande-annonce s'en va
        self.lock = threading.Lock()
        self.events = None
        self.url = ''

    def wanted(self):
        return mode() != OFF and bool(self.work_info.get('trailer') or self.work_info.get('tmdb'))

    def start(self):
        if not self.wanted():
            return
        worker = threading.Thread(target=self._run)
        worker.daemon = True
        worker.start()

    def _run(self):
        has_youtube = kodi.has_addon(YOUTUBE)
        url = address(self.work_info.get('trailer'), has_youtube)
        if not url:
            url = address(self.finder(self.work_info), has_youtube)
        if not url or self.cancelled.is_set():
            return
        if xbmc.Player().isPlaying():
            return                      # autre chose joue encore (épisode précédent, TV) : on n'y touche pas
        if url.startswith('plugin://' + YOUTUBE):
            _quiet_youtube()
        with self.lock:
            if self.cancelled.is_set():
                return
            self.url = url
            kodi.HOME.setProperty(PROPERTY, url)
            if mode() == SILENT and not xbmc.getCondVisibility('Player.Muted'):
                kodi.HOME.setProperty(MUTED, '1')
                _set_mute(True)
            self.events = _Events()
            item = xbmcgui.ListItem(self.work_info.get('title', ''), path=url)
            item.setProperty(PROPERTY, '1')
            kodi.log('Bande-annonce pendant la recherche : %s' % url)
            self.events.play(url, item, True)        # dans le cadre de l'écran, pas en plein écran
        # Kodi ne transmet « démarrée / finie » qu'au fil qui a créé l'objet du lecteur : ce fil reste
        # là, à l'écoute, jusqu'à ce que stop() ait fini (au plus une heure).
        monitor = xbmc.Monitor()
        limit = time.time() + 3600
        while not self.done.is_set() and time.time() < limit:
            if monitor.waitForAbort(0.1):
                break

    def stop(self):
        """Arrête la bande-annonce (ou empêche qu'elle parte). Ne touche jamais une vraie vidéo."""
        self.cancelled.set()
        with self.lock:
            events, self.events = self.events, None
            if events is None:
                self.done.set()
                return
            try:
                monitor = xbmc.Monitor()
                # Demandée mais pas encore partie : on attend qu'elle parte (ou échoue) pour l'arrêter,
                # sinon elle partirait après la vraie vidéo et la remplacerait.
                deadline = time.time() + START_WAIT
                while not events.started.is_set() and not events.over.is_set() and time.time() < deadline:
                    if monitor.abortRequested():
                        break
                    events.started.wait(0.1)
                player = xbmc.Player()
                if events.started.is_set() and not events.over.is_set() and not kodi.HOME.getProperty(PLAYING_PROPERTY):
                    player.stop()
                    events.over.wait(4)
            finally:
                self.done.set()
                kodi.HOME.clearProperty(PROPERTY)
                restore_sound()


def _from_tmdb(work_info):
    """Clé YouTube de la fiche TMDB (gardée 90 jours avec le reste de la fiche)."""
    try:
        from . import suggest
        return suggest.details_for(work_info.get('kind'), work_info.get('tmdb')).get('trailer', '')
    except Exception as error:          # pas de réseau : pas de bande-annonce
        kodi.log('Bande-annonce : %s' % error, xbmc.LOGDEBUG)
        return ''
