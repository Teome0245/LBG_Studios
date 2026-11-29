#!/usr/bin/env python3
"""upload_and_train.py — Envoi du script d'entraînement et lancement sur RTX 3060 (.10)."""

import json
import urllib.request
from pathlib import Path

TRAIN_SCRIPT = r'''# train_prime_npc_win.py — Fine-Tuning QLoRA PNJ Scrapaltai sur RTX 3060 (Windows)
import os, sys, time, json
import torch
from pathlib import Path
from datasets import load_dataset
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    TrainingArguments
)
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from trl import SFTTrainer, SFTConfig

LOG_FILE = r"C:\Agent_IA\training.log"
OUTPUT_DIR = r"C:\Agent_IA\prime_npc_lora"
DATASET_FILE = r"C:\Agent_IA\prime_npcs_full_sft.jsonl"
MODEL_ID = "Qwen/Qwen2.5-1.5B-Instruct"

def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def main():
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.write("")
    log("=== DEBUT ENTRAINEMENT PNJ SCRAPALTAI (RTX 3060) ===")
    log(f"PyTorch {torch.__version__} | CUDA: {torch.cuda.is_available()} | GPU: {torch.cuda.get_device_name(0)}")
    log(f"Modèle source : {MODEL_ID}")
    log(f"Dataset : {DATASET_FILE}")

    # 1. Configuration BitsAndBytes 4-Bit
    log("1/5 Configuration de la quantification 4-bit...")
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )

    # 2. Chargement du Tokenizer et du Modèle
    log("2/5 Téléchargement / Chargement du modèle de base...")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID,
        quantization_config=bnb_config,
        device_map="auto",
        trust_remote_code=True,
    )
    model = prepare_model_for_kbit_training(model)

    # 3. Configuration LoRA
    log("3/5 Injection des adaptateurs LoRA (rank=16)...")
    peft_config = LoraConfig(
        r=16,
        lora_alpha=16,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, peft_config)
    model.print_trainable_parameters()

    # 4. Chargement et formatage du dataset
    log("4/5 Préparation du dataset de 602 dialogues...")
    dataset = load_dataset("json", data_files=DATASET_FILE, split="train")

    def format_chat(example):
        text = tokenizer.apply_chat_template(example["conversations"], tokenize=False, add_generation_prompt=False)
        return {"text": text}

    formatted_dataset = dataset.map(format_chat)
    log(f"Dataset prêt : {len(formatted_dataset)} exemples.")

    # 5. Entraînement
    log("5/5 Démarrage du SFTTrainer (3 époques)...")
    training_args = SFTConfig(
        output_dir=OUTPUT_DIR,
        per_device_train_batch_size=2,
        gradient_accumulation_steps=4,
        warmup_steps=10,
        num_train_epochs=3,
        learning_rate=2e-4,
        fp16=False,
        bf16=True,
        logging_steps=10,
        optim="paged_adamw_8bit",
        save_strategy="epoch",
        report_to="none",
        dataset_text_field="text",
        max_length=512,
    )

    trainer = SFTTrainer(
        model=model,
        train_dataset=formatted_dataset,
        args=training_args,
        processing_class=tokenizer,
    )

    start_time = time.time()
    trainer.train()
    duration = time.time() - start_time

    log(f"=== ENTRAINEMENT TERMINE AVEC SUCCES EN {duration/60:.2f} MINUTES ! ===")
    log("Sauvegarde des adaptateurs LoRA...")
    model.save_pretrained(OUTPUT_DIR)
    tokenizer.save_pretrained(OUTPUT_DIR)
    log(f"Modèle sauvegardé dans {OUTPUT_DIR}")

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        import traceback
        err = traceback.format_exc()
        log(f"ERREUR FATALE : {e}\n{err}")
'''

# 1. Écrire le script d'entraînement sur Windows C:\Agent_IA\train_prime_npc_win.py
req = urllib.request.Request(
    "http://192.168.0.10:5005/execute",
    data=json.dumps({
        "action": "write_file",
        "parameters": {
            "path": r"C:\Agent_IA\train_prime_npc_win.py",
            "content": TRAIN_SCRIPT
        }
    }).encode("utf-8"),
    headers={"Content-Type": "application/json"}
)
resp = urllib.request.urlopen(req, timeout=10)
print("1. Script d'entraînement écrit sur C:\\Agent_IA :", resp.read().decode())

# 2. Configurer C:\Agent_IA\setup_task.py pour lancer l'entraînement en arrière-plan via pythonw / subprocess détaché
LAUNCHER_SCRIPT = r'''import subprocess
py = r"C:\Users\sdesh\ComfyUI\venv\Scripts\python.exe"
script = r"C:\Agent_IA\train_prime_npc_win.py"
# Lancement détaché en arrière-plan pour ne pas bloquer l'agent HTTP
p = subprocess.Popen([py, script], creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
print(f"PROCESS_STARTED_PID_{p.pid}")
'''

req2 = urllib.request.Request(
    "http://192.168.0.10:5005/execute",
    data=json.dumps({
        "action": "write_file",
        "parameters": {
            "path": r"C:\Agent_IA\setup_task.py",
            "content": LAUNCHER_SCRIPT
        }
    }).encode("utf-8"),
    headers={"Content-Type": "application/json"}
)
resp2 = urllib.request.urlopen(req2, timeout=10)
print("2. Lanceur détaché configuré sur C:\\Agent_IA :", resp2.read().decode())

# 3. Déclencher le lancement du processus d'entraînement
req3 = urllib.request.Request(
    "http://192.168.0.10:5005/execute",
    data=json.dumps({
        "action": "run_setup_task",
        "parameters": {}
    }).encode("utf-8"),
    headers={"Content-Type": "application/json"}
)
resp3 = urllib.request.urlopen(req3, timeout=15)
print("3. Déclenchement du processus :", resp3.read().decode())
