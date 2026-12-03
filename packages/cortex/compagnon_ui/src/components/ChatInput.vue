<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { useChat } from '../composables/useChat.js'
import { useApi } from '../composables/useApi.js'
import { useLayout } from '../composables/useLayout.js'
import { resolveAgentForPrompt } from '../lib/teamMentions.js'
import { proposeAction } from '@/lib/agir'
import {
  inferJobContractFromText,
  jobContractToPilotContext,
  formatJobBrief,
} from '@/lib/jobContract'
import { RECIPE_ASK_EVENT } from '@/lib/recipes'
import {
  isRealizeRequest,
  suggestionsFromHistory,
  isDesktopish,
} from '@/lib/realizeSuggestions'
import {
  startActivity,
  activityLog,
  activityPhase,
  endActivity,
} from '@/composables/useActivity'
import {
  wantsMissionNotify,
  requestNotify,
  listWatches,
  watchMission,
  ackNotifyMessage,
  fetchCampusSnapshot,
} from '@/lib/missionWatch'
import { createVoiceInputController, isSttSupported } from '@/lib/stt'
import PilotagePalette from './PilotagePalette.vue'

/** Arme / ré-arme le watch sur la mission Campus *ouverte* (évite un vieux id notified). */
async function ensureMissionWatchArmed() {
  const snap = await fetchCampusSnapshot().catch(() => null)
  const mid = String(snap?.status?.mission?.id || '').trim()
  if (mid) {
    return watchMission({
      missionId: mid,
      objective: String(snap?.status?.mission?.objective || '').slice(0, 240),
      taskIds: Array.isArray(snap?.status?.mission?.task_ids)
        ? snap.status.mission.task_ids
        : [],
      notify: true,
    })
  }
  return requestNotify() || listWatches()[0] || null
}

const props = defineProps({
  positionMode: {
    type: String,
    default: 'bottom', // 'top' | 'bottom' | 'fixed'
  },
})

const AGENT_KEY = 'lbg_orch_input_agent'
const MODEL_KEY = 'lbg_orch_input_model'
const PROFILE_KEY = 'lbg_orch_input_profile'

const input = ref('')
const pendingImages = ref([])
const fileInputRef = ref(null)
const { addUserMessage, addMessage, loadConversations, draftPrompt, mentionInsert, messages } =
  useChat()
const { sendPrompt, improvePrompt } = useApi()
const { chatInputOffsetClass } = useLayout()
const loading = ref(false)
const proposing = ref(false)
const improving = ref(false)
const previousPromptBeforeImprove = ref('')

const voiceState = ref('idle')
const voiceSupported = ref(isSttSupported())
let voiceController = null

if (typeof window !== 'undefined') {
  voiceController = createVoiceInputController({
    lang: 'fr-FR',
    onTranscript: (transcript, isFinal) => {
      if (isFinal) {
        if (input.value.trim()) {
          input.value = `${input.value.trim()} ${transcript}`
        } else {
          input.value = transcript
        }
      }
    },
    onStateChange: (st) => {
      voiceState.value = st
    },
    onError: (err) => {
      addMessage({
        role: 'assistant',
        content: `Microphone / Saisie vocale : ${err}`,
        source: 'error',
      })
    },
  })
}

function toggleVoice() {
  if (!voiceController) return
  voiceController.toggle()
}

const MAX_IMAGES = 3
const MAX_IMAGE_BYTES = 4 * 1024 * 1024

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(reader.error || new Error('lecture fichier'))
    reader.readAsDataURL(file)
  })
}

async function addImageFiles(fileList) {
  const files = Array.from(fileList || []).filter((f) => f && f.type && f.type.startsWith('image/'))
  for (const file of files) {
    if (pendingImages.value.length >= MAX_IMAGES) break
    if (file.size > MAX_IMAGE_BYTES) {
      addMessage({
        role: 'assistant',
        content: `Image trop lourde (${file.name}) — max 4 Mo.`,
        source: 'error',
      })
      continue
    }
    try {
      const dataUrl = await readFileAsDataUrl(file)
      if (dataUrl) pendingImages.value = [...pendingImages.value, dataUrl]
    } catch (e) {
      addMessage({
        role: 'assistant',
        content: `Impossible de lire ${file.name} : ${e?.message || e}`,
        source: 'error',
      })
    }
  }
}

function onPickFiles(ev) {
  const files = ev?.target?.files
  if (files?.length) addImageFiles(files)
  if (ev?.target) ev.target.value = ''
}

function onPaste(ev) {
  const items = ev?.clipboardData?.items
  if (!items) return
  const files = []
  for (const item of items) {
    if (item.type?.startsWith('image/')) {
      const f = item.getAsFile()
      if (f) files.push(f)
    }
  }
  if (files.length) {
    ev.preventDefault()
    addImageFiles(files)
  }
}

function removePendingImage(idx) {
  pendingImages.value = pendingImages.value.filter((_, i) => i !== idx)
}

function clearPendingImages() {
  pendingImages.value = []
}

const canSend = () =>
  Boolean(input.value.trim() || pendingImages.value.length) && !loading.value && !proposing.value


function loadSel(key, fallback) {
  try {
    return localStorage.getItem(key) || fallback
  } catch {
    return fallback
  }
}

const selectedAgent = ref(loadSel(AGENT_KEY, 'auto'))
// Ancien sticky Team (auto→team) cassait le chat : reset soft au chargement
if (selectedAgent.value === 'team') {
  selectedAgent.value = 'auto'
  try {
    localStorage.setItem(AGENT_KEY, 'auto')
  } catch {
    /* ignore */
  }
}
const selectedModel = ref(loadSel(MODEL_KEY, 'auto'))
const selectedProfile = ref(loadSel(PROFILE_KEY, 'compagnon'))

watch(selectedAgent, (v) => {
  try { localStorage.setItem(AGENT_KEY, v) } catch { /* */ }
})
watch(selectedModel, (v) => {
  try { localStorage.setItem(MODEL_KEY, v) } catch { /* */ }
})
watch(selectedProfile, (v) => {
  try { localStorage.setItem(PROFILE_KEY, v) } catch { /* */ }
})

const offsetClass = chatInputOffsetClass

const agentOptions = [
  { value: 'auto', label: 'Auto' },
  { value: 'gladys', label: 'Gladys Dev' },
  { value: 'team', label: 'Team' },
  { value: 'cursor', label: 'Cursor' },
  { value: 'tools', label: 'Diagnostic' },
]

const modelOptions = [
  { value: 'auto', label: 'Auto' },
  { value: 'fast', label: 'Fast · Turbo .10' },
  { value: 'balanced', label: 'Balanced · .111' },
  { value: 'smart', label: 'Smart · Qwen 30B' },
  { value: 'gemma4:12b', label: 'Gemma 4 12B · .10' },
]

const profileOptions = [
  { value: 'compagnon', label: 'Compagnon' },
  { value: 'jarvis', label: 'Jarvis' },
  { value: 'mother', label: 'Mother' },
  { value: 'kit', label: 'Kit' },
  { value: 'hal', label: 'HAL' },
  { value: 'chaleureux', label: 'Chaleureux' },
  { value: 'neutre', label: 'Neutre' },
]

watch(draftPrompt, (v) => {
  if (v) {
    input.value = v
    draftPrompt.value = ''
  }
})

function onSendDraftEvent() {
  setTimeout(() => {
    if (input.value.trim()) send()
  }, 40)
}

function onRecipeAsk(ev) {
  const prompt = String(ev?.detail?.prompt || '').trim()
  if (!prompt || loading.value || proposing.value) return
  input.value = prompt
  send()
}

onMounted(() => {
  window.addEventListener('compagnon:send-draft', onSendDraftEvent)
  window.addEventListener(RECIPE_ASK_EVENT, onRecipeAsk)
  try {
    if (typeof window !== 'undefined' && window.compagnonDesktop?.onVoiceToggle) {
      window.compagnonDesktop.onVoiceToggle(() => {
        toggleVoice()
      })
    }
  } catch (_) {}
})
onUnmounted(() => {
  window.removeEventListener('compagnon:send-draft', onSendDraftEvent)
  window.removeEventListener(RECIPE_ASK_EVENT, onRecipeAsk)
  if (voiceController && voiceState.value === 'listening') {
    voiceController.stop()
  }
})

watch(mentionInsert, (v) => {
  if (!v) return
  const token = String(v).trim()
  mentionInsert.value = ''
  if (!token) return
  const cur = input.value
  if (cur.includes(token)) return
  const trimmed = cur.trimEnd()
  input.value = trimmed ? `${trimmed} ${token} ` : `${token} `
  // @mention Team → ce tour part en Team via resolveAgentForPrompt (auto),
  // sans verrouiller le sélecteur (sinon chat identité cassé ensuite).
})

const send = async () => {
  if (!canSend()) return

  const userMsg = input.value
  const images = [...pendingImages.value]
  const agent = resolveAgentForPrompt(selectedAgent.value, userMsg)
  // Ne PAS coller Agent=Team après un seul tour auto/@mention :
  // sinon chaque message suivant est préfixé `team:` → agent.fallback.
  const displayText = userMsg.trim() || (images.length ? '(image jointe)' : '')
  addUserMessage(displayText, { images })
  input.value = ''
  clearPendingImages()

  // D6.5 — « retour quand Team a traité » : active le watch + ack (pas d'Agir)
  if (!images.length && wantsMissionNotify(userMsg)) {
    try {
      const hit = await ensureMissionWatchArmed()
      addMessage({
        role: 'assistant',
        content: ackNotifyMessage(hit),
        source: 'mission_watch',
      })
      return
    } catch (e) {
      console.warn('missionWatch', e)
      // tombe sur /ask — on ré-arme quand même après la réponse backend
    }
  }

  // Interaction : « réalise les points » → agir / enchaîner, pas un nouveau pavé
  if (!images.length && isRealizeRequest(userMsg)) {
    const suggestions = suggestionsFromHistory(messages.value)
    if (suggestions.length) {
      loading.value = true
      startActivity('Enchaîner points suggérés', ['realize', 'agir', 'ask'])
      activityLog(`Points trouvés · ${suggestions.length}`)
      try {
        await realizeSuggestions(suggestions, agent)
        activityPhase('planning')
        endActivity('done', 'OK · enchaînement terminé')
        loadConversations()
      } catch (e) {
        console.error('realize', e)
        endActivity('error', String(e?.message || e))
        addMessage({
          role: 'assistant',
          content: `Je n’ai pas pu enchaîner : ${e?.message || e}`,
          source: 'error',
        })
      } finally {
        loading.value = false
      }
      return
    }
  }

  loading.value = true
  startActivity(
    images.length ? 'Compagnon · vision' : 'Compagnon · réponse',
    [images.length ? 'vision' : 'ask', agent !== 'auto' ? agent : 'auto'].filter(Boolean)
  )
  activityLog(
    images.length
      ? `POST /vision-ask · ${images.length} image(s) · profile=${selectedProfile.value}`
      : `POST /ask/stream · agent=${agent} · profile=${selectedProfile.value}`
  )
  activityPhase('running', images.length ? 'Analyse image…' : 'Appel modèle (SSE)…')
  try {
    let backendResponse = await sendPrompt(userMsg, {
      agent,
      model: selectedModel.value,
      profile: selectedProfile.value,
      mode: 'auto',
      images,
    })
    const lat = backendResponse?.latency
    activityLog(
      `OK · ${backendResponse?.source || 'assistant'}${lat != null ? ` · ${Number(lat).toFixed(2)}s` : ''}${
        backendResponse?.model ? ` · ${backendResponse.model}` : ''
      }`,
      'ok'
    )
    if (backendResponse?.actionProposal) {
      activityLog('Carte Agir jointe', 'ok')
    }
    activityPhase('planning')
    // Si le backend a répondu mission_watch (ou intent suivi), armer le watch local
    if (
      backendResponse?.source === 'mission_watch' ||
      backendResponse?.mission_watch?.notify ||
      wantsMissionNotify(userMsg)
    ) {
      try {
        const hit = await ensureMissionWatchArmed()
        if (hit && backendResponse?.source === 'mission_watch') {
          backendResponse = {
            ...backendResponse,
            content: ackNotifyMessage(hit),
          }
        }
      } catch (e) {
        console.warn('missionWatch arm after ask', e)
      }
    }
    addMessage(backendResponse)
    const hasBody = Boolean(
      String(backendResponse?.content || '').trim() ||
        backendResponse?.actionProposal ||
        backendResponse?.approval?.tasks?.length ||
        backendResponse?.timeline?.length
    )
    if (hasBody) endActivity('done')
    else endActivity('error', 'Réponse vide (SSE / backend)')
    loadConversations()
  } catch (e) {
    console.error('Error sending message:', e)
    endActivity('error', String(e?.message || e))
  } finally {
    loading.value = false
  }
}

/** Transforme les suggestions du fil en cartes Agir ou en vrai tour de chat. */
async function realizeSuggestions(suggestions, agent) {
  const desktop = suggestions.filter(isDesktopish)
  const discuss = suggestions.filter((s) => !isDesktopish(s))

  activityLog(`Desktop · ${desktop.length} · discuss · ${discuss.length}`)

  addMessage({
    role: 'assistant',
    content:
      desktop.length || discuss.length
        ? `OK — j’enchaîne sur ${suggestions.length} point(s) du fil (pas un nouveau rapport). Dry-run / Réel pour le poste ; le reste part en question concrète.`
        : 'Je ne trouve pas de points actionnables dans le fil.',
    source: 'agir',
  })

  for (const text of desktop.slice(0, 3)) {
    proposing.value = true
    activityLog(`Agir propose · ${text.slice(0, 80)}`)
    try {
      const { proposal, reason } = await proposeAction(text)
      if (!proposal) {
        activityLog(`skip · ${reason || 'non reconnu'}`, 'warn')
        addMessage({
          role: 'assistant',
          content: `« ${text} » — ${reason || 'pas d’action poste reconnue.'}`,
          source: 'agir',
        })
      } else {
        activityLog(`carte · ${proposal.capability || proposal.summary || 'ok'}`, 'ok')
        addMessage({
          role: 'assistant',
          content: proposal.summary || text,
          source: 'agir',
          actionProposal: proposal,
          actionSourceText: text,
        })
      }
    } finally {
      proposing.value = false
    }
  }

  if (discuss.length) {
    const first = discuss[0]
    activityLog(`Ask · ${first.slice(0, 100)}`)
    activityPhase('running', 'Suite du fil…')
    addUserMessage(first)
    const backendResponse = await sendPrompt(first, {
      agent,
      model: selectedModel.value,
      profile: selectedProfile.value,
      mode: 'auto',
    })
    activityLog(`OK point 1/${discuss.length}`, 'ok')
    addMessage(backendResponse)

    if (discuss.length > 1) {
      activityLog(`Chips restantes · ${discuss.length - 1}`)
      addMessage({
        role: 'assistant',
        content: `Autres points (${discuss.length - 1}) — clique pour enchaîner :`,
        source: 'agir',
        followup: {
          steps: discuss.slice(1).map((reply) => ({
            env: 'go',
            label: reply.length > 48 ? `${reply.slice(0, 46)}…` : reply,
            reply,
          })),
        },
      })
    }
  }
}

/** Agir : propose une action Pilot (sans exécuter) → carte Dry-run / Réel. */
const propose = async () => {
  if (!input.value.trim() || loading.value || proposing.value) return
  const userMsg = input.value.trim()
  const contract = inferJobContractFromText(userMsg)
  addUserMessage(userMsg)
  input.value = ''
  proposing.value = true
  startActivity('Agir · proposition', ['agir', 'pilot'])
  activityLog(`POST /action-proposal · ${userMsg.slice(0, 100)}`)
  try {
    const { proposal, reason } = await proposeAction(
      userMsg,
      jobContractToPilotContext(contract),
    )
    if (!proposal) {
      activityLog(reason || 'aucune action', 'warn')
      endActivity('error', 'Pas de proposal')
      addMessage({
        role: 'assistant',
        content:
          (reason || 'Aucune action sûre reconnue.') +
          '\n\nEssaie Ctrl+K : recettes, Selfcheck LAN, mails, Jobs L2…',
        source: 'agir',
        state: 'orchestrateur-happy',
      })
      return
    }
    activityLog(`${proposal.capability || 'ok'} · ${proposal.summary || ''}`.slice(0, 160), 'ok')
    endActivity('done', 'Carte Agir prête — Dry-run puis Réel')
    const brief = formatJobBrief(contract)
    addMessage({
      role: 'assistant',
      content:
        (proposal.summary || 'Proposition prête — dry-run puis réel si OK.') +
        (brief ? `\n\n${brief}` : ''),
      source: 'agir',
      actionProposal: proposal,
      actionSourceText: userMsg,
      jobContract: contract,
    })
  } catch (e) {
    endActivity('error', String(e?.message || e))
    addMessage({
      role: 'assistant',
      content: `Proposition impossible : ${e?.message || e}`,
      source: 'error',
    })
  } finally {
    proposing.value = false
  }
}

const paletteRef = ref(null)

/** Améliorer le prompt en 1 clic (façon Kiro v4) avec possibilité de revenir en arrière. */
async function onImprovePrompt() {
  const raw = input.value.trim()
  if (raw.length < 4 || loading.value || proposing.value || improving.value) return
  improving.value = true
  previousPromptBeforeImprove.value = input.value
  try {
    const res = await improvePrompt(raw, { agent: selectedAgent.value })
    if (res?.ok && res?.improved) {
      input.value = String(res.improved)
    }
  } finally {
    improving.value = false
  }
}

function undoImprovePrompt() {
  if (!previousPromptBeforeImprove.value) return
  input.value = previousPromptBeforeImprove.value
  previousPromptBeforeImprove.value = ''
}

/** Pilotage bar · ask → envoi direct ou ouverture palette si vide. */
function onPilotageAsk(prompt) {
  if (!prompt) {
    paletteRef.value?.openPalette()
    return
  }
  if (loading.value || proposing.value) return
  input.value = String(prompt)
  send()
}
</script>

<template>
  <div
    :class="props.positionMode === 'fixed'
      ? ['fixed bottom-0 right-0 p-3 sm:p-5 flex justify-center bg-gradient-to-t from-[#121316] via-[#121316]/80 to-transparent z-20 transition-all duration-300 pointer-events-none', offsetClass]
      : props.positionMode === 'top'
        ? 'w-full px-4 sm:px-6 pt-4 pb-1 flex justify-center shrink-0 z-10'
        : 'w-full px-4 sm:px-6 pb-3 pt-2 flex justify-center shrink-0 border-t border-white/5 bg-[#141519]/80 z-10'"
  >
    <div
      class="w-full max-w-3xl rounded-xl border border-white/10 bg-[#1d1f24] focus-within:border-white/20 shadow-xl flex flex-col gap-1.5 pointer-events-auto transition-colors"
      :class="props.positionMode === 'top' ? 'p-3' : 'p-2.5'"
    >
      <PilotagePalette ref="paletteRef" @ask="onPilotageAsk" />

      <!-- Aperçus images jointes -->
      <div v-if="pendingImages.length" class="flex flex-wrap items-center gap-2 px-1 pb-1">
        <div
          v-for="(src, idx) in pendingImages"
          :key="idx"
          class="relative"
        >
          <img
            :src="src"
            alt="À envoyer"
            class="h-12 w-12 rounded-lg object-cover border border-white/15 shadow"
          />
          <button
            type="button"
            class="absolute -top-1.5 -right-1.5 h-4 w-4 rounded-full bg-slate-900 border border-white/20 text-[10px] text-slate-200 hover:bg-rose-600/80 cursor-pointer flex items-center justify-center"
            title="Retirer"
            @click="removePendingImage(idx)"
          >×</button>
        </div>
        <button
          type="button"
          class="text-[10px] uppercase tracking-wider text-slate-500 hover:text-slate-300 cursor-pointer"
          @click="clearPendingImages"
        >Tout retirer</button>
      </div>

      <!-- Zone de saisie principale style Cursor -->
      <textarea
        v-model="input"
        :rows="props.positionMode === 'top' ? 3 : 2"
        class="w-full bg-transparent border-none focus:ring-0 focus:outline-none text-slate-100 placeholder-slate-500 text-sm px-1.5 py-1 resize-none overflow-y-auto max-h-44 scrollbar-custom"
        placeholder="Plan, Build, / for skills, @ for context…"
        @keydown.enter.exact.prevent="send"
        @paste="onPaste"
        @input="$event.target.style.height = 'auto'; $event.target.style.height = Math.min($event.target.scrollHeight, 176) + 'px'"
      />

      <!-- Barre inférieure style Cursor : Agent / Modèle / Persona à gauche — Image / Micro / Envoyer à droite -->
      <div class="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-white/6 px-0.5">
        <div class="flex flex-wrap items-center gap-1.5 text-[11px]">
          <label class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#262930] border border-white/10 text-slate-300 hover:border-white/20 cursor-pointer">
            <span class="text-slate-400 text-[11px]">∞</span>
            <select
              v-model="selectedAgent"
              class="bg-transparent text-[11px] font-medium text-slate-200 focus:outline-none cursor-pointer pr-0.5"
              title="Agent actif"
            >
              <option v-for="o in agentOptions" :key="o.value" :value="o.value" class="bg-[#181a20] text-slate-200">{{ o.label }}</option>
            </select>
          </label>

          <select
            v-model="selectedModel"
            class="bg-transparent hover:bg-white/5 rounded-md px-1.5 py-0.5 text-[11px] text-slate-400 hover:text-slate-200 focus:outline-none cursor-pointer"
            title="Niveau modèle"
          >
            <option v-for="o in modelOptions" :key="o.value" :value="o.value" class="bg-[#181a20] text-slate-200">{{ o.label }}</option>
          </select>

          <select
            v-model="selectedProfile"
            class="hidden sm:inline-block bg-transparent hover:bg-white/5 rounded-md px-1.5 py-0.5 text-[11px] text-slate-500 hover:text-slate-200 focus:outline-none cursor-pointer"
            title="Persona"
          >
            <option v-for="o in profileOptions" :key="o.value" :value="o.value" class="bg-[#181a20] text-slate-200">{{ o.label }}</option>
          </select>

          <button
            type="button"
            class="text-[10px] font-mono text-slate-500 hover:text-teal-300 px-1.5 py-0.5 rounded hover:bg-white/5 cursor-pointer transition-colors"
            title="Palette de pilotage (Ctrl+K)"
            @click="paletteRef?.openPalette()"
          >
            Ctrl+K
          </button>
        </div>

        <div class="flex items-center gap-1.5">
          <button
            v-if="previousPromptBeforeImprove"
            type="button"
            title="Restaurer le prompt d'origine"
            class="h-7 px-1.5 flex items-center justify-center rounded-lg text-[11px] text-amber-300/90 hover:text-amber-200 hover:bg-white/8 transition-colors cursor-pointer"
            @click="undoImprovePrompt"
          >
            ↶
          </button>

          <button
            type="button"
            title="Améliorer le prompt en 1 clic (Gladys Turbo)"
            class="h-7 px-2 flex items-center justify-center gap-1 rounded-lg text-[11px] text-teal-300/90 hover:text-teal-200 hover:bg-teal-500/10 border border-teal-500/20 disabled:opacity-30 transition-colors cursor-pointer"
            :disabled="input.trim().length < 4 || loading || proposing || improving"
            @click="onImprovePrompt"
          >
            <span v-if="!improving">✨</span>
            <span v-else class="animate-spin">⏳</span>
            <span class="hidden sm:inline">Améliorer</span>
          </button>

          <input
            ref="fileInputRef"
            type="file"
            accept="image/*"
            multiple
            class="hidden"
            @change="onPickFiles"
          />
          <button
            type="button"
            title="Joindre une image (analyse vision)"
            class="h-7 w-7 flex items-center justify-center rounded-lg text-slate-400 hover:text-white hover:bg-white/8 disabled:opacity-30 transition-colors cursor-pointer"
            :disabled="loading || proposing || pendingImages.length >= MAX_IMAGES"
            @click="fileInputRef?.click()"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13" />
            </svg>
          </button>

          <button
            type="button"
            :title="voiceState === 'listening' ? 'Écoute vocale en cours… (Clique pour couper)' : 'Parler au Compagnon (Push-to-Talk / Micro)'"
            class="h-7 w-7 flex items-center justify-center rounded-full border transition-all cursor-pointer relative"
            :class="voiceState === 'listening'
              ? 'border-rose-500 bg-rose-500/20 text-rose-300 shadow-[0_0_10px_rgba(244,63,94,0.4)] animate-pulse'
              : 'border-white/10 bg-white/5 text-slate-300 hover:bg-white/10 hover:text-white'"
            :disabled="loading || proposing"
            @click="toggleVoice"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
            </svg>
            <span v-if="voiceState === 'listening'" class="absolute top-0 right-0 h-2 w-2 rounded-full bg-rose-500 animate-ping"></span>
          </button>

          <button
            type="button"
            @click="send"
            :disabled="!canSend()"
            class="h-7 px-2.5 flex items-center justify-center rounded-lg bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-30 disabled:grayscale transition-all active:scale-95 cursor-pointer text-xs font-medium"
            title="Envoyer / Exécuter (Entrée)"
          >
            <svg v-if="!loading && !proposing" xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" viewBox="0 0 20 20" fill="currentColor">
              <path d="M10.894 2.553a1 1 0 00-1.788 0l-7 14a1 1 0 001.169 1.409l5-1.429A1 1 0 009 15.571V11a1 1 0 112 0v4.571a1 1 0 00.725.962l5 1.428a1 1 0 001.17-1.408l-7-14z" />
            </svg>
            <svg v-else class="animate-spin h-3.5 w-3.5 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
              <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
              <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
            </svg>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
textarea {
  line-height: 1.5;
}
</style>
