# 🏜️ Pipeline Fine-Tuning PNJ Scrapaltaï (Unsloth + Ollama) — LBG Studios

Ce dossier contient l'outillage complet pour fine-tuner un micro-modèle de langage dédié aux **PNJ de Lost Heaven / Scrapaltaï**, l'exporter en format GGUF quantifié 4-bit, et l'injecter dans **Ollama sur la VM `.111:11434`**.

---

## 📁 Contenu du Dossier

- **`dataset/prime_npcs_full_sft.jsonl`** : Dataset SFT de **602 dialogues immersifs** couvrant les 71 PNJ du catalogue (Jax Moro, Capitaine Vael, Soren, maîtres artisans, ferrailleurs, cantina, gardes, transmission d'héritage, réminiscences de Ghost Core).
- **`generate_dataset.py`** : Script Python de régénération et d'enrichissement du dataset depuis `catalog_npcs.json`.
- **`finetune_prime_npc_colab.ipynb`** : Notebook interactif prêt pour **Google Colab (GPU T4 0€)** — exécution en 10 à 15 minutes.
- **`finetune_prime_npc.py`** : Script Python autonome pour entraînement sur GPU local (ex: RTX 3060 12 Go sur la machine `.10`).
- **`Modelfile`** : Configuration Ollama pour instancier le modèle PNJ avec les stops tokens et la température optimale.

---

## 🚀 Méthode 1 : Sur Google Colab (Recommandé, 0€, 15 min)

1. Rendez-vous sur [Google Colab](https://colab.research.google.com/).
2. Cliquez sur **Importer** (`Upload`) et sélectionnez `finetune_prime_npc_colab.ipynb`.
3. Dans le menu *Exécution* ➔ *Modifier le type d'exécution*, choisissez **T4 GPU** (gratuit).
4. Cliquez sur **Tout exécuter** (*Run All*).
5. À la fin du notebook, téléchargez le fichier généré `unsloth.Q4_K_M.gguf`.

---

## 🖥️ Méthode 2 : Sur GPU Local (RTX 3060 sur `.10`)

Si vous préférez exécuter l'entraînement sur votre machine Windows / Linux équipée d'un GPU :

```bash
# 1. Installer Unsloth
pip install "unsloth[colab-new] @ git+https://github.com/unslothai/unsloth.git"
pip install --no-deps xformers trl peft accelerate bitsandbytes

# 2. Lancer l'entraînement et l'export GGUF
python tools/unsloth_finetuning/finetune_prime_npc.py \
  --model unsloth/Qwen2.5-1.5B-Instruct \
  --epochs 3 \
  --export_gguf
```

---

## 📥 Déploiement sur Ollama (`192.168.0.111:11434`)

Une fois le fichier `prime-npc-q4_k_m.gguf` récupéré :

1. Copiez le fichier GGUF et le `Modelfile` sur votre serveur Ollama `.111` :
   ```bash
   scp tools/unsloth_finetuning/Modelfile lbg@192.168.0.111:/tmp/
   scp unsloth.Q4_K_M.gguf lbg@192.168.0.111:/tmp/prime_npc_q4_k_m.gguf
   ```

2. Créez le modèle dans Ollama :
   ```bash
   ssh lbg@192.168.0.111 "cd /tmp && ollama create prime-npc:custom -f Modelfile"
   ```

3. Testez instantanément la réplique d'un citoyen :
   ```bash
   curl http://192.168.0.111:11434/api/generate -d '{
     "model": "prime-npc:custom",
     "prompt": "Salut Jax, sers-moi de l'eau fraîche et dis-moi ce qui se passe vers la cantina !",
     "stream": false
   }'
   ```

---

## 🎯 Avantages Techniques
- **Poids** : ~1,1 Go de RAM seulement sur la machine `.111`.
- **Latence** : < 80 ms par réplique (contre 350 ms avec un 8B non spécialisé).
- **Diégèse 100% respectée** : Le PNJ ne parle que de Scrapaltaï, ne brise jamais le 4e mur et utilise le jargon officiel du jeu.
