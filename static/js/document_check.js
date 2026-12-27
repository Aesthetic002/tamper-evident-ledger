import { checkCertificateDocument, getOCRHistory } from "./api.js";

const form = document.querySelector("#document-check-form");
const fileInput = document.querySelector("#certificate-file");
const dropzone = document.querySelector("#document-dropzone");
const selectedFileName = document.querySelector("#selected-file-name");
const submitButton = document.querySelector("#submit-document-check");
const errorRegion = document.querySelector("#document-check-error");
const loading = document.querySelector("#document-check-loading");
const emptyState = document.querySelector("#document-check-empty");
const resultRegion = document.querySelector("#document-check-result");
const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
const maxBytes = 5 * 1024 * 1024;
const allowedExtensions = new Set(["pdf", "png", "jpg", "jpeg"]);
const fieldLabels = {
    certificate_no: "Certificate number",
    student_id: "Student ID",
    name: "Student name",
    roll_no: "Roll number",
    subject: "Record type / subject",
    marks: "Marks",
    issue_date: "Issue date",
};

function addHistoryCell(row, value) {
    const cell = document.createElement("td");
    cell.textContent = value === null || value === undefined || value === ""
        ? "Not available"
        : String(value);
    row.append(cell);
}

async function loadHistory() {
    const historyLoading = document.querySelector("#document-history-loading");
    const historyError = document.querySelector("#document-history-error");
    const historyBody = document.querySelector("#document-history-body");
    const historyEmpty = document.querySelector("#document-history-empty");
    historyLoading.hidden = false;
    historyError.hidden = true;
    try {
        const result = await getOCRHistory();
        const rows = result.items.map((item) => {
            const row = document.createElement("tr");
            addHistoryCell(row, new Date(item.verified_at).toLocaleString());
            addHistoryCell(row, item.certificate_no);
            addHistoryCell(row, item.status);
            addHistoryCell(row, item.scan_quality);
            addHistoryCell(
                row,
                item.mismatched_fields.length
                    ? item.mismatched_fields.join(", ")
                    : "None",
            );
            return row;
        });
        historyBody.replaceChildren(...rows);
        historyEmpty.hidden = result.items.length > 0;
    } catch (error) {
        historyBody.replaceChildren();
        historyEmpty.hidden = true;
        historyError.textContent =
            error.message || "Document history could not be loaded.";
        historyError.hidden = false;
    } finally {
        historyLoading.hidden = true;
    }
}

function setSelectedFile(file) {
    if (!file) return;
    fileInput.files = createFileList(file);
    selectedFileName.textContent = file.name;
    errorRegion.hidden = true;
}

function createFileList(file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    return transfer.files;
}

function validateFile(file) {
    const extension = file.name.split(".").pop().toLowerCase();
    if (!allowedExtensions.has(extension)) {
        return "Choose a PDF, PNG, JPG, or JPEG file.";
    }
    if (file.size === 0) return "The selected file is empty.";
    if (file.size > maxBytes) return "Files must be 5 MB or smaller.";
    return "";
}

function displayFieldValue(value) {
    return value === null || value === undefined || value === ""
        ? "Not extracted"
        : String(value);
}

function renderExtractedFields(extracted) {
    const target = document.querySelector("#document-extracted-body");
    target.replaceChildren();
    for (const [field, label] of Object.entries(fieldLabels)) {
        const row = document.createElement("tr");
        const labelCell = document.createElement("th");
        labelCell.scope = "row";
        labelCell.textContent = label;
        const valueCell = document.createElement("td");
        valueCell.textContent = displayFieldValue(extracted?.[field]);
        row.append(labelCell, valueCell);
        target.append(row);
    }
}

function renderLedgerComparison(comparisons) {
    const target = document.querySelector("#document-ledger-body");
    target.replaceChildren();
    const byField = new Map(
        (comparisons || []).map((comparison) => [comparison.field, comparison]),
    );
    for (const [field, label] of Object.entries(fieldLabels)) {
        const row = document.createElement("tr");
        const comparison = byField.get(field);
        const fieldCell = document.createElement("th");
        fieldCell.scope = "row";
        fieldCell.textContent = label;
        const valueCell = document.createElement("td");
        valueCell.textContent = displayFieldValue(comparison?.ledger);
        const resultCell = document.createElement("td");
        if (comparison?.match === true) {
            resultCell.textContent = "✓ Match";
        } else if (comparison?.match === false) {
            resultCell.textContent = "✕ Mismatch";
        } else {
            resultCell.textContent = "Not compared";
        }
        row.append(fieldCell, valueCell, resultCell);
        target.append(row);
    }
}

function renderResult(result) {
    const status = document.querySelector("#document-result-status");
    status.textContent = result.status;
    status.className = "status-pill";
    if (result.status === "VERIFIED") {
        status.classList.add("status-pill--valid");
    } else if (result.status === "MISMATCH" || result.status === "INTEGRITY FAILURE") {
        status.classList.add("status-pill--failure");
    } else if (result.status === "NOT FOUND") {
        status.classList.add("status-pill--not-found");
    } else {
        status.classList.add("status-pill--warning");
    }
    document.querySelector("#document-result-message").textContent =
        result.message || "The document check completed.";
    document.querySelector("#document-result-confidence").textContent =
        `${Number(result.confidence || 0).toFixed(1)}%`;
    const integrity = result.integrity;
    document.querySelector("#document-integrity-status").textContent =
        integrity === null
            ? "Not checked"
            : integrity.valid ? "PASS" : "FAIL";
    renderExtractedFields(result.extracted);
    renderLedgerComparison(result.comparisons);
    resultRegion.hidden = false;
    emptyState.hidden = true;
}

fileInput.addEventListener("change", () => {
    const file = fileInput.files[0];
    if (!file) return;
    const error = validateFile(file);
    if (error) {
        fileInput.value = "";
        selectedFileName.textContent = "No file selected";
        errorRegion.textContent = error;
        errorRegion.hidden = false;
        return;
    }
    selectedFileName.textContent = file.name;
    errorRegion.hidden = true;
});

for (const eventName of ["dragenter", "dragover"]) {
    dropzone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropzone.classList.add("upload-dropzone--active");
    });
}
for (const eventName of ["dragleave", "drop"]) {
    dropzone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropzone.classList.remove("upload-dropzone--active");
    });
}
dropzone.addEventListener("drop", (event) => {
    const file = event.dataTransfer?.files?.[0];
    if (!file) return;
    const error = validateFile(file);
    if (error) {
        errorRegion.textContent = error;
        errorRegion.hidden = false;
        return;
    }
    setSelectedFile(file);
});
dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fileInput.click();
    }
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = fileInput.files[0];
    if (!file) {
        errorRegion.textContent = "Choose a certificate document first.";
        errorRegion.hidden = false;
        return;
    }
    const validationError = validateFile(file);
    if (validationError) {
        errorRegion.textContent = validationError;
        errorRegion.hidden = false;
        return;
    }
    if (!csrfToken) {
        errorRegion.textContent = "The security token is unavailable. Reload the page.";
        errorRegion.hidden = false;
        return;
    }

    submitButton.disabled = true;
    errorRegion.hidden = true;
    resultRegion.hidden = true;
    emptyState.hidden = true;
    loading.hidden = false;
    try {
        const result = await checkCertificateDocument(file, csrfToken);
        renderResult(result);
    } catch (error) {
        errorRegion.textContent =
            error.message || "Document verification could not be completed.";
        errorRegion.hidden = false;
        emptyState.hidden = true;
    } finally {
        loading.hidden = true;
        submitButton.disabled = false;
    }
});

loadHistory();
