<script setup>
import { ref, computed, nextTick, watch } from 'vue'
import { http } from '../api/http'
import { useActivity } from '../composables/useActivity'
import { useChat } from '../composables/useChat'

const HISTORY_KEY = 'lbg_mini_terminal_history'
const MAX_HISTORY = 40

const { current, history, clearActivity } = useActivity()
const { queuePrompt } = useChat()

const cmdInput = ref('')
const localLogs = ref([])
const scrollRef = ref(null)
const histCursor = ref(-1)

function loadCmdHistory() {
  try {
    const raw = localStorage.getItem(HISTORY_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === 'string') : []
  } catch {
    return []
  }
}

const cmdHistory = ref(loadCmdHistory())

function pushCmdHistory(cmd) {
  const list = cmdHistory.value.filter((x) => x !== cmd)
  list.push(cmd)
  cmdHistory.value = list.slice(-MAX_HISTORY)
  histCursor.value = -1
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(cmdHistory.value))
  } catch {
    /* ignore */
  }
}

function onHistoryKey(dir) {
  const list = cmdHistory.value
  if (!list.length) return
  if (dir === 'up') {
    if (histCursor.value === -1) histCursor.value = list.length - 1
    else histCursor.value = Math.max(0, histCursor.value - 1)
    cmdInput.value = list[histCursor.value] || ''
  } else {
    if (histCursor.value === -1) return
    if (histCursor.value >= list.length - 1) {
      histCursor.value = -1
      cmdInput.value = ''
    } else {
      histCursor.value += 1
      cmdInput.value = list[histCursor.value] || ''
    }
  }
}

const displayLines = computed(() => {
  const out = []
  const hist = Array.isArray(history.value) ? history.value.slice(-2) : []
  for (const act of hist) {
    for (const l of (act.lines || []).slice(-3)) {
      out.push({ text: l.text, level: l.level || 'info' })
    }
  }
  if (current.value?.lines?.length) {
    for (const l of current.value.lines.slice(-6)) {
      out.push({ text: l.text, level: l.level || 'info' })
    }
  }
  for (const l of localLogs.value.slice(-24)) {
    out.push(l)
  }
  return out.slice(-26)
})

watch(
  displayLines,
  () => {
    nextTick(() => {
      if (scrollRef.value) scrollRef.value.scrollTop = scrollRef.value.scrollHeight
    })
  },
  { deep: true }
)

function clearTerminal() {
  localLogs.value = []
  clearActivity()
}

async function showHistory() {
  const recent = cmdHistory.value.slice(-8)
  localLogs.value.push({ text: '— Commandes locales récentes —', level: 'ok' })
  if (!recent.length) {
    localLogs.value.push({ text: '(aucune commande enregistrée)', level: 'info' })
  } else {
    recent.forEach((cmd, idx) => {
      localLogs.value.push({ text: `  ${idx + 1}. ${cmd}`, level: 'info' })
    })
  }
  try {
    const res = await http.get('/webhooks/events', { params: { limit: 6 } })
    const raw = res?.data
    const events = Array.isArray(raw) ? raw : Array.isArray(raw?.events) ? raw.events : []
    localLogs.value.push({ text: `— Événements QG (${events.length}) —`, level: 'ok' })
    for (const ev of events.slice(0, 6)) {
      const src = ev?.source || 'qg'
      const summary = ev?.summary || ev?.event || ev?.message || JSON.stringify(ev).slice(0, 80)
      localLogs.value.push({ text: `  [${src}] ${String(summary).slice(0, 110)}`, level: 'info' })
    }
  } catch {
    localLogs.value.push({ text: '  (événements QG indisponibles)', level: 'warn' })
  }
}

async function submitCommand() {
  const raw = cmdInput.value.trim()
  if (!raw) return
  cmdInput.value = ''

  if (raw === 'clear' || raw === 'cls') {
    clearTerminal()
    return
  }

  pushCmdHistory(raw)
  localLogs.value.push({ text: `lbg_studios main > ${raw}`, level: 'cmd' })

  if (raw === 'help') {
    localLogs.value.push({
      text: 'Commandes : history | status | brief | audit | !<cmd> (Gladys outillée) | clear | ou prompt → Compagnon',
      level: 'ok',
    })
    return
  }
  if (raw === 'history' || raw === 'hist') {
    await showHistory()
    return
  }
  if (raw === 'status') {
    queuePrompt('Fais un diagnostic santé et infra LAN des services actifs.')
    window.dispatchEvent(new CustomEvent('compagnon:send-draft'))
    localLogs.value.push({ text: '→ Diagnostic LAN envoyé à Compagnon', level: 'ok' })
    return
  }
  if (raw === 'brief') {
    queuePrompt('Fais mon brief du matin : état du Studio, priorités et alertes.')
    window.dispatchEvent(new CustomEvent('compagnon:send-draft'))
    localLogs.value.push({ text: '→ Brief du matin lancé', level: 'ok' })
    return
  }
  if (raw === 'audit') {
    queuePrompt('Exécute la commande `git status -sb` et fais un audit rapide des services LAN et du dépôt.')
    window.dispatchEvent(new CustomEvent('compagnon:send-draft'))
    localLogs.value.push({ text: '→ Audit LAN & dépôt envoyé à Gladys outillée', level: 'ok' })
    return
  }
  if (raw.startsWith('!')) {
    const shellCmd = raw.slice(1).trim()
    if (!shellCmd) {
      localLogs.value.push({ text: 'Usage : !<commande> (ex. !git log -5)', level: 'warn' })
      return
    }
    queuePrompt(`Exécute la commande \`${shellCmd}\` et renvoie la sortie brute concise.`)
    window.dispatchEvent(new CustomEvent('compagnon:send-draft'))
    localLogs.value.push({ text: `→ Exécution outillée envoyée : ${shellCmd}`, level: 'ok' })
    return
  }

  queuePrompt(raw)
  window.dispatchEvent(new CustomEvent('compagnon:send-draft'))
  localLogs.value.push({ text: '→ Transmis au fil Compagnon', level: 'info' })
}
</script>

<template>
  <div class="h-full rounded-xl border border-white/8 bg-[#121317] flex flex-col overflow-hidden shadow-lg font-mono">
    <!-- Barre de titre style IDE Terminal -->
    <div class="px-2.5 py-1.5 bg-[#17181d] border-b border-white/6 flex items-center justify-between text-[10px] text-slate-400 shrink-0 select-none">
      <div class="flex items-center gap-2">
        <span class="text-slate-200 font-semibold border-b border-teal-400 pb-0.5">Terminal</span>
        <span class="text-slate-600">···</span>
      </div>
      <div class="flex items-center gap-2 text-[9px] text-slate-500">
        <span class="hidden sm:inline text-slate-400">bash · LBG_Studios</span>
        <button
          type="button"
          class="hover:text-slate-200 transition-colors cursor-pointer"
          title="Effacer la console"
          @click="clearTerminal"
        >
          🗑
        </button>
      </div>
    </div>

    <!-- Flux de sortie + ligne de commande interactive -->
    <div
      ref="scrollRef"
      class="flex-1 p-2.5 overflow-y-auto scrollbar-custom text-[11px] leading-relaxed space-y-1 bg-[#0e0f12] min-h-0"
    >
      <div
        v-for="(line, i) in displayLines"
        :key="i"
        class="break-words"
        :class="{
          'text-slate-200': line.level === 'cmd',
          'text-emerald-400': line.level === 'ok',
          'text-amber-300': line.level === 'warn',
          'text-rose-400': line.level === 'err' || line.level === 'error',
          'text-slate-400': !line.level || line.level === 'info',
        }"
      >
        {{ line.text }}
      </div>

      <!-- Prompt interactif style maquette : LBG_Studios main > -->
      <form class="flex items-center gap-1.5 pt-0.5" @submit.prevent="submitCommand">
        <span class="text-teal-400/90 shrink-0">LBG_Studios</span>
        <span class="text-slate-500 shrink-0">main</span>
        <span class="text-emerald-400 shrink-0">&gt;</span>
        <input
          v-model="cmdInput"
          type="text"
          class="flex-1 bg-transparent text-slate-100 placeholder-slate-600 focus:outline-none text-[11px] min-w-0"
          placeholder="help, history, audit, !<cmd>…"
          autocomplete="off"
          spellcheck="false"
          @keydown.up.prevent="onHistoryKey('up')"
          @keydown.down.prevent="onHistoryKey('down')"
        />
      </form>
    </div>
  </div>
</template>
