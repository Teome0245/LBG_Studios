#!/usr/bin/env python3
"""youtube_outliers_packaging.py — Chasse aux Outliers YouTube (x3+), Bending LBG & Audit Packaging (Triforce).

Inspiré de la méthode éditoriale rentable (Franck Marc / OneOfTen) adaptée à LBG Studios (@LBG-p8k) :
1. `scan`  : Scanne des chaînes de référence (IA locale, Homelab, Vidéo IA, 3D/VRM) via yt-dlp (0 €),
             calcule la médiane de vues par chaîne et isole les outliers (>= x3 la médiane).
2. `bend`  : Utilise le cerveau local de Gladys (.10 Gemma 4 Turbo -> .110 Qwen 30B) pour adapter
             un outlier à la niche LBG Studios et produire la Triforce AVANT le script :
             Titre + Miniature (<= 5 mots, sans répétition) + Hook < 15s + Open Loops + Commentaire épinglé.
3. `audit` : Vérifie un packaging (titre, miniature, hook, description) selon la checklist mobile & conversion.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
import re
import statistics
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_WATCH_CHANNELS = [
    "https://www.youtube.com/@KiaraIAFR/videos",
    "https://www.youtube.com/@RenaudDekode/videos",
    "https://www.youtube.com/@aisamsonreal/videos",
    "https://www.youtube.com/@HugoIABusiness/videos",
]

DEFAULT_SHOP_CTA = (
    "Packs Avatars 3D VRM/Godot CC0 (avec Turntable 360° AI Consistency) : "
    "https://sdesharches.itch.io/cyber-fantasy-avatar-pack-1"
)

OLLAMA_TURBO_URL = os.environ.get("LBG_OLLAMA_TURBO_URL", "http://192.168.0.10:8085/v1")
OLLAMA_TURBO_MODEL = os.environ.get("LBG_OLLAMA_TURBO_MODEL", "huihui_ai/gemma-4-abliterated:E4b-qat")
LLAMA_110_URL = os.environ.get("LBG_GLADYS_LLM_URL", "http://192.168.0.110:8085/v1")
LLAMA_110_MODEL = os.environ.get("LBG_GLADYS_LLM_MODEL", "huihui_ai/qwen3-coder-abliterated:30b")

BANNED_HOOK_OPENERS = (
    "salut tout le monde",
    "bonjour tout le monde",
    "bienvenue sur la chaîne",
    "bienvenue sur ma chaîne",
    "aujourd'hui dans cette vidéo",
    "n'oubliez pas de vous abonner",
)


def _extract_json_block(text: str) -> dict[str, Any] | None:
    cleaned = (text or "").strip()
    m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _call_gladys_json(prompt: str, system: str, timeout_s: float = 35.0) -> dict[str, Any] | None:
    """Interroge Gladys en local : Turbo GPU .10 (llama-server :8085/v1 ou Ollama) d'abord, puis fallback .110."""
    # 1. Turbo GPU .10
    turbo_base = OLLAMA_TURBO_URL.rstrip("/")
    is_oai_turbo = turbo_base.endswith("/v1") or ":8085" in turbo_base
    try:
        if is_oai_turbo:
            v1_base = turbo_base if turbo_base.endswith("/v1") else f"{turbo_base}/v1"
            payload = {
                "model": OLLAMA_TURBO_MODEL,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.4,
                "max_tokens": 512,
                "response_format": {"type": "json_object"},
                "chat_template_kwargs": {"enable_thinking": False},
            }
            endpoint = f"{v1_base}/chat/completions"
        else:
            payload = {
                "model": OLLAMA_TURBO_MODEL,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
                "format": "json",
                "think": False,
                "keep_alive": "5m",
                "options": {"temperature": 0.4, "num_predict": 512},
            }
            endpoint = f"{turbo_base}/api/chat"
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=max(timeout_s, 45.0)) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                if is_oai_turbo:
                    raw_text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
                else:
                    raw_text = data.get("message", {}).get("content", "")
                parsed = _extract_json_block(raw_text)
                if parsed:
                    parsed["_llm_source"] = f"turbo:{OLLAMA_TURBO_MODEL}"
                    return parsed
    except Exception:
        pass

    # 2. Fallback .110 llama-server (OpenAI-compatible)
    try:
        payload = {
            "model": LLAMA_110_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.4,
            "max_tokens": 700,
        }
        req = urllib.request.Request(
            f"{LLAMA_110_URL.rstrip('/')}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                parsed = _extract_json_block(content)
                if parsed:
                    parsed["_llm_source"] = f"llama110:{LLAMA_110_MODEL}"
                    return parsed
    except Exception:
        pass

    return None


def scan_channel_outliers(
    channel_urls: list[str] | None = None,
    min_multiplier: float = 3.0,
    max_videos_per_channel: int = 20,
    timeout_per_channel_s: int = 35,
) -> dict[str, Any]:
    """Scanne des chaînes YouTube via yt-dlp --flat-playlist et retourne les vidéos >= min_multiplier × médiane."""
    targets = channel_urls or DEFAULT_WATCH_CHANNELS
    channel_summaries: list[dict[str, Any]] = []
    outliers: list[dict[str, Any]] = []

    for url in targets:
        cmd = [
            "yt-dlp",
            "--flat-playlist",
            "--dump-single-json",
            "--playlist-end",
            str(max(5, min(50, max_videos_per_channel))),
            "--no-warnings",
            url,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_per_channel_s)
            if proc.returncode != 0 or not proc.stdout.strip():
                channel_summaries.append({"channel_url": url, "ok": False, "error": proc.stderr.strip()[:200]})
                continue
            data = json.loads(proc.stdout)
        except Exception as exc:
            channel_summaries.append({"channel_url": url, "ok": False, "error": str(exc)})
            continue

        ch_name = str(data.get("channel") or data.get("title") or url)
        entries = [e for e in (data.get("entries") or []) if isinstance(e, dict) and (e.get("view_count") or 0) > 0]
        if len(entries) < 3:
            channel_summaries.append({"channel": ch_name, "channel_url": url, "ok": True, "videos_scanned": len(entries), "median_views": 0, "outliers_found": 0})
            continue

        views_list = [int(e["view_count"]) for e in entries]
        median_views = max(1.0, float(statistics.median(views_list)))
        found_here = 0

        for e in entries:
            v = int(e.get("view_count") or 0)
            mult = round(v / median_views, 2)
            if mult >= min_multiplier:
                found_here += 1
                vid_id = e.get("id") or ""
                outliers.append({
                    "channel": ch_name,
                    "title": str(e.get("title") or "").strip(),
                    "video_id": vid_id,
                    "url": e.get("url") if str(e.get("url", "")).startswith("http") else f"https://www.youtube.com/watch?v={vid_id}",
                    "views": v,
                    "channel_median_views": int(median_views),
                    "multiplier": mult,
                    "duration_s": e.get("duration"),
                })

        channel_summaries.append({
            "channel": ch_name,
            "channel_url": url,
            "ok": True,
            "videos_scanned": len(entries),
            "median_views": int(median_views),
            "outliers_found": found_here,
        })

    outliers.sort(key=lambda x: (x["multiplier"], x["views"]), reverse=True)
    return {
        "ok": True,
        "min_multiplier": min_multiplier,
        "channels": channel_summaries,
        "outliers_count": len(outliers),
        "outliers": outliers,
    }


def bend_outlier_for_lbg(
    source_title: str,
    channel_name: str = "",
    multiplier: float = 3.0,
    niche_angle: str = "IA locale 0€, Homelab Proxmox/RTX 3060, Avatars 3D Blender/VRM et Agent autonome Gladys",
) -> dict[str, Any]:
    """Adapte (bending) un outlier vers la niche LBG Studios et construit la Triforce AVANT le script."""
    system = (
        "Tu es Gladys/Lia, stratège YouTube & ingénieure IA locale chez LBG Studios (@LBG-p8k). "
        "Applique strictement la méthode Triforce : Titre clair (<65 car, compréhensible à 12 ans, avec chiffre ou tension) "
        "+ Miniature (<= 5 mots, NE RÉPÈTE PAS le titre, coin bas-droit libre) "
        "+ Hook (<15s, zéro 'salut tout le monde', prouve la promesse + ouvre un open loop) "
        "+ 2 open loops de rétention + commentaire épinglé orienté boutique/affiliation. "
        "Réponds UNIQUEMENT en JSON valide."
    )
    prompt = (
        f"Outlier repéré ({multiplier}x la moyenne sur {channel_name or 'chaîne tech'}) : « {source_title} ».\n"
        f"Adapte (bending) ce concept pour notre spectateur cible : {niche_angle}.\n"
        'Retourne un JSON avec les clés : "title", "thumbnail_hook" (2-4 mots max), "thumbnail_sub" (2-3 mots max), '
        '"hook_15s" (2-3 phrases percutantes avec un open loop), "open_loops" (liste de 2-3 phrases), '
        '"why_it_works", "pinned_comment".'
    )
    gen = _call_gladys_json(prompt, system) or {}

    title = str(gen.get("title") or f"{source_title[:36].strip()} : 100% Local (0€)")[:65]
    thumb_hook = str(gen.get("thumbnail_hook") or "0€ CLOUD LOCAL")[:24].upper()
    thumb_sub = str(gen.get("thumbnail_sub") or "TEST RÉEL LAN")[:24].upper()
    hook_15s = str(
        gen.get("hook_15s")
        or f"Pourquoi payer un abonnement mensuel alors qu'on peut faire tourner ça en local à 0 € ? "
           f"Dans les prochaines minutes, je te montre nos vrais benchmarks sur notre lab LBG — et à la fin, le piège qui m'a coûté 3 heures."
    )
    open_loops = gen.get("open_loops")
    if not isinstance(open_loops, list) or not open_loops:
        open_loops = [
            "Garde bien ce chiffre de VRAM en tête : tu verras dans 4 minutes pourquoi il change complètement la donne.",
            "Avant la conclusion, je te montre la commande exacte qui divise la latence par deux sans changer de GPU.",
        ]
    pinned_comment = str(
        gen.get("pinned_comment")
        or f"Toutes nos ressources gratuites + {DEFAULT_SHOP_CTA} — Dis-moi ton GPU ou ton homelab en commentaire !"
    )

    audit = audit_packaging_checklist(
        title=title,
        thumbnail_hook=thumb_hook,
        thumbnail_sub=thumb_sub,
        hook_text=hook_15s,
        description=f"{DEFAULT_SHOP_CTA}\n\n{title}",
    )
    return {
        "ok": True,
        "source_outlier": source_title,
        "source_channel": channel_name,
        "source_multiplier": multiplier,
        "llm_source": gen.get("_llm_source", "deterministic_fallback"),
        "triforce": {
            "title": title,
            "thumbnail_hook": thumb_hook,
            "thumbnail_sub": thumb_sub,
            "hook_15s": hook_15s,
            "open_loops": [str(x) for x in open_loops[:3]],
            "pinned_comment": pinned_comment,
            "why_it_works": str(gen.get("why_it_works") or "Angle concret chiffré + souveraineté locale 0€."),
        },
        "packaging_audit": audit,
    }


def audit_packaging_checklist(
    title: str,
    thumbnail_hook: str,
    thumbnail_sub: str = "",
    hook_text: str = "",
    description: str = "",
) -> dict[str, Any]:
    """Audite un packaging YouTube selon les règles mobiles & conversion (Triforce + 0 doublon + CTA 1re ligne)."""
    checks: list[dict[str, Any]] = []
    score = 100

    # 1. Titre concis (<70 car)
    t_len = len(title.strip())
    ok_title = 15 <= t_len <= 70
    checks.append({"rule": "titre_concis_15_70_car", "ok": ok_title, "detail": f"{t_len} caractères"})
    if not ok_title:
        score -= 15

    # 2. Miniature <= 5 mots au total (lisibilité mobile 2 secondes)
    thumb_words = [w for w in re.findall(r"[A-Za-zÀ-ÿ0-9€%]+", f"{thumbnail_hook} {thumbnail_sub}") if w]
    ok_thumb_words = 1 <= len(thumb_words) <= 6
    checks.append({"rule": "miniature_courte_mobile", "ok": ok_thumb_words, "detail": f"{len(thumb_words)} mots (cible <= 5-6)"})
    if not ok_thumb_words:
        score -= 15

    # 3. Pas de répétition mot à mot entre titre et miniature
    title_tokens = {w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ0-9]{4,}", title)}
    thumb_tokens = {w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ0-9]{4,}", f"{thumbnail_hook} {thumbnail_sub}")}
    overlap = title_tokens & thumb_tokens
    ok_no_dup = len(overlap) <= 1
    checks.append({
        "rule": "miniature_complementaire_sans_doublon",
        "ok": ok_no_dup,
        "detail": "Aucun doublon" if not overlap else f"Mots communs : {', '.join(sorted(overlap))}",
    })
    if not ok_no_dup:
        score -= 15

    # 4. Présence d'un chiffre ou tension dans le packaging (+11% à +22% vues selon études CTR)
    has_number_or_tension = bool(
        re.search(r"\d|0€|erreur|piège|attention|gratuit|vs\b|stop|pourquoi", f"{title} {thumbnail_hook}", flags=re.IGNORECASE)
    )
    checks.append({"rule": "chiffre_ou_tension_ctr", "ok": has_number_or_tension, "detail": "Chiffre/tension détecté" if has_number_or_tension else "Ajouter un chiffre ou contraste clair"})
    if not has_number_or_tension:
        score -= 10

    # 5. Hook sans intro molle ("salut tout le monde")
    h_low = hook_text.lower().strip()
    bad_opener = next((b for b in BANNED_HOOK_OPENERS if b in h_low), None)
    ok_hook = (not bad_opener) and (len(hook_text.split()) >= 10 if hook_text else True)
    checks.append({
        "rule": "hook_direct_sans_intro_molle",
        "ok": ok_hook,
        "detail": f"Formule molle détectée: '{bad_opener}'" if bad_opener else "Hook direct validé",
    })
    if not ok_hook:
        score -= 20

    # 6. Présence d'un Open Loop dans le hook
    has_open_loop = bool(
        re.search(r"plus tard|à la fin|dans \d+ min|garde.*tête|je te montre|tu verras|piège|secret|résultat", h_low)
    ) if hook_text else False
    checks.append({
        "rule": "open_loop_retention",
        "ok": has_open_loop,
        "detail": "Open loop présent" if has_open_loop else "Ouvrir une boucle de curiosité dès le hook",
    })
    if not has_open_loop:
        score -= 10

    # 7. Lien boutique / affiliation dans les 2 premières lignes de description
    top_lines = "\n".join(description.splitlines()[:3]) if description else ""
    has_top_cta = ("http://" in top_lines) or ("https://" in top_lines)
    checks.append({
        "rule": "cta_liens_premiere_ligne",
        "ok": has_top_cta,
        "detail": "Lien CTA en tête de description" if has_top_cta else "Placer le lien boutique/affiliation dès la 1re ligne",
    })
    if not has_top_cta:
        score -= 15

    # Rappel visuel systématique
    checks.append({
        "rule": "coin_bas_droit_miniature_libre",
        "ok": True,
        "detail": "Réserver le coin bas-droit (badge durée YouTube) + tester à 25% taille (test 2 secondes)",
    })

    return {
        "score": max(0, score),
        "ready_to_publish": score >= 75,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# 21 Formules de Hooks éprouvées + Hook Scorer + /yt-retention + /yt-plan
# (Inspiré de youtube-agent-skill MIT, 100 % local 0 € pour Gladys)
# ---------------------------------------------------------------------------

HOOK_FORMULAS_21: list[dict[str, str]] = [
    {"id": "H01", "category": "contraste", "name": "Mythe vs Réalité", "template": "Tout le monde te dit de faire [X]… voici pourquoi nos benchmarks prouvent exactement l'inverse."},
    {"id": "H02", "category": "preuve", "name": "Chiffre Choc Immédiat", "template": "[Chiffre mesuré] sur [matériel modeste] à 0 € cloud — et le réglage qui fait ×10 prend 30 secondes."},
    {"id": "H03", "category": "erreur", "name": "L'Erreur Silencieuse", "template": "Si ton [système/IA] rame, ce n'est pas ton GPU : c'est cette seule option que 90 % des gens oublient."},
    {"id": "H04", "category": "defi", "name": "Défi Contraint", "template": "J'ai essayé de faire tourner [tâche lourde] avec seulement [contrainte budget/VRAM] — voici ce qui a tenu… et ce qui a cassé."},
    {"id": "H05", "category": "secret", "name": "Mécanisme Caché", "template": "Derrière [outil populaire], il existe une astuce open-source presque inconnue qui remplace un abonnement à 60 €/mois."},
    {"id": "H06", "category": "histoire", "name": "In Media Res (Crash)", "template": "Hier soir à 23h, mon serveur a saturé à 99,98 % de swap — ce que j'ai trouvé dans les logs va t'éviter la même panne."},
    {"id": "H07", "category": "contraste", "name": "Comparatif Brut", "template": "[Option A chère] contre [Option B 0 €] : on a chronométré les deux sur la même tâche, et le vainqueur surprend."},
    {"id": "H08", "category": "preuve", "name": "Démonstration Avant Explication", "template": "Regarde ce rendu 3D/IA tourner en direct sur mon écran : zéro API payante, et je te donne le script exact juste après."},
    {"id": "H09", "category": "erreur", "name": "Stop Avant d'Acheter", "template": "N'achète surtout pas [matériel/abonnement] avant d'avoir vu ce seul tableau mémoire vs bande passante."},
    {"id": "H10", "category": "secret", "name": "Le Raccourci d'Ingénieur", "template": "La plupart des créateurs passent 4 heures sur [tâche] ; notre agent local le boucle en 90 secondes grâce à ce pipeline."},
    {"id": "H11", "category": "curiosite", "name": "Question Polarisée", "template": "Peut-on vraiment remplacer [outil star payant] par une machine locale à 150 € ? On ne va pas deviner, on va mesurer."},
    {"id": "H12", "category": "histoire", "name": "Le Coût Caché", "template": "Cette petite erreur m'a coûté [temps/ressources] en production — garde ce détail en tête jusqu'à la minute 5."},
    {"id": "H13", "category": "defi", "name": "Test Extrême", "template": "On pousse [modèle/GPU] dans ses pires retranchements : [cas extrême] — et un seul réglage l'empêche de planter."},
    {"id": "H14", "category": "preuve", "name": "Avant / Après Radical", "template": "À gauche, [ancien résultat lent/moche]. À droite, le même matériel après 1 seul changement de config."},
    {"id": "H15", "category": "curiosite", "name": "Open Loop Liste Courte", "template": "Il y a 3 leviers pour [résultat], mais le troisième est celui qui fait 80 % du gain — je le garde pour la fin."},
    {"id": "H16", "category": "contraste", "name": "L'Inversion de Paradigme", "template": "Arrête d'essayer de [méthode classique] : si tu inverses l'ordre de ces 2 étapes, tout devient trivial."},
    {"id": "H17", "category": "secret", "name": "Coulisses Réelles", "template": "Personne ne montre vraiment ce qui tourne sous le capot d'un [agent IA / MMO / studio] : je t'ouvre notre repo en direct."},
    {"id": "H18", "category": "erreur", "name": "Le Piège du Débutant", "template": "Pourquoi 95 % des projets [niche] s'effondrent au bout de 3 semaines — et les 4 garde-fous qu'on a codés."},
    {"id": "H19", "category": "preuve", "name": "Calcul de Rentabilité", "template": "En 12 mois, [abonnement/API] te coûte [montant €]. Voici exactement comment amortir ton lab local en 90 jours."},
    {"id": "H20", "category": "curiosite", "name": "Prédiction / Alerte 2027", "template": "Les règles changent bientôt sur [plateforme/écosystème] : ceux qui continuent comme avant vont se faire bloquer."},
    {"id": "H21", "category": "histoire", "name": "Twist Visuel Immédiat", "template": "[Action choc visuelle à 0:00 sans blabla] -> tension en 3 secondes -> résolution inattendue qui force le replay."},
]


def score_hook(hook_text: str) -> dict[str, Any]:
    """Note un hook sur 100 (durée orale <= 15s, zéro intro molle, tension, preuve, open loop, punch)."""
    clean = (hook_text or "").strip()
    words = re.findall(r"[A-Za-zÀ-ÿ0-9€%'-]+", clean)
    word_count = len(words)
    est_seconds = round(word_count / 2.6, 1)  # ~156 mots/min rythme YouTube dynamique

    low = clean.lower()
    checks: list[dict[str, Any]] = []
    score = 100

    bad_opener = next((b for b in BANNED_HOOK_OPENERS if b in low), None)
    ok_no_fluff = bad_opener is None
    checks.append({"criterion": "zero_intro_molle", "ok": ok_no_fluff, "detail": f"Banni: '{bad_opener}'" if bad_opener else "Ouverture directe"})
    if not ok_no_fluff:
        score -= 25

    ok_duration = 12 <= word_count <= 48
    checks.append({"criterion": "duree_cible_5_18s", "ok": ok_duration, "detail": f"{word_count} mots (~{est_seconds}s)"})
    if not ok_duration:
        score -= 20 if word_count > 60 or word_count < 8 else 10

    has_number_or_contrast = bool(
        re.search(r"\d|0\s*€|%|×|x\d|vs\b|jamais|erreur|piège|secret|pourquoi|gratuit|stop|inverse", low)
    )
    checks.append({"criterion": "tension_ou_chiffre", "ok": has_number_or_contrast, "detail": "Présent" if has_number_or_contrast else "Ajouter chiffre, contraste ou tension"})
    if not has_number_or_contrast:
        score -= 15

    has_open_loop = bool(
        re.search(r"\?|voici|garde.*tête|à la fin|juste après|tu verras|minute|piège|ce qui a|mais |et pourtant", low)
    )
    checks.append({"criterion": "open_loop_curiosite", "ok": has_open_loop, "detail": "Boucle ouverte détectée" if has_open_loop else "Ouvrir une question ou promesse différée"})
    if not has_open_loop:
        score -= 15

    sentences = [s.strip() for s in re.split(r"[.!?]+", clean) if s.strip()]
    first_sent_words = len(sentences[0].split()) if sentences else word_count
    ok_punch = first_sent_words <= 22
    checks.append({"criterion": "premiere_phrase_courte", "ok": ok_punch, "detail": f"{first_sent_words} mots sur la 1re phrase (cible <= 22)"})
    if not ok_punch:
        score -= 10

    has_you = bool(re.search(r"\b(tu|ton|ta|tes|toi|vous|votre|vos)\b", low))
    checks.append({"criterion": "adresse_directe_spectateur", "ok": has_you, "detail": "Tutoiement/adresse directe OK" if has_you else "Impliquer directement le spectateur ('tu/ton')"})
    if not has_you:
        score -= 10

    final_score = max(0, score)
    grade = "A+" if final_score >= 90 else ("A" if final_score >= 80 else ("B" if final_score >= 65 else "C"))
    return {
        "ok": True,
        "score": final_score,
        "grade": grade,
        "word_count": word_count,
        "estimated_seconds": est_seconds,
        "checks": checks,
    }


def generate_hook_variants(topic: str, count: int = 3) -> dict[str, Any]:
    """Génère `count` variantes de hooks basées sur les 21 formules via Gladys Turbo .10 et les classe par score."""
    n = max(1, min(6, int(count)))
    selected = [HOOK_FORMULAS_21[i % len(HOOK_FORMULAS_21)] for i in (1, 2, 6, 3, 7, 14)[:n]]
    formulas_desc = "\n".join(f"- {f['id']} ({f['name']}): {f['template']}" for f in selected)

    system = (
        "Tu es Gladys/Lia (LBG Studios). Rédige des hooks YouTube francophones ultra percutants (20 à 40 mots max, "
        "~10-15 secondes à l'oral, zéro 'salut tout le monde', tutoiement, chiffre/tension + open loop). "
        "Réponds UNIQUEMENT en JSON valide."
    )
    prompt = (
        f"Sujet : « {topic} ».\n"
        f"Génère {n} hooks distincts en suivant exactement ces formules :\n{formulas_desc}\n"
        'Retourne un JSON : {"hooks": [{"formula_id": "H02", "formula_name": "...", "hook": "..."}]}'
    )
    gen = _call_gladys_json(prompt, system) or {}
    raw_hooks = gen.get("hooks") if isinstance(gen.get("hooks"), list) else []

    scored: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_hooks[:n]):
        if not isinstance(item, dict) or not str(item.get("hook") or "").strip():
            continue
        txt = str(item["hook"]).strip()
        sc = score_hook(txt)
        scored.append({
            "formula_id": str(item.get("formula_id") or selected[idx % len(selected)]["id"]),
            "formula_name": str(item.get("formula_name") or selected[idx % len(selected)]["name"]),
            "hook": txt,
            "score": sc["score"],
            "grade": sc["grade"],
            "estimated_seconds": sc["estimated_seconds"],
            "checks": sc["checks"],
        })

    if not scored:
        # Fallback déterministe propre sur 3 formules clés
        fallbacks = [
            ("H02", "Chiffre Choc Immédiat", f"0 € d'abonnement cloud pour {topic} : on a mesuré les vrais chiffres en local, et un seul réglage double le débit — garde-le en tête jusqu'au bout."),
            ("H03", "L'Erreur Silencieuse", f"Si tu galères sur {topic}, ce n'est pas ton matériel : 90 % des configs tombent dans le même piège. Voici comment on l'a corrigé en 2 minutes."),
            ("H07", "Comparatif Brut", f"Solution payante contre notre setup 100 % local sur {topic} : on a chronométré les deux en direct, et le résultat final va te surprendre."),
        ][:n]
        for fid, fname, txt in fallbacks:
            sc = score_hook(txt)
            scored.append({
                "formula_id": fid,
                "formula_name": fname,
                "hook": txt,
                "score": sc["score"],
                "grade": sc["grade"],
                "estimated_seconds": sc["estimated_seconds"],
                "checks": sc["checks"],
            })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return {
        "ok": True,
        "topic": topic,
        "llm_source": gen.get("_llm_source", "deterministic_fallback"),
        "best_hook": scored[0],
        "variants": scored,
    }


def _parse_float_loose(val: str) -> float | None:
    s = (val or "").strip().replace("%", "").replace(",", ".").replace("\xa0", "")
    if not s:
        return None
    if ":" in s:
        parts = s.split(":")
        try:
            if len(parts) == 2:
                return float(int(parts[0]) * 60 + float(parts[1]))
            if len(parts) == 3:
                return float(int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]))
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def analyze_retention_csv(csv_path: Path, drop_threshold_pts: float = 4.5) -> dict[str, Any]:
    """Analyse un export CSV de rétention YouTube Studio (/yt-retention) et pointe les chutes exactes."""
    if not csv_path.is_file():
        return {"ok": False, "error": f"Fichier CSV introuvable : {csv_path}"}

    text = csv_path.read_text(encoding="utf-8-sig", errors="replace")
    sample = "\n".join(text.splitlines()[:5])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except Exception:
        dialect = csv.excel

    rows = list(csv.DictReader(text.splitlines(), dialect=dialect))
    if not rows:
        return {"ok": False, "error": "CSV vide ou sans en-têtes"}

    headers = list(rows[0].keys())
    time_col = next(
        (h for h in headers if any(k in (h or "").lower() for k in ("time", "second", "dur", "position", "elapsed", "%", "horodat"))),
        headers[0],
    )
    ret_col = next(
        (h for h in headers if h != time_col and any(k in (h or "").lower() for k in ("retent", "audience", "watch", "view", "pourcent", "pct"))),
        headers[1] if len(headers) > 1 else headers[0],
    )

    points: list[tuple[str, float, float]] = []  # (raw_label, x_val, retention_pct)
    for r in rows:
        raw_t = str(r.get(time_col) or "").strip()
        x = _parse_float_loose(raw_t)
        y = _parse_float_loose(str(r.get(ret_col) or ""))
        if x is not None and y is not None:
            if y <= 1.05 and max((_parse_float_loose(str(rr.get(ret_col) or "")) or 0.0) for rr in rows[:10]) <= 1.05:
                y *= 100.0
            points.append((raw_t, x, round(y, 2)))

    if len(points) < 3:
        return {"ok": False, "error": f"Pas assez de points numériques trouvés (colonnes détectées: {time_col!r}, {ret_col!r})"}

    max_x = max(p[1] for p in points)
    is_seconds = max_x > 100.5 or any(":" in p[0] for p in points)
    avg_ret = round(statistics.mean(p[2] for p in points), 1)
    end_ret = points[-1][2]

    # Hook hold : à 30s si horodatage en secondes, sinon à ~10% de la vidéo
    target_hook_x = 30.0 if is_seconds else 10.0
    hook_point = min(points, key=lambda p: abs(p[1] - target_hook_x))
    hook_hold_pct = hook_point[2]

    drops: list[dict[str, Any]] = []
    for i in range(1, len(points)):
        prev_lbl, prev_x, prev_y = points[i - 1]
        cur_lbl, cur_x, cur_y = points[i]
        delta = round(prev_y - cur_y, 2)
        if delta >= drop_threshold_pts:
            rel_pos = cur_x / max(1.0, max_x)
            if rel_pos <= 0.12:
                cause = "Décrochage Hook/Intro (promesse trop lente ou formule molle)"
            elif rel_pos >= 0.85:
                cause = "Décrochage Outro (CTA ou conclusion annoncée trop tôt)"
            else:
                cause = "Creux de rétention milieu de vidéo (digression, manque de relance visuelle ou open loop non tenu)"
            drops.append({
                "from": prev_lbl,
                "to": cur_lbl,
                "drop_points": delta,
                "retention_before": prev_y,
                "retention_after": cur_y,
                "diagnosis": cause,
            })

    drops.sort(key=lambda d: d["drop_points"], reverse=True)
    actions: list[str] = []
    if hook_hold_pct < 65.0:
        actions.append(f"Priorité n°1 — Hook faible ({hook_hold_pct}% à {hook_point[0]}) : couper l'intro à <12s et tester une formule H02/H07/H14.")
    else:
        actions.append(f"Hook solide ({hook_hold_pct}% à {hook_point[0]}) : conserver ce rythme d'entrée.")
    if drops:
        top = drops[0]
        actions.append(f"Corriger la plus grosse chute (-{top['drop_points']} pts entre {top['from']} et {top['to']}) : {top['diagnosis']}.")
    if avg_ret < 40.0:
        actions.append(f"Rétention moyenne ({avg_ret}%) perfectible : insérer un open loop toutes les 90s et varier le layout visuel toutes les 20-30s.")
    else:
        actions.append(f"Rétention moyenne saine ({avg_ret}%), fin de vidéo à {end_ret}%.")

    return {
        "ok": True,
        "file": str(csv_path),
        "points_analyzed": len(points),
        "axis_unit": "seconds" if is_seconds else "percent",
        "avg_retention_pct": avg_ret,
        "hook_hold_at": hook_point[0],
        "hook_hold_pct": hook_hold_pct,
        "end_retention_pct": end_ret,
        "drops_count": len(drops),
        "top_drops": drops[:8],
        "action_plan": actions,
    }


def build_monthly_content_plan(
    hours_per_week: float = 4.0,
    weeks: int = 4,
    include_shop_packs: bool = True,
    include_micro_sketches: bool = True,
    backlog_path: Path | None = None,
) -> dict[str, Any]:
    """Génère un calendrier éditorial réaliste sur 1 mois (/yt-plan) synchronisé sur longform_backlog.json + Packs 3D + Micro-Sketches 25s."""
    bpath = backlog_path or (Path(__file__).resolve().parent / "longform_backlog.json")
    pending_longforms: list[dict[str, Any]] = []
    if bpath.is_file():
        try:
            raw = json.loads(bpath.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                pending_longforms = [x for x in raw if isinstance(x, dict) and x.get("status") != "published"]
        except Exception:
            pass

    start_date = datetime.date.today()
    # Aligner sur le prochain lundi (ou aujourd'hui si lundi)
    days_to_mon = (7 - start_date.weekday()) % 7
    week1_mon = start_date + datetime.timedelta(days=days_to_mon)

    sketch_themes = [
        "Elle a activé la MAUVAISE relique du désert... (Nova Valkyrie vs mini-drone — 0 dialogue, twist final)",
        "N'achète JAMAIS un katana cyber en promo... (Kael Ronin — 0 dialogue, twist)",
        "Il a ouvert le MAUVAIS coffre du donjon... (Shade Demon dans Lost Heaven — comédie)",
        "Une IA répare un serveur Homelab à 3h du matin (Lia calme un R720 — slapstick sci-fi)",
        "Elle a invoqué le MAUVAIS familier... (Lyra Archmage — twist 3s)",
        "Ce miroir holographique est complètement buggé... (Nyx & Mia — replay loop)",
        "Le GPU introuvable dans les dunes de Scrapaltai (Kaelen — twist)",
        "Il a dérangé le MAUVAIS PNJ de la taverne... (façon Dark Skuls)",
    ]
    pack_themes = ["dark_scifi", "royal_fantasy", "cyber_fantasy", "neon_ronin", "arcane_void", "desert_nomad", "mecha_pilot", "shadow_guild"]

    schedule: list[dict[str, Any]] = []
    md_lines = [
        f"# Planning Éditorial LBG Studios — {weeks} Semaines ({hours_per_week:.1f} h/semaine)",
        "",
        f"Généré le {start_date.isoformat()} · Rythme calibré sur l'automatisation Gladys (0 € Cloud).",
        "",
    ]

    long_idx = 0
    sketch_idx = 0
    pack_idx = 0
    for w in range(max(1, min(12, weeks))):
        w_mon = week1_mon + datetime.timedelta(days=7 * w)
        md_lines.append(f"## Semaine {w + 1} (à partir du {w_mon.isoformat()})")
        week_items: list[dict[str, Any]] = []

        # Lundi / Dimanche : 1 Vidéo Longue 16:9 (>8 min YPP) si >= 3h/semaine (ou 1/2 semaines si <3h)
        if hours_per_week >= 3.0 or (w % 2 == 0):
            lf = pending_longforms[long_idx] if long_idx < len(pending_longforms) else None
            long_idx += 1
            lf_date = (w_mon + datetime.timedelta(days=3)).isoformat()  # Jeudi 18h
            topic = lf["topic"] if lf else f"Épisode Outlier Bending #{w + 1} (scanner via youtube_outliers_packaging.py scan)"
            mins = lf.get("minutes", 8.5) if lf else 8.5
            item = {
                "week": w + 1,
                "date": lf_date,
                "day": "Jeudi",
                "format": "longform_16x9",
                "title_or_topic": topic,
                "target_minutes": mins,
                "human_effort_min": 45,
                "automation": "longform_bot.py + audit Triforce + hook scorer",
            }
            week_items.append(item)
            md_lines.append(f"- **{lf_date} (Jeudi) · Vidéo Longue 16:9 ({mins} min)** : {topic} *(~45 min humain)*")

        # Mardi & Vendredi : Packs Boutique 3D CC0 + Shorts promo auto (cron bi-hebdo existant)
        if include_shop_packs:
            for offset, day_lbl in ((1, "Mardi"), (4, "Vendredi")):
                p_date = (w_mon + datetime.timedelta(days=offset)).isoformat()
                theme = pack_themes[pack_idx % len(pack_themes)]
                pack_idx += 1
                item = {
                    "week": w + 1,
                    "date": p_date,
                    "day": day_lbl,
                    "format": "shop_pack_promo_short",
                    "title_or_topic": f"Pack Boutique 3D CC0 ({theme}) + Turntable 360° + Short Promo 15s",
                    "human_effort_min": 10,
                    "automation": "cron_biweekly_avatar_packs.py + butler itch.io + YT Shorts/TikTok",
                }
                week_items.append(item)
                md_lines.append(f"- **{p_date} ({day_lbl}) · Pack 3D + Short Promo** : `{theme}` *(~10 min vérif Gumroad)*")

        # Mercredi & Dimanche : Micro-Sketches 25s internationaux (sans dialogue, twist, audience mondiale)
        if include_micro_sketches:
            slots = ((2, "Mercredi"), (6, "Dimanche")) if hours_per_week >= 3.5 else ((6, "Dimanche"),)
            for offset, day_lbl in slots:
                s_date = (w_mon + datetime.timedelta(days=offset)).isoformat()
                st = sketch_themes[sketch_idx % len(sketch_themes)]
                sketch_idx += 1
                item = {
                    "week": w + 1,
                    "date": s_date,
                    "day": day_lbl,
                    "format": "micro_sketch_25s_global",
                    "title_or_topic": st,
                    "human_effort_min": 20,
                    "automation": "micro_sketch_builder.py -> Turntable 360° + Wan VACE/LTX-2 (.10)",
                }
                week_items.append(item)
                md_lines.append(f"- **{s_date} ({day_lbl}) · Micro-Sketch 25s Global (0 dialogue)** : {st} *(~20 min)*")

        schedule.extend(week_items)
        md_lines.append("")

    total_effort_h = round(sum(x["human_effort_min"] for x in schedule) / 60.0, 1)
    return {
        "ok": True,
        "weeks": weeks,
        "hours_per_week_budget": hours_per_week,
        "estimated_total_human_hours": total_effort_h,
        "estimated_hours_per_week": round(total_effort_h / max(1, weeks), 2),
        "total_deliverables": len(schedule),
        "schedule": schedule,
        "markdown": "\n".join(md_lines),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Outils YouTube Outliers, 21 Hooks, Rétention, Planning & Packaging (LBG Studios)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="Détecte les vidéos outliers (>= x3 médiane) sur des chaînes de veille")
    p_scan.add_argument("--channels", nargs="*", default=None, help="URLs de chaînes YouTube (/videos)")
    p_scan.add_argument("--min-mult", type=float, default=3.0)
    p_scan.add_argument("--max-videos", type=int, default=20)
    p_scan.add_argument("--out", type=Path, default=None, help="Sauvegarde optionnelle du rapport JSON")

    p_bend = sub.add_parser("bend", help="Adapte (bending) un titre outlier vers LBG Studios avec Triforce complète")
    p_bend.add_argument("--title", required=True)
    p_bend.add_argument("--channel", default="")
    p_bend.add_argument("--mult", type=float, default=3.0)

    p_audit = sub.add_parser("audit", help="Audite un packaging YouTube (Triforce + mobile + CTA)")
    p_audit.add_argument("--title", required=True)
    p_audit.add_argument("--thumb-hook", required=True)
    p_audit.add_argument("--thumb-sub", default="")
    p_audit.add_argument("--hook", default="")
    p_audit.add_argument("--description", default="")

    p_hooks = sub.add_parser("hooks", help="Génère des variantes de hooks depuis les 21 formules et les score via Gladys")
    p_hooks.add_argument("--topic", default="", help="Sujet de la vidéo (vide = liste les 21 formules)")
    p_hooks.add_argument("--count", type=int, default=3)

    p_sh = sub.add_parser("score-hook", help="Score un hook existant sur 100")
    p_sh.add_argument("--hook", required=True)

    p_ret = sub.add_parser("retention", help="Analyse un CSV de rétention YouTube Studio (/yt-retention)")
    p_ret.add_argument("--csv", type=Path, required=True)
    p_ret.add_argument("--drop-threshold", type=float, default=4.5)

    p_plan = sub.add_parser("plan", help="Génère un planning éditorial sur 4 semaines (/yt-plan)")
    p_plan.add_argument("--hours-per-week", type=float, default=4.0)
    p_plan.add_argument("--weeks", type=int, default=4)
    p_plan.add_argument("--out-md", type=Path, default=None)

    args = parser.parse_args()
    if args.cmd == "scan":
        res = scan_channel_outliers(
            channel_urls=args.channels,
            min_multiplier=args.min_mult,
            max_videos_per_channel=args.max_videos,
        )
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif args.cmd == "bend":
        res = bend_outlier_for_lbg(args.title, channel_name=args.channel, multiplier=args.mult)
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif args.cmd == "audit":
        res = audit_packaging_checklist(
            title=args.title,
            thumbnail_hook=args.thumb_hook,
            thumbnail_sub=args.thumb_sub,
            hook_text=args.hook,
            description=args.description,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif args.cmd == "hooks":
        if not args.topic.strip():
            print(json.dumps({"ok": True, "count": len(HOOK_FORMULAS_21), "formulas": HOOK_FORMULAS_21}, indent=2, ensure_ascii=False))
        else:
            res = generate_hook_variants(args.topic.strip(), count=args.count)
            print(json.dumps(res, indent=2, ensure_ascii=False))
    elif args.cmd == "score-hook":
        print(json.dumps(score_hook(args.hook), indent=2, ensure_ascii=False))
    elif args.cmd == "retention":
        print(json.dumps(analyze_retention_csv(args.csv, drop_threshold_pts=args.drop_threshold), indent=2, ensure_ascii=False))
    elif args.cmd == "plan":
        res = build_monthly_content_plan(hours_per_week=args.hours_per_week, weeks=args.weeks)
        if args.out_md:
            args.out_md.parent.mkdir(parents=True, exist_ok=True)
            args.out_md.write_text(res["markdown"], encoding="utf-8")
        print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
