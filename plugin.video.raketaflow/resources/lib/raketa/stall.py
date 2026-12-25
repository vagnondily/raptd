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
LOST_AFTER_JUMP = 60.0    # s : après une avance ou une reprise, le flux recharge : pas une coupure
JUMP_LIMIT = 120.0        # s : une fin de lecture dans ce délai, sans que la vidéo soit repartie, vient du saut
JUMP_DONE = 4.0           # s de vidéo jouées après le saut : il a réussi
RECENT = 90.0             # s : une coupure vue dans ce délai explique une fin de lecture soudaine
EARLY_END = 120.0         # s avant la fin : en deçà, une « fin » de lecture n'est pas la vraie fin
STUCK_FOR = 45.0          # s presque sans image alors que la box a internet : ce lien ne répond plus
STUCK_TORRENT = 150.0     # s : un torrent peut attendre des partages plus longtemps
STUCK_PLAYED = 4.0        # s de vidéo au plus pendant ce temps (Kodi recale l'image de temps en temps)
PROPERTY = 'raketa.stall'  # '' (rien), 'slow' ou 'lost' : lu par VideoFullScreen.xml


class FreezeWatch(object):
    """Renvoie '' (la vidéo avance), 'slow' ou 'lost' selon le temps passé sans avancer."""

    def __init__(self):
        self.last = None             # dernière position vue (s)
        self.since = None            # depuis quand elle n'a pas bougé
        self.moved = False           # la vidéo a déjà avancé une fois (sinon : démarrage)
        self.last_stall = None       # dernière fois qu'une coupure a été vue
        self.state = ''
        self.jump = None             # (position voulue, heure) d'un saut pas encore réussi
        self.jump_played = 0.0       # secondes jouées depuis ce saut
        self.track = []              # (heure, secondes jouées) : pour voir un lien qui ne répond plus
        self.played = 0.0

    def sought(self, target, now):
        """Avance, retour ou reprise : la vidéo saute à target (s). (Kodi recale aussi le son et
        l'image en « sautant » là où il est déjà : ce n'est pas une avance.)"""
        target = float(target or 0)
        if self.last is not None and abs(target - self.last) < 3 and not (
                self.jump and abs(self.jump[0] - target) >= 3):
            return                       # (−10 s puis +10 s ramène ici : l'ancien saut ne compte plus)
        self.aim(target, now)

    def aim(self, target, now):
        """Saut demandé par Raketa Flow (boutons ±10 s) : toujours retenu, même s'il ramène où l'on était."""
        self.jump, self.jump_played = (float(target), now), 0.0
        self.since, self.state = now, ''
        self.track = []

    def stuck(self, now, limit=STUCK_FOR):
        """Presque rien n'a joué depuis `limit` s (hors pause et avance) : le lien ne répond plus. Le
        temps « figé » seul ne suffit pas : Kodi avance l'image d'un cran de temps en temps."""
        old = [played for at, played in self.track if now - at >= limit]
        return bool(self.moved and old and self.played - old[-1] <= STUCK_PLAYED)

    def jumping(self, now):
        """Position voulue si un saut n'a pas encore abouti (l'image n'est pas repartie), sinon None."""
        if self.jump and now - self.jump[1] <= JUMP_LIMIT:
            return self.jump[0]
        return None

    def from_here(self, current, now):
        """D'où repart une nouvelle avance : l'endroit visé par la précédente si l'image n'y est pas
        encore (l'heure affichée est alors l'ancienne), sinon la position actuelle."""
        target = self.jumping(now)
        if target is None or 0 <= current - target < 10:
            return current
        return target

    def reset(self):
        self.last = self.since = None
        self.moved = False
        self.state = ''
        self.track, self.played = [], 0.0

    def update(self, playing, paused, position, now):
        if not playing or position is None:
            self.reset()
            return self.state
        if paused:
            # En pause, rien n'avance et c'est normal ; à la reprise, on repart de zéro.
            self.last, self.since, self.state = position, now, ''
            self.track = []
            return self.state
        if self.last is not None and 0 < position - self.last < 3:
            self.played += position - self.last
        if not self.track or now - self.track[-1][0] >= 3:
            self.track = [item for item in self.track if now - item[0] <= STUCK_TORRENT + 10] + [(now, self.played)]
        if self.last is None or abs(position - self.last) > 0.05:
            if self.jump and self.last is not None and 0 < position - self.last < 3:
                self.jump_played += position - self.last       # elle avance normalement
                if self.jump_played >= JUMP_DONE:
                    self.jump = None
            self.moved = self.moved or self.last is not None or position > 0
            self.last, self.since, self.state = position, now, ''
            return self.state
        if not self.moved:
            return ''                # le flux n'a pas encore démarré : l'écran de chargement s'en occupe
        frozen = now - self.since
        self.state = 'lost' if frozen >= (LOST_AFTER_JUMP if self.jump else LOST_AFTER) else 'slow' if frozen >= SLOW_AFTER else ''
        if self.state:
            self.last_stall = now
        return self.state

    def new_playback(self):
        """Une nouvelle vidéo démarre : une coupure vue pendant la précédente (ou la bande-annonce
        de la recherche) ne compte pas pour elle."""
        self.reset()
        self.last_stall = self.jump = None

    def stalled_recently(self, now, within=RECENT):
        return self.last_stall is not None and now - self.last_stall <= within


def interrupted(finished, error, position, total, stalled, runtime=0):
    """La lecture s'est arrêtée toute seule avant la fin (ni la fin de la vidéo, ni Retour).

    Kodi annonce une simple « fin » quand un lien lâche au milieu, souvent sans image figée avant :
    l'épisode était alors noté « vu », sa position perdue, et le suivant démarrait. runtime (minutes,
    TMDB) : une durée très exagérée par l'hébergeur ne fait pas prendre la vraie fin pour une
    coupure. Seulement dans ce cas : un lien qui lâche dans le dernier quart d'heure reste une coupure."""
    if not finished and not error:
        return False                 # Retour
    if error and stalled:
        return True
    if not total or position >= total - EARLY_END:
        return False
    expected = float(runtime or 0) * 60
    if finished and expected and total > expected * 1.25 and abs(position - expected) <= expected * 0.05:
        return False
    return True


class Cuts(object):
    """Coupures d'un même titre : relance au même endroit, autre source si ça recommence, puis arrêt.
    (Avant : 25 coupures de suite donnaient 25 relances du même lien.)"""
    WINDOW = 1800.0              # s
    SAME = 20.0                  # s : « au même endroit »
    MOST = 5                     # relances d'un titre dans la fenêtre

    def __init__(self):
        self.seen = {}

    def real_end(self, key, position, total, runtime, now):
        """Arrêtée deux fois au même endroit, vers la durée connue, alors que l'hébergeur annonce bien
        plus long : c'est la vraie fin, pas une coupure (la durée de TMDB est celle d'un épisode type)."""
        expected = float(runtime or 0) * 60
        if not expected or total <= expected * 1.25 or position < expected * 0.85:
            return False
        return any(now - at < self.WINDOW and abs(where - position) <= self.SAME
                   for at, where in self.seen.get(key, []))

    def decide(self, key, position, now):
        """'again' (même source), 'other' (une autre d'abord) ou 'stop'."""
        past = [(at, where) for at, where in self.seen.get(key, []) if now - at < self.WINDOW]
        same = len([1 for _, where in past if abs(where - position) <= self.SAME])
        self.seen = {key: past + [(now, position)]}        # un seul titre suivi à la fois
        if same >= 2 or len(past) >= self.MOST:
            return 'stop'
        return 'other' if past else 'again'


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
