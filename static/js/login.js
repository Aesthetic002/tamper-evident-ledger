const form = document.querySelector("#login-form");
const inlineError = document.querySelector("#login-error");

function showLoginError(message) {
    inlineError.textContent = message;
    inlineError.hidden = false;
}

function clearLoginErrors() {
    inlineError.textContent = "";
    inlineError.hidden = true;

    form.querySelectorAll("[data-field-error]").forEach((error) => {
        error.textContent = "";
    });
    form.querySelectorAll("[data-login-field]").forEach((field) => {
        field.removeAttribute("aria-invalid");
    });
}

function applyFieldErrors(responseDocument) {
    responseDocument.querySelectorAll("[data-field-error]").forEach((source) => {
        const target = form.querySelector(
            `[data-field-error="${source.dataset.fieldError}"]`,
        );
        const message = source.textContent.trim();
        if (target && message) {
            target.textContent = message;
            form.querySelector(
                `[data-login-field="${source.dataset.fieldError}"]`,
            )?.setAttribute("aria-invalid", "true");
        }
    });
}

if (form && inlineError) {
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        clearLoginErrors();

        const submitControl = form.querySelector('[type="submit"]');
        const oldLabel = submitControl.value ?? submitControl.textContent;
        submitControl.disabled = true;
        if ("value" in submitControl) {
            submitControl.value = "Signing in...";
        } else {
            submitControl.textContent = "Signing in...";
        }

        try {
            const response = await fetch(form.action, {
                method: "POST",
                body: new URLSearchParams(new FormData(form)),
                credentials: "same-origin",
                headers: { Accept: "text/html" },
            });
            const responseUrl = new URL(response.url);
            const loginUrl = new URL(form.action, window.location.origin);

            if (response.redirected && responseUrl.pathname !== loginUrl.pathname) {
                window.location.assign(response.url);
                return;
            }

            const html = await response.text();
            const responseDocument = new DOMParser().parseFromString(html, "text/html");
            applyFieldErrors(responseDocument);

            const message =
                responseDocument.querySelector(".toast > span")?.textContent.trim() ||
                "Unable to sign in. Check your details and try again.";
            showLoginError(message);
        } catch (_error) {
            showLoginError("The server could not be reached. Please try again.");
        } finally {
            submitControl.disabled = false;
            if ("value" in submitControl) {
                submitControl.value = oldLabel;
            } else {
                submitControl.textContent = oldLabel;
            }
        }
    });
}
