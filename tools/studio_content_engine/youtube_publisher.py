"""youtube_publisher.py — Module de publication automatique YouTube Shorts (@LBG-p8k).

Utilise l'API officielle Google YouTube Data API v3 (0 €).
- Upload vidéo MP4 1080x1920 (format Shorts automatique grâce à la durée < 60s et au ratio 9:16).
- Gestion du snippet (titre, description avec hashtags #Shorts, tags, catégorie Tech).
- Gestion du statut de confidentialité (public, non répertorié ou privé).
- OAuth 2.0 avec persistance du refresh token dans token.json.

Configuration requise :
  Déposer le fichier client_secret.json obtenu depuis Google Cloud Console dans :
  tools/studio_content_engine/config/client_secret.json
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import sys
import time
import wsgiref.simple_server
from pathlib import Path
from typing import Any

import httpx
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import (
    InstalledAppFlow,
    _RedirectWSGIApp,
    _WSGIRequestHandler,
)
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger("youtube_publisher")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

CONFIG_DIR = Path(__file__).resolve().parent / "config"
CLIENT_SECRET_FILE = CONFIG_DIR / "client_secret.json"
TOKEN_FILE = CONFIG_DIR / "youtube_token.json"
AUTH_ALERT_STATE_FILE = CONFIG_DIR / ".youtube_oauth_alert_ts"
AUTH_ALERT_COOLDOWN_SEC = 12 * 3600
GLADYS_SLACK_ENV_FILE = Path.home() / ".config" / "lbg" / "gladys_slack.env"
WINDOWS_AGENT_URL = os.environ.get(
    "LBG_WIN_AGENT_URL", "http://192.168.0.10:5005/execute"
)


class YouTubeAuthRequiredError(RuntimeError):
    """Token OAuth YouTube manquant, expiré ou révoqué."""


def _load_slack_webhook_url() -> str:
    """Charge l'URL webhook Slack Ops depuis l'env ou ~/.config/lbg/gladys_slack.env."""
    url = (
        os.environ.get("LBG_SLACK_WEBHOOK_OPS", "").strip()
        or os.environ.get("LBG_SLACK_WEBHOOK_URL", "").strip()
    )
    if url:
        return url

    if not GLADYS_SLACK_ENV_FILE.is_file():
        return ""

    try:
        candidates: dict[str, str] = {}
        for raw_line in GLADYS_SLACK_ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            if key in ("LBG_SLACK_WEBHOOK_OPS", "LBG_SLACK_WEBHOOK_URL"):
                cleaned = val.strip().strip("'\"")
                if cleaned:
                    candidates[key] = cleaned
        return candidates.get("LBG_SLACK_WEBHOOK_OPS") or candidates.get(
            "LBG_SLACK_WEBHOOK_URL", ""
        )
    except Exception as exc:
        logger.warning("Lecture config Slack Gladys impossible : %s", exc)
        return ""


def _notify_gladys_auth_required(reason: str) -> bool:
    """Envoie une alerte Slack Gladys anti-spam (cooldown 12h) sans ouvrir Firefox."""
    try:
        if AUTH_ALERT_STATE_FILE.is_file():
            last_ts = float(AUTH_ALERT_STATE_FILE.read_text(encoding="utf-8").strip())
            if time.time() - last_ts < AUTH_ALERT_COOLDOWN_SEC:
                return False
    except Exception:
        pass

    webhook_url = _load_slack_webhook_url()
    if not webhook_url:
        return False

    msg = (
        "⚠️ *OAuth YouTube (`@LBG-p8k`) expiré ou révoqué*\n"
        f"• Raison : `{reason}`\n"
        "• Publication YouTube ignorée *sans ouvrir Firefox*.\n"
        "• Reconnexion manuelle : "
        "`packages/cortex/.venv/bin/python tools/studio_content_engine/youtube_publisher.py --setup`\n"
        "• Conseil : passer l'app OAuth *LBG Content Bot* en statut *In production* dans Google Cloud Console pour éviter l'expiration tous les 7 jours."
    )
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(webhook_url, json={"text": msg})
        if 200 <= resp.status_code < 300:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            AUTH_ALERT_STATE_FILE.write_text(str(int(time.time())), encoding="utf-8")
            return True
        logger.warning("Alerte Slack Gladys HTTP %s", resp.status_code)
    except Exception as exc:
        logger.warning("Envoi alerte Slack Gladys échoué : %s", exc)
    return False


def _clear_auth_alert_cooldown() -> None:
    """Réinitialise le cooldown d'alerte OAuth après authentification valide."""
    try:
        AUTH_ALERT_STATE_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def _run_oauth_flow(flow: InstalledAppFlow, port: int = 8088) -> Credentials:
    """Exécute le serveur local OAuth avec pont automatique vers le poste Windows."""
    success_msg = (
        "<html><body style='font-family:sans-serif;text-align:center;padding:50px;'>"
        "<h2 style='color:#10b981;'>Authentification YouTube Réussie !</h2>"
        "<p>LBG Studio Content Engine est connecté à la chaîne YouTube @LBG-p8k.</p>"
        "<p>Tu peux maintenant fermer cette fenêtre.</p>"
        "</body></html>"
    )
    wsgi_app = _RedirectWSGIApp(success_msg)
    local_server = wsgiref.simple_server.make_server(
        "0.0.0.0",
        port,
        wsgi_app,
        handler_class=_WSGIRequestHandler,
    )

    try:
        flow.redirect_uri = f"http://localhost:{port}/"
        auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")

        print("\n" + "=" * 70)
        print("⚡ AUTHENTIFICATION YOUTUBE SHORTS (@LBG-p8k) REQUISE")
        print("=" * 70)
        print(f"Lien d'autorisation Google :\n{auth_url}\n")
        print("=" * 70)

        # Déclenchement du pont TCP et ouverture de Firefox sur le poste Windows
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(
                    WINDOWS_AGENT_URL,
                    json={
                        "action": "lancer_pont_et_firefox",
                        "parameters": {
                            "port": port,
                            "target_host": "192.168.0.143",
                            "target_port": port,
                            "url": auth_url,
                        },
                    },
                )
                if resp.status_code == 200:
                    print(" Firefox lancé sur Windows avec pont localhost:8088 actif.")
        except Exception as e:
            logger.warning(
                "Pont Windows non disponible (%s), ouvre le lien manuellement.", e
            )

        print(
            " En attente de l'autorisation Google (en écoute sur le port 8088, délai: 2h)...",
            flush=True,
        )
        local_server.timeout = 5
        start_wait = time.time()
        auth_response = None
        while time.time() - start_wait < 7200:
            local_server.handle_request()
            req = getattr(wsgi_app, "last_request_uri", None)
            if req and ("code=" in req or "error=" in req):
                auth_response = req
                break

        if not auth_response:
            raise TimeoutError("Délai dépassé ou aucune réponse reçue du navigateur.")

        from urllib.parse import urlparse, urlunparse

        parsed = urlparse(auth_response)
        clean_auth_response = urlunparse(
            (
                "https",
                f"localhost:{port}",
                parsed.path,
                parsed.params,
                parsed.query,
                parsed.fragment,
            )
        )
        flow.fetch_token(authorization_response=clean_auth_response)
        return flow.credentials

    finally:
        local_server.server_close()


def get_authenticated_service(*, interactive: bool | None = None) -> Any:
    """Authentifie et retourne le client YouTube Data API v3."""
    if interactive is None:
        interactive = (
            os.environ.get("LBG_YOUTUBE_INTERACTIVE_OAUTH", "").strip().lower()
            in {"1", "true", "yes"}
        )

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    creds = None
    auth_failure_reason = "token absent ou invalide"

    if TOKEN_FILE.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
        except Exception as e:
            auth_failure_reason = f"lecture token impossible: {e}"
            logger.warning("Erreur lecture token existant: %s", e)
    else:
        auth_failure_reason = "fichier youtube_token.json manquant"

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            logger.info("Rafraîchissement du token YouTube...")
            try:
                creds.refresh(Request())
            except Exception as e:
                auth_failure_reason = str(e)
                logger.warning(
                    "Échec rafraîchissement token (%s), ré-authentification requise.", e
                )
                creds = None
        elif creds and not creds.refresh_token:
            auth_failure_reason = "refresh_token manquant dans youtube_token.json"

        if not creds or not creds.valid:
            if not interactive:
                _notify_gladys_auth_required(auth_failure_reason)
                setup_cmd = (
                    "packages/cortex/.venv/bin/python "
                    "tools/studio_content_engine/youtube_publisher.py --setup"
                )
                logger.error(
                    "Authentification YouTube requise (%s). Flux interactif désactivé en cron ; "
                    "relancer manuellement : %s",
                    auth_failure_reason,
                    setup_cmd,
                )
                raise YouTubeAuthRequiredError(
                    f"Token OAuth YouTube invalide/révoqué ({auth_failure_reason}). "
                    f"Lancer manuellement : {setup_cmd}"
                )

            if not CLIENT_SECRET_FILE.exists():
                raise FileNotFoundError(
                    f"Fichier de configuration OAuth manquant : {CLIENT_SECRET_FILE}\n"
                    "1. Va sur https://console.cloud.google.com/\n"
                    "2. Active l'API 'YouTube Data API v3'\n"
                    "3. Crée un identifiant 'OAuth 2.0 Client ID' (Application pour ordinateur de bureau)\n"
                    f"4. Télécharge le JSON et enregistre-le sous : {CLIENT_SECRET_FILE}"
                )

            logger.info("Lancement du flux d'authentification OAuth pour @LBG-p8k...")
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CLIENT_SECRET_FILE), SCOPES
            )
            creds = _run_oauth_flow(flow, port=8088)

        with open(TOKEN_FILE, "w", encoding="utf-8") as token_out:
            token_out.write(creds.to_json())
        _clear_auth_alert_cooldown()
        logger.info("Identifiants YouTube enregistrés dans %s", TOKEN_FILE)

    return build("youtube", "v3", credentials=creds)


def build_dynamic_tags(title: str, base_tags: list[str] | None = None) -> list[str]:
    """Génère des tags riches et ciblés en fonction du sujet de la vidéo."""
    tags = (
        list(base_tags)
        if base_tags
        else ["shorts", "ia", "tech", "lbg studios", "développement", "open source"]
    )
    title_lower = title.lower()

    keyword_map = {
        "godot": ["godot 4", "gamedev", "godot engine", "indiedev", "headless"],
        "bot": ["ia autonome", "agents ia", "simulation 3d", "gaming"],
        "sqlite": ["sqlite wal", "database", "backend", "performances", "redis"],
        "rust": ["rustlang", "architecture", "c++", "benchmark"],
        "cloud": ["0€ cloud", "self hosting", "infrastructure", "linux"],
        "obsidian": ["second brain", "rag", "productivité", "ia locale"],
        "windows": ["fastapi", "devops", "automation", "python"],
        "llm": ["ollama", "ia locale", "piper tts", "open source ai"],
    }

    for key, related in keyword_map.items():
        if key in title_lower:
            for r in related:
                if r not in tags:
                    tags.append(r)

    return tags[
        :15
    ]  # YouTube accepte jusqu'à 500 caractères, ~15 tags ciblés est idéal


def clean_title_for_shorts(title: str, max_len: int = 95) -> str:
    """Nettoie et tronque proprement le titre sans jamais couper au milieu d'un mot."""
    clean = title.strip()
    suffix = " #Shorts"
    if "#Shorts" in clean or "#shorts" in clean:
        suffix = ""

    target_len = max_len - len(suffix)
    if len(clean) > target_len:
        truncated = clean[:target_len]
        last_space = truncated.rfind(" ")
        if last_space > 30:
            truncated = truncated[:last_space]
        clean = truncated.strip() + "..."

    return f"{clean}{suffix}"


def upload_short_video(
    video_path: Path,
    title: str,
    description: str | None = None,
    tags: list[str] | None = None,
    privacy_status: str = "public",
    schedule_minutes: int = 45,
) -> dict[str, str]:
    """Upload un Short vertical sur la chaîne YouTube @LBG-p8k.
    
    Par défaut, la vidéo est programmée (+45 min) pour permettre à l'algorithme
    YouTube de terminer l'encodage HD 1080p et l'analyse de transcription audio avant diffusion publique.
    """
    if not video_path.exists():
        raise FileNotFoundError(f"Fichier vidéo introuvable : {video_path}")

    youtube = get_authenticated_service()

    # Nettoyage intelligent du titre
    clean_title = clean_title_for_shorts(title)

    default_desc = (
        f"{title}\n\n"
        "✦ Présenté par Lia (Avatar 3D temps réel Three-VRM) — LBG Studios.\n"
        "💬 Question du jour : Quelle est ta configuration pour faire tourner de l'IA ou du jeu en local ? Dis-le en commentaire ! 👇\n\n"
        "📚 Documentation & Code Open-Source :\n"
        "• Dépôt GitHub LBG Studios : https://github.com/Teome0245/LBG_Studios\n"
        "• Site officiel & Découverte MMO Prime : https://laboiteageek.fr\n"
        "• Moteur de jeu : https://docs.godotengine.org/ | Inférence locale : https://github.com/ollama/ollama\n\n"
        "#Shorts #IALocale #Tech #Homelab #GodotEngine #OpenSource #Dev #LBGStudios"
    )
    final_desc = description if description else default_desc
    final_tags = build_dynamic_tags(title, tags)

    status_dict: dict[str, Any] = {
        "selfDeclaredMadeForKids": False,
    }
    if schedule_minutes > 0:
        publish_time = (
            datetime.datetime.now(datetime.timezone.utc)
            + datetime.timedelta(minutes=schedule_minutes)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        status_dict["privacyStatus"] = "private"
        status_dict["publishAt"] = publish_time
        logger.info(
            "Programmation du Short pour dans %d minutes (garantie HD 1080p + indexation IA) : %s",
            schedule_minutes,
            publish_time,
        )
    else:
        status_dict["privacyStatus"] = privacy_status

    body = {
        "snippet": {
            "title": clean_title,
            "description": final_desc,
            "tags": final_tags,
            "categoryId": "28",  # 28 = Science & Technology
            "defaultLanguage": "fr",
            "defaultAudioLanguage": "fr",
        },
        "status": status_dict,
    }

    logger.info("Upload du Short vers YouTube (@LBG-p8k)...")
    media = MediaFileUpload(
        str(video_path), mimetype="video/mp4", resumable=True, chunksize=1024 * 1024
    )
    request = youtube.videos().insert(
        part="snippet,status", body=body, media_body=media
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            logger.info("Upload en cours : %d%%...", int(status.progress() * 100))

    video_id = response.get("id")
    video_url = f"https://www.youtube.com/shorts/{video_id}"
    logger.info("Short uploadé avec succès ! Lien : %s (statut: %s)", video_url, status_dict.get("publishAt") or privacy_status)

    return {
        "status": "scheduled" if schedule_minutes > 0 else "published",
        "video_id": video_id,
        "video_url": video_url,
        "title": clean_title,
        "privacy": status_dict.get("privacyStatus", privacy_status),
        "publishAt": status_dict.get("publishAt", "now"),
    }


def post_top_comment(video_id: str, text: str, youtube_service: Any | None = None) -> dict[str, Any]:
    """Poste un commentaire de premier niveau (liens boutique / affiliation prêts à épingler).

    Note: l'API YouTube Data v3 nécessite le scope `youtube.force-ssl` pour poster un commentaire ;
    si le token actuel n'a pas encore ce scope, échoue proprement sans interrompre l'upload.
    """
    clean_text = (text or "").strip()
    if not video_id or not clean_text:
        return {"ok": False, "status": "skipped_empty"}
    try:
        yt = youtube_service or get_authenticated_service()
        resp = (
            yt.commentThreads()
            .insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "topLevelComment": {"snippet": {"textOriginal": clean_text}},
                    }
                },
            )
            .execute()
        )
        return {"ok": True, "status": "posted", "comment_id": resp.get("id")}
    except Exception as exc:
        logger.warning("Commentaire auto non posté (scope youtube.force-ssl requis ou vidéo privée) : %s", exc)
        return {"ok": False, "status": f"warning: {exc}"}


def upload_long_video(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str] | None = None,
    thumbnail_path: Path | None = None,
    privacy_status: str = "public",
    schedule_minutes: int = 45,
    pinned_comment: str | None = None,
) -> dict[str, str]:
    """Upload une vidéo longue 16:9 (1920x1080) avec chapitres horodatés, miniature 1280x720 et publication programmée."""
    if not video_path.exists():
        raise FileNotFoundError(f"Fichier vidéo introuvable : {video_path}")

    youtube = get_authenticated_service()

    clean_title = title.strip()
    if len(clean_title) > 98:
        truncated = clean_title[:95]
        sp = truncated.rfind(" ")
        clean_title = (truncated[:sp] if sp > 40 else truncated).strip() + "..."

    base_long_tags = [
        "ia locale",
        "homelab",
        "self hosting",
        "llm local",
        "hardware ia",
        "ollama",
        "lbg studios",
        "open source",
    ]
    final_tags = build_dynamic_tags(clean_title, tags or base_long_tags)

    status_dict: dict[str, Any] = {
        "selfDeclaredMadeForKids": False,
    }
    if schedule_minutes > 0:
        publish_time = (
            datetime.datetime.now(datetime.timezone.utc)
            + datetime.timedelta(minutes=schedule_minutes)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        status_dict["privacyStatus"] = "private"
        status_dict["publishAt"] = publish_time
        logger.info(
            "Programmation vidéo longue pour dans %d minutes (garantie HD 1080p/4K + sous-titres) : %s",
            schedule_minutes,
            publish_time,
        )
    else:
        status_dict["privacyStatus"] = privacy_status

    body = {
        "snippet": {
            "title": clean_title,
            "description": description,
            "tags": final_tags,
            "categoryId": "28",
            "defaultLanguage": "fr",
            "defaultAudioLanguage": "fr",
        },
        "status": status_dict,
    }

    logger.info("Upload de la Vidéo Longue 16:9 vers YouTube (@LBG-p8k)...")
    media = MediaFileUpload(
        str(video_path), mimetype="video/mp4", resumable=True, chunksize=2 * 1024 * 1024
    )
    request = youtube.videos().insert(
        part="snippet,status", body=body, media_body=media
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            logger.info("Upload vidéo longue : %d%%...", int(status.progress() * 100))

    video_id = response.get("id")
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    logger.info("Vidéo longue enregistrée : %s (statut: %s)", video_url, status_dict.get("publishAt") or privacy_status)

    thumb_status = "skipped"
    if thumbnail_path and thumbnail_path.exists():
        try:
            thumb_media = MediaFileUpload(str(thumbnail_path), mimetype="image/png")
            youtube.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
            thumb_status = "uploaded"
            logger.info("Miniature personnalisée 1280x720 appliquée avec succès !")
        except Exception as exc:
            thumb_status = f"warning: {exc}"
            logger.warning("Miniature personnalisée non appliquée (%s)", exc)

    comment_status = "skipped"
    if pinned_comment and privacy_status != "private" and schedule_minutes <= 0:
        c_res = post_top_comment(video_id, pinned_comment, youtube_service=youtube)
        comment_status = str(c_res.get("status", "skipped"))

    return {
        "status": "published",
        "video_id": video_id,
        "video_url": video_url,
        "title": clean_title,
        "thumbnail": thumb_status,
        "comment": comment_status,
        "privacy": privacy_status,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Publication YouTube Shorts @LBG-p8k")
    parser.add_argument(
        "--setup", action="store_true", help="Lance la première authentification OAuth"
    )
    parser.add_argument("--video", type=str, help="Chemin du fichier MP4 à uploader")
    parser.add_argument(
        "--title",
        type=str,
        default="Veille IA & Tech LBG Studios",
        help="Titre de la vidéo",
    )
    parser.add_argument(
        "--privacy",
        type=str,
        default="public",
        choices=["public", "unlisted", "private"],
        help="Statut",
    )
    parser.add_argument(
        "--schedule",
        type=int,
        default=45,
        help="Délai de programmation en minutes pour laisser YouTube encoder en HD et analyser la vidéo (défaut: 45)",
    )
    args = parser.parse_args()

    if args.setup:
        try:
            get_authenticated_service(interactive=True)
            print("Authentification YouTube réussie ! Le token est prêt.")
        except Exception as e:
            print(f"Erreur d'authentification : {e}")
            sys.exit(1)
        return

    if not args.video:
        print("Spécifiez un fichier vidéo avec --video ou lancez --setup")
        sys.exit(1)

    result = upload_short_video(
        video_path=Path(args.video),
        title=args.title,
        privacy_status=args.privacy,
        schedule_minutes=args.schedule,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
