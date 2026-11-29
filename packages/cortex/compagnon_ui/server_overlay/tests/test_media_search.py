"""Tests unitaires pour media_search (recherche et résolution réelle de torrents)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

_OVERLAY = Path(__file__).resolve().parents[1]
if str(_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_OVERLAY))

import media_search as ms


class MediaSearchTests(unittest.TestCase):
    def test_is_media_torrent_search_request(self) -> None:
        self.assertTrue(ms.is_media_torrent_search_request("c'est à toi de me trouver le lien"))
        self.assertTrue(ms.is_media_torrent_search_request("c'est à toi de trouver"))
        self.assertTrue(ms.is_media_torrent_search_request("trouve moi le torrent du dernier spiderman"))
        self.assertTrue(ms.is_media_torrent_search_request("cherche le torrent de gladiateur 2"))
        self.assertTrue(ms.is_media_torrent_search_request("tu peux me trouver ou télécharger le dernier Spiderman en torrent ?"))
        self.assertTrue(ms.is_media_torrent_search_request("normalement, tu est équiper pour, ça fait parti de tes outils, tu peux me trouver ou télécharger le dernier Spider-Man: Brand New Day en VF en torrent ? et lancer le telechargement sur la freebox ."))
        # Faux positifs
        self.assertFalse(ms.is_media_torrent_search_request("bonjour comment vas tu"))
        self.assertFalse(ms.is_media_torrent_search_request("fais un diagnostic du LAN"))

    def test_extract_media_title_steve_prompt(self) -> None:
        prompt = "normalement, tu est équiper pour, ça fait parti de tes outils, tu peux me trouver ou télécharger le dernier Spider-Man: Brand New Day en VF en torrent ? et lancer le telechargement sur la freebox ."
        title = ms.extract_media_title(prompt)
        self.assertEqual(title, "Spider-Man Brand New Day")

    def test_extract_media_title_anaphoric(self) -> None:
        turns = [
            {"role": "user", "content": "tu peux me trouver ou télécharger le dernier Spider-Man: Brand New Day en torrent ?"},
            {"role": "assistant", "content": "Je peux chercher sur SearXNG."},
        ]
        title = ms.extract_media_title("c'est à toi de me trouver le lien", recent_turns=turns)
        self.assertEqual(title, "Spider-Man Brand New Day")

    def test_extract_media_title_direct(self) -> None:
        t1 = ms.extract_media_title("trouve le torrent de Spider-Man No Way Home en VF")
        self.assertEqual(t1, "Spider-Man No Way Home")

        t2 = ms.extract_media_title("cherche le film Gladiator 2 en torrent")
        self.assertIn("Gladiator", t2)

    @patch("media_search.search_searxng_torrents")
    def test_resolve_media_torrent_search(self, mock_search) -> None:
        mock_search.return_value = [
            {
                "title": "Spider-Man Brand New Day 2026 1080p WEB-DL HEVC x265.mkv",
                "magnet": "magnet:?xt=urn:btih:1565AFBB7507BF21AF97D03DBBFF8C2CD476E1C3",
                "engine": "piratebay",
                "filesize": "4.5 GB",
            }
        ]
        prompt = "normalement, tu est équiper pour, ça fait parti de tes outils, tu peux me trouver ou télécharger le dernier Spider-Man: Brand New Day en VF en torrent ? et lancer le telechargement sur la freebox ."
        res = ms.resolve_media_torrent_search(prompt, "conv_test")
        self.assertIsNotNone(res)
        self.assertTrue(res.get("ok"))
        self.assertIn("Spider-Man Brand New Day", res.get("content", ""))
        self.assertIn("4.5 GB", res.get("content", ""))
        p_act = res.get("pending_action")
        self.assertIsNotNone(p_act)
        self.assertEqual(p_act.context.get("action_key"), "freebox_download_dispatch")
        self.assertEqual(p_act.context.get("download_url"), "magnet:?xt=urn:btih:1565AFBB7507BF21AF97D03DBBFF8C2CD476E1C3")


if __name__ == "__main__":
    unittest.main()
