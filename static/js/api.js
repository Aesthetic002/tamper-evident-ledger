const LOGIN_URL =
    document.querySelector('meta[name="login-url"]')?.content || "/auth/login";

function showToast(message, type = "error") {
    const region = document.getElementById("toast-region");
    if (!region) return;

    const toast = document.createElement("div");
    toast.className = `toast toast--${type}`;
    toast.setAttribute("role", type === "error" ? "alert" : "status");

    const text = document.createElement("span");
    text.textContent = message;

    const close = document.createElement("button");
    close.className = "toast-close";
    close.type = "button";
    close.setAttribute("aria-label", "Dismiss message");
    close.textContent = "×";
    close.addEventListener("click", () => toast.remove());

    toast.append(text, close);
    region.append(toast);
    window.setTimeout(() => toast.remove(), 6000);
}

function responseMessage(payload, response) {
    if (payload && typeof payload === "object") {
        return payload.message || payload.error || payload.description ||
            `Request failed (${response.status}).`;
    }
    return `Request failed (${response.status}).`;
}

async function parseResponse(response, responseType) {
    if (response.status === 204) return null;
    if (responseType === "blob") return response.blob();

    const contentType = response.headers.get("content-type") || "";
    if (/\bjson\b/i.test(contentType)) {
        return response.json();
    }
    return response.text();
}

export async function apiRequest(url, options = {}) {
    const {
        responseType,
        credentials = "include",
        ...fetchOptions
    } = options;
    const headers = new Headers(fetchOptions.headers || {});
    if (!headers.has("Accept")) {
        headers.set("Accept", "application/json, text/html;q=0.9, */*;q=0.8");
    }

    let response;
    try {
        response = await fetch(url, {
            ...fetchOptions,
            credentials,
            headers,
        });
    } catch (error) {
        showToast("The server could not be reached.", "error");
        throw error;
    }

    const loginPath = new URL(LOGIN_URL, window.location.origin).pathname;
    const requestPath = new URL(url, window.location.origin).pathname;
    const responsePath = response.redirected
        ? new URL(response.url, window.location.origin).pathname
        : "";
    if (
        response.status === 401 ||
        (response.redirected && responsePath === loginPath &&
            requestPath !== loginPath && requestPath !== "/auth/logout")
    ) {
        showToast("Your session has expired. Please sign in again.", "warning");
        window.location.assign(LOGIN_URL);
        throw new Error("Authentication is required.");
    }

    let payload;
    try {
        payload = await parseResponse(response, responseType);
    } catch (error) {
        showToast("The server returned an unreadable response.", "error");
        throw error;
    }

    if (!response.ok) {
        const message = responseMessage(payload, response);
        showToast(message, "error");
        const error = new Error(message);
        error.status = response.status;
        error.payload = payload;
        throw error;
    }

    return payload;
}

function formBody(fields) {
    return new URLSearchParams(fields);
}

export const getHome = () => apiRequest("/");
export const getHealth = () => apiRequest("/health");
export const getLoginPage = () => apiRequest("/auth/login");

export const postLogin = ({ email, password, csrf_token }) =>
    apiRequest("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formBody({ email, password, csrf_token }),
    });

export const postLogout = (csrfToken) =>
    apiRequest("/auth/logout", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formBody({ csrf_token: csrfToken }),
    });

export const getAdministratorDashboard = () =>
    apiRequest("/admin/dashboard");

export const getFacultyDashboard = () =>
    apiRequest("/faculty/dashboard");

export const getVerifierDashboard = () =>
    apiRequest("/verifier/dashboard");

export function getIntegrityDashboard(recordId) {
    const query = recordId === undefined || recordId === null
        ? ""
        : `?record_id=${encodeURIComponent(recordId)}`;
    return apiRequest(`/integrity/${query}`);
}

export function getRecordIntegrity(recordId) {
    return apiRequest(`/integrity/records/${encodeURIComponent(recordId)}`);
}

export function getLedgerRecords({ page = 1, recordId } = {}) {
    const query = new URLSearchParams({ page: String(page) });
    if (recordId !== undefined && recordId !== null && recordId !== "") {
        query.set("record_id", String(recordId));
    }
    return apiRequest(`/api/ledger/records?${query}`);
}

export const verifyLedgerChain = () =>
    apiRequest("/integrity/api/verify");

export function searchIssuableStudents(query) {
    const params = new URLSearchParams({ q: query });
    return apiRequest(`/api/issue/students?${params}`);
}

export function postIssueRecord(fields) {
    return apiRequest("/api/issue", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formBody(fields),
    });
}

export function verifyCertificate(certificateNo) {
    const query = new URLSearchParams({ certificate_no: certificateNo });
    return apiRequest(`/api/verify-certificate?${query}`);
}

export function getAlerts(filters = {}) {
    const query = new URLSearchParams();
    for (const key of ["risk_level", "from", "to"]) {
        if (filters[key]) query.set(key, filters[key]);
    }
    const queryString = query.toString();
    return apiRequest(`/api/alerts${queryString ? `?${queryString}` : ""}`);
}

export function updateAlert(alertId, action, csrfToken) {
    if (!["review", "dismiss"].includes(action)) {
        throw new Error("Unsupported alert action.");
    }
    return apiRequest(`/api/alerts/${encodeURIComponent(alertId)}/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formBody({ csrf_token: csrfToken }),
    });
}

export const getAIResults = () => apiRequest("/api/ai/results");

export const getAIAnomalies = () => apiRequest("/api/ai/anomalies");
export const getOCRHistory = () => apiRequest("/api/document-check/history");
export const getOCRStats = () => apiRequest("/api/document-check/stats");

export function detectAIAnomalies(csrfToken) {
    return apiRequest("/api/ai/anomalies/detect", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formBody({ csrf_token: csrfToken }),
    });
}

export function retrainAIModel(csrfToken) {
    return apiRequest("/api/ai/model/retrain", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formBody({ csrf_token: csrfToken }),
    });
}

export function checkCertificateDocument(file, csrfToken) {
    const body = new FormData();
    body.append("document", file);
    body.append("csrf_token", csrfToken);
    return apiRequest("/api/document-check", {
        method: "POST",
        body,
    });
}

export const postAuditAssistant = (question) =>
    apiRequest("/api/audit-assistant", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
    });

export function getAuditLogs(filters = {}) {
    const query = new URLSearchParams({
        page: String(filters.page || 1),
        page_size: "50",
    });
    for (const key of ["action", "outcome", "from", "to"]) {
        if (filters[key]) query.set(key, filters[key]);
    }
    return apiRequest(`/api/audit-log?${query}`);
}

export function getVerificationLogs(filters = {}) {
    const query = new URLSearchParams({
        page: String(filters.page || 1),
        page_size: "50",
    });
    for (const key of ["result", "from", "to"]) {
        if (filters[key]) query.set(key, filters[key]);
    }
    return apiRequest(`/api/verification-log?${query}`);
}

export function getStaticAsset(filename) {
    const encodedPath = String(filename)
        .split("/")
        .map((segment) => encodeURIComponent(segment))
        .join("/");
    return apiRequest(`/static/${encodedPath}`, { responseType: "blob" });
}

function shortenHash(hash) {
    return hash.length > 14
        ? `${hash.slice(0, 8)}…${hash.slice(-6)}`
        : hash;
}

function initializeHashDisplays() {
    document.querySelectorAll(".hash-display").forEach((display) => {
        const value = display.querySelector("[data-hash-value]");
        const copyButton = display.querySelector("[data-copy-hash]");
        if (!value || !copyButton) return;

        const fullHash = value.dataset.fullHash || value.textContent.trim();
        value.dataset.fullHash = fullHash;
        value.textContent = shortenHash(fullHash);
        value.title = fullHash;

        copyButton.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(fullHash);
                showToast("Hash copied.", "success");
            } catch (error) {
                showToast("Could not copy the hash.", "error");
            }
        });
    });
}

function initializeThemeToggle() {
    const toggle = document.getElementById("theme-toggle");
    const presentationToggle = document.getElementById("presentation-toggle");
    const root = document.documentElement;
    let savedTheme = window.localStorage.getItem("ledger-theme");
    if (savedTheme !== "light") savedTheme = "dark";
    root.dataset.theme = savedTheme;

    const updateToggle = () => {
        const isDark = root.dataset.theme === "dark";
        if (toggle) {
            toggle.textContent = isDark ? "Light mode" : "Dark mode";
            toggle.disabled = window.presentationMode === true;
        }
    };

    const setPresentationMode = (enabled, persist = true) => {
        window.presentationMode = enabled;
        root.dataset.presentationMode = String(enabled);
        root.dataset.theme = enabled ? "dark" : savedTheme;

        if (presentationToggle) {
            presentationToggle.setAttribute("aria-pressed", String(enabled));
            presentationToggle.textContent = enabled
                ? "Exit presentation mode"
                : "Presentation mode";
        }
        updateToggle();

        if (persist) {
            try {
                if (enabled) {
                    window.sessionStorage.setItem(
                        "ledger-presentation-mode",
                        "on",
                    );
                } else {
                    window.sessionStorage.removeItem(
                        "ledger-presentation-mode",
                    );
                }
            } catch (error) {
                console.warn("Presentation mode could not be remembered.", error);
            }
        }
    };

    let presentationMode = false;
    try {
        presentationMode = window.sessionStorage.getItem(
            "ledger-presentation-mode",
        ) === "on";
    } catch (error) {
        console.warn("Presentation mode state could not be read.", error);
    }

    setPresentationMode(presentationMode, false);

    if (toggle) {
        toggle.addEventListener("click", () => {
            if (window.presentationMode) return;
            savedTheme = root.dataset.theme === "dark" ? "light" : "dark";
            root.dataset.theme = savedTheme;
            window.localStorage.setItem("ledger-theme", savedTheme);
            updateToggle();
        });
    }

    if (presentationToggle) {
        presentationToggle.addEventListener("click", () => {
            setPresentationMode(!window.presentationMode);
        });
    }
}

function initializeMenu() {
    const toggle = document.getElementById("menu-toggle");
    const nav = document.getElementById("sidebar-nav");
    if (!toggle || !nav) return;
    toggle.addEventListener("click", () => {
        const open = nav.dataset.open !== "true";
        nav.dataset.open = String(open);
        toggle.setAttribute("aria-expanded", String(open));
    });
}

function initializeShortcuts() {
    const sceneForKey = {
        "1": "ledger",
        "2": "verify",
        "4": "alerts",
        "5": "ai-results",
        "6": "assistant",
    };
    window.addEventListener("keydown", (event) => {
        if (
            event.altKey || event.ctrlKey || event.metaKey ||
            event.target.isContentEditable ||
            ["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName)
        ) {
            return;
        }

        const scene = sceneForKey[event.key];
        if (!scene) return;
        const link = document.querySelector(
            `.sidebar-nav [data-scene="${scene}"]`,
        );
        if (!link) return;
        event.preventDefault();
        window.location.assign(link.href);
    });
}

document.addEventListener("click", (event) => {
    const closeButton = event.target.closest("[data-dismiss-toast]");
    if (closeButton) closeButton.closest("[data-toast]")?.remove();
});

document.addEventListener("DOMContentLoaded", () => {
    initializeHashDisplays();
    initializeThemeToggle();
    initializeMenu();
    initializeShortcuts();
});

// "BULK_ISSUANCE" -> "Bulk issuance"
export function readableLabel(code) {
    const words = String(code ?? "").replace(/_/g, " ").toLowerCase();
    return words.charAt(0).toUpperCase() + words.slice(1);
}

export { showToast };
