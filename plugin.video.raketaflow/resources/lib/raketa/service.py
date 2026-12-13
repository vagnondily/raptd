# -*- coding: utf-8 -*-
"""Service : mémorise la position de lecture et rafraîchit la TV en arrière-plan."""
import json

import xbmc

from . import kodi, player

SCAN_AGES = (0, 24 * 3600, 7 * 24 * 3600)   # jamais, chaque jour, chaque semaine


class Tracker(xbmc.Player):
    """Suit les lectures lancées par Raketa Flow pour la reprise et « Continuer à regarder »."""

    def __init__(self):
        xbmc.Player.__init__(self)
        self.info = None
        self.position = 0
        self.total = 0

    def onAVStarted(self):
        raw = kodi.HOME.getProperty(player.PLAYING_PROPERTY)
        self.info = json.loads(raw) if raw else None
        self.position = self.total = 0

    def tick(self):
        if self.info and self.isPlayingVideo():
            try:
                self.position = self.getTime()
                self.total = self.getTotalTime()
            except RuntimeError:
                pass

    def _save(self, ended=False):
        info, self.info = self.info, None
        kodi.HOME.clearProperty(player.PLAYING_PROPERTY)
        if not info or not info.get('key') or not self.total:
            return
        position = self.total if ended else self.position
        fields = dict((k, info[k]) for k in ('kind', 'title', 'year', 'tmdb', 'show', 'season', 'episode',
                                             'art', 'play_url', 'show_key') if info.get(k) not in (None, ''))
        player.resume_store().save_position(info['key'], position, self.total, **fields)
        player.bump_continue_row()
        kodi.log('Position enregistrée : %s à %ds/%ds' % (info['key'], position, self.total))

    def onPlayBackStopped(self):
        self._save()

    def onPlayBackEnded(self):
        self._save(ended=True)


def run():
    monitor = xbmc.Monitor()
    tracker = Tracker()
    kodi.log('Service démarré')
    player.publish_continue_flag()
    waited = 0
    scan_checked = False
    while not monitor.abortRequested():
        tracker.tick()
        if not scan_checked and waited >= 90:
            scan_checked = True
            _maybe_scan_tv()
        if monitor.waitForAbort(5):
            break
        waited += 5
    tracker._save()


def _maybe_scan_tv():
    """Analyse des chaînes au démarrage si la dernière date de plus d'un jour (ou d'une semaine)."""
    from . import iptvkodi
    max_age = SCAN_AGES[min(2, max(0, kodi.setting_int('iptv_auto', 1)))]
    if not max_age or not iptvkodi.configured_sources() or xbmc.Player().isPlaying():
        return
    age = iptvkodi.last_scan_age()
    if age is None or age > max_age:
        kodi.log('Analyse TV automatique')
        iptvkodi.iptv_scan(background=True)
