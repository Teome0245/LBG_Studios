# Mode Appel Visio Lia — Prototype Palier 1 (Archivé / En pause)

**Date** : 2026-12-04  
**Statut** : Prototype fonctionnel déployé sur CT `.100:5174` — **mis en pause / archivé** pour reprise ultérieure.  
**Inspiration** : expérience face-à-face temps réel type Nuance Labs (`Nuplex 1.0`), transposée en **100 % local (0 €)** sur l’avatar 3D `Three-VRM` de Lia.

---

## 1. Accès & points d’entrée

- **Bouton 1-clic** : `📹 Visio` dans Compagnon (`http://192.168.0.100:5174/`) — carte `CompagnonCardVoice` (cockpit droit) et `CenterTabBar` (en-tête).
- **Route dédiée plein écran** : `http://192.168.0.100:5174/visio`.
- **Prérequis navigateur en LAN HTTP** : si Chrome bloque micro/webcam sur une origine HTTP non-HTTPS, ajouter `http://192.168.0.100:5174` dans `chrome://flags/#unsafely-treat-insecure-origin-as-secure` (ou ouvrir via l’app Desktop Electron). Le champ texte rapide en bas fonctionne sans micro.

---

## 2. Architecture implémentée

### Backend SSE (`packages/cortex/compagnon_ui/server_overlay/`)
- [`visio_stream.py`](../packages/cortex/compagnon_ui/server_overlay/visio_stream.py) + routes dans [`core.py`](../packages/cortex/compagnon_ui/server_overlay/core.py) (empaqueté via [`overlay.map`](../packages/cortex/compagnon_ui/server_overlay/overlay.map)) :
  - `GET /visio/health` : liste des candidats Ollama actifs (`.10` Turbo GPU → `.111` H24).
  - `POST /visio/warmup` : préchargement VRAM silencieux (`messages: []`) à l’ouverture de l’appel.
  - `POST /visio/stream` : vrai `stream: true` (`think: false`), prompt oral concis (1–3 phrases sans Markdown), support `image_b64` webcam avec retry automatique sans image si le fallback n’est pas vision.
  - `SentenceBuffer` : émet des événements SSE `sentence` dès la 1ʳᵉ ponctuation / clause longue pour lancer la synthèse vocale sans attendre la fin du tour.

### VRM Micro-présence (`packages/compagnon-desktop/overlay/vrm/vrm_pet.js`)
- `setVisioGaze(nx, ny, active)` : suivi du regard (`vrm.lookAt`) + rotation douce tête/cou.
- `setVisioListening(active, audioLevel)` : inclinaison curieuse + micro-hochements automatiques pendant l’écoute.
- `triggerVisioNod()` et `triggerVisioBargeIn()` : réaction visuelle immédiate sur interruption.
- Bundle reconstruit et synchronisé dans `packages/cortex/compagnon_ui/public/vrm/vrm_pet.bundle.js`.

### Frontend Audio Full-Duplex & Webcam (`packages/cortex/compagnon_ui/src/`)
- [`src/lib/visioAudio.js`](../packages/cortex/compagnon_ui/src/lib/visioAudio.js) :
  - `createVadStateMachine` + `createMicVadMonitor` : Web Audio API passe-bande `260–3400 Hz`, seuil adaptatif, sur-seuil anti-écho quand Lia parle, déclenchement `barge_in` instantané.
  - `createSentenceTtsQueue` : préchargement parallèle de la phrase `N+1` via `POST /tts` pendant que `N` joue avec visèmes VRM (`playVisemes`), fallback Web Speech API, annulation atomique par `generation` sur barge-in.
  - `shouldAttachVisionFrame` : modes `auto` (indices visuels FR), `always`, `off`.
- [`src/lib/visioCamera.js`](../packages/cortex/compagnon_ui/src/lib/visioCamera.js) : capture webcam PiP, suivi visage 100 % local sans CDN (`FaceDetector` natif ou centroïde peau/mouvement `64×48` à ~10 Hz), snapshots JPEG `512 px`.
- [`src/components/VisioCallOverlay.vue`](../packages/cortex/compagnon_ui/src/components/VisioCallOverlay.vue) & [`src/pages/VisioPage.vue`](../packages/cortex/compagnon_ui/src/pages/VisioPage.vue).

---

## 3. Validation réalisée (2026-12-04)

- `ruff check` : OK.
- `pytest` : `6/6` sur [`test_visio_stream.py`](../packages/cortex/compagnon_ui/server_overlay/tests/test_visio_stream.py) · `34/34` suite `server_overlay` · `154/154` Cortex `backend/tests`.
- `node --test` : `5/5` sur [`visioAudio.test.js`](../packages/cortex/compagnon_ui/src/lib/visioAudio.test.js) · `17/17` suite `src/lib/`.
- Build Vite : `164` modules OK · déployé sur CT `.100` (`deploy_compagnon_100.sh --smoke`, `package_sha=7277d87458c2bbae…`, `/api/visio/stream` et `/visio` HTTP 200).

---

## 4. Points à reprendre plus tard

1. **Verrouillage VRAM sur `.10` (`Ollama 0.40.19`)** : en inférence pure, la RTX 3060 sort `521 ms` prompt + `346–558 ms` génération (**< 1 s**), mais Ollama `.10` rechargeait `gemma-4-abliterated:E4b-qat` (`load_duration` ~21–32 s) entre deux appels malgré `keep_alive: "5m"`. À diagnostiquer côté Windows `.10` (contention GPU ComfyUI / `OLLAMA_KEEP_ALIVE=15m` / sélecteur de modèle léger `< 500 ms` dans l’en-tête Visio).
2. **Calibrage terrain micro & webcam** : affiner les seuils `minThreshold` / `bargeInMultiplier` et la réactivité STT en conditions réelles.
3. **Évolution Palier 2 (optionnelle)** : vrai audio-to-audio full-duplex (~250–500 ms) via Moshi/Kyutai local ou Gemini Live API branché sur le lip-sync VRM de Lia.
