/**
 * Smartwatch Connectivity — Minimalist Clinical & Patient-Focused Bento Dashboard
 * Supports Noise ColorFit Qube O2 (MOYOUNG-V2) and standard BLE HR monitors.
 */

import { showToast } from '../utils/dom.js';
import { store } from '../services/store.js';
import { apiClient } from '../services/apiClient.js';
import { openModal, closeModal } from '../components/Modal.js';
import { QubeWatchController, classifySpo2Status } from './QubeWatchController.js?v=23';
import {
  DEFAULT_SAFETY_THRESHOLDS,
  DEFAULT_SOS_CONFIG,
  DEFAULT_WATCH_METRICS,
  addTabletReminderOnBackend,
  appendMedicationLogOnBackend,
  clearLegacySmartwatchStorage,
  clearMedicationLogOnBackend,
  clearWatchHistoryOnBackend,
  deleteTabletReminderOnBackend,
  loadSmartwatchStateFromBackend,
  saveSmartwatchSettingsToBackend,
  saveWatchMetricsToBackend,
  saveWatchSessionToBackend
} from './smartwatchStorage.js';
import {
  HR_CHECK_SECONDS,
  SPO2_CHECK_SECONDS,
  computeStats,
  renderAlertBannerHtml,
  renderConnectionBarHtml,
  renderHistoryCardHtml,
  renderLiveHeartRateCardHtml,
  renderPacketLogBodyHtml,
  renderReminderAlertBannerHtml,
  renderReminderListHtml,
  renderRemindersCardHtml,
  renderSmartwatchShellHtml,
  renderSpo2CardHtml,
  renderThresholdsModalBodyHtml,
  renderTodaySummaryCardHtml
} from './smartwatchViews.js?v=22';

const MAX_SPARKLINE_SAMPLES = 60;

export function ensureSmartwatchStyles() {
  if (typeof document === 'undefined') return;
  if (document.getElementById('subrosa-smartwatch-styles')) return;
  const link = document.createElement('link');
  link.id = 'subrosa-smartwatch-styles';
  link.rel = 'stylesheet';
  link.href = './src/smartwatch/smartwatch.css?v=20';
  document.head.appendChild(link);
}

ensureSmartwatchStyles();
clearLegacySmartwatchStorage();

function hasBrowserBluetoothSupport() {
  const secureContext = typeof window === 'undefined' ? true : Boolean(window.isSecureContext);
  const supported =
    typeof navigator !== 'undefined' &&
    Boolean(navigator.bluetooth) &&
    typeof navigator.bluetooth.requestDevice === 'function';
  return supported && secureContext;
}

const watchController = new QubeWatchController();

const session = {
  loadedPatientId: null,
  loadingState: false,

  samples: [],
  continuousSamples: [],
  latestBpm: null,
  latestReadingAt: null,
  rejectedSample: null,

  hrMode: 'idle', // 'idle' | 'check_25s' | 'continuous'
  hrRemainingSec: HR_CHECK_SECONDS,
  hrCheckSamples: [],
  hrTimerId: null,

  spo2Checking: false,
  spo2RemainingSec: SPO2_CHECK_SECONDS,
  spo2TimerId: null,
  showSpo2ManualForm: false,
  spo2ManualError: '',
  spo2: DEFAULT_WATCH_METRICS.spo2,

  activity: DEFAULT_WATCH_METRICS.activity,
  stepGoal: DEFAULT_WATCH_METRICS.stepGoal,
  sleep: DEFAULT_WATCH_METRICS.sleep,
  syncingAll: false,

  thresholds: { ...DEFAULT_SAFETY_THRESHOLDS },
  sosConfig: { ...DEFAULT_SOS_CONFIG },
  abnormalStreak: 0,
  sos: {
    phase: 'idle', // 'idle' | 'pending' | 'escalated'
    source: null,
    reason: '',
    value: null,
    unit: 'BPM',
    triggeredAt: null,
    escalatedAt: null,
    totalSec: 20,
    remainingSec: 20,
    timerId: null,
    resolutionTimerId: null,
    resolution: null,
    webhookStatus: 'idle',
    unverifiedContactsSkipped: 0,
    contactDisplay: '',
    contactPhone: '',
    muted: false
  },

  reminders: [],
  showReminderForm: false,
  reminderFormError: '',
  activeReminderAlert: null,
  wristFlickEnabled: false,
  schedulerTimerId: null,
  lastScheduledMinuteKey: '',
  snoozeTimers: new Map(),

  historyTab: 'vitals',
  confirmClearHistory: false,
  pickerCancelled: false,
  history: [],
  medLog: []
};

let activeRoot = null;
let controllerSubscribed = false;
let lastControllerStatus = watchController.getState().status;

function resetSessionForAccount(patientId = null) {
  session.loadedPatientId = patientId;
  session.spo2 = null;
  session.activity = null;
  session.sleep = null;
  session.stepGoal = DEFAULT_WATCH_METRICS.stepGoal;
  session.thresholds = { ...DEFAULT_SAFETY_THRESHOLDS };
  session.sosConfig = { ...DEFAULT_SOS_CONFIG };
  session.reminders = [];
  session.history = [];
  session.medLog = [];
  session.activeReminderAlert = null;
  session.abnormalStreak = 0;
  session.confirmClearHistory = false;
}

async function hydrateSmartwatchFromBackend({ force = false } = {}) {
  const s = store.getState();
  const pid = s.patientId || null;
  if (!s.backendOnline || !s.authToken || !pid) {
    resetSessionForAccount(null);
    return;
  }
  if (!force && session.loadedPatientId === pid) return;
  if (session.loadedPatientId && session.loadedPatientId !== pid) {
    resetSessionForAccount(null);
  }
  if (session.loadingState) return;
  session.loadingState = true;
  try {
    const data = await loadSmartwatchStateFromBackend();
    session.loadedPatientId = data.patient_id || pid;
    session.history = Array.isArray(data.history) ? data.history : [];
    session.reminders = Array.isArray(data.reminders) ? data.reminders : [];
    session.medLog = Array.isArray(data.medLog) ? data.medLog : [];
    if (data.thresholds) session.thresholds = data.thresholds;
    if (data.sosConfig) session.sosConfig = data.sosConfig;
    if (data.metrics) {
      session.activity = data.metrics.activity || null;
      session.sleep = data.metrics.sleep || null;
      session.spo2 = data.metrics.spo2 || null;
      session.stepGoal = data.metrics.stepGoal || DEFAULT_WATCH_METRICS.stepGoal;
    }
    syncDynamicSlotsAfterStateChange();
    syncRemindersCard();
    syncHistorySlot();
  } catch (err) {
    showToast(`Failed to load smartwatch data: ${err?.message || 'server error'}`);
  } finally {
    session.loadingState = false;
  }
}

function getSlot(id) {
  return activeRoot ? activeRoot.querySelector(`#${id}`) : null;
}

function syncAlertSlot() {
  const slot = getSlot('sw-alert-slot');
  if (slot) slot.innerHTML = renderAlertBannerHtml(session);
}

function syncConnectionSlot() {
  const slot = getSlot('sw-connection-slot');
  if (!slot) return;
  slot.innerHTML = renderConnectionBarHtml({
    ctrl: watchController.getState(),
    browserSupported: hasBrowserBluetoothSupport(),
    session
  });
}

function syncLiveSlot() {
  const slot = getSlot('sw-live-slot');
  if (!slot) return;
  slot.innerHTML = renderLiveHeartRateCardHtml({
    connected: watchController.isConnected(),
    session
  });
}

function syncSpo2Slot() {
  const slot = getSlot('sw-spo2-slot');
  if (!slot) return;
  slot.innerHTML = renderSpo2CardHtml({ session });
}

function syncSpo2CountdownInPlace() {
  const slot = getSlot('sw-spo2-slot');
  const stopLabel = slot?.querySelector('#sw-spo2-stop-label');
  const leftLabel = slot?.querySelector('#sw-spo2-left-label');
  const fill = slot?.querySelector('#sw-spo2-progress-fill');
  if (!stopLabel || !leftLabel || !fill) {
    syncSpo2Slot();
    return;
  }
  const pct = Math.max(0, Math.min(100, Math.round(((SPO2_CHECK_SECONDS - session.spo2RemainingSec) / SPO2_CHECK_SECONDS) * 100)));
  stopLabel.textContent = `Stop (${session.spo2RemainingSec}s)`;
  leftLabel.textContent = `${session.spo2RemainingSec}s left`;
  fill.style.width = `${pct}%`;
  const ringText = slot.querySelector('.sw-ring-text');
  if (ringText) ringText.textContent = `${session.spo2RemainingSec}s`;
  const ringFill = slot.querySelector('.sw-ring-fill');
  if (ringFill) {
    const circumference = Number(ringFill.getAttribute('stroke-dasharray')) || 0;
    if (circumference > 0) {
      ringFill.setAttribute('stroke-dashoffset', (circumference - (pct / 100) * circumference).toFixed(2));
    }
  }
}

function syncSummarySlot() {
  const slot = getSlot('sw-summary-slot');
  if (slot) slot.innerHTML = renderTodaySummaryCardHtml({ session });
}

function syncReminderActiveSlot() {
  const slot = getSlot('sw-rem-active-slot');
  if (!slot) return;
  slot.innerHTML = renderReminderAlertBannerHtml({
    activeAlert: session.activeReminderAlert,
    wristFlickEnabled: session.wristFlickEnabled,
    canControlWatch: watchController.canControlWatch()
  });
}

function syncReminderListSlot() {
  const slot = getSlot('sw-rem-list-slot');
  if (slot) slot.innerHTML = renderReminderListHtml(session.reminders);
}

function syncRemindersCard() {
  const slot = getSlot('sw-reminders-slot');
  if (!slot) return;
  slot.innerHTML = renderRemindersCardHtml({
    session,
    canControlWatch: watchController.canControlWatch()
  });
}

function syncHistorySlot() {
  const slot = getSlot('sw-history-slot');
  if (slot) slot.innerHTML = renderHistoryCardHtml({ session });
}

function syncPacketLogSlot(packetLog = watchController.getPacketLog()) {
  const list = Array.isArray(packetLog) ? packetLog : [];
  const slot = getSlot('sw-packet-log-slot');
  if (slot) slot.innerHTML = renderPacketLogBodyHtml(list);
  const badge = getSlot('sw-packet-count-badge');
  if (badge) badge.textContent = `${list.length} frames`;
}

function syncDynamicSlotsAfterStateChange() {
  syncConnectionSlot();
  syncLiveSlot();
  syncSpo2Slot();
  syncAlertSlot();
  syncSummarySlot();
  syncReminderActiveSlot();
}

function clearHrTimer() {
  if (session.hrTimerId) {
    clearInterval(session.hrTimerId);
    session.hrTimerId = null;
  }
}

function clearSpo2Timer() {
  if (session.spo2TimerId) {
    clearInterval(session.spo2TimerId);
    session.spo2TimerId = null;
  }
}

function ensureControllerSubscriptions() {
  if (controllerSubscribed) return;
  controllerSubscribed = true;

  watchController.subscribeState((ctrlState) => {
    const prevStatus = lastControllerStatus;
    lastControllerStatus = ctrlState.status;

    if (ctrlState.status === 'connecting' || ctrlState.status === 'connected') {
      session.pickerCancelled = false;
    } else if (
      ctrlState.status === 'disconnected' &&
      ctrlState.statusDetail === 'Bluetooth device selection cancelled.'
    ) {
      session.pickerCancelled = true;
    }

    if (ctrlState.status === 'disconnected' || ctrlState.status === 'unsupported') {
      if (session.hrMode !== 'idle') {
        clearHrTimer();
        session.hrMode = 'idle';
        session.hrRemainingSec = HR_CHECK_SECONDS;
        session.hrCheckSamples = [];
      }
      if (session.spo2Checking) {
        clearSpo2Timer();
        session.spo2Checking = false;
        session.spo2RemainingSec = SPO2_CHECK_SECONDS;
      }
      session.syncingAll = false;
    } else if (
      prevStatus === 'reconnecting' &&
      ctrlState.status === 'connected' &&
      session.hrMode !== 'idle' &&
      watchController.canControlWatch()
    ) {
      watchController.startLiveHeartRate().catch(() => {});
    }

    syncDynamicSlotsAfterStateChange();
  });

  watchController.subscribeHeartRate(({ bpm, ts }) => {
    ingestValidHrReading(bpm, ts);
  });

  watchController.subscribeRejectedHeartRate(({ bpm, ts }) => {
    session.rejectedSample = { bpm, ts };
    syncLiveSlot();
  });

  watchController.subscribeActivity((activity) => {
    session.activity = activity;
    saveWatchMetricsToBackend({ activity }).catch((err) => {
      showToast(`Failed to save activity data: ${err?.message || 'server error'}`);
    });
    syncSummarySlot();
  });

  watchController.subscribeSpo2(({ spo2Pct, status, ts }) => {
    ingestSpo2Reading(spo2Pct, status, ts);
  });

  watchController.subscribeSleep((sleepData) => {
    session.sleep = sleepData;
    saveWatchMetricsToBackend({ sleep: session.sleep }).catch((err) => {
      showToast(`Failed to save sleep data: ${err?.message || 'server error'}`);
    });
    syncSummarySlot();
  });

  watchController.subscribeWristFlick(() => {
    if (session.activeReminderAlert && session.wristFlickEnabled) {
      confirmActiveReminder({ method: 'Taken (Watch Gesture)' });
    }
  });

  watchController.subscribeWatchAck((rawHex) => {
    if (session.sos.phase === 'pending') {
      resolveSosSafe({ viaWatch: true, rawHex });
    } else {
      showToast('Watch Red button pressed (fe ea 20 06 67 03).');
    }
  });

  watchController.subscribePackets((packets) => {
    syncPacketLogSlot(packets);
  });
}

function ensureSchedulerRunning() {
  if (session.schedulerTimerId || typeof setInterval === 'undefined') return;
  session.schedulerTimerId = setInterval(() => {
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, '0');
    const mm = String(now.getMinutes()).padStart(2, '0');
    const hhmm = `${hh}:${mm}`;
    const minuteKey = `${now.toISOString().slice(0, 10)} ${hhmm}`;
    if (minuteKey === session.lastScheduledMinuteKey) return;

    const match = session.reminders.find((r) => r.enabled !== false && r.time === hhmm);
    if (match) {
      session.lastScheduledMinuteKey = minuteKey;
      dispatchReminderToWatch(match, { source: 'Scheduled' });
    }
  }, 15000);
  if (typeof session.schedulerTimerId?.unref === 'function') {
    session.schedulerTimerId.unref();
  }
}

function classifyOverallStatus({ avgBpm = null, spo2Pct = null }) {
  if (spo2Pct !== null && spo2Pct !== undefined) {
    if (spo2Pct < session.thresholds.lowSpo2) return 'Alert';
    if (spo2Pct < 95) return 'Borderline';
  }
  if (avgBpm !== null && avgBpm !== undefined) {
    if (avgBpm < session.thresholds.lowBpm || avgBpm > session.thresholds.highBpm) {
      return 'Alert';
    }
  }
  return 'Normal';
}

function saveVitalSessionEntry({
  mode,
  avgBpm = null,
  minBpm = null,
  maxBpm = null,
  spo2Pct = null,
  status = null,
  signalQuality = 'Smartwatch BLE',
  notes = ''
}) {
  const computedStatus = status || classifyOverallStatus({ avgBpm, spo2Pct });
  const recordedAt = new Date().toISOString();
  const optimistic = {
    id: `sw-pending-${Date.now()}`,
    recordedAt,
    mode,
    avgBpm,
    minBpm,
    maxBpm,
    spo2Pct,
    status: computedStatus
  };
  session.history = [optimistic, ...session.history].slice(0, 50);
  syncHistorySlot();
  saveWatchSessionToBackend({
    recordedAt,
    mode,
    avgBpm,
    minBpm,
    maxBpm,
    spo2Pct,
    status: computedStatus,
    signalQuality,
    notes
  })
    .then((res) => {
      if (res?.session) {
        session.history = session.history.map((item) => (item.id === optimistic.id ? res.session : item));
        syncHistorySlot();
      }
    })
    .catch((err) => {
      session.history = session.history.filter((item) => item.id !== optimistic.id);
      syncHistorySlot();
      showToast(`Failed to save watch session to database: ${err?.message || 'server error'}`);
    });
}

const sosAudioState = {
  ctx: null,
  intervalId: null
};

function stopSosAudioChime() {
  if (sosAudioState.intervalId) {
    clearInterval(sosAudioState.intervalId);
    sosAudioState.intervalId = null;
  }
  if (sosAudioState.ctx) {
    try {
      sosAudioState.ctx.close().catch(() => {});
    } catch {
      // ignore AudioContext close errors
    }
    sosAudioState.ctx = null;
  }
}

function playSosPulseTone(ctx) {
  if (!ctx || ctx.state === 'closed') return;
  try {
    if (ctx.state === 'suspended' && typeof ctx.resume === 'function') {
      ctx.resume().catch(() => {});
    }
    const now = ctx.currentTime;
    const tones = [
      { freq: 880, offset: 0, dur: 0.16 },
      { freq: 660, offset: 0.2, dur: 0.18 }
    ];
    for (const t of tones) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(t.freq, now + t.offset);
      gain.gain.setValueAtTime(0.001, now + t.offset);
      gain.gain.exponentialRampToValueAtTime(0.14, now + t.offset + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + t.offset + t.dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + t.offset);
      osc.stop(now + t.offset + t.dur + 0.02);
    }
  } catch {
    // ignore browser audio restriction errors
  }
}

function startSosAudioChime() {
  if (session.sos.muted || typeof window === 'undefined') return;
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return;

  stopSosAudioChime();
  try {
    const ctx = new AudioCtx();
    sosAudioState.ctx = ctx;
    playSosPulseTone(ctx);
    sosAudioState.intervalId = setInterval(() => {
      playSosPulseTone(sosAudioState.ctx);
    }, 1800);
    if (typeof sosAudioState.intervalId?.unref === 'function') {
      sosAudioState.intervalId.unref();
    }
  } catch {
    stopSosAudioChime();
  }
}

function clearSosCountdownTimer() {
  if (session.sos.timerId) {
    clearInterval(session.sos.timerId);
    session.sos.timerId = null;
  }
}

function clearSosResolutionTimer() {
  if (session.sos.resolutionTimerId) {
    clearTimeout(session.sos.resolutionTimerId);
    session.sos.resolutionTimerId = null;
  }
}

function getPatientSosContext() {
  const st = store?.getState?.() || {};
  const patientName = st.fullProfile?.identity?.full_name || st.patient?.fullName || 'Inochi Patient';
  const cfg = session.sosConfig || {};
  const customName = String(cfg.contactName || '').trim();
  const customPhone = String(cfg.contactPhone || '').trim();
  const fallbackRaw = String(st.patient?.emergencyContact || '').trim();

  if (customName || customPhone) {
    return {
      patientName,
      contactDisplay: [customName, customPhone].filter(Boolean).join(' — '),
      contactPhone: customPhone || '108'
    };
  }

  if (fallbackRaw) {
    const phoneMatch = fallbackRaw.match(/(\+?\d[\d\s-]{2,}\d)/);
    return {
      patientName,
      contactDisplay: fallbackRaw,
      contactPhone: phoneMatch ? phoneMatch[1].replace(/\s+/g, '') : '108'
    };
  }

  return {
    patientName,
    contactDisplay: 'Emergency Services (108)',
    contactPhone: '108'
  };
}

async function dispatchSosWebhook(payload) {
  try {
    const note = [
      payload?.reason || 'Smartwatch vital alert',
      payload?.value !== undefined && payload?.value !== null ? `${payload.value} ${payload.unit || ''}`.trim() : ''
    ]
      .filter(Boolean)
      .join(' — ')
      .slice(0, 240);
    const res = await apiClient.triggerSos({
      location_status: 'unavailable',
      note
    });
    if (session.sos.phase === 'escalated') {
      const skipped = Number(res?.summary?.unverified_contacts_skipped) || 0;
      session.sos.unverifiedContactsSkipped = skipped;
      const deliveredCount = Array.isArray(res?.delivery_results) ? res.delivery_results.length : 0;
      if (res?.provider_configured && deliveredCount > 0) {
        session.sos.webhookStatus = 'sent';
      } else if (!res?.provider_configured) {
        session.sos.webhookStatus = 'provider_not_configured';
      } else {
        session.sos.webhookStatus = 'no_verified_contacts';
      }
      syncAlertSlot();
    }
    return true;
  } catch (err) {
    if (session.sos.phase === 'escalated') {
      session.sos.webhookStatus = 'failed';
      syncAlertSlot();
    }
    showToast(`Failed to record SOS event: ${err?.message || 'server error'}`);
    return false;
  }
}

function escalateSosNoResponse() {
  clearSosCountdownTimer();
  const { patientName, contactDisplay, contactPhone } = getPatientSosContext();
  const escalatedAt = Date.now();
  const bpmVal = session.sos.unit === 'BPM' ? session.sos.value : session.latestBpm;

  session.sos.phase = 'escalated';
  session.sos.escalatedAt = escalatedAt;
  session.sos.remainingSec = 0;
  session.sos.webhookStatus = 'sending';
  session.sos.contactDisplay = contactDisplay;
  session.sos.contactPhone = contactPhone;

  if (activeRoot) {
    startSosAudioChime();
  }

  if (watchController.canControlWatch()) {
    watchController.sendWatchNotification('SOS SENT TO EMERGENCY CONTACT', 0x01).catch((err) => {
      showToast(`Watch SOS message failed: ${err?.message || 'BLE write error'}`);
    });
    watchController.vibrate().catch((err) => {
      showToast(`Watch SOS vibration failed: ${err?.message || 'BLE write error'}`);
    });
  } else {
    showToast('SOS escalated on screen — watch control is offline.');
  }

  saveVitalSessionEntry({
    mode: 'Dead-Man Switch SOS',
    avgBpm: bpmVal,
    spo2Pct: session.sos.unit === '%' ? session.sos.value : session.spo2?.spo2Pct ?? null,
    status: 'SOS Triggered (No Response)',
    signalQuality: 'SOS Auto-Escalation',
    notes: `${session.sos.reason} — Escalated after ${session.sos.totalSec}s`
  });

  syncAlertSlot();
  showToast('SOS TRIGGERED — Escalating to emergency contact.', 'error');

  dispatchSosWebhook({
    patient_name: patientName,
    bpm: bpmVal,
    reason: session.sos.reason,
    emergency_contact: contactDisplay,
    status: 'SOS_NO_WATCH_RESPONSE',
    timestamp: new Date(escalatedAt).toISOString()
  });
}

function resolveSosSafe({ viaWatch = false } = {}) {
  if (session.sos.phase !== 'pending') return;
  clearSosCountdownTimer();
  clearSosResolutionTimer();
  stopSosAudioChime();

  const statusLabel = viaWatch ? 'Confirmed OK (Watch Button)' : 'Confirmed OK (Web)';
  const bannerMsg = viaWatch
    ? 'SOS Cancelled — Confirmed OK via Watch Red Button'
    : 'SOS Cancelled — Confirmed OK via Web';

  saveVitalSessionEntry({
    mode: 'Vital SOS Check',
    avgBpm: session.sos.unit === 'BPM' ? session.sos.value : session.latestBpm,
    spo2Pct: session.sos.unit === '%' ? session.sos.value : session.spo2?.spo2Pct ?? null,
    status: statusLabel,
    signalQuality: viaWatch ? 'Qube O2 Red Button ACK' : 'On-Screen Confirmation',
    notes: `${session.sos.reason} — ${statusLabel}`
  });

  session.abnormalStreak = 0;
  session.sos = {
    ...session.sos,
    phase: 'idle',
    source: null,
    reason: '',
    value: null,
    triggeredAt: null,
    escalatedAt: null,
    remainingSec: session.sosConfig.responseSeconds || 20,
    timerId: null,
    webhookStatus: 'idle',
    muted: false,
    resolution: { message: bannerMsg, at: Date.now() }
  };

  session.sos.resolutionTimerId = setTimeout(() => {
    session.sos.resolution = null;
    session.sos.resolutionTimerId = null;
    syncAlertSlot();
  }, 8000);
  if (typeof session.sos.resolutionTimerId?.unref === 'function') {
    session.sos.resolutionTimerId.unref();
  }

  syncAlertSlot();
  showToast(bannerMsg);
}

function acknowledgeAndResetSos() {
  clearSosCountdownTimer();
  clearSosResolutionTimer();
  stopSosAudioChime();

  session.abnormalStreak = 0;
  session.sos = {
    ...session.sos,
    phase: 'idle',
    source: null,
    reason: '',
    value: null,
    triggeredAt: null,
    escalatedAt: null,
    remainingSec: session.sosConfig.responseSeconds || 20,
    timerId: null,
    resolutionTimerId: null,
    resolution: null,
    webhookStatus: 'idle',
    muted: false
  };

  syncAlertSlot();
  showToast('SOS alert acknowledged and reset.');
}

function startSosPendingFlow({ source, reason, value, unit = 'BPM', callAlertText, bpmForDemo = null }) {
  if (session.sos.phase !== 'idle') {
    showToast('An SOS alert is already active — cancel or acknowledge it first.');
    return;
  }
  clearSosCountdownTimer();
  clearSosResolutionTimer();

  const now = Date.now();
  if (bpmForDemo !== null) {
    session.latestBpm = bpmForDemo;
    session.latestReadingAt = now;
    session.rejectedSample = null;
    session.samples = [...session.samples, { bpm: bpmForDemo, ts: now }].slice(-MAX_SPARKLINE_SAMPLES);
    syncLiveSlot();
  }

  const totalSec = Number(session.sosConfig.responseSeconds) || 20;
  session.sos = {
    ...session.sos,
    phase: 'pending',
    source,
    reason,
    value,
    unit,
    triggeredAt: now,
    escalatedAt: null,
    totalSec,
    remainingSec: totalSec,
    timerId: null,
    resolution: null,
    webhookStatus: 'idle',
    muted: false
  };

  if (watchController.canControlWatch()) {
    watchController.sendCallAlert(callAlertText).catch((err) => {
      watchController.vibrate().catch(() => {});
      showToast(`Watch call alert failed (${err?.message || 'BLE write error'}); sent vibration fallback.`);
    });
  } else {
    showToast('Alert active on screen — connect your watch in Full Watch mode for wrist alerts.');
  }

  session.sos.timerId = setInterval(() => {
    session.sos.remainingSec -= 1;
    if (session.sos.remainingSec <= 0) {
      escalateSosNoResponse();
    } else {
      syncAlertSlot();
    }
  }, 1000);
  if (typeof session.sos.timerId?.unref === 'function') {
    session.sos.timerId.unref();
  }

  syncAlertSlot();
}

function evaluateSafetyForHrSample(bpm, ts) {
  const { lowBpm, highBpm } = session.thresholds;
  const isLow = bpm < lowBpm;
  const isHigh = bpm > highBpm;

  if (!isLow && !isHigh) {
    session.abnormalStreak = 0;
    return;
  }

  session.abnormalStreak += 1;
  if (session.abnormalStreak >= 3) {
    const reason = isLow ? `Heart rate below ${lowBpm} BPM` : `Heart rate above ${highBpm} BPM`;
    const callText = isLow ? `LOW HR ${bpm}! RED` : `HR ${bpm}! TAP RED`;
    startSosPendingFlow({ source: 'hr', reason, value: bpm, unit: 'BPM', callAlertText: callText });
  }
}

function ingestValidHrReading(bpm, ts = Date.now()) {
  session.latestBpm = bpm;
  session.latestReadingAt = ts;
  session.rejectedSample = null;
  session.samples = [...session.samples, { bpm, ts }].slice(-MAX_SPARKLINE_SAMPLES);

  if (session.hrMode === 'check_25s') {
    session.hrCheckSamples.push(bpm);
  } else if (session.hrMode === 'continuous') {
    session.continuousSamples.push(bpm);
  }

  evaluateSafetyForHrSample(bpm, ts);
  syncLiveSlot();
  syncAlertSlot();
}

function ingestSpo2Reading(spo2Pct, statusText, ts = Date.now(), { isManual = false } = {}) {
  const pct = Math.round(Number(spo2Pct));
  if (!Number.isFinite(pct) || pct < 70 || pct > 100) return;

  const status = statusText || classifySpo2Status(pct);
  session.spo2 = { spo2Pct: pct, status, ts };
  saveWatchMetricsToBackend({ spo2: session.spo2 }).catch((err) => {
    showToast(`Failed to save SpO2 snapshot: ${err?.message || 'server error'}`);
  });

  if (pct < session.thresholds.lowSpo2) {
    startSosPendingFlow({
      source: 'spo2',
      reason: `SpO2 fell below ${session.thresholds.lowSpo2}%`,
      value: pct,
      unit: '%',
      callAlertText: `LOW SPO2 ${pct}% RED`
    });
  }

  if (session.spo2Checking) {
    clearSpo2Timer();
    session.spo2Checking = false;
    session.spo2RemainingSec = SPO2_CHECK_SECONDS;
    if (watchController.canControlWatch()) {
      watchController.stopSpo2().catch(() => {});
    }
  }
  session.showSpo2ManualForm = false;
  session.spo2ManualError = '';

  if (!isManual) {
    showToast(`SpO2 reading captured: ${pct}%`);
  }

  saveVitalSessionEntry({
    mode: isManual ? 'SpO2 (Manual)' : 'SpO2 Spot Check',
    avgBpm: null,
    spo2Pct: pct,
    status: classifyOverallStatus({ spo2Pct: pct }),
    signalQuality: isManual ? 'Watch Display Manual Entry' : 'Smartwatch BLE SpO2',
    notes: isManual ? 'Logged manually from smartwatch display' : 'Captured from MOYOUNG-V2 telemetry'
  });

  syncSpo2Slot();
  syncAlertSlot();
}

async function handleConnect({ showAllDevices = false } = {}) {
  session.pickerCancelled = false;
  syncConnectionSlot();
  const res = await watchController.connect({ showAllDevices });
  if (res?.ok && watchController.canControlWatch()) {
    watchController.syncSleep().catch(() => {});
  }
}

async function handleDisconnect() {
  clearHrTimer();
  clearSpo2Timer();
  session.hrMode = 'idle';
  session.hrRemainingSec = HR_CHECK_SECONDS;
  session.hrCheckSamples = [];
  session.continuousSamples = [];
  session.spo2Checking = false;
  session.spo2RemainingSec = SPO2_CHECK_SECONDS;
  await watchController.disconnectCleanly({ reason: 'user' });
  syncDynamicSlotsAfterStateChange();
}

async function handleSync() {
  if (!watchController.isConnected() || session.syncingAll) return;
  session.syncingAll = true;
  syncConnectionSlot();

  try {
    const tasks = [watchController.readBattery().catch(() => null)];
    if (watchController.getState().hasActivityChar) {
      tasks.push(watchController.readActivity().catch(() => null));
    }
    if (watchController.canControlWatch()) {
      tasks.push(watchController.syncSleep().catch(() => null));
    }
    await Promise.all(tasks);
    showToast('Synced battery, activity, and sleep data.');
  } finally {
    session.syncingAll = false;
    syncConnectionSlot();
    syncSummarySlot();
  }
}

function finishCheck25s() {
  clearHrTimer();
  session.hrMode = 'idle';
  session.hrRemainingSec = HR_CHECK_SECONDS;
  if (watchController.canControlWatch()) {
    watchController.stopHeartRate().catch(() => {});
  }

  const vals = session.hrCheckSamples.slice();
  session.hrCheckSamples = [];

  if (vals.length > 0) {
    const { min, avg, max } = computeStats(vals);
    saveVitalSessionEntry({
      mode: '25s HR Check',
      avgBpm: avg,
      minBpm: min,
      maxBpm: max,
      spo2Pct: session.spo2?.spo2Pct ?? null,
      signalQuality: 'Smartwatch 25s Check',
      notes: `25s HR check (${vals.length} samples)`
    });
    showToast(`25s Check complete: Avg ${avg} BPM (${min}–${max})`);
  } else {
    showToast('25s Check finished without wrist readings. Tighten watch strap and retry.', 'warning');
  }
  syncLiveSlot();
}

function startOrCancelCheck25s() {
  if (session.hrMode === 'check_25s') {
    clearHrTimer();
    session.hrMode = 'idle';
    session.hrRemainingSec = HR_CHECK_SECONDS;
    session.hrCheckSamples = [];
    if (watchController.canControlWatch()) {
      watchController.stopHeartRate().catch(() => {});
    }
    syncLiveSlot();
    return;
  }

  if (!watchController.isConnected()) {
    showToast('Pair your smartwatch first.', 'error');
    return;
  }

  clearHrTimer();
  session.hrMode = 'check_25s';
  session.hrRemainingSec = HR_CHECK_SECONDS;
  session.hrCheckSamples = [];
  session.continuousSamples = [];
  session.rejectedSample = null;

  if (watchController.canControlWatch()) {
    watchController.startLiveHeartRate().catch(() => {});
  }

  session.hrTimerId = setInterval(() => {
    session.hrRemainingSec -= 1;
    if (session.hrRemainingSec <= 0) {
      finishCheck25s();
    } else {
      syncLiveSlot();
    }
  }, 1000);

  syncLiveSlot();
}

function stopContinuousMonitor({ saveSession = true } = {}) {
  clearHrTimer();
  session.hrMode = 'idle';
  if (watchController.canControlWatch()) {
    watchController.stopHeartRate().catch(() => {});
  }

  const vals = session.continuousSamples.slice();
  session.continuousSamples = [];

  if (saveSession && vals.length > 0) {
    const { min, avg, max } = computeStats(vals);
    saveVitalSessionEntry({
      mode: 'Live Stream',
      avgBpm: avg,
      minBpm: min,
      maxBpm: max,
      signalQuality: 'Smartwatch Live Stream',
      notes: `Continuous HR stream (${vals.length} samples)`
    });
    showToast(`Saved live stream: Avg ${avg} BPM`);
  }
  syncLiveSlot();
}

function toggleContinuousMonitor() {
  if (session.hrMode === 'continuous') {
    stopContinuousMonitor({ saveSession: true });
    return;
  }
  if (!watchController.isConnected()) {
    showToast('Pair your smartwatch first.', 'error');
    return;
  }

  clearHrTimer();
  session.hrMode = 'continuous';
  session.hrRemainingSec = HR_CHECK_SECONDS;
  session.hrCheckSamples = [];
  session.continuousSamples = [];
  session.rejectedSample = null;

  if (watchController.canControlWatch()) {
    watchController.startLiveHeartRate().catch(() => {});
  }
  syncLiveSlot();
}

function stopSpo2Check({ silent = false } = {}) {
  clearSpo2Timer();
  session.spo2Checking = false;
  session.spo2RemainingSec = SPO2_CHECK_SECONDS;
  if (watchController.canControlWatch()) {
    watchController.stopSpo2().catch(() => {});
  }
  if (!silent) {
    showToast('No SpO2 packet received from watch. Check Packet Log (Dev) or log the screen value manually.', 'warning');
  }
  syncSpo2Slot();
}

async function toggleSpo2Check() {
  if (session.spo2Checking) {
    stopSpo2Check({ silent: true });
    return;
  }

  if (!watchController.isConnected()) {
    showToast('Pair your smartwatch first to measure SpO2, or click Log Manually to record a reading.', 'warning');
    return;
  }

  if (!watchController.canControlWatch() && !watchController.getState().hasNotifyChar) {
    showToast('This watch does not expose MOYOUNG-V2 SpO2 telemetry. Use Log Manually to record your reading.', 'warning');
    return;
  }

  clearSpo2Timer();
  session.spo2Checking = true;
  session.spo2RemainingSec = SPO2_CHECK_SECONDS;

  // Free the shared optical PPG sensor if a live HR session is running
  if (session.hrMode !== 'idle') {
    clearHrTimer();
    session.hrMode = 'idle';
    session.hrRemainingSec = HR_CHECK_SECONDS;
    session.hrCheckSamples = [];
    session.continuousSamples = [];
    syncLiveSlot();
    if (watchController.canControlWatch()) {
      await watchController.stopHeartRate().catch(() => {});
      if (!session.spo2Checking) return;
    }
  }

  session.spo2TimerId = setInterval(() => {
    session.spo2RemainingSec -= 1;
    if (session.spo2RemainingSec <= 0) {
      stopSpo2Check({ silent: false });
    } else {
      syncSpo2CountdownInPlace();
    }
  }, 1000);
  syncSpo2Slot();

  if (watchController.canControlWatch()) {
    try {
      const res = await watchController.startSpo2();
      if (!session.spo2Checking) return;
      if (res?.triggered) {
        showToast('SpO2 measurement started on watch — keep wrist still (up to 60s).');
      }
    } catch (err) {
      if (!session.spo2Checking) return;
      clearSpo2Timer();
      session.spo2Checking = false;
      session.spo2RemainingSec = SPO2_CHECK_SECONDS;
      syncSpo2Slot();
      showToast(`Failed to start SpO2 on watch: ${err?.message || 'BLE write error'}. Use Log Manually as fallback.`, 'error');
    }
  } else {
    showToast('Listening for SpO2 — tap SpO2 on your watch to capture the reading.');
  }
}

function resetLiveVitals() {
  clearHrTimer();
  if (session.hrMode !== 'idle' && watchController.canControlWatch()) {
    watchController.stopHeartRate().catch(() => {});
  }

  session.hrMode = 'idle';
  session.hrRemainingSec = HR_CHECK_SECONDS;
  session.hrCheckSamples = [];
  session.continuousSamples = [];
  session.samples = [];
  session.latestBpm = null;
  session.latestReadingAt = null;
  session.rejectedSample = null;
  session.abnormalStreak = 0;

  syncLiveSlot();
}

async function dispatchReminderToWatch(rem, { source = 'Manual' } = {}) {
  let sentToWatch = false;
  let sendError = '';
  const canControl = watchController.canControlWatch();
  if (canControl) {
    try {
      await watchController.sendWatchNotification(`Take ${rem.medicine} (${rem.instruction})`, 0x01);
      sentToWatch = true;
    } catch (err) {
      sentToWatch = false;
      sendError = err?.message || 'BLE write error';
      watchController.vibrate().catch(() => {});
    }
  }

  session.activeReminderAlert = {
    id: rem.id,
    medicine: rem.medicine,
    instruction: rem.instruction,
    scheduledTime: rem.time,
    source,
    sentAt: new Date().toISOString(),
    sentToWatch
  };
  syncReminderActiveSlot();

  showToast(
    sentToWatch
      ? `Sent "${rem.medicine}" reminder to watch.`
      : canControl
        ? `Reminder notification failed (${sendError}); sent vibration fallback.`
        : `Reminder ready on screen: ${rem.medicine} (connect watch to send to wrist).`
  );
}

function confirmActiveReminder({ method = 'Taken (On Screen)' } = {}) {
  const active = session.activeReminderAlert;
  if (!active) return;

  const existingTimer = session.snoozeTimers.get(active.id);
  if (existingTimer) {
    clearTimeout(existingTimer);
    session.snoozeTimers.delete(active.id);
  }

  const confirmedAt = new Date().toISOString();
  const statusLabel = method.startsWith('Snoozed') ? 'Snoozed' : 'Taken';
  const optimistic = {
    id: `med-pending-${Date.now()}`,
    reminderId: active.id || '',
    sentAt: active.sentAt,
    medicine: active.medicine,
    instruction: active.instruction,
    confirmedAt,
    method,
    status: statusLabel
  };
  session.medLog = [optimistic, ...session.medLog].slice(0, 50);

  appendMedicationLogOnBackend({
    reminderId: active.id || '',
    sentAt: active.sentAt,
    medicine: active.medicine,
    instruction: active.instruction,
    confirmedAt,
    method,
    status: statusLabel
  })
    .then((medLog) => {
      session.medLog = medLog;
      syncHistorySlot();
    })
    .catch((err) => {
      session.medLog = session.medLog.filter((item) => item.id !== optimistic.id);
      syncHistorySlot();
      showToast(`Failed to save medication log: ${err?.message || 'server error'}`);
    });

  session.activeReminderAlert = null;
  syncReminderActiveSlot();
  syncHistorySlot();
  showToast(`${active.medicine}: ${method}`);
}

function snoozeActiveReminder10m() {
  const active = session.activeReminderAlert;
  if (!active) return;

  const targetRem = session.reminders.find((r) => r.id === active.id) || {
    id: active.id,
    medicine: active.medicine,
    instruction: active.instruction,
    time: active.scheduledTime
  };

  confirmActiveReminder({ method: 'Snoozed 10m' });

  const tid = setTimeout(() => {
    session.snoozeTimers.delete(targetRem.id);
    dispatchReminderToWatch(targetRem, { source: 'Snoozed' });
  }, 10 * 60 * 1000);
  session.snoozeTimers.set(targetRem.id, tid);
}

function validateThresholdInputs(lowRaw, highRaw, spo2Raw) {
  const low = Number(lowRaw);
  const high = Number(highRaw);
  const lowSpo2 = Number(spo2Raw);

  if (!Number.isFinite(low) || !Number.isFinite(high) || !Number.isFinite(lowSpo2)) {
    return { ok: false, error: 'All safety limits must be valid numbers.' };
  }
  if (low < 35 || low > 220 || high < 35 || high > 220) {
    return { ok: false, error: 'Heart rate limits must stay between 35 and 220 BPM.' };
  }
  if (Math.round(low) >= Math.round(high)) {
    return { ok: false, error: 'Low HR limit must be lower than High HR limit.' };
  }
  if (lowSpo2 < 70 || lowSpo2 > 99) {
    return { ok: false, error: 'Low SpO2 threshold must be between 70% and 99%.' };
  }
  return { ok: true, low: Math.round(low), high: Math.round(high), lowSpo2: Math.round(lowSpo2) };
}

function openThresholdsModal() {
  openModal({
    title: 'Vital Safety Alerts & SOS Settings',
    bodyHtml: renderThresholdsModalBodyHtml({
      thresholds: session.thresholds,
      sosConfig: session.sosConfig
    })
  });

  const form = document.getElementById('sw-thresholds-modal-form');
  const lowInput = document.getElementById('sw-low-threshold');
  const highInput = document.getElementById('sw-high-threshold');
  const spo2Input = document.getElementById('sw-low-spo2');
  const windowSelect = document.getElementById('sw-sos-window');
  const nameInput = document.getElementById('sw-sos-contact-name');
  const phoneInput = document.getElementById('sw-sos-contact-phone');
  const errorEl = document.getElementById('sw-threshold-modal-error');
  if (!form || !lowInput || !highInput || !spo2Input) return;

  lowInput.focus();
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const validation = validateThresholdInputs(lowInput.value, highInput.value, spo2Input.value);
    if (!validation.ok) {
      if (errorEl) {
        errorEl.textContent = validation.error;
        errorEl.hidden = false;
      }
      return;
    }

    const nextThresholds = {
      lowBpm: validation.low,
      highBpm: validation.high,
      lowSpo2: validation.lowSpo2
    };
    const nextSosConfig = {
      responseSeconds: windowSelect ? Number(windowSelect.value) : session.sosConfig.responseSeconds,
      contactName: nameInput ? nameInput.value : '',
      contactPhone: phoneInput ? phoneInput.value : ''
    };
    try {
      const saved = await saveSmartwatchSettingsToBackend({
        thresholds: nextThresholds,
        sosConfig: nextSosConfig
      });
      if (saved?.thresholds) session.thresholds = saved.thresholds;
      if (saved?.sosConfig) session.sosConfig = saved.sosConfig;
      session.abnormalStreak = 0;

      syncSummarySlot();
      syncLiveSlot();
      syncSpo2Slot();
      syncAlertSlot();
      closeModal();
      showToast('Vital safety alerts and SOS settings saved.');
    } catch (err) {
      if (errorEl) {
        errorEl.textContent = err?.message || 'Failed to save settings.';
        errorEl.hidden = false;
      }
    }
  });
}

export function getWatchStatusSnapshot() {
  const s = watchController.getState();
  return {
    status: s.status,
    deviceName: s.deviceName,
    batteryLevel: s.batteryLevel,
    tier: s.compatibility?.tier ?? 3,
    modeLabel: s.compatibility?.label || 'Disconnected'
  };
}

export function subscribeWatchStatus(listener) {
  if (typeof listener !== 'function') return () => {};
  return watchController.subscribeState(() => {
    listener(getWatchStatusSnapshot());
  });
}

export function renderSmartwatchPage() {
  ensureSmartwatchStyles();
  ensureControllerSubscriptions();
  ensureSchedulerRunning();

  return renderSmartwatchShellHtml({
    ctrl: watchController.getState(),
    connected: watchController.isConnected(),
    browserSupported: hasBrowserBluetoothSupport(),
    canControlWatch: watchController.canControlWatch(),
    session,
    packetLog: watchController.getPacketLog()
  });
}

export function bindSmartwatchPage(root) {
  ensureSmartwatchStyles();
  ensureControllerSubscriptions();
  ensureSchedulerRunning();

  const shell = root.querySelector('.sw-shell') || root;
  activeRoot = shell;
  hydrateSmartwatchFromBackend();

  shell.addEventListener('click', (event) => {
    const actionEl = event.target.closest('[data-sw-action]');
    if (!actionEl) return;
    const action = actionEl.dataset.swAction;

    switch (action) {
      case 'connect-qube':
        handleConnect({ showAllDevices: false });
        break;
      case 'connect-all':
        handleConnect({ showAllDevices: true });
        break;
      case 'disconnect':
        handleDisconnect();
        break;
      case 'sync':
        handleSync();
        break;
      case 'cancel-sos':
        resolveSosSafe({ viaWatch: false });
        break;
      case 'toggle-sos-mute':
        session.sos.muted = !session.sos.muted;
        if (session.sos.muted) {
          stopSosAudioChime();
        } else if (session.sos.phase === 'escalated') {
          if (activeRoot) {
    startSosAudioChime();
  }
        }
        syncAlertSlot();
        break;
      case 'ack-sos':
        acknowledgeAndResetSos();
        break;
      case 'dismiss-sos-resolution':
        clearSosResolutionTimer();
        session.sos.resolution = null;
        syncAlertSlot();
        break;
      case 'set-sos-window': {
        const nextSec = Number(actionEl.dataset.seconds);
        saveSmartwatchSettingsToBackend({ sosConfig: { ...session.sosConfig, responseSeconds: nextSec } })
          .then((saved) => {
            if (saved?.sosConfig) session.sosConfig = saved.sosConfig;
            syncSummarySlot();
            showToast(`Watch SOS window set to ${session.sosConfig.responseSeconds}s.`);
          })
          .catch((err) => {
            showToast(`Failed to save SOS window: ${err?.message || 'server error'}`);
          });
        break;
      }
      case 'sim-hr-spike':
        startSosPendingFlow({
          source: 'demo_spike',
          reason: 'Simulated HR Spike (> 120 BPM)',
          value: 142,
          unit: 'BPM',
          callAlertText: 'HR 142! RED',
          bpmForDemo: 142
        });
        break;
      case 'sim-hr-drop':
        startSosPendingFlow({
          source: 'demo_drop',
          reason: 'Simulated Critical Drop (< 50 BPM)',
          value: 42,
          unit: 'BPM',
          callAlertText: 'LOW HR 42!',
          bpmForDemo: 42
        });
        break;
      case 'test-message': {
        if (!watchController.isConnected()) {
          showToast('Connect your smartwatch first to send a test message.', 'warning');
          break;
        }
        if (!watchController.canControlWatch()) {
          showToast('Connected watch does not support MOYOUNG-V2 notifications (0xFEEA/0xFEE2).', 'warning');
          break;
        }
        const msgInput = shell.querySelector('#sw-test-msg-input');
        const text = (msgInput?.value || '').trim() || 'Inochi Test Message';
        watchController
          .sendWatchNotification(text, 0x01)
          .then(() => showToast(`Test message sent to watch: "${text.slice(0, 40)}" (0x41 / 0x01).`))
          .catch((err) => showToast(`Failed to send test message: ${err?.message || 'watch control channel unavailable'}`, 'error'));
        break;
      }
      case 'test-call-alert': {
        if (!watchController.isConnected()) {
          showToast('Connect your smartwatch first to send a test call alert.', 'warning');
          break;
        }
        if (!watchController.canControlWatch()) {
          showToast('Connected watch does not support MOYOUNG-V2 call alerts (0xFEEA/0xFEE2).', 'warning');
          break;
        }
        const msgInput = shell.querySelector('#sw-test-msg-input');
        const text = (msgInput?.value || '').trim() || 'Inochi TEST';
        watchController
          .sendCallAlert(text)
          .then(() => showToast(`Test call alert sent to watch: "${text.toUpperCase().slice(0, 16)}" (0x41 / 0x00).`))
          .catch((err) => showToast(`Failed to send test call alert: ${err?.message || 'watch control channel unavailable'}`, 'error'));
        break;
      }
      case 'clear-packet-log':
        watchController.clearPacketLog();
        break;
      case 'copy-packet-log': {
        const text = watchController.getDiagnosticsText();
        if (navigator?.clipboard?.writeText) {
          navigator.clipboard
            .writeText(text)
            .then(() => showToast('Copied watch BLE diagnostics & packet log.'))
            .catch(() => showToast('Unable to access clipboard — copy manually from Packet Log.'));
        } else {
          showToast('Clipboard API unavailable — select and copy from Packet Log.');
        }
        break;
      }
      case 'check-25s':
        startOrCancelCheck25s();
        break;
      case 'toggle-continuous':
        toggleContinuousMonitor();
        break;
      case 'toggle-spo2':
        toggleSpo2Check();
        break;
      case 'toggle-spo2-manual':
        session.showSpo2ManualForm = !session.showSpo2ManualForm;
        session.spo2ManualError = '';
        syncSpo2Slot();
        if (session.showSpo2ManualForm) {
          shell.querySelector('#sw-spo2-manual')?.focus();
        }
        break;
      case 'cancel-spo2-manual':
        session.showSpo2ManualForm = false;
        session.spo2ManualError = '';
        syncSpo2Slot();
        break;
      case 'reset-live':
        resetLiveVitals();
        break;
      case 'open-thresholds-modal':
        openThresholdsModal();
        break;
      case 'toggle-rem-form':
        session.showReminderForm = !session.showReminderForm;
        session.reminderFormError = '';
        syncRemindersCard();
        break;
      case 'send-reminder-now': {
        const rem = session.reminders.find((r) => r.id === actionEl.dataset.remId);
        if (rem) dispatchReminderToWatch(rem, { source: 'Manual' });
        break;
      }
      case 'delete-reminder': {
        const remId = actionEl.dataset.remId;
        deleteTabletReminderOnBackend(remId)
          .then((reminders) => {
            session.reminders = reminders;
            syncReminderListSlot();
            showToast('Reminder removed.');
          })
          .catch((err) => {
            showToast(`Failed to delete reminder: ${err?.message || 'server error'}`);
          });
        break;
      }
      case 'rem-mark-taken':
        confirmActiveReminder({ method: 'Taken (On Screen)' });
        break;
      case 'rem-snooze-10':
        snoozeActiveReminder10m();
        break;
      case 'toggle-wrist-flick':
        session.wristFlickEnabled = !session.wristFlickEnabled;
        watchController.armWristFlickConfirm(session.wristFlickEnabled).catch(() => {});
        syncReminderActiveSlot();
        break;
      case 'switch-history-tab':
        session.historyTab = actionEl.dataset.tab === 'medications' ? 'medications' : 'vitals';
        session.confirmClearHistory = false;
        syncHistorySlot();
        break;
      case 'request-clear-history':
        session.confirmClearHistory = true;
        syncHistorySlot();
        break;
      case 'confirm-clear-history': {
        const op =
          session.historyTab === 'vitals'
            ? clearWatchHistoryOnBackend().then((list) => {
                session.history = list;
              })
            : clearMedicationLogOnBackend().then((list) => {
                session.medLog = list;
              });
        op.then(() => {
          session.confirmClearHistory = false;
          syncHistorySlot();
          showToast('History cleared.');
        }).catch((err) => {
          session.confirmClearHistory = false;
          syncHistorySlot();
          showToast(`Failed to clear history: ${err?.message || 'server error'}`);
        });
        break;
      }
      case 'cancel-clear-history':
        session.confirmClearHistory = false;
        syncHistorySlot();
        break;
      default:
        break;
    }
  });

  shell.addEventListener('submit', async (event) => {
    const spo2Form = event.target.closest('#sw-spo2-inline-form');
    if (spo2Form) {
      event.preventDefault();
      const input = spo2Form.querySelector('#sw-spo2-manual');
      const val = Number(input?.value);
      if (!Number.isFinite(val) || val < 70 || val > 100) {
        session.spo2ManualError = 'Enter a valid SpO2 between 70 and 100%.';
        syncSpo2Slot();
        shell.querySelector('#sw-spo2-manual')?.focus();
        return;
      }

      const rounded = Math.round(val);
      session.showSpo2ManualForm = false;
      session.spo2ManualError = '';
      ingestSpo2Reading(rounded, classifySpo2Status(rounded), Date.now(), { isManual: true });
      showToast(`Logged watch SpO2: ${rounded}%`);
      return;
    }

    const remForm = event.target.closest('#sw-rem-add-form');
    if (!remForm) return;
    event.preventDefault();

    const med = remForm.querySelector('#sw-rem-med')?.value?.trim() || '';
    const time = remForm.querySelector('#sw-rem-time')?.value?.trim() || '';
    const inst = remForm.querySelector('#sw-rem-inst')?.value || 'After Food';

    if (!med) {
      session.reminderFormError = 'Enter a medicine name (e.g. Paracetamol 500mg).';
      syncRemindersCard();
      return;
    }
    if (!/^\d{2}:\d{2}$/.test(time)) {
      session.reminderFormError = 'Select a valid time (HH:MM).';
      syncRemindersCard();
      return;
    }

    try {
      session.reminders = await addTabletReminderOnBackend({ medicine: med, time, instruction: inst });
      session.showReminderForm = false;
      session.reminderFormError = '';
      syncRemindersCard();
      showToast(`Added reminder: ${med} at ${time}`);
    } catch (err) {
      session.reminderFormError = err?.message || 'Failed to save reminder.';
      syncRemindersCard();
    }
  });
}

export function cleanupSmartwatchPage() {
  if (session.hrMode === 'check_25s') {
    clearHrTimer();
    session.hrMode = 'idle';
    session.hrRemainingSec = HR_CHECK_SECONDS;
    session.hrCheckSamples = [];
    if (watchController.canControlWatch()) {
      watchController.stopHeartRate().catch(() => {});
    }
  }
  if (session.spo2Checking) {
    clearSpo2Timer();
    session.spo2Checking = false;
    session.spo2RemainingSec = SPO2_CHECK_SECONDS;
    if (watchController.canControlWatch()) {
      watchController.stopSpo2().catch(() => {});
    }
  }
  clearSosResolutionTimer();
  stopSosAudioChime();
  session.confirmClearHistory = false;
  activeRoot = null;
}
