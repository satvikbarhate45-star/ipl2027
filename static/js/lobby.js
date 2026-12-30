/* IPL 2027 Auction Lobby — Create Wizard, Join Lookup & Dynamic Theme Preview */
(() => {
  const FRANCHISES = JSON.parse(document.getElementById("franchisesData").textContent);
  const PLAYERS = JSON.parse(document.getElementById("playersData").textContent);
  const STATIC_BASE = window.STATIC_BASE || "/static/";

  const franchiseMap = Object.fromEntries(FRANCHISES.map(f => [f.code, f]));

  const MAX_PLAYERS_PER_TEAM = 15;
  const TOTAL_PLAYERS = PLAYERS.length;

  // State
  let selectedTeams = new Set(FRANCHISES.map(f => f.code));
  let selectedPlayers = new Set(PLAYERS.slice(0, Math.min(TOTAL_PLAYERS, Math.max(75, selectedTeams.size * MAX_PLAYERS_PER_TEAM))).map(p => p.id));
  let poolRoleFilter = "ALL";
  let poolSearch = "";
  let hostMode = "SQUAD";
  let joinMode = "SQUAD";
  let joinRole = "CAPTAIN";
  let joinRoomData = null;
  let joinTeamCode = null;
  let createStep = 1;

  // CSRF helper
  function getCookie(name) {
    const m = document.cookie.match(new RegExp("(^| )" + name + "=([^;]+)"));
    return m ? decodeURIComponent(m[2]) : "";
  }

  function showToast(msg, type = "info") {
    const box = document.getElementById("toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => el.remove(), 3500);
  }

  function applyTheme(code) {
    if (!code || !franchiseMap[code]) return;
    document.documentElement.setAttribute("data-team", code);
    const wm = document.getElementById("teamWatermark");
    if (wm) {
      wm.style.backgroundImage = `url("${STATIC_BASE}${franchiseMap[code].logo}")`;
    }
  }

  function playerAvatarSrc(p) {
    return p.image_url && p.image_url.trim()
      ? p.image_url
      : `${STATIC_BASE}${p.default_avatar}`;
  }

  // ---------- Theme Preview Strip ----------
  applyTheme("LSG");
  document.querySelectorAll("[data-preview-team]").forEach(btn => {
    btn.addEventListener("click", () => {
      const code = btn.dataset.previewTeam;
      applyTheme(code);
      showToast(`${franchiseMap[code].name} arena preview active`);
    });
  });

  // ---------- Resume Last Active Session ----------
  try {
    const lastRoom = localStorage.getItem("ipl2027_last_room");
    if (lastRoom) {
      const raw = localStorage.getItem(`ipl2027_session_${lastRoom}`);
      if (raw) {
        const s = JSON.parse(raw);
        if (s && s.room_code && s.team_code && s.member_id) {
          const fm = franchiseMap[s.team_code];
          const banner = document.getElementById("resumeBanner");
          document.getElementById("resumeTeamLogo").src = fm ? `${STATIC_BASE}${fm.logo}` : "";
          document.getElementById("resumeText").textContent =
            `${s.room_code} • ${s.team_code} (${s.role === "CAPTAIN" ? "Captain" : "Advisor"}) — ${s.display_name}`;
          document.getElementById("resumeLink").href = `/room/${encodeURIComponent(s.room_code)}/`;
          banner.classList.remove("hidden");
          document.getElementById("resumeDismissBtn").addEventListener("click", () => {
            localStorage.removeItem("ipl2027_last_room");
            banner.classList.add("hidden");
          });
        }
      }
    }
  } catch (_) {}

  // ---------- Modal Open/Close ----------
  const createModal = document.getElementById("createModal");
  const joinModal = document.getElementById("joinModal");

  function openModal(el) {
    el.classList.remove("hidden");
    document.body.style.overflow = "hidden";
  }
  function closeModal(el) {
    el.classList.add("hidden");
    document.body.style.overflow = "";
  }

  ["navCreateBtn", "heroCreateBtn"].forEach(id => {
    document.getElementById(id)?.addEventListener("click", () => {
      setCreateStep(1);
      openModal(createModal);
    });
  });
  ["navJoinBtn", "heroJoinBtn"].forEach(id => {
    document.getElementById(id)?.addEventListener("click", () => {
      openModal(joinModal);
      if (window.PREFILL_ROOM) {
        document.getElementById("joinRoomCodeInput").value = window.PREFILL_ROOM;
        lookupRoom();
      }
    });
  });
  document.querySelectorAll("[data-close-modal]").forEach(btn => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.closeModal);
      if (target) closeModal(target);
    });
  });
  [createModal, joinModal].forEach(m => {
    m.addEventListener("click", e => { if (e.target === m) closeModal(m); });
  });

  // ---------- Create Wizard ----------
  function setCreateStep(step) {
    createStep = step;
    document.getElementById("createStep1").classList.toggle("hidden", step !== 1);
    document.getElementById("createStep2").classList.toggle("hidden", step !== 2);
    document.getElementById("createStep1Pill").classList.toggle("active", step === 1);
    document.getElementById("createStep2Pill").classList.toggle("active", step === 2);
    document.getElementById("createBackBtn").classList.toggle("hidden", step === 1);
    document.getElementById("createNextBtn").classList.toggle("hidden", step === 2);
    document.getElementById("createSubmitBtn").classList.toggle("hidden", step !== 2);
    document.getElementById("createErrorBox").textContent = "";
    if (step === 2) renderCreatePool();
  }

  function renderCreateTeams() {
    const grid = document.getElementById("createTeamsGrid");
    grid.innerHTML = "";
    FRANCHISES.forEach(f => {
      const isSel = selectedTeams.has(f.code);
      const card = document.createElement("button");
      card.type = "button";
      card.className = `team-pick-card ${isSel ? "selected" : ""}`;
      card.style.setProperty("--pick-color", f.primary);
      card.innerHTML = `
        <img src="${STATIC_BASE}${f.logo}" alt="${f.code}">
        <div>
          <div class="t-code">${f.code}</div>
          <div class="t-meta">${f.city}</div>
        </div>
        <span class="check-dot">${isSel ? "✓" : ""}</span>
      `;
      card.addEventListener("click", () => {
        if (selectedTeams.has(f.code)) {
          selectedTeams.delete(f.code);
        } else {
          selectedTeams.add(f.code);
        }
        renderCreateTeams();
        syncHostTeamSelect();
      });
      grid.appendChild(card);
    });
    document.getElementById("selectedTeamsCount").textContent = selectedTeams.size;
    syncHostTeamSelect();
  }

  function syncHostTeamSelect() {
    const sel = document.getElementById("hostTeamSelect");
    const prev = sel.value;
    sel.innerHTML = "";
    FRANCHISES.filter(f => selectedTeams.has(f.code)).forEach(f => {
      const opt = document.createElement("option");
      opt.value = f.code;
      opt.textContent = `${f.code} — ${f.name}`;
      sel.appendChild(opt);
    });
    if (prev && selectedTeams.has(prev)) sel.value = prev;
    if (sel.value) applyTheme(sel.value);
  }

  document.getElementById("hostTeamSelect").addEventListener("change", e => applyTheme(e.target.value));
  document.getElementById("selectAllTeamsBtn").addEventListener("click", () => {
    selectedTeams = new Set(FRANCHISES.map(f => f.code));
    renderCreateTeams();
  });
  document.getElementById("selectTop4TeamsBtn").addEventListener("click", () => {
    selectedTeams = new Set(["CSK", "MI", "RCB", "KKR"]);
    renderCreateTeams();
  });
  document.getElementById("clearTeamsBtn").addEventListener("click", () => {
    selectedTeams = new Set();
    renderCreateTeams();
  });

  document.querySelectorAll("[data-host-mode]").forEach(opt => {
    opt.addEventListener("click", () => {
      hostMode = opt.dataset.hostMode;
      document.querySelectorAll("[data-host-mode]").forEach(o =>
        o.classList.toggle("selected", o.dataset.hostMode === hostMode)
      );
    });
  });

  function getRoomMaxSold() {
    return Math.max(1, selectedTeams.size) * MAX_PLAYERS_PER_TEAM;
  }

  function getRoomMinPool() {
    return Math.min(getRoomMaxSold(), 30);
  }

  function updatePoolBadge() {
    const cnt = selectedPlayers.size;
    const roomMaxSold = getRoomMaxSold();
    const minReq = getRoomMinPool();
    document.getElementById("selectedPoolCount").textContent = cnt;
    const badge = document.getElementById("poolValidBadge");
    if (cnt >= roomMaxSold && cnt <= TOTAL_PLAYERS) {
      badge.className = "badge-pill badge-success";
      badge.textContent = `Valid • Max Sold: ${roomMaxSold} (${selectedTeams.size}×15)`;
    } else if (cnt >= minReq && cnt < roomMaxSold) {
      badge.className = "badge-pill badge-warning";
      badge.textContent = `Low for ${selectedTeams.size}×15 (${roomMaxSold} slots)`;
    } else {
      badge.className = "badge-pill badge-danger";
      badge.textContent = `Need at least ${minReq} players`;
    }
  }

  function renderCreatePool() {
    const grid = document.getElementById("createPoolGrid");
    grid.innerHTML = "";
    const filtered = PLAYERS.filter(p => {
      if (poolRoleFilter !== "ALL" && p.role !== poolRoleFilter) return false;
      if (poolSearch && !p.name.toLowerCase().includes(poolSearch) && !p.country.toLowerCase().includes(poolSearch)) return false;
      return true;
    });

    filtered.forEach(p => {
      const isSel = selectedPlayers.has(p.id);
      const item = document.createElement("div");
      item.className = `pool-player-item ${isSel ? "selected" : ""}`;
      item.innerHTML = `
        <img src="${playerAvatarSrc(p)}" alt="${p.name}" onerror="this.onerror=null;this.src='${STATIC_BASE}${p.default_avatar}'">
        <div class="pool-player-info">
          <div class="pool-player-name">${p.name}</div>
          <div class="pool-player-sub">
            <span class="role-badge role-${p.role}">${p.role_short}</span>
            <span>★${p.star_rating}</span>
            <span>${p.is_overseas ? "✈ OS" : "🇮🇳 IND"}</span>
          </div>
        </div>
        <span style="font-weight:900;color:${isSel ? "var(--team-primary)" : "var(--text-dim)"};">${isSel ? "✓" : "+"}</span>
      `;
      item.addEventListener("click", () => {
        if (selectedPlayers.has(p.id)) {
          selectedPlayers.delete(p.id);
        } else {
          selectedPlayers.add(p.id);
        }
        renderCreatePool();
      });
      grid.appendChild(item);
    });
    updatePoolBadge();
  }

  document.querySelectorAll("#poolRoleFilters .chip-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      poolRoleFilter = btn.dataset.role;
      document.querySelectorAll("#poolRoleFilters .chip-btn").forEach(b =>
        b.classList.toggle("active", b === btn)
      );
      renderCreatePool();
    });
  });

  document.getElementById("poolSearchInput").addEventListener("input", e => {
    poolSearch = e.target.value.trim().toLowerCase();
    renderCreatePool();
  });
  document.getElementById("btnTop75").addEventListener("click", () => {
    selectedPlayers = new Set(PLAYERS.slice(0, Math.min(TOTAL_PLAYERS, 75)).map(p => p.id));
    renderCreatePool();
  });
  document.getElementById("btnTop85").addEventListener("click", () => {
    selectedPlayers = new Set(PLAYERS.slice(0, Math.min(TOTAL_PLAYERS, 150)).map(p => p.id));
    renderCreatePool();
  });
  document.getElementById("btnAll100").addEventListener("click", () => {
    selectedPlayers = new Set(PLAYERS.map(p => p.id));
    renderCreatePool();
  });
  document.getElementById("btnClearPool").addEventListener("click", () => {
    selectedPlayers = new Set();
    renderCreatePool();
  });

  // Pre-fill saved user name from localStorage if available
  try {
    const savedName = localStorage.getItem("ipl2027_user_name") || "";
    if (savedName) {
      document.getElementById("hostNameInput").value = savedName;
      document.getElementById("joinNameInput").value = savedName;
    }
  } catch (_) {}

  document.getElementById("createNextBtn").addEventListener("click", () => {
    const err = document.getElementById("createErrorBox");
    const hostName = document.getElementById("hostNameInput").value.trim();
    if (!hostName) {
      err.textContent = "Please enter your name (Team Owner Name).";
      document.getElementById("hostNameInput").focus();
      return;
    }
    if (selectedTeams.size < 2) {
      err.textContent = "Please select at least 2 participating franchises.";
      return;
    }
    const purse = parseFloat(document.getElementById("purseInput").value);
    if (isNaN(purse) || purse < 40 || purse > 500) {
      err.textContent = "Starting purse must be between ₹40 Cr and ₹500 Cr.";
      return;
    }
    localStorage.setItem("ipl2027_user_name", hostName);
    setCreateStep(2);
  });

  document.getElementById("createBackBtn").addEventListener("click", () => setCreateStep(1));

  document.getElementById("createSubmitBtn").addEventListener("click", async () => {
    const err = document.getElementById("createErrorBox");
    err.textContent = "";
    const hostName = document.getElementById("hostNameInput").value.trim();
    if (!hostName) {
      err.textContent = "Please enter your name (Team Owner Name).";
      setCreateStep(1);
      document.getElementById("hostNameInput").focus();
      return;
    }
    const minReq = getRoomMinPool();
    if (selectedPlayers.size < minReq || selectedPlayers.size > TOTAL_PLAYERS) {
      err.textContent = `Select between ${minReq} and ${TOTAL_PLAYERS} players (currently ${selectedPlayers.size}).`;
      return;
    }
    const btn = document.getElementById("createSubmitBtn");
    btn.disabled = true;
    btn.textContent = "Creating Room...";

    try {
      const resp = await fetch("/api/create-room/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        body: JSON.stringify({
          host_name: hostName,
          host_team: document.getElementById("hostTeamSelect").value,
          host_mode: hostMode,
          starting_purse: parseFloat(document.getElementById("purseInput").value) || 120,
          teams: Array.from(selectedTeams),
          player_ids: Array.from(selectedPlayers),
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        err.textContent = data.error || "Could not create room.";
        btn.disabled = false;
        btn.textContent = "🚀 Launch Auction Room";
        return;
      }
      // Persist session & owner name for reconnect safety
      localStorage.setItem("ipl2027_user_name", hostName);
      localStorage.setItem(`ipl2027_session_${data.room_code}`, JSON.stringify(data.session));
      localStorage.setItem("ipl2027_last_room", data.room_code);
      window.location.href = data.redirect_url;
    } catch (e) {
      err.textContent = "Network error while creating room.";
      btn.disabled = false;
      btn.textContent = "🚀 Launch Auction Room";
    }
  });

  // ---------- Join Flow ----------
  const joinRoomCodeInput = document.getElementById("joinRoomCodeInput");
  const joinStatusBox = document.getElementById("joinRoomStatus");
  const joinDetailsSection = document.getElementById("joinDetailsSection");
  const joinSubmitBtn = document.getElementById("joinSubmitBtn");
  const joinErrorBox = document.getElementById("joinErrorBox");

  async function lookupRoom() {
    const code = joinRoomCodeInput.value.trim().toUpperCase();
    joinRoomCodeInput.value = code;
    joinErrorBox.textContent = "";
    if (!code) {
      joinErrorBox.textContent = "Enter a room code (e.g. IPL-402).";
      return;
    }
    try {
      const resp = await fetch(`/api/room/${encodeURIComponent(code)}/info/`);
      const data = await resp.json();
      if (!resp.ok) {
        joinRoomData = null;
        joinDetailsSection.classList.add("hidden");
        joinStatusBox.classList.remove("hidden");
        joinStatusBox.innerHTML = `<div class="badge-pill badge-danger">${data.error || "Room not found"}</div>`;
        joinSubmitBtn.disabled = true;
        return;
      }
      joinRoomData = data;
      joinTeamCode = data.teams[0]?.code || null;
      joinStatusBox.classList.remove("hidden");
      joinStatusBox.innerHTML = `
        <div class="badge-pill badge-success">
          ✓ Found ${data.room_code} • ${data.status} • ${data.teams.length} Teams • ₹${data.starting_purse} Cr • ${data.pool_count} Players
        </div>`;
      joinDetailsSection.classList.remove("hidden");
      renderJoinTeams();
      updateJoinSubmitState();
    } catch (_) {
      joinErrorBox.textContent = "Network error checking room.";
    }
  }

  function renderJoinTeams() {
    const grid = document.getElementById("joinTeamsGrid");
    grid.innerHTML = "";
    if (!joinRoomData) return;
    joinRoomData.teams.forEach(t => {
      const isSel = joinTeamCode === t.code;
      const card = document.createElement("button");
      card.type = "button";
      card.className = `team-pick-card ${isSel ? "selected" : ""}`;
      card.style.setProperty("--pick-color", t.primary);
      const statusTxt = t.has_captain
        ? `${t.code} • ${t.captain_name}${t.member_count > 1 ? ` (+${t.member_count - 1})` : ""} (Co-Owner)`
        : "Open seat";
      card.innerHTML = `
        <img src="${STATIC_BASE}${t.logo}" alt="${t.code}">
        <div style="min-width:0;">
          <div class="t-code">${t.code}</div>
          <div class="t-meta">${statusTxt}</div>
        </div>
      `;
      card.addEventListener("click", () => {
        joinTeamCode = t.code;
        applyTheme(t.code);
        // If team is already selected by someone else, smoothly switch to War Room (Co-Owner)
        if (t.has_captain) {
          joinMode = "SQUAD";
          joinRole = "ADVISOR";
          syncJoinRoleUI();
        }
        renderJoinTeams();
        updateJoinSubmitState();
      });
      grid.appendChild(card);
    });
    if (joinTeamCode) applyTheme(joinTeamCode);
  }

  function syncJoinRoleUI() {
    document.getElementById("squadRoleRow").classList.toggle("hidden", joinMode !== "SQUAD");
    document.querySelectorAll("[data-join-mode]").forEach(el =>
      el.classList.toggle("selected", el.dataset.joinMode === joinMode)
    );
    document.querySelectorAll("[data-join-role]").forEach(el =>
      el.classList.toggle("selected", el.dataset.joinRole === joinRole)
    );
  }

  function updateJoinSubmitState() {
    joinSubmitBtn.disabled = !(joinRoomData && joinTeamCode);
  }

  document.getElementById("lookupRoomBtn").addEventListener("click", lookupRoom);
  joinRoomCodeInput.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); lookupRoom(); } });

  document.querySelectorAll("[data-join-mode]").forEach(el => {
    el.addEventListener("click", () => {
      joinMode = el.dataset.joinMode;
      syncJoinRoleUI();
    });
  });
  document.querySelectorAll("[data-join-role]").forEach(el => {
    el.addEventListener("click", () => {
      joinRole = el.dataset.joinRole;
      syncJoinRoleUI();
    });
  });

  joinSubmitBtn.addEventListener("click", async () => {
    joinErrorBox.textContent = "";
    const name = document.getElementById("joinNameInput").value.trim();
    if (!name) {
      joinErrorBox.textContent = "Please enter your display name.";
      return;
    }
    let existingMemberId = "";
    try {
      const prev = localStorage.getItem(`ipl2027_session_${joinRoomData.room_code}`);
      if (prev) existingMemberId = JSON.parse(prev).member_id || "";
    } catch (_) {}

    joinSubmitBtn.disabled = true;
    joinSubmitBtn.textContent = "Joining...";
    try {
      const resp = await fetch("/api/join-room/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        body: JSON.stringify({
          room_code: joinRoomData.room_code,
          team_code: joinTeamCode,
          display_name: name,
          mode: joinMode,
          role: joinMode === "SOLO" ? "CAPTAIN" : joinRole,
          existing_member_id: existingMemberId,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        joinErrorBox.textContent = data.error || "Could not join room.";
        joinSubmitBtn.disabled = false;
        joinSubmitBtn.textContent = "Enter War Room →";
        return;
      }
      localStorage.setItem("ipl2027_user_name", name);
      localStorage.setItem(`ipl2027_session_${data.room_code}`, JSON.stringify(data.session));
      localStorage.setItem("ipl2027_last_room", data.room_code);
      window.location.href = data.redirect_url;
    } catch (_) {
      joinErrorBox.textContent = "Network error while joining room.";
      joinSubmitBtn.disabled = false;
      joinSubmitBtn.textContent = "Enter War Room →";
    }
  });

  // Initial render
  renderCreateTeams();
  syncJoinRoleUI();

  // Auto-open join modal if redirected with ?room=CODE
  if (window.PREFILL_ROOM) {
    openModal(joinModal);
    lookupRoom();
  }
})();

