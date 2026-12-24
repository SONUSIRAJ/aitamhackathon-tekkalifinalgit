/**
 * SQLite-backed persistence helpers for Smartwatch Connectivity.
 * All data is stored per authenticated patient_id through /api/smartwatch/*.
 * Legacy browser localStorage keys are cleared so data never leaks across accounts.
 */

import { apiClient } from '../services/apiClient.js';

const LEGACY_KEYS = [
  'subrosa_smartwatch_history_v1',
  'subrosa_smartwatch_thresholds_v1',
  'subrosa_smartwatch_reminders_v1',
  'subrosa_smartwatch_med_log_v1',
  'subrosa_smartwatch_metrics_v1',
  'subrosa_smartwatch_sos_config_v1'
];

const ALLOWED_SOS_WINDOWS = Object.freeze([15, 20, 30]);

export const DEFAULT_SOS_CONFIG = Object.freeze({
  responseSeconds: 20,
  contactName: '',
  contactPhone: ''
});

export const DEFAULT_SAFETY_THRESHOLDS = Object.freeze({
  lowBpm: 50,
  highBpm: 120,
  lowSpo2: 92
});

export const DEFAULT_WATCH_METRICS = Object.freeze({
  activity: null,
  sleep: null,
  spo2: null,
  stepGoal: 8000
});

export function clearLegacySmartwatchStorage() {
  try {
    if (typeof localStorage === 'undefined') return;
    for (const key of LEGACY_KEYS) {
      localStorage.removeItem(key);
    }
  } catch {
    // ignore storage errors
  }
}

export function normalizeSafetyThresholds(input = {}) {
  let low = Math.round(Number(input.lowBpm));
  let high = Math.round(Number(input.highBpm));
  let lowSpo2 = Math.round(Number(input.lowSpo2));

  if (!Number.isFinite(low)) low = DEFAULT_SAFETY_THRESHOLDS.lowBpm;
  if (!Number.isFinite(high)) high = DEFAULT_SAFETY_THRESHOLDS.highBpm;
  if (!Number.isFinite(lowSpo2)) lowSpo2 = DEFAULT_SAFETY_THRESHOLDS.lowSpo2;

  low = Math.min(219, Math.max(35, low));
  high = Math.min(220, Math.max(36, high));
  lowSpo2 = Math.min(99, Math.max(70, lowSpo2));

  if (low >= high) {
    if (low + 10 <= 220) {
      high = low + 10;
    } else {
      low = Math.max(35, high - 10);
    }
  }

  return { lowBpm: low, highBpm: high, lowSpo2 };
}

export function normalizeSosConfig(input = {}) {
  const secNum = Math.round(Number(input.responseSeconds));
  const responseSeconds = ALLOWED_SOS_WINDOWS.includes(secNum) ? secNum : DEFAULT_SOS_CONFIG.responseSeconds;
  return {
    responseSeconds,
    contactName: String(input.contactName || '').trim().slice(0, 60),
    contactPhone: String(input.contactPhone || '').trim().slice(0, 30)
  };
}

export async function loadSmartwatchStateFromBackend() {
  clearLegacySmartwatchStorage();
  return apiClient.fetchSmartwatchState();
}

export async function saveWatchSessionToBackend({
  recordedAt,
  mode,
  avgBpm = null,
  minBpm = null,
  maxBpm = null,
  spo2Pct = null,
  status = 'normal',
  signalQuality = 'Smartwatch BLE',
  notes = ''
}) {
  return apiClient.saveSmartwatchSession({
    recorded_at: recordedAt || new Date().toISOString(),
    mode: String(mode || 'watch').slice(0, 60),
    avg_bpm: avgBpm !== null ? Math.round(Number(avgBpm)) : null,
    min_bpm: minBpm !== null ? Math.round(Number(minBpm)) : null,
    max_bpm: maxBpm !== null ? Math.round(Number(maxBpm)) : null,
    spo2_pct: spo2Pct !== null ? Math.round(Number(spo2Pct)) : null,
    status: String(status || 'normal').slice(0, 40),
    signal_quality: String(signalQuality || 'Smartwatch BLE').slice(0, 60),
    notes: String(notes || '').slice(0, 300)
  });
}

export async function clearWatchHistoryOnBackend() {
  const res = await apiClient.clearSmartwatchSessions();
  return res.history || [];
}

export async function saveSmartwatchSettingsToBackend({ thresholds, sosConfig, stepGoal } = {}) {
  const payload = {};
  if (thresholds) {
    const t = normalizeSafetyThresholds(thresholds);
    payload.low_bpm = t.lowBpm;
    payload.high_bpm = t.highBpm;
    payload.low_spo2 = t.lowSpo2;
  }
  if (sosConfig) {
    const s = normalizeSosConfig(sosConfig);
    payload.sos_response_seconds = s.responseSeconds;
    payload.sos_contact_name = s.contactName;
    payload.sos_contact_phone = s.contactPhone;
  }
  if (stepGoal !== undefined && Number.isFinite(Number(stepGoal))) {
    payload.step_goal = Math.round(Number(stepGoal));
  }
  return apiClient.updateSmartwatchSettings(payload);
}

export async function saveWatchMetricsToBackend(patch = {}) {
  const payload = {};
  if (patch.activity !== undefined) payload.activity = patch.activity;
  if (patch.sleep !== undefined) payload.sleep = patch.sleep;
  if (patch.spo2 !== undefined) payload.spo2 = patch.spo2;
  if (patch.stepGoal !== undefined) payload.step_goal = Math.round(Number(patch.stepGoal));
  return apiClient.updateSmartwatchMetrics(payload);
}

export async function addTabletReminderOnBackend({ medicine, time, instruction }) {
  const res = await apiClient.createSmartwatchReminder({
    medicine: String(medicine || '').trim(),
    time: String(time || '08:00').trim(),
    instruction: String(instruction || 'After Food').trim(),
    enabled: true
  });
  return res.reminders || [];
}

export async function deleteTabletReminderOnBackend(id) {
  const res = await apiClient.deleteSmartwatchReminder(id);
  return res.reminders || [];
}

export async function appendMedicationLogOnBackend({
  reminderId = '',
  sentAt,
  confirmedAt,
  medicine,
  instruction,
  method,
  status
}) {
  const res = await apiClient.logSmartwatchMedication({
    reminder_id: String(reminderId || ''),
    sent_at: sentAt || new Date().toISOString(),
    confirmed_at: confirmedAt || new Date().toISOString(),
    medicine: String(medicine || '').trim(),
    instruction: String(instruction || '').trim(),
    method: String(method || 'Taken (On Screen)').trim(),
    status: String(status || 'Taken').trim()
  });
  return res.medLog || [];
}

export async function clearMedicationLogOnBackend() {
  const res = await apiClient.clearSmartwatchMedicationLogs();
  return res.medLog || [];
}
