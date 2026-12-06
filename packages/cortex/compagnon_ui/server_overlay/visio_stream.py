"""Streaming Visio temps réel (Palier 1) — Ollama token-stream + découpage phrase par phrase.

Module autonome (aucune dépendance legacy) : testable hors backend via
``pytest packages/cortex/compagnon_ui/server_overlay/tests/test_visio_stream.py``.

Événements SSE émis par ``stream_visio_turn`` :
- ``start``    : ``{ok, host, model, turbo, has_image}`` dès l'ouverture du flux ;
- ``delta``    : ``{content}`` pour chaque token généré (sous-titres live) ;
- ``sentence`` : ``{index, text}`` dès qu'une phrase/clause est prête pour le TTS ;
- ``done``     : ``{ok, content, model, host, turbo, first_token_ms, total_ms, sentences}`` ;
- ``error``    : ``{ok: False, error}`` en cas d'échec complet.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

DEFAULT_VISIO_MODEL = "huihui_ai/gemma-4-abliterated:E4b-qat"
LIGHT_FAST_MODEL = "huihui_ai/qwen3.5-abliterated:2B"

DEFAULT_VISIO_SYSTEM_PROMPT = (
    "Tu es Lia, l'incarnation vocale et visuelle de Gladys (LBG Studios), en appel visio "
    "face-à-face en direct avec Stève (Teome). "
    "Parle en français naturel, chaleureux, vivant et concis : 1 à 3 phrases courtes maximum par tour, "
    "comme dans une vraie conversation orale. "
    "Interdiction absolue de listes à puces, de titres Markdown, d'astérisques ou de blocs de code. "
    "Si une image webcam est jointe, commente naturellement ce que tu vois sans décrire robotiquement l'image."
)

_MD_NOISE = re.compile(r"[`*_~#]+")
_MULTI_WS = re.compile(r"\s+")
# Fin de phrase nette (. ! ? … ;) ou saut de ligne
_SENTENCE_END = re.compile(r"([.!?…;]+(?:\s+|$)|\n+)")
# Clause longue coupable sur virgule / deux-points pour réduire la latence 1re syllabe
_LONG_CLAUSE_END = re.compile(r"([,:]\s+)")

# Circuit-breaker mémoire léger pour le nœud Turbo (.10)
_TURBO_COOLDOWN_UNTIL: float = 0.0


def sse_frame(event: str, data: Any) -> bytes:
    """Sérialise une frame SSE UTF-8."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")


def clean_spoken_sentence(text: str) -> str:
    """Nettoie une phrase pour la synthèse vocale sans casser la ponctuation."""
    s = _MD_NOISE.sub("", str(text or ""))
    s = _MULTI_WS.sub(" ", s).strip()
    return s


class SentenceBuffer:
    """Accumule les tokens LLM et émet des phrases complètes prêtes pour le TTS."""

    def __init__(self, *, min_chars: int = 12, long_clause_chars: int = 88) -> None:
        self._buf = ""
        self._min_chars = max(4, int(min_chars))
        self._long_clause_chars = max(40, int(long_clause_chars))
        self.emitted_count = 0

    def push(self, delta: str) -> list[str]:
        if not delta:
            return []
        self._buf += delta
        out: list[str] = []

        while True:
            m = _SENTENCE_END.search(self._buf)
            if m:
                cut = m.end()
                candidate = self._buf[:cut].strip()
                rest = self._buf[cut:]
                # Éviter de couper sur une abréviation / numéro trop court ("1.", "M.")
                if len(candidate) >= self._min_chars or "\n" in m.group(0):
                    cleaned = clean_spoken_sentence(candidate)
                    if cleaned:
                        out.append(cleaned)
                        self.emitted_count += 1
                    self._buf = rest
                    continue
                # Sinon on cherche une ponctuation plus loin dans le buffer
                m2 = _SENTENCE_END.search(self._buf, pos=cut)
                if m2:
                    cut2 = m2.end()
                    cleaned = clean_spoken_sentence(self._buf[:cut2])
                    if cleaned:
                        out.append(cleaned)
                        self.emitted_count += 1
                    self._buf = self._buf[cut2:]
                    continue
                break

            # Clause longue sans point final : on coupe sur virgule/deux-points pour démarrer le TTS vite
            if len(self._buf) >= self._long_clause_chars:
                mc = _LONG_CLAUSE_END.search(self._buf, pos=self._min_chars)
                if mc:
                    cut = mc.end()
                    cleaned = clean_spoken_sentence(self._buf[:cut])
                    if cleaned:
                        out.append(cleaned)
                        self.emitted_count += 1
                    self._buf = self._buf[cut:]
                    continue
            break

        return out

    def flush(self) -> list[str]:
        cleaned = clean_spoken_sentence(self._buf)
        self._buf = ""
        if not cleaned:
            return []
        self.emitted_count += 1
        return [cleaned]


def _normalize_image_b64(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    s = raw.strip()
    if "," in s and s.lower().startswith("data:image"):
        s = s.split(",", 1)[1].strip()
    # Plafond raisonnable (~1,5 Mo base64) pour ne jamais saturer Ollama
    if len(s) < 64 or len(s) > 2_000_000:
        return ""
    return s


def build_visio_messages(
    prompt: str,
    *,
    history: list[dict[str, Any]] | None = None,
    image_b64: str | None = None,
    system_prompt: str | None = None,
    max_history: int = 10,
) -> list[dict[str, Any]]:
    """Construit les messages Ollama /api/chat (avec image base64 optionnelle sur le tour courant)."""
    sys_text = (system_prompt or "").strip() or DEFAULT_VISIO_SYSTEM_PROMPT
    msgs: list[dict[str, Any]] = [{"role": "system", "content": sys_text}]

    if isinstance(history, list):
        trimmed = history[-max(0, int(max_history)) :]
        for item in trimmed:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").strip().lower()
            content = str(item.get("content") or "").strip()
            if role in ("user", "assistant") and content:
                msgs.append({"role": role, "content": content[:600]})

    user_msg: dict[str, Any] = {"role": "user", "content": str(prompt or "").strip() or "Salut Lia."}
    clean_img = _normalize_image_b64(image_b64)
    if clean_img:
        user_msg["images"] = [clean_img]
    msgs.append(user_msg)
    return msgs


def resolve_visio_candidates(requested_model: str | None = None) -> list[tuple[str, str, bool]]:
    """Liste ordonnée ``(base_url, model, is_turbo)`` : Turbo .10 d'abord, puis Light .111."""
    global _TURBO_COOLDOWN_UNTIL

    req = (requested_model or "").strip()
    turbo_enabled = os.getenv("LBG_OLLAMA_TURBO_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    turbo_url = (os.getenv("LBG_OLLAMA_TURBO_URL") or "http://192.168.0.10:8085/v1").strip().rstrip("/")
    turbo_model = (
        req
        or os.getenv("LBG_VISIO_MODEL", "").strip()
        or os.getenv("LBG_OLLAMA_TURBO_MODEL", "").strip()
        or DEFAULT_VISIO_MODEL
    )

    light_url = (
        os.getenv("LBG_OLLAMA_LIGHT_URL", "").strip()
        or os.getenv("OLLAMA_BASE_URL", "").strip()
        or "http://192.168.0.111:11434"
    ).rstrip("/")
    light_model = (
        req
        or os.getenv("LBG_VISIO_LIGHT_MODEL", "").strip()
        or os.getenv("LBG_OLLAMA_LIGHT_MODEL", "").strip()
        or DEFAULT_VISIO_MODEL
    )

    candidates: list[tuple[str, str, bool]] = []
    now = time.time()
    if turbo_enabled and turbo_url and now >= _TURBO_COOLDOWN_UNTIL:
        candidates.append((turbo_url, turbo_model, True))

    if light_url:
        candidates.append((light_url, light_model, False))
        if light_model != LIGHT_FAST_MODEL:
            candidates.append((light_url, LIGHT_FAST_MODEL, False))

    return candidates


def reset_turbo_cooldown() -> None:
    """Utilitaire tests/ops pour réinitialiser le cooldown Turbo."""
    global _TURBO_COOLDOWN_UNTIL
    _TURBO_COOLDOWN_UNTIL = 0.0


def _trip_turbo_cooldown() -> None:
    global _TURBO_COOLDOWN_UNTIL
    try:
        cd = max(10.0, float(os.getenv("LBG_OLLAMA_TURBO_COOLDOWN_S", "90")))
    except ValueError:
        cd = 90.0
    _TURBO_COOLDOWN_UNTIL = time.time() + cd


def _is_openai_base(host: str) -> bool:
    u = (host or "").strip().rstrip("/")
    return u.endswith("/v1") or ":8085" in u


def _openai_v1_base(host: str) -> str:
    u = (host or "").strip().rstrip("/")
    return u if u.endswith("/v1") else f"{u}/v1"


def _messages_to_openai(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convertit les messages (dont le champ Ollama `images`) vers le format OpenAI Vision."""
    out: list[dict[str, Any]] = []
    for m in messages:
        role = str(m.get("role") or "user")
        content = m.get("content") or ""
        imgs = m.get("images")
        if isinstance(imgs, list) and imgs:
            parts: list[dict[str, Any]] = [{"type": "text", "text": str(content)}]
            for b64 in imgs:
                if isinstance(b64, str) and b64.strip():
                    parts.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64.strip()}"},
                        }
                    )
            out.append({"role": role, "content": parts})
        else:
            out.append({"role": role, "content": str(content)})
    return out


async def _stream_single_openai(
    client: httpx.AsyncClient,
    *,
    host: str,
    model: str,
    messages: list[dict[str, Any]],
    num_predict: int,
    temperature: float,
) -> AsyncIterator[str]:
    """Yield chaque fragment texte d'un appel OpenAI-compatible `/v1/chat/completions` streamé."""
    payload = {
        "model": model,
        "messages": _messages_to_openai(messages),
        "stream": True,
        "max_tokens": num_predict,
        "temperature": temperature,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    async with client.stream("POST", f"{_openai_v1_base(host)}/chat/completions", json=payload) as resp:
        if resp.status_code != 200:
            body_bytes = await resp.aread()
            detail = body_bytes.decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"openai_http_{resp.status_code}:{detail}")

        async for raw_line in resp.aiter_lines():
            line = raw_line.strip()
            if not line or line.startswith(":"):
                continue
            if line.startswith("data:"):
                line = line[5:].strip()
            if not line or line == "[DONE]":
                if line == "[DONE]":
                    break
                continue
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(chunk, dict) and chunk.get("error"):
                raise RuntimeError(f"openai_error:{chunk.get('error')}")
            choices = chunk.get("choices") if isinstance(chunk, dict) else None
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                delta = choices[0].get("delta")
                if isinstance(delta, dict):
                    tok = delta.get("content")
                    if isinstance(tok, str) and tok:
                        yield tok


async def _stream_single_ollama(
    client: httpx.AsyncClient,
    *,
    host: str,
    model: str,
    messages: list[dict[str, Any]],
    num_predict: int,
    temperature: float,
    keep_alive: str,
) -> AsyncIterator[str]:
    """Yield chaque fragment `message.content` d'un appel Ollama `/api/chat` streamé."""
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "think": False,
        "keep_alive": keep_alive,
        "options": {
            "num_predict": num_predict,
            "temperature": temperature,
        },
    }
    async with client.stream("POST", f"{host}/api/chat", json=payload) as resp:
        if resp.status_code != 200:
            body_bytes = await resp.aread()
            detail = body_bytes.decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"ollama_http_{resp.status_code}:{detail}")

        async for raw_line in resp.aiter_lines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue
            if chunk.get("error"):
                raise RuntimeError(f"ollama_error:{chunk.get('error')}")
            msg = chunk.get("message")
            if isinstance(msg, dict):
                tok = msg.get("content")
                if isinstance(tok, str) and tok:
                    yield tok
            if chunk.get("done") is True:
                break


def _strip_images(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in m.items() if k != "images"} for m in messages]


def _turbo_read_timeout_s() -> float:
    try:
        return max(15.0, min(float(os.getenv("LBG_OLLAMA_TURBO_CHAT_TIMEOUT_S", "45")), 120.0))
    except ValueError:
        return 45.0


def _visio_keep_alive() -> str:
    return (
        os.getenv("LBG_VISIO_KEEP_ALIVE", "").strip()
        or os.getenv("LBG_OLLAMA_TURBO_KEEP_ALIVE", "10m").strip()
        or "10m"
    )


async def warmup_visio_model(
    model: str | None = None,
    *,
    client_factory: Any = None,
) -> dict[str, Any]:
    """Précharge le modèle Visio en VRAM (endpoint Ollama officiel ``messages: []``)."""
    candidates = resolve_visio_candidates(model)
    if not candidates:
        return {"ok": False, "error": "no_ollama_candidate"}

    keep_alive = _visio_keep_alive()
    last_err = ""
    for host, mdl, is_turbo in candidates:
        timeout = httpx.Timeout(_turbo_read_timeout_s() if is_turbo else 60.0, connect=1.5 if is_turbo else 4.0)
        t0 = time.monotonic()
        try:
            cm = (
                client_factory(timeout=timeout)
                if client_factory is not None
                else httpx.AsyncClient(timeout=timeout)
            )
            async with cm as client:
                if _is_openai_base(host):
                    r = await client.get(f"{_openai_v1_base(host)}/models")
                else:
                    r = await client.post(
                        f"{host}/api/chat",
                        json={"model": mdl, "messages": [], "keep_alive": keep_alive},
                    )
            if r.status_code == 200:
                return {
                    "ok": True,
                    "host": host,
                    "model": mdl,
                    "turbo": is_turbo,
                    "load_ms": int((time.monotonic() - t0) * 1000),
                }
            last_err = f"{host}:http_{r.status_code}"
            if is_turbo:
                _trip_turbo_cooldown()
        except Exception as exc:  # noqa: BLE001
            last_err = f"{host}:{exc}"
            if is_turbo:
                _trip_turbo_cooldown()
    return {"ok": False, "error": last_err[:200] or "warmup_failed"}


async def stream_visio_turn(
    prompt: str,
    *,
    history: list[dict[str, Any]] | None = None,
    image_b64: str | None = None,
    model: str | None = None,
    system_prompt: str | None = None,
    num_predict: int = 180,
    temperature: float = 0.55,
    client_factory: Any = None,
) -> AsyncIterator[bytes]:
    """Flux SSE temps réel pour le Mode Visio Lia (start → delta*/sentence* → done | error)."""
    t0 = time.monotonic()
    clean_img = _normalize_image_b64(image_b64)
    messages = build_visio_messages(
        prompt,
        history=history,
        image_b64=clean_img or None,
        system_prompt=system_prompt,
    )
    candidates = resolve_visio_candidates(model)
    if not candidates:
        yield sse_frame("error", {"ok": False, "error": "no_ollama_candidate"})
        return

    keep_alive = _visio_keep_alive()
    last_err = ""

    for host, mdl, is_turbo in candidates:
        connect_s = 1.5 if is_turbo else 4.0
        read_s = _turbo_read_timeout_s() if is_turbo else 60.0
        timeout = httpx.Timeout(read_s, connect=connect_s)

        # Si image présente, on tente avec image puis sans image si le modèle refuse la vision
        attempts: list[tuple[list[dict[str, Any]], bool]] = [(messages, bool(clean_img))]
        if clean_img:
            attempts.append((_strip_images(messages), False))

        for attempt_msgs, with_img in attempts:
            full_parts: list[str] = []
            sbuf = SentenceBuffer()
            sent_index = 0
            first_token_ms: int | None = None
            started = False

            try:
                cm = (
                    client_factory(timeout=timeout)
                    if client_factory is not None
                    else httpx.AsyncClient(timeout=timeout)
                )
                async with cm as client:
                    if _is_openai_base(host):
                        token_iter = _stream_single_openai(
                            client,
                            host=host,
                            model=mdl,
                            messages=attempt_msgs,
                            num_predict=max(48, min(int(num_predict), 512)),
                            temperature=float(temperature),
                        )
                    else:
                        token_iter = _stream_single_ollama(
                            client,
                            host=host,
                            model=mdl,
                            messages=attempt_msgs,
                            num_predict=max(48, min(int(num_predict), 512)),
                            temperature=float(temperature),
                            keep_alive=keep_alive,
                        )
                    async for tok in token_iter:
                        if not started:
                            started = True
                            first_token_ms = int((time.monotonic() - t0) * 1000)
                            yield sse_frame(
                                "start",
                                {
                                    "ok": True,
                                    "host": host,
                                    "model": mdl,
                                    "turbo": is_turbo,
                                    "has_image": with_img,
                                    "vision_fallback": bool(clean_img and not with_img),
                                    "first_token_ms": first_token_ms,
                                },
                            )
                            yield b": flush\n\n"

                        full_parts.append(tok)
                        yield sse_frame("delta", {"content": tok})

                        for sentence in sbuf.push(tok):
                            yield sse_frame("sentence", {"index": sent_index, "text": sentence})
                            sent_index += 1

                if full_parts:
                    for tail in sbuf.flush():
                        yield sse_frame("sentence", {"index": sent_index, "text": tail})
                        sent_index += 1
                    total_ms = int((time.monotonic() - t0) * 1000)
                    yield sse_frame(
                        "done",
                        {
                            "ok": True,
                            "content": "".join(full_parts).strip(),
                            "model": mdl,
                            "host": host,
                            "turbo": is_turbo,
                            "has_image": with_img,
                            "vision_fallback": bool(clean_img and not with_img),
                            "first_token_ms": first_token_ms or total_ms,
                            "total_ms": total_ms,
                            "sentences": sent_index,
                        },
                    )
                    return

                last_err = f"empty_stream:{host}:{mdl}"
                if is_turbo and not with_img:
                    _trip_turbo_cooldown()
            except Exception as exc:  # noqa: BLE001
                last_err = f"{host}:{mdl}:{exc}"
                # Si des tokens ont déjà été envoyés, ne pas relancer un autre modèle par-dessus
                if started:
                    for tail in sbuf.flush():
                        yield sse_frame("sentence", {"index": sent_index, "text": tail})
                        sent_index += 1
                    yield sse_frame("error", {"ok": False, "error": last_err[:240]})
                    return
                if is_turbo and not (with_img and "http_400" in last_err):
                    _trip_turbo_cooldown()
                    break  # Injoignable/timeout sur .10 → inutile de retenter sans image sur .10

    yield sse_frame("error", {"ok": False, "error": last_err[:240] or "visio_stream_failed"})
