let countChart = null;
let densityChart = null;
const APPROACHES = ["north", "east", "south", "west"];
const VEHICLE_TYPES = ["car", "motorcycle", "bus", "truck"];
const $ = (id) => document.getElementById(id);

function makeCharts() {
    if (typeof Chart === "undefined") {
        $("aiStatus").textContent = "CHARTS OFFLINE";
        return;
    }
    countChart = new Chart($("countChart"), {
        type: "bar",
        data: { labels: ["Cars", "Motorcycles", "Buses", "Trucks"],
            datasets: [{ label: "Vehicles", data: [0, 0, 0, 0],
                backgroundColor: ["#4bd5d0", "#65a9ef", "#ffbf5e", "#b49aff"], borderRadius: 6 }] },
        options: { responsive: true, plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true, ticks: { color: "#91a2bb", precision: 0 }, grid: { color: "#25344c" } },
                x: { ticks: { color: "#91a2bb" }, grid: { display: false } } } }
    });
    densityChart = new Chart($("densityChart"), {
        type: "bar",
        data: { labels: ["North", "East", "South", "West"],
            datasets: [{ label: "PCU density", data: [0, 0, 0, 0], backgroundColor: "#4bd5d0", borderRadius: 6 }] },
        options: { responsive: true, plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true, ticks: { color: "#91a2bb" }, grid: { color: "#25344c" } },
                x: { ticks: { color: "#91a2bb" }, grid: { display: false } } } }
    });
}

async function post(url, data = {}) {
    const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Request failed");
    return result;
}

async function setMode(mode) {
    try {
        await post("/api/mode", { mode });
        $("adaptiveBtn").classList.toggle("active", mode === "adaptive");
        $("fixedBtn").classList.toggle("active", mode === "fixed");
        await refresh();
    } catch (error) { showError(error.message); }
}

async function startVideo(source = "sample") {
    try {
        const result = await post("/api/video/start", { source });
        showMessage(result.message);
        APPROACHES.forEach(a => { const img = $("feed-" + a); img.src = "/video_feed/" + a + "?t=" + Date.now(); });
        await refresh();
    } catch (error) { showError(error.message); }
}

async function stopVideo() {
    try {
        const result = await post("/api/video/stop");
        showMessage(result.message);
    } catch (error) { showError(error.message); }
}

async function emergency() {
    try { await post("/api/emergency", { approach: $("approach").value }); await refresh(); }
    catch (error) { showError(error.message); }
}

async function violationDemo() {
    try {
        const result = await post("/api/violation-demo", { approach: $("approach").value });
        showMessage(result.message);
        await refresh();
    } catch (error) { showError(error.message); }
}

function showError(message) { $("message").textContent = message; $("message").className = "notice error"; }
function showMessage(message) { $("message").textContent = message; $("message").className = "notice"; }
function updateLamp(id, state) { const lamp = $(id); lamp.className = "lamp " + (state === "GREEN" ? "green" : "red"); }

async function refresh() {
    try {
        const response = await fetch("/api/status", { cache: "no-store" });
        if (!response.ok) throw new Error("Status API returned " + response.status);
        const data = await response.json();
        const s = data.controller;
        const totals = Object.fromEntries(VEHICLE_TYPES.map(k => [k, APPROACHES.reduce((sum, a) => sum + ((data.counts[a] || {})[k] || 0), 0)]));

        $("aiStatus").textContent = data.ai_available ? "YOLO READY" : "YOLO NOT READY";
        $("aiStatus").title = data.ai_message;
        $("modeTag").textContent = s.mode.toUpperCase();
        APPROACHES.forEach(a => {
            updateLamp(a, s.signals[a]);
            const counts = data.counts[a] || {};
            $("count-" + a).textContent = VEHICLE_TYPES.reduce((n, k) => n + (counts[k] || 0), 0);
            $("density-" + a).textContent = s.densities[a];
            $("green-" + a).textContent = s.green_times[a] + "s";
            $("detail-" + a).textContent = VEHICLE_TYPES.map(k => k + ": " + (counts[k] || 0)).join(" · ");
        });
        $("active").textContent = s.active.toUpperCase();
        $("remaining").textContent = s.phase_remaining;
        $("observations").textContent = data.summary.vehicle_observations;
        $("samples").textContent = data.summary.samples;
        $("density").textContent = data.summary.average_density;
        $("eventsCount").textContent = data.summary.events;
        $("cars").textContent = totals.car;
        $("motorcycles").textContent = totals.motorcycle;
        $("buses").textContent = totals.bus;
        $("trucks").textContent = totals.truck;

        if (countChart) { countChart.data.datasets[0].data = VEHICLE_TYPES.map(k => totals[k]); countChart.update("none"); }
        if (densityChart) { densityChart.data.datasets[0].data = APPROACHES.map(a => s.densities[a]); densityChart.update("none"); }

        const eventResponse = await fetch("/api/events", { cache: "no-store" });
        const events = await eventResponse.json();
        $("eventList").innerHTML = events.length ? events.map(e => `<div class="event"><strong>${escapeHtml(e.type)}</strong> · ${escapeHtml(e.details)}<br><small>${escapeHtml(e.time)}</small></div>`).join("") : "No events recorded yet.";
    } catch (error) {
        console.error(error);
        $("aiStatus").textContent = "CONNECTION ERROR";
        $("aiStatus").title = error.message;
    }
}

function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

document.addEventListener("DOMContentLoaded", () => {
    makeCharts();
    refresh();
    setInterval(refresh, 1500);
});
