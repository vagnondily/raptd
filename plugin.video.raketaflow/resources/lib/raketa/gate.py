# -*- coding: utf-8 -*-
"""Pas plus de N appels à vStream en même temps.

Chaque rangée de l'accueil lance l'extension Raketa Flow, qui lance vStream : sur une box à 2 Go,
changer vite de rubrique empilait des dizaines d'appels et Android fermait Kodi faute de mémoire.
Les appels attendent ici leur tour (un fichier par place occupée, partagé entre les appels) ; une
rangée qui n'est plus affichée abandonne son tour.
"""
import os
import threading
import time

STALE_AFTER = 180       # place tenue plus longtemps : appel planté, on la reprend
WANT_FRESH = 3          # un dossier ouvert à la main attend : les rangées de fond le laissent passer


def _aborting():
    """Kodi s'arrête : personne n'attend plus son tour."""
    try:
        from . import kodi       # moniteur partagé : rien de créé dans un fil court
        return kodi.monitor().abortRequested()
    except Exception:            # tests, hors de Kodi
        return False


def _other_process(path):
    """Place tenue par un Kodi d'avant (fermé net par Android pendant le chargement des rangées) :
    tous les appels d'un même Kodi partagent son numéro de processus. Libre tout de suite, au lieu
    de bloquer l'accueil 3 minutes."""
    try:
        with open(path, 'r') as handle:
            owner = handle.read().split('.', 1)[0]
    except (IOError, OSError):
        return False
    return owner.isdigit() and int(owner) != os.getpid()


class Slot(object):
    def __init__(self, folder, places=2, wait=60.0, still_wanted=lambda: True, sleep=time.sleep,
                 priority=False):
        self.folder = folder
        self.places = max(1, places)
        self.wait = wait
        self.still_wanted = still_wanted
        self.sleep = sleep
        self.path = None
        # Dossier ouvert à la main : une place de plus lui est réservée, et tant qu'il attend,
        # les rangées chargées en fond ne prennent pas les places qui se libèrent.
        self.priority = priority
        self.want = None
        self.full = False                 # box pleine : appel laissé passer sans place

    def _someone_waits(self, now):
        try:
            names = os.listdir(self.folder)
        except OSError:
            return False
        for name in names:
            if name.startswith('want'):
                path = os.path.join(self.folder, name)
                try:
                    if now - os.path.getmtime(path) <= WANT_FRESH:
                        return True
                    os.remove(path)
                except OSError:
                    pass
        return False

    def _flag_waiting(self):
        if self.want is None:
            self.want = os.path.join(self.folder, 'want.%d.%d' % (os.getpid(), threading.get_ident()))
        try:
            with open(self.want, 'w') as handle:
                handle.write('1')
        except (IOError, OSError):
            pass

    def _try(self):
        now = time.time()
        if not self.priority and self._someone_waits(now):
            return None
        for index in range(self.places + (1 if self.priority else 0)):
            path = os.path.join(self.folder, 'slot%d' % index)
            try:
                if os.path.exists(path) and (now - os.path.getmtime(path) > STALE_AFTER
                                             or _other_process(path)):
                    os.remove(path)
            except OSError:
                pass
            try:
                handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except OSError:
                continue
            self.token = '%d.%d.%f' % (os.getpid(), threading.get_ident(), now)
            try:
                os.write(handle, self.token.encode('ascii'))
            except OSError:
                # Box pleine : la place ne pourrait plus être rendue. On s'en passe, ce n'est qu'une précaution.
                self.full = True
            finally:
                os.close(handle)
            if self.full:
                try:
                    os.remove(path)
                except OSError:
                    pass
                return None
            return path
        return None

    def acquire(self):
        """True quand une place est prise ; False si l'attente est trop longue ou inutile."""
        if not os.path.isdir(self.folder):
            try:
                os.makedirs(self.folder, exist_ok=True)
            except OSError:
                pass
        begin = time.time()
        try:
            while True:
                self.path = self._try()
                if self.path or self.full:
                    return True
                if time.time() - begin > self.wait or not self.still_wanted() or _aborting():
                    return False
                if self.priority:
                    self._flag_waiting()
                self.sleep(0.3)
        finally:
            if self.want:
                try:
                    os.remove(self.want)
                except OSError:
                    pass
                self.want = None

    def release(self):
        """Libère sa place, et seulement la sienne : si elle a été reprise (appel trop long), le
        nouveau titulaire la garde."""
        if self.path:
            try:
                with open(self.path, 'r') as handle:
                    mine = handle.read() == getattr(self, 'token', None)
                if mine:
                    os.remove(self.path)
            except (IOError, OSError):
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


def vstream_slot(still_wanted=lambda: True, priority=False):
    from . import kodi
    return Slot(os.path.dirname(kodi.profile_path('slots', 'x')), places(), still_wanted=still_wanted,
                priority=priority)
