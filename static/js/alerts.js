import {
    getAlerts,
    readableLabel,
    showToast,
    updateAlert,
} from "./api.js";
import { rowChart } from "./charts.js";

const tableBody = document.querySelector("#alerts-table-body");
const filtersForm = document.querySelector("#alert-filters");
const errorRegion = document.querySelector("#alerts-error");
const actionError = document.querySelector("#alert-action-error");
const actionStatus = document.querySelector("#alert-action-status");
const loading = document.querySelector("#alerts-loading");
const emptyState = document.querySelector("#alerts-empty");
const statusChart = document.querySelector("#alert-status-chart");
const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
const stats = { open: 0, reviewed: 0, dismissed: 0 };

function updateStatsChart() {
    document.querySelector("#open-count").textContent = String(stats.open);
    document.querySelector("#reviewed-count").textContent =
        String(stats.reviewed);
    document.querySelector("#dismissed-count").textContent =
        String(stats.dismissed);

    renderChart();
}

function createCell(text) {
    const cell = document.createElement("td");
    cell.textContent = text;
    return cell;
}

function formatTime(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function riskCell(score) {
    const cell = document.createElement("td");
    const value = Number.isFinite(score) ? Math.min(1, Math.max(0, score)) : 0;
    const wrapper = document.createElement("div");
    wrapper.className = "risk-cell";
    wrapper.setAttribute("role", "img");
    wrapper.setAttribute("aria-label", `Advisory risk score ${value.toFixed(2)} of 1`);

    const track = document.createElement("span");
    track.className = "risk-track";
    const bar = document.createElement("span");
    bar.className = "risk-fill";
    bar.style.width = `${value * 100}%`;
    bar.setAttribute("aria-hidden", "true");
    track.append(bar);

    const number = document.createElement("span");
    number.className = "risk-value";
    number.textContent = value.toFixed(2);
    wrapper.append(track, number);
    cell.append(wrapper);
    return cell;
}

function renderRow(alert) {
    const row = document.createElement("tr");
    row.dataset.alertId = String(alert.alert_id);
    row.dataset.status = alert.status;

    row.append(
        createCell(formatTime(alert.detected_at)),
        createCell(readableLabel(alert.type)),
        createCell(
            alert.record_id === null
                ? `${alert.event_type === "VERIFICATION" ? "Verification" : "Event"} #${alert.event_id}`
                : `#${alert.record_id}`,
        ),
        riskCell(alert.risk_score),
        createCell(alert.reason),
        createCell(readableLabel(alert.status)),
    );

    const actions = document.createElement("td");
    if (alert.status === "open") {
        actions.append(
            createActionButton(alert.alert_id, "review", "Review"),
            createActionButton(alert.alert_id, "dismiss", "Dismiss"),
        );
    } else {
        const complete = document.createElement("span");
        complete.className = "muted";
        complete.textContent =
            alert.status === "reviewed" ? "Reviewed" : "Dismissed";
        actions.append(complete);
    }
    row.append(actions);
    return row;
}

function createActionButton(alertId, action, label) {
    const button = document.createElement("button");
    button.className = "button button-secondary alert-action";
    button.type = "button";
    button.dataset.alertId = String(alertId);
    button.dataset.action = action;
    button.textContent = label;
    return button;
}

function renderChart() {
    rowChart(statusChart, [
        { label: "Open", value: stats.open, color: "warning" },
        { label: "Reviewed", value: stats.reviewed, color: "chart-a" },
        { label: "Dismissed", value: stats.dismissed, color: "border-strong" },
    ], { name: "Alerts" });
}

async function loadAlerts() {
    loading.hidden = false;
    errorRegion.hidden = true;
    try {
        const result = await getAlerts({
            risk_level: document.querySelector("#alert-risk-filter").value,
            from: document.querySelector("#alert-from-filter").value,
            to: document.querySelector("#alert-to-filter").value,
        });
        Object.assign(stats, result.stats);
        tableBody.replaceChildren(
            ...result.alerts.map(renderRow),
        );
        emptyState.hidden = result.alerts.length !== 0;
        updateStatsChart();
    } catch (error) {
        tableBody.replaceChildren();
        emptyState.hidden = true;
        errorRegion.textContent = error.message || "Alerts could not be loaded.";
        errorRegion.hidden = false;
    } finally {
        loading.hidden = true;
    }
}

filtersForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const from = document.querySelector("#alert-from-filter").value;
    const to = document.querySelector("#alert-to-filter").value;
    if (from && to && from > to) {
        errorRegion.textContent =
            "The start date must be on or before the end date.";
        errorRegion.hidden = false;
        return;
    }
    loadAlerts();
});

document.querySelector("#clear-alert-filters").addEventListener("click", () => {
    filtersForm.reset();
    loadAlerts();
});

tableBody.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action][data-alert-id]");
    if (!button || !csrfToken) return;

    const alertId = Number(button.dataset.alertId);
    const action = button.dataset.action;
    const row = button.closest("tr");
    if (!row || row.dataset.status !== "open") return;

    row.querySelectorAll(".alert-action").forEach((item) => {
        item.disabled = true;
    });
    const buttonLabels = new Map(
        [...row.querySelectorAll(".alert-action")].map((item) => [
            item,
            item.textContent,
        ]),
    );
    button.textContent = "Saving...";
    actionError.hidden = true;
    actionStatus.textContent = `Saving alert ${alertId}.`;
    try {
        const result = await updateAlert(alertId, action, csrfToken);
        const previousStatus = row.dataset.status;
        row.dataset.status = result.status;
        row.children[5].textContent = readableLabel(result.status);
        row.children[6].replaceChildren();
        const completion = document.createElement("span");
        completion.className = "muted";
        completion.textContent =
            result.status === "reviewed" ? "Reviewed" : "Dismissed";
        row.children[6].append(completion);

        stats[previousStatus] -= 1;
        stats[result.status] += 1;
        updateStatsChart();
        actionStatus.textContent = `Alert ${alertId} ${result.status}.`;
        showToast(`Alert ${result.status}.`, "success");
    } catch (error) {
        buttonLabels.forEach((label, item) => {
            item.disabled = false;
            item.textContent = label;
        });
        actionStatus.textContent = "";
        actionError.textContent =
            error.message || "The alert could not be updated.";
        actionError.hidden = false;
    }
});

loadAlerts();
