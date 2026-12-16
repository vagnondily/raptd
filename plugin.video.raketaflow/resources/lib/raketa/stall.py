# -*- coding: utf-8 -*-
"""Vidéo ou chaîne figée pendant la lecture (réseau coupé ou trop lent).

Quand le réseau tombe, Kodi ne dit pas toujours qu'il « met en mémoire » : la lecture reste
bloquée sur la dernière image, sans rien à l'écran, et on croit que tout a planté. Le service
regarde donc si le temps de la vidéo avance encore. S'il n'avance plus (hors pause), le skin
affiche « Chargement… », puis « Connexion perdue » si ça dure. Si Kodi finit par abandonner
le flux, Raketa Flow relance la même vidéo au même endroit dès que le réseau revient.
"""
# Kodi peut laisser son horloge immobile quelques secondes alors que l'image joue encore ce qu'il
# a gardé en réserve : on attend donc 5 s avant « Chargement… » (sa propre mise en mémoire,
# Player.Caching, s'affiche tout de suite).
SLOW_AFTER = 5.0          # s sans que la vidéo avance : « Chargement… »
LOST_AFTER = 15.0         # s : « Connexion perdue · la vidéo reprendra toute seule »
RECENT = 90.0             # s : une coupure vue dans ce délai explique une fin de lecture soudaine
EARLY_END = 120.0         # s avant la fin : en deçà, une « fin » de lecture n'est pas la vraie fin
PROPERTY = 'raketa.stall'  # '' (rien), 'slow' ou 'lost' : lu par VideoFullScreen.xml


class FreezeWatch(object):
    """Renvoie '' (la vidéo avance), 'slow' ou 'lost' selon le temps passé sans avancer."""

    def __init__(self):
        self.last = None             # dernière position vue (s)
        self.since = None            # depuis quand elle n'a pas bougé
        self.moved = False           # la vidéo a déjà avancé une fois (sinon : démarrage)
        self.last_stall = None       # dernière fois qu'une coupure a été vue
        self.state = ''

    def reset(self):
        self.last = self.since = None
        self.moved = False
        self.state = ''

    def update(self, playing, paused, position, now):
        if not playing or position is None:
            self.reset()
            return self.state
        if paused:
            # En pause, rien n'avance et c'est normal ; à la reprise, on repart de zéro.
            self.last, self.since, self.state = position, now, ''
            return self.state
        if self.last is None or abs(position - self.last) > 0.05:
            self.moved = self.moved or self.last is not None or position > 0
            self.last, self.since, self.state = position, now, ''
            return self.state
        if not self.moved:
            return ''                # le flux n'a pas encore démarré : l'écran de chargement s'en occupe
        frozen = now - self.since
        self.state = 'lost' if frozen >= LOST_AFTER else 'slow' if frozen >= SLOW_AFTER else ''
        if self.state:
            self.last_stall = now
        return self.state

    def new_playback(self):
        """Une nouvelle vidéo démarre : une coupure vue pendant la précédente (ou la bande-annonce
        de la recherche) ne compte pas pour elle."""
        self.reset()
        self.last_stall = None

    def stalled_recently(self, now, within=RECENT):
        return self.last_stall is not None and now - self.last_stall <= within


def interrupted(finished, error, position, total, stalled):
    """La lecture s'est arrêtée à cause du réseau (et pas parce que la vidéo est finie, ni parce
    qu'on a appuyé sur Retour) : une coupure vient d'être vue et Kodi a signalé une erreur, ou une
    « fin » bien avant la vraie fin."""
    if not stalled:
        return False
    if error:
        return True
    return bool(finished and total and position < total - EARLY_END)


# --- Retour du réseau --------------------------------------------------------------------------

# Serveurs toujours en ligne : s'ils répondent, la box a de nouveau Internet.
REFERENCE_HOSTS = (('raw.githubusercontent.com', 443), ('www.google.com', 443))


def _local(host):
    """Serveur de la box elle-même (Elementum sert ses torrents sur 127.0.0.1) : il répond même
    sans Internet, il ne dit donc pas que le réseau est revenu."""
    host = (host or '').lower()
    return host in ('localhost', '::1', '0.0.0.0') or host.startswith('127.')


def hosts_of(urls):
    """Serveurs (nom, port) des adresses http(s) données, sans doublon."""
    from urllib.parse import urlparse
    hosts = []
    for url in urls:
        try:
            parts = urlparse(url or '')
        except ValueError:
            continue
        if parts.scheme in ('http', 'https') and parts.hostname and not _local(parts.hostname):
            target = (parts.hostname, parts.port or (443 if parts.scheme == 'https' else 80))
            if target not in hosts:
                hosts.append(target)
    return hosts


def online(hosts=(), timeout=4, connect=None, should_stop=lambda: False):
    """True si la box joint le serveur de la vidéo ou un serveur de référence (sans rien télécharger).
    should_stop() : Kodi s'arrête (ou la reprise est annulée) : on n'essaie pas le serveur suivant."""
    if connect is None:
        import socket
        connect = socket.create_connection
    for host, port in list(hosts)[:2] + list(REFERENCE_HOSTS):
        if should_stop():
            return False
        try:
            connect((host, port), timeout).close()
            return True
        except Exception:
            continue
    return False
