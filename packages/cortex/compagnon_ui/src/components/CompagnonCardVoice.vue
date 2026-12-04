<script setup>
import { ref, computed, onMounted } from 'vue'
import { useChat } from '../composables/useChat'
import { useLayout } from '../composables/useLayout'
import { isTtsEnabled, setTtsEnabled, fetchTtsHealth, stopTts } from '@/lib/tts'

const { messages, queuePrompt } = useChat()
const { openVisioCall } = useLayout()

const ttsOn = ref(false)
const ttsReady = ref(false)

const hasConversation = computed(() => Boolean(messages.value && messages.value.length > 0))

const STARTERS = [
  {
    id: 'morning',
    title: 'Brief du matin',
    compactLabel: 'Brief',
    icon: '☀️',
    prompt: 'Fais mon brief du matin : état du Studio, priorités et alertes.',
    description: 'Point sur la veille, priorités et métriques du Studio.',
    colorClass: 'border-amber-500/35 bg-amber-950/35 text-amber-200 hover:bg-amber-900/45 hover:border-amber-400/70',
  },
  {
    id: 'selfcheck',
    title: 'Audit Santé & Infra LAN',
    compactLabel: 'Audit LAN',
    icon: '🔍',
    prompt: 'Fais un diagnostic santé et infra LAN des services actifs.',
    description: 'Sondes des VM Proxmox, Hub .246 et services actifs.',
    colorClass: 'border-cyan-500/35 bg-cyan-950/35 text-cyan-200 hover:bg-cyan-900/45 hover:border-cyan-400/70',
  },
  {
    id: 'mmo_voice',
    title: 'Voix PNJ & Dialogue',
    compactLabel: 'Voix PNJ',
    icon: '🎙️',
    prompt: 'Fais-moi un résumé des voix PNJ du MMO Prime et de ton doublage Lia.',
    description: 'Tester le doublage vocal et les répliques de jeu.',
    colorClass: 'border-purple-500/35 bg-purple-950/35 text-purple-200 hover:bg-purple-900/45 hover:border-purple-400/70',
  },
  {
    id: 'chat',
    title: 'Conception & Code',
    compactLabel: 'Code',
    icon: '💡',
    prompt: 'Salut Lia, faisons le point sur le Studio et les prochaines priorités.',
    description: "Échanger sur l'architecture, un bug ou une idée.",
    colorClass: 'border-emerald-500/35 bg-emerald-950/35 text-emerald-200 hover:bg-emerald-900/45 hover:border-emerald-400/70',
  },
]

function toggleTts() {
  const next = !ttsOn.value
  setTtsEnabled(next)
  ttsOn.value = next
  if (!next) stopTts()
}

function executeStarter(starter) {
  queuePrompt(starter.prompt)
  window.dispatchEvent(new CustomEvent('compagnon:send-draft'))
}

onMounted(() => {
  ttsOn.value = isTtsEnabled()
  void fetchTtsHealth().then((h) => {
    ttsReady.value = Boolean(h?.ok)
  })
})
</script>

<template>
  <div class="h-full rounded-xl border border-white/8 bg-[#070e1d] p-3 flex flex-col items-center justify-center text-center shadow-xl relative overflow-y-auto scrollbar-custom transition-all duration-300">
    <!-- Glow discret -->
    <div class="absolute -top-8 -right-8 w-24 h-24 bg-teal-500/12 rounded-full blur-2xl pointer-events-none"></div>

    <!-- Avatar carré Compagnon avec pastille verte -->
    <div class="relative mb-2 shrink-0">
      <div
        class="rounded-xl bg-gradient-to-tr from-teal-500/20 via-cyan-500/15 to-emerald-500/10 border border-teal-400/35 flex items-center justify-center shadow-md overflow-hidden transition-all duration-300"
        :class="hasConversation ? 'h-11 w-11' : 'h-14 w-14'"
      >
        <img
          src="/assets/icons/256/orchestrateur_happy.png"
          alt="Compagnon"
          class="object-contain transition-all duration-300"
          :class="hasConversation ? 'w-9 h-9' : 'w-11 h-11'"
        />
      </div>
      <span class="absolute -bottom-0.5 -right-0.5 h-3.5 w-3.5 rounded-full bg-[#070e1d] border border-slate-900 flex items-center justify-center">
        <span class="h-2 w-2 rounded-full bg-emerald-400 animate-pulse"></span>
      </span>
    </div>

    <!-- Bonjour Stève -->
    <h3
      class="font-extrabold font-outfit text-white tracking-tight transition-all duration-300"
      :class="hasConversation ? 'text-sm mb-1.5' : 'text-base mb-2.5'"
    >
      Bonjour Stève
    </h3>

    <!-- Boutons VOIX & VISIO Live -->
    <div class="flex items-center justify-center gap-1.5 shrink-0 flex-wrap">
      <button
        type="button"
        class="px-3 py-1 rounded-full font-bold text-[10px] uppercase tracking-widest flex items-center justify-center gap-1.5 transition-all cursor-pointer shadow-md active:scale-95 shrink-0"
        :class="ttsOn
          ? 'bg-teal-400 text-slate-950 shadow-teal-400/35 font-black ring-1 ring-teal-200'
          : 'bg-teal-950/80 text-teal-300 border border-teal-500/40 hover:bg-teal-900/60'"
        :title="ttsOn ? (ttsReady ? 'Couper la voix (TTS LAN)' : 'Voix activée — Piper hors ligne') : 'Activer la voix (TTS LAN Piper)'"
        @click="toggleTts"
      >
        <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path
            v-if="ttsOn"
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
            d="M15.536 8.464a5 5 0 010 7.072M12 6v12m0 0l-4-4H5a1 1 0 01-1-1v-2a1 1 0 011-1h3l4-4zM18.364 5.636a9 9 0 010 12.728"
          />
          <path
            v-else
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
            d="M15.536 8.464a5 5 0 010 7.072M12 6v12m0 0l-4-4H5a1 1 0 01-1-1v-2a1 1 0 011-1h3l4-4z"
          />
        </svg>
        <span>{{ ttsOn ? 'Voix ON' : 'Voix' }}</span>
      </button>

      <button
        type="button"
        class="px-3 py-1 rounded-full font-bold text-[10px] uppercase tracking-widest flex items-center justify-center gap-1 transition-all cursor-pointer shadow-md active:scale-95 shrink-0 bg-cyan-950/85 text-cyan-200 border border-cyan-400/45 hover:bg-cyan-500 hover:text-slate-950 hover:border-cyan-300"
        title="Ouvrir l'appel Visio Lia temps réel (100 % local, barge-in + regard webcam)"
        @click="openVisioCall"
      >
        <span>📹</span>
        <span>Visio</span>
      </button>
    </div>

    <!-- LES 4 BOUTONS QUI SE RÉDUISENT SOUS VOIX DÈS LE DÉBUT D'UNE CONVERSATION -->
    <transition name="accordion">
      <div
        v-if="hasConversation"
        class="w-full mt-2.5 pt-2.5 border-t border-white/10 grid grid-cols-2 gap-1.5 text-left"
      >
        <button
          v-for="s in STARTERS"
          :key="s.id"
          type="button"
          class="px-2 py-1.5 rounded-lg border text-[10px] font-semibold flex items-center gap-1 transition-all cursor-pointer active:scale-95"
          :class="s.colorClass"
          :title="`${s.title} — ${s.description}`"
          @click="executeStarter(s)"
        >
          <span class="text-[11px] shrink-0 leading-none">{{ s.icon }}</span>
          <span class="truncate">{{ s.compactLabel }}</span>
        </button>
      </div>
    </transition>
  </div>
</template>

<style scoped>
.accordion-enter-active,
.accordion-leave-active {
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  max-height: 160px;
  opacity: 1;
  overflow: hidden;
}
.accordion-enter-from,
.accordion-leave-to {
  max-height: 0;
  opacity: 0;
  padding-top: 0;
  margin-top: 0;
  border-top-width: 0;
}
</style>
