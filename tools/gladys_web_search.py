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
    url = f"{base_url.rstrip('/')}/search?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Gladys-Cortex-Agent/1.0 (LBG Studios)"},
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status != 200:
                return []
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
        sys.stderr.write(f"[Gladys WebSearch] Erreur recherche '{query}': {e}\n")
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
    parser.add_argument("--json", action="store_true", help="Sortie brute JSON")
    args = parser.parse_args()

    res = gladys_search(args.query, base_url=args.url, limit=args.limit)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(format_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
