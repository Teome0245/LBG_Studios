<script setup>
import { computed } from 'vue'
import { useChat } from '../composables/useChat'

const props = defineProps({
  variant: {
    type: String,
    default: 'hero', // 'hero' | 'compact'
  },
  autoSend: {
    type: Boolean,
    default: true,
  },
})

const emit = defineEmits(['triggered'])

const { queuePrompt } = useChat()

const STARTERS = [
  {
    id: 'morning',
    title: 'Brief du matin',
    compactLabel: 'Brief',
    icon: '☀️',
    prompt: 'Fais mon brief du matin : état du Studio, priorités et alertes.',
    description: 'Point sur la veille, priorités et métriques du Studio.',
    colorBorder: 'border-teal-500/30 hover:border-teal-400/60',
    colorHoverText: 'group-hover:text-teal-300',
    colorPill: 'border-teal-500/30 bg-teal-500/10 text-teal-300 hover:bg-teal-500/20 hover:border-teal-400/60',
  },
  {
    id: 'selfcheck',
    title: 'Audit Santé & Infra LAN',
    compactLabel: 'Audit LAN',
    icon: '🔍',
    prompt: 'Fais un diagnostic santé et infra LAN des services actifs.',
    description: 'Sondes des VM Proxmox, Hub .246 et services actifs.',
    colorBorder: 'border-cyan-500/30 hover:border-cyan-400/60',
    colorHoverText: 'group-hover:text-cyan-300',
    colorPill: 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300 hover:bg-cyan-500/20 hover:border-cyan-400/60',
  },
  {
    id: 'mmo_voice',
    title: 'Voix PNJ & Dialogue',
    compactLabel: 'Voix PNJ',
    icon: '🎙️',
    prompt: 'Fais-moi un résumé des voix PNJ du MMO Prime et de ton doublage Lia.',
    description: 'Tester le doublage vocal et les répliques de jeu.',
    colorBorder: 'border-purple-500/30 hover:border-purple-400/60',
    colorHoverText: 'group-hover:text-purple-300',
    colorPill: 'border-purple-500/30 bg-purple-500/10 text-purple-300 hover:bg-purple-500/20 hover:border-purple-400/60',
  },
  {
    id: 'chat',
    title: 'Conception & Code',
    compactLabel: 'Code',
    icon: '💡',
    prompt: 'Salut Lia, faisons le point sur le Studio et les prochaines priorités.',
    description: "Échanger sur l'architecture, un bug ou une idée.",
    colorBorder: 'border-amber-500/30 hover:border-amber-400/60',
    colorHoverText: 'group-hover:text-amber-300',
    colorPill: 'border-amber-500/30 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20 hover:border-amber-400/60',
  },
]

function executeStarter(starter) {
  queuePrompt(starter.prompt)
  if (props.autoSend) {
    window.dispatchEvent(new CustomEvent('compagnon:send-draft'))
  }
  emit('triggered', starter)
}
</script>

<template>
  <!-- 1. Mode HERO : Grosses cartes 2x2 dans un écrin sombre façon maquette -->
  <div
    v-if="variant === 'hero'"
    class="w-full max-w-xl mx-auto mb-5 p-3.5 rounded-2xl bg-[#070e1d]/95 border border-white/8 shadow-2xl text-left"
  >
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <button
        v-for="s in STARTERS"
        :key="s.id"
        type="button"
        class="group p-3.5 rounded-xl border border-white/10 bg-[#0d1629]/90 hover:bg-[#121f38] transition-all text-left flex flex-col justify-between shadow-sm cursor-pointer"
        :class="s.colorBorder"
        @click="executeStarter(s)"
      >
        <div class="flex items-center gap-2 mb-1.5">
          <span class="text-base leading-none">{{ s.icon }}</span>
          <span class="text-xs font-semibold text-white transition-colors" :class="s.colorHoverText">
            {{ s.title }}
          </span>
        </div>
        <p class="text-[11px] text-slate-400 leading-snug">{{ s.description }}</p>
      </button>
    </div>
  </div>

  <!-- 2. Mode COMPACT : 4 mini-pills / badges pour se nicher sous le bouton "Voix" -->
  <div
    v-else-if="variant === 'compact'"
    class="flex flex-wrap items-center gap-1.5 transition-all duration-300"
  >
    <button
      v-for="s in STARTERS"
      :key="s.id"
      type="button"
      class="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg border text-[10px] font-medium tracking-wide transition-all shadow-xs cursor-pointer active:scale-95"
      :class="s.colorPill"
      :title="`${s.title} : ${s.description}`"
      @click="executeStarter(s)"
    >
      <span class="text-[11px] leading-none">{{ s.icon }}</span>
      <span class="truncate">{{ s.compactLabel }}</span>
    </button>
  </div>
</template>
