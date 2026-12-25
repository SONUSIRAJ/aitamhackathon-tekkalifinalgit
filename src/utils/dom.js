import { formatHumanDate, formatHumanDateTime } from './format.js';

export function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function showToast(message) {
  const region = document.getElementById('toast-region');
  if (!region) return;
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.innerHTML = `${icon('checkCircle', 'nav-link__icon', 16)}<span>${escapeHtml(message)}</span>`;
  region.appendChild(toast);
  setTimeout(() => {
    toast.classList.add('is-leaving');
    setTimeout(() => toast.remove(), 180);
  }, 3200);
}

const ICONS = {
  overview: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 20c1.5-4 5-6 8-6s6.5 2 8 6"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  records: '<path d="M4 6h16M4 12h16M4 18h10"/><circle cx="19" cy="18" r="2"/>',
  documents: '<path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7z"/><path d="M14 2v5h5"/>',
  fileText: '<path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7z"/><path d="M14 2v5h5M9 13h6M9 17h4"/>',
  symptoms: '<path d="M9 12h6M12 9v6"/><rect x="3" y="4" width="18" height="16" rx="2"/>',
  risk: '<path d="M12 3 3 19h18L12 3z"/><path d="M12 9v4M12 16h.01"/>',
  clinical: '<path d="M9 11l3 3 8-8"/><path d="M20 12v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h9"/>',
  heart: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  eye: '<path d="M2 12s3.8-6.5 10-6.5S22 12 22 12s-3.8 6.5-10 6.5S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  rx: '<path d="M6 4h8a4 4 0 0 1 0 8H6z"/><path d="M6 12v8M12 12l6 8M18 12l-6 8"/>',
  pill: '<path d="m10.5 20.5 10-10a4.95 4.95 0 1 0-7-7l-10 10a4.95 4.95 0 1 0 7 7Z"/><path d="m8.5 8.5 7 7"/>',
  report: '<path d="M7 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M9 8h6M9 12h6M9 16h4"/>',
  assistant: '<path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z"/>',
  followup: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
  calendarCheck: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/><path d="m9 15 2 2 4-4"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
  bell: '<path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.79 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 0 1 4.8.8c0 1.7-2.3 2-2.3 3.2M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  collapse: '<path d="M15 18l-6-6 6-6"/>',
  expand: '<path d="M9 18l6-6-6-6"/>',
  chevronRight: '<path d="m9 18 6-6-6-6"/>',
  chevronDown: '<path d="m6 9 6 6 6-6"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
  camera: '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
  shield: '<path d="M12 2 4 5v6c0 5.5 3.4 10 8 11 4.6-1 8-5.5 8-11V5l-8-3z"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 1 1 3 3L7 19l-4 1 1-4Z"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  qr: '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><path d="M14 14h3v3h-3zM20 14v3h-3M14 20h7"/>',
  drop: '<path d="M12 2.69l5.66 5.66a8 8 0 1 1-11.31 0z"/>',
  trendingUp: '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8M3.6 15h16.8M12 3a13 13 0 0 0 0 18M12 3a13 13 0 0 1 0 18"/>',
  lang: '<path d="m5 8 6 6M4 14l6-6 2-3M2 5h12M7 2h1M22 22l-5-10-5 10M14 18h6"/>',
  mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
  phone: '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.361 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0 1 22 16.92z"/>',
  mapPin: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
  idCard: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M15 8h2M15 12h2M7 16h4"/>',
  ruler: '<path d="M12 3v18M8 7l4-4 4 4M8 17l4 4 4-4"/>',
  scale: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 10a3 3 0 0 1 6 0"/>',
  gauge: '<path d="M12 14l4-4M3.34 19a10 10 0 1 1 17.32 0"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  checkCircle: '<circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  close: '<path d="M18 6 6 18M6 6l12 12"/>',
  clip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
  mic: '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v4M8 23h8"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  volume: '<path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/>',
  refresh: '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>',
  bot: '<rect x="5" y="7" width="14" height="10" rx="3"/><path d="M12 7V4M9 12h.01M15 12h.01M3 12h2M19 12h2"/>',
  bolt: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
  trash: '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  playCircle: '<circle cx="12" cy="12" r="9"/><polygon points="10 8 16 12 10 16 10 8"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/>',
  folder: '<path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6z"/>',
  scan: '<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M4 16v2a2 2 0 0 0 2 2h2M16 20h2a2 2 0 0 0 2-2v-2M7 12h10"/>',
  flask: '<path d="M10 3h4M10 3v5l-5.2 8.7A2 2 0 0 0 6.5 20h11a2 2 0 0 0 1.7-3.3L14 8V3M8 14h8"/>',
  stethoscope: '<path d="M4 4v5a4 4 0 0 0 8 0V4M8 13v3a5 5 0 0 0 10 0v-3"/><circle cx="18" cy="11" r="2"/>',
  sparkles: '<path d="m12 3 1.8 4.2L18 9l-4.2 1.8L12 15l-1.8-4.2L6 9l4.2-1.8L12 3zM5 17l.9 2.1L8 20l-2.1.9L5 23l-.9-2.1L2 20l2.1-.9L5 17z"/>'
};

export function icon(name, className = 'nav-link__icon', size = null) {
  const path = ICONS[name] || ICONS.overview;
  const dims = size ? `width="${size}" height="${size}"` : '';
  return `<svg class="${escapeHtml(className)}" ${dims} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
}

export function renderSkeletonCards(count = 2, label = 'Loading content') {
  const items = Array.from({ length: count }, () => `
    <div class="sub-panel skeleton-group" aria-hidden="true">
      <div class="skeleton skeleton--title"></div>
      <div class="skeleton skeleton--line"></div>
      <div class="skeleton skeleton--line-short"></div>
    </div>
  `).join('');
  return `
    <div class="skeleton-wrap" aria-busy="true" aria-label="${escapeHtml(label)}">
      ${items}
    </div>
  `;
}

export async function runWithButtonLoading(btn, loadingLabel, fn) {
  if (!btn) return fn();
  const prevHtml = btn.innerHTML;
  const prevDisabled = btn.disabled;
  btn.disabled = true;
  btn.classList.add('is-loading');
  btn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span><span>${escapeHtml(loadingLabel)}</span>`;
  try {
    return await fn();
  } finally {
    btn.classList.remove('is-loading');
    btn.innerHTML = prevHtml;
    btn.disabled = prevDisabled;
  }
}

/**
 * Renders a clean responsive SVG sparkline/trend chart from real/demo numeric points.
 */
export function renderTrendChartSvg(points, unit = 'BPM') {
  if (!points || points.length === 0) {
    return '<p class="card-subtitle">No recorded measurements available yet.</p>';
  }
  const ordered = [...points].reverse();
  const width = 460;
  const height = 156;
  const padX = 28;
  const padTop = 20;
  const padBottom = 32;
  const values = ordered.map((p) => Number(p.bpm)).filter((n) => Number.isFinite(n));
  if (!values.length) {
    return `<div class="rec-empty" style="padding:12px 14px;font-size:var(--text-sm);color:var(--color-text-secondary);">No valid heart-rate readings recorded yet.</div>`;
  }

  const distinctTimestamps = new Set(
    ordered.map((p) => String(p.timestamp || '').trim()).filter(Boolean)
  );
  if (ordered.length < 3 || distinctTimestamps.size < 2) {
    const latestPt = ordered[ordered.length - 1];
    const minBpm = Math.min(...values);
    const maxBpm = Math.max(...values);
    const rangeTxt = minBpm === maxBpm ? `${minBpm} ${unit}` : `${minBpm}–${maxBpm} ${unit}`;
    return `
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;padding:12px 14px;border:1px solid var(--color-border-subtle);border-radius:var(--radius-sm);background:var(--color-bg-subtle);font-size:var(--text-sm);">
        <span class="num-tabular" style="font-weight:600;color:var(--color-navy-900);">
          Latest: ${escapeHtml(latestPt.bpm)} ${escapeHtml(unit)} &middot; Range: ${escapeHtml(rangeTxt)}
        </span>
        <span style="font-size:var(--text-xs);color:var(--color-text-muted);">
          ${ordered.length} saved reading${ordered.length === 1 ? '' : 's'} &middot; Trend chart plots once 3+ distinct readings are logged
        </span>
      </div>
    `;
  }

  const minVal = Math.min(...values, 55) - 5;
  const maxVal = Math.max(...values, 100) + 5;
  const span = Math.max(1, maxVal - minVal);
  const plotHeight = height - padTop - padBottom;

  const coords = ordered.map((p, idx) => {
    const x = ordered.length === 1
      ? width / 2
      : padX + (idx / (ordered.length - 1)) * (width - padX * 2);
    const y = padTop + plotHeight - ((Number(p.bpm) - minVal) / span) * plotHeight;
    return { x, y, ...p };
  });

  const polyline = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const labelIndices = new Set([0, Math.floor((coords.length - 1) / 2), coords.length - 1]);
  const xLabels = coords
    .map((c, idx) => {
      if (!labelIndices.has(idx)) return '';
      const anchor = idx === 0 ? 'start' : idx === coords.length - 1 ? 'end' : 'middle';
      const label = formatHumanDate(c.timestamp);
      return `<text x="${c.x.toFixed(1)}" y="${height - 10}" text-anchor="${anchor}" font-size="10" fill="var(--color-text-muted)">${escapeHtml(label)}</text>`;
    })
    .join('');

  const dots = coords
    .map(
      (c) => `
      <g>
        <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4.5" fill="var(--color-teal-600)" stroke="var(--color-bg-canvas)" stroke-width="2">
          <title>${escapeHtml(formatHumanDateTime(c.timestamp))}: ${escapeHtml(c.bpm)} ${escapeHtml(unit)} (${escapeHtml(c.sqi || '')})</title>
        </circle>
        <text x="${c.x.toFixed(1)}" y="${(c.y - 10).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="600" fill="var(--color-text-primary)" style="font-variant-numeric:tabular-nums;">${escapeHtml(c.bpm)}</text>
      </g>`
    )
    .join('');

  return `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Logged heart-rate estimate trend" style="width:100%;height:auto;">
      <line x1="${padX}" y1="${height - padBottom}" x2="${width - padX}" y2="${height - padBottom}" stroke="var(--color-border)" stroke-width="1"/>
      <line x1="${padX}" y1="${padTop}" x2="${width - padX}" y2="${padTop}" stroke="var(--color-border-subtle)" stroke-dasharray="4 4" stroke-width="1"/>
      <polyline fill="none" stroke="var(--color-teal-600)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${polyline}"/>
      ${dots}
      ${xLabels}
    </svg>
  `;
}
