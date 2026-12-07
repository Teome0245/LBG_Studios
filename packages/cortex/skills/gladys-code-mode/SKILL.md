---
name: gladys-code-mode
description: Exécuteur Code Mode et Programmatic Tool Calling 0€ pour Gladys. Permet d'exécuter un script Python multi-outils en un seul tour, réduisant la consommation de tokens et le temps de latence.
inputs:
  code: (str) Code Python scripté à exécuter
  file: (str, optionnel) Chemin vers un script Python
commands:
  run: tools/gladys_code_mode.py
---

# Skill Gladys : Code Mode & Programmatic Tool Calling

## Rôle et Contexte
Inspiré du **Code Mode** et du **Programmatic Tool Calling** (Cloudflare / Anthropic), ce skill permet à Gladys d'orchestrer ses sous-systèmes (sondes, recherche SearXNG, analyse AST, lecture de fichiers) dans **un script unique** exécuté localement, au lieu de multiplier les allers-retours MCP lents et coûteux en contexte.

## Primitives Exposées dans le Namespace `gladys`
- `gladys.search(query: str, limit: int = 5)` : Recherche Web via SearXNG local 0€.
- `gladys.probe(host: str, port: int)` : Sonde de connectivité TCP rapide.
- `gladys.probe_topology()` : Sonde en 1 coup les 6 machines/services LAN LBG.
- `gladys.blast_radius(target: str)` : Calcule les fichiers impactés par un changement de code.
- `gladys.read_text(relative_path: str)` : Lecture sécurisée d'un fichier du repo.

## Utilisation CLI
```bash
# Exécution d'un script inline
python3 tools/gladys_code_mode.py -c "
topo = gladys.probe_topology()
impact = gladys.blast_radius('packages/cortex/backend/config.py')
result = {'alive': [k for k, v in topo.items() if v['alive']], 'impact': impact['impact_count']}
"
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_code_mode.py -c "result = gladys.probe_topology()"`
- Critères de fin observables : JSON valide avec `"success": true`, `"error": null` et dictionnaire des hôtes LAN renseigné.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `GladysNamespace` (jamais le prompt système global).
