import { escapeHtml, renderSkeletonCards } from '../utils/dom.js';
import { apiClient } from '../services/apiClient.js';
import { renderProvenanceBadge } from '../components/ProvenanceBadge.js';

export function renderQrViewPage() {
  return `
    <section class="surface-card">
      <div class="card-header">
        <div>
          <h1 class="card-title" style="font-size:var(--text-xl);">QR Medical Profile Access</h1>
          <p class="card-subtitle">Verifying opaque access token and enforcing patient permissions...</p>
        </div>
      </div>
      <div id="qr-resolve-root">${renderSkeletonCards(1, 'Loading QR session')}</div>
    </section>
  `;
}

export async function bindQrViewPage(root) {
  const container = root.querySelector('#qr-resolve-root');
  if (!container) return;

  const hash = window.location.hash || '';
  const queryIdx = hash.indexOf('?');
  const params = new URLSearchParams(queryIdx >= 0 ? hash.slice(queryIdx + 1) : '');
  const token = params.get('t') || '';

  if (!token) {
    container.innerHTML = `<div class="surface-card surface-card--red" style="padding:var(--space-4);">No QR access token provided in this link.</div>`;
    return;
  }

  try {
    const data = await apiClient.resolveQrToken(token);
    if (['emergency_qr', 'doctor_qr', 'history_qr'].includes(data.mode)) {
      const p = data.patient || {};
      container.innerHTML = `
        <div class="surface-card surface-card--amber" style="padding:var(--space-4);margin-block-end:var(--space-4);">
          <strong>${escapeHtml(data.title || 'Demo QR View')}</strong>
          <div class="card-subtitle">${escapeHtml(data.demo_notice || 'FICTIONAL DEMO DATA — Does not expose real patient records.')}</div>
          <div class="card-subtitle">Expires: ${escapeHtml(String(data.expires_at || '').slice(0, 19))}</div>
        </div>
        <div class="grid-2">
          <div class="surface-card surface-card--subtle" style="padding:var(--space-4);">
            <h2 class="card-title">Demo Patient</h2>
            ${Object.entries(p).map(([k, v]) => `<div style="margin-block-start:4px;font-size:var(--text-sm);"><strong>${escapeHtml(k.replace(/_/g, ' '))}:</strong> ${escapeHtml(String(v))}</div>`).join('')}
          </div>
          ${data.allergies ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Demo Allergies</h2>${data.allergies.map((a) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(a.substance)} — ${escapeHtml(a.reaction)} (${escapeHtml(a.severity)})</div>`).join('')}</div>` : ''}
          ${data.emergency_contacts ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Demo Emergency Contacts</h2>${data.emergency_contacts.map((c) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(c.name)} (${escapeHtml(c.relationship)}) • ${escapeHtml(c.phone)}</div>`).join('')}</div>` : ''}
          ${data.medicines ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Demo Medicines</h2>${data.medicines.map((m) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(m.name)} ${escapeHtml(m.dose)} — ${escapeHtml(m.schedule)}</div>`).join('')}</div>` : ''}
          ${data.lab_reports ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Demo Lab Reports</h2>${data.lab_reports.map((l) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(l.test)}: ${escapeHtml(l.value)} (${escapeHtml(l.date)})</div>`).join('')}</div>` : ''}
          ${data.medical_history ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Demo Medical History</h2>${data.medical_history.map((h) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(h)}</div>`).join('')}</div>` : ''}
          ${data.previous_conditions ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Previous Conditions</h2>${data.previous_conditions.map((c) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(c)}</div>`).join('')}</div>` : ''}
          ${data.surgeries ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Surgeries &amp; Treatments</h2>${data.surgeries.map((s) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(s)}</div>`).join('')}${(data.treatments || []).map((t) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(t)}</div>`).join('')}</div>` : ''}
          ${data.medical_records ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><h2 class="card-title">Demo Records</h2>${data.medical_records.map((r) => `<div style="margin-block-start:4px;font-size:var(--text-sm);">${escapeHtml(r)}</div>`).join('')}</div>` : ''}
        </div>
      `;
      return;
    }
    if (data.mode === 'emergency_basic') {
      container.innerHTML = `
        <div class="surface-card surface-card--amber" style="padding:var(--space-4);margin-block-end:var(--space-4);">
          <strong>Basic Emergency Medical Profile</strong>
          <div class="card-subtitle">Scoped emergency view only. Full medical records are not exposed.</div>
        </div>
        <div class="grid-2">
          ${data.name ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><div class="card-subtitle">Patient Name</div><strong>${escapeHtml(data.name)}</strong></div>` : ''}
          ${data.blood_group ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><div class="card-subtitle">Verified Blood Group</div><strong>${escapeHtml(data.blood_group)}</strong></div>` : ''}
          ${data.dob ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><div class="card-subtitle">Date of Birth</div><strong>${escapeHtml(data.dob)}</strong></div>` : ''}
          ${
            data.allergies
              ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><div class="card-subtitle">Known Allergies</div>${
                  data.allergies.length
                    ? data.allergies.map((a) => `<div><strong>${escapeHtml(a.substance)}</strong> — ${escapeHtml(a.reaction)} (${escapeHtml(a.severity)})</div>`).join('')
                    : 'None recorded'
                }</div>`
              : ''
          }
          ${
            data.conditions
              ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><div class="card-subtitle">Conditions</div>${
                  data.conditions.length
                    ? data.conditions.map((c) => `<div><strong>${escapeHtml(c.condition_name)}</strong> (${escapeHtml(c.status)})</div>`).join('')
                    : 'None recorded'
                }</div>`
              : ''
          }
          ${
            data.emergency_contacts
              ? `<div class="surface-card surface-card--subtle" style="padding:var(--space-4);"><div class="card-subtitle">Emergency Contacts</div>${
                  data.emergency_contacts.length
                    ? data.emergency_contacts.map((ec) => `<div><strong>${escapeHtml(ec.contact_name)}</strong> (${escapeHtml(ec.relationship)}) — <a href="tel:${escapeHtml(ec.primary_phone)}">${escapeHtml(ec.primary_phone)}</a></div>`).join('')
                    : 'None recorded'
                }</div>`
              : ''
          }
        </div>
      `;
      return;
    }

    // Clinician Full Access Dashboard
    const p = data.patient || {};
    container.innerHTML = `
      <div class="surface-card surface-card--teal" style="padding:var(--space-4);margin-block-end:var(--space-4);">
        <strong>Authenticated Clinician Full Medical Access</strong>
        <div class="card-subtitle">Patient: ${escapeHtml(p.full_name || p.patient_id)} • ID: ${escapeHtml(p.patient_id || '')} • Blood Group: ${escapeHtml(p.blood_group || '—')}</div>
      </div>

      <div class="grid-2">
        <div class="surface-card surface-card--subtle" style="padding:var(--space-4);">
          <h2 class="card-title">Conditions (${(data.conditions || []).length})</h2>
          ${(data.conditions || []).map((c) => `<div style="margin-block-start:6px;">${escapeHtml(c.condition_name)} ${renderProvenanceBadge(c.provenance)}</div>`).join('') || '<p class="card-subtitle">None recorded.</p>'}
        </div>

        <div class="surface-card surface-card--subtle" style="padding:var(--space-4);">
          <h2 class="card-title">Medicines &amp; Allergies</h2>
          ${(data.medications || []).map((m) => `<div style="margin-block-start:6px;">${escapeHtml(m.medication_name)} (${escapeHtml(m.strength)}) ${renderProvenanceBadge(m.provenance)}</div>`).join('') || '<p class="card-subtitle">No medicines recorded.</p>'}
          ${(data.allergies || []).map((a) => `<div style="margin-block-start:6px;color:var(--color-critical);">Allergy: ${escapeHtml(a.substance)} (${escapeHtml(a.severity)})</div>`).join('')}
        </div>

        <div class="surface-card surface-card--subtle" style="padding:var(--space-4);">
          <h2 class="card-title">Vitals, Glucose &amp; Pulse (${(data.vitals || []).length + (data.glucose || []).length})</h2>
          ${(data.glucose || []).slice(0, 5).map((g) => `<div style="margin-block-start:6px;">Glucose: ${escapeHtml(String(g.display_value))} ${escapeHtml(g.unit)} (${escapeHtml(g.context)})</div>`).join('')}
          ${(data.vitals || []).slice(0, 5).map((v) => `<div style="margin-block-start:6px;">${v.bp_systolic ? `BP ${v.bp_systolic}/${v.bp_diastolic} mmHg ` : ''}${v.pulse_bpm ? `Pulse ${v.pulse_bpm} BPM (${escapeHtml(v.device_source)})` : ''}</div>`).join('')}
        </div>

        <div class="surface-card surface-card--subtle" style="padding:var(--space-4);">
          <h2 class="card-title">Risk Observations &amp; Documents</h2>
          ${(data.risk_observations || []).map((o) => `<div style="margin-block-start:6px;">${escapeHtml(o.title)} ${renderProvenanceBadge(o.provenance)}</div>`).join('')}
          ${(data.documents || []).map((d) => `<div style="margin-block-start:6px;">${escapeHtml(d.file_name)} (${escapeHtml(d.category)})</div>`).join('')}
        </div>
      </div>
    `;
  } catch (err) {
    container.innerHTML = `
      <div class="surface-card surface-card--red" style="padding:var(--space-4);">
        <strong>Access Denied or Session Unavailable</strong>
        <p class="card-subtitle" style="margin-block-start:4px;">${escapeHtml(err.message || 'Unable to verify QR token.')}</p>
        <p class="card-subtitle" style="margin-block-start:6px;">If this is a Doctor Full Access QR, sign in with a verified clinician account using the sidebar Session button and reload this link.</p>
      </div>
    `;
  }
}
