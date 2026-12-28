import {
    getLedgerRecords,
    showToast,
    verifyLedgerChain,
} from "./api.js";

const PAGE_SIZE = 20;
const searchForm = document.querySelector("#ledger-search");
const searchInput = document.querySelector("#ledger-record-id");
const clearSearchButton = document.querySelector("#clear-search");
const verifyButton = document.querySelector("#verify-chain");
const verifyLoading = document.querySelector("#verify-chain-loading");
const toggleTableButton = document.querySelector("#toggle-table");
const blockView = document.querySelector("#ledger-block-view");
const tableView = document.querySelector("#ledger-table-view");
const tableBody = document.querySelector("#ledger-table-body");
const loading = document.querySelector("#ledger-loading");
const emptyState = document.querySelector("#ledger-empty");
const errorRegion = document.querySelector("#ledger-error");
const statusBanner = document.querySelector("#chain-status");
const failureSummary = document.querySelector("#verification-failure-details");
const pageStatus = document.querySelector("#page-status");
const previousButton = document.querySelector("#previous-page");
const nextButton = document.querySelector("#next-page");

const params = new URLSearchParams(window.location.search);
let page = Math.max(1, Number.parseInt(params.get("page") || "1", 10) || 1);
let recordId = params.get("record_id") || "";
let totalPages = 0;
let verification = null;
let tableVisible = false;

if (recordId) searchInput.value = recordId;

function shortenHash(hash) {
    return hash.length > 14
        ? `${hash.slice(0, 8)}…${hash.slice(-6)}`
        : hash;
}

function makeHashDisplay(hash, label) {
    const display = document.createElement("span");
    display.className = "hash-display";

    const value = document.createElement("code");
    value.className = "hash-value";
    value.textContent = shortenHash(hash);
    value.title = hash;

    const copy = document.createElement("button");
    copy.className = "button button-secondary hash-copy";
    copy.type = "button";
    copy.dataset.copyHash = hash;
    copy.setAttribute("aria-label", `Copy ${label}`);
    copy.textContent = "Copy";

    display.append(value, copy);
    return display;
}

function addHashLine(parent, previousHash, currentHash) {
    const line = document.createElement("div");
    line.className = "ledger-hash-line";

    const previousLabel = document.createElement("span");
    previousLabel.className = "ledger-hash-label";
    previousLabel.textContent = "prev_hash:";

    const arrow = document.createElement("span");
    arrow.className = "ledger-hash-arrow";
    arrow.setAttribute("aria-label", "leads to");
    arrow.textContent = "→";

    const currentLabel = document.createElement("span");
    currentLabel.className = "ledger-hash-label";
    currentLabel.textContent = "curr_hash:";

    line.append(
        previousLabel,
        makeHashDisplay(previousHash, "previous hash"),
        arrow,
        currentLabel,
        makeHashDisplay(currentHash, "current hash"),
    );
    parent.append(line);
}

function makeCorrectionLink(recordIdToCorrect) {
    const paragraph = document.createElement("p");
    paragraph.className = "ledger-correction";
    const link = document.createElement("a");
    link.href = `/ledger?record_id=${encodeURIComponent(recordIdToCorrect)}`;
    link.textContent = `Correction of record #${recordIdToCorrect}`;
    paragraph.append(link);
    return paragraph;
}

function makeBlock(record) {
    const block = document.createElement("article");
    block.className = "ledger-block";
    block.id = `ledger-record-${record.record_id}`;
    block.dataset.recordId = record.record_id;

    const heading = document.createElement("h2");
    heading.textContent = `Record #${record.record_id}`;

    const marks = document.createElement("p");
    marks.textContent = `Marks: ${record.marks_or_result}`;

    block.append(heading, marks);
    addHashLine(block, record.prev_hash, record.curr_hash);

    if (record.corrects_record_id !== null) {
        block.append(makeCorrectionLink(record.corrects_record_id));
    }

    const status = document.createElement("span");
    status.className = "ledger-record-status";
    status.dataset.recordStatus = "";
    status.hidden = true;
    block.append(status);

    const details = document.createElement("div");
    details.className = "ledger-failure-details";
    details.dataset.failureDetails = "";
    details.hidden = true;
    block.append(details);
    return block;
}

function makeTableHash(hash) {
    const code = document.createElement("code");
    code.className = "hash-value";
    code.textContent = shortenHash(hash);
    code.title = hash;
    return code;
}

function makeTableRow(record) {
    const row = document.createElement("tr");
    row.dataset.recordId = record.record_id;
    const values = [
        `#${record.record_id}`,
        String(record.marks_or_result),
    ];
    values.forEach((value) => {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
    });

    [record.prev_hash, record.curr_hash].forEach((hash) => {
        const cell = document.createElement("td");
        cell.append(makeTableHash(hash));
        row.append(cell);
    });

    const correctionCell = document.createElement("td");
    if (record.corrects_record_id !== null) {
        const link = document.createElement("a");
        link.href = `/ledger?record_id=${encodeURIComponent(record.corrects_record_id)}`;
        link.textContent = `Record #${record.corrects_record_id}`;
        correctionCell.append(link);
    } else {
        correctionCell.textContent = "—";
    }
    row.append(correctionCell);

    const statusCell = document.createElement("td");
    statusCell.dataset.tableStatus = "";
    row.append(statusCell);
    return row;
}

function syncUrl() {
    const url = new URL(window.location.href);
    url.searchParams.set("page", String(page));
    if (recordId) {
        url.searchParams.set("record_id", recordId);
    } else {
        url.searchParams.delete("record_id");
    }
    window.history.replaceState(null, "", url);
}

function renderRecords(records) {
    blockView.replaceChildren();
    tableBody.replaceChildren();

    records.forEach((record, index) => {
        if (index > 0) {
            const arrow = document.createElement("div");
            arrow.className = "ledger-arrow";
            arrow.setAttribute("aria-hidden", "true");
            blockView.append(arrow);
        }
        blockView.append(makeBlock(record));
        tableBody.append(makeTableRow(record));
    });
    applyVerification();
}

function updatePagination() {
    const pageCount = totalPages || 0;
    pageStatus.textContent = pageCount
        ? `Page ${page} of ${pageCount}`
        : "Page 0 of 0";
    previousButton.disabled = page <= 1 || pageCount === 0;
    nextButton.disabled = pageCount === 0 || page >= pageCount;
}

async function loadRecords() {
    loading.hidden = false;
    emptyState.hidden = true;
    errorRegion.hidden = true;
    try {
        const payload = await getLedgerRecords({ page, recordId });
        totalPages = payload.total_pages;
        renderRecords(payload.records);
        emptyState.hidden = payload.records.length !== 0;
        updatePagination();
        syncUrl();
    } catch (error) {
        blockView.replaceChildren();
        tableBody.replaceChildren();
        emptyState.hidden = true;
        totalPages = 0;
        updatePagination();
        errorRegion.textContent = error.message || "Could not load ledger records.";
        errorRegion.hidden = false;
    } finally {
        loading.hidden = true;
    }
}

function renderFailureDetails(container, failures) {
    container.replaceChildren();
    failures.forEach((failure) => {
        const item = document.createElement("p");
        const type = document.createElement("strong");
        type.textContent = `${failure.failure_type}: `;
        item.append(type, document.createTextNode(failure.detail));
        container.append(item);
    });
    container.hidden = failures.length === 0;
}

// An intact record whose neighbour was removed has only a broken link.
function failureLabel(entry) {
    const changed = (entry.failures || []).some((failure) =>
        ["CURR_HASH_MISMATCH", "RECORD_CONTENT_INVALID"]
            .includes(failure.failure_type));
    return changed ? "Changed" : "Link broken";
}

function applyVerification() {
    if (!verification) return;

    const verificationIndex = new Map(
        verification.records.map((entry, index) => [entry.record_id, index]),
    );
    const firstInvalidIndex = verification.records.findIndex(
        (entry) => !entry.valid,
    );

    document.querySelectorAll("[data-record-id]").forEach((element) => {
        const recordIdValue = Number(element.dataset.recordId);
        const index = verificationIndex.get(recordIdValue);
        const status = element.querySelector("[data-record-status]");
        const details = element.querySelector("[data-failure-details]");
        const tableStatus = element.querySelector("[data-table-status]");
        element.classList.remove(
            "ledger-record--failed",
            "ledger-record--dependent",
            "ledger-record--verified",
        );
        if (status) {
            status.hidden = false;
            status.textContent = "";
        }
        if (details) {
            details.hidden = true;
            details.replaceChildren();
        }
        if (tableStatus) tableStatus.textContent = "";
        if (index === undefined) return;

        const entry = verification.records[index];
        if (index === firstInvalidIndex) {
            element.classList.add("ledger-record--failed");
            const label = failureLabel(entry);
            if (status) status.textContent = label;
            if (details) renderFailureDetails(details, entry.failures || []);
            if (tableStatus) tableStatus.textContent = label;
        } else if (firstInvalidIndex >= 0 && index > firstInvalidIndex) {
            element.classList.add("ledger-record--dependent");
            if (status) status.textContent = "After the break";
            if (tableStatus) tableStatus.textContent = "After the break";
        } else {
            element.classList.add("ledger-record--verified");
            if (status) status.textContent = "Valid";
            if (tableStatus) tableStatus.textContent = "Valid";
        }
    });
}

function showVerification(result) {
    verification = result;
    statusBanner.className = "ledger-banner";
    statusBanner.hidden = false;
    failureSummary.hidden = true;
    failureSummary.replaceChildren();

    if (result.valid) {
        statusBanner.classList.add("ledger-banner--valid");
        statusBanner.textContent =
            `Valid chain: ${result.total_records_checked} records checked.`;
        applyVerification();
        return;
    }

    statusBanner.classList.add("ledger-banner--failure");
    statusBanner.textContent = result.first_invalid_record_id === null
        ? "Chain verification failed; no record details were returned."
        : `Chain integrity failure detected. First failing record: #${result.first_invalid_record_id}.`;

    const firstInvalidIndex = result.records.findIndex((entry) => !entry.valid);
    if (firstInvalidIndex >= 0) {
        const firstFailure = result.records[firstInvalidIndex];
        renderFailureDetails(failureSummary, firstFailure.failures || []);
        const heading = document.createElement("h2");
        heading.textContent = `Failure details for record #${firstFailure.record_id}`;
        failureSummary.prepend(heading);
        failureSummary.hidden = false;
    }

    if (firstInvalidIndex >= 0 && !recordId) {
        const firstFailurePage = Math.floor(firstInvalidIndex / PAGE_SIZE) + 1;
        if (page !== firstFailurePage) {
            page = firstFailurePage;
            loadRecords().then(showFirstFailure);
            return;
        }
    }
    applyVerification();
    showFirstFailure();
}

function showFirstFailure() {
    if (tableVisible) return;
    blockView.querySelector(".ledger-record--failed")
        ?.scrollIntoView({ block: "center" });
}

searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    recordId = searchInput.value.trim();
    page = 1;
    loadRecords();
});

clearSearchButton.addEventListener("click", () => {
    searchInput.value = "";
    recordId = "";
    page = 1;
    loadRecords();
});

previousButton.addEventListener("click", () => {
    if (page > 1) {
        page -= 1;
        loadRecords();
    }
});

nextButton.addEventListener("click", () => {
    if (page < totalPages) {
        page += 1;
        loadRecords();
    }
});

toggleTableButton.addEventListener("click", () => {
    tableVisible = !tableVisible;
    blockView.hidden = tableVisible;
    tableView.hidden = !tableVisible;
    toggleTableButton.setAttribute("aria-pressed", String(tableVisible));
    toggleTableButton.textContent = tableVisible
        ? "Switch to linked blocks"
        : "Switch to table view";
});

verifyButton.addEventListener("click", async () => {
    verifyButton.disabled = true;
    verifyButton.setAttribute("aria-busy", "true");
    verifyButton.textContent = "Verifying...";
    verifyLoading.hidden = false;
    statusBanner.hidden = true;
    errorRegion.hidden = true;
    try {
        showVerification(await verifyLedgerChain());
    } catch (error) {
        errorRegion.textContent = error.message || "Chain verification failed.";
        errorRegion.hidden = false;
        showToast(errorRegion.textContent, "error");
    } finally {
        verifyLoading.hidden = true;
        verifyButton.removeAttribute("aria-busy");
        verifyButton.disabled = false;
        verifyButton.textContent = "Verify chain";
    }
});

document.addEventListener("click", async (event) => {
    const copyButton = event.target.closest("[data-copy-hash]");
    if (!copyButton) return;

    try {
        await navigator.clipboard.writeText(copyButton.dataset.copyHash);
        showToast("Hash copied.", "success");
    } catch (_error) {
        showToast("Could not copy the hash.", "error");
    }
});

toggleTableButton.setAttribute("aria-pressed", "false");
loadRecords();
