# -*- coding: utf-8 -*-
"""Même genre de lien d'un épisode à l'autre.

Quand un épisode a joué (lien vStream ou torrent, trouvé seul ou choisi à la main), on note ce qui
le caractérise : le site et l'hébergeur et la langue d'un lien, l'équipe qui a sorti le torrent
(« [AnoZu] », « -ToonsHub »), sa qualité. Pour l'épisode suivant de la même série, les sources de
même genre passent devant les autres ; s'il n'y en a pas, l'ordre habituel reste. Le site compte le
plus : d'un site à l'autre, la langue et les voix changent souvent.

Rien ici ne parle à Kodi : le rangement se teste seul."""

import re

DEAD = 'dead'                      # = linkcheck.DEAD (pas d'import : linkpref reste sans Kodi)
LOW_SEEDS = 3                      # = torrents.MIN_SEEDS

FRENCH = ('vf', 'multi')           # les deux ont le son français
SITE, HOST, LANG = 4, 2, 1         # même site, même hébergeur, même langue

PREF_MAX_AGE = 120 * 24 * 3600      # une série reprise après quelques mois garde son genre de lien

_BRACKET = re.compile(u'^\\s*[\\[\\(【]([^\\]\\)】]{2,40})[\\]\\)】]')
_TAIL = re.compile(r'-([A-Za-z0-9][A-Za-z0-9_]{1,30})$')
_NOT_GROUP = re.compile(r'^(?:\d{3,4}p|[xh]\.?26[45]|hevc|avc|web|webrip|dl|bluray|aac\d*|ddp?\d*|'
                        r'e?ac3|opus|flac|multi|vostfr|vf|vff|truefrench|french|dual|subs?|proper|repack|'
                        r'\d+)$', re.I)


def _norm(text):
    return re.sub(r'[^a-z0-9]+', '', (text or '').lower())


def release_group(name):
    """Équipe qui a sorti un torrent : « [AnoZu] Overgeared - 01 » → anozu,
    « Overgeared.S01E01.1080p.WEB-DL-ToonsHub.mkv » → toonshub, sinon ''."""
    name = (name or '').strip()
    if not name:
        return ''
    found = _BRACKET.match(name)
    if found and not _NOT_GROUP.match(found.group(1).strip()):
        return _norm(found.group(1))
    base = re.sub(r'\.(mkv|mp4|avi|ts|m4v|webm)$', '', name, flags=re.I).strip()
    base = re.sub(r'\s*\[[^\]]*\]\s*$', '', base)        # « … -Groupe [rartv] » : l'étiquette du site
    found = _TAIL.search(base)
    if found and not _NOT_GROUP.match(found.group(1)):
        return _norm(found.group(1))
    return ''


def from_source(cand, torrent=False):
    """Ce qu'on retient d'une source qui a joué."""
    cand = cand or {}
    if torrent:
        pref = {'kind': 'torrent', 'group': release_group(cand.get('name')),
                'provider': _norm(cand.get('provider')), 'height': cand.get('height') or 0,
                'lang': cand.get('lang') or ''}
    else:
        pref = {'kind': 'link', 'site': _norm(cand.get('site')), 'host': _norm(cand.get('host')),
                'height': cand.get('height') or 0, 'lang': cand.get('lang') or ''}
    return dict((k, v) for k, v in pref.items() if v)


def same_site(name, pref):
    """Ce site vStream est-il celui de l'épisode précédent ?"""
    return bool(pref and pref.get('site')) and _norm(name) == pref['site']


def speaks(lang, voice):
    """Une source « VF », « MULTI », « VOSTFR » a-t-elle le son choisi à la main pour cette série (voice : code
    de la langue) ? True, False, ou None : on ne sait pas."""
    lang = (lang or '').lower()
    if not voice or not lang:
        return None
    return lang in FRENCH if voice == 'fre' else lang != 'vf'


def speaking_first(cands, voice, torrent=False):
    """Les sources qui n'ont pas la langue choisie passent à la fin, sans changer l'ordre du reste."""
    if not voice:
        return list(cands)
    return sorted(cands, key=lambda c: (c.get('alive') == DEAD, bool(c.get('unsure')),
                                        speaks(c.get('lang') or ('vo' if torrent else ''), voice) is False))


def other_language(info, pref):
    """Ce lien ferait changer de langue par rapport à l'épisode précédent. (Le son français à la place
    d'une version sous-titrée prise faute de mieux : non, c'est ce qui est voulu.) voice : langue du son
    choisie à la main pendant la lecture ; un lien qui ne l'a pas en change."""
    heard = speaks((info or {}).get('lang'), (pref or {}).get('voice'))
    if heard is not None:
        return not heard
    lang, before = (info or {}).get('lang'), (pref or {}).get('lang')
    if not lang or not before or lang == before or (lang in FRENCH and before in FRENCH):
        return False
    return bool(pref.get('chosen')) or lang not in FRENCH


def _score(cand, pref, torrent):
    if not pref:
        return 0
    lang = pref.get('lang')
    if lang and cand.get('lang') and cand.get('lang') != lang:
        if not torrent and lang in FRENCH and cand['lang'] in FRENCH and same_site(cand.get('site'), pref):
            return SITE                            # « VF » puis « MULTI » sur le même site : mêmes voix
        return 0                                   # une autre langue n'est pas « le même genre »
    if torrent:
        if cand.get('seeds') is not None and cand.get('seeds', 0) < LOW_SEEDS:
            return 0                               # presque sans sources : chaque essai peut durer 5 min
        score = 0
        group = release_group(cand.get('name'))
        if group and group == pref.get('group'):
            score += 3
        if pref.get('provider') and _norm(cand.get('provider')) == pref['provider'] \
                and cand.get('height') and cand.get('height') == pref.get('height'):
            score += 1
        return score
    score = 0
    if same_site(cand.get('site'), pref):
        score += SITE
    if pref.get('host') and _norm(cand.get('host')) == pref['host']:
        score += HOST
    if lang and cand.get('lang') == lang and (score or pref.get('chosen')):
        score += LANG              # seule, elle ne passe pas devant les règles (qualité, VF avant MULTI)
    return score


def same_kind_first(cands, pref, torrent=False):
    """Les sources du même genre que l'épisode précédent d'abord (les plus proches en tête), les
    autres ensuite, chacune dans l'ordre reçu (qui suit déjà les règles de l'utilisateur)."""
    voice = (pref or {}).get('voice')
    if not cands or not pref or not pref.get('kind') or (pref['kind'] == 'torrent') != bool(torrent):
        return speaking_first(cands or [], voice, torrent)
    # Un lien marqué mort n'est jamais remonté (site du même genre en panne : ses liens morts
    # passaient devant les vivants et usaient tous les essais). Un lien sous la qualité minimale
    # non plus : « même genre » ne passe jamais devant les règles de l'utilisateur.
    # « Français d'abord » : un épisode joué en version sous-titrée faute de mieux ne fait pas passer
    # la version sous-titrée du suivant devant la française (sauf si l'utilisateur l'a choisie).
    # La langue du son choisie à la main pour la série décide avant tout ça. Un titre que rien ne confirme
    # (« Dexter New Blood » pour « Dexter ») reste derrière les autres, même de la même équipe.
    scored = [(c.get('alive') == DEAD, bool(c.get('unsure')), speaks(c.get('lang') or ('vo' if torrent else ''), voice) is False if voice
               else bool(c.get('foreign')) and not pref.get('chosen'),
               bool(c.get('below_min')), -_score(c, pref, torrent), i, c)
              for i, c in enumerate(cands)]
    scored.sort(key=lambda t: t[:6])
    return [t[6] for t in scored]
