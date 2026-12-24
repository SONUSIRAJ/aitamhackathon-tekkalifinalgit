import { escapeHtml, icon, runWithButtonLoading, showToast } from '../utils/dom.js';
import { getInitials } from '../utils/format.js';
import { apiClient } from '../services/apiClient.js';
import { closeModal, openModal } from '../components/Modal.js';

let activeTab = 'account';
let settingsSearch = '';

const SETTINGS_CATALOG = [
  { label: 'Profile & Account Details', tab: 'account' },
  { label: 'Email Address & Verification', tab: 'account' },
  { label: 'Phone Number', tab: 'account' },
  { label: 'Date of Birth', tab: 'account' },
  { label: 'Change Password', tab: 'security' },
  { label: 'Two-Factor Authentication (2FA)', tab: 'security' },
  { label: 'Active Sessions & Devices', tab: 'security' },
  { label: 'Sign Out', tab: 'security' },
  { label: 'Medicine Reminders & Snooze', tab: 'notifications' },
  { label: 'Appointment Reminders', tab: 'notifications' },
  { label: 'Medical Records & Wound Updates', tab: 'notifications' },
  { label: 'Theme (Light / Dark / System)', tab: 'appearance' },
  { label: 'Font Size & Accessibility', tab: 'appearance' },
  { label: 'Application Language (EN / TE / HI)', tab: 'language' },
  { label: 'Date Format, Time Zone & Units', tab: 'language' },
  { label: 'Download My Data & Backup', tab: 'data' },
  { label: 'Delete Data / Account', tab: 'data' }
];

function maskEmail(email) {
  const s = String(email || '').trim();
  if (!s || !s.includes('@')) return '—';
  const [local, domain] = s.split('@');
  return `${local.slice(0, Math.min(2, local.length))}****@${domain}`;
}

function maskPhone(phone) {
  const s = String(phone || '').trim();
  if (!s) return '—';
  if (s.length <= 4) return '******';
  return `${s.slice(0, 3)} ******${s.slice(-4)}`;
}

function formatDobDisplay(dob) {
  if (!dob) return '—';
  const d = new Date(dob);
  if (Number.isNaN(d.getTime())) return dob;
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

function renderTabBody(state) {
  const profile = state.fullProfile || {};
  const id = profile.identity || {};
  const contact = profile.contact || {};
  const fullName = id.full_name || state.patient?.fullName || 'Patient';
  const patientId = profile.patient_id || state.patientId || state.patient?.id || '';
  const photoUrl = id.photo_url || id.google_photo_url || '';
  const isVerified = id.verification_status === 'clinician_verified';
  const isAuth = Boolean(state.authToken && state.backendOnline);

  if (activeTab === 'account') {
    return `
      <section class="st-card" aria-labelledby="st-acc-heading">
        <div class="st-card__head">
          <div class="st-card__title-row">
            ${icon('user', 'nav-link__icon')}
            <div>
              <h2 id="st-acc-heading" class="card-title">Profile &amp; Account</h2>
              <p class="card-subtitle">Update your personal information and account details.</p>
            </div>
          </div>
          <button type="button" class="btn btn--secondary btn--sm" id="st-edit-account-btn">
            ${icon('edit', 'ui-ico', 15)}
            Edit
          </button>
        </div>

        <div class="st-profile-summary">
          <div class="st-avatar">
            ${photoUrl ? `<img src="${escapeHtml(photoUrl)}" alt="${escapeHtml(fullName)}">` : `<span>${escapeHtml(getInitials(fullName))}</span>`}
          </div>
          <div>
            <div style="font-size:var(--text-md);font-weight:700;color:var(--color-navy-900);">${escapeHtml(fullName)}</div>
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:4px;">
              <span class="card-subtitle">Patient ID: <code class="mono-id num-tabular">${escapeHtml(patientId)}</code></span>
              <span class="st-verified-pill">${icon('check', 'ui-ico', 12)} ${isVerified ? 'Verified' : 'Active'}</span>
            </div>
          </div>
        </div>

        <div class="st-rows">
          <button type="button" class="st-row st-row--clickable" id="st-row-email">
            <span class="st-row__left">
              ${icon('mail', 'ui-ico', 16)}
              Email
            </span>
            <span class="st-row__value">${escapeHtml(maskEmail(contact.email || state.patient?.email))}</span>
            <span aria-hidden="true">${icon('chevronRight', 'ui-ico', 15)}</span>
          </button>

          <button type="button" class="st-row st-row--clickable" id="st-row-phone">
            <span class="st-row__left">
              ${icon('phone', 'ui-ico', 16)}
              Phone Number
            </span>
            <span class="st-row__value num-tabular">${escapeHtml(maskPhone(contact.primary_phone || state.patient?.phone))}</span>
            <span aria-hidden="true">${icon('chevronRight', 'ui-ico', 15)}</span>
          </button>

          <button type="button" class="st-row st-row--clickable" id="st-row-dob">
            <span class="st-row__left">
              ${icon('calendar', 'ui-ico', 16)}
              Date of Birth
            </span>
            <span class="st-row__value num-tabular">${escapeHtml(formatDobDisplay(id.date_of_birth))}</span>
            <span aria-hidden="true">${icon('chevronRight', 'ui-ico', 15)}</span>
          </button>
        </div>
      </section>
    `;
  }

  if (activeTab === 'security') {
    const sessions = profile.sessions || [];
    const twoFaEnabled = Boolean(profile.account?.two_factor_enabled);
    return `
      <section class="st-card" aria-labelledby="st-sec-heading">
        <div class="st-card__head">
          <div>
            <h2 id="st-sec-heading" class="card-title">Security &amp; Authentication</h2>
            <p class="card-subtitle">Manage your password, two-factor authentication, and active sessions.</p>
          </div>
          ${isAuth ? `<button type="button" class="btn btn--danger btn--sm" id="st-signout-btn">Sign Out</button>` : ''}
        </div>

        <div class="grid-2" style="margin-block-end:var(--space-5);">
          <form id="st-pw-form" class="sub-panel" style="display:grid;gap:var(--space-3);">
            <h3 class="card-title">Change Password</h3>
            <div class="field">
              <label class="field__label" for="st-pw-cur">Current password</label>
              <input id="st-pw-cur" type="password" class="field__input" autocomplete="current-password" placeholder="Enter current password" required ${!isAuth ? 'disabled' : ''}>
            </div>
            <div class="field">
              <label class="field__label" for="st-pw-new">New password (min 8 characters)</label>
              <input id="st-pw-new" type="password" class="field__input" autocomplete="new-password" placeholder="Minimum 8 characters" required minlength="8" ${!isAuth ? 'disabled' : ''}>
            </div>
            <div class="field">
              <label class="field__label" for="st-pw-conf">Confirm new password</label>
              <input id="st-pw-conf" type="password" class="field__input" autocomplete="new-password" placeholder="Re-enter new password" required minlength="8" ${!isAuth ? 'disabled' : ''}>
            </div>
            <div id="st-pw-msg" class="card-subtitle" aria-live="polite">
              ${!isAuth ? 'Sign in with an authenticated session to change your account password.' : ''}
            </div>
            <button type="submit" class="btn btn--primary btn--sm" id="st-pw-submit" ${!isAuth ? 'disabled' : ''}>Update Password</button>
          </form>

          <div class="sub-panel" style="display:grid;gap:var(--space-3);align-content:start;">
            <h3 class="card-title">Two-Factor Authentication</h3>
            <p class="card-subtitle">Add an extra verification step for sensitive clinical actions.</p>
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:var(--text-sm);">
              <input type="checkbox" id="st-2fa-toggle" ${twoFaEnabled ? 'checked' : ''} ${!isAuth ? 'disabled' : ''}>
              <span>${twoFaEnabled ? 'Two-Factor Authentication Enabled' : 'Enable Two-Factor Authentication'}</span>
            </label>
            <div class="card-subtitle">
              Status: <strong>${isAuth ? (twoFaEnabled ? 'Enabled' : 'Disabled') : 'Unavailable in guest demo'}</strong>
            </div>
          </div>
        </div>

        <h3 class="card-title num-tabular" style="margin-block-end:var(--space-2);">Active Sessions (${sessions.length})</h3>
        ${
          sessions.length
            ? `<div style="display:grid;gap:var(--space-2);">
                ${sessions
                  .map(
                    (s) => `
                  <div class="sub-panel" style="padding:var(--space-3);display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                    <div>
                      <div style="font-weight:600;font-size:var(--text-sm);">${escapeHtml(s.device_label || 'Web Session')}</div>
                      <div class="card-subtitle num-tabular">IP: <code class="mono-id">${escapeHtml(s.ip_address || '127.0.0.1')}</code> • Expires: ${escapeHtml(String(s.expires_at || '').slice(0, 16))}</div>
                    </div>
                    <button type="button" class="btn btn--danger btn--sm" data-st-revoke-sess="${escapeHtml(s.id)}" ${!isAuth ? 'disabled' : ''}>Revoke</button>
                  </div>`
                  )
                  .join('')}
              </div>`
            : `<p class="card-subtitle">No active server sessions recorded.</p>`
        }
      </section>
    `;
  }

  if (activeTab === 'notifications') {
    const np = state.notificationPrefs || {
      reportReminders: true,
      followUpReminders: true,
      safetyAlerts: true,
      medicineReminders: true,
      medicineSound: true,
      defaultSnoozeMinutes: 15,
      appointmentReminders: true,
      appointmentLeadMinutes: 120,
      woundReminders: true,
      assistantUpdates: true
    };
    const permText = typeof Notification !== 'undefined' ? Notification.permission : 'unsupported';

    return `
      <section class="st-card" aria-labelledby="st-notif-heading">
        <div class="st-card__head">
          <div>
            <h2 id="st-notif-heading" class="card-title">Notification Preferences</h2>
            <p class="card-subtitle">Browser permission: <strong>${escapeHtml(permText)}</strong>. Ordinary browser tabs deliver notifications while open; closed-app delivery requires native mobile push.</p>
          </div>
          <button type="button" class="btn btn--secondary btn--sm" id="st-req-notif-perm">Check / Enable Browser Permission</button>
        </div>

        <div class="st-rows" style="margin-block-end:var(--space-4);">
          <div class="st-row">
            <span class="st-row__left">Medicine Reminders</span>
            <div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;flex:1;">
              <label style="font-size:var(--text-sm);"><input type="checkbox" id="np-med" ${np.medicineReminders !== false ? 'checked' : ''}> Enable</label>
              <label style="font-size:var(--text-sm);"><input type="checkbox" id="np-sound" ${np.medicineSound !== false ? 'checked' : ''}> Sound</label>
              <select id="np-snooze" class="field__select" style="width:auto;min-block-size:34px;">
                <option value="15" ${Number(np.defaultSnoozeMinutes || 15) === 15 ? 'selected' : ''}>Default snooze: 15 min</option>
                <option value="30" ${Number(np.defaultSnoozeMinutes) === 30 ? 'selected' : ''}>Default snooze: 30 min</option>
                <option value="60" ${Number(np.defaultSnoozeMinutes) === 60 ? 'selected' : ''}>Default snooze: 1 hour</option>
              </select>
            </div>
          </div>

          <div class="st-row">
            <span class="st-row__left">Appointments</span>
            <div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;flex:1;">
              <label style="font-size:var(--text-sm);"><input type="checkbox" id="np-apt" ${np.appointmentReminders !== false ? 'checked' : ''}> Upcoming appointment reminders</label>
              <select id="np-apt-lead" class="field__select" style="width:auto;min-block-size:34px;">
                <option value="1440" ${Number(np.appointmentLeadMinutes) === 1440 ? 'selected' : ''}>1 day before</option>
                <option value="120" ${Number(np.appointmentLeadMinutes || 120) === 120 ? 'selected' : ''}>2 hours before</option>
                <option value="30" ${Number(np.appointmentLeadMinutes) === 30 ? 'selected' : ''}>30 minutes before</option>
              </select>
            </div>
          </div>

          <div class="st-row">
            <span class="st-row__left">Medical Records</span>
            <div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;flex:1;">
              <label style="font-size:var(--text-sm);"><input type="checkbox" id="np-reports" ${np.reportReminders !== false ? 'checked' : ''}> Document &amp; lab upload updates</label>
              <label style="font-size:var(--text-sm);"><input type="checkbox" id="np-wound" ${np.woundReminders !== false ? 'checked' : ''}> Wound-progress reminders</label>
            </div>
          </div>

          <div class="st-row">
            <span class="st-row__left">Application Notifications</span>
            <div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;flex:1;">
              <label style="font-size:var(--text-sm);"><input type="checkbox" id="np-followups" ${np.followUpReminders !== false ? 'checked' : ''}> Account &amp; follow-up updates</label>
              <label style="font-size:var(--text-sm);"><input type="checkbox" id="np-assistant" ${np.assistantUpdates !== false ? 'checked' : ''}> Health Assistant updates</label>
            </div>
          </div>
        </div>

        <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
          <button type="button" class="btn btn--primary btn--sm" id="st-notif-save">Save Changes</button>
          <button type="button" class="btn btn--secondary btn--sm" id="st-notif-reset">Restore Defaults</button>
        </div>
      </section>
    `;
  }

  if (activeTab === 'appearance') {
    const themeMode = state.themeMode || 'light';
    const fontSize = state.fontSize || 'standard';
    return `
      <section class="st-card" aria-labelledby="st-app-heading">
        <div class="st-card__head">
          <div>
            <h2 id="st-app-heading" class="card-title">Appearance &amp; Accessibility</h2>
            <p class="card-subtitle">Changes apply immediately and are preserved without losing your current state.</p>
          </div>
        </div>

        <div class="st-rows">
          <div class="st-row">
            <span class="st-row__left">Theme</span>
            <div style="display:flex;gap:8px;flex-wrap:wrap;flex:1;">
              ${['light', 'dark', 'system']
                .map(
                  (t) => `<button type="button" class="btn btn--sm ${themeMode === t ? 'btn--primary' : 'btn--secondary'}" data-st-theme="${t}">${t === 'system' ? 'System Default' : t[0].toUpperCase() + t.slice(1)}</button>`
                )
                .join('')}
            </div>
          </div>

          <div class="st-row">
            <span class="st-row__left">Font Size</span>
            <div style="display:flex;gap:8px;flex-wrap:wrap;flex:1;">
              <button type="button" class="btn btn--sm ${fontSize === 'standard' ? 'btn--primary' : 'btn--secondary'}" data-st-font="standard">Small (Default)</button>
              <button type="button" class="btn btn--sm ${fontSize === 'large' ? 'btn--primary' : 'btn--secondary'}" data-st-font="large">Medium</button>
              <button type="button" class="btn btn--sm ${fontSize === 'xlarge' ? 'btn--primary' : 'btn--secondary'}" data-st-font="xlarge">Large</button>
            </div>
          </div>

          <div class="st-row">
            <span class="st-row__left">Accessibility</span>
            <div style="display:flex;gap:16px;flex-wrap:wrap;flex:1;font-size:var(--text-sm);">
              <label><input type="checkbox" id="st-high-contrast" ${state.highContrast ? 'checked' : ''}> High contrast</label>
              <label><input type="checkbox" id="st-reduced-motion" ${state.reducedMotion ? 'checked' : ''}> Reduced motion</label>
              <label><input type="checkbox" id="st-comfortable" ${!state.compactDensity ? 'checked' : ''}> Comfortable reading spacing</label>
            </div>
          </div>
        </div>
      </section>
    `;
  }

  if (activeTab === 'language') {
    const detectedTz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata';
    const currentTz = state.timeZone || detectedTz;
    const dateFormat = state.dateFormat || 'DD/MM/YYYY';
    const units = state.measurementUnits || 'metric';
    return `
      <section class="st-card" aria-labelledby="st-lang-heading">
        <div class="st-card__head">
          <div>
            <h2 id="st-lang-heading" class="card-title">Language &amp; Region</h2>
            <p class="card-subtitle">Changing application language never alters your stored medical records or dosages.</p>
          </div>
        </div>

        <div class="st-rows">
          <div class="st-row">
            <span class="st-row__left">Application Language</span>
            <select id="st-lang-select" class="field__select" style="max-width:260px;">
              <option value="en" ${state.preferredLanguage === 'en' ? 'selected' : ''}>English</option>
              <option value="te" ${state.preferredLanguage === 'te' ? 'selected' : ''}>Telugu (తెలుగు)</option>
              <option value="hi" ${state.preferredLanguage === 'hi' ? 'selected' : ''}>Hindi (हिन्दी)</option>
            </select>
          </div>

          <div class="st-row">
            <span class="st-row__left">Date Format</span>
            <select id="st-date-fmt" class="field__select" style="max-width:260px;">
              <option value="DD/MM/YYYY" ${dateFormat === 'DD/MM/YYYY' ? 'selected' : ''}>DD/MM/YYYY</option>
              <option value="MM/DD/YYYY" ${dateFormat === 'MM/DD/YYYY' ? 'selected' : ''}>MM/DD/YYYY</option>
              <option value="YYYY-MM-DD" ${dateFormat === 'YYYY-MM-DD' ? 'selected' : ''}>YYYY-MM-DD</option>
            </select>
          </div>

          <div class="st-row">
            <span class="st-row__left">Time Zone</span>
            <select id="st-tz-select" class="field__select" style="max-width:260px;">
              <option value="${escapeHtml(detectedTz)}" ${currentTz === detectedTz ? 'selected' : ''}>Device Detected (${escapeHtml(detectedTz)})</option>
              <option value="Asia/Kolkata" ${currentTz === 'Asia/Kolkata' ? 'selected' : ''}>Asia/Kolkata (IST)</option>
              <option value="UTC" ${currentTz === 'UTC' ? 'selected' : ''}>UTC</option>
              <option value="America/New_York" ${currentTz === 'America/New_York' ? 'selected' : ''}>America/New_York</option>
              <option value="Europe/London" ${currentTz === 'Europe/London' ? 'selected' : ''}>Europe/London</option>
            </select>
          </div>

          <div class="st-row">
            <span class="st-row__left">Measurement Units</span>
            <div style="display:flex;gap:8px;">
              <button type="button" class="btn btn--sm ${units === 'metric' ? 'btn--primary' : 'btn--secondary'}" data-st-units="metric">Metric (kg, cm, °C)</button>
              <button type="button" class="btn btn--sm ${units === 'imperial' ? 'btn--primary' : 'btn--secondary'}" data-st-units="imperial">Imperial (lb, in, °F)</button>
            </div>
          </div>
        </div>
      </section>
    `;
  }

  // TAB 6: DATA MANAGEMENT
  return `
    <section class="st-card" aria-labelledby="st-data-heading">
      <div class="st-card__head">
        <div>
          <h2 id="st-data-heading" class="card-title">Data Management</h2>
          <p class="card-subtitle">Export your records, check backend synchronization, or manage deletion safeguards.</p>
        </div>
      </div>

      <div class="st-rows">
        <div class="st-row">
          <span class="st-row__left">Download My Data</span>
          <div style="display:flex;gap:8px;flex-wrap:wrap;flex:1;">
            <button type="button" class="btn btn--primary btn--sm" id="st-export-json">Export Health Profile (JSON)</button>
            <a href="/api/reports/summary.pdf" target="_blank" class="btn btn--secondary btn--sm">Download Summary PDF</a>
            <a href="#/documents" class="btn btn--tertiary btn--sm">Manage Individual Records</a>
          </div>
        </div>

        <div class="st-row">
          <span class="st-row__left">Backup &amp; Sync</span>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex:1;flex-wrap:wrap;">
            <span class="card-subtitle">${state.backendOnline ? 'Connected to local SQLite backend' : 'Offline — using browser storage'}</span>
            <button type="button" class="btn btn--secondary btn--sm" id="st-sync-now">Sync Now</button>
          </div>
        </div>

        <div class="st-row">
          <span class="st-row__left">Delete Data / Account</span>
          <div style="display:flex;gap:8px;flex-wrap:wrap;flex:1;align-items:center;">
            <button type="button" class="btn btn--danger btn--sm" id="st-reset-local">Reset Local Browser Preferences</button>
            <span class="card-subtitle">Individual medical documents can be deleted in Medical Records. Full server-side account erasure requires administrator verification and is not automated in this prototype.</span>
          </div>
        </div>
      </div>
    </section>
  `;
}

export function renderSettingsPage(state) {
  const tabs = [
    { id: 'account', label: 'Account' },
    { id: 'security', label: 'Security' },
    { id: 'notifications', label: 'Notifications' },
    { id: 'appearance', label: 'Appearance' },
    { id: 'language', label: 'Language' },
    { id: 'data', label: 'Data' }
  ];

  const q = settingsSearch.trim().toLowerCase();
  const matches = q ? SETTINGS_CATALOG.filter((item) => item.label.toLowerCase().includes(q)) : [];

  return `
    <div class="st-shell">
      <header class="st-header">
        <div class="st-title-wrap">
          <div class="st-gear-badge">${icon('settings', 'nav-link__icon')}</div>
          <div>
            <h1 class="page-hero-title">Settings</h1>
            <p class="card-subtitle">Manage your account, security, notifications and preferences.</p>
          </div>
        </div>
        <div style="min-inline-size:220px;">
          <label for="st-search-input" class="sr-only">Search settings</label>
          <input id="st-search-input" type="search" class="field__input" placeholder="Search settings..." value="${escapeHtml(settingsSearch)}">
        </div>
      </header>

      ${
        q
          ? `<div class="st-search-results">
              ${
                matches.length
                  ? matches
                      .map(
                        (m) => `<button type="button" class="btn btn--secondary btn--sm" style="justify-content:space-between;" data-st-jump-tab="${m.tab}">
                          <span>${escapeHtml(m.label)}</span>
                          <span class="search-dropdown__meta" style="text-transform:capitalize;">${escapeHtml(m.tab)}</span>
                        </button>`
                      )
                      .join('')
                  : `<span class="card-subtitle">No matching settings for "${escapeHtml(settingsSearch)}".</span>`
              }
            </div>`
          : ''
      }

      <nav class="st-tabs" role="tablist" aria-label="Settings sections">
        ${tabs
          .map(
            (t) => `<button type="button" role="tab" aria-selected="${activeTab === t.id}" class="st-tab ${activeTab === t.id ? 'is-active' : ''}" data-st-tab="${t.id}">${t.label}</button>`
          )
          .join('')}
      </nav>

      ${renderTabBody(state)}
    </div>
  `;
}

export function bindSettingsPage(root, store) {
  const state = store.getState();
  const profile = state.fullProfile || {};
  const id = profile.identity || {};
  const contact = profile.contact || {};

  // Tab switching
  root.querySelectorAll('[data-st-tab]').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeTab = btn.getAttribute('data-st-tab');
      store.notify();
    });
  });

  // Search settings
  root.querySelector('#st-search-input')?.addEventListener('input', (e) => {
    settingsSearch = e.target.value;
    store.notify();
    const nextInput = document.getElementById('st-search-input');
    if (nextInput) {
      nextInput.focus();
      nextInput.setSelectionRange(nextInput.value.length, nextInput.value.length);
    }
  });
  root.querySelectorAll('[data-st-jump-tab]').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeTab = btn.getAttribute('data-st-jump-tab');
      settingsSearch = '';
      store.notify();
    });
  });

  // TAB 1: Account Edit & Row Modals
  const openAccountEditModal = () => {
    openModal({
      title: 'Edit Profile & Account Details',
      bodyHtml: `
        <form id="st-acc-form" style="display:grid;gap:var(--space-3);">
          <div>
            <label class="field__label">Full Name *</label>
            <input id="st-ed-name" class="field__input" required value="${escapeHtml(id.full_name || state.patient?.fullName || '')}">
          </div>
          <div>
            <label class="field__label">Phone Number</label>
            <input id="st-ed-phone" class="field__input" value="${escapeHtml(contact.primary_phone || '')}">
          </div>
          <div>
            <label class="field__label">Date of Birth</label>
            <input id="st-ed-dob" type="date" class="field__input" value="${escapeHtml(id.date_of_birth || '')}">
          </div>
          <div>
            <label class="field__label">Profile Photo (PNG / JPG / WEBP)</label>
            <input id="st-ed-photo" type="file" accept="image/png,image/jpeg,image/webp" class="field__input">
          </div>
          <div style="display:flex;gap:8px;">
            <button type="submit" class="btn btn--primary btn--sm" id="st-acc-save">Save Changes</button>
            <button type="button" class="btn btn--secondary btn--sm" data-modal-close>Cancel</button>
          </div>
        </form>
      `
    });
    document.getElementById('st-acc-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const saveBtn = document.getElementById('st-acc-save');
      if (saveBtn) saveBtn.disabled = true;
      try {
        await apiClient.profileAction('/identity', 'PUT', {
          full_name: document.getElementById('st-ed-name').value.trim(),
          preferred_name: id.preferred_name || '',
          date_of_birth: document.getElementById('st-ed-dob').value || id.date_of_birth || '1982-04-14',
          sex_at_birth: id.sex_at_birth || 'Male',
          gender_identity: id.gender_identity || '',
          blood_group: id.blood_group || 'O+',
          marital_status: id.marital_status || '',
          nationality: id.nationality || '',
          primary_language: id.primary_language || 'English'
        });
        await apiClient.profileAction('/contact', 'PUT', {
          primary_phone: document.getElementById('st-ed-phone').value.trim(),
          alternate_phone: contact.alternate_phone || '',
          email: contact.email || 'demo.patient@subrosa.example',
          preferred_channel: contact.preferred_channel || 'Phone & In-App'
        });
        const photoFile = document.getElementById('st-ed-photo')?.files?.[0];
        if (photoFile) {
          await apiClient.uploadProfilePhoto(photoFile);
        }
        closeModal();
        await store.refreshFromBackend();
        showToast('Account details saved.');
      } catch (err) {
        showToast(err.message || 'Unable to save account details.');
      } finally {
        if (saveBtn) saveBtn.disabled = false;
      }
    });
  };

  root.querySelector('#st-edit-account-btn')?.addEventListener('click', openAccountEditModal);
  root.querySelector('#st-row-phone')?.addEventListener('click', openAccountEditModal);
  root.querySelector('#st-row-dob')?.addEventListener('click', openAccountEditModal);
  root.querySelector('#st-row-email')?.addEventListener('click', () => {
    openModal({
      title: 'Registered Email Address',
      bodyHtml: `
        <p style="font-size:var(--text-sm);margin-block-end:var(--space-3);"><strong>Current Email:</strong> ${escapeHtml(contact.email || state.patient?.email || '—')}</p>
        <p class="card-subtitle">Email changes require identity verification (OTP/email verification). Google sign-in compatibility is prepared for a future release.</p>
      `
    });
  });

  // TAB 2: Security
  root.querySelector('#st-pw-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const cur = document.getElementById('st-pw-cur').value;
    const nw = document.getElementById('st-pw-new').value;
    const conf = document.getElementById('st-pw-conf').value;
    const msg = document.getElementById('st-pw-msg');
    const submitBtn = document.getElementById('st-pw-submit');
    if (nw !== conf) {
      if (msg) msg.textContent = 'New passwords do not match.';
      return;
    }
    await runWithButtonLoading(submitBtn, 'Updating...', async () => {
      try {
        await apiClient.profileAction('/account/password', 'POST', { current_password: cur, new_password: nw });
        e.target.reset();
        if (msg) msg.textContent = 'Password updated successfully.';
        showToast('Password updated.');
      } catch (err) {
        if (msg) msg.textContent = err.message || 'Unable to update password.';
      }
    });
  });

  root.querySelector('#st-2fa-toggle')?.addEventListener('change', async (e) => {
    try {
      await apiClient.profileAction('/account/two-factor', 'POST', { enabled: e.target.checked });
      await store.refreshFromBackend();
      showToast(e.target.checked ? '2FA enabled.' : '2FA disabled.');
    } catch (err) {
      e.target.checked = !e.target.checked;
      showToast(err.message || 'Unable to update 2FA.');
    }
  });

  root.querySelectorAll('[data-st-revoke-sess]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await apiClient.profileAction(`/sessions/${encodeURIComponent(btn.getAttribute('data-st-revoke-sess'))}/revoke`, 'POST');
        await store.refreshFromBackend();
        showToast('Session revoked.');
      } catch (err) {
        showToast(err.message || 'Unable to revoke session.');
      }
    });
  });

  root.querySelector('#st-signout-btn')?.addEventListener('click', () => {
    if (!window.confirm('Sign out of your authenticated session?')) return;
    store.clearSession();
    showToast('Signed out.');
    window.location.hash = '#/profile';
  });

  // TAB 3: Notifications
  root.querySelector('#st-req-notif-perm')?.addEventListener('click', async () => {
    if (typeof Notification === 'undefined') {
      showToast('Browser notifications are not supported.');
      return;
    }
    const res = await Notification.requestPermission();
    store.notify();
    showToast(`Notification permission: ${res}`);
  });

  root.querySelector('#st-notif-save')?.addEventListener('click', () => {
    store.setPreferences({
      notificationPrefs: {
        medicineReminders: Boolean(root.querySelector('#np-med')?.checked),
        medicineSound: Boolean(root.querySelector('#np-sound')?.checked),
        defaultSnoozeMinutes: Number(root.querySelector('#np-snooze')?.value || 15),
        appointmentReminders: Boolean(root.querySelector('#np-apt')?.checked),
        appointmentLeadMinutes: Number(root.querySelector('#np-apt-lead')?.value || 120),
        reportReminders: Boolean(root.querySelector('#np-reports')?.checked),
        woundReminders: Boolean(root.querySelector('#np-wound')?.checked),
        followUpReminders: Boolean(root.querySelector('#np-followups')?.checked),
        assistantUpdates: Boolean(root.querySelector('#np-assistant')?.checked),
        safetyAlerts: true
      }
    });
    showToast('Notification preferences saved.');
  });

  root.querySelector('#st-notif-reset')?.addEventListener('click', () => {
    store.setPreferences({
      notificationPrefs: {
        medicineReminders: true,
        medicineSound: true,
        defaultSnoozeMinutes: 15,
        appointmentReminders: true,
        appointmentLeadMinutes: 120,
        reportReminders: true,
        woundReminders: true,
        followUpReminders: true,
        assistantUpdates: true,
        safetyAlerts: true
      }
    });
    showToast('Notification defaults restored.');
  });

  // TAB 4: Appearance
  root.querySelectorAll('[data-st-theme]').forEach((btn) => {
    btn.addEventListener('click', () => {
      store.setPreferences({ themeMode: btn.getAttribute('data-st-theme') });
      showToast(`Theme updated.`);
    });
  });
  root.querySelectorAll('[data-st-font]').forEach((btn) => {
    btn.addEventListener('click', () => {
      store.setPreferences({ fontSize: btn.getAttribute('data-st-font') });
      showToast(`Font size updated.`);
    });
  });
  root.querySelector('#st-high-contrast')?.addEventListener('change', (e) => {
    store.setPreferences({ highContrast: e.target.checked });
    showToast(e.target.checked ? 'High contrast enabled.' : 'Standard contrast enabled.');
  });
  root.querySelector('#st-reduced-motion')?.addEventListener('change', (e) => {
    store.setPreferences({ reducedMotion: e.target.checked });
    showToast(e.target.checked ? 'Reduced motion enabled.' : 'Standard motion enabled.');
  });
  root.querySelector('#st-comfortable')?.addEventListener('change', (e) => {
    store.setDensity(!e.target.checked);
    showToast(e.target.checked ? 'Comfortable spacing enabled.' : 'Compact spacing enabled.');
  });

  // TAB 5: Language & Region
  root.querySelector('#st-lang-select')?.addEventListener('change', (e) => {
    store.setLanguage(e.target.value);
    showToast('Application language updated.');
  });
  root.querySelector('#st-date-fmt')?.addEventListener('change', (e) => {
    store.setPreferences({ dateFormat: e.target.value });
    showToast(`Date format set to ${e.target.value}.`);
  });
  root.querySelector('#st-tz-select')?.addEventListener('change', (e) => {
    store.setPreferences({ timeZone: e.target.value });
    showToast(`Time zone set to ${e.target.value}.`);
  });
  root.querySelectorAll('[data-st-units]').forEach((btn) => {
    btn.addEventListener('click', () => {
      store.setPreferences({ measurementUnits: btn.getAttribute('data-st-units') });
      showToast(`Measurement units updated.`);
    });
  });

  // TAB 6: Data Management
  root.querySelector('#st-export-json')?.addEventListener('click', async () => {
    try {
      const data = await apiClient.exportProfile();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `subrosa-data-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      showToast('Data exported.');
    } catch (err) {
      showToast(err.message || 'Export failed.');
    }
  });

  root.querySelector('#st-sync-now')?.addEventListener('click', async () => {
    await store.refreshFromBackend();
    showToast('Synchronized with backend.');
  });

  root.querySelector('#st-reset-local')?.addEventListener('click', () => {
    if (!window.confirm('Reset local browser preferences (theme, font size, language)? Server records are preserved.')) return;
    store.resetDemo();
    showToast('Local preferences reset.');
  });
}

