# -*- coding: utf-8 -*-
"""Textes de l'écran de chargement : informations du titre et critères de choix de la source.

Pas de dépendance à Kodi : player.py lit les informations et les réglages, puis appelle ces
fonctions pour composer les lignes affichées pendant la recherche des sources.
"""
from . import textmatch

UNKNOWN_GENRES = ('autre / inconnu', 'other / unknown', 'unknown', 'inconnu')


def same_title(wanted, shown):
    """L'élément sélectionné dans Kodi est-il bien le titre lancé ? (sinon ses infos sont d'un autre)"""
    return textmatch.title_similarity(wanted or '', shown or '') >= 0.75


def _number(value):
    try:
        return float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return 0.0


def duration_text(minutes):
    """95 -> « 1 h 35 », 42 -> « 42 min »."""
    minutes = int(_number(minutes))
    if minutes <= 0:
        return ''
    if minutes < 60:
        return '%d min' % minutes
    return '%d h %02d' % (minutes // 60, minutes % 60)


def meta_line(year=None, genre='', minutes=0, rating=0, mpaa=''):
    """« 2023 · Action / Aventure · 2 h 08 · ★ 7.4 · 12+ » (les parties vides sont omises)."""
    parts = []
    if year and str(year).strip() not in ('0', ''):
        parts.append(str(year).strip())
    genre = (genre or '').strip()
    if genre and genre.lower() not in UNKNOWN_GENRES:
        parts.append(' / '.join(g.strip() for g in genre.replace('|', '/').split('/') if g.strip())[:60])
    duration = duration_text(minutes)
    if duration:
        parts.append(duration)
    score = _number(rating)
    if score > 0:
        parts.append(u'★ %.1f' % score)
    mpaa = (mpaa or '').strip()
    if mpaa:
        parts.append(mpaa.replace('Rated ', '').replace('FR:', '').strip())
    return u'  ·  '.join(parts)


def criteria_line(langs, min_height=0, max_height=0, block_cam=True, premium=(), texts=None):
    """« MULTI › VF › VOSTFR  ·  1080p minimum  ·  sans CAM  ·  Premium : Real-Debrid »."""
    texts = texts or {}
    parts = [u' › '.join(lang.upper() for lang in langs[:3])] if langs else []
    if min_height:
        parts.append(texts.get('min', '%dp minimum') % min_height)
    if max_height:
        parts.append(texts.get('max', '%dp maximum') % max_height)
    if block_cam:
        parts.append(texts.get('nocam', 'no CAM'))
    if premium:
        parts.append(texts.get('premium', 'Premium: %s') % ', '.join(premium))
    return u'  ·  '.join(parts)
