/**
 * Pulse Scan (Contactless Heart Rate) Page
 * Embeds the local-only rPPG scanner iframe synced seamlessly via postMessage
 * with DOM fallback, and displays Pulse History with timestamped trend chart & CSV export.
 */

import { escapeHtml, icon, showToast } from '../../utils/dom.js';
import { apiClient } from '../../services/apiClient.js';

let syncTimer = null;
let messageHandler = null;
let activeIframe = null;
let sessionExportRows = [];

function formatShortTime(timestamp) {
  const raw = String(timestamp || '').trim();
  const m = raw.match(/(?:T|\s)(\d{2}):(\d{2})/);
  if (m) {
    const hh = Number(m[1]);
    const mm = m[2];
    if (Number.isFinite(hh) && hh >= 0 && hh <= 23) {
      const period = hh >= 12 ? 'PM' : 'AM';
      const h12 = hh % 12 === 0 ? 12 : hh % 12;
      return `${h12}:${mm} ${period}`;
    }
  }
  return raw.slice(0, 10) || '';
}

function formatReadableTimestamp(timestamp) {
  const raw = String(timestamp || '').trim();
  const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2}))?/);
  if (!m) return raw;
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const datePart = `${months[Math.max(0, Number(m[2]) - 1)] || ''} ${Number(m[3])}`;
  if (!m[4] || !m[5]) return datePart;
  const hh = Number(m[4]);
  const period = hh >= 12 ? 'PM' : 'AM';
  const h12 = hh % 12 === 0 ? 12 : hh % 12;
  return `${datePart}, ${h12}:${m[5]} ${period}`;
}

function formatModeDisplay(mode) {
  const raw = String(mode || 'Auto').trim();
  if (/manual/i.test(raw)) return 'Manual Entry';
  if (/^validated\s+device$/i.test(raw)) return 'Validated Device';
  if (/^pulse\s*scan\s*\(auto\)$/i.test(raw)) return 'Pulse Scan (Auto)';
  const match = raw.match(/\(([^)]+)\)/);
  if (match && !/^auto$/i.test(match[1])) return `Pulse Scan (${match[1].toUpperCase()})`;
  return raw.replace(/pulse\s*studio/gi, 'Pulse Scan').trim() || 'Pulse Scan (Auto)';
}

function renderPulseHistoryChartSvg(points) {
  if (!points || points.length === 0) {
    return '<p class="card-subtitle">No saved readings yet. Complete a scan and click Save Reading.</p>';
  }
  const ordered = [...points].reverse();
  const values = ordered.map((p) => Number(p.bpm)).filter((n) => Number.isFinite(n));
  if (!values.length) {
    return '<p class="card-subtitle">No valid heart-rate readings recorded yet.</p>';
  }

  const distinctTimes = new Set(ordered.map((p) => String(p.timestamp || '').trim()).filter(Boolean));
  if (ordered.length < 3 || distinctTimes.size < 2) {
    const latestPt = ordered[ordered.length - 1];
    const minBpm = Math.min(...values);
    const maxBpm = Math.max(...values);
    const rangeTxt = minBpm === maxBpm ? `${minBpm} BPM` : `${minBpm}–${maxBpm} BPM`;
    return `
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;padding:12px 14px;border:1px solid var(--color-border-subtle);border-radius:var(--radius-sm);background:var(--color-bg-subtle);font-size:var(--text-sm);">
        <span class="num-tabular" style="font-weight:600;color:#111827;">
          Latest: ${escapeHtml(latestPt.bpm)} BPM &middot; Range: ${escapeHtml(rangeTxt)}
        </span>
        <span style="font-size:var(--text-xs);color:#6B7280;">
          ${ordered.length} saved reading${ordered.length === 1 ? '' : 's'} &middot; Trend line plots after 3+ readings
        </span>
      </div>
    `;
  }

  const width = 760;
  const height = 210;
  const padLeft = 52;
  const padRight = 46;
  const padTop = 28;
  const padBottom = 36;
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const minVal = Math.min(52, Math.floor((rawMin - 10) / 2) * 2);
  const maxVal = Math.max(96, Math.ceil((rawMax + 10) / 2) * 2);
  const span = Math.max(1, maxVal - minVal);
  const plotWidth = width - padLeft - padRight;
  const plotHeight = height - padTop - padBottom;

  const yForBpm = (bpm) => padTop + plotHeight - ((bpm - minVal) / span) * plotHeight;

  const coords = ordered.map((p, idx) => {
    const x = ordered.length === 1 ? padLeft + plotWidth / 2 : padLeft + (idx / (ordered.length - 1)) * plotWidth;
    const y = yForBpm(Number(p.bpm));
    return { x, y, ...p };
  });

  const polyline = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const firstX = coords[0].x.toFixed(1);
  const lastX = coords[coords.length - 1].x.toFixed(1);
  const baselineY = (height - padBottom).toFixed(1);
  const areaPath = `M ${firstX},${baselineY} L ${coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' L ')} L ${lastX},${baselineY} Z`;

  // Subtle horizontal Y-axis guide ticks for clear vertical scale reading
  const midVal = Math.round((minVal + maxVal) / 2);
  const yTicks = [minVal, midVal, maxVal].map((val) => {
    const ty = yForBpm(val);
    return `
      <line x1="${padLeft}" y1="${ty.toFixed(1)}" x2="${width - padRight}" y2="${ty.toFixed(1)}" stroke="${val === minVal ? 'rgba(15, 23, 42, 0.12)' : 'rgba(15, 23, 42, 0.06)'}" ${val === minVal ? '' : 'stroke-dasharray="4 4"'} stroke-width="1"/>
      <text x="${padLeft - 10}" y="${(ty + 3.5).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#64748B" style="font-variant-numeric:tabular-nums;">${val}</text>
    `;
  }).join('');

  const step = coords.length <= 8 ? 1 : Math.max(1, Math.ceil(coords.length / 7));
  const xLabels = coords
    .map((c, idx) => {
      const show = idx === 0 || idx === coords.length - 1 || idx % step === 0;
      if (!show) return '';
      const anchor = idx === 0 ? 'start' : idx === coords.length - 1 ? 'end' : 'middle';
      const label = formatShortTime(c.timestamp);
      return `<text x="${c.x.toFixed(1)}" y="${height - 12}" text-anchor="${anchor}" font-size="11" fill="#64748B" style="font-variant-numeric:tabular-nums;">${escapeHtml(label)}</text>`;
    })
    .join('');

  const dots = coords
    .map(
      (c) => `
      <g>
        <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4.5" fill="#DC2626" stroke="#FFFFFF" stroke-width="2">
          <title>${escapeHtml(formatReadableTimestamp(c.timestamp))}: ${escapeHtml(c.bpm)} BPM</title>
        </circle>
        <text x="${c.x.toFixed(1)}" y="${(c.y - 11).toFixed(1)}" text-anchor="middle" font-size="11.5" font-weight="650" fill="#0F172A" style="font-variant-numeric:tabular-nums;">${escapeHtml(c.bpm)}</text>
      </g>`
    )
    .join('');

  return `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Pulse history trend chart" style="width:100%;height:auto;display:block;">
      <defs>
        <linearGradient id="psHistoryRedFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="rgba(220, 38, 38, 0.14)" />
          <stop offset="100%" stop-color="rgba(220, 38, 38, 0)" />
        </linearGradient>
      </defs>
      ${yTicks}
      <path d="${areaPath}" fill="url(#psHistoryRedFill)" />
      <polyline fill="none" stroke="#DC2626" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${polyline}"/>
      ${dots}
      ${xLabels}
    </svg>
  `;
}

function renderHistorySectionInner(state) {
  const rows = (state.rppgMeasurements || []).slice(0, 10);
  const hasAnyRef = rows.some((m) => m.referenceBpm !== null && m.referenceBpm !== undefined && String(m.referenceBpm).trim() !== '');
  const canExport = rows.length > 0 || sessionExportRows.length > 0;

  return `
    <div class="card-header" style="margin-block-end:var(--space-4);align-items:center;justify-content:space-between;gap:var(--space-3);padding:0;">
      <h2 class="card-title">Pulse History</h2>
      <button type="button" class="btn btn--secondary btn--sm" id="ps-export-csv-btn" style="flex-shrink:0;" ${!canExport ? 'disabled' : ''}>
        ${icon('upload', 'ui-ico', 14)}
        Export CSV
      </button>
    </div>
    ${renderPulseHistoryChartSvg(state.rppgMeasurements)}
    ${
      rows.length
        ? `<div class="data-table-wrap" style="margin-block-start:var(--space-3);">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>BPM</th>
                  <th>Quality</th>
                  <th>Mode</th>
                  ${hasAnyRef ? '<th>Ref</th>' : ''}
                </tr>
              </thead>
              <tbody>
                ${rows
                  .map(
                    (m) => `<tr>
                      <td class="num-tabular">${escapeHtml(formatReadableTimestamp(m.timestamp))}</td>
                      <td class="num-tabular"><strong>${escapeHtml(m.bpm)}</strong></td>
                      <td>${escapeHtml(m.sqi)}</td>
                      <td>${escapeHtml(formatModeDisplay(m.mode))}</td>
                      ${hasAnyRef ? `<td class="num-tabular">${m.referenceBpm ? `${escapeHtml(m.referenceBpm)} BPM` : '—'}</td>` : ''}
                    </tr>`
                  )
                  .join('')}
              </tbody>
            </table>
          </div>`
        : ''
    }
  `;
}

function bindExportCsvButton(container, store) {
  container?.querySelector('#ps-export-csv-btn')?.addEventListener('click', () => {
    const saved = store.getState().rppgMeasurements || [];
    let csv = '';
    if (saved.length > 0) {
      const header = 'timestamp,bpm,quality,mode,reference_bpm\n';
      const body = saved
        .map(
          (m) =>
            `"${String(m.timestamp || '').replace(/"/g, '""')}",${m.bpm ?? ''},"${String(m.sqi || '').replace(/"/g, '""')}","${String(formatModeDisplay(m.mode)).replace(/"/g, '""')}",${m.referenceBpm ?? ''}`
        )
        .join('\n');
      csv = header + body;
    } else if (sessionExportRows.length > 0) {
      const header = 'timestamp_ms,elapsed_sec,bpm,confidence_sqi,active_method,hrv_rmssd_ms\n';
      const body = sessionExportRows
        .map(
          (r) =>
            `${r.timestampMs},${r.elapsedSec},${r.bpm ?? ''},${r.confidence},${r.activeMethod},${r.hrvRmssdMs ?? ''}`
        )
        .join('\n');
      csv = header + body;
    } else {
      showToast('No pulse readings available to export yet.');
      return;
    }

    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `pulse-scan-history-${new Date().toISOString().slice(0, 19).replace(/:/g, '-')}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    showToast('Pulse history exported as CSV.');
  });
}

function pushSavedStateToIframe(iframe, state) {
  if (!iframe?.contentWindow) return;
  const latest = state?.rppgMeasurements?.[0] || null;
  try {
    iframe.contentWindow.postMessage(
      {
        type: 'pulse-scan:state',
        latestSaved: latest ? { bpm: latest.bpm, timestamp: latest.timestamp, sqi: latest.sqi } : null
      },
      window.location.origin
    );
  } catch {
    // ignore
  }
}

export function isPulseStudioMounted(root) {
  const frame = root?.querySelector('#pulse-studio-frame');
  return Boolean(frame && activeIframe && frame === activeIframe && frame.isConnected);
}

export function updateTouchlessScannerHistory(root, state) {
  const historyEl = root?.querySelector('#hb-history-section');
  if (historyEl && window.__subrosaStoreRef) {
    historyEl.innerHTML = renderHistorySectionInner(state);
    bindExportCsvButton(historyEl, window.__subrosaStoreRef);
  }
  pushSavedStateToIframe(activeIframe, state);
}

export function cleanupTouchlessScannerPage() {
  if (syncTimer) {
    clearInterval(syncTimer);
    syncTimer = null;
  }
  if (messageHandler) {
    window.removeEventListener('message', messageHandler);
    messageHandler = null;
  }
  if (activeIframe) {
    try {
      activeIframe.src = 'about:blank';
    } catch {
      // ignore
    }
    activeIframe = null;
  }
  sessionExportRows = [];
}

export function renderTouchlessScannerPage(state) {
  return `
    <div class="ps-page">
      <iframe
        id="pulse-studio-frame"
        title="Pulse Scan — Contactless Heart Rate Scanner"
        src="./src/rppg/heartbeat/pulse-studio/index.html?v=33"
        scrolling="no"
        allow="camera; microphone; autoplay; fullscreen"
        style="width:100%;height:780px;border:0;border-radius:20px;background:transparent;display:block;overflow:hidden;">
      </iframe>

      <section class="surface-card" id="hb-history-section" aria-label="Pulse History" style="scroll-margin-top:84px;">
        ${renderHistorySectionInner(state)}
      </section>
    </div>
  `;
}

function readScannerTelemetryFallback(iframe) {
  try {
    const doc = iframe?.contentDocument;
    if (!doc) return null;

    const bpmEl = doc.querySelector('.ps-bpm-display');
    const bpmText = bpmEl?.textContent?.trim() || '';
    const bpm = /^\d+$/.test(bpmText) ? Number(bpmText) : null;
    if (bpm === null) return null;

    const sqiText = doc.body?.innerText || '';
    const sqiMatch = sqiText.match(/Signal Quality[\s\S]{0,60}?(\d+)%/);
    const sqi = sqiMatch ? Number(sqiMatch[1]) : 75;

    const algSelect = doc.getElementById('ps-alg-select');
    const method = algSelect?.value ? String(algSelect.value).toUpperCase() : 'AUTO';

    return { bpm, sqi, method };
  } catch {
    return null;
  }
}

export function bindTouchlessScannerPage(root, store) {
  cleanupTouchlessScannerPage();
  window.__subrosaStoreRef = store;

  const iframe = root?.querySelector('#pulse-studio-frame');
  const historyEl = root?.querySelector('#hb-history-section');
  activeIframe = iframe || null;

  bindExportCsvButton(historyEl, store);

  let latestTelemetry = null;
  let lastPostMessageAt = 0;

  const refreshHistoryDom = () => {
    if (historyEl) {
      historyEl.innerHTML = renderHistorySectionInner(store.getState());
      bindExportCsvButton(historyEl, store);
    }
  };

  const handleSaveRequest = async (req) => {
    const live = req?.bpm ? req : latestTelemetry || readScannerTelemetryFallback(iframe);
    if (!live || !live.bpm) {
      showToast('Start a scan and wait about 5s for a reading first.');
      iframe?.contentWindow?.postMessage(
        { type: 'pulse-scan:save-result', ok: false, error: 'Start a scan first' },
        window.location.origin
      );
      return;
    }

    const isManual = Boolean(req?.isManual || /manual/i.test(String(live.method || '')));
    const sqiPct = live.sqi ?? 75;
    const sqiTier = sqiPct >= 70 ? 'Good' : sqiPct >= 45 ? 'Moderate' : 'Fair';
    const refNum =
      live.referenceBpm !== null && live.referenceBpm !== undefined && String(live.referenceBpm).trim() !== ''
        ? Number(live.referenceBpm)
        : null;

    const payload = {
      bpm: Number(live.bpm),
      sqi: isManual ? 'Manual Entry' : `${sqiTier} (${(sqiPct / 100).toFixed(2)})`,
      mode: isManual ? 'Manual Entry' : `Pulse Scan (${String(live.method || 'AUTO').toUpperCase()})`,
      referenceBpm: Number.isFinite(refNum) ? refNum : null
    };

    try {
      let saved;
      if (store.getState().backendOnline) {
        const res = await apiClient.logRppg(payload);
        saved = res.measurement;
        store.addRppgMeasurement(saved);
      } else {
        saved = {
          id: `hr-${Date.now()}`,
          timestamp: new Date().toISOString().slice(0, 16).replace('T', ' '),
          ...payload
        };
        store.addRppgMeasurement(saved);
      }
      refreshHistoryDom();
      showToast(`Saved ${payload.bpm} BPM to Pulse History.`);
      iframe?.contentWindow?.postMessage(
        {
          type: 'pulse-scan:save-result',
          ok: true,
          latestSaved: { bpm: saved.bpm, timestamp: saved.timestamp, sqi: saved.sqi }
        },
        window.location.origin
      );
    } catch (err) {
      showToast(`Failed to save reading: ${err.message}`);
      iframe?.contentWindow?.postMessage(
        { type: 'pulse-scan:save-result', ok: false, error: err.message || 'Save failed' },
        window.location.origin
      );
    }
  };

  iframe?.addEventListener('load', () => {
    pushSavedStateToIframe(iframe, store.getState());
  });

  messageHandler = (event) => {
    if (event.origin !== window.location.origin) return;
    if (!iframe?.contentWindow || event.source !== iframe.contentWindow) return;
    const data = event.data;
    if (!data) return;

    if (data.type === 'pulse-studio:telemetry') {
      lastPostMessageAt = Date.now();
      latestTelemetry =
        data.bpm !== null && Number.isFinite(data.bpm)
          ? {
              bpm: data.bpm,
              sqi: data.sqi,
              method: data.method || 'AUTO',
              hrvRmssdMs: data.hrvRmssdMs ?? null
            }
          : null;
    } else if (data.type === 'pulse-scan:resize' && Number.isFinite(data.height) && iframe) {
      iframe.style.height = `${Math.max(420, Math.ceil(data.height))}px`;
    } else if (data.type === 'pulse-scan:request-state') {
      pushSavedStateToIframe(iframe, store.getState());
    } else if (data.type === 'pulse-scan:save-request') {
      void handleSaveRequest(data);
    } else if (data.type === 'pulse-scan:session-sample' && data.row) {
      sessionExportRows = [...sessionExportRows.slice(-1199), data.row];
      const exportBtn = historyEl?.querySelector('#ps-export-csv-btn');
      if (exportBtn && exportBtn.disabled) exportBtn.disabled = false;
    } else if (data.type === 'pulse-scan:session-reset') {
      sessionExportRows = [];
      refreshHistoryDom();
    }
  };
  window.addEventListener('message', messageHandler);

  syncTimer = setInterval(() => {
    if (Date.now() - lastPostMessageAt < 1200) return;
    const t = readScannerTelemetryFallback(iframe);
    if (t) latestTelemetry = t;
  }, 800);
}
