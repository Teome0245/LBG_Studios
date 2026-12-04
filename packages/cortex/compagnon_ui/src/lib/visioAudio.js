/**
 * visioAudio.js — Pipeline Audio Full-Duplex Palier 1 (100 % local navigateur).
 *
 * Contient :
 * - `shouldAttachVisionFrame(prompt, mode)` : décide si une frame webcam accompagne le tour.
 * - `createVadStateMachine(opts)` : VAD adaptatif + détection de barge-in (pur, testable `node --test`).
 * - `createMicVadMonitor(opts)` : capture Web Audio API (filtre bande vocale 300–3400 Hz + AEC).
 * - `createSentenceTtsQueue(opts)` : file TTS préchargée phrase-par-phrase avec annulation instantanée.
 */

import { cleanTextForSpeech, generateClientVisemes } from './tts.js'

const VISUAL_CUES_RE =
  /\b(regarde|vois|voir|montre|montrer|cam[eé]ra|webcam|visage|t[eê]te|tenue|habit|v[eê]tement|t-?shirt|pull|chemise|lunettes|cheveux|coiffure|bureau|pi[eè]ce|chambre|fond|derri[eè]re|objet|tiens|main|couleur|ressemble|air|fatigu[eé]|sourire|ce que j['’]ai|qu['’]est-ce que c['’]est|c['’]est quoi [çc]a)\b/i

/**
 * Détermine s'il faut joindre un snapshot webcam au tour courant.
 * @param {string} prompt
 * @param {'off'|'auto'|'always'} mode
 */
export function shouldAttachVisionFrame(prompt, mode = 'auto') {
  if (mode === 'off') return false
  if (mode === 'always') return true
  const s = String(prompt || '').trim()
  if (!s) return false
  return VISUAL_CUES_RE.test(s)
}

/**
 * Machine à états VAD (Voice Activity Detection) + Barge-in (pure JS).
 *
 * @param {Object} [opts]
 * @param {number} [opts.minThreshold=0.022]       Seuil RMS minimal pour détecter la parole
 * @param {number} [opts.noiseMultiplier=2.3]      Facteur au-dessus du plancher de bruit ambiant
 * @param {number} [opts.bargeInMultiplier=1.75]   Sur-seuil anti-écho quand Lia est en train de parler
 * @param {number} [opts.speechStartMs=130]        Durée soutenue avant speech_start
 * @param {number} [opts.bargeInMs=230]            Durée soutenue avant barge_in
 * @param {number} [opts.silenceEndMs=760]         Hangover de silence avant speech_end
 */
export function createVadStateMachine(opts = {}) {
  const minThreshold = opts.minThreshold ?? 0.022
  const noiseMultiplier = opts.noiseMultiplier ?? 2.3
  const bargeInMultiplier = opts.bargeInMultiplier ?? 1.75
  const speechStartMs = opts.speechStartMs ?? 130
  const bargeInMs = opts.bargeInMs ?? 230
  const silenceEndMs = opts.silenceEndMs ?? 760

  let noiseFloor = 0.008
  let speaking = false
  let candidateStartMs = 0
  let lastLoudMs = 0
  let bargeInTriggeredForTurn = false

  function reset() {
    speaking = false
    candidateStartMs = 0
    lastLoudMs = 0
    bargeInTriggeredForTurn = false
  }

  /**
   * @param {number} rms   Énergie RMS normalisée [0..1]
   * @param {number} nowMs Timestamp monotonique ms
   * @param {{ assistantSpeaking?: boolean }} [ctx]
   */
  function step(rms, nowMs, ctx = {}) {
    const level = Math.max(0, Math.min(1, Number(rms) || 0))
    const assistantSpeaking = Boolean(ctx.assistantSpeaking)

    if (!assistantSpeaking) {
      bargeInTriggeredForTurn = false
    }

    const baseThreshold = Math.max(minThreshold, noiseFloor * noiseMultiplier)
    const activeThreshold = assistantSpeaking
      ? Math.max(minThreshold * bargeInMultiplier, baseThreshold * bargeInMultiplier)
      : baseThreshold

    const isLoud = level >= activeThreshold
    let event = null

    if (isLoud) {
      lastLoudMs = nowMs
      if (!speaking) {
        if (!candidateStartMs) candidateStartMs = nowMs
        const neededMs = assistantSpeaking ? bargeInMs : speechStartMs
        if (nowMs - candidateStartMs >= neededMs) {
          speaking = true
          if (assistantSpeaking && !bargeInTriggeredForTurn) {
            bargeInTriggeredForTurn = true
            event = 'barge_in'
          } else {
            event = 'speech_start'
          }
        }
      }
    } else {
      candidateStartMs = 0
      // Mise à jour douce du bruit de fond uniquement quand personne ne parle
      if (!speaking && !assistantSpeaking) {
        noiseFloor = noiseFloor * 0.96 + level * 0.04
        noiseFloor = Math.max(0.003, Math.min(0.045, noiseFloor))
      }
      if (speaking && nowMs - lastLoudMs >= silenceEndMs) {
        speaking = false
        event = 'speech_end'
      }
    }

    const normalizedLevel = Math.max(
      0,
      Math.min(1, (level - noiseFloor) / Math.max(0.04, activeThreshold * 3.2)),
    )

    return {
      speaking,
      level: normalizedLevel,
      rawRms: level,
      threshold: activeThreshold,
      noiseFloor,
      event,
    }
  }

  return {
    step,
    reset,
    isSpeaking: () => speaking,
  }
}

/**
 * Moniteur micro Web Audio API avec filtre bande vocale (300–3400 Hz) + VAD temps réel.
 *
 * @param {Object} opts
 * @param {() => boolean} [opts.isAssistantSpeaking]
 * @param {(state: ReturnType<ReturnType<typeof createVadStateMachine>['step']>) => void} [opts.onFrame]
 * @param {() => void} [opts.onSpeechStart]
 * @param {() => void} [opts.onBargeIn]
 * @param {() => void} [opts.onSpeechEnd]
 */
export function createMicVadMonitor(opts = {}) {
  const isAssistantSpeaking = opts.isAssistantSpeaking || (() => false)
  const vad = createVadStateMachine(opts.vadOptions || {})

  let stream = null
  let audioCtx = null
  let analyser = null
  let rafId = null
  let running = false
  let dataArray = null

  async function start() {
    if (running) return { ok: true }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      return {
        ok: false,
        error: 'media_devices_unavailable',
        hint: 'Micro indisponible (origine HTTP non sécurisée ou navigateur non supporté).',
      }
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
        video: false,
      })
      const Ctx = window.AudioContext || window.webkitAudioContext
      audioCtx = new Ctx()
      const src = audioCtx.createMediaStreamSource(stream)

      // Filtre passe-bande centré sur la voix humaine pour rejeter ventilateurs / ronflements PC
      const hp = audioCtx.createBiquadFilter()
      hp.type = 'highpass'
      hp.frequency.value = 260

      const lp = audioCtx.createBiquadFilter()
      lp.type = 'lowpass'
      lp.frequency.value = 3400

      analyser = audioCtx.createAnalyser()
      analyser.fftSize = 1024
      analyser.smoothingTimeConstant = 0.25

      src.connect(hp)
      hp.connect(lp)
      lp.connect(analyser)

      dataArray = new Float32Array(analyser.fftSize)
      vad.reset()
      running = true

      const loop = () => {
        if (!running || !analyser) return
        analyser.getFloatTimeDomainData(dataArray)
        let sumSq = 0
        for (let i = 0; i < dataArray.length; i += 1) {
          const v = dataArray[i]
          sumSq += v * v
        }
        const rms = Math.sqrt(sumSq / dataArray.length)
        const res = vad.step(rms, performance.now(), {
          assistantSpeaking: isAssistantSpeaking(),
        })
        if (opts.onFrame) opts.onFrame(res)
        if (res.event === 'barge_in' && opts.onBargeIn) opts.onBargeIn()
        else if (res.event === 'speech_start' && opts.onSpeechStart) opts.onSpeechStart()
        else if (res.event === 'speech_end' && opts.onSpeechEnd) opts.onSpeechEnd()

        rafId = requestAnimationFrame(loop)
      }
      rafId = requestAnimationFrame(loop)
      return { ok: true }
    } catch (e) {
      stop()
      return {
        ok: false,
        error: e?.name || 'mic_permission_denied',
        hint: String(e?.message || e).slice(0, 140),
      }
    }
  }

  function stop() {
    running = false
    if (rafId != null) {
      try {
        cancelAnimationFrame(rafId)
      } catch {
        /* ignore */
      }
      rafId = null
    }
    if (stream) {
      for (const t of stream.getTracks()) {
        try {
          t.stop()
        } catch {
          /* ignore */
        }
      }
      stream = null
    }
    if (audioCtx) {
      try {
        void audioCtx.close()
      } catch {
        /* ignore */
      }
      audioCtx = null
    }
    analyser = null
    dataArray = null
    vad.reset()
  }

  return {
    start,
    stop,
    isRunning: () => running,
  }
}

/**
 * File TTS préchargée phrase-par-phrase (streaming audio basse latence + barge-in instantané).
 *
 * @param {Object} [opts]
 * @param {(text: string, signal: AbortSignal) => Promise<Blob|null>} [opts.fetchAudioBlob]
 * @param {() => any} [opts.getVrmPet]
 * @param {(playing: boolean) => void} [opts.onSpeakingChange]
 * @param {(text: string) => void} [opts.onSentenceStart]
 * @param {(elapsedMs: number) => void} [opts.onFirstAudio]
 * @param {(blob: Blob, text: string, gen: number) => Promise<void>} [opts.playAudioBlob]
 */
export function createSentenceTtsQueue(opts = {}) {
  const fetchAudioBlob = opts.fetchAudioBlob
  const getVrmPet =
    opts.getVrmPet ||
    (() => (typeof window !== 'undefined' ? window.__vrmPetInstance || window.vrmPet : null))

  let generation = 0
  let queue = []
  let pumping = false
  let playing = false
  let currentAudio = null
  let currentUrl = null
  let activeControllers = new Set()
  let turnStartMs = 0
  let firstAudioReported = false

  function setPlaying(next) {
    if (playing === next) return
    playing = next
    if (opts.onSpeakingChange) opts.onSpeakingChange(next)
  }

  function beginTurn() {
    turnStartMs = typeof performance !== 'undefined' ? performance.now() : Date.now()
    firstAudioReported = false
  }

  function reportFirstAudio() {
    if (firstAudioReported || !turnStartMs) return
    firstAudioReported = true
    const now = typeof performance !== 'undefined' ? performance.now() : Date.now()
    if (opts.onFirstAudio) opts.onFirstAudio(Math.max(0, Math.round(now - turnStartMs)))
  }

  function defaultPlayBlob(blob, text, myGen) {
    return new Promise((resolve) => {
      if (myGen !== generation || typeof Audio === 'undefined') {
        resolve()
        return
      }
      const url = URL.createObjectURL(blob)
      currentUrl = url
      const audio = new Audio(url)
      currentAudio = audio

      const visemes = generateClientVisemes(text, 1.04)
      const estMs = Math.min(45000, Math.max(700, Math.round(62 * text.length)))

      const applyVisemes = (durMs) => {
        if (myGen !== generation) return
        try {
          const pet = getVrmPet()
          if (pet && typeof pet.playVisemes === 'function') {
            pet.playVisemes(visemes, durMs)
          } else if (pet && typeof pet.setTalking === 'function') {
            pet.setTalking(durMs)
          }
        } catch {
          /* ignore */
        }
      }

      const cleanup = () => {
        if (currentAudio === audio) currentAudio = null
        if (currentUrl === url) {
          try {
            URL.revokeObjectURL(url)
          } catch {
            /* ignore */
          }
          currentUrl = null
        }
        resolve()
      }

      audio.addEventListener(
        'loadedmetadata',
        () => {
          if (audio.duration && Number.isFinite(audio.duration) && audio.duration > 0) {
            applyVisemes(Math.round(audio.duration * 1000))
          }
        },
        { once: true },
      )
      audio.addEventListener('ended', cleanup, { once: true })
      audio.addEventListener('error', cleanup, { once: true })

      applyVisemes(estMs)
      reportFirstAudio()
      audio.play().catch(cleanup)
    })
  }

  function fallbackWebSpeech(text, myGen) {
    return new Promise((resolve) => {
      if (myGen !== generation || typeof window === 'undefined' || !window.speechSynthesis) {
        resolve()
        return
      }
      const u = new SpeechSynthesisUtterance(text)
      u.lang = 'fr-FR'
      u.rate = 1.04
      const pet = getVrmPet()
      const visemes = generateClientVisemes(text, 1.04)
      const estMs = Math.min(25000, Math.max(700, Math.round(62 * text.length)))
      try {
        if (pet?.playVisemes) pet.playVisemes(visemes, estMs)
        else if (pet?.setTalking) pet.setTalking(estMs)
      } catch {
        /* ignore */
      }
      u.onstart = () => reportFirstAudio()
      u.onend = () => resolve()
      u.onerror = () => resolve()
      try {
        window.speechSynthesis.speak(u)
      } catch {
        resolve()
      }
    })
  }

  async function pump() {
    if (pumping) return
    pumping = true
    const myGen = generation
    try {
      while (queue.length > 0 && myGen === generation) {
        const item = queue.shift()
        if (!item || item.gen !== generation) continue
        setPlaying(true)
        if (opts.onSentenceStart) opts.onSentenceStart(item.text)

        let blob = null
        try {
          blob = await item.audioPromise
        } catch {
          blob = null
        }
        if (myGen !== generation) break

        if (blob) {
          if (opts.playAudioBlob) {
            await opts.playAudioBlob(blob, item.text, myGen)
          } else {
            await defaultPlayBlob(blob, item.text, myGen)
          }
        } else {
          await fallbackWebSpeech(item.text, myGen)
        }
      }
    } finally {
      pumping = false
      if (myGen === generation && queue.length === 0) {
        setPlaying(false)
        try {
          const pet = getVrmPet()
          if (pet && typeof pet.setTalking === 'function') pet.setTalking(false)
        } catch {
          /* ignore */
        }
      }
    }
  }

  function enqueue(rawText) {
    const text = cleanTextForSpeech(rawText)
    if (!text) return false
    const myGen = generation
    const ctrl = new AbortController()
    activeControllers.add(ctrl)

    const audioPromise = fetchAudioBlob
      ? Promise.resolve()
          .then(() => fetchAudioBlob(text, ctrl.signal))
          .catch(() => null)
          .finally(() => activeControllers.delete(ctrl))
      : Promise.resolve(null).finally(() => activeControllers.delete(ctrl))

    queue.push({ text, gen: myGen, audioPromise })
    void pump()
    return true
  }

  function cancel() {
    generation += 1
    queue = []
    for (const ctrl of activeControllers) {
      try {
        ctrl.abort()
      } catch {
        /* ignore */
      }
    }
    activeControllers.clear()
    if (currentAudio) {
      try {
        currentAudio.pause()
        currentAudio.removeAttribute?.('src')
        currentAudio.load?.()
      } catch {
        /* ignore */
      }
      currentAudio = null
    }
    if (currentUrl) {
      try {
        URL.revokeObjectURL(currentUrl)
      } catch {
        /* ignore */
      }
      currentUrl = null
    }
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try {
        window.speechSynthesis.cancel()
      } catch {
        /* ignore */
      }
    }
    setPlaying(false)
    try {
      const pet = getVrmPet()
      if (pet && typeof pet.setTalking === 'function') pet.setTalking(false)
    } catch {
      /* ignore */
    }
  }

  return {
    beginTurn,
    enqueue,
    cancel,
    isPlaying: () => playing || queue.length > 0,
    pendingCount: () => queue.length,
  }
}
