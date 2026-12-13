# -*- coding: utf-8 -*-
"""Pas plus de N appels à vStream en même temps.

Chaque rangée de l'accueil lance l'extension Raketa Flow, qui lance vStream : sur une box à 2 Go,
changer vite de rubrique empilait des dizaines d'appels et Android fermait Kodi faute de mémoire.
Les appels attendent ici leur tour (un fichier par place occupée, partagé entre les appels) ; une
rangée qui n'est plus affichée abandonne son tour.
"""
import os
import time

STALE_AFTER = 90        # place tenue plus longtemps : appel planté, on la reprend


class Slot(object):
    def __init__(self, folder, places=2, wait=60.0, still_wanted=lambda: True, sleep=time.sleep):
        self.folder = folder
        self.places = max(1, places)
        self.wait = wait
        self.still_wanted = still_wanted
        self.sleep = sleep
        self.path = None

    def _try(self):
        now = time.time()
        for index in range(self.places):
            path = os.path.join(self.folder, 'slot%d' % index)
            try:
                if os.path.exists(path) and now - os.path.getmtime(path) > STALE_AFTER:
                    os.remove(path)
            except OSError:
                pass
            try:
                handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except OSError:
                continue
            os.write(handle, str(os.getpid()).encode('ascii'))
            os.close(handle)
            return path
        return None

    def acquire(self):
        """True quand une place est prise ; False si l'attente est trop longue ou inutile."""
        if not os.path.isdir(self.folder):
            try:
                os.makedirs(self.folder)
            except OSError:
                pass
        begin = time.time()
        while True:
            self.path = self._try()
            if self.path:
                return True
            if time.time() - begin > self.wait or not self.still_wanted():
                return False
            self.sleep(0.3)

    def release(self):
        if self.path:
            try:
                os.remove(self.path)
            except OSError:
                pass
            self.path = None

    def __enter__(self):
        self.acquired = self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False


def places():
    """2 places sur une petite box, 4 avec le profil « box puissante »."""
    from . import kodi
    return 4 if kodi.setting_bool('powerful_box', False) else 2


def vstream_slot(still_wanted=lambda: True):
    from . import kodi
    return Slot(os.path.dirname(kodi.profile_path('slots', 'x')), places(), still_wanted=still_wanted)
