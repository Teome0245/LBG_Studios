"""Tests audit Ollama VM 110."""

from __future__ import annotations

import pytest

from team.ollama_audit import _model_available, audit_ollama_lan, ollama_base_url


def test_model_available_exact_and_prefix() -> None:
    installed = {"gemma4:26b", "gemma4:e2b"}
    assert _model_available("gemma4:26b", installed)
    assert not _model_available("phi4-mini:latest", installed)


def test_reason_heavy_route_precedes_legacy_ops_ollama_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROBE_OLLAMA_HEAVY_URL", raising=False)
    monkeypatch.setenv("LBG_REASON_HEAVY_BASE_URL", "http://192.168.0.110:8085/v1")
    monkeypatch.setenv("LBG_TEAM_OPS_OLLAMA_URL", "http://192.168.0.110:11434")

    assert ollama_base_url() == "http://192.168.0.110:8085/v1"


def test_audit_live_or_skip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LBG_DIALOGUE_LLM_MODEL", "gemma4:26b")
    monkeypatch.setenv("LBG_REASON_MODEL_FORGE", "gemma4:e2b")
    monkeypatch.setenv("LBG_JOBS_PLANNER_LLM_MODEL", "gemma4:e2b")
    out = audit_ollama_lan()
    assert "track" in out
    if out.get("ok"):
        assert out["model_count"] >= 1
        assert not out.get("gaps")


def test_audit_skips_cloud_dialogue_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ollama audit ignore dialogue_fast cloud — voir audit_dialogue_fast_cloud (Atlas)."""
    monkeypatch.setenv("LBG_DIALOGUE_FAST_MODEL", "llama-3.1-8b-instant")
    monkeypatch.setenv("LBG_DIALOGUE_FAST_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LBG_COMPANION_LLM_MODEL", "gemma4:e2b")
    monkeypatch.setenv("LBG_COMPANION_LLM_BASE_URL", "http://192.168.0.110:11434/v1")
    out = audit_ollama_lan()
    assert "track" in out
    if out.get("installed"):
        assert not any("dialogue_fast" in g for g in out.get("gaps") or [])


def test_reason_forge_profile_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LBG_REASON_MODEL_FORGE", raising=False)
    monkeypatch.delenv("LBG_REASON_MODEL_ROUTER", raising=False)
    monkeypatch.delenv("LBG_REASON_MODEL_JSON", raising=False)
    monkeypatch.delenv("LBG_REASON_MODEL_FAST", raising=False)
    monkeypatch.delenv("LBG_REASON_MODEL_CODE", raising=False)
    monkeypatch.delenv("LBG_REASON_MODEL_PM", raising=False)
    monkeypatch.delenv("LBG_REASON_MODEL_DIALOGUE", raising=False)
    monkeypatch.delenv("LBG_REASON_MODEL_UNCENSORED", raising=False)
    monkeypatch.delenv("LBG_REASON_LOCAL_MODEL", raising=False)
    monkeypatch.delenv("LBG_REASON_HEAVY_SINGLE_MODEL", raising=False)
    monkeypatch.delenv("LBG_DIALOGUE_LLM_MODEL_UNCENSORED", raising=False)
    from team.reason_llm import reason_local_model

    assert reason_local_model(profile="forge") == "huihui_ai/gemma-4-abliterated:E4b-qat"
    assert reason_local_model(profile="router") == "huihui_ai/qwen3.5-abliterated:2B"
    assert reason_local_model(profile="json") == "huihui_ai/qwen3.5-abliterated:2B"
    assert reason_local_model(profile="fast") == "huihui_ai/qwen3.5-abliterated:0.8B"
    assert reason_local_model(profile="code") == "huihui_ai/qwen3-coder-abliterated:30b"
    assert reason_local_model(profile="pm") == "huihui_ai/gemma-4-abliterated:12b-qat"
    assert reason_local_model(profile="dialogue") == "huihui_ai/gemma-4-abliterated:12b-qat"
    assert reason_local_model(profile="uncensored") == "huihui_ai/gemma-4-abliterated:12b-qat"


def test_heavy_single_model_override_applies_to_all_heavy_profiles(monkeypatch: pytest.MonkeyPatch) -> None:
    from team.reason_llm import reason_local_base_url, reason_local_model

    monkeypatch.setenv("LBG_REASON_HEAVY_BASE_URL", "http://192.168.0.110:8085/v1")
    monkeypatch.setenv("LBG_REASON_HEAVY_SINGLE_MODEL", "huihui_ai/qwen3-coder-abliterated:30b")
    monkeypatch.setenv("LBG_REASON_MODEL_PM", "some-other-model")

    for profile in ("default", "forge", "code", "pm", "dialogue", "uncensored", "chill"):
        assert reason_local_base_url(profile=profile) == "http://192.168.0.110:8085/v1"
        assert reason_local_model(profile=profile) == "huihui_ai/qwen3-coder-abliterated:30b"


def test_reason_llama_server_uses_openai_chat_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    from team import reason_llm

    requests: list[str] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": "ok"}}]}

    class FakeClient:
        def __init__(self, **_kwargs) -> None:
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def post(self, url: str, **_kwargs) -> FakeResponse:
            requests.append(url)
            return FakeResponse()

    monkeypatch.setattr(reason_llm.httpx, "Client", FakeClient)
    result = reason_llm._call_route(
        {
            "base_url": "http://192.168.0.110:8085/v1",
            "model": "huihui_ai/qwen3-coder-abliterated:30b",
            "tier": "local",
            "profile": "code",
        },
        system="system",
        user="prompt",
        temperature=0.1,
        max_tokens=8,
        timeout=1.0,
    )

    assert result["ok"] is True
    assert requests == ["http://192.168.0.110:8085/v1/chat/completions"]
