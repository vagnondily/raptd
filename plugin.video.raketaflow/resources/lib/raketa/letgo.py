# -*- coding: utf-8 -*-
"""Vidéo quittée alors que son serveur ne dit plus rien : Kodi est débloqué tout de suite.

Pour arrêter une vidéo, Kodi 21 attend la fin de sa demande en cours, et tout l'écran attend avec lui. Si
l'hébergeur s'est tu ou si le réseau est coupé, il insiste trois fois 20 s : après Retour, la box paraissait
plantée pendant une minute. Rien, dans Kodi, ne permet d'abréger. Mais sa connexion appartient au même
programme que ce script : elle est coupée ici, et seulement elle (même serveur, même port).

La première moitié n'a pas besoin de Kodi.
"""
import os
import re
import socket
import stat
import threading
import time
from urllib.parse import urlsplit

SYN_SENT = 2                 # connexion demandée, sans réponse (état TCP de Linux)
EVERY = 0.1                  # s
PATIENCE = 30                # s
CALM = 5                     # s : plus rien à couper depuis ce temps : Kodi a renoncé
CHANNEL_CALM, CHANNEL_PATIENCE = 1, 2.5      # s : pour une chaîne, dont la vidéo vient parfois d'un autre serveur
GRACE = 0.4                  # s : laissées à Kodi pour s'arrêter normalement
LOOK = 0.2                   # s : le service regarde si une vidéo est à quitter
DEAF = 3                     # regards : la vidéo a disparu sans que sa fin soit annoncée, Kodi attend son serveur


def where(url, addresses=None):
    """« port adresse adresse… » du serveur d'une vidéo, à demander tant que le réseau marche ; '' sinon."""
    try:
        parts = urlsplit(url.partition('|')[0])
        port = parts.port or {'http': 80, 'https': 443}.get(parts.scheme)
        if not port or not parts.hostname:
            return ''
        found = addresses or socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
        return ' '.join([str(port)] + sorted(set(one[4][0] for one in found)))
    except (OSError, ValueError):
        return ''


def _numbers():
    try:
        return [int(name) for name in os.listdir('/proc/self/fd')]
    except (OSError, ValueError):
        return range(3, 1024)


def _open_copy(number):
    """Copie d'une connexion de ce programme (Kodi garde et ferme la sienne), ou None."""
    copy = None
    try:
        copy = os.dup(number)
        if stat.S_ISSOCK(os.fstat(copy).st_mode):
            blocking = os.get_blocking(copy)
            sock = socket.socket(fileno=copy)
            if os.get_blocking(copy) != blocking:        # (délai par défaut choisi par une autre extension)
                os.set_blocking(copy, blocking)
            return sock
    except OSError:
        pass
    if copy is not None:
        os.close(copy)
    return None


def shut(target, asking=()):
    """Coupe les connexions de ce programme vers target (voir where). asking : connexions sans réponse vues au
    tour d'avant (le système ne dit pas vers qui elles vont : coupées si elles attendent encore).
    Renvoie (nombre de coupées, connexions sans réponse vues)."""
    port, _, addresses = target.partition(' ')
    wanted = set(addresses.split())
    done, waiting = 0, set()
    for number in _numbers():
        sock = _open_copy(number)
        if sock is None:
            continue
        try:
            if sock.family not in (socket.AF_INET, socket.AF_INET6) or sock.type != socket.SOCK_STREAM:
                continue
            try:
                peer = sock.getpeername()
                mine = str(peer[1]) == port and peer[0].replace('::ffff:', '') in wanted
            except OSError:
                if sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 1)[0] != SYN_SENT:
                    continue
                inode = os.fstat(sock.fileno()).st_ino
                waiting.add(inode)
                mine = inode in asking
            if mine:
                sock.shutdown(socket.SHUT_RDWR)
                done += 1
        except (OSError, AttributeError):        # (AttributeError : TCP_INFO absent de ce système)
            pass
        finally:
            sock.close()
    return done, waiting


def cut(target, busy, first=lambda: None, nap=time.sleep, clock=time.time, calm=CALM,
        patience=PATIENCE):
    """Coupe, et recoupe tant que busy() : Kodi redemande la suite deux fois avant de renoncer. first() :
    appelée à la première coupure. S'arrête d'elle-même quand il n'y a plus rien à couper. Renvoie le nombre
    de connexions coupées."""
    begun = last = clock()
    total, waiting = 0, set()
    while target and busy() and clock() - begun < patience and clock() - last < calm:
        done, waiting = shut(target, waiting)
        if done:
            last = clock()
            if not total:
                first()
        total += done
        nap(EVERY)
    return total


# --- Dans Kodi ----------------------------------------------------------------------------------

ORDER = 'raketa.leave'       # vidéo à quitter (voir Guard)
HOST = 'raketa.letgo'        # serveur de la vidéo donnée à Kodi (voir where)
GIVEN = 'raketa.letgo.url'   # l'adresse à laquelle HOST correspond
DONE = 'raketa.letgo.done'   # Kodi n'attend plus rien : l'arrêter est immédiat
BACK = 'raketa.backstop'     # posé par l'apparence : elle arrête la vidéo elle-même si le service ne répond pas
FULL_SCREEN = 'Window.IsActive(fullscreenvideo) | Window.IsActive(fullscreenlivetv)'
# Chaîne de la TV dont ni l'image ni le son ne sont encore là.
OPENING_CHANNEL = ('Player.HasMedia + !Player.HasVideo + !Player.HasAudio + '
                   'String.StartsWith(Player.Filenameandpath,pvr://)')


def remember(url):
    """Avant de donner cette adresse à Kodi : son serveur, noté tant que le réseau marche."""
    from . import kodi
    target = where(url) if url.startswith(('http://', 'https://')) else ''
    kodi.HOME.setProperty(GIVEN, url.partition('|')[0])
    if target:
        kodi.HOME.setProperty(HOST, target)
    else:
        kodi.HOME.clearProperty(HOST)


def adopt(url):
    """Vidéo que Raketa Flow n'a pas donnée elle-même à Kodi (torrent, autre extension) : son serveur aussi est
    noté, à la place de celui d'un lien qui n'est jamais parti. Renvoie ce qui est noté, à rendre à forget()
    quand elle est finie."""
    from . import kodi
    if '/raketa/' not in url and (kodi.HOME.getProperty(GIVEN) != url.partition('|')[0]
                                  or not kodi.HOME.getProperty(HOST)):      # (même adresse lue une deuxième fois)
        target = where(url)
        if target or not url.startswith(('http://', 'https://')):       # (serveur introuvable : on garde)
            remember(url)
    return kodi.HOME.getProperty(HOST)


def forget(target):
    """Vidéo finie. (La suivante est peut-être déjà notée : elle reste.)"""
    from . import kodi
    if target and kodi.HOME.getProperty(HOST) == target:
        kodi.HOME.clearProperty(HOST)


def drop(url):
    """Ouverture abandonnée (Retour) : la connexion est coupée, Kodi renonce tout seul. DONE dit quand."""
    from . import kodi
    kodi.HOME.clearProperty(DONE)
    kodi.HOME.setProperty(ORDER, 'drop %s' % (relay_ident(url) or '* ' + kodi.HOME.getProperty(HOST)))


def stop(patience=1.0):
    """Arrête la vidéo en cours, sans que Kodi attende son serveur. C'est le service qui le fait ; s'il ne
    répond pas, l'arrêt habituel."""
    from . import kodi
    monitor = kodi.monitor()
    kodi.HOME.setProperty(ORDER, 'stop')
    end = time.time() + patience
    while kodi.HOME.getProperty(ORDER) == 'stop' and time.time() < end:
        if monitor.waitForAbort(0.05):
            break
    if kodi.HOME.getProperty(ORDER) == 'stop':
        kodi.HOME.clearProperty(ORDER)
        kodi.stop_player()


def order_stop():
    """stop(), sans attendre (rappels de Kodi : ils ne doivent jamais traîner)."""
    from . import kodi
    kodi.HOME.setProperty(ORDER, 'stop')


def relay_ident(url):
    match = re.search(r'127\.0\.0\.1:\d+/raketa/(\w+)', url)
    return match.group(1) if match else ''


class Guard(threading.Thread):
    """Fil du service qui arrête les vidéos quittées.

    Pendant que Kodi attend un serveur, plus aucun script ne peut lui parler, pas même lire une propriété :
    tout ce qu'il faut est donc su d'avance (host, le serveur de la vidéo ; endings, qui change quand elle est
    finie). Ordres, posés dans ORDER :
    - « back » : l'utilisateur a quitté le plein écran avec Retour ;
    - « stop » : bouton Arrêter, ou une autre extension de Raketa Flow ;
    - « opening » : la petite fenêtre « Chargement » d'une chaîne qui s'ouvre a été fermée ;
    - « drop <vidéo du relais> » ou « drop * <serveur> » : ouverture abandonnée, à couper sans arrêter Kodi."""

    def __init__(self, release, abandon=lambda: None, relayed=lambda: False, alive=lambda: True):
        threading.Thread.__init__(self, name='raketa-retour')
        self.daemon = True
        self.release = release                   # coupe la vidéo du relais (« * » : celle en cours)
        self.abandon = abandon                   # dit au service que la chaîne qui s'ouvre n'est plus voulue
        self.relayed = relayed                   # la vidéo en cours passe par le relais
        self.alive = alive                       # Kodi a une vidéo (répond même quand tout l'écran attend)
        self.host, self.endings, self.opened, self.closed = '', 0, 0, threading.Event()
        self.playing = False                     # une vidéo ou une chaîne joue, ou s'ouvre
        self.stoppable = True                    # chaîne que Kodi arrête sans attendre son serveur

    def run(self):
        from . import kodi
        gone = 0
        while not self.closed.wait(LOOK):
            try:
                order = kodi.HOME.getProperty(ORDER)
                gone = gone + 1 if self.playing and not order and not self.alive() else 0
                if gone >= DEAF:
                    self.playing = False         # (une seule fois par vidéo)
                    self._free()
                if order:
                    kodi.HOME.clearProperty(ORDER)
                    self.obey(order)
            except Exception as error:
                kodi.log('Vidéo à quitter : %s' % error)

    def obey(self, order):
        import xbmc
        from . import kodi
        word, _, what = order.partition(' ')
        if word == 'drop':
            if not what.startswith('*'):
                self.release(what)
                kodi.HOME.setProperty(DONE, '1')
                return
            self._cut(what[2:], lambda: kodi.HOME.setProperty(DONE, '1'))
            return
        if word == 'back':
            for _ in range(8):                   # l'écran d'avant n'est pas encore revenu
                if not xbmc.getCondVisibility(FULL_SCREEN) or self.closed.wait(LOOK):
                    break
            else:
                kodi.HOME.clearProperty(BACK)
                return                           # de nouveau en plein écran : il regarde toujours
        kodi.HOME.clearProperty(BACK)
        if word == 'opening' and self.closed.wait(0.1):
            return                               # (fermée aussi quand l'image arrive : on vérifie juste après)
        if xbmc.getCondVisibility(OPENING_CHANNEL):
            if word != 'opening' or not xbmc.getCondVisibility('Window.IsVisible(busydialog)'):
                self._leave_channel()
            return
        if word == 'opening' or not xbmc.getCondVisibility('Player.HasMedia'):
            return
        endings = self.endings
        kodi.stop_player()
        # Serveur bavard : c'est déjà fait. (Coupée avant l'arrêt, la vidéo passerait pour finie.)
        if self.closed.wait(GRACE) or self.endings != endings:
            return
        self.release('*')
        total = self._cut(self.host, endings=endings)
        kodi.log('Vidéo quittée, serveur muet : %d connexion(s) coupée(s)' % total)

    def _free(self):
        """Touche Stop de la télécommande, long appui sur Retour, application du téléphone : ces arrêts vont
        droit à Kodi, sans passer par ici. Il oublie la vidéo aussitôt, mais tout l'écran attend que son
        serveur réponde (jusqu'à une minute), et la fin n'est annoncée qu'après. (Pas de getCondVisibility
        ici : il attendrait lui aussi.)"""
        from . import kodi
        endings, target = self.endings, self.host or kodi.HOME.getProperty(HOST)
        if self.relayed():
            self.release('*')
        total = cut(target, lambda: self.endings == endings and not self.closed.is_set() and not self.alive())
        kodi.log('Vidéo arrêtée, Kodi attendait encore son serveur : %d connexion(s) coupée(s)' % total)

    def _leave_channel(self):
        """Chaîne quittée avant son image : sans rien faire, Kodi la garderait jusqu'à 30 s."""
        from . import kodi
        endings, opened, host = self.endings, self.opened, self.host

        def waiting():
            return self.endings == endings and self.opened == opened and not self.closed.is_set()
        self.abandon()
        # Les deux à la fois : l'arrêt seul attend parfois le serveur ; la coupure seule ne suffit pas quand la
        # liste vient d'un serveur et les morceaux de vidéo d'un autre. Et tant que Kodi ouvre cette chaîne,
        # il oublie celle qu'on choisit ensuite.
        if self.stoppable:
            kodi.stop_player()
        total = cut(host, waiting, calm=CHANNEL_CALM, patience=CHANNEL_PATIENCE)
        kodi.log('Chaîne quittée pendant son ouverture : %d connexion(s) coupée(s)' % total)

    def _cut(self, target, first=lambda: None, endings=None):
        endings = self.endings if endings is None else endings
        return cut(target, lambda: self.endings == endings and not self.closed.is_set(), first)

    def ended(self):
        self.endings += 1
        self.host, self.playing = '', False
