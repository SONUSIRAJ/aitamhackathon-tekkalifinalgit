/**
 * QubeWatchController — Break-Proof Web Bluetooth Controller
 * Built for Noise ColorFit Qube O2 (MOYOUNG-V2) and standard BLE HR devices.
 * Runs 100% locally in Chromium-based browsers via navigator.bluetooth.
 */

export const WATCH_UUIDS = Object.freeze({
  HEART_RATE_SERVICE: 'heart_rate',
  HEART_RATE_MEASUREMENT: 'heart_rate_measurement',
  BATTERY_SERVICE: 'battery_service',
  BATTERY_LEVEL: 'battery_level',
  DEVICE_INFO_SERVICE: 'device_information',
  MANUFACTURER_NAME: 'manufacturer_name_string',
  MODEL_NUMBER: 'model_number_string',
  FIRMWARE_REVISION: 'firmware_revision_string',
  HARDWARE_REVISION: 'hardware_revision_string',
  SOFTWARE_REVISION: 'software_revision_string',
  MOYOUNG_SERVICE: 0xfeea,
  MOYOUNG_ACTIVITY_CHAR: 0xfee1,
  MOYOUNG_WRITE_CHAR: 0xfee2,
  MOYOUNG_NOTIFY_CHAR: 0xfee3
});

export const OPTIONAL_BLE_SERVICES = Object.freeze([
  WATCH_UUIDS.HEART_RATE_SERVICE,
  WATCH_UUIDS.BATTERY_SERVICE,
  WATCH_UUIDS.DEVICE_INFO_SERVICE,
  WATCH_UUIDS.MOYOUNG_SERVICE
]);

export const MOYOUNG_COMMANDS = Object.freeze({
  VIBRATE: Uint8Array.from([0xfe, 0xea, 0x20, 0x05, 0x61]),
  START_SPO2: Uint8Array.from([0xfe, 0xea, 0x20, 0x06, 0x6b, 0x00]),
  START_LIVE_HR: Uint8Array.from([0xfe, 0xea, 0x20, 0x06, 0x6d, 0x00]),
  STOP_HR_PRIMARY: Uint8Array.from([0xfe, 0xea, 0x20, 0x05, 0x6e]),
  STOP_HR_CONFIRM: Uint8Array.from([0xfe, 0xea, 0x20, 0x05, 0x70]),
  SLEEP_SYNC: Uint8Array.from([0xfe, 0xea, 0x20, 0x05, 0x32])
});

export const HANDSHAKE_RETRY_DELAYS_MS = Object.freeze([1000, 2000, 3000]);
export const RECONNECT_BACKOFF_DELAYS_MS = Object.freeze([1500, 3000, 6000]);
export const WRITE_QUEUE_GAP_MS = 150;
export const MAX_BLE_MTU_BYTES = 20;
export const CHUNK_GAP_MS = 80;
export const MAX_PACKET_LOG = 25;
export const BPM_MIN_VALID = 35;
export const BPM_MAX_VALID = 220;
export const SPO2_MIN_VALID = 70;
export const SPO2_MAX_VALID = 100;
export const WATCH_LOCK_CHANNEL = 'subrosa-smartwatch-ble-lock';

function createTabId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function toDataView(input) {
  if (!input) return null;
  if (input instanceof DataView) return input;
  if (input instanceof ArrayBuffer) return new DataView(input);
  if (ArrayBuffer.isView(input)) {
    return new DataView(input.buffer, input.byteOffset, input.byteLength);
  }
  return null;
}

function toUint8Array(input) {
  const view = toDataView(input);
  if (!view) return null;
  return new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
}

function decodeBleString(dataView) {
  if (!dataView || dataView.byteLength === 0) return '';
  try {
    const decoder = new TextDecoder('utf-8');
    const bytes = new Uint8Array(dataView.buffer, dataView.byteOffset, dataView.byteLength);
    return decoder.decode(bytes).replace(/\0+/g, '').trim();
  } catch {
    return '';
  }
}

export function formatBytesHex(bytes) {
  if (!bytes || !bytes.length) return '';
  return Array.from(bytes, (b) => Number(b).toString(16).toUpperCase().padStart(2, '0')).join(' ');
}

export function isWebBluetoothSupported() {
  const secureContext = typeof window === 'undefined' ? true : Boolean(window.isSecureContext);
  const supported =
    typeof navigator !== 'undefined' &&
    Boolean(navigator.bluetooth) &&
    typeof navigator.bluetooth.requestDevice === 'function';

  if (!secureContext) {
    return {
      supported: false,
      secureContext: false,
      reason: 'Web Bluetooth requires a secure context (HTTPS, localhost, or 127.0.0.1).'
    };
  }
  if (!supported) {
    return {
      supported: false,
      secureContext: true,
      reason:
        'Web Bluetooth is unavailable in this browser (e.g., iOS Safari or Firefox). Open Inochi in Chrome or Edge on Windows, macOS, or Android.'
    };
  }
  return { supported: true, secureContext: true, reason: null };
}

/**
 * Parses BLE Heart Rate Measurement (0x2A37) 8-bit or 16-bit BPM payloads.
 */
export function parseHeartRateMeasurement(rawValue) {
  const view = toDataView(rawValue);
  if (!view || view.byteLength < 2) return null;

  const flags = view.getUint8(0);
  const is16Bit = (flags & 0x01) !== 0;
  if (is16Bit && view.byteLength < 3) return null;

  const bpm = is16Bit ? view.getUint16(1, true) : view.getUint8(1);
  return { bpm, is16Bit, flags };
}

/**
 * Filters transient off-wrist readings (< 35 or > 220 BPM, such as 0 BPM).
 */
export function isValidHeartRateBpm(bpm) {
  return typeof bpm === 'number' && Number.isFinite(bpm) && bpm >= BPM_MIN_VALID && bpm <= BPM_MAX_VALID;
}

/**
 * Decodes MOYOUNG-V2 9-byte little-endian Daily Activity payload (0xFEE1).
 * steps = b[0] | (b[1] << 8) | (b[2] << 16); uses non-zero distance/calories or clean step estimates.
 */
export function decodeMoyoungActivity(rawValue) {
  const b = toUint8Array(rawValue);
  if (!b || b.length < 3) return null;

  const steps = (b[0] | (b[1] << 8) | (b[2] << 16)) >>> 0;
  const rawDistMeters = b.length >= 6 ? ((b[3] | (b[4] << 8) | (b[5] << 16)) >>> 0) : 0;
  const rawCalories = b.length >= 9 ? ((b[6] | (b[7] << 8) | (b[8] << 16)) >>> 0) : 0;

  const hasWatchDistance = rawDistMeters > 0 && rawDistMeters < 500000;
  const hasWatchCalories = rawCalories > 0 && rawCalories < 500000;

  const distanceKm = hasWatchDistance
    ? Number((rawDistMeters / 1000).toFixed(2))
    : Number((steps * 0.00075).toFixed(2));

  const caloriesKcal = hasWatchCalories
    ? (rawCalories > 10000 ? Math.round(rawCalories / 1000) : rawCalories)
    : Math.round(steps * 0.04);

  return {
    steps,
    distanceKm,
    caloriesKcal,
    source: hasWatchDistance || hasWatchCalories ? 'watch' : 'estimated',
    rawHex: formatBytesHex(b)
  };
}

/**
 * Parses an incoming MOYOUNG 0xFEE3 frame: FE EA 20/2x <len> <opcode> ... (V2)
 * or FE EA 10 <len> <opcode> ... (V1).
 */
export function parseMoyoungFrame(rawValue) {
  const bytes = toUint8Array(rawValue);
  if (!bytes || bytes.length === 0) return null;
  const isHeader = bytes.length >= 5 && bytes[0] === 0xfe && bytes[1] === 0xea;
  const isV1 = isHeader && bytes[2] === 0x10;
  const isV2 = isHeader && (bytes[2] & 0xe0) === 0x20;
  const valid = isV1 || isV2;
  const length = isV2 ? (((bytes[2] & 0x1f) << 8) | bytes[3]) : valid ? bytes[3] : bytes.length;
  return {
    valid,
    length,
    opcode: valid ? bytes[4] : null,
    payload: valid ? bytes.slice(5) : bytes,
    bytes,
    hex: formatBytesHex(bytes)
  };
}

export function classifySpo2Status(spo2Pct) {
  if (spo2Pct >= 95) return 'Normal';
  if (spo2Pct >= 92) return 'Borderline';
  return 'Low Alert';
}

/**
 * Extracts valid SpO2 percentage (70-100%) from 0xFEE3 notification frames.
 */
export function parseMoyoungSpo2Frame(frame) {
  if (!frame?.valid) return null;
  const spo2Opcodes = new Set([0x6b, 0x6c, 0x69, 0x6a, 0x3a]);
  if (!spo2Opcodes.has(frame.opcode)) return null;

  for (let i = 0; i < frame.payload.length; i += 1) {
    const val = frame.payload[i];
    if (val >= SPO2_MIN_VALID && val <= SPO2_MAX_VALID) {
      return {
        spo2Pct: val,
        status: classifySpo2Status(val),
        opcode: frame.opcode
      };
    }
  }
  return null;
}

/**
 * Decodes MOYOUNG-V2 Sleep Schedule Sync (0x32) frames.
 * Exact len=0x05 (FE EA 20 05 32) indicates no overnight sleep data stored yet.
 */
export function parseMoyoungSleepFrame(frame) {
  if (!frame?.valid || frame.opcode !== 0x32) return null;

  if (frame.length === 0x05 || frame.payload.length === 0) {
    return {
      empty: true,
      deepMinutes: 0,
      lightMinutes: 0,
      awakeMinutes: 0,
      asleepMinutes: 0,
      totalMinutes: 0,
      efficiencyPct: 0
    };
  }

  const p = frame.payload;
  let deepMinutes = 0;
  let lightMinutes = 0;
  let awakeMinutes = 0;

  if (p.length >= 6) {
    const d16 = (p[0] | (p[1] << 8)) >>> 0;
    const l16 = (p[2] | (p[3] << 8)) >>> 0;
    const a16 = (p[4] | (p[5] << 8)) >>> 0;
    if (d16 + l16 + a16 <= 1440) {
      deepMinutes = d16;
      lightMinutes = l16;
      awakeMinutes = a16;
    } else if (p[0] + p[1] + p[2] <= 1440) {
      deepMinutes = p[0];
      lightMinutes = p[1];
      awakeMinutes = p[2];
    }
  } else if (p.length >= 4) {
    const d16 = (p[0] | (p[1] << 8)) >>> 0;
    const l16 = (p[2] | (p[3] << 8)) >>> 0;
    if (d16 + l16 <= 1440) {
      deepMinutes = d16;
      lightMinutes = l16;
    }
  } else if (p.length >= 2) {
    deepMinutes = p[0];
    lightMinutes = p[1];
    awakeMinutes = p[2] || 0;
  }

  const totalMinutes = deepMinutes + lightMinutes + awakeMinutes;
  if (totalMinutes <= 0) {
    return {
      empty: true,
      deepMinutes: 0,
      lightMinutes: 0,
      awakeMinutes: 0,
      asleepMinutes: 0,
      totalMinutes: 0,
      efficiencyPct: 0
    };
  }

  const asleepMinutes = deepMinutes + lightMinutes;
  return {
    empty: false,
    deepMinutes,
    lightMinutes,
    awakeMinutes,
    asleepMinutes,
    totalMinutes,
    efficiencyPct: Math.round((asleepMinutes / totalMinutes) * 100)
  };
}

/**
 * Checks whether an incoming 0xFEE3 frame matches wrist-flick dose confirmation (FE EA 20 06 66 01).
 */
export function isMoyoungWristFlickConfirm(frame) {
  return Boolean(
    frame?.valid &&
      frame.length === 0x06 &&
      frame.opcode === 0x66 &&
      frame.payload.length >= 1 &&
      frame.payload[0] === 0x01
  );
}

/**
 * Checks whether an incoming 0xFEE3 notification matches the verified
 * Qube O2 Red button acknowledgement frame (fe ea 20 06 67 03).
 */
export function isMoyoungWatchButtonAck(bytes) {
  return Boolean(
    bytes &&
      bytes.length >= 6 &&
      bytes[0] === 0xfe &&
      bytes[1] === 0xea &&
      bytes[2] === 0x20 &&
      bytes[4] === 0x67 &&
      bytes[5] === 0x03
  );
}

/**
 * Builds MOYOUNG-V2 Incoming Call SOS Alert (Opcode 0x41, Icon 0x00),
 * clean uppercase ASCII hard-truncated to 16 chars max.
 */
export function buildWatchCallAlertPacket(shortText) {
  const ascii = String(shortText ?? '')
    .normalize('NFKD')
    .replace(/[^\x20-\x7e]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .toUpperCase();
  const safeText = (ascii || 'VITAL ALERT! RED').slice(0, 16);
  return buildWatchNotificationPacket(safeText, 0x00);
}

/**
 * Builds MOYOUNG Opcode 0x41 watch notification packet with clean ASCII sanitization.
 * Frame: [0xFE, 0xEA, headerFlag, 6 + utf8.length, 0x41, iconId, ...utf8]
 */
export function buildWatchNotificationPacket(text, iconId = 0x01, headerFlag = 0x20) {
  const ascii = String(text ?? '')
    .normalize('NFKD')
    .replace(/[^\x20-\x7e]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  const safeText = (ascii || 'Inochi Reminder').slice(0, 160);

  let utf8;
  if (typeof TextEncoder !== 'undefined') {
    utf8 = new TextEncoder().encode(safeText);
  } else {
    utf8 = Uint8Array.from(Array.from(safeText, (ch) => ch.charCodeAt(0) & 0x7f));
  }

  const packet = new Uint8Array(6 + utf8.length);
  packet[0] = 0xfe;
  packet[1] = 0xea;
  packet[2] = headerFlag & 0xff;
  packet[3] = (6 + utf8.length) & 0xff;
  packet[4] = 0x41;
  packet[5] = iconId & 0xff;
  packet.set(utf8, 6);
  return packet;
}

/**
 * Classifies connected watch capabilities across Tier 1, Tier 2, or Tier 3.
 */
export function classifyWatchCompatibility({
  hasHeartRate,
  hasMoyoungControl,
  browserSupported = true,
  secureContext = true
}) {
  if (!browserSupported || !secureContext) {
    return {
      tier: 3,
      mode: 'unsupported',
      label: 'Browser Unsupported',
      canReadHr: false,
      canControlWatch: false,
      detail: 'Web Bluetooth is unavailable on this browser or origin.'
    };
  }
  if (hasHeartRate && hasMoyoungControl) {
    return {
      tier: 1,
      mode: 'full',
      label: 'MOYOUNG-V2 • Full Control',
      canReadHr: true,
      canControlWatch: true,
      detail: 'Live Heart Rate (0x180D) + MOYOUNG-V2 Watch Control (0xFEEA) detected.'
    };
  }
  if (hasHeartRate) {
    return {
      tier: 2,
      mode: 'standard',
      label: 'Standard BLE HR',
      canReadHr: true,
      canControlWatch: false,
      detail: 'Standard Heart Rate service (0x180D) detected. Remote watch triggers & vibration (0xFEEA) are unavailable on this device.'
    };
  }
  return {
    tier: 3,
    mode: 'unsupported',
    label: 'Unsupported Device',
    canReadHr: false,
    canControlWatch: false,
    detail: 'Neither Heart Rate (0x180D) nor MOYOUNG-V2 Control (0xFEEA) was exposed by this Bluetooth device.'
  };
}

export class QubeWatchController {
  constructor() {
    this._tabId = createTabId();
    this._stateListeners = new Set();
    this._hrListeners = new Set();
    this._rejectedHrListeners = new Set();
    this._activityListeners = new Set();
    this._spo2Listeners = new Set();
    this._sleepListeners = new Set();
    this._wristFlickListeners = new Set();
    this._watchAckListeners = new Set();
    this._packetListeners = new Set();
    this.onWatchAck = null;

    this._device = null;
    this._server = null;
    this._hrChar = null;
    this._batteryChar = null;
    this._activityChar = null;
    this._controlChar = null;
    this._notifyChar = null;

    this._writeQueue = Promise.resolve();
    this._manualDisconnect = false;
    this._reconnectRunning = false;
    this._connectionEpoch = 0;
    this._activeTimers = new Set();
    this._packetLog = [];
    this._wristFlickArmed = false;

    this._lockChannel = null;
    this._unloadBound = false;

    this._boundGattDisconnected = () => this._handleGattDisconnected();
    this._boundHrChanged = (event) => this._handleHrNotification(event);
    this._boundBatteryChanged = (event) => this._handleBatteryNotification(event);
    this._boundFee1Changed = (event) => this._handleActivityNotification(event);
    this._boundFee3Changed = (event) => this._handleFee3Notification(event);
    this._boundBeforeUnload = () => this.disconnectCleanly({ synchronous: true, reason: 'page_unload' });

    const support = isWebBluetoothSupported();
    this._state = {
      status: support.supported ? 'disconnected' : 'unsupported',
      statusDetail: support.supported
        ? 'Ready to pair Noise ColorFit Qube O2 or compatible BLE heart-rate watch.'
        : support.reason,
      deviceName: null,
      deviceId: null,
      batteryLevel: null,
      deviceInfo: null,
      compatibility: classifyWatchCompatibility({
        hasHeartRate: false,
        hasMoyoungControl: false,
        browserSupported: support.supported,
        secureContext: support.secureContext
      }),
      hasActivityChar: false,
      hasNotifyChar: false,
      reconnectAttempt: 0,
      reconnectMax: RECONNECT_BACKOFF_DELAYS_MS.length,
      lastError: support.supported ? null : support.reason,
      lastConnectedAt: null
    };

    this._ensureTabLockChannel();
    this._attachUnloadListeners();
  }

  getState() {
    return {
      ...this._state,
      deviceInfo: this._state.deviceInfo ? { ...this._state.deviceInfo } : null,
      compatibility: { ...this._state.compatibility }
    };
  }

  getPacketLog() {
    return [...this._packetLog];
  }

  clearPacketLog() {
    this._packetLog = [];
    this._emitPackets();
  }

  isConnected() {
    return this._state.status === 'connected' && Boolean(this._device?.gatt?.connected);
  }

  canControlWatch() {
    return this.isConnected() && Boolean(this._controlChar) && this._state.compatibility.tier === 1;
  }

  subscribeState(fn) {
    this._stateListeners.add(fn);
    return () => this._stateListeners.delete(fn);
  }

  subscribeHeartRate(fn) {
    this._hrListeners.add(fn);
    return () => this._hrListeners.delete(fn);
  }

  subscribeRejectedHeartRate(fn) {
    this._rejectedHrListeners.add(fn);
    return () => this._rejectedHrListeners.delete(fn);
  }

  subscribeActivity(fn) {
    this._activityListeners.add(fn);
    return () => this._activityListeners.delete(fn);
  }

  subscribeSpo2(fn) {
    this._spo2Listeners.add(fn);
    return () => this._spo2Listeners.delete(fn);
  }

  subscribeSleep(fn) {
    this._sleepListeners.add(fn);
    return () => this._sleepListeners.delete(fn);
  }

  subscribeWristFlick(fn) {
    this._wristFlickListeners.add(fn);
    return () => this._wristFlickListeners.delete(fn);
  }

  subscribeWatchAck(fn) {
    this._watchAckListeners.add(fn);
    return () => this._watchAckListeners.delete(fn);
  }

  subscribePackets(fn) {
    this._packetListeners.add(fn);
    return () => this._packetListeners.delete(fn);
  }

  _emitSet(set, payload) {
    for (const fn of set) {
      try {
        fn(payload);
      } catch {
        // isolate subscriber errors
      }
    }
  }

  _emitState() {
    this._emitSet(this._stateListeners, this.getState());
  }

  _emitPackets() {
    this._emitSet(this._packetListeners, this.getPacketLog());
  }

  _updateState(patch) {
    this._state = { ...this._state, ...patch };
    this._emitState();
  }

  _recordPacket(dir, bytes, note = '') {
    const arr = bytes instanceof Uint8Array ? bytes : Uint8Array.from(bytes || []);
    const opcode = arr.length >= 5 && arr[0] === 0xfe && arr[1] === 0xea && arr[2] === 0x20 ? arr[4] : null;
    const entry = {
      id: `pkt-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      dir,
      ts: Date.now(),
      hex: formatBytesHex(arr),
      length: arr.length,
      opcode: opcode !== null ? `0x${opcode.toString(16).toUpperCase().padStart(2, '0')}` : null,
      note
    };
    this._packetLog = [entry, ...this._packetLog].slice(0, MAX_PACKET_LOG);
    this._emitPackets();
  }

  _sleep(ms, epoch) {
    return new Promise((resolve) => {
      const id = setTimeout(() => {
        this._activeTimers.delete(id);
        resolve(epoch === undefined || epoch === this._connectionEpoch);
      }, ms);
      this._activeTimers.add(id);
    });
  }

  _clearActiveTimers() {
    for (const id of this._activeTimers) {
      clearTimeout(id);
    }
    this._activeTimers.clear();
  }

  _ensureTabLockChannel() {
    if (this._lockChannel || typeof BroadcastChannel === 'undefined') return;
    try {
      this._lockChannel = new BroadcastChannel(WATCH_LOCK_CHANNEL);
      this._lockChannel.onmessage = (event) => {
        const msg = event?.data;
        if (!msg || msg.type !== 'CLAIM_WATCH_LOCK' || msg.tabId === this._tabId) return;
        if (this._device || this._reconnectRunning) {
          this.disconnectCleanly({ reason: 'taken_over_by_other_tab' });
        }
      };
    } catch {
      this._lockChannel = null;
    }
  }

  _claimTabLock(device) {
    this._ensureTabLockChannel();
    if (!this._lockChannel) return;
    try {
      this._lockChannel.postMessage({
        type: 'CLAIM_WATCH_LOCK',
        tabId: this._tabId,
        deviceId: device?.id || null,
        ts: Date.now()
      });
    } catch {
      // ignore broadcast errors
    }
  }

  _attachUnloadListeners() {
    if (this._unloadBound || typeof window === 'undefined') return;
    window.addEventListener('beforeunload', this._boundBeforeUnload);
    window.addEventListener('pagehide', this._boundBeforeUnload);
    this._unloadBound = true;
  }

  ensureLifecycleReady() {
    this._ensureTabLockChannel();
    this._attachUnloadListeners();
  }

  /**
   * Dual device picker:
   * - showAllDevices = false -> filters: [{ namePrefix: 'Qube' }]
   * - showAllDevices = true  -> acceptAllDevices: true
   */
  async connect({ showAllDevices = false } = {}) {
    this.ensureLifecycleReady();
    const support = isWebBluetoothSupported();
    if (!support.supported) {
      this._updateState({
        status: 'unsupported',
        statusDetail: support.reason,
        lastError: support.reason,
        compatibility: classifyWatchCompatibility({
          hasHeartRate: false,
          hasMoyoungControl: false,
          browserSupported: false,
          secureContext: support.secureContext
        })
      });
      return { ok: false, reason: support.reason };
    }

    const requestOptions = showAllDevices
      ? { acceptAllDevices: true, optionalServices: [...OPTIONAL_BLE_SERVICES] }
      : { filters: [{ namePrefix: 'Qube' }], optionalServices: [...OPTIONAL_BLE_SERVICES] };

    let pickedDevice;
    try {
      pickedDevice = await navigator.bluetooth.requestDevice(requestOptions);
    } catch (err) {
      const isCancelled = err?.name === 'NotFoundError' || err?.name === 'AbortError';
      if (isCancelled) {
        if (!this._device) {
          this._updateState({
            status: 'disconnected',
            statusDetail: 'Bluetooth device selection cancelled.',
            lastError: null
          });
        }
        return { ok: false, cancelled: true };
      }
      const msg = err?.message || 'Unable to open Web Bluetooth device picker.';
      this._updateState({
        status: this.isConnected() ? 'connected' : 'disconnected',
        statusDetail: msg,
        lastError: msg
      });
      return { ok: false, reason: msg };
    }

    // Release any previous device before establishing the new session
    if (this._device) {
      await this.disconnectCleanly({ reason: 'switching_device' });
    }

    this._claimTabLock(pickedDevice);

    const epoch = ++this._connectionEpoch;
    this._manualDisconnect = false;
    this._reconnectRunning = false;
    this._device = pickedDevice;
    this._device.addEventListener('gattserverdisconnected', this._boundGattDisconnected);

    this._updateState({
      status: 'connecting',
      statusDetail: `Connecting to ${pickedDevice.name || 'Bluetooth Device'}...`,
      deviceName: pickedDevice.name || 'Unknown BLE Device',
      deviceId: pickedDevice.id || null,
      batteryLevel: null,
      deviceInfo: null,
      hasActivityChar: false,
      hasNotifyChar: false,
      reconnectAttempt: 0,
      lastError: null
    });

    try {
      const server = await this._connectGattWithRetry(pickedDevice, epoch);
      if (epoch !== this._connectionEpoch || this._manualDisconnect) {
        return { ok: false, cancelled: true };
      }
      return await this._probeAndSubscribe(pickedDevice, server, epoch);
    } catch (err) {
      if (epoch !== this._connectionEpoch || this._manualDisconnect) {
        return { ok: false, cancelled: true };
      }
      const msg = err?.message || 'Failed to complete BLE GATT handshake after 3 attempts.';
      this._detachHardwareHandles({ disconnectGatt: true });
      this._updateState({
        status: 'disconnected',
        statusDetail: msg,
        lastError: msg,
        reconnectAttempt: 0
      });
      return { ok: false, reason: msg };
    }
  }

  /**
   * 3-try GATT connect loop with 1s, 2s, 3s retry intervals for Windows 11 NetworkError glitches.
   */
  async _connectGattWithRetry(device, epoch) {
    let lastError = null;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      if (this._manualDisconnect || epoch !== this._connectionEpoch) {
        throw new Error('Connection cancelled.');
      }
      try {
        if (attempt > 0) {
          this._updateState({
            status: 'connecting',
            statusDetail: `Retrying GATT handshake (attempt ${attempt + 1} of 3)...`
          });
        }
        const server = await device.gatt.connect();
        if (server && server.connected) return server;
        throw new Error('GATT server did not stay connected.');
      } catch (err) {
        lastError = err;
        try {
          if (device.gatt?.connected) device.gatt.disconnect();
        } catch {
          // ignore cleanup failure between retries
        }
        if (attempt < 2 && !this._manualDisconnect && epoch === this._connectionEpoch) {
          const delayMs = HANDSHAKE_RETRY_DELAYS_MS[attempt] || 1000;
          this._updateState({
            status: 'connecting',
            statusDetail: `Windows Bluetooth handshake busy (${err?.name || 'Error'}). Retrying in ${delayMs / 1000}s...`
          });
          const stillValid = await this._sleep(delayMs, epoch);
          if (!stillValid) throw new Error('Connection cancelled.');
        }
      }
    }
    throw lastError || new Error('Unable to connect to GATT server after 3 attempts.');
  }

  async _probeAndSubscribe(device, server, epoch) {
    this._server = server;

    let hrChar = null;
    try {
      const hrService = await server.getPrimaryService(WATCH_UUIDS.HEART_RATE_SERVICE);
      hrChar = await hrService.getCharacteristic(WATCH_UUIDS.HEART_RATE_MEASUREMENT);
    } catch {
      hrChar = null;
    }

    let controlService = null;
    let controlChar = null;
    let notifyChar = null;
    let activityChar = null;

    try {
      controlService = await server.getPrimaryService(WATCH_UUIDS.MOYOUNG_SERVICE);
      controlChar = await controlService.getCharacteristic(WATCH_UUIDS.MOYOUNG_WRITE_CHAR);
    } catch {
      controlChar = null;
    }

    if (controlService) {
      try {
        notifyChar = await controlService.getCharacteristic(WATCH_UUIDS.MOYOUNG_NOTIFY_CHAR);
      } catch {
        notifyChar = null;
      }
      try {
        activityChar = await controlService.getCharacteristic(WATCH_UUIDS.MOYOUNG_ACTIVITY_CHAR);
      } catch {
        activityChar = null;
      }
    }

    if (epoch !== this._connectionEpoch || this._manualDisconnect) {
      return { ok: false, cancelled: true };
    }

    const compatibility = classifyWatchCompatibility({
      hasHeartRate: Boolean(hrChar),
      hasMoyoungControl: Boolean(controlChar),
      browserSupported: true,
      secureContext: true
    });

    if (compatibility.tier === 3) {
      this._detachHardwareHandles({ disconnectGatt: true });
      this._updateState({
        status: 'unsupported',
        statusDetail: compatibility.detail,
        compatibility,
        lastError: compatibility.detail,
        reconnectAttempt: 0
      });
      return { ok: false, tier: 3, reason: compatibility.detail };
    }

    // Subscribe to Heart Rate notifications (0x2A37)
    this._hrChar = hrChar;
    if (hrChar) {
      hrChar.addEventListener('characteristicvaluechanged', this._boundHrChanged);
      await hrChar.startNotifications();
    }

    // Fail-safe subscription to MOYOUNG-V2 0xFEE3 notifications
    if (notifyChar) {
      this._notifyChar = notifyChar;
      notifyChar.addEventListener('characteristicvaluechanged', this._boundFee3Changed);
      await notifyChar.startNotifications().catch(() => {});
    }

    // Fail-safe subscription to MOYOUNG-V2 0xFEE1 activity notifications
    if (activityChar) {
      this._activityChar = activityChar;
      activityChar.addEventListener('characteristicvaluechanged', this._boundFee1Changed);
      await activityChar.startNotifications().catch(() => {});
    }

    // Optional fail-safe Battery service (0x180F -> 0x2A19)
    let batteryLevel = this._state.batteryLevel;
    try {
      const batService = await server.getPrimaryService(WATCH_UUIDS.BATTERY_SERVICE);
      const batChar = await batService.getCharacteristic(WATCH_UUIDS.BATTERY_LEVEL);
      this._batteryChar = batChar;
      const batVal = await batChar.readValue();
      if (batVal && batVal.byteLength >= 1) {
        const pct = batVal.getUint8(0);
        if (pct >= 0 && pct <= 100) batteryLevel = pct;
      }
      if (batChar.properties?.notify) {
        batChar.addEventListener('characteristicvaluechanged', this._boundBatteryChanged);
        await batChar.startNotifications().catch(() => {});
      }
    } catch {
      // Optional battery service absent or restricted
    }

    // Optional fail-safe Device Information service (0x180A)
    const deviceInfo = await this._readDeviceInfoSafely(server);

    if (epoch !== this._connectionEpoch || this._manualDisconnect) {
      return { ok: false, cancelled: true };
    }

    this._controlChar = controlChar;
    this._reconnectRunning = false;

    this._updateState({
      status: 'connected',
      statusDetail:
        compatibility.tier === 1
          ? `Connected (${compatibility.label}). Ready for live HR and wrist haptics.`
          : `Connected (${compatibility.label}). Live HR active; remote watch commands unavailable.`,
      deviceName: device.name || deviceInfo?.model || 'BLE Heart Rate Watch',
      deviceId: device.id || null,
      batteryLevel,
      deviceInfo,
      compatibility,
      hasActivityChar: Boolean(activityChar),
      hasNotifyChar: Boolean(notifyChar),
      reconnectAttempt: 0,
      lastError: null,
      lastConnectedAt: Date.now()
    });

    // Auto-read daily activity (0xFEE1) once right after connecting
    if (activityChar) {
      this.readActivity().catch(() => {});
    }

    return { ok: true, tier: compatibility.tier };
  }

  async _readDeviceInfoSafely(server) {
    const info = {};
    try {
      const infoSvc = await server.getPrimaryService(WATCH_UUIDS.DEVICE_INFO_SERVICE);
      const fields = [
        ['manufacturer', WATCH_UUIDS.MANUFACTURER_NAME],
        ['model', WATCH_UUIDS.MODEL_NUMBER],
        ['firmware', WATCH_UUIDS.FIRMWARE_REVISION],
        ['hardware', WATCH_UUIDS.HARDWARE_REVISION],
        ['software', WATCH_UUIDS.SOFTWARE_REVISION]
      ];
      for (const [key, uuid] of fields) {
        try {
          const ch = await infoSvc.getCharacteristic(uuid);
          const val = await ch.readValue();
          const str = decodeBleString(val);
          if (str) info[key] = str;
        } catch {
          // Individual characteristic optional
        }
      }
    } catch {
      return null;
    }
    return Object.keys(info).length ? info : null;
  }

  _handleHrNotification(event) {
    const parsed = parseHeartRateMeasurement(event?.target?.value);
    if (!parsed) return;

    const now = Date.now();
    if (!isValidHeartRateBpm(parsed.bpm)) {
      this._emitSet(this._rejectedHrListeners, { bpm: parsed.bpm, ts: now });
      return;
    }

    this._emitSet(this._hrListeners, { bpm: parsed.bpm, is16Bit: parsed.is16Bit, ts: now });
  }

  _handleBatteryNotification(event) {
    const view = toDataView(event?.target?.value);
    if (!view || view.byteLength < 1) return;
    const pct = view.getUint8(0);
    if (pct >= 0 && pct <= 100) {
      this._updateState({ batteryLevel: pct });
    }
  }

  _handleActivityNotification(event) {
    const decoded = decodeMoyoungActivity(event?.target?.value);
    if (!decoded) return;
    const raw = toUint8Array(event?.target?.value);
    if (raw) {
      this._recordPacket('RX', raw, `0xFEE1 steps=${decoded.steps}`);
    }
    this._emitSet(this._activityListeners, { ...decoded, ts: Date.now() });
  }

  _handleFee3Notification(event) {
    const frame = parseMoyoungFrame(event?.target?.value);
    if (!frame) return;

    const now = Date.now();
    if (isMoyoungWatchButtonAck(frame.bytes)) {
      const rawHex = frame.hex.toLowerCase();
      this._recordPacket('RX', frame.bytes, '0xFEE3 RED Button ACK (fe ea 20 06 67 03)');
      if (typeof this.onWatchAck === 'function') {
        try {
          this.onWatchAck(rawHex);
        } catch {
          // isolate callback errors
        }
      }
      this._emitSet(this._watchAckListeners, rawHex);
      return;
    }

    this._recordPacket('RX', frame.bytes, frame.valid ? '0xFEE3' : '0xFEE3 raw');

    const spo2 = parseMoyoungSpo2Frame(frame);
    if (spo2) {
      this._emitSet(this._spo2Listeners, { ...spo2, ts: now });
      return;
    }

    const sleep = parseMoyoungSleepFrame(frame);
    if (sleep) {
      this._emitSet(this._sleepListeners, { ...sleep, ts: now });
      return;
    }

    if (isMoyoungWristFlickConfirm(frame)) {
      this._emitSet(this._wristFlickListeners, { ts: now, hex: frame.hex });
    }
  }

  /**
   * Exponential backoff auto-reconnect (1.5s, 3s, 6s) for unexpected disconnects.
   */
  async _handleGattDisconnected() {
    if (this._manualDisconnect || this._reconnectRunning || !this._device) return;

    const device = this._device;
    const epoch = this._connectionEpoch;
    this._reconnectRunning = true;
    this._cleanupCharacteristicListeners();

    for (let i = 0; i < RECONNECT_BACKOFF_DELAYS_MS.length; i += 1) {
      const delayMs = RECONNECT_BACKOFF_DELAYS_MS[i];
      this._updateState({
        status: 'reconnecting',
        reconnectAttempt: i + 1,
        statusDetail: `Connection lost. Auto-reconnecting in ${(delayMs / 1000).toFixed(1)}s (attempt ${i + 1} of ${RECONNECT_BACKOFF_DELAYS_MS.length})...`
      });

      const valid = await this._sleep(delayMs, epoch);
      if (!valid || this._manualDisconnect || this._device !== device) {
        this._reconnectRunning = false;
        return;
      }

      try {
        const server = await device.gatt.connect();
        if (!server || !server.connected) {
          throw new Error('Reconnect did not stabilize.');
        }
        const res = await this._probeAndSubscribe(device, server, epoch);
        if (res?.ok) {
          this._reconnectRunning = false;
          return;
        }
      } catch {
        // Continue to next exponential backoff step
      }
    }

    this._reconnectRunning = false;
    if (epoch === this._connectionEpoch && !this._manualDisconnect) {
      this._detachHardwareHandles({ disconnectGatt: false });
      this._updateState({
        status: 'disconnected',
        reconnectAttempt: 0,
        statusDetail: 'Watch disconnected and auto-reconnect failed after 3 attempts. Click Connect Smartwatch to pair again.',
        lastError: 'Unexpected disconnect — watch out of range or Bluetooth sleeping.'
      });
    }
  }

  async _writeCharacteristicChunk(ch, chunk) {
    const canNoRsp = Boolean(ch.properties?.writeWithoutResponse) && typeof ch.writeValueWithoutResponse === 'function';
    const canWithRsp = typeof ch.writeValueWithResponse === 'function';
    const canLegacy = typeof ch.writeValue === 'function';

    if (canNoRsp) {
      try {
        await ch.writeValueWithoutResponse(chunk);
        return;
      } catch (err) {
        if (canWithRsp && ch.properties?.write !== false) {
          await ch.writeValueWithResponse(chunk);
          return;
        }
        if (canLegacy) {
          await ch.writeValue(chunk);
          return;
        }
        throw err;
      }
    }
    if (canWithRsp) {
      try {
        await ch.writeValueWithResponse(chunk);
        return;
      } catch (err) {
        if (canLegacy) {
          await ch.writeValue(chunk);
          return;
        }
        throw err;
      }
    }
    if (canLegacy) {
      await ch.writeValue(chunk);
      return;
    }
    throw new Error('Characteristic 0xFEE2 does not expose a supported BLE write method.');
  }

  /**
   * Public reusable serialized write command queue (150ms gap) targeting MOYOUNG-V2 0xFEE2.
   * Sends payloads >20 bytes as a single BLE write first (so MOYOUNG-V2 watches with
   * negotiated MTU >23 receive full 0x41 notifications/alerts intact) and falls back
   * to 20-byte standalone chunks (80ms gap) only if the stack rejects the unchunked write.
   */
  sendCommand(bytes, note = '') {
    const payload = bytes instanceof Uint8Array ? bytes : Uint8Array.from(bytes || []);
    if (payload.byteLength === 0) {
      return Promise.reject(new Error('Command byte payload cannot be empty.'));
    }

    const executeWrite = async () => {
      if (!this.canControlWatch()) {
        throw new Error('MOYOUNG-V2 control service (0xFEEA/0xFEE2) is not connected.');
      }
      const ch = this._controlChar;
      const baseLabel = note ? `0xFEE2 ${note}` : '0xFEE2';

      if (payload.byteLength <= MAX_BLE_MTU_BYTES) {
        const packet = payload.slice(0, payload.byteLength);
        this._recordPacket('TX', packet, baseLabel);
        try {
          await this._writeCharacteristicChunk(ch, packet);
        } catch (err) {
          this._recordPacket('TX', packet, `${baseLabel} ERR: ${err?.name || 'write failed'}`);
          throw err;
        }
        await this._sleep(WRITE_QUEUE_GAP_MS);
        return;
      }

      try {
        const whole = payload.slice(0, payload.byteLength);
        await this._writeCharacteristicChunk(ch, whole);
        this._recordPacket('TX', whole, `${baseLabel} (single ${whole.byteLength}B)`);
        await this._sleep(WRITE_QUEUE_GAP_MS);
        return;
      } catch (singleErr) {
        const chunkCount = Math.ceil(payload.byteLength / MAX_BLE_MTU_BYTES);
        this._recordPacket(
          'TX',
          payload,
          `${baseLabel} (chunked ${chunkCount}x after ${singleErr?.name || 'MTU err'})`
        );

        for (let offset = 0; offset < payload.byteLength; offset += MAX_BLE_MTU_BYTES) {
          const end = Math.min(offset + MAX_BLE_MTU_BYTES, payload.byteLength);
          const chunk = payload.slice(offset, end);

          try {
            await this._writeCharacteristicChunk(ch, chunk);
          } catch (err) {
            this._recordPacket('TX', chunk, `${baseLabel} ERR: ${err?.name || 'write failed'}`);
            throw err;
          }

          if (end < payload.byteLength) {
            await this._sleep(CHUNK_GAP_MS);
          }
        }

        await this._sleep(WRITE_QUEUE_GAP_MS);
      }
    };

    const queued = this._writeQueue.then(executeWrite, executeWrite);
    this._writeQueue = queued.catch(() => {});
    return queued;
  }

  vibrate() {
    return this.sendCommand(MOYOUNG_COMMANDS.VIBRATE, 'VIBRATE');
  }

  startLiveHeartRate() {
    return this.sendCommand(MOYOUNG_COMMANDS.START_LIVE_HR, 'START_LIVE_HR');
  }

  async stopHeartRate() {
    await this.sendCommand(MOYOUNG_COMMANDS.STOP_HR_PRIMARY, 'STOP_HR');
    await this.sendCommand(MOYOUNG_COMMANDS.STOP_HR_CONFIRM, 'STOP_HR_CONFIRM');
  }

  async readBattery() {
    if (!this.isConnected() || !this._batteryChar) return null;
    const batVal = await this._batteryChar.readValue();
    if (batVal && batVal.byteLength >= 1) {
      const pct = batVal.getUint8(0);
      if (pct >= 0 && pct <= 100) {
        this._updateState({ batteryLevel: pct });
        return pct;
      }
    }
    return null;
  }

  async readActivity() {
    if (!this.isConnected() || !this._activityChar) {
      throw new Error('Activity characteristic (0xFEE1) is not available on this watch.');
    }
    const val = await this._activityChar.readValue();
    const decoded = decodeMoyoungActivity(val);
    if (!decoded) {
      throw new Error('Unexpected 0xFEE1 activity payload format.');
    }
    const raw = toUint8Array(val);
    if (raw) {
      this._recordPacket('RX', raw, `0xFEE1 read steps=${decoded.steps}`);
    }
    const payload = { ...decoded, ts: Date.now() };
    this._emitSet(this._activityListeners, payload);
    return payload;
  }

  /**
   * Triggers SpO2 measurement with MOYOUNG-V2 opcode 0x6B (FE EA 20 06 6B 00)
   * while passively listening on 0xFEE3 for the reading (never writes DFU opcode 0x63).
   */
  async startSpo2() {
    if (!this.canControlWatch()) {
      return { passive: true, triggered: false, listening: Boolean(this._notifyChar) };
    }
    await this.sendCommand(MOYOUNG_COMMANDS.START_SPO2, 'START_SPO2');
    return { passive: false, triggered: true, listening: Boolean(this._notifyChar) };
  }

  async stopSpo2() {
    return { passive: true };
  }

  syncSleep() {
    return this.sendCommand(MOYOUNG_COMMANDS.SLEEP_SYNC, 'SLEEP_SYNC');
  }

  sendWatchNotification(text, iconId = 0x01, headerFlag = 0x20) {
    const packet = buildWatchNotificationPacket(text, iconId, headerFlag);
    const hdr = headerFlag === 0x10 ? 'V1 ' : '';
    return this.sendCommand(packet, `${hdr}MESSAGE(0x${(iconId & 0xff).toString(16).toUpperCase().padStart(2, '0')})`);
  }

  sendCallAlert(shortText) {
    const packet = buildWatchCallAlertPacket(shortText);
    return this.sendCommand(packet, 'CALL_ALERT(0x00)');
  }

  getDiagnosticsText() {
    const st = this._state;
    const props = this._controlChar?.properties;
    const writeProps = props
      ? [
          props.writeWithoutResponse ? 'writeWithoutResponse' : null,
          props.write ? 'write' : null,
          props.notify ? 'notify' : null
        ]
          .filter(Boolean)
          .join(', ') || 'none'
      : 'unavailable';
    const lines = [
      `device: ${st.deviceName || 'none'}`,
      `status: ${st.status} (tier ${st.compatibility?.tier ?? 3}: ${st.compatibility?.label || 'unknown'})`,
      `fee2 write props: ${writeProps}`,
      `fee1 activity: ${st.hasActivityChar} | fee3 notify: ${st.hasNotifyChar}`,
      `deviceInfo: ${st.deviceInfo ? JSON.stringify(st.deviceInfo) : 'none'}`,
      `--- packets (${this._packetLog.length}) ---`
    ];
    for (const p of this._packetLog) {
      lines.push(`${new Date(p.ts).toISOString()} [${p.dir}] ${p.note || ''} :: ${String(p.hex || '').toLowerCase()}`);
    }
    return lines.join('\n');
  }

  async armWristFlickConfirm(enable = true) {
    // Passive RX listen only on 0xFEE3; never write unverified opcodes to 0xFEE2
    this._wristFlickArmed = Boolean(enable);
    return { passive: true, armed: this._wristFlickArmed };
  }

  _cleanupCharacteristicListeners() {
    if (this._hrChar) {
      try {
        this._hrChar.removeEventListener('characteristicvaluechanged', this._boundHrChanged);
      } catch {
        // ignore
      }
      this._hrChar = null;
    }
    if (this._batteryChar) {
      try {
        this._batteryChar.removeEventListener('characteristicvaluechanged', this._boundBatteryChanged);
      } catch {
        // ignore
      }
      this._batteryChar = null;
    }
    if (this._activityChar) {
      try {
        this._activityChar.removeEventListener('characteristicvaluechanged', this._boundFee1Changed);
      } catch {
        // ignore
      }
      this._activityChar = null;
    }
    if (this._notifyChar) {
      try {
        this._notifyChar.removeEventListener('characteristicvaluechanged', this._boundFee3Changed);
      } catch {
        // ignore
      }
      this._notifyChar = null;
    }
    this._controlChar = null;
    this._server = null;
  }

  _detachHardwareHandles({ disconnectGatt = false } = {}) {
    const dev = this._device;
    this._cleanupCharacteristicListeners();
    if (dev) {
      try {
        dev.removeEventListener('gattserverdisconnected', this._boundGattDisconnected);
      } catch {
        // ignore
      }
      if (disconnectGatt) {
        try {
          if (dev.gatt?.connected) dev.gatt.disconnect();
        } catch {
          // ignore
        }
      }
    }
    this._device = null;
  }

  /**
   * Cleanly releases GATT handles on button click, route unmount, tab takeover, or page unload.
   */
  async disconnectCleanly({ synchronous = false, reason = 'user' } = {}) {
    this._manualDisconnect = true;
    this._reconnectRunning = false;
    this._connectionEpoch += 1;
    this._clearActiveTimers();

    const dev = this._device;
    const hrChar = this._hrChar;
    const batChar = this._batteryChar;
    const actChar = this._activityChar;
    const notifyChar = this._notifyChar;

    if (synchronous) {
      this._detachHardwareHandles({ disconnectGatt: true });
      return;
    }

    // Best-effort notification stop with a short cap so hung Windows GATT handles never stall UI
    const stopNotifs = async () => {
      if (hrChar && dev?.gatt?.connected) {
        await hrChar.stopNotifications().catch(() => {});
      }
      if (batChar && batChar.properties?.notify && dev?.gatt?.connected) {
        await batChar.stopNotifications().catch(() => {});
      }
      if (actChar && dev?.gatt?.connected) {
        await actChar.stopNotifications().catch(() => {});
      }
      if (notifyChar && dev?.gatt?.connected) {
        await notifyChar.stopNotifications().catch(() => {});
      }
    };

    try {
      await Promise.race([
        stopNotifs(),
        new Promise((resolve) => setTimeout(resolve, 250))
      ]);
    } finally {
      this._detachHardwareHandles({ disconnectGatt: true });
    }

    if (reason === 'switching_device') return;

    const support = isWebBluetoothSupported();
    const detail =
      reason === 'taken_over_by_other_tab'
        ? 'Disconnected because another browser tab connected to the smartwatch.'
        : 'Disconnected cleanly. Bluetooth handle released.';

    this._updateState({
      status: support.supported ? 'disconnected' : 'unsupported',
      statusDetail: detail,
      deviceName: null,
      deviceId: null,
      batteryLevel: null,
      deviceInfo: null,
      hasActivityChar: false,
      hasNotifyChar: false,
      compatibility: classifyWatchCompatibility({
        hasHeartRate: false,
        hasMoyoungControl: false,
        browserSupported: support.supported,
        secureContext: support.secureContext
      }),
      reconnectAttempt: 0,
      lastError: null
    });
  }

  destroy() {
    this.disconnectCleanly({ synchronous: true, reason: 'destroy' });
    if (this._unloadBound && typeof window !== 'undefined') {
      window.removeEventListener('beforeunload', this._boundBeforeUnload);
      window.removeEventListener('pagehide', this._boundBeforeUnload);
      this._unloadBound = false;
    }
    if (this._lockChannel) {
      try {
        this._lockChannel.close();
      } catch {
        // ignore
      }
      this._lockChannel = null;
    }
  }
}
