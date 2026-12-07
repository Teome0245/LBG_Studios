---
name: gladys-devils-advocate
description: Agent Contradicteur et Sceptique systématique pour Gladys. Évalue les risques, failles, régressions AST et mutations interdites avant toute action critique.
inputs:
  title: (str) Titre de la proposition ou du commit
  desc: (str, optionnel) Description détaillée
  files: (list[str], optionnel) Fichiers cibles
commands:
  run: tools/gladys_devils_advocate.py
---

# Skill Gladys : Agent Contradicteur / Devil's Advocate (0€ HITL)

## Rôle et Contexte
Inspiré du pattern de la salle de marché multi-agents avec sceptique dédié, ce skill introduit un rôle **Devil's Advocate** systématique dans l'organisme Gladys.
Il veille à ce qu'aucune modification du code coeur, aucune mutation libre d'économie/combat MMO et aucune régression d'infrastructure ne passe sans audit critique.

## Critères d'Audit
1. **Règles Canons LBG** : Détection des mutations dures (combat, économie, craft, quêtes).
2. **Chemins Critiques** : Alertes si `config.py`, `main.py`, `prime-hub/` ou `infra/` sont touchés.
3. **Blast Radius AST** : Évaluation du nombre de modules tiers susceptibles de casser.
4. **Questions d'Objection** : Proposition d'alternatives et plans de rollback.

## Utilisation CLI
```bash
python3 tools/gladys_devils_advocate.py "Refactorisation du service de réputation" \
  --desc "Modification des triggers de réputation joueur" \
  --files "packages/cortex/backend/api/v1/routes/pilot/reputation.py"
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_devils_advocate.py "Test audit" --desc "Smoke DoD"`
- Critères de fin observables : verdict structuré retourné (`GO` / `WARN` / `NO-GO`) listant les risques AST, chemins critiques et mutations MMO interdites éventuelles.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `tools/gladys_devils_advocate.py` (jamais le prompt système global).
