import { describe, it } from 'node:test'
import assert from 'node:assert/strict'

import {
  shouldAttachVisionFrame,
  createVadStateMachine,
  createSentenceTtsQueue,
} from './visioAudio.js'

describe('visioAudio — shouldAttachVisionFrame', () => {
  it('respecte off et always', () => {
    assert.equal(shouldAttachVisionFrame('regarde ça', 'off'), false)
    assert.equal(shouldAttachVisionFrame('quelle heure est-il ?', 'always'), true)
  })

  it('détecte les intentions visuelles en mode auto', () => {
    assert.equal(shouldAttachVisionFrame('Regarde ce que je tiens dans ma main', 'auto'), true)
    assert.equal(shouldAttachVisionFrame('Tu vois mon bureau derrière moi ?', 'auto'), true)
    assert.equal(shouldAttachVisionFrame('Comment fonctionne SQLite WAL ?', 'auto'), false)
  })
})

describe('visioAudio — createVadStateMachine', () => {
  it('déclenche speech_start puis speech_end après hangover', () => {
    const vad = createVadStateMachine({
      minThreshold: 0.02,
      speechStartMs: 100,
      silenceEndMs: 500,
    })

    // Calibrage silence
    assert.equal(vad.step(0.005, 0).event, null)
    assert.equal(vad.step(0.006, 50).event, null)

    // Parole soutenue
    assert.equal(vad.step(0.08, 100).event, null)
    const start = vad.step(0.09, 220)
    assert.equal(start.event, 'speech_start')
    assert.equal(start.speaking, true)

    // Pause courte < hangover : reste en parole
    assert.equal(vad.step(0.004, 400).speaking, true)
    // Pause > hangover : speech_end
    const end = vad.step(0.004, 800)
    assert.equal(end.event, 'speech_end')
    assert.equal(end.speaking, false)
  })

  it('filtre un faible écho mais déclenche barge_in sur vraie interruption', () => {
    const vad = createVadStateMachine({
      minThreshold: 0.02,
      bargeInMultiplier: 2.0,
      bargeInMs: 200,
    })

    // Niveau 0.032 < 0.04 (seuil barge-in) → ignoré
    assert.equal(vad.step(0.032, 100, { assistantSpeaking: true }).event, null)
    assert.equal(vad.step(0.032, 400, { assistantSpeaking: true }).event, null)

    // Vraie voix utilisateur 0.12 soutenue > 200 ms → barge_in
    assert.equal(vad.step(0.12, 500, { assistantSpeaking: true }).event, null)
    const b = vad.step(0.12, 720, { assistantSpeaking: true })
    assert.equal(b.event, 'barge_in')
    assert.equal(b.speaking, true)
  })
})

describe('visioAudio — createSentenceTtsQueue', () => {
  it('joue les phrases dans l ordre et supporte cancel() sur barge-in', async () => {
    const played = []
    let releaseFirst = null
    const q = createSentenceTtsQueue({
      fetchAudioBlob: async (text) => ({ fakeBlob: text }),
      playAudioBlob: async (blob) => {
        played.push(blob.fakeBlob)
        if (played.length === 1) {
          await new Promise((r) => {
            releaseFirst = r
          })
        }
      },
      getVrmPet: () => null,
    })

    q.beginTurn()
    q.enqueue('Première phrase.')
    q.enqueue('Deuxième phrase qui doit être annulée.')

    // Attendre que la 1re phrase démarre
    await new Promise((r) => setTimeout(r, 20))
    assert.deepEqual(played, ['Première phrase.'])

    // Barge-in : annule la file avant la 2e phrase
    q.cancel()
    releaseFirst?.()
    await new Promise((r) => setTimeout(r, 20))

    assert.deepEqual(played, ['Première phrase.'])
    assert.equal(q.isPlaying(), false)
  })
})
