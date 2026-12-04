import { computed, ref, watch } from 'vue'

const HIST_KEY = 'lbg_orch_hist_collapsed'
const INFRA_KEY = 'lbg_orch_infra_collapsed_v3'
const MONITOR_KEY = 'lbg_orch_monitor_collapsed_v3'
const COCKPIT_KEY = 'lbg_compagnon_cockpit_open_v4'
const AGENTS_LIVE_KEY = 'lbg_orch_agents_live_collapsed_v1'
const LYRA_KEY = 'lbg_orch_lyra_minimized'
const BANNER_KEY = 'lbg_orch_pilot_banner_dismissed_v2'
const OPS_METRICS_KEY = 'lbg_orch_ops_metrics_v2'
const CHARACTER_PANEL_KEY = 'lbg_compagnon_character_panel_v1'

function loadBool(key, fallback = false) {
  try {
    const v = localStorage.getItem(key)
    if (v === null) return fallback
    return v === '1' || v === 'true'
  } catch {
    return fallback
  }
}

function saveBool(key, value) {
  try {
    localStorage.setItem(key, value ? '1' : '0')
  } catch {
    /* ignore */
  }
}

const histCollapsed = ref(
  loadBool(HIST_KEY, loadBool('lbg_orch_sidebar_collapsed', false))
)
/** Cockpit Bento droit : ouvert par défaut (v4) pour l'expérience IDE Compagnon */
const cockpitOpen = ref(loadBool(COCKPIT_KEY, true))
/** Tiroirs ops secondaires : fermés par défaut */
const infraCollapsed = ref(loadBool(INFRA_KEY, true))
const monitorCollapsed = ref(loadBool(MONITOR_KEY, true))
const agentsLiveCollapsed = ref(loadBool(AGENTS_LIVE_KEY, true))
const lyraMinimized = ref(loadBool(LYRA_KEY, true))
const pilotBannerDismissed = ref(loadBool(BANNER_KEY, true))
/** CPU/RAM header — visible par défaut (v2, maquette IDE) */
const opsMetricsVisible = ref(loadBool(OPS_METRICS_KEY, true))
const characterPanelOpen = ref(loadBool(CHARACTER_PANEL_KEY, false))
const visioCallOpen = ref(false)

watch(histCollapsed, (v) => saveBool(HIST_KEY, v))
watch(cockpitOpen, (v) => saveBool(COCKPIT_KEY, v))
watch(infraCollapsed, (v) => saveBool(INFRA_KEY, v))
watch(monitorCollapsed, (v) => saveBool(MONITOR_KEY, v))
watch(agentsLiveCollapsed, (v) => saveBool(AGENTS_LIVE_KEY, v))
watch(lyraMinimized, (v) => saveBool(LYRA_KEY, v))
watch(pilotBannerDismissed, (v) => saveBool(BANNER_KEY, v))
watch(opsMetricsVisible, (v) => saveBool(OPS_METRICS_KEY, v))
watch(characterPanelOpen, (v) => saveBool(CHARACTER_PANEL_KEY, v))

export function useLayout() {
  const toggleHist = () => {
    histCollapsed.value = !histCollapsed.value
  }
  const toggleCockpit = () => {
    cockpitOpen.value = !cockpitOpen.value
  }
  const toggleInfra = () => {
    infraCollapsed.value = !infraCollapsed.value
  }
  const toggleMonitor = () => {
    monitorCollapsed.value = !monitorCollapsed.value
  }
  const toggleAgentsLive = () => {
    agentsLiveCollapsed.value = !agentsLiveCollapsed.value
  }
  const toggleLyra = () => {
    lyraMinimized.value = !lyraMinimized.value
  }
  const dismissPilotBanner = () => {
    pilotBannerDismissed.value = true
  }
  const toggleOpsMetrics = () => {
    opsMetricsVisible.value = !opsMetricsVisible.value
  }
  const toggleCharacterPanel = () => {
    characterPanelOpen.value = !characterPanelOpen.value
  }
  const closeCharacterPanel = () => {
    characterPanelOpen.value = false
  }
  const openVisioCall = () => {
    visioCallOpen.value = true
  }
  const closeVisioCall = () => {
    visioCallOpen.value = false
  }
  const toggleVisioCall = () => {
    visioCallOpen.value = !visioCallOpen.value
  }

  /** Alias rétrocompat */
  const leftCollapsed = histCollapsed
  const rightCollapsed = computed(() => !cockpitOpen.value)
  const toggleLeft = toggleHist
  const toggleRight = toggleCockpit

  const chatInputOffsetClass = computed(() => {
    const left = histCollapsed.value ? 'sm:left-0' : 'sm:left-60'
    return `left-0 ${left} right-0`
  })

  return {
    histCollapsed,
    cockpitOpen,
    infraCollapsed,
    monitorCollapsed,
    agentsLiveCollapsed,
    lyraMinimized,
    pilotBannerDismissed,
    opsMetricsVisible,
    characterPanelOpen,
    visioCallOpen,
    toggleHist,
    toggleCockpit,
    toggleInfra,
    toggleMonitor,
    toggleAgentsLive,
    toggleLyra,
    dismissPilotBanner,
    toggleOpsMetrics,
    toggleCharacterPanel,
    closeCharacterPanel,
    openVisioCall,
    closeVisioCall,
    toggleVisioCall,
    leftCollapsed,
    rightCollapsed,
    toggleLeft,
    toggleRight,
    chatInputOffsetClass,
  }
}
