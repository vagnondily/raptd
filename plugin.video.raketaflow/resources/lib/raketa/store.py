# -*- coding: utf-8 -*-
"""Fichiers JSON de l'add-on : points de reprise et cache. Sans dépendance à Kodi."""
import contextlib
import hashlib
import json
import os
import threading
import time

from . import textmatch


def _read(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except (IOError, OSError, ValueError):
        return default


def temp_name(path):
    """Fichier temporaire propre à ce processus et à ce fil : deux écritures en même temps
    (service et extension, qui partagent le même processus Kodi) ne se marchent plus dessus."""
    return '%s.%d.%d.tmp' % (path, os.getpid(), threading.get_ident())


@contextlib.contextmanager
def locked(path):
    """Verrou autour d'un « lire, modifier, écrire » : sinon deux rangées qui s'ouvrent en même
    temps, ou le service et l'extension, effacent les changements l'un de l'autre."""
    try:
        import fcntl
    except ImportError:          # Windows : pas de verrou, écriture atomique quand même
        yield
        return
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path + '.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _write(path, data):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temp = temp_name(path)
    try:
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except (IOError, OSError):
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


def work_key(kind, title, year=None, tmdb=None, season=None, episode=None):
    """Identifiant stable d'une œuvre, pour la reprise."""
    base = 'tmdb%s' % tmdb if tmdb else textmatch.core_title(title).replace(' ', '-')
    if kind == 'episode':
        return 'ep:%s:%s:%s' % (base, int(season or 0), int(episode or 0))
    return 'movie:%s:%s' % (base, year or '')


class ResumeStore(object):
    """Où en est-on de chaque film ou épisode."""

    WATCHED_RATIO = 0.92
    MIN_SECONDS = 60

    def __init__(self, path):
        self.path = path

    def _all(self):
        return _read(self.path, {})

    def get(self, key):
        return self._all().get(key)

    def all(self):
        """Toutes les reprises {clé: entrée} (page d'un titre : où en est-on de la série)."""
        return self._all()

    def update(self, key, touch=True, **fields):
        """touch=False : complète l'entrée sans changer sa place dans « Continuer » (travail de fond)."""
        with locked(self.path):
            data = self._all()
            entry = data.get(key, {'key': key})
            if entry.get('watched') and fields.get('watched') is False:
                entry['seen'] = True          # déjà vu en entier, relancé un moment (entrées d'avant la 2.23 aussi)
            entry.update(fields)
            if touch or 'updated' not in entry:
                entry['updated'] = int(time.time())
                entry.pop('row_off', None)    # relancé : il revient dans « Continuer »
            data[key] = entry
            _write(self.path, data)
        return entry

    def save_position(self, key, position, total, **fields):
        """Enregistre la position ; au-delà de 92 % l'œuvre est vue et sort de la reprise."""
        if total and position / float(total) >= self.WATCHED_RATIO:
            # seen reste même si on le relance un moment (watched repasse à faux) : « Nouveaux épisodes ».
            return self.update(key, position=0, total=total, watched=True, seen=True, **fields)
        if position < self.MIN_SECONDS:
            return self.update(key, **fields) if fields else self.get(key)
        return self.update(key, position=int(position), total=int(total or 0), watched=False, **fields)

    def set_art(self, key, art):
        """Complète les images d'une reprise sans changer sa place dans la rangée."""
        with locked(self.path):
            data = self._all()
            if key in data:
                data[key]['art'] = dict(art, **(data[key].get('art') or {}))
                _write(self.path, data)

    def resume_point(self, key):
        entry = self.get(key) or {}
        if entry.get('watched'):
            return 0
        return int(entry.get('position') or 0)

    def remove(self, key):
        with locked(self.path):          # comme update : une écriture d'un autre appel n'est pas perdue
            data = self._all()
            if data.pop(key, None) is not None:
                _write(self.path, data)

    WATCHING = ('kind', 'tmdb', 'position', 'total', 'watched', 'seen', 'play_url', 'show_key', 'updated')

    @staticmethod
    def _same_film(data, key):
        """Clés du même film noté sous une autre année (deux catalogues ne donnent pas toujours la même) :
        l'icône de son affiche et sa page sont les mêmes."""
        if not key.startswith('movie:tmdb') or key.count(':') != 2:
            return []
        film = key.rsplit(':', 1)[0] + ':'
        return [k for k in data if k != key and k.startswith(film)]

    def mark_seen(self, key, **fields):
        """« Marquer comme vu » à la main. Un épisode d'avant celui où l'on en est (rattrapage d'une série
        vue ailleurs) ne fait pas reculer la série ; un vieil épisode plus loin, ouvert par erreur ou lors
        d'un premier visionnage, ne compte pas."""
        def number(entry):
            return int(entry.get('season') or 0), int(entry.get('episode') or 0)
        with locked(self.path):
            data = self._all()
            now = when = int(time.time())
            mine = dict(data.get(key) or {'key': key}, **fields)
            if mine.get('kind') == 'episode':
                # Où en est la série : le dernier épisode lancé (hors spéciaux), comme sur sa page.
                started = [e for e in data.values() if e.get('kind') == 'episode' and e.get('updated')
                           and str(e.get('tmdb')) == str(mine.get('tmdb')) and int(e.get('season') or 0) > 0]
                if started:
                    here = max(started, key=lambda e: (e['updated'],) + number(e))
                    if number(here) > number(mine):
                        when = min(now, here['updated'] - 1)
            mine.update(position=0, watched=True, seen=True, updated=when)
            data[key] = mine
            for other in self._same_film(data, key):
                if data[other].get('position') or data[other].get('play_url'):
                    data[other].update(position=0, watched=True, seen=True)
            _write(self.path, data)

    def forget_watching(self, key):
        """« Marquer comme pas vu » : comme si on ne l'avait jamais lancé. Le lien qui a marché reste."""
        with locked(self.path):
            data = self._all()
            mine = [k for k in [key] + self._same_film(data, key) if k in data]
            for one in mine:
                data[one] = dict((k, v) for k, v in data[one].items() if k not in self.WATCHING)
            if mine:
                _write(self.path, data)

    def take_off(self, key):
        """« Retirer de cette rangée » dans « Continuer » : la carte s'en va, sans oublier où l'on en est.
        Elle y revient dès que le titre est relancé."""
        with locked(self.path):
            data = self._all()
            if key in data:
                data[key]['row_off'] = True   # pas une date : l'heure de la box est parfois fausse
                _write(self.path, data)

    @staticmethod
    def _left_further(entry, entries):
        """L'épisode en cours plus loin que celui-ci (déjà vu, relancé un moment ou par erreur). Il doit
        suivre un épisode vu : un épisode ouvert par erreur bien plus loin ne compte pas."""
        def number(e):
            return int(e.get('season') or 0), int(e.get('episode') or 0)
        mine = [e for e in entries if e.get('show_key') == entry['show_key']]
        for other in mine:                                          # le plus récent d'abord
            if other.get('watched') or number(other) <= number(entry):
                continue
            season, episode = number(other)
            before = [e for e in mine if number(e) < (season, episode) and number(e)[0] > 0
                      and (number(e) == (season, episode - 1) or (episode == 1 and number(e)[0] == season - 1))]
            if before and max(before, key=number).get('watched'):
                return other
        return None

    def in_progress(self, limit=30):
        """Reprises en cours, la plus récente d'abord, un seul épisode par série.

        Pour une série, c'est l'épisode lancé en dernier qui compte, même commencé depuis moins
        d'une minute (épisode suivant à peine lancé) : il remplace l'épisode d'avant. S'il est vu ou
        retiré de la rangée, un vieil épisode laissé en route ne prend pas sa place, sauf s'il est
        la suite de ce qui a été vu (revoir le début ne fait pas oublier où l'on en est)."""
        entries = [e for e in self._all().values()
                   if e.get('watched') or e.get('position') or (e.get('show_key') and e.get('play_url'))]
        entries.sort(key=lambda e: (e.get('updated', 0), not e.get('watched')), reverse=True)
        seen_shows = set()
        out = []
        for entry in entries:
            show = entry.get('show_key')
            if show:
                if show in seen_shows:
                    continue
                if entry.get('watched') and str(entry.get('season')) == '0':
                    continue                  # épisode spécial vu : ne dit rien de l'avancement de la série
                seen_shows.add(show)
                if entry.get('watched'):
                    entry = self._left_further(entry, entries) or entry
            if entry.get('watched') or entry.get('row_off'):
                continue
            out.append(entry)
            if len(out) >= limit:
                break
        return out

    def shows(self, anime=None, limit=30):
        """Séries commencées, la plus récente d'abord : le dernier épisode lancé de chacune (même vu
        jusqu'au bout : la suite reste à voir). anime : True animés seulement, False sans eux."""
        latest, taken_off = {}, {}
        for entry in self._all().values():
            tmdb = str(entry.get('tmdb') or '')
            if entry.get('kind') != 'episode' or not tmdb.isdigit() or not entry.get('show'):
                continue
            if not (entry.get('position') or entry.get('watched') or entry.get('play_url')):
                continue
            taken_off[tmdb] = max(taken_off.get(tmdb, 0), entry.get('shelf_off') or 0)
            if tmdb not in latest or entry.get('updated', 0) > latest[tmdb].get('updated', 0):
                latest[tmdb] = entry
        out = [e for t, e in latest.items() if e.get('updated', 0) > taken_off[t]
               and (anime is None or bool(e.get('anime')) == anime)]
        out.sort(key=lambda e: e.get('updated', 0), reverse=True)
        return out[:limit]

    def take_show_off(self, tmdb):
        """Retire une série de « Mes séries en cours » sans oublier où l'on en est : elle y revient au
        prochain épisode lancé."""
        now = int(time.time())
        with locked(self.path):
            data = self._all()
            for entry in data.values():
                if entry.get('kind') == 'episode' and str(entry.get('tmdb') or '') == str(tmdb):
                    entry['shelf_off'] = now
            _write(self.path, data)


class Cache(object):
    """Cache disque des listes (accueil plus rapide sur une petite box)."""

    def __init__(self, folder):
        self.folder = folder

    def _path(self, key):
        return os.path.join(self.folder, hashlib.md5(key.encode('utf-8')).hexdigest() + '.json')

    def get(self, key, max_age):
        entry = _read(self._path(key), None)
        if not entry or time.time() - entry.get('time', 0) > max_age:
            return None
        return entry.get('data')

    def get_with_age(self, key):
        """(données, âge en secondes) même périmées, ou (None, None)."""
        entry = _read(self._path(key), None)
        if not entry:
            return None, None
        return entry.get('data'), time.time() - entry.get('time', 0)

    def stamp(self, key):
        """Heure d'enregistrement d'une entrée (0 si absente)."""
        entry = _read(self._path(key), None)
        return entry.get('time', 0) if entry else 0

    def put(self, key, data):
        """Faux si l'écriture est refusée (box pleine) : une copie en moins, pas une rangée en erreur."""
        try:
            _write(self._path(key), {'time': int(time.time()), 'data': data})
        except (IOError, OSError):
            return False
        return True

    def clear(self, only=''):
        """only : seulement les entrées dont le début contient ce texte."""
        if not os.path.isdir(self.folder):
            return 0
        count = 0
        for name in os.listdir(self.folder):
            path = os.path.join(self.folder, name)
            if not name.endswith('.json'):
                continue
            if only:
                with open(path, 'rb') as handle:
                    if only.encode('utf-8') not in handle.read(200):
                        continue
            os.remove(path)
            count += 1
        return count


class JsonDict(object):
    """Petit dictionnaire persistant (un fichier JSON)."""

    def __init__(self, path):
        self.path = path

    def all(self):
        return _read(self.path, {})

    def get(self, key, default=None):
        return self.all().get(key, default)

    def set(self, key, value):
        with locked(self.path):
            data = self.all()
            data[key] = value
            _write(self.path, data)

    def pop(self, key, default=None):
        """Retire la clé et rend sa valeur (comme dict.pop)."""
        with locked(self.path):
            data = self.all()
            if key not in data:
                return default
            value = data.pop(key)
            _write(self.path, data)
            return value

    def merge(self, values, new_keys=()):
        """Écrit plusieurs clés d'un coup. Seules les clés encore présentes sont remplacées, plus
        celles de new_keys : une clé retirée entre-temps (autre fil) n'est pas remise."""
        with locked(self.path):
            data = self.all()
            for key, value in values.items():
                if key in data or key in new_keys:
                    data[key] = value
            _write(self.path, data)


class IntroMemory(JsonDict):
    """Intros passées à la main, par série : la fenêtre apprise sert aux épisodes suivants."""

    KEEP = 6

    def history(self, show_key):
        return self.get(show_key, []) if show_key else []

    def remember(self, show_key, start, end):
        if not show_key:
            return
        marks = self.history(show_key)
        marks.append({'start': round(float(start), 1), 'end': round(float(end), 1), 'time': int(time.time())})
        self.set(show_key, marks[-self.KEEP:])


class CustomRows(JsonDict):
    """Rangées « Mes extensions » ajoutées depuis n'importe quel dossier d'add-on."""

    MAX = 6

    def rows(self):
        return self.get('rows', [])

    def add(self, label, path, style='poster'):
        rows = [r for r in self.rows() if r.get('path') != path]
        rows.append({'label': label, 'path': path, 'style': style})
        self.set('rows', rows[-self.MAX:])
        return len(rows) > self.MAX

    def remove(self, index):
        rows = self.rows()
        if 0 <= index < len(rows):
            rows.pop(index)
            self.set('rows', rows)

    def move(self, index, step):
        rows = self.rows()
        target = index + step
        if 0 <= index < len(rows) and 0 <= target < len(rows):
            rows[index], rows[target] = rows[target], rows[index]
            self.set('rows', rows)
