import { escapeHtml, icon, showToast } from '../utils/dom.js';
import { renderProvenanceBadge } from '../components/ProvenanceBadge.js';
import { apiClient } from '../services/apiClient.js';
import { closeModal, openModal } from '../components/Modal.js';

let activeAudio = null;
let activeAudioUrl = null;
let activeMediaRecorder = null;
let activeMediaStream = null;
let activeCameraStream = null;
let activeTtsAbort = null;
let activeSpeakingBtn = null;
let activeSpeakingMsgId = null;
let activeStreamCtrl = null;
let activeRequestId = null;
let isGenerating = false;
let isRecordingMic = false;
let liveStreamingText = '';
let convSearchQuery = '';
let selectedAiModel = 'qwen3.5:latest';
let connectionState = { status: 'checking', label: 'Connecting...' };
const DEFAULT_COMPOSER_PLACEHOLDER = 'Type a message or ask anything about your health...';

const HA_ICON_ALIAS = { doc: 'fileText', chevron: 'chevronRight' };

function haIcon(name, size = 16, cls = '') {
  return icon(HA_ICON_ALIAS[name] || name, cls, size);
}

function formatMsgTime(isoStr) {
  try {
    const dt = isoStr ? new Date(isoStr) : new Date();
    if (Number.isNaN(dt.getTime())) return '';
    return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

function formatTime12(time24) {
  if (!time24) return '';
  const [hStr, mStr] = String(time24).split(':');
  const h = Number(hStr);
  const m = Number(mStr || 0);
  if (Number.isNaN(h)) return String(time24);
  const suffix = h >= 12 ? 'PM' : 'AM';
  const dh = h % 12 === 0 ? 12 : h % 12;
  return `${dh}:${String(m).padStart(2, '0')} ${suffix}`;
}

function applyClientEffect(store, effect) {
  if (!effect || effect.type !== 'preferences' || !effect.patch) return;
  const patch = effect.patch;
  if (patch.preferredLanguage && Object.keys(patch).length === 1) {
    store.setLanguage(patch.preferredLanguage);
  } else {
    store.setPreferences(patch);
  }
}

export function cleanupAiAssistantPage() {
  isGenerating = false;
  isRecordingMic = false;
  liveStreamingText = '';
  activeSpeakingBtn = null;
  activeSpeakingMsgId = null;
  if (activeStreamCtrl) {
    try { activeStreamCtrl.abort(); } catch {}
    activeStreamCtrl = null;
  }
  activeRequestId = null;
  if (activeTtsAbort) {
    activeTtsAbort.abort();
    activeTtsAbort = null;
  }
  if (activeAudio) {
    try { activeAudio.pause(); activeAudio.src = ''; } catch {}
    activeAudio = null;
  }
  if (activeAudioUrl) {
    URL.revokeObjectURL(activeAudioUrl);
    activeAudioUrl = null;
  }
  if (activeMediaRecorder && activeMediaRecorder.state !== 'inactive') {
    try { activeMediaRecorder.stop(); } catch {}
  }
  activeMediaRecorder = null;
  if (activeMediaStream) {
    activeMediaStream.getTracks().forEach((t) => t.stop());
    activeMediaStream = null;
  }
  if (activeCameraStream) {
    activeCameraStream.getTracks().forEach((t) => t.stop());
    activeCameraStream = null;
  }
  if (typeof window !== 'undefined' && window.speechSynthesis) {
    window.speechSynthesis.cancel();
  }
}

function renderReminderChoicesWidget() {
  return `
    <div class="ha-choice-card" role="group" aria-label="Schedule options">
      <div style="font-size:13px;font-weight:600;color:var(--color-navy-900);padding:2px 4px;">
        What would you like to schedule?
      </div>
      <button type="button" class="ha-choice-btn" data-ha-quick-send="Medicine Reminder">
        <span style="display:flex;align-items:center;gap:12px;">
          <span class="ha-choice-ico">${haIcon('pill', 20)}</span>
          <span>
            <strong style="display:block;font-size:14px;color:var(--color-navy-900);">Medicine Reminder</strong>
            <span style="font-size:12px;color:var(--color-text-secondary);">Schedule prescribed medicines at specific times.</span>
          </span>
        </span>
        <span class="ha-chevron">${haIcon('chevron', 16)}</span>
      </button>
      <hr class="ha-choice-divider">
      <button type="button" class="ha-choice-btn" data-ha-quick-send="Doctor Appointment">
        <span style="display:flex;align-items:center;gap:12px;">
          <span class="ha-choice-ico">${haIcon('calendarCheck', 20)}</span>
          <span>
            <strong style="display:block;font-size:14px;color:var(--color-navy-900);">Doctor Appointment</strong>
            <span style="font-size:12px;color:var(--color-text-secondary);">Schedule a doctor visit and appointment notifications.</span>
          </span>
        </span>
        <span class="ha-chevron">${haIcon('chevron', 16)}</span>
      </button>
    </div>
  `;
}

function renderProposedActionCard(action) {
  if (!action) return '';
  const p = action.proposed || {};
  const c = action.current || {};
  const status = action.status || 'pending';

  const fieldName = c.field || p.field || action.action_type;
  const curVal = c.value ?? '—';
  const newVal = p.display || p.value || p.medicine_name || p.title || '—';

  const extraRows = [];
  if (action.action_type === 'create_medicine_reminder') {
    if (p.reminder_time) extraRows.push(['Scheduled Time', formatTime12(p.reminder_time)]);
    if (p.prescribed_dose) extraRows.push(['Dose', p.prescribed_dose]);
    if (p.frequency) extraRows.push(['Frequency', p.frequency]);
    if (p.start_date) extraRows.push(['Start Date', p.start_date]);
  }
  if (action.action_type === 'create_appointment') {
    if (p.doctor_name) extraRows.push(['Doctor', p.doctor_name]);
    if (p.location) extraRows.push(['Clinic / Hospital', p.location]);
    if (p.visit_mode) extraRows.push(['Consultation Type', p.visit_mode]);
  }
  if (action.action_type === 'update_profile_field' && p.field === 'age') {
    extraRows.push(['Date of Birth', c.date_of_birth ? `${c.date_of_birth} (Preserved)` : 'Preserved']);
  }

  let footerControls = '';
  if (status === 'pending') {
    const ambSelector = p.time_ambiguous
      ? `<div style="display:flex;align-items:center;gap:6px;font-size:12px;color:var(--color-text-secondary);">
           <span>Confirm AM/PM:</span>
           <select class="field__select" style="width:auto;min-block-size:32px;padding:2px 8px;font-size:12px;" data-ha-ampm="${escapeHtml(action.id)}" aria-label="Confirm AM or PM">
             <option value="PM" ${Number(String(p.reminder_time || '12:00').split(':')[0]) >= 12 ? 'selected' : ''}>PM (Afternoon / Evening)</option>
             <option value="AM" ${Number(String(p.reminder_time || '12:00').split(':')[0]) < 12 ? 'selected' : ''}>AM (Morning / Night)</option>
           </select>
         </div>`
      : '';
    footerControls = `
      ${ambSelector}
      <p class="ha-proposal-question">Should I apply this change?</p>
      <div class="ha-proposal-actions">
        <button type="button" class="ha-btn-apply" data-ha-apply="${escapeHtml(action.id)}">${haIcon('check', 15)} Apply Change</button>
        <button type="button" class="ha-btn-cancel" data-ha-cancel="${escapeHtml(action.id)}">${haIcon('close', 14)} Cancel</button>
      </div>
    `;
  } else if (status === 'applied') {
    footerControls = `<span class="badge badge--clinician">Applied &amp; Verified</span>`;
  } else if (status === 'cancelled') {
    footerControls = `<span class="badge badge--demo">Cancelled</span>`;
  } else if (status === 'expired') {
    footerControls = `<span class="badge badge--warning">Expired</span>`;
  }

  return `
    <div class="ha-proposal-card">
      <div class="ha-proposal-head">
        <span class="ha-proposal-title">${haIcon('user', 16)} ${escapeHtml(action.title || 'Proposed Change')}</span>
        <span style="font-size:11px;color:var(--color-text-muted);">${escapeHtml(action.location || '')}</span>
      </div>
      <table class="ha-diff-table">
        <caption class="visually-hidden">Summary of proposed change</caption>
        <tbody>
          <tr><th scope="row">Field</th><td>${escapeHtml(String(fieldName))}</td></tr>
          <tr><th scope="row">Current Value</th><td>${escapeHtml(String(curVal))}</td></tr>
          <tr><th scope="row">New Value</th><td>${escapeHtml(String(newVal))}</td></tr>
          ${extraRows.map(([k, v]) => `<tr><th scope="row">${escapeHtml(k)}</th><td>${escapeHtml(String(v))}</td></tr>`).join('')}
        </tbody>
      </table>
      ${footerControls}
    </div>
  `;
}

function renderMessageRow(m, actionsById, preferredLang) {
  const ts = formatMsgTime(m.created_at);
  if (m.sender === 'user') {
    return `
      <div class="ha-msg-row ha-msg-row--user">
        <div class="ha-bubble ha-bubble--user">
          <p class="ha-msg-text">${escapeHtml(m.text)}</p>
          <div class="ha-msg-footer">
            <span>${escapeHtml(ts)}</span>
            <span style="color:var(--color-teal-hover);display:inline-flex;">${haIcon('check', 13)}</span>
          </div>
        </div>
      </div>
    `;
  }

  if (m.meta?.error) {
    return `
      <div class="ha-msg-row ha-msg-row--assistant">
        <div class="ha-bot-avatar" aria-hidden="true">${haIcon('bot', 17)}</div>
        <div class="ha-error-card">
          <span style="font-size:13px;">${escapeHtml(m.text || 'Unable to complete request.')}</span>
          ${m.meta.retryText ? `<button type="button" class="btn btn--secondary btn--sm" data-ha-retry="${escapeHtml(m.meta.retryText)}">Retry</button>` : ''}
        </div>
      </div>
    `;
  }

  const resolvedAction = m.pending_action
    ? (actionsById.get(m.pending_action.id) || m.pending_action)
    : null;
  const isAppliedCard = m.meta?.action_outcome === 'applied';

  let bodyHtml = '';
  if (isAppliedCard) {
    const [headline, ...rest] = String(m.text || '').split(/(?<=\.)\s+|\n+/);
    bodyHtml = `
      <div class="ha-applied-head">
        <span class="ha-applied-icon">${haIcon('checkCircle', 18)}</span>
        <div>
          <strong style="display:block;font-size:14px;color:var(--color-navy-900);">${escapeHtml(headline || m.text)}</strong>
          ${rest.length ? `<span style="font-size:13px;color:var(--color-text-secondary);">${escapeHtml(rest.join(' '))}</span>` : ''}
        </div>
      </div>
    `;
  } else {
    bodyHtml = `<p class="ha-msg-text">${escapeHtml(m.text)}</p>`;
  }

  const widgetHtml = m.meta?.ui_widget === 'reminder_choices' ? renderReminderChoicesWidget() : '';
  const woundThumbsHtml = m.meta?.wound_entries?.length
    ? `<div class="ha-wound-strip">
         ${m.meta.wound_entries
           .filter((w) => w.photo_url)
           .slice(0, 4)
           .map((w) => `<img class="ha-wound-thumb" src="${escapeHtml(w.photo_url)}" alt="Saved wound photograph from ${escapeHtml(String(w.captured_at || '').slice(0, 10))}">`)
           .join('')}
       </div>`
    : '';
  const navBtnHtml = m.meta?.nav_route
    ? `<div><a href="#/${escapeHtml(m.meta.nav_route)}" class="ha-btn-cancel" style="text-decoration:none;display:inline-flex;">${escapeHtml(m.meta.nav_label || 'Open Section')} &rarr;</a></div>`
    : '';

  const citationsHtml = m.citations?.length
    ? `<div class="ha-citations">
        ${Array.from(
          new Map(
            m.citations.map((c) => {
              const loc = c.page_number ?? c.page ?? c.chunk_index ?? 0;
              return [`${(c.file_name || '').toLowerCase()}::${c.page_number ?? c.page ? 'p' : 'c'}:${loc}`, c];
            })
          ).values()
        )
          .map((c) => {
            const page = c.page_number ?? c.page;
            const label = page != null ? `${c.file_name} · p.${page}` : `${c.file_name}`;
            return `<span class="badge badge--evidence">Source: ${escapeHtml(label)}</span>`;
          })
          .join('')}
       </div>`
    : '';

  const isThisMsgSpeaking = Boolean(m.id && activeSpeakingMsgId === m.id);
  return `
    <div class="ha-msg-row ha-msg-row--assistant">
      <div class="ha-bot-avatar" aria-hidden="true">${haIcon('bot', 17)}</div>
      <div class="ha-bubble ha-bubble--assistant">
        ${bodyHtml}
        ${widgetHtml}
        ${woundThumbsHtml}
        ${renderProposedActionCard(resolvedAction)}
        ${navBtnHtml}
        ${citationsHtml}
        <div class="ha-msg-footer">
          <div class="ha-meta-right">
            <button type="button" class="ha-listen-btn ${isThisMsgSpeaking ? 'is-playing' : ''}" data-speak-id="${escapeHtml(m.id || '')}" data-speak-text="${escapeHtml(m.text)}" data-speak-lang="${escapeHtml(m.lang || preferredLang || 'en')}" aria-label="${isThisMsgSpeaking ? 'Stop audio playback' : 'Listen to response'}" aria-pressed="${isThisMsgSpeaking}">
              ${isThisMsgSpeaking ? `${haIcon('stop', 12)} Stop` : `${haIcon('volume', 12)} Listen`}
            </button>
            ${m.citations?.length && m.provenance ? renderProvenanceBadge(m.provenance) : ''}
          </div>
          <span>${escapeHtml(ts)}</span>
        </div>
      </div>
    </div>
  `;
}

export function renderAiAssistantPage(state) {
  const allActions = state.pendingAssistantActions || [];
  const actionsById = new Map(allActions.map((a) => [a.id, a]));
  const profile = state.fullProfile || {};
  const id = profile.identity || {};
  const meds = state.prescriptions || [];
  const activeSchedules = state.medicineSchedules || [];
  const allergies = profile.allergies || [];
  const conditions = profile.conditions || [];
  const apts = (state.smartAppointments || profile.appointments || []).filter((a) =>
    ['Upcoming', 'Confirmed', 'Rescheduled'].includes(a.status)
  );
  const glucose = (state.glucoseReadings || [])[0] || null;
  const latestRppg = (profile.vitals || []).find((v) => v.device_source === 'rppg_estimate') || null;

  const ageVal = id.age ?? state.patient?.age;
  const genderVal = id.sex_at_birth || id.gender_identity || state.patient?.sex || '—';
  const allergyNames = allergies.map((a) => a.allergen || a.substance || '').filter(Boolean);
  const medNames = Array.from(
    new Set([
      ...meds.map((m) => m.medication).filter(Boolean),
      ...activeSchedules.map((s) => s.medicine_name).filter(Boolean)
    ])
  );
  const medsSummary = medNames.length ? `${medNames.length} (${medNames.slice(0, 2).join(', ')})` : 'None recorded';

  const statusCls =
    connectionState.status === 'err' ? 'is-err' : connectionState.status === 'warn' ? 'is-warn' : '';
  const msgs = state.assistantMessages || [];

  const emptyHeroHtml = msgs.length
    ? ''
    : `
      <div class="ha-msg-row ha-msg-row--assistant">
        <div class="ha-bot-avatar" aria-hidden="true">${haIcon('bot', 17)}</div>
        <div class="ha-bubble ha-bubble--assistant">
          <p class="ha-msg-text">Hello! Ask me about your uploaded lab reports, medicines, appointments, or request changes to your profile, reminders, or settings. Every update asks for your approval first.</p>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button type="button" class="btn btn--secondary btn--sm" data-ha-quick-send="Set a reminder">Set a reminder</button>
            <button type="button" class="btn btn--secondary btn--sm" data-ha-quick-send="Show my latest blood report">Show my latest blood report</button>
            <button type="button" class="btn btn--secondary btn--sm" data-ha-quick-send="My age is 18. Update it.">Update my age</button>
          </div>
        </div>
      </div>
    `;

  return `
    <div class="ha-page">
      <header class="ha-header">
        <div class="ha-title-group">
          <h1 class="ha-title">Health Assistant</h1>
          <p class="ha-subtitle">Your AI Health Companion &bull; Ask &bull; Understand &bull; Manage</p>
          <span class="ha-status-pill ${statusCls}" id="ha-status-pill">
            <span class="ha-dot" aria-hidden="true"></span>
            <span id="ha-status-label">${escapeHtml(connectionState.label || 'Online')}</span>
          </span>
        </div>

        <div class="ha-header-actions">
          <div class="ha-lang-wrap" title="Select local Ollama model">
            ${haIcon('bot', 16)}
            <label for="assistant-model" class="visually-hidden">Local AI Model</label>
            <select id="assistant-model" class="ha-lang-select">
              <option value="qwen3.5:latest" ${selectedAiModel === 'qwen3.5:latest' ? 'selected' : ''}>Qwen 3.5 (Fastest · Recommended)</option>
              <option value="qwen3:4b" ${selectedAiModel === 'qwen3:4b' ? 'selected' : ''}>Qwen 3 4B (Compact · Thinking)</option>
            </select>
          </div>
          <div class="ha-lang-wrap">
            ${haIcon('globe', 16)}
            <label for="assistant-lang" class="visually-hidden">Conversation language</label>
            <select id="assistant-lang" class="ha-lang-select">
              <option value="en" ${state.preferredLanguage === 'en' ? 'selected' : ''}>English</option>
              <option value="te" ${state.preferredLanguage === 'te' ? 'selected' : ''}>Telugu (తెలుగు)</option>
              <option value="hi" ${state.preferredLanguage === 'hi' ? 'selected' : ''}>Hindi (हिन्दी)</option>
            </select>
          </div>
          <button type="button" class="ha-pill-control" id="ha-history-btn">
            ${haIcon('history', 16)} History
          </button>
          <button type="button" class="ha-new-chat-btn" id="assistant-new-btn">
            ${haIcon('plus', 16)} New Chat
          </button>
        </div>
      </header>

      <div class="ha-workspace">
        <div class="ha-chat-cell">
        <section class="ha-chat-shell" aria-label="Health Assistant conversation">
          <div id="assistant-thread" class="ha-thread" role="log" aria-live="polite" aria-label="Conversation messages">
            ${emptyHeroHtml}
            ${msgs.map((m) => renderMessageRow(m, actionsById, state.preferredLanguage)).join('')}
            ${isGenerating ? `
              <div id="ha-live-bubble" class="ha-msg-row ha-msg-row--assistant">
                <div class="ha-bot-avatar" aria-hidden="true">${haIcon('bot', 17)}</div>
                <div class="ha-bubble ha-bubble--assistant">
                  <p id="ha-live-bubble-text" class="ha-msg-text">${escapeHtml(liveStreamingText || 'Thinking...')}</p>
                </div>
              </div>` : ''}
          </div>

          <div class="ha-composer-wrap">
            <form id="assistant-form" class="ha-composer" novalidate>
              <button type="button" class="ha-icon-btn" id="assistant-attach-btn" aria-label="Attach report, prescription, or image">
                ${haIcon('clip', 19)}
              </button>
              <label for="assistant-input" class="visually-hidden">Type a message or ask anything about your health</label>
              <input id="assistant-input" class="ha-composer-input" placeholder="${DEFAULT_COMPOSER_PLACEHOLDER}" autocomplete="off">
              <button type="button" class="ha-icon-btn" id="assistant-camera-btn" aria-label="Capture photo with camera">
                ${haIcon('camera', 19)}
              </button>
              <button type="button" class="ha-icon-btn ${isRecordingMic ? 'is-recording' : ''}" id="voice-mic-btn" aria-label="${isRecordingMic ? 'Stop microphone recording' : 'Voice input'}" aria-pressed="${isRecordingMic}">
                ${haIcon('mic', 19)}
              </button>
              <button type="${isGenerating ? 'button' : 'submit'}" class="ha-send-btn ${isGenerating ? 'is-stop' : ''}" id="assistant-send-btn" data-action="${isGenerating ? 'stop' : 'send'}" aria-label="${isGenerating ? 'Stop generating' : 'Send message'}" title="${isGenerating ? 'Stop' : 'Send'}">
                ${haIcon(isGenerating ? 'stop' : 'send', isGenerating ? 15 : 18)}
              </button>
            </form>
          </div>
        </section>
        </div>

        <aside class="ha-side-rail" aria-label="Authorized Health Context and Quick Actions">
          <section class="ha-side-card" aria-labelledby="ha-ctx-heading">
            <div class="ha-side-head">
              <h2 id="ha-ctx-heading" class="ha-side-title">${haIcon('user', 17)} Your Health Context</h2>
              <a href="#/profile" class="ha-link-btn">View Profile</a>
            </div>
            <dl class="ha-kv-list num-tabular">
              <div class="ha-kv-row"><dt>Age</dt><dd>${ageVal ? `${escapeHtml(String(ageVal))} years` : '—'}</dd></div>
              <div class="ha-kv-row"><dt>Gender</dt><dd>${escapeHtml(String(genderVal))}</dd></div>
              <div class="ha-kv-row"><dt>Allergies</dt><dd>${allergyNames.length ? escapeHtml(allergyNames.join(', ')) : 'None'}</dd></div>
              <div class="ha-kv-row"><dt>Active Medicines</dt><dd>${escapeHtml(medsSummary)}</dd></div>
            </dl>
            <details style="font-size:12px;color:var(--color-text-secondary);">
              <summary style="cursor:pointer;font-weight:500;color:var(--color-teal-hover);">More health details</summary>
              <div class="num-tabular" style="padding-top:8px;display:grid;gap:4px;">
                <div><strong>Conditions:</strong> ${conditions.length ? escapeHtml(conditions.map((c) => c.condition_name).join(', ')) : 'None recorded'}</div>
                <div><strong>Next Appointment:</strong> ${apts[0] ? `${escapeHtml(apts[0].title)} (${escapeHtml(apts[0].scheduled_at.slice(0, 10))})` : 'None scheduled'}</div>
                <div><strong>Vitals:</strong> Glucose ${glucose ? `${escapeHtml(String(glucose.display_value))} ${escapeHtml(glucose.unit)}` : '—'} &bull; Pulse ${latestRppg?.pulse_bpm ? `${latestRppg.pulse_bpm} BPM` : '—'}</div>
              </div>
            </details>
          </section>

          <section class="ha-side-card" aria-labelledby="ha-qa-heading">
            <div class="ha-side-head">
              <h2 id="ha-qa-heading" class="ha-side-title">${haIcon('bolt', 17)} Quick Actions</h2>
            </div>
            <div class="ha-quick-list">
              <button type="button" class="ha-quick-item" id="qa-medicine-reminder">
                <span class="ha-quick-left"><span class="ha-quick-ico">${haIcon('calendar', 17)}</span><span>Set Medicine Reminder</span></span>
                <span class="ha-chevron">${haIcon('chevron', 15)}</span>
              </button>
              <button type="button" class="ha-quick-item" id="qa-update-profile">
                <span class="ha-quick-left"><span class="ha-quick-ico">${haIcon('user', 17)}</span><span>Update My Profile</span></span>
                <span class="ha-chevron">${haIcon('chevron', 15)}</span>
              </button>
              <button type="button" class="ha-quick-item" id="qa-analyse-report">
                <span class="ha-quick-left"><span class="ha-quick-ico">${haIcon('doc', 17)}</span><span>Analyse a Report / Prescription</span></span>
                <span class="ha-chevron">${haIcon('chevron', 15)}</span>
              </button>
              <button type="button" class="ha-quick-item" id="qa-track-wound">
                <span class="ha-quick-left"><span class="ha-quick-ico">${haIcon('camera', 17)}</span><span>Track a Wound (Photo)</span></span>
                <span class="ha-chevron">${haIcon('chevron', 15)}</span>
              </button>
              <button type="button" class="ha-quick-item" id="qa-change-language">
                <span class="ha-quick-left"><span class="ha-quick-ico">${haIcon('lang', 17)}</span><span>Change Language</span></span>
                <span class="ha-chevron">${haIcon('chevron', 15)}</span>
              </button>
            </div>
          </section>
        </aside>
      </div>
    </div>
  `;
}

export function bindAiAssistantPage(root, store) {
  const threadEl = root.querySelector('#assistant-thread');
  if (threadEl) threadEl.scrollTop = threadEl.scrollHeight;

  apiClient
    .getAiStatus()
    .then((s) => {
      const ok = s?.connection_status === 'connected' || s?.connection_status === 'fallback_active' || s?.reachable;
      const activeModel = (s?.provider === 'ollama' ? selectedAiModel : null) || s?.active_model || s?.model || selectedAiModel;
      const ragReady = Boolean(s?.embed_model_available);
      connectionState = ok
        ? { status: 'ok', label: ragReady ? `Online · ${activeModel} + RAG` : `Online · ${activeModel}` }
        : { status: 'warn', label: 'Limited Connection' };
      const pill = document.getElementById('ha-status-pill');
      const lbl = document.getElementById('ha-status-label');
      if (pill) {
        pill.classList.remove('is-warn', 'is-err');
        if (connectionState.status === 'warn') pill.classList.add('is-warn');
      }
      if (lbl) lbl.textContent = connectionState.label;
    })
    .catch(() => {
      connectionState = { status: 'err', label: 'Offline' };
      document.getElementById('ha-status-pill')?.classList.add('is-err');
      const lbl = document.getElementById('ha-status-label');
      if (lbl) lbl.textContent = 'Offline';
    });

  root.querySelector('#assistant-model')?.addEventListener('change', (e) => {
    selectedAiModel = e.target.value || 'qwen3.5:latest';
    const lbl = document.getElementById('ha-status-label');
    if (lbl && connectionState.status === 'ok') {
      const hasRag = connectionState.label.includes('+ RAG');
      connectionState.label = hasRag ? `Online · ${selectedAiModel} + RAG` : `Online · ${selectedAiModel}`;
      lbl.textContent = connectionState.label;
    }
    showToast(`Model switched to ${e.target.options[e.target.selectedIndex]?.text || selectedAiModel}.`);
  });

  root.querySelector('#assistant-lang')?.addEventListener('change', (e) => {
    store.setLanguage(e.target.value);
    showToast(`Language changed to ${e.target.options[e.target.selectedIndex]?.text || e.target.value}.`);
  });

  const createNewChat = async () => {
    try {
      const res = await apiClient.createConversation('New Health Discussion');
      store.setAssistantThread(res.conversation.id, []);
      await store.refreshFromBackend();
    } catch (err) {
      showToast(err.message || 'Unable to create conversation.');
    }
  };
  root.querySelector('#assistant-new-btn')?.addEventListener('click', createNewChat);

  const setComposerPlaceholder = (text) => {
    const inp = document.getElementById('assistant-input');
    if (inp) inp.placeholder = text || DEFAULT_COMPOSER_PLACEHOLDER;
  };

  const setComposerGenerating = (generating) => {
    const sendBtn = document.getElementById('assistant-send-btn');
    if (!sendBtn) return;
    if (generating) {
      sendBtn.type = 'button';
      sendBtn.classList.add('is-stop');
      sendBtn.setAttribute('data-action', 'stop');
      sendBtn.setAttribute('aria-label', 'Stop generating');
      sendBtn.setAttribute('title', 'Stop');
      sendBtn.innerHTML = haIcon('stop', 15);
    } else {
      sendBtn.type = 'submit';
      sendBtn.classList.remove('is-stop');
      sendBtn.setAttribute('data-action', 'send');
      sendBtn.setAttribute('aria-label', 'Send message');
      sendBtn.setAttribute('title', 'Send');
      sendBtn.innerHTML = haIcon('send', 18);
    }
  };

  const setListenButtonState = (btn, playing) => {
    if (!btn) return;
    btn.classList.toggle('is-playing', playing);
    btn.setAttribute('aria-pressed', String(playing));
    btn.setAttribute('aria-label', playing ? 'Stop audio playback' : 'Listen to response');
    btn.innerHTML = playing ? `${haIcon('stop', 12)} Stop` : `${haIcon('volume', 12)} Listen`;
  };

  const stopAudioPlayback = () => {
    if (activeTtsAbort) {
      activeTtsAbort.abort();
      activeTtsAbort = null;
    }
    if (activeAudio) {
      try { activeAudio.pause(); activeAudio.src = ''; } catch {}
      activeAudio = null;
    }
    if (activeAudioUrl) {
      URL.revokeObjectURL(activeAudioUrl);
      activeAudioUrl = null;
    }
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    if (activeSpeakingBtn) {
      setListenButtonState(activeSpeakingBtn, false);
      activeSpeakingBtn = null;
    }
    if (activeSpeakingMsgId) {
      document.querySelectorAll(`[data-speak-id="${activeSpeakingMsgId}"]`).forEach((b) => setListenButtonState(b, false));
      activeSpeakingMsgId = null;
    }
  };

  const speakText = async (text, lang = 'en', btn = null) => {
    if (!text?.trim()) return;
    const msgId = btn?.getAttribute('data-speak-id') || null;
    const isSameBtn = (btn && activeSpeakingBtn === btn) || (msgId && activeSpeakingMsgId === msgId);
    if (isSameBtn) {
      stopAudioPlayback();
      return;
    }
    stopAudioPlayback();
    activeSpeakingBtn = btn;
    activeSpeakingMsgId = msgId;
    setListenButtonState(btn, true);
    activeTtsAbort = new AbortController();
    try {
      const blob = await apiClient.synthesizeSpeech(text, lang, 1.0, activeTtsAbort.signal);
      if (activeSpeakingBtn !== btn && (!msgId || activeSpeakingMsgId !== msgId)) return;
      activeAudioUrl = URL.createObjectURL(blob);
      activeAudio = new Audio(activeAudioUrl);
      activeAudio.onended = () => stopAudioPlayback();
      activeAudio.onerror = () => stopAudioPlayback();
      await activeAudio.play();
    } catch (err) {
      if (err?.name === 'AbortError') return;
      if (typeof window !== 'undefined' && window.speechSynthesis) {
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = lang === 'hi' ? 'hi-IN' : lang === 'te' ? 'te-IN' : 'en-IN';
        utter.onend = () => stopAudioPlayback();
        utter.onerror = () => stopAudioPlayback();
        window.speechSynthesis.speak(utter);
      } else {
        stopAudioPlayback();
        showToast(`Voice playback unavailable: ${err.message}`);
      }
    }
  };

  root.querySelectorAll('[data-speak-text]').forEach((btn) => {
    const msgId = btn.getAttribute('data-speak-id');
    if (msgId && activeSpeakingMsgId === msgId) {
      activeSpeakingBtn = btn;
      setListenButtonState(btn, true);
    }
    btn.addEventListener('click', () => {
      speakText(btn.getAttribute('data-speak-text'), btn.getAttribute('data-speak-lang') || 'en', btn);
    });
  });

  // Microphone Input (beside Camera)
  root.querySelector('#voice-mic-btn')?.addEventListener('click', async () => {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      showToast('Microphone recording is not supported in this browser.');
      return;
    }
    if (activeMediaRecorder && activeMediaRecorder.state === 'recording') {
      activeMediaRecorder.stop();
      return;
    }
    try {
      stopAudioPlayback();
      activeMediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      activeMediaRecorder = new MediaRecorder(activeMediaStream);
      isRecordingMic = true;
      root.querySelector('#voice-mic-btn')?.classList.add('is-recording');
      setComposerPlaceholder('Listening... Tap Microphone again when done.');

      activeMediaRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunks.push(e.data);
      };
      activeMediaRecorder.onstop = async () => {
        isRecordingMic = false;
        activeMediaStream?.getTracks().forEach((t) => t.stop());
        activeMediaStream = null;
        document.getElementById('voice-mic-btn')?.classList.remove('is-recording');
        const blob = new Blob(chunks, { type: 'audio/webm' });
        if (blob.size < 200) {
          setComposerPlaceholder('');
          return;
        }
        setComposerPlaceholder('Transcribing speech...');
        try {
          const lang = store.getState().preferredLanguage || 'auto';
          const res = await apiClient.transcribeVoice(blob, lang);
          setComposerPlaceholder('');
          const inp = document.getElementById('assistant-input');
          if (inp && res.text) {
            inp.value = res.text;
            inp.focus();
            showToast(`Transcribed: "${res.text}"`);
          }
        } catch (err) {
          setComposerPlaceholder('');
          showToast(err.message || 'Voice transcription unavailable.');
        }
      };
      activeMediaRecorder.start();
    } catch (err) {
      isRecordingMic = false;
      setComposerPlaceholder('');
      showToast(`Microphone permission error: ${err.message}`);
    }
  });

  // Inline Quick Choice & Retry Handlers
  root.querySelectorAll('[data-ha-quick-send]').forEach((btn) => {
    btn.addEventListener('click', () => {
      submitPrompt(btn.getAttribute('data-ha-quick-send'));
    });
  });

  root.querySelectorAll('[data-ha-retry]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const retryText = btn.getAttribute('data-ha-retry');
      store.state.assistantMessages = (store.state.assistantMessages || []).filter((m) => !m.meta?.error);
      submitPrompt(retryText);
    });
  });

  // Pending Action Inline Controls (Apply Change & Cancel)
  root.querySelectorAll('[data-ha-apply]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-ha-apply');
      btn.disabled = true;
      try {
        let override = null;
        const ampmSel = root.querySelector(`[data-ha-ampm="${id}"]`);
        if (ampmSel) {
          const actionObj = (store.getState().pendingAssistantActions || []).find((a) => a.id === id);
          const curTime = String(actionObj?.proposed?.reminder_time || '12:00');
          const [hhStr, mmStr] = curTime.split(':');
          let hh = Number(hhStr || 12);
          if (ampmSel.value === 'PM' && hh < 12) hh += 12;
          if (ampmSel.value === 'AM' && hh >= 12) hh -= 12;
          override = {
            reminder_time: `${String(hh).padStart(2, '0')}:${String(mmStr || '00').padStart(2, '0')}`,
            time_ambiguous: false
          };
        }
        const res = await apiClient.applyAssistantAction(id, override);
        if (res.client_effect) {
          applyClientEffect(store, res.client_effect);
        }
        let convId = store.getState().activeConversationId;
        if (!convId) {
          const created = await apiClient.createConversation(res.execution_result.slice(0, 48)).catch(() => null);
          convId = created?.conversation?.id || null;
          if (convId) store.state.activeConversationId = convId;
        }
        if (convId) {
          await apiClient.appendConversationMessage(
            convId,
            'assistant',
            res.execution_result,
            store.getState().preferredLanguage || 'en',
            { actionOutcome: 'applied', actionId: id }
          ).catch(() => {});
        }
        await store.refreshFromBackend();
        showToast('Applied & verified.');
      } catch (err) {
        btn.disabled = false;
        showToast(err.message || 'Unable to apply change.');
      }
    });
  });

  root.querySelectorAll('[data-ha-cancel]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-ha-cancel');
      btn.disabled = true;
      try {
        await apiClient.cancelAssistantAction(id);
        const convId = store.getState().activeConversationId;
        if (convId) {
          await apiClient.appendConversationMessage(
            convId,
            'assistant',
            'Cancelled. No changes were made.',
            store.getState().preferredLanguage || 'en',
            { actionOutcome: 'cancelled', actionId: id }
          ).catch(() => {});
        }
        await store.refreshFromBackend();
        showToast('Change cancelled.');
      } catch (err) {
        btn.disabled = false;
        showToast(err.message || 'Unable to cancel change.');
      }
    });
  });

  // Attachment & OCR Analysis Modal
  const openAttachmentModal = (defaultType = 'Auto') => {
    const existingDocs = store.getState().documents || [];
    openModal({
      title: 'Analyse a Report, Prescription, or Photo',
      bodyHtml: `
        <div style="display:grid;gap:14px;">
          ${existingDocs.length && defaultType === 'Auto' ? `
            <div>
              <strong style="font-size:13px;">Explain an existing saved record</strong>
              <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;">
                ${existingDocs.slice(0, 4).map((d) => `
                  <button type="button" class="btn btn--secondary btn--sm" data-ha-explain-doc="${escapeHtml(d.name)}">${escapeHtml(d.name)}</button>
                `).join('')}
              </div>
            </div>
            <hr style="border:0;border-top:1px solid var(--color-border-subtle);margin:0;">
          ` : ''}
          <form id="ha-attach-form" style="display:grid;gap:10px;">
            <label for="ha-att-type" class="field__label">Record Type</label>
            <select id="ha-att-type" class="field__select">
              <option value="Auto" ${defaultType === 'Auto' ? 'selected' : ''}>Report / Prescription (Image or PDF)</option>
              <option value="Medicine Photo">Medicine Package Photo</option>
              <option value="Wound Progress" ${defaultType === 'Wound Progress' ? 'selected' : ''}>Wound Photograph</option>
            </select>
            <label for="ha-att-file" class="field__label">Choose File (PDF, PNG, JPG, WEBP)</label>
            <input id="ha-att-file" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" class="field__input" required>
            <button type="submit" class="btn btn--primary btn--sm" autofocus>Upload &amp; Analyse</button>
          </form>
        </div>
      `
    });
    document.querySelectorAll('[data-ha-explain-doc]').forEach((docBtn) => {
      docBtn.addEventListener('click', () => {
        const docName = docBtn.getAttribute('data-ha-explain-doc');
        closeModal();
        submitPrompt(`Explain my uploaded record: ${docName}`);
      });
    });
    document.getElementById('ha-attach-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const f = document.getElementById('ha-att-file')?.files?.[0];
      const rtype = document.getElementById('ha-att-type')?.value || 'Auto';
      if (!f) return;
      try {
        let convId = store.getState().activeConversationId || '';
        if (!convId) {
          const created = await apiClient.createConversation(`Attachment: ${f.name}`).catch(() => null);
          convId = created?.conversation?.id || '';
          if (convId) store.state.activeConversationId = convId;
        }
        const res = await apiClient.analyzeAssistantAttachment(f, rtype, convId);
        closeModal();
        const extra = res.matched_medicine
          ? `\nMatched Medicine: ${res.matched_medicine.generic_name} — ${res.matched_medicine.plain_summary_en}`
          : '';
        const textPreview = res.extracted_text ? `\n\nExtracted text preview:\n${res.extracted_text.slice(0, 400)}` : '';
        const summaryText = `${res.summary}${extra}${textPreview}`;
        if (convId) {
          await apiClient.appendConversationMessage(convId, 'assistant', summaryText, store.getState().preferredLanguage || 'en').catch(() => {});
        }
        await store.refreshFromBackend();
        if (res.pending_action && !(store.getState().assistantMessages || []).some((m) => m.pending_action?.id === res.pending_action.id)) {
          store.addAssistantMessage({
            id: `att-${Date.now()}`,
            sender: 'assistant',
            lang: store.getState().preferredLanguage || 'en',
            text: summaryText,
            provenance: 'extracted',
            pending_action: res.pending_action,
            created_at: new Date().toISOString()
          });
        }
      } catch (err) {
        showToast(err.message || 'Attachment analysis failed.');
      }
    });
  };
  root.querySelector('#assistant-attach-btn')?.addEventListener('click', () => openAttachmentModal('Auto'));

  // Explicit Camera Capture
  const openCameraModal = async (defaultType = 'Auto') => {
    if (!navigator.mediaDevices?.getUserMedia) {
      openAttachmentModal(defaultType);
      return;
    }
    openModal({
      title: defaultType === 'Wound Progress' ? 'Track Wound Photograph' : 'Camera Capture',
      bodyHtml: `
        <div style="display:grid;gap:12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="badge badge--warning">Camera Active</span>
            <select id="ha-cam-type" class="field__select" style="width:auto;" aria-label="Photo record type">
              <option value="Auto" ${defaultType === 'Auto' ? 'selected' : ''}>Report / Medicine Photo</option>
              <option value="Wound Progress" ${defaultType === 'Wound Progress' ? 'selected' : ''}>Wound Photograph</option>
            </select>
          </div>
          <p class="card-subtitle">Use bright, even lighting and similar camera distance. Captured wound photos require your approval before saving and are never auto-diagnosed.</p>
          <video id="ha-cam-video" autoplay playsinline style="width:100%;max-height:260px;border-radius:8px;background:#000;"></video>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn btn--primary btn--sm" id="ha-cam-snap" autofocus>Capture &amp; Review</button>
            <button type="button" class="btn btn--secondary btn--sm" id="ha-cam-upload-alt">Upload File Instead</button>
            <button type="button" class="btn btn--tertiary btn--sm" id="ha-cam-close">Stop Camera</button>
          </div>
        </div>
      `
    });
    const stopCam = () => {
      if (activeCameraStream) {
        activeCameraStream.getTracks().forEach((t) => t.stop());
        activeCameraStream = null;
      }
    };
    try {
      activeCameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
      const videoEl = document.getElementById('ha-cam-video');
      if (videoEl) videoEl.srcObject = activeCameraStream;
    } catch (err) {
      stopCam();
      openAttachmentModal(defaultType);
      showToast(`Camera unavailable (${err.message}). Switched to file upload.`);
      return;
    }
    document.getElementById('ha-cam-upload-alt')?.addEventListener('click', () => {
      stopCam();
      openAttachmentModal(document.getElementById('ha-cam-type')?.value || defaultType);
    });
    document.getElementById('ha-cam-close')?.addEventListener('click', () => {
      stopCam();
      closeModal();
    });
    document.querySelector('[data-modal-close]')?.addEventListener('click', stopCam, { once: true });
    document.getElementById('ha-cam-snap')?.addEventListener('click', async () => {
      const videoEl = document.getElementById('ha-cam-video');
      if (!videoEl) return;
      const canvas = document.createElement('canvas');
      canvas.width = videoEl.videoWidth || 640;
      canvas.height = videoEl.videoHeight || 480;
      canvas.getContext('2d').drawImage(videoEl, 0, 0);
      const blob = await new Promise((r) => canvas.toBlob(r, 'image/jpeg', 0.9));
      const rtype = document.getElementById('ha-cam-type')?.value || 'Auto';
      stopCam();
      closeModal();
      if (blob) {
        try {
          const file = new File([blob], `capture-${Date.now()}.jpg`, { type: 'image/jpeg' });
          let convId = store.getState().activeConversationId || '';
          const res = await apiClient.analyzeAssistantAttachment(file, rtype, convId);
          await store.refreshFromBackend();
          store.addAssistantMessage({
            id: `cam-${Date.now()}`,
            sender: 'assistant',
            lang: store.getState().preferredLanguage || 'en',
            text: res.summary + (res.extracted_text ? `\n\nExtracted text:\n${res.extracted_text.slice(0, 400)}` : ''),
            provenance: 'extracted',
            pending_action: res.pending_action || null,
            created_at: new Date().toISOString()
          });
        } catch (err) {
          showToast(err.message || 'Capture analysis failed.');
        }
      }
    });
  };
  root.querySelector('#assistant-camera-btn')?.addEventListener('click', () => openCameraModal('Auto'));

  // Quick Actions (Right Sidebar)
  root.querySelector('#qa-medicine-reminder')?.addEventListener('click', () => {
    submitPrompt('Set a reminder');
  });

  root.querySelector('#qa-update-profile')?.addEventListener('click', () => {
    openModal({
      title: 'Prepare Profile Update',
      bodyHtml: `
        <form id="qa-prof-form" style="display:grid;gap:10px;">
          <label for="qa-prof-field" class="field__label">Field to Update</label>
          <select id="qa-prof-field" class="field__select">
            <option value="age">Age (Date of Birth stays unchanged)</option>
            <option value="weight">Weight (kg)</option>
            <option value="height">Height (cm)</option>
            <option value="phone">Phone Number</option>
            <option value="blood group">Blood Group</option>
          </select>
          <label for="qa-prof-val" class="field__label">New Value</label>
          <input id="qa-prof-val" class="field__input" placeholder="e.g., 18" required autofocus>
          <button type="submit" class="btn btn--primary btn--sm">Preview Update</button>
        </form>
      `
    });
    document.getElementById('qa-prof-form')?.addEventListener('submit', (e) => {
      e.preventDefault();
      const f = document.getElementById('qa-prof-field').value;
      const v = document.getElementById('qa-prof-val').value.trim();
      closeModal();
      submitPrompt(`Update my ${f} to ${v}.`);
    });
  });

  root.querySelector('#qa-analyse-report')?.addEventListener('click', () => openAttachmentModal('Auto'));
  root.querySelector('#qa-track-wound')?.addEventListener('click', () => openCameraModal('Wound Progress'));
  root.querySelector('#qa-change-language')?.addEventListener('click', () => {
    openModal({
      title: 'Select Assistant Language',
      bodyHtml: `
        <div style="display:grid;gap:8px;">
          <button type="button" class="btn btn--secondary btn--sm" data-pick-lang="en">English</button>
          <button type="button" class="btn btn--secondary btn--sm" data-pick-lang="te">Telugu (తెలుగు)</button>
          <button type="button" class="btn btn--secondary btn--sm" data-pick-lang="hi">Hindi (हिन्दी)</button>
        </div>
      `
    });
    document.querySelectorAll('[data-pick-lang]').forEach((b) => {
      b.addEventListener('click', () => {
        store.setLanguage(b.getAttribute('data-pick-lang'));
        closeModal();
      });
    });
  });

  // Conversation History Dialog (Persistent SQLite CRUD + Clear All with explicit confirm)
  root.querySelector('#ha-history-btn')?.addEventListener('click', () => {
    const renderConvItems = (q = '') => {
      const st = store.getState();
      const convs = st.conversations || [];
      const activeConvId = st.activeConversationId || '';
      const filtered = convs.filter((c) => !q || String(c.title || '').toLowerCase().includes(q.toLowerCase()));
      return filtered.length
        ? filtered.map((c) => `
            <div style="display:flex;gap:6px;align-items:center;">
              <button type="button" class="btn btn--sm ${c.id === activeConvId ? 'btn--primary' : 'btn--secondary'}" style="flex:1;justify-content:space-between;" data-m-conv-select="${escapeHtml(c.id)}">
                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(c.title)}</span>
                <span style="font-size:11px;opacity:0.8;flex-shrink:0;">${escapeHtml(String(c.updated_at || '').slice(0, 10))}</span>
              </button>
              <button type="button" class="btn btn--secondary btn--sm" data-m-conv-rename="${escapeHtml(c.id)}" aria-label="Rename conversation">Rename</button>
              <button type="button" class="btn btn--danger btn--sm" data-m-conv-del="${escapeHtml(c.id)}" aria-label="Delete conversation">Delete</button>
            </div>`).join('')
        : '<p class="card-subtitle">No saved conversations.</p>';
    };

    openModal({
      title: 'Conversation History & Assistant Tools',
      bodyHtml: `
        <div style="display:grid;gap:14px;">
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <input type="search" id="m-conv-search" class="field__input" style="flex:1;" placeholder="Search history..." value="${escapeHtml(convSearchQuery)}" autofocus>
            <button type="button" class="btn btn--primary btn--sm" id="m-conv-new">+ New Chat</button>
            <button type="button" class="btn btn--secondary btn--sm" id="m-ha-summary">Weekly Summary</button>
            <button type="button" class="btn btn--danger btn--sm" id="m-ha-delete-all">Delete All History</button>
          </div>
          <div id="m-conv-list" style="display:grid;gap:6px;max-height:260px;overflow-y:auto;">
            ${renderConvItems(convSearchQuery)}
          </div>
          <details style="font-size:13px;">
            <summary style="cursor:pointer;font-weight:600;color:var(--color-navy-900);">Search Medical Knowledge &amp; Records (Qdrant)</summary>
            <form id="m-rag-form" style="display:flex;gap:6px;margin-top:8px;">
              <input id="m-rag-q" class="field__input" placeholder="Search uploaded reports or knowledge..." required>
              <button type="submit" class="btn btn--secondary btn--sm">Search</button>
            </form>
            <div id="m-rag-out" style="margin-top:8px;display:grid;gap:6px;"></div>
          </details>
        </div>
      `
    });

    const wireConvListButtons = () => {
      document.querySelectorAll('[data-m-conv-select]').forEach((b) => {
        b.addEventListener('click', async () => {
          try {
            const id = b.getAttribute('data-m-conv-select');
            const thread = await apiClient.getConversation(id);
            closeModal();
            store.setAssistantThread(
              id,
              (thread.messages || []).map((m) => ({
                id: m.id,
                sender: m.role === 'user' ? 'user' : 'assistant',
                lang: m.language || 'en',
                text: m.content,
                citations: m.citations || [],
                provenance: m.provenance || 'ai_suggested',
                created_at: m.created_at || '',
                pending_action: m.pending_action || null,
                meta: m.meta || {}
              }))
            );
          } catch (err) {
            showToast(err.message || 'Unable to load conversation.');
          }
        });
      });
      document.querySelectorAll('[data-m-conv-rename]').forEach((b) => {
        b.addEventListener('click', async () => {
          const id = b.getAttribute('data-m-conv-rename');
          const next = window.prompt('Rename conversation:');
          if (!next?.trim()) return;
          try {
            await apiClient.renameConversation(id, next.trim());
            await store.refreshFromBackend();
            const box = document.getElementById('m-conv-list');
            if (box) {
              box.innerHTML = renderConvItems(convSearchQuery);
              wireConvListButtons();
            }
            showToast('Conversation renamed.');
          } catch (err) {
            showToast(err.message || 'Unable to rename conversation.');
          }
        });
      });
      document.querySelectorAll('[data-m-conv-del]').forEach((b) => {
        b.addEventListener('click', async () => {
          if (!window.confirm('Delete this conversation and all its messages permanently?')) return;
          try {
            const delId = b.getAttribute('data-m-conv-del');
            await apiClient.deleteConversation(delId);
            if (store.state.activeConversationId === delId) {
              store.state.activeConversationId = null;
            }
            await store.refreshFromBackend();
            const box = document.getElementById('m-conv-list');
            if (box) {
              box.innerHTML = renderConvItems(convSearchQuery);
              wireConvListButtons();
            }
            showToast('Conversation deleted.');
          } catch (err) {
            showToast(err.message || 'Unable to delete conversation.');
          }
        });
      });
    };
    wireConvListButtons();

    document.getElementById('m-conv-search')?.addEventListener('input', (e) => {
      convSearchQuery = e.target.value;
      const box = document.getElementById('m-conv-list');
      if (box) {
        box.innerHTML = renderConvItems(convSearchQuery);
        wireConvListButtons();
      }
    });
    document.getElementById('m-conv-new')?.addEventListener('click', async () => {
      closeModal();
      await createNewChat();
    });
    document.getElementById('m-ha-delete-all')?.addEventListener('click', async () => {
      if (!window.confirm('Delete ALL saved Health Assistant conversations permanently? Your medical records and profile are not deleted.')) return;
      try {
        await apiClient.clearAllConversations();
        store.state.activeConversationId = null;
        store.state.conversations = [];
        store.state.assistantMessages = [];
        await store.refreshFromBackend();
        closeModal();
        showToast('All conversation history deleted.');
      } catch (err) {
        showToast(err.message || 'Unable to delete conversation history.');
      }
    });
    document.getElementById('m-ha-summary')?.addEventListener('click', async () => {
      try {
        const s = await apiClient.getAssistantSummary('weekly');
        closeModal();
        store.addAssistantMessage({
          id: `sum-${Date.now()}`,
          sender: 'assistant',
          lang: store.getState().preferredLanguage || 'en',
          text: [
            'Weekly Health Summary (Saved Records Only):',
            `- Documents: ${s.recent_documents?.length || 0}`,
            `- Upcoming Appointments: ${s.upcoming_appointments?.length || 0}`,
            `- Recorded Medicines: ${s.recorded_medicines?.length || 0}`,
            `- Doses Taken: ${s.completed_doses || 0} (Pending: ${s.pending_doses || 0})`,
            `- Glucose Readings: ${s.recent_glucose?.length || 0} | Recent Vitals: ${s.recent_vitals?.length || 0}`,
            `- Active Wound Cases: ${s.active_wounds || 0}`,
            s.disclaimer
          ].join('\n'),
          provenance: 'patient_provided',
          created_at: new Date().toISOString()
        });
      } catch (err) {
        showToast(err.message || 'Unable to load summary.');
      }
    });
    document.getElementById('m-rag-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const q = document.getElementById('m-rag-q')?.value.trim();
      const out = document.getElementById('m-rag-out');
      if (!q || !out) return;
      try {
        const pid = store.getState().patient?.patient_id || store.getState().patient?.id || null;
        const res = await apiClient.searchRag(q, pid);
        out.innerHTML = res.chunks?.length
          ? res.chunks.map((c) => {
              const kind = c.source_type === 'approved_medical_knowledge' ? 'Approved Knowledge' : 'Patient Record';
              const scoreTxt = c.score != null ? ` · ${(Number(c.score) * 100).toFixed(0)}%` : '';
              return `<div class="surface-card surface-card--subtle" style="padding:8px;"><strong>${escapeHtml(c.file_name)}</strong> <span class="badge badge--evidence" style="margin-left:4px;">${escapeHtml(kind + scoreTxt)}</span><div>${escapeHtml(c.text.slice(0, 160))}...</div></div>`;
            }).join('')
          : '<p class="card-subtitle">No matching record chunks found.</p>';
      } catch (err) {
        out.innerHTML = `<p class="card-subtitle">${escapeHtml(err.message || 'Search failed')}</p>`;
      }
    });
  });

  // Stop Streaming when Send button is in active Stop state
  root.querySelector('#assistant-send-btn')?.addEventListener('click', async (e) => {
    if (!isGenerating && e.currentTarget?.getAttribute('data-action') !== 'stop') return;
    e.preventDefault();
    activeStreamCtrl?.abort();
    if (activeRequestId) {
      await apiClient.cancelAiRequest(activeRequestId).catch(() => {});
    }
  });

  const resolveConvId = () => {
    const st = store.getState();
    const cid = st.activeConversationId;
    if (!cid) return null;
    if (Array.isArray(st.conversations) && st.conversations.length > 0 && !st.conversations.some((c) => c.id === cid)) {
      store.state.activeConversationId = null;
      return null;
    }
    return cid;
  };

  async function submitPrompt(rawText) {
    const text = String(rawText || '').trim();
    if (isGenerating || !text) return;
    const lang = store.getState().preferredLanguage || 'en';
    isGenerating = true;
    liveStreamingText = '';
    activeStreamCtrl = new AbortController();
    activeRequestId = null;

    store.addAssistantMessage({
      id: `u-${Date.now()}`,
      sender: 'user',
      lang,
      text,
      provenance: 'patient_provided',
      created_at: new Date().toISOString()
    });
    setComposerGenerating(true);

    let streamedReply = '';
    let streamedCitations = [];
    let pendingActionMeta = null;
    let actionMeta = {};
    let convId = resolveConvId();

    const runStream = async (targetConvId) => {
      let streamError = null;
      await apiClient.streamAssistant(
        text,
        lang,
        targetConvId,
        {
          onMeta: (meta) => {
            if (meta.request_id) activeRequestId = meta.request_id;
            if (Array.isArray(meta.citations)) streamedCitations = meta.citations;
            if (meta.pending_action) pendingActionMeta = meta.pending_action;
            if (meta.meta) actionMeta = meta.meta;
            if (meta.conversation_id && meta.conversation_id !== store.getState().activeConversationId) {
              store.state.activeConversationId = meta.conversation_id;
            }
          },
          onDelta: (evt) => {
            streamedReply += evt.delta || '';
            liveStreamingText = streamedReply;
            const p = document.getElementById('ha-live-bubble-text');
            if (p) p.textContent = streamedReply;
            const th = document.getElementById('assistant-thread');
            if (th) th.scrollTop = th.scrollHeight;
          },
          onDone: (evt) => {
            streamedReply = evt.reply || streamedReply;
            liveStreamingText = streamedReply;
            if (Array.isArray(evt.citations)) streamedCitations = evt.citations;
            if (evt.pending_action) pendingActionMeta = evt.pending_action;
            if (evt.meta) actionMeta = evt.meta;
          },
          onError: (evt) => {
            streamError = evt.message || 'Streaming failed';
          }
        },
        activeStreamCtrl.signal,
        selectedAiModel
      );
      if (streamError) throw new Error(streamError);
    };

    try {
      try {
        await runStream(convId);
      } catch (streamErr) {
        if (convId && /not found|unauthorized|404/i.test(streamErr?.message || '')) {
          store.state.activeConversationId = null;
          convId = null;
          await runStream(null);
        } else {
          throw streamErr;
        }
      }

      isGenerating = false;
      liveStreamingText = '';
      if (actionMeta?.client_effect) {
        applyClientEffect(store, actionMeta.client_effect);
      }
      if (!streamedReply && !pendingActionMeta) {
        throw new Error('Empty response received from assistant.');
      }
      // Hydrate exact persisted thread & health context from backend SQLite
      await store.refreshFromBackend();
    } catch (err) {
      document.getElementById('ha-live-bubble')?.remove();
      if (err?.name === 'AbortError') {
        isGenerating = false;
        liveStreamingText = '';
        await store.refreshFromBackend();
        showToast('Generation stopped.');
      } else {
        try {
          let res;
          try {
            res = await apiClient.queryAssistant(text, lang, resolveConvId(), selectedAiModel);
          } catch (qErr) {
            if (/not found|unauthorized|404/i.test(qErr?.message || '')) {
              store.state.activeConversationId = null;
              res = await apiClient.queryAssistant(text, lang, null, selectedAiModel);
            } else {
              throw qErr;
            }
          }
          isGenerating = false;
          liveStreamingText = '';
          if (res.conversation_id) {
            store.state.activeConversationId = res.conversation_id;
          }
          if (res.meta?.client_effect) {
            applyClientEffect(store, res.meta.client_effect);
          }
          await store.refreshFromBackend();
        } catch (fallbackErr) {
          isGenerating = false;
          liveStreamingText = '';
          const errMsg = fallbackErr?.message || err?.message || 'Request failed.';
          store.addAssistantMessage({
            id: `err-${Date.now()}`,
            sender: 'assistant',
            lang,
            text: `Request failed: ${errMsg}`,
            created_at: new Date().toISOString(),
            meta: { error: true, retryText: text }
          });
          showToast(`Assistant error: ${errMsg}`);
        }
      }
    } finally {
      isGenerating = false;
      liveStreamingText = '';
      activeStreamCtrl = null;
      activeRequestId = null;
      setComposerGenerating(false);
      const inp = document.getElementById('assistant-input');
      if (inp) inp.focus();
      const th = document.getElementById('assistant-thread');
      if (th) th.scrollTop = th.scrollHeight;
    }
  }

  root.querySelector('#assistant-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const input = root.querySelector('#assistant-input');
    const val = input?.value?.trim() || '';
    if (!val || isGenerating) return;
    input.value = '';
    submitPrompt(val);
  });
}
