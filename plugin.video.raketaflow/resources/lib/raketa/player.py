# -*- coding: utf-8 -*-
"""Lecture en un clic : choisit la meilleure source, essaie la suivante en cas d'échec, reprend.

Les sources d'un titre sont gardées en cache (et préparées à l'avance pour l'épisode
suivant par le service) : un clic sur « Épisode suivant » démarre presque tout de suite.
"""
import functools
import json
import os
import re
import threading
import time

try:
    from urllib.parse import parse_qsl, urlencode, urlsplit
except ImportError:  # pragma: no cover
    from urlparse import parse_qsl, urlsplit

import xbmc
import xbmcgui
import xbmcplugin
import xbmcaddon

from . import catalog, details, hoststats, kodi, later, linkpref, sources, store, textmatch, vstream
from .kodi import T

# Une rangée de l'accueil n'en a pas besoin : chargés au premier usage (ou d'un coup quand une lecture commence).
LATE = ('crawler', 'debrid', 'letgo', 'linkcheck', 'netspeed', 'nextup', 'relay', 'sync', 'torrents', 'trailer', 'voices')
crawler, debrid, letgo, linkcheck, netspeed, nextup, relay, sync, torrents, trailer, voices = later.modules(*LATE)

PLAYING_PROPERTY = 'raketa.playing'
NEXT_PREFIX = 'raketa.next.'
NEXT_KEYS = ('url', 'name', 'label', 'thumb', 'fanart', 'plot', 'state', 'queue', 'via', 'after')
NEXT_PROGRESS = ('pct', 'step', 'beat')      # avancement de la préparation faite par le service
LOADING_KEYS = ('title', 'sub', 'fanart', 'poster', 'logo', 'meta', 'plot', 'criteria', 'status', 'pct', 'num', 'step',
                'torrent', 'simple',
                'net', 'nethint', 'netwarn', 'netbars', 'netdown', 'netup')     # net* : netspeed.KEYS
LOADING_BEAT = 'raketa.loading.beat'        # signe de vie du lancement (le service retire l'écran sans lui)
LOADING_LAUNCH = 'raketa.loading.launch'    # lancement à qui appartient l'écran de chargement
LOADING_CANCEL = 'raketa.loading.cancel'    # Retour pressé sur l'écran de chargement (posé par l'apparence)
OWN_SKIN = 'skin.raketaflow'
SEARCH_SHARE = 75      # la recherche des sites remplit les 3/4 de la barre, les essais de liens le reste
SOURCES_MAX_AGE = 3 * 3600
CHECK_TOP = 8           # sources vérifiées avant lecture
ELEMENTUM_ID = 'plugin.video.elementum'
TORRENT_TIMEOUT = 300   # mise en mémoire d'un torrent par Elementum
TORRENT_TRIES = 3       # torrents essayés l'un après l'autre s'ils ne démarrent pas
ELEMENTUM_PENDING = 'raketa.elementum.pending'
PENDING_MAX_AGE = 900   # titre confié à Elementum : reconnu s'il démarre dans les 15 minutes
BAD_MAX_AGE = 60 * 24 * 3600   # source signalée « mauvaise » : écartée 60 jours pour ce titre
SOURCE_LABEL = 'raketa.source.label'   # source qui joue, affichée dans les commandes du lecteur
SOURCE_CHECK = 'raketa.source.check'   # « ✓ durée vérifiée » ou « ! durée bien plus courte »
CLIP_MAX = 5 * 60       # s : une vidéo plus courte que ça à la place du titre est un clip (« fichier supprimé »…)


def prefs_from_settings(voice=''):
    """voice : langue du son choisie à la main pour cette série (voices.py) ; elle passe avant la langue
    d'office : version française, ou au contraire tout ce qui a la version d'origine."""
    prefs = sources.Prefs(
        lang_order=kodi.setting_int('lang_order', 1),
        min_quality=kodi.setting_int('min_quality', 2),
        max_quality=kodi.setting_int('max_quality', 0),
        allow_lower=kodi.setting_bool('allow_lower', True),
        block_cam=kodi.setting_bool('block_cam', True),
        quality_first=kodi.setting_int('priority', 0) == 1,
        prefer_hosts=kodi.setting('prefer_hosts'),
        avoid_hosts=kodi.setting('avoid_hosts'),
        debrid_names=debrid.supported_names(),
        debrid_first=kodi.setting_bool('debrid_first', True),
        prefer_hdr=kodi.setting_bool('prefer_hdr', False),
        prefer_surround=kodi.setting_bool('prefer_surround', False),
    )
    prefs.host_stats = hoststats.load()        # hébergeurs souvent morts sur cette box : après les autres
    prefs.voice = voice
    if voice == 'fre' and prefs.langs[0] not in linkpref.FRENCH:
        prefs.langs, prefs.french_first = ('vf', 'multi', 'vostfr', 'vo'), True
    elif voice and voice != 'fre':
        prefs.langs, prefs.french_first = tuple(l for l in prefs.langs if l != 'vf') + ('vf',), False
    return prefs


def resume_store():
    return store.ResumeStore(kodi.user_path('resume.json'))


def intro_memory():
    return store.IntroMemory(kodi.profile_path('intro.json'))


def source_cache():
    return store.Cache(os.path.dirname(kodi.profile_path('sources', 'index')))


def source_id(cand):
    """Identité stable d'une source : le torrent (empreinte, sinon aimant) ou le lien vStream."""
    cand = cand or {}
    if cand.get('hash') or cand.get('uri'):
        return 't:' + (cand.get('hash') or cand.get('uri'))
    return cand.get('path') or ''


def _local_bad(key, cache=None):
    if not key:
        return set()
    entry = (cache or source_cache()).get('bad|' + key, BAD_MAX_AGE) or {}
    return set(entry.get('ids') or [])


def bad_sources(key, cache=None):
    """Sources écartées pour ce titre : sur cette box et sur les autres box reliées."""
    ids = _local_bad(key, cache)
    if key and cache is None:
        try:
            ids |= sync.shared_bad(key)
        except Exception as error:
            kodi.log('Partage : %s' % error, xbmc.LOGWARNING)
    return ids


def mark_bad(key, ident, cache=None):
    """« Mauvaise source » : plus jamais choisie pour ce titre (60 jours), ni sur les autres box."""
    if not key or not ident:
        return
    cache_given = cache is not None
    cache = cache or source_cache()
    ids = _local_bad(key, cache)
    ids.add(ident)
    cache.put('bad|' + key, {'ids': sorted(ids)[-80:]})
    if not cache_given:
        sync.note_bad(key, ident)


PREF_PREFIX = 'pref|'


def show_pref(work_info):
    """Genre du lien qui a joué l'épisode précédent de cette série (site, langue, équipe du torrent), et
    langue du son choisie à la main pour elle ou pour ce titre (« voice »)."""
    show, pref = (work_info or {}).get('show_key'), {}
    if show:
        try:
            pref = dict(source_cache().get(PREF_PREFIX + show, linkpref.PREF_MAX_AGE) or {})
        except Exception:
            pref = {}
    voice = voices.choice(work_info).get('lang')
    if voice:
        pref['voice'] = voice
    return pref


def note_pref(work_info, cand, torrent=False):
    """Un épisode a joué : son genre de lien passe devant pour les suivants de la série."""
    show = (work_info or {}).get('show_key')
    if not show or (work_info or {}).get('kind') != 'episode':
        return
    pref = linkpref.from_source(cand, torrent)
    before = show_pref(work_info)
    if pref and (work_info.get('chosen') or (before.get('chosen') and before.get('lang') == pref.get('lang'))):
        pref['chosen'] = True              # langue choisie à la main : gardée pour les épisodes suivants
    if pref:
        source_cache().put(PREF_PREFIX + show, pref)


def _show_key_of_work(work):
    if getattr(work, 'episode', None) in (None, '') and getattr(work, 'season', None) in (None, ''):
        return ''
    return store.work_key('movie', work.title, None, work.tmdb)


def without_bad(cands, key, cache=None):
    bad = bad_sources(key, cache)
    return [c for c in cands if source_id(c) not in bad] if bad else list(cands)


def torrent_cache_key(key):
    return (key or '') + '|torrents'


def publish_continue_flag(has_entries=None):
    """Indique au skin s'il faut afficher « Continuer à regarder » et force le rechargement de la rangée."""
    if has_entries is None:
        has_entries = bool(resume_store().in_progress(limit=1))
    kodi.HOME.setProperty('raketa.has_continue', 'true' if has_entries else 'false')
    if xbmc.getSkinDir() == 'skin.raketaflow':
        # Réglage du skin : connu dès le démarrage suivant, l'accueil s'affiche sans décalage.
        flag = xbmc.getCondVisibility('Skin.HasSetting(raketa_has_continue)')
        if flag != bool(has_entries):
            xbmc.executebuiltin('Skin.SetBool(raketa_has_continue,%s)' % ('true' if has_entries else 'false'))


# Rangées « Mes séries en cours » : (nom publié au skin, animés seulement / sans eux / toutes).
SHOW_ROWS = (('shows', None), ('showstv', False), ('showsanime', True))


def publish_shows():
    """Accueil, Séries et Animés : « Mes séries en cours », où un clic ouvre la page de la série. Son
    adresse ne change que si la rangée change (elle ne se recharge pas pour rien)."""
    import zlib
    from . import catalog
    store_ = resume_store()
    for name, anime in SHOW_ROWS:
        entries = store_.shows(anime)
        label = path = ''
        if entries:
            seen = [(e.get('tmdb'), e.get('season'), e.get('episode'), bool(e.get('watched'))) for e in entries]
            label = T(33486 if anime else 32357)
            path = catalog.plugin_url(a='shows', f=name, w=1, v='%x' % (zlib.crc32(repr(seen).encode('utf-8'))
                                                                      & 0xffffffff))
        for part, value in (('label', label), ('path', path)):
            prop = 'raketa.%s.%s' % (name, part)
            if kodi.HOME.getProperty(prop) != value:
                kodi.HOME.setProperty(prop, value)


def publish_new_episodes():
    """Rangée « Nouveaux épisodes » recalculée (sans réseau) : épisode vu, retiré, autre profil…"""
    try:
        from . import newepisodes
        newepisodes.publish()
    except Exception as error:          # jamais bloquant pour « Continuer »
        kodi.log('Nouveaux épisodes : %s' % error, xbmc.LOGWARNING)


CONTINUE_PENDING = 'raketa.rev.pending'


def bump_continue_row(defer_if_browsing=False):
    """Recharge la rangée « Continuer ». Travail de fond (defer_if_browsing) : jamais pendant que la
    télécommande est dans une rangée, qui repartirait au début ; le service le refait plus tard."""
    if defer_if_browsing and kodi.browsing_rows():
        kodi.HOME.setProperty(CONTINUE_PENDING, '1')
        return False
    kodi.HOME.clearProperty(CONTINUE_PENDING)
    publish_continue_flag()
    kodi.HOME.setProperty('raketa.rev', str(int(time.time())))
    try:
        publish_shows()
    except Exception as error:          # jamais bloquant pour « Continuer »
        kodi.log('Séries en cours : %s' % error, xbmc.LOGWARNING)
    publish_new_episodes()                # (avant les marques : la pastille en fait partie)
    try:
        from . import marks
        marks.publish_revision()          # « Vu », avancement… sur les affiches des autres rangées
    except Exception as error:          # jamais bloquant pour « Continuer »
        kodi.log('Marques des affiches : %s' % error)
    return True


def flush_continue_bump():
    """Service : la rangée « Continuer » reportée est rechargée une fois la télécommande sortie."""
    if kodi.HOME.getProperty(CONTINUE_PENDING):
        return bump_continue_row(defer_if_browsing=True)
    return False


# --- Propriétés lues par le skin --------------------------------------------------------

def set_next(next_info, state):
    """Bouton « Épisode suivant » du lecteur : 'searching', 'ready' ou 'none' (grisé)."""
    if not next_info:
        clear_next()
        return
    for key in NEXT_KEYS:
        value = state if key == 'state' else next_info.get(key, '')
        kodi.HOME.setProperty(NEXT_PREFIX + key, str(value or ''))


def clear_next():
    for key in NEXT_KEYS + NEXT_PROGRESS:
        kodi.HOME.clearProperty(NEXT_PREFIX + key)


def _service_progress(text, pct):
    """Avancement de la préparation de la suite par le service (repris par la petite jauge)."""
    kodi.HOME.setProperty(NEXT_PREFIX + 'pct', str(max(0, min(100, int(pct)))))
    kodi.HOME.setProperty(NEXT_PREFIX + 'step', text or '')
    kodi.HOME.setProperty(NEXT_PREFIX + 'beat', str(time.time()))


def set_loading(work_info, status='', measure=False, simple=False):
    """Écran de chargement plein écran : image du titre, résumé et infos pendant la recherche.
    measure : une vraie recherche de liens commence, le débit se mesure en direct. Jamais au
    lancement d'un lien connu, d'un épisode suivant prêt ou d'un changement de source : les 2 Mo
    reçus et envoyés prendraient le réseau à la vidéo qui démarre (le dernier débit reste affiché).
    simple : rien n'est cherché (autre langue, lien choisi dans la liste) ; seul ce texte s'affiche, sans étapes ni barre."""
    if not _still_mine():
        return                                   # l'écran est celui du titre lancé entre-temps
    if _LAUNCH['id'] and own_skin() and xbmc.getCondVisibility('Window.IsActive(movieinformation)'):
        # « Lire » ou « Choisir une source » dans le menu d'une carte de cette page : elle restait
        # par-dessus l'écran de chargement, et rien ne semblait se passer. (Le service, qui relance une
        # vidéo coupée, n'a pas d'id : il ne ferme pas une page que l'on est en train de lire.)
        xbmc.executebuiltin('Dialog.Close(movieinformation,true)')
    art = work_info.get('art') or {}
    sub = work_info.get('subtitle', '')
    if work_info.get('kind') == 'episode' and work_info.get('name'):
        sub = (sub + u'  \u00b7  ' if sub else '') + work_info['name']
    values = {'title': work_info.get('show') or work_info.get('title', ''), 'sub': sub,
              'fanart': art.get('fanart') or art.get('landscape') or art.get('thumb', ''),
              'poster': art.get('poster', ''), 'logo': art.get('clearlogo', ''),
              'meta': work_info.get('meta', ''), 'plot': work_info.get('plot', ''),
              'criteria': criteria_text(), 'status': status, 'simple': status if simple else ''}
    try:
        if measure:
            netspeed.live()                        # débit en direct tant que l'écran est affiché
        values.update(netspeed.loading_values())   # débit de la connexion (en bas de l'écran)
    except Exception as error:                     # jamais bloquant pour la recherche
        kodi.log('Débit : %s' % error)
    loading_beat()
    shown = kodi.HOME.getProperty('raketa.loading.title')
    if not shown:
        kodi.HOME.clearProperty(LOADING_CANCEL)      # un Retour d'un lancement précédent ne compte pas
    if shown and shown == values['title']:
        # Images déjà affichées (au clic, par l'apparence) : gardées si on n'a pas mieux.
        for key in ('fanart', 'poster', 'logo'):
            values[key] = values[key] or kodi.HOME.getProperty('raketa.loading.' + key)
    for key in LOADING_KEYS:
        kodi.HOME.setProperty('raketa.loading.' + key, values.get(key) or '')


_LAUNCH = {'id': '', 'held': 0.0}     # celui de cet appel de l'extension ; heure de hold_remote
CLICK = 'raketa.click'        # l'apparence vient de lancer un titre, l'extension n'a pas encore pris la main
CLICK_WINDOW = 1183           # sa fenêtre invisible, qui garde la télécommande en attendant
HOLD_AFTER = 4                # s après une demande de lecture : Kodi a affiché sa propre attente, s'il attend


def new_launch(clicked=False):
    """Un titre est lancé : l'écran de chargement est à lui. Le lancement d'avant, arrêté avec Retour,
    peut encore finir quelques secondes : il n'efface plus l'écran ni n'arrête la vidéo du nouveau.
    clicked : demandé d'un clic, l'écran est déjà affiché. False : Retour a été pressé entre-temps."""
    _LAUNCH['id'] = ''
    pending = clicked and kodi.HOME.getProperty(CLICK) == '1'
    if clicked:
        kodi.HOME.clearProperty(CLICK)
    cancelled = back_pressed()
    if cancelled:
        clear_loading()                          # sans clic : ce Retour-là était pour le lancement d'avant
    _LAUNCH['id'] = '%.3f' % time.time()
    # Torrents qui n'ont pas démarré : gardés jusqu'au bout de la demande (épisode suivant, recherche finie en
    # arrière-plan…), qui passe parfois ici deux fois. Un nouveau clic est un autre script : il repart de zéro.
    _LAUNCH.setdefault('dead', set())
    kodi.HOME.setProperty(LOADING_LAUNCH, _LAUNCH['id'])
    return not (pending and cancelled)


def release_click():
    """L'extension a sa propre fenêtre, une question s'affiche, ou la vidéo est là : la fenêtre
    invisible qui garde la télécommande s'en va."""
    held, _LAUNCH['held'] = _LAUNCH['held'], 0.0
    # (tenue à l'instant : Kodi ne l'a peut-être pas encore ouverte, la fermeture passe après)
    if held or xbmc.getCondVisibility('Window.IsVisible(%d)' % CLICK_WINDOW):
        xbmc.executebuiltin('Dialog.Close(%d,true)' % CLICK_WINDOW)


def hold_remote(before_play=False):
    """Un lien s'ouvre et aucune fenêtre ne reçoit la télécommande : Retour ouvrait le menu de
    l'accueil, caché sous l'écran de chargement, et la vidéo partait quand même. La fenêtre
    invisible du clic la garde jusqu'à l'image.
    Kodi ouvre cette fenêtre au milieu de ce qu'il fait et n'y revient qu'une fois fermée : ouverte
    juste après une demande de lecture, elle bloquait la réponse de vStream 30 s. Elle est donc là
    avant (before_play : on l'attend), ou seulement une fois le flux ouvert (HOLD_AFTER)."""
    if back_pressed() or not _still_mine() or not own_skin() or time.time() - _LAUNCH['held'] < 1:
        return
    if not kodi.HOME.getProperty('raketa.loading.title') \
            or xbmc.getCondVisibility('System.HasActiveModalDialog'):
        return                                   # pas d'écran de chargement, ou une fenêtre l'a déjà
    _LAUNCH['held'] = time.time()
    xbmc.executebuiltin('ActivateWindow(%d)' % CLICK_WINDOW)
    for _ in range(20 if before_play else 0):
        if xbmc.getCondVisibility('Window.IsVisible(%d)' % CLICK_WINDOW) or kodi.monitor().waitForAbort(0.05):
            break


def drop_click():
    """Un clic a affiché l'écran de chargement, mais il n'y a rien à lancer ici : il s'en va."""
    if kodi.HOME.getProperty(CLICK) == '1' or xbmc.getCondVisibility('Window.IsVisible(%d)' % CLICK_WINDOW):
        new_launch(clicked=True)
        clear_loading()
        release_click()
        _LAUNCH['id'] = ''


def _still_mine():
    """Faux dès qu'un autre titre est cliqué, avant même que son lancement ne démarre."""
    return not _LAUNCH['id'] or (kodi.HOME.getProperty(LOADING_LAUNCH) == _LAUNCH['id']
                                 and kodi.HOME.getProperty(CLICK) != '1')


def launched_since(launch):
    """Un titre a été cliqué, ou lancé, depuis ce lancement-là (valeur de LOADING_LAUNCH notée avant) :
    l'écran de chargement et la prochaine lecture sont à lui."""
    return kodi.HOME.getProperty(CLICK) == '1' or kodi.HOME.getProperty(LOADING_LAUNCH) != launch


def launching():
    """Un titre se lance ou se cherche en ce moment (la vidéo d'avant peut encore jouer dessous)."""
    return kodi.HOME.getProperty(CLICK) == '1' or bool(kodi.HOME.getProperty('raketa.loading.title')) \
        or bool(background_search())


def _forget_playing():
    """Rien n'a démarré : la vidéo attendue est oubliée, sauf si elle est celle d'un autre lancement
    (elle perdait sa reprise, « Suivant » et sa relance après une coupure)."""
    if _still_mine():
        kodi.HOME.clearProperty(PLAYING_PROPERTY)


def loading_beat():
    """Le lancement est toujours en cours. L'écran de chargement a sa propre fenêtre : si l'appel
    était tué par Kodi, il resterait affiché ; le service le retire sans signe de vie."""
    if not _still_mine():
        return
    kodi.HOME.setProperty(LOADING_BEAT, '%.1f' % time.time())


def back_pressed():
    """Retour pressé sur l'écran de chargement de Raketa Flow (hors fenêtre de progression de Kodi)."""
    return kodi.HOME.getProperty(LOADING_CANCEL) == '1'


class _Progress(object):
    """Fenêtre de progression de Kodi derrière l'écran de chargement de Raketa Flow.

    Kodi n'a qu'UNE fenêtre de progression, partagée : à l'ouverture de tout lien internet il la prend
    (« Ouverture du flux ») puis la ferme, même si c'est la nôtre. L'écran de chargement a donc sa
    propre fenêtre dans l'apparence, et Retour y est lu dans une propriété.
    opening : on essaie des liens. Avec l'apparence Raketa Flow, pas de fenêtre de Kodi du tout : la
    sienne (« Patiente… ») dit alors exactement quand vStream ou le flux travaillent encore."""

    def __init__(self, opening=False):
        self.dialog = None if opening and own_skin() else xbmcgui.DialogProgress()
        self.shown = None                # (titre, texte) une fois ouverte
        self.checked = 0.0
        self.back = False                # Retour déjà vu
        self.left = None                 # fonction : la vidéo à remplacer a-t-elle été arrêtée entre-temps ?
        self.opening = opening

    def create(self, heading, text=''):
        loading_beat()
        if self.dialog:
            self.dialog.create(heading, text)
            self.shown, self.checked = (heading, text), time.time()
        release_click()

    def _keep_open(self):
        """Kodi a fermé notre fenêtre (il a ouvert la bande-annonce, un flux internet) : on la rouvre,
        c'est elle qui reçoit Retour pendant la recherche."""
        if not self.shown or time.time() - self.checked < 1.0:
            return
        self.checked = time.time()
        visible = xbmc.getCondVisibility('Window.IsVisible(progressdialog)')
        shown = self.shown                   # lu après la réponse : Retour (un autre fil) a pu la fermer entre-temps
        if shown and not visible:
            self.dialog.create(*shown)
            if self.shown is None:           # … ou pendant qu'on la rouvrait : elle resterait seule à l'écran
                self.dialog.close()

    def update(self, pct, text=''):
        loading_beat()
        if self.dialog:
            self.dialog.update(pct, text)

    def iscanceled(self):
        if self.back:
            return True
        if self.opening and not _still_mine():
            self.back = True             # un autre titre a été lancé : celui-ci s'arrête sans bruit
            return True
        loading_beat()
        if back_pressed() or (self.dialog and self.dialog.iscanceled()) or (self.left and self.left()):
            self.back = True
            return True
        if self.dialog:
            self._keep_open()
        return False

    def close(self):
        self.shown = None
        if self.dialog:
            self.dialog.close()


def _stopped_since(mark):
    """L'utilisateur a arrêté la vidéo (Stop) depuis que cette marque (OVER) a été lue : le service l'a vu.
    (Comparée telle quelle, pas à l'heure : la box peut la corriger en pleine lecture.)"""
    now = kodi.HOME.getProperty(OVER)
    return now != mark and now.startswith('stopped@')


def own_skin():
    try:
        return xbmc.getSkinDir() == OWN_SKIN
    except Exception:
        return False


def step_of(pct):
    """Étape affichée : 1 recherche du titre, 2 analyse des sites, 3 vérification et lancement."""
    return 1 if pct < 8 else 2 if pct <= SEARCH_SHARE else 3


def set_progress(text, pct, step=None):
    """Ce qui se passe, en clair, avec le pourcentage : on voit que ça avance."""
    pct = max(0, min(100, int(pct)))
    if not _still_mine():
        return pct
    loading_beat()
    kodi.HOME.setProperty('raketa.loading.status', text)
    kodi.HOME.setProperty('raketa.loading.pct', '%d %%' % pct)
    kodi.HOME.setProperty('raketa.loading.num', str(pct))
    kodi.HOME.setProperty('raketa.loading.step', str(step or step_of(pct)))
    return pct


class SearchPct(object):
    """Pourcentage affiché pendant la recherche des liens. vStream peut chercher 20 s sans rien dire :
    la barre avance quand même, de moins en moins vite, sans dépasser l'étape en cours ni reculer."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.real, self.shown, self.text, self.since = 0, 0, '', clock()

    def step(self):
        return step_of(self.real)

    def ceiling(self):
        return 24 if self.step() == 1 else min(SEARCH_SHARE, self.real + 12)

    def told(self, text, pct):
        """Vraie avancée, dite par la recherche."""
        if pct > self.real:
            self.since = self.clock()
        self.real, self.text = max(self.real, pct), text
        self.shown = max(self.shown, self.real)
        return self.shown

    def drift(self):
        """Avancée douce depuis la dernière nouvelle, ou None si la barre ne bouge pas."""
        gone = self.clock() - self.since
        pct = int(self.real + max(0, self.ceiling() - self.real) * gone / (gone + 12.0))
        if not self.text or pct <= self.shown:
            return None
        self.shown = pct
        return pct


def clear_loading():
    if not _still_mine():
        return                                   # un autre titre a été lancé entre-temps
    for key in LOADING_KEYS:
        kodi.HOME.clearProperty('raketa.loading.' + key)
    for name in (LOADING_BEAT, LOADING_CANCEL):
        kodi.HOME.clearProperty(name)
    release_click()


def criteria_text():
    """Rappel des réglages qui guident le choix : « MULTI › VF › VOSTFR · 1080p minimum · sans CAM »."""
    try:
        prefs = sources.Prefs(lang_order=kodi.setting_int('lang_order', 1),
                              min_quality=kodi.setting_int('min_quality', 2),
                              max_quality=kodi.setting_int('max_quality', 0),
                              block_cam=kodi.setting_bool('block_cam', True))
        premium = [p.name for p in debrid.active()]
    except Exception:              # un réglage illisible ne doit pas gêner la lecture
        return ''
    line = details.criteria_line(prefs.langs, prefs.min_height, prefs.max_height, prefs.block_cam,
                                 premium, texts={'min': T(32933), 'max': T(32934), 'nocam': T(32936),
                                                 'premium': T(32937)})
    extras = [label for key, label in (('prefer_hdr', 'HDR'), ('prefer_surround', '5.1'))
              if kodi.setting_bool(key, False)]
    if extras:
        line = u'%s  ·  %s' % (line, T(33096) % ' / '.join(extras)) if line else T(33096) % ' / '.join(extras)
    return T(32932) % line if line else ''


def _gather_details(work_info):
    """Image, résumé, année, genre, durée et note du titre lancé.

    Pris sur l'élément sélectionné s'il s'agit bien de ce titre, sinon sur l'épisode suivant
    préparé par le service, sinon sur ce qui a été gardé lors d'une lecture précédente.
    """
    wanted = work_info.get('show') or work_info.get('title', '')
    show, name, text, plot, clip, genre, year, minutes, rating, mpaa = kodi.labels(*(
        'ListItem.' + key for key in ('TVShowTitle', 'Title', 'Label', 'Plot', 'Trailer', 'Genre', 'Year',
                                      'Duration(mins)', 'Rating', 'MPAA')))
    shown = show or name or text
    saved = resume_store().get(work_info.get('key')) or {}
    if details.same_title(wanted, shown):
        work_info['art'] = _art_from_listitem() or saved.get('art') or {}
        work_info['plot'] = plot or saved.get('plot', '')
        if trailer.address(clip):
            work_info['trailer'] = clip
        work_info['genres'] = genre or saved.get('genres', '')      # « Pour toi »
        work_info['meta'] = details.meta_line(year, genre, minutes, rating, mpaa) or saved.get('meta', '')
        if work_info.get('kind') == 'episode' and name and not details.same_title(wanted, name):
            work_info['name'] = name
        return work_info
    work_info['art'] = saved.get('art') or {}
    work_info['plot'] = saved.get('plot', '')
    work_info['meta'] = saved.get('meta', '')
    work_info['genres'] = saved.get('genres', '')
    if saved.get('name'):
        work_info['name'] = saved['name']
    if kodi.HOME.getProperty(NEXT_PREFIX + 'url') and _same_work(kodi.HOME.getProperty(NEXT_PREFIX + 'url'),
                                                                 work_info):
        art = dict(work_info['art'])
        art.setdefault('fanart', kodi.HOME.getProperty(NEXT_PREFIX + 'fanart'))
        art.setdefault('thumb', kodi.HOME.getProperty(NEXT_PREFIX + 'thumb'))
        work_info['art'] = dict((k, v) for k, v in art.items() if v)
        work_info['plot'] = work_info['plot'] or kodi.HOME.getProperty(NEXT_PREFIX + 'plot')
        work_info['name'] = work_info.get('name') or kodi.HOME.getProperty(NEXT_PREFIX + 'name')
    return work_info


def _complete_details(work_info):
    """Titre lancé sans image ni résumé (liste Trakt, vStream…) : la fiche TMDB complète l'écran de
    recherche dès qu'elle arrive, sans retarder la recherche des liens."""
    art = work_info.get('art') or {}
    complete = (art.get('fanart') or art.get('landscape')) and work_info.get('plot')
    if complete and work_info.get('runtime'):
        return              # (la durée manque presque toujours : sans elle, un faux lien n'était jamais repéré)
    tmdb = str(work_info.get('tmdb') or '')
    if not tmdb.isdigit():
        return

    def fetch():
        try:
            from . import suggest
            found = suggest.details_for(work_info.get('kind'), tmdb)
        except Exception as error:          # pas de réseau : l'écran garde ce qu'il a
            kodi.log('Fiche TMDB : %s' % error, xbmc.LOGDEBUG)
            return
        if not found:
            return
        if found.get('runtime') and not work_info.get('runtime'):
            work_info['runtime'] = int(found['runtime'])       # minutes : la vidéo est-elle la bonne ?
        if complete:
            return                          # le reste vient déjà de l'affiche choisie
        merged = dict(found.get('art') or {})
        merged.update(dict((k, v) for k, v in (work_info.get('art') or {}).items() if v))
        work_info['art'] = merged
        work_info['plot'] = work_info.get('plot') or found.get('plot', '')
        work_info['genres'] = work_info.get('genres') or ' / '.join(found.get('genres') or [])
        if not work_info.get('meta'):
            work_info['meta'] = details.meta_line(found.get('year'), ' / '.join(found.get('genres') or []),
                                                  found.get('runtime') if work_info.get('kind') != 'episode' else 0,
                                                  found.get('rating'))
        if kodi.HOME.getProperty('raketa.loading.title') == (work_info.get('show') or work_info.get('title', '')):
            set_loading(work_info, kodi.HOME.getProperty('raketa.loading.status'))

    worker = threading.Thread(target=fetch)
    worker.daemon = True
    worker.start()


def _find_imdb(work_info):
    """Identifiant IMDb cherché pendant la recherche des sources (pour les sous-titres en ligne)."""
    listed = kodi.label('ListItem.IMDBNumber')
    if listed.startswith('tt') and (work_info.get('art') or {}).get('fanart') and details.same_title(work_info.get('show') or work_info.get('title', ''),
                                                      kodi.label('ListItem.TVShowTitle')
                                                      or kodi.label('ListItem.Title')):
        work_info['imdb'] = listed
        return
    import threading
    from . import suggest

    def find():
        found = suggest.details_for(work_info.get('kind'), work_info.get('tmdb'))
        if found.get('imdb'):
            work_info['imdb'] = found['imdb']
        if found.get('released'):
            work_info['released'] = found['released']
        if found.get('art'):
            # Sans image (lancé depuis un dossier vStream ou une recherche) : celles de TMDB, pour
            # que « Continuer à regarder » ait son affiche.
            art = dict(found['art'])
            art.update(work_info.get('art') or {})
            work_info['art'] = art
    threading.Thread(target=find).start()


def _same_work(url, work_info):
    params = dict(parse_qsl(urlsplit(url).query))
    return (str(params.get('id') or '') == str(work_info.get('tmdb') or '')
            and str(params.get('s') or '') == str(_num(work_info.get('season')))
            and str(params.get('e') or '') == str(_num(work_info.get('episode'))))


# --- Démarrage d'une source ----------------------------------------------------------------

class _Watcher(xbmc.Player):
    """Signale si la lecture a vraiment démarré."""

    def __init__(self):
        xbmc.Player.__init__(self)
        self.started = False
        self.begun = False
        self.error = False
        self.stopped = False           # arrêtée par la télécommande après avoir commencé à s'ouvrir
        self.seen = None               # première position vue (reprise : la vidéo part de 41:00)

    def onAVStarted(self):
        self.started = True

    def onPlayBackStarted(self):
        self.begun = True

    def is_running(self):
        """Image pas encore signalée, mais la vidéo avance : c'est parti (appareils lents)."""
        if not self.begun or not xbmc.getCondVisibility('Player.HasVideo + !Player.Caching'):
            return False
        try:
            position = self.getTime()
        except RuntimeError:
            return False
        # Avancer, c'est quelques secondes de plus que la dernière fois ; un bond (reprise au milieu)
        # n'est pas encore une vidéo qui joue.
        if self.seen is None or not 0 <= position - self.seen < 10:
            self.seen = position
            return False
        return position - self.seen > 0.8

    def onPlayBackError(self):
        self.error = True

    def onPlayBackStopped(self):
        # (l'arrêt de la vidéo d'avant arrive avant « begun »). Kodi 21 annonce AUSSI un lien mort par
        # « arrêt », jamais par « erreur » : _wait_for_start fait la différence.
        if self.begun and not self.started:
            self.stopped = True


RESOLVING_LIMIT = 30     # s : vStream demande l'adresse à l'hébergeur (10 s par page, attentes comprises)
OPENING_LIMIT = 45       # s : le flux répond et s'ouvre (plusieurs langues sur un réseau lent : 15 à 30 s)


def _wait_for_start(watcher, timeout, cancelled, outcome=None, on_wait=None, give_up=None, before=False):
    """True dès que l'image arrive ; False si la source échoue, n'a pas de média ou traîne.
    outcome['slow'] : ni image ni échec dans le temps donné. Le lien n'est pas forcément mort.
    on_wait(secondes) : appelé pendant l'attente (la barre continue d'avancer).
    give_up() : demandé une fois le flux ouvert ; True : inutile d'attendre l'image.
    before : une vidéo jouait déjà (baisse de qualité). Tant que la nouvelle n'a pas commencé, ce que dit
    le lecteur parle de l'ancienne : un lien mort restait 45 s à l'écran."""
    begin = time.time()
    idle_since = opened = None
    waited_for = ready = False
    monitor = kodi.monitor()
    while True:
        now = time.time()
        if not _still_mine():
            return False                       # la vidéo qui démarre est celle d'un autre titre
        if watcher.started or watcher.is_running():
            return True
        if watcher.error or monitor.abortRequested() or cancelled():
            return False
        if opened is not None or now - begin > HOLD_AFTER:
            hold_remote()
        if on_wait:
            on_wait(now - begin)
        if xbmc.getCondVisibility('Window.IsVisible(okdialog)'):
            # « Échec de lecture » de Kodi (lien mort) : on le ferme et on passe à la suite.
            xbmc.executebuiltin('Dialog.Close(okdialog,true)')
            _note_slow(outcome, opened, now)
            return False
        if getattr(watcher, 'stopped', False):
            if _stopped_by_hand(now - begin) and outcome is not None:
                outcome['stopped'] = True      # touche Stop pendant l'ouverture : on n'enchaîne pas
            _note_slow(outcome, opened, now)
            return False                       # sinon : lien mort, source suivante
        ours = watcher.begun or not before
        if opened is None and (watcher.begun or ours and xbmc.getCondVisibility('Player.HasMedia')):
            opened = now
        if not ready and opened is not None and xbmc.getCondVisibility('Player.HasVideo'):
            ready = True                       # flux ouvert, la mémoire se remplit : il va démarrer
            opened = now
            if outcome is not None:
                outcome['opened'] = True
        if ready and give_up and give_up():
            return False
        # Le temps d'un lien compte à part : trouver son adresse (vStream), puis ouvrir le flux. Un
        # flux qui s'ouvre lentement n'est pas mort : le couper à 15 s jetait de bons liens.
        if (now - opened >= max(timeout, OPENING_LIMIT)) if opened is not None \
                else (now - begin >= max(timeout, RESOLVING_LIMIT)):
            if outcome is not None:
                outcome['slow'] = True
            return False
        busy = xbmc.getCondVisibility(kodi.KODI_WAITING + (' | Player.HasMedia | Player.Caching' if ours else ''))
        # Plus rien ne se passe depuis 4 s (l'hébergeur n'a rien donné) : source suivante. Kodi a déjà
        # attendu vStream, puis plus rien : la réponse est « pas de vidéo », 2 s suffisent.
        if not busy and (waited_for or now - begin > 5) and (opened is not None or not _hidden_wait()):
            idle_since = idle_since or now
            if now - idle_since > (2 if waited_for else 4):
                return False
        else:
            idle_since = None
            waited_for = waited_for or busy
        monitor.waitForAbort(0.4)


def _note_slow(outcome, opened, now):
    """Kodi abandonne de lui-même un flux qui met plus de 30 s à s'ouvrir : trop lent, pas mort."""
    if outcome is not None and opened is not None and now - opened >= 25 and not outcome.get('stopped'):
        outcome['slow'] = True


def _stopped_by_hand(waited):
    """La vidéo s'est arrêtée en s'ouvrant : touche Stop (une touche à l'instant, et depuis le début
    de cet essai), ou lien mort (personne n'a rien touché) ?"""
    idle = xbmc.getGlobalIdleTime()
    return idle <= 2 and idle < waited - 1


def _hidden_wait():
    """Avec une autre apparence, notre fenêtre de progression est devant : Kodi attend vStream sans
    montrer « Patiente… », on ne peut donc pas savoir s'il travaille encore."""
    return not own_skin() and xbmc.getCondVisibility('Window.IsVisible(progressdialog)')


ABANDONED = 'raketa.abandoned'       # vidéo quittée avec Retour alors que son serveur ne disait encore rien
OPENING = 'raketa.opening.by'        # lancement dont Kodi a reçu la vidéo en dernier (« raketa.opening » : un dossier)


def _same_address(path, playing):
    return bool(path) and (path.partition('|')[0] == playing.partition('|')[0])


def _silent(path):
    """La vidéo donnée à Kodi (path) s'ouvre encore, et son serveur n'a rien envoyé."""
    return bool(path) and xbmc.getCondVisibility('Player.HasMedia') and not xbmc.getCondVisibility(SPEAKING)


def _drop_silent_opening(path, target=None):
    """Retour, mais le serveur n'a encore rien envoyé : arrêter Kodi maintenant le figerait jusqu'à 20 s
    (il attend la réponse pour s'arrêter). L'écran est rendu tout de suite ; la vidéo est arrêtée dès que
    le service a coupé sa connexion (letgo.py), ou dès qu'elle s'ouvre, avant l'image. Un autre titre
    lancé entre-temps attend cette fin (_old_opening_gone)."""
    letgo.drop(path, target)
    monitor = kodi.monitor()
    kodi.HOME.setProperty(ABANDONED, path)
    end, asked = time.time() + 60, False
    try:
        while time.time() < end and not monitor.abortRequested() and xbmc.getCondVisibility('Player.HasMedia'):
            speaking = xbmc.getCondVisibility(SPEAKING)
            if not asked and (speaking or kodi.HOME.getProperty(letgo.DONE)):
                if speaking and not _same_address(path, _playing_file()):
                    return                       # une chaîne, un autre titre : rien à arrêter
                kodi.stop_player()               # une seule fois : une demande en trop arrêterait la suivante
                asked = True
            monitor.waitForAbort(0.1)
        for _ in range(0 if asked else 5):
            if trailer.close_failure() or monitor.waitForAbort(0.3):
                break                            # « Échec de la lecture » d'une vidéo déjà quittée
    finally:
        if kodi.HOME.getProperty(ABANDONED) == path:
            kodi.HOME.clearProperty(ABANDONED)


SPEAKING = 'Player.HasVideo | Player.HasAudio'        # le serveur a répondu : s'arrêter est immédiat


def _old_opening_gone(cancelled, on_wait=None, limit=45):
    """La vidéo quittée juste avant s'ouvre encore : Kodi perdrait celle qu'on lui demande maintenant."""
    monitor, began = kodi.monitor(), time.time()
    while kodi.HOME.getProperty(ABANDONED) and xbmc.getCondVisibility('Player.HasMedia'):
        if cancelled() or time.time() - began > limit or monitor.waitForAbort(0.2):
            return False
        if on_wait:
            on_wait(time.time() - began)
    return True


def _abandon_opening(seconds=10, path='', target=None):
    """Retour pendant l'ouverture : la vidéo ne doit pas démarrer quand même quelques secondes après.
    path : adresse directe donnée à Kodi (vide : une extension la cherche encore). target : voir letgo.drop."""
    if _silent(path):
        _drop_silent_opening(path, target)
        return
    monitor = kodi.monitor()
    end = time.time() + seconds
    calm, asked = 0, None
    if xbmc.getCondVisibility('Window.IsTopmost(busydialog)'):
        # Kodi attend encore vStream : ce Retour-là (le nôtre est déjà noté) arrête l'attente et vStream.
        xbmc.executebuiltin('Action(Back)')
    while time.time() < end and not monitor.abortRequested() and _still_mine():
        if xbmc.getCondVisibility('Player.HasMedia'):
            calm = 0
            if asked is None and _silent(path):               # (elle vient seulement de s'ouvrir)
                _drop_silent_opening(path, target)
                return
            if asked is None or time.time() - asked > 3:      # Kodi peut mettre ce temps à s'arrêter
                letgo.stop()                                  # (le serveur peut s'être tu entre-temps)
                asked = time.time()
        elif xbmc.getCondVisibility(kodi.KODI_WAITING):
            calm = 0
        else:
            calm += 1
            if calm > 2:
                return
        monitor.waitForAbort(0.3)


def _noted_as(work_info):
    """Nom sous lequel Kodi note cette vidéo dans sa base. Pas l'adresse d'une carte : Kodi y mettrait ses
    propres marques et sa propre question « Reprendre ? »."""
    return 'plugin://plugin.video.raketaflow/?' + urlencode([
        ('a', 'played'), ('k', work_info.get('kind') or ''), ('id', work_info.get('tmdb') or ''),
        ('t', work_info.get('title') or ''), ('s', work_info.get('season') or 0), ('e', work_info.get('episode') or 0)])


def _listitem(work_info, path, start=0, resolved=False):
    """start : la vidéo s'ouvre directement là (5 s avant). resolved : l'élément répond à Kodi
    (setResolvedUrl), qui oublie StartOffset mais suit un point de reprise."""
    item = kodi.card(work_info.get('title', ''), path=path)
    offset = max(0, start - 5)
    if not offset:
        # vStream garde aussi sa position et la donne à Kodi, qui l'applique d'office : « Recommencer »
        # repartait de 41:00. Cette propriété passe avant (Kodi 21, CApplication::PlayFile).
        item.setProperty('StartPercent', '0')
    elif not resolved:
        item.setProperty('StartOffset', str(offset))
    if not resolved and path.startswith('http'):
        # Lancée par nous (page d'un titre, épisode suivant) : Kodi la noterait sous l'adresse de l'hébergeur,
        # et pour cela lui redemande deux fois la date du fichier à la fin, tout l'écran figé (40 s s'il ne
        # répond plus). Notée comme venant de l'extension, il ne demande rien (SaveFileStateJob, Kodi 21).
        item.setProperty('original_listitem_url', _noted_as(work_info))
    art = catalog.clean_art(work_info.get('art'))
    if art:
        item.setArt(art)
    kodi.set_info(item, {
        'title': work_info.get('name') or work_info.get('title'), 'year': work_info.get('year'),
        'tvshowtitle': work_info.get('show'), 'season': work_info.get('season'),
        'episode': work_info.get('episode'), 'plot': work_info.get('plot'), 'tmdb': work_info.get('tmdb'),
        'imdb': work_info.get('imdb'),
        'mediatype': 'episode' if work_info.get('kind') == 'episode' else 'movie',
    })
    if offset and resolved:
        kodi.set_resume(item, offset)
    return item


def fmt_time(seconds):
    seconds = int(seconds)
    return '%d:%02d:%02d' % (seconds // 3600, seconds % 3600 // 60, seconds % 60) if seconds >= 3600 \
        else '%d:%02d' % (seconds // 60, seconds % 60)


NEARBY = 30      # s : la position gardée par vStream suit la nôtre à quelques secondes près


def _seek_to(position, patience=45):
    """Vérifie que la vidéo est bien partie à l'endroit voulu ; sinon UN saut, puis on attend.

    Le lien s'ouvre directement au bon endroit (_listitem) : d'habitude il n'y a rien à faire. Avant,
    la vidéo s'ouvrait à 0:00 et le saut était redemandé toutes les 2,5 s : sur un flux lent, chaque
    demande relançait le téléchargement de zéro, et au bout de 20 s sans image Kodi arrêtait tout.
    Ouverte bien plus loin (vStream a donné sa propre position à Kodi) : elle revient aussi.
    patience : secondes laissées au saut (un torrent doit d'abord recevoir ce morceau du fichier).
    False : arrêtée, ou restée loin de l'endroit voulu."""
    player = xbmc.Player()
    target = max(0, position - 5)
    monitor = kodi.monitor()

    def now():
        try:
            return player.getTime() if player.isPlayingVideo() else None
        except RuntimeError:
            return None

    begin = time.time()
    jumped = opened_at = None                    # heure du saut demandé, et d'où
    wrong, wrong_since = None, None              # la vidéo joue ailleurs qu'à l'endroit voulu
    while time.time() - begin < patience:
        if monitor.abortRequested() or not _still_mine():
            return False                         # (un autre titre joue : pas de saut dans sa vidéo)
        loading_beat()
        hold_remote()
        if back_pressed():
            _abandon_opening(path=_playing_file())
            return False
        if not player.isPlayingVideo():
            return False
        current = now()
        if current is not None and current >= target - 15 and (
                current <= target + NEARBY or jumped and opened_at < target):    # (l'utilisateur a avancé)
            kodi.log('Reprise à %ds (%s)' % (position, 'après un saut' if jumped else 'directe'))
            return True
        caching = xbmc.getCondVisibility('Player.Caching | Player.Seeking')
        if caching or not current:
            wrong_since = None
        elif jumped is None:
            kodi.log('Reprise : ouverte à %ds, saut à %ds' % (current, target))
            try:
                kodi.seek(player, target)
            except RuntimeError:                 # vidéo arrêtée entre-temps (Retour, flux coupé)
                kodi.log('Reprise : la vidéo s\'est arrêtée avant le saut')
                return False
            jumped, opened_at = time.time(), current
        elif wrong_since is None:
            wrong, wrong_since = current, time.time()
        elif time.time() - wrong_since > 8 and current > wrong + 4:
            break                                # elle joue normalement ailleurs : ce lien ne saute pas
        monitor.waitForAbort(0.4)
    kodi.log('Reprise impossible à %ds avec ce lien' % position)
    kodi.notify(T(33478) % fmt_time(position), ms=6000)
    return False


def _stop_current(settle=False):
    """Titre suivant demandé pendant une vidéo (file, épisode suivant) : on l'arrête d'abord.

    Sinon un lien mort ne se voit pas (l'ancienne vidéo continue) et chaque essai attend 30 s."""
    current = xbmc.Player()
    if not current.isPlayingVideo():
        return
    letgo.stop()
    monitor = kodi.monitor()
    for _ in range(30):
        if not current.isPlaying() or monitor.waitForAbort(0.1):
            break
    if settle:
        # Lancer la vidéo suivante avant que Kodi ait relâché l'image de l'ancienne peut laisser sa
        # dernière image figée à l'écran pendant que le temps avance (Android) ; et deux torrents à
        # la fois dans Elementum pèsent trop sur une petite box.
        for _ in range(30):
            if not xbmc.getCondVisibility('Player.HasMedia') or monitor.waitForAbort(0.1):
                break
        monitor.waitForAbort(0.8)


def play_candidates(handle, candidates, work_info, resume_at=0, stop_first=False, report=None):
    """Essaie les sources dans l'ordre. Le premier essai passe par setResolvedUrl si Kodi l'attend.
    report (dict) reçoit 'cancelled' : True si l'utilisateur a arrêté avec Retour (rien n'a échoué),
    'stuck' : True si Kodi est resté occupé par un hébergeur (les sources restantes non essayées),
    'offline' : True si la box n'a plus internet (aucun lien n'est en cause) et 'slow' : True si la
    dernière source n'a pas échoué mais traînait (lien gardé)."""
    from . import downloads, links, traktmark
    if not _LAUNCH['id']:
        new_launch()                             # « Suivant », autre source… : ce lancement compte aussi
    if stop_first:
        _stop_current()
    # (« again » : l'adresse déjà connue de ce lien ; elle ne compte pas comme un essai)
    max_tries = max(1, kodi.setting_int('max_tries', 5)) + bool(candidates and candidates[0].get('again'))
    timeout = max(10, kodi.setting_int('try_timeout', 30))
    total = min(max_tries, len(candidates))
    if not kodi.HOME.getProperty('raketa.loading.title'):
        set_loading(work_info, T(32301))
    dialog = _Progress(opening=True)
    if dialog.dialog:
        dialog.create(kodi.NAME, T(32301))       # (autre apparence : la fenêtre de Kodi)
    hold_remote()
    if handle is None and not stop_first and kodi.playing_video():
        # Autre qualité, autre source : la vidéo joue encore pendant que vStream ouvre le lien. Stop l'arrêtait,
        # puis le nouveau lien partait quand même.
        dialog.left = functools.partial(_stopped_since, kodi.HOME.getProperty(OVER))
    state = {'resolved': handle is None or handle < 0}
    winner = None
    host_stats = hoststats.load()
    # Un hébergeur que vStream résout encore (Kodi attend sa réponse) : la source suivante n'est
    # lancée qu'une fois Kodi libre, sinon il quitte net. Jusqu'à 45 s pour chaque essai ; Kodi
    # toujours occupé : on s'arrête là (les sources restantes ne sont pas comptées comme mortes).
    free_wait = 45

    def on_try(index, cand):
        text = T(32302) % (index + 1, total, sources.describe(cand))
        state['text'] = text
        if index and cand['path'] != candidates[0]['path'] and _still_mine() \
                and kodi.HOME.getProperty('raketa.loading.simple'):
            kodi.HOME.setProperty('raketa.loading.simple', text)      # le lien demandé n'est pas parti : un autre est essayé
        state['from'] = SEARCH_SHARE + 5 + int((95 - SEARCH_SHARE) * index / max(1, total))
        state['room'] = 0.8 * (95 - SEARCH_SHARE) / max(1, total)
        state['pct'] = set_progress(text, state['from'], 3)
        dialog.update(state['pct'], text)

    def on_wait(seconds):
        # Un flux lent met 10 à 30 s à s'ouvrir : la barre avance (de moins en moins vite), sinon on
        # croit que tout est bloqué.
        pct = state.get('from', 0) + int(state.get('room', 0) * (1 - 0.5 ** (seconds / 10.0)))
        if pct > state.get('pct', 0):
            state['pct'] = set_progress(state['text'], pct, 3)
            dialog.update(pct, state['text'])

    def dialog_pct():
        return state.get('pct', 0)

    def missed(cand, began, slow=False):
        """Cette source ne donne rien : noté, sauf si c'est la box qui n'a plus internet."""
        kodi.log('Source sans lecture (%.0f s%s) : %s' % (time.time() - began, ', trop lente' if slow else '',
                                                          sources.describe(cand)))
        state['slow'] = bool(slow)
        if not cand.get('offline') and _offline():
            state['offline'] = True            # plus d'internet : aucun lien n'est en cause
            return False
        from . import network
        if not network.wrong_date():           # (date fausse : Kodi refuse tous les certificats, bons ou mauvais)
            hoststats.record(cand, False)
        return False

    def address(cand, began):
        """(adresse à donner à Kodi, type de la vidéo), cherchées pendant que Kodi reste libre : Retour est
        immédiat. None : ce lien ne marche pas (déjà noté), ou Retour."""
        path = cand['path']
        known = links.again(path) if cand.get('again') else None
        if known:
            return known                       # autre langue de la vidéo qui jouait : rien à redemander
        if cand.get('debrid'):
            dialog.update(dialog_pct(), T(32922) % sources.describe(cand))
            path = debrid.unrestrict(cand) or path     # lien direct du compte premium, sinon vStream
        if downloads.needs_vstream({'path': path}):
            limit = max(RESOLVING_LIMIT, hoststats.wait_for(host_stats, hoststats.host_key(cand), timeout))
            path, late = downloads.ask(dict(cand, path=path), limit, dialog.iscanceled, on_wait)
            if not path:
                return None if dialog.iscanceled() else missed(cand, began, late) or None
        found, final, mime = links.checked(path, dialog.iscanceled, on_wait)
        if dialog.iscanceled():
            return None
        if found in (links.DEAD, links.SILENT):
            return missed(cand, began, found == links.SILENT) or None
        if relay.NO_CHECK[1:] in final and relay.NO_CHECK[1:] not in path.lower():
            path = final                       # (date de la box fausse : le relais ne vérifie pas non plus)
        # Avance rapide : la vidéo passe par le relais de la box si l'hébergeur n'accepte qu'une connexion.
        return relay.through(cand, path, mime) or final, mime

    def attempt(cand, at=resume_at, known='', plain=False):
        """known : adresse déjà trouvée. plain : la lire avec le lecteur habituel de Kodi."""
        watcher = _Watcher()
        began, before = time.time(), False
        if known:
            path = known if plain else relay.wrap(known) or known
            state['mime'] = links.HLS if plain else state.get('mime')
        else:
            answer = address(cand, began)
            if not answer:
                return False                   # rien n'a été lancé
            path, state['mime'] = answer
        relayed = relay.original(path) != path
        wish = vstream.params_of(cand['path']).get('bUseInputstream')
        single, whole = None, path
        if state.get('mime') == links.VOICES and not (wish and links.light_reader()) \
                and not hoststats.wants_plain(cand):
            # Une langue par liste de morceaux : le lecteur de Kodi les télécharge toutes pendant toute la vidéo
            # (départ en 15 s, 17 s pour changer de langue, avances bloquées). Il n'en reçoit qu'une. (L'autre
            # lecteur n'est pris que si vStream le veut : il l'écarte pour un site dont il gâche le son.)
            single = links.with_one_voice(path, work_info, cand['path'])
            path = single[0] if single else path
        direct = path if path.startswith('http') else ''
        # Hébergeur nouveau : la vidéo s'ouvre au début et la reprise attend de savoir s'il accepte une
        # deuxième connexion (sinon Kodi reste bloqué 20 s dans le saut, sans pouvoir être arrêté).
        probe = relay.Probe(cand, bool(relayed or known))
        start = 0 if probe.wanted else at
        item = _listitem(work_info, path, start, resolved=not state['resolved'])
        links.dress(item, path, state.get('mime') or '', wish)
        target = letgo.remember('' if relayed or known and not plain else whole)
        voices.before_open(work_info)
        kodi.HOME.setProperty(PLAYING_PROPERTY, json.dumps(dict(work_info, source=cand['path'],
                                                                source_lang=cand.get('lang') or '',
                                                                source_host=hoststats.host_key(cand), resume_at=at,
                                                                voices=single[1] if single else [],
                                                                voice_on=single[2] if single else 0,
                                                                source_label=T(33321) % sources.describe(cand))))
        traktmark.announce(work_info)
        if not state['resolved']:
            kodi.HOME.setProperty(OPENING, _LAUNCH['id'])
            xbmcplugin.setResolvedUrl(handle, True, item)
            state['resolved'] = True
        else:
            if not kodi.wait_free(free_wait, dialog.iscanceled) \
                    or not _old_opening_gone(dialog.iscanceled, on_wait):
                if not dialog.iscanceled():
                    kodi.log('Kodi attend toujours un hébergeur : pas d\'autre essai', xbmc.LOGWARNING)
                    state['stuck'] = True
                return False
            hold_remote(before_play=True)
            kodi.close_play_error()      # (celle de la vidéo d'avant : ce lien-ci passait pour mort)
            before = kodi.playing_video()
            for _ in range(10):
                if before or not dialog.left or dialog.iscanceled():
                    break
                kodi.monitor().waitForAbort(0.1)     # plus de vidéo : Stop à l'instant ? Le service le dit
            if dialog.iscanceled():
                return False
            dialog.left = None           # (Kodi arrête lui-même l'ancienne)
            kodi.HOME.setProperty(OPENING, _LAUNCH['id'])
            watcher.play(path, item)
        # Un hébergeur qui démarre d'habitude en 4 s n'a pas besoin de 30 s d'attente.
        wait = hoststats.wait_for(host_stats, hoststats.host_key(cand), timeout)
        waited = {}
        # (une vidéo joue encore : la vérification porterait sur elle, pas sur la nouvelle)
        started = _wait_for_start(watcher, wait, dialog.iscanceled, waited, on_wait,
                                  None if before else probe.refused, before)
        if not _still_mine():
            state['back'] = True               # rien à noter : la suite n'est plus à lui
            if _silent(direct) and kodi.HOME.getProperty(OPENING) == _LAUNCH['id']:
                _drop_silent_opening(direct, target)       # l'autre titre attend que celui-ci ait fini de s'ouvrir
            return False
        if (started or waited.get('opened') and not before) and not dialog.iscanceled() \
                and probe.refused(dialog.iscanceled):
            # Hébergeur nouveau qui n'accepte qu'une connexion : avancer bloquerait 20 s. Relancée tout de
            # suite par le relais, encore sous l'écran de chargement ; ensuite, elle part directement ainsi.
            kodi.log('Une seule connexion acceptée : la vidéo passe par le relais (%s)' % sources.describe(cand))
            _stop_current(settle=True)
            return attempt(cand, at, probe.url)
        if started and single and _no_sound(dialog.iscanceled):
            kodi.log('Aucun son dans cette langue, liste entière : %s' % sources.describe(cand))
            _stop_current(settle=True)
            return attempt(cand, at, whole, True)
        if started and dialog.iscanceled():
            state['back'] = True               # Retour pendant cette vérification : la vidéo s'arrête aussi
            if _still_mine():
                clear_loading()
                _abandon_opening(path=direct, target=target)
            return False
        if started and at and _ends_before(at, dialog.iscanceled):
            # Clip « fichier supprimé » ou première moitié du film : l'endroit à reprendre n'y est pas. Un
            # saut l'aurait finie aussitôt, sans un mot, et chaque nouveau clic aurait fait pareil.
            kodi.log('Vidéo de %d s, reprise à %d s : pas la bonne (%s)'
                     % (_length(), at, sources.describe(cand)), xbmc.LOGWARNING)
            if _length() < CLIP_MAX:
                mark_bad(work_info.get('key'), cand['path'])
            else:
                state.setdefault('no_middle', []).append(cand)      # rien d'autre ? Elle, depuis le début
            _stop_current(settle=True)
            return missed(cand, began)
        if started:
            hoststats.record(cand, True, time.time() - began)
            kodi.log('Démarrage en %.1f s : %s' % (time.time() - began, sources.describe(cand)))
            return True
        if dialog.iscanceled() or waited.get('stopped'):
            state['back'] = True
            kodi.log('Ouverture arrêtée avec Retour (%.0f s) : %s' % (time.time() - began, sources.describe(cand)))
            clear_loading()                    # l'écran part tout de suite
            kodi.monitor().waitForAbort(0.2)
            _abandon_opening(path=direct, target=target)
            return False
        if xbmc.Player().isPlaying():
            letgo.stop()
        if single and not waited.get('slow'):
            # Liste réduite à une langue refusée : la liste d'origine, sans rien redemander à vStream. (Serveur muet :
            # il se tairait aussi pour celle-là, et le lien suivant attendrait deux fois plus longtemps.)
            kodi.log('Liste à une seule langue refusée, liste entière : %s' % sources.describe(cand))
            done = attempt(cand, at, whole, True)
            if done:
                hoststats.note_plain(cand)
            return done
        if start and waited.get('opened') and not waited.get('slow'):
            # Flux ouvert puis coupé : ce serveur ne sait pas partir du milieu d'une vidéo.
            state.setdefault('no_middle', []).append(cand)
        return missed(cand, began, waited.get('slow'))

    try:
        winner, _ = nextup.try_in_order(candidates, attempt, max_tries,
                                        lambda: dialog.iscanceled() or state.get('back') or state.get('stuck')
                                        or state.get('offline'), on_try)
        if not winner and state.get('no_middle') and not (report or {}).get('returns') and not (
                dialog.iscanceled() or state.get('back') or state.get('stuck') or state.get('offline')):
            # Aucun lien ne part de l'endroit voulu : mieux vaut le début (et la barre) que rien.
            kodi.notify(T(33478) % fmt_time(resume_at), ms=8000)
            if attempt(state['no_middle'][0], 0):
                winner, resume_at = state['no_middle'][0], 0
    finally:
        if report is not None:
            report['cancelled'] = not winner and bool(state.get('back') or dialog.iscanceled())
            for name in ('stuck', 'offline', 'slow'):
                report[name] = not winner and bool(state.get(name))
        dialog.close()
        if not winner:
            clear_loading()                    # (sinon l'écran reste jusqu'à la bonne image)
    if winner:
        if work_info.get('key') and not work_info.get('downgraded_from') and not winner.get('offline'):
            # (une baisse de qualité passagère ne devient pas la source préférée du titre)
            info = dict((k, winner[k]) for k in ('host', 'lang', 'height', 'site', 'hdr', 'audio') if winner.get(k))
            if winner.get('cam'):
                info['cam'] = 1        # version filmée en salle : une box qui les bloque ne la prendra pas
            if winner.get('unsure'):
                info['unsure'] = 1     # rien ne confirme que c'est le bon titre (voir _sure_enough)
                if not (report or {}).get('unsure') and (resume_store().get(work_info['key']) or {}).get(
                        'last_source') != winner['path']:
                    _tell_unsure([winner])         # pas encore dit, et ce lien n'a jamais joué pour ce titre
            # (le dernier qui a joué l'emporte : un torrent retenu avant n'est plus le premier essayé)
            _note(work_info['key'], last_source=winner['path'], last_source_info=info, last_torrent={},
                  **_entry_fields(work_info))
            if not winner.get('unsure'):
                sync.note_link(work_info['key'], winner['path'], info)    # les autres box reliées aussi
            note_pref(work_info, winner)                                # épisode suivant : même genre de lien
        try:
            if resume_at:
                _seek_to(resume_at)
        finally:
            _show_picture()
        return True
    _forget_playing()
    if _still_mine():
        letgo.remember('')
    if not state['resolved']:
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
    return False


def _length():
    """Durée de la vidéo qui joue, en secondes (0 : on ne sait pas)."""
    try:
        return xbmc.Player().getTotalTime()
    except RuntimeError:
        return 0


def _ends_before(position, cancelled=lambda: False, patience=2):
    """La vidéo qui vient de démarrer finit avant l'endroit où ce titre doit reprendre."""
    monitor, end = kodi.monitor(), time.time() + patience
    while not _length():                         # (la durée arrive parfois un peu après l'image)
        if time.time() > end or cancelled() or monitor.waitForAbort(0.1):
            return False
    return 0 < _length() < position


def _show_picture(patience=4):
    """L'écran de chargement s'en va quand la vidéo est en plein écran, pas une demi-seconde avant :
    l'accueil ne clignote plus entre les deux."""
    monitor = kodi.monitor()
    end = time.time() + patience
    while time.time() < end and kodi.HOME.getProperty('raketa.loading.title') and not back_pressed():
        if xbmc.getCondVisibility('Window.IsActive(fullscreenvideo) + !Window.IsVisible(busydialog)') \
                or not xbmc.getCondVisibility('Player.HasMedia'):
            break
        if monitor.waitForAbort(0.15):
            break
    clear_loading()


def _offline():
    """La box n'a plus internet : ni oubli d'un lien, ni mauvaise note d'un hébergeur."""
    from . import network
    return not network.check() and network.problem() != 'date'


def _tell_offline(work_info):
    kodi.log('%s : la box n\'a pas internet, liens gardés' % work_info.get('title', ''), xbmc.LOGWARNING)
    kodi.notify(T(33479), ms=7000)


def _tell_wrong_date(work_info):
    """Rien n'a joué, et la date de la box est fausse : c'est elle qu'il faut corriger. (On cherche et on essaie
    quand même : vStream se passe des certificats, et une date peut rester fausse des mois.)"""
    from . import network
    if network.wrong_date():
        kodi.log('%s : la date de la box est fausse' % work_info.get('title', ''), xbmc.LOGWARNING)
        kodi.notify(T(33556), ms=7000)


def _entry_fields(work_info):
    keep = ('kind', 'title', 'year', 'tmdb', 'show', 'season', 'episode', 'art', 'play_url', 'show_key',
            'anime', 'name', 'plot', 'meta', 'genres')
    return dict((k, work_info[k]) for k in keep if work_info.get(k) not in (None, ''))


def _asks_resume(key):
    """La question « Reprendre ou recommencer ? » sera posée pour ce titre."""
    return bool(key) and kodi.setting_int('resume_mode', 1) == 1 and bool(resume_store().resume_point(key))


def chosen_start(params, key):
    """Départ déjà choisi sur la page du titre (st=…), sans reposer la question « Reprendre ? » :
    « Recommencer » (st=0) part du début, « Continuer » (st=resume) là où l'on s'était arrêté.
    None : rien n'a été choisi, on demande comme d'habitude."""
    start = params.get('st')
    if start == '0':
        return 0
    if start == 'resume':
        return resume_store().resume_point(key) or 0
    return None


# Action d'un clic dans Kodi (Réglages › Médias › Vidéos) : 0 choisir, 1 lire ou reprendre, 5 lire
# du début. Avec 0 et 1, Kodi pose sa propre question « Reprendre à… / Lire du début ».
KODI_ASKS = (0, 1)
KODI_FROM_START = 5


def kodi_answer(argv, handle):
    """Kodi a déjà répondu à « Reprendre ? » avec son propre point de reprise : 'resume' ou 'start'.
    None : Kodi n'a rien demandé, Raketa Flow pose sa question (sinon deux questions de suite).
    - « resume:true » : Kodi reprend (choisi dans sa question, ou réglé pour toujours reprendre) ;
    - « resume:false » sur un titre que Kodi savait reprendre, cliqué dans la fenêtre Vidéos :
      l'utilisateur a choisi « Lire du début » (Kodi passe aussi « resume:false » quand il ne
      demande rien, d'où la vérification du titre cliqué)."""
    if handle is None or handle < 0:               # RunPlugin, PlayMedia du skin : Kodi ne demande rien
        return None
    flag = argv[3] if len(argv) > 3 else ''
    if flag == 'resume:true':
        return 'resume'
    if flag != 'resume:false':
        return None
    try:
        if not xbmc.getCondVisibility('Window.IsActive(videos) + ListItem.IsResumable'):
            return None
        url = (argv[0] or '') + (argv[2] if len(argv) > 2 else '')
        if kodi.label('ListItem.FileNameAndPath') != url:
            return None
        action = (kodi.jsonrpc('Settings.GetSettingValue', {'setting': 'myvideos.selectaction'}) or {}).get('value')
    except Exception as error:                     # jamais bloquant : Raketa Flow demande
        kodi.log('Reprise : %s' % error, xbmc.LOGDEBUG)
        return None
    return 'start' if action in KODI_ASKS + (KODI_FROM_START,) else None


def start_position(params, key, work_info, kodi_resume=None):
    """Départ de la lecture : choisi sur la page du titre, déjà répondu dans la question de Kodi,
    sinon la question « Reprendre ? » de Raketa Flow. None : Retour à la question, rien ne se lance."""
    start = chosen_start(params, key)
    if start is not None:
        return start
    if params.get('st') == 'ask':
        # Lancé par Raketa Flow avec « noresume » depuis la fenêtre Vidéos (Téléchargements › Lire) :
        # Kodi n'a rien demandé, même si l'élément choisi a son point de reprise.
        kodi_resume = None
    if kodi_resume in ('resume', 'start'):
        kodi.log('Reprise : réponse de Kodi (%s), sans deuxième question' % kodi_resume)
        return _saved_resume(key) if kodi_resume == 'resume' else 0
    return _resume_position(key, work_info)


def _resume_position(key, work_info=None):
    """Reprendre (avec l'heure) ou recommencer : au choix."""
    mode = kodi.setting_int('resume_mode', 1)    # 0 toujours reprendre, 1 demander, 2 jamais
    position = resume_store().resume_point(key) if key else 0
    if not position or mode == 2:
        return 0
    if mode == 1:
        choice = _ask_resume(position, (resume_store().get(key) or {}).get('total'), work_info or {})
        if choice is None:
            return None                          # Retour : on ne lance rien
        return position if choice == 'resume' else 0
    return position


def _saved_resume(key):
    """Position retenue, sans question (suite lancée par Elementum pendant une vidéo) ; 0 si aucune
    ou si « ne jamais reprendre »."""
    if not key or kodi.setting_int('resume_mode', 1) == 2:
        return 0
    try:
        return resume_store().resume_point(key) or 0
    except Exception as error:               # jamais bloquant pour la suite
        kodi.log('Reprise : %s' % error, xbmc.LOGDEBUG)
        return 0


def _episode_place(work_info):
    """« Saison 1 · Épisode 5 », « Épisodes spéciaux · Épisode 5 » (saison 0), '' pour un film."""
    season = work_info.get('season')
    if work_info.get('kind') != 'episode' or season in (None, ''):
        return ''
    episode = int(work_info.get('episode') or 0)
    return T(32775) % (int(season), episode) if int(season) else T(33514).replace('%d', str(episode))


def _ask_resume(position, total, work_info):
    """Fenêtre « Reprendre à 1:13 / Reprendre depuis le début » (image, titre, barre de progression)."""
    from .windows import ResumeDialog
    release_click()
    title = work_info.get('show') or work_info.get('title') or ''
    sub = _episode_place(work_info)
    if not sub and work_info.get('year'):
        sub = str(work_info['year'])
    left = ''
    if total and float(total) > position:
        left = T(32776) % max(1, int((float(total) - position) // 60))
    dialog = ResumeDialog.create(title=title, sub=sub, art=work_info.get('art') or {},
                                 resume_label=T(32303) % fmt_time(position), restart_label=T(32304),
                                 percent=int(100 * position / float(total)) if total else 0, left=left)
    dialog.doModal()
    choice = dialog.result
    del dialog
    return choice if choice in ('resume', 'restart') else None


# --- Recherche des sources ----------------------------------------------------------------

def _num(value):
    """Numéro pour une adresse : 0 reste 0 (saison des spéciaux), rien reste vide."""
    return '' if value is None else value


def _tmdb_facts(work):
    """Autres titres et saga d'une œuvre, quand un résultat de recherche laisse un doute."""
    from . import direct
    conf = direct.kodi_config()
    if conf:
        conf.hurry(crawler.FACTS_WAIT)
    return crawler.tmdb_facts(work, conf)


def work_from_params(params):
    kind = 'episode' if params.get('k') == 'episode' else 'movie'
    work = crawler.Work(kind, params.get('t', ''), year=params.get('y'), season=params.get('s'),
                        episode=params.get('e'), tmdb=params.get('id'), anime=params.get('an') == '1')
    work.about = lambda: _tmdb_facts(work)
    if kind == 'episode' and work.season is None and work.episode is not None:
        # Spécial (saison 0) gardé avant la 2.24 : sa saison manquait dans l'adresse, plus rien n'était trouvé.
        work.season = 0
    key = store.work_key(kind, work.title, work.year, work.tmdb, work.season, work.episode)
    info = {
        'key': key, 'kind': kind, 'title': work.title, 'year': work.year, 'tmdb': work.tmdb,
        'show': work.title if kind == 'episode' else '', 'season': work.season, 'episode': work.episode,
        'anime': params.get('an') == '1',
        'play_url': catalog.plugin_url(a='play', k=kind, id=work.tmdb, t=work.title, y=work.year or '',
                                       s=_num(work.season), e=_num(work.episode), an=params.get('an', '')),
        'show_key': store.work_key('movie', work.title, None, work.tmdb) if kind == 'episode' else '',
    }
    if kind == 'episode':
        info['title'] = '%s S%02dE%02d' % (work.title, work.season or 0, work.episode or 0)
        info['subtitle'] = T(32305) % (work.season or 0, work.episode or 0)
    return work, info


def rerank(cached, voice=''):
    """Liens gardés en cache, classés avec les réglages d'AUJOURD'HUI (langue, qualité, versions
    filmées en salle changées depuis) ; les liens morts restent à la fin. Vide : nouvelle recherche."""
    try:
        ranked, _ = sources.rank(cached, prefs_from_settings(voice))
    except Exception as error:
        kodi.log('Classement du cache : %s' % error, xbmc.LOGWARNING)
        return cached
    ranked = [dict((k, v) for k, v in c.items() if k != 'score_key') for c in ranked]
    return linkcheck.reorder(ranked)[0]


def find_ranked(work, key, progress=lambda text, pct: None, should_stop=lambda: False, check=True,
                fresh=False, same_site=False, voice=''):
    """Sources classées d'une œuvre : cache (préparé à l'avance) ou recherche dans vStream.

    fresh : refaire la recherche même si le cache est encore valable (lecture instantanée).
    same_site : préparation de l'épisode suivant ; on a le temps de rechercher si le cache date d'avant
    un changement de site.
    voice : langue voulue pour cette fois (« Autre langue… ») ; la liste gardée est complétée, pas remplacée."""
    cache, aimed = source_cache(), bool(voice)
    cached = cache.get(key, SOURCES_MAX_AGE) if key and not fresh else None
    pref = show_pref({'show_key': _show_key_of_work(work), 'key': key})
    voice = pref['voice'] = voice or pref.get('voice', '')
    near = pref.get('site', '') if pref.get('kind') == 'link' else ''
    before = None
    if cached and same_site and near and cached.get('near') != near \
            and not any(linkpref.same_site(c.get('site'), pref) for c in cached.get('ranked') or []):
        kodi.log('%s : recherche refaite, sur le site de l\'épisode en cours' % work.title)
        before, cached = cached, None
    if cached and cached.get('voice', '') != voice and not any(
            linkpref.speaks(c.get('lang'), voice or voices.FRENCH) is not False for c in cached.get('ranked') or []):
        before, cached = cached, None        # langue choisie après cette recherche (ou par un autre profil), et
        #                                      aucun de ses liens ne l'a
    if cached and cached.get('ranked'):
        # Sources signalées « Mauvaise source » (ici ou sur une autre box) : jamais reprises, quel
        # que soit le chemin (lecture, suite préparée, changement de qualité, reconnexion).
        ranked = without_bad(rerank(cached['ranked'], voice), key)
        if ranked:
            kodi.log('%s : %d sources en cache' % (work.title, len(ranked)))
            return linkpref.same_kind_first(ranked, pref), cached.get('results', []), cached.get('dropped', 0), True
    def search_progress(text, pct):
        # La recherche (5 à 90 %) occupe le début de la barre ; la vérification et les essais, la fin.
        progress(text, min(SEARCH_SHARE, int(pct * SEARCH_SHARE / 90.0)))

    ranked, results, dropped = crawler.find_sources(work, kodi.list_directory, prefs_from_settings(voice),
                                                    should_stop=should_stop, progress=search_progress,
                                                    texts=(T(32322), T(32323), T(32935), T(32325)),
                                                    near=pref if near else None)
    if not ranked and before:
        # Rien cette fois (réseau, vStream) : les liens déjà prêts d'un autre site servent encore.
        ranked = without_bad(rerank(before.get('ranked') or [], voice), key)
        return linkpref.same_kind_first(ranked, pref), before.get('results', []), before.get('dropped', 0), True
    ranked = linkpref.same_kind_first(ranked, pref)      # ceux qui seront essayés d'abord : vérifiés d'abord
    if check and ranked and kodi.setting_bool('check_links', True) and not should_stop():
        progress(T(32306), SEARCH_SHARE + 3)
        linkcheck.check_all(ranked[:CHECK_TOP], budget=5.0, online=lambda: not _offline())
        ranked, dead = linkcheck.reorder(ranked)
        kodi.log('%s : %d liens morts repoussés' % (work.title, dead))
    if ranked and key and not should_stop() and not ranked[0].get('unsure'):
        # (une recherche interrompue n'est pas gardée : elle serait incomplète et non vérifiée ; un titre
        # incertain non plus : il ne sert qu'à ce lancement)
        slim = [dict((k, v) for k, v in c.items() if k != 'score_key') for c in ranked[:40]]
        old = cache.get(key, SOURCES_MAX_AGE) if aimed else None
        if old:
            # (à la fin : après une coupure ou « Mauvaise source », l'ordre gardé décide du lien suivant)
            kept = old.get('ranked') or []
            paths = set(c.get('path') for c in kept)
            cache.put(key, dict(old, ranked=kept + [c for c in slim if c['path'] not in paths]))
        elif not aimed:
            cache.put(key, {'ranked': slim, 'dropped': dropped, 'near': near, 'voice': voice,
                            'results': [{'label': r.get('label', ''), 'path': r.get('path', '')} for r in results[:6]]})
    return linkpref.same_kind_first(without_bad(ranked, key), pref), results, dropped, False


# --- Recherche en arrière-plan ---------------------------------------------------------------
# Retour pendant la recherche des liens : elle continue, une petite barre l'indique, et le titre
# se lance dès qu'il est prêt. Choisir un autre titre entre-temps : « lire après » ou « maintenant ».

BG_TITLE, BG_TOKEN, BG_BEAT = 'raketa.bg.title', 'raketa.bg.token', 'raketa.bg.beat'
LAST_REQUEST = 'raketa.play.request'      # heure de la dernière demande de lecture
ASKING = 'raketa.play.asking'             # la question « Lire après / maintenant » est ouverte
DECIDING = 'raketa.play.deciding'         # heure d'un clic dont on ne sait pas encore ce qu'il devient
DECIDE_MAX = 10                           # s : au-delà, ce lancement-là a été tué
BG_ALIVE = 60          # sans signe de vie depuis 60 s, la recherche est considérée terminée
USER_WAIT = 120        # temps maximum laissé à l'utilisateur pour finir ce qu'il fait à l'écran


def background_search():
    """Titre en cours de recherche en arrière-plan, sinon ''."""
    title = kodi.HOME.getProperty(BG_TITLE)
    try:
        beat = float(kodi.HOME.getProperty(BG_BEAT) or 0)
    except ValueError:
        beat = 0
    return title if title and time.time() - beat < BG_ALIVE else ''


def _deciding():
    """Un autre titre vient d'être cliqué : son lancement n'a pas encore dit s'il part, attend son tour ou non."""
    try:
        return abs(time.time() - float(kodi.HOME.getProperty(DECIDING) or 0)) < DECIDE_MAX
    except ValueError:
        return False


def _decided():
    """Ce clic-ci sait ce qu'il devient. (Un clic plus récent, encore indécis, garde sa marque.)"""
    if kodi.HOME.getProperty(DECIDING) == _LAUNCH.get('deciding'):
        kodi.HOME.clearProperty(DECIDING)


def _asked_since(since, sleep=None):
    """Un autre titre a été demandé depuis (heure du passage en arrière-plan). Un clic à la même demi-seconde que
    la fin de la recherche : on attend d'en savoir plus, sinon elle lui prenait l'écran et il était perdu."""
    sleep = sleep or kodi.monitor().waitForAbort
    for _ in range(USER_WAIT * 10):                  # (_deciding finit de lui-même ; la question, à la réponse)
        if not (_deciding() or kodi.HOME.getProperty(ASKING)) or sleep(0.1):
            break
    try:
        return float(kodi.HOME.getProperty(LAST_REQUEST) or 0) > since
    except ValueError:
        return False


def stop_background_search():
    """La recherche en arrière-plan s'arrête : elle ne lancera rien."""
    kodi.HOME.setProperty(BG_TOKEN, 'stop')
    kodi.HOME.clearProperty(BG_TITLE)
    kodi.HOME.clearProperty(BG_BEAT)


def _end_background(token):
    if kodi.HOME.getProperty(BG_TOKEN) == token:
        for name in (BG_TITLE, BG_TOKEN, BG_BEAT):
            kodi.HOME.clearProperty(name)


def _wait_for_user(token, wait=USER_WAIT, sleep=None):
    """Recherche finie en arrière-plan : on attend que l'utilisateur ait fini sa question ou sa fenêtre
    (sinon l'écran de lecture passerait devant et prendrait son clic). False s'il a choisi « Lire maintenant »."""
    sleep = sleep or kodi.monitor().waitForAbort
    end = time.time() + wait
    while time.time() < end:
        if kodi.HOME.getProperty(BG_TOKEN) != token:
            return False
        if not kodi.HOME.getProperty(ASKING) and not _deciding() \
                and not xbmc.getCondVisibility('System.HasActiveModalDialog'):
            return True
        kodi.HOME.setProperty(BG_BEAT, str(time.time()))
        if sleep(0.3):
            return False
    return kodi.HOME.getProperty(BG_TOKEN) == token


def _queue_work(work_info, front=False):
    from . import lists
    entry = lists.make_entry(work_info['kind'], work_info['title'], work_info['play_url'],
                             work_info.get('tmdb'), work_info.get('year'), work_info.get('art'))
    lists.queue_entry(entry, front=front)
    return len(lists.lists().queue())


def _while_searching(handle, work_info):
    """Un autre titre est en recherche en arrière-plan : lire celui-ci après, ou tout de suite.

    Renvoie True si la lecture demandée doit continuer maintenant."""
    busy = background_search()
    if not busy:
        return True
    if kodi.HOME.getProperty(BG_TOKEN).rsplit('@', 1)[0] == work_info['key']:
        # Le même titre : sa recherche continue et le lancera. La question proposait de le lire après
        # lui-même, ou de jeter la recherche déjà faite.
        _fail(handle, None)
        kodi.notify(T(32444) % busy)
        return False
    kodi.HOME.setProperty(ASKING, '1')
    try:
        choice = xbmcgui.Dialog().select(T(32448) % busy, [T(32449) % busy, T(32450)])
    finally:
        kodi.HOME.clearProperty(ASKING)
    if choice == 1:
        stop_background_search()
        return True
    _fail(handle, None)
    if choice == 0:
        kodi.notify(T(32429) % (work_info['title'], _queue_work(work_info)))
    return False


def _play_queue_head():
    """Le titre attendu n'a rien donné : on passe au suivant de la file, s'il y en a un."""
    head = _queued_upcoming()
    if head:
        play_url(head['url'])


_PREVIEWS = []          # bande-annonce de la recherche en cours (arrêtée même si la recherche plante)


def play_work(handle, params, kodi_resume_flag=False, manual=False, resume_at=None, skip_link=None):
    """Lecture en un clic ; l'écran de chargement est toujours retiré, même en cas d'erreur.
    resume_at : déjà choisi (reprendre ou non) : la question n'est pas reposée.
    skip_link : lien retenu qui vient d'échouer : pas réessayé dans la foulée."""
    if not new_launch(clicked=True):
        kodi.log('Retour avant le lancement : rien ne part')
        release_click()
        _fail(handle, None)
        _LAUNCH['id'] = ''
        return
    _LAUNCH['deciding'] = '%.3f' % time.time()
    kodi.HOME.setProperty(DECIDING, _LAUNCH['deciding'])
    # (Kodi peut remplacer les fichiers de Raketa Flow en pleine recherche : rien à charger à ce moment-là)
    later.load(*LATE + ('links', 'downloads', 'details', 'store'))
    try:
        if params.get('a') == 'page_play':
            params = _page_target(params)
        if params is not None:
            _play_work(handle, params, kodi_resume_flag, manual, resume_at, skip_link)
        else:
            _fail(handle, T(32307))
    finally:
        _decided()
        release_click()
        while _PREVIEWS:
            preview = _PREVIEWS.pop()
            if not preview.done.is_set():
                try:
                    preview.stop()             # la recherche a planté : la bande-annonce ne reste pas
                except Exception as error:
                    kodi.log('Bande-annonce : %s' % error, xbmc.LOGWARNING)
        clear_loading()
        _LAUNCH['id'] = ''
        job, TorrentPrefetch._current = TorrentPrefetch._current, None
        if job:
            job.stop()                     # torrents préparés pour rien : Burst s'arrête


def _page_target(params):
    """Bouton « Lecture » de la page d'un titre, pressé avant que la page sache quoi lancer (petite box) :
    paramètres du même lancement (épisode à reprendre, suivant, ou le premier), ou None."""
    from . import episodes, titlepage
    buttons = titlepage.play_buttons(params, resume_store().all(), episodes.next_for)
    return dict(parse_qsl(urlsplit(buttons[0]['url']).query)) if buttons else None


def _play_work(handle, params, kodi_resume_flag=False, manual=False, resume_at=None, skip_link=None):
    """Point d'entrée « a=play » : un film ou un épisode demandé depuis le catalogue."""
    work, work_info = work_from_params(params)
    from . import downloads
    if params.get('air') and not manual and not downloads.local_file(work_info.get('key')):
        # (téléchargé : il est sorti, quoi que dise l'heure de la box)
        from . import episodes
        day = episodes.coming_day(params['air'])
        if day:                                    # pas encore sorti : dit tout de suite, sans chercher
            kodi.log('%s : sort le %s' % (work_info.get('title', ''), day))
            _fail(handle, T(33483) % kodi.short_day(day))
            return
    _gather_details(work_info)
    _complete_details(work_info)
    _find_imdb(work_info)
    kodi.HOME.clearProperty('raketa.slow_told')
    key = work_info['key']

    local = None if manual else downloads.local_file(key)
    if local and local in bad_sources(key):
        local = None                           # signalé « Mauvaise source » : la recherche en ligne
    # (pendant une mise à jour de vStream, Kodi ne le voit plus : un titre téléchargé n'en a pas besoin)
    if not local and not kodi.has_addon(vstream.ADDON_ID):
        _fail(handle, T(32307))
        return
    if not manual and not _while_searching(handle, work_info):
        return
    kodi.HOME.setProperty(LAST_REQUEST, '%.3f' % time.time())
    _decided()
    if resume_at is None:
        resume_at = start_position(params, key, work_info, kodi_resume_flag)
    if resume_at is None:
        _fail(handle, None)
        return

    if local:
        # Titre téléchargé : lecture depuis le fichier (box ou clé USB), même sans internet.
        set_loading(work_info, T(33067))
        cand = {'path': local, 'host': T(33068), 'offline': True}
        outcome = {}
        if play_candidates(handle, [cand], work_info, resume_at, stop_first=handle is None or handle < 0,
                           report=outcome):
            return
        if outcome.get('cancelled'):
            # Retour pendant l'ouverture du fichier : pas de recherche en ligne derrière.
            if handle is not None and handle >= 0:
                _hide_kodi_failure()
            clear_loading()
            return
        kodi.log('%s : fichier téléchargé illisible, recherche en ligne' % work.title)
        if handle is not None and handle >= 0:
            _hide_kodi_failure()
            handle = -1
        if not kodi.has_addon(vstream.ADDON_ID):
            clear_loading()
            _fail(handle, T(32307))
            return

    saved = resume_store().get(key) or {}
    remembered = saved.get('last_source')
    remembered_info = saved.get('last_source_info') or {}
    shared = None
    if not remembered and not manual and not saved.get('last_torrent'):
        # Trouvé par une autre box reliée : pas de recherche. Jamais devant le torrent que cette
        # box a choisi en dernier (il relançait l'ancien lien partagé à la place).
        shared = _shared_link(key, show_pref(work_info))
        if shared:
            remembered, remembered_info = shared['path'], shared['info']
    tried = None
    if remembered and skip_link and remembered == skip_link:
        tried, remembered = remembered, None       # trop lent à l'instant : la recherche, sans le refaire
    if remembered and source_id(dict(remembered_info, path=remembered)) in bad_sources(key):
        # Signalé « Mauvaise source » (ici ou sur une autre box) : jamais relancé tout seul.
        kodi.log('%s : lien retenu signalé mauvais, recherche' % work.title)
        remembered = None
    if remembered and not shared and not _sure_enough(saved):
        kodi.log('%s : lien au titre non confirmé, à peine regardé : recherche' % work.title)
        remembered = None
    if remembered and not shared and not _allowed_here(remembered_info):
        # Réglages changés depuis (qualité maximale baissée, versions filmées en salle refusées…).
        kodi.log('%s : lien retenu plus permis par les réglages, recherche' % work.title)
        remembered = None
    if remembered and kodi.setting_bool('remember_source', True) and not manual \
            and kodi.setting_bool('autoplay', True):
        # Le lien qui a marché la dernière fois (ici ou sur une autre box) part tout de suite.
        cand = _kept_candidate(remembered_info, remembered)
        cand.setdefault('host', T(32308))
        set_loading(work_info, T(33345) if shared else T(32324))
        outcome = {}
        if play_candidates(handle, [cand], work_info, resume_at, stop_first=handle is None or handle < 0,
                           report=outcome):
            if shared:
                kodi.log('%s : lien d\'une autre box, lancé sans recherche' % work.title)
            return
        if outcome.get('cancelled'):
            if handle is not None and handle >= 0:
                _hide_kodi_failure()
            return                             # Retour : le lien n'a pas échoué, il reste retenu
        if outcome.get('offline') or outcome.get('stuck'):
            if handle is not None and handle >= 0:
                _hide_kodi_failure()
            clear_loading()
            if outcome.get('offline'):
                _tell_offline(work_info)
            else:
                kodi.notify(T(33418), ms=7000)
            return                             # rien ne dit que le lien est mort : il reste retenu
        kodi.log('%s : le lien %s %s, nouvelle recherche'
                 % (work.title, 'partagé' if shared else 'mémorisé',
                    'est trop lent' if outcome.get('slow') else 'ne marche plus'))
        tried = remembered
        if outcome.get('slow'):
            pass                               # lent aujourd'hui, pas mort (remplacé si un autre joue)
        elif shared:
            sync.drop_link(key, remembered)   # les autres box ne l'essaieront plus
        else:
            _note(key, last_source='', last_source_info={})
        if handle is not None and handle >= 0:
            _hide_kodi_failure()
            handle = -1                    # Kodi a déjà eu sa réponse : la suite lance elle-même
    known = None
    if not remembered and not tried and not manual and kodi.setting_bool('autoplay', True):
        mine = _known_torrent(work_info, shared_too=False)
        if mine and kodi.setting_int('elementum_fallback', 0) != 2:
            known = mine                        # déjà lu ici en torrent (animés surtout) : sans recherche
        elif kodi.setting_int('elementum_fallback', 0) == 0:
            known = _shared_torrent_first(work_info)
    if known:
        # Ce titre a déjà joué en torrent (ici, ou sur une autre box quand vStream n'avait rien) :
        # tout de suite, sans recherche. S'il ne démarre plus, la recherche normale suit.
        quick = {}
        if try_elementum(handle, work_info, resume_at, state=quick, search=False, asked=bool(known.get('mine'))):
            return
        if quick.get('told'):
            if not quick.get('resolved'):
                _fail(handle, '')              # Kodi attend encore sa réponse
            return                             # Retour pendant l'essai
        if quick.get('resolved'):
            handle = -1
    candidates = []

    set_loading(work_info, T(32309), measure=True)   # (et débit mesuré en direct, en arrière-plan)
    dialog = _Progress()
    dialog.create(kodi.NAME, T(32310) % work_info['title'])
    bg = {'on': False, 'bar': None, 'handle': handle, 'token': '%s@%.3f' % (key, time.time())}
    bg_lock = threading.Lock()
    searching = threading.Event()

    def release_kodi():
        """Avant la bande-annonce : Kodi attend encore notre réponse pour le film. Une lecture lancée
        pendant cette attente s'imbrique dans la sienne (et Kodi peut planter) : on lui répond
        « rien pour l'instant », puis Raketa Flow lance lui-même le film. False : plus de bande-annonce."""
        with bg_lock:
            if bg['on'] or bg.get('closed'):
                return False
            released = bg['handle'] is not None and bg['handle'] >= 0
            if released:
                xbmcplugin.setResolvedUrl(bg['handle'], False, xbmcgui.ListItem())
                bg['handle'] = -1
        if released:
            _settle_kodi_failure()
        return not bg['on'] and not bg.get('closed')

    preview = trailer.Trailer(work_info, before_play=release_kodi)   # à droite du résumé pendant la recherche
    _PREVIEWS.append(preview)
    preview.start()
    TorrentPrefetch.start_for(work_info)         # box puissante : torrents cherchés en même temps
    search_began = time.time()

    def to_background():
        """Retour pendant la recherche : la fenêtre se ferme, la recherche continue.

        Tout est prêt (barre, jeton) avant que bg['on'] ne passe à True : les autres fils ne voient
        jamais un état à moitié fait (recherche arrêtée à tort, barre absente)."""
        with bg_lock:
            if bg['on'] or bg.get('closed'):
                return
            preview.stop(wait=False, left=True)   # Retour répond tout de suite ; arrêtée avant toute vraie lecture
            dialog.close()
            clear_loading()
            if bg['handle'] is not None and bg['handle'] >= 0:
                xbmcplugin.setResolvedUrl(bg['handle'], False, xbmcgui.ListItem())
                _hide_kodi_failure()
                bg['handle'] = -1
            bar = kodi.Bar(kodi.NAME, T(32444) % work_info['title'])
            kodi.HOME.setProperty(BG_TITLE, work_info['title'])
            kodi.HOME.setProperty(BG_TOKEN, bg['token'])
            kodi.HOME.setProperty(BG_BEAT, str(time.time()))
            bg['since'] = time.time()
            bg['bar'] = bar
            bg['on'] = True
        kodi.log('%s : recherche des liens en arrière-plan' % work.title)

    def watch_back():
        # Un site lent peut bloquer la recherche 10 s : Retour doit répondre tout de suite.
        turn = 0
        while searching.is_set() and not bg['on']:
            turn += 1
            if turn % 20 == 0:
                loading_beat()         # (vStream peut attendre un site muet 40 s : l'écran de chargement reste)
            if dialog.iscanceled():
                if kodi.setting_int('back_search', 0) == 0:
                    to_background()
                else:
                    # « Annuler la recherche » : la bande-annonce s'efface, et la télécommande répond, sans
                    # attendre que la recherche s'en rende compte.
                    preview.stop(wait=False, left=True)
                    dialog.close()
                return
            moved = shown.drift()
            if moved is not None and searching.is_set() and not bg['on']:
                set_progress(shown.text, moved, shown.step())
            time.sleep(0.25)

    def stopped():
        if bg['on']:
            if kodi.HOME.getProperty(BG_TOKEN) != bg['token']:
                return True            # « Lire maintenant » un autre titre : on s'arrête
            kodi.HOME.setProperty(BG_BEAT, str(time.time()))
            return False
        if dialog.iscanceled():
            if kodi.setting_int('back_search', 0) == 0:
                to_background()
                return False
            return True
        return False

    def progress(text, pct):
        if bg.get('closed'):
            return                     # recherche rendue : plus rien à afficher
        stopped()                      # Retour pressé : arrière-plan tout de suite
        if pct > SEARCH_SHARE:
            preview.stop(wait=False)   # liens trouvés : la bande-annonce s'efface pendant leur vérification
        pct = shown.told(text, pct)
        set_progress(text, pct, shown.step())
        bar = bg['bar']
        if bg['on'] and bar:
            bar.update(pct, kodi.NAME, T(32444) % work_info['title'])
        elif not bg['on']:
            dialog.update(pct, text)

    shown = SearchPct()
    searching.set()
    back_watch = threading.Thread(target=watch_back)
    back_watch.daemon = True
    back_watch.start()
    work.last_resort = True            # seulement ici : ni préparation, ni téléchargement avec un titre court
    try:
        ranked, results, dropped, _ = find_ranked(work, key, progress, stopped)
        preview.stop(wait=False)                   # (liens non vérifiés, ou aucun : elle s'efface dès maintenant)
        ranked = without_bad(ranked, key)          # sources signalées « mauvaises » pour ce titre
        kodi.log('%s : recherche des liens en %.1f s' % (work.title, time.time() - search_began))
        cancelled = stopped()
        if bg['on'] and not cancelled:
            cancelled = not _wait_for_user(bg['token'])
    finally:
        searching.clear()
        if getattr(dialog, 'back', False):
            dialog.close()             # Retour : la télécommande répond avant la fin du fondu de la bande-annonce
        preview.stop()                 # avant la vraie vidéo (jamais les deux à la fois)
        with bg_lock:
            bg['closed'] = True
        if bg['bar']:
            bg['bar'].close()
        dialog.close()
        _end_background(bg['token'])
    handle = bg['handle']
    if cancelled:
        clear_loading()
        _fail(handle, None)
        return
    candidates += [c for c in ranked if c['path'] != tried]
    kodi.log('%s : %d résultats, %d sources, %d écartées' % (work.title, len(results), len(ranked), dropped))
    if bg['on']:
        if _asked_since(bg['since']) or xbmc.Player().isPlayingVideo():
            # Un autre titre a été demandé (ou une vidéo, une chaîne joue) entre-temps : pas deux
            # lectures à la fois, ni Elementum par-dessus. Celui-ci passe en tête de la file « À suivre ».
            _queue_work(work_info, front=True)
            kodi.notify(T(32446) % work_info['title'], ms=5000)
            return
        new_launch()                           # l'écran de chargement et la vidéo sont de nouveau à lui
        if not candidates and _offline():
            _tell_offline(work_info)
            return
        if not candidates:
            told = {}                          # (Retour pendant la mise en mémoire : on s'arrête là)
            if not try_elementum(-1, work_info, resume_at, state=told) and not told.get('told'):
                kodi.notify(T(32447) % work_info['title'], ms=5000)
                _note_without_link(key)        # (s'il est encore dans la file : pas relancé en boucle)
                _play_queue_head()
            return
        kodi.notify(T(32445) % work_info['title'])
        set_loading(work_info, T(32301))
    if not candidates and _offline():
        # Pas d'internet : ni recherche de torrents (« faux torrents »), ni liste vide à choisir.
        clear_loading()
        _fail(handle, None)
        _tell_offline(work_info)
        return
    if not candidates and not manual:
        _tell_wrong_date(work_info)
        clear_loading()
        state = {}
        if try_elementum(handle, work_info, resume_at, state=state):
            return
        if not state.get('resolved'):
            _fail(handle, None)
        if not _launch_after_queued(params.get('queued'), state) and not state.get('told'):
            offer_manual(work, ranked, work_info, resume_at)
        return
    if manual or not kodi.setting_bool('autoplay', True):
        clear_loading()
        _fail(handle, None)
        _tell_unsure(candidates)
        offer_manual(work, ranked, work_info, resume_at)
        return
    outcome = {}
    if candidates[0].get('unsure') and work.kind != 'episode':
        # Les sites n'ont écrit que « Vaiana », ou « Le Roi lion » sans année : un torrent (trouvé par le numéro
        # TMDB du film) passe devant.
        clear_loading()
        state = {}
        if try_elementum(handle, work_info, resume_at, state=state):
            return
        if state.get('resolved'):
            handle = -1
        if state.get('told') and not state.get('fakes'):
            if not state.get('resolved'):
                _fail(handle, None)            # Retour, ou pas encore sorti : rien d'autre
            return
        outcome['torrents'] = True             # (pas une deuxième recherche de torrents ensuite)
        outcome['unsure'] = True
        kodi.log('%s : rien ne confirme « %s »' % (work.title, candidates[0]['unsure']))
        set_loading(work_info, T(32301))
        _tell_unsure(candidates)
    if not play_candidates(handle, candidates, work_info, resume_at, stop_first=handle is None or handle < 0,
                           report=outcome):
        _after_all_tried(work, ranked, work_info, resume_at, outcome)


def _tell_unsure(candidates):
    """Titre que rien ne confirme (« Vaiana » seul, « Le Roi lion » sans année) : à l'utilisateur de voir si
    c'est le bon."""
    written = candidates[0].get('unsure') if candidates else None
    if isinstance(written, str):                 # (1 : lien retenu d'un titre déjà accepté, plus rien à dire)
        kodi.notify(T(33515).replace('%s', written), ms=7000)


def _after_all_tried(work, ranked, work_info, resume_at, outcome):
    """Aucune source n'a joué. Retour pendant les essais : rien de plus (ni Elementum ni liste de
    choix). Kodi resté occupé par un hébergeur : les sources restent gardées, on le dit."""
    if outcome.get('cancelled'):
        clear_loading()
        return
    if outcome.get('stuck'):
        clear_loading()
        kodi.notify(T(33418), ms=7000)
        return
    if outcome.get('offline'):
        clear_loading()
        _tell_offline(work_info)
        return
    _tell_wrong_date(work_info)
    _all_failed(work, ranked, work_info, resume_at, outcome.get('torrents'))


def _all_failed(work, ranked, work_info, resume_at, searched=False):
    """Aucune source n'a démarré : Elementum (selon le réglage), sinon le choix à la main."""
    source_cache().put(work_info['key'], {'ranked': []})   # sources usées : nouvelle recherche la prochaine fois
    clear_loading()
    state = {}
    if not searched and (try_elementum(-1, work_info, resume_at, state=state) or state.get('told')):
        return                         # (searched : torrents déjà cherchés avant ces sources)
    torrent = elementum_url(work_info) and kodi.setting_int('elementum_fallback', 0) == 2
    options = [T(32312), T(32313)] + ([T(32923)] if torrent else []) + [T(32314)]
    choice = xbmcgui.Dialog().select(T(32311), options)
    if choice == 0:
        offer_manual(work, ranked, work_info, resume_at)
    elif choice == 1:
        _open_vstream_search(work)
    elif torrent and choice == 2:
        try_elementum(-1, work_info, resume_at, asked=True, state={})   # Retour : le torrent reste


# --- Elementum quand vStream ne trouve rien ----------------------------------------------------

def elementum_url(work_info):
    """Adresse de lecture d'Elementum pour l'œuvre (None sans Elementum ou sans id TMDB).

    Route « /play » : Elementum choisit toujours seul (les routes « library/…/play » figent ce
    choix au démarrage d'Elementum et peuvent ouvrir sa liste de sources)."""
    if not kodi.has_addon(ELEMENTUM_ID):
        return None
    from . import lgtorrent
    if not lgtorrent.torrents_ok():       # TV LG : Elementum pas (encore) vérifié sur cette TV
        return None
    return torrents.direct_url(work_info)


def _elementum_version():
    try:
        return xbmcaddon.Addon(ELEMENTUM_ID).getAddonInfo('version')
    except RuntimeError:
        return ''


def _released_date(work_info):
    """Date de sortie TMDB d'un film (fiche gardée en cache) : pour ne pas chercher un film
    pas encore sorti, dont tous les « torrents » sont faux."""
    if work_info.get('kind') == 'episode' or work_info.get('released'):
        return work_info.get('released', '')
    try:
        from . import suggest
        work_info['released'] = suggest.details_for('movie', work_info.get('tmdb')).get('released', '')
    except Exception as error:          # pas de réseau : on cherche quand même
        kodi.log('Date de sortie : %s' % error, xbmc.LOGDEBUG)
    return work_info.get('released', '')


class TorrentPrefetch(object):
    """Box puissante : la liste des torrents est demandée à Elementum PENDANT la recherche vStream.
    Si vStream ne trouve rien (ou que ses liens sont morts), les torrents sont déjà là : plus
    d'une à deux minutes gagnées. Jamais sur une petite box (Burst prend réseau et processeur).
    Pas de xbmc.Monitor ici (fil de courte durée) : de simples pauses."""

    _current = None

    def __init__(self, work_info):
        self.key = work_info.get('key')
        self.work_info = dict(work_info)
        self.done = threading.Event()
        self.cancel = threading.Event()
        self.result = None

    @classmethod
    def start_for(cls, work_info):
        if not _prefetch_wanted(work_info):
            return None
        job = cls(work_info)
        cls._current = job
        worker = threading.Thread(target=job._run)
        worker.daemon = True
        worker.start()
        kodi.log('%s : torrents préparés en parallèle' % work_info.get('title', ''))
        return job

    @classmethod
    def take(cls, key):
        job = cls._current
        if job and job.key == key and not job.cancel.is_set():
            cls._current = None
            return job
        return None

    def _run(self):
        from . import perf, setup
        try:
            if not perf._daemon_answers(1):
                return                            # Elementum endormi : il sera réveillé s'il le faut
            if setup.apply_elementum_rules():
                for _ in range(20):               # il relit ses réglages
                    time.sleep(0.5)
                    if self.cancel.is_set() or perf._daemon_answers(1):
                        break
            if not self.cancel.is_set():
                self.result = torrents.fetch(self.work_info, should_stop=self.cancel.is_set)
        except Exception as error:
            kodi.log('Torrents préparés : %s' % error, xbmc.LOGWARNING)
        finally:
            self.done.set()

    def stop(self):
        self.cancel.set()


def _prefetch_wanted(work_info):
    """Une simple préparation : elle ne doit jamais empêcher la recherche des liens."""
    try:
        return _prefetch_allowed(work_info)
    except Exception as error:
        kodi.log('Torrents préparés : %s' % error, xbmc.LOGWARNING)
        return False


def _prefetch_allowed(work_info):
    if kodi.setting_int('elementum_fallback', 0) != 0 or not kodi.setting_bool('torrent_prefetch', True):
        return False
    if not elementum_url(work_info) or not work_info.get('key'):
        return False
    from . import perf, recover
    if perf.light_mode() or recover.safe_mode() or not kodi.has_addon(ELEMENTUM_ID):
        return False
    if torrents.not_released({'kind': work_info.get('kind'), 'released': work_info.get('released')}):
        return False
    return torrents.has_list_mode(_elementum_version())


def _torrent_judge(work_info):
    """Pour torrents.rank : dit si un nom de torrent est bien celui de cette série (crawler.judge_name)."""
    if work_info.get('kind') != 'episode' or not work_info.get('show'):
        return None
    work = crawler.Work('episode', work_info['show'], season=work_info.get('season'), episode=work_info.get('episode'),
                        tmdb=work_info.get('tmdb'), anime=work_info.get('anime'))
    work.about = lambda: _tmdb_facts(work)
    work.ask()

    def judge(name):
        try:
            return crawler.judge_name(work, name)
        except Exception as error:         # un nom bizarre ne doit pas perdre tous les torrents
            kodi.log('Nom de torrent : %s' % error, xbmc.LOGWARNING)
            return ''
    return judge


def _torrent_search(work_info, dialog):
    """Torrents trouvés par Elementum, sur l'écran de recherche de Raketa Flow (la barre avance
    pendant que Burst interroge les sites). None : Elementum ne sait pas les donner en liste."""
    if not torrents.has_list_mode(_elementum_version()):
        return None
    begin = time.time()

    def stop():
        elapsed = time.time() - begin
        pct = SEARCH_SHARE + 2 + int(min(1.0, elapsed / 60.0) * 12)
        dialog.update(set_progress(T(33312), pct, step=2), T(33312))
        return dialog.iscanceled()

    job = TorrentPrefetch.take(work_info.get('key'))
    if job:
        while not job.done.wait(0.5):             # recherche commencée pendant celle de vStream
            if stop():
                job.stop()
                return 'stop'
        if isinstance(job.result, list):
            kodi.log('%s : torrents déjà prêts (%d)' % (work_info.get('title', ''), len(job.result)))
            return job.result
    return torrents.fetch(work_info, should_stop=stop)


def _prepared_torrents(work_info):
    """Torrents classés gardés par une recherche récente (préparation de la suite)."""
    key = work_info.get('key')
    if not key:
        return []
    cached = (source_cache().get(torrent_cache_key(key), SOURCES_MAX_AGE) or {}).get('ranked') or []
    return without_bad(cached, key)


def try_elementum(handle, work_info, resume_at=0, asked=False, state=None, use_shared=True, search=True):
    """Réglage « Si vStream ne trouve rien » : chercher en torrent automatiquement, demander ou jamais.

    Mêmes règles que pour vStream, sans aucune liste de choix : Elementum cherche, Raketa Flow
    classe les torrents (langue, qualité, pas de CAM, pas de faux fichier « .exe » ni d'archive)
    et lance le meilleur, sur son écran de recherche ; s'il ne démarre pas, le suivant.
    Si Kodi attend encore la réponse (handle), il reçoit le premier torrent essayé (pas de
    « Échec de la lecture » pendant que le torrent se prépare)."""
    url = elementum_url(work_info)
    mode = kodi.setting_int('elementum_fallback', 0)
    if not url or (mode == 2 and not asked):
        return False
    if mode == 1 and not asked and not xbmcgui.Dialog().yesno(kodi.NAME, T(32920) % work_info.get('title', '')):
        return False
    title = work_info.get('title', '')
    if torrents.not_released({'kind': work_info.get('kind'), 'released': _released_date(work_info)}):
        kodi.log('%s : pas encore sorti (%s), pas de recherche de torrents' % (title, work_info.get('released')))
        kodi.notify(T(33313) % title, ms=7000)
        _told(state)                               # dit clairement : pas d'autre question
        if state is not None:
            state['nothing'] = True                # (et ce n'est pas un Retour)
        return False
    kodi.log('%s : recherche avec Elementum' % title)
    from . import perf
    set_loading(work_info, T(33312), measure=True)
    dialog = _Progress()
    dialog.create(kodi.NAME, T(33312))
    dialog.update(set_progress(T(32940), SEARCH_SHARE + 1, step=2), T(32940))
    try:
        if not perf.elementum_wake(should_stop=dialog.iscanceled):   # endormi sur une petite box
            clear_loading()
            if dialog.iscanceled():
                _told(state)                       # Retour : l'utilisateur arrête, aucune question
            else:
                kodi.notify(T(32948), ms=5000)
            return False
        try:
            from . import setup
            if setup.apply_elementum_rules():      # langue, qualité, pas de CAM, faux fichiers bloqués
                perf.elementum_settle(should_stop=dialog.iscanceled)   # relit ses réglages
        except Exception as error:
            kodi.log('Règles Elementum : %s' % error, xbmc.LOGWARNING)
        # (retenu ici et partagé par une autre box : le même torrent mort était relancé une fois pour chacun)
        shared = (_untried([_known_torrent(work_info)] if use_shared else [], work_info) or [None])[0]
        prepared = None if shared else _untried(_prepared_torrents(work_info), work_info)
        found = 'shared' if shared else ('prepared' if prepared else _torrent_search(work_info, dialog))
        if dialog.iscanceled() or not _still_mine():
            # Retour pile à la fin de la recherche, ou un autre titre lancé : ni torrent, ni « Aucune source
            # pour… » par-dessus. (Avant close(), qui oublie ce Retour.)
            found = 'stop'
    finally:
        dialog.close()
    if found == 'stop':
        clear_loading()
        _told(state)
        return False
    if found == 'shared':
        # Torrent qui a déjà joué ce titre, ici ou sur une autre box reliée : lancé sans attendre
        # la recherche de Burst.
        kodi.log('%s : torrent %s, sans recherche' % (title, 'retenu' if shared.get('mine') else 'd\'une autre box'))
        if _play_torrents(handle, [shared], work_info, resume_at, state):
            return True
        if state is not None and state.get('told'):
            return False                           # Retour pendant l'essai : on s'arrête là
        _forget_torrent(work_info, shared)
        if handle is not None and handle >= 0:
            _hide_kodi_failure()
            handle = -1                            # Kodi a eu sa réponse avec ce premier torrent
        if not search:
            return False                           # (lancement rapide : la recherche vStream suit)
        return try_elementum(handle, work_info, resume_at, asked=True, state=state, use_shared=False)
    if found is None:
        return _play_torrents(handle, [{'play': url, 'label': ''}], work_info, resume_at, state)
    if found == 'prepared':
        # Torrents déjà cherchés et classés pendant la vidéo (« Suivant », « Changer de source ») :
        # pas une seconde recherche Burst de 2 min pour la même suite.
        kodi.log('%s : %d torrents déjà préparés, sans nouvelle recherche' % (title, len(prepared)))
        if _play_torrents(handle, prepared[:TORRENT_TRIES], work_info, resume_at, state):
            return True
        if state is not None and state.get('told'):
            return False                           # Retour pendant l'essai : on s'arrête là
        source_cache().put(torrent_cache_key(work_info['key']), {'ranked': []})   # usés : vraie recherche
        if handle is not None and handle >= 0:
            _hide_kodi_failure()
            handle = -1
        return try_elementum(handle, work_info, resume_at, asked=True, state=state, use_shared=False)
    pref = show_pref(work_info)
    ranked, rejected, fakes = torrents.rank(found, prefs_from_settings(pref.get('voice', '')), work_info,
                                             _torrent_judge(work_info))
    ranked = without_bad(ranked, work_info.get('key'))     # torrents signalés « mauvais » pour ce titre
    kodi.log('%s : %d torrents, %d gardés, %d écartés dont %d faux fichiers'
             % (title, len(found), len(ranked), rejected, fakes))
    if not ranked:
        clear_loading()
        only_fakes = 0 < fakes == len(found)
        kodi.notify((T(33314) if only_fakes else T(33315)) % title, ms=7000)
        if state is not None:
            # que des faux : rien d'autre à proposer
            state['told'] = state['nothing'] = state['fakes'] = only_fakes
        return False
    slim = [torrent_entry(cand, work_info) for cand in ranked[:20]]
    # Épisode d'une série déjà lue en torrent : la même équipe (et la même langue) d'abord.
    slim = linkpref.same_kind_first(slim, pref, torrent=True)
    tried = [entry for entry in slim if entry not in _untried(slim, work_info)]
    slim = _untried(slim, work_info)
    if not slim:
        kodi.log('%s : ces torrents viennent d\'être essayés, rien d\'autre' % title)
        clear_loading()
        return False
    if work_info.get('key'):
        # Pour « Changer de source » pendant la lecture (et « Mauvaise source » : le suivant).
        source_cache().put(torrent_cache_key(work_info['key']), {'ranked': slim + tried})
    if _play_torrents(handle, slim[:TORRENT_TRIES], work_info, resume_at, state):
        return True
    if not (state is not None and state.get('told')):
        _drop_tried_torrents(work_info, slim[:TORRENT_TRIES] + tried)
    return False


def find_torrents_quiet(work_info, should_stop=lambda: False, progress=lambda pct, text: None, wake=True,
                        full=False):
    """Torrents classés d'un titre, cherchés sans écran (pendant une vidéo) : torrent qui a déjà
    joué ce titre, liste gardée, sinon recherche de Burst. Mêmes règles que try_elementum, puis le
    même genre de torrent que l'épisode précédent d'abord. None : Elementum absent, endormi ou
    trop ancien pour donner une liste ; [] : rien de bon.

    full : « Changer de source » veut les autres torrents aussi, pas seulement celui qui joue déjà
    (titre lancé depuis un torrent retenu ou partagé : la liste ne proposait que lui)."""
    key = work_info.get('key')
    pref = show_pref(work_info)
    known = _known_torrent(work_info)
    cached = (source_cache().get(torrent_cache_key(key), SOURCES_MAX_AGE) or {}).get('ranked') if key else None
    cached = without_bad(cached or [], key)
    if cached or (known and not full):
        rest = [e for e in cached if not known or source_id(e) != source_id(known)]
        return ([known] if known else []) + linkpref.same_kind_first(rest, pref, torrent=True)
    if not elementum_url(work_info) or not kodi.has_addon(ELEMENTUM_ID):
        return None
    if torrents.not_released({'kind': work_info.get('kind'), 'released': _released_date(work_info)}):
        return []
    from . import perf, setup
    progress(2, T(32940))
    if not wake and not perf._daemon_answers(1):
        return None                               # endormi : pas réveillé pendant une vidéo sur une petite box
    if not perf.elementum_wake(should_stop=should_stop) or should_stop():
        return None
    if not torrents.has_list_mode(_elementum_version()):
        return None
    try:
        if setup.apply_elementum_rules():
            perf.elementum_settle(should_stop=should_stop)
    except Exception as error:
        kodi.log('Règles Elementum : %s' % error, xbmc.LOGWARNING)
    begin = time.time()

    def stop():
        progress(5 + int(min(1.0, (time.time() - begin) / 60.0) * 85), T(33312))
        return should_stop()

    found = torrents.fetch(work_info, should_stop=stop)
    if not isinstance(found, list):
        return None
    ranked, rejected, fakes = torrents.rank(found, prefs_from_settings(pref.get('voice', '')), work_info,
                                             _torrent_judge(work_info))
    ranked = without_bad(ranked, key)
    kodi.log('%s : %d torrents, %d gardés (pendant la vidéo)' % (work_info.get('title', ''), len(found), len(ranked)))
    slim = [torrent_entry(cand, work_info) for cand in ranked[:20]]
    if slim and key:
        source_cache().put(torrent_cache_key(key), {'ranked': slim})
    slim = linkpref.same_kind_first(slim, pref, torrent=True)
    if known:
        slim = [known] + [e for e in slim if source_id(e) != source_id(known)]
    return slim


def torrent_entry(cand, work_info):
    """Ce qu'on garde d'un torrent classé : de quoi le relancer et le montrer à l'utilisateur."""
    keep = dict((k, cand.get(k)) for k in ('name', 'provider', 'seeds', 'peers', 'size', 'height', 'lang',
                                          'hash', 'uri') if cand.get(k) not in (None, ''))
    if cand.get('below_min'):
        keep['below_min'] = True       # sous la qualité minimale : jamais remonté par « même genre »
    if cand.get('unsure'):
        keep['unsure'] = cand['unsure']
    keep['play'] = torrents.play_url(cand, work_info)
    keep['label'] = torrents.describe(cand)
    return keep


def torrent_label(entry):
    """« Torrent : 1080p · MULTI · 400 ↑ · 1.9 GB — Film.2026.MULTI.1080p.WEB » (lecteur)."""
    text = T(33322) % (entry.get('label') or 'Elementum')
    if entry.get('name'):
        text += u'  —  ' + entry['name'][:90]
    return text


def _play_torrents(handle, entries, work_info, resume_at=0, state=None):
    """Lance les torrents donnés, dans l'ordre, sur l'écran de Raketa Flow ; le suivant si l'un ne
    donne pas de vidéo. Si Kodi attend encore la réponse (handle), il reçoit le premier."""
    title = work_info.get('title', '')
    if not _LAUNCH['id']:
        new_launch()
    for index, entry in enumerate(entries):
        if (index and not _next_torrent_pause()) or not _still_mine():
            _told(state)
            break                                  # Retour, ou autre titre lancé : pas de torrent suivant
        entry = torrents.lasting(entry, now=True)
        play, label = entry['play'], entry.get('label') or ''
        if not entry.get('mine'):
            _tell_unsure([entry])                 # autre série peut-être (« Titre Quelque chose ») : à vérifier
        if not index and (handle is None or handle < 0):
            _stop_current(settle=True)            # (rien ne joue : sans effet)
        playing_info = dict(work_info, source=play, torrent=entry, source_label=torrent_label(entry))
        remember_elementum(playing_info)           # reconnu quand Elementum relance la lecture
        # Pendant la mise en mémoire, la fenêtre d'Elementum prend l'aspect de l'écran de Raketa
        # Flow (même image, même résumé) : sa barre montre l'avancement.
        set_loading(work_info, T(33316) % label if label else T(33317))
        set_progress(T(33316) % label if label else T(33317), 95, step=3)
        kodi.HOME.setProperty('raketa.loading.pct', '')
        kodi.HOME.setProperty('raketa.loading.torrent', '1')
        watcher = _Watcher()
        kodi.HOME.setProperty(PLAYING_PROPERTY, json.dumps(playing_info))
        item = _listitem(work_info, play, 0)
        letgo.remember('')                          # (le serveur du lien essayé juste avant n'est pas le sien)
        if handle is not None and handle >= 0:
            xbmcplugin.setResolvedUrl(handle, True, item)
            handle = -1
            if state is not None:
                state['resolved'] = True
        else:
            if not kodi.wait_free(60):
                kodi.log('%s : Kodi attend toujours une extension, torrent non lancé' % title, xbmc.LOGWARNING)
                break
            hold_remote(before_play=True)
            watcher.play(play, item)
        waited = {}
        started = _wait_for_torrent(watcher, outcome=waited)
        if not _still_mine():
            _told(state)
            return False                           # un autre titre a été lancé : rien à arrêter
        kodi.HOME.clearProperty('raketa.loading.torrent')
        if not started and back_pressed():
            _abandon_opening()
            waited['stopped'] = True
        if not started and waited.get('stopped'):
            kodi.log('%s : mise en mémoire du torrent arrêtée avec Retour' % title)
            _told(state)
            break                                  # Retour : ni torrent suivant, ni torrent oublié
        if started:
            playing = _playing_file()
            if not torrents.is_video_path(playing):
                # Le torrent annonçait un film mais contient un programme ou une archive.
                kodi.log('%s : fichier qui n\'est pas une vidéo, écarté : %s' % (title, playing), xbmc.LOGWARNING)
                mark_bad(work_info.get('key'), source_id(entry))
                kodi.stop_player()
                kodi.notify(T(33318), ms=6000)
                continue
            remember_torrent(work_info, entry)
            if not entry.get('unsure'):          # (peut-être une autre série : pas envoyé aux autres box)
                sync.note_torrent(work_info.get('key'), torrents.lasting(entry))
            if resume_at and _ends_before(resume_at, back_pressed):
                kodi.notify(T(33478) % fmt_time(resume_at), ms=8000)      # (elle joue depuis le début)
            elif resume_at:
                # Un torrent ne s'ouvre qu'au début : le morceau voulu doit d'abord arriver.
                set_progress(T(33480) % fmt_time(resume_at), 97, step=3)
                _seek_to(resume_at, patience=120)
            clear_loading()
            return True
        _LAUNCH.setdefault('dead', set()).add((work_info.get('key'), source_id(entry)))
        kodi.log('%s : le torrent %d (%s) n\'a pas démarré' % (title, index + 1, label or 'Elementum'))
    clear_loading()
    _forget_playing()
    if _still_mine():
        kodi.HOME.clearProperty(ELEMENTUM_PENDING)     # rien n'est parti : une lecture Elementum plus tard n'est pas ce titre
    return False


def _note(key, **fields):
    """Noté pour ce titre. Une box pleine ne doit arrêter ni la lecture, ni la reprise, ni la recherche d'un
    autre lien : elle le dit (une fois), et la suite se fait."""
    try:
        resume_store().update(key, **fields)
    except (IOError, OSError) as error:
        from . import listing
        listing.box_full(error)


TORRENT_KEEP = ('play', 'label', 'name', 'provider', 'seeds', 'size', 'height', 'lang', 'hash', 'uri', 'unsure')


def remember_torrent(work_info, entry):
    """Torrent qui a joué : relancé tout de suite à la prochaine lecture de ce titre (sans attendre
    vStream ni Burst), comme un lien vStream retenu. Le dernier qui a joué l'emporte."""
    key = work_info.get('key')
    if not key or work_info.get('downgraded_from') or not (entry or {}).get('play'):
        return
    entry = torrents.lasting(entry)
    keep = dict((k, entry[k]) for k in TORRENT_KEEP if entry.get(k) not in (None, ''))
    _note(key, last_torrent=keep, last_source='', last_source_info={}, **_entry_fields(work_info))
    note_pref(work_info, keep, torrent=True)


def _known_torrent(work_info, shared_too=True):
    """Torrent qui a joué ce titre : sur cette box (marqué « mine »), sinon sur une autre box reliée."""
    key = work_info.get('key')
    if key and kodi.setting_bool('remember_source', True):
        try:
            saved = resume_store().get(key) or {}
        except Exception as error:          # fichier illisible : la recherche normale suit
            kodi.log('Torrent retenu : %s' % error, xbmc.LOGWARNING)
            saved = {}
        mine = saved.get('last_torrent') or {}
        if mine.get('play') and _sure_enough(saved, mine) and source_id(mine) not in bad_sources(key) and _allowed_here(mine, 'vo'):
            return dict(mine, mine=True)
    return _shared_torrent(work_info) if shared_too else None


def _drop_tried_torrents(work_info, tried):
    """Torrents essayés qui n'ont pas démarré : retirés de la liste gardée, pour qu'un secours
    (recherche normale, « Si vStream ne trouve rien ») ne les réessaie pas aussitôt (jusqu'à 5 min
    chacun sur une petite box). Les autres torrents de la liste restent."""
    key = work_info.get('key')
    if not key or not tried:
        return
    gone = set(source_id(entry) for entry in tried)
    cached = (source_cache().get(torrent_cache_key(key), SOURCES_MAX_AGE) or {}).get('ranked') or []
    source_cache().put(torrent_cache_key(key), {'ranked': [e for e in cached if source_id(e) not in gone]})


def _untried(entries, work_info):
    """Sans les torrents qui viennent de ne pas démarrer : un torrent retenu mort était relancé dans la liste
    préparée, puis encore après une nouvelle recherche (40 s à 5 min d'attente à chaque fois). Par titre : un pack
    de saison qui n'a pas démarré pour un épisode peut servir au suivant."""
    dead, key = _LAUNCH.get('dead') or (), work_info.get('key')
    return [entry for entry in entries or [] if (key, source_id(entry)) not in dead]


def _forget_torrent(work_info, entry):
    key = work_info.get('key')
    if entry.get('mine'):
        _note(key, last_torrent={})
    else:
        sync.drop_torrent(key, entry.get('play'))


def _told(state):
    """L'utilisateur a eu sa réponse (message clair) ou a arrêté avec Retour : pas d'autre question."""
    if state is not None:
        state['told'] = True


def _playing_file():
    monitor = kodi.monitor()
    for _ in range(20):
        try:
            return xbmc.Player().getPlayingFile()
        except RuntimeError:            # pas encore prêt
            if monitor.waitForAbort(0.2):
                break
    return ''


def _next_torrent_pause(seconds=3):
    """Entre deux torrents : quelques secondes sur l'écran de Raketa Flow, Retour pour arrêter."""
    dialog = _Progress()
    dialog.create(kodi.NAME, T(33319))
    dialog.update(set_progress(T(33319), 95, step=3), T(33319))
    monitor = kodi.monitor()
    try:
        for _ in range(int(seconds * 4)):
            if dialog.iscanceled() or monitor.waitForAbort(0.25):
                return False
        return True
    finally:
        dialog.close()


def elementum_for_next(info, next_info):
    """La suite peut-elle passer par Elementum ? Oui si le titre en cours venait d'Elementum, ou si le
    réglage « Si vStream ne trouve rien » le permet sans question."""
    if not elementum_url(next_info):
        return False
    return elementum_file(info.get('source')) or kodi.setting_int('elementum_fallback', 0) == 0


def elementum_file(path):
    """Lecture servie par Elementum (son adresse plugin:// ou son serveur local sur la box)."""
    path = (path or '').lower()
    return 'plugin.video.elementum' in path or path == 'elementum' or (
        ':65220/' in path and ('127.0.0.1' in path or 'localhost' in path))


def adopted(info):
    """Titre lancé depuis les menus d'Elementum : Raketa Flow le suit, sans adresse pour le relancer."""
    return elementum_file(info.get('source')) and not (info.get('torrent') or {}).get('play')


def menu_torrent(address, info):
    """Titre lancé depuis les menus d'Elementum : de quoi relancer le même torrent après une coupure, {} si on ne
    peut pas. Kodi garde l'adresse de l'élément (« …/play?uri=magnet:… »). Un fichier .torrent de la box, effacé par
    Elementum à l'arrêt, ne se relance pas : une autre version partirait, peut-être dans une autre langue."""
    path = urlsplit(address or '').path
    uri = dict(parse_qsl(urlsplit(address or '').query)).get('uri') or ''
    if '/context/' not in path and uri.startswith(('magnet:', 'http://', 'https://')):
        return {'play': torrents.play_url({'path': address, 'uri': uri}, info), 'uri': uri}
    # (« /movie/438631/play/Dune%20%282021%29 » : là, c'est Elementum qui avait choisi)
    play = elementum_url(info) if re.match(r'/(?:movie/\d+|show/\d+/season/\d+/episode/\d+)/play(?:/|$)', path) else None
    return {'play': play} if play else {}


def remember_elementum(work_info, now=None):
    """Elementum arrête puis relance la lecture quand le torrent est prêt : le titre est retenu
    pour que le lecteur de Raketa Flow (épisode suivant, reprise) le reconnaisse au redémarrage."""
    kodi.HOME.setProperty(ELEMENTUM_PENDING, json.dumps({'at': now or time.time(), 'info': work_info}))
    voices.before_open(work_info)


def elementum_playing(playing_file, now=None):
    """Infos (JSON) d'une lecture Elementum confiée par Raketa Flow, '' sinon."""
    if not elementum_file(playing_file):
        return ''
    try:
        pending = json.loads(kodi.HOME.getProperty(ELEMENTUM_PENDING) or '{}')
    except ValueError:
        pending = {}
    if not pending.get('info') or (now or time.time()) - pending.get('at', 0) > PENDING_MAX_AGE:
        return ''
    kodi.HOME.clearProperty(ELEMENTUM_PENDING)
    return json.dumps(dict(pending['info'], source='elementum'))


def elementum_ids(address):
    """('movie', id) ou ('episode', id de la série, saison, épisode) d'après l'adresse de l'élément d'Elementum, None
    si elle ne le dit pas. L'identifiant TMDB d'un film n'arrive pas jusqu'au lecteur : Elementum l'enlève en
    lançant la vidéo, et aucun film lancé de ses menus n'était suivi (ni reprise, ni « vu »)."""
    from urllib.parse import parse_qsl, urlsplit
    if 'plugin.video.elementum' not in (address or ''):
        return None
    parts = urlsplit(address)
    if '/context/' in parts.path:
        return None                              # (numéro de la médiathèque de Kodi, pas de TMDB)
    query = dict(parse_qsl(parts.query))
    found = re.search(r'/show/(?:play/)?(\d+)/(?:season/)?(\d+)/(?:episode/)?(\d+)(?:/|$)', parts.path)
    if found:
        return ('episode',) + found.groups()
    if all(query.get(k, '').isdigit() for k in ('show', 'season', 'episode')):
        return ('episode', query['show'], query['season'], query['episode'])
    found = re.search(r'/movie/(?:play/)?(\d+)(?:/|$)', parts.path)
    if found:
        return ('movie', found.group(1))
    return ('movie', query['tmdb']) if query.get('type') == 'movie' and query.get('tmdb', '').isdigit() else None


def info_from_tag(media_type, show, title, season, episode, year, tmdb, find_show=None, ids=None):
    """Infos d'une lecture lancée depuis les menus d'Elementum (Trakt…), d'après ce que le lecteur en
    sait, et l'adresse de l'élément (ids, voir elementum_ids). Les épisodes portent l'identifiant TMDB de
    l'épisode : celui de la série est sinon cherché par son nom (find_show). None si on ne sait pas de quoi il
    s'agit."""
    if ids and ids[0] == 'episode' and show and int(ids[3]) > 0:
        media_type, season, episode = 'episode', int(ids[2]), int(ids[3])
        find_show = lambda _name, _year: ids[1]                       # noqa: E731
    elif ids and ids[0] == 'movie' and title:
        media_type, tmdb = 'movie', ids[1]
    if media_type == 'episode' and show and season is not None and episode is not None and episode > 0:
        show_id = find_show(show, year) if find_show else None
        if not show_id:
            return None
        params = {'k': 'episode', 'id': str(show_id), 't': show, 's': season, 'e': episode}
    elif media_type == 'movie' and title and str(tmdb or '').isdigit():
        params = {'k': 'movie', 'id': str(tmdb), 't': title, 'y': year or ''}
    else:
        return None
    _, info = work_from_params(params)
    info['source'] = 'elementum'
    return info


STOPPED_BY_HAND = 12          # fenêtre d'Elementum fermée moins de 12 s après une touche : Retour
CLOSED_BY_KEY, CLOSED_CALM = 3, 1.5   # s : fermée aussitôt après une touche (Elementum met 1 à 2 s), puis plus rien


def _wait_for_torrent(watcher, timeout=TORRENT_TIMEOUT, outcome=None):
    """Elementum affiche ses propres fenêtres (recherche, choix, mise en mémoire) : on attend la fin.
    outcome['stopped'] : sa mise en mémoire a été arrêtée avec Retour (rien n'a échoué)."""
    outcome = {} if outcome is None else outcome
    begin = time.time()
    idle_since = calm_since = None
    shown = by_key = False                       # fenêtre de mise en mémoire d'Elementum : là, fermée d'une touche
    monitor = kodi.monitor()
    while time.time() - begin < timeout:
        loading_beat()
        if time.time() - begin > HOLD_AFTER:
            hold_remote()
        if not _still_mine():
            return False
        if watcher.started or watcher.is_running():
            return True
        if watcher.error or monitor.abortRequested() or back_pressed():
            return False
        if time.time() - begin > 3 and xbmc.getCondVisibility('Window.IsVisible(okdialog) + !Player.HasMedia'):
            # Elementum a abandonné ce torrent et Kodi affiche « Échec de la lecture » : on referme
            # le message (le torrent suivant prend le relais, rien n'est cassé).
            xbmc.executebuiltin('Dialog.Close(okdialog,true)')
            return False
        busy = xbmc.getCondVisibility('Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)'
                                      ' | Window.IsVisible(progressdialog) | Window.IsVisible(selectdialog)'
                                      ' | Window.IsVisible(yesnodialog) | Window.IsVisible(okdialog)'
                                      ' | Player.HasMedia | Player.Caching')
        # Retour va à la fenêtre d'Elementum, pas à la nôtre. Fermée juste après une touche, sans que rien ne
        # s'ouvre ensuite : c'est lui. (L'écran « Mise en mémoire… » restait encore 8 à 16 s.)
        there = xbmc.getCondVisibility('Window.IsVisible(progressdialog)')
        if there or shown:
            by_key = not there and xbmc.getGlobalIdleTime() <= CLOSED_BY_KEY
        shown = there
        calm_since = None if busy or not by_key else calm_since or time.time()
        if calm_since and time.time() - calm_since > CLOSED_CALM:
            outcome['stopped'] = True
            return False
        if not busy and time.time() - begin > 8:
            if idle_since is None and xbmc.getGlobalIdleTime() < STOPPED_BY_HAND:
                outcome['stopped'] = True          # la fenêtre d'Elementum vient d'être fermée à la main
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 8:
                return False
        else:
            outcome.pop('stopped', None)
            idle_since = None
        monitor.waitForAbort(0.5)
    return False


def play_url(url, behind=False, auto=False, go=False):
    """Lance une adresse « a=play » depuis le lecteur (épisode suivant, liste des épisodes…).

    behind : si une vidéo joue, elle continue pendant que la suite se prépare (petite jauge)."""
    params = dict(parse_qsl(urlsplit(url).query))
    if params.get('a') != 'play':
        drop_click()
        if kodi.wait_free(30):
            xbmc.executebuiltin('PlayMedia(%s)' % url)
        return
    if behind:
        params['queued'] = _queued_next(work_from_params(params)[1])     # (dict : ne sert qu'ici)
    if behind and kodi.setting_bool('autoplay', True) and xbmc.Player().isPlayingVideo():
        play_behind(params, auto, go)
        return
    play_work(-1, params)


def _art_from_listitem():
    keys = ('poster', 'fanart', 'thumb', 'landscape', 'clearlogo')
    found = zip(keys, kodi.labels(*('ListItem.Art(%s)' % key for key in keys)))
    return dict((key, value) for key, value in found if value)


def _fail(handle, message):
    if handle is not None and handle >= 0:
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
        _hide_kodi_failure()
    if message:
        kodi.notify(message, ms=5000)


def _settle_kodi_failure(seconds=3):
    """Comme _hide_kodi_failure, mais attend que le message de Kodi soit passé (refermé) avant de
    continuer : rien ne doit démarrer pendant que Kodi termine la lecture qu'il abandonne.
    Appelée aussi depuis le fil de la bande-annonce : pas de xbmc.Monitor ici (fil court)."""
    end = time.time() + seconds
    while time.time() < end:
        if xbmc.getCondVisibility('Window.IsVisible(okdialog)'):
            xbmc.executebuiltin('Dialog.Close(okdialog,true)')
            for _ in range(20):
                if not xbmc.getCondVisibility('Window.IsVisible(okdialog)'):
                    break
                time.sleep(0.1)
            return True
        time.sleep(0.1)
    return False


def _hide_kodi_failure(seconds=4):
    """Kodi affiche « Échec de la lecture » quand on lui répond « rien à lire ». Ici c'est voulu
    (annulation, autre source, Elementum ou choix manuel prennent le relais) : on referme ce message."""
    import threading

    def close():
        # Pas de xbmc.Monitor dans un fil court (Kodi peut encore lui parler après sa fin).
        # Depuis 2.15.1 ce message n'apparaît plus (advancedsettings.xml) : filet de sécurité.
        for _ in range(int(seconds * 10)):
            if xbmc.getCondVisibility('Window.IsVisible(okdialog)'):
                xbmc.executebuiltin('Dialog.Close(okdialog,true)')
                return
            time.sleep(0.1)
    threading.Thread(target=close).start()


def _open_vstream_search(work):
    cat = work.search_cats()[0]
    xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % vstream.search_url(work.title, cat))


def _tell_not_started(work_info, outcome):
    """Source choisie à la main qui ne démarre pas : dit pourquoi. True si une autre peut être essayée."""
    clear_loading()
    if outcome.get('cancelled'):
        return False                        # Retour : l'utilisateur a renoncé
    if outcome.get('offline'):
        _tell_offline(work_info)
        return False
    if outcome.get('stuck'):
        kodi.notify(T(33418), ms=7000)
        return False
    kodi.notify(T(32311), ms=5000)
    return True


def offer_manual(work, ranked, work_info, resume_at=0):
    """Liste des sources trouvées (ou recherche vStream) quand l'automatique ne suffit pas."""
    while ranked:
        labels = []
        for cand in ranked[:40]:
            flag = '  [COLOR FFFF5A5A]%s[/COLOR]' % T(32315) if cand.get('alive') == linkcheck.DEAD else ''
            labels.append('%s  —  %s%s' % (sources.describe(cand), cand.get('label', ''), flag))
        choice = xbmcgui.Dialog().select(T(32316), labels)
        if choice < 0:
            return
        work_info['chosen'] = True
        voices.follow_link(work_info, ranked[choice].get('lang'))
        outcome = {}
        if play_candidates(None, [ranked[choice]], work_info, resume_at, report=outcome) \
                or not _tell_not_started(work_info, outcome):
            return
        # Lien mort : on le dit et la liste revient, avec ce lien marqué (avant : plus rien à l'écran).
        ranked[choice]['alive'] = linkcheck.DEAD
    # Rien trouvé du tout : relancer la recherche globale de vStream referait le même travail
    # (long sur une petite box) pour afficher « Aucun élément ». On laisse choisir.
    choice = xbmcgui.Dialog().select(T(32464) % work_info.get('title', work.title),
                                     [T(32465), T(32313)])
    if choice == 0 and work_info.get('play_url'):
        _LAUNCH.pop('dead', None)                # demandé exprès : tout peut être réessayé
        play_url(work_info['play_url'])
    elif choice == 1:
        _open_vstream_search(work)


def play_folder_sources(handle, hosters, context_label, work_info, report=None):
    """Un dossier vStream ne contient que des liens : on lance directement le meilleur."""
    ranked, _ = sources.rank([dict(h, order=i) for i, h in enumerate(hosters)], prefs_from_settings())
    if not ranked:
        return False
    if kodi.setting_bool('check_links', True):
        linkcheck.check_all(ranked[:CHECK_TOP], budget=4.0, online=lambda: not _offline())
        ranked, _ = linkcheck.reorder(ranked)
    return play_candidates(None, ranked, work_info, 0, report=report)


# --- Épisode suivant (préparé par le service) ------------------------------------------------

NO_LINK = 'raketa.queue.nolink'     # titres de la file « À suivre » cherchés sans rien trouver : {clé: heure}
NO_LINK_FOR = 24 * 3600             # s : ils restent dans la file, mais laissent leur place aux suivants


def _without_link():
    try:
        known = json.loads(kodi.HOME.getProperty(NO_LINK) or '{}')
    except ValueError:
        known = {}
    return dict((key, at) for key, at in known.items() if time.time() - at < NO_LINK_FOR)


def _queued_upcoming():
    """Premier titre de la file « À suivre » (il passe avant l'épisode suivant). Un titre cherché depuis
    moins d'un jour sans rien trouver est passé : il bloquait « Suivant » et toutes les séries."""
    from . import lists
    passed = _without_link()
    for entry in lists.lists().queue():
        if 'a=play' not in entry.get('url', ''):
            return None
        searched = passed.get(lists.play_key(entry['url']))
        if not searched or (entry.get('added') or 0) > searched:       # (remis dans la file depuis : réessayé)
            return lists.as_upcoming(entry, entry['url'], {})
    return None


def _note_without_link(key):
    kodi.HOME.setProperty(NO_LINK, json.dumps(dict(_without_link(), **{key: time.time()})))


def shown_next():
    """La suite telle que le bouton « Suivant » la montre en ce moment ({} : aucune)."""
    shown = dict((key, kodi.HOME.getProperty(NEXT_PREFIX + key)) for key in NEXT_KEYS)
    return shown if shown['url'] else {}


def _queued_next(work_info):
    """Ce titre est la suite affichée, et il vient de la file « À suivre » : sa description, sinon None."""
    shown = shown_next()
    return shown if shown.get('queue') and _same_work(shown['url'], work_info) else None


def _after_queued(queued, info, should_stop=lambda: False):
    """Un titre de la file n'a aucun lien (la recherche est allée au bout) : il reste dans la file, mais la
    suite est le titre d'après, sinon l'épisode suivant. None : il n'y a rien d'autre."""
    from . import lists
    key, shown = lists.play_key(queued['url']), shown_next()
    known = key in _without_link()
    if known and shown and lists.play_key(shown['url']) != key:
        return shown                             # le service (ou « Suivant ») a déjà pris la suite d'après
    _note_without_link(key)
    following = find_upcoming(info, should_stop)
    if should_stop():
        return None
    if not following:
        set_next(queued, 'none')                 # bouton « Suivant » grisé
        return None
    kodi.log('File « À suivre » : %s sans lien, laisse sa place' % queued.get('name'))
    if not known:                                # dit une seule fois
        kodi.notify(T(33517).replace('%s', queued.get('name') or ''), ms=7000)
    return following


def _launch_after_queued(queued, state=None, auto=False, go=False):
    """La suite demandée n'a rien donné. Si elle venait de la file « À suivre », la suivante est lancée à
    sa place (True). state : réponse de try_elementum (Retour : on s'arrête là)."""
    if not queued or (state and state.get('told') and not state.get('nothing')) or _offline():
        return False
    following = _after_queued(queued, json.loads(queued.get('after') or '{}'))
    if following:
        play_url(following['url'], behind=True, auto=auto, go=go)
    return bool(following)


def find_upcoming(info, should_stop=lambda: False):
    """Quelle est la suite (file « À suivre », sinon épisode suivant) : le bouton « Suivant » du
    lecteur s'allume tout de suite ; ses liens seront cherchés plus tard (prepare_sources)."""
    from . import episodes
    upcoming = _queued_upcoming()
    if upcoming:
        # De quoi retrouver l'épisode suivant plus tard, si ce titre n'a finalement aucun lien.
        upcoming['after'] = json.dumps(dict((k, info.get(k)) for k in (
            'kind', 'tmdb', 'show', 'title', 'season', 'episode', 'anime')))
    try:
        if not upcoming and info.get('kind') == 'episode':
            upcoming = episodes.next_for(info)
    except Exception as error:   # vStream ou TMDB indisponible
        kodi.log('Épisode suivant introuvable : %s' % error, xbmc.LOGWARNING)
        upcoming = None
    if should_stop():
        return None              # la vidéo s'est arrêtée entre-temps : ne pas toucher au bouton
    if not upcoming:
        clear_next()
        return None
    set_next(upcoming, 'waiting')
    if should_stop():
        # La vidéo a changé pile entre le regard ci-dessus et l'écriture : la nouvelle a déjà
        # effacé le bouton (son arrêt précède cet effacement) ; on retire celui qu'on vient de poser.
        clear_next()
        return None
    return upcoming


def prepare_sources(info, upcoming, should_stop=lambda: False, sleep=time.sleep):
    """Liens de la suite, cherchés pendant la vidéo (à la moitié) : la jauge s'affiche quelques
    secondes en haut à droite puis se replie en une fine barre, presque invisible. Renvoie la suite
    retenue : un titre de la file « À suivre » sans aucun lien laisse sa place à celui d'après."""
    params = dict(parse_qsl(urlsplit(upcoming['url']).query))
    work, next_info = work_from_params(params)
    key = next_info['key']
    if preparing_next(key):
        return upcoming          # « Suivant » déjà pressé : cette préparation-là s'en charge
    set_next(upcoming, 'searching')
    _service_progress('', 0)
    if should_stop():
        return upcoming
    gauge = []
    lock = threading.Lock()      # (l'avancement arrive de plusieurs fils de la recherche à la fois)
    head = T(33232) if next_info.get('kind') == 'episode' else T(33233)
    title = _prep_label(dict(next_info, name=upcoming.get('name', ''))) or upcoming.get('label') or work.title

    def progress(text, pct):
        _service_progress(text, pct)
        if should_stop() or preparing_next() or source_search_shown():
            # « Suivant » pressé entre-temps : sa jauge a pris la place. « Changer de source »
            # cherche en ce moment : sa jauge reste (la prendre annulait sa recherche).
            return
        with lock:
            if not gauge:
                # Jauge créée seulement pour une vraie recherche (liens déjà en cache : rien à montrer).
                gauge.append(_Gauge('%s@auto%.3f' % (key, time.time()), head, title, mode='auto',
                                    should_stop=should_stop))
        gauge[0].update(pct * 100 // (SEARCH_SHARE + 5), text)

    def torrent_progress(pct, text):
        progress(text, pct * (SEARCH_SHARE + 5) // 100)

    sure = True                  # la recherche est allée au bout (ni erreur, ni Elementum muet)
    try:
        from . import perf
        ranked, torrent_list = [], []
        if _torrents_first(next_info):
            # L'épisode en cours a joué en torrent : ceux de la suite d'abord (même équipe si possible).
            torrent_list = find_torrents_quiet(next_info, should_stop, torrent_progress,
                                               wake=not perf.light_mode()) or []
        if not _fits_series(torrent_list, next_info, True) and not should_stop():
            # (torrents tous sous la qualité minimale : vStream aussi, la qualité minimale d'abord)
            try:
                ranked, _, _, _ = find_ranked(work, key, progress=progress, should_stop=should_stop,
                                              same_site=True)
            except Exception as error:
                kodi.log('Préparation de l’épisode suivant : %s' % error, xbmc.LOGWARNING)
                ranked, sure = [], False
            if torrent_list and has_good(ranked) \
                    and (_fits_series(ranked, next_info) or not has_good(torrent_list)):
                torrent_list = []              # lu par vStream, en bonne qualité
            elif torrent_list:
                ranked = []                    # vStream pas mieux : les torrents (même genre) d'abord
        if not ranked and not torrent_list and not should_stop() and elementum_for_next(info, next_info):
            # Pas de lien vStream : les torrents de la suite cherchés dès maintenant (prêts à la fin,
            # ou quand « Suivant » est pressé), sans réveiller Elementum sur une petite box.
            torrent_list = find_torrents_quiet(next_info, should_stop, torrent_progress,
                                               wake=not perf.light_mode())
            sure = sure and torrent_list is not None
            torrent_list = torrent_list or []
        if should_stop():
            # Une autre vidéo a peut-être démarré : son bouton « Suivant » n'est pas celui-ci.
            return upcoming
        if upcoming.get('queue') and sure and not ranked and not torrent_list and not _offline():
            following = _after_queued(upcoming, info, should_stop)
            if following:
                if gauge:
                    gauge[0].close()            # (celle de la suite d'après prend la place)
                return prepare_sources(info, following, should_stop, sleep)
            if should_stop():
                return upcoming
        upcoming['sources'] = len(ranked) or len(torrent_list)
        if not ranked and (torrent_list or elementum_for_next(info, next_info)):
            upcoming['via'] = 'elementum'       # pas de lien vStream : Elementum lira la suite (mêmes règles)
        set_next(upcoming, 'ready' if ranked or upcoming.get('via') else 'none')
        kodi.log('Suite prête : %s (%d sources%s)' % (upcoming.get('label') or upcoming.get('name'),
                                                     upcoming['sources'], ', torrents' if torrent_list else ''))
        if gauge and gauge[0].mine() and (ranked or upcoming.get('via')):
            gauge[0].update(100, T(33237))      # la barre se remplit, puis s'efface
            sleep(1.5)
        return upcoming
    finally:
        if gauge:
            gauge[0].close()


def prepare_next(info, should_stop=lambda: False):
    """Suite et ses liens d'un coup (sans attendre la moitié de la vidéo)."""
    upcoming = find_upcoming(info, should_stop)
    if upcoming and not should_stop():
        prepare_sources(info, upcoming, should_stop)
    return upcoming


def play_next(auto=False, go=False):
    url = kodi.HOME.getProperty(NEXT_PREFIX + 'url')
    if not url:
        kodi.notify(T(32318))
        return
    _, wanted = work_from_params(dict(parse_qsl(urlsplit(url).query)))
    if preparing_next(wanted.get('key')):
        # Déjà en préparation (bouton pressé deux fois, ou fin de la vidéo pendant la recherche) :
        # la petite jauge est à l'écran et la suite se lancera d'elle-même.
        if not auto:
            kodi.notify(T(33234), ms=3000)
        return
    if kodi.HOME.getProperty(NEXT_PREFIX + 'state') == 'none' and not auto:
        if not xbmcgui.Dialog().yesno(kodi.NAME, T(32319)):
            return
    kodi.HOME.setProperty('raketa.autonext', '1' if auto else '0')
    if kodi.HOME.getProperty(NEXT_PREFIX + 'via') == 'elementum' and not xbmc.Player().isPlayingVideo():
        # La suite n'existe pas sur les sites vStream et rien ne joue plus (fin de l'épisode) :
        # directement Elementum, sans nouvelle recherche. Pendant l'épisode, elle se prépare derrière
        # lui (play_url ci-dessous) : petite jauge, puis « La suite est prête ».
        _, next_info = work_from_params(dict(parse_qsl(urlsplit(url).query)))
        resume_at = _resume_position(next_info.get('key'), next_info)   # déjà commencé : reprendre ?
        if resume_at is None:
            return                                   # Retour à la question : rien ne se lance
        state = {}
        if try_elementum(-1, next_info, resume_at, asked=True, state=state):
            return
        if state.get('told'):                        # Retour pendant le chargement : on s'arrête là
            _launch_after_queued(_queued_next(next_info), state, auto, go)      # (que des faux : la suite)
            return
        # Aucun torrent n'a démarré : une recherche vStream, sans reposer « Reprendre ? ».
        play_work(-1, dict(parse_qsl(urlsplit(url).query), queued=_queued_next(next_info)), resume_at=resume_at)
        return
    play_url(url, behind=True, auto=auto, go=go)


# --- « Suivant » pendant une vidéo : la suite se prépare sans couper l'image ------------------
# La vidéo continue ; une petite jauge ronde en haut à droite (skin : DialogExtendedProgressBar)
# montre la recherche de la suite, qui remplace la vidéo dès qu'elle est prête.

PREP = 'raketa.nextprep'                   # titre de la suite : la jauge est affichée
PREP_HEAD = 'raketa.nextprep.head'         # « Préparation de l'épisode suivant »
PREP_PCT = 'raketa.nextprep.pct'           # 0 à 100
PREP_ARC = 'raketa.nextprep.arc'           # image de la jauge : gauge/arc_00.png à arc_20.png
PREP_STEP = 'raketa.nextprep.step'         # ce qui se fait (petit texte)
PREP_TOKEN = 'raketa.nextprep.token'       # « clé@heure » de la préparation affichée
PREP_BEAT = 'raketa.nextprep.beat'
PREP_MODE = 'raketa.nextprep.mode'         # 'play' : « Suivant » pressé ; 'auto' : préparée à la moitié
PREP_MINI = 'raketa.nextprep.mini'         # '1' : jauge repliée en une fine barre en haut à droite
PREP_BAR = 'raketa.nextprep.bar'           # image de la fine barre : gauge/bar_00.png à bar_20.png
PREP_KEYS = (PREP, PREP_HEAD, PREP_PCT, PREP_ARC, PREP_STEP, PREP_TOKEN, PREP_BEAT, PREP_MODE, PREP_MINI,
             PREP_BAR)
PREP_ALIVE = 30         # secondes sans signe de vie : la préparation a disparu
COLLAPSE_AFTER = 6      # secondes de jauge complète avant de la replier en fine barre
ASK_FOR = 30            # secondes laissées pour répondre ; sans réponse, la vidéo continue
SERVICE_ALIVE = 30      # idem pour la préparation faite par le service
NEAR_END = 90           # vidéo arrêtée à moins de 90 s de la fin : elle s'est finie d'elle-même…
OVER = 'raketa.play.over'       # … sauf si le service a vu un arrêt : « stopped@heure » ou « ended@heure »


def _gauge_step(pct):
    return max(0, min(20, int(round(max(0, min(100, pct)) / 5.0))))


def gauge_arc(pct):
    """Image de la jauge ronde pour un pourcentage (pas de 5 %)."""
    return 'gauge/arc_%02d.png' % _gauge_step(pct)


def gauge_bar(pct):
    """Image de la fine barre (jauge repliée) pour un pourcentage."""
    return 'gauge/bar_%02d.png' % _gauge_step(pct)


def preparing_next(key=None):
    """« Suivant » pressé : la suite se prépare pendant la vidéo (pour cette clé, si elle est donnée)
    et se lancera d'elle-même. La préparation automatique (à la moitié) ne compte pas : elle
    n'enchaîne rien, le bouton, la carte « À suivre » et la fin de la vidéo le font."""
    try:
        beat = float(kodi.HOME.getProperty(PREP_BEAT) or 0)
    except ValueError:
        beat = 0
    if not kodi.HOME.getProperty(PREP) or time.time() - beat > PREP_ALIVE:
        return False
    if kodi.HOME.getProperty(PREP_MODE) == 'auto':
        return False            # (« ask » compte : la carte « La suite est prête » est ouverte)
    token = kodi.HOME.getProperty(PREP_TOKEN)
    if '@src' in token:
        # « Changer de source » cherche pour le titre en cours, pas la suite : le service doit
        # toujours enchaîner à la fin de l'épisode et garder sa carte « À suivre ».
        return False
    return key is None or token.rsplit('@', 1)[0] == key


def source_search_shown():
    """« Changer de source » cherche en ce moment pendant la vidéo (sa jauge est affichée)."""
    try:
        beat = float(kodi.HOME.getProperty(PREP_BEAT) or 0)
    except ValueError:
        beat = 0
    return (bool(kodi.HOME.getProperty(PREP)) and time.time() - beat <= PREP_ALIVE
            and '@src' in kodi.HOME.getProperty(PREP_TOKEN))


class _Gauge(object):
    """La petite jauge ronde : elle ne prend jamais la télécommande et ne recule jamais. Au bout de
    quelques secondes elle se replie en une fine barre en haut à droite (elle revient en entier
    quand les commandes du lecteur sont ouvertes)."""

    HEARTBEAT = True        # petit fil qui replie la jauge à l'heure (même sans nouvelle étape)

    def __init__(self, token, head, title, mode='play', collapse_after=COLLAPSE_AFTER, clock=time.time,
                 should_stop=None):
        self.token = token
        self.should_stop = should_stop          # vidéo arrêtée : la jauge part tout de suite
        self.lock = threading.Lock()
        self.pct = 0
        self.bar = None
        self.clock = clock
        self.started = clock()
        self.collapse_after = collapse_after
        self.done = threading.Event()
        self.mode = mode
        kodi.HOME.setProperty(PREP_TOKEN, token)
        kodi.HOME.setProperty(PREP_MODE, mode)
        kodi.HOME.setProperty(PREP_HEAD, head)
        kodi.HOME.clearProperty(PREP_MINI)
        self.update(0, '')
        kodi.HOME.setProperty(PREP, title)       # en dernier : le skin affiche la jauge
        self.bar = kodi.Bar(head, title)         # fenêtre de fond de Kodi : jamais de focus
        if self.HEARTBEAT:
            beat = threading.Thread(target=self._heartbeat)
            beat.daemon = True
            beat.start()

    def mine(self):
        return kodi.HOME.getProperty(PREP_TOKEN) == self.token

    def _heartbeat(self):
        while not self.done.wait(1.0) and self.beat():
            pass

    def beat(self):
        """Chaque seconde. False : la jauge est partie (vidéo arrêtée, ou remplacée)."""
        if self.should_stop is not None:
            try:
                stop = self.should_stop()
            except Exception:
                stop = False
            if stop:
                # vStream peut mettre une minute à répondre : la jauge n'attend pas sa réponse.
                self.close()
                return False
        if self.mode == 'auto':
            # Le service cherche toujours (vStream peut rester muet un moment) : « Suivant »,
            # pressé entre-temps, continue de suivre cette recherche au lieu d'en lancer une autre.
            # (Même quand sa jauge a cédé la place à celle de « Suivant ».)
            kodi.HOME.setProperty(NEXT_PREFIX + 'beat', str(time.time()))
        self.tick()
        return not self.done.is_set()

    def tick(self):
        """Repliée à l'heure ; signe de vie même pendant une longue attente de vStream."""
        if not self.mine():
            return
        if not kodi.HOME.getProperty(PREP_MINI) and self.clock() - self.started >= self.collapse_after:
            kodi.HOME.setProperty(PREP_MINI, '1')
        kodi.HOME.setProperty(PREP_BEAT, str(time.time()))

    def update(self, pct, step=None, expand=False):
        if not self.mine():
            return
        self.pct = max(self.pct, max(0, min(100, int(pct))))
        kodi.HOME.setProperty(PREP_PCT, str(self.pct))
        kodi.HOME.setProperty(PREP_ARC, gauge_arc(self.pct))
        kodi.HOME.setProperty(PREP_BAR, gauge_bar(self.pct))
        if step is not None:
            kodi.HOME.setProperty(PREP_STEP, step)
        if expand:
            kodi.HOME.clearProperty(PREP_MINI)  # « Lancement… » : la jauge revient en entier
            self.collapse_after = float('inf')
        self.tick()
        bar = self.bar                           # (la jauge peut être fermée par l'autre fil)
        if bar:
            bar.update(self.pct)

    def close(self):
        self.done.set()
        with self.lock:                          # (fermée par le fil de la jauge ou par la recherche)
            bar, self.bar = self.bar, None
        if bar:
            bar.close()
        if self.mine():
            for name in PREP_KEYS:
                kodi.HOME.clearProperty(name)


class _Current(object):
    """La vidéo regardée pendant la préparation. Arrêtée par l'utilisateur (Retour, Stop) : la suite
    est annulée. Finie d'elle-même : la suite se lance dès qu'elle est prête."""

    def __init__(self, player=None):
        self.player = player or xbmc.Player()
        self.since = time.time()
        self.key = _playing_info().get('key')
        self.position = self.total = 0.0
        self.stopped = self.ended = False
        self.poll()

    def poll(self):
        if self.stopped or self.ended:
            return
        if self.player.isPlaying():
            try:
                self.position, self.total = self.player.getTime(), self.player.getTotalTime()
            except RuntimeError:
                pass
            return
        if self.total and self.position >= self.total - NEAR_END and not self._stopped_by_hand():
            self.ended = True
        else:
            self.stopped = True

    def _stopped_by_hand(self):
        """Près de la fin, seul Kodi sait si c'était Retour (Stop) ou la vraie fin : il le dit au service,
        un peu après l'arrêt. 2 s sans nouvelles : la vraie fin."""
        monitor = kodi.monitor()
        for _ in range(20):
            word, _, at = kodi.HOME.getProperty(OVER).partition('@')
            try:
                if word and float(at or 0) >= self.since:
                    return word == 'stopped'
            except ValueError:
                pass
            if monitor.waitForAbort(0.1):
                break
        return False

    def playing(self):
        return not (self.stopped or self.ended)

    def replaced(self):
        """Autre chose joue à sa place (choisi par l'utilisateur entre-temps) : une vidéo, ou une chaîne
        (elle n'a pas de clé). Une fois la vidéo finie, tout ce qui joue est autre chose, radio comprise."""
        if self.ended and self.player.isPlaying():
            return True
        return bool(self.key and self.player.isPlayingVideo() and _playing_info().get('key') != self.key)


def _prep_label(work_info):
    """« Saison 1 · Épisode 6 · Mauvaise image », sinon le titre."""
    label = _episode_place(work_info)
    if label:
        name = (work_info.get('name') or '').strip()
        if re.match(r'(?i)^(e|é|\u00e9)pisode\s*\d+$', name):
            name = ''                       # « Épisode 3 » : déjà dit par « Saison 1 · Épisode 3 »
        return '%s  \u00b7  %s' % (label, name) if name else label
    return work_info.get('title', '')


def _follow_service(params, gauge, current, cancelled, sleep):
    """Le service prépare déjà cette suite : on suit sa recherche au lieu d'en lancer une seconde
    (deux recherches à la fois ralentiraient une petite box). Renvoie l'état final de la suite."""
    url = kodi.HOME.getProperty(NEXT_PREFIX + 'url')
    _, wanted = work_from_params(params)
    while not cancelled():
        state = kodi.HOME.getProperty(NEXT_PREFIX + 'state')
        if url and _same_work(url, wanted) and kodi.HOME.getProperty(NEXT_PREFIX + 'url') != url:
            # Le service a changé de suite : ce titre de la file « À suivre » n'a aucun lien.
            return 'none' if wanted['key'] in _without_link() else ''
        if state != 'searching' or not url or not _same_work(url, wanted):
            return state
        try:
            beat = float(kodi.HOME.getProperty(NEXT_PREFIX + 'beat') or 0)
        except ValueError:
            beat = 0
        if time.time() - beat > SERVICE_ALIVE or not current.playing():
            return ''                       # le service a arrêté (vidéo finie) : on cherche nous-mêmes
        try:
            pct = int(kodi.HOME.getProperty(NEXT_PREFIX + 'pct') or 0)
        except ValueError:
            pct = 0
        gauge.update(pct * 100 // (SEARCH_SHARE + 5), kodi.HOME.getProperty(NEXT_PREFIX + 'step'))
        if sleep(0.5):
            return ''
        current.poll()
    return ''


def play_behind(params, auto=False, go=False):
    """« Suivant » (ou un autre épisode) demandé pendant une vidéo : elle continue pendant que la
    suite se prépare (petite jauge ronde en haut à droite), puis la suite la remplace."""
    before = kodi.HOME.getProperty(LOADING_LAUNCH)
    try:
        _play_behind(params, auto, go=go)
    finally:
        if _LAUNCH['id'] or not launched_since(before):
            clear_loading()      # (sinon l'écran est celui d'un titre cliqué pendant cette préparation)


def _play_behind(params, auto=False, player=None, sleep=None, go=False):
    """go : l'utilisateur a déjà dit oui (« Lire maintenant » sur la carte, « Tu regardes
    toujours ? ») : pas de seconde carte « La suite est prête »."""
    work, work_info = work_from_params(params)
    key = work_info['key']
    if preparing_next(key):
        if not auto:
            kodi.notify(T(33234), ms=3000)     # déjà en route : la jauge est à l'écran
        return
    if not kodi.has_addon(vstream.ADDON_ID):
        kodi.notify(T(32307), ms=5000)
        return
    monitor = kodi.monitor()
    sleep = sleep or monitor.waitForAbort
    since = time.time()
    token = '%s@%.3f' % (key, since)
    current = _Current(player)
    next_url = kodi.HOME.getProperty(NEXT_PREFIX + 'url')
    if next_url and _same_work(next_url, work_info):
        work_info.setdefault('name', kodi.HOME.getProperty(NEXT_PREFIX + 'name'))   # titre de l'épisode
    retry = kodi.HOME.getProperty(NEXT_PREFIX + 'state') == 'none'   # « Essayer quand même »
    head = T(33232) if work_info.get('kind') == 'episode' else T(33233)
    gauge = _Gauge(token, head, _prep_label(work_info) or work.title,
                   should_stop=lambda: current.stopped)   # (lu seulement : la recherche fait le suivi)
    kodi.log('%s : préparation de la suite pendant la vidéo' % work.title)

    def cancelled():
        if not gauge.mine() or monitor.abortRequested():
            return True                     # une autre préparation a pris la place
        try:
            if float(kodi.HOME.getProperty(LAST_REQUEST) or 0) > since:
                return True                 # un autre titre a été demandé : il passe avant
        except ValueError:
            pass
        current.poll()
        return current.stopped or current.replaced()

    try:
        _gather_details(work_info)
        _complete_details(work_info)
        _find_imdb(work_info)
        if next_url and _same_work(next_url, work_info) and kodi.HOME.getProperty(NEXT_PREFIX + 'name'):
            # Pendant la vidéo, l'élément « sélectionné » est l'épisode en cours : le titre de la suite
            # vient de sa préparation, pas de lui.
            work_info['name'] = kodi.HOME.getProperty(NEXT_PREFIX + 'name')
        if gauge.mine():
            kodi.HOME.setProperty(PREP, _prep_label(work_info) or work.title)
        gauge.update(3, T(32322) % work_info['title'])
        instant = _instant_source(key, show_pref(work_info))
        ranked = []
        torrent_list = []

        def torrent_progress(pct, text):
            gauge.update(pct, text)

        # Même genre de lien que l'épisode précédent : s'il venait d'un torrent (animés surtout), les
        # torrents d'abord, cherchés pendant la vidéo ; vStream seulement s'ils ne donnent rien.
        torrents_first = not instant and _torrents_first(work_info)
        followed, state = None, ''
        if torrents_first and not cancelled():
            # Le service cherche peut-être déjà ces torrents (préparation à mi-épisode) : on suit sa
            # recherche, puis on reprend sa liste gardée, au lieu d'une seconde recherche Burst.
            followed = '' if retry else _follow_service(params, gauge, current, cancelled, sleep)
            torrent_list = find_torrents_quiet(work_info, cancelled, torrent_progress) or []
        # Des torrents tous sous la qualité minimale ne suffisent pas : vStream est cherché aussi (la
        # qualité minimale passe avant le « même genre de lien »), les torrents restent en secours.
        if not instant and not _fits_series(torrent_list, work_info, True) and not cancelled():
            if followed is not None:
                state = followed
            else:
                state = '' if retry else _follow_service(params, gauge, current, cancelled, sleep)
            if state != 'none' and not cancelled():
                ranked, results, dropped, _ = find_ranked(
                    work, key, lambda text, pct: gauge.update(pct * 100 // (SEARCH_SHARE + 5), text),
                    cancelled)
                kodi.log('%s : %d résultats, %d sources, %d écartées (pendant la vidéo)'
                         % (work.title, len(results), len(ranked), dropped))
            if torrent_list and has_good(ranked) \
                    and (_fits_series(ranked, work_info) or not has_good(torrent_list)):
                torrent_list = []              # un lien vStream de bonne qualité passe devant
            elif torrent_list:
                ranked = []                    # vStream pas mieux : les torrents (même genre) d'abord
        # (titre de la file que le service vient de chercher partout, sans rien : pas une seconde fois)
        searched = state == 'none' and key in _without_link()
        if (not instant and not ranked and not torrent_list and not torrents_first and not cancelled()
                and not searched and elementum_for_next(_playing_info(), work_info)):
            # Pas de lien vStream : les torrents aussi sont cherchés pendant la vidéo (avant : l'écran
            # de recherche coupait l'épisode en cours), avec la même question quand ils sont prêts.
            found = find_torrents_quiet(work_info, cancelled, torrent_progress)
            if found is None and not cancelled():
                # Burst trop long ou Elementum trop ancien pour une liste. Pendant l'épisode (bouton
                # « Suivant »), jamais l'écran d'Elementum par-dessus : il coupait la vidéo sans
                # demander. La suite est marquée sans lien ; à la fin de l'épisode, on réessaiera.
                gauge.close()
                _mark_next(work_info, 'none')
                told = {}
                if not auto and current.playing():
                    kodi.notify(T(33236) % _prep_label(work_info), ms=6000)
                elif not try_elementum(-1, work_info, _saved_resume(key), state=told) \
                        and not _launch_after_queued(params.get('queued'), told, auto, go) and not told.get('told'):
                    kodi.notify(T(33236) % _prep_label(work_info), ms=6000)
                return
            torrent_list = found or []
        if cancelled():
            if current.stopped:
                kodi.notify(T(33235) % _prep_label(work_info), ms=4000)
            kodi.log('%s : suite annulée (vidéo arrêtée ou autre titre demandé)' % work.title)
            return
        if not instant and not ranked and not torrent_list:
            gauge.close()
            _mark_next(work_info, 'none')   # bouton grisé : pas de carte « À suivre » qui ne lance rien
            if _launch_after_queued(params.get('queued'), None, auto, go):
                return
            kodi.notify(T(33236) % _prep_label(work_info), ms=6000)
            return
        if not auto and not go and current.playing():
            # « Suivant » pendant l'épisode : la suite s'est préparée derrière lui. On ne le coupe
            # jamais sans demander, même quand le lien était déjà connu (« La suite est prête »).
            if not _ask_switch(gauge, work_info, current, cancelled, sleep):
                _mark_next(work_info, 'ready')
                kodi.log('%s : suite prête, l’épisode en cours continue' % work.title)
                return
            kodi.HOME.setProperty(PREP_MODE, 'play')     # carte fermée : « Lancement… » se voit
        gauge.update(100, T(32301), expand=True)
        if _asks_resume(key):
            # « Reprendre ou recommencer ? » pendant que l'épisode en cours joue encore : la
            # préparation reste « en cours » (le service n'enchaîne rien et ne montre pas sa carte
            # si l'épisode se finit pendant la question), jauge cachée derrière la fenêtre.
            kodi.HOME.setProperty(PREP_MODE, 'ask')
        resume_at = _resume_position(key, work_info)
    finally:
        gauge.close()
    if resume_at is None or current.replaced():
        return
    kodi.HOME.setProperty(LAST_REQUEST, '%.3f' % time.time())
    # L'épisode en cours s'arrête : l'écran de chargement de la suite (image, résumé, étape) prend
    # sa place pendant la vérification des liens, au lieu de l'accueil et d'une simple barre.
    set_loading(work_info, T(32301))
    if torrent_list and not instant:
        outcome = {}
        if _play_torrents(None, torrent_list[:TORRENT_TRIES], work_info, resume_at, outcome):
            return
        if outcome.get('told'):
            return                             # Retour : rien n'a échoué, le torrent reste retenu
        _forget_torrent(work_info, torrent_list[0])    # retenu ici, ou venu d'une autre box : oublié
        _drop_tried_torrents(work_info, torrent_list[:TORRENT_TRIES])   # pas réessayés par le secours
        play_work(-1, params, resume_at=resume_at)     # aucun n'a démarré : recherche normale, sans reposer la question
        return
    if instant:
        outcome = {}
        if play_candidates(-1, [instant], work_info, resume_at, stop_first=True, report=outcome):
            return
        if outcome.get('cancelled'):
            return                             # Retour : rien n'a échoué, le lien reste retenu
        if outcome.get('offline') or outcome.get('stuck'):
            # Box sans internet, ou Kodi occupé : rien ne dit que le lien est mort. Il reste retenu (il était
            # oublié ici, et retiré de toutes les box reliées s'il venait du partage).
            _tell_not_started(work_info, outcome)
            return
        if not outcome.get('slow'):
            _forget_instant(key, instant)
        # lien mémorisé mort ou trop lent : recherche normale, sans reposer la question ni le réessayer
        play_work(-1, params, resume_at=resume_at, skip_link=instant.get('path'))
        return
    outcome = {}
    if not play_candidates(-1, ranked, work_info, resume_at, stop_first=True, report=outcome):
        _after_all_tried(work, ranked, work_info, resume_at, outcome)


def has_good(entries):
    """Au moins une source (lien ou torrent) à la qualité minimale ou au-dessus."""
    return any(not entry.get('below_min') for entry in entries or [])


def _fits_series(entries, work_info, torrent=False):
    """has_good(), parmi les sources qui ont la langue du son choisie à la main pour cette série (s'il y en a une)."""
    voice = show_pref(work_info).get('voice', '')
    return has_good([e for e in entries or []
                     if linkpref.speaks(e.get('lang') or ('vo' if torrent else ''), voice) is not False])


def _torrents_first(work_info):
    """La suite passe d'abord par les torrents : l'épisode précédent de la série a joué en torrent
    (même genre de lien), ou sa préparation n'a trouvé que des torrents."""
    if not elementum_url(work_info) or kodi.setting_int('elementum_fallback', 0) == 2:
        return False
    if show_pref(work_info).get('kind') == 'torrent':
        return True
    next_url = kodi.HOME.getProperty(NEXT_PREFIX + 'url')
    return bool(next_url and _same_work(next_url, work_info)
                and kodi.HOME.getProperty(NEXT_PREFIX + 'via') == 'elementum')


def _card_info(work_info):
    """Vignette, titre et résumé de la suite pour la carte « La suite est prête »."""
    url = kodi.HOME.getProperty(NEXT_PREFIX + 'url')
    if url and _same_work(url, work_info):
        return dict((k, kodi.HOME.getProperty(NEXT_PREFIX + k)) for k in ('label', 'name', 'thumb', 'fanart', 'plot', 'queue'))
    art = work_info.get('art') or {}
    return {'label': _prep_label(work_info), 'name': work_info.get('name') or work_info.get('title', ''),
            'thumb': art.get('thumb') or art.get('landscape') or art.get('fanart') or art.get('poster', ''),
            'fanart': art.get('fanart', ''), 'plot': work_info.get('plot', '')}


def _ask_switch(gauge, work_info, current, cancelled, sleep):
    """« La suite est prête » : Lire maintenant, ou continuer l'épisode en cours. True : lancer.
    La préparation reste « en cours » pendant la question (le service n'enchaîne rien de son côté) ;
    si l'épisode se finit pendant ce temps, la suite part sans attendre la réponse."""
    from .windows import UpNextDialog
    kodi.HOME.setProperty(PREP_MODE, 'ask')     # la jauge s'efface derrière la carte
    card = UpNextDialog.create(upcoming=_card_info(work_info), seconds=0, ready=True)
    card.show()
    deadline = time.time() + ASK_FOR
    try:
        while not card.closed:
            if cancelled():
                return False                    # vidéo arrêtée, ou un autre titre demandé
            if current.ended:
                return True                     # fin de l'épisode : la suite, sans attendre
            if time.time() > deadline or sleep(0.5):
                return False                    # pas de réponse : la vidéo continue
        return card.result == 'play'
    finally:
        if not card.closed:
            card.close()


def _mark_next(work_info, state):
    """État du bouton « Suivant » quand c'est bien sa suite : 'ready' (refusée pour l'instant, ses
    liens sont gardés et « Suivant » la lance tout de suite) ou 'none' (aucun lien : grisé)."""
    url = kodi.HOME.getProperty(NEXT_PREFIX + 'url')
    if url and _same_work(url, work_info):
        kodi.HOME.setProperty(NEXT_PREFIX + 'state', state)


SURE_AFTER = 300        # s regardées : quitté avant, un film au titre non confirmé était sans doute le mauvais


def _sure_enough(saved, info=None):
    """Lien ou torrent (info) retenu qu'on peut relancer sans chercher (un titre court non confirmé, « unsure » : seulement si le
    film a été regardé un moment)."""
    return not (info or saved.get('last_source_info') or {}).get('unsure') \
        or bool(saved.get('watched')) or int(saved.get('position') or 0) >= SURE_AFTER


def _kept_candidate(info, path):
    """Source faite d'un lien retenu ici, ou donné par une autre box. Le compte premium est celui
    d'aujourd'hui sur cette box : sans lui, vStream (qui ne connaît ni Premiumize, ni TorBox, ni
    Debrid-Link) refusait le lien, et un bon lien passait pour mort."""
    cand = dict(info or {}, path=path)
    media = linkcheck.media_url({'params': vstream.params_of(path)})
    if media.startswith('http'):
        cand['media_url'] = media
        try:
            cand['debrid'] = debrid.host_name(cand) in debrid.supported_names()
        except Exception as error:             # jamais bloquant : vStream, comme sans compte
            kodi.log('Compte premium : %s' % error, xbmc.LOGWARNING)
    return cand


def _instant_source(key, pref=None):
    """Fichier téléchargé, sinon le lien qui a marché la dernière fois : pas de recherche."""
    from . import downloads
    local = downloads.local_file(key)
    if local and local not in bad_sources(key):        # (fichier signalé « Mauvaise source » : non)
        return {'path': local, 'host': T(33068), 'offline': True}
    saved = resume_store().get(key) or {}
    remembered = saved.get('last_source')
    if not kodi.setting_bool('remember_source', True):
        return None
    if remembered:
        cand = _kept_candidate(saved.get('last_source_info'), remembered)
        # (« Mauvaise source » ou plus permis par les réglages d'aujourd'hui : plus relancé)
        if source_id(cand) not in bad_sources(key) and _allowed_here(saved.get('last_source_info') or {}) \
                and _sure_enough(saved):
            cand.setdefault('host', T(32308))
            return cand
    if saved.get('last_torrent'):
        return None                     # dernier choix ici : un torrent (cherché avec les torrents)
    shared = _shared_link(key, pref)
    if shared:
        cand = dict(_kept_candidate(shared['info'], shared['path']), shared=True)
        cand.setdefault('host', T(32308))
        return cand
    return None


def _forget_instant(key, cand):
    if cand.get('shared'):
        sync.drop_link(key, cand.get('path'))
    elif not cand.get('offline'):
        _note(key, last_source='', last_source_info={})


def _shared_link(key, pref=None):
    """Lien qui a démarré sur une autre box reliée, s'il n'a pas été écarté pour ce titre. pref : genre
    de lien de l'épisode précédent ; un lien partagé ne fait pas changer de langue, ni de site quand le
    même est déjà trouvé."""
    try:
        shared = sync.shared_link(key)
    except Exception as error:
        kodi.log('Partage : %s' % error, xbmc.LOGWARNING)
        return None
    if not shared or shared['path'] in bad_sources(key) \
            or not _fits_here(shared['info'], voice=(pref or {}).get('voice', '')):
        return None
    if pref and (pref.get('kind') == 'link' or pref.get('voice')) and (
            linkpref.other_language(shared['info'], pref) or _same_site_ready(key, shared['info'], pref)):
        return None
    return shared


def _same_site_ready(key, info, pref):
    """L'épisode a déjà un lien vivant du même site que le précédent (préparé d'avance), et celui-ci
    vient d'ailleurs."""
    if not pref.get('site') or linkpref.same_site(info.get('site'), pref):
        return False
    ready = (source_cache().get(key, SOURCES_MAX_AGE) or {}).get('ranked') or []
    checked = kodi.setting_bool('check_links', True)
    return any(linkpref.same_site(c.get('site'), pref) and c.get('alive') != linkpref.DEAD
               and (c.get('alive') or not checked)          # (jamais vérifié : pas mieux que le lien partagé)
               and not c.get('below_min') and not linkpref.other_language(c, pref)
               and (pref.get('chosen') or not c.get('foreign'))    # du français ailleurs vaut mieux
               for c in without_bad(ready, key))


def _allowed_here(info, unknown_lang=None):
    """Le lien (ou torrent) retenu sur cette box est-il encore permis par les réglages d'aujourd'hui ?
    Qualité maximale (petite box), versions filmées en salle, hébergeurs à éviter. La langue et la
    qualité minimale ne comptent pas ici : ce lien a peut-être été choisi exprès (« Changer de
    source »)."""
    try:
        prefs = prefs_from_settings()
        if unknown_lang:
            prefs.unknown_lang = unknown_lang
        ranked, _ = sources.rank([dict(info, path='remembered')], prefs)
    except Exception:
        return True                      # réglages illisibles : on ne retire rien
    return bool(ranked)


def _fits_here(info, unknown_lang=None, voice=''):
    """Un lien trouvé par une autre box respecte-t-il les réglages de CETTE box ? (qualité maximale
    d'une petite box, langue préférée, versions filmées en salle, hébergeurs à éviter). Sinon la
    recherche normale choisit selon les règles d'ici."""
    try:
        prefs = prefs_from_settings(voice)
        if unknown_lang:
            prefs.unknown_lang = unknown_lang      # torrent sans langue annoncée : VO (comme torrents.rank)
        ranked, _ = sources.rank([dict(info, path='shared')], prefs)
    except Exception:
        return False
    if not ranked:
        return False                     # version filmée en salle, hébergeur à éviter, trop haute qualité
    if info.get('height') and ranked[0].get('below_min'):
        return False                     # sous la qualité minimale d'ici : la recherche fera mieux
    # Langue annoncée autre que la préférée d'ici : la recherche la trouvera peut-être.
    if prefs.french_first and info.get('lang') in sources.FRENCH:
        return True                      # VF ou MULTI : le son français y est, pas de recherche pour ça
    return not info.get('lang') or info['lang'] == prefs.langs[0]


def _shared_torrent(work_info):
    key = work_info.get('key')
    try:
        entry = sync.shared_torrent(key)
    except Exception as error:
        kodi.log('Partage : %s' % error, xbmc.LOGWARNING)
        return None
    if not entry or not entry.get('play') or source_id(entry) in bad_sources(key):
        return None
    # Version filmée en salle : le nom du torrent le dit (le partage ne transmet pas cette marque).
    cam = textmatch.detect_quality(entry.get('name') or '')[1]
    if _fits_here(dict(entry, cam=cam), 'vo', voices.choice(work_info).get('lang', '')):
        return entry
    return None


def _shared_torrent_first(work_info):
    """Torrent d'une autre box, lancé avant toute recherche. Pas si l'épisode d'avant jouait par un
    lien et que ce site est déjà prêt, ou que le torrent n'annonce pas cette langue : il reste alors
    en secours, quand vStream n'a rien."""
    known = _shared_torrent(work_info)
    pref = show_pref(work_info) if known else {}
    if (pref.get('kind') == 'link' or pref.get('voice')) and (
            _same_site_ready(work_info.get('key'), {}, pref)
            or linkpref.other_language(dict(known, lang=known.get('lang') or 'vo'), pref)):
        return None
    return known


JOB_INFO = 'raketa.job.%s'          # titre et position donnés par le service
JOB_RESULT = 'raketa.job.%s.done'   # '1' : une autre source joue ; '0' : rien de lancé


def run_job(do, token):
    """Relance demandée par le service (a=job) : ici, dans le fil principal d'un appel de
    l'extension, les xbmc.Player / xbmc.Monitor de la lecture sont sans danger."""
    if not token:
        return
    raw = kodi.HOME.getProperty(JOB_INFO % token)
    kodi.HOME.clearProperty(JOB_INFO % token)      # pris : le service sait que l'appel a démarré
    done = False
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if 'launch' in data and launched_since(data['launch']):
        # L'extension met 1 à 2 s à démarrer : un titre cliqué entre-temps garde son écran et sa lecture.
        kodi.log('Relance abandonnée : un autre titre a été lancé')
        kodi.HOME.setProperty(JOB_RESULT % token, '2')
        return
    if do in ('down', 'up') and launching():
        kodi.log('Autre qualité abandonnée : un titre se lance ou se cherche')
        kodi.HOME.setProperty(JOB_RESULT % token, '2')
        return
    if do == 'reconnect' and back_pressed() and kodi.HOME.getProperty('raketa.loading.title'):
        kodi.log('Relance abandonnée : Retour')       # (new_launch l'effaçait : la vidéo repartait)
        clear_loading()
        kodi.HOME.setProperty(JOB_RESULT % token, '2')
        return
    new_launch()
    try:
        info = data.get('info') or {}
        if do in ('down', 'up'):
            done = bool(switch_quality(info, do))
        elif do == 'reject':
            done = bool(reject_playing(info))
        elif do == 'reconnect':
            outcome = {}
            done = bool(reconnect(info, data.get('position') or 0, outcome))
            if outcome.get('cancelled'):
                done = 'stop'                  # Retour : ne pas relancer encore
    except Exception as error:
        kodi.log('Relance (%s) : %s' % (do, error), xbmc.LOGWARNING)
    finally:
        if not done and not _still_mine():
            done = 'stop'                          # un autre titre a été lancé pendant ce temps : il passe avant
        kodi.HOME.setProperty(JOB_RESULT % token, '2' if done == 'stop' else '1' if done else '0')
        _LAUNCH['id'] = ''


def _playing_info():
    raw = kodi.HOME.getProperty(PLAYING_PROPERTY)
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def show_episodes():
    """Liste des épisodes de la saison en cours (bouton « Épisodes » du lecteur)."""
    from . import episodes
    info = _playing_info()
    if info.get('kind') != 'episode' or not info.get('tmdb'):
        kodi.notify(T(32320))
        return
    items = episodes.season_items(info['tmdb'], info.get('show'), info.get('season'), info.get('anime'))
    if not items:
        kodi.notify(T(32320))
        return
    items.sort(key=lambda e: int(e.get('episode') or 0))
    current_number = int(info.get('episode') or 0)
    labels, coming = [], []
    for item in items:
        mark = '▶ ' if int(item.get('episode') or 0) == current_number else ''
        day = episodes.coming_day(item.get('aired'))
        coming.append(T(33483) % kodi.short_day(day) if day else '')       # « Sort le 03/01/2027 »
        labels.append('%s%d. %s%s' % (mark, int(item.get('episode') or 0), episodes.episode_name(item),
                                      u'  \u00b7  ' + coming[-1] if day else ''))
    current = next((i for i, e in enumerate(items) if int(e.get('episode') or 0) == current_number), 0)
    choice = xbmcgui.Dialog().select(T(32321) % int(info.get('season') or 0), labels, preselect=current)
    if choice >= 0 and choice != current:
        if coming[choice]:
            kodi.notify(coming[choice], ms=5000)            # pas encore sorti : rien à chercher
            return
        play_url(items[choice]['path'], behind=True)


def _still_playing(info):
    """La vidéo dont parle info est toujours celle qui joue."""
    return _position_now() is not None and _playing_info().get('key') == info.get('key')


def switch_quality(info, direction):
    """Qualité adaptative (appelée par le service). True si une autre source a été lancée."""
    from . import adaptive
    if not _still_playing(info):
        return False        # quittée entre-temps : elle repartait toute seule, depuis le début
    if info.get('torrent') or elementum_file(info.get('source')):
        return False        # torrent : sa qualité ne change pas en cours de route (la liste est vStream)
    key = info.get('key')
    ranked = (source_cache().get(key, 24 * 3600) or {}).get('ranked') or [] if key else []
    ranked = without_bad(ranked, key)    # jamais une source signalée « Mauvaise source »
    current = info.get('source')
    if direction == 'down':
        playing, voice = info.get('source_lang') or '', voices.choice(info).get('lang', '')
        same = {'lang': playing, 'chosen': True, 'voice': '' if linkpref.speaks(playing, voice) is False else voice}

        def fits(cand):
            return playing == 'vo' and cand.get('lang') == 'vostfr' or not linkpref.other_language(cand, same)
        chosen = adaptive.lower_choice(ranked, current, sources.UNKNOWN_HEIGHT,
                                       fits)
        if not chosen:
            if not kodi.HOME.getProperty('raketa.slow_told'):
                kodi.HOME.setProperty('raketa.slow_told', '1')
                kodi.notify(T(32963), ms=5000)        # rien de plus léger : on prévient une fois
            return False
        kodi.notify(T(32961) % sources.describe(chosen), ms=5000)
        work_info = dict((k, v) for k, v in info.items() if k != 'source')
        work_info['downgraded_from'] = info.get('downgraded_from') or current
        # En secours, seulement plus léger encore : jamais la source trop lourde qu'on quitte.
        now = next((c for c in ranked if c.get('path') == current), {})
        limit = now.get('height') or sources.UNKNOWN_HEIGHT
        backups = [c for c in ranked if c is not chosen and c.get('path') != current
                   and (c.get('height') or sources.UNKNOWN_HEIGHT) < limit
                   and fits(c)]
        # Rien de plus léger ne part : on revient à la source qui jouait (sinon plus rien ne joue).
        # Elle passe juste après un seul autre essai : seuls les premiers essais sont faits
        # (max_tries), elle n'était jamais réessayée derrière 4 sources légères mortes.
        if now or current:
            backups = backups[:1] + [now or {'path': current}]
    else:
        original = info.get('downgraded_from')
        chosen = next((c for c in ranked if c.get('path') == original), None)
        if not chosen:
            return False
        if not xbmcgui.Dialog().yesno(kodi.NAME, T(32962) % sources.describe(chosen), autoclose=12000):
            return False
        work_info = dict((k, v) for k, v in info.items() if k not in ('source', 'downgraded_from'))
        # Source d'origine morte entre-temps : on reste sur celle qui jouait.
        backups = [c for c in ranked if c.get('path') == current]
    position = _position_now()
    if position is None or not _still_playing(info):
        return False                              # (quittée pendant la question)
    kodi.log('Qualité adaptative (%s) : %s' % (direction, sources.describe(chosen)))
    return play_candidates(None, [chosen] + backups, work_info, position if position > 10 else 0)


def change_voice(number):
    """Autre langue de la vidéo quand Kodi n'en a reçu qu'une (links.one_voice) : le même lien est rouvert au même
    endroit, sans rien chercher."""
    from . import tracks
    info, position = _playing_info(), _position_now()
    names = info.get('voices') or []
    if position is None or not 0 <= number < len(names):
        return
    stream = names[number]
    kept = voices.note(info, stream)
    name = tracks.language_name(stream.get('language'), stream.get('name'))
    said = (T(33546) if kept and info.get('kind') == 'episode' else T(33547)).replace('%s', name)
    if number == info.get('voice_on'):
        kodi.notify(said, ms=4000)
        return
    info.pop('voice', None)
    if not kept:                                 # (langue sans nom connu, box pleine : pour cette fois)
        info['voice'] = {'lang': stream.get('language', ''), 'name': voices._name(stream)}
    kodi.log('Langue du son : %s, même lien' % name)
    outcome = {}
    try:
        total = xbmc.Player().getTotalTime()
    except (RuntimeError, AttributeError):
        total = 0
    kodi.HOME.setProperty(voices.REOPENING, info.get('key') or '')
    try:
        done = reconnect(info, position, outcome, said)
    finally:
        kodi.HOME.clearProperty(voices.REOPENING)
    if not done:
        _tell_not_started(info, outcome)
        from . import traktmark
        traktmark.send(info, position, total)    # (le service l'a laissé de côté : la vidéo devait repartir)
        return
    now = _playing_info()
    if now.get('source') != info.get('source') \
            and linkpref.speaks(now.get('source_lang'), voices.code(stream.get('language'))) is False:
        said = T(33548)                          # (ce lien ne s'ouvre plus : un autre a pris la suite, sans cette langue)
    kodi.notify(said, ms=4000)


def reconnect(info, position, outcome=None, voice=''):
    """Lecture coupée (réseau, lien qui lâche, saut trop long) : même titre au même endroit, sans question.
    La source qui jouait d'abord (lien redemandé à vStream), puis les autres de la même recherche ;
    info['avoid_current'] : elle a déjà lâché ici, les autres passent devant.
    voice : la vidéo joue, et repart dans une autre langue (texte de l'écran de chargement)."""
    outcome = {} if outcome is None else outcome
    info = dict(info)
    avoid = info.pop('avoid_current', False)
    key = info.get('key')
    # (le torrent qui jouait n'est plus noté comme source : « Mauvaise source » viserait le mauvais)
    work_info = dict((k, v) for k, v in info.items()
                     if k not in ('source', 'source_lang', 'source_host', 'torrent', 'source_label'))
    position = int(position or 0)
    start = position if position > 10 else 0
    if info.get('torrent') and (info['torrent'] or {}).get('play'):
        # Torrent : relancé comme un torrent (Elementum a besoin de minutes pour remettre en
        # mémoire, pas des 30 s d'un lien), avec les autres torrents gardés en secours.
        kodi.log('Reprise après coupure du réseau (torrent) : %s à %ds' % (info.get('title', ''), position))
        rest = (source_cache().get(torrent_cache_key(key), SOURCES_MAX_AGE) or {}).get('ranked') if key else []
        rest = [e for e in without_bad(rest or [], key) if source_id(e) != source_id(info['torrent'])]
        # (Elementum efface en ce moment le fichier du torrent qui jouait)
        entries = [torrents.lasting(info['torrent'])] + rest[:TORRENT_TRIES - 1]
        if avoid and len(entries) > 1:
            entries = entries[1:] + entries[:1]
        set_loading(work_info, T(32300) % fmt_time(position))
        told = {}
        done = _play_torrents(None, entries, work_info, start, told)
        outcome['cancelled'] = not done and bool(told.get('told'))
        return done
    ranked = ((source_cache().get(key, 24 * 3600) or {}).get('ranked') or []) if key else []
    ranked = without_bad(ranked, key)    # jamais une source signalée « Mauvaise source »
    current = info.get('source')
    first = [c for c in ranked if c.get('path') == current]
    if current and not first:                # lien retenu ou partagé : pas de recherche récente
        saved = resume_store().get(key) or {} if key else {}
        known = saved.get('last_source_info') if saved.get('last_source') == current else None
        first = [_kept_candidate(known, current)]
        first[0].setdefault('host', info.get('source_host', ''))
        if info.get('source_lang'):
            first[0].setdefault('lang', info['source_lang'])
        if '://' not in current:
            first[0]['offline'] = True       # vidéo téléchargée : ni « lien retenu » ni habitude de la série
    others = linkpref.speaking_first([c for c in ranked if c.get('path') != current],
                                     voices.choice(info).get('lang'))
    if info.get('chosen') and not voices.choice(info):
        others = _same_sound_first(others, info.get('source_lang'))        # (lien pris pour sa langue)
    if not first + others:
        return False
    if voice:
        first = [dict(first[0], again=True)] + first
    else:
        kodi.log('Reprise après coupure : %s à %ds%s' % (info.get('title', ''), position,
                                                         ' (autre source d\'abord)' if avoid and others else ''))
    set_loading(work_info, voice or T(32300) % fmt_time(position), simple=bool(voice))
    # (sa source à elle jamais oubliée : avec max_tries essais, elle passe au plus tard en deuxième)
    ordered = others[:1] + first + others[1:] if avoid else first + others
    return play_candidates(None, ordered, work_info, start, stop_first=bool(voice), report=outcome)


def _same_sound_first(cands, lang):
    """Les liens de la même langue que celle-ci d'abord, sans changer l'ordre du reste."""
    same = {'lang': lang, 'chosen': True}
    return sorted(cands, key=lambda c: (c.get('alive') == linkcheck.DEAD, linkpref.other_language(
        dict(c, lang=c.get('lang') or 'vf'), same)))


def _same_wish(kind, cands, chosen, target, playing, room):
    """Au plus room autres sources vivantes où l'on entend ce que le lien choisi (chosen) devait donner : la même
    version d'abord, puis celles qui ont aussi ce son (une MULTI a le français et l'original)."""
    wanted, now, label = _sound(kind, chosen), _sound(kind, {'lang': playing}), chosen.get('lang') or ''

    def fits(cand):
        got = _sound(kind, cand)
        if target == voices.FRENCH:
            return got != 'vo'
        return got == 'multi' or (got != now if wanted == 'multi' else got == wanted)
    found = [c for c in cands if c is not chosen and c.get('alive') != linkcheck.DEAD and fits(c)]
    return sorted(found, key=lambda c: (c.get('lang') or '') != label)[:max(0, room)]


def _version_playing(info):
    """Version de la vidéo qui joue (« vf », « multi », « vostfr », « vo ») ; '' : inconnue."""
    said = info.get('source_lang') or (info.get('torrent') or {}).get('lang')
    if said:
        return said
    heard = voices.code(xbmc.getInfoLabel('VideoPlayer.AudioLanguage'))       # ni le site ni le fichier ne le dit
    return 'vf' if heard == voices.FRENCH else 'vo' if heard or info.get('torrent') else ''


def _no_sound(cancelled=lambda: False, limit=2.0):
    """La vidéo joue sans aucune piste de son (attendue un instant : elle peut arriver après l'image)."""
    monitor, began = kodi.monitor(), time.time()
    while time.time() - began < limit:
        try:
            if xbmc.Player().getAvailableAudioStreams():
                return False
        except RuntimeError:
            return False                    # plus rien ne joue
        if cancelled() or _position_now() is None or monitor.waitForAbort(0.2):
            return False                    # (Stop : Kodi rend une liste vide, sans erreur)
    return _position_now() is not None


def _position_now():
    """Position (s) de la vidéo qui joue, ou None si plus rien ne joue."""
    try:
        return int(xbmc.Player().getTime())
    except RuntimeError:
        return None


def change_source(other_voice=False):
    """« Changer de source » pendant la lecture : la source en cours marquée, les autres liens et
    les torrents trouvés, et « Mauvaise source » pour l'écarter de ce titre et passer à la suivante.
    La nouvelle source reprend au même endroit. other_voice : « Autre langue… » du panneau du son."""
    info = _playing_info()
    if not info.get('play_url'):
        return
    work, work_info, current, ranked, torrent_list = _playing_context(info)
    playing = _version_playing(info)
    target = wanted = (voices.FRENCH if playing in ('vo', 'vostfr') else 'und') if other_voice else ''
    if not ranked and not torrent_list:
        # Pas de liste en mémoire : la recherche se fait PENDANT la vidéo (petite jauge en haut à
        # droite, comme pour l'épisode suivant) ; la liste s'ouvre quand elle est prête.
        found = _sources_behind(work, work_info, info, voice=wanted)
        if found is None:
            return                      # vidéo arrêtée ou remplacée entre-temps
        ranked, torrent_list = found
        wanted = ''
    options = source_choices(ranked if other_voice else ranked[:40], torrent_list, current)
    if other_voice:
        options = other_voices(options, current, playing)[:40]
        if wanted and not [o for o in options if playing != 'multi' or _sound(*o[1:]) != 'vf']:
            # La recherche s'était arrêtée aux premiers liens de cette langue : elle va jusqu'aux autres.
            found = _sources_behind(work, work_info, info, voice=wanted)
            if found is None:
                return
            paths = set(c.get('path') for c in found[0])
            ranked = found[0] + [c for c in ranked if c.get('path') not in paths]
            torrent_list = found[1] or torrent_list
            options = other_voices(source_choices(ranked, torrent_list, current), current, playing)[:40]
    if not [o for o in options if o[1] != 'bad']:
        kodi.notify(T(33548 if other_voice else 33399), ms=5000)
        return
    # Image figée : la vidéo peut s'arrêter pendant que la liste est ouverte (et repartir du début).
    before = _position_now()
    # (OK appuyé une fois de trop : la source en cours, qui ne change rien, plutôt que « Mauvaise source ». Aucune
    # autre ligne : fermée de force, quand la vidéo s'arrête, la fenêtre rend celle-là comme si elle était choisie.)
    first = [n for n, (label, kind, _) in enumerate(options) if kind != 'bad' and label.startswith(u'▶')] + [-1]
    choice = xbmcgui.Dialog().select(T(33544) if other_voice else T(32316), [label for label, _, _ in options],
                                     preselect=first[0])
    if choice < 0:
        return
    _, kind, chosen = options[choice]
    if kind != 'bad' and (chosen.get('path') if kind == 'link' else source_id(chosen)) == current:
        return                          # la source qui joue déjà : rien à relancer
    after = _position_now() if _playing_info().get('key') == info.get('key') else None
    if before is None and after is None:
        position = resume_store().resume_point(info.get('key')) or 0       # gardée par le service à l'arrêt
    else:
        position = max(before or 0, after or 0)
    position = position if position > 30 else 0
    if kind == 'bad':
        report_bad(work_info, info, current, ranked, torrent_list, position)
        return
    # Le choix est retenu pour ce titre (le prochain lancement le reprend sans recherche) et, pour
    # une série, son genre de lien passe devant aux épisodes suivants. L'écran de chargement couvre
    # le changement (plus de passage par l'accueil).
    work_info['chosen'] = True
    lang = chosen.get('lang') or ('vo' if kind == 'torrent' else '')
    # (« Autre langue… » depuis une version sous-titrée : c'est le français qu'on veut entendre dans ce MULTI)
    voices.follow_link(work_info, 'vf' if target == voices.FRENCH and lang == 'multi' else lang)
    tries = [c for c in ranked if c is not chosen]
    rest = [e for e in torrent_list if e is not chosen]
    if other_voice:
        # Lien mort : d'autres où l'on entend cette langue. Celui qui jouait n'est pas dans la liste (il repartait comme
        # s'il avait été choisi, pour les épisodes suivants aussi) : on y revient après, tel qu'il était.
        tries = _same_wish('link', [c for c in tries if c.get('path') != current], chosen, target, playing,
                           kodi.setting_int('max_tries', 5) - 2)
        rest = _same_wish('torrent', [e for e in rest if source_id(e) != current], chosen, target, playing,
                          TORRENT_TRIES - 2)
    outcome = {'returns': other_voice}       # (rien ne part de cet endroit : retour à ce qui jouait, pas au début)
    if kind == 'torrent':
        set_loading(work_info, T(33317))
        told = {}
        done = _play_torrents(None, [chosen] + rest[:TORRENT_TRIES - 1], work_info, position, told)
        outcome['cancelled'] = not done and bool(told.get('told'))
        if not other_voice:
            if not done and not outcome['cancelled'] and tries:
                _play_others([('link', tries)], work_info, position)       # les liens de la même liste
            elif not done:
                _tell_not_started(work_info, outcome)
            return
    else:
        # (rien n'est cherché : l'écran n'affiche pas les étapes d'une recherche)
        set_loading(work_info, T(33321).replace('%s', sources.describe(chosen)), simple=True)
        done = play_candidates(None, [chosen] + tries, work_info, position, stop_first=True, report=outcome)
    if not done and other_voice and not (outcome.get('cancelled') or outcome.get('stuck') or outcome.get('offline')):
        outcome = {}
        if reconnect(info, position, outcome):
            kodi.notify(T(33549), ms=5000)
            return
    if not done:
        _tell_not_started(work_info, outcome)       # (avant : la vidéo s'arrêtait sans un mot)
    elif other_voice:
        now = _playing_info()
        if _version_playing(now) == 'multi' and (
                target != voices.FRENCH or (voices.choice(now).get('lang') or voices.usual()) != voices.FRENCH):
            _show_languages()           # Kodi n'a pas pris d'office la langue voulue


def _sources_behind(work, work_info, info, player=None, voice=''):
    """Autres sources du titre qui joue, cherchées pendant la vidéo. (liens, torrents), ou None si la
    vidéo s'est arrêtée ou a changé entre-temps."""
    key = work_info['key']
    current = _Current(player)
    token = '%s@src%.3f' % (key, time.time())
    gauge = _Gauge(token, T(33397), _prep_label(work_info) or work.title, should_stop=lambda: current.stopped)

    def cancelled():
        current.poll()
        return not gauge.mine() or current.stopped or current.ended or current.replaced()

    ranked, torrent_list = [], []
    try:
        # (langue voulue : les sites aussi, même si la vidéo est un torrent)
        if voice or not elementum_file(info.get('source')) or not elementum_url(work_info):
            ranked, _, _, _ = find_ranked(work, key, lambda text, pct: gauge.update(pct * 100 // (SEARCH_SHARE + 5), text),
                                          cancelled, check=False, fresh=bool(voice), voice=voice)
            ranked = without_bad(ranked, key)
        now = _version_playing(info)
        lacking = voice and not [o for o in other_voices(source_choices(ranked, [], ''), info.get('source') or '', now)
                                 if now != 'multi' or _sound(*o[1:]) != 'vf']      # aucun lien n'a une autre langue
        if not cancelled() and elementum_url(work_info) and (elementum_file(info.get('source')) or not ranked or lacking):
            torrent_list = find_torrents_quiet(work_info, cancelled, lambda pct, text: gauge.update(pct, text),
                                               full=True) or []
        if cancelled():
            return None
        if ranked or torrent_list:
            gauge.update(100, T(33398))
    finally:
        gauge.close()
    return ranked, torrent_list


def _playing_context(info):
    """Titre qui joue : (œuvre, infos, source en cours, liens restants, torrents restants)."""
    params = dict(parse_qsl(urlsplit(info['play_url']).query))
    work, work_info = work_from_params(params)
    work_info['art'] = info.get('art') or {}
    for keep in ('runtime', 'plot', 'meta', 'genres', 'imdb'):
        if info.get(keep):
            work_info[keep] = info[keep]
    key = work_info['key']
    current_torrent = info.get('torrent') or {}
    current = source_id(current_torrent) if current_torrent else info.get('source') or ''
    ranked = without_bad((source_cache().get(key, SOURCES_MAX_AGE) or {}).get('ranked') or [], key)
    torrent_list = without_bad((source_cache().get(torrent_cache_key(key), SOURCES_MAX_AGE) or {})
                               .get('ranked') or [], key)
    return work, work_info, current, ranked, torrent_list


def reject_playing(info):
    """Vérification de durée : la vidéo qui joue n'est pas la bonne. Source écartée ; la suivante part d'où
    ce titre devait partir (la position dans un faux clip ne veut rien dire)."""
    if not info.get('play_url'):
        return False
    work, work_info, current, ranked, torrent_list = _playing_context(info)
    start = info['resume_at'] if 'resume_at' in info else _saved_resume(work_info['key'])
    if not ranked and not torrent_list:
        # Titre parti d'un lien retenu ou partagé : aucune liste en mémoire, il faut chercher.
        if not _real_video():
            return _search_again(info, work_info, current, start)
        found = _sources_behind(work, work_info, info)       # vraie vidéo : elle continue pendant ce temps
        if found is None:
            return False                # vidéo arrêtée ou remplacée entre-temps
        ranked, torrent_list = found
    return report_bad(work_info, info, current, ranked, torrent_list, start)


def _real_video():
    """La vidéo qui joue est assez longue pour être regardée (pas un clip « fichier supprimé »)."""
    video = xbmc.Player()
    try:
        return bool(video.isPlayingVideo() and video.getTotalTime() >= CLIP_MAX)
    except RuntimeError:
        return False


def _search_again(info, work_info, current, start):
    """Petit clip à la place du titre, sans autre source connue : lancement normal, avec l'écran de
    recherche. (Cherchées derrière lui, les sources arrivaient après sa fin : rien ne partait.)"""
    _set_aside(work_info, current)
    if not _still_mine():
        return False                    # un autre titre a été cliqué entre-temps
    set_loading(work_info, T(32309))
    _stop_current()
    play_work(-1, dict(parse_qsl(urlsplit(info['play_url']).query)), resume_at=start)
    return True


def _set_aside(work_info, current):
    """Source écartée de ce titre, et oubliée si c'était le lien retenu."""
    key = work_info['key']
    mark_bad(key, current)
    if current and current == (resume_store().get(key) or {}).get('last_source'):
        _note(key, last_source='', last_source_info={})
    kodi.log('%s : source signalée mauvaise (%s)' % (work_info.get('title', ''), current))
    kodi.notify(T(33327), ms=5000)


def _play_others(kinds, work_info, position):
    """D'autres sources que celle qui jouait, sorte par sorte ([('link' ou 'torrent', liste)]) : si aucun torrent ne
    part, les liens montrés dans la même liste sont essayés aussi, et l'inverse. Rien ne part : c'est dit (avant,
    l'accueil revenait sans un mot)."""
    outcome = {}
    for kind, others in kinds:
        if not others:
            continue
        outcome = {}
        if kind == 'link':
            if play_candidates(None, others, work_info, position, stop_first=True, report=outcome):
                return True
        else:
            told = {}
            _stop_current()
            if _play_torrents(None, others[:TORRENT_TRIES], work_info, position, told):
                return True
            outcome['cancelled'] = bool(told.get('told'))        # Retour, ou autre titre lancé
        if outcome.get('cancelled') or outcome.get('stuck') or outcome.get('offline'):
            break
    _tell_not_started(work_info, outcome)
    return False


def report_bad(work_info, info, current, ranked, torrent_list, position):
    """« Mauvaise source » : écartée de ce titre (et oubliée si c'était le lien retenu), puis la
    suivante au même endroit : un autre torrent si c'en était un, sinon un autre lien."""
    _set_aside(work_info, current)
    other_torrents = [e for e in torrent_list if source_id(e) != current]
    other_links = [c for c in ranked if c.get('path') != current]
    if other_links or other_torrents:
        kinds = [('link', other_links), ('torrent', other_torrents)]
        return _play_others(kinds[::-1] if info.get('torrent') else kinds, work_info, position)
    if not xbmc.Player().isPlayingVideo() and _still_mine():
        # Le faux clip est déjà fini et rien d'autre n'était connu : recherche normale, avec son écran.
        play_work(-1, dict(parse_qsl(urlsplit(info['play_url']).query)), resume_at=position)
        return True
    kodi.notify(T(33399), ms=5000)          # (aucune recherche vStream ne s'ouvre ici)
    return False


def _show_languages():
    """Plusieurs langues dans le lien qui vient de partir, et Kodi a pris celle d'office : le panneau les montre."""
    xbmc.executebuiltin('RunPlugin(plugin://%s/?a=tracks&f=audio)' % kodi.ADDON_ID)


def _sound(kind, source):
    """Langue(s) qu'on entend dans une source : « vf », « multi » ou « vo »."""
    lang = source.get('lang') or ('vf' if kind == 'link' else 'vo')
    return 'vo' if lang == 'vostfr' else lang


def other_voices(options, current, playing):
    """Les lignes de source_choices() pour qui veut une langue absente de la vidéo (version playing) : ni la source
    en cours, ni « Mauvaise source » (elle est bonne), ni les liens qui ont le même son."""
    now = 'vo' if playing == 'vostfr' else playing
    found = [(label, kind, source) for label, kind, source in options if kind != 'bad'
             and (source.get('path') if kind == 'link' else source_id(source)) != current
             and (_sound(kind, source) == 'multi' or _sound(kind, source) != now)]
    # (une MULTI a presque toujours le français : la VF n'apporte rien, elle passe en dernier)
    return sorted(found, key=lambda o: _sound(*o[1:]) == 'vf') if playing == 'multi' else found


def source_choices(ranked, torrent_list, current):
    """Lignes de « Changer de source » : (texte, sorte, source). La source en cours est marquée ▶ ;
    « Mauvaise source » en tête quand on sait ce qui joue."""
    options = []
    if current:
        options.append((T(33326), 'bad', None))
    for cand in ranked:
        mark = u'▶ ' if cand.get('path') == current else ''
        flag = '  [COLOR FFFF5A5A]%s[/COLOR]' % T(32315) if cand.get('alive') == linkcheck.DEAD and not mark else ''
        options.append((u'%s%s  —  %s%s' % (mark, sources.describe(cand), cand.get('label', ''), flag), 'link', cand))
    for entry in torrent_list:
        mark = u'▶ ' if source_id(entry) == current else ''
        options.append((mark + torrent_label(entry), 'torrent', entry))
    return options
