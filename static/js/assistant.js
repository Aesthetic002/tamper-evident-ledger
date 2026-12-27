import { postAuditAssistant } from "./api.js";

const form = document.querySelector("#assistant-form");
const questionInput = document.querySelector("#assistant-question");
const questionCount = document.querySelector("#question-count");
const submitButton = document.querySelector("#assistant-submit");
const history = document.querySelector("#assistant-history");
const errorRegion = document.querySelector("#assistant-error");
const loading = document.querySelector("#assistant-loading");

function createTextElement(tagName, className, value) {
    const element = document.createElement(tagName);
    if (className) element.className = className;
    element.textContent = value;
    return element;
}

function appendSqlBlock(parent, sql) {
    const details = document.createElement("details");
    details.className = "assistant-sql";
    const summary = document.createElement("summary");
    summary.textContent = "Generated SQL";
    const code = document.createElement("pre");
    code.append(createTextElement("code", "", sql || "No SQL was generated."));
    details.append(summary, code);
    parent.append(details);
}

function appendResultsTable(parent, result) {
    const section = document.createElement("section");
    section.className = "assistant-results";
    section.setAttribute("aria-label", "Query results");

    const heading = document.createElement("h3");
    heading.textContent = `${result.row_count} result${result.row_count === 1 ? "" : "s"}`;
    section.append(heading);

    if (result.rows.length === 0) {
        section.append(
            createTextElement(
                "p",
                "assistant-empty-results",
                "No rows matched this question.",
            ),
        );
    }

    if (result.truncated) {
        section.append(
            createTextElement(
                "p",
                "assistant-truncated",
                "Showing the first 200 rows; additional matching rows were omitted.",
            ),
        );
    }

    if (result.columns.length === 0) {
        section.append(createTextElement("p", "muted", "No result columns returned."));
        parent.append(section);
        return;
    }

    const tableWrap = document.createElement("div");
    tableWrap.className = "table-wrap";
    const table = document.createElement("table");
    table.className = "data-table";
    const thead = document.createElement("thead");
    const headerRow = document.createElement("tr");
    result.columns.forEach((column) => {
        const header = document.createElement("th");
        header.scope = "col";
        header.textContent = String(column);
        headerRow.append(header);
    });
    thead.append(headerRow);

    const tbody = document.createElement("tbody");
    result.rows.forEach((rowData) => {
        const row = document.createElement("tr");
        result.columns.forEach((_column, index) => {
            const cell = document.createElement("td");
            const value = rowData[index];
            cell.textContent = value === null || value === undefined
                ? "—"
                : String(value);
            row.append(cell);
        });
        tbody.append(row);
    });
    table.append(thead, tbody);
    tableWrap.append(table);
    section.append(tableWrap);
    parent.append(section);
}

function appendSuccess(question, result) {
    document.querySelector(".assistant-welcome")?.remove();
    const card = document.createElement("article");
    card.className = "assistant-entry card";
    card.append(
        createTextElement("h2", "assistant-question", question),
        createTextElement("p", "assistant-answer", result.answer),
    );
    appendResultsTable(card, result);

    if (result.views_used.length > 0) {
        const views = document.createElement("p");
        views.className = "assistant-views";
        views.append(createTextElement("strong", "", "Views used: "));
        views.append(document.createTextNode(result.views_used.join(", ")));
        card.append(views);
    }
    appendSqlBlock(card, result.sql);
    history.append(card);
    card.scrollIntoView({ behavior: "smooth", block: "start" });
}

function appendRefusal(question, message, sql) {
    document.querySelector(".assistant-welcome")?.remove();
    const card = document.createElement("article");
    card.className = "assistant-entry assistant-entry--error card";
    card.setAttribute("role", "alert");
    card.append(
        createTextElement("h2", "assistant-question", question),
        createTextElement("p", "assistant-refusal", message),
    );
    appendSqlBlock(card, sql);
    history.append(card);
    card.scrollIntoView({ behavior: "smooth", block: "start" });
}

questionInput.addEventListener("input", () => {
    questionCount.textContent = `${questionInput.value.length} / 300`;
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = questionInput.value.trim();
    if (!question || question.length > 300) {
        errorRegion.textContent =
            "Please enter a question between 1 and 300 characters.";
        errorRegion.hidden = false;
        return;
    }

    errorRegion.hidden = true;
    loading.hidden = false;
    form.setAttribute("aria-busy", "true");
    submitButton.disabled = true;
    submitButton.textContent = "Working...";
    try {
        const result = await postAuditAssistant(question);
        appendSuccess(question, result);
        form.reset();
        questionCount.textContent = "0 / 300";
        questionInput.focus();
    } catch (error) {
        appendRefusal(
            question,
            error.payload?.error || error.message ||
                "The assistant could not answer this question.",
            error.payload?.sql,
        );
    } finally {
        loading.hidden = true;
        form.removeAttribute("aria-busy");
        submitButton.disabled = false;
        submitButton.textContent = "Ask assistant";
    }
});
