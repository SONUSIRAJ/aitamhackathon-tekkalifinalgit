/**
 * Lightweight inline SVG visual components for the Smartwatch Bento Dashboard:
 * - Rolling heart-rate sparkline (last 60 samples)
 * - Smooth circular check progress ring (25s HR / 30s SpO2)
 * - Compact SVG step-goal progress bar
 * - Color-coded Sleep Schedule stacked breakdown bar
 */

import { escapeHtml } from '../utils/dom.js';

export function renderSmartwatchSparklineSvg(samples = [], { lowThreshold = 50, highThreshold = 120 } = {}) {
  const list = Array.isArray(samples) ? samples.slice(-60) : [];

  if (list.length === 0) {
    return `
      <div class="sw-chart-empty" role="status">
        <span class="sw-chart-empty__title">Waiting for heart rate</span>
        <span class="sw-chart-empty__hint">Readings appear here once a check or monitor starts.</span>
      </div>
    `;
  }

  const width = 640;
  const height = 186;
  const padLeft = 38;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 26;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const bpms = list.map((s) => Number(s.bpm));
  const rawMin = Math.min(...bpms, lowThreshold);
  const rawMax = Math.max(...bpms, highThreshold);
  const minVal = Math.max(25, Math.floor((rawMin - 8) / 5) * 5);
  const maxVal = Math.min(230, Math.ceil((rawMax + 8) / 5) * 5);
  const span = Math.max(10, maxVal - minVal);

  const toY = (val) => padTop + plotH - ((val - minVal) / span) * plotH;
  const toX = (idx) => {
    if (list.length === 1) return padLeft + plotW / 2;
    return padLeft + (idx / (list.length - 1)) * plotW;
  };

  const coords = list.map((s, idx) => {
    const val = Number(s.bpm);
    const isAbnormal = val < lowThreshold || val > highThreshold;
    return {
      x: toX(idx),
      y: toY(val),
      bpm: val,
      isAbnormal,
      simulated: Boolean(s.simulated)
    };
  });

  const lowY = toY(lowThreshold);
  const highY = toY(highThreshold);
  const midVal = Math.round((minVal + maxVal) / 2);
  const midY = toY(midVal);

  const polylinePts = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const firstPt = coords[0];
  const lastPt = coords[coords.length - 1];
  const baselineY = padTop + plotH;
  const areaPts = `${firstPt.x.toFixed(1)},${baselineY} ${polylinePts} ${lastPt.x.toFixed(1)},${baselineY}`;

  const abnormalDots = coords
    .slice(0, -1)
    .filter((c) => c.isAbnormal)
    .map(
      (c) =>
        `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="3.5" fill="#DC2626" stroke="#FFFFFF" stroke-width="1.5"><title>${escapeHtml(c.bpm)} BPM</title></circle>`
    )
    .join('');

  const latestColor = lastPt.isAbnormal ? '#DC2626' : '#E11D48';
  const firstTime = list[0]?.ts ? new Date(list[0].ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '';
  const lastTime = list[list.length - 1]?.ts ? new Date(list[list.length - 1].ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '';

  return `
    <svg class="sw-sparkline-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Live heart-rate chart showing ${coords.length} readings, latest ${escapeHtml(lastPt.bpm)} BPM">
      <defs>
        <linearGradient id="swSparkAreaGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#E11D48" stop-opacity="0.16" />
          <stop offset="100%" stop-color="#E11D48" stop-opacity="0.01" />
        </linearGradient>
      </defs>

      <line x1="${padLeft}" y1="${padTop}" x2="${width - padRight}" y2="${padTop}" stroke="rgba(15, 23, 42, 0.10)" stroke-width="1" />
      <text x="${padLeft - 6}" y="${padTop + 4}" text-anchor="end" class="sw-svg-label">${escapeHtml(maxVal)}</text>

      <line x1="${padLeft}" y1="${midY.toFixed(1)}" x2="${width - padRight}" y2="${midY.toFixed(1)}" stroke="rgba(15, 23, 42, 0.10)" stroke-dasharray="3 3" stroke-width="1" />
      <text x="${padLeft - 6}" y="${(midY + 4).toFixed(1)}" text-anchor="end" class="sw-svg-label">${escapeHtml(midVal)}</text>

      <line x1="${padLeft}" y1="${baselineY}" x2="${width - padRight}" y2="${baselineY}" stroke="rgba(15, 23, 42, 0.16)" stroke-width="1" />
      <text x="${padLeft - 6}" y="${baselineY + 4}" text-anchor="end" class="sw-svg-label">${escapeHtml(minVal)}</text>

      <line x1="${padLeft}" y1="${highY.toFixed(1)}" x2="${width - padRight}" y2="${highY.toFixed(1)}" stroke="#DC2626" stroke-opacity="0.50" stroke-dasharray="5 4" stroke-width="1.2" />
      <text x="${width - padRight}" y="${Math.max(12, highY - 4).toFixed(1)}" text-anchor="end" class="sw-svg-limit sw-svg-limit--high">High &gt; ${escapeHtml(highThreshold)}</text>

      <line x1="${padLeft}" y1="${lowY.toFixed(1)}" x2="${width - padRight}" y2="${lowY.toFixed(1)}" stroke="#D97706" stroke-opacity="0.65" stroke-dasharray="5 4" stroke-width="1.2" />
      <text x="${width - padRight}" y="${Math.min(baselineY - 4, lowY - 4).toFixed(1)}" text-anchor="end" class="sw-svg-limit sw-svg-limit--low">Low &lt; ${escapeHtml(lowThreshold)}</text>

      ${
        coords.length > 1
          ? `<polygon fill="url(#swSparkAreaGrad)" points="${areaPts}" />
             <polyline fill="none" stroke="#E11D48" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round" points="${polylinePts}" />`
          : ''
      }

      ${abnormalDots}

      <circle cx="${lastPt.x.toFixed(1)}" cy="${lastPt.y.toFixed(1)}" r="4.5" fill="${latestColor}" stroke="#FFFFFF" stroke-width="2">
        <title>Latest: ${escapeHtml(lastPt.bpm)} BPM${lastPt.simulated ? ' (Demo)' : ''}</title>
      </circle>

      <text x="${padLeft}" y="${height - 6}" text-anchor="start" class="sw-svg-label">${escapeHtml(firstTime)}</text>
      <text x="${(padLeft + width - padRight) / 2}" y="${height - 6}" text-anchor="middle" class="sw-svg-label">${coords.length} of 60 readings</text>
      <text x="${width - padRight}" y="${height - 6}" text-anchor="end" class="sw-svg-label">${escapeHtml(lastTime)}</text>
    </svg>
  `;
}

export function renderProgressRingSvg(
  progressPct = 0,
  { size = 76, strokeWidth = 6, label = '0%', tone = 'teal' } = {}
) {
  const clamped = Math.max(0, Math.min(100, Number(progressPct) || 0));
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (clamped / 100) * circumference;
  const strokeColor =
    tone === 'crimson'
      ? 'var(--sw-crimson)'
      : tone === 'amber'
        ? 'var(--sw-amber)'
        : tone === 'emerald'
          ? 'var(--sw-emerald)'
          : 'var(--sw-bio-mint)';

  return `
    <svg class="sw-ring-svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="Progress ${escapeHtml(clamped)} percent">
      <circle
        cx="${size / 2}"
        cy="${size / 2}"
        r="${radius.toFixed(2)}"
        fill="none"
        stroke="rgba(15, 23, 42, 0.10)"
        stroke-width="${strokeWidth}" />
      <circle
        class="sw-ring-fill"
        cx="${size / 2}"
        cy="${size / 2}"
        r="${radius.toFixed(2)}"
        fill="none"
        stroke="${strokeColor}"
        stroke-width="${strokeWidth}"
        stroke-linecap="round"
        stroke-dasharray="${circumference.toFixed(2)}"
        stroke-dashoffset="${dashOffset.toFixed(2)}"
        transform="rotate(-90 ${size / 2} ${size / 2})" />
      <text x="50%" y="52%" dominant-baseline="middle" text-anchor="middle" class="sw-ring-text">${escapeHtml(label)}</text>
    </svg>
  `;
}

export function renderStepGoalBarSvg(steps = 0, goalSteps = 8000) {
  const safeSteps = Math.max(0, Number(steps) || 0);
  const safeGoal = Math.max(1000, Number(goalSteps) || 8000);
  const pct = Math.min(100, Math.round((safeSteps / safeGoal) * 100));
  const fillWidth = Math.max(pct > 0 ? 4 : 0, (pct / 100) * 320);

  return `
    <svg class="sw-stepbar-svg" viewBox="0 0 320 12" preserveAspectRatio="none" role="img" aria-label="Step goal progress ${escapeHtml(pct)} percent">
      <rect x="0" y="2" width="320" height="8" rx="4" fill="rgba(15, 23, 42, 0.09)" />
      <rect class="sw-stepbar-fill" x="0" y="2" width="${fillWidth.toFixed(1)}" height="8" rx="4" fill="#0071E3" />
    </svg>
  `;
}

export function formatDurationMinutes(minutes) {
  const total = Math.max(0, Math.round(Number(minutes) || 0));
  const hrs = Math.floor(total / 60);
  const mins = total % 60;
  if (hrs === 0) return `${mins}m`;
  return `${hrs}h ${mins}m`;
}

export function renderSleepStackedBarHtml(sleepData) {
  if (!sleepData || sleepData.empty || !sleepData.totalMinutes) {
    return `
      <div class="sw-sleep-empty" role="status">
        <span>No overnight sleep stored on watch yet — wear overnight to sync.</span>
      </div>
    `;
  }

  const total = Math.max(1, sleepData.totalMinutes);
  const deepPct = Math.round((sleepData.deepMinutes / total) * 100);
  const lightPct = Math.round((sleepData.lightMinutes / total) * 100);
  const awakePct = Math.max(0, 100 - deepPct - lightPct);

  return `
    <div class="sw-sleep-visual">
      <div class="sw-sleep-bar" role="img" aria-label="Sleep breakdown: Deep ${escapeHtml(formatDurationMinutes(sleepData.deepMinutes))}, Light ${escapeHtml(formatDurationMinutes(sleepData.lightMinutes))}, Awake ${escapeHtml(formatDurationMinutes(sleepData.awakeMinutes))}">
        ${deepPct > 0 ? `<div class="sw-sleep-seg sw-sleep-seg--deep" style="width:${deepPct}%;" title="Deep Sleep: ${escapeHtml(formatDurationMinutes(sleepData.deepMinutes))}"></div>` : ''}
        ${lightPct > 0 ? `<div class="sw-sleep-seg sw-sleep-seg--light" style="width:${lightPct}%;" title="Light Sleep: ${escapeHtml(formatDurationMinutes(sleepData.lightMinutes))}"></div>` : ''}
        ${awakePct > 0 ? `<div class="sw-sleep-seg sw-sleep-seg--awake" style="width:${awakePct}%;" title="Awake: ${escapeHtml(formatDurationMinutes(sleepData.awakeMinutes))}"></div>` : ''}
      </div>

      <div class="sw-sleep-legend">
        <div class="sw-sleep-legend__item">
          <span class="sw-legend-dot sw-legend-dot--deep" aria-hidden="true"></span>
          <span>Deep <strong class="num-tabular">${escapeHtml(formatDurationMinutes(sleepData.deepMinutes))}</strong></span>
        </div>
        <div class="sw-sleep-legend__item">
          <span class="sw-legend-dot sw-legend-dot--light" aria-hidden="true"></span>
          <span>Light <strong class="num-tabular">${escapeHtml(formatDurationMinutes(sleepData.lightMinutes))}</strong></span>
        </div>
        <div class="sw-sleep-legend__item">
          <span class="sw-legend-dot sw-legend-dot--awake" aria-hidden="true"></span>
          <span>Awake <strong class="num-tabular">${escapeHtml(formatDurationMinutes(sleepData.awakeMinutes))}</strong></span>
        </div>
      </div>
    </div>
  `;
}
