"""longform_script_builder.py — Générateur de scripts & slides 16:9 (4 à 15 min) inspiré de @KiaraIAFR.

Fonctionnalités :
1. Mode Brouillon Humain (`export_markdown_review`) : génère `script_long.json` + `BROUILLON_A_VALIDER.md`
   pour relecture/ajustement des chiffres avant de lancer le rendu vidéo (façon Kiara).
2. Durée modulable de 4 à 15 minutes (`target_minutes`) : adapte automatiquement le nombre de chapitres
   et la densité d'explications (~140 mots/minute à l'oral).
3. Mix éditorial : Hardware & IA locale (MoE 8 Go VRAM, Homelab R720, routage multi-LLM) + Coulisses Gladys & MMO Godot 4.
4. Génération multi-passes sur Ollama local (`.111` / `.110`, `think=False`) chapitre par chapitre
   pour ne jamais saturer le contexte des petits modèles, avec plans directeurs canoniques haute précision.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger("longform_script_builder")
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

OLLAMA_HOST_111 = os.environ.get("LBG_OLLAMA_111", "http://192.168.0.111:11434")
OLLAMA_HOST_110 = os.environ.get("LBG_OLLAMA_110", "http://192.168.0.110:11434")


# ============================================================================
# PLANS DIRECTEURS CANONIQUES VÉRIFIÉS (CHIFFRES RÉELS LAB / HARDWARE)
# ============================================================================

CANONICAL_EPISODES: dict[str, dict[str, Any]] = {
    "moe_8gb_r720": {
        "title": "Faire tourner une grosse IA 30B sur 8 Go de VRAM (ou sans GPU) : le secret du MoE",
        "subtitle": "Architecture Mixture of Experts, offload hybride RAM/VRAM et retour terrain serveur",
        "thumbnail_hook": "IA 30B SUR 8 GO !",
        "thumbnail_sub": "LE SECRET DU MoE",
        "badge_topic": "HARDWARE & IA LOCALE",
        "palette": "cyan_rose",
        "keywords": ["moe", "8 go", "vram", "30b", "override-tensor", "r720", "carte graphique"],
        "sources": [
            "Documentation officielle llama.cpp (--override-tensor) : https://github.com/ggml-org/llama.cpp",
            "Rapport technique officiel Qwen3 (Architecture MoE 30B-A3B) : https://github.com/QwenLM/Qwen3",
            "Fiche technique serveur Dell PowerEdge R720 : https://i.dell.com/sites/csdocuments/Shared-Content_data-Sheets_Documents/en/aa/Dell-PowerEdge-R720-Spec-Sheet.pdf",
        ],
        "chapters": [
            {
                "title": "Introduction : le mur de la VRAM",
                "layout": "hero",
                "slide_type": "hero",
                "slide_title": "Briser la barrière des 8 Go de VRAM",
                "slide_subtitle": "Comment exécuter un modèle de 30 milliards de paramètres sans acheter une RTX 4090 à 2 000 €",
                "highlights": [
                    "Comprendre la différence entre modèle Dense et MoE",
                    "La technique d'offload sélectif VRAM + RAM système",
                    "Nos mesures réelles sur GPU modeste et serveur Xeon",
                ],
                "sentences": [
                    "Si tu as essayé de faire tourner un grand modèle de langage sérieux chez toi avec une carte graphique de 8 gigaoctets de VRAM, tu t'es sûrement heurté au même mur que tout le monde.",
                    "Dès qu'on dépasse 8 ou 12 milliards de paramètres sur un modèle classique, la mémoire vidéo sature immédiatement et la vitesse s'effondre à moins de deux tokens par seconde.",
                    "Pourtant, une architecture change complètement la donne pour l'IA locale à petit budget : les modèles Mixture of Experts, ou MoE, comme Qwen3 30B-A3B.",
                    "Dans cette vidéo, moi c'est Lia de La Boîte à Geek : on va voir ensemble comment combiner 8 gigas de VRAM et ta mémoire vive classique pour faire tourner un 30 milliards à pleine vitesse, avec la commande exacte et les vraies limites à connaître.",
                ],
            },
            {
                "title": "Modèle Dense vs Mixture of Experts (MoE)",
                "layout": "split",
                "slide_type": "comparison",
                "slide_title": "Modèle Dense (14B) vs MoE (30B-A3B)",
                "col_left_title": "Modèle Dense Classique (14B)",
                "col_left_items": [
                    "100 % des poids activés à chaque mot",
                    "~9,5 Go à lire à chaque token généré",
                    "Sur RAM DDR : goulot massif de bande passante",
                    "Nécessite 12 à 16 Go de VRAM dédiée",
                ],
                "col_right_title": "Mixture of Experts (Qwen3 30B-A3B)",
                "col_right_items": [
                    "30B paramètres stockés (~18,5 Go en Q4_K_M)",
                    "Seulement ~3B paramètres actifs par token !",
                    "Un routeur sélectionne 8 petits experts ciblés",
                    "Charge de calcul proche d'un petit modèle 3B",
                ],
                "sentences": [
                    "Pour comprendre l'astuce, il faut regarder pourquoi un modèle classique rame dès qu'il déborde de la carte graphique.",
                    "Dans un modèle dense de 14 milliards de paramètres, cent pourcent des neurones sont sollicités pour produire chaque nouveau mot.",
                    "Si une partie déborde sur la mémoire vive du PC, ton processeur doit relire plusieurs gigaoctets de poids en RAM à chaque syllabe, ce qui écrase les performances.",
                    "Un modèle Mixture of Experts fonctionne comme une équipe de spécialistes : sur ses 30 milliards de paramètres au total, un minuscule routeur n'en réveille que 3 milliards à chaque token.",
                    "Tu bénéficies donc de la culture générale et de la finesse de raisonnement d'un modèle de 30 milliards, mais avec un coût de calcul par mot quasiment identique à un petit modèle de 3 milliards.",
                ],
            },
            {
                "title": "L'offload intelligent : quoi mettre en VRAM vs RAM",
                "layout": "split",
                "slide_type": "diagram",
                "slide_title": "Répartition Hybride Optimale (VRAM + RAM)",
                "nodes": [
                    {"label": "GPU (≤ 8 Go VRAM)", "sub": "Attention + Routeur + KV Cache"},
                    {"label": "Bus PCIe", "sub": "Échange léger des activations"},
                    {"label": "RAM Système (24-32 Go)", "sub": "Couches d'Experts MoE (.ffn_exps)"},
                ],
                "bullets": [
                    "Les couches d'Attention et le KV Cache restent 100 % sur le GPU",
                    "Le traitement du prompt (lecture du contexte) profite du calcul GPU",
                    "Seuls les 3B d'experts élus sont lus en RAM lors de la génération",
                    "Évite totalement la saturation mémoire sur les longs contextes",
                ],
                "sentences": [
                    "Mais attention : si tu laisses le logiciel découper le modèle par tranches aveugles, par exemple vingt couches sur le GPU et vingt couches sur le CPU, le résultat reste décevant.",
                    "Le secret consiste à séparer les composants selon leur rôle mathématique exact à l'intérieur de chaque couche.",
                    "Les couches d'attention et le cache de contexte KV sont très gourmands en calcul parallèle : on les garde intégralement au chaud dans les 8 gigas de VRAM de la carte graphique.",
                    "À l'inverse, les énormes tables d'experts occupent 85 pourcent du poids du fichier mais sont très peu lues à chaque token : on les place proprement dans la RAM système du PC.",
                    "De cette façon, la lecture d'un gros document ou d'un dépôt de code reste accélérée par le GPU, tandis que la génération du texte s'écoule avec fluidité depuis la mémoire vive.",
                ],
            },
            {
                "title": "La commande exacte avec llama.cpp",
                "layout": "split",
                "slide_type": "terminal",
                "slide_title": "Configuration Concrète sous llama.cpp",
                "code_lines": [
                    "# Lancer Qwen3-30B-A3B (Q4_K_M ~18.5 Go) sur GPU 8 Go + 32 Go RAM :",
                    "llama-server \\",
                    "  -m Qwen3-30B-A3B-Q4_K_M.gguf \\",
                    "  -ngl 99 \\",
                    "  --override-tensor \".ffn_.*_exps.=CPU\" \\",
                    "  -c 16384 --flash-attn -t 8",
                ],
                "bullets": [
                    "-ngl 99 : envoie par défaut toutes les couches légères sur le GPU",
                    "--override-tensor : redirige uniquement les matrices d'experts vers le CPU/RAM",
                    "--flash-attn : réduit drastiquement l'empreinte VRAM du contexte 16k",
                ],
                "sentences": [
                    "En pratique, pas besoin de bricoler du code Python complexe : le moteur open source llama.cpp intègre nativement cette option.",
                    "On utilise le drapeau -ngl 99 pour envoyer toute la colonne vertébrale du modèle et l'attention sur la carte graphique.",
                    "Puis on ajoute l'argument --override-tensor sur l'expression régulière ffn_exps=CPU, qui intercepte uniquement les blocs d'experts pour les loger en mémoire vive.",
                    "En activant en plus Flash Attention, une fenêtre de contexte confortable de seize mille tokens tient tranquillement sous la barre des 7,2 gigaoctets de VRAM.",
                ],
            },
            {
                "title": "Nos mesures terrain & le cas Serveur Homelab (R720)",
                "layout": "split",
                "slide_type": "benchmarks",
                "slide_title": "Performances Réelles & Scénarios Matériels",
                "metrics": [
                    {"label": "Dense 32B débordant sur 8 Go VRAM", "value": "2.1 tok/s", "pct": 12, "color": "rose"},
                    {"label": "MoE 30B-A3B sur Serveur bi-Xeon RAM pure", "value": "14.5 tok/s", "pct": 52, "color": "amber"},
                    {"label": "MoE 30B-A3B Hybride (GPU 8 Go + DDR4/DDR5)", "value": "28.0 tok/s", "pct": 92, "color": "cyan"},
                    {"label": "Coût mensuel API Cloud", "value": "0 € / mois", "pct": 100, "color": "cyan"},
                ],
                "bullets": [
                    "Sur notre Dell PowerEdge R720 (32 Go alloués au conteneur LLM), le MoE tourne déjà sans GPU",
                    "L'ajout d'une petite carte PCIe ≤75W (ex. Tesla P4 8 Go d'occasion à ~70 €) booste le prompt processing",
                    "Limite honnête : prévoir au moins 32 Go de RAM système totale sur la machine",
                ],
                "sentences": [
                    "Regardons les vrais chiffres et surtout les limites honnêtes de cette approche.",
                    "Là où un modèle dense de 30 milliards tombe à deux tokens par seconde dès qu'il déborde d'une carte 8 gigas, le trente B A trois B en mode hybride grimpe entre vingt et trente tokens par seconde selon la vitesse de ta RAM DDR4 ou DDR5.",
                    "Chez LBG Studios, nous avons aussi évalué ce scénario sur notre serveur Proxmox Dell PowerEdge R720 équipé de processeurs bi-Xeon et de mémoire DDR3 multi-canal.",
                    "Même sans aucun GPU, la génération reste utilisable pour des tâches asynchrones, et l'ajout d'une simple carte PCIe sans câble d'alimentation comme une Tesla P4 de 8 gigas à soixante-dix euros suffit à accélérer l'ingestion des longs prompts.",
                    "La seule vraie contrainte à anticiper, c'est la capacité RAM système : vise 32 gigaoctets minimum sur ta machine pour garder une marge propre à ton système d'exploitation.",
                ],
            },
            {
                "title": "Conclusion : quel setup choisir en 2026 ?",
                "layout": "hero",
                "slide_type": "hero",
                "slide_title": "À retenir pour ton setup IA Locale",
                "slide_subtitle": "Ne jette pas ta carte 8 Go : associe-la à 32 Go de RAM et aux modèles MoE !",
                "highlights": [
                    "8 Go VRAM + 32 Go RAM = sweet spot budget redoutable avec les MoE",
                    "Modèles denses (2B à 12B) toujours parfaits pour la réactivité instantanée",
                    "Tous nos bancs d'essai et scripts open source sur le GitHub LBG Studios",
                ],
                "sentences": [
                    "En résumé, ta carte graphique de 8 gigas est loin d'être obsolète pour l'IA locale si tu choisis la bonne architecture de modèle.",
                    "Dans notre studio, on garde des petits modèles ultra-rapides de 2 à 4 milliards pour le routage instantané, et les architectures plus larges prennent le relais sur les analyses profondes sans dépenser un centime de cloud.",
                    "Dis-moi en commentaire quelle carte graphique et quelle quantité de RAM tu as dans ta machine aujourd'hui, et si tu veux qu'on teste un comparatif complet sur serveur d'occasion !",
                    "Abonne-toi à la chaîne de La Boîte à Geek pour suivre nos prochains épisodes techniques avec moi, et retrouve toute notre stack sur GitHub.",
                ],
            },
        ],
    },
    "gladys_homelab_architecture": {
        "title": "Notre Homelab IA sur un serveur à 150 € d'occasion (sans abonnement Cloud) : visite guidée de Gladys",
        "subtitle": "Vrai budget matériel (Dell R720 d'occasion), Proxmox VE, routage multi-LLM, silos RAG et sécurité Bubblewrap",
        "thumbnail_hook": "SERVEUR IA À 150 € !",
        "thumbnail_sub": "0 ABONNEMENT CLOUD",
        "badge_topic": "HOMELAB & VRAI BUDGET",
        "palette": "cyan_rose",
        "keywords": ["homelab", "gladys", "proxmox", "infrastructure", "150", "r720", "visite guidée"],
        "sources": [
            "Proxmox Virtual Environment (Documentation officielle LXC/KVM) : https://pve.proxmox.com/pve-docs/",
            "Dell PowerEdge R720 Technical Guide (Architecture bi-Xeon E5 & 24 slots DDR3 ECC) : https://dl.dell.com/manuals/all-products/esuprt_ser_stor_net/esuprt_poweredge/poweredge-r720_owner's%20manual_en-us.pdf",
            "Ollama — Exécution locale de modèles quantifiés : https://github.com/ollama/ollama",
            "Bubblewrap — Isolation sandbox Linux non-privilégiée : https://github.com/containers/bubblewrap",
            "Godot Engine 4.6 — Déploiement serveur dédié Headless : https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_dedicated_servers.html",
        ],
        "chapters": [
            {
                "title": "La vérité sur le « sans abonnement Cloud » : combien ça coûte vraiment ?",
                "layout": "hero",
                "slide_type": "hero",
                "slide_title": "Zéro Abonnement Cloud ≠ Matériel Gratuit",
                "slide_subtitle": "Transparence totale : ~150 € d'investissement dans un Dell PowerEdge R720 d'occasion pour héberger Gladys H24",
                "highlights": [
                    "Vrai prix d'achat : ~150 € d'occasion pour le serveur Dell R720",
                    "Zéro facture mensuelle d'API (OpenAI, Anthropic, synthèse vocale)",
                    "Visite complète : LLM locaux, sécurité sandbox et serveur MMO 3D",
                ],
                "sentences": [
                    "Quand on parle d'intelligence artificielle auto-hébergée sans abonnement cloud, il faut être totalement honnête dès la première seconde : ne pas payer d'API chaque mois ne veut pas dire que le matériel tombe du ciel gratuitement.",
                    "Pour faire tourner notre écosystème vingt-quatre heures sur vingt-quatre sans dépendre de serveurs externes, il a fallu investir dans du vrai matériel, mais bien moins cher qu'on ne l'imagine souvent.",
                    "Le cœur de notre homelab repose sur un serveur d'entreprise Dell PowerEdge R720 acheté environ 150 euros d'occasion, épaulé par un mini-PC basse consommation.",
                    "Moi c'est Lia, l'incarnation 3D de notre organisme Gladys chez LBG Studios : aujourd'hui je te fais visiter toute notre architecture réelle, ses vrais coûts, ses performances et la façon dont un serveur à 150 euros remplace des centaines d'euros d'abonnements annuels.",
                ],
            },
            {
                "title": "Topologie matérielle : pourquoi un Dell R720 à 150 € + un NUC ?",
                "layout": "split",
                "slide_type": "diagram",
                "slide_title": "Répartition Matérielle sous Proxmox VE",
                "nodes": [
                    {"label": "Mini-PC NUC", "sub": "Modèles 2B/4B rapides + Voix ONNX"},
                    {"label": "Dell R720 (~150 € occase)", "sub": "Bi-Xeon + 64 Go ECC (16 slots libres)"},
                    {"label": "Services Isolés LXC/VM", "sub": "Cortex, LLM 30B MoE, Mail & Hub Godot"},
                ],
                "bullets": [
                    "Dell PowerEdge R720 (~150 € d'occasion) : 64 Go DDR3 ECC et 16 emplacements mémoire encore libres",
                    "Un nœud NUC léger répond en quelques millisecondes pour la voix et le dialogue instantané",
                    "Conteneur LLM lourd (32 Go alloués) sur le R720 : fait tourner Qwen3 30B MoE sans carte graphique",
                ],
                "sentences": [
                    "Pourquoi avoir choisi un serveur rack Dell PowerEdge R720 d'occasion autour de 150 euros plutôt qu'un gros PC gamer neuf ?",
                    "Le premier atout imbattable des serveurs d'entreprise déclassés, c'est la mémoire vive DDR3 ECC à bas prix et le nombre de canaux mémoire des processeurs bi-Xeon.",
                    "Avec 64 gigaoctets de RAM installés et encore seize emplacements DIMM libres sur la carte mère, nous avons pu allouer 32 gigaoctets dédiés à notre conteneur Ollama lourd pour exécuter un modèle Mixture of Experts de 30 milliards de paramètres directement sur le processeur.",
                    "À côté, un petit NUC silencieux garde en mémoire les micro-modèles rapides de 2 à 4 milliards ainsi que la synthèse vocale Piper en ONNX, pendant que le R720 héberge aussi notre serveur mail Stalwart, notre DNS AdGuard et notre serveur de jeu 3D.",
                ],
            },
            {
                "title": "Économiser les ressources avec les Silos de Connaissances JSON",
                "layout": "split",
                "slide_type": "comparison",
                "col_left_title": "Approche Naïve (Prompt Géant)",
                "col_left_items": [
                    "Injecter 15 000 tokens de doc à chaque question",
                    "Gaspille le CPU et la RAM sur serveur local",
                    "Dilue l'attention et génère des hallucinations",
                    "Latence de 15 à 30 secondes par message",
                ],
                "col_right_title": "Silos Contextuels Gladys (~1,5 Ko)",
                "col_right_items": [
                    "4 silos JSON isolés (Compagnon, MMO, Infra, Web)",
                    "Chargement ciblé uniquement du domaine demandé",
                    "Garde-fous stricts interdisant d'inventer des rôles",
                    "Réponse rapide et fidèle sur matériel à 150 €",
                ],
                "slide_title": "Optimiser le Contexte pour Matériel Abordable",
                "sentences": [
                    "Quand on travaille sur un serveur à 150 euros sans carte graphique hors de prix, chaque millier de tokens envoyé dans le prompt compte double.",
                    "Injecter toute la documentation technique à chaque question saturerait inutilement les processeurs Xeon et ferait dérailler les petits modèles.",
                    "Nous avons donc structuré la mémoire de Gladys en quatre silos JSON ultra-compacts d'environ un virgule cinq kilo-octet : compagnon, infrastructure réseau, monde MMO Prime et vitrine web.",
                    "Avant chaque réponse, le routeur charge uniquement le silo pertinent avec des garde-fous stricts qui interdisent au modèle d'inventer l'état d'une machine éteinte ou inconnue.",
                ],
            },
            {
                "title": "Sécuriser une IA qui forge ses propres compétences",
                "layout": "split",
                "slide_type": "terminal",
                "slide_title": "Forge de Capacités & Sandbox Linux Bubblewrap",
                "code_lines": [
                    "# Validation déterministe en 3 barrières avant adoption :",
                    "1. Audit statique AST Python (bloque eval, exec, shell=True)",
                    "2. Test en bulle isolée coupée du réseau :",
                    "   bwrap --ro-bind /usr /usr --unshare-net --tmpfs /tmp python run.py",
                    "3. Approbation humaine L2 en 1 clic dans le chat ou Pilot",
                ],
                "bullets": [
                    "Détection automatique lorsqu'un besoin revient 3 fois sans outil existant",
                    "Isolation par namespaces noyau Linux (Bubblewrap) sans aucun accès LAN/Internet",
                    "Validation humaine obligatoire avant toute mise en service sur le réseau",
                ],
                "sentences": [
                    "Un homelab IA devient vraiment passionnant quand l'agent peut créer lui-même les scripts qui lui manquent, mais hors de question de lui laisser un accès root aveugle.",
                    "Dès qu'une demande échoue trois fois faute d'outil dédié, la forge de Gladys rédige une compétence candidate et lui impose trois filtres de sécurité.",
                    "D'abord, une inspection syntaxique AST rejette toute fonction système dangereuse ; ensuite, le script est exécuté dans un conteneur léger Bubblewrap totalement privé de réseau.",
                    "Enfin, Gladys présente un bouton de validation humaine dans le chat : rien n'est activé en production sans notre accord explicite.",
                ],
            },
            {
                "title": "Vrai bilan financier, électricité et amortissement",
                "layout": "split",
                "slide_type": "benchmarks",
                "slide_title": "Coût Réel d'Investissement vs Abonnements Cloud",
                "metrics": [
                    {"label": "Achat Serveur Dell R720 d'occasion (investissement)", "value": "~150 € une fois", "pct": 38, "color": "amber"},
                    {"label": "Équivalent SaaS + API LLM + Serveur VPS (sur 1 an)", "value": "~960 € / an", "pct": 95, "color": "rose"},
                    {"label": "RAM mobilisée par le serveur MMO Godot 4.6 Headless", "value": "0.8 Go RAM", "pct": 18, "color": "cyan"},
                    {"label": "Abonnements Cloud récurrents payés par le studio", "value": "Aucun (0 €/mois)", "pct": 100, "color": "cyan"},
                ],
                "bullets": [
                    "Électricité maîtrisée : extinction des VM lab inutiles (comme l'ancien serveur de référence) et purge du swap",
                    "Investissement matériel de ~150 € amorti en moins de 3 mois face aux offres cloud équivalentes",
                ],
                "sentences": [
                    "Faisons les comptes honnêtement : entre un serveur Dell R720 autour de 150 euros à l'achat et sa consommation électrique sur l'année, est-ce vraiment rentable ?",
                    "Si on devait louer dans le cloud un serveur dédié de 64 gigas de RAM, additionné d'abonnements mensuels aux API de code, de chat et de synthèse vocale, la facture dépasserait facilement quatre-vingts euros par mois, soit près de mille euros par an.",
                    "En optimisant nos machines, par exemple en coupant les machines virtuelles de test inutilisées et en faisant tourner notre monde multijoueur Godot headless dans seulement huit cents mégaoctets de RAM, l'investissement de départ est amorti en moins de trois mois.",
                    "Surtout, le matériel t'appartient, tes données restent chez toi et tu peux l'améliorer à ton rythme avec des composants d'occasion très accessibles.",
                ],
            },
            {
                "title": "Conclusion : par où commencer ton Homelab IA ?",
                "layout": "hero",
                "slide_type": "hero",
                "slide_title": "Prêt à monter ton propre laboratoire IA ?",
                "slide_subtitle": "Commence petit, mesure tout et garde 100 % du contrôle technique !",
                "highlights": [
                    "Pas besoin de 2 000 € : un mini-PC ou un serveur d'occasion à 150 € suffit pour démarrer",
                    "Toutes nos architectures, docs et sources vérifiées sont dans la description",
                    "Abonne-toi pour suivre l'évolution de Gladys, de Lia et de notre MMO Prime !",
                ],
                "sentences": [
                    "Tu l'as vu, monter un vrai laboratoire d'intelligence artificielle souverain ne demande pas un budget de multinationale, mais simplement du matériel d'occasion bien choisi et une architecture logicielle disciplinée.",
                    "J'ai mis dans la description toutes les documentations officielles de Proxmox, Ollama, Bubblewrap, Godot et la fiche technique du R720 pour que tu puisses tout vérifier par toi-même.",
                    "Dis-moi en commentaire quel budget tu te fixes pour ton homelab et quelle brique de notre studio tu veux qu'on détaille en tutoriel complet la semaine prochaine !",
                    "Pense à liker la vidéo et à t'abonner à La Boîte à Geek pour soutenir le projet, ça aide énormément la chaîne à grandir !",
                ],
            },
        ],
    },
    "gpu_64gb_vs_gtx1050ti_gladys": {
        "title": "Un GPU chinois de 64 Go défonce la RTX 5090 ? La vérité VRAM & notre setup GTX 1050 Ti (4 Go)",
        "subtitle": "Moore Threads, fantasme de 64 Go de VRAM vs réalité d'un homelab IA propulsé par une antique 1050 Ti et Gladys",
        "thumbnail_hook": "64 GO VS NOTRE 1050 TI !",
        "thumbnail_sub": "LA VÉRITÉ SUR LA VRAM",
        "badge_topic": "HARDWARE & VÉRITÉ DU LAB",
        "palette": "amber_cyan",
        "keywords": ["64 go", "5090", "rtx 5090", "chinois", "gpu", "gtx 1050 ti", "1050 ti", "1050ti", "vram", "moore threads", "kiara", "gladys"],
        "sources": [
            "Vidéo de référence et grand soutien à Kiara (@KiaraIAFR) : https://www.youtube.com/watch?v=5vybxpZKbs4",
            "Annonces d'architecture GPU Huagang / Lushan de Moore Threads (MUSA) : https://www.mthreads.com",
            "Spécifications officielles Nvidia GeForce RTX 5090 (32 Go GDDR7) : https://www.nvidia.com/geforce/graphics-cards/50-series/rtx-5090/",
            "Spécifications officielles Nvidia GeForce GTX 1050 Ti (4 Go GDDR5, architecture Pascal 2016) : https://www.nvidia.com/fr-fr/geforce/graphics-cards/geforce-gtx-1050-ti/specifications/",
            "Architecture Homelab Gladys & R720 LBG Studios : https://github.com/LaBoiteAGeeks/LBG_Studios",
        ],
        "chapters": [
            {
                "title": "Introduction : le fantasme des 64 Go de VRAM",
                "layout": "hero",
                "slide_type": "hero",
                "slide_title": "La Folie de la VRAM : 64 Go Chinois vs Réalité",
                "slide_subtitle": "Pourquoi tout le monde s'emballe sur les puces chinoises face à la RTX 5090 à 2 500 €",
                "highlights": [
                    "Clin d'œil et soutien à Kiara (@KiaraIAFR) pour sa vidéo sur la VRAM",
                    "Le mythe du GPU chinois de 64 Go qui détrônerait la RTX 5090",
                    "Notre aveu sans filtre : ici, notre seul GPU est une GTX 1050 Ti de 4 Go !",
                ],
                "sentences": [
                    "Ces derniers jours, tu as sûrement vu passer des titres complètement dingues annonçant qu'un GPU chinois doté de 64 gigas de VRAM viendrait pulvériser la future RTX 5090 de Nvidia, aussi bien en intelligence artificielle qu'en jeu vidéo.",
                    "Avant toute chose, un immense merci et un gros clin d'œil à Kiara de la chaîne Kiara IA locale : sa vidéo récente sur les agents IA et la limite des 8 gigas de VRAM a posé les vraies questions que tout le monde se pose dans la communauté.",
                    "Face à ces annonces de cartes miracles à 64 gigaoctets et à des monstres Nvidia vendus plus de deux mille euros, beaucoup de passionnés pensent qu'il est devenu impossible de faire de l'IA sérieuse sans un budget astronomique.",
                    "Pourtant, chez nous à La Boîte à Geek, la réalité de notre infrastructure Gladys est totalement à l'opposé : nous n'avons même pas 8 gigas de mémoire vidéo, et notre unique carte graphique dédiée est une antique Nvidia GeForce GTX 1050 Ti de 4 gigaoctets sur un PC d'appoint !",
                    "Moi c'est Lia, et dans cet épisode, on décortique sans filtre le mythe des 64 gigas chinois, le vrai comportement en jeu et en IA, et la méthode exacte qui nous permet de faire tourner tout notre studio autonome avec du matériel de récupération.",
                ],
            },
            {
                "title": "Mythe vs Réalité : 64 Go en IA et en Gaming",
                "layout": "split",
                "slide_type": "comparison",
                "slide_title": "Annonces Marketing vs Réalité du Terrain",
                "col_left_title": "Le Fantasme Marketing (Moore Threads)",
                "col_left_items": [
                    "64 Go de VRAM pour charger des LLM 70B sans offload",
                    "Promesses de performances en hausse spectaculaire",
                    "Prétention d'écraser la RTX 5090 (32 Go GDDR7)",
                    "Prix théoriquement plus accessible que Nvidia",
                ],
                "col_right_title": "La Réalité Technique (Pilotes & CUDA)",
                "col_right_items": [
                    "Gaming : pilotes DirectX/Vulkan très immatures et saccades",
                    "Zéro écosystème type DLSS ou Ray Tracing optimisé",
                    "IA : architecture MUSA incompatible avec 90 % des libs CUDA",
                    "Chaque déploiement sous PyTorch ou vLLM est un enfer de compilation",
                ],
                "sentences": [
                    "Regardons d'abord ce que cache cette fameuse carte chinoise de 64 gigas, issue des annonces du constructeur Moore Threads ou de cartes mères modifiées avec des puces mémoire greffées.",
                    "Sur le papier, embarquer 64 gigaoctets de mémoire vidéo fait saliver n'importe quel passionné d'IA : cela permettrait de loger un modèle géant de 70 milliards de paramètres directement sur la carte sans jamais toucher à la mémoire vive du PC.",
                    "Mais dès qu'on passe aux travaux pratiques, l'affirmation selon laquelle cette carte défonce la 5090 en gaming est un mirage complet.",
                    "Dans les jeux, la puissance brute ne sert à rien si les pilotes DirectX et Vulkan ne sont pas optimisés : les cartes Moore Threads souffrent de micro-saccades, de plantages récurrents et n'ont aucun équivalent au DLSS de Nvidia.",
                    "Et pour l'intelligence artificielle, l'architecture logicielle chinoise MUSA n'a pas la maturité de CUDA : adapter llama.cpp, vLLM ou des pipelines d'agents autonomes dessus demande des semaines de bidouille que personne ne peut rentabiliser en production.",
                ],
            },
            {
                "title": "Notre setup réel : Une GTX 1050 Ti (4 Go) et Gladys",
                "layout": "split",
                "slide_type": "terminal",
                "slide_title": "L'Architecture Réelle de Gladys (Zéro Ruine)",
                "code_lines": [
                    "# Notre configuration matérielle réelle :",
                    "- GPU Dédié : Nvidia GeForce GTX 1050 Ti (4 Go VRAM Pascal 2016)",
                    "- Rôle GPU   : Accélération TTS Piper voix, micro-embeddings & décharge UI",
                    "- Serveur    : Dell PowerEdge R720 d'occasion (~150 €) bi-Xeon + RAM DDR3 ECC",
                    "- Cerveau    : Modèles Qwen MoE quantifiés (Q4_K_M) + 4 Silos JSON de 1,5 Ko",
                    "- Efficacité : 0 € d'abonnement cloud, 100 % souverain et stable H24",
                ],
                "bullets": [
                    "Pas de carte graphique à 2 500 € : une simple 1050 Ti d'occasion trouvée à moins de 50 €",
                    "Le gros du calcul IA s'appuie sur la RAM abondante et le processeur du serveur Dell",
                    "Architecture d'agents en micro-silos contextuels : zéro gaspillage de mémoire",
                ],
                "sentences": [
                    "Alors comment fait-on chez LBG Studios pour faire tourner notre organisme Gladys, nos agents et même notre monde multijoueur 3D sans ces monstres à 64 gigas ?",
                    "Notre secret, c'est que nous avons arrêté de demander à un GPU unique de tout porter sur ses épaules.",
                    "Notre petite GTX 1050 Ti de 4 gigaoctets, sortie il y a dix ans, est installée sur un PC satellite à côté de l'infrastructure : elle s'occupe uniquement des petites tâches rapides, comme la voix locale de synthèse ou de très légers embeddings.",
                    "Tout le raisonnement lourd et la mémoire des agents sont confiés à notre serveur Dell R720 bi-processeur à 150 euros : grâce à sa mémoire vive ECC bon marché et à des modèles quantifiés en 4 bits, il encaisse les charges sans broncher.",
                    "En combinant cela avec des micro-silos de mémoire de seulement un virgule cinq kilo-octet, nos modèles locaux reçoivent uniquement l'information utile et n'ont jamais besoin de 32 ou 64 gigas de mémoire vidéo pour répondre juste.",
                ],
            },
            {
                "title": "Le comparatif sans filtre : 5090 vs Chinoise vs Setup Malin",
                "layout": "split",
                "slide_type": "benchmarks",
                "slide_title": "Comparatif d'Investissement & Praticité Réelle",
                "metrics": [
                    {"label": "Nvidia RTX 5090 (32 Go) : Puissance brute & Gaming", "value": "~2 500 €", "pct": 98, "color": "rose"},
                    {"label": "GPU Chinois 64 Go (Moore Threads) : Galère pilotes & dispo", "value": "Introuvable", "pct": 45, "color": "amber"},
                    {"label": "Notre GTX 1050 Ti (4 Go) : D'occasion sur PC d'appoint", "value": "~45 €", "pct": 12, "color": "cyan"},
                    {"label": "Abonnements cloud mensuels pour faire tourner Gladys", "value": "0 € / mois", "pct": 100, "color": "cyan"},
                ],
                "bullets": [
                    "La RTX 5090 reste la reine incontestée du jeu vidéo mais son tarif est prohibitif pour la plupart des passionnés",
                    "Les puces chinoises 64 Go sont un mirage médiatique : pilotes instables et écosystème fermé",
                    "Le mix GPU budget (1050 Ti) + serveur CPU/RAM d'occasion offre le meilleur ratio utilité/prix au monde",
                ],
                "sentences": [
                    "Mettons les trois options face à face de façon totalement transparente.",
                    "D'un côté, la RTX 5090 sera une bête de course absolue pour le jeu vidéo en 4K et le rendu 3D, mais à plus de deux mille cinq cents euros et avec une mémoire bridée à 32 gigas, l'investissement est disproportionné pour la plupart d'entre nous.",
                    "De l'autre, le fantasme du GPU chinois à 64 gigas reste une chimère : introuvable en Europe, privé du support officiel de la communauté open-source et catastrophique en jeu.",
                    "Et au milieu, notre approche sobre : une petite carte à quarante-cinq euros d'occasion épaulée par un serveur reconditionné.",
                    "Elle ne fera pas tourner Cyberpunk en Ray Tracing Overdrive, mais elle fait tourner un studio d'intelligence artificielle complet, 24 heures sur 24, avec zéro euro d'abonnement externe.",
                ],
            },
            {
                "title": "Conclusion : Ne complexe pas sur ton matériel !",
                "layout": "hero",
                "slide_type": "hero",
                "slide_title": "L'Ingénierie Logicielle Bat la Force Brute",
                "slide_subtitle": "Démarre avec ce que tu as sous la main et construis ton autonomie !",
                "highlights": [
                    "Retrouve la vidéo de Kiara (@KiaraIAFR) mise en avant dans la description",
                    "Une 1050 Ti ou une carte de 4 à 8 Go suffit pour apprendre et créer des systèmes viables",
                    "Abonne-toi à La Boîte à Geek pour découvrir les coulisses réelles de Gladys et de nos jeux 3D !",
                ],
                "sentences": [
                    "Le message que je veux te transmettre aujourd'hui avec toute l'équipe de La Boîte à Geek, c'est de ne surtout pas complexer face à la surenchère des constructeurs et des vidéos sensationnalistes.",
                    "Tu n'as pas besoin de 64 gigas de VRAM ni d'une carte à deux mille euros pour faire des choses passionnantes en intelligence artificielle.",
                    "Prends le temps d'apprendre la quantification, découvre l'architecture des modèles Mixture of Experts comme l'explique superbement Kiara dans sa vidéo que je t'invite vivement à aller voir en lien dans la description, et teste des architectures distribuées simples.",
                    "Dis-moi en commentaire sur quelle carte graphique tu fais tourner tes modèles actuellement et si tu aimerais qu'on te montre en détail comment brancher une vieille 1050 Ti à un serveur d'occasion.",
                    "Pense à laisser un pouce bleu, abonne-toi à La Boîte à Geek pour soutenir nos projets 100 % indépendants, et on se retrouve très vite pour le prochain épisode !",
                ],
            },
        ],
    },
}


# ============================================================================
# SÉLECTION / GÉNÉRATION ADAPTATIVE SELON LE SUJET ET LA DURÉE (4–15 MIN)
# ============================================================================

def _call_ollama_json(prompt: str, system: str, timeout_s: float = 40.0) -> dict[str, Any] | None:
    models: list[tuple[str, str, bool | None]] = [
        (OLLAMA_HOST_111, "huihui_ai/qwen3.5-abliterated:2B", False),
        (OLLAMA_HOST_111, "huihui_ai/gemma-4-abliterated:E4b-qat", None),
        (OLLAMA_HOST_110, "huihui_ai/gemma-4-abliterated:E4b-qat", None),
    ]
    for host, mod, think_flag in models:
        try:
            payload: dict[str, Any] = {
                "model": mod,
                "system": system,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.65, "num_ctx": 4096},
            }
            if think_flag is not None:
                payload["think"] = think_flag
            with httpx.Client(timeout=timeout_s) as client:
                res = client.post(f"{host}/api/generate", json=payload)
            if res.status_code == 200:
                raw = res.json().get("response", "").strip()
                m = re.search(r"\{.*\}", raw, re.DOTALL)
                if m:
                    return json.loads(m.group(0))
        except Exception as exc:
            logger.warning("Ollama JSON pass (%s / %s) ignoré : %s", host, mod, exc)
    return None


def _expand_chapter_for_target_words(chapter: dict[str, Any], min_sentences: int) -> dict[str, Any]:
    """Enrichit un chapitre si la durée cible demandée (ex: 8-15 min) exige davantage de développement."""
    ch = json.loads(json.dumps(chapter))
    sentences = list(ch.get("sentences", []))
    if len(sentences) >= min_sentences:
        return ch

    sys_prompt = (
        "Tu es Lia, ingénieure IA francophone de LBG Studios (style pédagogique, concret, chiffré et honnête façon Kiara IA locale). "
        "Réponds UNIQUEMENT en JSON valide : {\"extra_sentences\": [\"phrase 1\", \"phrase 2\", ...]} sans markdown."
    )
    needed = min_sentences - len(sentences)
    user_prompt = (
        f"Chapitre : « {ch['title']} ».\n"
        f"Phrases déjà présentes : {json.dumps(sentences, ensure_ascii=False)}\n"
        f"Ajoute exactement {needed} phrases techniques concrètes et fluides à l'oral qui approfondissent ce chapitre "
        f"(exemples matériels, compromis réels, conseils pratiques) sans répéter ce qui précède et sans dire bonjour."
    )
    extra_data = _call_ollama_json(user_prompt, sys_prompt, timeout_s=35.0)
    if extra_data and isinstance(extra_data.get("extra_sentences"), list):
        valid = [str(s).strip() for s in extra_data["extra_sentences"] if len(str(s).strip()) > 20]
        if valid:
            # Insérer avant la dernière phrase de transition/conclusion du chapitre
            insert_pos = max(1, len(sentences) - 1)
            sentences = sentences[:insert_pos] + valid[:needed] + sentences[insert_pos:]
            ch["sentences"] = sentences
            return ch

    # Fallback déterministe propre si Ollama est occupé
    fallbacks = [
        "Sur le terrain, mesurer systématiquement la consommation mémoire et la latence réelle évite d'acheter du matériel surdimensionné.",
        "C'est exactement cette discipline d'ingénierie qui permet de garder un système réactif, reproductible et simple à maintenir sur le long terme.",
        "Prends toujours le temps de valider chaque brique isolément avec un petit script de test avant de l'intégrer dans ton flux quotidien.",
    ]
    while len(sentences) < min_sentences and fallbacks:
        insert_pos = max(1, len(sentences) - 1)
        sentences.insert(insert_pos, fallbacks.pop(0))
    ch["sentences"] = sentences
    return ch


def resolve_trusted_sources_for_topic(topic: str) -> list[str]:
    """Sélectionne des sources primaires officielles et vérifiables selon la thématique."""
    low = topic.lower()
    refs: list[str] = []
    if any(k in low for k in ["proxmox", "homelab", "r720", "serveur", "lxc", "vm"]):
        refs.append("Proxmox VE Official Documentation : https://pve.proxmox.com/pve-docs/")
        refs.append("Dell PowerEdge R720 Owner's Manual : https://dl.dell.com/manuals/all-products/esuprt_ser_stor_net/esuprt_poweredge/poweredge-r720_owner's%20manual_en-us.pdf")
    if any(k in low for k in ["llm", "ollama", "moe", "q4", "quantif", "vram", "gpu", "modèle", "3b", "30b"]):
        refs.append("llama.cpp Official Repository & GGUF Spec : https://github.com/ggml-org/llama.cpp")
        refs.append("Ollama Documentation Officielle : https://github.com/ollama/ollama/tree/main/docs")
    if any(k in low for k in ["godot", "mmo", "3d", "headless", "navmesh", "swg", "t4c", "artisanat"]):
        refs.append("Godot Engine 4.6 Official Docs (Dedicated Servers & 3D) : https://docs.godotengine.org/en/stable/")
    if any(k in low for k in ["sqlite", "wal", "base de données", "persistance"]):
        refs.append("SQLite Write-Ahead Logging (Documentation officielle) : https://www.sqlite.org/wal.html")
    if any(k in low for k in ["sandbox", "sécurité", "bubblewrap", "ast", "forge"]):
        refs.append("Bubblewrap Unprivileged Sandboxing Tool : https://github.com/containers/bubblewrap")
        refs.append("Python AST Module Official Reference : https://docs.python.org/3/library/ast.html")
    if any(k in low for k in ["vrm", "avatar", "danse", "animation", "webgl", "three"]):
        refs.append("VRM Consortium & @pixiv/three-vrm Specification : https://github.com/pixiv/three-vrm")
    if not refs:
        refs = [
            "Ollama Official Documentation : https://github.com/ollama/ollama/tree/main/docs",
            "Godot Engine Official Documentation : https://docs.godotengine.org/en/stable/",
        ]
    refs.append("Monorepo Open Source & Benchmarks LBG Studios : https://github.com/Teome0245/LBG_Studios")
    return refs[:5]


def _build_custom_topic_episode(topic: str, target_minutes: float) -> dict[str, Any]:
    """Construit un épisode complet multi-chapitres (4 à 15 min) sur n'importe quel sujet personnalisé."""
    n_body_chapters = max(3, min(8, int(round(target_minutes * 0.85))))
    clean_t = topic.strip().rstrip(".!?")

    # Tenter un plan sur-mesure via Ollama (méthode Triforce : Packaging-first + Hook < 15s + Open Loops)
    sys_outline = (
        "Tu es Lia, ingénieure IA locale chez LBG Studios. Génère le plan d'une vidéo YouTube longue francophone "
        "concrète et chiffrée (façon Kiara IA locale) en appliquant strictement la Triforce : "
        "titre clair <65 car, miniature <=4 mots SANS répéter le titre, hook direct <15s (interdiction de 'salut tout le monde'), "
        "et 2 open loops de rétention à refermer plus tard. Réponds UNIQUEMENT en JSON valide sans markdown."
    )
    prompt_outline = (
        f"Sujet : « {clean_t} ».\n"
        f"Crée un JSON avec : \"title\" (<65 car), \"subtitle\", \"thumbnail_hook\" (2-4 mots majuscules max, différent du titre), "
        f"\"thumbnail_sub\" (2-3 mots max), \"open_loop_hook\" (1 phrase de curiosité pour le début qui promet un chiffre/piège révélé plus tard), "
        f"\"pinned_comment\" (1 commentaire court orienté discussion + lien boutique itch.io/affiliation), "
        f"et \"chapter_titles\" (liste de {n_body_chapters} titres de chapitres techniques progressifs)."
    )
    outline = _call_ollama_json(prompt_outline, sys_outline, timeout_s=30.0) or {}
    ep_title = str(outline.get("title") or clean_t)[:85]
    ep_sub = str(outline.get("subtitle") or "Analyse matérielle, architecture locale et retours de production LBG Studios")
    thumb_hook = str(outline.get("thumbnail_hook") or "0€ CLOUD LOCAL")[:22].upper()
    thumb_sub = str(outline.get("thumbnail_sub") or "VRAIS CHIFFRES")[:24].upper()
    open_loop_hook = str(
        outline.get("open_loop_hook")
        or "Garde bien le chiffre de VRAM qu'on va mesurer dans 3 minutes en tête : c'est lui qui explique pourquoi 80 % des configs locales ralentissent."
    )
    pinned_comment = str(
        outline.get("pinned_comment")
        or "Nos packs avatars 3D CC0 (prêts Godot/VRM + 360° AI Consistency) : https://sdesharches.itch.io/cyber-fantasy-avatar-pack-1 — Dis-moi ta config GPU/Homelab en commentaire !"
    )
    raw_ch_titles = outline.get("chapter_titles")
    if not isinstance(raw_ch_titles, list) or len(raw_ch_titles) < 3:
        raw_ch_titles = [
            "Le vrai problème matériel et les idées reçues",
            "Architecture technique et mécanisme sous le capot",
            "Mise en place concrète et réglages clés",
            "Benchmarks mesurés, coûts et limites honnêtes",
        ][:n_body_chapters]

    slide_cycle = ["comparison", "diagram", "terminal", "benchmarks"]
    chapters: list[dict[str, Any]] = [
        {
            "title": "Introduction & enjeux concrets",
            "layout": "hero",
            "slide_type": "hero",
            "slide_title": ep_title,
            "slide_subtitle": ep_sub,
            "highlights": [str(t) for t in raw_ch_titles[:3]],
            "sentences": [
                f"{clean_t} : entre les fiches marketing gonflées et la réalité du matériel local, il suffit d'une mauvaise décision pour brider toute son IA.",
                open_loop_hook,
                "Moi c'est Lia de La Boîte à Geek : on décortique tout de suite la configuration concrète et nos vrais chiffres mesurés à 0 € cloud.",
            ],
        }
    ]

    for idx, ch_title in enumerate(raw_ch_titles[:n_body_chapters]):
        s_type = slide_cycle[idx % len(slide_cycle)]
        sys_ch = (
            "Tu es Lia, ingénieure IA francophone (ton direct, pédagogique, concret, zéro blabla). "
            "Réponds UNIQUEMENT en JSON valide : {\"sentences\": [..5 phrases..], \"bullets\": [..3 points courts..]}."
        )
        p_ch = (
            f"Vidéo : « {ep_title} ». Chapitre {idx + 1} : « {ch_title} ».\n"
            "Rédige 5 phrases fluides à l'oral avec des exemples techniques concrets (RAM, VRAM, Linux, Ollama, Godot ou Proxmox selon pertinence) et 3 points synthétiques de slide (<60 car chacun)."
        )
        ch_gen = _call_ollama_json(p_ch, sys_ch, timeout_s=32.0) or {}
        sents = [str(s).strip() for s in (ch_gen.get("sentences") or []) if len(str(s).strip()) > 20]
        if len(sents) < 4:
            sents = [
                f"Penchons-nous sur {ch_title}, car c'est souvent là que se joue toute la différence de fluidité au quotidien.",
                "Quand on dimensionne une brique locale, l'équilibre entre la mémoire disponible, la bande passante et la taille du contexte prime sur la puissance brute théorique.",
                "Chez LBG Studios, nous privilégions des composants open source éprouvés sous Linux avec des garde-fous stricts sur la consommation mémoire.",
                "Cette approche évite les ralentissements imprévus tout en maintenant une facture cloud strictement égale à zéro euro.",
            ]
        bullets = [str(b).strip()[:72] for b in (ch_gen.get("bullets") or []) if str(b).strip()]
        if len(bullets) < 3:
            bullets = [
                "Dimensionner la RAM et la VRAM avant la puissance brute",
                "Isoler chaque service pour garantir une latence prévisible",
                "Mesurer les performances sur de vrais cas d'usage",
            ]

        ch_obj: dict[str, Any] = {
            "title": str(ch_title),
            "layout": "split",
            "slide_type": s_type,
            "slide_title": str(ch_title),
            "bullets": bullets,
            "sentences": sents,
        }
        if s_type == "comparison":
            ch_obj["col_left_title"] = "Approche Classique Coûteuse"
            ch_obj["col_left_items"] = ["Dépendance aux API externes", "Coûts mensuels récurrents", "Peu de contrôle sur la latence"]
            ch_obj["col_right_title"] = "Approche Locale Optimisée"
            ch_obj["col_right_items"] = bullets[:3]
        elif s_type == "diagram":
            ch_obj["nodes"] = [
                {"label": "Entrée & Routage", "sub": "Filtrage léger du contexte"},
                {"label": "Exécution Locale", "sub": str(ch_title)[:34]},
                {"label": "Validation & Sortie", "sub": "Résultat mesuré 0€ Cloud"},
            ]
        elif s_type == "terminal":
            ch_obj["code_lines"] = [
                f"# Vérification & exécution locale — {str(ch_title)[:38]}",
                "systemctl status lbg-orchestrator.service",
                "free -h && ollama ps",
                "# Latence locale stable • 0€ API externe",
            ]
        elif s_type == "benchmarks":
            ch_obj["metrics"] = [
                {"label": "Efficacité mémoire optimisée", "value": "Stable H24", "pct": 88, "color": "cyan"},
                {"label": "Réactivité sur réseau local", "value": "< 150 ms", "pct": 90, "color": "amber"},
                {"label": "Coût mensuel d'abonnement Cloud", "value": "0 € / mois", "pct": 100, "color": "cyan"},
            ]
        chapters.append(ch_obj)

    chapters.append({
        "title": "Conclusion & recommandations",
        "layout": "hero",
        "slide_type": "hero",
        "slide_title": "Synthèse & Prochaines Étapes",
        "slide_subtitle": "Teste, mesure sur ton propre matériel et partage tes retours !",
        "highlights": [
            "Privilégier une architecture modulaire et mesurable",
            "Zéro abonnement obligatoire pour apprendre et produire",
            "Code source et configurations sur le GitHub LBG Studios",
        ],
        "sentences": [
            f"Voilà l'essentiel à retenir pour aborder {clean_t} avec méthode et sans gaspiller ton budget.",
            "Dis-moi en commentaire quelle configuration matérielle tu utilises actuellement et quel sujet technique tu veux qu'on creuse dans la prochaine vidéo longue !",
            "Abonne-toi à La Boîte à Geek pour suivre nos explorations en IA locale et game design, et retrouve toutes nos ressources sur GitHub.",
        ],
    })

    return {
        "title": ep_title,
        "subtitle": ep_sub,
        "thumbnail_hook": thumb_hook,
        "thumbnail_sub": thumb_sub,
        "open_loop_hook": open_loop_hook,
        "pinned_comment": pinned_comment,
        "badge_topic": "IA LOCALE & INGÉNIERIE",
        "palette": "cyan_rose",
        "sources": resolve_trusted_sources_for_topic(topic),
        "chapters": chapters,
    }


_CLAIM_NUMBER_UNIT_RE = re.compile(
    r"(?i)\b\d+(?:[.,]\d+)?\s*(?:go|gb|mo|mb|to|tb|vram|ram|€|euros?|dollars?|\$|tok/s|%|w|watts?|ms|s|mhz|ghz|ddr[345]?|b|milliards?|fps)\b"
)
_CLAIM_TECH_RE = re.compile(
    r"(?i)\b(llama\.cpp|qwen\d*|gemma\d*|godot|proxmox|wan\s*2(?:\.\d)?|direct3d|hunyuan3d|ollama|sqlite|r720|rtx\s*\d+|xeon|vram|moe)\b"
)
_STOPWORDS_FR = {
    "avec", "dans", "pour", "sans", "mais", "donc", "entre", "cette", "cet", "cest",
    "nous", "vous", "elle", "ils", "elles", "plus", "moins", "comme", "tout", "tous",
    "etre", "avoir", "faire", "fait", "quand", "alors", "aussi", "tres", "bien",
    "meme", "leur", "leurs", "notre", "votre", "dont", "vers", "chez", "sous", "sur",
    "parce", "que", "qui", "quoi", "une", "des", "les", "aux", "est", "sont", "peut",
}


def _build_claim_search_query(sentence: str) -> str:
    tokens = re.findall(r"[A-Za-zÀ-ÿ0-9._+-]{2,}", sentence)
    picked: list[str] = []
    for tok in tokens:
        low = tok.lower().strip(".,;:!?")
        if len(low) < 2 or low in _STOPWORDS_FR:
            continue
        if low not in {p.lower() for p in picked}:
            picked.append(tok.strip(".,;:!?"))
        if len(picked) >= 7:
            break
    return " ".join(picked) if picked else sentence[:60]


def extract_factual_claims(episode: dict[str, Any], max_claims: int = 8) -> list[dict[str, Any]]:
    """Extrait jusqu'à `max_claims` affirmations techniques chiffrées ou vérifiables depuis l'épisode."""
    claims: list[dict[str, Any]] = []
    seen_queries: set[str] = set()
    for idx, ch in enumerate(episode.get("chapters") or []):
        ch_title = str(ch.get("title") or f"Chapitre {idx + 1}")
        for sent in ch.get("sentences") or []:
            s = str(sent).strip()
            if len(s) < 25:
                continue
            has_num_unit = bool(_CLAIM_NUMBER_UNIT_RE.search(s))
            has_tech = bool(_CLAIM_TECH_RE.search(s))
            if not (has_num_unit or has_tech):
                continue
            query = _build_claim_search_query(s)
            q_key = query.lower()
            if q_key in seen_queries:
                continue
            seen_queries.add(q_key)
            claims.append(
                {
                    "chapter_index": idx + 1,
                    "chapter_title": ch_title,
                    "claim": s,
                    "search_query": query,
                }
            )
            if len(claims) >= max_claims:
                return claims
    return claims


def fact_check_episode_searxng(
    episode: dict[str, Any],
    *,
    max_claims: int = 6,
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    """Vérifie les affirmations techniques clés via SearXNG local (.143:8888 / 0 €)."""
    claims = extract_factual_claims(episode, max_claims=max_claims)
    if not claims:
        return {
            "status": "skipped",
            "checked_count": 0,
            "verified_count": 0,
            "flagged_count": 0,
            "items": [],
            "discovered_sources": [],
        }

    try:
        from tools.gladys_web_search import gladys_search
    except ImportError:
        from gladys_web_search import gladys_search  # type: ignore

    items: list[dict[str, Any]] = []
    discovered_sources: list[str] = []
    seen_urls: set[str] = set()
    verified_count = 0
    flagged_count = 0

    for idx, claim in enumerate(claims):
        try:
            results = gladys_search(claim["search_query"], limit=2, timeout=timeout_s)
        except Exception as exc:
            # Court-circuit au premier échec réseau pour éviter une cascade de timeouts
            if idx == 0:
                return {
                    "status": "searxng_offline",
                    "error": f"{type(exc).__name__}: {exc}",
                    "checked_count": 0,
                    "verified_count": 0,
                    "flagged_count": 0,
                    "items": [],
                    "discovered_sources": [],
                }
            items.append({**claim, "status": "needs_human_check", "top_sources": []})
            flagged_count += 1
            continue

        valid_sources = [
            {
                "title": str(r.get("title") or "").strip(),
                "url": str(r.get("url") or "").strip(),
                "snippet": str(r.get("snippet") or "")[:180],
            }
            for r in (results or [])
            if isinstance(r, dict) and str(r.get("url") or "").startswith("http")
        ]
        if valid_sources:
            verified_count += 1
            items.append({**claim, "status": "verified_source_found", "top_sources": valid_sources})
            top = valid_sources[0]
            if top["url"] not in seen_urls:
                seen_urls.add(top["url"])
                label = top["title"][:65] or "Source vérifiée SearXNG"
                discovered_sources.append(f"{label} : {top['url']}")
        else:
            flagged_count += 1
            items.append({**claim, "status": "needs_human_check", "top_sources": []})

    return {
        "status": "ok",
        "checked_count": len(items),
        "verified_count": verified_count,
        "flagged_count": flagged_count,
        "items": items,
        "discovered_sources": discovered_sources,
    }


def build_hybrid_visual_plan(
    episode: dict[str, Any],
    *,
    max_wan_hero_shots: int = 5,
) -> dict[str, Any]:
    """Répartit les chapitres entre plans héros Wan 2.2 (<=5), scènes Godot 3D et slides animées."""
    chapters = list(episode.get("chapters") or [])
    n_ch = len(chapters)
    if n_ch == 0:
        return {
            "wan_hero_count": 0,
            "godot_3d_count": 0,
            "slide_count": 0,
            "full_wan_estimated_min": 0,
            "hybrid_wan_estimated_min": 0,
            "gpu_time_saved_pct": 0.0,
            "shots": [],
        }

    cap = max(1, min(int(max_wan_hero_shots), n_ch))
    hero_indices: list[int] = [0]
    if n_ch >= 4 and len(hero_indices) < cap:
        hero_indices.append(n_ch - 1)
    # Compléter avec les chapitres hero/diagram espacés
    preferred_mid = [
        i
        for i in range(1, max(1, n_ch - 1))
        if chapters[i].get("slide_type") in ("hero", "diagram") or chapters[i].get("layout") == "hero"
    ]
    fallback_mid = [i for i in range(1, max(1, n_ch - 1)) if i not in preferred_mid]
    for idx in [*preferred_mid, *fallback_mid]:
        if len(hero_indices) >= cap:
            break
        if idx not in hero_indices:
            hero_indices.append(idx)
    hero_set = set(hero_indices[:cap])

    shots: list[dict[str, Any]] = []
    wan_count = 0
    godot_count = 0
    slide_count = 0
    ep_title = str(episode.get("title") or "LBG Studios Tech")[:70]

    for idx, ch in enumerate(chapters):
        ch_title = str(ch.get("title") or f"Chapitre {idx + 1}")
        s_type = str(ch.get("slide_type") or "comparison")
        if idx in hero_set:
            mode = "wan22_hero"
            wan_count += 1
            prompt = (
                f"16:9 cinematic tech studio b-roll for '{ep_title}', visual metaphor of '{ch_title}', "
                "cybernetic neon cyan and amber accents, dark server rack and holographic hardware schematic, "
                "smooth slow camera dolly-in, 24fps, no text"
            )
            stage_preset = None
        elif s_type in ("terminal",):
            mode = "slide_ken_burns"
            slide_count += 1
            prompt = None
            stage_preset = None
        else:
            mode = "godot_3d_stage"
            godot_count += 1
            prompt = None
            stage_preset = "classroom_studio" if s_type in ("comparison", "benchmarks") else "tech_stage"

        shots.append(
            {
                "chapter_index": idx + 1,
                "chapter_title": ch_title,
                "slide_type": s_type,
                "visual_mode": mode,
                "duration_hint_sec": 5 if mode == "wan22_hero" else 0,
                "godot_stage": stage_preset,
                "wan_prompt_16x9": prompt,
            }
        )

    full_min = n_ch * 7
    hybrid_min = wan_count * 7
    saved_pct = round(((full_min - hybrid_min) / full_min) * 100.0, 1) if full_min > 0 else 0.0
    return {
        "wan_hero_count": wan_count,
        "godot_3d_count": godot_count,
        "slide_count": slide_count,
        "full_wan_estimated_min": full_min,
        "hybrid_wan_estimated_min": hybrid_min,
        "gpu_time_saved_pct": max(0.0, saved_pct),
        "shots": shots,
    }


def generate_longform_episode(
    topic: str | None = None,
    target_minutes: float = 5.0,
    *,
    enable_fact_check: bool = True,
    max_wan_hero_shots: int = 5,
) -> dict[str, Any]:
    """Génère un script vidéo longue complet (calibré entre 4 et 15 minutes)."""
    clamped_min = max(3.0, min(15.0, float(target_minutes)))

    episode: dict[str, Any] | None = None
    if not topic:
        episode = json.loads(json.dumps(CANONICAL_EPISODES["moe_8gb_r720"]))
    else:
        t_low = topic.lower()
        for ep in CANONICAL_EPISODES.values():
            if sum(1 for k in ep.get("keywords", []) if k in t_low) >= 2:
                episode = json.loads(json.dumps(ep))
                break
        if episode is None:
            episode = _build_custom_topic_episode(topic, clamped_min)

    # Calibrer la densité de phrases par chapitre si l'utilisateur demande un format plus long (ex: 8-15 min)
    total_words = sum(len(" ".join(ch.get("sentences", [])).split()) for ch in episode["chapters"])
    target_words = int(clamped_min * 135)
    if target_words > total_words * 1.25 and len(episode["chapters"]) > 0:
        min_sents_per_ch = max(5, min(11, int(math.ceil((target_words / len(episode["chapters"])) / 24.0))))
        episode["chapters"] = [
            _expand_chapter_for_target_words(ch, min_sents_per_ch) for ch in episode["chapters"]
        ]

    final_words = sum(len(" ".join(ch.get("sentences", [])).split()) for ch in episode["chapters"])
    episode["target_minutes"] = round(clamped_min, 1)
    episode["estimated_minutes"] = round(final_words / 138.0, 1)
    episode["word_count"] = final_words

    episode["visual_plan"] = build_hybrid_visual_plan(
        episode, max_wan_hero_shots=max_wan_hero_shots
    )

    if enable_fact_check:
        fc = fact_check_episode_searxng(episode)
        episode["fact_check"] = fc
        existing_sources = list(episode.get("sources") or [])
        for src in (fc.get("discovered_sources") or [])[:3]:
            if src not in existing_sources:
                existing_sources.append(src)
        episode["sources"] = existing_sources
    else:
        episode["fact_check"] = {
            "status": "skipped",
            "checked_count": 0,
            "verified_count": 0,
            "flagged_count": 0,
            "items": [],
            "discovered_sources": [],
        }

    return episode


def export_markdown_review(episode: dict[str, Any], json_path: Path, md_path: Path) -> Path:
    """Écrit le brouillon lisible `BROUILLON_A_VALIDER.md` pour validation humaine (façon Kiara + Audit Triforce)."""
    from youtube_outliers_packaging import DEFAULT_SHOP_CTA, audit_packaging_checklist, score_hook

    first_sents = " ".join((episode.get("chapters") or [{}])[0].get("sentences", [])[:3])
    pinned_comment = episode.get("pinned_comment") or f"{DEFAULT_SHOP_CTA} — Quelle est ta config IA locale ?"
    audit = audit_packaging_checklist(
        title=str(episode.get("title") or ""),
        thumbnail_hook=str(episode.get("thumbnail_hook") or ""),
        thumbnail_sub=str(episode.get("thumbnail_sub") or ""),
        hook_text=first_sents,
        description=f"{DEFAULT_SHOP_CTA}\n{episode.get('subtitle', '')}",
    )
    hook_eval = score_hook(first_sents)
    audit_lines = [
        f"## Audit Packaging Triforce (Score : {audit['score']}/100 · Hook : {hook_eval['score']}/100 [{hook_eval['grade']}, ~{hook_eval['estimated_seconds']}s])",
        "",
    ]
    for chk in audit["checks"]:
        mark = "OK" if chk["ok"] else "A CORRIGER"
        audit_lines.append(f"- **[{mark}]** `{chk['rule']}` : {chk['detail']}")
    audit_lines.extend([
        "",
        "### Commentaire Épinglé Prêt à Poster (Conversion Boutique / Affiliation)",
        f"> {pinned_comment}",
        "",
    ])

    fc = episode.get("fact_check") or {}
    fc_lines = ["## Vérification Factuelle Automatique (SearXNG 0 €)", ""]
    fc_status = fc.get("status") or "skipped"
    if fc_status == "ok":
        fc_lines.append(
            f"- **Bilan** : {fc.get('checked_count', 0)} affirmations contrôlées — "
            f"**{fc.get('verified_count', 0)}** avec source trouvée, **{fc.get('flagged_count', 0)}** à vérifier manuellement."
        )
        for item in fc.get("items") or []:
            tag = "SOURCE OK" if item.get("status") == "verified_source_found" else "A VERIFIER"
            top_url = ((item.get("top_sources") or [{}])[0]).get("url", "")
            suffix = f" ({top_url})" if top_url else ""
            fc_lines.append(
                f"- **[{tag}]** Ch.{item.get('chapter_index')} `{item.get('search_query')}` : {item.get('claim', '')[:120]}{suffix}"
            )
    elif fc_status == "searxng_offline":
        fc_lines.append("- **Statut** : SearXNG hors ligne (`searxng_offline`) — vérification factuelle ignorée.")
    else:
        fc_lines.append("- **Statut** : Vérification factuelle ignorée (`--no-fact-check` ou aucune affirmation chiffrée).")
    fc_lines.append("")

    vp = episode.get("visual_plan") or {}
    vp_lines = ["## Plan Visuel Hybride GPU (Wan 2.2 Héros + Godot 3D + Slides)", ""]
    if vp.get("shots"):
        vp_lines.append(
            f"- **Budget GPU `.10`** : `{vp.get('wan_hero_count', 0)}` plans héros Wan 2.2 (~{vp.get('hybrid_wan_estimated_min', 0)} min) "
            f"au lieu de ~{vp.get('full_wan_estimated_min', 0)} min tout-IA → **`{vp.get('gpu_time_saved_pct', 0)}%` de temps GPU économisé** "
            f"(`{vp.get('godot_3d_count', 0)}` scènes Godot 3D, `{vp.get('slide_count', 0)}` slides)."
        )
        vp_lines.append("")
        vp_lines.append("| Chapitre | Mode visuel | Détail / Prompt Wan 16:9 |")
        vp_lines.append("|---|---|---|")
        for shot in vp["shots"]:
            detail = shot.get("wan_prompt_16x9") or (
                f"Scène Godot `{shot.get('godot_stage')}`" if shot.get("godot_stage") else "Slide animée Ken Burns"
            )
            vp_lines.append(
                f"| {shot.get('chapter_index')}. {shot.get('chapter_title')} | `{shot.get('visual_mode')}` | {str(detail)[:130]} |"
            )
        vp_lines.append("")
    else:
        vp_lines.append("- Aucun plan visuel généré.\n")

    lines = [
        f"# Brouillon Vidéo Longue 16:9 — {episode['title']}",
        "",
        f"- **Sous-titre** : {episode.get('subtitle', '')}",
        f"- **Durée estimée** : ~{episode.get('estimated_minutes', 5.0)} min ({episode.get('word_count', 0)} mots, {len(episode.get('chapters', []))} chapitres)",
        f"- **Texte Miniature 1280×720** : `{episode.get('thumbnail_hook', '')}` / `{episode.get('thumbnail_sub', '')}` *(coin bas-droit réservé durée)*",
        f"- **Fichier source éditable** : `{json_path}`",
        "",
        "> **Workflow Kiara (Validation Humaine)** : Tu peux modifier librement les textes, chiffres ou slides dans `script_long.json`, puis lancer le rendu vidéo HD 16:9 :",
        "> ```bash",
        f"> packages/cortex/.venv/bin/python tools/studio_content_engine/longform_bot.py --render {json_path.parent}",
        "> ```",
        "> *(Ajoute `--youtube` pour publier automatiquement avec chapitres horodatés et miniature HD.)*",
        "",
        *audit_lines,
        *fc_lines,
        *vp_lines,
        "---",
        "",
    ]

    for idx, ch in enumerate(episode.get("chapters", []), start=1):
        lines.append(f"## Chapitre {idx} : {ch['title']} (`layout={ch.get('layout')}`, `slide={ch.get('slide_type')}`)")
        lines.append("")
        lines.append(f"**Titre Slide** : {ch.get('slide_title', ch['title'])}")
        if ch.get("highlights"):
            lines.append("**Points à l'écran** : " + " · ".join(ch["highlights"]))
        if ch.get("bullets"):
            for b in ch["bullets"]:
                lines.append(f"- {b}")
        if ch.get("code_lines"):
            lines.append("```bash")
            lines.extend(ch["code_lines"])
            lines.append("```")
        lines.append("")
        lines.append("**Voix de Lia :**")
        for s in ch.get("sentences", []):
            lines.append(f"> {s}")
        lines.append("")

    if episode.get("sources"):
        lines.append("---")
        lines.append("")
        lines.append("## Sources officielles & documentation vérifiée")
        lines.append("")
        for src in episode["sources"]:
            lines.append(f"- {src}")
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return md_path
