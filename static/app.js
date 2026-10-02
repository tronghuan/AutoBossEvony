// Black Market Auto-Buy Web UI
const API_BASE = "/api";

// State
let currentStatus = null;
let statusPollInterval = null;

// ============================================================================
// Initialization
// ============================================================================

document.addEventListener("DOMContentLoaded", () => {
    setupTabNavigation();
    setupButtons();
    setupFormInputs();
    loadSettings();
    startStatusPolling();
});

function setupTabNavigation() {
    // Main tabs
    document.querySelectorAll(".tab-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            const tabName = btn.dataset.tab;
            switchTab(tabName);
        });
    });

    // Secondary tabs (history)
    document.querySelectorAll(".tab-btn-secondary").forEach(btn => {
        btn.addEventListener("click", () => {
            const tabName = btn.dataset.tabHistory;
            switchHistoryTab(tabName);
        });
    });
}

function switchTab(tabName) {
    // Deactivate all tabs
    document.querySelectorAll(".tab-content").forEach(el => {
        el.classList.remove("active");
    });
    document.querySelectorAll(".tab-btn").forEach(btn => {
        btn.classList.remove("active");
    });

    // Activate selected tab
    const tabEl = document.getElementById(tabName);
    if (tabEl) {
        tabEl.classList.add("active");
    }
    document.querySelector(`[data-tab="${tabName}"]`).classList.add("active");

    // Load data for specific tabs
    if (tabName === "history") {
        loadHistoryData("day");
    }
}

function switchHistoryTab(tabName) {
    document.querySelectorAll(".history-view").forEach(el => {
        el.classList.remove("active");
    });
    document.querySelectorAll(".tab-btn-secondary").forEach(btn => {
        btn.classList.remove("active");
    });

    const viewEl = document.getElementById(tabName);
    if (viewEl) {
        viewEl.classList.add("active");
    }
    document.querySelector(`[data-tab-history="${tabName}"]`).classList.add("active");

    loadHistoryData(tabName);
}

// ============================================================================
// Button Handlers
// ============================================================================

function setupButtons() {
    document.getElementById("btn-start").addEventListener("click", startRunner);
    document.getElementById("btn-stop").addEventListener("click", stopRunner);
    document.getElementById("btn-capture").addEventListener("click", captureMarket);
    document.getElementById("btn-save-settings").addEventListener("click", saveSettings);
}

async function startRunner() {
    try {
        const resp = await fetch(`${API_BASE}/start`, { method: "POST" });
        const data = await resp.json();
        if (data.ok) {
            console.log("Runner started");
            updateStatus();
        } else {
            alert("Failed to start runner");
        }
    } catch (e) {
        console.error("Error starting runner:", e);
        alert("Error: " + e.message);
    }
}

async function stopRunner() {
    try {
        const resp = await fetch(`${API_BASE}/stop`, { method: "POST" });
        const data = await resp.json();
        if (data.ok) {
            console.log("Runner stopped");
            updateStatus();
        } else {
            alert("Failed to stop runner");
        }
    } catch (e) {
        console.error("Error stopping runner:", e);
        alert("Error: " + e.message);
    }
}

// Store last capture slots for coordinate lookup
let lastCaptureSlots = [];

function copyCoordinates(slotIdx) {
    const slot = lastCaptureSlots.find(s => s.index === slotIdx);
    if (!slot) {
        alert("Slot not found");
        return;
    }

    // Calculate approximate coordinates based on slot position
    // Assuming each slot card is ~150px wide with 15px gap
    const slotPerRow = 3;
    const col = slotIdx % slotPerRow;
    const row = Math.floor(slotIdx / slotPerRow);
    const cardWidth = 150;
    const cardGap = 15;

    const x = col * (cardWidth + cardGap) + 15;
    const y = row * (cardWidth + cardGap) + 15;

    const text = `Slot ${slotIdx}: (${x}, ${y})\nIcon: (${x}, ${y}, 100, 110)\nPrice: (${x}, ${y + 130}, 100, 60)`;
    navigator.clipboard.writeText(text);
    alert("Coordinates copied to clipboard:\n" + text);
}

async function captureMarket() {
    const btn = document.getElementById("btn-capture");
    btn.disabled = true;
    btn.textContent = "Capturing...";

    try {
        const resp = await fetch(`${API_BASE}/icons/capture`, { method: "POST" });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();

        lastCaptureSlots = data.slots;
        showCapturePreview(data.slots);
        btn.textContent = "Capture Market Now";
        btn.disabled = false;
    } catch (e) {
        console.error("Error capturing market:", e);
        alert("Failed to capture: " + e.message);
        btn.textContent = "Capture Market Now";
        btn.disabled = false;
    }
}

function showCapturePreview(slots) {
    const preview = document.getElementById("capture-preview");
    const container = document.getElementById("capture-slots");
    container.innerHTML = "";

    slots.forEach(slot => {
        const matched = slot.matched_name ? `Matched: ${slot.matched_name} (${(slot.confidence * 100).toFixed(0)}%)` : "New Icon";
        const html = `
            <div class="slot-card" onclick="copyCoordinates(${slot.index})" style="cursor: pointer; position: relative;">
                <img src="data:image/png;base64,${slot.icon_crop_base64}" alt="Slot ${slot.index}" style="cursor: pointer;">
                <div class="slot-label">Slot ${slot.index} <span style="color: #666; font-size: 0.8em;">(click to copy coords)</span></div>
                <div class="slot-match">${matched}</div>
                <form class="slot-form" data-slot="${slot.index}" style="display: ${!slot.matched_name ? 'block' : 'none'}">
                    <input type="text" placeholder="Name" name="name" required>
                    <div class="slot-form-currencies">
                        <label><input type="checkbox" name="currency" value="gold" checked> Gold</label>
                        <label><input type="checkbox" name="currency" value="gem"> Gem</label>
                        <label><input type="checkbox" name="currency" value="resource"> Res</label>
                    </div>
                    <button type="button" class="btn btn-primary" style="width: 100%; padding: 6px;">Save Icon</button>
                </form>
            </div>
        `;
        container.innerHTML += html;
    });

    // Attach event listeners for forms
    container.querySelectorAll("form").forEach(form => {
        const slotIdx = parseInt(form.dataset.slot);
        const slot = slots.find(s => s.index === slotIdx);
        const btn = form.querySelector("button");

        btn.addEventListener("click", async (e) => {
            e.preventDefault();
            const name = form.querySelector("input[name='name']").value.trim();
            const currencies = Array.from(form.querySelectorAll("input[name='currency']:checked")).map(el => el.value);

            if (!name) {
                alert("Enter a name for this icon");
                return;
            }

            await addIcon(slot.icon_crop_base64, name, currencies);
            form.style.display = "none";
            loadIconsList();
        });
    });

    preview.style.display = "block";
}

async function addIcon(cropBase64, name, currencies) {
    try {
        const resp = await fetch(`${API_BASE}/icons`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ crop_base64: cropBase64, name, allowed_currencies: currencies }),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        console.log("Icon added");
        loadIconsList();
    } catch (e) {
        console.error("Error adding icon:", e);
        alert("Failed to add icon: " + e.message);
    }
}

// ============================================================================
// Settings
// ============================================================================

function setupFormInputs() {
    // Sync form inputs on change
    document.getElementById("setting-general-rule").addEventListener("change", markSettingsDirty);
    document.getElementById("currency-gold").addEventListener("change", markSettingsDirty);
    document.getElementById("currency-gem").addEventListener("change", markSettingsDirty);
    document.getElementById("currency-resource").addEventListener("change", markSettingsDirty);
    document.getElementById("setting-max-gems-purchase").addEventListener("change", markSettingsDirty);
    document.getElementById("setting-max-gems-session").addEventListener("change", markSettingsDirty);
    document.getElementById("setting-poll-interval").addEventListener("change", markSettingsDirty);
    document.getElementById("setting-dry-run").addEventListener("change", markSettingsDirty);
}

function markSettingsDirty() {
    // Visual feedback could go here
}

async function loadSettings() {
    try {
        const resp = await fetch(`${API_BASE}/settings`);
        const settings = await resp.json();

        document.getElementById("setting-general-rule").checked = settings.general_rule_enabled ?? true;
        document.getElementById("currency-gold").checked = (settings.general_allowed_currencies || []).includes("gold");
        document.getElementById("currency-gem").checked = (settings.general_allowed_currencies || []).includes("gem");
        document.getElementById("currency-resource").checked = (settings.general_allowed_currencies || []).includes("resource");
        document.getElementById("setting-max-gems-purchase").value = settings.max_gems_per_purchase ?? 0;
        document.getElementById("setting-max-gems-session").value = settings.max_gems_per_session ?? 200;
        document.getElementById("setting-poll-interval").value = settings.poll_interval_seconds ?? 300;
        document.getElementById("setting-dry-run").checked = settings.dry_run ?? true;
    } catch (e) {
        console.error("Error loading settings:", e);
    }
}

async function saveSettings() {
    try {
        const currencies = [];
        if (document.getElementById("currency-gold").checked) currencies.push("gold");
        if (document.getElementById("currency-gem").checked) currencies.push("gem");
        if (document.getElementById("currency-resource").checked) currencies.push("resource");

        const resp = await fetch(`${API_BASE}/settings`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                general_rule_enabled: document.getElementById("setting-general-rule").checked,
                general_allowed_currencies: currencies,
                max_gems_per_purchase: parseInt(document.getElementById("setting-max-gems-purchase").value) || 0,
                max_gems_per_session: parseInt(document.getElementById("setting-max-gems-session").value) || 200,
                poll_interval_seconds: parseInt(document.getElementById("setting-poll-interval").value) || 300,
                dry_run: document.getElementById("setting-dry-run").checked,
            }),
        });

        if (resp.ok) {
            alert("Settings saved!");
        } else {
            alert("Failed to save settings");
        }
    } catch (e) {
        console.error("Error saving settings:", e);
        alert("Error: " + e.message);
    }
}

// ============================================================================
// Status Polling
// ============================================================================

function startStatusPolling() {
    updateStatus(); // Initial load
    statusPollInterval = setInterval(updateStatus, 2000); // Poll every 2 seconds
}

async function updateStatus() {
    try {
        const resp = await fetch(`${API_BASE}/status`);
        currentStatus = await resp.json();

        // Update UI
        document.getElementById("status-running").textContent = currentStatus.running ? "Yes" : "No";
        document.getElementById("status-dry-run").textContent = currentStatus.dry_run ? "Yes" : "No";
        document.getElementById("status-gems").textContent = currentStatus.session_gems_spent.toFixed(0);
        document.getElementById("status-last-scan").textContent = currentStatus.last_scan_ts ? new Date(currentStatus.last_scan_ts).toLocaleString() : "—";

        // Update log
        const logContainer = document.getElementById("log-container");
        logContainer.innerHTML = currentStatus.recent_log.map(line => `<p>${escapeHtml(line)}</p>`).join("");
        logContainer.scrollTop = logContainer.scrollHeight; // Auto-scroll to bottom

        // Update button states
        document.getElementById("btn-start").disabled = currentStatus.running;
        document.getElementById("btn-stop").disabled = !currentStatus.running;
    } catch (e) {
        console.error("Error updating status:", e);
    }
}

// ============================================================================
// Icons List
// ============================================================================

async function loadIconsList() {
    try {
        const resp = await fetch(`${API_BASE}/icons`);
        const data = await resp.json();

        const container = document.getElementById("icons-list");
        if (!data.icons || data.icons.length === 0) {
            container.innerHTML = '<p class="placeholder">No icons yet</p>';
            return;
        }

        container.innerHTML = data.icons.map(icon => `
            <div class="icon-card">
                <div class="icon-name">${escapeHtml(icon.name)}</div>
                <div class="icon-rules">${icon.allowed_currencies.join(", ") || "Any"}</div>
                <div class="icon-actions">
                    <button class="btn btn-danger" onclick="deleteIcon('${icon.id}')">Delete</button>
                </div>
            </div>
        `).join("");
    } catch (e) {
        console.error("Error loading icons:", e);
    }
}

async function deleteIcon(iconId) {
    if (!confirm("Delete this icon?")) return;

    try {
        const resp = await fetch(`${API_BASE}/icons/${iconId}`, { method: "DELETE" });
        if (resp.ok) {
            loadIconsList();
        } else {
            alert("Failed to delete icon");
        }
    } catch (e) {
        console.error("Error deleting icon:", e);
        alert("Error: " + e.message);
    }
}

// ============================================================================
// History
// ============================================================================

async function loadHistoryData(groupBy) {
    try {
        const url = groupBy === "raw"
            ? `${API_BASE}/history`
            : `${API_BASE}/history?group_by=${groupBy}`;

        const resp = await fetch(url);
        const data = await resp.json();

        if (groupBy === "day") {
            renderHistoryByDay(data.totals || []);
        } else if (groupBy === "item") {
            renderHistoryByItem(data.totals || []);
        } else if (groupBy === "currency") {
            renderHistoryByCurrency(data.totals || []);
        } else if (groupBy === "raw") {
            renderHistoryRaw(data.rows || []);
        }
    } catch (e) {
        console.error("Error loading history:", e);
    }
}

function renderHistoryByDay(rows) {
    const tbody = document.getElementById("history-by-day");
    if (rows.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="placeholder">No data</td></tr>';
        return;
    }

    tbody.innerHTML = rows.map(row => `
        <tr>
            <td>${row.day}</td>
            <td>${row.count}</td>
            <td>${row.gold_spent || 0}</td>
            <td>${row.gems_spent || 0}</td>
            <td>${row.resource_spent || 0}</td>
        </tr>
    `).join("");
}

function renderHistoryByItem(rows) {
    const tbody = document.getElementById("history-by-item");
    if (rows.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" class="placeholder">No data</td></tr>';
        return;
    }

    tbody.innerHTML = rows.map(row => `
        <tr>
            <td>${escapeHtml(row.item_name)}</td>
            <td>${row.count}</td>
            <td>${row.total}</td>
            <td>${row.currencies}</td>
        </tr>
    `).join("");
}

function renderHistoryByCurrency(rows) {
    const tbody = document.getElementById("history-by-currency");
    if (rows.length === 0) {
        tbody.innerHTML = '<tr><td colspan="3" class="placeholder">No data</td></tr>';
        return;
    }

    tbody.innerHTML = rows.map(row => `
        <tr>
            <td>${escapeHtml(row.currency)}</td>
            <td>${row.count}</td>
            <td>${row.total}</td>
        </tr>
    `).join("");
}

function renderHistoryRaw(rows) {
    const tbody = document.getElementById("history-raw");
    if (rows.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="placeholder">No data</td></tr>';
        return;
    }

    tbody.innerHTML = rows.map(row => `
        <tr>
            <td>${row.ts ? new Date(row.ts).toLocaleString() : "—"}</td>
            <td>${escapeHtml(row.item_name)}</td>
            <td>${escapeHtml(row.currency)}</td>
            <td>${row.total_spent}</td>
            <td>${row.dry_run ? "Simulated" : "Real"}</td>
        </tr>
    `).join("");
}

// ============================================================================
// Utilities
// ============================================================================

function escapeHtml(text) {
    const map = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;",
    };
    return text.replace(/[&<>"']/g, m => map[m]);
}
