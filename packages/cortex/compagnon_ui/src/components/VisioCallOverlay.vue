<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { apiUrl } from '@/api/http'
import { readAskStream } from '@/lib/askStream'
import { stopTts } from '@/lib/tts'
import {
  shouldAttachVisionFrame,
  createMicVadMonitor,
  createSentenceTtsQueue,
} from '@/lib/visioAudio'
import { createVisioCameraController } from '@/lib/visioCamera'

const props = defineProps({
  standalone: { type: Boolean, default: false },
})

const emit = defineEmits(['close'])

// --- État Visio ---
const callState = ref('ready') // 'ready' | 'listening' | 'thinking' | 'speaking' | 'interrupted'
const micOn = ref(false)
const camOn = ref(false)
const visionMode = ref('auto') // 'auto' | 'always' | 'off'
const faceTracked = ref(false)
const micLevel = ref(0)
const userInterimText = ref('')
const lastUserText = ref('')
const assistantLiveText = ref('')
const quickInput = ref('')
const bannerNotice = ref('')
const showTranscript = ref(false)
const transcript = ref([]) // [{ role: 'user'|'assistant', content: string, hasImage?: boolean }]

// Télémétrie latence
const metrics = ref({
  model: '',
  turbo: false,
  firstTokenMs: null,
  firstAudioMs: null,
  totalMs: null,
  hasImage: false,
  bargeInCount: 0,
})

// VRM
const vrmHostRef = ref(null)
const webcamVideoRef = ref(null)
const selectedModel = ref(localStorage.getItem('compagnon_vrm_model') || 'Lia_Compagnon_v2.vrm')
const vrmFraming = ref('bust')
const availableModels = [
  { id: 'Lia_Compagnon_v2.vrm', label: 'Lia · Compagnon v2' },
  { id: 'Compagnon.vrm', label: 'Compagnon (Lia)' },
  { id: 'Lia_NeonEcho.vrm', label: 'Lia · Neon Echo' },
  { id: 'Anna.vrm', label: 'Anna' },
  { id: 'Aurora.vrm', label: 'Aurora' },
  { id: 'LadyKoi.vrm', label: 'LadyKoi' },
]

// Instances runtime
let vrmInst = null
let prevGlobalPet = null
let micMonitor = null
let cameraCtrl = null
let ttsQueue = null
let recognition = null
let activeAbortController = null
let sttRestartTimer = null
let sendDebounceTimer = null
let pendingFinalTranscript = ''
let disposed = false

const stateMeta = computed(() => {
  switch (callState.value) {
    case 'listening':
      return {
        label: 'Lia t’écoute',
        dot: 'bg-cyan-400 animate-pulse',
        ring: 'from-cyan-500/25 via-teal-500/10 to-transparent',
        badge: 'border-cyan-400/40 bg-cyan-950/60 text-cyan-200',
      }
    case 'thinking':
      return {
        label: 'Réflexion…',
        dot: 'bg-amber-400 animate-pulse',
        ring: 'from-amber-500/20 via-teal-500/10 to-transparent',
        badge: 'border-amber-400/40 bg-amber-950/60 text-amber-200',
      }
    case 'speaking':
      return {
        label: 'Lia parle',
        dot: 'bg-teal-400 animate-ping',
        ring: 'from-teal-400/30 via-emerald-500/10 to-transparent',
        badge: 'border-teal-400/50 bg-teal-950/60 text-teal-200',
      }
    case 'interrupted':
      return {
        label: 'Interruption — je t’écoute',
        dot: 'bg-fuchsia-400 animate-pulse',
        ring: 'from-fuchsia-500/25 via-cyan-500/10 to-transparent',
        badge: 'border-fuchsia-400/40 bg-fuchsia-950/60 text-fuchsia-200',
      }
    default:
      return {
        label: 'En ligne · Visio locale',
        dot: 'bg-emerald-400',
        ring: 'from-teal-500/15 via-slate-800/10 to-transparent',
        badge: 'border-white/15 bg-slate-900/70 text-slate-200',
      }
  }
})

const visionModeLabel = computed(() => {
  if (visionMode.value === 'always') return 'Vision : Toujours'
  if (visionMode.value === 'off') return 'Vision : Off'
  return 'Vision : Auto'
})

// --- VRM Stage ---
function ensureVrmAssets() {
  return new Promise((resolve) => {
    if (window.__createVrmPet) {
      resolve()
      return
    }
    const existing = document.querySelector('script[data-vrm-pet="1"]')
    if (existing) {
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
  if (disposed || !vrmHostRef.value || !window.__createVrmPet) return
  if (vrmInst?.destroy) {
    try {
      vrmInst.destroy()
    } catch {
      /* ignore */
    }
    vrmInst = null
  }
  vrmHostRef.value.innerHTML = ''
  try {
    vrmInst = window.__createVrmPet(vrmHostRef.value, {
      modelUrl: '/vrm/' + selectedModel.value,
      framing: vrmFraming.value,
    })
    window.__vrmPetInstance = vrmInst
    // Salutation discrète à l'entrée en Visio
    setTimeout(() => {
      if (!disposed && vrmInst?.setPose) {
        vrmInst.setMood?.('happy')
        vrmInst.setPose('wave', 1800)
      }
    }, 450)
  } catch (e) {
    console.warn('[VisioCallOverlay] VRM init error', e)
  }
}

function onModelChange() {
  try {
    localStorage.setItem('compagnon_vrm_model', selectedModel.value)
  } catch {
    /* ignore */
  }
  void initVrm()
}

function toggleFraming() {
  vrmFraming.value = vrmFraming.value === 'bust' ? 'full' : 'bust'
  vrmInst?.setFraming?.(vrmFraming.value)
}

// --- TTS Queue ---
function setupTtsQueue() {
  ttsQueue = createSentenceTtsQueue({
    getVrmPet: () => vrmInst,
    fetchAudioBlob: async (text, signal) => {
      const res = await fetch(apiUrl('/tts'), {
        method: 'POST',
        headers: {
          Accept: 'audio/mpeg, audio/wav, application/json',
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ text }),
        signal,
      })
      if (!res.ok) return null
      return res.blob()
    },
    onSpeakingChange: (speaking) => {
      if (disposed) return
      if (speaking) {
        callState.value = 'speaking'
        vrmInst?.setVisioListening?.(false, 0)
        vrmInst?.setMood?.('happy')
      } else if (callState.value === 'speaking') {
        callState.value = micOn.value ? 'listening' : 'ready'
        vrmInst?.setMood?.('serene')
      }
    },
    onFirstAudio: (elapsedMs) => {
      metrics.value.firstAudioMs = elapsedMs
    },
  })
}

// --- Barge-In (interruption instantanée) ---
function handleBargeIn(source = 'voice') {
  const wasBusy = Boolean(activeAbortController) || Boolean(ttsQueue?.isPlaying())
  if (!wasBusy) return

  metrics.value.bargeInCount += 1
  if (activeAbortController) {
    try {
      activeAbortController.abort()
    } catch {
      /* ignore */
    }
    activeAbortController = null
  }
  ttsQueue?.cancel()
  stopTts()
  vrmInst?.triggerVisioBargeIn?.()
  callState.value = 'interrupted'
  if (source === 'manual') {
    setTimeout(() => {
      if (!disposed && callState.value === 'interrupted') {
        callState.value = micOn.value ? 'listening' : 'ready'
      }
    }, 900)
  }
}

// --- Envoi d'un tour Visio vers POST /visio/stream ---
async function sendVisioTurn(rawText, { forceVision = false } = {}) {
  const prompt = String(rawText || '').trim()
  if (!prompt || disposed) return

  // Annule un tour précédent encore actif
  if (activeAbortController) {
    try {
      activeAbortController.abort()
    } catch {
      /* ignore */
    }
  }
  ttsQueue?.cancel()

  lastUserText.value = prompt
  userInterimText.value = ''
  assistantLiveText.value = ''
  callState.value = 'thinking'
  vrmInst?.setVisioListening?.(false, 0)
  vrmInst?.setMood?.('curious')
  vrmInst?.triggerVisioNod?.(0.65, 320)

  // Capture webcam optionnelle
  let imageB64 = null
  const wantsVision = forceVision || (camOn.value && shouldAttachVisionFrame(prompt, visionMode.value))
  if (wantsVision && cameraCtrl?.isActive()) {
    imageB64 = cameraCtrl.captureSnapshotBase64({ maxWidth: 512, quality: 0.72 })
  }

  const historySnapshot = transcript.value.slice(-10).map((m) => ({
    role: m.role,
    content: m.content,
  }))
  transcript.value.push({ role: 'user', content: prompt, hasImage: Boolean(imageB64) })

  const ctrl = new AbortController()
  activeAbortController = ctrl
  ttsQueue?.beginTurn()
  metrics.value.firstTokenMs = null
  metrics.value.firstAudioMs = null
  metrics.value.totalMs = null
  metrics.value.hasImage = Boolean(imageB64)

  let accumulated = ''

  try {
    const resp = await fetch(apiUrl('/visio/stream'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({
        prompt,
        history: historySnapshot,
        image_b64: imageB64 || undefined,
      }),
      signal: ctrl.signal,
    })

    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}`)
    }

    await readAskStream(resp, {
      onEvent: (event, data) => {
        if (disposed || ctrl.signal.aborted) return
        if (event === 'start' && data) {
          metrics.value.model = data.model || ''
          metrics.value.turbo = Boolean(data.turbo)
          metrics.value.firstTokenMs = data.first_token_ms ?? null
          metrics.value.hasImage = Boolean(data.has_image)
        } else if (event === 'delta' && data?.content) {
          accumulated += data.content
          assistantLiveText.value = accumulated
        } else if (event === 'sentence' && data?.text) {
          ttsQueue?.enqueue(data.text)
        } else if (event === 'done' && data) {
          metrics.value.totalMs = data.total_ms ?? null
          if (!accumulated && data.content) {
            accumulated = data.content
            assistantLiveText.value = accumulated
          }
        } else if (event === 'error' && data?.error) {
          bannerNotice.value = `Flux Visio indisponible : ${data.error}`
        }
      },
    })

    if (!ctrl.signal.aborted && accumulated.trim()) {
      transcript.value.push({ role: 'assistant', content: accumulated.trim() })
      if (transcript.value.length > 30) {
        transcript.value = transcript.value.slice(-30)
      }
    }
  } catch (err) {
    if (err?.name !== 'AbortError') {
      bannerNotice.value = `Erreur Visio : ${String(err?.message || err).slice(0, 140)}`
      if (!ttsQueue?.isPlaying()) {
        callState.value = micOn.value ? 'listening' : 'ready'
      }
    }
  } finally {
    if (activeAbortController === ctrl) {
      activeAbortController = null
    }
    if (!disposed && !ttsQueue?.isPlaying() && callState.value === 'thinking') {
      callState.value = micOn.value ? 'listening' : 'ready'
    }
  }
}

// --- Reconnaissance vocale continue (mains-libres) ---
function flushPendingTranscript() {
  if (sendDebounceTimer) {
    clearTimeout(sendDebounceTimer)
    sendDebounceTimer = null
  }
  const text = pendingFinalTranscript.trim()
  pendingFinalTranscript = ''
  if (text.length >= 2) {
    void sendVisioTurn(text)
  }
}

function startContinuousStt() {
  const SpeechRec = typeof window !== 'undefined' ? window.SpeechRecognition || window.webkitSpeechRecognition : null
  if (!SpeechRec) {
    bannerNotice.value =
      'SpeechRecognition absent sur ce navigateur — utilise Chrome/Edge ou le champ texte ci-dessous.'
    return
  }
  stopContinuousStt()
  const rec = new SpeechRec()
  rec.lang = 'fr-FR'
  rec.continuous = true
  rec.interimResults = true
  rec.maxAlternatives = 1

  rec.onresult = (event) => {
    if (disposed || !micOn.value) return
    let interim = ''
    let finalChunk = ''
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const r = event.results[i]
      const txt = String(r[0]?.transcript || '')
      if (r.isFinal) finalChunk += `${txt} `
      else interim += txt
    }

    // Si Lia est en train de parler et que le navigateur capte de vrais mots, déclenche le barge-in
    const hasWords = (interim + finalChunk).trim().length >= 3
    if (hasWords && (ttsQueue?.isPlaying() || activeAbortController)) {
      handleBargeIn('stt')
    }

    if (interim.trim()) {
      userInterimText.value = `${pendingFinalTranscript} ${interim}`.trim()
      callState.value = 'listening'
    }

    if (finalChunk.trim()) {
      pendingFinalTranscript = `${pendingFinalTranscript} ${finalChunk}`.trim()
      userInterimText.value = pendingFinalTranscript
      if (sendDebounceTimer) clearTimeout(sendDebounceTimer)
      // Délai court (520 ms) pour regrouper deux morceaux de phrase sans couper l'utilisateur
      sendDebounceTimer = setTimeout(flushPendingTranscript, 520)
    }
  }

  rec.onerror = (ev) => {
    const code = ev?.error || ''
    if (code === 'not-allowed' || code === 'service-not-allowed') {
      bannerNotice.value =
        'Accès micro bloqué par le navigateur. En LAN HTTP, autorise cette origine dans chrome://flags/#unsafely-treat-insecure-origin-as-secure ou utilise le champ texte.'
      micOn.value = false
      stopMicPipeline()
    }
  }

  rec.onend = () => {
    if (disposed || !micOn.value) return
    if (sttRestartTimer) clearTimeout(sttRestartTimer)
    sttRestartTimer = setTimeout(() => {
      if (!disposed && micOn.value) {
        try {
          rec.start()
        } catch {
          /* ignore */
        }
      }
    }, 220)
  }

  recognition = rec
  try {
    rec.start()
  } catch {
    /* ignore */
  }
}

function stopContinuousStt() {
  if (sttRestartTimer) {
    clearTimeout(sttRestartTimer)
    sttRestartTimer = null
  }
  if (sendDebounceTimer) {
    clearTimeout(sendDebounceTimer)
    sendDebounceTimer = null
  }
  pendingFinalTranscript = ''
  if (recognition) {
    try {
      recognition.onend = null
      recognition.abort()
    } catch {
      /* ignore */
    }
    recognition = null
  }
}

async function startMicPipeline() {
  bannerNotice.value = ''
  if (!micMonitor) {
    micMonitor = createMicVadMonitor({
      isAssistantSpeaking: () => Boolean(ttsQueue?.isPlaying() || activeAbortController),
      onFrame: (st) => {
        if (disposed) return
        micLevel.value = st.level
        if (st.speaking && !ttsQueue?.isPlaying()) {
          vrmInst?.setVisioListening?.(true, st.level)
        }
      },
      onSpeechStart: () => {
        if (disposed) return
        if (!ttsQueue?.isPlaying() && !activeAbortController) {
          callState.value = 'listening'
          vrmInst?.setVisioListening?.(true, micLevel.value)
        }
      },
      onBargeIn: () => {
        if (disposed) return
        handleBargeIn('vad')
      },
      onSpeechEnd: () => {
        if (disposed) return
        vrmInst?.setVisioListening?.(false, 0)
        if (pendingFinalTranscript.trim()) {
          flushPendingTranscript()
        }
      },
    })
  }
  const res = await micMonitor.start()
  if (!res.ok) {
    bannerNotice.value =
      res.hint ||
      'Micro indisponible (origine HTTP non sécurisée). Tu peux utiliser le champ texte rapide ci-dessous.'
    micOn.value = false
    return
  }
  micOn.value = true
  callState.value = 'listening'
  startContinuousStt()
}

function stopMicPipeline() {
  micOn.value = false
  micLevel.value = 0
  stopContinuousStt()
  micMonitor?.stop()
  vrmInst?.setVisioListening?.(false, 0)
  if (callState.value === 'listening') {
    callState.value = 'ready'
  }
}

async function toggleMic() {
  if (micOn.value) {
    stopMicPipeline()
  } else {
    await startMicPipeline()
  }
}

// --- Caméra & Suivi Regard ---
async function toggleCamera() {
  if (camOn.value) {
    cameraCtrl?.stop()
    camOn.value = false
    faceTracked.value = false
    vrmInst?.setVisioGaze?.(0, 0, false)
    return
  }
  bannerNotice.value = ''
  if (!cameraCtrl) {
    cameraCtrl = createVisioCameraController({
      onGaze: ({ nx, ny, found }) => {
        if (disposed) return
        faceTracked.value = found
        vrmInst?.setVisioGaze?.(nx, ny, true)
      },
    })
  }
  await nextTick()
  const res = await cameraCtrl.start(webcamVideoRef.value)
  if (!res.ok) {
    bannerNotice.value = res.hint || 'Caméra indisponible ou permission refusée.'
    camOn.value = false
    return
  }
  camOn.value = true
}

function cycleVisionMode() {
  const order = ['auto', 'always', 'off']
  const idx = order.indexOf(visionMode.value)
  visionMode.value = order[(idx + 1) % order.length]
}

async function showCameraNow() {
  if (!camOn.value) {
    await toggleCamera()
    await new Promise((r) => setTimeout(r, 350))
  }
  if (!camOn.value) return
  void sendVisioTurn('Regarde ce que je te montre devant la caméra et dis-moi ce que tu vois !', {
    forceVision: true,
  })
}

function submitQuickInput() {
  const txt = quickInput.value.trim()
  if (!txt) return
  quickInput.value = ''
  void sendVisioTurn(txt)
}

function hangUp() {
  cleanupAll()
  emit('close')
}

function onKeydown(e) {
  if (e.key === 'Escape' && !props.standalone) {
    hangUp()
  }
}

function cleanupAll() {
  if (disposed) return
  disposed = true
  stopMicPipeline()
  cameraCtrl?.stop()
  if (activeAbortController) {
    try {
      activeAbortController.abort()
    } catch {
      /* ignore */
    }
    activeAbortController = null
  }
  ttsQueue?.cancel()
  stopTts()
  if (vrmInst?.destroy) {
    try {
      vrmInst.setVisioGaze?.(0, 0, false)
      vrmInst.setVisioListening?.(false, 0)
      vrmInst.destroy()
    } catch {
      /* ignore */
    }
    vrmInst = null
  }
  if (prevGlobalPet) {
    window.__vrmPetInstance = prevGlobalPet
  }
}

onMounted(async () => {
  prevGlobalPet = typeof window !== 'undefined' ? window.__vrmPetInstance : null
  stopTts()
  setupTtsQueue()
  window.addEventListener('keydown', onKeydown)
  // Préchargement VRAM silencieux (.10 Turbo) dès l'ouverture de l'appel
  void fetch(apiUrl('/visio/warmup'), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).catch(() => {})
  await initVrm()
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  cleanupAll()
})
</script>

<template>
  <div
    class="bg-[#060913]/96 backdrop-blur-xl text-slate-100 flex flex-col select-none overflow-hidden"
    :class="standalone ? 'h-screen w-screen' : 'fixed inset-0 z-50'"
    role="dialog"
    aria-label="Appel Visio Lia"
  >
    <!-- En-tête discret -->
    <header class="h-12 px-4 border-b border-white/8 bg-[#090e1c]/90 flex items-center justify-between gap-3 shrink-0 z-20">
      <div class="flex items-center gap-2.5 min-w-0">
        <span
          class="inline-flex items-center gap-2 px-2.5 py-1 rounded-full border text-xs font-semibold tracking-wide"
          :class="stateMeta.badge"
        >
          <span class="h-2 w-2 rounded-full" :class="stateMeta.dot"></span>
          <span>{{ stateMeta.label }}</span>
        </span>

        <span class="hidden sm:inline text-[11px] text-slate-400 font-mono">
          Palier 1 · 100 % Local
        </span>
      </div>

      <!-- Métriques temps réel + sélecteur modèle/cadrage -->
      <div class="flex items-center gap-2 shrink-0">
        <div
          v-if="metrics.model || metrics.firstTokenMs !== null"
          class="hidden md:flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-900/80 border border-white/10 text-[10px] font-mono text-slate-300"
        >
          <span :class="metrics.turbo ? 'text-amber-300 font-bold' : 'text-emerald-300'">
            {{ metrics.turbo ? '⚡ Turbo .10' : '🟢 Local .111' }}
          </span>
          <span v-if="metrics.firstTokenMs !== null" class="text-slate-400">
            1er tok: <strong class="text-slate-100">{{ metrics.firstTokenMs }}ms</strong>
          </span>
          <span v-if="metrics.firstAudioMs !== null" class="text-slate-400">
            voix: <strong class="text-teal-300">{{ metrics.firstAudioMs }}ms</strong>
          </span>
          <span v-if="metrics.hasImage" class="text-cyan-300 font-bold">👁️ Img</span>
        </div>

        <select
          v-model="selectedModel"
          class="bg-slate-900/90 border border-white/15 rounded-lg px-2 py-1 text-[11px] text-slate-200 focus:outline-none focus:border-teal-400/60"
          title="Modèle VRM Lia"
          @change="onModelChange"
        >
          <option v-for="m in availableModels" :key="m.id" :value="m.id">{{ m.label }}</option>
        </select>

        <button
          type="button"
          class="px-2.5 py-1 rounded-lg border border-white/12 bg-slate-900/80 hover:bg-slate-800 text-[11px] text-slate-200 cursor-pointer"
          title="Basculer Portrait / Corps entier"
          @click="toggleFraming"
        >
          {{ vrmFraming === 'bust' ? '👤 Portrait' : '🧍 Corps' }}
        </button>

        <button
          type="button"
          class="px-2.5 py-1 rounded-lg border text-[11px] cursor-pointer"
          :class="showTranscript ? 'border-teal-400/50 bg-teal-950/60 text-teal-200' : 'border-white/12 bg-slate-900/80 text-slate-300 hover:text-white'"
          title="Afficher / masquer la transcription"
          @click="showTranscript = !showTranscript"
        >
          💬 Fil ({{ transcript.length }})
        </button>

        <button
          v-if="!standalone"
          type="button"
          class="h-7 w-7 rounded-lg border border-white/12 bg-slate-900/80 hover:bg-rose-950/80 hover:border-rose-400/50 text-slate-300 hover:text-rose-200 flex items-center justify-center cursor-pointer"
          title="Fermer la Visio (Échap)"
          @click="hangUp"
        >
          ✕
        </button>
      </div>
    </header>

    <!-- Bandeau d'alerte discret (permissions micro/cam ou erreur réseau) -->
    <div
      v-if="bannerNotice"
      class="px-4 py-1.5 bg-amber-950/80 border-b border-amber-500/35 text-amber-200 text-xs flex items-center justify-between gap-3 shrink-0 z-20"
    >
      <span>⚠️ {{ bannerNotice }}</span>
      <button
        type="button"
        class="text-amber-300 hover:text-white text-xs cursor-pointer"
        @click="bannerNotice = ''"
      >
        ✕
      </button>
    </div>

    <!-- Scène centrale Face-à-Face -->
    <div class="flex-1 relative flex min-h-0 overflow-hidden">
      <!-- Halo ambiant réactif -->
      <div
        class="absolute inset-0 bg-radial pointer-events-none transition-all duration-500"
        :class="`bg-gradient-to-t ${stateMeta.ring}`"
      ></div>

      <!-- Canvas 3D Lia -->
      <div class="flex-1 relative flex items-center justify-center min-w-0">
        <div ref="vrmHostRef" class="w-full h-full"></div>

        <!-- Sous-titres live en bas de la scène -->
        <div class="absolute bottom-4 left-1/2 -translate-x-1/2 w-[min(92%,720px)] flex flex-col items-center gap-2 pointer-events-none z-10">
          <!-- Parole utilisateur en cours -->
          <div
            v-if="userInterimText || (callState === 'listening' && lastUserText)"
            class="px-3.5 py-1.5 rounded-full bg-slate-950/75 border border-cyan-400/30 backdrop-blur-md text-xs text-cyan-200 italic max-w-full truncate shadow-lg"
          >
            🎙️ {{ userInterimText || lastUserText }}
          </div>

          <!-- Réponse Lia en streaming -->
          <div
            v-if="assistantLiveText"
            class="px-5 py-3 rounded-2xl bg-[#091122]/82 border border-teal-400/25 backdrop-blur-md text-sm sm:text-base text-slate-100 leading-relaxed text-center shadow-2xl max-h-36 overflow-y-auto pointer-events-auto"
          >
            {{ assistantLiveText }}
          </div>
          <div
            v-else-if="callState === 'ready' && transcript.length === 0"
            class="px-4 py-2 rounded-full bg-slate-950/65 border border-white/10 text-xs text-slate-300 backdrop-blur-md"
          >
            Active le <strong>Micro Mains-Libres</strong> (ou écris en bas) pour démarrer l’appel avec Lia.
          </div>
        </div>

        <!-- Miniature Webcam PiP en bas à droite -->
        <div
          v-show="camOn"
          class="absolute bottom-4 right-4 w-44 h-32 rounded-xl overflow-hidden bg-slate-950 border-2 shadow-2xl group z-20 transition-colors"
          :class="faceTracked ? 'border-emerald-400/80 shadow-emerald-500/20' : 'border-white/15'"
        >
          <video
            ref="webcamVideoRef"
            autoplay
            playsinline
            muted
            class="w-full h-full object-cover -scale-x-100"
          ></video>
          <div class="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-slate-950/75 text-[9px] font-mono flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full" :class="faceTracked ? 'bg-emerald-400' : 'bg-slate-400'"></span>
            <span>{{ faceTracked ? 'Regard suivi' : 'Caméra ON' }}</span>
          </div>
          <button
            type="button"
            class="absolute bottom-1.5 right-1.5 px-2 py-0.5 rounded-md bg-teal-500/90 hover:bg-teal-400 text-slate-950 text-[10px] font-bold opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer"
            @click="showCameraNow"
          >
            📸 Montrer
          </button>
        </div>
      </div>

      <!-- Tiroir transcription optionnel -->
      <aside
        v-if="showTranscript"
        class="w-80 border-l border-white/10 bg-[#090e1c]/92 flex flex-col shrink-0 z-20"
      >
        <div class="px-3 py-2 border-b border-white/8 text-xs font-semibold text-slate-300 flex items-center justify-between">
          <span>Transcription de l’appel</span>
          <button
            type="button"
            class="text-[10px] text-slate-400 hover:text-white cursor-pointer"
            @click="transcript = []"
          >
            Effacer
          </button>
        </div>
        <div class="flex-1 overflow-y-auto p-3 space-y-2.5 text-xs select-text">
          <div
            v-for="(item, idx) in transcript"
            :key="idx"
            class="p-2.5 rounded-xl border"
            :class="item.role === 'user'
              ? 'bg-cyan-950/40 border-cyan-500/25 text-cyan-100 ml-4'
              : 'bg-slate-900/75 border-white/10 text-slate-200 mr-4'"
          >
            <div class="text-[9px] uppercase tracking-wider opacity-60 mb-1 flex items-center justify-between">
              <span>{{ item.role === 'user' ? 'Toi' : 'Lia' }}</span>
              <span v-if="item.hasImage">📸 Vision</span>
            </div>
            <p class="leading-relaxed">{{ item.content }}</p>
          </div>
          <p v-if="transcript.length === 0" class="text-slate-500 text-center py-6">
            Aucun échange pour l’instant.
          </p>
        </div>
      </aside>
    </div>

    <!-- Barre de contrôle Visio inférieure -->
    <footer class="px-4 py-3 border-t border-white/8 bg-[#090e1c]/95 flex flex-wrap items-center justify-between gap-3 shrink-0 z-20">
      <!-- Contrôles Audio / Barge-in / Caméra / Vision -->
      <div class="flex items-center gap-2 flex-wrap">
        <!-- Micro mains-libres + niveau -->
        <button
          type="button"
          class="px-3.5 py-2 rounded-full text-xs font-bold flex items-center gap-2 transition-all cursor-pointer shadow-lg"
          :class="micOn
            ? 'bg-cyan-400 text-slate-950 ring-2 ring-cyan-300/60'
            : 'bg-slate-800/90 text-slate-200 border border-white/15 hover:bg-slate-700'"
          @click="toggleMic"
        >
          <span>{{ micOn ? '🎙️ Micro ON' : '🎙️ Activer Micro' }}</span>
          <span
            v-if="micOn"
            class="w-10 h-1.5 rounded-full bg-slate-950/35 overflow-hidden inline-block"
          >
            <span
              class="block h-full bg-slate-950 transition-all duration-75"
              :style="{ width: `${Math.min(100, Math.round(micLevel * 100))}%` }"
            ></span>
          </span>
        </button>

        <!-- Interruption manuelle (en plus du barge-in vocal) -->
        <button
          v-if="callState === 'speaking' || callState === 'thinking'"
          type="button"
          class="px-3 py-2 rounded-full text-xs font-bold bg-fuchsia-500/20 border border-fuchsia-400/50 text-fuchsia-200 hover:bg-fuchsia-500/35 cursor-pointer"
          title="Couper la parole à Lia immédiatement (Barge-in)"
          @click="handleBargeIn('manual')"
        >
          ✋ Couper
        </button>

        <!-- Webcam -->
        <button
          type="button"
          class="px-3 py-2 rounded-full text-xs font-semibold border transition-all cursor-pointer"
          :class="camOn
            ? 'bg-emerald-500/20 border-emerald-400/60 text-emerald-200'
            : 'bg-slate-800/90 border-white/15 text-slate-300 hover:text-white'"
          @click="toggleCamera"
        >
          {{ camOn ? '📹 Caméra ON' : '📹 Caméra' }}
        </button>

        <!-- Mode Vision -->
        <button
          type="button"
          class="px-3 py-2 rounded-full text-xs font-semibold border border-white/15 bg-slate-900/90 text-slate-200 hover:border-cyan-400/50 cursor-pointer"
          title="Quand joindre un snapshot webcam à Lia (Auto = sur indices visuels)"
          @click="cycleVisionMode"
        >
          👁️ {{ visionModeLabel }}
        </button>

        <!-- Montrer maintenant -->
        <button
          type="button"
          class="px-3 py-2 rounded-full text-xs font-semibold border border-teal-500/35 bg-teal-950/50 text-teal-200 hover:bg-teal-900/60 cursor-pointer"
          title="Prendre un snapshot webcam et demander à Lia ce qu’elle voit"
          @click="showCameraNow"
        >
          📸 Montrer
        </button>
      </div>

      <!-- Saisie rapide texte (secours sans micro / tests) + Raccrocher -->
      <div class="flex items-center gap-2 flex-1 max-w-md min-w-[220px] justify-end">
        <form class="flex-1 flex items-center gap-1.5" @submit.prevent="submitQuickInput">
          <input
            v-model="quickInput"
            type="text"
            placeholder="Parler par écrit à Lia (Entrée)…"
            class="flex-1 bg-slate-900/90 border border-white/15 rounded-full px-3.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-teal-400/60"
          />
          <button
            type="submit"
            class="px-3 py-1.5 rounded-full bg-teal-500 hover:bg-teal-400 text-slate-950 font-bold text-xs cursor-pointer"
          >
            Envoyer
          </button>
        </form>

        <button
          v-if="!standalone"
          type="button"
          class="px-3.5 py-2 rounded-full bg-rose-600 hover:bg-rose-500 text-white font-bold text-xs shadow-lg cursor-pointer shrink-0"
          @click="hangUp"
        >
          📞 Raccrocher
        </button>
      </div>
    </footer>
  </div>
</template>
