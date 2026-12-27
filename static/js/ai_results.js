import { getAIResults } from "./api.js";

const loading = document.querySelector("#ai-results-loading");
const errorRegion = document.querySelector("#ai-results-error");
const emptyState = document.querySelector("#ai-results-empty");
const resultsContent = document.querySelector("#ai-results-content");

function formatPercent(value) {
    if (value === null || value === undefined) return "—";
    return `${(Number(value) * 100).toFixed(1)}%`;
}

function renderModelStatus(status) {
    const region = document.querySelector("#ai-model-status");
    if (!status.trained) {
        region.textContent =
            "No model has been trained yet. Train it from the AI dashboard to see scores.";
    } else if (!status.has_labels) {
        region.textContent =
            "No scored event has an anomaly label, so precision, recall, and F1 cannot be measured.";
    } else {
        region.textContent = "";
    }
    region.hidden = !region.textContent;
}

function renderModelBreakdown(models) {
    const body = document.querySelector("#model-breakdown-body");
    body.replaceChildren();
    const count = new Intl.NumberFormat();
    models.forEach((model) => {
        const row = document.createElement("tr");
        [
            model.model,
            model.trained ? "Trained" : "Not trained",
            model.trained ? count.format(model.events) : "—",
            model.trained ? count.format(model.flagged) : "—",
            formatPercent(model.precision),
            formatPercent(model.recall),
            formatPercent(model.f1),
        ].forEach((text) => {
            const cell = document.createElement("td");
            cell.textContent = text;
            row.append(cell);
        });
        body.append(row);
    });
}

function renderChainTests(tests) {
    const body = document.querySelector("#chain-tests-body");
    body.replaceChildren();
    tests.forEach((test) => {
        const row = document.createElement("tr");
        const name = document.createElement("td");
        name.textContent = test.name;
        const status = document.createElement("td");
        status.textContent = test.status;
        status.className = test.status === "PASS"
            ? "test-status-pass"
            : "test-status-fail";
        const detail = document.createElement("td");
        detail.textContent = test.detail;
        row.append(name, status, detail);
        body.append(row);
    });
}

function renderConfusionMatrix(matrix) {
    document.querySelector("#confusion-tp").textContent =
        String(matrix.true_positive ?? "—");
    document.querySelector("#confusion-fn").textContent =
        String(matrix.false_negative ?? "—");
    document.querySelector("#confusion-fp").textContent =
        String(matrix.false_positive ?? "—");
    document.querySelector("#confusion-tn").textContent =
        String(matrix.true_negative ?? "—");
}

function renderCharts(result) {
    if (!window.Chart) {
        throw new Error("Chart.js could not be loaded.");
    }

    const methods = result.metric_comparison;
    new window.Chart(document.querySelector("#metric-comparison-chart"), {
        type: "bar",
        data: {
            labels: ["Precision", "Recall", "F1"],
            datasets: methods.map((method, index) => ({
                label: method.method,
                data: [method.precision, method.recall, method.f1],
                backgroundColor: ["#1F4E9C", "#1B8A3C", "#E08A00"][index],
            })),
        },
        options: {
            maintainAspectRatio: false,
            scales: { y: { min: 0, max: 1 } },
        },
    });

    const anomalyTypes = result.anomalies_by_type;
    new window.Chart(document.querySelector("#anomalies-by-type-chart"), {
        type: "bar",
        data: {
            labels: anomalyTypes.map((item) => item.type),
            datasets: [
                {
                    label: "Caught",
                    data: anomalyTypes.map((item) => item.caught),
                    backgroundColor: "#1B8A3C",
                },
                {
                    label: "Missed",
                    data: anomalyTypes.map((item) => item.missed),
                    backgroundColor: "#E08A00",
                },
            ],
        },
        options: {
            maintainAspectRatio: false,
            scales: {
                x: { stacked: true },
                y: { stacked: true, beginAtZero: true },
            },
        },
    });

    const histogram = result.risk_histogram;
    new window.Chart(document.querySelector("#risk-histogram-chart"), {
        type: "bar",
        data: {
            labels: histogram.bins,
            datasets: [
                {
                    label: "Normal",
                    data: histogram.normal.map((count) => count || null),
                    backgroundColor: "#1F4E9C",
                },
                {
                    label: "Anomalous",
                    data: histogram.anomalous.map((count) => count || null),
                    backgroundColor: "#C62828",
                },
            ],
        },
        options: {
            maintainAspectRatio: false,
            scales: {
                y: {
                    type: "logarithmic",
                    min: 1,
                    ticks: { precision: 0 },
                },
            },
        },
    });

    const windows = result.verifier_windows;
    new window.Chart(document.querySelector("#verifier-windows-chart"), {
        type: "bar",
        data: {
            labels: windows.map(
                (item) => `${item.verifier} · ${item.window_start}`,
            ),
            datasets: [{
                label: "Lookups",
                data: windows.map((item) => item.lookups),
                backgroundColor: windows.map(
                    (item) => item.is_abuse ? "#C62828" : "#1F4E9C",
                ),
            }],
        },
        options: {
            indexAxis: "y",
            maintainAspectRatio: false,
            scales: { x: { beginAtZero: true } },
        },
    });
}

function renderResults(result) {
    document.querySelector("#kpi-records").textContent =
        new Intl.NumberFormat().format(result.kpis.records);
    document.querySelector("#kpi-anomalies").textContent =
        new Intl.NumberFormat().format(result.kpis.anomalies);
    document.querySelector("#kpi-precision").textContent =
        formatPercent(result.kpis.precision);
    document.querySelector("#kpi-recall").textContent =
        formatPercent(result.kpis.recall);
    document.querySelector("#kpi-f1").textContent =
        formatPercent(result.kpis.f1);
    renderModelStatus(result.model_status);
    renderModelBreakdown(result.model_breakdown);
    renderChainTests(result.chain_tests);
    renderConfusionMatrix(result.confusion_matrix);
    renderCharts(result);
}

async function loadResults() {
    errorRegion.hidden = true;
    emptyState.hidden = true;
    resultsContent.hidden = true;
    loading.hidden = false;
    try {
        const result = await getAIResults();
        const hasData = result.kpis.records > 0 ||
            result.kpis.anomalies > 0 ||
            result.verifier_windows.length > 0;
        if (hasData) {
            renderResults(result);
            resultsContent.hidden = false;
        } else {
            emptyState.hidden = false;
        }
    } catch (error) {
        errorRegion.textContent =
            error.message || "AI results could not be loaded.";
        errorRegion.hidden = false;
    } finally {
        loading.hidden = true;
    }
}

loadResults();
