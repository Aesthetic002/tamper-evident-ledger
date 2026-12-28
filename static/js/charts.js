// Small bar charts drawn with plain HTML, so they work without internet.
// Colours are CSS variables, which keeps them right in both themes.

function element(className, text) {
    const node = document.createElement("div");
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

const plain = (value) => Number(value).toLocaleString();

// Rounds the top of an axis up to 1, 2, 2.5 or 5 times a power of ten.
function niceMaximum(value) {
    if (value <= 0) return 1;
    const power = 10 ** Math.floor(Math.log10(value));
    return [1, 2, 2.5, 5, 10].find((step) => step * power >= value) * power;
}

function describe(chart, labels, series, format) {
    chart.dataset.title ??= chart.getAttribute("aria-label") || "Chart";
    const rows = labels.map((label, index) => {
        const values = series
            .filter((item) => item.values[index] !== null)
            .map((item) => `${item.name} ${format(item.values[index])}`);
        return `${label}: ${values.join(", ")}`;
    });
    chart.setAttribute("aria-label", `${chart.dataset.title}. ${rows.join("; ")}`);
}

function legend(series) {
    const list = element("chart-legend");
    series.forEach((item) => {
        const entry = element("chart-key", item.name);
        entry.style.setProperty("--bar", `var(--${item.color})`);
        list.append(entry);
    });
    return list;
}

/**
 * Vertical bars.
 * series: [{ name, color, values }], where color is a CSS variable name.
 * Options: stacked, logarithmic, maximum, format, showValues.
 */
export function columnChart(chart, labels, series, options = {}) {
    const { stacked = false, logarithmic = false, showValues = false } = options;
    const format = options.format || plain;
    const totals = labels.map((_label, index) => {
        const values = series.map((item) => Number(item.values[index]) || 0);
        return stacked
            ? values.reduce((sum, value) => sum + value, 0)
            : Math.max(0, ...values);
    });
    const largest = Math.max(0, ...totals);
    const powers = Math.max(1, Math.ceil(Math.log10(Math.max(largest, 1))));
    const maximum = logarithmic
        ? 10 ** powers
        : options.maximum || niceMaximum(largest);
    const share = (value) => {
        if (!value) return 0;
        // On the log axis the baseline is 1, so 1 still gets a visible sliver.
        return logarithmic
            ? Math.max(1.5, (Math.log10(value) / powers) * 100)
            : Math.min(100, (value / maximum) * 100);
    };
    const ticks = logarithmic
        ? Array.from({ length: powers + 1 }, (_item, power) => 10 ** power)
        : [0, 0.25, 0.5, 0.75, 1].map((part) => part * maximum);

    const plot = element("chart-plot");
    ticks.forEach((tick, index) => {
        const line = element("chart-tick", format(tick));
        line.style.bottom = `${(index / (ticks.length - 1)) * 100}%`;
        plot.append(line);
    });

    const columns = element("chart-columns");
    const names = element("chart-names");
    labels.forEach((label, index) => {
        const group = element(`chart-group${stacked ? " chart-group--stacked" : ""}`);
        series.forEach((item) => {
            const value = item.values[index];
            const bar = element("chart-bar");
            bar.style.height = `${share(Number(value))}%`;
            bar.style.setProperty("--bar", `var(--${item.color})`);
            if (value === null || value === undefined) {
                bar.title = `${label}, ${item.name}: no value`;
            } else {
                bar.title = `${label}, ${item.name}: ${format(value)}`;
                if (showValues) bar.append(element("chart-value", format(value)));
            }
            group.append(bar);
        });
        columns.append(group);
        names.append(element("chart-name", label));
    });
    plot.append(columns);
    describe(chart, labels, series, format);
    chart.replaceChildren(legend(series), plot, names);
}

/** Horizontal bars. rows: [{ label, value, color, title }] */
export function rowChart(chart, rows, options = {}) {
    const maximum = Math.max(1, ...rows.map((row) => row.value));
    const lines = rows.map((row) => {
        const line = element("chart-row");
        const track = element("chart-track");
        const bar = element("chart-row-bar");
        bar.style.width = `${(row.value / maximum) * 100}%`;
        bar.style.minWidth = row.value ? "2px" : "0";
        bar.style.setProperty("--bar", `var(--${row.color})`);
        track.append(bar);
        line.title = row.title || `${row.label}: ${plain(row.value)}`;
        line.append(
            element("chart-row-name", row.label),
            track,
            element("chart-row-value", plain(row.value)),
        );
        return line;
    });
    describe(
        chart,
        rows.map((row) => row.label),
        [{ name: options.name || "", values: rows.map((row) => row.value) }],
        plain,
    );
    chart.replaceChildren(
        ...(lines.length ? lines : [element("chart-empty", "Nothing to show yet.")]),
    );
}
