# -*- coding: utf-8 -*-
"""Fichiers JSON de l'add-on : points de reprise et cache. Sans dépendance à Kodi."""
import contextlib
import errno
import functools
import hashlib
import json
import os
import threading
import time

from . import textmatch


# Fichier que le stockage de la box ne rend plus, toujours refusé depuis ce temps : mis de côté (.bad). Sinon plus
# rien n'était jamais noté (reprise, « vu », liens). Manquer de mémoire ou de fichiers ouverts n'est pas une panne.
BROKEN = (errno.EIO, errno.EACCES, errno.EPERM, getattr(errno, 'EBADMSG', errno.EIO), getattr(errno, 'EUCLEAN', errno.EIO))
BROKEN_AFTER, BROKEN_TIMES = 600, 5         # s, lectures refusées
_REFUSED = {}                # {fichier : [refusé depuis, combien de fois]}
REFUSED = '.refused'         # la même note, sur la box : chaque clic est un nouveau Python, qui recomptait depuis 1


def _set_aside(path, error):
    """True : fichier abîmé pour de bon, renommé ; un nouveau le remplace."""
    if error.errno not in BROKEN:
        return False
    now = time.monotonic()                       # (l'heure de la box peut sauter de plusieurs années)
    since, count = _refusals(path)
    if since is None or since > now:             # premier refus, ou box rallumée depuis
        since, count = now, 0
    if now - since < BROKEN_AFTER or count + 1 < BROKEN_TIMES:
        try:
            with open(path + REFUSED, 'w', encoding='utf-8') as handle:
                handle.write('%d %d' % (since, count + 1))
            _REFUSED.pop(path, None)
        except OSError:
            _REFUSED[path] = [since, count + 1]      # (rien ne s'écrit : gardé en mémoire)
        return False
    try:
        os.replace(path, path + '.bad')
    except OSError:
        return False
    _forget_refusals(path)
    return True


def _refusals(path):
    try:
        with open(path + REFUSED, 'r', encoding='utf-8') as handle:
            since, count = handle.read().split()
        return int(since), int(count)
    except (OSError, ValueError):
        return _REFUSED.get(path) or (None, 0)


def _forget_refusals(path):
    _REFUSED.pop(path, None)
    try:
        os.unlink(path + REFUSED)
    except OSError:
        pass


def _read(path, default, strict=False):
    """Contenu du fichier, `default` s'il n'existe pas ou n'est pas lisible. La box peut refuser de l'ouvrir un
    instant (trop de fichiers ouverts, stockage qui cale) : on réessaie, et strict=True (lecture faite pour le
    réécrire) lève alors l'erreur. Pris pour vide, tout l'historique était remplacé par un seul titre."""
    for again in (True, True, False):
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                data = json.load(handle)
            _forget_refusals(path)
            return data
        except (FileNotFoundError, NotADirectoryError, ValueError):
            return default
        except (IOError, OSError) as error:
            if again:
                time.sleep(0.05)
            elif strict and not _set_aside(path, error):
                raise
    return default


def changing(method):
    """Pour une méthode qui lit self.path, le modifie et le réécrit : une seule à la fois, et la lecture est stricte
    (self.strict, voir _read). Un fichier refusé un instant par la box passait pour vide : la liste, les favoris ou
    les profils étaient réécrits avec le seul nouvel élément."""
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        with locked(self.path):
            before, self.strict = getattr(self, 'strict', False), True
            try:
                return method(self, *args, **kwargs)
            finally:
                self.strict = before
    return run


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


KEEP_DECODED = 4 * 1024 * 1024     # octets : au-delà, le garder en mémoire pèserait trop sur une petite box
_DECODED = {}            # adresse d'un gros fichier -> (date, taille, numéro), contenu déjà lu


def _stamp(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size, info.st_ino


def _same_names(data):
    """Titres sans numéro TMDB, notés avant la 2.24 : « Le Cœur des hommes » y était « le-cur-des-hommes ». Relancé,
    il avait une deuxième entrée, et la première restait dans « Continuer ». Chacun reprend sa clé d'aujourd'hui."""
    for key, entry in list(data.items()):
        kind = 'episode' if key.startswith('ep:') else 'movie'
        name = entry.get('show' if kind == 'episode' else 'title')
        if entry.get('tmdb') or not name or not key.startswith(('ep:', 'movie:')) or key.split(':')[1].startswith('tmdb'):
            continue
        now = work_key(kind, name, key.split(':')[2] if kind == 'movie' and key.count(':') == 2 else None, None,
                       entry.get('season'), entry.get('episode'))
        if now != key and key.split(':')[2:] == now.split(':')[2:]:
            entry = dict(data.pop(key), key=now)
            if entry.get('show_key'):
                entry['show_key'] = work_key('movie', name)
            if (entry.get('updated') or 0) >= ((data.get(now) or {}).get('updated') or 0):
                data[now] = entry
    return data


def _read_entries(path, strict=False):
    """{clé: entrée}, relu seulement si le fichier a changé : après des années, l'historique pèse plusieurs Mo,
    et il était lu huit fois avant l'ouverture de l'accueil. Chaque appel reçoit ses propres entrées."""
    stamp = _stamp(path)
    kept = _DECODED.get(path)
    if stamp is None or not kept or kept[0] != stamp:
        found = _read(path, None, strict)
        data = found if isinstance(found, dict) else {}
        kept = stamp, _same_names(dict((k, v) for k, v in data.items() if isinstance(v, dict)))
        if stamp and stamp[1] <= KEEP_DECODED and found is not None:      # (lecture ratée : jamais retenue)
            _DECODED[path] = kept
    return dict((key, dict(entry)) for key, entry in kept[1].items())


def _clock(data):
    """L'heure à noter : jamais avant ce qui est déjà noté. Une box rallumée sans internet est souvent en 1970 ou
    des mois en arrière, et ce qu'on y regardait passait pour très vieux (absent de « Continuer »)."""
    now = int(time.time())
    latest = max([entry.get('updated') or 0 for entry in data.values()] or [0])
    return now if now >= latest else int(latest) + 1


class ResumeStore(object):
    """Où en est-on de chaque film ou épisode."""

    WATCHED_RATIO = 0.92
    MIN_SECONDS = 60

    def __init__(self, path):
        self.path = path
        self.playing = path + '.now'      # position de la vidéo en cours, notée chaque minute (voir note_position)

    def _all(self, strict=False):
        late = _read(self.playing, None, strict)      # (lu avant l'historique : la vidéo qui finit l'y met, puis l'efface)
        data = _read_entries(self.path, strict)
        if isinstance(late, dict) and late.get('key') and isinstance(late.get('fields'), dict) \
                and (late.get('updated') or 0) >= ((data.get(late['key']) or {}).get('updated') or 0):
            self._apply(data, late['key'], late['fields'], late.get('updated'))
        return data

    def _write(self, data):
        """Tout l'historique (position de la vidéo en cours comprise : _all l'y a mise)."""
        _write(self.path, data)
        try:
            os.remove(self.playing)
        except OSError:
            pass

    @staticmethod
    def _apply(data, key, fields, updated=None):
        entry = data.setdefault(key, {'key': key})
        if entry.get('watched') and fields.get('watched') is False:
            entry['seen'] = True              # déjà vu en entier, relancé un moment (entrées d'avant la 2.23 aussi)
        entry.update(fields)
        if updated:
            entry['updated'] = updated
            entry.pop('row_off', None)        # relancé : il revient dans « Continuer »
        return entry

    def get(self, key):
        return self._all().get(key)

    def all(self):
        """Toutes les reprises {clé: entrée} (page d'un titre : où en est-on de la série)."""
        return self._all()

    def update(self, key, touch=True, **fields):
        """touch=False : complète l'entrée sans changer sa place dans « Continuer » (travail de fond)."""
        with locked(self.path):
            data = self._all(strict=True)
            fresh = touch or 'updated' not in (data.get(key) or {})
            entry = self._apply(data, key, fields, _clock(data) if fresh else None)
            self._write(data)
        return entry

    def note_position(self, key, position, total, **fields):
        """Position pendant la lecture, chaque minute : dans un petit fichier à part. Tout l'historique était
        réécrit à chaque fois (près de 600 Mo par heure de vidéo après des années). _all() y ajoute cette position ;
        elle entre dans l'historique à la fin de la vidéo, ou dès qu'autre chose y est écrit."""
        if position < self.MIN_SECONDS or not total or position / float(total) >= self.WATCHED_RATIO:
            return self.save_position(key, position, total, **fields)
        fields.update(position=int(position), total=int(total), watched=False)
        with locked(self.path):
            data = self._all(strict=True)
            late = _read(self.playing, None, True)
            if isinstance(late, dict) and late.get('key') not in (None, key):
                self._write(data)             # la position d'un autre titre, jamais reprise : gardée d'abord
            _write(self.playing, {'key': key, 'fields': fields, 'updated': _clock(data)})
        return None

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
            data = self._all(strict=True)
            if key in data:
                data[key]['art'] = dict(art, **(data[key].get('art') or {}))
                self._write(data)

    def resume_point(self, key):
        entry = self.get(key) or {}
        if entry.get('watched'):
            return 0
        return int(entry.get('position') or 0)

    def remove(self, key):
        with locked(self.path):          # comme update : une écriture d'un autre appel n'est pas perdue
            data = self._all(strict=True)
            if data.pop(key, None) is not None:
                self._write(data)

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
            data = self._all(strict=True)
            now = when = _clock(data)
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
            self._write(data)

    def forget_watching(self, key):
        """« Marquer comme pas vu » : comme si on ne l'avait jamais lancé. Le lien qui a marché reste."""
        with locked(self.path):
            data = self._all(strict=True)
            mine = [k for k in [key] + self._same_film(data, key) if k in data]
            for one in mine:
                data[one] = dict((k, v) for k, v in data[one].items() if k not in self.WATCHING)
            if mine:
                self._write(data)

    def take_off(self, key):
        """« Retirer de cette rangée » dans « Continuer » : la carte s'en va, sans oublier où l'on en est.
        Elle y revient dès que le titre est relancé."""
        with locked(self.path):
            data = self._all(strict=True)
            if key in data:
                data[key]['row_off'] = True   # pas une date : l'heure de la box est parfois fausse
                self._write(data)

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
        with locked(self.path):
            data = self._all(strict=True)
            now = _clock(data)
            for entry in data.values():
                if entry.get('kind') == 'episode' and str(entry.get('tmdb') or '') == str(tmdb):
                    entry['shelf_off'] = now
            self._write(data)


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


def writable(folder):
    """On peut écrire dans ce dossier, essai fait (une clé peut être là et refuser)."""
    test = os.path.join(folder, '.raketa')
    try:
        with open(test, 'w') as handle:
            handle.write('1')
            handle.flush()
            try:
                os.fsync(handle.fileno())           # clé arrachée : sans cela, la mémoire de la box répond « oui »
            except OSError as error:
                if error.errno not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):
                    raise
        try:
            os.remove(test)
        except OSError as error:
            if error.errno != errno.ENOENT:         # (essayé au même instant ailleurs : déjà effacé)
                raise
        return True
    except (IOError, OSError):
        return False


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
            data = _read(self.path, {}, True)
            data[key] = value
            _write(self.path, data)

    def pop(self, key, default=None):
        """Retire la clé et rend sa valeur (comme dict.pop)."""
        with locked(self.path):
            data = _read(self.path, {}, True)
            if key not in data:
                return default
            value = data.pop(key)
            _write(self.path, data)
            return value

    def merge(self, values, new_keys=()):
        """Écrit plusieurs clés d'un coup. Seules les clés encore présentes sont remplacées, plus
        celles de new_keys : une clé retirée entre-temps (autre fil) n'est pas remise."""
        with locked(self.path):
            data = _read(self.path, {}, True)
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
