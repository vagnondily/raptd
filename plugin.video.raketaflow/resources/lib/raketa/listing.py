# -*- coding: utf-8 -*-
"""Listes vStream converties pour Raketa Flow, avec cache disque et pages enchaînées."""
import errno
import os
import time

from . import catalog, direct, kodi, sources, store, vstream

MAX_PAGES = 20          # pages vStream enchaînées au plus dans une même liste


def cache():
    return store.Cache(os.path.dirname(kodi.profile_path('cache', 'index')))


def cache_seconds():
    return max(1, kodi.setting_int('cache_hours', 6)) * 3600


SERIES_WAIT = 4             # s : saisons et épisodes relus avant d'afficher leur copie périmée
STALE_MAX = 7 * 24 * 3600   # une rangée périmée s'affiche quand même, puis se met à jour en fond


def _unpack(cached):
    if isinstance(cached, dict):
        return cached.get('entries', []), [], cached.get('next')
    return cached, [], None


def _epoch():
    try:
        return float(kodi.setting('cache_epoch') or 0)
    except ValueError:
        return 0.0


failed = set()          # listes demandées dans cet appel et jamais arrivées (site ou réseau lent)


def refresh_queue():
    return store.JsonDict(kodi.profile_path('cache', 'refresh_queue.json'))


def _later(key, path, anime, when):
    """Note une rangée à relire au repos. Box pleine : tant pis, la liste s'affiche quand même."""
    try:
        refresh_queue().set(key, {'path': path, 'anime': anime, 'time': int(when)})
    except (IOError, OSError) as error:
        _full(error)


def _not_later(key):
    try:
        refresh_queue().pop(key)
    except (IOError, OSError) as error:
        _full(error)


_FULL = {'told': False}    # dit une seule fois dans le journal, pas à chaque rangée


def _full(error):
    if not _FULL['told']:
        _FULL['told'] = True
        kodi.log('Écriture refusée sur la box (stockage plein ?) : %s' % error, kodi.xbmc.LOGWARNING)


FULL_TOLD = 'raketa.full.told'     # box pleine : déjà dit depuis le démarrage de Kodi


def box_full(error, always=False):
    """Écriture refusée pendant que quelqu'un se sert de la box (recherche, lecture) : ce n'est pas une
    panne, l'action continue. « Plus de place sur la box » est dit une seule fois (always :
    chaque fois, quand c'est l'action demandée qui n'a rien pu noter)."""
    _full(error)
    if getattr(error, 'errno', None) in (errno.ENOSPC, errno.EDQUOT) \
            and (always or not kodi.HOME.getProperty(FULL_TOLD)):
        kodi.HOME.setProperty(FULL_TOLD, '1')
        kodi.notify(kodi.T(33537), ms=8000)


def _keep(store_, key, data):
    if not store_.put(key, data):
        _full('écriture refusée')


def only_messages(items):
    """vStream n'a rendu que ses propres messages (« Aucun résultat n'a été trouvé. ») : c'est aussi sa
    réponse quand TMDB est en panne un instant."""
    return bool(items) and all(vstream.params_of(i.get('path') or '').get('function') == 'DoNothing' for i in items)


_SILENT = {'until': 0}     # TMDB vient de ne pas répondre : les copies servent, sans attendre à chaque liste


def fetch(path, widget, anime=False, still_wanted=lambda: True, force=False, direct_only=False, kept=False):
    """Une page vStream convertie. Renvoie (éléments Raketa, liens d'hébergeurs, page suivante).

    Rangées (widget) : la version gardée s'affiche tout de suite, même périmée ; le service la
    met à jour plus tard, une à la fois, quand la box ne fait rien. kept : pareil pour une saison
    (la copie suffit à l'appelant)."""
    from . import gate
    store_, patience = cache(), 0
    key = ('w:' if widget else 'b:') + ('an:' if anime else '') + path
    cached, age = store_.get_with_age(key)
    if cached is not None and age < 10 ** 9 and time.time() - age < _epoch():
        age = max(age, cache_seconds() + 1)        # vStream mis à jour depuis : à recharger
    if cached is not None and not force:
        if age <= cache_seconds():
            return _unpack(cached)
        if widget and age <= STALE_MAX and (kept or time.time() < _SILENT['until'] or not direct.is_series(path)):
            _later(key, path, anime, age)
            return _unpack(cached)
        if widget and age <= STALE_MAX:
            # Saisons et épisodes : une copie de plusieurs jours cachait l'épisode sorti entre-temps.
            # TMDB d'abord, quelques secondes ; sinon la copie, sans passer par vStream (jusqu'à 30 s).
            direct_only, patience = True, SERIES_WAIT
    entries, hosters, next_page = [], [], None
    if path.startswith(catalog.ELEMENTUM_PREFIX):
        # Listes Trakt servies par Elementum : il dort peut-être (petite box), on le réveille.
        from . import perf
        if not perf.elementum_wake(wait=20, should_stop=lambda: not still_wanted()):
            return (_unpack(cached) if cached is not None else ([], [], None))
    items, direct_next, incomplete, silent = None, None, False, bool(patience)
    message = False
    if direct_only and not force and time.time() < _SILENT['until']:
        return (_unpack(cached) if cached is not None else ([], [], None))
    if direct.supports(path):
        # TMDB / Trakt lus en un seul appel, sans attendre une place ni lancer vStream.
        begin = time.time()
        conf = direct.kodi_config()
        if patience and conf:
            conf.hurry(patience)
        found = direct.read(path, conf)
        incomplete = bool(getattr(conf, 'incomplete', False))
        silent = silent or time.time() - begin > 2         # (une réponse « introuvable » est immédiate)
        if found is not None:
            items, direct_next = found
            kodi.log('Liste lue directement en %.1f s (%d titres)' % (time.time() - begin, len(items)),
                     kodi.xbmc.LOGDEBUG)
    if items is None and direct_only:
        if silent:
            _SILENT['until'] = time.time() + 30
        if patience:
            _later(key, path, anime, time.time())
        return (_unpack(cached) if cached is not None else ([], [], None))
    if items is None:
        # Dossier ouvert à la main : il passe devant les rangées qui se chargent en fond.
        with gate.vstream_slot(still_wanted, priority=not widget) as slot:
            if not slot.acquired:
                kodi.log('Liste abandonnée (plus affichée ou box occupée) : %s' % path)
                return (_unpack(cached) if cached is not None else ([], [], None))
            items = kodi.list_directory(path)
        message = only_messages(items)
        if message and (widget or cached is not None):
            items = []                              # pas une affiche : la copie gardée reste
        if not items:
            failed.add(path)
    for item in items:
        item['params'] = vstream.params_of(item['path'])
        if vstream.is_hoster(item['params']):
            info = sources.analyse(item['label'], item['params'])
            info.update(path=item['path'], label=item['label'], media_url=item['params'].get('sMediaUrl', ''))
            hosters.append(info)
        entry = catalog.convert(item, widget, anime)
        if not entry:
            continue
        if entry.get('kind') == 'next':
            next_page = entry['path']
            continue
        entries.append(entry)
    next_page = next_page or direct_next
    if entries and not hosters and incomplete:
        # Des titres sans affiche (fiches TMDB trop lentes) : une copie complète déjà gardée reste ;
        # sinon celle-ci sert, et la rangée est relue au repos (les fiches arrivées restent gardées).
        # (Déjà une relecture au repos, force : pas remise en file, pas de boucle sans fin.)
        if cached is not None and _unpack(cached)[0] and not (isinstance(cached, dict) and cached.get('partial')):
            if not force:
                _later(key, path, anime, time.time())
            return _unpack(cached)
        _keep(store_, key, {'entries': entries, 'next': next_page, 'partial': True})
        if not force:
            _later(key, path, anime, time.time())
    elif entries and not hosters and not message:
        _keep(store_, key, {'entries': entries, 'next': next_page})
        _not_later(key)
    elif cached is not None and not entries:
        return _unpack(cached)                      # vStream n'a rien rendu : on garde l'ancienne liste
    return entries, hosters, next_page


def row_state(path, anime=False):
    """Copie d'une rangée sur la box : 'fresh' (à jour), 'stale' (à mettre à jour) ou 'missing'."""
    cached, age = cache().get_with_age('w:' + ('an:' if anime else '') + path)
    if cached is None or not _unpack(cached)[0]:
        return 'missing'
    if age > cache_seconds() or (age < 10 ** 9 and time.time() - age < _epoch()):
        return 'stale'
    return 'fresh'


NEWS_MIN_AGE = 1800      # rangée relue il y a moins de 30 min : pas besoin de la relire au démarrage


def entry_key(entry):
    return str(entry.get('tmdb') or entry.get('path') or entry.get('label') or '')


def check_row(path, anime=False, min_age=NEWS_MIN_AGE):
    """Nouveautés d'une rangée : la relit chez vStream si sa copie a plus de min_age secondes.
    Renvoie le nombre de titres qui n'y étaient pas encore (None si la copie était récente)."""
    key = 'w:' + ('an:' if anime else '') + path
    cached, age = cache().get_with_age(key)
    if cached is not None and age is not None and age < min_age:
        return None
    before = set(entry_key(e) for e in (cached or {}).get('entries', []))
    entries, _, _ = fetch(path, True, anime, force=True)
    if cached is None:
        return 0                     # rangée encore jamais vue : rien de « nouveau » à signaler
    return sum(1 for e in entries if entry_key(e) not in before)


def refresh_one():
    """Service : met à jour la plus ancienne rangée périmée. True s'il en restait une."""
    queue = refresh_queue()
    pending = queue.all()
    if not pending:
        return False
    key = max(pending, key=lambda k: pending[k].get('time', 0))
    try:
        info = queue.pop(key) or {}
    except (IOError, OSError) as error:
        # Box pleine : la rangée relue ne pourrait pas être gardée, et elle serait relue à chaque tour.
        _full(error)
        return False
    if info.get('path'):
        kodi.set_activity(kodi.T(32939))
        try:
            fetch(info['path'], key.startswith('w:'), info.get('anime', False), force=True)
        finally:
            kodi.set_activity('')
    return bool(queue.all())


def fetch_pages(path, pages, widget=False, anime=False, still_wanted=lambda: True, missed=None):
    """Pages 1 à `pages` d'une liste vStream mises bout à bout (défilement continu).

    Renvoie (éléments, liens d'hébergeurs de la 1re page, adresse de la page suivante).
    missed (liste) : reçoit l'adresse d'une page qui n'est pas arrivée (site lent, box occupée).
    Elle reste « page suivante », proposée à la main plutôt que rechargée en boucle."""
    entries, hosters, next_page = fetch(path, widget, anime, still_wanted=still_wanted)
    entries = list(entries)        # copie : ne pas modifier la liste mise en cache
    seen = set(e.get('path') for e in entries)
    count = 1
    while next_page and count < min(MAX_PAGES, max(1, pages)):
        if not still_wanted():
            break
        more, _, following = fetch(next_page, widget, anime, still_wanted=still_wanted)
        count += 1
        if not more:
            if missed is not None:
                missed.append(next_page)
            break      # page pas reçue : la suite reste proposée (pas la fin de la liste)
        fresh = [e for e in more if e.get('path') not in seen]
        if not fresh:
            next_page = None
            break
        seen.update(e.get('path') for e in fresh)
        entries += fresh
        next_page = following
    return entries, hosters, next_page
