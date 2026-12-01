<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { http } from '@/api/http'
import CompagnonCardVoice from './CompagnonCardVoice.vue'
import LyraConscience3D from './lyra/LyraConscience3D.vue'
import MiniTerminalWidget from './MiniTerminalWidget.vue'
import VrmStageWidget from './VrmStageWidget.vue'

const officeKey = ref(0)
const officeUrl = computed(() => {
  if (typeof window !== 'undefined' && window.location.hostname === '192.168.0.140') {
    return '/pilot/#/team/office?view=map'
  }
  return 'http://192.168.0.140:8080/#/team/office?view=map'
})

const lyraGauges = ref({
  chaleur: 75,
  energie: 72,
  patience: 80,
  confiance: 78,
})

function reloadOffice() {
  officeKey.value += 1
}

async function fetchLyraGauges() {
  try {
    const res = await http.get('/lyra/state')
    if (res.data?.gauges) {
      lyraGauges.value = { ...lyraGauges.value, ...res.data.gauges }
    }
  } catch {
    /* best-effort */
  }
}

let pollId = null
onMounted(() => {
  fetchLyraGauges()
  pollId = setInterval(fetchLyraGauges, 10000)
})
onUnmounted(() => {
  if (pollId) clearInterval(pollId)
})
</script>

<template>
  <!-- Cockpit Droit Bento (fidèle à la maquette) :
       Haut : [Bonjour Stève + VOIX + 4 boutons] | [Bureau 2D Phaser]
       Bas  : [Brain 3D + Mini Terminal]        | [Lia 3D Corps Entier] -->
  <aside
    class="hidden lg:flex w-[420px] xl:w-[530px] 2xl:w-[610px] h-full bg-[#131418] border-l border-white/6 p-2.5 flex-col gap-2.5 shrink-0 z-10 overflow-hidden"
    aria-label="Cockpit Compagnon"
  >
    <!-- RANGÉE SUPÉRIEURE (~34% hauteur) : Carte Voix (gauche) + Bureau 2D (droite) -->
    <div class="grid grid-cols-12 gap-2.5 h-[34%] min-h-[195px] shrink-0">
      <div class="col-span-5 min-w-0 h-full">
        <CompagnonCardVoice />
      </div>

      <div class="col-span-7 min-w-0 h-full rounded-xl border border-white/8 bg-[#0b1016] overflow-hidden relative group shadow-lg flex flex-col">
        <!-- Overlay discret au survol (reload / plein écran) -->
        <div class="absolute top-1.5 right-1.5 z-10 flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity bg-slate-950/80 backdrop-blur-sm px-1.5 py-0.5 rounded-md border border-white/10 text-[10px]">
          <button
            type="button"
            class="text-slate-300 hover:text-white cursor-pointer px-0.5"
            title="Recharger le Bureau 2D"
            @click="reloadOffice"
          >🔄</button>
          <a
            :href="officeUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="text-slate-300 hover:text-teal-300 px-0.5"
            title="Ouvrir Bureau 2D en plein écran"
          >↗</a>
        </div>

        <iframe
          :key="officeKey"
          :src="officeUrl"
          title="Bureau Virtuel 2D Phaser"
          class="w-full h-full border-0 bg-[#0d131a]"
        />
      </div>
    </div>

    <!-- RANGÉE INFÉRIEURE (~66% hauteur) : [Brain 3D / Terminal] à gauche | [Lia 3D Corps Entier] à droite -->
    <div class="grid grid-cols-12 gap-2.5 flex-1 min-h-0">
      <!-- Colonne gauche du bas : Brain 3D (haut) + Terminal (bas) -->
      <div class="col-span-6 flex flex-col gap-2.5 min-h-0 h-full">
        <div class="flex-1 min-h-0">
          <LyraConscience3D :gauges="lyraGauges" :compact="true" />
        </div>
        <div class="h-[46%] min-h-[135px] shrink-0">
          <MiniTerminalWidget />
        </div>
      </div>

      <!-- Colonne droite du bas : Lia 3D Corps Entier -->
      <div class="col-span-6 min-h-0 h-full">
        <VrmStageWidget />
      </div>
    </div>
  </aside>
</template>
