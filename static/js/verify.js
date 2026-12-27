import { verifyCertificate } from "./api.js";

const form = document.querySelector("#certificate-verify-form");
const certificateNumber = document.querySelector("#certificate-number");
const submitButton = document.querySelector("#verify-submit");
const resultCard = document.querySelector("#certificate-result");
const emptyState = document.querySelector("#certificate-empty");
const loading = document.querySelector("#verify-loading");
const statusPill = document.querySelector("#certificate-status");
const message = document.querySelector("#certificate-message");
const fields = document.querySelector("#certificate-fields");
const supersededNotice = document.querySelector("#superseded-notice");

function resetResult() {
    resultCard.hidden = true;
    statusPill.className = "status-pill";
    statusPill.textContent = "";
    statusPill.hidden = false;
    message.textContent = "";
    message.hidden = true;
    fields.hidden = true;
    supersededNotice.hidden = true;
}

certificateNumber.addEventListener("input", () => {
    certificateNumber.setCustomValidity("");
    resetResult();
    emptyState.hidden = false;
});

function setStatus(status) {
    statusPill.className = "status-pill";
    statusPill.textContent = status.replace(/_/g, " ");

    if (status === "VALID") {
        statusPill.classList.add("status-pill--valid");
    } else if (status === "INTEGRITY_FAILURE") {
        statusPill.classList.add("status-pill--integrity-failure");
    } else {
        statusPill.classList.add("status-pill--not-found");
    }
}

function showResult(result) {
    resetResult();
    resultCard.hidden = false;
    setStatus(result.status);

    if (result.status !== "VALID") {
        message.textContent = result.status === "INTEGRITY_FAILURE"
            ? "We could not verify this certificate."
            : "No certificate was found with that number.";
        message.hidden = false;
        return;
    }

    document.querySelector("#certificate-name").textContent = result.name;
    document.querySelector("#certificate-branch").textContent = result.branch;
    document.querySelector("#certificate-type").textContent = result.type;
    document.querySelector("#certificate-marks").textContent =
        String(result.marks);
    const issueDate = document.querySelector("#certificate-issue-date");
    issueDate.dateTime = result.issue_date;
    issueDate.textContent = result.issue_date;
    fields.hidden = false;
    supersededNotice.hidden = !result.superseded;
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    certificateNumber.setCustomValidity(
        certificateNumber.value.trim() ? "" : "Enter a certificate number.",
    );
    if (!form.reportValidity()) return;

    resetResult();
    emptyState.hidden = true;
    loading.hidden = false;
    submitButton.disabled = true;
    form.setAttribute("aria-busy", "true");
    submitButton.textContent = "Verifying...";
    try {
        const result = await verifyCertificate(certificateNumber.value.trim());
        if (
            !["VALID", "INTEGRITY_FAILURE", "NOT_FOUND"].includes(result.status)
        ) {
            throw new Error("Verification could not be completed.");
        }
        showResult(result);
    } catch (_error) {
        resultCard.hidden = false;
        statusPill.hidden = true;
        message.textContent =
            "Verification could not be completed. Please try again.";
        message.hidden = false;
    } finally {
        loading.hidden = true;
        form.removeAttribute("aria-busy");
        submitButton.disabled = false;
        submitButton.textContent = "Verify";
    }
});
