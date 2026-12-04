<script setup>
import { computed } from 'vue'
import LeftSidebarIde from '../components/LeftSidebarIde.vue'
import CenterTabBar from '../components/CenterTabBar.vue'
import ChatFlow from '../components/ChatFlow.vue'
import ChatInput from '../components/ChatInput.vue'
import CompagnonBentoCockpit from '../components/CompagnonBentoCockpit.vue'
import InfraColumn from '../components/InfraColumn.vue'
import AgentsLivePanel from '../components/AgentsLivePanel.vue'
import CharacterDialsPanel from '../components/CharacterDialsPanel.vue'
import VisioCallOverlay from '../components/VisioCallOverlay.vue'
import { useLayout } from '../composables/useLayout'
import { useChat } from '../composables/useChat'

const {
  histCollapsed,
  cockpitOpen,
  infraCollapsed,
  agentsLiveCollapsed,
  characterPanelOpen,
  closeCharacterPanel,
  visioCallOpen,
  closeVisioCall,
} = useLayout()

const { messages } = useChat()
const hasConversation = computed(() => Boolean(messages.value && messages.value.length > 0))
</script>

<template>
  <!-- Layout 3 colonnes IDE Compagnon : Sidebar gauche | Centre Chat/Cards | Cockpit Bento Droit + Status Bar -->
  <div class="flex flex-col h-full w-full overflow-hidden bg-[#121316] text-slate-200">
    <div class="flex-1 flex min-h-0 w-full overflow-hidden">
      <!-- 1. Colonne Gauche : Compagnon DEV + New Agent / Search + Historique + Mini Topologie + Profil -->
      <LeftSidebarIde v-if="!histCollapsed" />

      <!-- 2. Colonne Centrale : TabBar + CPU/RAM + Prompt Box (Haut à l'accueil, Bas en conversation) + 4 Cartes / Fil -->
      <div class="flex-1 flex flex-col relative min-w-0 bg-[#16171b]">
        <CenterTabBar />

        <main class="flex-1 overflow-hidden flex flex-col relative min-h-0">
          <!-- Même instance persistante (flex order) pour ne jamais démonter ChatInput/ChatFlow au 1er message -->
          <ChatFlow :class="hasConversation ? 'order-1' : 'order-2'" />
          <ChatInput
            :position-mode="hasConversation ? 'bottom' : 'top'"
            :class="hasConversation ? 'order-2' : 'order-1'"
          />
        </main>
      </div>

      <!-- Tiroirs secondaires optionnels (ouverts depuis le menu ⋯) -->
      <aside
        v-if="!agentsLiveCollapsed"
        class="hidden lg:flex w-64 glass-panel border-l border-white/6 flex-col h-full z-10 shrink-0"
        aria-label="Agents live"
      >
        <AgentsLivePanel />
      </aside>

      <aside
        v-if="!infraCollapsed"
        class="hidden lg:flex w-64 glass-panel border-l border-white/6 flex-col h-full z-10 shrink-0"
      >
        <InfraColumn />
      </aside>

      <!-- 3. Cockpit Droit Bento : Bonjour Stève/Voix + Bureau 2D | Brain 3D + Terminal | Lia 3D Corps Entier -->
      <CompagnonBentoCockpit v-if="cockpitOpen" />

      <CharacterDialsPanel
        :open="characterPanelOpen"
        @close="closeCharacterPanel"
      />

      <VisioCallOverlay
        v-if="visioCallOpen"
        @close="closeVisioCall"
      />
    </div>

    <!-- Barre de statut fine style IDE tout en bas -->
    <footer class="h-6 bg-[#0d0e11] border-t border-white/6 px-3 flex items-center justify-between text-[10px] text-slate-500 font-mono shrink-0 select-none z-20">
      <div class="flex items-center gap-3 min-w-0">
        <span class="inline-flex items-center gap-1.5 text-teal-400/90">
          <span class="h-1.5 w-1.5 rounded-full bg-teal-400"></span>
          <span>LAN: 192.168.0.100</span>
        </span>
        <span class="text-slate-400">LBG_Studios</span>
        <span class="hidden sm:inline text-slate-600">main</span>
      </div>
      <div class="flex items-center gap-3">
        <span class="hidden md:inline text-slate-500">Hub .246:8787</span>
        <span class="hidden sm:inline text-slate-500">Cline .110</span>
        <span class="text-slate-400">Compagnon IDE</span>
      </div>
    </footer>
  </div>
</template>

<style>
#app {
  height: 100vh;
  width: 100vw;
}
</style>
