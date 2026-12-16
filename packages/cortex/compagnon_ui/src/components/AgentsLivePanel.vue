<template>
  <div class="flex flex-col h-full min-h-0">
    <div class="flex items-center justify-between gap-2 px-3 py-2.5 border-b border-white/5 shrink-0">
      <div class="min-w-0">
        <h2 class="text-[11px] font-semibold uppercase tracking-widest text-slate-400">
          QG agents
        </h2>
        <p class="text-[9px] text-slate-600 mt-0.5 truncate">
          {{ summary.activityLabel }}
          <span v-if="l2PendingCount" class="text-amber-400/90"> · L2 {{ l2PendingCount }}</span>
        </p>
      </div>
      <div class="flex items-center gap-1 shrink-0">
        <button
          type="button"
          class="p-1.5 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-white/5 transition-colors"
          title="Rafraîchir"
          @click="refresh"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" :class="loading ? 'animate-spin' : ''" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
        </button>
        <button
          type="button"
          class="p-1.5 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-white/5 transition-colors"
          title="Fermer"
          @click="$router.push('/')"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-4 py-4 space-y-3 min-h-0 xl:grid xl:grid-cols-3 xl:content-start xl:gap-3 xl:space-y-0">
      <section
        class="xl:col-span-3 rounded-xl border px-4 py-4"
        :class="summary.activityTone"
        aria-label="Activité des agents"
      >
        <div class="flex items-start justify-between gap-3">
          <div>
            <span class="text-[9px] uppercase tracking-widest opacity-70">État réel de la flotte</span>
            <strong class="block text-base text-slate-100">{{ summary.activityLabel }}</strong>
            <p class="mt-1 text-[10px] text-slate-300/80">{{ summary.activityHint }}</p>
          </div>
          <span class="rounded-full px-2 py-1 text-[9px] font-mono shrink-0" :class="summary.runnerTone">
            {{ summary.runnerLabel }}
          </span>
        </div>
        <div class="grid grid-cols-3 gap-2 mt-4 text-[9px]">
          <div class="rounded-md bg-black/15 px-2 py-1.5">
            <span class="text-slate-400 block">Agents actifs</span>
            <strong class="text-slate-100">{{ busyCount }}</strong>
          </div>
          <div class="rounded-md bg-black/15 px-2 py-1.5">
            <span class="text-slate-400 block">Jobs en cours</span>
            <strong class="text-slate-100">{{ summary.runningJobs }}</strong>
          </div>
          <div class="rounded-md bg-black/15 px-2 py-1.5">
            <span class="text-slate-400 block">Jobs en file</span>
            <strong class="text-slate-100">{{ summary.queuedJobs }}</strong>
          </div>
        </div>
        <div class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[9px] text-slate-400">
          <span>{{ summary.doneJobs }} jobs terminés au total</span>
          <span v-if="summary.latestJobAt">Dernier job Cowork : {{ summary.latestJobAt }}</span>
          <span v-if="summary.teamActivity">Flux Team · 7 j : {{ summary.teamActivity }}</span>
          <span v-if="summary.successRate !== '—'">Réussite 7 j : {{ summary.successRate }}</span>
        </div>
      </section>

      <section class="xl:col-span-3 rounded-xl border border-white/10 bg-white/[0.02] px-3 py-3" aria-label="Cycles automatiques">
        <div class="flex items-center justify-between mb-2">
          <h3 class="text-[10px] font-semibold uppercase tracking-widest text-slate-400">Cycles automatiques</h3>
          <span class="text-[9px] text-slate-500">Derniers résultats · pas une animation</span>
        </div>
        <div class="grid gap-2 xl:grid-cols-2">
          <article class="rounded-md bg-black/15 px-3 py-2.5">
            <div class="flex items-center justify-between gap-2">
              <strong class="text-[10px] text-slate-200">Campus Conductor</strong>
              <span class="text-[9px] text-slate-500" :title="formatJobDate(automatedCycles.campusAt)">
                {{ automatedCycles.campusAt ? relativeJobTime(automatedCycles.campusAt) : 'aucun cycle rapporté' }}
              </span>
            </div>
            <p class="mt-1 text-[10px]" :class="automatedCycles.campusTone">{{ automatedCycles.campusLabel }}</p>
            <p class="mt-0.5 text-[9px] text-slate-400">{{ automatedCycles.campusDetail }}</p>
            <p v-if="campusStatusError" class="mt-1 text-[9px] text-rose-300">
              Détail du cycle indisponible : {{ campusStatusError }}
            </p>
          </article>
          <article class="rounded-md bg-black/15 px-3 py-2.5">
            <div class="flex items-center justify-between gap-2">
              <strong class="text-[10px] text-slate-200">Ops Health</strong>
              <span class="text-[9px] text-slate-500" :title="formatJobDate(automatedCycles.opsAt)">
                {{ automatedCycles.opsAt ? relativeJobTime(automatedCycles.opsAt) : 'aucun cycle rapporté' }}
              </span>
            </div>
            <p class="mt-1 text-[10px]" :class="automatedCycles.opsTone">{{ automatedCycles.opsLabel }}</p>
            <p class="mt-0.5 text-[9px] text-slate-400">{{ automatedCycles.opsDetail }}</p>
          </article>
        </div>
      </section>

      <section class="xl:col-span-2 rounded-xl border border-white/10 bg-white/[0.02] px-3 py-3" aria-label="Travaux récents">
        <div class="flex items-center justify-between mb-2">
          <h3 class="text-[10px] font-semibold uppercase tracking-widest text-slate-400">Jobs Cowork récents</h3>
          <span class="text-[9px] text-slate-500">Historique réel des jobs</span>
        </div>
        <ul v-if="summary.recentJobs.length" class="space-y-1.5">
          <li
            v-for="job in summary.recentJobs"
            :key="job.id"
            class="flex items-center justify-between gap-3 rounded-md bg-black/15 px-2.5 py-2"
          >
            <div class="min-w-0">
              <p class="text-[10px] text-slate-200 truncate" :title="job.objective">{{ job.objective || 'Job sans intitulé' }}</p>
              <p class="mt-0.5 text-[9px] text-slate-500">
                {{ job.n_steps }} étape{{ job.n_steps === 1 ? '' : 's' }}
                <span v-if="job.updated_ts" :title="formatJobDate(job.updated_ts)"> · {{ relativeJobTime(job.updated_ts) }}</span>
              </p>
            </div>
            <span class="shrink-0 rounded-full bg-white/5 px-2 py-1 text-[9px]" :class="jobStatusTone(job.status)">
              {{ jobStatusLabel(job.status) }}
            </span>
          </li>
        </ul>
        <p v-else class="py-3 text-[10px] text-slate-500">Aucun job récent fourni par le serveur.</p>
      </section>

      <section class="rounded-xl border border-white/10 bg-white/[0.02] px-3 py-3" aria-label="Mission et stabilité">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-[10px] font-semibold uppercase tracking-widest text-slate-400">Mission</h3>
          <span class="rounded-full px-2 py-1 text-[9px]" :class="summary.missionTone">
            {{ summary.missionStatus }}
          </span>
        </div>
        <p class="mt-2 text-[10px] text-slate-200 leading-snug">{{ summary.objective || 'Aucune mission déclarée.' }}</p>
        <p v-if="summary.missionResult" class="mt-2 text-[9px] text-slate-400">{{ summary.missionResult }}</p>
        <div class="mt-3 border-t border-white/5 pt-2 flex items-center justify-between gap-2 text-[9px]">
          <span class="text-slate-500">Sonde réseau · stabilité</span>
          <span :class="summary.networkTone">{{ summary.networkStability }}</span>
        </div>
        <div v-if="summary.networkStability !== '—'" class="mt-1.5 h-1 rounded-full bg-white/10 overflow-hidden">
          <div class="h-full rounded-full bg-teal-400/80" :style="{ width: `${summary.networkPercent}%` }" />
        </div>
      </section>

      <section v-if="attentionAgents.length" class="xl:col-span-3 rounded-lg border border-amber-400/20 bg-amber-400/[0.04] px-3 py-3" aria-label="Attention requise">
        <div class="flex items-center justify-between mb-1.5">
          <h3 class="text-[10px] font-semibold uppercase tracking-widest text-amber-300/90">Attention maintenant</h3>
          <span class="text-[9px] text-amber-200/60">{{ attentionAgents.length }}</span>
        </div>
        <div class="space-y-1">
          <button
            v-for="a in attentionAgents.slice(0, 3)"
            :key="`attention-${a.agentId}`"
            type="button"
            class="w-full flex items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left hover:bg-amber-400/10"
            @click="onMention(a)"
          >
            <span class="text-[10px] text-slate-200 truncate">{{ a.displayName }}</span>
            <span class="text-[9px] text-amber-200/80 shrink-0">{{ attentionLabel(a) }}</span>
          </button>
        </div>
      </section>

      <h3 v-if="agents.length" class="xl:col-span-3 px-1 pt-1 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
        Agents · {{ agents.length }}
      </h3>

      <div v-if="error && !agents.length" class="xl:col-span-3 text-[10px] text-rose-300/90 px-1 py-2">
        {{ error }}
      </div>
      <div v-else-if="loading && !agents.length" class="xl:col-span-3 text-[10px] text-slate-500 italic px-1 py-2">
        Chargement fleet…
      </div>
      <div v-else-if="!agents.length" class="xl:col-span-3 text-[10px] text-slate-500 italic px-1 py-2">
        Aucun agent — Pilot Team hors ligne ?
      </div>

      <button
        v-for="a in agents"
        :key="a.agentId"
        type="button"
        class="w-full text-left rounded-lg border px-2.5 py-2 transition-colors hover:bg-white/5"
        :class="rowClass(a)"
        :title="`Mentionner @${a.agentId}`"
        @click="onMention(a)"
      >
        <div class="flex items-start justify-between gap-2">
          <div class="flex items-center gap-1.5 min-w-0">
            <span
              class="h-1.5 w-1.5 rounded-full shrink-0"
              :class="statusDotClass(a.status)"
              aria-hidden="true"
            />
            <strong class="text-[11px] text-slate-100 truncate">{{ a.displayName }}</strong>
          </div>
          <span class="text-[9px] font-mono text-slate-500 shrink-0">{{ statusLabel(a.status) }}</span>
        </div>
        <div v-if="a.currentAction" class="text-[10px] text-slate-400 truncate mt-0.5 pl-3">
          {{ a.currentAction }}
        </div>
        <div v-else-if="a.role" class="text-[10px] text-slate-500 truncate mt-0.5 pl-3">
          {{ a.role }}
        </div>
        <div
          v-if="a.awaitingHumanApproval"
          class="text-[9px] text-amber-300/90 mt-0.5 pl-3"
        >
          attend L2
        </div>
        <div v-if="a.taskId" class="text-[8px] font-mono text-slate-600 mt-0.5 pl-3 truncate">
          {{ a.taskId.slice(0, 12) }}
        </div>
      </button>

      <section class="xl:col-span-3 pt-2 mt-1 border-t border-white/5" aria-label="Webhooks 0-LLM">
        <div class="flex flex-wrap items-center justify-between gap-2 px-1 mb-1.5">
          <h3 class="text-[10px] font-semibold uppercase tracking-widest text-slate-400">
            Webhooks 0-LLM
            <span class="normal-case tracking-normal text-slate-500 font-mono">
              · {{ webhookStats.total ?? webhookEvents.length }}
            </span>
            <span v-if="webhookAlertCount" class="normal-case tracking-normal text-amber-300 font-mono">
              · {{ webhookAlertCount }} alerte{{ webhookAlertCount === 1 ? '' : 's' }}
            </span>
          </h3>
          <div v-if="webhookSources.length" class="flex flex-wrap items-center gap-1">
            <button
              type="button"
              class="rounded px-1.5 py-0.5 text-[9px] transition-colors"
              :class="!selectedWebhookSource ? 'bg-teal-500/20 text-teal-200 border border-teal-400/30' : 'text-slate-400 hover:bg-white/5 border border-white/10'"
              @click="selectedWebhookSource = ''"
            >
              Tous
            </button>
            <button
              v-for="src in webhookSources"
              :key="src"
              type="button"
              class="rounded px-1.5 py-0.5 text-[9px] font-mono transition-colors"
              :class="selectedWebhookSource === src ? 'bg-teal-500/20 text-teal-200 border border-teal-400/30' : 'text-slate-400 hover:bg-white/5 border border-white/10'"
              @click="selectedWebhookSource = src"
            >
              {{ src }}
            </button>
          </div>
        </div>
        <ul v-if="filteredWebhookEvents.length" class="space-y-1">
          <li
            v-for="ev in filteredWebhookEvents"
            :key="ev.id"
            class="rounded-md border border-white/8 bg-white/[0.02] px-2.5 py-1.5 text-[10px] text-slate-300"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-1.5 min-w-0">
                <span
                  class="h-1.5 w-1.5 rounded-full shrink-0"
                  :class="webhookSeverityDotClass(ev.severity, ev.action)"
                  aria-hidden="true"
                />
                <span class="rounded bg-white/5 px-1.5 py-0.5 text-[8px] font-mono text-slate-200 shrink-0">
                  {{ ev.source }}
                </span>
                <span class="text-[8px] font-mono text-slate-400 shrink-0">
                  {{ webhookActionLabel(ev.action) }}
                </span>
              </div>
              <span class="text-[9px] text-slate-500 shrink-0">
                {{ ev.tsEpoch ? relativeJobTime(ev.tsEpoch) : '' }}
              </span>
            </div>
            <p class="mt-0.5 pl-3 text-[9px] text-slate-400 truncate" :title="ev.summary">
              {{ ev.summary }}
            </p>
          </li>
        </ul>
        <p v-else class="text-[9px] text-slate-500 italic px-1 py-1">
          Aucun événement webhook reçu · 0 token LLM
        </p>
      </section>

      <section v-if="busMessages.length" class="xl:col-span-3 pt-2 mt-1 border-t border-white/5">
        <h3 class="text-[10px] font-semibold uppercase tracking-widest text-slate-500 px-1 mb-1.5">
          Bus
          <span v-if="inboxCount" class="normal-case tracking-normal text-teal-400/90 font-mono">
            · {{ inboxCount }} pour toi
          </span>
        </h3>
        <ul class="space-y-1">
          <li
            v-for="m in busMessages.slice(0, 6)"
            :key="m.id"
            class="rounded-md border border-white/5 bg-white/[0.02] px-2 py-1.5 text-[9px] text-slate-400 leading-snug"
            :class="m.toAgent === 'compagnon' ? 'border-teal-500/20 bg-teal-500/5' : ''"
          >
            {{ formatBusLine(m) }}
          </li>
        </ul>
      </section>
    </div>

    <div class="shrink-0 border-t border-white/5 px-3 py-2 space-y-1.5">
      <p v-if="jobsHint" class="text-[9px] text-slate-500 leading-snug">{{ jobsHint }}</p>
      <a
        :href="PILOT_LINKS.teamOffice"
        target="_blank"
        rel="noopener noreferrer"
        class="inline-flex items-center gap-1 text-[10px] font-semibold text-teal-300/90 hover:text-teal-200"
      >
        Bureau Team
        <svg xmlns="http://www.w3.org/2000/svg" class="h-3 w-3 opacity-60" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
        </svg>
      </a>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useAgentsLive } from '../composables/useAgentsLive'
import { useChat } from '../composables/useChat'
import { statusDotClass, statusLabel } from '../lib/agentsLive.js'
import { formatBusLine } from '../lib/teamBus.js'
import { PILOT_LINKS } from '../lib/pilotLinks.js'
import { webhookActionLabel, webhookSeverityDotClass } from '../lib/webhooksFeed.js'

const { appendMention } = useChat()
const {
  loading,
  error,
  agents,
  jobs,
  campus,
  campusReport,
  campusStatusError,
  metrics,
  opsHealth,
  l2PendingCount,
  busMessages,
  webhookEvents,
  webhookStats,
  webhookAlertCount,
  busyCount,
  inboxCount,
  refresh,
} = useAgentsLive()

const selectedWebhookSource = ref('')

const webhookSources = computed(() => {
  const bySource = webhookStats.value?.by_source
  if (bySource && typeof bySource === 'object' && Object.keys(bySource).length) {
    return Object.keys(bySource).sort()
  }
  return [...new Set(webhookEvents.value.map((e) => e.source).filter(Boolean))].sort()
})

const filteredWebhookEvents = computed(() => {
  const src = selectedWebhookSource.value
  const list = src ? webhookEvents.value.filter((e) => e.source === src) : webhookEvents.value
  return list.slice(0, 6)
})

const summary = computed(() => {
  const m = metrics.value || {}
  const j = jobs.value || {}
  const statuses = j.by_status || {}
  const runningJobs = Number(statuses.running || 0) + Number(statuses.planning || 0)
  const queuedJobs = Number(statuses.queued || 0)
  const doneJobs = Number(statuses.done || 0)
  const activeAgents = busyCount.value
  const recentJobs = Array.isArray(j.recent)
    ? j.recent.filter((job) => job.status !== 'cancelled')
    : []
  const latest = recentJobs[0] || null
  const workIsRunning = runningJobs > 0 || activeAgents > 0
  const runnerEnabled = j.runner_enabled === true
  const rolling = m.rolling_7d || {}
  const rate = Number(rolling.success_rate_pct)
  const teamTasks = rolling.team_tasks || {}
  const teamStatuses = teamTasks.by_status || {}
  const teamDone = Number(teamStatuses.done || 0)
  const teamFailed = Number(teamStatuses.failed || 0)
  const mission = campus.value?.mission || {}
  const rawMissionStatus = String(mission.status || m.mission_status || '')
  const missionStatus = missionStatusLabel(rawMissionStatus)
  const taskStats = mission.close_evaluation?.task_stats || {}
  const network = rolling.lan_stability || {}
  const networkDays = Number(network.days_ok || 0)
  const networkTarget = Number(network.days_target || 0)
  const networkPercent = networkTarget > 0
    ? Math.min(100, Math.round((networkDays / networkTarget) * 100))
    : 0
  let activityLabel = 'En veille — aucun travail en cours'
  let activityHint = 'Aucun agent ni job ne travaille en ce moment.'
  let activityTone = 'border-white/10 bg-white/[0.02]'
  if (workIsRunning) {
    activityLabel = 'Travail en cours'
    activityHint = `${activeAgents} agent${activeAgents === 1 ? '' : 's'} actif${activeAgents === 1 ? '' : 's'} · ${runningJobs} job${runningJobs === 1 ? '' : 's'} en cours.`
    activityTone = 'border-teal-400/25 bg-teal-400/[0.06]'
  } else if (queuedJobs > 0) {
    activityLabel = 'En attente — aucun travail en cours'
    activityHint = `${queuedJobs} job${queuedJobs === 1 ? '' : 's'} en file, mais zéro job ou agent actif.`
    activityTone = 'border-amber-400/25 bg-amber-400/[0.06]'
    if (!runnerEnabled) activityHint += ' Le runner est désactivé.'
  }
  const missionResultParts = []
  if (Number.isFinite(Number(taskStats.done)) && taskStats.done != null) {
    missionResultParts.push(`${taskStats.done} terminé${Number(taskStats.done) === 1 ? '' : 's'}`)
  }
  if (Number.isFinite(Number(taskStats.failed)) && taskStats.failed != null) {
    missionResultParts.push(`${taskStats.failed} échoué${Number(taskStats.failed) === 1 ? '' : 's'}`)
  }
  return {
    activityLabel,
    activityHint,
    activityTone,
    runnerLabel: runnerEnabled ? 'Runner activé' : 'Runner désactivé',
    runnerTone: runnerEnabled
      ? 'bg-teal-400/10 text-teal-200'
      : 'bg-amber-400/10 text-amber-200',
    runningJobs,
    queuedJobs,
    doneJobs,
    recentJobs: recentJobs.slice(0, 5),
    latestJobAt: latest?.updated_ts ? relativeJobTime(latest.updated_ts) : '',
    teamActivity: teamTasks.total
      ? `${teamDone} terminées · ${teamFailed} échouées`
      : '',
    successRate: Number.isFinite(rate) ? `${rate.toFixed(1)} %` : '—',
    missionStatus,
    missionTone: missionStatusTone(rawMissionStatus),
    objective: String(mission.objective || mission.name || ''),
    missionResult: missionResultParts.join(' · '),
    networkStability: networkTarget > 0 ? `${networkDays}/${networkTarget} jours` : '—',
    networkPercent,
    networkTone: network.stable ? 'text-teal-300' : 'text-amber-300',
  }
})

const automatedCycles = computed(() => {
  const report = campusReport.value || {}
  const coffee = report.coffee_fill || campus.value?.coffee_fill || {}
  const proposals = Array.isArray(report.coffee_proposals) ? report.coffee_proposals.length : 0
  const coffeeSkipped = Array.isArray(report.coffee_skipped) ? report.coffee_skipped : []
  const started = Array.isArray(report.started) ? report.started.length : 0
  const idle = Number(coffee.coffee_idle ?? campus.value?.decision?.coffee_idle ?? 0)
  const blockedReasons = [...new Set(coffeeSkipped.map(coffeeSkipLabel).filter(Boolean))]
  const ops = opsHealth.value || {}
  const failedHost = String(ops.summary || '').match(/\[KO\]\s+([^\n]+)/)?.[1] || ''
  const campusMetrics =
    `${idle} agent${idle === 1 ? '' : 's'} libres · ` +
    `${proposals} proposition${proposals === 1 ? '' : 's'} · ` +
    `${started} lancée${started === 1 ? '' : 's'}`

  return {
    campusAt: Number(report.ts || 0),
    campusLabel:
      report.outcome === 'nothing_to_start'
        ? 'Aucun travail déclenché'
        : started
          ? `${started} tâche${started === 1 ? '' : 's'} démarrée${started === 1 ? '' : 's'}`
          : report.outcome || 'Résultat du cycle indisponible',
    campusTone:
      report.outcome === 'nothing_to_start'
        ? 'text-amber-300'
        : started
          ? 'text-teal-300'
          : 'text-slate-400',
    campusDetail: report.outcome
      ? [campusMetrics, ...(proposals === 0 ? blockedReasons.slice(0, 2) : [])].join(' · ')
      : 'Le dernier résultat du Conductor n’est pas encore disponible.',
    opsAt: Number(ops.ts || 0),
    opsLabel:
      ops.perimeter_ok === false
        ? `Périmètre incomplet · ${ops.dry_run ? 'dry-run, aucune action appliquée' : 'à traiter'}`
        : ops.decision || 'Résultat du cycle indisponible',
    opsTone: ops.perimeter_ok === false ? 'text-rose-300' : 'text-teal-300',
    opsDetail: failedHost || String(ops.summary || 'Aucun détail de contrôle disponible.'),
  }
})

function coffeeSkipLabel(skip) {
  const reason = String(skip?.reason || '')
  if (reason === 'global_cooldown') return 'délai entre missions actif'
  if (reason === 'role_cooldown') return 'rôle sollicité récemment'
  if (reason.startsWith('recent_success:')) return 'playbook réussi récemment'
  if (reason === 'recent_qa_ok') return 'contrôle QA récent'
  if (reason === 'score_ineligible') return 'playbook suspendu après ses résultats'
  if (reason === 'no_idle_agent') return 'aucun spécialiste libre pour ce playbook'
  if (reason === 'not_enough_idle') return 'pas assez d’agents libres'
  if (reason === 'mission_open') return 'mission active'
  if (reason === 'no_capacity') return 'capacité de lancement atteinte'
  if (reason === 'role_not_allowlisted') return 'rôle hors périmètre autorisé'
  if (reason === 'disabled') return 'cycles Campus désactivés'
  return ''
}

const jobsHint = computed(() => {
  if (summary.value.queuedJobs) return `${summary.value.queuedJobs} job(s) attendent dans la file.`
  if (attentionAgents.value.length || l2PendingCount.value) return 'Une validation humaine ou un échec demande ton attention.'
  return ''
})

const attentionAgents = computed(() =>
  agents.value.filter((a) => a.status === 'failed' || a.status === 'review' || a.awaitingHumanApproval),
)

function missionStatusLabel(status) {
  const labels = {
    active: 'En cours',
    running: 'En cours',
    done: 'Terminée',
    closed_done: 'Terminée',
    failed: 'Échouée',
    closed_failed: 'Échouée',
    cancelled: 'Annulée',
    closed_cancelled: 'Annulée',
  }
  return labels[status] || (status ? status.replaceAll('_', ' ') : 'Non suivie')
}

function missionStatusTone(status) {
  if (status === 'failed' || status === 'closed_failed') return 'bg-rose-400/15 text-rose-300'
  if (status === 'done' || status === 'closed_done') return 'bg-emerald-400/15 text-emerald-300'
  if (status === 'active' || status === 'running') return 'bg-teal-400/15 text-teal-300'
  return 'bg-slate-400/10 text-slate-400'
}

function jobStatusLabel(status) {
  const labels = {
    done: 'Terminé',
    failed: 'Échec',
    queued: 'En file',
    planning: 'Planification',
    running: 'En cours',
    waiting_approval: 'Validation L2',
    cancelled: 'Annulé',
  }
  return labels[status] || status || 'Inconnu'
}

function jobStatusTone(status) {
  if (status === 'done') return 'text-emerald-300'
  if (status === 'failed') return 'text-rose-300'
  if (status === 'running' || status === 'planning') return 'text-teal-300'
  if (status === 'waiting_approval' || status === 'queued') return 'text-amber-300'
  return 'text-slate-300'
}

function relativeJobTime(timestamp) {
  const value = Number(timestamp)
  if (!Number.isFinite(value) || value <= 0) return 'date inconnue'
  const milliseconds = value < 1e12 ? value * 1000 : value
  const seconds = Math.round((milliseconds - Date.now()) / 1000)
  const formatter = new Intl.RelativeTimeFormat('fr', { numeric: 'auto' })
  if (Math.abs(seconds) < 60) return formatter.format(seconds, 'second')
  if (Math.abs(seconds) < 3600) return formatter.format(Math.round(seconds / 60), 'minute')
  if (Math.abs(seconds) < 86400) return formatter.format(Math.round(seconds / 3600), 'hour')
  return formatter.format(Math.round(seconds / 86400), 'day')
}

function formatJobDate(timestamp) {
  const value = Number(timestamp)
  if (!Number.isFinite(value) || value <= 0) return ''
  const milliseconds = value < 1e12 ? value * 1000 : value
  return new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' }).format(milliseconds)
}

function attentionLabel(a) {
  if (a.awaitingHumanApproval) return 'validation'
  return a.status === 'failed' ? 'échec' : 'revue'
}

function rowClass(a) {
  if (a.status === 'busy') return 'border-amber-400/25 bg-amber-400/5'
  if (a.status === 'review' || a.awaitingHumanApproval) return 'border-violet-400/25 bg-violet-400/5'
  if (a.status === 'failed') return 'border-rose-400/25 bg-rose-400/5'
  return 'border-white/10 bg-white/[0.02]'
}

function onMention(a) {
  appendMention(`@${a.agentId}`)
}
</script>
