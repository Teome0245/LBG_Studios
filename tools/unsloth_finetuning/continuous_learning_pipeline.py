#!/usr/bin/env python3
"""continuous_learning_pipeline.py — Pipeline d'apprentissage continu des PNJ de Scrapaltai.

1. Récolte (Harvesting) :
   - Interroge le Hub (.246) pour extraire les événements de vie récents (décès, héritages, réincarnations)
   - Extrait les mémoires génératives, réflexions et rumeurs de caravanes.
2. Synthèse & Formattage :
   - Génère des dialogues au format ChatML / ShareGPT ancrés dans la diégèse de Scrapaltai.
3. Déduplication & Mise à jour :
   - Enrichit `tools/unsloth_finetuning/dataset/prime_npcs_full_sft.jsonl`.
4. Optionnel (--train) :
   - Déclenche automatiquement le ré-entraînement sur la RTX 3060 via Gladys et redéploie le modèle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATASET_PATH = REPO_ROOT / "tools" / "unsloth_finetuning" / "dataset" / "prime_npcs_full_sft.jsonl"
HUB_HOST = "192.168.0.246"
HUB_SQLITE_PATH = "/opt/lbg-prime-hub/data/prime_hub.sqlite3"


def compute_dialogue_hash(conv: list[dict[str, str]]) -> str:
    serialized = json.dumps(conv, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def load_existing_dataset() -> tuple[list[dict], set[str]]:
    dataset: list[dict] = []
    seen_hashes: set[str] = set()

    if not DATASET_PATH.exists():
        return dataset, seen_hashes

    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            dataset.append(item)
            h = compute_dialogue_hash(item.get("conversations", []))
            seen_hashes.add(h)

    return dataset, seen_hashes


def fetch_live_events_from_hub() -> dict[str, list]:
    """Récupère les événements récents depuis la base SQLite du Hub .246."""
    results = {"lifecycle": [], "memories": []}

    # 1. Vérifier si on peut interroger sqlite3 sur .246 via SSH
    try:
        sql_lifecycle = "SELECT npc_id, lineage_id, generation, stage, birth_game_day, death_game_day, cause_of_death, heir_npc_id, ghost_core_id FROM npc_lifecycle WHERE stage = 'deceased' OR generation > 1;"
        cmd = ["ssh", f"lbg@{HUB_HOST}", f"sqlite3 -json {HUB_SQLITE_PATH} \"{sql_lifecycle}\" 2>/dev/null || echo '[]'"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if proc.returncode == 0 and proc.stdout.strip():
            raw = proc.stdout.strip()
            if raw.startswith("["):
                results["lifecycle"] = json.loads(raw)

        sql_memories = "SELECT npc_id, event_type, content, importance, tags FROM npc_memories WHERE importance >= 6 ORDER BY id DESC LIMIT 50;"
        cmd_mem = ["ssh", f"lbg@{HUB_HOST}", f"sqlite3 -json {HUB_SQLITE_PATH} \"{sql_memories}\" 2>/dev/null || echo '[]'"]
        proc_mem = subprocess.run(cmd_mem, capture_output=True, text=True, timeout=10)
        if proc_mem.returncode == 0 and proc_mem.stdout.strip():
            raw_mem = proc_mem.stdout.strip()
            if raw_mem.startswith("["):
                results["memories"] = json.loads(raw_mem)

    except Exception as e:
        print(f"[-] Avertissement récolte SSH .246 ({e}). Repli sur catalogue local.")

    return results


def synthesize_dialogues_from_events(events: dict[str, list], seen_hashes: set[str]) -> list[dict]:
    """Transforme les événements de vie et mémoires en dialogues d'apprentissage PNJ."""
    new_dialogues: list[dict] = []

    sys_prompt = "Tu es un citoyen résident de Scrapaltai dans l'univers MMO de Lost Heaven. Tes répliques sont concises, directes et ancrées dans le monde."

    # A. Dialogues issus des décès, héritages et réincarnations
    for lc in events.get("lifecycle", []):
        npc_id = lc.get("npc_id", "pnj")
        cause = lc.get("cause_of_death", "les aléas du désert")
        day = lc.get("death_game_day", 1)
        heir = lc.get("heir_npc_id", "")
        gen = lc.get("generation", 1)

        # Dialogue de mémoire de décès
        d1 = [
            {"from": "system", "value": sys_prompt},
            {"from": "human", "value": f"Dis-moi, qu'est-il arrivé à {npc_id} ? On ne le voit plus au quartier."},
            {"from": "gpt", "value": f"{npc_id} a péri au Jour {day}. Cause fatale : {cause}. Le désert ne pardonne aucun faux pas sous les soleils jumeaux."}
        ]
        h1 = compute_dialogue_hash(d1)
        if h1 not in seen_hashes:
            seen_hashes.add(h1)
            new_dialogues.append({"conversations": d1})

        # Dialogue d'héritage de dynastie
        if heir:
            d2 = [
                {"from": "system", "value": sys_prompt},
                {"from": "human", "value": f"Qui a repris la suite des activités de {npc_id} ?"},
                {"from": "gpt", "value": f"C'est {heir} qui a hérité des ateliers et des blueprints. La lignée de génération {gen} maintient les vaporateurs en marche."}
            ]
            h2 = compute_dialogue_hash(d2)
            if h2 not in seen_hashes:
                seen_hashes.add(h2)
                new_dialogues.append({"conversations": d2})

    # B. Dialogues issus des réflexions de haute importance
    for mem in events.get("memories", []):
        npc_id = mem.get("npc_id", "pnj")
        content = mem.get("content", "")
        ev_type = mem.get("event_type", "reflection")

        if not content or len(content) < 10:
            continue

        d3 = [
            {"from": "system", "value": sys_prompt},
            {"from": "human", "value": f"{npc_id}, quelles sont les dernières observations marquantes que tu as consignées ?"},
            {"from": "gpt", "value": f"J'ai noté ceci : {content}. À Scrapaltai, celui qui n'écoute pas les échos finit enseveli sous les dunes."}
        ]
        h3 = compute_dialogue_hash(d3)
        if h3 not in seen_hashes:
            seen_hashes.add(h3)
            new_dialogues.append({"conversations": d3})

    return new_dialogues


def update_dataset(new_dialogues: list[dict]) -> int:
    """Ajoute les nouveaux dialogues au dataset existant."""
    if not new_dialogues:
        return 0

    with open(DATASET_PATH, "a", encoding="utf-8") as f:
        for d in new_dialogues:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    return len(new_dialogues)


def run_full_pipeline(auto_retrain: bool = False):
    print("=" * 60)
    print("  Pipeline d'Apprentissage Continu PNJ (Scrapaltai MMO)")
    print("=" * 60)

    dataset, seen_hashes = load_existing_dataset()
    print(f"[*] Dataset actuel : {len(dataset)} exemples enregistrés.")

    print(f"[*] Récolte des événements récents sur le Hub MMO ({HUB_HOST})...")
    events = fetch_live_events_from_hub()
    print(f"    - Événements de cycle de vie récoltés : {len(events['lifecycle'])}")
    print(f"    - Mémoires & réflexions récoltées     : {len(events['memories'])}")

    new_dialogues = synthesize_dialogues_from_events(events, seen_hashes)
    print(f"[*] Dialogues uniques synthétisés : {len(new_dialogues)}")

    added = update_dataset(new_dialogues)
    print(f"[+] Dataset mis à jour : +{added} nouveaux exemples (Total = {len(dataset) + added}).")

    if auto_retrain and added > 0:
        print("\n[*] Lancement du ré-entraînement QLoRA sur la RTX 3060 (.10)...")
        up_script = REPO_ROOT / "tools" / "unsloth_finetuning" / "upload_and_train.py"
        subprocess.run(["python3", str(up_script)], check=True)

        print("[*] Fusion LoRA et conversion GGUF...")
        merge_script = REPO_ROOT / "tools" / "unsloth_finetuning" / "merge_and_convert.py"
        subprocess.run(["python3", str(merge_script)], check=True)

        print("[*] Déploiement du modèle actualisé sur Ollama (.110)...")
        deploy_script = REPO_ROOT / "tools" / "unsloth_finetuning" / "deploy_ollama.py"
        subprocess.run(["python3", str(deploy_script)], check=True)
        print("\n🎉 Modèle prime-npc:custom ré-entraîné et déployé avec succès !")
    else:
        print("[+] Routine d'enrichissement terminée. Prêt pour le prochain cycle.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pipeline d'apprentissage continu des PNJ")
    parser.add_argument("--retrain", action="store_true", help="Déclenche le ré-entraînement sur la RTX 3060 après récolte")
    args = parser.parse_args()

    run_full_pipeline(auto_retrain=args.retrain)
