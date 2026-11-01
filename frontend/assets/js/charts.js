import { esc, money, monthLabel } from "./format.js";

/* -------------------------------------------------------------------------- */
/* Cash-flow / forecast chart                                                 */
/* -------------------------------------------------------------------------- */
export function cashflowChart(points, currency = "USD") {
  const rows = Array.isArray(points) ? points : [];
  if (!rows.length) {
    return `<div class="empty small">No financial activity to chart yet.</div>`;
  }

  const width = 780;
  const height = 250;
  const pad = { left: 56, right: 16, top: 18, bottom: 36 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const n = rows.length;
  const step = plotW / n;
  const barW = Math.min(step * 0.30, 22);

  const maxValue = Math.max(
    1,
    ...rows.map((row) => Math.max(
      Number(row.actual || 0) + Number(row.committed || 0),
      Number(row.forecast || 0)
    ))
  );
  const niceMax = niceCeil(maxValue * 1.12);

  const y = (value) => pad.top + plotH - (Number(value || 0) / niceMax) * plotH;
  const xCenter = (index) => pad.left + step * index + step / 2;

  const gridTicks = 4;
  let grid = "";
  for (let i = 0; i <= gridTicks; i += 1) {
    const value = (niceMax / gridTicks) * i;
    const gy = y(value);
    grid += `<line x1="${pad.left}" y1="${gy.toFixed(1)}" x2="${width - pad.right}" y2="${gy.toFixed(1)}" stroke="#e8eef3" stroke-width="1"/>`;
    grid += `<text x="${pad.left - 9}" y="${(gy + 3.5).toFixed(1)}" text-anchor="end" font-size="9" fill="#8496a6">${money(value, currency, true)}</text>`;
  }

  let bars = "";
  let labels = "";
  rows.forEach((row, index) => {
    const actual = Number(row.actual || 0);
    const committed = Number(row.committed || 0);
    const cx = xCenter(index);
    const actualHeight = (actual / niceMax) * plotH;
    const committedHeight = (committed / niceMax) * plotH;
    if (actual > 0) {
      bars += `<rect x="${(cx - barW - 1).toFixed(1)}" y="${(pad.top + plotH - actualHeight).toFixed(1)}" width="${barW}" height="${actualHeight.toFixed(1)}" rx="2" fill="#0e8b84"><title>${esc(monthLabel(row.month))} actual ${esc(money(actual, currency))}</title></rect>`;
    }
    if (committed > 0) {
      bars += `<rect x="${(cx + 1).toFixed(1)}" y="${(pad.top + plotH - committedHeight).toFixed(1)}" width="${barW}" height="${committedHeight.toFixed(1)}" rx="2" fill="#2c6bed"><title>${esc(monthLabel(row.month))} committed ${esc(money(committed, currency))}</title></rect>`;
    }
    if (n <= 10 || index % 2 === 0) {
      labels += `<text x="${cx.toFixed(1)}" y="${height - 12}" text-anchor="middle" font-size="9" fill="#8496a6">${esc(monthLabel(row.month))}</text>`;
    }
  });

  const forecastPoints = rows
    .map((row, index) => `${xCenter(index).toFixed(1)},${y(row.forecast).toFixed(1)}`)
    .join(" ");
  const baseY = (pad.top + plotH).toFixed(1);
  const area = `${pad.left},${baseY} ${forecastPoints} ${(width - pad.right)},${baseY}`;

  return `<div class="chart-box"><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Cash flow chart">
    <defs>
      <linearGradient id="forecastFill" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#f5a524" stop-opacity="0.22"/>
        <stop offset="100%" stop-color="#f5a524" stop-opacity="0"/>
      </linearGradient>
    </defs>
    ${grid}
    <polygon points="${area}" fill="url(#forecastFill)"/>
    ${bars}
    <polyline points="${forecastPoints}" fill="none" stroke="#d98b0a" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
    ${rows.map((row, index) => `<circle cx="${xCenter(index).toFixed(1)}" cy="${y(row.forecast).toFixed(1)}" r="2.6" fill="#fff" stroke="#d98b0a" stroke-width="1.8"><title>${esc(monthLabel(row.month))} forecast ${esc(money(row.forecast, currency))}</title></circle>`).join("")}
    ${labels}
  </svg></div>`;
}

function niceCeil(value) {
  const magnitude = Math.pow(10, Math.floor(Math.log10(Math.max(value, 1))));
  const normalised = value / magnitude;
  let nice;
  if (normalised <= 1) nice = 1;
  else if (normalised <= 2) nice = 2;
  else if (normalised <= 2.5) nice = 2.5;
  else if (normalised <= 5) nice = 5;
  else nice = 10;
  return nice * magnitude;
}

/* -------------------------------------------------------------------------- */
/* Donut                                                                      */
/* -------------------------------------------------------------------------- */
export function donutChart(segments, size = 148, thickness = 18) {
  const rows = (segments || []).filter((segment) => Number(segment.value) > 0);
  const total = rows.reduce((sum, segment) => sum + Number(segment.value), 0);
  const radius = (size - thickness) / 2;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;

  const circles = rows
    .map((segment) => {
      const fraction = total ? Number(segment.value) / total : 0;
      const length = fraction * circumference;
      const circle = `<circle cx="${size / 2}" cy="${size / 2}" r="${radius}" fill="none" stroke="${segment.color}" stroke-width="${thickness}" stroke-dasharray="${length.toFixed(2)} ${(circumference - length).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${size / 2} ${size / 2})"><title>${esc(segment.label)}</title></circle>`;
      offset += length;
      return circle;
    })
    .join("");

  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="Breakdown chart">
    <circle cx="${size / 2}" cy="${size / 2}" r="${radius}" fill="none" stroke="#eef2f6" stroke-width="${thickness}"/>
    ${circles}
  </svg>`;
}

export function donutLegend(segments, formatter = (v) => String(v)) {
  return `<div class="donut-legend">${(segments || [])
    .map(
      (segment) => `<div class="donut-legend-row">
        <span class="swatch" style="background:${segment.color}"></span>
        <span>${esc(segment.label)}</span>
        <span class="val">${esc(formatter(segment.value))}</span>
      </div>`
    )
    .join("")}</div>`;
}

/* -------------------------------------------------------------------------- */
/* Horizontal bars                                                            */
/* -------------------------------------------------------------------------- */
export function hbarList(rows, formatter = (v) => String(v), tone = "") {
  const max = Math.max(1, ...(rows || []).map((row) => Number(row.value || 0)));
  return `<div class="bar-list">${(rows || [])
    .map(
      (row) => `<div class="bar-row">
        <span class="bar-label" title="${esc(row.label)}">${esc(row.label)}</span>
        <span class="bar-track"><span class="bar-fill ${tone}" style="width:${((Number(row.value || 0) / max) * 100).toFixed(1)}%"></span></span>
        <span class="bar-value">${esc(formatter(row.value))}</span>
      </div>`
    )
    .join("")}</div>`;
}

/* -------------------------------------------------------------------------- */
/* Progress ring                                                              */
/* -------------------------------------------------------------------------- */
export function progressRing(value, label = "") {
  const pct = Math.max(0, Math.min(100, Number(value || 0)));
  return `<div class="progress-ring" style="--pct:${pct}"><span>${esc(label || `${Math.round(pct)}%`)}</span></div>`;
}
