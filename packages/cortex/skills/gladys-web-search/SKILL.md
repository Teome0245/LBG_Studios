---
name: gladys-web-search
description: Moteur de recherche web locale souveraine 0€ pour Gladys et Lia. Interroge le web en direct via SearXNG sans clé d'API ni limite externe.
inputs:
  query: (str) Mots-clés de la recherche
  limit: (int, optionnel) Nombre de résultats (défaut: 5)
  json: (bool, optionnel) Renvoie le format JSON brut
commands:
  run: tools/gladys_web_search.py
---

# Skill Gladys : Recherche Web Souveraine (0€ Cloud)

## Rôle et Contexte
Gladys et son incarnation Lia disposent d'un accès au Web mondial sans dépendre d'abonnements tiers ni d'API propriétaires (Tavily, Serper, etc.).
L'outil s'appuie sur une instance locale **SearXNG** conteneurisée sur le LAN (`http://127.0.0.1:8888`), garantissant la confidentialité des requêtes et un coût d'exploitation de 0 €.

## Infrastructure & Service
- **Conteneur Docker** : `gladys-searxng`
- **Port d'écoute** : `127.0.0.1:8888` / `192.168.0.143:8888`
- **Démarrage / Arrêt** :
  - Démarrage : `packages/cortex/infra/scripts/start_searxng.sh`
  - Arrêt : `packages/cortex/infra/scripts/stop_searxng.sh`

## Utilisation CLI
```bash
# Recherche rapide formatée en Markdown
python3 tools/gladys_web_search.py "Dernières actualités Godot 4.6"

# Recherche avec export JSON (pour intégration agent)
python3 tools/gladys_web_search.py "FastAPI lifespan" --limit 3 --json
```

## Intégration Python (Cortex / Agents)
```python
from tools.gladys_web_search import gladys_search

results = gladys_search("Sujet à explorer", limit=5)
for r in results:
    print(r["title"], r["url"], r["snippet"])
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_web_search.py "Godot 4.6" --limit 2 --json`
- Critères de fin observables : code retour `0`, tableau JSON non vide contenant au moins `title` et `url` via SearXNG local (`:8888`) sans erreur de connexion.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `tools/gladys_web_search.py` (jamais le prompt système global).
