import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  normalizeWebhookEvents,
  webhookActionLabel,
  webhookSeverityDotClass,
} from './webhooksFeed.js'

test('normalizeWebhookEvents trie les plus récents en premier et normalise les champs', () => {
  const snap = normalizeWebhookEvents({
    ok: true,
    events: [
      {
        id: 'ev1',
        ts: '2026-12-15T08:00:00Z',
        ts_epoch: 100,
        source: 'nocturnal_audit',
        severity: 'info',
        action: 'log_only',
        summary: '[nocturnal_audit] ok',
        notified_slack: false,
      },
      {
        id: 'ev2',
        ts: '2026-12-15T08:05:00Z',
        ts_epoch: 200,
        source: 'comfyui',
        severity: 'critical',
        action: 'wake_gladys',
        summary: '[comfyui] error',
        notified_slack: true,
      },
      { summary: 'sans source ignoré' },
    ],
    stats: { total: 2, by_source: { nocturnal_audit: 1, comfyui: 1 } },
  })
  assert.equal(snap.ok, true)
  assert.equal(snap.events.length, 2)
  assert.equal(snap.events[0].id, 'ev2')
  assert.equal(snap.events[0].notifiedSlack, true)
  assert.equal(snap.events[1].id, 'ev1')
  assert.equal(snap.stats.total, 2)
})

test('webhookSeverityDotClass & webhookActionLabel', () => {
  assert.match(webhookSeverityDotClass('critical', 'wake_gladys'), /rose/)
  assert.match(webhookSeverityDotClass('warning', 'notify_slack'), /amber/)
  assert.match(webhookSeverityDotClass('info', 'notify_slack'), /teal/)
  assert.match(webhookSeverityDotClass('info', 'log_only'), /slate/)

  assert.equal(webhookActionLabel('wake_gladys'), 'alerte Gladys')
  assert.equal(webhookActionLabel('notify_slack'), 'Slack')
  assert.equal(webhookActionLabel('log_only'), 'journal')
})
