from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

from src.http_timeouts import httpx_timeout
from src.observability import ExceptionThrottler, log_exception_throttled
from src.settings import get_settings


DATABASE_URL = os.getenv("DATABASE_URL")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _check_to_dict(check: LLMCheck) -> dict[str, Any]:
    checked = check.checked_at or _utcnow()
    return {
        "provider": check.provider,
        "status": check.status,
        "latency_ms": float(check.latency_ms) if check.latency_ms is not None else None,
        "error": check.error,
        "meta": check.meta,
        "checked_at": checked.isoformat() if checked else None,
    }


@dataclass(frozen=True)
class LLMCheck:
    provider: str
    status: str  # up | down | unconfigured
    latency_ms: float | None = None
    error: str | None = None
    meta: dict[str, Any] | None = None
    checked_at: datetime | None = None


class LLMMonitoringService:
    """
    Monitoring "réel" des providers LLM (UP/DOWN + latence) :
    - boucle async non bloquante (par défaut 30s)
    - persistance Postgres
    - cache mémoire court (TTL 30s) + requête SQL bornée par PK (`ORDER BY id DESC LIMIT 200`)
      pour garantir get_latest() < 5 ms même sur plusieurs millions de lignes
    - accessible via API /monitoring/llm
    """

    def __init__(
        self,
        *,
        interval_seconds: int = 30,
        cache_ttl_seconds: float | None = None,
        retention_days: int | None = None,
    ):
        self.interval_seconds = int(interval_seconds)
        self._task: asyncio.Task | None = None
        self._throttler = ExceptionThrottler(min_interval_s=60.0)
        self._logger = logging.getLogger("lbg.llm_monitor")
        if cache_ttl_seconds is None:
            try:
                cache_ttl_seconds = float(os.getenv("LBG_LLM_MONITOR_CACHE_TTL_S", "30"))
            except ValueError:
                cache_ttl_seconds = 30.0
        self._cache_ttl_s = max(0.0, float(cache_ttl_seconds))
        self._latest_cache: dict[str, dict[str, Any]] = {}
        self._latest_cache_ts: float = 0.0
        if retention_days is None:
            try:
                retention_days = int(os.getenv("LBG_LLM_MONITOR_RETENTION_DAYS", "10"))
            except ValueError:
                retention_days = 10
        self._retention_days = max(0, int(retention_days))
        self._prune_interval_s = 6.0 * 3600.0
        self._last_prune_ts: float = 0.0

    async def _connect(self):
        try:
            import asyncpg
        except Exception as e:
            raise RuntimeError(f"asyncpg indisponible: {e}")
        return await asyncpg.connect(DATABASE_URL)

    async def ensure_schema(self) -> None:
        conn = await self._connect()
        try:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS llm_monitor_checks (
                  id BIGSERIAL PRIMARY KEY,
                  provider TEXT NOT NULL,
                  status TEXT NOT NULL,
                  latency_ms REAL,
                  error TEXT,
                  meta JSONB,
                  checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            await conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_llm_monitor_checks_provider_checked_at
                ON llm_monitor_checks (provider, checked_at DESC);
                """
            )
        finally:
            await conn.close()

    async def record(self, check: LLMCheck) -> None:
        checked_at = check.checked_at or _utcnow()
        entry = _check_to_dict(
            LLMCheck(
                provider=check.provider,
                status=check.status,
                latency_ms=check.latency_ms,
                error=check.error,
                meta=check.meta,
                checked_at=checked_at,
            )
        )
        self._latest_cache[check.provider] = entry
        self._latest_cache_ts = time.monotonic()

        conn = await self._connect()
        try:
            await conn.execute(
                """
                INSERT INTO llm_monitor_checks (provider, status, latency_ms, error, meta, checked_at)
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                check.provider,
                check.status,
                float(check.latency_ms) if check.latency_ms is not None else None,
                check.error,
                json.dumps(check.meta) if check.meta is not None else None,
                checked_at,
            )
        finally:
            await conn.close()

    async def get_latest(self, *, force_refresh: bool = False) -> dict[str, dict[str, Any]]:
        """
        Dernier état par provider (cache mémoire TTL + requête PK bornée < 5 ms).
        """
        now = time.monotonic()
        if (
            not force_refresh
            and self._latest_cache
            and self._cache_ttl_s > 0.0
            and (now - self._latest_cache_ts) <= self._cache_ttl_s
        ):
            return {k: dict(v) for k, v in self._latest_cache.items()}

        conn = await self._connect()
        try:
            rows = await conn.fetch(
                """
                SELECT DISTINCT ON (provider)
                  provider, status, latency_ms, error, meta, checked_at
                FROM (
                  SELECT provider, status, latency_ms, error, meta, checked_at
                  FROM llm_monitor_checks
                  ORDER BY id DESC
                  LIMIT 200
                ) recent
                ORDER BY provider, checked_at DESC
                """
            )
            out: dict[str, dict[str, Any]] = {}
            for r in rows:
                out[r["provider"]] = {
                    "provider": r["provider"],
                    "status": r["status"],
                    "latency_ms": r["latency_ms"],
                    "error": r["error"],
                    "meta": r["meta"],
                    "checked_at": r["checked_at"].isoformat() if r["checked_at"] else None,
                }
            if out:
                self._latest_cache = {k: dict(v) for k, v in out.items()}
                self._latest_cache_ts = time.monotonic()
            return out
        finally:
            await conn.close()

    async def prune_old(
        self,
        *,
        retention_days: int | None = None,
        batch_limit: int = 50000,
    ) -> int:
        """Supprime par lots les checks plus anciens que `retention_days` jours."""
        days = self._retention_days if retention_days is None else max(0, int(retention_days))
        if days <= 0:
            return 0
        limit = max(100, min(int(batch_limit), 250000))
        conn = await self._connect()
        try:
            tag = await conn.execute(
                """
                WITH doomed AS (
                  SELECT id
                  FROM llm_monitor_checks
                  WHERE checked_at < NOW() - ($1::int * INTERVAL '1 day')
                  ORDER BY id ASC
                  LIMIT $2
                )
                DELETE FROM llm_monitor_checks
                WHERE id IN (SELECT id FROM doomed)
                """,
                days,
                limit,
            )
            deleted = 0
            if isinstance(tag, str):
                parts = tag.strip().split()
                if parts and parts[-1].isdigit():
                    deleted = int(parts[-1])
            if deleted > 0:
                self._logger.info(
                    "LLM monitor retention: %d lignes supprimées (> %d jours)",
                    deleted,
                    days,
                )
            return deleted
        finally:
            await conn.close()

    async def get_history(self, *, limit: int = 200) -> list[dict[str, Any]]:
        conn = await self._connect()
        try:
            rows = await conn.fetch(
                """
                SELECT provider, status, latency_ms, error, meta, checked_at
                FROM llm_monitor_checks
                ORDER BY id DESC
                LIMIT $1
                """,
                int(limit),
            )
            return [
                {
                    "provider": r["provider"],
                    "status": r["status"],
                    "latency_ms": r["latency_ms"],
                    "error": r["error"],
                    "meta": r["meta"],
                    "checked_at": r["checked_at"].isoformat() if r["checked_at"] else None,
                }
                for r in rows
            ]
        finally:
            await conn.close()

    # --------------------------
    # Checks providers
    # --------------------------

    async def _check_ollama(self, *, provider: str, base_url: str) -> LLMCheck:
        t0 = time.monotonic()
        clean = base_url.rstrip("/")
        try:
            s = get_settings()
            async with httpx.AsyncClient(
                timeout=httpx_timeout(read=s.httpx_probe_read_s)
            ) as client:
                models: list[str] = []
                r = await client.get(f"{clean}/api/tags")
                if r.status_code == 200:
                    data = r.json()
                    models = [
                        m.get("name")
                        for m in (data.get("models") or [])
                        if isinstance(m, dict) and isinstance(m.get("name"), str) and m.get("name")
                    ]
                else:
                    # Fallback OpenAI-compatible (ex. llama-server sur .110:8085)
                    r2 = await client.get(f"{clean}/v1/models")
                    r2.raise_for_status()
                    data2 = r2.json()
                    models = [
                        str(m.get("id"))
                        for m in (data2.get("data") or [])
                        if isinstance(m, dict) and m.get("id")
                    ]
                latency_ms = (time.monotonic() - t0) * 1000.0
                return LLMCheck(
                    provider=provider,
                    status="up",
                    latency_ms=latency_ms,
                    meta={"models_count": len(models), "models": models},
                    checked_at=_utcnow(),
                )
        except Exception as e:
            latency_ms = (time.monotonic() - t0) * 1000.0
            return LLMCheck(
                provider=provider,
                status="down",
                latency_ms=latency_ms,
                error=f"{type(e).__name__}: {e}",
                checked_at=_utcnow(),
            )

    async def _check_openai_compatible(
        self,
        *,
        provider: str,
        models_url: str,
        api_key: str | None,
        env_var: str,
    ) -> LLMCheck:
        if not api_key:
            return LLMCheck(provider=provider, status="unconfigured", checked_at=_utcnow())
        t0 = time.monotonic()
        try:
            s = get_settings()
            async with httpx.AsyncClient(
                timeout=httpx_timeout(read=s.httpx_probe_read_s)
            ) as client:
                r = await client.get(
                    models_url,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                r.raise_for_status()
                data = r.json()
                latency_ms = (time.monotonic() - t0) * 1000.0
                models = [
                    str(m.get("id"))
                    for m in (data.get("data") or [])
                    if isinstance(m, dict) and m.get("id")
                ]
                return LLMCheck(
                    provider=provider,
                    status="up",
                    latency_ms=latency_ms,
                    meta={"models_count": len(models), "models": models[:80]},
                    checked_at=_utcnow(),
                )
        except Exception as e:
            latency_ms = (time.monotonic() - t0) * 1000.0
            return LLMCheck(
                provider=provider,
                status="down",
                latency_ms=latency_ms,
                error=f"{type(e).__name__}: {e}",
                checked_at=_utcnow(),
            )

    async def _check_groq(self) -> LLMCheck:
        key = os.getenv("GROQ_API_KEY")
        check = await self._check_openai_compatible(
            provider="groq",
            models_url="https://api.groq.com/openai/v1/models",
            api_key=key,
            env_var="GROQ_API_KEY",
        )
        return check

    async def _check_mistral(self) -> LLMCheck:
        key = os.getenv("MISTRAL_API_KEY")
        return await self._check_openai_compatible(
            provider="mistral",
            models_url="https://api.mistral.ai/v1/models",
            api_key=key,
            env_var="MISTRAL_API_KEY",
        )

    async def _check_openrouter(self) -> LLMCheck:
        key = (os.getenv("OPENROUTER_API_KEY") or "").strip() or None
        if not key:
            return LLMCheck(provider="openrouter", status="unconfigured", checked_at=_utcnow())
        t0 = time.monotonic()
        try:
            s = get_settings()
            async with httpx.AsyncClient(
                timeout=httpx_timeout(read=s.httpx_probe_read_s)
            ) as client:
                r = await client.get(
                    "https://openrouter.ai/api/v1/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
                r.raise_for_status()
                data = r.json()
                latency_ms = (time.monotonic() - t0) * 1000.0
                models = [
                    str(m.get("id"))
                    for m in (data.get("data") or [])
                    if isinstance(m, dict) and m.get("id")
                ]
                return LLMCheck(
                    provider="openrouter",
                    status="up",
                    latency_ms=latency_ms,
                    meta={"models_count": len(models), "models": models[:80]},
                    checked_at=_utcnow(),
                )
        except Exception as e:
            latency_ms = (time.monotonic() - t0) * 1000.0
            return LLMCheck(
                provider="openrouter",
                status="down",
                latency_ms=latency_ms,
                error=f"{type(e).__name__}: {e}",
                checked_at=_utcnow(),
            )

    async def _check_deepseek(self) -> LLMCheck:
        key = (os.getenv("DEEPSEEK_API_KEY") or "").strip() or None
        base = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
        return await self._check_openai_compatible(
            provider="deepseek",
            models_url=f"{base}/models",
            api_key=key,
            env_var="DEEPSEEK_API_KEY",
        )

    async def _check_deepinfra(self) -> LLMCheck:
        key = (os.getenv("DEEPINFRA_API_KEY") or "").strip() or None
        base = os.getenv("DEEPINFRA_BASE_URL", "https://api.deepinfra.com/v1/openai").rstrip("/")
        return await self._check_openai_compatible(
            provider="deepinfra",
            models_url=f"{base}/models",
            api_key=key,
            env_var="DEEPINFRA_API_KEY",
        )

    async def _check_gemini(self) -> LLMCheck:
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            return LLMCheck(provider="gemini", status="unconfigured", checked_at=_utcnow())
        t0 = time.monotonic()
        try:
            s = get_settings()
            async with httpx.AsyncClient(
                timeout=httpx_timeout(read=s.httpx_probe_read_s)
            ) as client:
                # endpoint simple liste modèles
                r = await client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"key": key},
                )
                r.raise_for_status()
                data = r.json()
                latency_ms = (time.monotonic() - t0) * 1000.0
                models = [
                    str(m.get("name"))
                    for m in (data.get("models") or [])
                    if isinstance(m, dict) and m.get("name")
                ]
                return LLMCheck(
                    provider="gemini",
                    status="up",
                    latency_ms=latency_ms,
                    meta={"models_count": len(models), "models": models[:80]},
                    checked_at=_utcnow(),
                )
        except Exception as e:
            latency_ms = (time.monotonic() - t0) * 1000.0
            return LLMCheck(
                provider="gemini",
                status="down",
                latency_ms=latency_ms,
                error=f"{type(e).__name__}: {e}",
                checked_at=_utcnow(),
            )

    async def run_once(
        self,
        *,
        ollama_base_url: str,
        ollama_light_url: str | None = None,
    ) -> list[LLMCheck]:
        tasks = [
            self._check_groq(),
            self._check_gemini(),
            self._check_mistral(),
            self._check_openrouter(),
            self._check_deepseek(),
            self._check_deepinfra(),
            self._check_ollama(provider="ollama_heavy", base_url=ollama_base_url),
        ]
        if ollama_light_url:
            tasks.append(self._check_ollama(provider="ollama_light", base_url=ollama_light_url))
        checks = await asyncio.gather(*tasks)
        # gemini15 = alias monitoring gemini
        gemini = next((c for c in checks if c.provider == "gemini"), None)
        if gemini is not None:
            checks = list(checks) + [
                LLMCheck(
                    provider="gemini15",
                    status=gemini.status,
                    latency_ms=gemini.latency_ms,
                    error=gemini.error,
                    meta=gemini.meta,
                    checked_at=gemini.checked_at,
                )
            ]
        # rétrocompat monitoring /health (provider « ollama » = heavy)
        heavy = next((c for c in checks if c.provider == "ollama_heavy"), None)
        if heavy is not None:
            checks = list(checks) + [
                LLMCheck(
                    provider="ollama",
                    status=heavy.status,
                    latency_ms=heavy.latency_ms,
                    error=heavy.error,
                    meta=heavy.meta,
                    checked_at=heavy.checked_at,
                )
            ]
        for c in checks:
            await self.record(c)
        return checks

    async def _loop(self, *, ollama_base_url: str, ollama_light_url: str | None = None):
        while True:
            try:
                await self.run_once(
                    ollama_base_url=ollama_base_url,
                    ollama_light_url=ollama_light_url,
                )
                now_mono = time.monotonic()
                if (
                    self._retention_days > 0
                    and (self._last_prune_ts == 0.0 or (now_mono - self._last_prune_ts) >= self._prune_interval_s)
                ):
                    self._last_prune_ts = now_mono
                    try:
                        await self.prune_old()
                    except Exception:
                        log_exception_throttled(
                            self._logger,
                            self._throttler,
                            "llm_monitor_prune_failure",
                            "LLM monitor prune_old() failed (ignored)",
                        )
            except Exception as e:
                # Ne jamais faire planter la loop
                log_exception_throttled(
                    self._logger,
                    self._throttler,
                    "llm_monitor_loop",
                    "LLM monitor loop failed (will continue)",
                )
                try:
                    await self.record(
                        LLMCheck(
                            provider="monitor",
                            status="down",
                            error=f"{type(e).__name__}: {e}",
                            checked_at=_utcnow(),
                        )
                    )
                except Exception:
                    log_exception_throttled(
                        self._logger,
                        self._throttler,
                        "llm_monitor_record_failure",
                        "LLM monitor record() failed (ignored)",
                    )
            await asyncio.sleep(self.interval_seconds)

    def start_background(
        self,
        *,
        ollama_base_url: str,
        ollama_light_url: str | None = None,
    ) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(
            self._loop(ollama_base_url=ollama_base_url, ollama_light_url=ollama_light_url)
        )
