document.querySelectorAll("[data-format-number]").forEach((count) => {
    const value = Number(count.dataset.formatNumber);
    if (Number.isSafeInteger(value) && value >= 0) {
        count.textContent = new Intl.NumberFormat().format(value);
    }
});
