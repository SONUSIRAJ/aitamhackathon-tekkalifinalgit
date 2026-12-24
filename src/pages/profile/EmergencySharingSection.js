import { escapeHtml, showToast } from '../../utils/dom.js';
import { apiClient } from '../../services/apiClient.js';
import { openEmergencySosModal } from '../../components/SosModal.js';

export function renderEmergencySharingSection(state) {
  const isAuth = Boolean(state.authToken && state.backendOnline);
  const contacts = (state.fullProfile?.emergency_contacts || []).filter((c) => !c.archived);
  const qrTokens = state.qrTokens || [];
  const qrLogs = state.qrAccessLogs || [];
  const sosHistory = state.sosHistory || [];

  return `
    <section class="surface-card" aria-labelledby="emergency-sharing-heading">
      <div class="card-header">
        <div>
          <h2 id="emergency-sharing-heading" class="card-title" style="font-size:var(--text-lg);">Emergency &amp; Medical Sharing</h2>
          <p class="card-subtitle">Manage verified emergency contacts, Emergency SOS, and time-limited QR medical access.</p>
        </div>
        <button type="button" class="btn btn--danger btn--sm" id="profile-open-sos-btn">Emergency SOS</button>
      </div>

      <div class="grid-2" style="margin-block-end:var(--space-5);">
        <!-- Emergency Contacts & Verification -->
        <div class="sub-panel">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-block-end:var(--space-3);">
            <h3 class="card-title">Emergency Contacts / Nominees</h3>
          </div>
          ${
            contacts.length
              ? `<div style="display:grid;gap:var(--space-2);">
                  ${contacts
                    .map(
                      (c) => `
                    <div class="sub-panel" style="background:var(--color-bg-canvas);padding:var(--space-3);display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                      <div>
                        <div style="font-weight:600;font-size:var(--text-sm);">
                          ${escapeHtml(c.contact_name)} (${escapeHtml(c.relationship)})
                        </div>
                        <div class="card-subtitle num-tabular">
                          ${escapeHtml(c.primary_phone)} • Priority ${escapeHtml(String(c.priority_order || 1))} •
                          ${Number(c.verified) === 1 ? 'Verified' : 'Unverified'}
                        </div>
                      </div>
                      ${
                        Number(c.verified) !== 1
                          ? `<button type="button" class="btn btn--secondary btn--sm" data-verify-ec="${escapeHtml(c.id)}" ${!isAuth ? 'disabled' : ''}>Verify Phone</button>`
                          : `<span class="badge badge--clinician">Verified</span>`
                      }
                    </div>`
                    )
                    .join('')}
                </div>`
              : `<p class="card-subtitle">No emergency contacts added yet. Use the Contacts tab above to add one.</p>`
          }
        </div>

        <!-- Physical Power-Button SOS Platform Guidance -->
        <div class="sub-panel">
          <h3 class="card-title" style="margin-block-end:var(--space-2);">Physical Power-Button SOS (Platform Capability)</h3>
          <p class="card-subtitle" style="margin-block-end:var(--space-2);">
            Websites and ordinary PWAs cannot intercept hardware power/side-button presses due to browser and OS security restrictions.
          </p>
          <ul style="margin:0;padding-inline-start:18px;font-size:var(--text-xs);color:var(--color-text-secondary);display:grid;gap:4px;">
            <li><strong>Android:</strong> Open <strong>Settings → Safety &amp; emergency → Emergency SOS</strong> to enable the native 5-press power-button trigger.</li>
            <li><strong>iPhone (India):</strong> Press the side button 5 times rapidly (or hold side + volume button) via iOS <strong>Settings → Emergency SOS</strong>.</li>
            <li><strong>In-App Alternative:</strong> Use the <strong>SOS</strong> emergency button in the top header or above at any time.</li>
          </ul>
          ${
            sosHistory.length
              ? `<div class="num-tabular" style="margin-block-start:var(--space-3);font-size:var(--text-xs);">
                  <strong>Latest SOS Event:</strong> ${escapeHtml(String(sosHistory[0].triggered_at).replace('T', ' ').slice(0, 16))} (${escapeHtml(sosHistory[0].status)})
                </div>`
              : ''
          }
        </div>
      </div>

      <!-- QR-Based Medical Profile Sharing -->
      <div class="grid-2" style="margin-block-end:var(--space-5);">
        <div class="surface-card surface-card--subtle" style="padding:var(--space-4);">
          <h3 class="card-title" style="margin-block-end:6px;">Basic Emergency Medical QR</h3>
          <p class="card-subtitle" style="margin-block-end:var(--space-3);">Generates an expiring, revocable token revealing only your selected emergency fields.</p>

          <div style="display:flex;flex-wrap:wrap;gap:10px;font-size:var(--text-xs);margin-block-end:var(--space-3);">
            <label><input type="checkbox" class="qr-field-cb" value="name" checked> Name</label>
            <label><input type="checkbox" class="qr-field-cb" value="blood_group" checked> Blood Group</label>
            <label><input type="checkbox" class="qr-field-cb" value="allergies" checked> Allergies</label>
            <label><input type="checkbox" class="qr-field-cb" value="conditions" checked> Conditions</label>
            <label><input type="checkbox" class="qr-field-cb" value="emergency_contacts" checked> Emergency Contacts</label>
            <label><input type="checkbox" class="qr-field-cb" value="medical_alerts"> Medical Alerts</label>
            <label><input type="checkbox" class="qr-field-cb" value="dob"> Date of Birth</label>
          </div>

          <button type="button" class="btn btn--primary btn--sm" id="gen-emergency-qr-btn" ${!isAuth ? 'disabled title="Sign in required"' : ''}>
            Generate Emergency QR
          </button>
          <div id="qr-preview-emergency" style="margin-block-start:var(--space-3);"></div>
        </div>

        <div class="surface-card surface-card--subtle" style="padding:var(--space-4);">
          <h3 class="card-title" style="margin-block-end:6px;">Doctor / Clinician Full Access QR</h3>
          <p class="card-subtitle" style="margin-block-end:var(--space-3);">
            Requires verified clinician authentication on scan. Access is time-limited, revocable, and logged.
          </p>
          <button type="button" class="btn btn--teal btn--sm" id="gen-clinician-qr-btn" ${!isAuth ? 'disabled title="Sign in required"' : ''}>
            Generate Doctor Access QR
          </button>
          <div id="qr-preview-clinician" style="margin-block-start:var(--space-3);"></div>
        </div>
      </div>

      <!-- Active QR Sessions & Access History -->
      <div class="grid-2">
        <div>
          <h3 class="card-title" style="margin-block-end:var(--space-2);">QR Sharing Sessions (${qrTokens.length})</h3>
          ${
            qrTokens.length
              ? `<div style="display:grid;gap:var(--space-2);">
                  ${qrTokens
                    .slice(0, 6)
                    .map(
                      (t) => `
                    <div class="surface-card surface-card--subtle" style="padding:var(--space-3);display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                      <div>
                        <div style="font-weight:600;font-size:var(--text-sm);">${escapeHtml(t.label)} (${escapeHtml(t.mode)})</div>
                        <div class="card-subtitle">Uses: ${t.use_count}/${t.max_uses} • Expires: ${escapeHtml(String(t.expires_at).slice(0, 16))} • ${t.revoked ? 'Revoked' : 'Active'}</div>
                      </div>
                      ${
                        !t.revoked
                          ? `<button type="button" class="btn btn--danger btn--sm" data-revoke-qr="${escapeHtml(t.id)}">Revoke</button>`
                          : `<span class="badge badge--demo">Revoked</span>`
                      }
                    </div>`
                    )
                    .join('')}
                </div>`
              : `<p class="card-subtitle">No QR sharing sessions generated yet.</p>`
          }
        </div>

        <div>
          <h3 class="card-title" style="margin-block-end:var(--space-2);">QR Access History (${qrLogs.length})</h3>
          ${
            qrLogs.length
              ? `<div style="display:grid;gap:6px;font-size:var(--text-xs);">
                  ${qrLogs
                    .slice(0, 8)
                    .map(
                      (l) => `
                    <div style="padding:6px 8px;border:1px solid var(--color-border-subtle);border-radius:var(--radius-sm);">
                      <strong>${escapeHtml(l.outcome)}</strong> • ${escapeHtml(l.mode)} • Role: ${escapeHtml(l.accessor_role)} • ${escapeHtml(String(l.accessed_at).replace('T', ' ').slice(0, 16))}
                    </div>`
                    )
                    .join('')}
                </div>`
              : `<p class="card-subtitle">No QR scans recorded yet.</p>`
          }
        </div>
      </div>
    </section>
  `;
}

export function bindEmergencySharingSection(root, store) {
  root.querySelector('#profile-open-sos-btn')?.addEventListener('click', () => openEmergencySosModal(store));

  root.querySelectorAll('[data-verify-ec]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await apiClient.verifyEmergencyContact(btn.getAttribute('data-verify-ec'));
        await store.refreshFromBackend();
        showToast('Emergency contact marked as verified.');
      } catch (err) {
        showToast(err.message || 'Verification failed.');
      }
    });
  });

  const renderQrResult = (container, res) => {
    if (!container) return;
    container.innerHTML = `
      <div class="surface-card" style="padding:var(--space-3);display:flex;gap:var(--space-3);align-items:center;flex-wrap:wrap;">
        <div style="background:#fff;padding:8px;border-radius:8px;border:1px solid var(--color-border);width:132px;height:132px;display:grid;place-items:center;">
          ${res.qr_svg || ''}
        </div>
        <div style="flex:1;min-width:180px;">
          <div style="font-size:var(--text-xs);font-weight:700;">Token ID: ${escapeHtml(res.token_id)}</div>
          <div class="card-subtitle">Expires: ${escapeHtml(res.expires_at)} • Max uses: ${res.max_uses}</div>
          <a href="${escapeHtml(res.share_url)}" class="btn btn--secondary btn--sm" style="margin-block-start:8px;">Open QR View</a>
        </div>
      </div>
    `;
  };

  root.querySelector('#gen-emergency-qr-btn')?.addEventListener('click', async () => {
    const fields = Array.from(root.querySelectorAll('.qr-field-cb:checked')).map((el) => el.value);
    try {
      const res = await apiClient.createQrToken({
        mode: 'emergency_basic',
        label: 'Emergency Medical QR',
        allowed_fields: fields,
        expires_hours: 72,
        max_uses: 10
      });
      await store.refreshFromBackend();
      renderQrResult(root.querySelector('#qr-preview-emergency'), res);
      showToast('Emergency Medical QR generated.');
    } catch (err) {
      showToast(err.message || 'Unable to generate QR.');
    }
  });

  root.querySelector('#gen-clinician-qr-btn')?.addEventListener('click', async () => {
    try {
      const res = await apiClient.createQrToken({
        mode: 'clinician_full',
        label: 'Doctor Full Medical Access QR',
        allowed_fields: [],
        expires_hours: 24,
        max_uses: 5
      });
      await store.refreshFromBackend();
      renderQrResult(root.querySelector('#qr-preview-clinician'), res);
      showToast('Doctor Access QR generated.');
    } catch (err) {
      showToast(err.message || 'Unable to generate Doctor QR.');
    }
  });

  root.querySelectorAll('[data-revoke-qr]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await apiClient.revokeQrToken(btn.getAttribute('data-revoke-qr'));
        await store.refreshFromBackend();
        showToast('QR sharing session revoked.');
      } catch (err) {
        showToast(err.message || 'Unable to revoke QR.');
      }
    });
  });
}
