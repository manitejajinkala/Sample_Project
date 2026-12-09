"use strict";

const CATEGORY_TEAMS = {
  "Water Supply": "Rapid Plumbing & Waterworks Unit",
  "Power & Streetlights": "24/7 Electrical Grid Squad",
  "Sanitation & Waste": "Civic Hygiene & Waste Crew",
  "Roads & Potholes": "Rapid Road Patching Team",
  "Drainage & Flooding": "Stormwater & Drainage Response",
  "Public Safety": "Neighborhood Safety & Patrol",
  "Parks & Noise": "Community Maintenance Unit",
};

const state = {
  mode: "citizen",
  status: "All",
  category: "All",
  sort: "urgent",
  query: "",
  issues: [],
  selectedIssueId: null,
  uploadedImageData: "",
};

const el = {
  issuesGrid: document.getElementById("issuesGrid"),
  emptyState: document.getElementById("emptyState"),
  statusTabs: document.getElementById("statusTabs"),
  categoryFilter: document.getElementById("categoryFilter"),
  sortFilter: document.getElementById("sortFilter"),
  searchInput: document.getElementById("searchInput"),
  responderBanner: document.getElementById("responderBanner"),
  reportModal: document.getElementById("reportModal"),
  detailModal: document.getElementById("detailModal"),
  reportForm: document.getElementById("reportForm"),
  reportError: document.getElementById("reportError"),
  issueCategory: document.getElementById("issueCategory"),
  autoTeamHint: document.getElementById("autoTeamHint"),
  issuePhoto: document.getElementById("issuePhoto"),
  photoPreviewWrap: document.getElementById("photoPreviewWrap"),
  photoPreviewImg: document.getElementById("photoPreviewImg"),
  clearPhotoBtn: document.getElementById("clearPhotoBtn"),
  detailBadges: document.getElementById("detailBadges"),
  detailTitle: document.getElementById("detailTitle"),
  detailBody: document.getElementById("detailBody"),
  toastContainer: document.getElementById("toastContainer"),
  statActive: document.getElementById("statActive"),
  statUrgent: document.getElementById("statUrgent"),
  statSlaRate: document.getElementById("statSlaRate"),
  statResolved24h: document.getElementById("statResolved24h"),
  statAvgHours: document.getElementById("statAvgHours"),
};

function escapeHtml(text) {
  const map = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  };
  return String(text ?? "").replace(/[&<>"']/g, (ch) => map[ch]);
}

function showToast(message) {
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  el.toastContainer.appendChild(toast);
  setTimeout(() => toast.remove(), 3400);
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || `Request failed (${response.status})`);
  }
  return payload;
}

function formatDateTime(isoString) {
  if (!isoString) return "—";
  const date = new Date(isoString);
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function computeSlaState(issue) {
  if (issue.status === "Resolved") {
    const hours = issue.resolution_hours ?? 0;
    const onTime = issue.met_24h_sla !== false;
    return {
      label: onTime ? `Resolved in ${hours}h (Within 24h SLA)` : `Resolved in ${hours}h`,
      tone: "resolved",
      fillClass: "fill-resolved",
      percent: 100,
      isUrgent: false,
    };
  }

  const deadlineMs = new Date(issue.sla_deadline).getTime();
  const createdMs = new Date(issue.created_at).getTime();
  const nowMs = Date.now();
  const totalMs = Math.max(1, deadlineMs - createdMs);
  const remainingSec = Math.floor((deadlineMs - nowMs) / 1000);
  const elapsedPercent = Math.min(100, Math.max(4, Math.round(((nowMs - createdMs) / totalMs) * 100)));

  if (remainingSec <= 0) {
    const overdueMin = Math.abs(Math.floor(remainingSec / 60));
    const hrs = Math.floor(overdueMin / 60);
    const mins = overdueMin % 60;
    return {
      label: `SLA Exceeded by ${hrs}h ${String(mins).padStart(2, "0")}m`,
      tone: "urgent",
      fillClass: "fill-urgent",
      percent: 100,
      isUrgent: true,
    };
  }

  const hrs = Math.floor(remainingSec / 3600);
  const mins = Math.floor((remainingSec % 3600) / 60);
  const secs = remainingSec % 60;
  const formatted = `${String(hrs).padStart(2, "0")}h ${String(mins).padStart(2, "0")}m ${String(secs).padStart(2, "0")}s left`;

  if (remainingSec <= 4 * 3600) {
    return {
      label: formatted,
      tone: "urgent",
      fillClass: "fill-urgent",
      percent: elapsedPercent,
      isUrgent: true,
    };
  }
  if (remainingSec <= 8 * 3600) {
    return {
      label: formatted,
      tone: "warning",
      fillClass: "fill-warning",
      percent: elapsedPercent,
      isUrgent: false,
    };
  }
  return {
    label: formatted,
    tone: "ok",
    fillClass: "fill-ok",
    percent: elapsedPercent,
    isUrgent: false,
  };
}

function statusBadgeClass(status) {
  return `badge badge-${status.replace(/\s+/g, "")}`;
}

async function loadStats() {
  const stats = await apiRequest("/api/stats");
  el.statActive.textContent = stats.active_issues;
  el.statUrgent.textContent = stats.urgent_under_4h;
  el.statSlaRate.textContent = `${stats.sla_compliance_percent}%`;
  el.statResolved24h.textContent = stats.resolved_within_24h;
  el.statAvgHours.textContent = `${stats.avg_resolution_hours}h`;
}

async function loadIssues() {
  const params = new URLSearchParams({
    status: state.status,
    category: state.category,
    sort: state.sort,
    q: state.query,
  });
  const data = await apiRequest(`/api/issues?${params.toString()}`);
  state.issues = data.issues || [];
  renderIssues();
}

function renderIssues() {
  if (!state.issues.length) {
    el.issuesGrid.innerHTML = "";
    el.emptyState.classList.remove("hidden");
    return;
  }

  el.emptyState.classList.add("hidden");
  el.issuesGrid.innerHTML = state.issues
    .map((issue) => {
      const sla = computeSlaState(issue);
      const actionLabel = state.mode === "responder" ? "Manage / Resolve" : "Timeline & Details";
      return `
        <article class="issue-card ${sla.isUrgent ? "card-urgent" : ""}" data-issue-id="${issue.id}">
          <div class="card-top">
            <div class="card-badges">
              <span class="badge badge-code">${escapeHtml(issue.ticket_code)}</span>
              <span class="badge priority-${escapeHtml(issue.priority)}">${escapeHtml(issue.priority)}</span>
            </div>
            <span class="${statusBadgeClass(issue.status)}">${escapeHtml(issue.status)}</span>
          </div>

          <h3 class="card-title">${escapeHtml(issue.title)}</h3>

          <div class="card-meta">
            <span><strong>Category:</strong> ${escapeHtml(issue.category)}</span>
            <span><strong>Location:</strong> ${escapeHtml(issue.location)}</span>
            <span><strong>Unit:</strong> ${escapeHtml(issue.assigned_team)}</span>
          </div>

          <p class="card-desc">${escapeHtml(issue.description)}</p>

          ${
            issue.image_url
              ? `<img class="card-thumb" src="${escapeHtml(issue.image_url)}" alt="Photo of ${escapeHtml(issue.title)}" loading="lazy" />`
              : ""
          }

          <div class="sla-box" data-sla-box="${issue.id}">
            <div class="sla-box-header">
              <span>24h SLA Window</span>
              <span class="sla-timer-text ${sla.tone}" data-sla-timer="${issue.id}">${escapeHtml(sla.label)}</span>
            </div>
            <div class="sla-bar">
              <div class="sla-bar-fill ${sla.fillClass}" data-sla-fill="${issue.id}" style="width: ${sla.percent}%"></div>
            </div>
          </div>

          <div class="card-footer">
            <button type="button" class="upvote-btn" data-upvote="${issue.id}">
              &#9650; Confirm (${issue.upvotes})
            </button>
            <button type="button" class="btn btn-secondary" data-open-detail="${issue.id}">
              ${actionLabel}
            </button>
          </div>
        </article>
      `;
    })
    .join("");
}

function updateLiveCountdowns() {
  for (const issue of state.issues) {
    const sla = computeSlaState(issue);
    const timerNode = document.querySelector(`[data-sla-timer="${issue.id}"]`);
    const fillNode = document.querySelector(`[data-sla-fill="${issue.id}"]`);
    if (timerNode) {
      timerNode.textContent = sla.label;
      timerNode.className = `sla-timer-text ${sla.tone}`;
    }
    if (fillNode) {
      fillNode.className = `sla-bar-fill ${sla.fillClass}`;
      fillNode.style.width = `${sla.percent}%`;
    }
  }
}

async function openIssueDetail(issueId) {
  state.selectedIssueId = issueId;
  const issue = await apiRequest(`/api/issues/${issueId}`);
  renderDetailModal(issue);
  el.detailModal.classList.remove("hidden");
}

function renderDetailModal(issue) {
  const sla = computeSlaState(issue);
  el.detailBadges.innerHTML = `
    <span class="badge badge-code">${escapeHtml(issue.ticket_code)}</span>
    <span class="badge priority-${escapeHtml(issue.priority)}">${escapeHtml(issue.priority)}</span>
    <span class="${statusBadgeClass(issue.status)}">${escapeHtml(issue.status)}</span>
    <span class="badge badge-sla">${escapeHtml(sla.label)}</span>
  `;
  el.detailTitle.textContent = issue.title;

  const updatesHtml = (issue.updates || [])
    .map(
      (u) => `
      <div class="timeline-item">
        <div class="timeline-item-head">
          <strong>${escapeHtml(u.author)} (${escapeHtml(u.role)})</strong>
          <span>${formatDateTime(u.created_at)}</span>
        </div>
        <p>${escapeHtml(u.message)}</p>
      </div>
    `
    )
    .join("");

  const teamOptions = Object.values(CATEGORY_TEAMS)
    .map(
      (team) =>
        `<option value="${escapeHtml(team)}" ${issue.assigned_team === team ? "selected" : ""}>${escapeHtml(team)}</option>`
    )
    .join("");

  el.detailBody.innerHTML = `
    ${
      issue.image_url
        ? `<img class="detail-image" src="${escapeHtml(issue.image_url)}" alt="Evidence photo" />`
        : ""
    }

    <p style="margin:0">${escapeHtml(issue.description)}</p>

    <div class="detail-info-grid">
      <div><strong>Category:</strong> ${escapeHtml(issue.category)}</div>
      <div><strong>Location:</strong> ${escapeHtml(issue.location)}</div>
      <div><strong>Assigned Unit:</strong> ${escapeHtml(issue.assigned_team)}</div>
      <div><strong>Reported By:</strong> ${escapeHtml(issue.reporter_name)}</div>
      <div><strong>Logged At:</strong> ${formatDateTime(issue.created_at)}</div>
      <div><strong>24h Deadline:</strong> ${formatDateTime(issue.sla_deadline)}</div>
    </div>

    <div class="responder-panel">
      <h3>Rapid Resolution Controls (${state.mode === "responder" ? "Responder Desk" : "Unit Dispatch"})</h3>
      <form id="responderUpdateForm" class="modal-form">
        <div class="form-grid-2">
          <div class="field">
            <label for="respStatus">Update Status</label>
            <select id="respStatus" name="status">
              <option value="Reported" ${issue.status === "Reported" ? "selected" : ""}>Reported</option>
              <option value="Assigned" ${issue.status === "Assigned" ? "selected" : ""}>Assigned</option>
              <option value="In Progress" ${issue.status === "In Progress" ? "selected" : ""}>In Progress</option>
              <option value="Resolved" ${issue.status === "Resolved" ? "selected" : ""}>Resolved</option>
            </select>
          </div>
          <div class="field">
            <label for="respTeam">Assigned Response Crew</label>
            <select id="respTeam" name="assigned_team">${teamOptions}</select>
          </div>
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="respName">Responder Name</label>
            <input type="text" id="respName" name="responder_name" value="Rapid Response Officer" required />
          </div>
          <div class="field">
            <label for="respNote">Action / Resolution Note</label>
            <input type="text" id="respNote" name="note" placeholder="e.g., Crew dispatched / Issue repaired & verified" />
          </div>
        </div>
        <div style="display:flex; gap:0.5rem; flex-wrap:wrap; justify-content:flex-end;">
          <button type="submit" class="btn btn-primary">Save Dispatch Update</button>
          ${
            issue.status !== "Resolved"
              ? `<button type="button" id="quickResolveBtn" class="btn btn-success">Mark Resolved Now</button>`
              : ""
          }
        </div>
      </form>
    </div>

    <div class="timeline-section">
      <h3>Live Resolution Timeline</h3>
      <div class="timeline-list">${updatesHtml || "<p>No updates yet.</p>"}</div>
      <form id="commentForm" class="comment-form">
        <input type="text" id="commentAuthor" placeholder="Your name" required maxlength="60" />
        <input type="text" id="commentMessage" placeholder="Add a neighborhood update or follow-up..." required minlength="3" maxlength="500" />
        <button type="submit" class="btn btn-secondary">Post Update</button>
      </form>
    </div>
  `;

  document.getElementById("responderUpdateForm").addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const form = evt.target;
    await applyIssuePatch(issue.id, {
      status: form.status.value,
      assigned_team: form.assigned_team.value,
      responder_name: form.responder_name.value.trim(),
      note: form.note.value.trim(),
    });
  });

  const quickResolveBtn = document.getElementById("quickResolveBtn");
  if (quickResolveBtn) {
    quickResolveBtn.addEventListener("click", async () => {
      const noteInput = document.getElementById("respNote");
      const respInput = document.getElementById("respName");
      await applyIssuePatch(issue.id, {
        status: "Resolved",
        assigned_team: document.getElementById("respTeam").value,
        responder_name: respInput.value.trim() || "Rapid Response Officer",
        note: noteInput.value.trim() || "Verified on-site and resolved within 24-hour SLA.",
      });
    });
  }

  document.getElementById("commentForm").addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const author = document.getElementById("commentAuthor").value.trim();
    const message = document.getElementById("commentMessage").value.trim();
    try {
      const updated = await apiRequest(`/api/issues/${issue.id}/comments`, {
        method: "POST",
        body: JSON.stringify({
          author,
          role: state.mode === "responder" ? "Responder" : "Resident",
          message,
        }),
      });
      renderDetailModal(updated);
      showToast("Update posted to ticket timeline.");
    } catch (err) {
      showToast(err.message);
    }
  });
}

async function applyIssuePatch(issueId, payload) {
  try {
    const updated = await apiRequest(`/api/issues/${issueId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    renderDetailModal(updated);
    await Promise.all([loadIssues(), loadStats()]);
    showToast(
      updated.status === "Resolved"
        ? `Ticket ${updated.ticket_code} marked Resolved!`
        : `Ticket ${updated.ticket_code} updated.`
    );
  } catch (err) {
    showToast(err.message);
  }
}

function openReportModal() {
  el.reportError.classList.add("hidden");
  el.reportError.textContent = "";
  el.reportModal.classList.remove("hidden");
}

function closeModal(modalId) {
  document.getElementById(modalId).classList.add("hidden");
}

function resetPhotoUpload() {
  state.uploadedImageData = "";
  el.issuePhoto.value = "";
  el.photoPreviewWrap.classList.add("hidden");
  el.photoPreviewImg.src = "";
}

function bindEvents() {
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mode = btn.dataset.mode;
      el.responderBanner.classList.toggle("hidden", state.mode !== "responder");
      renderIssues();
    });
  });

  document.getElementById("openReportBtn").addEventListener("click", openReportModal);
  document.getElementById("emptyReportBtn").addEventListener("click", openReportModal);

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.close));
  });

  [el.reportModal, el.detailModal].forEach((backdrop) => {
    backdrop.addEventListener("click", (evt) => {
      if (evt.target === backdrop) {
        backdrop.classList.add("hidden");
      }
    });
  });

  el.statusTabs.addEventListener("click", (evt) => {
    const btn = evt.target.closest(".tab-btn");
    if (!btn) return;
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.status = btn.dataset.status;
    loadIssues();
  });

  el.categoryFilter.addEventListener("change", () => {
    state.category = el.categoryFilter.value;
    loadIssues();
  });

  el.sortFilter.addEventListener("change", () => {
    state.sort = el.sortFilter.value;
    loadIssues();
  });

  let searchTimer = null;
  el.searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.query = el.searchInput.value.trim();
      loadIssues();
    }, 200);
  });

  el.issueCategory.addEventListener("change", () => {
    const team = CATEGORY_TEAMS[el.issueCategory.value];
    el.autoTeamHint.textContent = team
      ? `Auto-routed to: ${team}`
      : "Auto-routed to rapid response unit";
  });

  el.issuePhoto.addEventListener("change", () => {
    const file = el.issuePhoto.files?.[0];
    if (!file) {
      resetPhotoUpload();
      return;
    }
    if (file.size > 3 * 1024 * 1024) {
      el.reportError.textContent = "Photo must be under 3 MB.";
      el.reportError.classList.remove("hidden");
      resetPhotoUpload();
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      state.uploadedImageData = String(reader.result || "");
      el.photoPreviewImg.src = state.uploadedImageData;
      el.photoPreviewWrap.classList.remove("hidden");
    };
    reader.readAsDataURL(file);
  });

  el.clearPhotoBtn.addEventListener("click", resetPhotoUpload);

  el.reportForm.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    el.reportError.classList.add("hidden");

    const submitBtn = document.getElementById("submitReportBtn");
    submitBtn.disabled = true;
    submitBtn.textContent = "Submitting...";

    try {
      const payload = {
        title: el.reportForm.title.value.trim(),
        category: el.reportForm.category.value,
        priority: el.reportForm.priority.value,
        location: el.reportForm.location.value.trim(),
        description: el.reportForm.description.value.trim(),
        reporter_name: el.reportForm.reporter_name.value.trim(),
        reporter_contact: el.reportForm.reporter_contact.value.trim(),
        image_data: state.uploadedImageData,
      };
      const created = await apiRequest("/api/issues", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      el.reportForm.reset();
      resetPhotoUpload();
      el.autoTeamHint.textContent = "Auto-routed to rapid response unit";
      closeModal("reportModal");
      await Promise.all([loadIssues(), loadStats()]);
      showToast(`Ticket ${created.ticket_code} created! 24-hour SLA countdown started.`);
    } catch (err) {
      el.reportError.textContent = err.message;
      el.reportError.classList.remove("hidden");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Submit & Start 24h Timer";
    }
  });

  el.issuesGrid.addEventListener("click", async (evt) => {
    const upvoteBtn = evt.target.closest("[data-upvote]");
    if (upvoteBtn) {
      const id = Number(upvoteBtn.dataset.upvote);
      try {
        await apiRequest(`/api/issues/${id}/upvote`, { method: "POST" });
        await loadIssues();
        showToast("Confirmation recorded — boosts priority dispatch.");
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const detailBtn = evt.target.closest("[data-open-detail]");
    if (detailBtn) {
      const id = Number(detailBtn.dataset.openDetail);
      try {
        await openIssueDetail(id);
      } catch (err) {
        showToast(err.message);
      }
    }
  });
}

async function init() {
  bindEvents();
  try {
    await Promise.all([loadStats(), loadIssues()]);
  } catch (err) {
    showToast(`Failed to load portal data: ${err.message}`);
  }
  setInterval(updateLiveCountdowns, 1000);
}

init();
