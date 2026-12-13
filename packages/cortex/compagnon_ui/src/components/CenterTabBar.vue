<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { apiUrl } from '@/api/http'
import { useLayout } from '../composables/useLayout'
import { useChat } from '../composables/useChat'
import { useInitiative } from '../composables/useInitiative'
import { PILOT_LINKS } from '../lib/pilotLinks.js'

const {
  histCollapsed,
  cockpitOpen,
  infraCollapsed,
  agentsLiveCollapsed,
  opsMetricsVisible,
  characterPanelOpen,
  toggleHist,
  toggleCockpit,
  toggleInfra,
  toggleAgentsLive,
  toggleOpsMetrics,
  toggleCharacterPanel,
  openVisioCall,
} = useLayout()

const { conversations, conversationId, messages, startNewChat } = useChat()
const { selfLine, lastSelf } = useInitiative()

const cpuUsage = ref(null)
const memUsagePct = ref(null)
const memUsedMb = ref(null)
const memTotalMb = ref(null)
const moreOpen = ref(false)

const activeTabTitle = computed(() => {
  if (!messages.value?.length) return 'New Agent'
  const hit = (conversations.value || []).find((c) => c.id === conversationId.value)
  const t = (hit?.title || '').trim()
  if (t) return t.length > 26 ? `${t.slice(0, 24)}…` : t
  const firstUser = messages.value.find((m) => m.role === 'user')
  const raw = String(firstUser?.content || '').trim()
  if (raw) return raw.length > 26 ? `${raw.slice(0, 24)}…` : raw
  return 'Conversation'
})

function formatRamGiB(mb) {
  if (mb == null || typeof mb !== 'number') return ''
  return `${(mb / 1024).toFixed(1)} Go`
}

async function refreshMetrics() {
  if (!opsMetricsVisible.value) return
  try {
    const r = await fetch(apiUrl('/metrics'))
    if (!r.ok) return
    const data = await r.json()
    const sys = data?.system
    const cpu = sys?.cpu_usage_pct
    if (typeof cpu === 'number') cpuUsage.value = Math.round(cpu)
    const mp = sys?.memory_usage_pct
    if (typeof mp === 'number') memUsagePct.value = Math.round(mp)
    else memUsagePct.value = null
    const mu = sys?.memory_used_mb
    const mt = sys?.memory_total_mb
    memUsedMb.value = typeof mu === 'number' ? mu : null
    memTotalMb.value = typeof mt === 'number' ? mt : null
  } catch {
    /* best-effort */
  }
}

let intervalId = null
onMounted(() => {
  refreshMetrics()
  intervalId = setInterval(refreshMetrics, 2500)
})
onUnmounted(() => {
  if (intervalId) clearInterval(intervalId)
})
</script>

<template>
  <header class="bg-[#141519] border-b border-white/6 z-20 shrink-0 select-none">
    <div class="h-10 flex items-center justify-between px-2.5 gap-2">
      <!-- Gauche : toggle sidebar (si repliée) + onglet actif style Cursor -->
      <div class="flex items-center gap-1.5 min-w-0">
        <button
          v-if="histCollapsed"
          type="button"
          class="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-white/8 transition-colors cursor-pointer"
          title="Afficher la barre latérale"
          @click="toggleHist"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16" />
          </svg>
        </button>

        <div class="inline-flex items-center gap-2 px-2.5 py-1 rounded-md bg-[#1d1f25] border border-white/8 text-xs text-slate-200 max-w-[230px]">
          <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
          </svg>
          <span class="truncate font-medium">{{ activeTabTitle }}</span>
          <button
            type="button"
            class="text-slate-500 hover:text-white transition-colors ml-0.5 cursor-pointer"
            title="Fermer / Nouvelle conversation"
            @click="startNewChat"
          >
            ×
          </button>
        </div>

        <button
          type="button"
          class="p-1 rounded-md text-slate-400 hover:text-white hover:bg-white/8 transition-colors cursor-pointer"
          title="Nouveau fil (New Agent)"
          @click="startNewChat"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
          </svg>
        </button>
      </div>

      <!-- Centre/Droite : Pilule CPU / RAM compacte comme sur la maquette -->
      <div class="flex items-center gap-2">
        <div
          v-if="opsMetricsVisible"
          class="hidden md:flex items-center gap-2.5 bg-[#0b1220] px-3 py-1 rounded-lg border border-white/10 text-[11px] shadow-inner"
        >
          <div class="flex items-center gap-1.5">
            <span class="text-[9px] text-slate-400 font-bold uppercase tracking-wider">CPU</span>
            <span class="font-mono text-slate-200 font-semibold">{{ cpuUsage === null ? '—' : cpuUsage + '%' }}</span>
            <div class="w-10 h-1 bg-slate-800 rounded-full overflow-hidden">
              <div class="h-full bg-teal-400 transition-all duration-700" :style="{ width: (cpuUsage ?? 0) + '%' }"></div>
            </div>
          </div>
          <div class="h-3 w-[1px] bg-white/10"></div>
          <div class="flex items-center gap-1.5">
            <span class="text-[9px] text-slate-400 font-bold uppercase tracking-wider">RAM</span>
            <span class="font-mono text-slate-200 font-semibold">{{ memUsagePct === null ? '—' : memUsagePct + '%' }}</span>
            <div class="w-10 h-1 bg-slate-800 rounded-full overflow-hidden">
              <div class="h-full bg-sky-400 transition-all duration-700" :style="{ width: (memUsagePct ?? 0) + '%' }"></div>
            </div>
          </div>
          <span
            v-if="memUsedMb != null && memTotalMb != null"
            class="hidden xl:inline text-[9px] text-slate-500 font-mono"
          >{{ formatRamGiB(memUsedMb) }}/{{ formatRamGiB(memTotalMb) }}</span>
        </div>

        <!-- Bouton Appel Visio Lia temps réel (Palier 1) -->
        <button
          type="button"
          class="px-2.5 py-1 rounded-md border border-cyan-400/35 bg-cyan-950/55 text-cyan-200 hover:bg-cyan-500 hover:text-slate-950 hover:border-cyan-300 text-[11px] font-semibold flex items-center gap-1 transition-colors cursor-pointer"
          title="Appel Visio Lia (100 % local : streaming vocal, barge-in, suivi regard)"
          @click="openVisioCall"
        >
          <span>📹</span>
          <span class="hidden sm:inline">Visio</span>
        </button>

        <!-- Bouton toggle cockpit droit + menu discret ⋯ -->
        <button
          type="button"
          class="p-1.5 rounded-md transition-colors cursor-pointer"
          :class="cockpitOpen ? 'text-teal-300 bg-teal-500/10' : 'text-slate-400 hover:text-white hover:bg-white/8'"
          :title="cockpitOpen ? 'Masquer le Cockpit Compagnon' : 'Afficher le Cockpit Compagnon'"
          @click="toggleCockpit"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 5a1 1 0 011-1h14a1 1 0 011 1v14a1 1 0 01-1 1H5a1 1 0 01-1-1V5zm10-1v16" />
          </svg>
        </button>

        <div class="relative">
          <button
            type="button"
            class="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-white/8 transition-colors cursor-pointer"
            title="Plus d'outils (Infra, Agents, Caractère, Pilot)"
            @click="moreOpen = !moreOpen"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 12h.01M12 12h.01M19 12h.01" />
            </svg>
          </button>

          <div
            v-if="moreOpen"
            class="absolute right-0 mt-1.5 w-48 rounded-xl border border-white/10 bg-[#1a1c22] shadow-2xl p-1.5 text-xs space-y-0.5 z-50"
          >
            <button type="button" class="w-full text-left flex items-center justify-between px-2.5 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 cursor-pointer" @click="toggleOpsMetrics(); moreOpen = false">
              <span>CPU / RAM</span>
              <span class="text-[10px] font-mono" :class="opsMetricsVisible ? 'text-teal-400' : 'text-slate-500'">{{ opsMetricsVisible ? 'ON' : 'OFF' }}</span>
            </button>
            <button type="button" class="w-full text-left flex items-center justify-between px-2.5 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 cursor-pointer" @click="toggleInfra(); moreOpen = false">
              <span>Infra LAN</span>
              <span class="text-[10px] font-mono" :class="!infraCollapsed ? 'text-teal-400' : 'text-slate-500'">{{ !infraCollapsed ? 'ON' : 'OFF' }}</span>
            </button>
            <button type="button" class="w-full text-left flex items-center justify-between px-2.5 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 cursor-pointer" @click="$router.push('/agents'); moreOpen = false">
              <span>Agents Live</span>
              <span class="text-[10px] font-mono" :class="!agentsLiveCollapsed ? 'text-teal-400' : 'text-slate-500'">{{ !agentsLiveCollapsed ? 'ON' : 'OFF' }}</span>
            </button>
            <button type="button" class="w-full text-left flex items-center justify-between px-2.5 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 cursor-pointer" @click="toggleCharacterPanel(); moreOpen = false">
              <span>Caractère (Dials)</span>
              <span class="text-[10px] font-mono" :class="characterPanelOpen ? 'text-teal-400' : 'text-slate-500'">{{ characterPanelOpen ? 'ON' : 'OFF' }}</span>
            </button>
            <div class="border-t border-white/8 my-1"></div>
            <a
              :href="PILOT_LINKS.home"
              target="_blank"
              rel="noopener noreferrer"
              class="flex items-center justify-between px-2.5 py-1.5 rounded-lg text-teal-300 hover:bg-teal-500/15"
              @click="moreOpen = false"
            >
              <span>Pilot Ops</span>
              <span>↗</span>
            </a>
          </div>
        </div>
      </div>
    </div>

    <!-- Ligne Self-State discrète si active -->
    <div
      v-if="selfLine"
      class="px-3 pb-1.5"
      :title="lastSelf?.enabled ? 'Self-State Agency' : 'Self'"
      role="status"
    >
      <div class="flex items-center gap-1.5 px-2 py-0.5 rounded bg-[#0e1015] border border-white/6 text-[10px]">
        <span class="h-1.5 w-1.5 rounded-full bg-teal-400 shrink-0" aria-hidden="true" />
        <span class="text-[9px] font-bold uppercase tracking-wider text-teal-300/90 shrink-0">Self</span>
        <span class="text-slate-400 truncate">{{ selfLine }}</span>
      </div>
    </div>
  </header>
</template>
