"""Tests unitaires pour visio_stream (streaming SSE + découpage phrases + fallback)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

OVERLAY_DIR = Path(__file__).resolve().parents[1]
if str(OVERLAY_DIR) not in sys.path:
    sys.path.insert(0, str(OVERLAY_DIR))

import visio_stream as vs  # noqa: E402


def _parse_sse(raw_chunks: list[bytes]) -> list[tuple[str, dict[str, Any]]]:
    text = b"".join(raw_chunks).decode("utf-8")
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        lines = [ln for ln in block.splitlines() if ln and not ln.startswith(":")]
        if not lines:
            continue
        ev = "message"
        data_lines: list[str] = []
        for ln in lines:
            if ln.startswith("event:"):
                ev = ln.split(":", 1)[1].strip()
            elif ln.startswith("data:"):
                data_lines.append(ln.split(":", 1)[1].strip())
        if data_lines:
            events.append((ev, json.loads("\n".join(data_lines))))
    return events


def test_sentence_buffer_splits_naturally_and_flushes():
    sb = vs.SentenceBuffer()
    assert sb.push("Salut ") == []
    assert sb.push("Stève ! Comment ") == ["Salut Stève !"]
    assert sb.push("ça va aujourd'hui ? ") == ["Comment ça va aujourd'hui ?"]
    assert sb.push("Tout est **vert** sur le LAN") == []
    assert sb.flush() == ["Tout est vert sur le LAN"]


def test_sentence_buffer_splits_long_clause_on_comma():
    sb = vs.SentenceBuffer(min_chars=12, long_clause_chars=55)
    chunk = (
        "Je vois bien ton montage sur le bureau avec les trois écrans allumés, "
        "et franchement le rendu est propre"
    )
    out = sb.push(chunk)
    assert len(out) == 1
    assert out[0].endswith(",")
    assert sb.flush() == ["et franchement le rendu est propre"]


def test_build_visio_messages_handles_data_url_image_and_history():
    img = "data:image/jpeg;base64," + ("A" * 120)
    msgs = vs.build_visio_messages(
        "Tu vois quoi ?",
        history=[
            {"role": "user", "content": "Salut Lia"},
            {"role": "assistant", "content": "Salut Stève !"},
            {"role": "system", "content": "ignored"},
        ],
        image_b64=img,
    )
    assert msgs[0]["role"] == "system"
    assert len(msgs) == 4
    assert msgs[1] == {"role": "user", "content": "Salut Lia"}
    assert msgs[2] == {"role": "assistant", "content": "Salut Stève !"}
    assert msgs[3]["role"] == "user"
    assert msgs[3]["images"] == ["A" * 120]


class _FakeStreamResp:
    def __init__(self, status_code: int, lines: list[str], body: bytes = b""):
        self.status_code = status_code
        self._lines = lines
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self):
        for ln in self._lines:
            yield ln


class _FakeClient:
    def __init__(self, handler):
        self._handler = handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def stream(self, method: str, url: str, json: dict[str, Any]):
        return self._handler(method, url, json)


@pytest.mark.asyncio
async def test_stream_visio_turn_streams_tokens_and_sentences(monkeypatch):
    vs.reset_turbo_cooldown()
    monkeypatch.setenv("LBG_OLLAMA_TURBO_URL", "http://192.168.0.10:11434")
    monkeypatch.setenv("LBG_OLLAMA_LIGHT_URL", "http://192.168.0.111:11434")

    calls: list[str] = []

    def handler(_method: str, url: str, payload: dict[str, Any]):
        calls.append(url)
        assert payload["stream"] is True
        assert payload["think"] is False
        tokens = ["Salut ", "Stève ! ", "Je t'entends ", "très bien."]
        lines = [json.dumps({"message": {"content": t}, "done": False}) for t in tokens]
        lines.append(json.dumps({"done": True}))
        return _FakeStreamResp(200, lines)

    chunks = [
        c
        async for c in vs.stream_visio_turn(
            "Tu m'entends ?",
            client_factory=lambda timeout=None: _FakeClient(handler),
        )
    ]
    events = _parse_sse(chunks)
    names = [e[0] for e in events]
    assert names[0] == "start"
    assert events[0][1]["turbo"] is True
    assert "delta" in names
    sentences = [e[1]["text"] for e in events if e[0] == "sentence"]
    assert sentences == ["Salut Stève !", "Je t'entends très bien."]
    assert names[-1] == "done"
    assert events[-1][1]["content"] == "Salut Stève ! Je t'entends très bien."
    assert calls == ["http://192.168.0.10:11434/api/chat"]


@pytest.mark.asyncio
async def test_stream_visio_turn_falls_back_from_turbo_to_light(monkeypatch):
    vs.reset_turbo_cooldown()
    monkeypatch.setenv("LBG_OLLAMA_TURBO_URL", "http://192.168.0.10:11434")
    monkeypatch.setenv("LBG_OLLAMA_LIGHT_URL", "http://192.168.0.111:11434")

    seen_urls: list[str] = []

    def handler(_method: str, url: str, _payload: dict[str, Any]):
        seen_urls.append(url)
        if ".10:" in url:
            raise RuntimeError("connect timeout")
        lines = [
            json.dumps({"message": {"content": "Je suis là en secours !"}, "done": False}),
            json.dumps({"done": True}),
        ]
        return _FakeStreamResp(200, lines)

    chunks = [
        c
        async for c in vs.stream_visio_turn(
            "Coucou",
            client_factory=lambda timeout=None: _FakeClient(handler),
        )
    ]
    events = _parse_sse(chunks)
    assert events[0][0] == "start"
    assert events[0][1]["turbo"] is False
    assert ".111:" in events[0][1]["host"]
    assert events[-1][0] == "done"
    assert events[-1][1]["content"] == "Je suis là en secours !"
    assert len(seen_urls) == 2
    vs.reset_turbo_cooldown()


@pytest.mark.asyncio
async def test_warmup_visio_model_preloads_turbo(monkeypatch):
    vs.reset_turbo_cooldown()
    monkeypatch.setenv("LBG_OLLAMA_TURBO_URL", "http://192.168.0.10:11434")

    class _Resp:
        status_code = 200

    class _PostClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json):
            assert url == "http://192.168.0.10:11434/api/chat"
            assert json["messages"] == []
            return _Resp()

    res = await vs.warmup_visio_model(client_factory=lambda timeout=None: _PostClient())
    assert res["ok"] is True
    assert res["turbo"] is True
    assert res["host"] == "http://192.168.0.10:11434"


@pytest.mark.asyncio
async def test_visio_openai_llama_server_warmup_and_stream(monkeypatch):
    vs.reset_turbo_cooldown()
    monkeypatch.setenv("LBG_OLLAMA_TURBO_URL", "http://192.168.0.10:8085/v1")
    monkeypatch.setenv("LBG_OLLAMA_LIGHT_URL", "http://192.168.0.111:11434")

    class _GetResp:
        status_code = 200

    class _WarmupGetClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url):
            assert url == "http://192.168.0.10:8085/v1/models"
            return _GetResp()

    warm = await vs.warmup_visio_model(client_factory=lambda timeout=None: _WarmupGetClient())
    assert warm["ok"] is True
    assert warm["turbo"] is True
    assert warm["host"] == "http://192.168.0.10:8085/v1"

    calls: list[str] = []

    def handler(_method: str, url: str, payload: dict[str, Any]):
        calls.append(url)
        assert payload["stream"] is True
        lines = [
            f"data: {json.dumps({'choices': [{'delta': {'content': 'Coucou '}}]})}",
            f"data: {json.dumps({'choices': [{'delta': {'content': 'Stève ! '}}]})}",
            f"data: {json.dumps({'choices': [{'delta': {'content': 'Vision prête.'}}]})}",
            "data: [DONE]",
        ]
        return _FakeStreamResp(200, lines)

    chunks = [
        c
        async for c in vs.stream_visio_turn(
            "Tu me vois ?",
            image_b64="data:image/jpeg;base64," + ("B" * 120),
            client_factory=lambda timeout=None: _FakeClient(handler),
        )
    ]
    events = _parse_sse(chunks)
    assert events[0][0] == "start"
    assert events[0][1]["turbo"] is True
    assert events[0][1]["has_image"] is True
    sentences = [e[1]["text"] for e in events if e[0] == "sentence"]
    assert sentences == ["Coucou Stève !", "Vision prête."]
    assert calls == ["http://192.168.0.10:8085/v1/chat/completions"]
    vs.reset_turbo_cooldown()


