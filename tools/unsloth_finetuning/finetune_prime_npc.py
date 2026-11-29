#!/usr/bin/env python3
"""finetune_prime_npc.py — Entraînement QLoRA ultra-rapide PNJ Scrapaltai via Unsloth.

Exécutable sur :
- Google Colab (GPU T4 gratuit, ~10 à 15 minutes)
- Machine locale GPU (ex: RTX 3060 12 Go sur .10)

Workflow :
1. Charge le modèle de base léger (Qwen2.5-1.5B-Instruct ou Llama-3.2-1B-Instruct) en 4-bit.
2. Applique les adaptateurs LoRA optimisés Unsloth.
3. Entraîne le modèle sur le dataset de 602 dialogues immersifs de Scrapaltai.
4. Exporte automatiquement le résultat en format GGUF quantifié (Q4_K_M) prêt pour Ollama (.111).
"""

import os
import argparse
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description="Fine-Tuning PNJ Scrapaltai avec Unsloth")
    parser.add_argument("--model", type=str, default="unsloth/Qwen2.5-1.5B-Instruct", help="Modèle de base Unsloth")
    parser.add_argument("--dataset", type=str, default="dataset/prime_npcs_full_sft.jsonl", help="Chemin du dataset JSONL")
    parser.add_argument("--epochs", type=int, default=3, help="Nombre d'époques d'entraînement")
    parser.add_argument("--max_seq_length", type=int, default=1024, help="Longueur maximale de contexte")
    parser.add_argument("--output_dir", type=str, default="./output_model", help="Dossier de sauvegarde")
    parser.add_argument("--export_gguf", action="store_true", default=True, help="Exporter en GGUF quantifié pour Ollama")
    args = parser.parse_args()

    print(f"[*] Démarrage du Fine-Tuning PNJ avec Unsloth...")
    print(f"    - Modèle source : {args.model}")
    print(f"    - Dataset : {args.dataset}")
    print(f"    - Époques : {args.epochs}")

    try:
        from unsloth import FastLanguageModel
        import torch
        from datasets import load_dataset
        from trl import SFTTrainer
        from transformers import TrainingArguments
    except ImportError:
        print("\n[!] Dépendances Unsloth manquantes. Installez-les via :")
        print("    pip install \"unsloth[colab-new] @ git+https://github.com/unslothai/unsloth.git\"")
        print("    pip install --no-deps xformers trl peft accelerate bitsandbytes\n")
        return

    # 1. Chargement du modèle avec FastLanguageModel
    print("[1/4] Chargement du modèle de base en 4-bit...")
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=args.model,
        max_seq_length=args.max_seq_length,
        dtype=None, # Auto-détection (Float16 ou Bfloat16)
        load_in_4bit=True,
    )

    # 2. Ajout des adaptateurs LoRA
    print("[2/4] Configuration des adaptateurs LoRA (rank=16)...")
    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        lora_alpha=16,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        random_state=3407,
    )

    # 3. Préparation des données
    print("[3/4] Formatage du dataset au format Chat...")
    dataset_path = Path(__file__).resolve().parent / args.dataset
    raw_dataset = load_dataset("json", data_files=str(dataset_path), split="train")

    def format_prompts(batch):
        texts = []
        for conv in batch["conversations"]:
            # Format standard chat templating
            text = tokenizer.apply_chat_template(conv, tokenize=False, add_generation_prompt=False)
            texts.append(text)
        return {"text": texts}

    formatted_dataset = raw_dataset.map(format_prompts, batched=True)

    # 4. Entraînement
    print(f"[4/4] Lancement du SFTTrainer sur {len(formatted_dataset)} exemples...")
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=formatted_dataset,
        dataset_text_field="text",
        max_seq_length=args.max_seq_length,
        dataset_num_proc=2,
        packing=False,
        args=TrainingArguments(
            per_device_train_batch_size=2,
            gradient_accumulation_steps=4,
            warmup_steps=5,
            num_train_epochs=args.epochs,
            learning_rate=2e-4,
            fp16=not torch.cuda.is_bf16_supported(),
            bf16=torch.cuda.is_bf16_supported(),
            logging_steps=10,
            optim="adamw_8bit",
            weight_decay=0.01,
            lr_scheduler_type="linear",
            seed=3407,
            output_dir=args.output_dir,
            save_strategy="no",
        ),
    )

    trainer_stats = trainer.train()
    print(f"\n[+] Entraînement terminé avec succès ! Perte finale (loss) : {trainer_stats.training_loss:.4f}")

    # 5. Export GGUF pour Ollama
    if args.export_gguf:
        gguf_dir = Path(args.output_dir) / "gguf"
        print(f"\n[*] Export du modèle au format GGUF Q4_K_M dans {gguf_dir}...")
        model.save_pretrained_gguf(
            str(gguf_dir),
            tokenizer,
            quantization_method="q4_k_m"
        )
        print(f"[+] Export GGUF terminé ! Fichier disponible : {gguf_dir}/prime-npc-q4_k_m.gguf")

        # Génération du Modelfile Ollama
        modelfile_path = gguf_dir / "Modelfile"
        with open(modelfile_path, "w", encoding="utf-8") as f:
            f.write("""FROM ./prime-npc-q4_k_m.gguf

PARAMETER temperature 0.7
PARAMETER top_p 0.9
PARAMETER stop "<|im_end|>"
PARAMETER stop "<|endoftext|>"

SYSTEM \"\"\"Tu es un citoyen résident de Scrapaltai dans l'univers MMO de Lost Heaven. Tes répliques sont concises, directes et ancrées dans le monde.\"\"\"
""")
        print(f"[+] Modelfile généré : {modelfile_path}")
        print("\n>>> Pour déployer sur Ollama .111 : <<<")
        print(f"    1. Transférez le dossier {gguf_dir} sur la machine .111")
        print("    2. Exécutez : ollama create prime-npc:custom -f Modelfile")
        print("    3. Testez : ollama run prime-npc:custom \"Sers-moi à boire Jax !\"")

if __name__ == "__main__":
    main()
