import { getAIResults, readableLabel } from "./api.js";
import { columnChart, rowChart } from "./charts.js";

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
    const methods = result.metric_comparison;
    const methodColors = ["neutral", "chart-a", "valid"];
    columnChart(
        document.querySelector("#metric-comparison-chart"),
        ["Precision", "Recall", "F1"],
        methods.map((method, index) => ({
            name: method.method,
            color: methodColors[index],
            values: [method.precision, method.recall, method.f1],
        })),
        {
            maximum: 1,
            showValues: true,
            format: (value) => `${Math.round(value * 100)}%`,
        },
    );

    const anomalyTypes = result.anomalies_by_type;
    columnChart(
        document.querySelector("#anomalies-by-type-chart"),
        anomalyTypes.map((item) => readableLabel(item.type)),
        [
            {
                name: "Caught",
                color: "valid",
                values: anomalyTypes.map((item) => item.caught),
            },
            {
                name: "Missed",
                color: "warning",
                values: anomalyTypes.map((item) => item.missed),
            },
        ],
        { stacked: true },
    );

    const histogram = result.risk_histogram;
    columnChart(
        document.querySelector("#risk-histogram-chart"),
        histogram.bins,
        [
            { name: "Normal", color: "chart-a", values: histogram.normal },
            { name: "Anomalous", color: "failure", values: histogram.anomalous },
        ],
        { logarithmic: true },
    );

    rowChart(
        document.querySelector("#verifier-windows-chart"),
        result.verifier_windows.map((item) => {
            const time = item.window_start.replace("T", " ");
            return {
                // The year is in the tooltip, so the name fits.
                label: `${item.verifier}, ${time.slice(5)}`,
                value: item.lookups,
                color: item.is_abuse ? "failure" : "chart-a",
                title: `${item.verifier}, ${time}: ${item.lookups} lookups${
                    item.is_abuse ? " (abuse)" : ""}`,
            };
        }),
        { name: "Lookups" },
    );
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
