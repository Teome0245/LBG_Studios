"""Tests unitaires pour tools/studio_content_engine/prime_casting_bridge.py."""

from __future__ import annotations

import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import prime_casting_bridge as pcb  # noqa: E402


def _fake_snapshot(show_live: bool = True, is_night: bool = True) -> dict:
    return {
        "ok": True,
        "hub_url": "http://192.168.0.246:8787",
        "health": {
            "ok": True,
            "npc_count": 39,
            "bot_count": 10,
            "active_event": {
                "world_clock": {
                    "game_day": 164,
                    "time_string": "00:29",
                    "day_phase": "night" if is_night else "day",
                    "day_phase_label": "Nuit profonde" if is_night else "Plein jour",
                    "is_night": is_night,
                }
            },
            "show": {"artiste": "Artiste de scène", "live": show_live, "show_id": 5581},
        },
        "bots": [
            {"name": "Kael", "play_mode": "hub", "goal": "train"},
            {"name": "Lia", "play_mode": "hub", "goal": "inn"},
            {"name": "Mira", "play_mode": "explore", "goal": "gate_east"},
        ],
        "show_status": {"show": {"artiste": "Artiste de scène", "live": show_live, "show_id": 5581}},
        "stream_events": [],
    }


def test_build_storyboard_show_live_picks_concert_and_night_lighting() -> None:
    sb = pcb.build_storyboard_from_prime(_fake_snapshot(show_live=True, is_night=True), focus="auto", max_actors=3)
    assert sb["stage"] == "cyber_concert"
    assert sb["lighting"]["key_energy"] < 1.0
    assert len(sb["actors"]) == 3
    assert "Artiste de scène" in sb["actors"][0]["name"]
    assert sb["actors"][1]["avatar"] == "Lia_NeonEcho.vrm"
    assert len(sb["shots"]) == 4


def test_build_storyboard_hub_day_maps_goals_to_poses() -> None:
    sb = pcb.build_storyboard_from_prime(_fake_snapshot(show_live=False, is_night=False), focus="hub", max_actors=3)
    assert sb["stage"] == "villa_terrace"
    assert sb["lighting"]["key_energy"] > 1.2
    poses = {a["name"].split(" ")[0]: a["pose"] for a in sb["actors"]}
    assert poses["Lia"] == "sit"
    assert poses["Kael"] == "cyberGroove"
    assert poses["Mira"] == "walk"
