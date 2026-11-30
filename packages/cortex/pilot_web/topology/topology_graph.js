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
    const northY = height / 2 - 210;
    const southY = height / 2 + 200;

    let gladysIdx = 0;
    let mmoIdx = 0;
    const gladysKeys = nodeKeys.filter(
      (k) =>
        rawNodes[k].domain === "gladys" ||
        rawNodes[k].type === "organism" ||
        rawNodes[k].type === "machine" ||
        rawNodes[k].type === "service"
    );
    const totalGladys = gladysKeys.length || 1;
    const totalMmo = nodeKeys.length - totalGladys || 1;

    // Positionnement bi-polaire harmonieux : Gladys au Nord, MMO Scrapaltai au Sud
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
            const angle = (gladysIdx / totalGladys) * 2 * Math.PI;
            const dist = 110 + (gladysIdx % 3) * 45;
            initX = width / 2 + Math.cos(angle) * dist + (Math.random() - 0.5) * 20;
            initY = northY + Math.sin(angle) * (dist * 0.75) + (Math.random() - 0.5) * 20;
          }
          gladysIdx++;
        } else {
          if (n.type === "planet") {
            initX = width / 2;
            initY = southY;
          } else {
            const angle = (mmoIdx / totalMmo) * 2 * Math.PI;
            const dist = 130 + (mmoIdx % 5) * 48;
            initX = width / 2 + Math.cos(angle) * dist + (Math.random() - 0.5) * 20;
            initY = southY + Math.sin(angle) * (dist * 0.85) + (Math.random() - 0.5) * 20;
          }
          mmoIdx++;
        }
      } else {
        const baseDist = isGladys
          ? 150 + (gladysIdx % 4) * 45
          : 220 + (gladysIdx % 5) * 55;
        const angle = (gladysIdx / nodeKeys.length) * 2 * Math.PI;
        initX = width / 2 + Math.cos(angle) * baseDist + (Math.random() - 0.5) * 25;
        initY = height / 2 + Math.sin(angle) * baseDist + (Math.random() - 0.5) * 25;
        gladysIdx++;
      }

      const nodeObj = {
        id: n.id || key,
        title: n.title || key,
        type: n.type || "default",
        domain: n.domain || (isGladys ? "gladys" : "mmo"),
        path: n.path || "",
        desc: n.desc || "",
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
    const northY = (canvas.height || 800) / 2 - 210;
    const southY = (canvas.height || 800) / 2 + 200;

    Object.keys(rawNodes).forEach((key) => {
      const n = rawNodes[key];
      if (nodeMap[key]) {
        Object.assign(nodeMap[key], {
          play_mode: n.play_mode,
          goal: n.goal,
          quest_id: n.quest_id,
          pos: n.pos,
          linked_studio: n.linked_studio,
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
        const dist = 130 + Math.random() * 80;
        const nodeObj = {
          id: n.id || key,
          title: n.title || key,
          type: n.type || "default",
          domain: n.domain || (isGladys ? "gladys" : "mmo"),
          path: n.path || "",
          desc: n.desc || "",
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

    if (elNodes) elNodes.textContent = nodes.length;
    if (elEdges) elEdges.textContent = edges.length;
    if (elBots) elBots.textContent = data.live_bots_count || 0;
    if (elGladys) {
      const liveG = data.live_gladys_count !== undefined ? data.live_gladys_count : "—";
      const totG = data.total_gladys_services !== undefined ? data.total_gladys_services : 7;
      elGladys.textContent = `${liveG}/${totG}`;
    }
  }

  function simulate() {
    const repulsion = 2400;
    const springLen = 135;
    const springK = 0.028;
    const damping = 0.82;
    const maxVelocity = 7.5;
    const isDualDomain = currentDomain === "all";

    // 1. Répulsion & Anti-collision (Collision stricte + Coulomb aéré)
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i];
        const b = nodes[j];
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const distSq = dx * dx + dy * dy;
        const dist = Math.sqrt(distSq) || 1;

        // Force de contact anti-chevauchement (stricte)
        // Marge de confort pour que les pastilles et textes restent toujours lisibles
        const minDistance = a.radius + b.radius + 22;
        if (dist < minDistance) {
          const overlap = minDistance - dist;
          const colForce = overlap * 0.32;
          const cfx = (dx / dist) * colForce;
          const cfy = (dy / dist) * colForce;
          a.vx -= cfx;
          a.vy -= cfy;
          b.vx += cfx;
          b.vy += cfy;
        }

        // Répulsion globale pour aérer le réseau
        let repFactor = repulsion;
        if (isDualDomain && a.domain !== b.domain) {
          // Répulsion renforcée entre les deux galaxies (Gladys vs MMO)
          repFactor = repulsion * 1.6;
        }
        const force = repFactor / (dist + 55);
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        const massA = Math.max(1, Math.min(a.mass || 1.0, 8));
        const massB = Math.max(1, Math.min(b.mass || 1.0, 8));
        a.vx -= fx / Math.sqrt(massA);
        a.vy -= fy / Math.sqrt(massA);
        b.vx += fx / Math.sqrt(massB);
        b.vy += fy / Math.sqrt(massB);
      }
    }

    // 2. Attraction des ressorts (différenciée : intra-domaine vs pont inter-domaine)
    edges.forEach((e) => {
      const a = e.source;
      const b = e.target;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1;

      let sLen = springLen;
      let sK = springK;

      // Si l'arête relie deux domaines opposés (ex: .246 vers Scrapaltaï)
      if (isDualDomain && a.domain !== b.domain) {
        sLen = 380; // Distance de repos large pour préserver les deux pôles
        sK = 0.004; // Ressort souple pour ne pas comprimer les deux galaxies
      }

      const force = (dist - sLen) * sK;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      const massA = a.mass || 1.0;
      const massB = b.mass || 1.0;
      a.vx += fx / massA;
      a.vy += fy / massA;
      b.vx -= fx / massB;
      b.vy += fy / massB;
    });

    // 3. Gravité vers les centres galactiques & stabilisation cinétique
    const cx = canvas.width / 2;
    const cy = canvas.height / 2;
    const northY = cy - 210;
    const southY = cy + 200;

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
      const centerFactor = isAnchor ? 0.0035 : 0.0012;

      n.vx += (targetX - n.x) * centerFactor;
      n.vy += (targetY - n.y) * centerFactor;

      n.vx *= damping;
      n.vy *= damping;

      // Clamping vélocité max pour fluidité sans oscillation
      n.vx = Math.max(-maxVelocity, Math.min(maxVelocity, n.vx));
      n.vy = Math.max(-maxVelocity, Math.min(maxVelocity, n.vy));

      // Seuil d'immobilité pour stopper le frétillement résiduel
      if (Math.abs(n.vx) < 0.01) n.vx = 0;
      if (Math.abs(n.vy) < 0.01) n.vy = 0;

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
      const isHighlighted =
        hoveredNode && (e.source === hoveredNode || e.target === hoveredNode);
      ctx.beginPath();
      ctx.moveTo(e.source.x, e.source.y);
      ctx.lineTo(e.target.x, e.target.y);
      ctx.strokeStyle = isHighlighted
        ? "rgba(56, 189, 248, 0.85)"
        : "rgba(56, 189, 248, 0.16)";
      ctx.lineWidth = isHighlighted ? 2.5 : 1;
      ctx.stroke();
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

    // 3. Draw Nodes
    const now = Date.now();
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

      // Label
      ctx.font = isSel ? "bold 13px system-ui" : "11px system-ui";
      ctx.fillStyle = isSel ? "#ffffff" : "#cbd5e1";
      ctx.textAlign = "center";
      ctx.fillText(n.title, n.x, n.y + n.radius + 15);
    });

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

  function resetView() {
    transform = { x: 0, y: 0, k: 1 };
    // Réveil doux pour redéployer et stabiliser harmonieusement les deux galaxies
    nodes.forEach((n) => {
      n.vx += (Math.random() - 0.5) * 1.5;
      n.vy += (Math.random() - 0.5) * 1.5;
    });
  }

  function resizeCanvas() {
    if (!canvas) return;
    const container = canvas.parentElement;
    if (container) {
      canvas.width = container.clientWidth;
      canvas.height = container.clientHeight;
    }
  }

  function bindEvents() {
    const container = document.getElementById("topology-container");
    if (!container) return;

    container.addEventListener("mousedown", (ev) => {
      const rect = canvas.getBoundingClientRect();
      const pos = screenToWorld(ev.clientX - rect.left, ev.clientY - rect.top);
      const hit = getNodeAt(pos.x, pos.y);

      if (hit) {
        dragNode = hit;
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

    // Type filter buttons
    document.querySelectorAll(".topology-filter-btn").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll(".topology-filter-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        activeFilter = btn.dataset.filter || "all";
      };
    });

    // Action buttons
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
