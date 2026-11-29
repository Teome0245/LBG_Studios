#!/usr/bin/env python3
"""merge_and_convert.py — Fusion LoRA et conversion GGUF sur la machine Windows (.10)."""

import json
import urllib.request
import time

URL = "http://192.168.0.10:5005/execute"

def send(action, params):
    req = urllib.request.Request(
        URL,
        data=json.dumps({"action": action, "parameters": params}).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())

def main():
    print("[*] 1. Écriture du script de fusion LoRA sur Windows C:\\Agent_IA\\merge_lora.py...")
    merge_script = r'''import os, sys, time, traceback
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

LOG_FILE = r"C:\Agent_IA\merge.log"
def log(m):
    line = f"[{time.strftime('%H:%M:%S')}] {m}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")

try:
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.write("")
    log("1/4 Chargement du modele de base Qwen/Qwen2.5-1.5B-Instruct...")
    base_model = AutoModelForCausalLM.from_pretrained(
        "Qwen/Qwen2.5-1.5B-Instruct",
        torch_dtype=torch.float16,
        device_map="cpu",
        trust_remote_code=True
    )
    log("2/4 Chargement des adaptateurs LoRA...")
    peft_model = PeftModel.from_pretrained(base_model, r"C:\Agent_IA\prime_npc_lora")
    log("3/4 Fusion des poids LoRA (merge_and_unload)...")
    merged_model = peft_model.merge_and_unload()
    out_dir = r"C:\Agent_IA\prime_npc_merged"
    log(f"4/4 Sauvegarde du modèle complet dans {out_dir}...")
    merged_model.save_pretrained(out_dir, safe_serialization=True)
    tokenizer = AutoTokenizer.from_pretrained(r"C:\Agent_IA\prime_npc_lora")
    tokenizer.save_pretrained(out_dir)
    log("=== FUSION TERMINEE AVEC SUCCES ! ===")
except Exception as e:
    log("ERREUR FATALE : " + traceback.format_exc())
'''
    res = send("write_file", {"path": r"C:\Agent_IA\merge_lora.py", "content": merge_script})
    print("    Script écrit :", res.get("status"))

    print("[*] 2. Configuration du lanceur setup_task.py...")
    launcher = r'''import subprocess
py = r"C:\Users\sdesh\ComfyUI\venv\Scripts\python.exe"
script = r"C:\Agent_IA\merge_lora.py"
p = subprocess.Popen([py, script], creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
print(f"MERGE_STARTED_PID_{p.pid}")
'''
    send("write_file", {"path": r"C:\Agent_IA\setup_task.py", "content": launcher})

    print("[*] 3. Déclenchement de la fusion LoRA...")
    trigger = send("run_setup_task", {})
    print("    Déclenché :", trigger)

    print("[*] 4. Surveillance de la fusion (CPU float16 ~30-45s)...")
    for _ in range(15):
        time.sleep(5)
        log_res = send("read_file", {"path": r"C:\Agent_IA\merge.log"})
        content = log_res.get("result", {}).get("content", "")
        if "=== FUSION TERMINEE AVEC SUCCES ! ===" in content:
            print("\n[+] " + content.strip())
            break
        elif "ERREUR FATALE" in content:
            print("\n[-] " + content.strip())
            break
        else:
            lines = [l for l in content.splitlines() if l.strip()]
            if lines:
                print("   >", lines[-1])

if __name__ == "__main__":
    main()
