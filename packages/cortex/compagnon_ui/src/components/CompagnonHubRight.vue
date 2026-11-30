<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useChat } from '../composables/useChat'
import { isTtsEnabled, setTtsEnabled, fetchTtsHealth, stopTts } from '@/lib/tts'
import LyraPanel from './LyraPanel.vue'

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
    colorBorder: 'border-amber-500/30 hover:border-amber-400/60 bg-amber-500/10 text-amber-200',
  },
  {
    id: 'selfcheck',
    title: 'Audit Santé & Infra LAN',
    compactLabel: 'Audit Santé & Infra',
    icon: '🔍',
    prompt: 'Fais un diagnostic santé et infra LAN des services actifs.',
    description: 'Sondes des VM Proxmox, Hub .246 et services actifs.',
    colorBorder: 'border-cyan-500/30 hover:border-cyan-400/60 bg-cyan-500/10 text-cyan-200',
  },
  {
    id: 'mmo_voice',
    title: 'Voix PNJ & Dialogue',
    compactLabel: 'Voix PNJ & Dialogue',
    icon: '🎙️',
    prompt: 'Fais-moi un résumé des voix PNJ du MMO Prime et de ton doublage Lia.',
    description: 'Tester le doublage vocal et les répliques de jeu.',
    colorBorder: 'border-purple-500/30 hover:border-purple-400/60 bg-purple-500/10 text-purple-200',
  },
  {
    id: 'chat',
    title: 'Conception & Code',
    compactLabel: 'Conception & Code',
    icon: '💡',
    prompt: 'Salut Lia, faisons le point sur le Studio et les prochaines priorités.',
    description: "Échanger sur l'architecture, un bug ou une idée.",
    colorBorder: 'border-emerald-500/30 hover:border-emerald-400/60 bg-emerald-500/10 text-emerald-200',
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
  <aside class="w-80 xl:w-96 h-full flex flex-col gap-3 p-3 overflow-y-auto scrollbar-custom bg-slate-950/90 border-l border-white/5 select-none shrink-0 z-10">

    <!-- 1. CARTE COMPAGNON : Bonjour Stève + Bouton VOIX + 4 BOUTONS RÉDUITS DES LE DÉBUT DU DIALOGUE -->
    <div class="rounded-2xl border border-white/10 bg-slate-900/80 backdrop-blur-md p-4 flex flex-col items-center text-center shadow-2xl relative overflow-hidden">
      <!-- Glow d'ambiance -->
      <div class="absolute -top-10 -right-10 w-28 h-28 bg-teal-500/15 rounded-full blur-2xl pointer-events-none"></div>

      <!-- Avatar / Logo -->
      <div class="relative mb-2">
        <div class="h-16 w-16 rounded-2xl bg-gradient-to-tr from-teal-500/20 via-cyan-500/15 to-emerald-500/10 border border-teal-500/30 flex items-center justify-center shadow-lg overflow-hidden">
          <img src="/assets/icons/256/orchestrateur_happy.png" alt="Lia Compagnon" class="w-12 h-12 object-contain" />
        </div>
        <span class="absolute -bottom-1 -right-1 h-4 w-4 rounded-full bg-slate-950 border-2 border-slate-900 flex items-center justify-center">
          <span class="h-2 w-2 rounded-full bg-teal-400 animate-pulse"></span>
        </span>
      </div>

      <h3 class="text-base font-extrabold font-outfit text-white tracking-tight mb-2.5">
        Bonjour Stève
      </h3>

      <!-- Bouton VOIX Pill (Cyan / Teal éclatant comme sur la maquette) -->
      <button
        type="button"
        class="w-full max-w-[160px] py-1.5 px-3 rounded-full font-bold text-xs uppercase tracking-wider flex items-center justify-center gap-2 transition-all cursor-pointer shadow-lg active:scale-95"
        :class="ttsOn
          ? 'bg-teal-400 text-slate-950 shadow-teal-400/40 font-black ring-2 ring-teal-300'
          : 'bg-teal-500/20 text-teal-300 border border-teal-400/50 hover:bg-teal-500/30'"
        :title="ttsOn ? 'Couper la voix (TTS)' : 'Activer la voix (TTS)'"
        @click="toggleTts"
      >
        <span class="text-sm">🔊</span>
        <span>Voix</span>
      </button>

      <!-- LES 4 BOUTONS QUI SE RÉDUISENT SOUS VOIX APRÈS LE DÉBUT D'UNE CONVERSATION -->
      <transition name="fade-slide">
        <div
          v-if="hasConversation"
          class="w-full mt-3.5 pt-3 border-t border-white/10 flex flex-col gap-1.5 text-left"
        >
          <div class="flex items-center justify-between text-[10px] uppercase font-bold tracking-wider text-slate-400 px-0.5 mb-0.5">
            <span>Actions rapides</span>
            <span class="text-teal-400 text-[9px] font-mono">Prêt</span>
          </div>

          <div class="grid grid-cols-2 gap-1.5">
            <button
              v-for="s in STARTERS"
              :key="s.id"
              type="button"
              class="p-2 rounded-xl border text-[10px] font-semibold flex items-center gap-1.5 transition-all shadow-xs cursor-pointer hover:scale-[1.02] active:scale-95"
              :class="s.colorBorder"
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

    <!-- 2. WIDGET TOPOLOGIE RÉSEAU / INFRA -->
    <div class="rounded-2xl border border-white/10 bg-slate-900/60 p-3 shadow-lg flex flex-col gap-2">
      <div class="flex items-center justify-between text-[11px] font-bold text-slate-300">
        <span class="flex items-center gap-1.5 text-cyan-400">
          <span>🕸️</span>
          <span>Topologie & LAN</span>
        </span>
        <a
          href="http://192.168.0.100:8093/pilot/#/topology"
          target="_blank"
          rel="noopener noreferrer"
          class="text-[10px] text-slate-500 hover:text-cyan-300 transition-colors"
          title="Ouvrir plein écran"
        >
          ↗
        </a>
      </div>

      <div class="h-32 w-full rounded-xl bg-slate-950/80 border border-white/5 overflow-hidden relative flex items-center justify-center">
        <!-- Aperçu schéma réseau style cluster -->
        <div class="w-full h-full p-2 flex flex-col justify-between text-[9px] font-mono text-slate-400">
          <div class="flex justify-between items-center">
            <span class="px-1.5 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/30 text-emerald-300">.140 Orch</span>
            <span class="px-1.5 py-0.5 rounded bg-teal-950/60 border border-teal-500/30 text-teal-300">.100 Compagnon</span>
          </div>
          <div class="flex justify-center items-center my-auto">
            <span class="px-2 py-0.5 rounded-full bg-cyan-950/80 border border-cyan-400/40 text-cyan-200 shadow-xs">
              ⚡ LAN 192.168.0.0/24
            </span>
          </div>
          <div class="flex justify-between items-center">
            <span class="px-1.5 py-0.5 rounded bg-amber-950/60 border border-amber-500/30 text-amber-300">.110 Ollama 30B</span>
            <span class="px-1.5 py-0.5 rounded bg-purple-950/60 border border-purple-500/30 text-purple-300">.246 Godot Hub</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 3. WIDGET CONSTELLATION / BRAIN 3D -->
    <div class="rounded-2xl border border-white/10 bg-slate-900/60 p-3 shadow-lg flex flex-col gap-2">
      <div class="flex items-center justify-between text-[11px] font-bold text-slate-300">
        <span class="flex items-center gap-1.5 text-purple-400">
          <span>🧠</span>
          <span>Constellation Synaptique</span>
        </span>
        <span class="text-[9px] text-slate-500 font-mono">3D Sphere</span>
      </div>
      <div class="h-28 w-full rounded-xl bg-slate-950/80 border border-white/5 flex items-center justify-center relative overflow-hidden">
        <!-- Visualisation constellation avec point central -->
        <div class="absolute inset-0 flex items-center justify-center opacity-60">
          <div class="w-20 h-20 rounded-full border border-teal-500/30 animate-spin" style="animation-duration: 20s;"></div>
          <div class="w-12 h-12 rounded-full border border-purple-500/40 animate-ping absolute opacity-30" style="animation-duration: 4s;"></div>
          <div class="w-3 h-3 rounded-full bg-cyan-400 shadow-[0_0_12px_rgba(45,212,191,0.8)] absolute"></div>
        </div>
        <span class="text-[10px] text-slate-400 z-10 font-mono">Conscience Active</span>
      </div>
    </div>

    <!-- 4. WIDGET TERMINAL MINI -->
    <div class="rounded-2xl border border-white/10 bg-black/90 p-3 font-mono text-xs shadow-xl">
      <div class="flex items-center justify-between pb-1.5 mb-1.5 border-b border-white/10 text-[10px] text-slate-500">
        <span class="flex items-center gap-1.5 text-slate-400">
          <span class="h-2 w-2 rounded-full bg-emerald-400"></span>
          <span>Terminal</span>
        </span>
        <span class="text-[9px]">bash</span>
      </div>
      <div class="text-[11px] leading-relaxed text-emerald-400 flex items-center gap-1">
        <span class="text-slate-500">lbg_studios</span>
        <span class="text-teal-300">main</span>
        <span class="text-slate-400">&gt;</span>
        <span class="h-3.5 w-1.5 bg-emerald-400 animate-pulse inline-block"></span>
      </div>
    </div>

    <!-- 5. AVATAR 3D VRM LIA (Intégration épurée sans l'accordéon encombrant) -->
    <div class="rounded-2xl border border-white/10 bg-slate-900/40 p-2 shadow-lg flex flex-col items-center">
      <div class="w-full flex items-center justify-between px-2 py-1 text-[11px] text-slate-400 font-semibold border-b border-white/5 mb-1">
        <span>Avatar 3D VRM</span>
        <span class="text-[10px] text-teal-400 font-mono">Lia</span>
      </div>
      <LyraPanel />
    </div>

  </aside>
</template>

<style scoped>
.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: all 0.3s ease;
}
.fade-slide-enter-from,
.fade-slide-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}
</style>
