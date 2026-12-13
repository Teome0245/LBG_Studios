<template>
  <div class="h-full min-h-0 flex flex-col bg-[#101216] text-slate-200">
    <header class="shrink-0 flex items-center justify-between px-5 py-3 border-b border-white/8 bg-[#141519]">
      <div>
        <p class="text-[10px] uppercase tracking-[0.2em] text-teal-300/80">Studio · supervision</p>
        <h1 class="text-lg font-semibold text-slate-100">QG multi-agents</h1>
      </div>
      <RouterLink
        to="/"
        class="rounded-lg border border-white/10 px-3 py-1.5 text-xs text-slate-300 hover:bg-white/8 hover:text-white"
      >
        Retour au Compagnon
      </RouterLink>
    </header>
    <main class="flex-1 min-h-0">
      <AgentsLivePanel />
    </main>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted } from 'vue'
import AgentsLivePanel from '../components/AgentsLivePanel.vue'
import { useLayout } from '../composables/useLayout'

const { agentsLiveCollapsed } = useLayout()

onMounted(() => {
  agentsLiveCollapsed.value = false
})

onUnmounted(() => {
  agentsLiveCollapsed.value = true
})
</script>
