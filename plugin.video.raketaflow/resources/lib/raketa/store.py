# -*- coding: utf-8 -*-
"""Fichiers JSON de l'add-on : points de reprise et cache. Sans dépendance à Kodi."""
import hashlib
import json
import os
import time

from . import textmatch


def _read(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except (IOError, OSError, ValueError):
        return default


def _write(path, data):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    temp = path + '.tmp'
    with open(temp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(temp, path)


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

    def update(self, key, **fields):
        data = self._all()
        entry = data.get(key, {'key': key})
        entry.update(fields)
        entry['updated'] = int(time.time())
        data[key] = entry
        _write(self.path, data)
        return entry

    def save_position(self, key, position, total, **fields):
        """Enregistre la position ; au-delà de 92 % l'œuvre est vue et sort de la reprise."""
        if total and position / float(total) >= self.WATCHED_RATIO:
            return self.update(key, position=0, total=total, watched=True, **fields)
        if position < self.MIN_SECONDS:
            return self.update(key, **fields) if fields else self.get(key)
        return self.update(key, position=int(position), total=int(total or 0), watched=False, **fields)

    def set_art(self, key, art):
        """Complète les images d'une reprise sans changer sa place dans la rangée."""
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
        data = self._all()
        if data.pop(key, None) is not None:
            _write(self.path, data)

    def in_progress(self, limit=30):
        """Reprises en cours, la plus récente d'abord, un seul épisode par série."""
        entries = [e for e in self._all().values() if e.get('position') and not e.get('watched')]
        entries.sort(key=lambda e: e.get('updated', 0), reverse=True)
        seen_shows = set()
        out = []
        for entry in entries:
            show = entry.get('show_key')
            if show:
                if show in seen_shows:
                    continue
                seen_shows.add(show)
            out.append(entry)
            if len(out) >= limit:
                break
        return out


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
        _write(self._path(key), {'time': int(time.time()), 'data': data})

    def clear(self):
        if not os.path.isdir(self.folder):
            return 0
        count = 0
        for name in os.listdir(self.folder):
            if name.endswith('.json'):
                os.remove(os.path.join(self.folder, name))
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
        data = self.all()
        data[key] = value
        _write(self.path, data)

    def pop(self, key):
        data = self.all()
        if data.pop(key, None) is not None:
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
