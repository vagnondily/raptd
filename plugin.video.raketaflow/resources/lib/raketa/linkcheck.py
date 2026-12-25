# -*- coding: utf-8 -*-
"""Vérification rapide des liens d'hébergeurs avant de les lancer. Sans dépendance à Kodi.

Ouvrir une source morte coûte 10 à 30 s sur une petite box. On interroge donc la page
de l'hébergeur (quelques Ko, en parallèle, délai court) : une page introuvable ou
« fichier supprimé » est écartée, une page qui répond est gardée, et un doute
(délai dépassé, protection anti-robot) ne pénalise pas la source.
"""
import re
import threading
import time

try:
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urllib2 import HTTPError, Request, urlopen

ALIVE, DEAD, UNKNOWN = 'ok', 'dead', '?'
USER_AGENT = ('Mozilla/5.0 (Linux; Android 11; MIBOX4) AppleWebKit/537.36 (KHTML, like Gecko) '
              'Chrome/120.0 Safari/537.36')
SAMPLE = 96 * 1024

# Textes des pages « fichier supprimé » des hébergeurs courants (minuscules).
_DEAD_MARKERS = (
    'file was deleted', 'file not found', 'video not found', 'file is no longer available',
    'has been removed', 'was removed', 'video is not available', 'this video does not exist',
    "file you were looking for", 'file has expired', 'no such file', 'file was locked',
    'video has been deleted', 'the file you are trying to download', 'removed due to copyright',
    'fichier introuvable', "n'existe plus", 'n’existe plus', 'vidéo supprimée', 'video supprimee',
    'fichier supprimé', 'lien mort', '404 not found', 'error 404', 'page not found',
)
_TITLE = re.compile(br'<title[^>]*>(.*?)</title>', re.I | re.S)


def classify(status, body):
    """Verdict à partir du code HTTP et du début de la page."""
    if status in (404, 410, 451):
        return DEAD
    if status and status >= 500:
        return UNKNOWN
    if status in (401, 403, 429, 503):
        return UNKNOWN          # anti-robot (Cloudflare…) : on ne sait pas
    text = (body or b'')[:SAMPLE].lower()
    title = _TITLE.search(text)
    zone = (title.group(1) if title else b'') + b' ' + text[:20000]
    zone = zone.decode('utf-8', 'replace')
    if any(marker in zone for marker in _DEAD_MARKERS):
        return DEAD
    if status and 200 <= status < 400:
        return ALIVE
    return UNKNOWN


def check(url, timeout=4.0, opener=urlopen, online=None):
    """Teste une page d'hébergeur. Renvoie ALIVE, DEAD ou UNKNOWN.

    online() : la box a Internet. Sans connexion, aucun nom de site n'est trouvé : ce n'est pas la
    faute du lien, il n'est pas jugé mort."""
    if not url or not url.startswith(('http://', 'https://')):
        return UNKNOWN
    request = Request(url.split('|')[0], headers={'User-Agent': USER_AGENT, 'Accept': '*/*',
                                                  'Accept-Language': 'fr,en;q=0.8'})
    try:
        response = opener(request, timeout=timeout)
        try:
            return classify(getattr(response, 'status', None) or response.getcode(), response.read(SAMPLE))
        finally:
            response.close()
    except HTTPError as error:
        try:
            body = error.read(SAMPLE)
        except Exception:
            body = b''
        return classify(error.code, body)
    except Exception as error:   # DNS inconnu, connexion refusée : hébergeur fermé
        reason = str(getattr(error, 'reason', '') or error).lower()
        if 'name or service not known' in reason or 'nodename nor servname' in reason \
                or 'no address associated' in reason or 'refused' in reason or 'getaddrinfo' in reason:
            return DEAD if online is None or online() else UNKNOWN
        return UNKNOWN


def media_url(candidate):
    """Adresse de la page d'hébergeur d'une source vStream (paramètre sMediaUrl)."""
    params = candidate.get('params') or {}
    return candidate.get('media_url') or params.get('sMediaUrl') or ''


def check_all(candidates, budget=5.0, workers=6, checker=check, online=None):
    """Teste les sources en parallèle dans le temps imparti ; ajoute 'alive' à chacune."""
    queue = [c for c in candidates if 'alive' not in c]
    lock = threading.Lock()
    deadline = time.time() + budget
    asked = threading.Lock()
    answer = []

    def connected():                      # une seule vérification pour toutes les sources
        with asked:
            if not answer:
                answer.append(bool(online()))
            return answer[0]
    extra = {'online': connected} if online else {}

    def worker():
        while time.time() < deadline:
            with lock:
                if not queue:
                    return
                cand = queue.pop(0)
            left = max(1.0, deadline - time.time())
            cand['alive'] = checker(media_url(cand), timeout=min(4.0, left), **extra)

    threads = [threading.Thread(target=worker) for _ in range(max(1, min(workers, len(queue))))]
    for thread in threads:
        thread.daemon = True
        thread.start()
    for thread in threads:
        thread.join(max(0.1, deadline - time.time() + 0.5))
    for cand in candidates:
        cand.setdefault('alive', UNKNOWN)
    return candidates


def reorder(candidates):
    """Sources mortes à la fin (gardées en dernier recours : un faux positif reste possible)."""
    alive = [c for c in candidates if c.get('alive') != DEAD]
    dead = [c for c in candidates if c.get('alive') == DEAD]
    return alive + dead, len(dead)
