# -*- coding: utf-8 -*-
"""Qualité adaptative : repérer une connexion trop lente (ou redevenue rapide) pendant la lecture.

Les liens des hébergeurs sont des fichiers d'une seule qualité : Kodi ne peut pas baisser la
qualité tout seul comme un service de streaming. Le service compte donc les rechargements (« mise en mémoire »)
et, s'il y en a trop, Raketa Flow passe à la même vidéo en qualité plus basse, au même moment.
Après une longue période sans rechargement, il propose de revenir à la qualité d'origine.
"""
WINDOW = 180      # s : fenêtre d'observation
STALLS = 3        # rechargements dans la fenêtre…
SECONDS = 20      # … ou secondes passées à recharger
GRACE = 12        # s sans compter après le démarrage ou une avance/retour rapide
CALM = 600        # s sans aucun rechargement : la connexion est redevenue bonne


class StallWatch(object):
    """Renvoie 'slow' (trop de rechargements), 'fast' (connexion stable depuis longtemps) ou None."""

    def __init__(self, now):
        self.events = []               # [début, fin] de chaque rechargement
        self.caching = False
        self.grace_until = now + GRACE
        self.calm_since = now

    def update(self, caching, now, seeked=False):
        if seeked:
            self.grace_until = now + GRACE
            self.caching = False
        if caching and now >= self.grace_until:
            if not self.caching:
                self.events.append([now, now])
            else:
                self.events[-1][1] = now
            self.caching = True
            self.calm_since = now
        elif not caching:
            self.caching = False
        self.events = [e for e in self.events if e[1] >= now - WINDOW]
        waited = sum(end - start for start, end in self.events)
        if len(self.events) >= STALLS or waited >= SECONDS:
            self.events = []
            self.caching = False
            self.grace_until = now + GRACE
            self.calm_since = now
            return 'slow'
        if now - self.calm_since >= CALM:
            self.calm_since = now
            return 'fast'
        return None


def lower_choice(ranked, current_path, unknown_height=600, fits=lambda cand: True):
    """Meilleure source de qualité inférieure à la source en cours (ordre des préférences gardé). fits : dans
    la même langue (une vidéo MULTI ou VF passait en version sous-titrée au milieu du film)."""
    current = next((c for c in ranked if c.get('path') == current_path), None)
    height = (current or {}).get('height') or unknown_height
    for cand in ranked:
        if cand.get('path') != current_path and (cand.get('height') or unknown_height) < height and fits(cand):
            return cand
    return None
