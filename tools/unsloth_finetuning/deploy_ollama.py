#!/usr/bin/env python3
"""deploy_ollama.py — Création et test du modèle Ollama prime-npc:custom."""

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
    print("[*] 1. Écriture du Modelfile...")
    modelfile_content = """FROM C:\\Agent_IA\\prime-npc-q8_0.gguf

PARAMETER temperature 0.7
PARAMETER top_p 0.9
PARAMETER stop "<|im_end|>"
PARAMETER stop "<|endoftext|>"

SYSTEM \"\"\"Tu es un citoyen résident de Scrapaltai dans l'univers MMO de Lost Heaven. Tes répliques sont concises, directes et ancrées dans le monde.\"\"\"
"""
    send("write_file", {"path": r"C:\Agent_IA\Modelfile", "content": modelfile_content})

    print("[*] 2. Script de création Ollama...")
    worker = r'''import subprocess, sys

ollama = r"C:\Users\sdesh\AppData\Local\Programs\Ollama\ollama.exe"
log_path = r"C:\Agent_IA\ollama_action.log"

with open(log_path, "w", encoding="utf-8") as f:
    f.write("Demarrage...\n")

try:
    # 1. Vérifier si Ollama répond, sinon démarrer 'ollama serve'
    import urllib.request
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("Ollama daemon actif sur 127.0.0.1:11434\n")
    except Exception:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("Demarrage de ollama serve en arriere-plan...\n")
        subprocess.Popen([ollama, "serve"], creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
        import time
        time.sleep(3)

    # 2. Exécuter ollama create
    res = subprocess.run([ollama, "create", "prime-npc:custom", "-f", r"C:\Agent_IA\Modelfile"], capture_output=True, text=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"CREATE EXIT {res.returncode}\nOUT: {res.stdout}\nERR: {res.stderr}\n")

    # 3. Tester une inférence de dialogue
    test_res = subprocess.run([ollama, "run", "prime-npc:custom", "Sers-moi à boire Jax !"], capture_output=True, text=True, encoding="utf-8")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"TEST INFERENCE:\n{test_res.stdout}\n")

except Exception as e:
    import traceback
    with open(log_path, "a", encoding="utf-8") as f:
        f.write("EXCEPTION: " + traceback.format_exc() + "\n")
'''
    send("write_file", {"path": r"C:\Agent_IA\ollama_worker.py", "content": worker})

    print("[*] 3. Configuration de setup_task.py...")
    launcher = r'''import subprocess
py = r"C:\Users\sdesh\ComfyUI\venv\Scripts\python.exe"
p = subprocess.Popen([py, r"C:\Agent_IA\ollama_worker.py"], creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
print(f"WORKER_STARTED_{p.pid}")
'''
    send("write_file", {"path": r"C:\Agent_IA\setup_task.py", "content": launcher})

    print("[*] 4. Lancement de la création...")
    res = send("run_setup_task", {})
    print("    Lancement :", res)

    print("[*] 5. Surveillance du résultat...")
    for _ in range(12):
        time.sleep(3)
        log = send("read_file", {"path": r"C:\Agent_IA\ollama_action.log"}).get("result", {}).get("content", "")
        if "TEST INFERENCE:" in log:
            print("\n" + log.strip())
            break
        else:
            lines = [l for l in log.splitlines() if l.strip()]
            if lines:
                print("   >", lines[-1])

if __name__ == "__main__":
    main()
