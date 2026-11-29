#!/usr/bin/env python3
"""Module de recherche web locale souveraine pour Gladys (SearXNG 0€ Cloud).

Permet à Gladys et à l'organisme LBG Studios d'interroger le web en direct
sans dépendre d'API externes payantes (Google Serper, Tavily, etc.).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from typing import Any

SEARXNG_DEFAULT_URL = "http://127.0.0.1:8888"
SEARXNG_LAN_URL = "http://192.168.0.143:8888"


def _candidate_urls(base_url: str) -> list[str]:
    urls = [base_url]
    if base_url != SEARXNG_LAN_URL:
        urls.append(SEARXNG_LAN_URL)
    if base_url != SEARXNG_DEFAULT_URL:
        urls.append(SEARXNG_DEFAULT_URL)
    # Deduplicate while preserving order
    seen = set()
    return [u for u in urls if not (u in seen or seen.add(u))]


def gladys_search(
    query: str,
    base_url: str = SEARXNG_DEFAULT_URL,
    limit: int = 5,
    language: str = "fr",
    timeout: float = 8.0,
) -> list[dict[str, Any]]:
    """Effectue une recherche via l'instance locale SearXNG de Gladys."""
    params = {
        "q": query,
        "format": "json",
        "language": language,
    }
    encoded = urllib.parse.urlencode(params)
    for b_url in _candidate_urls(base_url):
        url = f"{b_url.rstrip('/')}/search?{encoded}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Gladys-Cortex-Agent/1.0 (LBG Studios)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                if response.status != 200:
                    continue
                data = json.loads(response.read().decode("utf-8"))
                raw_results = data.get("results", [])
                formatted = []
                for item in raw_results[:limit]:
                    formatted.append(
                        {
                            "title": item.get("title", ""),
                            "url": item.get("url", ""),
                            "snippet": item.get("content", ""),
                            "engine": item.get("engine", ""),
                        }
                    )
                return formatted
        except Exception as e:
            logger_err = e
            continue
    sys.stderr.write(f"[Gladys WebSearch] Erreur recherche '{query}': {logger_err}\n")
    return []


def search_torrents(
    query: str,
    base_url: str = SEARXNG_DEFAULT_URL,
    limit: int = 5,
    timeout: float = 8.0,
) -> list[dict[str, Any]]:
    """Recherche des torrents et liens magnets via SearXNG (catégorie files)."""
    params = {
        "q": query,
        "categories": "files",
        "format": "json",
    }
    encoded = urllib.parse.urlencode(params)
    for b_url in _candidate_urls(base_url):
        url = f"{b_url.rstrip('/')}/search?{encoded}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Gladys-Cortex-Agent/1.0 (LBG Studios)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                if response.status != 200:
                    continue
                data = json.loads(response.read().decode("utf-8"))
                raw_results = data.get("results", [])
                results = []
                for item in raw_results:
                    title = item.get("title", "")
                    if title.lower().endswith(".exe") or ".exe" in title.lower():
                        continue
                    mag = item.get("magnetlink")
                    item_url = item.get("url", "")
                    if mag or item_url.endswith(".torrent") or "magnet:?" in item_url:
                        results.append(
                            {
                                "title": title,
                                "url": item_url,
                                "magnet": mag or item_url,
                                "engine": item.get("engine", ""),
                                "filesize": item.get("filesize"),
                            }
                        )
                        if len(results) >= limit:
                            break
                return results
        except Exception as e:
            logger_err = e
            continue
    sys.stderr.write(f"[Gladys TorrentSearch] Erreur recherche '{query}': {logger_err}\n")
    return []


def format_markdown(results: list[dict[str, Any]]) -> str:
    """Formate les résultats sous forme lisible en markdown."""
    if not results:
        return "Aucun résultat trouvé ou moteur SearXNG indisponible."
    lines = []
    for idx, r in enumerate(results, 1):
        lines.append(f"{idx}. **[{r['title']}]({r['url']})** (via {r['engine']})")
        if r.get("snippet"):
            lines.append(f"   > {r['snippet']}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Recherche locale Gladys via SearXNG")
    parser.add_argument("query", help="Termes de recherche")
    parser.add_argument("--limit", type=int, default=5, help="Nombre max de résultats")
    parser.add_argument("--url", default=SEARXNG_DEFAULT_URL, help="URL de base SearXNG")
    parser.add_argument("--torrents", action="store_true", help="Recherche spécialisée torrents / magnets (catégorie files)")
    parser.add_argument("--json", action="store_true", help="Sortie brute JSON")
    args = parser.parse_args()

    if args.torrents:
        res = search_torrents(args.query, base_url=args.url, limit=args.limit)
    else:
        res = gladys_search(args.query, base_url=args.url, limit=args.limit)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(format_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
