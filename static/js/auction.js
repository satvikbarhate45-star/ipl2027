/* =====================================================================
   IPL 2027 Auction Game — Real-Time WebSocket Client
   - Timestamp-based smooth 11s countdown (zero per-second broadcasts)
   - localStorage persistence & reconnect safety with STATE_SNAPSHOT
   - Dynamic team stadium themes, bid flashes, SOLD/UNSOLD stamp & confetti
   - Dual WhatsApp-style chat (Global + strictly private War Room)
   ===================================================================== */
(() => {
  const ROOM_CODE = window.ROOM_CODE;
  const STATIC_BASE = window.STATIC_BASE || "/static/";
  const FRANCHISES = JSON.parse(document.getElementById("roomFranchisesData").textContent);
  const franchiseMap = Object.fromEntries(FRANCHISES.map(f => [f.code, f]));

  // Load saved session
  let session = null;
  try {
    const raw = localStorage.getItem(`ipl2027_session_${ROOM_CODE}`);
    if (raw) session = JSON.parse(raw);
  } catch (_) {}

  if (!session || !session.member_id) {
    document.getElementById("noSessionView").classList.remove("hidden");
    document.getElementById("connBadge").classList.add("hidden");
    return;
  }

  // Client state
  let ws = null;
  let isConnected = false;
  let reconnectAttempts = 0;
  let reconnectTimer = null;
  let clockOffsetMs = 0; // server_now - Date.now()
  let timerRAF = null;
  let stampTimeout = null;
  let soundEnabled = true;

  let roomState = null;
  let teamsState = [];
  let poolState = { total: 0, remaining: 0, sold: 0, unsold: 0, role_counts: {} };
  let viewer = null;
  let activeChatTab = "TEAM";
  let activeMobTab = "colAuction";
  let expandedTeamCode = null;
  let expandedLbCode = null;
  let nomRoleFilter = "ALL";
  let lastPoolPlayers = [];

  // ---------- Helpers ----------
  function fmtCr(val) {
    const n = Number(val || 0);
    return `₹${n.toFixed(2)} Cr`;
  }

  function escapeHtml(str) {
    const d = document.createElement("div");
    d.textContent = str == null ? "" : String(str);
    return d.innerHTML;
  }

  function avatarSrc(p) {
    if (!p) return `${STATIC_BASE}images/avatars/bat.svg`;
    return p.image_url && p.image_url.trim()
      ? p.image_url
      : `${STATIC_BASE}${p.default_avatar || "images/avatars/bat.svg"}`;
  }

  function showToast(msg, type = "info") {
    const box = document.getElementById("toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  function applyTeamTheme(code) {
    if (!code || !franchiseMap[code]) return;
    document.documentElement.setAttribute("data-team", code);
    const wm = document.getElementById("teamWatermark");
    if (wm) {
      wm.style.backgroundImage = `url("${STATIC_BASE}${franchiseMap[code].logo}")`;
    }
  }

  // Optional crisp WebAudio sounds (no external audio files needed!)
  let audioCtx = null;
  function playTone(freq, dur = 0.09, type = "sine", vol = 0.06) {
    if (!soundEnabled) return;
    try {
      if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, audioCtx.currentTime);
      gain.gain.setValueAtTime(vol, audioCtx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + dur);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start();
      osc.stop(audioCtx.currentTime + dur);
    } catch (_) {}
  }
  function playSoldFanfare() {
    playTone(523.25, 0.14, "triangle", 0.08);
    setTimeout(() => playTone(659.25, 0.14, "triangle", 0.08), 90);
    setTimeout(() => playTone(783.99, 0.28, "triangle", 0.09), 180);
  }

  document.getElementById("soundToggleBtn").addEventListener("click", () => {
    soundEnabled = !soundEnabled;
    document.getElementById("soundToggleBtn").textContent = soundEnabled ? "🔊" : "🔇";
  });

  // Apply user's team theme immediately on load
  applyTeamTheme(session.team_code);

  // ---------- Confetti Canvas Burst ----------
  function launchConfetti(colors) {
    const canvas = document.getElementById("confettiCanvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = (canvas.width = window.innerWidth);
    const h = (canvas.height = window.innerHeight);
    const palette = (colors && colors.length) ? colors : ["#f59e0b", "#38bdf8", "#10b981", "#ffffff"];

    const pieces = Array.from({ length: 120 }, () => ({
      x: w * 0.5 + (Math.random() - 0.5) * 200,
      y: h * 0.42 + (Math.random() - 0.5) * 80,
      vx: (Math.random() - 0.5) * 16,
      vy: -Math.random() * 14 - 4,
      size: 6 + Math.random() * 7,
      color: palette[Math.floor(Math.random() * palette.length)],
      rot: Math.random() * Math.PI * 2,
      vrot: (Math.random() - 0.5) * 0.26,
      life: 1,
    }));

    function frame() {
      ctx.clearRect(0, 0, w, h);
      let alive = false;
      for (const p of pieces) {
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.36;
        p.rot += p.vrot;
        p.life -= 0.011;
        if (p.life > 0 && p.y < h + 40) {
          alive = true;
          ctx.save();
          ctx.globalAlpha = Math.max(0, p.life);
          ctx.translate(p.x, p.y);
          ctx.rotate(p.rot);
          ctx.fillStyle = p.color;
          ctx.fillRect(-p.size / 2, -p.size / 3, p.size, p.size * 0.65);
          ctx.restore();
        }
      }
      if (alive) requestAnimationFrame(frame);
      else ctx.clearRect(0, 0, w, h);
    }
    requestAnimationFrame(frame);
  }

  // ---------- Invite Copy ----------
  function copyInviteLink() {
    const url = `${window.location.origin}/?room=${encodeURIComponent(ROOM_CODE)}`;
    if (navigator.clipboard) {
      navigator.clipboard.writeText(url).then(
        () => showToast(`Copied invite link for ${ROOM_CODE}!`, "success"),
        () => showToast(`Room Code: ${ROOM_CODE}`, "info")
      );
    } else {
      showToast(`Room Code: ${ROOM_CODE}`, "info");
    }
  }
  document.getElementById("copyRoomCodeBtn")?.addEventListener("click", copyInviteLink);
  document.getElementById("copyInviteBtn")?.addEventListener("click", copyInviteLink);

  // ---------- Connection Status Badge ----------
  function setConnStatus(connected, label) {
    isConnected = connected;
    const badge = document.getElementById("connBadge");
    const txt = document.getElementById("connText");
    if (connected) {
      badge.classList.remove("reconnecting");
      txt.textContent = label || "Live";
    } else {
      badge.classList.add("reconnecting");
      txt.textContent = label || "Reconnecting...";
    }
    updateBidButtonState();
  }

  // ---------- WebSocket Setup & Auto-Reconnect ----------
  function connectWS() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/ws/auction/${ROOM_CODE}/`;

    setConnStatus(false, reconnectAttempts === 0 ? "Connecting..." : "Reconnecting...");
    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      reconnectAttempts = 0;
      setConnStatus(true, "Live");
      sendWS({
        type: "JOIN_ROOM",
        member_id: session.member_id,
        display_name: session.display_name || localStorage.getItem("ipl2027_user_name") || "",
      });
    };

    ws.onmessage = event => {
      let data;
      try { data = JSON.parse(event.data); } catch (_) { return; }
      if (data.server_now) {
        clockOffsetMs = data.server_now - Date.now();
      }
      handleServerEvent(data);
    };

    ws.onclose = () => {
      setConnStatus(false, "Reconnecting...");
      clearTimeout(reconnectTimer);
      const delay = Math.min(8000, 1000 * Math.pow(1.6, reconnectAttempts++));
      reconnectTimer = setTimeout(connectWS, delay);
    };

    ws.onerror = () => {
      try { ws.close(); } catch (_) {}
    };
  }

  function sendWS(payload) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  // ---------- Server Event Dispatcher ----------
  function handleServerEvent(data) {
    switch (data.type) {
      case "STATE_SNAPSHOT":
        applySnapshot(data);
        break;
      case "ROSTER_UPDATED":
        teamsState = data.teams || teamsState;
        syncViewerFromTeams();
        renderTeamsTracker();
        renderWaitingTeams();
        renderWarRoomMembers();
        break;
      case "PRESENCE_UPDATE":
        updateMemberPresence(data.member_id, data.is_online);
        break;
      case "AUCTION_STARTED":
        roomState.status = "LIVE";
        roomState.turn_team_code = data.turn_team_code;
        if (data.system_message) appendChatMessage(data.system_message);
        showToast("Auction is LIVE! Pick a player to begin.", "success");
        playSoldFanfare();
        renderStage();
        break;
      case "PLAYER_NOMINATED":
        clearTimeout(stampTimeout);
        document.getElementById("resultStampOverlay").classList.add("hidden");
        roomState.current_player = data.player;
        roomState.current_bid = data.current_bid;
        roomState.next_bid_amount = data.next_bid_amount;
        roomState.has_opening_bid = false;
        roomState.current_bidder = null;
        roomState.timer_ends_at = data.timer_ends_at;
        roomState.round_number = data.round_number;
        roomState.recent_bids = [];
        if (data.pool) poolState = data.pool;
        if (data.system_message) appendChatMessage(data.system_message);
        // Reset team votes for new player
        renderVotes({ BUY: 0, DROP: 0, MAX: 0, max_avg: null, votes: [] });
        renderStage(true);
        updateTopBar();
        startLocalTimer();
        playTone(440, 0.12, "triangle", 0.06);
        closePoolModal();
        break;
      case "BID_PLACED":
        if (!roomState) return;
        roomState.current_bid = data.current_bid;
        roomState.next_bid_amount = data.next_bid_amount;
        roomState.has_opening_bid = true;
        roomState.current_bidder = data.current_bidder;
        roomState.timer_ends_at = data.timer_ends_at;
        roomState.recent_bids = data.recent_bids || [];
        updateBidDisplay(true);
        renderTeamsTracker();
        startLocalTimer();
        playTone(620 + Math.min(300, data.current_bid * 8), 0.07, "sine", 0.06);
        if (data.current_bidder) {
          const bOwner = data.bidder_name || data.current_bidder.bidder_name || "";
          const bLabel = bOwner ? `${data.current_bidder.code} • ${bOwner}` : data.current_bidder.code;
          showToast(`${bLabel} bids ${fmtCr(data.current_bid)}`, "info");
        }
        break;
      case "PLAYER_RESULT":
        handlePlayerResult(data);
        break;
      case "TEAM_VOTE_UPDATE":
        renderVotes(data.team_votes);
        break;
      case "CHAT_MESSAGE":
        appendChatMessage(data.message);
        break;
      case "POOL_DATA":
        lastPoolPlayers = data.players || [];
        renderPoolModalPlayers();
        break;
      case "CAPTAIN_CHANGED":
        teamsState = data.teams || teamsState;
        syncViewerFromTeams();
        renderTopMyTeam();
        renderWarRoomMembers();
        renderWaitingTeams();
        updateBidButtonState();
        showToast(`${data.team_code} Captain is now ${data.new_captain_name}`, "info");
        break;
      case "TEAM_SWITCHED":
        teamsState = data.teams || teamsState;
        syncViewerFromTeams();
        renderTopMyTeam();
        updateTopBar();
        renderTeamsTracker();
        renderWaitingTeams();
        renderWarRoomMembers();
        if (!document.getElementById("switchTeamModal").classList.contains("hidden")) {
          renderSwitchTeamGrid();
        }
        if (viewer && data.member_id === viewer.member_id) {
          showToast(
            `Switched to ${data.new_team_code} (${data.new_role === "CAPTAIN" ? "Captain" : "Co-Owner"})!`,
            "success"
          );
        } else {
          showToast(
            `${data.display_name} switched ${data.old_team_code} → ${data.new_team_code}`,
            "info"
          );
        }
        break;
      case "AUCTION_PAUSED":
        if (!roomState) return;
        roomState.is_paused = true;
        roomState.paused_remaining_ms = data.paused_remaining_ms;
        renderFrozenTimer(data.paused_remaining_ms);
        renderStage(false);
        showToast("⏸ Auction paused by Host for a break.", "warn");
        break;
      case "AUCTION_RESUMED":
        if (!roomState) return;
        roomState.is_paused = false;
        roomState.paused_remaining_ms = null;
        roomState.timer_ends_at = data.timer_ends_at;
        renderStage(false);
        if (roomState.current_player && roomState.timer_ends_at) {
          startLocalTimer();
        } else {
          stopLocalTimer();
        }
        showToast("▶ Auction resumed!", "success");
        break;
      case "AUCTION_FINISHED":
        roomState.status = "FINISHED";
        stopLocalTimer();
        if (data.system_message) appendChatMessage(data.system_message);
        renderResults(data.results);
        renderStage();
        playSoldFanfare();
        if (data.results && data.results.champion) {
          launchConfetti(data.results.champion.meta?.confetti);
        }
        break;
      case "ERROR":
        showToast(data.message || "Action failed.", "error");
        if (data.code === "NOT_IN_ROOM") {
          setTimeout(() => {
            window.location.href = `/?room=${encodeURIComponent(ROOM_CODE)}`;
          }, 1600);
        }
        break;
    }
  }

  function applySnapshot(snap) {
    roomState = snap.room;
    teamsState = snap.teams || [];
    poolState = snap.pool || poolState;
    viewer = snap.viewer;

    if (viewer) {
      session.role = viewer.role;
      session.team_code = viewer.team_code;
      session.display_name = viewer.display_name;
      session.is_host = viewer.is_host;
      localStorage.setItem("ipl2027_user_name", viewer.display_name || "");
      localStorage.setItem(`ipl2027_session_${ROOM_CODE}`, JSON.stringify(session));
      applyTeamTheme(viewer.team_code);
    }

    renderTopMyTeam();
    updateTopBar();
    renderWaitingTeams();
    renderTeamsTracker();
    renderRecentSold(snap.recent_sold || []);
    renderWarRoomMembers();
    renderVotes(snap.team_votes);
    renderNeeds(snap.team_needs || []);

    // Populate chat feeds cleanly on snapshot
    const tmList = document.getElementById("teamMessagesList");
    const glList = document.getElementById("globalMessagesList");
    tmList.innerHTML = "";
    glList.innerHTML = "";
    (snap.team_messages || []).forEach(m => appendChatMessage(m, true));
    (snap.global_messages || []).forEach(m => appendChatMessage(m, true));
    scrollChatBottom(tmList);
    scrollChatBottom(glList);

    if (roomState.status === "FINISHED" && snap.results) {
      renderResults(snap.results);
    }
    renderStage(false);
    if (roomState.status === "LIVE" && roomState.is_paused) {
      renderFrozenTimer(roomState.paused_remaining_ms);
    } else if (roomState.status === "LIVE" && roomState.current_player && roomState.timer_ends_at) {
      startLocalTimer();
    } else {
      stopLocalTimer();
    }
  }

  function syncViewerFromTeams() {
    if (!viewer) return;
    const t = teamsState.find(x => x.id === viewer.team_id);
    if (!t) return;
    const me = t.members.find(m => m.member_id === viewer.member_id);
    if (me) {
      viewer.role = me.role;
      viewer.is_captain = me.role === "CAPTAIN";
      viewer.is_host = me.is_host;
    }
  }

  function getMyTeam() {
    return teamsState.find(t => t.code === (viewer?.team_code || session.team_code)) || null;
  }

  function updateMemberPresence(memberId, online) {
    for (const t of teamsState) {
      const m = t.members.find(x => x.member_id === memberId);
      if (m) m.is_online = online;
    }
    renderWaitingTeams();
    renderWarRoomMembers();
  }

  // ---------- Top Bar ----------
  function formatTeamOwners(team) {
    if (!team || !team.members || !team.members.length) return "";
    return team.members.map(m => m.display_name).join(", ");
  }

  function renderTopMyTeam() {
    const code = viewer?.team_code || session.team_code;
    const ownerName = viewer?.display_name || session.display_name || localStorage.getItem("ipl2027_user_name") || "";
    const fm = franchiseMap[code];
    document.getElementById("myTeamCode").textContent = ownerName ? `${code} • ${ownerName}` : (code || "—");
    if (fm) document.getElementById("myTeamLogo").src = `${STATIC_BASE}${fm.logo}`;
    const roleLabel = viewer?.is_captain ? "Captain" : "Advisor";
    document.getElementById("myRoleTag").textContent = viewer?.is_host ? `Host • ${roleLabel}` : roleLabel;
  }

  function updateTopBar() {
    const myTeam = getMyTeam();
    if (myTeam) {
      document.getElementById("topPurseVal").textContent = `₹${myTeam.purse_remaining.toFixed(1)} Cr`;
      document.getElementById("topSquadVal").textContent = `${myTeam.squad_count}/${roomState?.squad_limit || 15}`;
    }
    document.getElementById("topPoolVal").textContent = `${poolState.remaining} left`;
  }

  // ---------- Waiting Lobby ----------
  function renderWaitingTeams() {
    const grid = document.getElementById("waitingTeamsGrid");
    if (!grid) return;
    grid.innerHTML = "";
    teamsState.forEach(t => {
      const card = document.createElement("div");
      card.className = "waiting-team-card";
      card.style.setProperty("--t-color", t.primary);
      const memHtml = t.members.length
        ? t.members.map(m => `
            <div class="wt-member">
              <span class="online-dot ${m.is_online ? "online" : ""}"></span>
              <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(m.display_name)}</span>
              <span style="font-size:0.65rem;color:${m.role === "CAPTAIN" ? "#fde047" : "var(--text-muted)"};font-weight:800;">
                ${m.role === "CAPTAIN" ? "👑 CAP" : "ADV"}
              </span>
            </div>`).join("")
        : `<div class="dim-text" style="font-size:0.74rem;padding:4px 0;">Waiting for owner...</div>`;
      const ownersStr = formatTeamOwners(t);
      const headerLabel = ownersStr ? `${t.code} • ${escapeHtml(ownersStr)}` : t.code;
      card.innerHTML = `
        <div class="wt-head">
          <img src="${STATIC_BASE}${t.logo}" alt="${t.code}">
          <div style="min-width:0;">
            <strong style="font-family:var(--font-display);font-size:0.9rem;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${headerLabel}</strong>
            <div class="muted-text" style="font-size:0.68rem;">₹${t.starting_purse.toFixed(0)} Cr • ${t.name}</div>
          </div>
        </div>
        <div class="wt-members">${memHtml}</div>
      `;
      grid.appendChild(card);
    });

    const poolChips = document.getElementById("waitingPoolChips");
    if (poolChips) {
      const rc = poolState.role_counts || {};
      const maxSold = poolState.max_total_players || roomState?.max_total_players || (teamsState.length * (roomState?.squad_limit || 15));
      poolChips.innerHTML = `
        <span class="badge-pill">Pool: ${poolState.total} Players • Max Sold: ${maxSold} (${teamsState.length}×${roomState?.squad_limit || 15})</span>
        <span class="role-badge role-BAT">BAT ${rc.BAT || 0}</span>
        <span class="role-badge role-WK">WK ${rc.WK || 0}</span>
        <span class="role-badge role-AR">AR ${rc.AR || 0}</span>
        <span class="role-badge role-BOWL">BOWL ${rc.BOWL || 0}</span>
      `;
    }

    const startBtn = document.getElementById("startAuctionBtn");
    const waitNote = document.getElementById("waitingHostNote");
    if (viewer?.is_host) {
      startBtn.classList.remove("hidden");
      waitNote.classList.add("hidden");
    } else {
      startBtn.classList.add("hidden");
      waitNote.classList.remove("hidden");
    }
  }

  document.getElementById("startAuctionBtn").addEventListener("click", () => {
    sendWS({ type: "START_AUCTION" });
  });

  // ---------- Edit / Switch Team Modal (Lobby, before auction starts) ----------
  const switchTeamModal = document.getElementById("switchTeamModal");

  function renderSwitchTeamGrid() {
    const grid = document.getElementById("switchTeamsGrid");
    if (!grid) return;
    const myCode = viewer?.team_code || session.team_code;
    grid.innerHTML = "";
    teamsState.forEach(t => {
      const isMine = t.code === myCode;
      const card = document.createElement("button");
      card.type = "button";
      card.className = `team-pick-card ${isMine ? "selected" : ""}`;
      card.style.setProperty("--pick-color", t.primary);
      const statusTxt = isMine
        ? "Your current team"
        : (t.has_captain ? `👑 ${t.captain_name} (+${Math.max(0, t.member_count - 1)}) • War Room` : "Open seat");
      card.innerHTML = `
        <img src="${STATIC_BASE}${t.logo}" alt="${t.code}">
        <div style="min-width:0;">
          <div class="t-code">${t.code}</div>
          <div class="t-meta">${escapeHtml(statusTxt)}</div>
        </div>
        <span class="check-dot">${isMine ? "✓" : ""}</span>
      `;
      card.addEventListener("click", () => {
        if (isMine) {
          closeSwitchTeamModal();
          return;
        }
        sendWS({ type: "SWITCH_TEAM", team_code: t.code });
        closeSwitchTeamModal();
      });
      grid.appendChild(card);
    });
  }

  function openSwitchTeamModal() {
    if (!roomState || roomState.status !== "WAITING") {
      showToast("Teams can only be switched before the auction starts.", "warn");
      return;
    }
    renderSwitchTeamGrid();
    switchTeamModal.classList.remove("hidden");
  }

  function closeSwitchTeamModal() {
    switchTeamModal.classList.add("hidden");
  }

  document.getElementById("topEditTeamBtn")?.addEventListener("click", openSwitchTeamModal);
  document.getElementById("lobbyEditTeamBtn")?.addEventListener("click", openSwitchTeamModal);
  document.querySelectorAll("[data-close-switch]").forEach(btn => {
    btn.addEventListener("click", closeSwitchTeamModal);
  });
  switchTeamModal?.addEventListener("click", e => {
    if (e.target === switchTeamModal) closeSwitchTeamModal();
  });

  // ---------- Stage Rendering ----------
  function renderStage(animateNewPlayer = false) {
    if (!roomState) return;
    document.getElementById("waitingView").classList.toggle("hidden", roomState.status !== "WAITING");
    document.getElementById("liveView").classList.toggle("hidden", roomState.status !== "LIVE");
    document.getElementById("resultsView").classList.toggle("hidden", roomState.status !== "FINISHED");
    document.getElementById("mobileBidDock").classList.toggle("hidden", roomState.status !== "LIVE");
    document.getElementById("topEditTeamBtn")?.classList.toggle("hidden", roomState.status !== "WAITING");
    if (roomState.status !== "WAITING") {
      closeSwitchTeamModal();
    }

    if (roomState.status !== "LIVE") return;

    // Nomination bar
    const isPaused = Boolean(roomState.is_paused);
    document.getElementById("roundBadge").textContent = `Round #${roomState.round_number || 0}`;
    const canNominate = Boolean(
      !isPaused && viewer && (viewer.is_host || (viewer.team_code === roomState.turn_team_code && viewer.is_captain))
    );
    const pauseBtn = document.getElementById("pauseToggleBtn");
    if (pauseBtn) {
      pauseBtn.classList.toggle("hidden", !viewer?.is_host);
      pauseBtn.textContent = isPaused ? "▶ Resume" : "⏸ Pause";
      pauseBtn.className = isPaused ? "btn btn-gold btn-sm" : "btn btn-secondary btn-sm";
      if (!viewer?.is_host) pauseBtn.classList.add("hidden");
    }
    const pausedBanner = document.getElementById("pausedBanner");
    if (pausedBanner) {
      pausedBanner.classList.toggle("hidden", !isPaused);
      document.getElementById("bannerResumeBtn")?.classList.toggle("hidden", !isPaused || !viewer?.is_host);
      const subEl = document.getElementById("pausedSubText");
      if (subEl) {
        if (roomState.current_player && roomState.paused_remaining_ms != null) {
          subEl.textContent = `Timer frozen at ${(Math.max(0, roomState.paused_remaining_ms) / 1000).toFixed(1)}s • Bidding & nominations paused.`;
        } else {
          subEl.textContent = "Timer frozen & bidding temporarily paused by Host.";
        }
      }
    }
    document.getElementById("endAuctionBtn").classList.toggle("hidden", !viewer?.is_host);
    document.getElementById("openPoolModalBtn").disabled = !canNominate || Boolean(roomState.current_player);
    document.getElementById("randomPlayerBtn").disabled = !canNominate || Boolean(roomState.current_player);
    document.getElementById("idleRandomBtn").disabled = !canNominate;
    document.getElementById("idleManualBtn").disabled = !canNominate;

    document.getElementById("turnIndicator").textContent = isPaused
      ? "⏸ Paused for a break"
      : (roomState.current_player
        ? `Bidding active • ${poolState.remaining} left in pool`
        : (canNominate ? "Your turn to nominate!" : `Waiting for Host / ${roomState.turn_team_code || "Host"} to pick`));

    const hasPlayer = Boolean(roomState.current_player);
    document.getElementById("idleNominationCard").classList.toggle("hidden", hasPlayer);
    document.getElementById("activePod").classList.toggle("hidden", !hasPlayer);

    if (hasPlayer) {
      const p = roomState.current_player;
      const pod = document.getElementById("activePod");
      const img = document.getElementById("podPlayerImg");
      img.onerror = () => { img.onerror = null; img.src = `${STATIC_BASE}${p.default_avatar}`; };
      img.src = avatarSrc(p);

      document.getElementById("podPlayerRating").textContent = `★${p.star_rating}`;
      const rBadge = document.getElementById("podRoleBadge");
      rBadge.className = `role-badge role-${p.role}`;
      rBadge.textContent = p.role_short;
      document.getElementById("podCountryBadge").textContent = `${p.is_overseas ? "✈ " : "🇮🇳 "}${p.country}`;
      document.getElementById("podPrevTeam").textContent = p.previous_team ? `Ex-${p.previous_team}` : "IPL 2027";
      document.getElementById("podBaseBadge").textContent = `Base ${fmtCr(p.base_price)}`;
      document.getElementById("podPlayerName").textContent = p.name;
      document.getElementById("podStatsLine").textContent = p.stats_summary || "";
      document.getElementById("podBatVal").textContent = p.batting_rating;
      document.getElementById("podBowlVal").textContent = p.bowling_rating;
      document.getElementById("podBatBar").style.width = `${p.batting_rating}%`;
      document.getElementById("podBowlBar").style.width = `${p.bowling_rating}%`;

      if (animateNewPlayer) {
        pod.classList.remove("player-enter");
        void pod.offsetWidth;
        pod.classList.add("player-enter");
      }

      updateBidDisplay(false);
    } else {
      updateBidButtonState();
    }
  }

  function updateBidDisplay(flash = false) {
    if (!roomState || !roomState.current_player) return;
    const pod = document.getElementById("activePod");
    const cb = roomState.current_bidder;
    const leaderLogo = document.getElementById("bidLeaderLogo");
    const leaderText = document.getElementById("bidLeaderText");
    const leaderBadge = document.getElementById("bidLeaderBadge");

    document.getElementById("bidLabel").textContent = roomState.has_opening_bid ? "CURRENT BID" : "BASE PRICE";
    document.getElementById("bidAmountVal").textContent = fmtCr(roomState.current_bid);

    if (cb) {
      const cbTeamObj = teamsState.find(t => t.code === cb.code);
      const cbOwner = cb.bidder_name || formatTeamOwners(cbTeamObj);
      pod.style.setProperty("--bid-color", cb.primary);
      pod.style.setProperty("--bid-glow", cb.glow || "rgba(56,189,248,0.45)");
      leaderLogo.src = `${STATIC_BASE}${cb.logo}`;
      leaderLogo.classList.remove("hidden");
      leaderText.textContent = cbOwner ? `${cb.code} • ${cbOwner}` : cb.code;
      leaderText.style.color = cb.primary;
      if (flash) {
        pod.classList.remove("bid-flash");
        leaderBadge.classList.remove("pop");
        void pod.offsetWidth;
        pod.classList.add("bid-flash");
        leaderBadge.classList.add("pop");
      }
    } else {
      pod.style.setProperty("--bid-color", "rgba(255,255,255,0.22)");
      pod.style.setProperty("--bid-glow", "transparent");
      leaderLogo.classList.add("hidden");
      leaderText.textContent = "No bids yet";
      leaderText.style.color = "var(--text)";
    }

    // Recent bid pills
    const ticker = document.getElementById("recentBidsTicker");
    ticker.innerHTML = (roomState.recent_bids || []).map(b => `
      <span class="bid-tick" style="border-color:${b.team_color}">
        <img src="${STATIC_BASE}${b.team_logo}" alt="${b.team_code}">
        <strong>${escapeHtml(b.team_code)}${b.bidder_name && b.bidder_name !== b.team_code ? ` • ${escapeHtml(b.bidder_name)}` : ""}</strong> ${fmtCr(b.amount)}
      </span>
    `).join("");

    updateBidButtonState();
  }

  function updateBidButtonState() {
    const deskBtn = document.getElementById("desktopBidBtn");
    const mobBtn = document.getElementById("mobileBidBtn");
    const helper = document.getElementById("bidHelperText");
    if (!deskBtn || !mobBtn) return;

    let disabled = true;
    let label = "BID +₹0.25 Cr";
    let helpText = "";

    const myTeam = getMyTeam();
    const nowServer = Date.now() + clockOffsetMs;
    const timerAlive = roomState?.timer_ends_at && nowServer < roomState.timer_ends_at;

    if (!isConnected) {
      helpText = "Reconnecting — bidding temporarily disabled.";
    } else if (roomState?.is_paused) {
      label = "⏸ AUCTION PAUSED";
      helpText = "Waiting for Host to resume the auction...";
    } else if (!roomState || roomState.status !== "LIVE" || !roomState.current_player) {
      helpText = "Waiting for next player nomination.";
    } else {
      const nextAmt = roomState.next_bid_amount || 1.0;
      label = roomState.has_opening_bid
        ? `BID +₹0.25 Cr → ${fmtCr(nextAmt)}`
        : `BID ${fmtCr(nextAmt)} (BASE)`;

      if (!timerAlive) {
        helpText = "Finalizing hammer...";
      } else if (!viewer?.is_captain) {
        helpText = "Advisor Mode — only your team's Captain can place bids. Use War Room voting!";
      } else if (roomState.has_opening_bid && roomState.current_bidder?.code === myTeam?.code) {
        helpText = "You hold the highest bid! Wait for another franchise.";
      } else if (myTeam && myTeam.squad_count >= (roomState.squad_limit || 15)) {
        helpText = "Squad full (15/15)!";
      } else if (myTeam && myTeam.purse_remaining < nextAmt) {
        helpText = `Insufficient purse (${fmtCr(myTeam.purse_remaining)} left).`;
      } else {
        disabled = false;
        helpText = `Tap to raise bid for ${myTeam?.code || ""} • Purse left: ${fmtCr(myTeam?.purse_remaining || 0)}`;
      }
    }

    deskBtn.disabled = disabled;
    mobBtn.disabled = disabled;
    deskBtn.textContent = label;
    mobBtn.textContent = label;
    if (helper) helper.textContent = helpText;
  }

  function handleBidClick() {
    playTone(520, 0.05, "square", 0.03);
    sendWS({ type: "PLACE_BID" });
  }
  document.getElementById("desktopBidBtn").addEventListener("click", handleBidClick);
  document.getElementById("mobileBidBtn").addEventListener("click", handleBidClick);

  // ---------- Timestamp-Based Smooth 11s Countdown ----------
  function stopLocalTimer() {
    if (timerRAF) cancelAnimationFrame(timerRAF);
    timerRAF = null;
    document.getElementById("timerValue").textContent = "—";
    document.getElementById("mobileTimerBadge").textContent = "—";
    document.getElementById("timerBadge").classList.remove("urgent");
    document.getElementById("mobileTimerBadge").classList.remove("urgent");
    document.getElementById("timerFill").style.width = "0%";
    document.getElementById("timerFill").classList.remove("urgent");
  }

  function renderFrozenTimer(remMs) {
    if (timerRAF) cancelAnimationFrame(timerRAF);
    timerRAF = null;
    const totalMs = roomState?.timer_duration_ms || 11000;
    if (remMs == null) {
      document.getElementById("timerValue").textContent = "PAUSED";
      document.getElementById("mobileTimerBadge").textContent = "⏸";
      document.getElementById("timerBadge").classList.remove("urgent");
      document.getElementById("mobileTimerBadge").classList.remove("urgent");
      return;
    }
    const clamped = Math.max(0, remMs);
    const remSec = clamped / 1000;
    const pct = Math.max(0, Math.min(100, (clamped / totalMs) * 100));
    document.getElementById("timerValue").textContent = `${remSec.toFixed(1)}s`;
    document.getElementById("mobileTimerBadge").textContent = `⏸ ${Math.ceil(remSec)}s`;
    document.getElementById("timerFill").style.width = `${pct}%`;
    document.getElementById("timerBadge").classList.remove("urgent");
    document.getElementById("mobileTimerBadge").classList.remove("urgent");
    document.getElementById("timerFill").classList.remove("urgent");
  }

  function startLocalTimer() {
    if (roomState?.is_paused) {
      renderFrozenTimer(roomState.paused_remaining_ms);
      return;
    }
    if (timerRAF) cancelAnimationFrame(timerRAF);
    const totalMs = roomState?.timer_duration_ms || 11000;
    let lastWholeSec = -1;

    function tick() {
      if (!roomState || !roomState.timer_ends_at || !roomState.current_player) {
        stopLocalTimer();
        return;
      }
      const remMs = Math.max(0, roomState.timer_ends_at - (Date.now() + clockOffsetMs));
      const remSec = remMs / 1000;
      const pct = Math.max(0, Math.min(100, (remMs / totalMs) * 100));
      const urgent = remMs > 0 && remMs <= 3000;

      document.getElementById("timerValue").textContent = `${remSec.toFixed(1)}s`;
      document.getElementById("mobileTimerBadge").textContent = `${Math.ceil(remSec)}s`;
      document.getElementById("timerFill").style.width = `${pct}%`;

      document.getElementById("timerBadge").classList.toggle("urgent", urgent);
      document.getElementById("mobileTimerBadge").classList.toggle("urgent", urgent);
      document.getElementById("timerFill").classList.toggle("urgent", urgent);

      // Subtle urgent tick beep in last 3 seconds
      const whole = Math.ceil(remSec);
      if (urgent && whole !== lastWholeSec && whole >= 1) {
        lastWholeSec = whole;
        playTone(880, 0.06, "sine", 0.04);
      }

      if (remMs <= 0) {
        updateBidButtonState();
        timerRAF = null;
        return;
      }
      timerRAF = requestAnimationFrame(tick);
    }
    timerRAF = requestAnimationFrame(tick);
  }

  // ---------- Handle SOLD / UNSOLD Result ----------
  function handlePlayerResult(data) {
    stopLocalTimer();
    const res = data.result;
    teamsState = data.teams || teamsState;
    poolState = data.pool || poolState;
    roomState.turn_team_code = data.turn_team_code;
    if (data.system_message) appendChatMessage(data.system_message);

    // Update needs assistant for my team
    const myCode = viewer?.team_code || session.team_code;
    if (data.team_needs_map && myCode && data.team_needs_map[myCode]) {
      renderNeeds(data.team_needs_map[myCode]);
    }

    renderTeamsTracker();
    renderRecentSold(data.recent_sold || []);
    updateTopBar();

    // Animated SOLD / UNSOLD Stamp + Confetti
    const overlay = document.getElementById("resultStampOverlay");
    const stamp = document.getElementById("stampBadge");
    const sub = document.getElementById("stampSub");
    if (res && !document.getElementById("activePod").classList.contains("hidden")) {
      overlay.classList.remove("hidden");
      if (res.outcome === "SOLD") {
        stamp.className = "stamp-badge sold";
        stamp.textContent = "SOLD!";
        const winOwners = res.team.owner_names || "";
        const winLabel = winOwners ? `${res.team.code} • ${escapeHtml(winOwners)}` : res.team.code;
        sub.innerHTML = `<img src="${STATIC_BASE}${res.team.logo}" alt=""><span>${escapeHtml(res.player.name)} → <strong style="color:${res.team.primary}">${winLabel}</strong> for <strong style="color:#fde047">${fmtCr(res.price)}</strong></span>`;
        launchConfetti(res.team.confetti);
        playSoldFanfare();
      } else {
        stamp.className = "stamp-badge unsold";
        stamp.textContent = "UNSOLD!";
        sub.innerHTML = `<span>${escapeHtml(res.player.name)} received no bids</span>`;
        playTone(190, 0.28, "sawtooth", 0.05);
      }
    }

    clearTimeout(stampTimeout);
    stampTimeout = setTimeout(() => {
      overlay.classList.add("hidden");
      roomState.current_player = null;
      roomState.current_bidder = null;
      roomState.timer_ends_at = null;
      roomState.has_opening_bid = false;
      if (data.finished && data.results) {
        roomState.status = "FINISHED";
        renderResults(data.results);
      }
      renderStage();
    }, 2400);
  }

  // ---------- Nomination Controls & Pool Modal ----------
  function doRandomPick() {
    sendWS({ type: "RANDOM_PLAYER" });
  }
  document.getElementById("randomPlayerBtn").addEventListener("click", doRandomPick);
  document.getElementById("idleRandomBtn").addEventListener("click", doRandomPick);
  document.getElementById("modalRandomPickBtn").addEventListener("click", () => {
    doRandomPick();
    closePoolModal();
  });

  const poolModal = document.getElementById("poolModal");
  function openPoolModal() {
    poolModal.classList.remove("hidden");
    requestPool();
  }
  function closePoolModal() {
    poolModal.classList.add("hidden");
  }
  function requestPool() {
    sendWS({
      type: "GET_POOL",
      role: nomRoleFilter,
      search: document.getElementById("nomSearchInput").value.trim(),
    });
  }
  function renderPoolModalPlayers() {
    const grid = document.getElementById("nomPoolGrid");
    document.getElementById("nomPoolCountText").textContent = `${lastPoolPlayers.length} unsold player${lastPoolPlayers.length === 1 ? "" : "s"} shown`;
    if (!lastPoolPlayers.length) {
      grid.innerHTML = `<div class="muted-text" style="grid-column:1/-1;text-align:center;padding:20px;">No unsold players match this filter.</div>`;
      return;
    }
    grid.innerHTML = "";
    lastPoolPlayers.forEach(p => {
      const card = document.createElement("div");
      card.className = "pool-player-item";
      card.style.cursor = "default";
      card.innerHTML = `
        <img src="${avatarSrc(p)}" alt="${escapeHtml(p.name)}" onerror="this.onerror=null;this.src='${STATIC_BASE}${p.default_avatar}'">
        <div class="pool-player-info">
          <div class="pool-player-name">${escapeHtml(p.name)}</div>
          <div class="pool-player-sub">
            <span class="role-badge role-${p.role}">${p.role_short}</span>
            <span>★${p.star_rating}</span>
            <span>${p.is_overseas ? "✈ OS" : "🇮🇳 IND"}</span>
          </div>
        </div>
        <button type="button" class="btn btn-primary btn-sm" style="padding:5px 9px;font-size:0.7rem;">SEND</button>
      `;
      card.querySelector("button").addEventListener("click", () => {
        sendWS({ type: "NOMINATE_PLAYER", player_id: p.id });
      });
      grid.appendChild(card);
    });
  }

  document.getElementById("openPoolModalBtn").addEventListener("click", openPoolModal);
  document.getElementById("idleManualBtn").addEventListener("click", openPoolModal);
  document.querySelector("[data-close-pool]").addEventListener("click", closePoolModal);
  poolModal.addEventListener("click", e => { if (e.target === poolModal) closePoolModal(); });

  document.querySelectorAll("#nomRoleFilters .chip-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      nomRoleFilter = btn.dataset.nomRole;
      document.querySelectorAll("#nomRoleFilters .chip-btn").forEach(b =>
        b.classList.toggle("active", b === btn)
      );
      requestPool();
    });
  });
  let searchDebounce = null;
  document.getElementById("nomSearchInput").addEventListener("input", () => {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(requestPool, 180);
  });

  document.getElementById("pauseToggleBtn")?.addEventListener("click", () => {
    if (!roomState) return;
    sendWS({ type: roomState.is_paused ? "RESUME_AUCTION" : "PAUSE_AUCTION" });
  });
  document.getElementById("bannerResumeBtn")?.addEventListener("click", () => {
    sendWS({ type: "RESUME_AUCTION" });
  });

  document.getElementById("endAuctionBtn").addEventListener("click", () => {
    if (confirm("End the auction now and calculate final team rankings out of 100?")) {
      sendWS({ type: "END_AUCTION" });
    }
  });

  // ---------- LEFT PANEL: Teams & Purse Tracker ----------
  function renderTeamsTracker() {
    const list = document.getElementById("teamsTrackerList");
    document.getElementById("teamsCountBadge").textContent = `${teamsState.length} Teams`;
    const myCode = viewer?.team_code || session.team_code;
    const leadCode = roomState?.current_bidder?.code;

    list.innerHTML = "";
    teamsState.forEach(t => {
      const isMine = t.code === myCode;
      const isLead = leadCode && t.code === leadCode;
      const isExpanded = expandedTeamCode === t.code;

      const card = document.createElement("div");
      card.className = `team-tracker-card ${isMine ? "is-mine" : ""} ${isLead ? "is-leading" : ""}`;
      card.style.setProperty("--t-color", t.primary);
      card.style.setProperty("--t-glow", t.glow);

      const topBuyHtml = t.top_buy
        ? `<div class="tt-topbuy"><span>🔥 Top: ${escapeHtml(t.top_buy.name)}</span><strong>${fmtCr(t.top_buy.sold_price)}</strong></div>`
        : "";

      let rosterHtml = "";
      if (isExpanded) {
        const groups = ["BAT", "WK", "AR", "BOWL"].map(rc => {
          const arr = t.players_by_role[rc] || [];
          const chips = arr.length
            ? arr.map(pl => `<span class="roster-player-chip">${escapeHtml(pl.name)} <strong style="color:#fde047">₹${pl.sold_price.toFixed(1)}</strong></span>`).join("")
            : `<span class="dim-text" style="font-size:0.66rem;">None yet</span>`;
          return `<div class="roster-role-group"><strong>${rc} (${arr.length})</strong><div class="roster-chip-list">${chips}</div></div>`;
        }).join("");
        rosterHtml = `<div class="tt-roster-expand">${groups}</div>`;
      }

      const ownersStr = formatTeamOwners(t);
      card.innerHTML = `
        <div class="tt-top">
          <img class="tt-logo" src="${STATIC_BASE}${t.logo}" alt="${t.code}">
          <div class="tt-title-wrap">
            <div class="tt-name-row">
              <span class="tt-code" style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${t.code}${ownersStr ? ` <span class="muted-text" style="font-weight:600;font-size:0.78rem;">• ${escapeHtml(ownersStr)}</span>` : ""} ${isMine ? '<span class="badge-pill badge-team" style="padding:1px 6px;font-size:0.58rem;">YOU</span>' : ''} ${isLead ? '<span style="font-size:0.68rem;color:#fde047;">🔨 LEAD</span>' : ''}</span>
              <span class="tt-count tabular">${t.squad_count}/${roomState?.squad_limit || 15}</span>
            </div>
            <div class="tt-purse-row tabular">
              <span class="tt-purse-rem">₹${t.purse_remaining.toFixed(2)} Cr left</span>
              <span class="tt-purse-spent">Spent ₹${t.spent_purse.toFixed(1)}</span>
            </div>
          </div>
        </div>
        <div class="purse-bar">
          <div class="purse-bar-fill" style="width:${t.purse_pct_remaining}%;background:linear-gradient(90deg, ${t.primary}, ${t.accent});"></div>
        </div>
        <div class="tt-roles">
          <div class="tt-role-pill">BAT ${t.role_counts.BAT}</div>
          <div class="tt-role-pill">WK ${t.role_counts.WK}</div>
          <div class="tt-role-pill">AR ${t.role_counts.AR}</div>
          <div class="tt-role-pill">BOWL ${t.role_counts.BOWL}</div>
        </div>
        ${topBuyHtml}
        ${rosterHtml}
      `;
      card.addEventListener("click", () => {
        expandedTeamCode = isExpanded ? null : t.code;
        renderTeamsTracker();
      });
      list.appendChild(card);
    });
  }

  function renderRecentSold(items) {
    const box = document.getElementById("recentSoldList");
    const maxSold = poolState.max_total_players || roomState?.max_total_players || (teamsState.length * (roomState?.squad_limit || 15));
    document.getElementById("soldFeedCount").textContent = `${poolState.sold}/${maxSold} sold`;
    if (!items || !items.length) {
      box.innerHTML = `<div class="muted-text" style="font-size:0.78rem;text-align:center;padding:12px 0;">No players sold yet.</div>`;
      return;
    }
    box.innerHTML = items.map(it => `
      <div class="sold-feed-item">
        <img class="sold-feed-avatar" src="${avatarSrc(it)}" alt="" onerror="this.onerror=null;this.src='${STATIC_BASE}${it.default_avatar}'">
        <div class="sold-feed-info">
          <strong>${escapeHtml(it.name)}</strong>
          <span>${it.role_short} → ${it.team_code}${it.owner_names ? ` • ${escapeHtml(it.owner_names)}` : ""}</span>
        </div>
        <img class="sold-feed-team" src="${STATIC_BASE}${it.team_logo}" alt="${it.team_code}">
        <div class="sold-feed-price tabular">₹${Number(it.sold_price).toFixed(2)}</div>
      </div>
    `).join("");
  }

  // ---------- RIGHT PANEL: Chat, War Room Voting, Needs Assistant ----------
  function renderWarRoomMembers() {
    const wrap = document.getElementById("warRoomMembers");
    const myTeam = getMyTeam();
    if (!myTeam || !wrap) return;
    wrap.innerHTML = myTeam.members.map(m => {
      const canPass = (viewer?.is_captain || viewer?.is_host) && m.role !== "CAPTAIN";
      return `
        <span class="tm-pill">
          <span class="online-dot ${m.is_online ? "online" : ""}"></span>
          <span>${escapeHtml(m.display_name)}${m.role === "CAPTAIN" ? " 👑" : ""}</span>
          ${canPass ? `<button type="button" data-pass-cap="${escapeHtml(m.member_id)}" title="Make Captain">⇄</button>` : ""}
        </span>
      `;
    }).join("");
    wrap.querySelectorAll("[data-pass-cap]").forEach(btn => {
      btn.addEventListener("click", () => {
        sendWS({ type: "PASS_CAPTAIN", target_member_id: btn.dataset.passCap });
      });
    });
  }

  function renderVotes(summary) {
    if (!summary) return;
    document.getElementById("voteBuyCnt").textContent = summary.BUY || 0;
    document.getElementById("voteDropCnt").textContent = summary.DROP || 0;
    document.getElementById("voteMaxCnt").textContent = summary.MAX || 0;
    document.getElementById("voteMaxAvgText").textContent = summary.max_avg
      ? `Avg Max: ₹${Number(summary.max_avg).toFixed(2)} Cr`
      : "";
    const votersEl = document.getElementById("voteVotersList");
    if (votersEl) {
      const teamCode = viewer?.team_code || session.team_code || "";
      votersEl.innerHTML = (summary.votes || []).map(v => {
        const label = v.vote_type === "MAX" && v.max_price != null
          ? `MAX ₹${Number(v.max_price).toFixed(2)}`
          : v.vote_type;
        const col = v.vote_type === "BUY" ? "#6ee7b7" : (v.vote_type === "DROP" ? "#fca5a5" : "#fde68a");
        return `<span class="tm-pill" style="color:${col};border-color:${col}55;">${escapeHtml(v.voter_name)} (${escapeHtml(teamCode)}): <strong>${label}</strong></span>`;
      }).join("");
    }
  }

  function renderNeeds(hints) {
    const box = document.getElementById("needsBox");
    if (!box) return;
    if (!hints || !hints.length) {
      box.innerHTML = "";
      return;
    }
    box.innerHTML = hints.map(h => `
      <div class="need-item ${escapeHtml(h.level)}">
        <strong>${escapeHtml(h.title)}</strong>
        <span>${escapeHtml(h.text)}</span>
      </div>
    `).join("");
  }

  document.querySelectorAll("[data-vote]").forEach(btn => {
    btn.addEventListener("click", () => {
      sendWS({ type: "TEAM_VOTE", vote_type: btn.dataset.vote });
      playTone(540, 0.05, "sine", 0.04);
    });
  });
  document.getElementById("toggleMaxVoteBtn").addEventListener("click", () => {
    document.getElementById("voteMaxRow").classList.toggle("hidden");
  });
  document.getElementById("submitMaxVoteBtn").addEventListener("click", () => {
    const val = parseFloat(document.getElementById("voteMaxInput").value);
    if (isNaN(val) || val < 1) {
      showToast("Enter a max price of at least ₹1.00 Cr.", "warn");
      return;
    }
    sendWS({ type: "TEAM_VOTE", vote_type: "MAX", max_price: val });
    document.getElementById("voteMaxRow").classList.add("hidden");
    showToast(`Voted MAX ₹${val.toFixed(2)} Cr in War Room`, "success");
  });

  function scrollChatBottom(el) {
    if (el) el.scrollTop = el.scrollHeight;
  }

  function appendChatMessage(msg, silent = false) {
    if (!msg) return;
    const isTeam = msg.channel === "TEAM";
    const targetList = isTeam
      ? document.getElementById("teamMessagesList")
      : document.getElementById("globalMessagesList");

    if (msg.channel === "SYSTEM") {
      const m = msg.meta || {};
      const card = document.createElement("div");
      card.className = "msg-system-card";
      if (m.team_color) card.style.setProperty("--sys-color", m.team_color);
      const av = m.player_image || (m.player_avatar ? `${STATIC_BASE}${m.player_avatar}` : "");
      card.innerHTML = `
        ${av ? `<img class="sys-avatar" src="${av}" alt="" onerror="this.style.display='none'">` : ""}
        <div style="flex:1;min-width:0;">
          <strong>${escapeHtml(msg.text)}</strong>
          <span>${m.kind || "ALERT"} • ${escapeHtml(msg.time_str || "")}</span>
        </div>
        ${m.team_logo ? `<img class="sys-logo" src="${STATIC_BASE}${m.team_logo}" alt="${escapeHtml(m.team_code || "")}">` : ""}
      `;
      targetList.appendChild(card);
    } else {
      const isMine = msg.sender_name === viewer?.display_name && msg.team_code === viewer?.team_code;
      const bubble = document.createElement("div");
      bubble.className = `msg-bubble ${isMine ? "mine" : ""}`;
      bubble.innerHTML = `
        <div class="msg-head">
          <span class="sender">${escapeHtml(msg.sender_name)}${msg.team_code ? ` <small class="dim-text">(${escapeHtml(msg.team_code)})</small>` : ""}</span>
          <span class="msg-time">${escapeHtml(msg.time_str || "")}</span>
        </div>
        <div>${escapeHtml(msg.text)}</div>
      `;
      targetList.appendChild(bubble);
    }
    scrollChatBottom(targetList);

    if (!silent) {
      if (isTeam && activeChatTab !== "TEAM") {
        document.getElementById("unreadTeamDot").classList.remove("hidden");
      }
      if (!isTeam && activeChatTab !== "GLOBAL") {
        document.getElementById("unreadGlobalDot").classList.remove("hidden");
      }
      if (activeMobTab !== "colChat") {
        document.getElementById("mobChatUnreadDot").classList.remove("hidden");
      }
    }
  }

  function switchChatTab(tab) {
    activeChatTab = tab;
    document.getElementById("tabWarRoom").classList.toggle("active", tab === "TEAM");
    document.getElementById("tabGlobalChat").classList.toggle("active", tab === "GLOBAL");
    document.getElementById("warRoomTools").classList.toggle("hidden", tab !== "TEAM");
    document.getElementById("teamMessagesList").classList.toggle("hidden", tab !== "TEAM");
    document.getElementById("globalMessagesList").classList.toggle("hidden", tab !== "GLOBAL");
    document.getElementById("chatInput").placeholder =
      tab === "TEAM" ? `Private message to ${viewer?.team_code || "your team"}...` : "Message everyone in the room...";

    if (tab === "TEAM") {
      document.getElementById("unreadTeamDot").classList.add("hidden");
      scrollChatBottom(document.getElementById("teamMessagesList"));
    } else {
      document.getElementById("unreadGlobalDot").classList.add("hidden");
      scrollChatBottom(document.getElementById("globalMessagesList"));
    }
  }
  document.getElementById("tabWarRoom").addEventListener("click", () => switchChatTab("TEAM"));
  document.getElementById("tabGlobalChat").addEventListener("click", () => switchChatTab("GLOBAL"));

  document.getElementById("chatForm").addEventListener("submit", e => {
    e.preventDefault();
    const inp = document.getElementById("chatInput");
    const text = inp.value.trim();
    if (!text) return;
    if (sendWS({ type: "SEND_CHAT", channel: activeChatTab, text })) {
      inp.value = "";
    }
  });

  // ---------- Mobile Bottom Tab Switcher ----------
  document.querySelectorAll("[data-mob-tab]").forEach(btn => {
    btn.addEventListener("click", () => {
      activeMobTab = btn.dataset.mobTab;
      document.querySelectorAll("[data-mob-tab]").forEach(b => b.classList.toggle("active", b === btn));
      ["colAuction", "colTeams", "colChat"].forEach(id => {
        document.getElementById(id).classList.toggle("mobile-active", id === activeMobTab);
      });
      if (activeMobTab === "colChat") {
        document.getElementById("mobChatUnreadDot").classList.add("hidden");
      }
    });
  });

  // ---------- Final Results & Leaderboard Screen ----------
  function renderResults(results) {
    if (!results) return;
    const champ = results.champion;
    if (champ) {
      // Switch entire screen background dynamically to the winning franchise theme!
      applyTeamTheme(champ.code);
      document.getElementById("champLogo").src = `${STATIC_BASE}${champ.meta.logo}`;
      document.getElementById("champName").textContent = champ.name;
      document.getElementById("champMeta").textContent =
        `${champ.squad_count} Players • Balance ${champ.balance_score} | Value ${champ.value_score} | Star ${champ.star_score} • Grade ${champ.grade}`;
      document.getElementById("champScore").textContent = champ.total_score;
    }

    const awards = [];
    if (results.most_expensive_buy) {
      const b = results.most_expensive_buy;
      awards.push({ label: "💸 Most Expensive Buy", p: b, sub: `${b.team_code} • ${fmtCr(b.sold_price)}` });
    }
    if (results.best_value_buy) {
      const b = results.best_value_buy;
      awards.push({ label: "💎 Best Value Buy", p: b, sub: `${b.team_code} • ${fmtCr(b.sold_price)} (Est ₹${b.projected_value.toFixed(1)} Cr)` });
    }
    if (results.top_rated_buy) {
      const b = results.top_rated_buy;
      awards.push({ label: "⭐ Star Signing", p: b, sub: `${b.team_code} • ★${b.star_rating} Rating` });
    }
    document.getElementById("awardsGrid").innerHTML = awards.map(a => `
      <div class="award-card">
        <img class="av" src="${avatarSrc(a.p)}" alt="" onerror="this.onerror=null;this.src='${STATIC_BASE}${a.p.default_avatar}'">
        <div>
          <small>${a.label}</small>
          <strong>${escapeHtml(a.p.name)}</strong>
          <span>${escapeHtml(a.sub)}</span>
        </div>
      </div>
    `).join("");

    const lb = document.getElementById("leaderboardList");
    lb.innerHTML = "";
    (results.leaderboard || []).forEach(entry => {
      const isExp = expandedLbCode === entry.code || entry.rank === 1;
      const row = document.createElement("div");
      row.className = "leaderboard-row";
      row.style.setProperty("--t-color", entry.meta?.primary || "#38bdf8");

      const detailsHtml = isExp
        ? `<div class="lb-details">${["BAT", "WK", "AR", "BOWL"].map(rc => {
            const arr = entry.players_by_role[rc] || [];
            return `<div class="roster-role-group"><strong>${rc} (${arr.length})</strong><div class="roster-chip-list">${
              arr.length
                ? arr.map(pl => `<span class="roster-player-chip">${escapeHtml(pl.name)} <strong style="color:#fde047">₹${pl.sold_price.toFixed(1)}</strong></span>`).join("")
                : `<span class="dim-text">None</span>`
            }</div></div>`;
          }).join("")}</div>`
        : "";

      row.innerHTML = `
        <div class="lb-summary">
          <span class="lb-rank">#${entry.rank}</span>
          <img class="lb-logo" src="${STATIC_BASE}${entry.meta?.logo || ""}" alt="${entry.code}">
          <div>
            <strong style="font-family:var(--font-display);font-size:1rem;">${escapeHtml(entry.name)}</strong>
            <div class="muted-text" style="font-size:0.74rem;">${entry.squad_count} Players • Spent ₹${entry.spent_purse.toFixed(1)} Cr • Left ₹${entry.purse_remaining.toFixed(1)} Cr</div>
          </div>
          <div class="lb-scores">
            <div class="lb-metric"><span>Balance</span><strong>${entry.balance_score}/35</strong></div>
            <div class="lb-metric"><span>Value</span><strong>${entry.value_score}/30</strong></div>
            <div class="lb-metric"><span>Stars</span><strong>${entry.star_score}/35</strong></div>
            <div class="lb-total tabular">${entry.total_score} • ${entry.grade}</div>
          </div>
        </div>
        ${detailsHtml}
      `;
      row.querySelector(".lb-summary").addEventListener("click", () => {
        expandedLbCode = expandedLbCode === entry.code ? null : entry.code;
        renderResults(results);
      });
      lb.appendChild(row);
    });
  }

  // Heartbeat keep-alive (helps prevent idle proxy disconnects on Render)
  setInterval(() => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      sendWS({ type: "PING" });
    }
  }, 25000);

  // Boot!
  connectWS();
})();

