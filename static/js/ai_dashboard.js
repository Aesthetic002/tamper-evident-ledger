import {
    detectAIAnomalies,
    getAIAnomalies,
    getOCRStats,
    readableLabel,
    retrainAIModel,
} from "./api.js";
import { rowChart } from "./charts.js";

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
const loading = document.querySelector("#ai-dashboard-loading");
const errorRegion = document.querySelector("#ai-dashboard-error");
const content = document.querySelector("#ai-dashboard-content");
const alertsBody = document.querySelector("#ai-alerts-body");
const emptyState = document.querySelector("#ai-alerts-empty");
const statusRegion = document.querySelector("#ai-dashboard-status");
const detectButton = document.querySelector("#detect-anomalies");
const retrainButton = document.querySelector("#retrain-model");

function cell(value) {
    const element = document.createElement("td");
    element.textContent = value === null || value === undefined
        ? "Not available"
        : String(value);
    return element;
}

function renderAlert(alert) {
    const row = document.createElement("tr");
    row.append(
        cell(new Date(alert.detected_at).toLocaleString()),
        cell(
            alert.record_id === null
                ? `${readableLabel(alert.event_type)} #${alert.event_id}`
                : `Record #${alert.record_id}`,
        ),
        cell(readableLabel(alert.anomaly_type)),
        cell(`${readableLabel(alert.risk_level)}, ${Number(alert.risk_score).toFixed(2)}`),
        cell(alert.reason),
        cell(readableLabel(alert.status)),
    );
    return row;
}

function displayError(message) {
    errorRegion.textContent = message;
    errorRegion.hidden = false;
}

function renderCategoryChart(alerts) {
    const categories = new Map();
    alerts.forEach((alert) => {
        const label = readableLabel(alert.anomaly_type);
        categories.set(label, (categories.get(label) || 0) + 1);
    });
    const rows = [...categories].sort((a, b) => b[1] - a[1]);
    rowChart(
        document.querySelector("#anomaly-category-chart"),
        rows.map(([label, value]) => ({ label, value, color: "chart-a" })),
        { name: "Alerts" },
    );
}

async function loadDashboard() {
    loading.hidden = false;
    errorRegion.hidden = true;
    try {
        const result = await getAIAnomalies();
        document.querySelector("#anomaly-record-count").textContent =
            Number(result.records_analyzed).toLocaleString();
        document.querySelector("#anomaly-alert-count").textContent =
            Number(result.total_alerts).toLocaleString();
        document.querySelector("#anomaly-high-count").textContent =
            Number(result.risk_levels.HIGH).toLocaleString();
        document.querySelector("#anomaly-medium-count").textContent =
            Number(result.risk_levels.MEDIUM).toLocaleString();
        document.querySelector("#anomaly-low-count").textContent =
            Number(result.risk_levels.LOW).toLocaleString();
        document.querySelector("#model-status").textContent =
            readableLabel(result.model_status) || "Available to administrator";
        document.querySelector("#model-trained-at").textContent =
            result.last_training_time
                ? new Date(result.last_training_time).toLocaleString()
                : "Not trained";
        document.querySelector("#verifier-model-status").textContent =
            readableLabel(result.verifier_model_status) || "Available to administrator";
        document.querySelector("#verifier-model-trained-at").textContent =
            result.verifier_last_training_time
                ? new Date(result.verifier_last_training_time).toLocaleString()
                : "Not trained";
        const ocrStatsError = document.querySelector("#ocr-stats-error");
        try {
            const ocrStats = await getOCRStats();
            document.querySelector("#ocr-total-count").textContent =
                Number(ocrStats.total).toLocaleString();
            document.querySelector("#ocr-verified-count").textContent =
                Number(ocrStats.verified).toLocaleString();
            document.querySelector("#ocr-mismatch-count").textContent =
                Number(ocrStats.mismatches).toLocaleString();
            document.querySelector("#ocr-review-count").textContent =
                Number(ocrStats.review_required).toLocaleString();
            ocrStatsError.hidden = true;
        } catch (error) {
            ocrStatsError.textContent =
                error.message || "OCR statistics could not be loaded.";
            ocrStatsError.hidden = false;
        }
        alertsBody.replaceChildren(...result.alerts.map(renderAlert));
        emptyState.hidden = result.alerts.length > 0;
        renderCategoryChart(result.alerts);
        content.hidden = false;
    } catch (error) {
        displayError(error.message || "AI anomaly status could not be loaded.");
    } finally {
        loading.hidden = true;
    }
}

async function runAction(button, action, successMessage) {
    if (!csrfToken) {
        displayError("The security token is unavailable. Reload the page and retry.");
        return;
    }
    button.disabled = true;
    detectButton.disabled = true;
    retrainButton.disabled = true;
    errorRegion.hidden = true;
    statusRegion.textContent = `${action} in progress.`;
    try {
        await (
            action === "Detection"
                ? detectAIAnomalies(csrfToken)
                : retrainAIModel(csrfToken)
        );
        statusRegion.textContent = successMessage;
        await loadDashboard();
    } catch (error) {
        displayError(error.message || `${action} failed.`);
        statusRegion.textContent = "";
    } finally {
        button.disabled = false;
        detectButton.disabled = false;
        retrainButton.disabled = false;
    }
}

detectButton.addEventListener("click", () => {
    runAction(
        detectButton,
        "Detection",
        "Anomaly detection completed. Review all AI-generated warnings.",
    );
});
retrainButton.addEventListener("click", () => {
    runAction(
        retrainButton,
        "Retraining",
        "Model retraining completed. No accuracy claim is implied.",
    );
});

loadDashboard();
