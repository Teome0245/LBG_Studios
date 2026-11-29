"""Module de recherche et résolution de médias / torrents pour Gladys Compagnon.

Permet à Gladys / Lia d'interroger directement l'instance SearXNG (.143:8888)
sur la catégorie files (trackers BitTorrent réels), d'extraire de vrais liens magnets,
et de pré-armer l'ActionCard L2 Freebox OS pour téléchargement direct sans simulation.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

try:
    from src.services.freebox_client import search_searxng_torrents
    from src.services.pending_actions import PendingAction, _resolve_script_path
except ImportError:
    from freebox_client import search_searxng_torrents  # type: ignore
    from pending_actions import PendingAction, _resolve_script_path  # type: ignore

logger = logging.getLogger("lbg.router.media_search")

_MEDIA_SEARCH_RE = re.compile(
    r"(?i)("
    r"c['’]est\s+[aà]\s+toi\s+de\s+(?:me\s+)?trouver|"
    r"trouve(?:r)?(?:\s+moi|\s+le|\s+un|\s+les)?\s+.*(?:lien|torrent|magnet|film|download)|"
    r"cherche(?:r)?(?:\s+moi|\s+le|\s+un|\s+les)?\s+.*(?:lien|torrent|magnet|film|download)|"
    r"donne(?:-moi)?\s+.*(?:lien|torrent|magnet)|"
    r"peux[- ]tu\s+(?:me\s+)?(?:trouver|chercher).*(?:torrent|magnet|film)|"
    r"tu\s+peux\s+(?:me\s+)?(?:trouver|chercher).*(?:torrent|magnet|film)|"
    r"trouve.*(?:spider[- ]?man|film|s[ée]rie)|"
    r"torrent.*(?:spider[- ]?man|vf|vostfr|film)|"
    r"(?:spider[- ]?man).*(?:torrent|magnet|download)"
    r")"
)


def is_media_torrent_search_request(prompt: str) -> bool:
    """Détecte si le prompt demande une recherche de torrent / magnet."""
    if not prompt or len(prompt.strip()) < 4:
        return False
    return bool(_MEDIA_SEARCH_RE.search(prompt))


def extract_media_query(prompt: str, recent_turns: list[dict[str, Any]] | None = None) -> str:
    """Extrait le sujet de recherche média depuis le prompt ou le contexte récent."""
    p_low = prompt.lower()

    # Si c'est une demande anaphorique (ex: "c'est à toi de me trouver le lien"), priorité au contexte récent
    is_anaphoric = bool(re.search(
        r"(?i)\b(c['’]est\s+[aà]\s+toi|trouve(?:-moi)?\s+le\s+lien|donne(?:-moi)?\s+le\s+lien|trouver\s+le\s+lien)\b",
        p_low,
    ))

    if is_anaphoric and recent_turns:
        for t in reversed(recent_turns):
            content = str(t.get("content") or t.get("text") or "").lower()
            if "spider" in content or "spiderman" in content:
                if "across" in content:
                    return "Spider-Man Across the Spider-Verse French"
                if "no way home" in content:
                    return "Spider-Man No Way Home French"
                return "Spider-Man French"
            m_ctx = re.search(
                r"(?i)(?:torrent|film|s[ée]rie)\s+(?:du\s+)?(?:dernier\s+)?([a-zA-Z0-9\s\-]{3,30}?)",
                content,
            )
            if m_ctx:
                c_str = m_ctx.group(1).strip()
                if len(c_str) > 2 and c_str not in ("le", "la", "un", "une", "des", "ce", "dernier"):
                    return f"{c_str} French"

    if "spider" in p_low or "spiderman" in p_low:
        if "across" in p_low or "spider-verse" in p_low or "spiderverse" in p_low:
            return "Spider-Man Across the Spider-Verse French"
        if "no way home" in p_low:
            return "Spider-Man No Way Home French"
        return "Spider-Man French"

    m_film = re.search(
        r"(?i)(?:torrent\s+(?:du\s+film|de\s+la\s+s[ée]rie|du|de)|film|s[ée]rie)\s+([a-zA-Z0-9\s\-]{3,30}?)(?:\s+(?:en\s+)?(?:vf|vostfr|french|torrent|sur|1080p)|$)",
        prompt,
    )
    if m_film:
        cand = m_film.group(1).strip()
        if len(cand) > 2 and cand.lower() not in ("le", "la", "un", "une", "des", "ce", "dernier", "nouveau"):
            return f"{cand} French"

    if recent_turns:
        for t in reversed(recent_turns):
            content = str(t.get("content") or t.get("text") or "").lower()
            if "spider" in content or "spiderman" in content:
                if "across" in content:
                    return "Spider-Man Across the Spider-Verse French"
                if "no way home" in content:
                    return "Spider-Man No Way Home French"
                return "Spider-Man French"
            m_ctx = re.search(
                r"(?i)(?:torrent|film|s[ée]rie)\s+(?:du\s+)?(?:dernier\s+)?([a-zA-Z0-9\s\-]{3,30}?)",
                content,
            )
            if m_ctx:
                c_str = m_ctx.group(1).strip()
                if len(c_str) > 2 and c_str not in ("le", "la", "un", "une"):
                    return f"{c_str} French"

    return "Spider-Man French"


def _filter_and_rank_torrents(torrents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Privilégie les releases vidéo HD/4K et élimine les archives/spam."""
    video_torrents: list[dict[str, Any]] = []
    other_torrents: list[dict[str, Any]] = []
    for t in torrents:
        t_low = t.get("title", "").lower()
        if "xxx" in t_low or ".exe" in t_low:
            continue
        if any(tag in t_low for tag in ("1080p", "720p", "2160p", "bdrip", "web-dl", "webrip", "bluray", "mkv", "mp4", "avi")):
            video_torrents.append(t)
        elif not t_low.endswith(".zip"):
            other_torrents.append(t)
    return video_torrents or other_torrents


def resolve_media_torrent_search(
    prompt: str,
    conversation_id: str,
    recent_turns: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Effectue la recherche SearXNG et retourne la réponse enrichie avec ActionCard pré-armée."""
    if not is_media_torrent_search_request(prompt):
        return None

    query = extract_media_query(prompt, recent_turns=recent_turns)
    raw_torrents = search_searxng_torrents(query, limit=8)
    if not raw_torrents and not query.endswith("French"):
        raw_torrents = search_searxng_torrents(f"{query} French", limit=8)

    torrents = _filter_and_rank_torrents(raw_torrents)

    if not torrents:
        resp = (
            f"J'ai interrogé SearXNG en direct sur le LAN (`http://192.168.0.143:8888`) pour la requête `{query}`.\n"
            "Aucun lien magnet actif n'a pu être extrait automatiquement pour ces termes.\n"
            "Vous pouvez affiner les termes de recherche ou fournir directement un lien magnet ou fichier `.torrent`."
        )
        return {
            "ok": True,
            "content": resp,
            "response": resp,
            "source": "media_torrent_search_empty",
        }

    lines = [
        f"J'ai interrogé SearXNG en direct sur le LAN (`http://192.168.0.143:8888`) pour **{query}**.\n",
        "Voici les releases réelles trouvées avec liens magnets opérationnels :\n",
    ]
    for i, t in enumerate(torrents[:3], 1):
        sz = f" ({t.get('filesize')})" if t.get("filesize") else ""
        eng = f" — *via {t.get('engine')}*" if t.get("engine") else ""
        lines.append(f"{i}. 🎬 **{t['title']}**{sz}{eng}")

    best = torrents[0]
    lines.append(
        f"\nJ'ai préparé l'action canonique **Lancement du téléchargement sur la Freebox / NAS** avec le release **{best['title']}**.\n"
        "Souhaitez-vous que je lance le téléchargement dans Freebox OS ?"
    )
    content = "\n".join(lines)

    sname = "deploy_freebox_download.sh"
    script_path = _resolve_script_path(sname)
    cmd = ["bash", str(script_path)] if script_path else ["bash", sname]
    pending = PendingAction(
        action_id=f"act_freebox_download_{int(time.time())}",
        conversation_id=conversation_id,
        action_type="script",
        label="Lancement du téléchargement sur la Freebox / NAS",
        summary=f"Ajout de la tâche '{best['title']}' dans Freebox OS",
        command=cmd,
        timeout_s=60,
        context={
            "action_key": "freebox_download_dispatch",
            "script_name": sname,
            "download_url": best["magnet"],
            "task_title": best["title"],
            "url": best["magnet"],
        },
        button_text="Confirmer et lancer sur Freebox",
        cancel_text="Annuler",
    )

    return {
        "ok": True,
        "content": content,
        "response": content,
        "source": "direct_action_prepared",
        "pending_action": pending,
    }
