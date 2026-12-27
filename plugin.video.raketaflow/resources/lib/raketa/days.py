# -*- coding: utf-8 -*-
"""Dates de TMDB."""
import datetime


def parse_day(value):
    """« 2026-07-17 » -> date, sinon None.

    Jamais datetime.strptime : dans Kodi (Python 3.11 sur Android), il garde le module _strptime du
    premier script qui l'a appelé ; une fois ce script fini, tout appel suivant lève « TypeError:
    'NoneType' object is not callable » (la recherche des liens s'arrêtait net, seule la
    bande-annonce restait)."""
    parts = str(value or '')[:10].split('-')
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    try:
        return datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None
