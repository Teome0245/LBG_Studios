/**
 * visioCamera.js — Capture Webcam locale, suivi visage léger (sans CDN) & snapshots Vision.
 *
 * - Utilise `window.FaceDetector` (natif Chromium) si présent.
 * - Fallback 100 % local sur centroïde peau/mouvement 64×48 (< 0.5 ms/frame, 10 Hz)
 *   pour piloter le regard de Lia (`vrm.setVisioGaze(nx, ny, true)`).
 * - Exporte `captureSnapshotBase64()` en JPEG léger (512 px max) pour `/visio/stream`.
 */

const TRACK_W = 64
const TRACK_H = 48

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v))
}

/**
 * Estime un centroïde visage approché (nx, ny) ∈ [-1, 1] depuis un buffer RGBA 64×48
 * en combinant détecteur de teinte peau YCbCr + mouvement léger entre frames.
 */
function estimateCentroidFromRgba(rgba, prevLuma, width, height) {
  let sumX = 0
  let sumY = 0
  let sumW = 0
  const nextLuma = new Uint8Array(width * height)

  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const idx = (y * width + x) * 4
      const r = rgba[idx]
      const g = rgba[idx + 1]
      const b = rgba[idx + 2]

      const yVal = 0.299 * r + 0.587 * g + 0.114 * b
      const cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
      const cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
      const pIdx = y * width + x
      nextLuma[pIdx] = yVal

      const isSkin = yVal > 45 && cb >= 77 && cb <= 129 && cr >= 131 && cr <= 176
      const motion = prevLuma ? Math.abs(yVal - prevLuma[pIdx]) : 0
      let w = 0
      if (isSkin) w += 1.0
      if (motion > 14) w += Math.min(2.2, motion / 24)

      // Pondération douce vers la moitié haute/centrale (tête en visio)
      if (w > 0) {
        const centerBias = 1.0 - Math.abs(x / width - 0.5) * 0.4
        const topBias = y < height * 0.78 ? 1.15 : 0.6
        const totalW = w * centerBias * topBias
        sumX += x * totalW
        sumY += y * totalW
        sumW += totalW
      }
    }
  }

  if (sumW < 20) {
    return { found: false, nx: 0, ny: 0, nextLuma }
  }
  const cx = sumX / sumW / width
  const cy = sumY / sumW / height
  // Miroir horizontal : si tu bouges à droite sur ton retour miroir, Lia regarde vers toi
  const nx = clamp((0.5 - cx) * 2.2, -1, 1)
  const ny = clamp((0.44 - cy) * 2.1, -1, 1)
  return { found: true, nx, ny, nextLuma }
}

/**
 * Contrôleur Webcam + Tracking regard 100 % local.
 *
 * @param {Object} [opts]
 * @param {(gaze: { nx: number, ny: number, found: boolean, method: string }) => void} [opts.onGaze]
 * @param {number} [opts.trackIntervalMs=110]
 */
export function createVisioCameraController(opts = {}) {
  const trackIntervalMs = opts.trackIntervalMs ?? 110

  let stream = null
  let videoEl = null
  let trackTimer = null
  let trackCanvas = null
  let trackCtx = null
  let snapCanvas = null
  let snapCtx = null
  let prevLuma = null
  let faceDetector = null
  let smoothNx = 0
  let smoothNy = 0
  let active = false
  let busy = false

  if (typeof window !== 'undefined' && typeof window.FaceDetector === 'function') {
    try {
      faceDetector = new window.FaceDetector({ fastMode: true, maxDetectedFaces: 1 })
    } catch {
      faceDetector = null
    }
  }

  async function tickTrack() {
    if (!active || busy || !videoEl || videoEl.readyState < 2) return
    busy = true
    try {
      let found = false
      let rawNx = 0
      let rawNy = 0
      let method = 'centroid'

      if (faceDetector) {
        try {
          const faces = await faceDetector.detect(videoEl)
          if (faces && faces.length > 0) {
            const box = faces[0].boundingBox
            const vw = Math.max(1, videoEl.videoWidth)
            const vh = Math.max(1, videoEl.videoHeight)
            const cx = (box.x + box.width * 0.5) / vw
            const cy = (box.y + box.height * 0.42) / vh
            rawNx = clamp((0.5 - cx) * 2.1, -1, 1)
            rawNy = clamp((0.46 - cy) * 2.1, -1, 1)
            found = true
            method = 'face_detector'
          }
        } catch {
          faceDetector = null
        }
      }

      if (!found) {
        if (!trackCanvas) {
          trackCanvas = document.createElement('canvas')
          trackCanvas.width = TRACK_W
          trackCanvas.height = TRACK_H
          trackCtx = trackCanvas.getContext('2d', { willReadFrequently: true })
        }
        if (trackCtx) {
          trackCtx.drawImage(videoEl, 0, 0, TRACK_W, TRACK_H)
          const img = trackCtx.getImageData(0, 0, TRACK_W, TRACK_H)
          const est = estimateCentroidFromRgba(img.data, prevLuma, TRACK_W, TRACK_H)
          prevLuma = est.nextLuma
          found = est.found
          rawNx = est.nx
          rawNy = est.ny
        }
      }

      const alpha = found ? 0.28 : 0.08
      smoothNx += ((found ? rawNx : 0) - smoothNx) * alpha
      smoothNy += ((found ? rawNy : 0) - smoothNy) * alpha

      if (opts.onGaze) {
        opts.onGaze({
          nx: Number(smoothNx.toFixed(3)),
          ny: Number(smoothNy.toFixed(3)),
          found,
          method,
        })
      }
    } finally {
      busy = false
    }
  }

  async function start(targetVideoEl) {
    if (active && stream) return { ok: true }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      return {
        ok: false,
        error: 'camera_unavailable',
        hint: 'Webcam indisponible (origine HTTP non sécurisée ou navigateur non supporté).',
      }
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 480 },
          height: { ideal: 360 },
          facingMode: 'user',
        },
        audio: false,
      })
      videoEl = targetVideoEl || document.createElement('video')
      videoEl.srcObject = stream
      videoEl.muted = true
      videoEl.playsInline = true
      await videoEl.play().catch(() => {})

      active = true
      prevLuma = null
      trackTimer = setInterval(() => {
        void tickTrack()
      }, trackIntervalMs)
      return { ok: true }
    } catch (e) {
      stop()
      return {
        ok: false,
        error: e?.name || 'camera_denied',
        hint: String(e?.message || e).slice(0, 140),
      }
    }
  }

  function captureSnapshotBase64({ maxWidth = 512, quality = 0.72 } = {}) {
    if (!active || !videoEl || videoEl.readyState < 2 || !videoEl.videoWidth) {
      return null
    }
    const vw = videoEl.videoWidth
    const vh = videoEl.videoHeight
    const scale = Math.min(1, maxWidth / vw)
    const w = Math.max(64, Math.round(vw * scale))
    const h = Math.max(48, Math.round(vh * scale))
    if (!snapCanvas) {
      snapCanvas = document.createElement('canvas')
      snapCtx = snapCanvas.getContext('2d')
    }
    if (!snapCtx) return null
    snapCanvas.width = w
    snapCanvas.height = h
    snapCtx.drawImage(videoEl, 0, 0, w, h)
    const dataUrl = snapCanvas.toDataURL('image/jpeg', quality)
    const idx = dataUrl.indexOf(',')
    return idx >= 0 ? dataUrl.slice(idx + 1) : dataUrl
  }

  function stop() {
    active = false
    if (trackTimer) {
      clearInterval(trackTimer)
      trackTimer = null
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
    if (videoEl) {
      try {
        videoEl.srcObject = null
      } catch {
        /* ignore */
      }
    }
    prevLuma = null
    smoothNx = 0
    smoothNy = 0
  }

  return {
    start,
    stop,
    captureSnapshotBase64,
    isActive: () => active,
  }
}
