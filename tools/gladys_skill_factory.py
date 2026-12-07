#!/usr/bin/env python3
"""
gladys_skill_factory.py — Usine à Skills Locale 0 € pour Gladys (LBG Studios).
Transforme une documentation/consigne en Skill standardisée LBG (`SKILL.md` + `run.sh`)
incluant une section obligatoire `Preuve & Critères de Validation (DoD)`, et permet
d'auditer la conformité des skills existantes via `--audit`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "packages" / "cortex" / "skills"
LLM_API_URL = os.environ.get("LBG_SKILL_LLM_URL", "http://192.168.0.110:8085/v1").rstrip("/")
LLM_MODEL = os.environ.get("LBG_SKILL_MODEL", "huihui_ai/qwen3-coder-abliterated:30b")

META_PROMPT = """Tu es l'architecte en chef des Skills de Gladys pour le studio LBG Studios (Monorepo LBG).
Ton rôle est de créer une Skill standardisée et opérationnelle à partir de la documentation ou consigne fournie.

Une Skill chez LBG Studios se compose d'un fichier `SKILL.md` avec un frontmatter YAML strict, suivi des consignes :

```yaml
---
name: {skill_name}
description: Courte description claire du rôle de la skill (en français).
inputs:
  param1: (type) description
commands:
  run: chemin vers le script d'exécution ou commande CLI
---
```

Suivi de sections Markdown précises :
# Skill Gladys : {Nom Lisible}
## Rôle et Contexte
## Prérequis & Dépendances
## Procédure d'Exécution étape par étape
## Commandes CLI / Intégration Gladys
## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `...`
- Critères de fin observables : `...`
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` (jamais le prompt système global).

RÈGLES IMPÉRATIVES :
- Tout doit respecter les canons LBG (0€, local .110:8085 / .111 / .10, Python/Godot, pas de mutation libre sur combat/éco).
- Sois concis, pragmatique, sans blabla.
- Réponds UNIQUEMENT avec le contenu du fichier SKILL.md complet (commençant par --- et finissant par la dernière ligne Markdown).
"""


def slugify(text: str) -> str:
    slug = text.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    return re.sub(r"[\s_-]+", "-", slug).strip("-")


def generate_skill(name: str, source_text: str) -> str:
    slug = slugify(name)
    meta = META_PROMPT.replace("{skill_name}", slug)
    prompt = f"{meta}\n\nDOCUMENTATION / SOURCE À TRANSFORMER EN SKILL :\n{source_text}"

    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": "Tu es un générateur expert de spécifications de skills IA en Markdown."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 2048,
    }

    try:
        req = urllib.request.Request(
            f"{LLM_API_URL}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        content = str((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
        if content.startswith("```yaml") or content.startswith("```markdown"):
            lines = content.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            content = "\n".join(lines).strip()
        if content:
            return content
    except Exception as e:
        print(f"⚠️ Erreur d'appel LLM ({LLM_API_URL}) : {e}", file=sys.stderr)
        print("Génération du gabarit canonique par défaut en mode fallback offline...")

    return f"""---
name: {slug}
description: Skill automatique {name} générée par l'Usine à Skills Gladys.
inputs:
  target: (string) Cible ou argument principal
commands:
  run: bash packages/cortex/skills/{slug}/run.sh
---

# Skill Gladys : {name}

## Rôle et Contexte
Skill générée à partir des spécifications sources.

## Procédure d'Exécution
1. Analyse de la cible
2. Exécution de la commande
3. Contrôle de validité

## Commandes CLI
```bash
bash packages/cortex/skills/{slug}/run.sh "$@"
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `bash packages/cortex/skills/{slug}/run.sh --help`
- Critères de fin observables : code retour `0` et sortie JSON/fichier attendu non vide.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` (jamais le prompt système global).
"""


def audit_skills_directory(skills_dir: Path = SKILLS_DIR) -> dict[str, Any]:
    """Audite les skills Gladys (frontmatter YAML, commandes CLI et section Preuve/DoD)."""
    if not skills_dir.is_dir():
        return {"ok": False, "error": f"Dossier introuvable : {skills_dir}"}

    details: list[dict[str, Any]] = []
    missing_dod: list[str] = []
    compliant = 0

    for sub in sorted(skills_dir.iterdir()):
        if not sub.is_dir():
            continue
        if sub.name == "learned" or sub.name.startswith("academic-"):
            continue
        skill_md = sub / "SKILL.md"
        if not skill_md.is_file():
            continue
        text = skill_md.read_text(encoding="utf-8", errors="replace")
        has_frontmatter = text.lstrip().startswith("---") and bool(re.search(r"(?m)^name:\s*\S+", text)) and bool(
            re.search(r"(?m)^description:\s*\S+", text)
        )
        has_commands = bool(re.search(r"(?im)^commands:|```bash|python3\s+|bash\s+", text))
        has_dod = bool(re.search(r"(?im)^##\s+.*(?:preuve|validation|dod)\b", text))
        is_ok = has_frontmatter and has_commands and has_dod
        if is_ok:
            compliant += 1
        if not has_dod:
            missing_dod.append(sub.name)
        details.append(
            {
                "skill": sub.name,
                "ok": is_ok,
                "frontmatter": has_frontmatter,
                "commands": has_commands,
                "dod": has_dod,
            }
        )

    total = len(details)
    return {
        "ok": len(missing_dod) == 0 and compliant == total,
        "skills_dir": str(skills_dir),
        "total": total,
        "compliant": compliant,
        "missing_dod": missing_dod,
        "details": details,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Usine à Skills Locale pour Gladys")
    parser.add_argument("name", nargs="?", help="Nom de la skill (ex: blender-mcp-props)")
    parser.add_argument("--source", "-s", help="Fichier source (doc, script, markdown) ou texte")
    parser.add_argument("--force", "-f", action="store_true", help="Écraser si la skill existe déjà")
    parser.add_argument("--audit", action="store_true", help="Audite la conformité DoD des skills Gladys")
    args = parser.parse_args()

    if args.audit:
        report = audit_skills_directory()
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report.get("ok") else 1

    if not args.name or not args.source:
        parser.error("name et --source sont requis hors mode --audit")

    slug = slugify(args.name)
    target_dir = SKILLS_DIR / slug
    if target_dir.exists() and not args.force:
        print(f"❌ La skill {slug} existe déjà dans {target_dir}. Utilise --force pour écraser.")
        return 1

    source_path = Path(args.source)
    source_text = source_path.read_text(encoding="utf-8") if source_path.is_file() else args.source

    print(f"🏭 [Usine à Skills] Génération de la skill '{slug}'...")
    skill_content = generate_skill(args.name, source_text)

    target_dir.mkdir(parents=True, exist_ok=True)
    skill_md = target_dir / "SKILL.md"
    skill_md.write_text(skill_content, encoding="utf-8")

    run_sh = target_dir / "run.sh"
    if not run_sh.exists():
        run_sh.write_text(
            f"""#!/usr/bin/env bash
# Script d'exécution automatique pour la skill {slug}
set -euo pipefail
echo "=== Exécution Skill Gladys: {slug} ==="
""",
            encoding="utf-8",
        )
        run_sh.chmod(0o755)

    print(f"✅ Skill '{slug}' générée avec succès dans {target_dir} !")
    print(f"📄 Spécification : {skill_md}")
    print(f"🚀 Runner CLI : {run_sh}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
