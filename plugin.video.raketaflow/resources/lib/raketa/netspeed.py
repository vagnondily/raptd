# -*- coding: utf-8 -*-
"""Débit de la connexion, en petite infographie en bas de l'écran de recherche des liens.

Au début d'une recherche, Raketa Flow mesure en arrière-plan :
- la réception (↓) : au plus 2 Mo et 2,5 s téléchargés depuis le serveur de test de débit de
  Cloudflare (speed.cloudflare.com, proche de la box), ou à défaut depuis la liste de chaînes
  de Raketa Flow sur GitHub ;
- l'envoi (↑) : 64 Ko, puis de quoi remplir environ 1 s d'envoi (128 Ko à 2 Mo) au même serveur :
  une petite ligne montante (ADSL, 4G) n'est jamais saturée plusieurs secondes.
« Général » en tire une note (Excellente, Bonne…) et la qualité que la connexion permet
(« assez pour la 1080p »), en orange si c'est trop juste pour la qualité minimale choisie.

Une mesure sert 10 minutes : les recherches suivantes ne mesurent rien. Rien de personnel n'est
envoyé (des octets au hasard). Réglage pour couper la mesure : connexion mobile limitée.

Le temps d'ouverture de la connexion (DNS, TLS, réponse du serveur) n'est pas compté, ni le
début du téléchargement, toujours plus lent : le chiffre est celui d'un flux établi, comme une vidéo.
"""
import os
import threading
import time
from urllib.request import Request, urlopen

import xbmc

from . import kodi

DOWN_URL = 'https://speed.cloudflare.com/__down?bytes=%d'
UP_URL = 'https://speed.cloudflare.com/__up'
FALLBACK_URL = 'https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/raketa-clean.m3u'
MAX_BYTES = 2 * 1024 * 1024     # au plus 2 Mo reçus par mesure (connexion mobile)
MAX_SECONDS = 2.5               # s de transfert au plus : la recherche n'est pas ralentie
OPEN_TIMEOUT = 4                # s pour ouvrir la connexion et entre deux paquets
UP_TIMEOUT = 10                 # s pour tout l'envoi
CHUNK = 32 * 1024
WARMUP = 128 * 1024             # début du téléchargement, plus lent (TCP) : pas compté
MIN_BYTES = 16 * 1024           # moins que ça : pas de chiffre fiable
FRESH = 600                     # s : une mesure plus récente est reprise sans rien mesurer
SHOW_FOR = 3600                 # s : au-delà, l'ancienne mesure n'est plus affichée
BUSY_FOR = 30                   # s : une mesure lancée depuis plus longtemps est considérée finie
DOWN_PROP = 'raketa.net.mbps'
UP_PROP = 'raketa.net.up'
AT_PROP = 'raketa.net.at'
BUSY_PROP = 'raketa.net.busy'
FAIL_PROP = 'raketa.net.failed'   # heure d'une mesure ratée (« non mesuré » plutôt qu'un vieux chiffre)
SETTING = 'net_speed'
# Débit conseillé pour lire sans à-coups (Mbit/s), de la plus haute qualité à la plus basse.
NEEDS = ((2160, 15.0), (1080, 5.0), (720, 3.0), (480, 1.5))
LABELS = {2160: '4K', 1080: '1080p', 720: '720p', 480: '480p'}
# Note « Général » (barres de 0 à 4) : Très faible, Faible, Moyenne, Bonne, Excellente.
RATING_TEXTS = (33447, 33446, 33445, 33444, 33443)
UP_SIZES = ((3.0, 128 * 1024), (10.0, 512 * 1024), (30.0, 1024 * 1024))
UP_MAX = 2 * 1024 * 1024
UP_SMALL = 64 * 1024            # petit envoi de référence
UP_TARGET = 1.0                 # s : le gros envoi vise environ cette durée (d'après le petit)
NONE = u'—'                # « — » : pas de chiffre
WAIT = u'…'                # « … » : mesure en cours


def measure(url, opener=urlopen, clock=time.monotonic, max_bytes=MAX_BYTES, max_seconds=MAX_SECONDS,
            chunk=CHUNK):
    """Réception : télécharge le début de url. (Mbit/s, ouverture en ms) ou (None, None)."""
    started = clock()
    request = Request(url, headers={'Range': 'bytes=0-%d' % (max_bytes - 1),
                                    'User-Agent': kodi.NAME, 'Cache-Control': 'no-cache'})
    first = last = warm_at = None
    got = warm_bytes = 0
    with opener(request, timeout=OPEN_TIMEOUT) as response:
        while got < max_bytes:
            data = response.read(chunk)
            now = clock()
            if not data:
                break
            if first is None:
                first = now
            got += len(data)
            last = now
            if warm_at is None and got >= WARMUP:
                warm_at, warm_bytes = now, got
            if now - first >= max_seconds:
                break
    if first is None or got < MIN_BYTES:
        return None, None
    if warm_at is not None and last - warm_at >= 0.2:
        bits, span = (got - warm_bytes) * 8.0, last - warm_at
    else:
        bits, span = got * 8.0, max(last - first, 0.05)
    return min(bits / span / 1e6, 1000.0), int((first - started) * 1000)


def upload_size(down):
    """Assez gros pour être mesuré, assez petit pour finir en 2 s environ."""
    for limit, size in UP_SIZES:
        if down < limit:
            return size
    return UP_MAX


def _post(url, size, opener, clock, random):
    """Durée (s) d'un envoi de size octets, réponse du serveur comprise."""
    request = Request(url, data=random(size), headers={'Content-Type': 'application/octet-stream',
                                                       'User-Agent': kodi.NAME, 'Cache-Control': 'no-cache'})
    started = clock()
    with opener(request, timeout=UP_TIMEOUT) as response:
        response.read(1024)
    return clock() - started


def measure_up(url, size, opener=urlopen, clock=time.monotonic, random=os.urandom, opening=0.0):
    """Envoi (Mbit/s) : un petit envoi puis un gros ; la différence de durée ne garde que le
    transfert des octets en plus (ouverture de connexion et réponse du serveur s'annulent).
    size : taille maximale du gros envoi. Le petit, moins le temps d'ouverture d'une connexion
    (opening, en s, mesuré à la réception), donne la vitesse d'envoi à peu près : le gros vise
    environ UP_TARGET s à cette vitesse (lien d'envoi lent : pas 2 Mo pendant 30 s), jamais plus
    de size. (Sans retirer l'ouverture, un lien rapide envoyait trop peu pour être bien mesuré.)"""
    small = min(UP_SMALL, size // 2)
    t_small = _post(url, small, opener, clock, random)
    floor = small / max(t_small - max(opening, 0.0), 0.01)     # octets/s, à peu près
    size = max(min(size, int(floor * UP_TARGET)), min(size, 2 * small))
    t_big = _post(url, size, opener, clock, random)
    span = t_big - t_small
    if span >= 0.05:
        bits = (size - small) * 8.0
    else:                              # écart trop faible pour être mesuré : borne basse
        bits, span = size * 8.0, max(t_big, 0.05)
    return min(bits / span / 1e6, 1000.0)


def last(now=None):
    """Dernière mesure : (réception, envoi ou None, âge en s), ou (None, None, None)."""
    now = time.time() if now is None else now
    try:
        down = float(kodi.HOME.getProperty(DOWN_PROP))
        age = now - float(kodi.HOME.getProperty(AT_PROP))
    except (TypeError, ValueError):
        return None, None, None
    if down <= 0:
        return None, None, None
    try:
        up = float(kodi.HOME.getProperty(UP_PROP)) or None
    except (TypeError, ValueError):
        up = None
    return down, up, max(age, 0.0)


def busy(now=None):
    now = time.time() if now is None else now
    try:
        return now - float(kodi.HOME.getProperty(BUSY_PROP)) < BUSY_FOR
    except (TypeError, ValueError):
        return False


def enabled():
    return kodi.setting_bool(SETTING, True)


def best_quality(mbps):
    """Plus haute qualité que ce débit permet : 2160, 1080, 720, 480, ou 0 (trop lent)."""
    for height, need in NEEDS:
        if mbps >= need:
            return height
    return 0


def need_for(height):
    """Débit conseillé pour une qualité minimale (0 : aucune qualité minimale)."""
    for wanted, need in sorted(NEEDS):
        if height and height <= wanted:
            return need
    return 0.0


def bars(mbps):
    """Note de 0 à 4 : 4 dès 15 Mbit/s (4K), 3 dès 5 (1080p), 2 dès 3 (720p), 1 dès 1,5 (480p)."""
    return {2160: 4, 1080: 3, 720: 2, 480: 1}.get(best_quality(mbps), 0)


def decimal_mark():
    return '.' if (xbmc.getLanguage(xbmc.ISO_639_1) or 'fr') == 'en' else ','


def number(mbps, decimal=None):
    """« 12 Mbit/s », « 4,2 Mbit/s » (virgule, sauf en anglais)."""
    decimal = decimal or decimal_mark()
    text = ('%d' % round(mbps)) if mbps >= 10 else ('%.1f' % mbps).replace('.', decimal)
    return '%s Mbit/s' % text


def describe(mbps, min_height=0):
    """(note, phrase, trop juste ?, barres) de la case « Général »."""
    level = bars(mbps)
    best = best_quality(mbps)
    hint = kodi.T(33441) % LABELS[best] if best else kodi.T(33440)
    warn = bool(min_height) and mbps < need_for(min_height)
    if warn:
        hint = kodi.T(33442) % LABELS.get(min_height, '%dp' % min_height)
    return kodi.T(RATING_TEXTS[level]), hint, warn, level


def min_height():
    from .sources import MIN_HEIGHTS
    index = kodi.setting_int('min_quality', 2)
    return MIN_HEIGHTS[index] if 0 <= index < len(MIN_HEIGHTS) else 720


KEYS = ('net', 'nethint', 'netwarn', 'netbars', 'netdown', 'netup')


def loading_values(now=None):
    """Propriétés du skin (raketa.loading.*) : net (note), nethint (qualité permise), netwarn
    ('1' si trop juste), netbars (0 à 4), netdown et netup (« 12 Mbit/s », « … » ou « — »)."""
    values = dict.fromkeys(KEYS, '')
    if not enabled():
        return values
    measuring = busy(now)
    down, up, age = last(now)
    if down is None or age >= (FRESH if measuring else SHOW_FOR):
        if measuring:
            values.update(net=kodi.T(33439), netdown=WAIT, netup=WAIT, netbars='0')
        elif down is None and failed_recently(now):
            values.update(net=kodi.T(33448), netdown=NONE, netup=NONE, netbars='0')
        return values
    decimal = decimal_mark()
    values['net'], values['nethint'], warn, level = describe(down, min_height())
    values.update(netwarn='1' if warn else '', netbars=str(level), netdown=number(down, decimal),
                  netup=number(up, decimal) if up else (WAIT if measuring else NONE))
    return values


def failed_recently(now=None):
    """La dernière mesure a échoué il y a moins d'une heure."""
    now = time.time() if now is None else now
    try:
        return now - float(kodi.HOME.getProperty(FAIL_PROP)) < SHOW_FOR
    except (TypeError, ValueError):
        return False


def publish(now=None):
    """Met à jour l'écran de recherche s'il est affiché."""
    if not kodi.HOME.getProperty('raketa.loading.title'):
        return
    for key, value in loading_values(now).items():
        kodi.HOME.setProperty('raketa.loading.' + key, value)


def refresh(now=None, start=None, run=None):
    """Lance une mesure en arrière-plan si la dernière a plus de 10 min. True : mesure lancée."""
    now = time.time() if now is None else now
    if not enabled() or busy(now):
        return False
    _, _, age = last(now)
    if age is not None and age < FRESH:
        return False
    kodi.HOME.setProperty(BUSY_PROP, '%.3f' % now)
    target = run or _run
    if start:
        start(target)
        return True
    worker = threading.Thread(target=target, name='raketa-debit')
    worker.daemon = True
    worker.start()
    return True


def _run(down_fn=None, up_fn=None, clock=time.time):
    """Fil de mesure : jamais de xbmc.Player ni de xbmc.Monitor ici (fil de courte durée)."""
    down = latency = up = None
    try:
        for url in (DOWN_URL % MAX_BYTES, FALLBACK_URL):
            try:
                down, latency = (down_fn or measure)(url)
            except Exception as error:      # serveur injoignable : le suivant
                kodi.log('Débit : réception non mesurée sur %s (%s)' % (url.split('/')[2], error))
            if down:
                break
        if not down:
            # Rien reçu (internet coupé, serveurs injoignables) : l'ancien chiffre n'est plus montré
            # comme s'il était neuf, l'écran dit « non mesuré » ; la prochaine recherche réessaie.
            kodi.HOME.clearProperty(DOWN_PROP)
            kodi.HOME.clearProperty(UP_PROP)
            kodi.HOME.setProperty(FAIL_PROP, '%.3f' % clock())
        if down:
            kodi.HOME.clearProperty(FAIL_PROP)
            kodi.HOME.setProperty(DOWN_PROP, '%.3f' % down)
            kodi.HOME.setProperty(UP_PROP, '')
            kodi.HOME.setProperty(AT_PROP, '%.3f' % clock())
            publish(clock())                   # la réception s'affiche pendant que l'envoi se mesure
            try:
                opening = (latency or 0) / 1000.0
                up = (up_fn or (lambda url, size: measure_up(url, size, opening=opening)))(UP_URL, upload_size(down))
            except Exception as error:
                kodi.log('Débit : envoi non mesuré (%s)' % error)
            if up:
                kodi.HOME.setProperty(UP_PROP, '%.3f' % up)
            kodi.log('Débit mesuré : réception %.1f Mbit/s, envoi %s (ouverture %d ms)'
                     % (down, ('%.1f Mbit/s' % up) if up else 'inconnu', latency or 0))
    finally:
        kodi.HOME.clearProperty(BUSY_PROP)
        publish(clock())
