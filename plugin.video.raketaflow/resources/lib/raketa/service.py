# -*- coding: utf-8 -*-
"""Service : suit chaque lecture Raketa Flow.

- mémorise la position (reprise, « Continuer à regarder ») ;
- prépare l'épisode suivant pendant la lecture (sources trouvées et vérifiées à l'avance) ;
- propose « Passer l'intro / le récap » (AniSkip pour les animes, sinon ce qui a été appris) ;
- carte « Épisode suivant dans 10 s » au générique, et « Tu regardes toujours ? » ;
- recommandations à la fin d'un film ;
- rafraîchit la TV en arrière-plan ;
- entretien d'une petite box (module perf) : catalogue préparé à l'avance puis rafraîchi quand la
  box ne fait rien, Elementum endormi quand il ne sert pas, stockage nettoyé chaque semaine.
"""
import importlib
import json
import os
import re
import sys
import threading
import time

import xbmc

from . import homerows, kodi, letgo, nextup, player, relay, stall, trailer, voices
from .kodi import T

SCAN_AGES = (0, 24 * 3600, 7 * 24 * 3600)   # jamais, chaque jour, chaque semaine
PREPARE_AFTER = 4                           # secondes de lecture avant de vérifier s'il y a une suite
QUEUE_CHECK_EVERY = 30      # film : file « À suivre » regardée toutes les 30 s
PREPARE_AT = 0.5                            # part de la vidéo vue avant de chercher les liens de la suite
STEADY_FOR = 45                             # s sans recharger avant de chercher les liens de la suite
LOADING_SILENT = 45                         # s sans signe de vie du lancement : écran de chargement retiré
STILL_IDLE = 90 * 60                        # 1 h 30 sans toucher la télécommande
DEBRID_EVERY = 3 * 3600                     # entretien des comptes premium
CHECKPOINT_EVERY = 60                       # secondes entre deux positions notées pendant la lecture
RECONNECT_FOR = 15 * 60                     # s : attente du réseau pour relancer une lecture coupée
RECONNECT_TRIES = 3                         # relances au plus (réseau revenu mais encore instable)
JOB_START = 30                              # s : l'appel de l'extension doit avoir démarré
JOB_LIMIT = 15 * 60                         # s : au-delà, on n'attend plus sa réponse
BOOT_DONE = 'raketa.boot.done'            # démarrage fini (reste posé si Kodi relance le service)
# Fenêtres qui prennent la télécommande pendant la lecture : commandes du lecteur, curseurs
# (décalage des sous-titres…), réglages audio / sous-titres / image, panneau Raketa et autres
# fenêtres modales. Pas la barre de progression ni le sablier de chargement, qui ne la prennent pas.
# (Kodi groupe avec des crochets : une parenthèse rend la condition illisible.)
# Le bouton « Passer l'intro » est lui-même une fenêtre modale : tant qu'il est au-dessus, rien d'autre
# ne la prend (il se comptait lui-même : fermé au bout d'une seconde, rouvert, refermé…).
REMOTE_DIALOGS = ('[System.HasActiveModalDialog + !Window.IsModalDialogTopmost(raketa-skip.xml) + '
                  '!Window.IsActive(busydialog) + '
                  '!Window.IsActive(busydialognocancel)] | Window.IsActive(videoosd) | '
                  'Window.IsActive(sliderdialog) | Window.IsActive(osdsubtitlesettings) | '
                  'Window.IsActive(osdaudiosettings) | Window.IsActive(osdvideosettings) | '
                  'Window.IsActive(subtitlesearch) | Window.IsActive(playerprocessinfo) | '
                  'Window.IsActive(videobookmarks)')
KEEP_FOR = 15                               # s laissées pour répondre « Garder cette vidéo » ou « Autre source »
IDLE_FOR_WORK = 20                          # secondes sans toucher la télécommande avant un travail de fond


def _history(session):
    """Historique où noter cette vidéo : celui du profil qui l'a lancée."""
    if getattr(session, 'history', None) is None:
        session.history = player.resume_store()
    return session.history


class Session(object):
    """Une lecture lancée par Raketa Flow."""

    def __init__(self, raw):
        self.raw = raw
        self.info = json.loads(raw)
        self.position = 0
        self.total = 0
        self.segments = []
        self.handled = set()           # segments déjà proposés
        self.upcoming = None
        self.upnext_done = False
        self.advanced = False          # remplacé par l’épisode suivant (vu jusqu’au générique)
        self.prepare_started = False
        self.recos = None
        self.recos_started = False
        self.stop = threading.Event()
        from .adaptive import StallWatch
        self.watch = StallWatch(time.time())
        self.switching = False         # changement de qualité en cours
        self.declined_up = False       # « revenir en HD ? » refusé : on ne redemande pas
        self.saved_at = time.time()    # dernier enregistrement de la position pendant la lecture
        self.intro_done = False        # intro passée avec le bouton des commandes du lecteur
        self.checked = False           # durée comparée à celle du titre (bonne vidéo ?)
        self.asking = False            # la question « Autre source ? » est à l'écran
        self.rejected = False          # écartée : une autre source est cherchée
        self.over = ''                 # 'ended' : finie d'elle-même ; 'stopped' : arrêtée (Retour, autre titre)
        self.kept = False              # durée étrange, mais « Garder cette vidéo » choisi
        self.last_one = False          # épisode sans suite : écran de fin préparé d'avance
        self.voice = ''                # langue du son en cours
        self.voice_checked = False     # comparée à celle choisie pour ce titre
        self.voice_until = 0.0         # Kodi change de piste : il dit encore l'ancienne langue
        self.busy_at = 0.0             # dernière fois que la vidéo rechargeait (avance, réseau lent)
        # Historique du profil qui a lancé la vidéo : un autre profil peut être choisi pendant qu'elle joue.
        self.history = None            # (voir _history)

    def steady(self, now=None):
        """La vidéo joue sans recharger depuis un moment : on peut chercher les liens de la suite. (Une
        avance au-delà de la moitié lançait cette recherche pendant que l'image rechargeait.)"""
        return (now or time.time()) - self.busy_at >= STEADY_FOR

    @property
    def is_episode(self):
        return self.info.get('kind') == 'episode'


class Tracker(xbmc.Player):
    """Suit les lectures lancées par Raketa Flow."""

    def __init__(self, service):
        xbmc.Player.__init__(self)
        self.service = service

    def onPlayBackStarted(self):
        self.service.opening()

    def onAVStarted(self):
        self.service.started()

    def onPlayBackStopped(self):
        self.service.ended(False)

    def onPlayBackEnded(self):
        self.service.ended(True)

    def onPlayBackError(self):
        self.service.ended(False, error=True)

    def onPlayBackSeek(self, time_ms, offset):
        self.service.sought(time_ms / 1000.0)


class Service(object):
    stuck_stop = False          # vidéo arrêtée par Raketa Flow parce que son lien ne répond plus
    past_end = False            # avance au-delà de la fin : arrêtée par Raketa Flow, c'est la vraie fin
    net_check = {'at': 0.0, 'online': False, 'busy': False}      # dernière réponse à « internet marche ? »
    playing_file = ''
    kodi_lost = False           # Kodi est reparti de zéro : fermeture à proposer dès que l'écran est libre
    relay = None                # relais vidéo (relay.py)
    relayed = False             # la vidéo qui joue passe par lui
    cuts = stall.Cuts()         # coupures du titre en cours (relances comptées d'une lecture à l'autre)
    media_since = 0.0           # valeurs par défaut (aussi pour les services créés sans __init__)
    opening_channel = None
    unwanted = 0                    # numéro (open_token) de la chaîne quittée avant son image
    tv_failures = ()
    tv_restarted = 0.0
    setup_offered = False           # assistant du premier lancement : proposé, ou déjà fait
    screen_free_at = None           # écran libre depuis ce moment (aucune question de Kodi ouverte)
    open_token = 0
    viewer = ('', None)             # titre en cours, et l'historique du profil qui l'a lancé
    relaunching = ''                # titre que Raketa Flow relance de lui-même (coupure, autre qualité)
    channel_handled = 0.0
    voice_idle = 0.0                # depuis quand rien ne joue alors que Kodi a la langue d'un titre
    launch_mark = ''                # lancement au début de l'attente d'une relance (LOADING_LAUNCH)
    end_screen = None

    def __init__(self):
        self.monitor = kodi.settings_monitor()
        self.player = Tracker(self)
        from . import subs
        subs.AUTO_SUBS.player = self.player       # le fil des sous-titres ne crée pas de Player
        self.session = None
        self.lock = threading.Lock()
        self.skip_dialog = None
        self.upnext_dialog = None
        self.intro_offer = ('', '')     # bouton « Passer l'intro » des commandes du lecteur
        self.auto_chain = 0            # épisodes enchaînés sans toucher la télécommande
        self.freeze = stall.FreezeWatch()      # vidéo figée (réseau lent ou coupé)
        self.restarted = False                 # relancé par Kodi (mise à jour) : travail lourd plus tard
        self.skin_seen = False                 # l'apparence répond (minuteur raketa_skin_beat)
        self.skin_lost = 0.0                   # heure où elle a cessé de répondre (écran noir)
        self.skin_checked = 0.0
        self.skin_tried = 0.0                  # dernier rechargement tenté
        self.skin_beat_at = 0.0                # dernier signe de l'apparence vu
        self.freeze_shown = ''
        self.playing_file = ''                 # adresse lue par Kodi (pour savoir si son serveur répond)
        self.guard = letgo.Guard(lambda ident: self.relay and self.relay.release(ident), self._abandon_channel,
                                 lambda: self.relayed and self.media_since > 0, lambda: self.player.isPlaying())
        self.tv_channel = None                 # chaîne TV en cours (relancée après une coupure)
        self.media_since = 0.0                 # une lecture s'ouvre ou joue depuis (0 : aucune)
        self.opening_channel = None            # chaîne en train de s'ouvrir (image pas encore là)
        self.tv_failures = []                  # (heure, chaîne) des chaînes qui ne se sont pas ouvertes
        self.tv_restarted = 0.0
        self.open_token = 0                    # numéro de l'ouverture en cours (test de la chaîne)
        self.channel_handled = 0.0             # chaîne arrêtée par Raketa Flow : Kodi n'a rien à ajouter
        self.reconnect_cancel = threading.Event()
        self.reconnecting = False              # une lecture coupée attend le retour du réseau
        self.last_playback = 0.0                 # fin de la dernière lecture (question « mise à jour »)
        self.asking = False

    # --- Début et fin de lecture ------------------------------------------------------------

    def opening(self):
        """Kodi commence à ouvrir une lecture (l'image n'est pas encore là)."""
        if trailer.playing():
            return
        self.media_since = time.time()
        try:
            self.opening_channel = _current_channel()
        except Exception:
            self.opening_channel = None
        self.open_token += 1
        self.guard.opened, self.guard.playing, self.guard.stoppable = self.open_token, True, True
        if self.opening_channel:
            from . import traktmark
            traktmark.forget()
            self._drop_replaced()
            watcher = threading.Thread(target=self._watch_channel_open,
                                       args=(self.opening_channel, self.open_token))
            watcher.daemon = True
            watcher.start()

    def _drop_replaced(self):
        """Une chaîne s'ouvre par-dessus un film (rappel « Regarder », ou film gardé en fond) : Kodi n'annonce
        aucun arrêt du film. Sa position est gardée, et la chaîne n'est plus suivie comme si c'était lui."""
        with self.lock:
            old, self.session = self.session, None
        if not old:
            return
        old.over = old.over or 'stopped'
        old.stop.set()
        self._close_dialogs()
        self._save(old, False, replaced=True)
        player.clear_next()
        for name in (player.SOURCE_LABEL, player.SOURCE_CHECK):
            kodi.HOME.clearProperty(name)
        if kodi.HOME.getProperty(player.PLAYING_PROPERTY) == old.raw:
            kodi.HOME.clearProperty(player.PLAYING_PROPERTY)

    def _abandon_channel(self):
        """La chaîne qui s'ouvre n'est plus voulue (Retour) : rien à expliquer si elle échoue, et si son image
        arrive quand même, elle est arrêtée au lieu de surgir par-dessus autre chose."""
        self.opening_channel = None
        self.channel_handled = time.time()
        self.unwanted = self.open_token
        closer = threading.Thread(target=self._tv_check_failed, args=(None, False))
        closer.daemon = True
        closer.start()

    def _still_opening(self, channel, token):
        return self.opening_channel == channel and self.open_token == token

    def _watch_channel_open(self, channel, token):
        """Une chaîne s'ouvre sans image depuis quelques secondes : Raketa Flow teste lui-même son
        flux. S'il ne répond pas depuis la box, la chaîne est arrêtée tout de suite (Kodi, lui,
        attend 30 s avant d'abandonner) et on dit pourquoi."""
        monitor = kodi.monitor()
        from . import iptvkodi
        name = _channel_name(channel)
        self._note_channel(name, lambda: self.open_token == token)
        if monitor.waitForAbort(OPEN_CHECK_AFTER) or not self._still_opening(channel, token):
            return
        try:
            found, result = iptvkodi.check_channel(name)
        except Exception as error:
            kodi.log('Test de la chaîne qui s\'ouvre : %s' % error, xbmc.LOGWARNING)
            return
        if not result or result.get('ok') or not self._still_opening(channel, token):
            return
        from . import iptv
        error = str(result.get('error') or '')
        if error.isdigit() and 400 <= int(error) < 500 and error not in ('404', '410'):
            # 403, 429… : beaucoup de chaînes n'acceptent qu'une connexion à la fois, et Kodi tient
            # déjà la sienne. Pas une preuve de panne : Kodi décide (il échoue vite s'il est refusé).
            # (404 / 410 : le flux n'existe plus, la chaîne est bien en panne.)
            kodi.log('Chaîne %s : le flux refuse un 2e accès (HTTP %s), Kodi continue' % (name, error))
            return
        if iptv.network_failure(result) and (found is None or iptvkodi.protected_channel(found)):
            # Serveur lent (ou réseau) pour une chaîne principale ★ ou du pays : Kodi garde ses 30 s,
            # elle peut encore démarrer. Elle n'est de toute façon jamais retirée.
            kodi.log('Chaîne %s : flux lent à répondre (%s), Kodi continue d\'essayer'
                     % (name, result.get('error') or '?'))
            return
        self.opening_channel = None
        self.channel_handled = time.time()
        kodi.log('Chaîne %s : pas de réponse du flux depuis la box (%s), arrêtée sans attendre Kodi'
                 % (name, result.get('error') or '?'))
        letgo.stop()
        self._tv_failed(name, checked=(found, result))

    def started(self):
        if trailer.playing():
            return                      # bande-annonce de l'écran de recherche : pas une vraie lecture
        self.media_since = self.media_since or time.time()
        if self.unwanted and self.unwanted == self.open_token:
            self.unwanted = 0
            letgo.order_stop()               # chaîne quittée pendant son ouverture : trop tard, on n'en veut plus
            return
        if self.opening_channel:
            with _TV_LOCK:
                self.tv_failures = []    # une chaîne s'ouvre : la TV marche
        self.opening_channel = None
        trailer.restore_sound()
        try:
            from . import audiosync
            audiosync.apply_soon()                   # même calage du son pour tout (vidéo, TV, Elementum)
        except Exception as error:
            kodi.log('Calage du son : %s' % error, xbmc.LOGWARNING)
        self.reconnect_cancel.set()                  # une autre lecture démarre : plus rien à relancer
        self.freeze.new_playback()                   # (coupure de la vidéo d'avant oubliée)
        self.stuck_stop = self.past_end = False
        self._show_freeze('')
        try:
            self.playing_file, self.relayed = _playing_address(self.player)
        except RuntimeError:
            self.playing_file = ''
        self.tv_channel = _current_channel() if xbmc.getCondVisibility('PVR.IsPlayingTV') else None
        if self.tv_channel:
            kodi.HOME.clearProperty(player.PLAYING_PROPERTY)     # la TV n'est jamais le film d'avant
        kodi.HOME.clearProperty(voices.CHANGED)                  # langue changée dans la vidéo d'avant
        raw = kodi.HOME.getProperty(player.PLAYING_PROPERTY)
        front = threading.Thread(target=_bring_to_front, args=(bool(raw),))
        front.daemon = True
        front.start()
        note = threading.Thread(target=self._note_host, args=(self.playing_file,))
        note.daemon = True
        note.start()
        adopt = False
        if not raw and player.elementum_file(self.playing_file):
            # Elementum relance la lecture quand le torrent est prêt, ou la lecture vient de ses menus
            # (Trakt) : même lecteur Raketa Flow (épisode suivant, reprise, « À suivre »).
            raw = player.elementum_playing(self.playing_file)
            if raw:
                kodi.HOME.setProperty(player.PLAYING_PROPERTY, raw)
            else:
                adopt = True
        with self.lock:
            if self.session:
                self.session.over = self.session.over or 'stopped'
                self.session.stop.set()
            try:
                self.session = Session(raw) if raw else None
            except ValueError:
                self.session = None
        self._close_dialogs()
        self._subtitles()
        self._leave_queue()
        if not self.session:
            voices.restore()             # une chaîne juste après un titre : pas dans la langue de ce titre
            player.clear_next()
            if adopt:
                # Seulement maintenant : lancée plus tôt, la recherche du titre finissait la première, et la
                # remise à zéro ci-dessus effaçait la lecture qu'elle venait de reconnaître.
                threading.Thread(target=self._adopt_elementum,
                                 args=(self.playing_file, self.media_since)).start()
            return
        self._begin_session()

    def _note_host(self, playing_file, channel=None):
        """channel : chaîne qui jouait déjà quand le service a démarré."""
        if channel:
            self._note_channel(_channel_name(channel), lambda: self.tv_channel == channel)
            return
        if playing_file.startswith('pvr://'):
            return                           # chaîne : son serveur est noté dès son ouverture
        host = letgo.adopt(playing_file)
        if self.playing_file == playing_file and self.media_since:
            self.guard.host = host

    def _note_channel(self, name, wanted):
        """Serveur d'une chaîne, à qui couper la parole si on la quitte."""
        from . import iptvkodi
        try:
            url = iptvkodi.address_of(name)
            host = letgo.where(url)
            if wanted():
                # (DASH, lu par inputstream.adaptive : son arrêt attend le serveur)
                self.guard.host, self.guard.stoppable = host, not re.search(r'\.mpd|\.ism', url, re.I)
        except Exception as error:
            kodi.log('Adresse de la chaîne : %s' % type(error).__name__, xbmc.LOGWARNING)

    def _begin_session(self):
        key = self.session.info.get('key') or ''
        if key and key == self.viewer[0] and key in (self.relaunching, kodi.HOME.getProperty(voices.REOPENING)):
            self.session.history = self.viewer[1]        # relancé : à la même personne, même si le profil a changé
        self.relaunching, self.viewer = '', (key, _history(self.session))
        kodi.HOME.setProperty(player.SOURCE_LABEL, self.session.info.get('source_label') or '')
        kodi.HOME.clearProperty(player.SOURCE_CHECK)
        auto = kodi.HOME.getProperty('raketa.autonext') == '1'
        kodi.HOME.clearProperty('raketa.autonext')
        self.auto_chain = self.auto_chain + 1 if auto else 0
        player.clear_next()
        if self.session.is_episode:
            self._load_segments(self.session)

    def _adopt_elementum(self, playing_file, since):
        """Lecture lancée depuis les menus d'Elementum : suivie comme les autres si on sait ce que
        c'est (film TMDB, ou épisode dont la série est retrouvée par son nom)."""
        try:
            tag, address = self.player.getVideoInfoTag(), kodi.label('Player.Filenameandpath')
            from . import suggest
            info = player.info_from_tag(tag.getMediaType(), tag.getTVShowTitle(), tag.getTitle(),
                                        tag.getSeason(), tag.getEpisode(), tag.getYear(),
                                        tag.getUniqueID('tmdb'), find_show=suggest.find_show_id,
                                        ids=player.elementum_ids(address))
            if info:
                info['menu_torrent'] = player.menu_torrent(address, info)
        except Exception as error:
            kodi.log('Lecture Elementum non reconnue : %s' % error, xbmc.LOGWARNING)
            return
        if not info:
            return
        raw = json.dumps(info)
        with self.lock:
            if self.session or self.playing_file != playing_file or not since or self.media_since != since:
                return                                   # autre lecture entre-temps, ou déjà arrêtée
            self.session = Session(raw)
            # (ensemble : une vidéo arrêtée entre les deux laissait ce titre à la suivante)
            kodi.HOME.setProperty(player.PLAYING_PROPERTY, raw)
        kodi.log('Lecture Elementum suivie : %s' % info.get('title'))
        self._leave_queue()
        self._begin_session()

    def _subtitles(self, voice=''):
        """Sous-titres décidés au début de chaque vidéo, même lancée par une autre extension, et quand la
        langue du son change (voice : la nouvelle)."""
        try:
            from . import subs
            session = self.session
            subs.AUTO_SUBS.start(session.info if session else {}, voice)
        except Exception as error:         # les sous-titres ne doivent jamais gêner la lecture
            kodi.log('Sous-titres : %s' % error, xbmc.LOGWARNING)

    def _leave_queue(self):
        """Un titre de la file « À suivre » a démarré : il en sort (rangée mise à jour)."""
        session = self.session
        if not session or not session.info.get('key'):
            return
        try:
            from . import lists
            if lists.lists().played(session.info['key']):
                lists.publish()
        except Exception as error:
            kodi.log('File À suivre : %s' % error, xbmc.LOGWARNING)

    def ended(self, finished, error=False):
        if trailer.playing():
            return
        past_end, self.past_end = self.past_end, False
        finished = finished or past_end
        if player.elementum_file(self.playing_file):
            # Compté depuis la fin de la vidéo : après un torrent de plus de 20 min, Elementum était endormi dans
            # les secondes suivantes (épisode d'après retardé par son réveil, lecture pas encore notée sur Trakt).
            from . import perf
            perf.elementum_used()
        # Dit tout de suite à la préparation de la suite (player._Current) : Retour, ou la vraie fin ?
        kodi.HOME.setProperty(player.OVER, '%s@%.6f' % ('ended' if finished or error else 'stopped', time.time()))
        failed_channel, self.opening_channel = self.opening_channel, None
        opened_for = time.time() - self.media_since if self.media_since else 0
        handled = time.time() - self.channel_handled < 15   # chaîne déjà arrêtée et expliquée
        if handled:
            self.channel_handled = 0    # servi une fois : l'échec de la chaîne suivante compte
        if error and not failed_channel and not self.session and not self.tv_channel and not handled:
            # Flux mort : Kodi échoue avant même d'annoncer le début de la lecture. La chaîne est
            # celle choisie sur la page TV (ou le Guide).
            failed_channel = _focused_channel()
        self.media_since = 0.0
        if failed_channel and not handled:
            # La chaîne s'est arrêtée avant d'afficher une image : flux mort, ou TV abîmée. Kodi
            # annonce souvent un simple « arrêt », suivi de son message « Échec de lecture » :
            # c'est ce message qui distingue un échec d'un Retour pendant l'ouverture.
            sure = error or (finished and opened_for < 15)
            worker = threading.Thread(target=self._tv_check_failed, args=(failed_channel, sure))
            worker.daemon = True
            worker.start()
        stalled = self.freeze.stalled_recently(time.time())
        jump = self.freeze.jumping(time.time())       # avance ou reprise dont l'image n'est jamais venue
        stuck, self.stuck_stop = self.stuck_stop, False      # arrêtée par Raketa Flow : lien muet
        letgo.forget(self.guard.host)
        self.guard.ended()
        self.freeze.reset()
        self._show_freeze('')
        with self.lock:
            session, self.session = self.session, None
        card = self.upnext_dialog
        counting = bool(card and not card.closed)      # carte « À suivre » encore en compte à rebours
        self._close_dialogs()
        channel, self.tv_channel = self.tv_channel, None
        if not session:
            if channel and stalled and (finished or error) and kodi.setting_bool('auto_reconnect', True):
                # Chaîne coupée par le réseau : elle repart toute seule quand il revient.
                self._start_reconnect(lambda: kodi.jsonrpc('Player.Open', {'item': {'channelid': channel}})
                                      is not None, self._tv_hosts())
            return
        session.over = 'ended' if finished or error else 'stopped'
        session.stop.set()
        if kodi.HOME.getProperty(player.PLAYING_PROPERTY) == session.raw:
            kodi.HOME.clearProperty(player.PLAYING_PROPERTY)
        kodi.HOME.clearProperty(player.SOURCE_LABEL)
        kodi.HOME.clearProperty(player.SOURCE_CHECK)
        if session.position > PENDING_WATCHED:
            # Vraie lecture : plus de relance attendue. (Avant : 60 s. Arrêtée avant, la marque restait
            # 15 min et une vidéo lancée ensuite depuis les menus d'Elementum prenait ce titre.)
            kodi.HOME.clearProperty(player.ELEMENTUM_PENDING)
        if jump is not None and (finished or error):
            if jump < session.total - stall.EARLY_END:
                session.position = jump          # là où l'utilisateur voulait aller
            elif finished and session.total:
                # Avance jusqu'au bout (ou plus loin : +10 min près de la fin) : Kodi termine la vidéo,
                # c'est sa vraie fin. Elle repartait à l'ancienne position, jamais « vue ».
                session.position = min(jump, session.total)
        kodi.log('Fin de lecture : %s à %d/%d s%s%s' % (
            'erreur' if error else 'fin' if finished else 'arrêt', session.position, session.total,
            ', saut vers %d s' % jump if jump is not None else '', ', réseau figé' if stalled else ''))
        runtime = session.info.get('runtime') or 0
        cut = stuck or stall.interrupted(finished, error, session.position, session.total, stalled, runtime)
        if cut and finished and not stuck and not stalled and self.cuts.real_end(
                session.info.get('key') or session.info.get('title', ''), session.position, session.total,
                runtime, time.time()):
            kodi.log('Encore arrêtée au même endroit : durée annoncée fausse, c\'est la vraie fin')
            cut = False
        if cut:
            # Coupure (pas la vraie fin, pas Retour) : position gardée, pas « vu », et la même vidéo
            # repart au même endroit.
            kodi.log('Lecture coupée à %ds/%ds%s' % (session.position, session.total,
                                                     ' (après une avance ou une reprise)' if jump is not None else ''))
            self._save(session, False)
            player.clear_next()
            if player.adopted(session.info):
                if not session.info.get('menu_torrent'):
                    return                       # lancé depuis les menus d'Elementum, adresse inconnue
                session.info = dict(session.info, torrent=session.info['menu_torrent'])
            # (le relais ne sait lire que les fichiers : un flux en morceaux n'y gagnerait rien)
            suspect = '' if self.relayed or session.info.get('torrent') or not relay.fits(self.playing_file) \
                else session.info.get('source_host') or ''
            self._relaunch_after_cut(session, stuck, suspect if jump is not None and stalled else '')
            return
        # Passage à l'épisode suivant (carte « À suivre », compte à rebours ou bouton « Suivant »
        # pendant le générique) : Kodi arrête l'épisode en cours, mais il a été vu.
        next_asked = kodi.HOME.getProperty('raketa.autonext') != ''
        in_credits = bool(session.total) and session.position >= self._credits_start(session)
        self._save(session, finished or session.advanced or (next_asked and in_credits))
        if not finished:
            player.clear_next()
            return
        if player.preparing_next():
            return          # « Suivant » demandé : la suite se prépare (petite jauge) et se lancera seule
        if _is_clip(session) or _short_for_resume(session):
            player.clear_next()         # petit clip à la place du titre : il n'a pas été vu, rien ne s'enchaîne
            if not session.asking and (_short_for_resume(session) or not session.checked and not session.is_episode):
                # Finie sans que rien n'ait été vu, ni demandé (la question vient à 8 s) : l'autre source tout
                # de suite.
                threading.Thread(target=self._reject,
                                 args=(session, kodi.HOME.getProperty(player.LOADING_LAUNCH))).start()
            return
        if session.upcoming and (counting or not session.upnext_done) and kodi.setting_bool('autoplay_next', True):
            # Fin naturelle sans carte affichée (vidéo plus courte que prévu), ou pendant son compte à
            # rebours : on enchaîne (épisode suivant, ou titre suivant de la file « À suivre »).
            self._play_next(auto=True)
            return
        if not session.upcoming or kodi.HOME.getProperty(player.NEXT_PREFIX + 'state') == 'none':
            player.clear_next()            # (« none » : la suite est sortie, mais n'a encore aucun lien)
            threading.Thread(target=self._end_screen, args=(session,)).start()

    def sought(self, target):
        """Avance, retour ou reprise : le flux recharge, ce n'est pas une coupure du réseau."""
        if not trailer.playing():
            self.freeze.sought(target, time.time())
        session = self.session
        if session and session.total and target >= session.total and not trailer.playing() \
                and not _short_for_resume(session):
            # Avance jusqu'au bout ou plus loin (▲ : +10 min, → près de la fin). Kodi lirait d'abord tout le
            # reste de la vidéo, image fixe, avant de la dire finie : elle finit maintenant.
            self.past_end = True
            kodi.HOME.setProperty(letgo.ORDER, 'stop')

    def step(self, seconds):
        """Boutons « −10 s » et « +10 s » du lecteur : chaque appui compte, et compte 10 s. (« Seek(10) » de
        Kodi oubliait les appuis faits pendant que l'image se recharge ; ses flèches passent à 30 s, puis
        1 min, dès le deuxième appui.)"""
        try:
            current, total = self.player.getTime(), self.player.getTotalTime()
        except RuntimeError:
            return                       # plus rien ne joue
        if not total:
            return                       # direct : pas de position
        now = time.time()
        target = max(0.0, min(self.freeze.from_here(current, now) + seconds, total - 1))
        self.freeze.aim(target, now)
        kodi.seek(self.player, target)

    def _relaunch_after_cut(self, session, dead=False, suspect=''):
        """Relance au même endroit, sur l'écran de chargement (pas de passage par l'accueil). Un lien
        qui lâche encore laisse la place à un autre ; après trois fois au même endroit, on s'arrête.
        suspect : hébergeur dont la vidéo, lue sans le relais, s'est bloquée sur une avance."""
        if not kodi.setting_bool('auto_reconnect', True):
            return
        decision = self.cuts.decide(session.info.get('key') or session.info.get('title', ''),
                                    session.position, time.time())
        if decision == 'stop':
            player.clear_loading()
            kodi.log('Coupée encore au même endroit : plus de relance')
            kodi.notify(T(33481), ms=9000)
            return
        info, position = dict(session.info), session.position
        if decision == 'other' or dead:
            info['avoid_current'] = True
        player.set_loading(info, T(32300) % player.fmt_time(position))
        player.hold_remote()              # sinon Retour allait à l'accueil, caché dessous, et la vidéo repartait
        self._start_reconnect(lambda: self._run_job('reconnect', info, position),
                              stall.hosts_of([self.playing_file]), suspect)

    def _tv_check_failed(self, channel, sure):
        """Attend (2 s au plus) le message « Échec de lecture » de Kodi : il est remplacé par une
        explication claire, et la chaîne est comptée comme en panne."""
        monitor = kodi.monitor()
        heading = xbmc.getLocalizedString(16026)
        step = 0.25 if channel is not None else 0.05      # (chaîne quittée : la fenêtre ne doit pas se voir)
        for _ in range(int(2 / step)):
            if (xbmc.getCondVisibility('Window.IsActive(okdialog)')
                    and kodi.label('Control.GetLabel(1)') == heading):
                xbmc.executebuiltin('Dialog.Close(okdialog)')
                sure = True
                break
            if monitor.waitForAbort(step):
                return
        if sure and channel is not None:
            self._tv_failed(channel)

    def _tv_failed(self, channel, checked=None):
        """Une chaîne ne s'est pas ouverte. Un module de la TV éteint est rallumé ; trois chaînes
        différentes en échec en 10 min sans panne de leur flux : c'est la TV, pas les chaînes, elle
        est relancée. Sinon la box teste le flux : mort depuis ici, la chaîne est retirée de la TV
        (3 jours) ; internet coupé, on le dit ; sinon on dit clairement que le flux est en panne.

        checked : (chaîne, résultat du test) déjà fait pendant l'ouverture (chaîne arrêtée tôt)."""
        if _already_told():
            return                       # direct YouTube pas commencé : déjà dit, et la TV n'y est pour rien
        from . import iptvkodi
        name = _channel_name(channel)     # numéro (lecture) ou nom (page TV) : toujours le nom
        restart, distinct, count = False, set(), 0
        try:
            if iptvkodi.repair_modules():
                kodi.notify(T(33411), ms=7000)
                return
            early = checked is not None
            shown = False
            if not early:
                kodi.notify(T(33413), ms=6000)      # tout de suite ; le test de la box suit
                checked = iptvkodi.check_channel(name)
                shown = True
            result = (checked or (None, None))[1]
            # Seule une chaîne dont le flux répond (ou ne se teste pas) dit que la TV est abîmée : trois
            # chaînes mortes (Madagascar ★ comprises) d'affilée ne relancent pas la TV.
            if not early and not (result and not result.get('ok')):
                now = time.time()
                with _TV_LOCK:
                    self.tv_failures = ([(t, c) for t, c in list(self.tv_failures) if now - t < 600]
                                        + [(now, name)])
                    count = len(self.tv_failures)
                    distinct = set(c for _, c in self.tv_failures)
                    restart = len(distinct) >= 3 and now - self.tv_restarted > 1800
                    if restart:
                        self.tv_restarted = now
                        self.tv_failures = []
            kodi.log('Chaîne %s : pas d\'image (échec %d en 10 min)' % (name, count or 1))
            if restart:
                if xbmc.getCondVisibility('Player.HasMedia'):
                    # Une autre chaîne ou une vidéo a démarré entre-temps : on ne la coupe pas, la TV
                    # sera relancée dès qu'elle ne sert plus.
                    iptvkodi.request_tv_reload('%d chaînes sans image' % len(distinct))
                elif iptvkodi.restart_tv('%d chaînes sans image' % len(distinct)):
                    kodi.notify(T(33412), ms=8000)
                    return
            self._tell_channel_result(name, checked, shown)
        except Exception as error:
            kodi.log('Chaîne sans image : %s' % error, xbmc.LOGWARNING)

    def _tell_channel_result(self, name, checked, shown):
        """Après le test du flux par la box : chaîne retirée, internet coupé, ou flux en panne."""
        from . import iptvkodi
        channel, result = checked or (None, None)
        if not result:
            if not shown:
                kodi.notify(T(33413), ms=6000)
            return
        if result.get('ok'):
            kodi.log('Chaîne %s : le flux répond à la box, Kodi n\'a pas pu le lire' % name)
            kodi.notify(T(33423), ms=6000)
            return
        # Internet vérifié quelle que soit l'erreur : un forfait épuisé renvoie souvent une page de
        # l'opérateur (« pas une vidéo ») pour chaque chaîne, qui ne doivent pas toutes disparaître.
        if not _internet_ok():
            from . import network
            network.check()
            late = network.problem() == 'date'
            kodi.log('Chaîne %s : pas de réponse, %s' % (name, 'la date de la box est fausse' if late
                                                        else 'internet ne répond pas non plus'))
            kodi.notify(T(33556 if late else 33422), ms=7000)
            return
        if channel and not iptvkodi.sure_dead(result) and not iptvkodi.protected_channel(channel) \
                and not iptvkodi.second_failure(channel):
            # Pas de réponse à temps, une seule fois : la chaîne reste (serveur chargé, Wi-Fi faible…).
            kodi.log('Chaîne %s : pas de réponse à temps, gardée (retirée si ça se répète)' % name)
            if not shown:
                kodi.notify(T(33413), ms=6000)
        elif channel and iptvkodi.note_dead_here(channel):
            with _TV_LOCK:          # sa panne ne compte pas comme une TV abîmée
                self.tv_failures = [(t, c) for t, c in list(self.tv_failures) if c != name]
            kodi.notify(T(33421) % name, ms=9000)
        elif channel:
            kodi.notify(T(33424) % name, ms=8000)   # chaîne principale ★ ou du pays : gardée
        elif not shown:
            kodi.notify(T(33413), ms=6000)

    # --- Mise à jour faite par Kodi ---------------------------------------------------------

    def _update_waiting(self):
        from . import updater
        return bool(kodi.HOME.getProperty(updater.PENDING) or kodi.HOME.getProperty('raketa.updated.tell'))

    def _ask_update(self):
        """« Raketa Flow a été mis à jour » : seulement quand rien ne joue, sans fenêtre ouverte
        (recherche des liens, fin de vidéo, installation…) et un peu après la dernière vidéo."""
        from . import setup, updater
        playing = self.session is not None or kodi.playing() or trailer.playing()
        if playing:
            self.last_playback = time.time()
        if self.asking or not updater.quiet(
                playing, xbmc.getCondVisibility('System.HasActiveModalDialog | Window.IsActive(fullscreenvideo)'),
                xbmc.getGlobalIdleTime(), time.time() - self.last_playback,
                busy=(setup.installing() or not kodi.setting_bool('setup_done', False)
                      or not kodi.HOME.getProperty('raketa.boot.done')
                      or bool(kodi.HOME.getProperty('raketa.loading.title'))
                      or not self._skin_shown()
                      or getattr(self, 'reconnecting', False))):   # la vidéo va repartir : pas maintenant
            return
        self.asking = True

        def ask():
            try:
                if kodi.HOME.getProperty(updater.PENDING):
                    updater.ask_restart()
                else:
                    updater.tell_updated()
            except Exception as error:
                kodi.log('Mise à jour faite : %s' % error, xbmc.LOGWARNING)
            finally:
                self.asking = False
        worker = threading.Thread(target=ask)     # la boucle continue de suivre une lecture éventuelle
        worker.daemon = True
        worker.start()

    # --- Vidéo figée et coupure du réseau ----------------------------------------------------

    def freeze_watching(self):
        """Une vidéo ou une chaîne joue : on la regarde chaque seconde."""
        return self.player.isPlayingVideo() and not trailer.playing()

    @staticmethod
    def _guarded(step):
        try:
            step()
        except Exception as error:
            kodi.log('Service : %s' % error, xbmc.LOGWARNING)

    def _watch_freeze(self):
        # (une bande-annonce qui charge mal n'est pas une coupure de la vraie vidéo qui suit)
        playing = self.player.isPlayingVideo() and not trailer.playing()
        position = None
        if playing:
            try:
                position = self.player.getTime()
            except RuntimeError:
                position = None
        paused = playing and xbmc.getCondVisibility('Player.Paused')
        now = time.time()
        state = self.freeze.update(playing, paused, position, now)
        if state == 'lost' and self._online_now(now):
            state = 'slow'                 # internet marche : c'est ce lien qui ne répond plus
        self._show_freeze(state)
        if state and self.session and not self.stuck_stop \
                and (not player.adopted(self.session.info) or self.session.info.get('menu_torrent')) \
                and kodi.setting_bool('auto_reconnect', True):
            limit = stall.STUCK_FOR if stall.hosts_of([self.playing_file]) or '://' not in self.playing_file \
                else stall.STUCK_TORRENT
            if self.freeze.stuck(now, limit) and self._online_now(now):
                # Kodi peut garder l'image figée des minutes entières : on relance au même endroit.
                kodi.log('Vidéo figée depuis %ds avec internet : ce lien ne répond plus' % int(limit))
                self.stuck_stop = True
                # L'écran est à cette relance : un changement de qualité en préparation, abandonné par cet arrêt,
                # l'effaçait (l'accueil restait 2 à 5 s, et Retour n'y faisait rien).
                kodi.HOME.setProperty(player.LOADING_LAUNCH, '%.3f' % now)
                player.set_loading(self.session.info, T(32300) % player.fmt_time(self.session.position))
                letgo.stop()                # (l'écran de chargement est déjà là : l'accueil ne clignote pas)

    def _online_now(self, now):
        """La box a internet ? Demandé dans un fil (jusqu'à 8 s), au plus toutes les 15 s. False tant
        qu'on ne sait pas."""
        check = self.net_check
        if now - check['at'] >= 15 and not check['busy']:
            check['at'], check['busy'] = now, True

            def work():
                try:
                    check['online'] = stall.online(should_stop=self.monitor.abortRequested)
                finally:
                    check['busy'] = False
            try:
                _spawn(work)
            except RuntimeError:
                check['busy'] = False
        return check['online'] if now - check['at'] < 30 else False

    def _show_freeze(self, state):
        if state == self.freeze_shown:
            return
        if state == 'lost' and self.freeze_shown != 'lost':
            kodi.log('Lecture figée depuis %ds : connexion perdue ?' % int(stall.LOST_AFTER))
        self.freeze_shown = state
        if state:
            kodi.HOME.setProperty(stall.PROPERTY, state)
        else:
            kodi.HOME.clearProperty(stall.PROPERTY)

    def _tv_hosts(self):
        try:
            from . import iptvkodi
            return stall.hosts_of([url for _, url in iptvkodi.configured_sources()])
        except Exception:
            return []

    def _start_reconnect(self, relaunch, hosts, suspect=''):
        self.reconnect_cancel.set()                  # une seule attente à la fois
        cancel = self.reconnect_cancel = threading.Event()
        worker = threading.Thread(target=self._reconnect, args=(relaunch, hosts, cancel, suspect))
        worker.daemon = True
        worker.start()

    def _reconnect(self, relaunch, hosts, cancel, suspect=''):
        """Attend le retour du réseau (15 min au plus), puis relance. Annulé si autre chose démarre."""
        self.reconnecting = True
        self.launch_mark = kodi.HOME.getProperty(player.LOADING_LAUNCH)
        try:
            self._wait_and_relaunch(relaunch, hosts, cancel, suspect)
        finally:
            self.reconnecting = False
            if not cancel.is_set() and not self.player.isPlaying() and not self._other_launch():
                player.clear_loading()               # rien n'est reparti : l'écran ne reste pas

    def _other_launch(self):
        """Un autre titre a été cliqué pendant l'attente : la relance lui laisse la place, et l'écran."""
        return player.launched_since(self.launch_mark)

    def _wait_and_relaunch(self, relaunch, hosts, cancel, suspect=''):
        self.monitor.waitForAbort(1)
        if xbmc.getCondVisibility('Window.IsVisible(okdialog)'):
            xbmc.executebuiltin('Dialog.Close(okdialog,true)')     # « Échec de la lecture » de Kodi
            self.monitor.waitForAbort(0.3)
        deadline = time.time() + RECONNECT_FOR
        tries = 0
        told = False                     # « Connexion perdue » : seulement si la box n'a plus internet
        try:
            while not self.monitor.abortRequested() and not cancel.is_set() and time.time() < deadline:
                if self.player.isPlaying():
                    return                               # on regarde déjà autre chose
                if self._other_launch():
                    kodi.log('Relance abandonnée : un autre titre a été lancé')
                    return
                if player.back_pressed():
                    kodi.log('Relance arrêtée avec Retour')
                    return
                player.hold_remote()                     # (cette fenêtre se ferme seule après 30 s)
                online = stall.online(hosts, should_stop=lambda: cancel.is_set() or player.back_pressed()
                                      or self.monitor.abortRequested())
                if self._other_launch() or player.back_pressed():
                    continue                             # (cliqué pendant ce test, qui prend quelques secondes)
                if not online:
                    if not told:
                        told = True
                        player.clear_loading()
                        kodi.notify(T(33164), ms=6000)
                        kodi.set_activity(T(33165))
                    self.monitor.waitForAbort(4)
                    continue
                if suspect and not told:
                    # La box a internet, et une avance a bloqué la vidéo : cet hébergeur n'accepte pas de
                    # deuxième connexion. La relance, et ses prochaines vidéos, passent par le relais.
                    from . import hoststats
                    kodi.log('Une avance bloque la vidéo : %s passera par le relais' % suspect)
                    hoststats.note_links({'host': suspect}, 1)
                suspect = ''
                tries += 1
                kodi.set_activity('')
                kodi.log('%s (essai %d)' % ('Réseau revenu : la lecture repart' if told else 'La lecture repart', tries))
                if relaunch():
                    return
                # (la relance est elle-même un lancement : c'est lui le dernier, maintenant)
                self.launch_mark = kodi.HOME.getProperty(player.LOADING_LAUNCH)
                if tries >= RECONNECT_TRIES:
                    break
                # Réseau encore instable : on réessaie un peu plus tard.
                told = True
                kodi.set_activity(T(33165))
                for _ in range(10):
                    if cancel.is_set() or self._other_launch() or self.monitor.waitForAbort(2):
                        break
        finally:
            kodi.set_activity('')
        if not cancel.is_set() and not self.monitor.abortRequested():
            kodi.notify(T(33166), ms=8000)

    def _run_job(self, do, info, position=0, launch=None):
        """Relance une lecture (autre source, qualité, retour du réseau) dans un appel de
        l'extension, et non dans un fil du service : la lecture crée des xbmc.Player et des
        xbmc.Monitor, qui ne doivent naître que dans le fil principal d'un appel (sinon Kodi peut
        planter sur Android). True si une autre source a été lancée."""
        token = '%d%03d' % (int(time.time() * 1000), threading.get_ident() % 1000)
        order = {'info': info, 'position': int(position or 0)}
        if do == 'reconnect' or launch is not None:
            # (l'extension vérifie encore en démarrant, 1 à 2 s : un titre cliqué entre-temps passe avant)
            order['launch'] = self.launch_mark if launch is None else launch
        kodi.HOME.setProperty(player.JOB_INFO % token, json.dumps(order, default=str))
        self.relaunching, started = info.get('key') or '', False
        xbmc.executebuiltin('RunPlugin(plugin://%s/?a=job&do=%s&token=%s)' % (kodi.ADDON_ID, do, token))
        begin = time.time()
        try:
            while not self.monitor.abortRequested():
                result = kodi.HOME.getProperty(player.JOB_RESULT % token)
                if result:
                    started = result == '1'
                    return result in ('1', '2')      # '2' : arrêté avec Retour, on ne relance pas
                waited = time.time() - begin
                if waited > JOB_LIMIT:
                    return True                  # trop long : on ne relance surtout pas une 2e fois
                if waited > JOB_START and kodi.HOME.getProperty(player.JOB_INFO % token):
                    kodi.log('Relance (%s) : l\'extension n\'a pas démarré' % do, xbmc.LOGWARNING)
                    return False
                if self.monitor.waitForAbort(0.5):
                    break
            return False
        finally:
            if not started:
                self.relaunching = ''                # rien n'est reparti : la suite est un choix de l'utilisateur
            kodi.HOME.clearProperty(player.JOB_INFO % token)
            kodi.HOME.clearProperty(player.JOB_RESULT % token)

    def _checkpoint(self, session):
        info = session.info
        if not info.get('key') or _is_clip(session) or _short_for_resume(session):
            return
        try:
            fields = dict((k, info[k]) for k in ('kind', 'title', 'year', 'tmdb', 'show', 'season', 'episode',
                                                 'art', 'play_url', 'show_key', 'anime', 'name')
                          if info.get(k) not in (None, ''))
            _history(session).note_position(info['key'], session.position, session.total, **fields)
        except Exception as error:          # jamais gênant pour la lecture
            kodi.log('Position (en cours) : %s' % error, xbmc.LOGDEBUG)

    def _save(self, session, finished, replaced=False):
        info = session.info
        if not info.get('key') or not session.total:
            return
        if _is_clip(session) or _short_for_resume(session):
            kodi.log('%s : vidéo de %d s à la place du titre, reprise gardée' % (info.get('title', ''), session.total))
            return
        position = session.total if finished else session.position
        fields = dict((k, info[k]) for k in ('kind', 'title', 'year', 'tmdb', 'show', 'season', 'episode',
                                             'art', 'play_url', 'show_key', 'anime', 'name', 'genres')
                      if info.get(k) not in (None, ''))
        try:
            _history(session).save_position(info['key'], position, session.total, **fields)
            kodi.log('Position enregistrée : %s à %ds/%ds' % (info['key'], position, session.total))
        except (IOError, OSError) as error:        # box pleine : la suite (épisode suivant) se fait quand même
            from . import listing
            listing.box_full(error)
        player.bump_continue_row()
        if not finished and kodi.HOME.getProperty(voices.REOPENING) == info['key']:
            return                                 # rouvert dans une autre langue : Trakt le notait vu deux fois
        if not self.monitor.abortRequested():      # (Kodi se ferme : pas de nouvelle requête)
            threading.Thread(target=_publish_rows).start()
            threading.Thread(target=self._mark_on_trakt, args=(info, position, session.total, replaced)).start()

    @staticmethod
    def _mark_on_trakt(info, position, total, replaced=False):
        from . import traktmark
        try:
            traktmark.send(info, position, total, replaced=replaced)
        except Exception as error:
            kodi.log('Trakt : %s' % error, xbmc.LOGWARNING)

    # --- Pendant la lecture --------------------------------------------------------------

    def tick(self):
        session = self.session
        if not session or not self.player.isPlayingVideo():
            return
        try:
            session.position = self.player.getTime()
            session.total = self.player.getTotalTime()
        except RuntimeError:
            return
        if session.position <= 0 or not session.total:
            return
        if not getattr(session, 'checked', False) and session.position > 8:
            session.checked = True
            if not _short_for_resume(session):
                self._verify(session)
        if session.position >= 60 and time.time() - session.saved_at >= CHECKPOINT_EVERY:
            # Position notée pendant la lecture aussi : si Android ferme Kodi (mémoire) ou si le
            # courant coupe, la reprise n'est pas perdue.
            session.saved_at = time.time()
            self._checkpoint(session)
        if xbmc.getCondVisibility('Player.Caching') or self.freeze.jumping(time.time()) is not None:
            session.busy_at = time.time()    # la vidéo recharge : le réseau est à elle
        if not session.prepare_started and session.position > PREPARE_AFTER \
                and (session.is_episode or self._queue_check(session)):
            # Dès le début : y a-t-il une suite ? Oui : bouton « Épisode suivant » (liens cherchés à
            # la moitié, ou tout de suite si on le presse). Non : pas de bouton.
            session.prepare_started = True
            threading.Thread(target=self._prepare_next, args=(session,)).start()
        if (not session.is_episode or getattr(session, 'last_one', False)) and not session.recos_started \
                and session.total - session.position < 600:
            session.recos_started = True
            threading.Thread(target=self._load_recos, args=(session,)).start()
        self._voice(session)
        self._skip(session)
        self._upnext(session)
        self._adaptive(session)

    def _voice(self, session):
        """Langue du son. Au début : celle choisie pour ce titre est remise si Kodi en a ouvert une autre.
        Ensuite : un changement fait ailleurs que dans le panneau de Raketa Flow est retenu aussi."""
        now = time.time()
        changed = kodi.HOME.getProperty(voices.CHANGED)
        if changed:
            kodi.HOME.clearProperty(voices.CHANGED)
            self._voice_changed(session, changed, now)
            return
        heard = voices.code(xbmc.getInfoLabel('VideoPlayer.AudioLanguage'))
        if not session.voice_checked:
            if session.position < 1 or self.freeze.jumping(now) is not None \
                    or kodi.HOME.getProperty('raketa.loading.title') or xbmc.getCondVisibility('Player.Caching'):
                return                       # pas encore à l'endroit de la reprise
            from . import tracks
            props = tracks.state()
            streams = props.get('audiostreams') or []
            session.voice_checked, session.voice = True, heard
            choice = voices.choice(session.info)
            if not voices.has(streams, choice.get('lang')) and any('\x00' in (s.get('language') or '') for s in streams):
                choice = {'lang': voices.usual()}      # Kodi n'a pas su lire les langues de ce flux
            index = voices.pick(streams, choice, (props.get('currentaudiostream') or {}).get('index'))
            if index is not None:
                kodi.log('Langue du son : piste %d (%s)' % (index, choice['lang']))
                tracks.set_audio(props['playerid'], index)
                self._voice_changed(session, choice['lang'], now)
        elif not heard or heard == session.voice:
            session.voice_until = 0.0 if heard else session.voice_until
        elif not session.voice:
            session.voice = heard                      # langue connue un peu après le début
        elif now >= session.voice_until:               # (l'ancienne reste affichée pendant tout le changement)
            voices.note(session.info, {'language': heard})
            self._voice_changed(session, heard, now)

    def _voice_changed(self, session, language, now):
        """Kodi recharge la vidéo là où elle est pour changer de piste : ce n'est ni une coupure, ni un lien
        trop lent (au bout de quelques secondes, Raketa Flow en cherchait un autre, dans une autre langue)."""
        before, session.voice = session.voice, language if language != '?' else ''
        session.voice_checked, session.voice_until, session.busy_at = True, now + 60, now
        self.freeze.aim(session.position, now)
        from . import subs
        wanted, said = subs.languages()[0], session.info.get('source_lang', '')
        if before != session.voice and not (before and subs.audio_in(wanted, before, said)
                                            == subs.audio_in(wanted, session.voice, said)):
            # Son en version d'origine : sous-titres français, et l'inverse. (De l'anglais au japonais, rien ne
            # change : les sous-titres réglés à la main restent.)
            self._subtitles(session.voice)

    def _usual_voice(self):
        """Plus rien ne joue ni ne s'ouvre depuis quelques secondes : Kodi retrouve la langue du son de ses réglages."""
        if not kodi.HOME.getProperty(voices.FORCED) or self.session or self.media_since or kodi.playing() \
                or kodi.HOME.getProperty('raketa.loading.title'):
            self.voice_idle = 0.0
            return
        self.voice_idle = self.voice_idle or time.time()
        if time.time() - self.voice_idle >= 4:
            self.voice_idle = 0.0
            voices.restore()

    def _verify(self, session):
        """La vidéo est-elle la bonne ? Sa durée comparée à celle du titre (TMDB) ; vérification
        affichée dans les commandes du lecteur. Beaucoup trop courte (extrait, bande-annonce, faux) :
        Raketa Flow le dit et propose une autre source (choisie seule si c'est flagrant)."""
        from . import sources
        if session.is_episode and str(session.info.get('season')) == '0':
            return                           # épisode spécial : souvent très court, c'est normal
        verdict = sources.duration_verdict(session.total, session.info.get('runtime'), session.info.get('kind'))
        if verdict == 'ok':
            kodi.HOME.setProperty(player.SOURCE_CHECK, T(33328))
        elif verdict:
            kodi.HOME.setProperty(player.SOURCE_CHECK, T(33329))
            kodi.log('Durée suspecte : %ds pour %s min annoncées (%s)'
                     % (session.total, session.info.get('runtime'), session.info.get('title', '')), xbmc.LOGWARNING)
            session.asking = True
            threading.Thread(target=self._offer_other_source, args=(session, verdict)).start()

    def _offer_other_source(self, session, verdict):
        import xbmcgui
        info = session.info
        title = info.get('show') or info.get('title', '')
        text = T(33323) % (player.fmt_time(session.total), title, player.fmt_time(int(info['runtime']) * 60))
        # yesnocustom : 1 = oui, 0 = non (ou pas de réponse), -1 = Retour ; yesno ne distinguait pas « Garder
        # cette vidéo » du silence. (Texte vide : pas de troisième bouton.)
        asked, launch = time.time(), kodi.HOME.getProperty(player.LOADING_LAUNCH)
        if verdict == 'very_short' and info.get('kind') != 'episode':      # sans réponse : autre source
            # (un épisode garde sa vidéo sans réponse : la durée d'une série sur TMDB est celle d'un
            # épisode type, des épisodes plus courts sont normaux)
            keep = session.kept = xbmcgui.Dialog().yesnocustom(
                kodi.NAME, text, '', nolabel=T(33325), yeslabel=T(33324), autoclose=KEEP_FOR * 1000) == 1
        else:                            # sans réponse : on garde
            answer = xbmcgui.Dialog().yesnocustom(kodi.NAME, text, '', nolabel=T(33324), yeslabel=T(33325),
                                                  autoclose=KEEP_FOR * 1000)
            keep = answer != 1
            # (un clip fini pendant la question la ferme : Kodi répond « 0 », comme « Garder cette vidéo »)
            session.kept = answer == 0 and time.time() - asked < KEEP_FOR - 0.5 and kodi.playing_video()
        if not keep:
            self._leaving(session)
        if keep or session.over == 'stopped' or (self.session or session) is not session \
                or player.launched_since(launch):
            return                       # gardée, quittée avec Retour, ou autre chose de lancé
        if session.over and kodi.playing():
            return                       # (une chaîne, une vidéo d'une autre extension)
        # (un clip de 20 s finit pendant la question : la réponse compte quand même)
        self._reject(session, launch)

    def _leaving(self, session, limit=5):
        """Stop ferme aussi la question, un instant avant que Kodi annonce l'arrêt : sans l'attendre, une autre source
        partait alors qu'on venait de quitter la vidéo."""
        for _ in range(limit * 10):
            if session.over or xbmc.getCondVisibility('Window.IsActive(fullscreenvideo) + Player.HasVideo') \
                    or self.monitor.waitForAbort(0.1):
                return

    def _reject(self, session, launch=None):
        """Pas la bonne vidéo : cette source est écartée, une autre part d'où le titre devait partir."""
        if session.rejected:
            return
        session.rejected = True
        try:
            if session.total >= player.CLIP_MAX and _short_for_resume(session):
                # Vraie vidéo, trop courte pour cette reprise : la même, depuis le début (jamais écartée).
                kodi.notify(T(33478) % player.fmt_time(session.info['resume_at']), ms=8000)
                self._run_job('reconnect', session.info, 0, launch)
            else:
                self._run_job('reject', session.info, 0, launch)
        except Exception as error:
            kodi.log('Autre source : %s' % error, xbmc.LOGWARNING)

    def _adaptive(self, session):
        """Connexion trop lente : même vidéo en qualité plus basse ; redevenue rapide : on propose
        de revenir à la qualité d'origine."""
        if session.switching or not kodi.setting_bool('adaptive_quality', True):
            return
        if player.launching():
            session.watch.caching = False        # (le temps de cette recherche ne compte pas comme une attente)
            return      # un autre titre se cherche par-dessus cette vidéo : sa recherche était perdue
        if session.info.get('torrent') or player.elementum_file(session.info.get('source')):
            return      # torrent : Elementum met en mémoire à son rythme, pas d'autre qualité à prendre
        state = session.watch.update(xbmc.getCondVisibility('Player.Caching'), time.time(),
                                     self.freeze.jumping(time.time()) is not None)
        if state == 'slow' or (state == 'fast' and session.info.get('downgraded_from')
                               and not session.declined_up):
            session.switching = True
            threading.Thread(target=self._switch_quality, args=(session, state)).start()

    def _switch_quality(self, session, state):
        try:
            # (une vidéo quittée ou un autre titre lancé avant que l'extension démarre passe avant)
            done = self._run_job('down' if state == 'slow' else 'up', session.info, 0,
                                 kodi.HOME.getProperty(player.LOADING_LAUNCH))
            if state == 'fast' and not done:
                session.declined_up = True
        except Exception as error:
            kodi.log('Qualité adaptative : %s' % error, xbmc.LOGWARNING)
        finally:
            session.switching = False

    def _load_segments(self, session):
        """Intro apprise sur cette série, puis AniSkip pour les animes (en arrière-plan)."""
        learned = nextup.learned_intro(player.intro_memory().history(session.info.get('show_key')))
        if learned:
            session.segments = [learned]
        if session.info.get('anime') and kodi.setting_bool('aniskip', True):
            threading.Thread(target=self._aniskip, args=(session,)).start()

    def _aniskip(self, session):
        info = session.info
        for _ in range(20):                                    # durée connue au bout de quelques s
            if session.total or session.stop.is_set():
                break
            self.monitor.waitForAbort(0.5)
        mal_id, segments = nextup.anime_segments(info.get('show') or info.get('title', ''), info.get('season'),
                                                 info.get('episode'), int(session.total or 0), info.get('year'))
        if segments and not session.stop.is_set():
            session.segments = segments
            kodi.log('AniSkip (MAL %s) : %s' % (mal_id, ', '.join('%s %d-%d' % (s['type'], s['start'], s['end'])
                                                                   for s in segments)))

    @staticmethod
    def _queue_check(session, now=None, every=QUEUE_CHECK_EVERY):
        """Film : une file « À suivre » attend-elle ? Le fichier des listes n'est relu que toutes
        les 30 s (pas à chaque seconde du film sur une petite box)."""
        now = time.time() if now is None else now
        if now - getattr(session, 'queue_checked_at', 0) < every:
            return False
        session.queue_checked_at = now
        return _queue_waiting()

    def _skip(self, session):
        segment = nextup.active_segment(session.segments, session.position)
        enabled = session.is_episode and session.position < nextup.INTRO_OFFER_UNTIL \
            and kodi.setting_bool('skip_button', True)
        if kodi.HOME.getProperty(nextup.INTRO_SKIPPED):
            kodi.HOME.clearProperty(nextup.INTRO_SKIPPED)
            session.intro_done = True
        over = session.intro_done or nextup.intro_is_over(session.segments, session.position)
        self._publish_intro(nextup.intro_offer(session.is_episode, session.position, segment, enabled, over))
        dialog = self.skip_dialog
        busy = xbmc.getCondVisibility(REMOTE_DIALOGS)
        if dialog and not dialog.closed and busy and segment and id(segment) == dialog.segment_id:
            # Une fenêtre du lecteur s'ouvre (décalage des sous-titres, réglages…) : le bouton
            # « Passer l'intro » lui laisse la télécommande (il la gardait : Droite, Gauche et OK
            # n'arrivaient plus au curseur) et revient à sa fermeture si l'intro n'est pas finie.
            dialog.close()
            self.skip_dialog = None
            session.handled.discard(dialog.segment_id)
            return
        if dialog and (dialog.closed or not segment or id(segment) != dialog.segment_id):
            if dialog.result == 'skip':
                self._seek(dialog.segment_end)
            if not dialog.closed:
                dialog.close()
            self.skip_dialog = None
        elif dialog:
            dialog.settle()
        if not segment or id(segment) in session.handled or segment['type'] == nextup.OUTRO:
            return
        if session.intro_done and segment['type'] == nextup.INTRO:
            # Intro déjà passée avec le bouton du lecteur : son saut arrive (0,5 à 2 s sur une Mi
            # Box) ; pas de seconde fenêtre « Passer l'intro » entre-temps.
            session.handled.add(id(segment))
            return
        if kodi.setting_bool('skip_auto', False) and not segment.get('learned'):
            # « Passer les intros automatiquement » marche aussi bouton masqué : il ne servait
            # à rien quand « Afficher le bouton » était coupé.
            session.handled.add(id(segment))
            self._seek(segment['end'])
            kodi.notify(T(32330) if segment['type'] == nextup.INTRO else T(32331), ms=2000)
            return
        if not kodi.setting_bool('skip_button', True):
            session.handled.add(id(segment))
            return
        if busy or xbmc.getCondVisibility('Window.IsActive(seekbar)'):
            return      # commandes, réglages ou barre de progression : le bouton attend leur fermeture
        session.handled.add(id(segment))
        from .windows import SkipDialog
        label = T(32332) if segment['type'] == nextup.INTRO else T(32333)
        dialog = SkipDialog.create(label=label)
        dialog.segment_id = id(segment)
        dialog.segment_end = segment['end']
        self.skip_dialog = dialog
        dialog.show()

    def _upnext(self, session):
        dialog = self.upnext_dialog
        if dialog:
            if dialog.closed:
                self.upnext_dialog = None
                if dialog.result == 'play':
                    self.auto_chain = 0
                    self._play_next(auto=False, go=True)     # déjà « Lire maintenant » : pas de 2e carte
                return
            if player.preparing_next():
                # « Suivant » pressé pendant le compte à rebours : sa jauge suit la suite, la carte part.
                dialog.close()
                self.upnext_dialog = None
                return
            if session.position < self._credits_start(session) - 5:
                # Retour en arrière pendant le compte à rebours (touche de recul, téléphone) : l'épisode suivant
                # partait quand même. La carte reviendra au vrai générique.
                dialog.close()
                self.upnext_dialog, session.upnext_done = None, False
                return
            if xbmc.getCondVisibility('Player.Paused'):
                # En pause (ou box en veille) : le compte à rebours attend aussi.
                dialog.deadline = time.time() + max(1, getattr(dialog, 'left', dialog.seconds))
                return
            left = int(dialog.deadline - time.time())
            dialog.left = left
            dialog.tick(left)
            if left <= 0:
                dialog.close()
                self.upnext_dialog = None
                self._play_next(auto=True)
            return
        if session.upnext_done or not session.upcoming or not kodi.setting_bool('autoplay_next', True):
            return
        if _is_clip(session):
            return          # petit clip à la place du titre (« fichier supprimé »…) : rien ne s'enchaîne
        if player.preparing_next():
            return          # « Suivant » déjà demandé : pas de carte « À suivre » en plus de la jauge
        if session.position < self._credits_start(session):
            return
        session.upnext_done = True
        if kodi.HOME.getProperty(player.NEXT_PREFIX + 'state') == 'none':
            return                                              # pas de source pour la suite
        if self.auto_chain >= max(1, kodi.setting_int('still_after', 3)) and xbmc.getGlobalIdleTime() > STILL_IDLE:
            self._still_watching()
            return
        from .windows import UpNextDialog
        seconds = max(5, kodi.setting_int('upnext_countdown', 10))
        dialog = UpNextDialog.create(upcoming=self._upcoming(session), seconds=seconds)
        dialog.deadline = time.time() + seconds
        self.upnext_dialog = dialog
        dialog.show()

    @staticmethod
    def _upcoming(session):
        """La suite, celle du bouton « Suivant » : un titre de la file « À suivre » sans aucun lien a pu laisser
        sa place à celui d'après, ici ou dans l'appel lancé par le bouton."""
        shown = player.shown_next()
        if shown and shown['url'] != session.upcoming.get('url'):
            session.upcoming = shown
        return session.upcoming

    def _credits_start(self, session):
        """Début du générique : AniSkip s'il le connaît, sinon N secondes avant la fin (jamais dans la première
        moitié : la carte s'ouvrait dès le début d'une vidéo très courte)."""
        for segment in session.segments:
            if segment['type'] == nextup.OUTRO and segment['start'] > session.total * 0.6:
                return segment['start']
        if not session.is_episode:
            # Film suivi d'un titre de la file : la carte arrive avec le générique (plus long).
            return max(session.total * 0.5, session.total - max(60, min(300, int(session.total * 0.04))))
        return max(session.total * 0.5, session.total - max(10, kodi.setting_int('upnext_seconds', 40)))

    def _still_watching(self):
        def ask():
            import xbmcgui
            if xbmcgui.Dialog().yesno(kodi.NAME, T(32334), nolabel=T(32335), yeslabel=T(32336),
                                      autoclose=60000):
                self.auto_chain = 0
                self._play_next(auto=False, go=True)
        threading.Thread(target=ask).start()

    def _play_next(self, auto, go=False):
        if kodi.HOME.getProperty(player.NEXT_PREFIX + 'url'):
            session = self.session
            if session:
                session.advanced = True
            xbmc.executebuiltin('RunPlugin(plugin://%s/?a=next%s%s)' % (kodi.ADDON_ID, '&auto=1' if auto else '',
                                                                           '&go=1' if go else ''))

    def _seek(self, position):
        try:
            if self.player.isPlayingVideo():
                kodi.seek(self.player, position - 1)
        except RuntimeError:
            pass

    def _close_dialogs(self):
        for name in ('skip_dialog', 'upnext_dialog', 'end_screen'):
            dialog = getattr(self, name, None)
            if dialog and not dialog.closed:
                dialog.close()
            setattr(self, name, None)
        self._publish_intro(('', ''))
        kodi.HOME.clearProperty(nextup.INTRO_SKIPPED)    # « intro passée » ne vaut que pour cette vidéo

    def _publish_intro(self, offer):
        if offer != self.intro_offer:
            self.intro_offer = offer
            kodi.HOME.setProperty(nextup.INTRO_OFFER, offer[0])
            kodi.HOME.setProperty(nextup.INTRO_END, offer[1])

    # --- Préparations en arrière-plan ---------------------------------------------------------

    def _prepare_next(self, session):
        # La suite tout de suite (bouton « Suivant » du lecteur), ses liens à la moitié de la vidéo :
        # assez tôt pour être prêts à la fin, assez tard pour ne pas chercher si on abandonne.
        upcoming = player.find_upcoming(session.info, should_stop=session.stop.is_set)
        if not upcoming or session.stop.is_set():
            session.last_one = not upcoming          # suggestions de fin cherchées avant la fin (tick)
            return
        session.upcoming = upcoming
        if not kodi.setting_bool('prepare_next', True):
            return               # pas de préparation à la moitié : le bouton la lance quand on le presse
        while not session.stop.is_set() and not (half_way(session) and session.steady()):
            session.stop.wait(2.0)
        if not session.stop.is_set():
            # (un titre de la file sans aucun lien laisse sa place : la suite retenue peut être une autre)
            session.upcoming = player.prepare_sources(session.info, self._upcoming(session),
                                                      should_stop=session.stop.is_set) or session.upcoming

    def _load_recos(self, session):
        from . import discover, recommend
        try:
            session.recos = recommend.similar(session.info)
        except Exception as error:
            kodi.log('Recommandations indisponibles : %s' % error, xbmc.LOGWARNING)
            session.recos = []
        try:
            # Film d'une saga : le film suivant passe en premier (« La suite de la saga »).
            following = discover.next_in_saga(session.info)
        except Exception as error:
            kodi.log('Saga indisponible : %s' % error, xbmc.LOGWARNING)
            following = None
        if following:
            session.recos = [dict(following, name=following.get('title', ''),
                                  label=T(32390) % following.get('title', ''),
                                  title=T(32390) % following.get('title', ''))] + \
                [e for e in session.recos if str(e.get('tmdb')) != str(following.get('tmdb'))]

    def _end_screen(self, session):
        if not kodi.setting_bool('end_recos', True):
            return
        over = time.time()
        if session.recos is None:
            self._load_recos(session)
        entries = session.recos or []
        self.monitor.waitForAbort(1.0)
        if not entries or self._screen_taken(over):
            return
        from .windows import EndScreen
        title = session.info.get('show') or session.info.get('title', '')
        self.end_screen = screen = EndScreen.create(title=T(32337) % title, entries=entries)
        if self.end_screen is screen:             # (sinon une vidéo a démarré pendant sa création : started)
            screen.doModal()
        choice = screen.result
        self.end_screen = None
        del screen
        if isinstance(choice, dict) and choice.get('path'):
            self._open_choice(choice, entries)

    def _screen_taken(self, over):
        """L'utilisateur est passé à autre chose depuis la fin de la vidéo (over) : un autre titre se lance, ou une
        fenêtre est ouverte. L'écran de fin s'ouvrait par-dessus et prenait la télécommande."""
        home = kodi.HOME
        for _ in range(10):                       # (les fenêtres du lecteur mettent un instant à se fermer)
            try:
                asked = float(home.getProperty(player.LAST_REQUEST) or 0) > over
            except ValueError:
                asked = False
            if asked or self.player.isPlaying() or home.getProperty(player.CLICK) \
                    or home.getProperty('raketa.loading.title'):
                return True
            if not xbmc.getCondVisibility('System.HasActiveModalDialog'):
                return False
            if self.monitor.waitForAbort(0.3):
                break
        return True

    @staticmethod
    def _open_choice(choice, entries):
        """Suggestion choisie en fin de vidéo : sa page, comme partout ailleurs. Une série s'ouvrait en
        simple dossier « Saison 1 », et un film partait sans passer par sa page."""
        from . import titlepage
        entry = next((e for e in entries if e.get('path') == choice['path']), {})
        # (« La suite : … » n'est que le texte de la tuile : la page garde le vrai titre)
        page = titlepage.page_path(dict(entry, title=entry.get('name') or entry.get('title')))
        if page and (choice.get('folder') or not xbmc.getCondVisibility(titlepage.CLICK_PLAY)):
            xbmc.executebuiltin('RunPlugin(%s)' % page)
        elif choice.get('folder'):
            xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % choice['path'])
        else:
            xbmc.executebuiltin('RunPlugin(%s)' % choice['path'])

    # --- Boucle principale -------------------------------------------------------------------

    def _housekeeping(self):
        """Fil de fond : ne travaille que si rien ne joue et que la télécommande est posée."""
        from . import audiosync, lgdev, listing, partners, perf, setup, subs
        monitor = self.monitor

        def busy():
            return (monitor.abortRequested() or self.session is not None or kodi.playing()
                    or xbmc.getGlobalIdleTime() < IDLE_FOR_WORK)

        def waiting():
            """On attend quelque chose sans toucher la télécommande : recherche des liens, ouverture
            d'une vidéo, question à l'écran, clavier."""
            return (bool(kodi.HOME.getProperty('raketa.loading.title') or kodi.HOME.getProperty('raketa.click')
                         or self.media_since)
                    or xbmc.getCondVisibility('System.HasActiveModalDialog | Window.IsActive(virtualkeyboard)'))

        for job in (setup.apply_elementum_rules, perf.ensure_keymap, perf.ensure_splash, perf.auto_updates,
                    perf.check_vstream_update, setup.subtitle_list_once, partners.refresh_players,
                    perf.apply_images, perf.vstream_no_upnext, perf.apply_tv, perf.pvr_gate, perf.clean_if_due,
                    subs.configure_a4k, setup.french_first_once, voices.after_restart, setup.follow_audio_language,
                    setup.follow_subtitle_language, setup.follow_trakt_rating, audiosync.maintain):
            if monitor.abortRequested():
                return
            try:
                job()
            except Exception as error:     # un entretien raté ne doit pas arrêter le service
                kodi.log('Entretien %s : %s' % (job.__name__, error), xbmc.LOGWARNING)
        if perf.elementum_on_demand():
            kodi.HOME.setProperty('raketa.elementum.used', str(int(time.time()) - perf.ELEMENTUM_IDLE + 120))
        news_done = False
        guide_next = 0.0              # guide TV allégé : vérifié toutes les heures (refait chaque jour)
        rules_next = 0                               # règles Elementum / Burst vérifiées
        newep_next = 0.0                             # « Nouveaux épisodes » des séries suivies
        warm_next = 0.0                              # préparation du catalogue (premier lancement)
        to_reload = set()
        while not monitor.waitForAbort(15):
            if to_reload and not self.session:
                to_reload = perf.reload_rows(to_reload)
            try:
                # 1re installation : l'assistant passe sur Raketa Flow après le démarrage du service
                # (déjà faits : rien, une simple lecture de réglage de l'apparence).
                perf.detect_touch()
            except Exception as error:
                kodi.log('Écran tactile : %s' % error, xbmc.LOGWARNING)
            try:
                perf.detect_pointer()
            except Exception as error:
                kodi.log('Magic Remote : %s' % error, xbmc.LOGWARNING)
            try:
                audiosync.apply_nav_sounds()         # réglage « Sons de navigation » changé
                audiosync.apply_keepalive()          # « Garder la sortie audio prête » changé
            except Exception as error:
                kodi.log('Sons de navigation : %s' % error, xbmc.LOGWARNING)
            try:
                from . import debrid
                debrid.follow_vstream_option()       # comptes premium donnés ou repris à vStream
                subs.follow_accounts()               # comptes de sous-titres changés
            except Exception as error:
                kodi.log('Comptes premium et vStream : %s' % error, xbmc.LOGWARNING)
            self._guarded(setup.follow_trakt_rating)     # Trakt installé ou option changée
            self._guarded(setup.follow_audio_language)   # « Langue préférée » changée
            self._guarded(setup.follow_subtitle_language)    # « Langues des sous-titres » changé
            try:
                from . import network
                if self.session is None and network.came_back(monitor.abortRequested):
                    perf.revive_soon()                   # rangées vides relues, même si on navigue
                    to_reload |= perf.revive_rows(lambda: monitor.abortRequested() or self.session is not None
                                                  or kodi.playing())
                    to_reload = perf.reload_rows(to_reload)
            except Exception as error:
                kodi.log('Retour de la connexion : %s' % error, xbmc.LOGWARNING)
            if busy() or not kodi.setting_bool('setup_done', False) or setup.installing():
                continue
            try:
                from . import updater
                updater.poll_due()                   # skin mis à jour seul (le service n'est pas relancé)
                updater.check_due()                  # « mise à jour disponible » (toutes les 12 h)
            except Exception as error:
                kodi.log('Mise à jour : %s' % error, xbmc.LOGWARNING)
            try:
                lgdev.maintain()                     # TV LG : mode développeur prolongé chaque jour
            except Exception as error:
                kodi.log('Mode développeur LG : %s' % type(error).__name__, xbmc.LOGWARNING)
            try:
                from . import lgtorrent
                lgtorrent.maintain(busy)             # TV LG : Elementum vérifié (et réparé) sur la TV
            except Exception as error:
                kodi.log('Elementum sur TV LG : %s' % type(error).__name__, xbmc.LOGWARNING)
            try:
                if not kodi.setting_bool('warm_done', False) and time.time() >= warm_next:
                    ready = perf.warm_catalog(busy)  # premier lancement : tout l'accueil préparé
                    news_done = True                 # (tout vient d'être lu)
                    if ready or busy():
                        continue                     # (interrompue : reprise au tour suivant)
                    # vStream absent ou hors ligne : réessayé dans 30 min, et le reste de
                    # l'entretien (Elementum, règles, listes, guide) se fait quand même.
                    warm_next = time.time() + 1800
                if time.time() >= newep_next and not waiting():
                    # Avant les catalogues : 1 petite requête par série suivie, au plus 4 fois par jour.
                    newep_next = time.time() + _refresh_new_episodes(lambda: busy() or waiting())
                if not news_done:                    # chaque démarrage : les nouveautés de vStream
                    news_done = perf.check_news(busy)
                    if news_done:
                        to_reload = perf.reload_rows(perf.news_rows())
                    continue
                if time.time() >= rules_next:        # Elementum installé ou réglages changés
                    rules_next = time.time() + 600
                    setup.apply_elementum_rules()
                    setup.follow_burst_option()      # « Sources torrent de Burst » changé
                if time.time() >= guide_next:        # guide TV allégé refait chaque jour
                    guide_next = time.time() + 3600
                    from . import iptvkodi
                    try:
                        iptvkodi.refresh_guide_if_due(should_stop=busy)
                    except InterruptedError:         # une vidéo a démarré : on réessaiera
                        guide_next = time.time() + 600
                try:
                    from . import platlists, providers
                    providers.refresh_lists_if_due(busy)     # listes Trakt / TV Time : une fois par jour
                    platlists.refresh_due()                  # plateforme affichée : son choix de listes
                except Exception as error:
                    kodi.log('Listes Trakt : %s' % error, xbmc.LOGWARNING)
                if listing.refresh_one():
                    kodi.set_activity('')
                    continue
                to_reload |= perf.revive_rows(busy)      # rangées affichées restées vides
                from . import instant
                instant.warm(busy)                   # lecture instantanée : liens préparés
                perf.elementum_sleep_if_idle()
                if perf.elementum_keep_awake():
                    perf.reload_elementum_rows()
            except Exception as error:
                kodi.log('Travail de fond : %s' % error, xbmc.LOGWARNING)
                kodi.set_activity('')

    def run(self):
        started = time.time()
        # Kodi relance le service quand il installe une nouvelle version de Raketa Flow, parfois en
        # pleine vidéo : pas de nouvel écran d'ouverture ni de « Qui regarde ? », et la lecture en
        # cours reste suivie (reprise, épisode suivant).
        restarted = bool(kodi.HOME.getProperty(BOOT_DONE))     # posé à la fin du démarrage de Kodi
        self.restarted = restarted
        kodi.log('Service relancé par Kodi (Kodi tournait déjà)' if restarted else 'Service démarré')
        try:
            trailer.restore_after_crash()  # son coupé par une bande-annonce, Kodi arrêté net
        except Exception as error:
            kodi.log('Son de la bande-annonce : %s' % error, xbmc.LOGWARNING)
        try:
            from . import profiles
            profiles.publish_ask()         # le skin sait si « Qui regarde ? » s'ouvrira au démarrage
        except Exception as error:
            kodi.log('Profils, question au démarrage : %s' % error, xbmc.LOGWARNING)
        try:
            from . import sync
            sync.keep_link()               # box reliée avec une vieille version : lien mis dans son fichier
            sync.publish_state()           # « État du partage » à jour dans les réglages
        except Exception as error:
            kodi.log('Partage, état : %s' % error, xbmc.LOGWARNING)
        try:
            from . import updater
            updater.note_update(restarted)  # mise à jour faite : on le dira quand rien ne jouera
        except Exception as error:
            kodi.log('Mise à jour faite : %s' % error, xbmc.LOGWARNING)
        try:
            from . import setup
            self.quiet_playback = setup.ensure_quiet_playback()   # plus de « Playback failed » de Kodi
        except Exception as error:
            kodi.log('Réglages avancés de Kodi : %s' % error, xbmc.LOGWARNING)
        try:
            from . import crashwatch
            crashwatch.start(report=not restarted)   # arrêt brusque la fois d'avant : rapport dans le journal
        except Exception as error:
            kodi.log('Suivi des arrêts : %s' % error, xbmc.LOGWARNING)
        try:
            from . import recover
            self.freeze_watch = recover.FreezeWatch(self.monitor.abortRequested,
                                                    busy=lambda: bool(self.media_since))
            self.freeze_watch.start()        # Kodi figé (écran noir) : noté, puis fermé au bout de 2 min
        except Exception as error:
            self.freeze_watch = None
            kodi.log('Guet de Kodi figé : %s' % error, xbmc.LOGWARNING)
        try:
            # Avance rapide : une seule connexion, la suite gardée d'avance. Ouvert tout de suite : après
            # une mise à jour, une vidéo est peut-être en train de le lire.
            self.relay = relay.start()
        except Exception as error:
            kodi.log('Relais vidéo : %s' % error, xbmc.LOGWARNING)
        self.guard.start()                 # Retour : arrêt immédiat, même si le serveur ne répond plus
        kodi.ON_BUTTON.update(step_back=lambda: self.step(-10), step_forward=lambda: self.step(10))
        kodi.HOME.setProperty(STEP_READY, '1')
        if restarted and xbmc.getSkinDir() == 'skin.raketaflow':
            # Mise à jour : Kodi retire l'apparence le temps de l'installer. Rien n'est ouvert ni
            # relancé (TV) avant qu'elle soit revenue. (Autre apparence : pas de signe, pas d'attente.)
            self._wait_for_skin(SKIN_WAIT)
        try:
            from . import iptvkodi
            iptvkodi.note_tv_at_start()
            iptvkodi.resume_pvr()            # Kodi coupé pendant une relance de la TV : rallumée
        except Exception as error:
            kodi.log('TV au démarrage : %s' % error, xbmc.LOGWARNING)
        if restarted:
            self._adopt_playback()
            self._publish_again()
        else:
            self._start_up(started)
        self._loop()

    def _sync_if_due(self):
        """Partage entre box : nouveautés des autres box (au repos) et liens appris ici (envoyés
        peu après) ; dans un fil à part, une seule fois à la fois, jamais gênant pour la lecture."""
        if getattr(self, 'syncing', False):
            return
        try:
            from . import sync
            job = sync.due(playing=bool(self.session) or kodi.playing())
        except Exception as error:
            kodi.log('Partage entre box : %s' % error, xbmc.LOGWARNING)
            return
        if not job:
            return
        self.syncing = True

        def work():
            try:
                sync.run_due(job)
            finally:
                self.syncing = False
        worker = threading.Thread(target=work)
        worker.daemon = True
        try:
            worker.start()
        except RuntimeError:               # box à court de mémoire : réessayé au tour suivant
            self.syncing = False

    def _adopt_playback(self):
        """Service relancé pendant une lecture : on reprend son suivi sans la déranger."""
        if trailer.playing() or not self.player.isPlayingVideo():
            return
        self.media_since = self.media_since or time.time()     # le guet de Kodi figé la voit
        try:
            self.playing_file, self.relayed = _playing_address(self.player)
        except RuntimeError:
            self.playing_file = ''
        self.tv_channel = _current_channel() if xbmc.getCondVisibility('PVR.IsPlayingTV') else None
        # Retour et Stop restent immédiats, même si son serveur se tait ensuite.
        self.guard.playing = True
        note = threading.Thread(target=self._note_host, args=(self.playing_file, self.tv_channel))
        note.daemon = True
        note.start()
        raw = kodi.HOME.getProperty(player.PLAYING_PROPERTY)
        with self.lock:
            try:
                self.session = Session(raw) if raw else None
            except ValueError:
                self.session = None
        if self.session:
            kodi.log('Lecture en cours reprise par le service : %s' % self.session.info.get('title', ''))
            _history(self.session)
            if self.session.is_episode:
                self._load_segments(self.session)

    def _publish_again(self):
        """Mise à jour pendant que Kodi tourne : une rangée apparue avec cette version n'est encore
        publiée nulle part. Rien n'est ouvert ; les rangées qui demandent le réseau attendent le calme."""
        from . import extensions, lists
        for job in (player.publish_continue_flag, player.publish_shows, player.publish_new_episodes,
                    lists.publish, extensions.publish_rows, _publish_trakt):
            self._guarded(job)

        def later():
            if not self.monitor.waitForAbort(UPDATE_CALM):
                _publish_rows()
        self._guarded(lambda: _spawn(later))

    def _start_up(self, started):
        """Vrai démarrage de Kodi : écran d'ouverture, profil, accueil préparé."""
        kodi.HOME.clearProperty('raketa.boot.done')
        kodi.HOME.clearProperty('raketa.boot.skip')
        kodi.HOME.clearProperty('raketa.profile.done')
        from . import perf
        try:
            perf.detect_touch()            # téléphone ou tablette : commandes tactiles dès le début
        except Exception as error:
            kodi.log('Écran tactile : %s' % error, xbmc.LOGWARNING)
        try:
            perf.detect_pointer()          # TV LG : rangées pour la Magic Remote
        except Exception as error:
            kodi.log('Magic Remote : %s' % error, xbmc.LOGWARNING)
        try:
            from . import lgtorrent
            lgtorrent.publish()            # TV LG : torrents montrés seulement si Elementum y marche
        except Exception as error:
            kodi.log('Elementum sur TV LG : %s' % type(error).__name__, xbmc.LOGWARNING)
        _boot(T(32938), started, 5)
        kodi.set_activity(T(32938))
        player.publish_continue_flag()
        player.publish_shows()
        player.publish_new_episodes()
        player.clear_next()
        player.clear_loading()
        _boot(T(33163), started, 15)
        try:
            from . import profiles
            profiles.publish()                    # profil actif (accueil Enfants, rangées perso)
            if profiles.asks_at_startup():
                # Encore posé : Kodi a relancé le service (mise à jour) pendant que la question était
                # ouverte. Elle l'est toujours, ou elle est partie avec l'apparence qu'il remplace.
                asked = bool(kodi.HOME.getProperty(profiles.PICKING))
                if asked and not _question_shown() and xbmc.getSkinDir() == 'skin.raketaflow':
                    self._wait_for_skin(SKIN_WAIT)
                kodi.HOME.setProperty(profiles.PICKING, '1')
                if not (asked and _question_shown()):
                    _ask_profile()
                _wait_for_profile(self.monitor)   # l'accueil est préparé pour le profil choisi
        except Exception as error:
            kodi.log('Profils : %s' % error, xbmc.LOGWARNING)
        if self.monitor.abortRequested():
            return          # personne n'a choisi : le service relancé reposera la question (et le code)
        try:
            from . import marks
            marks.publish_revision()       # état de départ : sans lui, la 1re cloche trouvée ne s'affichait pas
        except Exception as error:
            kodi.log('Marques : %s' % type(error).__name__, xbmc.LOGWARNING)
        # L'écran d'ouverture ne montre l'accueil qu'après le choix du profil (voir profiles.publish_ask)
        kodi.HOME.setProperty('raketa.profile.done', '1')
        try:
            from . import extensions, lists
            lists.publish()
            extensions.publish_rows()
            _publish_trakt()
            threading.Thread(target=_publish_rows).start()
        except Exception as error:
            kodi.log('Rangées personnelles : %s' % error, xbmc.LOGWARNING)
        _boot(T(32966), started, 30)
        try:
            from . import recover
            safe = recover.safe_mode()
        except Exception:
            safe = False
        if safe:
            # Kodi vient de replanter deux fois : l'accueil s'ouvre tout de suite, sans tout
            # préparer d'un coup (les rangées se chargent ensuite, une par une).
            kodi.log('Mode prudent : accueil ouvert sans préparation')
        else:
            self._warm_home(started)
        _boot(T(32966), started, 100)
        kodi.HOME.setProperty('raketa.boot.done', '1')
        kodi.set_activity('')
        kodi.log('Démarrage : prêt en %.1f s' % (time.time() - started))

    def _warm_home(self, started):
        """L'accueil s'ouvre avec ses rangées déjà là : préparées pendant l'écran d'ouverture
        (temps limité ; OK sur la télécommande ouvre l'accueil tout de suite)."""
        try:
            from . import perf
            ready, total = perf.boot_warm(
                report=lambda text, pct: _boot(text, started, pct),
                should_stop=lambda: (self.monitor.abortRequested() or xbmc.getCondVisibility(
                    'Window.IsActive(home) | !String.IsEmpty(Window(Home).Property(raketa.boot.skip))')))
            if total:
                kodi.log('Accueil préparé : %d/%d rangées' % (ready, total))
        except Exception as error:
            kodi.log('Préparation de l’accueil : %s' % error, xbmc.LOGWARNING)

    def _loop(self):
        try:
            self._run_loop()
        except Exception as error:         # (la fin ci-dessous se fait quand même : sinon le
            kodi.log('Service arrêté : %r' % error, xbmc.LOGERROR)     # démarrage suivant croit à un plantage)
        finally:
            self._finish()

    def _run_loop(self):
        waited = 0.0
        try:
            from . import ctxmenu        # menu d'une chaîne : un seul bouton favori
            threading.Thread(target=ctxmenu.watch, args=(self.monitor.abortRequested,)).start()
        except Exception as error:
            kodi.log('Menu des chaînes : %s' % error, xbmc.LOGWARNING)
        # Relancé par une mise à jour : Kodi recharge l'apparence et l'accueil. Le travail lourd
        # (analyse TV, ménage, partage, comptes) attend 2 min pour ne pas tout faire en même temps.
        calm = UPDATE_CALM if self.restarted else 0.0
        work_started = False
        next_scan = 90.0 + calm   # analyse TV : vérifiée toutes les heures (Kodi peut tourner des jours)
        try:
            from . import iptvkodi
            tv_resume = iptvkodi.scan_pending()  # analyse coupée (télé éteinte, Quitter) : reprise tôt
        except Exception:
            tv_resume = False
        if tv_resume:
            next_scan = 40.0 + calm
        try:
            from . import recover
            if recover.safe_mode():
                next_scan = max(next_scan, recover.SAFE_FOR)   # Kodi replante : la TV attend
        except Exception:
            pass
        next_trakt = 300.0
        next_debrid = 20.0 + calm
        next_beat = 60.0
        next_keep = 0.0            # copie des réglages, s'ils ont changé
        tv_work = None             # relance de la TV en cours, dans son fil
        tv_after = 0
        next_sync = 25.0 + calm    # partage entre box : regardé toutes les 10 s (petit fichier)
        next_pvr = 45.0 + calm     # extension TV étrangère qui échoue sans fin : vue toutes les 5 min
        try:
            from . import iptvkodi
            iptvkodi.publish_status()          # « Chaînes mises à jour le … » sur la page TV
        except Exception as error:
            kodi.log('État de la TV : %s' % error, xbmc.LOGWARNING)
        language = _republish_on_language('')        # langue au démarrage (titres déjà posés)
        from . import downloads
        while not self.monitor.abortRequested():
            try:
                trailer.cleanup_stale()       # bande-annonce laissée par une recherche coupée net
                trailer.expire_unmuting()     # (barre de volume de Kodi jamais cachée pour de bon)
                trailer.expire_fade()         # (volume jamais laissé baissé)
            except Exception as error:
                kodi.log('Bande-annonce : %s' % error, xbmc.LOGWARNING)
            # (une erreur passagère, « can't start new thread » sur une box à court de mémoire,
            # n'arrête plus le service pour le reste de la session)
            self._guarded(self._watch_freeze)
            self._guarded(downloads.sweep)        # réponse de vStream arrivée après un Retour
            self._guarded(_drop_dead_loading)
            self._guarded(self._watch_skin)
            if kodi.playing():
                tv_after = waited + 45        # Kodi relit l'accueil après une vidéo : la TV n'est pas relancée avec
            if not self.session:
                self._guarded(homerows.advance)   # rangées vides : la touche Bas ne reste pas bloquée
            self._guarded(self.tick)
            self._guarded(self._usual_voice)
            if waited == 6.0:
                kodi.set_activity('')
            if not self.setup_offered and waited >= 15.0 + calm:
                self._guarded(lambda: self._offer_setup(waited))
            if not work_started and waited >= 15.0 + calm:
                work_started = True
                self._guarded(lambda: _spawn(self._housekeeping))
                self._guarded(lambda: _spawn(downloads.Worker(self.monitor).run))    # un à la fois
            if waited >= next_keep:
                next_keep = waited + 10
                self._guarded(_keep_settings)
            if self.kodi_lost and xbmc.getCondVisibility(HOME_FREE):
                self.kodi_lost = False
                self._guarded(_offer_to_close)
            if waited >= next_pvr:
                next_pvr = waited + 300
                self._guarded(lambda: _spawn(_check_foreign_pvr))
            if (waited >= next_scan and not self.session and not kodi.playing()
                    and (tv_resume or xbmc.getGlobalIdleTime() >= 30)):
                next_scan = waited + 3600    # dans son propre fil : le service continue de suivre la lecture
                tv_resume = False
                self._guarded(lambda: _spawn(_maybe_scan_tv))
            if waited >= next_debrid and not self.session and not _DEBRID_BUSY.locked():
                next_debrid = waited + DEBRID_EVERY
                try:
                    from . import debrid
                    # Jeton Real-Debrid d'une heure : entretien suivant juste avant qu'il expire.
                    next_debrid = waited + debrid.next_maintain(DEBRID_EVERY)
                    # Dans son propre fil : sur un réseau lent, ses appels (12 s chacun) ne
                    # bloquent plus le service (lecture suivie, épisode suivant, arrêt de Kodi).
                    upkeep = threading.Thread(target=_debrid_upkeep, name='raketa-debrid')
                    upkeep.daemon = True
                    upkeep.start()
                except Exception as error:
                    kodi.log('Comptes premium : %s' % error, xbmc.LOGWARNING)
            if waited >= 15 and not self.session:
                try:
                    player.flush_continue_bump()   # rangée « Continuer » reportée (télécommande dedans)
                except Exception as error:
                    kodi.log('Continuer : %s' % error, xbmc.LOGWARNING)
                try:
                    from . import newepisodes
                    newepisodes.flush()            # rangée reportée, ou nouveau jour
                    newepisodes.flush_marks()
                except Exception as error:
                    kodi.log('Nouveaux épisodes : %s' % error, xbmc.LOGWARNING)
                try:
                    from . import iptvkodi
                    if waited >= tv_after and (tv_work is None or not tv_work.is_alive()) and iptvkodi.tv_work():
                        tv_work = threading.Thread(target=iptvkodi.tv_upkeep, name='raketa-tv')
                        tv_work.daemon = True
                        tv_work.start()
                except Exception as error:
                    kodi.log('TV : %s' % error, xbmc.LOGWARNING)
                language = _republish_on_language(language)
            if waited >= next_beat:
                next_beat = waited + 60
                try:
                    from . import crashwatch
                    crashwatch.beat()      # ce qui tourne et la mémoire libre, en cas d'arrêt brusque
                except Exception as error:
                    kodi.log('Suivi des arrêts : %s' % error, xbmc.LOGWARNING)
            if waited >= next_trakt:
                next_trakt = waited + 300
                _publish_trakt()           # compte Trakt relié (ou retiré) dans Elementum entre-temps
            if waited >= next_sync:
                next_sync = waited + 10
                self._guarded(self._sync_if_due)
            try:
                if kodi.apply_pending():   # réglages écrits depuis une fenêtre des réglages annulée
                    kodi.log('Réglages remis après une fenêtre des réglages annulée')
            except Exception as error:
                kodi.log('Réglages en attente : %s' % error, xbmc.LOGWARNING)
            if waited >= 10:
                self._guarded(lambda: self._update_waiting() and self._ask_update())
            step = 1.0 if self.session or waited < 15 or self.freeze_watching() else 5.0
            if self.monitor.waitForAbort(step):
                break
            waited += step

    def _offer_setup(self, waited):
        """Assistant du premier lancement, une fois l'écran libre. À l'installation, Kodi pose encore
        ses questions (« Activer cette apparence ? », « Garder ce changement ? ») et n'a qu'une seule
        fenêtre Oui / Non : ouvert par-dessus, l'assistant recevait un « Non » d'office pour toujours."""
        from . import setup
        if kodi.setting_bool('setup_done', False) and (setup.installing() or not setup.unfinished()):
            self.setup_offered = True
            return
        if not _screen_free(waited):
            self.screen_free_at = None
        elif self.screen_free_at is None:
            self.screen_free_at = waited           # libre : vérifié encore une fois au tour suivant
        elif waited - self.screen_free_at >= 5:
            self.setup_offered = True
            setup.first_run_check()

    def _finish(self):
        """Kodi s'arrête, ou relance le service (mise à jour)."""
        self._guarded(_give_kodi_back)     # (d'abord : Kodi ne laisse que quelques secondes)
        kodi.HOME.clearProperty(STEP_READY)
        if self.session:
            self.session.stop.set()        # recherches de l'épisode suivant, suggestions : on arrête
            self._guarded(lambda: self._save(self.session, False))
        self._guarded(self._close_dialogs)
        if getattr(self, 'freeze_watch', None):
            self.freeze_watch.stop()
        try:
            from . import crashwatch
            crashwatch.stop()              # arrêt normal : rien à signaler au prochain démarrage
        except Exception as error:
            kodi.log('Suivi des arrêts : %s' % error, xbmc.LOGWARNING)
        self._guarded(_let_kodi_go)
        self.guard.closed.set()
        self._guarded(self._stop_relay)
        _join_threads(STOP_BUDGET)

    def _stop_relay(self):
        relay.stop(self.relay)

    def _saw_skin(self):
        self.skin_seen, self.skin_beat_at = True, time.time()
        kodi.HOME.setProperty(_recover_seen(), '1')

    def _skin_shown(self, now=None):
        """L'apparence Raketa répond (signe vu il y a peu) : une question peut s'afficher. Sans
        apparence (Kodi l'installe), Kodi n'ouvre aucune fenêtre et la question serait perdue."""
        if xbmc.getSkinDir() != 'skin.raketaflow':
            return True
        return (now or time.time()) - getattr(self, 'skin_beat_at', 0.0) < 2.5 * _skin_check()

    def _wait_for_skin(self, seconds):
        """Attend que l'apparence réponde (ou `seconds` s) : relancé par une mise à jour pendant
        que Kodi installe l'apparence, le service n'ouvre rien sur un écran sans apparence."""
        from . import recover
        kodi.HOME.clearProperty(recover.SKIN_BEAT)        # l'apparence la remet tout de suite
        waited = 0.0
        while waited < seconds:
            if self.monitor.waitForAbort(0.5):
                return False
            waited += 0.5
            if kodi.HOME.getProperty(recover.SKIN_BEAT):
                self._saw_skin()
                if waited > 1:
                    kodi.log('Apparence revenue après %.0f s' % waited)
                return True
        return False

    def _watch_skin(self, now=None):
        """Écran noir : Kodi retire l'apparence pour la mettre à jour et ne la remet qu'à la fin de
        l'installation ; si celle-ci n'aboutit pas, l'écran reste noir et la télécommande ne fait
        plus rien. L'apparence remet raketa.skin.beat dès qu'on l'efface : plus de réponse depuis
        20 s alors qu'on appuie sur la télécommande, rien ne joue et rien ne s'installe -> elle
        est rechargée."""
        from . import recover
        now = now or time.time()
        if now - self.skin_checked < recover.SKIN_CHECK:
            return
        if self.skin_lost and now - self.skin_checked > recover.SKIN_ASLEEP:
            self.skin_lost = now        # la box dormait (ou l'heure vient d'arriver) : ces heures ne comptent pas
        self.skin_checked = now
        try:
            beat = kodi.HOME.getProperty(recover.SKIN_BEAT)
            kodi.HOME.clearProperty(recover.SKIN_BEAT)
            if beat:
                if self.skin_lost:
                    kodi.log('Apparence revenue (absente %d s)' % int(now - self.skin_lost))
                    recover.note_black(0)
                    recover.note_away(False)
                self._saw_skin()
                self.skin_lost = 0.0
                return
            # Apparence d'avant 2.17.2 (sans le minuteur) ou une autre apparence : rien à juger.
            # (Vue avant une relance du service : la propriété de l'accueil le garde, sinon un
            # service relancé pendant que Kodi installe l'apparence ne réparerait jamais rien.)
            seen = self.skin_seen or kodi.HOME.getProperty(recover.SKIN_SEEN) == '1'
            if not seen or xbmc.getSkinDir() != 'skin.raketaflow':
                return
            if not self.skin_lost:
                self.skin_lost = now
                kodi.log('Apparence absente (écran noir) : Kodi l’installe peut-être', xbmc.LOGWARNING)
                return
            idle = xbmc.getGlobalIdleTime()
            if idle > recover.BLACK_IDLE and idle >= now - self.skin_lost:
                # Aucune touche depuis : Kodi est passé derrière une autre application (bouton
                # Accueil) et ne dessine plus. Pas un écran noir ; si Android le ferme, pas un plantage.
                recover.note_away(True)
                return
            recover.note_black(now - self.skin_lost)
            action = recover.skin_rescue(self.skin_lost, now, xbmc.getGlobalIdleTime(), kodi.playing(),
                                         recover.installing_addons(now), self.skin_tried)
            if action == 'reload':
                self.skin_tried = now
                # L'installation de l'apparence a pu échouer en route : Kodi l'a retirée de sa liste.
                # Relue depuis le disque d'abord, sinon ReloadSkin passerait à l'apparence de Kodi.
                kodi.run_and_wait('UpdateLocalAddons')
                present = xbmc.getCondVisibility('System.HasAddon(skin.raketaflow)')
                kodi.log('Écran noir depuis %d s (apparence absente) : apparence rechargée%s'
                         % (int(now - self.skin_lost), '' if present else ' (introuvable : celle de Kodi)'),
                         xbmc.LOGWARNING)
                xbmc.executebuiltin('ReloadSkin()')
                if present:
                    kodi.notify(T(33434), ms=5000)
        except Exception as error:
            kodi.log('Écran noir : %s' % error, xbmc.LOGWARNING)


def _recover_seen():
    from . import recover
    return recover.SKIN_SEEN


def _skin_check():
    from . import recover
    return recover.SKIN_CHECK


PENDING_WATCHED = 15                 # s regardées : le torrent confié à Elementum a vraiment démarré
SKIN_WAIT = 20                       # s : relancé par une mise à jour, attente de l'apparence
UPDATE_CALM = 120                    # s : relancé par une mise à jour, travail lourd décalé d'autant
STOP_BUDGET = 3.0                    # s : fils attendus à l'arrêt
QUIT_LIMIT = 6                       # s laissées à Kodi pour se fermer (Android, TV LG)


def _let_kodi_go(popen=None, wanted=None):
    """Kodi quitté : s'il n'est pas fermé dans QUIT_LIMIT secondes, il est arrêté net.

    À la fermeture, Kodi attend SANS limite la fin de chaque fil des extensions (une requête réseau,
    Elementum qui ferme ses torrents…). Sur Android, l'ancien Kodi reste alors ouvert sans image :
    le rouvrir donne un écran noir jusqu'à « Forcer l'arrêt ». Kodi a déjà enregistré ses réglages
    quand les services s'arrêtent. Le petit programme du système survit à Kodi, pas un fil."""
    if wanted is None:
        wanted = kodi.quitting() and xbmc.getCondVisibility('System.Platform.Android | System.Platform.WebOS')
    if not wanted:
        return False
    import os
    import subprocess
    shell = next((path for path in ('/system/bin/sh', '/bin/sh') if os.path.exists(path)), None)
    if not shell:
        return False
    pid = os.getpid()
    (popen or subprocess.Popen)([shell, '-c', 'sleep %d; kill -9 %d' % (QUIT_LIMIT, pid)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True)
    return True


def _where(frame):
    """Où en est un fil : les deux derniers endroits de Raketa Flow, et l'appel en cours."""
    places = []
    while frame is not None and len(places) < 3:
        name = os.path.basename(frame.f_code.co_filename)
        if not places or 'raketa' in frame.f_code.co_filename:
            places.append('%s:%d' % (name, frame.f_lineno))
        frame = frame.f_back
    return ' < '.join(places) or '?'


def _join_threads(budget, threads=None, clock=time.time):
    """Kodi attend la fin de chaque fil de l'extension avant de la fermer (arrêt ou mise à jour),
    sans limite de temps. Les fils sont attendus `budget` s en tout ; ceux qui tournent encore sont
    notés dans le journal (pour trouver ce qui retarde l'arrêt de Kodi)."""
    current = threading.current_thread()
    if threads is None:
        threads = [thread for thread in threading.enumerate()
                   if thread is not current and thread is not threading.main_thread()
                   and not isinstance(thread, threading._DummyThread)]
    end = clock() + budget
    for thread in threads:
        left = end - clock()
        if left <= 0:
            break
        thread.join(left)
    frames = sys._current_frames()
    late = ['%s : %s' % (thread.name, _where(frames.get(thread.ident))) for thread in threads if thread.is_alive()]
    if late:
        kodi.log('Arrêt : fils encore actifs (%s)' % ', '.join(late), xbmc.LOGWARNING)
    return late


def _playing_address(video):
    """(adresse lue par Kodi, ou celle de l'hébergeur derrière le relais ; elle passe par le relais ?).
    RuntimeError : rien ne joue."""
    played = video.getPlayingFile()
    address = relay.original(played)
    return address, '/raketa/' in played and address != played      # (liste prêtée : la vidéo vient de l'hébergeur)


def _spawn(work):
    worker = threading.Thread(target=work)
    worker.daemon = True
    worker.start()


_TV_LOCK = threading.Lock()          # échecs des chaînes comptés depuis plusieurs fils
_DEBRID_BUSY = threading.Lock()      # un seul entretien des comptes premium à la fois


def _debrid_upkeep():
    """Jeton Real-Debrid, comptes transmis à vStream, hébergeurs (dans son propre fil)."""
    if not _DEBRID_BUSY.acquire(False):
        return
    try:
        from . import debrid
        debrid.maintain()
    except Exception as error:
        kodi.log('Comptes premium : %s' % error, xbmc.LOGWARNING)
    finally:
        _DEBRID_BUSY.release()
OPEN_CHECK_AFTER = 7                 # s sans image : la box teste elle-même le flux de la chaîne
INTERNET_CHECK = 'https://raw.githubusercontent.com/vagnondily/raptd/main/addons.xml.md5'


def _internet_ok(timeout=6):
    """Internet répond-il (petit fichier de GitHub) ? Distingue une chaîne morte d'une box hors ligne."""
    try:
        from . import iptv
        iptv.fetch(INTERNET_CHECK, timeout, max_bytes=256)
        return True
    except Exception:
        return False


STEP_READY = 'raketa.step'      # le service répond aux boutons « −10 s » / « +10 s » du lecteur
TOLD_FOR = 10                   # s : le message de Raketa Flow (router.TV_TOLD) vaut pour cet échec-là


def _already_told(now=None):
    """Raketa Flow vient de répondre à Kodi qu'une chaîne « direct YouTube » n'émet pas, et l'a dit à
    l'écran : pas de second message, et trois chaînes hors antenne ne relancent pas la TV."""
    told = kodi.HOME.getProperty('raketa.tv.told')
    if not told:
        return False
    kodi.HOME.clearProperty('raketa.tv.told')        # vaut pour un seul échec
    try:
        return abs((now or time.time()) - float(told)) < TOLD_FOR
    except ValueError:
        return False


def _channel_name(channel):
    """Nom d'une chaîne, qu'on ait son numéro pour Kodi (lecture) ou déjà son nom (page TV)."""
    if isinstance(channel, int):
        try:
            details = (kodi.jsonrpc('PVR.GetChannelDetails', {'channelid': channel, 'properties': ['channel']})
                       or {}).get('channeldetails') or {}
            return details.get('channel') or details.get('label') or str(channel)
        except Exception:
            return str(channel)
    return channel


def _focused_channel():
    """Chaîne sélectionnée sur la page TV ou dans le Guide (son nom), ou None."""
    if not xbmc.getCondVisibility('Window.IsActive(TVChannels) | Window.IsActive(TVGuide) | '
                                  'Window.IsActive(TVSearch)'):
        return None
    return (kodi.label('ListItem.ChannelName') or kodi.label('ListItem.Label') or None)


def _current_channel():
    """Chaîne TV en cours de lecture (son numéro pour Kodi), ou None."""
    players = kodi.jsonrpc('Player.GetActivePlayers') or []
    video = next((p.get('playerid') for p in players if p.get('type') == 'video'), None)
    if video is None:
        return None
    item = (kodi.jsonrpc('Player.GetItem', {'playerid': video, 'properties': []}) or {}).get('item') or {}
    return item.get('id') if item.get('type') == 'channel' else None


def _refresh_new_episodes(stop):
    """Relit les séries suivies. Une erreur (stockage plein…) attend 10 min : relancée toutes les 15 s,
    elle empêchait aussi tout l'entretien d'après (guide TV, rangées, liens préparés)."""
    from . import newepisodes
    try:
        return newepisodes.refresh(stop)
    except Exception as error:
        kodi.log('Nouveaux épisodes : %s' % type(error).__name__, xbmc.LOGWARNING)
        return 600


def _publish_trakt():
    """« Ma liste » (Elementum + Trakt) n'apparaît que si Elementum est relié à un compte Trakt :
    sinon chaque rangée ouvrirait la fenêtre d'autorisation d'Elementum."""
    linked = False
    try:
        if xbmc.getCondVisibility('System.AddonIsEnabled(plugin.video.elementum)'):
            import xbmcaddon       # (éteint : Kodi refuse de l'ouvrir et l'écrit en erreur dans son journal)
            linked = bool(xbmcaddon.Addon('plugin.video.elementum').getSetting('trakt_token'))
        else:                               # installé mais éteint (Elementum à la demande)
            import xbmcvfs
            if os.path.isdir(xbmcvfs.translatePath('special://home/addons/plugin.video.elementum')):
                linked = _elementum_trakt_in_file()
    except Exception as error:
        # Elementum endormi (à la demande, petite box) : Kodi refuse de lire ses réglages ; on lit
        # son fichier, sinon « Ma liste » disparaîtrait à chaque fois qu'il dort.
        linked = _elementum_trakt_in_file()
        kodi.log('Trakt (Elementum) : %s, fichier : %s' % (error, linked), xbmc.LOGDEBUG)
    if linked:
        # TV LG : la tuile « Ma liste » passe par Elementum ; pas tant qu'il n'est pas vérifié sur la TV.
        try:
            from . import lgtorrent
            linked = lgtorrent.torrents_ok()
        except Exception:
            linked = False
    if linked:
        kodi.HOME.setProperty('raketa.trakt.elementum', '1')
    else:
        kodi.HOME.clearProperty('raketa.trakt.elementum')


def _elementum_trakt_in_file():
    import re
    import xbmcvfs
    path = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.elementum/settings.xml')
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            found = re.search(r'<setting id="trakt_token"[^>]*>([^<]+)</setting>', handle.read())
    except (IOError, OSError):
        return False
    return bool(found and found.group(1).strip())


def _drop_dead_loading(now=None):
    """L'écran de chargement couvre tout : si son lancement a été tué (Kodi, mémoire), on le retire."""
    home = kodi.HOME
    if not home.getProperty('raketa.loading.title'):
        return False
    raw = home.getProperty(player.LOADING_BEAT)
    if not raw:                              # affiché par le clic : l'extension démarre
        player.loading_beat()
        return False
    try:
        beat = float(raw)
    except ValueError:
        beat = 0.0
    if (now or time.time()) - beat < LOADING_SILENT:
        return False
    kodi.log('Écran de chargement sans signe de vie : retiré', xbmc.LOGWARNING)
    home.clearProperty(player.CLICK)
    player.release_click()
    player.clear_loading()
    return True


def _is_clip(session):
    """Un petit clip joue à la place du titre (« fichier supprimé », extrait) : très loin de la durée annoncée,
    moins de 5 min, et l'utilisateur n'a pas choisi « Garder cette vidéo ». (Un épisode court mais vrai, ou un
    épisode spécial, compte comme les autres.)"""
    from . import sources
    info = session.info
    if getattr(session, 'kept', False) or not session.total or session.total > player.CLIP_MAX \
            or (info.get('kind') == 'episode' and str(info.get('season')) == '0'):
        return False
    return sources.duration_verdict(session.total, info.get('runtime'), info.get('kind')) == 'very_short'


def _short_for_resume(session):
    """La vidéo finit avant l'endroit où ce titre devait reprendre : première moitié du film, autre vidéo. Ni
    « vue », ni nouvelle position. (Le lancement l'écarte d'habitude lui-même : player._ends_before.)"""
    return bool(session.total) and session.total < (session.info.get('resume_at') or 0)


def half_way(session):
    """La moitié de la vidéo est passée (moment de préparer les liens de la suite)."""
    return bool(session.total) and session.position >= session.total * PREPARE_AT


def _queue_waiting():
    try:
        from . import lists
        return bool(lists.lists().head())
    except Exception:
        return False


def _republish_on_language(seen, current=None):
    """Langue de Kodi changée en cours de route : les titres que le service a posés sur l'accueil
    (profil, listes, extensions, téléchargements, « Parce que tu as regardé… ») sont réécrits dans
    la nouvelle langue, sans attendre un redémarrage. Renvoie la langue à retenir."""
    if current is None:
        current = xbmc.getLanguage(xbmc.ISO_639_1)
    if not current or current == seen:
        return seen
    if seen:
        kodi.log('Langue de Kodi : %s → %s, titres de l’accueil réécrits' % (seen, current))
        for name in ('profiles', 'lists', 'extensions', 'downloads', 'taste', 'providers'):
            try:
                module = importlib.import_module('.' + name, __package__)
                (module.publish_rows if name == 'extensions' else module.publish)()
            except Exception as error:
                kodi.log('Langue (%s) : %s' % (name, error), xbmc.LOGWARNING)
        _guard_titles(player.publish_shows)
        player.publish_new_episodes()
        _publish_trakt()
        worker = threading.Thread(target=_publish_rows)
        worker.daemon = True
        worker.start()
    return current


def _guard_titles(job):
    try:
        job()
    except Exception as error:
        kodi.log('Titres des rangées : %s' % error, xbmc.LOGWARNING)


def _publish_rows():
    """Rangées « Parce que tu as regardé X » et « La saga X » (la saga demande TMDB : en fond)."""
    try:
        from . import discover, recommend
        recommend.publish_because()
        discover.publish_saga(recommend.because_source())
    except Exception as error:
        kodi.log('Rangées de l’accueil : %s' % error, xbmc.LOGWARNING)
    try:
        from . import taste
        taste.publish()                 # « Pour toi » : goûts recalculés avec le titre qui vient d'être vu
    except Exception as error:
        kodi.log('Pour toi : %s' % error, xbmc.LOGWARNING)


def _profile_folder():
    import xbmcvfs
    return xbmcvfs.translatePath('special://profile/')


def _repair_settings():
    """Avant que rien ne lise un réglage : fichiers abîmés par une coupure de courant ou une box pleine."""
    from . import keepset
    for path, copy in keepset.pairs(kodi.PROFILE):
        try:
            done = keepset.repair(path, copy)
            if not done:
                continue
            addon = os.path.basename(os.path.dirname(path))
            kodi.log('Réglages illisibles (coupés en pleine écriture), %s : %s' % (
                addon, 'copie remise' if done == 'restored' else 'pas de copie, repartis de zéro'), xbmc.LOGWARNING)
            if addon == kodi.ADDON_ID:
                kodi.reload_settings()
            from . import problems
            text = T(33567) if done == 'restored' else T(33568)
            problems.note_fix(text if addon == kodi.ADDON_ID else '%s : %s' % (addon, text))
        except Exception as error:
            kodi.log('Réglages, réparation : %s' % error, xbmc.LOGWARNING)


def _keep_settings():
    from . import keepset
    for path, copy in keepset.pairs(kodi.PROFILE):
        keepset.keep(path, copy)
    keepset.keep_kodi(kodi.PROFILE, _profile_folder())


def _give_kodi_back():
    """Kodi s'arrête, ses réglages sont enregistrés : s'il était reparti de zéro, les siens d'avant passent après."""
    from . import keepset
    if keepset.finish(kodi.PROFILE, _profile_folder()):
        kodi.log('Réglages de Kodi remis comme avant, pour son prochain démarrage')


def _kodi_was_reset():
    """Kodi n'a pas pu lire ses propres réglages (courant coupé pendant qu'il les écrivait) : il démarre en anglais,
    sans l'apparence Raketa Flow. Tout est gardé, mais il ne relit ses réglages qu'au démarrage. True : il se ferme."""
    from . import keepset, problems
    skin, head = xbmc.getSkinDir(), ''
    # (kodi.old.log : Kodi relancé une fois avant que ce service ait pu voir la perte)
    for old in (False, True) if skin != 'skin.raketaflow' else ():
        try:
            with open(problems.kodi_log_path(old), encoding='utf-8', errors='replace') as handle:
                head += handle.read(200000) + '\n'
        except OSError:
            pass
    if not keepset.kodi_reset(kodi.PROFILE, _profile_folder(), head, skin):
        return False
    kodi.log('Réglages de Kodi perdus (coupés en pleine écriture) : copie gardée, fermeture proposée', xbmc.LOGWARNING)
    problems.note_fix(T(33569))
    return True


HOME_FREE = 'Window.IsVisible(home) + !System.HasActiveModalDialog + !Player.HasMedia'


def _offer_to_close():
    """(Kodi est reparti en anglais : la question se lit dans la langue qu'il avait.) True : Kodi se ferme."""
    import xbmcgui
    from . import keepset
    text = kodi.text_in('fr') if keepset.was_french(kodi.PROFILE) else T
    if not xbmcgui.Dialog().yesno(kodi.NAME, text(33570), nolabel=text(32985), yeslabel=text(33571),
                                  defaultbutton=getattr(xbmcgui, 'DLG_YESNO_YES_BTN', 11)):
        return False
    xbmc.executebuiltin('Quit')
    return True


def run():
    _repair_settings()
    closing = lost = False
    try:
        lost = _kodi_was_reset()
        monitor = kodi.monitor()
        for _ in range(40 if lost else 0):           # (Kodi ouvre son accueil : sans lui, la question serait perdue)
            if xbmc.getCondVisibility(HOME_FREE):
                lost, closing = False, _offer_to_close() and monitor.waitForAbort(30)
                break
            if monitor.waitForAbort(0.5):
                closing = True
                break
    except Exception as error:
        kodi.log('Réglages de Kodi : %s' % error, xbmc.LOGWARNING)
    if not closing:
        service = Service()
        service.kodi_lost = lost                     # (une vidéo joue déjà : demandé après)
        service.run()
    try:
        _give_kodi_back()
    except Exception as error:
        kodi.log('Réglages de Kodi : %s' % error, xbmc.LOGWARNING)


def _boot(text, started, pct=None):
    """Étape affichée sous la barre de l'écran d'ouverture (avec son pourcentage), et notée dans
    le journal."""
    kodi.HOME.setProperty('raketa.boot', text)
    if pct is not None:
        kodi.HOME.setProperty('raketa.boot.pct', str(max(0, min(100, int(pct)))))
    kodi.log('Démarrage (%.1f s) : %s' % (time.time() - started, text))


def _wait_for_profile(monitor, limit=300):
    """« Qui regarde ? » est ouvert : on attend le choix (au plus 5 min) avant de préparer l'accueil."""
    from . import profiles
    begin = time.monotonic()                # (l'heure d'une box saute souvent au démarrage)
    seen, lost = False, time.monotonic()
    while (kodi.HOME.getProperty(profiles.PICKING) and not monitor.abortRequested()
           and time.monotonic() - begin < limit):
        monitor.waitForAbort(0.3)
        if _question_shown():
            seen, lost = True, time.monotonic()
        elif (time.monotonic() - lost >= (QUESTION_GONE if seen else QUESTION_LATE) and _skin_answers(monitor)
                and kodi.HOME.getProperty(profiles.PICKING) and not _question_shown()):
            # Kodi a remplacé l'apparence : la question a disparu avec l'ancienne, sans réponse.
            kodi.log('« Qui regarde ? » disparue avec l’apparence : posée de nouveau')
            _ask_profile()
            seen, lost = False, time.monotonic()
    if not monitor.abortRequested():        # (relancé : le service suivant sait qu'elle était ouverte)
        kodi.HOME.clearProperty(profiles.PICKING)


QUESTION_GONE = 8                    # s : « Qui regarde ? » vue puis disparue (code et choix compris)
QUESTION_LATE = 60                   # s : jamais vue (une petite box met longtemps à l'ouvrir)


def _ask_profile():
    xbmc.executebuiltin('RunPlugin(plugin://plugin.video.raketaflow/?a=profiles&startup=1)')


def _skin_answers(monitor, tries=10):
    """L'apparence Raketa est là maintenant (sans elle, Kodi n'ouvre aucune fenêtre)."""
    from . import recover
    kodi.HOME.clearProperty(recover.SKIN_BEAT)        # elle la remet tout de suite
    for _ in range(tries):
        if monitor.waitForAbort(0.3):
            return False
        if kodi.HOME.getProperty(recover.SKIN_BEAT):
            return True
    return False


def _question_shown():
    """« Qui regarde ? » (ou le code, « Gérer »… ouverts depuis elle) est à l'écran."""
    return bool(xbmc.getCondVisibility('Window.IsVisible(raketa-profiles.xml) | System.HasActiveModalDialog'))


def _screen_free(waited):
    """Rien d'ouvert ni d'installé par Kodi, et l'apparence arrivée (90 s au plus : extension seule)."""
    if xbmc.getSkinDir() != 'skin.raketaflow' and waited < 90:
        return False
    if kodi.playing() or xbmc.getCondVisibility(
            'System.HasActiveModalDialog | Window.IsActive(yesnodialog) | Window.IsActive(progressdialog)'):
        return False
    from . import partners
    # (au-delà de 5 min, une barre d'arrière-plan qui reste affichée ne retient plus l'assistant)
    return not partners._kodi_busy(own_progress=waited > 300)


def _bring_to_front(ours, wait=20.0, cond=None, run=None, sleep=time.sleep):
    """Une vraie lecture qui démarre derrière l'accueil passe en plein écran.

    Kodi retient « démarrer en fenêtre » quand une lecture demandée ainsi (la bande-annonce de
    l'écran de recherche) n'a jamais démarré : YouTube en échec, recherche coupée. La lecture
    suivante (un lien partagé par une autre box, une chaîne TV…) part alors derrière l'accueil : le
    son et « Reprise à 2:30 », mais pas l'image (vu sur une Mi Box 2 en 2.14.5, reproduit dans
    Kodi 21). ours : lecture Raketa Flow, toujours voulue en plein écran.

    Kodi refuse d'ouvrir le plein écran tant qu'une fenêtre comme la recherche des liens est
    ouverte : on attend qu'elle se ferme (wait secondes au plus), puis une seule fois, pour ne
    jamais forcer quelqu'un qui revient exprès à l'accueil. True si la lecture a été ramenée."""
    cond = cond or xbmc.getCondVisibility
    run = run or xbmc.executebuiltin
    leaked = kodi.HOME.getProperty(trailer.WINDOWED)
    if leaked:
        kodi.HOME.clearProperty(trailer.WINDOWED)
    if not (ours or leaked):
        return False
    deadline = time.time() + wait
    while time.time() < deadline:
        if (not cond('Player.HasVideo') or cond('Window.IsActive(fullscreenvideo)')
                or trailer.on_screen()):
            return False
        if not cond('System.HasActiveModalDialog'):
            run('ActivateWindow(fullscreenvideo)')
            kodi.log('Lecture partie derrière l\'accueil : ramenée en plein écran')
            return True
        sleep(0.25)
    return False


def _check_foreign_pvr():
    """Extension TV étrangère (pvr.dvbviewer…) qui ne trouve pas son serveur : désactivée. Le même
    regard sur le journal de Kodi repère Elementum qui ne peut pas lancer son programme (Android 10+)."""
    lines = None
    try:
        from . import problems
        lines = problems.read_tail(problems.kodi_log_path(), 256 * 1024)
        problems.check_foreign_pvr(lines)
    except Exception as error:
        kodi.log('Extensions TV : %s' % error, xbmc.LOGWARNING)
    try:
        from . import setup
        setup.elementum_library_if_needed(lines)
    except Exception as error:
        kodi.log('Elementum, mode bibliothèque : %s' % error, xbmc.LOGWARNING)


def _maybe_scan_tv():
    """Toutes les heures quand rien ne joue. Analyse des chaînes (tests sur la box) si la dernière
    date de plus d'un jour (ou d'une semaine), en arrière-plan, en pause pendant une vidéo ; la TV ne
    redémarre que si la liste des chaînes a changé. Sinon, ou si l'analyse automatique est sur
    « Jamais », la liste de GitHub est reprise dès qu'elle change (aucun test, quelques secondes)."""
    from . import iptvkodi
    if kodi.playing():
        return
    if iptvkodi.scan_pending():
        # Coupée avant la fin (télé éteinte, box en veille, Kodi fermé) : elle reprend là où elle en était.
        kodi.log('Analyse TV : reprise de l’analyse interrompue')
        try:
            iptvkodi.iptv_scan(background=True)
        except Exception as error:
            kodi.log('Analyse TV reprise : %s' % error, xbmc.LOGWARNING)
            kodi.set_activity('')
        return
    if not iptvkodi.configured_sources():
        if not iptvkodi.tv_in_use():
            iptvkodi.forget_lists()
        return
    # Tri, pays en premier, qualité… changés : la liste est refaite sans test, dès maintenant.
    rebuild = iptvkodi.settings_changed()[0]
    max_age = SCAN_AGES[min(2, max(0, kodi.setting_int('iptv_auto', 1)))]
    if max_age and not iptvkodi.failed_lately():
        age = iptvkodi.last_scan_age()
        changed = iptvkodi.sources_changed()
        outdated = iptvkodi.scan_outdated()      # Raketa Flow mis à jour avec de nouvelles règles TV
        if age is None or age > max_age or changed or outdated or (rebuild and iptvkodi.rebuild_needs_scan()):
            kodi.log('Analyse TV automatique%s' % (' (listes changées)' if changed else
                                                     ' (nouvelle version de Raketa Flow)' if outdated else ''))
            try:
                iptvkodi.iptv_scan(background=True)
            except Exception as error:
                kodi.log('Analyse TV automatique : %s' % error, xbmc.LOGWARNING)
                kodi.set_activity('')
            return
    # La liste Raketa Flow de GitHub est reprise dès qu'elle est publiée, sans rien retester. Avant
    # la 2.16.2, « Jamais » coupait aussi cette reprise : la TV restait sur une vieille liste.
    if not kodi.setting_bool('iptv_github_sync', True) and not rebuild:
        return
    try:
        iptvkodi.quick_update(force=rebuild, should_stop=lambda: kodi.playing() or kodi.monitor().abortRequested())
    except Exception as error:
        kodi.log('Mise à jour rapide des chaînes : %s' % error, xbmc.LOGWARNING)
