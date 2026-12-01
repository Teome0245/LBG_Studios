<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { PILOT_BASE } from '../lib/pilotLinks.js'

const canvasRef = ref(null)
const nodeCount = ref(0)
const hoveredLabel = ref('')
const isLive = ref(false)

const topologyUrl = `${PILOT_BASE}#/topology`

const PALETTE = {
  organism: '#2dd4bf',
  machine: '#38bdf8',
  service: '#818cf8',
  planet: '#f59e0b',
  city: '#fb7185',
  faction: '#c084fc',
  npc: '#34d399',
  mechanic: '#a78bfa',
  location: '#f472b6',
  default: '#60a5fa',
}

let nodes = []
let edges = []
let animId = null
let resizeObs = null

function seedFallbackGraph() {
  const types = ['organism', 'machine', 'service', 'planet', 'city', 'faction', 'npc', 'mechanic', 'location']
  const fakeNodes = []
  for (let i = 0; i < 42; i++) {
    const isGladys = i < 14
    const angle = (i / (isGladys ? 14 : 28)) * Math.PI * 2
    const rad = isGladys ? 16 + (i % 3) * 11 : 22 + (i % 4) * 11
    const cy = isGladys ? 0.3 : 0.68
    fakeNodes.push({
      id: `n_${i}`,
      title: isGladys ? `Gladys · #${i + 1}` : `Scrapaltaï · #${i + 1}`,
      type: types[i % types.length],
      nx: 0.5 + Math.cos(angle) * (rad / 110),
      ny: cy + Math.sin(angle) * (rad / 120),
      r: i === 0 || i === 14 ? 4.5 : 2.3 + (i % 3) * 0.6,
      phase: Math.random() * Math.PI * 2,
    })
  }
  nodes = fakeNodes
  edges = []
  for (let i = 1; i < 14; i++) edges.push([0, i])
  for (let i = 15; i < 42; i++) edges.push([14, i])
  edges.push([0, 14])
  nodeCount.value = nodes.length
}

async function fetchTopology() {
  try {
    const resp = await fetch('/api/pilot/topology', { signal: AbortSignal.timeout(4500) })
    if (!resp.ok) throw new Error('status')
    const data = await resp.json()
    const rawNodes = data?.nodes || {}
    const keys = Object.keys(rawNodes)
    if (!keys.length) throw new Error('empty')

    const gladysKeys = keys.filter((k) => {
      const n = rawNodes[k]
      return n.domain === 'gladys' || n.type === 'organism' || n.type === 'machine' || n.type === 'service'
    })
    const mmoKeys = keys.filter((k) => !gladysKeys.includes(k))

    const idxMap = new Map()
    const built = []

    const placeCluster = (list, centerY, spreadX, spreadY) => {
      const total = list.length || 1
      list.forEach((k, i) => {
        const n = rawNodes[k]
        const isAnchor = n.type === 'organism' || n.type === 'planet'
        const angle = (i / total) * Math.PI * 2 + (i % 3) * 0.3
        const ring = isAnchor ? 0 : 0.12 + ((i * 7) % 10) * 0.025
        idxMap.set(k, built.length)
        built.push({
          id: n.id || k,
          title: n.title || k,
          type: n.type || 'default',
          nx: 0.5 + Math.cos(angle) * ring * spreadX,
          ny: centerY + Math.sin(angle) * ring * spreadY,
          r: isAnchor ? 4.8 : n.type === 'city' || n.type === 'machine' ? 3.5 : 2.4,
          phase: (i * 0.618) % (Math.PI * 2),
        })
      })
    }

    placeCluster(gladysKeys, 0.27, 0.95, 0.62)
    placeCluster(mmoKeys, 0.68, 1.05, 0.85)

    const builtEdges = []
    const rawEdges = Array.isArray(data?.edges) ? data.edges : []
    for (const e of rawEdges) {
      const s = idxMap.get(e.source)
      const t = idxMap.get(e.target)
      if (s !== undefined && t !== undefined) builtEdges.push([s, t])
    }
    if (!builtEdges.length) {
      keys.forEach((k) => {
        const s = idxMap.get(k)
        const links = rawNodes[k]?.links_to || []
        for (const target of links) {
          const t = idxMap.get(target)
          if (s !== undefined && t !== undefined && s !== t) builtEdges.push([s, t])
        }
      })
    }

    nodes = built
    edges = builtEdges.slice(0, 220)
    nodeCount.value = nodes.length
    isLive.value = true
  } catch {
    seedFallbackGraph()
    isLive.value = false
  }
}

function drawFrame(ts) {
  const canvas = canvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const w = canvas.width
  const h = canvas.height
  const t = ts * 0.0008

  ctx.clearRect(0, 0, w, h)

  // Subtle radial glow behind both clusters
  const g1 = ctx.createRadialGradient(w * 0.5, h * 0.28, 2, w * 0.5, h * 0.28, w * 0.36)
  g1.addColorStop(0, 'rgba(45, 212, 191, 0.14)')
  g1.addColorStop(1, 'transparent')
  ctx.fillStyle = g1
  ctx.fillRect(0, 0, w, h)

  const g2 = ctx.createRadialGradient(w * 0.5, h * 0.68, 2, w * 0.5, h * 0.68, w * 0.42)
  g2.addColorStop(0, 'rgba(139, 92, 246, 0.14)')
  g2.addColorStop(1, 'transparent')
  ctx.fillStyle = g2
  ctx.fillRect(0, 0, w, h)

  // Edges
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)'
  ctx.lineWidth = 0.7
  ctx.beginPath()
  for (let i = 0; i < edges.length; i++) {
    const a = nodes[edges[i][0]]
    const b = nodes[edges[i][1]]
    if (!a || !b) continue
    const ax = a.nx * w + Math.cos(t + a.phase) * 1.4
    const ay = a.ny * h + Math.sin(t + a.phase) * 1.4
    const bx = b.nx * w + Math.cos(t + b.phase) * 1.4
    const by = b.ny * h + Math.sin(t + b.phase) * 1.4
    ctx.moveTo(ax, ay)
    ctx.lineTo(bx, by)
  }
  ctx.stroke()

  // Nodes
  for (let i = 0; i < nodes.length; i++) {
    const n = nodes[i]
    const x = n.nx * w + Math.cos(t + n.phase) * 1.4
    const y = n.ny * h + Math.sin(t + n.phase) * 1.4
    const color = PALETTE[n.type] || PALETTE.default
    ctx.beginPath()
    ctx.arc(x, y, n.r, 0, Math.PI * 2)
    ctx.fillStyle = color
    ctx.fill()
  }

  animId = requestAnimationFrame(drawFrame)
}

function onMouseMove(ev) {
  const canvas = canvasRef.value
  if (!canvas || !nodes.length) return
  const rect = canvas.getBoundingClientRect()
  const mx = ev.clientX - rect.left
  const my = ev.clientY - rect.top
  let closest = null
  let best = 14
  for (const n of nodes) {
    const dx = n.nx * rect.width - mx
    const dy = n.ny * rect.height - my
    const d = Math.hypot(dx, dy)
    if (d < best) {
      best = d
      closest = n
    }
  }
  hoveredLabel.value = closest ? closest.title : ''
}

function onMouseLeave() {
  hoveredLabel.value = ''
}

function resizeCanvas() {
  const canvas = canvasRef.value
  if (!canvas || !canvas.parentElement) return
  const rect = canvas.parentElement.getBoundingClientRect()
  canvas.width = Math.max(180, Math.floor(rect.width))
  canvas.height = Math.max(120, Math.floor(rect.height))
}

onMounted(async () => {
  resizeCanvas()
  await fetchTopology()
  if (canvasRef.value?.parentElement) {
    resizeObs = new ResizeObserver(() => resizeCanvas())
    resizeObs.observe(canvasRef.value.parentElement)
  }
  animId = requestAnimationFrame(drawFrame)
})

onUnmounted(() => {
  if (animId) cancelAnimationFrame(animId)
  if (resizeObs) resizeObs.disconnect()
})
</script>

<template>
  <div class="mx-2.5 mb-2 rounded-xl border border-white/8 bg-[#070d18] overflow-hidden shadow-lg flex flex-col">
    <!-- Mini top bar façon fenêtre Topologie -->
    <div class="px-2.5 py-1.5 bg-[#0c1426] border-b border-white/8 flex items-center justify-between text-[10px]">
      <span class="flex items-center gap-1.5 font-semibold text-slate-300">
        <span class="h-1.5 w-1.5 rounded-full" :class="isLive ? 'bg-teal-400 animate-pulse' : 'bg-slate-500'"></span>
        <span>Topologie</span>
        <span class="text-[9px] font-mono text-slate-500">{{ nodeCount }}</span>
      </span>
      <a
        :href="topologyUrl"
        target="_blank"
        rel="noopener noreferrer"
        class="text-slate-400 hover:text-teal-300 transition-colors font-mono text-[10px] px-1"
        title="Ouvrir la Topologie Second Brain en plein écran"
      >
        ↗
      </a>
    </div>

    <!-- Canvas live constellation -->
    <a
      :href="topologyUrl"
      target="_blank"
      rel="noopener noreferrer"
      class="relative h-36 w-full block cursor-pointer group"
      title="Cliquer pour explorer la topologie complète"
      @mousemove="onMouseMove"
      @mouseleave="onMouseLeave"
    >
      <canvas ref="canvasRef" class="w-full h-full block"></canvas>
      <div
        v-if="hoveredLabel"
        class="absolute bottom-1.5 left-1.5 right-1.5 px-2 py-0.5 rounded bg-slate-950/90 border border-teal-500/30 text-[9px] text-teal-200 truncate pointer-events-none"
      >
        {{ hoveredLabel }}
      </div>
    </a>
  </div>
</template>
