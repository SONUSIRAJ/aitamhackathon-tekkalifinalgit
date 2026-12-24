import { escapeHtml, icon, renderSkeletonCards, runWithButtonLoading, showToast } from '../utils/dom.js';
import { getInitials } from '../utils/format.js';
import { apiClient } from '../services/apiClient.js';
import { closeModal, openModal } from '../components/Modal.js';
import { renderActiveScheduleVitalsSection, bindActiveScheduleVitalsSection } from '../components/ActiveScheduleVitalsSection.js?v=20';
import { renderHeartIntroStage, bindHeartIntroStage } from '../components/HeartIntroStage.js?v=22';

let calYear = new Date().getFullYear();
let calMonth = new Date().getMonth(); // 0-indexed
let revealPhone = false;
let revealEmail = false;

function maskPhone(phone) {
  const s = String(phone || '').trim();
  if (!s) return '—';
  if (s.length <= 4) return '••••';
  return `${s.slice(0, 3)} ••••• ${s.slice(-2)}`;
}

function maskEmail(email) {
  const s = String(email || '').trim();
  if (!s || !s.includes('@')) return '—';
  const [local, domain] = s.split('@');
  const prefix = local.slice(0, Math.min(2, local.length));
  return `${prefix}•••@${domain}`;
}

function formatClockTime() {
  return new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
}

function getAppointmentDotKind(apt, todayStr) {
  if (apt.status === 'Completed') return 'completed';
  const datePart = String(apt.scheduled_at || '').slice(0, 10);
  if (apt.status === 'Cancelled') return 'past';
  if (datePart && datePart < todayStr) return 'past';
  return 'upcoming';
}

function renderCalendarHtml(appointments) {
  const firstDay = new Date(calYear, calMonth, 1);
  const startDow = firstDay.getDay(); // 0 Sun..6 Sat
  const daysInMonth = new Date(calYear, calMonth + 1, 0).getDate();
  const prevMonthDays = new Date(calYear, calMonth, 0).getDate();
  const monthLabel = firstDay.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
  const todayStr = new Date().toISOString().slice(0, 10);

  // Map YYYY-MM-DD -> Set of dot kinds
  const dateMap = new Map();
  (appointments || []).forEach((a) => {
    const d = String(a.scheduled_at || '').slice(0, 10);
    if (!d) return;
    if (!dateMap.has(d)) dateMap.set(d, new Set());
    dateMap.get(d).add(getAppointmentDotKind(a, todayStr));
  });

  const cells = [];
  for (let i = startDow - 1; i >= 0; i--) {
    cells.push(`<button type="button" class="mp-cal-day is-outside" disabled>${prevMonthDays - i}</button>`);
  }
  for (let day = 1; day <= daysInMonth; day++) {
    const mm = String(calMonth + 1).padStart(2, '0');
    const dd = String(day).padStart(2, '0');
    const iso = `${calYear}-${mm}-${dd}`;
    const isToday = iso === todayStr;
    const kinds = dateMap.get(iso) ? Array.from(dateMap.get(iso)) : [];
    const dotsHtml = kinds.length
      ? `<span class="mp-cal-dots">${kinds.map((k) => `<span class="mp-dot mp-dot--${k}"></span>`).join('')}</span>`
      : '';
    cells.push(
      `<button type="button" class="mp-cal-day ${isToday ? 'is-today' : ''}" data-cal-date="${iso}" title="View or add appointment on ${iso}">
        <span>${day}</span>${dotsHtml}
      </button>`
    );
  }
  const rem = (7 - (cells.length % 7)) % 7;
  for (let i = 1; i <= rem; i++) {
    cells.push(`<button type="button" class="mp-cal-day is-outside" disabled>${i}</button>`);
  }

  return `
    <div class="mp-cal-nav">
      <button type="button" class="mp-cal-btn" id="mp-cal-prev" aria-label="Previous month">&lt;</button>
      <span>${escapeHtml(monthLabel)}</span>
      <button type="button" class="mp-cal-btn" id="mp-cal-next" aria-label="Next month">&gt;</button>
    </div>
    <div class="mp-cal-grid">
      <div class="mp-cal-dow">Sun</div>
      <div class="mp-cal-dow">Mon</div>
      <div class="mp-cal-dow">Tue</div>
      <div class="mp-cal-dow">Wed</div>
      <div class="mp-cal-dow">Thu</div>
      <div class="mp-cal-dow">Fri</div>
      <div class="mp-cal-dow">Sat</div>
      ${cells.join('')}
    </div>
  `;
}

export function renderPatientProfilePage(state) {
  const profile = state.fullProfile;
  if (!profile) {
    return `
      ${renderHeartIntroStage(state)}
      <div class="mp-content-wrap" id="mp-profile-content">
        <section class="surface-card">
          <h1 class="page-hero-title" style="margin-block-end:var(--space-3);">My Profile</h1>
          ${renderSkeletonCards(2, 'Loading My Profile')}
        </section>
      </div>
    `;
  }

  const id = profile.identity || {};
  const contact = profile.contact || {};
  const addr = (profile.addresses || [])[0] || {};
  const vitals = profile.vitals || profile.vital_measurements || [];
  const latestWithHeightWeight = vitals.find((v) => v.height_cm || v.weight_kg) || {};
  const latestRppg = vitals.find((v) => v.device_source === 'rppg_estimate') || (state.rppgMeasurements || [])[0] || null;
  const glucoseReadings = state.glucoseReadings || [];
  const latestGlucose = glucoseReadings[0] || null;
  const appointments = state.smartAppointments || profile.appointments || [];
  const nextApt = appointments.find((a) => ['Upcoming', 'Confirmed', 'Rescheduled'].includes(a.status)) || null;
  const doses = state.medicineDoses || [];
  const nextDose = doses.find((d) => ['Upcoming', 'Reminder sent', 'Snoozed'].includes(d.status)) || null;
  const emergencyContacts = (profile.emergency_contacts || []).filter((c) => !c.archived);

  const isAuth = Boolean(state.authToken && state.backendOnline);
  const photoUrl = id.photo_url || id.google_photo_url || '';
  const isVerified = id.verification_status === 'clinician_verified';
  const heightCm = latestWithHeightWeight.height_cm ?? '';
  const weightKg = latestWithHeightWeight.weight_kg ?? '';
  const bmi =
    heightCm && weightKg && Number(heightCm) > 0
      ? (Number(weightKg) / Math.pow(Number(heightCm) / 100, 2)).toFixed(1)
      : latestWithHeightWeight.bmi || '';

  const addressText = [addr.line1, addr.city, addr.state, addr.postal_code].filter(Boolean).join(', ');
  const notifGranted = typeof Notification !== 'undefined' && Notification.permission === 'granted';

  return `
    ${renderHeartIntroStage(state)}
    <div class="mp-content-wrap" id="mp-profile-content">
      <div class="mp-shell">
      <!-- 1. PROFILE HERO BANNER -->
      <section class="mp-hero" aria-label="Patient Identity">
        <div class="mp-hero__left">
          <div class="mp-avatar-wrap">
            <div class="mp-avatar">
              ${
                photoUrl
                  ? `<img src="${escapeHtml(photoUrl)}" alt="${escapeHtml(id.full_name || 'Patient')}">`
                  : `<span>${escapeHtml(getInitials(id.full_name || state.patient?.fullName || 'Patient'))}</span>`
              }
            </div>
            <button type="button" class="mp-avatar__cam" id="mp-photo-btn" title="Change or upload profile photo" aria-label="Change or upload profile photo">
              ${icon('camera', 'ui-ico', 14)}
            </button>
            <input type="file" id="mp-photo-input" accept="image/png,image/jpeg,image/webp" hidden>
          </div>

          <div style="min-inline-size:0;">
            <h1 class="mp-hero__name">${escapeHtml(id.full_name || state.patient?.fullName || 'Patient Name')}</h1>
            <div class="mp-hero__id">
              <span>Patient ID: <code class="mono-id num-tabular" style="font-weight:700;">${escapeHtml(profile.patient_id || 'SUB-000000')}</code></span>
              <button type="button" class="mp-copy-btn" id="mp-copy-id" title="Copy Patient ID" aria-label="Copy Patient ID">
                ${icon('copy', 'ui-ico', 14)}
              </button>
            </div>
            <div>
              <span class="mp-verified-pill">
                ${icon('check', 'ui-ico', 12)}
                ${isVerified ? 'Verified' : 'Profile Active'}
              </span>
            </div>
          </div>
        </div>

        <div class="mp-hero__actions">
          <button type="button" class="btn btn--primary btn--sm" id="mp-edit-profile-btn">
            ${icon('edit', 'ui-ico', 15)}
            Edit Profile
          </button>
          <button type="button" class="btn btn--secondary btn--sm" id="mp-share-qr-btn">
            ${icon('qr', 'ui-ico', 15)}
            Share QR
          </button>
        </div>
      </section>

      <!-- 2. THREE-COLUMN ROW: CALENDAR | TODAY'S SCHEDULE | BLOOD SUGAR & CONTACTLESS HEART RATE -->
      <div class="mp-row-3">
        <!-- Calendar -->
        <section class="mp-card" aria-labelledby="mp-cal-heading">
          <div class="mp-card__head">
            <h2 id="mp-cal-heading" class="mp-card__title">${icon('calendar', 'nav-link__icon')} Calendar</h2>
          </div>
          <div id="mp-calendar-box">
            ${renderCalendarHtml(appointments)}
          </div>
        </section>

        <!-- Today's Schedule -->
        <section class="mp-card" aria-labelledby="mp-sched-heading">
          <div class="mp-card__head">
            <h2 id="mp-sched-heading" class="mp-card__title">${icon('clock', 'nav-link__icon')} Today's Schedule</h2>
          </div>

          <div class="mp-clock-row">
            <div class="mp-clock" id="mp-live-clock">${escapeHtml(formatClockTime())}</div>
            <button type="button" class="mp-notif-pill" id="mp-enable-notif-btn">
              ${icon('bell', 'nav-link__icon')}
              <span>
                <strong>Notifications</strong><br>
                <span class="mp-notif-badge ${notifGranted ? 'mp-notif-badge--on' : 'mp-notif-badge--off'}">${notifGranted ? 'Enabled' : 'Enable'}</span>
              </span>
            </button>
          </div>

          <div class="mp-stack" style="gap:var(--space-3);">
            <button type="button" class="mp-sched-item" id="mp-tablet-card">
              <div class="mp-sched-item__left">
                <div class="mp-sched-item__icon">${icon('rx', 'nav-link__icon')}</div>
                <div>
                  <div style="font-size:var(--text-sm);font-weight:600;">
                    ${nextDose ? `${escapeHtml(nextDose.medicine_name)} (${escapeHtml(nextDose.prescribed_dose)} ${escapeHtml(nextDose.dosage_unit || '')})` : 'Next Tablet Time'}
                  </div>
                  <div class="card-subtitle">
                    ${nextDose ? `Scheduled: ${escapeHtml(String(nextDose.scheduled_for).replace('T', ' ').slice(0, 16))} • ${escapeHtml(nextDose.status)}` : 'No schedule set'}
                  </div>
                </div>
              </div>
              <span aria-hidden="true">&rsaquo;</span>
            </button>

            <button type="button" class="mp-sched-item" id="mp-next-apt-btn">
              <div class="mp-sched-item__left">
                <div class="mp-sched-item__icon">${icon('calendar', 'nav-link__icon')}</div>
                <div>
                  <div style="font-size:var(--text-sm);font-weight:600;">
                    ${nextApt ? escapeHtml(nextApt.title) : 'Next Doctor Appointment'}
                  </div>
                  <div class="card-subtitle">
                    ${nextApt ? `${escapeHtml(String(nextApt.scheduled_at).replace('T', ' ').slice(0, 16))} • ${escapeHtml(nextApt.status)}` : 'No appointment scheduled'}
                  </div>
                </div>
              </div>
              <span aria-hidden="true">&rsaquo;</span>
            </button>
          </div>
        </section>

        <!-- Blood Sugar + Contactless Heart Rate -->
        <div class="mp-stack">
          <section class="mp-card" aria-labelledby="mp-sugar-heading">
            <div class="mp-card__head">
              <h2 id="mp-sugar-heading" class="mp-card__title">
                ${icon('drop', 'ui-ico', 17)}
                Blood Sugar
              </h2>
              <button type="button" class="btn btn--tertiary btn--sm" id="mp-sugar-trend-btn">
                ${icon('trendingUp', 'ui-ico', 14)}
                Trend
              </button>
            </div>
            <div class="mp-vital-box">
              <div>
                <div class="num-tabular" style="font-size:var(--text-sm);font-weight:600;">
                  ${latestGlucose ? `${escapeHtml(String(latestGlucose.display_value))} ${escapeHtml(latestGlucose.unit)}` : 'No reading yet'}
                </div>
                <div class="card-subtitle num-tabular">
                  ${latestGlucose ? `${escapeHtml(String(latestGlucose.context).replace(/_/g, ' '))} • ${escapeHtml(String(latestGlucose.measured_at).replace('T', ' ').slice(0, 16))}` : 'Add your blood sugar reading'}
                </div>
              </div>
              <button type="button" class="btn btn--secondary btn--sm" id="mp-add-sugar-btn">+ Add Reading</button>
            </div>
          </section>

          <section class="mp-card" aria-labelledby="mp-hr-heading">
            <div class="mp-card__head">
              <h2 id="mp-hr-heading" class="mp-card__title">
                ${icon('heart', 'ui-ico', 17)}
                Contactless Heart Rate
              </h2>
              <button type="button" class="btn btn--tertiary btn--sm" id="mp-hr-trend-btn">
                ${icon('trendingUp', 'ui-ico', 14)}
                Trend
              </button>
            </div>
            <div class="mp-vital-box">
              <div>
                <div class="num-tabular" style="font-size:var(--text-sm);font-weight:600;">
                  ${latestRppg?.pulse_bpm || latestRppg?.bpm ? `${escapeHtml(String(latestRppg.pulse_bpm || latestRppg.bpm))} BPM` : 'Not measured'}
                </div>
                <div class="card-subtitle num-tabular">
                  ${
                    latestRppg
                      ? `${escapeHtml(String(latestRppg.measured_at || latestRppg.recordedAt || '').replace('T', ' ').slice(0, 16))} • ${escapeHtml(latestRppg.signal_quality || latestRppg.quality || 'Recorded')}`
                      : 'Use Pulse Scan to measure'
                  }
                </div>
              </div>
              <a href="#/rppg-scanner" class="btn btn--secondary btn--sm">${icon('heart', 'ui-ico', 14)} Measure Now</a>
            </div>
          </section>
        </div>
      </div>

      <!-- 3. PERSONAL INFORMATION -->
      <section class="mp-card" aria-labelledby="mp-personal-heading">
        <div class="mp-card__head">
          <h2 id="mp-personal-heading" class="mp-card__title">${icon('user', 'nav-link__icon')} Personal Information</h2>
          <button type="button" class="btn btn--secondary btn--sm" id="mp-edit-personal-btn">Edit Details</button>
        </div>

        <div class="mp-kv-grid">
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('user', 'ui-ico', 16)} Full Name</span><span>:</span>
            <span class="mp-kv-val">${escapeHtml(id.full_name || '—')}</span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('mail', 'ui-ico', 16)} Email</span><span>:</span>
            <span class="mp-kv-val">
              <button type="button" id="mp-toggle-email" style="border:0;background:transparent;padding:0;text-align:start;font:inherit;color:inherit;cursor:pointer;" title="Click to reveal or mask email">
                <span id="mp-email-val">${escapeHtml(revealEmail ? contact.email || '—' : maskEmail(contact.email))}</span>
              </button>
            </span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('calendar', 'ui-ico', 16)} Date of Birth</span><span>:</span>
            <span class="mp-kv-val num-tabular">${escapeHtml(id.date_of_birth || '—')}</span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('mapPin', 'ui-ico', 16)} Address</span><span>:</span>
            <span class="mp-kv-val">${escapeHtml(addressText || '—')}</span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('user', 'ui-ico', 16)} Gender</span><span>:</span>
            <span class="mp-kv-val">${escapeHtml(id.gender_identity || id.sex_at_birth || '—')}</span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('lang', 'ui-ico', 16)} Preferred Language</span><span>:</span>
            <span class="mp-kv-val">${escapeHtml(id.primary_language || state.preferredLanguage || 'English')}</span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('phone', 'ui-ico', 16)} Phone Number</span><span>:</span>
            <span class="mp-kv-val num-tabular">
              <button type="button" id="mp-toggle-phone" style="border:0;background:transparent;padding:0;text-align:start;font:inherit;color:inherit;cursor:pointer;" title="Click to reveal or mask phone number">
                <span id="mp-phone-val">${escapeHtml(revealPhone ? contact.primary_phone || '—' : maskPhone(contact.primary_phone))}</span>
              </button>
            </span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('idCard', 'ui-ico', 16)} Identity Details</span><span>:</span>
            <span class="mp-kv-val mono-id num-tabular">${escapeHtml(profile.patient_id || '—')}</span>
          </div>
        </div>
      </section>

      <!-- 4. BASIC HEALTH INFORMATION + EMERGENCY CONTACTS / NOMINEES -->
      <div class="mp-row-2">
        <section class="mp-card" aria-labelledby="mp-basic-health-heading">
          <div class="mp-card__head">
            <h2 id="mp-basic-health-heading" class="mp-card__title">${icon('heart', 'nav-link__icon')} Basic Health Information</h2>
            <button type="button" class="btn btn--secondary btn--sm" id="mp-edit-health-btn">Edit</button>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('ruler', 'ui-ico', 15)} Height</span><span>:</span>
            <span class="mp-kv-val num-tabular">${heightCm ? `${escapeHtml(String(heightCm))} cm` : '—'}</span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('scale', 'ui-ico', 15)} Weight</span><span>:</span>
            <span class="mp-kv-val num-tabular">${weightKg ? `${escapeHtml(String(weightKg))} kg` : '—'}</span>
          </div>
          <div class="mp-kv-row">
            <span class="mp-kv-label">${icon('gauge', 'ui-ico', 15)} BMI</span><span>:</span>
            <span class="mp-kv-val num-tabular">${bmi ? escapeHtml(String(bmi)) : '—'}</span>
          </div>
          <div class="mp-kv-row" style="border-block-end:0;">
            <span class="mp-kv-label">${icon('drop', 'ui-ico', 15)} Blood Group</span><span>:</span>
            <span class="mp-kv-val">${escapeHtml(id.blood_group || '—')}</span>
          </div>
        </section>

        <section class="mp-card" aria-labelledby="mp-ec-heading">
          <div class="mp-card__head">
            <h2 id="mp-ec-heading" class="mp-card__title">
              ${icon('users', 'nav-link__icon')}
              Emergency Contacts / Nominees
            </h2>
            <button type="button" class="btn btn--secondary btn--sm" id="mp-add-ec-btn" ${emergencyContacts.length >= 5 ? 'disabled title="Maximum 5 emergency contacts reached"' : ''}>+ Add Contact</button>
          </div>
          ${
            emergencyContacts.length
              ? `<div style="display:grid;gap:var(--space-2);">
                  ${emergencyContacts
                    .map(
                      (c) => `
                    <div class="mp-vital-box">
                      <div>
                        <div style="font-size:var(--text-sm);font-weight:600;">
                          ${escapeHtml(c.contact_name)} (${escapeHtml(c.relationship)})
                        </div>
                        <div class="card-subtitle num-tabular">${escapeHtml(c.primary_phone)} • Priority ${c.priority_order || 1} • ${Number(c.verified) === 1 ? 'Verified' : 'Unverified'}</div>
                      </div>
                      <div style="display:flex;gap:4px;flex-wrap:wrap;">
                        <button type="button" class="btn btn--secondary btn--sm" data-mp-edit-ec="${escapeHtml(c.id)}">Edit</button>
                        <button type="button" class="btn btn--danger btn--sm" data-mp-del-ec="${escapeHtml(c.id)}">Remove</button>
                      </div>
                    </div>`
                    )
                    .join('')}
                </div>`
              : `<div class="sub-panel" style="text-align:center;padding:var(--space-6);">
                  <div style="display:inline-flex;color:var(--color-text-secondary);margin-block-end:6px;">
                    ${icon('users', 'ui-ico', 24)}
                  </div>
                  <div style="font-weight:600;margin-block-end:4px;">No emergency contact added</div>
                  <p class="card-subtitle">Add a trusted contact to be notified in case of an emergency.</p>
                </div>`
          }
        </section>
      </div>

      <!-- 5. ACTIVE SCHEDULE, VITALS, GLUCOSE HISTORY, ACTIVITY & KEY HEALTH TRENDS -->
      ${renderActiveScheduleVitalsSection(state)}
    </div>
    </div>
  `;
}

function openDemoQrPopup(store, preselectedMode = null) {
  const state = store.getState();

  openModal({
    title: 'Share Medical QR',
    bodyHtml: `
      <p class="card-subtitle" style="margin-block-end:var(--space-3);">
        Choose one of the three QR access modes. Each generates a scannable temporary QR using a separate <strong>fictional demo dataset</strong> (real patient records are never exposed).
      </p>
      <div style="display:grid;gap:var(--space-2);margin-block-end:var(--space-4);">
        <button type="button" class="btn btn--secondary" data-popup-qr="emergency_qr">
          1. Emergency QR — Basic info, blood group, allergies &amp; contacts
        </button>
        <button type="button" class="btn btn--secondary" data-popup-qr="doctor_qr">
          2. Doctor Access QR — Full demo profile, medicines, labs &amp; history
        </button>
        <button type="button" class="btn btn--secondary" data-popup-qr="history_qr">
          3. Medical History QR — Previous conditions, surgeries &amp; records
        </button>
      </div>
      <div id="mp-qr-popup-preview"></div>
    `
  });

  const generateMode = async (mode) => {
    const preview = document.getElementById('mp-qr-popup-preview');
    if (preview) preview.innerHTML = '<p class="card-subtitle">Generating temporary scannable QR...</p>';
    try {
      const res = await apiClient.createDemoQr(mode, 30);
      if (preview) {
        preview.innerHTML = `
          <div class="sub-panel" style="background:var(--color-tint-amber);border-color:var(--color-tint-amber-border);padding:var(--space-3);display:flex;gap:var(--space-3);align-items:center;flex-wrap:wrap;">
            <div style="background:#fff;padding:8px;border-radius:8px;border:1px solid var(--color-border);width:140px;height:140px;display:grid;place-items:center;">
              ${res.qr_svg}
            </div>
            <div style="flex:1;min-width:180px;">
              <div style="font-weight:700;font-size:var(--text-sm);">${escapeHtml(mode.replace('_', ' ').toUpperCase())}</div>
              <div class="card-subtitle">${escapeHtml(res.demo_notice)}</div>
              <div class="card-subtitle num-tabular">Expires: ${escapeHtml(String(res.expires_at).slice(0, 19))} UTC</div>
              <a href="${escapeHtml(res.share_url)}" class="btn btn--primary btn--sm" id="mp-open-qr-link" style="margin-block-start:8px;">Open Scanned QR View</a>
            </div>
          </div>
        `;
        document.getElementById('mp-open-qr-link')?.addEventListener('click', () => closeModal());
      }
    } catch (err) {
      if (preview) preview.innerHTML = `<p class="card-subtitle" style="color:var(--color-critical);">${escapeHtml(err.message || 'Unable to generate QR.')}</p>`;
    }
  };

  document.querySelectorAll('[data-popup-qr]').forEach((btn) => {
    btn.addEventListener('click', () => generateMode(btn.getAttribute('data-popup-qr')));
  });

  if (preselectedMode && state.backendOnline) {
    generateMode(preselectedMode);
  }
}

function openCalendarDateModal(store, isoDate) {
  const state = store.getState();
  const appointments = state.smartAppointments || state.fullProfile?.appointments || [];
  const onDate = appointments.filter((a) => String(a.scheduled_at || '').slice(0, 10) === isoDate);

  openModal({
    title: `Appointments on ${isoDate}`,
    bodyHtml: `
      ${
        onDate.length
          ? `<div style="display:grid;gap:var(--space-2);margin-block-end:var(--space-4);">
              ${onDate
                .map(
                  (a) => `
                <div class="surface-card surface-card--subtle" style="padding:var(--space-3);">
                  <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;">
                    <strong>${escapeHtml(a.title)}</strong>
                    <span class="badge badge--demo">${escapeHtml(a.status)}</span>
                  </div>
                  <div class="card-subtitle">${escapeHtml(String(a.scheduled_at).replace('T', ' ').slice(0, 16))} ${a.doctor_name ? `• ${escapeHtml(a.doctor_name)}` : ''}</div>
                  ${a.notes ? `<div class="card-subtitle">${escapeHtml(a.notes)}</div>` : ''}
                  <div style="display:flex;gap:6px;margin-block-start:8px;flex-wrap:wrap;">
                    <button type="button" class="btn btn--secondary btn--sm" data-cal-complete="${escapeHtml(a.id)}">Mark Completed</button>
                    <button type="button" class="btn btn--danger btn--sm" data-cal-cancel="${escapeHtml(a.id)}">Cancel</button>
                  </div>
                </div>`
                )
                .join('')}
            </div>`
          : `<p class="card-subtitle" style="margin-block-end:var(--space-3);">No appointments on this date.</p>`
      }

      <form id="mp-cal-add-form" style="display:grid;gap:var(--space-3);border-top:1px solid var(--color-border-subtle);padding-top:var(--space-3);">
        <div style="font-weight:600;font-size:var(--text-sm);">Add Appointment / Reminder</div>
        <input id="cal-apt-title" class="field__input" required placeholder="Appointment title (e.g. Lab Follow-up)">
        <div class="grid-2">
          <input id="cal-apt-doctor" class="field__input" placeholder="Doctor name">
          <input id="cal-apt-time" type="time" class="field__input" required value="10:30">
        </div>
        <input id="cal-apt-notes" class="field__input" placeholder="Notes or reminder">
        <button type="submit" class="btn btn--primary btn--sm">Save Appointment</button>
      </form>
    `
  });

  document.querySelectorAll('[data-cal-complete]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const apt = appointments.find((a) => a.id === btn.getAttribute('data-cal-complete'));
      if (!apt) return;
      await apiClient.updateAppointment(apt.id, { ...apt, status: 'Completed' });
      closeModal();
      await store.refreshFromBackend();
      showToast('Appointment marked Completed.');
    });
  });

  document.querySelectorAll('[data-cal-cancel]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const apt = appointments.find((a) => a.id === btn.getAttribute('data-cal-cancel'));
      if (!apt) return;
      await apiClient.updateAppointment(apt.id, { ...apt, status: 'Cancelled' });
      closeModal();
      await store.refreshFromBackend();
      showToast('Appointment cancelled.');
    });
  });

  document.getElementById('mp-cal-add-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiClient.createAppointment({
        title: document.getElementById('cal-apt-title').value.trim(),
        doctor_name: document.getElementById('cal-apt-doctor').value.trim(),
        scheduled_at: `${isoDate}T${document.getElementById('cal-apt-time').value || '10:00'}`,
        notes: document.getElementById('cal-apt-notes').value.trim(),
        reminder_minutes: 120,
        status: 'Upcoming'
      });
      closeModal();
      await store.refreshFromBackend();
      showToast('Appointment saved.');
    } catch (err) {
      showToast(err.message || 'Unable to save appointment.');
    }
  });
}

export function bindPatientProfilePage(root, store) {
  bindHeartIntroStage(root);
  bindPatientProfileContent(root, store);
}

export function bindPatientProfileContent(root, store) {
  const profile = store.getState().fullProfile;
  if (!profile) return;
  const id = profile.identity || {};
  const contact = profile.contact || {};
  const vitals = profile.vitals || profile.vital_measurements || [];
  const latestWithHW = vitals.find((v) => v.height_cm || v.weight_kg) || {};

  // Live clock tick (only updates the clock text, never re-renders the page)
  const clockEl = root.querySelector('#mp-live-clock');
  if (clockEl) {
    const tick = setInterval(() => {
      if (!document.body.contains(clockEl)) {
        clearInterval(tick);
        return;
      }
      clockEl.textContent = formatClockTime();
    }, 30000);
  }

  const ensureSignedIn = (onReady) => {
    onReady();
  };

  // Copy Patient ID
  root.querySelector('#mp-copy-id')?.addEventListener('click', () => {
    navigator.clipboard?.writeText(profile.patient_id || '').catch(() => {});
    showToast('Patient ID copied.');
  });

  // Photo Upload
  const photoInput = root.querySelector('#mp-photo-input');
  root.querySelector('#mp-photo-btn')?.addEventListener('click', () => {
    ensureSignedIn(() => photoInput?.click());
  });
  photoInput?.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      await apiClient.uploadProfilePhoto(file);
      await store.refreshFromBackend();
      showToast('Profile photo updated.');
    } catch (err) {
      showToast(err.message || 'Unable to upload photo.');
    }
  });

  // Reveal / Mask Phone & Email
  root.querySelector('#mp-toggle-phone')?.addEventListener('click', () => {
    revealPhone = !revealPhone;
    const valEl = root.querySelector('#mp-phone-val');
    const btn = root.querySelector('#mp-toggle-phone');
    if (valEl) valEl.textContent = revealPhone ? contact.primary_phone || '—' : maskPhone(contact.primary_phone);
    if (btn) btn.textContent = revealPhone ? 'Hide' : 'Reveal';
  });

  root.querySelector('#mp-toggle-email')?.addEventListener('click', () => {
    revealEmail = !revealEmail;
    const valEl = root.querySelector('#mp-email-val');
    const btn = root.querySelector('#mp-toggle-email');
    if (valEl) valEl.textContent = revealEmail ? contact.email || '—' : maskEmail(contact.email);
    if (btn) btn.textContent = revealEmail ? 'Hide' : 'Reveal';
  });

  // Calendar Month Nav & Date Click
  const openCalDateSignedIn = (isoDate) => ensureSignedIn(() => openCalendarDateModal(store, isoDate));
  const rebindCalendar = () => {
    const box = root.querySelector('#mp-calendar-box');
    if (!box) return;
    box.innerHTML = renderCalendarHtml(store.getState().smartAppointments || profile.appointments || []);
    box.querySelector('#mp-cal-prev')?.addEventListener('click', () => {
      calMonth -= 1;
      if (calMonth < 0) {
        calMonth = 11;
        calYear -= 1;
      }
      rebindCalendar();
    });
    box.querySelector('#mp-cal-next')?.addEventListener('click', () => {
      calMonth += 1;
      if (calMonth > 11) {
        calMonth = 0;
        calYear += 1;
      }
      rebindCalendar();
    });
    box.querySelectorAll('[data-cal-date]').forEach((btn) => {
      btn.addEventListener('click', () => openCalDateSignedIn(btn.getAttribute('data-cal-date')));
    });
  };
  root.querySelector('#mp-cal-prev')?.addEventListener('click', () => {
    calMonth -= 1;
    if (calMonth < 0) { calMonth = 11; calYear -= 1; }
    rebindCalendar();
  });
  root.querySelector('#mp-cal-next')?.addEventListener('click', () => {
    calMonth += 1;
    if (calMonth > 11) { calMonth = 0; calYear += 1; }
    rebindCalendar();
  });
  root.querySelectorAll('[data-cal-date]').forEach((btn) => {
    btn.addEventListener('click', () => openCalDateSignedIn(btn.getAttribute('data-cal-date')));
  });

  // Next Tablet Time click -> open Medicine Reminder quick modal
  root.querySelector('#mp-tablet-card')?.addEventListener('click', () => ensureSignedIn(() => {
    const doses = store.getState().medicineDoses || [];
    const next = doses.find((d) => ['Upcoming', 'Reminder sent', 'Snoozed'].includes(d.status));
    if (next) {
      openModal({
        title: 'Medicine Reminder',
        bodyHtml: `
          <div class="surface-card surface-card--subtle" style="padding:var(--space-4);margin-block-end:var(--space-3);">
            <div style="font-weight:700;">${escapeHtml(next.medicine_name)}</div>
            <div class="card-subtitle">Dose: ${escapeHtml(next.prescribed_dose)} ${escapeHtml(next.dosage_unit || '')} • Scheduled: ${escapeHtml(String(next.scheduled_for).replace('T', ' ').slice(0, 16))}</div>
          </div>
          <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
            <button type="button" class="btn btn--primary btn--sm" id="mp-modal-take">I've taken it</button>
            <button type="button" class="btn btn--secondary btn--sm" id="mp-modal-busy">I'm busy right now</button>
            <a href="#/prescriptions" class="btn btn--tertiary btn--sm" id="mp-modal-manage-rx">Manage All Schedules</a>
          </div>
        `
      });
      document.getElementById('mp-modal-manage-rx')?.addEventListener('click', () => closeModal());
      document.getElementById('mp-modal-take')?.addEventListener('click', async () => {
        await apiClient.takeDose(next.id);
        closeModal();
        await store.refreshFromBackend();
        showToast('Confirmed: Dose marked as Taken.');
      });
      document.getElementById('mp-modal-busy')?.addEventListener('click', () => {
        openModal({
          title: "I'm Busy Right Now — Snooze Reminder",
          bodyHtml: `
            <p class="card-subtitle" style="margin-block-end:var(--space-3);">Remind me again in:</p>
            <div style="display:grid;gap:var(--space-2);">
              <button type="button" class="btn btn--secondary" data-mp-snooze="15">15 minutes</button>
              <button type="button" class="btn btn--secondary" data-mp-snooze="30">30 minutes</button>
              <button type="button" class="btn btn--secondary" data-mp-snooze="60">1 hour</button>
            </div>
          `
        });
        document.querySelectorAll('[data-mp-snooze]').forEach((sbtn) => {
          sbtn.addEventListener('click', async () => {
            const mins = Number(sbtn.getAttribute('data-mp-snooze'));
            await apiClient.snoozeDose(next.id, mins);
            closeModal();
            await store.refreshFromBackend();
            showToast(`Reminder snoozed for ${mins} minutes.`);
          });
        });
      });
    } else {
      window.location.hash = '#/prescriptions';
    }
  }));

  // Next Appointment click -> open today's/appointment's date modal
  root.querySelector('#mp-next-apt-btn')?.addEventListener('click', () => {
    const apts = store.getState().smartAppointments || profile.appointments || [];
    const nextApt = apts.find((a) => ['Upcoming', 'Confirmed', 'Rescheduled'].includes(a.status));
    const targetDate = nextApt ? String(nextApt.scheduled_at).slice(0, 10) : new Date().toISOString().slice(0, 10);
    openCalDateSignedIn(targetDate);
  });

  // Notifications enable
  root.querySelector('#mp-enable-notif-btn')?.addEventListener('click', async () => {
    if (typeof Notification === 'undefined') {
      showToast('Browser notifications are not supported.');
      return;
    }
    const perm = await Notification.requestPermission();
    showToast(perm === 'granted' ? 'Notifications enabled.' : `Notification permission: ${perm}`);
  });

  // Medicine Reminder Actions (Taken / Busy -> 15m, 30m, 1h)
  root.querySelectorAll('[data-mp-take-dose]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await apiClient.takeDose(btn.getAttribute('data-mp-take-dose'));
        await store.refreshFromBackend();
        showToast('Dose confirmed as Taken.');
      } catch (err) {
        showToast(err.message || 'Unable to confirm dose.');
      }
    });
  });

  root.querySelectorAll('[data-mp-busy-dose]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const doseId = btn.getAttribute('data-mp-busy-dose');
      openModal({
        title: "I'm Busy Right Now — Snooze Reminder",
        bodyHtml: `
          <p class="card-subtitle" style="margin-block-end:var(--space-3);">Remind me again in:</p>
          <div style="display:grid;gap:var(--space-2);">
            <button type="button" class="btn btn--secondary" data-mp-snooze="15">15 minutes</button>
            <button type="button" class="btn btn--secondary" data-mp-snooze="30">30 minutes</button>
            <button type="button" class="btn btn--secondary" data-mp-snooze="60">1 hour</button>
          </div>
        `
      });
      document.querySelectorAll('[data-mp-snooze]').forEach((sbtn) => {
        sbtn.addEventListener('click', async () => {
          const mins = Number(sbtn.getAttribute('data-mp-snooze'));
          await apiClient.snoozeDose(doseId, mins);
          closeModal();
          await store.refreshFromBackend();
          showToast(`Reminder snoozed for ${mins} minutes.`);
        });
      });
    });
  });

  // Blood Sugar Add & Trend
  root.querySelector('#mp-add-sugar-btn')?.addEventListener('click', () => ensureSignedIn(() => {
    openModal({
      title: 'Add Blood Sugar Reading',
      bodyHtml: `
        <form id="mp-sugar-form" style="display:grid;gap:var(--space-3);">
          <div class="grid-2">
            <input id="mp-glu-val" type="number" step="0.1" class="field__input" required placeholder="Value (e.g. 105)">
            <select id="mp-glu-unit" class="field__select"><option value="mg/dL">mg/dL</option><option value="mmol/L">mmol/L</option></select>
          </div>
          <select id="mp-glu-ctx" class="field__select">
            <option value="fasting">Fasting</option>
            <option value="before_breakfast">Before breakfast</option>
            <option value="after_breakfast">After breakfast</option>
            <option value="before_lunch">Before lunch</option>
            <option value="after_lunch">After lunch</option>
            <option value="before_dinner">Before dinner</option>
            <option value="after_dinner">After dinner</option>
            <option value="bedtime">Bedtime</option>
            <option value="other">Other</option>
          </select>
          <button type="submit" class="btn btn--primary">Save Reading</button>
        </form>
      `
    });
    document.getElementById('mp-sugar-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      await apiClient.addGlucose({
        value: Number(document.getElementById('mp-glu-val').value),
        unit: document.getElementById('mp-glu-unit').value,
        context: document.getElementById('mp-glu-ctx').value,
        source: 'manual_entry'
      });
      closeModal();
      await store.refreshFromBackend();
      showToast('Blood sugar reading saved.');
    });
  }));

  root.querySelector('#mp-sugar-trend-btn')?.addEventListener('click', () => {
    const list = store.getState().glucoseReadings || [];
    openModal({
      title: 'Blood Sugar Saved Readings',
      bodyHtml: list.length
        ? list.slice(0, 10).map((g) => `<div style="padding:6px 0;border-bottom:1px solid var(--color-border-subtle);font-size:var(--text-sm);"><strong>${escapeHtml(String(g.display_value))} ${escapeHtml(g.unit)}</strong> (${escapeHtml(g.context)}) — ${escapeHtml(String(g.measured_at).replace('T', ' ').slice(0, 16))}</div>`).join('')
        : '<p class="card-subtitle">No blood sugar readings saved yet.</p>'
    });
  });

  root.querySelector('#mp-hr-trend-btn')?.addEventListener('click', () => {
    const list = (profile.vitals || profile.vital_measurements || []).filter((v) => v.device_source === 'rppg_estimate');
    openModal({
      title: 'Contactless Heart Rate History (Pulse Scan)',
      bodyHtml: list.length
        ? list.map((v) => `<div style="padding:6px 0;border-bottom:1px solid var(--color-border-subtle);font-size:var(--text-sm);"><strong>${escapeHtml(String(v.pulse_bpm))} BPM</strong> • Quality: ${escapeHtml(v.signal_quality || 'Recorded')} — ${escapeHtml(String(v.measured_at).replace('T', ' ').slice(0, 16))}</div>`).join('')
        : '<p class="card-subtitle">No Pulse Scan readings saved yet.</p>'
    });
  });

  // Edit Profile / Personal Information (Email remains unchanged / read-only)
  const openEditPersonalModal = () => {
    openModal({
      title: 'Edit Personal Information',
      bodyHtml: `
        <form id="mp-personal-form" style="display:grid;gap:var(--space-3);">
          <div>
            <label class="field__label">Full Name</label>
            <input id="ep-name" class="field__input" required value="${escapeHtml(id.full_name || '')}">
          </div>
          <div class="grid-2">
            <div>
              <label class="field__label">Date of Birth</label>
              <input id="ep-dob" type="date" class="field__input" value="${escapeHtml(id.date_of_birth || '')}">
            </div>
            <div>
              <label class="field__label">Gender</label>
              <input id="ep-gender" class="field__input" value="${escapeHtml(id.gender_identity || id.sex_at_birth || '')}">
            </div>
          </div>
          <div class="grid-2">
            <div>
              <label class="field__label">Phone Number</label>
              <input id="ep-phone" class="field__input" value="${escapeHtml(contact.primary_phone || '')}">
            </div>
            <div>
              <label class="field__label">Email (Read-only)</label>
              <input class="field__input" value="${escapeHtml(contact.email || '')}" disabled>
            </div>
          </div>
          <div>
            <label class="field__label">Address</label>
            <input id="ep-addr" class="field__input" value="${escapeHtml((profile.addresses || [])[0]?.line1 || '')}" placeholder="Street address">
          </div>
          <div>
            <label class="field__label">Preferred Language</label>
            <select id="ep-lang" class="field__select">
              <option value="English" ${id.primary_language === 'English' ? 'selected' : ''}>English</option>
              <option value="Hindi" ${id.primary_language === 'Hindi' ? 'selected' : ''}>Hindi</option>
              <option value="Telugu" ${id.primary_language === 'Telugu' ? 'selected' : ''}>Telugu</option>
            </select>
          </div>
          <button type="submit" class="btn btn--primary">Save Personal Details</button>
        </form>
      `
    });
    document.getElementById('mp-personal-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await apiClient.profileAction('/identity', 'PUT', {
          full_name: document.getElementById('ep-name').value.trim(),
          preferred_name: id.preferred_name || '',
          date_of_birth: document.getElementById('ep-dob').value || id.date_of_birth || '1982-04-14',
          sex_at_birth: id.sex_at_birth || 'Male',
          gender_identity: document.getElementById('ep-gender').value.trim(),
          blood_group: id.blood_group || 'O+',
          marital_status: id.marital_status || '',
          nationality: id.nationality || '',
          primary_language: document.getElementById('ep-lang').value
        });
        const nextPhone = document.getElementById('ep-phone').value.trim();
        const nextAddr = document.getElementById('ep-addr')?.value.trim() || '';
        const addrObj = (profile.addresses || [])[0] || {};
        await apiClient.profileAction('/contact', 'PUT', {
          primary_phone: nextPhone || contact.primary_phone || '',
          alternate_phone: contact.alternate_phone || '',
          email: contact.email || 'demo.patient@subrosa.example',
          preferred_channel: contact.preferred_channel || 'Phone & In-App',
          address_type: addrObj.address_type || 'Home',
          line1: nextAddr || addrObj.line1 || '',
          line2: addrObj.line2 || '',
          city: addrObj.city || '',
          state: addrObj.state || '',
          postal_code: addrObj.postal_code || '',
          country: addrObj.country || 'India'
        });
        closeModal();
        await store.refreshFromBackend();
        showToast('Personal information saved.');
      } catch (err) {
        showToast(err.message || 'Unable to save profile.');
      }
    });
  };

  root.querySelector('#mp-edit-profile-btn')?.addEventListener('click', () => ensureSignedIn(openEditPersonalModal));
  root.querySelector('#mp-edit-personal-btn')?.addEventListener('click', () => ensureSignedIn(openEditPersonalModal));

  // Edit Basic Health Information (Height, Weight, Blood Group)
  root.querySelector('#mp-edit-health-btn')?.addEventListener('click', () => ensureSignedIn(() => {
    openModal({
      title: 'Edit Basic Health Information',
      bodyHtml: `
        <form id="mp-health-form" style="display:grid;gap:var(--space-3);">
          <div class="grid-2">
            <div>
              <label class="field__label">Height (cm)</label>
              <input id="eh-height" type="number" step="0.1" class="field__input" value="${escapeHtml(String(latestWithHW.height_cm || ''))}">
            </div>
            <div>
              <label class="field__label">Weight (kg)</label>
              <input id="eh-weight" type="number" step="0.1" class="field__input" value="${escapeHtml(String(latestWithHW.weight_kg || ''))}">
            </div>
          </div>
          <div>
            <label class="field__label">Blood Group</label>
            <select id="eh-bg" class="field__select">
              ${['O+', 'O-', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-'].map((bg) => `<option value="${bg}" ${id.blood_group === bg ? 'selected' : ''}>${bg}</option>`).join('')}
            </select>
          </div>
          <button type="submit" class="btn btn--primary">Save Basic Health Info</button>
        </form>
      `
    });
    document.getElementById('mp-health-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const h = Number(document.getElementById('eh-height').value || 0);
        const w = Number(document.getElementById('eh-weight').value || 0);
        if (h > 0 || w > 0) {
          await apiClient.profileAction('/vitals', 'POST', {
            height_cm: h || null,
            weight_kg: w || null,
            device_source: 'manual_entry',
            notes: 'Updated from My Profile Basic Health Information'
          });
        }
        await apiClient.profileAction('/identity', 'PUT', {
          full_name: id.full_name || 'Patient',
          preferred_name: id.preferred_name || '',
          date_of_birth: id.date_of_birth || '1982-04-14',
          sex_at_birth: id.sex_at_birth || 'Male',
          gender_identity: id.gender_identity || '',
          blood_group: document.getElementById('eh-bg').value,
          marital_status: id.marital_status || '',
          nationality: id.nationality || '',
          primary_language: id.primary_language || 'English'
        });
        closeModal();
        await store.refreshFromBackend();
        showToast('Basic health information saved.');
      } catch (err) {
        showToast(err.message || 'Unable to save health info.');
      }
    });
  }));

  // Emergency Contacts (2-5 contacts: add, edit, remove, priority)
  const openEcModal = (existing = null) => {
    openModal({
      title: existing ? 'Edit Emergency Contact' : 'Add Emergency Contact',
      bodyHtml: `
        <form id="mp-ec-form" style="display:grid;gap:var(--space-3);">
          <input id="ec-name" class="field__input" required placeholder="Full Name" value="${escapeHtml(existing?.contact_name || '')}">
          <div class="grid-2">
            <input id="ec-rel" class="field__input" required placeholder="Relationship (e.g. Spouse)" value="${escapeHtml(existing?.relationship || '')}">
            <input id="ec-prio" type="number" min="1" max="5" class="field__input" required value="${escapeHtml(String(existing?.priority_order || 1))}">
          </div>
          <input id="ec-phone" class="field__input" required placeholder="Primary Phone" value="${escapeHtml(existing?.primary_phone || '')}">
          <button type="submit" class="btn btn--primary">${existing ? 'Save Contact' : 'Add Contact'}</button>
        </form>
      `
    });
    document.getElementById('mp-ec-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = {
        contact_name: document.getElementById('ec-name').value.trim(),
        relationship: document.getElementById('ec-rel').value.trim(),
        primary_phone: document.getElementById('ec-phone').value.trim(),
        priority_order: Number(document.getElementById('ec-prio').value || 1),
        can_receive_alerts: true
      };
      try {
        if (existing) {
          await apiClient.profileAction(`/emergency-contacts/${encodeURIComponent(existing.id)}`, 'PUT', payload);
        } else {
          await apiClient.profileAction('/emergency-contacts', 'POST', payload);
        }
        closeModal();
        await store.refreshFromBackend();
        showToast(existing ? 'Emergency contact updated.' : 'Emergency contact added.');
      } catch (err) {
        showToast(err.message || 'Unable to save contact.');
      }
    });
  };

  root.querySelector('#mp-add-ec-btn')?.addEventListener('click', () => ensureSignedIn(() => openEcModal()));
  root.querySelectorAll('[data-mp-edit-ec]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const c = (profile.emergency_contacts || []).find((x) => x.id === btn.getAttribute('data-mp-edit-ec'));
      if (c) ensureSignedIn(() => openEcModal(c));
    });
  });
  root.querySelectorAll('[data-mp-del-ec]').forEach((btn) => {
    btn.addEventListener('click', () => ensureSignedIn(async () => {
      await apiClient.profileAction(`/emergency-contacts/${encodeURIComponent(btn.getAttribute('data-mp-del-ec'))}`, 'DELETE');
      await store.refreshFromBackend();
      showToast('Emergency contact removed.');
    }));
  });

  // Share QR & 3-Card Demo QR Buttons
  root.querySelector('#mp-share-qr-btn')?.addEventListener('click', () => ensureSignedIn(() => openDemoQrPopup(store)));
  root.querySelectorAll('[data-mp-demo-qr]').forEach((btn) => {
    btn.addEventListener('click', () => ensureSignedIn(() => openDemoQrPopup(store, btn.getAttribute('data-mp-demo-qr'))));
  });

  // Active Schedule, Vitals, Glucose History, Recent Activity & Key Health Trends
  bindActiveScheduleVitalsSection(root, store);
}
