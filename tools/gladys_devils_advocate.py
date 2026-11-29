#!/usr/bin/env python3
"""Gladys Devil's Advocate — Swarm Sceptique & Gatekeeper de Sécurité (0€ HITL).

Inspiré du pattern de la 'Salle de marché multi-agents avec Sceptique' :
Agit comme agent contradicteur systématique pour auditer et contester
chaque décision critique de l'organisme Gladys (infrastructure, code, MMO)
avant toute application définitive.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.gladys_code_ast import ASTAnalyzer


class DevilsAdvocate:
    """Agent contradicteur dédié à la robustesse de l'organisme Gladys."""

    CRITICAL_PATHS = [
        "packages/cortex/backend/config.py",
        "packages/cortex/backend/main.py",
        "packages/prime-hub/",
        "packages/cortex/infra/",
        "docs/OBJECTIVES.md",
    ]

    HARD_MUTATION_TRIGGERS = [
        "combat",
        "economy",
        "craft",
        "quest",
        "reputation",
        "database_drop",
        "delete",
        "rm -rf",
    ]

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.ast_analyzer = ASTAnalyzer(repo_root)

    def challenge(
        self,
        proposal_title: str,
        description: str,
        affected_files: list[str] | None = None,
    ) -> dict[str, Any]:
        """Analyse critique et recherche de failles d'une proposition."""
        risks = []
        requires_hitl = False
        verdict = "APPROUVE"

        # 1. Vérification des mutations dures interdites sans arbitrage
        combined_text = f"{proposal_title} {description}".lower()
        for trigger in self.HARD_MUTATION_TRIGGERS:
            if trigger in combined_text:
                risks.append(
                    f"Règle Canon LBG : Détection du mot-clé sensible '{trigger}'. "
                    f"Les mutations dures (combat/économie/craft/quêtes) sont interdites au LLM libre."
                )
                requires_hitl = True

        # 2. Vérification des chemins critiques
        touched_critical = []
        if affected_files:
            for f in affected_files:
                for crit in self.CRITICAL_PATHS:
                    if crit in f:
                        touched_critical.append(f)
                        break

        if touched_critical:
            risks.append(
                f"Impact sur des composants cœur de l'infrastructure ({len(touched_critical)} fichiers critiques) : "
                + ", ".join(touched_critical[:3])
            )
            requires_hitl = True

        # 3. Calcul du Blast Radius AST si des fichiers sont fournis
        blast_info = {}
        if affected_files:
            self.ast_analyzer.scan()
            for f in affected_files:
                br = self.ast_analyzer.blast_radius(f)
                if br["impact_count"] > 5:
                    risks.append(
                        f"Blast Radius élevé pour '{f}' : {br['impact_count']} modules dépendants risquent une régression."
                    )
                    requires_hitl = True
                blast_info[f] = br["impact_count"]

        # 4. Arbitrage du verdict
        if len(risks) >= 3 or ("rm -rf" in combined_text or "database_drop" in combined_text):
            verdict = "REJETE_DANGER"
        elif requires_hitl:
            verdict = "VALIDATION_HUMAINE_REQUISE"
        else:
            verdict = "APPROUVE_BAS_RISQUE"

        # 5. Questions d'objection du Sceptique
        counter_questions = [
            "Existe-t-il un moyen d'atteindre ce résultat sans modifier le code coeur ?",
            "Tous les tests de non-régression (154 tests pytest + CI Godot) ont-ils été joués ?",
            "Quel est le plan de rollback instantané si le service ou le MMO crash en prod ?",
        ]

        return {
            "proposal": proposal_title,
            "verdict": verdict,
            "requires_human_validation": requires_hitl,
            "risks_identified": risks,
            "blast_radius_summary": blast_info,
            "counter_questions": counter_questions,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys Devil's Advocate Sceptique")
    parser.add_argument("title", help="Titre de la proposition à challenger")
    parser.add_argument("--desc", default="", help="Description détaillée")
    parser.add_argument("--files", nargs="*", default=[], help="Fichiers touchés")
    parser.add_argument("--json", action="store_true", help="Sortie brute JSON")
    args = parser.parse_args()

    da = DevilsAdvocate(REPO_ROOT)
    critique = da.challenge(args.title, args.desc, args.files)

    if args.json:
        print(json.dumps(critique, indent=2, ensure_ascii=False))
    else:
        print(f"=== [Gladys Contradicteur] Audit Critique de la Proposition ===")
        print(f"Titre   : {critique['proposal']}")
        print(f"Verdict : {critique['verdict']}")
        print(f"Arbitrage HITL nécessaire : {'OUI ⚠️' if critique['requires_human_validation'] else 'NON ✅'}")
        if critique["risks_identified"]:
            print("\nFailles et Risques Identifiés :")
            for r in critique["risks_identified"]:
                print(f"  ❌ {r}")
        print("\nQuestions Critiques du Contradicteur :")
        for q in critique["counter_questions"]:
            print(f"  🤔 {q}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
