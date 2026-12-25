import { escapeHtml, runWithButtonLoading, showToast } from '../utils/dom.js';
import { renderProvenanceBadge } from '../components/ProvenanceBadge.js';
import { renderSafetyBanner } from '../components/SafetyBanner.js';
import { closeModal, openModal } from '../components/Modal.js';
import { PrescriptionScannerModal } from '../components/PrescriptionScannerModal.js?v=2';
import { apiClient } from '../services/apiClient.js';

export function renderPrescriptionSummaryPage(state) {
  return `
    ${renderSafetyBanner('default', 'Prescription summaries organize entered or extracted medicines for readability. Never invent dosages or alter instructions without consulting a qualified prescriber or pharmacist.')}

    <section class="surface-card">
      <div class="card-header">
        <div>
          <h1 class="card-title" style="font-size:var(--text-xl);">Prescription Summary &amp; Verification</h1>
          <p class="card-subtitle">Enter, edit, and verify medication details. Numeric dosages remain locked across language views.</p>
        </div>
        <div style="display:flex;gap:var(--space-2);align-items:center;flex-wrap:wrap;">
          <label for="rx-lang-select" class="sr-only">Instruction Language</label>
          <select id="rx-lang-select" class="field__select" style="width:auto;">
            <option value="en" ${state.preferredLanguage === 'en' ? 'selected' : ''}>English</option>
            <option value="hi" ${state.preferredLanguage === 'hi' ? 'selected' : ''}>Hindi (हिन्दी)</option>
            <option value="te" ${state.preferredLanguage === 'te' ? 'selected' : ''}>Telugu (తెలుగు)</option>
          </select>
          <button type="button" class="btn btn--teal btn--sm" id="rx-scan-open">Scan Prescription</button>
          <button type="button" class="btn btn--primary btn--sm" id="rx-add-open">+ Add Prescription</button>
        </div>
      </div>

      <div class="grid-2">
        ${state.prescriptions
          .map((rx) => {
            const note =
              state.preferredLanguage === 'hi' && rx.hindiNote
                ? rx.hindiNote
                : state.preferredLanguage === 'te' && rx.teluguNote
                ? rx.teluguNote
                : rx.instruction;
            const sched = rx.schedule || {};
            return `
            <article class="sub-panel">
              <div style="display:flex;justify-content:space-between;gap:var(--space-2);flex-wrap:wrap;margin-block-end:var(--space-2);align-items:center;">
                <h2 class="card-title">${escapeHtml(rx.medication)}</h2>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  ${renderProvenanceBadge(rx.provenance)}
                  <span class="badge ${rx.verified ? 'badge--clinician' : 'badge--warning'}">
                    ${rx.verified ? 'Verified' : 'Needs Verification'}
                  </span>
                  ${sched.prn ? '<span class="badge badge--warning">PRN</span>' : ''}
                </div>
              </div>
              <p class="num-tabular" style="font-size:var(--text-sm);margin-block-end:var(--space-2);">
                <strong>Dosage:</strong> ${escapeHtml(rx.dosage)}
                ${rx.frequency ? `<span class="card-subtitle"> • ${escapeHtml(rx.frequency)}</span>` : ''}
                ${rx.duration ? `<span class="card-subtitle"> • ${escapeHtml(rx.duration)}</span>` : ''}
              </p>
              <div class="card-subtitle num-tabular" style="margin-block-end:var(--space-3);">
                <strong>Schedule:</strong> Morning: ${sched.morning ? 'Yes' : '—'} • Afternoon: ${sched.afternoon ? 'Yes' : '—'} • Night: ${sched.night ? 'Yes' : '—'}
              </div>
              <p style="font-size:var(--text-sm);padding:var(--space-3);border-radius:var(--radius-sm);background:var(--color-bg-canvas);border:1px solid var(--color-border);margin-block-end:var(--space-3);">
                ${escapeHtml(note)}
              </p>
              <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
                <button type="button" class="btn btn--secondary btn--sm" data-rx-edit="${escapeHtml(rx.id)}">Edit Details</button>
                ${
                  state.role === 'clinician'
                    ? `<button type="button" class="btn btn--teal btn--sm" data-rx-verify="${escapeHtml(rx.id)}">${rx.verified ? 'Mark Unverified' : 'Confirm as Clinician'}</button>`
                    : ''
                }
              </div>
            </article>`;
          })
          .join('')}
      </div>
    </section>

    <section class="surface-card" aria-labelledby="med-rem-heading">
      <div class="card-header">
        <div>
          <h2 id="med-rem-heading" class="card-title" style="font-size:var(--text-lg);">Smart Medicine Reminder Schedule</h2>
          <p class="card-subtitle">Schedule individual reminder times, confirm taken doses, or snooze for 15, 30, or 60 minutes.</p>
        </div>
        <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
          <button type="button" class="btn btn--secondary btn--sm" id="rx-enable-notif-btn">Enable Browser Notifications</button>
          <button type="button" class="btn btn--primary btn--sm" id="rx-add-sched-btn" ${!(state.authToken && state.backendOnline) ? 'disabled title="Sign in to save schedules"' : ''}>+ Create Reminder Schedule</button>
        </div>
      </div>

      <p class="card-subtitle" style="margin-block-end:var(--space-4);">
        Note: Browser notifications fire while Inochi is open in your browser. Dependable background/offline delivery when the browser is closed requires a native mobile app or push infrastructure. Confirmation records self-reported intake only.
      </p>

      <h3 class="card-title" style="margin-block-end:var(--space-2);">Scheduled Doses &amp; Actions</h3>
      ${
        (state.medicineDoses || []).filter((d) => ['Upcoming', 'Reminder sent', 'Snoozed'].includes(d.status)).length
          ? `<div class="grid-2" style="margin-block-end:var(--space-5);">
              ${(state.medicineDoses || [])
                .filter((d) => ['Upcoming', 'Reminder sent', 'Snoozed'].includes(d.status))
                .map(
                  (d) => `
                  <article class="surface-card surface-card--teal" style="padding:var(--space-4);">
                    <div style="display:flex;justify-content:space-between;gap:8px;margin-block-end:6px;">
                      <strong>${escapeHtml(d.medicine_name)}${d.strength ? ` (${escapeHtml(d.strength)})` : ''}</strong>
                      <span class="badge badge--warning">${escapeHtml(d.status)}</span>
                    </div>
                    <div style="font-size:var(--text-sm);display:grid;gap:4px;margin-block-end:var(--space-3);">
                      <div><strong>Dose:</strong> ${escapeHtml(d.prescribed_dose)} ${escapeHtml(d.dosage_unit || '')}</div>
                      <div><strong>Scheduled:</strong> ${escapeHtml(String(d.scheduled_for).replace('T', ' ').slice(0, 16))}</div>
                      ${d.snoozed_until ? `<div><strong>Snoozed until:</strong> ${escapeHtml(String(d.snoozed_until).replace('T', ' ').slice(0, 16))}</div>` : ''}
                      ${d.instructions ? `<div><strong>Instructions:</strong> ${escapeHtml(d.instructions)}</div>` : ''}
                    </div>
                    <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
                      <button type="button" class="btn btn--primary btn--sm" data-take-dose="${escapeHtml(d.id)}">I've taken it</button>
                      <button type="button" class="btn btn--secondary btn--sm" data-busy-dose="${escapeHtml(d.id)}">I'm busy right now</button>
                      <button type="button" class="btn btn--tertiary btn--sm" data-skip-dose="${escapeHtml(d.id)}">Skip</button>
                    </div>
                  </article>`
                )
                .join('')}
            </div>`
          : `<p class="card-subtitle" style="margin-block-end:var(--space-4);">No due or upcoming doses right now. Create a schedule to start tracking.</p>`
      }

      <div class="grid-2">
        <div>
          <h3 class="card-title" style="margin-block-end:var(--space-2);">Active Schedules (${(state.medicineSchedules || []).length})</h3>
          ${
            (state.medicineSchedules || []).length
              ? `<div style="display:grid;gap:var(--space-2);">
                  ${(state.medicineSchedules || [])
                    .map((s) => {
                      const times = JSON.parse(s.reminder_times_json || '[]').join(', ');
                      return `
                      <div class="surface-card surface-card--subtle" style="padding:var(--space-3);display:flex;justify-content:space-between;align-items:center;gap:8px;">
                        <div>
                          <div style="font-weight:600;font-size:var(--text-sm);">${escapeHtml(s.medicine_name)} • ${escapeHtml(s.prescribed_dose)} ${escapeHtml(s.dosage_unit || '')}</div>
                          <div class="card-subtitle">Times: ${escapeHtml(times)} (${escapeHtml(s.timezone || 'Local')})${s.hide_name_on_lockscreen ? ' • Private lock-screen' : ''}</div>
                        </div>
                        <button type="button" class="btn btn--danger btn--sm" data-del-schedule="${escapeHtml(s.id)}">Remove</button>
                      </div>`;
                    })
                    .join('')}
                </div>`
              : `<p class="card-subtitle">No active medicine schedules.</p>`
          }
        </div>

        <div>
          <h3 class="card-title" style="margin-block-end:var(--space-2);">Reminder History</h3>
          ${
            (state.medicineDoses || []).length
              ? `<div style="overflow-x:auto;">
                  <table style="width:100%;border-collapse:collapse;font-size:var(--text-xs);">
                    <thead>
                      <tr style="text-align:left;border-bottom:1px solid var(--color-border);">
                        <th style="padding:6px;">Medicine</th>
                        <th style="padding:6px;">Scheduled</th>
                        <th style="padding:6px;">Status</th>
                        <th style="padding:6px;">Confirmed</th>
                      </tr>
                    </thead>
                    <tbody>
                      ${(state.medicineDoses || [])
                        .slice(0, 12)
                        .map(
                          (d) => `
                        <tr style="border-bottom:1px solid var(--color-border-subtle);">
                          <td style="padding:6px;font-weight:600;">${escapeHtml(d.medicine_name)}</td>
                          <td style="padding:6px;">${escapeHtml(String(d.scheduled_for).replace('T', ' ').slice(0, 16))}</td>
                          <td style="padding:6px;">${escapeHtml(d.status)}${d.snooze_count ? ` (${d.snooze_count} snooze)` : ''}</td>
                          <td style="padding:6px;">${d.taken_at ? escapeHtml(String(d.taken_at).replace('T', ' ').slice(0, 16)) : '—'}</td>
                        </tr>`
                        )
                        .join('')}
                    </tbody>
                  </table>
                </div>`
              : `<p class="card-subtitle">No reminder history recorded yet.</p>`
          }
        </div>
      </div>
    </section>
  `;
}

export function bindPrescriptionSummaryPage(root, store) {
  root.querySelector('#rx-lang-select')?.addEventListener('change', (e) => {
    store.setLanguage(e.target.value);
  });

  root.querySelector('#rx-scan-open')?.addEventListener('click', () => {
    new PrescriptionScannerModal({
      onComplete: async () => {
        await store.refreshFromBackend?.();
        showToast('Prescription scan saved for clinical review.');
      },
    });
  });

  root.querySelector('#rx-add-open')?.addEventListener('click', () => {
    openModal({
      title: 'Add Prescription Entry',
      bodyHtml: `
        <form id="rx-create-form" class="form-grid">
          <div class="field field--full">
            <label class="field__label" for="rx-med">Medicine Name</label>
            <input class="field__input" id="rx-med" name="medication" required>
          </div>
          <div class="field">
            <label class="field__label" for="rx-dose">Exact Dosage (from prescription)</label>
            <input class="field__input" id="rx-dose" name="dosage" placeholder="e.g., 500 mg (1 tablet)" required>
          </div>
          <div class="field">
            <label class="field__label" for="rx-freq">Frequency</label>
            <input class="field__input" id="rx-freq" name="frequency" placeholder="e.g., Once daily" required>
          </div>
          <div class="field field--full">
            <label class="field__label" for="rx-dur">Duration</label>
            <input class="field__input" id="rx-dur" name="duration" value="14 days">
          </div>
          <div class="field field--full" style="flex-direction:row;gap:var(--space-4);flex-wrap:wrap;">
            <label><input type="checkbox" name="morning"> Morning</label>
            <label><input type="checkbox" name="afternoon"> Afternoon</label>
            <label><input type="checkbox" name="night"> Night</label>
            <label><input type="checkbox" name="prn"> PRN (As needed)</label>
          </div>
          <div class="field field--full">
            <label class="field__label" for="rx-inst">Instructions</label>
            <textarea class="field__textarea" id="rx-inst" name="instruction" rows="2" required></textarea>
          </div>
          <div class="field field--full">
            <button type="submit" class="btn btn--primary">Save Prescription</button>
          </div>
        </form>
      `
    });

    document.getElementById('rx-create-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = {
        medication: String(fd.get('medication') || '').trim(),
        dosage: String(fd.get('dosage') || '').trim(),
        frequency: String(fd.get('frequency') || '').trim(),
        duration: String(fd.get('duration') || 'As prescribed').trim(),
        instruction: String(fd.get('instruction') || '').trim(),
        morning: Boolean(fd.get('morning')),
        afternoon: Boolean(fd.get('afternoon')),
        night: Boolean(fd.get('night')),
        prn: Boolean(fd.get('prn'))
      };
      try {
        if (store.getState().backendOnline) {
          const res = await apiClient.createPrescription(payload);
          store.addPrescription(res.prescription);
        } else {
          const isClin = store.getState().role === 'clinician';
          store.addPrescription({
            id: `rx-${Date.now()}`,
            ...payload,
            schedule: { morning: payload.morning, afternoon: payload.afternoon, night: payload.night, prn: payload.prn },
            provenance: isClin ? 'clinician_confirmed' : 'patient_provided',
            verified: isClin
          });
        }
        closeModal();
        showToast('Prescription entry saved.');
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  root.querySelectorAll('[data-rx-edit]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-rx-edit');
      const rx = store.getState().prescriptions.find((r) => r.id === id);
      if (!rx) return;
      openModal({
        title: `Edit Prescription — ${rx.medication}`,
        bodyHtml: `
          <form id="rx-edit-form" class="form-grid">
            <div class="field field--full">
              <label class="field__label" for="rx-e-med">Medicine Name</label>
              <input class="field__input" id="rx-e-med" name="medication" value="${escapeHtml(rx.medication)}" required>
            </div>
            <div class="field">
              <label class="field__label" for="rx-e-dose">Dosage</label>
              <input class="field__input" id="rx-e-dose" name="dosage" value="${escapeHtml(rx.dosage)}" required>
            </div>
            <div class="field">
              <label class="field__label" for="rx-e-freq">Frequency</label>
              <input class="field__input" id="rx-e-freq" name="frequency" value="${escapeHtml(rx.frequency || 'As directed')}" required>
            </div>
            <div class="field field--full">
              <label class="field__label" for="rx-e-inst">Instructions</label>
              <textarea class="field__textarea" id="rx-e-inst" name="instruction" rows="2" required>${escapeHtml(rx.instruction)}</textarea>
            </div>
            <div class="field field--full">
              <button type="submit" class="btn btn--primary">Update Prescription</button>
            </div>
          </form>
        `
      });
      document.getElementById('rx-edit-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const updates = {
          medication: String(fd.get('medication')).trim(),
          dosage: String(fd.get('dosage')).trim(),
          frequency: String(fd.get('frequency')).trim(),
          instruction: String(fd.get('instruction')).trim()
        };
        try {
          if (store.getState().backendOnline) {
            const res = await apiClient.updatePrescription(id, updates);
            store.updatePrescription(id, res.prescription);
          } else {
            store.updatePrescription(id, updates);
          }
          closeModal();
          showToast('Prescription updated.');
        } catch (err) {
          showToast(err.message);
        }
      });
    });
  });

  root.querySelectorAll('[data-rx-verify]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-rx-verify');
      const rx = store.getState().prescriptions.find((r) => r.id === id);
      if (!rx) return;
      const nextVerified = !rx.verified;
      try {
        if (store.getState().backendOnline) {
          const res = await apiClient.updatePrescription(id, { verified: nextVerified });
          store.updatePrescription(id, res.prescription);
        } else {
          store.updatePrescription(id, {
            verified: nextVerified,
            provenance: nextVerified ? 'clinician_confirmed' : 'extracted'
          });
        }
        showToast(nextVerified ? 'Prescription confirmed by clinician.' : 'Verification removed.');
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  // --- Smart Medicine Reminder Handlers ---
  root.querySelector('#rx-enable-notif-btn')?.addEventListener('click', async () => {
    if (typeof Notification === 'undefined') {
      showToast('Browser notifications are not supported in this browser.');
      return;
    }
    const perm = await Notification.requestPermission();
    showToast(perm === 'granted' ? 'Browser notifications enabled.' : `Notification permission: ${perm}`);
  });

  root.querySelector('#rx-add-sched-btn')?.addEventListener('click', () => {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata';
    openModal({
      title: 'Create Medicine Reminder Schedule',
      bodyHtml: `
        <form id="sched-create-form" style="display:grid;gap:var(--space-3);">
          <div class="grid-2">
            <div>
              <label class="field__label" for="sched-name">Medicine Name</label>
              <input id="sched-name" class="field__input" required placeholder="e.g. Metformin">
            </div>
            <div>
              <label class="field__label" for="sched-strength">Strength</label>
              <input id="sched-strength" class="field__input" placeholder="e.g. 500 mg">
            </div>
          </div>
          <div class="grid-3">
            <div>
              <label class="field__label" for="sched-dose">Prescribed Dose</label>
              <input id="sched-dose" class="field__input" required value="1">
            </div>
            <div>
              <label class="field__label" for="sched-unit">Unit</label>
              <input id="sched-unit" class="field__input" value="tablet">
            </div>
            <div>
              <label class="field__label" for="sched-route">Route</label>
              <input id="sched-route" class="field__input" value="Oral">
            </div>
          </div>
          <div class="grid-2">
            <div>
              <label class="field__label" for="sched-times">Reminder Times (comma-separated 24h)</label>
              <input id="sched-times" class="field__input" required value="08:00, 14:00, 20:00">
            </div>
            <div>
              <label class="field__label" for="sched-tz">Time Zone</label>
              <input id="sched-tz" class="field__input" value="${escapeHtml(tz)}">
            </div>
          </div>
          <div>
            <label class="field__label" for="sched-inst">Instructions</label>
            <input id="sched-inst" class="field__input" placeholder="Follow your prescribed instructions.">
          </div>
          <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:var(--text-sm);">
            <input type="checkbox" id="sched-hide-lock">
            <span>Hide medicine name on lock-screen notifications (privacy)</span>
          </label>
          <button type="submit" class="btn btn--primary">Save Reminder Schedule</button>
        </form>
      `
    });

    document.getElementById('sched-create-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const rawTimes = document
        .getElementById('sched-times')
        .value.split(',')
        .map((t) => t.trim())
        .filter(Boolean);
      try {
        await apiClient.createMedicineSchedule({
          medicine_name: document.getElementById('sched-name').value.trim(),
          strength: document.getElementById('sched-strength').value.trim(),
          prescribed_dose: document.getElementById('sched-dose').value.trim(),
          dosage_unit: document.getElementById('sched-unit').value.trim() || 'tablet',
          route: document.getElementById('sched-route').value.trim() || 'Oral',
          frequency: `${rawTimes.length}x daily`,
          reminder_times: rawTimes,
          instructions: document.getElementById('sched-inst').value.trim(),
          hide_name_on_lockscreen: document.getElementById('sched-hide-lock').checked,
          timezone: document.getElementById('sched-tz').value.trim() || tz
        });
        closeModal();
        await store.refreshFromBackend();
        showToast('Medicine reminder schedule created.');
      } catch (err) {
        showToast(err.message || 'Unable to save schedule.');
      }
    });
  });

  root.querySelectorAll('[data-take-dose]').forEach((btn) => {
    btn.addEventListener('click', () =>
      runWithButtonLoading(btn, 'Saving...', async () => {
        try {
          await apiClient.takeDose(btn.getAttribute('data-take-dose'));
          await store.refreshFromBackend();
          showToast('Confirmed: Dose marked as Taken.');
        } catch (err) {
          showToast(err.message || 'Unable to confirm dose.');
        }
      })
    );
  });

  root.querySelectorAll('[data-skip-dose]').forEach((btn) => {
    btn.addEventListener('click', () =>
      runWithButtonLoading(btn, 'Skipping...', async () => {
        try {
          await apiClient.skipDose(btn.getAttribute('data-skip-dose'));
          await store.refreshFromBackend();
          showToast('Dose marked as Skipped.');
        } catch (err) {
          showToast(err.message || 'Unable to skip dose.');
        }
      })
    );
  });

  root.querySelectorAll('[data-busy-dose]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const doseId = btn.getAttribute('data-busy-dose');
      openModal({
        title: 'Snooze Medicine Reminder',
        bodyHtml: `
          <p class="card-subtitle" style="margin-block-end:var(--space-3);">Choose when to show this reminder again:</p>
          <div style="display:grid;gap:var(--space-2);">
            <button type="button" class="btn btn--secondary" data-rx-snooze="15">Remind me in 15 minutes</button>
            <button type="button" class="btn btn--secondary" data-rx-snooze="30">Remind me in 30 minutes</button>
            <button type="button" class="btn btn--secondary" data-rx-snooze="60">Remind me in 1 hour</button>
          </div>
        `
      });
      document.querySelectorAll('[data-rx-snooze]').forEach((sbtn) => {
        sbtn.addEventListener('click', async () => {
          const mins = Number(sbtn.getAttribute('data-rx-snooze'));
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

  root.querySelectorAll('[data-del-schedule]').forEach((btn) => {
    btn.addEventListener('click', () =>
      runWithButtonLoading(btn, 'Removing...', async () => {
        try {
          await apiClient.deleteMedicineSchedule(btn.getAttribute('data-del-schedule'));
          await store.refreshFromBackend();
          showToast('Schedule removed.');
        } catch (err) {
          showToast(err.message || 'Unable to remove schedule.');
        }
      })
    );
  });
}
