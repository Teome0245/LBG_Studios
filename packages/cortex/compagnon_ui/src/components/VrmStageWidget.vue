<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import { http } from '@/api/http'
import { useChat } from '@/composables/useChat'

const hostRef = ref(null)
const controlsOpen = ref(false)
const activeBadge = ref('lia') // 'lia' | 'cline' | 'hub'
const isUpdating = ref(false)
const activeAccessories = ref(new Set())
const selectedModel = ref(localStorage.getItem('compagnon_vrm_model') || 'Lia_Compagnon_v2.vrm')
const activeWardrobePreset = ref(localStorage.getItem('compagnon_wardrobe_preset') || 'techwear_cyber')
const activeMood = ref('serene')
const vrmFraming = ref('full')

const availableModels = [
  { id: 'Lia_Compagnon_v2.vrm', label: 'Lia · Compagnon v2' },
  { id: 'Compagnon.vrm', label: 'Compagnon (Lia)' },
  { id: 'Lia_NeonEcho.vrm', label: 'Lia · Neon Echo' },
  { id: 'Anna.vrm', label: 'Anna' },
  { id: 'Aurora.vrm', label: 'Aurora' },
  { id: 'LadyKoi.vrm', label: 'LadyKoi' },
]

const wardrobePresets = [
  { id: 'android_raw', label: 'Androïde brut', icon: '⚡', acc: [] },
  { id: 'techwear_cyber', label: 'Techwear Cyber', icon: '🕶️', acc: ['visor', 'collar', 'shoulder_rig', 'utility_belt'] },
  { id: 'studio_engineer', label: 'Ingénieure', icon: '🎧', acc: ['headset', 'shoulder_rig', 'holo_wrist', 'utility_belt'] },
  { id: 'stealth_night', label: 'Stealth', icon: '🌑', acc: ['visor', 'collar', 'holo_wrist'] },
]

const accessoryButtons = [
  { id: 'visor', label: '🕶️ Visière' },
  { id: 'collar', label: '🛡️ Col' },
  { id: 'shoulder_rig', label: '🦾 Harnais' },
  { id: 'holo_wrist', label: '⌚ Poignet' },
  { id: 'utility_belt', label: '🧰 Ceinture' },
  { id: 'headset', label: '🎧 Casque' },
  { id: 'datapad', label: '📱 Pad' },
]

const moodButtons = [
  { id: 'serene', label: 'Sereine' },
  { id: 'curious', label: 'Curieuse' },
  { id: 'coding', label: 'Code' },
  { id: 'proud', label: 'Fière' },
  { id: 'alert', label: 'Alerte' },
]

const quickPoses = [
  { id: 'wave', label: '👋 Saluer', ms: 2500 },
  { id: 'think', label: '🤔 Réfléchir', ms: 4000 },
  { id: 'approve', label: '👍 Approuver', ms: 3500 },
  { id: 'crossArms', label: '🦾 Confiante', ms: 5000 },
  { id: 'cyberGroove', label: '⚡ Groove', ms: 12000 },
  { id: 'walk', label: '🚶 Marche', ms: 6000 },
  { id: 'spin', label: '💫 Pirouette', ms: 6000 },
  { id: 'idle', label: '🧘 Repos', ms: 0 },
]

// Pack Mixamo & clips perso (.vrma) chargé dynamiquement depuis /vrm/animations/mixamo_pack.json
const packCategories = ref([
  {
    id: 'attitudes',
    label: 'Attitudes',
    icon: '✨',
    clips: [
      { id: 'idle_female', label: 'Repos naturel', file: 'Female_Locomotion_Pack_idle.vrma', ms: 0 },
      { id: 'idle_stretch', label: 'Étirement', file: 'idle_stretch.vrma', ms: 8000 },
      { id: 'wave_right', label: 'Saluer', file: 'wave_right.vrma', ms: 5000 },
      { id: 'bashful', label: 'Timide / Sourire', file: 'Bashful.vrma', ms: 8000 },
    ],
  },
  {
    id: 'poses',
    label: 'Catwalk & Poses',
    icon: '💃',
    clips: [
      { id: 'catwalk', label: 'Catwalk', file: 'Catwalk Walking.vrma', ms: 12000 },
      { id: 'standing_pose', label: 'Pose debout 1', file: 'Female Standing Pose.vrma', ms: 8000 },
    ],
  },
  {
    id: 'danses',
    label: 'Danses Mixamo',
    icon: '🎵',
    clips: [
      { id: 'jazz1', label: 'Jazz Dance 1', file: 'Jazz Dancing.vrma', ms: 14000 },
      { id: 'bellydance', label: 'Bellydance', file: 'Bellydancing.vrma', ms: 14000 },
      { id: 'samba1', label: 'Samba 1', file: 'Samba Dancing1.vrma', ms: 14000 },
      { id: 'hiphop', label: 'Hip Hop', file: 'Hip Hop Dancing.vrma', ms: 14000 },
    ],
  },
  { id: 'perso', label: 'Clips Vidéo (Perso)', icon: '🎬', clips: [] },
])
const activePackCategory = ref('danses')
const currentClipLabel = ref('')
const autoShowEnabled = ref(false)
let autoShowTimer = null
let autoShowIndex = 0

const activeCategoryClips = computed(() => {
  const found = packCategories.value.find((c) => c.id === activePackCategory.value)
  return found ? found.clips : []
})

async function loadMixamoPack() {
  try {
    const resp = await fetch(`/vrm/animations/mixamo_pack.json?v=${Date.now()}`)
    if (!resp.ok) return
    const data = await resp.json()
    if (Array.isArray(data?.categories) && data.categories.length > 0) {
      packCategories.value = data.categories
    }
  } catch (_) {
    /* fallback par défaut conservé */
  }
}

function playPackClip(clip) {
  if (!clip?.file) return
  currentClipLabel.value = clip.label || clip.file
  triggerPose(clip.file, clip.ms ?? 12000)
}

function stopAutoShow() {
  autoShowEnabled.value = false
  if (autoShowTimer) {
    clearInterval(autoShowTimer)
    autoShowTimer = null
  }
}

function stepAutoShow() {
  let pool = activeCategoryClips.value
  if (!pool.length) {
    pool = packCategories.value.flatMap((c) => c.clips || [])
  }
  if (!pool.length) return
  const clip = pool[autoShowIndex % pool.length]
  autoShowIndex += 1
  playPackClip(clip)
}

function toggleAutoShow() {
  if (autoShowEnabled.value) {
    stopAutoShow()
    currentClipLabel.value = ''
    triggerPose('Female_Locomotion_Pack_idle.vrma', 0)
    return
  }
  autoShowEnabled.value = true
  stepAutoShow()
  autoShowTimer = setInterval(stepAutoShow, 13000)
}

const { messages, queuePrompt } = useChat()

let vrmInst = null
let pollTimer = null

const badges = [
  { id: 'lia', label: 'Lia', dot: 'bg-teal-400', title: 'Compagnon Lia (Orchestrateur)' },
  { id: 'cline', label: 'Cline', dot: 'bg-sky-400', title: 'Codeur local Cline (.110 30B)' },
  { id: 'hub', label: 'Hub', dot: 'bg-purple-400', title: 'Hub Godot MMO (.246:8787)' },
]

function selectBadge(id) {
  activeBadge.value = id
  if (id === 'lia') {
    setMoodState('happy')
    triggerPose('wave', 2200)
  } else if (id === 'cline') {
    setMoodState('coding')
    triggerPose('focus', 3500)
    queuePrompt('@cline ')
  } else if (id === 'hub') {
    setMoodState('proud')
    triggerPose('approve', 2500)
    queuePrompt('État du Hub Godot .246:8787 et des PNJ actifs ?')
  }
}

function ensureVrmAssets() {
  return new Promise((resolve) => {
    if (window.__createVrmPet) {
      resolve()
      return
    }
    if (document.querySelector('script[data-vrm-pet="1"]')) {
      const check = setInterval(() => {
        if (window.__createVrmPet) {
          clearInterval(check)
          resolve()
        }
      }, 60)
      setTimeout(() => {
        clearInterval(check)
        resolve()
      }, 6000)
      return
    }
    const script = document.createElement('script')
    script.src = '/vrm/vrm_pet.bundle.js?v=20261221-lia-v2'
    script.dataset.vrmPet = '1'
    script.onload = () => resolve()
    script.onerror = () => resolve()
    document.body.appendChild(script)
  })
}

async function initVrm() {
  await ensureVrmAssets()
  await nextTick()
  if (!hostRef.value || !window.__createVrmPet) return
  if (vrmInst?.destroy) {
    try {
      vrmInst.destroy()
    } catch (_) {}
    vrmInst = null
  }
  hostRef.value.innerHTML = ''
  try {
    vrmInst = window.__createVrmPet(hostRef.value, {
      modelUrl: '/vrm/' + selectedModel.value,
      framing: vrmFraming.value,
    })
    window.__lyraPanelFace = vrmInst
    window.__vrmPetInstance = vrmInst
    setTimeout(() => {
      if (vrmInst?.ready && vrmInst?.applyWardrobePreset) {
        vrmInst.applyWardrobePreset(activeWardrobePreset.value)
        const preset = wardrobePresets.find((p) => p.id === activeWardrobePreset.value)
        if (preset) activeAccessories.value = new Set(preset.acc)
      } else {
        setTimeout(() => {
          if (vrmInst?.applyWardrobePreset) {
            vrmInst.applyWardrobePreset(activeWardrobePreset.value)
            const preset = wardrobePresets.find((p) => p.id === activeWardrobePreset.value)
            if (preset) activeAccessories.value = new Set(preset.acc)
          }
        }, 1200)
      }
    }, 800)
  } catch (e) {
    console.warn('[VrmStageWidget] VRM init error', e)
  }
}

function toggleFraming(f) {
  vrmFraming.value = f
  if (vrmInst?.setFraming) {
    vrmInst.setFraming(f)
  }
}

function onModelChange() {
  try {
    localStorage.setItem('compagnon_vrm_model', selectedModel.value)
  } catch (_) {}
  initVrm()
}

function applyPreset(presetId) {
  const found = wardrobePresets.find((p) => p.id === presetId)
  if (!found) return
  activeWardrobePreset.value = presetId
  activeAccessories.value = new Set(found.acc)
  try {
    localStorage.setItem('compagnon_wardrobe_preset', presetId)
  } catch (_) {}
  try {
    if (vrmInst?.applyWardrobePreset) {
      vrmInst.applyWardrobePreset(presetId)
    }
    if (window.compagnonDesktop?.toggleAccessory) {
      window.compagnonDesktop.toggleAccessory(`preset:${presetId}`)
    } else {
      fetch('http://127.0.0.1:8765/avatar/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cmd: 'apply_wardrobe_preset', preset: presetId }),
      }).catch(() => {})
    }
  } catch (_) {}
}

function setMoodState(mood) {
  activeMood.value = mood
  try {
    if (vrmInst?.setMood) vrmInst.setMood(mood)
    fetch('http://127.0.0.1:8765/avatar/command', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cmd: 'set_mood', mood }),
    }).catch(() => {})
  } catch (_) {}
}

function triggerAccessory(type) {
  const willEquip = !activeAccessories.value.has(type)
  if (willEquip) activeAccessories.value.add(type)
  else activeAccessories.value.delete(type)
  try {
    if (vrmInst?.equipAccessory) vrmInst.equipAccessory(type, willEquip)
    else if (vrmInst?.toggleAccessory) vrmInst.toggleAccessory(type)
    if (window.compagnonDesktop?.toggleAccessory) {
      window.compagnonDesktop.toggleAccessory(type)
    } else {
      fetch('http://127.0.0.1:8765/avatar/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cmd: 'toggle_accessory', type, equip: willEquip }),
      }).catch(() => {})
    }
  } catch (_) {}
}

function triggerPose(pose, holdMs) {
  if (vrmInst?.setPose) {
    vrmInst.setPose(pose, holdMs)
  }
  try {
    if (window.compagnonDesktop?.setPose) {
      window.compagnonDesktop.setPose(pose, holdMs)
    } else {
      fetch('http://127.0.0.1:8765/avatar/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cmd: 'set_pose', pose, holdMs }),
      }).catch(() => {})
    }
  } catch (_) {}
}

async function triggerUpdate() {
  isUpdating.value = true
  try {
    if (window.compagnonDesktop?.checkUpdates) {
      window.compagnonDesktop.checkUpdates()
    } else {
      await fetch('http://127.0.0.1:8765/avatar/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cmd: 'check_update' }),
      }).catch(() => {})
    }
  } catch (_) {
  } finally {
    setTimeout(() => {
      isUpdating.value = false
    }, 2000)
  }
}

watch(
  () => (messages.value ? messages.value.length : 0),
  (newLen, oldLen) => {
    if (newLen > oldLen && newLen > 0) {
      const last = messages.value[newLen - 1]
      const text = String(last?.content || '').toLowerCase()
      if (last?.role === 'user' && (text.includes('danse') || text.includes('groove') || text.includes('chante'))) {
        setMoodState('happy')
        triggerPose('cyberGroove', 20000)
      } else if (last?.role === 'user') {
        setMoodState('thinking')
      } else if (last?.role === 'assistant') {
        if (text.includes('bonjour') || text.includes('salut')) {
          setMoodState('happy')
          triggerPose('wave', 2600)
        } else if (text.includes('parfait') || text.includes('validé') || text.includes('prêt')) {
          setMoodState('proud')
          triggerPose('approve', 2800)
        } else {
          setMoodState('serene')
        }
      }
    }
  }
)

async function syncMood() {
  try {
    const res = await http.get('/lyra/state')
    const g = res.data?.gauges || {}
    if (vrmInst?.setMood) {
      const e = Number(g.energie ?? 70)
      const c = Number(g.chaleur ?? 75)
      if (e > 75 && c > 70) vrmInst.setMood('happy')
      else if (e < 35) vrmInst.setMood('tired')
      else vrmInst.setMood('neutral')
    }
  } catch {
    /* ignore */
  }
}

onMounted(async () => {
  await Promise.all([initVrm(), loadMixamoPack()])
  await syncMood()
  pollTimer = setInterval(syncMood, 8000)
})

onBeforeUnmount(() => {
  stopAutoShow()
  if (pollTimer) clearInterval(pollTimer)
  if (vrmInst?.destroy) {
    try {
      vrmInst.destroy()
    } catch (_) {}
    vrmInst = null
  }
  window.__lyraPanelFace = null
  window.__vrmPetInstance = null
})
</script>

<template>
  <div class="relative h-full w-full flex flex-col items-center justify-end overflow-hidden select-none group/stage rounded-xl bg-gradient-to-b from-transparent via-[#13151b]/40 to-[#0e1015]/80">
    <!-- Pilule flottante supérieure : • Lia · • Cline · • Hub (exactement comme la maquette) -->
    <div class="absolute top-2 left-1/2 -translate-x-1/2 z-20 flex items-center gap-1 px-2 py-1 rounded-full bg-[#1a1d26]/90 border border-white/10 shadow-lg backdrop-blur-md">
      <button
        v-for="b in badges"
        :key="b.id"
        type="button"
        class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium transition-all cursor-pointer"
        :class="activeBadge === b.id ? 'bg-white/12 text-white' : 'text-slate-400 hover:text-slate-200'"
        :title="b.title"
        @click="selectBadge(b.id)"
      >
        <span class="h-1.5 w-1.5 rounded-full" :class="b.dot"></span>
        <span>{{ b.label }}</span>
      </button>

      <!-- Bouton Show Auto-Clips Mixamo -->
      <button
        type="button"
        class="ml-0.5 px-1.5 py-0.5 rounded-full text-[10px] font-medium transition-colors cursor-pointer"
        :class="autoShowEnabled ? 'bg-pink-500/25 text-pink-200 border border-pink-400/40' : 'text-slate-400 hover:text-pink-300 hover:bg-white/10'"
        :title="autoShowEnabled ? 'Arrêter le Show Mixamo' : 'Lancer le Show Auto-Clips Mixamo sur Lia'"
        @click="toggleAutoShow"
      >
        {{ autoShowEnabled ? '⏹ Show' : '🎬 Show' }}
      </button>

      <!-- Engrenage discret pour les contrôles VRM complets -->
      <button
        type="button"
        class="ml-0.5 p-1 rounded-full text-slate-400 hover:text-teal-300 hover:bg-white/10 transition-colors cursor-pointer"
        title="Contrôles Lia 3D (Poses, Accessoires, Modèle, MAJ)"
        @click="controlsOpen = !controlsOpen"
      >
        <svg xmlns="http://www.w3.org/2000/svg" class="h-3 w-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
        </svg>
      </button>
    </div>

    <!-- Halo cyan subtil au sol derrière Lia -->
    <div class="absolute bottom-6 left-1/2 -translate-x-1/2 w-36 h-36 rounded-full bg-cyan-400/10 blur-3xl pointer-events-none"></div>

    <!-- Scène WebGL VRM Corps Entier (sans cadre, fond transparent) -->
    <div
      ref="hostRef"
      id="lyra-face-host"
      class="vrm-stage-host w-full h-full pt-8"
      aria-label="Avatar 3D VRM Lia"
    />

    <!-- Tiroir flottant de contrôles VRM (uniquement si ouvert via ⚙) -->
    <div
      v-if="controlsOpen"
      class="absolute inset-x-2 top-11 bottom-2 z-30 rounded-xl border border-white/12 bg-[#12141a]/95 backdrop-blur-xl p-3 overflow-y-auto scrollbar-custom text-xs space-y-3 shadow-2xl"
    >
      <div class="flex items-center justify-between border-b border-white/8 pb-1.5">
        <span class="font-bold text-teal-300 text-[11px] uppercase tracking-wider">Contrôles Lia 3D</span>
        <button type="button" class="text-slate-400 hover:text-white px-1 cursor-pointer" @click="controlsOpen = false">✕</button>
      </div>

      <div class="flex items-center justify-between gap-2">
        <span class="text-[10px] text-slate-400">Cadrage</span>
        <div class="flex gap-1">
          <button
            type="button"
            class="px-2 py-0.5 rounded text-[10px] border cursor-pointer"
            :class="vrmFraming === 'full' ? 'bg-teal-500/25 border-teal-400/50 text-teal-200' : 'bg-white/5 border-white/10 text-slate-400'"
            @click="toggleFraming('full')"
          >Corps</button>
          <button
            type="button"
            class="px-2 py-0.5 rounded text-[10px] border cursor-pointer"
            :class="vrmFraming === 'bust' ? 'bg-teal-500/25 border-teal-400/50 text-teal-200' : 'bg-white/5 border-white/10 text-slate-400'"
            @click="toggleFraming('bust')"
          >Buste</button>
        </div>
      </div>

      <div class="flex items-center justify-between gap-2">
        <span class="text-[10px] text-slate-400">Modèle</span>
        <select
          v-model="selectedModel"
          class="bg-[#1b1e27] border border-white/10 rounded px-2 py-0.5 text-[10px] text-slate-200 cursor-pointer"
          @change="onModelChange"
        >
          <option v-for="m in availableModels" :key="m.id" :value="m.id">{{ m.label }}</option>
        </select>
      </div>

      <div>
        <div class="text-[10px] text-slate-400 mb-1.5">Garde-robe Lia (Presets)</div>
        <div class="grid grid-cols-2 gap-1">
          <button
            v-for="pr in wardrobePresets"
            :key="pr.id"
            type="button"
            class="py-1 px-1.5 rounded border text-[10px] text-left cursor-pointer transition-colors"
            :class="activeWardrobePreset === pr.id ? 'border-cyan-400 bg-cyan-900/60 text-cyan-100' : 'border-white/10 bg-white/5 text-slate-300 hover:border-cyan-400/40'"
            @click="applyPreset(pr.id)"
          >{{ pr.icon }} {{ pr.label }}</button>
        </div>
      </div>

      <div>
        <div class="text-[10px] text-slate-400 mb-1.5">Humeur / État</div>
        <div class="flex flex-wrap gap-1">
          <button
            v-for="m in moodButtons"
            :key="m.id"
            type="button"
            class="px-2 py-0.5 rounded border text-[10px] cursor-pointer transition-colors"
            :class="activeMood === m.id ? 'border-teal-400 bg-teal-500/25 text-teal-200' : 'border-white/10 bg-white/5 text-slate-300'"
            @click="setMoodState(m.id)"
          >{{ m.label }}</button>
        </div>
      </div>

      <div>
        <div class="text-[10px] text-slate-400 mb-1.5">Accessoires GLB</div>
        <div class="grid grid-cols-3 gap-1">
          <button
            v-for="acc in accessoryButtons"
            :key="acc.id"
            type="button"
            class="py-1 rounded border text-[10px] cursor-pointer"
            :class="activeAccessories.has(acc.id) ? 'border-cyan-400 bg-cyan-900/60 text-cyan-200' : 'border-white/10 bg-white/5 text-slate-300'"
            @click="triggerAccessory(acc.id)"
          >{{ acc.label }}</button>
        </div>
      </div>

      <div>
        <div class="flex items-center justify-between mb-1.5">
          <span class="text-[10px] text-slate-400">Pack Mixamo & Clips (.vrma)</span>
          <button
            type="button"
            class="px-1.5 py-0.5 rounded text-[9px] border cursor-pointer transition-colors"
            :class="autoShowEnabled ? 'bg-pink-500/25 border-pink-400/50 text-pink-200' : 'bg-white/5 border-white/10 text-slate-300 hover:text-pink-200'"
            @click="toggleAutoShow"
          >
            {{ autoShowEnabled ? '⏹ Stop Show' : '▶ Auto-Show' }}
          </button>
        </div>

        <div class="flex flex-wrap gap-1 mb-1.5">
          <button
            v-for="cat in packCategories"
            :key="cat.id"
            type="button"
            class="px-1.5 py-0.5 rounded text-[9px] border cursor-pointer transition-colors"
            :class="activePackCategory === cat.id ? 'bg-teal-500/25 border-teal-400/50 text-teal-200' : 'bg-white/5 border-white/10 text-slate-400 hover:text-slate-200'"
            @click="activePackCategory = cat.id"
          >
            {{ cat.icon }} {{ cat.label }} ({{ cat.clips.length }})
          </button>
        </div>

        <div v-if="activeCategoryClips.length" class="grid grid-cols-2 gap-1 max-h-36 overflow-y-auto pr-0.5">
          <button
            v-for="clip in activeCategoryClips"
            :key="clip.id"
            type="button"
            class="py-1 px-1.5 rounded border text-[10px] text-left cursor-pointer transition-colors truncate"
            :class="currentClipLabel === clip.label ? 'border-pink-400/60 bg-pink-500/20 text-pink-100' : 'border-white/10 bg-white/5 hover:bg-teal-500/15 hover:border-teal-400/40 text-slate-200'"
            :title="clip.file"
            @click="playPackClip(clip)"
          >
            {{ clip.label }}
          </button>
        </div>
        <div v-else class="text-[10px] text-slate-500 italic py-1">
          Aucun clip perso encore converti — utilise `video_to_vrma.py` ou demande à Gladys.
        </div>
      </div>

      <div>
        <div class="text-[10px] text-slate-400 mb-1.5">Poses rapides</div>
        <div class="grid grid-cols-2 gap-1">
          <button
            v-for="p in quickPoses"
            :key="p.id"
            type="button"
            class="py-1 px-1.5 rounded border border-white/10 bg-white/5 hover:bg-teal-500/15 hover:border-teal-400/40 text-[10px] text-slate-200 text-left cursor-pointer transition-colors"
            @click="triggerPose(p.id, p.ms)"
          >
            {{ p.label }}
          </button>
        </div>
      </div>

      <div class="pt-1 border-t border-white/8 flex justify-end">
        <button
          type="button"
          class="px-2.5 py-1 rounded bg-cyan-950/70 hover:bg-cyan-900/80 border border-cyan-500/40 text-cyan-300 text-[10px] cursor-pointer"
          @click="triggerUpdate"
        >
          {{ isUpdating ? '🔄 Sync…' : '🔄 MAJ Desktop' }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.vrm-stage-host {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
}
:deep(.vrm-stage-host canvas) {
  width: 100% !important;
  height: 100% !important;
  display: block;
}
</style>
