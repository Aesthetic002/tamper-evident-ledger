import {
    detectAIAnomalies,
    getAIAnomalies,
    getOCRStats,
    retrainAIModel,
} from "./api.js";

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
const loading = document.querySelector("#ai-dashboard-loading");
const errorRegion = document.querySelector("#ai-dashboard-error");
const content = document.querySelector("#ai-dashboard-content");
const alertsBody = document.querySelector("#ai-alerts-body");
const emptyState = document.querySelector("#ai-alerts-empty");
const statusRegion = document.querySelector("#ai-dashboard-status");
const detectButton = document.querySelector("#detect-anomalies");
const retrainButton = document.querySelector("#retrain-model");
let categoryChart;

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
                ? `${alert.event_type} #${alert.event_id}`
                : `Record #${alert.record_id}`,
        ),
        cell(alert.anomaly_type),
        cell(`${alert.risk_level} · ${Number(alert.risk_score).toFixed(2)}`),
        cell(alert.reason),
        cell(alert.status),
    );
    return row;
}

function displayError(message) {
    errorRegion.textContent = message;
    errorRegion.hidden = false;
}

function renderCategoryChart(alerts) {
    const error = document.querySelector("#anomaly-chart-error");
    if (!window.Chart) {
        error.textContent = "The anomaly category chart could not be loaded.";
        error.hidden = false;
        return;
    }
    const categories = new Map();
    alerts.forEach((alert) => {
        categories.set(
            alert.anomaly_type,
            (categories.get(alert.anomaly_type) || 0) + 1,
        );
    });
    if (categoryChart) categoryChart.destroy();
    categoryChart = new window.Chart(
        document.querySelector("#anomaly-category-chart"),
        {
            type: "doughnut",
            data: {
                labels: [...categories.keys()],
                datasets: [{
                    data: [...categories.values()],
                    backgroundColor: [
                        "#1F4E9C",
                        "#C62828",
                        "#E08A00",
                        "#1B8A3C",
                        "#667085",
                    ],
                    borderColor: "transparent",
                }],
            },
            options: {
                maintainAspectRatio: false,
                plugins: { legend: { position: "bottom" } },
            },
        },
    );
    error.hidden = true;
}

async function loadDashboard() {
    loading.hidden = false;
    errorRegion.hidden = true;
    try {
        const result = await getAIAnomalies();
        document.querySelector("#anomaly-record-count").textContent =
            String(result.records_analyzed);
        document.querySelector("#anomaly-alert-count").textContent =
            String(result.total_alerts);
        document.querySelector("#anomaly-high-count").textContent =
            String(result.risk_levels.HIGH);
        document.querySelector("#anomaly-medium-count").textContent =
            String(result.risk_levels.MEDIUM);
        document.querySelector("#anomaly-low-count").textContent =
            String(result.risk_levels.LOW);
        document.querySelector("#model-status").textContent =
            result.model_status || "Available to administrator";
        document.querySelector("#model-trained-at").textContent =
            result.last_training_time
                ? new Date(result.last_training_time).toLocaleString()
                : "Not trained";
        document.querySelector("#verifier-model-status").textContent =
            result.verifier_model_status || "Available to administrator";
        document.querySelector("#verifier-model-trained-at").textContent =
            result.verifier_last_training_time
                ? new Date(result.verifier_last_training_time).toLocaleString()
                : "Not trained";
        const ocrStatsError = document.querySelector("#ocr-stats-error");
        try {
            const ocrStats = await getOCRStats();
            document.querySelector("#ocr-total-count").textContent =
                String(ocrStats.total);
            document.querySelector("#ocr-verified-count").textContent =
                String(ocrStats.verified);
            document.querySelector("#ocr-mismatch-count").textContent =
                String(ocrStats.mismatches);
            document.querySelector("#ocr-review-count").textContent =
                String(ocrStats.review_required);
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
