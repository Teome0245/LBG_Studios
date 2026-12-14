/**
 * Topology Graph — Second Brain & Knowledge Explorer (LBG Studios)
 * Inspiré du visual web crawler, d'Obsidian Second Brain et du graphe de connaissances.
 * Cartographie à la fois l'Organisme Gladys (Infra, Cerveau, Services, Connaissances)
 * et le Monde Virtuel MMO (Scrapaltai, Villes, PNJ, Factions, Bots Live).
 */

(function () {
  let canvas, ctx;
  let animId = null;
  let nodes = [];
  let edges = [];
  let nodeMap = {};
  let selectedNode = null;
  let hoveredNode = null;
  let activeFilter = "all";
  let currentDomain = "all";

  // Transform (pan & zoom)
  let transform = { x: 0, y: 0, k: 1 };
  let isDragging = false;
  let dragNode = null;
  let lastMouse = { x: 0, y: 0 };

  // Spider pulse animation packets
  let packets = [];
  // Nuage orbital léger des 310+ PNJ live autour des 8 villes (toggle ON/OFF, 60 fps)
  let showLiveCrowd = false;
  let crowdDots = [];
  let hoveredCrowdDot = null;

  const COLOR_PALETTE = {
    // Organisme Gladys
    organism: { main: "#8b5cf6", glow: "rgba(139, 92, 246, 0.6)", radius: 26, label: "Organisme Global" },
    incarnation: { main: "#f43f5e", glow: "rgba(244, 63, 94, 0.6)", radius: 23, label: "Incarnation 3D" },
    machine: { main: "#3b82f6", glow: "rgba(59, 130, 246, 0.5)", radius: 21, label: "Machine / Infra" },
    service: { main: "#0ea5e9", glow: "rgba(14, 165, 233, 0.5)", radius: 18, label: "Service / Port" },
    agent: { main: "#10b981", glow: "rgba(16, 185, 129, 0.5)", radius: 18, label: "Agent / Worker" },
    domain: { main: "#14b8a6", glow: "rgba(20, 184, 166, 0.6)", radius: 18, label: "Silo Connaissance" },
    skill: { main: "#ec4899", glow: "rgba(236, 72, 153, 0.6)", radius: 17, label: "Skill Gladys" },
    knowledge: { main: "#eab308", glow: "rgba(234, 179, 8, 0.5)", radius: 17, label: "Second Brain" },

    // MMO Scrapaltai & Lore
    planet: { main: "#f59e0b", glow: "rgba(245, 158, 11, 0.4)", radius: 24, label: "Planète" },
    city: { main: "#ec4899", glow: "rgba(236, 72, 153, 0.4)", radius: 21, label: "Ville / Lieu" },
    npc: { main: "#10b981", glow: "rgba(16, 185, 129, 0.4)", radius: 18, label: "PNJ" },
    faction: { main: "#a855f7", glow: "rgba(168, 85, 247, 0.4)", radius: 20, label: "Faction" },
    mechanic: { main: "#06b6d4", glow: "rgba(6, 182, 212, 0.4)", radius: 16, label: "Mécanique" },
    bot: { main: "#38bdf8", glow: "rgba(56, 189, 248, 0.7)", radius: 17, label: "Joueur IA (Live)" },

    default: { main: "#94a3b8", glow: "rgba(148, 163, 184, 0.3)", radius: 15, label: "Document" },
  };

  async function loadTopologyData() {
    const url = currentDomain === "all" ? "/v1/pilot/topology" : `/v1/pilot/topology?domain=${currentDomain}`;
    try {
      const resp = await fetch(url).catch(() => null);
      if (resp && resp.ok) return await resp.json();
    } catch (_) {}

    try {
      const resp2 = await fetch("assets/topology_data.json");
      if (resp2.ok) return await resp2.json();
    } catch (_) {}

    return null;
  }

  function initGraphData(data) {
    if (!data || !data.nodes) return;
    nodes = [];
    nodeMap = {};
    edges = [];

    const rawNodes = data.nodes;
    const rawEdges = data.edges || [];

    const width = canvas.width || 1200;
    const height = canvas.height || 800;
    const nodeKeys = Object.keys(rawNodes);

    const isDual = currentDomain === "all";
    const northY = height / 2 - 270;
    const southY = height / 2 + 270;
    const goldenAngle = 2.399963229728653;

    let gladysIdx = 0;
    let mmoIdx = 0;

    // Positionnement bi-polaire aéré en spirale d'or : Gladys au Nord, MMO Scrapaltai au Sud
    nodeKeys.forEach((key) => {
      const n = rawNodes[key];
      const isGladys =
        n.domain === "gladys" ||
        n.type === "organism" ||
        n.type === "machine" ||
        n.type === "service";

      let initX = width / 2;
      let initY = height / 2;

      if (isDual) {
        if (isGladys) {
          if (n.type === "organism") {
            initX = width / 2;
            initY = northY;
          } else {
            const angle = gladysIdx * goldenAngle;
            const dist = 80 + Math.sqrt(gladysIdx + 1) * 42;
            initX = width / 2 + Math.cos(angle) * dist * 1.3;
            initY = northY + Math.sin(angle) * dist * 0.65;
          }
          gladysIdx++;
        } else {
          if (n.type === "planet") {
            initX = width / 2;
            initY = southY;
          } else {
            const angle = mmoIdx * goldenAngle;
            const dist = 90 + Math.sqrt(mmoIdx + 1) * 46;
            initX = width / 2 + Math.cos(angle) * dist * 1.32;
            initY = southY + Math.sin(angle) * dist * 0.7;
          }
          mmoIdx++;
        }
      } else {
        if (n.type === "organism" || n.type === "planet") {
          initX = width / 2;
          initY = height / 2;
        } else {
          const angle = gladysIdx * goldenAngle;
          const dist = 90 + Math.sqrt(gladysIdx + 1) * 48;
          initX = width / 2 + Math.cos(angle) * dist * 1.25;
          initY = height / 2 + Math.sin(angle) * dist * 0.78;
        }
        gladysIdx++;
      }

      const nodeObj = {
        id: n.id || key,
        title: n.title || key,
        type: n.type || "default",
        domain: n.domain || (isGladys ? "gladys" : "mmo"),
        path: n.path || "",
        desc: n.desc || "",
        zone: n.zone || "",
        phase: n.phase,
        llm_model: n.llm_model,
        llm_tier: n.llm_tier,
        llm_host: n.llm_host,
        memory_stream: n.memory_stream,
        host: n.host || "",
        probe_port: n.probe_port,
        role: n.role || "",
        status: n.status || (n.is_live ? "online" : "offline"),
        links_to: n.links_to || [],
        play_mode: n.play_mode,
        goal: n.goal,
        quest_id: n.quest_id,
        pos: n.pos,
        linked_studio: n.linked_studio,
        settlement_slug: n.settlement_slug,
        npc_count: n.npc_count,
        population_cap: n.population_cap,
        building_count: n.building_count,
        buildings_by_type: n.buildings_by_type,
        buildings_list: n.buildings_list || [],
        anchors: n.anchors || [],
        residents_sample: n.residents_sample || [],
        trails_count: n.trails_count,
        trails_by_type: n.trails_by_type,
        world_game_day: n.world_game_day,
        live_badge: n.live_badge || "",
        is_live: Boolean(n.is_live),
        x: initX,
        y: initY,
        vx: 0,
        vy: 0,
        radius: (COLOR_PALETTE[n.type] || COLOR_PALETTE.default).radius,
      };
      nodes.push(nodeObj);
      nodeMap[nodeObj.id] = nodeObj;
    });

    rawEdges.forEach((e) => {
      if (nodeMap[e.source] && nodeMap[e.target]) {
        edges.push({
          source: nodeMap[e.source],
          target: nodeMap[e.target],
          relation: e.relation || "",
        });
      }
    });

    // Calcul immédiat des masses et connectivités
    computeNodePhysics();
    rebuildCrowdDots();

    // Pré-stabilisation rapide (60 pas) + cadrage auto pour éviter l'effet pelote au chargement
    for (let step = 0; step < 60; step++) {
      simulate();
    }
    autoFitView();

    // Statistiques d'en-tête
    updateHeaderStats(data);
  }

  function computeNodePhysics() {
    nodes.forEach((n) => {
      n.degree = 0;
    });
    edges.forEach((e) => {
      e.source.degree = (e.source.degree || 0) + 1;
      e.target.degree = (e.target.degree || 0) + 1;
    });
    nodes.forEach((n) => {
      let baseMass = 1.0;
      if (n.type === "planet") baseMass = 6.0; // Ancre planétaire Scrapaltai
      else if (n.type === "organism") baseMass = 5.0; // Ancre organisme Gladys
      else if (n.type === "city") baseMass = 2.5; // Lost Heaven, etc.
      else if (n.type === "machine") baseMass = 2.0;
      n.mass = baseMass + Math.sqrt(n.degree || 1) * 0.5;
    });
  }

  function updateGraphData(data) {
    if (!data || !data.nodes) return;
    const rawNodes = data.nodes;
    const rawEdges = data.edges || [];

    const isDual = currentDomain === "all";
    const northY = (canvas.height || 800) / 2 - 270;
    const southY = (canvas.height || 800) / 2 + 270;

    Object.keys(rawNodes).forEach((key) => {
      const n = rawNodes[key];
      if (nodeMap[key]) {
        Object.assign(nodeMap[key], {
          play_mode: n.play_mode,
          goal: n.goal,
          quest_id: n.quest_id,
          pos: n.pos,
          linked_studio: n.linked_studio,
          settlement_slug: n.settlement_slug,
          npc_count: n.npc_count,
          population_cap: n.population_cap,
          building_count: n.building_count,
          buildings_by_type: n.buildings_by_type,
          buildings_list: n.buildings_list || nodeMap[key].buildings_list || [],
          anchors: n.anchors || nodeMap[key].anchors || [],
          residents_sample: n.residents_sample || nodeMap[key].residents_sample || [],
          trails_count: n.trails_count,
          trails_by_type: n.trails_by_type,
          world_game_day: n.world_game_day,
          live_badge: n.live_badge || nodeMap[key].live_badge || "",
          is_live: Boolean(n.is_live),
          status: n.status || (n.is_live ? "online" : "offline"),
          desc: n.desc || nodeMap[key].desc,
          links_to: n.links_to || nodeMap[key].links_to,
        });
      } else {
        const isGladys =
          n.domain === "gladys" ||
          n.type === "organism" ||
          n.type === "machine" ||
          n.type === "service";
        const targetCenterY = isDual
          ? isGladys
            ? northY
            : southY
          : (canvas.height || 800) / 2;
        const angle = Math.random() * 2 * Math.PI;
        const dist = 220 + Math.random() * 160;
        const nodeObj = {
          id: n.id || key,
          title: n.title || key,
          type: n.type || "default",
          domain: n.domain || (isGladys ? "gladys" : "mmo"),
          path: n.path || "",
          desc: n.desc || "",
          zone: n.zone || "",
          host: n.host || "",
          probe_port: n.probe_port,
          role: n.role || "",
          status: n.status || (n.is_live ? "online" : "offline"),
          links_to: n.links_to || [],
          play_mode: n.play_mode,
          goal: n.goal,
          quest_id: n.quest_id,
          pos: n.pos,
          linked_studio: n.linked_studio,
          settlement_slug: n.settlement_slug,
          npc_count: n.npc_count,
          population_cap: n.population_cap,
          building_count: n.building_count,
          buildings_by_type: n.buildings_by_type,
          buildings_list: n.buildings_list || nodeMap[key].buildings_list || [],
          anchors: n.anchors || nodeMap[key].anchors || [],
          residents_sample: n.residents_sample || nodeMap[key].residents_sample || [],
          trails_count: n.trails_count,
          trails_by_type: n.trails_by_type,
          world_game_day: n.world_game_day,
          live_badge: n.live_badge || "",
          is_live: Boolean(n.is_live),
          x: (canvas.width || 1200) / 2 + Math.cos(angle) * dist,
          y: targetCenterY + Math.sin(angle) * dist,
          vx: 0,
          vy: 0,
          radius: (COLOR_PALETTE[n.type] || COLOR_PALETTE.default).radius,
        };
        nodes.push(nodeObj);
        nodeMap[nodeObj.id] = nodeObj;
      }
    });

    edges = [];
    rawEdges.forEach((e) => {
      if (nodeMap[e.source] && nodeMap[e.target]) {
        edges.push({
          source: nodeMap[e.source],
          target: nodeMap[e.target],
          relation: e.relation || "",
        });
      }
    });

    computeNodePhysics();
    rebuildCrowdDots();
    updateHeaderStats(data);

    // Refresh drawer if selected node is live
    if (selectedNode && nodeMap[selectedNode.id]) {
      showDetails(nodeMap[selectedNode.id]);
    }
  }

  function updateHeaderStats(data) {
    const elNodes = document.getElementById("topo-stat-nodes");
    const elEdges = document.getElementById("topo-stat-edges");
    const elBots = document.getElementById("topo-stat-bots");
    const elGladys = document.getElementById("topo-stat-gladys");

    // Auto-injection des compteurs PNJ / Bâtiments / Pistes si index.html est en cache navigateur/Electron
    const statsBar = elBots ? elBots.closest(".topology-stats") : null;
    if (statsBar && !document.getElementById("topo-stat-npcs")) {
      const anchor = document.getElementById("topo-domain-indicator");
      const mkSpan = (label, id, color) => {
        const sp = document.createElement("span");
        sp.innerHTML = `${label} : <strong id="${id}" style="color:${color};">0</strong>`;
        return sp;
      };
      const items = [
        mkSpan("PNJ Live", "topo-stat-npcs", "#34d399"),
        mkSpan("Bâtiments", "topo-stat-buildings", "#f472b6"),
        mkSpan("Pistes", "topo-stat-trails", "#f59e0b"),
      ];
      items.forEach((el) => {
        if (anchor && anchor.parentNode === statsBar) statsBar.insertBefore(el, anchor);
        else statsBar.appendChild(el);
      });
    }

    const elNpcs = document.getElementById("topo-stat-npcs");
    const elBuildings = document.getElementById("topo-stat-buildings");
    const elTrails = document.getElementById("topo-stat-trails");

    if (elNodes) elNodes.textContent = nodes.length;
    if (elEdges) elEdges.textContent = edges.length;
    if (elBots) elBots.textContent = data.live_bots_count || 0;
    if (elGladys) {
      const liveG = data.live_gladys_count !== undefined ? data.live_gladys_count : "—";
      const totG = data.total_gladys_services !== undefined ? data.total_gladys_services : 7;
      elGladys.textContent = `${liveG}/${totG}`;
    }
    if (elNpcs) {
      const npcs = data.live_npcs_count || 0;
      const cap = data.population_cap || 0;
      const day = data.world_game_day || 0;
      elNpcs.textContent = cap > 0 ? `${npcs}/${cap}${day ? ` (J${day})` : ""}` : String(npcs);
    }
    if (elBuildings) elBuildings.textContent = data.live_buildings_count || 0;
    if (elTrails) elTrails.textContent = data.live_trails_count || 0;

    // Auto-injection / mise à jour du bouton toggle « Déplier PNJ » (même si index.html en cache)
    let btnCrowd = document.getElementById("topo-btn-crowd");
    if (!btnCrowd) {
      const btnPulse = document.getElementById("topo-btn-pulse");
      if (btnPulse && btnPulse.parentNode) {
        btnCrowd = document.createElement("button");
        btnCrowd.type = "button";
        btnCrowd.id = "topo-btn-crowd";
        btnCrowd.className = "topology-action-btn";
        btnCrowd.style.cssText = "background:rgba(16,185,129,0.16);border-color:rgba(16,185,129,0.5);color:#34d399;";
        btnCrowd.title = "Afficher tous les PNJ vivants en orbite autour des 8 villes (fluide 60 fps)";
        btnPulse.parentNode.insertBefore(btnCrowd, btnPulse);
        btnCrowd.onclick = toggleLiveCrowd;
      }
    }
    if (btnCrowd) {
      const total = data.live_npcs_count || crowdDots.length || 0;
      btnCrowd.textContent = showLiveCrowd ? `👥 Masquer PNJ (${total})` : `👥 Déplier PNJ (${total})`;
      btnCrowd.style.background = showLiveCrowd ? "rgba(16,185,129,0.38)" : "rgba(16,185,129,0.16)";
      btnCrowd.style.borderColor = showLiveCrowd ? "#34d399" : "rgba(16,185,129,0.5)";
    }
  }

  function rebuildCrowdDots() {
    crowdDots = [];
    nodes.forEach((city) => {
      if (city.type !== "city" || !city.npc_count || city.npc_count <= 0) return;
      const total = Math.min(city.npc_count, 250);
      const anchors = Array.isArray(city.anchors) ? city.anchors : [];
      const bldgs = Array.isArray(city.buildings_list) ? city.buildings_list : [];
      const owners = [];
      bldgs.forEach((b) => {
        if (b && b.owner && !owners.some((o) => o.name === b.owner)) {
          owners.push({ name: b.owner, btype: b.type || "structure" });
        }
      });

      const golden = 2.399963229728653;
      for (let idx = 0; idx < total; idx++) {
        let kind = "colonist";
        let color = "#34d399";
        let dotR = 3.2;
        let label = `${city.title} · Colon #${idx + 1}`;
        let baseOrbit = city.radius + 26 + Math.sqrt(idx + 1) * 7.8;

        if (idx < anchors.length) {
          const a = anchors[idx];
          kind = "anchor";
          color = "#fbbf24";
          dotR = 5.0;
          label = `${city.title} · ⭐ ${a.title} (${a.holder || "ancre"})`;
          baseOrbit = city.radius + 20 + idx * 7;
        } else if (idx - anchors.length < owners.length) {
          const o = owners[idx - anchors.length];
          kind = "owner";
          color = "#38bdf8";
          dotR = 4.0;
          label = `${city.title} · 🏠 ${o.name} (${o.btype})`;
          baseOrbit = city.radius + 28 + Math.sqrt(idx - anchors.length + 1) * 7.2;
        }

        crowdDots.push({
          city,
          kind,
          color,
          r: dotR,
          label,
          angle0: idx * golden,
          orbit: baseOrbit,
          speed: (idx % 2 === 0 ? 1 : -1) * (0.00012 + (idx % 5) * 0.00004),
          wx: city.x,
          wy: city.y,
        });
      }
    });
  }

  function toggleLiveCrowd() {
    showLiveCrowd = !showLiveCrowd;
    rebuildCrowdDots();
    const btnCrowd = document.getElementById("topo-btn-crowd");
    if (btnCrowd) {
      const total = crowdDots.length;
      btnCrowd.textContent = showLiveCrowd ? `👥 Masquer PNJ (${total})` : `👥 Déplier PNJ (${total})`;
      btnCrowd.style.background = showLiveCrowd ? "rgba(16,185,129,0.38)" : "rgba(16,185,129,0.16)";
      btnCrowd.style.borderColor = showLiveCrowd ? "#34d399" : "rgba(16,185,129,0.5)";
    }
    if (showLiveCrowd && activeFilter !== "all" && activeFilter !== "city" && activeFilter !== "npc") {
      activeFilter = "city";
    }
    autoFitView();
  }

  function simulate() {
    const repulsion = 4600;
    const springLen = 135;
    const springK = 0.011;
    const damping = 0.78;
    const maxVelocity = 7.5;
    const isDualDomain = currentDomain === "all";

    // 1. Répulsion Coulomb équilibrée + séparation positionnelle stricte (lisible sans éparpillement excessif)
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i];
        const b = nodes[j];
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let distSq = dx * dx + dy * dy;
        if (distSq < 0.01) {
          dx = (Math.random() - 0.5) * 2;
          dy = (Math.random() - 0.5) * 2;
          distSq = dx * dx + dy * dy;
        }
        const dist = Math.sqrt(distSq);
        const nx = dx / dist;
        const ny = dy / dist;

        // Séparation dure (projection directe) : garantit que les cercles + labels ne se chevauchent jamais
        const minDistance = a.radius + b.radius + 26;
        if (dist < minDistance) {
          const overlap = minDistance - dist;
          const push = overlap * 0.4;
          if (a !== dragNode) {
            a.x -= nx * push;
            a.y -= ny * push;
          }
          if (b !== dragNode) {
            b.x += nx * push;
            b.y += ny * push;
          }
        }

        // Répulsion modérée pour garder les 2 galaxies lisibles à l'écran
        let repFactor = repulsion;
        if (isDualDomain && a.domain !== b.domain) {
          repFactor = repulsion * 1.45;
        }
        const force = Math.min(14, repFactor / (distSq * 0.045 + dist * 4.5 + 120));
        const fx = nx * force;
        const fy = ny * force;
        const massA = Math.max(1, Math.min(a.mass || 1.0, 6));
        const massB = Math.max(1, Math.min(b.mass || 1.0, 6));
        a.vx -= fx / Math.sqrt(massA);
        a.vy -= fy / Math.sqrt(massA);
        b.vx += fx / Math.sqrt(massB);
        b.vy += fy / Math.sqrt(massB);
      }
    }

    // 2. Attraction des ressorts (souple et bornée + signe Y corrigé sur b.vy)
    edges.forEach((e) => {
      const a = e.source;
      const b = e.target;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1;

      let sLen = springLen;
      let sK = springK;

      if (isDualDomain && a.domain !== b.domain) {
        sLen = 400;
        sK = 0.0025;
      } else if (e.relation === "trail_route") {
        sLen = 175;
        sK = 0.006;
      }

      const rawForce = (dist - sLen) * sK;
      const force = Math.max(-4.0, Math.min(4.0, rawForce));
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      const massA = a.mass || 1.0;
      const massB = b.mass || 1.0;
      a.vx += fx / massA;
      a.vy += fy / massA;
      b.vx -= fx / massB;
      b.vy -= fy / massB;
    });

    // 3. Gravité douce vers les pôles galactiques & stabilisation cinétique
    const cx = (canvas.width || 1200) / 2;
    const cy = (canvas.height || 800) / 2;
    const northY = cy - 270;
    const southY = cy + 270;

    nodes.forEach((n) => {
      if (n === dragNode) return;

      let targetX = cx;
      let targetY = cy;

      if (isDualDomain) {
        const isGladys =
          n.domain === "gladys" ||
          n.type === "organism" ||
          n.type === "machine" ||
          n.type === "service";
        targetY = isGladys ? northY : southY;
      }

      const isAnchor = n.type === "planet" || n.type === "organism";
      const centerFactor = isAnchor ? 0.004 : 0.0014;

      n.vx += (targetX - n.x) * centerFactor;
      n.vy += (targetY - n.y) * centerFactor;

      n.vx *= damping;
      n.vy *= damping;

      n.vx = Math.max(-maxVelocity, Math.min(maxVelocity, n.vx));
      n.vy = Math.max(-maxVelocity, Math.min(maxVelocity, n.vy));

      if (Math.abs(n.vx) < 0.02) n.vx = 0;
      if (Math.abs(n.vy) < 0.02) n.vy = 0;

      n.x += n.vx;
      n.y += n.vy;
    });

    // Update packets
    for (let i = packets.length - 1; i >= 0; i--) {
      const p = packets[i];
      p.t += p.speed;
      if (p.t >= 1) packets.splice(i, 1);
    }
  }

  function render() {
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    ctx.save();
    ctx.translate(transform.x, transform.y);
    ctx.scale(transform.k, transform.k);

    // 1. Draw Edges
    edges.forEach((e) => {
      if (
        activeFilter !== "all" &&
        e.source.type !== activeFilter &&
        e.target.type !== activeFilter
      ) {
        return;
      }
      const isHighlighted =
        hoveredNode && (e.source === hoveredNode || e.target === hoveredNode);
      const isTrail = e.relation === "trail_route";
      ctx.beginPath();
      if (isTrail) ctx.setLineDash([6, 4]);
      ctx.moveTo(e.source.x, e.source.y);
      ctx.lineTo(e.target.x, e.target.y);
      ctx.strokeStyle = isHighlighted
        ? "rgba(56, 189, 248, 0.9)"
        : isTrail
          ? "rgba(245, 158, 11, 0.45)"
          : "rgba(56, 189, 248, 0.16)";
      ctx.lineWidth = isHighlighted ? 2.5 : isTrail ? 1.8 : 1;
      ctx.stroke();
      if (isTrail) ctx.setLineDash([]);
    });

    // 2. Draw Packets (Spider pulse)
    packets.forEach((p) => {
      const x = p.source.x + (p.target.x - p.source.x) * p.t;
      const y = p.source.y + (p.target.y - p.source.y) * p.t;
      ctx.beginPath();
      ctx.arc(x, y, 3.5, 0, Math.PI * 2);
      ctx.fillStyle = "#38bdf8";
      ctx.shadowColor = "#38bdf8";
      ctx.shadowBlur = 8;
      ctx.fill();
      ctx.shadowBlur = 0;
    });

    // 2b. Draw Orbital Live Crowd Dots (310+ PNJ autour des 8 villes, fluide 60 fps)
    const now = Date.now();
    if (showLiveCrowd && crowdDots.length && (activeFilter === "all" || activeFilter === "city" || activeFilter === "npc")) {
      crowdDots.forEach((d) => {
        const ang = d.angle0 + now * d.speed;
        d.wx = d.city.x + Math.cos(ang) * d.orbit;
        d.wy = d.city.y + Math.sin(ang) * d.orbit;
        ctx.beginPath();
        ctx.arc(d.wx, d.wy, hoveredCrowdDot === d ? d.r + 2.5 : d.r, 0, Math.PI * 2);
        ctx.fillStyle = d.color;
        ctx.fill();
        if (d.kind === "anchor" || hoveredCrowdDot === d) {
          ctx.lineWidth = 1.4;
          ctx.strokeStyle = "#ffffff";
          ctx.stroke();
        }
      });
    }

    // 3. Draw Nodes
    const invK = 1 / Math.max(0.42, transform.k || 1);
    const labelDrawQueue = [];
    nodes.forEach((n) => {
      if (activeFilter !== "all" && n.type !== activeFilter) return;

      const style = COLOR_PALETTE[n.type] || COLOR_PALETTE.default;
      const isSel = selectedNode === n;
      const isHov = hoveredNode === n;

      // Glow halo
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.radius + (isHov || isSel ? 8 : 4), 0, Math.PI * 2);
      ctx.fillStyle = isSel ? "rgba(255, 255, 255, 0.3)" : style.glow;
      ctx.fill();

      // Core circle
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.radius, 0, Math.PI * 2);
      ctx.fillStyle = style.main;
      ctx.fill();
      ctx.lineWidth = isSel ? 3 : 1.5;
      ctx.strokeStyle = isSel ? "#ffffff" : "rgba(255,255,255,0.7)";
      ctx.stroke();

      // Live pulse ring for online Gladys nodes & active Bots
      if (n.is_live || n.status === "online") {
        const pulseRatio = 0.5 + 0.5 * Math.sin(now / 350 + (n.x % 10));
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.radius + 3 + pulseRatio * 4, 0, Math.PI * 2);
        ctx.strokeStyle = n.type === "bot" ? "rgba(56, 189, 248, 0.8)" : "rgba(16, 185, 129, 0.85)";
        ctx.lineWidth = 1.8;
        ctx.stroke();
      }

      const isPriorityLabel =
        isSel ||
        isHov ||
        n.type === "city" ||
        n.type === "planet" ||
        n.type === "organism" ||
        activeFilter !== "all";
      labelDrawQueue.push({ n, isSel, isHov, isPriorityLabel });
    });

    // 4. Draw Labels au premier plan (taille compensée par le zoom pour rester lisible sur les 8 villes)
    labelDrawQueue.sort((a, b) => Number(a.isPriorityLabel) - Number(b.isPriorityLabel));
    labelDrawQueue.forEach(({ n, isSel, isHov, isPriorityLabel }) => {
      const titlePx = isPriorityLabel
        ? Math.min(20, Math.max(12, Math.round(12 * invK)))
        : Math.min(14, Math.max(9.5, Math.round(9.5 * invK)));
      const badgePx = Math.min(16, Math.max(10, Math.round(10.5 * invK)));
      const labelY = n.y + n.radius + titlePx + 4;

      ctx.textAlign = "center";
      ctx.font = isPriorityLabel ? `bold ${titlePx}px system-ui` : `${titlePx}px system-ui`;

      if (isPriorityLabel) {
        const titleW = ctx.measureText(n.title).width;
        let badgeW = 0;
        if (n.live_badge) {
          ctx.font = `bold ${badgePx}px system-ui`;
          badgeW = ctx.measureText(n.live_badge).width;
        }
        const boxW = Math.max(titleW, badgeW) + 14;
        const boxH = n.live_badge ? titlePx + badgePx + 12 : titlePx + 8;
        const boxX = n.x - boxW / 2;
        const boxY = labelY - titlePx - 2;
        ctx.fillStyle = isSel || isHov ? "rgba(15, 23, 42, 0.94)" : "rgba(15, 23, 42, 0.78)";
        ctx.strokeStyle =
          n.type === "planet"
            ? "rgba(251, 191, 36, 0.55)"
            : n.type === "city"
              ? "rgba(236, 72, 153, 0.5)"
              : "rgba(148, 163, 184, 0.35)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect(boxX, boxY, boxW, boxH, 5);
        ctx.fill();
        ctx.stroke();
      }

      ctx.font = isPriorityLabel ? `bold ${titlePx}px system-ui` : `${titlePx}px system-ui`;
      ctx.fillStyle = isSel || isHov ? "#ffffff" : isPriorityLabel ? "#f8fafc" : "rgba(203, 213, 225, 0.78)";
      ctx.fillText(n.title, n.x, labelY);

      if (n.live_badge) {
        ctx.font = `bold ${badgePx}px system-ui`;
        ctx.fillStyle = n.type === "planet" ? "#fbbf24" : "#34d399";
        ctx.fillText(n.live_badge, n.x, labelY + badgePx + 4);
      }
    });

    // Tooltip flottant si on survole un colon orbital
    if (showLiveCrowd && hoveredCrowdDot) {
      const tipPx = Math.min(18, Math.max(11, Math.round(12 * invK)));
      ctx.font = `bold ${tipPx}px system-ui`;
      const tw = ctx.measureText(hoveredCrowdDot.label).width + 16;
      const th = tipPx + 10;
      const tx = hoveredCrowdDot.wx - tw / 2;
      const ty = hoveredCrowdDot.wy - th - 10;
      ctx.fillStyle = "rgba(15, 23, 42, 0.95)";
      ctx.strokeStyle = hoveredCrowdDot.color;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.roundRect(tx, ty, tw, th, 5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "center";
      ctx.fillText(hoveredCrowdDot.label, hoveredCrowdDot.wx, ty + tipPx + 3);
    }

    ctx.restore();
  }

  function loop() {
    simulate();
    render();
    animId = requestAnimationFrame(loop);
  }

  function triggerSpiderPulse() {
    if (!edges.length) return;
    edges.forEach((e) => {
      packets.push({
        source: e.source,
        target: e.target,
        t: 0,
        speed: 0.012 + Math.random() * 0.015,
      });
    });
  }

  function screenToWorld(sx, sy) {
    return {
      x: (sx - transform.x) / transform.k,
      y: (sy - transform.y) / transform.k,
    };
  }

  function getNodeAt(x, y) {
    for (let i = nodes.length - 1; i >= 0; i--) {
      const n = nodes[i];
      if (activeFilter !== "all" && n.type !== activeFilter) continue;
      const dx = n.x - x;
      const dy = n.y - y;
      if (dx * dx + dy * dy <= (n.radius + 5) * (n.radius + 5)) {
        return n;
      }
    }
    return null;
  }

  function showDetails(node) {
    selectedNode = node;
    const drawer = document.getElementById("topology-drawer");
    if (!drawer) return;

    if (!node) {
      drawer.classList.remove("open");
      return;
    }

    const badge = document.getElementById("topo-drawer-badge");
    const title = document.getElementById("topo-drawer-title");
    const pathEl = document.getElementById("topo-drawer-path");
    const linksList = document.getElementById("topo-drawer-links");

    const style = COLOR_PALETTE[node.type] || COLOR_PALETTE.default;
    if (badge) {
      badge.textContent = style.label;
      badge.className = `topology-drawer-badge badge-${node.type}`;
    }
    if (title) title.textContent = node.title;

    if (pathEl) {
      if (node.type === "bot") {
        let botHtml = `<div style="background:rgba(2,132,199,0.2);border:1px solid #38bdf8;border-radius:6px;padding:10px;margin-bottom:8px;">`;
        botHtml += `<div style="color:#38bdf8;font-weight:700;margin-bottom:6px;display:flex;align-items:center;gap:6px;"><span class="dot-live"></span> En direct sur Godot Hub .246:8787</div>`;
        botHtml += `<div style="font-size:0.82rem;color:#cbd5e1;margin-bottom:3px;"><strong>Mode :</strong> <span style="color:#f8fafc;">${node.play_mode || 'hub'}</span></div>`;
        botHtml += `<div style="font-size:0.82rem;color:#cbd5e1;margin-bottom:3px;"><strong>Objectif :</strong> <span style="color:#f8fafc;">${node.goal || 'exploration'}</span></div>`;
        if (node.quest_id) {
          botHtml += `<div style="font-size:0.82rem;color:#fde047;margin-bottom:3px;"><strong>Quête active :</strong> ${node.quest_id}</div>`;
        }
        if (node.pos && node.pos.length >= 3) {
          botHtml += `<div style="font-size:0.75rem;color:#94a3b8;font-family:monospace;margin-top:4px;">Coordonnées: [${Math.round(node.pos[0])}, ${Math.round(node.pos[1])}, ${Math.round(node.pos[2])}]</div>`;
        }
        if (node.linked_studio) {
          botHtml += `<div style="font-size:0.75rem;color:#c084fc;margin-top:4px;"><strong>Liaison Studio :</strong> ${node.linked_studio}</div>`;
        }
        
        // Bloc Méta-Conscience Joueur O3 vs PNJ Diégétique O2
        botHtml += `<div style="background:rgba(15,23,42,0.75);border-left:3px solid #0284c7;padding:8px 10px;border-radius:0 4px 4px 0;margin-top:8px;">`;
        botHtml += `<div style="font-size:0.72rem;color:#94a3b8;font-weight:600;margin-bottom:2px;letter-spacing:0.5px;">NIVEAU DE CONSCIENCE :</div>`;
        botHtml += `<div style="font-size:0.84rem;color:#38bdf8;font-weight:700;">🎮 Joueur IA (O3 — Méta-Joueur)</div>`;
        botHtml += `<div style="font-size:0.75rem;color:#cbd5e1;line-height:1.35;margin-top:3px;">Ce n'est <em>pas</em> un citoyen PNJ diégétique : il sait qu'il joue au MMO, farme, s'équipe et explore le jeu comme un humain.</div>`;
        botHtml += `<div style="font-size:0.72rem;color:#a855f7;margin-top:4px;"><strong>Cerveau :</strong> Loop Comportementale Hub (Godot) + Chat Persona LLM ${node.linked_studio ? `(Pont Studio : ${node.linked_studio})` : `(Autonome)`}</div>`;
        botHtml += `</div>`;
        
        botHtml += `</div>`;
        pathEl.innerHTML = botHtml;
      } else if (node.domain === "gladys") {
        const isOnline = node.is_live || node.status === "online";
        let gladysHtml = `<div style="background:rgba(30,41,59,0.7);border:1px solid ${isOnline ? '#10b981' : 'rgba(148,163,184,0.3)'};border-radius:6px;padding:12px;margin-bottom:8px;">`;
        gladysHtml += `<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;">`;
        gladysHtml += `<span class="status-indicator ${isOnline ? 'online' : 'offline'}"><span class="dot-live" style="background:${isOnline ? '#10b981' : '#f87171'}"></span> ${isOnline ? 'EN LIGNE' : 'VEILLE / STANDBY'}</span>`;
        if (node.host) {
          gladysHtml += `<span style="font-family:monospace;font-size:0.75rem;color:#38bdf8;">${node.host}${node.probe_port ? `:${node.probe_port}` : ''}</span>`;
        }
        gladysHtml += `</div>`;
        if (node.role) {
          gladysHtml += `<div style="font-size:0.82rem;color:#facc15;font-weight:600;margin-bottom:6px;">${node.role}</div>`;
        }
        if (node.desc) {
          gladysHtml += `<div style="font-size:0.84rem;color:#e2e8f0;line-height:1.45;margin-bottom:6px;">${node.desc}</div>`;
        }
        if (node.path) {
          gladysHtml += `<div style="font-size:0.74rem;color:#94a3b8;font-family:monospace;word-break:break-all;">Canon : ${node.path}</div>`;
        }
        gladysHtml += `</div>`;
        pathEl.innerHTML = gladysHtml;
      } else if (node.type === "npc") {
        let npcHtml = `<div style="background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.4);border-radius:6px;padding:12px;margin-bottom:8px;">`;
        npcHtml += `<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">`;
        npcHtml += `<span style="color:#34d399;font-weight:700;font-size:0.9rem;">👤 Citoyen de Scrapaltaï</span>`;
        if (node.phase) npcHtml += `<span style="background:rgba(16,185,129,0.25);color:#a7f3d0;font-size:0.72rem;padding:2px 6px;border-radius:4px;font-weight:600;">Phase ${node.phase}</span>`;
        npcHtml += `</div>`;
        if (node.role) npcHtml += `<div style="font-size:0.84rem;color:#facc15;font-weight:600;margin-bottom:4px;">${node.role}</div>`;
        if (node.zone) npcHtml += `<div style="font-size:0.8rem;color:#38bdf8;margin-bottom:6px;">📍 ${node.zone}</div>`;
        if (node.desc) npcHtml += `<div style="font-size:0.82rem;color:#e2e8f0;line-height:1.45;margin-bottom:8px;">${node.desc}</div>`;
        
        // Bloc Cerveau LLM Lié
        npcHtml += `<div style="background:rgba(15,23,42,0.7);border-left:3px solid #38bdf8;padding:8px 10px;border-radius:0 4px 4px 0;margin-top:8px;">`;
        npcHtml += `<div style="font-size:0.72rem;color:#94a3b8;font-weight:600;margin-bottom:2px;letter-spacing:0.5px;">CERVEAU LLM ASSIGNÉ :</div>`;
        npcHtml += `<div style="font-size:0.86rem;color:#38bdf8;font-weight:700;">🧠 ${node.llm_model || 'prime-npc:25m'} <span style="font-size:0.72rem;color:#c084fc;font-weight:normal;">(${node.llm_tier || 'Tier 2/3 Foule'})</span></div>`;
        npcHtml += `<div style="font-size:0.72rem;color:#64748b;font-family:monospace;margin-top:2px;">Hôte : ${node.llm_host || 'http://192.168.0.111:11434'}</div>`;
        if (node.memory_stream) {
          npcHtml += `<div style="font-size:0.72rem;color:#fde047;margin-top:3px;">⚡ ${node.memory_stream}</div>`;
        }
        npcHtml += `</div></div>`;
        pathEl.innerHTML = npcHtml;
      } else if (node.type === "city" || node.type === "planet") {
        let cityHtml = `<div style="background:rgba(236,72,153,0.12);border:1px solid ${node.type === "planet" ? "rgba(245,158,11,0.5)" : "rgba(236,72,153,0.45)"};border-radius:6px;padding:12px;margin-bottom:8px;">`;
        if (node.desc) {
          cityHtml += `<div style="font-size:0.84rem;color:#f1f5f9;line-height:1.45;margin-bottom:8px;">${node.desc}</div>`;
        }
        if (node.npc_count !== undefined && node.npc_count !== null) {
          const capTxt = node.population_cap ? ` / ${node.population_cap}` : "";
          const dayTxt = node.world_game_day ? ` · Jour ${node.world_game_day}` : "";
          cityHtml += `<div style="background:rgba(15,23,42,0.75);border-left:3px solid #34d399;padding:8px 10px;border-radius:0 4px 4px 0;margin-top:6px;">`;
          cityHtml += `<div style="font-size:0.72rem;color:#94a3b8;font-weight:600;letter-spacing:0.5px;">SIMULATION LIVE (.246:8787)${dayTxt}</div>`;
          cityHtml += `<div style="font-size:0.86rem;color:#34d399;font-weight:700;margin-top:3px;">👥 ${node.npc_count}${capTxt} PNJ actifs</div>`;
          if (node.building_count !== undefined && node.building_count !== null) {
            cityHtml += `<div style="font-size:0.82rem;color:#f472b6;font-weight:600;margin-top:2px;">🏗️ ${node.building_count} bâtiments émergents</div>`;
          }
          if (node.buildings_by_type && Object.keys(node.buildings_by_type).length) {
            const parts = Object.entries(node.buildings_by_type).map(([k, v]) => `${k}: ${v}`).join(" · ");
            cityHtml += `<div style="font-size:0.73rem;color:#cbd5e1;margin-top:3px;">${parts}</div>`;
          }
          if (node.trails_count) {
            cityHtml += `<div style="font-size:0.82rem;color:#fbbf24;font-weight:600;margin-top:4px;">🛤️ ${node.trails_count} cellules de pistes & routes</div>`;
          }
          cityHtml += `</div>`;
        }
        // Ancres & Offices de succession
        if (Array.isArray(node.anchors) && node.anchors.length) {
          cityHtml += `<div style="background:rgba(15,23,42,0.75);border-left:3px solid #fbbf24;padding:8px 10px;border-radius:0 4px 4px 0;margin-top:8px;">`;
          cityHtml += `<div style="font-size:0.72rem;color:#fbbf24;font-weight:700;letter-spacing:0.5px;margin-bottom:4px;">⭐ ANCRES &amp; OFFICES (${node.anchors.length})</div>`;
          node.anchors.forEach((a) => {
            cityHtml += `<div style="font-size:0.78rem;color:#f8fafc;margin-top:2px;">• <strong>${a.title}</strong> — <span style="color:#38bdf8;">${a.holder || "?"}</span> <span style="color:#94a3b8;">(${a.role || a.stage})</span></div>`;
          });
          cityHtml += `</div>`;
        }
        // Bâtiments émergents détaillés
        if (Array.isArray(node.buildings_list) && node.buildings_list.length) {
          cityHtml += `<div style="background:rgba(15,23,42,0.75);border-left:3px solid #f472b6;padding:8px 10px;border-radius:0 4px 4px 0;margin-top:8px;max-height:150px;overflow-y:auto;">`;
          cityHtml += `<div style="font-size:0.72rem;color:#f472b6;font-weight:700;letter-spacing:0.5px;margin-bottom:4px;">🏗️ BÂTIMENTS ÉMERGENTS (${node.building_count || node.buildings_list.length})</div>`;
          node.buildings_list.forEach((b) => {
            cityHtml += `<div style="font-size:0.74rem;color:#e2e8f0;margin-top:2px;">• <code>${b.type}</code> — ${b.owner || "commun"} <span style="color:#94a3b8;">(J${b.day || "?"})</span></div>`;
          });
          cityHtml += `</div>`;
        }
        // Habitants identifiés + reste des colons
        if (Array.isArray(node.residents_sample) && node.residents_sample.length) {
          const remaining = Math.max(0, (node.npc_count || 0) - node.residents_sample.length);
          cityHtml += `<div style="background:rgba(15,23,42,0.75);border-left:3px solid #38bdf8;padding:8px 10px;border-radius:0 4px 4px 0;margin-top:8px;">`;
          cityHtml += `<div style="font-size:0.72rem;color:#38bdf8;font-weight:700;letter-spacing:0.5px;margin-bottom:4px;">👥 HABITANTS IDENTIFIÉS (${node.residents_sample.length}${remaining ? ` + ${remaining} colons actifs` : ""})</div>`;
          cityHtml += `<div style="font-size:0.73rem;color:#cbd5e1;line-height:1.45;">${node.residents_sample.join(" · ")}</div>`;
          cityHtml += `</div>`;
        }
        cityHtml += `</div>`;
        if (node.path) {
          cityHtml += `<div style="font-size:0.75rem;color:#94a3b8;">Source : ${node.path}</div>`;
        }
        pathEl.innerHTML = cityHtml;
      } else if (node.desc) {
        pathEl.innerHTML = `<div style="background:rgba(30,41,59,0.5);border:1px solid rgba(148,163,184,0.2);border-radius:6px;padding:10px;margin-bottom:8px;"><div style="font-size:0.86rem;color:#f1f5f9;line-height:1.45;margin-bottom:6px;">${node.desc}</div>${node.zone ? `<div style="font-size:0.78rem;color:#38bdf8;"><strong>Zone :</strong> ${node.zone}</div>` : ''}</div><div style="font-size:0.75rem;color:#94a3b8;">Fiche : docs/lore/${node.path}</div>`;
      } else {
        pathEl.textContent = `Fichier : docs/lore/${node.path}`;
      }
    }

    if (linksList) {
      linksList.innerHTML = "";
      (node.links_to || []).forEach((targetId) => {
        const btn = document.createElement("button");
        btn.className = "topology-chip-link";
        const targetNode = nodeMap[targetId];
        btn.textContent = targetNode ? targetNode.title : targetId;
        btn.onclick = () => {
          if (targetNode) {
            focusOnNode(targetNode);
            showDetails(targetNode);
          }
        };
        linksList.appendChild(btn);
      });
      if (!node.links_to || !node.links_to.length) {
        linksList.innerHTML = "<span style='color:#64748b;font-size:0.8rem;'>Aucun lien sortant direct</span>";
      }
    }

    drawer.classList.add("open");
  }

  function focusOnNode(node) {
    transform.x = canvas.width / 2 - node.x * transform.k;
    transform.y = canvas.height / 2 - node.y * transform.k;
  }

  function autoFitView() {
    if (!canvas || !nodes.length) return;
    const visible = activeFilter === "all" ? nodes : nodes.filter((n) => n.type === activeFilter);
    const list = visible.length ? visible : nodes;
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    list.forEach((n) => {
      minX = Math.min(minX, n.x - n.radius - 60);
      maxX = Math.max(maxX, n.x + n.radius + 60);
      minY = Math.min(minY, n.y - n.radius - 40);
      maxY = Math.max(maxY, n.y + n.radius + 50);
    });
    const spanX = Math.max(200, maxX - minX);
    const spanY = Math.max(200, maxY - minY);
    const pad = 36;
    const scaleX = (canvas.width - pad * 2) / spanX;
    const scaleY = (canvas.height - pad * 2) / spanY;
    const k = Math.max(0.58, Math.min(1.15, Math.min(scaleX, scaleY)));
    const midX = (minX + maxX) / 2;
    const midY = (minY + maxY) / 2;
    transform = {
      k,
      x: canvas.width / 2 - midX * k,
      y: canvas.height / 2 - midY * k,
    };
  }

  function resetView() {
    for (let step = 0; step < 25; step++) {
      simulate();
    }
    autoFitView();
  }

  function resizeCanvas() {
    if (!canvas) return;
    const container = canvas.parentElement;
    if (container) {
      canvas.width = container.clientWidth;
      canvas.height = container.clientHeight;
    }
  }

  let eventsBound = false;

  function bindEvents() {
    if (eventsBound) return;
    const container = document.getElementById("topology-container");
    if (!container) return;
    eventsBound = true;

    function getCrowdDotAt(x, y) {
      if (!showLiveCrowd || !crowdDots.length) return null;
      for (let i = crowdDots.length - 1; i >= 0; i--) {
        const d = crowdDots[i];
        const dx = d.wx - x;
        const dy = d.wy - y;
        if (dx * dx + dy * dy <= (d.r + 5) * (d.r + 5)) return d;
      }
      return null;
    }

    container.addEventListener("mousedown", (ev) => {
      const rect = canvas.getBoundingClientRect();
      const pos = screenToWorld(ev.clientX - rect.left, ev.clientY - rect.top);
      const hit = getNodeAt(pos.x, pos.y);
      const crowdHit = !hit ? getCrowdDotAt(pos.x, pos.y) : null;

      if (hit) {
        dragNode = hit;
      } else if (crowdHit) {
        showDetails(crowdHit.city);
      } else {
        isDragging = true;
        container.classList.add("grabbing");
      }
      lastMouse = { x: ev.clientX, y: ev.clientY };
    });

    window.addEventListener("mousemove", (ev) => {
      const rect = canvas.getBoundingClientRect();
      const pos = screenToWorld(ev.clientX - rect.left, ev.clientY - rect.top);

      if (dragNode) {
        dragNode.x = pos.x;
        dragNode.y = pos.y;
        dragNode.vx = 0;
        dragNode.vy = 0;
      } else if (isDragging) {
        const dx = ev.clientX - lastMouse.x;
        const dy = ev.clientY - lastMouse.y;
        transform.x += dx;
        transform.y += dy;
        lastMouse = { x: ev.clientX, y: ev.clientY };
      } else {
        hoveredNode = getNodeAt(pos.x, pos.y);
        hoveredCrowdDot = !hoveredNode ? getCrowdDotAt(pos.x, pos.y) : null;
      }
    });

    window.addEventListener("mouseup", (ev) => {
      if (dragNode) {
        const rect = canvas.getBoundingClientRect();
        const pos = screenToWorld(ev.clientX - rect.left, ev.clientY - rect.top);
        if (Math.hypot(ev.clientX - lastMouse.x, ev.clientY - lastMouse.y) < 5) {
          showDetails(dragNode);
        }
      }
      dragNode = null;
      isDragging = false;
      container.classList.remove("grabbing");
    });

    container.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      const zoomFactor = ev.deltaY < 0 ? 1.1 : 0.9;
      const rect = canvas.getBoundingClientRect();
      const mouseX = ev.clientX - rect.left;
      const mouseY = ev.clientY - rect.top;

      transform.x = mouseX - (mouseX - transform.x) * zoomFactor;
      transform.y = mouseY - (mouseY - transform.y) * zoomFactor;
      transform.k *= zoomFactor;
    }, { passive: false });

    // Domain switcher buttons (Globe, Gladys, MMO)
    document.querySelectorAll(".topology-domain-btn").forEach((btn) => {
      btn.onclick = async () => {
        document.querySelectorAll(".topology-domain-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        currentDomain = btn.dataset.domain || "all";
        const indicator = document.getElementById("topo-domain-indicator");
        if (indicator) {
          if (currentDomain === "gladys") indicator.textContent = "(Organisme Gladys : Infra, Cerveau & Services)";
          else if (currentDomain === "mmo") indicator.textContent = "(Monde Virtuel : Scrapaltai & 10 Bots IA)";
          else indicator.textContent = "(Organisme .10-.246 & Lost Heaven)";
        }
        const freshData = await loadTopologyData();
        if (freshData) initGraphData(freshData);
      };
    });

    // Type filter buttons (avec auto-zoom immédiat sur la catégorie choisie, ex. Villes)
    document.querySelectorAll(".topology-filter-btn[data-filter]").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll(".topology-filter-btn[data-filter]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        activeFilter = btn.dataset.filter || "all";
        autoFitView();
      };
    });

    // Action buttons
    const btnCrowd = document.getElementById("topo-btn-crowd");
    if (btnCrowd) btnCrowd.onclick = toggleLiveCrowd;

    const btnPulse = document.getElementById("topo-btn-pulse");
    if (btnPulse) btnPulse.onclick = triggerSpiderPulse;

    const btnReset = document.getElementById("topo-btn-reset");
    if (btnReset) btnReset.onclick = resetView;

    const btnCloseDrawer = document.getElementById("topo-drawer-close");
    if (btnCloseDrawer) btnCloseDrawer.onclick = () => showDetails(null);

    window.addEventListener("resize", resizeCanvas);
  }

  let livePollTimer = null;

  window.topologyGraphInit = async function () {
    canvas = document.getElementById("topology-canvas");
    if (!canvas) return;
    ctx = canvas.getContext("2d");
    resizeCanvas();
    bindEvents();

    const data = await loadTopologyData();
    initGraphData(data);

    if (!animId) loop();
    setTimeout(triggerSpiderPulse, 600);

    // Polling continu (toutes les 4 secondes) pour rafraîchir les statuts des machines et des bots live
    if (livePollTimer) clearInterval(livePollTimer);
    livePollTimer = setInterval(async () => {
      const freshData = await loadTopologyData();
      if (freshData) updateGraphData(freshData);
    }, 4000);
  };

  window.topologyGraphStop = function () {
    if (livePollTimer) {
      clearInterval(livePollTimer);
      livePollTimer = null;
    }
    if (animId) {
      cancelAnimationFrame(animId);
      animId = null;
    }
  };
})();
