#!/usr/bin/env python3
"""Écrit les fichiers de langue (strings.po) du skin et de l'extension à partir des tables
tools/i18n/skin.tsv et tools/i18n/plugin.tsv (colonnes : id, anglais, français).

Ajouter une langue : une colonne de plus dans les tables, et son code dans LANGS.
Usage : python3 tools/make_po.py
"""
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = [('en_gb', 'en_GB', 1), ('fr_fr', 'fr_FR', 2)]
TARGETS = [('skin.tsv', os.path.join(ROOT, 'skin.raketaflow', 'language')),
           ('plugin.tsv', os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'language'))]


def quote(text):
    return text.replace('\\', '\\\\').replace('"', '\\"')


def read_table(path):
    rows, seen = [], set()
    with io.open(path, encoding='utf-8') as handle:
        for number, line in enumerate(handle, 1):
            line = line.rstrip('\n')
            if not line.strip() or line.startswith('#'):
                continue
            cols = line.split('\t')
            if len(cols) < 3 or not cols[0].isdigit():
                raise SystemExit('%s:%d : ligne invalide' % (path, number))
            if cols[0] in seen:
                raise SystemExit('%s:%d : identifiant %s en double' % (path, number, cols[0]))
            seen.add(cols[0])
            rows.append(cols)
    return sorted(rows, key=lambda r: int(r[0]))


def main():
    for table, folder in TARGETS:
        rows = read_table(os.path.join(ROOT, 'tools', 'i18n', table))
        for code, language, column in LANGS:
            out = ['# Raketa Flow : fichier généré par tools/make_po.py depuis tools/i18n/%s' % table,
                   'msgid ""', 'msgstr ""', '"Content-Type: text/plain; charset=UTF-8\\n"',
                   '"Language: %s\\n"' % language, '']
            for cols in rows:
                english = cols[1]
                translated = cols[column] if column < len(cols) and column != 1 else ''
                out += ['msgctxt "#%s"' % cols[0], 'msgid "%s"' % quote(english),
                        'msgstr "%s"' % quote(translated), '']
            target = os.path.join(folder, 'resource.language.%s' % code, 'strings.po')
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with io.open(target, 'w', encoding='utf-8', newline='\n') as handle:
                handle.write('\n'.join(out))
            print('écrit', os.path.relpath(target, ROOT), len(rows), 'textes')


if __name__ == '__main__':
    main()
