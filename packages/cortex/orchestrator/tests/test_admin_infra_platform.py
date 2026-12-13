"""Tests périmètre Atlas admin_infra (110/111/140/141/143/245/246). .112 et .142 décommissionnés."""

from __future__ import annotations

from team.admin_infra_platform import (
    admin_infra_perimeter,
    audit_admin_infra_platform,
    audit_platform_host,
    platform_host_specs,
)


def test_perimeter_includes_111_light() -> None:
    assert admin_infra_perimeter() == ["110", "111", "140", "141", "143", "245", "246"]
    ids = {s["perimeter_id"] for s in platform_host_specs()}
    assert {"110", "111", "140", "141", "143", "245", "246"}.issubset(ids)
    assert "112" not in ids
    assert "142" not in ids


def test_platform_specs_dual_llm_labels(monkeypatch) -> None:
    monkeypatch.delenv("LBG_ATLAS_PROBE_FRONT_LEGACY", raising=False)
    monkeypatch.setenv("LBG_REASON_HEAVY_BASE_URL", "http://192.168.0.110:8085/v1")
    specs = {s["id"]: s for s in platform_host_specs()}
    assert specs["llm_heavy_110"]["ollama_tier"] == "heavy"
    assert specs["llm_heavy_110"]["probes"] == [
        {"kind": "llama_server", "url": "http://192.168.0.110:8085/health"}
    ]
    assert specs["llm_light_111"]["ollama_tier"] == "light"
    assert "front_legacy_112" not in specs
    assert specs["hands_143"]["required"] is True
    assert specs["precu_245"]["required"] is False
    assert specs["prime_246"]["required"] is True
    assert any(p.get("url", "").endswith(":5005/healthz") for p in specs["hands_143"]["probes"])
    assert any(p["url"].endswith(":11434/api/tags") for p in specs["llm_light_111"]["probes"])


def test_front_legacy_112_opt_in_only(monkeypatch) -> None:
    monkeypatch.setenv("LBG_ATLAS_PROBE_FRONT_LEGACY", "1")
    specs = {s["id"]: s for s in platform_host_specs()}
    assert specs["front_legacy_112"]["required"] is False
    assert specs["front_legacy_112"]["host"] == "192.168.0.112"


def test_audit_platform_host_marks_ko_on_probe_failure(monkeypatch) -> None:
    def fake_probe(url: str, *, timeout: float = 4.0) -> dict:
        return {"url": url, "ok": False, "error": "down"}

    monkeypatch.setattr("team.admin_infra_platform._probe_http", fake_probe)
    spec = {
        "id": "precu_245",
        "label": "PreCU",
        "host": "192.168.0.245",
        "perimeter_id": "245",
        "role": "precu_runtime",
        "required": True,
        "probes": [{"kind": "http", "url": "http://192.168.0.245:8050/healthz"}],
    }
    out = audit_platform_host(spec)
    assert out["ok"] is False
    assert out["perimeter_id"] == "245"


def test_audit_platform_host_tcp_probe(monkeypatch) -> None:
    monkeypatch.setattr(
        "team.admin_infra_platform._probe_tcp",
        lambda host, port, **kw: {"host": host, "port": port, "ok": port == 22, "kind": "tcp"},
    )
    spec = {
        "id": "executor_141",
        "label": "LAN executor",
        "host": "192.168.0.141",
        "perimeter_id": "141",
        "role": "lan_executor",
        "required": True,
        "probes": [{"kind": "tcp", "port": 22}],
    }
    out = audit_platform_host(spec)
    assert out["ok"] is True
    assert out["perimeter_id"] == "141"


def test_audit_admin_infra_platform_structure(monkeypatch) -> None:
    monkeypatch.setenv("LBG_ATLAS_PROBE_FRONT_LEGACY", "0")
    monkeypatch.setattr(
        "team.admin_infra_platform.audit_ollama_lan",
        lambda **kw: {
            "ok": True,
            "track": "ollama_audit_dual_110_111",
            "recommendations": [],
            "gaps": [],
        },
    )
    monkeypatch.setattr(
        "team.admin_infra_platform.audit_dialogue_fast_cloud",
        lambda **kw: {
            "ok": True,
            "skipped": False,
            "track": "dialogue_fast_groq",
            "gaps": [],
            "warnings": [],
            "recommendations": [],
        },
    )
    monkeypatch.setattr(
        "team.admin_infra_platform.audit_platform_host",
        lambda spec: {
            "id": spec["id"],
            "perimeter_id": spec["perimeter_id"],
            "required": spec.get("required", True),
            "ok": spec["perimeter_id"] in ("110", "111", "140", "141", "143", "246"),
            "probes": [],
        },
    )
    out = audit_admin_infra_platform()
    assert out["track"] == "admin_infra_platform"
    # 6 requis (245 PreCU optionnel exclu du total)
    assert out["hosts_total"] == 6
    assert "111" in out["perimeter"]
    assert "141" in out["perimeter"]
    assert "143" in out["perimeter"]
    assert "142" not in out["perimeter"]
    assert "245" in out["perimeter"]
    assert any("optional-245" in g or "245" in g for g in out.get("gaps") or [])
    assert out["topology"]["llm_light"].startswith("192.168.0.111")
    assert "light_111_swap" in out


def test_check_light_111_swap_sticky_detection(monkeypatch) -> None:
    from unittest.mock import MagicMock
    import subprocess
    from team.admin_infra_platform import check_light_111_swap

    # Simule free -b avec swap saturé (2 Go / 2 Go) et 18 Go de RAM disponible
    fake_stdout = (
        "mem_total=25769803776 mem_avail=19327352832\n"
        "swap_total=2147483648 swap_used=2147315712\n"
    )
    fake_proc = MagicMock(returncode=0, stdout=fake_stdout, stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: fake_proc)

    res = check_light_111_swap("192.168.0.111")
    assert res["ok"] is True
    assert res["swap_used_pct"] >= 99.0
    assert res["mem_avail_pct"] >= 50.0
    assert res["sticky_swap"] is True
    assert res["status"] == "critical"


def test_remediate_light_111_swap_dry_run() -> None:
    from team.admin_infra_platform import remediate_light_111_swap

    res = remediate_light_111_swap(dry_run=True)
    assert res["ok"] is True
    assert res["dry_run"] is True
    assert res["agent"] == "Atlas"
    assert res["role"] == "admin_infra"
    assert any("lbg-laya-serve" in s for s in res["steps"])
    assert any("swappiness=10" in s for s in res["steps"])


def test_audit_admin_infra_platform_flags_swap_gap(monkeypatch) -> None:
    from unittest.mock import MagicMock
    import subprocess

    fake_stdout = (
        "mem_total=25769803776 mem_avail=19327352832\n"
        "swap_total=2147483648 swap_used=2147315712\n"
    )
    fake_proc = MagicMock(returncode=0, stdout=fake_stdout, stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: fake_proc)
    monkeypatch.setattr("team.admin_infra_platform.audit_ollama_lan", lambda **kw: {"ok": True, "gaps": []})
    monkeypatch.setattr("team.admin_infra_platform.audit_dialogue_fast_cloud", lambda **kw: {"ok": True})
    monkeypatch.setattr(
        "team.admin_infra_platform.audit_platform_host",
        lambda spec: {"id": spec["id"], "perimeter_id": spec["perimeter_id"], "required": True, "ok": True, "probes": []},
    )

    out = audit_admin_infra_platform()
    assert any("111-swap" in g for g in out.get("gaps", []))
    assert any("Atlas remédiation swap 111" in r for r in out.get("recommendations", []))

