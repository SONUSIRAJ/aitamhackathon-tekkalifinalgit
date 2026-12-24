import test from 'node:test';
import assert from 'node:assert/strict';

import { escapeHtml } from '../src/utils/dom.js';
import { formatBytes, formatHumanDate, formatIsoDatesInText, getInitials, getProvenanceInfo } from '../src/utils/format.js';
import { PROVENANCE_META, createInitialDemoState } from '../src/data/demoData.js';
import { PROFILE_SECTIONS, PROFILE_TABS, validateEmail, validatePhone } from '../src/services/profileSchemas.js';
import { FEATURE_STATUS_INVENTORY, CLINICAL_LIMITATIONS, PROJECT_IDENTITY } from '../src/data/featureStatus.js';
import { renderHelpSupportPage } from '../src/pages/HelpSupportPage.js';
import { renderDashboardPage } from '../src/pages/DashboardPage.js';
import { renderFollowUpPage, deduplicateRecommendations } from '../src/pages/FollowUpPage.js';
import { renderCalorieCalculatorPage } from '../src/pages/CalorieCalculatorPage.js';
import { renderSidebarMarkup } from '../src/components/Sidebar.js';
import {
  QubeWatchController,
  buildWatchCallAlertPacket,
  isMoyoungWatchButtonAck
} from '../src/smartwatch/QubeWatchController.js';
import {
  ensureSmartwatchStyles,
  renderSmartwatchPage,
  bindSmartwatchPage,
  cleanupSmartwatchPage,
  getWatchStatusSnapshot,
  subscribeWatchStatus
} from '../src/smartwatch/SmartwatchPage.js';

test('escapeHtml neutralizes XSS vectors', () => {
  const escaped = escapeHtml('<script>alert("xss")</script>');
  assert.equal(escaped, '&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;');
});

test('Master Patient Profile covers all 20 independent sections and 8 tabs', () => {
  assert.equal(PROFILE_SECTIONS.length, 20);
  assert.equal(PROFILE_TABS.length, 8);
  assert.ok(validateEmail('demo.patient@subrosa.example'));
  assert.equal(validateEmail('not-an-email'), false);
  assert.ok(validatePhone('+91-90000-00042'));
  assert.equal(validatePhone('12'), false);
});

test('format helpers and provenance tags behave deterministically', () => {
  assert.equal(formatBytes(500), '500 B');
  assert.equal(formatBytes(2048), '2.0 KB');
  assert.equal(getInitials('Aarav Sharma (Demo)'), 'AS');
  assert.equal(getProvenanceInfo('clinician_confirmed').label, 'Clinician Confirmed');
  assert.equal(Object.keys(PROVENANCE_META).length, 5);
  assert.equal(formatHumanDate('2026-12-19'), 'Dec 19, 2026');
  assert.equal(formatHumanDate('2026-11-24'), 'Nov 24, 2026');
  assert.equal(formatIsoDatesInText('BP on 2026-11-24'), 'BP on Nov 24, 2026');
  const demo = createInitialDemoState();
  assert.ok(demo.patient.id.startsWith('DEMO-'));
});

test('About & Safety Centre renders verified status, 5 provenance labels, and no obsolete SET 02 claims', () => {
  assert.equal(FEATURE_STATUS_INVENTORY.length, 13);
  assert.equal(CLINICAL_LIMITATIONS.length, 7);
  assert.equal(PROJECT_IDENTITY.team, 'Team SUB ROSA');
  const html = renderHelpSupportPage();
  assert.ok(html.includes('About &amp; Safety Centre'));
  assert.ok(html.includes('MVGR College of Engineering'));
  assert.ok(html.includes('Clinician Confirmed'));
  assert.ok(html.includes('Not configured'));
  assert.equal(html.includes('SET 02'), false);
  assert.equal(html.includes('scheduled in subsequent phases'), false);
});

test('Overview page renders welcome showcase, 4-step workflow, 8 feature routes, Health Trends, and active schedule section', () => {
  const html = renderDashboardPage(createInitialDemoState());
  assert.ok(html.includes('Quickly understand SUB ROSA and start using it.'));
  assert.ok(html.includes('Why SUB ROSA?'));
  assert.ok(html.includes('How to Use SUB ROSA?'));
  assert.ok(html.includes('Explore Our Features'));
  for (const route of ['documents', 'assistant', 'prescription-scanner', 'lab-reports', 'calorie-calculator', 'symptoms', 'follow-up', 'rppg-scanner']) {
    assert.ok(html.includes(`href="#/${route}"`), `Missing feature link #/${route}`);
  }
  assert.ok(html.includes('Your Active Schedule &amp; Vitals'));
  assert.ok(html.includes('Key Health Trends'));
});

test('Merged Recommendations page and sidebar remove bloated sections cleanly', () => {
  assert.equal(formatHumanDate('2026-12-19'), 'Dec 19, 2026');
  assert.equal(formatHumanDate('2026-11-24'), 'Nov 24, 2026');
  assert.equal(formatIsoDatesInText('BP on 2026-11-24'), 'BP on Nov 24, 2026');
  const demo = createInitialDemoState();
  const sidebarHtml = renderSidebarMarkup(demo, 'follow-up');
  assert.equal(sidebarHtml.includes('Early Risk Review'), false);
  assert.ok(sidebarHtml.includes('Recommendations'));

  const pageHtml = renderFollowUpPage(demo);
  assert.equal(pageHtml.includes('Total Recommendations'), false);
  assert.equal(pageHtml.includes('Care-Team Follow-Up SMS Preview'), false);
  assert.equal(pageHtml.includes('Care-Team Action Checklist'), false);
  assert.equal(pageHtml.includes('Key Health Trends'), false);
  assert.ok(pageHtml.includes('Refresh Analysis'));

  const deduped = deduplicateRecommendations([
    { rule_key: 'checkup:diabetes_hba1c_screening', category: 'checkup', title: 'Schedule HbA1c' },
    { rule_key: '', category: 'checkup', title: 'HbA1c (Glycated Hemoglobin) — Schedule test' }
  ]);
  assert.equal(deduped.length, 1);

  const naiHtml = renderCalorieCalculatorPage(demo);
  assert.equal(naiHtml.includes('Using Profile &amp; Vitals'), false);
  assert.equal(naiHtml.includes('Excluded from suggestions'), false);
  assert.ok(naiHtml.includes('Nutrition AI'));
});

test('Smartwatch page renders 3-zone layout, SOS triggers, and collapsed Packet Log (Dev)', () => {
  assert.equal(typeof ensureSmartwatchStyles, 'function');
  assert.equal(typeof renderSmartwatchPage, 'function');
  assert.equal(typeof bindSmartwatchPage, 'function');
  assert.equal(typeof cleanupSmartwatchPage, 'function');
  assert.equal(typeof getWatchStatusSnapshot, 'function');
  assert.equal(typeof subscribeWatchStatus, 'function');

  const snap = getWatchStatusSnapshot();
  assert.ok(['disconnected', 'unsupported', 'connecting', 'reconnecting', 'connected'].includes(snap.status));

  const html = renderSmartwatchPage();
  assert.ok(html.includes('id="sw-connection-slot"'));
  assert.ok(html.includes('id="sw-live-slot"'));
  assert.ok(html.includes('id="sw-spo2-slot"'));
  assert.ok(html.includes('id="sw-summary-slot"'));
  assert.ok(html.includes('id="sw-reminders-slot"'));
  assert.ok(html.includes('id="sw-history-slot"'));
  assert.ok(html.includes('Live Heart Rate'));
  assert.ok(html.includes('Real-time BLE pulse stream &amp; 25s check'));
  assert.ok(html.includes('25s Check'));
  assert.ok(html.includes('Live: Off'));
  assert.ok(html.includes('Waiting for heart rate'));
  assert.ok(html.includes('Blood Oxygen (SpO2)'));
  assert.ok(html.includes('Measure / Listen'));
  assert.ok(html.includes('Log Manually'));
  assert.ok(html.includes('95&ndash;100% Normal'));
  assert.ok(html.includes('Vital Safety Alerts'));
  assert.ok(html.includes('Simulate HR Spike (142 BPM)'));
  assert.ok(html.includes('Simulate Critical Drop (42 BPM)'));
  assert.ok(html.includes('<details id="sw-packet-log-drawer" class="sw-packet-drawer">'));
  assert.ok(html.includes('Packet Log (Dev)'));
  assert.ok(html.includes('id="sw-packet-log-slot"'));
  assert.ok(html.includes('Wrist Medicine Alerts'));
  assert.ok(html.includes('Vital Readings'));
  assert.ok(html.includes('Medication Log'));

  const hrCardHtml = html.slice(html.indexOf('id="sw-live-slot"'), html.indexOf('id="sw-spo2-slot"'));
  assert.equal(hrCardHtml.includes('Measure SpO2'), false);
  assert.equal(hrCardHtml.includes('Measure / Listen'), false);
  assert.equal(hrCardHtml.includes('Blood Oxygen'), false);

  for (const clutter of [
    'id="sw-kpi-slot"',
    'BLE Raw Packet Inspector',
    'Clear Packet Log',
    'Demo: Low SpO2',
    'Load Sample Overnight Sync',
    'Test Wrist Vibration',
    'Active Scheduler',
    '0x180D',
    '0xFEEA',
    '0xFEE3',
    '(0x66)',
    '0 / 3 streak'
  ]) {
    assert.equal(html.includes(clutter), false, `Unexpected clutter present: ${clutter}`);
  }
});

test('QubeWatchController builds 0x41 0x00 call alerts and fires onWatchAck on Red button frame', () => {
  const pkt = buildWatchCallAlertPacket('hr 142! tap red extra ignored');
  assert.equal(pkt[0], 0xfe);
  assert.equal(pkt[1], 0xea);
  assert.equal(pkt[2], 0x20);
  assert.equal(pkt[4], 0x41);
  assert.equal(pkt[5], 0x00);
  assert.equal(pkt.length, 6 + 16);
  const asciiText = new TextDecoder().decode(pkt.slice(6));
  assert.equal(asciiText, 'HR 142! TAP RED ');

  const ackBytes = Uint8Array.from([0xfe, 0xea, 0x20, 0x06, 0x67, 0x03]);
  assert.equal(isMoyoungWatchButtonAck(ackBytes), true);
  assert.equal(isMoyoungWatchButtonAck(Uint8Array.from([0xfe, 0xea, 0x20, 0x06, 0x66, 0x01])), false);

  const ctrl = new QubeWatchController();
  let seenAck = null;
  ctrl.onWatchAck = (hex) => {
    seenAck = hex;
  };
  ctrl._handleFee3Notification({ target: { value: ackBytes.buffer } });
  assert.equal(seenAck, 'fe ea 20 06 67 03');
  assert.equal(ctrl.getPacketLog().length, 1);
  assert.ok(ctrl.getPacketLog()[0].note.includes('RED Button ACK'));
});
