# Paquets Kodi

Fichiers générés par `python3 tools/build_repo.py` à partir des dossiers des extensions. Ne pas les modifier à la main.

- `repository.raketaflow/repository.raketaflow-1.1.0.zip` : le dépôt Kodi, à installer en premier (une copie est aussi à la racine). Il donne aussi accès au dépôt de vStream.
- `plugin.video.raketaflow/plugin.video.raketaflow-2.0.0.zip` : l’extension (lecture en un clic, épisode suivant, reprise, TV filtrée, assistant).
- `skin.raketaflow/skin.raketaflow-2.0.0.zip` : le skin.

`addons.xml` et `addons.xml.md5`, à la racine, sont l’index que Kodi lit pour trouver les extensions et leurs mises à jour. `index.html` est la page que Kodi ouvre quand on ajoute la source `https://vagnondily.github.io/raptd/`.
