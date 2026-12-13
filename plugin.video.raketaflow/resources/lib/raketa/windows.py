# -*- coding: utf-8 -*-
"""Fenêtres par-dessus la vidéo : « Passer l'intro », « Épisode suivant », recommandations de fin.

Les mises en page sont dans resources/skins/default/1080i/ (le skin Raketa Flow peut les
remplacer en fournissant un fichier du même nom).
"""
import xbmcgui

from . import kodi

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

    def finish(self, result):
        self.result = result
        self.closed = True
        self.close()

    def onAction(self, action):
        if action.getId() in ACTION_BACK:
            self.finish('cancel')


class SkipDialog(_Base):
    """Bouton « Passer l'intro / le récap / le générique », focus direct : OK suffit."""
    xml = 'raketa-skip.xml'

    label = ''

    def onInit(self):
        self.setProperty('label', self.label)
        self.setFocusId(3101)

    def onClick(self, control_id):
        if control_id == 3101:
            self.finish('skip')


class UpNextDialog(_Base):
    """Carte « Épisode suivant dans 10 s » : Lire maintenant / Annuler."""
    xml = 'raketa-upnext.xml'

    upcoming = {}
    seconds = 10

    def onInit(self):
        for key in ('label', 'name', 'thumb', 'fanart', 'plot'):
            self.setProperty(key, self.upcoming.get(key) or '')
        self.tick(self.seconds)
        self.setFocusId(3001)

    def tick(self, seconds):
        self.setProperty('countdown', str(max(0, int(seconds))))

    def onClick(self, control_id):
        if control_id == 3001:
            self.finish('play')
        elif control_id == 3002:
            self.finish('cancel')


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
            item.setArt(entry.get('art') or {})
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
            item = self.getControl(3201).getSelectedItem()
            if item:
                self.finish({'path': item.getProperty('path'), 'folder': item.getProperty('folder') == 'true'})
        elif control_id == 3202:
            self.finish('cancel')


class ResumeDialog(_Base):
    """Reprise façon Netflix : « Reprendre à 1:13 » (avec la progression) ou « Depuis le début »."""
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
