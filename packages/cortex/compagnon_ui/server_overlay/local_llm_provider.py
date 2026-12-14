# Overlay Compagnon — LocalLLMProvider compatible messages OpenAI + défaut gemma-4-abliterated:e2b
# Greffé sur .100 : backend/src/providers/local_llm_provider.py
#
# Garde-fous 504 :
# - think:false (sinon content vide + thinking → retry long)
# - timeout chat configurable (défaut 120s LAB local-only — plus de bascule Groq)
# - content vide → error pour enchaîner le provider local suivant

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import httpx

from src.http_timeouts import httpx_timeout, httpx_timeout_stream
from src.settings import get_settings

logger = logging.getLogger("lbg.provider.local_llm")
LIGHT_FALLBACK_MODEL = "huihui_ai/qwen3.5-abliterated:2B"


def _turbo_base_url() -> str:
    """URL Ollama GPU Turbo opportuniste (ex. RTX 3060 sur .10), vide si désactivé."""
    enabled = os.getenv("LBG_OLLAMA_TURBO_ENABLED", "1").strip().lower()
    if enabled in ("0", "false", "no", "off"):
        return ""
    return os.getenv("LBG_OLLAMA_TURBO_URL", "").strip().rstrip("/")


def _turbo_probe_timeout_s() -> float:
    try:
        return max(0.3, min(float(os.getenv("LBG_OLLAMA_TURBO_PROBE_TIMEOUT_S", "1.5")), 5.0))
    except ValueError:
        return 1.5


def _turbo_chat_timeout_s() -> float:
    try:
        return max(5.0, min(float(os.getenv("LBG_OLLAMA_TURBO_CHAT_TIMEOUT_S", "30.0")), 120.0))
    except ValueError:
        return 30.0


def _turbo_cooldown_s() -> float:
    try:
        return max(10.0, float(os.getenv("LBG_OLLAMA_TURBO_COOLDOWN_S", "120.0")))
    except ValueError:
        return 120.0


def _turbo_keep_alive() -> str:
    return os.getenv("LBG_OLLAMA_TURBO_KEEP_ALIVE", "5m").strip() or "5m"


def _is_openai_base(url: str) -> bool:
    u = (url or "").strip().rstrip("/")
    return u.endswith("/v1") or ":8085" in u


def _openai_v1_base(url: str) -> str:
    u = (url or "").strip().rstrip("/")
    return u if u.endswith("/v1") else f"{u}/v1"


def _flatten_messages(messages: list[Any]) -> str:
    parts: list[str] = []
    for m in messages:
        if isinstance(m, str) and m.strip():
            parts.append(m.strip())
            continue
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or "").strip()
        content = m.get("content")
        if isinstance(content, list):
            texts = []
            for part in content:
                if isinstance(part, str):
                    texts.append(part)
                elif isinstance(part, dict) and isinstance(part.get("text"), str):
                    texts.append(part["text"])
            content = "\n".join(texts)
        if not isinstance(content, str) or not content.strip():
            continue
        prefix = f"{role}: " if role else ""
        parts.append(f"{prefix}{content.strip()}")
    return "\n\n".join(parts)


def _as_chat_messages(prompt: str | list[Any]) -> list[dict[str, str]]:
    if isinstance(prompt, list):
        out: list[dict[str, str]] = []
        for m in prompt:
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "user").strip() or "user"
            content = m.get("content")
            if isinstance(content, list):
                texts = []
                for part in content:
                    if isinstance(part, str):
                        texts.append(part)
                    elif isinstance(part, dict) and isinstance(part.get("text"), str):
                        texts.append(part["text"])
                content = "\n".join(texts)
            if isinstance(content, str) and content.strip():
                out.append({"role": role, "content": content.strip()})
        return out or [{"role": "user", "content": "Bonjour"}]
    text = str(prompt or "").strip() or "Bonjour"
    return [{"role": "user", "content": text}]


def _heavy_base_url() -> str:
    return (
        os.getenv("LBG_REASON_HEAVY_BASE_URL", "").strip()
        or os.getenv("OLLAMA_HEAVY_BASE_URL", "").strip()
        or "http://192.168.0.110:11434"
    ).rstrip("/")


def is_slot_110_busy(timeout_s: float = 0.8) -> bool:
    """Sonde rapide du slot llama-server .110:8085 (anti-contention Claude Code)."""
    slots_url = (
        os.getenv("LBG_CLAUDE_SLOTS_URL", "").strip()
        or "http://192.168.0.110:8085/slots"
    )
    try:
        r = httpx.get(slots_url, timeout=timeout_s)
        if r.status_code != 200:
            return False
        data = r.json()
        return isinstance(data, list) and bool(data) and bool(data[0].get("is_processing", False))
    except Exception:
        return False


def _model_needs_heavy(model: str | None) -> bool:
    """Route vers Ollama heavy (.110).

    e2b (abliterated) vit sur light ``.111`` — causerie Compagnon.
    Heavy = 9b / 12b / 12b-qat / E4b (sauf si E4b configuré sur light .111 via LBG_OLLAMA_E4B_HOST).
    """
    m = (model or "").lower()
    if "e4b" in m:
        if os.getenv("LBG_OLLAMA_E4B_HOST", "").lower() in (
            "light",
            "111",
            "http://192.168.0.111:11434",
        ):
            return False
        return True
    return any(x in m for x in (":9b", ":12b", "12b-qat", "e4b"))


def _model_needs_long_timeout(model: str | None) -> bool:
    """Timeout long pour 9b/12b/14b CPU .110 (pas e2b — sinon hang UI)."""
    m = (model or "").lower()
    return any(x in m for x in (":9b", ":12b", "12b-qat", "14b", "coder"))


def _chat_read_timeout_s(model: str | None = None) -> float:
    """Timeout LLM local (chat). LAB / local-only : plus patient (pas de failover Groq)."""
    raw = os.getenv("LBG_LOCAL_LLM_CHAT_TIMEOUT_S", "").strip()
    base = None
    if raw:
        try:
            base = max(20.0, float(raw))
        except ValueError:
            base = None
    lab = (os.getenv("LBG_COMPAGNON_LAB") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    local_only = (os.getenv("LBG_COMPAGNON_LOCAL_ONLY") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    if base is None:
        # LAB : 90s pour e2b/2B ; cascade locale gère le reste
        if lab or local_only:
            base = 90.0
        else:
            s = get_settings()
            base = max(45.0, min(float(getattr(s, "httpx_stream_read_timeout_s", 600.0) or 90.0), 90.0))
    # 9b/12b/14b CPU sur .110 : plus patient (jusqu'à 300s en prompt-eval CPU)
    if _model_needs_long_timeout(model):
        return max(base, 300.0)
    # e2b : plafond 75s pour fail-fast cascade
    m = (model or "").lower()
    if "e2b" in m:
        return min(max(base, 45.0), 75.0)
    return base


def _num_predict() -> int:
    raw = os.getenv("LBG_LOCAL_LLM_NUM_PREDICT", "").strip()
    if raw:
        try:
            return max(32, min(int(raw), 1024))
        except ValueError:
            pass
    lab = (os.getenv("LBG_COMPAGNON_LAB") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    # LAB : réponses structurées (légal + Agir) — 192 tronquait souvent
    return 448 if lab else 256


def _extract_assistant_text(msg: dict[str, Any] | None) -> str:
    if not isinstance(msg, dict):
        return ""
    content = str(msg.get("content") or "").strip()
    if content:
        return content
    # Certains modèles (gemma4 / qwen) remplissent « thinking » si think non désactivé
    thinking = str(msg.get("thinking") or msg.get("reasoning") or "").strip()
    if thinking and len(thinking) < 4000:
        # Ne pas renvoyer le raisonnement brut ; signaler vide pour failover / retry
        return ""
    return ""


class LocalLLMProvider:
    def __init__(
        self,
        base_url: str | None = None,
        default_model: str = "huihui_ai/gemma-4-abliterated:E4b-qat",
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.default_model = (
            os.getenv("LBG_COMPAGNON_LOCAL_MODEL", "").strip() or default_model
        )
        # cache par hôte (light .111 / heavy .110 / turbo .10)
        self._tags_cache: dict[str, tuple[float, list[str]]] = {}
        self._turbo_cooldown_until: float = 0.0

    def base_url_for_model(self, model: str | None) -> str:
        if _model_needs_heavy(model):
            return _heavy_base_url()
        return self.base_url

    def _is_turbo_in_cooldown(self) -> bool:
        return time.time() < self._turbo_cooldown_until

    def _trip_turbo_cooldown(self, reason: str) -> None:
        cd = _turbo_cooldown_s()
        self._turbo_cooldown_until = time.time() + cd
        turbo_url = _turbo_base_url()
        if turbo_url:
            self._tags_cache.pop(turbo_url, None)
        logger.warning(
            "LocalLLMProvider: Mode Turbo (.10) en cooldown %.0fs (%s)",
            cd,
            reason,
        )

    async def list_models(
        self,
        ttl_seconds: int = 30,
        *,
        base_url: str | None = None,
        timeout_override_s: float | None = None,
    ) -> list[str]:
        url = (base_url or self.base_url).rstrip("/")
        now = time.time()
        cached_entry = self._tags_cache.get(url)
        if cached_entry:
            ts, cached = cached_entry
            if (now - ts) < ttl_seconds:
                return cached

        try:
            if timeout_override_s is not None:
                client_timeout: Any = httpx.Timeout(timeout_override_s, connect=min(timeout_override_s, 1.5))
            else:
                s = get_settings()
                client_timeout = httpx_timeout(read=s.httpx_agent_capabilities_read_s)
            async with httpx.AsyncClient(timeout=client_timeout) as client:
                if _is_openai_base(url):
                    r = await client.get(f"{_openai_v1_base(url)}/models")
                    if r.status_code != 200:
                        return []
                    data = r.json()
                    raw_items = (data.get("data") or []) + (data.get("models") or [])
                    models = [
                        str(m.get("id") or m.get("name") or m.get("model") or "").strip()
                        for m in raw_items
                        if isinstance(m, dict)
                    ]
                    models = list(dict.fromkeys(m for m in models if m))
                else:
                    r = await client.get(f"{url}/api/tags")
                    if r.status_code != 200:
                        return []
                    data = r.json()
                    models = [m.get("name") for m in data.get("models", []) if isinstance(m, dict)]
                    models = [m for m in models if isinstance(m, str) and m]
                self._tags_cache[url] = (now, models)
                return models
        except Exception:
            return []

    async def _execute_generate(
        self,
        messages: list[dict[str, Any]],
        selected_model: str,
        host: str,
        read_s: float,
        n_predict: int,
        prefer_generate: bool,
        *,
        keep_alive: str = "30m",
    ) -> tuple[str, dict[str, Any], str]:
        """Exécute un appel Ollama (generate ou chat). Retourne (content, data, err_msg)."""
        async def _via_generate() -> str:
            flat = _flatten_messages(messages)
            async with httpx.AsyncClient(timeout=httpx_timeout(read=read_s)) as client:
                r2 = await client.post(
                    f"{host}/api/generate",
                    json={
                        "model": selected_model,
                        "prompt": flat,
                        "stream": False,
                        "think": False,
                        "keep_alive": keep_alive,
                        "options": {"num_predict": n_predict, "temperature": 0.3},
                    },
                )
            if r2.status_code != 200:
                return ""
            d2 = r2.json()
            return str((d2 or {}).get("response") or "").strip()

        content = ""
        data: dict[str, Any] = {}
        err_msg = ""

        try:
            if _is_openai_base(host):
                oai_payload = {
                    "model": selected_model,
                    "messages": messages,
                    "stream": False,
                    "max_tokens": n_predict,
                    "temperature": 0.3,
                    "chat_template_kwargs": {"enable_thinking": False},
                }
                async with httpx.AsyncClient(timeout=httpx_timeout(read=read_s)) as client:
                    r = await client.post(
                        f"{_openai_v1_base(host)}/chat/completions",
                        json=oai_payload,
                    )
                if r.status_code == 200:
                    data = r.json() if r.content else {}
                    choices = data.get("choices") if isinstance(data, dict) else None
                    msg = (
                        choices[0].get("message")
                        if isinstance(choices, list) and choices and isinstance(choices[0], dict)
                        else None
                    )
                    content = _extract_assistant_text(msg if isinstance(msg, dict) else None)
                else:
                    data = {"http_status": r.status_code, "body": (r.text or "")[:300]}
                    err_msg = f"HTTP {r.status_code}"
                return content, data, err_msg

            if prefer_generate:
                content = await _via_generate()

            if not content:
                payload: dict[str, Any] = {
                    "model": selected_model,
                    "messages": messages,
                    "stream": False,
                    "think": False,
                    "keep_alive": keep_alive,
                    "options": {
                        "num_predict": n_predict,
                        "temperature": 0.3,
                    },
                }
                try:
                    async with httpx.AsyncClient(timeout=httpx_timeout(read=read_s)) as client:
                        r = await client.post(f"{host}/api/chat", json=payload)
                    if r.status_code == 200:
                        data = r.json() if r.content else {}
                        msg = data.get("message") if isinstance(data, dict) else None
                        content = _extract_assistant_text(msg if isinstance(msg, dict) else None)
                    else:
                        data = {"http_status": r.status_code, "body": (r.text or "")[:300]}
                        err_msg = f"HTTP {r.status_code}"
                except Exception as ex_chat:
                    content = ""
                    err_msg = str(ex_chat)

            if not content:
                content = await _via_generate()
        except Exception as exc:
            err_msg = str(exc)

        return content, data, err_msg

    async def generate(self, prompt: str | list[Any] | None = None, model: str | None = None) -> dict:
        """Accepte un prompt str OU une liste messages (comme les providers cloud).

        Si `LBG_OLLAMA_TURBO_URL` (ex. RTX 3060 sur `.10:11434`) est configuré, en ligne
        et possède le modèle demandé, il est utilisé en priorité (avec circuit-breaker
        et fallback automatique vers le serveur H24 `.111` / `.110`).
        """
        selected_model = model or self.default_model
        messages = _as_chat_messages(prompt if prompt is not None else "")
        n_predict = _num_predict()
        prefer_generate = os.getenv("LBG_LOCAL_LLM_PREFER_GENERATE", "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )

        # 1. Mode Turbo opportuniste (RTX 3060 .10) — jamais bloquant si PC éteint/occupé
        turbo_url = _turbo_base_url()
        if turbo_url and not self._is_turbo_in_cooldown():
            turbo_models = await self.list_models(
                ttl_seconds=15,
                base_url=turbo_url,
                timeout_override_s=_turbo_probe_timeout_s(),
            )
            if not turbo_models:
                self._trip_turbo_cooldown("injoignable ou aucun modèle")
            else:
                turbo_model_pick: str | None = None
                if selected_model in turbo_models:
                    turbo_model_pick = selected_model
                elif _is_openai_base(turbo_url):
                    sel_low = selected_model.lower()
                    for tm in turbo_models:
                        if tm.lower() == sel_low:
                            turbo_model_pick = tm
                            break
                    if not turbo_model_pick and ("e4b" in sel_low or "gemma" in sel_low):
                        turbo_model_pick = next(
                            (tm for tm in turbo_models if "e4b" in tm.lower() or "gemma" in tm.lower()),
                            turbo_models[0],
                        )

                if turbo_model_pick:
                    t_content, t_data, t_err = await self._execute_generate(
                        messages,
                        turbo_model_pick,
                        turbo_url,
                        _turbo_chat_timeout_s(),
                        n_predict,
                        prefer_generate,
                        keep_alive=_turbo_keep_alive(),
                    )
                    if t_content:
                        return {
                            "model_used": turbo_model_pick,
                            "content": t_content,
                            "raw": t_data if isinstance(t_data, dict) else {},
                            "ollama_host": turbo_url,
                            "turbo": True,
                        }
                    self._trip_turbo_cooldown(t_err or "content vide / timeout")

        # 2. Routage H24 (.111 light / .110 heavy)
        host = self.base_url_for_model(selected_model)
        # Anti-contention : si .110:8085 est occupé (ex. Claude Code), basculer sur .111 light
        if host != self.base_url and "192.168.0.110" in host and is_slot_110_busy():
            logger.info("LocalLLMProvider: slot .110 occupé → bascule H24 sur %s", self.base_url)
            host = self.base_url
        available = await self.list_models(base_url=host)
        # Si l'hôte heavy (.110:11434) est éteint/injoignable, tenter le même modèle sur light (.111)
        if not available and host != self.base_url:
            light_available = await self.list_models(base_url=self.base_url)
            if selected_model in light_available:
                host = self.base_url
                available = light_available
        if available and selected_model not in available:
            # Ne pas rétrograder un modèle heavy vers le default light d'un autre hôte
            if self.default_model in available:
                selected_model = self.default_model
                host = self.base_url_for_model(selected_model)
            else:
                selected_model = available[0]
                host = self.base_url_for_model(selected_model)

        read_s = _chat_read_timeout_s(selected_model)

        content, data, err_msg = await self._execute_generate(
            messages, selected_model, host, read_s, n_predict, prefer_generate
        )

        # Si échec sur le modèle sélectionné (ex. .110 heavy en timeout/vide) :
        # tentative immédiate de secours sur le modèle light .111 (qwen3.5:2B)
        if not content and selected_model != LIGHT_FALLBACK_MODEL:
            light_host = self.base_url
            logger.warning(
                "LocalLLMProvider: échec %s sur %s (%s) — bascule de secours sur %s (%s)",
                selected_model,
                host,
                err_msg or "content vide",
                LIGHT_FALLBACK_MODEL,
                light_host,
            )
            fallback_read_s = _chat_read_timeout_s(LIGHT_FALLBACK_MODEL)
            fb_content, fb_data, fb_err = await self._execute_generate(
                messages, LIGHT_FALLBACK_MODEL, light_host, fallback_read_s, n_predict, prefer_generate
            )
            if fb_content:
                return {
                    "model_used": LIGHT_FALLBACK_MODEL,
                    "content": fb_content,
                    "raw": fb_data if isinstance(fb_data, dict) else {},
                    "ollama_host": light_host,
                    "fallback_from": selected_model,
                }

        if not content:
            return {
                "model_used": selected_model,
                "content": "",
                "error": True,
                "message": f"Ollama content vide host={host} ({err_msg or 'think/timeout'}) — failover",
            }
        return {
            "model_used": selected_model,
            "content": content,
            "raw": data if isinstance(data, dict) else {},
            "ollama_host": host,
        }
