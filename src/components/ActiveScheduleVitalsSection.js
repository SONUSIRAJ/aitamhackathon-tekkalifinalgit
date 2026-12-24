import { escapeHtml, runWithButtonLoading, showToast } from '../utils/dom.js';
import { renderProvenanceBadge } from './ProvenanceBadge.js';
import { renderSafetyBanner } from './SafetyBanner.js';
import { renderHealthTrendsCardShell, bindHealthTrendsCard } from './HealthTrendsCard.js?v=20';
import { openModal, closeModal } from './Modal.js';
import { apiClient } from '../services/apiClient.js';

const GLUCOSE_CONTEXT_LABELS = {
  fasting: 'Fasting',
  before_breakfast: 'Before breakfast',
  after_breakfast: 'After breakfast',
  before_lunch: 'Before lunch',
  after_lunch: 'After lunch',
  before_dinner: 'Before dinner',
  after_dinner: 'After dinner',
  bedtime: 'Bedtime',
  other: 'Other'
};

/**
 * Renders the live daily health widgets section:
 * Upcoming Appointments, Medicine Reminders, Daily Blood Glucose,
 * Contactless Heart Rate, Active Medicines/Conditions, Glucose History,
 * Recent Health Activity, Key Health Trends, and Safety Banner.
 */
export function renderActiveScheduleVitalsSection(state) {
  const isAuth = Boolean(state.authToken && state.backendOnline);

  const allApts = state.smartAppointments || state.fullProfile?.appointments || [];
  const activeApts = allApts.filter((a) => ['Upcoming', 'Confirmed', 'Rescheduled'].includes(a.status));
  const nextApt = activeApts[0] || null;
  const pastApts = allApts.filter((a) => ['Completed', 'Cancelled'].includes(a.status)).slice(0, 3);

  const doses = state.medicineDoses || [];
  const nextDose = doses.find((d) => ['Upcoming', 'Reminder sent', 'Snoozed'].includes(d.status)) || null;
  const completedDoses = doses.filter((d) => d.status === 'Taken').slice(0, 3);

  const glucoseReadings = state.glucoseReadings || [];
  const latestGlucose = glucoseReadings[0] || null;
  const todayIso = new Date().toISOString().slice(0, 10);
  const todayReadings = glucoseReadings.filter((r) => String(r.measured_at || '').slice(0, 10) === todayIso);
  const dailyAvgMgDl =
    todayReadings.length >= 2
      ? Math.round(todayReadings.reduce((acc, r) => acc + Number(r.value_mg_dl || 0), 0) / todayReadings.length)
      : null;
  const glucoseTarget = state.glucoseTarget || null;

  const vitals = state.fullProfile?.vitals || state.fullProfile?.vital_measurements || [];
  const latestRppg =
    vitals.find((v) => v.device_source === 'rppg_estimate') ||
    (state.rppgMeasurements || [])[0] ||
    null;

  const conditions = state.fullProfile?.medical_history?.chronic_conditions || [];
  const allergies = state.fullProfile?.allergies || [];
  const activeMedicines = (state.prescriptions || []).slice(0, 3);
  const docs = state.documents || [];
  const latestDoc = docs[0] || null;

  const activity = [];
  docs.slice(0, 2).forEach((d) => {
    activity.push({
      title: `Report uploaded: ${d.name}`,
      date: d.uploadedAt || 'Recent',
      status: d.status || 'Ready to review',
      provenance: d.provenance || 'extracted'
    });
  });
  (state.symptomsAndHistory || []).slice(0, 1).forEach((s) => {
    activity.push({
      title: `Symptom entry: ${s.title}`,
      date: s.loggedAt || 'Recent',
      status: s.severity || 'Logged',
      provenance: s.provenance || 'patient_provided'
    });
  });

  return `
    <!-- ACTIVE WORKSPACE SCHEDULE, VITALS & RECENT HEALTH ACTIVITY -->
    <section class="surface-card" id="mp-active-schedule-vitals" aria-labelledby="ov-active-heading">
      <div class="card-header" style="margin-block-end:var(--space-4);">
        <div>
          <h2 id="ov-active-heading" class="card-title" style="font-size:var(--text-lg);">Your Active Schedule &amp; Vitals</h2>
          <p class="card-subtitle">Live upcoming appointments, medicine reminders, blood glucose, and recent Pulse Scan readings.</p>
        </div>
        <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
          <button type="button" class="btn btn--primary btn--sm" id="dash-add-apt-btn" ${!isAuth ? 'disabled title="Sign in to manage appointments"' : ''}>+ Add Appointment</button>
          <button type="button" class="btn btn--secondary btn--sm" id="dash-add-glucose-btn" ${!isAuth ? 'disabled title="Sign in to record readings"' : ''}>Record Glucose</button>
        </div>
      </div>

      <div class="grid-2" style="margin-block-end:var(--space-5);">
        <div class="sub-panel">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:var(--space-2);margin-block-end:var(--space-2);">
            <strong style="color:var(--color-navy-900);">Your Upcoming Appointments</strong>
            ${nextApt ? `<span class="badge badge--evidence">${escapeHtml(nextApt.status)}</span>` : ''}
          </div>
          ${
            nextApt
              ? `<div class="num-tabular" style="font-size:var(--text-sm);display:grid;gap:4px;margin-block-end:var(--space-3);">
                  <div><strong>${escapeHtml(nextApt.title)}</strong></div>
                  ${nextApt.doctor_name ? `<div>Doctor: ${escapeHtml(nextApt.doctor_name)}${nextApt.specialization ? ` (${escapeHtml(nextApt.specialization)})` : ''}</div>` : ''}
                  <div>Date &amp; Time: ${escapeHtml(String(nextApt.scheduled_at).replace('T', ' ').slice(0, 16))} (${escapeHtml(nextApt.visit_mode || 'In-Person')})</div>
                  ${nextApt.location ? `<div>Clinic: ${escapeHtml(nextApt.location)}</div>` : ''}
                </div>
                <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
                  <button type="button" class="btn btn--secondary btn--sm" data-apt-reschedule="${escapeHtml(nextApt.id)}" ${!isAuth ? 'disabled' : ''}>Reschedule</button>
                  <button type="button" class="btn btn--danger btn--sm" data-apt-cancel="${escapeHtml(nextApt.id)}" ${!isAuth ? 'disabled' : ''}>Cancel</button>
                </div>`
              : `<p class="card-subtitle" style="margin-block-end:var(--space-3);">No upcoming doctor appointments scheduled.</p>
                 <button type="button" class="btn btn--secondary btn--sm" id="dash-empty-apt-btn" ${!isAuth ? 'disabled title="Sign in required"' : ''}>Schedule an Appointment</button>`
          }
        </div>

        <div class="sub-panel" style="${nextDose ? 'background:var(--color-tint-teal);border-color:var(--color-tint-teal-border);' : ''}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:var(--space-2);margin-block-end:var(--space-2);">
            <strong style="color:var(--color-navy-900);">Upcoming Medicine Reminder</strong>
            ${nextDose ? `<span class="badge badge--warning">${escapeHtml(nextDose.status)}</span>` : `<a href="#/prescriptions" class="btn btn--tertiary btn--sm">Manage</a>`}
          </div>
          ${
            nextDose
              ? `<div class="num-tabular" style="font-size:var(--text-sm);display:grid;gap:4px;margin-block-end:var(--space-3);">
                  <div><strong>${escapeHtml(nextDose.medicine_name)}</strong>${nextDose.strength ? ` (${escapeHtml(nextDose.strength)})` : ''} — ${escapeHtml(nextDose.prescribed_dose)} ${escapeHtml(nextDose.dosage_unit || '')}</div>
                  <div>Scheduled: ${escapeHtml(String(nextDose.scheduled_for).replace('T', ' ').slice(0, 16))}</div>
                  ${nextDose.instructions ? `<div>${escapeHtml(nextDose.instructions)}</div>` : ''}
                </div>
                <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
                  <button type="button" class="btn btn--primary btn--sm" data-dash-take-dose="${escapeHtml(nextDose.id)}">I've taken it</button>
                  <button type="button" class="btn btn--secondary btn--sm" data-dash-busy-dose="${escapeHtml(nextDose.id)}">I'm busy right now</button>
                </div>`
              : `<p class="card-subtitle" style="margin-block-end:var(--space-3);">No pending medicine reminders right now.</p>
                 <a href="#/prescriptions" class="btn btn--secondary btn--sm">Set Up Medicine Schedule</a>`
          }
        </div>
      </div>

      <div class="grid-4" style="margin-block-end:var(--space-4);">
        <div class="sub-panel" style="padding:var(--space-3);">
          <div class="card-subtitle">Daily Blood Glucose</div>
          <div class="num-tabular" style="font-size:var(--text-lg);font-weight:600;color:var(--color-teal-deep);margin-block:4px;">
            ${latestGlucose ? `${escapeHtml(String(latestGlucose.display_value))} ${escapeHtml(latestGlucose.unit)}` : 'No reading yet'}
          </div>
          <div class="card-subtitle num-tabular">
            ${
              latestGlucose
                ? `${escapeHtml(GLUCOSE_CONTEXT_LABELS[latestGlucose.context] || latestGlucose.context)} • ${dailyAvgMgDl !== null ? `${dailyAvgMgDl} mg/dL today avg` : `${todayReadings.length} today`}`
                : glucoseTarget
                  ? `Target: ${glucoseTarget.fasting_min_mg_dl || '—'}–${glucoseTarget.fasting_max_mg_dl || '—'} mg/dL`
                  : 'No reading recorded yet.'
            }
          </div>
        </div>

        <div class="sub-panel" style="padding:var(--space-3);">
          <div class="card-subtitle">Contactless Heart Rate</div>
          <div class="num-tabular" style="font-size:var(--text-lg);font-weight:600;color:var(--accent-pulse);margin-block:4px;">
            ${latestRppg?.pulse_bpm || latestRppg?.bpm ? `${escapeHtml(String(latestRppg.pulse_bpm || latestRppg.bpm))} BPM` : 'Not measured'}
          </div>
          <div class="card-subtitle num-tabular">
            ${
              latestRppg
                ? `${escapeHtml(latestRppg.signal_quality || latestRppg.quality || 'Recorded')} • <a href="#/rppg-scanner">Open Pulse Scan</a>`
                : '<a href="#/rppg-scanner">Start Pulse Scan &rarr;</a>'
            }
          </div>
        </div>

        <div class="sub-panel" style="padding:var(--space-3);">
          <div class="card-subtitle">Active Medicines &amp; Conditions</div>
          <div class="num-tabular" style="font-size:var(--text-sm);font-weight:600;color:var(--color-navy-900);margin-block:4px;">
            ${activeMedicines.length} medicines • ${conditions.length} conditions • ${allergies.length} allergies
          </div>
          <div class="card-subtitle">${latestDoc ? `Latest report: ${escapeHtml(latestDoc.name)}` : 'No reports uploaded yet.'}</div>
        </div>

        <div class="sub-panel" style="padding:var(--space-3);">
          <div class="card-subtitle">Recent Activity &amp; Doses</div>
          <div class="num-tabular" style="font-size:var(--text-sm);font-weight:600;color:var(--color-navy-900);margin-block:4px;">
            ${activity.length} recent entries • ${completedDoses.length} doses taken
          </div>
          <div class="card-subtitle">${pastApts.length} past check-up${pastApts.length === 1 ? '' : 's'} logged</div>
        </div>
      </div>

      ${
        glucoseReadings.length
          ? `<details>
              <summary style="cursor:pointer;font-size:var(--text-sm);font-weight:600;color:var(--accent-cyan);">
                View Glucose History &amp; Contexts (<span class="num-tabular">${glucoseReadings.length}</span>)
              </summary>
              <div class="data-table-wrap" style="margin-block-start:var(--space-3);">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Value</th>
                      <th scope="col">Context</th>
                      <th scope="col">Time</th>
                      <th scope="col">Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${glucoseReadings
                      .slice(0, 8)
                      .map(
                        (g) => `
                      <tr>
                        <td style="font-weight:600;">${escapeHtml(String(g.display_value))} ${escapeHtml(g.unit)}</td>
                        <td>${escapeHtml(GLUCOSE_CONTEXT_LABELS[g.context] || g.context)}</td>
                        <td>${escapeHtml(String(g.measured_at).replace('T', ' ').slice(0, 16))}</td>
                        <td>${escapeHtml(g.source)}</td>
                      </tr>`
                      )
                      .join('')}
                  </tbody>
                </table>
              </div>
            </details>`
          : ''
      }

      ${
        activity.length
          ? `<details style="margin-block-start:var(--space-3);">
              <summary style="cursor:pointer;font-size:var(--text-sm);font-weight:600;color:var(--accent-cyan);">
                Recent Health Activity (<span class="num-tabular">${activity.length}</span>)
              </summary>
              <div style="display:grid;gap:var(--space-2);margin-block-start:var(--space-3);">
                ${activity
                  .map(
                    (ev) => `
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:var(--space-2);padding-block-end:6px;border-block-end:1px solid var(--color-border-subtle);">
                    <div>
                      <div style="font-size:var(--text-sm);font-weight:500;">${escapeHtml(ev.title)}</div>
                      <div class="card-subtitle num-tabular">${escapeHtml(ev.date)} • ${escapeHtml(ev.status)}</div>
                    </div>
                    ${renderProvenanceBadge(ev.provenance)}
                  </div>`
                  )
                  .join('')}
              </div>
            </details>`
          : ''
      }
    </section>

    ${renderHealthTrendsCardShell(state)}

    ${renderSafetyBanner()}
  `;
}

function openAppointmentModal(store, existing = null) {
  const isEdit = Boolean(existing);
  openModal({
    title: isEdit ? 'Reschedule / Edit Appointment' : 'Schedule Doctor Appointment',
    bodyHtml: `
      <form id="apt-modal-form" style="display:grid;gap:var(--space-3);">
        <div>
          <label class="field__label" for="apt-title">Consultation Purpose</label>
          <input id="apt-title" class="field__input" required value="${escapeHtml(existing?.title || '')}" placeholder="e.g. Quarterly Diabetes & BP Check-up">
        </div>
        <div class="grid-2">
          <div>
            <label class="field__label" for="apt-doctor">Doctor's Name</label>
            <input id="apt-doctor" class="field__input" value="${escapeHtml(existing?.doctor_name || '')}" placeholder="Dr. Kavita Rao">
          </div>
          <div>
            <label class="field__label" for="apt-spec">Specialization</label>
            <input id="apt-spec" class="field__input" value="${escapeHtml(existing?.specialization || '')}" placeholder="Internal Medicine">
          </div>
        </div>
        <div class="grid-2">
          <div>
            <label class="field__label" for="apt-dt">Date &amp; Time</label>
            <input id="apt-dt" type="datetime-local" class="field__input" required value="${escapeHtml((existing?.scheduled_at || '').slice(0, 16))}">
          </div>
          <div>
            <label class="field__label" for="apt-mode">Consultation Type</label>
            <select id="apt-mode" class="field__select">
              <option value="In-Person" ${existing?.visit_mode === 'In-Person' ? 'selected' : ''}>In-Person</option>
              <option value="Telehealth" ${existing?.visit_mode === 'Telehealth' ? 'selected' : ''}>Telehealth</option>
            </select>
          </div>
        </div>
        <div class="grid-2">
          <div>
            <label class="field__label" for="apt-loc">Hospital / Clinic</label>
            <input id="apt-loc" class="field__input" value="${escapeHtml(existing?.location || '')}" placeholder="Clinic name or room">
          </div>
          <div>
            <label class="field__label" for="apt-contact">Clinic Contact</label>
            <input id="apt-contact" class="field__input" value="${escapeHtml(existing?.contact_info || '')}" placeholder="Phone number">
          </div>
        </div>
        <div class="grid-2">
          <div>
            <label class="field__label" for="apt-rem">Reminder Interval</label>
            <select id="apt-rem" class="field__select">
              <option value="1440" ${Number(existing?.reminder_minutes) === 1440 ? 'selected' : ''}>1 day before</option>
              <option value="120" ${!existing || Number(existing?.reminder_minutes) === 120 ? 'selected' : ''}>2 hours before</option>
              <option value="30" ${Number(existing?.reminder_minutes) === 30 ? 'selected' : ''}>30 minutes before</option>
            </select>
          </div>
          <div>
            <label class="field__label" for="apt-status">Status</label>
            <select id="apt-status" class="field__select">
              <option value="Upcoming" ${existing?.status === 'Upcoming' ? 'selected' : ''}>Upcoming</option>
              <option value="Confirmed" ${existing?.status === 'Confirmed' ? 'selected' : ''}>Confirmed</option>
              <option value="Rescheduled" ${existing?.status === 'Rescheduled' ? 'selected' : ''}>Rescheduled</option>
              <option value="Completed" ${existing?.status === 'Completed' ? 'selected' : ''}>Completed</option>
            </select>
          </div>
        </div>
        <button type="submit" class="btn btn--primary" id="apt-save-btn">${isEdit ? 'Save Changes' : 'Save Appointment'}</button>
      </form>
    `
  });

  document.getElementById('apt-modal-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const submitBtn = document.getElementById('apt-save-btn');
    const payload = {
      title: document.getElementById('apt-title').value.trim(),
      doctor_name: document.getElementById('apt-doctor').value.trim(),
      specialization: document.getElementById('apt-spec').value.trim(),
      scheduled_at: document.getElementById('apt-dt').value,
      visit_mode: document.getElementById('apt-mode').value,
      location: document.getElementById('apt-loc').value.trim(),
      contact_info: document.getElementById('apt-contact').value.trim(),
      reminder_minutes: Number(document.getElementById('apt-rem').value || 120),
      status: isEdit ? document.getElementById('apt-status').value : 'Upcoming',
      notes: ''
    };
    await runWithButtonLoading(submitBtn, 'Saving...', async () => {
      try {
        if (isEdit) {
          await apiClient.updateAppointment(existing.id, payload);
        } else {
          await apiClient.createAppointment(payload);
        }
        closeModal();
        await store.refreshFromBackend();
        showToast(isEdit ? 'Appointment updated.' : 'Appointment scheduled.');
      } catch (err) {
        showToast(err.message || 'Unable to save appointment.');
      }
    });
  });
}

function openGlucoseModal(store) {
  openModal({
    title: 'Record Blood Glucose Reading',
    bodyHtml: `
      <form id="glucose-modal-form" style="display:grid;gap:var(--space-3);">
        <div class="grid-2">
          <div>
            <label class="field__label" for="glu-val">Reading Value</label>
            <input id="glu-val" type="number" step="0.1" min="10" max="1200" class="field__input" required placeholder="e.g. 112">
          </div>
          <div>
            <label class="field__label" for="glu-unit">Unit</label>
            <select id="glu-unit" class="field__select">
              <option value="mg/dL">mg/dL</option>
              <option value="mmol/L">mmol/L</option>
            </select>
          </div>
        </div>
        <div>
          <label class="field__label" for="glu-ctx">Measurement Context</label>
          <select id="glu-ctx" class="field__select">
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
        </div>
        <div>
          <label class="field__label" for="glu-time">Measurement Time</label>
          <input id="glu-time" type="datetime-local" class="field__input" value="${new Date().toISOString().slice(0, 16)}">
        </div>
        <div>
          <label class="field__label" for="glu-notes">Notes (optional)</label>
          <input id="glu-notes" class="field__input" placeholder="e.g. 2 hours after lunch">
        </div>
        <button type="submit" class="btn btn--primary" id="glu-save-btn">Save Reading</button>
      </form>
    `
  });

  document.getElementById('glucose-modal-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById('glu-save-btn');
    await runWithButtonLoading(saveBtn, 'Saving...', async () => {
      try {
        await apiClient.addGlucose({
          value: Number(document.getElementById('glu-val').value),
          unit: document.getElementById('glu-unit').value,
          context: document.getElementById('glu-ctx').value,
          measured_at: document.getElementById('glu-time').value,
          source: 'manual_entry',
          notes: document.getElementById('glu-notes').value.trim()
        });
        closeModal();
        await store.refreshFromBackend();
        showToast('Blood glucose reading saved.');
      } catch (err) {
        showToast(err.message || 'Unable to save glucose reading.');
      }
    });
  });
}

export function bindActiveScheduleVitalsSection(root, store) {
  bindHealthTrendsCard(root, store);

  const allApts = store.getState().smartAppointments || store.getState().fullProfile?.appointments || [];

  root.querySelector('#dash-add-apt-btn')?.addEventListener('click', () => openAppointmentModal(store));
  root.querySelector('#dash-empty-apt-btn')?.addEventListener('click', () => openAppointmentModal(store));

  root.querySelectorAll('[data-apt-reschedule]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const apt = allApts.find((a) => a.id === btn.getAttribute('data-apt-reschedule'));
      if (apt) openAppointmentModal(store, { ...apt, status: 'Rescheduled' });
    });
  });

  root.querySelectorAll('[data-apt-cancel]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const apt = allApts.find((a) => a.id === btn.getAttribute('data-apt-cancel'));
      if (!apt) return;
      runWithButtonLoading(btn, 'Cancelling...', async () => {
        try {
          await apiClient.updateAppointment(apt.id, {
            title: apt.title,
            doctor_name: apt.doctor_name || '',
            specialization: apt.specialization || '',
            location: apt.location || '',
            visit_mode: apt.visit_mode || 'In-Person',
            scheduled_at: apt.scheduled_at,
            contact_info: apt.contact_info || '',
            reminder_minutes: apt.reminder_minutes ?? 120,
            status: 'Cancelled',
            notes: apt.notes || ''
          });
          await store.refreshFromBackend();
          showToast('Appointment cancelled.');
        } catch (err) {
          showToast(err.message || 'Unable to cancel appointment.');
        }
      });
    });
  });

  root.querySelector('#dash-add-glucose-btn')?.addEventListener('click', () => openGlucoseModal(store));

  root.querySelectorAll('[data-dash-take-dose]').forEach((btn) => {
    btn.addEventListener('click', () =>
      runWithButtonLoading(btn, 'Saving...', async () => {
        try {
          await apiClient.takeDose(btn.getAttribute('data-dash-take-dose'));
          await store.refreshFromBackend();
          showToast('Dose confirmed as Taken.');
        } catch (err) {
          showToast(err.message || 'Unable to confirm dose.');
        }
      })
    );
  });

  root.querySelectorAll('[data-dash-busy-dose]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const doseId = btn.getAttribute('data-dash-busy-dose');
      openModal({
        title: 'Snooze Medicine Reminder',
        bodyHtml: `
          <p class="card-subtitle" style="margin-block-end:var(--space-3);">Choose when you would like to be reminded again:</p>
          <div style="display:grid;gap:var(--space-2);">
            <button type="button" class="btn btn--secondary" data-snooze-min="15">Remind me in 15 minutes</button>
            <button type="button" class="btn btn--secondary" data-snooze-min="30">Remind me in 30 minutes</button>
            <button type="button" class="btn btn--secondary" data-snooze-min="60">Remind me in 1 hour</button>
          </div>
        `
      });
      document.querySelectorAll('[data-snooze-min]').forEach((sbtn) => {
        sbtn.addEventListener('click', async () => {
          const mins = Number(sbtn.getAttribute('data-snooze-min'));
          try {
            await apiClient.snoozeDose(doseId, mins);
            closeModal();
            await store.refreshFromBackend();
            showToast(`Reminder snoozed for ${mins} minutes.`);
          } catch (err) {
            showToast(err.message || 'Unable to snooze reminder.');
          }
        });
      });
    });
  });
}
