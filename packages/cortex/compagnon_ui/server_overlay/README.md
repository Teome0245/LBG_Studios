# server_overlay — sous-package Compagnon (CT100)

Surcouches Python appliquées par-dessus le backend orchestrateur sur `CT .100`
(`/opt/orchestrateur`). Ce dossier est un **sous-package autonome** (ticket plan
5.1) : il a son propre `pyproject.toml` (source de vérité de version) et une
carte `overlay.map` qui décrit chaque fichier livré.

## Packaging atomique

```bash
# Construire le paquet versionné (tarball + MANIFEST.sha256 + VERSION)
bash packages/cortex/infra/scripts/build_server_overlay_package.sh --out /tmp/overlay

# Déploiement atomique complet (build → upload → checksum → apply + rollback)
bash packages/cortex/infra/scripts/deploy_compagnon_100.sh --smoke

# Vérifier la version déployée sur CT100
bash packages/cortex/infra/scripts/deploy_compagnon_100.sh --check
```

Le paquet est vérifiable par **checksum de version** (`package_sha`) : le
déploiement écrit `/opt/orchestrateur/.server_overlay_version`, et un échec de
smoke restaure automatiquement la sauvegarde précédente (rollback).

L'outil `server_overlay_package.py` expose `build`, `verify`, `apply`,
`rollback`, `status` — bibliothèque standard uniquement.

## Desktop (extrait)

Module `desktop_dispatch.py` : infère `open_app` depuis le chat, route vers le
worker Windows (`pc` `.10`, `portable` `.77` / PORTABLE-SDS, etc.).

- `notepad` reste `notepad` ; `notepad++` → `notepadpp`.
- Soft-confirm LAB pour kinds à faible risque (`open_url`, sondes…) — voir
  `FOCUS_COMPAGNON.md` § D5.

## Routeur d'intention unique (`route_turn.py`)

Une porte unique et pure (sans effet de bord ni réseau) décide la route de chaque
tour dans `core.py` (`_ask_payload`) :
`confirm | cancel | media_search | direct_action | learned_intent | dev_agent | talk`.

- Carte HITL en attente : seul un « oui » net confirme, un « non » annule, tout
  nouvel ordre annule la carte et prend sa propre route.
- Les actions maison/LAN (`direct_action`) arment toujours une carte HITL (pas
  d'exécution immédiate dans le même tour) ; les cartes ne naissent plus de la
  prose du modèle.
- `dev_agent` ne part que sur une intention code explicite ou `agent="code"` (un
  simple « bonjour » avec `agent="gladys"` reste en `talk`).

## Gladys Dev Agent & Worker distant `.143:8095`

- `gladys_dev_tools.py` : `read_file` plafonné à 150 lignes paginées, `edit_file`
  tolérant (`\r\n`, trailing spaces + suggestions de lignes en cas d'échec),
  schémas JSON compactés pour le 30B local (`.110:8085`).
- `gladys_agent_loop.py` : `LBG_GLADYS_TURN_TIMEOUT_S` (défaut `300s`),
  validation obligatoire (`pytest` / `ruff` / `git diff`) après toute édition de
  code, remontée d'erreur explicite (`ok: False`).
- `gladys_dev_worker.py` : micro-service FastAPI sur `.143:8095`
  (`systemd --user lbg-gladys-dev-worker.service`) exécutant les outils dev sur
  le vrai checkout `/home/lbg/projects/LBG_Studios`.
  - Variables côté `.100` (`/opt/orchestrateur/.env`) :
    - `LBG_GLADYS_DEV_WORKER_URL=http://192.168.0.143:8095`
    - `LBG_GLADYS_DEV_TOKEN=<secret>` (header `X-Gladys-Token`, HTTP 401 sinon)
  - Variables côté `.143` (`~/.config/lbg/gladys_dev_worker.env`) :
    - `LBG_WORKSPACE_ROOT=/home/lbg/projects/LBG_Studios`
    - `LBG_GLADYS_STRICT_WORKSPACE=1` (bloque tout accès hors workspace)
    - `LBG_GLADYS_DEV_TOKEN=<secret>`
  - Pare-feu UFW `.143` : port `8095/tcp` ouvert uniquement pour `192.168.0.100`.
