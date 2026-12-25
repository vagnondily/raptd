# -*- coding: utf-8 -*-
"""Lecture instantanée : les titres qu'on a le plus de chances de lancer sont prêts à l'avance.

Quand la box est au repos, le service prépare les premiers titres de « Continuer » et de la
file « À suivre » :
- le lien qui a marché la dernière fois est vérifié (mort : il est oublié, le clic n'attend pas
  un lien qui ne répond plus) ;
- sinon les sources sont cherchées, classées et vérifiées, puis gardées en cache.
Au clic, la vidéo part alors sans recherche. Les tuiles prêtes portent un petit badge « Prêt ».
"""
import time

try:
    from urllib.parse import parse_qsl, urlsplit
except ImportError:  # pragma: no cover
    from urlparse import parse_qsl, urlsplit

INTERVAL = 25 * 60          # au plus une tournée toutes les 25 minutes
FRESH = 2 * 3600            # sources gardées 3 h : on les refait quand il en reste moins d'une
READY_FOR = 3 * 3600        # un lien vérifié reste « prêt » 3 h


def plan(in_progress, queue, limit):
    """Titres à préparer, dans l'ordre : reprises récentes puis file « À suivre », sans doublon."""
    chosen, seen = [], set()
    if limit <= 0:
        return chosen
    for entry in list(in_progress) + list(queue):
        url = entry.get('play_url') or entry.get('url') or ''
        if 'a=play' not in url:
            continue
        key = entry.get('key') or url
        if key in seen:
            continue
        seen.add(key)
        chosen.append({'key': entry.get('key', ''), 'url': url, 'title': entry.get('title', ''),
                       'last_source': entry.get('last_source', '')})
        if len(chosen) >= limit:
            break
    return chosen


def is_ready(entry, cached_time=0, now=None):
    """Un titre est prêt si son lien a été vérifié récemment ou si ses sources sont en cache."""
    now = now or time.time()
    checked = entry.get('instant') or 0
    return bool((entry.get('last_source') and now - checked < READY_FOR)
                or (cached_time and now - cached_time < FRESH + 3600))


# --- Côté Kodi ---------------------------------------------------------------------------------

def limit():
    from . import kodi, perf
    count = kodi.setting_int('instant_count', 3)
    return max(0, min(6, count if not perf.light_mode() else min(count, 2)))


def warm(busy, now=time.time):
    """Une tournée de préparation (appelée par le service quand rien ne joue). True si travail fait."""
    import xbmc
    from . import kodi, linkcheck, lists, player, vstream
    from .kodi import T
    if not kodi.setting_bool('instant_play', True):
        return False
    last = float(kodi.HOME.getProperty('raketa.instant.last') or 0)
    if now() - last < INTERVAL:
        return False
    kodi.HOME.setProperty('raketa.instant.last', str(now()))
    from . import stall
    if not stall.online():
        # Box hors ligne (Wi-Fi coupé, box en veille) : tous les liens sembleraient morts et seraient
        # oubliés à tort. On attend la prochaine tournée.
        kodi.log('Lecture instantanée : pas de connexion, tournée remise à plus tard')
        return False
    store, cache = player.resume_store(), player.source_cache()
    try:
        queue = lists.lists().queue()
    except Exception:
        queue = []
    todo = plan(store.in_progress(limit=10), queue, limit())
    done = 0
    for entry in todo:
        if busy():
            break
        params = dict(parse_qsl(urlsplit(entry['url']).query))
        try:
            work, info = player.work_from_params(params)
        except Exception as error:
            kodi.log('Lecture instantanée : %s (%s)' % (entry['title'], error), xbmc.LOGDEBUG)
            continue
        key = info['key']
        saved = store.get(key) or {}
        if saved.get('last_source'):
            media = linkcheck.media_url({'params': vstream.params_of(saved['last_source'])})
            state = linkcheck.check(media, online=stall.online) if media else linkcheck.UNKNOWN
            if state == linkcheck.DEAD:
                kodi.log('Lecture instantanée : lien mémorisé mort pour %s' % info['title'])
                store.update(key, touch=False, last_source='', last_source_info={}, instant=0)
            else:
                store.update(key, touch=False, instant=int(now()))
                continue
        stamp = cache.stamp(key)
        if stamp and now() - stamp < FRESH:
            continue
        kodi.set_activity(T(33040) % info['title'])
        try:
            ranked = player.find_ranked(work, key, should_stop=busy, fresh=True)[0]
        except Exception as error:     # vStream ou réseau indisponible : on réessaiera plus tard
            kodi.log('Lecture instantanée : %s (%s)' % (info['title'], error), xbmc.LOGWARNING)
            ranked = []
        finally:
            kodi.set_activity('')
        if ranked:
            done += 1
            kodi.log('Lecture instantanée : %s prêt (%d sources)' % (info['title'], len(ranked)))
    if done:
        player.bump_continue_row(defer_if_browsing=True)     # badges « Prêt »
    return bool(done)
