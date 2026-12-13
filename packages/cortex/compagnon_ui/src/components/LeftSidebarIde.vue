<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useChat } from '../composables/useChat'
import { useLayout } from '../composables/useLayout'
import { PILOT_NAV } from '../lib/pilotLinks.js'
import MiniTopologyWidget from './MiniTopologyWidget.vue'
import ThemeToggle from './ThemeToggle.vue'

const {
  conversationId,
  conversations,
  loadConversations,
  switchConversation,
  startNewChat,
  archiveConversation,
  unarchiveConversation,
  deleteConversation,
} = useChat()

const {
  toggleHist,
  toggleCharacterPanel,
  toggleInfra,
  toggleAgentsLive,
  toggleCockpit,
  cockpitOpen,
} = useLayout()

const route = useRoute()
const router = useRouter()

const searchQuery = ref('')
const searchOpen = ref(false)
const showArchived = ref(false)
const profileMenuOpen = ref(false)
const busyId = ref(null)
const pinnedIds = ref([])

const PIN_KEY = 'lbg_orch_pinned_conversations'
const deployEnv = (import.meta.env.VITE_DEPLOY_ENV || 'dev').toLowerCase()
const envLabel = (import.meta.env.VITE_ENV_LABEL || '').trim() || deployEnv.toUpperCase()
const isProd = deployEnv === 'prod' || deployEnv === 'production'

function loadPinned() {
  try {
    const raw = localStorage.getItem(PIN_KEY)
    pinnedIds.value = raw ? JSON.parse(raw) : []
  } catch {
    pinnedIds.value = []
  }
}

function savePinned() {
  try {
    localStorage.setItem(PIN_KEY, JSON.stringify(pinnedIds.value))
  } catch {
    /* ignore */
  }
}

function isPinned(id) {
  return pinnedIds.value.includes(id)
}

function togglePin(id, event) {
  event?.stopPropagation()
  if (isPinned(id)) {
    pinnedIds.value = pinnedIds.value.filter((x) => x !== id)
  } else {
    pinnedIds.value = [...pinnedIds.value, id]
  }
  savePinned()
}

function isToday(iso) {
  if (!iso) return false
  const d = new Date(iso)
  const now = new Date()
  return d.toDateString() === now.toDateString()
}

function relativeAge(iso) {
  if (!iso) return ''
  const ms = Date.now() - new Date(iso).getTime()
  if (Number.isNaN(ms) || ms < 0) return ''
  const m = Math.floor(ms / 60000)
  if (m < 1) return '1m'
  if (m < 60) return `${m}m`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h`
  const d = Math.floor(h / 24)
  return `${d}d`
}

function titleOf(c) {
  return (c?.title || '').trim() || 'Nouvelle discussion'
}

const filtered = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  const list = Array.isArray(conversations.value) ? conversations.value : []
  if (!q) return list
  return list.filter((c) => titleOf(c).toLowerCase().includes(q))
})

const activeList = computed(() => filtered.value.filter((c) => !c.archived))
const archived = computed(() => filtered.value.filter((c) => Boolean(c.archived)))
const pinned = computed(() => activeList.value.filter((c) => isPinned(c.id)))
const today = computed(() => activeList.value.filter((c) => !isPinned(c.id) && isToday(c.updated_at)))
const older = computed(() => activeList.value.filter((c) => !isPinned(c.id) && !isToday(c.updated_at)))

function onNew() {
  startNewChat()
  if (route.path !== '/') router.push('/')
}

async function onSelect(id) {
  await switchConversation(id)
  if (route.path !== '/') router.push('/')
}

async function onArchive(c, ev) {
  ev?.stopPropagation()
  busyId.value = c.id
  try {
    await archiveConversation(c.id)
  } finally {
    busyId.value = null
  }
}

async function onUnarchive(c, ev) {
  ev?.stopPropagation()
  busyId.value = c.id
  try {
    await unarchiveConversation(c.id)
  } finally {
    busyId.value = null
  }
}

async function onDelete(c, ev) {
  ev?.stopPropagation()
  const ok = window.confirm(`Supprimer définitivement « ${titleOf(c)} » ?`)
  if (!ok) return
  busyId.value = c.id
  try {
    await deleteConversation(c.id)
  } finally {
    busyId.value = null
  }
}

onMounted(() => {
  loadPinned()
  loadConversations()
})

watch(conversationId, () => {
  loadConversations()
})
</script>

<template>
  <aside class="hidden sm:flex w-60 bg-[#111215] border-r border-white/6 flex-col h-full z-20 shrink-0 select-none">
    <!-- 1. En-tête Compagnon DEV (exactement en haut à gauche comme la maquette) -->
    <div class="px-3 py-2.5 border-b border-white/6 bg-[#0b101b]/90 flex items-center justify-between gap-2">
      <div class="flex items-center gap-2.5 min-w-0">
        <div class="h-8 w-8 rounded-lg bg-gradient-to-tr from-emerald-600/30 to-teal-500/20 border border-emerald-500/35 flex items-center justify-center shrink-0 shadow-md">
          <span class="font-outfit font-black text-emerald-400 text-sm leading-none">C</span>
        </div>
        <div class="min-w-0">
          <div class="flex items-center gap-1.5">
            <span class="text-sm font-bold font-outfit text-white tracking-tight truncate">Compagnon</span>
            <span
              class="inline-flex items-center rounded px-1 py-0.5 text-[8px] font-bold tracking-widest uppercase shrink-0 border"
              :class="isProd ? 'border-rose-500/40 bg-rose-500/10 text-rose-300' : 'border-white/15 bg-white/5 text-slate-300'"
            >
              {{ envLabel }}
            </span>
          </div>
          <div class="flex items-center gap-1 mt-0.5">
            <span class="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse-soft shrink-0"></span>
            <span class="text-[9px] text-emerald-400/90 font-medium truncate">Présent · Prêt à agir</span>
          </div>
        </div>
      </div>

      <button
        type="button"
        class="p-1 rounded-md text-slate-500 hover:text-slate-200 hover:bg-white/5 transition-colors cursor-pointer"
        title="Replier la barre latérale"
        @click="toggleHist"
      >
        <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 19l-7-7 7-7m8 14l-7-7 7-7" />
        </svg>
      </button>
    </div>

    <!-- 2. Actions rapides style Cursor : New Agent & Search -->
    <div class="px-2.5 pt-2.5 pb-1.5 space-y-1">
      <button
        type="button"
        class="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white hover:bg-white/6 transition-colors cursor-pointer"
        @click="onNew"
      >
        <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
        </svg>
        <span>New Agent</span>
      </button>

      <div v-if="!searchOpen">
        <button
          type="button"
          class="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-400 hover:text-white hover:bg-white/6 transition-colors cursor-pointer"
          @click="searchOpen = true"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5 text-slate-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
          <span>Search</span>
        </button>
      </div>
      <div v-else class="flex items-center gap-1 px-2 py-1 rounded-lg bg-[#1a1c21] border border-white/10">
        <svg xmlns="http://www.w3.org/2000/svg" class="h-3 w-3 text-slate-500 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
        </svg>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="Filtrer..."
          class="w-full bg-transparent text-xs text-slate-200 placeholder-slate-500 focus:outline-none"
          autofocus
        />
        <button
          type="button"
          class="text-[10px] text-slate-500 hover:text-slate-200 px-1 cursor-pointer"
          @click="searchQuery = ''; searchOpen = false"
        >✕</button>
      </div>
    </div>

    <!-- 3. Liste des discussions (Today / Older / Archived) -->
    <div class="flex-1 overflow-y-auto scrollbar-custom px-2 py-1 space-y-3 min-h-0">
      <section v-if="pinned.length">
        <h3 class="px-2 text-[10px] font-semibold text-slate-500 mb-1">Épinglées</h3>
        <ul class="space-y-0.5">
          <li v-for="c in pinned" :key="c.id">
            <div
              class="w-full text-left px-2 py-1.5 rounded-md text-xs group cursor-pointer transition-colors"
              :class="c.id === conversationId ? 'bg-white/10 text-white' : 'text-slate-400 hover:bg-white/5 hover:text-slate-200'"
              @click="onSelect(c.id)"
            >
              <div class="flex items-center gap-1.5">
                <span class="h-1.5 w-1.5 rounded-full shrink-0" :class="c.id === conversationId ? 'bg-teal-400' : 'bg-amber-400/70'"></span>
                <span class="flex-1 truncate" :title="titleOf(c)">{{ titleOf(c) }}</span>
                <span class="text-[10px] text-slate-500 shrink-0">{{ relativeAge(c.updated_at) }}</span>
              </div>
              <div class="hidden group-hover:flex gap-2 mt-1 pl-3">
                <button type="button" class="text-[9px] text-amber-300 hover:underline cursor-pointer" @click="togglePin(c.id, $event)">★</button>
                <button type="button" class="text-[9px] text-slate-400 hover:text-sky-300 cursor-pointer" :disabled="busyId === c.id" @click="onArchive(c, $event)">Archiver</button>
                <button type="button" class="text-[9px] text-slate-400 hover:text-rose-400 cursor-pointer" :disabled="busyId === c.id" @click="onDelete(c, $event)">Suppr.</button>
              </div>
            </div>
          </li>
        </ul>
      </section>

      <section v-if="today.length">
        <h3 class="px-2 text-[10px] font-semibold text-slate-500 mb-1">Today</h3>
        <ul class="space-y-0.5">
          <li v-for="c in today" :key="c.id">
            <div
              class="w-full text-left px-2 py-1.5 rounded-md text-xs group cursor-pointer transition-colors"
              :class="c.id === conversationId ? 'bg-white/10 text-white' : 'text-slate-400 hover:bg-white/5 hover:text-slate-200'"
              @click="onSelect(c.id)"
            >
              <div class="flex items-center gap-1.5">
                <span class="h-1.5 w-1.5 rounded-full shrink-0" :class="c.id === conversationId ? 'bg-teal-400' : 'bg-slate-600'"></span>
                <span class="flex-1 truncate" :title="titleOf(c)">{{ titleOf(c) }}</span>
                <span class="text-[10px] text-slate-500 shrink-0">{{ relativeAge(c.updated_at) }}</span>
              </div>
              <div class="hidden group-hover:flex gap-2 mt-1 pl-3">
                <button type="button" class="text-[9px] text-slate-400 hover:text-amber-300 cursor-pointer" @click="togglePin(c.id, $event)">☆</button>
                <button type="button" class="text-[9px] text-slate-400 hover:text-sky-300 cursor-pointer" :disabled="busyId === c.id" @click="onArchive(c, $event)">Archiver</button>
                <button type="button" class="text-[9px] text-slate-400 hover:text-rose-400 cursor-pointer" :disabled="busyId === c.id" @click="onDelete(c, $event)">Suppr.</button>
              </div>
            </div>
          </li>
        </ul>
      </section>

      <section v-if="older.length">
        <h3 class="px-2 text-[10px] font-semibold text-slate-500 mb-1">Older</h3>
        <ul class="space-y-0.5">
          <li v-for="c in older" :key="c.id">
            <div
              class="w-full text-left px-2 py-1.5 rounded-md text-xs group cursor-pointer transition-colors"
              :class="c.id === conversationId ? 'bg-white/10 text-white' : 'text-slate-400 hover:bg-white/5 hover:text-slate-200'"
              @click="onSelect(c.id)"
            >
              <div class="flex items-center gap-1.5">
                <span class="h-1.5 w-1.5 rounded-full shrink-0" :class="c.id === conversationId ? 'bg-teal-400' : 'bg-slate-600'"></span>
                <span class="flex-1 truncate" :title="titleOf(c)">{{ titleOf(c) }}</span>
                <span class="text-[10px] text-slate-500 shrink-0">{{ relativeAge(c.updated_at) }}</span>
              </div>
              <div class="hidden group-hover:flex gap-2 mt-1 pl-3">
                <button type="button" class="text-[9px] text-slate-400 hover:text-amber-300 cursor-pointer" @click="togglePin(c.id, $event)">☆</button>
                <button type="button" class="text-[9px] text-slate-400 hover:text-sky-300 cursor-pointer" :disabled="busyId === c.id" @click="onArchive(c, $event)">Archiver</button>
                <button type="button" class="text-[9px] text-slate-400 hover:text-rose-400 cursor-pointer" :disabled="busyId === c.id" @click="onDelete(c, $event)">Suppr.</button>
              </div>
            </div>
          </li>
        </ul>
      </section>

      <section>
        <button
          type="button"
          class="px-2 text-[10px] font-semibold text-slate-500 hover:text-slate-300 cursor-pointer"
          @click="showArchived = !showArchived"
        >
          Archived ({{ archived.length }}) {{ showArchived ? '▾' : '▸' }}
        </button>
        <ul v-if="showArchived" class="space-y-0.5 mt-1">
          <li v-for="c in archived" :key="c.id">
            <div
              class="w-full text-left px-2 py-1 rounded-md text-xs group cursor-pointer text-slate-500 hover:bg-white/5"
              @click="onSelect(c.id)"
            >
              <div class="flex items-center gap-1.5">
                <span class="flex-1 truncate opacity-75" :title="titleOf(c)">{{ titleOf(c) }}</span>
                <span class="text-[9px] shrink-0">{{ relativeAge(c.updated_at) }}</span>
              </div>
              <div class="hidden group-hover:flex gap-2 mt-0.5">
                <button type="button" class="text-[9px] hover:text-emerald-300 cursor-pointer" :disabled="busyId === c.id" @click="onUnarchive(c, $event)">Restaurer</button>
                <button type="button" class="text-[9px] hover:text-rose-400 cursor-pointer" :disabled="busyId === c.id" @click="onDelete(c, $event)">Suppr.</button>
              </div>
            </div>
          </li>
          <li v-if="!archived.length" class="px-2 text-[10px] text-slate-600 italic">Aucune archive</li>
        </ul>
      </section>
    </div>

    <!-- 4. Mini-Widget Topologie Second Brain en bas à gauche (comme sur la maquette) -->
    <MiniTopologyWidget />

    <!-- 5. Pied de barre : Profil Stève + menu complet d'accès Studio -->
    <div class="relative border-t border-white/6 px-3 py-2 bg-[#0e0f12] flex items-center justify-between gap-2">
      <button
        type="button"
        class="flex items-center gap-2 min-w-0 flex-1 text-left hover:opacity-90 transition-opacity cursor-pointer"
        @click="profileMenuOpen = !profileMenuOpen"
      >
        <div class="h-7 w-7 rounded-full bg-slate-800 border border-white/15 flex items-center justify-center text-[10px] font-bold text-slate-200 shrink-0">
          SD
        </div>
        <div class="min-w-0 leading-tight">
          <div class="text-[11px] font-semibold text-slate-200 truncate">Stève DESHARCHES</div>
          <div class="text-[9px] text-slate-500 truncate">LBG Studios · Admin</div>
        </div>
      </button>

      <button
        type="button"
        class="p-1.5 rounded-md text-slate-500 hover:text-white hover:bg-white/8 transition-colors cursor-pointer"
        title="Menu Studio & Outils"
        @click="profileMenuOpen = !profileMenuOpen"
      >
        <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h7" />
        </svg>
      </button>

      <!-- Menu Popover complet pour garder accès à toutes les routes & outils -->
      <div
        v-if="profileMenuOpen"
        class="absolute bottom-full left-2 right-2 mb-1.5 rounded-xl border border-white/10 bg-[#181a20] shadow-2xl p-2 space-y-1 text-xs z-50"
      >
        <div class="px-2 py-1 text-[9px] font-bold uppercase tracking-wider text-slate-500">Vues Compagnon</div>
        <RouterLink to="/lyra" class="flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white" @click="profileMenuOpen = false">
          <span>⚡</span><span>Lyra Advanced</span>
        </RouterLink>
        <RouterLink to="/brain" class="flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white" @click="profileMenuOpen = false">
          <span>🧠</span><span>Conscience 3D Plein écran</span>
        </RouterLink>
        <RouterLink to="/agents/map" class="flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white" @click="profileMenuOpen = false">
          <span>🗺️</span><span>Carte des Agents</span>
        </RouterLink>
        <RouterLink to="/providers/catalog" class="flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white" @click="profileMenuOpen = false">
          <span>🗂️</span><span>Catalogue LLM</span>
        </RouterLink>

        <div class="border-t border-white/8 my-1"></div>
        <div class="px-2 py-1 text-[9px] font-bold uppercase tracking-wider text-slate-500">Panneaux & Pilot Ops</div>
        <button type="button" class="w-full text-left flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white cursor-pointer" @click="toggleCockpit(); profileMenuOpen = false">
          <span>🎛️</span><span>{{ cockpitOpen ? 'Masquer Cockpit droit' : 'Afficher Cockpit droit' }}</span>
        </button>
        <button type="button" class="w-full text-left flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white cursor-pointer" @click="toggleCharacterPanel(); profileMenuOpen = false">
          <span>🎚️</span><span>Caractère (7 dials)</span>
        </button>
        <button type="button" class="w-full text-left flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white cursor-pointer" @click="toggleInfra(); profileMenuOpen = false">
          <span>🖥️</span><span>Infra LAN</span>
        </button>
        <button type="button" class="w-full text-left flex items-center gap-2 px-2 py-1.5 rounded-lg text-slate-300 hover:bg-white/8 hover:text-white cursor-pointer" @click="$router.push('/agents'); profileMenuOpen = false">
          <span>🤖</span><span>Agents Live</span>
        </button>

        <div class="border-t border-white/8 my-1"></div>
        <div class="flex flex-wrap gap-1 px-1 py-1">
          <a
            v-for="link in PILOT_NAV"
            :key="link.id"
            :href="link.href"
            target="_blank"
            rel="noopener noreferrer"
            class="px-2 py-1 rounded-md bg-white/5 hover:bg-teal-500/20 text-[10px] text-slate-300 hover:text-teal-200 transition-colors"
          >
            {{ link.label }} ↗
          </a>
        </div>
        <div class="flex items-center justify-between px-2 pt-1 border-t border-white/8">
          <span class="text-[10px] text-slate-500">Thème</span>
          <ThemeToggle />
        </div>
      </div>
    </div>
  </aside>
</template>
