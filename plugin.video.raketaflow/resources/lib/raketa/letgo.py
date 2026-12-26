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
import struct
import threading
import time
from urllib.parse import urlsplit

PEERNAME = 28                # SO_PEERNAME (Linux) : dit aussi vers qui va une connexion encore sans réponse
TCP_INFO, SYN_SENT = 11, 2   # (Linux) état d'une connexion : demandée, encore aucune réponse
STUCK = 2                    # s : sans aucune réponse depuis ce temps, cet autre serveur est mort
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
        # Regardé avant de copier : fermer la copie d'un fichier lèverait les verrous des bases de Kodi.
        if not stat.S_ISSOCK(os.fstat(number).st_mode):
            return None
        copy = os.dup(number)
        blocking = os.get_blocking(copy)
        sock = socket.socket(fileno=copy)
        if os.get_blocking(copy) != blocking:            # (délai par défaut choisi par une autre extension)
            os.set_blocking(copy, blocking)
        return sock
    except OSError:
        pass
    if copy is not None:
        os.close(copy)
    return None


def _peer(sock):
    """(adresse, port) à l'autre bout, même si le serveur n'a pas encore répondu (getpeername refuse alors :
    toute connexion lente à s'ouvrir était coupée, d'où qu'elle vienne). None : pas une connexion."""
    if sock.type != socket.SOCK_STREAM:
        return None
    if sock.family == socket.AF_INET:
        raw = sock.getsockopt(socket.SOL_SOCKET, PEERNAME, 16)
        return socket.inet_ntop(socket.AF_INET, raw[4:8]), struct.unpack('!H', raw[2:4])[0]
    if sock.family == socket.AF_INET6:
        raw = sock.getsockopt(socket.SOL_SOCKET, PEERNAME, 28)
        address = socket.inet_ntop(socket.AF_INET6, raw[8:24])
        return address.replace('::ffff:', ''), struct.unpack('!H', raw[2:4])[0]
    return None


def shut(target):
    """Coupe les connexions de ce programme vers target (voir where), celles qui attendent encore une réponse
    comprises, et aucune autre. Renvoie le nombre de connexions coupées."""
    port, _, addresses = target.partition(' ')
    wanted = set(addresses.split())
    done = 0
    for number in _numbers():
        sock = _open_copy(number)
        if sock is None:
            continue
        try:
            peer = _peer(sock)
            if peer and str(peer[1]) == port and peer[0] in wanted:
                sock.shutdown(socket.SHUT_RDWR)
                done += 1
        except OSError:                          # (pas reliée, ou déjà fermée)
            pass
        finally:
            sock.close()
    return done


def shut_dead(since, dead, now):
    """Coupe aussi les connexions qu'un autre serveur laisse sans la moindre réponse depuis STUCK secondes. (Une
    vidéo en morceaux vient parfois d'un deuxième serveur ; son lecteur le redemande six fois, 30 s à chaque fois.)
    since : {connexion : sans réponse depuis} et dead : serveurs morts, gardés d'un appel à l'autre. Une demande
    seulement lente n'est pas touchée. Renvoie le nombre de connexions coupées."""
    done, seen = 0, {}
    for number in _numbers():
        sock = _open_copy(number)
        if sock is None:
            continue
        try:
            peer = _peer(sock)
            if peer and sock.getsockopt(socket.IPPROTO_TCP, TCP_INFO, 1)[0] == SYN_SENT:
                ident = os.fstat(sock.fileno()).st_ino
                seen[ident] = since.get(ident, now)
                if peer in dead or now - seen[ident] >= STUCK:
                    dead.add(peer)
                    sock.shutdown(socket.SHUT_RDWR)
                    done += 1
        except OSError:
            pass
        finally:
            sock.close()
    since.clear()
    since.update(seen)
    return done


def cut(target, busy, first=lambda: None, nap=time.sleep, clock=time.time, calm=CALM,
        patience=PATIENCE):
    """Coupe, et recoupe tant que busy() : Kodi redemande la suite deux fois avant de renoncer. first() :
    appelée à la première coupure. S'arrête d'elle-même quand il n'y a plus rien à couper. Renvoie le nombre
    de connexions coupées."""
    begun = last = clock()
    total, since, dead = 0, {}, set()
    # (Un serveur ne répond pas : son lecteur y revient toutes les secondes, jusqu'à dix fois pour une chaîne.)
    while target and busy() and clock() - begun < (PATIENCE if dead else patience) \
            and (clock() - last < (CALM if dead else calm) or since):
        done = shut(target) + shut_dead(since, dead, clock())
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
    return target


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


def drop(url, target=None):
    """Ouverture abandonnée (Retour) : la connexion est coupée, Kodi renonce tout seul. DONE dit quand.
    target : son serveur, si un autre titre a déjà noté le sien."""
    from . import kodi
    kodi.HOME.clearProperty(DONE)
    kodi.HOME.setProperty(ORDER, 'drop %s' % (
        relay_ident(url) or '* ' + (kodi.HOME.getProperty(HOST) if target is None else target)))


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
        self.cutting = False                     # run() coupe déjà : _watch_end n'a rien à faire

    def run(self):
        from . import kodi
        deaf = threading.Thread(target=self._watch_end, name='raketa-fin')
        deaf.daemon = True
        deaf.start()
        while not self.closed.wait(LOOK):
            try:
                order = kodi.HOME.getProperty(ORDER)
                if order:
                    kodi.HOME.clearProperty(ORDER)
                    self.obey(order)
            except Exception as error:
                kodi.log('Vidéo à quitter : %s' % error)
            self.cutting = False

    def _forget_back(self):
        """Le plein écran de la vidéo qu'on vient d'arrêter s'est fermé avec elle, et l'a annoncé comme un Retour.
        Lu un instant plus tard, cet ordre arrêtait la vidéo suivante, à peine ouverte : son bon lien passait pour
        mort, et la recherche repartait."""
        from . import kodi
        if kodi.HOME.getProperty(ORDER) == 'back':
            kodi.HOME.clearProperty(ORDER)
            kodi.HOME.clearProperty(BACK)

    def _watch_end(self):
        """Vidéo disparue sans que sa fin soit annoncée. Dans son propre fil : quand Kodi se fige, run() reste
        bloqué sur la première question qu'il lui pose. (Touche Stop : l'écran vidéo se ferme, l'apparence donne
        l'ordre « back », et run() attendait de savoir si le plein écran était encore là. 40 s.)"""
        from . import kodi
        gone = 0
        while not self.closed.wait(LOOK):
            try:
                gone = gone + 1 if self.playing and not self.cutting and not self.alive() else 0
                if gone >= DEAF:
                    gone, self.playing = 0, False        # (une seule fois par vidéo)
                    self._free()
            except Exception as error:
                kodi.log('Vidéo finie : %s' % error)

    def obey(self, order):
        import xbmc
        from . import kodi
        word, _, what = order.partition(' ')
        if word == 'drop':
            if not what.startswith('*'):
                self.release(what)
                kodi.HOME.setProperty(DONE, '1')
            elif self.playing or self.alive():
                self._cut(what[2:], lambda: kodi.HOME.setProperty(DONE, '1'))
            else:
                kodi.HOME.setProperty(DONE, '1')     # déjà finie : couper toucherait la vidéo suivante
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
            self._forget_back()
            return
        self._forget_back()                  # (avant de couper : ensuite, un Retour peut viser la vidéo suivante)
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
        self.release('*')                  # (pas self.relayed() : pendant l'ouverture, il parle de la vidéo d'avant)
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
        self.cutting = True
        total = cut(host, waiting, calm=CHANNEL_CALM, patience=CHANNEL_PATIENCE)
        kodi.log('Chaîne quittée pendant son ouverture : %d connexion(s) coupée(s)' % total)

    def _cut(self, target, first=lambda: None, endings=None):
        """Coupe jusqu'à la fin de cette vidéo, et jamais la suivante : souvent chez le même hébergeur, elle
        échouait aussitôt, et son lien passait pour mort."""
        self.cutting = True
        endings = self.endings if endings is None else endings
        stopped = not self.alive()

        def busy():
            nonlocal stopped
            if self.endings != endings or self.closed.is_set():
                return False
            if self.alive():
                return not stopped               # arrêtée, puis de nouveau une vidéo : c'est la suivante
            stopped = True
            return True
        return cut(target, busy, first)

    def ended(self):
        self.endings += 1
        self.host, self.playing = '', False
