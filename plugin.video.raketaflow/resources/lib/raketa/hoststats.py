# -*- coding: utf-8 -*-
"""Hébergeurs appris sur cette box : lesquels démarrent, en combien de temps, lesquels sont morts.

Le temps perdu avant une vidéo vient surtout des liens morts : chacun coûte jusqu'à 30 s
d'attente. Raketa Flow retient donc, pour chaque hébergeur (Uqload, Voe…), ses démarrages réussis
et ratés ; un hébergeur qui rate presque toujours passe après les autres (à langue égale), et le
temps d'attente d'un lien s'adapte à ce que l'hébergeur met d'habitude à démarrer.
Les comptes sont « oubliés » peu à peu (un hébergeur réparé redevient bon).
"""
import os
import threading
import time

KEEP = 40            # hébergeurs retenus au plus
DECAY = 0.85         # poids des anciens essais à chaque nouvel essai (oubli progressif)
MIN_TRIES = 3        # avant : on ne juge pas
BAD_RATE = 0.65      # proportion d'échecs au-delà de laquelle l'hébergeur est « peu fiable »

_LOCK = threading.Lock()


def host_key(cand):
    return (cand.get('host') or cand.get('site') or '').strip().lower()


def update(stats, host, ok, seconds=None, now=None):
    """Nouvel essai (pur : renvoie le dict mis à jour)."""
    if not host:
        return stats
    entry = dict(stats.get(host) or {'ok': 0.0, 'fail': 0.0, 'start': 0.0})
    entry['ok'] = entry.get('ok', 0.0) * DECAY + (1.0 if ok else 0.0)
    entry['fail'] = entry.get('fail', 0.0) * DECAY + (0.0 if ok else 1.0)
    if ok and seconds:
        previous = entry.get('start') or 0.0
        entry['start'] = round(seconds if not previous else previous * 0.7 + seconds * 0.3, 1)
    entry['tries'] = int(entry.get('tries', 0)) + 1
    entry['at'] = int(now or time.time())
    stats = dict(stats)
    stats[host] = entry
    if len(stats) > KEEP:
        oldest = sorted(stats, key=lambda h: stats[h].get('at', 0))[:len(stats) - KEEP]
        for name in oldest:
            stats.pop(name, None)
    return stats


def unreliable(stats, host):
    entry = (stats or {}).get(host) or {}
    if entry.get('tries', 0) < MIN_TRIES:
        return False
    total = entry.get('ok', 0.0) + entry.get('fail', 0.0)
    return total > 0 and entry.get('fail', 0.0) / total >= BAD_RATE


def wait_for(stats, host, default):
    """Attente d'un lien : un hébergeur qui démarre d'habitude en 4 s n'a pas besoin de 30 s.
    Jamais moins de 15 s (une petite box, un site chargé) ni plus que le réglage."""
    start = ((stats or {}).get(host) or {}).get('start') or 0
    if not start or ((stats or {}).get(host) or {}).get('tries', 0) < MIN_TRIES:
        return default
    return int(max(15, min(default, start * 3 + 6)))


LINKS_KEPT = 14 * 86400      # s : combien de connexions à la fois, revérifié ensuite


def links(stats, host, now=None):
    """Connexions à la fois acceptées par cet hébergeur : 1, 2 (ou plus), 0 (pas encore vérifié)."""
    entry = (stats or {}).get(host) or {}
    fresh = (now or time.time()) - entry.get('links_at', 0) < LINKS_KEPT
    return int(entry.get('links', 0)) if fresh else 0


# --- Fichier (sur la box) ---------------------------------------------------------------------

def _store():
    from . import kodi, store
    return store.JsonDict(os.path.join(os.path.dirname(kodi.profile_path('sources', 'index')), 'hosts.json'))


def load_local():
    """Ce que cette box a appris elle-même (sans les notes prises autrefois sous le nom d'un compte
    premium : elles mélangeaient tous les hébergeurs)."""
    try:
        from . import sources
        return dict((name, entry) for name, entry in _store().all().items() if name not in sources.DEBRIDERS)
    except Exception:
        return {}


def load():
    """Ce que cette box sait, complété par les autres box reliées (hébergeurs peu essayés ici)."""
    local = load_local()
    try:
        from . import sync
        return sync.fill_hosts(local, sync.shared_hosts())
    except Exception:
        return local


def one_connection(cand):
    return links(load_local(), host_key(cand)) == 1


def links_unknown(cand):
    return not links(load_local(), host_key(cand))


PLAIN_KEPT = 3 * 86400       # s : flux à plusieurs langues lus par le lecteur habituel de Kodi, puis réessayés


def wants_plain(cand, now=None):
    entry = load_local().get(host_key(cand)) or {}
    return (now or time.time()) - entry.get('plain_at', 0) < PLAIN_KEPT


def note_plain(cand):
    """Le lecteur qui ne télécharge qu'une langue n'a pas su lire cet hébergeur ; celui de Kodi, oui."""
    _note(cand, plain_at=int(time.time()))


def note_links(cand, count):
    """Retenu après vérification (relay.Probe) : cet hébergeur accepte 1 connexion, ou plusieurs."""
    _note(cand, links=count, links_at=int(time.time()))


def _note(cand, **known):
    try:
        from . import store
        with _LOCK:
            box = _store()
            with store.locked(box.path):
                stats = box.all()
                entry = dict(stats.get(host_key(cand)) or {'ok': 0.0, 'fail': 0.0, 'start': 0.0})
                entry.update(known)
                stats[host_key(cand)] = entry
                store._write(box.path, stats)
    except Exception:
        pass


def record(cand, ok, seconds=None):
    """Après un essai de lecture : retenu pour les prochaines recherches."""
    host = host_key(cand)
    if not host or cand.get('offline'):
        return
    try:
        from . import store
        with _LOCK:
            box = _store()
            with store.locked(box.path):
                store._write(box.path, update(box.all(), host, ok, seconds))
    except Exception:
        pass         # jamais gênant pour la lecture
