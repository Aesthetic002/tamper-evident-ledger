import { getAuditLogs, getVerificationLogs, readableLabel } from "./api.js";

const filtersForm = document.querySelector("#log-filters");
const tabs = [...document.querySelectorAll("[data-log-type]")];
const tableHead = document.querySelector("#logs-table-head");
const tableBody = document.querySelector("#logs-table-body");
const errorRegion = document.querySelector("#logs-error");
const loading = document.querySelector("#logs-loading");
const emptyState = document.querySelector("#logs-empty");
const pageSummary = document.querySelector("#page-summary");
const previousButton = document.querySelector("#previous-page");
const nextButton = document.querySelector("#next-page");
const actionFilter = document.querySelector("#action-filter");
const outcomeFilter = document.querySelector("#outcome-filter");
const resultFilter = document.querySelector("#result-filter");

let activeLog = "audit";
let currentPage = 1;
let totalPages = 1;
let requestSequence = 0;

const columnDefinitions = {
    audit: [
        ["log_id", "Log ID"],
        ["action_time", "Time"],
        ["user_id", "User ID"],
        ["user_name", "User"],
        ["role_name", "Role"],
        ["action", "Action"],
        ["outcome", "Outcome"],
        ["record_id", "Record"],
        ["details", "Details"],
    ],
    verification: [
        ["verification_id", "Verification ID"],
        ["verification_time", "Time"],
        ["verified_by", "Verifier ID"],
        ["verifier_name", "Verifier"],
        ["certificate_id", "Certificate ID"],
        ["attempted_certificate_no", "Attempted certificate number"],
        ["result", "Result"],
        ["remarks", "Remarks"],
    ],
};

function currentFilters() {
    return {
        action: document.querySelector("#filter-action").value,
        outcome: document.querySelector("#filter-outcome").value,
        result: document.querySelector("#filter-result").value,
        from: document.querySelector("#filter-from").value,
        to: document.querySelector("#filter-to").value,
    };
}

function formatValue(field, value) {
    if (value === null || value === undefined || value === "") return "—";
    if (field.endsWith("_time")) {
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
    }
    if (["action", "outcome", "result"].includes(field)) {
        return readableLabel(value);
    }
    return String(value);
}

function renderTable(items) {
    const columns = columnDefinitions[activeLog];
    const headerRow = document.createElement("tr");
    columns.forEach(([, label]) => {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = label;
        headerRow.append(cell);
    });
    tableHead.replaceChildren(headerRow);

    const rows = items.map((item) => {
        const row = document.createElement("tr");
        columns.forEach(([field]) => {
            const cell = document.createElement("td");
            cell.textContent = formatValue(field, item[field]);
            row.append(cell);
        });
        return row;
    });
    tableBody.replaceChildren(...rows);
    emptyState.hidden = items.length > 0;
}

function updatePagination(result) {
    currentPage = Math.max(1, Number(result.page) || 1);
    totalPages = Math.max(1, Number(result.total_pages) || 1);
    previousButton.disabled = currentPage <= 1;
    nextButton.disabled = currentPage >= totalPages;
    pageSummary.textContent =
        `Page ${currentPage} of ${totalPages} · ${result.total} entries`;
}

function updateTabPresentation() {
    tabs.forEach((tab) => {
        const selected = tab.dataset.logType === activeLog;
        tab.setAttribute("aria-selected", String(selected));
        tab.tabIndex = selected ? 0 : -1;
    });
    actionFilter.hidden = activeLog !== "audit";
    outcomeFilter.hidden = activeLog !== "audit";
    resultFilter.hidden = activeLog !== "verification";
    document.querySelector("#logs-panel").setAttribute(
        "aria-labelledby",
        activeLog === "audit" ? "audit-tab" : "verification-tab",
    );
}

async function loadPage(page = 1) {
    const requestId = ++requestSequence;
    loading.hidden = false;
    errorRegion.hidden = true;
    try {
        const fetchLogs = activeLog === "audit"
            ? getAuditLogs
            : getVerificationLogs;
        const result = await fetchLogs({ ...currentFilters(), page });
        if (requestId !== requestSequence) return;
        renderTable(result.items);
        updatePagination(result);
    } catch (error) {
        if (requestId !== requestSequence) return;
        tableHead.replaceChildren();
        tableBody.replaceChildren();
        emptyState.hidden = true;
        errorRegion.textContent =
            error.message || "Logs could not be loaded.";
        errorRegion.hidden = false;
        pageSummary.textContent = "Log entries unavailable";
        previousButton.disabled = true;
        nextButton.disabled = true;
    } finally {
        if (requestId === requestSequence) loading.hidden = true;
    }
}

tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => {
        activeLog = tab.dataset.logType;
        currentPage = 1;
        updateTabPresentation();
        loadPage();
    });

    tab.addEventListener("keydown", (event) => {
        if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const nextTab = tabs[(index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
        nextTab.focus();
        nextTab.click();
    });
});

filtersForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (
        document.querySelector("#filter-from").value &&
        document.querySelector("#filter-to").value &&
        document.querySelector("#filter-from").value >
            document.querySelector("#filter-to").value
    ) {
        const message = "The start date must be on or before the end date.";
        errorRegion.textContent = message;
        errorRegion.hidden = false;
        return;
    }
    currentPage = 1;
    loadPage();
});

document.querySelector("#clear-filters").addEventListener("click", () => {
    filtersForm.reset();
    currentPage = 1;
    loadPage();
});

previousButton.addEventListener("click", () => {
    if (currentPage > 1) loadPage(currentPage - 1);
});

nextButton.addEventListener("click", () => {
    if (currentPage < totalPages) loadPage(currentPage + 1);
});

updateTabPresentation();
loadPage();
