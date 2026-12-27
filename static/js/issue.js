import {
    postIssueRecord,
    searchIssuableStudents,
} from "./api.js";

const form = document.querySelector("#issue-form");
const studentSearch = document.querySelector("#student-search");
const studentIdInput = document.querySelector("#student-id");
const studentSuggestions = document.querySelector("#student-suggestions");
const studentSearchLoading = document.querySelector("#student-search-loading");
const studentSelectionStatus = document.querySelector(
    "#student-selection-status",
);
const correctionToggle = document.querySelector("#correct-existing");
const correctionField = document.querySelector("#correction-field");
const originalRecordId = document.querySelector("#original-record-id");
const issueError = document.querySelector("#issue-error");
const successCard = document.querySelector("#issue-success");
const submitButton = document.querySelector("#issue-submit");

let searchTimer;
let searchRequest = 0;

function hideSuggestions() {
    studentSuggestions.replaceChildren();
    studentSuggestions.hidden = true;
    studentSearch.setAttribute("aria-expanded", "false");
}

function selectStudent(student) {
    studentIdInput.value = String(student.student_id);
    studentSearch.value = student.roll_no;
    studentSelectionStatus.textContent =
        `Selected ${student.roll_no} — ${student.name}`;
    studentSearch.setAttribute("aria-invalid", "false");
    hideSuggestions();
}

function showStudents(students, requestId, searchTerm) {
    if (
        requestId !== searchRequest ||
        studentSearch.value.trim() !== searchTerm
    ) {
        return;
    }

    studentSuggestions.replaceChildren();
    if (students.length === 0) {
        const empty = document.createElement("li");
        empty.className = "student-suggestion-empty";
        empty.textContent = "No students found for that roll number.";
        studentSuggestions.append(empty);
    } else {
        students.forEach((student) => {
            const option = document.createElement("li");
            option.role = "option";
            const button = document.createElement("button");
            button.className = "student-suggestion";
            button.type = "button";
            button.textContent = `${student.roll_no} — ${student.name}`;
            button.addEventListener("click", () => selectStudent(student));
            option.append(button);
            studentSuggestions.append(option);
        });
    }
    studentSuggestions.hidden = false;
    studentSearch.setAttribute("aria-expanded", "true");
}

function clearIssueError() {
    issueError.textContent = "";
    issueError.hidden = true;
}

function shortenHash(hash) {
    return hash.length > 14
        ? `${hash.slice(0, 8)}…${hash.slice(-6)}`
        : hash;
}

studentSearch.addEventListener("input", () => {
    studentIdInput.value = "";
    studentSelectionStatus.textContent = "";
    studentSearch.removeAttribute("aria-invalid");
    clearTimeout(searchTimer);
    hideSuggestions();
    studentSearchLoading.hidden = true;
    studentSearch.removeAttribute("aria-busy");
    const requestId = ++searchRequest;
    const searchTerm = studentSearch.value.trim();

    if (searchTerm.length < 2) {
        hideSuggestions();
        studentSelectionStatus.textContent =
            "Enter at least 2 characters, then select a student.";
        return;
    }

    searchTimer = window.setTimeout(async () => {
        if (requestId !== searchRequest) return;
        studentSearchLoading.hidden = false;
        studentSearch.setAttribute("aria-busy", "true");
        try {
            const result = await searchIssuableStudents(searchTerm);
            showStudents(result.students, requestId, searchTerm);
        } catch (_error) {
            if (requestId === searchRequest) {
                studentSuggestions.replaceChildren();
                const errorItem = document.createElement("li");
                errorItem.className = "student-suggestion-empty";
                errorItem.textContent = "Student search is unavailable.";
                studentSuggestions.append(errorItem);
                studentSuggestions.hidden = false;
                studentSearch.setAttribute("aria-expanded", "true");
            }
        } finally {
            if (requestId === searchRequest) {
                studentSearchLoading.hidden = true;
                studentSearch.removeAttribute("aria-busy");
            }
        }
    }, 250);
});

studentSearch.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideSuggestions();
    if (event.key === "ArrowDown" && !studentSuggestions.hidden) {
        event.preventDefault();
        studentSuggestions.querySelector("button")?.focus();
    }
});

correctionToggle.addEventListener("change", () => {
    correctionField.hidden = !correctionToggle.checked;
    originalRecordId.disabled = !correctionToggle.checked;
    originalRecordId.required = correctionToggle.checked;
    if (!correctionToggle.checked) originalRecordId.value = "";
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearIssueError();
    successCard.hidden = true;

    if (!studentIdInput.value) {
        issueError.textContent = "Search for and select a student by roll number.";
        issueError.hidden = false;
        studentSearch.setAttribute("aria-invalid", "true");
        studentSearch.focus();
        return;
    }
    if (!form.reportValidity()) return;

    const originalLabel = submitButton.textContent;
    submitButton.disabled = true;
    submitButton.textContent = "Issuing...";
    try {
        const result = await postIssueRecord(
            new URLSearchParams(new FormData(form)),
        );
        if (
            !result.certificate_no ||
            !result.record_id ||
            !result.curr_hash
        ) {
            throw new Error("The server returned an incomplete issue result.");
        }

        document.querySelector("#issued-certificate-number").textContent =
            result.certificate_no;
        document.querySelector("#issued-record-id").textContent =
            String(result.record_id);
        const hash = document.querySelector("#issued-current-hash");
        hash.textContent = shortenHash(result.curr_hash);
        hash.title = result.curr_hash;

        successCard.hidden = false;
        successCard.focus();
        form.reset();
        studentIdInput.value = "";
        studentSelectionStatus.textContent =
            "Enter at least 2 characters, then select a student.";
        correctionField.hidden = true;
        originalRecordId.disabled = true;
        originalRecordId.required = false;
        hideSuggestions();
    } catch (error) {
        issueError.textContent =
            error.message || "The record could not be issued.";
        issueError.hidden = false;
    } finally {
        submitButton.disabled = false;
        submitButton.textContent = originalLabel;
    }
});

document.addEventListener("click", (event) => {
    if (
        !studentSearch.contains(event.target) &&
        !studentSuggestions.contains(event.target)
    ) {
        hideSuggestions();
    }
});
