# -*- coding: utf-8 -*-
"""Listes de lecture (« Ma liste » et listes perso) et file « À suivre ».

Une liste garde des titres (films, séries, épisodes) ; « Tout lire » les passe dans la file,
qui se lit à la suite : le titre suivant est préparé pendant la lecture (liens déjà trouvés).
La partie haute est pure (testable sans Kodi).
"""
import time

try:
    from urllib.parse import parse_qsl, urlsplit
except ImportError:  # pragma: no cover
    from urlparse import parse_qsl, urlsplit

from . import store

QUEUE = '__queue__'        # la file « À suivre » est une liste comme les autres, cachée
MAX_LISTS = 6              # rangées « Mes listes » du skin
FIRST_ROW = 5              # leur première rangée dans la rubrique (tools/gen_sections.py)
MAX_ITEMS = 200


def play_key(url):
    """Même identifiant que la reprise (store.work_key) pour une adresse « a=play »."""
    params = dict(parse_qsl(urlsplit(url or '').query))
    if params.get('a') != 'play':
        return url or ''
    kind = 'episode' if params.get('k') == 'episode' else 'movie'
    return store.work_key(kind, params.get('t', ''), params.get('y'), params.get('id'),
                          params.get('s'), params.get('e'))


def make_entry(kind, title, url, tmdb='', year='', art=None, folder=False):
    entry = {'key': play_key(url), 'kind': kind, 'title': title, 'url': url, 'tmdb': str(tmdb or ''),
             'year': str(year or ''), 'art': dict(art or {}), 'folder': bool(folder),
             'added': int(time.time())}
    if is_anime(entry):
        entry['anime'] = True
    return entry


def is_anime(entry):
    """Titre pris dans les Animés (an=1 dans son adresse, celle des listes déjà gardées aussi) : sites
    d'animés d'abord et intro cherchée, comme depuis sa page."""
    return bool(entry.get('anime')) or dict(parse_qsl(urlsplit(entry.get('url') or '').query)).get('an') == '1'


def _same(one, other):
    """Le même titre ? L'adresse d'une série change d'une rangée à l'autre : son numéro TMDB la reconnaît."""
    if one.get('kind') == other.get('kind') == 'show' and one.get('tmdb') and other.get('tmdb'):
        return str(one['tmdb']) == str(other['tmdb'])
    return one.get('key') == other.get('key')


class Lists(object):
    """{'order': [noms], 'lists': {nom: [éléments]}} dans un fichier JSON."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        data = store._read(self.path, {}, getattr(self, 'strict', False))
        data = data if isinstance(data, dict) else {}
        data.setdefault('order', [])
        data.setdefault('lists', {})
        return data

    def _save(self, data):
        store._write(self.path, data)

    def names(self):
        data = self._load()
        return [n for n in data['order'] if n in data['lists'] and n != QUEUE]

    def items(self, name):
        return list(self._load()['lists'].get(name, []))

    @store.changing
    def create(self, name):
        name = (name or '').strip()
        data = self._load()
        if not name or name == QUEUE:
            return False
        if name not in data['lists']:
            if len([n for n in data['order'] if n != QUEUE]) >= MAX_LISTS:
                return False
            data['lists'][name] = []
            data['order'].append(name)
            self._save(data)
        return True

    @store.changing
    def rename(self, old, new):
        new = (new or '').strip()
        data = self._load()
        if old not in data['lists'] or not new or new in data['lists'] or new == QUEUE:
            return False
        data['lists'][new] = data['lists'].pop(old)
        data['order'] = [new if n == old else n for n in data['order']]
        self._save(data)
        return True

    @store.changing
    def delete(self, name):
        data = self._load()
        if data['lists'].pop(name, None) is None:
            return False
        data['order'] = [n for n in data['order'] if n != name]
        self._save(data)
        return True

    @store.changing
    def add(self, name, entry, front=False):
        """Ajoute un titre (une seule fois par liste). False s'il y était déjà."""
        data = self._load()
        if name not in data['lists']:
            if name != QUEUE and len([n for n in data['order'] if n != QUEUE]) >= MAX_LISTS:
                return False
            data['lists'][name] = []
            data['order'].append(name)
        items = data['lists'][name]
        if any(_same(e, entry) for e in items):
            return False
        if len(items) >= MAX_ITEMS and not front:
            return False                    # liste pleine : rien n'est ajouté
        if front:
            items.insert(0, entry)
        else:
            items.append(entry)
        del items[MAX_ITEMS:]
        self._save(data)
        return True

    def has(self, name, entry):
        return any(_same(e, entry) for e in self.items(name))

    @store.changing
    def remove(self, name, key):
        data = self._load()
        items = data['lists'].get(name, [])
        kept = [e for e in items if e.get('key') != key]
        if len(kept) == len(items):
            return False
        data['lists'][name] = kept
        self._save(data)
        return True

    @store.changing
    def move_top(self, name, key):
        data = self._load()
        items = data['lists'].get(name, [])
        found = [e for e in items if e.get('key') == key]
        if not found:
            return False
        data['lists'][name] = found + [e for e in items if e.get('key') != key]
        self._save(data)
        return True

    @store.changing
    def replace(self, name, entries):
        data = self._load()
        if name not in data['lists']:
            data['order'].append(name)
        data['lists'][name] = list(entries)[:MAX_ITEMS]
        self._save(data)

    # File « À suivre »
    def queue(self):
        return self.items(QUEUE)

    def head(self):
        items = self.queue()
        return items[0] if items else None

    def played(self, key):
        """Un titre de la file a démarré (quel que soit le chemin) : il en sort."""
        return self.remove(QUEUE, key)


def is_play(url):
    """Adresse qui lance une vidéo dans Raketa Flow (« sMedia=playlist » de vStream contient aussi « a=play »)."""
    return dict(parse_qsl((url or '').partition('?')[2])).get('a') == 'play'


def playable_url(entry, last_episode=None):
    """Adresse à lire pour « Tout lire » : un film ou un épisode, une série reprend où on en est.

    last_episode : (saison, épisode, fini) du dernier épisode vu de la série, s'il y en a un."""
    url = entry.get('url', '')
    if entry.get('kind') in ('movie', 'episode') and is_play(url):
        return url
    if entry.get('kind') == 'show' and entry.get('tmdb'):
        from .catalog import plugin_url
        season, episode = 1, 1
        if last_episode:
            season, episode, finished = last_episode
            episode += 1 if finished else 0
        return plugin_url(a='play', k='episode', id=entry['tmdb'], t=entry.get('title', ''), s=season,
                          e=episode, an='1' if is_anime(entry) else '')
    return ''


def as_upcoming(entry, url, labels):
    """Carte « À suivre » du lecteur (même forme que l'épisode suivant)."""
    art = entry.get('art') or {}
    return {'label': labels.get('label', ''), 'name': entry.get('title', ''), 'plot': entry.get('plot', ''),
            'thumb': art.get('landscape') or art.get('fanart') or art.get('thumb') or art.get('poster', ''),
            'fanart': art.get('fanart') or art.get('landscape', ''), 'url': url, 'queue': '1'}


# --- Côté Kodi -----------------------------------------------------------------------------

def lists():
    from . import kodi
    return Lists(kodi.user_path('lists.json'))


def last_episode(tmdb):
    """(saison, épisode, fini) du dernier épisode regardé d'une série, d'après la reprise."""
    from . import player
    best = None
    for entry in player.resume_store()._all().values():
        if entry.get('kind') != 'episode' or str(entry.get('tmdb')) != str(tmdb):
            continue
        if str(entry.get('season')) == '0':
            continue                   # épisode spécial : ne dit rien de l'avancement de la série
        if best is None or entry.get('updated', 0) > best.get('updated', 0):
            best = entry
    if not best:
        return None
    finished = best.get('watched') or (best.get('total') and best.get('position', 0) >= best['total'] * 0.92)
    return int(best.get('season') or 1), int(best.get('episode') or 1), bool(finished)


def next_url(entry):
    if entry.get('kind') != 'show':
        return playable_url(entry)
    last = last_episode(entry.get('tmdb'))
    if last and last[2] and entry.get('tmdb'):
        # Dernier épisode vu jusqu'au bout : le vrai suivant, saison suivante comprise (après le
        # dernier épisode de la saison 1 vient S02E01, pas un S01E11 qui n'existe pas).
        try:
            from . import episodes
            found = episodes.next_for({'kind': 'episode', 'tmdb': entry['tmdb'], 'show': entry.get('title', ''),
                                       'season': last[0], 'episode': last[1], 'anime': is_anime(entry)},
                                      strict=True)
            if found and found.get('url'):
                return found['url']
            return ''                  # série finie, ou suite pas encore sortie : titre suivant de la liste
        except LookupError:
            pass                       # liste illisible : l'épisode d'après, sans certitude
        except Exception as error:
            from . import kodi
            kodi.log('Liste, épisode suivant : %s' % error)
    return playable_url(entry, last)


def publish():
    """Rangées « Mes listes » et « À suivre » lues par le skin (adresses changées à chaque modif)."""
    from . import catalog, kodi
    home = kodi.HOME
    rev = str(int(time.time() * 10) % 100000)
    store_ = lists()
    queue = store_.queue()
    if queue:
        home.setProperty('raketa.queue.label', kodi.T(32420) % len(queue))
        home.setProperty('raketa.queue.path', catalog.plugin_url(a='list', n=QUEUE, w=1, v=rev))
    else:
        home.clearProperty('raketa.queue.label')
        home.clearProperty('raketa.queue.path')
    names = store_.names()
    for k in range(1, MAX_LISTS + 1):
        if k <= len(names):
            name = names[k - 1]
            home.setProperty('raketa.lists.r%d.label' % k, '%s (%d)' % (name, len(store_.items(name))))
            home.setProperty('raketa.lists.r%d.path' % k, catalog.plugin_url(a='list', n=name, w=1, v=rev))
        else:
            home.clearProperty('raketa.lists.r%d.label' % k)
            home.clearProperty('raketa.lists.r%d.path' % k)
    if home.getProperty('raketa.section') == 'lists':
        # Rubrique affichée : ses rangées (copiées au clic) reprennent les nouvelles adresses.
        for k in range(1, MAX_LISTS + 1):
            for part in ('label', 'path'):
                # Plateformes, Listes Trakt, Téléchargements, À suivre, puis les listes (voir gen_sections).
                home.setProperty('raketa.r%d.%s' % (k + FIRST_ROW - 1, part),
                                 home.getProperty('raketa.lists.r%d.%s' % (k, part)))
        # « Gérer mes listes » : Kodi ne relit une rangée que si son adresse change.
        from . import homerows
        homerows.reread('a=lists_row', catalog.plugin_url(a='lists_row', w=1, v=rev))


def _focused_art():
    from . import kodi
    art = {}
    for key in ('poster', 'fanart', 'thumb', 'landscape', 'clearlogo'):
        value = kodi.label('ListItem.Art(%s)' % key)
        if value:
            art[key] = value
    return art


def entry_from_params(params):
    """Titre décrit par une adresse de menu contextuel (k, id, t, y, u) + images de l'élément choisi."""
    from . import catalog, suggest
    kind = params.get('k') or 'movie'
    title = params.get('t', '')
    url = params.get('u') or ''
    if kind in ('movie', 'episode') and not url:
        url = catalog.plugin_url(a='play', k=kind, id=params.get('id'), t=title, y=params.get('y'),
                                 s=params.get('s'), e=params.get('e'))
    art = _focused_art()
    if not (art.get('poster') or art.get('fanart')) and params.get('id'):
        art = suggest.details_for(kind, params.get('id')).get('art') or art
    return make_entry(kind, title, url, params.get('id'), params.get('y'), art, folder=kind == 'show')


def add_to_list(params):
    """Menu « Ajouter à une liste… » : liste existante ou nouvelle."""
    import xbmcgui
    from . import kodi
    T = kodi.T
    store_ = lists()
    names = store_.names()
    if not names:
        store_.create(T(32421))                 # « Ma liste » créée au premier ajout
        names = store_.names()
    choice = xbmcgui.Dialog().select(T(32422), names + [T(32423)])
    if choice < 0:
        return
    if choice == len(names):
        name = xbmcgui.Dialog().input(T(32424))
        if not name:
            return
        if not store_.create(name):
            kodi.notify(T(32425) % MAX_LISTS, ms=4000)
            return
        name = name.strip()
    else:
        name = names[choice]
    entry = entry_from_params(params)
    if store_.add(name, entry):
        kodi.notify(T(32426) % (entry['title'], name))
    else:
        _tell_refused(store_, name, entry, name)
    publish()


def _tell_refused(store_, name, entry, label):
    """Titre pas ajouté : il y était déjà, ou la liste est pleine."""
    from . import kodi
    if store_.has(name, entry):
        kodi.notify(kodi.T(32427) % (entry['title'], label))
    else:
        kodi.notify(kodi.T(33533).replace('%s', label).replace('%d', str(MAX_ITEMS)), ms=4000)


def play_after(params):
    """Menu « Lire ensuite » : en fin de file, préparé pendant la vidéo en cours."""
    from . import kodi
    entry = entry_from_params(params)
    url = next_url(entry)
    if not url:
        kodi.notify(kodi.T(32428))
        return
    entry.update(url=url, key=play_key(url), folder=False)      # l'épisode à lire, même pour une série
    store_ = lists()
    if store_.add(QUEUE, entry):
        kodi.notify(kodi.T(32429) % (entry['title'], len(store_.queue())))
    else:
        _tell_refused(store_, QUEUE, entry, kodi.T(32455))
    publish()


def queue_entry(entry, front=False):
    store_ = lists()
    store_.add(QUEUE, entry, front=front)
    publish()


def play_all(name):
    """« Tout lire » : la liste passe dans la file, le premier titre part tout de suite."""
    from . import kodi, player
    entries = []
    for entry in lists().items(name):
        url = next_url(entry)
        if url:
            entries.append(dict(entry, url=url, key=play_key(url), folder=False))
    if not entries:
        player.drop_click()
        kodi.notify(kodi.T(32428))
        return
    try:
        lists().replace(QUEUE, entries[1:])
        publish()
    except (IOError, OSError) as error:        # box pleine : le premier titre part quand même
        from . import listing
        listing.box_full(error)
    player.play_url(entries[0]['url'])


def manage(name):
    """Renommer, vider ou supprimer une liste."""
    import xbmcgui
    from . import kodi
    T = kodi.T
    store_ = lists()
    choice = xbmcgui.Dialog().select(name, [T(32430), T(32431), T(32432)])
    if choice == 0:
        new = xbmcgui.Dialog().input(T(32424), name)
        if new and not store_.rename(name, new):
            kodi.notify(T(32433))
    elif choice == 1:
        if xbmcgui.Dialog().yesno(name, T(32434) % name) and name in store_.names():      # (pas recréée vide)
            store_.replace(name, [])
    elif choice == 2:
        if xbmcgui.Dialog().yesno(name, T(32435) % name):
            store_.delete(name)
    publish()


def remove(name, key):
    lists().remove(name, key)
    publish()


def move_top(name, key):
    lists().move_top(name, key)
    publish()


def new_list():
    import xbmcgui
    from . import kodi
    name = xbmcgui.Dialog().input(kodi.T(32424))
    if not name:
        return
    if lists().create(name):
        kodi.notify(kodi.T(32443) % name.strip())
    else:
        kodi.notify(kodi.T(32425) % MAX_LISTS, ms=4000)
    publish()
