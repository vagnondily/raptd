# -*- coding: utf-8 -*-
"""Fenêtres par-dessus la vidéo : « Passer l'intro », « Épisode suivant », recommandations de fin.

Les mises en page sont dans resources/skins/default/1080i/ (le skin Raketa Flow peut les
remplacer en fournissant un fichier du même nom).
"""
import time

import xbmc
import xbmcgui

from . import kodi
from .kodi import T

ACTION_BACK = (9, 10, 92, 216, 247, 257, 275, 61467, 61448)   # Retour, Échap, menu précédent
FOLDER = kodi.ADDON.getAddonInfo('path')


class _Base(xbmcgui.WindowXMLDialog):
    xml = ''

    def __init__(self, *args, **kwargs):
        xbmcgui.WindowXMLDialog.__init__(self, *args, **kwargs)
        self.result = None
        self.closed = False

    @classmethod
    def create(cls, **attrs):
        """Kodi n'accepte que ses propres arguments au constructeur : le reste est posé après."""
        window = cls(cls.xml, FOLDER, 'default', '1080i')
        for key, value in attrs.items():
            setattr(window, key, value)
        return window

    # Ouvrir et fermer attendent le fil principal de Kodi en retenant tous les scripts (voir kodi.main_ready).
    def show(self):
        kodi.main_ready()
        xbmcgui.WindowXMLDialog.show(self)

    def doModal(self):
        kodi.main_ready()
        xbmcgui.WindowXMLDialog.doModal(self)

    def close(self):
        kodi.main_ready()
        xbmcgui.WindowXMLDialog.close(self)

    def finish(self, result):
        self.result = result
        self.closed = True
        self.close()

    def __del__(self):
        try:
            kodi.window_gone(self.xml)
        except Exception:                    # (Kodi range déjà ce script)
            pass

    def selected(self, control_id, *names):
        """Ces propriétés de la carte choisie dans cette liste ({} si aucune) : voir kodi.screen_free."""
        control = self.getControl(control_id)
        kodi.screen_free()
        item = control.getSelectedItem()
        if not item:
            return {}
        kodi.screen_free()
        return dict((name, item.getProperty(name)) for name in names)

    def onAction(self, action):
        if action.getId() in ACTION_BACK:
            self.finish('cancel')


class SkipDialog(_Base):
    """Bouton « Passer l'intro / le récap / le générique », focus direct : OK suffit. Les flèches
    restent celles de la vidéo (« +10 s », « -10 s »…) et Retour aussi : le bouton les gardait pour lui."""
    xml = 'raketa-skip.xml'
    # Au doigt : glisser recule ou avance, toucher la vidéo (à côté du bouton) montre les commandes.
    ARROWS = {1: 'stepback', 2: 'stepforward', 3: 'chapterorbigstepforward', 4: 'chapterorbigstepback',
              511: 'stepback', 521: 'stepforward'}
    TOUCHES = (100, 101, 108, 401, 411)      # clic, clic droit, clic long, toucher, appui long

    label = ''
    QUIET_AFTER = 6           # s : on l'a vu, il s'efface un peu (il marche toujours)
    shown_at = 0.0

    def onInit(self):
        self.setProperty('label', self.label)
        self.shown_at = self.shown_at or time.time()
        self.setFocusId(3101)

    def settle(self):
        if self.shown_at and time.time() - self.shown_at >= self.QUIET_AFTER:
            self.shown_at = 0.0
            self.setProperty('quiet', 'true')

    def onClick(self, control_id):
        if control_id == 3101:
            self.finish('skip')

    def onAction(self, action):
        arrow = self.ARROWS.get(action.getId())
        if arrow:
            xbmc.executebuiltin('Action(%s)' % arrow)
        elif action.getId() in self.TOUCHES:
            if not self.closed:                  # (sur le bouton : onClick l'a déjà fermé)
                xbmc.executebuiltin('Action(OSD,fullscreenvideo)')
        elif action.getId() in ACTION_BACK and not self.closed:
            # Retour arrête la vidéo, bouton ou pas : discret, il avalait un appui sans qu'on comprenne.
            self.finish('cancel')
            xbmc.executebuiltin('Action(back,fullscreenvideo)')


class UpNextDialog(_Base):
    """Carte « Épisode suivant dans 10 s » : Lire maintenant / Annuler.
    ready : « La suite est prête » (après « Suivant ») : Lire maintenant / Continuer à regarder,
    sans compte à rebours."""
    xml = 'raketa-upnext.xml'

    upcoming = {}
    seconds = 10
    ready = False

    def onInit(self):
        for key in ('label', 'name', 'thumb', 'fanart', 'plot'):
            self.setProperty(key, self.upcoming.get(key) or '')
        # Titre de la file « À suivre », sinon épisode suivant.
        if self.ready:
            self.setProperty('heading', T(33237))
            self.setProperty('cancel', T(33238))
        else:
            self.setProperty('heading', T(32455) if self.upcoming.get('queue') else T(32770))
            self.setProperty('cancel', T(32772))
        self.tick(self.seconds)
        self.setFocusId(3001)

    def tick(self, seconds):
        self.setProperty('countdown', '' if self.ready else str(max(0, int(seconds))))

    def onClick(self, control_id):
        if control_id == 3001:
            self.finish('play')
        elif control_id == 3002:
            self.finish('cancel')


class ProfilesScreen(_Base):
    """« Qui regarde ? » : un avatar par profil (couleur, initiale, Enfants, code), puis « Ajouter »."""
    xml = 'raketa-profiles.xml'

    profiles = ()
    current = ''
    TILE = 260

    def onInit(self):
        from . import profiles as prof
        items, selected = [], 0
        for index, profile in enumerate(self.profiles):
            item = xbmcgui.ListItem(profile['name'])
            item.setProperty('id', profile['id'])
            item.setProperty('initial', prof.initial(profile['name']))
            item.setProperty('color', prof.COLORS[profile.get('color', 0) % len(prof.COLORS)])
            item.setProperty('kids', 'true' if profile.get('kids') else 'false')
            item.setProperty('lock', 'true' if profile.get('pin') else 'false')
            items.append(item)
            if profile['id'] == self.current:
                selected = index
        if len(self.profiles) < prof.MAX_PROFILES:
            item = xbmcgui.ListItem(T(33117))
            item.setProperty('add', 'true')
            item.setProperty('color', 'FF1A1F30')
            items.append(item)
        listing = self.getControl(100)
        kodi.screen_free()
        # Kodi calcule le nombre de tuiles visibles avec la largeur du XML (6 tuiles) : changer la
        # largeur ici ne servirait à rien et ferait défiler la liste. On ne fait que la centrer.
        listing.setPosition(max(0, (1920 - self.TILE * len(items)) // 2), 380)
        listing.reset()
        listing.addItems(items)
        listing.selectItem(selected)
        self.setFocusId(100)

    def onClick(self, control_id):
        if control_id == 100:
            item = self.selected(100, 'add', 'id')
            if item:
                self.finish('add' if item['add'] else item['id'])
        elif control_id == 201:
            self.finish('manage')


class EndScreen(_Base):
    """Fin d'un film : « Ça pourrait te plaire », jusqu'à 10 titres proches."""
    xml = 'raketa-endscreen.xml'

    title = ''
    entries = ()

    def onInit(self):
        self.setProperty('heading', self.title)
        items = []
        for entry in self.entries[:10]:
            item = xbmcgui.ListItem(entry.get('title') or entry.get('label', ''))
            from .catalog import clean_art
            item.setArt(clean_art(entry.get('art')))
            item.setProperty('path', entry.get('path', ''))
            item.setProperty('folder', 'true' if entry.get('folder') else 'false')
            item.setProperty('year', str(entry.get('year') or ''))
            items.append(item)
        listing = self.getControl(3201)
        listing.reset()
        listing.addItems(items)
        self.setFocusId(3201)

    def onClick(self, control_id):
        if control_id == 3201:
            item = self.selected(3201, 'path', 'folder')
            if item:
                self.finish({'path': item['path'], 'folder': item['folder'] == 'true'})
        elif control_id == 3202:
            self.finish('cancel')


class ResumeDialog(_Base):
    """Reprise : « Reprendre à 1:13 » (avec la progression) ou « Depuis le début »."""
    xml = 'raketa-resume.xml'

    title = sub = resume_label = restart_label = left = ''
    art = {}
    percent = 0

    def onInit(self):
        for key in ('title', 'sub', 'resume_label', 'restart_label', 'left'):
            self.setProperty(key, getattr(self, key) or '')
        art = self.art or {}
        self.setProperty('fanart', art.get('fanart') or art.get('thumb') or '')
        self.setProperty('poster', art.get('poster') or art.get('thumb') or '')
        try:
            self.getControl(3303).setPercent(max(1, min(100, int(self.percent))))
        except (RuntimeError, TypeError):
            pass
        self.setFocusId(3301)

    def onClick(self, control_id):
        if control_id == 3301:
            self.finish('resume')
        elif control_id == 3302:
            self.finish('restart')


class TracksPanel(_Base):
    """Audio et sous-titres : trois colonnes, le choix s'applique tout de suite."""
    xml = 'raketa-tracks.xml'

    start = 'audio'
    LISTS = {'audio': 4101, 'subs': 4102, 'settings': 4103}

    def onInit(self):
        from . import tracks
        self.tracks = tracks
        self.props = self.state()
        self.fill()
        # Une colonne vide (une seule piste audio, par exemple) ne peut pas prendre le focus :
        # on passe à la suivante, sinon la télécommande n'aurait plus rien à sélectionner.
        wanted = self.LISTS.get(self.start, 4101)
        order = [wanted] + [c for c in (4102, 4103, 4101) if c != wanted]
        self.setFocusId(next((c for c in order if self.getControl(c).size()), 4103))
        import threading
        threading.Thread(target=self._close_when_stopped).start()

    def _close_when_stopped(self):
        """La vidéo se termine ou s'arrête : le panneau ne doit pas rester seul à l'écran."""
        monitor = kodi.monitor()
        while not self.closed and not monitor.waitForAbort(1):
            if not kodi.playing_video():
                self.finish(None)
                break

    def state(self, playerid=None):
        from . import player
        self.info = player._playing_info()
        found = self.tracks.state(playerid)
        try:
            ours = '/voices/' in xbmc.Player().getPlayingFile()
        except RuntimeError:
            ours = False                 # (une vidéo envoyée d'un téléphone par-dessus : ses pistes à elle)
        return self.tracks.offered(found, self.info) if ours else found

    def fill(self):
        # « Autre langue… » : seulement pour un titre lancé par Raketa Flow (il sait quoi chercher).
        rows = {4101: self.tracks.audio_rows(self.props, bool(self.info.get('play_url'))),
                4102: self.tracks.subtitle_rows(self.props), 4103: self.tracks.setting_rows(self.props)}
        self.setProperty('has_audio', 'true' if rows[4101] else '')
        self.setProperty('subs_state', self.tracks.subtitle_state(self.props))
        for control_id, entries in rows.items():
            control = self.getControl(control_id)
            kodi.screen_free()
            position = control.getSelectedPosition() if control.size() else -1
            items = []
            chosen = 0
            for number, row in enumerate(entries):
                item = xbmcgui.ListItem(row['label'], row['label2'])
                item.setProperty('index', str(row['index']))
                item.setProperty('selected', 'true' if row['selected'] else '')
                if row['selected']:
                    chosen = number
                items.append(item)
            control.reset()
            control.addItems(items)
            if items:
                control.selectItem(position if 0 <= position < len(items) else chosen)

    def refresh(self):
        xbmc.sleep(250)
        self.props = self.state(self.props.get('playerid'))
        self.fill()

    def onClick(self, control_id):
        if control_id not in (4101, 4102, 4103) or self.closed:      # (OK appuyé deux fois : une seule compte)
            return
        item = self.selected(control_id, 'index')
        if not item:
            return
        index = item['index']
        playerid = self.props.get('playerid', 1)
        if control_id == 4101 and (index == 'source' or index.startswith('voice:')):
            self.finish(index)
        elif control_id == 4101:
            # Un clic suffit : la langue change et la vidéo revient à l'écran.
            self.finish(None)
            self.tracks.choose_audio(self.props, index)
        elif control_id == 4102 and index == 'search':
            self.finish('subsearch')
        elif control_id == 4102 and index == 'auto':
            self.finish('subauto')
        elif control_id == 4102:
            self.tracks.set_subtitle(playerid, index)
            self.refresh()
        else:
            self.finish(index)


class InstallScreen(_Base):
    """Installation des modules : étapes à gauche, diaporama des fonctions à droite.

    La télécommande reste active : ← → changent d'image, OK ou Retour continuent en arrière-plan
    pendant l'installation, puis « Terminer » ou « Réessayer ce qui manque ».
    """
    xml = 'raketa-install.xml'

    job = None
    slides = ()
    rows = ()                    # (la liste des étapes peut encore être vide quand la fenêtre s'ouvre)
    SLIDE_SECONDS = 7

    def onInit(self):
        from .kodi import T
        self.T = T
        self.slide = 0
        self.ticks = 0
        self.shown = 0
        self.setProperty('title', T(32850))
        self.setProperty('hint', T(32851))
        self.items = self.getControl(5100)
        self.picks, self.row = {}, []
        from . import showcase
        for index, name in enumerate(showcase.CHANNELS):
            self.setProperty('ch.%d' % (index + 1), name)
        self._show_slide(0)
        self.render()
        self.setFocusId(5301)
        import threading
        for target in (self._loop, self._load_showcase):
            worker = threading.Thread(target=target)
            worker.daemon = True
            worker.start()

    def _load_showcase(self):
        """Les vrais titres du moment, dès que vStream (qui porte la clé TMDb) est installé."""
        from . import kodi, showcase
        monitor = kodi.monitor()
        lang = 'en' if kodi.setting('ui_language', 'fr') == 'en' else 'fr'
        pools = showcase.load(lang, wait=lambda seconds: self.closed or monitor.waitForAbort(seconds))
        if self.closed or not pools:
            return
        self.picks, self.row = showcase.assign(pools)
        for index in range(showcase.ROW):
            entry = self.row[index] if index < len(self.row) else {}
            self.setProperty('row.%d.poster' % (index + 1), entry.get('poster', ''))
        self._show_slide(self.slide, keep_timer=True)

    def _loop(self):
        monitor = kodi.monitor()
        while not self.closed and not monitor.abortRequested():
            self.render()
            self.ticks += 1
            if self.ticks >= self.SLIDE_SECONDS * 2:
                self._show_slide(self.slide + 1)
            monitor.waitForAbort(0.5)

    def _show_slide(self, index, keep_timer=False):
        if not self.slides:
            return
        from . import showcase
        if not keep_timer:
            self.ticks = 0
        self.slide = index % len(self.slides)
        kind, title, text = self.slides[self.slide][:3]
        entry = getattr(self, 'picks', {}).get(kind) or {}
        self.setProperty('m.name', entry.get('name', ''))
        self.setProperty('m.meta', showcase.meta_line(entry) if entry else '')
        self.setProperty('m.overview', entry.get('overview', ''))
        self.setProperty('m.poster', entry.get('poster', ''))
        self.setProperty('m.fanart', entry.get('fanart', ''))
        self.setProperty('slide.kind', kind)
        self.setProperty('slide.title', self.T(title))
        self.setProperty('slide.text', self.T(text))
        self.setProperty('slide.count', '%d / %d      ←  →' % (self.slide + 1, len(self.slides)))

    def render(self):
        job = self.job
        if job is None:
            return
        steps = list(job.steps)
        try:
            if self.items.size() != len(steps):
                self.items.reset()
                self.rows = [xbmcgui.ListItem(s['name']) for s in steps]      # (relues par getListItem, elles
                self.items.addItems(self.rows)                                # retiendraient tous les scripts)
            for item, step in zip(self.rows, steps):
                item.setLabel(step['name'])
                item.setLabel2(step['note'] or '')
                item.setProperty('state', step['state'])
            running = [i for i, s in enumerate(steps) if s['state'] == 'run']
            if running and running[0] != self.shown:
                self.shown = running[0]
                self.items.selectItem(running[0])
            self.getControl(5303).setPercent(max(1, job.pct))
        except (RuntimeError, TypeError):
            return
        self.setProperty('pct', '%d %%' % job.pct)
        self.setProperty('status', job.status)
        if job.done:
            ready, missing = job.counts()
            self.setProperty('title', self.T(32864) if not missing else self.T(32863) % (ready, missing))
            self.setProperty('hint', self.T(32888))
            self.setProperty('button', self.T(32853))
            self.setProperty('retry', self.T(32854) if missing else '')
        else:
            self.setProperty('button', self.T(32852))
            self.setProperty('retry', '')

    def onAction(self, action):
        action_id = action.getId()
        if action_id in (1, 2) and self.getFocusId() in (5301, 5302, 5300):
            self._show_slide(self.slide + (1 if action_id == 2 else -1))
            return
        if action_id in ACTION_BACK:
            self.finish('done' if self.job and self.job.done else 'background')

    def onClick(self, control_id):
        if control_id == 5301:
            self.finish('done' if self.job and self.job.done else 'background')
        elif control_id == 5302:
            self.finish('retry')


class AudioSyncDialog(_Base):
    """Calage du son par-dessus la vidéo : ◀ ▶ changent le décalage tout de suite (on entend le
    résultat), OK le garde pour toutes les vidéos, Retour remet l'ancien."""
    xml = 'raketa-audiosync.xml'

    value = 0
    EARLIER, LATER = 1, 2            # flèches gauche / droite de la télécommande

    def onInit(self):
        import threading
        self.show_value()
        self.setFocusId(3201)
        threading.Thread(target=self._close_when_stopped).start()

    def _close_when_stopped(self):
        """Vidéo finie ou arrêtée : la fenêtre ne reste pas seule sur l'accueil. (La vidéo de test recommence
        toutes les 10 s : un court instant sans image n'est pas une fin.)"""
        monitor, without = kodi.monitor(), 0
        while not self.closed and not monitor.waitForAbort(1):
            without = 0 if kodi.playing_video() else without + 1
            if without >= 3:
                self.finish('cancel')
                break

    def show_value(self):
        from . import audiosync
        self.setProperty('value', audiosync.describe(self.value))

    def step(self, delta):
        from . import audiosync
        wanted = audiosync.clamp(self.value + delta)
        if wanted != self.value:
            self.value = wanted
            audiosync.trying(wanted)
            self.show_value()

    def onAction(self, action):
        from . import audiosync
        action_id = action.getId()
        if action_id == self.EARLIER:
            self.step(audiosync.STEP_MS)
        elif action_id == self.LATER:
            self.step(-audiosync.STEP_MS)
        elif action_id in ACTION_BACK:
            self.finish('cancel')

    def onClick(self, control_id):
        from . import audiosync
        if control_id == 3201:
            self.finish('keep')
        elif control_id == 3202:
            self.step(-self.value)
        elif control_id == 3203:
            self.step(audiosync.STEP_MS)
        elif control_id == 3204:
            self.step(-audiosync.STEP_MS)
