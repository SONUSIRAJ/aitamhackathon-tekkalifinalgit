import test from 'node:test';
import assert from 'node:assert/strict';

import { bandpassDetrend, estimateBpmAndQuality } from '../src/rppg/signalProcessor.js';
import { renderTouchlessScannerPage } from '../src/rppg/heartbeat/TouchlessScannerPage.js';
import { apiClient } from '../src/services/apiClient.js';

test('rPPG signalProcessor estimates ~75 BPM on clean 75 BPM synthetic wave', () => {
  const fps = 30;
  const freq = 75 / 60;
  const raw = [];
  for (let i = 0; i < fps * 8; i += 1) {
    raw.push(120 + Math.sin(2 * Math.PI * freq * (i / fps)) * 2.0);
  }
  const filtered = bandpassDetrend(raw, 3, 18);
  const res = estimateBpmAndQuality(filtered, fps);
  assert.ok(res.bpm !== null, 'Expected BPM to be estimated');
  assert.ok(Math.abs(res.bpm - 75) <= 4, `Expected ~75 BPM, got ${res.bpm}`);
  assert.ok(res.sqiScore >= 0.78, `Expected Good SQI, got ${res.sqiScore}`);
});

test('rPPG signalProcessor rejects flat or insufficient signal honestly', () => {
  const flat = new Array(240).fill(0);
  const flatRes = estimateBpmAndQuality(flat, 30);
  assert.equal(flatRes.bpm, null);
  assert.match(flatRes.sqiLabel, /Low/);

  const shortRes = estimateBpmAndQuality([0.1, 0.2, 0.3], 30);
  assert.equal(shortRes.bpm, null);
});

test('TouchlessScannerPage renders Pulse Studio iframe, save form, and history table', () => {
  const mockState = {
    rppgMeasurements: [
      { id: 'vit-1', timestamp: '2026-11-24 08:35', bpm: 72, sqi: 'Good (0.89)', mode: 'Pulse Studio (AUTO)', referenceBpm: 72 }
    ]
  };
  const html = renderTouchlessScannerPage(mockState);
  assert.match(html, /id="pulse-studio-frame"/);
  assert.match(html, /src="\.\/src\/rppg\/heartbeat\/pulse-studio\/index\.html\?v=9"/);
  assert.match(html, /id="hb-save-form"/);
  assert.match(html, /id="hb-history-section"/);
  assert.match(html, /72/);
});

test('Main apiClient exposes fetchRppgMeasurements and logRppg', () => {
  assert.equal(typeof apiClient.fetchRppgMeasurements, 'function');
  assert.equal(typeof apiClient.logRppg, 'function');
  apiClient.setSession({ token: 'tok-123', role: 'clinician' });
  const h = apiClient.headers();
  assert.equal(h['X-Demo-Role'], 'clinician');
  assert.equal(h.Authorization, 'Bearer tok-123');
});
