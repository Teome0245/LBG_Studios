"""Tests unitaires intégration OpenSource Lab Ép. 12 : Lot 1 (inspect_image), Lot 3 (blender_visual_check + skills) et Lot 4 (claude_queue_runner)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

_REPO_ROOT = Path(__file__).resolve().parents[5]
_OVERLAY_DIR = Path(__file__).resolve().parent.parent
_TOOLS_DIR = _REPO_ROOT / "tools"
_SCE_DIR = _TOOLS_DIR / "studio_content_engine"

for _p in (str(_REPO_ROOT), str(_OVERLAY_DIR), str(_TOOLS_DIR), str(_SCE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if "src.http_timeouts" not in sys.modules:
    _fake_src = sys.modules.setdefault("src", types.ModuleType("src"))
    _fake_timeouts = types.ModuleType("src.http_timeouts")
    _fake_timeouts.httpx_timeout = lambda read=30.0: read
    _fake_timeouts.httpx_timeout_stream = lambda read=30.0: read
    _fake_settings = types.ModuleType("src.settings")

    class _Settings:
        ollama_base_url = "http://192.168.0.111:11434"
        httpx_agent_capabilities_read_s = 5.0
        httpx_stream_read_timeout_s = 90.0

    _fake_settings.get_settings = lambda: _Settings()
    sys.modules["src.http_timeouts"] = _fake_timeouts
    sys.modules["src.settings"] = _fake_settings

import blender_visual_check as bvc  # noqa: E402
import claude_queue_runner as cqr  # noqa: E402
import gladys_agent_loop as gal  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import gladys_skill_factory as gsf  # noqa: E402

_PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00"
    b"\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _FakeAsyncClient:
    def __init__(self, handler):
        self._handler = handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url: str, **kwargs):
        return self._handler("GET", url, None)

    async def post(self, url: str, json=None, **kwargs):
        return self._handler("POST", url, json)


# --- Lot 1 : inspect_image ---


def test_inspect_image_registered_and_read_only() -> None:
    schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
    assert "inspect_image" in gdt.TOOL_DISPATCH
    assert "inspect_image" in schema_names
    assert gal.requires_confirmation("inspect_image", {"path": "capture.png"}) is False

    tools = gal.select_tools_for_prompt("Vérifie le rendu capture.png par rapport à la maquette")
    assert "inspect_image" in tools


def test_inspect_image_validation_and_dry_run(tmp_path: Path) -> None:
    missing = asyncio.run(gdt.inspect_image(str(tmp_path / "absent.png"), dry_run=True))
    assert missing["ok"] is False
    assert missing["error"] == "file_not_found"

    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("hello", encoding="utf-8")
    bad_ext = asyncio.run(gdt.inspect_image(str(txt_file), dry_run=True))
    assert bad_ext["ok"] is False
    assert bad_ext["error"] == "unsupported_extension"

    img = tmp_path / "render.png"
    ref = tmp_path / "ref.png"
    img.write_bytes(_PNG_1X1)
    ref.write_bytes(_PNG_1X1)

    res = asyncio.run(gdt.inspect_image(str(img), ref_path=str(ref), dry_run=True))
    assert res["ok"] is True
    assert res["dry_run"] is True
    assert res["has_reference"] is True
    assert len(res["images"]) == 2
    assert "maquette de référence" in res["question"]


def test_inspect_image_openai_and_ollama_fallback(tmp_path: Path) -> None:
    img = tmp_path / "render.png"
    ref = tmp_path / "ref.png"
    img.write_bytes(_PNG_1X1)
    ref.write_bytes(_PNG_1X1)

    captured_payload: dict = {}

    def handler_openai(method: str, url: str, body: dict | None):
        resp = MagicMock()
        if method == "GET" and url.endswith("/models"):
            resp.status_code = 200
            resp.json.return_value = {"data": [{"id": "qwen4-35b-a3b"}]}
            return resp
        if method == "POST" and url.endswith("/chat/completions"):
            captured_payload.update(body or {})
            resp.status_code = 200
            resp.json.return_value = {
                "model": "qwen4-35b-a3b",
                "choices": [{"message": {"content": "1. Cockpit trop petit\n2. Tuyère manquante\n3. Trop sombre"}}],
            }
            return resp
        resp.status_code = 404
        return resp

    with patch.object(gdt.httpx, "AsyncClient", return_value=_FakeAsyncClient(handler_openai)):
        res = asyncio.run(
            gdt.inspect_image(str(img), ref_path=str(ref), endpoint_url="http://192.168.0.10:8086/v1")
        )
    assert res["ok"] is True
    assert "Cockpit trop petit" in res["analysis"]
    parts = captured_payload["messages"][0]["content"]
    assert sum(1 for p in parts if p.get("type") == "image_url") == 2

    def handler_ollama_fallback(method: str, url: str, body: dict | None):
        resp = MagicMock()
        if ":8085" in url or ":8086" in url:
            raise OSError("down")
        if url.endswith("/api/chat"):
            resp.status_code = 200
            resp.json.return_value = {"message": {"content": "Fallback Ollama OK : 1. Flotte au-dessus du sol"}}
            return resp
        resp.status_code = 500
        return resp

    with patch.object(gdt.httpx, "AsyncClient", return_value=_FakeAsyncClient(handler_ollama_fallback)):
        res_ol = asyncio.run(gdt.inspect_image(str(img)))
    assert res_ol["ok"] is True
    assert "Fallback Ollama OK" in res_ol["analysis"]


def test_inspect_image_sends_bearer_auth_to_strata_8080(tmp_path: Path, monkeypatch) -> None:
    img = tmp_path / "render.png"
    img.write_bytes(_PNG_1X1)
    monkeypatch.setenv("LBG_GLADYS_TURBO_API_KEY", "sk-strata-demo-secret")

    seen_headers: list[dict] = []

    class _HeaderCaptureClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, headers=None, **kwargs):
            seen_headers.append({"method": "GET", "url": url, "headers": dict(headers or {})})
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {"data": [{"id": "qwen4-35b-a3b-ud-iq3_xxs"}]}
            return resp

        async def post(self, url: str, json=None, headers=None, **kwargs):
            seen_headers.append({"method": "POST", "url": url, "headers": dict(headers or {})})
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {
                "model": "qwen4-35b-a3b-ud-iq3_xxs",
                "choices": [{"message": {"content": "Strata Bearer OK"}}],
            }
            return resp

    with patch.object(gdt.httpx, "AsyncClient", return_value=_HeaderCaptureClient()):
        res = asyncio.run(gdt.inspect_image(str(img), endpoint_url="http://192.168.0.10:8080/v1"))
    assert res["ok"] is True
    assert res["analysis"] == "Strata Bearer OK"
    assert len(seen_headers) == 2
    assert all(h["headers"].get("Authorization") == "Bearer sk-strata-demo-secret" for h in seen_headers)


def test_win10_pc_mode_status_and_studio_ia(monkeypatch) -> None:
    monkeypatch.setenv("LBG_WINDOWS_AGENT_URL", "http://192.168.0.10:5005")
    seen: list[tuple[str, str, dict | None]] = []

    class _ModeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url: str, **kwargs):
            seen.append(("GET", url, None))
            resp = MagicMock(status_code=200, content=b"{}")
            resp.json.return_value = {"ok": True, "inferred_mode": "bureau"}
            return resp

        async def post(self, url: str, json=None, **kwargs):
            seen.append(("POST", url, json))
            resp = MagicMock(status_code=200, content=b"{}")
            resp.json.return_value = {"ok": True, "mode": "studio_ia"}
            return resp

    with patch.object(gdt.httpx, "AsyncClient", return_value=_ModeClient()):
        r_status = asyncio.run(gdt.win10_pc_mode("status"))
        r_studio = asyncio.run(gdt.win10_pc_mode("studio_ia", start_strata=True, dry_run=True))
    assert r_status["ok"] is True and r_status["inferred_mode"] == "bureau"
    assert r_studio["ok"] is True and r_studio["mode"] == "studio_ia"
    assert seen[0] == ("GET", "http://192.168.0.10:5005/pc/mode", None)
    assert seen[1][0] == "POST" and seen[1][1] == "http://192.168.0.10:5005/pc/mode"
    assert seen[1][2] == {
        "mode": "studio_ia",
        "start_strata": True,
        "vr": False,
        "battlenet": False,
        "dry_run": True,
    }


def test_win10_pc_mode_rejects_invalid_mode() -> None:
    res = asyncio.run(gdt.win10_pc_mode("invalid_mode"))
    assert res["ok"] is False
    assert res["error"] == "invalid_mode"


# --- Lot 3 : blender_visual_check + skills DoD ---


def test_blender_visual_check_framing_and_cli_dry_run(tmp_path: Path, capsys) -> None:
    ns = bvc.parse_check_args(
        ["--background", "-P", "bvc.py", "--", "--glb", "cargo.glb", "--out-dir", str(tmp_path), "--views", "avant,profil"]
    )
    assert ns.glb == "cargo.glb"
    assert ns.views == "avant,profil"

    framing = bvc.compute_camera_framing((-5.0, -10.0, 0.0), (5.0, 10.0, 6.0), "avant")
    assert framing["center"] == [0.0, 0.0, 3.0]
    assert framing["distance"] > framing["radius"]

    rc = bvc.main(["--glb", "cargo.glb", "--out-dir", str(tmp_path), "--dry-run"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert len(out["views"]) == 4

    report = bvc.build_visual_report(
        Path("cargo.glb"),
        tmp_path,
        [{"view": "avant", "path": "a.png"}],
        {"triangles": 1240, "unapplied_scales": []},
    )
    assert Path(report["report_path"]).is_file()


def test_blender_visual_check_sheets_and_skills_audit(tmp_path: Path) -> None:
    v1 = tmp_path / "cargo-avant.png"
    v2 = tmp_path / "cargo-profil.png"
    ref = tmp_path / "ref.png"
    v1.write_bytes(_PNG_1X1)
    v2.write_bytes(_PNG_1X1)
    ref.write_bytes(_PNG_1X1)

    cmp_res = bvc.compose_comparison_sheet(v1, ref, tmp_path / "compare.png")
    sheet_res = bvc.compose_contact_sheet([v1, v2], tmp_path / "contact.png")
    try:
        import PIL  # noqa: F401

        assert cmp_res["ok"] is True and (tmp_path / "compare.png").is_file()
        assert sheet_res["ok"] is True and (tmp_path / "contact.png").is_file()
    except ImportError:
        assert cmp_res["reason"] == "pillow_unavailable"

    audit = gsf.audit_skills_directory()
    assert audit["ok"] is True
    assert audit["missing_dod"] == []
    names = {d["skill"]: d for d in audit["details"]}
    assert names["gladys-visual-review"]["ok"] is True
    assert names["gladys-blender-pipeline-143"]["ok"] is True


# --- Lot 4 : claude_queue_runner timeout + mesures.jsonl + manage_claude_queue ---


def test_claude_queue_runner_usage_timeout_and_mesures(tmp_path: Path) -> None:
    raw_json = json.dumps(
        {
            "num_turns": 4,
            "total_cost_usd": 0.0,
            "usage": {"input_tokens": 1200, "output_tokens": 350, "cache_read_input_tokens": 9000, "cache_creation_input_tokens": 500},
        }
    )
    u = cqr.extract_claude_usage(raw_json)
    assert u["requetes"] == 4
    assert u["entree"] == 1200
    assert u["sortie"] == 350
    assert u["cache"] == 9500

    prompt = cqr.build_atomic_prompt(
        "Cargo spatial",
        cotes="26m long",
        ref_images=["dessins/cargo.png"],
        dod="pytest",
    )
    assert "Cargo spatial" in prompt and "NOTES.md" in prompt

    qpath = tmp_path / "queue.json"
    mpath = tmp_path / "mesures.jsonl"
    log_dir = tmp_path / "logs"
    task_ok = {"id": "t_ok", "title": "Piece 1", "prompt": "Test", "verify_cmd": "", "status": "pending"}
    task_to = {"id": "t_to", "title": "Piece 2", "prompt": "Slow", "verify_cmd": "", "status": "pending", "timeout_s": 30}
    cqr.save_queue({"version": 1, "tasks": [task_ok, task_to]}, qpath)

    with patch.object(cqr, "DEFAULT_LOG_DIR", log_dir):
        ok_proc = MagicMock(returncode=0, stdout=raw_json, stderr="")
        with patch.object(cqr.subprocess, "run", return_value=ok_proc):
            assert cqr.run_task(task_ok, cqr.load_queue(qpath), qpath, backend="win10", profile="qwen4", mesures_path=mpath) is True

        with patch.object(cqr.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="claude", timeout=30)):
            assert cqr.run_task(task_to, cqr.load_queue(qpath), qpath, backend="110", mesures_path=mpath) is False

    summary = cqr.summarize_mesures(mpath)
    assert summary["total"] == 2
    assert summary["ok_count"] == 1
    assert summary["hors_delai_count"] == 1
    assert summary["tokens"]["entree"] == 1200

    q_after = cqr.load_queue(qpath)
    assert q_after["tasks"][0]["fin"] == "ok"
    assert q_after["tasks"][1]["fin"] == "hors_delai"
    assert q_after["tasks"][1]["exit_code"] == 124


def test_manage_claude_queue_add_with_profile_and_metrics(tmp_path: Path) -> None:
    qfile = tmp_path / "queue.json"
    mfile = tmp_path / "mesures.jsonl"
    cqr.append_mesure(
        {"task_id": "t1", "backend": "win10", "profile": "qwen4", "duree_s": 12.5, "fin": "ok", "entree": 500, "sortie": 200, "cache": 1000},
        path=mfile,
    )
    resp_idle = MagicMock(status_code=200)
    resp_idle.json.return_value = [{"id": 0, "is_processing": False}]
    with patch.object(gdt.httpx, "get", return_value=resp_idle):
        added = asyncio.run(
            gdt.manage_claude_queue(
                action="add",
                task_id="qwen4_task",
                title="Test Qwen4",
                prompt="Construis cargo.py",
                timeout_s=900,
                model_profile="qwen4",
                queue_path=str(qfile),
            )
        )
        assert added["ok"] is True
        assert added["task"]["timeout_s"] == 900
        assert added["task"]["model_profile"] == "qwen4"

        met = asyncio.run(gdt.manage_claude_queue(action="metrics", mesures_path=str(mfile), queue_path=str(qfile)))
        assert met["ok"] is True
        assert met["total"] == 1
        assert met["ok_count"] == 1
        assert met["tokens"]["cache"] == 1000


def test_pc_sort_images_and_image_to_vrm_registration_and_routing() -> None:
    schema_names = {s["function"]["name"] for s in gdt.OPENAI_TOOLS_SCHEMA}
    assert "pc_sort_images" in gdt.TOOL_DISPATCH
    assert "image_to_vrm_pipeline" in gdt.TOOL_DISPATCH
    assert "pc_sort_images" in schema_names
    assert "image_to_vrm_pipeline" in schema_names

    t_sort = gal.select_tools_for_prompt(r"Trie les images du dossier O:\OneDrive\Photos\Inspiration pour MMORPG")
    assert "pc_sort_images" in t_sort

    t_vrm = gal.select_tools_for_prompt("Génère un avatar VRM depuis cette image d'inspiration")
    assert "image_to_vrm_pipeline" in t_vrm

    assert gal.requires_confirmation("pc_sort_images", {"path": r"O:\x", "dry_run": True}) is False
    assert gal.requires_confirmation("pc_sort_images", {"path": r"O:\x", "dry_run": False}) is True
    assert gal.requires_confirmation("pc_sort_images", {"path": r"O:\x"}) is False
    assert gal.requires_confirmation("pc_sort_images", {"action": "status"}) is False
    assert gal.requires_confirmation("pc_sort_images", {"action": "stop"}) is False
    assert gal.requires_confirmation("pc_sort_images", {"action": "start_bg", "path": r"O:\x"}) is True


def test_gladys_loop_synthesizes_directly_when_llm_fails_after_successful_tool() -> None:
    import httpx

    call_count = 0

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url: str, **kwargs):
            resp = MagicMock(status_code=200)
            resp.json.return_value = [{"id": 0, "is_processing": False}]
            return resp

        async def post(self, url: str, json=None, **kwargs):
            nonlocal call_count
            call_count += 1
            assert "111:11434" not in url, f"Ne doit pas basculer sur .111 après un outil réussi ({url})"
            if call_count == 1:
                resp = MagicMock(status_code=200)
                resp.json.return_value = {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {"name": "list_dir", "arguments": '{"path": "."}'},
                                    }
                                ],
                            }
                        }
                    ]
                }
                return resp
            raise httpx.ReadTimeout("timeout simulate")

    async def _fake_exec(tool_name: str, arguments: dict | str):
        return {"ok": True, "path": ".", "entries": ["a.py", "b.py"]}

    with (
        patch.object(gal, "get_active_workspace_label", return_value="/tmp/ws"),
        patch.object(gal, "_resolve_gladys_turbo", return_value=None),
        patch.object(gal, "_is_heavy_slot_busy", return_value=False),
        patch.object(gal.httpx, "AsyncClient", _FakeClient),
        patch.object(gal, "execute_tool_call", side_effect=_fake_exec),
    ):
        res = asyncio.run(gal.run_gladys_dev_agent("Liste le dossier courant", max_turns=3))

    assert res["ok"] is True
    assert res["provider"] != "ollama_fallback_111"
    assert "list_dir" in res["content"]
    assert "ReadTimeout" in res["content"]


def test_gladys_loop_short_circuits_pc_sort_images_bg_control() -> None:
    llm_calls = 0

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url: str, **kwargs):
            resp = MagicMock(status_code=200)
            resp.json.return_value = [{"id": 0, "is_processing": False}]
            return resp

        async def post(self, url: str, json=None, **kwargs):
            nonlocal llm_calls
            llm_calls += 1
            resp = MagicMock(status_code=200)
            resp.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_bg",
                                    "type": "function",
                                    "function": {
                                        "name": "pc_sort_images",
                                        "arguments": '{"action": "start_bg", "path": "O:\\\\insp"}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            }
            return resp

    async def _fake_exec(tool_name: str, arguments: dict | str):
        return {
            "ok": True,
            "state": "running",
            "pid": 12345,
            "folder": r"O:\insp",
            "moved_total": 40,
            "remaining_in_root": 400,
        }

    with (
        patch.object(gal, "get_active_workspace_label", return_value="/tmp/ws"),
        patch.object(gal, "_resolve_gladys_turbo", return_value=None),
        patch.object(gal, "_is_heavy_slot_busy", return_value=False),
        patch.object(gal.httpx, "AsyncClient", _FakeClient),
        patch.object(gal, "execute_tool_call", side_effect=_fake_exec),
    ):
        res = asyncio.run(gal.run_gladys_dev_agent(r'Lance pc_sort_images action="start_bg" sur O:\insp', max_turns=4))

    assert llm_calls == 1
    assert res["ok"] is True
    assert "running" in res["content"]
    assert "12345" in res["content"]
    assert "pc_sort_images" in res["content"]
