import { getAIAnomalies, readableLabel } from "./api.js";

const loading = document.querySelector("#anomaly-alerts-loading");
const errorRegion = document.querySelector("#anomaly-alerts-error");
const emptyState = document.querySelector("#anomaly-alerts-empty");
const tableBody = document.querySelector("#anomaly-alerts-body");

function addCell(row, value) {
    const cell = document.createElement("td");
    cell.textContent = value === null || value === undefined
        ? "Not available"
        : String(value);
    row.append(cell);
}

function renderAlert(alert) {
    const row = document.createElement("tr");
    addCell(row, new Date(alert.detected_at).toLocaleString());
    addCell(
        row,
        alert.record_id === null
            ? `${readableLabel(alert.event_type)} #${alert.event_id}`
            : `Record #${alert.record_id}`,
    );
    addCell(row, readableLabel(alert.anomaly_type));
    addCell(row, readableLabel(alert.risk_level));
    addCell(row, Number(alert.risk_score).toFixed(2));
    addCell(row, alert.reason);
    addCell(row, readableLabel(alert.status));
    return row;
}

async function loadAlerts() {
    loading.hidden = false;
    errorRegion.hidden = true;
    try {
        const result = await getAIAnomalies();
        tableBody.replaceChildren(...result.alerts.map(renderAlert));
        emptyState.hidden = result.alerts.length > 0;
    } catch (error) {
        errorRegion.textContent =
            error.message || "AI anomaly alerts could not be loaded.";
        errorRegion.hidden = false;
    } finally {
        loading.hidden = true;
    }
}

loadAlerts();
