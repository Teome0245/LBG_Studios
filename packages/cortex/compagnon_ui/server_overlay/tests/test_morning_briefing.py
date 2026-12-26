"""Tests unitaires Lot 4 : Briefing matinal parlé de Lia."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any
from unittest import mock

OVERLAY = Path(__file__).resolve().parent.parent
if str(OVERLAY) not in sys.path:
    sys.path.insert(0, str(OVERLAY))

import gladys_agent_loop as gal  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import morning_briefing as mb  # noqa: E402
import route_turn as rt  # noqa: E402


def test_compute_mmo_life_delta() -> None:
    prev = {
        "game_day": 420,
        "active_npcs": 350,
        "buildings_count": 94,
        "trails_cells": 3200,
        "active_event_title": "Ciel clair",
        "weather_label": "Calme",
        "anchor_holders": {"office:barman": "npc:jax"},
    }
    cur = {
        "game_day": 430,
        "active_npcs": 360,
        "buildings_count": 96,
        "trails_cells": 3351,
        "active_event_title": "Tempête de sable",
        "weather_label": "Tempête",
        "anchor_holders": {"office:barman": "npc:mira"},
    }
    delta = mb.compute_mmo_life_delta(cur, prev)
    assert delta["has_previous"] is True
    assert delta["day_delta"] == 10
    assert delta["npcs_delta"] == 10
    assert delta["buildings_delta"] == 2
    assert delta["trails_delta"] == 151
    assert delta["event_changed"] is True
    assert len(delta["successions"]) == 1


def test_summarize_stream_behaviors() -> None:
    evs = [
        {"kind": "show.start", "text": "Le spectacle démarre."},
        {"kind": "show.end", "text": "Fin du set."},
        {"kind": "show.start", "text": "Le spectacle démarre."},
        {"kind": "trade.buy", "text": "Échange au marché."},
    ]
    summary = mb.summarize_stream_behaviors(evs)
    assert summary["total_events"] == 4
    assert summary["by_kind"]["show.start"] == 2
    assert summary["top_behaviors"][0]["label"] == "spectacles"
    assert len(summary["highlights"]) == 2


def test_compose_spoken_briefing_respects_max_chars() -> None:
    payload = {
        "infra": {"kuma_reachable": True},
        "mmo_life": {
            "reachable": True,
            "game_day": 430,
            "active_npcs": 360,
            "buildings_count": 96,
            "trails_cells": 3351,
            "active_event_title": "Tempête de ferraille et de sable",
            "delta": {"npcs_delta": 5, "buildings_delta": 2, "trails_delta": 40, "successions": []},
            "behaviors": {"top_behaviors": [{"kind": "show.start", "label": "spectacles", "count": 4}]},
        },
        "nightly_crons": {"kuma_critical_alerts": [], "critical_count": 0, "warning_count": 1, "events_count": 12},
    }
    txt = mb.compose_spoken_briefing(payload, max_chars=480)
    assert len(txt) <= 480
    assert "Bonjour Teome" in txt
    assert "Scrapaltaï" in txt
    assert "360 PNJ" in txt
    assert "spectacles" in txt


def test_build_morning_briefing_degrades_gracefully_offline(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"mmo": {"game_day": 420, "active_npcs": 350, "buildings_count": 96, "trails_cells": 3300}}), encoding="utf-8")

    fake_events = [
        {"ts_epoch": time.time() - 60, "source": "uptime_kuma", "severity": "critical", "summary": "service down"},
    ]

    class FakeResp:
        def __init__(self, status_code: int, payload: Any = None):
            self.status_code = status_code
            self._payload = payload or {}
            self.headers = {"content-type": "application/json"}
            self.text = json.dumps(self._payload)

        def json(self) -> Any:
            return self._payload

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> FakeResp:
            raise OSError("network unreachable")

    class FakeSpool:
        @staticmethod
        def list_recent_events(limit: int = 200) -> list[dict[str, Any]]:
            return fake_events

    import httpx

    with mock.patch.object(httpx, "AsyncClient", FakeClient):
        with mock.patch.object(mb, "_import_webhook_spool", return_value=FakeSpool):
            res = asyncio.run(mb.build_morning_briefing(hours=12, save_snapshot=False, state_path=state_file))

    assert res["ok"] is True
    assert res["severity"] == "critical"
    assert res["infra"]["kuma_reachable"] is False
    assert res["mmo_life"]["reachable"] is False
    assert len(res["nightly_crons"]["kuma_critical_alerts"]) == 1
    assert len(res["spoken_text"]) <= 480


def test_morning_briefing_tool_routing_and_hitl() -> None:
    assert "morning_briefing" in gdt.TOOL_DISPATCH
    assert gal.requires_confirmation("morning_briefing", {}) is False
    assert rt.route_turn("Donne-moi le briefing matinal de Lia") == "dev_agent"
    assert "morning_briefing" in gal.select_tools_for_prompt("Fais-moi le point du matin")
