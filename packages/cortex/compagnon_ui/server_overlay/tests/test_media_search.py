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
        # Faux positifs
        self.assertFalse(ms.is_media_torrent_search_request("bonjour comment vas tu"))
        self.assertFalse(ms.is_media_torrent_search_request("fais un diagnostic du LAN"))

    def test_extract_media_query_anaphoric(self) -> None:
        turns = [
            {"role": "user", "content": "tu peux me trouver ou télécharger le dernier Spiderman en torrent ?"},
            {"role": "assistant", "content": "Je peux chercher sur SearXNG."},
        ]
        q = ms.extract_media_query("c'est à toi de me trouver le lien", recent_turns=turns)
        self.assertEqual(q, "Spider-Man French")

    def test_extract_media_query_direct(self) -> None:
        q1 = ms.extract_media_query("trouve le torrent de Spider-Man No Way Home en VF")
        self.assertEqual(q1, "Spider-Man No Way Home French")

        q2 = ms.extract_media_query("cherche le film Gladiator 2 en torrent")
        self.assertIn("Gladiator", q2)

    @patch("media_search.search_searxng_torrents")
    def test_resolve_media_torrent_search(self, mock_search) -> None:
        mock_search.return_value = [
            {
                "title": "Spider-Man.No.Way.Home.2022.1080p.BDRip.X264.mkv",
                "magnet": "magnet:?xt=urn:btih:59048719E8B0982D78C67A005DED0868E0BBB49C",
                "engine": "piratebay",
                "filesize": "5.26 GB",
            }
        ]
        res = ms.resolve_media_torrent_search("c'est à toi de me trouver le lien", "conv_test")
        self.assertIsNotNone(res)
        self.assertTrue(res.get("ok"))
        self.assertIn("Spider-Man.No.Way.Home", res.get("content", ""))
        self.assertIn("5.26 GB", res.get("content", ""))
        p_act = res.get("pending_action")
        self.assertIsNotNone(p_act)
        self.assertEqual(p_act.context.get("action_key"), "freebox_download_dispatch")
        self.assertEqual(p_act.context.get("download_url"), "magnet:?xt=urn:btih:59048719E8B0982D78C67A005DED0868E0BBB49C")


if __name__ == "__main__":
    unittest.main()
