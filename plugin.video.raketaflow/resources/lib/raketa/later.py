# -*- coding: utf-8 -*-
"""Ce qui coûte cher à charger, seulement quand on s'en sert.

Chaque rangée et chaque clic est un nouveau Python : il rechargeait à chaque fois de quoi parler à Internet (http, ssl,
email…), la recherche des liens, le relais et les torrents, même pour une rangée lue sur la box. Une petite box y
passait une demi-seconde par appel."""
import threading
import time
from importlib import import_module
from urllib.parse import urlsplit


def _real(module):
    return import_module('.' + object.__getattribute__(module, '_later_name'), __package__)


class Module(object):
    """Module de l'extension, chargé à son premier usage. S'emploie comme le vrai (lire, remplacer un nom).
    (Son seul nom à lui ne doit exister dans aucun module : voices a déjà un « _name ».)"""

    def __init__(self, name):
        object.__setattr__(self, '_later_name', name)

    def __getattr__(self, name):
        return getattr(_real(self), name)

    def __setattr__(self, name, value):
        setattr(_real(self), name, value)

    def __delattr__(self, name):
        delattr(_real(self), name)


def modules(*names):
    return [Module(name) for name in names]


def load(*names):
    """Charge ces modules à côté, sans faire attendre."""
    def work():
        for name in names:
            try:
                import_module('.' + name, __package__)
            except Exception:                                # (dira son erreur à qui s'en servira)
                pass
    worker = threading.Thread(target=work)
    worker.daemon = True
    worker.start()
    return worker


_LOCK = threading.Lock()
_TLS = []


def tls():
    """Certificats vérifiés comme d'office, lus une seule fois par appel : Python 3.11 relisait leur liste entière
    (plus de 200 Ko) à chaque demande en https."""
    import ssl
    with _LOCK:
        if not _TLS:
            context = ssl._create_default_https_context()
            context.set_alpn_protocols(['http/1.1'])         # (comme http.client quand il fait la sienne)
            if context.post_handshake_auth is not None:
                context.post_handshake_auth = True
            _TLS.append(context)
        return _TLS[0]


def Request(*args, **kwargs):                                # noqa: N802 (même nom que le vrai)
    from urllib.request import Request as real
    return real(*args, **kwargs)


def urlopen(request, *args, **kwargs):
    from urllib.request import urlopen as real
    if (request if isinstance(request, str) else request.full_url).lower().startswith('https:'):
        kwargs.setdefault('context', tls())
    return real(request, *args, **kwargs)


# --- Connexions gardées ouvertes ---------------------------------------------------------------
# urlopen ferme la sienne après chaque réponse : 20 fiches TMDB d'une liste = 20 ouvertures, à 3 allers-retours
# chacune (1 s d'ici en Europe) avant même de demander quoi que ce soit.
KEEP = 20                    # s sans servir : le site l'a sans doute fermée de son côté
_FREE = {}                   # {site: [(connexion, heure de sa dernière réponse)]}


def _taken(host):
    with _LOCK:
        free = _FREE.get(host) or []
        while free:
            line, at = free.pop()
            if 0 <= time.monotonic() - at < KEEP:
                return line
            line.close()
    return None


class _Answer(object):
    """Réponse déjà lue en entier (la connexion sert à la demande suivante) : ce que le code lit d'une réponse d'urlopen."""

    def __init__(self, answer, body):
        self.status, self.headers, self._body = answer.status, answer.headers, body

    def read(self):
        return self._body

    def close(self):
        pass


def urlopen_again(request, timeout):
    """urlopen pour de petites réponses demandées à la suite au même site : la connexion reste ouverte pour la suivante.
    Mêmes erreurs qu'urlopen, qui fait lui-même le reste (redirection, mandataire, adresse sans https)."""
    from http.client import HTTPSConnection, HTTPException
    from urllib.request import getproxies
    parts = urlsplit(request.full_url)
    if parts.scheme != 'https' or request.data is not None or getproxies().get('https'):
        return urlopen(request, timeout=timeout)
    for line in (_taken(parts.netloc), None):
        used = line is not None
        if used:
            line.sock.settimeout(timeout)
        else:
            line = HTTPSConnection(parts.netloc, timeout=timeout, context=tls())
        try:
            line.request('GET', parts.path + ('?' + parts.query if parts.query else ''), headers=dict(request.header_items()))
            answer = line.getresponse()
            body = answer.read()
        except (HTTPException, OSError) as error:
            line.close()
            if used and not isinstance(error, TimeoutError):
                continue                                 # fermée par le site entre-temps : une neuve
            raise
        if answer.will_close:
            line.close()
        else:
            with _LOCK:
                _FREE.setdefault(parts.netloc, []).append((line, time.monotonic()))
        if 300 <= answer.status < 400:
            return urlopen(request, timeout=timeout)     # adresse déplacée : urlopen la suit
        if answer.status >= 400:
            import io
            from urllib.error import HTTPError
            raise HTTPError(request.full_url, answer.status, answer.reason, answer.headers, io.BytesIO(body))
        return _Answer(answer, body)


def __getattr__(name):
    if name == 'HTTPError':                                  # « except later.HTTPError » : cherché si une erreur arrive
        from urllib.error import HTTPError
        return HTTPError
    if name == 'HTTPException':                              # IncompleteRead : coupure au milieu d'une lecture
        from http.client import HTTPException
        return HTTPException
    raise AttributeError(name)
