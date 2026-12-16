/**
 * Flux lecture seule des événements Webhooks 0-LLM pour le QG AgentsLivePanel.
 * Source : GET /api/webhooks/events
 */

/**
 * @typedef {{
 *   id: string,
 *   ts: string,
 *   tsEpoch: number,
 *   source: string,
 *   severity: string,
 *   action: string,
 *   summary: string,
 *   notifiedSlack: boolean,
 * }} WebhookEventRow
 */

/**
 * @param {unknown} data
 * @returns {{
 *   ok: boolean,
 *   events: WebhookEventRow[],
 *   stats: { total?: number, by_source?: Record<string, number>, by_action?: Record<string, number>, by_severity?: Record<string, number> },
 * }}
 */
export function normalizeWebhookEvents(data) {
  const body = data && typeof data === 'object' ? /** @type {Record<string, unknown>} */ (data) : {}
  const rawEvents = Array.isArray(body.events) ? body.events : []
  /** @type {WebhookEventRow[]} */
  const events = rawEvents
    .map((ev, idx) => {
      if (!ev || typeof ev !== 'object') return null
      const row = /** @type {Record<string, unknown>} */ (ev)
      const source = String(row.source || '').trim()
      if (!source) return null
      const ts = String(row.ts || '')
      const rawEpoch = Number(row.ts_epoch ?? row.tsEpoch ?? 0)
      const parsedEpoch =
        Number.isFinite(rawEpoch) && rawEpoch > 0
          ? rawEpoch
          : ts
            ? Math.floor(Date.parse(ts) / 1000) || 0
            : 0
      return {
        id: String(row.id || `${source}-${parsedEpoch}-${idx}`),
        ts,
        tsEpoch: parsedEpoch,
        source,
        severity: String(row.severity || 'info').toLowerCase(),
        action: String(row.action || 'log_only').toLowerCase(),
        summary: String(row.summary || ''),
        notifiedSlack: Boolean(row.notified_slack ?? row.notifiedSlack),
      }
    })
    .filter(Boolean)

  events.sort((a, b) => b.tsEpoch - a.tsEpoch)

  const stats =
    body.stats && typeof body.stats === 'object'
      ? /** @type {Record<string, unknown>} */ (body.stats)
      : {}

  return {
    ok: body.ok !== false,
    events,
    stats,
  }
}

/** Pastille couleur selon sévérité / action webhook. */
export function webhookSeverityDotClass(severity, action) {
  const sev = String(severity || '').toLowerCase()
  const act = String(action || '').toLowerCase()
  if (sev === 'critical' || act === 'wake_gladys') {
    return 'bg-rose-400 shadow-[0_0_6px_rgba(251,113,133,0.55)]'
  }
  if (sev === 'warning') {
    return 'bg-amber-400 shadow-[0_0_6px_rgba(251,191,36,0.45)]'
  }
  if (act === 'notify_slack') return 'bg-teal-400/80'
  return 'bg-slate-400/70'
}

/** Libellé lisible pour l'action déterministe 0-LLM. */
export function webhookActionLabel(action) {
  const act = String(action || '').toLowerCase()
  if (act === 'wake_gladys') return 'alerte Gladys'
  if (act === 'notify_slack') return 'Slack'
  if (act === 'log_only') return 'journal'
  return act || 'journal'
}

/**
 * @param {{ limit?: number, source?: string, signal?: AbortSignal }} [opts]
 */
export async function fetchWebhookEvents(opts = {}) {
  const params = new URLSearchParams()
  params.set('limit', String(Math.max(1, Math.min(Number(opts.limit || 12), 100))))
  if (opts.source) params.set('source', String(opts.source).trim())
  try {
    const res = await fetch(`/api/webhooks/events?${params}`, {
      headers: { Accept: 'application/json' },
      signal: opts.signal,
    })
    if (!res.ok) {
      return { ok: false, events: [], stats: {} }
    }
    const data = await res.json()
    return normalizeWebhookEvents(data)
  } catch (e) {
    if (e?.name === 'AbortError') throw e
    return { ok: false, events: [], stats: {} }
  }
}
