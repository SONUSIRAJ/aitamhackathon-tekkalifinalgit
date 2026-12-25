/**
 * Pure presentation templates for the decluttered 3-zone Inochi Smartwatch dashboard.
 */

import { escapeHtml, icon } from '../utils/dom.js';
import {
  formatDurationMinutes,
  renderProgressRingSvg,
  renderSleepStackedBarHtml,
  renderSmartwatchSparklineSvg,
  renderStepGoalBarSvg
} from './SmartwatchSparkline.js?v=20';

export const HR_CHECK_SECONDS = 25;
export const SPO2_CHECK_SECONDS = 60;

export function swIcon(name, size = 16) {
  const paths = {
    watch: '<rect x="7" y="6" width="10" height="12" rx="2.5"/><path d="M9 6V3h6v3M9 18v3h6v-3M12 10v2.5l1.5 1"/>',
    bluetooth: '<path d="m7 7 10 10-5 5V2l5 5L7 17"/>',
    battery: '<rect x="2" y="7" width="18" height="10" rx="2"/><path d="M22 11v2M6 10v4M10 10v4"/>',
    alert: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4M12 17h.01"/>'
  };
  const body = paths[name] || paths.watch;
  return `<svg class="ui-ico" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
}

export function computeStats(bpmList) {
  if (!bpmList.length) return { min: null, avg: null, max: null };
  let min = bpmList[0];
  let max = bpmList[0];
  let sum = 0;
  for (const val of bpmList) {
    if (val < min) min = val;
    if (val > max) max = val;
    sum += val;
  }
  return { min, max, avg: Math.round(sum / bpmList.length) };
}

export function formatClockTime(ts) {
  if (!ts) return '—';
  return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function formatHistoryTimestamp(isoOrTs) {
  try {
    const d = new Date(isoOrTs);
    if (Number.isNaN(d.getTime())) return String(isoOrTs || '—');
    return d.toLocaleString([], {
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit'
    });
  } catch {
    return String(isoOrTs || '—');
  }
}

function sanitizeTelHref(phoneText) {
  const cleaned = String(phoneText || '').replace(/[^+\d]/g, '');
  const digitsOnly = cleaned.replace(/\D/g, '');
  if (digitsOnly.length >= 3) {
    return `tel:${cleaned}`;
  }
  return 'tel:108';
}

export function renderAlertBannerHtml(session) {
  const sos = session.sos || {};

  if (sos.phase === 'pending') {
    const total = Math.max(1, Number(sos.totalSec) || 20);
    const remaining = Math.max(0, Number(sos.remainingSec) || 0);
    const progressPct = Math.max(0, Math.min(100, Math.round((remaining / total) * 100)));
    const vitalSummary = sos.value !== null && sos.value !== undefined ? ` (${sos.value} ${sos.unit || 'BPM'})` : '';

    return `
      <div class="sw-sos-banner sw-sos-pending" role="alert" aria-live="assertive">
        <div class="sw-sos-head">
          <div class="sw-sos-title-wrap">
            ${swIcon('alert', 20)}
            <div>
              <div class="sw-sos-title-row">
                <strong>Alert sent to Qube O2 — Tap RED button on watch if you are OK</strong>
                <span class="badge badge--warning num-tabular">${escapeHtml(remaining)}s remaining...</span>
              </div>
              <p class="sw-sos-sub">
                Trigger: ${escapeHtml(sos.reason || 'Safety limit crossed')}${escapeHtml(vitalSummary)} &bull; Started at
                <span class="num-tabular">${escapeHtml(formatClockTime(sos.triggeredAt))}</span>
              </p>
            </div>
          </div>

          <button type="button" class="btn sw-btn-emerald sw-sos-cancel-btn" data-sw-action="cancel-sos">
            ${icon('check', 'ui-ico', 16)}
            <span>I AM OK — Cancel SOS</span>
          </button>
        </div>

        <div class="sw-sos-track" role="progressbar" aria-valuemin="0" aria-valuemax="${escapeHtml(total)}" aria-valuenow="${escapeHtml(remaining)}">
          <div class="sw-sos-fill" style="width:${progressPct}%;"></div>
        </div>
      </div>
    `;
  }

  if (sos.phase === 'escalated') {
    const contactLabel = sos.contactDisplay || 'Emergency Services (108)';
    const telHref = sanitizeTelHref(sos.contactPhone);
    const vitalSummary = sos.value !== null && sos.value !== undefined ? `${sos.value} ${sos.unit || 'BPM'}` : 'Critical vital';

    let webhookBadge = '<span class="badge badge--warning">Dispatch queued</span>';
    if (sos.webhookStatus === 'sending') {
      webhookBadge = '<span class="badge badge--warning">Notifying emergency contact...</span>';
    } else if (sos.webhookStatus === 'sent') {
      webhookBadge = '<span class="badge badge--critical">Alert Dispatched</span>';
    } else if (sos.webhookStatus === 'provider_not_configured') {
      const skippedNote = sos.unverifiedContactsSkipped > 0 ? ` (${escapeHtml(sos.unverifiedContactsSkipped)} unverified)` : '';
      webhookBadge = `<span class="badge badge--warning">Saved locally — SMS/webhook not configured${skippedNote}</span>`;
    } else if (sos.webhookStatus === 'no_verified_contacts') {
      webhookBadge = '<span class="badge badge--warning">Saved locally — no verified contacts</span>';
    } else if (sos.webhookStatus === 'failed') {
      webhookBadge = '<span class="badge badge--warning">Alert offline — call directly</span>';
    }

    return `
      <div class="sw-sos-banner sw-sos-escalated" role="alert" aria-live="assertive">
        <div class="sw-sos-head">
          <div class="sw-sos-title-wrap">
            ${swIcon('alert', 22)}
            <div>
              <div class="sw-sos-title-row">
                <strong class="sw-sos-escalated-title">SOS TRIGGERED — NO WATCH RESPONSE</strong>
                ${webhookBadge}
              </div>
              <p class="sw-sos-sub">
                ${escapeHtml(sos.reason || 'Safety limit breached')} (<span class="num-tabular">${escapeHtml(vitalSummary)}</span>) &bull;
                Escalated at <span class="num-tabular">${escapeHtml(formatClockTime(sos.escalatedAt))}</span> &bull;
                Contact: <strong>${escapeHtml(contactLabel)}</strong>
              </p>
            </div>
          </div>

          <div class="sw-sos-escalated-actions">
            <a class="btn sw-call-btn" href="${escapeHtml(telHref)}">
              Call 108 / Emergency Contact
            </a>
            <button type="button" class="btn btn--secondary btn--sm" data-sw-action="toggle-sos-mute" aria-pressed="${sos.muted ? 'true' : 'false'}">
              ${sos.muted ? 'Chime Muted' : 'Mute Chime'}
            </button>
            <button type="button" class="btn btn--secondary btn--sm" data-sw-action="ack-sos">
              Acknowledge &amp; Reset SOS
            </button>
          </div>
        </div>
      </div>
    `;
  }

  if (sos.resolution) {
    return `
      <div class="sw-sos-resolved-pill" role="status" aria-live="polite">
        <div style="display:flex;align-items:center;gap:8px;">
          ${icon('check', 'ui-ico', 16)}
          <strong>${escapeHtml(sos.resolution.message)}</strong>
          <span class="card-subtitle num-tabular" style="margin:0;">${escapeHtml(formatClockTime(sos.resolution.at))}</span>
        </div>
        <button type="button" class="btn btn--tertiary btn--sm" data-sw-action="dismiss-sos-resolution" aria-label="Dismiss SOS confirmation">
          Dismiss
        </button>
      </div>
    `;
  }

  return '';
}

export function renderConnectionBarHtml({ ctrl, browserSupported, session }) {
  const isConnecting = ctrl.status === 'connecting';
  const isReconnecting = ctrl.status === 'reconnecting';
  const isConnected = ctrl.status === 'connected';
  const isBusy = isConnecting || isReconnecting;
  const isIncompatibleWatch = browserSupported && ctrl.status === 'unsupported';
  const isCancelled = !isConnected && !isBusy && !isIncompatibleWatch && session.pickerCancelled;

  let statusBadgeHtml =
    '<span class="badge badge--demo"><span class="sw-pulse-dot-wrap" aria-hidden="true"><span class="sw-pulse-dot"></span></span>Disconnected</span>';
  if (!browserSupported) {
    statusBadgeHtml = '<span class="badge badge--patient">Bluetooth Unavailable</span>';
  } else if (isConnected) {
    statusBadgeHtml =
      '<span class="badge badge--success"><span class="sw-pulse-dot-wrap is-live" aria-hidden="true"><span class="sw-pulse-dot"></span></span>Connected</span>';
  } else if (isConnecting) {
    statusBadgeHtml = '<span class="badge badge--patient"><span class="btn-spinner" aria-hidden="true"></span>Connecting...</span>';
  } else if (isReconnecting) {
    statusBadgeHtml = `<span class="badge badge--warning"><span class="btn-spinner" aria-hidden="true"></span>Reconnecting (${escapeHtml(ctrl.reconnectAttempt)}/${escapeHtml(ctrl.reconnectMax)})...</span>`;
  } else if (isIncompatibleWatch) {
    statusBadgeHtml = '<span class="badge badge--warning">Unsupported watch</span>';
  }

  const modeBadgeHtml = isConnected
    ? `<span class="badge ${ctrl.compatibility.tier === 1 ? 'badge--evidence' : 'badge--patient'}">${escapeHtml(ctrl.compatibility.tier === 1 ? 'Full Watch' : ctrl.compatibility.label)}</span>`
    : '';

  const batteryBadgeHtml =
    isConnected && ctrl.batteryLevel !== null && ctrl.batteryLevel !== undefined
      ? `<span class="badge badge--demo num-tabular">${swIcon('battery', 13)}${escapeHtml(ctrl.batteryLevel)}%</span>`
      : '';

  let headingText = 'No watch paired';
  let subtextText = 'Connect your Noise ColorFit Qube O2 or compatible Bluetooth heart-rate watch.';
  let subClass = 'sw-conn-sub';

  if (!browserSupported) {
    headingText = 'Browser Bluetooth unavailable';
    subtextText = 'Use Chrome or Edge over localhost or HTTPS to pair a watch.';
  } else if (isConnected) {
    headingText = ctrl.deviceName || 'Smartwatch';
    subtextText =
      ctrl.compatibility.tier === 1
        ? 'Live vitals, activity & sleep sync, and wrist alerts active.'
        : 'Standard Bluetooth heart-rate streaming active.';
  } else if (isConnecting) {
    headingText = ctrl.deviceName || 'Connecting to watch...';
    subtextText = ctrl.statusDetail || 'Establishing Bluetooth connection...';
  } else if (isReconnecting) {
    headingText = ctrl.deviceName || 'Reconnecting watch...';
    subtextText = `Restoring connection (${ctrl.reconnectAttempt} of ${ctrl.reconnectMax})...`;
  } else if (isIncompatibleWatch) {
    headingText = ctrl.deviceName || 'Unsupported watch';
    subtextText = 'This Bluetooth device does not expose heart-rate telemetry.';
    subClass = 'sw-conn-sub sw-conn-sub--warn';
  } else if (isCancelled) {
    subtextText = 'Pairing cancelled. Click Connect Watch whenever ready.';
  } else if (ctrl.lastError) {
    subtextText = ctrl.lastError;
    subClass = 'sw-conn-sub sw-conn-sub--warn';
  }

  const connectDisabled = !browserSupported || isBusy;
  const canSyncWatch = isConnected && (ctrl.hasActivityChar || ctrl.compatibility.tier === 1 || ctrl.batteryLevel !== null);

  return `
    <div class="sw-conn-strip">
      <div class="sw-conn-left">
        <div class="sw-conn-badges">
          ${statusBadgeHtml}
          <h2 class="sw-watch-name">${escapeHtml(headingText)}</h2>
          ${modeBadgeHtml}
          ${batteryBadgeHtml}
        </div>
        <p class="${subClass}">${escapeHtml(subtextText)}</p>
      </div>

      <div class="sw-conn-right">
        <div class="sw-conn-btn-row">
          ${
            isConnected || isReconnecting
              ? `<button type="button" class="btn btn--secondary btn--sm" data-sw-action="sync" ${!canSyncWatch || session.syncingAll ? 'disabled' : ''}>
                  ${session.syncingAll ? '<span class="btn-spinner" aria-hidden="true"></span>' : icon('refresh', 'ui-ico', 14)}
                  <span>Sync</span>
                </button>
                <button type="button" class="btn btn--primary btn--sm" data-sw-action="disconnect">
                  Disconnect
                </button>`
              : `<button type="button" class="btn btn--primary" data-sw-action="connect-qube" ${connectDisabled ? 'disabled' : ''}>
                  ${isConnecting ? '<span class="btn-spinner" aria-hidden="true"></span>' : swIcon('bluetooth', 15)}
                  <span>${isConnecting ? 'Connecting...' : 'Connect Watch'}</span>
                </button>`
          }
        </div>
        ${
          !isConnected && !isBusy
            ? `<button type="button" class="btn btn--tertiary btn--sm sw-picker-link" data-sw-action="connect-all" ${connectDisabled ? 'disabled' : ''}>
                Watch not listed? Show all Bluetooth devices
              </button>`
            : ''
        }
      </div>
    </div>

    ${
      !browserSupported
        ? `<div class="sw-notice-inline sw-notice-inline--info" role="status">
            ${icon('info', 'ui-ico', 15)}
            <span>Open Inochi in <strong>Chrome or Edge</strong> over HTTPS or localhost to pair a watch. Reminders and history remain usable here.</span>
          </div>`
        : isIncompatibleWatch
          ? `<div class="sw-notice-inline sw-notice-inline--warn" role="status">
              ${swIcon('alert', 15)}
              <span>Selected Bluetooth device lacks heart-rate telemetry. Keep your watch awake nearby and click Connect Watch again.</span>
            </div>`
          : ''
    }
  `;
}

export function renderLiveHeartRateCardHtml({ connected, session }) {
  const stats = computeStats(session.samples.map((s) => s.bpm));
  const hasBpm = session.latestBpm !== null;
  const isOutOfRange =
    hasBpm &&
    (session.latestBpm < session.thresholds.lowBpm || session.latestBpm > session.thresholds.highBpm);
  const canReset = session.samples.length > 0 || Boolean(session.rejectedSample);
  const isCheckingHr = session.hrMode === 'check_25s';
  const isContinuous = session.hrMode === 'continuous';
  const isStreaming = connected && session.hrMode !== 'idle';

  const activeProgressPct = isCheckingHr
    ? Math.round(((HR_CHECK_SECONDS - session.hrRemainingSec) / HR_CHECK_SECONDS) * 100)
    : 0;

  let statusCaption = 'Pair your watch to start.';
  if (isStreaming && hasBpm) {
    statusCaption = `Connected • Streaming (${formatClockTime(session.latestReadingAt)})`;
  } else if (isStreaming) {
    statusCaption = 'Connected • Streaming';
  } else if (hasBpm) {
    statusCaption = `Updated ${formatClockTime(session.latestReadingAt)}`;
  } else if (connected) {
    statusCaption = 'Connected • Choose 25s Check or Live Stream.';
  }

  return `
    <div class="sw-live-head">
      <div>
        <h2 class="card-title">Live Heart Rate</h2>
        <p class="card-subtitle">Real-time BLE pulse stream &amp; 25s check</p>
      </div>

      <div class="sw-segmented" role="group" aria-label="Heart rate measurement controls">
        <button type="button" class="btn ${isCheckingHr ? 'btn--danger' : 'btn--primary'} btn--sm" data-sw-action="check-25s" ${!connected ? 'disabled' : ''}>
          ${isCheckingHr ? `Cancel (${escapeHtml(session.hrRemainingSec)}s)` : '25s Check'}
        </button>
        <button type="button" class="btn ${isContinuous ? 'btn--teal' : 'btn--secondary'} btn--sm" data-sw-action="toggle-continuous" aria-pressed="${isContinuous ? 'true' : 'false'}" ${!connected ? 'disabled' : ''}>
          ${isContinuous ? 'Live: On' : 'Live: Off'}
        </button>
        <button type="button" class="btn btn--tertiary btn--sm" data-sw-action="reset-live" ${!canReset ? 'disabled' : ''}>
          Reset
        </button>
      </div>
    </div>

    ${
      isCheckingHr
        ? `<div class="sw-progress-panel" role="status" aria-live="polite">
            <div class="sw-progress-head">
              <span>Measuring 25s heart-rate average (${escapeHtml(session.hrCheckSamples.length)} samples)</span>
              <span class="num-tabular">${escapeHtml(session.hrRemainingSec)}s left</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" style="width:${activeProgressPct}%;"></div>
            </div>
          </div>`
        : ''
    }

    <div class="sw-bpm-hero ${isOutOfRange ? 'is-alert' : ''}">
      <div>
        <div class="sw-bpm-readout" aria-live="polite" aria-atomic="true">
          <span class="sw-bpm-number">${hasBpm ? escapeHtml(session.latestBpm) : '--'}</span>
          <span class="sw-bpm-unit">BPM</span>
        </div>
        <div class="sw-pulse-caption">
          <span class="sw-pulse-dot-wrap ${isStreaming || hasBpm ? 'is-live' : ''}" aria-hidden="true">
            <span class="sw-pulse-dot"></span>
          </span>
          <span>${escapeHtml(statusCaption)}</span>
        </div>
      </div>

      <div class="sw-stat-chips">
        <div class="sw-stat-chip">
          <div class="sw-stat-chip__label">MIN</div>
          <div class="sw-stat-chip__val">${stats.min !== null ? `${escapeHtml(stats.min)}` : '—'}</div>
        </div>
        <div class="sw-stat-chip">
          <div class="sw-stat-chip__label">AVG</div>
          <div class="sw-stat-chip__val">${stats.avg !== null ? `${escapeHtml(stats.avg)}` : '—'}</div>
        </div>
        <div class="sw-stat-chip">
          <div class="sw-stat-chip__label">MAX</div>
          <div class="sw-stat-chip__val">${stats.max !== null ? `${escapeHtml(stats.max)}` : '—'}</div>
        </div>
      </div>
    </div>

    <div class="sw-chart-box">
      ${renderSmartwatchSparklineSvg(session.samples, {
        lowThreshold: session.thresholds.lowBpm,
        highThreshold: session.thresholds.highBpm
      })}
    </div>

    ${
      session.rejectedSample
        ? `<div class="sw-noise-note" role="status">
            ${icon('info', 'ui-ico', 14)}
            <span>Ignored off-wrist reading (<span class="num-tabular">${escapeHtml(session.rejectedSample.bpm)} BPM</span> at <span class="num-tabular">${escapeHtml(formatClockTime(session.rejectedSample.ts))}</span>).</span>
          </div>`
        : ''
    }
  `;
}

export function renderSpo2CardHtml({ session }) {
  const spo2Val = session.spo2?.spo2Pct ?? null;
  const lowLimit = Number(session.thresholds?.lowSpo2) || 92;
  const listenPct = session.spo2Checking
    ? Math.round(((SPO2_CHECK_SECONDS - session.spo2RemainingSec) / SPO2_CHECK_SECONDS) * 100)
    : 0;

  const spo2Tone = session.spo2Checking
    ? 'teal'
    : spo2Val !== null && spo2Val < lowLimit
      ? 'crimson'
      : spo2Val !== null && spo2Val < 95
        ? 'amber'
        : spo2Val !== null
          ? 'emerald'
          : 'teal';
  const spo2RingLabel = session.spo2Checking
    ? `${session.spo2RemainingSec}s`
    : spo2Val !== null
      ? `${spo2Val}%`
      : '--%';
  const spo2RingPct = session.spo2Checking ? listenPct : spo2Val !== null ? spo2Val : 0;

  let spo2StatusBadge = '<span class="badge badge--demo">Ready</span>';
  if (session.spo2Checking) {
    spo2StatusBadge = '<span class="badge badge--patient">Listening...</span>';
  } else if (spo2Val !== null) {
    if (spo2Val >= 95) {
      spo2StatusBadge = '<span class="badge badge--success">Normal &ge;95%</span>';
    } else if (spo2Val >= lowLimit) {
      spo2StatusBadge = `<span class="badge badge--warning">Borderline ${escapeHtml(lowLimit)}&ndash;94%</span>`;
    } else {
      spo2StatusBadge = `<span class="badge badge--critical">Low Alert &lt;${escapeHtml(lowLimit)}%</span>`;
    }
  }

  return `
    <div class="sw-spo2-head">
      <div class="sw-spo2-title-row">
        <h2 class="card-title">Blood Oxygen (SpO2)</h2>
        ${spo2StatusBadge}
      </div>

      <div class="sw-spo2-actions" role="group" aria-label="Blood oxygen measurement controls">
        <button type="button" class="btn ${session.spo2Checking ? 'btn--danger' : 'btn--primary'} btn--sm" data-sw-action="toggle-spo2">
          ${session.spo2Checking ? `<span id="sw-spo2-stop-label">Stop (${escapeHtml(session.spo2RemainingSec)}s)</span>` : 'Measure / Listen'}
        </button>
        <button type="button"
                class="btn btn--secondary btn--sm"
                data-sw-action="toggle-spo2-manual"
                aria-expanded="${session.showSpo2ManualForm ? 'true' : 'false'}">
          Log Manually
        </button>
      </div>
    </div>

    ${
      session.spo2Checking
        ? `<div class="sw-progress-panel" role="status" aria-live="polite">
            <div class="sw-progress-head">
              <span>Measuring SpO2 — keep wrist still (or tap SpO2 on your watch)</span>
              <span id="sw-spo2-left-label" class="num-tabular">${escapeHtml(session.spo2RemainingSec)}s left</span>
            </div>
            <div class="progress-track">
              <div id="sw-spo2-progress-fill" class="progress-fill" style="width:${listenPct}%;"></div>
            </div>
          </div>`
        : ''
    }

    <div class="sw-spo2-body">
      <div class="sw-spo2-gauge">
        ${renderProgressRingSvg(spo2RingPct, { size: 92, strokeWidth: 7, label: spo2RingLabel, tone: spo2Tone })}
      </div>

      <div class="sw-spo2-info">
        <p class="sw-spo2-desc">
          Click Measure / Listen to start an SpO2 check on your watch (or tap SpO2 on your wrist), or log the reading shown manually.
        </p>
        <div class="sw-spo2-timestamp num-tabular">
          ${
            spo2Val !== null && session.spo2?.ts
              ? `Last recorded: <strong>${escapeHtml(spo2Val)}%</strong> at ${escapeHtml(formatClockTime(session.spo2.ts))}`
              : 'No SpO2 reading recorded in this session.'
          }
        </div>

        <div class="sw-spo2-range-bar" aria-label="Clinical SpO2 reference ranges">
          <span class="sw-range-chip sw-range-chip--low">&lt;${escapeHtml(lowLimit)}% Low Alert</span>
          <span class="sw-range-chip sw-range-chip--watch">${escapeHtml(lowLimit)}&ndash;94% Watch</span>
          <span class="sw-range-chip sw-range-chip--ok">95&ndash;100% Normal</span>
        </div>

        ${
          session.showSpo2ManualForm
            ? `<form id="sw-spo2-inline-form" class="sw-spo2-inline-form" novalidate>
                <div class="sw-spo2-inline-row">
                  <label class="sr-only" for="sw-spo2-manual">SpO2 percentage (70 to 100)</label>
                  <input class="field__input num-tabular sw-spo2-inline-input"
                         id="sw-spo2-manual"
                         name="spo2Manual"
                         type="number"
                         min="70"
                         max="100"
                         step="1"
                         placeholder="SpO2 % (70–100)"
                         required>
                  <button type="submit" class="btn btn--primary btn--sm">Save</button>
                  <button type="button" class="btn btn--secondary btn--sm" data-sw-action="cancel-spo2-manual">Cancel</button>
                </div>
                ${session.spo2ManualError ? `<p class="field__error" role="alert" style="margin:6px 0 0;">${escapeHtml(session.spo2ManualError)}</p>` : ''}
              </form>`
            : ''
        }
      </div>
    </div>
  `;
}

export function renderTodaySummaryCardHtml({ session }) {
  const act = session.activity;
  const steps = act?.steps ?? 0;
  const dist = act?.distanceKm ?? 0;
  const kcal = act?.caloriesKcal ?? 0;

  const sleepData = session.sleep;
  const hasSleep = Boolean(sleepData && !sleepData.empty && sleepData.totalMinutes > 0);
  const { lowBpm, highBpm, lowSpo2 } = session.thresholds;
  const sosConfig = session.sosConfig || { responseSeconds: 20, contactName: '', contactPhone: '' };
  const contactSummary =
    sosConfig.contactName || sosConfig.contactPhone
      ? [sosConfig.contactName, sosConfig.contactPhone].filter(Boolean).join(' • ')
      : 'Default Emergency (108)';

  return `
    <div class="card-header" style="margin-block-end:14px;">
      <div>
        <h2 class="card-title">Today's Summary</h2>
        <p class="card-subtitle">Activity, sleep, and vital safety alerts.</p>
      </div>
    </div>

    <div class="sw-summary-sections">
      <div class="sw-summary-block">
        <div class="sw-summary-row">
          <span class="sw-summary-label">Daily Steps</span>
          <span class="sw-summary-value num-tabular">${escapeHtml(steps.toLocaleString())} / ${escapeHtml(session.stepGoal.toLocaleString())}</span>
        </div>
        ${renderStepGoalBarSvg(steps, session.stepGoal)}
        <div class="sw-activity-meta">
          <span>${escapeHtml(dist)} km</span>
          <span>${escapeHtml(kcal)} kcal</span>
        </div>
      </div>

      <div class="sw-summary-block">
        <div class="sw-summary-row">
          <span class="sw-summary-label">Last Night's Sleep</span>
          <span style="display:inline-flex;align-items:center;gap:6px;">
            ${hasSleep ? `<span class="badge badge--evidence num-tabular">${escapeHtml(sleepData.efficiencyPct)}% Eff.</span>` : ''}
            <strong class="sw-summary-value num-tabular">${hasSleep ? escapeHtml(formatDurationMinutes(sleepData.asleepMinutes)) : 'Not synced'}</strong>
          </span>
        </div>
        ${renderSleepStackedBarHtml(sleepData)}
      </div>

      <div class="sw-summary-block sw-summary-block--alerts">
        <div class="sw-summary-row">
          <div>
            <span class="sw-summary-label" style="display:block;">Vital Safety Alerts</span>
            <span class="card-subtitle num-tabular" style="margin:2px 0 0;">
              HR &lt; ${escapeHtml(lowBpm)} or &gt; ${escapeHtml(highBpm)} BPM &bull; SpO2 &lt; ${escapeHtml(lowSpo2)}%
            </span>
          </div>
          <button type="button" class="btn btn--secondary btn--sm" data-sw-action="open-thresholds-modal">
            Edit
          </button>
        </div>

        <div class="sw-sos-config-row">
          <span class="card-subtitle" style="margin:0;">Watch Response:</span>
          <div class="sw-window-pills" role="group" aria-label="SOS response countdown duration">
            ${[15, 20, 30]
              .map(
                (sec) => `
                <button type="button"
                        class="btn btn--sm ${sosConfig.responseSeconds === sec ? 'btn--primary' : 'btn--secondary'}"
                        data-sw-action="set-sos-window"
                        data-seconds="${sec}"
                        aria-pressed="${sosConfig.responseSeconds === sec ? 'true' : 'false'}">
                  ${sec}s
                </button>`
              )
              .join('')}
          </div>
        </div>

        <div class="card-subtitle" style="margin:0;">
          Emergency Contact: <strong style="color:var(--sw-ink);">${escapeHtml(contactSummary)}</strong>
        </div>

        <div class="sw-sim-row" style="align-items:center;">
          <input type="text"
                 id="sw-test-msg-input"
                 class="field__input"
                 style="max-inline-size:220px;min-block-size:34px;padding:4px 10px;font-size:var(--text-xs);"
                 maxlength="160"
                 value="Inochi TEST"
                 aria-label="Test message or call alert text for smartwatch"
                 placeholder="Message or call text">
          <button type="button" class="btn btn--primary btn--sm" data-sw-action="test-message">
            Send Test Message
          </button>
          <button type="button" class="btn btn--secondary btn--sm" data-sw-action="test-call-alert">
            Send Test Call Alert
          </button>
          <button type="button" class="btn btn--secondary btn--sm" data-sw-action="sim-hr-spike">
            Simulate HR Spike (142 BPM)
          </button>
          <button type="button" class="btn btn--secondary btn--sm" data-sw-action="sim-hr-drop">
            Simulate Critical Drop (42 BPM)
          </button>
        </div>
      </div>
    </div>
  `;
}

export function renderReminderAlertBannerHtml({ activeAlert, wristFlickEnabled, canControlWatch }) {
  if (!activeAlert) return '';

  return `
    <div class="sw-rem-active-banner" role="status" aria-live="polite">
      <div class="sw-rem-active-head">
        <div>
          <strong style="color:var(--sw-ink);">Reminder: Take ${escapeHtml(activeAlert.medicine)}</strong>
          <div class="card-subtitle" style="margin:2px 0 0;">
            ${escapeHtml(activeAlert.instruction)} &bull; <span class="num-tabular">${escapeHtml(activeAlert.scheduledTime)}</span>
            ${activeAlert.sentToWatch ? ' &bull; Sent to watch' : ' &bull; Preview only (watch offline)'}
          </div>
        </div>
        <span class="badge badge--evidence">${escapeHtml(activeAlert.source)}</span>
      </div>

      <div class="sw-rem-active-actions">
        <button type="button" class="btn sw-btn-emerald btn--sm" data-sw-action="rem-mark-taken">
          ${icon('check', 'ui-ico', 14)}
          <span>Mark Taken</span>
        </button>
        <button type="button" class="btn btn--secondary btn--sm" data-sw-action="rem-snooze-10">
          Snooze 10m
        </button>
        <button type="button"
                class="btn btn--secondary btn--sm"
                data-sw-action="toggle-wrist-flick"
                aria-pressed="${wristFlickEnabled ? 'true' : 'false'}"
                ${!canControlWatch ? 'disabled title="Connect watch in Full Watch mode to enable wrist-flick confirmation"' : ''}>
          Wrist-Flick Confirm: ${wristFlickEnabled ? 'On' : 'Off'}
        </button>
      </div>
    </div>
  `;
}

export function renderReminderListHtml(reminders) {
  if (!reminders.length) {
    return `
      <div class="empty-state" style="padding:20px 14px;">
        <strong>No medicine reminders scheduled</strong>
        <p class="card-subtitle">Click "+ Add Reminder" to push medicine alerts to your wrist.</p>
      </div>
    `;
  }

  return `
    <div class="sw-rem-list">
      ${reminders
        .map(
          (rem) => `
          <div class="sw-rem-row">
            <div class="sw-rem-row__info">
              <span class="sw-rem-time num-tabular">${escapeHtml(rem.time)}</span>
              <div>
                <div style="font-size:var(--text-sm);font-weight:600;color:var(--sw-ink);">${escapeHtml(rem.medicine)}</div>
                <div class="card-subtitle" style="margin:0;">${escapeHtml(rem.instruction)}</div>
              </div>
            </div>
            <div class="sw-rem-row__actions">
              <button type="button" class="btn btn--secondary btn--sm" data-sw-action="send-reminder-now" data-rem-id="${escapeHtml(rem.id)}">
                Send
              </button>
              <button type="button" class="icon-btn" style="inline-size:32px;block-size:32px;" data-sw-action="delete-reminder" data-rem-id="${escapeHtml(rem.id)}" aria-label="Delete ${escapeHtml(rem.medicine)} reminder" title="Delete reminder">
                ${icon('trash', 'ui-ico', 14)}
              </button>
            </div>
          </div>
        `
        )
        .join('')}
    </div>
  `;
}

export function renderRemindersCardHtml({ session, canControlWatch }) {
  return `
    <div class="card-header" style="margin-block-end:12px;">
      <div>
        <h2 class="card-title">Wrist Medicine Alerts</h2>
        <p class="card-subtitle">Push scheduled tablet reminders to your watch.</p>
      </div>
      <button type="button" class="btn btn--secondary btn--sm" data-sw-action="toggle-rem-form" aria-expanded="${session.showReminderForm ? 'true' : 'false'}">
        ${icon('plus', 'ui-ico', 14)}
        <span>${session.showReminderForm ? 'Close' : 'Add Reminder'}</span>
      </button>
    </div>

    <div id="sw-rem-active-slot">
      ${renderReminderAlertBannerHtml({
        activeAlert: session.activeReminderAlert,
        wristFlickEnabled: session.wristFlickEnabled,
        canControlWatch
      })}
    </div>

    <div id="sw-rem-form-slot">
      ${
        session.showReminderForm
          ? `<form id="sw-rem-add-form" class="sw-rem-form" novalidate>
              <div class="sw-rem-form-grid">
                <div class="field">
                  <label class="field__label" for="sw-rem-med">Medicine</label>
                  <input class="field__input" id="sw-rem-med" name="medicine" type="text" placeholder="e.g. Paracetamol 500mg" maxlength="60" required>
                </div>
                <div class="field">
                  <label class="field__label" for="sw-rem-time">Time</label>
                  <input class="field__input num-tabular" id="sw-rem-time" name="time" type="time" value="09:00" required>
                </div>
                <div class="field">
                  <label class="field__label" for="sw-rem-inst">Timing</label>
                  <select class="field__select" id="sw-rem-inst" name="instruction">
                    <option value="After Food">After Food</option>
                    <option value="Before Food">Before Food</option>
                    <option value="Bedtime">Bedtime</option>
                  </select>
                </div>
              </div>
              ${session.reminderFormError ? `<p class="field__error" role="alert">${escapeHtml(session.reminderFormError)}</p>` : ''}
              <div style="display:flex;justify-content:flex-end;">
                <button type="submit" class="btn btn--primary btn--sm">Save Reminder</button>
              </div>
            </form>`
          : ''
      }
    </div>

    <div id="sw-rem-list-slot">${renderReminderListHtml(session.reminders)}</div>
  `;
}

export function renderHistoryCardHtml({ session }) {
  const isVitals = session.historyTab === 'vitals';
  const rows = isVitals ? session.history : session.medLog;

  return `
    <div class="sw-history-head">
      <div class="tab-bar" role="tablist" aria-label="Smartwatch history" style="border-block-end:0;padding-block-end:0;">
        <button type="button" role="tab" aria-selected="${isVitals ? 'true' : 'false'}" class="tab-btn ${isVitals ? 'is-active' : ''}" data-sw-action="switch-history-tab" data-tab="vitals">
          Vital Readings (<span class="num-tabular">${escapeHtml(session.history.length)}</span>)
        </button>
        <button type="button" role="tab" aria-selected="${!isVitals ? 'true' : 'false'}" class="tab-btn ${!isVitals ? 'is-active' : ''}" data-sw-action="switch-history-tab" data-tab="medications">
          Medication Log (<span class="num-tabular">${escapeHtml(session.medLog.length)}</span>)
        </button>
      </div>

      <button type="button" class="btn btn--secondary btn--sm" data-sw-action="request-clear-history" ${rows.length === 0 ? 'disabled' : ''}>
        ${icon('trash', 'ui-ico', 14)}
        <span>Clear</span>
      </button>
    </div>

    ${
      session.confirmClearHistory && rows.length > 0
        ? `<div class="sw-confirm-bar" role="status">
            <span>Clear all <strong class="num-tabular">${escapeHtml(rows.length)}</strong> ${isVitals ? 'vital readings' : 'medication log entries'}?</span>
            <div style="display:flex;gap:8px;">
              <button type="button" class="btn btn--danger btn--sm" data-sw-action="confirm-clear-history">Confirm Clear</button>
              <button type="button" class="btn btn--secondary btn--sm" data-sw-action="cancel-clear-history">Cancel</button>
            </div>
          </div>`
        : ''
    }

    ${
      rows.length === 0
        ? `<div class="empty-state" style="padding:22px 14px;">
            ${icon('history', 'ui-ico', 20)}
            <div>
              <strong>${isVitals ? 'No vital readings saved yet' : 'No medication confirmations yet'}</strong>
              <p class="card-subtitle">${isVitals ? 'Completed HR and SpO2 checks appear here.' : 'Send a watch reminder and mark it Taken or Snoozed.'}</p>
            </div>
          </div>`
        : isVitals
          ? `<div class="data-table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th scope="col">Time</th>
                    <th scope="col">Mode</th>
                    <th scope="col">Heart Rate</th>
                    <th scope="col">SpO2</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  ${rows
                    .map((row) => {
                      const hrCell =
                        row.avgBpm !== null && row.avgBpm !== undefined
                          ? `<strong class="num-tabular">${escapeHtml(row.avgBpm)} BPM</strong> <span class="card-subtitle">(${escapeHtml(row.minBpm)}–${escapeHtml(row.maxBpm)})</span>`
                          : '—';
                      const spo2Cell =
                        row.spo2Pct !== null && row.spo2Pct !== undefined
                          ? `<strong class="num-tabular">${escapeHtml(row.spo2Pct)}%</strong>`
                          : '—';
                      const statusText = String(row.status || 'Normal');
                      const badgeCls =
                        statusText === 'Normal' || statusText.startsWith('Confirmed OK')
                          ? 'badge--success'
                          : statusText === 'Borderline'
                            ? 'badge--warning'
                            : 'badge--critical';
                      return `
                        <tr>
                          <td class="num-tabular">${escapeHtml(formatHistoryTimestamp(row.recordedAt))}</td>
                          <td>${escapeHtml(row.mode)}</td>
                          <td>${hrCell}</td>
                          <td>${spo2Cell}</td>
                          <td><span class="badge ${badgeCls}">${escapeHtml(row.status)}</span></td>
                        </tr>
                      `;
                    })
                    .join('')}
                </tbody>
              </table>
            </div>`
          : `<div class="data-table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th scope="col">Sent</th>
                    <th scope="col">Medicine</th>
                    <th scope="col">Confirmed</th>
                    <th scope="col">Method</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  ${rows
                    .map((row) => {
                      const badgeCls =
                        row.status === 'Taken'
                          ? 'badge--success'
                          : row.status === 'Snoozed'
                            ? 'badge--warning'
                            : 'badge--critical';
                      return `
                        <tr>
                          <td class="num-tabular">${escapeHtml(formatHistoryTimestamp(row.sentAt))}</td>
                          <td><strong>${escapeHtml(row.medicine)}</strong> <span class="card-subtitle">&bull; ${escapeHtml(row.instruction || '')}</span></td>
                          <td class="num-tabular">${escapeHtml(formatHistoryTimestamp(row.confirmedAt))}</td>
                          <td>${escapeHtml(row.method)}</td>
                          <td><span class="badge ${badgeCls}">${escapeHtml(row.status)}</span></td>
                        </tr>
                      `;
                    })
                    .join('')}
                </tbody>
              </table>
            </div>`
    }
  `;
}

export function renderThresholdsModalBodyHtml({ thresholds, sosConfig = {}, errorText = '' }) {
  const sec = Number(sosConfig.responseSeconds) || 20;
  return `
    <form id="sw-thresholds-modal-form" class="sw-modal-form" novalidate>
      <p class="card-subtitle" style="margin:0;">Watch triggers Dead-Man's Switch SOS alert after 3 out-of-range HR samples or SpO2 below limit.</p>
      <div class="sw-modal-grid-3">
        <div class="field">
          <label class="field__label" for="sw-low-threshold">Low HR (BPM)</label>
          <input class="field__input num-tabular" id="sw-low-threshold" name="lowBpm" type="number" min="35" max="220" step="1" value="${escapeHtml(thresholds.lowBpm)}" required>
        </div>
        <div class="field">
          <label class="field__label" for="sw-high-threshold">High HR (BPM)</label>
          <input class="field__input num-tabular" id="sw-high-threshold" name="highBpm" type="number" min="35" max="220" step="1" value="${escapeHtml(thresholds.highBpm)}" required>
        </div>
        <div class="field">
          <label class="field__label" for="sw-low-spo2">Low SpO2 (%)</label>
          <input class="field__input num-tabular" id="sw-low-spo2" name="lowSpo2" type="number" min="70" max="99" step="1" value="${escapeHtml(thresholds.lowSpo2)}" required>
        </div>
      </div>

      <div class="sw-modal-grid-3">
        <div class="field">
          <label class="field__label" for="sw-sos-window">SOS Window</label>
          <select class="field__select num-tabular" id="sw-sos-window" name="responseSeconds">
            <option value="15" ${sec === 15 ? 'selected' : ''}>15 seconds</option>
            <option value="20" ${sec === 20 ? 'selected' : ''}>20 seconds</option>
            <option value="30" ${sec === 30 ? 'selected' : ''}>30 seconds</option>
          </select>
        </div>
        <div class="field">
          <label class="field__label" for="sw-sos-contact-name">Contact Name (Opt.)</label>
          <input class="field__input" id="sw-sos-contact-name" name="contactName" type="text" maxlength="60" placeholder="e.g. Meera Sharma" value="${escapeHtml(sosConfig.contactName || '')}">
        </div>
        <div class="field">
          <label class="field__label" for="sw-sos-contact-phone">Contact Phone (Opt.)</label>
          <input class="field__input num-tabular" id="sw-sos-contact-phone" name="contactPhone" type="tel" maxlength="30" placeholder="e.g. +91 90000 00043" value="${escapeHtml(sosConfig.contactPhone || '')}">
        </div>
      </div>

      ${errorText ? `<p id="sw-threshold-modal-error" class="field__error" role="alert">${escapeHtml(errorText)}</p>` : '<p id="sw-threshold-modal-error" class="field__error" role="alert" hidden></p>'}
      <div class="sw-modal-actions">
        <button type="button" class="btn btn--secondary btn--sm" data-modal-close>Cancel</button>
        <button type="submit" class="btn btn--primary btn--sm">Save Settings</button>
      </div>
    </form>
  `;
}

export function renderPacketLogBodyHtml(packetLog = []) {
  const list = Array.isArray(packetLog) ? packetLog : [];
  if (!list.length) {
    return `
      <div class="sw-packet-toolbar">
        <span class="card-subtitle" style="margin:0;">No TX/RX packets captured yet.</span>
        <button type="button" class="btn btn--secondary btn--sm" data-sw-action="copy-packet-log">Copy Log</button>
      </div>
      <div class="sw-packet-empty">
        Pair the watch and send an alert or tap RED button on the watch.
      </div>
    `;
  }

  return `
    <div class="sw-packet-toolbar">
      <span class="card-subtitle" style="margin:0;">Showing last <strong class="num-tabular">${escapeHtml(list.length)}</strong> frames (newest first)</span>
      <div style="display:flex;gap:6px;">
        <button type="button" class="btn btn--secondary btn--sm" data-sw-action="copy-packet-log">Copy Log</button>
        <button type="button" class="btn btn--secondary btn--sm" data-sw-action="clear-packet-log">Clear Log</button>
      </div>
    </div>
    <div class="sw-packet-list" role="log" aria-live="polite">
      ${list
        .map(
          (pkt) => `
          <div class="sw-packet-row">
            <span class="sw-pkt-dir ${pkt.dir === 'TX' ? 'sw-pkt-dir--tx' : 'sw-pkt-dir--rx'}">${escapeHtml(pkt.dir)}</span>
            <span class="card-subtitle num-tabular" style="margin:0;">${escapeHtml(formatClockTime(pkt.ts))}</span>
            <span class="sw-pkt-note">${escapeHtml(pkt.note || 'BLE')}</span>
            <code class="sw-pkt-hex">${escapeHtml(String(pkt.hex || '').toLowerCase())}</code>
          </div>
        `
        )
        .join('')}
    </div>
  `;
}

export function renderSmartwatchShellHtml({ ctrl, connected, browserSupported, canControlWatch, session, packetLog = [] }) {
  return `
    <div class="sw-shell">
      <header class="sw-header-row">
        <div class="sw-title-group">
          <span class="sw-head-badge" aria-hidden="true">${swIcon('watch', 19)}</span>
          <div>
            <h1 class="page-hero-title">Smartwatch</h1>
            <p class="card-subtitle">Live Bluetooth vitals, daily summary, and wrist medicine alerts.</p>
          </div>
        </div>
      </header>

      <div id="sw-alert-slot">${renderAlertBannerHtml(session)}</div>

      <section class="sw-card" id="sw-connection-slot" aria-label="Smartwatch connection">
        ${renderConnectionBarHtml({ ctrl, browserSupported, session })}
      </section>

      <div class="sw-bento-main">
        <div class="sw-left-stack">
          <section class="sw-card" id="sw-live-slot" aria-label="Live heart rate">
            ${renderLiveHeartRateCardHtml({ connected, session })}
          </section>

          <section class="sw-card" id="sw-spo2-slot" aria-label="Blood oxygen (SpO2)">
            ${renderSpo2CardHtml({ session })}
          </section>
        </div>

        <section class="sw-card sw-card-stretch" id="sw-summary-slot" aria-label="Today's watch summary">
          ${renderTodaySummaryCardHtml({ session })}
        </section>
      </div>

      <div class="sw-bento-secondary">
        <section class="sw-card sw-card-stretch" id="sw-reminders-slot" aria-label="Wrist medicine alerts">
          ${renderRemindersCardHtml({ session, canControlWatch })}
        </section>

        <section class="sw-card sw-card-stretch" id="sw-history-slot" aria-label="Vitals and medication history">
          ${renderHistoryCardHtml({ session })}
        </section>
      </div>

      <details id="sw-packet-log-drawer" class="sw-packet-drawer">
        <summary class="sw-packet-summary">
          <span>Packet Log (Dev)</span>
          <span id="sw-packet-count-badge" class="badge badge--demo num-tabular">${escapeHtml(packetLog.length)} frames</span>
        </summary>
        <div id="sw-packet-log-slot" class="sw-packet-body">
          ${renderPacketLogBodyHtml(packetLog)}
        </div>
      </details>

      <p class="sw-footnote">Wellness notice: Device-stored tracking only — not for clinical diagnosis or emergency monitoring.</p>
    </div>
  `;
}
