<script setup>
import { ref, computed, onMounted } from 'vue'
import { useChat } from '../composables/useChat'
import { isTtsEnabled, setTtsEnabled, fetchTtsHealth, stopTts } from '@/lib/tts'

const { messages, queuePrompt } = useChat()

const ttsOn = ref(false)
const ttsReady = ref(false)

const hasConversation = computed(() => Boolean(messages.value && messages.value.length > 0))

const STARTERS = [
  {
    id: 'morning',
    title: 'Brief du matin',
    compactLabel: 'Brief du matin',
    icon: '☀️',
    prompt: 'Fais mon brief du matin : état du Studio, priorités et alertes.',
    description: 'Point sur la veille, priorités et métriques du Studio.',
    colorClass: 'border-amber-500/40 bg-amber-950/30 text-amber-200 hover:bg-amber-900/40 hover:border-amber-400',
  },
  {
    id: 'selfcheck',
    title: 'Audit Santé & Infra LAN',
    compactLabel: 'Audit Santé & Infra',
    icon: '🔍',
    prompt: 'Fais un diagnostic santé et infra LAN des services actifs.',
    description: 'Sondes des VM Proxmox, Hub .246 et services actifs.',
    colorClass: 'border-cyan-500/40 bg-cyan-950/30 text-cyan-200 hover:bg-cyan-900/40 hover:border-cyan-400',
  },
  {
    id: 'mmo_voice',
    title: 'Voix PNJ & Dialogue',
    compactLabel: 'Voix PNJ & Dialogue',
    icon: '🎙️',
    prompt: 'Fais-moi un résumé des voix PNJ du MMO Prime et de ton doublage Lia.',
    description: 'Tester le doublage vocal et les répliques de jeu.',
    colorClass: 'border-purple-500/40 bg-purple-950/30 text-purple-200 hover:bg-purple-900/40 hover:border-purple-400',
  },
  {
    id: 'chat',
    title: 'Conception & Code',
    compactLabel: 'Conception & Code',
    icon: '💡',
    prompt: 'Salut Lia, faisons le point sur le Studio et les prochaines priorités.',
    description: "Échanger sur l'architecture, un bug ou une idée.",
    colorClass: 'border-emerald-500/40 bg-emerald-950/30 text-emerald-200 hover:bg-emerald-900/40 hover:border-emerald-400',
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
  <div class="rounded-2xl border border-white/10 bg-slate-900/90 backdrop-blur-md p-4 flex flex-col items-center text-center shadow-xl relative overflow-hidden transition-all duration-300">
    <!-- Glow subtil -->
    <div class="absolute -top-8 -right-8 w-24 h-24 bg-teal-500/10 rounded-full blur-xl pointer-events-none"></div>

    <!-- Avatar / Logo Compagnon -->
    <div class="relative mb-2">
      <div class="h-14 w-14 rounded-2xl bg-gradient-to-tr from-teal-500/20 via-cyan-500/15 to-emerald-500/10 border border-teal-500/30 flex items-center justify-center shadow-md overflow-hidden">
        <img src="/assets/icons/256/orchestrateur_happy.png" alt="Compagnon" class="w-11 h-11 object-contain" />
      </div>
      <span class="absolute -bottom-1 -right-1 h-4 w-4 rounded-full bg-slate-950 border-2 border-slate-900 flex items-center justify-center">
        <span class="h-2 w-2 rounded-full bg-teal-400 animate-pulse"></span>
      </span>
    </div>

    <!-- Bonjour Stève -->
    <h3 class="text-base font-extrabold font-outfit text-white tracking-tight mb-2.5">
      Bonjour Stève
    </h3>

    <!-- Bouton VOIX Pill (Cyan éclatant comme sur la maquette) -->
    <button
      type="button"
      class="w-full max-w-[150px] py-1.5 px-3 rounded-full font-bold text-xs uppercase tracking-wider flex items-center justify-center gap-2 transition-all cursor-pointer shadow-lg active:scale-95"
      :class="ttsOn
        ? 'bg-teal-400 text-slate-950 shadow-teal-400/40 font-black ring-2 ring-teal-300'
        : 'bg-teal-500/20 text-teal-300 border border-teal-400/50 hover:bg-teal-500/30'"
      :title="ttsOn ? (ttsReady ? 'Couper la voix (TTS)' : 'Voix activée — Piper hors ligne') : 'Activer la voix (TTS)'"
      @click="toggleTts"
    >
      <span class="text-sm">🔊</span>
      <span>{{ ttsOn ? 'Voix Active' : 'Voix' }}</span>
    </button>

    <!-- LES 4 BOUTONS QUI SE RÉDUISENT SOUS VOIX DÈS LE DÉBUT D'UNE CONVERSATION -->
    <transition name="accordion">
      <div
        v-if="hasConversation"
        class="w-full mt-3.5 pt-3 border-t border-white/10 flex flex-col gap-1.5 text-left"
      >
        <div class="flex items-center justify-between text-[10px] uppercase font-bold tracking-wider text-slate-400 px-0.5 mb-0.5">
          <span>Actions rapides</span>
          <span class="text-teal-400 text-[9px] font-mono">Disponibles</span>
        </div>

        <div class="grid grid-cols-2 gap-1.5">
          <button
            v-for="s in STARTERS"
            :key="s.id"
            type="button"
            class="p-2 rounded-xl border text-[10px] font-semibold flex items-center gap-1.5 transition-all shadow-xs cursor-pointer hover:scale-[1.02] active:scale-95"
            :class="s.colorClass"
            :title="s.description"
            @click="executeStarter(s)"
          >
            <span class="text-xs shrink-0">{{ s.icon }}</span>
            <span class="truncate">{{ s.compactLabel }}</span>
          </button>
        </div>
      </div>
    </transition>
  </div>
</template>

<style scoped>
.accordion-enter-active,
.accordion-leave-active {
  transition: all 0.35s cubic-bezier(0.4, 0, 0.2, 1);
  max-height: 200px;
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
